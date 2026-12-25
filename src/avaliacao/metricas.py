"""Métricas da bateria: o quanto das evidências a busca entrega dentro de um orçamento de texto.

Formatos de entrada:

- `ranking`: trechos devolvidos pela busca, do mais parecido para o menos, cada um
  `{"documento_id", "ini", "fim", "tamanho"}`. `ini` e `fim` são a posição `[ini, fim)` do
  trecho no texto normalizado do documento (`avaliacao.gabarito.normalizar`), ou `None` quando o
  trecho não foi localizado (ele então não cobre nada). `tamanho` é o número de caracteres do
  texto do trecho sem normalizar, o que o modelo recebe, e é o que conta para o orçamento.
- `evidencias`: uma lista por evidência da pergunta, com as ocorrências dela nos documentos da
  base, cada uma `{"documento_id", "ini", "fim"}` no texto normalizado do documento. Na pergunta com
  mais de um conjunto válido, vem como `EvidenciasComAlternativas`: a lista é o
  conjunto principal, e `alternativas`, os outros, cada um no mesmo formato.

Com alternativas, `cobertura_no_orcamento`, `acerto_completo_no_orcamento`, `precisao_no_orcamento`,
`iou_no_orcamento`, `rr_em_k` e `ndcg_em_k` calculam a métrica inteira com cada conjunto e ficam com a
maior: evidências de conjuntos diferentes não se somam, e cada métrica e cada orçamento escolhe de novo.
`cobertura_por_evidencia` é a de um conjunto só (o principal). `fracao_revogada` e
`repeticao_no_orcamento` não usam evidência. Sem alternativas, a conta é a do conjunto único.

O orçamento é em caracteres, e não em trechos: com um número fixo de trechos, o trecho grande
cobre mais texto e ganha de graça; com o orçamento fixo, a sobreposição paga o texto que repete.

Do contexto que chega ao modelo, sobre os blocos de leitura da montagem, cada um com `documento_id` e
`intervalos` (as posições `[ini, fim)` que cobre no texto normalizado, cada uma `{"ini", "fim"}` ou o par `(ini, fim)`):
`evidencia_inteira`, `contexto_da_evidencia`, `fracao_de_vizinho` e `blocos_com_buraco`. As duas primeiras recebem as
evidências no formato de cima e, com alternativas, ficam com o melhor conjunto, como as outras; `contexto_da_evidencia`
pede também `tamanho_documento` em cada ocorrência. `fracao_de_vizinho` lê também `intervalos_achados`, a parte de
`intervalos` que veio dos achados, no mesmo formato.

Da unidade certa, descritivas e sem evidência: `nomeia_a_unidade` (o contexto do orçamento traz o
nome, a sigla ou um apelido dela; aqui cada trecho do ranking precisa de `texto_puro`),
`unidade_entre_as_escolhidas`, `saltos_na_hierarquia` e `por_tipo_de_processo`, que junta as séries por tipo com o
intervalo por processo.
"""

from __future__ import annotations

import functools
import math
import re
import statistics
import unicodedata
from collections import defaultdict
from collections.abc import Iterable, Mapping, Sequence

import numpy as np

LIMIAR_RR = 0.5


class EvidenciasComAlternativas(list):
    """As evidências de uma pergunta que tem mais de um conjunto válido."""

    def __init__(self, principal: list[list[dict]], alternativas: list[list[list[dict]]]) -> None:
        super().__init__(principal)
        self.alternativas = list(alternativas)


def _conjuntos(evidencias: list[list[dict]]) -> tuple[list[list[dict]], ...]:
    """O conjunto principal e, depois dele, as alternativas, se houver."""
    return (list(evidencias), *getattr(evidencias, "alternativas", ()))


def _no_melhor_conjunto(metrica):
    """A métrica da pergunta é a maior entre os conjuntos de evidências dela."""

    @functools.wraps(metrica)
    def no_melhor(ranking, evidencias, *args, **kwargs):
        return max(metrica(ranking, conjunto, *args, **kwargs) for conjunto in _conjuntos(evidencias))

    return no_melhor


def _localizado(trecho: dict) -> bool:
    return trecho["ini"] is not None and trecho["fim"] is not None


def _uniao(intervalos: Iterable[tuple[int, int]]) -> list[tuple[int, int]]:
    unidos: list[tuple[int, int]] = []
    for ini, fim in sorted(intervalos):
        if unidos and ini <= unidos[-1][1]:
            unidos[-1] = (unidos[-1][0], max(unidos[-1][1], fim))
        else:
            unidos.append((ini, fim))
    return unidos


def _uniao_por_documento(trechos: Iterable[dict]) -> dict[str, list[tuple[int, int]]]:
    intervalos: dict[str, list[tuple[int, int]]] = defaultdict(list)
    for trecho in trechos:
        if _localizado(trecho):
            intervalos[trecho["documento_id"]].append((trecho["ini"], trecho["fim"]))
    return {doc: _uniao(lista) for doc, lista in intervalos.items()}


def _coberto(ini: int, fim: int, uniao: list[tuple[int, int]]) -> int:
    return sum(max(0, min(fim, f) - max(ini, i)) for i, f in uniao)


def _tamanho_da_evidencia(ocorrencias: list[dict]) -> int:
    if not ocorrencias:
        raise ValueError(
            "evidência sem ocorrência na base: o tamanho dela é desconhecido"
        )
    return ocorrencias[0]["fim"] - ocorrencias[0]["ini"]


def empacotados(ranking: list[dict], orcamento: int, orcamento_com_titulo: bool = False) -> list[dict]:
    """Os primeiros trechos do ranking cuja soma de tamanhos não passa do orçamento.

    Os trechos entram em ordem até o próximo passar do orçamento (o seguinte, mesmo menor, não
    entra). O primeiro sempre entra, ainda que sozinho passe do orçamento. Com
    `orcamento_com_titulo=True`, o tamanho de cada trecho soma o `tamanho_titulo`
    dele (o título do documento, que vai junto ao modelo; 0 se o trecho não traz a chave).
    """
    entram: list[dict] = []
    soma = 0
    for trecho in ranking:
        tamanho = trecho["tamanho"] + (trecho.get("tamanho_titulo", 0) if orcamento_com_titulo else 0)
        if entram and soma + tamanho > orcamento:
            break
        entram.append(trecho)
        soma += tamanho
    return entram


def cobertura_por_evidencia(
    trechos: list[dict], evidencias: list[list[dict]]
) -> list[float]:
    """Para cada evidência, a fração dos caracteres dela coberta pelos trechos.

    A fração de uma ocorrência é a parte dela que cai na união dos intervalos dos trechos do
    mesmo documento (texto repetido entre trechos conta uma vez). A da evidência é a maior entre
    as ocorrências dela; evidência sem ocorrência dá 0.
    """
    uniao = _uniao_por_documento(trechos)
    fracoes = []
    for ocorrencias in evidencias:
        melhor = 0.0
        for oc in ocorrencias:
            coberto = _coberto(oc["ini"], oc["fim"], uniao.get(oc["documento_id"], []))
            melhor = max(melhor, coberto / (oc["fim"] - oc["ini"]))
        fracoes.append(melhor)
    return fracoes


@_no_melhor_conjunto
def cobertura_no_orcamento(
    ranking: list[dict], evidencias: list[list[dict]], orcamento: int,
    orcamento_com_titulo: bool = False,
) -> float:
    """Cobertura das evidências pelos trechos empacotados no orçamento, pesada pelo tamanho.

    É a revocação de caracteres da evidência com orçamento fixo: a média das frações de
    `cobertura_por_evidencia(empacotados(ranking, orcamento), evidencias)`, cada uma pesada pelo
    tamanho da evidência (`fim - ini` da ocorrência no texto normalizado). Levanta `ValueError` se
    uma evidência não tem ocorrência, porque então o peso dela é desconhecido.
    """
    pesos = [_tamanho_da_evidencia(ocorrencias) for ocorrencias in evidencias]
    fracoes = cobertura_por_evidencia(empacotados(ranking, orcamento, orcamento_com_titulo), evidencias)
    return sum(p * f for p, f in zip(pesos, fracoes)) / sum(pesos)


@_no_melhor_conjunto
def acerto_completo_no_orcamento(
    ranking: list[dict],
    evidencias: list[list[dict]],
    orcamento: int,
    limiar: float = 0.9,
) -> float:
    """1.0 se toda evidência tem fração de pelo menos `limiar` no orçamento, senão 0.0."""
    fracoes = cobertura_por_evidencia(empacotados(ranking, orcamento), evidencias)
    return 1.0 if all(f >= limiar for f in fracoes) else 0.0


def repeticao_no_orcamento(ranking: list[dict], orcamento: int) -> float:
    """O quanto do orçamento a sobreposição gastou repetindo texto.

    1 menos a razão entre os caracteres da união dos intervalos dos trechos empacotados e a soma
    dos `fim - ini` deles. Só contam os trechos localizados; 0.0 se nenhum deles tem posição.
    """
    localizados = [t for t in empacotados(ranking, orcamento) if _localizado(t)]
    if not localizados:
        return 0.0
    soma = sum(t["fim"] - t["ini"] for t in localizados)
    unidos = sum(
        fim - ini
        for uniao in _uniao_por_documento(localizados).values()
        for ini, fim in uniao
    )
    return 1.0 - unidos / soma


@_no_melhor_conjunto
def rr_em_k(ranking: list[dict], evidencias: list[list[dict]], k: int = 10) -> float:
    """1/posição do primeiro trecho, entre os `k` primeiros, que cobre sozinho pelo menos metade de
    alguma evidência; 0.0 se nenhum cobre. A média nas perguntas é o MRR@k.
    """
    for posicao, trecho in enumerate(ranking[:k], start=1):
        if any(f >= LIMIAR_RR for f in cobertura_por_evidencia([trecho], evidencias)):
            return 1.0 / posicao
    return 0.0


def fracao_revogada(ranking: list[dict], orcamento: int, estados: dict[str, str]) -> float:
    """A fração dos caracteres empacotados no orçamento que vem de documento `revogada`.

    É a taxa de norma revogada: a soma dos `tamanho` dos trechos de
    `empacotados(ranking, orcamento)` cujo documento tem estado `"revogada"` em `estados`
    (`{documento_id: "vigente" | "futura" | "revogada"}`, na data da pergunta), sobre a soma dos
    `tamanho` de todos os empacotados. Documento fora de `estados` não conta como revogado; o
    ranking vazio dá 0.0.
    """
    entram = empacotados(ranking, orcamento)
    total = sum(t["tamanho"] for t in entram)
    if not total:
        return 0.0
    revogados = sum(t["tamanho"] for t in entram if estados.get(t["documento_id"]) == "revogada")
    return revogados / total


def _cobertos_por_evidencia(trechos: list[dict], evidencias: list[list[dict]]) -> list[int]:
    """Para cada evidência, os caracteres dela cobertos pelos trechos, na melhor ocorrência."""
    uniao = _uniao_por_documento(trechos)
    return [max((_coberto(oc["ini"], oc["fim"], uniao.get(oc["documento_id"], [])) for oc in ocorrencias),
                default=0) for ocorrencias in evidencias]


def _caracteres_da_uniao(trechos: list[dict]) -> int:
    return sum(fim - ini for uniao in _uniao_por_documento(trechos).values() for ini, fim in uniao)


@_no_melhor_conjunto
def precisao_no_orcamento(ranking: list[dict], evidencias: list[list[dict]], orcamento: int,
                          orcamento_com_titulo: bool = False) -> float:
    """Caracteres de evidência cobertos sobre os caracteres da união dos trechos empacotados.

    É o quanto do orçamento é útil (a precisão de token da Chroma sob orçamento). Cada evidência conta a
    melhor ocorrência dela. 0.0 se nada localizado foi empacotado.
    """
    entram = empacotados(ranking, orcamento, orcamento_com_titulo)
    total = _caracteres_da_uniao(entram)
    if not total:
        return 0.0
    return min(1.0, sum(_cobertos_por_evidencia(entram, evidencias)) / total)


@_no_melhor_conjunto
def iou_no_orcamento(ranking: list[dict], evidencias: list[list[dict]], orcamento: int,
                     orcamento_com_titulo: bool = False) -> float:
    """Interseção sobre união, em caracteres, entre as evidências e os trechos empacotados.

    A interseção é a soma dos caracteres cobertos de cada evidência (melhor ocorrência); a união, os
    caracteres da união dos trechos mais os das evidências menos a interseção.
    """
    entram = empacotados(ranking, orcamento, orcamento_com_titulo)
    intersecao = sum(_cobertos_por_evidencia(entram, evidencias))
    uniao = _caracteres_da_uniao(entram) + sum(_tamanho_da_evidencia(o) for o in evidencias) - intersecao
    return intersecao / uniao if uniao else 0.0


@_no_melhor_conjunto
def ndcg_em_k(ranking: list[dict], evidencias: list[list[dict]], k: int = 10) -> float:
    """nDCG@k com relevância graduada.

    O ganho de cada trecho, na ordem do ranking, é a maior fração de uma evidência ainda não coberta pelos
    trechos anteriores que ele cobre sozinho (na melhor ocorrência). Desconto `log2(posição + 1)`; o ideal
    são os mesmos ganhos em ordem decrescente. 0.0 se nenhum ganho.
    """
    tamanhos = [_tamanho_da_evidencia(o) for o in evidencias]
    anteriores: list[dict] = []
    ganhos: list[float] = []
    for trecho in ranking[:k]:
        antes = _cobertos_por_evidencia(anteriores, evidencias)
        depois = _cobertos_por_evidencia(anteriores + [trecho], evidencias)
        ganhos.append(max(((d - a) / t for a, d, t in zip(antes, depois, tamanhos)), default=0.0))
        anteriores.append(trecho)
    dcg = sum(g / np.log2(i + 2) for i, g in enumerate(ganhos))
    ideal = sum(g / np.log2(i + 2) for i, g in enumerate(sorted(ganhos, reverse=True)))
    return float(dcg / ideal) if ideal else 0.0


def _uniao_do_bloco(bloco: dict, campo: str = "intervalos") -> list[tuple[int, int]]:
    """A união das posições que o bloco cobre (`intervalos`) ou das que veio de achado (`intervalos_achados`); cada uma
    entra como `{"ini", "fim"}` ou como o par `(ini, fim)`."""
    return _uniao(
        (posicao["ini"], posicao["fim"]) if isinstance(posicao, Mapping) else (posicao[0], posicao[1])
        for posicao in bloco[campo]
    )


def _cobertos_pelos_blocos(blocos: list[dict]) -> list[tuple[str, list[tuple[int, int]]]]:
    """De cada bloco, o documento e a união das posições que cobre."""
    return [(bloco["documento_id"], _uniao_do_bloco(bloco)) for bloco in blocos]


@_no_melhor_conjunto
def evidencia_inteira(blocos: list[dict], evidencias: list[list[dict]]) -> float:
    """1.0 se cada evidência está toda num bloco só, sem buraco; senão, 0.0.

    A evidência está inteira quando alguma ocorrência dela cabe num intervalo da união dos `intervalos` de um bloco do
    mesmo documento: partida em dois blocos, ou atravessando o texto que falta entre dois trechos do bloco,
    não conta. Evidência sem ocorrência não está inteira. Com alternativas (`EvidenciasComAlternativas`), vale o melhor
    conjunto, sem juntar evidências de conjuntos diferentes.
    """
    cobertos = _cobertos_pelos_blocos(blocos)

    def inteira(ocorrencias: list[dict]) -> bool:
        return any(
            any(i <= oc["ini"] and oc["fim"] <= f for i, f in uniao)
            for oc in ocorrencias
            for documento_id, uniao in cobertos
            if documento_id == oc["documento_id"]
        )

    return float(all(inteira(ocorrencias) for ocorrencias in evidencias))


def _colado_antes(uniao: list[tuple[int, int]], ini: int, teto: int) -> int:
    """Os caracteres que ficam antes de `ini` no intervalo da união que o contém, até `teto`; 0 se nenhum o contém."""
    return max((min(teto, ini - i) for i, f in uniao if i <= ini < f), default=0)


def _colado_depois(uniao: list[tuple[int, int]], fim: int, teto: int) -> int:
    """Os caracteres que ficam a partir de `fim` no intervalo da união que contém `fim - 1`, até `teto`; 0 se nenhum o contém."""
    return max((min(teto, f - fim) for i, f in uniao if i <= fim - 1 < f), default=0)


@_no_melhor_conjunto
def contexto_da_evidencia(blocos: list[dict], evidencias: list[list[dict]], teto: int = 400) -> float:
    """De 0 a 1, quanto do texto colado à evidência chegou antes e depois dela, no mesmo bloco.

    Em cada ocorrência, o alvo é de até `teto` caracteres de cada lado, e na borda do documento conta só o que existe:
    por isso a ocorrência traz `tamanho_documento`. Entregue é o que veio colado à borda da evidência, no intervalo
    contínuo de um bloco do mesmo documento que contém essa borda: o texto do mesmo bloco do outro lado de um buraco, ou
    de outro bloco, não conta, e cada lado para no `teto`. Os dois lados saem do mesmo bloco: com mais de um bloco que
    toca a evidência, vale o que entrega mais (os dois lados somados), e nunca a soma de dois; com a evidência partida
    em dois blocos, cada bloco só traz o lado seu, e vale o maior. De cada evidência vale a melhor ocorrência (a de
    maior fração); da pergunta, a razão entre o entregue e o alvo somados nas evidências. 0.0 se não existe texto
    colado a nenhuma evidência. Levanta `ValueError` se uma evidência não tem ocorrência ou se a ocorrência não traz
    `tamanho_documento`, porque então o alvo é desconhecido. Com alternativas, vale o melhor conjunto.
    """
    cobertos = _cobertos_pelos_blocos(blocos)
    entregue = alvo = 0
    for ocorrencias in evidencias:
        if not ocorrencias:
            raise ValueError("evidência sem ocorrência na base: o texto colado a ela é desconhecido")
        candidatos: list[tuple[float, int, int]] = []
        for oc in ocorrencias:
            if "tamanho_documento" not in oc:
                raise ValueError(
                    "ocorrência sem tamanho_documento: o que existe na borda do documento é desconhecido"
                )
            do_documento = [uniao for documento_id, uniao in cobertos if documento_id == oc["documento_id"]]
            # Os dois lados saem do mesmo bloco: cada bloco entrega o que tem antes e depois, e vale o que entrega mais.
            entregue_da_ocorrencia = max(
                (_colado_antes(uniao, oc["ini"], teto) + _colado_depois(uniao, oc["fim"], teto) for uniao in do_documento),
                default=0,
            )
            existe_antes = min(teto, oc["ini"])
            existe_depois = min(teto, oc["tamanho_documento"] - oc["fim"])
            alvo_da_ocorrencia = existe_antes + existe_depois
            fracao = entregue_da_ocorrencia / alvo_da_ocorrencia if alvo_da_ocorrencia else 0.0
            candidatos.append((fracao, entregue_da_ocorrencia, alvo_da_ocorrencia))
        # A melhor ocorrência é a de maior fração; no empate, a primeira.
        _, entregue_da_evidencia, alvo_da_evidencia = max(candidatos, key=lambda candidato: candidato[0])
        entregue += entregue_da_evidencia
        alvo += alvo_da_evidencia
    return entregue / alvo if alvo else 0.0


def fracao_de_vizinho(blocos: list[dict]) -> float:
    """A parte do texto entregue que não veio de achado, em caracteres do documento e pelas posições.

    Em cada bloco, é vizinho o que está em `intervalos` e não está em `intervalos_achados` (a parte de `intervalos` que
    veio dos achados, no mesmo formato). A razão é a soma dos vizinhos sobre a soma dos caracteres de `intervalos`, nos
    blocos: o texto sobreposto conta uma vez (as duas listas entram na união), o cabeçalho não conta (as posições são
    do documento, e `texto` e `tamanho` ficam de fora), e no modo `pai` é vizinho o que resta do trecho maior em volta
    do achado. Levanta `ValueError` se um bloco não traz `intervalos` ou `intervalos_achados`, porque então não se sabe
    o que veio de achado. 0.0 sem bloco.
    """
    entregue = vizinho = 0
    for bloco in blocos:
        for campo in ("intervalos", "intervalos_achados"):
            if campo not in bloco:
                raise ValueError(
                    f"bloco sem {campo}: a parte do texto entregue que veio de achado é desconhecida"
                )
        uniao = _uniao_do_bloco(bloco)
        de_achado = _uniao_do_bloco(bloco, "intervalos_achados")
        do_bloco = sum(fim - ini for ini, fim in uniao)
        entregue += do_bloco
        vizinho += do_bloco - sum(_coberto(ini, fim, de_achado) for ini, fim in uniao)
    return vizinho / entregue if entregue else 0.0


def blocos_com_buraco(blocos: list[dict]) -> float:
    """A fração dos blocos em que falta texto entre dois trechos seguidos.

    O bloco tem buraco quando a união dos `intervalos` dele tem mais de um intervalo: trechos que se tocam ou se
    sobrepõem são um intervalo só. 0.0 sem bloco.
    """
    if not blocos:
        return 0.0
    return sum(len(_uniao_do_bloco(bloco)) > 1 for bloco in blocos) / len(blocos)


def resumo_das_alternativas(medidas: Iterable[tuple[list[dict], list]], orcamento: int) -> dict[str, int]:
    """Quantas perguntas têm alternativas, e em quantas uma delas deu a maior cobertura.

    `medidas` traz o `(ranking, evidencias)` de cada pergunta. Devolve `com_alternativas` e
    `alternativa_deu_a_maior`: as perguntas em que a cobertura no `orcamento` com algum conjunto alternativo passa
    a do principal. Empate não conta, nem a diferença que é só de arredondamento.
    """
    com_alternativas = venceu = 0
    for ranking, evidencias in medidas:
        principal, *alternativas = _conjuntos(evidencias)
        if not alternativas:
            continue
        com_alternativas += 1
        do_principal = cobertura_no_orcamento(ranking, principal, orcamento)
        da_melhor = cobertura_no_orcamento(ranking, evidencias, orcamento)
        venceu += da_melhor > do_principal and not math.isclose(da_melhor, do_principal)
    return {"com_alternativas": com_alternativas, "alternativa_deu_a_maior": venceu}


def _palavras(texto: str) -> str:
    """O texto em palavras sem acento, sem caixa e sem pontuação, com um espaço em cada ponta: procurar um nome nesse
    formato só o acha em palavras inteiras."""
    sem_acento = "".join(c for c in unicodedata.normalize("NFKD", texto) if not unicodedata.combining(c))
    return f" {' '.join(re.findall(r'[^\W_]+', sem_acento.casefold()))} "


def nomeia_a_unidade(ranking: list[dict], orcamento: int, nomes: Iterable[str]) -> float:
    """1.0 se algum trecho empacotado no orçamento traz algum dos `nomes` da unidade, senão 0.0.

    `nomes` são o nome, a sigla e os apelidos das unidades certas da pergunta; cada trecho de
    `empacotados(ranking, orcamento)` traz o texto que o modelo recebe em `texto_puro`. A comparação é sem acento, sem
    caixa e sem pontuação (o hífen e a quebra de linha valem um espaço) e só por palavras inteiras: a sigla dentro de
    outra palavra não conta, nem o nome partido entre dois trechos. Nome vazio não conta.
    """
    procurados = [p for p in map(_palavras, nomes) if p.strip()]
    return float(any(nome in texto
                     for texto in (_palavras(t["texto_puro"]) for t in empacotados(ranking, orcamento))
                     for nome in procurados))


def unidade_entre_as_escolhidas(escolhidas: Iterable[str], unidades: Iterable[str]) -> float:
    """1.0 se algum dos nós `escolhidas` é uma das `unidades` certas, senão 0.0."""
    return float(not set(unidades).isdisjoint(escolhidas))


def saltos_na_hierarquia(origem: str, destinos: Iterable[str], relacoes: Iterable[dict]) -> int | None:
    """Quantos saltos a hierarquia leva de `origem` até o mais perto dos `destinos`.

    `relacoes` são as da árvore, cada uma com `origem` e `destino`, e se andam nos dois sentidos: da coordenação se
    sobe até o órgão comum e se desce até a unidade. 0 quando `origem` é um dos destinos, `None` sem caminho.
    """
    vizinhos: dict[str, list[str]] = defaultdict(list)
    for r in relacoes:
        vizinhos[r["origem"]].append(r["destino"])
        vizinhos[r["destino"]].append(r["origem"])
    procurados = set(destinos)
    vistos, fronteira, saltos = {origem}, [origem], 0
    while fronteira:
        if procurados.intersection(fronteira):
            return saltos
        fronteira = [v for no in fronteira for v in vizinhos.get(no, ()) if v not in vistos]
        vistos.update(fronteira)
        saltos += 1
    return None


def por_tipo_de_processo(series: Mapping[str, Sequence[float]], tipos: Sequence[str],
                         processos: Sequence[str]) -> dict:
    """As médias das `series`, no total (`geral`) e por tipo de processo (`por_tipo`), com o intervalo por processo.

    Cada série tem um valor por pergunta, na ordem de `tipos` e `processos`. De cada recorte saem `perguntas`,
    `processos` (quantos distintos) e, por série, `[média, limite inferior, limite superior]` do intervalo de 95% por
    bootstrap que reamostra processos, o mesmo sorteio de `ic_bootstrap_pareado`: as perguntas de um processo entram
    juntas. Com um processo só, o intervalo é a própria média.
    """

    def recorte(posicoes: list[int]) -> dict:
        grupos = [processos[i] for i in posicoes]
        zeros = [0.0] * len(posicoes)
        return {
            "perguntas": len(posicoes), "processos": len(set(grupos)),
            **{nome: list(ic_bootstrap_pareado([serie[i] for i in posicoes], zeros, grupos))
               for nome, serie in series.items()},
        }

    return {
        "geral": recorte(list(range(len(tipos)))),
        "por_tipo": {tipo: recorte([i for i, t in enumerate(tipos) if t == tipo]) for tipo in sorted(set(tipos))},
    }


def media(valores: Sequence[float]) -> float:
    """Média aritmética; levanta `ValueError` com a lista vazia."""
    return statistics.fmean(valores)


def ic_bootstrap_pareado(
    a: Sequence[float],
    b: Sequence[float],
    grupos: Sequence[object],
    reamostras: int = 10000,
    semente: int = 2027,
    nivel: float = 0.95,
    pesos: Sequence[float] | None = None,
) -> tuple[float, float, float]:
    """Diferença média `a - b` e o intervalo de `nivel` (95% por padrão) por bootstrap pareado por grupo.

    `a` e `b` são a métrica de cada pergunta em duas configurações, na mesma ordem, e `grupos` é o
    grupo de cada pergunta (a passagem de origem). Cada reamostra sorteia, com reposição, tantos
    grupos quantos há grupos distintos, e a diferença dela é a média de `a - b` sobre todas as
    perguntas dos grupos sorteados (um grupo sorteado duas vezes entra duas vezes). Devolve
    `(diferença média observada, limite inferior, limite superior)`. Os limites são os percentis `(1 - nivel) / 2` e
    `(1 + nivel) / 2`: 2,5 e 97,5 com o `nivel` de 0,95, 1,25 e 98,75 com 0,975.

    `pesos`, opcional, dá um peso maior que zero a cada pergunta, na mesma ordem: a diferença observada e a de cada
    reamostra passam a ser a soma de peso vezes diferença sobre a soma dos pesos, com o mesmo sorteio. Sem `pesos`,
    todas pesam 1.

    O sorteio é contrato, para a mesma semente dar o mesmo intervalo em
    qualquer implementação: `rng = numpy.random.default_rng(semente)`; os G grupos distintos
    numerados na ordem da primeira aparição em `grupos`; os índices de todas as reamostras de uma
    vez com `rng.integers(0, G, size=(reamostras, G))`; e os limites com `numpy.percentile` padrão
    (interpolação linear) nos percentis do `nivel`. Os padrões `reamostras=10000` e `semente=2027` também fazem
    parte do contrato. Levanta `ValueError` se as três listas não têm o mesmo tamanho ou estão vazias, se o `nivel`
    não está entre 0 e 1, sem os extremos, ou se os `pesos` não são um por pergunta e maiores que zero.
    """
    if not 0 < nivel < 1:
        raise ValueError(f"o nivel do intervalo fica entre 0 e 1, veio {nivel!r}")
    if not len(a) == len(b) == len(grupos):
        raise ValueError(
            f"a, b e grupos precisam ter o mesmo tamanho ({len(a)}, {len(b)}, {len(grupos)})"
        )
    if not len(a):
        raise ValueError("sem perguntas para comparar")
    peso = np.ones(len(a)) if pesos is None else np.asarray(pesos, dtype=float)
    if peso.shape != (len(a),) or not (peso > 0).all():
        raise ValueError("pesos: um por pergunta, todos maiores que zero")
    diferencas = np.asarray(a, dtype=float) - np.asarray(b, dtype=float)
    indice = {g: i for i, g in enumerate(dict.fromkeys(grupos))}
    grupo_de_cada_pergunta = np.array([indice[g] for g in grupos])
    pesadas = diferencas * peso
    soma = np.bincount(grupo_de_cada_pergunta, weights=pesadas, minlength=len(indice))
    peso_do_grupo = np.bincount(grupo_de_cada_pergunta, weights=peso, minlength=len(indice))
    rng = np.random.default_rng(semente)
    sorteados = rng.integers(0, len(indice), size=(reamostras, len(indice)))
    reamostradas = soma[sorteados].sum(axis=1) / peso_do_grupo[sorteados].sum(axis=1)
    # Arredondado: (1 - 0,95) * 50 dá 2,500000000000002, e o intervalo de 95% tem de sair idêntico ao de 2,5.
    cauda = round((1 - nivel) * 50, 10)
    inf, sup = np.percentile(reamostradas, [cauda, 100 - cauda])
    return float(pesadas.sum() / peso.sum()), float(inf), float(sup)
