"""A busca por vetores do estudo, pelas funções públicas de `estudo.denso`.

O modelo é a fronteira: no lugar dele entra um codificador postiço, com vetores de duas dimensões escritos à mão, para a
ordem certa ser conhecida. O retrato é a fixture `minimo/`, com os atos que alguns testes acrescentam a ela.
"""

import hashlib
import json
import math
import os
import shutil
import subprocess
import sys
import types
from datetime import datetime, timedelta, timezone
from pathlib import Path

import numpy as np
import pytest

from estudo import dados
from estudo.__main__ import main as estudo
from estudo.denso import Codificador, ModeloIndisponivel, gerar, impressao_do_cache, rank_denso

MINIMO = Path(__file__).resolve().parent / "fixtures" / "estudo" / "minimo"
AGORA = datetime(2026, 12, 31, 14, 30, tzinfo=timezone(timedelta(hours=-3)))

MOCAO = "ato-1019f939ce"
INSTRUCAO = "cepe-instrucao_normativa-1-2012"
ESTAGIO_2005 = "cepe-resolucao-12-2005"
ESTAGIO_1997 = "cepe-resolucao-37-1997"
TAXAS = "coplad-resolucao-8-2016"
REGIMENTO = "coun-resolucao-5-2020"
NA_POPULACAO = [MOCAO, INSTRUCAO, ESTAGIO_2005, ESTAGIO_1997, TAXAS, REGIMENTO]

# Um pedaço do texto de cada ato que só o trecho dele tem, na condição «dispositivo».
DA_MOCAO = "Os conselheiros manifestam apoio"
DA_INSTRUCAO = "são registradas pela coordenação"
DO_ESTAGIO_2005 = "tem a carga horária prevista"
DO_ESTAGIO_1997 = "faz parte do currículo"
DAS_TAXAS = "Multa por dia de atraso"
DO_REGIMENTO = "reúne a biblioteca central"
CONSULTA_DAS_TAXAS = "query: Aprova a tabela de taxas"


class Postico:
    """Codificador de duas dimensões: o vetor de um texto é o da primeira marca que ele contém, ou `resto`.

    O relógio dele só anda no trabalho: 100 segundos para abrir o modelo e 1 por texto codificado.
    """

    def __init__(self, vetores=None, resto=(1.0, 0.0)):
        self.vetores = vetores or {}
        self.resto = resto
        self.recebidos = []
        self.segundos = 0.0

    def abrir(self, modelo):
        self.segundos += 100
        return Codificador(self.codificar, "Placa de teste")

    def codificar(self, textos):
        self.recebidos += textos
        self.segundos += len(textos)
        return [next((v for marca, v in self.vetores.items() if marca in texto), self.resto) for texto in textos]


@pytest.fixture
def retrato(tmp_path):
    """Uma cópia da fixture, para o teste mudar."""
    return Path(shutil.copytree(MINIMO, tmp_path / "publico"))


@pytest.fixture
def rodar(retrato, tmp_path):
    """Faz a rodada com o codificador postiço e devolve a pasta em que o cache ficou."""
    def por(postico, configuracao="gemma300", condicao="dispositivo", **opcoes):
        gerar(retrato, tmp_path / "saida", configuracao, condicao, abrir=postico.abrir,
              relogio=lambda: postico.segundos, agora=lambda: AGORA, **opcoes)
        return tmp_path / "saida"
    return por


def ler_ficha(pasta, configuracao="gemma300", condicao="dispositivo"):
    return json.loads((pasta / f"denso_{configuracao}_{condicao}.json").read_text(encoding="utf-8"))


def acrescentar(retrato, textos):
    """Põe no retrato um ato da população para cada `{id: texto}`, igual em tudo o mais ao regimento da fixture."""
    atos = dados.ler_atos(retrato)
    molde = next(ato for ato in atos if ato["id"] == REGIMENTO)
    dados.gravar_atos(retrato, atos + [
        molde | {"id": id_, "caracteres": len(texto), "inicio_dispositivo": 0} for id_, texto in textos.items()])
    dados.gravar_textos(retrato, dados.ler_textos(retrato) | textos)


# -- o ranking -----------------------------------------------------------------------------------------------------
def test_os_atos_saem_pelo_cosseno_com_a_consulta_e_o_empate_pelo_id(rodar):
    # Vetores de tamanhos diferentes: o que conta é o ângulo com a consulta, que está no eixo x.
    pasta = rodar(Postico({
        CONSULTA_DAS_TAXAS: (2, 0), DA_MOCAO: (3, 4), DA_INSTRUCAO: (40, 30), DO_ESTAGIO_2005: (0, 1),
        DO_ESTAGIO_1997: (0, 9), DAS_TAXAS: (5, 0), DO_REGIMENTO: (-3, 4)}))

    ranking = rank_denso(pasta, "gemma300", "dispositivo")[TAXAS]

    assert [ato for ato, _ in ranking] == [TAXAS, INSTRUCAO, MOCAO, ESTAGIO_2005, ESTAGIO_1997, REGIMENTO]
    assert [ponto for _, ponto in ranking] == pytest.approx([1, 0.8, 0.6, 0, 0, -0.6], abs=1e-6)


def test_o_ato_vale_pelo_melhor_trecho_dele(rodar):
    # Com 300 caracteres, o texto inteiro das duas resoluções do estágio dá dois trechos, separados no artigo 2º.
    pasta = rodar(Postico({
        CONSULTA_DAS_TAXAS: (1, 0), DO_ESTAGIO_2005: (0, 1), "acompanhado por um professor": (4, 3),
        DO_ESTAGIO_1997: (3, 4), "não pode coincidir": (-1, 0)}, resto=(-1, 0)), condicao="inteiro")

    pontos = dict(rank_denso(pasta, "gemma300", "inteiro")[TAXAS])

    assert pontos[ESTAGIO_2005] == pytest.approx(0.8, abs=1e-6)
    assert pontos[ESTAGIO_1997] == pytest.approx(0.6, abs=1e-6)


def test_entram_as_consultas_das_duas_metades_e_cada_uma_tem_o_seu_ranking(rodar):
    # A das taxas é da metade de desenvolvimento, e a do regimento, da de teste.
    pasta = rodar(Postico({
        CONSULTA_DAS_TAXAS: (1, 0), "query: Aprova o regimento": (0, 1), DAS_TAXAS: (1, 0), DO_REGIMENTO: (0, 1)},
        resto=(-1, -1)))

    ranking = rank_denso(pasta, "gemma300", "dispositivo")

    assert list(ranking) == NA_POPULACAO
    assert ranking[TAXAS][0][0] == TAXAS and ranking[REGIMENTO][0][0] == REGIMENTO


def test_o_cache_guarda_os_100_primeiros_atos_de_cada_consulta(retrato, rodar):
    novos = [f"cepe-resolucao-{n}-2030" for n in range(100, 202)]
    acrescentar(retrato, {id_: "Art. 1º Este é o texto de uma resolução a mais." for id_ in novos})
    # Todos os atos a mais empatam no primeiro lugar, e os da fixture ficam atrás deles.
    pasta = rodar(Postico({"query: ": (1, 0), "resolução a mais": (1, 0)}, resto=(0, 1)))

    ranking = rank_denso(pasta, "gemma300", "dispositivo")

    assert [ato for ato, _ in ranking[TAXAS]] == novos[:100]


# -- o que o modelo recebe -----------------------------------------------------------------------------------------
TITULO_E_TEXTO_DAS_TAXAS = (
    "Resolução nº 08/16-COPLAD",
    "UNIVERSIDADE FEDERAL DO PARANÁ\nRESOLUÇÃO Nº 08/16-COPLAD\n"
    "Aprova a tabela de taxas dos serviços prestados pelas bibliotecas.\nTABELA\n"
    "Multa por dia de atraso na devolução de livro: dois reais.\n"
    "Segunda via da carteira da biblioteca: dez reais.")


@pytest.mark.parametrize("configuracao, trecho, consulta", [
    ("gemma300", "title: {} | text: {}", "task: search result | query: {}"),
    ("e5_800", "passage: {}\n{}", "query: {}")])
def test_o_trecho_e_a_consulta_chegam_ao_modelo_com_o_prefixo_dele(rodar, configuracao, trecho, consulta):
    postico = Postico()
    rodar(postico, configuracao)

    assert trecho.format(*TITULO_E_TEXTO_DAS_TAXAS) in postico.recebidos
    # Como a listagem publica: em maiúsculas e sem acento, sem normalizar.
    assert consulta.format("FIXA NORMAS PARA O ESTAGIO OBRIGATORIO NOS CURSOS DE GRADUACAO.") in postico.recebidos


def test_a_anotacao_de_situacao_da_ementa_nao_vai_na_consulta(retrato, rodar):
    atos = dados.ler_atos(retrato)
    for ato in atos:
        if ato["id"] == TAXAS:
            ato["ementa"] += " (Alterada pela Resolução nº 99/99-COPLAD)"
    dados.gravar_atos(retrato, atos)
    postico = Postico()
    rodar(postico)

    assert ("task: search result | query: Aprova a tabela de taxas dos serviços prestados pelas bibliotecas."
            in postico.recebidos)


def test_o_modelo_que_abre_e_o_da_configuracao(rodar):
    abertos = []

    class Anota(Postico):
        def abrir(self, modelo):
            abertos.append(modelo.nome)
            return super().abrir(modelo)

    rodar(Anota(), "gemma300")
    rodar(Anota(), "e5_800")

    assert abertos == ["google/embeddinggemma-300m", "intfloat/multilingual-e5-large"]


def test_o_paragrafo_curto_do_ato_entra_num_trecho_codificado(rodar):
    # São 78 caracteres num ato que passa de 300: a divisão que descarta o pedaço curto o deixaria de fora.
    postico = Postico()
    pasta = rodar(postico, condicao="inteiro")

    curto = "Art. 2º O empréstimo de livros é aberto a estudantes, professores e técnicos."
    assert any(curto in texto for texto in postico.recebidos)
    assert ler_ficha(pasta, condicao="inteiro")["maior_trecho"] == 353


def test_na_configuracao_de_800_o_fim_de_um_trecho_abre_o_seguinte(retrato, rodar):
    # Doze frases de 100 caracteres: a sobreposição de 150 comporta uma inteira, e não duas.
    frases = [f"A frase de número {n:02d} do texto comprido {'a' * 60}." for n in range(1, 13)]
    acrescentar(retrato, {"cepe-resolucao-900-2030": " ".join(frases)})
    postico = Postico()
    rodar(postico, "e5_800")

    trechos = [texto for texto in postico.recebidos if "texto comprido" in texto]
    onde = [[n for n, trecho in enumerate(trechos) if frase in trecho] for frase in frases]
    assert {len(frase) for frase in frases} == {100}
    assert len(trechos) == 2 and onde.count([0, 1]) == 1 and [] not in onde


@pytest.mark.parametrize("condicao, tem", [("inteiro", True), ("dispositivo", False)])
def test_a_condicao_diz_se_o_cabecalho_do_ato_e_codificado(rodar, condicao, tem):
    postico = Postico()
    rodar(postico, condicao=condicao)

    assert any("RESOLUÇÃO Nº 37/97-CEPE" in texto for texto in postico.recebidos) is tem


# -- a ficha -------------------------------------------------------------------------------------------------------
def sha256(caminho):
    return hashlib.sha256(caminho.read_bytes()).hexdigest()


def test_a_ficha_da_gemma300_diz_tudo_o_que_a_rodada_usou(retrato, rodar):
    ficha = ler_ficha(rodar(Postico(), condicao="inteiro"), condicao="inteiro")

    impressao = ficha.pop("sha256_trechos")
    assert len(impressao) == 64
    assert ficha == {
        "configuracao": "gemma300", "condicao": "inteiro",
        "modelo": "google/embeddinggemma-300m", "dimensoes": 2,
        "prefixo_trecho": "title: <título> | text: ", "prefixo_pergunta": "task: search result | query: ",
        "divisao": {"modo": "frases", "max_chars": 300, "sobreposicao": 0, "curtos": "colar"},
        "trechos": 9, "maior_trecho": 353, "consultas": 6,
        "data": "2026-12-31T14:30:00-03:00",
        # Um segundo por texto: nove trechos e seis consultas. Os 100 de abrir o modelo não contam.
        "segundos": 15.0, "segundos_consultas": 6.0, "equipamento": "Placa de teste",
        "insumos": {"atos.csv": sha256(retrato / "atos.csv"), "textos.jsonl.gz": sha256(retrato / "textos.jsonl.gz")}}
    assert ficha["insumos"] == dados.insumos(retrato)


def test_a_ficha_da_e5_800_tem_o_modelo_a_divisao_e_os_prefixos_dela(rodar):
    ficha = ler_ficha(rodar(Postico(), "e5_800", "inteiro"), "e5_800", "inteiro")

    assert ficha["modelo"] == "intfloat/multilingual-e5-large"
    assert ficha["divisao"] == {"modo": "frases", "max_chars": 800, "sobreposicao": 150, "curtos": "colar"}
    assert (ficha["prefixo_trecho"], ficha["prefixo_pergunta"]) == ("passage: <título>\\n", "query: ")
    assert (ficha["trechos"], ficha["maior_trecho"]) == (6, 428)


def test_a_impressao_gravada_e_a_dos_trechos_que_o_modelo_recebeu(rodar):
    postico = Postico()
    pasta = rodar(postico, condicao="inteiro")

    # Os trechos como o modelo os recebeu: na ordem do ato e, no ato, na do texto.
    titulos = {ato["titulo"]: ato["id"] for ato in dados.ler_atos(MINIMO)}
    resumo, vistos = hashlib.sha256(), []
    for recebido in postico.recebidos:
        if recebido.startswith("title: "):
            titulo, texto = recebido.removeprefix("title: ").split(" | text: ", 1)
            ato = titulos[titulo]
            resumo.update(f"{ato}\0{vistos.count(ato)}\0{texto}\0".encode())
            vistos.append(ato)
    assert len(vistos) == 9
    assert impressao_do_cache(pasta, "gemma300", "inteiro") == resumo.hexdigest()


# -- a validação ---------------------------------------------------------------------------------------------------
def levar_ao_retrato(pasta, retrato):
    shutil.copytree(pasta, retrato / "cache")


def test_o_cache_de_uma_rodada_inteira_passa_na_validacao(retrato, rodar):
    levar_ao_retrato(rodar(Postico()), retrato)

    assert dados.validar_dados(retrato) == []


def test_o_cache_de_antes_de_a_tabela_mudar_e_velho(retrato, rodar):
    levar_ao_retrato(rodar(Postico()), retrato)
    tabela = retrato / "atos.csv"
    tabela.write_bytes(tabela.read_bytes().replace("Moção de apoio".encode(), "Moção de amparo".encode()))

    velhos = [problema for problema in dados.validar_dados(retrato) if "cache velho" in problema]
    assert len(velhos) == 1
    assert "denso_gemma300_dispositivo.json" in velhos[0] and "atos.csv" in velhos[0]


def test_o_recorte_usa_as_primeiras_consultas_e_o_cache_dele_nao_e_valido(retrato, rodar):
    pasta = rodar(Postico(), recorte=2)
    levar_ao_retrato(pasta, retrato)

    ranking = rank_denso(pasta, "gemma300", "dispositivo")
    assert list(ranking) == [MOCAO, INSTRUCAO]
    assert len(ranking[MOCAO]) == 6  # a consulta procura entre todos os atos
    assert ler_ficha(pasta)["recorte"] == 2 and ler_ficha(pasta)["consultas"] == 2
    assert [p for p in dados.validar_dados(retrato) if "rodada parcial (recorte)" in p]


def test_recorte_maior_que_o_numero_de_consultas_ainda_marca_o_cache(rodar):
    assert ler_ficha(rodar(Postico(), recorte=50))["recorte"] == 50


def test_o_recorte_de_tres_consultas_pega_as_tres_primeiras_pelo_id(rodar):
    # As consultas de dev vêm antes as de teste; pelo id, as três primeiras são duas de dev e a da resolução de 2005.
    pasta = rodar(Postico(), recorte=3)

    assert list(rank_denso(pasta, "gemma300", "dispositivo")) == [MOCAO, INSTRUCAO, ESTAGIO_2005]


# -- o que para a rodada -------------------------------------------------------------------------------------------
@pytest.mark.parametrize("opcoes, dito", [
    ({"configuracao": "bert"}, "bert"), ({"condicao": "dispositivo_sem_ementa"}, "dispositivo_sem_ementa"),
    ({"recorte": 0}, "recorte"), ({"recorte": -1}, "recorte")])
def test_pedido_fora_do_que_o_comando_faz_e_recusado(rodar, tmp_path, opcoes, dito):
    with pytest.raises(ValueError, match=dito):
        rodar(Postico(), **opcoes)
    assert not (tmp_path / "saida").exists()


@pytest.mark.parametrize("vetor", [(math.nan, 0), (math.inf, 0), (0, 0)])
def test_vetor_que_nao_da_cosseno_para_a_rodada_sem_gravar(rodar, tmp_path, vetor):
    with pytest.raises(ValueError, match="vetor"):
        rodar(Postico({DAS_TAXAS: vetor}))
    assert not (tmp_path / "saida").exists()


def test_retrato_sem_ato_para_codificar_para_a_rodada_sem_gravar(retrato, rodar, tmp_path):
    dados.gravar_atos(retrato, [])
    dados.gravar_textos(retrato, {})

    with pytest.raises(ValueError, match="não tem trecho ou consulta"):
        rodar(Postico())
    assert not (tmp_path / "saida").exists()


def test_modelo_que_nao_esta_baixado_da_erro_claro_e_nada_e_gravado(rodar, tmp_path):
    class Ausente(Postico):
        def abrir(self, modelo):
            raise OSError("não está nos arquivos locais")

    with pytest.raises(ModeloIndisponivel, match="google/embeddinggemma-300m.*baixado.*não está nos arquivos locais"):
        rodar(Ausente())
    assert not (tmp_path / "saida").exists()


# -- o comando, com o modelo de verdade trocado na fronteira -------------------------------------------------------
class ModeloPostico:
    """No lugar do `SentenceTransformer`: só abre o que já está no disco, e o resto ele baixaria.

    Como o de verdade, lê só as `max_seq_length` primeiras palavras do texto, que de fábrica são três. Com meia precisão,
    o modelo que não a aceita devolve o que não é número.
    """

    baixados = {"google/embeddinggemma-300m", "intfloat/multilingual-e5-large"}

    def __init__(self, nome, device, local_files_only=False):
        sem_rede = os.environ["HF_HUB_OFFLINE"] == os.environ["TRANSFORMERS_OFFLINE"] == "1"
        if nome not in self.baixados and local_files_only and sem_rede:
            raise OSError("não está nos arquivos locais")
        self.nome, self.device, self.max_seq_length, self.meia = nome, device, 3, False

    def half(self):
        self.meia = True

    def na_precisao(self, vetores):
        """Só a placa tem meia precisão: com ela, os vetores saem arredondados a 16 bits; na cpu, a conta é a cheia."""
        return vetores.astype(np.float16) if self.meia and self.device == "cuda" else vetores

    def encode(self, textos, **opcoes):
        if self.meia and "gemma" in self.nome:
            return np.full((len(textos), 2), np.nan)
        lidos = [" ".join(texto.split()[:self.max_seq_length]) for texto in textos]
        return np.array([(1.0, 0.0) if "tabela de taxas" in lido else (0.0, 1.0) for lido in lidos])


class ModeloDePequenoCosseno(ModeloPostico):
    """Os trechos saem com cosseno de 1e-9 na cpu e de 2e-9 na placa, qualquer que seja o modelo, para o equipamento aparecer
    no resultado. A meia precisão de 16 bits zera os dois, e a conta cheia não."""

    def encode(self, textos, **opcoes):
        pequeno = 1e-9 if self.device == "cpu" else 2e-9
        vetores = [(1.0, 0.0) if texto.startswith(("query: ", "task: ")) else (pequeno, 1.0) for texto in textos]
        return self.na_precisao(np.array(vetores))


@pytest.fixture
def pacotes(monkeypatch):
    """Põe os pacotes do modelo postiços, com a placa pedida, ou sem nenhuma."""
    def por(placa=None, modelo=ModeloPostico):
        torch = types.ModuleType("torch")
        torch.cuda = types.SimpleNamespace(is_available=lambda: placa is not None, get_device_name=lambda _=0: placa)
        modelos = types.ModuleType("sentence_transformers")
        modelos.SentenceTransformer = modelo
        monkeypatch.setitem(sys.modules, "torch", torch)
        monkeypatch.setitem(sys.modules, "sentence_transformers", modelos)
    # O ambiente pode vir com a rede ligada, e o teste devolve o que havia.
    monkeypatch.setenv("HF_HUB_OFFLINE", "0")
    monkeypatch.setenv("TRANSFORMERS_OFFLINE", "0")
    monkeypatch.setenv("ESTUDO_DADOS", str(MINIMO))
    return por


@pytest.mark.parametrize("configuracao", ["gemma300", "e5_800"])
@pytest.mark.parametrize("placa, equipamento", [("Placa de exemplo", "Placa de exemplo"), (None, "cpu")])
def test_o_comando_grava_o_cache_na_pasta_pedida_e_diz_o_equipamento(
        pacotes, tmp_path, configuracao, placa, equipamento):
    pacotes(placa)

    assert estudo(["vetores", "--configuracao", configuracao, "--condicao", "inteiro", "--saida", str(tmp_path)]) == 0

    assert sorted(arquivo.name for arquivo in tmp_path.iterdir()) == [
        f"denso_{configuracao}_inteiro.csv.gz", f"denso_{configuracao}_inteiro.json"]
    ficha = ler_ficha(tmp_path, configuracao, "inteiro")
    assert ficha["equipamento"] == equipamento and "recorte" not in ficha
    # O ato das taxas só vem na frente se o modelo leu além das três primeiras palavras.
    assert rank_denso(tmp_path, configuracao, "inteiro")[TAXAS][0] == (TAXAS, 1.0)


@pytest.mark.parametrize("configuracao, placa, equipamento, pequeno", [
    ("e5_800", "Placa de exemplo", "Placa de exemplo", 0.0), ("e5_800", None, "cpu", 1e-9),
    ("gemma300", "Placa de exemplo", "Placa de exemplo", 2e-9), ("gemma300", None, "cpu", 1e-9)])
def test_o_modelo_roda_no_equipamento_que_a_ficha_registra(pacotes, tmp_path, configuracao, placa, equipamento, pequeno):
    pacotes(placa, ModeloDePequenoCosseno)

    assert estudo(["vetores", "--configuracao", configuracao, "--condicao", "dispositivo", "--saida", str(tmp_path)]) == 0

    assert ler_ficha(tmp_path, configuracao, "dispositivo")["equipamento"] == equipamento
    pontos = [ponto for _, ponto in rank_denso(tmp_path, configuracao, "dispositivo")[TAXAS]]
    assert pontos == pytest.approx([pequeno] * len(NA_POPULACAO), abs=1e-12)


@pytest.mark.parametrize("configuracao, pequeno", [("e5_800", 0.0), ("gemma300", 2e-9)])
def test_com_placa_a_meia_precisao_so_vale_para_o_modelo_que_a_registra(pacotes, tmp_path, configuracao, pequeno):
    # O e5 pede meia precisão no registro; o gemma não, e roda com a conta cheia na mesma placa.
    pacotes("Placa de exemplo", ModeloDePequenoCosseno)

    assert estudo(["vetores", "--configuracao", configuracao, "--condicao", "dispositivo", "--saida", str(tmp_path)]) == 0

    pontos = [ponto for _, ponto in rank_denso(tmp_path, configuracao, "dispositivo")[TAXAS]]
    assert pontos == pytest.approx([pequeno] * len(NA_POPULACAO), abs=1e-12)


def test_sem_pasta_pedida_o_cache_vai_para_a_das_rodadas(pacotes, monkeypatch, tmp_path):
    pacotes()
    monkeypatch.setenv("GRAPHRAG_DADOS", str(tmp_path))

    assert estudo(["vetores", "--configuracao", "gemma300", "--condicao", "dispositivo", "--recorte", "1"]) == 0

    assert ler_ficha(tmp_path / "estudo" / "rodadas" / "denso")["recorte"] == 1


def test_o_comando_nao_baixa_o_modelo_que_falta_diz_qual_e_e_sai_com_1(pacotes, monkeypatch, tmp_path, capsys):
    pacotes()
    monkeypatch.setattr(ModeloPostico, "baixados", set())
    saida = tmp_path / "saida"

    assert estudo(["vetores", "--configuracao", "e5_800", "--condicao", "inteiro", "--saida", str(saida)]) == 1

    assert "intfloat/multilingual-e5-large" in capsys.readouterr().err
    assert not saida.exists()


def test_sem_o_retrato_o_comando_diz_o_arquivo_que_falta_e_sai_com_1(pacotes, monkeypatch, tmp_path, capsys):
    pacotes()
    monkeypatch.setenv("ESTUDO_DADOS", str(tmp_path))

    assert estudo(["vetores", "--configuracao", "gemma300", "--condicao", "inteiro", "--saida", str(tmp_path)]) == 1

    assert "atos.csv" in capsys.readouterr().err


@pytest.mark.parametrize("argumentos", [
    [], ["--configuracao", "gemma300"], ["--condicao", "inteiro"],
    ["--configuracao", "bert", "--condicao", "inteiro"],
    ["--configuracao", "gemma300", "--condicao", "dispositivo_sem_ementa"]])
def test_comando_sem_a_configuracao_ou_a_condicao_certa_mostra_o_uso_e_sai_com_2(argumentos, capsys):
    with pytest.raises(SystemExit) as fim:
        estudo(["vetores", *argumentos])
    assert fim.value.code == 2 and "python -m estudo vetores" in capsys.readouterr().err


def test_importar_o_modulo_nao_carrega_os_pacotes_do_modelo():
    # Quem só analisa não os tem instalados.
    codigo = "import sys, estudo.denso; print(sorted({'torch', 'sentence_transformers'} & set(sys.modules)))"
    raiz = str(Path(dados.__file__).resolve().parents[1])
    rodada = subprocess.run([sys.executable, "-c", codigo], env=os.environ | {"PYTHONPATH": raiz}, capture_output=True,
                            text=True, timeout=120)
    assert rodada.stdout.strip() == "[]", rodada.stderr
