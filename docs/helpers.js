// Funções compartilhadas por todas as páginas do painel: seleção salva no
// localStorage, escape de HTML (o conteúdo vem do banco e é injetado via
// innerHTML) e o wrapper de transição de estado.
'use strict';

const SALVOS_KEY = 'radar_salvos_v2';

function getSalvos() {
  try { return JSON.parse(localStorage.getItem(SALVOS_KEY) || '[]'); } catch (e) { return []; }
}
function setSalvos(arr) {
  try { localStorage.setItem(SALVOS_KEY, JSON.stringify(arr)); } catch (e) {}
}
function estaSalvo(id) { return getSalvos().includes(id); }
function alternarSalvo(id) {
  let arr = getSalvos();
  if (arr.includes(id)) arr = arr.filter(x => x !== id); else arr.push(id);
  setSalvos(arr);
  atualizarContadorSalvos();
  return arr.includes(id);
}
function atualizarContadorSalvos() {
  const n = getSalvos().length;
  document.querySelectorAll('.contador-salvos').forEach(function (el) { el.textContent = n; });
}
function esc(s) {
  return String(s == null ? '' : s).replace(/[&<>"']/g, function (c) {
    return ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[c];
  });
}

const PREFERE_MENOS_MOVIMENTO = window.matchMedia('(prefers-reduced-motion: reduce)').matches;

// Conta até o valor novo.
//
// Dois cuidados que o caminho ingênuo não tem:
// - o rAF fica guardado no elemento e é cancelado a cada chamada; sem isso,
//   dois filtros em sequência deixam duas animações concorrendo no mesmo
//   dígito e quem termina por último fixa o número da contagem errada;
// - requestAnimationFrame não roda em aba oculta (página aberta em segundo
//   plano, com Cmd+clique ou ao restaurar sessão). Sem a escrita direta e o
//   timer de segurança abaixo, o indicador ficaria parado em zero até o
//   usuário mexer na página.
function animarNumero(elemento, alvo) {
  if (elemento.__raf) cancelAnimationFrame(elemento.__raf);
  if (elemento.__timer) clearTimeout(elemento.__timer);
  elemento.dataset.valor = String(alvo);

  const escrever = (v) => { elemento.textContent = Math.round(v).toLocaleString('pt-BR'); };

  if (PREFERE_MENOS_MOVIMENTO || document.visibilityState !== 'visible') {
    escrever(alvo);
    return;
  }

  const partida = parseInt(elemento.textContent.replace(/\D/g, '') || '0', 10);
  const inicio = performance.now();
  function passo(agora) {
    const t = Math.min(1, (agora - inicio) / 620);
    escrever(partida + (alvo - partida) * (1 - Math.pow(1 - t, 4)));
    elemento.__raf = t < 1 ? requestAnimationFrame(passo) : null;
  }
  elemento.__raf = requestAnimationFrame(passo);
  elemento.__timer = setTimeout(function () {
    if (elemento.__raf) { cancelAnimationFrame(elemento.__raf); elemento.__raf = null; }
    if (elemento.dataset.valor === String(alvo)) escrever(alvo);
  }, 800);
}

// Faixa de indicadores no topo das páginas. `rotulos` traz os quatro textos
// na ordem total, alto, médio, baixo.
function renderKpis(container, itens, rotulos) {
  const porNivel = { alto: 0, "médio": 0, baixo: 0 };
  for (const d of itens) if (d.nivel in porNivel) porNivel[d.nivel]++;
  const valores = [itens.length, porNivel.alto, porNivel["médio"], porNivel.baixo];
  const classes = ['', 'alto', 'medio', 'baixo'];

  if (!container.dataset.pronto) {
    container.innerHTML = classes.map(function (cls, i) {
      return '<div class="kpi ' + cls + '">' +
        '<span class="n" data-i="' + i + '">0</span>' +
        '<span class="l">' + esc(rotulos[i]) + '</span></div>';
    }).join('');
    container.dataset.pronto = '1';
  }
  valores.forEach(function (n, i) {
    animarNumero(container.querySelector('[data-i="' + i + '"]'), n);
  });
}

// Nome de transição por registro, para que os itens que sobrevivem a um
// filtro deslizem até a posição nova em vez de piscar. O nome tem que ser um
// identificador CSS válido e único na página — o id vem do banco no formato
// "BR:camara:2646662", então vira "vt-BR-camara-2646662".
function nomeTransicao(id) {
  return 'vt-' + String(id).replace(/[^a-zA-Z0-9_-]/g, '-');
}

// Aplica os nomes só nos elementos realmente visíveis e limpa o resto:
// manter centenas de view-transition-name vivos deixa a transição pesada.
function marcarParaTransicao(container, limite) {
  if (PREFERE_MENOS_MOVIMENTO || !document.startViewTransition) return;
  const filhos = container.children;
  for (let i = 0; i < filhos.length; i++) {
    const el = filhos[i];
    const id = el.dataset.vt || el.dataset.id;
    el.style.viewTransitionName = (id && i < (limite || 24)) ? nomeTransicao(id) : '';
  }
}

// Troca de estado (filtro, seleção de data) com crossfade nativo.
// Quando o usuário clica rápido, uma transição interrompe a anterior e a
// API rejeita as promises da abortada — sem estes catch isso vira
// "Uncaught (in promise) InvalidStateError" no console, mesmo com a tela
// atualizando normalmente.
function transicionar(pintar) {
  if (PREFERE_MENOS_MOVIMENTO || !document.startViewTransition) {
    pintar();
    return;
  }
  const t = document.startViewTransition(pintar);
  t.ready.catch(function () {});
  t.finished.catch(function () {});
  t.updateCallbackDone.catch(function () {});
}


// Selo de procedência da classificação. Só aparece quando a leitura foi
// parcial ou não houve leitura — item lido de verdade não precisa de aviso.
// Ver `fonte_classificacao` em src/storage.py.
function seloProcedencia(fonte) {
  if (fonte === 'triagem') {
    return '<span class="proc triagem" title="Nível atribuído por correspondência de termos, ' +
           'sem leitura detalhada">triagem</span>';
  }
  if (fonte === 'manual') {
    return '<span class="proc manual" title="Classificado à mão, não pelo pipeline de IA">' +
           'leitura manual</span>';
  }
  if (!fonte || fonte === 'pendente') {
    return '<span class="proc pendente" title="Coletado, mas ainda não lido">não lido</span>';
  }
  return '';
}
