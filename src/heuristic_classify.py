"""
Classificação heurística (sem IA) por palavras-chave.

Serve como camada sempre disponível e 100% gratuita: roda mesmo sem nenhuma
chave de API configurada, e também como fallback quando a IA falha (rate
limit, sem crédito, fora do ar). É deliberadamente mais grosseira que a
classificação por IA — não entende contexto, só detecta a presença de termos
no texto — então tende a super-detectar relevância. Serve para nunca deixar o
painel vazio, não para substituir de vez a IA.
"""
from __future__ import annotations

import re

# padrão (regex, case-insensitive) -> área impactada
_AREAS = {
    r"farmac[êe]utic": "Indústria farmacêutica",
    r"medicamento": "Medicamentos",
    r"\bANVISA\b": "ANVISA / regulação sanitária",
    r"\bANS\b": "ANS / planos de saúde",
    r"plano(s)? de sa[úu]de": "Planos de saúde",
    r"operadora(s)? de sa[úu]de": "Operadoras de saúde",
    r"hospital": "Hospitais",
    r"\bSUS\b|sistema [úu]nico de sa[úu]de": "SUS / saúde pública",
    r"farm[áa]cia|drogaria": "Farmácias",
    r"vacina": "Imunização",
    r"insumo(s)? (hospitalar|m[ée]dico|farmac[êe]utico)": "Insumos de saúde",
    r"profissional(is)? de sa[úu]de|\bm[ée]dico(s)?\b|enfermeir": "Profissionais de saúde",
    r"\bpaciente": "Direitos do paciente",
    r"dispositivo(s)? m[ée]dico": "Dispositivos médicos",
    r"telemedicina|telessa[úu]de": "Telemedicina",
}

# padrão -> tipo de impacto (mesmos rótulos usados pela classificação por IA)
_TIPO_IMPACTO = {
    r"tribut|imposto|isen[çc][ãa]o fiscal": "tributário",
    r"regulament|registro sanit[áa]rio|\bANVISA\b": "regulatório",
    r"trabalh|jornada|empregad": "trabalhista",
    r"concorr[êe]nc|mercado|monop[óo]lio": "concorrencial",
    r"or[çc]ament|gasto p[úu]blico|\bSUS\b": "orçamentário/gasto público",
    r"\bpaciente|consumidor|direito": "direitos do paciente/consumidor",
}

# Empresas e entidades do setor farmacêutico citadas nominalmente.
#
# Serve principalmente à agenda das autoridades (src/eagendas_client.py), onde
# o compromisso costuma ser só o nome de quem foi recebido — "Presidente da
# Pfizer Brasil", "Reunião com a Blau Farmacêutica". Nesses casos os termos
# genéricos acima não pegam nada, mas o encontro é exatamente o sinal que
# interessa: quem está conversando com o governo sobre o quê. Encontrar um
# nome daqui basta para marcar alto impacto.
_ENTIDADES_FARMA = (
    r"eurofarma|\bEMS\b|novamed|hypera|neo ?qu[íi]mica|ach[ée]\b|cristália|cristalia|"
    r"libbs|blau|uni[ãa]o qu[íi]mica|prati[- ]?donaduzzi|biolab|apsen|mantecorp|"
    r"cimed|medley|\bgerm[ée]d\b|legrand|zodiac|farmoqu[íi]mica|\bsupera\b|vitamedic|"
    r"ourofino|teuto|nova ?qu[íi]mica|hal[ée]x|bergamo|"
    r"pfizer|novartis|sandoz|roche|astrazeneca|astra ?zeneca|novo ?nordisk|"
    r"sanofi|\bgsk\b|glaxo|johnson|janssen|\bmsd\b|merck|abbott|abbvie|bayer|"
    r"takeda|amgen|biogen|\blilly\b|boehringer|servier|\bteva\b|dr\.? ?reddy|"
    r"zydus|viatris|organon|moderna|biontech|astellas|daiichi|\bucb\b|alexion|"
    r"cellera|\bcsl\b|behring|fresenius|bionovis|\bbiomm\b|orygen|"
    r"wockhardt|bahiafarma|samsung bioepis|biocon|\bibmp\b|aspen|"
    r"abifina|febrafar|"
    r"hemobr[áa]s|butantan|bio-?manguinhos|farmanguinhos|fiocruz|"
    r"interfarma|sindusfarma|alanac|pr[óo] ?gen[ée]ricos|abrafarma|abiquifi|"
    r"abimip|grupo farmabrasil|farmabrasil|abradimex|abcfarma"
)


def classificar(ementa: str, texto_inteiro_teor: str | None) -> dict:
    """Classificação por palavras-chave. Determinística, gratuita, nunca levanta erro."""
    base = f"{ementa or ''}\n{texto_inteiro_teor or ''}"

    areas = sorted({rotulo for padrao, rotulo in _AREAS.items() if re.search(padrao, base, re.IGNORECASE)})
    tipos = sorted({rotulo for padrao, rotulo in _TIPO_IMPACTO.items() if re.search(padrao, base, re.IGNORECASE)})

    entidade = re.search(_ENTIDADES_FARMA, base, re.IGNORECASE)
    if entidade and "Indústria farmacêutica" not in areas:
        areas.append("Indústria farmacêutica")
        areas.sort()

    relevante = len(areas) > 0
    if entidade or len(areas) >= 3:
        nivel = "alto"
    elif len(areas) == 2:
        nivel = "médio"
    else:
        nivel = "baixo"

    if entidade:
        justificativa = (
            f'Cita "{entidade.group(0)}", empresa ou entidade do setor farmacêutico '
            f"(detectado por palavra-chave, sem IA)."
        )
    elif relevante:
        justificativa = f"{len(areas)} termo(s) de saúde/farma detectado(s) por palavra-chave (sem IA)."
    else:
        justificativa = "Nenhum termo de saúde/farma detectado por palavra-chave (sem IA)."

    return {
        "relevante": relevante,
        "justificativa_relevancia": justificativa,
        # Sem IA não há como resumir nem dizer o que muda com confiança — o
        # painel cai de volta para a ementa e para o título oficial.
        "resumo": None,
        "o_que_muda": None,
        "areas_impactadas": areas,
        "tipo_impacto": tipos or ["outro"],
        "abrangencia": "setorial amplo" if len(areas) >= 3 else "nicho específico",
        "nivel_impacto": nivel,
    }
