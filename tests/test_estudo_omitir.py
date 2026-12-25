"""O detector de número de CPF, de matrícula SIAPE e de e-mail de fora da universidade.

Nenhum CPF está escrito neste arquivo: o teste o monta na hora, de uma base de nove dígitos, com os dois dígitos
verificadores calculados por `verificadores`. As matrículas SIAPE são inventadas, e o e-mail também se monta na hora, com
domínio inventado, ou com o domínio de um provedor conhecido e a arroba trocada por outro sinal.
"""

import time

import pytest

from estudo.omitir import omitir

M = "[omitido]"


def verificador(digitos):
    """O dígito verificador que a conta dá para os nove, ou para os dez, primeiros dígitos."""
    resto = sum(int(d) * peso for d, peso in zip(digitos, range(len(digitos) + 1, 1, -1))) % 11
    return str(0 if resto < 2 else 11 - resto)


def verificadores(base):
    """Os dois dígitos verificadores de uma base de nove.

    Feito à mão para a base 000000001: a primeira soma é 1×2 = 2, resto 2, dígito 11 - 2 = 9; a segunda é
    1×3 + 9×2 = 21, resto 10, dígito 11 - 10 = 1. Resto 0 ou 1 dá dígito 0.
    """
    primeiro = verificador(base)
    return primeiro + verificador(base + primeiro)


def cpf(base="123456789"):
    """Onze dígitos com os verificadores certos."""
    return base + verificadores(base)


def cpf_errado(base="123456789"):
    """Onze dígitos com o último verificador errado."""
    certo = cpf(base)
    return certo[:10] + str((int(certo[10]) + 1) % 10)


def pontuado(numero, hifen="-"):
    return f"{numero[:3]}.{numero[3:6]}.{numero[6:9]}{hifen}{numero[9:]}"


def test_a_conta_dos_verificadores_do_teste_bate_com_o_caso_feito_a_mao():
    assert verificadores("000000001") == "91"


# -- o CPF ----------------------------------------------------------------------------------------------------------
HIFENS = ["-", "\u2010", "\u2011", "\u2013", " - ", " -", "- ", " \u2013 ", "-\n"]


@pytest.mark.parametrize("hifen", HIFENS, ids=ascii)
def test_o_cpf_com_pontuacao_sai_com_qualquer_hifen_e_com_espaco_em_volta(hifen):
    assert omitir(f"Contrato com {pontuado(cpf(), hifen)}, por um ano.") == (
        f"Contrato com {M}, por um ano.", {"cpf": 1, "siape": 0, "email": 0})


def test_o_cpf_com_pontuacao_sai_mesmo_com_o_digito_verificador_errado():
    assert omitir(f"Nomeia {pontuado(cpf_errado())}.") == (f"Nomeia {M}.", {"cpf": 1, "siape": 0, "email": 0})


@pytest.mark.parametrize("base", ["123456789", "000000001", "987654321"])
def test_onze_digitos_sem_rotulo_saem_se_os_verificadores_estao_certos(base):
    assert omitir(f"portador do {cpf(base)} e residente") == (f"portador do {M} e residente", {"cpf": 1, "siape": 0, "email": 0})


@pytest.mark.parametrize("rotulo", [
    "CPF ", "cpf: ", "Cpf nº ", "C.P.F. nº ", "c.p.f ", "CPF/MF sob o nº ", "CPF\n", "CPF nº\n", "CPF:\r\n  ",
    "CPF do(a) interessado(a) é o ", "CPF" + " " * 30,
], ids=ascii)
def test_com_rotulo_o_numero_sai_mesmo_com_o_digito_verificador_errado(rotulo):
    assert omitir(f"Ana, {rotulo}{cpf_errado()}, professora.") == (
        f"Ana, {rotulo}{M}, professora.", {"cpf": 1, "siape": 0, "email": 0})


@pytest.mark.parametrize("junta", [".", "-", " ", "\u2010", "\u2011", "\u2013", " - ", "\n"], ids=ascii)
def test_com_rotulo_o_numero_sai_com_ponto_hifen_ou_espaco_entre_os_digitos(junta):
    n = cpf_errado()
    escrito = junta.join([n[:3], n[3:6], n[6:9], n[9:]])
    assert omitir(f"CPF {escrito}.") == (f"CPF {M}.", {"cpf": 1, "siape": 0, "email": 0})


def test_cada_troca_e_contada():
    texto = f"CPF {cpf_errado()}; e {pontuado(cpf('987654321'))}; e {cpf('000000001')}."
    assert omitir(texto) == (f"CPF {M}; e {M}; e {M}.", {"cpf": 3, "siape": 0, "email": 0})


def test_o_que_sai_do_detector_nao_tem_mais_nada_que_ele_ache():
    # O segundo número não tem rótulo, por causa do primeiro no meio, nem os verificadores certos. A marca fica no
    # lugar do primeiro e conta como dígito: o rótulo não passa a alcançar o segundo.
    saiu, _ = omitir(f"CPF {pontuado(cpf())} e {cpf_errado('987654321')}")
    assert saiu == f"CPF {M} e {cpf_errado('987654321')}"
    assert omitir(saiu) == (saiu, {"cpf": 0, "siape": 0, "email": 0})


def test_o_texto_sem_numero_nenhum_sai_igual():
    assert omitir("Fixa normas gerais.") == ("Fixa normas gerais.", {"cpf": 0, "siape": 0, "email": 0})


# -- a matrícula SIAPE ----------------------------------------------------------------------------------------------
@pytest.mark.parametrize("rotulo", [
    "SIAPE ", "siape: ", "Siape nº ", "matrícula SIAPE n.º ", "SIAPE\n", "SIAPE nº\n ", "SIAPE:\r\n",
    "SIAPE do(a) interessado(a) é o ", "SIAPE" + " " * 30,
], ids=ascii)
def test_o_numero_do_siape_sai_depois_do_rotulo(rotulo):
    assert omitir(f"Ana, {rotulo}1234567, professora.") == (
        f"Ana, {rotulo}{M}, professora.", {"cpf": 0, "siape": 1, "email": 0})


@pytest.mark.parametrize("numero", ["12345", "0000000", "123456789", "1.234.567", "123.456", "1.2345"])
def test_o_siape_vale_com_cinco_a_nove_digitos_com_ou_sem_ponto(numero):
    assert omitir(f"SIAPE {numero}.") == (f"SIAPE {M}.", {"cpf": 0, "siape": 1, "email": 0})


def test_o_cpf_e_o_siape_do_mesmo_texto_saem_e_sao_contados_a_parte():
    texto = f"CPF {cpf_errado()}, SIAPE 1234567; CPF e SIAPE: {pontuado(cpf())} e 7654321."
    assert omitir(texto) == (f"CPF {M}, SIAPE {M}; CPF e SIAPE: {M} e 7654321.", {"cpf": 2, "siape": 1, "email": 0})


def test_dois_rotulos_de_siape_tiram_os_dois_numeros():
    assert omitir("SIAPE 1234567 e SIAPE 0000000") == (f"SIAPE {M} e SIAPE {M}", {"cpf": 0, "siape": 2, "email": 0})


# -- o que não se troca ----------------------------------------------------------------------------------------------
def fica(texto):
    assert omitir(texto) == (texto, {"cpf": 0, "siape": 0, "email": 0})


def test_onze_digitos_sem_rotulo_e_com_verificador_errado_ficam():
    fica(f"Protocolo {cpf_errado()}.")


def test_onze_digitos_sem_rotulo_e_com_o_primeiro_verificador_errado_ficam():
    # O segundo é o que a conta dá para os dez primeiros: só o primeiro está errado.
    dez = "123456789" + str((int(verificador("123456789")) + 1) % 10)
    fica(f"Protocolo {dez + verificador(dez)}.")


@pytest.mark.parametrize("digito", "0123456789")
def test_onze_digitos_todos_iguais_ficam_sem_rotulo(digito):
    fica(f"Protocolo {digito * 11}.")


@pytest.mark.parametrize("longo", [cpf() + "1", "1" + cpf(), cpf() + cpf(), "99" + cpf() + "99"],
                         ids=["um depois", "um antes", "vinte e dois", "no meio"])
def test_o_pedaco_de_uma_sequencia_de_doze_ou_mais_digitos_fica(longo):
    fica(f"Código de barras {longo}.")
    fica(f"CPF {longo}.")


@pytest.mark.parametrize("antes, depois", [("1", ""), ("", "1"), ("99", "2020")],
                         ids=["antes", "depois", "dos dois lados"])
def test_a_forma_pontuada_sai_mesmo_com_digito_colado(antes, depois):
    assert omitir(f"Processo {antes}{pontuado(cpf())}{depois}.") == (
        f"Processo {antes}{M}{depois}.", {"cpf": 1, "siape": 0, "email": 0})


@pytest.mark.parametrize("texto", [
    "CNPJ 00.000.000/0001-91",
    "CNPJ 00000000000191",
    "CPF/CNPJ: 00.000.000/0001-91",
    "Processo 23075.000000/2026-00.",
    "CPF do requerente no processo nº 23075.000000/2026-00.",
    "CPF informado no processo 23075.123456/2026\u201110.",
    "CPF conferido em 12/03/2020.",
    "Telefone (41) 3360-5000.",
    "CPF e telefone (41) 3360-5000.",
    "O SIAPE é o sistema de pessoal; a resolução é de 2020.",
    "SIAPE, em 12/03/2020.",
    "SIAPE 1234.",
    "SIAPE 1234567890.",
    "SIAPE 1.234.567.890.",
    "SIAPE: processo 23075.000000/2026-00.",
    "Matrícula 1234567.",
    "Apresentar o CPF.",
    "CPF" + " " * 31 + "1234567.",
    "SIAPE" + " " * 31 + "1234567.",
])
def test_o_que_nao_e_cpf_nem_siape_fica(texto):
    fica(texto)


def test_o_rotulo_nao_alcanca_o_numero_a_mais_de_trinta_caracteres():
    fica(f"CPF{' ' * 31}{cpf_errado()}.")


@pytest.mark.parametrize("texto", [
    "1" * 200_000, "." * 200_000, "a" * 200_000, "a&" * 100_000, "a." * 100_000, "x" + "@" + "a." * 100_000, "CPF " * 50_000, "SIAPE " * 35_000, "123.456.789" + " " * 200_000,
    "CPF 1" + " " * 200_000, "1." * 100_000,
], ids=["digitos", "pontos", "letras", "a e comercial", "a e ponto", "a e ponto depois do sinal", "cpf", "siape", "pontuado e brancos", "rotulo e brancos", "digito e ponto"])
def test_o_texto_comprido_passa_em_menos_de_dois_segundos(texto):
    comeco = time.perf_counter()
    omitir(texto)
    assert time.perf_counter() - comeco < 2


# -- o e-mail de fora da universidade -------------------------------------------------------------------------------
def email(local="fulano.silva", dominio="provedor.com.br", sinal="@"):
    return local + sinal + dominio


DA_CASA = email("secretaria", "ufpr.br")


def um_email():
    return {"cpf": 0, "siape": 0, "email": 1}


@pytest.mark.parametrize("sinal", ["@", "&"])
@pytest.mark.parametrize("dominio", [
    "provedor.com.br", "exemplo.org", "a-1.b2.io", "Provedor.COM", "naoufpr.br", "ufpr.br.com", "ufpr.com.br",
    "ufpr-br.org", "inf.ufpr.br.net",
])
def test_o_email_de_fora_sai_inteiro(sinal, dominio):
    assert omitir(f"Contato: {email(dominio=dominio, sinal=sinal)}, ou na secretaria.") == (
        f"Contato: {M}, ou na secretaria.", um_email())


@pytest.mark.parametrize("local", ["Fulano_da.Silva", "a%b+c-9", "f", "123", "fulano."])
def test_a_parte_local_sai_inteira(local):
    assert omitir(f"Envie a {email(local)}.") == (f"Envie a {M}.", um_email())


def test_cada_email_de_fora_e_contado():
    texto = f"{email()}; {DA_CASA}; {email('beltrano', 'exemplo.org', '&')}"
    assert omitir(texto) == (f"{M}; {DA_CASA}; {M}", {"cpf": 0, "siape": 0, "email": 2})


@pytest.mark.parametrize("sinal", ["@", "&"])
@pytest.mark.parametrize("dominio", ["ufpr.br", "UFPR.BR", "Ufpr.Br", "inf.ufpr.br", "a.b.UFPR.br"])
def test_o_email_da_universidade_e_de_subdominio_dela_fica(sinal, dominio):
    fica(f"Fale com {email('secretaria', dominio, sinal)}.")


@pytest.mark.parametrize("texto", [
    "Perfil " + "@" + "ufpr.br na rede.",
    "Perfil " + "@" + "provedor.com na rede.",
    email("fulano", "servidor"),
    email("fulano", "provedor.c"),
    email("fulano", "10.20"),
    "Setor de P&D e a R&S da empresa.",
    "Ciência & Tecnologia.br",
    "Pesquisa&Desenvolvimento",
], ids=["sem parte local", "sem parte local de fora", "sem ponto", "ultimo rotulo de uma letra",
        "ultimo rotulo de digitos", "siglas", "e comercial solto", "e comercial sem ponto"])
def test_o_que_nao_tem_forma_de_email_fica(texto):
    fica(texto)


# A parte local do segundo começa no domínio do primeiro: o que sai vai de lá até o fim do endereço de fora.
@pytest.mark.parametrize("junta", ["-", "_", "+", "2"], ids=["hifen", "sublinhado", "mais", "digito"])
def test_o_email_de_fora_colado_no_fim_de_um_da_universidade_sai(junta):
    assert omitir(f"{DA_CASA}{junta}{email('beltrano')}") == ("secretaria" + "@" + M, um_email())


@pytest.mark.parametrize("local", ["joao." + cpf(), "joao." + pontuado(cpf()), "siape.1234567"],
                         ids=["cpf", "cpf pontuado", "siape"])
def test_o_email_com_numero_na_parte_local_sai_inteiro(local):
    assert omitir(f"SIAPE e CPF no contato {email(local)}.") == (f"SIAPE e CPF no contato {M}.", um_email())


def test_o_rotulo_alcanca_o_numero_que_vem_depois_de_um_email():
    assert omitir(f"CPF: {email('a', 'b.io')} {cpf_errado()}") == (
        f"CPF: {M} {M}", {"cpf": 1, "siape": 0, "email": 1})


def test_o_email_conta_no_trecho_pelo_tamanho_que_tem():
    # Do rótulo ao número são mais de 30 caracteres, a maior parte do endereço.
    comprido = email("fulano.silva.souza")
    assert omitir(f"CPF {comprido} {cpf_errado()}") == (f"CPF {M} {cpf_errado()}", um_email())


def test_o_que_sai_do_detector_nao_tem_mais_email_que_ele_ache():
    saiu, _ = omitir(f"{DA_CASA}-{email()} e {email('x', 'a.com')}{email('', 'b.org')}")
    assert omitir(saiu) == (saiu, {"cpf": 0, "siape": 0, "email": 0})


# -- o e-mail de fora com a arroba trocada: a forma do provedor --------------------------------------------------------
# Conta também o trecho sem branco que termina no domínio de um provedor de e-mail conhecido, seja qual for o sinal no
# lugar da arroba. O endereço se monta na hora, com nome inventado, como os outros.
PROVEDORES = ("gmail", "googlemail", "hotmail", "outlook", "live", "msn", "yahoo", "ymail", "icloud", "protonmail", "uol",
              "bol", "terra")


def trocado(provedor="gmail", sinal=")a", local="fulano.silva", rotulo=""):
    """O endereço com a arroba trocada por outro sinal, no domínio de um provedor da lista."""
    return local + sinal + provedor + ".com" + rotulo


@pytest.mark.parametrize("rotulo", ["", ".br", ".pt"], ids=["so com", "com e br", "com e pt"])
@pytest.mark.parametrize("provedor", PROVEDORES)
def test_o_email_com_a_arroba_trocada_sai_inteiro_de_cada_provedor_da_lista(provedor, rotulo):
    assert omitir(f"Contato: {trocado(provedor, rotulo=rotulo)}, ou na secretaria.") == (
        f"Contato: {M}, ou na secretaria.", um_email())


@pytest.mark.parametrize("sinal", [")a", "\u00a9", "\u00ae", "(at)", "#", "k"],
                         ids=["parentese e letra", "copyright", "marcado", "arroba por extenso", "sustenido", "letra so"])
def test_o_email_com_a_arroba_trocada_sai_seja_qual_for_o_sinal_no_lugar_dela(sinal):
    assert omitir(f"Contato: {trocado(sinal=sinal)}, ou na secretaria.") == (
        f"Contato: {M}, ou na secretaria.", um_email())


def test_o_email_com_a_arroba_trocada_sai_em_caixa_alta():
    endereco = "FULANO.SILVA" + ")A" + "GMAIL.COM.BR"
    assert omitir(f"Contato: {endereco}, ou na secretaria.") == (f"Contato: {M}, ou na secretaria.", um_email())


@pytest.mark.parametrize("depois", [".", ",", ";", ")", ""],
                         ids=["ponto", "virgula", "ponto e virgula", "parentese", "fim do texto"])
def test_o_email_com_a_arroba_trocada_sai_com_pontuacao_logo_depois_do_dominio(depois):
    assert omitir(f"Contato: {trocado()}{depois} Fale com a secretaria.") == (
        f"Contato: {M}{depois} Fale com a secretaria.", um_email())


def test_o_email_com_a_arroba_trocada_no_comeco_do_texto_sai_inteiro():
    assert omitir(f"{trocado()} e {DA_CASA}.") == (f"{M} e {DA_CASA}.", um_email())


@pytest.mark.parametrize("texto", [
    "Contato: fulano.silva gmail.com.",
    "Contato: gmail.com.br.",
    "gmail.com é o domínio do provedor.",
    "Veja www.gmail.com e https://gmail.com/mail.",
    "https://www.GMAIL.COM.BR/ajuda",
    "O endereço antigo era xgmail.comunidade.",
    "O endereço antigo era xgmail.com2026.",
    "O endereço antigo era xgmail.com-br.",
    "Contato: " + email("fulano.silva", "provedor.com.br", ")a") + ".",
    "Contato: " + email("secretaria", "inf.ufpr.br", "#") + ".",
    "Contato: " + email("fulano.silva", "gmail.net", ")a") + ".",
    "Contato: " + email("fulano.silva", "uol.br", ")a") + ".",
], ids=["depois de branco", "so o dominio depois de rotulo", "no começo do texto", "depois de www e de https", "maiusculo",
        "letra colada depois de com", "digito depois de com", "hifen depois de com", "provedor fora da lista",
        "da universidade com o sinal trocado", "provedor sem com", "provedor com rotulo sozinho"])
def test_o_que_nao_tem_a_forma_do_provedor_fica(texto):
    fica(texto)


# Do que vem antes do nome do provedor sem branco nenhum, saem os 64 últimos caracteres, e não mais.
@pytest.mark.parametrize("branco", ["\n", "\u00a0", "\t"], ids=["quebra de linha", "espaco sem quebra", "tabulacao"])
def test_todo_branco_encerra_o_trecho_do_provedor_e_nao_so_o_espaco(branco):
    # A camada de texto do PDF separa as palavras com qualquer um deles.
    assert omitir(f"Secretaria{branco}{trocado()} aberta.") == (f"Secretaria{branco}{M} aberta.", um_email())
    sozinho = f"Endereço no{branco}gmail.com ou no balcão."
    assert omitir(sozinho) == (sozinho, {"cpf": 0, "siape": 0, "email": 0})


@pytest.mark.parametrize("quantos, ficam", [(64, 0), (65, 1), (100, 36)], ids=["64", "65", "100"])
def test_do_trecho_sem_branco_antes_do_provedor_saem_no_maximo_64_caracteres(quantos, ficam):
    endereco = "a" * quantos + "gmail.com"
    assert omitir(f"Contato: {endereco}.") == (f"Contato: {'a' * ficam}{M}.", um_email())


@pytest.mark.parametrize("sinal", ["@", "&"])
def test_o_email_com_sinal_num_provedor_da_lista_conta_uma_vez_e_o_rotulo_colado_fica(sinal):
    endereco = "fulano.silva" + sinal + "gmail.com.br"
    assert omitir(f"E-mail:{endereco}; {endereco}.") == (f"E-mail:{M}; {M}.", {"cpf": 0, "siape": 0, "email": 2})


def test_o_trecho_do_provedor_para_no_email_com_sinal_que_ja_saiu_e_o_rotulo_de_antes_fica():
    # Dois endereços colados, um de cada forma: são duas trocas, e a marca é uma só, porque os trechos se encostam.
    dois = email() + ";" + trocado(local="beltrano", rotulo=".br")
    assert omitir(f"E-mail:{dois}, ou na secretaria.") == (
        f"E-mail:{M}, ou na secretaria.", {"cpf": 0, "siape": 0, "email": 2})


def test_o_que_sai_do_detector_nao_tem_mais_email_com_a_arroba_trocada_que_ele_ache():
    saiu, _ = omitir(f"Contato: E-mail:{trocado('uol', '#', 'beltrano', '.br')} e {'a' * 65}gmail.com.")
    assert saiu == f"Contato: {M} e a{M}."
    assert omitir(saiu) == (saiu, {"cpf": 0, "siape": 0, "email": 0})


def test_a_palavra_terminada_em_nome_de_provedor_colada_em_com_sai_porque_o_erro_e_para_o_lado_de_nao_publicar():
    # «aterra.Com»: falta o espaço depois do ponto, e o trecho parece terminar no domínio do provedor.
    assert omitir("O avião aterra.Com calma, todos saem.") == (f"O avião {M} calma, todos saem.", um_email())


@pytest.mark.parametrize("texto", [
    "a" * 200_000 + "gmail.com",
    "xgmail.com," * 18_182,
], ids=["sem branco ate o provedor", "provedor repetido e colado"])
def test_o_texto_comprido_com_a_forma_do_provedor_passa_em_menos_de_dois_segundos(texto):
    comeco = time.perf_counter()
    omitir(texto)
    assert time.perf_counter() - comeco < 2


@pytest.mark.parametrize("numero", [cpf(), pontuado(cpf()), "1234567"], ids=["cpf", "cpf pontuado", "siape"])
def test_o_numero_dentro_do_trecho_com_a_arroba_trocada_sai_junto_e_nao_conta(numero):
    endereco = trocado(local="joao." + numero)
    assert omitir(f"SIAPE e CPF no contato {endereco}.") == (f"SIAPE e CPF no contato {M}.", um_email())


def test_o_rotulo_alcanca_o_numero_que_vem_depois_de_um_email_com_a_arroba_trocada():
    assert omitir(f"CPF: {trocado(local='a', sinal='#')} {cpf_errado()}") == (
        f"CPF: {M} {M}", {"cpf": 1, "siape": 0, "email": 1})


def test_o_email_com_a_arroba_trocada_conta_no_trecho_pelo_tamanho_que_tem():
    # Do rótulo ao número são mais de 30 caracteres, a maior parte do endereço.
    comprido = trocado(local="fulano.silva.souza", rotulo=".br")
    assert omitir(f"CPF {comprido} {cpf_errado()}") == (f"CPF {M} {cpf_errado()}", um_email())
