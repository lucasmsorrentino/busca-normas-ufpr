"""As figuras do estudo: `python -m estudo figuras`, sobre o arquivo de resultados de exemplo (números inventados)."""

import json
import os
import struct
import subprocess
import sys
from pathlib import Path

import pytest
from matplotlib.text import Text

import estudo
from estudo import dados
from estudo import figuras as modulo
from estudo.__main__ import main
from estudo.figuras import desenhar

EXEMPLO = Path(__file__).resolve().parent / "fixtures" / "estudo" / "resultados_exemplo.json"
NOMES = ("escada", "troca", "vazamento", "cortes", "custo", "populacao")
VETORES = ("vetor_gemma300", "vetor_e5_800")


@pytest.fixture
def exemplo():
    return json.loads(EXEMPLO.read_text(encoding="utf-8"))


def sem_metodos(resultados, *metodos, motivo="cortado por prazo"):
    """O corte válido dos métodos dados: saem de onde têm número, com as hipóteses deles, e vão para `nao_medidos`."""
    copia = json.loads(json.dumps(resultados))
    cortadas = {c["hipotese"] for c in copia["comparacoes"] if {c["a"], c["b"]} & set(metodos)}
    for metodo in metodos:
        del copia["metodos"][metodo], copia["custos"]["segundos_por_consulta"][metodo]
        if metodo.startswith("llm_"):
            del copia["llm"][metodo.removeprefix("llm_")], copia["custos"]["llm"][metodo.removeprefix("llm_")]
    copia["vazamento"] = [item for item in copia["vazamento"] if item["metodo"] not in metodos]
    copia["comparacoes"] = [c for c in copia["comparacoes"] if c["hipotese"] not in cortadas]
    copia["nao_medidos"] = [{"o_que": o_que, "motivo": motivo} for o_que in (*metodos, *sorted(cortadas))]
    return copia


def so_com(resultados, metodo, *condicoes):
    """Tira dos resultados os outros métodos e as outras condições deste.

    Sem um par de métodos, não sobra comparação nem vazamento, e só as hipóteses são anotadas como não medidas.
    """
    resultados["metodos"] = {metodo: {c: resultados["metodos"][metodo][c] for c in condicoes}}
    resultados["llm"] = resultados["custos"]["llm"] = {}
    resultados["comparacoes"] = resultados["vazamento"] = []
    resultados["nao_medidos"] += [{"o_que": hipotese, "motivo": "cortado por prazo"} for hipotese in dados.HIPOTESES]


def so_no_dispositivo(resultados):
    """Tira as outras condições de todo método, com a comparação e o vazamento que falavam delas."""
    resultados["metodos"] = {m: {"dispositivo": c["dispositivo"]} for m, c in resultados["metodos"].items()}
    resultados["comparacoes"] = [c for c in resultados["comparacoes"] if c["condicao"] == "dispositivo"]
    resultados["vazamento"] = []
    resultados["nao_medidos"].append({"o_que": "H2 na condição inteiro", "motivo": "cortado por prazo"})


def gravado(pasta, resultados, nome="resultados.json"):
    arquivo = pasta / nome
    arquivo.write_text(json.dumps(resultados, ensure_ascii=False), encoding="utf-8")
    return arquivo


def figuras(pasta, resultados, nome="figuras"):
    """Roda o comando sobre os resultados dados e devolve a pasta das figuras."""
    saida = pasta / nome
    arquivo = gravado(pasta, resultados, f"{nome}.json")
    assert main(["figuras", "--resultados", str(arquivo), "--saida", str(saida)]) == 0
    return saida


def arquivos(pasta):
    return {caminho.name: caminho.read_bytes() for caminho in pasta.iterdir()}


def tamanho_do_png(caminho):
    corpo = caminho.read_bytes()
    assert corpo[:8] == b"\x89PNG\r\n\x1a\n"
    return struct.unpack(">II", corpo[16:24])


def blocos_do_png(caminho):
    corpo, posicao, blocos = caminho.read_bytes(), 8, []
    while posicao < len(corpo):
        tamanho = struct.unpack(">I", corpo[posicao:posicao + 4])[0]
        blocos.append(corpo[posicao + 4:posicao + 8])
        posicao += tamanho + 12
    return blocos


def descricao(saida, nome):
    return (saida / f"{nome}.txt").read_text(encoding="utf-8")


# -- o comando -----------------------------------------------------------------------------------------------------
def test_o_exemplo_completo_da_as_seis_figuras_em_png_com_a_descricao_ao_lado(tmp_path, exemplo, capsys):
    saida = figuras(tmp_path, exemplo)
    assert sorted(arquivos(saida)) == sorted(f"{nome}.{ext}" for nome in NOMES for ext in ("png", "txt"))
    tamanhos = {nome: tamanho_do_png(saida / f"{nome}.png") for nome in NOMES}
    assert tamanhos == {"escada": (900, 500), "troca": (900, 500), "vazamento": (900, 500), "cortes": (900, 1100),
                        "custo": (900, 500), "populacao": (900, 500)}
    assert "não gerada" not in capsys.readouterr().out


@pytest.mark.parametrize("nome", NOMES)
def test_cada_descricao_e_uma_frase_numa_linha(tmp_path, exemplo, nome):
    texto = descricao(figuras(tmp_path, exemplo), nome)
    assert texto.endswith(".\n") and texto.count("\n") == 1
    assert ". " not in texto and len(texto) > 40


def test_as_descricoes_trazem_os_numeros_dos_resultados_com_virgula(tmp_path, exemplo):
    saida = figuras(tmp_path, exemplo)
    escada = descricao(saida, "escada")
    ordem = ["Fusão aprendida 0,70", "Fusão RRF 0,68", "Reordenamento (Sonnet) (em 300 consultas) 0,66",
             "Vetor Gemma, trechos de 300 0,63", "Reordenamento (LLM local) (em 300 consultas) 0,62", "BM25 0,59",
             "Vetor E5, trechos de 800 0,57", "TF-IDF (baseline) 0,51", "ao acaso 0,004"]
    posicoes = [escada.index(trecho) for trecho in ordem]
    assert posicoes == sorted(posicoes)
    assert "Texto inteiro: Vetor Gemma, trechos de 300 0,79 e Vetor E5, trechos de 800 0,77" in descricao(saida, "troca")
    assert ("BM25: 0,83 em Texto inteiro, 0,59 em Dispositivo e 0,57 em Dispositivo sem a ementa"
            in descricao(saida, "vazamento"))
    assert "BM25 0,59 em 0,05 s" in descricao(saida, "custo")
    assert "1990: 220 atos (180 com texto, 6 sem PDF, 30 sem texto e 4 ilegíveis)" in descricao(saida, "populacao")
    cortes = descricao(saida, "cortes")
    assert all(trecho in cortes for trecho in ("conselho", "década", "verbo", "OCR", "BM25", "Fusão aprendida"))


def test_o_que_nao_foi_medido_aparece_na_descricao_da_figura_de_onde_ficou(tmp_path, exemplo):
    saida = figuras(tmp_path, exemplo)
    fora = "sem medir e fora da figura: Vetor Gemma, trechos de 300 (Dispositivo sem a ementa)"
    assert fora in descricao(saida, "troca") and fora in descricao(saida, "vazamento")
    assert "fora da figura" not in descricao(saida, "escada")
    assert "fora da figura" not in descricao(saida, "populacao")


def test_sem_nenhum_vetor_a_troca_nao_sai_e_o_comando_diz_por_que(tmp_path, exemplo, capsys):
    resultados = sem_metodos(exemplo, *VETORES)
    for item in resultados["nao_medidos"]:
        item["motivo"] = f"não há cache do {item['o_que']}"
    saida = figuras(tmp_path, resultados)
    assert sorted(caminho.stem for caminho in saida.glob("*.png")) == sorted(set(NOMES) - {"troca"})
    assert not (saida / "troca.txt").exists()
    [linha] = [linha for linha in capsys.readouterr().out.splitlines() if "não gerada" in linha]
    assert linha.startswith("troca:") and "nenhum dos dois vetores foi medido" in linha
    assert "não há cache do vetor_gemma300" in linha and "não há cache do vetor_e5_800" in linha
    escada = descricao(saida, "escada")
    assert "0,63" not in escada
    assert "fora da figura: Vetor Gemma, trechos de 300 e Vetor E5, trechos de 800" in escada


@pytest.mark.parametrize("fora, medido, rotulo, inteiro, dispositivo", [
    ("vetor_e5_800", "Vetor Gemma, trechos de 300", "Vetor E5, trechos de 800", "0,79", "0,63"),
    ("vetor_gemma300", "Vetor E5, trechos de 800", "Vetor Gemma, trechos de 300", "0,77", "0,57"),
])
def test_com_um_vetor_so_a_troca_sai_com_ele_e_diz_qual_ficou_de_fora(
        tmp_path, exemplo, fora, medido, rotulo, inteiro, dispositivo):
    saida = figuras(tmp_path, sem_metodos(exemplo, fora))
    assert (saida / "troca.png").exists()
    texto = descricao(saida, "troca")
    assert f"Texto inteiro: {medido} {inteiro}; Dispositivo: {medido} {dispositivo}" in texto
    assert f"fora da figura: {rotulo}" in texto


def test_a_figura_de_uma_rodada_anterior_que_deixou_de_ter_dado_e_apagada(tmp_path, exemplo):
    saida = figuras(tmp_path, exemplo)
    (saida / "outra.png").write_bytes(b"de outra origem")
    figuras(tmp_path, sem_metodos(exemplo, *VETORES))
    assert not (saida / "troca.png").exists() and not (saida / "troca.txt").exists()
    assert (saida / "outra.png").read_bytes() == b"de outra origem"


@pytest.mark.parametrize("nome, mudanca", [
    ("escada", lambda r: so_com(r, "acaso", "dispositivo")),
    ("vazamento", so_no_dispositivo),
    ("cortes", lambda r: r.update(cortes={"cabecalho": r["cortes"]["cabecalho"]})),  # a figura não o desenha
    ("custo", lambda r: r["custos"].update(segundos_por_consulta={})),
    ("populacao", lambda r: r["dados"].update(decada={})),
])
def test_figura_sem_dado_nenhum_nao_sai_e_as_outras_saem(tmp_path, exemplo, capsys, nome, mudanca):
    mudanca(exemplo)
    saida = figuras(tmp_path, exemplo)
    assert not (saida / f"{nome}.png").exists()
    assert (saida / "populacao.png").exists() or nome == "populacao"
    assert any(linha.startswith(f"{nome}: figura não gerada: ") for linha in capsys.readouterr().out.splitlines())


@pytest.mark.parametrize("nome, mudanca", [
    ("escada", lambda r: so_com(r, "bm25", "dispositivo")),
    ("vazamento", lambda r: so_com(r, "bm25", "inteiro", "dispositivo")),
    ("cortes", lambda r: r.update(cortes={
        "ocr": {"com": {"n": 90, "bm25": 0.48}}, "cabecalho": r["cortes"]["cabecalho"]})),
    ("custo", lambda r: r["custos"].update(segundos_por_consulta={"bm25": 0.05})),
    ("populacao", lambda r: r["dados"].update(
        decada={"1990": {"ok": 1, "sem_pdf": 0, "sem_texto": 0, "ilegivel": 0}})),
])
def test_com_um_dado_so_a_figura_sai(tmp_path, exemplo, nome, mudanca):
    mudanca(exemplo)
    assert tamanho_do_png(figuras(tmp_path, exemplo) / f"{nome}.png")


def test_o_corte_pelo_cabecalho_nao_muda_a_figura_dos_cortes(tmp_path, exemplo):
    outro = json.loads(json.dumps(exemplo))
    outro["cortes"]["cabecalho"] = {"retirado": {"n": 410, "bm25": 0.1, "rrf": 0.2, "fusao": 0.3}}
    um, dois = (arquivos(figuras(tmp_path, resultados, nome))
                for resultados, nome in ((exemplo, "um"), (outro, "dois")))
    assert um["cortes.png"] == dois["cortes.png"] and um["cortes.txt"] == dois["cortes.txt"]


def test_metodo_cortado_nao_aparece_nas_figuras_mesmo_com_numero_nos_cortes_e_no_tempo(tmp_path, exemplo):
    sem_o_numero = sem_metodos(exemplo, "rrf")
    com_o_numero = json.loads(json.dumps(sem_o_numero))
    com_o_numero["custos"]["segundos_por_consulta"]["rrf"] = 0.07
    for grupo in sem_o_numero["cortes"].values():
        for corte in grupo.values():
            del corte["rrf"]
    assert arquivos(figuras(tmp_path, com_o_numero, "com")) == arquivos(figuras(tmp_path, sem_o_numero, "sem"))


def test_condicao_em_nao_medidos_sai_da_figura_e_o_metodo_fica_nas_outras(tmp_path, exemplo):
    del exemplo["metodos"]["bm25"]["inteiro"]
    exemplo["vazamento"] = [item for item in exemplo["vazamento"] if item["metodo"] != "bm25"]
    exemplo["nao_medidos"] = [{"o_que": "bm25 na condição inteiro", "motivo": "cortado por prazo"}]
    vazamento = descricao(figuras(tmp_path, exemplo), "vazamento")
    assert "BM25: 0,59 em Dispositivo e 0,57 em Dispositivo sem a ementa" in vazamento
    assert "fora da figura: BM25 (Texto inteiro)" in vazamento


@pytest.mark.parametrize("o_que", ["bm25", "bm25 na condição inteiro"])
def test_numero_do_que_se_diz_nao_medido_da_erro_e_nao_grava_nada(tmp_path, exemplo, capsys, o_que):
    exemplo["nao_medidos"] = [{"o_que": o_que, "motivo": "cortado por prazo"}]
    arquivo = gravado(tmp_path, exemplo)
    assert main(["figuras", "--resultados", str(arquivo), "--saida", str(tmp_path / "figuras")]) == 1
    assert "nao_medidos[0]" in capsys.readouterr().err
    assert not (tmp_path / "figuras").exists()


@pytest.mark.parametrize("nome", ["cortes", "custo"])
def test_os_cortes_e_o_custo_dizem_na_nota_e_na_descricao_o_metodo_que_ficou_de_fora(exemplo, nome):
    feita = desenhar(sem_metodos(exemplo, "rrf"))[0][nome]
    assert "Fora desta figura (não medido): Fusão RRF." in textos(feita.figura)
    assert feita.descricao.endswith("fora da figura: Fusão RRF.")


def test_sem_o_braco_local_a_escada_e_o_custo_so_citam_o_braco_como_fora_da_figura(exemplo):
    cortado = sem_metodos(exemplo, "llm_local")
    assert [item["o_que"] for item in cortado["nao_medidos"]] == ["llm_local", "H6", "H7"]
    assert dados.validar_resultados(cortado) == []
    feitas = desenhar(cortado)[0]
    for nome in ("escada", "custo"):
        medidos, _, fora = feitas[nome].descricao.partition("; sem medir e fora da figura: ")
        assert "Reordenamento (Sonnet) (em 300 consultas) 0,66" in medidos
        assert "LLM local" not in medidos and "0,62" not in medidos
        assert fora == "Reordenamento (LLM local)."
    assert not [nome for nome in degraus(feitas["escada"].figura) if "LLM local" in nome]


def test_os_metodos_das_figuras_sao_os_do_estudo():
    assert sorted(modulo.METODOS) == sorted(dados.METODOS)


def test_metodo_sem_tempo_por_consulta_fica_fora_do_custo_e_a_figura_diz(exemplo):
    del exemplo["custos"]["segundos_por_consulta"]["rrf"]
    exemplo["custos"]["segundos_por_consulta"]["fusao"] = 0
    custo = desenhar(exemplo)[0]["custo"]
    assert "sem tempo por consulta e fora da figura: Fusão RRF e Fusão aprendida" in custo.descricao
    assert "Fora desta figura (sem tempo por consulta): Fusão RRF e Fusão aprendida." in textos(custo.figura)
    assert len(custo.figura.axes[0].lines) == 6


def test_a_legenda_desenhada_na_figura_diz_o_que_ficou_de_fora(tmp_path, exemplo):
    # Os mesmos números: só a lista do que não foi medido muda, e a imagem tem de mudar com ela.
    com = figuras(tmp_path, exemplo, "com")
    exemplo["nao_medidos"] = []
    sem = figuras(tmp_path, exemplo, "sem")
    mudaram = {nome for nome in NOMES if (com / f"{nome}.png").read_bytes() != (sem / f"{nome}.png").read_bytes()}
    assert mudaram == {"troca", "vazamento"}


@pytest.mark.parametrize("conteudo, pedaco", [
    (None, "não há o arquivo"),
    ("{isto não é json", "não se lê"),
    ("[1, 2]", "não é um objeto"),
    ('{"proveniencia": {}}', "falta a chave metodos"),
])
def test_arquivo_de_resultados_invalido_da_erro_claro_e_nao_grava_nada(tmp_path, capsys, conteudo, pedaco):
    arquivo = tmp_path / "resultados.json"
    if conteudo is not None:
        arquivo.write_text(conteudo, encoding="utf-8")
    assert main(["figuras", "--resultados", str(arquivo), "--saida", str(tmp_path / "figuras")]) == 1
    assert pedaco in capsys.readouterr().err
    assert not (tmp_path / "figuras").exists()


@pytest.mark.parametrize("estraga", [
    lambda r: r["metodos"]["bm25"]["dispositivo"].pop("mrr_10"),
    lambda r: r["metodos"]["bm25"]["dispositivo"]["mrr_10"].update(valor="alto"),
    lambda r: r["metodos"]["bm25"]["dispositivo"]["mrr_10"].update(valor=1.2),
    lambda r: r["metodos"]["bm25"]["dispositivo"]["mrr_10"].update(intervalo=[-0.1, 0.5]),
    lambda r: r["metodos"]["bm25"]["dispositivo"]["mrr_10"].update(intervalo=[0.6, 0.4]),
    lambda r: r["metodos"]["bm25"]["dispositivo"]["mrr_10"].update(valor=float("nan")),
    lambda r: r["cortes"]["conselho"]["CEPE"].update(bm25=None),
    lambda r: r["custos"]["segundos_por_consulta"].update(bm25="rápido"),
    lambda r: r["dados"]["decada"]["1990"].update(ok="muitos"),
    lambda r: r.update(nao_medidos=["rrf"]),
])
def test_numero_fora_do_formato_da_erro_claro_e_nao_grava_nada(tmp_path, exemplo, capsys, estraga):
    estraga(exemplo)
    arquivo = gravado(tmp_path, exemplo)
    assert main(["figuras", "--resultados", str(arquivo), "--saida", str(tmp_path / "figuras")]) == 1
    assert "figuras: resultados inválidos" in capsys.readouterr().err
    assert not (tmp_path / "figuras").exists()


# -- num processo à parte ------------------------------------------------------------------------------------------
def _python_m_estudo(pasta, *argumentos, **ambiente):
    ambiente = os.environ | {"PYTHONPATH": str(Path(estudo.__file__).resolve().parents[1]),
                             "PYTHONIOENCODING": "utf-8"} | ambiente
    return subprocess.run([sys.executable, "-m", "estudo", "figuras", *argumentos], cwd=pasta, env=ambiente,
                          capture_output=True, encoding="utf-8", timeout=120)


def test_sem_opcoes_le_de_reports_e_grava_em_reports_figuras(tmp_path, exemplo):
    (tmp_path / "reports").mkdir()
    gravado(tmp_path / "reports", exemplo)
    rodada = _python_m_estudo(tmp_path)
    assert rodada.returncode == 0, rodada.stderr
    assert sorted(c.stem for c in (tmp_path / "reports" / "figuras").glob("*.png")) == sorted(NOMES)


def test_mesmos_resultados_dao_os_mesmos_bytes_seja_qual_for_a_configuracao_do_matplotlib(tmp_path, exemplo):
    primeira, segunda = tmp_path / "primeira", tmp_path / "segunda"
    primeira.mkdir()
    segunda.mkdir()
    gravado(primeira, exemplo)
    # A segunda rodada traz as chaves noutra ordem, outra fonte e outro tamanho pedidos pelo usuário, e outro backend.
    (segunda / "resultados.json").write_text(json.dumps(exemplo, sort_keys=True), encoding="utf-8")
    (segunda / "matplotlibrc").write_text(
        "font.family: monospace\nfont.size: 30\nsavefig.dpi: 300\nsavefig.bbox: tight\nfigure.dpi: 50\n"
        "axes.facecolor: black\n", encoding="utf-8")
    opcoes = ["--resultados", "resultados.json", "--saida", "figuras"]
    for pasta, ambiente in ((primeira, {}), (segunda, {"MPLBACKEND": "svg"})):
        rodada = _python_m_estudo(pasta, *opcoes, **ambiente)
        assert rodada.returncode == 0, rodada.stderr
    assert arquivos(primeira / "figuras") == arquivos(segunda / "figuras")


def test_o_png_nao_leva_data_nem_outro_texto_dentro(tmp_path, exemplo):
    saida = figuras(tmp_path, exemplo)
    for nome in NOMES:
        assert not {b"tEXt", b"zTXt", b"iTXt", b"tIME"} & set(blocos_do_png(saida / f"{nome}.png"))


# -- o que se lê em cada figura ------------------------------------------------------------------------------------
def textos(figura):
    """Tudo o que está escrito na figura desenhada."""
    figura.canvas.draw()
    return [" ".join(t.get_text().split()) for t in figura.findobj(Text) if t.get_text().strip()]


def figura_de(resultados, nome):
    figura = desenhar(resultados)[0][nome].figura
    figura.canvas.draw()
    return figura


def degraus(figura):
    """As barras da escada pelo nome do método, do degrau de baixo para o de cima."""
    [eixo] = figura.axes
    nomes = [" ".join(t.get_text().split()) for t in eixo.get_yticklabels()]
    barras = sorted(eixo.patches, key=lambda barra: barra.get_y())
    return {nomes[round(barra.get_y() + barra.get_height() / 2)]: barra for barra in barras}


def test_a_escada_sobe_do_pior_para_o_melhor_com_o_numero_e_o_intervalo_de_cada_um(exemplo):
    figura = figura_de(exemplo, "escada")
    barras = degraus(figura)
    assert {nome: barra.get_width() for nome, barra in barras.items()} == {
        "TF-IDF (baseline)": 0.51, "Vetor E5, trechos de 800": 0.57, "BM25": 0.59,
        "Reordenamento (LLM local) (em 300 consultas)": 0.62, "Vetor Gemma, trechos de 300": 0.63,
        "Reordenamento (Sonnet) (em 300 consultas)": 0.66, "Fusão RRF": 0.68, "Fusão aprendida": 0.70}
    assert list(barras) == sorted(barras, key=lambda nome: barras[nome].get_width())
    intervalos = sorted((float(s[0][0]), float(s[1][0])) for c in figura.axes[0].collections for s in c.get_segments())
    assert intervalos == [(0.47, 0.55), (0.53, 0.61), (0.55, 0.63), (0.57, 0.67), (0.59, 0.67), (0.61, 0.71),
                          (0.64, 0.72), (0.66, 0.74)]
    escrito = textos(figura)
    assert {"0,51", "0,57", "0,59", "0,62", "0,63", "0,66", "0,68", "0,70"} <= set(escrito)


def test_o_intervalo_e_o_numero_de_cada_degrau_sao_os_do_proprio_metodo(exemplo):
    figura = figura_de(exemplo, "escada")
    nomes = {round(barra.get_y() + barra.get_height() / 2): nome for nome, barra in degraus(figura).items()}
    [eixo] = figura.axes
    intervalos = {nomes[round(float(s[0][1]))]: (float(s[0][0]), float(s[1][0]))
                  for colecao in eixo.collections for s in colecao.get_segments()}
    numeros = {nomes[round(texto.xy[1])]: texto.get_text() for texto in eixo.texts}
    assert intervalos == {
        "TF-IDF (baseline)": (0.47, 0.55), "Vetor E5, trechos de 800": (0.53, 0.61), "BM25": (0.55, 0.63),
        "Reordenamento (LLM local) (em 300 consultas)": (0.57, 0.67), "Vetor Gemma, trechos de 300": (0.59, 0.67),
        "Reordenamento (Sonnet) (em 300 consultas)": (0.61, 0.71),
        "Fusão RRF": (0.64, 0.72), "Fusão aprendida": (0.66, 0.74)}
    assert numeros == {
        "TF-IDF (baseline)": "0,51", "Vetor E5, trechos de 800": "0,57", "BM25": "0,59",
        "Reordenamento (LLM local) (em 300 consultas)": "0,62", "Vetor Gemma, trechos de 300": "0,63",
        "Reordenamento (Sonnet) (em 300 consultas)": "0,66",
        "Fusão RRF": "0,68", "Fusão aprendida": "0,70"}


def test_o_tfidf_se_distingue_como_baseline_e_o_acaso_e_uma_linha(exemplo):
    figura = figura_de(exemplo, "escada")
    barras = degraus(figura)
    aparencia = {nome: (barra.get_facecolor(), barra.get_hatch()) for nome, barra in barras.items()}
    baseline = aparencia.pop("TF-IDF (baseline)")
    assert len(set(aparencia.values())) == 1 and baseline not in aparencia.values()
    [linha] = [li for li in figura.axes[0].lines if li.get_label() == "Ao acaso (0,004)"]
    assert list(linha.get_xdata()) == [0.004, 0.004]
    assert "Ao acaso (0,004)" in textos(figura)


@pytest.mark.parametrize("nome, qual", [("escada", "x"), ("troca", "y"), ("vazamento", "y"), ("cortes", "x"),
                                        ("custo", "y")])
def test_o_eixo_da_metrica_vai_de_0_a_1_com_virgula(exemplo, nome, qual):
    for eixo in figura_de(exemplo, nome).axes:
        limites = eixo.get_xlim() if qual == "x" else eixo.get_ylim()
        marcas = [t.get_text() for t in (eixo.get_xticklabels() if qual == "x" else eixo.get_yticklabels())]
        assert limites == (0, 1)
        assert "0,2" in marcas and not [marca for marca in marcas if "." in marca]


@pytest.mark.parametrize("nome, rotulos", [
    ("escada", ["MRR@10 no dispositivo, com intervalo de 95%"]),
    ("troca", ["MRR@10", "Texto inteiro", "Dispositivo", "Vetor E5, trechos de 800"]),
    ("vazamento", ["MRR@10", "Dispositivo sem a ementa", "TF-IDF (baseline)"]),
    ("cortes", ["MRR@10", "Por conselho", "Por década", "Pelo primeiro verbo da ementa", "Com e sem OCR"]),
    ("custo", ["MRR@10 no dispositivo", "Segundos por consulta (escala logarítmica)"]),
    ("populacao", ["Atos", "Década de publicação", "com texto", "sem PDF", "sem texto", "ilegíveis"]),
])
def test_os_rotulos_sao_em_portugues_com_acento(exemplo, nome, rotulos):
    assert set(rotulos) <= set(textos(figura_de(exemplo, nome)))


def test_o_custo_cruza_o_acerto_com_o_tempo_em_escala_logaritmica(exemplo):
    figura = figura_de(exemplo, "custo")
    [eixo] = figura.axes
    assert eixo.get_xscale() == "log"
    pontos = {li.get_label(): (float(li.get_xdata()[0]), float(li.get_ydata()[0])) for li in eixo.lines}
    assert pontos["BM25"] == (0.05, 0.59) and pontos["TF-IDF (baseline)"] == (0.002, 0.51)
    assert len(pontos) == 8 and "Ao acaso" not in pontos
    marcas = [t.get_text() for t in eixo.get_xticklabels()]
    assert "0,01" in marcas and "1" in marcas


def nomes_das_cores(figura):
    """A cor de cada amostra da legenda desenhada e o nome escrito ao lado dela."""
    [legenda] = figura.legends
    return {amostra.get_color(): texto.get_text()
            for amostra, texto in zip(legenda.legend_handles, legenda.get_texts())}


def test_cada_ponto_do_custo_e_o_do_metodo_que_a_legenda_diz(exemplo):
    figura = figura_de(exemplo, "custo")
    nomes = nomes_das_cores(figura)
    pontos = {nomes[li.get_color()]: (float(li.get_xdata()[0]), float(li.get_ydata()[0]))
              for li in figura.axes[0].lines}
    assert pontos == {
        "TF-IDF (baseline)": (0.002, 0.51), "BM25": (0.05, 0.59), "Vetor Gemma, trechos de 300": (0.02, 0.63),
        "Vetor E5, trechos de 800": (0.06, 0.57), "Fusão RRF": (0.07, 0.68), "Fusão aprendida": (0.08, 0.70),
        "Reordenamento (Sonnet) (em 300 consultas)": (3.5, 0.66),
        "Reordenamento (LLM local) (em 300 consultas)": (6.0, 0.62)}


def test_os_cortes_trazem_cada_valor_com_o_numero_de_consultas_e_os_outros_verbos_no_fim(exemplo):
    figura = figura_de(exemplo, "cortes")
    linhas = {eixo.get_title(loc="left"): [t.get_text() for t in eixo.get_yticklabels()] for eixo in figura.axes}
    assert linhas["Por conselho"] == ["CEPE (n = 210)", "COPLAD (n = 120)", "COUN (n = 80)"]
    assert linhas["Pelo primeiro verbo da ementa"] == ["aprova (n = 160)", "altera (n = 100)", "outros (n = 150)"]
    assert linhas["Com e sem OCR"] == ["com OCR (n = 90)", "sem OCR (n = 320)"]
    conselho = {li.get_label(): [float(x) for x in li.get_xdata()] for li in figura.axes[0].lines}
    assert conselho == {"BM25": [0.60, 0.58, 0.58], "Fusão RRF": [0.69, 0.67, 0.67],
                        "Fusão aprendida": [0.71, 0.69, 0.69]}


def test_cada_ponto_dos_cortes_e_o_do_metodo_e_da_linha_dele_em_todo_grupo(exemplo):
    figura = figura_de(exemplo, "cortes")
    nomes = nomes_das_cores(figura)
    lidos = {}
    for eixo in figura.axes:
        linhas = [t.get_text().split(" (")[0] for t in eixo.get_yticklabels()]
        lidos[eixo.get_title(loc="left")] = {
            nomes[li.get_color()]: {linhas[round(float(y))]: float(x) for x, y in zip(li.get_xdata(), li.get_ydata())}
            for li in eixo.lines}

    def grupo(bm25, rrf, fusao, linhas):
        return {metodo: dict(zip(linhas, valores))
                for metodo, valores in (("BM25", bm25), ("Fusão RRF", rrf), ("Fusão aprendida", fusao))}

    assert lidos == {
        "Por conselho": grupo([0.60, 0.58, 0.58], [0.69, 0.67, 0.67], [0.71, 0.69, 0.69], ["CEPE", "COPLAD", "COUN"]),
        "Por década": grupo([0.50, 0.57, 0.63, 0.64], [0.58, 0.66, 0.72, 0.73], [0.60, 0.68, 0.74, 0.75],
                            ["1990", "2000", "2010", "2020"]),
        "Pelo primeiro verbo da ementa": grupo([0.62, 0.52, 0.60], [0.70, 0.61, 0.70], [0.72, 0.63, 0.72],
                                               ["aprova", "altera", "outros"]),
        "Com e sem OCR": grupo([0.48, 0.62], [0.57, 0.71], [0.59, 0.73], ["com OCR", "sem OCR"])}


def test_a_populacao_empilha_os_atos_de_cada_decada_por_situacao(exemplo):
    [eixo] = figura_de(exemplo, "populacao").axes
    assert [t.get_text() for t in eixo.get_xticklabels()] == ["1990", "2000", "2010", "2020"]
    topos = [max(b.get_y() + b.get_height() for b in eixo.patches if round(b.get_x() + b.get_width() / 2) == i)
             for i in range(4)]
    assert topos == [220, 280, 300, 200]


def test_chave_a_mais_numa_decada_nao_muda_a_populacao(exemplo):
    antes = desenhar(exemplo)[0]["populacao"].descricao
    exemplo["dados"]["decada"]["1990"]["observacao"] = "texto solto"
    assert desenhar(exemplo)[0]["populacao"].descricao == antes


def barras_por_legenda(figura):
    """De cada nome da legenda, a altura das barras da cor dele em cada grupo do eixo, como se lê na figura."""
    [legenda] = figura.legends
    [eixo] = figura.axes
    grupos = [" ".join(t.get_text().split()) for t in eixo.get_xticklabels()]
    return {texto.get_text(): {grupos[round(barra.get_x() + barra.get_width() / 2)]: barra.get_height()
                               for barra in eixo.patches if barra.get_facecolor() == amostra.get_facecolor()}
            for amostra, texto in zip(legenda.legend_handles, legenda.get_texts())}


def test_cada_barra_da_troca_tem_o_valor_do_seu_vetor_na_sua_condicao(exemplo):
    assert barras_por_legenda(figura_de(exemplo, "troca")) == {
        "Vetor Gemma, trechos de 300": {"Texto inteiro": 0.79, "Dispositivo": 0.63},
        "Vetor E5, trechos de 800": {"Texto inteiro": 0.77, "Dispositivo": 0.57}}


def test_cada_barra_do_vazamento_tem_o_valor_do_seu_metodo_na_sua_condicao(exemplo):
    tfidf, gemma, e5 = "TF-IDF (baseline)", "Vetor Gemma, trechos de 300", "Vetor E5, trechos de 800"
    assert barras_por_legenda(figura_de(exemplo, "vazamento")) == {
        "Texto inteiro": {tfidf: 0.78, "BM25": 0.83, gemma: 0.79, e5: 0.77},
        "Dispositivo": {tfidf: 0.51, "BM25": 0.59, gemma: 0.63, e5: 0.57},
        "Dispositivo sem a ementa": {tfidf: 0.49, "BM25": 0.57}}


def test_cada_pedaco_da_populacao_tem_os_atos_da_situacao_que_a_legenda_diz(exemplo):
    assert barras_por_legenda(figura_de(exemplo, "populacao")) == {
        "com texto": {"1990": 180, "2000": 260, "2010": 300, "2020": 200},
        "sem PDF": {"1990": 6, "2000": 4, "2010": 0, "2020": 0},
        "sem texto": {"1990": 30, "2000": 10, "2010": 0, "2020": 0},
        "ilegíveis": {"1990": 4, "2000": 6, "2010": 0, "2020": 0}}


def test_a_legenda_da_figura_diz_o_que_ficou_de_fora(exemplo):
    nota = "Fora desta figura (não medido): Vetor Gemma, trechos de 300 (Dispositivo sem a ementa) e "
    nota += "Vetor E5, trechos de 800 (Dispositivo sem a ementa)."
    assert nota in textos(figura_de(exemplo, "troca"))
    assert not [t for t in textos(figura_de(exemplo, "escada")) if "Fora desta figura" in t]


def test_texto_livre_dos_resultados_nao_vai_para_a_figura_nem_para_a_descricao(exemplo):
    solto = "Resolução 1/99: designa Fulano de Tal"
    exemplo["proveniencia"]["observacao"] = solto
    exemplo["dados"]["exemplo_de_ato"] = solto
    exemplo["llm"]["sonnet"]["modelo"] = solto
    feitas, fora = desenhar(sem_metodos(exemplo, "rrf", motivo=solto))
    assert len(feitas) == 6 and not fora
    for feita in feitas.values():
        assert "Fulano" not in " ".join([feita.descricao, *textos(feita.figura)])


@pytest.mark.parametrize("tempos, marcas", [
    ((0.05, 0.06), ["0,01", "0,1"]),
    ((0.02, 0.02), ["0,01", "0,1"]),
    ((0.001, 3.0), ["0,001", "0,01", "0,1", "1", "10"]),
])
def test_o_eixo_do_tempo_marca_as_potencias_de_dez_que_cercam_os_tempos(exemplo, tempos, marcas):
    exemplo["custos"]["segundos_por_consulta"] = {"bm25": tempos[0], "rrf": tempos[1]}
    [eixo] = figura_de(exemplo, "custo").axes
    inicio, fim = eixo.get_xlim()
    visiveis = [t.get_text() for t in eixo.get_xticklabels(which="both")
                if t.get_text() and inicio <= t.get_position()[0] <= fim]
    assert visiveis == marcas
    assert inicio < min(tempos) and max(tempos) < fim
