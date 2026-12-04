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
4. **Chamadas públicas** de fomento à inovação (Finep e EMBRAPII), lidas por
   dois caminhos: dá para submeter, e quem mais vai ser financiado.

Cada item é classificado por **leitura do texto** (IA: Anthropic, Gemini ou
Ollama local), pela lente da indústria farmacêutica — ver o prompt em
src/classify.py. Não existe classificação por palavra-chave: contar termos
num texto não distingue um projeto que muda a regra de registro de um que só
menciona a palavra "medicamento" de passagem, e um nível de impacto errado é
pior que nenhum. Item que não pôde ser lido fica **pendente**, visível no
painel como "sem leitura", e espera uma próxima passada
(`--classificar-pendentes`).

Uso:
    python main.py                      # últimos 7 dias
    python main.py --dias 2             # só ontem e hoje
    python main.py --fontes camara      # só uma das casas
    python main.py --tipos PL,PLP       # restringe os tipos (só afeta a Câmara)
    python main.py --export relatorio.csv
    python main.py --mostrar-todas      # inclui os marcados como não relevantes
    python main.py --publicar           # publica no GitHub Pages (desligado por padrão)
    python main.py --sem-navegador      # não abre o relatório automaticamente
    python main.py --sem-classificar    # só coleta, deixa tudo pendente de leitura
    python main.py --classificar-pendentes   # lê o que ficou pendente em coletas anteriores
    python main.py --sem-monitoramento  # pula publicações/agenda, roda só proposições
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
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
    eagendas_client, embrapii_client, eu_funding_client, finep_client, pdf_extract,
    publish, report,
    saude_news_client, senado_client, storage,
)
from src.classify import (
    ClassificacaoIndisponivel, classificar, classificar_edital,
    classificar_evento_agenda, classificar_noticia,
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
    # MPV entrou em 27/11/2026: medida provisória vale no dia em que sai, sem
    # esperar tramitação, e é o instrumento clássico de mexer em tributo, preço
    # e programa de compra — para o setor farmacêutico pesa mais que um PL.
    # PLV é o projeto de lei de conversão que nasce dela.
    p.add_argument("--tipos", type=str, default="PL,PLP,MPV,PLV",
                   help="tipos de proposição, separados por vírgula — só afeta a Câmara "
                        "(padrão: PL,PLP,MPV,PLV)")
    p.add_argument("--fontes", type=str, default=",".join(_CASAS),
                   help="casas a coletar: camara, senado (padrão: as duas)")
    p.add_argument("--export", type=str, default=None, help="caminho de arquivo .csv para exportar o relatório")
    p.add_argument("--mostrar-todas", action="store_true",
                   help="inclui no relatório também as proposições marcadas como não relevantes")
    p.add_argument("--sem-navegador", action="store_true",
                   help="não abre o relatório HTML automaticamente no navegador")
    p.add_argument("--sem-classificar", action="store_true",
                   help="só coleta e grava; deixa tudo pendente de leitura")
    p.add_argument("--classificar-pendentes", action="store_true",
                   help="relê os itens que ficaram pendentes em coletas anteriores e sai")
    p.add_argument("--sem-monitoramento", action="store_true",
                   help="pula a coleta de publicações e de agenda, roda só as proposições")
    p.add_argument("--dias-monitoramento", type=int, default=None,
                   help="janela de dias pra publicações/agenda (padrão: o mesmo valor de --dias)")
    # Publicar deixou de ser o padrão em 04/12/2026, a pedido do usuário: o
    # painel voltou a ser privado. O relatório fica em data/relatorio.html e
    # abre no navegador local. --publicar é a porta de saída explícita, para
    # o dia em que o repositório voltar a servir página.
    p.add_argument("--publicar", action="store_true",
                   help="publica em docs/ e empurra para o GitHub Pages (desligado por padrão)")
    return p.parse_args()


# ------------------------------------------------------------- proposições --

def _coletar_camara(dias: int, tipos: list[str]) -> list[dict]:
    # Sem filtro de tema: o Radar lê tudo e decide pela leitura, não pelo rótulo
    # da fonte. O tema é guardado como metadado — ver camara_client.get_temas().
    with console.status("Buscando proposições na API da Câmara dos Deputados..."):
        proposicoes = camara_client.list_novas_proposicoes(dias, None, tipos)

    novas = [p for p in proposicoes if not storage.ja_processada("camara", p["id"])]
    console.print(f"Câmara: [bold]{len(proposicoes)}[/bold] proposições no período, "
                  f"[bold]{len(novas)}[/bold] ainda não processadas.")

    registros = []
    for p in novas:
        try:
            detalhe = camara_client.get_detalhe(p["id"])
            autores = camara_client.get_autores(p["id"])
            temas = camara_client.get_temas(p["id"])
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
                "temas": temas,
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
            # O /processo do Senado não traz classificação na listagem (ela vem
            # num request por matéria, e chega com atraso de um dia nas mais
            # recentes) — por ora, sem temas desse lado.
            registros.append({**m, "casa": "senado", "temas": [], "texto_inteiro_teor": texto})
        except Exception as exc:
            console.print(f"[red]Senado: erro ao processar matéria {m.get('id_externo')}:[/red] {exc}")
    return registros


_COLETORES = {"camara": _coletar_camara, "senado": _coletar_senado}


# Campos de classificação de uma proposição ainda não lida. Fica assim quando
# não há provedor de IA configurado ou quando a leitura falhou: o item entra no
# painel marcado como "sem leitura", em vez de receber um nível de impacto que
# ninguém apurou.
_PENDENTE = {
    "ia_disponivel": 0, "fonte_classificacao": "pendente", "relevante": 1,
    "resumo": None, "o_que_muda": None, "justificativa_relevancia": None,
    "areas_impactadas": [], "tipo_impacto": [], "abrangencia": None,
    "nivel_impacto": None,
}


def _classificar_e_salvar(registros: list[dict], tem_ia: bool) -> None:
    for registro in registros:
        registro.update(_PENDENTE)
        if tem_ia:
            try:
                c = classificar(registro.get("ementa", "") or "",
                                registro.get("texto_inteiro_teor"))
                registro.update(ia_disponivel=1, fonte_classificacao="ia", **c)
            except ClassificacaoIndisponivel as exc:
                console.print(f"[yellow]Aviso:[/yellow] não foi possível ler "
                              f"{registro.get('casa')}/{registro.get('id_externo')} "
                              f"(fica pendente): {exc}")

        # Proposição coletada nunca sai do painel. O julgamento sobre relevância
        # fica em nivel_impacto (baixo/médio/alto) e na justificativa, que é o
        # que os filtros usam — `relevante=0` escondia a proposição por
        # completo, e aí não havia como conferir a classificação nem achar de
        # novo o que a leitura errou.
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


# Equivalente de _PENDENTE para as tabelas de atos e de agenda, onde o resumo
# da leitura vai em `resumo_ia` (ali `resumo` já guarda o texto publicado pela
# própria fonte).
_PENDENTE_MONITORAMENTO = {
    "ia_disponivel": 0, "fonte_classificacao": "pendente", "relevante": 1,
    "justificativa_relevancia": None, "resumo_ia": None, "o_que_muda": None,
    "areas_impactadas": [], "tipo_impacto": [], "nivel_impacto": None,
}


def _para_monitoramento(c: dict) -> dict:
    """Traduz a classificação pro formato das tabelas de atos e de agenda."""
    return {
        "ia_disponivel": 1,
        "fonte_classificacao": "ia",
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
            it.update(_PENDENTE_MONITORAMENTO)
            if tem_ia:
                try:
                    it.update(_para_monitoramento(
                        classificar_noticia(it.get("titulo") or "", it.get("resumo"))))
                except ClassificacaoIndisponivel as exc:
                    console.print(f"[yellow]Aviso:[/yellow] não foi possível ler a publicação "
                                  f"{it.get('id_externo')} (fica pendente): {exc}")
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
            ev.update(_PENDENTE_MONITORAMENTO)
            if tem_ia:
                try:
                    ev.update(_para_monitoramento(classificar_evento_agenda(
                        ev.get("titulo") or "", ev.get("autoridade") or "", contexto)))
                except ClassificacaoIndisponivel as exc:
                    console.print(f"[yellow]Aviso:[/yellow] não foi possível ler o compromisso "
                                  f"{ev.get('id_externo')} (fica pendente): {exc}")
            storage.salvar_evento_agenda(ev)


_FONTES_EDITAIS = {
    "finep": finep_client,
    "embrapii": embrapii_client,
    # Portal da Comissão Europeia. Entra porque entidade brasileira pode
    # participar do Horizonte Europa — mas raramente é elegível a receber
    # dinheiro da UE (ver src/eu_funding_client.py). Vale sempre como sinal
    # de para onde a pesquisa farmacêutica europeia está indo.
    "eu": eu_funding_client,
}


def _coletar_e_classificar_editais(dias: int, tem_ia: bool) -> None:
    """Chamadas públicas de fomento. Lidas com prompt próprio (ver
    classify.classificar_edital): num edital o que importa é se dá para
    submeter e até quando, não que regra mudou."""
    for nome, cliente in _FONTES_EDITAIS.items():
        try:
            itens = cliente.listar_novas(dias)
        except Exception as exc:
            console.print(f"[red]Editais {nome}: erro ao consultar:[/red] {exc}")
            continue

        novos = [it for it in itens if not storage.ja_processado_edital(it["fonte"], it["id_externo"])]
        console.print(f"Editais {nome}: [bold]{len(itens)}[/bold] chamadas, "
                      f"[bold]{len(novos)}[/bold] ainda não processadas.")

        for it in novos:
            it.update(_PENDENTE_MONITORAMENTO)
            if tem_ia:
                # os campos estruturados da fonte decidem a leitura: é deles
                # que sai se ainda dá para submeter e com que perfil
                contexto = "; ".join(filter(None, [
                    f"tema: {it.get('tema')}" if it.get("tema") else "",
                    f"situação: {it.get('situacao')}" if it.get("situacao") else "",
                    f"público-alvo: {it.get('publico_alvo')}" if it.get("publico_alvo") else "",
                    f"tipo: {it.get('tipo_oportunidade')}" if it.get("tipo_oportunidade") else "",
                    f"contrapartida: {it.get('contrapartida')}" if it.get("contrapartida") else "",
                    f"publicado em: {it.get('data_publicacao')}" if it.get("data_publicacao") else "",
                    f"prazo de submissão: {it.get('prazo')}" if it.get("prazo") else "sem prazo informado",
                    f"hoje é {dt.date.today().isoformat()}",
                ]))
                try:
                    it.update(_para_monitoramento(classificar_edital(
                        it.get("titulo") or "", it.get("descricao"), contexto)))
                except ClassificacaoIndisponivel as exc:
                    console.print(f"[yellow]Aviso:[/yellow] não foi possível ler o edital "
                                  f"{it.get('id_externo')} (fica pendente): {exc}")
            storage.salvar_edital(it)


# ------------------------------------------------------------- relatório --

def _reler_pendentes() -> None:
    """Relê os itens que ficaram pendentes em coletas anteriores. Sem isto não
    haveria como recuperá-los: o dedupe é por chave, então uma nova coleta
    passa direto por eles."""
    lidos = falhos = 0
    for row in storage.listar_pendentes("proposicoes"):
        registro = dict(row)
        try:
            registro.update(ia_disponivel=1, fonte_classificacao="ia",
                            **classificar(registro.get("ementa") or "",
                                          registro.get("texto_inteiro_teor")))
            storage.salvar(registro)
            lidos += 1
        except ClassificacaoIndisponivel as exc:
            console.print(f"[yellow]{registro['chave']}: {exc}[/yellow]")
            falhos += 1

    for row in storage.listar_pendentes("noticias"):
        it = dict(row)
        try:
            it.update(_para_monitoramento(
                classificar_noticia(it.get("titulo") or "", it.get("resumo"))))
            storage.salvar_noticia(it)
            lidos += 1
        except ClassificacaoIndisponivel as exc:
            console.print(f"[yellow]{it['chave']}: {exc}[/yellow]")
            falhos += 1

    for row in storage.listar_pendentes("eventos_agenda"):
        ev = dict(row)
        contexto = " ".join(filter(None, [ev.get("local"), ev.get("detalhamento"),
                                          ev.get("participantes")]))
        try:
            ev.update(_para_monitoramento(classificar_evento_agenda(
                ev.get("titulo") or "", ev.get("autoridade") or "", contexto)))
            storage.salvar_evento_agenda(ev)
            lidos += 1
        except ClassificacaoIndisponivel as exc:
            console.print(f"[yellow]{ev['chave']}: {exc}[/yellow]")
            falhos += 1

    console.print(f"\nPendências relidas: [bold]{lidos}[/bold]"
                  + (f", ainda sem leitura: [bold]{falhos}[/bold]" if falhos else ""))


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


def montar_relatorio_editais(mostrar_todas: bool) -> list:
    """Diferente das outras frentes, editais não são ordenados por impacto e
    sim por prazo (storage.listar_editais_recentes): o que fecha primeiro é o
    que exige decisão primeiro."""
    linhas = storage.listar_editais_recentes()
    if not mostrar_todas:
        linhas = [l for l in linhas if l["relevante"] in (1, None)]
    return linhas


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
    ) and not args.sem_classificar
    if args.sem_classificar:
        console.print("[cyan]--sem-classificar ativo: coletando sem ler. "
                      "Tudo entra como pendente.[/cyan]\n")
    elif not tem_ia:
        console.print(
            "[yellow]Nenhum provedor de leitura configurado — os itens coletados ficam "
            "pendentes, sem nível de impacto. Configure ANTHROPIC_API_KEY, GEMINI_API_KEY "
            "ou LLM_PROVIDER=ollama em .env e rode --classificar-pendentes depois.[/yellow]\n"
        )

    if args.classificar_pendentes:
        if not tem_ia:
            console.print("[red]--classificar-pendentes precisa de um provedor de leitura "
                          "configurado no .env.[/red]")
            return
        _reler_pendentes()
        return

    coletar_e_classificar(args.dias, tipos, tem_ia, fontes)

    if not args.sem_monitoramento:
        console.print()
        _coletar_e_classificar_noticias(dias_monitoramento, tem_ia)
        _coletar_e_classificar_agenda(dias_monitoramento, tem_ia)
        _coletar_e_classificar_editais(dias_monitoramento, tem_ia)

    linhas = montar_relatorio(args.mostrar_todas)
    noticias = montar_relatorio_noticias(args.mostrar_todas)
    eventos_agenda = montar_relatorio_agenda(args.mostrar_todas)
    editais = montar_relatorio_editais(args.mostrar_todas)

    if not linhas and not noticias and not eventos_agenda and not editais:
        console.print("Nada encontrado no período (use --mostrar-todas para ver tudo).")
        return

    pendentes = storage.contar_pendentes()
    total_pendente = sum(pendentes.values())
    if total_pendente:
        detalhe = ", ".join(f"{n} em {t}" for t, n in pendentes.items() if n)
        console.print(f"[yellow]{total_pendente} item(ns) sem leitura ({detalhe}). "
                      f"Aparecem no painel como 'sem leitura'; rode "
                      f"--classificar-pendentes com um provedor configurado.[/yellow]")

    if linhas:
        imprimir_tabela(linhas)
    caminho_html = report.gerar_html(linhas, _RELATORIO_HTML, noticias=noticias,
                                      eventos_agenda=eventos_agenda, editais=editais)
    console.print(f"\nRelatório visual: [bold]{caminho_html}[/bold]")
    if not args.sem_navegador:
        webbrowser.open(caminho_html.as_uri())

    if args.publicar:
        publicado, msg = publish.publicar(caminho_html)
        console.print(f"[{'green' if publicado else 'yellow'}]{msg}[/]")

    if args.export:
        exportar_csv(linhas, args.export)


if __name__ == "__main__":
    main()
