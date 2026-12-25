"""A tarefa do estudo, pelas funções públicas de `estudo.tarefa`.

O oráculo é a fixture `minimo/`, com os atos que cada teste acrescenta a ela. Os textos, as ementas e os valores
esperados são escritos à mão. Os números de ato citados nas anotações são inventados.
"""

import unicodedata
from pathlib import Path

import pytest

from estudo.dados import ler_atos, ler_textos
from estudo.tarefa import (
    amostra_do_llm,
    anotadas,
    consultas,
    documentos,
    normalizar_ementa,
    particao,
    populacao,
    relevantes,
    separar_anotacao,
)

MINIMO = Path(__file__).resolve().parent / "fixtures" / "estudo" / "minimo"

# Os atos da fixture que entram na população: ficam de fora o individual (coun-21) e o sem texto (concur-2).
NA_POPULACAO = [
    "ato-1019f939ce", "cepe-instrucao_normativa-1-2012", "cepe-resolucao-12-2005", "cepe-resolucao-37-1997",
    "coplad-resolucao-8-2016", "coun-resolucao-5-2020"]
ANOTACAO = "(Alterada pela Resolução nº 99/99-CEPE)"


def atos_da_fixture(*acrescentados: dict) -> list[dict]:
    return ler_atos(MINIMO) + list(acrescentados)


def ato(id_: str, **mudancas) -> dict:
    """Um ato da população, igual em tudo o mais à resolução do regimento da fixture, com as mudanças pedidas."""
    molde = next(a for a in ler_atos(MINIMO) if a["id"] == "coun-resolucao-5-2020")
    return molde | {"id": id_, "ementa": "Aprova o regulamento das salas de estudo."} | mudancas


def ids(atos: list[dict]) -> list[str]:
    return [a["id"] for a in atos]


def fora_com(**contagens: int) -> dict[str, int]:
    """Os excluídos por motivo, com zero nos motivos não citados."""
    zeros = dict.fromkeys(("individual", "sem_ementa", "ementa_curta", "sem_pdf", "ilegivel", "sem_texto"), 0)
    return zeros | contagens


# -- a normalização ------------------------------------------------------------------------------------------------
@pytest.mark.parametrize(
    ("texto", "normalizada"),
    [
        ("Estágio OBRIGATÓRIO, Ciências e Educação", "estagio obrigatorio ciencias e educacao"),
        ("  Fixa   normas.\n\tRevoga; tudo!  ", "fixa normas revoga tudo"),
        ("Resolução nº 37/97-CEPE (pré_requisito)", "resolucao nº 37 97 cepe pre requisito"),
        ("?! ...", ""),
        ("", ""),
    ],
)
def test_normalizar_deixa_so_letras_e_numeros_minusculos_sem_acento_e_com_espacos_unicos(texto, normalizada):
    assert normalizar_ementa(texto) == normalizada


def test_o_acento_como_caractere_a_parte_da_a_mesma_ementa_normalizada():
    decomposta = unicodedata.normalize("NFD", "Extensão Universitária")

    assert normalizar_ementa(decomposta) == "extensao universitaria"


# -- a anotação de situação ----------------------------------------------------------------------------------------
@pytest.mark.parametrize(
    ("ementa", "consulta", "anotacao"),
    [
        pytest.param(
            "Fixa normas para o estágio. (Alterada pela Resolução nº 12/20-CEPE)",
            "Fixa normas para o estágio.", "(Alterada pela Resolução nº 12/20-CEPE)", id="no fim"),
        pytest.param(
            "Fixa normas para o estágio (Alterada pela Resolução nº 12/20-CEPE).",
            "Fixa normas para o estágio", "(Alterada pela Resolução nº 12/20-CEPE).", id="com ponto depois"),
        pytest.param(
            "Fixa normas para o estágio (Alterada pela Resolução nº 12/20-CEPE) ; ",
            "Fixa normas para o estágio", "(Alterada pela Resolução nº 12/20-CEPE) ; ", id="ponto e vírgula depois"),
        pytest.param(
            "Cria o curso de Design (alteradas pelas Resoluções nº 1/10 e 2/11-COUN)",
            "Cria o curso de Design", "(alteradas pelas Resoluções nº 1/10 e 2/11-COUN)", id="minúsculas e plural"),
        pytest.param(
            "CRIA O CURSO DE DESIGN (HOMOLOGADOS PELOS PARECERES 3 E 4)",
            "CRIA O CURSO DE DESIGN", "(HOMOLOGADOS PELOS PARECERES 3 E 4)", id="maiúsculas"),
        pytest.param(
            "Cria o curso de Design (revogada parcialmente pela Resolução nº 3/19-CEPE)",
            "Cria o curso de Design", "(revogada parcialmente pela Resolução nº 3/19-CEPE)", id="com advérbio"),
        pytest.param(
            "Cria o núcleo de pesquisa (extinta pela Resolução nº 4/19-CEPE)",
            "Cria o núcleo de pesquisa", "(extinta pela Resolução nº 4/19-CEPE)", id="extinta"),
        pytest.param(
            "Cria o núcleo de pesquisa (suspenso pelo Parecer nº 5/19)",
            "Cria o núcleo de pesquisa", "(suspenso pelo Parecer nº 5/19)", id="suspenso"),
        pytest.param(
            "Cria o núcleo de pesquisa (expressa pela Portaria nº 6/19)",
            "Cria o núcleo de pesquisa", "(expressa pela Portaria nº 6/19)", id="terminada em sa"),
        pytest.param(
            "Cria o núcleo de pesquisa (incluído pela Portaria nº 6/19)",
            "Cria o núcleo de pesquisa", "(incluído pela Portaria nº 6/19)", id="particípio com acento"),
        pytest.param(
            "Cria o núcleo de pesquisa (re-ratificada pela Portaria nº 6/19)",
            "Cria o núcleo de pesquisa", "(re-ratificada pela Portaria nº 6/19)", id="particípio com hífen"),
        pytest.param(
            "Cria o núcleo de pesquisa ( alterada pela Portaria nº 6/19)",
            "Cria o núcleo de pesquisa", "( alterada pela Portaria nº 6/19)", id="espaço depois de abrir"),
        pytest.param(
            "Cria o curso (alterada pela Resolução nº 1/01) (revogada pela Resolução nº 2/02).",
            "Cria o curso", "(alterada pela Resolução nº 1/01) (revogada pela Resolução nº 2/02).",
            id="duas seguidas"),
        pytest.param(
            "Cria o curso (alterada pela Resolução nº 1/01); (revogada pela Resolução nº 2/02)",
            "Cria o curso", "(alterada pela Resolução nº 1/01); (revogada pela Resolução nº 2/02)",
            id="duas separadas por ponto e vírgula"),
        pytest.param("(Revogada pela Resolução nº 9/09)", "", "(Revogada pela Resolução nº 9/09)", id="só a anotação"),
    ],
)
def test_a_anotacao_de_situacao_sai_do_fim_da_ementa(ementa, consulta, anotacao):
    assert separar_anotacao(ementa) == (consulta, anotacao)


@pytest.mark.parametrize(
    "ementa",
    [
        pytest.param("Fixa o currículo (cursos de graduação)", id="parêntese de conteúdo"),
        pytest.param("Dispõe sobre o estágio (revoga a Resolução nº 5/18-CEPE).", id="verbo, e não particípio"),
        pytest.param("Fixa o horário (responsável pela área)", id="não é particípio"),
        pytest.param("Fixa o horário (pela Resolução nº 1/01)", id="sem particípio"),
        pytest.param("Fixa o horário (alterada também pela Resolução nº 1/01)", id="advérbio sem mente"),
        pytest.param("Fixa o horário (criado pelotão de apoio)", id="palavra que só começa por pelo"),
        pytest.param(
            "Altera a norma (alterada pela Resolução nº 2/02) e dá outras providências.", id="no meio da ementa"),
        pytest.param("Cria o curso (alterada pela Resolução nº 1/01 (anexo))", id="parêntese dentro"),
        pytest.param("Cria o curso (alterada pela Resolução nº 1/01): anexo", id="texto depois"),
        pytest.param("Cria o curso (alterada pela Resolução nº 1/01),", id="vírgula depois"),
        pytest.param("  Fixa normas para o estágio.  ", id="sem parêntese"),
        pytest.param("", id="vazia"),
    ],
)
def test_ementa_sem_anotacao_volta_igual(ementa):
    assert separar_anotacao(ementa) == (ementa, "")


# -- a população ---------------------------------------------------------------------------------------------------
def test_a_populacao_da_fixture_e_de_atos_ok_gerais_com_ementa_de_cinco_palavras_ou_mais():
    dentro, fora = populacao(atos_da_fixture())

    assert ids(dentro) == NA_POPULACAO
    assert fora == fora_com(individual=1, sem_texto=1)


@pytest.mark.parametrize(
    ("mudancas", "motivo"),
    [
        pytest.param({"efeito": "individual", "ementa": ""}, "individual", id="individual"),
        pytest.param({"ementa": ""}, "sem_ementa", id="sem ementa"),
        pytest.param({"ementa": "   "}, "sem_ementa", id="ementa só de espaços"),
        pytest.param({"ementa": ANOTACAO}, "sem_ementa", id="ementa só com a anotação"),
        pytest.param({"ementa": "Cria o curso noturno."}, "ementa_curta", id="quatro palavras"),
        pytest.param({"ementa": f"Cria o curso noturno. {ANOTACAO}"}, "ementa_curta",
                     id="quatro palavras e uma anotação"),
        pytest.param({"situacao": "sem_pdf"}, "sem_pdf", id="sem PDF"),
        pytest.param({"situacao": "ilegivel"}, "ilegivel", id="ilegível"),
        pytest.param({"situacao": "sem_texto"}, "sem_texto", id="sem texto"),
        # Ato que cabe em dois motivos é contado só no primeiro.
        pytest.param({"efeito": "individual", "ementa": "", "situacao": "sem_pdf"}, "individual",
                     id="individual antes de sem PDF"),
        pytest.param({"ementa": "", "situacao": "sem_texto"}, "sem_ementa", id="sem ementa antes de sem texto"),
        pytest.param({"ementa": "Cria o curso noturno.", "situacao": "sem_pdf"}, "ementa_curta",
                     id="ementa curta antes de sem PDF"),
    ],
)
def test_cada_ato_excluido_e_contado_no_primeiro_motivo_que_se_aplica(mudancas, motivo):
    dentro, fora = populacao([ato("coun-resolucao-1-2021", **mudancas)])

    assert dentro == []
    assert fora == fora_com(**{motivo: 1})


def test_ementa_de_cinco_palavras_entra_na_populacao():
    dentro, fora = populacao([ato("coun-resolucao-1-2021", ementa=f"Cria o curso noturno novo. {ANOTACAO}")])

    assert ids(dentro) == ["coun-resolucao-1-2021"]
    assert fora == fora_com()


def test_anotadas_conta_so_os_atos_da_populacao_que_perderam_anotacao():
    atos = atos_da_fixture(
        ato("coun-resolucao-1-2021", ementa=f"Aprova o regulamento das salas de estudo. {ANOTACAO}"),
        ato("coun-resolucao-2-2021", ementa=f"Aprova o regulamento das salas de aula {ANOTACAO} {ANOTACAO}."),
        ato("coun-resolucao-3-2021", ementa=f"Cria o curso noturno. {ANOTACAO}"),
        ato("coun-resolucao-4-2021", ementa=f"Aprova o regulamento das salas de reunião. {ANOTACAO}",
            situacao="sem_pdf"))

    assert anotadas(atos) == 2


def test_sem_anotacao_nenhuma_o_numero_de_anotadas_e_zero():
    assert anotadas(atos_da_fixture()) == 0


# -- os relevantes -------------------------------------------------------------------------------------------------
def test_atos_de_ementa_igual_a_menos_de_acento_e_caixa_sao_relevantes_um_do_outro():
    estagio = {"cepe-resolucao-12-2005", "cepe-resolucao-37-1997"}

    assert relevantes(atos_da_fixture()) == {
        "ato-1019f939ce": {"ato-1019f939ce"},
        "cepe-instrucao_normativa-1-2012": {"cepe-instrucao_normativa-1-2012"},
        "cepe-resolucao-12-2005": estagio,
        "cepe-resolucao-37-1997": estagio,
        "coplad-resolucao-8-2016": {"coplad-resolucao-8-2016"},
        "coun-resolucao-5-2020": {"coun-resolucao-5-2020"},
    }


def test_ato_fora_da_populacao_nao_e_consulta_nem_relevante():
    achados = relevantes(atos_da_fixture(
        ato("coun-resolucao-1-2021", ementa="Aprova o regimento interno do sistema de bibliotecas da universidade.",
            situacao="sem_pdf")))

    assert "coun-resolucao-1-2021" not in achados
    assert achados["coun-resolucao-5-2020"] == {"coun-resolucao-5-2020"}


def test_a_anotacao_nao_separa_dois_atos_de_mesma_ementa():
    par = [
        ato("coun-resolucao-1-2021", ementa="Aprova o regulamento das salas de estudo."),
        ato("coun-resolucao-2-2021", ementa=f"Aprova o regulamento das salas de estudo {ANOTACAO}."),
    ]
    os_dois = {"coun-resolucao-1-2021", "coun-resolucao-2-2021"}

    assert relevantes(par) == {"coun-resolucao-1-2021": os_dois, "coun-resolucao-2-2021": os_dois}


# -- a partição ----------------------------------------------------------------------------------------------------
# Cada valor é o começo do `sha256` da ementa normalizada, em UTF-8, escrita ao lado: par é `dev`, ímpar é `teste`.
@pytest.mark.parametrize(
    ("consulta", "parte"),
    [
        # b83d7a74: «manifesta apoio a ampliacao do acervo das bibliotecas setoriais»
        ("Manifesta apoio à ampliação do acervo das bibliotecas setoriais.", "dev"),
        # dc316d4f: «fixa normas para o estagio obrigatorio nos cursos de graduacao»
        ("Fixa normas para o estágio obrigatório nos cursos de graduação.", "teste"),
        ("FIXA NORMAS PARA O ESTAGIO OBRIGATORIO NOS CURSOS DE GRADUACAO.", "teste"),
        # 9fa10566: «aprova a tabela de taxas dos servicos prestados pelas bibliotecas»
        ("Aprova a tabela de taxas dos serviços prestados pelas bibliotecas.", "dev"),
        # 66a93e5f: «altera a resolucao nº 37 97 cepe», com o «º» em dois bytes
        ("Altera a Resolução nº 37/97-CEPE.", "teste"),
    ],
)
def test_a_metade_da_consulta_vem_do_sha256_da_ementa_normalizada(consulta, parte):
    assert particao(consulta) == parte


# -- as consultas --------------------------------------------------------------------------------------------------
def test_as_consultas_de_cada_metade_saem_na_ordem_do_id_com_o_texto_e_o_grupo():
    atos = atos_da_fixture()[::-1]  # a ordem de entrada não manda

    assert consultas(atos, "dev") == [
        ("ato-1019f939ce", "Manifesta apoio à ampliação do acervo das bibliotecas setoriais.",
         "manifesta apoio a ampliacao do acervo das bibliotecas setoriais"),
        ("cepe-instrucao_normativa-1-2012",
         "Orienta o registro das atividades formativas complementares nos cursos de graduação.",
         "orienta o registro das atividades formativas complementares nos cursos de graduacao"),
        ("coplad-resolucao-8-2016", "Aprova a tabela de taxas dos serviços prestados pelas bibliotecas.",
         "aprova a tabela de taxas dos servicos prestados pelas bibliotecas"),
    ]
    assert consultas(atos, "teste") == [
        ("cepe-resolucao-12-2005", "FIXA NORMAS PARA O ESTAGIO OBRIGATORIO NOS CURSOS DE GRADUACAO.",
         "fixa normas para o estagio obrigatorio nos cursos de graduacao"),
        ("cepe-resolucao-37-1997", "Fixa normas para o estágio obrigatório nos cursos de graduação.",
         "fixa normas para o estagio obrigatorio nos cursos de graduacao"),
        ("coun-resolucao-5-2020", "Aprova o regimento interno do sistema de bibliotecas da universidade.",
         "aprova o regimento interno do sistema de bibliotecas da universidade"),
    ]


@pytest.mark.parametrize(
    "anotacao",
    [
        # 887b0ef9: a ementa com esta anotação é ímpar, como a consulta (dc316d4f).
        pytest.param(ANOTACAO, id="a anotação não muda a paridade da ementa"),
        # f38831ac: a ementa com esta anotação é par e, sozinha, cairia em dev. A consulta, sem ela, segue em dc316d4f.
        pytest.param("(Alterada pela Resolução nº 90/99-CEPE)", id="a anotação muda a paridade da ementa"),
    ],
)
def test_a_consulta_sai_sem_a_anotacao_e_cai_na_metade_do_ato_sem_ela(anotacao):
    par = [
        ato("coun-resolucao-1-2021", ementa="Fixa normas para o estágio obrigatório nos cursos de graduação."),
        ato("coun-resolucao-2-2021", ementa=f"Fixa normas para o estágio obrigatório nos cursos de graduação. {anotacao}"),
    ]
    consulta = "Fixa normas para o estágio obrigatório nos cursos de graduação."
    grupo = "fixa normas para o estagio obrigatorio nos cursos de graduacao"

    assert consultas(par, "teste") == [
        ("coun-resolucao-1-2021", consulta, grupo), ("coun-resolucao-2-2021", consulta, grupo)]
    assert consultas(par, "dev") == []


@pytest.mark.parametrize("parte", ["treino", "Dev", "teste ", ""])
def test_metade_desconhecida_e_erro_que_diz_quais_valem(parte):
    with pytest.raises(ValueError) as erro:
        consultas(atos_da_fixture(), parte)

    mensagem = str(erro.value)
    assert repr(parte) in mensagem
    assert "'dev'" in mensagem.replace(repr(parte), "")
    assert "'teste'" in mensagem.replace(repr(parte), "")


def test_metade_desconhecida_e_erro_mesmo_sem_ato_nenhum():
    with pytest.raises(ValueError, match="treino"):
        consultas([], "treino")


# -- a amostra do LLM ----------------------------------------------------------------------------------------------
QUATROCENTAS = [(f"ato-{i:03}", f"consulta {i}", f"grupo {i}") for i in range(400)]


def test_a_amostra_tem_300_consultas_sem_repeticao_na_ordem_do_sorteio():
    amostra = amostra_do_llm(QUATROCENTAS)

    assert len(amostra) == 300
    assert len(set(amostra)) == 300
    assert set(amostra) <= set(QUATROCENTAS)
    assert amostra != sorted(amostra)


def test_a_mesma_semente_da_a_mesma_amostra_e_a_semente_padrao_e_2027():
    assert amostra_do_llm(QUATROCENTAS) == amostra_do_llm(QUATROCENTAS, semente=2027)
    assert amostra_do_llm(QUATROCENTAS, n=30, semente=7) == amostra_do_llm(QUATROCENTAS, n=30, semente=7)
    assert amostra_do_llm(QUATROCENTAS, n=30, semente=7) != amostra_do_llm(QUATROCENTAS, n=30)


def test_a_amostra_do_piloto_tem_o_tamanho_pedido():
    assert len(set(amostra_do_llm(QUATROCENTAS, n=30))) == 30


@pytest.mark.parametrize("quantas", [0, 1, 20])
def test_com_menos_consultas_que_o_pedido_a_amostra_traz_todas(quantas):
    poucas = QUATROCENTAS[:quantas]

    assert sorted(amostra_do_llm(poucas)) == poucas


# -- os documentos -------------------------------------------------------------------------------------------------
# A resolução do regimento, com o cabeçalho, a marca de «RESOLVE» e a ementa copiada no começo do dispositivo.
REGIMENTO = "coun-resolucao-5-2020"
CABECALHO = (
    "UNIVERSIDADE FEDERAL DO PARANÁ\nRESOLUÇÃO Nº 05/20-COUN\n"
    "O CONSELHO UNIVERSITÁRIO, no uso de suas atribuições,\nRESOLVE:\n")
COPIA = "Aprova o regimento interno do sistema de bibliotecas da universidade."
ARTIGOS = (
    "\nArt. 1º O sistema de bibliotecas reúne a biblioteca central e as bibliotecas setoriais."
    "\nArt. 2º O empréstimo de livros é aberto a estudantes, professores e técnicos.")


@pytest.mark.parametrize(
    ("condicao", "documento"),
    [
        ("inteiro", CABECALHO + COPIA + ARTIGOS),
        ("dispositivo", COPIA + ARTIGOS),
        ("dispositivo_sem_ementa", ARTIGOS),
    ],
)
def test_cada_condicao_da_o_seu_pedaco_do_texto(condicao, documento):
    assert documentos(atos_da_fixture(), ler_textos(MINIMO), condicao)[REGIMENTO] == documento


@pytest.mark.parametrize("condicao", ["inteiro", "dispositivo", "dispositivo_sem_ementa"])
def test_os_documentos_sao_os_de_toda_a_populacao_das_duas_metades(condicao):
    curta = ato("coun-resolucao-1-2021", ementa="Cria o curso noturno.")
    textos = ler_textos(MINIMO) | {curta["id"]: "Cria o curso noturno."}

    assert sorted(documentos(atos_da_fixture(curta), textos, condicao)) == NA_POPULACAO


def test_a_copia_da_ementa_sai_do_dispositivo_mesmo_quando_a_ementa_tem_anotacao():
    anotada = [
        a | {"ementa": f"{COPIA} {ANOTACAO}"} if a["id"] == REGIMENTO else a for a in atos_da_fixture()]

    assert documentos(anotada, ler_textos(MINIMO), "dispositivo_sem_ementa")[REGIMENTO] == ARTIGOS


def test_a_copia_sai_inteira_do_texto_com_acento_como_caractere_a_parte():
    cafe = ato("coun-resolucao-1-2021", ementa="Institui o dia do café", inicio_dispositivo=0)
    texto = unicodedata.normalize("NFD", "Institui o dia do café\nArt. 1º Fica instituído.")

    assert documentos([cafe], {cafe["id"]: texto}, "dispositivo_sem_ementa") == {
        cafe["id"]: "\nArt. 1º Fica instituído."}


def test_condicao_desconhecida_e_erro():
    with pytest.raises(ValueError, match="ementa_fora"):
        documentos(atos_da_fixture(), ler_textos(MINIMO), "ementa_fora")
