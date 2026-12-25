"""Começo do dispositivo, efeito do ato e ementa tirada do texto: três funções puras, só de texto.

O texto de um ato é o que a extração do PDF entrega, com uma linha por parágrafo e as páginas unidas por
quebra de linha. A ementa é o resumo oficial do ato, como a listagem pública o publica.

`inicio_do_dispositivo(texto)` devolve a posição em que o dispositivo começa e o que abriu o corte:

- `"resolve"`: há uma marca de «RESOLVE». Vale a que vier antes no texto entre estas duas:
  - a palavra «RESOLVE» ou «RESOLVEM» em maiúsculas, inteira (sem letra colada antes nem depois), em qualquer
    lugar da linha, com as letras juntas ou com um espaço entre elas («R E S O L V E»);
  - a linha que só tem «resolve» ou «resolvem», em qualquer caixa, com ou sem dois-pontos, com ou sem espaço
    antes deles e com espaços nas pontas.

  A posição é a do primeiro caractere que não é espaço depois da palavra e dos dois-pontos que a seguirem. Se
  o texto acaba ali, é o tamanho do texto, e o dispositivo fica vazio. «Resolve» em minúsculas ou só com a
  inicial maiúscula no meio de uma frase não conta, nem «RESOLVEU», «RESOLVENDO» e «RESOLVER», com as letras
  juntas ou espaçadas. «RESOLVEMOS» também não: colado ou como «R E S O L V E M O S». Já
  «R E S O L V E M O SEGUINTE» e «R E S O L V E M OS CONSELHEIROS» são marca.
- `"artigo"`: sem marca de «RESOLVE», a posição é a do começo da primeira linha cujo primeiro conteúdo é
  «Art. 1º», nas formas «Art. 1º», «Art. 1o», «Art. 1.º», «Art. 1°» (sinal de grau), «Art 1º», «Art. 1 º» e
  «Artigo 1º», com a caixa como vai escrita e com o recuo que houver. «art. 1º» em minúsculas, numa frase que
  quebrou de linha, «Art. 10» e «Art. 1» sem ordinal não contam.
- `"nenhum"`: sem as duas marcas, a posição é 0 e o dispositivo é o texto inteiro.

`efeito_da_ementa(ementa)` devolve `"individual"` ou `"geral"`. Ato de efeito individual decide o caso de
uma pessoa e, por isso, não é republicado. É `individual` o ato cuja ementa:

- tem a palavra «recurso», «interposto», «interposta» ou «provimento», a palavra inteira e em qualquer caixa
  («recursos» não conta); ou
- traz um tratamento seguido de nome próprio. Os tratamentos, no singular e no plural e em qualquer caixa:
  Prof., Profa., Prof.ª, Professor, Professora, Servidor, Servidora, Aluno, Aluna, Discente, Docente,
  Conselheiro, Conselheira, Senhor, Senhora, Dr., Dra., Dr.ª, Sr., Sra. e Sr.ª. As abreviaturas Prof, Dr e
  Sr valem com ou sem ponto e com ou sem a marca de gênero («a», «ª», «º» ou o sinal de grau), antes ou depois
  do ponto. Depois do ponto, o «a» só é marca em minúscula: «A.» é inicial de nome. A marca aceita o «s» do
  plural colado depois dela («Profªs», «Dr.ªs», «Prof.as»), sem letra em seguida. O «S» maiúsculo não é lido
  como plural: vale como inicial de nome, e conta como uma das palavras dele («PROFªS JOANA» é `"individual"`).

A ementa é composta (forma NFC) antes de tudo: o acento que chega como caractere à parte não parte o nome.

O nome começa logo depois do tratamento, abre por palavra de inicial maiúscula e tem duas ou mais palavras
assim. O que está ligado por hífen ou apóstrofo colados é uma palavra só: «Ana-Maria» conta uma vez, e
«Sant'anna» não encerra o nome. O hífen vale nas formas «-», U+2010 e U+2011, e o apóstrofo nas formas «'»,
«’», «‘» e «´». O travessão e a meia-risca encerram o nome. A partícula elidida («d'Ávila», «D'Ávila») vale
como uma palavra de inicial maiúscula quando o que vem depois do apóstrofo começa por maiúscula; «d'água»
não vale. As partículas «de», «da», «do», «dos», «das» e «e» podem estar no meio do
nome e não contam: o que abre por partícula («docente da Universidade», «servidor da Costa») não é nome. Uma
palavra comum em minúsculas encerra o nome, e a pontuação também, menos o ponto de abreviatura (o da inicial,
como «D.» ou «E.», e o dos tratamentos abreviados, de «Me.» e de «Ma.»).

«Professor Titular» e «Professor Equivalente» trazem uma palavra só e ficam `"geral"`. Uma ementa escrita
toda em maiúsculas faz toda palavra valer como nome, menos as partículas. Ementa vazia é `"geral"`.

A regra do efeito é grosseira de propósito: também pega edifício batizado com nome de professor.

`sem_a_ementa(texto, ementa)` compõe (forma NFC) o texto e a ementa e devolve o texto composto sem a
primeira cópia literal da ementa, e o resto como estava. A cópia é comparada sem acento, sem diferença de
caixa e com cada sequência de espaços (quebras de linha incluídas) valendo um espaço só; os espaços nas pontas
da ementa não entram na cópia. Sem cópia, ou com a ementa vazia, volta o texto composto.
"""

from __future__ import annotations

import re
import unicodedata

# A linha que só tem a palavra, já sem acento, sem caixa e sem os espaços das pontas.
_LINHA_DE_RESOLVE = re.compile(r"resolvem?(?:\s*:)?")
# A palavra em maiúsculas, inteira, colada ou com um espaço entre as letras. Na forma colada, o «M» final não
# pode vir separado: seria a inicial abreviada do nome que vem depois. Na forma espaçada, as letras soltas que
# formam «RESOLVER», «RESOLVEU», «RESOLVENDO» e «RESOLVEMOS» continuam a palavra, e ela não conta.
_RESOLVE_EM_MAIUSCULAS = re.compile(
    r"(?<![^\W\d_])"
    r"R[^\S\r\n]?E[^\S\r\n]?S[^\S\r\n]?O[^\S\r\n]?L[^\S\r\n]?V"
    r"(?:[^\S\r\n]E(?![^\S\r\n]M[^\S\r\n]O[^\S\r\n]S(?![^\W\d_]))"
    r"(?:[^\S\r\n]M)?(?![^\S\r\n](?:[RU]|N[^\S\r\n]D[^\S\r\n]O)(?![^\W\d_]))|EM?)"
    r"(?![^\W\d_])"
)
_DEPOIS_DA_PALAVRA = re.compile(r"\s*(?::\s*)?")
_ARTIGO_1 = re.compile(r"\s*(?:Art\.?|Artigo)\s+1(?:\.?[ºo°]|[^\S\r\n][º°])")
_PALAVRAS_DE_RECURSO = frozenset({"recurso", "interposto", "interposta", "provimento"})
_TRATAMENTOS = frozenset({
    "prof", "profa", "professor", "professora", "servidor", "servidora", "aluno", "aluna",
    "discente", "docente", "conselheiro", "conselheira", "senhor", "senhora", "dr", "dra", "sr", "sra",
    "profs", "profas", "professores", "professoras", "servidores", "servidoras", "alunos", "alunas",
    "discentes", "docentes", "conselheiros", "conselheiras", "senhores", "senhoras", "drs", "dras",
    "srs", "sras",
})
# O tratamento abreviado com a marca de gênero: «Profª», «Prof.ª», «Profº.», «Prof.a». A marca partiria o
# tratamento em duas palavras ou faria dele uma que a lista não tem. O sinal de grau é o que a extração põe no
# lugar do «º». O «a» depois do ponto só é marca em minúscula: o «A.» é inicial de nome. O «s» do plural colado
# depois da marca («Profªs») sai com ela, também só em minúscula: o «S» maiúsculo fica, e vale como inicial.
_ABREVIATURA_COM_MARCA = re.compile(
    r"\b(prof|dr|sr)(?:\.?[ªº°](?:(?-i:s)(?![^\W\d_]))?|\.(?-i:as?)(?![^\W\d_]))\.?", re.IGNORECASE)
_PARTICULAS = frozenset({"de", "da", "do", "dos", "das", "e"})
# As que, com o ponto, não encerram o nome, como a inicial («D.»).
_ABREVIATURAS = frozenset({
    "prof", "profa", "profs", "profas", "dr", "dra", "drs", "dras", "sr", "sra", "srs", "sras", "me", "ma",
})
# O que, colado entre duas palavras, as mantém no mesmo nome: o apóstrofo, também como a extração o entrega
# (aspas simples curvas ou acento agudo solto), e o hífen, também o que não é o do teclado.
_APOSTROFOS = frozenset({"'", "\u2019", "\u2018", "\u00b4"})
_LIGACOES = _APOSTROFOS | {"-", "\u2010", "\u2011"}
_PALAVRA = re.compile(r"\w+")


def _sem_acento(texto: str) -> str:
    """O texto sem os acentos, tirados na forma decomposta."""
    return "".join(c for c in unicodedata.normalize("NFD", texto) if unicodedata.category(c) != "Mn")


def _chave(palavra: str) -> str:
    """A palavra sem acento e em minúsculas: é por ela que duas grafias se dizem iguais."""
    return _sem_acento(palavra).casefold()


def _nome_continua(anterior: str, separador: str) -> bool:
    """O que separa `anterior` da palavra seguinte deixa as duas no mesmo nome: espaço, hífen ou apóstrofo
    colados, ou o ponto de uma abreviatura."""
    if separador.isspace() or separador in _LIGACOES:
        return True
    abreviatura = _chave(anterior) in _ABREVIATURAS or (len(anterior) == 1 and anterior.isupper())
    return abreviatura and separador.rstrip() == "."


def _e_particula(ementa: str, palavra: re.Match[str]) -> bool:
    """`palavra` é partícula de nome. A letra maiúscula com ponto («E.») é inicial, não partícula."""
    inicial = len(palavra[0]) == 1 and palavra[0].isupper() and ementa.startswith(".", palavra.end())
    return _chave(palavra[0]) in _PARTICULAS and not inicial


def _abre_por_maiuscula(ementa: str, palavra: re.Match[str], seguinte: re.Match[str] | None) -> bool:
    """`palavra` tem inicial maiúscula. A partícula elidida («d'Ávila») vale pela inicial do que vem depois do
    apóstrofo."""
    if palavra[0][0].isupper():
        return True
    if palavra[0] != "d" or seguinte is None:
        return False
    return ementa[palavra.end() : seguinte.start()] in _APOSTROFOS and seguinte[0][0].isupper()


def _seguido_de_nome_de_duas_palavras(ementa: str, palavras: list[re.Match[str]]) -> bool:
    """A primeira de `palavras`, o tratamento, vem seguida de nome próprio: aberto por palavra de inicial
    maiúscula e com duas ou mais delas. A partícula pode estar no meio, e não conta."""
    proprias = 0
    for anterior, palavra, seguinte in zip(palavras, palavras[1:], [*palavras[2:], None]):
        separador = ementa[anterior.end() : palavra.start()]
        if not _nome_continua(anterior[0], separador):
            break
        if separador in _LIGACOES:
            continue  # o resto de uma palavra composta, já contada ou não pela primeira parte
        if _e_particula(ementa, palavra):
            if not proprias:
                break
        elif _abre_por_maiuscula(ementa, palavra, seguinte):
            proprias += 1
        else:
            break
    return proprias >= 2


def _comprimido(texto: str) -> tuple[str, list[int], list[int]]:
    """O texto sem acento, em minúsculas e com cada sequência de espaços valendo um espaço só; e, para cada
    caractere dessa versão, onde ele começa e onde acaba no texto original."""
    versao: list[str] = []
    comecos: list[int] = []
    fins: list[int] = []
    posicao, tamanho = 0, len(texto)
    while posicao < tamanho:
        if texto[posicao].isspace():
            fim = posicao + 1
            while fim < tamanho and texto[fim].isspace():
                fim += 1
            versao.append(" ")
            comecos.append(posicao)
            fins.append(fim)
            posicao = fim
        else:
            for letra in _chave(texto[posicao]):
                versao.append(letra)
                comecos.append(posicao)
                fins.append(posicao + 1)
            posicao += 1
    return "".join(versao), comecos, fins


def _marca_de_resolve(texto: str) -> int | None:
    """Onde acaba a primeira marca de «RESOLVE» de `texto`, a palavra em maiúsculas ou a linha só com ela."""
    marcas = []
    palavra = _RESOLVE_EM_MAIUSCULAS.search(texto)
    if palavra:
        marcas.append(palavra.span())
    comeco = 0
    for linha in texto.splitlines(keepends=True):
        if _LINHA_DE_RESOLVE.fullmatch(_chave(linha.strip())):
            marcas.append((comeco + len(linha) - len(linha.lstrip()), comeco + len(linha.rstrip())))
            break
        comeco += len(linha)
    return min(marcas)[1] if marcas else None


def inicio_do_dispositivo(texto: str) -> tuple[int, str]:
    """A posição em que o dispositivo de `texto` começa e o corte que a abriu: `"resolve"`, `"artigo"` ou
    `"nenhum"` (a posição 0)."""
    fim_da_marca = _marca_de_resolve(texto)
    if fim_da_marca is not None:
        return _DEPOIS_DA_PALAVRA.match(texto, fim_da_marca).end(), "resolve"
    comeco = 0
    for linha in texto.splitlines(keepends=True):
        if _ARTIGO_1.match(linha):
            return comeco, "artigo"
        comeco += len(linha)
    return 0, "nenhum"


def efeito_da_ementa(ementa: str) -> str:
    """O efeito do ato que a ementa resume: `"individual"` ou `"geral"`."""
    # Composta: o acento à parte não é letra para a busca de palavras e partiria o nome.
    ementa = unicodedata.normalize("NFC", ementa)
    ementa = _ABREVIATURA_COM_MARCA.sub(r"\1.", ementa)
    palavras = list(_PALAVRA.finditer(ementa))
    if any(_chave(palavra[0]) in _PALAVRAS_DE_RECURSO for palavra in palavras):
        return "individual"
    for posicao, palavra in enumerate(palavras):
        if _chave(palavra[0]) in _TRATAMENTOS and _seguido_de_nome_de_duas_palavras(ementa, palavras[posicao:]):
            return "individual"
    return "geral"


def sem_a_ementa(texto: str, ementa: str) -> str:
    """`texto` sem a primeira cópia literal de `ementa`. Os dois são compostos (NFC) antes: o acento à parte
    ficaria solto no fim do corte. Sem cópia, ou com a ementa vazia, volta o `texto` composto."""
    texto, ementa = unicodedata.normalize("NFC", texto), unicodedata.normalize("NFC", ementa)
    alvo = _comprimido(ementa)[0].strip(" ")
    if not alvo:
        return texto
    versao, comecos, fins = _comprimido(texto)
    achado = versao.find(alvo)
    if achado < 0:
        return texto
    return texto[:comecos[achado]] + texto[fins[achado + len(alvo) - 1]:]
