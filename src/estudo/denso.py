"""Busca por vetores do estudo: a rodada que grava o ranking denso e a leitura do que ela gravou.

    python -m estudo vetores --configuracao gemma300|e5_800 --condicao inteiro|dispositivo [--saida <pasta>] [--recorte N]

A rodada pede o modelo já baixado e, para não demorar, uma placa de vídeo. Ela acontece uma vez, e a análise só lê o cache.

- As configurações são as de `CONFIGURACOES`: o modelo, com os prefixos do registro de `carga.modelos`, e o tamanho e a
  sobreposição dos trechos. O título do ato vai no prefixo do trecho.
- Os trechos são os de `estudo.lexical.trechos_dos_documentos`, com o pedaço curto colado no vizinho: por isso um trecho
  pode passar do tamanho da configuração.
- As consultas são as de `estudo.tarefa.consultas`, das duas metades, e cada uma procura entre todos os atos da população.
- A pontuação de um ato é o maior cosseno entre a consulta e os trechos dele.

O cache são dois arquivos, `denso_<configuração>_<condição>.csv.gz` e a ficha `.json`, no formato de `estudo.dados`. A
ficha tem, além de `insumos` e `sha256_trechos`:

- `configuracao`, `condicao`, `modelo`, `prefixo_trecho`, `prefixo_pergunta` e `dimensoes` (as dos vetores que saíram);
- `divisao`: `modo`, `max_chars`, `sobreposicao` e `curtos`;
- `trechos` e `consultas` (quantos foram codificados) e `maior_trecho`, em caracteres, sem o prefixo;
- `data` (data e hora ISO) e `equipamento` (o nome da placa, ou `cpu`);
- `segundos`, o tempo de codificar os trechos e as consultas, sem o de abrir o modelo, e `segundos_consultas`, a parte
  das consultas;
- `recorte`, só na rodada com as N primeiras consultas, na ordem do `id`: o cache marcado não passa na validação.
"""

from __future__ import annotations

import argparse
import os
import sys
import time
from collections.abc import Callable, Sequence
from datetime import datetime
from functools import partial
from pathlib import Path
from typing import NamedTuple

import numpy as np

from carga.modelos import MODELOS, Modelo
from estudo.coleta import pasta_padrao as pasta_da_coleta
from estudo.dados import (
    MAXIMO_POR_CONSULTA,
    Ranking,
    gravar_json,
    gravar_ranking,
    insumos,
    ler_atos,
    ler_cache_denso,
    ler_textos,
    pasta_dos_dados,
)
from estudo.lexical import impressao_dos_trechos, trechos_dos_documentos
from estudo.tarefa import consultas, documentos


class Configuracao(NamedTuple):
    """O modelo, pelo nome no registro, e a divisão em trechos que vai com ele."""

    modelo: str
    max_chars: int
    sobreposicao: int


CONFIGURACOES = {
    "gemma300": Configuracao("google/embeddinggemma-300m", max_chars=300, sobreposicao=0),
    "e5_800": Configuracao("intfloat/multilingual-e5-large", max_chars=800, sobreposicao=150),
}
CONDICOES = ("inteiro", "dispositivo")
CURTOS = "colar"


class ModeloIndisponivel(RuntimeError):
    """O modelo não abriu do que está baixado neste computador."""


class Codificador(NamedTuple):
    """Um modelo já aberto: a função que dá um vetor por texto, na ordem, e o nome do equipamento em que ela roda."""

    codificar: Callable[[Sequence[str]], np.ndarray]
    equipamento: str


def abrir_modelo(modelo: Modelo) -> Codificador:
    """Abre o modelo, na placa se houver uma, só com o que já está baixado: a rede do Hugging Face fica desligada."""
    # A biblioteca lê as duas variáveis quando é importada.
    os.environ["HF_HUB_OFFLINE"] = os.environ["TRANSFORMERS_OFFLINE"] = "1"
    import torch
    from sentence_transformers import SentenceTransformer

    placa = torch.cuda.is_available()
    aberto = SentenceTransformer(modelo.nome, device="cuda" if placa else "cpu", local_files_only=True)
    if placa and modelo.meia_precisao:
        aberto.half()
    aberto.max_seq_length = modelo.max_tokens
    return Codificador(partial(aberto.encode, batch_size=32, show_progress_bar=True),
                       torch.cuda.get_device_name(0) if placa else "cpu")


def _unitarios(vetores: Sequence[Sequence[float]] | np.ndarray) -> np.ndarray:
    """Os vetores com norma 1, para o produto deles ser o cosseno."""
    matriz = np.asarray(vetores, dtype=np.float32)
    normas = np.linalg.norm(matriz, axis=1, keepdims=True)
    if not (np.isfinite(normas).all() and normas.all()):
        raise ValueError("o modelo devolveu vetor nulo ou com valor que não é número: a rodada não serve")
    return matriz / normas


def _ranking(atos_dos_trechos: Sequence[str], trechos: np.ndarray, ids: Sequence[str], perguntas: np.ndarray) -> Ranking:
    """Para cada consulta, os atos pelo maior cosseno entre ela e os trechos do ato."""
    # Os trechos de um ato são vizinhos, e os atos vêm na ordem do id: a ordenação estável desempata por ele.
    atos, inicios = np.unique(atos_dos_trechos, return_index=True)
    ranking = {}
    for consulta, pergunta in zip(ids, perguntas, strict=True):
        pontos = np.maximum.reduceat(trechos @ pergunta, inicios)
        primeiros = np.argsort(-pontos, kind="stable")[:MAXIMO_POR_CONSULTA]
        ranking[consulta] = [(str(atos[i]), float(pontos[i])) for i in primeiros]
    return ranking


def gerar(dados: Path, saida: Path, configuracao: str, condicao: str, *, recorte: int | None = None,
          abrir: Callable[[Modelo], Codificador] = abrir_modelo, relogio: Callable[[], float] = time.perf_counter,
          agora: Callable[[], datetime] = lambda: datetime.now().astimezone()) -> dict:
    """Codifica os trechos e as consultas do retrato em `dados`, grava o ranking e a ficha em `saida` e devolve a ficha.

    `abrir` carrega o modelo. Nada é gravado se a rodada não chega ao fim.
    """
    if configuracao not in CONFIGURACOES:
        raise ValueError(f"configuração desconhecida: {configuracao!r}; use uma de {', '.join(CONFIGURACOES)}")
    if condicao not in CONDICOES:
        raise ValueError(f"condição sem rodada de vetores: {condicao!r}; use uma de {', '.join(CONDICOES)}")
    if recorte is not None and recorte < 1:
        raise ValueError(f"o recorte precisa ser de 1 consulta ou mais: {recorte}")
    nome, max_chars, sobreposicao = CONFIGURACOES[configuracao]
    modelo = MODELOS[nome]

    usados, atos = insumos(dados), ler_atos(dados)
    titulos = {ato["id"]: ato["titulo"] for ato in atos}
    trechos = trechos_dos_documentos(
        documentos(atos, ler_textos(dados), condicao), max_chars=max_chars, sobreposicao=sobreposicao, curtos=CURTOS)
    # As duas metades juntas, na ordem do id.
    pedidas = sorted(consultas(atos, "dev") + consultas(atos, "teste"))[:recorte]
    if not (trechos and pedidas):
        raise ValueError("o retrato não tem trecho ou consulta para codificar")

    try:
        codificador = abrir(modelo)
    except OSError as erro:
        raise ModeloIndisponivel(f"o modelo {modelo.nome} não abriu, e esta rodada não baixa nada: confira se ele está "
                                 f"baixado neste computador. O erro foi: {erro}") from erro
    inicio = relogio()
    dos_trechos = codificador.codificar([modelo.trecho(titulos[ato], texto) for ato, _, texto in trechos])
    meio = relogio()
    das_consultas = codificador.codificar(
        [modelo.prefixo_pergunta.format(pergunta=ementa) for _, ementa, _ in pedidas])
    fim = relogio()

    vetores = _unitarios(dos_trechos)
    ranking = _ranking([ato for ato, _, _ in trechos], vetores, [id_ for id_, _, _ in pedidas],
                       _unitarios(das_consultas))
    ficha = {
        "configuracao": configuracao, "condicao": condicao,
        **modelo.no_manifesto(), "dimensoes": vetores.shape[1],
        "divisao": {"modo": "frases", "max_chars": max_chars, "sobreposicao": sobreposicao, "curtos": CURTOS},
        "trechos": len(trechos), "maior_trecho": max(len(texto) for _, _, texto in trechos), "consultas": len(pedidas),
        "data": agora().isoformat(timespec="seconds"),
        "segundos": round(fim - inicio, 3), "segundos_consultas": round(fim - meio, 3),
        "equipamento": codificador.equipamento,
        "insumos": usados, "sha256_trechos": impressao_dos_trechos(trechos),
    }
    if recorte is not None:
        ficha["recorte"] = recorte
    base = Path(saida) / f"denso_{configuracao}_{condicao}"
    gravar_ranking(base.with_suffix(".csv.gz"), ranking)
    gravar_json(base.with_suffix(".json"), ficha)
    return ficha


def rank_denso(pasta: Path, configuracao: str, condicao: str) -> Ranking:
    """O ranking gravado. `pasta` é a que tem os arquivos do cache, e não a do retrato."""
    return ler_cache_denso(pasta, configuracao, condicao)[0]


def impressao_do_cache(pasta: Path, configuracao: str, condicao: str) -> str:
    """O `sha256_trechos` da ficha, para comparar com o da divisão refeita. `pasta` é a dos arquivos do cache."""
    return ler_cache_denso(pasta, configuracao, condicao)[1]["sha256_trechos"]


def pasta_padrao() -> Path:
    """`<GRAPHRAG_DADOS>/estudo/rodadas/denso`, ao lado da pasta da coleta."""
    return pasta_da_coleta().parent / "rodadas" / "denso"


def main(argumentos: list[str]) -> int:
    """`python -m estudo vetores`: faz uma rodada, com o modelo deste computador. Sai com 1 se ela não terminar."""
    leitor = argparse.ArgumentParser(prog="python -m estudo vetores", description=__doc__.splitlines()[0])
    leitor.add_argument("--configuracao", required=True, choices=CONFIGURACOES)
    leitor.add_argument("--condicao", required=True, choices=CONDICOES)
    leitor.add_argument("--saida", type=Path, help="a pasta do cache (padrão: GRAPHRAG_DADOS/estudo/rodadas/denso)")
    leitor.add_argument("--recorte", type=int, metavar="N",
                        help="só as N primeiras consultas, para experimentar: o cache fica marcado e não é válido, e "
                             "toma o lugar do que houver na pasta com o mesmo nome")
    pedido = leitor.parse_args(argumentos)
    saida = pedido.saida or pasta_padrao()
    try:
        ficha = gerar(pasta_dos_dados(), saida, pedido.configuracao, pedido.condicao, recorte=pedido.recorte)
    except (ModeloIndisponivel, OSError, ValueError) as erro:
        print(f"vetores: {erro}", file=sys.stderr)
        return 1
    print(f"{ficha['trechos']} trechos e {ficha['consultas']} consultas em {ficha['segundos']} s "
          f"({ficha['equipamento']}): {saida}")
    return 0
