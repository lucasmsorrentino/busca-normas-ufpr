"""O retrato público versionado e o dicionário dele, em `data/`.

Os dois são lidos da raiz do repositório, seja qual for a variável `ESTUDO_DADOS`.
"""

import re
from pathlib import Path

from estudo import dados

RAIZ = Path(__file__).resolve().parents[1]
RETRATO = RAIZ / "data" / "publico"
LEIAME = RAIZ / "data" / "LEIAME.md"
TITULO_DO_DICIONARIO = "## Dicionário de `atos.csv`"


def colunas_descritas():
    """A primeira célula de cada linha da tabela da seção do dicionário, sem o cabeçalho e sem as crases."""
    texto = LEIAME.read_text(encoding="utf-8")
    secao = texto.split(f"\n{TITULO_DO_DICIONARIO}\n")[1].split("\n## ")[0]
    linhas = [linha for linha in secao.split("\n") if linha.startswith("|")]
    return [re.sub("`", "", linha.split("|")[1]).strip() for linha in linhas[2:]]


def test_o_dicionario_descreve_exatamente_as_colunas_da_tabela_na_ordem():
    assert colunas_descritas() == list(dados.COLUNAS_DOS_ATOS)


def test_o_retrato_versionado_e_valido():
    assert dados.validar_dados(RETRATO) == []


def test_ato_individual_nao_tem_ementa_nem_endereco_nem_texto():
    atos = dados.ler_atos(RETRATO)
    individuais = {ato["id"] for ato in atos if ato["efeito"] == "individual"}
    assert individuais
    assert [ato["id"] for ato in atos if ato["id"] in individuais and (ato["ementa"] or ato["url_pdf"])] == []
    assert sorted(individuais & set(dados.ler_textos(RETRATO))) == []
