"""O reordenamento por LLM, por `estudo.llm`: o que ele manda, o que ele lê e o que ele grava.

Os dois serviços são postiços, e respondem no formato real de cada um. O modelo postiço acha cada ato no pedido pelo
começo do dispositivo dele, e o número da resposta é o que estava escrito ao lado: se o embaralhamento não fosse desfeito
direito, a ordem gravada sairia outra.
"""

import copy
import errno
import io
import itertools
import json
import os
import re
import subprocess
import time
from datetime import UTC, datetime
from http.client import IncompleteRead, RemoteDisconnected
from pathlib import Path
from urllib.error import HTTPError, URLError

import pytest

from estudo import dados, llm

ASSUNTOS = {
    "ato-01": "estágio obrigatório", "ato-02": "calendário escolar", "ato-03": "taxa da biblioteca",
    "ato-04": "concurso de professor", "ato-05": "bolsa de monitoria", "ato-06": "revalidação de diploma",
    "ato-07": "afastamento de servidor", "ato-08": "eleição de coordenador", "ato-09": "curso de especialização",
    "ato-10": "uso do auditório", "ato-11": "registro de patente", "ato-12": "moradia estudantil",
}
ATOS = list(ASSUNTOS)
# A metade de cada consulta, pela impressão da ementa, anotada à mão.
DO_DESENVOLVIMENTO = {"ato-01", "ato-05", "ato-08", "ato-11"}
DO_TESTE = set(ATOS) - DO_DESENVOLVIMENTO

# A saída do Claude Code 2.1.358 para um pedido de uma palavra, com duas chaves que o leitor não usa.
SAIDA_DO_CLAUDE = {
    "type": "result", "subtype": "success", "is_error": False, "result": "ok", "num_turns": 1, "duration_ms": 956,
    "stop_reason": "end_turn", "total_cost_usd": 0.004112, "session_id": "sessao-1", "uuid": "uuid-1",
    "usage": {"input_tokens": 2, "cache_creation_input_tokens": 1017, "cache_read_input_tokens": 0, "output_tokens": 4},
    "modelUsage": {"claude-sonnet-5-6": {
        "inputTokens": 2, "outputTokens": 4, "cacheReadInputTokens": 0, "cacheCreationInputTokens": 1017,
        "thinkingTokens": 0, "costUSD": 0.004112}},
}
SAIDA_DO_OLLAMA = {
    "model": "gemma4:e4b", "created_at": "2026-12-25T03:00:00Z", "message": {"role": "assistant", "content": "ok"},
    "done": True, "done_reason": "stop", "total_duration": 1500000000, "prompt_eval_count": 2100, "eval_count": 32,
}
AGORA = datetime(2026, 12, 25, 12, 0, tzinfo=UTC)


def _ementa(id_):
    return f"Fixa as regras gerais sobre {ASSUNTOS[id_]} na universidade."


def _dispositivo(id_):
    """600 caracteres que terminam em «F», e depois um trecho que não pode sair no pedido."""
    return f"RESOLVE tratar de {id_}: ".ljust(599, "x") + "F" + "DEPOIS DOS SEISCENTOS"


def _ato(id_, ementa):
    texto = f"CABEÇALHO DE {id_}\n{ementa}\n" + _dispositivo(id_)
    ato = dict.fromkeys(dados.COLUNAS_DOS_ATOS, "") | {
        "id": id_, "titulo": f"Título de {id_}", "conselho": "CEPE", "tipo": "resolucao", "ano": 2001,
        "data_publicacao": "2001-05-02", "ementa": ementa, "bytes_pdf": 1, "paginas": 1, "paginas_ocr": 0,
        "caracteres": len(texto), "inicio_dispositivo": len(texto) - len(_dispositivo(id_)), "corte": "resolve",
        "url_pdf": f"https://soc.ufpr.br/exemplo/{id_}.pdf", "situacao": "ok", "efeito": "geral"}
    return ato, texto


def _gravar_retrato(pasta, ementas):
    """Um retrato válido, com um ato para cada ementa de `ementas`, que vem pelo id."""
    pares = {id_: _ato(id_, ementa) for id_, ementa in ementas.items()}
    dados.gravar_atos(pasta, [ato for ato, _ in pares.values()])
    dados.gravar_textos(pasta, {id_: texto for id_, (_, texto) in pares.items()})
    dados.gravar_manifesto(pasta, {
        "coletado_em": "2026-12-25T00:00:00", "fonte": "https://soc.ufpr.br/", "paginas_da_listagem": 1, "commit": "x",
        "omitidos": {"cpf": 0, "siape": 0, "email": 0, "atos": 0}, "individuais_por_lista": 0,
        "contagens": dados.contar_atos(dados.ler_atos(pasta)), "arquivos": dados.descrever_arquivos(pasta)})


@pytest.fixture
def retrato(tmp_path, monkeypatch):
    """Um retrato válido de doze atos, na pasta de `ESTUDO_DADOS`."""
    pasta = tmp_path / "publico"
    _gravar_retrato(pasta, {id_: _ementa(id_) for id_ in ATOS})
    monkeypatch.setenv("ESTUDO_DADOS", str(pasta))
    monkeypatch.delenv("ESTUDO_LLM", raising=False)
    monkeypatch.delenv("OLLAMA_HOST", raising=False)
    return pasta


def _candidatos(consulta):
    """Os dez primeiros do ranking de entrada: a consulta e os nove atos que vêm depois dela, em roda."""
    inicio = ATOS.index(consulta)
    return (ATOS + ATOS)[inicio:inicio + 10]


@pytest.fixture
def entrada(tmp_path, retrato):
    """O ranking de entrada, com as consultas das duas metades e doze atos em cada uma."""
    caminho = tmp_path / "rankings" / "rrf_dispositivo.csv.gz"
    dados.gravar_ranking(caminho, {
        id_: [(ato, 12.0 - n) for n, ato in enumerate((ATOS + ATOS)[i:i + 12])] for i, id_ in enumerate(ATOS)})
    return caminho


@pytest.fixture
def entrada_de_800(tmp_path, retrato):
    """O ranking de entrada de um retrato de 800 atos: as consultas do teste, perto da metade, passam de 300."""
    ids = [f"ato-{n:03}" for n in range(800)]
    _gravar_retrato(retrato, {id_: f"Fixa as regras gerais sobre o assunto {id_[4:]} na universidade." for id_ in ids})
    caminho = tmp_path / "rankings" / "rrf_de_800.csv.gz"
    dados.gravar_ranking(caminho, {id_: [(ato, 10.0 - n) for n, ato in enumerate(ids[:10])] for id_ in ids})
    return caminho


def _mostrados(pedido):
    """Os atos na ordem em que o pedido os mostra: o primeiro é o de número 1."""
    achados = re.findall(r"\[(\d+)\]\s+RESOLVE tratar de (ato-\d\d):", pedido)
    assert [int(numero) for numero, _ in achados] == list(range(1, 11))
    return [ato for _, ato in achados]


def _consulta_do(pedido):
    """A consulta de que o pedido trata."""
    achadas = [id_ for id_ in ATOS if _ementa(id_) in pedido]
    assert len(achadas) == 1
    return achadas[0]


def em_ordem_alfabetica(pedido):
    """O modelo postiço que prefere os atos na ordem do id."""
    mostrados = _mostrados(pedido)
    return "ordem: " + ", ".join(str(mostrados.index(ato) + 1) for ato in sorted(mostrados))


class Servico:
    """O serviço de um braço, postiço. `responder` recebe o pedido e devolve o texto do modelo, ou o erro a levantar.

    Cada pedido leva um segundo e meio no relógio postiço.
    """

    def __init__(self, braco, responder=em_ordem_alfabetica):
        self.braco, self.responder = braco, responder
        self.hora = 100.0
        self.pedidos, self.sistemas, self.requisicoes, self.processos = [], [], [], []
        self.tempos, self.ambientes = [], []
        self.saida_do_claude = copy.deepcopy(SAIDA_DO_CLAUDE)
        self.saida_do_ollama = copy.deepcopy(SAIDA_DO_OLLAMA)
        self.versao = "2.1.358 (Claude Code)"

    @property
    def fronteira(self):
        return {"abrir": self._abrir, "executar": self._executar, "relogio": lambda: self.hora, "agora": lambda: AGORA}

    def _responder(self, sistema, pedido):
        self.hora += 1.5
        self.sistemas.append(sistema)
        self.pedidos.append(pedido)
        resposta = self.responder(pedido)
        if isinstance(resposta, Exception):
            raise resposta
        return resposta

    def _abrir(self, requisicao, timeout=None):
        self.tempos.append(timeout)
        corpo = json.loads(requisicao.data)
        self.requisicoes.append((requisicao.get_method(), requisicao.full_url, corpo))
        resposta = self._responder(*(mensagem["content"] for mensagem in corpo["messages"]))
        if isinstance(resposta, str):
            resposta = json.dumps(self.saida_do_ollama | {"message": {"role": "assistant", "content": resposta}}).encode()
        return io.BytesIO(resposta)

    def _executar(self, argumentos, *, input=None, cwd=None, env=None, timeout=None, capture_output=False):
        # Falha aqui dentro imprimiria `env`, com o valor de cada variável de quem roda a suíte.
        __tracebackhide__ = True
        assert capture_output, "sem isso, a saída do processo vai para o terminal"
        self.ambientes.append(env)
        if argumentos[1:] == ["--version"]:
            return subprocess.CompletedProcess(argumentos, 0, f"{self.versao}\n".encode(), b"")
        self.processos.append({"argumentos": argumentos, "entrada": input, "pasta": Path(cwd),
                               "na_pasta": os.listdir(cwd), "ambiente": env, "tempo": timeout})
        resposta = self._responder(argumentos[argumentos.index("--system-prompt") + 1], input.decode("utf-8"))
        if isinstance(resposta, str):
            resposta = json.dumps(self.saida_do_claude | {"result": resposta}).encode()
        codigo, saida = resposta if isinstance(resposta, tuple) else (0, resposta)
        return subprocess.CompletedProcess(argumentos, codigo, saida, b"aviso sem importancia" if saida else b"sem login")


@pytest.fixture(autouse=True)
def claude_no_caminho(tmp_path, monkeypatch):
    """Um `claude` de mentira no `PATH`, só para ser achado: quem o executa é o executor postiço."""
    pasta = tmp_path / "programas"
    pasta.mkdir()
    for nome in ("claude", "claude.cmd"):
        (pasta / nome).write_text("", encoding="utf-8")
        (pasta / nome).chmod(0o755)
    monkeypatch.setenv("PATH", str(pasta))
    return pasta


@pytest.fixture(params=dados.BRACOS_DO_LLM)
def braco(request):
    return request.param


@pytest.fixture
def pasta(tmp_path):
    """A pasta em que a rodada grava."""
    return tmp_path / "rodada"


def _rodar(servico, entrada, pasta, **opcoes):
    return llm.reordenar(servico.braco, entrada, "rrf", saida=pasta, **servico.fronteira | opcoes)


def _gravadas(pasta, braco):
    """As linhas do cache, pela consulta. Sem cache, nenhuma."""
    if not (pasta / dados.cache_llm(braco)).exists():
        return {}
    return {pedido["consulta_id"]: pedido for pedido in dados.ler_cache_llm(pasta, braco)[0]}


# -- o prompt ------------------------------------------------------------------------------------------------------
def _partes_do_prompt():
    return dados.PROMPT_DO_LLM.read_text(encoding="utf-8").split("\n---\n")


def test_o_prompt_tem_duas_partes_e_a_de_sistema_cabe_na_linha_de_comando():
    sistema, pedido = _partes_do_prompt()
    assert sistema.strip() and "\n" not in sistema
    assert not set(sistema) & set("%&|<>^\"'`“”‘’«»")
    assert "ordem: 3, 1, 7" in pedido


# -- o que sai no pedido -------------------------------------------------------------------------------------------
def test_o_pedido_leva_a_ementa_e_os_600_primeiros_caracteres_de_cada_candidato(entrada, pasta, braco):
    servico = Servico(braco)
    _rodar(servico, entrada, pasta)
    assert {_consulta_do(pedido) for pedido in servico.pedidos} == DO_TESTE
    for pedido in servico.pedidos:
        assert sorted(_mostrados(pedido)) == sorted(_candidatos(_consulta_do(pedido)))
        assert all(_dispositivo(ato)[:600] in pedido for ato in _mostrados(pedido))
        assert "FD" not in pedido, "o caractere 601 não sai"


def test_o_titulo_e_a_ementa_dos_candidatos_nao_saem_no_pedido(entrada, pasta, braco):
    servico = Servico(braco)
    _rodar(servico, entrada, pasta)
    for pedido in servico.pedidos:
        assert "Título de" not in pedido and "CABEÇALHO" not in pedido
        assert [assunto for assunto in ASSUNTOS.values() if assunto in pedido] == [ASSUNTOS[_consulta_do(pedido)]]


def test_os_candidatos_saem_embaralhados(entrada, pasta, braco):
    servico = Servico(braco)
    _rodar(servico, entrada, pasta)
    na_ordem_de_entrada = [p for p in servico.pedidos if _mostrados(p) == _candidatos(_consulta_do(p))]
    assert not na_ordem_de_entrada
    # O embaralhamento é de cada consulta: a posição de entrada do que sai em primeiro muda de uma para outra.
    assert len({_candidatos(_consulta_do(p)).index(_mostrados(p)[0]) for p in servico.pedidos}) > 1


def test_a_ordem_embaralhada_de_uma_consulta_e_a_mesma_em_qualquer_execucao(entrada, pasta, braco):
    """Os dois braços rodam em processos separados. A ordem é o registro da que o comando já mostra, e não uma conta."""
    servico = Servico(braco)
    _rodar(servico, entrada, pasta)
    [mostrados] = [_mostrados(pedido) for pedido in servico.pedidos if _consulta_do(pedido) == "ato-02"]
    assert mostrados == [
        "ato-11", "ato-06", "ato-05", "ato-02", "ato-09", "ato-03", "ato-08", "ato-10", "ato-07", "ato-04"]


def test_os_dois_bracos_mandam_a_mesma_instrucao_e_os_mesmos_pedidos(entrada, tmp_path):
    sonnet, local = Servico("sonnet"), Servico("local", lambda pedido: "não sei")
    _rodar(sonnet, entrada, tmp_path / "a")
    _rodar(local, entrada, tmp_path / "b")
    assert sonnet.pedidos == local.pedidos and len(local.pedidos) == 8
    assert set(sonnet.sistemas) == set(local.sistemas) == {_partes_do_prompt()[0]}


def test_a_amostra_limita_as_consultas(entrada, pasta, braco):
    _rodar(Servico(braco), entrada, pasta, amostra=3)
    assert len(_gravadas(pasta, braco)) == 3


# As três de cada metade que `random.Random(2027).sample` tira da lista dos ids em ordem, anotadas à mão. As três
# primeiras pelo id seriam 02, 03 e 04 no teste, e 01, 05 e 08 no desenvolvimento.
@pytest.mark.parametrize("opcao, sorteadas", [
    ("amostra", {"ato-02", "ato-03", "ato-06"}), ("piloto", {"ato-01", "ato-05", "ato-11"})])
def test_as_consultas_sao_as_do_sorteio_com_a_semente_2027(entrada, pasta, braco, opcao, sorteadas):
    _rodar(Servico(braco), entrada, pasta, **{opcao: 3})
    assert set(_gravadas(pasta, braco)) == sorteadas


# Com doze atos, mais de uma semente tira o mesmo trio do desenvolvimento. Com 800, o trio só sai da semente certa. As
# metades vêm do `sha256` de cada ementa, calculado fora do estudo, e o trio, de `random.Random(2027).sample`.
@pytest.mark.parametrize("opcao, sorteadas", [
    ("amostra", {"ato-070", "ato-100", "ato-456"}), ("piloto", {"ato-085", "ato-125", "ato-498"})])
def test_a_semente_do_sorteio_e_a_mesma_na_rodada_e_no_piloto(entrada_de_800, pasta, braco, opcao, sorteadas):
    _rodar(Servico(braco, lambda pedido: em_ordem_certa()), entrada_de_800, pasta, **{opcao: 3})
    assert set(_gravadas(pasta, braco)) == sorteadas


def test_sem_dizer_a_amostra_a_rodada_tem_300_consultas(entrada_de_800, pasta, braco):
    resumo = _rodar(Servico(braco, lambda pedido: em_ordem_certa()), entrada_de_800, pasta, teto=1)
    assert (resumo["gravadas"], resumo["faltam"]) == (1, 299)


def test_o_corpo_do_pedido_ao_ollama(entrada, pasta):
    servico = Servico("local")
    _rodar(servico, entrada, pasta, amostra=1)
    [(metodo, endereco, corpo)] = servico.requisicoes
    assert (metodo, endereco) == ("POST", "http://127.0.0.1:11434/api/chat")
    assert corpo == {
        "model": "gemma4:e4b", "stream": False, "options": {"temperature": 0, "seed": 2027},
        "messages": [{"role": "system", "content": servico.sistemas[0]}, {"role": "user", "content": servico.pedidos[0]}]}


@pytest.mark.parametrize("servidor, endereco", [
    ("http://localhost:9999/", "http://localhost:9999/api/chat"), ("localhost:9999", "http://localhost:9999/api/chat"),
    ("", "http://127.0.0.1:11434/api/chat")])
def test_o_ambiente_escolhe_o_servidor_e_o_modelo_do_braco_local(entrada, pasta, monkeypatch, servidor, endereco):
    monkeypatch.setenv("OLLAMA_HOST", servidor)
    monkeypatch.setenv("ESTUDO_LLM", "outro:1b")
    servico = Servico("local")
    _rodar(servico, entrada, pasta, amostra=1)
    assert servico.requisicoes[0][1] == endereco and servico.requisicoes[0][2]["model"] == "outro:1b"


def test_o_pedido_ao_ollama_espera_no_maximo_300_segundos(entrada, pasta):
    servico = Servico("local")
    _rodar(servico, entrada, pasta, amostra=1)
    assert servico.tempos == [300]


@pytest.fixture
def sem_o_que_sai(monkeypatch):
    """Tira do ambiente do teste o que quem o roda já tinha e o processo não recebe."""
    for nome in list(os.environ):
        if nome.startswith(("ANTHROPIC_", "CLAUDE")) or nome in ("MAX_THINKING_TOKENS", "DISABLE_INTERLEAVED_THINKING"):
            monkeypatch.delenv(nome)


# Os testes do ambiente comparam os nomes e, à parte, só os valores que eles mesmos puseram: a falha de uma comparação do
# ambiente inteiro mostraria o valor de cada variável de quem roda a suíte.
def test_o_processo_do_claude_code(entrada, pasta, monkeypatch, claude_no_caminho, sem_o_que_sai):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "x")
    monkeypatch.setenv("ANTHROPIC_AUTH_TOKEN", "x")
    monkeypatch.setenv("OUTRA_VARIAVEL", "fica")
    servico = Servico("sonnet")
    _rodar(servico, entrada, pasta, amostra=2)
    quantos = len(servico.processos)
    assert quantos == 2
    do_comando = set(os.environ) - {"ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN"}
    for processo in servico.processos:
        executavel, *argumentos = processo["argumentos"]
        assert Path(executavel).parent == claude_no_caminho and Path(executavel).stem == "claude"
        assert argumentos == [
            "-p", "--model", "claude-sonnet-5-6", "--tools", "", "--system-prompt", _partes_do_prompt()[0],
            "--effort", "medium", "--output-format", "json", "--no-session-persistence", "--disable-slash-commands",
            "--strict-mcp-config", "--setting-sources", "project"]
        assert _consulta_do(processo["entrada"].decode("utf-8")) in DO_TESTE
        assert processo["na_pasta"] == [] and processo["pasta"] != Path.cwd()
        recebidos, outra = set(processo["ambiente"]), processo["ambiente"].get("OUTRA_VARIAVEL")
        assert recebidos == do_comando and outra == "fica"
        assert processo["tempo"] == 300


def _com_valores(*nomes):
    """Cada nome com um valor postiço. Escrito ao lado do nome, o valor passaria por segredo na conferência da cópia."""
    return {nome: f"valor-de-teste-de-{nome.lower()}" for nome in nomes}


# Postas no ambiente em ordem contrária à alfabética, para o aviso não sair em ordem por acaso.
SAEM = _com_valores(
    "MAX_THINKING_TOKENS", "DISABLE_INTERLEAVED_THINKING", "CLAUDE_EFFORT", "CLAUDE_CONFIG_DIR_DE_TESTE",
    "CLAUDE_CODE_VARIAVEL_QUE_AINDA_NAO_EXISTE", "CLAUDE_CODE_USE_VERTEX", "CLAUDE_CODE_USE_POWERSHELL_TOOL",
    "CLAUDE_CODE_USE_BEDROCK", "CLAUDE_CODE_SIMPLE_SYSTEM_PROMPT", "CLAUDE_CODE_SIMPLE", "CLAUDE_CODE_EXTRA_BODY",
    "CLAUDE_CODE_EFFORT_LEVEL", "CLAUDECODE", "ANTHROPIC_MODEL", "ANTHROPIC_BASE_URL")
# As cinco primeiras são o login, a pasta dele e o que a partida no Windows pede. As outras não têm nome do Claude Code
# nem são uma das duas que saem pelo nome inteiro, mesmo quando o nome parece.
FICAM = _com_valores(
    "CLAUDE_CONFIG_DIR", "CLAUDE_CODE_GIT_BASH_PATH", "CLAUDE_CODE_OAUTH_TOKEN", "CLAUDE_CODE_OAUTH_REFRESH_TOKEN",
    "CLAUDE_CODE_OAUTH_SCOPES", "DISABLE_AUTOUPDATER", "HTTPS_PROXY", "MAX_THINKING_TOKENS_DE_TESTE", "ANTHROPICO",
    "OUTRA_ANTHROPIC_VARIAVEL", "OUTRA_CLAUDE_VARIAVEL")


def test_o_processo_sai_sem_as_variaveis_que_mudariam_o_servico(entrada, pasta, monkeypatch, claude_no_caminho,
                                                                sem_o_que_sai):
    for nome, valor in (SAEM | FICAM).items():
        monkeypatch.setenv(nome, valor)
    servico = Servico("sonnet")
    _rodar(servico, entrada, pasta, amostra=1)
    do_comando = set(os.environ) - set(SAEM)
    # Os dois processos da rodada: o da versão e o do pedido.
    recebidos = [set(ambiente) for ambiente in servico.ambientes]
    assert recebidos == [do_comando, do_comando]
    postas = FICAM | {"PATH": str(claude_no_caminho)}
    valores = [{nome: ambiente[nome] for nome in postas} for ambiente in servico.ambientes]
    assert valores == [postas, postas]


def test_a_rodada_avisa_uma_vez_os_nomes_que_tirou_e_nao_os_valores(entrada, pasta, monkeypatch, capsys,
                                                                    sem_o_que_sai):
    for nome, valor in SAEM.items():
        monkeypatch.setenv(nome, valor)
    _rodar(Servico("sonnet"), entrada, pasta, amostra=2)
    saida = capsys.readouterr()
    assert re.findall(r"[A-Z][A-Z_]*[A-Z]", saida.err) == [
        "ANTHROPIC_BASE_URL", "ANTHROPIC_MODEL", "CLAUDECODE", "CLAUDE_CODE_EFFORT_LEVEL", "CLAUDE_CODE_EXTRA_BODY",
        "CLAUDE_CODE_SIMPLE", "CLAUDE_CODE_SIMPLE_SYSTEM_PROMPT", "CLAUDE_CODE_USE_BEDROCK",
        "CLAUDE_CODE_USE_POWERSHELL_TOOL", "CLAUDE_CODE_USE_VERTEX", "CLAUDE_CODE_VARIAVEL_QUE_AINDA_NAO_EXISTE",
        "CLAUDE_CONFIG_DIR_DE_TESTE", "CLAUDE_EFFORT", "DISABLE_INTERLEAVED_THINKING", "MAX_THINKING_TOKENS"]
    assert "valor-de-teste" not in saida.out + saida.err
    assert not [arquivo.name for arquivo in pasta.iterdir() if b"valor-de-teste" in arquivo.read_bytes()]


def test_sem_variavel_para_tirar_nao_ha_aviso(entrada, pasta, capsys, sem_o_que_sai):
    _rodar(Servico("sonnet"), entrada, pasta, amostra=2)
    assert capsys.readouterr().err == ""


def test_o_modelo_pedido_no_comando_vale_nos_dois_bracos(entrada, pasta, braco, monkeypatch):
    monkeypatch.setenv("ESTUDO_LLM", "o-do-ambiente")
    servico = Servico(braco)
    _rodar(servico, entrada, pasta, amostra=1, modelo="o-do-comando")
    pedidos = [corpo["model"] for _, _, corpo in servico.requisicoes] + [
        processo["argumentos"][3] for processo in servico.processos]
    assert pedidos == ["o-do-comando"]


# -- o que a resposta vira -----------------------------------------------------------------------------------------
def test_a_resposta_certa_grava_os_mesmos_dez_na_ordem_do_modelo(entrada, pasta, braco):
    _rodar(Servico(braco), entrada, pasta)
    gravadas = _gravadas(pasta, braco)
    assert set(gravadas) == DO_TESTE
    for consulta, pedido in gravadas.items():
        assert pedido["candidatos"] == _candidatos(consulta)
        assert pedido["ordem"] == sorted(_candidatos(consulta))
        assert pedido["falha"] is False and "motivo" not in pedido
        assert pedido["segundos"] == 1.5


@pytest.mark.parametrize("texto", ["Ordem: 10,9,8,7,6,5,4,3,2,1.", "Segue a resposta.\n\nordem: 10, 9, 8, 7, 6, 5, 4, 3, 2, 1\n"])
def test_variacao_que_ainda_se_le_nao_e_falha(entrada, pasta, braco, texto):
    servico = Servico(braco, lambda pedido: texto)
    _rodar(servico, entrada, pasta)
    for pedido in servico.pedidos:
        gravada = _gravadas(pasta, braco)[_consulta_do(pedido)]
        assert gravada["ordem"] == _mostrados(pedido)[::-1] and gravada["falha"] is False


@pytest.mark.parametrize("texto, motivo", [
    ("ordem: 1, 2, 3, 4, 5, 6, 7, 8, 9, 9", "repetido"),
    ("ordem: 1, 2, 3, 4, 5, 6, 7, 8, 9", "faltando"),
    ("ordem: 0, 1, 2, 3, 4, 5, 6, 7, 8, 9", "fora de 1 a 10"),
    ("ordem: 2, 3, 4, 5, 6, 7, 8, 9, 10, 11", "fora de 1 a 10"),
    ("ordem: 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 10", "repetido"),
    ("ordem: 1, 2, 3, 4, 5, 6, 7, 8, 9, 10 porque o 1 trata do assunto", "ordem"),
    ("ordem: 1, 2, 3, 4, 5, 6, 7, 8, 9, 10\nordem: 10, 9, 8, 7, 6, 5, 4, 3, 2, 1", "mais de uma"),
    ("1, 2, 3, 4, 5, 6, 7, 8, 9, 10", "ordem"),
    ("Não consigo ordenar.", "ordem"),
])
def test_resposta_fora_do_formato_e_falha_e_vale_a_ordem_de_entrada(entrada, pasta, braco, texto, motivo):
    # Na segunda vez que visse a mesma consulta, o modelo acertaria: a falha gravada prova que não há segunda tentativa.
    vistas = set()

    def responder(pedido):
        if (consulta := _consulta_do(pedido)) in vistas:
            return em_ordem_alfabetica(pedido)
        vistas.add(consulta)
        return texto

    _rodar(Servico(braco, responder), entrada, pasta, amostra=2)
    gravadas = _gravadas(pasta, braco)
    assert len(gravadas) == 2
    for consulta, pedido in gravadas.items():
        assert pedido["falha"] is True and motivo in pedido["motivo"]
        assert pedido["ordem"] == pedido["candidatos"] == _candidatos(consulta)
        assert pedido["tokens_saida"] > 0 and pedido["segundos"] == 1.5


def test_a_resposta_vazia_do_modelo_local_e_falha(entrada, pasta):
    _rodar(Servico("local", lambda pedido: ""), entrada, pasta, amostra=1)
    [pedido] = _gravadas(pasta, "local").values()
    assert pedido["falha"] is True


def test_as_medidas_do_ollama_saem_da_resposta(entrada, pasta):
    _rodar(Servico("local"), entrada, pasta, amostra=1)
    [pedido] = _gravadas(pasta, "local").values()
    assert (pedido["tokens_entrada"], pedido["tokens_saida"]) == (2100, 32)
    assert "custo_usd" not in pedido and "tokens_de_raciocinio" not in pedido


def test_as_medidas_do_claude_code_saem_da_resposta(entrada, pasta):
    servico = Servico("sonnet")
    servico.saida_do_claude["usage"]["cache_read_input_tokens"] = 500
    servico.saida_do_claude["modelUsage"]["claude-sonnet-5-6"]["thinkingTokens"] = 70
    servico.saida_do_claude["modelUsage"]["claude-haiku-5-5"] = {"thinkingTokens": 5}
    _rodar(servico, entrada, pasta, amostra=1)
    [pedido] = _gravadas(pasta, "sonnet").values()
    medidas = ("tokens_entrada", "tokens_saida", "custo_usd", "tokens_de_raciocinio", "modelo")
    assert [pedido[campo] for campo in medidas] == [1519, 4, 0.004112, 75, "claude-haiku-5-5,claude-sonnet-5-6"]
    assert "sessao-1" not in (pasta / "llm_reordenar_sonnet.jsonl").read_text(encoding="utf-8")


# -- a ficha -------------------------------------------------------------------------------------------------------
def test_a_ficha_da_rodada(entrada, pasta, retrato, braco):
    respostas = iter(["não sei"])
    _rodar(Servico(braco, lambda pedido: next(respostas, None) or em_ordem_alfabetica(pedido)), entrada, pasta)
    ficha = dados.ler_cache_llm(pasta, braco)[1]
    equipamento = ficha.pop("equipamento")
    assert isinstance(equipamento, str) and equipamento
    assert ficha == {
        "braco": braco, "metodo_de_entrada": "rrf", "insumos": dados.insumos(retrato),
        "sha256_prompt": ficha["sha256_prompt"], "data": "2026-12-25T12:00:00+00:00"} | {
        "local": {
            "modelo": "gemma4:e4b",
            "servico": {"nome": "Ollama", "modelo": "gemma4:e4b", "temperature": 0, "seed": 2027},
            "totais": {"consultas_pedidas": 8, "consultas_gravadas": 8, "falhas": 1, "tokens_entrada": 16800,
                       "tokens_saida": 256, "segundos": 12.0}},
        "sonnet": {
            "modelo": "claude-sonnet-5-6",
            "servico": {"nome": "Claude Code", "modelo": "claude-sonnet-5-6", "esforco": "medium",
                        "versao": "2.1.358 (Claude Code)"},
            "totais": {"consultas_pedidas": 8, "consultas_gravadas": 8, "falhas": 1, "tokens_entrada": 8152,
                       "tokens_saida": 32, "segundos": 12.0, "custo_usd": 0.032896, "tokens_de_raciocinio": 0}},
    }[braco]


def _que_responde_com_outro_modelo(braco, responder=em_ordem_alfabetica):
    """O serviço em que o modelo que responde não tem o nome do que foi pedido."""
    servico = Servico(braco, responder)
    servico.saida_do_ollama["model"] = "respondeu:1b"
    servico.saida_do_claude["modelUsage"] = {"respondeu:1b": {"thinkingTokens": 0}}
    return servico


def test_o_modelo_da_linha_e_o_da_ficha_sao_o_que_respondeu(entrada, pasta, braco):
    _rodar(_que_responde_com_outro_modelo(braco), entrada, pasta, amostra=1)
    [linha], ficha = dados.ler_cache_llm(pasta, braco)
    assert (linha["modelo"], ficha["modelo"]) == ("respondeu:1b", "respondeu:1b")
    assert ficha["servico"]["modelo"] == {"local": "gemma4:e4b", "sonnet": "claude-sonnet-5-6"}[braco]


def test_a_ficha_da_rodada_incompleta_separa_as_consultas_pedidas_das_gravadas(entrada, pasta, braco):
    _rodar(Servico(braco), entrada, pasta, teto=3)
    totais = dados.ler_cache_llm(pasta, braco)[1]["totais"]
    assert (totais["consultas_pedidas"], totais["consultas_gravadas"]) == (8, 3)


def test_a_ficha_nao_traz_caminho_usuario_nem_maquina(entrada, pasta, tmp_path, monkeypatch, braco):
    monkeypatch.setenv("USERNAME", "fulana-de-teste")
    monkeypatch.setenv("COMPUTERNAME", "maquina-de-teste")
    monkeypatch.setattr("platform.node", lambda: "maquina-de-teste")
    _rodar(Servico(braco), entrada, pasta, amostra=1)
    escrito = (pasta / f"llm_reordenar_{braco}.json").read_text(encoding="utf-8")
    assert "fulana-de-teste" not in escrito and "maquina-de-teste" not in escrito
    assert tmp_path.name not in escrito and "\\" not in escrito and "11434" not in escrito


def _publicar(pasta, retrato):
    """Copia o cache da rodada para dentro do retrato, como a publicação faz."""
    (retrato / "cache").mkdir()
    for arquivo in pasta.iterdir():
        (retrato / "cache" / arquivo.name).write_bytes(arquivo.read_bytes())


def test_o_cache_da_rodada_passa_na_validacao_ate_o_prompt_mudar(entrada, pasta, retrato, tmp_path, monkeypatch, braco):
    prompt = tmp_path / "reordenar.txt"
    prompt.write_bytes(dados.PROMPT_DO_LLM.read_bytes())
    monkeypatch.setattr(dados, "PROMPT_DO_LLM", prompt)
    _rodar(Servico(braco), entrada, pasta)
    _publicar(pasta, retrato)
    assert dados.validar_dados(retrato) == []
    prompt.write_bytes(prompt.read_bytes() + b"\n")
    [problema] = dados.validar_dados(retrato)
    assert "cache velho" in problema and "prompt" in problema


def test_cache_de_antes_de_a_tabela_mudar_e_velho(entrada, pasta, retrato, braco):
    _rodar(Servico(braco), entrada, pasta)
    _publicar(pasta, retrato)
    atos = dados.ler_atos(retrato)
    dados.gravar_atos(retrato, [atos[0] | {"titulo": "Outro título"}, *atos[1:]])
    velhos = [problema for problema in dados.validar_dados(retrato) if "cache velho" in problema]
    assert len(velhos) == 1 and "atos.csv" in velhos[0]


# -- o ranking de entrada que não serve ----------------------------------------------------------------------------
@pytest.mark.parametrize("ranking, pedaco", [
    ({}, "ato-"), ({id_: [(ato, 1.0) for ato in ATOS[:9]] for id_ in ATOS}, "9 candidatos"),
    ({id_: [(f"alheio-{n}", 1.0) for n in range(10)] for id_ in ATOS}, "alheio-0")],
    ids=["sem a consulta", "com menos de dez", "com ato de fora da população"])
def test_ranking_de_entrada_que_nao_serve_e_recusado_antes_do_primeiro_pedido(tmp_path, retrato, pasta, braco, ranking,
                                                                              pedaco):
    dados.gravar_ranking(tmp_path / "r.csv.gz", ranking)
    with pytest.raises(ValueError, match=pedaco):
        _rodar(Servico(braco), tmp_path / "r.csv.gz", pasta)
    assert _gravadas(pasta, braco) == {}


# -- o erro do serviço ---------------------------------------------------------------------------------------------
def _erro_http(codigo):
    return HTTPError("http://127.0.0.1:11434/api/chat", codigo, "erro", None, None)


def _claude(codigo=0, **troca):
    return codigo, json.dumps(SAIDA_DO_CLAUDE | {"result": em_ordem_certa()} | troca).encode()


def em_ordem_certa():
    return "ordem: 1, 2, 3, 4, 5, 6, 7, 8, 9, 10"


SEM_USO = {chave: valor for chave, valor in SAIDA_DO_CLAUDE.items() if chave != "usage"}
ERROS = {
    "local, rede": ("local", URLError("conexão recusada")),
    "local, conexão cortada": ("local", RemoteDisconnected("o servidor fechou a conexão")),
    "local, resposta cortada no meio": ("local", IncompleteRead(b"")),
    "local, tempo esgotado": ("local", TimeoutError("timed out")),
    "local, HTTP 500": ("local", _erro_http(500)),
    "local, HTTP 404": ("local", _erro_http(404)),
    "local, resposta que não é JSON": ("local", b"<html>"),
    "local, resposta sem a mensagem": ("local", b'{"error": "sem modelo"}'),
    "sonnet, saída 1": ("sonnet", _claude(1)),
    "sonnet, is_error": ("sonnet", _claude(is_error=True)),
    "sonnet, saída que não é JSON": ("sonnet", (0, b"Limite do plano atingido")),
    "sonnet, JSON que não é objeto": ("sonnet", (0, b"[]")),
    "sonnet, saída vazia": ("sonnet", (0, b"")),
    "sonnet, result vazio": ("sonnet", _claude(result="")),
    "sonnet, result só com espaço": ("sonnet", _claude(result=" \n")),
    "sonnet, sem o uso": ("sonnet", (0, json.dumps(SEM_USO).encode())),
    "sonnet, tempo esgotado": ("sonnet", subprocess.TimeoutExpired("claude", 300)),
    "sonnet, programa que não abre": ("sonnet", PermissionError("acesso negado")),
}
ERRO_DE = {"local": URLError("conexão recusada"), "sonnet": _claude(1)}


def _com_erros(braco, quando):
    """O serviço que erra nos pedidos de número `quando`, contados desde o primeiro, e acerta nos outros."""
    contagem = iter(range(1, 1000))
    return Servico(braco, lambda pedido: ERRO_DE[braco] if next(contagem) in quando else em_ordem_alfabetica(pedido))


@pytest.mark.parametrize("do_braco, erro", ERROS.values(), ids=ERROS)
def test_erro_do_servico_nao_e_gravado_e_a_rodada_segue(entrada, pasta, capsys, do_braco, erro):
    respostas = iter([erro])
    servico = Servico(do_braco, lambda pedido: next(respostas, None) or em_ordem_alfabetica(pedido))
    resumo = _rodar(servico, entrada, pasta)
    com_erro = _consulta_do(servico.pedidos[0])
    gravadas = _gravadas(pasta, do_braco)
    assert set(gravadas) == DO_TESTE - {com_erro}
    assert not any(pedido["falha"] for pedido in gravadas.values())
    assert (resumo["erros"], resumo["faltam"]) == (1, 1)
    assert com_erro in capsys.readouterr().err


@pytest.mark.parametrize("erro, motivo", [
    (_claude(1, is_error=True, result="Limite do plano atingido"), "Limite do plano atingido"), ((1, b""), "sem login")],
    ids=["na saída padrão", "na saída de erro"])
def test_o_motivo_que_o_claude_code_da_aparece_na_mensagem(entrada, pasta, capsys, erro, motivo):
    _rodar(Servico("sonnet", lambda pedido: erro), entrada, pasta, amostra=1)
    assert motivo in capsys.readouterr().err


def test_tres_erros_seguidos_param_a_rodada_e_dizem_quantas_faltam(entrada, pasta, braco):
    with pytest.raises(llm.RodadaInterrompida, match="faltam 6 consultas"):
        _rodar(_com_erros(braco, {2, 4, 5, 6}), entrada, pasta)
    assert len(_gravadas(pasta, braco)) == 2


def test_tres_erros_desde_o_comeco_nao_deixam_cache(entrada, pasta, braco):
    with pytest.raises(llm.RodadaInterrompida, match="faltam 8 consultas"):
        _rodar(_com_erros(braco, range(1, 9)), entrada, pasta)
    assert _gravadas(pasta, braco) == {}


def test_dois_erros_e_um_acerto_nao_param(entrada, pasta, braco):
    resumo = _rodar(_com_erros(braco, {1, 2, 4, 5, 7, 8}), entrada, pasta)
    assert (len(_gravadas(pasta, braco)), resumo["erros"], resumo["faltam"]) == (2, 6, 6)


def test_falha_do_modelo_nao_conta_como_erro_do_servico(entrada, pasta, braco):
    resumo = _rodar(Servico(braco, lambda pedido: "não sei"), entrada, pasta)
    assert len(_gravadas(pasta, braco)) == 8 and resumo["erros"] == 0


def test_sem_o_claude_code_o_braco_sonnet_para_e_diz_o_que_falta(entrada, pasta, tmp_path, monkeypatch):
    monkeypatch.setenv("PATH", str(tmp_path / "vazia"))
    with pytest.raises(llm.RodadaInterrompida, match="falta o Claude Code"):
        _rodar(Servico("sonnet"), entrada, pasta)
    _rodar(Servico("local"), entrada, pasta)
    assert len(_gravadas(pasta, "local")) == 8


# -- a retomada e o teto -------------------------------------------------------------------------------------------
def _outro_modelo(pedido):
    """O modelo postiço que prefere os atos na ordem contrária à do id."""
    return "ordem: " + ", ".join(em_ordem_alfabetica(pedido).removeprefix("ordem: ").split(", ")[::-1])


def test_a_retomada_pede_so_o_que_falta(entrada, pasta, braco):
    primeira = _com_erros(braco, {3, 4})
    _rodar(primeira, entrada, pasta)
    antes = _gravadas(pasta, braco)
    faltavam = DO_TESTE - set(antes)
    assert len(faltavam) == 2
    resumo = _rodar(Servico(braco, _outro_modelo), entrada, pasta)
    depois = _gravadas(pasta, braco)
    assert {id_: depois[id_] for id_ in antes} == antes
    assert {id_: depois[id_]["ordem"] for id_ in faltavam} == {
        id_: sorted(_candidatos(id_), reverse=True) for id_ in faltavam}
    assert resumo["faltam"] == 0
    assert dados.ler_cache_llm(pasta, braco)[1]["totais"]["consultas_gravadas"] == 8


def test_a_falha_do_modelo_tambem_nao_e_pedida_de_novo(entrada, pasta, braco):
    _rodar(Servico(braco, lambda pedido: "não sei"), entrada, pasta)
    _rodar(Servico(braco), entrada, pasta)
    assert all(pedido["falha"] for pedido in _gravadas(pasta, braco).values())


def test_o_teto_para_a_rodada_e_a_retomada_a_completa(entrada, pasta, braco):
    resumo = _rodar(Servico(braco), entrada, pasta, teto=3)
    assert (len(_gravadas(pasta, braco)), resumo["faltam"]) == (3, 5)
    _rodar(Servico(braco), entrada, pasta, teto=5)
    assert set(_gravadas(pasta, braco)) == DO_TESTE


def test_o_erro_do_servico_conta_no_teto(entrada, pasta, braco):
    resumo = _rodar(_com_erros(braco, {1, 2}), entrada, pasta, teto=3)
    assert (len(_gravadas(pasta, braco)), resumo["faltam"]) == (1, 7)


def test_a_ficha_da_retomada_guarda_o_comeco_e_as_duas_versoes_do_claude_code(entrada, pasta):
    _rodar(Servico("sonnet"), entrada, pasta, teto=3)
    segunda = Servico("sonnet")
    segunda.versao = "2.1.400 (Claude Code)"
    depois = datetime(2026, 12, 26, 9, 0, tzinfo=UTC)
    _rodar(segunda, entrada, pasta, agora=lambda: depois)
    ficha = dados.ler_cache_llm(pasta, "sonnet")[1]
    assert ficha["data"] == "2026-12-25T12:00:00+00:00"
    assert ficha["servico"]["versao"] == "2.1.358 (Claude Code), 2.1.400 (Claude Code)"


def test_a_retomada_de_rodada_feita_com_outra_coisa_e_recusada(entrada, pasta, retrato, tmp_path, monkeypatch, braco):
    """Senão, a ficha nova diria que as linhas velhas são do prompt, da tabela ou do modelo de agora."""
    _rodar(Servico(braco), entrada, pasta, teto=3)
    antes = {arquivo.name: arquivo.read_bytes() for arquivo in pasta.iterdir()}

    def recusa(pedaco, **opcoes):
        with pytest.raises(llm.RodadaInterrompida, match=pedaco):
            _rodar(Servico(braco), entrada, pasta, **opcoes)
        assert {arquivo.name: arquivo.read_bytes() for arquivo in pasta.iterdir()} == antes

    recusa("servico", modelo="outro")
    with pytest.raises(llm.RodadaInterrompida, match="metodo_de_entrada"):
        llm.reordenar(braco, entrada, "bm25", saida=pasta, **Servico(braco).fronteira)
    prompt = tmp_path / "reordenar.txt"
    prompt.write_bytes(dados.PROMPT_DO_LLM.read_bytes() + b"\n")
    with monkeypatch.context() as troca:
        troca.setattr(dados, "PROMPT_DO_LLM", prompt)
        recusa("sha256_prompt")
    atos = dados.ler_atos(retrato)
    dados.gravar_atos(retrato, [atos[0] | {"titulo": "Outro título"}, *atos[1:]])
    recusa("insumos")


def test_a_retomada_com_outros_candidatos_ou_outra_amostra_e_recusada(entrada, pasta, braco):
    _rodar(Servico(braco), entrada, pasta)
    antes = _gravadas(pasta, braco)
    with pytest.raises(llm.RodadaInterrompida, match="amostra"):
        _rodar(Servico(braco), entrada, pasta, amostra=2)
    dados.gravar_ranking(entrada, {id_: [(ato, float(n)) for n, ato in enumerate(ATOS)] for id_ in ATOS})
    with pytest.raises(llm.RodadaInterrompida, match="candidatos"):
        _rodar(Servico(braco), entrada, pasta)
    assert _gravadas(pasta, braco) == antes


# -- a linha de comando --------------------------------------------------------------------------------------------
def _comando(servico, *argumentos):
    return llm.main(["--braco", servico.braco, *map(str, argumentos)], **servico.fronteira)


def _rodada(servico, entrada, *argumentos):
    return _comando(servico, "--entrada", entrada, "--metodo", "rrf", *argumentos)


@pytest.fixture
def rodadas(tmp_path, monkeypatch):
    """A pasta das rodadas, dentro da de `GRAPHRAG_DADOS`."""
    monkeypatch.setenv("GRAPHRAG_DADOS", str(tmp_path / "privado"))
    return tmp_path / "privado" / "estudo" / "rodadas"


def test_o_comando_grava_a_rodada_na_pasta_do_braco(entrada, rodadas, capsys, braco):
    assert _rodada(Servico(braco), entrada) == 0
    assert set(_gravadas(rodadas / f"llm_{braco}", braco)) == DO_TESTE
    assert [pasta.name for pasta in rodadas.iterdir()] == [f"llm_{braco}"]
    assert "faltam 0 consultas" in capsys.readouterr().out


def test_sem_dizer_a_amostra_o_comando_roda_300_consultas(entrada_de_800, rodadas, capsys, braco):
    assert _rodada(Servico(braco, lambda pedido: em_ordem_certa()), entrada_de_800, "--teto-chamadas", 1) == 0
    assert "faltam 299 consultas" in capsys.readouterr().out


def test_as_opcoes_do_comando(entrada, rodadas, pasta, capsys, braco):
    servico = Servico(braco)
    assert _rodada(servico, entrada, "--saida", pasta, "--amostra", 6, "--teto-chamadas", 2, "--modelo", "outro") == 0
    assert len(_gravadas(pasta, braco)) == 2 and not rodadas.exists()
    assert dados.ler_cache_llm(pasta, braco)[1]["servico"]["modelo"] == "outro"
    assert "faltam 4 consultas" in capsys.readouterr().out


def test_o_comando_sai_com_1_depois_de_tres_erros_seguidos(entrada, rodadas, capsys, braco):
    assert _rodada(_com_erros(braco, {2, 3, 4}), entrada) == 1
    assert "faltam 7 consultas" in capsys.readouterr().err


def test_o_comando_sai_com_1_quando_a_entrada_nao_existe(tmp_path, retrato, rodadas, capsys, braco):
    assert _rodada(Servico(braco), tmp_path / "nenhum.csv.gz") == 1
    assert "nenhum.csv.gz" in capsys.readouterr().err


def test_o_comando_sem_o_claude_code_sai_com_1_e_diz_o_que_falta(entrada, rodadas, tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("PATH", str(tmp_path / "vazia"))
    assert _rodada(Servico("sonnet"), entrada) == 1
    assert _comando(Servico("sonnet"), "--sonda") == 1
    assert capsys.readouterr().err.count("falta o Claude Code") == 2


@pytest.mark.parametrize("argumentos", [
    ["--entrada", "x.csv.gz"], ["--metodo", "rrf"], ["--entrada", "x", "--metodo", "rrf", "--piloto", "2", "--amostra", "2"],
    ["--entrada", "x", "--metodo", "rrf", "--piloto", "0"], ["--entrada", "x", "--metodo", "rrf", "--teto-chamadas", "0"]],
    ids=["sem o metodo", "sem a entrada", "piloto e amostra juntos", "piloto de zero", "teto de zero"])
def test_argumentos_que_o_comando_recusa(argumentos, braco):
    with pytest.raises(SystemExit) as saida:
        _comando(Servico(braco), *argumentos)
    assert saida.value.code == 2


# -- o piloto ------------------------------------------------------------------------------------------------------
def test_o_piloto_so_tem_consultas_de_desenvolvimento_e_fica_em_outra_pasta(entrada, rodadas, braco):
    assert _rodada(Servico(braco), entrada, "--piloto", 30) == 0
    assert _rodada(Servico(braco), entrada) == 0
    assert set(_gravadas(rodadas / f"llm_{braco}_piloto", braco)) == DO_DESENVOLVIMENTO
    assert set(_gravadas(rodadas / f"llm_{braco}", braco)) == DO_TESTE


def test_o_piloto_para_no_numero_de_consultas_pedido(entrada, rodadas, braco):
    _rodada(Servico(braco), entrada, "--piloto", 2)
    assert len(_gravadas(rodadas / f"llm_{braco}_piloto", braco)) == 2


def test_o_piloto_imprime_as_falhas_os_erros_e_as_medias(entrada, rodadas, capsys):
    respostas = iter(["não sei", ERRO_DE["local"]])
    servico = Servico("local")

    def responder(pedido):
        # Cada resposta leva um segundo e cem tokens a mais que a anterior.
        servico.hora += len(servico.pedidos) - 1
        servico.saida_do_ollama["prompt_eval_count"] = 2000 + 100 * len(servico.pedidos)
        return next(respostas, None) or em_ordem_alfabetica(pedido)

    servico.responder = responder
    assert _rodada(servico, entrada, "--piloto", 4) == 0
    saida = capsys.readouterr().out
    # As gravadas são a 1ª, a 3ª e a 4ª: 1,5, 3,5 e 4,5 segundos; 2100, 2300 e 2400 tokens.
    assert "falhas: 1\n" in saida and "erros do serviço: 1\n" in saida
    assert "média de segundos: 3.17\n" in saida and "média de tokens de entrada: 2267\n" in saida


def test_o_piloto_em_que_nada_se_grava_nao_tem_media(entrada, rodadas, capsys, braco):
    assert _rodada(_com_erros(braco, {1, 2}), entrada, "--piloto", 2) == 0
    saida = capsys.readouterr().out
    assert "erros do serviço: 2\n" in saida and "média de segundos: sem medida\n" in saida


def test_o_cache_do_piloto_nao_passa_na_validacao(entrada, rodadas, retrato, braco):
    _rodada(Servico(braco), entrada, "--piloto", 4)
    _publicar(rodadas / f"llm_{braco}_piloto", retrato)
    [problema] = dados.validar_dados(retrato)
    assert "piloto" in problema


def test_a_rodada_nao_retoma_a_pasta_de_um_piloto(entrada, pasta, braco):
    """Nem o piloto que não gravou consulta nenhuma do teste pode emprestar a pasta dele."""
    _rodar(Servico(braco), entrada, pasta, piloto=2)
    antes = _gravadas(pasta, braco)
    with pytest.raises(llm.RodadaInterrompida, match="piloto"):
        _rodar(Servico(braco), entrada, pasta)
    assert _gravadas(pasta, braco) == antes


# -- a sonda -------------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("do_braco, medidas", [
    ("sonnet", ["1019", "4", "claude-sonnet-5-6"]), ("local", ["2100", "32", "gemma4:e4b"])])
def test_a_sonda_faz_um_pedido_so_imprime_a_resposta_e_nao_grava(rodadas, tmp_path, capsys, monkeypatch, do_braco, medidas):
    monkeypatch.setenv("ESTUDO_DADOS", str(tmp_path / "sem-retrato"))
    antes = sorted(tmp_path.rglob("*"))
    servico = Servico(do_braco, lambda pedido: "ok")
    assert _comando(servico, "--sonda") == 0
    assert servico.pedidos == ["Responda só com a palavra: ok"] and servico.sistemas == [_partes_do_prompt()[0]]
    linhas = capsys.readouterr().out.splitlines()
    assert [linha.split(": ", 1)[1] for linha in linhas] == ["ok", *medidas]
    assert sorted(tmp_path.rglob("*")) == antes


def test_a_sonda_imprime_o_modelo_que_respondeu(rodadas, capsys, braco):
    assert _comando(_que_responde_com_outro_modelo(braco, lambda pedido: "ok"), "--sonda") == 0
    assert "modelo: respondeu:1b\n" in capsys.readouterr().out


def test_a_sonda_com_erro_do_servico_sai_com_1(rodadas, capsys, braco):
    assert _comando(Servico(braco, lambda pedido: ERRO_DE[braco]), "--sonda") == 1
    assert "erro do serviço" in capsys.readouterr().err


# -- a troca do arquivo negada-------------------------------------------------------------------------------------
# No Windows, a troca do cache pelo arquivo novo é negada enquanto outro programa tem o cache aberto.
@pytest.fixture
def parede(monkeypatch):
    """A hora e a espera postiças: dormir só adianta a hora, que vem na posição 0."""
    hora = [0.0]

    def dormir(segundos):
        hora[0] += segundos
        assert hora[0] < 60, "a troca está sendo repetida sem fim"

    monkeypatch.setattr(time, "sleep", dormir)
    monkeypatch.setattr(time, "monotonic", lambda: hora[0])
    return hora


def _negar_a_troca(monkeypatch, braco, enquanto, erro=None):
    """A troca que põe o cache no lugar falha enquanto `enquanto()` disser que sim. As outras seguem."""
    trocar = os.replace

    def negada(origem, destino):
        if Path(destino).name == dados.cache_llm(braco) and enquanto():
            raise erro or PermissionError(errno.EACCES, "Acesso negado")
        trocar(origem, destino)

    monkeypatch.setattr(os, "replace", negada)


def _nas_primeiras(vezes):
    contagem = itertools.count()
    return lambda: next(contagem) < vezes


def _arquivos_do_cache(pasta, braco):
    """Os bytes das linhas e da ficha."""
    caminho = pasta / dados.cache_llm(braco)
    return caminho.read_bytes(), caminho.with_suffix(".json").read_bytes()


def test_a_troca_negada_duas_vezes_nao_derruba_a_rodada_nem_repete_consulta(
        entrada, pasta, parede, monkeypatch, capsys, braco):
    _negar_a_troca(monkeypatch, braco, _nas_primeiras(2))
    servico = Servico(braco)
    assert _rodada(servico, entrada, "--saida", pasta) == 0
    assert sorted(map(_consulta_do, servico.pedidos)) == sorted(DO_TESTE)
    assert set(_gravadas(pasta, braco)) == DO_TESTE
    assert "faltam 0 consultas" in capsys.readouterr().out


def test_o_cache_preso_por_tres_segundos_nao_derruba_a_rodada(entrada, pasta, parede, monkeypatch, braco):
    _negar_a_troca(monkeypatch, braco, lambda: parede[0] < 3)
    servico = Servico(braco)
    assert _rodada(servico, entrada, "--saida", pasta) == 0
    assert len(servico.pedidos) == 8
    assert set(_gravadas(pasta, braco)) == DO_TESTE


def test_a_troca_negada_nao_muda_um_byte_dos_arquivos(entrada, tmp_path, parede, monkeypatch, braco):
    sem_erro, com_erro = tmp_path / "sem_erro", tmp_path / "com_erro"
    assert _rodada(Servico(braco), entrada, "--saida", sem_erro) == 0
    _negar_a_troca(monkeypatch, braco, _nas_primeiras(2))
    assert _rodada(Servico(braco), entrada, "--saida", com_erro) == 0
    assert _arquivos_do_cache(com_erro, braco) == _arquivos_do_cache(sem_erro, braco)


def test_a_troca_negada_sem_fim_sai_com_erro_em_ate_10_segundos_com_o_cache_anterior_inteiro(
        entrada, pasta, parede, monkeypatch, capsys, braco):
    assert _rodada(Servico(braco), entrada, "--saida", pasta, "--teto-chamadas", 3) == 0
    antes = (pasta / dados.cache_llm(braco)).read_bytes()
    _negar_a_troca(monkeypatch, braco, lambda: True)
    servico = Servico(braco)
    assert _rodada(servico, entrada, "--saida", pasta) == 1
    assert 3 <= parede[0] <= 10, "o erro sobe depois de insistir por alguns segundos, e não passa de 10"
    assert (pasta / dados.cache_llm(braco)).read_bytes() == antes
    assert len(servico.pedidos) == 1
    assert "Acesso negado" in capsys.readouterr().err


def test_outro_erro_de_disco_na_troca_sobe_na_primeira_vez(entrada, pasta, parede, monkeypatch, capsys, braco):
    assert _rodada(Servico(braco), entrada, "--saida", pasta, "--teto-chamadas", 3) == 0
    antes = (pasta / dados.cache_llm(braco)).read_bytes()
    # Só a primeira troca falha: quem repetisse gravaria na segunda e sairia com 0.
    _negar_a_troca(monkeypatch, braco, _nas_primeiras(1), OSError(errno.ENOSPC, "Disco cheio"))
    servico = Servico(braco)
    assert _rodada(servico, entrada, "--saida", pasta) == 1
    assert parede[0] == 0
    assert (pasta / dados.cache_llm(braco)).read_bytes() == antes
    assert len(servico.pedidos) == 1
    assert "Disco cheio" in capsys.readouterr().err


# As três consultas do sorteio com a resposta fora do formato: a ordem é a de entrada, e o motivo leva acento e aspas
# angulares, que vão para o arquivo como estão.
LINHAS_DE_TRES_FALHAS = (
    '{"consulta_id": "ato-02", '
    '"candidatos": ["ato-02", "ato-03", "ato-04", "ato-05", "ato-06", "ato-07", "ato-08", "ato-09", "ato-10", "ato-11"], '
    '"ordem": ["ato-02", "ato-03", "ato-04", "ato-05", "ato-06", "ato-07", "ato-08", "ato-09", "ato-10", "ato-11"], '
    '"falha": true, "motivo": "falta a linha «ordem: ...» só com os números", "tokens_entrada": 2100, '
    '"tokens_saida": 32, "segundos": 1.5, "modelo": "gemma4:e4b"}\n'
    '{"consulta_id": "ato-03", '
    '"candidatos": ["ato-03", "ato-04", "ato-05", "ato-06", "ato-07", "ato-08", "ato-09", "ato-10", "ato-11", "ato-12"], '
    '"ordem": ["ato-03", "ato-04", "ato-05", "ato-06", "ato-07", "ato-08", "ato-09", "ato-10", "ato-11", "ato-12"], '
    '"falha": true, "motivo": "falta a linha «ordem: ...» só com os números", "tokens_entrada": 2100, '
    '"tokens_saida": 32, "segundos": 1.5, "modelo": "gemma4:e4b"}\n'
    '{"consulta_id": "ato-06", '
    '"candidatos": ["ato-06", "ato-07", "ato-08", "ato-09", "ato-10", "ato-11", "ato-12", "ato-01", "ato-02", "ato-03"], '
    '"ordem": ["ato-06", "ato-07", "ato-08", "ato-09", "ato-10", "ato-11", "ato-12", "ato-01", "ato-02", "ato-03"], '
    '"falha": true, "motivo": "falta a linha «ordem: ...» só com os números", "tokens_entrada": 2100, '
    '"tokens_saida": 32, "segundos": 1.5, "modelo": "gemma4:e4b"}\n'
)


def test_sem_erro_as_linhas_do_cache_saem_byte_a_byte(entrada, pasta):
    assert _rodada(Servico("local", lambda pedido: "não sei"), entrada, "--saida", pasta, "--amostra", 3) == 0
    assert (pasta / dados.cache_llm("local")).read_bytes() == LINHAS_DE_TRES_FALHAS.encode("utf-8")
    assert sorted(arquivo.name for arquivo in pasta.iterdir()) == ["llm_reordenar_local.json", "llm_reordenar_local.jsonl"]


# -- rank_llm ------------------------------------------------------------------------------------------------------
def _so_os_atos(ranking):
    return {consulta: [ato for ato, _ in lista] for consulta, lista in ranking.items()}


def test_rank_llm_devolve_a_entrada_e_a_ordem_do_modelo(tmp_path, braco):
    linhas = [
        {"consulta_id": "q1", "candidatos": ["a", "b", "c"], "ordem": ["c", "a", "b"], "falha": False,
         "tokens_entrada": 9, "tokens_saida": 3, "segundos": 1.0},
        {"consulta_id": "q2", "candidatos": ["c", "b", "a"], "ordem": ["c", "b", "a"], "falha": True,
         "motivo": "número repetido", "tokens_entrada": 9, "tokens_saida": 3, "segundos": 1.0}]
    (tmp_path / f"llm_reordenar_{braco}.jsonl").write_text(
        "".join(json.dumps(linha) + "\n" for linha in linhas), encoding="utf-8")
    dados.gravar_json(tmp_path / f"llm_reordenar_{braco}.json", {"braco": braco})
    entrada, reordenado = llm.rank_llm(tmp_path, braco)
    assert _so_os_atos(entrada) == {"q1": ["a", "b", "c"], "q2": ["c", "b", "a"]}
    assert _so_os_atos(reordenado) == {"q1": ["c", "a", "b"], "q2": ["c", "b", "a"]}
    assert entrada["q2"] == reordenado["q2"]
    for ranking in (entrada, reordenado):
        for lista in ranking.values():
            pontuacoes = [pontuacao for _, pontuacao in lista]
            assert pontuacoes == sorted(set(pontuacoes), reverse=True)


def test_rank_llm_do_que_a_rodada_gravou(entrada, pasta, braco):
    _rodar(Servico(braco), entrada, pasta)
    de_entrada, reordenado = llm.rank_llm(pasta, braco)
    assert _so_os_atos(de_entrada) == {consulta: _candidatos(consulta) for consulta in DO_TESTE}
    assert _so_os_atos(reordenado) == {consulta: sorted(_candidatos(consulta)) for consulta in DO_TESTE}
