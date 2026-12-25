"""A tarefa do estudo: quem é consulta, quem é relevante e em que metade cada consulta cai.

A tarefa não é gravada: ela se deriva do retrato, sempre do mesmo jeito. Os atos são os de `estudo.dados.ler_atos`, e
os textos, os de `estudo.dados.ler_textos`. A consulta de um ato é a ementa dele sem a anotação de situação, o
parêntese que a listagem acrescenta no fim («(Alterada pela Resolução ...)»), e nenhuma função usa a ementa com ela.

Nada aqui olha para o resultado de uma busca: nenhum método, modelo ou divisão em trechos decide quem é relevante,
quem entra na população ou em que metade cai.
"""

import hashlib
import random
import re
import unicodedata
from collections.abc import Iterable, Mapping

from estudo.dispositivo import sem_a_ementa

_LETRAS_E_NUMEROS = re.compile(r"[^\W_]+")
# O parêntese que fecha o texto, sem parêntese dentro, aberto por particípio seguido de «pelo», «pela», «pelos» ou
# «pelas», com um advérbio em «mente» no meio, se houver. O particípio pode ter hífen.
_ANOTACAO = re.compile(
    r"\(\s*(?:[^\W\d_]+-)*[^\W\d_]*(?:do|da|to|ta|so|sa)s?"
    r"\s+(?:[^\W\d_]+mente\s+)?pel[oa]s?\b"
    r"[^()]*\)[\s.;]*\Z",
    re.IGNORECASE)
# Os motivos de exclusão, na ordem em que valem: o ato excluído é contado só no primeiro que se aplica.
_MOTIVOS = ("individual", "sem_ementa", "ementa_curta", "sem_pdf", "ilegivel", "sem_texto")
_PALAVRAS_DA_CONSULTA = 5
_PARTES = ("dev", "teste")
_CONDICOES = ("inteiro", "dispositivo", "dispositivo_sem_ementa")


def normalizar_ementa(texto: str) -> str:
    """`texto` em minúsculas, sem acento, só com letras e números, separados por um espaço só."""
    sem_acento = "".join(
        c for c in unicodedata.normalize("NFD", texto.lower()) if unicodedata.category(c) != "Mn")
    return " ".join(_LETRAS_E_NUMEROS.findall(sem_acento))


def separar_anotacao(ementa: str) -> tuple[str, str]:
    """A ementa em duas partes, `(consulta, anotacao)`: sem a anotação de situação do fim, e o que saiu.

    A ementa vem composta (NFC), como o retrato a grava. `anotacao` é o fim da ementa como estava, da primeira
    anotação tirada até o último caractere, e fica vazia na ementa sem anotação, que volta igual.
    """
    consulta, corte = ementa, len(ementa)
    while achado := _ANOTACAO.search(consulta):
        corte = achado.start()
        consulta = ementa[:corte].rstrip()
    return consulta, ementa[corte:]


def _consulta(ato: Mapping) -> str:
    """A ementa do ato como consulta: sem a anotação de situação. É a única forma que este módulo usa."""
    return separar_anotacao(ato["ementa"])[0]


def _motivo(ato: Mapping) -> str | None:
    """Por que o ato fica fora da população, ou `None` se ele entra."""
    consulta = _consulta(ato)
    if ato["efeito"] == "individual":
        return "individual"
    if not consulta.strip():
        return "sem_ementa"
    if len(consulta.split()) < _PALAVRAS_DA_CONSULTA:
        return "ementa_curta"
    return None if ato["situacao"] == "ok" else ato["situacao"]


def populacao(atos: Iterable[Mapping]) -> tuple[list[Mapping], dict[str, int]]:
    """Os atos da população, na ordem em que vieram, e quantos ficaram de fora por cada motivo.

    Entra o ato com `situacao` `ok`, `efeito` `geral` e consulta de cinco palavras ou mais, contadas entre os
    espaços. Os outros são contados num motivo só, o primeiro que se aplica nesta ordem: `individual`,
    `sem_ementa`, `ementa_curta`, `sem_pdf`, `ilegivel`, `sem_texto`. Os seis motivos vêm sempre, com zero no que
    não aconteceu.
    """
    dentro, fora = [], dict.fromkeys(_MOTIVOS, 0)
    for ato in atos:
        if motivo := _motivo(ato):
            fora[motivo] += 1
        else:
            dentro.append(ato)
    return dentro, fora


def anotadas(atos: Iterable[Mapping]) -> int:
    """Quantos atos da população perderam uma anotação de situação."""
    return sum(1 for ato in populacao(atos)[0] if separar_anotacao(ato["ementa"])[1])


def relevantes(atos: Iterable[Mapping]) -> dict[str, set[str]]:
    """Para cada ato da população, pelo `id`, os atos dela com a mesma consulta normalizada, ele incluído."""
    grupos = {ato["id"]: normalizar_ementa(_consulta(ato)) for ato in populacao(atos)[0]}
    por_grupo: dict[str, set[str]] = {}
    for id_, grupo in grupos.items():
        por_grupo.setdefault(grupo, set()).add(id_)
    return {id_: set(por_grupo[grupo]) for id_, grupo in grupos.items()}


def particao(consulta: str) -> str:
    """A metade em que a consulta cai, `"dev"` ou `"teste"`: depende só da consulta normalizada.

    É a paridade dos 8 primeiros dígitos do `sha256` dela, em UTF-8: par é `dev`, ímpar é `teste`.
    """
    resumo = hashlib.sha256(normalizar_ementa(consulta).encode("utf-8")).hexdigest()
    return "teste" if int(resumo[:8], 16) % 2 else "dev"


def consultas(atos: Iterable[Mapping], parte: str) -> list[tuple[str, str, str]]:
    """As consultas de uma metade, `"dev"` ou `"teste"`, na ordem do `id`: `(consulta_id, consulta, grupo)`.

    A `consulta` é a que a busca recebe, sem normalizar. O `grupo` é a consulta normalizada: as consultas de um
    mesmo grupo não são independentes no intervalo.

    Outra `parte` levanta `ValueError`.
    """
    if parte not in _PARTES:
        raise ValueError(f"parte desconhecida: {parte!r}; valem {' e '.join(map(repr, _PARTES))}")
    achadas = []
    for ato in sorted(populacao(atos)[0], key=lambda ato: ato["id"]):
        consulta = _consulta(ato)
        if particao(consulta) == parte:
            achadas.append((ato["id"], consulta, normalizar_ementa(consulta)))
    return achadas


def _composto(texto: str) -> str:
    return unicodedata.normalize("NFC", texto)


def _documento(ato: Mapping, texto: str, condicao: str) -> str:
    if condicao == "inteiro":
        return texto
    dispositivo = texto[ato["inicio_dispositivo"]:]
    if condicao == "dispositivo":
        return dispositivo
    # Compostos os dois: o acento como caractere à parte sobraria depois de tirada a cópia.
    return sem_a_ementa(_composto(dispositivo), _composto(_consulta(ato)))


def documentos(atos: Iterable[Mapping], textos: Mapping[str, str], condicao: str) -> dict[str, str]:
    """O documento de cada ato da população, pelo `id`, das duas metades: a consulta procura entre todos.

    `textos` é o texto extraído de cada ato, pelo `id`. As condições:

    - `inteiro`: o texto como foi extraído;
    - `dispositivo`: do `inicio_dispositivo` do ato em diante;
    - `dispositivo_sem_ementa`: o dispositivo sem a cópia literal da consulta do ato, quando houver, composto
      (NFC).

    Outra condição levanta `ValueError`.
    """
    if condicao not in _CONDICOES:
        raise ValueError(f"condição desconhecida: {condicao!r}")
    return {ato["id"]: _documento(ato, textos[ato["id"]], condicao) for ato in populacao(atos)[0]}


def amostra_do_llm(consultas: Iterable, n: int = 300, semente: int = 2027) -> list:
    """`n` consultas sorteadas sem reposição, na ordem do sorteio. Com menos de `n`, vêm todas.

    A mesma lista, na mesma ordem, com a mesma semente dá a mesma amostra. A função não separa as metades: quem
    chama passa as consultas de uma só.
    """
    todas = list(consultas)
    return random.Random(semente).sample(todas, min(n, len(todas)))
