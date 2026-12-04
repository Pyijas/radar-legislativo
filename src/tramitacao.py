"""
Traduz a situação oficial de uma proposição para uma etapa do processo
legislativo, para o painel conseguir mostrar onde o projeto está.

O problema: "Aguardando Chancela e Publicação do Despacho" é texto correto e
completamente opaco para quem não trabalha na Casa. O painel mostrava isso cru.
Aqui cada situação vira uma de seis etapas, e o texto oficial continua
aparecendo ao lado — a etapa orienta, não substitui.

O CAMINHO DE UM PROJETO DE LEI
------------------------------
    apresentada → comissões → plenário → outra casa → sanção → lei

Um PL nasce numa casa (Câmara ou Senado), passa pelas comissões temáticas, vai
a plenário, segue para a casa revisora, onde repete o ciclo, e só então vai à
sanção presidencial. Se a casa revisora emendar, volta à de origem. O painel
não tenta representar esse vaivém: mostra a etapa atual, que é o que importa
para saber se dá tempo de agir.

Fora da trilha existe o estado **encerrada** — arquivada, retirada pelo autor,
vetada, prejudicada, devolvida. Não é uma etapa adiante, é o fim da linha, e
por isso aparece separado.

COMO O MAPA FOI FEITO
---------------------
Câmara: por **código** de situação, não por texto. São as 99 situações de
/referencias/situacoesProposicao, lidas em 04/12/2026. Código é estável; o
texto da descrição muda sem aviso.

Senado: o /processo não devolve código de situação, só texto livre
("AGUARDANDO DESPACHO", "AGUARDANDO DESIGNAÇÃO DO RELATOR"). Aí não há
alternativa senão casar por expressão, e o mapa é por isso mais frágil desse
lado. O mesmo caminho por texto atende a Câmara quando a API devolve
`codSituacao` nulo, o que acontece com proposição recém-protocolada: nesses
casos só vem `descricaoTramitacao`.

Situação que não casa com nada vira etapa `None`, e o painel diz "etapa não
identificada" em vez de chutar — errar a etapa é pior que não mostrá-la,
porque induz a achar que há prazo quando não há.

Ficam de fora de propósito as situações do Conselho de Ética (instauração,
defesa escrita, instrução probatória, notificação do representado), o envio ao
TCU e a tramitação suspensa. Não são etapas de projeto de lei — pertencem a
representações e a processos disciplinares, e encaixá-las na trilha daria uma
posição falsa.
"""
from __future__ import annotations

# Ordem da trilha. O índice é o que o painel usa para preencher a barra.
ETAPAS = [
    ("apresentada", "Apresentada", "Protocolada e aguardando distribuição"),
    ("comissoes", "Comissões", "Em análise nas comissões temáticas"),
    ("plenario", "Plenário", "Pronta para votação no plenário da casa"),
    ("outra_casa", "Casa revisora", "Enviada à outra casa do Congresso"),
    ("sancao", "Sanção", "Aprovada; aguardando o Executivo"),
    ("lei", "Lei", "Transformada em norma jurídica"),
]
ETAPA_INDICE = {chave: i for i, (chave, _, _) in enumerate(ETAPAS)}

ENCERRADA = ("encerrada", "Encerrada", "Arquivada, retirada, vetada ou prejudicada")

# --- Câmara, por código de situação ----------------------------------------
_CAMARA = {
    "apresentada": [
        906,   # Aguardando Distribuição
        912,   # Aguardando Leitura e Publicação
        917,   # Aguardando Recebimento
        905, 1110, 1200, 1201, 1210, 1220, 1221, 1223,  # despachos da presidência
        1090, 1091,  # análise, inconstitucionalidade
        1180, 1185,  # coleta e conferência de assinaturas
        927, 925,    # apensação, tramitação conjunta
        933, 936, 932, 1161, 910,
        1383,        # recebido pelo protocolo digital
        1381, 1382,  # análise e despacho da presidência da Câmara
        # publicação e indexação: trâmite de secretaria, o projeto ainda não
        # andou para lugar nenhum
        1000, 1010, 1020, 1030, 1040, 1060, 1080, 1290, 1291, 1302,
    ],
    "comissoes": [
        901, 902, 911,  # comissão temporária
        907, 1170,      # designação de relator
        915, 928,       # parecer
        903, 904, 920,  # deliberação e recursos
        918, 922,       # recurso, vistas
        934, 935,       # despacho de emenda e de substitutivo
        921, 1050, 1052,
        1280,           # comissão em funcionamento
        1295,           # reformulação de parecer
        1296, 1297, 1300,  # comissão especial: eleição, parecer, leitura
        1304,           # relatoria na CMO
        1380,           # elaboração de parecer pelo relator
    ],
    "plenario": [
        924,   # Pronta para Pauta
        929, 1270,  # redação final
        1301,  # interstício regimental — prazo antes da votação
    ],
    "outra_casa": [
        926,         # Aguardando Apreciação pelo Senado Federal
        1293, 1303,  # envio e remessa ao Senado
        1299,        # enviada ao Congresso Nacional
    ],
    "sancao": [
        900,   # Aguardando Autógrafos na Mesa
        1070,  # Aguardando Envio ao Executivo
        1150, 1160,  # sanção
        939,   # apreciação de veto
        1294,  # promulgação
    ],
    "lei": [
        1140,  # Transformado em Norma Jurídica
    ],
    "encerrada": [
        923, 930, 931, 940, 914,  # arquivamento
        950, 1120,  # retirada, devolvida ao autor
        937,        # vetado totalmente
        1222,       # prejudicialidade
        941,        # recusado
        1230, 1260, 1250,  # transformado em outra, desmembrada, inativa
        1285,  # tramitação finalizada
        1292,  # perdeu a eficácia
    ],
}
_POR_CODIGO = {cod: etapa for etapa, codigos in _CAMARA.items() for cod in codigos}

# --- Por expressão, quando não há código ----------------------------------
# Serve ao Senado, cujo /processo só devolve texto livre, e também à Câmara
# nos casos em que a API devolve `codSituacao` nulo — acontece com proposição
# recém-protocolada, em que só vem `descricaoTramitacao`.
# Ordem importa: a primeira que casar vence, então o mais específico vem antes.
_POR_TEXTO = [
    ("lei", ("transformad", "norma jurídica", "sancionad")),
    ("encerrada", ("arquivad", "retirad", "prejudicad", "rejeitad", "vetad")),
    ("sancao", ("sanção", "autógrafo", "remessa à sanção", "envio ao executivo")),
    ("outra_casa", ("remetid", "câmara dos deputados", "casa revisora")),
    ("plenario", ("plenário", "pronta para a pauta", "ordem do dia", "incluída em pauta")),
    ("comissoes", ("relator", "parecer", "comissão", "emendas", "diligência")),
    ("apresentada", ("aguardando despacho", "leitura", "recebimento", "autuação",
                      "apresentação", "chancela", "autorização do despacho",
                      "distribuição", "inconstitucionalidade", "protocolo")),
]


def etapa(casa: str, codigo_situacao=None, texto_situacao: str | None = None):
    """Devolve (chave, rótulo, descrição, índice) da etapa, ou None se a
    situação não casar com nada. `indice` é -1 para 'encerrada', que está fora
    da trilha."""
    chave = None

    if casa == "camara" and codigo_situacao is not None:
        try:
            chave = _POR_CODIGO.get(int(codigo_situacao))
        except (TypeError, ValueError):
            chave = None

    if chave is None and texto_situacao:
        t = texto_situacao.strip().lower()
        for candidata, termos in _POR_TEXTO:
            if any(termo in t for termo in termos):
                chave = candidata
                break

    if chave is None:
        return None
    if chave == "encerrada":
        return (*ENCERRADA, -1)
    for i, (k, rotulo, descricao) in enumerate(ETAPAS):
        if k == chave:
            return (k, rotulo, descricao, i)
    return None
