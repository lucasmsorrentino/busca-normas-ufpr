"""Fusão dos rankings do estudo, pelas funções públicas de `estudo.fusao`. Esperados escritos e somados à mão."""

from fractions import Fraction

import numpy as np
import pytest
from sklearn.inspection import permutation_importance
from threadpoolctl import threadpool_limits

from estudo.fusao import Tabela, escolher_modelo, rank_fusao, rank_rrf, rotulos, tabela_de_pares
from estudo.metricas import rr_em

# Três consultas: a primeira cita uma norma e um conselho, a segunda só um conselho, a terceira nenhum dos dois.
CONSULTAS = [
    ("c1", "Altera a Resolução nº 37/97-CEPE, que trata de estágio.", "altera a resolucao"),
    ("c2", "Aprova o regimento do setor, ouvido o Coun.", "aprova o regimento"),
    ("c3", "Estabelece o calendário do concurso vestibular.", "estabelece o calendario"),
]

ENTRADAS = {
    "bm25": {
        "c1": [("a1", 9.0), ("a2", 5.0), ("a3", 1.0)],
        "c2": [("a2", 7.0), ("a4", 3.0)],
        "c3": [("a5", 2.0), ("a6", 1.0)],
    },
    "vetor": {
        "c1": [("a3", 0.9), ("a1", 0.8), ("a4", 0.7), ("a6", 0.6)],
        "c2": [("a2", 0.6), ("a3", 0.2)],
        "c3": [("a6", 0.5), ("a1", 0.4)],
    },
}


@pytest.fixture(autouse=True, scope="module")
def um_fio_so():
    """Nas tabelas minúsculas daqui, repartir o treino entre os núcleos custa muito mais que o próprio treino."""
    with threadpool_limits(limits=1):
        yield


def ato(id_: str, conselho: str, ano: int | None) -> dict:
    titulo = f"Resolução do {conselho or 'conselho não dito'}, {ano or 'sem ano'}"
    return {"id": id_, "titulo": titulo, "conselho": conselho, "ano": ano, "ementa": f"Ementa do ato {id_}."}


ATOS = [
    ato("a1", "CEPE", 2010),
    ato("a2", "COUN", 2012),
    ato("a3", "CEPE", 1995),
    ato("a4", "COPLAD", 2020),
    ato("a5", "", None),
    ato("a6", "CONCUR", 1997),
]

DOCUMENTOS = {
    "a1": "Art. 1º Fica alterada a Resolução nº 37/97-CEPE.",
    "a2": "x" * 99,
    "a3": "Art. 1º Revoga a Resolução nº 12/90-CEPE.",
    "a4": "Art. 2º Aplica-se a Res. 37/1997 - CEPE.",
    "a5": "Art. 1º Aprova o calendário.",
    "a6": "Art. 1º Aprova a resolução 37/97 do conselho.",
}

COLUNAS_DOS_RANKINGS = ["pont_bm25", "rpos_bm25", "fora_bm25", "pont_vetor", "rpos_vetor", "fora_vetor"]
COLUNAS_DO_PAR = [
    "palavras_consulta",
    "log_caracteres_dispositivo",
    "consulta_cita_conselho",
    "conselho_bate",
    "consulta_cita_norma",
    "cita_mesma_norma",
    "ano_nao_anterior",
]


def linha(tabela, consulta: str, ato_id: str) -> dict[str, float]:
    """A linha do par, com o nome de cada coluna."""
    return dict(zip(tabela.colunas, tabela.X[tabela.pares.index((consulta, ato_id))].tolist(), strict=True))


def coluna(tabela, nome: str) -> dict[tuple[str, str], float]:
    return dict(zip(tabela.pares, tabela.X[:, tabela.colunas.index(nome)].tolist(), strict=True))


@pytest.fixture
def tabela():
    return tabela_de_pares(CONSULTAS, ENTRADAS, ATOS, DOCUMENTOS)


# -- rrf -----------------------------------------------------------------------------------------------------------
def test_rrf_soma_o_reciproco_de_k_mais_a_posicao_em_cada_ranking():
    fundido = rank_rrf(ENTRADAS)

    assert [ato_id for ato_id, _ in fundido["c1"]] == ["a1", "a3", "a2", "a4", "a6"]
    assert dict(fundido["c1"]) == pytest.approx({
        "a1": float(Fraction(1, 61) + Fraction(1, 62)),
        "a3": float(Fraction(1, 63) + Fraction(1, 61)),
        "a2": float(Fraction(1, 62)),
        "a4": float(Fraction(1, 63)),
        "a6": float(Fraction(1, 64)),
    })
    assert sorted(fundido) == ["c1", "c2", "c3"]


def test_rrf_com_outro_k_e_com_o_corte_de_n():
    fundido = rank_rrf(ENTRADAS, n=2, k=1)

    assert [ato_id for ato_id, _ in fundido["c1"]] == ["a1", "a3"]
    assert [pontuacao for _, pontuacao in fundido["c1"]] == pytest.approx([1 / 2 + 1 / 3, 1 / 4 + 1 / 2])


def test_rrf_guarda_cem_atos_por_consulta():
    entradas = {
        "um": {"c": [(f"u{i:03d}", 1.0 / (i + 1)) for i in range(100)]},
        "outro": {"c": [(f"o{i:03d}", 1.0 / (i + 1)) for i in range(100)]},
    }

    assert len(rank_rrf(entradas)["c"]) == 100


def test_rrf_com_empate_ordena_pelo_id_e_aceita_consulta_que_falta_num_ranking():
    entradas = {"um": {"c": [("b", 1.0)], "so_no_um": [("z", 1.0)]}, "outro": {"c": [("a", 1.0)]}}

    fundido = rank_rrf(entradas)

    assert [ato_id for ato_id, _ in fundido["c"]] == ["a", "b"]
    assert [ato_id for ato_id, _ in fundido["so_no_um"]] == ["z"]


# -- tabela de pares -----------------------------------------------------------------------------------------------
def test_a_tabela_tem_a_uniao_dos_candidatos_de_cada_consulta_e_o_grupo_dela(tabela):
    assert tabela.pares == [
        ("c1", "a1"), ("c1", "a2"), ("c1", "a3"), ("c1", "a4"), ("c1", "a6"),
        ("c2", "a2"), ("c2", "a3"), ("c2", "a4"),
        ("c3", "a1"), ("c3", "a5"), ("c3", "a6"),
    ]
    assert tabela.grupos == ["altera a resolucao"] * 5 + ["aprova o regimento"] * 3 + ["estabelece o calendario"] * 3
    assert tabela.colunas == COLUNAS_DOS_RANKINGS + COLUNAS_DO_PAR
    assert tabela.X.shape == (11, 13)


def test_a_uniao_pega_so_os_primeiros_do_corte_e_a_posicao_vale_no_ranking_inteiro():
    cortada = tabela_de_pares(CONSULTAS[:1], ENTRADAS, ATOS, DOCUMENTOS, corte=1)

    assert cortada.pares == [("c1", "a1"), ("c1", "a3")]
    # a1 é o segundo do vetor, abaixo do corte: entrou pelo bm25 e não está ausente do vetor.
    assert linha(cortada, "c1", "a1")["rpos_vetor"] == 0.5
    assert linha(cortada, "c1", "a1")["fora_vetor"] == 0.0


def test_o_corte_da_uniao_sem_ser_dito_e_de_vinte():
    entradas = {"bm25": {"c1": [(f"b{i:02d}", float(30 - i)) for i in range(30)]}}
    atos = [ato(f"b{i:02d}", "CEPE", 2000) for i in range(30)]
    documentos = {f"b{i:02d}": "Art. 1º Aprova." for i in range(30)}

    cortada = tabela_de_pares(CONSULTAS[:1], entradas, atos, documentos)

    assert [ato_id for _, ato_id in cortada.pares] == [f"b{i:02d}" for i in range(20)]


def test_pontuacao_posicao_e_ausencia_em_cada_ranking(tabela):
    nos_dois = linha(tabela, "c1", "a3")
    assert [nos_dois[c] for c in COLUNAS_DOS_RANKINGS] == pytest.approx([1.0, 1 / 3, 0.0, 0.9, 1.0, 0.0])

    so_no_bm25 = linha(tabela, "c1", "a2")
    assert [so_no_bm25[c] for c in COLUNAS_DOS_RANKINGS] == pytest.approx([5.0, 0.5, 0.0, 0.0, 0.0, 1.0])

    so_no_vetor = linha(tabela, "c1", "a4")
    assert [so_no_vetor[c] for c in COLUNAS_DOS_RANKINGS] == pytest.approx([0.0, 0.0, 1.0, 0.7, 1 / 3, 0.0])


def test_colunas_da_consulta_e_do_texto_do_candidato(tabela):
    par = linha(tabela, "c1", "a2")

    assert par["palavras_consulta"] == 9.0
    # O texto de a2 tem 99 caracteres: o logaritmo natural de 1 + 99.
    assert par["log_caracteres_dispositivo"] == pytest.approx(4.605170185988092)


def test_conselho_citado_na_ementa_e_o_do_candidato(tabela):
    cita = coluna(tabela, "consulta_cita_conselho")
    bate = coluna(tabela, "conselho_bate")

    assert {consulta: valor for (consulta, _), valor in cita.items()} == {"c1": 1.0, "c2": 1.0, "c3": 0.0}
    assert [par for par, valor in bate.items() if valor == 1.0] == [("c1", "a1"), ("c1", "a3"), ("c2", "a2")]


@pytest.mark.parametrize(
    ("ementa", "cita"),
    [
        ("Aprova o convênio com a Funcepe.", 0.0),
        ("Aprova os concursos do setor.", 0.0),
        ("Aprova o parecer do CEPE/UFPR.", 1.0),
    ],
)
def test_a_sigla_do_conselho_so_vale_como_palavra_inteira(ementa, cita):
    tabela = tabela_de_pares([("c1", ementa, "grupo")], ENTRADAS, ATOS, DOCUMENTOS)

    assert linha(tabela, "c1", "a1")["consulta_cita_conselho"] == cita


def conselhos_da_ementa(ementa: str) -> tuple[set[float], list[str]]:
    """Os valores de `consulta_cita_conselho` nos candidatos de `c1`, e os atos em que `conselho_bate` é 1."""
    tabela = tabela_de_pares([("c1", ementa, "grupo")], ENTRADAS, ATOS, DOCUMENTOS)
    cita = set(coluna(tabela, "consulta_cita_conselho").values())
    return cita, [ato_id for (_, ato_id), valor in coluna(tabela, "conselho_bate").items() if valor == 1.0]


def test_a_norma_de_sigla_antiga_conta_como_citacao_do_cepe():
    tabela = tabela_de_pares([("c1", "Altera a Resolução nº 37/97-CEP", "grupo")], ENTRADAS, ATOS, DOCUMENTOS)

    do_cepe, do_coun = linha(tabela, "c1", "a1"), linha(tabela, "c1", "a2")
    assert (do_cepe["consulta_cita_conselho"], do_cepe["conselho_bate"]) == (1.0, 1.0)
    assert (do_coun["consulta_cita_conselho"], do_coun["conselho_bate"]) == (1.0, 0.0)


def test_valem_juntos_o_conselho_dito_pela_sigla_e_o_da_norma_citada():
    # a1 e a3 são do CEPE, pela norma; a2 é do COUN, pela palavra; a4 e a6, de outros conselhos.
    assert conselhos_da_ementa("Altera a Resolução nº 37/97-CEP, ouvido o Coun.") == ({1.0}, ["a1", "a2", "a3"])


@pytest.mark.parametrize(
    "ementa",
    [
        "Altera a Resolução nº 37/97.",
        "Altera a Instrução Normativa nº 01/14-PROGRAD.",
        "Informa o CEP do campus.",
        "Aprova o regulamento do CA do curso.",
    ],
    ids=["norma_sem_orgao", "orgao_que_nao_e_conselho", "cep_solto", "ca_solto"],
)
def test_sem_norma_de_conselho_a_sigla_antiga_nao_cita_conselho(ementa):
    assert conselhos_da_ementa(ementa) == ({0.0}, [])


def test_norma_citada_na_ementa_e_no_texto_do_candidato(tabela):
    cita = coluna(tabela, "consulta_cita_norma")
    mesma = coluna(tabela, "cita_mesma_norma")

    assert {consulta: valor for (consulta, _), valor in cita.items()} == {"c1": 1.0, "c2": 0.0, "c3": 0.0}
    # a3 cita outra norma, e a6 cita o mesmo número sem dizer o conselho.
    assert [par for par, valor in mesma.items() if valor == 1.0] == [("c1", "a1"), ("c1", "a4")]


def test_ano_do_candidato_contra_o_da_norma_citada(tabela):
    ano = coluna(tabela, "ano_nao_anterior")

    # A norma de c1 é de 1997: só a3, de 1995, é anterior, e a6, do mesmo ano, não é.
    assert [par for par, valor in ano.items() if valor == 0.0] == [("c1", "a3")]


def test_com_duas_normas_citadas_vale_a_mais_recente_e_candidato_sem_ano_nao_e_anterior():
    consultas = [("c", "Altera as Resoluções nº 37/97 e 12/15-CEPE.", "altera")]
    entradas = {"bm25": {"c": [("a1", 3.0), ("a4", 2.0), ("a5", 1.0)]}}

    tabela = tabela_de_pares(consultas, entradas, ATOS, DOCUMENTOS)

    assert coluna(tabela, "ano_nao_anterior") == {("c", "a1"): 0.0, ("c", "a4"): 1.0, ("c", "a5"): 1.0}


def test_a_ementa_e_o_resto_do_titulo_do_candidato_nao_entram(tabela):
    trocados = [
        ato_ | {"ementa": "Altera a Resolução nº 37/97-CEPE, do Coun e do Coplad.", "titulo": "Outro título qualquer"}
        for ato_ in ATOS
    ]

    outra = tabela_de_pares(CONSULTAS, ENTRADAS, trocados, DOCUMENTOS)

    np.testing.assert_array_equal(outra.X, tabela.X)


def test_com_um_ranking_de_entrada_so_restam_as_colunas_dele():
    tabela = tabela_de_pares(CONSULTAS, {"bm25": ENTRADAS["bm25"]}, ATOS, DOCUMENTOS)

    assert tabela.colunas == ["pont_bm25", "rpos_bm25", "fora_bm25", *COLUNAS_DO_PAR]
    assert tabela.X.shape == (7, 10)


# -- rótulos -------------------------------------------------------------------------------------------------------
def test_o_rotulo_marca_o_par_cujo_ato_e_relevante_para_a_consulta(tabela):
    relevantes = {"c1": {"a1", "a4"}, "c2": {"a2"}, "c3": {"a5", "a2"}}

    assert list(rotulos(tabela, relevantes)) == [1, 0, 0, 1, 0, 1, 0, 0, 0, 1, 0]


# -- fusão aprendida -----------------------------------------------------------------------------------------------
GRADE = [
    ("regressao_logistica", {"C": 0.1}),
    ("regressao_logistica", {"C": 1}),
    ("regressao_logistica", {"C": 10}),
    ("arvores", {"learning_rate": 0.05, "max_leaf_nodes": 7}),
    ("arvores", {"learning_rate": 0.05, "max_leaf_nodes": 15}),
    ("arvores", {"learning_rate": 0.1, "max_leaf_nodes": 7}),
    ("arvores", {"learning_rate": 0.1, "max_leaf_nodes": 15}),
]


def caso_da_norma(n: int = 10, cita_o_certo: bool = True, escala: float = 1.0):
    """`n` consultas de três candidatos, em que só a citação da norma separa o certo.

    O certo roda pelas três posições dos rankings, e os três textos têm o mesmo tamanho. Com `cita_o_certo` falso, é o
    certo que cita outra norma, e os dois errados citam a da consulta. O id do certo é o último na ordem alfabética.
    """
    consultas, atos, documentos = [], [], {}
    entradas = {"bm25": {}, "vetor": {}}
    relevantes = {}
    for i in range(n):
        consulta = f"q{i:02d}"
        consultas.append((consulta, f"Altera a Resolução nº {10 + i}/10-CEPE.", f"grupo {i}"))
        ids = [f"{consulta}-a", f"{consulta}-b"]
        ids.insert(i % 3, f"{consulta}-z")
        relevantes[consulta] = {f"{consulta}-z"}
        for ato_id in ids:
            atos.append(ato(ato_id, "CEPE", 2015))
            cita = ato_id.endswith("-z") == cita_o_certo
            documentos[ato_id] = f"Ver a Resolução nº {10 + i if cita else 90}/10-CEPE."
        for nome in entradas:
            entradas[nome][consulta] = [(ato_id, escala * (3 - posicao)) for posicao, ato_id in enumerate(ids)]
    tabela = tabela_de_pares(consultas, entradas, atos, documentos)
    return tabela, relevantes, entradas


def caso_do_tamanho(n: int = 30):
    """O certo tem o texto de tamanho médio: nenhuma reta o põe na frente, e a árvore põe."""
    consultas, atos, documentos = [], [], {}
    entradas = {"bm25": {}}
    relevantes = {}
    for i in range(n):
        consulta = f"q{i:02d}"
        consultas.append((consulta, "Dispõe sobre o estágio.", f"grupo {i}"))
        ids = [f"{consulta}-curto", f"{consulta}-longo"]
        ids.insert(i % 3, f"{consulta}-medio")
        relevantes[consulta] = {f"{consulta}-medio"}
        for ato_id in ids:
            atos.append(ato(ato_id, "CEPE", 2015))
            documentos[ato_id] = "x" * {"curto": 10, "medio": 1000, "longo": 100000}[ato_id.split("-")[1]]
        entradas["bm25"][consulta] = [(ato_id, float(3 - posicao)) for posicao, ato_id in enumerate(ids)]
    return tabela_de_pares(consultas, entradas, atos, documentos), relevantes


@pytest.fixture(scope="module")
def norma():
    tabela, relevantes, entradas = caso_da_norma()
    return tabela, relevantes, entradas, escolher_modelo(tabela, rotulos(tabela, relevantes))


@pytest.fixture(scope="module")
def tamanho():
    tabela, relevantes = caso_do_tamanho()
    return tabela, relevantes, escolher_modelo(tabela, rotulos(tabela, relevantes))


def mrr(rankings, relevantes) -> float:
    return sum(rr_em(rankings[consulta], relevantes[consulta], 10) for consulta in rankings) / len(rankings)


def primeiros(rankings) -> list[str]:
    return [rankings[consulta][0][0] for consulta in sorted(rankings)]


def test_o_modelo_aprende_a_citacao_e_o_ato_certo_sobe(norma):
    tabela, relevantes, entradas, escolha = norma

    fundido = rank_fusao(escolha, tabela)

    # No RRF o certo de q02 é o terceiro; no modelo, o primeiro, como o de todas as consultas.
    assert [ato_id for ato_id, _ in rank_rrf(entradas)["q02"]].index("q02-z") == 2
    assert primeiros(fundido) == [f"q{i:02d}-z" for i in range(10)]
    for lista in fundido.values():
        probabilidades = [p for _, p in lista]
        assert probabilidades == sorted(probabilidades, reverse=True)
        assert all(0.0 <= p <= 1.0 for p in probabilidades)


def test_a_grade_e_medida_inteira_na_ordem_e_o_empate_fica_com_o_primeiro(norma):
    escolha = norma[3]

    assert [(c["nome"], c["parametros"]) for c in escolha.notas] == GRADE
    assert [c["nota"] for c in escolha.notas[:3]] == [1.0, 1.0, 1.0]
    assert (escolha.nome, escolha.parametros, escolha.nota) == ("regressao_logistica", {"C": 0.1}, 1.0)


def test_o_modelo_guardado_e_o_escolhido_treinado_na_tabela_inteira(norma):
    tabela, _, _, escolha = norma

    parametros = escolha.modelo.get_params()

    assert parametros["logisticregression__C"] == 0.1
    assert parametros["logisticregression__random_state"] == 2027
    assert escolha.modelo[0].n_samples_seen_ == len(tabela.pares) == 30


def test_a_importancia_da_regressao_e_o_coeficiente_com_sinal(norma):
    tabela, _, _, escolha = norma
    contra, relevantes, _ = caso_da_norma(cita_o_certo=False)

    ao_contrario = escolher_modelo(contra, rotulos(contra, relevantes))

    assert list(escolha.importancia) == tabela.colunas
    assert max(escolha.importancia, key=lambda c: abs(escolha.importancia[c])) == "cita_mesma_norma"
    assert escolha.importancia["cita_mesma_norma"] > 0
    assert ao_contrario.importancia["cita_mesma_norma"] < 0


def test_as_colunas_sao_padronizadas_antes_da_regressao(norma):
    escolha = norma[3]
    tabela, relevantes, _ = caso_da_norma(escala=1000.0)

    ampliada = escolher_modelo(tabela, rotulos(tabela, relevantes))

    assert ampliada.importancia == pytest.approx(escolha.importancia, rel=1e-3, abs=1e-6)


def test_a_nota_e_a_mrr_dos_rankings_de_fora_e_a_consulta_sem_relevante_vale_zero():
    tabela, relevantes, _ = caso_da_norma()
    relevantes["q00"] = {"ato que não é candidato"}

    escolha = escolher_modelo(tabela, rotulos(tabela, relevantes))

    assert sorted(escolha.rankings_de_fora) == [f"q{i:02d}" for i in range(10)]
    assert all(len(lista) == 3 for lista in escolha.rankings_de_fora.values())
    assert escolha.nota == pytest.approx(0.9)
    assert escolha.nota == pytest.approx(mrr(escolha.rankings_de_fora, relevantes))


def test_a_nota_conta_a_posicao_do_certo_e_nao_so_o_primeiro_lugar():
    tabela, relevantes, _ = caso_da_norma()
    # Em q01 o relevante passa a ser um que cita outra norma: ele fica atrás do que cita a mesma.
    relevantes["q01"] = {"q01-a"}

    escolha = escolher_modelo(tabela, rotulos(tabela, relevantes))

    posicao = [ato_id for ato_id, _ in escolha.rankings_de_fora["q01"]].index("q01-a") + 1
    assert posicao > 1
    assert escolha.nota == pytest.approx((9 + 1 / posicao) / 10)


def test_quando_so_a_arvore_separa_ela_ganha_e_o_empate_fica_com_os_menores_parametros(tamanho):
    tabela, relevantes, escolha = tamanho

    assert max(c["nota"] for c in escolha.notas if c["nome"] == "regressao_logistica") < 1.0
    assert [c["nota"] for c in escolha.notas if c["nome"] == "arvores"] == [1.0, 1.0, 1.0, 1.0]
    assert (escolha.nome, escolha.parametros) == ("arvores", {"learning_rate": 0.05, "max_leaf_nodes": 7})
    assert escolha.nota == mrr(escolha.rankings_de_fora, relevantes) == 1.0
    parametros = escolha.modelo.get_params()
    assert (parametros["learning_rate"], parametros["max_leaf_nodes"], parametros["random_state"]) == (0.05, 7, 2027)
    assert primeiros(rank_fusao(escolha, tabela)) == [f"q{i:02d}-medio" for i in range(30)]


def test_a_importancia_da_arvore_e_a_da_permutacao(tamanho):
    tabela, _, escolha = tamanho

    assert list(escolha.importancia) == tabela.colunas
    assert max(escolha.importancia, key=escolha.importancia.get) == "log_caracteres_dispositivo"
    assert escolha.importancia["log_caracteres_dispositivo"] > 0
    # Coluna constante não muda nada quando embaralhada.
    assert escolha.importancia["palavras_consulta"] == 0.0


def test_a_importancia_da_arvore_e_a_da_permutacao_com_a_semente_de_2027(tamanho):
    tabela, relevantes, escolha = tamanho

    a_mao = permutation_importance(
        escolha.modelo, tabela.X, rotulos(tabela, relevantes), scoring="neg_log_loss", random_state=2027
    ).importances_mean

    assert escolha.importancia == pytest.approx(dict(zip(tabela.colunas, a_mao.tolist(), strict=True)))


def test_consultas_de_ementa_igual_nao_se_dividem_entre_treino_e_validacao():
    """Cada um dos cinco grupos tem 30 consultas iguais, com pontuações só dele.

    Quem treina com uma consulta gêmea da que valida decora as pontuações do grupo e acerta todas. Com o grupo inteiro
    de fora, o modelo não viu aquelas pontuações e erra a direção de boa parte delas.
    """
    consultas, atos, relevantes, entradas = [], [], {}, {"bm25": {}}
    for g in range(5):
        for i in range(30):
            consulta = f"g{g}-{i:02d}"
            consultas.append((consulta, "Dispõe sobre o estágio.", f"grupo {g}"))
            alto, baixo = f"{consulta}-alto", f"{consulta}-baixo"
            atos += [ato(alto, "CEPE", 2015), ato(baixo, "CEPE", 2015)]
            entradas["bm25"][consulta] = [(alto, 100.0 * g + 50), (baixo, 100.0 * g)]
            # O lado certo se alterna de um grupo para o outro.
            relevantes[consulta] = {alto if g % 2 == 0 else baixo}
    documentos = {a["id"]: "Art. 1º Aprova." for a in atos}
    tabela = tabela_de_pares(consultas, entradas, atos, documentos)

    escolha = escolher_modelo(tabela, rotulos(tabela, relevantes))

    assert max(c["nota"] for c in escolha.notas) <= 0.8


@pytest.mark.parametrize("grupos", [1, 4])
def test_menos_de_cinco_grupos_de_ementa_e_erro_que_diz_quantos_ha(grupos):
    tabela, relevantes, _ = caso_da_norma()
    poucos = Tabela(tabela.X, tabela.colunas, tabela.pares, [f"g{i % grupos}" for i in range(len(tabela.pares))])

    with pytest.raises(ValueError, match=f"cinco grupos de ementa.*há {grupos}"):
        escolher_modelo(poucos, rotulos(poucos, relevantes))


def test_com_cinco_grupos_de_ementa_ja_ha_validacao():
    tabela, relevantes, _ = caso_da_norma(n=5)

    escolha = escolher_modelo(tabela, rotulos(tabela, relevantes))

    assert len(escolha.rankings_de_fora) == 5


def test_probabilidades_iguais_ordenam_pelo_id_e_n_corta_a_lista(norma):
    tabela, _, _, escolha = norma
    iguais = Tabela(np.repeat(tabela.X[:1], 3, axis=0), tabela.colunas, [("c", "c"), ("c", "a"), ("c", "b")], ["g"] * 3)

    assert [ato_id for ato_id, _ in rank_fusao(escolha, iguais)["c"]] == ["a", "b", "c"]
    assert [ato_id for ato_id, _ in rank_fusao(escolha, iguais, n=2)["c"]] == ["a", "b"]


def test_rank_fusao_guarda_cem_atos_por_consulta(norma):
    tabela, _, _, escolha = norma
    pares = [("c", f"a{i:03d}") for i in range(120)]
    muitos = Tabela(np.repeat(tabela.X[:1], 120, axis=0), tabela.colunas, pares, ["g"] * 120)

    assert len(rank_fusao(escolha, muitos)["c"]) == 100


def test_tabela_com_colunas_em_outra_ordem_e_erro(norma):
    tabela, _, entradas, escolha = norma
    trocada = Tabela(tabela.X, tabela.colunas[::-1], tabela.pares, tabela.grupos)

    with pytest.raises(ValueError, match="colunas"):
        rank_fusao(escolha, trocada)


def test_com_um_ranking_de_entrada_a_menos_o_modelo_usa_as_colunas_que_restam(tamanho):
    # O caso do tamanho só tem o bm25: não há coluna de vetor em lugar nenhum.
    tabela, _, escolha = tamanho

    assert not [c for c in tabela.colunas if c.endswith("_vetor")]
    assert not [c for c in escolha.importancia if c.endswith("_vetor")]
    assert len(rank_fusao(escolha, tabela)) == 30


def test_duas_execucoes_dao_o_mesmo_resultado(tamanho):
    tabela, _, escolha = tamanho
    outra_tabela, relevantes = caso_do_tamanho()

    outra = escolher_modelo(outra_tabela, rotulos(outra_tabela, relevantes))

    assert outra.notas == escolha.notas
    assert outra.rankings_de_fora == escolha.rankings_de_fora
    assert outra.importancia == escolha.importancia
    assert rank_fusao(outra, outra_tabela) == rank_fusao(escolha, tabela)


def test_os_rankings_de_fora_nao_sao_os_do_modelo_final_e_a_nota_corta_em_dez():
    sorteio = np.random.default_rng(1)
    pares = [(f"q{i:02d}", f"a{j:02d}") for i in range(30) for j in range(12)]
    relevantes = {f"q{i:02d}": {f"a{sorteio.integers(12):02d}"} for i in range(30)}
    ruido = Tabela(sorteio.normal(size=(360, 8)), [f"ruido_{i}" for i in range(8)], pares, [q for q, _ in pares])

    escolha = escolher_modelo(ruido, rotulos(ruido, relevantes))

    assert any(rr_em(lista, relevantes[q], 12) and not rr_em(lista, relevantes[q], 10)
               for q, lista in escolha.rankings_de_fora.items())
    assert escolha.nota == pytest.approx(mrr(escolha.rankings_de_fora, relevantes))
    assert mrr(rank_fusao(escolha, ruido), relevantes) > escolha.nota + 0.1
