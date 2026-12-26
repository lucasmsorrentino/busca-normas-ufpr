"""Leitura, escrita e validação de tudo o que o estudo grava.

A gravação é determinística: os mesmos dados dão os mesmos bytes. O fim de linha é sempre `\\n`, as linhas saem na ordem
do `id`, o JSON tem as chaves em ordem e o arquivo comprimido não guarda data nem nome.

O retrato público, numa pasta (`data/publico`, ou a de `ESTUDO_DADOS`):

- `atos.csv`: uma linha por ato, na ordem do `id`, com as colunas de `COLUNAS_DOS_ATOS`. O `id` não se repete e não tem
  letra maiúscula. As colunas de `INTEIRAS` são números inteiros. O `ano` fica vazio quando o título não traz a chave da
  norma, e as medidas do PDF e do texto podem ficar vazias quando a `situacao` não é `ok`. O `inicio_dispositivo` não
  passa de `caracteres`, que é o tamanho do texto do ato em `textos.jsonl.gz`, quando ele está lá. As colunas de
  `DOMINIOS` só aceitam os valores listados lá: `corte` é `nenhum`, e não vazio, no ato sem texto. O `url_pdf` fica
  vazio no ato de efeito individual, e só nele;
- `textos.jsonl.gz`: `id` e `texto` de cada ato com `situacao` `ok` e `efeito` `geral`, e de nenhum outro. Ato de efeito
  individual fica sem ementa e sem endereço na tabela e sem texto aqui;
- `manifesto.json`: `coletado_em` (data e hora ISO, com o «T» entre as duas), `fonte` (o endereço),
  `paginas_da_listagem` (número inteiro), `commit`, `contagens` (a saída de `contar_atos`), `arquivos` (a saída de
  `descrever_arquivos`), `omitidos` (as trocas de `cpf`, de `siape` e de `email` e os `atos` com alguma, quatro inteiros
  não negativos) e `individuais_por_lista` (número inteiro). Pode ter outras chaves.

O retrato não tem número de CPF, matrícula SIAPE nem e-mail de fora da universidade: o título e a ementa de `atos.csv` e
os textos passam pelo detector de `estudo.omitir`, e o que ele acha é defeito. A mensagem diz o arquivo, o `id` e o que
foi achado, nunca o número ou o endereço.

Os caches ficam em `cache/`, dentro do retrato. Cada um tem ao lado uma ficha, com o mesmo nome e o final `.json`:

- `denso_<configuração>_<condição>.csv.gz` é um ranking. A ficha tem `insumos` (a saída de `insumos`) e `sha256_trechos`;
- `llm_reordenar_<braço>.jsonl` é o cache de um braço do reordenamento, um arquivo para cada braço de `BRACOS_DO_LLM`:
  `sonnet` e `local`. Um braço pode existir sem o outro, e outro arquivo `llm_reordenar*.jsonl` na pasta é erro. Os dois
  têm o mesmo formato, um pedido por linha: `consulta_id`, `candidatos`, `ordem` (os mesmos atos dos candidatos), `falha`,
  `tokens_entrada`, `tokens_saida` e `segundos`, sem repetir consulta. As três medidas podem ser nulas no pedido que
  falhou. A linha pode ter outras chaves: o braço `sonnet` grava também `custo_usd`, `tokens_de_raciocinio` e `modelo`. A
  ficha tem `insumos`, `sha256_prompt` (o do arquivo `PROMPT_DO_LLM`, em bytes), `metodo_de_entrada`, `braco` (o mesmo do
  nome do arquivo), `modelo` (texto) e `servico` (objeto);
- a ficha pode ter outras chaves. Com `recorte` ou `piloto` ligado, o cache é de uma rodada parcial e não é válido;
- `exigir.txt`, opcional, lista os arquivos de cache que não podem faltar, um nome por linha.

Um cache feito com outros insumos, ou com outro prompt, é velho, e cache velho é erro. Também é erro o cache que cita,
como consulta ou como ato, um `id` que não está em `atos.csv`: quem confere é `validar_dados`, e não a leitura do cache,
que só conhece a pasta dele.

Um ranking, em memória, é `{consulta_id: [(ato_id, pontuacao), ...]}`, do melhor para o pior, com empate pelo `ato_id` e no
máximo 100 atos por consulta. Em disco, as colunas são as de `COLUNAS_DO_RANKING`, e a `posicao` começa em 1.

`resultados.json` tem as chaves de `CHAVES_DOS_RESULTADOS`, todas e só elas. Um exemplo inteiro, com números inventados,
está em `tests/fixtures/estudo/resultados_exemplo.json`. Quem confere é `validar_resultados`, que as figuras e o site chamam
antes de ler. Os nomes são os de `METODOS`, `CONDICOES` e `HIPOTESES`, um intervalo são dois números em ordem, e um objeto
pode ter outras chaves além das ditas aqui:

- `metodos`: por método e condição, `n`, `recall_1`, `recall_10` e `mrr_10`, cada métrica com `valor` e `intervalo`. O
  `valor` e os limites do intervalo vão de 0 a 1;
- `comparacoes`: uma lista de `hipotese`, `a`, `b`, `condicao`, `n`, `diferenca`, `intervalo` e `comprovado`, sem repetir a
  hipótese na mesma condição. A `diferenca` e os limites do intervalo vão de -1 a 1. `a` e `b` são métodos diferentes, os
  dois em `metodos` com a `condicao`, e são o par de `PARES_DAS_HIPOTESES`. Na H3, na H5 e na H6, o `b` é o que o
  desenvolvimento escolheu e `escolhas` diz. `comprovado` diz só que o intervalo exclui o zero, para um lado ou para o
  outro, e o zero na ponta não está excluído. Se houve ganho ou perda, quem diz é o intervalo;
- `escolhas`: `comparacao_da_h3` e `entrada_do_llm`, cada uma com um dos valores de `ESCOLHAS_DO_PAR`. A chave só é
  exigida, e conferida, quando há em `comparacoes` uma hipótese que a usa;
- `vazamento`: uma lista de `metodo`, `de`, `para`, `n`, `diferenca` e `intervalo`, com as regras de número das comparações.
  `de` e `para` são condições diferentes, e o método está em `metodos` com as duas;
- `cortes`: por grupo e por corte, `n` e o valor de cada método presente, de 0 a 1. Um método pode estar aqui sem estar em
  `metodos`. O corte `cabecalho` não pode faltar, e os grupos dele são os de `GRUPOS_DO_CABECALHO`: em `retirado`, os atos
  com `corte` `resolve` ou `artigo`; em `mantido`, os com `corte` `nenhum`, em que o documento do `dispositivo` é o texto
  inteiro. O grupo sem consulta pode faltar, e os `n` dos dois somam `populacao.teste`;
- `populacao`: `teste`, a contagem das consultas de teste;
- `nao_medidos`: uma lista de `o_que` e `motivo`, os dois com texto. O `o_que` é um método ou uma hipótese, sozinho ou
  seguido de « na condição <condição>», e nada mais. O método citado não está em `metodos`, ou não tem lá a condição
  citada;
- cada caso de `CASOS_DAS_HIPOTESES` está em `comparacoes` ou em `nao_medidos`, nunca nos dois. Em `nao_medidos`, a
  hipótese sem condição vale para todos os casos dela;
- `llm`: por braço de `BRACOS_DO_LLM`, `modelo` (texto), `servico` (objeto), `n`, `falhas`, `concordancia_da_entrada` (de 0
  a 1) e `contra_a_entrada`, um objeto com as contagens `melhora`, `piora` e `igual`: em quantas consultas a MRR@10 da
  ordem do modelo é maior, menor ou igual à da ordem de entrada guardada no cache. Na falha do modelo vale a ordem de
  entrada, e a consulta conta como igual. As três somam o `n`. O braço está aqui se, e só se, o método `llm_<braço>` está
  em `metodos`;
- `custos`: `segundos_por_consulta`, de método para número, e `llm`, com os mesmos braços da chave `llm`, cada um com
  `tokens_entrada`, `tokens_saida`, `segundos` e `falhas`. Nenhum desses números é negativo;
- `dados`: em `decada`, por década de quatro algarismos, a contagem de atos de cada `situacao` de `DOMINIOS`, todas
  presentes.

Um `n` é uma contagem. O número medido (o `valor` de uma métrica e a `diferenca` de uma comparação ou do vazamento) fica
dentro do intervalo dele, com folga de 1e-9 de cada lado para o arredondamento da conta.
"""

import argparse
import csv
import gzip
import hashlib
import io
import json
import math
import os
import zlib
from collections import Counter
from collections.abc import Callable, Iterable, Iterator, Mapping
from datetime import date, datetime
from pathlib import Path

from estudo.omitir import omitir

COLUNAS_DOS_ATOS = (
    "id", "titulo", "conselho", "tipo", "numero", "sufixo", "ano", "data_publicacao", "ementa", "url_pdf", "sha256_pdf",
    "bytes_pdf", "paginas", "paginas_ocr", "caracteres", "inicio_dispositivo", "corte", "situacao", "efeito")
INTEIRAS = ("ano", "bytes_pdf", "paginas", "paginas_ocr", "caracteres", "inicio_dispositivo")
COLUNAS_DO_RANKING = ("consulta_id", "ato_id", "posicao", "pontuacao")
MAXIMO_POR_CONSULTA = 100

# Os nomes que os resultados, as figuras e o site usam.
METODOS = ("acaso", "tfidf", "bm25", "vetor_gemma300", "vetor_e5_800", "rrf", "fusao", "llm_sonnet", "llm_local")
CONDICOES = ("inteiro", "dispositivo", "dispositivo_sem_ementa")
HIPOTESES = ("H1", "H2", "H3", "H4", "H5", "H6", "H7")
# Cada hipótese e a condição em que ela é julgada: todas no dispositivo, e a H2 também no texto inteiro.
CASOS_DAS_HIPOTESES = (*((hipotese, "dispositivo") for hipotese in HIPOTESES), ("H2", "inteiro"))
# O `a` e o `b` de cada hipótese. Onde o `b` sai do desenvolvimento, no lugar dele vai a chave de `escolhas`.
PARES_DAS_HIPOTESES = {
    "H1": ("bm25", "tfidf"), "H2": ("vetor_gemma300", "vetor_e5_800"), "H3": ("rrf", "comparacao_da_h3"),
    "H4": ("fusao", "rrf"), "H5": ("llm_sonnet", "entrada_do_llm"), "H6": ("llm_local", "entrada_do_llm"),
    "H7": ("llm_sonnet", "llm_local")}
# O que cada uma dessas chaves de `escolhas` aceita.
ESCOLHAS_DO_PAR = {"comparacao_da_h3": ("bm25", "vetor_gemma300"), "entrada_do_llm": ("bm25", "rrf", "fusao")}

# Os grupos do corte pelo cabeçalho: o ato em que o começo do dispositivo foi achado e o ato em que não foi.
GRUPOS_DO_CABECALHO = ("retirado", "mantido")

# Os valores que cada coluna de categoria aceita. O vazio do conselho é o título que não diz qual é.
DOMINIOS = {
    "conselho": ("CEPE", "COUN", "COPLAD", "CONCUR", ""),
    "tipo": ("resolucao", "instrucao_normativa", "outro"),
    "corte": ("resolve", "artigo", "nenhum"),
    "situacao": ("ok", "sem_pdf", "sem_texto", "ilegivel"),
    "efeito": ("geral", "individual"),
}

ATOS = "atos.csv"
TEXTOS = "textos.jsonl.gz"
MANIFESTO = "manifesto.json"
BRACOS_DO_LLM = ("sonnet", "local")
PROMPT_DO_LLM = Path(__file__).resolve().parent / "prompts" / "reordenar.txt"

CHAVES_DO_MANIFESTO = {
    "coletado_em": str, "fonte": str, "paginas_da_listagem": int, "commit": str, "contagens": dict, "arquivos": dict,
    "omitidos": dict, "individuais_por_lista": int}
CONTAGENS_DOS_OMITIDOS = ("cpf", "siape", "email", "atos")
# O que a validação diz ter achado, e os tipos do detector que cada dizer junta.
DADOS_DE_PESSOA = (("número de CPF ou SIAPE", ("cpf", "siape")), ("e-mail de fora da universidade", ("email",)))
CHAVES_DO_CACHE_DENSO = {"insumos": dict, "sha256_trechos": str}
CHAVES_DO_CACHE_LLM = {
    "insumos": dict, "sha256_prompt": str, "metodo_de_entrada": str, "braco": str, "modelo": str, "servico": dict}
CHAVES_DOS_RESULTADOS = {
    "proveniencia": dict, "dados": dict, "populacao": dict, "escolhas": dict, "metodos": dict, "comparacoes": list,
    "vazamento": list, "cortes": dict, "fusao": dict, "llm": dict, "custos": dict, "nao_medidos": list}
NOMES_DOS_TIPOS = {str: "um texto", int: "um número inteiro", dict: "um objeto", list: "uma lista"}

Ranking = dict[str, list[tuple[str, float]]]


def pasta_dos_dados() -> Path:
    """A pasta do retrato público: a de `ESTUDO_DADOS` ou, sem ela, `data/publico` na raiz do repositório.

    O pacote pode estar na raiz ou dentro de `src/`: nos dois casos a raiz é a do repositório. Uma pasta `src` com `.git`
    é o próprio repositório, clonado com esse nome.
    """
    if escolhida := os.environ.get("ESTUDO_DADOS"):
        return Path(escolhida)
    raiz = Path(__file__).resolve().parents[1]
    if raiz.name == "src" and not (raiz / ".git").exists():
        raiz = raiz.parent
    return raiz / "data" / "publico"


# -- bytes ---------------------------------------------------------------------------------------------------------
def _gravar(caminho: Path, conteudo: str) -> None:
    """Grava em UTF-8, sem trocar o fim de linha. O que termina em `.gz` sai comprimido, sem data nem nome dentro."""
    caminho = Path(caminho)
    caminho.parent.mkdir(parents=True, exist_ok=True)
    corpo = conteudo.encode("utf-8")
    if caminho.suffix == ".gz":
        memoria = io.BytesIO()
        with gzip.GzipFile(filename="", mode="wb", fileobj=memoria, mtime=0) as comprimido:
            comprimido.write(corpo)
        corpo = memoria.getvalue()
    caminho.write_bytes(corpo)


def _ler(caminho: Path) -> str:
    corpo = Path(caminho).read_bytes()
    return (gzip.decompress(corpo) if Path(caminho).suffix == ".gz" else corpo).decode("utf-8")


def _sha256(caminho: Path) -> str:
    return hashlib.sha256(Path(caminho).read_bytes()).hexdigest()


def _ler_tabela(caminho: Path) -> tuple[list[str], list[list[str]]]:
    """O cabeçalho e as linhas de um CSV, como estão no arquivo."""
    linhas = list(csv.reader(io.StringIO(_ler(caminho), newline=""), strict=True))
    return (linhas[0], linhas[1:]) if linhas else ([], [])


def _gravar_tabela(caminho: Path, colunas: Iterable[str], linhas: Iterable[Iterable]) -> None:
    memoria = io.StringIO(newline="")
    escritor = csv.writer(memoria, lineterminator="\n")
    escritor.writerow(colunas)
    escritor.writerows(linhas)
    _gravar(caminho, memoria.getvalue())


def _ler_linhas_json(caminho: Path) -> list:
    # Só o `\n` separa: o texto de um ato pode ter outras quebras de linha do Unicode, que `splitlines` cortaria.
    return [json.loads(linha) for linha in _ler(caminho).split("\n") if linha]


def _ler_json(caminho: Path) -> dict:
    lido = json.loads(_ler(caminho))
    if not isinstance(lido, dict):
        raise ValueError(f"{Path(caminho).name}: não é um objeto JSON")
    return lido


def gravar_json(caminho: Path, dados: Mapping) -> None:
    """Grava um objeto JSON com as chaves em ordem. Serve ao manifesto, à ficha dos caches e aos resultados."""
    _gravar(caminho, json.dumps(dados, ensure_ascii=False, indent=2, sort_keys=True) + "\n")


# -- o retrato -----------------------------------------------------------------------------------------------------
def ler_atos(pasta: Path) -> list[dict]:
    """Os atos de `atos.csv`, na ordem do arquivo. As colunas inteiras vêm como `int`, ou `None` se vazias."""
    colunas, linhas = _ler_tabela(Path(pasta) / ATOS)
    if tuple(colunas) != COLUNAS_DOS_ATOS:
        raise ValueError(f"{ATOS}: as colunas não são as do contrato")
    atos = [dict(zip(COLUNAS_DOS_ATOS, linha, strict=True)) for linha in linhas]
    return [ato | {coluna: int(ato[coluna]) if ato[coluna] else None for coluna in INTEIRAS} for ato in atos]


def gravar_atos(pasta: Path, atos: Iterable[Mapping]) -> None:
    """Grava `atos.csv` na ordem do `id`. Cada ato tem de ter as colunas do contrato, sem faltar nem sobrar."""
    atos = sorted(atos, key=lambda ato: ato["id"])
    for ato in atos:
        if erradas := set(COLUNAS_DOS_ATOS) ^ set(ato):
            raise ValueError(f"ato {ato['id']}: coluna faltando ou sobrando: {', '.join(sorted(erradas))}")
    _gravar_tabela(Path(pasta) / ATOS, COLUNAS_DOS_ATOS, ([ato[c] for c in COLUNAS_DOS_ATOS] for ato in atos))


def _pares_dos_textos(pasta: Path) -> list[tuple[str, str]]:
    """Cada linha de `textos.jsonl.gz` como `(id, texto)`, com as repetidas."""
    pares = []
    for n, linha in enumerate(_ler_linhas_json(Path(pasta) / TEXTOS), 1):
        if not (isinstance(linha, dict) and set(linha) == {"id", "texto"}
                and all(isinstance(valor, str) for valor in linha.values())):
            raise ValueError(f"{TEXTOS}: a linha {n} não tem só «id» e «texto», os dois de texto")
        pares.append((linha["id"], linha["texto"]))
    return pares


def ler_textos(pasta: Path) -> dict[str, str]:
    """O texto extraído de cada ato publicado, pelo `id`."""
    return dict(_pares_dos_textos(pasta))


def gravar_textos(pasta: Path, textos: Mapping[str, str]) -> None:
    """Grava `textos.jsonl.gz`, uma linha por ato, na ordem do `id`."""
    _gravar(Path(pasta) / TEXTOS, "".join(
        json.dumps({"id": id_, "texto": textos[id_]}, ensure_ascii=False) + "\n" for id_ in sorted(textos)))


def ler_manifesto(pasta: Path) -> dict:
    return _ler_json(Path(pasta) / MANIFESTO)


def gravar_manifesto(pasta: Path, manifesto: Mapping) -> None:
    gravar_json(Path(pasta) / MANIFESTO, manifesto)


def insumos(pasta: Path) -> dict[str, str]:
    """O `sha256` de `atos.csv` e de `textos.jsonl.gz`, pelo nome do arquivo. É o que todo cache guarda."""
    return {nome: _sha256(Path(pasta) / nome) for nome in (ATOS, TEXTOS)}


def contar_atos(atos: Iterable[Mapping]) -> dict[str, dict[str, int]]:
    """As contagens do manifesto: por `situacao`, por `efeito` e por `corte`, com os valores que não aparecem em zero."""
    atos = list(atos)
    contagens = {}
    for coluna in ("situacao", "efeito", "corte"):
        achados = Counter(ato[coluna] for ato in atos)
        contagens[coluna] = {valor: achados[valor] for valor in DOMINIOS[coluna]}
    return contagens


def descrever_arquivos(pasta: Path) -> dict[str, dict]:
    """A parte `arquivos` do manifesto: `sha256`, `bytes` e `linhas` (os atos, sem o cabeçalho) de cada arquivo."""
    pasta = Path(pasta)
    linhas = {ATOS: len(_ler_tabela(pasta / ATOS)[1]), TEXTOS: len(_ler_linhas_json(pasta / TEXTOS))}
    return {nome: {"sha256": _sha256(pasta / nome), "bytes": (pasta / nome).stat().st_size, "linhas": linhas[nome]}
            for nome in (ATOS, TEXTOS)}


# -- rankings e caches ---------------------------------------------------------------------------------------------
def _ordenar(lista: Iterable[tuple[str, float]]) -> list[tuple[str, float]]:
    return sorted(lista, key=lambda par: (-par[1], par[0]))[:MAXIMO_POR_CONSULTA]


def gravar_ranking(caminho: Path, ranking: Mapping[str, Iterable[tuple[str, float]]]) -> None:
    """Grava um ranking em `.csv.gz`: do melhor para o pior, empate pelo `ato_id`, no máximo 100 atos por consulta.

    Consulta sem nenhum ato não ocupa linha: ela não volta na leitura.
    """
    _gravar_tabela(caminho, COLUNAS_DO_RANKING, (
        (consulta, ato, posicao, repr(float(pontuacao)))
        for consulta in sorted(ranking)
        for posicao, (ato, pontuacao) in enumerate(_ordenar(ranking[consulta]), 1)))


def ler_ranking(caminho: Path) -> Ranking:
    """O ranking de um `.csv.gz`, por consulta. Arquivo fora do formato ou da ordem levanta `ValueError`."""
    nome = Path(caminho).name
    colunas, linhas = _ler_tabela(caminho)
    if tuple(colunas) != COLUNAS_DO_RANKING:
        raise ValueError(f"{nome}: as colunas não são {', '.join(COLUNAS_DO_RANKING)}")
    ranking: Ranking = {}
    for n, linha in enumerate(linhas, 2):
        try:
            consulta, ato, posicao, pontuacao = linha
            lista = ranking.setdefault(consulta, [])
            lista.append((ato, float(pontuacao)))
            certa = int(posicao) == len(lista) and math.isfinite(lista[-1][1])
        except ValueError:
            certa = False
        if not certa:
            raise ValueError(f"{nome}: a linha {n} está fora do formato")
    for consulta, lista in ranking.items():
        if lista != _ordenar(lista) or len({ato for ato, _ in lista}) != len(lista):
            raise ValueError(f"{nome}: a lista da consulta {consulta} está fora de ordem, repete ato ou passa de "
                             f"{MAXIMO_POR_CONSULTA}")
    return ranking


def ler_cache_denso(pasta: Path, configuracao: str, condicao: str) -> tuple[Ranking, dict]:
    """O ranking de uma configuração de vetor e a ficha dele. `pasta` é a que tem os arquivos do cache."""
    nome = f"denso_{configuracao}_{condicao}"
    return ler_ranking(Path(pasta) / f"{nome}.csv.gz"), _ler_json(Path(pasta) / f"{nome}.json")


def _pedido_certo(pedido: object) -> bool:
    """Diz se uma linha do cache do LLM tem os campos e os tipos do contrato."""
    if not isinstance(pedido, dict):
        return False
    candidatos, ordem, falha = (pedido.get(campo) for campo in ("candidatos", "ordem", "falha"))
    listas = all(isinstance(lista, list) and all(isinstance(ato, str) for ato in lista) for lista in (candidatos, ordem))
    if not (listas and sorted(candidatos) == sorted(ordem) and isinstance(falha, bool)):
        return False
    # O pedido com falha do modelo pode não ter medida. Erro do serviço não chega ao cache.
    medidas = [pedido.get(campo) for campo in ("tokens_entrada", "tokens_saida", "segundos")]
    return isinstance(pedido.get("consulta_id"), str) and all(
        falha if medida is None else isinstance(medida, (int, float)) for medida in medidas)


def _ler_pedidos(caminho: Path) -> list[dict]:
    pedidos = _ler_linhas_json(caminho)
    vistas = set()
    for n, pedido in enumerate(pedidos, 1):
        if not _pedido_certo(pedido):
            raise ValueError(f"{caminho.name}: a linha {n} está fora do formato")
        if pedido["consulta_id"] in vistas:
            raise ValueError(f"{caminho.name}: a linha {n} é de uma consulta repetida")
        vistas.add(pedido["consulta_id"])
    return pedidos


def cache_llm(braco: str) -> str:
    """O nome do arquivo do cache de um braço do reordenamento."""
    if braco not in BRACOS_DO_LLM:
        raise ValueError(f"braço do reordenamento desconhecido: {braco!r}")
    return f"llm_reordenar_{braco}.jsonl"


def ler_cache_llm(pasta: Path, braco: str) -> tuple[list[dict], dict]:
    """Os pedidos de um braço do reordenamento, na ordem do arquivo, e a ficha deles. `pasta` é a que tem os caches."""
    caminho = Path(pasta) / cache_llm(braco)
    return _ler_pedidos(caminho), _ler_json(caminho.with_suffix(".json"))


# -- validação -----------------------------------------------------------------------------------------------------
def _tentar(problemas: list[str], nome: str, ler: Callable):
    """O que `ler` devolve. Se o arquivo falta ou não se lê, anota o problema e devolve `None`."""
    try:
        return ler()
    except FileNotFoundError as erro:
        problemas.append(f"falta o arquivo {Path(erro.filename or nome).name}")
    except (OSError, EOFError, zlib.error, csv.Error, ValueError) as erro:
        problemas.append(f"{nome}: não se lê: {erro}")
    return None


def _e_data(texto: str) -> bool:
    try:
        return date.fromisoformat(texto).isoformat() == texto
    except ValueError:
        return False


def _e_data_e_hora(texto: str) -> bool:
    try:
        datetime.fromisoformat(texto)
    except ValueError:
        return False
    # Só a data também se lê: a hora vem depois do «T».
    return "T" in texto


def _e_inteiro(valor: str) -> bool:
    return valor.isascii() and valor.isdigit()


def _numerar(linhas: Iterable[Iterable[str]]) -> Iterator[int]:
    """O número de cada linha da tabela no arquivo: o cabeçalho é a 1, e o campo com quebra ocupa mais de uma."""
    numero = 2
    for campos in linhas:
        yield numero
        numero += 1 + sum(campo.count("\n") for campo in campos)


def _dados_de_pessoa(texto: str) -> list[str]:
    """O que o detector da montagem acha no texto, dito sem o valor."""
    achados = omitir(texto)[1]
    return [o_que for o_que, tipos in DADOS_DE_PESSOA if any(achados[tipo] for tipo in tipos)]


def _problemas_do_ato(ato: Mapping[str, str]) -> list[str]:
    """Os defeitos de uma linha da tabela, com os valores ainda em texto."""
    problemas = [] if ato["id"] else ["o id está vazio"]
    if ato["id"] != ato["id"].lower():
        problemas.append("o id tem letra maiúscula")
    for coluna in INTEIRAS:
        valor = ato[coluna]
        # Título sem chave não tem ano, e ato sem PDF ou sem texto pode não ter as medidas dele.
        pode_faltar = coluna == "ano" or ato["situacao"] != "ok"
        if not (_e_inteiro(valor) or not valor and pode_faltar):
            problemas.append(f"{coluna} não é um número inteiro: {valor!r}")
    inicio, caracteres = ato["inicio_dispositivo"], ato["caracteres"]
    if _e_inteiro(inicio) and _e_inteiro(caracteres) and int(inicio) > int(caracteres):
        problemas.append(f"inicio_dispositivo ({inicio}) é maior que caracteres ({caracteres})")
    if not _e_data(ato["data_publicacao"]):
        problemas.append(f"data_publicacao não é uma data aaaa-mm-dd: {ato['data_publicacao']!r}")
    for coluna, aceitos in DOMINIOS.items():
        if ato[coluna] not in aceitos:
            problemas.append(f"{coluna} fora do domínio: {ato[coluna]!r}")
    if ato["efeito"] == "individual":
        problemas += [f"é de efeito individual e está com {nome}"
                      for coluna, nome in (("ementa", "a ementa"), ("url_pdf", "o url_pdf")) if ato[coluna]]
    elif not ato["url_pdf"]:
        problemas.append("o url_pdf está vazio, e o ato não é de efeito individual")
    # A mensagem não repete o que achou: ela pode ir para um registro público.
    problemas += [f"{nome} tem {o_que}" for coluna, nome in (("titulo", "o título"), ("ementa", "a ementa"))
                  for o_que in _dados_de_pessoa(ato[coluna])]
    return problemas


def _conferir_atos(problemas: list[str], pasta: Path) -> list[dict[str, str]] | None:
    """As linhas da tabela, em texto, ou `None` se elas não servem para conferir os outros arquivos."""
    tabela = _tentar(problemas, ATOS, lambda: _ler_tabela(pasta / ATOS))
    if tabela is None:
        return None
    colunas, linhas = tabela
    if tuple(colunas) != COLUNAS_DOS_ATOS:
        faltam = [c for c in COLUNAS_DOS_ATOS if c not in colunas]
        sobram = [c for c in colunas if c not in COLUNAS_DOS_ATOS]
        problemas += [f"{ATOS}: falta a coluna {c}" for c in faltam] + [f"{ATOS}: sobra a coluna {c!r}" for c in sobram]
        if not faltam and not sobram:
            problemas.append(f"{ATOS}: as colunas estão fora de ordem ou repetidas")
        return None
    curtas = [(n, len(linha)) for n, linha in zip(_numerar(linhas), linhas) if len(linha) != len(COLUNAS_DOS_ATOS)]
    if curtas:
        problemas += [f"{ATOS}: o ato da linha {n} tem {campos} campos, e não {len(COLUNAS_DOS_ATOS)}"
                      for n, campos in curtas]
        return None
    atos = [dict(zip(COLUNAS_DOS_ATOS, linha, strict=True)) for linha in linhas]
    # Id vazio ou repetido já tem o próprio aviso, e não entra na conferência da ordem.
    vezes, anterior = Counter(ato["id"] for ato in atos), ""
    for numero, ato in zip(_numerar(linhas), atos):
        achados = _problemas_do_ato(ato)
        if ato["id"] and vezes[ato["id"]] == 1:
            if ato["id"] < anterior:
                achados.append(f"está fora da ordem do id: vem depois de {anterior}")
            anterior = ato["id"]
        problemas += [f"{ATOS}: linha {numero}: ato {ato['id']}: {achado}" for achado in achados]
    problemas += [f"{ATOS}: ato {id_}: id repetido" for id_, n in vezes.items() if n > 1]
    return atos


def _conferir_textos(problemas: list[str], pasta: Path, atos: list[dict[str, str]] | None) -> None:
    pares = _tentar(problemas, TEXTOS, lambda: _pares_dos_textos(pasta))
    if pares is None:
        return
    vezes = Counter(id_ for id_, _ in pares)
    problemas += [f"{TEXTOS}: ato {id_}: id repetido" for id_, n in vezes.items() if n > 1]
    problemas += [f"{TEXTOS}: ato {id_}: o texto tem {o_que}" for id_, texto in pares for o_que in _dados_de_pessoa(texto)]
    if atos is None:
        return
    textos, por_id = dict(pares), {ato["id"]: ato for ato in atos}
    for id_ in textos:
        if id_ not in por_id:
            problemas.append(f"{TEXTOS}: ato {id_}: não está em {ATOS}")
        elif por_id[id_]["efeito"] == "individual":
            problemas.append(f"{TEXTOS}: ato {id_}: é de efeito individual e está com o texto")
        elif por_id[id_]["situacao"] != "ok":
            problemas.append(f"{TEXTOS}: ato {id_}: tem texto, e a situacao é {por_id[id_]['situacao']!r}")
    problemas += [f"{TEXTOS}: ato {id_}: é ok e geral e está sem texto" for id_, ato in por_id.items()
                  if (ato["situacao"], ato["efeito"]) == ("ok", "geral") and not textos.get(id_, "").strip()]
    # O tamanho só se confere no texto que não tem outro defeito: nos demais, o aviso de cima já basta.
    for numero, ato in zip(_numerar(ato.values() for ato in atos), atos):
        texto, caracteres = textos.get(ato["id"], ""), ato["caracteres"]
        if ((ato["situacao"], ato["efeito"]) == ("ok", "geral") and texto.strip() and vezes[ato["id"]] == 1
                and _e_inteiro(caracteres) and int(caracteres) != len(texto)):
            problemas.append(f"{ATOS}: linha {numero}: ato {ato['id']}: caracteres é {caracteres}, e o texto em "
                             f"{TEXTOS} tem {len(texto)}")


def _e_do_tipo(valor: object, tipo: type) -> bool:
    # Em Python, `true` e `false` também são `int`.
    return isinstance(valor, tipo) and not (tipo is int and isinstance(valor, bool))


def _conferir_chaves(nome: str, dados: Mapping, tipos: Mapping[str, type]) -> list[str]:
    """As chaves que faltam e as que têm outro tipo."""
    return [f"{nome}: falta a chave {chave}" for chave in tipos if chave not in dados] + [
        f"{nome}: a chave {chave} não é {NOMES_DOS_TIPOS[tipo]}" for chave, tipo in tipos.items()
        if chave in dados and not _e_do_tipo(dados[chave], tipo)]


def _conferir_manifesto(problemas: list[str], pasta: Path, atos: list[dict[str, str]] | None) -> None:
    manifesto = _tentar(problemas, MANIFESTO, lambda: ler_manifesto(pasta))
    if manifesto is None:
        return
    problemas += _conferir_chaves(MANIFESTO, manifesto, CHAVES_DO_MANIFESTO)
    if isinstance(coletado := manifesto.get("coletado_em"), str) and not _e_data_e_hora(coletado):
        problemas.append(f"{MANIFESTO}: a chave coletado_em não é uma data e hora ISO: {coletado!r}")
    if isinstance(omitidos := manifesto.get("omitidos"), dict):
        problemas += _conferir_campos(f"{MANIFESTO}: omitidos", omitidos,
                                      dict.fromkeys(CONTAGENS_DOS_OMITIDOS, _CONTAGEM))
    if atos is not None and isinstance(contagens := manifesto.get("contagens"), dict):
        for coluna, certa in contar_atos(atos).items():
            anotada = contagens.get(coluna)
            if not isinstance(anotada, dict) or Counter(anotada) != Counter(certa):
                problemas.append(f"{MANIFESTO}: a contagem por {coluna} não bate com {ATOS}")
    if isinstance(arquivos := manifesto.get("arquivos"), dict):
        # Arquivo que falta ou não se lê já foi anotado por quem o conferiu.
        descritos = _tentar([], MANIFESTO, lambda: descrever_arquivos(pasta)) or {}
        for nome, certo in descritos.items():
            anotado = arquivos.get(nome)
            anotado = anotado if isinstance(anotado, dict) else {}
            problemas += [f"{MANIFESTO}: {campo} de {nome} não bate com o arquivo" for campo, valor in certo.items()
                          if anotado.get(campo) != valor]


def _conferir_ficha(nome: str, ficha: Mapping, atuais: Mapping[str, str], chaves: Mapping[str, type]) -> list[str]:
    """O que vale para a ficha de todo cache: os campos, os insumos de agora e não ser rodada parcial."""
    problemas = _conferir_chaves(nome, ficha, chaves)
    if isinstance(guardados := ficha.get("insumos"), dict):
        problemas += [f"{nome}: cache velho: o sha256 de {insumo} não é o de agora" for insumo, sha in atuais.items()
                      if guardados.get(insumo) != sha]
    return problemas + [f"{nome}: é de uma rodada parcial ({marca})" for marca in ("recorte", "piloto")
                        if ficha.get(marca) not in (None, False)]


def _conferir_citados(nome: str, conhecidos: set[str], consultas: Iterable[str], atos: Iterable[str]) -> list[str]:
    """As consultas e os atos de um cache que não estão na tabela, um aviso por id."""
    return [f"{nome}: a consulta {id_} não está em {ATOS}" for id_ in sorted(set(consultas) - conhecidos)] + [
        f"{nome}: o ato {id_} não está em {ATOS}" for id_ in sorted(set(atos) - conhecidos)]


def _conferir_cache_llm(
        problemas: list[str], arquivo: Path, braco: str, conhecidos: set[str] | None, atuais: Mapping[str, str]) -> None:
    """O cache de um braço do reordenamento: as linhas e a ficha."""
    ficha = arquivo.with_suffix(".json")
    pedidos = _tentar(problemas, arquivo.name, lambda: _ler_pedidos(arquivo))
    if pedidos is not None and conhecidos is not None:
        # A ordem é uma permutação dos candidatos: conferir um basta.
        problemas += _conferir_citados(arquivo.name, conhecidos, (p["consulta_id"] for p in pedidos),
                                       (ato for p in pedidos for ato in p["candidatos"]))
    if (lida := _tentar(problemas, ficha.name, lambda: _ler_json(ficha))) is None:
        return
    problemas += _conferir_ficha(ficha.name, lida, atuais, CHAVES_DO_CACHE_LLM)
    if isinstance(anotado := lida.get("braco"), str) and anotado != braco:
        problemas.append(f"{ficha.name}: a chave braco é {anotado!r}, e o arquivo é do braço {braco!r}")
    if not PROMPT_DO_LLM.is_file():
        problemas.append(f"{ficha.name}: o prompt {PROMPT_DO_LLM.name} não está no pacote")
    elif isinstance(guardado := lida.get("sha256_prompt"), str) and guardado != _sha256(PROMPT_DO_LLM):
        problemas.append(f"{ficha.name}: cache velho: o sha256 do prompt não é o de agora")


def _conferir_caches(problemas: list[str], pasta: Path, atos: list[dict[str, str]] | None) -> None:
    conhecidos = None if atos is None else {ato["id"] for ato in atos}
    cache = pasta / "cache"
    exigir = cache / "exigir.txt"
    if exigir.exists():
        exigidos = _tentar(problemas, exigir.name, lambda: _ler(exigir).split("\n")) or []
        problemas += [f"{exigir.name}: falta o cache {nome.strip()}" for nome in exigidos
                      if nome.strip() and not (cache / nome.strip()).is_file()]
    atuais = {nome: _sha256(pasta / nome) for nome in (ATOS, TEXTOS) if (pasta / nome).is_file()}
    for arquivo in sorted(cache.glob("denso_*.csv.gz")):
        ficha = arquivo.with_name(arquivo.name.removesuffix(".csv.gz") + ".json")
        ranking = _tentar(problemas, arquivo.name, lambda arquivo=arquivo: ler_ranking(arquivo))
        if ranking is not None and conhecidos is not None:
            citados = (ato for lista in ranking.values() for ato, _ in lista)
            problemas += _conferir_citados(arquivo.name, conhecidos, ranking, citados)
        if (lida := _tentar(problemas, ficha.name, lambda ficha=ficha: _ler_json(ficha))) is not None:
            problemas += _conferir_ficha(ficha.name, lida, atuais, CHAVES_DO_CACHE_DENSO)
    bracos = {cache_llm(braco): braco for braco in BRACOS_DO_LLM}
    for arquivo in sorted(cache.glob("llm_reordenar*.jsonl")):
        if (braco := bracos.get(arquivo.name)) is None:
            problemas.append(f"{arquivo.name}: não é o cache de um braço do reordenamento "
                             f"({', '.join(BRACOS_DO_LLM)})")
        else:
            _conferir_cache_llm(problemas, arquivo, braco, conhecidos, atuais)


def validar_dados(pasta: Path) -> list[str]:
    """Os defeitos do retrato, do manifesto e dos caches de `pasta`, um por linha de texto. Lista vazia é válido."""
    pasta = Path(pasta)
    problemas: list[str] = []
    atos = _conferir_atos(problemas, pasta)
    _conferir_textos(problemas, pasta, atos)
    _conferir_manifesto(problemas, pasta, atos)
    _conferir_caches(problemas, pasta, atos)
    return [" ".join(problema.split()) for problema in problemas]


# -- validação dos resultados --------------------------------------------------------------------------------------
def ler_nao_medido(o_que: object) -> tuple[str, str | None] | None:
    """O método ou a hipótese de um `o_que` e a condição dele, ou `None` nela quando vale para todas.

    Devolve `None` se o texto não é de uma das formas do contrato: o nome, sozinho ou com « na condição <condição>».
    """
    if not isinstance(o_que, str):
        return None
    nome, separador, condicao = o_que.partition(" na condição ")
    if nome not in METODOS + HIPOTESES or separador and condicao not in CONDICOES:
        return None
    return nome, condicao or None


def _e_numero(valor: object) -> bool:
    return _e_do_tipo(valor, int) or isinstance(valor, float) and math.isfinite(valor)


def _e_intervalo(valor: object) -> bool:
    return (isinstance(valor, (list, tuple)) and len(valor) == 2 and all(_e_numero(limite) for limite in valor)
            and valor[0] <= valor[1])


def _intervalo_entre(minimo: int, maximo: int) -> tuple[Callable, str]:
    """A regra do intervalo cujos dois limites ficam de `minimo` a `maximo`."""
    return (lambda valor: _e_intervalo(valor) and minimo <= valor[0] and valor[1] <= maximo,
            f"um par de números de {minimo} a {maximo} em ordem")


# O que um campo dos resultados aceita: o teste do valor e como dizer, no problema, o que se esperava.
_NAO_NEGATIVO = (lambda valor: _e_numero(valor) and valor >= 0, "um número não negativo")
_CONTAGEM = (lambda valor: _e_do_tipo(valor, int) and valor >= 0, "um número inteiro não negativo")
_PARCELA = (lambda valor: _e_numero(valor) and 0 <= valor <= 1, "um número de 0 a 1")
_DIFERENCA = (lambda valor: _e_numero(valor) and -1 <= valor <= 1, "um número de -1 a 1")
_BOOLEANO = (lambda valor: isinstance(valor, bool), "verdadeiro ou falso")
_TEXTO = (lambda valor: isinstance(valor, str), "um texto")
_TEXTO_ESCRITO = (lambda valor: isinstance(valor, str) and valor.strip() != "", "um texto com algo escrito")
_OBJETO = (lambda valor: isinstance(valor, dict), "um objeto")
_METODO = (lambda valor: valor in METODOS, "um método do estudo")
_CONDICAO = (lambda valor: valor in CONDICOES, "uma condição do estudo")
_HIPOTESE = (lambda valor: valor in HIPOTESES, "uma hipótese do estudo")
_O_QUE = (lambda valor: ler_nao_medido(valor) is not None,
          "um método ou uma hipótese do estudo, sozinho ou seguido de « na condição <condição>»")

_METRICAS = ("recall_1", "recall_10", "mrr_10")
_CAMPOS_DA_MEDIDA = {"n": _CONTAGEM} | dict.fromkeys(_METRICAS, _OBJETO)
_CAMPOS_DA_METRICA = {"valor": _PARCELA, "intervalo": _intervalo_entre(0, 1)}
# A diferença entre duas medidas, nas comparações e no vazamento.
_CAMPOS_DA_DIFERENCA = {"n": _CONTAGEM, "diferenca": _DIFERENCA, "intervalo": _intervalo_entre(-1, 1)}
_CAMPOS_DA_COMPARACAO = {"hipotese": _HIPOTESE, "a": _METODO, "b": _METODO, "condicao": _CONDICAO} | (
    _CAMPOS_DA_DIFERENCA | {"comprovado": _BOOLEANO})
_CAMPOS_DO_VAZAMENTO = {"metodo": _METODO, "de": _CONDICAO, "para": _CONDICAO} | _CAMPOS_DA_DIFERENCA
_CAMPOS_DO_NAO_MEDIDO = {"o_que": _O_QUE, "motivo": _TEXTO_ESCRITO}
_CAMPOS_DO_BRACO = {
    "modelo": _TEXTO, "servico": _OBJETO, "n": _CONTAGEM, "falhas": _CONTAGEM, "concordancia_da_entrada": _PARCELA,
    "contra_a_entrada": _OBJETO}
_CAMPOS_DA_CONTAGEM_CONTRA_A_ENTRADA = dict.fromkeys(("melhora", "piora", "igual"), _CONTAGEM)
_CAMPOS_DOS_CUSTOS = {"segundos_por_consulta": _OBJETO, "llm": _OBJETO}
_CAMPOS_DO_CUSTO_DO_BRACO = dict.fromkeys(("tokens_entrada", "tokens_saida", "segundos", "falhas"), _NAO_NEGATIVO)
_CAMPOS_DA_DECADA = dict.fromkeys(DOMINIOS["situacao"], _CONTAGEM)
# O número medido pode passar do limite do intervalo só pelo arredondamento da conta.
_FOLGA = 1e-9


def _conferir_campos(lugar: str, objeto: object, campos: Mapping[str, tuple[Callable, str]]) -> list[str]:
    """Os campos que faltam num objeto e os que têm outro valor. Campo a mais passa."""
    if not isinstance(objeto, dict):
        return [f"{lugar}: não é um objeto"]
    return [f"{lugar}: falta {campo}" for campo in campos if campo not in objeto] + [
        f"{lugar}: {campo} não é {esperado}: {objeto[campo]!r}" for campo, (aceita, esperado) in campos.items()
        if campo in objeto and not aceita(objeto[campo])]


def _conferir_medido(lugar: str, objeto: object, campos: Mapping[str, tuple[Callable, str]], medido: str) -> list[str]:
    """Os campos de um objeto com um número medido e o intervalo dele, e o número dentro do intervalo.

    Só se confere o lugar do número quando ele e o intervalo estão certos: o torto já tem o próprio aviso.
    """
    problemas = _conferir_campos(lugar, objeto, campos)
    if isinstance(objeto, dict) and all(c in objeto and campos[c][0](objeto[c]) for c in (medido, "intervalo")):
        valor, (inferior, superior) = objeto[medido], objeto["intervalo"]
        if not inferior - _FOLGA <= valor <= superior + _FOLGA:
            problemas.append(f"{lugar}: {medido} está fora do intervalo: {valor!r}, e o intervalo vai de {inferior!r} "
                             f"a {superior!r}")
    return problemas


def _itens(valor: object) -> list[tuple]:
    """Os pares de um objeto. O que não é objeto já foi anotado por quem conferiu o campo, e não tem nenhum."""
    return list(valor.items()) if isinstance(valor, dict) else []


def _conferir_metodos(metodos: Mapping) -> list[str]:
    problemas = []
    for metodo, condicoes in metodos.items():
        lugar = f"metodos.{metodo}"
        if metodo not in METODOS:
            problemas.append(f"{lugar}: não é um método do estudo")
        problemas += _conferir_campos(lugar, condicoes, {})
        for condicao, medida in _itens(condicoes):
            if condicao not in CONDICOES:
                problemas.append(f"{lugar}.{condicao}: não é uma condição do estudo")
            problemas += _conferir_campos(f"{lugar}.{condicao}", medida, _CAMPOS_DA_MEDIDA)
            for metrica, valor in _itens(medida):
                if metrica in _METRICAS and isinstance(valor, dict):
                    problemas += _conferir_medido(f"{lugar}.{condicao}.{metrica}", valor, _CAMPOS_DA_METRICA, "valor")
    return problemas


def _sem_a_condicao(metodos: Mapping, metodo: str, condicao: str) -> bool:
    """Diz se `metodos` não traz o método naquela condição.

    O método que está lá e não é um objeto já tem o próprio aviso, e não conta.
    """
    return metodo not in metodos or isinstance(metodos[metodo], dict) and condicao not in metodos[metodo]


def _caso(comparacao: object) -> tuple[str, str] | None:
    """A hipótese e a condição de uma comparação, ou `None` se uma delas não é do estudo."""
    caso = tuple(comparacao.get(campo) for campo in ("hipotese", "condicao")) if isinstance(comparacao, dict) else ()
    return caso if caso and caso[0] in HIPOTESES and caso[1] in CONDICOES else None


def _conferir_escolhas(escolhas: Mapping, comparacoes: list) -> list[str]:
    """As chaves de `escolhas` que alguma comparação usa: estão lá, com um valor aceito."""
    usadas = {PARES_DAS_HIPOTESES[c["hipotese"]][1] for c in comparacoes
              if isinstance(c, dict) and c.get("hipotese") in HIPOTESES}
    return _conferir_campos("escolhas", escolhas, {
        chave: (lambda valor, aceitos=aceitos: valor in aceitos, f"um de {', '.join(aceitos)}")
        for chave, aceitos in ESCOLHAS_DO_PAR.items() if chave in usadas})


def _conferir_par(lugar: str, comparacao: Mapping, metodos: Mapping, escolhas: Mapping) -> list[str]:
    """O `a` e o `b` de uma comparação: diferentes, medidos na condição dela e os da hipótese.

    O nome que não é de método, de condição ou de hipótese do estudo já tem o próprio aviso.
    """
    a, b, hipotese, condicao = (comparacao.get(campo) for campo in ("a", "b", "hipotese", "condicao"))
    if a in METODOS and a == b:
        return [f"{lugar}: a e b são o mesmo método: {a}"]
    problemas = []
    if condicao in CONDICOES:
        problemas += [f"{lugar}: {campo} é {metodo}, que não está em metodos na condição {condicao}"
                      for campo, metodo in (("a", a), ("b", b))
                      if metodo in METODOS and _sem_a_condicao(metodos, metodo, condicao)]
    if hipotese in HIPOTESES and a in METODOS and b in METODOS:
        do_a, do_b = PARES_DAS_HIPOTESES[hipotese]
        origem = ""
        if do_b in ESCOLHAS_DO_PAR:
            origem = f" (o b vem de escolhas.{do_b})"
            escolhido = escolhas.get(do_b)
            # Sem uma escolha aceita, não há com o que conferir o `b`.
            do_b = escolhido if escolhido in ESCOLHAS_DO_PAR[do_b] else b
        if (a, b) != (do_a, do_b):
            problemas.append(f"{lugar}: o par da {hipotese} é a = {do_a} e b = {do_b}{origem}, e não a = {a} e b = {b}")
    return problemas


def _conferir_comparacoes(comparacoes: list, metodos: Mapping, escolhas: Mapping) -> list[str]:
    problemas, vistos = [], set()
    for posicao, comparacao in enumerate(comparacoes):
        lugar = f"comparacoes[{posicao}]"
        problemas += _conferir_medido(lugar, comparacao, _CAMPOS_DA_COMPARACAO, "diferenca")
        if not isinstance(comparacao, dict):
            continue
        problemas += _conferir_par(lugar, comparacao, metodos, escolhas)
        intervalo, comprovado = comparacao.get("intervalo"), comparacao.get("comprovado")
        if _e_intervalo(intervalo) and isinstance(comprovado, bool):
            inferior, superior = intervalo
            exclui = inferior > 0 or superior < 0
            if comprovado != exclui:
                problemas.append(f"{lugar}: comprovado é {'verdadeiro' if comprovado else 'falso'}, e o intervalo "
                                 f"{'exclui' if exclui else 'não exclui'} o zero")
        if (caso := _caso(comparacao)) is not None:
            if caso in vistos:
                problemas.append(f"{lugar}: repete {caso[0]} na condição {caso[1]}")
            vistos.add(caso)
    return problemas


def _conferir_vazamento(vazamento: list, metodos: Mapping) -> list[str]:
    problemas = []
    for posicao, item in enumerate(vazamento):
        lugar = f"vazamento[{posicao}]"
        problemas += _conferir_medido(lugar, item, _CAMPOS_DO_VAZAMENTO, "diferenca")
        if not isinstance(item, dict):
            continue
        metodo, de, para = (item.get(campo) for campo in ("metodo", "de", "para"))
        if de in CONDICOES and de == para:
            problemas.append(f"{lugar}: de e para são a mesma condição: {de}")
        elif metodo in METODOS:
            problemas += [f"{lugar}: {campo} é {condicao}, e {metodo} não está em metodos nessa condição"
                          for campo, condicao in (("de", de), ("para", para))
                          if condicao in CONDICOES and _sem_a_condicao(metodos, metodo, condicao)]
    return problemas


def _conferir_cortes(cortes: Mapping) -> list[str]:
    """Em cada corte, a contagem e a nota de cada método presente. Chave que não é `n` nem método passa."""
    problemas = []
    for grupo, valores in cortes.items():
        problemas += _conferir_campos(f"cortes.{grupo}", valores, {})
        for nome, corte in _itens(valores):
            notas = {chave: _PARCELA for chave, _ in _itens(corte) if chave in METODOS}
            problemas += _conferir_campos(f"cortes.{grupo}.{nome}", corte, {"n": _CONTAGEM} | notas)
    return problemas


def _conferir_cabecalho(cortes: Mapping, populacao: Mapping) -> list[str]:
    """O corte pelo cabeçalho está lá, só com os grupos dele, e os `n` somam as consultas do teste.

    A soma só se confere com os números certos: o grupo torto já tem o próprio aviso.
    """
    problemas = _conferir_campos("populacao", populacao, {"teste": _CONTAGEM})
    if "cabecalho" not in cortes:
        return problemas + ["cortes: falta cabecalho"]
    if not isinstance(grupos := cortes["cabecalho"], dict):
        return problemas
    problemas += [f"cortes.cabecalho: {nome!r} não é um grupo ({', '.join(GRUPOS_DO_CABECALHO)})" for nome in grupos
                  if nome not in GRUPOS_DO_CABECALHO]
    presentes = [grupos[nome] for nome in GRUPOS_DO_CABECALHO if nome in grupos]
    quantas = [grupo.get("n") if isinstance(grupo, dict) else None for grupo in presentes]
    teste = populacao.get("teste")
    if all(map(_CONTAGEM[0], (*quantas, teste))) and sum(quantas) != teste:
        problemas.append(f"cortes.cabecalho: {' e '.join(GRUPOS_DO_CABECALHO)} somam {sum(quantas)} consultas, "
                         f"e populacao.teste diz {teste}")
    return problemas


def _conferir_nao_medidos(nao_medidos: list, metodos: Mapping, comparacoes: list) -> list[str]:
    """A forma de cada item e o que ele diz contra `metodos` e contra `comparacoes`."""
    problemas, lidos = [], set()
    for posicao, item in enumerate(nao_medidos):
        lugar = f"nao_medidos[{posicao}]"
        problemas += _conferir_campos(lugar, item, _CAMPOS_DO_NAO_MEDIDO)
        lido = ler_nao_medido(item.get("o_que")) if isinstance(item, dict) else None
        if lido is None:
            continue
        lidos.add(lido)
        nome, condicao = lido
        if nome in metodos and (condicao is None or condicao in dict(_itens(metodos[nome]))):
            problemas.append(f"{lugar}: {item['o_que']} está também em metodos")
    comparados = {_caso(comparacao) for comparacao in comparacoes}
    for hipotese, condicao in CASOS_DAS_HIPOTESES:
        cortado = bool({(hipotese, None), (hipotese, condicao)} & lidos)
        if cortado == ((hipotese, condicao) in comparados):
            problemas.append(f"comparacoes e nao_medidos: {hipotese} na condição {condicao} está "
                             f"{'nas duas' if cortado else 'fora das duas'}, e tem de estar numa só")
    return problemas


def _conferir_contra_a_entrada(lugar: str, braco: object) -> list[str]:
    """A contagem de um braço: os três campos, e a soma deles igual ao `n` do braço.

    Sem o objeto, quem avisa é a conferência do braço. A soma só se confere com os quatro números certos.
    """
    if not isinstance(braco, dict) or not isinstance(contagem := braco.get("contra_a_entrada"), dict):
        return []
    lugar = f"{lugar}.contra_a_entrada"
    if problemas := _conferir_campos(lugar, contagem, _CAMPOS_DA_CONTAGEM_CONTRA_A_ENTRADA):
        return problemas
    soma, n = sum(contagem[campo] for campo in _CAMPOS_DA_CONTAGEM_CONTRA_A_ENTRADA), braco.get("n")
    if _CONTAGEM[0](n) and soma != n:
        return [f"{lugar}: melhora, piora e igual somam {soma}, e o n do braço é {n}"]
    return []


def _conferir_llm(llm: Mapping, metodos: Mapping) -> list[str]:
    problemas = []
    for braco, valor in llm.items():
        if braco not in BRACOS_DO_LLM:
            problemas.append(f"llm.{braco}: não é um braço do reordenamento ({', '.join(BRACOS_DO_LLM)})")
        problemas += _conferir_campos(f"llm.{braco}", valor, _CAMPOS_DO_BRACO)
        problemas += _conferir_contra_a_entrada(f"llm.{braco}", valor)
    for braco in BRACOS_DO_LLM:
        if braco in llm and f"llm_{braco}" not in metodos:
            problemas.append(f"llm.{braco}: falta o método llm_{braco} em metodos")
        if braco not in llm and f"llm_{braco}" in metodos:
            problemas.append(f"metodos.llm_{braco}: falta o braço {braco} em llm")
    return problemas


def _conferir_custos(custos: Mapping, llm: Mapping) -> list[str]:
    problemas = _conferir_campos("custos", custos, _CAMPOS_DOS_CUSTOS)
    tempos = custos.get("segundos_por_consulta")
    problemas += [f"custos.segundos_por_consulta: {metodo!r} não é um método do estudo" for metodo, _ in _itens(tempos)
                  if metodo not in METODOS]
    if isinstance(tempos, dict):
        problemas += _conferir_campos("custos.segundos_por_consulta", tempos, dict.fromkeys(tempos, _NAO_NEGATIVO))
    if isinstance(bracos := custos.get("llm"), dict):
        # O braço desconhecido de `llm` já tem o próprio aviso.
        problemas += [f"custos.llm: falta o braço {braco}, que está em llm" for braco in BRACOS_DO_LLM
                      if braco in llm and braco not in bracos]
        problemas += [f"custos.llm: o braço {braco} não está em llm" for braco in bracos if braco not in llm]
        for braco, custo in bracos.items():
            problemas += _conferir_campos(f"custos.llm.{braco}", custo, _CAMPOS_DO_CUSTO_DO_BRACO)
    return problemas


def _conferir_decadas(dados: Mapping) -> list[str]:
    problemas = _conferir_campos("dados", dados, {"decada": _OBJETO})
    for decada, contagens in _itens(dados.get("decada")):
        if not (len(decada) == 4 and _e_inteiro(decada)):
            problemas.append(f"dados.decada: {decada!r} não é uma década de quatro algarismos")
        problemas += _conferir_campos(f"dados.decada.{decada}", contagens, _CAMPOS_DA_DECADA)
    return problemas


def validar_resultados(dados: object) -> list[str]:
    """Os defeitos de `resultados.json`, um por linha de texto, cada um com o lugar dele. Lista vazia é válido.

    Com uma chave de cima que falta, que sobra ou de outro tipo, só essas saem: o conteúdo se confere depois delas.
    """
    if not isinstance(dados, dict):
        return ["resultados: não é um objeto JSON"]
    if problemas := _conferir_chaves("resultados", dados, CHAVES_DOS_RESULTADOS) + [
            f"resultados: a chave {chave!r} não é do contrato" for chave in dados if chave not in CHAVES_DOS_RESULTADOS]:
        return problemas
    metodos, llm, comparacoes = dados["metodos"], dados["llm"], dados["comparacoes"]
    problemas = [
        *_conferir_metodos(metodos), *_conferir_comparacoes(comparacoes, metodos, dados["escolhas"]),
        *_conferir_escolhas(dados["escolhas"], comparacoes),
        *_conferir_vazamento(dados["vazamento"], metodos), *_conferir_cortes(dados["cortes"]),
        *_conferir_cabecalho(dados["cortes"], dados["populacao"]),
        *_conferir_nao_medidos(dados["nao_medidos"], metodos, comparacoes), *_conferir_llm(llm, metodos),
        *_conferir_custos(dados["custos"], llm), *_conferir_decadas(dados["dados"])]
    return [" ".join(problema.split()) for problema in problemas]


def main(argumentos: list[str]) -> int:
    """`python -m estudo validar-dados [--dados <pasta>]`: imprime os problemas e devolve 1 se houver algum, 0 se não."""
    leitor = argparse.ArgumentParser(prog="python -m estudo validar-dados", description=main.__doc__)
    leitor.add_argument("--dados", type=Path, default=pasta_dos_dados(), help="a pasta do retrato (padrão: %(default)s)")
    pasta = leitor.parse_args(argumentos).dados
    problemas = validar_dados(pasta)
    print("\n".join(problemas) or f"dados válidos: {pasta}")
    return 1 if problemas else 0
