"""A análise do estudo, por `python -m estudo analisar` e por `estudo.analise.analisar`.

O retrato é o da tabela `ATOS`, escrito à mão, e a conta de cada número esperado também se faz à mão a partir dela. O
tipo de cada ato diz o que a busca por palavras consegue:

- `facil`: o dispositivo fala do assunto com outras palavras em volta. O ato sai em primeiro em toda condição;
- `copia`: o dispositivo só fala do assunto na cópia literal da ementa. Sem ela, o ato não é achado;
- `mudo`: o dispositivo não tem palavra nenhuma da ementa, nem o de outro ato. No dispositivo, a consulta não tem nenhum
  candidato; no texto inteiro, o cabeçalho traz a ementa.

A metade de cada consulta, pela impressão da ementa, está anotada na tabela.
"""

import csv
import gzip
import hashlib
import json
import math
import re
import shutil
import socket
import sys
import time
from pathlib import Path

import pytest
from threadpoolctl import threadpool_limits

from estudo import dados, fusao, lexical, tarefa
from estudo.__main__ import main
from estudo.analise import analisar
from estudo.metricas import comparar, resumo

MINIMO = Path(__file__).resolve().parent / "fixtures" / "estudo" / "minimo"
EXEMPLO = MINIMO.parent / "resultados_exemplo.json"

# id, metade, tipo, páginas com OCR, ementa
ATOS = [
    ("cepe-resolucao-1-1994", "teste", "facil", 1, "Fixa normas para calendário escolar na universidade."),
    ("cepe-resolucao-2-1995", "teste", "facil", 2, "Fixa normas para bolsa monitoria na universidade."),
    ("cepe-resolucao-3-1998", "teste", "facil", 0, "Aprova normas para diploma estrangeiro na universidade."),
    ("cepe-resolucao-4-2001", "teste", "facil", 0, "Fixa normas para afastamento remunerado na universidade."),
    ("cepe-resolucao-5-2004", "teste", "facil", 0, "Aprova normas para eleição departamental na universidade."),
    ("cepe-resolucao-6-2012", "teste", "facil", 0, "Altera normas para especialização noturna na universidade."),
    ("cepe-resolucao-7-1999", "teste", "mudo", 1, "Dispõe sobre concurso docente nos campi do interior."),
    ("coplad-resolucao-1-1996", "teste", "facil", 1, "Aprova normas para patente industrial na universidade."),
    ("coplad-resolucao-2-2003", "teste", "facil", 0, "Altera normas para moradia estudantil na universidade."),
    ("coplad-resolucao-3-2008", "teste", "facil", 0, "Cria normas para transporte fluvial na universidade."),
    ("coplad-resolucao-4-2015", "teste", "facil", 0, "Cria normas para herbário regional na universidade."),
    ("coplad-resolucao-5-2006", "teste", "mudo", 0, "Dispõe sobre vestibular indígena nos campi do interior."),
    ("coun-resolucao-1-2011", "teste", "facil", 0, "Regulamenta normas para museu arqueológico na universidade."),
    ("coun-resolucao-2-2013", "teste", "facil", 0, "Institui normas para fazenda experimental na universidade."),
    ("coun-resolucao-3-2016", "teste", "facil", 0, "Estabelece normas para editora acadêmica na universidade."),
    ("coun-resolucao-4-2022", "teste", "facil", 0, "Autoriza normas para creche comunitária na universidade."),
    ("coun-resolucao-5-2018", "teste", "mudo", 0, "Dispõe sobre hospital veterinário nos campi do interior."),
    ("concur-resolucao-1-2005", "teste", "copia", 0, "Disciplina o restaurante popular na universidade."),
    ("concur-resolucao-2-2021", "teste", "mudo", 0, "Dispõe sobre reciclagem química nos campi do interior."),
    ("ato-0a1b2c3d4e", "teste", "copia", 0, "Define o intercâmbio internacional na universidade."),
    ("cepe-resolucao-21-1997", "dev", "facil", 0, "Fixa normas para estágio obrigatório na universidade."),
    ("cepe-resolucao-22-2002", "dev", "facil", 0, "Aprova normas para auditório central na universidade."),
    ("cepe-resolucao-23-2007", "dev", "facil", 0, "Fixa normas para orquestra filarmônica na universidade."),
    ("cepe-resolucao-24-2010", "dev", "facil", 0, "Aprova normas para biotério setorial na universidade."),
    ("cepe-resolucao-25-2003", "dev", "mudo", 0, "Dispõe sobre taxa bancária nos campi do interior."),
    ("coplad-resolucao-21-2000", "dev", "facil", 0, "Cria normas para piscina olímpica na universidade."),
    ("coplad-resolucao-22-2014", "dev", "facil", 0, "Fixa normas para seguro predial na universidade."),
    ("coplad-resolucao-23-2011", "dev", "mudo", 0, "Dispõe sobre extensão rural nos campi do interior."),
    ("coun-resolucao-21-2009", "dev", "facil", 0, "Aprova normas para laboratório multiusuário na universidade."),
    ("coun-resolucao-22-2017", "dev", "facil", 0, "Altera normas para arquivo histórico na universidade."),
]
TESTE = sorted(id_ for id_, metade, *_ in ATOS if metade == "teste")
DEV = sorted(id_ for id_, metade, *_ in ATOS if metade == "dev")
TIPO = {id_: tipo for id_, _, tipo, *_ in ATOS}
EMENTAS = {id_: ementa for id_, _, _, _, ementa in ATOS}
FIM = "\nArt. 2º Entra em vigor na data da publicação."


def assunto(ementa):
    """As duas palavras de que trata a ementa de um ato fácil."""
    return " ".join(ementa.split()[3:5])


def dispositivo(tipo, ementa):
    return {"facil": f"Art. 1º Trata de {assunto(ementa)} na universidade.", "copia": f"Art. 1º {ementa}",
            "mudo": "Art. 1º Ficam valendo os anexos."}[tipo] + FIM


def linha(id_, ementa, ocr=0, cabecalho=0, texto="", **mudancas):
    """Uma linha de `atos.csv`. O conselho e o ano saem do id; o ato sem chave não tem nenhum dos dois."""
    partes = id_.split("-")
    com_chave = len(partes) == 4
    endereco = "" if mudancas.get("efeito") == "individual" else f"https://soc.ufpr.br/exemplo/{id_}.pdf"
    return dict.fromkeys(dados.COLUNAS_DOS_ATOS, "") | {
        "id": id_, "titulo": f"Título de {id_}", "conselho": partes[0].upper() if com_chave else "",
        "tipo": "resolucao" if com_chave else "outro", "ano": int(partes[3]) if com_chave else "",
        "data_publicacao": f"{partes[3]}-05-02" if com_chave else "2019-05-02", "ementa": ementa, "bytes_pdf": 1,
        "paginas": 3, "paginas_ocr": ocr, "caracteres": len(texto), "inicio_dispositivo": cabecalho, "corte": "resolve",
        "url_pdf": endereco, "situacao": "ok", "efeito": "geral"} | mudancas


def gravar_retrato(pasta, ementas=None, dispositivos=None, atos=ATOS, cortes=None):
    """Grava em `pasta` um retrato válido, sem cache, e devolve a pasta.

    `ementas` troca a ementa na tabela, e não no texto, que continua o do ato. `dispositivos` troca o dispositivo.
    `cortes` troca o `corte`, que é `resolve`: no ato com `nenhum`, o dispositivo é o texto inteiro.
    """
    linhas, textos = [], {}
    for id_, _, tipo, ocr, ementa in atos:
        cabecalho = f"RESOLUÇÃO DE {id_}\n{ementa}\nO CONSELHO, no uso das atribuições, RESOLVE:\n"
        textos[id_] = cabecalho + (dispositivos or {}).get(id_, dispositivo(tipo, ementa))
        corte = (cortes or {}).get(id_, "resolve")
        inicio = 0 if corte == "nenhum" else len(cabecalho)
        linhas.append(linha(id_, (ementas or {}).get(id_, ementa), ocr, inicio, textos[id_], corte=corte))
    # Três atos de fora da população: sem PDF, sem texto e de efeito individual.
    linhas += [
        linha("coplad-resolucao-91-1993", "Aprova o plano de obras do ano seguinte.", corte="nenhum", situacao="sem_pdf"),
        linha("concur-resolucao-93-2005", "Aprova as contas do ano anterior.", corte="nenhum", situacao="sem_texto"),
        linha("cepe-resolucao-92-2001", "", efeito="individual")]
    dados.gravar_atos(pasta, linhas)
    dados.gravar_textos(pasta, textos)
    dados.gravar_manifesto(pasta, {
        "coletado_em": "2026-12-25T00:00:00", "fonte": "https://soc.ufpr.br/", "paginas_da_listagem": 1, "commit": "x",
        "omitidos": {"cpf": 0, "siape": 0, "email": 0, "atos": 0}, "individuais_por_lista": 0,
        "contagens": dados.contar_atos(dados.ler_atos(pasta)), "arquivos": dados.descrever_arquivos(pasta)})
    return pasta


def gravar_denso(pasta, configuracao, condicao, posicao, faltam=(), **mudancas):
    """Grava à mão o cache de um vetor: em cada consulta, o ato certo na `posicao(id)`, ou em nenhuma se ela é 0.

    Os outros lugares são de outros atos, na ordem do id. `faltam` são as consultas que o cache não traz.
    """
    tamanho, sobreposicao = {"gemma300": (300, 0), "e5_800": (800, 150)}[configuracao]
    ranking = {}
    for id_ in sorted(EMENTAS):
        if id_ not in faltam:
            lista = [outro for outro in sorted(EMENTAS) if outro != id_][:12]
            if posicao(id_):
                lista.insert(posicao(id_) - 1, id_)
            ranking[id_] = [(ato, 1 - n / 100) for n, ato in enumerate(lista)]
    documentos = tarefa.documentos(dados.ler_atos(pasta), dados.ler_textos(pasta), condicao)
    trechos = lexical.trechos_dos_documentos(documentos, tamanho, sobreposicao)
    base = Path(pasta) / "cache" / f"denso_{configuracao}_{condicao}"
    dados.gravar_ranking(base.with_suffix(".csv.gz"), ranking)
    dados.gravar_json(base.with_suffix(".json"), {
        "insumos": dados.insumos(pasta), "sha256_trechos": lexical.impressao_dos_trechos(trechos), "segundos": 40.0,
        "segundos_consultas": 6.0, "equipamento": "placa de teste"} | mudancas)


# Um ato sem corte, dos que já repetem a ementa nos artigos.
UM_SEM_CORTE = {"concur-resolucao-1-2005": "nenhum"}


def gravar_vetores(pasta, faltam=()):
    """Os quatro caches. No dispositivo, o `gemma300` acerta tudo no teste e vai mal no desenvolvimento."""
    gravar_denso(pasta, "gemma300", "dispositivo", lambda id_: 1 if id_ in TESTE else 4, faltam)
    gravar_denso(pasta, "gemma300", "inteiro", lambda id_: 2)
    gravar_denso(pasta, "e5_800", "dispositivo", lambda id_: 2)
    gravar_denso(pasta, "e5_800", "inteiro", lambda id_: 2)


def certo_na(posicao):
    """A ordem que põe o ato certo nessa posição, se ele está entre os candidatos, e deixa os outros como vieram."""
    def ordenar(consulta, candidatos):
        outros = [ato for ato in candidatos if ato != consulta]
        return outros[:posicao - 1] + [consulta] * (consulta in candidatos) + outros[posicao - 1:]
    return ordenar


def gravar_llm(pasta, braco, entrada, ordenar, metodo="bm25", falhas=(), consultas=TESTE):
    """Grava à mão o cache de um braço. `entrada` tem os atos de cada consulta, na ordem do ranking de entrada."""
    linhas = []
    for consulta in consultas:
        candidatos, falha = entrada.get(consulta, [])[:10], consulta in falhas
        registro = {
            "consulta_id": consulta, "candidatos": candidatos, "falha": falha,
            "ordem": candidatos if falha else ordenar(consulta, candidatos),
            "tokens_entrada": None if falha else 1000, "tokens_saida": None if falha else 10,
            "segundos": 8.0 if falha else 2.0}
        linhas.append(registro | ({"custo_usd": 0.01, "tokens_de_raciocinio": 5} if braco == "sonnet" else {}))
    arquivo = Path(pasta) / "cache" / f"llm_reordenar_{braco}.jsonl"
    arquivo.parent.mkdir(exist_ok=True)
    arquivo.write_text("".join(json.dumps(registro) + "\n" for registro in linhas), encoding="utf-8")
    dados.gravar_json(arquivo.with_suffix(".json"), {
        "insumos": dados.insumos(pasta), "sha256_prompt": hashlib.sha256(dados.PROMPT_DO_LLM.read_bytes()).hexdigest(),
        "metodo_de_entrada": metodo, "braco": braco, "modelo": f"modelo-{braco}", "servico": {"nome": f"serviço {braco}"}})


def gravados(saida):
    return json.loads((Path(saida) / "resultados.json").read_text(encoding="utf-8"))


def ranking_gravado(saida, nome):
    """As consultas de um arquivo de ranking, cada uma com os atos na ordem do arquivo."""
    with gzip.open(Path(saida) / "rankings" / f"{nome}.csv.gz", "rt", encoding="utf-8", newline="") as arquivo:
        achados = {}
        for registro in csv.DictReader(arquivo):
            achados.setdefault(registro["consulta_id"], []).append(registro["ato_id"])
    return achados


def mrr(ranking, consultas):
    """A MRR@10 feita à parte: a média de 1 sobre a posição do ato certo, que é o da própria consulta."""
    posicoes = [ranking.get(c, [])[:10].index(c) + 1 if c in ranking.get(c, [])[:10] else 0 for c in consultas]
    return sum(1 / p for p in posicoes if p) / len(posicoes)


def medida(resultados, metodo, condicao="dispositivo", metrica="mrr_10"):
    return resultados["metodos"][metodo][condicao][metrica]["valor"]


def comparacao(resultados, hipotese, condicao="dispositivo"):
    [achada] = [c for c in resultados["comparacoes"] if (c["hipotese"], c["condicao"]) == (hipotese, condicao)]
    return achada


def fora(resultados):
    return {item["o_que"]: item["motivo"] for item in resultados["nao_medidos"]}


@pytest.fixture(scope="module")
def sem_cache(tmp_path_factory):
    """A análise do retrato sem cache nenhum: a pasta dos dados, a da saída e os resultados."""
    pasta, saida = tmp_path_factory.mktemp("dados"), tmp_path_factory.mktemp("saida")
    analisar(gravar_retrato(pasta), saida)
    return pasta, saida, gravados(saida)


# -- sem cache nenhum ----------------------------------------------------------------------------------------------
def test_a_busca_por_palavras_e_medida_no_teste_nas_tres_condicoes(sem_cache):
    _, _, resultados = sem_cache
    # Das 20 consultas do teste, 4 são mudas no dispositivo, e outras 2 só se acham pela cópia da ementa.
    certas = {"inteiro": 1.0, "dispositivo": 16 / 20, "dispositivo_sem_ementa": 14 / 20}
    for metodo in ("tfidf", "bm25"):
        assert set(resultados["metodos"][metodo]) == set(certas)
        for condicao, certa in certas.items():
            assert resultados["metodos"][metodo][condicao]["n"] == 20
            for metrica in ("recall_1", "recall_10", "mrr_10"):
                assert medida(resultados, metodo, condicao, metrica) == pytest.approx(certa)


def test_o_acaso_e_o_valor_esperado_do_sorteio_entre_os_30_atos(sem_cache):
    _, _, resultados = sem_cache
    assert resultados["metodos"]["acaso"]["dispositivo"]["n"] == 20
    assert medida(resultados, "acaso", metrica="recall_1") == pytest.approx(1 / 30)
    assert medida(resultados, "acaso", metrica="recall_10") == pytest.approx(10 / 30)
    # A soma dos recíprocos de 1 a 10 é 2,9289682...
    assert medida(resultados, "acaso") == pytest.approx(2.9289682539682538 / 30)


def test_o_intervalo_sorteia_o_grupo_de_ementa_igual(tmp_path):
    # As quatro consultas mudas do teste com a mesma ementa são um grupo só, e valem 0 no dispositivo.
    mudas = [id_ for id_ in TESTE if TIPO[id_] == "mudo"]
    resultados = analisar(gravar_retrato(tmp_path / "dados", dict.fromkeys(mudas, EMENTAS[mudas[0]])),
                          tmp_path / "saida")
    esperado = resumo([0.0 if id_ in mudas else 1.0 for id_ in TESTE],
                      ["mudas" if id_ in mudas else id_ for id_ in TESTE])
    assert resultados["metodos"]["bm25"]["dispositivo"]["mrr_10"]["intervalo"] == list(esperado["intervalo"])


def test_consulta_sem_candidato_na_fusao_vale_zero_e_fica_no_n(sem_cache):
    _, saida, resultados = sem_cache
    muda = "cepe-resolucao-7-1999"
    assert muda in ranking_gravado(saida, "bm25_inteiro") and muda not in ranking_gravado(saida, "fusao_dispositivo")
    assert resultados["metodos"]["fusao"]["dispositivo"]["n"] == resultados["metodos"]["bm25"]["inteiro"]["n"] == 20
    assert medida(resultados, "fusao") <= 16 / 20


def test_o_que_falta_por_nao_haver_cache_sai_em_nao_medidos(sem_cache):
    _, _, resultados = sem_cache
    assert set(fora(resultados)) == {
        "vetor_gemma300", "vetor_e5_800", "rrf", "llm_sonnet", "llm_local", "H2", "H3", "H4", "H5", "H6", "H7"}
    assert [c["hipotese"] for c in resultados["comparacoes"]] == ["H1"]
    assert dados.validar_resultados(resultados) == []


def test_os_rankings_em_disco_trazem_as_consultas_das_duas_metades(sem_cache):
    _, saida, _ = sem_cache
    assert {arquivo.name for arquivo in (saida / "rankings").iterdir()} == {
        f"{nome}.csv.gz" for nome in (
            "tfidf_inteiro", "tfidf_dispositivo", "tfidf_dispositivo_sem_ementa", "bm25_inteiro", "bm25_dispositivo",
            "bm25_dispositivo_sem_ementa", "fusao_dispositivo")}
    assert set(ranking_gravado(saida, "bm25_inteiro")) == set(TESTE + DEV)
    # No dispositivo, a consulta muda não tem candidato, e não ocupa linha.
    com_candidato = {id_ for id_ in TESTE + DEV if TIPO[id_] != "mudo"}
    assert set(ranking_gravado(saida, "bm25_dispositivo")) == com_candidato
    assert set(ranking_gravado(saida, "fusao_dispositivo")) == com_candidato


def test_ranking_de_uma_execucao_anterior_que_nao_se_refaz_sai_da_pasta(tmp_path):
    velho = tmp_path / "saida" / "rankings" / "rrf_dispositivo.csv.gz"
    alheio = velho.with_name("anotacao.txt")
    velho.parent.mkdir(parents=True)
    velho.write_bytes(b"velho")
    alheio.write_text("fica", encoding="utf-8")
    analisar(MINIMO, tmp_path / "saida")
    assert not velho.exists() and alheio.exists()


# -- H1 ------------------------------------------------------------------------------------------------------------
def test_h1_sem_diferenca_nao_e_comprovada(sem_cache):
    _, _, resultados = sem_cache
    assert comparacao(resultados, "H1") == {
        "hipotese": "H1", "a": "bm25", "b": "tfidf", "condicao": "dispositivo", "n": 20, "diferenca": 0.0,
        "intervalo": [0.0, 0.0], "comprovado": False}


def test_h1_e_comprovada_quando_o_tfidf_se_perde_no_ato_longo(tmp_path):
    # O ato certo é longo e fala do assunto numa frase só. Um ato curto do desenvolvimento repete uma das duas palavras
    # do assunto: pelo ato inteiro ele fica mais perto da consulta, e pelo melhor trecho não.
    faceis = [id_ for id_ in TESTE if TIPO[id_] == "facil"]
    longos = {id_: dispositivo("facil", EMENTAS[id_]) + "\n" + " ".join(
        f"termo{n}x{posicao}" for posicao in range(150)) for n, id_ in enumerate(faceis)}
    curtos = {curto: dispositivo("facil", EMENTAS[curto]) + " Cita " + " e ".join(
        assunto(EMENTAS[id_]).split()[0] for id_ in faceis[n::8]) + "."
        for n, curto in enumerate(c for c in DEV if TIPO[c] == "facil")}
    resultados = analisar(gravar_retrato(tmp_path / "dados", dispositivos=longos | curtos), tmp_path / "saida")
    achada = comparacao(resultados, "H1")
    assert medida(resultados, "bm25") == pytest.approx(16 / 20)
    # Nas 14 fáceis o TF-IDF põe o ato certo em segundo: a diferença é de meio ponto em 14 das 20.
    assert achada["diferenca"] == pytest.approx(0.5 * 14 / 20)
    assert achada["intervalo"][0] > 0 and achada["comprovado"] is True


# -- as escolhas e a fusão -----------------------------------------------------------------------------------------
def test_no_empate_a_entrada_do_llm_e_o_bm25(sem_cache):
    _, _, resultados = sem_cache
    # Oito das dez consultas de desenvolvimento têm candidato, e os dois métodos as acertam.
    assert resultados["escolhas"]["mrr_10_dev"] == pytest.approx({"bm25": 8 / 10, "fusao": 8 / 10})
    assert resultados["escolhas"]["entrada_do_llm"] == "bm25"
    assert "comparacao_da_h3" not in resultados["escolhas"]


def test_a_grade_da_fusao_tem_a_nota_dos_sete_candidatos_e_o_escolhido(sem_cache):
    _, _, resultados = sem_cache
    escolha = resultados["escolhas"]["fusao"]
    assert [(g["modelo"], g["parametros"]) for g in escolha["grade"]] == [
        ("regressao_logistica", {"C": 0.1}), ("regressao_logistica", {"C": 1}), ("regressao_logistica", {"C": 10}),
        ("arvores", {"learning_rate": 0.05, "max_leaf_nodes": 7}),
        ("arvores", {"learning_rate": 0.05, "max_leaf_nodes": 15}),
        ("arvores", {"learning_rate": 0.1, "max_leaf_nodes": 7}),
        ("arvores", {"learning_rate": 0.1, "max_leaf_nodes": 15})]
    # A nota conta as dez consultas de desenvolvimento, e não só as oito que têm candidato.
    assert escolha["grade"][0]["mrr_10"] == pytest.approx(8 / 10)
    assert (escolha["modelo"], escolha["parametros"]) == ("regressao_logistica", {"C": 0.1})
    assert resultados["fusao"]["modelo"] == "regressao_logistica"
    entradas = {"tfidf", "bm25"}
    for chave in ("coeficientes", "importancia"):
        colunas = set(resultados["fusao"][chave])
        assert {c.removeprefix("rpos_") for c in colunas if c.startswith("rpos_")} == entradas
        assert "conselho_bate" in colunas


def test_com_menos_de_cinco_grupos_a_fusao_nao_e_medida(tmp_path):
    # O retrato mínimo tem três consultas de desenvolvimento e três de teste.
    resultados = analisar(MINIMO, tmp_path)
    assert resultados["populacao"] == {
        "atos": 6, "dev": 3, "teste": 3, "anotadas": 0,
        "fora": {"individual": 1, "sem_ementa": 0, "ementa_curta": 0, "sem_pdf": 0, "ilegivel": 0, "sem_texto": 1}}
    assert "cinco grupos" in fora(resultados)["fusao"] and "H4" in fora(resultados)
    assert "fusao" not in resultados["escolhas"] and set(resultados["escolhas"]["mrr_10_dev"]) == {"bm25"}
    assert resultados["fusao"] == {} and "fusao" not in resultados["custos"]["segundos_por_consulta"]


# -- o que se descreve ---------------------------------------------------------------------------------------------
def test_o_vazamento_e_a_diferenca_pareada_entre_cada_par_de_condicoes(sem_cache):
    _, _, resultados = sem_cache
    for metodo in ("tfidf", "bm25"):
        achados = {(v["de"], v["para"]): v for v in resultados["vazamento"] if v["metodo"] == metodo}
        assert {par: v["diferenca"] for par, v in achados.items()} == pytest.approx({
            ("dispositivo_sem_ementa", "dispositivo"): 2 / 20, ("dispositivo_sem_ementa", "inteiro"): 6 / 20,
            ("dispositivo", "inteiro"): 4 / 20})
        assert all(v["n"] == 20 and v["intervalo"][0] <= v["diferenca"] <= v["intervalo"][1] for v in achados.values())
    assert {v["metodo"] for v in resultados["vazamento"]} == {"tfidf", "bm25"}


def test_os_cortes_tem_o_n_e_a_mrr_de_cada_metodo(sem_cache):
    _, _, resultados = sem_cache
    cortes = {grupo: {nome: (corte["n"], corte["bm25"]) for nome, corte in valores.items()}
              for grupo, valores in resultados["cortes"].items()}
    # Em cada corte, a MRR@10 é a parcela das consultas que não são mudas.
    certos = {
        "conselho": {"CEPE": (7, 6 / 7), "COPLAD": (5, 4 / 5), "COUN": (5, 4 / 5), "CONCUR": (2, 1 / 2), "sem conselho": (1, 1.0)},
        # O ato sem ano no título entra pelo ano da publicação, 2019.
        "decada": {"1990": (5, 4 / 5), "2000": (6, 5 / 6), "2010": (7, 6 / 7), "2020": (2, 1 / 2)},
        # O sexto verbo é o primeiro, em ordem alfabética, dos seis que aparecem uma vez.
        "verbo": {"dispõe": (4, 0.0), "aprova": (3, 1.0), "fixa": (3, 1.0), "altera": (2, 1.0), "cria": (2, 1.0),
                  "autoriza": (1, 1.0), "outros": (5, 1.0)},
        "ocr": {"com": (4, 3 / 4), "sem": (16, 13 / 16)},
        # Todos os atos deste retrato têm corte: o grupo sem ele não tem consulta.
        "cabecalho": {"retirado": (20, 16 / 20)}}
    assert {grupo: set(valores) for grupo, valores in cortes.items()} == {g: set(v) for g, v in certos.items()}
    for grupo, valores in certos.items():
        for nome, certo in valores.items():
            assert cortes[grupo][nome] == pytest.approx(certo), (grupo, nome)
    assert set(resultados["cortes"]["ocr"]["com"]) == {"n", "bm25", "fusao"}


def pelo_cabecalho(resultados):
    """O `n` e a MRR@10 do `bm25` de cada grupo do corte pelo cabeçalho, dos resultados que o trazem."""
    return {grupo: (corte["n"], corte["bm25"]) for grupo, corte in resultados["cortes"].get("cabecalho", {}).items()}


def test_o_corte_pelo_cabecalho_separa_os_atos_sem_corte_dos_outros(tmp_path):
    # Um ato fácil e um mudo sem corte. No documento deles vai a ementa, e o mudo passa a ser achado.
    sem_corte = {"cepe-resolucao-2-1995": "nenhum", "cepe-resolucao-7-1999": "nenhum"}
    achados = pelo_cabecalho(analisar(gravar_retrato(tmp_path / "dados", cortes=sem_corte), tmp_path / "saida"))
    # Das 18 consultas dos outros atos, 3 são mudas.
    assert set(achados) == {"mantido", "retirado"}
    assert achados["mantido"] == pytest.approx((2, 1.0))
    assert achados["retirado"] == pytest.approx((18, 15 / 18))


def test_os_cortes_por_resolve_e_por_artigo_caem_no_mesmo_grupo_do_cabecalho(tmp_path):
    cortes = {"cepe-resolucao-1-1994": "artigo", "cepe-resolucao-4-2001": "artigo", "cepe-resolucao-7-1999": "nenhum"}
    achados = pelo_cabecalho(analisar(gravar_retrato(tmp_path / "dados", cortes=cortes), tmp_path / "saida"))
    assert set(achados) == {"mantido", "retirado"}
    assert achados["mantido"] == pytest.approx((1, 1.0))
    assert achados["retirado"] == pytest.approx((19, 16 / 19))


def test_os_dados_e_a_populacao_sao_contados(sem_cache):
    pasta, _, resultados = sem_cache
    contados = resultados["dados"]
    assert (contados["atos"], contados["situacao"], contados["efeito"]) == (
        33, {"ok": 31, "sem_pdf": 1, "sem_texto": 1, "ilegivel": 0}, {"geral": 32, "individual": 1})
    # O corte só se conta nos atos com texto: os outros têm «nenhum» na tabela.
    assert contados["corte"] == {"resolve": 31, "artigo": 0, "nenhum": 0}
    nenhum = {"sem_pdf": 0, "sem_texto": 0, "ilegivel": 0}
    assert contados["decada"] == {
        "1990": nenhum | {"ok": 6, "sem_pdf": 1}, "2000": nenhum | {"ok": 12, "sem_texto": 1}, "2010": nenhum | {"ok": 11},
        "2020": nenhum | {"ok": 2}}
    assert resultados["populacao"] == {
        "atos": 30, "dev": 10, "teste": 20, "anotadas": 0,
        "fora": {"individual": 1, "sem_ementa": 0, "ementa_curta": 0, "sem_pdf": 1, "ilegivel": 0, "sem_texto": 1}}
    assert resultados["proveniencia"]["insumos"] == dados.insumos(pasta)
    assert {"commit", "data"} <= set(resultados["proveniencia"])


def test_a_populacao_diz_quantas_consultas_perderam_a_anotacao(tmp_path):
    anotada = {TESTE[0]: EMENTAS[TESTE[0]] + " (Alterada pela Resolução nº 99/99-CEPE)"}
    assert analisar(gravar_retrato(tmp_path / "dados", anotada), tmp_path)["populacao"]["anotadas"] == 1


def test_a_divisao_diz_o_que_fica_de_fora_e_o_que_o_descarte_deixaria(tmp_path):
    # No dispositivo deste ato, a primeira linha tem 295 letras e fecha um trecho; a segunda, de 40, é o pedaço curto.
    alvo = "cepe-resolucao-1-1994"
    dispositivos = {id_: "x" * 20 for id_ in EMENTAS} | {alvo: "a" * 295 + "\n" + "b" * 40}
    resultados = analisar(gravar_retrato(tmp_path / "dados", dispositivos=dispositivos), tmp_path / "saida")
    achada = {(d["tamanho"], d["sobreposicao"], d["condicao"]): d for d in resultados["dados"]["divisao"]}
    assert set(achada) == {(300, 0, c) for c in ("inteiro", "dispositivo", "dispositivo_sem_ementa")}
    no_dispositivo = achada[300, 0, "dispositivo"]
    assert no_dispositivo["trechos"] == 30 and no_dispositivo["fora_dos_trechos"] == 0
    assert no_dispositivo["fora_com_descarte"] == pytest.approx(40 / (335 + 29 * 20))
    assert len(no_dispositivo["sha256_trechos"]) == 64


def test_texto_fora_dos_trechos_para_a_analise_e_diz_em_quantos_atos(tmp_path, monkeypatch):
    # A divisão de verdade não perde nada: só um defeito posto nela mostra que a conferência existe.
    de_verdade = lexical.dividir
    monkeypatch.setattr(lexical, "dividir", lambda paginas, **opcoes: [
        trecho | {"texto": trecho["texto"].replace("anexos", "")} for trecho in de_verdade(paginas, **opcoes)])
    with pytest.raises(ValueError, match="fora dos trechos em 6 atos"):
        analisar(gravar_retrato(tmp_path / "dados"), tmp_path / "saida")
    assert not (tmp_path / "saida").exists()


def test_os_custos_trazem_o_tempo_de_cada_etapa_e_por_consulta(sem_cache):
    _, _, resultados = sem_cache
    custos = resultados["custos"]
    etapas, por_consulta = custos["etapas_segundos"], custos["segundos_por_consulta"]
    assert set(etapas) == set(por_consulta) == {"tfidf", "bm25", "fusao"}
    # As 30 consultas das duas metades, em três condições; a fusão, numa, e ela soma o das entradas, que são as duas.
    assert por_consulta == pytest.approx({
        "tfidf": etapas["tfidf"] / 90, "bm25": etapas["bm25"] / 90,
        "fusao": etapas["fusao"] / 30 + etapas["tfidf"] / 90 + etapas["bm25"] / 90})
    assert all(segundos > 0 for segundos in por_consulta.values())
    assert custos["total_segundos"] >= sum(etapas.values())
    assert custos["llm"] == {} and custos["placa"]["segundos"] == {}


# -- com os vetores ------------------------------------------------------------------------------------------------
@pytest.fixture(scope="module")
def com_vetores(tmp_path_factory):
    pasta, saida = tmp_path_factory.mktemp("dados"), tmp_path_factory.mktemp("saida")
    gravar_vetores(gravar_retrato(pasta, cortes=UM_SEM_CORTE))
    analisar(pasta, saida)
    return pasta, saida, gravados(saida)


def com_gemma(tmp_path, posicao):
    """A análise só com o cache do `gemma300` no dispositivo."""
    pasta = gravar_retrato(tmp_path / "dados")
    gravar_denso(pasta, "gemma300", "dispositivo", posicao)
    return analisar(pasta, tmp_path / "saida")


def test_os_vetores_sao_medidos_nas_condicoes_que_tem_cache(com_vetores):
    _, saida, resultados = com_vetores
    for metodo, condicao, certa in (("vetor_gemma300", "dispositivo", 1.0), ("vetor_gemma300", "inteiro", 0.5),
                                    ("vetor_e5_800", "dispositivo", 0.5), ("vetor_e5_800", "inteiro", 0.5)):
        assert resultados["metodos"][metodo][condicao]["n"] == 20
        assert medida(resultados, metodo, condicao) == pytest.approx(certa)
        assert set(ranking_gravado(saida, f"{metodo}_{condicao}")) == set(EMENTAS)
    assert set(fora(resultados)) == {
        "vetor_gemma300 na condição dispositivo_sem_ementa", "vetor_e5_800 na condição dispositivo_sem_ementa",
        "llm_sonnet", "llm_local", "H5", "H6", "H7"}
    assert [(v["de"], v["para"], v["diferenca"]) for v in resultados["vazamento"] if v["metodo"] == "vetor_gemma300"] == [
        ("dispositivo", "inteiro", pytest.approx(-0.5))]


def test_o_ato_certo_em_segundo_nao_conta_no_primeiro_lugar_e_conta_entre_os_dez(com_vetores):
    _, _, resultados = com_vetores
    achadas = {metrica: medida(resultados, "vetor_e5_800", metrica=metrica)
               for metrica in ("recall_1", "recall_10", "mrr_10")}
    assert achadas == pytest.approx({"recall_1": 0.0, "recall_10": 1.0, "mrr_10": 0.5})


def test_o_rrf_funde_o_bm25_com_o_vetor_do_ar(com_vetores):
    _, saida, resultados = com_vetores
    # No teste, o vetor põe o ato certo em primeiro em todas, e o `bm25` também nas que não são mudas.
    assert medida(resultados, "rrf") == pytest.approx(1.0)
    assert set(resultados["metodos"]["rrf"]) == {"dispositivo"}
    # Com o vetor do outro modelo na conta, o primeiro da consulta muda não seria o do vetor do ar.
    muda = "cepe-resolucao-7-1999"
    assert ranking_gravado(saida, "rrf_dispositivo")[muda] == ranking_gravado(saida, "vetor_gemma300_dispositivo")[muda]
    assert set(resultados["cortes"]["ocr"]["com"]) == {"n", "bm25", "rrf", "fusao"}
    pelo = resultados["cortes"].get("cabecalho", {})
    assert {grupo: set(corte) for grupo, corte in pelo.items()} == dict.fromkeys(
        ("mantido", "retirado"), {"n", "bm25", "rrf", "fusao"})


# Os rankings de que a fusão aprendida parte com os dois vetores no cache. O arquivo de resultados é gravado com as
# chaves em ordem alfabética, e dele não se sabe a ordem das entradas: o que se confere é quais entram.
ENTRADAS_DA_FUSAO = {"tfidf", "bm25", "vetor_gemma300", "vetor_e5_800", "rrf"}


def rankings_da_fusao(resultados):
    """De que rankings a fusão aprendida partiu: o nome depois de `pont_` em cada coluna de ranking dela."""
    return {coluna[len("pont_"):] for coluna in resultados["fusao"]["importancia"] if coluna.startswith("pont_")}


def test_com_os_dois_vetores_no_cache_a_fusao_aprendida_parte_deles_e_do_tfidf_do_bm25_e_do_rrf(com_vetores):
    assert rankings_da_fusao(com_vetores[2]) == ENTRADAS_DA_FUSAO


def test_a_h2_e_julgada_nas_duas_condicoes(com_vetores):
    _, _, resultados = com_vetores
    no_dispositivo = {"hipotese": "H2", "a": "vetor_gemma300", "b": "vetor_e5_800", "n": 20}
    assert comparacao(resultados, "H2") == no_dispositivo | {
        "condicao": "dispositivo", "diferenca": 0.5, "intervalo": [0.5, 0.5], "comprovado": True}
    assert comparacao(resultados, "H2", "inteiro") == no_dispositivo | {
        "condicao": "inteiro", "diferenca": 0.0, "intervalo": [0.0, 0.0], "comprovado": False}


def test_o_intervalo_da_diferenca_tambem_sorteia_o_grupo_de_ementa_igual(tmp_path):
    # As quatro mudas do teste com a mesma ementa são um grupo só, e só nelas os dois lados diferem. No sorteio de 17
    # grupos, esse fica de fora em 36% das vezes (16/17 elevado a 17), e o intervalo de 95% começa em zero. Consulta a
    # consulta, as quatro ficariam de fora em 1% (16/20 elevado a 20), e a hipótese sairia comprovada.
    mudas = [id_ for id_ in TESTE if TIPO[id_] == "mudo"]
    pasta = gravar_retrato(tmp_path / "dados", dict.fromkeys(mudas, EMENTAS[mudas[0]]))
    gravar_denso(pasta, "gemma300", "dispositivo", lambda id_: 1)
    gravar_denso(pasta, "e5_800", "dispositivo", lambda id_: 2 if id_ in mudas else 1)
    resultados = analisar(pasta, tmp_path / "saida")
    [vazamento] = [v for v in resultados["vazamento"]
                   if (v["metodo"], v["de"], v["para"]) == ("bm25", "dispositivo", "inteiro")]
    grupos = ["mudas" if id_ in mudas else id_ for id_ in TESTE]
    for achada, ganho in ((comparacao(resultados, "H2"), 0.5), (vazamento, 1.0)):
        esperada = comparar([ganho if id_ in mudas else 0.0 for id_ in TESTE], [0.0] * 20, grupos)
        assert achada["diferenca"] == pytest.approx(ganho * 4 / 20)
        assert achada["intervalo"][0] == 0.0 and achada["intervalo"] == pytest.approx(list(esperada["intervalo"]))
    assert comparacao(resultados, "H2")["comprovado"] is False


def test_a_h3_compara_com_o_melhor_do_desenvolvimento_e_nao_com_o_do_teste(com_vetores):
    _, _, resultados = com_vetores
    escolhas = resultados["escolhas"]
    assert escolhas["mrr_10_dev"]["bm25"] == pytest.approx(8 / 10)
    assert escolhas["mrr_10_dev"]["vetor_gemma300"] == pytest.approx(1 / 4)
    assert medida(resultados, "vetor_gemma300") > medida(resultados, "bm25")
    assert escolhas["comparacao_da_h3"] == "bm25"
    achada = comparacao(resultados, "H3")
    assert (achada["a"], achada["b"], achada["n"], achada["comprovado"]) == ("rrf", "bm25", 20, True)
    assert achada["diferenca"] == pytest.approx(4 / 20)


def test_a_h3_compara_com_o_vetor_quando_ele_ganha_no_desenvolvimento(tmp_path):
    resultados = com_gemma(tmp_path, lambda id_: 1 if id_ in DEV else 0)
    assert resultados["escolhas"]["comparacao_da_h3"] == comparacao(resultados, "H3")["b"] == "vetor_gemma300"
    # O `rrf` e a fusão acertam todas as de desenvolvimento, e o `bm25`, oito de dez: no empate dos dois, vale o `rrf`.
    assert resultados["escolhas"]["mrr_10_dev"] == pytest.approx(
        {"bm25": 0.8, "vetor_gemma300": 1.0, "rrf": 1.0, "fusao": 1.0})
    assert resultados["escolhas"]["entrada_do_llm"] == "rrf"


def test_no_empate_o_termo_de_comparacao_da_h3_e_o_bm25(tmp_path):
    resultados = com_gemma(tmp_path, lambda id_: 0 if TIPO[id_] == "mudo" else 1)
    notas = resultados["escolhas"]["mrr_10_dev"]
    assert notas["bm25"] == notas["vetor_gemma300"] == pytest.approx(0.8)
    assert resultados["escolhas"]["comparacao_da_h3"] == "bm25"


def test_a_h4_compara_a_fusao_com_o_rrf(com_vetores):
    _, saida, resultados = com_vetores
    achada = comparacao(resultados, "H4")
    assert (achada["a"], achada["b"], achada["n"]) == ("fusao", "rrf", 20)
    do_disco = [mrr(ranking_gravado(saida, f"{metodo}_dispositivo"), TESTE) for metodo in ("fusao", "rrf")]
    assert achada["diferenca"] == pytest.approx(do_disco[0] - do_disco[1])


def test_so_com_o_texto_inteiro_a_h2_fica_sem_medir_no_dispositivo_e_nao_ha_rrf(tmp_path):
    pasta = gravar_retrato(tmp_path / "dados")
    for configuracao in ("gemma300", "e5_800"):
        gravar_denso(pasta, configuracao, "inteiro", lambda id_: 1)
    resultados = analisar(pasta, tmp_path / "saida")
    assert comparacao(resultados, "H2", "inteiro")["n"] == 20
    assert {"H2 na condição dispositivo", "rrf", "H3", "H4", "vetor_gemma300 na condição dispositivo"} <= set(
        fora(resultados))
    assert "comparacao_da_h3" not in resultados["escolhas"]


def test_consulta_que_falta_no_ranking_vale_zero_e_fica_no_n(tmp_path):
    pasta = gravar_retrato(tmp_path / "dados")
    gravar_denso(pasta, "gemma300", "dispositivo", lambda id_: 1, faltam=[TESTE[3]])
    resultados = analisar(pasta, tmp_path / "saida")
    assert resultados["metodos"]["vetor_gemma300"]["dispositivo"]["n"] == 20
    assert medida(resultados, "vetor_gemma300") == pytest.approx(19 / 20)


def test_consulta_do_desenvolvimento_que_falta_no_ranking_vale_zero_na_nota_das_escolhas(tmp_path):
    pasta = gravar_retrato(tmp_path / "dados")
    gravar_denso(pasta, "gemma300", "dispositivo", lambda id_: 1, faltam=[DEV[0]])
    resultados = analisar(pasta, tmp_path / "saida")
    assert resultados["escolhas"]["mrr_10_dev"]["vetor_gemma300"] == pytest.approx(9 / 10)


def test_o_custo_dos_vetores_sai_das_fichas(com_vetores):
    _, _, resultados = com_vetores
    custos = resultados["custos"]
    assert custos["placa"] == {
        "equipamento": "placa de teste", "segundos": {"vetor_gemma300": 80.0, "vetor_e5_800": 80.0}}
    # Seis segundos para as 30 consultas, em cada uma das duas condições.
    assert custos["segundos_por_consulta"]["vetor_gemma300"] == pytest.approx(6 / 30)
    # O `rrf` soma ao tempo dele o das duas entradas.
    etapas = custos["etapas_segundos"]
    assert custos["segundos_por_consulta"]["rrf"] == pytest.approx(etapas["rrf"] / 30 + etapas["bm25"] / 90 + 6 / 30)


def test_ficha_sem_o_tempo_das_consultas_deixa_o_vetor_sem_tempo_por_consulta(tmp_path):
    pasta = gravar_retrato(tmp_path / "dados")
    gravar_denso(pasta, "gemma300", "dispositivo", lambda id_: 1, segundos_consultas=None)
    custos = analisar(pasta, tmp_path / "saida")["custos"]
    assert "vetor_gemma300" not in custos["segundos_por_consulta"]
    assert custos["placa"]["segundos"] == {"vetor_gemma300": 40.0}


# -- o tempo por consulta de quem parte de outros métodos ------------------------------------------------------------
# As 30 consultas das duas metades: a busca por palavras as ordena em três condições, e o `rrf` e a `fusao`, numa.
CONSULTAS_ORDENADAS = {"tfidf": 90, "bm25": 90, "rrf": 30, "fusao": 30}
# Os segundos que cada vetor leva para codificar as 30 consultas, e o que isso dá por consulta. São diferentes para a
# soma de um não passar pela do outro.
SEGUNDOS_DAS_CONSULTAS = {"gemma300": 6.0, "e5_800": 9.0}
GEMMA, E5 = 0.2, 0.3


def da_etapa(custos, metodo):
    """O tempo da etapa do próprio método, por consulta."""
    return custos["etapas_segundos"][metodo] / CONSULTAS_ORDENADAS[metodo]


def soma(valor):
    """O esperado de uma soma de tempos: a folga só cobre o arredondamento, e não uma parcela que falte ou sobre."""
    return pytest.approx(valor, rel=1e-12, abs=0)


def custos_com(tmp_path, condicoes=None, sem_tempo=()):
    """Os custos da análise com os dois vetores, cada um na condição dada (padrão: o dispositivo).

    `sem_tempo` são os vetores cuja ficha não traz o tempo das consultas.
    """
    pasta = gravar_retrato(tmp_path / "dados")
    for configuracao, segundos in SEGUNDOS_DAS_CONSULTAS.items():
        gravar_denso(pasta, configuracao, (condicoes or {}).get(configuracao, "dispositivo"), lambda id_: 2,
                     segundos_consultas=None if configuracao in sem_tempo else segundos)
    return analisar(pasta, tmp_path / "saida")["custos"]


def test_o_tempo_por_consulta_do_rrf_soma_o_das_duas_entradas(tmp_path):
    custos = custos_com(tmp_path)
    por_consulta = custos["segundos_por_consulta"]
    assert por_consulta["rrf"] == soma(da_etapa(custos, "rrf") + da_etapa(custos, "bm25") + GEMMA)
    # Quem não parte de outro fica com o que é só dele, e o tempo da etapa do `rrf` continua o dela.
    assert (por_consulta["vetor_gemma300"], por_consulta["vetor_e5_800"]) == pytest.approx((GEMMA, E5))
    assert (por_consulta["tfidf"], por_consulta["bm25"]) == (da_etapa(custos, "tfidf"), da_etapa(custos, "bm25"))
    assert custos["etapas_segundos"]["rrf"] < GEMMA


def test_sem_o_tempo_do_vetor_o_rrf_fica_sem_tempo_por_consulta(tmp_path):
    custos = custos_com(tmp_path, sem_tempo=["gemma300"])
    assert "rrf" not in custos["segundos_por_consulta"]
    assert "rrf" in custos["etapas_segundos"]


def test_o_tempo_por_consulta_da_fusao_soma_o_de_cada_metodo_da_tabela_dela_uma_vez(tmp_path):
    # A tabela tem o `tfidf`, o `bm25`, os dois vetores e o `rrf`, que entra só pela etapa: as entradas dele já contaram.
    custos = custos_com(tmp_path)
    assert custos["segundos_por_consulta"]["fusao"] == soma(
        da_etapa(custos, "fusao") + da_etapa(custos, "tfidf") + da_etapa(custos, "bm25") + GEMMA + E5
        + da_etapa(custos, "rrf"))
    assert custos["etapas_segundos"]["fusao"] / 30 < custos["segundos_por_consulta"]["fusao"] - GEMMA - E5


@pytest.mark.parametrize("sem_tempo", [[], ["e5_800"]])
def test_o_vetor_que_nao_entra_na_tabela_da_fusao_nao_conta_no_tempo_dela(tmp_path, sem_tempo):
    # O `e5` só com o texto inteiro não entra na tabela, que é a do dispositivo: com tempo ou sem, não pesa.
    custos = custos_com(tmp_path, condicoes={"e5_800": "inteiro"}, sem_tempo=sem_tempo)
    assert custos["segundos_por_consulta"]["fusao"] == soma(
        da_etapa(custos, "fusao") + da_etapa(custos, "tfidf") + da_etapa(custos, "bm25") + GEMMA
        + da_etapa(custos, "rrf"))


@pytest.mark.parametrize("vetor, com_tempo", [("gemma300", set()), ("e5_800", {"rrf"})])
def test_sem_o_tempo_de_um_vetor_da_tabela_a_fusao_fica_sem_tempo_por_consulta(tmp_path, vetor, com_tempo):
    custos = custos_com(tmp_path, sem_tempo=[vetor])
    assert {"rrf", "fusao"} & set(custos["segundos_por_consulta"]) == com_tempo
    assert "fusao" in custos["etapas_segundos"]


# O vetor que leva o desenvolvimento a escolher cada entrada do reordenamento. Sem vetor não há `rrf`, e o `bm25` empata
# com a `fusao`; com um que acerta todo o desenvolvimento, ganha o `rrf` ou, sem o vetor do ar, a `fusao`.
VETOR_QUE_LEVA_A = {"bm25": None, "rrf": "gemma300", "fusao": "e5_800"}


def analisar_com_braco(tmp_path, braco, entrada, sem_tempo=False):
    """A análise com o cache de um braço, feito com a entrada que o desenvolvimento escolhe nesse cenário."""
    pasta = gravar_retrato(tmp_path / "dados")
    if vetor := VETOR_QUE_LEVA_A[entrada]:
        gravar_denso(pasta, vetor, "dispositivo", lambda id_: 1 if id_ in DEV else 2,
                     segundos_consultas=None if sem_tempo else SEGUNDOS_DAS_CONSULTAS[vetor])
    escolhida = analisar(pasta, tmp_path / "antes")["escolhas"]["entrada_do_llm"]
    gravar_llm(pasta, braco, ranking_gravado(tmp_path / "antes", f"{escolhida}_dispositivo"), certo_na(1), escolhida)
    return analisar(pasta, tmp_path / "saida")


@pytest.mark.parametrize("braco", ["sonnet", "local"])
@pytest.mark.parametrize("entrada, etapas, dos_vetores", [
    ("bm25", ["bm25"], 0.0), ("rrf", ["rrf", "bm25"], GEMMA), ("fusao", ["fusao", "tfidf", "bm25"], E5)])
def test_o_tempo_por_consulta_de_um_braco_soma_o_da_entrada_escolhida(tmp_path, braco, entrada, etapas, dos_vetores):
    resultados = analisar_com_braco(tmp_path, braco, entrada)
    assert resultados["escolhas"]["entrada_do_llm"] == entrada
    custos = resultados["custos"]
    da_entrada = math.fsum(da_etapa(custos, metodo) for metodo in etapas) + dos_vetores
    # Cada pedido do braço leva 2 segundos.
    assert custos["segundos_por_consulta"][f"llm_{braco}"] == soma(2.0 + da_entrada)


@pytest.mark.parametrize("entrada", ["rrf", "fusao"])
def test_sem_o_tempo_de_um_vetor_de_que_a_entrada_parte_o_braco_fica_sem_tempo_por_consulta(tmp_path, entrada):
    resultados = analisar_com_braco(tmp_path, "sonnet", entrada, sem_tempo=True)
    assert resultados["escolhas"]["entrada_do_llm"] == entrada
    assert "llm_sonnet" in resultados["metodos"]
    assert "llm_sonnet" not in resultados["custos"]["segundos_por_consulta"]


def test_a_divisao_traz_a_dos_trechos_de_800_sem_a_parcela_de_fora(com_vetores):
    pasta, _, resultados = com_vetores
    achada = {(d["tamanho"], d["sobreposicao"], d["condicao"]): d for d in resultados["dados"]["divisao"]}
    assert {chave for chave in achada if chave[0] == 800} == {(800, 150, "inteiro"), (800, 150, "dispositivo")}
    # Com sobreposição, o texto repetido contaria duas vezes: a parcela de fora não se mede.
    assert set(achada[800, 150, "dispositivo"]) == {"tamanho", "sobreposicao", "condicao", "trechos", "sha256_trechos"}
    ficha = json.loads((pasta / "cache" / "denso_e5_800_dispositivo.json").read_text(encoding="utf-8"))
    assert achada[800, 150, "dispositivo"]["sha256_trechos"] == ficha["sha256_trechos"]


@pytest.mark.parametrize("configuracao", ["gemma300", "e5_800"])
def test_cache_de_outra_divisao_em_trechos_e_erro(tmp_path, configuracao):
    pasta = gravar_retrato(tmp_path / "dados")
    gravar_denso(pasta, configuracao, "inteiro", lambda id_: 1)
    gravar_denso(pasta, configuracao, "dispositivo", lambda id_: 1, sha256_trechos="0" * 64)
    with pytest.raises(ValueError, match="a divisão em trechos mudou depois da rodada dos vetores.*"
                                         f"denso_{configuracao}_dispositivo"):
        analisar(pasta, tmp_path / "saida")
    assert not (tmp_path / "saida").exists()


def test_cache_velho_e_erro(tmp_path):
    pasta = gravar_retrato(tmp_path / "dados")
    gravar_denso(pasta, "gemma300", "dispositivo", lambda id_: 1, insumos={"atos.csv": "0", "textos.jsonl.gz": "0"})
    with pytest.raises(ValueError, match="denso_gemma300_dispositivo.json: cache velho"):
        analisar(pasta, tmp_path / "saida")


# -- as escolhas só leem o desenvolvimento -------------------------------------------------------------------------
def test_trocar_o_gabarito_do_teste_nao_muda_nenhuma_escolha(com_vetores, tmp_path):
    _, saida, resultados = com_vetores
    # Cada ato do teste fica com a ementa do seguinte: a resposta certa de toda consulta do teste passa a ser outra.
    trocadas = {id_: EMENTAS[TESTE[n - 1]] for n, id_ in enumerate(TESTE)}
    pasta = gravar_retrato(tmp_path / "dados", trocadas, cortes=UM_SEM_CORTE)
    gravar_vetores(pasta)
    analisar(pasta, tmp_path / "saida")
    com_a_troca = gravados(tmp_path / "saida")
    assert medida(com_a_troca, "bm25") < medida(resultados, "bm25")  # a troca vale mesmo
    assert {"entrada_do_llm", "comparacao_da_h3", "fusao", "mrr_10_dev"} == set(resultados["escolhas"])
    assert json.dumps(com_a_troca["escolhas"]) == json.dumps(resultados["escolhas"])
    assert json.dumps(com_a_troca["fusao"]) == json.dumps(resultados["fusao"])
    do_dev = [{c: atos for c, atos in ranking_gravado(pasta_, "fusao_dispositivo").items() if c in DEV}
              for pasta_ in (saida, tmp_path / "saida")]
    assert do_dev[0] == do_dev[1]


def test_a_nota_e_o_ranking_da_fusao_no_desenvolvimento_sao_os_de_fora_da_parte(tmp_path):
    # As posições do vetor não seguem regra nenhuma: o modelo erra mais no que não viu do que no que viu.
    posicoes = dict(zip(DEV, (3, 1, 6, 2, 1, 9, 1, 4, 2, 7))) | dict.fromkeys(TESTE, 2)
    dispositivos = {id_: "Art. 1º Trata do assunto na universidade." + FIM for id_ in DEV}
    pasta = gravar_retrato(tmp_path / "dados", dispositivos=dispositivos)
    gravar_denso(pasta, "gemma300", "dispositivo", posicoes.__getitem__)
    resultados = analisar(pasta, tmp_path / "saida")

    atos = dados.ler_atos(pasta)
    entradas = {metodo: dados.ler_ranking(tmp_path / "saida" / "rankings" / f"{metodo}_dispositivo.csv.gz")
                for metodo in ("tfidf", "bm25", "vetor_gemma300", "rrf")}
    documentos = tarefa.documentos(atos, dados.ler_textos(pasta), "dispositivo")
    de_dev, de_teste = (fusao.tabela_de_pares(tarefa.consultas(atos, parte), entradas, atos, documentos)
                        for parte in ("dev", "teste"))
    with threadpool_limits(1):  # com a máquina ocupada, o modelo de árvores demora cem vezes mais em várias linhas
        escolha = fusao.escolher_modelo(de_dev, fusao.rotulos(de_dev, tarefa.relevantes(atos)))

    def so_atos(ranking):
        return {consulta: [ato for ato, _ in lista] for consulta, lista in ranking.items()}

    treinado_e_medido_no_mesmo = so_atos(fusao.rank_fusao(escolha, de_dev))
    assert mrr(treinado_e_medido_no_mesmo, DEV) != pytest.approx(escolha.nota)  # as duas notas são mesmo outras
    assert resultados["escolhas"]["mrr_10_dev"]["fusao"] == pytest.approx(escolha.nota)
    gravado = ranking_gravado(tmp_path / "saida", "fusao_dispositivo")
    assert gravado == so_atos(escolha.rankings_de_fora) | so_atos(fusao.rank_fusao(escolha, de_teste))


# -- o reordenamento -----------------------------------------------------------------------------------------------
FALHOU = "coun-resolucao-1-2011"


@pytest.fixture(scope="module")
def entrada_do_bm25(sem_cache):
    """O ranking de entrada que a análise sem cache grava e escolhe, o do `bm25`."""
    return ranking_gravado(sem_cache[1], "bm25_dispositivo")


@pytest.fixture(scope="module")
def com_o_sonnet(tmp_path_factory, entrada_do_bm25):
    """Só o braço `sonnet`, que põe o ato certo em segundo e falha numa consulta."""
    pasta, saida = tmp_path_factory.mktemp("dados"), tmp_path_factory.mktemp("saida")
    gravar_llm(gravar_retrato(pasta), "sonnet", entrada_do_bm25, certo_na(2), falhas=[FALHOU])
    analisar(pasta, saida)
    return gravados(saida)


@pytest.fixture(scope="module")
def com_tudo(tmp_path_factory, com_vetores):
    """Os quatro caches dos vetores e os dois braços: o `sonnet` põe o ato certo em primeiro, e o `local`, em segundo."""
    _, primeira, resultados = com_vetores
    metodo = resultados["escolhas"]["entrada_do_llm"]
    entrada = ranking_gravado(primeira, f"{metodo}_dispositivo")
    pasta, saida = tmp_path_factory.mktemp("dados"), tmp_path_factory.mktemp("saida")
    gravar_vetores(gravar_retrato(pasta, cortes=UM_SEM_CORTE))
    gravar_llm(pasta, "sonnet", entrada, certo_na(1), metodo)
    gravar_llm(pasta, "local", entrada, certo_na(2), metodo)
    analisar(pasta, saida)
    return saida, gravados(saida), entrada


def test_so_com_o_sonnet_a_h5_sai_medida_e_o_resto_vai_para_nao_medidos(com_o_sonnet):
    # O `bm25` acerta 16 das 20 em primeiro. O braço passa 15 para o segundo lugar, e na que falhou vale a entrada.
    assert com_o_sonnet["metodos"]["llm_sonnet"]["dispositivo"]["n"] == 20
    assert medida(com_o_sonnet, "llm_sonnet") == pytest.approx((15 / 2 + 1) / 20)
    achada = comparacao(com_o_sonnet, "H5")
    assert (achada["a"], achada["b"], achada["n"], achada["comprovado"]) == ("llm_sonnet", "bm25", 20, True)
    assert achada["diferenca"] == pytest.approx(-15 / 2 / 20)
    assert achada["intervalo"][1] < 0
    assert {"llm_local", "H6", "H7"} <= set(fora(com_o_sonnet)) and not {"llm_sonnet", "H5"} & set(fora(com_o_sonnet))
    assert com_o_sonnet["llm"] == {"sonnet": {
        "modelo": "modelo-sonnet", "servico": {"nome": "serviço sonnet"}, "n": 20, "falhas": 1,
        "concordancia_da_entrada": 1.0,
        # Das 16 em primeiro, 15 caem para o segundo. A que falhou e as 4 que o `bm25` não acha ficam como estavam.
        "contra_a_entrada": {"melhora": 0, "piora": 15, "igual": 5}}}


def test_o_custo_de_um_braco_soma_as_linhas_do_cache(com_o_sonnet):
    # 19 pedidos de 2 segundos e a falha, de 8, sem os tokens.
    assert com_o_sonnet["custos"]["llm"] == {"sonnet": {
        "tokens_entrada": 19000, "tokens_saida": 190, "segundos": pytest.approx(46), "falhas": 1,
        "custo_usd": pytest.approx(0.2), "tokens_de_raciocinio": 100}}
    # O tempo por consulta é a média dos pedidos sem falha, mais o da entrada, o `bm25`.
    custos = com_o_sonnet["custos"]
    assert custos["segundos_por_consulta"]["llm_sonnet"] == pytest.approx(2.0 + custos["etapas_segundos"]["bm25"] / 90)


def test_os_dois_bracos_sao_comparados_com_a_entrada_e_entre_si(com_tudo):
    _, resultados, entrada = com_tudo
    metodo, da_entrada = resultados["escolhas"]["entrada_do_llm"], mrr(entrada, TESTE)
    assert all(id_ in entrada[id_][:10] for id_ in TESTE)  # a ordem dos braços alcança todas
    assert (medida(resultados, "llm_sonnet"), medida(resultados, "llm_local")) == (1.0, 0.5)
    for hipotese, a, b, diferenca in (("H5", "llm_sonnet", metodo, 1 - da_entrada),
                                      ("H6", "llm_local", metodo, 0.5 - da_entrada), ("H7", "llm_sonnet", "llm_local", 0.5)):
        achada = comparacao(resultados, hipotese)
        assert (achada["a"], achada["b"], achada["n"]) == (a, b, 20)
        assert achada["diferenca"] == pytest.approx(diferenca)
    assert comparacao(resultados, "H7")["comprovado"] is True
    assert set(resultados["custos"]["llm"]["local"]) == {"tokens_entrada", "tokens_saida", "segundos", "falhas"}
    assert set(fora(resultados)) == {
        "vetor_gemma300 na condição dispositivo_sem_ementa", "vetor_e5_800 na condição dispositivo_sem_ementa"}


def test_com_o_cache_do_reordenamento_na_pasta_os_bracos_ficam_fora_da_fusao_aprendida(com_tudo):
    assert rankings_da_fusao(com_tudo[1]) == ENTRADAS_DA_FUSAO


def test_o_reordenamento_so_usa_as_consultas_da_amostra(tmp_path):
    # São 304 consultas de teste, e a amostra tem 300. As de desenvolvimento são cinco, o mínimo que a fusão pede.
    numeros = {"teste": [], "dev": []}
    for n in range(700):
        numeros[tarefa.particao(f"Fixa normas para assunto{n} tema{n} na universidade.")].append(n)
    atos = [(f"cepe-resolucao-{n}-2001", metade, "facil", 0, f"Fixa normas para assunto{n} tema{n} na universidade.")
            for metade, quantos in (("teste", 304), ("dev", 5)) for n in numeros[metade][:quantos]]
    pasta = gravar_retrato(tmp_path / "dados", atos=atos)
    do_teste = [id_ for id_, metade, *_ in atos if metade == "teste"]
    amostra = [id_ for id_, _, _ in tarefa.amostra_do_llm(tarefa.consultas(dados.ler_atos(pasta), "teste"))]
    alheia = next(id_ for id_ in do_teste if id_ not in amostra)
    # Uma das quatro que não foram sorteadas está no cache, com o ato certo em último, e não pode contar.
    outros = [id_ for id_, *_ in sorted(atos)][:10]
    entrada = {id_: [id_] + [outro for outro in outros if outro != id_][:9] for id_ in do_teste}
    gravar_llm(pasta, "sonnet", entrada, lambda consulta, candidatos: certo_na(10 if consulta == alheia else 2)(
        consulta, candidatos), consultas=[*amostra, alheia])
    resultados = analisar(pasta, tmp_path / "saida")
    assert resultados["metodos"]["bm25"]["dispositivo"]["n"] == resultados["metodos"]["fusao"]["dispositivo"]["n"] == 304
    assert resultados["metodos"]["llm_sonnet"]["dispositivo"]["n"] == resultados["llm"]["sonnet"]["n"] == 300
    achada = comparacao(resultados, "H5")
    assert (achada["n"], achada["diferenca"]) == (300, pytest.approx(-0.5))


def _com_candidatos_trocados(entrada, quantas):
    """A entrada com o ato certo em último em `quantas` consultas do teste que o tinham em primeiro."""
    trocadas = [id_ for id_ in TESTE if TIPO[id_] == "facil"][:quantas]
    return entrada | {id_: certo_na(10)(id_, entrada[id_][:10]) for id_ in trocadas}


@pytest.mark.parametrize("trocadas, concordancia", [(1, 0.95), (2, 0.90)])
def test_a_entrada_e_a_do_cache_e_a_concordancia_com_a_de_agora_e_gravada(
        tmp_path, entrada_do_bm25, trocadas, concordancia):
    pasta = gravar_retrato(tmp_path / "dados")
    gravar_llm(pasta, "sonnet", _com_candidatos_trocados(entrada_do_bm25, trocadas), certo_na(1))
    resultados = analisar(pasta, tmp_path / "saida")
    assert resultados["llm"]["sonnet"]["concordancia_da_entrada"] == concordancia
    # A diferença sai do cache: nele, a entrada tinha o ato certo em décimo nas trocadas, e o braço o põe em primeiro.
    assert comparacao(resultados, "H5")["diferenca"] == pytest.approx(trocadas * (1 - 1 / 10) / 20)


def contagem(resultados, braco):
    return resultados["llm"][braco].get("contra_a_entrada")


def test_a_contagem_contra_a_entrada_e_por_consulta_e_contra_a_entrada_guardada_no_cache(tmp_path, entrada_do_bm25):
    faceis = [id_ for id_ in TESTE if TIPO[id_] == "facil"]
    # No cache, duas entradas têm o ato certo em décimo, e não em primeiro, como a de agora.
    entrada = _com_candidatos_trocados(entrada_do_bm25, 2)
    em_decimo, caem, falhou = faceis[:2], faceis[2:5], faceis[5]
    assert all(entrada[id_][:10].index(id_) == 9 for id_ in em_decimo)
    assert all(entrada[id_][0] == id_ for id_ in [*caem, falhou])
    destino = {em_decimo[0]: 1, em_decimo[1]: 5} | dict.fromkeys(caem, 2)

    def reordenar(consulta, candidatos):
        return certo_na(destino[consulta])(consulta, candidatos) if consulta in destino else candidatos

    pasta = gravar_retrato(tmp_path / "dados")
    gravar_llm(pasta, "sonnet", entrada, reordenar, falhas=[falhou])
    gravar_llm(pasta, "local", entrada, lambda consulta, candidatos: candidatos)
    resultados = analisar(pasta, tmp_path / "saida")
    # Sobem as duas do décimo, descem três, e as outras 15 ficam iguais, com a que falhou.
    assert contagem(resultados, "sonnet") == {"melhora": 2, "piora": 3, "igual": 15}
    # O braço que devolve o que recebeu não melhora nem piora, também onde a entrada de agora é outra.
    assert contagem(resultados, "local") == {"melhora": 0, "piora": 0, "igual": 20}


def test_trocar_os_outros_de_lugar_sem_mudar_a_mrr_conta_como_igual(tmp_path, entrada_do_bm25):
    def trocar_os_outros(consulta, candidatos):
        outros = iter([ato for ato in candidatos if ato != consulta][::-1])
        return [ato if ato == consulta else next(outros) for ato in candidatos]

    assert any(trocar_os_outros(id_, entrada_do_bm25[id_][:10]) != entrada_do_bm25[id_][:10] for id_ in TESTE)
    pasta = gravar_retrato(tmp_path / "dados")
    gravar_llm(pasta, "sonnet", entrada_do_bm25, trocar_os_outros)
    assert contagem(analisar(pasta, tmp_path / "saida"), "sonnet") == {"melhora": 0, "piora": 0, "igual": 20}


def test_concordancia_da_entrada_abaixo_de_90_por_cento_e_erro(tmp_path, entrada_do_bm25):
    pasta = gravar_retrato(tmp_path / "dados")
    gravar_llm(pasta, "sonnet", _com_candidatos_trocados(entrada_do_bm25, 3), certo_na(1))
    with pytest.raises(ValueError, match="sonnet.*0,850"):
        analisar(pasta, tmp_path / "saida")
    assert not (tmp_path / "saida").exists()


def test_cache_do_llm_feito_com_outro_metodo_de_entrada_e_erro(tmp_path, entrada_do_bm25):
    pasta = gravar_retrato(tmp_path / "dados")
    gravar_llm(pasta, "local", entrada_do_bm25, certo_na(1), metodo="fusao")
    with pytest.raises(ValueError, match="local.*fusao.*bm25"):
        analisar(pasta, tmp_path / "saida")


def test_braco_sem_uma_consulta_da_amostra_e_erro_e_diz_quantas_faltam(tmp_path, entrada_do_bm25):
    pasta = gravar_retrato(tmp_path / "dados")
    gravar_llm(pasta, "sonnet", entrada_do_bm25, certo_na(1))
    gravar_llm(pasta, "local", entrada_do_bm25, certo_na(1), consultas=TESTE[2:])
    with pytest.raises(ValueError, match="local.*faltam 2 "):
        analisar(pasta, tmp_path / "saida")


def test_bracos_com_candidatos_diferentes_numa_consulta_sao_erro(tmp_path, entrada_do_bm25):
    pasta = gravar_retrato(tmp_path / "dados")
    gravar_llm(pasta, "sonnet", entrada_do_bm25, certo_na(1))
    gravar_llm(pasta, "local", _com_candidatos_trocados(entrada_do_bm25, 1), certo_na(1))
    with pytest.raises(ValueError, match="candidatos.*em 1 consulta"):
        analisar(pasta, tmp_path / "saida")


def test_bracos_com_consultas_diferentes_sao_erro(tmp_path, entrada_do_bm25):
    pasta = gravar_retrato(tmp_path / "dados")
    gravar_llm(pasta, "sonnet", entrada_do_bm25, certo_na(1))
    gravar_llm(pasta, "local", entrada_do_bm25, certo_na(1), consultas=[*TESTE, DEV[0]])
    with pytest.raises(ValueError, match="em 1 consulta"):
        analisar(pasta, tmp_path / "saida")


# -- a forma da saída, e quem a lê ---------------------------------------------------------------------------------
# Os objetos cujas chaves são nomes: de método, de condição, de braço, de década, de corte, de coluna ou de parâmetro.
DE_NOMES = {
    "dados.decada", "metodos", "metodos.*", "escolhas.mrr_10_dev", "escolhas.fusao.parametros",
    "escolhas.fusao.grade.parametros", "cortes.conselho", "cortes.decada", "cortes.verbo", "fusao.coeficientes",
    "fusao.importancia", "llm", "llm.*.servico", "custos.etapas_segundos", "custos.segundos_por_consulta",
    "custos.placa.segundos", "custos.llm"}


def forma(valor, caminho=""):
    """Os caminhos de chaves de um objeto, com `*` no lugar de cada nome. Os itens de uma lista contam juntos."""
    if isinstance(valor, list):
        return set().union(*(forma(item, caminho) for item in valor))
    if not isinstance(valor, dict):
        return {caminho}
    return set().union(*(forma(item, f"{caminho}.{'*' if caminho in DE_NOMES else chave}".lstrip("."))
                         for chave, item in valor.items()))


def test_a_saida_tem_a_forma_do_exemplo(com_tudo):
    _, resultados, _ = com_tudo
    do_exemplo = forma(json.loads(EXEMPLO.read_text(encoding="utf-8"))) - {"proveniencia.observacao"}
    # Os dois campos a mais: as consultas que perderam a anotação e o que o descarte do pedaço curto deixaria de fora.
    assert forma(resultados) == do_exemplo | {"populacao.anotadas", "dados.divisao.fora_com_descarte"}
    assert dados.validar_resultados(resultados) == []


def _figuras_e_site(saida, tmp_path, monkeypatch, numeros_no_texto=True):
    """Roda os dois comandos sobre a saída da análise, numa cópia do site ainda sem interpretação escrita.

    Sem `numeros_no_texto`, saem das páginas os pedidos de variável, para a análise em que falta um método.
    """
    shutil.copytree(MINIMO.parents[3] / "docs", tmp_path / "docs",
                    ignore=shutil.ignore_patterns("_site", "_gerado", "_variables.yml", ".quarto"))
    (tmp_path / "docs" / "vereditos.json").write_text('{"escrito_para": null}', encoding="utf-8")
    if not numeros_no_texto:
        for pagina in (tmp_path / "docs").glob("*.qmd"):
            texto = re.sub(r"\{\{<\s*var\s+\S+\s*>\}\}", "número", pagina.read_text(encoding="utf-8"))
            pagina.write_text(texto, encoding="utf-8")
    shutil.copytree(saida, tmp_path / "reports")
    monkeypatch.chdir(tmp_path)
    assert main(["figuras"]) == 0
    assert main(["site", "--sem-render"]) == 0
    return {arquivo.stem: arquivo.read_text(encoding="utf-8") for arquivo in Path("reports/figuras").glob("*.txt")}


def test_as_figuras_e_o_site_leem_a_analise_com_tudo_medido(com_tudo, tmp_path, monkeypatch):
    descricoes = _figuras_e_site(com_tudo[0], tmp_path, monkeypatch)
    assert set(descricoes) == {"escada", "troca", "vazamento", "cortes", "custo", "populacao"}
    for nome in ("TF-IDF", "BM25", "Vetor Gemma", "Vetor E5", "Fusão RRF", "Fusão aprendida", "(Sonnet)", "(LLM local)"):
        assert nome in descricoes["custo"].split("; sem ")[0], nome  # depois vem quem ficou fora da figura
    assert "1990: 7 atos (6 com texto e 1 sem PDF)" in descricoes["populacao"]
    assert "H7" in Path("docs/_gerado/hipotese_h7.md").read_text(encoding="utf-8")


def test_as_figuras_e_o_site_leem_a_analise_sem_cache_nenhum(sem_cache, tmp_path, monkeypatch):
    descricoes = _figuras_e_site(sem_cache[1], tmp_path, monkeypatch, numeros_no_texto=False)
    assert {"escada", "vazamento", "cortes", "custo", "populacao"} == set(descricoes)
    assert "não medido. Motivo: " in Path("docs/_gerado/hipotese_h5.md").read_text(encoding="utf-8")


def test_o_site_mostra_o_ato_sem_conselho_com_nome(sem_cache, tmp_path, monkeypatch):
    _figuras_e_site(sem_cache[1], tmp_path, monkeypatch, numeros_no_texto=False)
    assert "| sem conselho | 1 |" in Path("docs/_gerado/cortes.md").read_text(encoding="utf-8")


def test_o_tempo_total_conta_a_gravacao_dos_rankings(tmp_path, monkeypatch):
    gravar = dados.gravar_ranking
    monkeypatch.setattr(dados, "gravar_ranking", lambda *args: (time.sleep(0.5), gravar(*args)))  # um disco lento
    # O retrato mínimo grava seis rankings: o TF-IDF e o BM25, nas três condições.
    assert analisar(MINIMO, tmp_path)["custos"]["total_segundos"] >= 6 * 0.5


# -- o comando -----------------------------------------------------------------------------------------------------
def sem_data_e_tempos(saida):
    resultados = gravados(saida)
    del resultados["proveniencia"]["data"]
    for chave in ("etapas_segundos", "segundos_por_consulta", "total_segundos"):
        del resultados["custos"][chave]
    return resultados


def test_duas_execucoes_dao_o_mesmo_resultado(sem_cache, tmp_path):
    pasta, saida, _ = sem_cache
    analisar(pasta, tmp_path)
    assert sem_data_e_tempos(tmp_path) == sem_data_e_tempos(saida)
    nomes = sorted(arquivo.name for arquivo in (saida / "rankings").iterdir())
    assert all((tmp_path / "rankings" / n).read_bytes() == (saida / "rankings" / n).read_bytes() for n in nomes)


def test_o_comando_grava_em_reports_sem_rede_nem_modelo(tmp_path, monkeypatch, capsys):
    def sem_rede(*args, **kwargs):
        raise OSError("sem rede")

    monkeypatch.setattr(socket.socket, "connect", sem_rede)
    monkeypatch.setitem(sys.modules, "torch", None)
    monkeypatch.setitem(sys.modules, "sentence_transformers", None)
    monkeypatch.setenv("ESTUDO_DADOS", str(MINIMO))
    monkeypatch.chdir(tmp_path)
    assert main(["analisar"]) == 0
    assert gravados("reports")["populacao"]["atos"] == 6
    assert (Path("reports") / "rankings" / "bm25_dispositivo.csv.gz").is_file()
    assert "resultados.json" in capsys.readouterr().out


def test_o_comando_le_a_pasta_dada_e_grava_na_saida_dada(tmp_path):
    assert main(["analisar", "--dados", str(MINIMO), "--saida", str(tmp_path / "outra")]) == 0
    assert gravados(tmp_path / "outra")["populacao"]["atos"] == 6


def test_cache_exigido_que_falta_para_o_comando_e_nada_e_gravado(tmp_path, capsys):
    pasta = gravar_retrato(tmp_path / "dados")
    (pasta / "cache").mkdir()
    (pasta / "cache" / "exigir.txt").write_text("denso_gemma300_dispositivo.csv.gz\n", encoding="utf-8")
    assert main(["analisar", "--dados", str(pasta), "--saida", str(tmp_path / "saida")]) == 1
    assert "falta o cache denso_gemma300_dispositivo.csv.gz" in capsys.readouterr().err
    assert not (tmp_path / "saida").exists()


def com_resultado_velho(tmp_path):
    """A pasta de saída com o `resultados.json` que uma execução anterior deixou, e o caminho dele."""
    velho = tmp_path / "saida" / "resultados.json"
    velho.parent.mkdir()
    velho.write_text('{"de": "antes"}', encoding="utf-8")
    return velho


def test_a_analise_que_falha_num_cache_apaga_o_resultado_de_uma_execucao_anterior(tmp_path, capsys):
    pasta = gravar_retrato(tmp_path / "dados")
    gravar_denso(pasta, "gemma300", "dispositivo", lambda id_: 1, sha256_trechos="0" * 64)
    velho = com_resultado_velho(tmp_path)
    assert main(["analisar", "--dados", str(pasta), "--saida", str(velho.parent)]) == 1
    assert "a divisão em trechos mudou" in capsys.readouterr().err
    assert not velho.exists()


def test_a_analise_que_falha_ao_gravar_os_rankings_nao_deixa_resultado_na_saida(tmp_path):
    velho = com_resultado_velho(tmp_path)
    (velho.parent / "rankings").write_text("um arquivo onde iria a pasta", encoding="utf-8")
    assert main(["analisar", "--dados", str(MINIMO), "--saida", str(velho.parent)]) == 1
    assert not velho.exists()


def test_retrato_sem_consulta_numa_das_metades_e_erro(tmp_path):
    pasta = tmp_path / "dados"
    gravar_retrato(pasta, dict.fromkeys(DEV, ""))
    with pytest.raises(ValueError, match="desenvolvimento"):
        analisar(pasta, tmp_path / "saida")
