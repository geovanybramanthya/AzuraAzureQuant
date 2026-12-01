/* Lightweight Charts v4.2.1 Warm Parchment / Warm Charcoal theme-aware wrapper (self-hosted, zero CDN) */

function hexToRgba(color, alpha, fallback) {
  const m = String(color || '').trim().match(/^#([0-9a-f]{3}|[0-9a-f]{6})$/i);
  if (!m) return fallback;
  let hex = m[1];
  if (hex.length === 3) {
    hex = hex.split('').map((ch) => ch + ch).join('');
  }
  const r = parseInt(hex.slice(0, 2), 16);
  const g = parseInt(hex.slice(2, 4), 16);
  const b = parseInt(hex.slice(4, 6), 16);
  return `rgba(${r}, ${g}, ${b}, ${alpha})`;
}

function getThemeColors() {
  const cs = getComputedStyle(document.documentElement);
  const v = (name, fallback) => (cs.getPropertyValue(name).trim() || fallback);
  const isDark = document.documentElement.getAttribute('data-theme') === 'dark';

  const bg = v('--bg-surface', isDark ? '#211E19' : '#FEFCF7');
  const text = v('--text-secondary', isDark ? '#B6ADA0' : '#595246');
  const grid = v('--border-hairline', isDark ? '#342F28' : '#E2D9C5');
  const crosshair = v('--border-control', isDark ? '#8A8173' : '#7A705D');
  const accent = v('--accent', isDark ? '#63BFA4' : '#1F5C4D');
  const profit = v('--pnl-profit', isDark ? '#4ADE97' : '#16653E');
  const loss = v('--pnl-loss', isDark ? '#F87171' : '#B42318');

  return {
    bg,
    text,
    grid,
    crosshair,
    accent,
    profit,
    loss,
    areaTop: hexToRgba(accent, isDark ? 0.24 : 0.16, isDark ? 'rgba(99, 191, 164, 0.24)' : 'rgba(31, 92, 77, 0.16)'),
    areaBottom: hexToRgba(accent, 0.01, isDark ? 'rgba(99, 191, 164, 0.01)' : 'rgba(31, 92, 77, 0.01)'),
  };
}

function parseTimeToUnix(t) {
  if (typeof t === 'number') return t;
  const s = String(t || '').trim();
  if (/^\d{4}-\d{2}-\d{2}$/.test(s)) return s; // BusinessDay string supported natively
  const ms = Date.parse(s.includes('T') ? s : s.replace(' ', 'T') + 'Z');
  return Number.isFinite(ms) ? Math.floor(ms / 1000) : null;
}

export function mountEquityChart(container, points) {
  if (!container) return null;
  container.innerHTML = '';

  const LWC = window.LightweightCharts;
  if (!LWC || !Array.isArray(points) || points.length === 0) {
    container.innerHTML = `<div class="state-box" style="border:0;height:100%;justify-content:center;">
      <p class="state-title">Equity progression awaiting data points</p>
      <p class="state-desc">The curve updates automatically as positions open, close, or mark equity changes.</p>
    </div>`;
    return null;
  }

  // Deduplicate and strictly sort ascending by time for LightweightCharts
  const dedupMap = new Map();
  for (const pt of points) {
    const t = parseTimeToUnix(pt.time);
    const val = Number(pt.equity);
    if (t !== null && Number.isFinite(val)) {
      dedupMap.set(String(t), { time: t, value: val });
    }
  }
  const seriesData = Array.from(dedupMap.values()).sort((a, b) => {
    if (typeof a.time === 'number' && typeof b.time === 'number') return a.time - b.time;
    return String(a.time).localeCompare(String(b.time));
  });

  if (seriesData.length < 2) {
    const only = seriesData[0];
    container.innerHTML = `<div class="state-box" style="border:0;height:100%;justify-content:center;">
      <p class="state-title">Baseline equity recorded: ${only ? only.value.toFixed(2) : '--'} USDT</p>
      <p class="state-desc">This account has not recorded closed trade changes yet. Once the first trade settles, the session equity curve will plot here.</p>
    </div>`;
    return null;
  }

  const c = getThemeColors();
  const chart = LWC.createChart(container, {
    width: container.clientWidth || 600,
    height: container.clientHeight || 300,
    layout: {
      background: { type: LWC.ColorType.Solid, color: c.bg },
      textColor: c.text,
      fontFamily: "'IBM Plex Mono', monospace",
      fontSize: 13,
    },
    grid: {
      vertLines: { color: c.grid },
      horzLines: { color: c.grid },
    },
    rightPriceScale: { borderColor: c.grid },
    timeScale: { borderColor: c.grid, timeVisible: typeof seriesData[0].time === 'number', secondsVisible: false },
    crosshair: {
      mode: LWC.CrosshairMode.Magnet,
      vertLine: { color: c.crosshair, labelBackgroundColor: c.accent },
      horzLine: { color: c.crosshair, labelBackgroundColor: c.accent },
    },
  });

  const series = chart.addAreaSeries({
    lineColor: c.accent,
    topColor: c.areaTop,
    bottomColor: c.areaBottom,
    lineWidth: 2,
    priceFormat: { type: 'price', precision: 2, minMove: 0.01 },
  });
  series.setData(seriesData);
  chart.timeScale().fitContent();

  const ro = new ResizeObserver(() => {
    if (container.clientWidth > 0) {
      chart.applyOptions({ width: container.clientWidth, height: container.clientHeight || 300 });
    }
  });
  ro.observe(container);

  return {
    destroy() {
      ro.disconnect();
      chart.remove();
    },
  };
}

export function mountCandlestickChart(container, candles) {
  if (!container) return null;
  container.innerHTML = '';

  const LWC = window.LightweightCharts;
  if (!LWC || !Array.isArray(candles) || candles.length === 0) {
    container.innerHTML = `<div class="state-box" style="border:0;height:100%;justify-content:center;">
      <p class="state-title">Candlestick feed unavailable</p>
      <p class="state-desc">No OHLCV bars were returned for this pair and timeframe. Select another pair or retry refresh.</p>
    </div>`;
    return null;
  }

  const c = getThemeColors();
  const chart = LWC.createChart(container, {
    width: container.clientWidth || 600,
    height: container.clientHeight || 380,
    layout: {
      background: { type: LWC.ColorType.Solid, color: c.bg },
      textColor: c.text,
      fontFamily: "'IBM Plex Mono', monospace",
      fontSize: 13,
    },
    grid: {
      vertLines: { color: c.grid },
      horzLines: { color: c.grid },
    },
    rightPriceScale: { borderColor: c.grid },
    timeScale: { borderColor: c.grid, timeVisible: true, secondsVisible: false },
    crosshair: {
      vertLine: { color: c.crosshair, labelBackgroundColor: c.accent },
      horzLine: { color: c.crosshair, labelBackgroundColor: c.accent },
    },
  });

  const samplePrice = Number(candles[candles.length - 1]?.close || 1);
  const precision = samplePrice >= 1000 ? 2 : samplePrice >= 10 ? 3 : samplePrice >= 1 ? 4 : 5;
  const minMove = Number((10 ** -precision).toFixed(precision));

  const candleSeries = chart.addCandlestickSeries({
    upColor: c.profit,
    downColor: c.loss,
    borderUpColor: c.profit,
    borderDownColor: c.loss,
    wickUpColor: c.profit,
    wickDownColor: c.loss,
    priceFormat: { type: 'price', precision, minMove },
  });

  const sorted = [...candles].sort((a, b) => a.time - b.time);
  candleSeries.setData(sorted.map((b) => ({
    time: b.time,
    open: b.open,
    high: b.high,
    low: b.low,
    close: b.close,
  })));

  chart.timeScale().fitContent();

  const ro = new ResizeObserver(() => {
    if (container.clientWidth > 0) {
      chart.applyOptions({ width: container.clientWidth, height: container.clientHeight || 380 });
    }
  });
  ro.observe(container);

  return {
    destroy() {
      ro.disconnect();
      chart.remove();
    },
  };
}
