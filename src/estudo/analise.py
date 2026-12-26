"""A análise do estudo: `python -m estudo analisar [--dados <pasta>] [--saida reports]`.

Junta a tarefa, os métodos e as métricas, a partir do retrato público e dos caches dele, e grava:

- `resultados.json`, no contrato de `estudo.dados.validar_resultados`;
- `rankings/<método>_<condição>.csv.gz`, no formato de `estudo.dados`, com as consultas das duas metades. Na `fusao`, as de
  desenvolvimento têm o ranking de fora da parte, e as de teste, o do modelo final. O `acaso` não tem ranking, e o do
  reordenamento está no cache dele, que só tem a amostra.

Não usa rede, placa, modelo nem chave. Duas execuções sobre os mesmos dados só diferem na data e nos tempos.

**Escolha é no desenvolvimento, número é no teste.** O modelo da fusão, a entrada do reordenamento (`bm25`, `rrf` ou
`fusao`) e o termo de comparação da H3 (`bm25` ou `vetor_gemma300`) saem da MRR@10 de desenvolvimento; no empate, vale o
primeiro na ordem em que estão aqui. A nota da `fusao` é a de fora da parte. As consultas vêm sempre da tarefa: a que não
tem candidato num método vale 0 nele e continua no `n`.

**Cache que não confere é erro**, e nada é gravado. A execução que falha também não deixa o `resultados.json` de uma
execução anterior, que é apagado antes de começar. Além do que `estudo.dados.validar_dados` recusa:

- cache denso de outra divisão em trechos: ela é refeita aqui e comparada pela impressão;
- braço do reordenamento sem alguma consulta da amostra, ou feito com outro método de entrada;
- dois braços com consultas ou candidatos diferentes;
- braço em que menos de 90% das consultas têm como candidatos os dez primeiros de agora do método de entrada.

Também é erro a divisão que deixa texto de fora dos trechos. O cache opcional que falta não é: o método e as hipóteses que
dependem dele vão para `nao_medidos`, com o motivo. A `fusao` também vai, com menos de cinco grupos de ementa.

O que convém saber para ler os resultados:

- as entradas da `fusao` são todos os rankings do dispositivo, com o do `rrf`;
- as comparações de um braço do reordenamento saem só do cache dele, nas consultas da amostra: a entrada é a que o modelo
  recebeu, e não a de agora;
- em `llm`, a `contra_a_entrada` de cada braço conta, na amostra, as consultas em que a MRR@10 da ordem do modelo fica
  maior, menor ou igual à da entrada do cache. É descrição, fora das hipóteses;
- em `vazamento`, a diferença é a de `para` menos a de `de`, em cada par de condições medidas;
- `dados.corte` conta só os atos com `situacao` `ok`, porque os outros têm `nenhum` na tabela;
- `cortes.cabecalho` separa as consultas de teste pelo `corte` do ato: no grupo `mantido`, o dos atos sem corte, o documento
  do `dispositivo` é o texto inteiro. É descrição: a diferença entre os grupos não se atribui só ao cabeçalho;
- a década é a do ano do ato ou, sem ano no título, a do ano da publicação;
- em `dados.divisao`, `fora_dos_trechos` é a parcela que a busca não vê, sempre zero, e `fora_com_descarte`, a que ficaria
  de fora se o pedaço curto fosse descartado, que é só medida. As duas faltam na divisão com sobreposição;
- em `fusao`, os `coeficientes` só existem na regressão logística, e a `importancia` é a queda da perda logarítmica quando a
  coluna é embaralhada, nos dois modelos;
- em `custos.segundos_por_consulta`, o número é o que custa responder a uma consulta por aquele caminho. O da busca por
  palavras é o da etapa, com a montagem do índice, dividido pelas consultas ordenadas, e o do vetor, o de codificar as
  consultas;
- o método composto soma ao tempo dele (no `rrf` e na `fusao`, o da etapa, com o treino, dividido pelas consultas; no
  braço do reordenamento, a média dos pedidos sem falha) o de tudo de que ele parte, cada método uma vez: o `rrf` parte do
  `bm25` e do `vetor_gemma300`; a `fusao`, dos rankings da tabela dela; o braço, da entrada escolhida. Sem o tempo de um
  deles, o composto fica fora. Em `custos.etapas_segundos` vai só o tempo da própria etapa.
"""

import argparse
import math
import subprocess
import sys
import time
from collections import Counter
from collections.abc import Callable, Mapping, Sequence
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from sklearn.inspection import permutation_importance
from threadpoolctl import threadpool_limits

from estudo import dados, fusao, lexical, llm, metricas, tarefa
from estudo.dados import BRACOS_DO_LLM, CASOS_DAS_HIPOTESES, CONDICOES, DOMINIOS, METODOS, Ranking
from estudo.denso import CONFIGURACOES

PRINCIPAL = "dispositivo"
# Da condição com menos texto para a com mais: o vazamento é o que a segunda dá a mais que a primeira.
PARES_DE_CONDICOES = (
    ("dispositivo_sem_ementa", "dispositivo"), ("dispositivo_sem_ementa", "inteiro"), ("dispositivo", "inteiro"))
# A divisão do `bm25`: o tamanho do trecho e a sobreposição.
DIVISAO_DO_BM25 = (300, 0)
# Quem concorre a entrada do reordenamento, na ordem do desempate.
CANDIDATOS_A_ENTRADA = ("bm25", "rrf", "fusao")
# O termo de comparação da H3 sai destes dois, também na ordem do desempate, e o `rrf` é a fusão deles.
ENTRADAS_DO_RRF = ("bm25", "vetor_gemma300")
METODOS_DOS_CORTES = ("bm25", "rrf", "fusao")
VERBOS_DOS_CORTES = 6
CONCORDANCIA_MINIMA = 0.90
SEM_COMMIT = "desconhecido"
SEM_CONSELHO = "sem conselho"  # o grupo, nos cortes, do ato sem conselho no título

Consulta = tuple[str, str, str]


class ErroDaAnalise(ValueError):
    """Os dados ou os caches não servem para a análise. Nada é gravado."""


@dataclass(frozen=True)
class _Tarefa:
    """O retrato e a tarefa que sai dele. As consultas vêm sempre daqui, e nunca das chaves de um ranking."""

    atos: list[dict]
    dev: list[Consulta]
    teste: list[Consulta]
    relevantes: dict[str, set[str]]
    documentos: dict[str, dict[str, str]]  # por condição

    @property
    def todas(self) -> list[Consulta]:
        return sorted(self.dev + self.teste)


@dataclass(frozen=True)
class _Braco:
    """O cache de um braço do reordenamento, só com as consultas da amostra, e a ficha dele."""

    linhas: list[dict]
    ficha: dict
    consultas: list[Consulta]  # as da amostra, na ordem da tarefa
    entrada: Ranking
    reordenado: Ranking


@dataclass
class _Rodada:
    """O que a análise vai juntando: os rankings por método e condição, os tempos e o que ficou sem medir."""

    rankings: dict[tuple[str, str], Ranking] = field(default_factory=dict)
    divisoes: dict[tuple[int, int, str], dict] = field(default_factory=dict)  # por tamanho, sobreposição e condição
    segundos: dict[str, float] = field(default_factory=dict)
    segundos_por_consulta: dict[str, float] = field(default_factory=dict)  # só o do próprio método
    entradas: dict[str, tuple[str, ...]] = field(default_factory=dict)  # os métodos de que o composto partiu
    motivos: dict[str, str] = field(default_factory=dict)  # por `o_que` de `nao_medidos`

    @contextmanager
    def etapa(self, metodo: str, consultas: int):
        """Mede a etapa de um método, que ordena esse número de consultas. A que não mediu nada não deixa tempo."""
        comeco = time.perf_counter()
        yield
        if metodo in self.motivos:
            return
        self.segundos[metodo] = time.perf_counter() - comeco
        self.segundos_por_consulta[metodo] = self.segundos[metodo] / consultas

    def tempos_por_consulta(self) -> dict[str, float]:
        """O que custa responder a uma consulta por cada método: o tempo dele e o de tudo de que ele parte.

        Cada método conta uma vez, por mais caminhos que chegue. O que parte de um sem tempo fica de fora.
        """
        def caminho(metodo: str) -> set[str]:
            return {metodo}.union(*(caminho(entrada) for entrada in self.entradas.get(metodo, ())))

        proprios = self.segundos_por_consulta
        return {metodo: math.fsum(proprios[parte] for parte in partes)
                for metodo in proprios if (partes := caminho(metodo)) <= proprios.keys()}

    def no_dispositivo(self, metodos: Sequence[str]) -> dict[str, Ranking]:
        """Os rankings desses métodos na condição principal, dos que existem, na ordem pedida."""
        return {m: self.rankings[m, PRINCIPAL] for m in metodos if (m, PRINCIPAL) in self.rankings}


def _ler_tarefa(pasta: Path) -> _Tarefa:
    atos, textos = dados.ler_atos(pasta), dados.ler_textos(pasta)
    dev, teste = (tarefa.consultas(atos, parte) for parte in ("dev", "teste"))
    if not dev or not teste:
        raise ErroDaAnalise(f"o retrato não tem consulta de {'teste' if dev else 'desenvolvimento'}")
    return _Tarefa(atos, dev, teste, tarefa.relevantes(atos),
                   {condicao: tarefa.documentos(atos, textos, condicao) for condicao in CONDICOES})


# -- as medidas ----------------------------------------------------------------------------------------------------
def _por_consulta(da_tarefa: _Tarefa, ranking: Ranking, consultas: Sequence[Consulta]) -> dict[str, list[float]]:
    """Cada métrica, uma nota por consulta, na ordem de `consultas`. A que não está no ranking vale 0."""
    medidas = metricas.por_consulta(ranking, {id_: da_tarefa.relevantes[id_] for id_, _, _ in consultas}).values()
    return {metrica: [medida[metrica] for medida in medidas] for metrica in ("recall_1", "recall_10", "mrr_10")}


def _media(valores: Sequence[float]) -> float:
    return math.fsum(valores) / len(valores)


def _resumir(notas: Mapping[str, Sequence[float]], consultas: Sequence[Consulta]) -> dict:
    """O item de `metodos`: o `n` e, por métrica, a média e o intervalo."""
    grupos = [grupo for _, _, grupo in consultas]
    resumos = {metrica: metricas.resumo(valores, grupos) for metrica, valores in notas.items()}
    return {"n": len(consultas)} | {
        metrica: {"valor": resumo["media"], "intervalo": list(resumo["intervalo"])} for metrica, resumo in resumos.items()}


def _comparar(a: Sequence[float], b: Sequence[float], consultas: Sequence[Consulta]) -> dict:
    comparado = metricas.comparar(a, b, [grupo for _, _, grupo in consultas])
    return comparado | {"n": len(consultas), "intervalo": list(comparado["intervalo"])}


def _notas_do_acaso(da_tarefa: _Tarefa) -> dict[str, list[float]]:
    """O valor esperado do sorteio em cada consulta do teste, que depende só de quantos atos respondem a ela."""
    atos = len(da_tarefa.relevantes)
    sorteios = {k: [metricas.acaso(atos, len(da_tarefa.relevantes[id_]), k) for id_, _, _ in da_tarefa.teste]
                for k in (1, 10)}
    return {"recall_1": [acerto for acerto, _ in sorteios[1]], "recall_10": [acerto for acerto, _ in sorteios[10]],
            "mrr_10": [rr for _, rr in sorteios[10]]}


# -- os métodos ----------------------------------------------------------------------------------------------------
def _buscar_por_palavras(da_tarefa: _Tarefa, rodada: _Rodada) -> None:
    for metodo, ordenar in (("tfidf", lexical.rank_tfidf), ("bm25", lexical.rank_bm25)):
        with rodada.etapa(metodo, len(da_tarefa.todas) * len(CONDICOES)):
            for condicao in CONDICOES:
                rodada.rankings[metodo, condicao] = ordenar(da_tarefa.documentos[condicao], da_tarefa.todas)


def _medidos(itens: Sequence[Mapping], campo: str) -> list[float]:
    """O campo de cada item, dos que o trazem com valor."""
    return [item[campo] for item in itens if item.get(campo) is not None]


def _ler_vetores(pasta: Path, da_tarefa: _Tarefa, rodada: _Rodada) -> dict:
    """Os rankings dos caches densos, cada um conferido com a divisão em trechos de agora. Devolve `custos.placa`."""
    equipamentos, segundos = set(), {}
    for configuracao, (_, tamanho, sobreposicao) in CONFIGURACOES.items():
        metodo, fichas, faltam = f"vetor_{configuracao}", [], {}
        for condicao in CONDICOES:
            nome = f"denso_{configuracao}_{condicao}"
            if not (pasta / "cache" / f"{nome}.csv.gz").is_file():
                faltam[f"{metodo} na condição {condicao}"] = f"falta o cache {nome}.csv.gz"
                continue
            rodada.rankings[metodo, condicao], ficha = dados.ler_cache_denso(pasta / "cache", configuracao, condicao)
            chave = (tamanho, sobreposicao, condicao)
            if chave not in rodada.divisoes:
                rodada.divisoes[chave] = _dividir(da_tarefa, *chave)
            if rodada.divisoes[chave]["sha256_trechos"] != ficha["sha256_trechos"]:
                raise ErroDaAnalise(f"a divisão em trechos mudou depois da rodada dos vetores: {nome}")
            fichas.append(ficha)
        if not fichas:
            faltam = {metodo: f"falta o cache denso_{configuracao} em todas as condições"}
        rodada.motivos |= faltam
        equipamentos |= {ficha["equipamento"] for ficha in fichas if ficha.get("equipamento")}
        if medidos := _medidos(fichas, "segundos"):
            segundos[metodo] = math.fsum(medidos)
        if medidos := _medidos(fichas, "segundos_consultas"):
            # Cada rodada codifica as consultas das duas metades.
            rodada.segundos_por_consulta[metodo] = math.fsum(medidos) / (len(medidos) * len(da_tarefa.todas))
    return {"equipamento": ", ".join(sorted(equipamentos)) or "nenhum", "segundos": segundos}


def _fundir_por_posicao(da_tarefa: _Tarefa, rodada: _Rodada) -> None:
    entradas = rodada.no_dispositivo(ENTRADAS_DO_RRF)
    if faltam := [metodo for metodo in ENTRADAS_DO_RRF if metodo not in entradas]:
        rodada.motivos["rrf"] = f"falta {faltam[0]} na condição {PRINCIPAL}"
        return
    rodada.entradas["rrf"] = tuple(entradas)
    with rodada.etapa("rrf", len(da_tarefa.todas)):
        rodada.rankings["rrf", PRINCIPAL] = fusao.rank_rrf(entradas)


def _pesos_da_fusao(escolha: fusao.Escolha, tabela: fusao.Tabela, rotulos: Sequence[int]) -> dict:
    """A chave `fusao` dos resultados: o modelo, os coeficientes e a importância das colunas."""
    if escolha.nome != "regressao_logistica":
        return {"modelo": escolha.nome, "coeficientes": {}, "importancia": escolha.importancia}
    # O peso que o módulo dá na regressão é o coeficiente. A importância é a mesma medida que ele usa nas árvores.
    quedas = permutation_importance(
        escolha.modelo, tabela.X, rotulos, scoring="neg_log_loss", random_state=fusao.SEMENTE).importances_mean
    return {"modelo": escolha.nome, "coeficientes": escolha.importancia,
            "importancia": dict(zip(tabela.colunas, quedas.tolist(), strict=True))}


def _fundir_aprendendo(da_tarefa: _Tarefa, rodada: _Rodada) -> tuple[dict, dict, float] | None:
    """Escolhe o modelo da fusão no desenvolvimento e o aplica ao teste.

    Devolve `escolhas.fusao`, a chave `fusao` dos resultados e a nota de desenvolvimento, a de fora da parte. Sem grupos
    que bastem para a validação, a fusão fica sem medir, e não volta nada.
    """
    entradas = rodada.no_dispositivo(METODOS)
    rodada.entradas["fusao"] = tuple(entradas)
    documentos = da_tarefa.documentos[PRINCIPAL]
    de_dev, de_teste = (fusao.tabela_de_pares(consultas, entradas, da_tarefa.atos, documentos)
                        for consultas in (da_tarefa.dev, da_tarefa.teste))
    if (grupos := len(set(de_dev.grupos))) < fusao.PARTES:
        rodada.motivos["fusao"] = (f"a validação pede cinco grupos de ementa ou mais no desenvolvimento, e há {grupos} "
                                   "com candidato")
        return None
    rotulos = fusao.rotulos(de_dev, da_tarefa.relevantes)
    escolha = fusao.escolher_modelo(de_dev, rotulos)
    rodada.rankings["fusao", PRINCIPAL] = escolha.rankings_de_fora | fusao.rank_fusao(escolha, de_teste)
    # A nota do módulo é a média das consultas com candidato. A que não tem nenhum vale 0, e entra na conta.
    parcela = len({consulta for consulta, _ in de_dev.pares}) / len(da_tarefa.dev)
    grade = [{"modelo": item["nome"], "parametros": item["parametros"], "mrr_10": item["nota"] * parcela}
             for item in escolha.notas]
    return ({"modelo": escolha.nome, "parametros": escolha.parametros, "grade": grade},
            _pesos_da_fusao(escolha, de_dev, rotulos), escolha.nota * parcela)


# -- o reordenamento -----------------------------------------------------------------------------------------------
def _ler_bracos(pasta: Path, da_tarefa: _Tarefa, rodada: _Rodada) -> dict[str, _Braco]:
    """Os braços que têm cache. Cada um traz a amostra inteira, e os dois, as mesmas consultas e os mesmos candidatos."""
    amostra = {id_ for id_, _, _ in tarefa.amostra_do_llm(da_tarefa.teste)}
    bracos, candidatos = {}, {}
    for braco in BRACOS_DO_LLM:
        nome = dados.cache_llm(braco)
        if not (pasta / "cache" / nome).is_file():
            rodada.motivos[f"llm_{braco}"] = f"falta o cache {nome}"
            continue
        linhas, ficha = dados.ler_cache_llm(pasta / "cache", braco)
        candidatos[braco] = {linha["consulta_id"]: linha["candidatos"] for linha in linhas}
        if faltam := len(amostra - candidatos[braco].keys()):
            raise ErroDaAnalise(f"{nome}: a rodada do braço {braco} não acabou: faltam {faltam} das {len(amostra)} "
                                "consultas da amostra")
        entrada, reordenado = llm.rank_llm(pasta / "cache", braco)
        bracos[braco] = _Braco([linha for linha in linhas if linha["consulta_id"] in amostra], ficha,
                               [consulta for consulta in da_tarefa.teste if consulta[0] in amostra], entrada, reordenado)
    if len(candidatos) == len(BRACOS_DO_LLM):
        um, outro = candidatos.values()
        if diferentes := sum(um.get(id_) != outro.get(id_) for id_ in um.keys() | outro.keys()):
            raise ErroDaAnalise("os dois braços do reordenamento têm de ter as mesmas consultas e os mesmos candidatos, "
                                f"na mesma ordem, e diferem em {diferentes} consulta{'s' if diferentes > 1 else ''}")
    return bracos


def _concordancia(nome: str, braco: _Braco, metodo: str, rodada: _Rodada) -> float:
    """A parcela da amostra em que os dez primeiros de agora do método de entrada são os candidatos do cache."""
    if (usado := braco.ficha["metodo_de_entrada"]) != metodo:
        raise ErroDaAnalise(f"o cache do braço {nome} foi feito com a entrada {usado}, e a escolhida no "
                            f"desenvolvimento é {metodo}")
    de_agora = rodada.rankings[metodo, PRINCIPAL]
    iguais = sum([ato for ato, _ in de_agora.get(linha["consulta_id"], [])[:llm.CANDIDATOS]] == linha["candidatos"]
                 for linha in braco.linhas)
    concordancia = iguais / len(braco.linhas)
    if concordancia < CONCORDANCIA_MINIMA:
        raise ErroDaAnalise(f"a entrada do braço {nome} mudou depois da rodada dele: só {concordancia:.3f} das consultas "
                            "têm os mesmos dez primeiros".replace(".", ","))
    return concordancia


def _custo_do_braco(braco: _Braco) -> dict:
    """Os totais das linhas. O custo e o raciocínio só existem no braço que os mede, e a falha pode não ter medida."""
    custo: dict[str, float] = {"falhas": sum(linha["falha"] for linha in braco.linhas)}
    for campo in ("tokens_entrada", "tokens_saida", "segundos", "custo_usd", "tokens_de_raciocinio"):
        medidos = _medidos(braco.linhas, campo)
        if medidos or campo in ("tokens_entrada", "tokens_saida", "segundos"):
            custo[campo] = sum(medidos) if campo.startswith("tokens") else math.fsum(medidos)
    return custo


def _contra_a_entrada(da_tarefa: _Tarefa, braco: _Braco, do_modelo: Sequence[float]) -> dict[str, int]:
    """Em quantas consultas da amostra a ordem do modelo tem MRR@10 maior, menor ou igual à da entrada do cache.

    `do_modelo` é a MRR@10 da ordem dele em cada consulta. Na falha, o cache guarda a ordem de entrada: conta como igual.
    """
    da_entrada = _por_consulta(da_tarefa, braco.entrada, braco.consultas)["mrr_10"]
    pares = list(zip(do_modelo, da_entrada, strict=True))
    return {"melhora": sum(modelo > entrada for modelo, entrada in pares),
            "piora": sum(modelo < entrada for modelo, entrada in pares),
            "igual": sum(modelo == entrada for modelo, entrada in pares)}


# -- as escolhas ---------------------------------------------------------------------------------------------------
def _o_melhor(notas: Mapping[str, float], candidatos: Sequence[str]) -> str:
    """O candidato de maior nota, entre os medidos; no empate, o primeiro na ordem dada."""
    # Médias iguais somadas de parcelas diferentes podem diferir na última casa: o empate é até a décima segunda.
    return max((m for m in candidatos if m in notas), key=lambda metodo: round(notas[metodo], 12))


def _escolher(da_tarefa: _Tarefa, rodada: _Rodada, nota_da_fusao: float | None) -> dict:
    """O que se escolhe com as notas de desenvolvimento, e as notas. Sem o vetor do ar não há termo da H3 a escolher."""
    notas = {metodo: _media(_por_consulta(da_tarefa, ranking, da_tarefa.dev)["mrr_10"])
             for metodo, ranking in rodada.no_dispositivo((*ENTRADAS_DO_RRF, "rrf")).items()}
    if nota_da_fusao is not None:
        notas["fusao"] = nota_da_fusao
    escolhas = {"mrr_10_dev": notas, "entrada_do_llm": _o_melhor(notas, CANDIDATOS_A_ENTRADA)}
    if all(metodo in notas for metodo in ENTRADAS_DO_RRF):
        escolhas["comparacao_da_h3"] = _o_melhor(notas, ENTRADAS_DO_RRF)
    return escolhas


# -- as hipóteses --------------------------------------------------------------------------------------------------
def _pares_das_hipoteses(escolhas: Mapping) -> dict[str, tuple[str, str]]:
    """Os dois métodos de cada hipótese, o que se espera maior na frente."""
    return {"H1": ("bm25", "tfidf"), "H2": ("vetor_gemma300", "vetor_e5_800"),
            "H3": ("rrf", escolhas.get("comparacao_da_h3", "vetor_gemma300")), "H4": ("fusao", "rrf"),
            "H5": ("llm_sonnet", escolhas["entrada_do_llm"]), "H6": ("llm_local", escolhas["entrada_do_llm"]),
            "H7": ("llm_sonnet", "llm_local")}


def _comparar_as_hipoteses(da_tarefa: _Tarefa, rodada: _Rodada, notas: Mapping, escolhas: Mapping,
                           bracos: Mapping[str, _Braco]) -> list[dict]:
    """As comparações que dá para fazer. O motivo das outras vai para a rodada.

    A de um braço do reordenamento é na amostra, e os dois lados saem do cache: a entrada é a que o modelo recebeu.
    """
    comparacoes, pares, faltam = [], _pares_das_hipoteses(escolhas), {}
    for hipotese, condicao in CASOS_DAS_HIPOTESES:
        a, b = pares[hipotese]
        if sem_nota := [metodo for metodo in (a, b) if (metodo, condicao) not in notas]:
            faltam[hipotese, condicao] = f"sem medir: {' e '.join(sem_nota)}"
            continue
        consultas, de_b = da_tarefa.teste, notas[b, condicao]
        if braco := bracos.get(a.removeprefix("llm_")):
            consultas = braco.consultas
            if b == escolhas["entrada_do_llm"]:
                de_b = _por_consulta(da_tarefa, braco.entrada, consultas)
        comparacoes.append({"hipotese": hipotese, "a": a, "b": b, "condicao": condicao} | _comparar(
            notas[a, condicao]["mrr_10"], de_b["mrr_10"], consultas))
    comparadas = {comparacao["hipotese"] for comparacao in comparacoes}
    for (hipotese, condicao), motivo in faltam.items():
        # A hipótese que não se mediu em condição nenhuma sai uma vez só, sem dizer a condição.
        rodada.motivos[f"{hipotese} na condição {condicao}" if hipotese in comparadas else hipotese] = motivo
    return comparacoes


# -- o que se descreve ---------------------------------------------------------------------------------------------
def _vazamento(da_tarefa: _Tarefa, notas: Mapping) -> list[dict]:
    itens = []
    for metodo in METODOS:
        for de, para in PARES_DE_CONDICOES:
            if (metodo, de) in notas and (metodo, para) in notas:
                medido = _comparar(notas[metodo, para]["mrr_10"], notas[metodo, de]["mrr_10"], da_tarefa.teste)
                del medido["comprovado"]  # o vazamento se descreve: não é hipótese, e não tem veredito
                itens.append({"metodo": metodo, "de": de, "para": para} | medido)
    return itens


def _decada(ato: Mapping) -> str:
    """A década do ano do ato ou, no que não tem ano no título, a da publicação na listagem."""
    return f"{(ato['ano'] or int(ato['data_publicacao'][:4])) // 10 * 10:04d}"


def _verbos(consultas: Sequence[Consulta]) -> dict[str, str]:
    """A primeira palavra de cada consulta, se é uma das seis mais comuns, ou «outros»."""
    primeiras = {id_: consulta.split()[0].lower().strip(".,;:") for id_, consulta, _ in consultas}
    contagem = Counter(primeiras.values())
    comuns = sorted(contagem, key=lambda verbo: (-contagem[verbo], verbo))[:VERBOS_DOS_CORTES]
    return {id_: verbo if verbo in comuns else "outros" for id_, verbo in primeiras.items()}


def _cortes(da_tarefa: _Tarefa, notas: Mapping) -> dict:
    """A MRR@10 dos métodos dos cortes, no dispositivo, em cada grupo das consultas de teste."""
    por_id = {ato["id"]: ato for ato in da_tarefa.atos}
    verbos = _verbos(da_tarefa.teste)
    grupos: dict[str, Callable[[str], str]] = {
        "conselho": lambda id_: por_id[id_]["conselho"] or SEM_CONSELHO, "decada": lambda id_: _decada(por_id[id_]),
        "verbo": verbos.__getitem__, "ocr": lambda id_: "com" if por_id[id_]["paginas_ocr"] else "sem",
        # No ato sem corte, o documento do dispositivo é o texto inteiro, com o cabeçalho.
        "cabecalho": lambda id_: "mantido" if por_id[id_]["corte"] == "nenhum" else "retirado"}
    medidos = {m: notas[m, PRINCIPAL]["mrr_10"] for m in METODOS_DOS_CORTES if (m, PRINCIPAL) in notas}
    cortes = {}
    for nome, do_grupo in grupos.items():
        posicoes: dict[str, list[int]] = {}
        for posicao, (id_, _, _) in enumerate(da_tarefa.teste):
            posicoes.setdefault(do_grupo(id_), []).append(posicao)
        cortes[nome] = {valor: {"n": len(quais)} | {
            metodo: _media([valores[p] for p in quais]) for metodo, valores in medidos.items()}
            for valor, quais in posicoes.items()}
    return cortes


def _contar_os_dados(atos: Sequence[Mapping]) -> dict:
    contagens = dados.contar_atos(atos)
    decadas: dict[str, dict[str, int]] = {}
    for ato in atos:
        decadas.setdefault(_decada(ato), dict.fromkeys(DOMINIOS["situacao"], 0))[ato["situacao"]] += 1
    # O ato sem texto tem o corte «nenhum» na tabela, e não é um dispositivo que não se achou.
    com_texto = dados.contar_atos(ato for ato in atos if ato["situacao"] == "ok")
    return {"atos": len(atos), "situacao": contagens["situacao"], "efeito": contagens["efeito"],
            "corte": com_texto["corte"], "decada": decadas}


def _dividir(da_tarefa: _Tarefa, tamanho: int, sobreposicao: int, condicao: str) -> dict:
    """O item de `dados.divisao`. Texto fora dos trechos na divisão que a busca usa é erro."""
    documentos = da_tarefa.documentos[condicao]
    trechos = lexical.trechos_dos_documentos(documentos, tamanho, sobreposicao)
    item = {"tamanho": tamanho, "sobreposicao": sobreposicao, "condicao": condicao, "trechos": len(trechos),
            "sha256_trechos": lexical.impressao_dos_trechos(trechos)}
    if sobreposicao:
        return item
    if fora := lexical.fora_dos_trechos(documentos, trechos):
        por_ato: dict[str, list] = {}
        for trecho in trechos:
            por_ato.setdefault(trecho[0], []).append(trecho)
        quantos = sum(1 for id_, texto in documentos.items()
                      if lexical.fora_dos_trechos({id_: texto}, por_ato.get(id_, [])))
        raise ErroDaAnalise(f"há texto fora dos trechos em {quantos} atos, na condição {condicao}, com trechos de "
                            f"{tamanho}: a divisão do estudo não pode perder texto")
    descartando = lexical.trechos_dos_documentos(documentos, tamanho, sobreposicao, curtos="descartar")
    return item | {"fora_dos_trechos": fora, "fora_com_descarte": lexical.fora_dos_trechos(documentos, descartando)}


def _commit() -> str:
    """O commit do repositório deste arquivo, ou `SEM_COMMIT` sem git ou sem repositório."""
    try:
        pedido = subprocess.run(["git", "-C", str(Path(__file__).parent), "rev-parse", "HEAD"], capture_output=True,
                                text=True, timeout=30)
    except (OSError, subprocess.TimeoutExpired):
        return SEM_COMMIT
    return pedido.stdout.strip() if pedido.returncode == 0 else SEM_COMMIT


# -- a análise -----------------------------------------------------------------------------------------------------
def _gravar_rankings(pasta: Path, rankings: Mapping[tuple[str, str], Ranking]) -> None:
    """Grava os rankings, e apaga o que uma execução anterior deixou e esta não refez."""
    for metodo in METODOS:
        for condicao in CONDICOES:
            arquivo = pasta / f"{metodo}_{condicao}.csv.gz"
            if (metodo, condicao) in rankings:
                dados.gravar_ranking(arquivo, rankings[metodo, condicao])
            else:
                arquivo.unlink(missing_ok=True)


def analisar(pasta: Path, saida: Path) -> dict:
    """Analisa o retrato de `pasta`, grava os resultados e os rankings em `saida` e devolve os resultados.

    O que não confere levanta `ErroDaAnalise`, com o motivo, antes de gravar qualquer arquivo. O `resultados.json` que uma
    execução anterior deixou em `saida` é apagado logo no começo, e o desta é gravado por último: a que falha não deixa
    nenhum.
    """
    comeco = time.perf_counter()
    arquivo_dos_resultados = Path(saida) / "resultados.json"
    # O de uma execução anterior sai antes de tudo: se esta falhar, ninguém o lê como se fosse o de agora.
    arquivo_dos_resultados.unlink(missing_ok=True)
    if problemas := dados.validar_dados(pasta):
        raise ErroDaAnalise("\n".join(problemas))
    da_tarefa, rodada = _ler_tarefa(pasta), _Rodada()
    # As conferências dos caches vêm antes das buscas, que demoram: o que não serve para logo a análise.
    rodada.divisoes = {(*DIVISAO_DO_BM25, condicao): _dividir(da_tarefa, *DIVISAO_DO_BM25, condicao)
                       for condicao in CONDICOES}
    placa = _ler_vetores(Path(pasta), da_tarefa, rodada)
    bracos = _ler_bracos(Path(pasta), da_tarefa, rodada)
    _buscar_por_palavras(da_tarefa, rodada)
    _fundir_por_posicao(da_tarefa, rodada)
    # Numa linha de execução só: a soma em paralelo muda na última casa e, com a máquina ocupada, demora muito mais.
    with rodada.etapa("fusao", len(da_tarefa.todas)), threadpool_limits(1):
        fundida = _fundir_aprendendo(da_tarefa, rodada)
    escolha_da_fusao, pesos_da_fusao, nota_da_fusao = fundida or ({}, {}, None)
    escolhas = _escolher(da_tarefa, rodada, nota_da_fusao)
    if escolha_da_fusao:
        escolhas["fusao"] = escolha_da_fusao

    concordancias = {nome: _concordancia(nome, braco, escolhas["entrada_do_llm"], rodada)
                     for nome, braco in bracos.items()}

    notas = {("acaso", PRINCIPAL): _notas_do_acaso(da_tarefa)} | {
        chave: _por_consulta(da_tarefa, ranking, da_tarefa.teste) for chave, ranking in rodada.rankings.items()}
    for nome, braco in bracos.items():
        notas[f"llm_{nome}", PRINCIPAL] = _por_consulta(da_tarefa, braco.reordenado, braco.consultas)
        rodada.entradas[f"llm_{nome}"] = (escolhas["entrada_do_llm"],)
        # O pedido que falhou não diz quanto o modelo leva para responder.
        if sem_falha := _medidos([linha for linha in braco.linhas if not linha["falha"]], "segundos"):
            rodada.segundos_por_consulta[f"llm_{nome}"] = _media(sem_falha)
    medidos: dict[str, dict] = {}
    for (metodo, condicao), das_consultas in notas.items():
        braco = bracos.get(metodo.removeprefix("llm_"))
        medidos.setdefault(metodo, {})[condicao] = _resumir(das_consultas, braco.consultas if braco else da_tarefa.teste)
    comparacoes = _comparar_as_hipoteses(da_tarefa, rodada, notas, escolhas, bracos)
    populacao, excluidos = tarefa.populacao(da_tarefa.atos)
    resultados = {
        "proveniencia": {"commit": _commit(), "data": datetime.now().astimezone().isoformat(timespec="seconds"),
                         "insumos": dados.insumos(pasta)},
        "dados": _contar_os_dados(da_tarefa.atos) | {"divisao": list(rodada.divisoes.values())},
        "populacao": {"atos": len(populacao), "dev": len(da_tarefa.dev), "teste": len(da_tarefa.teste),
                      "fora": excluidos, "anotadas": tarefa.anotadas(da_tarefa.atos)},
        "escolhas": escolhas,
        "metodos": medidos,
        "comparacoes": comparacoes,
        "vazamento": _vazamento(da_tarefa, notas),
        "cortes": _cortes(da_tarefa, notas),
        "fusao": pesos_da_fusao,
        "llm": {nome: {"modelo": braco.ficha["modelo"], "servico": braco.ficha["servico"], "n": len(braco.linhas),
                       "falhas": sum(linha["falha"] for linha in braco.linhas),
                       "concordancia_da_entrada": concordancias[nome],
                       "contra_a_entrada": _contra_a_entrada(da_tarefa, braco, notas[f"llm_{nome}", PRINCIPAL]["mrr_10"])}
                for nome, braco in bracos.items()},
        "custos": {"etapas_segundos": rodada.segundos, "segundos_por_consulta": rodada.tempos_por_consulta(),
                   "placa": placa, "llm": {nome: _custo_do_braco(braco) for nome, braco in bracos.items()}},
        "nao_medidos": [{"o_que": o_que, "motivo": motivo} for o_que, motivo in rodada.motivos.items()],
    }
    if problemas := dados.validar_resultados(resultados):
        raise ErroDaAnalise("os resultados saíram fora do contrato:\n" + "\n".join(problemas))
    _gravar_rankings(Path(saida) / "rankings", rodada.rankings)
    # Por último, porque gravar os rankings também leva tempo: meio minuto com 2.000 atos.
    resultados["custos"]["total_segundos"] = time.perf_counter() - comeco
    dados.gravar_json(arquivo_dos_resultados, resultados)
    return resultados


def main(argumentos: list[str]) -> int:
    """`python -m estudo analisar`: grava `resultados.json` e os rankings. Sai com 1, sem deixar resultados, se algo não confere."""
    leitor = argparse.ArgumentParser(prog="python -m estudo analisar", description=main.__doc__)
    leitor.add_argument("--dados", type=Path, default=dados.pasta_dos_dados(),
                        help="a pasta do retrato (padrão: %(default)s)")
    leitor.add_argument("--saida", type=Path, default=Path("reports"), help="a pasta da saída (padrão: %(default)s)")
    opcoes = leitor.parse_args(argumentos)
    try:
        resultados = analisar(opcoes.dados, opcoes.saida)
    except (OSError, ValueError) as erro:
        print(f"analisar: {erro}", file=sys.stderr)
        return 1
    print(f"{len(resultados['metodos'])} métodos medidos em {resultados['custos']['total_segundos']:.0f} s: "
          f"{opcoes.saida / 'resultados.json'}")
    return 0
