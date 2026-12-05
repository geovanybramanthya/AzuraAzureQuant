/* View 3: Trade Ledger - Full Uncapped Live History, Daily P&L Calendar, Pair Breakdown, CSV Export */
import { downloadCsv, esc, fmtPct, fmtPrice, fmtUsdt, fmtUtcShort, pnlClass } from '../format.js?v=20261205b';

const PAGE_SIZE = 20;

export function renderLedger(root, data, { filters, onFilterChange, stageClass = '' } = {}) {
  const sum = data.session_summary || {};
  const allTrades = data.closed_trades || [];
  const pairs = data.config?.whitelist || [];
  const modelShort = data.active_model?.short_label || 'V35-R2';
  const heatmaps = sum.monthly_heatmaps || {};
  const months = sum.available_months && sum.available_months.length
    ? sum.available_months
    : [new Date().toISOString().slice(0, 7)];
  const activeMonth = months.includes(filters.month) ? filters.month : months[0];

  // Apply filters
  const q = (filters.search || '').trim().toLowerCase();
  const filtered = allTrades.filter((t) => {
    if (filters.pair && filters.pair !== 'ALL' && t.pair !== filters.pair) return false;
    if (filters.side && filters.side !== 'ALL' && t.side !== filters.side) return false;
    if (filters.outcome === 'WIN' && !(t.profit_abs > 0)) return false;
    if (filters.outcome === 'LOSS' && !(t.profit_abs < 0)) return false;
    if (q) {
      const hay = `${t.symbol} ${t.enter_tag} ${t.exit_reason} ${t.id}`.toLowerCase();
      if (!hay.includes(q)) return false;
    }
    return true;
  });

  const totalPages = Math.max(1, Math.ceil(filtered.length / PAGE_SIZE));
  const page = Math.min(Math.max(1, filters.page || 1), totalPages);
  const pageSlice = filtered.slice((page - 1) * PAGE_SIZE, page * PAGE_SIZE);

  // Pair breakdown across full closed history
  const pairMap = new Map();
  for (const t of allTrades) {
    const entry = pairMap.get(t.symbol) || { symbol: t.symbol, trades: 0, wins: 0, pnl: 0 };
    entry.trades += 1;
    if (t.profit_abs > 0) entry.wins += 1;
    entry.pnl += Number(t.profit_abs || 0);
    pairMap.set(t.symbol, entry);
  }
  const pairBreakdown = Array.from(pairMap.values()).sort((a, b) => b.pnl - a.pnl);

  root.innerHTML = `
    <div class="view-stage ${esc(stageClass)}">
      <div class="view-header">
        <div>
          <h1 class="view-title">Live Trade Ledger</h1>
          <p class="view-subtitle">Complete closed execution record for the Live Bybit Futures account (<span class="mono">${esc(modelShort)}</span>), daily P&amp;L calendar, and CSV export.</p>
        </div>
        <button type="button" id="ledger-export-csv" class="btn" ${filtered.length ? '' : 'disabled'}>Export CSV (${filtered.length})</button>
      </div>

      <section class="summary-strip" aria-label="Closed performance summary">
        <div class="summary-cell">
          <span class="metric-label">Closed Trades</span>
          <span class="metric-value mono">${Number(sum.closed_count || allTrades.length)}</span>
          <span class="metric-sub mono">${Number(sum.wins_count || 0)}W / ${Number(sum.losses_count || 0)}L</span>
        </div>
        <div class="summary-cell">
          <span class="metric-label">Win Rate</span>
          <span class="metric-value mono">${Number(sum.win_rate_pct || 0).toFixed(1)}%</span>
          <span class="metric-sub mono">${Number(sum.win_days_count || 0)} green days</span>
        </div>
        <div class="summary-cell">
          <span class="metric-label">Profit Factor</span>
          <span class="metric-value mono">${Number(sum.profit_factor || 0).toFixed(2)}</span>
          <span class="metric-sub">Gross win / loss</span>
        </div>
        <div class="summary-cell">
          <span class="metric-label">Net Realized P&amp;L</span>
          <span class="metric-value mono ${pnlClass(sum.session_pnl_usd)}">${esc(fmtUsdt(sum.session_pnl_usd, 2, true))} USDT</span>
          <span class="metric-sub mono">${esc(fmtPct(sum.session_pnl_pct))}</span>
        </div>
        <div class="summary-cell">
          <span class="metric-label">Avg Win / Loss</span>
          <span class="metric-value mono">
            <span class="num-profit">${esc(fmtUsdt(sum.avg_win_usd, 2, true))}</span>
            /
            <span class="num-loss">${esc(fmtUsdt(sum.avg_loss_usd, 2))}</span>
          </span>
          <span class="metric-sub">USDT per trade</span>
        </div>
        <div class="summary-cell">
          <span class="metric-label">Closed Max DD</span>
          <span class="metric-value mono">${Number(sum.max_drawdown_pct || 0).toFixed(2)}%</span>
          <span class="metric-sub">Peak-to-trough</span>
        </div>
      </section>

      <section class="split-40-60 section-block" aria-label="Daily calendar and pair breakdown">
        <div>
          <div class="section-head">
            <h2 class="section-title">Daily Realized P&amp;L Calendar</h2>
            <div class="filter-field" style="flex-direction:row;align-items:center;gap:8px;">
              <label for="ledger-month-select">Month</label>
              <select id="ledger-month-select" class="select-input mono">
                ${months.map((m) => `<option value="${esc(m)}" ${m === activeMonth ? 'selected' : ''}>${esc(m)}</option>`).join('')}
              </select>
            </div>
          </div>
          ${renderCalendar(activeMonth, heatmaps[activeMonth])}
        </div>

        <div>
          <div class="section-head">
            <h2 class="section-title">Realized Performance by Pair</h2>
            <span class="section-caption">Aggregated across all ${allTrades.length} closed trades</span>
          </div>
          ${renderPairBreakdown(pairBreakdown)}
        </div>
      </section>

      <section class="section-block" aria-labelledby="full-ledger-heading">
        <div class="section-head">
          <h2 id="full-ledger-heading" class="section-title">Execution History</h2>
          <span class="section-caption mono">Showing ${pageSlice.length} of ${filtered.length} matching trade(s)</span>
        </div>

        <div class="filter-bar">
          <div class="filter-group">
            <div class="filter-field">
              <label for="f-pair">Pair</label>
              <select id="f-pair" class="select-input mono">
                <option value="ALL">All Core-8</option>
                ${pairs.map((p) => `<option value="${esc(p)}" ${filters.pair === p ? 'selected' : ''}>${esc(p.split('/')[0])}</option>`).join('')}
              </select>
            </div>
            <div class="filter-field">
              <label for="f-side">Side</label>
              <select id="f-side" class="select-input">
                <option value="ALL" ${filters.side === 'ALL' ? 'selected' : ''}>All Sides</option>
                <option value="LONG" ${filters.side === 'LONG' ? 'selected' : ''}>Long</option>
                <option value="SHORT" ${filters.side === 'SHORT' ? 'selected' : ''}>Short</option>
              </select>
            </div>
            <div class="filter-field">
              <label for="f-outcome">Outcome</label>
              <select id="f-outcome" class="select-input">
                <option value="ALL" ${filters.outcome === 'ALL' ? 'selected' : ''}>All</option>
                <option value="WIN" ${filters.outcome === 'WIN' ? 'selected' : ''}>Winners</option>
                <option value="LOSS" ${filters.outcome === 'LOSS' ? 'selected' : ''}>Losers</option>
              </select>
            </div>
            <div class="filter-field">
              <label for="f-search">Search Tag / Exit</label>
              <input type="search" id="f-search" class="search-input" placeholder="e.g. pullback, roi" value="${esc(filters.search || '')}">
            </div>
          </div>
          <button type="button" id="f-reset" class="btn btn--sm">Reset Filters</button>
        </div>

        ${renderTradesTable(pageSlice, allTrades.length)}

        ${filtered.length > 0 ? `
          <div class="pagination-bar mono">
            <span>Page ${page} of ${totalPages} (${filtered.length} trades)</span>
            <div style="display:flex;gap:8px;">
              <button type="button" id="pg-prev" class="btn btn--sm" ${page <= 1 ? 'disabled' : ''}>Previous</button>
              <button type="button" id="pg-next" class="btn btn--sm" ${page >= totalPages ? 'disabled' : ''}>Next</button>
            </div>
          </div>
        ` : ''}
      </section>
    </div>
  `;

  root.querySelector('#ledger-month-select')?.addEventListener('change', (e) => {
    onFilterChange({ month: e.target.value });
  });
  root.querySelector('#f-pair')?.addEventListener('change', (e) => onFilterChange({ pair: e.target.value, page: 1 }));
  root.querySelector('#f-side')?.addEventListener('change', (e) => onFilterChange({ side: e.target.value, page: 1 }));
  root.querySelector('#f-outcome')?.addEventListener('change', (e) => onFilterChange({ outcome: e.target.value, page: 1 }));
  root.querySelector('#f-search')?.addEventListener('input', (e) => onFilterChange({ search: e.target.value, page: 1 }));
  root.querySelector('#f-reset')?.addEventListener('click', () => {
    onFilterChange({ pair: 'ALL', side: 'ALL', outcome: 'ALL', search: '', page: 1 });
  });
  root.querySelector('#pg-prev')?.addEventListener('click', () => onFilterChange({ page: Math.max(1, page - 1) }));
  root.querySelector('#pg-next')?.addEventListener('click', () => onFilterChange({ page: Math.min(totalPages, page + 1) }));

  root.querySelector('#ledger-export-csv')?.addEventListener('click', () => {
    const headers = ['ID', 'Pair', 'Side', 'Open UTC', 'Close UTC', 'Duration', 'Entry', 'Exit', 'Lev', 'Margin USDT', 'PnL USDT', 'PnL Pct', 'Entry Tag', 'Exit Reason'];
    const csvRows = filtered.map((t) => [
      t.id, t.pair, t.side, t.open_date, t.close_date, t.duration_str,
      t.open_rate, t.close_rate, t.leverage, t.stake_amount, t.profit_abs, t.profit_pct,
      t.enter_tag, t.exit_reason,
    ]);
    downloadCsv(`azura_quant_live_ledger_${new Date().toISOString().slice(0, 10)}.csv`, headers, csvRows);
  });

  return { destroy() {} };
}

function renderCalendar(monthKey, monthObj) {
  const [yr, mo] = monthKey.split('-').map(Number);
  const firstDow = new Date(Date.UTC(yr, mo - 1, 1)).getUTCDay();
  const daysInMonth = new Date(Date.UTC(yr, mo, 0)).getUTCDate();
  const dailyMap = monthObj?.daily_map || {};
  const monthTotal = Number(monthObj?.total_pnl || 0);
  const totalDeals = Number(monthObj?.total_deals || 0);

  const cells = [];
  for (let i = 0; i < firstDow; i++) {
    cells.push('<div class="cal-day cal-day--empty" aria-hidden="true"></div>');
  }
  for (let d = 1; d <= daysInMonth; d++) {
    const entry = dailyMap[String(d)] || dailyMap[d];
    const pnl = entry ? Number(entry.pnl || 0) : null;
    const cls = pnl === null ? '' : (pnl > 0 ? 'cal-day--profit' : (pnl < 0 ? 'cal-day--loss' : ''));
    const dateLabel = `${monthKey}-${String(d).padStart(2, '0')}`;
    const cellTitle = pnl !== null
      ? `${dateLabel}: ${fmtUsdt(pnl, 2, true)} USDT (${Number(entry.count || 0)} trade)`
      : `${dateLabel}: No closed trades`;
    cells.push(`
      <div class="cal-day ${cls}" title="${esc(cellTitle)}">
        <span class="cal-day-num mono">${d}</span>
        ${pnl !== null ? `<span class="cal-day-pnl mono ${pnlClass(pnl)}">${esc(fmtUsdt(pnl, 2, true))}</span>` : ''}
      </div>
    `);
  }

  return `
    <div class="calendar-panel">
      <div class="calendar-head mono" style="font-size: var(--text-sm, 0.875rem);">
        <span>Month Net: <strong class="${pnlClass(monthTotal)}">${esc(fmtUsdt(monthTotal, 2, true))} USDT</strong></span>
        <span class="num-muted">${totalDeals} closed trade(s)</span>
      </div>
      <div class="calendar-grid">
        ${['Sun', 'Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat'].map((d) => `<div class="cal-dow">${d}</div>`).join('')}
        ${cells.join('')}
      </div>
    </div>
  `;
}

function renderPairBreakdown(rows) {
  if (!rows.length) {
    return `
      <div class="state-box">
        <p class="state-title">No per-pair statistics yet</p>
        <p class="state-desc">Once trades close on the live account, per-coin win rate and net USDT breakdown will populate here.</p>
      </div>
    `;
  }

  const body = rows.map((r) => {
    const wr = r.trades ? ((r.wins / r.trades) * 100).toFixed(1) : '0.0';
    return `
      <tr>
        <td class="mono"><strong>${esc(r.symbol)}</strong>/USDT</td>
        <td class="num mono">${r.trades}</td>
        <td class="num mono">${r.wins} / ${r.trades - r.wins}</td>
        <td class="num mono">${wr}%</td>
        <td class="num mono ${pnlClass(r.pnl)}"><strong>${esc(fmtUsdt(r.pnl, 2, true))} USDT</strong></td>
      </tr>
    `;
  }).join('');

  return `
    <div class="table-wrap">
      <table class="data-table">
        <thead>
          <tr>
            <th>Pair</th>
            <th class="num">Trades</th>
            <th class="num">Win / Loss</th>
            <th class="num">Win Rate</th>
            <th class="num">Net P&amp;L</th>
          </tr>
        </thead>
        <tbody>${body}</tbody>
      </table>
    </div>
  `;
}

function renderTradesTable(trades, totalAccountTrades) {
  if (!trades.length) {
    return `
      <div class="state-box">
        <p class="state-title">${totalAccountTrades === 0 ? 'No closed live trades yet' : 'No trades match the active filters'}</p>
        <p class="state-desc">${totalAccountTrades === 0
          ? 'The live account started with a clean ledger. Closed positions will appear here automatically as soon as trades finish.'
          : 'Try clearing the pair, side, outcome, or tag search filters to see all closed trades.'
        }</p>
      </div>
    `;
  }

  const rowsHtml = trades.map((t) => `
    <tr>
      <td class="mono num-muted">#${esc(t.id)}</td>
      <td class="mono"><strong>${esc(t.symbol)}</strong></td>
      <td><span class="tag ${t.is_short ? 'tag--short' : 'tag--long'}">${esc(t.side)}</span></td>
      <td class="mono num-muted">${esc(fmtUtcShort(t.close_date))}</td>
      <td class="mono">${esc(t.duration_str)}</td>
      <td class="num mono">${esc(fmtPrice(t.open_rate))}</td>
      <td class="num mono">${esc(fmtPrice(t.close_rate))}</td>
      <td class="num mono">${Number(t.leverage).toFixed(2)}x</td>
      <td class="num mono">${esc(fmtUsdt(t.stake_amount, 2))}</td>
      <td class="num mono ${pnlClass(t.profit_abs)}">
        <strong>${esc(fmtUsdt(t.profit_abs, 2, true))}</strong> (${esc(fmtPct(t.profit_pct))})
      </td>
      <td class="mono num-muted" style="font-size: var(--text-xs, 0.8125rem);">${esc(t.enter_tag || '--')}</td>
      <td>${esc(t.exit_reason || '--')}</td>
    </tr>
  `).join('');

  return `
    <div class="table-wrap">
      <table class="data-table">
        <thead>
          <tr>
            <th>ID</th>
            <th>Pair</th>
            <th>Side</th>
            <th>Closed (UTC)</th>
            <th>Duration</th>
            <th class="num">Entry</th>
            <th class="num">Exit</th>
            <th class="num">Lev</th>
            <th class="num">Margin</th>
            <th class="num">Realized P&amp;L</th>
            <th>Entry Signal</th>
            <th>Exit Reason</th>
          </tr>
        </thead>
        <tbody>${rowsHtml}</tbody>
      </table>
    </div>
  `;
}
