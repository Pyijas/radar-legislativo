// Registro de proposição + painel de detalhe — compartilhado entre
// index.html (dashboard do Brasil) e salvos.html. Depende de helpers.js
// (esc/estaSalvo/alternarSalvo) já carregado antes.
//
// Uso: RadarModal.setDados(DADOS) uma vez com o array de PLs da página,
// depois RadarModal.itemHtml(d) pra montar o registro e
// RadarModal.ligarCliquesGrid(container) pra ligar os cliques.
'use strict';

const RadarModal = (function () {
  let PORID = new Map();

  const ico = (nome) => '<svg class="ico"><use href="#ico-' + nome + '"/></svg>';

  function setDados(dados) {
    PORID = new Map((dados || []).map(function (d) { return [d.id, d]; }));
  }

  function metaHtml(d, completo) {
    const meta = [];
    if (d.casaLabel) meta.push('<span>' + ico('instituicao') + esc(d.casaLabel) + '</span>');
    if (d.data) meta.push('<span>' + ico('calendario') + esc(d.data) + '</span>');
    if (d.orgao) meta.push('<span>' + ico('local') + esc(d.orgao) + '</span>');
    if (d.tramitacaoData) {
      const rotulo = completo && d.tramitacaoDesc
        ? esc(d.tramitacaoDesc) + ' — ' + esc(d.tramitacaoData)
        : esc(d.tramitacaoData);
      const tit = !completo && d.tramitacaoDesc ? ' title="' + esc(d.tramitacaoDesc) + '"' : '';
      meta.push('<span' + tit + '>' + ico('fluxo') + rotulo + '</span>');
    }
    return meta.join('');
  }

  function itemHtml(d, i) {
    const nivel = d.nivel || 'sem';
    const tags = d.areas.map(function (a) {
      return '<button class="tag" data-area="' + esc(a) + '">' + esc(a) + '</button>';
    }).join('');
    const salvo = estaSalvo(d.id);
    return '' +
      '<article class="item" data-id="' + esc(d.id) + '" style="--i:' + (i || 0) + '">' +
        '<div class="item-title">' +
          '<a href="' + esc(d.url) + '" target="_blank" rel="noopener">' + esc(d.pl) + '</a>' +
        '</div>' +
        '<div class="item-head-right">' +
          '<button class="star-btn ' + (salvo ? 'ativo' : '') + '" data-star="' + esc(d.id) + '" ' +
            'title="' + (salvo ? 'Remover dos salvos' : 'Salvar') + '" ' +
            'aria-label="' + (salvo ? 'Remover dos salvos' : 'Salvar') + '">' + ico('estrela') + '</button>' +
          '<span class="badge ' + nivel + '">' + esc(d.nivel || 'sem leitura') + '</span>' +
          seloProcedencia(d.fonte) +
          seloEtapa(d) +
        '</div>' +
        '<div class="item-meta">' + metaHtml(d, false) + '</div>' +
        '<p class="resumo clamp">' + esc(d.resumo) + '</p>' +
        (tags ? '<div class="item-foot"><div class="tags">' + tags + '</div></div>' : '') +
      '</article>';
  }

  const modalEl = {
    badge: document.getElementById('modalBadge'),
    star: document.getElementById('modalStar'),
    titulo: document.getElementById('modalTitulo'),
    meta: document.getElementById('modalMeta'),
    leituraWrap: document.getElementById('modalLeituraWrap'),
    resumoWrap: document.getElementById('modalResumoWrap'),
    resumo: document.getElementById('modalResumo'),
    mudaWrap: document.getElementById('modalMudaWrap'),
    muda: document.getElementById('modalMuda'),
    justWrap: document.getElementById('modalJustWrap'),
    just: document.getElementById('modalJust'),
    ementaWrap: document.getElementById('modalEmentaWrap'),
    ementa: document.getElementById('modalEmenta'),
    trilha: document.getElementById('modalTrilha'),
    trilhaPassos: document.getElementById('modalTrilhaPassos'),
    trilhaNota: document.getElementById('modalTrilhaNota'),
    situacaoWrap: document.getElementById('modalSituacaoWrap'),
    situacao: document.getElementById('modalSituacao'),
    proveniencia: document.getElementById('modalProveniencia'),
    links: document.getElementById('modalLinks'),
    areasWrap: document.getElementById('modalAreasWrap'),
    areas: document.getElementById('modalAreas'),
    tiposWrap: document.getElementById('modalTiposWrap'),
    tipos: document.getElementById('modalTipos'),
    abrangenciaWrap: document.getElementById('modalAbrangenciaWrap'),
    abrangencia: document.getElementById('modalAbrangencia'),
    autoresWrap: document.getElementById('modalAutoresWrap'),
    autores: document.getElementById('modalAutores'),
  };
  const elModalBackdrop = document.getElementById('modalBackdrop');
  const elModalClose = document.getElementById('modalClose');
  let ultimoFoco = null;

  function sincronizarEstrela(id, ativo) {
    document.querySelectorAll('[data-star="' + CSS.escape(id) + '"]').forEach(function (node) {
      node.classList.toggle('ativo', ativo);
      node.title = ativo ? 'Remover dos salvos' : 'Salvar';
      node.setAttribute('aria-label', node.title);
      if (ativo) {
        // reinicia a animação mesmo se a classe já estiver lá
        node.classList.remove('acabou-de-salvar');
        void node.offsetWidth;
        node.classList.add('acabou-de-salvar');
      } else {
        node.classList.remove('acabou-de-salvar');
      }
    });
  }

  function mostrar(wrap, condicao, alvo, texto) {
    if (!wrap) return;
    wrap.hidden = !condicao;
    if (condicao && alvo) alvo.textContent = texto;
  }

  // Diz de onde saiu a classificação: ler o projeto inteiro e ler só a ementa
  // dão leituras de qualidade muito diferente, e quem usa o painel precisa
  // saber qual das duas está vendo antes de confiar no nível de impacto.
  function provenienciaTexto(d) {
    const extraido = d.charsTexto > 0
      ? 'O Python extraiu ' + (d.charsTexto >= 1000
          ? '~' + Math.round(d.charsTexto / 1000) + ' mil' : d.charsTexto) + ' caracteres do PDF.'
      : 'O inteiro teor não pôde ser extraído do PDF.';

    if (d.fonte === 'ia') return extraido + ' Lido e classificado por IA.';
    if (d.fonte === 'manual') {
      return extraido + ' Lido e classificado à mão, não pelo pipeline — '
           + 'a leitura é de quem escreveu, não de um modelo.';
    }
    if (d.fonte === 'triagem') {
      return extraido + ' Nível atribuído por correspondência de termos, sem leitura '
           + 'detalhada: confira o texto antes de decidir.';
    }
    return extraido + ' Ainda não lida: ninguém avaliou o impacto, por isso não há nível aqui.';
  }

  function linksHtml(d) {
    const links = [];
    if (d.url) {
      links.push('<a href="' + esc(d.url) + '" target="_blank" rel="noopener">'
               + ico('instituicao') + 'Ficha de tramitação</a>');
    }
    if (d.urlTexto) {
      links.push('<a href="' + esc(d.urlTexto) + '" target="_blank" rel="noopener">'
               + ico('doc') + 'Inteiro teor (PDF)</a>');
    }
    return links.join('');
  }

  const ETAPAS = window.RADAR_ETAPAS || [];

  // Rótulo curto para a lista: só o nome da etapa, que é o que cabe ali.
  function seloEtapa(d) {
    if (!d.etapaRotulo) return '';
    const classe = d.etapa === 'encerrada' ? ' encerrada'
                 : d.etapa === 'lei' ? ' lei' : '';
    return '<span class="etapa' + classe + '" title="' + esc(d.etapaDescricao || '') + '">'
         + esc(d.etapaRotulo) + '</span>';
  }

  // A trilha completa, no detalhe. Passo anterior fica preenchido, o atual
  // marcado, os seguintes apagados — a leitura é "quanto já andou".
  function pintarTrilha(d) {
    if (!d.etapaRotulo) {
      // Sem etapa reconhecida não se inventa posição: mostra só o aviso.
      modalEl.trilha.hidden = !d.tramitacaoDesc;
      modalEl.trilhaPassos.innerHTML = '';
      modalEl.trilhaNota.textContent = d.tramitacaoDesc
        ? 'Etapa não identificada a partir da situação oficial “' + d.tramitacaoDesc + '”.'
        : '';
      return;
    }
    modalEl.trilha.hidden = false;

    if (d.etapa === 'encerrada') {
      modalEl.trilhaPassos.innerHTML =
        '<li class="passo encerrada atual"><span class="bolha"></span>'
        + '<span class="rotulo">Encerrada</span></li>';
    } else {
      modalEl.trilhaPassos.innerHTML = ETAPAS.map(function (e, i) {
        const estado = i < d.etapaIndice ? 'feito' : i === d.etapaIndice ? 'atual' : 'futuro';
        return '<li class="passo ' + estado + '" title="' + esc(e.descricao) + '">'
             + '<span class="bolha"></span><span class="rotulo">' + esc(e.rotulo) + '</span></li>';
      }).join('');
    }

    const partes = [];
    if (d.etapaDescricao) partes.push(d.etapaDescricao + '.');
    if (d.tramitacaoDesc) partes.push('Situação oficial: “' + d.tramitacaoDesc + '”');
    if (d.orgao) partes.push('em ' + d.orgao);
    if (d.tramitacaoData) partes.push('desde ' + d.tramitacaoData);
    modalEl.trilhaNota.textContent = partes.join(' ').replace(' em ', ', em ').replace(' desde ', ', desde ') + '.';
  }

  function abrirModal(d) {
    ultimoFoco = document.activeElement;
    const nivel = d.nivel || 'sem';
    modalEl.badge.className = 'badge ' + nivel;
    modalEl.badge.textContent = d.nivel || 'sem leitura';
    modalEl.titulo.innerHTML = '<a href="' + esc(d.url) + '" target="_blank" rel="noopener">' + esc(d.pl) + '</a>';
    modalEl.meta.innerHTML = metaHtml(d, true);
    pintarTrilha(d);

    // "O que o projeto faz" só se houver resumo da IA; sem IA o `resumo` que
    // vem do report.py é a própria ementa, e repetir a ementa aqui e no bloco
    // de ementa oficial logo abaixo não informa nada.
    const temResumo = !!d.resumo && d.resumo !== d.ementa;
    mostrar(modalEl.resumoWrap, temResumo, modalEl.resumo, d.resumo);
    mostrar(modalEl.mudaWrap, !!d.oQueMuda, modalEl.muda, d.oQueMuda);
    mostrar(modalEl.justWrap, !!d.justificativa, modalEl.just, d.justificativa);
    modalEl.leituraWrap.hidden = !(temResumo || d.oQueMuda || d.justificativa);

    // Sem leitura da IA a ementa é tudo que existe, então abre expandida;
    // com leitura ela é só a conferência do texto oficial, e fica recolhida.
    mostrar(modalEl.ementaWrap, !!d.ementa, modalEl.ementa, d.ementa);
    if (d.ementa) modalEl.ementaWrap.open = !temResumo;

    const situacao = [d.tramitacaoDesc, d.orgao].filter(Boolean).join(' · ');
    mostrar(modalEl.situacaoWrap, !!situacao, modalEl.situacao,
            situacao + (d.tramitacaoData ? ' (' + d.tramitacaoData + ')' : ''));

    modalEl.proveniencia.textContent = provenienciaTexto(d);
    modalEl.links.innerHTML = linksHtml(d);

    if (d.areas.length) {
      modalEl.areasWrap.hidden = false;
      modalEl.areas.innerHTML = d.areas.map(function (a) {
        return '<button class="tag" data-area="' + esc(a) + '">' + esc(a) + '</button>';
      }).join('');
      modalEl.areas.querySelectorAll('.tag').forEach(function (node) {
        node.addEventListener('click', function () {
          fecharModal();
          if (window.__filtrarPorArea) window.__filtrarPorArea(node.dataset.area);
        });
      });
    } else modalEl.areasWrap.hidden = true;

    if (d.tipos.length) {
      modalEl.tiposWrap.hidden = false;
      modalEl.tipos.innerHTML = d.tipos.map(function (t) { return '<span class="tag">' + esc(t) + '</span>'; }).join('');
    } else modalEl.tiposWrap.hidden = true;

    if (d.abrangencia) { modalEl.abrangenciaWrap.hidden = false; modalEl.abrangencia.textContent = d.abrangencia; }
    else modalEl.abrangenciaWrap.hidden = true;

    if (d.autores) { modalEl.autoresWrap.hidden = false; modalEl.autores.textContent = d.autores; }
    else modalEl.autoresWrap.hidden = true;

    const salvo = estaSalvo(d.id);
    modalEl.star.classList.toggle('ativo', salvo);
    modalEl.star.title = salvo ? 'Remover dos salvos' : 'Salvar';
    modalEl.star.onclick = function () {
      const ativo = alternarSalvo(d.id);
      modalEl.star.classList.toggle('ativo', ativo);
      modalEl.star.title = ativo ? 'Remover dos salvos' : 'Salvar';
      sincronizarEstrela(d.id, ativo);
      if (window.__aoMudarSalvos) window.__aoMudarSalvos();
    };

    elModalBackdrop.classList.add('open');
    document.body.classList.add('modal-open');
    elModalClose.focus({ preventScroll: true });
  }

  function fecharModal() {
    elModalBackdrop.classList.remove('open');
    document.body.classList.remove('modal-open');
    if (ultimoFoco && ultimoFoco.focus) ultimoFoco.focus({ preventScroll: true });
  }

  elModalClose.addEventListener('click', fecharModal);
  elModalBackdrop.addEventListener('click', function (e) { if (e.target === elModalBackdrop) fecharModal(); });
  document.addEventListener('keydown', function (e) {
    if (e.key === 'Escape' && elModalBackdrop.classList.contains('open')) fecharModal();
  });

  // Delegação única por container: sobrevive a re-render da lista sem
  // precisar religar listener em cada card.
  function ligarCliquesGrid(container) {
    if (container.dataset.ligado) return;
    container.dataset.ligado = '1';
    container.addEventListener('click', function (e) {
      const tag = e.target.closest('.tag');
      if (tag && container.contains(tag)) {
        e.stopPropagation();
        if (window.__filtrarPorArea) window.__filtrarPorArea(tag.dataset.area);
        return;
      }
      const star = e.target.closest('[data-star]');
      if (star && container.contains(star)) {
        e.stopPropagation();
        const id = star.dataset.star;
        const ativo = alternarSalvo(id);
        sincronizarEstrela(id, ativo);
        if (window.__aoMudarSalvos) window.__aoMudarSalvos();
        return;
      }
      if (e.target.closest('a')) return;
      const item = e.target.closest('.item');
      if (!item) return;
      const d = PORID.get(item.dataset.id);
      if (d) abrirModal(d);
    });
  }

  return {
    setDados: setDados,
    itemHtml: itemHtml,
    ligarCliquesGrid: ligarCliquesGrid,
    abrirModal: abrirModal,
    fecharModal: fecharModal,
  };
})();
