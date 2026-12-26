"""O contrato dos dados do estudo: ler, gravar e validar.

O oráculo é a fixture `minimo/`, um retrato válido escrito à mão: cada teste de validação a estraga de um jeito só.
"""

import gzip
import hashlib
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from estudo import dados

FIXTURES = Path(__file__).resolve().parent / "fixtures" / "estudo"
MINIMO = FIXTURES / "minimo"
PACOTE = Path(dados.__file__).resolve().parent

ESTAGIO_1997 = "cepe-resolucao-37-1997"
INDIVIDUAL = "coun-resolucao-21-2014"
SEM_TEXTO = "concur-resolucao-2-2019"
MOCAO = "ato-1019f939ce"


@pytest.fixture
def retrato(tmp_path):
    """Uma cópia da fixture, para o teste estragar."""
    return Path(shutil.copytree(MINIMO, tmp_path / "publico"))


# -- as colunas e a pasta ------------------------------------------------------------------------------------------
def test_as_colunas_dos_atos_sao_as_dezenove_do_contrato_na_ordem():
    assert list(dados.COLUNAS_DOS_ATOS) == [
        "id", "titulo", "conselho", "tipo", "numero", "sufixo", "ano", "data_publicacao", "ementa", "url_pdf",
        "sha256_pdf", "bytes_pdf", "paginas", "paginas_ocr", "caracteres", "inicio_dispositivo", "corte", "situacao",
        "efeito"]


def test_a_pasta_padrao_e_data_publico_na_raiz_do_repositorio(monkeypatch):
    monkeypatch.delenv("ESTUDO_DADOS", raising=False)
    assert dados.pasta_dos_dados() == Path(__file__).resolve().parents[1] / "data" / "publico"


def test_a_variavel_de_ambiente_troca_a_pasta_e_vazia_nao_conta(monkeypatch, tmp_path):
    monkeypatch.setenv("ESTUDO_DADOS", str(tmp_path))
    assert dados.pasta_dos_dados() == tmp_path
    monkeypatch.setenv("ESTUDO_DADOS", "")
    assert dados.pasta_dos_dados().parts[-2:] == ("data", "publico")


def _pasta_padrao_de_uma_copia(raiz_do_pacote):
    """A pasta dos dados que o pacote dá quando é copiado para dentro de `raiz_do_pacote` e importado de lá."""
    shutil.copytree(PACOTE, raiz_do_pacote / "estudo", ignore=shutil.ignore_patterns("__pycache__"))
    ambiente = {k: v for k, v in os.environ.items() if k != "ESTUDO_DADOS"}
    saida = subprocess.run(
        [sys.executable, "-c", "from estudo import dados; print(ascii(str(dados.pasta_dos_dados())))"],
        cwd=raiz_do_pacote, env=ambiente | {"PYTHONPATH": str(raiz_do_pacote)}, capture_output=True, text=True,
        timeout=60)
    assert saida.returncode == 0, saida.stderr
    return saida.stdout.strip()


def test_com_o_pacote_dentro_de_src_a_raiz_e_a_pasta_acima_de_src(tmp_path):
    assert _pasta_padrao_de_uma_copia(tmp_path / "src") == ascii(str(tmp_path.resolve() / "data" / "publico"))


# Num clone o `.git` é uma pasta, e numa árvore de trabalho a mais (`git worktree`) é um arquivo.
@pytest.mark.parametrize("criar_git", [Path.mkdir, Path.touch], ids=["clone", "worktree"])
def test_repositorio_em_pasta_chamada_src_e_a_propria_raiz(tmp_path, criar_git):
    repositorio = tmp_path / "src"
    repositorio.mkdir()
    criar_git(repositorio / ".git")
    assert _pasta_padrao_de_uma_copia(repositorio) == ascii(str(repositorio.resolve() / "data" / "publico"))


# -- ler -----------------------------------------------------------------------------------------------------------
def test_ler_atos_devolve_cada_coluna_no_tipo_do_contrato():
    atos = dados.ler_atos(MINIMO)
    assert len(atos) == 8
    assert {a["id"]: a for a in atos}[ESTAGIO_1997] == {
        "id": "cepe-resolucao-37-1997", "titulo": "Resolução nº 37/97-CEPE", "conselho": "CEPE", "tipo": "resolucao",
        "numero": "37", "sufixo": "", "ano": 1997, "data_publicacao": "1997-08-11",
        "ementa": "Fixa normas para o estágio obrigatório nos cursos de graduação.",
        "url_pdf": "https://soc.ufpr.br/exemplo/resolucao-37-97-cepe.pdf",
        "sha256_pdf": hashlib.sha256(b"resolucao-37-97-cepe").hexdigest(), "bytes_pdf": 210455, "paginas": 3,
        "paginas_ocr": 3, "caracteres": 407, "inicio_dispositivo": 198, "corte": "resolve", "situacao": "ok",
        "efeito": "geral"}


def test_inteiro_vazio_na_tabela_vira_none():
    assert {a["id"]: a["ano"] for a in dados.ler_atos(MINIMO)}[MOCAO] is None


def test_ler_atos_recusa_tabela_com_outras_colunas(retrato):
    tabela = retrato / "atos.csv"
    tabela.write_bytes(tabela.read_bytes().replace(b"ementa,", b"resumo,", 1))
    with pytest.raises(ValueError, match="colunas"):
        dados.ler_atos(retrato)


def test_ler_textos_devolve_o_texto_inteiro_por_ato():
    textos = dados.ler_textos(MINIMO)
    assert len(textos) == 6
    assert INDIVIDUAL not in textos and SEM_TEXTO not in textos
    assert textos["coplad-resolucao-8-2016"] == (
        "UNIVERSIDADE FEDERAL DO PARANÁ\nRESOLUÇÃO Nº 08/16-COPLAD\n"
        "Aprova a tabela de taxas dos serviços prestados pelas bibliotecas.\nTABELA\n"
        "Multa por dia de atraso na devolução de livro: dois reais.\nSegunda via da carteira da biblioteca: dez reais.")


# -- gravar --------------------------------------------------------------------------------------------------------
def test_gravar_o_que_se_leu_refaz_os_arquivos_do_retrato(tmp_path):
    saida = tmp_path / "nova" / "pasta"
    dados.gravar_atos(saida, dados.ler_atos(MINIMO)[::-1])
    dados.gravar_textos(saida, dict(reversed(dados.ler_textos(MINIMO).items())))
    dados.gravar_manifesto(saida, dados.ler_manifesto(MINIMO))
    assert (saida / "atos.csv").read_bytes() == (MINIMO / "atos.csv").read_bytes()
    assert (saida / "manifesto.json").read_bytes() == (MINIMO / "manifesto.json").read_bytes()
    # O conteúdo, e não o arquivo comprimido: a compressão muda com a versão da zlib.
    novo, antigo = (gzip.decompress((p / "textos.jsonl.gz").read_bytes()) for p in (saida, MINIMO))
    assert novo == antigo


def test_gravar_duas_vezes_da_os_mesmos_bytes_seja_qual_for_a_hora_e_a_pasta(tmp_path, monkeypatch):
    ranking = {"b": [("x", 1.5)], "a": [("y", 2.0), ("x", 1.0)]}
    for nome, agora in (("um", 1_000_000_000.0), ("dois", 1_900_000_000.0)):
        monkeypatch.setattr("time.time", lambda agora=agora: agora)
        dados.gravar_atos(tmp_path / nome, dados.ler_atos(MINIMO))
        dados.gravar_textos(tmp_path / nome, dados.ler_textos(MINIMO))
        dados.gravar_ranking(tmp_path / nome / f"{nome}.csv.gz", ranking)
    for a, b in (("atos.csv", "atos.csv"), ("textos.jsonl.gz", "textos.jsonl.gz"), ("um.csv.gz", "dois.csv.gz")):
        assert (tmp_path / "um" / a).read_bytes() == (tmp_path / "dois" / b).read_bytes()


def test_texto_com_virgula_aspas_e_quebras_de_linha_volta_igual(tmp_path):
    estranho = 'uma, "duas"\ntrês\rquatro\r\ncinco\u2028seis'
    ato = dados.ler_atos(MINIMO)[0] | {"ementa": estranho}
    dados.gravar_atos(tmp_path, [ato])
    dados.gravar_textos(tmp_path, {"a": estranho, "b": ""})
    assert dados.ler_atos(tmp_path) == [ato]
    assert dados.ler_textos(tmp_path) == {"a": estranho, "b": ""}


def test_gravar_atos_recusa_ato_com_coluna_a_menos_ou_a_mais(tmp_path):
    ato = dados.ler_atos(MINIMO)[0]
    with pytest.raises(ValueError, match="paginas_ocr"):
        dados.gravar_atos(tmp_path, [{k: v for k, v in ato.items() if k != "paginas_ocr"}])
    with pytest.raises(ValueError, match="nota"):
        dados.gravar_atos(tmp_path, [ato | {"nota": "x"}])


def test_gravar_json_ordena_as_chaves_e_guarda_o_acento(tmp_path):
    dados.gravar_json(tmp_path / "a" / "x.json", {"b": 1, "a": {"d": "é", "c": [2]}})
    assert (tmp_path / "a" / "x.json").read_bytes().decode("utf-8") == (
        '{\n  "a": {\n    "c": [\n      2\n    ],\n    "d": "é"\n  },\n  "b": 1\n}\n')


# -- insumos e contagens -------------------------------------------------------------------------------------------
def test_insumos_sao_o_sha256_da_tabela_e_dos_textos():
    assert dados.insumos(MINIMO) == {
        "atos.csv": "a46bda2826ccd3dc4e358268fb25bd2e509ac9b1038e2cf5af354f8b74fe114e",
        "textos.jsonl.gz": "667fdef228cd83c30481ae2c654092c8ba315e6f536c07de34a60361b9f413af"}


def test_contagens_e_descricao_dos_arquivos_sao_as_do_manifesto_escrito_a_mao():
    manifesto = json.loads((MINIMO / "manifesto.json").read_text(encoding="utf-8"))
    assert dados.contar_atos(dados.ler_atos(MINIMO)) == manifesto["contagens"]
    assert dados.descrever_arquivos(MINIMO) == manifesto["arquivos"]


# -- ranking -------------------------------------------------------------------------------------------------------
def test_o_ranking_vai_para_o_disco_do_melhor_para_o_pior_com_empate_pelo_ato(tmp_path):
    dados.gravar_ranking(tmp_path / "r.csv.gz", {"q2": [("a", 0.5)], "q1": [("c", 1.0), ("b", 2.5), ("a", 1.0)]})
    assert gzip.decompress((tmp_path / "r.csv.gz").read_bytes()).decode("utf-8") == (
        "consulta_id,ato_id,posicao,pontuacao\nq1,b,1,2.5\nq1,a,2,1.0\nq1,c,3,1.0\nq2,a,1,0.5\n")


def test_o_ranking_volta_igual_ate_a_ultima_casa(tmp_path):
    ranking = {"q1": [("b", 1 / 3), ("a", 0.1 + 0.2)], "q2": [("a", -1e-17)]}
    dados.gravar_ranking(tmp_path / "r.csv.gz", ranking)
    assert dados.ler_ranking(tmp_path / "r.csv.gz") == ranking


def test_o_ranking_guarda_no_maximo_cem_atos_por_consulta(tmp_path):
    dados.gravar_ranking(tmp_path / "r.csv.gz", {"q": [(f"a{i:03}", float(i)) for i in range(150)]})
    lido = dados.ler_ranking(tmp_path / "r.csv.gz")["q"]
    assert len(lido) == 100
    assert lido[0] == ("a149", 149.0) and lido[-1] == ("a050", 50.0)


def _csv_gz(caminho, texto):
    caminho.write_bytes(gzip.compress(texto.encode("utf-8")))


@pytest.mark.parametrize("texto", [
    "consulta_id,ato_id,posicao\nq,a,1\n",
    "consulta_id,ato_id,posicao,pontuacao\nq,a,1,alto\n",
    "consulta_id,ato_id,posicao,pontuacao\nq,a,1\n",
    "consulta_id,ato_id,posicao,pontuacao\nq,a,2,1.0\n",
    "consulta_id,ato_id,posicao,pontuacao\nq,a,1,1.0\nq,b,2,3.0\n",
    "consulta_id,ato_id,posicao,pontuacao\nq,a,1,2.0\nq,a,2,1.0\n",
    "consulta_id,ato_id,posicao,pontuacao\nq,a,1,nan\n",
], ids=["coluna faltando", "pontuacao que nao e numero", "linha curta", "posicao que nao comeca em 1", "fora de ordem",
        "ato repetido", "pontuacao nan"])
def test_ler_ranking_recusa_arquivo_fora_do_formato(tmp_path, texto):
    _csv_gz(tmp_path / "r.csv.gz", texto)
    with pytest.raises(ValueError):
        dados.ler_ranking(tmp_path / "r.csv.gz")


# -- caches --------------------------------------------------------------------------------------------------------
RANKING = {ESTAGIO_1997: [("cepe-resolucao-12-2005", 0.9), (MOCAO, 0.25)]}
PEDIDO = {"consulta_id": "q", "candidatos": ["a", "b", "c"], "ordem": ["c", "a", "b"], "falha": False,
          "tokens_entrada": 900, "tokens_saida": 12, "segundos": 1.5}
# O mesmo pedido com atos da tabela, para o cache que passa pela validação do retrato.
NA_TABELA = ["cepe-resolucao-12-2005", "coun-resolucao-5-2020", MOCAO]
PEDIDO_DA_TABELA = PEDIDO | {"consulta_id": ESTAGIO_1997, "candidatos": NA_TABELA, "ordem": NA_TABELA[::-1]}


def _sha256(caminho):
    return hashlib.sha256(caminho.read_bytes()).hexdigest()


def _insumos(pasta):
    return {nome: _sha256(pasta / nome) for nome in ("atos.csv", "textos.jsonl.gz")}


def _escrever_json(caminho, conteudo):
    caminho.write_text(json.dumps(conteudo), encoding="utf-8")


def _por_cache_denso(pasta, ranking=RANKING, **ficha):
    cache = pasta / "cache"
    cache.mkdir(exist_ok=True)
    linhas = [f"{q},{a},{i},{p}" for q, lista in ranking.items() for i, (a, p) in enumerate(lista, 1)]
    _csv_gz(cache / "denso_gemma300_dispositivo.csv.gz",
            "\n".join(["consulta_id,ato_id,posicao,pontuacao", *linhas]) + "\n")
    _escrever_json(cache / "denso_gemma300_dispositivo.json",
                   {"insumos": _insumos(pasta), "sha256_trechos": "ab" * 32} | ficha)
    return cache


def _por_cache_llm(pasta, prompt, linhas=(PEDIDO_DA_TABELA,), do_braco="sonnet", **ficha):
    cache = pasta / "cache"
    cache.mkdir(exist_ok=True)
    nome = f"llm_reordenar_{do_braco}"
    (cache / f"{nome}.jsonl").write_text("".join(json.dumps(p) + "\n" for p in linhas), encoding="utf-8")
    _escrever_json(cache / f"{nome}.json", {
        "insumos": _insumos(pasta), "sha256_prompt": _sha256(prompt), "metodo_de_entrada": "rrf", "braco": do_braco,
        "modelo": "modelo-de-teste", "servico": {"temperature": 0}} | ficha)
    return cache


@pytest.fixture(params=["sonnet", "local"])
def braco(request):
    return request.param


@pytest.fixture
def prompt(tmp_path, monkeypatch):
    """Um prompt do teste no lugar do prompt do pacote."""
    caminho = tmp_path / "reordenar.txt"
    caminho.write_text("ordene os candidatos", encoding="utf-8")
    monkeypatch.setattr(dados, "PROMPT_DO_LLM", caminho)
    return caminho


def test_o_cache_denso_devolve_o_ranking_e_a_ficha(retrato):
    cache = _por_cache_denso(retrato, modelo="gemma")
    ranking, ficha = dados.ler_cache_denso(cache, "gemma300", "dispositivo")
    assert ranking == RANKING
    assert ficha["modelo"] == "gemma" and ficha["sha256_trechos"] == "ab" * 32


def test_os_bracos_do_reordenamento_sao_sonnet_e_local():
    assert dados.BRACOS_DO_LLM == ("sonnet", "local")


@pytest.mark.parametrize("do_braco, nome", [("sonnet", "llm_reordenar_sonnet.jsonl"),
                                            ("local", "llm_reordenar_local.jsonl")])
def test_cada_braco_tem_o_seu_arquivo_de_cache(do_braco, nome):
    assert dados.cache_llm(do_braco) == nome


@pytest.mark.parametrize("desconhecido", ["outro", "", "Sonnet"])
def test_cache_llm_recusa_braco_fora_da_lista(desconhecido):
    with pytest.raises(ValueError):
        dados.cache_llm(desconhecido)


def test_ler_cache_llm_recusa_braco_fora_da_lista(retrato, prompt):
    with pytest.raises(ValueError):
        dados.ler_cache_llm(_por_cache_llm(retrato, prompt, do_braco="outro"), "outro")


def test_o_cache_do_llm_devolve_os_pedidos_na_ordem_e_a_ficha(retrato, prompt, braco):
    outro = PEDIDO | {"consulta_id": "p", "ordem": ["a", "b", "c"], "falha": True}
    linhas, ficha = dados.ler_cache_llm(_por_cache_llm(retrato, prompt, [PEDIDO, outro], do_braco=braco), braco)
    assert linhas == [PEDIDO, outro]
    assert ficha["metodo_de_entrada"] == "rrf" and ficha["braco"] == braco


def test_cada_braco_le_o_seu_cache(retrato, prompt):
    do_local = PEDIDO | {"consulta_id": "p"}
    _por_cache_llm(retrato, prompt, [PEDIDO], do_braco="sonnet", modelo="um")
    cache = _por_cache_llm(retrato, prompt, [do_local], do_braco="local", modelo="dois")
    linhas, ficha = dados.ler_cache_llm(cache, "sonnet")
    assert linhas == [PEDIDO] and ficha["modelo"] == "um"
    linhas, ficha = dados.ler_cache_llm(cache, "local")
    assert linhas == [do_local] and ficha["modelo"] == "dois"


@pytest.mark.parametrize("troca", [
    {"ordem": ["c", "a"]}, {"ordem": ["c", "a", "z"]}, {"ordem": ["c", "c", "a", "b"]}, {"falha": None},
    {"segundos": "1"}, {"tokens_saida": None}, {"candidatos": "abc"}, {"consulta_id": 7},
], ids=str)
def test_ler_cache_llm_recusa_pedido_fora_do_formato(retrato, prompt, troca, braco):
    cache = _por_cache_llm(retrato, prompt, [PEDIDO | troca], do_braco=braco)
    with pytest.raises(ValueError, match=f"llm_reordenar_{braco}.jsonl: a linha 1"):
        dados.ler_cache_llm(cache, braco)


def test_pedido_que_falhou_pode_nao_ter_tokens_nem_tempo(retrato, prompt, braco):
    sem_resposta = PEDIDO | {"ordem": ["a", "b", "c"], "falha": True, "tokens_entrada": None, "tokens_saida": None,
                             "segundos": None}
    cache = _por_cache_llm(retrato, prompt, [sem_resposta], do_braco=braco)
    assert dados.ler_cache_llm(cache, braco)[0] == [sem_resposta]


def test_pedido_pode_ter_chaves_a_mais(retrato, prompt, braco):
    a_mais = {"custo_usd": 0.01, "tokens_de_raciocinio": 40, "modelo": "modelo-de-teste"}
    cache = _por_cache_llm(retrato, prompt, [PEDIDO_DA_TABELA | a_mais], do_braco=braco)
    assert dados.ler_cache_llm(cache, braco)[0] == [PEDIDO_DA_TABELA | a_mais]
    assert dados.validar_dados(retrato) == []


def test_ler_cache_llm_recusa_consulta_repetida(retrato, prompt, braco):
    cache = _por_cache_llm(retrato, prompt, [PEDIDO, PEDIDO], do_braco=braco)
    with pytest.raises(ValueError, match=f"llm_reordenar_{braco}.jsonl: a linha 2 .*repetida"):
        dados.ler_cache_llm(cache, braco)


# -- validar o retrato ---------------------------------------------------------------------------------------------
def _selar(pasta):
    """Refaz o manifesto depois do estrago, para a validação só poder acusar o estrago."""
    manifesto = json.loads((pasta / "manifesto.json").read_text(encoding="utf-8"))
    for nome in ("atos.csv", "textos.jsonl.gz"):
        corpo = (pasta / nome).read_bytes()
        conteudo = gzip.decompress(corpo) if nome.endswith(".gz") else corpo
        manifesto["arquivos"][nome] = {"sha256": hashlib.sha256(corpo).hexdigest(), "bytes": len(corpo),
                                       "linhas": conteudo.count(b"\n") - (nome == "atos.csv")}
    _escrever_json(pasta / "manifesto.json", manifesto)


def _trocar_na_tabela(pasta, id_, antigo, novo):
    """Troca, uma vez, um pedaço da linha de um ato (ou do cabeçalho, com o id `id`)."""
    tabela = pasta / "atos.csv"
    linhas = tabela.read_bytes().decode("utf-8").split("\n")
    n = next(i for i, linha in enumerate(linhas) if linha.startswith(f"{id_},"))
    assert antigo in linhas[n]
    linhas[n] = linhas[n].replace(antigo, novo, 1)
    tabela.write_bytes("\n".join(linhas).encode("utf-8"))
    _selar(pasta)


def _trocar_textos(pasta, mudar):
    caminho = pasta / "textos.jsonl.gz"
    linhas = [json.loads(linha) for linha in gzip.decompress(caminho.read_bytes()).decode("utf-8").splitlines()]
    caminho.write_bytes(gzip.compress("".join(json.dumps(x) + "\n" for x in mudar(linhas)).encode("utf-8")))
    _selar(pasta)


def _um_problema(pasta, *pedacos):
    problemas = dados.validar_dados(pasta)
    assert len(problemas) == 1, problemas
    for pedaco in pedacos:
        assert pedaco in problemas[0]


def test_o_retrato_minimo_e_valido():
    assert dados.validar_dados(MINIMO) == []


def test_coluna_faltando(retrato):
    tabela = retrato / "atos.csv"
    linhas = tabela.read_bytes().decode("utf-8").split("\n")
    tabela.write_bytes("\n".join(linha.rsplit(",", 1)[0] if linha else "" for linha in linhas).encode("utf-8"))
    _selar(retrato)
    _um_problema(retrato, "atos.csv", "falta", "efeito")


def test_coluna_sobrando(retrato):
    tabela = retrato / "atos.csv"
    linhas = tabela.read_bytes().decode("utf-8").split("\n")
    tabela.write_bytes("\n".join(f"{linha},nota" if linha else "" for linha in linhas).encode("utf-8"))
    _selar(retrato)
    _um_problema(retrato, "atos.csv", "sobra", "nota")


def test_colunas_fora_de_ordem(retrato):
    _trocar_na_tabela(retrato, "id", "numero,sufixo", "sufixo,numero")
    _um_problema(retrato, "atos.csv", "ordem")


def test_linha_com_campos_a_menos(retrato):
    _trocar_na_tabela(retrato, SEM_TEXTO, ",geral", "")
    _um_problema(retrato, "atos.csv", "linha 6", "18", "19")


@pytest.mark.parametrize("antigo, novo, coluna", [
    (",1997,", ",mil,", "ano"),
    (",1997,", ",1997.0,", "ano"),
    (",1997,", ",²,", "ano"),
    (",210455,", ",-1,", "bytes_pdf"),
    (",210455,", ",,", "bytes_pdf"),
    (",407,198,", ",407,,", "inicio_dispositivo"),
    ("1997-08-11", "11/08/1997", "data_publicacao"),
    ("1997-08-11", "19970811", "data_publicacao"),
    ("1997-08-11", "1997-02-30", "data_publicacao"),
])
def test_tipo_errado(retrato, antigo, novo, coluna):
    _trocar_na_tabela(retrato, ESTAGIO_1997, antigo, novo)
    _um_problema(retrato, ESTAGIO_1997, coluna)


def test_ato_sem_pdf_pode_ter_as_medidas_do_pdf_vazias(retrato):
    linha = "concur-resolucao-2-2019"
    _trocar_na_tabela(retrato, linha, ",90310,2,2,37,0,nenhum,sem_texto,", ",,,,,,nenhum,sem_pdf,")
    manifesto = json.loads((retrato / "manifesto.json").read_text(encoding="utf-8"))
    manifesto["contagens"]["situacao"] = {"ok": 7, "sem_pdf": 1}
    _escrever_json(retrato / "manifesto.json", manifesto)
    assert dados.validar_dados(retrato) == []


def test_id_repetido(retrato):
    _trocar_na_tabela(retrato, SEM_TEXTO, SEM_TEXTO, INDIVIDUAL)
    _um_problema(retrato, INDIVIDUAL, "repetido")


def test_id_vazio(retrato):
    _trocar_na_tabela(retrato, SEM_TEXTO, SEM_TEXTO, "")
    _um_problema(retrato, "atos.csv", "id")


def test_atos_fora_da_ordem_do_id(retrato):
    tabela = retrato / "atos.csv"
    linhas = tabela.read_bytes().decode("utf-8").split("\n")
    linhas[2], linhas[3] = linhas[3], linhas[2]
    tabela.write_bytes("\n".join(linhas).encode("utf-8"))
    _selar(retrato)
    _um_problema(retrato, "atos.csv", "linha 4", "cepe-instrucao_normativa-1-2012", "ordem")


def test_id_com_letra_maiuscula(retrato):
    _trocar_na_tabela(retrato, SEM_TEXTO, "-resolucao-", "-Resolucao-")
    _um_problema(retrato, "atos.csv", "linha 6", "concur-Resolucao-2-2019", "maiúscula")


def test_dispositivo_que_comeca_depois_do_fim_do_texto(retrato):
    _trocar_na_tabela(retrato, ESTAGIO_1997, ",407,198,", ",407,408,")
    _um_problema(retrato, "atos.csv", "linha 5", ESTAGIO_1997, "inicio_dispositivo", "408", "407")


def test_dispositivo_que_comeca_no_fim_do_texto_vale(retrato):
    _trocar_na_tabela(retrato, ESTAGIO_1997, ",407,198,", ",407,407,")
    assert dados.validar_dados(retrato) == []


@pytest.mark.parametrize("caracteres", ["406", "408"])
def test_caracteres_diferente_do_tamanho_do_texto(retrato, caracteres):
    _trocar_na_tabela(retrato, ESTAGIO_1997, ",407,198,", f",{caracteres},198,")
    _um_problema(retrato, "atos.csv", "linha 5", ESTAGIO_1997, "caracteres", caracteres, "textos.jsonl.gz", "407")


@pytest.mark.parametrize("caracteres", [
    "408",  # sem a quebra do fim
    "407",  # sem o espaço do começo e sem a quebra do fim
])
def test_caracteres_conta_os_espacos_e_as_quebras_das_pontas(retrato, caracteres):
    # O texto tem 407 caracteres. Com um espaço antes e uma quebra de linha depois, passa a ter 409.
    def por_pontas(linhas):
        for linha in linhas:
            if linha["id"] == ESTAGIO_1997:
                linha["texto"] = " " + linha["texto"] + "\n"
        return linhas

    _trocar_textos(retrato, por_pontas)
    _trocar_na_tabela(retrato, ESTAGIO_1997, ",407,198,", ",409,198,")
    assert dados.validar_dados(retrato) == []

    _trocar_na_tabela(retrato, ESTAGIO_1997, ",409,198,", f",{caracteres},198,")
    _um_problema(retrato, ESTAGIO_1997, "caracteres", caracteres, "textos.jsonl.gz", "409")


def test_a_linha_do_problema_e_a_do_arquivo_mesmo_com_campo_de_duas_linhas_antes(retrato):
    _trocar_na_tabela(retrato, MOCAO, "Manifesta apoio à ampliação do acervo das bibliotecas setoriais.",
                      '"Manifesta apoio\nao acervo."')
    _trocar_na_tabela(retrato, ESTAGIO_1997, ",407,198,", ",407,408,")
    # O campo de duas linhas soma uma linha ao arquivo, e não um ato.
    manifesto = json.loads((retrato / "manifesto.json").read_text(encoding="utf-8"))
    manifesto["arquivos"]["atos.csv"]["linhas"] = 8
    _escrever_json(retrato / "manifesto.json", manifesto)
    _um_problema(retrato, "atos.csv", "linha 6", ESTAGIO_1997)


@pytest.mark.parametrize("id_, antigo, novo, coluna", [
    (SEM_TEXTO, ",sem_texto,", ",perdido,", "situacao"),
    (SEM_TEXTO, ",geral", ",coletivo", "efeito"),
    (SEM_TEXTO, ",nenhum,", ",,", "corte"),
    (SEM_TEXTO, ",CONCUR,", ",CONSUN,", "conselho"),
    (SEM_TEXTO, ",resolucao,", ",portaria,", "tipo"),
])
def test_valor_fora_do_dominio(retrato, id_, antigo, novo, coluna):
    _trocar_na_tabela(retrato, id_, antigo, novo)
    problemas = dados.validar_dados(retrato)
    # Trocar uma categoria contada também desfaz a contagem do manifesto.
    assert [p for p in problemas if "manifesto" not in p] == [p for p in problemas if id_ in p and coluna in p]
    assert any(id_ in p and coluna in p for p in problemas)


def test_ato_individual_com_ementa(retrato):
    _trocar_na_tabela(retrato, INDIVIDUAL, "2014-09-02,,", "2014-09-02,Nega o pedido.,")
    _um_problema(retrato, INDIVIDUAL, "individual", "ementa")


def test_ato_individual_com_texto(retrato):
    _trocar_textos(retrato, lambda linhas: [*linhas, {"id": INDIVIDUAL, "texto": "x"}])
    _um_problema(retrato, INDIVIDUAL, "individual", "texto")


@pytest.mark.parametrize("mudar", [
    lambda linhas: [x for x in linhas if x["id"] != ESTAGIO_1997],
    lambda linhas: [x | {"texto": " \n"} if x["id"] == ESTAGIO_1997 else x for x in linhas],
], ids=["sem linha", "texto em branco"])
def test_ato_ok_e_geral_sem_texto(retrato, mudar):
    _trocar_textos(retrato, mudar)
    _um_problema(retrato, ESTAGIO_1997, "sem texto")


@pytest.mark.parametrize("id_, pedaco", [(SEM_TEXTO, "sem_texto"), ("cepe-resolucao-1-1990", "não está"),
                                         (ESTAGIO_1997, "repetido")])
def test_texto_que_nao_devia_estar_no_arquivo(retrato, id_, pedaco):
    _trocar_textos(retrato, lambda linhas: [*linhas, {"id": id_, "texto": "x"}])
    _um_problema(retrato, id_, pedaco)


def test_linha_de_texto_com_outro_campo(retrato):
    _trocar_textos(retrato, lambda linhas: [linhas[0] | {"ementa": "x"}, *linhas[1:]])
    _um_problema(retrato, "textos.jsonl.gz", "linha 1")


@pytest.mark.parametrize("nome", ["atos.csv", "textos.jsonl.gz", "manifesto.json"])
def test_arquivo_que_falta(retrato, nome):
    (retrato / nome).unlink()
    assert any("falta" in p and nome in p for p in dados.validar_dados(retrato))


@pytest.mark.parametrize("nome", ["atos.csv", "textos.jsonl.gz", "manifesto.json"])
def test_arquivo_ilegivel_e_problema_e_nao_queda(retrato, nome):
    (retrato / nome).write_bytes(b"\xff\x00{")
    assert any(nome in p for p in dados.validar_dados(retrato))


def test_arquivo_comprimido_cortado_no_meio_e_problema_e_nao_queda(retrato):
    caminho = retrato / "textos.jsonl.gz"
    caminho.write_bytes(caminho.read_bytes()[:500])
    assert any("textos.jsonl.gz" in p for p in dados.validar_dados(retrato))


# -- validar o manifesto -------------------------------------------------------------------------------------------
@pytest.mark.parametrize("nome", ["atos.csv", "textos.jsonl.gz"])
@pytest.mark.parametrize("campo, valor", [("sha256", "0" * 64), ("bytes", 1), ("linhas", 99)])
def test_manifesto_que_nao_bate_com_o_arquivo(retrato, nome, campo, valor):
    manifesto = json.loads((retrato / "manifesto.json").read_text(encoding="utf-8"))
    manifesto["arquivos"][nome][campo] = valor
    _escrever_json(retrato / "manifesto.json", manifesto)
    _um_problema(retrato, "manifesto.json", nome, campo)


@pytest.mark.parametrize("contagem, valor", [("situacao", "ok"), ("efeito", "geral"), ("corte", "artigo")])
def test_manifesto_com_contagem_errada(retrato, contagem, valor):
    manifesto = json.loads((retrato / "manifesto.json").read_text(encoding="utf-8"))
    manifesto["contagens"][contagem][valor] += 1
    _escrever_json(retrato / "manifesto.json", manifesto)
    _um_problema(retrato, "manifesto.json", contagem)


@pytest.mark.parametrize("chave", ["coletado_em", "fonte", "paginas_da_listagem", "commit", "contagens", "arquivos"])
def test_manifesto_sem_uma_chave_ou_com_o_tipo_errado(retrato, chave):
    manifesto = json.loads((retrato / "manifesto.json").read_text(encoding="utf-8"))
    _escrever_json(retrato / "manifesto.json", {k: v for k, v in manifesto.items() if k != chave})
    _um_problema(retrato, "manifesto.json", chave)
    _escrever_json(retrato / "manifesto.json", manifesto | {chave: None})
    _um_problema(retrato, "manifesto.json", chave)


@pytest.mark.parametrize("valor", [True, False, 1.5, "1"])
def test_paginas_da_listagem_que_nao_e_um_numero_inteiro(retrato, valor):
    manifesto = json.loads((retrato / "manifesto.json").read_text(encoding="utf-8"))
    _escrever_json(retrato / "manifesto.json", manifesto | {"paginas_da_listagem": valor})
    _um_problema(retrato, "manifesto.json", "paginas_da_listagem", "inteiro")


@pytest.mark.parametrize("valor", ["", "ontem", "26/12/2026 09:00", "2026-02-30T09:00:00-03:00", "2026-12-26"])
def test_coletado_em_que_nao_e_data_e_hora(retrato, valor):
    manifesto = json.loads((retrato / "manifesto.json").read_text(encoding="utf-8"))
    _escrever_json(retrato / "manifesto.json", manifesto | {"coletado_em": valor})
    _um_problema(retrato, "manifesto.json", "coletado_em", "data")


@pytest.mark.parametrize("valor", ["2026-12-26T09:00:00+00:00", "2026-12-26T09:00:00", "2026-12-26T09:00:00.5Z"])
def test_coletado_em_com_data_e_hora_vale(retrato, valor):
    manifesto = json.loads((retrato / "manifesto.json").read_text(encoding="utf-8"))
    _escrever_json(retrato / "manifesto.json", manifesto | {"coletado_em": valor})
    assert dados.validar_dados(retrato) == []


# -- validar os caches ---------------------------------------------------------------------------------------------
def test_caches_em_dia_sao_validos(retrato, prompt):
    _por_cache_denso(retrato)
    cache = _por_cache_llm(retrato, prompt)
    _por_cache_llm(retrato, prompt, do_braco="local")
    (cache / "exigir.txt").write_text(
        "denso_gemma300_dispositivo.csv.gz\n\nllm_reordenar_sonnet.jsonl\nllm_reordenar_local.jsonl\n", encoding="utf-8")
    assert dados.validar_dados(retrato) == []


def test_cache_exigido_que_falta(retrato):
    cache = _por_cache_denso(retrato)
    (cache / "exigir.txt").write_text(
        "denso_gemma300_dispositivo.csv.gz\ndenso_e5_800_inteiro.csv.gz\n", encoding="utf-8")
    _um_problema(retrato, "exigir.txt", "denso_e5_800_inteiro.csv.gz")


def test_cache_exigido_que_e_uma_pasta_conta_como_falta(retrato):
    cache = _por_cache_denso(retrato)
    (cache / "outro_cache").mkdir()
    (cache / "exigir.txt").write_text("outro_cache\n", encoding="utf-8")
    _um_problema(retrato, "exigir.txt", "outro_cache")


def test_cache_exigido_de_um_braco_que_falta(retrato, prompt, braco):
    presente = {"sonnet": "local", "local": "sonnet"}[braco]
    cache = _por_cache_llm(retrato, prompt, do_braco=presente)
    (cache / "exigir.txt").write_text(f"llm_reordenar_{braco}.jsonl\n", encoding="utf-8")
    _um_problema(retrato, "exigir.txt", f"llm_reordenar_{braco}.jsonl")


def test_um_braco_pode_existir_sem_o_outro(retrato, prompt, braco):
    _por_cache_llm(retrato, prompt, do_braco=braco)
    assert dados.validar_dados(retrato) == []


def test_os_dois_bracos_juntos_sao_validos(retrato, prompt):
    _por_cache_llm(retrato, prompt, do_braco="sonnet")
    _por_cache_llm(retrato, prompt, do_braco="local")
    assert dados.validar_dados(retrato) == []


def test_o_defeito_de_um_braco_aparece_com_os_dois_presentes(retrato, prompt, braco):
    for do_braco in ("sonnet", "local"):
        _por_cache_llm(retrato, prompt, do_braco=do_braco, piloto=do_braco == braco)
    _um_problema(retrato, f"llm_reordenar_{braco}.json", "piloto")


@pytest.mark.parametrize("do_braco, outro", [("sonnet", "local"), ("local", "sonnet")])
def test_ficha_com_o_braco_de_outro_arquivo(retrato, prompt, do_braco, outro):
    _por_cache_llm(retrato, prompt, do_braco=do_braco, braco=outro)
    _um_problema(retrato, f"llm_reordenar_{do_braco}.json", "braco", outro)


@pytest.mark.parametrize("nome", ["llm_reordenar.jsonl", "llm_reordenar_opus.jsonl"])
def test_arquivo_do_reordenamento_que_nao_e_de_um_braco(retrato, prompt, nome):
    cache = _por_cache_llm(retrato, prompt)
    shutil.copy(cache / "llm_reordenar_sonnet.jsonl", cache / nome)
    _um_problema(retrato, nome, "braço")


def test_cada_arquivo_que_nao_e_de_um_braco_e_um_problema(retrato):
    cache = retrato / "cache"
    cache.mkdir()
    for nome in ("llm_reordenar.jsonl", "llm_reordenar_opus.jsonl"):
        (cache / nome).write_text("", encoding="utf-8")
    problemas = dados.validar_dados(retrato)
    assert len(problemas) == 2, problemas
    assert "llm_reordenar.jsonl" in problemas[0] and "llm_reordenar_opus.jsonl" in problemas[1]


@pytest.mark.parametrize("insumo", ["atos.csv", "textos.jsonl.gz"])
@pytest.mark.parametrize("qual", ["denso", "sonnet", "local"])
def test_cache_velho(retrato, prompt, qual, insumo):
    velhos = _insumos(retrato) | {insumo: "0" * 64}
    if qual == "denso":
        _por_cache_denso(retrato, insumos=velhos)
    else:
        _por_cache_llm(retrato, prompt, do_braco=qual, insumos=velhos)
    nome = "denso_gemma300_dispositivo" if qual == "denso" else f"llm_reordenar_{qual}"
    _um_problema(retrato, "cache velho", insumo, nome)


def test_cache_de_antes_de_a_tabela_mudar_e_velho(retrato):
    _por_cache_denso(retrato)
    _trocar_na_tabela(retrato, ESTAGIO_1997, "Fixa normas", "Fixa as normas")
    _um_problema(retrato, "cache velho", "atos.csv")


def test_cache_do_llm_feito_com_outro_prompt_e_velho(retrato, prompt, braco):
    _por_cache_llm(retrato, prompt, do_braco=braco)
    prompt.write_text("outro pedido", encoding="utf-8")
    _um_problema(retrato, "cache velho", f"llm_reordenar_{braco}", "prompt")


def test_cache_do_llm_sem_o_prompt_no_pacote(retrato, prompt, braco):
    _por_cache_llm(retrato, prompt, do_braco=braco)
    prompt.unlink()
    _um_problema(retrato, f"llm_reordenar_{braco}", "prompt")


@pytest.mark.parametrize("marca", [{"recorte": 50}, {"piloto": 30}, {"piloto": True}])
def test_cache_de_recorte_ou_de_piloto_nao_vale(retrato, prompt, marca, braco):
    _por_cache_denso(retrato, **marca)
    _um_problema(retrato, "denso_gemma300_dispositivo", *marca)
    shutil.rmtree(retrato / "cache")
    _por_cache_llm(retrato, prompt, do_braco=braco, **marca)
    _um_problema(retrato, f"llm_reordenar_{braco}", *marca)


def test_marca_de_recorte_desligada_vale(retrato):
    _por_cache_denso(retrato, recorte=None, piloto=False)
    assert dados.validar_dados(retrato) == []


@pytest.mark.parametrize("campo", ["insumos", "sha256_trechos"])
def test_ficha_do_cache_denso_sem_um_campo(retrato, campo):
    _por_cache_denso(retrato, **{campo: None})
    _um_problema(retrato, "denso_gemma300_dispositivo", campo)


@pytest.mark.parametrize("campo", ["insumos", "sha256_prompt", "metodo_de_entrada", "braco", "modelo", "servico"])
def test_ficha_do_cache_do_llm_sem_um_campo(retrato, prompt, campo, braco):
    ficha = _por_cache_llm(retrato, prompt, do_braco=braco) / f"llm_reordenar_{braco}.json"
    inteira = json.loads(ficha.read_text(encoding="utf-8"))
    _escrever_json(ficha, {chave: valor for chave, valor in inteira.items() if chave != campo})
    _um_problema(retrato, ficha.name, f"falta a chave {campo}")


@pytest.mark.parametrize("campo, valor, tipo", [
    ("braco", None, "um texto"), ("modelo", 5, "um texto"), ("servico", "claude", "um objeto")])
def test_ficha_do_cache_do_llm_com_um_campo_de_outro_tipo(retrato, prompt, campo, valor, tipo):
    _por_cache_llm(retrato, prompt, **{campo: valor})
    _um_problema(retrato, "llm_reordenar_sonnet.json", campo, f"não é {tipo}")


@pytest.mark.parametrize("nome", [
    "denso_gemma300_dispositivo.json", "llm_reordenar_sonnet.json", "llm_reordenar_local.json"])
def test_cache_sem_a_ficha_ao_lado(retrato, prompt, nome):
    _por_cache_denso(retrato)
    _por_cache_llm(retrato, prompt, do_braco="sonnet")
    _por_cache_llm(retrato, prompt, do_braco="local")
    (retrato / "cache" / nome).unlink()
    _um_problema(retrato, "falta", nome)


@pytest.mark.parametrize("nome", [
    "denso_gemma300_dispositivo.csv.gz", "llm_reordenar_sonnet.jsonl", "llm_reordenar_local.jsonl"])
def test_cache_com_o_conteudo_estragado(retrato, prompt, nome):
    _por_cache_denso(retrato)
    _por_cache_llm(retrato, prompt, do_braco="sonnet")
    _por_cache_llm(retrato, prompt, do_braco="local")
    (retrato / "cache" / nome).write_bytes(b"\x1f\x8bnada")
    _um_problema(retrato, nome)


@pytest.mark.parametrize("linhas, pedaco", [
    ([PEDIDO_DA_TABELA | {"falha": None}], "fora do formato"),
    ([PEDIDO_DA_TABELA, PEDIDO_DA_TABELA], "repetida"),
], ids=["formato", "repetida"])
def test_cache_do_llm_com_linha_que_nao_vale(retrato, prompt, linhas, pedaco, braco):
    _por_cache_llm(retrato, prompt, linhas, do_braco=braco)
    _um_problema(retrato, f"llm_reordenar_{braco}.jsonl", pedaco)


def test_cada_problema_ocupa_uma_linha_so(retrato):
    tabela = retrato / "atos.csv"
    tabela.write_bytes(tabela.read_bytes().replace(b",sem_texto,", b',"sem\ntexto",'))
    problemas = dados.validar_dados(retrato)
    assert any("situacao" in p for p in problemas)
    assert not [p for p in problemas if "\n" in p]


@pytest.mark.parametrize("ranking, pedaco", [
    ({"cepe-resolucao-1-1990": [(MOCAO, 0.5)]}, "a consulta cepe-resolucao-1-1990"),
    ({ESTAGIO_1997: [(MOCAO, 0.5), ("cepe-resolucao-1-1990", 0.25)]}, "o ato cepe-resolucao-1-1990"),
], ids=["consulta", "ato"])
def test_cache_denso_com_o_que_nao_esta_na_tabela(retrato, ranking, pedaco):
    _por_cache_denso(retrato, ranking)
    _um_problema(retrato, "denso_gemma300_dispositivo.csv.gz", pedaco, "não está em atos.csv")


@pytest.mark.parametrize("troca, pedaco", [
    ({"consulta_id": "cepe-resolucao-1-1990"}, "a consulta cepe-resolucao-1-1990"),
    ({"candidatos": [MOCAO, "cepe-resolucao-1-1990"], "ordem": ["cepe-resolucao-1-1990", MOCAO]}, "o ato cepe-resolucao-1-1990"),
], ids=["consulta", "candidato"])
def test_cache_do_llm_com_o_que_nao_esta_na_tabela(retrato, prompt, troca, pedaco, braco):
    _por_cache_llm(retrato, prompt, [PEDIDO_DA_TABELA | troca], do_braco=braco)
    _um_problema(retrato, f"llm_reordenar_{braco}.jsonl", pedaco, "não está em atos.csv")


def test_com_a_tabela_ilegivel_os_caches_nao_sao_acusados_de_citar_ato_de_fora(retrato, prompt):
    _por_cache_denso(retrato)
    _por_cache_llm(retrato, prompt)
    tabela = retrato / "atos.csv"
    tabela.write_bytes(tabela.read_bytes().replace(b"ementa,", b"resumo,", 1))
    assert not [p for p in dados.validar_dados(retrato) if "não está em" in p]


# -- validar os resultados -----------------------------------------------------------------------------------------
LISTAS = ("comparacoes", "vazamento", "nao_medidos")
OBJETOS = ("proveniencia", "dados", "populacao", "escolhas", "metodos", "cortes", "fusao", "llm", "custos")


@pytest.fixture
def exemplo():
    return json.loads((FIXTURES / "resultados_exemplo.json").read_text(encoding="utf-8"))


def test_o_exemplo_de_resultados_e_valido_e_se_diz_exemplo(exemplo):
    assert dados.validar_resultados(exemplo) == []
    assert "inventados" in exemplo["proveniencia"]["observacao"]


@pytest.mark.parametrize("chave", OBJETOS + LISTAS)
def test_resultados_sem_uma_chave_ou_com_o_tipo_errado(exemplo, chave):
    problemas = dados.validar_resultados({k: v for k, v in exemplo.items() if k != chave})
    assert len(problemas) == 1 and "falta" in problemas[0] and chave in problemas[0]
    trocado = {} if chave in LISTAS else []
    problemas = dados.validar_resultados(exemplo | {chave: trocado})
    assert len(problemas) == 1 and chave in problemas[0]


def test_resultados_com_chave_fora_do_contrato(exemplo):
    problemas = dados.validar_resultados(exemplo | {"rascunho": {}})
    assert len(problemas) == 1 and "rascunho" in problemas[0]


@pytest.mark.parametrize("valor", [None, [], "texto"])
def test_resultados_que_nao_sao_um_objeto(valor):
    assert len(dados.validar_resultados(valor)) == 1


def test_os_nomes_do_estudo_sao_os_do_protocolo_e_na_ordem_dele():
    assert dados.METODOS == (
        "acaso", "tfidf", "bm25", "vetor_gemma300", "vetor_e5_800", "rrf", "fusao", "llm_sonnet", "llm_local")
    assert dados.CONDICOES == ("inteiro", "dispositivo", "dispositivo_sem_ementa")
    assert dados.HIPOTESES == ("H1", "H2", "H3", "H4", "H5", "H6", "H7")


def medida(resultados, metodo="bm25", condicao="inteiro"):
    return resultados["metodos"][metodo][condicao]


def sem_medir(resultados, *itens):
    """Tira das comparações cada hipótese dada (ou só a condição dita) e a põe em `nao_medidos`."""
    for item in itens:
        hipotese, _, condicao = item.partition(" na condição ")
        resultados["comparacoes"] = [c for c in resultados["comparacoes"]
                                     if c["hipotese"] != hipotese or condicao not in ("", c["condicao"])]
        resultados["nao_medidos"].append({"o_que": item, "motivo": "cortado por prazo"})


def sem_o_braco_local(resultados):
    """O corte válido do braço local: o que ele media passa inteiro para `nao_medidos`."""
    del resultados["metodos"]["llm_local"], resultados["llm"]["local"], resultados["custos"]["llm"]["local"]
    resultados["nao_medidos"].append({"o_que": "llm_local", "motivo": "cortado por prazo"})
    sem_medir(resultados, "H6", "H7")


def recusado(resultados, estraga, lugar, trecho):
    """Confere que o estrago dá um problema só, no lugar dito e com o trecho dado."""
    estraga(resultados)
    problemas = dados.validar_resultados(resultados)
    assert len(problemas) == 1 and problemas[0].startswith(f"{lugar}: ") and trecho in problemas[0], problemas


SEM_PAR = ([0.1], [0.1, 0.2, 0.3], [0.5, 0.4], ["0.4", 0.5], [0.4, None], [False, 0.5], [0.4, float("nan")], "0,4", None)


@pytest.mark.parametrize("estraga, lugar, trecho", [
    (lambda r: r["metodos"].update(llm=r["metodos"]["rrf"]), "metodos.llm", "método"),
    (lambda r: r["metodos"].update(rrf=[]), "metodos.rrf", "um objeto"),
    (lambda r: r["metodos"]["bm25"].update(ementa=medida(r)), "metodos.bm25.ementa", "condição"),
    (lambda r: r["metodos"]["bm25"].update(inteiro=0.8), "metodos.bm25.inteiro", "um objeto"),
    (lambda r: medida(r).pop("n"), "metodos.bm25.inteiro", "falta n"),
    (lambda r: medida(r).update(n="410"), "metodos.bm25.inteiro", "n não é"),
    (lambda r: medida(r).pop("recall_1"), "metodos.bm25.inteiro", "falta recall_1"),
    (lambda r: medida(r).pop("recall_10"), "metodos.bm25.inteiro", "falta recall_10"),
    (lambda r: medida(r).pop("mrr_10"), "metodos.bm25.inteiro", "falta mrr_10"),
    (lambda r: medida(r).update(mrr_10=0.8), "metodos.bm25.inteiro", "mrr_10 não é"),
    (lambda r: medida(r)["recall_1"].pop("valor"), "metodos.bm25.inteiro.recall_1", "falta valor"),
    (lambda r: medida(r)["recall_10"].pop("intervalo"), "metodos.bm25.inteiro.recall_10", "falta intervalo"),
    (lambda r: medida(r)["mrr_10"].update(valor="0,83"), "metodos.bm25.inteiro.mrr_10", "valor não é"),
    (lambda r: medida(r)["mrr_10"].update(valor=True), "metodos.bm25.inteiro.mrr_10", "valor não é"),
    (lambda r: medida(r)["mrr_10"].update(valor=float("nan")), "metodos.bm25.inteiro.mrr_10", "valor não é"),
])
def test_metodo_fora_do_contrato_e_recusado_com_o_lugar(exemplo, estraga, lugar, trecho):
    recusado(exemplo, estraga, lugar, trecho)


@pytest.mark.parametrize("intervalo", SEM_PAR)
def test_intervalo_que_nao_e_de_dois_numeros_em_ordem_e_recusado(exemplo, intervalo):
    recusado(json.loads(json.dumps(exemplo)), lambda r: medida(r)["mrr_10"].update(intervalo=intervalo),
             "metodos.bm25.inteiro.mrr_10", "intervalo não é")
    recusado(exemplo, lambda r: r["comparacoes"][3].update(intervalo=intervalo), "comparacoes[3]", "intervalo não é")


@pytest.mark.parametrize("campo", ["a", "b", "n", "diferenca", "intervalo", "comprovado"])
def test_comparacao_sem_um_campo_e_recusada_com_o_lugar(exemplo, campo):
    recusado(exemplo, lambda r: r["comparacoes"][5].pop(campo), "comparacoes[5]", f"falta {campo}")


@pytest.mark.parametrize("campo", ["hipotese", "condicao"])
def test_comparacao_sem_hipotese_ou_condicao_e_recusada_e_deixa_o_caso_descoberto(exemplo, campo):
    del exemplo["comparacoes"][5][campo]
    primeiro, segundo = dados.validar_resultados(exemplo)
    assert primeiro == f"comparacoes[5]: falta {campo}"
    assert "H5" in segundo


@pytest.mark.parametrize("estraga, lugar, trecho", [
    (lambda r: r["comparacoes"].append("H1"), "comparacoes[8]", "um objeto"),
    (lambda r: r["comparacoes"].append(r["comparacoes"][0] | {"hipotese": "H8"}), "comparacoes[8]", "hipotese não é"),
    (lambda r: r["comparacoes"].append(r["comparacoes"][0] | {"hipotese": ["H1"]}), "comparacoes[8]", "hipotese não é"),
    (lambda r: r["comparacoes"][5].update(a="llm"), "comparacoes[5]", "a não é"),
    (lambda r: r["comparacoes"][5].update(b="llm"), "comparacoes[5]", "b não é"),
    (lambda r: r["comparacoes"].append(r["comparacoes"][0] | {"condicao": "ementa"}), "comparacoes[8]",
     "condicao não é"),
    (lambda r: r["comparacoes"][0].update(n=4.5), "comparacoes[0]", "n não é"),
    (lambda r: r["comparacoes"][0].update(diferenca="+0,08"), "comparacoes[0]", "diferenca não é"),
    (lambda r: r["comparacoes"][0].update(comprovado="sim"), "comparacoes[0]", "comprovado não é"),
    (lambda r: r["comparacoes"][0].update(comprovado=1), "comparacoes[0]", "comprovado não é"),
    (lambda r: r["comparacoes"].append(r["comparacoes"][2]), "comparacoes[8]", "H2 na condição inteiro"),
])
def test_comparacao_fora_do_contrato_e_recusada_com_o_lugar(exemplo, estraga, lugar, trecho):
    recusado(exemplo, estraga, lugar, trecho)


@pytest.mark.parametrize("intervalo, comprovado", [
    ([-0.01, 0.05], True), ([0.0, 0.05], True), ([-0.05, 0.0], True), ([0.01, 0.05], False), ([-0.05, -0.01], False)])
def test_comprovado_que_contradiz_o_intervalo_e_recusado(exemplo, intervalo, comprovado):
    recusado(exemplo, lambda r: r["comparacoes"][4].update(
        diferenca=sum(intervalo) / 2, intervalo=intervalo, comprovado=comprovado), "comparacoes[4]", "comprovado")


@pytest.mark.parametrize("intervalo, comprovado", [
    ([-0.01, 0.05], False), ([0.0, 0.05], False), ([-0.05, 0.0], False), ([0.01, 0.05], True), ([-0.05, -0.01], True),
    ([0.02, 0.02], True)])
def test_comprovado_que_diz_se_o_intervalo_exclui_o_zero_passa(exemplo, intervalo, comprovado):
    exemplo["comparacoes"][4].update(diferenca=sum(intervalo) / 2, intervalo=intervalo, comprovado=comprovado)
    assert dados.validar_resultados(exemplo) == []


@pytest.mark.parametrize("item, trecho", [
    ("rrf", "um objeto"),
    ({"motivo": "sem cache"}, "falta o_que"),
    ({"o_que": "rrf na condição inteiro"}, "falta motivo"),
    ({"o_que": "rrf na condição inteiro", "motivo": ""}, "motivo não é"),
    ({"o_que": "rrf na condição inteiro", "motivo": " "}, "motivo não é"),
    ({"o_que": "rrf na condição inteiro", "motivo": 5}, "motivo não é"),
    ({"o_que": "", "motivo": "sem cache"}, "o_que não é"),
    ({"o_que": ["rrf"], "motivo": "sem cache"}, "o_que não é"),
    ({"o_que": "llm", "motivo": "sem cache"}, "o_que não é"),
    ({"o_que": "H8", "motivo": "sem cache"}, "o_que não é"),
    ({"o_que": "a rrf", "motivo": "sem cache"}, "o_que não é"),
    ({"o_que": "rrf na condição ementa", "motivo": "sem cache"}, "o_que não é"),
    ({"o_que": "rrf na condição ", "motivo": "sem cache"}, "o_que não é"),
    ({"o_que": "rrf em inteiro", "motivo": "sem cache"}, "o_que não é"),
    ({"o_que": "rrf na condição inteiro e no dispositivo", "motivo": "sem cache"}, "o_que não é"),
    ({"o_que": "rrf na condição inteiro\n", "motivo": "sem cache"}, "o_que não é"),
])
def test_nao_medido_fora_das_quatro_formas_e_recusado_com_o_lugar(exemplo, item, trecho):
    recusado(exemplo, lambda r: r["nao_medidos"].append(item), "nao_medidos[2]", trecho)


def test_as_quatro_formas_de_nao_medido_passam(exemplo):
    del exemplo["metodos"]["rrf"]
    exemplo["nao_medidos"].append({"o_que": "rrf", "motivo": "cortado por prazo"})
    exemplo["nao_medidos"].append({"o_que": "fusao na condição inteiro", "motivo": "só se mede no dispositivo"})
    sem_medir(exemplo, "H3", "H4 na condição dispositivo")
    assert dados.validar_resultados(exemplo) == []


@pytest.mark.parametrize("o_que", ["rrf", "rrf na condição dispositivo"])
def test_metodo_medido_e_tambem_em_nao_medidos_e_recusado(exemplo, o_que):
    recusado(exemplo, lambda r: r["nao_medidos"].append({"o_que": o_que, "motivo": "cortado"}), "nao_medidos[2]",
             "metodos")


# Os oito casos: as sete hipóteses no dispositivo e a H2 também no texto inteiro.
CASOS = [(f"H{numero}", "dispositivo") for numero in range(1, 8)] + [("H2", "inteiro")]


@pytest.mark.parametrize("hipotese, condicao", CASOS)
def test_cada_caso_das_hipoteses_esta_nas_comparacoes_ou_nos_nao_medidos(exemplo, hipotese, condicao):
    caso = f"{hipotese} na condição {condicao}"
    [comparacao] = [c for c in exemplo["comparacoes"] if (c["hipotese"], c["condicao"]) == (hipotese, condicao)]
    sem_medir(exemplo, caso)
    assert dados.validar_resultados(exemplo) == []
    exemplo["nao_medidos"].pop()
    [falta] = dados.validar_resultados(exemplo)
    assert caso in falta and "comparacoes" in falta and "nao_medidos" in falta
    exemplo["nao_medidos"].append({"o_que": caso, "motivo": "cortado"})
    exemplo["comparacoes"].append(comparacao)
    [sobra] = dados.validar_resultados(exemplo)
    assert caso in sobra and "comparacoes" in sobra and "nao_medidos" in sobra


def test_hipotese_sem_condicao_em_nao_medidos_vale_para_todos_os_casos_dela(exemplo):
    comparacoes = exemplo["comparacoes"]
    sem_medir(exemplo, "H2")
    assert dados.validar_resultados(exemplo) == []
    exemplo["comparacoes"] = comparacoes
    assert len(dados.validar_resultados(exemplo)) == 2
    exemplo["comparacoes"] = [c for c in comparacoes if (c["hipotese"], c["condicao"]) != ("H2", "inteiro")]
    [problema] = dados.validar_resultados(exemplo)
    assert "H2 na condição dispositivo" in problema


@pytest.mark.parametrize("estraga, lugar, trecho", [
    (lambda r: r["llm"].update(glm=r["llm"]["local"]), "llm.glm", "braço"),
    (lambda r: r["llm"].update(local="modelo"), "llm.local", "um objeto"),
    *((lambda r, campo=campo: r["llm"]["local"].pop(campo), "llm.local", f"falta {campo}")
      for campo in ("modelo", "servico", "n", "falhas", "concordancia_da_entrada")),
    (lambda r: r["llm"]["local"].update(modelo=None), "llm.local", "modelo não é"),
    (lambda r: r["llm"]["local"].update(servico="local"), "llm.local", "servico não é"),
    (lambda r: r["llm"]["local"].update(n=-1), "llm.local", "n não é"),
    (lambda r: r["llm"]["local"].update(falhas=1.5), "llm.local", "falhas não é"),
    (lambda r: r["llm"]["local"].update(falhas=True), "llm.local", "falhas não é"),
    (lambda r: r["llm"]["local"].update(concordancia_da_entrada=1.01), "llm.local", "concordancia_da_entrada não é"),
    (lambda r: r["llm"]["local"].update(concordancia_da_entrada=-0.01), "llm.local", "concordancia_da_entrada não é"),
])
def test_braco_do_llm_fora_do_contrato_e_recusado_com_o_lugar(exemplo, estraga, lugar, trecho):
    recusado(exemplo, estraga, lugar, trecho)


def contagem(resultados):
    return resultados["llm"]["local"]["contra_a_entrada"]


@pytest.mark.parametrize("estraga, lugar, trecho", [
    (lambda r: r["llm"]["local"].pop("contra_a_entrada"), "llm.local", "falta contra_a_entrada"),
    (lambda r: r["llm"]["local"].update(contra_a_entrada=[58, 49, 193]), "llm.local", "contra_a_entrada não é"),
    *((lambda r, campo=campo: contagem(r).pop(campo), "llm.local.contra_a_entrada", f"falta {campo}")
      for campo in ("melhora", "piora", "igual")),
    *((lambda r, campo=campo, valor=valor: contagem(r).update({campo: valor}), "llm.local.contra_a_entrada",
       f"{campo} não é") for campo, valor in (("melhora", -1), ("piora", 1.5), ("igual", "193"), ("igual", True))),
])
def test_contagem_contra_a_entrada_fora_do_contrato_e_recusada_com_o_lugar(exemplo, estraga, lugar, trecho):
    recusado(exemplo, estraga, lugar, trecho)


# No exemplo são 58, 49 e 193, num braço de 300 consultas.
@pytest.mark.parametrize("campo, valor, soma", [("melhora", 59, 301), ("piora", 48, 299), ("igual", 0, 107)])
def test_contagem_que_nao_soma_o_n_do_braco_e_recusada_com_os_dois_numeros(exemplo, campo, valor, soma):
    contagem(exemplo)[campo] = valor
    problemas = dados.validar_resultados(exemplo)
    assert len(problemas) == 1 and problemas[0].startswith("llm.local.contra_a_entrada: "), problemas
    assert f"somam {soma}" in problemas[0] and "n do braço é 300" in problemas[0]


def test_braco_em_llm_sem_o_metodo_dele_e_metodo_sem_o_braco_sao_recusados(exemplo):
    sem_metodo = json.loads(json.dumps(exemplo))
    del sem_metodo["metodos"]["llm_local"]
    sem_medir(sem_metodo, "H6", "H7")
    [problema] = dados.validar_resultados(sem_metodo)
    assert problema.startswith("llm.local: ") and "llm_local" in problema
    del exemplo["llm"]["local"], exemplo["custos"]["llm"]["local"]
    [problema] = dados.validar_resultados(exemplo)
    assert problema.startswith("metodos.llm_local: ") and "local" in problema


def test_o_corte_do_braco_local_e_valido(exemplo):
    sem_o_braco_local(exemplo)
    assert dados.validar_resultados(exemplo) == []


@pytest.mark.parametrize("estraga, lugar, trecho", [
    (lambda r: r["custos"].pop("segundos_por_consulta"), "custos", "falta segundos_por_consulta"),
    (lambda r: r["custos"].update(segundos_por_consulta=[0.1]), "custos", "segundos_por_consulta não é"),
    (lambda r: r["custos"]["segundos_por_consulta"].update(llm=3.5), "custos.segundos_por_consulta", "'llm'"),
    (lambda r: r["custos"]["segundos_por_consulta"].update(rrf=-0.1), "custos.segundos_por_consulta", "rrf"),
    (lambda r: r["custos"]["segundos_por_consulta"].update(rrf="rápido"), "custos.segundos_por_consulta", "rrf"),
    (lambda r: r["custos"].pop("llm"), "custos", "falta llm"),
    (lambda r: r["custos"].update(llm=[]), "custos", "llm não é"),
    (lambda r: r["custos"]["llm"].pop("local"), "custos.llm", "local"),
    (lambda r: r["custos"]["llm"].update(glm=r["custos"]["llm"]["local"]), "custos.llm", "glm"),
    (lambda r: r["custos"]["llm"].update(local=5), "custos.llm.local", "um objeto"),
    *((lambda r, campo=campo: r["custos"]["llm"]["local"].pop(campo), "custos.llm.local", f"falta {campo}")
      for campo in ("tokens_entrada", "tokens_saida", "segundos", "falhas")),
    (lambda r: r["custos"]["llm"]["local"].update(tokens_saida=-1), "custos.llm.local", "tokens_saida não é"),
])
def test_custo_fora_do_contrato_e_recusado_com_o_lugar(exemplo, estraga, lugar, trecho):
    recusado(exemplo, estraga, lugar, trecho)


@pytest.mark.parametrize("estraga, lugar, trecho", [
    (lambda r: r["dados"].pop("decada"), "dados", "falta decada"),
    (lambda r: r["dados"].update(decada=[]), "dados", "decada não é"),
    (lambda r: r["dados"]["decada"].update(noventa=r["dados"]["decada"]["1990"]), "dados.decada", "'noventa'"),
    (lambda r: r["dados"]["decada"].update({"19900": r["dados"]["decada"]["1990"]}), "dados.decada", "'19900'"),
    (lambda r: r["dados"]["decada"].update({"1990": 220}), "dados.decada.1990", "um objeto"),
    *((lambda r, situacao=situacao: r["dados"]["decada"]["1990"].pop(situacao), "dados.decada.1990",
       f"falta {situacao}") for situacao in ("ok", "sem_pdf", "sem_texto", "ilegivel")),
    (lambda r: r["dados"]["decada"]["1990"].update(ok=-1), "dados.decada.1990", "ok não é"),
    (lambda r: r["dados"]["decada"]["1990"].update(ok=1.5), "dados.decada.1990", "ok não é"),
])
def test_decada_fora_do_contrato_e_recusada_com_o_lugar(exemplo, estraga, lugar, trecho):
    recusado(exemplo, estraga, lugar, trecho)


@pytest.mark.parametrize("muda", [
    lambda r: medida(r).update(n=0),
    lambda r: medida(r)["mrr_10"].update(valor=1, intervalo=[1, 1]),
    lambda r: r["llm"]["local"].update(concordancia_da_entrada=0, falhas=0, n=0,
                                       contra_a_entrada={"melhora": 0, "piora": 0, "igual": 0}),
    lambda r: r["llm"]["local"].update(concordancia_da_entrada=1),
    lambda r: r["custos"]["segundos_por_consulta"].update(rrf=0),
    lambda r: r["custos"].update(segundos_por_consulta={}),
    lambda r: r["custos"]["llm"]["local"].update(custo_usd=0.0, tokens_de_raciocinio=0),
    lambda r: r["dados"].update(decada={}),
])
def test_valor_na_beirada_do_contrato_passa(exemplo, muda):
    muda(exemplo)
    assert dados.validar_resultados(exemplo) == []


def test_a_forma_antiga_dos_resultados_e_recusada_na_h5_no_metodo_llm_e_nas_hipoteses_que_faltam(exemplo):
    metodos = exemplo["metodos"]
    antigo = exemplo | {
        "metodos": {nome: metodos[nome] for nome in metodos if not nome.startswith("llm_")} | {
            "llm": {"dispositivo": {
                "n": 300,
                "recall_1": {"valor": 0.55, "intervalo": [0.49, 0.61]},
                "recall_10": {"valor": 0.87, "intervalo": [0.83, 0.91]},
                "mrr_10": {"valor": 0.66, "intervalo": [0.61, 0.71]}}}},
        "comparacoes": exemplo["comparacoes"][:5] + [
            {"hipotese": "H5", "a": "llm", "b": "fusao", "condicao": "dispositivo", "n": 300,
             "diferenca": -0.04, "intervalo": [-0.07, -0.01], "comprovado": False}],
        "llm": {"modelo": "modelo-de-exemplo", "metodo_de_entrada": "fusao", "amostra": 300, "falhas": 6,
                "concordancia_da_entrada": 0.98},
        "custos": {
            "etapas_segundos": {"tfidf": 4.1, "bm25": 41.0, "rrf": 0.4, "fusao": 12.3},
            "segundos_por_consulta": {"tfidf": 0.002, "bm25": 0.05, "vetor_gemma300": 0.02, "vetor_e5_800": 0.06,
                                      "rrf": 0.07, "fusao": 0.08, "llm": 3.5},
            "tokens": {"entrada": 600000, "saida": 9000}, "workflow_minutos": 7.5}}
    problemas = dados.validar_resultados(antigo)
    assert [p for p in problemas if p.startswith("comparacoes[5]: ") and "comprovado" in p]
    assert [p for p in problemas if p.startswith("metodos.llm: ")]
    for hipotese in ("H6", "H7"):
        assert [p for p in problemas if f"{hipotese} na condição dispositivo" in p]


# No exemplo, a mrr_10 do bm25 no texto inteiro é 0,83, de 0,80 a 0,86, e a H1 dá 0,08, de 0,05 a 0,11.
METRICAS = ("recall_1", "recall_10", "mrr_10")


@pytest.mark.parametrize("metrica", METRICAS)
@pytest.mark.parametrize("valor", [-1, -0.01, 1.01, 2])
def test_metrica_fora_de_0_a_1_e_recusada(exemplo, metrica, valor):
    recusado(exemplo, lambda r: medida(r)[metrica].update(valor=valor), f"metodos.bm25.inteiro.{metrica}",
             "valor não é um número de 0 a 1")


@pytest.mark.parametrize("metrica", METRICAS)
@pytest.mark.parametrize("intervalo", [[-0.01, 0.99], [0.1, 1.01], [-0.5, -0.2], [1.2, 1.5]])
def test_limite_do_intervalo_da_metrica_fora_de_0_a_1_e_recusado(exemplo, metrica, intervalo):
    recusado(exemplo, lambda r: medida(r)[metrica].update(intervalo=intervalo), f"metodos.bm25.inteiro.{metrica}",
             "intervalo não é um par de números de 0 a 1 em ordem")


@pytest.mark.parametrize("metrica", METRICAS)
@pytest.mark.parametrize("valor", [0.5 - 2e-9, 0.6 + 2e-9, 0.1, 0.9])
def test_valor_da_metrica_fora_do_intervalo_e_recusado(exemplo, metrica, valor):
    recusado(exemplo, lambda r: medida(r)[metrica].update(valor=valor, intervalo=[0.5, 0.6]),
             f"metodos.bm25.inteiro.{metrica}", "valor está fora do intervalo")


@pytest.mark.parametrize("valor", [0.5, 0.6, 0.5 - 1e-10, 0.6 + 1e-10])
def test_valor_no_limite_do_intervalo_passa_com_a_folga_do_arredondamento(exemplo, valor):
    medida(exemplo)["mrr_10"].update(valor=valor, intervalo=[0.5, 0.6])
    assert dados.validar_resultados(exemplo) == []


@pytest.mark.parametrize("valor", [0, 1])
def test_metrica_nas_pontas_de_0_a_1_passa(exemplo, valor):
    medida(exemplo)["mrr_10"].update(valor=valor, intervalo=[valor, valor])
    assert dados.validar_resultados(exemplo) == []


@pytest.mark.parametrize("diferenca", [-1.01, 1.01, 2])
def test_diferenca_fora_de_menos_1_a_1_e_recusada(exemplo, diferenca):
    recusado(exemplo, lambda r: r["comparacoes"][0].update(diferenca=diferenca), "comparacoes[0]",
             "diferenca não é um número de -1 a 1")


@pytest.mark.parametrize("intervalo, comprovado", [([-1.01, 0.11], False), ([0.05, 1.01], True)])
def test_limite_do_intervalo_da_comparacao_fora_de_menos_1_a_1_e_recusado(exemplo, intervalo, comprovado):
    recusado(exemplo, lambda r: r["comparacoes"][0].update(intervalo=intervalo, comprovado=comprovado),
             "comparacoes[0]", "intervalo não é um par de números de -1 a 1 em ordem")


@pytest.mark.parametrize("diferenca", [0.05 - 2e-9, 0.11 + 2e-9, -0.08, 0.5])
def test_diferenca_fora_do_intervalo_e_recusada(exemplo, diferenca):
    recusado(exemplo, lambda r: r["comparacoes"][0].update(diferenca=diferenca), "comparacoes[0]",
             "diferenca está fora do intervalo")


@pytest.mark.parametrize("diferenca", [0.05, 0.11, 0.05 - 1e-10, 0.11 + 1e-10])
def test_diferenca_no_limite_do_intervalo_passa_com_a_folga_do_arredondamento(exemplo, diferenca):
    exemplo["comparacoes"][0]["diferenca"] = diferenca
    assert dados.validar_resultados(exemplo) == []


@pytest.mark.parametrize("diferenca", [-1, 1])
def test_diferenca_nas_pontas_de_menos_1_a_1_passa(exemplo, diferenca):
    exemplo["comparacoes"][0].update(diferenca=diferenca, intervalo=[diferenca, diferenca])
    assert dados.validar_resultados(exemplo) == []


# No exemplo, as comparações 0 a 7 são H1, H2 (dispositivo), H2 (inteiro), H3, H4, H5, H6 e H7.
@pytest.mark.parametrize("posicao", [0, 4, 5, 7])
def test_comparacao_de_um_metodo_com_ele_mesmo_e_recusada(exemplo, posicao):
    recusado(exemplo, lambda r: r["comparacoes"][posicao].update(b=r["comparacoes"][posicao]["a"]),
             f"comparacoes[{posicao}]", "a e b são o mesmo método")


def test_comparacao_com_b_que_nao_esta_em_metodos_e_recusada(exemplo):
    exemplo["vazamento"] = []
    recusado(exemplo, lambda r: r["metodos"].pop("tfidf"), "comparacoes[0]",
             "b é tfidf, que não está em metodos na condição dispositivo")


def test_comparacao_com_b_sem_a_condicao_dela_e_recusada(exemplo):
    del exemplo["metodos"]["tfidf"]["dispositivo_sem_ementa"]
    recusado(exemplo, lambda r: r["comparacoes"].append(r["comparacoes"][0] | {"condicao": "dispositivo_sem_ementa"}),
             "comparacoes[8]", "b é tfidf, que não está em metodos na condição dispositivo_sem_ementa")


def test_comparacao_com_a_sem_a_condicao_dela_e_recusada(exemplo):
    # O rrf só foi medido no dispositivo.
    recusado(exemplo, lambda r: r["comparacoes"].append(r["comparacoes"][3] | {"condicao": "inteiro"}),
             "comparacoes[8]", "a é rrf, que não está em metodos na condição inteiro")


@pytest.mark.parametrize("posicao, troca, hipotese", [
    (0, {"a": "tfidf", "b": "bm25"}, "H1"),
    (0, {"b": "acaso"}, "H1"),
    (1, {"a": "vetor_e5_800", "b": "vetor_gemma300"}, "H2"),
    (2, {"a": "vetor_e5_800", "b": "vetor_gemma300"}, "H2"),
    (3, {"a": "fusao"}, "H3"),
    (3, {"a": "vetor_gemma300", "b": "rrf"}, "H3"),
    (4, {"a": "rrf", "b": "fusao"}, "H4"),
    (5, {"a": "llm_local"}, "H5"),
    (6, {"a": "llm_sonnet"}, "H6"),
    (7, {"a": "llm_local", "b": "llm_sonnet"}, "H7"),
])
def test_par_que_nao_e_o_da_hipotese_e_recusado(exemplo, posicao, troca, hipotese):
    recusado(exemplo, lambda r: r["comparacoes"][posicao].update(troca), f"comparacoes[{posicao}]",
             f"o par da {hipotese} é ")


@pytest.mark.parametrize("posicao, troca, chave", [
    (3, {"b": "bm25"}, "comparacao_da_h3"),
    (5, {"b": "rrf"}, "entrada_do_llm"),
    (6, {"b": "bm25"}, "entrada_do_llm"),
])
def test_b_que_nao_e_o_escolhido_no_desenvolvimento_e_recusado(exemplo, posicao, troca, chave):
    recusado(exemplo, lambda r: r["comparacoes"][posicao].update(troca), f"comparacoes[{posicao}]",
             f"(o b vem de escolhas.{chave})")


def test_o_termo_de_comparacao_da_h3_pode_ser_o_bm25(exemplo):
    exemplo["escolhas"]["comparacao_da_h3"] = exemplo["comparacoes"][3]["b"] = "bm25"
    assert dados.validar_resultados(exemplo) == []


@pytest.mark.parametrize("entrada", ["bm25", "rrf", "fusao"])
def test_a_entrada_do_llm_pode_ser_o_bm25_o_rrf_ou_a_fusao(exemplo, entrada):
    exemplo["escolhas"]["entrada_do_llm"] = entrada
    exemplo["comparacoes"][5]["b"] = exemplo["comparacoes"][6]["b"] = entrada
    assert dados.validar_resultados(exemplo) == []


@pytest.mark.parametrize("escolhido", ["tfidf", "rrf", None, ["bm25"]])
def test_termo_de_comparacao_da_h3_que_nao_pode_ser_escolhido_e_recusado(exemplo, escolhido):
    recusado(exemplo, lambda r: r["escolhas"].update(comparacao_da_h3=escolhido), "escolhas",
             "comparacao_da_h3 não é um de bm25, vetor_gemma300")


def test_termo_de_comparacao_da_h3_igual_ao_b_nao_salva_a_escolha_errada(exemplo):
    exemplo["comparacoes"][3]["b"] = "tfidf"
    recusado(exemplo, lambda r: r["escolhas"].update(comparacao_da_h3="tfidf"), "escolhas", "comparacao_da_h3 não é")


@pytest.mark.parametrize("escolhido", ["llm_local", "vetor_gemma300", None, {}])
def test_entrada_do_llm_que_nao_pode_ser_escolhida_e_recusada_uma_vez(exemplo, escolhido):
    recusado(exemplo, lambda r: r["escolhas"].update(entrada_do_llm=escolhido), "escolhas",
             "entrada_do_llm não é um de bm25, rrf, fusao")


@pytest.mark.parametrize("chave, cortadas", [
    ("comparacao_da_h3", ()), ("entrada_do_llm", ()), ("entrada_do_llm", ("H5",)), ("entrada_do_llm", ("H6",))])
def test_comparacao_que_usa_uma_escolha_que_falta_e_recusada(exemplo, chave, cortadas):
    sem_medir(exemplo, *cortadas)
    recusado(exemplo, lambda r: r["escolhas"].pop(chave), "escolhas", f"falta {chave}")


@pytest.mark.parametrize("chave, cortadas", [("comparacao_da_h3", ("H3",)), ("entrada_do_llm", ("H5", "H6"))])
def test_a_escolha_que_nenhuma_comparacao_usa_pode_faltar(exemplo, chave, cortadas):
    sem_medir(exemplo, *cortadas)
    del exemplo["escolhas"][chave]
    assert dados.validar_resultados(exemplo) == []


def test_o_corte_do_rrf_e_valido(exemplo):
    del exemplo["metodos"]["rrf"], exemplo["escolhas"]["comparacao_da_h3"]
    exemplo["nao_medidos"].append({"o_que": "rrf", "motivo": "cortado por prazo"})
    sem_medir(exemplo, "H3", "H4")
    assert dados.validar_resultados(exemplo) == []


# No exemplo, o primeiro item de `vazamento` é o do tfidf, do dispositivo para o texto inteiro: 0,27, de 0,23 a 0,31.
@pytest.mark.parametrize("campo", ["metodo", "de", "para", "n", "diferenca", "intervalo"])
def test_vazamento_sem_um_campo_e_recusado_com_o_lugar(exemplo, campo):
    recusado(exemplo, lambda r: r["vazamento"][0].pop(campo), "vazamento[0]", f"falta {campo}")


@pytest.mark.parametrize("troca, trecho", [
    ({"metodo": "llm"}, "metodo não é"),
    ({"metodo": ["tfidf"]}, "metodo não é"),
    ({"de": "ementa"}, "de não é"),
    ({"para": {}}, "para não é"),
    ({"n": -1}, "n não é"),
    ({"n": 4.5}, "n não é"),
    ({"diferenca": "+0,27"}, "diferenca não é um número de -1 a 1"),
    ({"diferenca": 1.01}, "diferenca não é um número de -1 a 1"),
    ({"intervalo": [0.23, 1.01]}, "intervalo não é um par de números de -1 a 1 em ordem"),
    ({"intervalo": [0.31, 0.23]}, "intervalo não é"),
    ({"diferenca": 0.31 + 2e-9}, "diferenca está fora do intervalo"),
    ({"diferenca": 0.23 - 2e-9}, "diferenca está fora do intervalo"),
    ({"para": "dispositivo"}, "de e para são a mesma condição"),
    ({"de": "inteiro"}, "de e para são a mesma condição"),
])
def test_vazamento_fora_do_contrato_e_recusado_com_o_lugar(exemplo, troca, trecho):
    recusado(exemplo, lambda r: r["vazamento"][0].update(troca), "vazamento[0]", trecho)


@pytest.mark.parametrize("condicao, campo", [("dispositivo", "de"), ("inteiro", "para")])
def test_vazamento_de_metodo_sem_uma_das_duas_condicoes_e_recusado(exemplo, condicao, campo):
    # O vetor_gemma300 é o terceiro item. Sem a comparação dele nessa condição, o único defeito é o do vazamento.
    sem_medir(exemplo, "H3", "H2 na condição " + condicao)
    recusado(exemplo, lambda r: r["metodos"]["vetor_gemma300"].pop(condicao), "vazamento[2]",
             f"{campo} é {condicao}, e vetor_gemma300 não está em metodos nessa condição")


def test_vazamento_de_metodo_que_nao_esta_em_metodos_e_recusado(exemplo):
    recusado(exemplo, lambda r: r["vazamento"].append(r["vazamento"][0] | {"metodo": "vetor_gemma300"}
                                                      | {"para": "dispositivo_sem_ementa"}),
             "vazamento[4]", "para é dispositivo_sem_ementa, e vetor_gemma300 não está em metodos nessa condição")
    exemplo["vazamento"][4] = exemplo["vazamento"][0] | {"metodo": "llm_local"}
    del exemplo["metodos"]["llm_local"], exemplo["llm"]["local"], exemplo["custos"]["llm"]["local"]
    sem_medir(exemplo, "H6", "H7")
    assert dados.validar_resultados(exemplo) == [
        f"vazamento[4]: {campo} é {condicao}, e llm_local não está em metodos nessa condição"
        for campo, condicao in (("de", "dispositivo"), ("para", "inteiro"))]


def test_vazamento_que_nao_e_um_objeto_e_recusado(exemplo):
    recusado(exemplo, lambda r: r["vazamento"].append("tfidf"), "vazamento[4]", "não é um objeto")


@pytest.mark.parametrize("diferenca", [0.23 - 1e-10, 0.31 + 1e-10])
def test_vazamento_no_limite_do_intervalo_passa_com_a_folga_do_arredondamento(exemplo, diferenca):
    exemplo["vazamento"][0]["diferenca"] = diferenca
    assert dados.validar_resultados(exemplo) == []


@pytest.mark.parametrize("estraga, lugar, trecho", [
    (lambda r: r["cortes"].update(ocr=[]), "cortes.ocr", "não é um objeto"),
    (lambda r: r["cortes"]["ocr"].update(com=90), "cortes.ocr.com", "não é um objeto"),
    (lambda r: r["cortes"]["ocr"]["com"].pop("n"), "cortes.ocr.com", "falta n"),
    (lambda r: r["cortes"]["ocr"]["com"].update(n=-1), "cortes.ocr.com", "n não é"),
    (lambda r: r["cortes"]["ocr"]["com"].update(n=90.5), "cortes.ocr.com", "n não é"),
    (lambda r: r["cortes"]["ocr"]["com"].update(bm25=2), "cortes.ocr.com", "bm25 não é um número de 0 a 1"),
    (lambda r: r["cortes"]["ocr"]["com"].update(rrf=-0.01), "cortes.ocr.com", "rrf não é um número de 0 a 1"),
    (lambda r: r["cortes"]["ocr"]["com"].update(fusao=None), "cortes.ocr.com", "fusao não é um número de 0 a 1"),
    (lambda r: r["cortes"]["ocr"]["com"].update(llm_local="0,5"), "cortes.ocr.com", "llm_local não é"),
])
def test_corte_fora_do_contrato_e_recusado_com_o_lugar(exemplo, estraga, lugar, trecho):
    recusado(exemplo, estraga, lugar, trecho)


def test_cortes_sem_o_do_cabecalho_sao_recusados(exemplo):
    recusado(exemplo, lambda r: r["cortes"].pop("cabecalho"), "cortes", "falta cabecalho")


def test_grupo_desconhecido_no_corte_pelo_cabecalho_e_recusado(exemplo):
    # Sem consulta nenhuma, para a soma continuar certa: o defeito é só o nome.
    recusado(exemplo, lambda r: r["cortes"]["cabecalho"].update(outro={"n": 0}), "cortes.cabecalho",
             "'outro' não é um grupo (retirado, mantido)")


# No exemplo, 370 com o cabeçalho retirado e 40 com ele mantido, das 410 consultas do teste.
@pytest.mark.parametrize("estraga, trecho", [
    (lambda r: r["cortes"]["cabecalho"]["mantido"].update(n=41),
     "retirado e mantido somam 411 consultas, e populacao.teste diz 410"),
    (lambda r: r["cortes"]["cabecalho"]["retirado"].update(n=369),
     "retirado e mantido somam 409 consultas, e populacao.teste diz 410"),
    (lambda r: r["cortes"]["cabecalho"].pop("mantido"),
     "retirado e mantido somam 370 consultas, e populacao.teste diz 410"),
    (lambda r: r["populacao"].update(teste=500),
     "retirado e mantido somam 410 consultas, e populacao.teste diz 500"),
])
def test_grupos_do_cabecalho_que_nao_somam_o_teste_sao_recusados_com_os_numeros(exemplo, estraga, trecho):
    recusado(exemplo, estraga, "cortes.cabecalho", trecho)


@pytest.mark.parametrize("estraga, trecho", [
    (lambda r: r["populacao"].pop("teste"), "falta teste"),
    (lambda r: r["populacao"].update(teste="410"), "teste não é um número inteiro"),
])
def test_populacao_sem_a_contagem_do_teste_e_recusada(exemplo, estraga, trecho):
    recusado(exemplo, estraga, "populacao", trecho)


def test_corte_pelo_cabecalho_com_um_grupo_so_passa_quando_ele_tem_o_teste_inteiro(exemplo):
    exemplo["cortes"]["cabecalho"] = {"retirado": {"n": 410, "bm25": 0.57}}
    assert dados.validar_resultados(exemplo) == []


@pytest.mark.parametrize("muda", [
    lambda r: r["cortes"]["ocr"]["com"].update(n=0, bm25=0, rrf=1),
    lambda r: r["cortes"]["ocr"]["com"].update(observacao="poucas consultas"),
    lambda r: r["cortes"].update(ocr={}),
    lambda r: r.update(cortes={"cabecalho": r["cortes"]["cabecalho"]}, vazamento=[]),
])
def test_corte_e_vazamento_na_beirada_do_contrato_passam(exemplo, muda):
    muda(exemplo)
    assert dados.validar_resultados(exemplo) == []


@pytest.mark.parametrize("chave, valor", [
    ("metodos", {"bm25": {"inteiro": {"n": None, "recall_1": [], "recall_10": {}, "mrr_10": {"valor": {}}}}}),
    ("comparacoes", [None, [], {}, {"hipotese": {}, "a": [], "b": {}, "condicao": [], "intervalo": {}}]),
    ("nao_medidos", [None, [], {}, {"o_que": {}, "motivo": []}]),
    ("llm", {"sonnet": None, "outro": []}),
    ("custos", {"segundos_por_consulta": None, "llm": None}),
    ("dados", {"decada": {"1990": None, "": {}}}),
    ("escolhas", {"comparacao_da_h3": {}, "entrada_do_llm": []}),
    ("vazamento", [None, [], {}, {"metodo": {}, "de": [], "para": {}, "diferenca": [], "intervalo": {}}]),
    ("cortes", {"ocr": None, "verbo": {"aprova": [], "altera": {"n": {}, "bm25": {}}}, "": 3}),
    ("cortes", {"cabecalho": 3}),
    ("cortes", {"cabecalho": {"retirado": {"n": []}, "mantido": None}}),
])
def test_resultados_com_qualquer_forma_errada_dao_problemas_e_nao_uma_excecao(exemplo, chave, valor):
    problemas = dados.validar_resultados(exemplo | {chave: valor})
    assert problemas and all(isinstance(problema, str) and "\n" not in problema for problema in problemas)


# -- o endereço, as omissões e o número de pessoa ------------------------------------------------------------------
def test_o_ato_individual_da_fixture_nao_tem_endereco():
    assert {a["id"]: a["url_pdf"] for a in dados.ler_atos(MINIMO)}[INDIVIDUAL] == ""


def test_ato_geral_sem_endereco(retrato):
    _trocar_na_tabela(retrato, ESTAGIO_1997, "https://soc.ufpr.br/exemplo/resolucao-37-97-cepe.pdf", "")
    _um_problema(retrato, "atos.csv", ESTAGIO_1997, "url_pdf")


def test_ato_individual_com_endereco(retrato):
    _trocar_na_tabela(retrato, INDIVIDUAL, "2014-09-02,,,", "2014-09-02,,https://soc.ufpr.br/exemplo/fulano.pdf,")
    _um_problema(retrato, "atos.csv", INDIVIDUAL, "individual", "url_pdf")
    assert "fulano" not in dados.validar_dados(retrato)[0]


def _mudar_manifesto(pasta, mudar):
    manifesto = json.loads((pasta / "manifesto.json").read_text(encoding="utf-8"))
    mudar(manifesto)
    _escrever_json(pasta / "manifesto.json", manifesto)


@pytest.mark.parametrize("chave", ["omitidos", "individuais_por_lista"])
def test_manifesto_sem_chave_das_omissoes_ou_da_lista(retrato, chave):
    _mudar_manifesto(retrato, lambda m: m.pop(chave))
    _um_problema(retrato, "manifesto.json", "falta", chave)


@pytest.mark.parametrize("chave, valor", [
    ("omitidos", 0), ("omitidos", [0, 0, 0]), ("individuais_por_lista", "0"), ("individuais_por_lista", True),
    ("individuais_por_lista", 1.0)], ids=str)
def test_manifesto_com_chave_das_omissoes_ou_da_lista_de_outro_tipo(retrato, chave, valor):
    _mudar_manifesto(retrato, lambda m: m.update({chave: valor}))
    _um_problema(retrato, "manifesto.json", chave)


@pytest.mark.parametrize("campo", ["cpf", "siape", "email", "atos"])
def test_omitidos_sem_uma_das_contagens(retrato, campo):
    _mudar_manifesto(retrato, lambda m: m["omitidos"].pop(campo))
    _um_problema(retrato, "manifesto.json", "omitidos", f"falta {campo}")


@pytest.mark.parametrize("campo", ["cpf", "siape", "email", "atos"])
@pytest.mark.parametrize("valor", [-1, 1.0, "1", True, None], ids=repr)
def test_omitidos_com_contagem_que_nao_e_inteiro_nao_negativo(retrato, campo, valor):
    _mudar_manifesto(retrato, lambda m: m["omitidos"].update({campo: valor}))
    _um_problema(retrato, "manifesto.json", "omitidos", campo)


def test_omitidos_com_contagens_maiores_que_zero_passa(retrato):
    _mudar_manifesto(retrato, lambda m: m.update(omitidos={"cpf": 3, "siape": 2, "email": 5, "atos": 4}, individuais_por_lista=1))
    assert dados.validar_dados(retrato) == []


def cpf():
    """Um CPF de verificadores certos, montado na hora: nenhum fica escrito no arquivo.

    Feito à mão para a base 000000001: a primeira soma é 1×2 = 2, resto 2, dígito 9; a segunda é 1×3 + 9×2 = 21,
    resto 10, dígito 1. Resto 0 ou 1 dá dígito 0.
    """
    digitos = "123456789"
    for _ in range(2):
        resto = sum(int(d) * peso for d, peso in zip(digitos, range(len(digitos) + 1, 1, -1))) % 11
        digitos += str(0 if resto < 2 else 11 - resto)
    return digitos


NUMEROS = {"cpf": (f"CPF {cpf()}", cpf()), "siape": ("SIAPE 1234567", "1234567")}


def _recusado_sem_dizer(pasta, arquivo, id_, o_que, *segredos):
    """Há um problema, e um só, que diz `o_que` do ato no arquivo, e nenhum repete um dos `segredos`."""
    problemas = dados.validar_dados(pasta)
    achados = [p for p in problemas if o_que in p]
    assert len(achados) == 1 and arquivo in achados[0] and id_ in achados[0], problemas
    assert all(segredo not in p for p in problemas for segredo in segredos), problemas


def _recusado_sem_dizer_o_numero(pasta, arquivo, id_, numero):
    _recusado_sem_dizer(pasta, arquivo, id_, "número de CPF ou SIAPE", numero)
    assert not [p for p in dados.validar_dados(pasta) if "e-mail" in p]


@pytest.mark.parametrize("tipo", NUMEROS)
def test_numero_de_pessoa_na_ementa_e_recusado(retrato, tipo):
    escrito, numero = NUMEROS[tipo]
    _trocar_na_tabela(retrato, ESTAGIO_1997, "Fixa normas", f"Fixa normas do {escrito}")
    _recusado_sem_dizer_o_numero(retrato, "atos.csv", ESTAGIO_1997, numero)


@pytest.mark.parametrize("tipo", NUMEROS)
def test_numero_de_pessoa_no_titulo_e_recusado(retrato, tipo):
    escrito, numero = NUMEROS[tipo]
    _trocar_na_tabela(retrato, INDIVIDUAL, "Resolução nº 21/14-COUN", f"Resolução do {escrito}")
    _recusado_sem_dizer_o_numero(retrato, "atos.csv", INDIVIDUAL, numero)


@pytest.mark.parametrize("tipo", NUMEROS)
def test_numero_de_pessoa_no_texto_e_recusado(retrato, tipo):
    escrito, numero = NUMEROS[tipo]
    _trocar_textos(retrato, lambda linhas: [
        x | {"texto": f"{x['texto']} {escrito}"} if x["id"] == ESTAGIO_1997 else x for x in linhas])
    _recusado_sem_dizer_o_numero(retrato, "textos.jsonl.gz", ESTAGIO_1997, numero)


def test_numero_de_pessoa_na_linha_repetida_de_um_texto_tambem_e_recusado(retrato):
    escrito, numero = NUMEROS["siape"]
    _trocar_textos(retrato, lambda linhas: [{"id": ESTAGIO_1997, "texto": escrito}, *linhas])
    _recusado_sem_dizer_o_numero(retrato, "textos.jsonl.gz", ESTAGIO_1997, numero)


def test_texto_com_a_marca_no_lugar_do_numero_passa(retrato):
    trocado = "CPF [omitido] e SIAPE [omitido]."
    _trocar_textos(retrato, lambda linhas: [
        x | {"texto": f"{x['texto']}\n{trocado}"} if x["id"] == ESTAGIO_1997 else x for x in linhas])
    _trocar_na_tabela(retrato, ESTAGIO_1997, ",407,", f",{407 + 1 + len(trocado)},")
    assert dados.validar_dados(retrato) == []


# Montado na hora: nenhum e-mail fica escrito no arquivo.
LOCAL, DOMINIO = "beltrano.souza", "provedor.exemplo.org"
DE_FORA = LOCAL + "@" + DOMINIO
DA_CASA = "secretaria" + "@" + "inf.ufpr.br"
NO_ATO = {
    "ementa": (ESTAGIO_1997, "atos.csv", lambda pasta, escrito: _trocar_na_tabela(
        pasta, ESTAGIO_1997, "Fixa normas", f"Fixa normas de {escrito}")),
    "titulo": (INDIVIDUAL, "atos.csv", lambda pasta, escrito: _trocar_na_tabela(
        pasta, INDIVIDUAL, "Resolução nº 21/14-COUN", f"Resolução de {escrito}")),
    "texto": (ESTAGIO_1997, "textos.jsonl.gz", lambda pasta, escrito: _trocar_textos(pasta, lambda linhas: [
        x | {"texto": f"{x['texto']} {escrito}"} if x["id"] == ESTAGIO_1997 else x for x in linhas])),
}


@pytest.mark.parametrize("sinal", ["@", "&"])
@pytest.mark.parametrize("onde", NO_ATO)
def test_email_de_fora_e_recusado_sem_a_mensagem_dizer_o_endereco(retrato, onde, sinal):
    id_, arquivo, estragar = NO_ATO[onde]
    estragar(retrato, LOCAL + sinal + DOMINIO)
    _recusado_sem_dizer(retrato, arquivo, id_, "e-mail de fora da universidade", LOCAL, DOMINIO)
    assert not [p for p in dados.validar_dados(retrato) if "CPF" in p]


# A forma sem arroba: o trecho sem branco que termina no domínio de um provedor de e-mail conhecido.
DE_PROVEDOR = LOCAL + ")a" + "gmail.com.br"


@pytest.mark.parametrize("onde", NO_ATO)
def test_email_de_fora_com_a_arroba_trocada_e_recusado_sem_a_mensagem_dizer_o_endereco(retrato, onde):
    id_, arquivo, estragar = NO_ATO[onde]
    estragar(retrato, DE_PROVEDOR)
    _recusado_sem_dizer(retrato, arquivo, id_, "e-mail de fora da universidade", LOCAL, "gmail.com")
    assert not [p for p in dados.validar_dados(retrato) if "CPF" in p]


@pytest.mark.parametrize("onde", NO_ATO)
def test_email_da_universidade_passa(retrato, onde):
    _, _, estragar = NO_ATO[onde]
    estragar(retrato, DA_CASA)
    # O texto que cresce deixa de bater com `caracteres`, e só isso pode ser acusado.
    assert [p for p in dados.validar_dados(retrato) if "caracteres" not in p] == []


def test_numero_e_email_no_mesmo_texto_sao_dois_problemas(retrato):
    id_, arquivo, estragar = NO_ATO["texto"]
    estragar(retrato, f"SIAPE 1234567, {DE_FORA}")
    _recusado_sem_dizer(retrato, arquivo, id_, "número de CPF ou SIAPE", "1234567", LOCAL, DOMINIO)
    _recusado_sem_dizer(retrato, arquivo, id_, "e-mail de fora da universidade", "1234567", LOCAL, DOMINIO)
