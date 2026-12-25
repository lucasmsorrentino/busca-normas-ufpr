"""Métricas por documento do estudo, pelas funções públicas de `estudo.metricas`. Esperados calculados à mão."""

from fractions import Fraction
from itertools import combinations

import pytest

from avaliacao.metricas import ic_bootstrap_pareado
from estudo.metricas import acaso, acerto_em, comparar, por_consulta, resumo, rr_em

# Valores todos diferentes e um grupo por consulta: o intervalo muda com a semente e com o número de reamostras.
VARIADOS = [0.91, 0.13, 0.57, 0.04, 0.76, 0.38, 0.69, 0.22, 0.85, 0.47, 0.99, 0.31, 0.62]
OUTROS = [0.12, 0.33, 0.21, 0.48, 0.05, 0.71, 0.14, 0.66, 0.29, 0.53, 0.08, 0.44, 0.19]
GRUPOS = [f"g{i}" for i in range(len(VARIADOS))]


def ranking_com(*posicoes: int, tamanho: int = 12) -> list[tuple[str, float]]:
    """Ranking de `tamanho` atos, com os relevantes `r1`, `r2`... nas `posicoes` pedidas (a partir de 1)."""
    atos = [f"outro{i}" for i in range(1, tamanho + 1)]
    for numero, posicao in enumerate(posicoes, start=1):
        atos[posicao - 1] = f"r{numero}"
    return [(ato, float(tamanho - i)) for i, ato in enumerate(atos)]


@pytest.mark.parametrize(
    ("posicoes", "k", "acerto", "rr"),
    [
        ((1,), 1, 1.0, 1.0),
        ((1,), 10, 1.0, 1.0),
        ((3,), 1, 0.0, 0.0),
        ((3,), 10, 1.0, 1 / 3),
        ((10,), 1, 0.0, 0.0),
        ((10,), 10, 1.0, 0.1),
        ((11,), 1, 0.0, 0.0),
        ((11,), 10, 0.0, 0.0),
        ((), 1, 0.0, 0.0),
        ((), 10, 0.0, 0.0),
    ],
)
def test_acerto_e_reciproco_pela_posicao_do_relevante(posicoes, k, acerto, rr):
    ranking = ranking_com(*posicoes)

    assert acerto_em(ranking, {"r1"}, k) == acerto
    assert rr_em(ranking, {"r1"}, k) == pytest.approx(rr)


def test_com_dois_relevantes_vale_o_primeiro_que_aparece():
    ranking = ranking_com(5, 2)  # r1 na posição 5, r2 na 2

    assert acerto_em(ranking, {"r1", "r2"}, 1) == 0.0
    assert acerto_em(ranking, {"r1", "r2"}, 2) == 1.0
    assert rr_em(ranking, {"r1", "r2"}, 10) == 0.5


def test_vale_a_ordem_da_lista_e_nao_a_pontuacao():
    ranking = [("outro", 0.1), ("certo", 0.9)]

    assert rr_em(ranking, {"certo"}, 10) == 0.5


def test_por_consulta_traz_as_tres_metricas_e_zera_a_consulta_sem_candidato():
    rankings = {
        "primeiro": ranking_com(1),
        "segundo": ranking_com(2),
        "terceiro": ranking_com(3),
        "decimo": ranking_com(10),
        "decimo_primeiro": ranking_com(11),
        "vazio": [],
    }
    relevantes = {
        "primeiro": {"r1"},
        "segundo": {"r1"},
        "terceiro": {"r1"},
        "decimo": {"r1"},
        "decimo_primeiro": {"r1"},
        "vazio": {"r1"},
        "ausente": {"r1"},
    }

    saida = por_consulta(rankings, relevantes)

    zeros = {"recall_1": 0.0, "recall_10": 0.0, "mrr_10": 0.0}
    assert saida == {
        "primeiro": {"recall_1": 1.0, "recall_10": 1.0, "mrr_10": 1.0},
        "segundo": {"recall_1": 0.0, "recall_10": 1.0, "mrr_10": 0.5},
        "terceiro": {"recall_1": 0.0, "recall_10": 1.0, "mrr_10": pytest.approx(1 / 3)},
        "decimo": {"recall_1": 0.0, "recall_10": 1.0, "mrr_10": 0.1},
        "decimo_primeiro": zeros,
        "vazio": zeros,
        "ausente": zeros,
    }
    assert list(saida) == list(relevantes)


@pytest.mark.parametrize(
    ("n_atos", "n_relevantes", "k", "acerto", "rr"),
    [
        (4, 1, 1, 0.25, 0.25),
        (4, 1, 2, 0.5, (1 + 1 / 2) / 4),
        (4, 1, 10, 1.0, (1 + 1 / 2 + 1 / 3 + 1 / 4) / 4),  # 25/48
    ],
)
def test_acaso_com_um_relevante_em_quatro_atos(n_atos, n_relevantes, k, acerto, rr):
    esperado_acerto, esperado_rr = acaso(n_atos, n_relevantes, k)

    assert esperado_acerto == acerto
    assert esperado_rr == pytest.approx(rr)


@pytest.mark.parametrize("k", [1, 3, 9, 10, 25])
def test_acaso_bate_com_a_media_de_todas_as_ordens_de_dez_atos_com_dois_relevantes(k):
    # Para as métricas, uma ordem dos dez atos é o par de posições dos dois relevantes: os 45 pares têm a mesma chance.
    primeiras = [min(par) for par in combinations(range(1, 11), 2)]
    acerto = Fraction(sum(1 for p in primeiras if p <= k), len(primeiras))
    rr = sum(Fraction(1, p) for p in primeiras if p <= k) / len(primeiras)

    assert acaso(10, 2, k) == pytest.approx((float(acerto), float(rr)))


# Com 49 atos e 1 relevante, somar 49 vezes 1/49 em ponto flutuante dá 0,9999999999999999.
@pytest.mark.parametrize(("n_atos", "n_relevantes"), [(10, 3), (49, 1)])
def test_acaso_da_acerto_exatamente_um_quando_k_alcanca_todos_os_atos(n_atos, n_relevantes):
    assert acaso(n_atos, n_relevantes, n_atos)[0] == 1.0


def test_resumo_traz_a_media_e_o_intervalo():
    # Dois grupos: as reamostras dão 0, 0,5 ou 1, com um quarto de chance em cada ponta.
    assert resumo([1.0, 0.0], ["a", "b"]) == {"media": 0.5, "intervalo": (0.0, 1.0)}


def test_resumo_reamostra_grupos_inteiros():
    assert resumo([1.0, 0.0], ["a", "a"]) == {"media": 0.5, "intervalo": (0.5, 0.5)}


def test_consulta_sem_candidato_entra_na_media_como_zero():
    medidas = por_consulta({"achada": ranking_com(1), "vazia": []}, {"achada": {"r1"}, "vazia": {"r1"}})

    valores = [medida["mrr_10"] for medida in medidas.values()]

    assert resumo(valores, list(medidas))["media"] == 0.5


@pytest.mark.parametrize(
    ("escolha", "reamostras", "semente"), [({}, 10000, 2027), ({"reamostras": 300, "semente": 5}, 300, 5)]
)
def test_resumo_usa_o_intervalo_do_projeto(escolha, reamostras, semente):
    zeros = [0.0] * len(VARIADOS)
    media, inferior, superior = ic_bootstrap_pareado(VARIADOS, zeros, GRUPOS, reamostras=reamostras, semente=semente)

    assert resumo(VARIADOS, GRUPOS, **escolha) == {"media": media, "intervalo": (inferior, superior)}


@pytest.mark.parametrize(
    ("escolha", "reamostras", "semente"), [({}, 10000, 2027), ({"reamostras": 300, "semente": 5}, 300, 5)]
)
def test_comparar_usa_o_intervalo_pareado_do_projeto(escolha, reamostras, semente):
    diferenca, inferior, superior = ic_bootstrap_pareado(
        VARIADOS, OUTROS, GRUPOS, reamostras=reamostras, semente=semente
    )

    saida = comparar(VARIADOS, OUTROS, GRUPOS, **escolha)

    assert (saida["diferenca"], saida["intervalo"]) == (diferenca, (inferior, superior))


def test_a_sempre_maior_que_b_e_comprovado():
    saida = comparar([0.9, 0.8, 1.0], [0.1, 0.2, 0.5], ["x", "y", "z"])

    assert saida["diferenca"] == pytest.approx((0.8 + 0.6 + 0.5) / 3)
    assert saida["intervalo"][0] > 0
    assert saida["comprovado"] is True


def test_a_sempre_menor_que_b_tambem_e_comprovado():
    saida = comparar([0.0, 0.0, 0.0], [1.0, 1.0, 1.0], ["x", "y", "z"])

    assert saida == {"diferenca": -1.0, "intervalo": (-1.0, -1.0), "comprovado": True}


@pytest.mark.parametrize(
    ("a", "b", "diferenca", "intervalo"),
    [
        ([1.0, 0.0], [0.0, 1.0], 0.0, (-1.0, 1.0)),  # as diferenças se anulam
        ([1.0, 0.0], [0.0, 0.0], 0.5, (0.0, 1.0)),  # o intervalo encosta em zero por baixo
        ([0.0, 0.0], [1.0, 0.0], -0.5, (-1.0, 0.0)),  # e por cima
        ([1.0, 0.0], [1.0, 0.0], 0.0, (0.0, 0.0)),  # métodos iguais
    ],
)
def test_intervalo_que_contem_o_zero_nao_e_comprovado(a, b, diferenca, intervalo):
    saida = comparar(a, b, ["x", "y"])

    assert saida == {"diferenca": diferenca, "intervalo": intervalo, "comprovado": False}


def test_comparar_reamostra_grupos_inteiros():
    saida = comparar([1.0, 0.0], [0.0, 1.0], ["x", "x"])

    assert saida == {"diferenca": 0.0, "intervalo": (0.0, 0.0), "comprovado": False}
