"""
Cliente para as chamadas públicas da Finep (Financiadora de Estudos e
Projetos), a agência federal de fomento à inovação.

O site da Finep é um Liferay e a página de oportunidades é um widget que
busca os dados de um endpoint Liferay Objects em JSON — descoberto em
27/11/2026 observando as requisições da página
www.finep.gov.br/chamadas-publicas/chamadaspublicas. Não é scraping: é a
mesma API que o site consome, pública e sem autenticação (a página dispara
POSTs em /o/oauth2/token, mas o endpoint responde 200 sem token).

    GET /o/c/chamadapublicas?sort=dataDePublicacao:desc&page=N&pageSize=250

Devolve ~480 chamadas, o acervo inteiro, com campos estruturados que
interessam: título, descrição em texto puro, tema principal (a Finep
classifica "Saúde e Ciências da Vida"), situação (Aberta/Encerrada),
público-alvo, tipo de oportunidade, data de publicação e — o campo que mais
importa num edital — `prazoProposto`, o limite de submissão.

Diferente das outras fontes do Radar, aqui o acervo é pequeno e vem inteiro
numa consulta: não há filtro por data no endpoint. Então listar_novas()
baixa tudo e filtra localmente por data de publicação.
"""
from __future__ import annotations

import datetime as dt
import re

import requests

BASE_URL = "https://www.finep.gov.br/o/c/chamadapublicas"
_PAGINA = "https://www.finep.gov.br/chamadas-publicas/chamadaspublicas"
_TIMEOUT = 45
_PAGE_SIZE = 250
_MAX_PAGINAS = 10  # trava de segurança: hoje são 2 páginas


def _texto(valor) -> str:
    """Campos de lista controlada vêm como {'key': ..., 'name': ...}."""
    if isinstance(valor, dict):
        return (valor.get("name") or "").strip()
    if isinstance(valor, list):
        return "; ".join(filter(None, (_texto(v) for v in valor)))
    return (valor or "").strip() if isinstance(valor, str) else ""


def _limpar_html(s: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", s or "")).strip()


def _data(iso: str | None) -> str | None:
    return iso[:10] if iso else None


def listar_todas() -> list[dict]:
    """Baixa o acervo inteiro de chamadas da Finep."""
    itens: list[dict] = []
    for pagina in range(1, _MAX_PAGINAS + 1):
        resp = requests.get(
            BASE_URL,
            params={"sort": "dataDePublicacao:desc", "page": pagina, "pageSize": _PAGE_SIZE},
            headers={"Accept": "application/json", "User-Agent": "Mozilla/5.0"},
            timeout=_TIMEOUT,
        )
        resp.raise_for_status()
        corpo = resp.json()
        lote = corpo.get("items") or []
        itens.extend(lote)
        if pagina >= (corpo.get("lastPage") or 1) or not lote:
            break
    return itens


def listar_novas(dias: int) -> list[dict]:
    """Chamadas publicadas nos últimos `dias` dias, no formato de registro do
    storage (ver src/storage.py, tabela `editais`).

    Chamada **encerrada** publicada dentro da janela ainda entra: um edital
    que fechou é informação de mercado (quem foi chamado, para quê, com que
    verba), mesmo não sendo mais oportunidade de submissão. Quem decide o que
    fazer com isso é a leitura, não a coleta.
    """
    corte = (dt.date.today() - dt.timedelta(days=dias)).isoformat()

    registros = []
    for it in listar_todas():
        publicacao = _data(it.get("dataDePublicacao"))
        if not publicacao or publicacao < corte:
            continue
        ident = it.get("id")
        registros.append({
            "fonte": "finep",
            "id_externo": str(ident),
            "titulo": (it.get("titulo") or "").strip(),
            "descricao": _limpar_html(it.get("descricaoRawText") or it.get("descricao") or ""),
            "tema": _texto(it.get("temaPrincipal")),
            "situacao": _texto(it.get("situacao")),
            "publico_alvo": _texto(it.get("publicoAlvo")),
            "tipo_oportunidade": _texto(it.get("tipoDeOportunidade")),
            "contrapartida": _texto(it.get("contrapartida")),
            "data_publicacao": publicacao,
            "prazo": _data(it.get("prazoProposto")),
            "vigencia_inicio": _data(it.get("vigenciaInicio")),
            "vigencia_fim": _data(it.get("vigenciaFim")),
            # O widget não expõe uma URL por chamada; a página de oportunidades
            # é o ponto de entrada público.
            "url_origem": _PAGINA,
        })
    return registros
