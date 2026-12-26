"""O site do estudo: `python -m estudo site [--resultados <arquivo>] [--sem-render]`.

O comando roda na raiz do repositório. Nenhum número de resultado é digitado numa página de `docs/`: tudo sai daqui,
do `resultados.json` (padrão: `reports/resultados.json`).

O que ele grava, além de rodar `quarto render docs` (menos com `--sem-render`):

- `docs/_variables.yml`: os números soltos, já com vírgula decimal, para `{{< var ... >}}`. Os nomes seguem as chaves
  dos resultados, por exemplo `populacao.teste`, `metodos.bm25.dispositivo.mrr_10` (e `mrr_10_inferior` e
  `mrr_10_superior`), `comparacoes.H1.dispositivo.diferenca`, `vazamento.bm25.dispositivo.inteiro.diferenca`,
  `cortes.conselho.CEPE.fusao`, `dados.divisao.dispositivo.t300.fora_dos_trechos_pct` e `proveniencia.commit`;
- `docs/_gerado/`, refeita do zero: as tabelas (`metodos`, `comparacoes`, `vazamento`, `cortes`, `custos`,
  `populacao`, `nao_medidos` e `contra_a_entrada`, a contagem de consultas que cada braço do reordenamento melhora,
  piora e deixa igual), a frase de cada hipótese (`hipotese_h1` a `hipotese_h7`, e todas em `hipoteses`), o
  dicionário de `data/LEIAME.md` (`dados_leiame`), um fragmento por figura (`figura_escada` e as demais) e, em
  `figuras/`, a cópia das figuras e das descrições que estão na pasta `figuras` ao lado dos resultados. Vão também:
  - `entradas_da_fusao`: de que rankings a fusão aprendida partiu (os que têm coluna `rpos_<nome>` na chave `fusao` dos
    resultados), ou que ela não foi medida;
  - `andamento`: o aviso de que o estudo está em andamento, enquanto algum `.qmd` de `docs/` (não o das subpastas)
    tiver o texto «A ESCREVER DEPOIS DOS RESULTADOS». Sem nenhum, o fragmento sai vazio.

O veredito de cada comparação sai do intervalo de 95% da diferença: todo acima de zero é «ganho comprovado», todo abaixo
é «perda comprovada», e o que contém o zero, ou encosta nele, é «sem diferença provada».

`docs/vereditos.json` diz para quais vereditos a interpretação foi escrita: `{"escrito_para": null}` enquanto não há
interpretação, ou um objeto de `<hipótese>/<condição>` para o veredito, com as sete hipóteses na condição
`dispositivo` e a H2 também na `inteiro`, por exemplo
`{"H1/dispositivo": "ganho comprovado", "H6/dispositivo": "não medido"}`. Vereditos diferentes dos dos resultados
param o comando.

O README (`--leiame`, padrão `README.md`) pode ter um bloco entre `<!-- resultados:inicio -->` e
`<!-- resultados:fim -->`. Com `--atualizar-leiame`, o comando escreve o bloco, copia `escada.png` e `troca.png` para
`docs/figuras/` e grava em `docs/figuras/origem.json` os números que elas mostram. Sem a opção, confere o bloco e a
origem contra os resultados: texto igual e cada número com até 0,005 de diferença.

Depois de gravar as variáveis e antes do render, o comando lê os `.qmd` de `docs/` (não os das subpastas) e confere cada
`{{< var nome >}}`, com ou sem espaços dentro das chaves e também em bloco de código, contra os nomes que acabou de
gravar. O Quarto não falha com um nome que não existe: publica a página com um marcador no lugar do número. O mesmo faz
com um nome em que alguma parte é só de algarismos, como o ano de uma década, ainda que a variável esteja gravada:
esse nome ele não lê, e o comando o recusa. Nos dois casos o comando para, sem rodar o render, e diz de uma vez a
página, a linha e o nome de cada um. A forma de três chaves, `{{{< var nome >}}}`, com que o Quarto mostra o código sem
trocar, não é conferida.

Saídas: 0 quando terminou; 1 quando algo não confere, uma página pede variável que não existe ou que o Quarto não lê, ou
o render falhou; 2 quando a opção não existe; 3 quando o Quarto não está instalado (os fragmentos ficam gerados).
"""

import argparse
import json
import re
import shutil
import subprocess
import sys
from datetime import datetime
from itertools import zip_longest
from pathlib import Path

from estudo.dados import (
    BRACOS_DO_LLM,
    CASOS_DAS_HIPOTESES,
    HIPOTESES,
    gravar_json,
    ler_nao_medido,
    validar_resultados,
)

# Os caminhos são relativos à pasta corrente, que é a raiz do repositório.
DOCS = Path("docs")
LEIAME_DOS_DADOS = Path("data/LEIAME.md")

FIGURAS = ("escada", "troca", "vazamento", "cortes", "custo", "populacao")
# A ordem em que métodos e condições aparecem nas tabelas. Nome que não está aqui vai para o fim.
METODOS = ("acaso", "tfidf", "bm25", "vetor_e5_800", "vetor_gemma300", "rrf", "fusao", "llm_sonnet", "llm_local")
# O que as tabelas de métodos dizem ao lado do nome de cada braço do reordenamento.
ROTULOS_DOS_BRACOS = {"llm_sonnet": "Reordenamento (Sonnet)", "llm_local": "Reordenamento (LLM local)"}
CONDICOES = ("dispositivo", "dispositivo_sem_ementa", "inteiro")
METRICAS = ("recall_1", "recall_10", "mrr_10")
# Por corte: o título da tabela e o da primeira coluna.
CORTES = {
    "conselho": ("Por conselho", "Conselho"), "decada": ("Por década", "Década"),
    "verbo": ("Pelo primeiro verbo da ementa", "Verbo"), "ocr": ("Com e sem OCR", "OCR"),
    "cabecalho": ("Com o cabeçalho retirado ou mantido", "Cabeçalho")}
ROTULOS_DA_POPULACAO = {
    "atos": "Atos na população", "dev": "Consultas de desenvolvimento", "teste": "Consultas de teste",
    "fora": "Fora da população", "anotadas": "Consultas que perderam a anotação de situação"}
ROTULOS_DOS_CUSTOS = {
    "etapas_segundos": "Tempo da etapa (segundos)", "segundos_por_consulta": "Tempo por consulta (segundos)",
    "placa": "Placa", "total_segundos": "Tempo da análise inteira (segundos)", "llm": "LLM", "sonnet": "Sonnet",
    "local": "modelo local", "tokens_entrada": "tokens de entrada", "tokens_saida": "tokens de saída",
    "custo_usd": "custo equivalente em US$", "tokens_de_raciocinio": "tokens de raciocínio"}

CERCA = re.compile(r" {0,3}(`{3,}|~{3,})(.*)")
# Número com casa decimal (ou separador de milhar), com ou sem o sinal de porcentagem, e porcentagem de número inteiro.
NUMERO_DIGITADO = re.compile(r"\d+(?:[.,]\d+)+(?:\s*%)?|\d+\s*%")
# O que o comando preenche: os números que vêm dentro destes atalhos do Quarto não foram digitados.
ATALHO_PREENCHIDO = re.compile(r"\{\{<\s*(?:var|include)\s.*?>\}\}")
# O pedido de uma variável. Com três chaves o Quarto mostra o código sem trocar, e por isso não é pedido.
PEDIDO_DE_VARIAVEL = re.compile(r"(?<!\{)\{\{<\s*var\s+([^\s>]+)\s*>\}\}")

# O texto que uma página traz onde ainda falta escrever.
MARCA_DO_QUE_FALTA = "A ESCREVER DEPOIS DOS RESULTADOS"
FRASE_DO_ANDAMENTO = ("Este estudo está em andamento: parte dos textos e das medidas ainda não entrou. "
                      "Os métodos sem medida estão listados no [método](metodo.qmd).")

# O que vai junto da tabela da contagem de cada braço contra a entrada dele.
FRASE_DA_CONTAGEM = (
    "Em cada consulta da amostra, compara-se a MRR@10 da ordem do modelo com a da ordem de entrada que ele recebeu. "
    "Quando o modelo falhou, vale a de entrada, e a consulta conta como igual. A contagem é uma descrição feita depois "
    "de ver os resultados e não faz parte das hipóteses do protocolo.")

MARCA_DE_INICIO = "<!-- resultados:inicio -->"
MARCA_DE_FIM = "<!-- resultados:fim -->"
FRASE_DE_ESPERA = "Resultados em geração: o estudo está em andamento."
# A diferença que um número do README pode ter do que sai dos resultados, para mais ou para menos.
TOLERANCIA = 0.005
# Um número no formato do texto: sinal, ponto nos milhares e vírgula decimal.
NUMERO_DO_TEXTO = re.compile(r"[+-]?(?:\d{1,3}(?:\.\d{3})+|\d+)(?:,\d+)?")


class ErroDoSite(Exception):
    """O site não pode ser gerado. A mensagem diz por quê."""


# -- os números no formato do texto --------------------------------------------------------------------------------
def _br(valor: float, formato: str) -> str:
    """O número formatado, com vírgula decimal e ponto nos milhares."""
    return format(valor, formato).translate(str.maketrans(",.", ".,"))


def _inteiro(valor: int) -> str:
    return _br(valor, ",d")


def _metrica(valor: float) -> str:
    return _br(valor, ".3f")


def _diferenca(valor: float) -> str:
    return _br(valor, "+.3f")


def _valor(valor: object) -> str:
    """Um número solto, sem zeros à direita. Texto passa como está."""
    if isinstance(valor, str):
        return " ".join(valor.split())
    if isinstance(valor, int):
        return _inteiro(valor)
    if valor and abs(valor) < 0.001:
        # O que some nas seis casas sai como «0», sem a vírgula e, com o `z`, sem o sinal de menos.
        return format(valor, "z.6f").rstrip("0").rstrip(".").replace(".", ",")
    texto = format(valor, ",.3f").rstrip("0").rstrip(".")
    return texto.translate(str.maketrans(",.", ".,"))


def _ordem(referencia: tuple[str, ...]):
    return lambda nome: (referencia.index(nome) if nome in referencia else len(referencia), nome)


# -- as variáveis ----------------------------------------------------------------------------------------------------
def _formatar(valor: object) -> object:
    """O mesmo objeto, com os números no formato do texto. Saem lista, booleano, nulo e impressão `sha256`."""
    if isinstance(valor, dict):
        return {str(chave): _formatar(item) for chave, item in valor.items()
                if isinstance(item, (dict, str, int, float)) and not isinstance(item, bool)
                and "sha256" not in str(chave)}
    return _valor(valor)


def _intervalo_solto(prefixo: str, intervalo: list, formato) -> dict[str, str]:
    return {f"{prefixo}inferior": formato(intervalo[0]), f"{prefixo}superior": formato(intervalo[1])}


def _variaveis(resultados: dict) -> dict:
    proveniencia = resultados["proveniencia"]
    dados = _formatar(resultados["dados"])
    divisao: dict = {}
    for linha in resultados["dados"].get("divisao", []):
        campos = _formatar({chave: item for chave, item in linha.items() if chave not in ("tamanho", "condicao")})
        campos |= {f"{chave}_pct": _br(item, ".1%") for chave, item in linha.items() if chave.startswith("fora_")}
        divisao.setdefault(linha["condicao"], {})[f"t{linha['tamanho']}"] = campos
    metodos = {}
    for metodo, condicoes in resultados["metodos"].items():
        for condicao, medido in condicoes.items():
            campos = {"n": _inteiro(medido["n"])}
            for metrica in METRICAS:
                campos[metrica] = _metrica(medido[metrica]["valor"])
                campos |= _intervalo_solto(f"{metrica}_", medido[metrica]["intervalo"], _metrica)
            metodos.setdefault(metodo, {})[condicao] = campos
    comparacoes: dict = {}
    for linha in resultados["comparacoes"]:
        comparacoes.setdefault(linha["hipotese"], {})[linha["condicao"]] = {
            "n": _inteiro(linha["n"]), "diferenca": _diferenca(linha["diferenca"]),
            **_intervalo_solto("", linha["intervalo"], _diferenca), "veredito": _veredito(linha)}
    vazamento: dict = {}
    for linha in resultados["vazamento"]:
        vazamento.setdefault(linha["metodo"], {}).setdefault(linha["de"], {})[linha["para"]] = {
            "n": _inteiro(linha["n"]), "diferenca": _diferenca(linha["diferenca"]),
            **_intervalo_solto("", linha["intervalo"], _diferenca)}
    cortes = {
        corte: {grupo: {chave: _inteiro(item) if chave == "n" else _metrica(item) for chave, item in linha.items()}
                for grupo, linha in grupos.items()}
        for corte, grupos in resultados["cortes"].items()}
    return {
        "proveniencia": {
            "commit": proveniencia["commit"][:7],
            "data": datetime.fromisoformat(proveniencia["data"]).strftime("%d/%m/%Y")},
        "dados": dados | {"divisao": divisao},
        "metodos": metodos,
        "comparacoes": comparacoes,
        "vazamento": vazamento,
        "cortes": cortes,
        **{chave: _formatar(resultados[chave]) for chave in ("populacao", "escolhas", "fusao", "llm", "custos")},
    }


# -- as tabelas --------------------------------------------------------------------------------------------------------
def _tabela(cabecalho: list[str], linhas: list[list[str]]) -> str:
    def linha(celulas):
        return "| " + " | ".join(celula.replace("|", r"\|") for celula in celulas) + " |"

    return "\n".join([linha(cabecalho), "|" + "---|" * len(cabecalho), *map(linha, linhas)]) + "\n"


def _faixa(intervalo: list, formato) -> str:
    return f"{formato(intervalo[0])} a {formato(intervalo[1])}"


def _metodo(metodo: str) -> str:
    """O nome do método numa tabela e, nos braços do reordenamento, o que ele é."""
    return f"`{metodo}`: {ROTULOS_DOS_BRACOS[metodo]}" if metodo in ROTULOS_DOS_BRACOS else f"`{metodo}`"


def _tabela_de_metodos(resultados: dict) -> str:
    linhas = []
    for metodo in sorted(resultados["metodos"], key=_ordem(METODOS)):
        for condicao in sorted(resultados["metodos"][metodo], key=_ordem(CONDICOES)):
            medido = resultados["metodos"][metodo][condicao]
            linhas.append([_metodo(metodo), f"`{condicao}`", _inteiro(medido["n"])] + [
                f"{_metrica(medido[m]['valor'])} ({_faixa(medido[m]['intervalo'], _metrica)})" for m in METRICAS])
    return _tabela(
        ["Método", "Condição", "Consultas", "Recall@1 (intervalo)", "Recall@10 (intervalo)", "MRR@10 (intervalo)"],
        linhas)


def _tabela_de_comparacoes(resultados: dict) -> str:
    titulos = ["Hipótese", "Comparação", "Condição", "Consultas"]
    return _tabela(
        [*titulos, "Diferença de MRR@10", "Intervalo de 95%", "Veredito"],
        [[c["hipotese"], f"`{c['a']}` contra `{c['b']}`", f"`{c['condicao']}`", _inteiro(c["n"]),
          _diferenca(c["diferenca"]), _faixa(c["intervalo"], _diferenca), _veredito(c)]
         for c in resultados["comparacoes"]])


def _tabela_de_vazamento(resultados: dict) -> str:
    return _tabela(
        ["Método", "De", "Para", "Consultas", "Diferença de MRR@10", "Intervalo de 95%"],
        [[f"`{v['metodo']}`", f"`{v['de']}`", f"`{v['para']}`", _inteiro(v["n"]), _diferenca(v["diferenca"]),
          _faixa(v["intervalo"], _diferenca)] for v in resultados["vazamento"]])


def _tabelas_de_cortes(resultados: dict) -> str:
    cortes = resultados["cortes"]
    tabelas = []
    for corte in sorted(cortes, key=_ordem(tuple(CORTES))):
        titulo, primeira = CORTES.get(corte, (corte, corte))
        grupos = cortes[corte]
        metodos = sorted({chave for linha in grupos.values() for chave in linha} - {"n"}, key=_ordem(METODOS))
        linhas = [[grupo, _inteiro(grupos[grupo]["n"])] + [
            _metrica(grupos[grupo][m]) if m in grupos[grupo] else "sem dado" for m in metodos]
            for grupo in sorted(grupos, key=lambda grupo: grupo == "outros")]
        tabelas.append(f"**{titulo}**\n\n" + _tabela([primeira, "Consultas", *(f"`{m}`" for m in metodos)], linhas))
    return "\n".join(tabelas)


def _folhas(valor: object, caminho: tuple[str, ...] = ()):
    """Cada valor de um objeto de objetos, com o caminho de chaves até ele."""
    if isinstance(valor, dict):
        for chave, item in valor.items():
            yield from _folhas(item, (*caminho, chave))
    elif isinstance(valor, (str, int, float)):
        yield caminho, valor


def _linhas_das_folhas(objeto: dict, rotulos: dict[str, str]) -> list[list[str]]:
    return [[": ".join(rotulos.get(chave, chave) for chave in caminho), _valor(item)]
            for caminho, item in _folhas(objeto)]


def _tabela_de_custos(resultados: dict) -> str:
    return _tabela(["Medida", "Valor"], _linhas_das_folhas(resultados["custos"], ROTULOS_DOS_CUSTOS))


def _tabela_de_populacao(resultados: dict) -> str:
    return _tabela(["Grupo", "Quantidade"], _linhas_das_folhas(resultados["populacao"], ROTULOS_DA_POPULACAO))


def _tabela_de_nao_medidos(resultados: dict) -> str:
    if not resultados["nao_medidos"]:
        return "Nada ficou sem medir.\n"
    return _tabela(
        ["O que", "Motivo"], [[_valor(n["o_que"]), _valor(n["motivo"])] for n in resultados["nao_medidos"]])


def _tabela_contra_a_entrada(resultados: dict) -> str:
    """A contagem de cada braço que há, na ordem de `BRACOS_DO_LLM`, com a frase que diz o que ela é."""
    llm = resultados["llm"]
    linhas = [
        [_metodo(f"llm_{braco}"), _inteiro(llm[braco]["n"])]
        + [_inteiro(llm[braco]["contra_a_entrada"][campo]) for campo in ("melhora", "piora", "igual")]
        for braco in BRACOS_DO_LLM if braco in llm]
    if not linhas:
        return "Nada foi medido: os resultados não têm braço do reordenamento.\n"
    return f"{FRASE_DA_CONTAGEM}\n\n" + _tabela(["Método", "Consultas", "Melhora", "Piora", "Igual"], linhas)


TABELAS = {
    "metodos": _tabela_de_metodos, "comparacoes": _tabela_de_comparacoes, "vazamento": _tabela_de_vazamento,
    "cortes": _tabelas_de_cortes, "custos": _tabela_de_custos, "populacao": _tabela_de_populacao,
    "nao_medidos": _tabela_de_nao_medidos, "contra_a_entrada": _tabela_contra_a_entrada}


# -- as hipóteses ----------------------------------------------------------------------------------------------------
def _veredito(comparacao: dict) -> str:
    """O veredito de uma comparação, pelo lado em que o intervalo da diferença exclui o zero.

    O campo `comprovado` não serve sozinho: ele é verdadeiro no ganho e também na perda.
    """
    inferior, superior = comparacao["intervalo"]
    if inferior > 0:
        return "ganho comprovado"
    return "perda comprovada" if superior < 0 else "sem diferença provada"


def _motivo(nao_medidos: list[dict], hipotese: str, condicao: str) -> str:
    """O motivo que `nao_medidos` dá para a hipótese na condição: o dela ou, sem ele, o da hipótese em geral.

    A validação garante um dos dois quando a hipótese não está nas comparações.
    """
    motivos = {ler_nao_medido(item["o_que"]): item["motivo"] for item in nao_medidos}
    achado = motivos.get((hipotese, condicao)) or motivos[hipotese, None]
    return _valor(achado).rstrip(".")


def _hipoteses(resultados: dict) -> list[tuple[str, str, dict | None]]:
    """Cada hipótese em cada condição em que ela é julgada, com a comparação dela, ou `None` se não foi medida.

    As sete hipóteses saem sempre, na condição `dispositivo`, e a H2 também na `inteiro`.
    """
    medidas = {(c["hipotese"], c["condicao"]): c for c in resultados["comparacoes"]}
    pares = set(CASOS_DAS_HIPOTESES) | set(medidas)
    ordem = _ordem(CONDICOES)
    hipotese_da = _ordem(HIPOTESES)
    return [(*par, medidas.get(par)) for par in sorted(pares, key=lambda par: (hipotese_da(par[0]), ordem(par[1])))]


def _frases(resultados: dict) -> dict[str, list[str]]:
    """As frases de cada hipótese, geradas do veredito."""
    frases: dict[str, list[str]] = {}
    for hipotese, condicao, comparacao in _hipoteses(resultados):
        if comparacao is None:
            frase = (f"{hipotese} (condição `{condicao}`): não medido. "
                     f"Motivo: {_motivo(resultados['nao_medidos'], hipotese, condicao)}.")
        else:
            intervalo = comparacao["intervalo"]
            frase = (f"{hipotese} (`{comparacao['a']}` contra `{comparacao['b']}`, condição `{condicao}`, "
                     f"{_inteiro(comparacao['n'])} consultas): {_veredito(comparacao)}. "
                     f"Diferença de MRR@10 de {_diferenca(comparacao['diferenca'])}, "
                     f"com intervalo de 95% de {_faixa(intervalo, _diferenca)}.")
        frases.setdefault(hipotese, []).append(frase)
    return frases


def _conferir_vereditos(resultados: dict) -> None:
    """Falha quando os vereditos dos resultados não são os de `docs/vereditos.json`, aqueles do texto escrito."""
    caminho = DOCS / "vereditos.json"
    try:
        escritos = json.loads(caminho.read_text(encoding="utf-8-sig"))["escrito_para"]
    except (OSError, ValueError, KeyError, TypeError) as erro:
        raise ErroDoSite(f"{caminho}: não consegui ler a chave `escrito_para`") from erro
    if escritos is None:
        return
    if not isinstance(escritos, dict):
        raise ErroDoSite(f"{caminho}: `escrito_para` é nulo ou um objeto")
    atuais = {f"{hipotese}/{condicao}": _veredito(comparacao) if comparacao else "não medido"
              for hipotese, condicao, comparacao in _hipoteses(resultados)}
    mudaram = [
        f"{chave}: o texto foi escrito para «{escritos.get(chave, 'nenhum veredito')}», "
        f"e agora é «{atuais.get(chave, 'nenhum veredito')}»"
        for chave in sorted(escritos.keys() | atuais.keys()) if escritos.get(chave) != atuais.get(chave)]
    if mudaram:
        raise ErroDoSite("\n".join([f"os vereditos não são os de {caminho}: reveja a interpretação", *mudaram]))


# -- o que ainda vai mudar -------------------------------------------------------------------------------------------
def _entradas_da_fusao(resultados: dict) -> str:
    """A frase dos rankings de que a fusão aprendida partiu: os que têm uma coluna `rpos_<nome>` na importância."""
    colunas = resultados["fusao"].get("importancia", {})
    rankings = sorted((c.removeprefix("rpos_") for c in colunas if c.startswith("rpos_")),
                      key=_ordem(METODOS))
    if not rankings:
        return "A fusão aprendida não foi medida nesta execução.\n"
    *antes, ultimo = map(_metodo, rankings)
    lista = f"{', '.join(antes)} e {ultimo}" if antes else ultimo
    return f"Nesta execução, a fusão aprendida partiu destes rankings: {lista}.\n"


def _andamento() -> str:
    """O aviso de estudo em andamento, enquanto alguma página tiver o que falta escrever. Sem nenhuma, nada."""
    falta = any(MARCA_DO_QUE_FALTA in pagina.read_text(encoding="utf-8-sig") for pagina in DOCS.glob("*.qmd"))
    return f"{FRASE_DO_ANDAMENTO}\n" if falta else ""


# -- o Markdown ------------------------------------------------------------------------------------------------------
def _em_bloco_de_codigo(linhas: list[str]) -> list[bool]:
    """Diz, de cada linha, se ela está num bloco de código cercado. Cerca que não fecha não abre bloco."""
    codigo = [False] * len(linhas)
    i = 0
    while i < len(linhas):
        abre = CERCA.match(linhas[i])
        if abre and not (abre[1][0] == "`" and "`" in abre[2]):
            for j in range(i + 1, len(linhas)):
                fecha = CERCA.match(linhas[j])
                if fecha and fecha[1].startswith(abre[1]) and not fecha[2].strip():
                    codigo[i:j + 1] = [True] * (j + 1 - i)
                    i = j
                    break
        i += 1
    return codigo


def _dicionario_dos_dados() -> str:
    """`data/LEIAME.md` com os títulos dois níveis abaixo, para entrar numa seção da página dos dados."""
    if not LEIAME_DOS_DADOS.is_file():
        return "O dicionário das variáveis ainda não foi gerado.\n"
    linhas = LEIAME_DOS_DADOS.read_text(encoding="utf-8-sig").splitlines()
    return "".join(
        (linha if codigo else re.sub(r"^(#{1,6})(?=\s)", lambda titulo: (titulo[1] + "##")[:6], linha)) + "\n"
        for linha, codigo in zip(linhas, _em_bloco_de_codigo(linhas), strict=True))


# -- o que o comando grava ---------------------------------------------------------------------------------------------
def _gravar(caminho: Path, texto: str) -> None:
    caminho.parent.mkdir(parents=True, exist_ok=True)
    caminho.write_text(texto, encoding="utf-8", newline="\n")


def _gravar_figuras(origem: Path, destino: Path) -> None:
    """Copia as figuras e as descrições, e faz um fragmento por figura, com a descrição como texto alternativo."""
    (destino / "figuras").mkdir(parents=True, exist_ok=True)
    if origem.is_dir():
        for arquivo in sorted(origem.iterdir()):
            if arquivo.suffix in (".png", ".txt"):
                shutil.copyfile(arquivo, destino / "figuras" / arquivo.name)
    else:
        print(f"site: sem figuras em {origem}: rode antes `python -m estudo figuras`", file=sys.stderr)
    for nome in FIGURAS:
        if not (destino / "figuras" / f"{nome}.png").is_file():
            _gravar(destino / f"figura_{nome}.md", f"A figura `{nome}` não foi gerada para estes resultados.\n")
            continue
        descricao = destino / "figuras" / f"{nome}.txt"
        alternativo = " ".join(descricao.read_text(encoding="utf-8").split()) if descricao.is_file() else nome
        alternativo = alternativo.replace("\\", "\\\\").replace('"', '\\"')
        _gravar(destino / f"figura_{nome}.md", f'![](_gerado/figuras/{nome}.png){{fig-alt="{alternativo}"}}\n')


def _gerar(resultados: dict, figuras: Path) -> dict:
    """Grava `docs/_variables.yml` e, do zero, a pasta `docs/_gerado`. Devolve as variáveis gravadas."""
    gerado = DOCS / "_gerado"
    if gerado.exists():
        shutil.rmtree(gerado)
    # O JSON é um YAML, e assim o comando não depende de um gravador de YAML.
    variaveis = _variaveis(resultados)
    _gravar(DOCS / "_variables.yml", json.dumps(variaveis, ensure_ascii=False, indent=2) + "\n")
    for nome, tabela in TABELAS.items():
        _gravar(gerado / f"{nome}.md", tabela(resultados))
    frases = _frases(resultados)
    for hipotese, das_condicoes in frases.items():
        _gravar(gerado / f"hipotese_{hipotese.lower()}.md", "\n\n".join(das_condicoes) + "\n")
    _gravar(gerado / "hipoteses.md", "\n\n".join(frase for das in frases.values() for frase in das) + "\n")
    _gravar(gerado / "dados_leiame.md", _dicionario_dos_dados())
    _gravar(gerado / "entradas_da_fusao.md", _entradas_da_fusao(resultados))
    _gravar(gerado / "andamento.md", _andamento())
    _gravar_figuras(figuras, gerado)
    return variaveis


def _conferir_paginas(variaveis: dict) -> None:
    """Falha quando uma página pede uma variável que não foi gravada ou cujo nome o Quarto não lê, e diz todas."""
    nomes = {".".join(caminho) for caminho, _ in _folhas(variaveis)}
    recusados = []
    for pagina in sorted(DOCS.glob("*.qmd")):
        texto = pagina.read_text(encoding="utf-8-sig")
        for pedido in PEDIDO_DE_VARIAVEL.finditer(texto):
            nome = pedido[1]
            if any(map(str.isdecimal, nome.split("."))):
                problema = f"o Quarto não lê o nome da variável «{nome}», que tem uma parte só de algarismos"
            elif nome not in nomes:
                problema = f"a variável «{nome}» não existe"
            else:
                continue
            linha = texto.count("\n", 0, pedido.start()) + 1
            recusados.append(f"{pagina.as_posix()}, linha {linha}: {problema}")
    if recusados:
        raise ErroDoSite("\n".join(["há página com pedido de variável que sairia sem o número", *recusados]))


def _ler_resultados(caminho: Path) -> dict:
    if not caminho.is_file():
        raise ErroDoSite(f"não achei o arquivo de resultados: {caminho}")
    try:
        resultados = json.loads(caminho.read_text(encoding="utf-8-sig"))
    except ValueError as erro:
        raise ErroDoSite(f"o arquivo de resultados não é um JSON: {caminho}") from erro
    if problemas := validar_resultados(resultados):
        raise ErroDoSite("\n".join(problemas))
    return resultados


# -- o README ----------------------------------------------------------------------------------------------------------
def bloco_do_leiame(resultados: dict) -> str:
    """O texto dos principais resultados, para ficar entre as marcas do README.

    É a tabela da escada na condição `dispositivo` e a frase de cada hipótese.
    """
    medidos = resultados["metodos"]
    linhas = [
        [_metodo(metodo), _inteiro(medido["n"]), _metrica(medido["recall_1"]["valor"]),
         _metrica(medido["recall_10"]["valor"]),
         f"{_metrica(medido['mrr_10']['valor'])} ({_faixa(medido['mrr_10']['intervalo'], _metrica)})"]
        for metodo in sorted(medidos, key=_ordem(METODOS)) if (medido := medidos[metodo].get("dispositivo"))]
    tabela = _tabela(["Método", "Consultas", "Recall@1", "Recall@10", "MRR@10 (intervalo de 95%)"], linhas)
    frases = "\n".join(f"- {frase}" for das in _frases(resultados).values() for frase in das)
    return (
        "Na condição `dispositivo` (o documento a partir dos artigos), nas consultas de teste:\n\n"
        f"{tabela}\nHipóteses:\n\n{frases}")


def _marcas(linhas: list[str], leiame: Path) -> tuple[int, int] | None:
    """As linhas das duas marcas do README, ou `None` quando ele não tem nenhuma."""
    achadas = [(i, linha.strip()) for i, linha in enumerate(linhas)
               if MARCA_DE_INICIO in linha or MARCA_DE_FIM in linha]
    if not achadas:
        return None
    if [marca for _, marca in achadas] != [MARCA_DE_INICIO, MARCA_DE_FIM]:
        raise ErroDoSite(
            f"{leiame}: as marcas são {MARCA_DE_INICIO} e {MARCA_DE_FIM}, uma vez cada, sozinhas na linha, nesta ordem")
    return achadas[0][0], achadas[1][0]


def _numero_lido(texto: str) -> float:
    return float(texto.replace(".", "").replace(",", "."))


def _longe(um: float, outro: float) -> bool:
    return abs(um - outro) > TOLERANCIA + 1e-9  # a folga é do ponto flutuante: 0,005 de diferença ainda passa


def _diferencas_do_bloco(escritas: list[str], esperadas: list[str], primeira: int) -> list[str]:
    """O que separa o bloco do README do que sai dos resultados. `primeira` é o número, no arquivo, da linha dele."""
    diferencas = []
    for numero, (escrita, esperada) in enumerate(zip_longest(escritas, esperadas, fillvalue=""), start=primeira):
        if NUMERO_DO_TEXTO.sub("#", escrita) != NUMERO_DO_TEXTO.sub("#", esperada):
            return [f"o bloco de resultados não é o dos resultados a partir da linha {numero}, "
                    f"onde se esperava «{esperada}»"]
        pares = zip(NUMERO_DO_TEXTO.findall(escrita), NUMERO_DO_TEXTO.findall(esperada), strict=True)
        diferencas += [f"linha {numero}: {no_bloco} no bloco e {certo} nos resultados"
                       for no_bloco, certo in pares if _longe(_numero_lido(no_bloco), _numero_lido(certo))]
    return diferencas


def _origem_das_figuras(resultados: dict) -> dict:
    """Os números que as figuras do README mostram: a MRR@10 e o intervalo da `escada` e da `troca`."""
    metodos = resultados["metodos"]

    def mostrado(medido):
        return {"mrr_10": medido["mrr_10"]["valor"], "intervalo": medido["mrr_10"]["intervalo"]}

    return {
        "escada": {nome: mostrado(condicoes["dispositivo"]) for nome, condicoes in metodos.items()
                   if "dispositivo" in condicoes},
        "troca": {nome: {condicao: mostrado(medido) for condicao, medido in condicoes.items()}
                  for nome, condicoes in metodos.items() if nome.startswith("vetor_")}}


def _numeros_com_caminho(valor: object, caminho: str = "") -> dict[str, object]:
    """Cada valor de um JSON, pelo caminho dele: `escada.bm25.intervalo.0`."""
    if isinstance(valor, (dict, list)):
        itens = valor.items() if isinstance(valor, dict) else enumerate(valor)
        achados: dict[str, object] = {}
        for chave, item in itens:
            achados |= _numeros_com_caminho(item, f"{caminho}.{chave}" if caminho else str(chave))
        return achados
    return {caminho: valor}


def _conferir_origem(resultados: dict) -> None:
    caminho = DOCS / "figuras" / "origem.json"
    try:
        gravados = _numeros_com_caminho(json.loads(caminho.read_text(encoding="utf-8-sig")))
    except (OSError, ValueError) as erro:
        raise ErroDoSite(f"{caminho}: não consegui ler. Rode com --atualizar-leiame") from erro
    certos = _numeros_com_caminho(_origem_das_figuras(resultados))
    diferencas = [f"{chave}: está só {'nas figuras' if chave in gravados else 'nos resultados'}"
                  for chave in sorted(gravados.keys() ^ certos.keys())]
    for chave in sorted(gravados.keys() & certos.keys()):
        na_figura, certo = gravados[chave], certos[chave]
        if not isinstance(na_figura, (int, float)) or _longe(na_figura, certo):
            escrito = _metrica(na_figura) if isinstance(na_figura, (int, float)) else repr(na_figura)
            diferencas.append(f"{chave} é {escrito} na figura e {_metrica(certo)} nos resultados")
    if diferencas:
        raise ErroDoSite("\n".join([f"{caminho} não é o destes resultados", *diferencas]))


def _conferir_leiame(leiame: Path, resultados: dict) -> None:
    """Se o README tem as marcas, o bloco e a origem das figuras têm de ser os destes resultados."""
    linhas = leiame.read_text(encoding="utf-8-sig").splitlines()
    marcas = _marcas(linhas, leiame)
    if marcas is None:
        return
    inicio, fim = marcas
    miolo = [linha.rstrip() for linha in linhas[inicio + 1:fim]]
    escritas = "\n".join(miolo).strip("\n").split("\n")
    if escritas == [FRASE_DE_ESPERA]:
        print(f"site: {leiame} ainda traz a frase de espera: os resultados não estão nele", file=sys.stderr)
        return
    em_branco = next((i for i, linha in enumerate(miolo) if linha), 0)
    primeira = inicio + 2 + em_branco  # a contagem de linhas do arquivo começa em 1
    if diferencas := _diferencas_do_bloco(escritas, bloco_do_leiame(resultados).split("\n"), primeira):
        raise ErroDoSite("\n".join([f"{leiame}: reveja o bloco, ou rode com --atualizar-leiame", *diferencas]))
    _conferir_origem(resultados)


def _figuras_do_leiame(resultados: dict, origem: Path) -> list[str]:
    """Os nomes das figuras que o README mostra. Falha se uma delas não foi desenhada."""
    nomes = ["escada"] + (["troca"] if _origem_das_figuras(resultados)["troca"] else [])
    if faltam := [f"{nome}.png" for nome in nomes if not (origem / f"{nome}.png").is_file()]:
        raise ErroDoSite(f"faltam em {origem}: {', '.join(faltam)}. Rode antes `python -m estudo figuras`")
    return nomes


def _atualizar_leiame(leiame: Path, resultados: dict, origem: Path, figuras: list[str]) -> None:
    """Escreve o bloco entre as marcas e leva para `docs/figuras` as figuras que o README mostra."""
    # Lido em bytes para o arquivo sair com o fim de linha que já tinha.
    texto = leiame.read_bytes().decode("utf-8-sig")
    fim_de_linha = "\r\n" if "\r\n" in texto else "\n"
    linhas = texto.split(fim_de_linha)
    inicio, fim = _marcas(linhas, leiame)
    linhas[inicio + 1:fim] = ["", *bloco_do_leiame(resultados).split("\n"), ""]
    leiame.write_bytes(fim_de_linha.join(linhas).encode("utf-8"))
    destino = DOCS / "figuras"
    destino.mkdir(parents=True, exist_ok=True)
    (destino / "troca.png").unlink(missing_ok=True)
    for nome in figuras:
        shutil.copyfile(origem / f"{nome}.png", destino / f"{nome}.png")
    gravar_json(destino / "origem.json", _origem_das_figuras(resultados))


def _render() -> int:
    """Roda `quarto render` na pasta do site e devolve o código de saída do comando `site`."""
    quarto = shutil.which("quarto")
    if quarto is None:
        aviso = "os fragmentos foram gerados, e o site não foi rendido"
        print(f"site: o Quarto não está instalado: {aviso}", file=sys.stderr)
        return 3
    if subprocess.run([quarto, "render", str(DOCS)], check=False).returncode:
        print("site: o quarto render falhou", file=sys.stderr)
        return 1
    return 0


def main(argumentos: list[str]) -> int:
    """`python -m estudo site`: gera os fragmentos e as variáveis do site, confere o README e roda o Quarto."""
    leitor = argparse.ArgumentParser(prog="python -m estudo site", description=main.__doc__)
    padrao = Path("reports/resultados.json")
    leitor.add_argument("--resultados", type=Path, default=padrao, help="(padrão: %(default)s)")
    leitor.add_argument("--sem-render", action="store_true", help="só gera os fragmentos e as variáveis")
    leitor.add_argument("--atualizar-leiame", action="store_true", help="escreve o bloco de resultados no README")
    leitor.add_argument("--leiame", type=Path, help="o README do bloco de resultados (padrão: README.md)")
    opcoes = leitor.parse_args(argumentos)
    leiame = opcoes.leiame or Path("README.md")
    figuras = opcoes.resultados.parent / "figuras"
    try:
        if not DOCS.is_dir():
            raise ErroDoSite(f"não achei a pasta {DOCS}: rode o comando na raiz do repositório")
        resultados = _ler_resultados(opcoes.resultados)
        _conferir_vereditos(resultados)
        # Só o README padrão pode faltar: o que foi indicado e não existe é engano no caminho.
        ha_leiame = leiame.is_file()
        if not ha_leiame and (opcoes.leiame or opcoes.atualizar_leiame):
            raise ErroDoSite(f"não achei o arquivo {leiame}")
        if opcoes.atualizar_leiame:
            if _marcas(leiame.read_text(encoding="utf-8-sig").splitlines(), leiame) is None:
                raise ErroDoSite(f"{leiame}: faltam as marcas {MARCA_DE_INICIO} e {MARCA_DE_FIM}")
            nomes = _figuras_do_leiame(resultados, figuras)
            _atualizar_leiame(leiame, resultados, figuras, nomes)
        elif ha_leiame:
            _conferir_leiame(leiame, resultados)
        _conferir_paginas(_gerar(resultados, figuras))
    except ErroDoSite as erro:
        print(f"site: {erro}", file=sys.stderr)
        return 1
    return 0 if opcoes.sem_render else _render()


def numeros_digitados(texto: str) -> list[str]:
    """Os números com casa decimal e as porcentagens digitados no texto de uma página, cada um com a linha.

    Não contam o que está num bloco de código cercado, os atalhos `var` e `include` do Quarto e o «95%» do intervalo.
    """
    linhas = texto.splitlines()
    return [
        f"linha {numero}: {achado}"
        for numero, (linha, codigo) in enumerate(zip(linhas, _em_bloco_de_codigo(linhas), strict=True), start=1)
        if not codigo
        for achado in NUMERO_DIGITADO.findall(ATALHO_PREENCHIDO.sub(" ", linha)) if achado != "95%"]
