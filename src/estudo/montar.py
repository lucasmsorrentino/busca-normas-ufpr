"""Monta o retrato público dos atos a partir da pasta da coleta.

`python -m estudo montar [--bruto PASTA] [--saida PASTA]` lê `itens.jsonl`, `pdf/` e `coleta.json` e grava `atos.csv`,
`textos.jsonl.gz` e `manifesto.json`, com o contrato de `estudo.dados`. Lê também `individuais.txt`, que vem no pacote.

- A coleta tem de estar completa (`fim` preenchido e todas as páginas lidas): senão a montagem para antes do primeiro
  PDF, e rodar a coleta de novo retoma de onde parou.
- Linhas da listagem com o mesmo endereço de PDF são um ato só: fica a primeira, na ordem do arquivo.
- `id`: conselho, tipo, número, ano e a letra do sufixo, se houver, em minúsculas. Chave repetida ganha `.` e os 6
  primeiros caracteres do `sha1` do endereço do PDF, menos no ato mais novo (na mesma data, o primeiro da listagem).
  Título sem chave vira `ato-` e os 10 primeiros. Dois atos de endereços diferentes que dariam o mesmo `id`
  interrompem a montagem.
- `situacao`: `sem_pdf` (não há o arquivo), `ilegivel` (o extrator falhou, ou o PDF está cortado; o motivo sai no erro
  padrão), `sem_texto` (menos de 200 caracteres) ou `ok`.
- PDF cortado, sem a marca do fim que a coleta confere, não vai ao extrator: ele o abriria assim mesmo e devolveria
  texto embaralhado.
- A montagem para, sem gravar nada, quando quem falha é o computador e não o PDF: programa de OCR ausente, que existe e
  não inicia, que sai com erro ou passa do tempo; falta de memória (`MemoryError`); e erro do sistema ao ler o PDF
  (`OSError`: disco, permissão, arquivo preso por outro programa). A mensagem diz o endereço do PDF e o motivo.
- O título, a ementa e o texto saem compostos (NFC). No texto, depois de composto, cada número de CPF, matrícula SIAPE e
  e-mail de fora da universidade que `estudo.omitir` acha vira `[omitido]`, e as medidas (`caracteres`, o mínimo de
  `sem_texto`, `inicio_dispositivo` e `corte`) são as do texto já trocado. O título e a ementa não são trocados: se um
  deles trouxer um desses dados, o retrato não passa no `validar-dados`.
- `efeito` é `individual` no ato que a regra da ementa pega e no que está em `individuais.txt`: um `id` por linha, sem
  contar a linha vazia e a que começa por `#`. A lista guarda também documento que não é ato de efeito individual e que a
  conferência decidiu não republicar; ele sai como o ato individual, sem ementa, sem `url_pdf` e sem texto. O `id` da
  lista que não está na coleta não é erro: sai um aviso no erro padrão, com a contagem.
- No manifesto, `coletado_em` é o começo da coleta, `paginas_da_listagem` é o total de páginas, `paginas_ocr` soma as
  páginas que passaram por OCR, `linhas_repetidas` conta as linhas que saíram, `enderecos_com_titulos_diferentes` conta
  os endereços cujas linhas repetidas têm título diferente, `pdfs_sem_fim` conta os atos com o PDF cortado, `commit` é o
  do repositório do código, ou `desconhecido` fora de um, `omitidos` conta as trocas de `cpf`, de `siape` e de `email` e
  os `atos` com alguma, só nos textos publicados, e `individuais_por_lista` conta os atos que só a lista pegou.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import sys
import unicodedata
from collections import Counter
from collections.abc import Callable
from pathlib import Path

from api.pendentes import URL_SOC
from carga.extrair import ErroDeOCR, extrair
from estudo import coleta, dados, dispositivo
from estudo.omitir import omitir
from grafo.normas import Chave, chave_do_titulo

MINIMO_DE_CARACTERES = 200
SEM_COMMIT = "desconhecido"
INDIVIDUAIS = Path(__file__).with_name("individuais.txt")


def _compor(texto: str) -> str:
    """O texto com o acento na própria letra (NFC): o acento à parte partiria a palavra."""
    return unicodedata.normalize("NFC", texto)


def _commit_do_codigo() -> str:
    """O commit do repositório em que este arquivo está, ou `SEM_COMMIT` sem git ou sem repositório."""
    try:
        pedido = subprocess.run(["git", "-C", str(Path(__file__).parent), "rev-parse", "HEAD"], capture_output=True,
                                text=True, timeout=30)
    except (OSError, subprocess.TimeoutExpired):
        return SEM_COMMIT
    return pedido.stdout.strip() if pedido.returncode == 0 else SEM_COMMIT


def _sha1(url: str) -> str:
    """O nome que o PDF tem na pasta da coleta, e de onde sai o sufixo do `id`."""
    return hashlib.sha1(url.encode()).hexdigest()


def _nome_da_chave(chave: Chave) -> str:
    """A chave como o `id` a escreve: «cepe-resolucao-37-1997», com a letra do sufixo no fim."""
    partes = (chave.orgao, chave.tipo, chave.numero, chave.ano, chave.sufixo)
    return "-".join(str(parte) for parte in partes if parte != "").lower()


def _juntar_repetidas(itens: list[dict]) -> tuple[list[dict], int]:
    """A primeira linha de cada endereço de PDF, e em quantos endereços as linhas têm títulos compostos diferentes.

    A mesma linha é lida duas vezes quando a listagem anda uma posição enquanto as páginas são lidas.
    """
    primeiras: dict[str, dict] = {}
    divergentes = set()
    for item in itens:
        primeira = primeiras.setdefault(item["url_pdf"], item)
        if _compor(item["titulo"]) != _compor(primeira["titulo"]):
            divergentes.add(item["url_pdf"])
    return list(primeiras.values()), len(divergentes)


def _ids(itens: list[dict], chaves: list[Chave | None]) -> list[str]:
    """O `id` de cada item. Entre os de mesma chave, o mais novo fica sem sufixo; na mesma data, o primeiro da listagem.

    Os endereços de PDF já vêm sem repetição. Dois itens que ainda assim dariam o mesmo `id` levantam `ValueError`.
    """
    nomes = [_nome_da_chave(chave) if chave else None for chave in chaves]
    mais_novo: dict[str, int] = {}
    for posicao, (item, nome) in enumerate(zip(itens, nomes)):
        if nome and (nome not in mais_novo or item["data_publicacao"] > itens[mais_novo[nome]]["data_publicacao"]):
            mais_novo[nome] = posicao
    ids = []
    for posicao, (item, nome) in enumerate(zip(itens, nomes)):
        resumo = _sha1(item["url_pdf"])
        if nome is None:
            ids.append(f"ato-{resumo[:10]}")
        else:
            ids.append(nome if mais_novo[nome] == posicao else f"{nome}.{resumo[:6]}")
    if repetidos := sorted(id_ for id_, vezes in Counter(ids).items() if vezes > 1):
        raise ValueError(f"id repetido em atos de endereços de PDF diferentes: {', '.join(repetidos)}")
    return ids


def _ler_individuais(caminho: Path) -> set[str]:
    """Os `id` da lista: um por linha, sem as linhas vazias e as que começam por `#`."""
    linhas = (linha.strip() for linha in caminho.read_text(encoding="utf-8-sig").split("\n"))
    return {linha for linha in linhas if linha and not linha.startswith("#")}


def _conferir_coleta(rodada: dict) -> None:
    """Levanta `ValueError` se a coleta não terminou ou não leu todas as páginas: não é a listagem inteira."""
    lidas, total = rodada["paginas_lidas"], rodada["total_de_paginas"]
    if rodada["fim"] and lidas == total:
        return
    sem_fim = "" if rodada["fim"] else "fim vazio (a rodada não chegou ao fim), "
    raise ValueError(f"coleta incompleta: {sem_fim}páginas lidas: {lidas} de {total}. Rode a coleta de novo "
                     "(`python -m estudo coletar`), que retoma de onde parou.")


def _ato(item: dict, id_: str, chave: Chave | None, efeito: str, pdf: Path,
         extrator: Callable) -> tuple[dict, str, bool, dict]:
    """A linha da tabela, o texto do ato, se o PDF dele está cortado e as omissões no texto, por tipo.

    O texto sai composto e já sem os dados de pessoa que o detector acha, e vazio se não há PDF, se ele está cortado
    ou se o extrator falhou.
    """
    ementa = _compor(item["ementa"])
    ato = dict.fromkeys(dados.COLUNAS_DOS_ATOS, "") | {
        "id": id_, "titulo": _compor(item["titulo"]), "tipo": "outro",
        "data_publicacao": item["data_publicacao"], "ementa": "" if efeito == "individual" else ementa,
        # o nome do arquivo às vezes repete a ementa, com o nome da pessoa
        "url_pdf": "" if efeito == "individual" else item["url_pdf"], "corte": "nenhum", "situacao": "sem_pdf", "efeito": efeito}
    if chave:
        ato |= {"conselho": chave.orgao, "tipo": chave.tipo, "numero": chave.numero, "sufixo": chave.sufixo,
                "ano": chave.ano}
    if not pdf.is_file():
        return ato, "", False, {}
    try:
        conteudo = pdf.read_bytes()
        ato |= {"sha256_pdf": hashlib.sha256(conteudo).hexdigest(), "bytes_pdf": len(conteudo), "situacao": "ilegivel"}
        if not coleta.tem_marca_do_fim(conteudo):  # o extrator «repara» o arquivo e devolve texto embaralhado
            print(f"ilegível: {item['url_pdf']}: PDF cortado: falta a marca do fim", file=sys.stderr)
            return ato, "", True, {}
        lido = extrator(pdf)
    except (MemoryError, OSError) as erro:  # também o computador: memória, disco, permissão, arquivo preso
        raise type(erro)(f"a leitura de {item['url_pdf']} falhou: {type(erro).__name__}: {erro}") from erro
    except ErroDeOCR as erro:  # o computador falhou, não o ato: sem isto ele sairia da população como `ilegivel`
        raise ErroDeOCR(f"OCR falhou em {item['url_pdf']}: {erro}") from erro
    except Exception as erro:  # noqa: BLE001 (um PDF que falha não derruba a montagem)
        print(f"ilegível: {item['url_pdf']}: {type(erro).__name__}: {erro}", file=sys.stderr)
        return ato, "", False, {}
    texto, omitidos = omitir(_compor("\n".join(pagina["texto"] for pagina in lido["paginas"])))
    ato |= {"paginas": lido["total_paginas"], "paginas_ocr": lido["paginas_ocr"], "caracteres": len(texto),
            "inicio_dispositivo": 0, "situacao": "sem_texto"}
    if len(texto) >= MINIMO_DE_CARACTERES:
        inicio, corte = dispositivo.inicio_do_dispositivo(texto)
        ato |= {"inicio_dispositivo": inicio, "corte": corte, "situacao": "ok"}
    return ato, texto, False, omitidos


def montar(bruto: Path, saida: Path, *, extrator: Callable[[Path], dict] = extrair,
           individuais: Path = INDIVIDUAIS) -> dict:
    """Grava o retrato em `saida` e devolve o manifesto. Se interromper, nada é gravado em `saida`.

    `individuais` é o arquivo da lista, e a falta dele levanta `OSError` (`FileNotFoundError`).
    Coleta incompleta ou `id` repetido levanta `ValueError`. OCR que falha, passa do tempo, está ausente ou existe e não
    inicia levanta `ErroDeOCR`. Falta de memória levanta `MemoryError` e erro do sistema ao ler, `OSError` (ou a filha
    dele que veio), os dois com o endereço do PDF quando a falha é na leitura de um ato.
    """
    bruto, saida = Path(bruto), Path(saida)
    rodada = json.loads((bruto / "coleta.json").read_text(encoding="utf-8"))
    _conferir_coleta(rodada)
    da_lista = _ler_individuais(Path(individuais))
    # Só o `\n` separa as linhas: é o que a coleta grava.
    linhas = (bruto / "itens.jsonl").read_text(encoding="utf-8").split("\n")
    lidos = [json.loads(linha) for linha in linhas if linha]
    itens, enderecos_divergentes = _juntar_repetidas(lidos)
    chaves = [chave_do_titulo(_compor(item["titulo"])) for item in itens]
    atos, textos, cortados, so_pela_lista = [], {}, 0, 0
    omitidos = Counter(cpf=0, siape=0, email=0, atos=0)  # só o que sai dos textos publicados
    ids = _ids(itens, chaves)
    if de_fora := da_lista - set(ids):
        print(f"ids da lista de atos individuais que não estão na coleta: {len(de_fora)}", file=sys.stderr)
    for item, chave, id_ in zip(itens, chaves, ids):
        efeito = dispositivo.efeito_da_ementa(_compor(item["ementa"]))
        if efeito == "geral" and id_ in da_lista:
            efeito, so_pela_lista = "individual", so_pela_lista + 1
        pdf = bruto / "pdf" / f"{_sha1(item['url_pdf'])}.pdf"
        ato, texto, cortado, trocas = _ato(item, id_, chave, efeito, pdf, extrator)
        atos.append(ato)
        cortados += cortado
        if (ato["situacao"], ato["efeito"]) == ("ok", "geral"):
            textos[id_] = texto
            omitidos.update(trocas)
            omitidos["atos"] += any(trocas.values())
    dados.gravar_atos(saida, atos)
    dados.gravar_textos(saida, textos)
    manifesto = {
        "coletado_em": rodada["comeco"],
        "fonte": URL_SOC,
        "paginas_da_listagem": rodada["total_de_paginas"],
        "paginas_ocr": sum(ato["paginas_ocr"] or 0 for ato in atos),
        "linhas_repetidas": len(lidos) - len(itens),
        "enderecos_com_titulos_diferentes": enderecos_divergentes,
        "pdfs_sem_fim": cortados,
        "omitidos": dict(omitidos),
        "individuais_por_lista": so_pela_lista,
        "commit": _commit_do_codigo(),
        "contagens": dados.contar_atos(atos),
        "arquivos": dados.descrever_arquivos(saida),
    }
    dados.gravar_manifesto(saida, manifesto)
    return manifesto


def main(argumentos: list[str]) -> int:
    """A linha de comando `python -m estudo montar`. Sai com 1 se a montagem não puder ser feita."""
    partes = argparse.ArgumentParser(prog="python -m estudo montar", description=__doc__.splitlines()[0])
    partes.add_argument("--bruto", type=Path, help="pasta da coleta (padrão: GRAPHRAG_DADOS/estudo/bruto)")
    partes.add_argument("--saida", type=Path, help="pasta do retrato (padrão: GRAPHRAG_DADOS/estudo/retrato)")
    args = partes.parse_args(argumentos)
    bruto = args.bruto or coleta.pasta_padrao()
    saida = args.saida or coleta.pasta_padrao().parent / "retrato"
    try:
        manifesto = montar(bruto, saida)
    except (MemoryError, OSError, ValueError, ErroDeOCR) as erro:
        # O `MemoryError` costuma vir sem texto: o nome dele é o motivo.
        print(f"montagem interrompida: {str(erro) or type(erro).__name__}", file=sys.stderr)
        return 1
    situacao = ", ".join(f"{valor}: {n}" for valor, n in manifesto["contagens"]["situacao"].items())
    print(f"{manifesto['arquivos'][dados.ATOS]['linhas']} atos em {saida} ({situacao}); linhas repetidas: "
          f"{manifesto['linhas_repetidas']}; endereços com títulos diferentes: "
          f"{manifesto['enderecos_com_titulos_diferentes']}; PDFs sem a marca do fim: {manifesto['pdfs_sem_fim']}",
          file=sys.stderr)
    return 0
