/* Strict escaping, tabular financial formatting, and RFC-4180 CSV export */

export function esc(val) {
  return String(val == null ? '' : val)
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#39;');
}

export function fmtUsdt(val, decimals = 2, signed = false) {
  const n = Number(val);
  if (!Number.isFinite(n)) return '--';
  const absStr = Math.abs(n).toLocaleString('en-US', {
    minimumFractionDigits: decimals,
    maximumFractionDigits: decimals,
  });
  if (n < 0) return `-${absStr}`;
  if (signed && n > 0) return `+${absStr}`;
  return absStr;
}

export function fmtPct(val, decimals = 2, signed = true) {
  const n = Number(val);
  if (!Number.isFinite(n)) return '--';
  const sign = signed && n > 0 ? '+' : '';
  return `${sign}${n.toFixed(decimals)}%`;
}

export function fmtPrice(val) {
  const n = Number(val);
  if (!Number.isFinite(n) || n === 0) return '--';
  const abs = Math.abs(n);
  const d = abs >= 1000 ? 2 : abs >= 10 ? 3 : abs >= 1 ? 4 : 5;
  return n.toLocaleString('en-US', { minimumFractionDigits: d, maximumFractionDigits: d });
}

export function fmtCompactUsd(val) {
  const n = Number(val);
  if (!Number.isFinite(n) || n === 0) return '--';
  const abs = Math.abs(n);
  if (abs >= 1e9) return `${(n / 1e9).toFixed(2)}B`;
  if (abs >= 1e6) return `${(n / 1e6).toFixed(2)}M`;
  if (abs >= 1e3) return `${(n / 1e3).toFixed(1)}K`;
  return n.toFixed(2);
}

export function fmtCountdown(sec) {
  const s = Math.max(0, Math.floor(Number(sec) || 0));
  const m = Math.floor(s / 60);
  const r = s % 60;
  return `${String(m).padStart(2, '0')}m ${String(r).padStart(2, '0')}s`;
}

export function fmtUtcShort(iso) {
  if (!iso) return '--';
  const s = String(iso).replace('T', ' ').replace('Z', '');
  return s.slice(0, 16);
}

export function fmtAge(sec) {
  if (sec == null || !Number.isFinite(Number(sec))) return 'Unavailable';
  const s = Math.max(0, Math.round(Number(sec)));
  if (s < 60) return `${s}s ago`;
  const m = Math.floor(s / 60);
  if (m < 60) return `${m}m ${s % 60}s ago`;
  return `${Math.floor(m / 60)}h ${m % 60}m ago`;
}

export function pnlClass(val) {
  const n = Number(val);
  if (!Number.isFinite(n) || n === 0) return 'num-muted';
  return n > 0 ? 'num-profit' : 'num-loss';
}

export function downloadCsv(filename, headers, rows) {
  const escapeCell = (v) => {
    const s = String(v == null ? '' : v);
    if (/[",\n\r]/.test(s)) return `"${s.replace(/"/g, '""')}"`;
    return s;
  };
  const lines = [headers.map(escapeCell).join(',')];
  for (const r of rows) {
    lines.push(r.map(escapeCell).join(','));
  }
  const blob = new Blob([lines.join('\n')], { type: 'text/csv;charset=utf-8;' });
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  document.body.removeChild(a);
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}
