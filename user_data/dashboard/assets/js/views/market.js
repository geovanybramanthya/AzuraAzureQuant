/* View 2: Market & Chart - Live Candlestick Chart, Core-8 Engine Signal & Conviction Matrix, Derivatives, Sentiment */
import { esc, fmtAge, fmtCompactUsd, fmtPct, fmtPrice, fmtUtcShort, pnlClass } from '../format.js?v=20261129c';
import { fetchCandles } from '../api.js?v=20261129c';
import { mountCandlestickChart } from '../charts.js?v=20261129c';

function dirTagClass(dir) {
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

export function renderMarket(root, data, { selectedPair, selectedTf, onSelectPair, onSelectTf, stageClass = '' } = {}) {
  const rows = data.market_intelligence || [];
  const pairs = (data.config?.whitelist && data.config.whitelist.length)
    ? data.config.whitelist
    : rows.map((r) => r.pair);
  const activePair = pairs.includes(selectedPair) ? selectedPair : (pairs[0] || 'BTC/USDT:USDT');
  const activeTf = ['1h', '4h', '1d'].includes(selectedTf) ? selectedTf : '1h';
  const activeRow = rows.find((r) => r.pair === activePair) || {};

  const activeScore = Number.isFinite(Number(activeRow.conviction_score))
    ? Math.max(0, Math.min(100, Math.round(Number(activeRow.conviction_score))))
    : null;
  const activeDir = String(activeRow.candidate_direction || 'NEUTRAL').toUpperCase();
  const activeStatus = String(activeRow.candidate_status || 'STANDBY').toUpperCase();

  const deriv = data.derivatives_market || {};
  const macroDeriv = deriv.macro_derivatives || {};
  const squeezeAlerts = macroDeriv.active_squeeze_alerts || [];

  const sent = data.news_sentiment || {};
  const macroSent = sent.macro_sentiment || {};
  const recentNews = (sent.recent_feed || []).slice(0, 6);

  root.innerHTML = `
    <div class="view-stage ${esc(stageClass)}">
      <div class="view-header">
        <div>
          <h1 class="view-title">Market &amp; Chart</h1>
          <p class="view-subtitle">Live Bybit perpetual candlestick feed, Core-8 conviction &amp; indicator telemetry, funding, and sentiment.</p>
        </div>
        <div class="mono" style="font-size: var(--text-sm, 0.875rem); color: var(--text-secondary);">
          Last closed 1H bar: <strong style="color: var(--text-primary);">${esc(fmtUtcShort(activeRow.last_candle_utc))} UTC</strong>
        </div>
      </div>

      <section class="section-block" aria-labelledby="chart-heading">
        <div class="section-head">
          <h2 id="chart-heading" class="section-title">
            ${esc(activePair.replace(':USDT', ''))} Perpetual Price Action (${esc(activeTf.toUpperCase())})
          </h2>
          <span class="section-caption mono" style="font-size: var(--text-sm, 0.875rem);">
            Mark: <strong style="color: var(--text-primary);">${esc(fmtPrice(activeRow.mark_price))}</strong>
            &nbsp;|&nbsp;
            24h: <strong class="${pnlClass(activeRow.change_24h_pct)}">${esc(fmtPct(activeRow.change_24h_pct))}</strong>
            ${activeScore !== null ? `
              &nbsp;|&nbsp;
              Conviction: <strong style="color: var(--text-primary);">${activeScore}/100</strong>
              <span class="tag ${dirTagClass(activeDir)}" style="margin-left: 4px;">${esc(activeDir)}</span>
              <span class="tag ${statusTagClass(activeStatus)}" style="margin-left: 4px;">${esc(activeStatus)}</span>
            ` : ''}
          </span>
        </div>

        <div class="chart-stage">
          <div class="chart-toolbar">
            <div class="pill-tabs" role="group" aria-label="Select trading pair">
              ${pairs.map((p) => {
                const sym = p.split('/')[0];
                return `<button type="button" class="seg-btn" data-chart-pair="${esc(p)}" aria-pressed="${p === activePair}">${esc(sym)}</button>`;
              }).join('')}
            </div>
            <div class="pill-tabs" role="group" aria-label="Select chart timeframe">
              ${['1h', '4h', '1d'].map((tf) => (
                `<button type="button" class="seg-btn" data-chart-tf="${tf}" aria-pressed="${tf === activeTf}">${tf.toUpperCase()}</button>`
              )).join('')}
            </div>
          </div>
          <div id="market-candle-chart" class="chart-canvas chart-canvas--tall" aria-live="polite">
            <div class="state-box" style="border:0;height:100%;justify-content:center;">
              <p class="state-title">Loading ${esc(activePair.split('/')[0])} ${esc(activeTf.toUpperCase())} candles...</p>
              <p class="state-desc">Requesting live OHLCV bars from Bybit Linear Futures.</p>
            </div>
          </div>
        </div>
      </section>

      <section class="section-block" aria-labelledby="matrix-heading">
        <div class="section-head">
          <h2 id="matrix-heading" class="section-title">Core-8 Engine Conviction &amp; Signal Matrix</h2>
          <span class="section-caption">Live closed-candle indicators sourced directly from the active bot. Select a row to load its chart.</span>
        </div>
        ${renderSignalMatrix(rows, activePair)}
      </section>

      <section class="split-50-50 section-block" aria-label="Derivatives and news sentiment intelligence">
        <div>
          <div class="section-head">
            <h2 class="section-title">Bybit Derivatives &amp; Funding</h2>
            <span class="section-caption mono">${esc(fmtAge(deriv.age_sec))}</span>
          </div>
          <div class="surface-panel">
            <ul class="kv-list">
              <li class="kv-row">
                <span class="kv-key">Leverage Regime</span>
                <span class="kv-val mono">${esc(macroDeriv.macro_leverage_state || 'UNAVAILABLE')}</span>
              </li>
              <li class="kv-row">
                <span class="kv-key">Total Open Interest</span>
                <span class="kv-val mono">${esc(fmtCompactUsd(macroDeriv.total_open_interest_usd))} USDT</span>
              </li>
              <li class="kv-row">
                <span class="kv-key">24h Futures Turnover</span>
                <span class="kv-val mono">${esc(fmtCompactUsd(macroDeriv.total_turnover_24h_usd))} USDT</span>
              </li>
              <li class="kv-row">
                <span class="kv-key">Weighted 8h Funding</span>
                <span class="kv-val mono ${pnlClass(-(macroDeriv.weighted_funding_rate_8h_pct || 0))}">${esc(fmtPct(macroDeriv.weighted_funding_rate_8h_pct, 4))}</span>
              </li>
              <li class="kv-row">
                <span class="kv-key">Annualized Funding (APR)</span>
                <span class="kv-val mono">${esc(fmtPct(macroDeriv.weighted_funding_apr_pct, 2))}</span>
              </li>
              <li class="kv-row">
                <span class="kv-key">Active Squeeze Alerts</span>
                <span class="kv-val mono">${squeezeAlerts.length ? esc(squeezeAlerts.join(', ')) : 'None'}</span>
              </li>
            </ul>
          </div>
        </div>

        <div>
          <div class="section-head">
            <h2 class="section-title">Macro News Sentiment</h2>
            <span class="section-caption mono">
              ${esc(macroSent.regime || 'NEUTRAL')} (${Number(macroSent.score || 0).toFixed(2)}) | ${esc(fmtAge(sent.age_sec))}
            </span>
          </div>
          ${renderNewsFeed(recentNews, macroSent)}
        </div>
      </section>
    </div>
  `;

  root.querySelectorAll('[data-chart-pair]').forEach((btn) => {
    btn.addEventListener('click', () => onSelectPair(btn.getAttribute('data-chart-pair')));
  });
  root.querySelectorAll('[data-chart-tf]').forEach((btn) => {
    btn.addEventListener('click', () => onSelectTf(btn.getAttribute('data-chart-tf')));
  });
  root.querySelectorAll('[data-row-pair]').forEach((tr) => {
    tr.addEventListener('click', () => onSelectPair(tr.getAttribute('data-row-pair')));
    tr.addEventListener('keydown', (ev) => {
      if (ev.key === 'Enter' || ev.key === ' ') {
        ev.preventDefault();
        onSelectPair(tr.getAttribute('data-row-pair'));
      }
    });
  });

  let chartHandle = null;
  let cancelled = false;
  const chartEl = root.querySelector('#market-candle-chart');

  fetchCandles(activePair, activeTf, 140)
    .then((res) => {
      if (cancelled) return;
      chartHandle = mountCandlestickChart(chartEl, res.candles || []);
    })
    .catch((err) => {
      if (cancelled || !chartEl) return;
      chartEl.innerHTML = `<div class="state-box state-box--error" style="border:0;height:100%;justify-content:center;">
        <p class="state-title">Unable to load candlestick chart</p>
        <p class="state-desc">${esc(err.message)}</p>
      </div>`;
    });

  return {
    destroy() {
      cancelled = true;
      if (chartHandle) chartHandle.destroy();
    },
  };
}

function renderSignalMatrix(rows, activePair) {
  if (!rows.length) {
    return `
      <div class="state-box">
        <p class="state-title">Market telemetry unavailable</p>
        <p class="state-desc">The active live trading engine did not return Core-8 indicator snapshots. Check engine status on Overview or click Refresh.</p>
      </div>
    `;
  }

  const body = rows.map((r) => {
    const sigTagClass = r.enter_long ? 'tag--long' : (r.enter_short ? 'tag--short' : '');
    const selected = r.pair === activePair ? 'row-selected' : '';
    const score = Number.isFinite(Number(r.conviction_score))
      ? Math.max(0, Math.min(100, Math.round(Number(r.conviction_score))))
      : 0;
    const direction = String(r.candidate_direction || (r.enter_long ? 'LONG' : (r.enter_short ? 'SHORT' : 'NEUTRAL'))).toUpperCase();
    const status = String(r.candidate_status || (r.enter_long || r.enter_short ? 'ARMED' : 'STANDBY')).toUpperCase();

    return `
      <tr class="row-clickable ${selected}" tabindex="0" data-row-pair="${esc(r.pair)}" aria-label="Inspect ${esc(r.symbol)} chart">
        <td class="mono"><strong>${esc(r.symbol)}</strong><span class="num-muted">/USDT</span></td>
        <td class="num mono">${esc(fmtPrice(r.mark_price))}</td>
        <td class="num mono ${pnlClass(r.change_24h_pct)}">${esc(fmtPct(r.change_24h_pct))}</td>
        <td>
          <span class="mono"><strong>${score}</strong><span class="num-muted">/100</span></span>
          <span class="tag ${dirTagClass(direction)}" style="margin-left: 6px;">${esc(direction)}</span>
          <span class="tag ${statusTagClass(status)}" style="margin-left: 4px;">${esc(status)}</span>
        </td>
        <td class="num mono">${r.rsi != null ? Number(r.rsi).toFixed(1) : '--'}</td>
        <td class="num mono">${r.adx_4h != null ? Number(r.adx_4h).toFixed(1) : '--'}</td>
        <td class="num mono">${r.atr_pct_4h_pct != null ? `${Number(r.atr_pct_4h_pct).toFixed(2)}%` : '--'}</td>
        <td class="num mono">${r.funding_rate_8h_pct != null ? esc(fmtPct(r.funding_rate_8h_pct, 4)) : '--'}</td>
        <td class="num mono">${esc(fmtCompactUsd(r.open_interest_usd))}</td>
        <td>
          <span class="tag ${sigTagClass}">${esc(r.signal_state)}</span>
          ${r.enter_tag ? `<span class="num-muted mono" style="margin-left:6px;font-size:var(--text-xs, 0.8125rem);">${esc(r.enter_tag)}</span>` : ''}
        </td>
      </tr>
    `;
  }).join('');

  return `
    <div class="table-wrap">
      <table class="data-table">
        <thead>
          <tr>
            <th>Pair</th>
            <th class="num">Mark Price</th>
            <th class="num">24h Change</th>
            <th>Conviction</th>
            <th class="num">RSI (14)</th>
            <th class="num">ADX (4H)</th>
            <th class="num">ATR (4H)</th>
            <th class="num">Funding (8h)</th>
            <th class="num">Open Interest</th>
            <th>Signal State</th>
          </tr>
        </thead>
        <tbody>${body}</tbody>
      </table>
    </div>
  `;
}

function renderNewsFeed(items, macroSent) {
  if (!items.length) {
    return `
      <div class="state-box">
        <p class="state-title">No recent sentiment headlines</p>
        <p class="state-desc">The sentiment daemon currently reports ${Number(macroSent.sample_size || 0)} sampled articles. Headlines appear here as new crypto macro items are scored.</p>
      </div>
    `;
  }

  const listHtml = items.map((item) => {
    const title = item.title || item.headline || item.text || 'Untitled headline';
    const src = item.source || item.publisher || 'Feed';
    const score = Number(item.score ?? item.sentiment_score ?? 0);
    const label = score > 0.15 ? 'BULLISH' : (score < -0.15 ? 'BEARISH' : 'NEUTRAL');
    const tagCls = score > 0.15 ? 'tag--profit' : (score < -0.15 ? 'tag--loss' : '');
    const ts = fmtUtcShort(item.published || item.timestamp || item.time || '');
    return `
      <li class="news-item">
        <div class="news-headline">${esc(title)}</div>
        <div class="news-meta mono">
          <span class="tag ${tagCls}">${label} (${score.toFixed(2)})</span>
          <span>${esc(src)}</span>
          ${ts !== '--' ? `<span>${esc(ts)} UTC</span>` : ''}
        </div>
      </li>
    `;
  }).join('');

  return `<div class="surface-panel"><ul class="news-list">${listHtml}</ul></div>`;
}
