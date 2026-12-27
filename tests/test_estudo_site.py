"""O site do estudo: `python -m estudo site`, sobre os resultados de exemplo, numa cópia temporária de `docs/`.

O oráculo são as linhas e as frases escritas à mão aqui, a partir dos números de `resultados_exemplo.json`.
"""

import base64
import json
import os
import re
import shutil
import subprocess
from pathlib import Path

import pytest
import yaml

from estudo import dados, figuras
from estudo import site as modulo
from estudo.__main__ import main
from estudo.site import bloco_do_leiame, numeros_digitados

RAIZ = Path(__file__).resolve().parents[1]
EXEMPLO = Path(__file__).resolve().parent / "fixtures" / "estudo" / "resultados_exemplo.json"
GERADOS = shutil.ignore_patterns("_site", "_gerado", "_variables.yml", ".quarto", "figuras")
DOCS = RAIZ / "docs"
PAGINAS = ("index", "dados", "metodo", "resultados", "limitacoes", "reproducao", "projeto")
MARCA = "A ESCREVER DEPOIS DOS RESULTADOS"
# Um PNG de um ponto só, para o render ter figura de verdade.
PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAIAAACQd1PeAAAADElEQVR4nGP4//8/AAX+Av4N70a4AAAAAElFTkSuQmCC")


def exemplo() -> dict:
    return json.loads(EXEMPLO.read_text(encoding="utf-8"))


def gravar(caminho: Path, texto: str) -> None:
    caminho.parent.mkdir(parents=True, exist_ok=True)
    caminho.write_text(texto, encoding="utf-8")


def escrever_para(vereditos: dict | None) -> None:
    gravar(Path("docs/vereditos.json"), json.dumps({"escrito_para": vereditos}, ensure_ascii=False))


def gravar_resultados(resultados: dict) -> None:
    gravar(Path("reports/resultados.json"), json.dumps(resultados, ensure_ascii=False))


@pytest.fixture
def projeto(tmp_path, monkeypatch):
    """Uma cópia de `docs/`, sem interpretação escrita, e os resultados de exemplo, na pasta corrente."""
    shutil.copytree(RAIZ / "docs", tmp_path / "docs", ignore=GERADOS)
    monkeypatch.chdir(tmp_path)
    escrever_para(None)
    gravar_resultados(exemplo())
    return tmp_path


def tirar_os_numeros_do_texto() -> None:
    """As páginas da cópia sem os pedidos de variável da interpretação, para resultados em que falta um método."""
    for caminho in Path("docs").glob("*.qmd"):
        gravar(caminho, re.sub(r"\{\{<\s*var\s+\S+\s*>\}\}", "número", caminho.read_text(encoding="utf-8")))


def site(*argumentos: str) -> int:
    return main(["site", "--sem-render", *argumentos])


def gerado(nome: str) -> str:
    return (Path("docs/_gerado") / nome).read_text(encoding="utf-8")


def linhas_da_tabela(texto: str) -> list[str]:
    """As linhas do corpo das tabelas de um fragmento: o que vem depois de cada linha de traços."""
    linhas, no_corpo = [], False
    for linha in texto.splitlines():
        if linha.startswith("|---") or linha.startswith("|:--"):
            no_corpo = True
        elif not linha.startswith("|"):
            no_corpo = False
        elif no_corpo:
            linhas.append(linha)
    return linhas


def variaveis() -> dict:
    return yaml.safe_load(Path("docs/_variables.yml").read_text(encoding="utf-8"))


# -- as variáveis --------------------------------------------------------------------------------------------------
def test_as_variaveis_trazem_os_numeros_soltos_no_formato_do_texto(projeto):
    assert site() == 0
    lidas = variaveis()
    assert lidas["dados"]["atos"] == "1.000"
    assert lidas["populacao"] == {
        "atos": "800", "dev": "390", "teste": "410",
        "fora": {"sem_pdf": "10", "sem_texto": "40", "ilegivel": "10", "individual": "100", "ementa_curta": "30",
                 "sem_ementa": "10"}}
    assert lidas["proveniencia"] == {"commit": "0000000", "data": "26/12/2026"}
    assert lidas["metodos"]["bm25"]["dispositivo"]["mrr_10"] == "0,590"
    assert lidas["metodos"]["bm25"]["dispositivo"]["mrr_10_inferior"] == "0,550"
    assert lidas["metodos"]["bm25"]["dispositivo"]["mrr_10_superior"] == "0,630"
    assert lidas["comparacoes"]["H1"]["dispositivo"] == {
        "n": "410", "diferenca": "+0,080", "inferior": "+0,050", "superior": "+0,110", "veredito": "ganho comprovado"}
    assert lidas["comparacoes"]["H2"]["inteiro"]["veredito"] == "sem diferença provada"
    assert lidas["vazamento"]["bm25"]["dispositivo"]["inteiro"]["diferenca"] == "+0,240"
    assert lidas["cortes"]["decada"]["1990"]["fusao"] == "0,600"
    assert lidas["dados"]["decada"]["1990"] == {"ok": "180", "sem_pdf": "6", "sem_texto": "30", "ilegivel": "4"}
    assert lidas["custos"]["segundos_por_consulta"]["bm25"] == "0,05"
    assert lidas["custos"]["llm"]["sonnet"]["tokens_entrada"] == "600.000"
    assert lidas["custos"]["total_segundos"] == "450"
    assert lidas["llm"]["local"]["falhas"] == "9"
    assert lidas["escolhas"]["comparacao_da_h3"] == "vetor_gemma300"
    assert lidas["escolhas"]["mrr_10_dev"] == {
        "bm25": "0,6", "vetor_gemma300": "0,64", "rrf": "0,69", "fusao": "0,72"}
    assert lidas["dados"]["divisao"]["dispositivo"]["t300"]["fora_dos_trechos_pct"] == "2,0%"


# -- as tabelas ----------------------------------------------------------------------------------------------------
TABELAS = {
    "metodos": (15, [
        "| `acaso` | `dispositivo` | 410 | 0,001 (0,001 a 0,001) | 0,013 (0,013 a 0,013) | 0,004 (0,004 a 0,004) |",
        "| `bm25` | `dispositivo` | 410 | 0,500 (0,450 a 0,550) | 0,770 (0,730 a 0,810) | 0,590 (0,550 a 0,630) |",
        "| `tfidf` | `inteiro` | 410 | 0,700 (0,650 a 0,750) | 0,900 (0,870 a 0,930) | 0,780 (0,740 a 0,820) |",
        "| `llm_sonnet`: Reordenamento (Sonnet) | `dispositivo` | 300 | 0,550 (0,490 a 0,610) |"
        " 0,870 (0,830 a 0,910) | 0,660 (0,610 a 0,710) |",
        "| `llm_local`: Reordenamento (LLM local) | `dispositivo` | 300 | 0,500 (0,440 a 0,560) |"
        " 0,870 (0,830 a 0,910) | 0,620 (0,570 a 0,670) |",
    ]),
    "comparacoes": (8, [
        "| H1 | `bm25` contra `tfidf` | `dispositivo` | 410 | +0,080 | +0,050 a +0,110 | ganho comprovado |",
        "| H2 | `vetor_gemma300` contra `vetor_e5_800` | `inteiro` | 410 | +0,020 | -0,010 a +0,050 |"
        " sem diferença provada |",
        "| H5 | `llm_sonnet` contra `fusao` | `dispositivo` | 300 | -0,040 | -0,070 a -0,010 | perda comprovada |",
        "| H6 | `llm_local` contra `fusao` | `dispositivo` | 300 | -0,080 | -0,120 a -0,040 | perda comprovada |",
        "| H7 | `llm_sonnet` contra `llm_local` | `dispositivo` | 300 | +0,040 | +0,010 a +0,070 | ganho comprovado |",
    ]),
    "vazamento": (4, [
        "| `tfidf` | `dispositivo` | `inteiro` | 410 | +0,270 | +0,230 a +0,310 |",
        "| `vetor_e5_800` | `dispositivo` | `inteiro` | 410 | +0,200 | +0,160 a +0,240 |",
    ]),
    "cortes": (14, [
        "| CEPE | 210 | 0,600 | 0,690 | 0,710 |",
        "| 1990 | 80 | 0,500 | 0,580 | 0,600 |",
        "| altera | 100 | 0,520 | 0,610 | 0,630 |",
        "| com | 90 | 0,480 | 0,570 | 0,590 |",
        "| retirado | 370 | 0,570 | 0,670 | 0,690 |",
        "| mantido | 40 | 0,780 | 0,770 | 0,800 |",
    ]),
    "custos": (26, [
        "| Tempo da etapa (segundos): bm25 | 41 |",
        "| Tempo por consulta (segundos): tfidf | 0,002 |",
        "| Placa: equipamento | placa de exemplo |",
        "| Placa: segundos: vetor_e5_800 | 900 |",
        "| Tempo por consulta (segundos): llm_local | 6 |",
        "| LLM: Sonnet: tokens de entrada | 600.000 |",
        "| LLM: Sonnet: tokens de saída | 9.000 |",
        "| LLM: Sonnet: tokens de raciocínio | 4.500 |",
        "| LLM: Sonnet: custo equivalente em US$ | 1,95 |",
        "| LLM: modelo local: segundos | 1.800 |",
        "| LLM: modelo local: falhas | 9 |",
        "| Tempo da análise inteira (segundos) | 450 |",
    ]),
    "populacao": (9, [
        "| Atos na população | 800 |",
        "| Consultas de desenvolvimento | 390 |",
        "| Consultas de teste | 410 |",
        "| Fora da população: individual | 100 |",
    ]),
    "contra_a_entrada": (2, [
        "| `llm_sonnet`: Reordenamento (Sonnet) | 300 | 66 | 31 | 203 |",
        "| `llm_local`: Reordenamento (LLM local) | 300 | 58 | 49 | 193 |",
    ]),
    "nao_medidos": (2, [
        "| vetor_gemma300 na condição dispositivo_sem_ementa | não há cache dessa condição |",
        "| vetor_e5_800 na condição dispositivo_sem_ementa | não há cache dessa condição |",
    ]),
}


@pytest.mark.parametrize("nome", TABELAS)
def test_cada_tabela_tem_as_linhas_do_exemplo_com_virgula_decimal(projeto, nome):
    quantas, esperadas = TABELAS[nome]
    assert site() == 0
    linhas = linhas_da_tabela(gerado(f"{nome}.md"))
    assert len(linhas) == quantas
    assert [linha for linha in esperadas if linha not in linhas] == []


def test_os_cortes_dizem_qual_e_cada_tabela_e_o_metodo_de_cada_coluna(projeto):
    assert site() == 0
    cortes = gerado("cortes.md")
    for titulo, primeira in (("Por conselho", "Conselho"), ("Por década", "Década"),
                             ("Pelo primeiro verbo da ementa", "Verbo"), ("Com e sem OCR", "OCR"),
                             ("Com o cabeçalho retirado ou mantido", "Cabeçalho")):
        assert f"**{titulo}**\n\n| {primeira} | Consultas | `bm25` | `rrf` | `fusao` |\n" in cortes


def test_resultados_sem_nada_de_fora_dizem_que_tudo_foi_medido(projeto):
    gravar_resultados(exemplo() | {"nao_medidos": []})
    assert site() == 0
    assert gerado("nao_medidos.md") == "Nada ficou sem medir.\n"


DESCRICAO_DA_CONTAGEM = ("A contagem é uma descrição feita depois de ver os resultados "
                         "e não faz parte das hipóteses do protocolo.")


def sem_os_bracos(*bracos: str) -> dict:
    """O exemplo com esses braços cortados de tudo o que eles mediam, e ainda válido."""
    resultados = exemplo()
    hipoteses = {"sonnet": {"H5", "H7"}, "local": {"H6", "H7"}}
    cortadas = set().union(*(hipoteses[braco] for braco in bracos))
    for braco in bracos:
        del resultados["metodos"][f"llm_{braco}"], resultados["llm"][braco], resultados["custos"]["llm"][braco]
        del resultados["custos"]["segundos_por_consulta"][f"llm_{braco}"]
    resultados["comparacoes"] = [c for c in resultados["comparacoes"] if c["hipotese"] not in cortadas]
    resultados["nao_medidos"] += [{"o_que": o_que, "motivo": "cortado"}
                                  for o_que in (*(f"llm_{braco}" for braco in bracos), *sorted(cortadas))]
    assert dados.validar_resultados(resultados) == []
    return resultados


def fragmento_da_contagem() -> str:
    assert Path("docs/_gerado/contra_a_entrada.md").is_file(), "o comando não gerou o fragmento da contagem"
    return gerado("contra_a_entrada.md")


def test_a_tabela_contra_a_entrada_diz_o_que_conta_e_segue_a_ordem_dos_bracos(projeto):
    resultados = exemplo()
    resultados["llm"] = dict(reversed(resultados["llm"].items()))
    gravar_resultados(resultados)
    assert site() == 0
    fragmento = fragmento_da_contagem()
    assert DESCRICAO_DA_CONTAGEM in fragmento
    assert "| Método | Consultas | Melhora | Piora | Igual |\n" in fragmento
    assert linhas_da_tabela(fragmento) == [
        "| `llm_sonnet`: Reordenamento (Sonnet) | 300 | 66 | 31 | 203 |",
        "| `llm_local`: Reordenamento (LLM local) | 300 | 58 | 49 | 193 |"]


@pytest.mark.parametrize("cortado, linha", [
    ("local", "| `llm_sonnet`: Reordenamento (Sonnet) | 300 | 66 | 31 | 203 |"),
    ("sonnet", "| `llm_local`: Reordenamento (LLM local) | 300 | 58 | 49 | 193 |")])
def test_com_um_braco_so_a_tabela_contra_a_entrada_tem_uma_linha(projeto, cortado, linha):
    tirar_os_numeros_do_texto()
    gravar_resultados(sem_os_bracos(cortado))
    assert site() == 0
    assert linhas_da_tabela(fragmento_da_contagem()) == [linha]
    assert DESCRICAO_DA_CONTAGEM in fragmento_da_contagem()


def test_sem_braco_nenhum_o_fragmento_diz_que_nada_foi_medido_e_nao_tem_tabela(projeto):
    tirar_os_numeros_do_texto()
    gravar_resultados(sem_os_bracos("sonnet", "local"))
    assert site() == 0
    fragmento = fragmento_da_contagem()
    assert "Nada foi medido" in fragmento and "|" not in fragmento


# -- as frases -----------------------------------------------------------------------------------------------------
H1 = ("H1 (`bm25` contra `tfidf`, condição `dispositivo`, 410 consultas): ganho comprovado. "
      "Diferença de MRR@10 de +0,080, com intervalo de 95% de +0,050 a +0,110.")
H2 = ("H2 (`vetor_gemma300` contra `vetor_e5_800`, condição `dispositivo`, 410 consultas): ganho comprovado. "
      "Diferença de MRR@10 de +0,060, com intervalo de 95% de +0,030 a +0,090.")
H2_INTEIRO = (
    "H2 (`vetor_gemma300` contra `vetor_e5_800`, condição `inteiro`, 410 consultas): sem diferença provada. "
    "Diferença de MRR@10 de +0,020, com intervalo de 95% de -0,010 a +0,050.")
H5 = ("H5 (`llm_sonnet` contra `fusao`, condição `dispositivo`, 300 consultas): perda comprovada. "
      "Diferença de MRR@10 de -0,040, com intervalo de 95% de -0,070 a -0,010.")
H6 = ("H6 (`llm_local` contra `fusao`, condição `dispositivo`, 300 consultas): perda comprovada. "
      "Diferença de MRR@10 de -0,080, com intervalo de 95% de -0,120 a -0,040.")
H7 = ("H7 (`llm_sonnet` contra `llm_local`, condição `dispositivo`, 300 consultas): ganho comprovado. "
      "Diferença de MRR@10 de +0,040, com intervalo de 95% de +0,010 a +0,070.")


@pytest.mark.parametrize("nome, texto", [
    ("hipotese_h1", f"{H1}\n"),
    ("hipotese_h2", f"{H2}\n\n{H2_INTEIRO}\n"),
    ("hipotese_h5", f"{H5}\n"),
    ("hipotese_h6", f"{H6}\n"),
    ("hipotese_h7", f"{H7}\n"),
])
def test_a_frase_de_cada_hipotese_sai_do_veredito(projeto, nome, texto):
    assert site() == 0
    assert gerado(f"{nome}.md") == texto


def test_ha_uma_frase_para_cada_uma_das_sete_hipoteses_e_um_arquivo_com_todas(projeto):
    assert site() == 0
    todas = gerado("hipoteses.md")
    for numero in range(1, 8):
        assert gerado(f"hipotese_h{numero}.md").startswith(f"H{numero} (")
        assert gerado(f"hipotese_h{numero}.md") in todas
    posicoes = [todas.index(frase) for frase in (H1, H2, H2_INTEIRO, H5, H6, H7)]
    assert posicoes == sorted(posicoes)


def test_hipotese_em_nao_medidos_sai_como_nao_medida_com_o_motivo_dela(projeto):
    tirar_os_numeros_do_texto()
    resultados = exemplo()
    resultados["comparacoes"] = [c for c in resultados["comparacoes"] if c["hipotese"] not in ("H2", "H5")]
    resultados["nao_medidos"] += [
        {"o_que": "H5", "motivo": "o braço do LLM foi cortado."},
        {"o_que": "H2 na condição inteiro", "motivo": "sem cache do texto inteiro"},
        {"o_que": "H2", "motivo": "sem cache dos vetores"},
    ]
    gravar_resultados(resultados)
    assert site() == 0
    assert gerado("hipotese_h5.md") == (
        "H5 (condição `dispositivo`): não medido. Motivo: o braço do LLM foi cortado.\n")
    assert gerado("hipotese_h2.md") == (
        "H2 (condição `dispositivo`): não medido. Motivo: sem cache dos vetores.\n\n"
        "H2 (condição `inteiro`): não medido. Motivo: sem cache do texto inteiro.\n")


def test_o_motivo_da_hipotese_e_o_da_condicao_em_que_ela_e_julgada(projeto):
    resultados = exemplo()
    resultados["comparacoes"] = [c for c in resultados["comparacoes"] if c["hipotese"] != "H1"]
    resultados["nao_medidos"] += [
        {"o_que": "H1 na condição dispositivo_sem_ementa", "motivo": "motivo de outra condição"},
        {"o_que": "H1 na condição dispositivo", "motivo": "cortada por prazo"}]
    gravar_resultados(resultados)
    assert site() == 0
    assert gerado("hipotese_h1.md") == "H1 (condição `dispositivo`): não medido. Motivo: cortada por prazo.\n"


def test_sem_o_braco_local_a_h6_e_a_h7_saem_como_nao_medidas_com_o_motivo(projeto):
    tirar_os_numeros_do_texto()
    resultados = exemplo()
    del resultados["metodos"]["llm_local"], resultados["llm"]["local"], resultados["custos"]["llm"]["local"]
    del resultados["custos"]["segundos_por_consulta"]["llm_local"]
    resultados["comparacoes"] = [c for c in resultados["comparacoes"] if c["hipotese"] not in ("H6", "H7")]
    resultados["nao_medidos"] += [
        {"o_que": o_que, "motivo": "o braço local foi cortado"} for o_que in ("llm_local", "H6", "H7")]
    assert dados.validar_resultados(resultados) == []
    gravar_resultados(resultados)
    escrever_para(VEREDITOS_DO_EXEMPLO | {"H6/dispositivo": "não medido", "H7/dispositivo": "não medido"})
    assert site() == 0
    for nome in ("H6", "H7"):
        frase = f"{nome} (condição `dispositivo`): não medido. Motivo: o braço local foi cortado."
        assert gerado(f"hipotese_{nome.lower()}.md") == f"{frase}\n"
        assert f"- {frase}" in bloco_do_leiame(resultados).splitlines()
    assert "llm_local" not in gerado("metodos.md") and "llm_local" not in bloco_do_leiame(resultados)
    assert "modelo local" not in gerado("custos.md") and "llm_local" not in gerado("custos.md")
    assert "| llm_local | o braço local foi cortado |" in linhas_da_tabela(gerado("nao_medidos.md"))


def test_os_metodos_do_site_sao_os_do_estudo():
    assert sorted(modulo.METODOS) == sorted(dados.METODOS)


@pytest.mark.parametrize("diferenca, intervalo, comprovado, veredito", [
    (-0.03, [-0.06, 0.0], False, "sem diferença provada"),
    (-0.03, [-0.06, -0.001], True, "perda comprovada"),
    (0.03, [0.0, 0.06], False, "sem diferença provada"),
    (0.03, [0.001, 0.06], True, "ganho comprovado"),
])
def test_o_veredito_so_e_ganho_ou_perda_quando_o_intervalo_exclui_o_zero(
        projeto, diferenca, intervalo, comprovado, veredito):
    resultados = exemplo()
    resultados["comparacoes"][0].update(diferenca=diferenca, intervalo=intervalo, comprovado=comprovado)
    gravar_resultados(resultados)
    assert site() == 0
    assert f"410 consultas): {veredito}. " in gerado("hipotese_h1.md")


def test_perda_comprovada_sai_como_perda_na_tabela_nas_variaveis_no_readme_e_nos_vereditos(projeto):
    # `comprovado` é verdadeiro sempre que o intervalo exclui o zero, para um lado ou para o outro.
    resultados = exemplo()
    resultados["comparacoes"][0].update(diferenca=-0.08, intervalo=[-0.11, -0.05], comprovado=True)
    gravar_resultados(resultados)
    escrever_para(VEREDITOS_DO_EXEMPLO | {"H1/dispositivo": "perda comprovada"})
    assert site() == 0
    assert ("| H1 | `bm25` contra `tfidf` | `dispositivo` | 410 | -0,080 | -0,110 a -0,050 | perda comprovada |"
            in linhas_da_tabela(gerado("comparacoes.md")))
    assert variaveis()["comparacoes"]["H1"]["dispositivo"]["veredito"] == "perda comprovada"
    assert ("410 consultas): perda comprovada. Diferença de MRR@10 de -0,080, "
            "com intervalo de 95% de -0,110 a -0,050.") in bloco_do_leiame(resultados)


@pytest.mark.parametrize("segundos, escrito", [(4e-7, "0"), (1e-7, "0"), (-4e-7, "0"), (0.0004, "0,0004")])
def test_numero_pequeno_demais_para_as_casas_do_texto_sai_sem_virgula_solta(projeto, segundos, escrito):
    resultados = exemplo()
    resultados["custos"]["etapas_segundos"]["bm25"] = segundos
    gravar_resultados(resultados)
    assert site() == 0
    assert variaveis()["custos"]["etapas_segundos"]["bm25"] == escrito
    assert f"| Tempo da etapa (segundos): bm25 | {escrito} |" in linhas_da_tabela(gerado("custos.md"))


# -- as figuras e o dicionário -------------------------------------------------------------------------------------
def test_as_figuras_e_as_descricoes_sao_copiadas_e_viram_fragmentos_com_texto_alternativo(projeto):
    Path("reports/figuras").mkdir()
    Path("reports/figuras/escada.png").write_bytes(b"\x89PNG\r\n\x1a\nescada")
    gravar(Path("reports/figuras/escada.txt"), 'A escada "de métodos",\ncom o intervalo.\n')
    assert site() == 0
    assert Path("docs/_gerado/figuras/escada.png").read_bytes() == b"\x89PNG\r\n\x1a\nescada"
    assert gerado("figuras/escada.txt") == 'A escada "de métodos",\ncom o intervalo.\n'
    assert gerado("figura_escada.md") == (
        '![](_gerado/figuras/escada.png){fig-alt="A escada \\"de métodos\\", com o intervalo."}\n')


def test_figura_que_nao_foi_gerada_vira_um_aviso_na_pagina(projeto):
    assert site() == 0
    for nome in ("escada", "troca", "vazamento", "cortes", "custo", "populacao"):
        assert gerado(f"figura_{nome}.md") == f"A figura `{nome}` não foi gerada para estes resultados.\n"


def test_figura_de_uma_rodada_anterior_nao_fica_no_site(projeto):
    Path("reports/figuras").mkdir()
    Path("reports/figuras/troca.png").write_bytes(b"antiga")
    assert site() == 0
    Path("reports/figuras/troca.png").unlink()
    assert site() == 0
    assert not Path("docs/_gerado/figuras/troca.png").exists()
    assert "não foi gerada" in gerado("figura_troca.md")


def test_as_figuras_saem_da_pasta_dos_resultados_indicados(projeto):
    gravar(Path("outra/r.json"), EXEMPLO.read_text(encoding="utf-8"))
    Path("outra/figuras").mkdir()
    Path("outra/figuras/custo.png").write_bytes(b"custo")
    assert site("--resultados", "outra/r.json") == 0
    assert Path("docs/_gerado/figuras/custo.png").read_bytes() == b"custo"


def test_o_dicionario_dos_dados_entra_na_pagina_quando_existe(projeto):
    gravar(Path("data/LEIAME.md"), "# Os dados\n\n## Colunas\n\n```\n# comentário\n```\n")
    assert site() == 0
    assert gerado("dados_leiame.md") == "### Os dados\n\n#### Colunas\n\n```\n# comentário\n```\n"


def test_sem_o_dicionario_a_pagina_diz_que_ele_falta(projeto):
    assert site() == 0
    assert gerado("dados_leiame.md") == "O dicionário das variáveis ainda não foi gerado.\n"


# -- de que rankings a fusão partiu --------------------------------------------------------------------------------
FUSAO_NAO_MEDIDA = "A fusão aprendida não foi medida nesta execução.\n"


def partiu_de(rankings: str) -> str:
    return f"Nesta execução, a fusão aprendida partiu destes rankings: {rankings}.\n"


def test_as_entradas_da_fusao_sao_os_rankings_dos_resultados_de_exemplo(projeto):
    assert site() == 0
    assert gerado("entradas_da_fusao.md") == partiu_de("`bm25` e `vetor_gemma300`")


@pytest.mark.parametrize("colunas, rankings", [
    (["rpos_tfidf"], "`tfidf`"),
    (["rpos_bm25", "rpos_tfidf"], "`tfidf` e `bm25`"),
    (["rpos_vetor_e5_800", "rpos_vetor_gemma300", "rpos_bm25", "rpos_tfidf"],
     "`tfidf`, `bm25`, `vetor_e5_800` e `vetor_gemma300`"),
    # Coluna de outra medida, sem a `rpos_` do mesmo ranking, não faz dele uma entrada.
    (["pont_tfidf", "rpos_bm25", "fora_rrf", "conselho_bate"], "`bm25`"),
])
def test_so_entra_na_frase_o_ranking_que_tem_a_coluna_da_posicao_na_ordem_da_tabela(projeto, colunas, rankings):
    resultados = exemplo()
    resultados["fusao"]["importancia"] = dict.fromkeys(colunas, 0.01)
    gravar_resultados(resultados)
    assert site() == 0
    assert gerado("entradas_da_fusao.md") == partiu_de(rankings)


def test_sem_a_fusao_medida_o_fragmento_diz_isso_e_o_comando_termina(projeto):
    tirar_os_numeros_do_texto()
    resultados = exemplo()
    resultados["fusao"] = {}
    del resultados["metodos"]["fusao"]
    resultados["comparacoes"] = [c for c in resultados["comparacoes"] if "fusao" not in (c["a"], c["b"])]
    resultados["nao_medidos"] += [
        {"o_que": o_que, "motivo": "a fusão foi cortada"} for o_que in ("fusao", "H4", "H5", "H6")]
    gravar_resultados(resultados)
    assert site() == 0
    assert gerado("entradas_da_fusao.md") == FUSAO_NAO_MEDIDA


def test_o_comando_so_le_os_resultados(projeto):
    antes = Path("reports/resultados.json").read_bytes()
    assert site() == 0
    assert Path("reports/resultados.json").read_bytes() == antes


# -- o estudo em andamento -----------------------------------------------------------------------------------------
ANDAMENTO = ("Este estudo está em andamento: parte dos textos e das medidas ainda não entrou. "
             "Os métodos sem medida estão listados no [método](metodo.qmd).\n")


def tirar_as_marcas() -> None:
    for caminho in Path("docs").glob("*.qmd"):
        gravar(caminho, caminho.read_text(encoding="utf-8").replace(MARCA, "Texto escrito."))


@pytest.mark.parametrize("nome", ["index", "resultados", "nova"])
def test_uma_pagina_com_a_marca_basta_para_o_estudo_estar_em_andamento(projeto, nome):
    tirar_as_marcas()
    gravar(Path(f"docs/{nome}.qmd"), f"# Título\n\n{MARCA}\n")
    assert site() == 0
    assert gerado("andamento.md") == ANDAMENTO


def test_sem_pagina_com_a_marca_a_frase_do_andamento_some(projeto):
    assert site() == 0
    tirar_as_marcas()
    assert site() == 0
    assert gerado("andamento.md") == ""


@pytest.mark.parametrize("caminho", ["docs/protocolo.md", "docs/pesquisa/nota.qmd"])
def test_a_marca_fora_das_paginas_do_site_nao_conta(projeto, caminho):
    tirar_as_marcas()
    gravar(Path(caminho), f"{MARCA}\n")
    assert site() == 0
    assert gerado("andamento.md") == ""


# -- o que para o comando ------------------------------------------------------------------------------------------
@pytest.mark.parametrize("conteudo, aviso", [
    (None, "não achei"),
    ("{", "não é um JSON"),
    ('{"proveniencia": {}}', "falta a chave dados"),
])
def test_resultados_que_nao_se_leem_param_o_comando(projeto, capsys, conteudo, aviso):
    caminho = Path("reports/resultados.json")
    caminho.unlink() if conteudo is None else gravar(caminho, conteudo)
    assert site() == 1
    erro = capsys.readouterr().err
    assert aviso in erro
    assert "resultados" in erro
    assert not Path("docs/_variables.yml").exists()


def test_fora_da_raiz_do_repositorio_o_comando_diz_que_nao_achou_o_site(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    gravar_resultados(exemplo())
    assert site() == 1
    assert "docs" in capsys.readouterr().err
    assert not Path("docs").exists()


# -- os vereditos do texto ----------------------------------------------------------------------------------------
VEREDITOS_DO_EXEMPLO = {
    "H1/dispositivo": "ganho comprovado", "H2/dispositivo": "ganho comprovado", "H2/inteiro": "sem diferença provada",
    "H3/dispositivo": "ganho comprovado", "H4/dispositivo": "sem diferença provada",
    "H5/dispositivo": "perda comprovada", "H6/dispositivo": "perda comprovada", "H7/dispositivo": "ganho comprovado"}


def test_texto_escrito_para_os_mesmos_vereditos_passa(projeto):
    escrever_para(VEREDITOS_DO_EXEMPLO)
    assert site() == 0


@pytest.mark.parametrize("escritos, mudou", [
    (VEREDITOS_DO_EXEMPLO | {"H4/dispositivo": "ganho comprovado"},
     "H4/dispositivo: o texto foi escrito para «ganho comprovado», e agora é «sem diferença provada»"),
    ({chave: v for chave, v in VEREDITOS_DO_EXEMPLO.items() if chave != "H2/inteiro"},
     "H2/inteiro: o texto foi escrito para «nenhum veredito», e agora é «sem diferença provada»"),
    (VEREDITOS_DO_EXEMPLO | {"H8/dispositivo": "ganho comprovado"},
     "H8/dispositivo: o texto foi escrito para «ganho comprovado», e agora é «nenhum veredito»"),
])
def test_texto_escrito_para_outro_resultado_para_o_comando_e_diz_qual_mudou(projeto, capsys, escritos, mudou):
    escrever_para(escritos)
    assert site() == 1
    erro = capsys.readouterr().err
    assert mudou in erro
    assert "H1/dispositivo" not in erro
    assert not Path("docs/_variables.yml").exists()


@pytest.mark.parametrize("conteudo", [None, "{", "{}", "[]", '{"escrito_para": "H1"}'])
def test_vereditos_json_que_falta_ou_nao_se_entende_para_o_comando(projeto, capsys, conteudo):
    caminho = Path("docs/vereditos.json")
    caminho.unlink() if conteudo is None else gravar(caminho, conteudo)
    assert site() == 1
    assert "vereditos.json" in capsys.readouterr().err


# -- o Quarto -----------------------------------------------------------------------------------------------------
def quarto_de_mentira(monkeypatch, pasta: Path, codigo: int = 0) -> Path:
    """Põe no `PATH`, sozinho, um `quarto` que anota os argumentos e sai com o código dado. Devolve a anotação."""
    pasta.mkdir()
    anotado = pasta / "argumentos.txt"
    if os.name == "nt":
        gravar(pasta / "quarto.cmd", f'@echo off\necho %*> "{anotado}"\nexit /b {codigo}\n')
    else:
        gravar(pasta / "quarto", f'#!/bin/sh\necho "$@" > "{anotado}"\nexit {codigo}\n')
        (pasta / "quarto").chmod(0o755)
    monkeypatch.setenv("PATH", str(pasta))
    return anotado


def test_sem_o_quarto_instalado_o_comando_diz_isso_e_sai_com_3(projeto, monkeypatch, capsys):
    monkeypatch.setenv("PATH", str(projeto / "sem-programas"))
    assert main(["site"]) == 3
    assert "Quarto não está instalado" in capsys.readouterr().err
    assert Path("docs/_gerado/metodos.md").is_file()


def test_com_o_quarto_o_comando_rende_a_pasta_do_site(projeto, monkeypatch):
    anotado = quarto_de_mentira(monkeypatch, projeto / "programas")
    assert main(["site"]) == 0
    assert anotado.read_text(encoding="utf-8").strip() == "render docs"


def test_render_que_falha_sai_com_1_e_nao_se_confunde_com_a_falta_do_quarto(projeto, monkeypatch, capsys):
    quarto_de_mentira(monkeypatch, projeto / "programas", codigo=3)
    assert main(["site"]) == 1
    assert "quarto render" in capsys.readouterr().err


def test_sem_render_o_comando_so_gera(projeto, monkeypatch):
    anotado = quarto_de_mentira(monkeypatch, projeto / "programas", codigo=1)
    assert site() == 0
    assert not anotado.exists()


# -- as variáveis que as páginas pedem -----------------------------------------------------------------------------
@pytest.mark.parametrize("argumentos", [["site"], ["site", "--sem-render"]])
def test_pagina_que_pede_variavel_que_nao_existe_para_o_comando_antes_do_render(
        projeto, monkeypatch, capsys, argumentos):
    anotado = quarto_de_mentira(monkeypatch, projeto / "programas")
    gravar(Path("docs/nova.qmd"), "# Título\n\nSão {{< var populacao.testes >}} consultas.\n")
    assert main(argumentos) == 1
    assert "docs/nova.qmd, linha 3: a variável «populacao.testes» não existe" in capsys.readouterr().err
    assert not anotado.exists()


def test_o_comando_diz_de_uma_vez_todas_as_variaveis_que_nao_existem(projeto, capsys):
    gravar(Path("docs/nova.qmd"), "{{< var um.errado >}} e {{< var dados.atos >}} e {{< var outro.errado >}}\n")
    gravar(Path("docs/outra.qmd"), "Texto.\n\n```\n{{< var terceiro.errado >}}\n```\n")
    assert site() == 1
    erro = capsys.readouterr().err
    assert "docs/nova.qmd, linha 1: a variável «um.errado» não existe" in erro
    assert "docs/nova.qmd, linha 1: a variável «outro.errado» não existe" in erro
    assert "docs/outra.qmd, linha 4: a variável «terceiro.errado» não existe" in erro
    assert "dados.atos" not in erro


@pytest.mark.parametrize("pedido", ["{{<var nao.existe>}}", "{{<   var   nao.existe   >}}"])
def test_espacos_dentro_das_chaves_nao_escondem_o_pedido(projeto, capsys, pedido):
    gravar(Path("docs/nova.qmd"), f"{pedido}\n")
    assert site() == 1
    assert "docs/nova.qmd, linha 1: a variável «nao.existe» não existe" in capsys.readouterr().err


def test_nome_de_um_grupo_de_variaveis_nao_vale_como_variavel(projeto, capsys):
    gravar(Path("docs/nova.qmd"), "{{< var populacao.fora >}}\n")
    assert site() == 1
    assert "«populacao.fora» não existe" in capsys.readouterr().err


def test_a_forma_de_tres_chaves_mostra_o_codigo_e_nao_e_conferida(projeto):
    gravar(Path("docs/nova.qmd"), "Escreva `{{{< var nao.existe >}}}` para pedir um número.\n")
    assert site() == 0


def test_as_paginas_do_site_so_pedem_variaveis_que_existem_e_o_comando_nao_diz_nada(projeto, capsys):
    Path("reports/figuras").mkdir()
    assert site() == 0
    assert capsys.readouterr() == ("", "")


@pytest.mark.parametrize("argumentos", [["site"], ["site", "--sem-render"]])
def test_variavel_gravada_com_parte_so_de_algarismos_para_o_comando_antes_do_render(
        projeto, monkeypatch, capsys, argumentos):
    anotado = quarto_de_mentira(monkeypatch, projeto / "programas")
    gravar(Path("docs/nova.qmd"), "# Título\n\nDeu {{< var cortes.decada.1990.fusao >}}.\n")
    assert main(argumentos) == 1
    assert variaveis()["cortes"]["decada"]["1990"]["fusao"] == "0,600"  # a variável existe
    erro = capsys.readouterr().err
    assert ("docs/nova.qmd, linha 3: o Quarto não lê o nome da variável «cortes.decada.1990.fusao», "
            "que tem uma parte só de algarismos") in erro
    assert "não existe" not in erro
    assert not anotado.exists()


@pytest.mark.parametrize("nome", ["cortes.decada.1800.fusao", "cortes.decada.1990", "1990.fusao"])
def test_parte_so_de_algarismos_e_recusada_em_qualquer_posicao_exista_o_nome_ou_nao(projeto, capsys, nome):
    gravar(Path("docs/nova.qmd"), f"{{{{< var {nome} >}}}}\n")
    assert site() == 1
    assert f"docs/nova.qmd, linha 1: o Quarto não lê o nome da variável «{nome}»" in capsys.readouterr().err


def test_o_comando_junta_o_nome_que_o_quarto_nao_le_e_o_que_nao_existe(projeto, capsys):
    gravar(Path("docs/nova.qmd"), "{{< var cortes.decada.1990.n >}}\n{{< var um.errado >}}\n")
    assert site() == 1
    erro = capsys.readouterr().err
    assert "docs/nova.qmd, linha 1: o Quarto não lê o nome da variável «cortes.decada.1990.n»" in erro
    assert "docs/nova.qmd, linha 2: a variável «um.errado» não existe" in erro


@pytest.mark.parametrize("nome", [
    "metodos.fusao.dispositivo.recall_10", "dados.divisao.dispositivo.t300.fora_dos_trechos_pct"])
def test_algarismo_no_meio_de_uma_parte_continua_aceito(projeto, nome):
    gravar(Path("docs/nova.qmd"), f"{{{{< var {nome} >}}}}\n")
    assert site() == 0


# -- o que o site e as figuras escrevem cada um por si -------------------------------------------------------------
def test_condicoes_e_rotulos_dos_bracos_sao_os_mesmos_no_estudo_no_site_e_nas_figuras():
    assert sorted(modulo.CONDICOES) == sorted(dados.CONDICOES)
    assert sorted(figuras.CONDICOES) == sorted(dados.CONDICOES)
    assert modulo.ROTULOS_DOS_BRACOS == {braco: figuras.METODOS[braco][0] for braco in modulo.ROTULOS_DOS_BRACOS}


# -- o projeto do Quarto e as páginas -----------------------------------------------------------------------------
def quarto_yml() -> dict:
    assert (DOCS / "_quarto.yml").is_file(), "falta docs/_quarto.yml"
    return yaml.safe_load((DOCS / "_quarto.yml").read_text(encoding="utf-8"))


def pagina(nome: str) -> str:
    assert (DOCS / f"{nome}.qmd").is_file(), f"falta docs/{nome}.qmd"
    return (DOCS / f"{nome}.qmd").read_text(encoding="utf-8")


def inclusoes(texto: str) -> list[str]:
    return re.findall(r"\{\{<\s*include\s+(\S+)\s*>\}\}", texto)


def sem_interpretacao() -> bool:
    assert (DOCS / "vereditos.json").is_file(), "falta docs/vereditos.json"
    escrito = json.loads((DOCS / "vereditos.json").read_text(encoding="utf-8"))
    assert list(escrito) == ["escrito_para"]
    return escrito["escrito_para"] is None


def test_o_site_e_um_website_em_portugues_que_rende_so_as_paginas_declaradas():
    projeto = quarto_yml()
    assert projeto["project"]["type"] == "website"
    assert projeto["project"]["output-dir"] == "_site"
    assert projeto["project"]["render"] == [f"{nome}.qmd" for nome in PAGINAS] + ["protocolo.md"]
    assert projeto["lang"] == "pt-BR"
    assert projeto["format"]["html"]["css"] == "estilo.css"
    assert (DOCS / "estilo.css").is_file()


def test_a_navegacao_leva_a_cada_pagina():
    itens = quarto_yml()["website"]["navbar"]["left"]
    assert [item["href"] for item in itens] == [f"{nome}.qmd" for nome in PAGINAS] + ["protocolo.md"]
    assert all(item["text"] for item in itens)


@pytest.mark.parametrize("nome", PAGINAS)
def test_pagina_nao_tem_numero_de_resultado_digitado(nome):
    assert numeros_digitados(pagina(nome)) == []


@pytest.mark.parametrize("nome", PAGINAS)
def test_cada_inclusao_de_uma_pagina_e_um_fragmento_que_o_comando_gera(projeto, nome):
    assert site() == 0
    assert [alvo for alvo in inclusoes(pagina(nome)) if not (Path("docs") / alvo).is_file()] == []


def test_as_tabelas_e_as_frases_geradas_aparecem_todas_em_alguma_pagina():
    usadas = {alvo for nome in PAGINAS for alvo in inclusoes(pagina(nome))}
    fragmentos = [*TABELAS, *(f"hipotese_h{n}" for n in range(1, 8)), "dados_leiame"]
    fragmentos += [f"figura_{nome}" for nome in ("escada", "troca", "vazamento", "cortes", "custo", "populacao")]
    assert [nome for nome in fragmentos if f"_gerado/{nome}.md" not in usadas] == []


@pytest.mark.parametrize("nome", PAGINAS)
def test_cada_variavel_de_contagem_ou_de_origem_usada_na_pagina_existe(projeto, nome):
    assert site() == 0
    geradas = variaveis()
    faltam = []
    for chave in re.findall(r"\{\{<\s*var\s+(\S+)\s*>\}\}", pagina(nome)):
        valor = geradas
        for parte in chave.split("."):
            valor = valor.get(parte) if isinstance(valor, dict) else None
        if chave.split(".")[0] in ("dados", "populacao", "proveniencia") and not isinstance(valor, str):
            faltam.append(chave)
    assert faltam == []


@pytest.mark.parametrize("nome", PAGINAS)
def test_a_marca_do_que_falta_escrever_fica_sozinha_na_linha(nome):
    assert [linha for linha in pagina(nome).splitlines() if MARCA in linha and linha != MARCA] == []


@pytest.mark.parametrize("nome", ["index", "metodo", "resultados", "limitacoes"])
def test_sem_interpretacao_o_que_depende_do_resultado_esta_marcado(nome):
    if sem_interpretacao():
        assert f"\n{MARCA}\n" in pagina(nome)


@pytest.mark.parametrize("nome", PAGINAS)
def test_com_a_interpretacao_escrita_nenhuma_pagina_tem_texto_por_escrever(nome):
    if not sem_interpretacao():
        assert MARCA not in pagina(nome)


def test_a_pagina_de_resultados_diz_de_onde_a_fusao_partiu_logo_depois_da_tabela_dos_metodos():
    assert ("{{< include _gerado/metodos.md >}}\n\n{{< include _gerado/entradas_da_fusao.md >}}\n"
            in pagina("resultados"))


def test_a_pagina_de_resultados_traz_a_contagem_contra_a_entrada_numa_secao_logo_depois_da_h7():
    secoes = re.split(r"\n(?=##+ )", pagina("resultados"))
    [h7] = [n for n, secao in enumerate(secoes) if secao.startswith("### H7")]
    assert secoes[h7 + 1].startswith("## ")
    assert inclusoes(secoes[h7 + 1]) == ["_gerado/contra_a_entrada.md"]


def lida(texto: str) -> str:
    """O trecho como se lê: as variáveis com o valor gravado pelo comando, e as quebras de linha como espaço."""
    def valor(pedido):
        achado = variaveis()
        for parte in pedido[1].split("."):
            achado = achado[parte]
        return achado

    return " ".join(re.sub(r"\{\{<\s*var\s+(\S+)\s*>\}\}", valor, texto).split())


def test_a_limitacao_do_cabecalho_diz_quanto_ela_pesa_nas_consultas_de_teste(projeto):
    assert site() == 0
    [item] = [parte for parte in re.split(r"\n(?=- \*\*|\n)", pagina("limitacoes"))
              if parte.startswith("- **Em alguns atos o cabeçalho não saiu.**")]
    # No exemplo, 40 consultas sem o corte, a 0,800, e 370 com ele, a 0,690. A nota de todas é 0,700.
    for trecho in ("40 consultas de teste", "é 0,800, contra 0,690 nas outras 370", "seria 0,690, e não 0,700",
                   "pode vir do cabeçalho ou de esses atos serem de outro tipo, e o estudo não separa"):
        assert trecho in lida(item)


def test_a_lista_dos_cortes_explica_a_tabela_do_cabecalho_e_aponta_para_as_limitacoes():
    cortes = pagina("resultados").split("\n## Cortes\n")[1].split("\n## ")[0]
    [item] = [parte for parte in re.split(r"\n(?=- \*\*|\n)", cortes) if parte.startswith("- **Cabeçalho:**")]
    assert all(trecho in item for trecho in ("`retirado`", "`mantido`", "](limitacoes.qmd)"))


def test_os_desvios_contam_o_corte_junto_da_contagem_feita_depois_dos_resultados():
    desvios = pagina("metodo").split("\n## Desvios do protocolo\n")[1].split("\n## ")[0]
    [paragrafo] = [" ".join(parte.split()) for parte in desvios.split("\n\n") if "depois dos resultados" in parte]
    for trecho in ("melhora, piora e deixa igual", "cabeçalho retirado ou mantido", "26/12/2026",
                   "não mudam veredito"):
        assert trecho in paragrafo
    assert "dois acréscimos na análise" in " ".join(desvios.split())


def test_a_pagina_inicial_diz_o_andamento_antes_da_pergunta():
    abertura = pagina("index").split("\n## A pergunta\n")[0]
    assert inclusoes(abertura) == ["_gerado/andamento.md"]


def test_a_pagina_de_metodo_aponta_para_o_protocolo():
    assert "](protocolo.md)" in pagina("metodo")


def test_a_pagina_de_reproducao_traz_os_comandos_em_bloco_de_codigo():
    blocos = "\n".join(re.findall(r"^```[a-z]*\n(.*?)^```$", pagina("reproducao"), re.MULTILINE | re.DOTALL))
    for comando in ("pip install -r requirements.txt", "pip install -e .", "python -m estudo tudo",
                    "python -m estudo site"):
        assert comando in blocos


@pytest.mark.parametrize("titulo", ["Arquitetura", "API", "MCP", "Agente", "Relações do grafo"])
def test_a_pagina_do_projeto_tem_cada_parte_do_sistema_com_texto(titulo):
    partes = dict(re.findall(r"^## (.+?)$(.*?)(?=^## |\Z)", pagina("projeto"), re.MULTILINE | re.DOTALL))
    assert partes.get(titulo, "").strip()


# -- o número digitado --------------------------------------------------------------------------------------------
def test_numero_com_casa_decimal_ou_porcentagem_digitado_e_acusado_com_a_linha():
    texto = "A MRR@10 foi 0,590.\n\nSubiu 12% em 10.000 casos, ganhou 3.5 pontos, 95,0% e 195 %, 45% e 195%."
    assert numeros_digitados(texto) == [
        "linha 1: 0,590",
        "linha 3: 12%", "linha 3: 10.000", "linha 3: 3.5", "linha 3: 95,0%",
        "linha 3: 195 %", "linha 3: 45%", "linha 3: 195%"]


def test_95_por_cento_inteiros_e_datas_passam():
    assert numeros_digitados("O intervalo de 95% de 300 consultas, em 20/12/2026, sobre a MRR@10 (k = 60).") == []


def test_bloco_de_codigo_variavel_e_inclusao_passam():
    texto = "```bash\n# Python 3.12\n```\n~~~~\n0,5\n~~~\n~~~~\n{{< var a.v1.5 >}} e {{< include _g/v1.2.md >}}\n"
    assert numeros_digitados(texto) == []


@pytest.mark.parametrize("texto, achado", [
    ("Um `0,5` no meio da frase.", "linha 1: 0,5"),
    ("```\nbloco que não fecha\n0,7", "linha 3: 0,7"),
    ("```\n```\nfora do bloco: 0,8", "linha 3: 0,8"),
    ("```x``` abre nada\n0,9\n```", "linha 2: 0,9"),
])
def test_codigo_na_linha_e_cerca_que_nao_fecha_nao_escondem_o_numero(texto, achado):
    assert numeros_digitados(texto) == [achado]


# -- o render de verdade ------------------------------------------------------------------------------------------
@pytest.mark.skipif(shutil.which("quarto") is None, reason="o Quarto não está instalado")
def test_o_site_rende_com_os_resultados_de_exemplo(projeto):
    gravar(Path("docs/nova.qmd"), f"{MARCA}\n")  # o estudo em andamento, para a frase dele aparecer na página inicial
    Path("reports/figuras").mkdir()
    for nome in ("escada", "troca", "vazamento", "cortes", "custo", "populacao"):
        Path(f"reports/figuras/{nome}.png").write_bytes(PNG)
        gravar(Path(f"reports/figuras/{nome}.txt"), f"Figura de exemplo: {nome}.\n")
    assert main(["site"]) == 0
    saida = Path("docs/_site")
    for nome in (*PAGINAS, "protocolo"):
        assert (saida / f"{nome}.html").is_file()
    assert not (saida / "adr").exists()
    resultados = (saida / "resultados.html").read_text(encoding="utf-8")
    assert "?var:" not in resultados
    imagens = [src for src in re.findall(r'<img[^>]+src="([^"]+)"', resultados) if "_gerado" in src]
    assert len(imagens) == 5
    assert [src for src in imagens if not (saida / src).is_file()] == []
    assert "Nesta execução, a fusão aprendida partiu destes rankings:" in resultados
    inicial = (saida / "index.html").read_text(encoding="utf-8")
    assert "Este estudo está em andamento" in inicial


@pytest.mark.skipif(shutil.which("quarto") is None, reason="o Quarto não está instalado")
def test_o_quarto_publica_o_marcador_no_lugar_da_variavel_com_parte_so_de_algarismos(projeto):
    assert site() == 0
    gravar(Path("docs/index.qmd"),
           "Década: {{< var cortes.decada.1990.fusao >}}.\n\nBusca: {{< var metodos.bm25.dispositivo.mrr_10 >}}.\n")
    subprocess.run([shutil.which("quarto"), "render", "docs/index.qmd"], check=True, timeout=300)
    rendida = Path("docs/_site/index.html").read_text(encoding="utf-8")
    assert "?var:cortes.decada.1990.fusao" in rendida
    assert "Busca: 0,590." in rendida


# -- o bloco do README --------------------------------------------------------------------------------------------
INICIO, FIM = "<!-- resultados:inicio -->", "<!-- resultados:fim -->"
ESPERA = "Resultados em geração: o estudo está em andamento."
BLOCO = "\n".join([
    "Na condição `dispositivo` (o documento a partir dos artigos), nas consultas de teste:",
    "",
    "| Método | Consultas | Recall@1 | Recall@10 | MRR@10 (intervalo de 95%) |",
    "|---|---|---|---|---|",
    "| `acaso` | 410 | 0,001 | 0,013 | 0,004 (0,004 a 0,004) |",
    "| `tfidf` | 410 | 0,420 | 0,700 | 0,510 (0,470 a 0,550) |",
    "| `bm25` | 410 | 0,500 | 0,770 | 0,590 (0,550 a 0,630) |",
    "| `vetor_e5_800` | 410 | 0,470 | 0,780 | 0,570 (0,530 a 0,610) |",
    "| `vetor_gemma300` | 410 | 0,530 | 0,820 | 0,630 (0,590 a 0,670) |",
    "| `rrf` | 410 | 0,580 | 0,860 | 0,680 (0,640 a 0,720) |",
    "| `fusao` | 410 | 0,610 | 0,870 | 0,700 (0,660 a 0,740) |",
    "| `llm_sonnet`: Reordenamento (Sonnet) | 300 | 0,550 | 0,870 | 0,660 (0,610 a 0,710) |",
    "| `llm_local`: Reordenamento (LLM local) | 300 | 0,500 | 0,870 | 0,620 (0,570 a 0,670) |",
    "",
    "Hipóteses:",
    "",
    f"- {H1}",
    f"- {H2}",
    f"- {H2_INTEIRO}",
    "- H3 (`rrf` contra `vetor_gemma300`, condição `dispositivo`, 410 consultas): ganho comprovado. "
    "Diferença de MRR@10 de +0,050, com intervalo de 95% de +0,020 a +0,080.",
    "- H4 (`fusao` contra `rrf`, condição `dispositivo`, 410 consultas): sem diferença provada. "
    "Diferença de MRR@10 de +0,020, com intervalo de 95% de -0,010 a +0,050.",
    f"- {H5}",
    f"- {H6}",
    f"- {H7}",
])
ANTES, DEPOIS = "# Estudo\n\n## Resultados\n\n", "\n## Dados\n\nTexto que fica.\n"
LEIAME = Path("copia/README.md")


def leiame_com(miolo: str) -> str:
    return f"{ANTES}{INICIO}\n{miolo}\n{FIM}\n{DEPOIS}"


def figuras_do_estudo(*nomes: str) -> None:
    Path("reports/figuras").mkdir(exist_ok=True)
    for nome in nomes:
        Path(f"reports/figuras/{nome}.png").write_bytes(f"figura {nome}".encode())


def conferir() -> int:
    return site("--leiame", str(LEIAME))


def atualizar() -> int:
    return site("--leiame", str(LEIAME), "--atualizar-leiame")


def preparar_bloco() -> None:
    """Grava num README de teste, pelo comando, o bloco e as figuras dos resultados de exemplo."""
    gravar(LEIAME, leiame_com(ESPERA))
    figuras_do_estudo("escada", "troca")
    assert atualizar() == 0


def trocar_no_leiame(antes: str, depois: str) -> None:
    texto = LEIAME.read_text(encoding="utf-8")
    assert texto.count(antes) == 1
    gravar(LEIAME, texto.replace(antes, depois))


def test_o_bloco_do_leiame_traz_a_escada_no_dispositivo_e_a_frase_de_cada_hipotese():
    assert bloco_do_leiame(exemplo()) == BLOCO


def test_atualizar_escreve_o_bloco_entre_as_marcas_e_nao_mexe_no_resto(projeto):
    preparar_bloco()
    assert LEIAME.read_text(encoding="utf-8") == leiame_com(f"\n{BLOCO}\n")


def test_atualizar_copia_as_figuras_e_grava_os_numeros_que_elas_mostram(projeto):
    preparar_bloco()
    assert Path("docs/figuras/escada.png").read_bytes() == b"figura escada"
    assert Path("docs/figuras/troca.png").read_bytes() == b"figura troca"
    origem = json.loads(Path("docs/figuras/origem.json").read_text(encoding="utf-8"))
    assert sorted(origem) == ["escada", "troca"]
    assert sorted(origem["escada"]) == [
        "acaso", "bm25", "fusao", "llm_local", "llm_sonnet", "rrf", "tfidf", "vetor_e5_800", "vetor_gemma300"]
    assert origem["escada"]["bm25"] == {"mrr_10": 0.59, "intervalo": [0.55, 0.63]}
    assert origem["troca"] == {
        "vetor_e5_800": {"inteiro": {"mrr_10": 0.77, "intervalo": [0.73, 0.81]},
                         "dispositivo": {"mrr_10": 0.57, "intervalo": [0.53, 0.61]}},
        "vetor_gemma300": {"inteiro": {"mrr_10": 0.79, "intervalo": [0.75, 0.83]},
                           "dispositivo": {"mrr_10": 0.63, "intervalo": [0.59, 0.67]}}}


def test_o_leiame_padrao_e_o_da_pasta_corrente(projeto):
    gravar(Path("README.md"), leiame_com(ESPERA))
    figuras_do_estudo("escada", "troca")
    assert site("--atualizar-leiame") == 0
    assert BLOCO in Path("README.md").read_text(encoding="utf-8")


def test_o_leiame_conserva_o_fim_de_linha_que_tinha(projeto):
    gravar(LEIAME, "x")
    LEIAME.write_bytes(leiame_com(ESPERA).replace("\n", "\r\n").encode())
    figuras_do_estudo("escada", "troca")
    assert atualizar() == 0
    assert LEIAME.read_bytes() == leiame_com(f"\n{BLOCO}\n").replace("\n", "\r\n").encode()
    assert conferir() == 0


def test_o_bloco_gerado_passa_na_conferencia(projeto):
    preparar_bloco()
    assert conferir() == 0


@pytest.mark.parametrize("novo", ["0,594", "0,586", "0,595", "0,585"])
def test_numero_do_bloco_com_diferenca_de_ate_cinco_milesimos_passa(projeto, novo):
    preparar_bloco()
    trocar_no_leiame("| 0,590 (0,550", f"| {novo} (0,550")
    assert conferir() == 0


@pytest.mark.parametrize("novo", ["0,596", "0,610", "-0,590"])
def test_numero_do_bloco_com_diferenca_maior_para_o_comando_e_diz_qual(projeto, capsys, novo):
    preparar_bloco()
    trocar_no_leiame("| 0,590 (0,550", f"| {novo} (0,550")
    assert conferir() == 1
    erro = capsys.readouterr().err
    assert f"{novo} no bloco e 0,590 nos resultados" in erro
    assert "linha 13" in erro


def test_contagem_trocada_no_bloco_para_o_comando(projeto, capsys):
    preparar_bloco()
    trocar_no_leiame("(Sonnet) | 300 |", "(Sonnet) | 301 |")
    assert conferir() == 1
    assert "301 no bloco e 300 nos resultados" in capsys.readouterr().err


@pytest.mark.parametrize("antes, depois", [
    ("410 consultas): ganho comprovado. Diferença de MRR@10 de +0,080",
     "410 consultas): sem diferença provada. Diferença de MRR@10 de +0,080"),
    ("\n| `rrf` | 410 | 0,580 | 0,860 | 0,680 (0,640 a 0,720) |", ""),
    ("Hipóteses:", "Hipóteses:\n\nUm comentário à mão."),
])
def test_bloco_com_outro_texto_ou_outro_veredito_para_o_comando(projeto, capsys, antes, depois):
    preparar_bloco()
    trocar_no_leiame(antes, depois)
    assert conferir() == 1
    assert "o bloco de resultados não é o dos resultados" in capsys.readouterr().err


def test_resultados_que_mudaram_param_o_comando(projeto):
    preparar_bloco()
    resultados = exemplo()
    resultados["metodos"]["rrf"]["dispositivo"]["recall_1"]["valor"] = 0.60
    gravar_resultados(resultados)
    assert conferir() == 1


def mexer_na_origem(valor: float) -> None:
    caminho = Path("docs/figuras/origem.json")
    origem = json.loads(caminho.read_text(encoding="utf-8"))
    origem["troca"]["vetor_gemma300"]["inteiro"]["mrr_10"] = valor
    gravar(caminho, json.dumps(origem))


def test_origem_das_figuras_com_diferenca_de_ate_cinco_milesimos_passa(projeto):
    preparar_bloco()
    mexer_na_origem(0.794)
    assert conferir() == 0


def test_origem_das_figuras_de_outro_resultado_para_o_comando_e_diz_qual_numero(projeto, capsys):
    preparar_bloco()
    mexer_na_origem(0.81)
    assert conferir() == 1
    assert "troca.vetor_gemma300.inteiro.mrr_10 é 0,810 na figura e 0,790 nos resultados" in capsys.readouterr().err


def test_figuras_sem_um_metodo_dos_resultados_param_o_comando(projeto, capsys):
    preparar_bloco()
    caminho = Path("docs/figuras/origem.json")
    origem = json.loads(caminho.read_text(encoding="utf-8"))
    del origem["escada"]["fusao"]
    gravar(caminho, json.dumps(origem))
    assert conferir() == 1
    assert "escada.fusao" in capsys.readouterr().err


@pytest.mark.parametrize("conteudo", [None, "{"])
def test_bloco_sem_a_origem_das_figuras_para_o_comando(projeto, capsys, conteudo):
    preparar_bloco()
    caminho = Path("docs/figuras/origem.json")
    caminho.unlink() if conteudo is None else gravar(caminho, conteudo)
    assert conferir() == 1
    assert "origem.json" in capsys.readouterr().err


def test_leiame_sem_as_marcas_passa(projeto):
    gravar(LEIAME, "# Estudo\n\nSem bloco de resultados, com 0,999 no texto.\n")
    assert conferir() == 0


def test_frase_de_espera_passa_com_um_aviso(projeto, capsys):
    gravar(LEIAME, leiame_com(f"\n{ESPERA}\n"))
    assert conferir() == 0
    assert "frase de espera" in capsys.readouterr().err


def test_frase_de_espera_com_mais_texto_nao_passa(projeto):
    gravar(LEIAME, leiame_com(f"{ESPERA}\nA MRR@10 foi 0,9."))
    assert conferir() == 1


@pytest.mark.parametrize("texto", [
    f"# Estudo\n\n{INICIO}\n{ESPERA}\n",
    f"# Estudo\n\n{FIM}\n{ESPERA}\n{INICIO}\n",
    f"# Estudo\n\n{INICIO} {ESPERA} {FIM}\n",
    leiame_com(ESPERA) + leiame_com(ESPERA),
])
def test_marcas_fora_do_lugar_param_o_comando(projeto, capsys, texto):
    gravar(LEIAME, texto)
    assert conferir() == 1
    assert "marcas" in capsys.readouterr().err


def test_leiame_indicado_que_nao_existe_para_o_comando(projeto, capsys):
    assert conferir() == 1
    assert "README.md" in capsys.readouterr().err


@pytest.mark.parametrize("texto, figuras", [
    ("# Estudo sem marcas\n", ("escada", "troca")),
    (leiame_com(ESPERA), ()),
    (leiame_com(ESPERA), ("escada",)),
])
def test_atualizar_sem_marcas_ou_sem_figura_para_o_comando_e_nao_grava_nada(projeto, texto, figuras):
    gravar(LEIAME, texto)
    figuras_do_estudo(*figuras)
    assert atualizar() == 1
    assert LEIAME.read_text(encoding="utf-8") == texto
    assert not Path("docs/figuras").exists()


def test_sem_vetores_nos_resultados_nao_ha_figura_da_troca(projeto):
    tirar_os_numeros_do_texto()
    preparar_bloco()
    resultados = exemplo()
    resultados["metodos"] = {
        nome: medido for nome, medido in resultados["metodos"].items() if not nome.startswith("vetor_")}
    # Sem os vetores, saem as hipóteses que os comparam e o vazamento deles.
    resultados["comparacoes"] = [c for c in resultados["comparacoes"] if c["hipotese"] not in ("H2", "H3")]
    resultados["vazamento"] = [v for v in resultados["vazamento"] if not v["metodo"].startswith("vetor_")]
    resultados["nao_medidos"] += [{"o_que": o_que, "motivo": "cortado por prazo"} for o_que in ("H2", "H3")]
    gravar_resultados(resultados)
    Path("reports/figuras/troca.png").unlink()
    assert atualizar() == 0
    assert not Path("docs/figuras/troca.png").exists()
    assert json.loads(Path("docs/figuras/origem.json").read_text(encoding="utf-8"))["troca"] == {}
    assert conferir() == 0
