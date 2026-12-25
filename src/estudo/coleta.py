"""Coleta a listagem inteira de resoluções da SOC e os PDFs dos atos.

`python -m estudo coletar [--saida PASTA] [--paginas N] [--sem-pdf]` lê a listagem pública da primeira à última
página, com o leitor de `api.pendentes`, e depois baixa os PDFs. Na pasta de saída ficam:

- `itens.jsonl`: um ato por linha (`titulo`, `data_publicacao`, `url_pdf`, `ementa` e `pagina_da_listagem`);
- `pdf/<sha1 do url_pdf>.pdf`;
- `coleta.json`: começo, fim, total de páginas, páginas lidas, itens, PDFs baixados, o `sha256` de cada um, as
  falhas com o motivo, os endereços dos PDFs sem a marca do fim (`pdfs_sem_fim`) e o `User-Agent` usado. `fim`
  vazio quer dizer que a rodada não chegou ao fim;
- `paginas/<número>.html`: cada página da listagem como veio, que é o que permite retomar.

Rodar de novo na mesma pasta retoma: página e PDF já gravados não são pedidos outra vez. Por isso a pasta guarda o
retrato de quando cada página foi lida: para uma coleta nova, com os atos publicados depois, use uma pasta vazia.

Os PDFs baixados são todos os que estão gravados na pasta, também os de rodadas anteriores.

Entre o fim de um pedido e o começo do seguinte passa pelo menos 1 segundo, e só se baixa de `https://soc.ufpr.br/`.

Um PDF que falha fica nas falhas e a coleta segue. Dez falhas seguidas de conexão, de tempo ou HTTP 5xx, sem um PDF
baixado entre elas, valem por site fora do ar: a coleta para com `fim` vazio, e rodar de novo retoma. Não entram na
conta o 404 e os outros 4xx, a resposta que não é PDF e o endereço de outro site.

PDF cortado não tem a marca `%%EOF` nos últimos 1.024 bytes, tirados os brancos e os NUL do fim. O que chega assim é
pedido mais uma vez, uma só, com o mesmo intervalo. Fica gravado o segundo, se for um PDF com a marca; senão, ou se o
segundo pedido falhar, fica o primeiro, como veio, e isso não entra nas falhas nem na conta do site fora do ar. Os
gravados sem a marca, também os que já estavam no disco, vão para `pdfs_sem_fim`.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
import time
from collections.abc import Callable
from datetime import UTC, datetime
from http.client import HTTPException
from pathlib import Path
from typing import Any
from urllib.error import HTTPError
from urllib.parse import quote
from urllib.request import BaseHandler, HTTPRedirectHandler, Request, build_opener

from api.pendentes import MAX_PAGINAS, URL_SOC, FormatoInesperado, ler_pagina, url_da_pagina

USER_AGENT = "coletor-de-resolucoes/1.0"
INTERVALO_S = 1.0
TEMPO_MAX_S = 30
# falhas seguidas de conexão, de tempo ou HTTP 5xx, sem um PDF baixado entre elas, que valem por site fora do ar
FALHAS_SEGUIDAS_DE_QUEDA = 10
# o que um endereço já pode trazer; o resto (acento, espaço) é codificado antes de sair
SEM_CODIFICAR = ":/?#[]@!$&'()*+,;=%"
# a marca do fim de um PDF, até onde do fim ela é procurada, e a sobra que pode vir depois dela
MARCA_DO_FIM = b"%%EOF"
BYTES_DO_FIM = 1024
BRANCOS_E_NUL = b"\x00\t\n\x0b\x0c\r "


def pasta_padrao() -> Path:
    """`<GRAPHRAG_DADOS>/estudo/bruto`; sem a variável, a pasta `data/` da raiz do repositório.

    O pacote pode estar na raiz ou dentro de `src/`: nos dois casos a raiz é a do repositório. Uma pasta `src` com
    `.git` é o próprio repositório, clonado com esse nome.
    """
    raiz = Path(__file__).resolve().parents[1]
    if raiz.name == "src" and not (raiz / ".git").exists():  # pacotes dentro de `src/`
        raiz = raiz.parent
    return Path(os.environ.get("GRAPHRAG_DADOS") or raiz / "data") / "estudo" / "bruto"


class _SoNaSoc(HTTPRedirectHandler):
    """Segue o redirecionamento que fica na SOC, depois do intervalo; o que sai dela é recusado."""

    def __init__(self, dormir: Callable[[float], None]):
        self.dormir = dormir

    def redirect_request(self, pedido, resposta, codigo, mensagem, cabecalhos, destino):
        if not destino.startswith(URL_SOC):
            raise HTTPError(pedido.full_url, codigo, f"redirecionamento para fora de {URL_SOC}", cabecalhos, resposta)
        self.dormir(INTERVALO_S)
        return super().redirect_request(pedido, resposta, codigo, mensagem, cabecalhos, destino)


def baixar(url: str, *, transporte: BaseHandler | None = None,
           dormir: Callable[[float], None] = time.sleep) -> bytes:
    """O corpo da resposta a um pedido à SOC. `transporte` troca a rede por baixo do `urllib`."""
    abridor = build_opener(_SoNaSoc(dormir), *([transporte] if transporte else []))
    abridor.addheaders = [("User-Agent", USER_AGENT)]
    with abridor.open(Request(quote(url, safe=SEM_CODIFICAR)), timeout=TEMPO_MAX_S) as resposta:
        return resposta.read()


def tem_marca_do_fim(conteudo: bytes) -> bool:
    """Se o PDF tem a marca `%%EOF` nos últimos 1.024 bytes, tirados os brancos e os NUL do fim."""
    return MARCA_DO_FIM in conteudo.rstrip(BRANCOS_E_NUL)[-BYTES_DO_FIM:]


def _e_pdf(conteudo: bytes) -> bool:
    return b"%PDF-" in conteudo[:1024]  # o formato aceita algum lixo antes da marca


def _gravar(caminho: Path, conteudo: bytes) -> None:
    """Grava de uma vez: uma queda no meio não deixa arquivo pela metade, que a retomada daria por pronto."""
    caminho.parent.mkdir(parents=True, exist_ok=True)
    provisorio = caminho.with_name(caminho.name + ".tmp")
    provisorio.write_bytes(conteudo)
    os.replace(provisorio, caminho)


def _motivo(erro: Exception) -> str:
    return f"{type(erro).__name__}: {erro}"


def _indica_queda(erro: Exception) -> bool:
    """Se a falha é de site fora do ar, e não de um endereço só (404 e os outros 4xx)."""
    if isinstance(erro, HTTPError):
        return erro.code >= 500
    return isinstance(erro, (OSError, HTTPException))


class _Coleta:
    """O que uma rodada já juntou, e o intervalo entre os pedidos dela."""

    def __init__(self, saida: Path, baixar: Callable[[str], bytes], dormir: Callable[[float], None],
                 relogio: Callable[[], float], agora: Callable[[], datetime]):
        self.saida = saida
        self._baixar, self._dormir, self._relogio, self._agora = baixar, dormir, relogio, agora
        self._fim_do_ultimo: float | None = None
        anterior = saida / "coleta.json"
        comeco = json.loads(anterior.read_text(encoding="utf-8"))["comeco"] if anterior.exists() else None
        self.comeco = comeco or self._hora()
        self.total = self.lidas = 0
        self.itens: list[dict[str, Any]] = []
        self.vistos: set[tuple[str, ...]] = set()
        self.sha256: dict[str, str] = {}
        self.sem_fim: list[str] = []
        self.falhas: list[dict[str, str]] = []
        self.falhas_seguidas = 0

    def _hora(self) -> str:
        return self._agora().isoformat(timespec="seconds")

    def pedir(self, url: str) -> bytes:
        if self._fim_do_ultimo is not None:
            falta = self._fim_do_ultimo + INTERVALO_S - self._relogio()
            if falta > 0:
                self._dormir(falta)
        try:
            return self._baixar(url)
        finally:
            self._fim_do_ultimo = self._relogio()

    def ler(self, numero: int) -> None:
        """Junta os atos de uma página, do disco se ela já foi lida. Só guarda a página que o leitor aceita."""
        guardada = self.saida / "paginas" / f"{numero}.html"
        url = url_da_pagina(numero)
        try:
            corpo = guardada.read_bytes() if guardada.exists() else self.pedir(url)
            itens, total = ler_pagina(corpo.decode("utf-8", errors="replace"))
            if not itens:
                raise FormatoInesperado(f"a página {numero} da listagem veio sem resoluções")
            if total > MAX_PAGINAS:
                raise FormatoInesperado(f"total de páginas fora do esperado: {total}")
        except (OSError, HTTPException, FormatoInesperado) as erro:
            self.falhas.append({"url": url, "motivo": _motivo(erro)})
            raise
        if not guardada.exists():
            _gravar(guardada, corpo)
        self.total = max(self.total, total)
        self.lidas = numero
        for item in itens:
            ato = (item["titulo"], item["data_publicacao"], item["link"], item["ementa"])
            if ato in self.vistos:  # a listagem andou entre duas rodadas e o ato apareceu em duas páginas
                continue
            self.vistos.add(ato)
            self.itens.append({"titulo": item["titulo"], "data_publicacao": item["data_publicacao"],
                               "url_pdf": item["link"], "ementa": item["ementa"], "pagina_da_listagem": numero})

    def _pedir_de_novo(self, url: str, primeiro: bytes) -> bytes:
        """O PDF de um segundo pedido, se ele vier inteiro; senão, o primeiro. O que der errado aqui não é falha."""
        try:
            segundo = self.pedir(url)
        except Exception:  # noqa: BLE001 (já há o primeiro, que fica)
            return primeiro
        return segundo if _e_pdf(segundo) and tem_marca_do_fim(segundo) else primeiro

    def guardar_pdf(self, url: str, so_o_gravado: bool = False) -> None:
        """Grava o PDF, se ainda não estiver gravado; o que der errado no pedido entra nas falhas.

        Com `so_o_gravado`, nada é pedido: só se registra o que já está no disco.
        """
        caminho = self.saida / "pdf" / f"{hashlib.sha1(url.encode()).hexdigest()}.pdf"
        if caminho.exists():
            conteudo = caminho.read_bytes()
        elif so_o_gravado:
            return
        elif not url.startswith(URL_SOC):
            self.falhas.append({"url": url, "motivo": f"fora de {URL_SOC}: não foi pedido"})
            return
        else:
            try:
                conteudo = self.pedir(url)
            except Exception as erro:  # noqa: BLE001 (um PDF que falha não derruba a coleta)
                self.falhas.append({"url": url, "motivo": _motivo(erro)})
                if _indica_queda(erro):
                    self.falhas_seguidas += 1
                    if self.falhas_seguidas >= FALHAS_SEGUIDAS_DE_QUEDA:
                        raise ConnectionError(f"a SOC parece fora do ar, com {self.falhas_seguidas} falhas seguidas "
                                              f"ao baixar PDF; a última foi {_motivo(erro)}") from erro
                return
            if not _e_pdf(conteudo):
                self.falhas.append({"url": url, "motivo": "a resposta não é um PDF"})
                return
            self.falhas_seguidas = 0
            if not tem_marca_do_fim(conteudo):
                conteudo = self._pedir_de_novo(url, conteudo)
            _gravar(caminho, conteudo)
        self.sha256[url] = hashlib.sha256(conteudo).hexdigest()
        if not tem_marca_do_fim(conteudo):
            self.sem_fim.append(url)

    def registrar(self, fim: bool = False) -> dict[str, Any]:
        """Grava `itens.jsonl` e `coleta.json` com o que há até aqui, e devolve o segundo."""
        linhas = "".join(json.dumps(item, ensure_ascii=False) + "\n" for item in self.itens)
        _gravar(self.saida / "itens.jsonl", linhas.encode("utf-8"))
        resumo = {
            "comeco": self.comeco,
            "fim": self._hora() if fim else None,
            "total_de_paginas": self.total,
            "paginas_lidas": self.lidas,
            "itens": len(self.itens),
            "pdfs_baixados": len(self.sha256),
            "sha256_dos_pdfs": self.sha256,
            "pdfs_sem_fim": self.sem_fim,
            "falhas": self.falhas,
            "user_agent": USER_AGENT,
        }
        _gravar(self.saida / "coleta.json", json.dumps(resumo, ensure_ascii=False, indent=1).encode("utf-8"))
        return resumo


def coletar(saida: Path, *, paginas: int | None = None, sem_pdf: bool = False,
            baixar: Callable[[str], bytes] = baixar, dormir: Callable[[float], None] = time.sleep,
            relogio: Callable[[], float] = time.perf_counter,
            agora: Callable[[], datetime] = lambda: datetime.now(UTC)) -> dict[str, Any]:
    """Grava a coleta em `saida` e devolve o que foi para o `coleta.json`.

    `paginas` lê só as primeiras páginas, e `sem_pdf` não baixa PDF. Falha de um PDF entra em `falhas`. Página da
    listagem que não vem ou não tem a forma esperada derruba a coleta (`OSError`, `HTTPException` ou
    `FormatoInesperado`), e o site fora do ar durante os PDFs também (`ConnectionError`), com o que já veio guardado
    para a retomada.
    """
    rodada = _Coleta(Path(saida), baixar, dormir, relogio, agora)
    terminou = False
    try:
        numero = 1
        # o total só é conhecido depois da primeira página, e cresce se saírem atos entre duas rodadas
        while numero == 1 or numero <= min(rodada.total, paginas or rodada.total):
            rodada.ler(numero)
            rodada.registrar()
            numero += 1
        for url in dict.fromkeys(item["url_pdf"] for item in rodada.itens):
            rodada.guardar_pdf(url, so_o_gravado=sem_pdf)
        terminou = True
    finally:
        resumo = rodada.registrar(fim=terminou)
    return resumo


def _positivo(valor: str) -> int:
    numero = int(valor)
    if numero < 1:
        raise argparse.ArgumentTypeError("precisa ser 1 ou mais")
    return numero


def main(argv: list[str] | None = None, *, baixar: Callable[[str], bytes] = baixar,
         dormir: Callable[[float], None] = time.sleep, relogio: Callable[[], float] = time.perf_counter,
         agora: Callable[[], datetime] = lambda: datetime.now(UTC)) -> int:
    """A linha de comando da coleta.

    Sai com 1 se a listagem falhar ou se o site cair durante os PDFs; um PDF que falha não muda o código de saída.
    """
    partes = argparse.ArgumentParser(prog="python -m estudo coletar", description=__doc__.splitlines()[0])
    partes.add_argument("--saida", type=Path, help="pasta da coleta (padrão: GRAPHRAG_DADOS/estudo/bruto)")
    partes.add_argument("--paginas", type=_positivo, help="lê só as N primeiras páginas")
    partes.add_argument("--sem-pdf", action="store_true", help="não baixa os PDFs")
    args = partes.parse_args(argv)
    saida = args.saida or pasta_padrao()
    try:
        resumo = coletar(saida, paginas=args.paginas, sem_pdf=args.sem_pdf, baixar=baixar, dormir=dormir,
                         relogio=relogio, agora=agora)
    except (OSError, HTTPException, FormatoInesperado) as erro:
        print(f"coleta interrompida: {erro}", file=sys.stderr)
        return 1
    print(f"{resumo['itens']} atos de {resumo['paginas_lidas']} páginas e {resumo['pdfs_baixados']} PDFs em {saida}; "
          f"{len(resumo['falhas'])} falhas (ver coleta.json)", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
