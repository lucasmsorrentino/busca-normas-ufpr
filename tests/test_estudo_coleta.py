"""Coleta da listagem de resoluções da SOC e dos PDFs.

A SOC é fronteira: a listagem são duas páginas escritas à mão em `tests/fixtures/estudo/coleta/`, com cinco atos, e os
PDFs são bytes inventados. O relógio e a pausa também são postiços. Nenhum teste acessa a rede.
"""

import hashlib
import io
import json
import os
import shutil
import subprocess
import sys
from datetime import UTC, datetime, timedelta
from email.message import Message
from http.client import IncompleteRead
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import HTTPSHandler
from urllib.response import addinfourl

import pytest

from api.pendentes import FormatoInesperado
from estudo import coleta

FIXTURES = Path(__file__).parent / "fixtures" / "estudo" / "coleta"
PACOTES = Path(coleta.__file__).resolve().parents[1]
PAGINA_1 = "https://soc.ufpr.br/?s=&post_type=resolucoes&orderby=date&order=desc"
PAGINA_2 = "https://soc.ufpr.br/page/2/?s=&post_type=resolucoes&orderby=date&order=desc"
ENVIOS = "https://soc.ufpr.br/wp-content/uploads"
CEPE_30 = f"{ENVIOS}/2026/12/cepe-30.pdf"
DE_FORA = "https://exemplo.org/coun-29.pdf"
COPLAD_28 = f"{ENVIOS}/2026/12/coplad-28.pdf"
CONCUR_27 = f"{ENVIOS}/2026/12/concur-27.pdf"
CEPE_26 = f"{ENVIOS}/2026/11/cepe-26.pdf"

ITENS = [
    {"titulo": "Resolução nº 30/26-CEPE", "data_publicacao": "2026-12-23", "url_pdf": CEPE_30,
     "ementa": "Aprova o calendário acadêmico de 2027.", "pagina_da_listagem": 1},
    {"titulo": "Resolução nº 29/26-COUN", "data_publicacao": "2026-12-18", "url_pdf": DE_FORA,
     "ementa": "Cria o Programa de Apoio à Permanência.", "pagina_da_listagem": 1},
    {"titulo": "Resolução nº 28/26-COPLAD", "data_publicacao": "2026-12-15", "url_pdf": COPLAD_28,
     "ementa": "Fixa as diárias para viagens de estudo.", "pagina_da_listagem": 1},
    {"titulo": "Resolução nº 27/26-CONCUR", "data_publicacao": "2026-12-02", "url_pdf": CONCUR_27,
     "ementa": "Homologa o relatório anual de gestão.", "pagina_da_listagem": 2},
    {"titulo": "Resolução nº 26/26-CEPE", "data_publicacao": "2026-11-30", "url_pdf": CEPE_26,
     "ementa": "Altera o regulamento do estágio obrigatório.", "pagina_da_listagem": 2},
]


def pagina(numero: int) -> bytes:
    return (FIXTURES / f"pagina_{numero}.html").read_bytes()


def pdf(url: str) -> bytes:
    return b"%PDF-1.7\n" + url.encode() + b"\n%%EOF\n"


def nome_do_pdf(url: str) -> str:
    return hashlib.sha1(url.encode()).hexdigest() + ".pdf"


class Relogio:
    """Os segundos só passam quando alguém pausa ou quando um pedido demora."""

    def __init__(self):
        self.segundos = 100.0

    def __call__(self) -> float:
        return self.segundos

    def dormir(self, segundos: float) -> None:
        self.segundos += segundos

    def agora(self) -> datetime:
        return datetime(2026, 12, 24, 3, 0, tzinfo=UTC) + timedelta(seconds=self.segundos - 100.0)


class Soc:
    """O site de mentira. `respostas` troca o que sai de um endereço: bytes, ou a exceção que ele levanta.

    Uma lista dá uma resposta a cada pedido, na ordem.
    """

    def __init__(self, respostas=None, relogio=None, demora=0.0):
        self.respostas = {PAGINA_1: pagina(1), PAGINA_2: pagina(2),
                          **{url: pdf(url) for url in (CEPE_30, DE_FORA, COPLAD_28, CONCUR_27, CEPE_26)},
                          **(respostas or {})}
        self.relogio, self.demora = relogio, demora
        self.pedidos = []  # (endereço, começo, fim)

    def __call__(self, url: str) -> bytes:
        inicio = self.relogio.segundos if self.relogio else 0.0  # olhar o relógio daqui não gasta tempo
        if self.relogio:
            self.relogio.dormir(self.demora)
        self.pedidos.append((url, inicio, self.relogio.segundos if self.relogio else 0.0))
        resposta = self.respostas[url]
        if isinstance(resposta, list):
            resposta = resposta.pop(0)
        if isinstance(resposta, BaseException):
            raise resposta
        return resposta

    @property
    def enderecos(self):
        return [url for url, _, _ in self.pedidos]


def coletar(saida, soc=None, relogio=None, **opcoes):
    relogio = relogio or Relogio()
    return coleta.coletar(saida, baixar=soc or Soc(), dormir=relogio.dormir, relogio=relogio, agora=relogio.agora,
                          **opcoes)


def itens(saida):
    return [json.loads(linha) for linha in (saida / "itens.jsonl").read_text(encoding="utf-8").splitlines()]


def resumo(saida):
    return json.loads((saida / "coleta.json").read_text(encoding="utf-8"))


def pdfs(saida):
    pasta = saida / "pdf"
    return {arquivo.name: arquivo.read_bytes() for arquivo in pasta.iterdir()} if pasta.exists() else {}


def test_grava_um_item_por_ato_da_primeira_a_ultima_pagina(tmp_path):
    coletar(tmp_path)
    assert itens(tmp_path) == ITENS


def test_grava_cada_pdf_da_soc_com_o_sha1_do_endereco(tmp_path):
    coletar(tmp_path)
    assert pdfs(tmp_path) == {nome_do_pdf(url): pdf(url) for url in (CEPE_30, COPLAD_28, CONCUR_27, CEPE_26)}


def test_coleta_json_conta_o_que_foi_feito(tmp_path):
    relogio = Relogio()
    devolvido = coletar(tmp_path, Soc(relogio=relogio, demora=2.0), relogio=relogio)
    dados = resumo(tmp_path)
    assert dados == devolvido
    # 6 pedidos de 2 s (2 páginas e 4 PDFs) e 5 pausas de 1 s
    assert dados == {
        "comeco": "2026-12-24T03:00:00+00:00",
        "fim": "2026-12-24T03:00:17+00:00",
        "total_de_paginas": 2,
        "paginas_lidas": 2,
        "itens": 5,
        "pdfs_baixados": 4,
        "sha256_dos_pdfs": {url: hashlib.sha256(pdf(url)).hexdigest()
                            for url in (CEPE_30, COPLAD_28, CONCUR_27, CEPE_26)},
        "falhas": [{"url": DE_FORA, "motivo": "fora de https://soc.ufpr.br/: não foi pedido"}],
        "pdfs_sem_fim": [],
        "user_agent": coleta.USER_AGENT,
    }


@pytest.mark.parametrize("url", [
    "http://soc.ufpr.br/wp-content/uploads/a.pdf",
    "https://soc.ufpr.br.exemplo.org/a.pdf",
    "https://soc.ufpr.br" "@exemplo.org/a.pdf",  # o que vem antes da arroba é usuário, não o servidor
])
def test_endereco_parecido_com_o_da_soc_nao_e_seguido(tmp_path, url):
    soc = Soc({PAGINA_1: pagina(1).replace(DE_FORA.encode(), url.encode()), url: pdf(url)})
    dados = coletar(tmp_path, soc)
    assert nome_do_pdf(url) not in pdfs(tmp_path)
    assert [falha["url"] for falha in dados["falhas"]] == [url]
    assert url not in soc.enderecos


@pytest.mark.parametrize("demora", [0.0, 0.4, 3.0])
def test_passa_ao_menos_um_segundo_entre_um_pedido_e_o_seguinte(tmp_path, demora):
    relogio = Relogio()
    soc = Soc(relogio=relogio, demora=demora)
    coletar(tmp_path, soc, relogio=relogio)
    intervalos = [seguinte[1] - anterior[2] for anterior, seguinte in zip(soc.pedidos, soc.pedidos[1:])]
    assert len(intervalos) == 5
    assert min(intervalos) >= 1.0 - 1e-9
    assert max(intervalos) <= 1.0 + 1e-9  # nem espera além do preciso


def test_o_intervalo_vale_tambem_depois_de_um_pedido_que_falha(tmp_path):
    relogio = Relogio()
    soc = Soc({COPLAD_28: TimeoutError("timed out")}, relogio=relogio, demora=3.0)
    coletar(tmp_path, soc, relogio=relogio)
    intervalos = [seguinte[1] - anterior[2] for anterior, seguinte in zip(soc.pedidos, soc.pedidos[1:])]
    assert len(intervalos) == 5
    assert min(intervalos) >= 1.0 - 1e-9


class RelogioQueAnda(Relogio):
    """O tempo também passa a cada leitura, como passa enquanto a coleta lê uma página e grava um arquivo."""

    def __init__(self, passo: float):
        super().__init__()
        self.passo = passo

    def __call__(self) -> float:
        agora = self.segundos
        self.segundos += self.passo
        return agora


def test_o_intervalo_vale_quando_parte_do_segundo_ja_passou(tmp_path):
    # menos de meio segundo por leitura: sem a pausa, o intervalo fica abaixo de 1 s
    relogio = RelogioQueAnda(0.49)
    soc = Soc(relogio=relogio)
    coletar(tmp_path, soc, relogio=relogio)
    intervalos = [seguinte[1] - anterior[2] for anterior, seguinte in zip(soc.pedidos, soc.pedidos[1:])]
    assert len(intervalos) == 5
    assert min(intervalos) >= 1.0 - 1e-9


@pytest.mark.parametrize("resposta, motivo", [
    (TimeoutError("timed out"), "TimeoutError: timed out"),
    (HTTPError(COPLAD_28, 404, "Not Found", Message(), None), "HTTPError: HTTP Error 404: Not Found"),
    (b"<!doctype html><title>manutencao</title>", "a resposta não é um PDF"),
])
def test_pdf_que_falha_entra_nas_falhas_e_nao_impede_os_seguintes(tmp_path, resposta, motivo):
    dados = coletar(tmp_path, Soc({COPLAD_28: resposta}))
    assert set(pdfs(tmp_path)) == {nome_do_pdf(url) for url in (CEPE_30, CONCUR_27, CEPE_26)}
    assert dados["pdfs_baixados"] == 3
    assert {"url": COPLAD_28, "motivo": motivo} in dados["falhas"]
    assert len(dados["falhas"]) == 2  # o que falhou e o de outro site
    assert itens(tmp_path) == ITENS


@pytest.mark.parametrize("quebrada", [PAGINA_1, PAGINA_2])
def test_listagem_em_formato_inesperado_derruba_com_a_mensagem_do_leitor(tmp_path, quebrada):
    with pytest.raises(FormatoInesperado, match="sem resoluções e sem a marca de busca vazia"):
        coletar(tmp_path, Soc({quebrada: b"<html><body><p>tema novo</p></body></html>"}))


def test_pagina_do_meio_sem_resolucoes_derruba(tmp_path):
    vazia = b'<body class="search search-no-results"><p>Nada</p></body>'
    with pytest.raises(FormatoInesperado, match="página 2 da listagem"):
        coletar(tmp_path, Soc({PAGINA_2: vazia}))


def test_total_de_paginas_absurdo_derruba(tmp_path):
    with pytest.raises(FormatoInesperado, match="total de páginas"):
        coletar(tmp_path, Soc({PAGINA_1: pagina(1).replace(b"de 2</span>", b"de 9999</span>")}))


def test_retomada_depois_de_queda_na_listagem_nao_pede_a_pagina_ja_lida(tmp_path):
    relogio = Relogio()
    with pytest.raises(URLError):
        coletar(tmp_path, Soc({PAGINA_2: URLError("caiu")}), relogio=relogio)
    caida = resumo(tmp_path)
    assert caida["fim"] is None
    assert (caida["paginas_lidas"], caida["itens"]) == (1, 3)
    assert caida["falhas"] == [{"url": PAGINA_2, "motivo": "URLError: <urlopen error caiu>"}]

    relogio.dormir(3600.0)
    soc = Soc({PAGINA_1: b"<html>nao era para pedir de novo</html>"})
    dados = coletar(tmp_path, soc, relogio=relogio)
    assert itens(tmp_path) == ITENS
    assert soc.enderecos == [PAGINA_2, CEPE_30, COPLAD_28, CONCUR_27, CEPE_26]
    assert dados["comeco"] == caida["comeco"]  # a coleta é a mesma: vale o primeiro começo
    assert dados["fim"] > dados["comeco"]


@pytest.mark.parametrize("corpo", [
    b"<html><body><p>site em manuten\xc3\xa7\xc3\xa3o</p></body></html>",
    b'<body class="search search-no-results"><p>Nada</p></body>',
])
def test_retomada_depois_de_pagina_quebrada_completa_com_o_site_de_volta(tmp_path, corpo):
    with pytest.raises(FormatoInesperado):
        coletar(tmp_path, Soc({PAGINA_2: corpo}))
    dados = coletar(tmp_path)
    assert itens(tmp_path) == ITENS
    assert (dados["paginas_lidas"], dados["itens"]) == (2, 5)
    assert dados["fim"] is not None


def test_retomada_depois_de_queda_nos_pdfs_nao_pede_o_pdf_ja_gravado(tmp_path):
    with pytest.raises(KeyboardInterrupt):
        coletar(tmp_path, Soc({CONCUR_27: KeyboardInterrupt()}))
    antes = pdfs(tmp_path)
    assert set(antes) == {nome_do_pdf(CEPE_30), nome_do_pdf(COPLAD_28)}

    trocado = b"%PDF-1.7 outro conteudo"
    soc = Soc({CEPE_30: trocado, COPLAD_28: trocado})
    dados = coletar(tmp_path, soc)
    assert soc.enderecos == [CONCUR_27, CEPE_26]
    assert pdfs(tmp_path) == {nome_do_pdf(url): pdf(url) for url in (CEPE_30, COPLAD_28, CONCUR_27, CEPE_26)}
    assert dados["pdfs_baixados"] == 4
    assert dados["sha256_dos_pdfs"][CEPE_30] == hashlib.sha256(pdf(CEPE_30)).hexdigest()


def test_rodar_duas_vezes_da_o_mesmo_itens_jsonl(tmp_path):
    coletar(tmp_path)
    primeira = (tmp_path / "itens.jsonl").read_bytes()
    outra = Soc({PAGINA_1: pagina(2), PAGINA_2: pagina(1)})
    coletar(tmp_path, outra)
    assert (tmp_path / "itens.jsonl").read_bytes() == primeira
    assert outra.enderecos == []


def test_pdf_que_falhou_e_pedido_de_novo_e_sai_das_falhas(tmp_path):
    coletar(tmp_path, Soc({COPLAD_28: TimeoutError("timed out")}))
    dados = coletar(tmp_path)
    assert nome_do_pdf(COPLAD_28) in pdfs(tmp_path)
    assert [falha["url"] for falha in dados["falhas"]] == [DE_FORA]


def test_ato_que_mudou_de_pagina_entre_duas_rodadas_entra_uma_vez(tmp_path):
    with pytest.raises(URLError):
        coletar(tmp_path, Soc({PAGINA_2: URLError("caiu")}))
    # saiu um ato novo na SOC: o último da página 1 passou para o começo da página 2
    repetido = pagina(1).decode().split('<div class="titulo">')[3].split('<div class="wp-pagenavi">')[0]
    empurrada = pagina(2).decode().replace('<div class="titulo">', f'<div class="titulo">{repetido}'
                                           '<div class="titulo">', 1)
    dados = coletar(tmp_path, Soc({PAGINA_2: empurrada.encode()}))
    assert itens(tmp_path) == ITENS
    assert dados["itens"] == 5


def test_total_de_paginas_que_cresce_entre_duas_rodadas_e_seguido(tmp_path):
    pagina_3 = "https://soc.ufpr.br/page/3/?s=&post_type=resolucoes&orderby=date&order=desc"
    antiga = f"{ENVIOS}/2026/11/coun-25.pdf"
    with pytest.raises(URLError):
        coletar(tmp_path, Soc({PAGINA_2: URLError("caiu")}))
    soc = Soc({
        PAGINA_2: pagina(2).replace(b"de 2</span>", b"de 3</span>"),
        pagina_3: (f'<div class="titulo"><a href="{antiga}" title="Resolução nº 25/26-COUN">x</a></div>'
                   '<div class="data_de_publicacao">Publicada em 27/11/2026</div>').encode(),
        antiga: pdf(antiga),
    })
    dados = coletar(tmp_path, soc)
    assert (dados["total_de_paginas"], dados["paginas_lidas"], dados["itens"]) == (3, 3, 6)


def test_paginas_le_so_as_primeiras(tmp_path):
    soc = Soc({PAGINA_2: b"<html>fora do piloto</html>"})
    dados = coletar(tmp_path, soc, paginas=1)
    assert itens(tmp_path) == ITENS[:3]
    assert (dados["paginas_lidas"], dados["total_de_paginas"], dados["itens"]) == (1, 2, 3)
    assert set(pdfs(tmp_path)) == {nome_do_pdf(CEPE_30), nome_do_pdf(COPLAD_28)}


def test_paginas_alem_do_total_le_a_listagem_inteira(tmp_path):
    assert coletar(tmp_path, paginas=50)["itens"] == 5


def test_sem_pdf_grava_so_a_listagem(tmp_path):
    dados = coletar(tmp_path, sem_pdf=True)
    assert itens(tmp_path) == ITENS
    assert pdfs(tmp_path) == {}
    assert (dados["pdfs_baixados"], dados["falhas"]) == (0, [])


def test_sem_pdf_na_retomada_continua_contando_os_pdfs_ja_gravados(tmp_path):
    completa = coletar(tmp_path)
    dados = coletar(tmp_path, sem_pdf=True)
    assert dados["pdfs_baixados"] == 4
    assert dados["sha256_dos_pdfs"] == completa["sha256_dos_pdfs"]


def rodar(argv, soc):
    relogio = Relogio()
    return coleta.main(argv, baixar=soc, dormir=relogio.dormir, relogio=relogio, agora=relogio.agora)


def test_comando_grava_na_pasta_dada(tmp_path):
    assert rodar(["--saida", str(tmp_path), "--paginas", "1", "--sem-pdf"], Soc()) == 0
    assert itens(tmp_path) == ITENS[:3]
    assert pdfs(tmp_path) == {}


def test_comando_com_pdf_que_falha_termina_com_zero(tmp_path):
    assert rodar(["--saida", str(tmp_path)], Soc({COPLAD_28: TimeoutError("timed out")})) == 0


@pytest.mark.parametrize("resposta, trecho", [
    (b"<html><body><p>tema novo</p></body></html>", "página sem resoluções e sem a marca de busca vazia"),
    (URLError("sem rota"), "sem rota"),
])
def test_comando_com_listagem_que_falha_sai_diferente_de_zero(tmp_path, capsys, resposta, trecho):
    assert rodar(["--saida", str(tmp_path)], Soc({PAGINA_1: resposta})) == 1
    assert trecho in capsys.readouterr().err


@pytest.mark.parametrize("paginas", ["0", "-1", "duas"])
def test_comando_recusa_numero_de_paginas_que_nao_e_positivo(tmp_path, paginas):
    with pytest.raises(SystemExit) as saida:
        rodar(["--saida", str(tmp_path), "--paginas", paginas], Soc())
    assert saida.value.code == 2


def test_saida_padrao_fica_na_pasta_de_dados_do_ambiente(tmp_path, monkeypatch):
    monkeypatch.setenv("GRAPHRAG_DADOS", str(tmp_path))
    assert rodar(["--sem-pdf"], Soc()) == 0
    assert itens(tmp_path / "estudo" / "bruto") == ITENS


def test_sem_variavel_de_ambiente_a_saida_padrao_e_a_pasta_data_da_raiz(monkeypatch):
    monkeypatch.delenv("GRAPHRAG_DADOS", raising=False)
    assert coleta.pasta_padrao() == Path(__file__).resolve().parents[1] / "data" / "estudo" / "bruto"


def _pasta_padrao_de_uma_copia(raiz_do_pacote):
    """A saída padrão que o pacote dá quando é copiado para dentro de `raiz_do_pacote` e importado de lá."""
    for pacote in ("estudo", "api", "grafo"):  # a coleta lê a listagem com `api`, que usa `grafo`
        shutil.copytree(PACOTES / pacote, raiz_do_pacote / pacote, ignore=shutil.ignore_patterns("__pycache__"))
    ambiente = {k: v for k, v in os.environ.items() if k != "GRAPHRAG_DADOS"}
    saida = subprocess.run(
        [sys.executable, "-c", "from estudo import coleta; print(ascii(str(coleta.pasta_padrao())))"],
        cwd=raiz_do_pacote, env=ambiente | {"PYTHONPATH": str(raiz_do_pacote)}, capture_output=True, text=True,
        timeout=60)
    assert saida.returncode == 0, saida.stderr
    return saida.stdout.strip()


def _bruto(raiz):
    return ascii(str(raiz.resolve() / "data" / "estudo" / "bruto"))


def test_com_o_pacote_dentro_de_src_a_saida_padrao_fica_na_data_da_pasta_acima(tmp_path):
    assert _pasta_padrao_de_uma_copia(tmp_path / "src") == _bruto(tmp_path)


# Num clone o `.git` é uma pasta, e numa árvore de trabalho a mais (`git worktree`) é um arquivo.
@pytest.mark.parametrize("criar_git", [Path.mkdir, Path.touch], ids=["clone", "worktree"])
def test_repositorio_em_pasta_chamada_src_e_a_propria_raiz_da_coleta(tmp_path, criar_git):
    repositorio = tmp_path / "src"
    repositorio.mkdir()
    criar_git(repositorio / ".git")
    assert _pasta_padrao_de_uma_copia(repositorio) == _bruto(repositorio)


def ato(numero: int) -> str:
    return f"{ENVIOS}/2026/10/ato-{numero}.pdf"


ATOS = [ato(numero) for numero in range(1, 26)]


def listagem(urls) -> bytes:
    """Uma página só, maior que as da fixture, com um ato por endereço."""
    atos = "".join(f'<div class="titulo"><a href="{url}" title="Resolução nº {numero}/26-CEPE">x</a></div>'
                   '<div class="data_de_publicacao">Publicada em 01/10/2026</div>'
                   for numero, url in enumerate(urls, start=1))
    return atos.encode()


def soc_grande(falhas=None, urls=ATOS):
    """A SOC com uma listagem de 25 atos; `falhas` diz o que sai dos endereços que não entregam o PDF."""
    return Soc({PAGINA_1: listagem(urls), **{url: pdf(url) for url in urls}, **(falhas or {})})


def erro_http(codigo: int) -> HTTPError:
    return HTTPError("https://soc.ufpr.br/", codigo, "erro", Message(), None)


@pytest.mark.parametrize("queda", [
    URLError("conexão recusada"),
    TimeoutError("timed out"),
    IncompleteRead(b""),
    erro_http(500),
    erro_http(503),
])
def test_site_que_cai_nos_pdfs_para_a_coleta_na_decima_falha_seguida(tmp_path, queda):
    soc = soc_grande({url: queda for url in ATOS[2:]})
    with pytest.raises(ConnectionError, match="fora do ar"):
        coletar(tmp_path, soc)
    assert soc.enderecos == [PAGINA_1, *ATOS[:12]]
    dados = resumo(tmp_path)
    assert dados["fim"] is None
    assert [falha["url"] for falha in dados["falhas"]] == ATOS[2:12]
    assert (dados["itens"], dados["pdfs_baixados"]) == (25, 2)
    assert len(itens(tmp_path)) == 25
    assert set(pdfs(tmp_path)) == {nome_do_pdf(url) for url in ATOS[:2]}


def test_comando_com_o_site_fora_do_ar_nos_pdfs_sai_com_um_e_avisa(tmp_path, capsys):
    soc = soc_grande({url: URLError("conexão recusada") for url in ATOS})
    assert rodar(["--saida", str(tmp_path)], soc) == 1
    assert "fora do ar" in capsys.readouterr().err
    assert resumo(tmp_path)["fim"] is None


def test_retomada_depois_do_site_fora_do_ar_completa_sem_repetir_o_que_ja_tinha(tmp_path):
    with pytest.raises(ConnectionError):
        coletar(tmp_path, soc_grande({url: URLError("conexão recusada") for url in ATOS[2:]}))
    soc = soc_grande()
    dados = coletar(tmp_path, soc)
    assert soc.enderecos == ATOS[2:]
    assert (dados["pdfs_baixados"], dados["falhas"]) == (25, [])
    assert dados["fim"] is not None


def test_pdf_baixado_zera_a_conta_das_falhas_seguidas(tmp_path):
    # nove falhas, um PDF, nove falhas, um PDF
    falhas = {url: erro_http(503) for url in ATOS[:9] + ATOS[10:19]}
    dados = coletar(tmp_path, soc_grande(falhas))
    assert (len(dados["falhas"]), dados["pdfs_baixados"]) == (18, 7)
    assert dados["fim"] is not None


@pytest.mark.parametrize("resposta", [erro_http(403), erro_http(404), b"<!doctype html><title>x</title>"])
def test_falhas_que_nao_indicam_site_fora_do_ar_nao_param_a_coleta(tmp_path, resposta):
    dados = coletar(tmp_path, soc_grande({url: resposta for url in ATOS[:24]}))
    assert (len(dados["falhas"]), dados["pdfs_baixados"]) == (24, 1)
    assert dados["fim"] is not None


def test_endereco_de_outro_site_nao_conta_como_site_fora_do_ar(tmp_path):
    urls = [f"https://exemplo.org/{numero}.pdf" for numero in range(1, 13)] + ATOS[:1]
    dados = coletar(tmp_path, soc_grande(urls=urls))
    assert (len(dados["falhas"]), dados["pdfs_baixados"]) == (12, 1)
    assert dados["fim"] is not None


def test_so_um_pdf_baixado_zera_a_conta_e_um_404_no_meio_nao(tmp_path):
    falhas = {url: erro_http(503) for url in ATOS}
    falhas[ATOS[5]] = erro_http(404)
    with pytest.raises(ConnectionError):
        coletar(tmp_path, soc_grande(falhas))
    assert [falha["url"] for falha in resumo(tmp_path)["falhas"]] == ATOS[:11]


def test_site_fora_do_ar_na_retomada_para_mesmo_com_pdfs_gravados_no_meio(tmp_path):
    coletar(tmp_path, soc_grande({url: erro_http(404) for url in ATOS[::2]}))  # ficam gravados um sim, um não
    with pytest.raises(ConnectionError):
        coletar(tmp_path, soc_grande({url: erro_http(503) for url in ATOS[::2]}))
    assert [falha["url"] for falha in resumo(tmp_path)["falhas"]] == ATOS[::2][:10]


class Transporte(HTTPSHandler):
    """Faz as vezes da rede por baixo do `urllib`: guarda cada pedido que sairia e devolve a resposta combinada."""

    def __init__(self, *respostas):
        super().__init__()
        self.respostas = list(respostas)
        self.pedidos = []

    def https_open(self, pedido):
        self.pedidos.append((pedido.get_method(), pedido.full_url, dict(pedido.header_items()), pedido.data))
        codigo, cabecalhos, corpo = self.respostas.pop(0)
        mensagem = Message()
        for nome, valor in cabecalhos.items():
            mensagem[nome] = valor
        resposta = addinfourl(io.BytesIO(corpo), mensagem, pedido.full_url, codigo)
        resposta.msg = "resposta de mentira"
        return resposta


def test_o_pedido_que_sai_para_a_soc():
    transporte = Transporte((200, {}, b"corpo"))
    assert coleta.baixar(PAGINA_2, transporte=transporte) == b"corpo"
    cabecalhos = {"Host": "soc.ufpr.br", "User-agent": coleta.USER_AGENT}
    assert transporte.pedidos == [("GET", PAGINA_2, cabecalhos, None)]


def test_o_user_agent_e_generico():
    assert coleta.USER_AGENT == "coletor-de-resolucoes/1.0"


def test_endereco_com_acento_e_espaco_sai_codificado():
    transporte = Transporte((200, {}, b"corpo"))
    coleta.baixar(f"{ENVIOS}/resolução 1%20a.pdf", transporte=transporte)
    assert transporte.pedidos[0][1] == f"{ENVIOS}/resolu%C3%A7%C3%A3o%201%20a.pdf"


def test_redirecionamento_dentro_da_soc_e_seguido_depois_de_um_segundo():
    relogio = Relogio()
    transporte = Transporte((301, {"Location": CEPE_26}, b""), (200, {}, b"corpo"))
    assert coleta.baixar(CEPE_30, transporte=transporte, dormir=relogio.dormir) == b"corpo"
    assert [url for _, url, _, _ in transporte.pedidos] == [CEPE_30, CEPE_26]
    assert relogio() == 101.0


@pytest.mark.parametrize("destino", ["https://exemplo.org/a.pdf", "http://soc.ufpr.br/a.pdf"])
def test_redirecionamento_para_fora_da_soc_nao_e_seguido(destino):
    transporte = Transporte((302, {"Location": destino}, b""), (200, {}, b"%PDF-1.7"))
    with pytest.raises(HTTPError, match="redirecionamento para fora"):
        coleta.baixar(CEPE_30, transporte=transporte, dormir=Relogio().dormir)
    assert [url for _, url, _, _ in transporte.pedidos] == [CEPE_30]


# -- o PDF cortado ----------------------------------------------------------------------------------------------------
CORTADO = b"%PDF-1.7\n1 0 obj\n<< /Length 900 >>\nstream\nmetade"
OUTRO_CORTADO = b"%PDF-1.7\n1 0 obj\n<< /Length 900 >>\nstream\nmetade e mais um pouco"
INTEIRO = b"%PDF-1.7\n1 0 obj\n<<>>\nendobj\n%%EOF\n"
TODOS_DA_SOC = [PAGINA_1, PAGINA_2, CEPE_30, COPLAD_28, CONCUR_27, CEPE_26]


@pytest.mark.parametrize("conteudo", [
    INTEIRO,
    b"%PDF-1.7\n%%EOF",
    b"%PDF-1.7\n%%EOF\r\n",
    b"%PDF-1.7\n%%EOF" + b" \t\r\n\f\x00" * 500,
    b"%PDF-1.7\n%%EOF" + b"\x00" * 3000,
    b"%%EOF" + b"x" * 1019,  # a marca é o começo dos últimos 1.024 bytes
], ids=["quebra no fim", "sem quebra", "CRLF", "brancos e NUL", "muitos NUL", "no limite"])
def test_o_pdf_com_a_marca_nos_ultimos_1024_bytes_e_inteiro(conteudo):
    assert coleta.tem_marca_do_fim(conteudo) is True


@pytest.mark.parametrize("conteudo", [
    CORTADO,
    b"",
    b"%PDF-1.7\n%%EO",
    b"%%EOF" + b"x" * 1020,  # um byte além do limite
    b"%PDF-1.7\n%%EOF\n" + b"5 0 obj\n" * 200,  # a marca de uma versão anterior do arquivo, longe do fim
], ids=["cortado", "vazio", "marca pela metade", "além do limite", "marca só no começo"])
def test_o_pdf_sem_a_marca_nos_ultimos_1024_bytes_nao_e_inteiro(conteudo):
    assert coleta.tem_marca_do_fim(conteudo) is False


def test_o_pdf_cortado_e_pedido_de_novo_e_o_inteiro_e_o_que_fica(tmp_path):
    relogio = Relogio()
    soc = Soc({COPLAD_28: [CORTADO, INTEIRO]}, relogio=relogio)
    dados = coletar(tmp_path, soc, relogio=relogio)
    assert soc.enderecos == [PAGINA_1, PAGINA_2, CEPE_30, COPLAD_28, COPLAD_28, CONCUR_27, CEPE_26]
    intervalos = [seguinte[1] - anterior[2] for anterior, seguinte in zip(soc.pedidos, soc.pedidos[1:])]
    assert min(intervalos) >= 1.0 - 1e-9
    assert pdfs(tmp_path)[nome_do_pdf(COPLAD_28)] == INTEIRO
    assert dados["sha256_dos_pdfs"][COPLAD_28] == hashlib.sha256(INTEIRO).hexdigest()
    assert dados["pdfs_sem_fim"] == []


def test_o_pdf_cortado_duas_vezes_fica_como_veio_na_primeira_e_entra_em_pdfs_sem_fim(tmp_path):
    soc = Soc({COPLAD_28: [CORTADO, OUTRO_CORTADO, INTEIRO]})  # o inteiro só viria num terceiro pedido
    dados = coletar(tmp_path, soc)
    assert soc.enderecos == [PAGINA_1, PAGINA_2, CEPE_30, COPLAD_28, COPLAD_28, CONCUR_27, CEPE_26]
    assert pdfs(tmp_path)[nome_do_pdf(COPLAD_28)] == CORTADO
    assert dados["sha256_dos_pdfs"][COPLAD_28] == hashlib.sha256(CORTADO).hexdigest()
    assert dados["pdfs_sem_fim"] == [COPLAD_28] == resumo(tmp_path)["pdfs_sem_fim"]
    assert dados["pdfs_baixados"] == 4


@pytest.mark.parametrize("segunda", [
    TimeoutError("timed out"),
    URLError("caiu"),
    HTTPError(COPLAD_28, 404, "Not Found", Message(), None),
    IncompleteRead(b"%PDF-"),
    b"<!doctype html><title>manutencao</title>\n%%EOF\n",
], ids=["tempo", "conexão", "404", "leitura curta", "não é PDF"])
def test_o_segundo_pedido_que_falha_mantem_o_primeiro_e_nao_entra_nas_falhas(tmp_path, segunda):
    dados = coletar(tmp_path, Soc({COPLAD_28: [CORTADO, segunda]}))
    assert pdfs(tmp_path)[nome_do_pdf(COPLAD_28)] == CORTADO
    assert set(pdfs(tmp_path)) == {nome_do_pdf(url) for url in (CEPE_30, COPLAD_28, CONCUR_27, CEPE_26)}
    assert [falha["url"] for falha in dados["falhas"]] == [DE_FORA]
    assert dados["pdfs_sem_fim"] == [COPLAD_28]
    assert dados["fim"] is not None


def test_o_segundo_pedido_que_falha_nao_conta_para_o_site_fora_do_ar(tmp_path):
    # o cortado com o segundo pedido falho e nove falhas em seguida: uma a menos que o limite
    falhas = {url: erro_http(503) for url in ATOS[1:10]} | {ATOS[0]: [CORTADO, erro_http(503)]}
    soc = soc_grande(falhas)
    dados = coletar(tmp_path, soc)
    assert soc.enderecos[:4] == [PAGINA_1, ATOS[0], ATOS[0], ATOS[1]]
    assert [falha["url"] for falha in dados["falhas"]] == ATOS[1:10]
    assert dados["fim"] is not None


def test_o_pdf_cortado_ja_no_disco_nao_e_pedido_de_novo_e_continua_em_pdfs_sem_fim(tmp_path):
    coletar(tmp_path, Soc({COPLAD_28: [CORTADO, CORTADO]}))
    soc = Soc({COPLAD_28: INTEIRO})
    dados = coletar(tmp_path, soc)
    assert soc.enderecos == []
    assert pdfs(tmp_path)[nome_do_pdf(COPLAD_28)] == CORTADO
    assert dados["pdfs_sem_fim"] == [COPLAD_28]
    assert coletar(tmp_path, sem_pdf=True)["pdfs_sem_fim"] == [COPLAD_28]


def test_a_marca_seguida_de_brancos_e_nul_e_de_um_pdf_inteiro(tmp_path):
    com_sobra = INTEIRO + b"\r\n  " + b"\x00" * 2000
    soc = Soc({COPLAD_28: com_sobra})
    dados = coletar(tmp_path, soc)
    assert soc.enderecos == TODOS_DA_SOC
    assert pdfs(tmp_path)[nome_do_pdf(COPLAD_28)] == com_sobra
    assert dados["pdfs_sem_fim"] == []
