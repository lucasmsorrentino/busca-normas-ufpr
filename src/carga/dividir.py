"""Divide o texto de um documento em trechos, com sobreposição entre vizinhos.

O tamanho é medido em caracteres: 1.200 caracteres de português dão cerca de
300 tokens no e5-large, longe do limite de 512 mesmo com o título na frente.

Os valores padrão vêm de `MAX_CHARS`, `SOBREPOSICAO` e `MIN_CHARS`, que o manifesto da carga
(`carga.vetorizar`) lê deste módulo: mudar os padrões muda a divisão de quem não a escolhe.

`dividir` recebe as páginas do documento, cada uma `{"pagina": int, "texto": str, ...}` com um
parágrafo por linha, e devolve os trechos na ordem, cada um `{"texto": str, "pagina": int,
"pagina_fim": int}`: `pagina` é a da primeira linha do trecho e `pagina_fim`, a da última.

Há dois modos:

- `"paragrafos"` (o padrão, o da carga de 07/12/2026): a unidade é o parágrafo com até `max_chars`
  caracteres; os maiores são quebrados em frases e, se preciso, em palavras. Um trecho fecha quando
  a próxima unidade não cabe em `max_chars`, e a sobreposição repete só as unidades inteiras do fim
  que cabem em `sobreposicao`. Daí duas características mantidas de propósito, porque os trechos
  da carga de 07/12/2026 foram gerados assim: quando a última unidade passa de `sobreposicao` nada se
  repete, e a unidade nova entra depois da sobreposição sem conferir o máximo, então um trecho pode
  passar de `max_chars`.
- `"frases"`: nenhuma unidade passa de `max_chars - sobreposicao`, para a sobreposição caber sempre.
  Parágrafo maior que isso é quebrado em frases (ponto, ponto e vírgula, dois-pontos, exclamação ou
  interrogação seguido de espaço em branco) e, se a frase ainda for grande, em palavras. Nenhum
  trecho passa de `max_chars`, salvo o que recebe um trecho curto colado (abaixo). A sobreposição é
  sempre texto seguido do fim do trecho anterior: começa pelas unidades inteiras que cabem em
  `sobreposicao`; a primeira que não cabe entra pelas últimas frases que cabem e a busca para na
  primeira frase que não cabe, sem pular nada; se nenhuma frase cabe, entram as últimas palavras,
  cortadas em espaço. Por isso todo trecho se acha inteiro no texto do documento. Sobreposição com
  menos de 40 caracteres, no todo, não entra; com `sobreposicao=0` não há sobreposição.

Nos dois modos, todo parágrafo entra inteiro ou em pedaços seguidos, na ordem, como texto novo de
algum trecho. O trecho com menos de `MIN_CHARS` (80) caracteres, num documento com mais de um, é o
curto, e `curtos` diz o que acontece com ele:

- `"descartar"` (o padrão do código, nos dois modos): o curto sai. Foi a divisão das bases carregadas
  até 25/12/2026, e ela perde o texto do curto.
- `"colar"` (só no modo `"frases"`): nada sai. É a divisão das bases carregadas desde 25/12/2026. O
  curto entra no trecho anterior ou no seguinte, colado com o separador que o texto do trecho já
  usa, e leva só o texto novo: a sobreposição não entra duas vezes no trecho que recebe e todo
  trecho continua a se achar inteiro no texto do documento. Vai para o seguinte quando é o primeiro
  do documento, quando termina em dois-pontos ou quando tem cara de título (não termina em `.`, `;`,
  `!` nem `?`, e o texto anterior termina num desses sinais ou em dois-pontos); nos outros casos, e
  sempre que é o último do documento, vai para o anterior. O trecho que recebe pode passar de
  `max_chars`, em até 2 × 80 caracteres, e é a única exceção ao limite do modo `"frases"`: quando o
  anterior já está nesse limite, o curto vai para o seguinte (se é o último, o fim do anterior passa
  a abrir o trecho dele), e curtos seguidos que vão para o seguinte seguem juntos. Nenhum texto se
  perde, e `pagina` e `pagina_fim` do trecho que recebe cobrem o curto. Um documento que se divide
  em um trecho só não tem o que colar.

No texto do trecho, parágrafos diferentes se separam por quebra de linha; no modo `"frases"`, os
pedaços de um mesmo parágrafo quebrado se separam por um espaço. A exceção é a palavra que não cabe
numa unidade e é cortada no meio: com `curtos="colar"`, os pedaços dela se juntam sem separador, para
o trecho se achar inteiro no documento; com `"descartar"`, se juntam por espaço. Os trechos se cortam
nos mesmos lugares nos dois casos.

Levantam `ValueError`: `modo` fora de `"paragrafos"` e `"frases"`; `curtos` fora de `"descartar"` e
`"colar"`, ou `"colar"` no modo `"paragrafos"`; `max_chars` menor que 1 (a quebra em pedaços não
terminaria); e, no modo `"frases"`, `sobreposicao` negativa ou a partir de `max_chars` (a sobreposição
tomaria o trecho e não sobraria lugar para texto novo).

As regras do modo `"frases"` estão descritas acima.
"""

from __future__ import annotations

import re
from collections import deque
from collections.abc import Iterator
from itertools import count
from typing import NamedTuple

MAX_CHARS = 1200
SOBREPOSICAO = 200
MIN_CHARS = 80
_MIN_PEDACO = 40

MODOS = ("paragrafos", "frases")
CURTOS = ("descartar", "colar")

_FRASE = re.compile(r"(?<=[.;:!?])\s+")


class _Unidade(NamedTuple):
    """Parágrafo inteiro ou pedaço de um parágrafo quebrado, na forma em que entra num trecho."""

    pagina: int
    texto: str
    paragrafo: int  # ordinal do parágrafo de origem no documento
    ordem: int  # ordinal da unidade no documento; os pedaços tirados dela para a sobreposição o mantêm
    emenda: bool = False  # continua, sem separador, a palavra cortada no meio pela unidade anterior


def _unidades(paginas: list[dict], limite: int, emendar: bool = False) -> Iterator[_Unidade]:
    """Parágrafos; os com mais de `limite` caracteres são quebrados em frases e, se preciso, em palavras.

    A palavra que não cabe em `limite` é cortada no meio. Com `emendar`, o pedaço que a continua é marcado, para
    se juntar ao anterior sem separador.
    """
    paragrafos, ordem = count(), count()
    for p in paginas:
        for par in p["texto"].split("\n"):
            par = par.strip()
            if not par:
                continue
            numero = next(paragrafos)
            if len(par) <= limite:
                yield _Unidade(p["pagina"], par, numero, next(ordem))
                continue
            for frase in _FRASE.split(par):
                emenda = False
                while len(frase) > limite:
                    corte = frase.rfind(" ", 0, limite)
                    corte = corte if corte > 0 else limite
                    yield _Unidade(p["pagina"], frase[:corte].strip(), numero, next(ordem), emenda)
                    emenda = emendar and not (frase[corte - 1].isspace() or frase[corte].isspace())
                    frase = frase[corte:].strip()
                if frase:
                    yield _Unidade(p["pagina"], frase, numero, next(ordem), emenda)


def _texto(unidades: list[_Unidade]) -> str:
    """Pedaços do mesmo parágrafo entram por espaço; parágrafos diferentes, separados por quebra de linha.

    A unidade marcada como `emenda` continua a palavra da anterior e entra sem separador.
    """
    partes: list[str] = []
    for anterior, u in zip(unidades, unidades[1:]):
        partes.extend([anterior.texto, "" if u.emenda else " " if u.paragrafo == anterior.paragrafo else "\n"])
    if unidades:
        partes.append(unidades[-1].texto)
    return "".join(partes)


def _comprimento(unidades: list[_Unidade]) -> int:
    """Tamanho contado na montagem, o que `_dividir_frases` acompanha unidade a unidade.

    Conta um separador em cada junção, mesmo na palavra cortada que `_texto` junta sem ele: assim `curtos` não
    muda onde os trechos se cortam. As regras do trecho curto medem o texto montado.
    """
    if not unidades:
        return 0
    return sum(len(u.texto) for u in unidades) + len(unidades) - 1


def _sem_trechos_curtos(trechos: list[dict]) -> list[dict]:
    """Tira os trechos com menos de `MIN_CHARS` caracteres, quando o documento tem mais de um."""
    if len(trechos) > 1:
        return [t for t in trechos if len(t["texto"]) >= MIN_CHARS]
    return trechos


def _ultimas_palavras(texto: str, orcamento: int) -> str:
    """O final de `texto`, com até `orcamento` caracteres, começando depois de um espaço."""
    if len(texto) <= orcamento:
        return texto
    corte = texto.find(" ", len(texto) - orcamento - 1)
    return "" if corte < 0 else texto[corte + 1:]


def _pedacos_finais(u: _Unidade, orcamento: int) -> list[_Unidade]:
    """Últimas frases de `u` que cabem em `orcamento`, até a primeira que não cabe; se nenhuma entra, as últimas palavras.

    As frases entram da última para trás e a busca para na primeira que não cabe: nada se pula, e o
    que volta é texto seguido do parágrafo.
    """
    escolhidas: list[str] = []  # da última frase para trás
    resto = orcamento
    for frase in reversed(_FRASE.split(u.texto)):
        custo = len(frase) + (1 if escolhidas else 0)
        if custo > resto:
            break
        escolhidas.append(frase)
        resto -= custo
    if not escolhidas:
        palavras = _ultimas_palavras(u.texto, orcamento)
        if not palavras:
            return []
        escolhidas = [palavras]
    return [_Unidade(u.pagina, texto, u.paragrafo, u.ordem) for texto in reversed(escolhidas)]


def _sobreposicao(unidades: list[_Unidade], orcamento: int) -> list[_Unidade]:
    """Parte do fim do trecho, em até `orcamento` caracteres, para repetir no trecho seguinte.

    De trás para frente, as unidades entram inteiras enquanto cabem. A primeira que não cabe entra
    pelas últimas frases que cabem e, se nenhuma entra, pelas últimas palavras; ali a busca para.
    Nada se pula: o que volta é sempre um sufixo do trecho.
    """
    mantidas: list[_Unidade] = []
    resto = orcamento
    for u in reversed(unidades):
        custo = len(u.texto) + (1 if mantidas else 0)
        if custo > resto:
            return _pedacos_finais(u, resto - (1 if mantidas else 0)) + mantidas
        mantidas.insert(0, u)
        resto -= custo
    return mantidas


def _dividir_paragrafos(paginas: list[dict], max_chars: int, sobreposicao: int) -> list[dict]:
    trechos: list[dict] = []
    acumulado: list[tuple[int, str, bool]] = []  # (página, texto, é novo neste trecho)
    tamanho = 0

    def fechar() -> None:
        if any(novo for _, _, novo in acumulado):
            trechos.append(
                {
                    "texto": "\n".join(t for _, t, _ in acumulado),
                    "pagina": acumulado[0][0],
                    "pagina_fim": acumulado[-1][0],
                }
            )

    for u in _unidades(paginas, max_chars):
        pagina, unidade = u.pagina, u.texto
        if acumulado and tamanho + len(unidade) + 1 > max_chars:
            fechar()
            manter: list[tuple[int, str, bool]] = []
            soma = 0
            for p, t, _ in reversed(acumulado):
                if soma + len(t) + 1 > sobreposicao:
                    break
                manter.insert(0, (p, t, False))
                soma += len(t) + 1
            acumulado, tamanho = manter, soma
        acumulado.append((pagina, unidade, True))
        tamanho += len(unidade) + 1
    if acumulado:
        fechar()

    return _sem_trechos_curtos(trechos)


def _trecho(repetidas: list[_Unidade], novas: list[_Unidade]) -> dict:
    """O trecho montado das unidades: a sobreposição na frente, o texto novo atrás."""
    unidades = [*repetidas, *novas]
    return {"texto": _texto(unidades), "pagina": unidades[0].pagina, "pagina_fim": unidades[-1].pagina}


def _vai_para_o_anterior(curto: _Unidade, anterior: _Unidade) -> bool:
    """Diz se o trecho curto, que não é o primeiro nem o último do documento, vai para o anterior.

    Vai para o seguinte quando termina em dois-pontos ou quando tem cara de título: não termina em `.`, `;`,
    `!` nem `?`, e a última unidade do trecho de antes termina num desses sinais ou em dois-pontos.
    """
    if curto.texto[-1] == ":":
        return False
    return curto.texto[-1] in ".;!?" or anterior.texto[-1] not in ".;!?:"


def _sem_repetidas(repetidas: list[_Unidade], novas: list[_Unidade]) -> list[_Unidade]:
    """O começo da sobreposição que não é texto do curto colado no trecho que a recebe.

    `repetidas` é a sobreposição de um trecho, tirada do fim do que veio antes dele, e `novas`, o texto que
    entra depois dela. Sai tudo o que é das unidades de `novas`, inteiras ou em pedaços (várias frases de um
    mesmo parágrafo, ou o fim cortado em palavras); o que sobra é de antes delas e fica na frente.
    """
    return [r for r in repetidas if r.ordem < novas[0].ordem]


def _colar_curtos(trechos: list[tuple[list[_Unidade], list[_Unidade]]],
                  max_chars: int) -> list[tuple[list[_Unidade], list[_Unidade]]]:
    """Os trechos curtos somem, cada um colado no trecho vizinho, sobre as unidades.

    O curto (menos de `MIN_CHARS` caracteres, num documento com mais de um trecho) vai para o anterior,
    salvo quando é o primeiro do documento, quando termina em dois-pontos ou quando tem cara de título:
    então vai para o seguinte. O último vai sempre para o anterior. O que vai para o seguinte leva só o
    texto novo e não repete a sobreposição; curtos seguidos que vão para o seguinte seguem juntos até
    achar quem os receba. O trecho que recebe fica com até `max_chars` mais 2 × 80 caracteres; quando o
    anterior já está nesse limite, o curto vai para o seguinte e, se é o último, o fim do anterior passa
    a abrir o trecho dele.
    """
    limite = max_chars + 2 * MIN_CHARS
    saida: list[tuple[list[_Unidade], list[_Unidade]]] = []
    fila = deque(trechos)
    while fila:
        repetidas, novas = fila.popleft()
        # Um curto que recebeu outro volta a ser avaliado, agora com o texto dele.
        while True:
            if len(_texto([*repetidas, *novas])) >= MIN_CHARS or not (saida or fila):
                saida.append((repetidas, novas))
                break
            if saida and (not fila or _vai_para_o_anterior(novas[-1], saida[-1][1][-1])):
                if len(_texto([*saida[-1][0], *saida[-1][1], *novas])) <= limite:
                    saida[-1] = (saida[-1][0], [*saida[-1][1], *novas])
                    break
                if not fila:
                    # É o último e o anterior está no limite: o fim do anterior passa a abrir este trecho.
                    anteriores, do_anterior = saida.pop()
                    movidas: list[_Unidade] = []
                    while do_anterior and len(_texto([*movidas, *novas])) < MIN_CHARS:
                        movidas.insert(0, do_anterior.pop())
                    if do_anterior:
                        saida.append((anteriores, do_anterior))
                    novas = [*movidas, *novas]
                    repetidas = _sem_repetidas(repetidas, novas)
                    continue
            # Vai para o seguinte.
            repetidas_do_seguinte, novas_do_seguinte = fila.popleft()
            repetidas, novas = _sem_repetidas(repetidas_do_seguinte, novas), [*novas, *novas_do_seguinte]
    return saida


def _dividir_frases(paginas: list[dict], max_chars: int, sobreposicao: int, curtos: str) -> list[dict]:
    trechos: list[tuple[list[_Unidade], list[_Unidade]]] = []  # (sobreposição, texto novo)
    atual: list[_Unidade] = []
    repetidas = 0  # quantas unidades do começo de `atual` são sobreposição
    tamanho = 0

    for u in _unidades(paginas, max_chars - sobreposicao, emendar=curtos == "colar"):
        if atual and tamanho + 1 + len(u.texto) > max_chars:
            trechos.append((atual[:repetidas], atual[repetidas:]))
            # A sobreposição deixa lugar para a unidade que não coube e para o separador dela.
            repetido = _sobreposicao(atual, min(sobreposicao, max_chars - len(u.texto) - 1))
            # O mínimo vale para a sobreposição inteira: menor que isso, nada dela entra.
            repetido = repetido if _comprimento(repetido) >= _MIN_PEDACO else []
            atual, repetidas, tamanho = repetido, len(repetido), _comprimento(repetido)
        tamanho += len(u.texto) + (1 if atual else 0)
        atual.append(u)
    if atual:
        trechos.append((atual[:repetidas], atual[repetidas:]))

    if curtos == "descartar":
        return _sem_trechos_curtos([_trecho(r, n) for r, n in trechos])
    return [_trecho(r, n) for r, n in _colar_curtos(trechos, max_chars)]


def dividir(paginas: list[dict], max_chars: int = MAX_CHARS, sobreposicao: int = SOBREPOSICAO,
            modo: str = "paragrafos", curtos: str = "descartar") -> list[dict]:
    """Divide as páginas de um documento em trechos, com sobreposição entre vizinhos.

    `max_chars` é o tamanho máximo de cada trecho e `sobreposicao`, quanto do fim de um trecho pode se
    repetir no começo do seguinte. `modo` escolhe a regra: `"paragrafos"` (o padrão) ou `"frases"`.
    `curtos` diz o que acontece com o trecho curto: `"descartar"` (o padrão) ou `"colar"`, só no modo
    `"frases"`. As regras, os dois modos e os erros levantados estão descritos no início do módulo.
    """
    if modo not in MODOS:
        raise ValueError(f"modo desconhecido: {modo!r}; use um de {', '.join(MODOS)}")
    if curtos not in CURTOS:
        raise ValueError(f"curtos desconhecido: {curtos!r}; use um de {', '.join(CURTOS)}")
    if curtos == "colar" and modo != "frases":
        raise ValueError("curtos colar só vale no modo frases")
    if max_chars < 1:
        raise ValueError(f"max_chars deve ser pelo menos 1, não {max_chars}")
    if modo == "frases":
        if not 0 <= sobreposicao < max_chars:
            raise ValueError(
                f"no modo frases, sobreposicao deve ficar entre 0 e max_chars - 1, não {sobreposicao}"
            )
        return _dividir_frases(paginas, max_chars, sobreposicao, curtos)
    return _dividir_paragrafos(paginas, max_chars, sobreposicao)
