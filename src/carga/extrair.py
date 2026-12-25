"""Texto dos PDFs, página por página, com OCR nas páginas sem camada de texto ou com a camada embaralhada.

Camada embaralhada é a de 200 caracteres ou mais e menos de 40% de letras. Nas duas contas ficam de fora o espaço, o
sublinhado, o ponto e as reticências, que enchem a linha de formulário e o pontilhado de sumário. Se o OCR lê na página
embaralhada uma proporção de letras menor que a da camada, ou nada, a camada fica, e a página vai na lista
`camada_mantida` do resultado.

OCR que sai com erro, passa do tempo ou não pode ser iniciado (o programa não existe, não há permissão, ou o arquivo
existe e o sistema não o roda) levanta `ErroDeOCR`, e não devolve página vazia.
"""

from __future__ import annotations

import hashlib
import os
import re
import subprocess
from pathlib import Path

import fitz

TESSERACT = os.environ.get("TESSERACT", r"C:\Program Files\Tesseract-OCR\tesseract.exe")
MIN_CHARS_PAGINA = 30  # abaixo disso a página é tratada como imagem
# Camada de texto embaralhada: a fonte do PDF não diz a que letra corresponde cada desenho, e a extração devolve sinais.
MIN_CHARS_EMBARALHADA = 200  # caracteres contados: com menos, a proporção de letras não diz nada
# Além do espaço, ficam fora da conta: linha de formulário e pontilhado de sumário não são texto embaralhado.
FORA_DA_CONTA = "_.\u2026"
MIN_PROPORCAO_LETRAS = 0.40  # abaixo disso a camada é tratada como embaralhada
DPI_OCR = 300
TETO_OCR = 300  # segundos que o OCR de uma página pode levar

# Linhas que começam um item novo: não emendar na linha anterior.
_INICIO_ITEM = re.compile(
    r"^(Art\.?\s|§|Par[áa]grafo|CAP[ÍI]TULO|SE[ÇC][ÃA]O|Se[çc][ãa]o|T[ÍI]TULO|ANEXO"
    r"|[IVXLC]+\s*[-–.)]|[a-z]\)|\d+[.)]\s|[•▪]\s|-\s)"
)
_FIM_FRASE = re.compile(r"[.:;!?]$")


class ErroDeOCR(RuntimeError):
    """O programa de OCR não deu o texto: saiu com erro, passou do tempo ou não pôde ser iniciado."""


def ocr_pagina(pagina: fitz.Page) -> str:
    """O texto que o programa de OCR lê na imagem da página. Vazio é resultado válido: página em branco.

    Programa que sai com código diferente de zero ou passa de `TETO_OCR` segundos levanta `ErroDeOCR`. Programa que não
    pode ser iniciado (não existe, sem permissão, ou existe e o sistema não o roda) também levanta `ErroDeOCR`, com o
    caminho do programa e o motivo do sistema na mensagem.
    """
    pix = pagina.get_pixmap(dpi=DPI_OCR, colorspace=fitz.csGRAY)
    env = dict(os.environ, OMP_THREAD_LIMIT="1")  # vários processos em paralelo
    try:
        r = subprocess.run(
            [TESSERACT, "stdin", "stdout", "-l", "por", "--psm", "3"],
            input=pix.tobytes("png"),
            capture_output=True,
            env=env,
            timeout=TETO_OCR,
        )
    except subprocess.TimeoutExpired as erro:
        raise ErroDeOCR(f"o programa de OCR passou do teto de {TETO_OCR} segundos") from erro
    except OSError as erro:
        raise ErroDeOCR(f"não foi possível iniciar o programa de OCR {TESSERACT}: {erro}") from erro
    if r.returncode != 0:
        escrito = r.stderr.decode("utf-8", errors="replace").strip()[:200]
        raise ErroDeOCR(f"o programa de OCR saiu com código {r.returncode}: {escrito}")
    return r.stdout.decode("utf-8", errors="replace")


def limpar(texto: str) -> str:
    """Desfaz quebras de linha do PDF dentro de parágrafos e a hifenização."""
    t = texto.replace("\r", "\n").replace("\t", " ").replace("\u00ad", "")
    t = re.sub(r"(\w)-\n(\w)", r"\1\2", t)
    saida: list[str] = []
    for bruta in t.split("\n"):
        linha = re.sub(r" {2,}", " ", bruta).strip()
        if not linha:
            if saida and saida[-1]:
                saida.append("")
            continue
        anterior = saida[-1] if saida else ""
        if anterior and not _FIM_FRASE.search(anterior) and not _INICIO_ITEM.match(linha):
            saida[-1] = f"{anterior} {linha}"
        else:
            saida.append(linha)
    return "\n".join(saida).strip()


def _contados(texto: str) -> list[str]:
    """Os caracteres do texto que entram nas contas: nem espaço nem os de `FORA_DA_CONTA`."""
    return [c for c in texto if not c.isspace() and c not in FORA_DA_CONTA]


def proporcao_letras(texto: str) -> float:
    """A parte de letras entre os caracteres contados do texto. Texto sem nenhum dá zero."""
    contados = _contados(texto)
    return sum(c.isalpha() for c in contados) / len(contados) if contados else 0.0


def embaralhada(texto: str) -> bool:
    """O texto de uma camada é longo o bastante e tem letras de menos para ser o que está escrito na página."""
    return len(_contados(texto)) >= MIN_CHARS_EMBARALHADA and proporcao_letras(texto) < MIN_PROPORCAO_LETRAS


def extrair(caminho: Path, ocr: bool = True) -> dict:
    dados = caminho.read_bytes()
    paginas = []
    mantidas = []  # páginas embaralhadas em que o OCR não leu melhor
    with fitz.open(stream=dados, filetype="pdf") as doc:
        for i, pg in enumerate(doc, start=1):
            bruto = pg.get_text("text")
            texto, via_ocr = limpar(bruto), False
            if ocr and len(bruto.strip()) < MIN_CHARS_PAGINA:
                texto, via_ocr = limpar(ocr_pagina(pg)), True
            elif ocr and embaralhada(texto):
                lido = limpar(ocr_pagina(pg))
                if lido and proporcao_letras(lido) >= proporcao_letras(texto):
                    texto, via_ocr = lido, True
                else:
                    mantidas.append(i)
            paginas.append({"pagina": i, "texto": texto, "ocr": via_ocr})
    return {
        "sha256": hashlib.sha256(dados).hexdigest(),
        "total_paginas": len(paginas),
        "paginas_ocr": sum(p["ocr"] for p in paginas),
        "paginas": paginas,
        "camada_mantida": mantidas,
    }
