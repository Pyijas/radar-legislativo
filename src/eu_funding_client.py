"""
Cliente para o Funding & Tenders Portal da Comissão Europeia — as chamadas
do Horizonte Europa e programas irmãos (IHI, EDCTP3, EU4Health, Digital).

O portal consome uma API de busca pública, sem cadastro, que responde com a
chave genérica `SEDIA`:

    POST https://api.tech.ec.europa.eu/search-api/prod/rest/search
         ?apiKey=SEDIA&text=<termos>&pageSize=N&pageNumber=N

Descoberto em 04/12/2026. **Pegadinha**: `query` e `languages` têm de ir como
*partes de arquivo* do multipart, com content-type application/json. Mandados
como campos de texto comuns, a API devolve 500 com "An internal error
occurred" — e nada indica que o problema é o formato.

POR QUE ISTO ESTÁ AQUI, E O QUE NÃO PROMETER
--------------------------------------------
O Brasil é país terceiro no Horizonte Europa: entidades brasileiras **podem
participar**, mas **não são automaticamente elegíveis a receber dinheiro da
UE**. O financiamento só vem quando o texto da chamada nomeia o Brasil entre
os países elegíveis, ou quando a participação brasileira é considerada
essencial para a ação. Fora disso, participa-se por conta própria — com
cofinanciamento de FAPESP, CNPq ou do próprio caixa.

Por isso a leitura destas chamadas (ver _SYSTEM_PROMPT_EDITAL em
src/classify.py) tem de olhar a condição de elegibilidade do tópico antes de
chamar qualquer coisa de oportunidade. Uma chamada do Horizonte Europa vale
sempre como sinal de para onde a pesquisa farmacêutica europeia está indo;
vale como dinheiro acessível só às vezes.

STATUS NÃO É CONFIÁVEL
----------------------
O campo `status` do portal marca como "Open" (31094502) tópicos cujo prazo
passou em 2023. Mesma doença da Finep. Então quem decide se a chamada está
aberta aqui é a data: `prazo >= hoje`, calculado localmente.
"""
from __future__ import annotations

import datetime as dt
import html
import json
import re

import requests

BASE_URL = "https://api.tech.ec.europa.eu/search-api/prod/rest/search"
_PORTAL = "https://ec.europa.eu/info/funding-tenders/opportunities/portal/screen/opportunities/topic-details/"
_TIMEOUT = 90
_PAGE_SIZE = 100
_MAX_PAGINAS = 6

# "1" = tópicos de chamada (calls for proposals); exclui licitação e prêmio.
_TIPO_TOPICO = "1"
# 31094501 = previsto, 31094502 = aberto. Fechado (31094503) não entra.
_STATUS = ["31094501", "31094502"]

# Termos de busca. Amplos de propósito: o corte fino é a leitura, não a consulta.
_TERMOS = ("health OR pharmaceutical OR medicine OR medicinal OR vaccine OR "
           "clinical OR biotechnology OR biologics OR drug")

# Programas monitorados. Esta é uma decisão de ESCOPO DE FONTE, não um filtro
# de conteúdo: equivale a acompanhar a Anvisa e não o IBAMA. Sem ela, a busca
# por "health" traz 165 tópicos abertos, dos quais a maioria é biodiversidade,
# esporte e mobilidade acadêmica — ruído que não vem do setor.
#
#   HLTH    Cluster 1 Saúde do Horizonte Europa
#   IHI     Innovative Health Initiative (parceria público-privada com a EFPIA)
#   EDCTP   Global Health EDCTP3 — doenças negligenciadas, inclui ensaio clínico
#   EU4H    Programa EU4Health
#   SANTE   DG Saúde
#   CANCER  Missão Câncer
_PROGRAMAS_SAUDE = re.compile(r"HLTH|\bIHI\b|EDCTP|EU4H|SANTE|CANCER", re.I)


def _campo(md: dict, chave: str) -> str:
    valor = md.get(chave)
    if isinstance(valor, list):
        valor = valor[0] if valor else ""
    return (valor or "").strip() if isinstance(valor, str) else ""


def _limpar(texto: str) -> str:
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", texto or ""))).strip()


def _data(iso: str | None) -> str | None:
    return iso[:10] if iso else None


def _buscar_pagina(pagina: int) -> dict:
    consulta = {"bool": {"must": [{"terms": {"type": [_TIPO_TOPICO]}},
                                   {"terms": {"status": _STATUS}}]}}
    resp = requests.post(
        BASE_URL,
        params={"apiKey": "SEDIA", "text": _TERMOS,
                "pageSize": _PAGE_SIZE, "pageNumber": pagina},
        # as duas partes precisam ser arquivos com content-type JSON — ver docstring
        files={
            "query": ("query.json", json.dumps(consulta).encode(), "application/json"),
            "languages": ("languages.json", json.dumps(["en"]).encode(), "application/json"),
        },
        timeout=_TIMEOUT,
    )
    resp.raise_for_status()
    return resp.json()


def listar_novas(dias: int) -> list[dict]:
    """Chamadas do portal europeu com prazo ainda no futuro, no formato de
    registro do storage (ver src/storage.py, tabela `editais`).

    `dias` é ignorado: o portal não tem data de publicação confiável para
    janelar, e o acervo aberto é pequeno. Quem decide o que é novo é o dedupe
    por chave — mesma solução adotada no cliente da EMBRAPII.
    """
    hoje = dt.date.today().isoformat()

    registros: list[dict] = []
    vistos: set[str] = set()
    for pagina in range(1, _MAX_PAGINAS + 1):
        try:
            corpo = _buscar_pagina(pagina)
        except requests.RequestException:
            break
        resultados = corpo.get("results") or []
        if not resultados:
            break

        for r in resultados:
            md = r.get("metadata") or {}
            prazo = _data(_campo(md, "deadlineDate"))
            # o status do portal mente; a data, não
            if not prazo or prazo < hoje:
                continue

            ident = _campo(md, "identifier") or _campo(md, "ccm2Id")
            if not ident or ident in vistos:
                continue

            chamada = _campo(md, "callIdentifier")
            if not _PROGRAMAS_SAUDE.search(f"{chamada} {ident}"):
                continue
            vistos.add(ident)

            acao = md.get("typesOfAction")
            acao = acao[0] if isinstance(acao, list) and acao else ""

            registros.append({
                "fonte": "eu",
                "id_externo": ident,
                "titulo": _limpar(_campo(md, "title")),
                "descricao": _limpar(_campo(md, "descriptionByte"))[:4000],
                "tema": _limpar(_campo(md, "callTitle"))[:200],
                "situacao": "Aberta",
                # público-alvo real do portal é "consórcio"; o que varia é o
                # tipo de ação, que define o que se financia e em que arranjo
                "publico_alvo": _limpar(str(acao))[:120],
                "tipo_oportunidade": _campo(md, "callIdentifier")[:120],
                "contrapartida": "",
                "data_publicacao": _data(_campo(md, "startDate")),
                "prazo": prazo,
                "vigencia_inicio": _data(_campo(md, "startDate")),
                "vigencia_fim": None,
                "url_origem": _campo(md, "url") or (_PORTAL + ident),
            })

        if pagina * _PAGE_SIZE >= (corpo.get("totalResults") or 0):
            break

    return registros
