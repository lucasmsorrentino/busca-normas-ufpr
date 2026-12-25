# Os dados do estudo

O retrato público está em `data/publico/`: a tabela `atos.csv`, os textos em `textos.jsonl.gz` e o `manifesto.json`.
Nenhum dado é sintético.

## Fonte e obtenção

A fonte é a listagem pública de resoluções da SOC, a secretaria dos conselhos superiores da UFPR, em
<https://soc.ufpr.br/>. A coleta começou em 25/12/2026 às 11:02, no horário de Brasília (o `coletado_em` do manifesto,
que está em UTC), e leu a listagem inteira, de 215 páginas.

Os dados foram obtidos com dois comandos:

- `python -m estudo coletar` lê a listagem e baixa cada PDF, com no máximo um pedido por segundo e uma identificação
  genérica, sem dado pessoal;
- `python -m estudo montar` extrai o texto de cada PDF, com reconhecimento de caracteres (OCR) nas páginas sem camada de
  texto ou com a camada embaralhada, e grava o retrato. O título, a ementa e o texto saem compostos (Unicode NFC).

O retrato foi montado com o código deste repositório, no commit que o manifesto diz.

## Licença

São atos oficiais, que a Lei 9.610/1998 (art. 8º, IV) deixa fora da proteção autoral. O código é MIT.

## O que ficou de fora

- Os PDFs não fazem parte do repositório.
- Um ato de efeito individual decide o caso de uma pessoa. Dele ficam o título e a data: a ementa e o endereço do PDF
  saem vazios, e o texto não é republicado.
- Os atos individuais que a regra da ementa não pega estão numa lista publicada com o código (`individuais.txt`). A lista
  também guarda um documento que não é ato de efeito individual e que a conferência decidiu não republicar, antes de
  qualquer ranking e sem relação com resultado de busca; dele ficam o título e a data, como do ato individual.

A tabela tem 2.145 atos: 1.963 de efeito geral, todos com o texto publicado, e 182 de efeito individual. No manifesto,
`individuais_por_lista` é 15.

## O que foi omitido do texto

O número de CPF, a matrícula SIAPE e o e-mail de fora da universidade são trocados, no texto, pela marca `[omitido]`.
Pelo manifesto, foram omitidos 2 números de SIAPE, 0 de CPF e 0 e-mails, em 1 ato.

As bordas da regra:

- ela troca só o primeiro número depois de cada rótulo (`CPF` ou `SIAPE`). Um segundo número depois do mesmo rótulo
  ficaria, e a conferência da coleta não achou nenhum;
- o e-mail de fora partido por quebra de linha ou por branco não é reconhecido, e a conferência da coleta não achou
  nenhum;
- a lista de provedores de e-mail reconhecidos quando o sinal da arroba vem trocado é finita;
- um rótulo colado, sem branco, a um endereço de um desses provedores sai junto com ele, e o número que vem depois fica
  sem o rótulo. A coleta não tem nenhum caso.

Ficam no texto o nome que aparece em ato oficial de efeito geral, o e-mail da universidade e o telefone institucional.

## OCR

Dos atos de efeito geral, 43 têm página lida por OCR, num total de 91 páginas. Nelas, um caractere lido errado escapa
de regra de forma. O campo `paginas_ocr` do manifesto, 101, conta as páginas de todos os atos da tabela.

## Dicionário de `atos.csv`

UTF-8, separado por vírgula, com uma linha por ato, na ordem do `id`. São 19 colunas.

| Coluna | Tipo | Significado | Domínio |
|---|---|---|---|
| `id` | texto | a chave da norma, em minúsculas, que identifica o ato | por exemplo `cepe-resolucao-37-1997`; chave repetida ganha um ponto e 6 caracteres; título sem chave vira `ato-` e 10 caracteres |
| `titulo` | texto | o título como está na listagem | texto livre |
| `conselho` | texto | o conselho que o título diz | `CEPE`, `COUN`, `COPLAD`, `CONCUR` ou vazio |
| `tipo` | texto | o tipo do ato | `resolucao`, `instrucao_normativa` ou `outro` |
| `numero` | texto | o número da chave | dígitos; vazio se o título não traz a chave |
| `sufixo` | texto | a letra que acompanha o número | letra ou vazio |
| `ano` | inteiro | o ano da chave | quatro algarismos; vazio se o título não traz a chave |
| `data_publicacao` | data | a data que a listagem dá | `aaaa-mm-dd` |
| `ementa` | texto | o resumo oficial, como publicado | texto livre; vazio no ato individual |
| `url_pdf` | texto | o endereço do PDF na SOC | endereço; vazio no ato individual, e só nele |
| `sha256_pdf` | texto | a impressão do PDF baixado | 64 caracteres hexadecimais |
| `bytes_pdf` | inteiro | o tamanho do PDF | bytes |
| `paginas` | inteiro | as páginas do PDF | zero ou mais |
| `paginas_ocr` | inteiro | as páginas lidas por OCR | zero ou mais |
| `caracteres` | inteiro | o tamanho do texto extraído, já com as omissões | zero ou mais |
| `inicio_dispositivo` | inteiro | a posição, no texto, em que o dispositivo (os artigos) começa | de zero a `caracteres` |
| `corte` | texto | a marca que abriu o dispositivo | `resolve`, `artigo` ou `nenhum` |
| `situacao` | texto | o que foi possível ler | `ok`, `sem_pdf`, `sem_texto` (menos de 200 caracteres) ou `ilegivel` |
| `efeito` | texto | se o ato decide o caso de uma pessoa (ver «O que ficou de fora») | `geral` ou `individual` |

As medidas do PDF e do texto podem ficar vazias quando a `situacao` não é `ok`.

### Sobre os valores

- `corte`: `resolve` é a palavra «RESOLVE» ou «RESOLVEM» antes dos artigos, em maiúsculas ou sozinha na linha; `artigo` é
  o primeiro «Art. 1º», na falta dela; `nenhum` é a falta das duas, e então o dispositivo é o texto inteiro. O valor
  `nenhum` também vale para ato sem texto ou sem PDF, em que não há onde procurar a marca: a proporção de atos sem corte
  se lê entre os de `situacao` igual a `ok`.
- `situacao`: depois da montagem, cada ato ilegível seria relido sozinho, e cada ato sem PDF, conferido contra o registro
  da coleta. As contagens são 0 e 0.
- `ementa`: 13 atos de efeito geral têm a ementa vazia na fonte. Nos atos individuais, a ementa e o endereço são vazios.
- `ementa`: 34 anotações «(revogada)», que a SOC acrescenta, ficam na ementa.
- `data_publicacao`: a fonte dá a data 1970-01-01 para um ato.
- `conselho`: 84 atos não têm conselho.

## `textos.jsonl.gz`

JSON em linhas, comprimido com gzip, em UTF-8. Cada linha tem `id`, o mesmo da tabela, e `texto`, o texto extraído
inteiro, com as páginas unidas por quebra de linha e as omissões já trocadas. Há uma linha para cada ato com `situacao`
igual a `ok` e `efeito` igual a `geral`, e para nenhum outro: 1.963 linhas.

## `manifesto.json`

| Chave | Significado |
|---|---|
| `coletado_em` | data e hora do começo da coleta, em UTC |
| `fonte` | o endereço da fonte |
| `paginas_da_listagem` | as páginas da listagem |
| `commit` | o commit do código que montou o retrato |
| `contagens` | os atos por `situacao`, por `efeito` e por `corte` |
| `arquivos` | o `sha256`, o tamanho em bytes e as linhas de `atos.csv` e de `textos.jsonl.gz` |
| `omitidos` | as trocas de `cpf`, de `siape` e de `email`, e os `atos` com alguma |
| `individuais_por_lista` | os atos marcados como individuais só pela lista |
| `paginas_ocr` | as páginas lidas por OCR, somadas todas as linhas da tabela |
| `linhas_repetidas` | as linhas da listagem que repetiam o endereço de um PDF e saíram |
| `enderecos_com_titulos_diferentes` | os endereços cujas linhas repetidas tinham títulos diferentes |
| `pdfs_sem_fim` | os atos com o PDF cortado, sem a marca do fim |
