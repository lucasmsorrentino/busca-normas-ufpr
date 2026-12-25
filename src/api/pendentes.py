"""Resoluções publicadas na SOC que ainda não estão no grafo.

Duas partes:

- a **coleta** (`python -m api.pendentes`): pega no grafo a data de publicação mais recente entre os documentos
  dos conselhos (o corte), lê a listagem pública de resoluções da SOC, que vem da mais nova para a mais antiga,
  só até passar do corte, tira de cada título a chave da norma (tipo, número, sufixo, ano e conselho, a mesma
  regra do `/norma`), tira as que já estão no grafo e grava o resultado num arquivo JSON;
- a **consulta** (`filtrar`), que a rota `GET /pendentes` usa para servir esse arquivo com filtros.

O corte volta `MARGEM_DIAS` antes da data mais recente do grafo, para pegar resolução do mesmo período que
tenha ficado de fora da carga. Assim a coleta lê poucas páginas (as publicadas depois da última carga) e a lista
traz só o que ainda não foi ingerido. A listagem da SOC só traz a data de publicação; a de aprovação fica no PDF.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import tempfile
import threading
import time
from collections.abc import Callable, Iterable
from datetime import UTC, date, datetime, timedelta
from html.parser import HTMLParser
from pathlib import Path
from typing import Any
from urllib.request import Request, urlopen

from grafo.normas import Chave, chave_do_titulo

URL_SOC = "https://soc.ufpr.br/"
CAMINHO_PADRAO = "data/pendentes.json"
PAUSA_S = 1.0  # entre uma página e outra, para não pesar no site da SOC
TEMPO_MAX_S = 30
MAX_PAGINAS = 1000  # trava contra um total de páginas absurdo
MARGEM_DIAS = 30
IDADE_MAX_S = 3600  # a rota refaz a coleta quando o retrato passa de 1 hora
ESPERA_APOS_FALHA_S = 300  # depois de uma coleta que falha, os pedidos servem o anterior por cinco minutos
LIMITE_PADRAO = 20
LIMITE_MAXIMO = 200
TIPOS = ("resolucao", "instrucao_normativa")
CONSELHOS = ("CEPE", "COUN", "COPLAD", "CONCUR")

# Uma linha só, com todos os títulos e a data mais recente: o limite de linhas do leitor da API não corta.
CY_TITULOS_DOS_CONSELHOS = """
MATCH (d:Documento:Conselho)
RETURN collect(d.titulo) AS titulos, max(CASE WHEN d.data =~ '[0-9]{4}-[0-9]{2}-[0-9]{2}' THEN d.data END) AS ultima"""


def url_da_pagina(pagina: int, raiz: str = URL_SOC) -> str:
    """Endereço de uma página da listagem de resoluções, da mais nova para a mais antiga."""
    caminho = "" if pagina == 1 else f"page/{pagina}/"
    return f"{raiz}{caminho}?s=&post_type=resolucoes&orderby=date&order=desc"


# elementos vazados: não têm fechamento, e na forma <br /> o parser avisa abertura e fechamento
VAZADOS = frozenset({"area", "base", "br", "col", "embed", "hr", "img",
                     "input", "link", "meta", "param", "source", "track", "wbr"})


class _LeitorDaListagem(HTMLParser):
    """Lê os blocos `div.titulo`, `div.data_de_publicacao` e `div.resumo` e o texto da paginação."""

    def __init__(self):
        super().__init__()
        self.itens: list[dict[str, str]] = []
        self.vazio = False
        self.paginacao = ""
        self.campo: str | None = None
        self.profundidade = 0
        self.em_pages = False  # dentro de `span.pages` («Página 1 de 214»), na paginação

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        classes = (attrs.get("class") or "").split()  # atributo sem valor chega como None
        if "search-no-results" in classes:
            self.vazio = True
        if tag == "br":
            self.handle_data(" ")
        if self.campo == "wp-pagenavi" and "pages" in classes:
            self.em_pages = True
        if self.campo and tag not in VAZADOS:
            self.profundidade += 1
        elif tag == "div":
            for classe in ("titulo", "data_de_publicacao", "resumo", "wp-pagenavi"):
                if classe in classes:
                    self.campo = classe
                    self.profundidade = 1
                    if classe == "titulo":
                        self.itens.append({"titulo": "", "link": "", "data": "", "ementa": ""})
                    break
        if self.campo == "titulo" and tag == "a" and self.itens:
            self.itens[-1]["titulo"] = attrs.get("title") or ""
            self.itens[-1]["link"] = attrs.get("href") or ""

    def handle_endtag(self, tag):
        self.em_pages = False
        if self.campo:
            self.profundidade -= 1
            if self.profundidade == 0:
                self.campo = None

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)
        if tag not in VAZADOS:
            self.handle_endtag(tag)

    def handle_data(self, data):
        if self.campo == "wp-pagenavi":
            if self.em_pages:
                self.paginacao += data
        elif self.itens and self.campo == "data_de_publicacao":
            self.itens[-1]["data"] += data
        elif self.itens and self.campo == "resumo":
            self.itens[-1]["ementa"] += data


class FormatoInesperado(Exception):
    """A página da SOC não tem a forma esperada (o tema do site mudou)."""


def ler_pagina(html: str) -> tuple[list[dict[str, str]], int]:
    """Os itens de uma página da listagem e o total de páginas.

    Cada item: `titulo`, `link` (do PDF), `data_publicacao` (ISO) e `ementa`. Página sem itens e com a marca
    de busca vazia devolve `([], 0)`. Levanta `FormatoInesperado` se não houver itens nem a marca, ou se um
    item vier sem título, link ou data.
    """
    leitor = _LeitorDaListagem()
    leitor.feed(html)
    if not leitor.itens:
        if leitor.vazio:
            return [], 0
        raise FormatoInesperado("página sem resoluções e sem a marca de busca vazia")
    itens = []
    for item in leitor.itens:
        data = re.search(r"Publicada em\s*(\d{2}/\d{2}/\d{4})", item["data"])
        if not data or not item["titulo"] or not item["link"]:
            raise FormatoInesperado(f"item fora do formato: {item['titulo'] or '(sem título)'}")
        itens.append({
            "titulo": " ".join(item["titulo"].split()),
            "link": item["link"],
            "data_publicacao": datetime.strptime(data.group(1), "%d/%m/%Y").date().isoformat(),
            "ementa": " ".join(item["ementa"].split()),
        })
    total = re.search(r"P[áa]gina\s+\d+\s+de\s+(\d+)", leitor.paginacao)
    return itens, int(total.group(1)) if total else 1


def _numero(chave: Chave) -> str:
    return f"{chave.numero}-{chave.sufixo}" if chave.sufixo else str(chave.numero)


def comparar(itens: Iterable[dict[str, str]], no_grafo: set[Chave]) -> tuple[list[dict[str, Any]], int]:
    """Os itens da SOC cuja chave não está no grafo, e quantos títulos não formam chave.

    Cada pendente ganha `conselho`, `tipo_norma`, `numero` (com o sufixo, «97-A») e `ano`. A mesma chave
    repetida na listagem (retificação, cópia) entra uma vez só, a primeira (a mais nova).
    """
    pendentes, vistas, sem_chave = [], set(), 0
    for item in itens:
        chave = chave_do_titulo(item["titulo"])
        if chave is None or chave.orgao is None:
            sem_chave += 1
            continue
        if chave in no_grafo or chave in vistas:
            continue
        vistas.add(chave)
        pendentes.append({
            "conselho": chave.orgao, "tipo_norma": chave.tipo, "numero": _numero(chave), "ano": chave.ano,
            "titulo": item["titulo"], "data_publicacao": item["data_publicacao"], "ementa": item["ementa"],
            "link_pdf": item["link"],
        })
    return pendentes, sem_chave


def chaves_no_grafo(leitor) -> tuple[set[Chave], str | None]:
    """As chaves dos documentos dos conselhos que estão no grafo e a data de publicação mais recente deles.

    A data é a ISO (`aaaa-mm-dd`) mais nova entre os documentos que a têm, ou None se nenhum tem.
    """
    lidas = leitor.ler(CY_TITULOS_DOS_CONSELHOS, {})
    linha = lidas.linhas[0] if lidas.linhas else {}
    chaves = {chave for titulo in linha.get("titulos") or [] if (chave := chave_do_titulo(titulo or "")) is not None}
    return chaves, linha.get("ultima")


def corte_da_coleta(ultima_no_grafo: str | None, desde: str | None = None) -> str | None:
    """A data de publicação a partir da qual a coleta lê: `desde`, se dado; senão a última do grafo menos a margem."""
    if desde:
        return desde
    if ultima_no_grafo is None:
        return None
    return (date.fromisoformat(ultima_no_grafo) - timedelta(days=MARGEM_DIAS)).isoformat()


def baixar(url: str) -> str:
    """O HTML de uma página da SOC."""
    pedido = Request(url, headers={"User-Agent": "ufpr-graphrag/1.0 (lista de pendentes)"})
    with urlopen(pedido, timeout=TEMPO_MAX_S) as resposta:
        return resposta.read().decode("utf-8", errors="replace")


def coletar(
    leitor, baixar: Callable[[str], str] = baixar, dormir: Callable[[float], None] = time.sleep,
    agora: Callable[[], datetime] = lambda: datetime.now(UTC), raiz: str = URL_SOC, desde: str | None = None,
) -> dict[str, Any]:
    """Lê a listagem da SOC até passar do corte e devolve o retrato: quando, de onde, quanto e quais pendentes.

    A listagem vem da mais nova para a mais antiga: a leitura para na primeira página que chega a uma data
    anterior ao corte. Sem corte (grafo sem datas e sem `desde`), lê a listagem inteira.
    """
    no_grafo, ultima = chaves_no_grafo(leitor)
    corte = corte_da_coleta(ultima, desde)
    itens, total = ler_pagina(baixar(url_da_pagina(1, raiz)))
    if total > MAX_PAGINAS:
        raise FormatoInesperado(f"total de páginas fora do esperado: {total}")
    lidas = 1
    while lidas < total and not (corte and itens and itens[-1]["data_publicacao"] < corte):
        lidas += 1
        dormir(PAUSA_S)
        novos, _ = ler_pagina(baixar(url_da_pagina(lidas, raiz)))
        itens.extend(novos)
    if corte:
        itens = [item for item in itens if item["data_publicacao"] >= corte]
    pendentes, sem_chave = comparar(itens, no_grafo)
    pendentes.sort(key=lambda item: item["data_publicacao"], reverse=True)
    return {
        "gerado_em": agora().isoformat(timespec="seconds"),
        "fonte": raiz,
        "ultima_no_grafo": ultima,
        "corte": corte,
        "paginas_lidas": lidas,
        "publicadas_na_soc": len(itens),
        "titulos_sem_chave": sem_chave,
        "no_grafo": len(no_grafo),
        "pendentes": pendentes,
    }


def gravar(retrato: dict[str, Any], caminho: Path) -> None:
    """Grava o retrato de uma vez: a API nunca lê um arquivo pela metade."""
    caminho.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=caminho.parent, delete=False, suffix=".tmp") as tmp:
        json.dump(retrato, tmp, ensure_ascii=False, indent=1)
    os.replace(tmp.name, caminho)


def ler_retrato(caminho: Path) -> dict[str, Any] | None:
    """O retrato gravado, ou None se ainda não houver."""
    try:
        return json.loads(caminho.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return None


def filtrar(retrato: dict[str, Any], conselho: str | None = None, tipo: str | None = None,
            desde: str | None = None, limite: int = LIMITE_PADRAO) -> dict[str, Any]:
    """Os pendentes do retrato com os filtros, dos mais novos para os mais antigos.

    `conselho` não diferencia caixa («cep» vale «CEPE»); `desde` é uma data ISO e compara com a data de
    publicação; `limite` corta a lista, mas `total` conta todos os que passaram nos filtros.
    """
    conselho = (conselho or "").strip().upper() or None
    if conselho == "CEP":
        conselho = "CEPE"
    achados = [
        item for item in retrato["pendentes"]
        if (conselho is None or item["conselho"] == conselho)
        and (tipo is None or item["tipo_norma"] == tipo)
        and (desde is None or item["data_publicacao"] >= desde)
    ]
    return {"gerado_em": retrato["gerado_em"], "base_atualizada_ate": retrato.get("ultima_no_grafo"),
            "corte": retrato.get("corte"), "total": len(achados), "pendentes": achados[:limite]}


class Retrato:
    """O retrato servido pela API, refeito na hora quando passa de `idade_max_s`.

    Num pedido, se o arquivo não existe ou é mais velho que `idade_max_s`, refaz a coleta (com trava, para
    dois pedidos ao mesmo tempo não coletarem duas vezes) e grava. Se a coleta falhar, serve o retrato
    anterior com `aviso`, e por `ESPERA_APOS_FALHA_S` os pedidos seguintes servem esse mesmo retrato sem coletar
    de novo; passada a espera, a coleta volta. A espera também acaba se o relógio recuar para antes da falha.
    Sem retrato anterior, levanta a falha, a cada pedido.
    """

    def __init__(self, leitor, caminho: Path, idade_max_s: float = IDADE_MAX_S, coletar=coletar,
                 relogio: Callable[[], float] = time.time):
        self.leitor, self.caminho, self.idade_max_s = leitor, Path(caminho), idade_max_s
        self._coletar, self._relogio = coletar, relogio
        self._trava = threading.Lock()
        self._falha: tuple[float, str] | None = None  # hora e aviso da última coleta que falhou (só em memória)

    def _velho(self) -> bool:
        try:
            return self._relogio() - self.caminho.stat().st_mtime > self.idade_max_s
        except FileNotFoundError:
            return True

    def _na_espera(self) -> bool:
        return self._falha is not None and 0 <= self._relogio() - self._falha[0] < ESPERA_APOS_FALHA_S

    def atual(self) -> dict[str, Any]:
        if self._velho():
            with self._trava:
                if self._velho():  # outro pedido pode ter refeito enquanto este esperava
                    if self._na_espera():
                        anterior = ler_retrato(self.caminho)
                        if anterior is not None:
                            return {**anterior, "aviso": self._falha[1]}
                    try:
                        gravar(self._coletar(self.leitor), self.caminho)
                    except Exception as erro:  # noqa: BLE001 (a SOC fora do ar não derruba a rota)
                        anterior = ler_retrato(self.caminho)
                        if anterior is None:
                            raise
                        aviso = f"não foi possível atualizar a lista agora ({type(erro).__name__})"
                        self._falha = (self._relogio(), aviso)
                        return {**anterior, "aviso": aviso}
                    self._falha = None
        return ler_retrato(self.caminho)


def caminho_do_ambiente() -> Path:
    return Path(os.environ.get("API_PENDENTES") or CAMINHO_PADRAO)


def main(argv: list[str] | None = None) -> int:
    """`python -m api.pendentes [--saida CAMINHO]`: coleta e grava o retrato."""
    from api.leitor import (
        Leitor,  # só a coleta precisa do banco; a consulta lê o arquivo
    )

    partes = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    partes.add_argument("--saida", type=Path, default=caminho_do_ambiente())
    partes.add_argument("--desde", type=lambda v: date.fromisoformat(v).isoformat(), default=None,
                        help="corte manual (aaaa-mm-dd); sem ele, a última data do grafo menos a margem")
    args = partes.parse_args(argv)
    leitor = Leitor.do_ambiente(tempo_max_s=60.0, max_linhas=50_000)
    retrato = coletar(leitor, desde=args.desde)
    gravar(retrato, args.saida)
    print(f"{len(retrato['pendentes'])} pendentes de {retrato['publicadas_na_soc']} publicadas desde "
          f"{retrato['corte']} ({retrato['paginas_lidas']} páginas lidas); gravado em {args.saida}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
