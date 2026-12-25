"""Chave da norma: as citações no texto, a chave de um documento pelo título, o índice dos documentos
dos conselhos por chave e a chave do nó escrita e lida de volta.

Uma citação nomeia uma resolução ou instrução normativa por tipo, número (com sufixo opcional de
letra), ano e órgão, nesta ordem: «Resolução nº 37/97-CEPE», «Res. 37/97-CEPE», «IN nº 01/12-CEPE»,
«Resolução nº 97-A/15-CEPE», «Res. 25A/16-CEPE». Não mudam a chave: a caixa, o acento (com, sem ou
decomposto), a grafia do «nº» (nº, n.º, n°, no, n. ou nenhuma), o hífen entre o número e a letra do
sufixo, espaços e quebras de linha, o plural do tipo («Resoluções nº 25/11-CEPE») e o traço entre o
ano e o órgão (hífen, meia-risca, travessão ou nenhum). Ano com dois dígitos vira quatro: de 50 a 99
é 19xx, de 00 a 49 é 20xx. «CEP», nome antigo do conselho, é o órgão «CEPE». Chaves que diferem só no
sufixo são normas diferentes (50/11 e 50-A/11 coexistem na base).

Em uma enumeração, um número/ano precedido só de vírgula, «e», «ou» ou «nº» (com espaços e variantes
de «nº») herda o tipo da citação anterior («Resoluções nº 12/25-CEPE e 13/25-CEPE», «Resolução nº
12/25-CEPE, nº 14/25-CEPE»). Elemento sem órgão herda o órgão do primeiro elemento seguinte da mesma
enumeração que o tem («Resoluções nº 12/09, 14/09 e 20/10-CEPE» dá três chaves do CEPE). Qualquer
outra palavra entre os elementos encerra a enumeração.

Não é citação, e por isso não vira chave:

- sem órgão («Resolução nº 12/17», ou enumeração sem órgão em nenhum elemento seguinte) ou com órgão
  que não é dos conselhos («IN 01/14-PROGRAD»);
- lei, decreto, portaria e parecer.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Iterable
from functools import cache
from typing import NamedTuple

# Uma citação abre com tipo, número (com sufixo opcional de letra), ano e órgão opcional (que pode vir
# em elemento seguinte de uma enumeração). O texto é comparado sem acento, então o tipo vale com e sem.
# Entre o tipo e o número, nos títulos, pode entrar traço: «Instrução Normativa – 01/03-CEPE».
_MARCA = r"n(?:[\s.]*[º°]\.?|[\s.]*o(?:\.|\b)|\.|\b)"  # nº, n.º, n°, no, n.
_ENTRE = rf"(?:[\s.–—-]|{_MARCA})*"
_NUM_ANO_ORGAO = (
    r"(?P<numero>\d{1,4})(?:(?:\s*[-–—]\s*|)(?P<sufixo>[a-z]))?"
    r"\s*/\s*(?P<ano>\d{4}|\d{2})(?!\d)(?!\s*/)"
    r"(?:\s*[-–—]?\s*(?P<orgao>cepe|cep|coun|coplad|concur)(?!\w))?"
)
_INICIO_CITACAO = re.compile(
    rf"(?<!\w)(?:(?P<resolucao>resoluc(?:ao|oes)|res)|(?P<instrucao>instruc(?:ao|oes)\s+normativas?|in))(?!\w)"
    rf"{_ENTRE}{_NUM_ANO_ORGAO}",
    re.IGNORECASE,
)
_SEP_ENUM = (
    rf"(?:\s*,\s*(?:(?:e|ou)\b\s*)?(?:{_MARCA}\s*)?"
    rf"|\s+(?:e|ou)\b\s+(?:{_MARCA}\s*)?"
    rf"|\s+{_MARCA}\s*)"
)
_CONTINUACAO = re.compile(
    rf"{_SEP_ENUM}(?P<elemento>{_NUM_ANO_ORGAO})",
    re.IGNORECASE,
)


class Chave(NamedTuple):
    """Tipo, número, ano, órgão e sufixo opcional de uma resolução ou instrução normativa.

    `tipo` é "resolucao" ou "instrucao_normativa"; `numero` é inteiro; `ano` tem 4 dígitos; `orgao` é
    "CEPE", "COUN", "COPLAD" ou "CONCUR"; `sufixo` é a letra maiúscula que segue o número ou "" quando
    não há letra. O padrão vazio mantém válida a construção com quatro campos. É o que liga a citação
    no texto ao documento dos conselhos.
    """

    tipo: str
    numero: int
    ano: int
    orgao: str
    sufixo: str = ""


class Citacao(NamedTuple):
    """Menção a uma norma no texto: a chave, o intervalo `[ini, fim)` em que ela está e o literal."""

    chave: Chave
    ini: int
    fim: int
    literal: str


@cache
def _letra_base(caractere: str) -> str:
    """A letra sem acento de um caractere precomposto; '' para marca combinante; o próprio nos demais."""
    if unicodedata.combining(caractere):
        return ""
    partes = unicodedata.normalize("NFD", caractere)
    return partes[0] if any(unicodedata.combining(p) for p in partes[1:]) else caractere


def _sem_acento(texto: str) -> tuple[str, list[int]]:
    """O texto com cada letra acentuada trocada pela letra base, e a posição no texto de cada letra da
    cópia. As marcas combinantes somem da cópia, por isso as posições passam por esse mapa."""
    bases = [_letra_base(c) for c in texto]
    return "".join(filter(None, bases)), [i for i, base in enumerate(bases) if base]


def _ano(ano: str) -> int:
    """Ano com 2 dígitos vira de 4; com 4, fica como está."""
    if len(ano) == 2:
        return int(ano) + (1900 if int(ano) >= 50 else 2000)
    return int(ano)


def _normalizar_orgao(orgao: str | None) -> str | None:
    if not orgao:
        return None
    orgao = orgao.upper()
    return "CEPE" if orgao == "CEP" else orgao


def _extrair_elemento(
    achado: re.Match[str], start: int, end: int
) -> tuple[int, int, int, str, int, str | None]:
    return (
        start,
        end,
        int(achado.group("numero")),
        (achado.group("sufixo") or "").upper(),
        _ano(achado.group("ano")),
        _normalizar_orgao(achado.group("orgao")),
    )


def citacoes(texto: str) -> list[Citacao]:
    """Todas as citações do texto, na ordem em que aparecem, uma por ocorrência.

    `ini` e `fim` são posições no texto recebido, sem normalizar: `texto[ini:fim]` é o `literal`, com o
    acento e a caixa do texto. No primeiro elemento vai do tipo ao órgão (ou ao ano, quando o órgão vem
    num elemento seguinte da enumeração); nos elementos seguintes da enumeração, vai do número ao órgão
    (ou ao ano).
    """
    dobrado, posicoes = _sem_acento(texto)
    achadas: list[Citacao] = []
    pos = 0
    while (inicio := _INICIO_CITACAO.search(dobrado, pos)) is not None:
        tipo = "resolucao" if inicio.group("resolucao") else "instrucao_normativa"
        elementos = [_extrair_elemento(inicio, inicio.start(), inicio.end())]
        pos = inicio.end()
        fim_anterior = posicoes[pos - 1] + 1
        while (prox := _CONTINUACAO.match(dobrado, pos)) is not None:
            elem_ini_dob = prox.start("elemento")
            elem_ini = posicoes[elem_ini_dob]
            if texto[fim_anterior:elem_ini] != dobrado[pos:elem_ini_dob]:
                break
            elem_fim_dob = prox.end("elemento")
            elementos.append(_extrair_elemento(prox, elem_ini_dob, elem_fim_dob))
            pos = elem_fim_dob
            fim_anterior = posicoes[pos - 1] + 1

        orgao_seguinte: str | None = None
        resolvidos: list[Citacao] = []
        for start, end, numero, sufixo, ano, orgao in reversed(elementos):
            if orgao is not None:
                orgao_seguinte = orgao
            elif orgao_seguinte is not None:
                orgao = orgao_seguinte
            if orgao is not None:
                ini = posicoes[start]
                fim = posicoes[end - 1] + 1
                chave = Chave(tipo, numero, ano, orgao, sufixo)
                resolvidos.append(Citacao(chave, ini, fim, texto[ini:fim]))
        achadas.extend(reversed(resolvidos))
    return achadas


def chave_do_titulo(titulo: str) -> Chave | None:
    """A chave do documento dos conselhos cujo título abre com a citação da norma dele.

    O título pode continuar depois da citação, e um traço pode vir entre o tipo e o número.
    Devolve `None` quando o título não abre com uma citação: parecer, regimento, portaria, ad
    referendum, moção, título sem número ou sem ano. Um título que só menciona outra norma (ad
    referendum que altera a Resolução nº 22/21-CEPE) é do documento que altera, não da resolução
    alterada.
    """
    achadas = citacoes(titulo.lstrip())
    if achadas and achadas[0].ini == 0:
        return achadas[0].chave
    return None


def chave_do_no(chave: Chave) -> str:
    """A chave da norma como o nó `Norma` a guarda: «resolucao 37 1997 CEPE», com a letra do sufixo
    no fim («resolucao 97 2015 CEPE A»). É a forma escrita que liga a carga à API."""
    campos = [chave.tipo, str(chave.numero), str(chave.ano), chave.orgao]
    if chave.sufixo:
        campos.append(chave.sufixo)
    return " ".join(campos)


def chave_do_texto(texto: str) -> Chave | None:
    """A chave que o nó `Norma` guarda («resolucao 97 2015 CEPE A») de volta como `Chave`.

    Devolve `None` quando o texto não é a forma escrita: 3 ou 6 campos, ou número ou ano que não é
    inteiro.
    """
    campos = texto.split()
    if len(campos) not in (4, 5) or not (campos[1].isdecimal() and campos[2].isdecimal()):
        return None
    return Chave(campos[0], int(campos[1]), int(campos[2]), campos[3], campos[4] if len(campos) == 5 else "")


def indice_de_normas(documentos: Iterable[dict]) -> dict[Chave, list[str]]:
    """Dos documentos da base conselho, a chave de cada um para os ids dos que a têm.

    Cada item é uma linha de `documentos.jsonl` (usa `id` e `titulo`). Os ids de uma chave ficam na
    ordem de entrada, e pode haver mais de um (cópia, retificação). Documento cujo título não tem
    chave não entra.
    """
    indice: dict[Chave, list[str]] = {}
    for documento in documentos:
        chave = chave_do_titulo(documento["titulo"])
        if chave is not None:
            indice.setdefault(chave, []).append(documento["id"])
    return indice
