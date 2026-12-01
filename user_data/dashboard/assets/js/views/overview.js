/* View 1: Live Account Overview - Decision-First 3-Layer UX Flow:
 * Layer 1: Live Account Equity & KPIs
 * Layer 2: Execution Candidates & Dynamic Conviction Cards (click -> Market & Chart)
 * Layer 3: Open Positions & Emergency Controls, Equity Chart, Recent Executions & Engine Telemetry
 */
import { esc, fmtAge, fmtCountdown, fmtPct, fmtPrice, fmtUsdt, fmtUtcShort, pnlClass } from '../format.js?v=20261129c';
import { mountEquityChart } from '../charts.js?v=20261129c';

function resolveModel(data) {
  const am = data?.active_model || {};
  const name = am.name || data?.strategy || 'ApexDualAlpha_Omni_V32_LiveReady';
  let shortLabel = am.short_label;
  if (!shortLabel) {
    const m = String(name).match(/V\d+(?:[_-]?R\d+)?/i);
    shortLabel = m ? m[0].toUpperCase().replace('_', '-') : 'V32-R4';
  }
  const displayName = am.display_name || `Apex Omni ${shortLabel}`;
  return {
    name,
    shortLabel,
    displayName,
    executionMode: am.execution_mode || 'Live Real Funds',
    exchange: am.exchange || 'Bybit Linear Futures',
    marginMode: am.margin_mode || 'Isolated',
    timeframe: am.timeframe || '1H / 4H',
    whitelistCount: Number(am.whitelist_count || (data?.config?.whitelist || []).length || 8),
    maxOpenTrades: Number(am.max_open_trades || data?.config?.max_open_trades || 8),
  };
}

function normalizeCandidates(data) {
  const raw = (Array.isArray(data?.execution_candidates) && data.execution_candidates.length)
    ? data.execution_candidates
    : (Array.isArray(data?.market_intelligence) ? data.market_intelligence : []);

  return [...raw].sort((a, b) => {
    const scDiff = Number(b?.conviction_score ?? 0) - Number(a?.conviction_score ?? 0);
    if (scDiff !== 0) return scDiff;
    return Number(b?.adx_4h ?? 0) - Number(a?.adx_4h ?? 0);
  });
}

function candidateCardModifier(status) {
  const s = String(status || '').toUpperCase();
  if (s === 'ARMED') return 'candidate-card--armed';
  if (s === 'HIGH WATCH') return 'candidate-card--high';
  if (s === 'WATCHING') return 'candidate-card--watching';
  return 'candidate-card--standby';
}

function directionTagClass(dir) {
  const d = String(dir || '').toUpperCase();
  if (d === 'LONG') return 'tag--long';
  if (d === 'SHORT') return 'tag--short';
  return '';
}

function statusTagClass(status) {
  const s = String(status || '').toUpperCase();
  if (s === 'ARMED') return 'tag--profit';
  if (s === 'HIGH WATCH') return 'tag--accent';
  return '';
}

function fallbackGates(cand) {
  const out = [];
  if (cand?.adx_4h != null && Number.isFinite(Number(cand.adx_4h))) {
    out.push(`ADX ${Number(cand.adx_4h).toFixed(1)}`);
  }
  if (cand?.rsi != null && Number.isFinite(Number(cand.rsi))) {
    out.push(`RSI ${Number(cand.rsi).toFixed(1)}`);
  }
  if (cand?.atr_pct_4h_pct != null && Number.isFinite(Number(cand.atr_pct_4h_pct))) {
    out.push(`ATR ${Number(cand.atr_pct_4h_pct).toFixed(2)}%`);
  }
  return out.slice(0, 4);
}

export function renderOverview(
  root,
  data,
  {
    onOpenEmergencyModal,
    onNavigate,
    onInspectPair,
    showAllCandidates = false,
    onToggleShowAllCandidates,
    stageClass = '',
  } = {},
) {
  const model = resolveModel(data);
  const sum = data.session_summary || {};
  const openTrades = data.open_trades || [];
  const openOrders = data.open_orders || [];
  const recentClosed = (data.closed_trades || []).slice(0, 6);
  const health = data.engine_health || {};
  const feeds = health.feeds_age_sec || {};
  const maxSlots = model.maxOpenTrades;
  const marginUtilPct = data.wallet_balance > 0 ? (data.used_margin / data.wallet_balance) * 100 : 0;

  const candidates = normalizeCandidates(data);
  const visibleCandidates = showAllCandidates ? candidates : candidates.slice(0, 4);
  const armedCount = candidates.filter((c) => String(c.candidate_status || '').toUpperCase() === 'ARMED').length;
  const highWatchCount = candidates.filter((c) => String(c.candidate_status || '').toUpperCase() === 'HIGH WATCH').length;
  const candSummary = armedCount > 0
    ? `${armedCount} armed signal${armedCount > 1 ? 's' : ''} · Ranked by ${model.shortLabel} conviction`
    : (highWatchCount > 0
      ? `${highWatchCount} high-watch setup${highWatchCount > 1 ? 's' : ''} · Ranked by ${model.shortLabel} conviction`
      : `Top setups ranked by ${model.shortLabel} live gate alignment`);

  root.innerHTML = `
    <div class="view-stage ${esc(stageClass)}">
      <div class="view-header">
        <div>
          <h1 class="view-title">Live Account Overview</h1>
          <p class="view-subtitle">
            Active execution model: <strong>${esc(model.displayName)}</strong> &middot; ${esc(model.exchange)} (${esc(model.marginMode)})
          </p>
        </div>
        <div class="mono" style="font-size: var(--text-sm, 0.875rem); color: var(--text-secondary);">
          Next 1H evaluation: <strong id="ov-candle-countdown" style="color: var(--text-primary); font-size: var(--text-base, 1rem);">${esc(fmtCountdown(health.seconds_to_next_candle))}</strong>
        </div>
      </div>

      <section class="overview-lead" aria-label="Live account equity summary">
        <div class="lead-primary">
          <div>
            <div class="lead-kicker">Total Account Equity (${esc(model.executionMode)})</div>
            <div class="lead-figure-row" style="margin-top: 8px;">
              <span class="lead-equity mono">${esc(fmtUsdt(data.total_equity, 2))}</span>
              <span class="lead-unit mono">USDT</span>
            </div>
            ${Number(data.total_equity_usd) > 0 ? `
              <div class="mono" style="margin-top: 8px; font-size: var(--text-sm, 0.875rem); color: var(--text-secondary);">
                Bybit Unified UI: &#8776; ${esc(fmtUsdt(data.total_equity_usd, 2))} USD${data.usdt_usd_rate ? ` (1 USDT = ${Number(data.usdt_usd_rate).toFixed(4)} USD)` : ''}
              </div>
            ` : ''}
          </div>

          <div class="lead-delta-row">
            <div class="delta-item">
              <span class="delta-label">Realized P&amp;L</span>
              <span class="delta-val mono ${pnlClass(data.realized_pnl)}">${esc(fmtUsdt(data.realized_pnl, 2, true))} USDT (${esc(fmtPct(data.realized_pnl_pct))})</span>
            </div>
            <div class="delta-item">
              <span class="delta-label">Unrealized P&amp;L</span>
              <span class="delta-val mono ${pnlClass(data.unrealized_pnl)}">${esc(fmtUsdt(data.unrealized_pnl, 2, true))} USDT (${esc(fmtPct(data.unrealized_pnl_pct))})</span>
            </div>
          </div>
        </div>

        <div class="lead-secondary">
          <div class="metric-cell">
            <span class="metric-label">Available Margin</span>
            <span class="metric-value mono">${esc(fmtUsdt(data.free_balance, 2))} USDT</span>
            <span class="metric-sub mono">Wallet: ${esc(fmtUsdt(data.wallet_balance, 2))} USDT</span>
          </div>
          <div class="metric-cell">
            <span class="metric-label">Margin Allocated</span>
            <span class="metric-value mono">${esc(fmtUsdt(data.used_margin, 2))} USDT</span>
            <span class="metric-sub mono">${marginUtilPct.toFixed(1)}% utilization</span>
          </div>
          <div class="metric-cell">
            <span class="metric-label">Open Positions</span>
            <span class="metric-value mono">${openTrades.length} / ${maxSlots}</span>
            <span class="metric-sub mono">${openOrders.length} open order(s)</span>
          </div>
          <div class="metric-cell">
            <span class="metric-label">Closed Trades</span>
            <span class="metric-value mono">${Number(data.closed_trades_count || 0)}</span>
            <span class="metric-sub mono">Win rate: ${Number(sum.win_rate_pct || 0).toFixed(1)}% | PF: ${Number(sum.profit_factor || 0).toFixed(2)}</span>
          </div>
        </div>
      </section>

      <section class="section-block" aria-labelledby="cand-heading">
        <div class="section-head">
          <div>
            <h2 id="cand-heading" class="section-title">Execution Candidates &amp; Dynamic Conviction</h2>
            <span class="section-caption">${esc(candSummary)} &middot; Click any card to inspect live chart.</span>
          </div>
          ${candidates.length > 4 ? `
            <button type="button" id="ov-toggle-candidates" class="btn btn--sm" aria-expanded="${showAllCandidates ? 'true' : 'false'}">
              ${showAllCandidates ? 'Show top 4' : `Show all ${candidates.length} Core-${model.whitelistCount} pairs`}
            </button>
          ` : ''}
        </div>
        ${renderCandidatesGrid(visibleCandidates)}
      </section>

      <section class="section-block" aria-labelledby="pos-heading">
        <div class="section-head">
          <h2 id="pos-heading" class="section-title">Open Positions &amp; Active Orders</h2>
          <span class="section-caption">Emergency Close and Cancel require explicit symbol confirmation. Manual entries are disabled.</span>
        </div>
        ${renderOpenPositionsTable(openTrades)}
      </section>

      <section class="section-block" aria-labelledby="eq-heading">
        <div class="section-head">
          <h2 id="eq-heading" class="section-title">Account Equity Progression, Current Session</h2>
          <span class="section-caption mono">Session baseline: ${esc(fmtUsdt((data.equity_curve && data.equity_curve.length ? data.equity_curve[0].equity : data.config?.initial_wallet), 2))} USDT</span>
        </div>
        <div class="chart-stage">
          <div id="overview-equity-chart" class="chart-canvas" role="img" aria-label="Account equity progression chart"></div>
        </div>
      </section>

      <section class="split-65-35 section-block" aria-label="Recent executions and engine status">
        <div>
          <div class="section-head">
            <h2 class="section-title">Recent Closed Executions</h2>
            <button type="button" id="ov-goto-ledger" class="btn btn--sm">View full ledger (${Number(data.closed_trades_count || 0)})</button>
          </div>
          ${renderRecentTrades(recentClosed)}
        </div>

        <div>
          <div class="section-head">
            <h2 class="section-title">Execution Engine &amp; Feeds</h2>
            <span class="section-caption">Read-only telemetry</span>
          </div>
          <div class="surface-panel">
            <ul class="kv-list">
              <li class="kv-row">
                <span class="kv-key">Execution Model</span>
                <span class="kv-val" title="${esc(model.name)}">${esc(model.displayName)}</span>
              </li>
              <li class="kv-row">
                <span class="kv-key">Engine Process</span>
                <span class="kv-val mono">
                  <span class="tag ${health.api_reachable ? 'tag--profit' : 'tag--loss'}">${esc(health.bot_state || 'UNKNOWN')}</span>
                </span>
              </li>
              <li class="kv-row">
                <span class="kv-key">Process ID</span>
                <span class="kv-val mono">${data.daemon_pid ? esc(String(data.daemon_pid)) : 'Stopped'}</span>
              </li>
              <li class="kv-row">
                <span class="kv-key">Runtime</span>
                <span class="kv-val mono">${health.freqtrade_version ? `Freqtrade ${esc(health.freqtrade_version)}` : '--'}</span>
              </li>
              <li class="kv-row">
                <span class="kv-key">Timeframe</span>
                <span class="kv-val mono">${esc(model.timeframe)}</span>
              </li>
              <li class="kv-row">
                <span class="kv-key">Session Start</span>
                <span class="kv-val mono">${esc(sum.start_time || '--')}</span>
              </li>
              <li class="kv-row">
                <span class="kv-key">Derivatives Feed</span>
                <span class="kv-val mono">${esc(fmtAge(feeds.derivatives))}</span>
              </li>
              <li class="kv-row">
                <span class="kv-key">Sentiment Feed</span>
                <span class="kv-val mono">${esc(fmtAge(feeds.sentiment))}</span>
              </li>
              <li class="kv-row">
                <span class="kv-key">Margin Mode</span>
                <span class="kv-val mono">${esc(model.marginMode)} (Core-${model.whitelistCount})</span>
              </li>
            </ul>
          </div>
        </div>
      </section>
    </div>
  `;

  // Wire candidate cards -> Market & Chart deep-link
  root.querySelectorAll('[data-inspect-pair]').forEach((btn) => {
    btn.addEventListener('click', () => {
      const pair = btn.getAttribute('data-inspect-pair');
      if (pair && typeof onInspectPair === 'function') {
        onInspectPair(pair);
      }
    });
  });

  // Wire progressive disclosure toggle
  const toggleBtn = root.querySelector('#ov-toggle-candidates');
  if (toggleBtn && typeof onToggleShowAllCandidates === 'function') {
    toggleBtn.addEventListener('click', () => onToggleShowAllCandidates());
  }

  // Wire Emergency buttons
  root.querySelectorAll('[data-emergency-action]').forEach((btn) => {
    btn.addEventListener('click', () => {
      const action = btn.getAttribute('data-emergency-action');
      const tradeId = btn.getAttribute('data-trade-id');
      const trade = openTrades.find((t) => String(t.trade_id) === String(tradeId));
      if (trade && typeof onOpenEmergencyModal === 'function') {
        onOpenEmergencyModal({ action, trade, mode: 'live' });
      }
    });
  });

  const ledgerBtn = root.querySelector('#ov-goto-ledger');
  if (ledgerBtn && typeof onNavigate === 'function') {
    ledgerBtn.addEventListener('click', () => onNavigate('ledger'));
  }

  const chartEl = root.querySelector('#overview-equity-chart');
  const chartHandle = mountEquityChart(chartEl, data.equity_curve || []);
  return {
    destroy() {
      if (chartHandle) chartHandle.destroy();
    },
  };
}

function renderCandidatesGrid(candidates) {
  if (!candidates.length) {
    return `
      <div class="state-box">
        <p class="state-title">No live candidate telemetry available</p>
        <p class="state-desc">Dynamic conviction cards populate automatically once the live strategy evaluates closed 1H / 4H candles across Core-8.</p>
      </div>
    `;
  }

  const cardsHtml = candidates.map((cand, idx) => {
    const symbol = cand.symbol || String(cand.pair || '').split('/')[0] || '--';
    const rawScore = Number(cand.conviction_score);
    const score = Number.isFinite(rawScore) ? Math.max(0, Math.min(100, Math.round(rawScore))) : 0;
    const direction = String(cand.candidate_direction || (cand.enter_long ? 'LONG' : (cand.enter_short ? 'SHORT' : 'NEUTRAL'))).toUpperCase();
    const status = String(cand.candidate_status || (cand.enter_long || cand.enter_short ? 'ARMED' : 'STANDBY')).toUpperCase();
    const setupHint = cand.setup_hint || cand.enter_tag || 'Monitoring Structure';
    const gates = (Array.isArray(cand.passed_gates) && cand.passed_gates.length)
      ? cand.passed_gates.slice(0, 4)
      : fallbackGates(cand);
    const blockingGate = cand.blocking_gate || (status === 'ARMED' ? 'Live signal triggered' : 'Awaiting entry alignment');
    const tierMod = candidateCardModifier(status);
    const staggerCls = `stagger-${Math.min(idx + 1, 4)}`;

    return `
      <button
        type="button"
        class="candidate-card ${tierMod} ${staggerCls}"
        data-inspect-pair="${esc(cand.pair || `${symbol}/USDT:USDT`)}"
        aria-label="Inspect ${esc(symbol)} chart — ${score} out of 100 conviction, ${esc(direction)}, ${esc(status)}"
      >
        <div class="cand-head">
          <div class="cand-pair-wrap">
            <span class="cand-symbol mono">${esc(symbol)}</span>
            <span class="cand-price mono">
              ${esc(fmtPrice(cand.mark_price))}
              <span class="${pnlClass(cand.change_24h_pct)}">${esc(fmtPct(cand.change_24h_pct))}</span>
            </span>
          </div>
          <div class="cand-badges">
            <span class="tag ${directionTagClass(direction)}">${esc(direction)}</span>
            <span class="tag ${statusTagClass(status)}">${esc(status)}</span>
          </div>
        </div>

        <div class="cand-score-row">
          <div>
            <span class="cand-score-num mono">${score}</span>
            <span class="cand-score-max mono">/ 100</span>
          </div>
          <span class="section-caption mono">${esc(setupHint)}</span>
        </div>

        <div class="cand-meter" role="progressbar" aria-valuenow="${score}" aria-valuemin="0" aria-valuemax="100" aria-label="${esc(symbol)} conviction score">
          <div class="cand-meter-fill" style="--score-scale: ${(score / 100).toFixed(2)};"></div>
        </div>

        <div class="cand-gates">
          ${gates.map((g) => `<span class="cand-gate-chip mono">${esc(g)}</span>`).join('')}
        </div>

        <div class="cand-blocker">${esc(blockingGate)}</div>

        <div class="cand-foot">
          <span class="num-muted mono">${esc(cand.signal_state || status)}</span>
          <span class="cand-cta">Inspect chart &rarr;</span>
        </div>
      </button>
    `;
  }).join('');

  return `<div class="candidates-grid">${cardsHtml}</div>`;
}

function renderOpenPositionsTable(openTrades) {
  if (!openTrades.length) {
    return `
      <div class="state-box">
        <p class="state-title">No open live positions</p>
        <p class="state-desc">Automated execution evaluates all Core-8 pairs at each 1H candle close. Active fills and resting maker limit orders appear here automatically with emergency close and cancel controls.</p>
      </div>
    `;
  }

  const rowsHtml = openTrades.map((t) => `
    <tr>
      <td class="mono"><strong>${esc(t.symbol)}</strong><span class="num-muted">/USDT</span></td>
      <td><span class="tag ${t.is_short ? 'tag--short' : 'tag--long'}">${esc(t.side)}</span></td>
      <td><span class="tag">${esc(t.order_status)}</span></td>
      <td class="num mono">${esc(fmtPrice(t.open_rate))}</td>
      <td class="num mono">${esc(fmtPrice(t.mark_price))}</td>
      <td class="num mono">${esc(fmtPrice(t.stop_loss_abs))}</td>
      <td class="num mono">${Number(t.leverage).toFixed(2)}x</td>
      <td class="num mono">${esc(fmtUsdt(t.stake_amount, 2))}</td>
      <td class="num mono ${pnlClass(t.profit_abs)}">
        <strong>${esc(fmtUsdt(t.profit_abs, 2, true))}</strong> (${esc(fmtPct(t.profit_pct))})
      </td>
      <td class="num">
        ${t.has_open_order
          ? `<button type="button" class="btn btn--sm btn--danger" data-emergency-action="cancel" data-trade-id="${esc(t.trade_id)}">Cancel Order</button>`
          : `<button type="button" class="btn btn--sm btn--danger" data-emergency-action="close" data-trade-id="${esc(t.trade_id)}">Close Position</button>`
        }
      </td>
    </tr>
  `).join('');

  return `
    <div class="table-wrap">
      <table class="data-table">
        <thead>
          <tr>
            <th>Pair</th>
            <th>Side</th>
            <th>State</th>
            <th class="num">Entry</th>
            <th class="num">Mark</th>
            <th class="num">Stop Loss</th>
            <th class="num">Lev</th>
            <th class="num">Margin (USDT)</th>
            <th class="num">Unrealized P&amp;L</th>
            <th class="num">Emergency (LIVE)</th>
          </tr>
        </thead>
        <tbody>${rowsHtml}</tbody>
      </table>
    </div>
  `;
}

function renderRecentTrades(trades) {
  if (!trades.length) {
    return `
      <div class="state-box">
        <p class="state-title">No closed live trades recorded yet</p>
        <p class="state-desc">Completed executions on the live account will be logged here with entry price, exit reason, duration, and realized USDT result.</p>
      </div>
    `;
  }

  const rowsHtml = trades.map((t) => `
    <tr>
      <td class="mono"><strong>${esc(t.symbol)}</strong></td>
      <td><span class="tag ${t.is_short ? 'tag--short' : 'tag--long'}">${esc(t.side)}</span></td>
      <td class="mono num-muted">${esc(fmtUtcShort(t.close_date))}</td>
      <td class="mono">${esc(t.duration_str)}</td>
      <td>${esc(t.exit_reason || '--')}</td>
      <td class="num mono ${pnlClass(t.profit_abs)}">
        <strong>${esc(fmtUsdt(t.profit_abs, 2, true))}</strong> (${esc(fmtPct(t.profit_pct))})
      </td>
    </tr>
  `).join('');

  return `
    <div class="table-wrap">
      <table class="data-table">
        <thead>
          <tr>
            <th>Pair</th>
            <th>Side</th>
            <th>Closed (UTC)</th>
            <th>Duration</th>
            <th>Exit</th>
            <th class="num">Realized P&amp;L</th>
          </tr>
        </thead>
        <tbody>${rowsHtml}</tbody>
      </table>
    </div>
  `;
}
