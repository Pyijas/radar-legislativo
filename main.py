"""
Radar Legislativo — Saúde/Farma (Brasil)

Acompanha o que acontece no Congresso Nacional, nos reguladores e na agenda
pública das autoridades, e classifica cada item pelo impacto na indústria
farmacêutica.

Três frentes:

1. **Proposições** da Câmara dos Deputados e do Senado Federal. Para cada
   uma, baixa o PDF do inteiro teor e **lê o projeto inteiro** — não só a
   ementa, que costuma ser uma frase genérica que esconde o que o texto faz
   (ver src/pdf_extract.py). O texto fica salvo no banco.
2. **Atos e publicações** da Anvisa, do Ministério da Saúde e da ANS.
3. **Agenda pública** do Presidente e de 15 outras autoridades com poder
   sobre registro, compra, preço, patente e cobertura (ver
   src/eagendas_client.py).

Cada item passa por duas camadas de classificação:

  1. Heurística por palavras-chave — sempre roda, gratuita, determinística.
     Reconhece também empresas e entidades do setor pelo nome.
  2. IA (Anthropic, Gemini ou Ollama local) — roda por cima quando há
     provedor configurado e substitui a heurística por uma leitura do texto.

Uso:
    python main.py                      # últimos 7 dias
    python main.py --dias 2             # só ontem e hoje
    python main.py --fontes camara      # só uma das casas
    python main.py --tipos PL,PLP,MPV   # tipos de proposição (só afeta a Câmara)
    python main.py --export relatorio.csv
    python main.py --mostrar-todas      # inclui os marcados como não relevantes
    python main.py --sem-navegador      # não abre o relatório automaticamente
    python main.py --sem-ia             # força heurística (backfill sem gastar cota)
    python main.py --sem-monitoramento  # pula publicações/agenda, roda só proposições
"""
from __future__ import annotations

import argparse
import csv
import os
import sys
import webbrowser
from pathlib import Path

import truststore

# Alguns sites governamentais mandam uma cadeia de certificado TLS
# incompleta — falta o intermediário. Navegadores e o curl do macOS toleram
# porque buscam o intermediário sozinhos (AIA chasing); o verificador padrão
# do Python (OpenSSL + certifi) não, e a conexão cai com
# SSLCertVerificationError. truststore troca o verificador pelo nativo do SO
# (o mesmo do Safari/curl) — mais correto, não menos seguro. Precisa rodar
# antes de qualquer conexão HTTPS.
truststore.inject_into_ssl()

from dotenv import load_dotenv
from rich.console import Console
from rich.table import Table

sys.path.insert(0, str(Path(__file__).resolve().parent))
from src import (
    agenda_presidente_client, ans_news_client, anvisa_news_client, camara_client,
    eagendas_client, heuristic_classify, pdf_extract, publish, report,
    saude_news_client, senado_client, storage,
)
from src.classify import (
    ClassificacaoIndisponivel, classificar, classificar_evento_agenda, classificar_noticia,
)

console = Console()

_NIVEL_RANK = {"alto": 0, "médio": 1, "baixo": 2, None: 3}
_URL_FICHA_CAMARA = "https://www.camara.leg.br/proposicoesWeb/fichadetramitacao?idProposicao={id}"
_RELATORIO_HTML = Path(__file__).resolve().parent / "data" / "relatorio.html"
_CASAS = ["camara", "senado"]
_CASA_LABEL = {"camara": "Câmara dos Deputados", "senado": "Senado Federal"}


def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(description="Radar Legislativo — Saúde/Farma (Brasil)")
    p.add_argument("--dias", type=int, default=7, help="janela de dias a partir de hoje (padrão: 7)")
    p.add_argument("--tipos", type=str, default="PL,PLP",
                   help="tipos de proposição, separados por vírgula — só afeta a Câmara (padrão: PL,PLP)")
    p.add_argument("--fontes", type=str, default=",".join(_CASAS),
                   help="casas a coletar: camara, senado (padrão: as duas)")
    p.add_argument("--export", type=str, default=None, help="caminho de arquivo .csv para exportar o relatório")
    p.add_argument("--mostrar-todas", action="store_true",
                   help="inclui no relatório também as proposições marcadas como não relevantes")
    p.add_argument("--sem-navegador", action="store_true",
                   help="não abre o relatório HTML automaticamente no navegador")
    p.add_argument("--sem-ia", action="store_true",
                   help="força classificação só por heurística, mesmo com provedor de IA configurado")
    p.add_argument("--sem-monitoramento", action="store_true",
                   help="pula a coleta de publicações e de agenda, roda só as proposições")
    p.add_argument("--dias-monitoramento", type=int, default=None,
                   help="janela de dias pra publicações/agenda (padrão: o mesmo valor de --dias)")
    p.add_argument("--sem-publicar", action="store_true",
                   help="não publica no GitHub Pages ao final")
    return p.parse_args()


# ------------------------------------------------------------- proposições --

def _coletar_camara(dias: int, tipos: list[str]) -> list[dict]:
    cod_tema = camara_client.find_cod_tema("Saúde")
    if cod_tema is None:
        console.print("[red]Câmara: não foi possível localizar o código do tema 'Saúde'.[/red]")
        return []

    with console.status("Buscando proposições na API da Câmara dos Deputados..."):
        proposicoes = camara_client.list_novas_proposicoes(dias, cod_tema, tipos)

    novas = [p for p in proposicoes if not storage.ja_processada("camara", p["id"])]
    console.print(f"Câmara: [bold]{len(proposicoes)}[/bold] proposições no período, "
                  f"[bold]{len(novas)}[/bold] ainda não processadas.")

    registros = []
    for p in novas:
        try:
            detalhe = camara_client.get_detalhe(p["id"])
            autores = camara_client.get_autores(p["id"])
            url_inteiro_teor = detalhe.get("urlInteiroTeor")
            texto = pdf_extract.extrair_texto(url_inteiro_teor)
            status = detalhe.get("statusProposicao") or {}

            registros.append({
                "casa": "camara",
                "id_externo": str(p["id"]),
                "sigla_tipo": detalhe.get("siglaTipo", p.get("siglaTipo")),
                "numero": str(detalhe.get("numero", p.get("numero"))),
                "ano": detalhe.get("ano", p.get("ano")),
                "ementa": detalhe.get("ementa", "") or "",
                "texto_inteiro_teor": texto,
                "data_apresentacao": detalhe.get("dataApresentacao", p.get("dataApresentacao")),
                "autores": ", ".join(autores),
                "url_origem": _URL_FICHA_CAMARA.format(id=p["id"]),
                "url_inteiro_teor": url_inteiro_teor,
                "ultima_tramitacao_data": status.get("dataHora"),
                "ultima_tramitacao_descricao": status.get("descricaoSituacao") or status.get("descricaoTramitacao"),
                "orgao_atual": status.get("siglaOrgao"),
            })
        except Exception as exc:  # não deixa um item ruim derrubar a coleta inteira
            console.print(f"[red]Câmara: erro ao processar proposição {p.get('id')}:[/red] {exc}")
    return registros


def _coletar_senado(dias: int, tipos: list[str]) -> list[dict]:
    with console.status("Buscando matérias na API do Senado Federal..."):
        try:
            materias = senado_client.listar_novas(dias)
        except Exception as exc:
            console.print(f"[red]Senado: erro ao consultar a API:[/red] {exc}")
            return []

    novas = [m for m in materias if not storage.ja_processada("senado", m["id_externo"])]
    console.print(f"Senado: [bold]{len(materias)}[/bold] matérias no período, "
                  f"[bold]{len(novas)}[/bold] ainda não processadas.")

    registros = []
    for m in novas:
        try:
            texto = pdf_extract.extrair_texto(m.get("url_inteiro_teor"))
            registros.append({**m, "casa": "senado", "texto_inteiro_teor": texto})
        except Exception as exc:
            console.print(f"[red]Senado: erro ao processar matéria {m.get('id_externo')}:[/red] {exc}")
    return registros


_COLETORES = {"camara": _coletar_camara, "senado": _coletar_senado}


def _classificar_e_salvar(registros: list[dict], tem_ia: bool) -> None:
    for registro in registros:
        ementa = registro.get("ementa", "") or ""
        texto = registro.get("texto_inteiro_teor")

        # Camada 1: heurística por palavras-chave, sempre roda e nunca falha.
        c = heuristic_classify.classificar(ementa, texto)
        registro.update(ia_disponivel=0, fonte_classificacao="heuristica", **c)

        # Camada 2: IA por cima, se configurada. É aqui que o texto integral
        # vira resumo e leitura de impacto — a heurística só olha palavras.
        if tem_ia:
            try:
                c_ia = classificar(ementa, texto)
                registro.update(ia_disponivel=1, fonte_classificacao="ia", **c_ia)
            except ClassificacaoIndisponivel as exc:
                console.print(f"[yellow]Aviso:[/yellow] falha ao classificar "
                              f"{registro.get('casa')}/{registro.get('id_externo')} por IA "
                              f"(mantendo heurística): {exc}")

        # Proposição coletada nunca sai do painel. O julgamento da IA sobre
        # relevância fica em nivel_impacto (baixo/médio/alto) e na
        # justificativa, que é o que os filtros usam — `relevante=0` escondia
        # a proposição por completo, e aí não havia como conferir a
        # classificação nem achar de novo o que a IA errou.
        registro["relevante"] = 1
        storage.salvar(registro)


def coletar_e_classificar(dias: int, tipos: list[str], tem_ia: bool, fontes: list[str]) -> None:
    for fonte in fontes:
        coletor = _COLETORES.get(fonte)
        if not coletor:
            console.print(f"[red]Casa desconhecida: '{fonte}' (use camara ou senado)[/red]")
            continue
        registros = coletor(dias, tipos)
        if registros:
            _classificar_e_salvar(registros, tem_ia)


# ------------------------------------------------- publicações e agenda --

_FONTES_NOTICIAS = {
    "anvisa": anvisa_news_client,
    "saude": saude_news_client,
    "ans": ans_news_client,
}


def _para_monitoramento(c: dict, fonte: str) -> dict:
    """Traduz a classificação pro formato das tabelas de atos e de agenda. O
    resumo vai pra `resumo_ia` e não pra `resumo` porque nessas duas tabelas
    `resumo` já guarda o texto publicado pela própria fonte."""
    return {
        "ia_disponivel": 1 if fonte == "ia" else 0,
        "fonte_classificacao": fonte,
        # Mesma regra das proposições (ver _classificar_e_salvar): item
        # coletado não desaparece do painel. O nível de impacto é o filtro.
        "relevante": 1,
        "justificativa_relevancia": c["justificativa_relevancia"],
        "resumo_ia": c["resumo"],
        "o_que_muda": c.get("o_que_muda"),
        "areas_impactadas": c["areas_impactadas"],
        "tipo_impacto": c["tipo_impacto"],
        "nivel_impacto": c["nivel_impacto"],
    }


def _coletar_e_classificar_noticias(dias: int, tem_ia: bool) -> None:
    """Publicações da Anvisa, do Ministério da Saúde e da ANS, classificadas
    pelo mesmo critério de impacto farmacêutico usado nas proposições."""
    for nome, cliente in _FONTES_NOTICIAS.items():
        try:
            itens = cliente.listar_novas(dias)
        except Exception as exc:
            console.print(f"[red]Publicações {nome}: erro ao consultar:[/red] {exc}")
            continue

        novos = [it for it in itens if not storage.ja_processada_noticia(it["fonte"], it["id_externo"])]
        console.print(f"Publicações {nome}: [bold]{len(itens)}[/bold] no período, "
                      f"[bold]{len(novos)}[/bold] ainda não processadas.")

        for it in novos:
            c = heuristic_classify.classificar(it.get("titulo") or "", it.get("resumo"))
            it.update(_para_monitoramento(c, "heuristica"))
            if tem_ia:
                try:
                    c_ia = classificar_noticia(it.get("titulo") or "", it.get("resumo"))
                    it.update(_para_monitoramento(c_ia, "ia"))
                except ClassificacaoIndisponivel as exc:
                    console.print(f"[yellow]Aviso:[/yellow] falha ao classificar publicação "
                                  f"{it.get('id_externo')} por IA (mantendo heurística): {exc}")
            storage.salvar_noticia(it)


_FONTES_AGENDA = {
    "presidente": agenda_presidente_client,
    "eagendas": eagendas_client,
}


def _coletar_e_classificar_agenda(dias: int, tem_ia: bool) -> None:
    """Agenda pública: Presidente (scraping do gov.br/planalto, sem token) e
    as demais autoridades via API do e-Agendas (precisa de EAGENDAS_TOKEN)."""
    for nome, cliente in _FONTES_AGENDA.items():
        try:
            eventos = cliente.listar_novas(dias)
        except Exception as exc:
            console.print(f"[red]Agenda {nome}: erro ao consultar:[/red] {exc}")
            continue

        novos = [ev for ev in eventos if not storage.ja_processado_evento(ev["autoridade"], ev["id_externo"])]
        console.print(f"Agenda {nome}: [bold]{len(eventos)}[/bold] compromissos no período, "
                      f"[bold]{len(novos)}[/bold] ainda não processados.")

        for ev in novos:
            # o detalhamento e a lista de participantes costumam trazer o nome
            # da empresa que foi recebida — é o sinal mais útil da agenda
            contexto = " ".join(filter(None, [
                ev.get("local"), ev.get("detalhamento"), ev.get("participantes"),
            ]))
            c = heuristic_classify.classificar(ev.get("titulo") or "", contexto)
            ev.update(_para_monitoramento(c, "heuristica"))
            if tem_ia:
                try:
                    c_ia = classificar_evento_agenda(
                        ev.get("titulo") or "", ev.get("autoridade") or "", contexto)
                    ev.update(_para_monitoramento(c_ia, "ia"))
                except ClassificacaoIndisponivel as exc:
                    console.print(f"[yellow]Aviso:[/yellow] falha ao classificar compromisso "
                                  f"{ev.get('id_externo')} por IA (mantendo heurística): {exc}")
            storage.salvar_evento_agenda(ev)


# ------------------------------------------------------------- relatório --

def montar_relatorio(mostrar_todas: bool) -> list:
    linhas = storage.listar_recentes(limite=5000)
    if not mostrar_todas:
        linhas = [l for l in linhas if l["relevante"] in (1, None)]
    return sorted(linhas, key=lambda l: _NIVEL_RANK.get(l["nivel_impacto"], 3))


def montar_relatorio_noticias(mostrar_todas: bool) -> list:
    linhas = storage.listar_noticias_recentes()
    if not mostrar_todas:
        linhas = [l for l in linhas if l["relevante"] in (1, None)]
    return sorted(linhas, key=lambda l: _NIVEL_RANK.get(l["nivel_impacto"], 3))


def montar_relatorio_agenda(mostrar_todas: bool) -> list:
    linhas = storage.listar_eventos_recentes()
    if not mostrar_todas:
        linhas = [l for l in linhas if l["relevante"] in (1, None)]
    return sorted(linhas, key=lambda l: _NIVEL_RANK.get(l["nivel_impacto"], 3))


def imprimir_tabela(linhas: list) -> None:
    tabela = Table(title="Proposições — Saúde/Farma", show_lines=False)
    tabela.add_column("Casa")
    tabela.add_column("Proposição")
    tabela.add_column("Data")
    tabela.add_column("Resumo", max_width=52)
    tabela.add_column("Impacto")

    for l in linhas[:40]:
        pl = f"{l['sigla_tipo']} {l['numero']}/{l['ano']}"
        resumo = (l["resumo"] or l["ementa"] or "")[:200]
        nivel = l["nivel_impacto"] or "—"
        cor = {"alto": "red", "médio": "yellow", "baixo": "green"}.get(nivel, "white")
        tabela.add_row(_CASA_LABEL.get(l["casa"], l["casa"]), pl,
                       (l["data_apresentacao"] or "")[:10], resumo, f"[{cor}]{nivel}[/{cor}]")

    console.print(tabela)


def exportar_csv(linhas: list, caminho: str) -> None:
    campos = linhas[0].keys() if linhas else []
    with open(caminho, "w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=campos)
        writer.writeheader()
        for l in linhas:
            writer.writerow(dict(l))
    console.print(f"Relatório exportado para [bold]{caminho}[/bold]")


def main() -> None:
    load_dotenv()
    args = parse_args()
    tipos = [t.strip().upper() for t in args.tipos.split(",") if t.strip()]
    fontes = [f.strip().lower() for f in args.fontes.split(",") if f.strip()]
    dias_monitoramento = args.dias_monitoramento if args.dias_monitoramento is not None else args.dias

    tem_ia = bool(
        os.environ.get("ANTHROPIC_API_KEY")
        or os.environ.get("GEMINI_API_KEY")
        or os.environ.get("LLM_PROVIDER", "").strip().lower() == "ollama"
    ) and not args.sem_ia
    if args.sem_ia:
        console.print("[cyan]--sem-ia ativo: classificando só por palavras-chave.[/cyan]\n")
    elif not tem_ia:
        console.print(
            "[yellow]Nenhuma chave de IA configurada — classificando só por palavras-chave. "
            "Configure ANTHROPIC_API_KEY, GEMINI_API_KEY ou LLM_PROVIDER=ollama em .env "
            "para habilitar a leitura do texto integral por IA.[/yellow]\n"
        )

    coletar_e_classificar(args.dias, tipos, tem_ia, fontes)

    if not args.sem_monitoramento:
        console.print()
        _coletar_e_classificar_noticias(dias_monitoramento, tem_ia)
        _coletar_e_classificar_agenda(dias_monitoramento, tem_ia)

    linhas = montar_relatorio(args.mostrar_todas)
    noticias = montar_relatorio_noticias(args.mostrar_todas)
    eventos_agenda = montar_relatorio_agenda(args.mostrar_todas)

    if not linhas and not noticias and not eventos_agenda:
        console.print("Nada encontrado no período (use --mostrar-todas para ver tudo).")
        return

    if linhas:
        imprimir_tabela(linhas)
    caminho_html = report.gerar_html(linhas, _RELATORIO_HTML, noticias=noticias, eventos_agenda=eventos_agenda)
    console.print(f"\nRelatório visual: [bold]{caminho_html}[/bold]")
    if not args.sem_navegador:
        webbrowser.open(caminho_html.as_uri())

    if not args.sem_publicar:
        publicado, msg = publish.publicar(caminho_html)
        console.print(f"[{'green' if publicado else 'yellow'}]{msg}[/]")

    if args.export:
        exportar_csv(linhas, args.export)


if __name__ == "__main__":
    main()
