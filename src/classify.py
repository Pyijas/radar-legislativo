"""
Interpretação e classificação de uma proposição via LLM.

A entrada é o **texto integral** do projeto (extraído do PDF do inteiro teor
em src/pdf_extract.py), não só a ementa. Isso mudou em 26/11/2026: ementa de
PL costuma ser uma frase genérica — "altera a Lei nº 6.360, de 1976" — que
não diz o que o texto faz. A leitura do articulado e da justificativa do
autor é o que permite responder as três perguntas que a tela de detalhe faz:

    resumo      -> o que o projeto faz
    o_que_muda  -> o que muda na prática, e para quem
    justificativa_relevancia -> por que isso importa (ou não) ao setor

Suporta três provedores, escolhidos pela variável de ambiente LLM_PROVIDER
("anthropic", "gemini" ou "ollama"). Se não for definida, usa "gemini" quando
GEMINI_API_KEY estiver presente, senão "anthropic" — assim quem só configurou
uma chave gratuita do Gemini não precisa mexer em mais nada.

"ollama" roda um modelo local via Ollama (https://ollama.com/), sem chave de
API nem custo por token — precisa do serviço `ollama serve` rodando em
OLLAMA_BASE_URL (padrão http://localhost:11434) com o modelo de OLLAMA_MODEL
já baixado (`ollama pull <modelo>`). Mesmo prompt e mesmo schema estruturado
dos outros dois provedores — o resto do pipeline (main.py, storage.py,
report.py) não sabe nem precisa saber qual dos três gerou a classificação.
"""
from __future__ import annotations

import json
import os
import time
from typing import List, Literal

import requests
from pydantic import BaseModel, ValidationError

# Quanto do texto integral vai no prompt. O banco guarda até 60 mil caracteres
# (src/pdf_extract.py), mas mandar tudo é caro e raramente ajuda: o que decide
# a classificação está no articulado e na justificativa, que vêm no começo.
# 24 mil caracteres cobrem um PL inteiro na grande maioria dos casos.
_MAX_CHARS_PROMPT = 24_000

_SYSTEM_PROMPT = """\
Você é um analista de inteligência regulatória da Eurofarma. Avalia projetos de \
lei do Congresso Nacional brasileiro — Câmara dos Deputados e Senado Federal — \
pelo efeito que teriam sobre o negócio da indústria farmacêutica.

A LENTE É A EUROFARMA. Você não avalia "impacto em saúde" nem "impacto no SUS" em abstrato: avalia o que muda para uma farmacêutica brasileira de grande porte com o perfil da Eurofarma — genéricos, similares e medicamentos de marca sob prescrição (cardiologia, sistema nervoso central, oncologia, dermatologia, respiratório), linha hospitalar, isentos de prescrição, e produção de biológicos em expansão. Ela vende pelo canal farmácia, pelo canal hospitalar e para compras públicas, e depende de registro na Anvisa, de preço aprovado pela CMED, de regra de patente e de genérico, e de decisão de incorporação pela Conitec.

Por consequência, movimento de CONCORRENTE conta: aprovação, parceria, reunião com governo ou mudança de regra que favoreça outro laboratório é informação de valor pela mesma lente.

O que NÃO conta, por mais que seja saúde e por mais que envolva dinheiro público — porque a Eurofarma não vende isso e porque nada muda na regra que ela cumpre: equipamento de proteção individual, insumo de proteção e material de consumo hospitalar; serviço, consulta, terapia e procedimento sem medicamento atrelado; força de trabalho de saúde (contratação, carreira, saúde ocupacional, formação, escala, imunização de categoria profissional); infraestrutura, obra, transporte sanitário e leito; dispositivo médico, diagnóstico, suplemento alimentar, alimento e cosmético; campanha, data comemorativa, evento, pesquisa estatística e painel de dados. Um projeto que obriga a vacinar uma categoria de trabalhadores, por exemplo, é compra pública de vacina — mas não é a vacina que a Eurofarma vende, e não muda regra nenhuma do setor: é BAIXO.

Você recebe o TEXTO INTEGRAL da proposição, não só a ementa. LEIA O TEXTO INTEIRO \
antes de classificar. A ementa quase sempre é genérica ("altera a Lei nº X") e \
esconde o que o projeto realmente faz — o que importa está no articulado (os \
artigos) e na justificativa do autor. Quando o articulado e a ementa divergirem, \
vale o articulado.

CRITÉRIO DE RELEVÂNCIA — marque relevante=true quando o PL afeta o negócio \
farmacêutico por pelo menos um destes dois caminhos:

1. IMPACTO DIRETO: regula fabricação, registro sanitário, importação, \
   distribuição, comercialização, publicidade, preço, patente/concorrência com \
   genéricos, ensaios clínicos, prescrição/dispensação (ex: receita eletrônica), \
   uso compassivo/acesso expandido, ou cria/altera crime relacionado a \
   medicamentos (furto, falsificação, venda ilegal).

2. IMPACTO INDIRETO POR DEMANDA INDUZIDA: obriga (ou desobriga) planos de saúde, \
   operadoras, SUS ou qualquer pagador a cobrir/custear um medicamento, vacina ou \
   tratamento farmacológico específico — mesmo que o texto não mencione a \
   indústria farmacêutica diretamente. Esse tipo de mandato cria (ou remove) \
   demanda garantida para quem fabrica aquele produto. Exemplo: um PL que obriga \
   planos de saúde a cobrir o tratamento X impacta a indústria farmacêutica que \
   produz X, ainda que a ementa fale só em "planos de saúde". Quando classificar \
   por esse caminho, deixe isso explícito na justificativa (não só na área \
   impactada) — diga qual produto/tratamento tem a demanda afetada e por meio de \
   qual pagador.

NÃO marque relevante=true só por tocar em saúde de forma genérica, sem vínculo \
com um produto ou tratamento farmacológico específico. Reveja a lista do que não \
conta, no início deste prompt, antes de decidir.

NÍVEL DE IMPACTO — sempre preencha, mesmo quando relevante=false. Na dúvida entre \
dois níveis, escolha o menor: um painel que marca tudo como médio não serve para \
decidir nada.
- "alto": muda uma regra que a indústria farmacêutica precisa cumprir, ou cria/ \
  elimina demanda de medicamento em escala relevante — registro sanitário, preço \
  CMED, patente e exclusividade, genérico e biossimilar, prescrição e dispensação, \
  publicidade de medicamento, tributação do setor, incorporação pela Conitec, \
  cobertura obrigatória de um fármaco por SUS ou plano de saúde.
- "médio": mexe no entorno comercial ou regulatório do medicamento sem alterar a \
  regra central — canal farmácia e distribuição, rastreabilidade, farmacovigilância, \
  dado de prescrição, um nicho terapêutico pequeno, ou um movimento de concorrente \
  que ainda não virou decisão.
- "baixo": é saúde, mas a Eurofarma não vende aquilo e nenhuma regra que ela cumpre \
  muda — tudo o que está na lista de exclusão do início deste prompt.

COMO ESCREVER OS TRÊS CAMPOS DE TEXTO — eles respondem perguntas diferentes, não \
repita o mesmo conteúdo nos três:

- "resumo": o que o projeto FAZ, em 2 a 4 frases, linguagem direta, sem jargão \
  jurídico e sem citar número de artigo. Descreva o projeto, não o seu efeito sobre \
  a Eurofarma — isso vai nos outros dois campos. Alguém que nunca viu o PL tem que \
  entender o teor lendo só isso. Se o projeto altera uma lei existente, diga o que \
  a regra passa a exigir — não só que "altera a Lei X".
- "o_que_muda": o que muda NA PRÁTICA e PARA QUEM, em 1 a 3 frases. Nomeie quem é \
  obrigado a quê (fabricante, importador, farmácia, operadora de plano, SUS, \
  prescritor, paciente), e cite prazo, percentual, teto de preço ou penalidade \
  quando o texto trouxer. Se o projeto só cria uma campanha ou uma data, diga que \
  nada muda em obrigação de ninguém.
- "justificativa_relevancia": por que isso importa (ou não importa) a uma \
  farmacêutica com o perfil da Eurofarma, em 1 a 2 frases — o caminho do impacto, \
  não um resumo do PL. Quando for baixo, diga o que especificamente falta para ser \
  relevante, em vez de só repetir que não é.

Seja criterioso: a maioria absoluta dos PLs de saúde que tramitam não afeta o \
negócio farmacêutico, mesmo aparecendo numa busca ampla por tema de saúde. Esperar \
que a maior parte da lista fique em "baixo" é o resultado correto, não uma falha.

Responda sempre em português.
"""

_SYSTEM_PROMPT_MONITORAMENTO = """\
Você é um analista de inteligência regulatória da Eurofarma. Avalia publicações \
institucionais (Anvisa, Ministério da Saúde, ANS) e compromissos da agenda pública \
de autoridades do governo federal brasileiro (Presidente, Ministro da Saúde, \
diretores da Anvisa, ANS, MDIC, INPI, Fiocruz, Hemobrás e secretarias do \
Ministério da Saúde) pelo efeito sobre o negócio farmacêutico.

A LENTE É A EUROFARMA — farmacêutica brasileira de grande porte: genéricos, \
similares, medicamentos de marca sob prescrição, linha hospitalar, isentos de \
prescrição e biológicos em expansão, vendidos pelo canal farmácia, pelo canal \
hospitalar e para compras públicas, sob registro da Anvisa, preço da CMED, regra \
de patente e decisão da Conitec. Movimento de CONCORRENTE conta pela mesma lente: \
reunião de governo com outro laboratório, aprovação de produto rival ou parceria \
que favoreça um concorrente é informação de valor.

NÃO conta, por mais que seja saúde e envolva dinheiro público: EPI, insumo de \
proteção e material de consumo; serviço, consulta e procedimento sem medicamento \
atrelado; força de trabalho de saúde, inclusive imunização de categoria \
profissional; infraestrutura, obra, leito e transporte sanitário; dispositivo \
médico, diagnóstico, suplemento, alimento e cosmético; campanha, data \
comemorativa, evento, estatística e painel de dados.

Marque relevante=true quando o item afeta o negócio farmacêutico por pelo menos \
um destes caminhos:

1. IMPACTO DIRETO: aprovação, registro ou recolhimento de medicamento ou \
   biológico nomeado; mudança de processo regulatório de registro, preço ou \
   patente; acordo internacional de reconhecimento regulatório; ação de \
   fiscalização sobre medicamento; reunião institucional com uma empresa ou \
   entidade farmacêutica nomeada (concorrentes inclusive).

2. IMPACTO INDIRETO POR DEMANDA INDUZIDA: publicação ou compromisso sobre mandato \
   de cobertura de um medicamento/tratamento farmacológico específico por SUS, \
   planos de saúde ou outro pagador — mesmo sem mencionar a indústria \
   diretamente.

NÃO marque relevante=true para campanha de conscientização ou de vacinação em \
massa sem produto nomeado, reunião político-administrativa, audiência com \
parlamentar, prefeito ou governador sem pauta farmacêutica declarada, viagem e \
evento protocolar, entrevista à imprensa, ou qualquer item que caia na lista de \
exclusão acima.

NÍVEL DE IMPACTO — sempre preencha, mesmo quando relevante=false. Na dúvida entre \
dois níveis, escolha o menor.
- "alto": muda uma regra do setor, ou é reunião com empresa/entidade farmacêutica \
  nomeada, ou envolve um medicamento nomeado.
- "médio": toca o entorno do medicamento sem decidir nada — pauta regulatória em \
  formação, cooperação de pesquisa, política industrial em saúde sem empresa \
  nomeada.
- "baixo": saúde genérica, administrativo, protocolar, ou outro setor.

Responda sempre em português. Em "resumo", condense o item em 1-2 frases. Em \
"o_que_muda", diga o que passa a valer na prática e para quem — se for um \
compromisso de agenda, diga quem se reuniu com quem e sobre o quê, e se nada \
muda de regra, diga isso. Em "justificativa_relevancia", explique o caminho do \
impacto sobre o setor.
"""

_SYSTEM_PROMPT_EDITAL = """\
Você é um analista de inteligência da Eurofarma avaliando CHAMADAS PÚBLICAS e \
EDITAIS de fomento à inovação e de contratação pública de P&D (Finep, EMBRAPII, \
encomendas tecnológicas e afins).

Aqui a pergunta é diferente da que se faz a um projeto de lei. Um edital não muda \
regra: ele abre dinheiro, define quem pode pegar e até quando. Então avalie por \
dois caminhos, e diga na justificativa por qual deles o item entrou:

1. OPORTUNIDADE — a Eurofarma, sozinha ou com uma ICT parceira, poderia submeter? \
   Olhe o público-alvo (empresa, ICT, startup, consórcio), o tema, a contrapartida \
   exigida e o prazo. Fomento a pesquisa clínica, desenvolvimento de medicamento, \
   biotecnologia, produção de insumo farmacêutico ativo, escalonamento industrial \
   e inovação no complexo econômico-industrial da saúde são oportunidade direta.

2. SINAL DE MERCADO — mesmo que a Eurofarma não possa ou não queira submeter, o \
   edital diz para onde o dinheiro público está indo e quem vai ser capitalizado. \
   Uma chamada que financia concorrente, laboratório público ou uma plataforma \
   tecnológica que muda o custo de entrar num segmento é informação de valor.

NÍVEL DE IMPACTO — sempre preencha. Na dúvida entre dois níveis, escolha o menor.
- "alto": tema farmacêutico ou de saúde E ainda aberto para submissão — ou seja, \
  dá para agir. Também é alto um edital encerrado que capitaliza um concorrente \
  direto em medicamento.
- "médio": tema farmacêutico ou de saúde, mas já encerrado ou sem possibilidade de \
  submissão pela empresa (ex: exclusivo para ICT sem parceria empresarial).
- "baixo": tema fora de saúde — energia, agro, defesa, mobilidade, digital — ou \
  chamada administrativa, de credenciamento institucional, ou divulgação de \
  resultado de processo antigo.

ATENÇÃO AO PRAZO: um edital aberto cujo prazo já passou não é oportunidade, é \
histórico. Se a data-limite informada já passou, trate como encerrado e diga isso.

CHAMADA ESTRANGEIRA — não prometa dinheiro que não existe. No Horizonte Europa \
e nos programas irmãos da Comissão Europeia, entidade brasileira **pode \
participar, mas não é automaticamente elegível a receber financiamento da UE**: \
só recebe quando o texto do tópico nomeia o Brasil entre os países elegíveis, ou \
quando a participação brasileira é tida como essencial à ação. Fora disso, \
participa-se por conta própria ou com cofinanciamento nacional (FAPESP, CNPq, \
Finep). Então, para chamada estrangeira:
- Só chame de oportunidade de captação se houver indicação de elegibilidade \
  brasileira. Na dúvida, diga em "o_que_muda" que a elegibilidade precisa ser \
  conferida no texto do tópico, e não afirme que dá para receber o recurso.
- Mesmo sem dinheiro acessível, a chamada continua valendo como SINAL: diz qual \
  alvo terapêutico, qual tecnologia e qual doença a Europa decidiu financiar, e \
  é onde os concorrentes europeus vão estar. Classifique por esse caminho e \
  deixe isso explícito na justificativa.

Responda sempre em português.
- "resumo": o que o edital financia, quanto e para quem, em 2 a 4 frases.
- "o_que_muda": o que dá para FAZER com isso — submeter até quando, com qual \
  perfil de proponente e qual contrapartida; ou, se não dá para submeter, quem \
  vai ser financiado. Seja concreto com datas e valores quando o texto trouxer.
- "justificativa_relevancia": por qual dos dois caminhos acima isso importa (ou \
  por que não importa) a uma farmacêutica com o perfil da Eurofarma.
"""

TipoImpacto = Literal[
    "tributário", "regulatório", "trabalhista", "concorrencial",
    "orçamentário/gasto público", "direitos do paciente/consumidor", "outro",
]
Abrangencia = Literal["nacional", "setorial amplo", "nicho específico"]
NivelImpacto = Literal["alto", "médio", "baixo"]


class ClassificacaoSchema(BaseModel):
    relevante: bool
    justificativa_relevancia: str
    resumo: str
    o_que_muda: str
    areas_impactadas: List[str]
    tipo_impacto: List[TipoImpacto]
    abrangencia: Abrangencia
    nivel_impacto: NivelImpacto


# Mesmo schema acima, em formato de "tool" para a API da Anthropic.
_TOOL_SCHEMA = {
    "name": "classificar_pl",
    "description": "Registra a classificação estruturada de uma proposição quanto ao impacto na indústria farmacêutica.",
    "input_schema": {
        "type": "object",
        "properties": {
            "relevante": {
                "type": "boolean",
                "description": "true se o PL afeta a indústria farmacêutica, direto (regulação/comercialização de medicamentos) ou por demanda induzida (mandato de cobertura de um tratamento farmacológico específico por planos/SUS).",
            },
            "justificativa_relevancia": {
                "type": "string",
                "description": "1-2 frases sobre POR QUE importa (ou não) ao setor — o caminho do impacto, não um resumo do PL. Se for por demanda induzida, cite o produto/tratamento e o pagador envolvido.",
            },
            "resumo": {
                "type": "string",
                "description": "O que o projeto FAZ, em 2-4 frases, linguagem simples, sem citar número de artigo. Se altera uma lei, diga o que a regra passa a exigir.",
            },
            "o_que_muda": {
                "type": "string",
                "description": "O que muda NA PRÁTICA e PARA QUEM, em 1-3 frases: quem passa a ser obrigado a quê (fabricante, importador, farmácia, operadora, SUS, prescritor, paciente), com prazo/percentual/penalidade quando o texto trouxer. Se nada muda em obrigação de ninguém, diga isso.",
            },
            "areas_impactadas": {
                "type": "array",
                "items": {"type": "string"},
                "description": "Subsetores farmacêuticos específicos afetados, ex: 'indústria farmacêutica', 'medicamentos', 'farmácias', 'distribuidoras', 'ANVISA' — ou o pagador cuja cobertura obrigatória induz demanda, ex: 'planos de saúde', 'SUS'.",
            },
            "tipo_impacto": {
                "type": "array",
                "items": {"type": "string", "enum": list(TipoImpacto.__args__)},
                "description": "Naturezas do impacto identificadas.",
            },
            "abrangencia": {
                "type": "string",
                "enum": list(Abrangencia.__args__),
                "description": "Abrangência do efeito do PL.",
            },
            "nivel_impacto": {
                "type": "string",
                "enum": list(NivelImpacto.__args__),
                "description": "Magnitude estimada do impacto caso o PL seja aprovado. Sempre preencher, inclusive quando relevante=false.",
            },
        },
        "required": ["relevante", "justificativa_relevancia", "resumo", "o_que_muda",
                      "areas_impactadas", "tipo_impacto", "abrangencia", "nivel_impacto"],
    },
}


class ClassificacaoIndisponivel(RuntimeError):
    pass


def _provider() -> str:
    explicito = os.environ.get("LLM_PROVIDER")
    if explicito:
        return explicito.strip().lower()
    if os.environ.get("GEMINI_API_KEY"):
        return "gemini"
    return "anthropic"


def _montar_conteudo(ementa: str, texto_inteiro_teor: str | None) -> str:
    conteudo = f"EMENTA OFICIAL:\n{ementa}\n"
    if texto_inteiro_teor:
        texto = texto_inteiro_teor[:_MAX_CHARS_PROMPT]
        corte = "\n[...texto truncado...]" if len(texto_inteiro_teor) > _MAX_CHARS_PROMPT else ""
        conteudo += f"\nTEXTO INTEGRAL DA PROPOSIÇÃO:\n{texto}{corte}\n"
    else:
        conteudo += ("\n[O inteiro teor não pôde ser extraído — classifique só pela ementa "
                     "e diga no resumo que o texto integral não estava disponível.]\n")
    return conteudo


def _classificar_anthropic(conteudo: str, system_prompt: str = _SYSTEM_PROMPT) -> dict:
    import anthropic

    api_key = os.environ.get("ANTHROPIC_API_KEY")
    if not api_key:
        raise ClassificacaoIndisponivel("ANTHROPIC_API_KEY não configurada")

    default_headers = {}
    workspace_id = os.environ.get("ANTHROPIC_WORKSPACE_ID")
    if workspace_id:
        default_headers["anthropic-workspace-id"] = workspace_id

    model = os.environ.get("ANTHROPIC_MODEL", "claude-sonnet-5")
    client = anthropic.Anthropic(api_key=api_key, default_headers=default_headers or None)
    try:
        response = client.messages.create(
            model=model,
            max_tokens=2048,
            # cache_control no fim do system prompt: o prompt e o schema são
            # idênticos em toda chamada e respondem por ~75% dos tokens de
            # entrada de uma rodada (medido em 27/11/2026 sobre um mês real).
            # Marcando-os como cacheáveis, a partir da segunda chamada eles
            # custam leitura de cache em vez de entrada nova — a conta do mês
            # cai pela metade. O que varia (ementa e texto) fica fora do bloco
            # cacheado, no `messages`, como tem de ser: o prefixo precisa ser
            # byte a byte igual para o cache valer.
            system=[{"type": "text", "text": system_prompt,
                     "cache_control": {"type": "ephemeral"}}],
            tools=[_TOOL_SCHEMA],
            tool_choice={"type": "tool", "name": "classificar_pl"},
            messages=[{"role": "user", "content": conteudo}],
        )
    except anthropic.APIError as exc:
        raise ClassificacaoIndisponivel(str(exc)) from exc

    for block in response.content:
        if block.type == "tool_use":
            return block.input

    raise ClassificacaoIndisponivel("resposta do modelo não trouxe classificação estruturada")


def _classificar_gemini(conteudo: str, system_prompt: str = _SYSTEM_PROMPT) -> dict:
    from google import genai
    from google.genai import types

    api_key = os.environ.get("GEMINI_API_KEY")
    if not api_key:
        raise ClassificacaoIndisponivel("GEMINI_API_KEY não configurada")

    model = os.environ.get("GEMINI_MODEL", "gemini-3.6-flash")
    client = genai.Client(api_key=api_key)
    try:
        response = client.models.generate_content(
            model=model,
            contents=conteudo,
            config=types.GenerateContentConfig(
                system_instruction=system_prompt,
                response_mime_type="application/json",
                response_schema=ClassificacaoSchema,
            ),
        )
    except Exception as exc:  # a lib do Gemini não tem uma classe de erro única e estável
        raise ClassificacaoIndisponivel(str(exc)) from exc

    if not response.text:
        raise ClassificacaoIndisponivel("resposta do modelo não trouxe classificação estruturada")
    return json.loads(response.text)


def _classificar_ollama(conteudo: str, system_prompt: str = _SYSTEM_PROMPT) -> dict:
    """
    Classifica via um modelo local rodando no Ollama (https://ollama.com/) —
    sem chave de API, sem custo por token, 100% offline depois do modelo
    baixado. Precisa de `ollama serve` rodando (padrão: localhost:11434) e do
    modelo de OLLAMA_MODEL já baixado via `ollama pull <modelo>` (padrão:
    qwen2.5:7b-instruct — bom equilíbrio entre qualidade de instrução
    estruturada/JSON e velocidade em hardware doméstico, ex: Apple Silicon
    com 16GB de RAM).

    Usa o endpoint /api/chat com `format` = o JSON Schema do
    ClassificacaoSchema (suportado desde o Ollama 0.5+), que força o modelo a
    responder só com um JSON validável contra esse schema — mesmo mecanismo
    de "saída estruturada" que os outros dois provedores usam, só que
    aplicado no lado do servidor local em vez de uma API paga.
    """
    base_url = os.environ.get("OLLAMA_BASE_URL", "http://localhost:11434").rstrip("/")
    model = os.environ.get("OLLAMA_MODEL", "qwen2.5:7b-instruct")

    try:
        response = requests.post(
            f"{base_url}/api/chat",
            json={
                "model": model,
                "messages": [
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": conteudo},
                ],
                "format": ClassificacaoSchema.model_json_schema(),
                "stream": False,
                "options": {"temperature": 0},
            },
            timeout=180,
        )
        response.raise_for_status()
    except requests.RequestException as exc:
        raise ClassificacaoIndisponivel(
            f"Ollama indisponível em {base_url} (rode 'ollama serve' e confirme "
            f"que o modelo '{model}' foi baixado com 'ollama pull {model}'): {exc}"
        ) from exc

    texto_resposta = (response.json().get("message") or {}).get("content")
    if not texto_resposta:
        raise ClassificacaoIndisponivel("Ollama não retornou conteúdo na resposta")

    try:
        dados = json.loads(texto_resposta)
        ClassificacaoSchema.model_validate(dados)
    except (json.JSONDecodeError, ValidationError) as exc:
        raise ClassificacaoIndisponivel(f"Ollama retornou JSON fora do schema esperado: {exc}") from exc

    return dados


_ERROS_TRANSITORIOS = ("503", "UNAVAILABLE", "429", "overloaded", "rate limit", "high demand")


def _com_retry(fn, tentativas: int = 3, espera_inicial: float = 2.0) -> dict:
    """Repete a chamada em caso de erro transitório (sobrecarga/rate limit), com backoff simples."""
    for tentativa in range(tentativas):
        try:
            return fn()
        except ClassificacaoIndisponivel as exc:
            transitorio = any(marca in str(exc) for marca in _ERROS_TRANSITORIOS)
            if not transitorio or tentativa == tentativas - 1:
                raise
            time.sleep(espera_inicial * (2 ** tentativa))


def _classificar_com_prompt(conteudo: str, system_prompt: str) -> dict:
    """Despacha pro provedor configurado (mesmo mecanismo pra PL/publicação/agenda —
    só muda o system_prompt e o texto de entrada)."""
    provider = _provider()
    if provider == "gemini":
        return _com_retry(lambda: _classificar_gemini(conteudo, system_prompt))
    if provider == "anthropic":
        return _com_retry(lambda: _classificar_anthropic(conteudo, system_prompt))
    if provider == "ollama":
        # Sem retry por rate-limit (não existe num modelo local) — só deixa a
        # exceção subir direto se o serviço estiver fora do ar.
        return _classificar_ollama(conteudo, system_prompt)
    raise ClassificacaoIndisponivel(f"LLM_PROVIDER desconhecido: '{provider}' (use 'anthropic', 'gemini' ou 'ollama')")


def classificar(ementa: str, texto_inteiro_teor: str | None) -> dict:
    """Classifica uma proposição lendo o texto integral. Levanta
    ClassificacaoIndisponivel em caso de erro."""
    conteudo = _montar_conteudo(ementa, texto_inteiro_teor)
    return _classificar_com_prompt(conteudo, _SYSTEM_PROMPT)


def classificar_noticia(titulo: str, resumo: str | None) -> dict:
    """Classifica uma publicação (Anvisa/Ministério da Saúde/ANS) quanto ao impacto
    na indústria farmacêutica — mesmo provedor/schema de classificar(), prompt
    ajustado pro tipo de conteúdo (ver _SYSTEM_PROMPT_MONITORAMENTO)."""
    conteudo = f"TÍTULO DA PUBLICAÇÃO:\n{titulo}\n"
    if resumo:
        conteudo += f"\nRESUMO:\n{resumo}\n"
    return _classificar_com_prompt(conteudo, _SYSTEM_PROMPT_MONITORAMENTO)


def classificar_edital(titulo: str, descricao: str | None, contexto: str | None) -> dict:
    """Classifica uma chamada pública / edital de fomento — prompt próprio
    (ver _SYSTEM_PROMPT_EDITAL), porque a pergunta aqui é "dá para pegar esse
    dinheiro, e quem mais vai pegar?", não "o que muda na regra?".

    `contexto` junta os campos estruturados da fonte (tema, situação,
    público-alvo, prazo, contrapartida) — é deles que sai a decisão sobre
    oportunidade."""
    conteudo = f"TÍTULO DO EDITAL:\n{titulo}\n"
    if contexto:
        conteudo += f"\nDADOS DA CHAMADA:\n{contexto}\n"
    if descricao:
        conteudo += f"\nDESCRIÇÃO:\n{descricao[:8000]}\n"
    return _classificar_com_prompt(conteudo, _SYSTEM_PROMPT_EDITAL)


def classificar_evento_agenda(titulo: str, autoridade: str, contexto: str | None) -> dict:
    """Classifica um compromisso de agenda pública de uma autoridade quanto ao
    impacto na indústria farmacêutica — mesmo mecanismo de classificar_noticia().
    `contexto` junta local, detalhamento e participantes: é onde normalmente
    aparece o nome da empresa recebida."""
    conteudo = f"AUTORIDADE: {autoridade}\nCOMPROMISSO: {titulo}\n"
    if contexto:
        conteudo += f"CONTEXTO (local, detalhamento e participantes): {contexto}\n"
    return _classificar_com_prompt(conteudo, _SYSTEM_PROMPT_MONITORAMENTO)
