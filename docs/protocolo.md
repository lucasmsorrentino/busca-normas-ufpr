# Protocolo do estudo «a ementa acha a norma?»

Este é o registro do que o estudo vai medir e de como vai julgar o que medir. Ele é versionado antes da coleta dos dados e
de qualquer ranking do estudo: a data do commit é a prova. Qualquer mudança posterior entra em [Revisões](#revisões), com
data e motivo.

A «ementa», aqui, é o resumo oficial de um ato, de uma frase, escrito pela secretaria dos conselhos superiores da UFPR. Não
é a ementa de uma disciplina.

## Pergunta de pesquisa

Dá para achar uma resolução da UFPR sabendo só do que ela trata? Com a ementa oficial como consulta e os artigos do ato
como documento, quanto cada peça da busca do projeto acrescenta (a busca por palavras, o vetor, a fusão e o reordenamento
por LLM), a troca de busca de 20/12/2026 se confirma nos conselhos, e a que custo?

A troca de 20/12/2026 é a mudança na busca que está no ar: de trechos de 800 caracteres com o modelo de vetores
`multilingual-e5-large` para trechos de 300 caracteres com o `embeddinggemma-300m`.

### A sonda que veio antes deste protocolo

Antes de escrever este protocolo, em 24/12/2026, houve uma sonda exploratória sobre os documentos dos conselhos que o
projeto já tinha, com um BM25 em Python puro. Ela não é o retrato de dados deste estudo, e os números dela não são
resultado dele:

- a ementa aparece inteira no texto do PDF em 663 de 1.474 atos;
- com o texto como publicado, Recall@1 de 0,727 e Recall@10 de 0,973;
- tirada a cópia literal da ementa, Recall@1 de 0,585 e Recall@10 de 0,836;
- só com o título do ato, Recall@10 de 0,035.

A sonda motivou a condição principal: o cabeçalho do PDF entrega a resposta. **Nenhum parâmetro foi escolhido com ela.**

## De onde vêm os dados e quem é a população

A fonte é a listagem pública de resoluções da SOC, a secretaria dos conselhos superiores da UFPR (soc.ufpr.br), lida
inteira pelo código do próprio estudo, com no máximo um pedido por segundo. De cada item saem o título, a data, o endereço
do PDF e a ementa. O texto vem do extrator do projeto, com reconhecimento de caracteres (OCR) nas páginas sem camada de
texto (menos de 30 caracteres) e nas que têm a camada embaralhada. Nenhum dado é sintético ou fabricado, e nada de índices
ou bases anteriores entra no estudo.

Na camada embaralhada, a extração devolve sinais no lugar das letras: a fonte do PDF não diz a que letra corresponde cada
desenho, ou o arquivo está danificado. A regra é pela forma do texto: a página com 200 caracteres ou mais e menos de 40% de
letras. Nas duas contas ficam de fora o espaço, o sublinhado, o ponto e as reticências, que enchem a linha de formulário e
o pontilhado de sumário. Se o OCR de uma página assim devolve proporção de letras menor que a da camada, ou nada, fica a
camada; com proporção igual ou maior, vale o OCR.

Ao montar a tabela, o título, a ementa e o texto são compostos (Unicode NFC). Linhas da listagem com o mesmo endereço de
PDF contam como um ato só, e o número das que saíram vai publicado no manifesto. A montagem só aceita a coleta inteira, e
para se o programa de OCR falhar, para nenhum ato sair da população por causa do computador.

O número de CPF, a matrícula SIAPE e o e-mail de fora da universidade saem do texto antes de qualquer conta, trocados pela
marca `[omitido]`: o rótulo e o resto da frase ficam, e o manifesto conta as trocas. Conta como CPF o número na forma com
pontos e hífen, os onze dígitos seguidos com os dois dígitos verificadores certos e os onze dígitos que vêm logo depois do
rótulo «CPF»; como SIAPE, o número de 5 a 9 dígitos que vem logo depois do rótulo «SIAPE»; e como e-mail de fora, o
endereço, com arroba ou com «&» no lugar dela, cujo domínio não é o da universidade. Conta também o trecho sem espaço que
termina no domínio de um provedor de e-mail conhecido, com qualquer sinal no lugar da arroba; a lista está em
`src/estudo/omitir.py`. O título e a ementa não são trocados, e o retrato em que sobra um desses dados, neles ou num texto,
não passa na conferência.

A **população** são os atos com texto extraído (`situacao = ok`), de efeito geral (`efeito = geral`) e com ementa de cinco
palavras ou mais. Cada ato fora dela é contado uma vez, no primeiro motivo que se aplica, nesta ordem: `individual`,
`sem_ementa`, `ementa_curta`, `sem_pdf`, `ilegivel` e `sem_texto`. É a ordem em que o dado chega: a listagem, o download
e a extração. `individual` vem na frente porque a tabela pública esvazia a ementa desses atos.

| Motivo | O que quer dizer |
|---|---|
| `individual` | ato de efeito individual, pela regra da ementa ou pela lista; a lista também guarda documento que não é ato de efeito individual e que a conferência decidiu não republicar |
| `sem_ementa` | a listagem não traz ementa |
| `ementa_curta` | ementa com menos de cinco palavras |
| `sem_pdf` | o PDF não foi baixado |
| `ilegivel` | o extrator falhou no PDF, ou o PDF está cortado, sem a marca do fim |
| `sem_texto` | menos de 200 caracteres depois da extração |

PDF cortado é o que não tem a marca `%%EOF` nos últimos 1.024 bytes, tirados os brancos e os NUL do fim. A coleta pede
esse arquivo mais uma vez, uma só, antes de ficar com ele assim, e a montagem não o manda ao extrator.

Um ato é de efeito individual quando a ementa fala em «recurso», «interposto», «interposta» ou «provimento», ou traz um
tratamento seguido de nome próprio. Os tratamentos, em qualquer caixa, são Prof., Profa., Professor, Professora, Servidor,
Servidora, Aluno, Aluna, Discente, Docente, Conselheiro, Conselheira, Senhor, Senhora, Dr., Dra., Sr. e Sra., no singular
e no plural, e ainda «Prof.ª», «Dr.ª» e «Sr.ª». Esses atos decidem o caso de uma pessoa e não são republicados: deles
ficam o título e a data; a ementa e o endereço do PDF saem vazios, e o texto não é republicado. O endereço sai porque o
nome do arquivo às vezes repete a ementa. A regra é simples de propósito e pode pegar ato que não é individual.

A ementa é composta (Unicode NFC) antes da regra. O nome abre por palavra de inicial maiúscula e tem duas ou mais palavras
assim, e o que está ligado por hífen ou apóstrofo é uma palavra só. As partículas `de`, `da`, `do`, `dos`, `das` e `e` só
contam no meio do nome: não valem como uma das duas palavras, e o que abre por partícula não é nome. A pontuação encerra o
nome, menos o ponto de abreviatura. As palavras da regra valem inteiras: o plural «recursos» não conta. São três as bordas
da regra do nome:

- as abreviaturas «Prof», «Dr» e «Sr» valem com ou sem ponto e com ou sem a marca de gênero («Profª», «Dr.ª», «Profa»);
- o hífen e o apóstrofo valem também nas formas tipográficas;
- a palavra com partícula elidida («d'Ávila») vale como palavra de inicial maiúscula quando o que vem depois do apóstrofo
  começa por maiúscula.

A regra tem dois erros conhecidos:

- **Para o lado de não publicar:** cargo ou unidade depois do tratamento contam como nome quando somam duas palavras de
  inicial maiúscula, como em «Professor Sênior da UFPR» ou em «Professor Visitante do Departamento de Artes». Numa contagem
  prévia, nos 1.488 atos que o sistema já indexava, 108 saem como individuais (51 pelas palavras da regra e 57 só pelo
  tratamento seguido de nome), e em 9 desses 57 o que vem depois do tratamento é cargo ou sigla.
- **Para o lado de publicar:** o nome de pessoa sem tratamento antes a regra não pega. Uma varredura por prenome conta esses
  casos antes de os dados serem publicados, e o que ela acha se decide um a um e entra numa lista publicada com o código
  (`src/estudo/individuais.txt`), que também marca o ato como individual. A varredura só conhece cerca de 250 prenomes. A
  lista também guarda documento que não é ato de efeito individual e que a conferência decidiu não republicar, antes de
  qualquer ranking do estudo e sem relação com resultado de busca: ele sai pelo mesmo caminho do ato individual, sem ementa,
  sem endereço e sem texto.

## A tarefa e de onde vem o gabarito

- **Consulta:** a ementa de um ato, como a SOC a publica, sem reescrita, menos a anotação de situação. A anotação é o
  parêntese que fecha a ementa (depois dele, só espaço, ponto ou ponto e vírgula), sem outro parêntese dentro, e que começa
  por um particípio seguido de «pelo», «pela», «pelos» ou «pelas», com ou sem um advérbio terminado em «mente» entre os
  dois: «(alterada pela Resolução ...)», «(revogada pela ...)». Conta como particípio a palavra terminada em «do», «da»,
  «to», «ta», «so» ou «sa», no singular ou no plural, em qualquer caixa. Duas anotações seguidas saem as duas. Nenhuma
  consulta é escrita por pessoa ou por modelo para o estudo. Cada ato da população dá uma consulta.
- **Resposta certa:** todos os atos da população cuja consulta normalizada é igual. A normalização (minúsculas, sem acento,
  só letras e números, espaços únicos) vale só para decidir quem é relevante e para a partição. A busca recebe a consulta
  sem normalizar.
- **Onde se procura:** em todos os atos da população, das duas metades da partição.

A anotação de situação sai porque é da fonte, posterior ao ato, e quase sempre cita o número de outro ato. Numa
contagem prévia, das 1.474 ementas que o sistema já tinha, 123 (8,3%) terminam assim, e 114 citam o número de outro ato. A
tabela publicada guarda a ementa inteira (a dos atos de efeito individual fica vazia), e o parêntese de conteúdo fica na
consulta. O texto sem a anotação é o que vale para a contagem de palavras, a partição e a condição sem ementa. A regra foi
decidida pela forma das ementas, antes de existir ranking.

O gabarito não vem do que se mede. A ementa foi escrita pela SOC, e nenhum método, modelo ou divisão em trechos decide quem
é relevante, quem entra na população ou em que metade cai.

## As condições de documento

| Condição | O que é o documento |
|---|---|
| `inteiro` | o texto extraído do PDF, como a carga do projeto o vê |
| `dispositivo` | o texto a partir do começo do dispositivo |
| `dispositivo_sem_ementa` | o `dispositivo` sem a cópia literal da ementa, quando houver |

O dispositivo começa depois da marca de «RESOLVE», que é a que vier antes no texto entre duas:

- a palavra «RESOLVE» ou «RESOLVEM» em maiúsculas, palavra inteira, em qualquer lugar da linha, com ou sem um espaço entre
  as letras;
- a linha que só tem essa palavra, em qualquer caixa, com ou sem dois-pontos.

Os dois-pontos que seguem a palavra ficam de fora. A palavra em minúsculas no meio de uma frase não conta. Sem a marca, o
dispositivo começa no primeiro «Art. 1º» no começo de uma linha, aceitas as grafias com e sem ponto («Art. 1º», «Art 1º»,
«Art. 1.º», «Artigo 1º»), com «º», «o» ou o sinal de grau («Art. 1o», «Art. 1°») e com um espaço antes do «º»
(«Art. 1 º»), sempre com a caixa como vai escrita aqui. Sem as duas, vale o texto inteiro.
A cópia literal da ementa é procurada sem diferença de acento, de caixa ou de espaços, e sai a primeira.

A regra do começo do dispositivo foi revista. Sem corte, o documento é o texto inteiro, com o cabeçalho, onde a ementa
costuma estar copiada. Nos 1.488 atos dos conselhos que o sistema já indexava, a primeira versão (só a palavra sozinha na
linha) deixava 171 sem corte (11%); em 98 deles a palavra fecha o parágrafo de abertura, que a extração entrega como uma
linha só. Com a regra revista ficam 63 (4%), e nenhum corte que já existia muda de lugar. Essa é uma contagem sobre textos,
e não um resultado de busca, e foi feita antes da coleta.

**A condição principal é `dispositivo`.** O cabeçalho do PDF muitas vezes repete a ementa, e com ele a busca só precisaria
reencontrar a própria consulta. A condição `inteiro` mostra o que o cabeçalho dá de graça, e
`dispositivo_sem_ementa` mostra o que sobra quando nem a cópia que está no dispositivo ajuda.

Os métodos por palavras leem só o texto do documento, nas três condições. Os vetores são medidos em `inteiro` e
`dispositivo`, e levam o título do ato no prefixo de cada trecho, como na carga do projeto. A fusão simples, a fusão
aprendida e o reordenamento por LLM são medidos só em `dispositivo`.

## Os métodos

Cada método devolve, para cada consulta, uma lista de até 100 atos, do melhor para o pior, com empate decidido pelo
identificador do ato. Método que trabalha com trechos dá a cada ato a pontuação do melhor trecho dele.

### A divisão em trechos

O `bm25` e os vetores usam a divisão em trechos do próprio projeto, por frases (modo `frases`), com a colagem do pedaço
curto e o texto do ato tratado como uma página. O pedaço curto entra no trecho vizinho, de modo que nenhum texto fica de
fora da busca por palavras nem da busca por vetores. O trecho que recebe um pedaço curto pode passar do tamanho pedido, em
até 160 caracteres.

A divisão padrão do projeto descarta o pedaço com menos de 80 caracteres quando o ato tem mais de um trecho. O índice que
estava no ar em 24/12/2026, quando o estudo foi planejado, foi dividido com ela; o que entrou no ar em 25/12/2026 cola o
pedaço curto, como o estudo. Nesse ponto, a divisão do estudo não é a padrão do projeto, o que entra nas limitações; elas
dizem também qual das duas o índice no ar usa, com a data. O estudo mede as duas parcelas: a que fica de fora na divisão
usada e a que ficaria de fora com o descarte. Cada uma é a parcela dos caracteres do documento, sem contar os espaços, que
não está em nenhum trecho (onde não há sobreposição).

A divisão fica fixada na rodada dos vetores. O cache dos vetores guarda a impressão dos trechos codificados, e a análise
refaz a divisão e compara: se diferir, é erro, e pede rodada nova. O baseline `tfidf` lê o ato inteiro, sem divisão.

### Ao acaso (`acaso`)

O valor esperado das métricas num sorteio uniforme dos atos, calculado, não sorteado.

### TF-IDF (`tfidf`), o baseline

Um vetor por ato, com os termos do analisador do projeto (minúsculas, sem acento, sem palavra vazia do português e com o
radical Snowball português). O peso de cada termo é `tf * (ln((1 + N) / (1 + df)) + 1)`, com norma 2, e a pontuação é o
cosseno. `tf` é a contagem do termo no ato, `df` é o número de atos com o termo e `N` é o número de atos. Sem parâmetro a
escolher.

### BM25 (`bm25`)

O recuperador de texto do projeto, sobre trechos de 300 caracteres sem sobreposição, com os mesmos termos do `tfidf`.
Parâmetros fixos: `k1 = 1,2` e `b = 0,75`. Sem ajuste.

### Vetores (`vetor_gemma300` e `vetor_e5_800`)

As duas configurações que o projeto já teve no ar:

- **`gemma300`** (a que está no ar):
  - modelo `google/embeddinggemma-300m`, modo `frases`;
  - tamanho de 300 caracteres, sem sobreposição;
  - prefixos `title: <título> | text: ` (trecho) e `task: search result | query: ` (pergunta).
- **`e5_800`** (a do sistema anterior):
  - modelo `intfloat/multilingual-e5-large`, modo `frases`;
  - tamanho de 800 caracteres, com 150 de sobreposição;
  - prefixos `passage: <título>\n` (trecho) e `query: ` (pergunta).

A consulta é a ementa com o prefixo de pergunta do modelo, e a pontuação do ato é a do trecho mais próximo (cosseno). A
comparação entre `gemma300` e `e5_800` é de configurações inteiras (modelo, tamanho, sobreposição e prefixos), não só de
modelos.

### Fusão simples (`rrf`)

Reciprocal rank fusion com `k = 60` sobre o `bm25` e o `vetor_gemma300`: a pontuação de um ato é a soma de
`1 / (60 + posição)` nas listas em que aparece.

### Fusão aprendida (`fusao`)

Para cada consulta, a união dos 20 primeiros atos de cada ranking de entrada vira uma tabela de pares (consulta, ato). Os
rankings de entrada são, dos que existem na condição `dispositivo`, os do `tfidf`, do `bm25`, do `vetor_gemma300`,
do `vetor_e5_800` e do `rrf`. O `acaso` e os braços do reordenamento não entram. O rótulo do par diz se o ato é
relevante. As colunas são:

- de cada ranking de entrada: `pont_<nome>` (a pontuação), `rpos_<nome>` (1 sobre a posição) e `fora_<nome>` (o ato não está
  na lista);
- `palavras_consulta` e `log_caracteres_dispositivo`;
- `consulta_cita_conselho` e `conselho_bate` (a consulta cita um conselho, e o do ato é um dos citados). A consulta cita um
  conselho quando a sigla dele aparece nela como palavra, em qualquer caixa, ou quando ela cita uma norma (resolução ou
  instrução normativa) cujo órgão é esse conselho: assim a sigla antiga de «37/97-CEP» conta como CEPE, e «CEP» fora do
  número de uma norma não conta. A sigla antiga «CA» não conta em lugar nenhum, nem no número de uma norma, porque a
  chave da norma do projeto não a reconhece;
- `consulta_cita_norma` e `cita_mesma_norma` (a consulta cita uma norma, e o texto do ato cita a mesma);
- `ano_nao_anterior` (o ano do ato não é anterior ao da norma que a consulta cita, a mais recente se forem várias;
  vale 1 quando a consulta não cita norma e quando o ato não tem ano).

Nenhuma coluna lê a ementa do ato candidato, e do título dele entram só o conselho e o ano.

Dois modelos do `scikit-learn`, com `random_state = 2027`, e as grades:

- regressão logística: `C` em 0,1; 1; 10;
- `HistGradientBoostingClassifier`: `learning_rate` em 0,05 e 0,1, e `max_leaf_nodes` em 7 e 15.

A escolha é feita por validação cruzada em 5 partes (`GroupKFold`), só no desenvolvimento, agrupada pelo grupo de ementa
igual: duas consultas de mesma ementa nunca ficam uma no treino e outra na validação. A nota de cada candidato da grade
é a MRR@10 das consultas de desenvolvimento com o ranking de fora da parte: cada consulta é ordenada pelo modelo
treinado nas outras quatro partes. Ganha a maior nota; no empate, o primeiro na ordem da grade (a regressão logística
antes, com `C` crescente; depois o outro modelo, com `learning_rate` e `max_leaf_nodes` crescentes). O modelo final é
treinado em todo o desenvolvimento e aplicado às consultas de teste.

### Reordenamento por LLM (`llm_sonnet` e `llm_local`)

Um modelo de linguagem reordena os 10 primeiros atos do ranking de entrada, que é o de maior MRR@10 no desenvolvimento
entre `bm25`, `rrf` e `fusao`; no empate, vale o primeiro nessa ordem. A MRR@10 de desenvolvimento da `fusao` é a nota
de fora da parte, e não a do modelo treinado em todo o desenvolvimento e medido nele, que sairia inflada. A nota de fora da parte é a
da configuração escolhida pela mesma validação, o que a favorece um pouco diante do `bm25` e do `rrf`, que não têm
escolha. Ela só pesa na escolha da entrada do LLM, e nenhum veredito sai dela.

São dois braços, medidos nas mesmas 300 consultas do teste, sorteadas com semente 2027, com o mesmo prompt (a instrução de
sistema e o pedido), os mesmos dez candidatos e a mesma ordem embaralhada, com semente fixa. O modelo vê a consulta e os
600 primeiros caracteres do dispositivo de cada candidato, e devolve a ordem.

- **`llm_sonnet`** (o principal): o Sonnet (`claude-sonnet-5-6`) pelo Claude Code em modo sem tela, com o login de uma
  assinatura e sem chave de API, sem ferramentas, com a instrução de sistema trocada pela do estudo e esforço `medium`.
- **`llm_local`** (o de comparação): o `gemma4:e4b` num servidor Ollama local, com `temperature = 0` e `seed = 2027`.

O estudo não controla tudo no braço `llm_sonnet`: o serviço não aceita `temperature` nem `seed`, e acrescenta a cada pedido
perto de mil tokens de contexto próprio (data, pasta de trabalho, sistema, dados da conta), medidos numa sonda de
25/12/2026 com um pedido de uma palavra. Por isso, o que se refaz é a análise a partir das respostas gravadas, e refazer a
rodada pede uma assinatura.

Resposta fora do formato é falha do modelo, e vale o ranking de entrada. Erro do serviço (limite do plano, tempo esgotado,
rede, login) não é falha do modelo: não é gravado, a rodada para depois de três erros seguidos e é retomada depois. Cache
sem todas as consultas da amostra não vale.

Antes das rodadas há um piloto de 30 consultas da metade de desenvolvimento por braço, sorteadas com semente 2027. Nenhuma
consulta do teste entra em piloto. O prompt e os parâmetros do pedido podem mudar até a primeira rodada começar; depois da
primeira chamada de qualquer braço sobre a amostra do teste, não mudam. Cada rodada tem teto de chamadas. A comparação de
cada braço com a entrada, e a de um braço com o outro, usa os mesmos dez atos, na ordem de entrada e na ordem de cada
modelo, lidas do registro das rodadas.

## A partição

Cada consulta cai numa de duas metades pela conta `int(sha256(ementa normalizada)[:8], 16) % 2`: 0 é desenvolvimento, 1 é
teste. Atos de ementa igual caem na mesma metade.

Toda escolha (parâmetro, modelo da fusão, entrada do LLM, o mais forte entre dois métodos) sai do desenvolvimento. O teste é
lido uma vez. Os testes do estudo têm de provar que trocar o gabarito do teste não muda as escolhas.

## As métricas e o intervalo

Todas são calculadas por consulta, sobre a lista de atos (cada ato uma vez, não cada trecho), e depois se tira a média das
consultas do teste.

- **Recall@k** (k = 1 e k = 10): vale 1 quando algum ato relevante está entre os k primeiros, e 0 caso contrário. Não é a
  fração dos relevantes achados, porque atos de ementa igual são respostas equivalentes: achar um deles responde à consulta.
- **MRR@10**, a métrica principal: 1 dividido pela posição do primeiro ato relevante, quando ela é de 1 a 10, e 0 caso
  contrário.

Consulta sem nenhum candidato vale 0 nas três e continua na média.

O **intervalo de 95%** vem de um bootstrap pareado com 10.000 reamostras e semente 2027. A unidade sorteada é o grupo de
consultas de ementa igual. Os limites do intervalo são os percentis 2,5 e 97,5 das reamostras. Na comparação de dois
métodos, o intervalo é o da diferença, consulta a consulta.

**«Ganho comprovado»:** a diferença pareada é a favor do método e o intervalo de 95% dela exclui o zero. Quando o intervalo
exclui o zero no sentido contrário, o veredito é «perda comprovada». Quando inclui o zero, é «sem diferença provada», o que
não demonstra que os dois métodos são iguais.

O **vazamento** é a diferença de cada método entre as condições de documento, com o intervalo pareado.

## As hipóteses

Todas são julgadas pela MRR@10, na condição `dispositivo` e nas consultas do teste. Uma hipótese só se sustenta com «ganho
comprovado». Cada intervalo é de 95%, sem ajuste pelo número de hipóteses.

| Hipótese | Sentido esperado | O que a derruba |
|---|---|---|
| H1 | `bm25` maior que `tfidf` | «sem diferença provada» ou «perda comprovada» do `bm25` sobre o `tfidf` |
| H2 | `vetor_gemma300` maior que `vetor_e5_800` | «sem diferença provada» ou «perda comprovada» do `vetor_gemma300` sobre o `vetor_e5_800` |
| H3 | `rrf` maior que o mais forte entre `bm25` e `vetor_gemma300` | «sem diferença provada» ou «perda comprovada» do `rrf` sobre esse método |
| H4 | `fusao` maior que `rrf` | «sem diferença provada» ou «perda comprovada» da `fusao` sobre o `rrf` |
| H5 | `llm_sonnet` maior que a entrada dele, na amostra de 300 | «sem diferença provada» ou «perda comprovada» do `llm_sonnet` sobre a entrada |
| H6 | `llm_local` maior que a entrada dele, na amostra de 300 | «sem diferença provada» ou «perda comprovada» do `llm_local` sobre a entrada |
| H7 | `llm_sonnet` maior que `llm_local`, na amostra de 300 | «sem diferença provada» ou «perda comprovada» do `llm_sonnet` sobre o `llm_local` |

Na H3, «o mais forte» é o de maior MRR@10 no desenvolvimento; no empate, o `bm25`. A H2 se repete na condição `inteiro`,
que é o texto que o sistema no ar indexa. A repetição tem o próprio veredito e não muda o da condição principal.

## O que é exploratório

O que está aqui é descrito, sem hipótese, e não sustenta conclusão sobre qual método é maior:

- **Cortes:** a MRR@10 do `bm25`, do `rrf` e da `fusao` por conselho, por década, pelo primeiro verbo da ementa (os seis mais
  comuns e «outros») e por atos com e sem OCR, sempre com o número de consultas de cada corte.
- **Custos:** tempo de cada etapa, tempo de placa e equipamento, tokens e falhas do LLM, tempo total da análise. O braço
  `llm_sonnet` não custa dinheiro além da assinatura, e o estudo publica dele os tokens, os tokens de raciocínio e o preço
  equivalente estimado pela ferramenta.
- **Leitura dos erros:** exame das consultas em que os métodos falham.
- **Importância das colunas** da fusão aprendida.

## O que pode ser cortado por prazo e como será declarado

Se o prazo apertar, os cortes saem nesta ordem:

1. o braço local do reordenamento, o `llm_local` (a H6 e a H7 ficam sem medir);
2. o reordenamento inteiro (a H5 também fica sem medir);
3. o vetor do sistema anterior (`vetor_e5_800`) nas duas condições (a H2 fica sem medir, e a fusão aprendida perde as
   colunas dele).

Todo método, condição ou hipótese que não for medido aparece nos resultados em `nao_medidos`, com o motivo. Nada sai em
silêncio.

## Revisões

- 24/12/2026: primeira versão, antes da coleta dos dados e de qualquer ranking do estudo.
- 25/12/2026: mudanças vindas de uma revisão do protocolo, que apontou pontos que a primeira versão deixava em aberto.
  Foram feitas antes da coleta dos dados e de qualquer ranking do estudo. Mudou o seguinte:
  - motivos de exclusão: o ato fora da população conta num motivo só, o primeiro que se aplica, na ordem em que o
    dado chega (`individual`, `sem_ementa`, `ementa_curta`, `sem_pdf`, `ilegivel`, `sem_texto`);
  - fusão aprendida: a validação cruzada agrupa pelo grupo de ementa igual, e a nota de cada candidato da grade é a
    MRR@10 de fora da parte;
  - entrada do LLM: no empate entre `bm25`, `rrf` e `fusao`, vale o primeiro nessa ordem, e a MRR@10 de desenvolvimento
    da `fusao` é a de fora da parte;
  - piloto do LLM: 30 consultas da metade de desenvolvimento, sorteadas com semente 2027, e o prompt congela na primeira
    chamada sobre a amostra do teste;
  - intervalo: os limites são os percentis 2,5 e 97,5 das reamostras;
  - H3: no empate sobre o termo de comparação, vale o `bm25`;
  - divisão em trechos: quem a usa são o `bm25` e os vetores.
- 25/12/2026, segunda revisão do dia, feita antes da coleta dos dados e de qualquer ranking do estudo. Mudou o seguinte:
  - começo do dispositivo: vale também o «RESOLVE» em maiúsculas no meio da linha ou espaçado, e mais grafias do
    «Art. 1º». Motivo: a regra anterior deixava 11% dos atos sem corte, com o cabeçalho no documento;
  - nome próprio: entram tratamentos novos, e a regra diz como o nome é reconhecido. Motivo: sem eles, nomes de pessoa
    sairiam na tabela pública;
  - divisão em trechos: o pedaço curto é colado no vizinho. Motivo: nenhum texto deve ficar de fora da busca;
  - acento: título, ementa e texto são compostos (Unicode NFC). Motivo: o acento como caractere à parte parte a palavra;
  - consulta: sai a anotação de situação. Motivo: é posterior ao ato e quase sempre cita outro ato;
  - fusão aprendida: a consulta passa a citar um conselho também pelo órgão da norma que ela cita. Motivo: a sigla antiga,
    como em «37/97-CEP», não contava como o conselho da norma;
  - montagem: linhas de mesmo endereço são um ato só, e coleta incompleta ou falha do OCR param a montagem. Motivo: nenhum
    ato deve entrar duas vezes nem sair por causa do computador;
  - reordenamento: passa a ter dois braços, com a H6, a H7 e nova ordem de corte. Motivo: decisão do autor, em 25/12/2026,
    antes de existir ranking de entrada;
  - falha do LLM: erro do serviço deixa de contar como falha do modelo. Motivo: o limite do plano não pode virar resultado.
- 25/12/2026, terceira revisão do dia, feita antes da coleta dos dados e de qualquer ranking do estudo. Nenhum método,
  hipótese, métrica, partição ou condição mudou. Mudou o seguinte:
  - sigla «CA»: muda só a justificativa, sem mudança no que se mede. Motivo: o texto dizia que «CA» não é sigla de
    conselho, e ela assina resoluções da UFPR; o que a deixa sem contar é a chave da norma do projeto não a reconhecer;
  - custos: os minutos do workflow dão lugar ao tempo total da análise. Motivo: os resultados não trazem os minutos do
    workflow, que a análise não mede de dentro dela.
- 25/12/2026, quarta revisão do dia, feita antes da coleta dos dados e de qualquer ranking do estudo. Nenhum método,
  hipótese, métrica, partição ou condição mudou. Mudou o seguinte:
  - OCR: a página com a camada de texto embaralhada também passa a ser lida por OCR, pela regra da seção dos dados. Motivo:
    uma norma da base do projeto, montada antes deste estudo, tinha a camada assim, e a regra foi decidida pela forma do
    texto dela, a proporção de letras, e não por resultado de busca;
  - motivos de exclusão: o PDF cortado, sem a marca do fim, passa a contar como `ilegivel`. Motivo: o arquivo daquela norma
    estava cortado, e um PDF assim era lido como `ok`, com texto ilegível.
- 25/12/2026, quinta revisão do dia, feita depois da coleta dos dados e antes de qualquer ranking do estudo. Nenhum método,
  hipótese, métrica, partição ou condição mudou. O motivo é dado pessoal, e não resultado de busca, e a população perde 14
  atos. Mudou o seguinte:
  - CPF, SIAPE e e-mail de fora da universidade: saem do texto, trocados pela marca `[omitido]`, pela regra da seção dos
    dados. Motivo: a conferência da coleta achou 2 números de CPF e 1 e-mail particular no texto de um ato e 2 matrículas
    SIAPE no de outro;
  - atos individuais: uma lista publicada com o código marca os que a regra da ementa não pega, e são esses os 14 atos que
    saem da população. Motivo: eles tratam de pessoa nomeada sem tratamento antes do nome;
  - endereço: o ato individual passa a sair da tabela também sem o endereço do PDF. Motivo: o nome do arquivo às vezes
    repete a ementa, com o nome da pessoa.
- 25/12/2026, sexta revisão do dia, feita depois da coleta dos dados e antes de qualquer ranking do estudo. Nenhum método,
  hipótese, métrica, partição ou condição mudou, e o código também não. O texto passa a dizer três coisas que o código
  publicado antes da coleta já fazia, achadas por uma segunda leitura do código por outro modelo. Mudou o seguinte:
  - consulta: o texto diz o que conta como particípio (a palavra terminada em «do», «da», «to», «ta», «so» ou «sa»);
  - fusão aprendida: o texto diz quais rankings entram, e que o `acaso` e os braços do reordenamento não entram;
  - fusão aprendida, `ano_nao_anterior`: o texto diz que vale o ano da norma mais recente, se a consulta cita várias,
    e que a coluna vale 1 quando a consulta não cita norma e quando o ato não tem ano.
- 25/12/2026, sétima revisão do dia, feita depois da coleta dos dados e antes de qualquer ranking do estudo. Nenhum método,
  hipótese, métrica, partição ou condição mudou, e a população não mudou. O motivo é dado pessoal, e não resultado de busca.
  Mudou o seguinte:
  - e-mail de fora da universidade: conta também o trecho que termina no domínio de um provedor de e-mail conhecido, com
    qualquer sinal no lugar da arroba. Motivo: a conferência do retrato remontado achou um segundo e-mail particular, no
    mesmo ato do primeiro, com a arroba trocada por outros caracteres na camada de texto do PDF.
- 25/12/2026, oitava revisão do dia, feita depois da coleta dos dados e antes de qualquer ranking do estudo. Nenhum método,
  hipótese, métrica, partição ou condição mudou, e a população perde mais 1 ato. O motivo é a decisão da conferência de não
  republicar um documento, e não resultado de busca. Mudou o seguinte:
  - atos individuais: a lista publicada com o código (`src/estudo/individuais.txt`) passa a 15 ids, porque guarda também um
    documento que não é ato de efeito individual e que a conferência decidiu não republicar, sem relação com resultado de
    busca. Ele sai pelo mesmo caminho do ato individual: ficam o título e a data, sem ementa, sem endereço e sem texto.
