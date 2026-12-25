"""Testes do começo do dispositivo, do efeito da ementa e da ementa tirada do texto, pelas três funções
públicas de `estudo.dispositivo`.

O valor esperado vem de textos curtos escritos à mão: cada posição é contada no próprio texto do teste. Os
nomes de pessoa são inventados.
"""

import ast
import inspect
import sys
import unicodedata

import pytest

from estudo import dispositivo
from estudo.dispositivo import efeito_da_ementa, inicio_do_dispositivo, sem_a_ementa

EMENTA = "Aprova o calendário letivo de 2027."
DISPOSITIVO = "Art. 1º Fica aprovado o calendário letivo de 2027."

# Os tratamentos que a regra do efeito conhece, na ordem em que ela os lista: o singular e o plural.
TRATAMENTOS = [
    "Prof.", "Profa.", "Prof.ª", "Professor", "Professora", "Servidor", "Servidora", "Aluno", "Aluna",
    "Discente", "Docente", "Conselheiro", "Conselheira", "Senhor", "Senhora",
    "Dr.", "Dra.", "Dr.ª", "Sr.", "Sra.", "Sr.ª",
    "Professores", "Professoras", "Servidores", "Servidoras", "Alunos", "Alunas", "Discentes", "Docentes",
    "Conselheiros", "Conselheiras", "Senhores", "Senhoras",
    "Profs.", "Profas.", "Drs.", "Dras.", "Srs.", "Sras.",
]
# Nomes de pessoa inventados, um por tratamento.
NOMES_DE_DUAS_PALAVRAS = [
    "Joaquim Prado", "Alice Moura", "Celina Barbosa", "Lívia Campo", "Davi Serrano", "Nair Queiroz",
    "Tomás Ribeiro Lopes", "Heitor Sales", "Iara Menezes", "Caio Fontes", "Rosa Camargo", "Otávio Luz",
    "Elisa Brandão", "Renato Vidal", "Clara Antunes",
    "Bruno Tavares", "Marta Farias", "Paula Seixas", "Leandro Barros", "Sônia Peixoto", "Vera Lacerda",
    "Mauro Teles", "Dalva Nogueira", "Plínio Arantes", "Zélia Couto", "Ramiro Paz", "Olga Ferraz",
    "Sérgio Lins", "Irene Valadares", "Vasco Amaral", "Judite Rangel", "Nuno Bastos", "Lúcia Pimentel",
    "Amauri Rocha", "Tereza Guedes", "Fausto Meireles", "Glória Sampaio", "Décio Furtado", "Norma Leal",
]
NOMES_DE_UMA_PALAVRA = [
    "Anselmo", "Aurora", "Benícia", "Beatriz", "Célio", "Doralice", "Elias", "Fátima", "Gustavo", "Helena",
    "Ivo", "Juvenal", "Kátia", "Lineu", "Mirtes",
    "Jandira", "Lauro", "Noêmia", "Marlene", "Nestor", "Olívia",
    "Osvaldo", "Palmira", "Quirino", "Rute", "Silas", "Telma", "Ulisses", "Valéria",
    "Wilson", "Ximena", "Yolanda", "Zacarias",
    "Adélia", "Belmiro", "Cida", "Dirceu", "Eunice", "Firmino",
]


@pytest.mark.parametrize(
    ("linha", "posicao"),
    [
        pytest.param("RESOLVE", 8, id="resolve"),
        pytest.param("RESOLVEM", 9, id="resolvem"),
        pytest.param("RESOLVE:", 9, id="resolve com dois-pontos"),
        pytest.param("   RESOLVE", 11, id="espaços antes"),
        pytest.param("RESOLVE   ", 11, id="espaços depois"),
        pytest.param("resolve", 8, id="minúsculas"),
        pytest.param("Resolve", 8, id="só a inicial maiúscula"),
        pytest.param("RESÓLVE", 8, id="com acento"),
        pytest.param("resolvem", 9, id="resolvem em minúsculas"),
        pytest.param("resolve:", 9, id="minúsculas com dois-pontos"),
        pytest.param("   resolve   ", 14, id="minúsculas com espaços nas pontas"),
        pytest.param("Resolvem:", 10, id="resolvem com dois-pontos"),
        pytest.param("resolve :", 10, id="espaço antes dos dois-pontos"),
        pytest.param("  Resolvem :  ", 15, id="resolvem com espaços em volta de tudo"),
    ],
)
def test_linha_de_resolve_abre_o_dispositivo_na_linha_seguinte(linha, posicao):
    texto = f"{linha}\n{DISPOSITIVO}"
    assert inicio_do_dispositivo(texto) == (posicao, "resolve")


def test_o_dispositivo_comeca_depois_da_linha_de_resolve_no_meio_do_texto():
    texto = (
        "RESOLUÇÃO Nº 37/1997-CEPE\n"
        "\n"
        f"{EMENTA}\n"
        "\n"
        "RESOLVE:\n"
        f"{DISPOSITIVO}\n"
    )
    posicao, corte = inicio_do_dispositivo(texto)
    assert (posicao, corte) == (73, "resolve")
    assert texto[posicao:] == f"{DISPOSITIVO}\n"


@pytest.mark.parametrize(
    "forma",
    [
        pytest.param("Art. 1º", id="ordinal"),
        pytest.param("Art. 1o", id="letra o no lugar do ordinal"),
        pytest.param("Art. 1.º", id="ponto antes do ordinal"),
        pytest.param("Artigo 1º", id="artigo por extenso"),
        pytest.param("Art. 1°", id="sinal de grau"),
        pytest.param("Art 1º", id="sem ponto"),
        pytest.param("Art. 1 º", id="espaço antes do ordinal"),
    ],
)
def test_sem_linha_de_resolve_o_artigo_1_abre_o_dispositivo(forma):
    texto = f"{EMENTA}\n{forma} Fica aprovado o calendário letivo de 2027.\n"
    assert inicio_do_dispositivo(texto) == (36, "artigo")


def test_artigo_1_com_recuo_da_a_posicao_do_comeco_da_linha():
    texto = f"{EMENTA}\n    Art. 1º Fica aprovado o calendário letivo de 2027.\n"
    assert inicio_do_dispositivo(texto) == (36, "artigo")


def test_resolve_no_meio_de_uma_frase_nao_abre_o_dispositivo():
    texto = "O conselho resolve aprovar o calendário letivo de 2027.\n" f"{DISPOSITIVO}\n"
    assert inicio_do_dispositivo(texto) == (56, "artigo")


@pytest.mark.parametrize(
    "texto",
    [
        pytest.param(
            "resolve aprovar o calendário letivo de 2027.\nParágrafo único. Nada muda.\n",
            id="linha em minúsculas com mais palavras que resolve",
        ),
        pytest.param("O Conselho Resolve os casos omissos.\n", id="inicial maiúscula no meio da frase"),
        pytest.param("O pleno resolve: nada muda.\n", id="minúsculas com dois-pontos no meio da frase"),
        pytest.param("O CONSELHO RESOLVEU APROVAR O PEDIDO.\n", id="resolveu em maiúsculas"),
        pytest.param("O PLENO, RESOLVENDO O CASO, DELIBERA.\n", id="resolvendo em maiúsculas"),
        pytest.param("CABE AO CONSELHO RESOLVER OS CASOS OMISSOS.\n", id="resolver em maiúsculas"),
        pytest.param("NÓS RESOLVEMOS O CASO.\n", id="resolvemos em maiúsculas"),
        pytest.param("O PLENO IRRESOLVE A QUESTÃO.\n", id="letra colada antes"),
        pytest.param("CABE AO CONSELHO R E S O L V E R OS CASOS OMISSOS.\n", id="resolver espaçado"),
        pytest.param("O CONSELHO R E S O L V E U APROVAR O PEDIDO.\n", id="resolveu espaçado"),
        pytest.param("O PLENO, R E S O L V E N D O O CASO, DELIBERA.\n", id="resolvendo espaçado"),
        pytest.param(f"{EMENTA}\nArt. 1 Fica aprovado o calendário letivo de 2027.\n", id="artigo 1 sem ordinal"),
        pytest.param(f"{EMENTA}\nArt. 1. Fica aprovado o calendário letivo de 2027.\n", id="artigo 1 só com ponto"),
        pytest.param(
            "O conselho delibera sobre o pedido.\nRESOLVENDO\nParágrafo único. Nada muda.\n",
            id="resolvendo",
        ),
        pytest.param(f"{EMENTA}\nArt. 10 Fica aprovado o calendário letivo de 2027.\n", id="artigo 10"),
        pytest.param(f"{EMENTA} Art. 1º Fica aprovado o calendário letivo de 2027.\n", id="artigo 1 fora do começo"),
    ],
)
def test_o_que_parece_mas_nao_e_marca_nao_abre_o_dispositivo(texto):
    assert inicio_do_dispositivo(texto) == (0, "nenhum")


def test_artigo_1_em_minusculas_de_uma_frase_que_quebrou_nao_abre_o_dispositivo():
    texto = (
        "Altera a Resolução nº 37/1997-CEPE, no seu\n"
        "art. 1º, para adequar o calendário.\n"
        "Art. 1º O art. 1º da Resolução nº 37/1997-CEPE passa a vigorar assim:\n"
    )
    assert inicio_do_dispositivo(texto) == (79, "artigo")


def test_com_as_duas_marcas_vale_a_linha_de_resolve():
    texto = f"Art. 1º Fica citado.\nRESOLVE\n{DISPOSITIVO}"
    assert inicio_do_dispositivo(texto) == (29, "resolve")


def test_com_duas_linhas_de_resolve_vale_a_primeira():
    texto = "RESOLVE\nArt. 1º Fica aprovado o calendário.\nRESOLVE\nArt. 2º Fica revogada a norma anterior."
    assert inicio_do_dispositivo(texto) == (8, "resolve")


@pytest.mark.parametrize(
    ("abertura", "resto"),
    [
        pytest.param(
            "O CONSELHO DE ENSINO, no uso de suas atribuições, RESOLVE:\n",
            DISPOSITIVO,
            id="fim do parágrafo de abertura",
        ),
        pytest.param(
            "O CONSELHO DE ENSINO, no uso de suas atribuições, RESOLVE\n",
            DISPOSITIVO,
            id="fim do parágrafo sem dois-pontos",
        ),
        pytest.param("Os conselhos, em sessão conjunta, RESOLVEM:\n", DISPOSITIVO, id="resolvem"),
        pytest.param("No uso de suas atribuições,RESOLVE:\n", DISPOSITIVO, id="colada na vírgula"),
        pytest.param("O Conselho RESOLVE: ", "aprovar o calendário.\n", id="meio da linha com dois-pontos"),
        pytest.param("O Conselho RESOLVE ", "aprovar o calendário.\n", id="meio da linha sem dois-pontos"),
        pytest.param("O Conselho RESOLVE : ", "aprovar o calendário.\n", id="dois-pontos afastados"),
        pytest.param("RESOLVE ", "aprovar o calendário.\n", id="começo de uma linha com mais palavras"),
        pytest.param("O Reitor RESOLVE ", "M. Prado fica designado.\n", id="inicial abreviada depois"),
        pytest.param("R E S O L V E\n", DISPOSITIVO, id="com espaço entre as letras"),
        pytest.param("R E S O L V E M:" "\n", DISPOSITIVO, id="resolvem com espaço entre as letras"),
        pytest.param("O Conselho R E S O L V E: ", "aprovar o calendário.\n", id="espaçada no meio da linha"),
        pytest.param("O Conselho R E S O L V E ", "O SEGUINTE:\n", id="espaçada antes do artigo O"),
        pytest.param("O Conselho R E S O L V E ", "A PEDIDO:\n", id="espaçada antes do artigo A"),
        pytest.param("O Conselho R E S O L V E ", "REVOGAR a norma.\n", id="espaçada antes de palavra com R"),
        pytest.param("O Reitor RESOLVE ", "R. Prado fica designado.\n", id="inicial R depois da forma colada"),
    ],
)
def test_resolve_em_maiusculas_em_qualquer_lugar_da_linha_abre_o_dispositivo(abertura, resto):
    assert inicio_do_dispositivo(abertura + resto) == (len(abertura), "resolve")


@pytest.mark.parametrize(
    "texto",
    [
        pytest.param("O Conselho, no uso de suas atribuições, RESOLVE", id="sem dois-pontos"),
        pytest.param("O Conselho, no uso de suas atribuições, RESOLVE:  \n\n", id="com dois-pontos e espaços"),
        pytest.param("O Conselho R E S O L V E:", id="com espaço entre as letras"),
    ],
)
def test_resolve_como_ultimo_texto_do_ato_deixa_o_dispositivo_vazio(texto):
    assert inicio_do_dispositivo(texto) == (len(texto), "resolve")


def test_linha_de_resolve_em_minusculas_antes_da_palavra_em_maiusculas_e_a_que_vale():
    texto = "resolve\nArt. 1º O conselho RESOLVE aprovar o calendário."
    assert inicio_do_dispositivo(texto) == (8, "resolve")


def test_palavra_em_maiusculas_antes_da_linha_de_resolve_e_a_que_vale():
    texto = "O Conselho RESOLVE:\nconsiderar o que segue\nresolve\nArt. 2º Fica revogada a norma."
    assert inicio_do_dispositivo(texto) == (20, "resolve")


@pytest.mark.parametrize(
    "texto",
    [
        pytest.param("", id="texto vazio"),
        pytest.param("Aprova o calendário letivo de 2027 para os cursos de graduação.\n", id="só a ementa"),
        pytest.param("Art. 2º Fica aprovado o calendário letivo de 2027.\n", id="sem o artigo 1"),
    ],
)
def test_sem_marca_nenhuma_o_dispositivo_e_o_texto_inteiro(texto):
    assert inicio_do_dispositivo(texto) == (0, "nenhum")


def test_linha_de_resolve_no_fim_do_texto_deixa_o_dispositivo_vazio():
    texto = "Aprova o calendário letivo.\nRESOLVE"
    posicao, corte = inicio_do_dispositivo(texto)
    assert (posicao, corte) == (35, "resolve")
    assert texto[posicao:] == ""


@pytest.mark.parametrize(
    "ementa",
    [
        pytest.param("Recurso de discente contra o resultado final em disciplina do semestre letivo.", id="recurso"),
        pytest.param(
            "Decide sobre o recurso apresentado contra a negativa de trancamento de matrícula.",
            id="recurso no meio da frase",
        ),
        pytest.param("RECURSO CONTRA DECISÃO DO COLEGIADO DO CURSO.", id="recurso em maiúsculas"),
        pytest.param(
            "Julga pedido interposto por estudante contra a negativa de trancamento de matrícula.",
            id="interposto",
        ),
        pytest.param("Decide apelação interposta por estudante depois do julgamento do colegiado.", id="interposta"),
        pytest.param("Negar provimento ao pedido de reconsideração formulado por estudante.", id="provimento"),
    ],
)
def test_ementa_que_fala_em_recurso_ou_provimento_e_de_efeito_individual(ementa):
    assert efeito_da_ementa(ementa) == "individual"


@pytest.mark.parametrize(
    "ementa",
    [
        pytest.param("Aprova o calendário letivo de 2027 para os cursos de graduação.", id="sem nenhuma das palavras"),
        pytest.param("Estabelece normas para o julgamento de recursos administrativos.", id="recurso no plural"),
    ],
)
def test_ementa_sem_as_palavras_da_regra_e_de_efeito_geral(ementa):
    assert efeito_da_ementa(ementa) == "geral"


@pytest.mark.parametrize(
    ("tratamento", "nome"),
    list(zip(TRATAMENTOS, NOMES_DE_DUAS_PALAVRAS, strict=True)),
    ids=[tratamento.rstrip(".") for tratamento in TRATAMENTOS],
)
def test_tratamento_seguido_de_nome_de_duas_palavras_e_de_efeito_individual(tratamento, nome):
    ementa = f"Aprova o afastamento de {tratamento} {nome} por um semestre letivo."
    assert efeito_da_ementa(ementa) == "individual"


@pytest.mark.parametrize(
    "ementa",
    [
        pytest.param("Autoriza a viagem de professor Tomás Ribeiro a congresso.", id="professor"),
        pytest.param("Concede bolsa a aluna Lívia Campo por um semestre.", id="aluna"),
        pytest.param("Aprova o afastamento de dr. Davi Serrano por dois meses.", id="dr."),
    ],
)
def test_tratamento_em_minusculas_tambem_abre_o_nome(ementa):
    assert efeito_da_ementa(ementa) == "individual"


@pytest.mark.parametrize(
    ("tratamento", "nome"),
    list(zip(TRATAMENTOS, NOMES_DE_UMA_PALAVRA, strict=True)),
    ids=[tratamento.rstrip(".") for tratamento in TRATAMENTOS],
)
def test_tratamento_seguido_de_uma_palavra_so_e_de_efeito_geral(tratamento, nome):
    ementa = f"Concede afastamento a {tratamento} {nome} por dois meses."
    assert efeito_da_ementa(ementa) == "geral"


@pytest.mark.parametrize(
    "ementa",
    [
        pytest.param("Aprova a promoção a Professor Titular por produtividade.", id="professor titular"),
        pytest.param(
            "Aprova a contratação de Professor Equivalente para o semestre letivo.",
            id="professor equivalente",
        ),
    ],
)
def test_tratamento_seguido_de_uma_funcao_nao_e_nome_de_pessoa(ementa):
    assert efeito_da_ementa(ementa) == "geral"


@pytest.mark.parametrize(
    "ementa",
    [
        pytest.param("Concede bolsa a aluno de graduação em situação de vulnerabilidade.", id="aluno de graduação"),
        pytest.param(
            "Aprova o regime de trabalho de servidor técnico-administrativo em horário especial.",
            id="servidor técnico",
        ),
    ],
)
def test_tratamento_seguido_de_palavra_comum_em_minusculas_e_de_efeito_geral(ementa):
    assert efeito_da_ementa(ementa) == "geral"


@pytest.mark.parametrize("particula", ["de", "da", "do", "dos", "das", "e"])
def test_particula_conta_como_parte_do_nome(particula):
    ementa = f"Concede horário especial ao servidor Davi {particula} Costa para tratamento de saúde."
    assert efeito_da_ementa(ementa) == "individual"


@pytest.mark.parametrize(
    "ementa",
    [
        pytest.param("Concede horário especial ao servidor da Costa para tratamento de saúde.", id="um sobrenome"),
        pytest.param("Regimento do Pessoal Docente da Universidade Federal do Paraná", id="instituição"),
        pytest.param("REGIMENTO DO PESSOAL DOCENTE DA UNIVERSIDADE FEDERAL DO PARANÁ.", id="em maiúsculas"),
        pytest.param("NORMAS PARA O DOCENTE E DISCENTE DA UNIVERSIDADE.", id="conjunção em maiúsculas"),
    ],
)
def test_nome_que_abre_por_particula_nao_e_nome(ementa):
    assert efeito_da_ementa(ementa) == "geral"


@pytest.mark.parametrize(
    "ementa",
    [
        pytest.param("Regulamenta a avaliação do docente e do discente.", id="nenhum nome"),
        pytest.param("Dispõe sobre a carga horária docente e da progressão.", id="partículas antes de minúscula"),
        pytest.param(
            "Fixa normas para Professor Titular da carreira do Magistério Superior.",
            id="partícula depois de uma palavra",
        ),
        pytest.param("Professor Titular de carreira", id="professor titular de carreira"),
        pytest.param("Fixa a jornada do pessoal docente e da", id="partículas no fim"),
    ],
)
def test_particula_sem_nome_depois_nao_faz_nome(ementa):
    assert efeito_da_ementa(ementa) == "geral"


@pytest.mark.parametrize(
    "ementa",
    [
        pytest.param(
            "Estabelece o regimento interno da Comissão Permanente de Pessoal Docente (CPPD) da Universidade "
            "Federal do Paraná.",
            id="parêntese",
        ),
        pytest.param("Fixa a progressão do Docente Titular, Associado e Adjunto.", id="vírgula"),
        pytest.param("Fixa o quadro de Professor Titular; Departamento de Artes.", id="ponto e vírgula"),
        pytest.param("Fixa o quadro de Professor Titular: Departamento de Artes.", id="dois-pontos"),
        pytest.param("Fixa o quadro de Professor Titular \u2013 Departamento de Artes.", id="travessão"),
        pytest.param("Fixa o quadro de Professor Titular - Departamento de Artes.", id="hífen com espaços"),
        pytest.param("Fixa o regime do Professor Titular. Revoga a norma anterior.", id="ponto final"),
        pytest.param("Fixa o regimento do pessoal Docente. Revoga Resolução anterior.", id="ponto após o tratamento"),
    ],
)
def test_pontuacao_encerra_o_nome(ementa):
    assert efeito_da_ementa(ementa) == "geral"


@pytest.mark.parametrize(
    "pessoa",
    [
        pytest.param("Prof. Dr. Davi Serrano", id="dois tratamentos abreviados"),
        pytest.param("Professor D. Serrano", id="inicial"),
        pytest.param("Professor E. Serrano", id="inicial que é também partícula"),
        pytest.param("servidor Prof. Serrano", id="prof."),
        pytest.param("servidora Profa. Farias", id="profa."),
        pytest.param("servidor Dr. Serrano", id="dr."),
        pytest.param("servidora Dra. Farias", id="dra."),
        pytest.param("servidor Sr. Serrano", id="sr."),
        pytest.param("servidora Sra. Farias", id="sra."),
        pytest.param("Professor Me. Serrano", id="me."),
        pytest.param("Professora Ma. Farias", id="ma."),
        pytest.param("servidora Prof.ª Farias", id="prof.ª dentro do nome"),
        pytest.param("servidora Ana-Maria Prado", id="hífen colado"),
        pytest.param("Professor D'Serrano Prado", id="apóstrofo"),
        pytest.param("Professor D\u2019Serrano Prado", id="apóstrofo tipográfico"),
    ],
)
def test_ponto_de_abreviatura_hifen_e_apostrofo_nao_encerram_o_nome(pessoa):
    assert efeito_da_ementa(f"Concede licença ao {pessoa} por dois meses.") == "individual"


@pytest.mark.parametrize(
    "ementa",
    [
        pytest.param("Concede bolsa à aluna Lívia Campo.", id="acento no primeiro nome"),
        pytest.param("Homologa a indicação do Professor Tomás Ribeiro Lopes.", id="três palavras"),
        pytest.param("Concede licença à servidora Inês Prado.", id="acento no fim do primeiro nome"),
    ],
)
def test_nome_com_acento_decomposto_continua_sendo_nome(ementa):
    assert efeito_da_ementa(unicodedata.normalize("NFD", ementa)) == "individual"


@pytest.mark.parametrize(
    "ementa",
    [
        pytest.param("Designa a Conselheira Lívia Campo.", id="conselheira"),
        pytest.param("Homologa a indicação dos Professores Davi Serrano e Lívia Campo.", id="dois nomes"),
        pytest.param("Concede licença à Senhora Lívia Campo.", id="senhora"),
        pytest.param("Designa a Profa. Lívia Campo.", id="profa."),
        pytest.param("Designa a Prof.ª Lívia Campo.", id="prof.ª"),
        pytest.param("DESIGNA A PROF.ª LÍVIA CAMPO.", id="prof.ª em maiúsculas"),
    ],
)
def test_ato_que_nomeia_pessoa_pelo_tratamento_e_de_efeito_individual(ementa):
    assert efeito_da_ementa(ementa) == "individual"


@pytest.mark.parametrize(
    "ementa",
    [
        pytest.param("Fixa o mandato dos conselheiros do Conselho Universitário.", id="os conselheiros"),
        pytest.param("Fixa as atribuições dos Professores da Carreira.", id="os professores"),
    ],
)
def test_tratamento_no_plural_sem_nome_de_pessoa_e_de_efeito_geral(ementa):
    assert efeito_da_ementa(ementa) == "geral"


@pytest.mark.parametrize(
    "ementa",
    [
        pytest.param("Fixa a jornada do Servidor Técnico-Administrativo.", id="cargo composto"),
        pytest.param("Concede bolsa à aluna Ana-Maria por um semestre.", id="nome composto sozinho"),
        pytest.param("Concede bolsa ao aluno D'Serrano por um semestre.", id="apóstrofo"),
        pytest.param("Concede bolsa ao aluno D\u2019Serrano por um semestre.", id="apóstrofo tipográfico"),
    ],
)
def test_palavra_composta_com_hifen_ou_apostrofo_conta_uma_vez(ementa):
    assert efeito_da_ementa(ementa) == "geral"


@pytest.mark.parametrize(
    "pessoa",
    [
        pytest.param("Professor Sant'anna Prado", id="apóstrofo antes de minúscula"),
        pytest.param("servidora Ana-maria Prado", id="hífen antes de minúscula"),
    ],
)
def test_minuscula_ligada_por_hifen_ou_apostrofo_nao_encerra_o_nome(pessoa):
    assert efeito_da_ementa(f"Concede licença ao {pessoa} por dois meses.") == "individual"


@pytest.mark.parametrize(
    "ementa",
    [pytest.param("", id="vazia"), pytest.param("   ", id="só espaços")],
)
def test_ementa_vazia_e_de_efeito_geral(ementa):
    assert efeito_da_ementa(ementa) == "geral"


@pytest.mark.parametrize(
    "copia",
    [
        pytest.param(EMENTA, id="idêntica"),
        pytest.param("Aprova o calendário\nletivo de 2027.", id="com quebra de linha no meio"),
        pytest.param("Aprova o calendario letivo de 2027.", id="sem acento"),
        pytest.param(unicodedata.normalize("NFD", EMENTA), id="com acento decomposto"),
        pytest.param("APROVA O CALENDÁRIO LETIVO DE 2027.", id="em maiúsculas"),
        pytest.param("Aprova   o   calendário   letivo   de   2027.", id="com espaços repetidos"),
    ],
)
def test_a_copia_da_ementa_sai_do_texto_deixando_o_resto_como_estava(copia):
    texto = f"EMENTA: {copia}\nRESOLVE\n{DISPOSITIVO}\n"
    assert sem_a_ementa(texto, EMENTA) == f"EMENTA: \nRESOLVE\n{DISPOSITIVO}\n"


def test_sai_do_texto_so_a_copia_da_ementa():
    texto = f"RESOLVE\nArt. 1º {EMENTA}\nArt. 2º Esta Resolução entra em vigor na data da sua publicação.\n"
    assert sem_a_ementa(texto, EMENTA) == (
        "RESOLVE\nArt. 1º \nArt. 2º Esta Resolução entra em vigor na data da sua publicação.\n"
    )


def test_sai_so_a_primeira_copia_da_ementa():
    texto = f"{EMENTA}\nRESOLVE\nArt. 1º {EMENTA}\n"
    assert sem_a_ementa(texto, EMENTA) == f"\nRESOLVE\nArt. 1º {EMENTA}\n"


def test_ementa_com_espacos_nas_pontas_tira_so_a_copia():
    texto = f"RESOLVE\nArt. 1º {EMENTA}\nArt. 2º Esta Resolução entra em vigor na data da sua publicação.\n"
    assert sem_a_ementa(texto, f"  {EMENTA}  ") == (
        "RESOLVE\nArt. 1º \nArt. 2º Esta Resolução entra em vigor na data da sua publicação.\n"
    )


@pytest.mark.parametrize(
    "texto",
    [
        pytest.param("", id="texto vazio"),
        pytest.param(
            "RESOLVE\nArt. 1º Aprova o calendário letivo de 2027 para os cursos de graduação.\n",
            id="a ementa sem o ponto final",
        ),
        pytest.param(
            f"EMENTA: Aprova o calendário letivo de 2026.\nRESOLVE\n{DISPOSITIVO}\n",
            id="a ementa com outra palavra",
        ),
        pytest.param(
            f"EMENTA: Aprovaocalendário letivo de 2027.\nRESOLVE\n{DISPOSITIVO}\n",
            id="a ementa sem um espaço",
        ),
    ],
)
def test_texto_sem_a_copia_da_ementa_volta_igual(texto):
    assert sem_a_ementa(texto, EMENTA) == texto


def test_ementa_vazia_nao_tira_nada_do_texto():
    texto = f"RESOLVE\nArt. 1º {EMENTA}\n"
    assert sem_a_ementa(texto, "") == texto


def test_o_modulo_so_importa_biblioteca_padrao():
    """Guarda: já nasceu verde, porque o módulo, desde o esqueleto, só importa da biblioteca padrão."""
    importados = []
    for no in ast.walk(ast.parse(inspect.getsource(dispositivo))):
        if isinstance(no, ast.Import):
            importados += [alias.name for alias in no.names]
        elif isinstance(no, ast.ImportFrom):
            importados.append("." * no.level + (no.module or ""))
    fora_do_padrao = sorted({nome.split(".")[0] for nome in importados} - set(sys.stdlib_module_names))
    assert fora_do_padrao == [], f"import fora da biblioteca padrão: {fora_do_padrao}"


# Os sinais que fazem as vezes do apóstrofo: o reto, os dois curvos e o acento agudo solto.
APOSTROFOS = [
    pytest.param("'", id="reto"),
    pytest.param("\u2019", id="curvo de fechar"),
    pytest.param("\u2018", id="curvo de abrir"),
    pytest.param("\u00b4", id="acento agudo"),
]


@pytest.mark.parametrize("sinal", APOSTROFOS)
def test_particula_elidida_antes_de_maiuscula_vale_como_palavra_do_nome(sinal):
    ementa = f"Concede licença ao Professor Davi d{sinal}Ávila por dois meses."
    assert efeito_da_ementa(ementa) == "individual"


@pytest.mark.parametrize("sinal", APOSTROFOS)
def test_nome_que_abre_por_particula_elidida_e_nome(sinal):
    ementa = f"Concede licença ao servidor d{sinal}Ávila Prado por dois meses."
    assert efeito_da_ementa(ementa) == "individual"


@pytest.mark.parametrize("sinal", APOSTROFOS)
def test_particula_elidida_sozinha_conta_uma_vez(sinal):
    ementa = f"Concede licença ao servidor d{sinal}Ávila por dois meses."
    assert efeito_da_ementa(ementa) == "geral"


@pytest.mark.parametrize("sinal", APOSTROFOS)
@pytest.mark.parametrize(
    "antes",
    [
        pytest.param("servidor da casa d", id="depois de palavra comum"),
        pytest.param("servidor Davi d", id="depois de um nome"),
    ],
)
def test_particula_elidida_antes_de_minuscula_continua_encerrando_o_nome(antes, sinal):
    assert efeito_da_ementa(f"Concede licença ao {antes}{sinal}água por dois meses.") == "geral"


def test_outra_palavra_em_minusculas_colada_por_apostrofo_continua_encerrando_o_nome():
    assert efeito_da_ementa("Concede licença ao servidor Davi copo'Água por dois meses.") == "geral"


@pytest.mark.parametrize("sinal", APOSTROFOS)
def test_apostrofo_de_qualquer_forma_liga_as_partes_da_palavra(sinal):
    ementa = f"Concede licença à Professora Sant{sinal}anna Prado por dois meses."
    assert efeito_da_ementa(ementa) == "individual"


@pytest.mark.parametrize("sinal", APOSTROFOS)
def test_palavra_composta_com_apostrofo_de_qualquer_forma_conta_uma_vez(sinal):
    assert efeito_da_ementa(f"Concede licença à Professora Sant{sinal}Anna por dois meses.") == "geral"


HIFENS = [
    pytest.param("-", id="hífen-menos"),
    pytest.param("\u2010", id="hífen"),
    pytest.param("\u2011", id="hífen que não quebra"),
]


@pytest.mark.parametrize("hifen", HIFENS)
def test_hifen_de_qualquer_forma_liga_o_nome_composto(hifen):
    ementa = f"Concede licença à Professora Ana{hifen}Maria Prado por dois meses."
    assert efeito_da_ementa(ementa) == "individual"


@pytest.mark.parametrize("hifen", HIFENS)
def test_nome_composto_com_hifen_de_qualquer_forma_conta_uma_vez(hifen):
    assert efeito_da_ementa(f"Concede licença à Professora Ana{hifen}Maria por dois meses.") == "geral"


@pytest.mark.parametrize(
    "traco",
    [pytest.param("\u2014", id="travessão"), pytest.param("\u2013", id="meia-risca")],
)
def test_travessao_e_meia_risca_colados_continuam_encerrando_o_nome(traco):
    assert efeito_da_ementa(f"Fixa o quadro do Professor Ana{traco}Maria Prado.") == "geral"


# O tratamento abreviado: sem e com ponto, e com a marca de gênero antes ou depois dele. O sinal de grau é o que
# a extração põe no lugar do «º».
FORMAS_DA_ABREVIATURA = [
    "", ".", "a", "a.", "ª", "ª.", "º", "º.", ".a", ".a.", ".ª", ".ª.", ".º", ".º.", "\u00b0", ".\u00b0",
]
CAIXAS = [
    pytest.param(str, id="como se escreve"),
    pytest.param(str.upper, id="em maiúsculas"),
    pytest.param(str.lower, id="em minúsculas"),
]


@pytest.mark.parametrize("caixa", CAIXAS)
@pytest.mark.parametrize("forma", FORMAS_DA_ABREVIATURA)
@pytest.mark.parametrize("abreviatura", ["Prof", "Dr", "Sr"])
def test_tratamento_abreviado_em_qualquer_forma_seguido_de_nome_e_de_efeito_individual(abreviatura, forma, caixa):
    ementa = f"Concede licença: {caixa(abreviatura + forma)} Joana Prado, por dois meses."
    assert efeito_da_ementa(ementa) == "individual"


@pytest.mark.parametrize("forma", FORMAS_DA_ABREVIATURA)
@pytest.mark.parametrize("abreviatura", ["Prof", "Dr", "Sr"])
def test_tratamento_abreviado_em_qualquer_forma_seguido_de_uma_palavra_so_e_de_efeito_geral(abreviatura, forma):
    assert efeito_da_ementa(f"Concede licença: {abreviatura}{forma} Joana, por dois meses.") == "geral"


@pytest.mark.parametrize(
    "pessoa",
    [
        pytest.param("servidora Prof.a Farias", id="marca depois do ponto"),
        pytest.param("Professor Profº. Serrano", id="marca antes do ponto"),
        pytest.param("Professor A. Serrano", id="inicial A"),
        pytest.param("Prof.A. Serrano", id="inicial A colada ao tratamento"),
    ],
)
def test_marca_de_genero_e_inicial_nao_encerram_o_nome(pessoa):
    assert efeito_da_ementa(f"Concede licença ao {pessoa} por dois meses.") == "individual"


# O plural da abreviatura com a marca de gênero, o «s» colado depois dela: antes e depois do ponto.
PLURAIS_COM_MARCA = ["ªs", "ªs.", ".ªs", ".ªs.", "ºs", ".ºs", "\u00b0s", ".\u00b0s", ".as"]


@pytest.mark.parametrize("caixa", CAIXAS)
@pytest.mark.parametrize("forma", PLURAIS_COM_MARCA)
@pytest.mark.parametrize("abreviatura", ["Prof", "Dr", "Sr"])
def test_plural_da_abreviatura_com_marca_seguido_de_nome_e_de_efeito_individual(abreviatura, forma, caixa):
    ementa = f"Concede licença: {caixa(abreviatura + forma)} Joana Prado, por dois meses."
    assert efeito_da_ementa(ementa) == "individual"


@pytest.mark.parametrize("forma", PLURAIS_COM_MARCA)
@pytest.mark.parametrize("abreviatura", ["Prof", "Dr", "Sr"])
def test_plural_da_abreviatura_com_marca_seguido_de_uma_palavra_so_e_de_efeito_geral(abreviatura, forma):
    assert efeito_da_ementa(f"Concede licença: {abreviatura}{forma} Joana, por dois meses.") == "geral"


@pytest.mark.parametrize(
    "ementa",
    [
        pytest.param("Designa a Profª Joana Prado.", id="singular com a marca"),
        pytest.param("Designa os Profs. Joana Prado e Lívia Campo.", id="plural sem a marca"),
        pytest.param("Concede licença ao Prof.ªS. Prado por dois meses.", id="inicial S colada à marca"),
    ],
)
def test_o_singular_com_marca_o_plural_sem_ela_e_a_inicial_colada_continuam_individuais(ementa):
    assert efeito_da_ementa(ementa) == "individual"


@pytest.mark.parametrize(
    "ementa",
    [
        pytest.param("Cria o curso de Profissionalização Joana Prado.", id="palavra que começa como a abreviatura"),
        pytest.param("Cria o núcleo Prof.ªsSaúde Coletiva.", id="«s» seguido de letra"),
        pytest.param("Cria o núcleo Prof.asSaúde Coletiva.", id="«as» seguido de letra"),
    ],
)
def test_o_que_so_comeca_como_a_abreviatura_no_plural_e_de_efeito_geral(ementa):
    assert efeito_da_ementa(ementa) == "geral"


@pytest.mark.parametrize(
    "texto",
    [
        pytest.param("NÓS R E S O L V E M O S O CASO.\n", id="seguido de texto"),
        pytest.param("NÓS R E S O L V E M O S APROVAR O PEDIDO.\n", id="seguido de verbo"),
        pytest.param("COMO RESOLVEMOS, E R E S O L V E M O S: nada muda.\n", id="antes de dois-pontos"),
        pytest.param("ASSIM NÓS R E S O L V E M O S", id="no fim do texto"),
    ],
)
def test_resolvemos_espacado_nao_e_marca(texto):
    assert inicio_do_dispositivo(texto) == (0, "nenhum")


@pytest.mark.parametrize(
    ("abertura", "resto"),
    [
        pytest.param("O Conselho R E S O L V E M ", "O SEGUINTE:\n", id="resolvem antes do artigo O"),
        pytest.param("O Conselho R E S O L V E M ", "OS CONSELHEIROS:\n", id="resolvem antes de OS"),
        pytest.param("O Conselho R E S O L V E ", "OS CASOS A SEGUIR:\n", id="resolve antes de OS"),
    ],
)
def test_palavra_comecada_por_o_depois_da_forma_espacada_nao_desfaz_a_marca(abertura, resto):
    assert inicio_do_dispositivo(abertura + resto) == (len(abertura), "resolve")


@pytest.mark.parametrize(
    ("texto", "ementa", "esperado"),
    [
        pytest.param("X Regimento do Paraná", "Regimento do Paraná", "X ", id="tira a cópia sem deixar acento"),
        pytest.param("X Resolução", "Regimento do Paraná", "X Resolução", id="sem cópia"),
        pytest.param("X Resolução", "", "X Resolução", id="ementa vazia"),
    ],
)
def test_texto_decomposto_volta_composto(texto, ementa, esperado):
    assert sem_a_ementa(unicodedata.normalize("NFD", texto), ementa) == unicodedata.normalize("NFC", esperado)
