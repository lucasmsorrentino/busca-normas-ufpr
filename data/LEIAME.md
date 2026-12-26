# Os dados do estudo

O retrato público está em `data/publico/`: a tabela `atos.csv`, os textos em `textos.jsonl.gz` e o `manifesto.json`.
Em `data/publico/cache/` fica o que as rodadas com modelos gravaram, descrito no fim. Nenhum dado é sintético.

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

## `cache/`: o que as rodadas com modelos gravaram

Em `data/publico/cache/` ficam as respostas dos modelos, para a análise rodar sem eles. São os rankings da busca por
vetores e as respostas dos LLMs que reordenam. Cada um tem uma ficha `.json` de mesmo nome, que diz como e com o quê ele
foi feito. A ficha guarda o `sha256` de `atos.csv` e de `textos.jsonl.gz`: se os dados mudam, a validação recusa o
cache.

### Os arquivos

| Arquivo | O que é |
|---|---|
| `denso_gemma300_inteiro.csv.gz`, `denso_gemma300_inteiro.json` | o ranking dos vetores do `google/embeddinggemma-300m` no texto inteiro, e a ficha |
| `denso_gemma300_dispositivo.csv.gz`, `denso_gemma300_dispositivo.json` | o mesmo modelo no dispositivo (o texto a partir dos artigos), e a ficha |
| `denso_e5_800_inteiro.csv.gz`, `denso_e5_800_inteiro.json` | o ranking dos vetores do `intfloat/multilingual-e5-large` no texto inteiro, e a ficha |
| `denso_e5_800_dispositivo.csv.gz`, `denso_e5_800_dispositivo.json` | o mesmo modelo no dispositivo, e a ficha |
| `llm_reordenar_sonnet.jsonl`, `llm_reordenar_sonnet.json` | as respostas do braço `sonnet` do reordenamento (o Claude Sonnet, pelo Claude Code), e a ficha |
| `llm_reordenar_local.jsonl`, `llm_reordenar_local.json` | as respostas do braço `local` (o `gemma4:e4b`, pelo Ollama), e a ficha |
| `exigir.txt` | os caches que a validação exige, um nome de arquivo por linha: se um falta, `validar-dados` e a análise falham |

### As colunas do ranking dos vetores

Os `denso_*.csv.gz` são tabelas separadas por vírgula, em UTF-8, comprimidas com gzip. Cada consulta é a ementa de um
ato e traz até 100 atos.

| Coluna | Tipo | Significado |
|---|---|---|
| `consulta_id` | texto | o `id` do ato cuja ementa é a consulta |
| `ato_id` | texto | o `id` de um ato achado |
| `posicao` | inteiro | a posição do ato na lista da consulta; 1 é o melhor, e o empate é decidido pelo `ato_id` |
| `pontuacao` | número | o maior cosseno entre a consulta e os trechos do ato, de -1 a 1 |

### As chaves das fichas dos vetores

A chave de um objeto que está dentro de outro aparece com o caminho, separado por ponto.

| Chave | Significado |
|---|---|
| `condicao` | a parte do ato que foi buscada: `inteiro` ou `dispositivo` |
| `configuracao` | o nome da dupla de modelo e divisão em trechos: `gemma300` ou `e5_800` |
| `consultas` | quantas consultas foram codificadas, das duas metades |
| `data` | a data e a hora em que a rodada terminou de codificar, com o fuso do computador |
| `dimensoes` | o número de dimensões de cada vetor |
| `divisao.curtos` | o destino do pedaço curto de texto: `colar`, no trecho vizinho |
| `divisao.max_chars` | o tamanho de trecho pedido, em caracteres; a colagem do pedaço curto pode passar dele |
| `divisao.modo` | o modo da divisão: `frases` |
| `divisao.sobreposicao` | o máximo de texto repetido entre trechos vizinhos, em caracteres |
| `equipamento` | o nome da placa de vídeo, ou `cpu` |
| `insumos.atos.csv` | o `sha256` de `atos.csv` na rodada |
| `insumos.textos.jsonl.gz` | o `sha256` de `textos.jsonl.gz` na rodada |
| `maior_trecho` | o tamanho do maior trecho, em caracteres, sem o prefixo |
| `modelo` | o nome do modelo no Hugging Face |
| `prefixo_pergunta` | o texto posto antes de cada consulta |
| `prefixo_trecho` | o texto posto antes de cada trecho; `<título>` marca o lugar do título do ato, e `\n`, uma quebra de linha |
| `segundos` | o tempo de codificar os trechos e as consultas, em segundos, sem o de abrir o modelo |
| `segundos_consultas` | a parte de `segundos` gasta nas consultas |
| `sha256_trechos` | o `sha256` dos trechos (ato, ordem e texto), para conferir a divisão |
| `trechos` | quantos trechos foram codificados |

### As chaves das fichas do reordenamento

Em cada consulta de uma amostra de 300 da metade de teste, o modelo lê a ementa e os primeiros 600 caracteres do
dispositivo de dez atos, os primeiros do método de entrada, e devolve a ordem deles. O prompt é publicado com o código:
é o `reordenar.txt`, na pasta `prompts` do pacote `estudo`. A coluna «Braço» diz em que fichas a chave aparece.

| Chave | Braço | Significado |
|---|---|---|
| `braco` | os dois | o braço: `sonnet` ou `local` |
| `data` | os dois | a data e a hora do começo da rodada, em UTC |
| `equipamento` | os dois | o sistema, a arquitetura e o número de processadores do computador que fez os pedidos |
| `insumos.atos.csv` | os dois | o `sha256` de `atos.csv` na rodada |
| `insumos.textos.jsonl.gz` | os dois | o `sha256` de `textos.jsonl.gz` na rodada |
| `metodo_de_entrada` | os dois | o método que deu os dez candidatos: `fusao` |
| `modelo` | os dois | o modelo que respondeu |
| `servico.esforco` | `sonnet` | o nível de esforço de raciocínio pedido |
| `servico.modelo` | os dois | o modelo pedido ao serviço |
| `servico.nome` | os dois | o serviço: `Claude Code` ou `Ollama` |
| `servico.seed` | `local` | a semente pedida ao modelo |
| `servico.temperature` | `local` | a temperatura pedida ao modelo |
| `servico.versao` | `sonnet` | a versão do Claude Code |
| `sha256_prompt` | os dois | o `sha256` do arquivo do prompt |
| `totais.consultas_gravadas` | os dois | quantas consultas têm resposta no cache |
| `totais.consultas_pedidas` | os dois | quantas consultas a amostra tem |
| `totais.custo_usd` | `sonnet` | a soma do custo equivalente informado pelo Claude Code, em dólares dos EUA |
| `totais.falhas` | os dois | quantas respostas vieram fora do formato pedido |
| `totais.segundos` | os dois | a soma do tempo dos pedidos, em segundos |
| `totais.tokens_de_raciocinio` | `sonnet` | a soma dos tokens de raciocínio |
| `totais.tokens_entrada` | os dois | a soma dos tokens de entrada |
| `totais.tokens_saida` | os dois | a soma dos tokens de saída |

### As chaves das linhas do reordenamento

Os `llm_reordenar_*.jsonl` são JSON em linhas, em UTF-8, uma linha por consulta, na ordem do `consulta_id`.

| Chave | Braço | Significado |
|---|---|---|
| `consulta_id` | os dois | o `id` do ato cuja ementa é a consulta |
| `candidatos` | os dois | os `id` dos dez atos, na ordem do método de entrada (o modelo os vê embaralhados) |
| `ordem` | os dois | os mesmos dez, na ordem que o modelo respondeu; na falha, a do método de entrada |
| `falha` | os dois | verdadeiro quando a resposta veio fora do formato pedido |
| `motivo` | `local` | por que a resposta não valeu; só na linha em que `falha` é verdadeiro |
| `tokens_entrada` | os dois | os tokens de entrada do pedido; no `sonnet`, com o contexto que o Claude Code acrescenta |
| `tokens_saida` | os dois | os tokens de saída da resposta |
| `segundos` | os dois | o tempo entre o pedido e a resposta, em segundos |
| `custo_usd` | `sonnet` | o custo equivalente do pedido informado pelo Claude Code, em dólares dos EUA |
| `tokens_de_raciocinio` | `sonnet` | os tokens de raciocínio, já contados em `tokens_saida` |
| `modelo` | os dois | o modelo que respondeu |

### Como gerar os caches de novo

Nenhum dos dois comandos é preciso para refazer a análise. Sem `--saida`, eles gravam em
`GRAPHRAG_DADOS/estudo/rodadas/` (sem a variável, em `data/estudo/rodadas/`), e não em `data/publico/cache/`.

Os rankings dos vetores saem de uma rodada para cada par: `--configuracao` é `gemma300` ou `e5_800`, e `--condicao`,
`inteiro` ou `dispositivo`.

```bash
python -m estudo vetores --configuracao gemma300 --condicao inteiro
```

Além de `requirements.txt`, ela pede o PyTorch, o sentence-transformers e o modelo já baixado do Hugging Face: o comando
não baixa nada. Usa a placa de vídeo, se houver; sem ela, roda no processador e demora mais.

As respostas do reordenamento saem de uma rodada por braço (`--braco sonnet` ou `--braco local`), sobre o ranking da
`fusao` que `python -m estudo analisar` grava:

```bash
python -m estudo reordenar --braco sonnet --entrada reports/rankings/fusao_dispositivo.csv.gz --metodo fusao
```

O braço `sonnet` pede o Claude Code instalado e com login numa conta com assinatura. O braço `local` pede o Ollama no
ar, com o modelo `gemma4:e4b` já baixado; as variáveis `OLLAMA_HOST` e `ESTUDO_LLM` trocam o servidor e o modelo. O
serviço do `sonnet` pode responder diferente numa nova rodada.
