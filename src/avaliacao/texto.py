"""Busca por texto (BM25) do recuperador `texto`.

`analisar(texto)` devolve os termos do texto como o índice de texto do Neo4j os veria com o analisador
`brazilian` do Lucene, aproximado: minúsculas, sem acento, só letras e números, sem palavra vazia do
português e com o radical Snowball português (`snowballstemmer`). O radical se tira antes de tirar o acento,
porque o Snowball português conta com os acentos para achar o sufixo.

`BM25(trechos, k1=1.2, b=0.75)` indexa os textos (`{id: texto}`, ou uma lista de pares) e
`buscar(pergunta, n)` devolve os `n` primeiros `(id, score)`, do maior score para o menor, empate pelo id.
O idf é o do Lucene: `log(1 + (N - df + 0,5) / (df + 0,5))`.
"""

from __future__ import annotations

import math
import re
import unicodedata
from collections import Counter, defaultdict
from collections.abc import Iterable, Mapping
from functools import lru_cache

# Palavras vazias do português (a lista do `BrazilianAnalyzer` do Lucene, com as formas sem acento).
PALAVRAS_VAZIAS = frozenset("""
a ainda alem ambas ambos antes ao aonde aos apos aquele aqueles as assim com como contra contudo cada
cuja cujas cujo cujos da das de dela dele deles demais depois desde desta deste dispoe dispoem diversa
diversas diversos do dos durante e ela elas ele eles em entao entre essa essas esse esses esta estas este
estes ha isso isto ja la lhe lhes mais mas mediante menos mesma mesmas mesmo mesmos na nao nas nem nesse
neste nos o os ou outra outras outro outros pela pelas pelo pelos perante pois por porque portanto
proprio propios quais qual qualquer quando quanto que quem quer se seja sem sendo seu seus sob sobre sua
suas tal tambem teu teus toda todas todo todos tua tuas tudo um uma umas uns
""".split())

_TOKEN = re.compile(r"[0-9a-záàâãéêíóôõúüç]+")


def _sem_acento(palavra: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", palavra) if unicodedata.category(c) != "Mn")


@lru_cache(maxsize=1)
def _radical():
    import snowballstemmer

    return snowballstemmer.stemmer("portuguese")


@lru_cache(maxsize=200_000)
def _termo(palavra: str) -> str | None:
    limpa = _sem_acento(palavra)
    if limpa in PALAVRAS_VAZIAS:
        return None
    return _sem_acento(_radical().stemWord(palavra))


def analisar(texto: str) -> list[str]:
    """Os termos do texto, na ordem: minúsculas, sem palavra vazia, radical Snowball e sem acento."""
    termos = []
    for palavra in _TOKEN.findall(unicodedata.normalize("NFC", texto).casefold()):
        termo = _termo(palavra)
        if termo:
            termos.append(termo)
    return termos


class BM25:
    """Índice BM25 sobre os trechos; `buscar(pergunta, n)` devolve `[(id, score)]`."""

    def __init__(self, trechos: Mapping[str, str] | Iterable[tuple[str, str]], k1: float = 1.2,
                 b: float = 0.75) -> None:
        pares = list(trechos.items()) if isinstance(trechos, Mapping) else list(trechos)
        self.k1, self.b = k1, b
        self.ids = [i for i, _ in pares]
        self.comprimentos: list[int] = []
        self.postings: dict[str, list[tuple[int, int]]] = defaultdict(list)
        for j, (_, texto) in enumerate(pares):
            termos = analisar(texto)
            self.comprimentos.append(len(termos))
            for termo, freq in Counter(termos).items():
                self.postings[termo].append((j, freq))
        n = len(pares)
        self.media = (sum(self.comprimentos) / n) if n else 0.0
        self.idf = {t: math.log(1 + (n - len(p) + 0.5) / (len(p) + 0.5)) for t, p in self.postings.items()}

    def scores(self, pergunta: str) -> dict[int, float]:
        """Score de cada trecho que tem algum termo da pergunta (termo repetido na pergunta conta de novo)."""
        acumulado: dict[int, float] = defaultdict(float)
        for termo in analisar(pergunta):
            idf = self.idf.get(termo)
            if idf is None:
                continue
            for j, freq in self.postings[termo]:
                norma = self.k1 * (1 - self.b + self.b * self.comprimentos[j] / (self.media or 1))
                acumulado[j] += idf * freq * (self.k1 + 1) / (freq + norma)
        return acumulado

    def buscar(self, pergunta: str, n: int) -> list[tuple[str, float]]:
        """Os `n` trechos de maior score, empate pelo id; trecho sem termo da pergunta não volta."""
        achados = [(self.ids[j], s) for j, s in self.scores(pergunta).items()]
        achados.sort(key=lambda x: (-x[1], x[0]))
        return achados[:n]
