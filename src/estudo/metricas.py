"""Métricas por documento do estudo: o ato certo está entre os primeiros?

Um `ranking` é a lista de `(ato_id, pontuacao)` de uma consulta, do melhor para o pior. Vale a ordem da lista: a
pontuação não é relida nem reordenada aqui. `relevantes` é o conjunto dos `ato_id` que respondem à consulta.

O intervalo de 95% é o do projeto, `avaliacao.metricas.ic_bootstrap_pareado`: nenhum sorteio é feito aqui.
"""

from __future__ import annotations

from collections.abc import Collection, Mapping, Sequence
from math import comb

from avaliacao.metricas import ic_bootstrap_pareado


def acerto_em(ranking: Sequence[tuple[str, float]], relevantes: Collection[str], k: int) -> float:
    """1,0 se algum relevante está entre os `k` primeiros do `ranking`, senão 0,0 (o Recall@k do estudo)."""
    return 1.0 if rr_em(ranking, relevantes, k) else 0.0


def rr_em(ranking: Sequence[tuple[str, float]], relevantes: Collection[str], k: int) -> float:
    """1 sobre a posição (a partir de 1) do primeiro relevante, se ela não passa de `k`, senão 0,0."""
    for posicao, (ato_id, _) in enumerate(ranking[:k], start=1):
        if ato_id in relevantes:
            return 1.0 / posicao
    return 0.0


def por_consulta(
    rankings: Mapping[str, Sequence[tuple[str, float]]], relevantes: Mapping[str, Collection[str]]
) -> dict[str, dict[str, float]]:
    """`recall_1`, `recall_10` e `mrr_10` de cada consulta de `relevantes`, na ordem de `relevantes`.

    `rankings` e `relevantes` são indexados pelo identificador da consulta. A consulta sem candidato (ranking vazio
    ou ausente de `rankings`) vale 0,0 nas três e continua na saída, para não sumir da média. Ranking de consulta
    que não está em `relevantes` fica de fora.
    """
    saida = {}
    for consulta, certos in relevantes.items():
        ranking = rankings.get(consulta, [])
        saida[consulta] = {
            "recall_1": acerto_em(ranking, certos, 1),
            "recall_10": acerto_em(ranking, certos, 10),
            "mrr_10": rr_em(ranking, certos, 10),
        }
    return saida


def acaso(n_atos: int, n_relevantes: int, k: int) -> tuple[float, float]:
    """Valor esperado de `acerto_em` e de `rr_em`, nesta ordem, num sorteio uniforme sem reposição.

    O sorteio é o de uma ordem qualquer dos `n_atos` atos, `n_relevantes` deles relevantes. O valor é calculado, não
    sorteado. `k` maior que `n_atos` vale o mesmo que `n_atos`.
    """
    ordens = comb(n_atos, n_relevantes)
    # Em quantas escolhas das posições dos relevantes o primeiro deles cai em cada posição até `k`.
    primeiro_em = [comb(n_atos - posicao, n_relevantes - 1) for posicao in range(1, min(k, n_atos) + 1)]
    # Inteiro sobre inteiro: o acerto sai exatamente 1,0 quando `k` alcança todos os atos.
    acerto = sum(primeiro_em) / ordens
    rr = sum(vezes / ordens / posicao for posicao, vezes in enumerate(primeiro_em, start=1))
    return acerto, rr


def resumo(
    valores: Sequence[float], grupos: Sequence[object], reamostras: int = 10000, semente: int = 2027
) -> dict[str, object]:
    """`{"media", "intervalo"}` de uma métrica: a média dos `valores` e o intervalo de 95% dela, `(inferior, superior)`.

    `valores` é a métrica de cada consulta, e `grupos`, o grupo de cada uma, na mesma ordem: a reamostragem sorteia
    grupos inteiros.
    """
    # A média de uma métrica só é a diferença pareada dela para zero.
    zeros = [0.0] * len(valores)
    media, inferior, superior = ic_bootstrap_pareado(valores, zeros, grupos, reamostras=reamostras, semente=semente)
    return {"media": media, "intervalo": (inferior, superior)}


def comparar(
    a: Sequence[float],
    b: Sequence[float],
    grupos: Sequence[object],
    reamostras: int = 10000,
    semente: int = 2027,
) -> dict[str, object]:
    """`{"diferenca", "intervalo", "comprovado"}` de dois métodos medidos nas mesmas consultas.

    `a`, `b` e `grupos` têm um item por consulta, na mesma ordem. `diferenca` é a média de `a - b`, e `intervalo`,
    o de 95% dela, pareado por grupo. `comprovado` só é verdadeiro quando o intervalo inteiro fica acima de zero ou
    inteiro abaixo de zero.
    """
    diferenca, inferior, superior = ic_bootstrap_pareado(a, b, grupos, reamostras=reamostras, semente=semente)
    comprovado = inferior > 0 or superior < 0
    return {"diferenca": diferenca, "intervalo": (inferior, superior), "comprovado": comprovado}
