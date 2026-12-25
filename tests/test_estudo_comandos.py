"""Os comandos do estudo: `python -m estudo <comando>`.

Os módulos dos comandos entram postiços, para o teste valer antes e depois de cada um existir.
"""

import os
import shutil
import subprocess
import sys
import types
from pathlib import Path

import pytest

import estudo
from estudo.__main__ import main

MINIMO = Path(__file__).resolve().parent / "fixtures" / "estudo" / "minimo"
MODULOS = {
    "coletar": "coleta", "montar": "montar", "validar-dados": "dados", "vetores": "denso", "reordenar": "llm",
    "analisar": "analise", "figuras": "figuras", "site": "site"}


@pytest.fixture
def por_modulo(monkeypatch):
    """Põe um módulo postiço no lugar de `estudo.<nome>`, com a `main` dada."""
    def por(nome, funcao):
        modulo = types.ModuleType(f"estudo.{nome}")
        modulo.main = funcao
        monkeypatch.setitem(sys.modules, modulo.__name__, modulo)
    return por


@pytest.fixture
def tudo_postico(por_modulo):
    """Os três passos do `tudo`, que imprimem o próprio nome e saem com o código pedido."""
    def por(**codigos):
        for nome in ("dados", "analise", "figuras"):
            por_modulo(nome, lambda argumentos, nome=nome: print(nome, *argumentos) or codigos.get(nome, 0))
    return por


@pytest.mark.parametrize("comando, modulo", MODULOS.items())
def test_cada_comando_roda_a_main_do_seu_modulo_com_os_argumentos(por_modulo, capsys, comando, modulo):
    por_modulo(modulo, lambda argumentos: print(modulo, argumentos) or 7)
    assert main([comando, "--saida", "x"]) == 7
    assert capsys.readouterr().out == f"{modulo} ['--saida', 'x']\n"


def test_comando_que_nao_devolve_codigo_terminou_bem(por_modulo):
    por_modulo("site", lambda argumentos: None)
    assert main(["site"]) == 0


@pytest.mark.parametrize("comando, modulo", MODULOS.items())
def test_comando_sem_modulo_diz_que_nao_foi_implementado_e_sai_com_2(monkeypatch, capsys, comando, modulo):
    monkeypatch.setitem(sys.modules, f"estudo.{modulo}", None)  # o Python trata como módulo que não existe
    assert main([comando]) == 2
    assert "comando ainda não implementado" in capsys.readouterr().err


def test_dependencia_que_falta_num_modulo_que_existe_nao_se_disfarca(tmp_path, monkeypatch):
    (tmp_path / "site.py").write_text("import pacote_que_nao_existe\n", encoding="utf-8")
    monkeypatch.setattr(estudo, "__path__", [str(tmp_path)])
    monkeypatch.delitem(sys.modules, "estudo.site", raising=False)
    with pytest.raises(ModuleNotFoundError, match="pacote_que_nao_existe"):
        main(["site"])


@pytest.mark.parametrize("argumentos", [["voar"], []])
def test_comando_desconhecido_ou_ausente_lista_os_nove_e_sai_com_2(capsys, argumentos):
    assert main(argumentos) == 2
    erro = capsys.readouterr().err
    assert all(comando in erro for comando in [*MODULOS, "tudo"])


# -- tudo ----------------------------------------------------------------------------------------------------------
def test_tudo_valida_analisa_e_desenha_nessa_ordem(tudo_postico, capsys):
    tudo_postico()
    assert main(["tudo"]) == 0
    assert capsys.readouterr().out.split() == ["dados", "analise", "figuras"]


@pytest.mark.parametrize("quebra, rodaram", [("dados", ["dados"]), ("analise", ["dados", "analise"]),
                                             ("figuras", ["dados", "analise", "figuras"])])
def test_tudo_para_no_primeiro_que_falha_e_devolve_o_codigo_dele(tudo_postico, capsys, quebra, rodaram):
    tudo_postico(**{quebra: 5})
    assert main(["tudo"]) == 5
    assert capsys.readouterr().out.split() == rodaram


def test_tudo_para_no_passo_que_ainda_nao_existe(tudo_postico, monkeypatch, capsys):
    tudo_postico()
    monkeypatch.setitem(sys.modules, "estudo.analise", None)
    assert main(["tudo"]) == 2
    assert capsys.readouterr().out.split() == ["dados"]


def test_tudo_nao_aceita_argumento(tudo_postico, capsys):
    tudo_postico()
    assert main(["tudo", "--dados", "x"]) == 2
    assert capsys.readouterr().out == ""


# -- validar-dados -------------------------------------------------------------------------------------------------
def test_validar_dados_de_um_retrato_valido_sai_com_0(capsys):
    assert main(["validar-dados", "--dados", str(MINIMO)]) == 0
    assert "problema" not in capsys.readouterr().out


def test_validar_dados_imprime_um_problema_por_linha_e_sai_com_1(tmp_path, capsys):
    pasta = shutil.copytree(MINIMO, tmp_path / "publico")
    (pasta / "manifesto.json").unlink()
    (pasta / "cache").mkdir()
    (pasta / "cache" / "exigir.txt").write_text("denso_x_inteiro.csv.gz\n", encoding="utf-8")
    assert main(["validar-dados", "--dados", str(pasta)]) == 1
    linhas = capsys.readouterr().out.splitlines()
    assert len(linhas) == 2
    assert "manifesto.json" in linhas[0] and "denso_x_inteiro.csv.gz" in linhas[1]


def _python_m_estudo(*argumentos, dados, opcoes=()):
    """O comando de verdade, num processo à parte, com a saída na codificação padrão do Windows."""
    ambiente = os.environ | {"PYTHONPATH": str(Path(estudo.__file__).resolve().parents[1]), "ESTUDO_DADOS": str(dados),
                             "PYTHONIOENCODING": "cp1252", "PYTHONUTF8": "0"}
    return subprocess.run([sys.executable, *opcoes, "-m", "estudo", *argumentos], env=ambiente, capture_output=True,
                          encoding="cp1252", timeout=60)


def test_pela_linha_de_comando_vale_a_pasta_do_ambiente(tmp_path):
    assert _python_m_estudo("validar-dados", dados=MINIMO).returncode == 0
    vazia = _python_m_estudo("validar-dados", dados=tmp_path)
    assert vazia.returncode == 1 and "atos.csv" in vazia.stdout


def test_problema_com_letra_que_o_terminal_nao_tem_nao_derruba_o_comando(tmp_path):
    pasta = shutil.copytree(MINIMO, tmp_path / "publico")
    tabela = pasta / "atos.csv"
    tabela.write_bytes(tabela.read_bytes().replace(b",sem_texto,", ",\u4e2d,".encode()))
    rodada = _python_m_estudo("validar-dados", dados=pasta)
    assert rodada.returncode == 1 and "situacao" in rodada.stdout, rodada.stderr


def test_validar_dados_roda_sem_nenhum_pacote_instalado():
    # Com `-S`, o Python não enxerga os pacotes instalados: só a biblioteca padrão.
    rodada = _python_m_estudo("validar-dados", dados=MINIMO, opcoes=["-S"])
    assert rodada.returncode == 0, rodada.stderr
