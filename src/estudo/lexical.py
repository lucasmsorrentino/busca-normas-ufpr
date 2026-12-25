"""Busca por palavras do estudo: TF-IDF por ato e BM25 nos trechos.

`documentos` é `{ato_id: texto}` e `consultas`, as triplas `(consulta_id, ementa, grupo)` da tarefa. O ranking é
`{consulta_id: [(ato_id, pontuacao), ...]}`, do melhor para o pior, com empate pelo `ato_id`, no máximo `n` atos por
consulta e sem ato de pontuação zero. A consulta que não casa com nada fica no ranking, com a lista vazia. Os dois métodos
usam o analisador `avaliacao.texto.analisar`, e nenhum parâmetro é ajustado.

- `rank_tfidf`: um vetor por ato, com o texto inteiro. O peso é `tf * (ln((1 + N) / (1 + df)) + 1)`, com norma 2; a
  consulta usa o mesmo idf, o termo dela que nenhum ato tem é ignorado, e a pontuação é o cosseno.
- `rank_bm25`: `avaliacao.texto.BM25`, com `k1 = 1,2` e `b = 0,75`, sobre os trechos de `trechos_dos_documentos` (com os
  pedaços curtos colados). A pontuação do ato é a do melhor trecho dele.
- `trechos_dos_documentos`: a divisão do projeto, `carga.dividir.dividir`, no modo `frases`, com o texto do ato como uma
  página. Devolve `(ato_id, ordem, texto)`, na ordem do `ato_id` e, no ato, na do texto, com `ordem` a partir de 0. Este é
  o único lugar do estudo que chama a divisão. `curtos="colar"` (o padrão) põe o pedaço curto no trecho vizinho, e nada
  fica de fora; `"descartar"` serve só para medir quanto essa outra regra deixaria de fora.
- `impressao_dos_trechos`: o `sha256` em hexadecimal de `ato_id`, `ordem` e `texto` de cada trecho, na ordem, em UTF-8,
  cada campo seguido do caractere nulo.
- `fora_dos_trechos`: a parcela dos caracteres dos documentos, fora os espaços, que não está em nenhum trecho, somados
  todos os atos. Só vale para trechos feitos sem sobreposição: com ela, o texto repetido seria contado duas vezes.
"""

from __future__ import annotations

import hashlib
from collections.abc import Mapping, Sequence

from sklearn.feature_extraction.text import TfidfVectorizer

from avaliacao.texto import BM25, analisar
from carga.dividir import dividir


def rank_tfidf(
    documentos: Mapping[str, str], consultas: Sequence[tuple[str, str, str]], n: int = 100
) -> dict[str, list[tuple[str, float]]]:
    atos = sorted(documentos)
    termos = [analisar(documentos[ato]) for ato in atos]
    if not any(termos):
        return {consulta: [] for consulta, _, _ in consultas}
    # Os termos já vêm analisados. Os padrões do vetorizador são a fórmula do estudo: idf suavizado e norma 2.
    vetorizador = TfidfVectorizer(analyzer=lambda prontos: prontos)
    pesos = vetorizador.fit_transform(termos)
    saida = {}
    for consulta, ementa, _ in consultas:
        # Os dois vetores têm norma 2: o produto é o cosseno. Uma consulta por vez não cria a matriz inteira.
        cossenos = pesos @ vetorizador.transform([analisar(ementa)]).toarray().ravel()
        saida[consulta] = _ranking(zip(atos, cossenos.tolist()), n)
    return saida


def trechos_dos_documentos(
    documentos: Mapping[str, str], max_chars: int = 300, sobreposicao: int = 0, curtos: str = "colar"
) -> list[tuple[str, int, str]]:
    return [
        (ato, ordem, trecho["texto"])
        for ato in sorted(documentos)
        for ordem, trecho in enumerate(dividir(
            [{"pagina": 1, "texto": documentos[ato]}],
            max_chars=max_chars, sobreposicao=sobreposicao, modo="frases", curtos=curtos,
        ))
    ]


def impressao_dos_trechos(trechos: Sequence[tuple[str, int, str]]) -> str:
    resumo = hashlib.sha256()
    for ato, ordem, texto in trechos:
        resumo.update(f"{ato}\0{ordem}\0{texto}\0".encode())
    return resumo.hexdigest()


def fora_dos_trechos(documentos: Mapping[str, str], trechos: Sequence[tuple[str, int, str]]) -> float:
    total = sum(map(_sem_espacos, documentos.values()))
    if not total:
        return 0.0
    # Sem sobreposição, os trechos são pedaços separados do texto: o que falta na soma deles ficou de fora.
    return (total - sum(_sem_espacos(texto) for _, _, texto in trechos)) / total


def rank_bm25(
    documentos: Mapping[str, str],
    consultas: Sequence[tuple[str, str, str]],
    n: int = 100,
    max_chars: int = 300,
    sobreposicao: int = 0,
) -> dict[str, list[tuple[str, float]]]:
    trechos = trechos_dos_documentos(documentos, max_chars=max_chars, sobreposicao=sobreposicao)
    indice = BM25(enumerate(texto for _, _, texto in trechos), k1=1.2, b=0.75)
    saida = {}
    for consulta, ementa, _ in consultas:
        melhores: dict[str, float] = {}
        for posicao, pontuacao in indice.scores(ementa).items():
            ato = trechos[posicao][0]
            melhores[ato] = max(pontuacao, melhores.get(ato, 0.0))
        saida[consulta] = _ranking(melhores.items(), n)
    return saida


def _ranking(pontuacoes, n: int) -> list[tuple[str, float]]:
    """Do melhor para o pior, empate pelo `ato_id`, no máximo `n` atos, sem ato de pontuação zero."""
    return sorted(((ato, ponto) for ato, ponto in pontuacoes if ponto > 0), key=lambda par: (-par[1], par[0]))[:n]


def _sem_espacos(texto: str) -> int:
    return len("".join(texto.split()))
