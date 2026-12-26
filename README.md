# A ementa acha a norma?

## Título e resumo

**A ementa acha a norma?** Este estudo usa como consulta a ementa (o resumo oficial, de uma frase) de cada ato dos conselhos
superiores da UFPR, procura o ato entre os textos deles e compara uma escada de métodos, do acaso e do TF-IDF ao BM25, aos
vetores, às fusões e ao reordenamento por LLM. Ele sai de um sistema de busca e grafo sobre as normas da UFPR, com API, MCP
e [agente](https://github.com/lucasmsorrentino/agente-normas-ufpr), cujo repositório completo abre depois.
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

<!-- resultados:inicio -->
Resultados em geração: o estudo está em andamento.
<!-- resultados:fim -->

## Página publicada e estado do workflow

[![ci](https://github.com/lucasmsorrentino/busca-normas-ufpr/actions/workflows/ci.yml/badge.svg)](https://github.com/lucasmsorrentino/busca-normas-ufpr/actions/workflows/ci.yml)

Página do relatório: <https://lucasmsorrentino.github.io/busca-normas-ufpr/>. Ela entra no ar com os primeiros resultados.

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

Os pacotes de `src/` que não são `estudo` vêm do sistema sem mudança de código: perdem só, em comentários, a referência a
documentos que não vêm para cá. De `src/api/pendentes.py` o estudo usa só o leitor da listagem: o comando de coleta dele lê
o grafo e não roda aqui.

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

Os números de referência são os do workflow, que roda os mesmos comandos a cada mudança.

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

- A ementa não é a pergunta de um aluno: é escrita por quem conhece o ato, na linguagem da secretaria, e divide vocabulário
  com ele.
- O gabarito é único por consulta: outro ato do mesmo assunto conta como erro.
- Atos sem texto ou de efeito individual ficam de fora, e o texto que veio por OCR tem erros.
- A divisão em trechos do estudo não é a padrão do código do sistema, que descarta o pedaço curto.
- Os LLMs são medidos numa amostra, e o reordenamento pelo serviço de assinatura não se refaz igual: o que se refaz é a
  análise das respostas gravadas.

A lista completa está em [limitações](docs/limitacoes.qmd).

Próximos passos: completar a coleta, as rodadas, a análise e a interpretação; o que o estudo mostrar sobre a busca vira
proposta para o sistema maior.

## Autoria e contato

Lucas Martins Sorrentino. Contato: <https://github.com/lucasmsorrentino>.

### Como a IA foi usada

O código, os testes e os textos são escritos por agentes de código, na maior parte modelos Claude, numa esteira de
especificação e teste: a regra é escrita antes, o teste falha antes de o código existir, e outro agente, em sessão separada,
revisa cada entrega. No sistema maior, parte das revisões foi feita por modelos de outra família (GPT, Gemini e GLM); no
estudo, em geral por modelos Claude.

O autor fez o pedido e decidiu o desenho, por exemplo: o repositório separado, os atos de efeito individual fora dos dados,
nenhum texto fora da busca e os dois modelos do reordenamento. As rodadas que pedem placa de vídeo ou assinatura são feitas
no computador dele, com aviso antes de cada uma.

### Bibliotecas

A licença é a que o pacote instalado declara. As dependências indiretas estão fixadas no mesmo
[`requirements.txt`](requirements.txt).

| Biblioteca | Para quê | Licença |
|---|---|---|
| matplotlib | as figuras | Python Software Foundation License |
| NumPy | contas com vetores | BSD-3-Clause, com partes em 0BSD, MIT, Zlib e CC0-1.0 |
| PyMuPDF | texto dos PDFs | AGPL-3.0 ou comercial (Artifex) |
| scikit-learn | TF-IDF e fusão aprendida | BSD-3-Clause |
| SciPy | contas numéricas | BSD |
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
- o [Tesseract](https://github.com/tesseract-ocr/tesseract), no reconhecimento de caracteres, e o
  [Quarto](https://quarto.org/), na página.
