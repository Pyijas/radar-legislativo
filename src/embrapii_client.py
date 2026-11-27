"""
Cliente para as chamadas públicas da EMBRAPII (Empresa Brasileira de
Pesquisa e Inovação Industrial).

A EMBRAPII é um WordPress, mas as chamadas vivem num custom post type que
**não** está exposto na REST API (`/wp-json/wp/v2/types` não lista
`chamadas_publicas`), e a página de arquivo `/chamadas-publicas/` renderiza
a lista por JavaScript — o HTML cru vem sem os itens.

O caminho que funciona é o sitemap do próprio post type, descoberto em
27/11/2026:

    https://embrapii.org.br/chamadas_publicas-sitemap.xml

Ele lista a URL e o `lastmod` de cada chamada. Título, resumo e data de
publicação saem de cada página (JSON-LD e metatags Open Graph, que o
WordPress gera e que são estáveis o bastante para extrair por regex — mesma
técnica de src/agenda_presidente_client.py).

Duas limitações, ambas verificadas em 27/11/2026:

1. **As datas não servem para janela.** As 33 chamadas trazem
   `datePublished` 2024-10-03 — carimbo de uma migração do site, não a
   publicação real. Por isso `listar_novas()` ignora o parâmetro `dias` e
   devolve o acervo inteiro: quem decide o que é novo é o dedupe por chave
   do storage, que é confiável. São 33 itens, então custa pouco.
2. **Não há prazo de submissão estruturado**, só no corpo do edital — ao
   contrário da Finep (ver src/finep_client.py). O título costuma trazer
   "Resultado Preliminar" ou "Resultado Final" quando a chamada já fechou,
   e é disso que sai a situação.
"""
from __future__ import annotations

import html
import re

import requests

SITEMAP = "https://embrapii.org.br/chamadas_publicas-sitemap.xml"
_ARQUIVO = "https://embrapii.org.br/chamadas-publicas/"
_TIMEOUT = 40
_UA = {"User-Agent": "Mozilla/5.0"}


def _buscar(url: str) -> str:
    resp = requests.get(url, headers=_UA, timeout=_TIMEOUT)
    resp.raise_for_status()
    return resp.text


def _extrair(padrao: str, texto: str) -> str:
    m = re.search(padrao, texto, re.S | re.I)
    if not m:
        return ""
    return html.unescape(re.sub(r"<[^>]+>|\s+", " ", m.group(1))).strip()


def listar_urls() -> list[tuple[str, str]]:
    """(url, lastmod) de cada chamada no sitemap, exceto a própria página de
    arquivo, que o WordPress inclui junto."""
    xml = _buscar(SITEMAP)
    pares = re.findall(r"<url>\s*<loc>([^<]+)</loc>\s*(?:<lastmod>([^<]*)</lastmod>)?", xml, re.S)
    return [(u, (m or "")[:10]) for u, m in pares if u.rstrip("/") != _ARQUIVO.rstrip("/")]


def listar_novas(dias: int) -> list[dict]:
    """Acervo de chamadas da EMBRAPII, no formato de registro do storage (ver
    src/storage.py, tabela `editais`).

    `dias` é ignorado de propósito — ver a limitação 1 na docstring do módulo:
    as datas do site são carimbo de migração, então filtrar por elas
    descartaria chamada nova e manteria chamada velha. O dedupe por chave do
    storage faz esse trabalho corretamente.
    """
    registros = []
    for url, lastmod in listar_urls():
        try:
            pagina = _buscar(url)
        except requests.RequestException:
            continue

        publicacao = (_extrair(r'"datePublished"\s*:\s*"([^"]+)"', pagina) or lastmod)[:10]

        titulo = _extrair(r"<h1[^>]*>(.*?)</h1>", pagina) or _extrair(r"<title>([^<]+)</title>", pagina)
        descricao = _extrair(r'property="og:description"\s+content="([^"]*)"', pagina)
        encerrada = bool(re.search(r"resultado (preliminar|final)|encerrad", titulo, re.I))

        registros.append({
            "fonte": "embrapii",
            "id_externo": url.rstrip("/").rsplit("/", 1)[-1],
            "titulo": titulo,
            "descricao": descricao,
            "tema": "",
            "situacao": "Encerrada" if encerrada else "",
            "publico_alvo": "",
            "tipo_oportunidade": "",
            "contrapartida": "",
            "data_publicacao": publicacao or None,
            "prazo": None,          # a EMBRAPII não expõe prazo estruturado
            "vigencia_inicio": None,
            "vigencia_fim": None,
            "url_origem": url,
        })
    return registros
