"""Armazenamento local (SQLite) das proposições, notícias e eventos de
agenda coletados e classificados.

`proposicoes` cobre as duas casas do Congresso Nacional (Câmara e Senado).
Cada proposição é identificada por (casa, id_externo) — não só pelo id
numérico — porque cada casa tem sua própria sequência de ids.

Guarda o **texto integral** do projeto (`texto_inteiro_teor`, extraído do
PDF do inteiro teor em src/pdf_extract.py), não só a ementa. Foi o que
mudou em 26/11/2026: antes o texto era baixado, usado na classificação e
descartado, então quem fosse reler o projeto depois só tinha a ementa — e
ementa de PL costuma ser uma frase genérica que esconde o que o texto
realmente faz. Com o texto salvo dá pra reclassificar e reescrever o resumo
sem baixar tudo de novo.

`fonte_classificacao` diz **quem** classificou, e é para ser levado a sério:

  ia       o pipeline leu — src/classify.py chamou um modelo com o texto
  manual   Claude leu o item em conversa e escreveu a classificação à mão
  triagem  o nível saiu de correspondência de termos e o texto é template;
           não houve leitura detalhada. **Proibido em `eventos_agenda`** —
           ver a trava em salvar_evento_agenda()
  pendente ninguém leu

Até 27/11/2026 tudo que não estava pendente era gravado como 'ia', o que era
falso: nenhum provedor tinha respondido uma vez sequer, e o rodapé do painel
anunciava "leitura do texto integral" para classificação escrita à mão. A
distinção existe para que o painel não prometa mais do que entregou.

A classificação ocupa três campos distintos, pensados pra responder três
perguntas diferentes na tela de detalhe:
  resumo                   — o que o projeto faz, em linguagem clara
  o_que_muda               — o que muda na prática, e para quem
  justificativa_relevancia — por que isso importa (ou não) ao setor

Em `noticias` e `eventos_agenda` o resumo da IA vai em `resumo_ia`, não em
`resumo`: ali `resumo` já é o texto que a própria fonte publicou (a chamada da
notícia), e os dois juntos valem mais que um só.

`editais` guarda chamadas públicas de fomento (Finep, EMBRAPII). Tem tabela
própria por causa do `prazo`: num edital a data-limite de submissão é o campo
mais importante que existe — um edital visto depois do prazo não vale nada —
e isso não cabe no schema de notícia.

`noticias` e `eventos_agenda` são tabelas separadas (não são PLs, então não
cabem no schema de `proposicoes`) que seguem o mesmo padrão de
classificação, pra cobrir publicações da Anvisa/Ministério da Saúde/ANS e a
agenda pública de autoridades.
"""
from __future__ import annotations

import json
import sqlite3
from pathlib import Path

DB_PATH = Path(__file__).resolve().parent.parent / "data" / "radar.db"

_SCHEMA = """
CREATE TABLE IF NOT EXISTS proposicoes (
    chave TEXT PRIMARY KEY,
    casa TEXT NOT NULL,
    id_externo TEXT NOT NULL,
    sigla_tipo TEXT,
    numero TEXT,
    ano INTEGER,
    ementa TEXT,
    temas TEXT,
    texto_inteiro_teor TEXT,
    data_apresentacao TEXT,
    autores TEXT,
    url_origem TEXT,
    url_inteiro_teor TEXT,
    ia_disponivel INTEGER,
    fonte_classificacao TEXT,
    relevante INTEGER,
    resumo TEXT,
    o_que_muda TEXT,
    justificativa_relevancia TEXT,
    areas_impactadas TEXT,
    tipo_impacto TEXT,
    abrangencia TEXT,
    nivel_impacto TEXT,
    ultima_tramitacao_data TEXT,
    ultima_tramitacao_descricao TEXT,
    situacao_codigo INTEGER,
    orgao_atual TEXT,
    processado_em TEXT DEFAULT CURRENT_TIMESTAMP
);
"""

_SCHEMA_NOTICIAS = """
CREATE TABLE IF NOT EXISTS noticias (
    chave TEXT PRIMARY KEY,
    fonte TEXT NOT NULL,
    id_externo TEXT NOT NULL,
    titulo TEXT,
    resumo TEXT,
    texto_integral TEXT,
    data_publicacao TEXT,
    url_origem TEXT,
    autor TEXT,
    ia_disponivel INTEGER,
    fonte_classificacao TEXT,
    relevante INTEGER,
    justificativa_relevancia TEXT,
    resumo_ia TEXT,
    o_que_muda TEXT,
    areas_impactadas TEXT,
    tipo_impacto TEXT,
    nivel_impacto TEXT,
    processado_em TEXT DEFAULT CURRENT_TIMESTAMP
);
"""

_SCHEMA_AGENDA = """
CREATE TABLE IF NOT EXISTS eventos_agenda (
    chave TEXT PRIMARY KEY,
    autoridade TEXT NOT NULL,
    cargo TEXT,
    orgao TEXT,
    id_externo TEXT NOT NULL,
    data TEXT,
    horario TEXT,
    titulo TEXT,
    detalhamento TEXT,
    local TEXT,
    participantes TEXT,
    url_origem TEXT,
    ia_disponivel INTEGER,
    fonte_classificacao TEXT,
    relevante INTEGER,
    justificativa_relevancia TEXT,
    resumo_ia TEXT,
    o_que_muda TEXT,
    areas_impactadas TEXT,
    tipo_impacto TEXT,
    nivel_impacto TEXT,
    processado_em TEXT DEFAULT CURRENT_TIMESTAMP
);
"""


# Colunas acrescentadas depois que já havia banco em uso. CREATE TABLE IF NOT
# EXISTS não altera tabela existente, então sem isto o banco de quem já rodava
# o Radar ficaria sem a coluna nova e o INSERT quebraria.
_MIGRACOES = {
    "proposicoes": {"temas": "TEXT", "situacao_codigo": "INTEGER"},
}


def _migrar(conn: sqlite3.Connection) -> None:
    for tabela, colunas in _MIGRACOES.items():
        existentes = {r[1] for r in conn.execute(f"PRAGMA table_info({tabela})")}
        for coluna, tipo in colunas.items():
            if coluna not in existentes:
                conn.execute(f"ALTER TABLE {tabela} ADD COLUMN {coluna} {tipo}")


_SCHEMA_EDITAIS = """
CREATE TABLE IF NOT EXISTS editais (
    chave TEXT PRIMARY KEY,
    fonte TEXT NOT NULL,
    id_externo TEXT NOT NULL,
    titulo TEXT,
    descricao TEXT,
    tema TEXT,
    situacao TEXT,
    publico_alvo TEXT,
    tipo_oportunidade TEXT,
    contrapartida TEXT,
    data_publicacao TEXT,
    prazo TEXT,
    vigencia_inicio TEXT,
    vigencia_fim TEXT,
    url_origem TEXT,
    ia_disponivel INTEGER,
    fonte_classificacao TEXT,
    relevante INTEGER,
    justificativa_relevancia TEXT,
    resumo_ia TEXT,
    o_que_muda TEXT,
    areas_impactadas TEXT,
    tipo_impacto TEXT,
    nivel_impacto TEXT,
    processado_em TEXT DEFAULT CURRENT_TIMESTAMP
);
"""


_SCHEMA_DESCARTADOS = """
CREATE TABLE IF NOT EXISTS descartados (
    chave TEXT PRIMARY KEY,
    tabela TEXT NOT NULL,
    titulo TEXT,
    nivel_impacto TEXT,
    motivo TEXT,
    descartado_em TEXT DEFAULT CURRENT_TIMESTAMP
);
"""


def _connect() -> sqlite3.Connection:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DB_PATH)
    conn.execute(_SCHEMA)
    conn.execute(_SCHEMA_NOTICIAS)
    conn.execute(_SCHEMA_AGENDA)
    conn.execute(_SCHEMA_EDITAIS)
    conn.execute(_SCHEMA_DESCARTADOS)
    _migrar(conn)
    return conn


def _ja_visto(conn_chave: str, tabela: str) -> bool:
    """Dedupe. Consulta a tabela E a lista de descartados: item lido e jogado
    fora continua "já visto", senão a coleta seguinte baixaria o PDF e pagaria
    a leitura de novo, todo dia, para sempre."""
    with _connect() as conn:
        achou = conn.execute(
            f"SELECT 1 FROM {_checar_tabela(tabela)} WHERE chave = ?", (conn_chave,)
        ).fetchone()
        if achou:
            return True
        return conn.execute(
            "SELECT 1 FROM descartados WHERE chave = ?", (conn_chave,)
        ).fetchone() is not None


def _gravar(conn, tabela: str, campos: list[str], registro: dict) -> None:
    valores = []
    for campo in campos:
        v = registro.get(campo)
        if isinstance(v, (list, dict)):
            v = json.dumps(v, ensure_ascii=False)
        elif isinstance(v, bool):
            v = int(v)
        valores.append(v)
    placeholders = ", ".join("?" for _ in campos)
    conn.execute(
        f"INSERT OR REPLACE INTO {tabela} ({', '.join(campos)}) VALUES ({placeholders})",
        valores,
    )


# --------------------------------------------------------------- proposições --

_CAMPOS_PROPOSICAO = [
    "chave", "casa", "id_externo", "sigla_tipo", "numero", "ano", "ementa",
    "temas", "texto_inteiro_teor", "data_apresentacao", "autores", "url_origem",
    "url_inteiro_teor", "ia_disponivel", "fonte_classificacao", "relevante",
    "resumo", "o_que_muda", "justificativa_relevancia", "areas_impactadas",
    "tipo_impacto", "abrangencia", "nivel_impacto", "ultima_tramitacao_data",
    "ultima_tramitacao_descricao", "situacao_codigo", "orgao_atual",
]


def _chave(casa: str, id_externo) -> str:
    return f"{casa}:{id_externo}"


def ja_processada(casa: str, id_externo) -> bool:
    return _ja_visto(conn_chave=_chave(casa, id_externo), tabela="proposicoes")


def salvar(registro: dict) -> None:
    registro = dict(registro)
    registro["chave"] = _chave(registro["casa"], registro["id_externo"])
    with _connect() as conn:
        _gravar(conn, "proposicoes", _CAMPOS_PROPOSICAO, registro)


def atualizar_tramitacao(casa: str, id_externo, dados: dict) -> None:
    """Atualiza só os campos de tramitação de uma proposição já salva."""
    campos = ["ultima_tramitacao_data", "ultima_tramitacao_descricao",
              "situacao_codigo", "orgao_atual"]
    set_clause = ", ".join(f"{c} = ?" for c in campos)
    valores = [dados.get(c) for c in campos] + [_chave(casa, id_externo)]
    with _connect() as conn:
        conn.execute(f"UPDATE proposicoes SET {set_clause} WHERE chave = ?", valores)


def listar_recentes(limite: int = 5000) -> list[sqlite3.Row]:
    with _connect() as conn:
        conn.row_factory = sqlite3.Row
        return conn.execute(
            "SELECT * FROM proposicoes ORDER BY data_apresentacao DESC LIMIT ?", (limite,)
        ).fetchall()


# ------------------------------------------------------------------ notícias --

_CAMPOS_NOTICIA = [
    "chave", "fonte", "id_externo", "titulo", "resumo", "texto_integral",
    "data_publicacao", "url_origem", "autor", "ia_disponivel",
    "fonte_classificacao", "relevante", "justificativa_relevancia", "resumo_ia",
    "o_que_muda", "areas_impactadas", "tipo_impacto", "nivel_impacto",
]


def _chave_noticia(fonte: str, id_externo: str) -> str:
    return f"{fonte}:{id_externo}"


def ja_processada_noticia(fonte: str, id_externo: str) -> bool:
    return _ja_visto(conn_chave=_chave_noticia(fonte, id_externo), tabela="noticias")


def salvar_noticia(registro: dict) -> None:
    registro = dict(registro)
    registro["chave"] = _chave_noticia(registro["fonte"], registro["id_externo"])
    with _connect() as conn:
        _gravar(conn, "noticias", _CAMPOS_NOTICIA, registro)


def listar_noticias_recentes(limite: int = 2000) -> list[sqlite3.Row]:
    with _connect() as conn:
        conn.row_factory = sqlite3.Row
        return conn.execute(
            "SELECT * FROM noticias ORDER BY data_publicacao DESC LIMIT ?", (limite,)
        ).fetchall()


# -------------------------------------------------------------------- agenda --

_CAMPOS_AGENDA = [
    "chave", "autoridade", "cargo", "orgao", "id_externo", "data", "horario",
    "titulo", "detalhamento", "local", "participantes", "url_origem",
    "ia_disponivel", "fonte_classificacao", "relevante",
    "justificativa_relevancia", "resumo_ia", "o_que_muda", "areas_impactadas",
    "tipo_impacto", "nivel_impacto",
]


def _chave_agenda(autoridade: str, id_externo: str) -> str:
    return f"{autoridade}:{id_externo}"


def ja_processado_evento(autoridade: str, id_externo: str) -> bool:
    return _ja_visto(conn_chave=_chave_agenda(autoridade, id_externo), tabela="eventos_agenda")


def salvar_evento_agenda(registro: dict) -> None:
    registro = dict(registro)
    # Agenda NUNCA é classificada por palavra-chave — instrução explícita do
    # usuário em 04/12/2026, depois de eu ter feito exatamente isso: 48
    # compromissos receberam nível por regra de termo e outros 308 foram
    # descartados por não casarem com termo nenhum. O registro do e-Agendas é
    # de uma linha e diz quem se reuniu com quem; decidir impacto a partir da
    # presença de uma palavra nele é adivinhar, e some com encontro que
    # importa só porque a empresa não estava na lista (foi o caso da Vertex).
    # A trava é aqui, no caminho de gravação, para não depender de disciplina.
    if registro.get("fonte_classificacao") == "triagem":
        raise ValueError(
            "agenda não aceita classificação por triagem de palavra-chave; "
            "leia o compromisso ou deixe como 'pendente'")
    registro["chave"] = _chave_agenda(registro["autoridade"], registro["id_externo"])
    with _connect() as conn:
        _gravar(conn, "eventos_agenda", _CAMPOS_AGENDA, registro)


# -------------------------------------------------------------- descarte --
#
# Política de retenção pedida pelo usuário em 27/11/2026: ler tudo, guardar só
# o que é do setor. É diferente do filtro de tema que foi removido — lá o
# descarte era *antes* de ler e ninguém sabia o que tinha sido perdido; aqui é
# *depois* da leitura, com o motivo registrado e o item contável.
#
# O que fica do item descartado é a chave, o título e o motivo. O que vai embora
# é o peso: o texto integral do PDF, que são dezenas de milhares de caracteres
# por proposição e é o que faz o banco crescer.


def descartar(tabela: str, chave: str, motivo: str) -> None:
    """Move um item classificado para a lista de descartados."""
    tabela = _checar_tabela(tabela)
    coluna_titulo = "ementa" if tabela == "proposicoes" else "titulo"
    with _connect() as conn:
        linha = conn.execute(
            f"SELECT {coluna_titulo} AS titulo, nivel_impacto FROM {tabela} WHERE chave = ?",
            (chave,),
        ).fetchone()
        if linha is None:
            return
        conn.execute(
            "INSERT OR REPLACE INTO descartados (chave, tabela, titulo, nivel_impacto, motivo) "
            "VALUES (?, ?, ?, ?, ?)",
            (chave, tabela, (linha[0] or "")[:300], linha[1], motivo),
        )
        conn.execute(f"DELETE FROM {tabela} WHERE chave = ?", (chave,))


def contar_descartados() -> int:
    with _connect() as conn:
        return conn.execute("SELECT COUNT(*) FROM descartados").fetchone()[0]


# ---------------------------------------------------------------- pendentes --
#
# Item gravado com fonte_classificacao = 'pendente' é o que foi coletado mas
# não pôde ser lido — sem provedor de IA configurado, ou a leitura falhou. Como
# o dedupe é por chave, uma coleta seguinte nunca voltaria nele sozinha; estas
# duas funções são o que permite reler o atraso depois
# (main.py --classificar-pendentes).

_TABELAS = ("proposicoes", "noticias", "eventos_agenda", "editais")


def _checar_tabela(tabela: str) -> str:
    if tabela not in _TABELAS:
        raise ValueError(f"tabela desconhecida: {tabela!r} (use uma de {_TABELAS})")
    return tabela


def listar_pendentes(tabela: str, limite: int = 1000) -> list[sqlite3.Row]:
    with _connect() as conn:
        conn.row_factory = sqlite3.Row
        return conn.execute(
            f"SELECT * FROM {_checar_tabela(tabela)} "
            "WHERE fonte_classificacao = 'pendente' OR fonte_classificacao IS NULL "
            "LIMIT ?", (limite,)
        ).fetchall()


def contar_pendentes() -> dict[str, int]:
    with _connect() as conn:
        return {
            t: conn.execute(
                f"SELECT COUNT(*) FROM {t} "
                "WHERE fonte_classificacao = 'pendente' OR fonte_classificacao IS NULL"
            ).fetchone()[0]
            for t in _TABELAS
        }


def listar_eventos_recentes(limite: int = 2000) -> list[sqlite3.Row]:
    with _connect() as conn:
        conn.row_factory = sqlite3.Row
        return conn.execute(
            "SELECT * FROM eventos_agenda ORDER BY data DESC, horario DESC LIMIT ?", (limite,)
        ).fetchall()


# -------------------------------------------------------------------- editais --

_CAMPOS_EDITAL = [
    "chave", "fonte", "id_externo", "titulo", "descricao", "tema", "situacao",
    "publico_alvo", "tipo_oportunidade", "contrapartida", "data_publicacao",
    "prazo", "vigencia_inicio", "vigencia_fim", "url_origem", "ia_disponivel",
    "fonte_classificacao", "relevante", "justificativa_relevancia", "resumo_ia",
    "o_que_muda", "areas_impactadas", "tipo_impacto", "nivel_impacto",
]


def _chave_edital(fonte: str, id_externo: str) -> str:
    return f"{fonte}:{id_externo}"


def ja_processado_edital(fonte: str, id_externo: str) -> bool:
    return _ja_visto(conn_chave=_chave_edital(fonte, id_externo), tabela="editais")


def salvar_edital(registro: dict) -> None:
    registro = dict(registro)
    registro["chave"] = _chave_edital(registro["fonte"], registro["id_externo"])
    with _connect() as conn:
        _gravar(conn, "editais", _CAMPOS_EDITAL, registro)


def listar_editais_recentes(limite: int = 2000) -> list[sqlite3.Row]:
    """Ordena por prazo: o que fecha primeiro aparece primeiro, e o que já não
    tem prazo (encerrado ou sem data) vai para o fim."""
    with _connect() as conn:
        conn.row_factory = sqlite3.Row
        return conn.execute(
            "SELECT * FROM editais "
            "ORDER BY CASE WHEN prazo IS NULL OR prazo = '' THEN 1 ELSE 0 END, "
            "prazo ASC, data_publicacao DESC LIMIT ?", (limite,)
        ).fetchall()
