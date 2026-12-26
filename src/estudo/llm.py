"""Reordenamento dos dez primeiros por um LLM, com cache.

Para cada consulta da amostra, um modelo lê a ementa e o começo do dispositivo dos dez primeiros atos de um ranking de
entrada e devolve a ordem deles. São dois braços, com o mesmo prompt, as mesmas consultas e os mesmos candidatos, na mesma
ordem embaralhada:

- `sonnet`: o Claude Code em modo sem tela, com o login do computador. O processo dele sai sem nenhuma variável de nome
  começado por `ANTHROPIC_` ou por `CLAUDE`, menos cinco, que passam como estão: `CLAUDE_CONFIG_DIR`,
  `CLAUDE_CODE_GIT_BASH_PATH`, `CLAUDE_CODE_OAUTH_TOKEN`, `CLAUDE_CODE_OAUTH_REFRESH_TOKEN` e `CLAUDE_CODE_OAUTH_SCOPES`.
  Saem também, pelo nome inteiro, `MAX_THINKING_TOKENS` e `DISABLE_INTERLEAVED_THINKING`. As outras variáveis passam como
  estão. A recusa é por padrão, e não uma lista do que sai, por dois motivos: a variável do esforço
  (`CLAUDE_CODE_EFFORT_LEVEL`) vence o `--effort` da linha de comando, e a ficha diria um esforço que não foi o usado; e a
  sessão de um aplicativo do Claude põe variáveis próprias no ambiente dos comandos que roda, a maior parte sem
  documentação. Outras mudam o corpo do pedido, o raciocínio, o tamanho da resposta, o serviço ou a cobrança. O modelo vai
  na linha de comando. Quando alguma sai, o erro padrão diz uma vez os nomes, nunca os valores;
- `local`: o Ollama de `OLLAMA_HOST`, com o modelo de `ESTUDO_LLM`.

`python -m estudo reordenar --braco sonnet|local --entrada RANKING --metodo NOME [--piloto N | --amostra N]
[--teto-chamadas M] [--saida PASTA] [--modelo ID]` faz uma rodada. O cache e a ficha têm os nomes e o formato de
`estudo.dados`, e saem em `GRAPHRAG_DADOS/estudo/rodadas/llm_<braço>/`. Com `--sonda`, em vez da rodada, sai um pedido de
uma palavra, que não grava nada e mostra se o serviço responde.

Além dos campos do contrato, cada linha do cache tem `modelo` (o que respondeu) e, na falha do modelo, `motivo`. A ficha
tem também `data` (o começo da rodada), `equipamento`, `totais` e, no piloto, `piloto`. No braço `sonnet`, a linha e os
totais têm `custo_usd` e `tokens_de_raciocinio`, e o `servico` da ficha tem a `versao` do Claude Code: as duas, separadas
por vírgula, se ele se atualizou entre a rodada e a retomada.

Falha do modelo e erro do serviço são coisas diferentes. Resposta fora do formato é falha do modelo, e a ordem de entrada
vale naquela consulta. Limite do plano, rede e tempo esgotado são erro do serviço: gravados como falha, fariam o braço
parecer que não muda a ordem. A consulta com erro fica sem linha, a rodada para depois de três erros seguidos, e rodar o
mesmo comando de novo pede só o que falta. O cache só está completo quando o comando diz que faltam 0 consultas.

No Windows, a troca do cache pelo arquivo novo é negada enquanto outro programa o tem aberto. A troca é repetida por cerca
de cinco segundos: liberado o arquivo nesse tempo, a rodada segue sem pedir a consulta outra vez. Depois disso o comando
sai com erro, o cache anterior fica inteiro e a consulta que não entrou é pedida de novo na chamada seguinte.

O Claude Code acrescenta a cada pedido um contexto próprio (a data, a pasta, o sistema), que entra nos tokens de entrada.
"""

import argparse
import hashlib
import json
import math
import os
import platform
import random
import re
import shutil
import subprocess
import sys
import tempfile
import time
from collections.abc import Callable, Mapping
from datetime import UTC, datetime
from http.client import HTTPException
from pathlib import Path
from statistics import fmean
from typing import NamedTuple
from urllib.request import Request, urlopen

from estudo import dados, tarefa
from estudo.coleta import pasta_padrao as pasta_da_coleta
from estudo.dados import Ranking

CANDIDATOS = 10
CARACTERES_POR_CANDIDATO = 600
SEMENTE = 2027
TEMPO_MAXIMO_S = 300
ERROS_SEGUIDOS = 3
# A troca do cache negada se repete depois de uma espera: perto de cinco segundos no total, e depois o erro sobe.
TROCAS_REPETIDAS = 50
ESPERA_DA_TROCA_S = 0.1
PERGUNTA_DA_SONDA = "Responda só com a palavra: ok"
SERVIDOR_LOCAL = "http://127.0.0.1:11434"
MODELO_LOCAL = "gemma4:e4b"
MODELO_SONNET = "claude-sonnet-5-6"
ESFORCO = "medium"
# O que o processo do Claude Code não recebe. A recusa é por padrão, e não por lista, por dois motivos: há variável dele
# que vence a linha de comando (a do esforço vence o `--effort`), e a sessão de um aplicativo põe no ambiente dos comandos
# variáveis próprias, a maior parte sem documentação. Do que tem nome do Claude Code, só passa o que o login e a partida
# do programa pedem. Os dois nomes soltos também mudam o raciocínio do modelo.
FORA_DO_CLAUDE_CODE = re.compile(r"(?:ANTHROPIC_|CLAUDE).*|MAX_THINKING_TOKENS|DISABLE_INTERLEAVED_THINKING")
PASSAM_AO_CLAUDE_CODE = frozenset({
    "CLAUDE_CONFIG_DIR", "CLAUDE_CODE_GIT_BASH_PATH", "CLAUDE_CODE_OAUTH_TOKEN", "CLAUDE_CODE_OAUTH_REFRESH_TOKEN",
    "CLAUDE_CODE_OAUTH_SCOPES"})

# A linha da resposta: «ordem: 3, 1, 7», com ou sem ponto no fim e sem mais nada.
_LINHA_DA_ORDEM = re.compile(r"^[ \t]*ordem[ \t]*:[ \t]*([0-9]{1,4}(?:[ \t]*,[ \t]*[0-9]{1,4})*)[ \t]*\.?[ \t\r]*$",
                             re.IGNORECASE | re.MULTILINE)


class RodadaInterrompida(Exception):
    """A rodada não pode começar ou parou no meio."""


class ErroDoServico(Exception):
    """O serviço não respondeu. Não é falha do modelo: a consulta fica sem linha no cache, para ser pedida de novo."""


class Resposta(NamedTuple):
    """O que um serviço devolveu: o texto do modelo, os tokens, e o que só um dos braços grava na linha."""

    texto: str
    tokens_entrada: int
    tokens_saida: int
    outros: dict


def _resumir(saida: str) -> str:
    """O texto de erro para o terminal: o `result` do Claude Code, quando há, ou o começo do que saiu."""
    try:
        saida = json.loads(saida)["result"] or saida
    except (ValueError, KeyError, TypeError):
        pass
    return " ".join(str(saida).split())[:300]


# -- os serviços ---------------------------------------------------------------------------------------------------
class _Ollama:
    """O braço `local`. `abrir` tem a assinatura de `urllib.request.urlopen`."""

    def __init__(self, modelo: str | None, abrir: Callable):
        self.modelo = modelo or os.environ.get("ESTUDO_LLM") or MODELO_LOCAL
        servidor = (os.environ.get("OLLAMA_HOST") or SERVIDOR_LOCAL).rstrip("/")
        self._endereco = f"{servidor if '://' in servidor else f'http://{servidor}'}/api/chat"
        self._abrir = abrir

    def descrever(self) -> dict:
        return {"nome": "Ollama", "modelo": self.modelo, "temperature": 0, "seed": SEMENTE}

    def versao(self) -> str:
        return ""

    def pedir(self, sistema: str, pedido: str) -> Resposta:
        corpo = {"model": self.modelo, "stream": False, "options": {"temperature": 0, "seed": SEMENTE},
                 "messages": [{"role": "system", "content": sistema}, {"role": "user", "content": pedido}]}
        requisicao = Request(self._endereco, json.dumps(corpo).encode("utf-8"), {"Content-Type": "application/json"})
        try:
            with self._abrir(requisicao, timeout=TEMPO_MAXIMO_S) as aberta:
                lida = json.loads(aberta.read())
            return Resposta(lida["message"]["content"], lida["prompt_eval_count"], lida["eval_count"],
                            {"modelo": lida["model"]})
        except (OSError, HTTPException) as erro:
            raise ErroDoServico(f"{type(erro).__name__}: {erro}") from erro
        except (ValueError, KeyError, TypeError) as erro:
            raise ErroDoServico(f"resposta que não é a do Ollama: {erro!r}") from erro


class _ClaudeCode:
    """O braço `sonnet`. `executar` tem a assinatura de `subprocess.run`."""

    def __init__(self, modelo: str | None, executar: Callable):
        self.modelo = modelo or MODELO_SONNET
        self._executar = executar
        self._programa = shutil.which("claude")
        if not self._programa:
            raise RodadaInterrompida("falta o Claude Code: não há «claude» no PATH deste computador")
        self._ambiente = {nome: valor for nome, valor in os.environ.items()
                          if nome in PASSAM_AO_CLAUDE_CODE or not FORA_DO_CLAUDE_CODE.fullmatch(nome)}
        if tiradas := sorted(os.environ.keys() - self._ambiente.keys()):
            print(f"aviso: o processo do Claude Code sai sem estas variáveis do ambiente: {', '.join(tiradas)}",
                  file=sys.stderr)

    def _rodar(self, argumentos: list[str], entrada: str = "") -> str:
        try:
            # Numa pasta vazia não há instrução de projeto nem arquivo que o Claude Code possa juntar ao pedido.
            with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as pasta:
                processo = self._executar([self._programa, *argumentos], input=entrada.encode("utf-8"), cwd=pasta,
                                          env=self._ambiente, timeout=TEMPO_MAXIMO_S, capture_output=True)
        except subprocess.TimeoutExpired as erro:
            raise ErroDoServico(f"o Claude Code não respondeu em {TEMPO_MAXIMO_S} segundos") from erro
        except OSError as erro:
            raise ErroDoServico(f"o Claude Code não abriu: {erro}") from erro
        saida, erros = (texto.decode("utf-8", errors="replace") for texto in (processo.stdout, processo.stderr))
        if processo.returncode:
            raise ErroDoServico(f"o Claude Code saiu com {processo.returncode}: {_resumir(saida if saida.strip() else erros)}")
        return saida

    def descrever(self) -> dict:
        return {"nome": "Claude Code", "modelo": self.modelo, "esforco": ESFORCO}

    def versao(self) -> str:
        return self._rodar(["--version"]).strip()

    def pedir(self, sistema: str, pedido: str) -> Resposta:
        saida = self._rodar([
            "-p", "--model", self.modelo, "--tools", "", "--system-prompt", sistema, "--effort", ESFORCO,
            "--output-format", "json", "--no-session-persistence", "--disable-slash-commands", "--strict-mcp-config",
            "--setting-sources", "project"], pedido)
        try:
            lida = json.loads(saida)
            if lida["is_error"] or not lida["result"].strip():
                raise ErroDoServico(f"o Claude Code devolveu erro ou resposta vazia: {_resumir(saida)}")
            uso, por_modelo = lida["usage"], lida["modelUsage"]
            entrada = sum(uso[campo] for campo in (
                "input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens"))
            return Resposta(lida["result"], entrada, uso["output_tokens"], {
                "custo_usd": lida["total_cost_usd"],
                "tokens_de_raciocinio": sum(modelo["thinkingTokens"] for modelo in por_modelo.values()),
                "modelo": ",".join(sorted(por_modelo))})
        except (ValueError, KeyError, TypeError, AttributeError) as erro:
            raise ErroDoServico(f"saída que não é a do Claude Code ({erro!r}): {_resumir(saida)}") from erro


def _servico(braco: str, modelo: str | None, abrir: Callable, executar: Callable) -> _Ollama | _ClaudeCode:
    return _ClaudeCode(modelo, executar) if braco == "sonnet" else _Ollama(modelo, abrir)


# -- o pedido e a resposta -----------------------------------------------------------------------------------------
class _Prompt(NamedTuple):
    sistema: str
    pedido: str
    sha256: str


def _ler_prompt() -> _Prompt:
    """As duas partes do arquivo do prompt e a impressão dos bytes dele, tirados da mesma leitura."""
    corpo = dados.PROMPT_DO_LLM.read_bytes()
    sistema, pedido = corpo.decode("utf-8").replace("\r\n", "\n").split("\n---\n")
    return _Prompt(sistema, pedido, hashlib.sha256(corpo).hexdigest())


class _Pedido(NamedTuple):
    consulta_id: str
    candidatos: list[str]  # na ordem do ranking de entrada
    mostrados: list[str]  # na ordem do pedido: o primeiro é o de número 1
    texto: str


def _montar_pedido(modelo: str, consulta_id: str, ementa: str, ranking: Ranking, documentos: Mapping[str, str]) -> _Pedido:
    candidatos = [ato for ato, _ in ranking.get(consulta_id, [])[:CANDIDATOS]]
    if len(candidatos) < CANDIDATOS:
        raise ValueError(f"o ranking de entrada traz {len(candidatos)} candidatos para a consulta {consulta_id}, "
                         f"e não {CANDIDATOS}")
    if alheios := [ato for ato in candidatos if ato not in documentos]:
        raise ValueError(f"o ranking de entrada traz ato de fora da população: {alheios[0]}")
    mostrados = list(candidatos)
    random.Random(f"{SEMENTE}:{consulta_id}").shuffle(mostrados)
    texto = modelo.format(ementa=ementa, candidatos="\n\n".join(
        f"[{n}]\n{documentos[ato][:CARACTERES_POR_CANDIDATO]}" for n, ato in enumerate(mostrados, 1)))
    return _Pedido(consulta_id, candidatos, mostrados, texto)


def _ler_ordem(texto: str) -> tuple[list[int], str]:
    """Os dez números da resposta e um motivo vazio, ou nenhum número e o motivo por que ela não vale."""
    linhas = _LINHA_DA_ORDEM.findall(texto)
    if len(linhas) != 1:
        return [], "há mais de uma linha com a ordem" if linhas else "falta a linha «ordem: ...» só com os números"
    numeros = [int(numero) for numero in linhas[0].split(",")]
    if any(not 1 <= numero <= CANDIDATOS for numero in numeros):
        return [], f"há número fora de 1 a {CANDIDATOS}"
    if len(set(numeros)) < len(numeros):
        return [], "há número repetido"
    if len(numeros) < CANDIDATOS:
        return [], "há número faltando"
    return numeros, ""


def _linha(pedido: _Pedido, resposta: Resposta, segundos: float) -> dict:
    """A linha do cache. Na falha do modelo, a ordem de entrada vale."""
    numeros, motivo = _ler_ordem(resposta.texto)
    return {
        "consulta_id": pedido.consulta_id, "candidatos": pedido.candidatos,
        "ordem": pedido.candidatos if motivo else [pedido.mostrados[numero - 1] for numero in numeros],
        "falha": bool(motivo), **({"motivo": motivo} if motivo else {}), "tokens_entrada": resposta.tokens_entrada,
        "tokens_saida": resposta.tokens_saida, "segundos": round(segundos, 3), **resposta.outros}


# -- o cache -------------------------------------------------------------------------------------------------------
def _somar(linhas: list[dict], pedidas: int) -> dict:
    """Os totais da ficha. O custo e o raciocínio só existem no braço que os mede."""
    totais = {"consultas_pedidas": pedidas, "consultas_gravadas": len(linhas),
              "falhas": sum(linha["falha"] for linha in linhas)}
    for campo in ("tokens_entrada", "tokens_saida", "segundos", "custo_usd", "tokens_de_raciocinio"):
        if valores := [linha[campo] for linha in linhas if campo in linha]:
            totais[campo] = sum(valores) if campo.startswith("tokens") else round(math.fsum(valores), 6)
    return totais


def _trocar(novo: Path, caminho: Path) -> None:
    """Põe `novo` no lugar de `caminho`. No Windows o acesso é negado enquanto outro programa lê o arquivo."""
    for _ in range(TROCAS_REPETIDAS):
        try:
            os.replace(novo, caminho)
            return
        except PermissionError:
            time.sleep(ESPERA_DA_TROCA_S)
    os.replace(novo, caminho)


def _gravar(caminho: Path, ficha: dict, linhas: list[dict], pedidas: int) -> None:
    """Grava a ficha e depois as linhas, na ordem da consulta: cache sem ficha não existe nem se a gravação cair."""
    modelos = {nome for linha in linhas for nome in linha["modelo"].split(",")}
    dados.gravar_json(caminho.with_suffix(".json"), ficha | {
        "modelo": ",".join(sorted(modelos)), "totais": _somar(linhas, pedidas)})
    provisorio = caminho.with_name(caminho.name + ".tmp")
    provisorio.write_text("".join(
        json.dumps(linha, ensure_ascii=False) + "\n" for linha in sorted(linhas, key=lambda linha: linha["consulta_id"])),
        encoding="utf-8", newline="\n")
    _trocar(provisorio, caminho)


def _retomar(caminho: Path, braco: str, ficha: dict, pedidos: list[_Pedido]) -> tuple[list[dict], dict]:
    """As linhas já gravadas e a ficha com que a rodada segue. Sem cache na pasta, nenhuma linha e a ficha nova.

    Só se retoma a mesma rodada: gravar a ficha de agora sobre linhas de outro prompt, de outra tabela ou de outro modelo
    faria um cache velho passar por novo.
    """
    if not caminho.exists():
        return [], ficha
    linhas, antiga = dados.ler_cache_llm(caminho.parent, braco)
    servico = dict(antiga["servico"])
    versao = servico.pop("versao", "")
    mudou = [campo for campo in ("metodo_de_entrada", "insumos", "sha256_prompt") if antiga[campo] != ficha[campo]]
    if antiga.get("piloto", False) != ficha.get("piloto", False):
        mudou.append("piloto")
    if servico != ficha["servico"]:
        mudou.append("servico")
    candidatos = {pedido.consulta_id: pedido.candidatos for pedido in pedidos}
    if any(linha["consulta_id"] not in candidatos for linha in linhas):
        mudou.append("amostra")
    elif any(linha["candidatos"] != candidatos[linha["consulta_id"]] for linha in linhas):
        mudou.append("candidatos")
    if mudou:
        raise RodadaInterrompida(f"a pasta já tem o cache de outra rodada (mudou: {', '.join(mudou)}); use outra pasta")
    return linhas, antiga | {"servico": servico | ({"versao": versao} if versao else {})}


def _anotar_versao(ficha: dict, servico: _Ollama | _ClaudeCode) -> None:
    """Junta à ficha a versão do programa. A retomada feita depois de uma atualização deixa as duas anotadas."""
    try:
        versao = servico.versao()
    except ErroDoServico as erro:
        raise RodadaInterrompida(f"não deu para saber a versão do serviço: {erro}") from erro
    anotadas = ficha["servico"].get("versao", "")
    if versao and versao not in anotadas.split(", "):
        ficha["servico"] = ficha["servico"] | {"versao": f"{anotadas}, {versao}" if anotadas else versao}


def pasta_padrao(braco: str, piloto: bool = False) -> Path:
    """`GRAPHRAG_DADOS/estudo/rodadas/llm_<braço>`, ou a do piloto, que é outra: a rodada nunca lê linha de piloto."""
    return pasta_da_coleta().parent / "rodadas" / f"llm_{braco}{'_piloto' if piloto else ''}"


def _equipamento() -> str:
    """O sistema e o processador, sem o nome da máquina."""
    return f"{platform.system()} {platform.release()}, {platform.machine()}, {os.cpu_count()} processadores"


def reordenar(braco: str, entrada: Path, metodo: str, *, saida: Path | None = None, amostra: int = 300,
              piloto: int | None = None, teto: int | None = None, modelo: str | None = None,
              abrir: Callable = urlopen, executar: Callable = subprocess.run,
              relogio: Callable[[], float] = time.perf_counter,
              agora: Callable[[], datetime] = lambda: datetime.now(UTC)) -> dict:
    """Pede ao serviço do braço a ordem dos dez primeiros de cada consulta e grava o cache e a ficha em `saida`.

    `entrada` é um ranking no formato de `estudo.dados`, e `metodo`, o nome do método que o fez. As consultas são uma
    `amostra` das de teste ou, com `piloto`, esse número das de desenvolvimento, em outra pasta e com a ficha marcada: o
    cache de um piloto não passa na validação. Sem `saida`, a pasta é a `pasta_padrao` do braço.

    Consulta já gravada não é pedida de novo, e `teto` é o máximo de pedidos desta chamada, com os que derem erro. A
    pasta com o cache de outra rodada é recusada.

    Resposta fora do formato é falha do modelo: a linha guarda a ordem de entrada e o motivo. Erro do serviço não é
    gravado: sai no terminal, e a rodada segue. Três seguidos levantam `RodadaInterrompida`.

    `abrir` e `executar` têm a assinatura de `urllib.request.urlopen` e de `subprocess.run`. Devolve `gravadas`, `falhas`,
    `faltam`, `erros` (os desta chamada), `media_de_segundos` e `media_de_tokens` de entrada (`None` sem consulta gravada).
    """
    caminho = Path(saida or pasta_padrao(braco, piloto=piloto is not None)) / dados.cache_llm(braco)
    retrato = dados.pasta_dos_dados()
    atos = dados.ler_atos(retrato)
    documentos = tarefa.documentos(atos, dados.ler_textos(retrato), "dispositivo")
    ranking, prompt = dados.ler_ranking(entrada), _ler_prompt()
    # O prompt e os parâmetros se acertam no piloto: nenhuma consulta do teste pode entrar nele.
    sorteadas = (tarefa.amostra_do_llm(tarefa.consultas(atos, "teste"), amostra) if piloto is None
                 else tarefa.amostra_do_llm(tarefa.consultas(atos, "dev"), piloto))
    pedidos = [_montar_pedido(prompt.pedido, consulta_id, ementa, ranking, documentos)
               for consulta_id, ementa, _ in sorteadas]
    servico = _servico(braco, modelo, abrir, executar)
    ficha = {"braco": braco, "metodo_de_entrada": metodo, "insumos": dados.insumos(retrato),
             "sha256_prompt": prompt.sha256, "servico": servico.descrever(),
             "data": agora().isoformat(timespec="seconds"), "equipamento": _equipamento(),
             **({} if piloto is None else {"piloto": True})}
    linhas, ficha = _retomar(caminho, braco, ficha, pedidos)
    prontas = {linha["consulta_id"] for linha in linhas}
    faltam = [pedido for pedido in pedidos if pedido.consulta_id not in prontas]
    if faltam:
        _anotar_versao(ficha, servico)
    erros = seguidos = 0
    for pedido in faltam[:teto]:
        comeco = relogio()
        try:
            resposta = servico.pedir(prompt.sistema, pedido.texto)
        except ErroDoServico as erro:
            erros, seguidos = erros + 1, seguidos + 1
            print(f"erro do serviço na consulta {pedido.consulta_id}: {erro}", file=sys.stderr)
            if seguidos == ERROS_SEGUIDOS:
                raise RodadaInterrompida(f"{ERROS_SEGUIDOS} erros seguidos do serviço; faltam "
                                         f"{len(pedidos) - len(linhas)} consultas") from erro
            continue
        seguidos = 0
        linhas.append(_linha(pedido, resposta, relogio() - comeco))
        _gravar(caminho, ficha, linhas, len(pedidos))
    return {"gravadas": len(linhas), "falhas": sum(linha["falha"] for linha in linhas),
            "faltam": len(pedidos) - len(linhas), "erros": erros,
            "media_de_segundos": fmean(linha["segundos"] for linha in linhas) if linhas else None,
            "media_de_tokens": fmean(linha["tokens_entrada"] for linha in linhas) if linhas else None}


def rank_llm(pasta: Path, braco: str) -> tuple[Ranking, Ranking]:
    """Os dois rankings das consultas de um cache, `(entrada, reordenado)`: os dez na ordem de entrada e na do modelo.

    `pasta` é a que tem os caches. A pontuação só diz a posição: a do primeiro é o número de candidatos, e a do último é 1.
    """
    linhas = dados.ler_cache_llm(pasta, braco)[0]
    entrada, reordenado = (
        {linha["consulta_id"]: [(ato, float(len(linha[campo]) - n)) for n, ato in enumerate(linha[campo])]
         for linha in linhas} for campo in ("candidatos", "ordem"))
    return entrada, reordenado


def _sondar(braco: str, modelo: str | None, abrir: Callable, executar: Callable) -> None:
    """Um pedido só, para ver se o serviço do braço responde. Não lê ranking e não grava arquivo."""
    resposta = _servico(braco, modelo, abrir, executar).pedir(_ler_prompt().sistema, PERGUNTA_DA_SONDA)
    print(f"resposta: {resposta.texto}\ntokens de entrada: {resposta.tokens_entrada}\n"
          f"tokens de saída: {resposta.tokens_saida}\nmodelo: {resposta.outros['modelo']}")


def _imprimir_piloto(resumo: Mapping) -> None:
    segundos, tokens = (
        "sem medida" if media is None else f"{media:.{casas}f}"
        for media, casas in ((resumo["media_de_segundos"], 2), (resumo["media_de_tokens"], 0)))
    print(f"falhas: {resumo['falhas']}\nerros do serviço: {resumo['erros']}\nmédia de segundos: {segundos}\n"
          f"média de tokens de entrada: {tokens}")


def _positivo(valor: str) -> int:
    numero = int(valor)
    if numero < 1:
        raise argparse.ArgumentTypeError("precisa ser 1 ou mais")
    return numero


def main(argv: list[str] | None = None, *, abrir: Callable = urlopen, executar: Callable = subprocess.run,
         relogio: Callable[[], float] = time.perf_counter,
         agora: Callable[[], datetime] = lambda: datetime.now(UTC)) -> int:
    """A linha de comando do reordenamento. Sai com 1 quando a rodada não começa ou para depois de três erros seguidos.

    A rodada que chega ao fim ou ao teto com consulta faltando sai com 0 e diz quantas faltam: rodar de novo a completa.
    """
    leitor = argparse.ArgumentParser(prog="python -m estudo reordenar", description=__doc__.splitlines()[0])
    leitor.add_argument("--braco", required=True, choices=dados.BRACOS_DO_LLM, help="o serviço que reordena")
    leitor.add_argument("--entrada", type=Path, help="o ranking de entrada, em .csv.gz")
    leitor.add_argument("--metodo", help="o nome do método que fez o ranking de entrada")
    consultas = leitor.add_mutually_exclusive_group()
    consultas.add_argument("--piloto", type=_positivo, metavar="N", help="roda N consultas de desenvolvimento")
    consultas.add_argument("--amostra", type=_positivo, metavar="N", default=300,
                           help="quantas consultas do teste (padrão: %(default)s)")
    leitor.add_argument("--teto-chamadas", type=_positivo, metavar="M", help="o máximo de pedidos desta vez")
    leitor.add_argument("--saida", type=Path, help="a pasta da rodada (padrão: a do braço, em GRAPHRAG_DADOS)")
    leitor.add_argument("--modelo", help="o modelo pedido ao serviço")
    leitor.add_argument("--sonda", action="store_true", help="faz um pedido de uma palavra, sem ler nem gravar a rodada")
    args = leitor.parse_args(argv)
    if not args.sonda and not (args.entrada and args.metodo):
        leitor.error("faltam --entrada e --metodo, os dois obrigatórios fora da --sonda")
    try:
        if args.sonda:
            _sondar(args.braco, args.modelo, abrir, executar)
            return 0
        resumo = reordenar(args.braco, args.entrada, args.metodo, saida=args.saida, amostra=args.amostra,
                           piloto=args.piloto, teto=args.teto_chamadas, modelo=args.modelo, abrir=abrir,
                           executar=executar, relogio=relogio, agora=agora)
    except ErroDoServico as erro:
        print(f"erro do serviço: {erro}", file=sys.stderr)
        return 1
    except (RodadaInterrompida, OSError, ValueError) as erro:
        print(f"reordenar: {erro}", file=sys.stderr)
        return 1
    if args.piloto:
        _imprimir_piloto(resumo)
    print(f"{resumo['gravadas']} consultas gravadas, {resumo['falhas']} com falha do modelo; faltam {resumo['faltam']} "
          "consultas")
    return 0


if __name__ == "__main__":
    sys.exit(main())
