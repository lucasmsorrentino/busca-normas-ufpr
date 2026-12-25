"""Fusão dos rankings do estudo: a soma dos recíprocos (RRF) e a fusão aprendida numa tabela de pares.

Os rankings de entrada vêm num dicionário do nome de cada um para o ranking dele, e a ordem desse dicionário é a das
colunas. Este módulo não sabe em que metade uma consulta cai: quem chama treina só com as de desenvolvimento.

- `rank_rrf` funde os rankings por `avaliacao.fundir.rrf`, e a pontuação de cada ato é a soma de `1/(k + posição)`.
- `tabela_de_pares` faz uma linha por par de consulta e candidato. Os candidatos são a união dos `corte` primeiros de
  cada ranking, em ordem de `ato_id`. Consulta sem candidato nenhum não entra na tabela.
- `rotulos` marca com 1 o par cujo ato é relevante.
- `escolher_modelo` mede a grade por validação de cinco partes, sem separar as consultas de um mesmo grupo, e treina o
  vencedor na tabela inteira. A nota é a MRR@10 dos rankings de fora da parte: consulta sem relevante entre os
  candidatos vale 0 e fica na média. `notas` traz `nome`, `parametros` e `nota` de cada candidato, na ordem da grade.
- `rank_fusao` ordena pela probabilidade do modelo. A tabela precisa ter as mesmas colunas, na mesma ordem.

As colunas, para cada ranking de nome `<nome>`: `pont_<nome>`, `rpos_<nome>` (1 sobre a posição) e `fora_<nome>`.
Ausente é o ato que não está no ranking inteiro: o que só passa do corte guarda a pontuação e a posição que tem. Depois:

- `palavras_consulta`: as palavras da ementa, separadas por espaço;
- `log_caracteres_dispositivo`: logaritmo natural de 1 mais o número de caracteres do texto do candidato;
- `consulta_cita_conselho` e `conselho_bate`: a ementa cita um conselho, e o do candidato é um dos citados. A ementa
  cita um conselho quando a sigla dele aparece nela como palavra, em qualquer caixa, ou quando ela cita uma norma cujo
  órgão, pela chave de `grafo.normas`, é esse conselho. Por isso a sigla antiga de «37/97-CEP» conta como `CEPE`, e
  «CEP» fora do número de uma norma não conta. «CA» não conta em lugar nenhum, nem no número de uma norma: a chave de
  `grafo.normas` não a reconhece;
- `consulta_cita_norma` e `cita_mesma_norma`: a ementa cita uma norma, pelas citações de `grafo.normas`, e o texto do
  candidato cita a mesma;
- `ano_nao_anterior`: o ano do candidato não é anterior ao da norma citada, a mais recente se forem várias. Vale 1
  quando a ementa não cita norma e quando o candidato não tem ano.

Do candidato entram o texto, o conselho e o ano: a ementa dele nunca é lida.

A `importancia` é o coeficiente de cada coluna padronizada, na regressão logística, ou, nas árvores, a queda da
perda logarítmica na tabela de treino quando a coluna é embaralhada (importância por permutação).
"""

from __future__ import annotations

import math
import re
from collections.abc import Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass

import numpy as np
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.inspection import permutation_importance
from sklearn.linear_model import LogisticRegression
from sklearn.model_selection import GroupKFold
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from avaliacao.fundir import rrf
from estudo.dados import DOMINIOS, MAXIMO_POR_CONSULTA, Ranking
from estudo.metricas import por_consulta
from grafo.normas import Chave, citacoes

_CONSELHOS = tuple(sigla for sigla in DOMINIOS["conselho"] if sigla)
_SIGLA = re.compile(rf"\b(?:{'|'.join(_CONSELHOS)})\b", re.IGNORECASE)

SEMENTE = 2027
PARTES = 5
# A ordem da grade é a do desempate: a regressão antes, do C menor para o maior, e depois as árvores.
GRADE = [("regressao_logistica", {"C": c}) for c in (0.1, 1, 10)] + [
    ("arvores", {"learning_rate": taxa, "max_leaf_nodes": folhas}) for taxa in (0.05, 0.1) for folhas in (7, 15)]


@dataclass(frozen=True)
class Tabela:
    """Uma linha por par (consulta, ato candidato)."""

    X: np.ndarray
    colunas: list[str]
    pares: list[tuple[str, str]]
    grupos: list[str]


def rank_rrf(rankings_de_entrada: Mapping[str, Ranking], n: int = 100, k: int = 60) -> Ranking:
    """Os rankings de entrada fundidos pela soma dos recíprocos das posições."""
    fundido = {}
    for consulta in sorted(set().union(*rankings_de_entrada.values())):
        listas = [[ato_id for ato_id, _ in ranking.get(consulta, [])] for ranking in rankings_de_entrada.values()]
        # A ordem é a da fusão do projeto, que só devolve os ids: a soma é refeita na mesma ordem de parcelas.
        soma = dict.fromkeys(rrf(listas, k), 0.0)
        for lista in listas:
            for posicao, ato_id in enumerate(lista, start=1):
                soma[ato_id] += 1.0 / (k + posicao)
        fundido[consulta] = list(soma.items())[:n]
    return fundido


def _chaves(texto: str) -> set[Chave]:
    return {citacao.chave for citacao in citacoes(texto)}


def tabela_de_pares(
    consultas: Iterable[tuple[str, str, str]],
    rankings_de_entrada: Mapping[str, Ranking],
    atos: Iterable[Mapping],
    documentos: Mapping[str, str],
    corte: int = 20,
) -> Tabela:
    """A tabela dos pares de cada consulta com os candidatos dela."""
    por_id = {ato["id"]: ato for ato in atos}
    chaves_do_candidato: dict[str, set[Chave]] = {}
    colunas = [f"{medida}_{nome}" for nome in rankings_de_entrada for medida in ("pont", "rpos", "fora")] + [
        "palavras_consulta", "log_caracteres_dispositivo", "consulta_cita_conselho", "conselho_bate",
        "consulta_cita_norma", "cita_mesma_norma", "ano_nao_anterior"]
    linhas, pares, grupos = [], [], []
    for consulta, ementa, grupo in consultas:
        posicoes = [{ato_id: (posicao, pontuacao) for posicao, (ato_id, pontuacao) in enumerate(ranking.get(
            consulta, []), start=1)} for ranking in rankings_de_entrada.values()]
        candidatos = {ato_id for ranking in rankings_de_entrada.values()
                      for ato_id, _ in ranking.get(consulta, [])[:corte]}
        citadas = _chaves(ementa)
        # O órgão da norma citada é sempre um conselho, e a sigla antiga «CEP» já vem como «CEPE».
        conselhos = {sigla.upper() for sigla in _SIGLA.findall(ementa)} | {chave.orgao for chave in citadas}
        ano_citado = max((chave.ano for chave in citadas), default=None)
        for ato_id in sorted(candidatos):
            ato, texto = por_id[ato_id], documentos[ato_id]
            linha = []
            for achados in posicoes:
                posicao, pontuacao = achados.get(ato_id, (0, 0.0))
                linha += [pontuacao, 1 / posicao if posicao else 0.0, not posicao]
            if citadas and ato_id not in chaves_do_candidato:
                chaves_do_candidato[ato_id] = _chaves(texto)
            linha += [
                len(ementa.split()),
                math.log1p(len(texto)),
                bool(conselhos),
                ato["conselho"] in conselhos,
                bool(citadas),
                bool(citadas) and bool(citadas & chaves_do_candidato[ato_id]),
                ano_citado is None or ato["ano"] is None or ato["ano"] >= ano_citado,
            ]
            linhas.append(linha)
            pares.append((consulta, ato_id))
            grupos.append(grupo)
    return Tabela(np.array(linhas, dtype=float).reshape(len(linhas), len(colunas)), colunas, pares, grupos)


def rotulos(tabela: Tabela, relevantes: Mapping[str, Collection[str]]) -> Sequence[int]:
    """1 para o par cujo ato é relevante para a consulta, 0 para os outros."""
    return np.array([int(ato_id in relevantes[consulta]) for consulta, ato_id in tabela.pares], dtype=int)


@dataclass(frozen=True)
class Escolha:
    """O modelo que ganhou a validação, treinado na tabela inteira, e o que a validação mediu."""

    modelo: object
    nome: str
    parametros: dict[str, float]
    notas: list[dict]
    nota: float
    rankings_de_fora: Ranking
    importancia: dict[str, float]


def _modelo(nome: str, parametros: Mapping[str, float]):
    if nome == "arvores":
        return HistGradientBoostingClassifier(random_state=SEMENTE, **parametros)
    return make_pipeline(StandardScaler(), LogisticRegression(max_iter=1000, random_state=SEMENTE, **parametros))


def _ordenar(pares: Sequence[tuple[str, str]], probabilidades: np.ndarray, n: int) -> Ranking:
    """Os candidatos de cada consulta, da maior probabilidade para a menor, empate pelo `ato_id`."""
    ranking: Ranking = {}
    for (consulta, ato_id), probabilidade in zip(pares, probabilidades.tolist(), strict=True):
        ranking.setdefault(consulta, []).append((ato_id, probabilidade))
    return {consulta: sorted(lista, key=lambda par: (-par[1], par[0]))[:n] for consulta, lista in ranking.items()}


def escolher_modelo(tabela: Tabela, rotulos: Sequence[int]) -> Escolha:
    """O modelo da grade com a maior MRR@10 de fora da parte."""
    quantos = len(set(tabela.grupos))
    if quantos < PARTES:
        raise ValueError(f"a validação precisa de cinco grupos de ementa ou mais na tabela, e há {quantos}")
    y = np.asarray(rotulos)
    partes = list(GroupKFold(n_splits=PARTES).split(tabela.X, y, tabela.grupos))
    relevantes: dict[str, set[str]] = {}
    for (consulta, ato_id), rotulo in zip(tabela.pares, y, strict=True):
        certos = relevantes.setdefault(consulta, set())
        if rotulo:
            certos.add(ato_id)
    notas, rankings = [], []
    for nome, parametros in GRADE:
        fora = np.empty(len(y))
        for treino, validacao in partes:
            modelo = _modelo(nome, parametros).fit(tabela.X[treino], y[treino])
            fora[validacao] = modelo.predict_proba(tabela.X[validacao])[:, 1]
        ranking = _ordenar(tabela.pares, fora, MAXIMO_POR_CONSULTA)
        medidas = por_consulta(ranking, relevantes).values()
        notas.append({"nome": nome, "parametros": dict(parametros),
                      "nota": math.fsum(medida["mrr_10"] for medida in medidas) / len(relevantes)})
        rankings.append(ranking)
    # Médias iguais somadas de parcelas diferentes podem diferir na última casa: o empate é até a décima segunda.
    melhor = max(range(len(GRADE)), key=lambda i: round(notas[i]["nota"], 12))
    nome, parametros = GRADE[melhor]
    modelo = _modelo(nome, parametros).fit(tabela.X, y)
    if nome == "arvores":
        pesos = permutation_importance(
            modelo, tabela.X, y, scoring="neg_log_loss", random_state=SEMENTE).importances_mean
    else:
        pesos = modelo[-1].coef_[0]
    return Escolha(modelo, nome, dict(parametros), notas, notas[melhor]["nota"], rankings[melhor],
                   dict(zip(tabela.colunas, pesos.tolist(), strict=True)))


def rank_fusao(escolha: Escolha, tabela: Tabela, n: int = 100) -> Ranking:
    """Os candidatos de cada consulta pela probabilidade do modelo."""
    if tabela.colunas != list(escolha.importancia):
        raise ValueError("as colunas da tabela não são as que o modelo aprendeu, na mesma ordem")
    return _ordenar(tabela.pares, escolha.modelo.predict_proba(tabela.X)[:, 1], n)
