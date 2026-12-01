/* Zero-Trust API client for AZURA QUANT Dashboard */

async function requestJson(url, options = {}) {
  const res = await fetch(url, {
    credentials: 'same-origin',
    headers: { 'Content-Type': 'application/json', ...(options.headers || {}) },
    ...options,
  });
  if (res.status === 401) {
    window.location.href = '/';
    throw new Error('Session expired. Redirecting to sign in.');
  }
  const data = await res.json().catch(() => ({}));
  if (!res.ok) {
    throw new Error(data.error || `Request failed (${res.status})`);
  }
  return data;
}

export function fetchDeskData(mode) {
  const cleanMode = mode === 'paper' ? 'paper' : 'live';
  return requestJson(`/api/data?mode=${encodeURIComponent(cleanMode)}`);
}

export function fetchCandles(pair, tf = '1h', limit = 120) {
  const q = new URLSearchParams({ pair, tf, limit: String(limit) });
  return requestJson(`/api/candles?${q.toString()}`);
}

export function fetchBenchmark() {
  return requestJson('/api/benchmark');
}

export function postEmergencyClose({ mode, trade_id, confirm_symbol }) {
  return requestJson('/api/forceexit', {
    method: 'POST',
    body: JSON.stringify({ mode, trade_id, confirm_symbol, ordertype: 'market' }),
  });
}

export function postCancelOrder({ mode, trade_id, confirm_symbol }) {
  return requestJson('/api/cancel_order', {
    method: 'POST',
    body: JSON.stringify({ mode, trade_id, confirm_symbol }),
  });
}

export async function postLogout() {
  await fetch('/api/logout', { method: 'POST', credentials: 'same-origin' });
  window.location.href = '/';
}
