# Radar Legislativo — Saúde/Farma

Monitora o que acontece em Brasília e pode afetar a indústria farmacêutica, em
três frentes:

1. **Proposições** da **Câmara dos Deputados** e do **Senado Federal**. Para
   cada uma, o Radar baixa o PDF do inteiro teor e **lê o projeto inteiro** —
   não só a ementa.
2. **Atos e publicações** da **Anvisa**, do **Ministério da Saúde** e da
   **ANS**.
3. **Agenda pública** do Presidente e de 15 outras autoridades com poder sobre
   registro, compra, preço, patente e cobertura.
4. **Chamadas públicas de fomento** à inovação (Finep e EMBRAPII), lidas por uma
   pergunta diferente: dá para submeter, até quando — e, quando não dá, quem vai
   ser financiado no lugar.

Cada item é classificado em **alto, médio ou baixo impacto** por **leitura do
texto** (Anthropic Claude, Google Gemini ou Ollama local). Não existe
classificação por palavra-chave: contar termos não distingue um projeto que
muda a regra de registro de um que menciona "medicamento" de passagem, e um
nível de impacto errado é pior que nenhum. O que não pôde ser lido fica
**pendente** — entra no painel como "sem leitura", com filtro próprio, e espera
uma próxima passada (`--classificar-pendentes`).

## Quem classificou cada item

`fonte_classificacao` diz a procedência, e o painel mostra isso em cada
registro — porque um nível de impacto só vale o que vale a leitura que o
produziu:

| valor | significa |
|---|---|
| `ia` | o pipeline leu: `src/classify.py` chamou um modelo com o texto |
| `manual` | alguém leu o item e escreveu a classificação à mão |
| `triagem` | o nível saiu de correspondência de termos, com texto de template — sem leitura detalhada. **Proibido na agenda**: `storage.salvar_evento_agenda()` recusa |
| `pendente` | ninguém leu |

**Hoje não há nenhum item `ia`, e isso é a combinação, não uma falha**: a
classificação é feita por leitura em conversa, não por API paga. O
`classify.py` existe e funciona para o dia em que houver provedor, mas o fluxo
normal é coletar com o pipeline e classificar à mão por cima do texto que o
`pypdf` extraiu.

Isso foi corrigido em 27/11/2026: antes, tudo que não estava pendente era
gravado como `ia`, e o rodapé do painel anunciava "leitura do texto integral"
para classificação que tinha sido escrita à mão.

### Agenda nunca por palavra-chave

Instrução explícita do usuário em 04/12/2026, e há uma trava no código para
garanti-la: `storage.salvar_evento_agenda()` recusa `fonte_classificacao =
'triagem'`.

O motivo é concreto. Eu tinha classificado 48 compromissos por regra de termo
("tem empresa da lista no registro → alto") e descartado outros 308 por não
casarem com termo nenhum. Isso erra nos dois sentidos: a **Vertex** não estava
na minha lista de empresas e passou batido em três agendas distintas; e os
registros que a regra descartou traziam, no detalhamento, coisas como *"os
impactos da entrada em vigor da integralidade do Most Favored Nation"* (Amgen
com a Conitec) e *"oportunidades de desenvolvimento e produção de medicamentos
envolvendo Brasil e China"* (Eurofarma com o CEIS).

O registro do e-Agendas tem uma linha e diz quem se reuniu com quem sobre o
quê. Decidir impacto pela presença de uma palavra nele é adivinhar.

## A lente é a Eurofarma

A pergunta não é "isso é saúde?", é **"o que isso muda para uma farmacêutica
brasileira de grande porte?"** — genéricos, similares, medicamentos de marca sob
prescrição, linha hospitalar, isentos e biológicos em expansão, vendidos pelo
canal farmácia, pelo hospitalar e para compras públicas, sob registro da Anvisa,
preço da CMED, regra de patente e decisão da Conitec. Movimento de **concorrente**
conta pela mesma lente: reunião de governo com outro laboratório ou regra que
favoreça um rival é informação de valor.

Fica em **baixo**, por mais que seja saúde e envolva dinheiro público: EPI,
insumo de proteção e material de consumo; serviço, consulta e procedimento sem
medicamento atrelado; força de trabalho de saúde, inclusive imunização de
categoria profissional; infraestrutura, obra, leito e transporte; dispositivo
médico, diagnóstico, suplemento, alimento e cosmético; campanha, data
comemorativa, evento, estatística e painel de dados.

Esperar que a maior parte da lista fique em "baixo" é o resultado correto, não
uma falha — a maioria absoluta dos PLs de saúde não toca o negócio farmacêutico.
O critério completo está no prompt de [`src/classify.py`](src/classify.py).

## Por que ler o texto inteiro

A ementa de um projeto de lei quase sempre é uma frase genérica —
*"altera a Lei nº 6.360, de 23 de setembro de 1976"* — que não diz nada sobre
o que o texto faz. O que importa está no articulado (os artigos) e na
justificativa do autor, que vêm no PDF do inteiro teor.

Desde 26/11/2026 o Radar extrai esse PDF ([`src/pdf_extract.py`](src/pdf_extract.py)),
**guarda o texto no banco** e manda o texto — não a ementa — pra classificação.
Antes o texto era baixado, usado e descartado; quem fosse reler o projeto
depois só tinha a ementa de volta. Com o texto salvo dá pra reclassificar e
reescrever o resumo sem baixar tudo de novo.

A leitura produz três campos distintos, que respondem três perguntas
diferentes na tela de detalhe:

| Campo | Pergunta |
|---|---|
| `resumo` | O que o projeto faz? |
| `o_que_muda` | O que muda na prática, e para quem? |
| `justificativa_relevancia` | Por que isso importa (ou não) ao setor? |

## Onde o projeto está

A situação oficial de uma proposição é texto correto e ilegível para quem não
trabalha na Casa: *"Aguardando Chancela e Publicação do Despacho"*. O painel
mostrava isso cru.

Agora a tela de detalhe abre com uma **trilha** — Apresentada → Comissões →
Plenário → Casa revisora → Sanção → Lei —, com o passo vencido preenchido, o
atual marcado e os seguintes apagados. O texto oficial continua logo abaixo: a
trilha orienta, não substitui. Na lista, cada registro ganha um selo com o nome
da etapa.

O mapa está em [`src/tramitacao.py`](src/tramitacao.py). Para a Câmara é por
**código** de situação — 89 dos 99 códigos da tabela oficial —, porque código é
estável e a descrição muda sem aviso; quando a API devolve código nulo, cai
para casamento por texto. Para o Senado só há texto, então esse lado é mais
frágil por construção.

Ficam de fora de propósito as situações do Conselho de Ética, o envio ao TCU e
a tramitação suspensa: não são etapas de projeto de lei, e encaixá-las na
trilha daria posição falsa. Situação que não casa com nada vira "etapa não
identificada" em vez de chute — errar a etapa é pior que não mostrá-la, porque
induz a achar que há prazo quando não há.

A tela de detalhe mostra os três, mais a **ementa oficial** separada (recolhida
por padrão), porque ementa e articulado divergirem é informação. No rodapé, o
painel diz de onde saiu a classificação — leitura do texto integral, leitura só
da ementa (quando o PDF não pôde ser extraído), ou nenhuma leitura ainda.

## Como funciona

1. Consulta a [API da Câmara](https://dadosabertos.camara.leg.br/) e a
   [API do Senado](https://legis.senado.leg.br/dadosabertos) por proposições
   apresentadas nos últimos N dias.
2. Pra cada proposição nova, baixa o PDF do inteiro teor e extrai o texto.
3. Manda o texto para leitura, que devolve os três campos acima, as áreas
   impactadas, o tipo de impacto (tributário, regulatório etc.) e o nível
   estimado (alto/médio/baixo). Sem provedor configurado, o item é gravado
   como pendente.
4. Coleta e classifica, pelo mesmo critério, os atos da Anvisa/Ministério da
   Saúde/ANS e os compromissos de agenda das autoridades.
5. Guarda tudo em um banco SQLite local (`data/radar.db`), identificando cada
   proposição por `(casa, id de origem)` para não reprocessar a mesma duas
   vezes nem misturar as numerações das duas casas.
6. Gera o painel (`data/index.html`, `noticias.html`, `agenda.html`,
   `salvos.html`), imprime um resumo no terminal e opcionalmente exporta CSV.

**Proposição coletada nunca sai do painel.** O julgamento de relevância fica no
`nivel_impacto` e na justificativa, que é o que os filtros usam — esconder por
completo o que a IA achou irrelevante tirava a chance de conferir a
classificação e de achar de novo o que ela errou.

## Instalação

```bash
cd radar-legislativo
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
```

Edite o `.env` e escolha um provedor de IA (opcional — veja "Custo" abaixo):

- **Gemini** (tem tier gratuito): crie a chave em [aistudio.google.com/apikey](https://aistudio.google.com/apikey)
  e preencha `GEMINI_API_KEY`.
- **Anthropic (Claude)**: crie a chave em [console.anthropic.com](https://console.anthropic.com/settings/keys)
  e preencha `ANTHROPIC_API_KEY` (se a chave for "identity-linked", também
  precisa de `ANTHROPIC_WORKSPACE_ID` — veja o comentário no `.env.example`).
- **Ollama** (modelo local, sem chave nem custo por token — veja
  "Classificação local com Ollama" abaixo): defina `LLM_PROVIDER=ollama`.

Sem nenhuma chave configurada, a coleta funciona normalmente, mas nada é
classificado: os itens ficam pendentes até você configurar um provedor e rodar
`--classificar-pendentes`.

As APIs da Câmara, do Senado e os feeds dos reguladores são públicos e não
pedem cadastro. A agenda das autoridades pede `EAGENDAS_TOKEN` (ver seção
própria abaixo).

## Uso

```bash
python main.py                        # últimos 7 dias, todas as frentes
python main.py --dias 2               # só ontem e hoje
python main.py --dias 15              # janela maior
python main.py --fontes camara        # só uma das casas
python main.py --tipos PL,PLP,MPV     # tipos de proposição (só afeta a Câmara)
python main.py --mostrar-todas        # inclui também os marcados como não relevantes
python main.py --export relatorio.csv # exporta o relatório
python main.py --sem-navegador        # não abre o relatório automaticamente
python main.py --sem-classificar      # só coleta, deixa tudo pendente de leitura
python main.py --classificar-pendentes  # relê o que ficou pendente em coletas anteriores
python main.py --sem-monitoramento    # pula atos/agenda, roda só proposições
python main.py --sem-publicar         # não publica no GitHub Pages ao final
```

## Custo de rodar com IA

Preços oficiais (por 1 milhão de tokens):

| Provedor | Entrada | Saída | Custo por proposição |
|---|---|---|---|
| Claude Sonnet 5 | $2,00 | $10,00 | ~$0,015 a $0,03 |
| Gemini 3.6 Flash (promocional até dez/2026) | $0,75 | $3,75 | ~$0,006 a $0,012 |

Esses valores são mais altos que os de antes de 26/11/2026 porque o prompt
agora carrega o texto integral do projeto (até 24 mil caracteres, ~6 mil
tokens) em vez de só a ementa. Com o volume real observado (~3 proposições
novas de saúde por dia, chegando a ~10-13 em picos), isso dá **~$0,55 a $2,70
por mês** dependendo do provedor.

Rodar o script não consome crédito de nenhuma conversa com o Claude Code — as
chamadas de IA saem direto do script Python com as chaves do `.env`.

## Classificação local com Ollama (sem chave, sem custo por token)

Terceira opção além de Claude/Gemini: rodar um modelo aberto localmente via
[Ollama](https://ollama.com/), de graça e offline (só a instalação inicial
precisa de internet, pra baixar o binário e o modelo).

```bash
# 1. Instale o Ollama (https://ollama.com/download) ou baixe só o binário CLI
#    (ollama-darwin.tgz / ollama-linux-*.tgz em github.com/ollama/ollama/releases)
#    se preferir não instalar o app completo.
ollama serve                       # sobe o serviço em localhost:11434 (deixe rodando)
ollama pull qwen2.5:7b-instruct    # baixa o modelo (~4,7 GB, uma vez só)
```

No `.env`, defina:

```bash
LLM_PROVIDER=ollama
OLLAMA_MODEL=qwen2.5:7b-instruct   # já é o padrão se omitir
```

A partir daí, `python main.py` classifica pelo modelo local automaticamente
— mesmo prompt, mesmo schema estruturado (JSON forçado via
`ClassificacaoSchema`) que os provedores pagos usam, só que rodando na sua
própria máquina.

**Trade-offs a considerar:**
- **Qualidade**: um modelo de 7-8B parâmetros é bom, mas não tão preciso
  quanto Claude/Gemini em casos ambíguos (ex: distinguir impacto direto vs.
  indireto por demanda induzida — ver o prompt em
  [`src/classify.py`](src/classify.py)). Vale amostrar os resultados de vez
  em quando comparando com uma leitura manual.
- **Contexto**: o texto integral é bem maior que a ementa. Confirme que o
  modelo escolhido tem janela de contexto suficiente (qwen2.5 tem 32k tokens,
  folgado pro teto de 24 mil caracteres do prompt).
- **Velocidade**: bem mais lento que uma API na nuvem (segundos por
  proposição em vez de frações de segundo), mas sem rate limit e sem custo
  por chamada — rodar um backfill grande localmente é questão de tempo, não
  de dinheiro.
- **Hardware**: qwen2.5:7b-instruct roda bem em 16GB de RAM (ex: Apple
  Silicon M1/M2/M3). Modelos maiores (14B+) são mais precisos mas exigem
  mais memória — ver `OLLAMA_MODEL` no `.env.example` pra trocar.
- Se o serviço do Ollama cair no meio de uma execução, o pipeline não
  quebra: `classify.py` levanta `ClassificacaoIndisponivel` e o registro cai
  de volta como pendente, do mesmo jeito que já acontece com falha de rede na
  API paga — e `--classificar-pendentes` recupera depois.

## Preenchendo o histórico (backfill)

Pra processar proposições mais antigas, não só as novas, é só aumentar
`--dias` (a API da Câmara limita consultas a no máximo ~3 meses de diferença
entre as datas, então o cliente já quebra automaticamente janelas maiores em
blocos de até 90 dias). Use `--sem-classificar` pra separar as duas etapas num
backfill grande: primeiro coleta tudo (de graça, só rede), depois roda
`--classificar-pendentes` para ler em cima do que já está no banco.

Número de referência, já validado: o ano de 2026 (até 01/09) tem **1.055
proposições** no tema Saúde na Câmara. Rodar a IA em cima de tudo isso,
lendo o texto integral de cada uma, custa **~$6 a $30** dependendo do
provedor.

## Painel e "Minhas salvas"

O painel tem quatro páginas, montadas por `src/report.py` a partir dos
templates/CSS/JS de `frontend/` (ver "Estrutura" abaixo) e publicadas juntas
por `src/publish.py`:

- **`index.html`** — proposições da Câmara e do Senado: KPIs, gráficos, busca
  e filtros (casa, nível de impacto, área, órgão, situação). Cada registro tem
  uma estrela pra marcar como salvo, clicável sem abrir o detalhe. Clicar no
  registro abre a tela de detalhe com a leitura completa do projeto (ver "Por
  que ler o texto inteiro" acima).
- **`noticias.html`** — atos e publicações da Anvisa, do Ministério da Saúde e
  da ANS, com busca e filtros por órgão e nível.
- **`agenda.html`** — agenda pública das autoridades, navegável por
  calendário: escolha os dias e veja quem se reuniu com quem, agrupado por
  órgão. Mostra o detalhamento do compromisso e os participantes, que é onde
  normalmente aparece o nome da empresa recebida.
- **`editais.html`** — chamadas públicas da Finep e da EMBRAPII, ordenadas por
  **prazo** e não por impacto: num edital a data-limite é o que obriga a
  decidir. Tem filtro "ainda dá para submeter", que confere a data de verdade
  em vez de confiar na situação declarada pela fonte (a Finep mantém chamadas
  marcadas como "Aberta" cujo prazo já passou).
- **`salvos.html`** — só as proposições marcadas, com os mesmos
  busca/ordenação, mais exportação pra CSV e "Limpar todas".

O "salvo" fica gravado no `localStorage` do navegador, então é por
pessoa/navegador, não por conta — não passa pelo servidor nem pelo banco.

## O que o Radar joga fora

Ler tudo e **guardar só o que é do setor**. Depois da leitura, o item que ficou
em `nivel_impacto = 'baixo'` **e** sem nenhuma área de saúde identificada é
movido para a tabela `descartados`, que guarda apenas chave, título, nível e
motivo. O que vai embora é o peso: o texto integral do PDF, que são dezenas de
milhares de caracteres por proposição.

Os dois critérios valem juntos, nunca um só. Um PL de saúde que ficou em baixo
(serviço, força de trabalho, infraestrutura) tem área preenchida e **fica** no
painel; um PL que cria cargo de juiz não tem área nenhuma e sai.

Isso é o oposto do filtro de tema que foi removido da coleta: lá o descarte era
*antes* de ler, e ninguém sabia o que tinha sido perdido. Aqui é *depois*, com
o motivo registrado e o item contável.

**O dedupe consulta a tabela de descartados** (`storage._ja_visto`). Sem isso, a
coleta seguinte baixaria o PDF e pagaria a leitura do mesmo item outra vez, todo
dia, para sempre.

## Editais e chamadas de fomento

Duas fontes, e cada uma exigiu um caminho diferente:

- **Finep** ([`src/finep_client.py`](src/finep_client.py)) — a página de
  oportunidades é um SPA Liferay, mas o widget consome um endpoint JSON
  público e sem autenticação (`/o/c/chamadapublicas`). Não é scraping: é a
  mesma API que o site usa. Traz as ~480 chamadas do acervo com campos
  estruturados, incluindo tema, público-alvo, contrapartida e **prazo de
  submissão**.
- **Comissão Europeia** ([`src/eu_funding_client.py`](src/eu_funding_client.py)) — o
  Funding & Tenders Portal expõe uma API de busca pública que responde com a
  chave genérica `SEDIA`. **Pegadinha**: `query` e `languages` têm de ir como
  partes *de arquivo* do multipart, com content-type JSON; como campos de texto
  a API devolve 500 sem dizer por quê. O cliente monitora só os programas de
  saúde (HLTH, IHI, EDCTP3, EU4Health, Missão Câncer) — decisão de escopo de
  fonte, não filtro de conteúdo: sem ela a busca traz biodiversidade e esporte.
  Como na Finep, o campo `status` mente (marca "Open" tópico vencido em 2023),
  então quem decide se está aberta é a data.

  **Não prometa dinheiro que não existe**: entidade brasileira pode participar
  do Horizonte Europa mas **não é automaticamente elegível a receber recurso da
  UE** — só quando o tópico nomeia o Brasil ou considera a participação
  essencial. O prompt de edital carrega essa ressalva, e toda chamada europeia
  no painel a repete em "o que muda". Elas valem sempre como sinal de para onde
  a pesquisa farmacêutica europeia está indo.
- **EMBRAPII** ([`src/embrapii_client.py`](src/embrapii_client.py)) — o custom
  post type das chamadas não está exposto na REST API do WordPress e a página
  de arquivo monta a lista por JavaScript. O caminho que funciona é o sitemap
  do post type (`/chamadas_publicas-sitemap.xml`), com título e resumo saindo
  do JSON-LD de cada página. **As datas do site são carimbo de uma migração**
  (todas 2024-10-03), então o cliente ignora a janela de dias e deixa o dedupe
  por chave decidir o que é novo.

A leitura usa prompt próprio ([`_SYSTEM_PROMPT_EDITAL`](src/classify.py)),
porque a pergunta aqui não é "que regra mudou" e sim "dá para pegar esse
dinheiro, e quem mais vai pegar". Alto é tema farmacêutico **ainda aberto**;
médio é tema farmacêutico encerrado ou sem via de submissão empresarial; baixo
é fora de saúde ou credenciamento institucional.

**Encomenda tecnológica (ETEC)** ainda não tem cliente: não existe registro
único: cada órgão publica a sua, e o PNCP (o registro nacional de contratações)
não respondeu às consultas de teste. É o próximo passo natural desta frente.

## Agenda de autoridades — e-Agendas/CGU

Além da agenda do Presidente (scraping público do gov.br/planalto, sem
chave), o Radar cobre **16 autoridades de 7 órgãos** via API oficial do
e-Agendas (CGU) — [`src/eagendas_client.py`](src/eagendas_client.py). Essa
é a fonte que traz os sinais mais diretos de agenda estratégica: reuniões
nomeadas com farmacêuticas (concorrentes inclusive), visitas a fábricas e
eventos setoriais.

O critério de quem entra: cargos que decidem ou instruem as alavancas do
setor — não a cúpula por hierarquia. Em ordem de "temperatura" observada na
primeira semana, os mais produtivos foram o **Diretor de Assistência
Farmacêutica e Insumos Estratégicos** (compras do SUS), a **Secretária de
Ciência, Tecnologia e Inovação em Saúde** (política industrial) e o
**Diretor do Complexo Econômico-Industrial da Saúde** — bem acima dos
ministros em densidade de reunião com empresa nomeada.

| Órgão | Cargos acompanhados |
|---|---|
| Presidência | Presidente da República |
| Ministério da Saúde | Ministro; Secretário-Executivo; Secretária de Ciência, Tecnologia e Inovação em Saúde; Diretor do Complexo Econômico-Industrial da Saúde; Diretor de Assistência Farmacêutica e Insumos Estratégicos; Diretora de Gestão e Incorporação de Tecnologias em Saúde (Conitec); Diretor do Programa Nacional de Imunizações; Secretário de Atenção Especializada à Saúde |
| Anvisa | Diretor-Presidente e dois diretores do colegiado |
| ANS | Diretor-Presidente |
| MDIC | Ministro |
| INPI | Diretor de Patentes |
| Fiocruz | Vice-Presidente de Produção e Inovação |
| Hemobrás | Diretora-Presidente |

**Precisa de `EAGENDAS_TOKEN`** no `.env` — diferente das outras chaves do
projeto, esse é um **token pessoal**, vinculado à conta gov.br de quem
gerou. Gere em [eagendas.cgu.gov.br](https://eagendas.cgu.gov.br) depois de
logar: menu do perfil → "Meus tokens" → gerar novo (só aparece uma vez). Sem
essa variável, `eagendas_client.listar_novas()` simplesmente devolve lista
vazia, sem erro — o resto do Radar continua funcionando normalmente.

A API identifica cada autoridade por um `apo_id` (a pessoa) vinculado a um
`cargo_comissao_id` (o cargo em si). Os `apo_id` usados hoje
(`src/eagendas_client._AUTORIDADES`) foram resolvidos manualmente
consultando `GET /orgaos?sigla=MS|MDIC|ANVISA` e depois
`GET /agentes-publicos-obrigados?orgao_id=X&situacao=ativo`. **Se a pessoa no
cargo trocar**, o `apo_id` antigo para de aparecer como `situacao=ativo` —
repita essa consulta pra achar o novo e atualize o dicionário (a docstring do
módulo tem o passo a passo).

**Gotcha de TLS**: alguns sites governamentais mandam uma cadeia de
certificado incompleta (falta o intermediário) — `curl`/navegadores toleram
porque buscam o intermediário sozinhos, mas o verificador padrão do Python
não. Resolvido com a lib `truststore` (troca o verificador pelo nativo do SO,
injetado no topo de `main.py`) — mais correto, não uma flexibilização de
segurança.

## Limitações atuais / próximos passos

- **Câmara e Senado não são deduplicados entre si.** Um projeto que tramita
  nas duas casas aparece como dois registros separados (um por casa) —
  decisão deliberada, pra manter as duas casas sempre visíveis
  separadamente na interface, em vez de tentar (e errar) uma fusão
  automática.
- **O filtro por tema depende da classificação da própria fonte**, que é
  ampla. É por isso que a leitura reavalia e marca nível baixo com frequência
  dentro de uma busca ampla — mas proposições que a Câmara não rotula no tema
  Saúde não entram na busca.
- **Sem provedor de leitura configurado, nada é classificado.** Os itens ficam
  pendentes, aparecem no painel como "sem leitura" (há filtro próprio pra eles)
  e esperam `--classificar-pendentes`. Isso é deliberado: antes havia uma
  camada de palavras-chave de fallback, e ela errava o nível com frequência —
  um impacto "alto" que ninguém apurou é pior que um campo vazio.
- **PDFs escaneados sem camada de texto** não têm o conteúdo extraído; nesse
  caso a classificação volta a usar só a ementa, e o rodapé do detalhe diz
  que o inteiro teor não pôde ser extraído.
- **O prompt trunca em 24 mil caracteres** o que vai pra IA (o banco guarda
  até 60 mil). Projetos muito longos — códigos inteiros, por exemplo — têm o
  fim do texto cortado; o articulado e a justificativa, que são o que decide a
  classificação, vêm antes disso na esmagadora maioria dos casos.
- A lente (hoje: indústria farmacêutica, perfil Eurofarma) está inteira no
  prompt de [`src/classify.py`](src/classify.py) — inclusive a lista do que
  **não** conta. Para acompanhar outro setor ou outra empresa, é o único lugar
  a mexer.

## Estrutura

```
main.py                    orquestra a coleta, classificação e o painel
src/camara_client.py       chamadas à API da Câmara dos Deputados
src/senado_client.py       chamadas à API do Senado Federal
src/anvisa_news_client.py  atos da Anvisa (Plone REST API, sem chave)
src/saude_news_client.py   publicações do Ministério da Saúde (sitemap, sem chave)
src/ans_news_client.py     publicações da ANS (sitemap, sem chave)
src/agenda_presidente_client.py  agenda do Presidente (gov.br/planalto, sem chave)
src/eagendas_client.py     agenda de 16 autoridades via API do e-Agendas/CGU (precisa de token)
src/finep_client.py        chamadas públicas da Finep (API JSON do Liferay, sem chave)
src/embrapii_client.py     chamadas públicas da EMBRAPII (sitemap do post type, sem chave)
src/pdf_extract.py         download e extração do texto integral do inteiro teor
src/classify.py            a lente (prompt) e as chamadas à Anthropic / Gemini / Ollama
src/storage.py             persistência em SQLite (proposições + atos + agenda + editais)
src/report.py              gera dados.js e monta o HTML das 4 páginas a partir de frontend/
src/publish.py             publicação automática no GitHub Pages (copia pra docs/ + git push)
frontend/                  HTML/CSS/JS de verdade do painel — sem framework, sem build step
  estilos.css                 todo o CSS (tema claro/escuro, registros, modal, gráficos...)
  helpers.js                  utilitários globais (salvos, escape, transições, KPIs)
  item-modal.js               registro de proposição + tela de detalhe
  brasil.js / noticias.js / agenda.js / editais.js / salvos.js   lógica de cada página
  _base.html / _modal.html    casca compartilhada (topbar, container, modal, footer)
  *.body.html                 conteúdo específico de cada página
```

`src/report.py` só faz duas coisas: converte as linhas do banco pro JSON de
`dados.js`, e monta cada página substituindo um punhado de placeholders
(`$TITULO`, `$CORPO`, `$VERSAO`...) nos templates de `frontend/` via
`string.Template` — nenhum CSS/JS fica embutido em string Python.
