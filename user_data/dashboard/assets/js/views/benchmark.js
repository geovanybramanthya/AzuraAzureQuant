/* View 4: Benchmark - Verified Historical Backtest Record of Active Core-8 Strategy */
import { downloadCsv, esc, fmtPct, fmtPrice, fmtUsdt, pnlClass } from '../format.js?v=20261129c';
import { mountEquityChart } from '../charts.js?v=20261129c';

const PAGE_SIZE = 20;

export function renderBenchmark(root, benchData, { benchState, onBenchStateChange, stageClass = '' } = {}) {
  if (!benchData || !benchData.datasets || !Object.keys(benchData.datasets).length) {
    root.innerHTML = `
      <div class="view-stage ${esc(stageClass)}">
        <div class="view-header">
          <div>
            <h1 class="view-title">Historical Benchmark</h1>
            <p class="view-subtitle">Certified historical backtest performance across Core-8.</p>
          </div>
        </div>
        <div class="state-box">
          <p class="state-title">Benchmark dataset not available</p>
          <p class="state-desc">No verified historical backtest archive was found at <code>/api/benchmark</code>.</p>
        </div>
      </div>
    `;
    return { destroy() {} };
  }

  const keys = Object.keys(benchData.datasets);
  const activeKey = keys.includes(benchState.dataset) ? benchState.dataset : (benchData.default_dataset || keys[0]);
  const ds = benchData.datasets[activeKey];
  const allTrades = ds.trades || [];

  const q = (benchState.search || '').trim().toLowerCase();
  const filtered = allTrades.filter((t) => {
    if (benchState.pair && benchState.pair !== 'ALL' && t.pair !== benchState.pair) return false;
    if (benchState.side === 'LONG' && t.is_short) return false;
    if (benchState.side === 'SHORT' && !t.is_short) return false;
    if (q) {
      const hay = `${t.pair} ${t.enter_tag} ${t.exit_reason}`.toLowerCase();
      if (!hay.includes(q)) return false;
    }
    return true;
  });

  const totalPages = Math.max(1, Math.ceil(filtered.length / PAGE_SIZE));
  const page = Math.min(Math.max(1, benchState.page || 1), totalPages);
  const pageSlice = filtered.slice((page - 1) * PAGE_SIZE, page * PAGE_SIZE);
  const pairNames = (ds.by_pair || []).map((p) => p.pair);

  root.innerHTML = `
    <div class="view-stage ${esc(stageClass)}">
      <div class="view-header">
        <div>
          <h1 class="view-title">Historical Backtest Record</h1>
          <p class="view-subtitle">${esc(benchData.source_note || 'Historical Backtest Record')} (separate from live account execution results).</p>
        </div>
        <div class="pill-tabs" role="group" aria-label="Select backtest window">
          ${keys.map((k) => {
            const item = benchData.datasets[k];
            return `<button type="button" class="seg-btn" data-bench-ds="${esc(k)}" aria-pressed="${k === activeKey}">${esc(item.label)}</button>`;
          }).join('')}
        </div>
      </div>

      <div class="surface-panel" style="padding: 14px 18px; margin-bottom: 20px; display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:10px; font-size: var(--text-sm, 0.875rem);">
        <span><strong>Window:</strong> <span class="mono">${esc(ds.start_date)} to ${esc(ds.end_date)}</span> &nbsp;|&nbsp; ${esc(ds.description)}</span>
        <span class="tag tag--accent">HISTORICAL BACKTEST</span>
      </div>

      <section class="summary-strip" aria-label="Backtest headline metrics">
        <div class="summary-cell">
          <span class="metric-label">Total Return</span>
          <span class="metric-value mono ${pnlClass(ds.total_return_pct)}">${esc(fmtPct(ds.total_return_pct))}</span>
          <span class="metric-sub mono">${esc(fmtUsdt(ds.total_pnl_abs, 2, true))} USDT</span>
        </div>
        <div class="summary-cell">
          <span class="metric-label">Profit Factor</span>
          <span class="metric-value mono">${Number(ds.profit_factor).toFixed(2)}</span>
          <span class="metric-sub mono">Sharpe: ${Number(ds.sharpe).toFixed(2)}</span>
        </div>
        <div class="summary-cell">
          <span class="metric-label">Win Rate</span>
          <span class="metric-value mono">${Number(ds.win_rate_pct).toFixed(2)}%</span>
          <span class="metric-sub mono">${ds.wins}W / ${ds.losses}L (${ds.total_trades})</span>
        </div>
        <div class="summary-cell">
          <span class="metric-label">Max Drawdown</span>
          <span class="metric-value mono">${Number(ds.max_drawdown_pct).toFixed(2)}%</span>
          <span class="metric-sub mono">${esc(fmtUsdt(ds.max_drawdown_abs, 2))} USDT</span>
        </div>
        <div class="summary-cell">
          <span class="metric-label">Green Months</span>
          <span class="metric-value mono">${ds.green_months} / ${ds.total_months}</span>
          <span class="metric-sub mono">Calmar: ${Number(ds.calmar).toFixed(2)}</span>
        </div>
        <div class="summary-cell">
          <span class="metric-label">Starting Capital</span>
          <span class="metric-value mono">${esc(fmtUsdt(ds.starting_balance, 2))}</span>
          <span class="metric-sub mono">End: ${esc(fmtUsdt(ds.final_balance, 2))} USDT</span>
        </div>
      </section>

      <section class="section-block" aria-labelledby="bench-eq-heading">
        <div class="section-head">
          <h2 id="bench-eq-heading" class="section-title">Historical Equity Curve (${esc(ds.label)})</h2>
          <span class="section-caption mono">${ds.equity_curve.length} daily checkpoints</span>
        </div>
        <div class="chart-stage">
          <div id="benchmark-equity-chart" class="chart-canvas" role="img" aria-label="Historical backtest equity chart"></div>
        </div>
      </section>

      <section class="section-block" aria-labelledby="bench-pair-heading">
        <div class="section-head">
          <h2 id="bench-pair-heading" class="section-title">Per-Pair Breakdown (Core-8)</h2>
          <span class="section-caption">Sorted by net USDT contribution</span>
        </div>
        <div class="table-wrap">
          <table class="data-table">
            <thead>
              <tr>
                <th>Pair</th>
                <th class="num">Trades</th>
                <th class="num">Win / Loss</th>
                <th class="num">Win Rate</th>
                <th class="num">Profit Factor</th>
                <th class="num">Avg Hold</th>
                <th class="num">Net P&amp;L (USDT)</th>
              </tr>
            </thead>
            <tbody>
              ${(ds.by_pair || []).map((p) => `
                <tr>
                  <td class="mono"><strong>${esc(p.pair.split('/')[0])}</strong>/USDT</td>
                  <td class="num mono">${p.trades}</td>
                  <td class="num mono">${p.wins} / ${p.losses}</td>
                  <td class="num mono">${Number(p.win_rate_pct).toFixed(1)}%</td>
                  <td class="num mono">${Number(p.profit_factor).toFixed(2)}</td>
                  <td class="num mono">${Math.round(p.avg_duration_min / 60)}h ${Math.round(p.avg_duration_min % 60)}m</td>
                  <td class="num mono ${pnlClass(p.pnl_abs)}"><strong>${esc(fmtUsdt(p.pnl_abs, 2, true))}</strong></td>
                </tr>
              `).join('')}
            </tbody>
          </table>
        </div>
      </section>

      <section class="section-block" aria-labelledby="bench-mo-heading">
        <div class="section-head">
          <h2 id="bench-mo-heading" class="section-title">Monthly Returns Breakdown</h2>
          <span class="section-caption mono">${ds.green_months} of ${ds.total_months} months positive</span>
        </div>
        <div class="month-grid">
          ${(ds.monthly || []).map((m) => `
            <div class="month-tile ${m.pnl_abs > 0 ? 'month-tile--profit' : (m.pnl_abs < 0 ? 'month-tile--loss' : '')}">
              <span class="mono" style="font-size: var(--text-xs, 0.8125rem); color: var(--text-secondary); font-weight: 600;">${esc(m.month)}</span>
              <span class="mono ${pnlClass(m.pnl_abs)}" style="font-size: var(--text-base, 1rem); font-weight: 600;">${esc(fmtUsdt(m.pnl_abs, 2, true))} USDT</span>
              <span class="mono" style="font-size: var(--text-xs, 0.8125rem); color: var(--text-secondary);">${m.trades} trades | ${m.win_rate_pct}% WR</span>
            </div>
          `).join('')}
        </div>
      </section>

      <section class="section-block" aria-labelledby="bench-trades-heading">
        <div class="section-head">
          <h2 id="bench-trades-heading" class="section-title">Simulated Backtest Trade Log</h2>
          <button type="button" id="bench-export-csv" class="btn btn--sm">Export CSV (${filtered.length})</button>
        </div>

        <div class="filter-bar">
          <div class="filter-group">
            <div class="filter-field">
              <label for="bf-pair">Pair</label>
              <select id="bf-pair" class="select-input mono">
                <option value="ALL">All Core-8</option>
                ${pairNames.map((p) => `<option value="${esc(p)}" ${benchState.pair === p ? 'selected' : ''}>${esc(p.split('/')[0])}</option>`).join('')}
              </select>
            </div>
            <div class="filter-field">
              <label for="bf-side">Side</label>
              <select id="bf-side" class="select-input">
                <option value="ALL" ${benchState.side === 'ALL' ? 'selected' : ''}>All Sides</option>
                <option value="LONG" ${benchState.side === 'LONG' ? 'selected' : ''}>Long</option>
                <option value="SHORT" ${benchState.side === 'SHORT' ? 'selected' : ''}>Short</option>
              </select>
            </div>
            <div class="filter-field">
              <label for="bf-search">Search Signal / Exit</label>
              <input type="search" id="bf-search" class="search-input" placeholder="e.g. pullback, roi" value="${esc(benchState.search || '')}">
            </div>
          </div>
          <button type="button" id="bf-reset" class="btn btn--sm">Reset Filters</button>
        </div>

        <div class="table-wrap">
          <table class="data-table">
            <thead>
              <tr>
                <th>#</th>
                <th>Pair</th>
                <th>Side</th>
                <th>Closed</th>
                <th class="num">Entry</th>
                <th class="num">Exit</th>
                <th class="num">Lev</th>
                <th class="num">Margin</th>
                <th class="num">P&amp;L</th>
                <th>Signal</th>
                <th>Exit</th>
              </tr>
            </thead>
            <tbody>
              ${pageSlice.map((t) => `
                <tr>
                  <td class="mono num-muted">${esc(t.id)}</td>
                  <td class="mono"><strong>${esc(t.pair.split('/')[0])}</strong></td>
                  <td><span class="tag ${t.is_short ? 'tag--short' : 'tag--long'}">${t.is_short ? 'SHORT' : 'LONG'}</span></td>
                  <td class="mono num-muted">${esc(t.close_date)}</td>
                  <td class="num mono">${esc(fmtPrice(t.open_rate))}</td>
                  <td class="num mono">${esc(fmtPrice(t.close_rate))}</td>
                  <td class="num mono">${Number(t.leverage).toFixed(2)}x</td>
                  <td class="num mono">${esc(fmtUsdt(t.stake_amount, 2))}</td>
                  <td class="num mono ${pnlClass(t.profit_abs)}"><strong>${esc(fmtUsdt(t.profit_abs, 2, true))}</strong> (${esc(fmtPct(t.profit_pct))})</td>
                  <td class="mono num-muted" style="font-size: var(--text-xs, 0.8125rem);">${esc(t.enter_tag || '--')}</td>
                  <td>${esc(t.exit_reason || '--')}</td>
                </tr>
              `).join('')}
            </tbody>
          </table>
        </div>

        <div class="pagination-bar mono">
          <span>Page ${page} of ${totalPages} (${filtered.length} trades)</span>
          <div style="display:flex;gap:8px;">
            <button type="button" id="bpg-prev" class="btn btn--sm" ${page <= 1 ? 'disabled' : ''}>Previous</button>
            <button type="button" id="bpg-next" class="btn btn--sm" ${page >= totalPages ? 'disabled' : ''}>Next</button>
          </div>
        </div>
      </section>
    </div>
  `;

  root.querySelectorAll('[data-bench-ds]').forEach((btn) => {
    btn.addEventListener('click', () => onBenchStateChange({ dataset: btn.getAttribute('data-bench-ds'), page: 1 }));
  });
  root.querySelector('#bf-pair')?.addEventListener('change', (e) => onBenchStateChange({ pair: e.target.value, page: 1 }));
  root.querySelector('#bf-side')?.addEventListener('change', (e) => onBenchStateChange({ side: e.target.value, page: 1 }));
  root.querySelector('#bf-search')?.addEventListener('input', (e) => onBenchStateChange({ search: e.target.value, page: 1 }));
  root.querySelector('#bf-reset')?.addEventListener('click', () => onBenchStateChange({ pair: 'ALL', side: 'ALL', search: '', page: 1 }));
  root.querySelector('#bpg-prev')?.addEventListener('click', () => onBenchStateChange({ page: Math.max(1, page - 1) }));
  root.querySelector('#bpg-next')?.addEventListener('click', () => onBenchStateChange({ page: Math.min(totalPages, page + 1) }));
  root.querySelector('#bench-export-csv')?.addEventListener('click', () => {
    const headers = ['ID', 'Pair', 'Side', 'Open', 'Close', 'Entry', 'Exit', 'Lev', 'Margin', 'PnL USDT', 'PnL Pct', 'Signal', 'Exit Reason'];
    const csvRows = filtered.map((t) => [
      t.id, t.pair, t.is_short ? 'SHORT' : 'LONG', t.open_date, t.close_date,
      t.open_rate, t.close_rate, t.leverage, t.stake_amount, t.profit_abs, t.profit_pct,
      t.enter_tag, t.exit_reason,
    ]);
    downloadCsv(`azura_quant_benchmark_${activeKey}.csv`, headers, csvRows);
  });

  const chartEl = root.querySelector('#benchmark-equity-chart');
  const chartHandle = mountEquityChart(chartEl, ds.equity_curve || []);
  return {
    destroy() {
      if (chartHandle) chartHandle.destroy();
    },
  };
}
