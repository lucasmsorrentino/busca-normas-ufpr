"""O detector de CPF, de matrícula SIAPE e de e-mail de fora da universidade: a montagem omite, a validação recusa.

Do número sai só o número: o rótulo e o resto da frase ficam. O hífen vale nas formas `-`, U+2010, U+2011 e U+2013.

É CPF:

- três dígitos, ponto, três dígitos, ponto, três dígitos, hífen e dois dígitos, com ou sem branco em volta do hífen, com
  quaisquer dígitos verificadores, mesmo com outro dígito colado antes ou depois;
- onze dígitos seguidos, sem outro dígito colado, com os dois verificadores certos e sem serem todos iguais;
- depois do rótulo `CPF` (em qualquer caixa, com ou sem ponto entre as letras), a até 30 caracteres que não são dígito,
  onze dígitos com ou sem ponto, hífen ou branco entre eles, com quaisquer verificadores. O número de processo
  (`23075.000000/2026-00`) não conta. Entre um dígito e o seguinte valem até três desses separadores, o que cobre o
  hífen com branco dos dois lados e mantém o tempo linear: com quatro ou mais, o número fica.

É SIAPE o número de 5 a 9 dígitos, com ou sem ponto entre eles, depois do rótulo `SIAPE` (em qualquer caixa), a até 30
caracteres que não são dígito. Entre o rótulo e o número pode haver quebra de linha. A marca conta como dígito: o rótulo
não alcança o número que vem depois de um que já saiu.

É e-mail de fora o endereço cujo domínio não é `ufpr.br` nem termina em `.ufpr.br`, em qualquer caixa: a parte local
(letras sem acento, dígitos e `. _ % + -`), o sinal `@` ou `&`, e o domínio, de rótulos de letras sem acento, dígitos e
hífen separados por ponto, com um ponto ao menos e o último rótulo só de letras, duas ou mais. O endereço sai inteiro.
Os e-mails se procuram antes dos números: o número na parte local sai junto com o endereço. Para o trecho entre rótulo e
número, o e-mail conta pelo tamanho que tem no texto e não encerra o trecho.

O erro é para o lado de não publicar: um número de onze dígitos que passe na conta dos verificadores sai, seja o que
for. Pela mesma razão, o endereço da universidade seguido, sem espaço, de um ponto e de uma palavra se lê como de fora.
O número de uma pessoa em outra forma, como o segundo de uma enumeração depois de um só rótulo, fica, e o e-mail escrito
com a arroba de outro jeito, também.
"""

import re

MARCA = "[omitido]"

_HIFEN = r"\-\u2010\u2011\u2013"
# Do rótulo ao número: até 30 caracteres que não são dígito. A marca fica onde havia um número, e encerra o trecho.
_ATE_O_NUMERO = rf"(?:(?!{re.escape(MARCA)})\D){{0,30}}"
# O número de processo tem os onze dígitos de um CPF antes da barra, e não é um.
_NAO_E_PROCESSO = rf"(?!\d{{5}}\.\d{{6}}/\d{{4}}[{_HIFEN}]\d{{2}})"


_LOCAL = r"[A-Za-z0-9._%+\-]"
# A parte local só começa onde não há caractere dela antes, o que mantém o tempo linear. O sinal e o domínio são olhados
# sem ser consumidos: o endereço colado no fim de outro também é achado.
_EMAIL = re.compile(
    rf"(?<!{_LOCAL}){_LOCAL}++(?=(?P<resto>[@&](?P<dominio>(?:[A-Za-z0-9\-]+\.)+[A-Za-z]{{2,}})))")
# Cobre o e-mail enquanto se procuram os números: um caractere que o Unicode reserva para não ser de texto nenhum.
_COBERTO = "\ufdd0"


def _da_universidade(dominio: str) -> bool:
    dominio = dominio.lower()
    return dominio == "ufpr.br" or dominio.endswith(".ufpr.br")


def _cobrir_emails(texto: str) -> tuple[str, int]:
    """O texto com cada e-mail de fora coberto, caractere a caractere, e quantos são.

    O comprimento não muda, e o trecho que vai do rótulo ao número continua com o tamanho que tinha.
    """
    pedacos, ate, quantos = [], 0, 0
    for achado in _EMAIL.finditer(texto):
        if not _da_universidade(achado["dominio"]):
            inicio, fim = achado.start(), achado.end("resto")
            pedacos += texto[ate:inicio], _COBERTO * (fim - max(inicio, ate))
            ate, quantos = fim, quantos + 1
    return "".join(pedacos) + texto[ate:], quantos


def _sempre(numero: str) -> bool:
    return True


def _verificadores_certos(numero: str) -> bool:
    """Diz se os onze dígitos não são todos iguais e se os dois últimos são os verificadores de CPF dos anteriores."""
    if len(set(numero)) == 1:  # passam na conta, e não são CPF de ninguém
        return False
    for posicao in (9, 10):
        soma = sum(int(digito) * peso for digito, peso in zip(numero, range(posicao + 1, 1, -1)))
        if int(numero[posicao]) != soma * 10 % 11 % 10:
            return False
    return True


# O tipo de cada forma, o padrão dela (o número, no grupo `numero`, fecha o achado) e o que o número ainda tem de passar.
# A ordem importa: o que tem pontuação ou rótulo sai antes de se procurarem onze dígitos soltos.
_REGRAS = (
    ("cpf", re.compile(rf"(?P<numero>\d{{3}}\.\d{{3}}\.\d{{3}}\s*[{_HIFEN}]\s*\d{{2}})"), _sempre),
    ("cpf", re.compile(rf"C\.?P\.?F{_ATE_O_NUMERO}{_NAO_E_PROCESSO}(?P<numero>\d(?:[.\s{_HIFEN}]{{0,3}}\d){{10}})(?!\d)",
                       re.IGNORECASE), _sempre),
    ("cpf", re.compile(r"(?<!\d)(?P<numero>\d{11})(?!\d)"), _verificadores_certos),
    ("siape", re.compile(rf"SIAPE{_ATE_O_NUMERO}(?P<numero>\d(?:\.?\d){{4,8}})(?!\.?\d)", re.IGNORECASE), _sempre),
)


def omitir(texto: str) -> tuple[str, dict[str, int]]:
    """O texto com cada CPF, SIAPE e e-mail de fora trocado por `MARCA`, e quantas trocas houve de cada tipo."""
    # O e-mail primeiro: se o número da parte local saísse antes, o resto do endereço ficaria.
    texto, emails = _cobrir_emails(texto)
    trocas = {"cpf": 0, "siape": 0, "email": emails}
    for tipo, padrao, vale in _REGRAS:

        def marcar(achado: re.Match, tipo: str = tipo, vale=vale) -> str:
            if not vale(achado["numero"]):
                return achado[0]
            trocas[tipo] += 1
            return achado[0][:achado.start("numero") - achado.start()] + MARCA

        texto = padrao.sub(marcar, texto)
    return re.sub(f"{_COBERTO}+", MARCA, texto), trocas
