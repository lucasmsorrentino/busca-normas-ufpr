# A ementa acha a norma?

## Título e resumo

**A ementa acha a norma?** Este estudo usa como consulta a ementa (o resumo oficial, de uma frase) dos atos dos conselhos
superiores da UFPR, procura o ato de cada ementa entre os textos deles e compara uma escada de métodos, do acaso e do TF-IDF
ao BM25, aos vetores, às fusões e ao reordenamento por LLM. Ele sai de um sistema de busca e grafo sobre as normas da UFPR,
com API, MCP e [agente](https://github.com/lucasmsorrentino/agente-normas-ufpr), cujo repositório completo abre depois.
O sistema tem uma [demonstração pública](https://ufpr-graphrag.tail9f5159.ts.net), com a página, a API e o MCP, e pode estar fora do ar.

**O estudo reaproveita um projeto anterior do autor**, o UFPR GraphRAG, que é o sistema citado acima. Vêm dele, sem mudança de
código, as peças de base: o leitor da listagem da SOC, o extrator de texto dos PDFs, a divisão em trechos, a busca por
palavras (BM25) com o analisador de texto, a soma de rankings (RRF), o cálculo do intervalo por reamostragem, a tabela dos
modelos de vetores e o leitor de citações de norma. São os pacotes de `src/` que não são `estudo`.

Nos dias em que o estudo começou, 24 e 25/12/2026, algumas dessas peças mudaram no sistema. Duas mudanças alcançam o estudo:
a divisão ganhou a opção de colar o pedaço curto no trecho vizinho, que o estudo usa, e a extração passou a ler por OCR a
página com a camada de texto embaralhada e a parar quando o OCR falha.

O que foi escrito para esta entrega está em `src/estudo` (a tarefa, a coleta e o retrato dos dados, a escada de métodos, a
fusão aprendida, o reordenamento por LLM, a análise, as figuras e o comando que monta o site), em `docs/` (o texto da
página), em `tests/` e no workflow. A entrega da disciplina é o estudo, o workflow e a página.

## Pergunta de pesquisa e principais resultados

Dá para achar uma resolução da UFPR sabendo só do que ela trata? Com a ementa oficial como consulta e os artigos do ato
como documento, quanto cada peça da busca acrescenta (a busca por palavras, o vetor, a fusão e o reordenamento por LLM), a
troca de busca de 20/12/2026 se confirma nos conselhos, e a que custo?

Na maior parte das vezes, sim, e boa parte do caminho se faz com peças simples e rápidas: a busca por palavras do sistema
supera o ponto de partida, o vetor de hoje supera o anterior (o que confirma, nesta tarefa, a troca de 20/12/2026) e a
fusão aprendida, que combina várias buscas, supera a fusão de pesos iguais. Somar palavras e vetor com pesos iguais, porém,
não se mostrou melhor que o vetor sozinho. Reordenar com um LLM melhora ainda a ordem, na amostra em que foi medido, e é a
peça mais cara, com segundos de espera em cada consulta.

<!-- resultados:inicio -->

Na condição `dispositivo` (o documento a partir dos artigos), nas consultas de teste:

| Método | Consultas | Recall@1 | Recall@10 | MRR@10 (intervalo de 95%) |
|---|---|---|---|---|
| `acaso` | 996 | 0,001 | 0,006 | 0,002 (0,002 a 0,002) |
| `tfidf` | 996 | 0,410 | 0,699 | 0,499 (0,470 a 0,529) |
| `bm25` | 996 | 0,534 | 0,798 | 0,623 (0,594 a 0,652) |
| `vetor_e5_800` | 996 | 0,488 | 0,800 | 0,599 (0,572 a 0,628) |
| `vetor_gemma300` | 996 | 0,574 | 0,853 | 0,679 (0,653 a 0,706) |
| `rrf` | 996 | 0,573 | 0,865 | 0,674 (0,648 a 0,701) |
| `fusao` | 996 | 0,634 | 0,924 | 0,739 (0,714 a 0,763) |
| `llm_sonnet`: Reordenamento (Sonnet) | 300 | 0,810 | 0,920 | 0,858 (0,822 a 0,892) |
| `llm_local`: Reordenamento (LLM local) | 300 | 0,763 | 0,920 | 0,831 (0,792 a 0,867) |

Hipóteses:

- H1 (`bm25` contra `tfidf`, condição `dispositivo`, 996 consultas): ganho comprovado. Diferença de MRR@10 de +0,124, com intervalo de 95% de +0,096 a +0,153.
- H2 (`vetor_gemma300` contra `vetor_e5_800`, condição `dispositivo`, 996 consultas): ganho comprovado. Diferença de MRR@10 de +0,080, com intervalo de 95% de +0,058 a +0,102.
- H2 (`vetor_gemma300` contra `vetor_e5_800`, condição `inteiro`, 996 consultas): ganho comprovado. Diferença de MRR@10 de +0,171, com intervalo de 95% de +0,145 a +0,196.
- H3 (`rrf` contra `vetor_gemma300`, condição `dispositivo`, 996 consultas): sem diferença provada. Diferença de MRR@10 de -0,005, com intervalo de 95% de -0,021 a +0,011.
- H4 (`fusao` contra `rrf`, condição `dispositivo`, 996 consultas): ganho comprovado. Diferença de MRR@10 de +0,065, com intervalo de 95% de +0,047 a +0,083.
- H5 (`llm_sonnet` contra `fusao`, condição `dispositivo`, 300 consultas): ganho comprovado. Diferença de MRR@10 de +0,139, com intervalo de 95% de +0,106 a +0,173.
- H6 (`llm_local` contra `fusao`, condição `dispositivo`, 300 consultas): ganho comprovado. Diferença de MRR@10 de +0,111, com intervalo de 95% de +0,076 a +0,147.
- H7 (`llm_sonnet` contra `llm_local`, condição `dispositivo`, 300 consultas): ganho comprovado. Diferença de MRR@10 de +0,027, com intervalo de 95% de +0,003 a +0,053.

<!-- resultados:fim -->

![Gráfico de barras horizontais da MRR@10 de cada método nos artigos do ato, com o intervalo de 95%. De cima para baixo: o reordenamento com o Sonnet, o reordenamento com o modelo local, a fusão aprendida, o vetor Gemma, a fusão simples (RRF), o BM25, o vetor E5 e o TF-IDF, o ponto de partida. O acaso é uma linha tracejada junto do zero.](docs/figuras/escada.png)

Na figura, todos os métodos ficam muito acima do acaso, e a fusão aprendida é o de maior nota entre os medidos em todas as
consultas; as barras do reordenamento vêm de uma amostra, e a comparação delas é a das hipóteses H5 e H6, não a olho.

![Gráfico de barras da MRR@10 dos dois vetores em duas condições do documento, o texto inteiro e só os artigos. Nas duas, a barra do vetor Gemma, o de hoje, é mais alta que a do vetor E5, o anterior, e a distância é maior no texto inteiro.](docs/figuras/troca.png)

O vetor de hoje fica acima do anterior nas duas condições, e a distância é maior com o texto inteiro, em que o cabeçalho
muitas vezes repete a ementa.

## Página publicada e estado do workflow

[![ci](https://github.com/lucasmsorrentino/busca-normas-ufpr/actions/workflows/ci.yml/badge.svg)](https://github.com/lucasmsorrentino/busca-normas-ufpr/actions/workflows/ci.yml)

Página do relatório: <https://lucasmsorrentino.github.io/busca-normas-ufpr/>.

## Dados

A fonte é a listagem pública de resoluções da SOC, a secretaria dos conselhos superiores da UFPR (soc.ufpr.br), lida pelo
código deste repositório, com o texto extraído de cada PDF e reconhecimento de caracteres (OCR) nas páginas sem camada de
texto ou com ela embaralhada. Nenhum dado é sintético ou fabricado.

São atos oficiais, que a Lei 9.610/1998 (art. 8º, IV) deixa fora da proteção autoral; o código é MIT. Ato de efeito
individual, que decide o caso de uma pessoa, não é republicado: ficam o título e a data. O número de CPF, a
matrícula SIAPE e o e-mail de fora da universidade são omitidos do texto dos atos.

A fonte, a data de obtenção, a licença e o significado de cada variável estão em [`data/LEIAME.md`](data/LEIAME.md).

## Metodologia

O [protocolo](docs/protocolo.md) foi versionado antes da coleta e de qualquer ranking, e o que muda depois entra como
revisão datada. Em resumo:

- **Consulta:** a ementa de um ato, sem reescrita. A única coisa que sai é a anotação de situação que a fonte acrescenta no
  fim («alterada pela Resolução ...»).
- **Documento:** na condição principal, o texto do ato a partir dos artigos, porque o cabeçalho do PDF muitas vezes repete
  a ementa. As condições com o texto inteiro e sem a cópia da ementa medem quanto isso pesa.
- **Resposta certa:** os atos com a mesma ementa. Nenhum método decide o que é certo.
- **Partição:** cada consulta cai na metade de desenvolvimento ou na de teste. Toda escolha sai do desenvolvimento, e o
  teste é lido uma vez.
- **Divisão em trechos:** por frases. O pedaço curto é colado no trecho vizinho, e nenhum texto fica fora da busca.
- **Métodos:** o acaso, o TF-IDF (o ponto de partida), o BM25, duas configurações de vetor, a fusão simples (RRF), uma
  fusão aprendida e, numa amostra, dois LLMs que reordenam os dez primeiros (o Sonnet e um modelo local).
- **Medida:** Recall@1, Recall@10 e MRR@10 (a principal), com intervalo de 95% por reamostragem pareada. Só há ganho
  comprovado quando o intervalo da diferença exclui o zero.

### Como este repositório é feito

O desenvolvimento acontece no repositório do sistema, que abre depois, e cada commit daqui é um passo integrado lá,
publicado por um comando que barra o que não pode sair: referência a documento interno, caminho de computador, endereço de
servidor, e-mail, chave e senha.

Os pacotes de `src/` que não são `estudo` vêm do sistema sem mudança de código: perdem só, em comentários e docstrings, a
referência a documentos que não vêm para cá. De `src/api/pendentes.py` o estudo usa só o leitor da listagem: o comando de
coleta dele lê o grafo e não roda aqui.

## Como reproduzir

Com Python 3.12. A rede só é usada para instalar os pacotes: a análise sai dos arquivos do repositório, sem placa de vídeo,
modelo ou chave.

```bash
python -m venv .venv
. .venv/bin/activate        # no Windows: .venv\Scripts\activate
pip install -r requirements.txt
pip install -e .
python -m estudo tudo
```

O último comando confere os dados, faz a análise e desenha as figuras. Ele grava os números em `reports/resultados.json`,
as figuras em `reports/figuras/` e a lista de cada método em `reports/rankings/`, pastas que ficam fora do git. As duas
figuras deste README são cópias, guardadas em [`docs/figuras/`](docs/figuras/). Para conferir que o bloco de resultados e as
figuras daqui correspondem aos números que você acabou de gerar:

```bash
python -m estudo site --sem-render
```

**Quanto leva.** No workflow do GitHub Actions, em 26/12/2026, instalar as dependências levou menos de um minuto, e
`python -m estudo tudo`, cerca de cinco minutos. Num notebook ocupado com outras tarefas, a análise levou cerca de nove.

**O que esperar.** Os números de referência são os do workflow, que instala as mesmas dependências e refaz a mesma análise a
cada mudança. Na mesma máquina, duas execuções dão os mesmos números, fora as datas e os tempos. Em outra máquina, os métodos
sem aprendizado dão o mesmo número, e a fusão aprendida pode variar até cinco milésimos.

### Onde está cada coisa

| Item | Onde está |
|---|---|
| Apresentação | [`README.md`](README.md) |
| Dados | [`data/`](data/) |
| Código | [`src/`](src/) |
| Relatório e documentação | [`docs/`](docs/) |
| Workflow do GitHub Actions | [`.github/workflows/`](.github/workflows/) |
| Dependências com versão fixada | [`requirements.txt`](requirements.txt) |
| Exemplo das variáveis de ambiente | [`.env.example`](.env.example) |
| Arquivos fora do git | [`.gitignore`](.gitignore) |
| Licença | [`LICENSE`](LICENSE) |

## Limitações e próximos passos

- **A ementa não é a pergunta de um aluno.** Ela é escrita por quem conhece o ato, na linguagem da secretaria, e divide
  vocabulário com ele. O estudo não mede perguntas reais.
- **A resposta certa é o ato, não o artigo.** Vale qualquer ato de ementa igual à da consulta; outro ato, mesmo do mesmo
  assunto, conta como erro.
- **É um retrato da fonte num dia, com os erros dela:** num caso achado, o PDF listado é o de outro ato. Atos sem texto ou
  de efeito individual ficam de fora, o texto que veio por OCR tem erros e, em alguns atos, o cabeçalho que repete a ementa
  não saiu.
- **São dois modelos de vetor e dois de linguagem,** e os de linguagem só numa amostra. Reordenar não acha o ato que a busca
  deixou fora dos dez primeiros, e os modelos podem já conhecer alguns destes atos.
- **O reordenamento pelo serviço de assinatura não se refaz igual:** o que se refaz é a análise das respostas gravadas.
- **São sete hipóteses, sem correção para comparações múltiplas.** A do Sonnet contra o modelo local é a mais frágil.
- **A divisão em trechos do estudo não é a padrão do código do sistema,** que descarta o pedaço curto.
- **Vieses:** a média pende para os atos do CEPE, o conselho de ensino, pesquisa e extensão, e para os das décadas recentes.

A lista completa, com os vieses, os custos e a ética, está na
[página de limitações](https://lucasmsorrentino.github.io/busca-normas-ufpr/limitacoes.html)
([texto-fonte](docs/limitacoes.qmd)).

Próximos passos: o que os resultados mostram vira recomendação para o sistema maior, e nenhuma está decidida.

1. Manter o vetor de hoje, porque a troca se confirma nesta tarefa.
2. Rever a fusão com pesos iguais, medindo antes com perguntas reais.
3. Tratar à parte os atos que só alteram outro, com o que o grafo do sistema já registra sobre que ato altera qual norma.
4. Testar o reordenamento em perguntas reais, a começar pelo modelo local, que não pede serviço pago e precisa ficar mais
   rápido.
5. Medir com perguntas de alunos, sem dado pessoal e com a resposta certa marcada por gente.

## Autoria e contato

Lucas Martins Sorrentino. Contato: <https://github.com/lucasmsorrentino>.

### Como a IA foi usada

O estudo é do autor: sai do sistema que ele desenvolve, o UFPR GraphRAG, e foi ele quem definiu o que fazer nesta entrega,
dirigiu o trabalho e tomou as decisões de desenho: o repositório separado, os atos de efeito individual fora dos dados,
nenhum texto fora da busca e os dois modelos do reordenamento. É dele também o método: uma esteira de especificação e teste,
em que a regra é escrita antes, o teste falha antes de o código existir e cada entrega é revista em sessão separada. Parte
das técnicas da esteira foi adaptada das skills públicas de Matt Pocock, citadas em «Projetos de referência». Ele aprovou o
plano antes de o trabalho começar, autorizou cada rodada com placa de vídeo ou assinatura e conferiu o resultado: clonou este
repositório numa pasta nova, rodou `python -m estudo tudo` e obteve os números publicados.

A IA foi a ferramenta de execução, e o uso dela fica declarado aqui. Dentro dessa esteira, e sob a direção do autor, agentes
de código redigiram o plano, o código, os testes e os textos: modelos Claude, da Anthropic, pelo Claude Code, e o GLM-5.4, da
Z.ai, pelo OpenCode. Até 27/12/2026, sem contar a escrita deste README, as entregas e as revisões do estudo foram estas:

| Modelo | Entregas que escreveu | Revisões que fez |
|---|---|---|
| Claude Sonnet 5.6 | 57 | 17 |
| Claude Haiku 5.5 | 12 | 0 |
| Claude Opus 5.6 | 11 | 59 |
| Claude Fable 5.2 | 0 | 8 |
| GLM-5.4 | 7 | 5 |

Uma entrega que volta da revisão e é refeita conta de novo. Em 8 dos 69 trabalhos integrados do estudo houve revisão por um
modelo de outra família (Claude revendo GLM, ou GLM revendo Claude). Nos outros 61, quem escreveu e quem revisou foram modelos
Claude. No sistema maior, parte das revisões foi feita também por modelos GPT, Gemini e GLM.

**O que foi conferido.** O código do estudo tem testes, que o workflow roda a cada mudança. Os números de resultado das
páginas e deste README não são digitados: saem de um comando, que também confere o bloco e as figuras contra os resultados.
Em 27/12/2026, as páginas já publicadas (início, projeto, dados, método, resultados e limitações) foram conferidas por um
modelo de outra família (GLM-5.4), afirmação por afirmação, contra os arquivos do repositório do sistema, de onde este sai:
nenhuma afirmação estava errada; as diferenças eram tempos de execução, que mudam a cada rodada, e um caminho de arquivo que só
vale neste repositório; e o que não tem fonte naqueles arquivos é relato de quem conduziu o estudo, mais um commit que só existe
aqui. A página de reprodução e o protocolo não entraram nessa conferência. Este README passou por uma igual no mesmo dia, e os
dois primeiros parágrafos desta subseção, por outra; elas acharam uma frase errada nas limitações e duas imprecisas, uma na
abertura e uma nesta subseção, as três corrigidas; o que elas não puderam conferir nos arquivos, por qual programa cada modelo
rodou, é relato de quem conduziu o estudo.

### Bibliotecas

A licença é a que o pacote instalado declara. As dependências indiretas estão fixadas no mesmo
[`requirements.txt`](requirements.txt).

| Biblioteca | Para quê | Licença |
|---|---|---|
| matplotlib | as figuras | Python Software Foundation License |
| NumPy | contas com vetores | BSD-3-Clause, com partes em 0BSD, MIT, Zlib e CC0-1.0 |
| PyMuPDF | texto dos PDFs | AGPL-3.0 ou comercial (Artifex) |
| scikit-learn | TF-IDF e fusão aprendida | BSD-3-Clause |
| SciPy | dependência do scikit-learn: nenhum módulo do estudo o importa | BSD |
| snowballstemmer | radical das palavras em português | BSD-3-Clause |
| pytest | testes | MIT |
| Ruff | lint | MIT |

O código deste repositório está sob a licença [MIT](LICENSE); o PyMuPDF, que extrai o texto dos PDFs, é distribuído sob
AGPL-3.0 ou licença comercial.

Só a rodada dos vetores pede ainda o PyTorch (BSD-3-Clause) e o sentence-transformers (Apache-2.0), que não entram em
`requirements.txt`.

### Modelos

- [`google/embeddinggemma-300m`](https://huggingface.co/google/embeddinggemma-300m), vetores (licença Gemma);
- [`intfloat/multilingual-e5-large`](https://huggingface.co/intfloat/multilingual-e5-large), vetores (MIT);
- `claude-sonnet-5-6`, pelo Claude Code, e `gemma4:e4b`, pelo Ollama, no reordenamento.

### Projetos de referência

- o [agente das normas da UFPR](https://github.com/lucasmsorrentino/agente-normas-ufpr), do mesmo sistema;
- o analisador de português do [Apache Lucene](https://lucene.apache.org/), de onde vêm a lista de palavras vazias e a
  fórmula do IDF usadas na busca por palavras;
- o algoritmo de radicais do [Snowball](https://snowballstem.org/);
- as [skills de Matt Pocock](https://github.com/mattpocock/skills) (licença MIT), de onde a esteira adaptou parte das
  técnicas de planejamento, de teste e de revisão;
- o [Tesseract](https://github.com/tesseract-ocr/tesseract), no reconhecimento de caracteres, e o
  [Quarto](https://quarto.org/), na página.
