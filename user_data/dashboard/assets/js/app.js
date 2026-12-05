/* AZURA QUANT - Live-Only SPA Controller, Directional Whoosh Router, Sliding Nav, Keyboard Shortcuts & Emergency Modal */
import { fetchBenchmark, fetchDeskData, postCancelOrder, postEmergencyClose, postLogout } from './api.js?v=20261205b';
import { esc, fmtAge, fmtCountdown, fmtPrice, fmtUsdt, fmtUtcShort } from './format.js?v=20261205b';
import { renderOverview } from './views/overview.js?v=20261205b';
import { renderMarket } from './views/market.js?v=20261205b';
import { renderLedger } from './views/ledger.js?v=20261205b';
import { renderBenchmark } from './views/benchmark.js?v=20261205b';

const VALID_VIEWS = ['overview', 'market', 'ledger', 'benchmark'];

function initialViewFromPath() {
  const p = window.location.pathname.toLowerCase();
  if (p.includes('benchmark')) return 'benchmark';
  if (p.includes('market')) return 'market';
  if (p.includes('ledger')) return 'ledger';
  return 'overview';
}

function resolveActiveModel(d) {
  const am = d?.active_model || {};
  const name = am.name || d?.strategy || 'ApexDualAlpha_Omni_V35R2_LiveReady';
  let shortLabel = am.short_label;
  if (!shortLabel) {
    const m = String(name).match(/V(\d+)(?:[_-]?R(\d+))?/i);
    shortLabel = m ? (m[2] ? `V${m[1]}-R${m[2]}` : `V${m[1]}`) : 'V35-R2';
  }
  const displayName = am.display_name || `Apex Omni ${shortLabel}`;
  const nlVersion = am.news_layer_version || d?.news_sentiment?.screened_intelligence?.nl_version || 'NL-V3.1';
  return {
    name,
    shortLabel,
    displayName,
    nlVersion,
    executionMode: am.execution_mode || 'Live Real Funds',
    exchange: am.exchange || 'Bybit Linear Futures',
    marginMode: am.margin_mode || 'Isolated',
    timeframe: am.timeframe || '1H / 4H',
    whitelistCount: Number(am.whitelist_count || (d?.config?.whitelist || []).length || 8),
    maxOpenTrades: Number(am.max_open_trades || d?.config?.max_open_trades || 8),
  };
}

const initialView = initialViewFromPath();

const state = {
  view: initialView,
  prevViewIdx: VALID_VIEWS.indexOf(initialView),
  mode: 'live',
  data: null,
  benchmark: null,
  loading: true,
  error: null,
  selectedPair: 'BTC/USDT:USDT',
  selectedTf: '1h',
  showAllCandidates: false,
  newsFilter: 'top',
  showAllNews: false,
  ledgerFilters: { pair: 'ALL', side: 'ALL', outcome: 'ALL', search: '', month: '', page: 1 },
  benchState: { dataset: 'holdout_oos', pair: 'ALL', side: 'ALL', search: '', page: 1 },
  activeViewHandle: null,
  pendingEmergency: null,
  lastTriggerEl: null,
  countdownSec: 0,
  requestSeq: 0,
  hasRenderedInitial: false,
};

const appHeader = document.querySelector('.app-header');
const primaryNav = document.querySelector('.primary-nav');
const navIndicator = document.getElementById('nav-indicator');
const mainEl = document.getElementById('main-content');
const contextStrip = document.getElementById('account-context-strip');
const contextDot = document.getElementById('context-dot');
const contextAccountText = document.getElementById('context-account-text');
const contextModelName = document.getElementById('context-model-name');
const contextEngineMeta = document.getElementById('context-engine-meta');
const contextUpdatedMeta = document.getElementById('context-updated-meta');
const enginePopover = document.getElementById('engine-detail-popover');
const popoverModelTitle = document.getElementById('popover-model-title');
const popoverModelSub = document.getElementById('popover-model-sub');
const popoverStateTag = document.getElementById('popover-state-tag');
const popoverDetailGrid = document.getElementById('popover-detail-grid');
const activeModelPill = document.getElementById('active-model-pill');
const headerModelDot = document.getElementById('header-model-dot');
const headerModelName = document.getElementById('header-model-name');
const footerModelName = document.getElementById('footer-model-name');
const themeBtn = document.getElementById('btn-theme');
const themeLabel = document.getElementById('theme-label');
const refreshBtn = document.getElementById('btn-refresh');
const refreshIcon = refreshBtn?.querySelector('svg');
const logoutBtn = document.getElementById('btn-logout');
const toastEl = document.getElementById('toast-banner');

// Emergency modal DOM
const modalEl = document.getElementById('emergency-modal');
const modalTitle = document.getElementById('modal-title');
const modalDesc = document.getElementById('modal-description');
const modalSummary = document.getElementById('modal-summary');
const modalFeedback = document.getElementById('modal-feedback');
const modalLabel = document.getElementById('modal-confirm-label');
const modalInput = document.getElementById('modal-confirm-input');
const modalSubmit = document.getElementById('modal-submit-btn');
const modalCancel = document.getElementById('modal-cancel-btn');
const modalCloseX = document.getElementById('modal-close-x');
const modalForm = document.getElementById('emergency-form');

let toastTimer = null;
let spinStopTimer = null;

function showToast(msg) {
  if (!toastEl) return;
  toastEl.textContent = msg;
  toastEl.hidden = false;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => {
    toastEl.hidden = true;
  }, 4500);
}

function syncThemeUi() {
  const isDark = document.documentElement.getAttribute('data-theme') === 'dark';
  if (themeLabel) themeLabel.textContent = isDark ? 'Light' : 'Dark';
  if (themeBtn) themeBtn.setAttribute('aria-label', isDark ? 'Switch to light theme' : 'Switch to dark theme');
}

function toggleTheme() {
  const isDark = document.documentElement.getAttribute('data-theme') === 'dark';
  const next = isDark ? 'light' : 'dark';
  if (next === 'dark') document.documentElement.setAttribute('data-theme', 'dark');
  else document.documentElement.removeAttribute('data-theme');
  try { localStorage.setItem('aq_theme', next); } catch (e) {}
  syncThemeUi();
  if (state.data || state.view === 'benchmark') {
    renderActiveView('');
  }
}

function positionNavIndicator() {
  if (!primaryNav || !navIndicator) return;
  const activeTab = primaryNav.querySelector('.nav-tab[aria-current="page"]');
  if (!activeTab || primaryNav.offsetParent === null) {
    navIndicator.style.opacity = '0';
    return;
  }
  window.requestAnimationFrame(() => {
    const navRect = primaryNav.getBoundingClientRect();
    const tabRect = activeTab.getBoundingClientRect();
    const left = tabRect.left - navRect.left;
    const width = tabRect.width;
    if (width <= 0) {
      navIndicator.style.opacity = '0';
      return;
    }
    navIndicator.style.opacity = '1';
    navIndicator.style.transform = `translate3d(${Math.round(left)}px, 0, 0) scaleX(${Math.round(width)})`;
  });
}

function syncHeaderScroll() {
  if (!appHeader) return;
  appHeader.classList.toggle('is-scrolled', window.scrollY > 8);
}

function syncNavUi() {
  document.querySelectorAll('[data-nav]').forEach((el) => {
    const target = el.getAttribute('data-nav');
    if (target === state.view) el.setAttribute('aria-current', 'page');
    else el.removeAttribute('aria-current');
  });
  const titles = {
    overview: 'AZURA QUANT | Live Overview',
    market: 'AZURA QUANT | Market & Chart',
    ledger: 'AZURA QUANT | Trade Ledger',
    benchmark: 'AZURA QUANT | Historical Benchmark',
  };
  document.title = titles[state.view] || 'AZURA QUANT | Live Trading Desk';
  positionNavIndicator();
}

function setEnginePopoverOpen(open) {
  if (!contextStrip || !enginePopover) return;
  contextStrip.setAttribute('aria-expanded', open ? 'true' : 'false');
  enginePopover.hidden = !open;
}

function updateContextStrip() {
  if (!state.data) return;
  const d = state.data;
  const model = resolveActiveModel(d);
  const online = Boolean(d.daemon_pid);
  const health = d.engine_health || {};
  const feeds = health.feeds_age_sec || {};

  if (headerModelName) headerModelName.textContent = model.shortLabel;
  if (footerModelName) footerModelName.textContent = model.displayName;
  if (headerModelDot) {
    headerModelDot.className = `state-dot ${online ? 'state-dot--live' : 'state-dot--offline'}`;
  }
  if (activeModelPill) {
    activeModelPill.title = `${model.displayName} · ${model.exchange}`;
    activeModelPill.setAttribute('aria-label', `Live execution model ${model.displayName}`);
  }

  if (contextDot) {
    contextDot.className = `state-dot ${online ? 'state-dot--online' : 'state-dot--offline'}`;
  }
  if (contextAccountText) {
    contextAccountText.textContent = online ? 'Engine Running' : 'Engine Stopped';
  }
  if (contextModelName) {
    contextModelName.textContent = model.displayName;
  }
  if (contextEngineMeta) {
    contextEngineMeta.textContent = `${model.marginMode} · ${Number(d.open_trades_count || 0)}/${model.maxOpenTrades} Open · ${Number(d.closed_trades_count || 0)} Closed`;
  }
  if (contextUpdatedMeta) {
    contextUpdatedMeta.textContent = `Synced ${fmtUtcShort(d.server_time)} UTC`;
  }

  if (popoverModelTitle) popoverModelTitle.textContent = model.displayName;
  if (popoverModelSub) {
    popoverModelSub.textContent = `${model.exchange} · ${model.marginMode} Margin · ${model.timeframe} (Core-${model.whitelistCount})`;
  }
  if (popoverStateTag) {
    const st = String(health.bot_state || (online ? 'RUNNING' : 'STOPPED')).toUpperCase();
    popoverStateTag.textContent = st;
    popoverStateTag.className = `tag ${online && health.api_reachable ? 'tag--profit' : 'tag--loss'}`;
  }
  if (popoverDetailGrid) {
    const balSrc = d.balance_source === 'bybit_unified_direct' ? 'Bybit Unified Direct' : 'Freqtrade Live API';
    const items = [
      { label: 'Runtime & Process', val: `${health.freqtrade_version ? `Freqtrade ${health.freqtrade_version}` : 'Freqtrade'} · PID ${d.daemon_pid || '--'}` },
      { label: 'Balance Feed', val: balSrc },
      { label: 'Derivatives Feed', val: fmtAge(feeds.derivatives) },
      { label: `News Layer (${model.nlVersion})`, val: fmtAge(feeds.sentiment) },
      { label: 'Supervisor Guard', val: fmtAge(feeds.supervisor) },
      { label: 'Strategy Class ID', val: model.name },
    ];
    popoverDetailGrid.innerHTML = items.map((it) => `
      <div class="popover-item">
        <span class="popover-item-label">${esc(it.label)}</span>
        <span class="popover-item-val mono" title="${esc(it.val)}">${esc(it.val)}</span>
      </div>
    `).join('');
  }
}

function computeTransitionClass(prevIdx, nextIdx) {
  if (prevIdx < 0 || nextIdx < 0 || prevIdx === nextIdx) return 'view-stage--fade';
  return nextIdx > prevIdx ? 'view-stage--whoosh-next' : 'view-stage--whoosh-prev';
}

function renderActiveView(stageClass = '') {
  if (state.activeViewHandle && typeof state.activeViewHandle.destroy === 'function') {
    state.activeViewHandle.destroy();
    state.activeViewHandle = null;
  }

  const effectiveStageClass = stageClass || (!state.hasRenderedInitial ? 'view-stage--fade' : '');

  if (state.view === 'benchmark') {
    if (!state.benchmark) {
      mainEl.innerHTML = `<div class="view-stage ${esc(effectiveStageClass)}">
        <div class="state-box" aria-live="polite">
          <h1 class="state-title">Loading historical benchmark...</h1>
          <p class="state-desc">Fetching verified Core-8 backtest records.</p>
        </div>
      </div>`;
      fetchBenchmark()
        .then((b) => {
          state.benchmark = b;
          if (state.view === 'benchmark') renderActiveView('view-stage--fade');
        })
        .catch((err) => {
          mainEl.innerHTML = `<div class="view-stage view-stage--fade">
            <div class="state-box state-box--error" role="alert">
              <h1 class="state-title">Unable to load benchmark data</h1>
              <p class="state-desc">${esc(err.message)}</p>
              <div><button type="button" id="retry-btn" class="btn">Retry</button></div>
            </div>
          </div>`;
          mainEl.querySelector('#retry-btn')?.addEventListener('click', () => renderActiveView('view-stage--fade'));
        });
      return;
    }
    state.hasRenderedInitial = true;
    state.activeViewHandle = renderBenchmark(mainEl, state.benchmark, {
      benchState: state.benchState,
      stageClass: effectiveStageClass,
      onBenchStateChange(patch) {
        state.benchState = { ...state.benchState, ...patch };
        renderActiveView('');
      },
    });
    return;
  }

  if (!state.data && state.error) {
    mainEl.innerHTML = `<div class="view-stage ${esc(effectiveStageClass)}">
      <div class="state-box state-box--error" role="alert">
        <h1 class="state-title">Unable to reach trading desk API</h1>
        <p class="state-desc">${esc(state.error)}</p>
        <div><button type="button" id="retry-btn" class="btn">Retry Connection</button></div>
      </div>
    </div>`;
    mainEl.querySelector('#retry-btn')?.addEventListener('click', () => refreshDeskData(true));
    return;
  }

  if (!state.data) {
    mainEl.innerHTML = `<div class="view-stage ${esc(effectiveStageClass)}">
      <div class="state-box" aria-live="polite">
        <h1 class="state-title">Loading Live account...</h1>
        <p class="state-desc">Reading balances, open positions, dynamic conviction scores, and Core-8 market telemetry.</p>
      </div>
    </div>`;
    return;
  }

  state.hasRenderedInitial = true;

  if (state.view === 'overview') {
    state.activeViewHandle = renderOverview(mainEl, state.data, {
      stageClass: effectiveStageClass,
      showAllCandidates: state.showAllCandidates,
      onToggleShowAllCandidates() {
        state.showAllCandidates = !state.showAllCandidates;
        renderActiveView('');
      },
      newsFilter: state.newsFilter,
      showAllNews: state.showAllNews,
      onChangeNewsFilter(nextFilter) {
        state.newsFilter = nextFilter;
        state.showAllNews = false;
        renderActiveView('');
      },
      onToggleShowAllNews() {
        state.showAllNews = !state.showAllNews;
        renderActiveView('');
      },
      onInspectPair(pair) {
        if (pair) state.selectedPair = pair;
        navigateTo('market', true);
      },
      onOpenEmergencyModal: openEmergencyModal,
      onNavigate: navigateTo,
    });
  } else if (state.view === 'market') {
    state.activeViewHandle = renderMarket(mainEl, state.data, {
      stageClass: effectiveStageClass,
      selectedPair: state.selectedPair,
      selectedTf: state.selectedTf,
      onSelectPair(pair) {
        state.selectedPair = pair;
        renderActiveView('');
      },
      onSelectTf(tf) {
        state.selectedTf = tf;
        renderActiveView('');
      },
    });
  } else if (state.view === 'ledger') {
    state.activeViewHandle = renderLedger(mainEl, state.data, {
      stageClass: effectiveStageClass,
      filters: state.ledgerFilters,
      onFilterChange(patch) {
        state.ledgerFilters = { ...state.ledgerFilters, ...patch };
        renderActiveView('');
      },
    });
  }
}

async function refreshDeskData(showLoadingState = false, isBackground = false) {
  const reqId = ++state.requestSeq;
  const spinStartedAt = Date.now();
  if (showLoadingState) {
    state.loading = true;
    state.error = null;
  }
  if (!isBackground) {
    if (refreshBtn) refreshBtn.disabled = true;
    if (refreshIcon) {
      clearTimeout(spinStopTimer);
      refreshIcon.classList.add('is-spinning');
    }
  }
  try {
    const res = await fetchDeskData('live');
    if (reqId !== state.requestSeq) return;
    const wasFirstLoad = !state.data;
    state.data = res;
    state.error = null;
    state.loading = false;
    state.countdownSec = Number(res.engine_health?.seconds_to_next_candle || 0);
    updateContextStrip();

    const activeTag = (document.activeElement?.tagName || '').toUpperCase();
    const editingForm = activeTag === 'INPUT' || activeTag === 'SELECT' || activeTag === 'TEXTAREA';
    if (!isBackground) {
      if (state.view !== 'benchmark') {
        renderActiveView(wasFirstLoad ? 'view-stage--fade' : '');
      }
    } else if (!editingForm && state.view === 'overview') {
      renderActiveView('');
    }
  } catch (err) {
    if (reqId !== state.requestSeq) return;
    state.error = err.message || 'Network error';
    state.loading = false;
    if (!state.data && state.view !== 'benchmark') {
      renderActiveView('view-stage--fade');
    } else if (!isBackground) {
      showToast(`Refresh failed: ${state.error}`);
    }
  } finally {
    if (!isBackground && reqId === state.requestSeq) {
      const elapsed = Date.now() - spinStartedAt;
      const minSpinMs = 360;
      const finishSpin = () => {
        if (refreshBtn) refreshBtn.disabled = false;
        if (refreshIcon) refreshIcon.classList.remove('is-spinning');
      };
      if (elapsed < minSpinMs) {
        spinStopTimer = setTimeout(finishSpin, minSpinMs - elapsed);
      } else {
        finishSpin();
      }
    }
  }
}

function navigateTo(view, push = true) {
  setEnginePopoverOpen(false);
  const next = VALID_VIEWS.includes(view) ? view : 'overview';
  const prevIdx = VALID_VIEWS.indexOf(state.view);
  const nextIdx = VALID_VIEWS.indexOf(next);
  const changed = next !== state.view;

  state.prevViewIdx = prevIdx;
  state.view = next;

  if (push) {
    const url = `/${next}`;
    window.history.pushState({ view: next }, '', url);
  }
  syncNavUi();
  const stageClass = changed ? computeTransitionClass(prevIdx, nextIdx) : '';
  renderActiveView(stageClass);
}

// --- EMERGENCY CONFIRMATION MODAL ---
function openEmergencyModal({ action, trade }) {
  const mode = 'live';
  state.pendingEmergency = { action, trade, mode };
  state.lastTriggerEl = document.activeElement;
  const isClose = action === 'close';
  const sym = String(trade.symbol || '').toUpperCase();

  modalTitle.textContent = isClose ? `Emergency Close: ${sym}` : `Cancel Open Order: ${sym}`;
  modalDesc.textContent = isClose
    ? `This submits an immediate market exit on the LIVE account for trade #${trade.trade_id}. This action cannot be undone.`
    : `This cancels the resting exchange limit order on the LIVE account for trade #${trade.trade_id}.`;

  modalSummary.innerHTML = `
    <div><span class="num-muted">Account:</span> <strong>LIVE</strong></div>
    <div><span class="num-muted">Trade ID:</span> <strong>#${esc(trade.trade_id)}</strong></div>
    <div><span class="num-muted">Pair / Side:</span> <strong>${esc(sym)} ${esc(trade.side)}</strong></div>
    <div><span class="num-muted">Entry / Margin:</span> <strong>${esc(fmtPrice(trade.open_rate))} / ${esc(fmtUsdt(trade.stake_amount, 2))} USDT</strong></div>
  `;

  modalLabel.textContent = `Type "${sym}" to confirm`;
  modalInput.value = '';
  modalInput.placeholder = sym;
  modalSubmit.disabled = true;
  modalSubmit.textContent = isClose ? 'Submit Market Exit' : 'Cancel Order Now';
  modalFeedback.hidden = true;

  if (typeof modalEl.showModal === 'function') {
    modalEl.showModal();
  }
  modalInput.focus();
}

function closeEmergencyModal() {
  if (modalEl?.open) modalEl.close();
  state.pendingEmergency = null;
  if (state.lastTriggerEl && typeof state.lastTriggerEl.focus === 'function') {
    state.lastTriggerEl.focus();
  }
}

modalInput?.addEventListener('input', () => {
  if (!state.pendingEmergency) return;
  const expected = String(state.pendingEmergency.trade.symbol || '').toUpperCase();
  modalSubmit.disabled = modalInput.value.trim().toUpperCase() !== expected;
});

modalCancel?.addEventListener('click', closeEmergencyModal);
modalCloseX?.addEventListener('click', closeEmergencyModal);
modalEl?.addEventListener('cancel', () => {
  state.pendingEmergency = null;
});

modalForm?.addEventListener('submit', async (e) => {
  e.preventDefault();
  if (!state.pendingEmergency) return;
  const { action, trade, mode } = state.pendingEmergency;
  const sym = modalInput.value.trim().toUpperCase();
  modalSubmit.disabled = true;
  modalFeedback.hidden = true;

  try {
    const payload = { mode, trade_id: trade.trade_id, confirm_symbol: sym };
    const res = action === 'close' ? await postEmergencyClose(payload) : await postCancelOrder(payload);
    closeEmergencyModal();
    showToast(res.message || 'Emergency action submitted.');
    refreshDeskData(false);
  } catch (err) {
    modalFeedback.className = 'inline-feedback inline-feedback--error';
    modalFeedback.textContent = err.message || 'Action rejected by server.';
    modalFeedback.hidden = false;
    modalSubmit.disabled = false;
  }
});

// --- GLOBAL EVENT WIRING ---
document.querySelectorAll('[data-nav]').forEach((el) => {
  el.addEventListener('click', (e) => {
    e.preventDefault();
    navigateTo(el.getAttribute('data-nav'), true);
  });
});

refreshBtn?.addEventListener('click', () => {
  refreshDeskData(false);
  showToast('Refreshing live desk data...');
});

contextStrip?.addEventListener('click', (e) => {
  e.stopPropagation();
  const isOpen = contextStrip.getAttribute('aria-expanded') === 'true';
  setEnginePopoverOpen(!isOpen);
});

document.addEventListener('click', (e) => {
  if (!enginePopover || enginePopover.hidden) return;
  if (!enginePopover.contains(e.target) && !contextStrip?.contains(e.target)) {
    setEnginePopoverOpen(false);
  }
});

logoutBtn?.addEventListener('click', () => postLogout());
themeBtn?.addEventListener('click', toggleTheme);

// Keyboard shortcuts (ignored when editing form inputs or when emergency modal is open)
document.addEventListener('keydown', (e) => {
  if (e.key === 'Escape' && enginePopover && !enginePopover.hidden) {
    e.preventDefault();
    setEnginePopoverOpen(false);
    contextStrip?.focus();
    return;
  }
  if (e.defaultPrevented || e.ctrlKey || e.metaKey || e.altKey) return;
  if (modalEl?.open) return;

  const target = e.target;
  const tag = (target?.tagName || '').toUpperCase();
  const activeTag = (document.activeElement?.tagName || '').toUpperCase();
  if (
    tag === 'INPUT' || tag === 'SELECT' || tag === 'TEXTAREA' || target?.isContentEditable ||
    activeTag === 'INPUT' || activeTag === 'SELECT' || activeTag === 'TEXTAREA'
  ) {
    return;
  }

  const key = e.key.toLowerCase();
  if (key === '1') {
    e.preventDefault();
    navigateTo('overview', true);
  } else if (key === '2') {
    e.preventDefault();
    navigateTo('market', true);
  } else if (key === '3') {
    e.preventDefault();
    navigateTo('ledger', true);
  } else if (key === '4') {
    e.preventDefault();
    navigateTo('benchmark', true);
  } else if (key === 'r') {
    e.preventDefault();
    refreshDeskData(false);
    showToast('Refreshing live desk data...');
  } else if (key === 't') {
    e.preventDefault();
    toggleTheme();
  }
});

window.addEventListener('scroll', syncHeaderScroll, { passive: true });
window.addEventListener('resize', positionNavIndicator, { passive: true });
if (document.fonts && typeof document.fonts.ready?.then === 'function') {
  document.fonts.ready.then(positionNavIndicator);
}

window.addEventListener('popstate', () => {
  const next = initialViewFromPath();
  const prevIdx = VALID_VIEWS.indexOf(state.view);
  const nextIdx = VALID_VIEWS.indexOf(next);
  state.prevViewIdx = prevIdx;
  state.view = next;
  syncNavUi();
  renderActiveView(computeTransitionClass(prevIdx, nextIdx));
});

// 1-second lightweight countdown ticker + 20-second desk data refresh
setInterval(() => {
  if (state.countdownSec > 0) {
    state.countdownSec -= 1;
    const el = document.getElementById('ov-candle-countdown');
    if (el) el.textContent = fmtCountdown(state.countdownSec);
  }
}, 1000);

setInterval(() => {
  if (!document.hidden && !modalEl?.open) {
    refreshDeskData(false, true);
  }
}, 20000);

// Boot
syncThemeUi();
syncHeaderScroll();
syncNavUi();
refreshDeskData(true);
