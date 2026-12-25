"""Fusão de rankings dos recuperadores `rrf` e `linear`.

- `rrf(rankings, k=60)`: soma de `1/(k + posição)` (posição a partir de 1) de cada id em cada ranking em que
  aparece; ordem do maior para o menor, empate pelo id (Cormack et al., 2009).
- `linear(scores_vetor, scores_texto, alfa)`: cada lista (`{id: score}`) normalizada por mínimo e máximo nos
  candidatos dela (todos iguais viram 1); o id ausente de uma lista vale 0 nela; score final
  `alfa * vetor + (1 - alfa) * texto`; ordem do maior para o menor, empate pelo id.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Mapping, Sequence


def rrf(rankings: Sequence[Sequence[str]], k: int = 60) -> list[str]:
    """Os ids de todos os rankings, fundidos pela soma de `1/(k + posição)`."""
    soma: dict[str, float] = defaultdict(float)
    for ranking in rankings:
        for posicao, i in enumerate(ranking, start=1):
            soma[i] += 1.0 / (k + posicao)
    return sorted(soma, key=lambda i: (-soma[i], i))


def _normalizar(scores: Mapping[str, float]) -> dict[str, float]:
    if not scores:
        return {}
    menor, maior = min(scores.values()), max(scores.values())
    if maior == menor:
        return {i: 1.0 for i in scores}
    return {i: (s - menor) / (maior - menor) for i, s in scores.items()}


def linear(scores_vetor: Mapping[str, float], scores_texto: Mapping[str, float], alfa: float) -> list[str]:
    """Os ids das duas listas pela soma ponderada dos scores normalizados."""
    v, t = _normalizar(scores_vetor), _normalizar(scores_texto)
    final = {i: alfa * v.get(i, 0.0) + (1 - alfa) * t.get(i, 0.0) for i in set(v) | set(t)}
    return sorted(final, key=lambda i: (-final[i], i))
