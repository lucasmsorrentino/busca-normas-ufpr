"""O retrato público versionado e o dicionário dele, em `data/`.

Os dois são lidos da raiz do repositório, seja qual for a variável `ESTUDO_DADOS`.
"""

import csv
import gzip
import io
import json
import re
from pathlib import Path

from estudo import dados

RAIZ = Path(__file__).resolve().parents[1]
RETRATO = RAIZ / "data" / "publico"
LEIAME = RAIZ / "data" / "LEIAME.md"
CACHE = RETRATO / "cache"
TITULO_DO_DICIONARIO = "## Dicionário de `atos.csv`"
TITULO_DOS_CACHES = "## `cache/`: o que as rodadas com modelos gravaram"
TITULO_DOS_ARQUIVOS = "### Os arquivos"
TITULO_DO_RANKING = "### As colunas do ranking dos vetores"
TITULO_DA_FICHA_DOS_VETORES = "### As chaves das fichas dos vetores"
TITULO_DA_FICHA_DO_REORDENAMENTO = "### As chaves das fichas do reordenamento"
TITULO_DAS_LINHAS_DO_REORDENAMENTO = "### As chaves das linhas do reordenamento"
TITULO_DOS_COMANDOS = "### Como gerar os caches de novo"
# O que a coluna «Braço» aceita, e de que braços fala.
BRACOS_DITOS = {"os dois": dados.BRACOS_DO_LLM, **{braco: (braco,) for braco in dados.BRACOS_DO_LLM}}


def trecho_do_leiame(titulo, *dentro_de):
    """O texto de uma seção do dicionário, até o próximo título do mesmo nível ou de um nível acima. Vazio se não há."""
    texto = LEIAME.read_text(encoding="utf-8")
    for cabecalho in (*dentro_de, titulo):
        nivel = len(cabecalho) - len(cabecalho.lstrip("#"))
        partes = texto.split(f"\n{cabecalho}\n")
        texto = re.split(rf"\n#{{1,{nivel}}} ", f"\n{partes[1]}")[0] if len(partes) == 2 else ""
    return texto


def linhas_da_tabela(secao):
    """As células de cada linha da tabela de uma seção, sem o cabeçalho."""
    linhas = [linha for linha in secao.split("\n") if linha.startswith("|")]
    return [[celula.strip() for celula in linha.strip("|").split("|")] for linha in linhas[2:]]


def primeira_coluna(secao):
    """A primeira célula de cada linha da tabela de uma seção, sem as crases."""
    return [linha[0].replace("`", "") for linha in linhas_da_tabela(secao)]


def colunas_descritas():
    return primeira_coluna(trecho_do_leiame(TITULO_DO_DICIONARIO))


def chaves_descritas_do_braco(titulo, braco):
    """As chaves que a tabela de uma seção dos caches dá ao braço, na ordem dela. A segunda coluna é a do braço."""
    linhas = linhas_da_tabela(trecho_do_leiame(titulo, TITULO_DOS_CACHES))
    return [linha[0].replace("`", "") for linha in linhas if braco in BRACOS_DITOS[linha[1].replace("`", "")]]


def chaves(objeto, prefixo=""):
    """As chaves de um objeto JSON, na ordem dele. A de um objeto de dentro vem com o caminho: `divisao.modo`."""
    achadas = []
    for chave, valor in objeto.items():
        achadas += chaves(valor, f"{prefixo}{chave}.") if isinstance(valor, dict) else [f"{prefixo}{chave}"]
    return achadas


def ler_ficha(caminho):
    return json.loads(caminho.read_text(encoding="utf-8"))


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


def test_o_dicionario_cita_exatamente_os_arquivos_de_cache():
    linhas = linhas_da_tabela(trecho_do_leiame(TITULO_DOS_ARQUIVOS, TITULO_DOS_CACHES))
    citados = [nome for linha in linhas for nome in re.findall("`([^`]+)`", linha[0])]
    assert sorted(citados) == sorted(arquivo.name for arquivo in CACHE.iterdir())


def test_o_dicionario_descreve_exatamente_as_colunas_do_ranking_na_ordem():
    descritas = primeira_coluna(trecho_do_leiame(TITULO_DO_RANKING, TITULO_DOS_CACHES))
    rankings = sorted(CACHE.glob("denso_*.csv.gz"))
    assert rankings
    for ranking in rankings:
        with gzip.open(ranking, "rt", encoding="utf-8", newline="") as aberto:
            cabecalho = next(csv.reader(io.StringIO(aberto.readline())))
        assert descritas == cabecalho, ranking.name


def test_o_dicionario_descreve_exatamente_as_chaves_das_fichas_dos_vetores_na_ordem():
    descritas = primeira_coluna(trecho_do_leiame(TITULO_DA_FICHA_DOS_VETORES, TITULO_DOS_CACHES))
    fichas = sorted(CACHE.glob("denso_*.json"))
    assert fichas
    for ficha in fichas:
        assert descritas == chaves(ler_ficha(ficha)), ficha.name


def test_o_dicionario_descreve_exatamente_as_chaves_das_fichas_do_reordenamento_na_ordem():
    for braco in dados.BRACOS_DO_LLM:
        ficha = ler_ficha((CACHE / dados.cache_llm(braco)).with_suffix(".json"))
        assert chaves_descritas_do_braco(TITULO_DA_FICHA_DO_REORDENAMENTO, braco) == chaves(ficha), braco


def test_o_dicionario_descreve_exatamente_as_chaves_das_linhas_do_reordenamento_na_ordem():
    for braco in dados.BRACOS_DO_LLM:
        descritas = chaves_descritas_do_braco(TITULO_DAS_LINHAS_DO_REORDENAMENTO, braco)
        conteudo = (CACHE / dados.cache_llm(braco)).read_text(encoding="utf-8")
        linhas = [json.loads(linha) for linha in conteudo.split("\n") if linha]
        # Há chave que só algumas linhas têm: cada linha se confere com as descritas que ela traz.
        for linha in linhas:
            assert list(linha) == [chave for chave in descritas if chave in linha], braco
        assert set(descritas) == {chave for linha in linhas for chave in linha}, braco


def test_o_dicionario_diz_o_comando_que_gera_cada_cache():
    secao = trecho_do_leiame(TITULO_DOS_COMANDOS, TITULO_DOS_CACHES)
    assert sorted(re.findall(r"^python -m estudo (\S+)", secao, re.MULTILINE)) == ["reordenar", "vetores"]
