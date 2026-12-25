"""A montagem do retrato: da pasta da coleta à tabela dos atos, aos textos e ao manifesto.

O bruto é escrito pelo próprio teste, à mão, e o extrator postiço devolve as páginas dadas, sem OCR de verdade. Cada
PDF postiço é um arquivo que só diz o endereço de onde veio.
"""

import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import unicodedata
from pathlib import Path

import fitz
import pytest

import estudo
from carga import extrair
from carga.extrair import ErroDeOCR
from estudo import dados
from estudo.__main__ import main
from estudo.montar import INDIVIDUAIS, montar

FONTE = "https://soc.ufpr.br/"
BASE = FONTE + "exemplo/"
ARQUIVOS = ("atos.csv", "textos.jsonl.gz", "manifesto.json")


class Ocr(str):
    """O texto de uma página que passou por OCR."""


def item(titulo, data, nome, ementa="Fixa normas gerais."):
    return {"titulo": titulo, "data_publicacao": data, "url_pdf": f"{BASE}{nome}.pdf", "ementa": ementa,
            "pagina_da_listagem": 1}


def pdf_postico(nome):
    return f"%PDF- {BASE}{nome}.pdf".encode() + b"\n%%EOF\n"


def escrever_bruto(pasta, itens, baixados=(), **coleta):
    """A pasta que a coleta deixa, com o PDF dos atos cujo nome está em `baixados`."""
    (pasta / "pdf").mkdir(parents=True)
    linhas = "".join(json.dumps(um, ensure_ascii=False) + "\n" for um in itens)
    (pasta / "itens.jsonl").write_text(linhas, encoding="utf-8")
    resumo = {"comeco": "2026-01-10T08:00:00+00:00", "fim": "2026-01-10T09:30:00+00:00", "total_de_paginas": 3,
              "paginas_lidas": 3} | coleta
    (pasta / "coleta.json").write_text(json.dumps(resumo), encoding="utf-8")
    for nome in baixados:
        endereco = f"{BASE}{nome}.pdf".encode()
        (pasta / "pdf" / f"{hashlib.sha1(endereco).hexdigest()}.pdf").write_bytes(pdf_postico(nome))
    return pasta


def extrator_de(paginas_por_nome):
    """O extrator postiço: as páginas de cada ato. `None` é o PDF que o extrator não consegue abrir."""
    por_conteudo = {pdf_postico(nome): paginas for nome, paginas in paginas_por_nome.items()}

    def extrair(caminho):
        paginas = por_conteudo[caminho.read_bytes()]
        if paginas is None:
            raise RuntimeError("arquivo quebrado")
        lidas = [{"pagina": n, "texto": str(texto), "ocr": isinstance(texto, Ocr)} for n, texto in enumerate(paginas, 1)]
        return {"total_paginas": len(lidas), "paginas_ocr": sum(pagina["ocr"] for pagina in lidas), "paginas": lidas}

    return extrair


def montar_de(tmp_path, itens, paginas, saida="retrato", **coleta):
    """Monta um bruto em que têm PDF os atos que estão em `paginas`, e devolve a pasta do retrato."""
    bruto = tmp_path / "bruto"
    if not bruto.exists():
        escrever_bruto(bruto, itens, paginas, **coleta)
    montar(bruto, tmp_path / saida, extrator=extrator_de(paginas))
    return tmp_path / saida


def por_endereco(retrato):
    """Os atos do retrato pelo nome do PDF de cada um."""
    return {ato["url_pdf"].removeprefix(BASE).removesuffix(".pdf"): ato for ato in dados.ler_atos(retrato)}


# -- um retrato com um ato de cada situação, de cada corte e de cada efeito ------------------------------------------
ITENS = [
    item("Resolução nº 10/20-CEPE", "2020-03-02", "resolve", "Fixa normas para o estágio obrigatório."),
    item("Instrução Normativa nº 3/19-COUN", "2019-08-01", "artigo", "Orienta o registro das atividades."),
    item("Resolução nº 97-A/15-CEPE", "2018-05-04", "nenhum", "Altera o calendário acadêmico."),
    item("Resolução nº 7/18-COPLAD", "2018-04-03", "individual", "Nega provimento ao recurso interposto."),
    item("Resolução nº 11/18-CONCUR", "2018-03-02", "curto", "Aprova as contas do exercício."),
    item("Resolução nº 8/18-CEPE", "2018-02-01", "ausente", "Nega provimento a recurso."),
    item("Resolução nº 9/18-COUN", "2018-01-05", "quebrado", "Cria o curso noturno."),
    item("Resolução nº 12/17-CEPE", "2017-12-01", "limite", "Aprova o regimento."),
]
PAGINAS = {
    "resolve": ["a" * 100 + " RESOLVE:", Ocr("Art. 1º " + "b" * 200)],
    "artigo": ["c" * 120, "Art. 1º " + "d" * 100],
    "nenhum": ["e" * 250],
    "individual": ["f" * 90 + " RESOLVE: " + "g" * 150],
    "curto": [Ocr("h" * 100), Ocr("i" * 98)],
    "quebrado": None,
    "limite": ["j" * 100, "k" * 99],
}


def linha(nome, id_, conselho, numero, ano, **outras):
    """A linha esperada de um ato de `ITENS` que tem PDF e texto; `outras` troca o que for diferente."""
    um = next(um for um in ITENS if um["url_pdf"] == f"{BASE}{nome}.pdf")
    certa = {
        "id": id_, "titulo": um["titulo"], "conselho": conselho, "tipo": "resolucao", "numero": numero, "sufixo": "",
        "ano": ano, "data_publicacao": um["data_publicacao"], "ementa": um["ementa"], "url_pdf": um["url_pdf"],
        "sha256_pdf": hashlib.sha256(pdf_postico(nome)).hexdigest(), "bytes_pdf": len(pdf_postico(nome)),
        "paginas": 1, "paginas_ocr": 0, "caracteres": None, "inicio_dispositivo": 0, "corte": "nenhum",
        "situacao": "ok", "efeito": "geral"}
    return certa | outras


SEM_MEDIDAS = {"paginas": None, "paginas_ocr": None, "caracteres": None, "inicio_dispositivo": None}
LINHAS = [
    linha("resolve", "cepe-resolucao-10-2020", "CEPE", "10", 2020, paginas=2, paginas_ocr=1, caracteres=318,
          inicio_dispositivo=110, corte="resolve"),
    linha("artigo", "coun-instrucao_normativa-3-2019", "COUN", "3", 2019, tipo="instrucao_normativa", paginas=2,
          caracteres=229, inicio_dispositivo=121, corte="artigo"),
    linha("nenhum", "cepe-resolucao-97-2015-a", "CEPE", "97", 2015, sufixo="A", caracteres=250),
    linha("individual", "coplad-resolucao-7-2018", "COPLAD", "7", 2018, ementa="", caracteres=250,
          inicio_dispositivo=100, corte="resolve", efeito="individual", url_pdf=""),
    linha("curto", "concur-resolucao-11-2018", "CONCUR", "11", 2018, paginas=2, paginas_ocr=2, caracteres=199,
          situacao="sem_texto"),
    linha("ausente", "cepe-resolucao-8-2018", "CEPE", "8", 2018, sha256_pdf="", bytes_pdf=None, ementa="",
          situacao="sem_pdf", efeito="individual", url_pdf="", **SEM_MEDIDAS),
    linha("quebrado", "coun-resolucao-9-2018", "COUN", "9", 2018, situacao="ilegivel", **SEM_MEDIDAS),
    linha("limite", "cepe-resolucao-12-2017", "CEPE", "12", 2017, paginas=2, caracteres=200),
]


@pytest.fixture
def retrato(tmp_path):
    return montar_de(tmp_path, ITENS, PAGINAS)


@pytest.mark.parametrize("certa", LINHAS, ids=lambda certa: certa["id"])
def test_cada_ato_sai_com_as_colunas_da_sua_situacao_do_seu_corte_e_do_seu_efeito(retrato, certa):
    assert {ato["id"]: ato for ato in dados.ler_atos(retrato)}[certa["id"]] == certa


def test_a_tabela_tem_um_ato_por_item_da_coleta(retrato):
    assert len(dados.ler_atos(retrato)) == 8


def test_os_textos_sao_so_dos_atos_ok_e_gerais_com_as_paginas_unidas_por_quebra_de_linha(retrato):
    assert dados.ler_textos(retrato) == {
        "cepe-resolucao-10-2020": "a" * 100 + " RESOLVE:\nArt. 1º " + "b" * 200,
        "coun-instrucao_normativa-3-2019": "c" * 120 + "\nArt. 1º " + "d" * 100,
        "cepe-resolucao-97-2015-a": "e" * 250,
        "cepe-resolucao-12-2017": "j" * 100 + "\n" + "k" * 99}


def test_o_extrator_que_falha_num_ato_diz_qual_no_erro_padrao(tmp_path, capsys):
    montar_de(tmp_path, ITENS, PAGINAS)
    erro = capsys.readouterr().err
    assert f"{BASE}quebrado.pdf" in erro and "arquivo quebrado" in erro


def test_programa_de_ocr_ausente_interrompe_em_vez_de_dar_o_ato_por_ilegivel(tmp_path):
    def sem_programa(caminho):
        raise FileNotFoundError("tesseract")

    bruto = escrever_bruto(tmp_path / "bruto", ITENS[:1], ["resolve"])
    with pytest.raises(FileNotFoundError, match="tesseract"):
        montar(bruto, tmp_path / "retrato", extrator=sem_programa)
    assert not (tmp_path / "retrato").exists()


def test_erro_de_ocr_interrompe_a_montagem_com_o_endereco_e_o_motivo_sem_gravar_nada(tmp_path):
    def sem_idioma(caminho):
        raise ErroDeOCR("falta o idioma")

    bruto = escrever_bruto(tmp_path / "bruto", ITENS[:1], ["resolve"])
    with pytest.raises(ErroDeOCR) as erro:
        montar(bruto, tmp_path / "retrato", extrator=sem_idioma)
    assert f"{BASE}resolve.pdf" in str(erro.value) and "falta o idioma" in str(erro.value)
    assert not (tmp_path / "retrato").exists()


def test_o_comando_com_o_ocr_falhando_diz_o_endereco_e_o_motivo_sem_a_pilha(tmp_path, monkeypatch, capsys):
    bruto = escrever_bruto(tmp_path / "bruto", [item("Resolução nº 1/12-CEPE", "2012-03-20", "imagem")])
    with fitz.open() as documento:
        documento.new_page(width=100, height=100)
        documento.save(bruto / "pdf" / f"{hashlib.sha1(f'{BASE}imagem.pdf'.encode()).hexdigest()}.pdf")
    # No lugar do Tesseract, o Python: o primeiro argumento do pedido (`stdin`) é o nome do script que ele roda.
    (tmp_path / "stdin").write_text("import sys\nsys.stderr.write('falta o idioma')\nsys.exit(1)\n",
                                    encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(extrair, "TESSERACT", sys.executable)
    assert main(["montar", "--bruto", str(bruto), "--saida", str(tmp_path / "para")]) == 1
    erro = capsys.readouterr().err
    assert f"{BASE}imagem.pdf" in erro and "falta o idioma" in erro and "Traceback" not in erro
    assert not (tmp_path / "para").exists()


def motivo_do_sistema(caminho):
    """O erro que o sistema dá ao tentar iniciar `caminho` como programa, dado pela mesma chamada fora do código sob teste."""
    try:
        subprocess.run([str(caminho)], capture_output=True)
    except OSError as erro:
        return str(erro)
    raise AssertionError(f"{caminho} iniciou como programa")


@pytest.mark.parametrize("pasta_no_lugar", [True, False], ids=["pasta no lugar do programa", "programa ausente"])
def test_o_comando_sem_programa_de_ocr_que_inicie_sai_com_1_sem_gravar_e_diz_o_ato_o_programa_e_o_motivo(
        tmp_path, monkeypatch, capsys, pasta_no_lugar):
    bruto = escrever_bruto(tmp_path / "bruto", [item("Resolução nº 1/12-CEPE", "2012-03-20", "imagem")])
    with fitz.open() as documento:
        documento.new_page(width=100, height=100)
        documento.save(bruto / "pdf" / f"{hashlib.sha1(f'{BASE}imagem.pdf'.encode()).hexdigest()}.pdf")
    programa = tmp_path / "programa"
    if pasta_no_lugar:
        programa.mkdir()
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(extrair, "TESSERACT", str(programa))
    assert main(["montar", "--bruto", str(bruto), "--saida", str(tmp_path / "para")]) == 1
    erro = capsys.readouterr().err
    assert f"{BASE}imagem.pdf" in erro and str(programa) in erro and motivo_do_sistema(programa) in erro
    assert "Traceback" not in erro and not (tmp_path / "para").exists()


# -- o computador que falha -------------------------------------------------------------------------------------------
FALHAS_DO_COMPUTADOR = {
    "sem memória": (MemoryError, MemoryError(), "MemoryError"),
    "arquivo preso": (PermissionError, PermissionError("arquivo em uso por outro programa"), "em uso por outro"),
    "erro de disco": (OSError, OSError("erro de leitura no disco"), "erro de leitura no disco"),
}


@pytest.mark.parametrize(("classe", "falha", "motivo"), FALHAS_DO_COMPUTADOR.values(), ids=FALHAS_DO_COMPUTADOR)
def test_falha_do_computador_no_extrator_interrompe_com_o_endereco_e_o_motivo_sem_gravar_nada(
        tmp_path, classe, falha, motivo):
    def sem_recurso(caminho):
        raise falha

    bruto = escrever_bruto(tmp_path / "bruto", ITENS[:1], ["resolve"])
    with pytest.raises(classe) as erro:
        montar(bruto, tmp_path / "retrato", extrator=sem_recurso)
    assert f"{BASE}resolve.pdf" in str(erro.value) and motivo in str(erro.value)
    assert not (tmp_path / "retrato").exists()


@pytest.mark.parametrize(("classe", "falha", "motivo"), FALHAS_DO_COMPUTADOR.values(), ids=FALHAS_DO_COMPUTADOR)
def test_o_comando_com_o_computador_falhando_sai_com_1_e_diz_o_endereco_e_o_motivo_sem_a_pilha(
        tmp_path, monkeypatch, capsys, classe, falha, motivo):
    def sem_recurso(*args, **kwargs):
        raise falha

    bruto = escrever_bruto(tmp_path / "bruto", ITENS[:1], ["resolve"])
    monkeypatch.setattr(fitz, "open", sem_recurso)  # a biblioteca de PDF, que o extrator do projeto chama
    assert main(["montar", "--bruto", str(bruto), "--saida", str(tmp_path / "para")]) == 1
    erro = capsys.readouterr().err
    assert f"{BASE}resolve.pdf" in erro and motivo in erro and "Traceback" not in erro
    assert not (tmp_path / "para").exists()


@pytest.mark.parametrize(("classe", "falha", "motivo"), FALHAS_DO_COMPUTADOR.values(), ids=FALHAS_DO_COMPUTADOR)
def test_falha_do_computador_ao_ler_o_pdf_interrompe_com_o_endereco_e_o_motivo(
        tmp_path, monkeypatch, capsys, classe, falha, motivo):
    ler = Path.read_bytes

    def disco(caminho):
        if caminho.suffix == ".pdf":
            raise falha
        return ler(caminho)

    bruto = escrever_bruto(tmp_path / "bruto", ITENS[:1], ["resolve"])
    monkeypatch.setattr(Path, "read_bytes", disco)
    assert main(["montar", "--bruto", str(bruto), "--saida", str(tmp_path / "para")]) == 1
    erro = capsys.readouterr().err
    assert f"{BASE}resolve.pdf" in erro and motivo in erro and "Traceback" not in erro
    assert not (tmp_path / "para").exists()


def test_o_comando_sem_memoria_para_ler_a_coleta_sai_com_1_e_diz_o_motivo(tmp_path, monkeypatch, capsys):
    def sem_memoria(caminho, *args, **kwargs):
        raise MemoryError

    bruto = escrever_bruto(tmp_path / "bruto", ITENS[:1], ["resolve"])
    monkeypatch.setattr(Path, "read_text", sem_memoria)
    assert main(["montar", "--bruto", str(bruto), "--saida", str(tmp_path / "para")]) == 1
    assert "MemoryError" in capsys.readouterr().err
    assert not (tmp_path / "para").exists()


def test_o_pdf_estragado_de_verdade_sai_ilegivel_e_os_outros_atos_entram(tmp_path, capsys):
    bruto = escrever_bruto(tmp_path / "bruto", [item("Resolução nº 1/12-CEPE", "2012-03-20", "estragado"),
                                                item("Resolução nº 2/12-CEPE", "2012-03-20", "bom")], ["estragado"])
    with fitz.open() as documento:
        pagina = documento.new_page(width=900)
        for n in range(4):
            pagina.insert_text((40, 60 + 20 * n), "Art. 1º Fica aprovado o regulamento do estágio obrigatório.")
        documento.save(bruto / "pdf" / f"{hashlib.sha1(f'{BASE}bom.pdf'.encode()).hexdigest()}.pdf")
    montar(bruto, tmp_path / "retrato")
    atos = por_endereco(tmp_path / "retrato")
    assert {nome: ato["situacao"] for nome, ato in atos.items()} == {"estragado": "ilegivel", "bom": "ok"}
    erro = capsys.readouterr().err
    assert f"{BASE}estragado.pdf" in erro and "FileDataError" in erro


# -- a coleta incompleta -------------------------------------------------------------------------------------------
INCOMPLETAS = {
    "fim nulo": ({"fim": None}, "3 de 3"),
    "fim vazio": ({"fim": ""}, "3 de 3"),
    "paginas de menos": ({"paginas_lidas": 2}, "2 de 3"),
    "paginas de mais": ({"paginas_lidas": 4}, "4 de 3"),
}


@pytest.mark.parametrize(("coleta", "numeros"), INCOMPLETAS.values(), ids=INCOMPLETAS)
def test_coleta_incompleta_para_antes_do_primeiro_pdf_dizendo_o_que_faltou(tmp_path, coleta, numeros):
    def estouraria(caminho):
        raise FileNotFoundError("o extrator rodou")

    bruto = escrever_bruto(tmp_path / "bruto", ITENS[:1], ["resolve"], **coleta)
    with pytest.raises(ValueError) as erro:
        montar(bruto, tmp_path / "retrato", extrator=estouraria)
    mensagem = str(erro.value)
    assert numeros in mensagem and "de novo" in mensagem and "retoma de onde parou" in mensagem
    assert ("fim vazio" in mensagem) == ("fim" in coleta)
    assert not (tmp_path / "retrato").exists()


def test_o_comando_com_a_coleta_incompleta_sai_com_1_sem_a_pilha(tmp_path, capsys):
    escrever_bruto(tmp_path / "bruto", UM_SEM_PDF, paginas_lidas=1)
    assert main(["montar", "--bruto", str(tmp_path / "bruto"), "--saida", str(tmp_path / "para")]) == 1
    erro = capsys.readouterr().err
    assert "1 de 3" in erro and "retoma de onde parou" in erro and "Traceback" not in erro
    assert not (tmp_path / "para").exists()


# -- o id ----------------------------------------------------------------------------------------------------------
def test_chave_repetida_so_o_ato_mais_novo_fica_sem_sufixo(tmp_path):
    itens = [item("Resolução nº 37/97-CEPE", "1997-08-11", "antiga"),
             item("Resolução nº 37/97-CEPE", "2001-02-03", "nova"),
             item("Resolução nº 37/97 - CEPE (retificação)", "1999-05-05", "meio")]
    atos = por_endereco(montar_de(tmp_path, itens, {}))
    assert {nome: ato["id"] for nome, ato in atos.items()} == {
        "nova": "cepe-resolucao-37-1997", "antiga": "cepe-resolucao-37-1997.42cc8a",
        "meio": "cepe-resolucao-37-1997.a1034a"}


def test_na_mesma_data_o_primeiro_da_listagem_fica_sem_sufixo(tmp_path):
    itens = [item("Resolução nº 37/97-CEPE", "1997-08-11", nome) for nome in ("empate-a", "empate-b")]
    atos = por_endereco(montar_de(tmp_path, itens, {}))
    assert [atos["empate-a"]["id"], atos["empate-b"]["id"]] == [
        "cepe-resolucao-37-1997", "cepe-resolucao-37-1997.21bb81"]


def test_titulo_sem_chave_fica_como_outro_e_o_id_sai_do_endereco(tmp_path):
    ato, = dados.ler_atos(montar_de(tmp_path, [item("Moção de apoio às bibliotecas", "2018-10-15", "mocao")], {}))
    assert {coluna: ato[coluna] for coluna in ("id", "conselho", "tipo", "numero", "sufixo", "ano")} == {
        "id": "ato-9e8535c419", "conselho": "", "tipo": "outro", "numero": "", "sufixo": "", "ano": None}


def test_dois_enderecos_que_dariam_o_mesmo_id_interrompem_sem_gravar_nada(tmp_path):
    # O `sha1` dos endereços de `colisao-615` e de `colisao-3373` começa igual, em `56372c`.
    itens = [item("Resolução nº 37/97-CEPE", data, nome) for nome, data in (
        ("nova", "2001-02-03"), ("colisao-615", "1997-08-11"), ("colisao-3373", "1997-08-12"))]
    with pytest.raises(ValueError, match=r"cepe-resolucao-37-1997\.56372c") as erro:
        montar_de(tmp_path, itens, {})
    assert "mesmo endereço" not in str(erro.value)
    assert not (tmp_path / "retrato").exists()


# -- as linhas repetidas da listagem -------------------------------------------------------------------------------
def repetidas(retrato):
    manifesto = dados.ler_manifesto(retrato)
    return manifesto["linhas_repetidas"], manifesto["enderecos_com_titulos_diferentes"]


def test_duas_linhas_do_mesmo_endereco_sao_um_ato_so(tmp_path):
    linha_lida = item("Resolução nº 37/97-CEPE", "1997-08-11", "duas")
    retrato = montar_de(tmp_path, [linha_lida, linha_lida], {"duas": ["a" * 250]})
    assert [ato["id"] for ato in dados.ler_atos(retrato)] == ["cepe-resolucao-37-1997"]
    assert repetidas(retrato) == (1, 0)
    assert dados.validar_dados(retrato) == []


@pytest.mark.parametrize(("titulo", "id_"), [
    ("Resolução nº 37/97-CEPE", "cepe-resolucao-37-1997"), ("Moção de apoio", "ato-9e8535c419")],
    ids=["com chave", "sem chave"])
def test_tres_linhas_do_mesmo_endereco_montam_um_ato(tmp_path, titulo, id_):
    retrato = montar_de(tmp_path, [item(titulo, "1997-08-11", "mocao")] * 3, {})
    assert [ato["id"] for ato in dados.ler_atos(retrato)] == [id_]
    assert repetidas(retrato) == (2, 0)


def test_de_titulos_diferentes_no_mesmo_endereco_fica_a_primeira_linha_e_o_endereco_e_contado_uma_vez(tmp_path):
    itens = [item("Moção de apoio", "2018-10-15", "mocao"), item("Moção de repúdio", "2018-10-16", "mocao"),
             item("Moção de louvor", "2018-10-17", "mocao"), item("Moção de pesar", "2018-10-18", "outra"),
             item("Moção de pesar", "2018-10-18", "outra")]
    retrato = montar_de(tmp_path, itens, {})
    assert {nome: (ato["titulo"], ato["data_publicacao"]) for nome, ato in por_endereco(retrato).items()} == {
        "mocao": ("Moção de apoio", "2018-10-15"), "outra": ("Moção de pesar", "2018-10-18")}
    assert repetidas(retrato) == (3, 1)


def test_o_mesmo_titulo_com_o_acento_a_parte_nao_conta_como_titulo_diferente(tmp_path):
    itens = [item("Moção de apoio", "2018-10-15", "mocao"), item(decompor("Moção de apoio"), "2018-10-15", "mocao")]
    assert repetidas(montar_de(tmp_path, itens, {})) == (1, 0)


def test_a_linha_que_saiu_nao_conta_para_escolher_o_ato_mais_novo(tmp_path):
    itens = [item("Resolução nº 37/97-CEPE", data, nome) for nome, data in (
        ("antiga", "1997-08-11"), ("nova", "2001-02-03"), ("antiga", "2005-01-01"))]
    atos = por_endereco(montar_de(tmp_path, itens, {}))
    assert {nome: ato["id"] for nome, ato in atos.items()} == {
        "nova": "cepe-resolucao-37-1997", "antiga": "cepe-resolucao-37-1997.42cc8a"}


def test_o_resumo_do_comando_mostra_as_linhas_repetidas_e_os_enderecos_com_titulos_diferentes(tmp_path, capsys):
    itens = [item("Moção de apoio", "2018-10-15", "mocao"), item("Moção de repúdio", "2018-10-16", "mocao"),
             item("Moção de apoio", "2018-10-15", "mocao")]
    escrever_bruto(tmp_path / "bruto", itens)
    assert main(["montar", "--bruto", str(tmp_path / "bruto"), "--saida", str(tmp_path / "para")]) == 0
    erro = capsys.readouterr().err
    assert "linhas repetidas: 2" in erro and "endereços com títulos diferentes: 1" in erro


# -- texto composto ------------------------------------------------------------------------------------------------
def decompor(texto):
    return unicodedata.normalize("NFD", texto)


def test_titulo_ementa_e_texto_saem_compostos_e_as_medidas_sao_do_texto_composto(tmp_path):
    texto = "é" * 100 + " RESOLVE: " + "ç" * 150
    itens = [item(decompor("Instrução Normativa nº 1/12-CEPE"), "2012-03-20", "acento",
                  decompor("Orienta a graduação."))]
    retrato = montar_de(tmp_path, itens, {"acento": [decompor(texto)]})
    ato, = dados.ler_atos(retrato)
    assert (ato["titulo"], ato["ementa"]) == ("Instrução Normativa nº 1/12-CEPE", "Orienta a graduação.")
    assert dados.ler_textos(retrato) == {"cepe-instrucao_normativa-1-2012": texto}
    assert (ato["caracteres"], ato["inicio_dispositivo"]) == (260, 110)


def test_o_minimo_de_caracteres_se_conta_no_texto_composto(tmp_path):
    itens = [item("Resolução nº 1/12-CEPE", "2012-03-20", "acento")]
    ato, = dados.ler_atos(montar_de(tmp_path, itens, {"acento": [decompor("é" * 150)]}))
    assert (ato["situacao"], ato["caracteres"]) == ("sem_texto", 150)


# -- o manifesto ---------------------------------------------------------------------------------------------------
def test_o_manifesto_traz_a_coleta_as_contagens_e_as_paginas_com_ocr(retrato):
    manifesto = dados.ler_manifesto(retrato)
    assert {chave: manifesto[chave] for chave in (
        "coletado_em", "fonte", "paginas_da_listagem", "paginas_ocr", "contagens")} == {
        "coletado_em": "2026-01-10T08:00:00+00:00", "fonte": FONTE, "paginas_da_listagem": 3, "paginas_ocr": 3,
        "contagens": {
            "situacao": {"ok": 5, "sem_pdf": 1, "sem_texto": 1, "ilegivel": 1},
            "efeito": {"geral": 6, "individual": 2},
            "corte": {"resolve": 2, "artigo": 1, "nenhum": 5}}}


def test_o_manifesto_descreve_os_arquivos_gravados(retrato):
    arquivos = dados.ler_manifesto(retrato)["arquivos"]
    assert arquivos == {
        nome: {"sha256": hashlib.sha256((retrato / nome).read_bytes()).hexdigest(),
               "bytes": (retrato / nome).stat().st_size, "linhas": linhas}
        for nome, linhas in (("atos.csv", 8), ("textos.jsonl.gz", 4))}


def test_o_retrato_montado_passa_na_validacao_dos_dados(retrato):
    assert dados.validar_dados(retrato) == []


def test_montar_duas_vezes_o_mesmo_bruto_da_arquivos_identicos(tmp_path):
    primeiro = montar_de(tmp_path, ITENS, PAGINAS, "primeiro")
    segundo = montar_de(tmp_path, ITENS, PAGINAS, "segundo")
    for nome in ARQUIVOS:
        assert (primeiro / nome).read_bytes() == (segundo / nome).read_bytes(), nome


# -- o extrator do projeto -----------------------------------------------------------------------------------------
def test_um_pdf_de_verdade_com_camada_de_texto_passa_pelo_extrator_do_projeto(tmp_path):
    primeira = "O CONSELHO DE ENSINO, no uso das atribuições que o estatuto lhe confere, RESOLVE:"
    artigos = ["Art. 1º Fica aprovado o regulamento do estágio obrigatório dos cursos de graduação.",
               "Art. 2º Esta resolução entra em vigor na data da sua publicação, revogadas as disposições em contrário."]
    bruto = escrever_bruto(tmp_path / "bruto", [item("Resolução nº 37/97-CEPE", "1997-08-11", "real")])
    with fitz.open() as documento:
        pagina = documento.new_page(width=900)
        for n, frase in enumerate([primeira, *artigos]):
            pagina.insert_text((40, 60 + 20 * n), frase)
        endereco = f"{BASE}real.pdf".encode()
        documento.save(bruto / "pdf" / f"{hashlib.sha1(endereco).hexdigest()}.pdf")
    montar(bruto, tmp_path / "retrato")
    ato, = dados.ler_atos(tmp_path / "retrato")
    assert dados.ler_textos(tmp_path / "retrato") == {ato["id"]: "\n".join([primeira, *artigos])}
    assert (ato["situacao"], ato["paginas"], ato["paginas_ocr"]) == ("ok", 1, 0)
    assert (ato["corte"], ato["inicio_dispositivo"]) == ("resolve", len(primeira) + 1)


# -- o comando -----------------------------------------------------------------------------------------------------
UM_SEM_PDF = [item("Resolução nº 37/97-CEPE", "1997-08-11", "ausente")]


def test_o_comando_le_do_bruto_e_grava_na_saida_dados(tmp_path):
    escrever_bruto(tmp_path / "de", UM_SEM_PDF)
    assert main(["montar", "--bruto", str(tmp_path / "de"), "--saida", str(tmp_path / "para")]) == 0
    assert sorted(arquivo.name for arquivo in (tmp_path / "para").iterdir()) == sorted(ARQUIVOS)


def test_sem_opcoes_o_comando_usa_as_pastas_do_estudo_em_graphrag_dados(tmp_path, monkeypatch):
    monkeypatch.setenv("GRAPHRAG_DADOS", str(tmp_path))
    escrever_bruto(tmp_path / "estudo" / "bruto", UM_SEM_PDF)
    assert main(["montar"]) == 0
    assert [ato["id"] for ato in dados.ler_atos(tmp_path / "estudo" / "retrato")] == ["cepe-resolucao-37-1997"]


def test_o_comando_sem_a_coleta_diz_o_que_falta_e_sai_com_1(tmp_path, capsys):
    assert main(["montar", "--bruto", str(tmp_path / "nada"), "--saida", str(tmp_path / "para")]) == 1
    assert "coleta.json" in capsys.readouterr().err
    assert not (tmp_path / "para").exists()


# -- o commit do código --------------------------------------------------------------------------------------------
def copiar_o_codigo(destino):
    """O que o comando precisa para rodar, copiado para `destino`, fora de qualquer repositório."""
    origem = Path(estudo.__file__).resolve().parents[1]
    shutil.copytree(origem / "estudo", destino / "estudo", ignore=shutil.ignore_patterns("__pycache__"))
    for modulo in ("api/pendentes.py", "carga/extrair.py", "grafo/normas.py"):
        (destino / modulo).parent.mkdir()
        shutil.copy(origem / modulo, destino / modulo)
        (destino / modulo).with_name("__init__.py").write_text("", encoding="utf-8")


def ambiente_do_git(tmp_path):
    """O ambiente sem a configuração de git de quem roda, e sem procurar repositório acima de `tmp_path`."""
    limpo = {nome: valor for nome, valor in os.environ.items() if not nome.startswith("GIT_")}
    return limpo | {
        "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1", "GIT_CEILING_DIRECTORIES": str(tmp_path),
        "GIT_AUTHOR_NAME": "teste", "GIT_AUTHOR_EMAIL": "teste", "GIT_COMMITTER_NAME": "teste",
        "GIT_COMMITTER_EMAIL": "teste"}


def commit_do_manifesto(tmp_path, copia):
    escrever_bruto(tmp_path / "bruto", UM_SEM_PDF)
    subprocess.run(
        [sys.executable, "-m", "estudo", "montar", "--bruto", tmp_path / "bruto", "--saida", tmp_path / "retrato"],
        cwd=copia, env=ambiente_do_git(tmp_path) | {"PYTHONPATH": str(copia)}, capture_output=True, check=True,
        timeout=60)
    return dados.ler_manifesto(tmp_path / "retrato")["commit"]


def test_o_manifesto_traz_o_commit_do_repositorio_do_codigo(tmp_path):
    copia = tmp_path / "copia"
    copiar_o_codigo(copia)

    def git(*argumentos):
        return subprocess.run(["git", *argumentos], cwd=copia, env=ambiente_do_git(tmp_path), capture_output=True,
                              text=True, check=True, timeout=60).stdout.strip()

    git("init")
    git("add", ".")
    git("commit", "-m", "copia")
    assert commit_do_manifesto(tmp_path, copia) == git("rev-parse", "HEAD")


def test_fora_de_um_repositorio_o_commit_do_manifesto_fica_como_desconhecido(tmp_path):
    copia = tmp_path / "copia"
    copiar_o_codigo(copia)
    assert commit_do_manifesto(tmp_path, copia) == "desconhecido"


# -- o PDF cortado ---------------------------------------------------------------------------------------------------
CORTADO = b"%PDF-1.7\n1 0 obj\n<< /Length 900 >>\nstream\nmetade"
MOTIVO = "PDF cortado: falta a marca do fim"


def escrever_pdf(bruto, nome, conteudo):
    """Troca o PDF do ato `nome` no bruto."""
    (bruto / "pdf" / f"{hashlib.sha1(f'{BASE}{nome}.pdf'.encode()).hexdigest()}.pdf").write_bytes(conteudo)


def nao_era_para_chamar(caminho):
    pytest.fail(f"o extrator foi chamado em um PDF cortado: {caminho.name}")


def test_o_ato_com_o_pdf_cortado_sai_ilegivel_sem_chamar_o_extrator(tmp_path, capsys):
    bruto = escrever_bruto(tmp_path / "bruto", ITENS[:1], ["resolve"])
    escrever_pdf(bruto, "resolve", CORTADO)
    manifesto = montar(bruto, tmp_path / "retrato", extrator=nao_era_para_chamar)
    ato, = dados.ler_atos(tmp_path / "retrato")
    assert ato == linha("resolve", "cepe-resolucao-10-2020", "CEPE", "10", 2020, situacao="ilegivel",
                        sha256_pdf=hashlib.sha256(CORTADO).hexdigest(), bytes_pdf=len(CORTADO), **SEM_MEDIDAS)
    assert dados.ler_textos(tmp_path / "retrato") == {}
    assert f"{BASE}resolve.pdf: {MOTIVO}" in capsys.readouterr().err
    assert manifesto["pdfs_sem_fim"] == 1 == dados.ler_manifesto(tmp_path / "retrato")["pdfs_sem_fim"]
    assert dados.validar_dados(tmp_path / "retrato") == []


def test_o_manifesto_conta_so_os_pdfs_cortados_e_os_outros_atos_entram(tmp_path):
    bruto = escrever_bruto(tmp_path / "bruto", ITENS, PAGINAS)
    for nome in ("resolve", "artigo"):
        escrever_pdf(bruto, nome, CORTADO)
    manifesto = montar(bruto, tmp_path / "retrato", extrator=extrator_de(PAGINAS))
    assert {ato["id"]: ato["situacao"] for ato in dados.ler_atos(tmp_path / "retrato")} == {
        "cepe-resolucao-10-2020": "ilegivel", "coun-instrucao_normativa-3-2019": "ilegivel",
        "cepe-resolucao-97-2015-a": "ok", "coplad-resolucao-7-2018": "ok", "concur-resolucao-11-2018": "sem_texto",
        "cepe-resolucao-8-2018": "sem_pdf", "coun-resolucao-9-2018": "ilegivel", "cepe-resolucao-12-2017": "ok"}
    assert manifesto["pdfs_sem_fim"] == 2  # o que o extrator não abre é ilegível, mas não está cortado


def test_com_todos_os_pdfs_inteiros_o_manifesto_conta_zero_cortados(retrato):
    assert dados.ler_manifesto(retrato)["pdfs_sem_fim"] == 0


def test_o_pdf_com_brancos_e_nul_depois_da_marca_passa_pelo_extrator(tmp_path):
    com_sobra = pdf_postico("resolve") + b" \r\n" + b"\x00" * 2000
    bruto = escrever_bruto(tmp_path / "bruto", ITENS[:1], ["resolve"])
    escrever_pdf(bruto, "resolve", com_sobra)

    def extrair_o_que_veio(caminho):
        return {"total_paginas": 1, "paginas_ocr": 0, "paginas": [{"texto": "a" * 250}]}

    manifesto = montar(bruto, tmp_path / "retrato", extrator=extrair_o_que_veio)
    ato, = dados.ler_atos(tmp_path / "retrato")
    assert (ato["situacao"], ato["bytes_pdf"], manifesto["pdfs_sem_fim"]) == ("ok", len(com_sobra), 0)


def test_o_resumo_do_comando_mostra_os_pdfs_sem_a_marca_do_fim(tmp_path, capsys):
    bruto = escrever_bruto(tmp_path / "bruto", ITENS[:1], ["resolve"])
    escrever_pdf(bruto, "resolve", CORTADO)
    assert main(["montar", "--bruto", str(bruto), "--saida", str(tmp_path / "para")]) == 0
    erro = capsys.readouterr().err
    assert "PDFs sem a marca do fim: 1" in erro and MOTIVO in erro


# -- o CPF e o SIAPE -----------------------------------------------------------------------------------------------
def cpf(base="123456789"):
    """Um CPF de verificadores certos, montado na hora: nenhum fica escrito no arquivo.

    Feito à mão para a base 000000001: a primeira soma é 1×2 = 2, resto 2, dígito 9; a segunda é 1×3 + 9×2 = 21,
    resto 10, dígito 1. Resto 0 ou 1 dá dígito 0.
    """
    digitos = base
    for _ in range(2):
        resto = sum(int(d) * peso for d, peso in zip(digitos, range(len(digitos) + 1, 1, -1))) % 11
        digitos += str(0 if resto < 2 else 11 - resto)
    return digitos


def pontuado(numero):
    return f"{numero[:3]}.{numero[3:6]}.{numero[6:9]}-{numero[9:]}"


def um_ato(tmp_path, paginas):
    """Monta um ato só, com essas páginas, e devolve a linha dele, o texto gravado e o manifesto."""
    retrato = montar_de(tmp_path, [item("Resolução nº 1/12-CEPE", "2012-03-20", "um")], {"um": paginas})
    ato, = dados.ler_atos(retrato)
    return ato, dados.ler_textos(retrato).get(ato["id"]), dados.ler_manifesto(retrato)


def test_o_numero_sai_do_texto_antes_das_medidas(tmp_path):
    antes = "Requer " + pontuado(cpf()) + ", matrícula SIAPE 1234567, " + "a" * 100 + " RESOLVE:"
    depois = "Art. 1º Ao portador do CPF " + cpf("987654321") + " " + "b" * 200
    ato, texto, _ = um_ato(tmp_path, [antes, depois])
    cabecalho = "Requer [omitido], matrícula SIAPE [omitido], " + "a" * 100 + " RESOLVE:\n"
    assert texto == cabecalho + "Art. 1º Ao portador do CPF [omitido] " + "b" * 200
    assert (ato["caracteres"], ato["inicio_dispositivo"], ato["corte"]) == (len(texto), len(cabecalho), "resolve")


def test_o_minimo_de_caracteres_se_conta_no_texto_ja_trocado(tmp_path):
    # São 202 caracteres com o número e 197 com a marca, que é cinco menor.
    ato, texto, manifesto = um_ato(tmp_path, ["a" * 187 + " " + pontuado(cpf())])
    assert (ato["situacao"], ato["caracteres"], texto) == ("sem_texto", 197, None)
    assert manifesto["omitidos"] == {"cpf": 0, "siape": 0, "email": 0, "atos": 0}


def test_a_troca_vem_depois_da_composicao_do_texto(tmp_path):
    # Do rótulo ao número são 30 caracteres com o acento na letra, e 59 com o acento à parte.
    _, texto, _ = um_ato(tmp_path, ["a" * 250 + " SIAPE " + decompor("é" * 29) + "1234567."])
    assert texto == "a" * 250 + " SIAPE " + "é" * 29 + "[omitido]."


def test_o_manifesto_conta_as_trocas_e_os_atos_so_dos_textos_publicados(tmp_path):
    enchimento = " " + "a" * 250
    itens = [item(f"Resolução nº {n}/12-CEPE", "2012-03-20", nome) for n, nome in enumerate(
        ("dois", "um", "nenhum"), 1)] + [item("Resolução nº 4/12-CEPE", "2012-03-20", "individual",
                                              "Nega provimento a recurso.")]
    paginas = {"dois": [f"CPF {cpf()} e {pontuado(cpf('000000001'))}, SIAPE 1234567" + enchimento],
               "um": ["SIAPE 0000000" + enchimento], "nenhum": [enchimento],
               "individual": [f"CPF {cpf()} e SIAPE 1234567" + enchimento]}
    manifesto = dados.ler_manifesto(montar_de(tmp_path, itens, paginas))
    assert manifesto["omitidos"] == {"cpf": 2, "siape": 2, "email": 0, "atos": 2}


def test_o_email_de_fora_sai_do_texto_publicado_e_e_contado(tmp_path):
    de_fora, da_casa = "fulano" + "@" + "provedor.com", "secretaria" + "@" + "ufpr.br"
    enchimento = " " + "a" * 250
    itens = [item("Resolução nº 1/12-CEPE", "2012-03-20", "dois"), item("Resolução nº 2/12-CEPE", "2012-03-20", "um"),
             item("Resolução nº 3/12-CEPE", "2012-03-20", "individual", "Nega provimento a recurso.")]
    paginas = {"dois": [f"{de_fora}, {da_casa} e {de_fora}{enchimento}"], "um": [de_fora + enchimento],
               "individual": [de_fora + enchimento]}
    retrato = montar_de(tmp_path, itens, paginas)
    assert dados.ler_textos(retrato) == {
        "cepe-resolucao-1-2012": f"[omitido], {da_casa} e [omitido]{enchimento}",
        "cepe-resolucao-2-2012": "[omitido]" + enchimento}
    atos = {ato["id"]: ato for ato in dados.ler_atos(retrato)}
    assert atos["cepe-resolucao-2-2012"]["caracteres"] == len("[omitido]" + enchimento)
    assert dados.ler_manifesto(retrato)["omitidos"] == {"cpf": 0, "siape": 0, "email": 3, "atos": 2}


def test_o_titulo_e_a_ementa_nao_sao_trocados(tmp_path):
    itens = [item("Resolução do SIAPE 1234567", "2012-03-20", "um", "Cita o SIAPE 0000000.")]
    ato, = dados.ler_atos(montar_de(tmp_path, itens, {}))
    assert (ato["titulo"], ato["ementa"]) == ("Resolução do SIAPE 1234567", "Cita o SIAPE 0000000.")


# -- a lista dos atos individuais ----------------------------------------------------------------------------------
def montar_com_lista(tmp_path, linhas, itens=ITENS, paginas=PAGINAS):
    """Monta com uma lista de atos individuais escrita pelo teste, e devolve a pasta do retrato."""
    bruto = escrever_bruto(tmp_path / "bruto", itens, paginas)
    lista = tmp_path / "lista.txt"
    lista.write_text("".join(linha + "\n" for linha in linhas), encoding="utf-8")
    montar(bruto, tmp_path / "retrato", extrator=extrator_de(paginas), individuais=lista)
    return tmp_path / "retrato"


def test_o_ato_da_lista_sai_individual_alem_dos_da_regra_da_ementa(tmp_path):
    retrato = montar_com_lista(tmp_path, ["cepe-resolucao-10-2020"])
    ato = {ato["id"]: ato for ato in dados.ler_atos(retrato)}["cepe-resolucao-10-2020"]
    assert (ato["efeito"], ato["ementa"], ato["url_pdf"]) == ("individual", "", "")
    assert "cepe-resolucao-10-2020" not in dados.ler_textos(retrato)
    manifesto = dados.ler_manifesto(retrato)
    assert manifesto["contagens"]["efeito"] == {"geral": 5, "individual": 3}
    assert manifesto["individuais_por_lista"] == 1


def test_o_ato_que_a_regra_tambem_pega_nao_conta_como_so_da_lista(tmp_path):
    retrato = montar_com_lista(tmp_path, ["coplad-resolucao-7-2018", "cepe-resolucao-8-2018"])
    manifesto = dados.ler_manifesto(retrato)
    assert manifesto["contagens"]["efeito"] == {"geral": 6, "individual": 2}
    assert manifesto["individuais_por_lista"] == 0


def test_na_lista_nao_contam_o_comentario_a_linha_vazia_e_os_brancos_em_volta(tmp_path, capsys):
    retrato = montar_com_lista(
        tmp_path, ["# cepe-resolucao-10-2020", "", "   ", "  coun-instrucao_normativa-3-2019  \r", "#"])
    efeitos = {ato["id"]: ato["efeito"] for ato in dados.ler_atos(retrato)}
    assert (efeitos["cepe-resolucao-10-2020"], efeitos["coun-instrucao_normativa-3-2019"]) == ("geral", "individual")
    assert "não estão na coleta" not in capsys.readouterr().err


def test_o_id_da_lista_que_nao_esta_na_coleta_so_avisa_quantos_sao(tmp_path, capsys):
    retrato = montar_com_lista(tmp_path, ["coun-resolucao-1-1990", "cepe-resolucao-10-2020", "coun-resolucao-2-1990"])
    assert "ids da lista de atos individuais que não estão na coleta: 2\n" in capsys.readouterr().err
    assert dados.ler_manifesto(retrato)["individuais_por_lista"] == 1


def test_sem_o_arquivo_da_lista_a_montagem_para_sem_gravar(tmp_path):
    bruto = escrever_bruto(tmp_path / "bruto", ITENS, PAGINAS)
    with pytest.raises(FileNotFoundError):
        montar(bruto, tmp_path / "retrato", extrator=extrator_de(PAGINAS), individuais=tmp_path / "nada.txt")
    assert not (tmp_path / "retrato").exists()


DA_CONFERENCIA = [
    "coplad-resolucao-17-2018", "coplad-resolucao-17-2022", "coplad-resolucao-27-2022", "coplad-resolucao-8-2025",
    "coun-resolucao-1-2024", "coun-resolucao-20-2025", "coun-resolucao-24-2026", "coun-resolucao-25-2026",
    "coun-resolucao-29-2025", "coun-resolucao-30-2025", "coun-resolucao-32-2025", "coun-resolucao-37-2026",
    "coun-resolucao-46-2011-a", "coun-resolucao-5-2025"]

FORMA_DE_CHAVE = re.compile(r"[a-z]+-[a-z_]+-\d+-\d{4}(-[a-z])?$")
SEM_CHAVE = re.compile(r"ato-[0-9a-f]{10}")


def linhas_da_lista_publicada():
    """As linhas de `individuais.txt` sem os brancos em volta, na ordem do arquivo."""
    return [linha.strip() for linha in INDIVIDUAIS.read_text(encoding="utf-8-sig").split("\n")]


def test_a_lista_publicada_guarda_15_ids_distintos_em_ordem_alfabetica():
    """A lista que vai no pacote: 15 `id` sem repetição, cada um no seu lugar alfabético; 14 têm a forma da chave de uma
    norma e 1 não tem, e nenhum deles traz comentário colado."""
    linhas = linhas_da_lista_publicada()
    ids = [linha for linha in linhas if linha and not linha.startswith("#")]
    assert len(ids) == len(set(ids)) == 15
    assert ids == sorted(ids)
    com_chave = [id_ for id_ in ids if FORMA_DE_CHAVE.fullmatch(id_)]
    assert len(com_chave) == 14
    assert all(SEM_CHAVE.fullmatch(id_) for id_ in set(ids) - set(com_chave))
    # Os comentários ficam só no cabeçalho: do primeiro `id` em diante não há linha de comentário.
    assert not any(linha.startswith("#") for linha in linhas[linhas.index(ids[0]):])


def test_a_lista_do_repositorio_marca_os_atos_da_conferencia_da_coleta(tmp_path, capsys):
    def titulo(id_):
        conselho, _, numero, ano, *sufixo = id_.split("-")
        return f"Resolução nº {'-'.join([numero, *sufixo]).upper()}/{ano[2:]}-{conselho.upper()}"

    itens = [item(titulo(id_), "2025-01-01", id_) for id_ in DA_CONFERENCIA]
    retrato = montar_de(tmp_path, itens, {})
    assert {ato["id"]: ato["efeito"] for ato in dados.ler_atos(retrato)} == dict.fromkeys(DA_CONFERENCIA, "individual")
    assert dados.ler_manifesto(retrato)["individuais_por_lista"] == 14
    assert "ids da lista de atos individuais que não estão na coleta: 1\n" in capsys.readouterr().err


def test_o_retrato_com_omissoes_e_lista_passa_na_validacao_dos_dados(tmp_path):
    texto = f"CPF {pontuado(cpf())} e {cpf('987654321')[:10]}0, SIAPE 1234567, fulano" + "@" + "provedor.com " + "a" * 250
    itens = [item("Resolução nº 1/12-CEPE", "2012-03-20", "um"), item("Resolução nº 2/12-CEPE", "2012-03-20", "dois")]
    retrato = montar_com_lista(tmp_path, ["cepe-resolucao-2-2012"], itens, {"um": [texto], "dois": [texto]})
    assert dados.validar_dados(retrato) == []
