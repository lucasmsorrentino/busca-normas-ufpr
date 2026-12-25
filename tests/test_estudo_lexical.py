"""Busca por palavras do estudo, pelas funções públicas de `estudo.lexical`.

Os esperados do TF-IDF e da impressão dos trechos foram calculados à mão. Os do BM25 vêm de `avaliacao.texto.BM25` sobre
trechos escritos à mão.
"""

import itertools
import os
import random
import time

import pytest

from avaliacao.texto import BM25
from carga.dividir import dividir
from estudo.lexical import (
    fora_dos_trechos,
    impressao_dos_trechos,
    rank_bm25,
    rank_tfidf,
    trechos_dos_documentos,
)

# Quatro atos. Em quantos cada termo aparece: banana 2, abacaxi 2, laranja 1, melancia 1.
# idf = ln((1 + 4) / (1 + df)) + 1: ln(5/3) + 1 = 1,5108256 com df 2 e ln(5/2) + 1 = 1,9162907 com df 1.
FRUTAS = {
    "a1": "banana banana laranja",
    "a2": "banana abacaxi",
    "a3": "abacaxi",
    "a4": "melancia",
}


def consultas(*ementas: str) -> list[tuple[str, str, str]]:
    """Consultas `c1`, `c2`... com as ementas dadas, no formato da tarefa."""
    return [(f"c{i}", ementa, f"grupo{i}") for i, ementa in enumerate(ementas, start=1)]


def igual(ranking, esperado):
    """O ranking tem os atos do esperado, nesta ordem, com estas pontuações."""
    assert [ato for ato, _ in ranking] == [ato for ato, _ in esperado]
    assert [ponto for _, ponto in ranking] == pytest.approx([ponto for _, ponto in esperado], rel=1e-12)


def pelo_bm25(trechos: dict[str, str], ementa: str) -> dict[str, float]:
    """A pontuação de cada trecho escrito à mão, pelo recuperador do projeto com os parâmetros do estudo."""
    return dict(BM25(trechos, k1=1.2, b=0.75).buscar(ementa, len(trechos)))


# TF-IDF


def test_tfidf_pesa_o_termo_pelo_idf_e_mede_o_cosseno():
    # Consulta: laranja com tf 2 e abacaxi com tf 1, pesos (3,8325815; 1,5108256), norma 4,1196.
    saida = rank_tfidf(FRUTAS, consultas("laranja laranja abacaxi"))

    igual(saida["c1"], [("a1", 0.4982500857262542), ("a3", 0.3667390112974172), ("a2", 0.25932364181405354)])


def test_tfidf_usa_o_analisador_do_projeto_e_ignora_termo_que_nenhum_ato_tem():
    # "Bananas" vira o radical de "banana"; "kiwi" não está em ato nenhum e não entra na norma da consulta.
    saida = rank_tfidf(FRUTAS, consultas("Bananas e kiwi"))

    igual(saida["c1"], [("a1", 0.8444932017012523), ("a2", 0.7071067811865475)])


def test_tfidf_faz_um_vetor_por_ato_inteiro():
    # Dois parágrafos longos, que a divisão separaria. No ato inteiro, os dois termos têm o mesmo peso: cosseno 1/raiz(2).
    ato = " ".join(["banana"] * 60) + ".\n" + " ".join(["laranja"] * 60) + "."

    saida = rank_tfidf({"a1": ato}, consultas("banana"))

    igual(saida["c1"], [("a1", 0.7071067811865475)])


# BM25


def test_bm25_pontua_como_o_recuperador_do_projeto():
    atos = {
        "a1": "banana banana laranja",
        "a2": "banana abacaxi melancia pinheiro violino farol",
        "a3": "violino violino violino",
        "a4": "melancia",
    }
    esperado = pelo_bm25(atos, "banana violino")

    saida = rank_bm25(atos, consultas("banana violino"))

    assert len(esperado) == 3
    igual(saida["c1"], sorted(esperado.items(), key=lambda par: -par[1]))


# Parágrafos que não cabem dois a dois em 300 caracteres: cada um é um trecho.
A_FRACO = "banana " + " ".join(["pinheiro"] * 22) + "."
A_FORTE = " ".join(["banana"] * 28) + "."
B_FORTE = " ".join(["banana"] * 20 + ["farol"] * 10) + "."
B_FRACO = "banana " + " ".join(["violino"] * 26) + "."
DOIS_TRECHOS = {"a1": f"{A_FRACO}\n{A_FORTE}", "a2": f"{B_FORTE}\n{B_FRACO}"}


def test_bm25_da_ao_ato_a_pontuacao_do_melhor_trecho_dele():
    # O melhor é o segundo trecho do a1 e o primeiro do a2.
    trechos = {"a1/0": A_FRACO, "a1/1": A_FORTE, "a2/0": B_FORTE, "a2/1": B_FRACO}
    pontos = pelo_bm25(trechos, "banana")

    saida = rank_bm25(DOIS_TRECHOS, consultas("banana"))

    igual(saida["c1"], [("a1", pontos["a1/1"]), ("a2", pontos["a2/0"])])


def test_bm25_com_o_tamanho_maior_junta_os_paragrafos():
    pontos = pelo_bm25(DOIS_TRECHOS, "banana")

    saida = rank_bm25(DOIS_TRECHOS, consultas("banana"), max_chars=1200)

    igual(saida["c1"], sorted(pontos.items(), key=lambda par: -par[1]))


ABELHA = " ".join(["abelha zumbe alto."] * 8)
CIGARRA = " ".join(["cigarra canta cedo."] * 8)
# Com 60 de sobreposição, o segundo trecho começa pelas três últimas frases do primeiro.
CIGARRA_COM_SOBREPOSICAO = " ".join(["abelha zumbe alto."] * 3) + "\n" + CIGARRA


def test_bm25_sem_tamanho_dito_busca_em_trechos_de_ate_300_caracteres():
    # Parágrafos de 150, 149, 150 e 150 caracteres. Os do a1 cabem num trecho de 300, contada a quebra de linha, e os
    # do a2, que somam 301, ficam em dois.
    abelha = " ".join(["abelha"] * 21) + " mel"
    cigarra = " ".join(["cigarra"] * 18) + " canto"
    farol = " ".join(["farol"] * 25) + "."
    violino = " ".join(["violino"] * 18) + " afinal"
    assert [len(paragrafo) for paragrafo in (abelha, cigarra, farol, violino)] == [150, 149, 150, 150]
    atos = {"a1": f"{abelha}\n{cigarra}", "a2": f"{farol}\n{violino}"}
    ementa = "abelha cigarra farol violino"
    pontos = pelo_bm25({"a1/0": f"{abelha}\n{cigarra}", "a2/0": farol, "a2/1": violino}, ementa)

    saida = rank_bm25(atos, consultas(ementa))

    do_ato = {"a1": pontos["a1/0"], "a2": max(pontos["a2/0"], pontos["a2/1"])}
    igual(saida["c1"], sorted(do_ato.items(), key=lambda par: -par[1]))


def test_bm25_com_sobreposicao_busca_nos_trechos_sobrepostos():
    atos = {"a1": f"{ABELHA}\n{CIGARRA}", "a2": "farol abelha"}
    pontos = pelo_bm25({"a1/0": ABELHA, "a1/1": CIGARRA_COM_SOBREPOSICAO, "a2/0": "farol abelha"}, "abelha cigarra")

    saida = rank_bm25(atos, consultas("abelha cigarra"), sobreposicao=60)

    igual(saida["c1"], [("a1", pontos["a1/1"]), ("a2", pontos["a2/0"])])


# Um parágrafo curto entre dois longos. Caracteres fora os espaços: 257, 11 e 253.
LONGO_1 = " ".join(["pinheiro"] * 32) + "."
CURTO = "cometa raro."
LONGO_2 = " ".join(["violino"] * 36) + "."
COM_CURTO = f"{LONGO_1}\n{CURTO}\n{LONGO_2}"


def test_bm25_acha_o_ato_pela_palavra_do_paragrafo_curto():
    atos = {"a1": COM_CURTO, "a2": "farol violino"}
    pontos = pelo_bm25({"a1/0": f"{LONGO_1}\n{CURTO}", "a1/1": LONGO_2, "a2/0": "farol violino"}, "cometa")

    saida = rank_bm25(atos, consultas("cometa"))

    igual(saida["c1"], [("a1", pontos["a1/0"])])


# O ranking, nas duas buscas

BUSCAS = [rank_tfidf, rank_bm25]


@pytest.mark.parametrize("busca", BUSCAS)
def test_empate_sai_pela_ordem_do_ato(busca):
    atos = {"b2": "banana", "a9": "banana", "a10": "banana"}

    saida = busca(atos, consultas("banana"))

    assert [ato for ato, _ in saida["c1"]] == ["a10", "a9", "b2"]


@pytest.mark.parametrize("busca", BUSCAS)
def test_consulta_sem_termo_que_exista_tem_ranking_vazio(busca):
    saida = busca(FRUTAS, consultas("de a o", "kiwi", "melancia"))

    assert list(saida) == ["c1", "c2", "c3"]
    assert saida["c1"] == []
    assert saida["c2"] == []
    assert [ato for ato, _ in saida["c3"]] == ["a4"]


@pytest.mark.parametrize("busca", BUSCAS)
@pytest.mark.parametrize("atos", [{}, {"a1": ""}, {"a1": "de a o"}])
def test_sem_termo_nos_atos_os_rankings_saem_vazios(busca, atos):
    assert busca(atos, consultas("banana", "laranja")) == {"c1": [], "c2": []}


@pytest.mark.parametrize("busca", BUSCAS)
def test_sem_consulta_nao_ha_ranking(busca):
    assert busca(FRUTAS, []) == {}


@pytest.mark.parametrize("busca", BUSCAS)
def test_guarda_no_maximo_os_100_melhores_ou_o_limite_pedido(busca):
    atos = {f"a{i:03d}": "banana" for i in range(101)}
    atos["z"] = "banana banana banana"

    ranking = busca(atos, consultas("banana"))["c1"]
    dois = busca(atos, consultas("banana"), n=2)["c1"]

    assert len(ranking) == 100
    assert [ato for ato, _ in dois] == [ato for ato, _ in ranking[:2]]


@pytest.mark.parametrize("busca", BUSCAS)
def test_o_limite_fica_com_os_melhores_e_nao_com_os_primeiros_atos(busca):
    atos = {"a1": "banana laranja abacaxi", "a2": "banana"}

    saida = busca(atos, consultas("banana"), n=1)

    assert [ato for ato, _ in saida["c1"]] == ["a2"]


# Os trechos


def test_o_paragrafo_curto_e_colado_e_nada_fica_de_fora():
    documentos = {"a1": COM_CURTO}

    trechos = trechos_dos_documentos(documentos)

    assert trechos == [("a1", 0, f"{LONGO_1}\n{CURTO}"), ("a1", 1, LONGO_2)]
    colados = dividir([{"pagina": 1, "texto": COM_CURTO}], max_chars=300, sobreposicao=0, modo="frases",
                      curtos="colar")
    assert [texto for _, _, texto in trechos] == [t["texto"] for t in colados]
    assert fora_dos_trechos(documentos, trechos) == 0.0


def test_com_o_descarte_o_paragrafo_curto_fica_de_fora_e_e_medido():
    documentos = {"a1": COM_CURTO}

    trechos = trechos_dos_documentos(documentos, curtos="descartar")

    assert trechos == [("a1", 0, LONGO_1), ("a1", 1, LONGO_2)]
    no_ar = dividir([{"pagina": 1, "texto": COM_CURTO}], max_chars=300, sobreposicao=0, modo="frases")
    assert [texto for _, _, texto in trechos] == [t["texto"] for t in no_ar]
    assert fora_dos_trechos(documentos, trechos) == pytest.approx(11 / 521)


@pytest.mark.parametrize("curtos", ["colar", "descartar"])
def test_ato_de_um_trecho_so_fica_inteiro(curtos):
    documentos = {"a1": CURTO}

    trechos = trechos_dos_documentos(documentos, curtos=curtos)

    assert trechos == [("a1", 0, CURTO)]
    assert fora_dos_trechos(documentos, trechos) == 0.0


def test_trechos_saem_na_ordem_do_ato_e_dentro_dele_na_ordem_do_texto():
    documentos = {"b": "voto.", "a": f"{ABELHA}\n{CIGARRA}", "vazio": ""}

    assert trechos_dos_documentos(documentos) == [("a", 0, ABELHA), ("a", 1, CIGARRA), ("b", 0, "voto.")]


@pytest.mark.parametrize(("segundo", "quantos"), [(149, 1), (150, 2)])
def test_o_trecho_padrao_vai_ate_300_caracteres(segundo, quantos):
    documentos = {"a1": "a" * 150 + "\n" + "b" * segundo}

    assert len(trechos_dos_documentos(documentos)) == quantos


def test_tamanho_e_sobreposicao_chegam_a_divisao():
    documentos = {"a1": f"{ABELHA}\n{CIGARRA}"}

    assert trechos_dos_documentos(documentos, max_chars=400) == [("a1", 0, f"{ABELHA}\n{CIGARRA}")]
    assert trechos_dos_documentos(documentos, sobreposicao=60) == [
        ("a1", 0, ABELHA), ("a1", 1, CIGARRA_COM_SOBREPOSICAO)]


def test_a_parcela_de_fora_soma_os_caracteres_de_todos_os_atos():
    documentos = {"a": "ab c\nde", "b": "f g", "c": "hi"}
    trechos = [("a", 0, "ab c"), ("b", 0, "f g")]

    # Fora os espaços, os atos têm 5, 2 e 2 caracteres; faltam "de" e o ato "c" inteiro.
    assert fora_dos_trechos(documentos, trechos) == pytest.approx(4 / 9)


def test_sem_caractere_nos_atos_nada_fica_de_fora():
    assert fora_dos_trechos({"a": " \n "}, []) == 0.0
    assert fora_dos_trechos({}, []) == 0.0


# A impressão

TRECHOS = [("a1", 0, "ação"), ("b2", 1, "voto")]


def test_impressao_e_o_sha256_dos_campos_em_utf8_separados_por_nulo():
    # sha256 dos bytes de "a1\0" "0\0" "ação\0" "b2\0" "1\0" "voto\0", calculado com o sha256sum.
    assert impressao_dos_trechos(TRECHOS) == "487a72ad9bbb1676762694e481f79094248e2aa132b137c484340c42c1d0635c"
    assert impressao_dos_trechos(list(TRECHOS)) == impressao_dos_trechos(TRECHOS)


@pytest.mark.parametrize(
    "outros",
    [
        [("a1", 0, "acão"), ("b2", 1, "voto")],
        [("a1", 0, "ação")],
        [("b2", 1, "voto"), ("a1", 0, "ação")],
        [("a1", 1, "ação"), ("b2", 1, "voto")],
        [("a2", 0, "ação"), ("b2", 1, "voto")],
    ],
    ids=["um caractere", "um trecho a menos", "outra ordem", "outra ordem no ato", "outro ato"],
)
def test_impressao_muda_quando_os_trechos_mudam(outros):
    assert impressao_dos_trechos(outros) != impressao_dos_trechos(TRECHOS)


@pytest.mark.parametrize(
    ("um", "outro"),
    [
        ([("a", 11, "x")], [("a1", 1, "x")]),
        ([("a", 1, "1x")], [("a", 11, "x")]),
        ([("a", 0, "xb"), ("c", 0, "y")], [("a", 0, "x"), ("bc", 0, "y")]),
    ],
)
def test_impressao_nao_confunde_onde_um_campo_acaba_e_o_outro_comeca(um, outro):
    assert impressao_dos_trechos(um) != impressao_dos_trechos(outro)


# Tempo, fora da suíte normal


def texto_gerado(sorteio: random.Random, palavras: list[str], pesos: list[float], caracteres: int) -> str:
    """Parágrafos de frases com palavras sorteadas, até `caracteres`."""
    partes, tamanho = [], 0
    while tamanho < caracteres:
        frase = " ".join(sorteio.choices(palavras, cum_weights=pesos, k=sorteio.randint(5, 25))) + "."
        partes.append(frase + sorteio.choice([" ", " ", "\n"]))
        tamanho += len(partes[-1])
    return "".join(partes)[:caracteres]


@pytest.mark.skipif(not os.environ.get("ESTUDO_MEDIR_TEMPO"), reason="só com ESTUDO_MEDIR_TEMPO=1")
def test_cada_funcao_termina_em_menos_de_5_minutos():
    sorteio = random.Random(2027)
    silabas = [c + v for c in "bcdfglmnprstv" for v in "aeiou"]
    palavras = ["".join(sorteio.choices(silabas, k=sorteio.randint(2, 4))) for _ in range(20_000)]
    # Frequência que cai com a posição, como num texto de verdade: as primeiras estão em quase todo trecho.
    pesos = list(itertools.accumulate(1 / posicao for posicao in range(1, len(palavras) + 1)))
    documentos = {f"a{i:04d}": texto_gerado(sorteio, palavras, pesos, 3000) for i in range(2000)}
    pedidos = consultas(*(" ".join(sorteio.choices(palavras, cum_weights=pesos, k=25)) for _ in range(1000)))
    trechos = trechos_dos_documentos(documentos)

    for nome, rodada in [
        ("rank_tfidf", lambda: rank_tfidf(documentos, pedidos)),
        ("trechos_dos_documentos", lambda: trechos_dos_documentos(documentos)),
        ("impressao_dos_trechos", lambda: impressao_dos_trechos(trechos)),
        ("fora_dos_trechos", lambda: fora_dos_trechos(documentos, trechos)),
        ("rank_bm25", lambda: rank_bm25(documentos, pedidos)),
    ]:
        inicio = time.perf_counter()
        rodada()
        segundos = time.perf_counter() - inicio
        print(f"{nome}: {segundos:.2f} s ({len(documentos)} atos, {len(trechos)} trechos)")
        assert segundos < 300, nome
