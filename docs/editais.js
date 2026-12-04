// Chamadas públicas e editais de fomento (editais.html): Finep e EMBRAPII.
// Depende de helpers.js (esc, transicionar, renderKpis) já carregado antes.
//
// Diferente das outras páginas, a ordenação padrão é por prazo e não por
// impacto — num edital a data-limite é o que obriga a decidir. A ordem vem
// pronta do back-end (storage.listar_editais_recentes).
(function () {
  const EDITAIS = window.RADAR_EDITAIS || [];
  const HOJE = new Date().toISOString().slice(0, 10);

  const el = {
    busca: document.getElementById('busca'),
    fNivel: document.getElementById('fNivel'),
    fPrazo: document.getElementById('fPrazo'),
    fFonte: document.getElementById('fFonte'),
    limpar: document.getElementById('limpar'),
    kpis: document.getElementById('kpis'),
    contagem: document.getElementById('contagem'),
    grid: document.getElementById('gridEditais'),
  };

  const ico = (nome) => '<svg class="ico"><use href="#ico-' + nome + '"/></svg>';

  // "Aberto" é prazo no futuro. A situação que a fonte declara não basta:
  // a Finep mantém chamadas marcadas como "Aberta" cujo prazo já passou.
  const aberto = (e) => !!e.prazo && e.prazo >= HOJE;

  function diasRestantes(prazo) {
    const ms = new Date(prazo + 'T00:00:00') - new Date(HOJE + 'T00:00:00');
    return Math.round(ms / 86400000);
  }

  function selo(e) {
    if (!e.prazo) return '<span class="prazo sem">sem prazo informado</span>';
    if (!aberto(e)) return '<span class="prazo fechado">' + ico('calendario') + 'encerrado em ' + esc(e.prazo) + '</span>';
    const d = diasRestantes(e.prazo);
    const urgente = d <= 30 ? ' urgente' : '';
    const texto = d === 0 ? 'fecha hoje' : d === 1 ? 'fecha amanhã' : 'faltam ' + d + ' dias';
    return '<span class="prazo aberto' + urgente + '">' + ico('calendario') + texto + ' · ' + esc(e.prazo) + '</span>';
  }

  function cardEdital(e, i) {
    const metas = [e.tema, e.publicoAlvo, e.tipoOportunidade, e.contrapartida && 'contrapartida ' + e.contrapartida]
      .filter(Boolean)
      .map(t => '<span class="tag">' + esc(t) + '</span>').join('');
    return '<article class="mon-card" data-vt="' + esc(e.id) + '" style="--i:' + i + '">' +
      '<div class="mon-card-topo">' +
        '<span class="orgao">' + esc(e.fonteLabel) + '</span>' +
        '<span class="badge ' + (e.nivel || 'sem') + '">' + esc(e.nivel || 'sem leitura') + '</span>' +
        seloProcedencia(e.fonteClassificacao) +
        '<span class="data">' + esc(e.data || '') + '</span>' +
      '</div>' +
      '<a class="titulo" href="' + esc(e.url) + '" target="_blank" rel="noopener">' + esc(e.titulo) + '</a>' +
      '<div class="edital-prazo">' + selo(e) + '</div>' +
      (e.resumo && e.resumo !== e.titulo ? '<p class="resumo">' + esc(e.resumo) + '</p>' : '') +
      (e.oQueMuda ? '<p class="muda">' + esc(e.oQueMuda) + '</p>' : '') +
      (e.justificativa ? '<p class="justificativa">' + esc(e.justificativa) + '</p>' : '') +
      (metas ? '<div class="tags">' + metas + '</div>' : '') +
    '</article>';
  }

  function filtrar() {
    const busca = el.busca.value.trim().toLowerCase();
    const nivel = el.fNivel.dataset.value;
    const prazo = el.fPrazo.dataset.value;
    const fonte = el.fFonte.value;
    return EDITAIS.filter(e => {
      if (nivel !== 'todos' && (e.nivel || 'sem') !== nivel) return false;
      if (prazo === 'aberto' && !aberto(e)) return false;
      if (fonte !== 'todos' && e.fonte !== fonte) return false;
      if (busca) {
        const alvo = [e.titulo, e.fonteLabel, e.tema, e.publicoAlvo, e.resumo, e.justificativa]
          .filter(Boolean).join(' ').toLowerCase();
        if (!alvo.includes(busca)) return false;
      }
      return true;
    });
  }

  function pintar() {
    const itens = filtrar();
    const abertos = itens.filter(aberto).length;
    renderKpis(el.kpis, itens, ['Chamadas', 'Impacto alto', 'Impacto médio', 'Impacto baixo']);
    el.contagem.innerHTML =
      `<b>${itens.length.toLocaleString('pt-BR')}</b> ${itens.length === 1 ? 'chamada' : 'chamadas'}` +
      (abertos ? ` · <b>${abertos}</b> ainda ${abertos === 1 ? 'aberta' : 'abertas'}` : ' · nenhuma aberta');
    el.grid.innerHTML = itens.length
      ? itens.map((e, i) => cardEdital(e, Math.min(i, 12))).join('')
      : '<div class="vazio">Nenhuma chamada com esses filtros.<br>Use <strong>Limpar</strong> para voltar à lista completa.</div>';
    marcarParaTransicao(el.grid, 24);
  }

  function render() { transicionar(pintar); }

  document.querySelectorAll('.segmented').forEach(seg => {
    seg.addEventListener('click', (ev) => {
      const btn = ev.target.closest('button');
      if (!btn) return;
      seg.dataset.value = btn.dataset.v;
      seg.querySelectorAll('button').forEach(b => b.classList.toggle('active', b === btn));
      render();
    });
  });

  let debounce;
  el.busca.addEventListener('input', () => {
    clearTimeout(debounce);
    debounce = setTimeout(render, 140);
  });
  el.fFonte.addEventListener('change', render);
  el.limpar.addEventListener('click', () => {
    el.busca.value = '';
    el.fFonte.value = 'todos';
    for (const seg of [el.fNivel, el.fPrazo]) {
      seg.dataset.value = 'todos';
      seg.querySelectorAll('button').forEach(b => b.classList.toggle('active', b.dataset.v === 'todos'));
    }
    render();
  });

  atualizarContadorSalvos();
  pintar();
})();
