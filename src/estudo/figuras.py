"""As figuras do estudo, desenhadas só a partir de `resultados.json`.

`python -m estudo figuras` grava cada figura em PNG e, ao lado, num `.txt`, a descrição dela numa frase, que serve de
texto alternativo. O que cada uma lê:

- `escada`: `metodos`, na condição `dispositivo`, com o intervalo de cada MRR@10; o `acaso` é uma linha;
- `troca`: `metodos` dos dois vetores, em cada condição de documento;
- `vazamento`: `metodos` de quem foi medido em mais de uma condição de documento;
- `cortes`: `cortes`, por conselho, década, verbo e OCR, com o `bm25`, o `rrf` e a `fusao`;
- `custo`: a MRR@10 no dispositivo e `custos.segundos_por_consulta`;
- `populacao`: `dados.decada`, um objeto por década com a contagem de cada `situacao`.

Em `nao_medidos`, o `o_que` que é o nome de um método, com ou sem « na condição <nome>», tira o método (ou só aquela
condição dele) das figuras, e a legenda diz o que saiu. Os outros itens são os das hipóteses, e não mudam figura. A forma
dos resultados é a de `estudo.dados.validar_resultados`: o que não passa ali é erro, e nenhuma figura sai.

Os mesmos resultados dão os mesmos arquivos, byte a byte, na mesma máquina e no mesmo ambiente.
"""

import argparse
import io
import json
import math
import sys
import textwrap
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

import matplotlib
import matplotlib.style
from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib.figure import Figure
from matplotlib.ticker import FuncFormatter, NullFormatter

from estudo.dados import DOMINIOS, HIPOTESES, ler_nao_medido, validar_resultados

# Cada método na ordem da escada, com o nome que se lê na figura, a cor e a marca. A cor e a marca são do método em
# toda figura, apareçam os outros ou não.
METODOS = {
    "acaso": ("Ao acaso", "#666666", "x"),
    "tfidf": ("TF-IDF", "#8a8a8a", "o"),
    "bm25": ("BM25", "#257de0", "s"),
    "vetor_gemma300": ("Vetor Gemma, trechos de 300", "#f47230", "^"),
    "vetor_e5_800": ("Vetor E5, trechos de 800", "#00b894", "v"),
    "rrf": ("Fusão RRF", "#f2a600", "D"),
    "fusao": ("Fusão aprendida", "#ee7fac", "P"),
    "llm_sonnet": ("Reordenamento (Sonnet)", "#008a17", "*"),
    "llm_local": ("Reordenamento (LLM local)", "#6a4ce2", "X"),
}
CONDICOES = {
    "inteiro": "Texto inteiro", "dispositivo": "Dispositivo", "dispositivo_sem_ementa": "Dispositivo sem a ementa"}
CORES_DAS_CONDICOES = ("#257de0", "#f47230", "#00b894")
VETORES = ("vetor_gemma300", "vetor_e5_800")
METODOS_DOS_CORTES = ("bm25", "rrf", "fusao")
# As cores e as marcas dos três métodos dos cortes: as três primeiras da paleta, que se distinguem em qualquer par.
MARCAS_DOS_CORTES = (("#257de0", "o"), ("#f47230", "s"), ("#00b894", "D"))
GRUPOS_DOS_CORTES = {
    "conselho": "Por conselho", "decada": "Por década", "verbo": "Pelo primeiro verbo da ementa",
    "ocr": "Com e sem OCR"}
NOMES_DOS_GRUPOS = {"conselho": "conselho", "decada": "década", "verbo": "primeiro verbo da ementa", "ocr": "uso de OCR"}
NOMES_DOS_CORTES = {"": "sem conselho", "com": "com OCR", "sem": "sem OCR"}
SITUACOES = {"ok": "com texto", "sem_pdf": "sem PDF", "sem_texto": "sem texto", "ilegivel": "ilegíveis"}
CORES_DAS_SITUACOES = ("#257de0", "#f47230", "#00b894", "#f2a600")
DPI = 100


@dataclass(frozen=True)
class Medida:
    valor: float
    inferior: float
    superior: float
    n: int


@dataclass(frozen=True)
class Dados:
    """O que as figuras leem dos resultados, já conferido e sem o que está em `nao_medidos`."""

    medidas: dict[str, dict[str, Medida]]
    fora: list[tuple[str, str | None, str]]  # o método, a condição (ou nenhuma: todas) e o motivo
    cortes: dict[str, dict[str, tuple[int, dict[str, float]]]]
    segundos: dict[str, float]
    decadas: dict[str, dict[str, int]]


@dataclass(frozen=True)
class Desenho:
    figura: Figure
    descricao: str


# -- leitura -------------------------------------------------------------------------------------------------------
def _objeto(valor: object, onde: str) -> dict:
    if not isinstance(valor, dict):
        raise ValueError(f"{onde} não é um objeto")
    return valor


def _campo(objeto: object, chave: str, onde: str):
    if chave not in _objeto(objeto, onde):
        raise ValueError(f"{onde}: falta a chave {chave}")
    return objeto[chave]


def _numero(valor: object, onde: str, maximo: float = math.inf) -> float:
    """Um número finito, de zero até `maximo`."""
    if (isinstance(valor, bool) or not isinstance(valor, (int, float)) or not math.isfinite(valor)
            or not 0 <= valor <= maximo):
        limite = "" if math.isinf(maximo) else f" a {maximo}"
        raise ValueError(f"{onde}: esperava um número de 0{limite}, veio {valor!r}")
    return float(valor)


def _contagem(valor: object, onde: str) -> int:
    if isinstance(valor, bool) or not isinstance(valor, int) or valor < 0:
        raise ValueError(f"{onde}: esperava uma contagem, veio {valor!r}")
    return valor


def _medida(condicao: dict, onde: str) -> Medida:
    metrica = condicao["mrr_10"]
    valor, inferior, superior = (_numero(numero, f"{onde}.mrr_10", 1)
                                 for numero in (metrica["valor"], *metrica["intervalo"]))
    return Medida(valor, inferior, superior, condicao["n"])


def _nao_medidos(itens: list[dict]) -> list[tuple[str, str | None, str]]:
    """Os métodos, e as condições deles, que não foram medidos. O que não é de método é hipótese, e não muda figura."""
    lidos = [(*ler_nao_medido(item["o_que"]), item["motivo"]) for item in itens]
    return [(nome, condicao, motivo) for nome, condicao, motivo in lidos if nome not in HIPOTESES]


def _ler(resultados: dict) -> Dados:
    """Confere e separa o que as figuras usam. Número fora do formato levanta `ValueError`, com o lugar dele."""
    if problemas := validar_resultados(resultados):
        raise ValueError("; ".join(problemas))
    fora = _nao_medidos(resultados["nao_medidos"])
    # Os cortes podem trazer número de método cortado. `metodos` não: a validação recusa.
    cortados = {metodo for metodo, condicao, _ in fora if _no_dispositivo(metodo, condicao)}
    medidas = {metodo: {condicao: _medida(medida, f"metodos.{metodo}.{condicao}")
                        for condicao, medida in condicoes.items()}
               for metodo, condicoes in resultados["metodos"].items()}

    cortes = {}
    for grupo, valores in resultados["cortes"].items():
        cortes[grupo] = {}
        for nome, corte in _objeto(valores, f"cortes.{grupo}").items():
            onde = f"cortes.{grupo}.{nome}"
            notas = {metodo: _numero(corte[metodo], f"{onde}.{metodo}", 1)
                     for metodo in METODOS_DOS_CORTES if metodo in _objeto(corte, onde)}
            cortes[grupo][nome] = (_contagem(_campo(corte, "n", onde), f"{onde}.n"),
                                   {metodo: nota for metodo, nota in notas.items() if metodo not in cortados})

    decadas = {decada: {situacao: contagens[situacao] for situacao in DOMINIOS["situacao"]}
               for decada, contagens in resultados["dados"]["decada"].items()}
    return Dados(medidas, fora, cortes, resultados["custos"]["segundos_por_consulta"], decadas)


# -- texto ---------------------------------------------------------------------------------------------------------
def _nome_simples(metodo: str) -> str:
    return METODOS[metodo][0]


def _nome(metodo: str) -> str:
    """O nome do método e, no TF-IDF, a marca de baseline."""
    return f"{_nome_simples(metodo)} (baseline)" if metodo == "tfidf" else _nome_simples(metodo)


def _em_ordem(metodos) -> list[str]:
    return sorted(metodos, key=list(METODOS).index)


def _lista(itens: list[str]) -> str:
    return f"{', '.join(itens[:-1])} e {itens[-1]}" if len(itens) > 1 else "".join(itens)


def _nota(valor: float) -> str:
    """A métrica com vírgula: duas casas, ou três quando é pequena demais para duas."""
    return f"{valor:.3f}".replace(".", ",") if 0 < valor < 0.1 else f"{valor:.2f}".replace(".", ",")


def _tempo(segundos: float) -> str:
    """Dois algarismos significativos, com vírgula e sem notação científica."""
    return f"{float(f'{segundos:.2g}'):.10f}".rstrip("0").rstrip(".").replace(".", ",")


def _deixados(dados: Dados, vale) -> list[str]:
    """Os nomes do que ficou de fora de uma figura, entre os não medidos que `vale(metodo, condicao)` aceita."""
    achados = {(metodo, condicao) for metodo, condicao, _ in dados.fora if vale(metodo, condicao)}
    nomes = []
    for metodo in _em_ordem({metodo for metodo, _ in achados}):
        nome = _nome_simples(metodo)
        if (metodo, None) in achados:
            nomes.append(nome)
            continue
        condicoes = sorted(condicao for m, condicao in achados if m == metodo)
        nomes.append(f"{nome} ({_lista([CONDICOES[c] for c in condicoes])})")
    return nomes


def _por_que(dados: Dados, frase: str, vale) -> str:
    """O motivo de uma figura não sair, com os motivos que os resultados dão."""
    motivos = [f"{metodo}: {motivo}" for metodo, condicao, motivo in dados.fora if vale(metodo, condicao)]
    return f"{frase} ({'; '.join(dict.fromkeys(motivos))})" if motivos else frase


def _no_dispositivo(metodo: str, condicao: str | None) -> bool:
    return condicao in (None, "dispositivo")


def _desenho(figura: Figure, frase: str, deixados: list[str], sem_tempo: list[str] = ()) -> Desenho:
    """Põe a legenda do que ficou de fora na figura e fecha a descrição numa frase só."""
    notas = []
    if deixados:
        notas.append(f"Fora desta figura (não medido): {_lista(deixados)}.")
        frase += f"; sem medir e fora da figura: {_lista(deixados)}"
    if sem_tempo:
        notas.append(f"Fora desta figura (sem tempo por consulta): {_lista(sem_tempo)}.")
        frase += f"; sem tempo por consulta e fora da figura: {_lista(sem_tempo)}"
    if notas:
        figura.supxlabel("\n".join(textwrap.fill(nota, 130) for nota in notas), x=0.01, ha="left", fontsize=8)
    return Desenho(figura, " ".join(f"{frase}.".split()))


def _figura(largura: int = 900, altura: int = 500) -> Figure:
    figura = Figure(figsize=(largura / DPI, altura / DPI), dpi=DPI, layout="constrained")
    FigureCanvasAgg(figura)
    return figura


# -- os eixos ------------------------------------------------------------------------------------------------------
def _marca_do_eixo(valor: float, posicao: int | None = None) -> str:
    return f"{valor:g}".replace(".", ",")


def _limpar(eixo, grade: str) -> None:
    """Grade discreta na direção em que se lê o número, sem as molduras de cima e da direita."""
    eixo.grid(axis=grade, color="#e5e5e5", linewidth=0.8)
    eixo.set_axisbelow(True)
    eixo.spines[["top", "right"]].set_visible(False)


def _eixo_da_metrica(eixo, qual: str) -> None:
    """A métrica sempre de 0 a 1, com vírgula."""
    ajustar, linha = (eixo.set_xlim, eixo.xaxis) if qual == "x" else (eixo.set_ylim, eixo.yaxis)
    ajustar(0, 1)
    linha.set_major_formatter(FuncFormatter(_marca_do_eixo))
    _limpar(eixo, qual)


def _eixo_do_tempo(eixo, tempos: list[float]) -> None:
    """Escala logarítmica entre as potências de dez que cercam os tempos, com uma folga para a marca não cortar.

    Só as potências de dez levam número: assim o eixo sempre tem ao menos dois, por mais juntos que os tempos estejam.
    """
    menor = math.floor(math.log10(min(tempos)))
    maior = max(math.ceil(math.log10(max(tempos))), menor + 1)
    eixo.set_xscale("log")
    eixo.set_xlim(10.0 ** menor * 0.7, 10.0 ** maior * 1.4)
    eixo.xaxis.set_major_formatter(FuncFormatter(_marca_do_eixo))
    eixo.xaxis.set_minor_formatter(NullFormatter())


# -- as figuras ----------------------------------------------------------------------------------------------------
def _no_dispositivo_medidos(dados: Dados) -> dict[str, Medida]:
    return {metodo: condicoes["dispositivo"] for metodo, condicoes in dados.medidas.items()
            if "dispositivo" in condicoes}


def _rotulo(metodo: str, medida: Medida, total: int) -> str:
    """O nome do método e, quando ele foi medido em menos consultas que os outros, em quantas."""
    return _nome(metodo) + (f" (em {medida.n} consultas)" if medida.n != total else "")


def _escada(dados: Dados) -> Desenho | str:
    medidos = _no_dispositivo_medidos(dados)
    degraus = sorted((m for m in medidos if m != "acaso"), key=lambda m: (medidos[m].valor, m))
    if not degraus:
        return _por_que(dados, "nenhum método foi medido no dispositivo", _no_dispositivo)
    total = max(medidos[m].n for m in degraus)
    figura = _figura()
    eixo = figura.subplots()
    barras = eixo.barh([_rotulo(m, medidos[m], total) for m in degraus], [medidos[m].valor for m in degraus],
                       color="#257de0")
    for posicao, (metodo, barra) in enumerate(zip(degraus, barras)):
        medida = medidos[metodo]
        if metodo == "tfidf":
            barra.set(facecolor="#c8c8c8", edgecolor="#555555", hatch="///")
        eixo.hlines(posicao, medida.inferior, medida.superior, color="#191919", linewidth=1.5, zorder=3)
        eixo.plot([medida.inferior, medida.superior], [posicao, posicao], "|", color="#191919", markersize=8, zorder=3)
        eixo.annotate(_nota(medida.valor), (max(medida.superior, medida.valor), posicao), xytext=(6, 0),
                      textcoords="offset points", va="center", fontsize=9)
    if "acaso" in medidos:
        acaso = medidos["acaso"].valor
        eixo.axvline(acaso, color="#666666", linestyle="--", linewidth=1.5,
                     label=f"{_nome('acaso')} ({_nota(acaso)})")
        figura.legend(loc="outside upper right")
    _eixo_da_metrica(eixo, "x")
    eixo.set_xlabel("MRR@10 no dispositivo, com intervalo de 95%")
    itens = [f"{_rotulo(m, medidos[m], total)} {_nota(medidos[m].valor)}" for m in reversed(degraus)]
    frase = f"MRR@10 de cada método no dispositivo, com intervalo de 95%, do maior para o menor: {'; '.join(itens)}"
    if "acaso" in medidos:
        frase += f"; com o acerto ao acaso {_nota(medidos['acaso'].valor)} marcado como linha"
    return _desenho(figura, frase, _deixados(dados, _no_dispositivo))


def _barras_agrupadas(eixo, grupos: list[str], series: list[tuple[str, str, list[Medida | None]]]) -> None:
    """Uma barra por série em cada grupo. A série sem medida num grupo deixa o lugar vazio."""
    largura = 0.8 / len(series)
    for indice, (nome, cor, medidas) in enumerate(series):
        deslocamento = (indice - (len(series) - 1) / 2) * largura
        pontos = [(posicao + deslocamento, medida) for posicao, medida in enumerate(medidas) if medida]
        eixo.bar([x for x, _ in pontos], [m.valor for _, m in pontos], largura, color=cor, label=nome,
                 edgecolor="white", linewidth=1.5)
    eixo.set_xticks(range(len(grupos)), grupos)
    eixo.set_ylabel("MRR@10")
    _eixo_da_metrica(eixo, "y")
    eixo.figure.legend(loc="outside upper center", ncols=len(series))


def _troca(dados: Dados) -> Desenho | str:
    def dos_vetores(metodo: str, condicao: str | None) -> bool:
        return metodo in VETORES

    vetores = [m for m in VETORES if dados.medidas.get(m)]
    if not vetores:
        return _por_que(dados, "nenhum dos dois vetores foi medido", dos_vetores)
    condicoes = [c for c in CONDICOES if any(c in dados.medidas[m] for m in vetores)]
    figura = _figura()
    _barras_agrupadas(figura.subplots(), [CONDICOES[c] for c in condicoes], [
        (_nome(m), METODOS[m][1], [dados.medidas[m].get(c) for c in condicoes]) for m in vetores])
    itens = [f"{CONDICOES[c]}: " + _lista([f"{_nome(m)} {_nota(dados.medidas[m][c].valor)}"
                                          for m in vetores if c in dados.medidas[m]]) for c in condicoes]
    frase = f"MRR@10 dos dois vetores em cada condição de documento: {'; '.join(itens)}"
    return _desenho(figura, frase, _deixados(dados, dos_vetores))


def _vazamento(dados: Dados) -> Desenho | str:
    def de_metodo(metodo: str, condicao: str | None) -> bool:
        return metodo != "acaso"

    metodos = [m for m in _em_ordem(dados.medidas)
               if m != "acaso" and len(set(dados.medidas[m]) & set(CONDICOES)) > 1]
    if not metodos:
        return _por_que(dados, "nenhum método foi medido em mais de uma condição de documento", de_metodo)
    condicoes = [c for c in CONDICOES if any(c in dados.medidas[m] for m in metodos)]
    figura = _figura()
    _barras_agrupadas(figura.subplots(), [textwrap.fill(_nome(m), 18) for m in metodos], [
        (CONDICOES[c], cor, [dados.medidas[m].get(c) for m in metodos])
        for c, cor in zip(CONDICOES, CORES_DAS_CONDICOES) if c in condicoes])
    itens = [f"{_nome(m)}: " + _lista([f"{_nota(dados.medidas[m][c].valor)} em {CONDICOES[c]}"
                                      for c in condicoes if c in dados.medidas[m]]) for m in metodos]
    frase = f"MRR@10 de cada método nas condições de documento: {'; '.join(itens)}"
    return _desenho(figura, frase, _deixados(dados, de_metodo))


def _ordem_dos_cortes(grupo: str, valores: dict) -> list[str]:
    """O verbo sai do mais comum para o menos, com «outros» no fim; os demais cortes, na ordem do nome."""
    if grupo == "verbo":
        return sorted(valores, key=lambda nome: (nome == "outros", -valores[nome][0], nome))
    return sorted(valores)


def _cortes(dados: Dados) -> Desenho | str:
    def dos_cortes(metodo: str, condicao: str | None) -> bool:
        return metodo in METODOS_DOS_CORTES and _no_dispositivo(metodo, condicao)

    grupos = {grupo: _ordem_dos_cortes(grupo, dados.cortes[grupo]) for grupo in GRUPOS_DOS_CORTES
              if any(notas for _, notas in dados.cortes.get(grupo, {}).values())}
    if not grupos:
        return _por_que(dados, "os resultados não trazem nenhum corte medido", dos_cortes)
    metodos = [m for m in METODOS_DOS_CORTES
               if any(m in dados.cortes[g][nome][1] for g, nomes in grupos.items() for nome in nomes)]
    figura = _figura(altura=1100)
    eixos = figura.subplots(len(grupos), 1, squeeze=False,
                            height_ratios=[len(nomes) + 1 for nomes in grupos.values()])[:, 0]
    for eixo, (grupo, nomes) in zip(eixos, grupos.items()):
        for metodo, (cor, marca) in zip(METODOS_DOS_CORTES, MARCAS_DOS_CORTES):
            pontos = [(dados.cortes[grupo][nome][1][metodo], linha) for linha, nome in enumerate(nomes)
                      if metodo in dados.cortes[grupo][nome][1]]
            if metodo in metodos:
                eixo.plot([x for x, _ in pontos], [y for _, y in pontos], marca, color=cor, label=_nome(metodo),
                          markersize=8, linestyle="none")
        eixo.set_yticks(range(len(nomes)),
                        [f"{NOMES_DOS_CORTES.get(n, n)} (n = {dados.cortes[grupo][n][0]})" for n in nomes])
        eixo.set_ylim(len(nomes) - 0.5, -0.5)
        eixo.set_title(GRUPOS_DOS_CORTES[grupo], loc="left", fontsize=10)
        _eixo_da_metrica(eixo, "x")
    eixos[-1].set_xlabel("MRR@10")
    figura.legend(*eixos[0].get_legend_handles_labels(), loc="outside upper center", ncols=len(metodos))
    frase = (f"MRR@10 de {_lista([_nome(m) for m in metodos])} por {_lista([NOMES_DOS_GRUPOS[g] for g in grupos])}, "
             "com o número de consultas de cada corte")
    return _desenho(figura, frase, _deixados(dados, dos_cortes))


def _custo(dados: Dados) -> Desenho | str:
    def do_custo(metodo: str, condicao: str | None) -> bool:
        return metodo != "acaso" and _no_dispositivo(metodo, condicao)

    medidos = _no_dispositivo_medidos(dados)
    metodos = [m for m in _em_ordem(medidos) if m != "acaso"]
    com_tempo = sorted((m for m in metodos if dados.segundos.get(m, 0) > 0), key=lambda m: (dados.segundos[m], m))
    if not com_tempo:
        return _por_que(dados, "nenhum método medido no dispositivo tem o tempo por consulta", do_custo)
    total = max(medidos[m].n for m in metodos)
    figura = _figura()
    eixo = figura.subplots()
    for metodo in _em_ordem(com_tempo):
        _, cor, marca = METODOS[metodo]
        eixo.plot(dados.segundos[metodo], medidos[metodo].valor, marca, color=cor, markersize=10, linestyle="none",
                  label=_rotulo(metodo, medidos[metodo], total))
    figura.legend(loc="outside right upper")
    _eixo_do_tempo(eixo, [dados.segundos[m] for m in com_tempo])
    _eixo_da_metrica(eixo, "y")
    eixo.grid(axis="x", color="#e5e5e5", linewidth=0.8)
    eixo.set_xlabel("Segundos por consulta (escala logarítmica)")
    eixo.set_ylabel("MRR@10 no dispositivo")
    itens = [f"{_rotulo(m, medidos[m], total)} {_nota(medidos[m].valor)} em {_tempo(dados.segundos[m])} s"
             for m in com_tempo]
    frase = f"MRR@10 no dispositivo contra os segundos por consulta, em escala logarítmica: {'; '.join(itens)}"
    sem_tempo = [_nome(m) for m in metodos if m not in com_tempo]
    return _desenho(figura, frase, _deixados(dados, do_custo), sem_tempo)


def _populacao(dados: Dados) -> Desenho | str:
    decadas = sorted(decada for decada, contagens in dados.decadas.items() if sum(contagens.values()))
    if not decadas:
        return "os resultados não trazem os atos por década"
    figura = _figura()
    eixo = figura.subplots()
    base = [0] * len(decadas)
    for situacao, cor in zip(DOMINIOS["situacao"], CORES_DAS_SITUACOES):
        alturas = [dados.decadas[d][situacao] for d in decadas]
        eixo.bar(decadas, alturas, bottom=base, color=cor, label=SITUACOES[situacao], edgecolor="white", linewidth=1.5)
        base = [antes + mais for antes, mais in zip(base, alturas)]
    figura.legend(loc="outside upper center", ncols=len(DOMINIOS["situacao"]))
    _limpar(eixo, "y")
    eixo.set_ylabel("Atos")
    eixo.set_xlabel("Década de publicação")
    itens = [f"{d}: {sum(dados.decadas[d].values())} atos ("
             + _lista([f"{dados.decadas[d][s]} {SITUACOES[s]}" for s in DOMINIOS["situacao"] if dados.decadas[d][s]])
             + ")" for d in decadas]
    return _desenho(figura, f"Atos por década e por situação: {'; '.join(itens)}", [])


FIGURAS = {"escada": _escada, "troca": _troca, "vazamento": _vazamento, "cortes": _cortes, "custo": _custo,
           "populacao": _populacao}


# -- o comando -----------------------------------------------------------------------------------------------------
@contextmanager
def _estilo():
    """O estilo de fábrica do matplotlib, com a fonte fixa: a configuração de quem roda não muda a imagem."""
    with matplotlib.style.context("default"), matplotlib.rc_context({"font.family": "DejaVu Sans"}):
        yield


def desenhar(resultados: dict) -> tuple[dict[str, Desenho], dict[str, str]]:
    """Devolve `(figuras, fora)`: os desenhos pelo nome e, das figuras que não saem, o motivo de cada uma.

    Resultados fora do formato levantam `ValueError`, antes de qualquer desenho.
    """
    dados = _ler(resultados)
    with _estilo():
        feitas = {nome: fazer(dados) for nome, fazer in FIGURAS.items()}
    return ({nome: feita for nome, feita in feitas.items() if isinstance(feita, Desenho)},
            {nome: feita for nome, feita in feitas.items() if isinstance(feita, str)})


def _png(figura: Figure) -> bytes:
    memoria = io.BytesIO()
    with _estilo():
        # Sem o texto «Software», que traz a versão: o arquivo só tem a imagem.
        figura.savefig(memoria, format="png", dpi=DPI, metadata={"Software": None})
    return memoria.getvalue()


def _falhar(mensagem: str) -> int:
    print(f"figuras: {mensagem}", file=sys.stderr)
    return 1


def main(argumentos: list[str]) -> int:
    """`python -m estudo figuras [--resultados <arquivo>] [--saida <pasta>]`.

    Grava cada figura em PNG, com a descrição ao lado num `.txt`. A figura sem dado não sai: o comando diz por quê e
    apaga a que uma rodada anterior tenha deixado. Devolve 1, sem gravar nada, se os resultados não se leem.
    """
    leitor = argparse.ArgumentParser(prog="python -m estudo figuras", description=main.__doc__)
    leitor.add_argument("--resultados", type=Path, default=Path("reports/resultados.json"),
                        help="o arquivo de resultados (padrão: %(default)s)")
    leitor.add_argument("--saida", type=Path, default=Path("reports/figuras"),
                        help="a pasta das figuras (padrão: %(default)s)")
    opcoes = leitor.parse_args(argumentos)
    try:
        resultados = json.loads(opcoes.resultados.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return _falhar(f"não há o arquivo {opcoes.resultados}")
    except (OSError, ValueError) as erro:
        return _falhar(f"{opcoes.resultados} não se lê: {erro}")
    try:
        feitas, fora = desenhar(resultados)
    except ValueError as erro:
        return _falhar(f"resultados inválidos: {erro}")

    imagens = {nome: _png(feita.figura) for nome, feita in feitas.items()}
    opcoes.saida.mkdir(parents=True, exist_ok=True)
    for nome, imagem in imagens.items():
        (opcoes.saida / f"{nome}.png").write_bytes(imagem)
        (opcoes.saida / f"{nome}.txt").write_bytes(f"{feitas[nome].descricao}\n".encode())
    for nome, motivo in fora.items():
        for extensao in ("png", "txt"):
            (opcoes.saida / f"{nome}.{extensao}").unlink(missing_ok=True)
        print(f"{nome}: figura não gerada: {motivo}")
    print(f"figuras em {opcoes.saida}: {', '.join(imagens) or 'nenhuma'}")
    return 0
