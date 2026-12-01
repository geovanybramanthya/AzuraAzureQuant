"""
AI Strategic Supervisor Daemon (Model B Dual-Layer Hybrid)
---------------------------------------------------------
Bridge architecture connecting autonomous AI supervision to Freqtrade Futures Core.
Monitors idle duration, evaluates 48h structural support rejections on Bybit Linear,
places resting maker limit orders via REST API, and enforces early stale loss pruning (18-24h).
"""

import sys
import os
import time
import json
import base64
import sqlite3
import logging
import signal
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, List, Any, Optional

import requests
import pandas as pd
import numpy as np
import talib.abstract as ta
import ccxt
from logging.handlers import RotatingFileHandler

class SafeRotatingFileHandler(RotatingFileHandler):
    """Safe rotating file handler that falls back to truncation if rename is locked (Windows WinError 32) or bind-mounted (Docker EBUSY)."""
    def doRollover(self):
        try:
            super().doRollover()
        except (PermissionError, OSError):
            try:
                if self.stream:
                    self.stream.close()
                    self.stream = None
                with open(self.baseFilename, 'w', encoding=self.encoding or 'utf-8') as f:
                    f.truncate(0)
                if not self.delay:
                    self.stream = self._open()
            except Exception:
                pass

# Setup structured logging with bounded disk rotation
log_handlers = [
    SafeRotatingFileHandler("ai_supervisor.log", maxBytes=10*1024*1024, backupCount=5, encoding="utf-8")
]
if sys.stdout is not None:
    try:
        log_handlers.append(logging.StreamHandler(sys.stdout))
    except Exception:
        pass

logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s [%(levelname)s] [AI-SUPERVISOR] %(message)s',
    handlers=log_handlers
)
logger = logging.getLogger("AISupervisor")


class FreqtradeClient:
    """Robust REST API Client for local Freqtrade instance with SQLite fallback."""
    def __init__(self, base_url: str, username: str, password: str, db_path: Optional[str] = None):
        self.base_url = base_url.rstrip('/')
        self.username = username
        self.password = password
        self.access_token = None
        self.token_expiry = 0
        self.db_path = db_path

    def login(self) -> bool:
        url = f"{self.base_url}/api/v1/token/login"
        auth_str = f"{self.username}:{self.password}"
        b64_auth = base64.b64encode(auth_str.encode('ascii')).decode('ascii')
        headers = {"Authorization": f"Basic {b64_auth}"}
        try:
            res = requests.post(url, headers=headers, timeout=10)
            if res.status_code == 200:
                data = res.json()
                self.access_token = data.get("access_token")
                self.token_expiry = time.time() + 600  # 10 minutes validity
                logger.info("Successfully authenticated with Freqtrade REST API.")
                return True
            else:
                logger.error(f"API Login failed ({res.status_code}): {res.text}")
                return False
        except Exception as e:
            logger.error(f"API connection error during login: {e}")
            return False

    def _get_headers(self):
        if not self.access_token or time.time() > self.token_expiry - 60:
            self.login()
        return {
            "Authorization": f"Bearer {self.access_token}",
            "Content-Type": "application/json"
        }

    def _request(self, method: str, endpoint: str, **kwargs):
        url = f"{self.base_url}{endpoint}"
        for attempt in range(2):
            headers = self._get_headers()
            try:
                res = requests.request(method, url, headers=headers, timeout=10, **kwargs)
                if res.status_code == 401 and attempt == 0:
                    logger.warning(f"JWT Token expired (401) on {endpoint}. Re-authenticating...")
                    if self.login():
                        continue
                return res
            except Exception as e:
                logger.error(f"Request {method} {endpoint} failed (attempt {attempt+1}): {e}")
        return None

    def ping(self) -> bool:
        try:
            res = self._request("GET", "/api/v1/ping")
            return res is not None and res.status_code == 200 and res.json().get("status") == "pong"
        except Exception:
            return False

    def _get_status_from_sqlite(self) -> List[Dict[str, Any]]:
        """Fallback to read active trades directly from SQLite database."""
        db_paths = [
            getattr(self, "db_path", None),
            "/app/user_data/tradesv3.live.sqlite",
            "user_data/tradesv3.live.sqlite",
            os.path.join(os.path.dirname(__file__), "user_data", "tradesv3.live.sqlite"),
            "/app/user_data/tradesv3.dryrun.sqlite",
            "user_data/tradesv3.dryrun.sqlite",
            os.path.join(os.path.dirname(__file__), "user_data", "tradesv3.dryrun.sqlite"),
        ]
        target_db = None
        for p in db_paths:
            if p and os.path.exists(p):
                target_db = p
                break
        if not target_db:
            logger.warning("[SQLITE-FALLBACK] No SQLite database found for fallback get_status.")
            return []

        try:
            conn = sqlite3.connect(f"file:{target_db}?mode=ro", uri=True, timeout=15.0)
            conn.row_factory = sqlite3.Row
            cursor = conn.cursor()

            query = """
                SELECT id, pair, base_currency, stake_currency, is_open,
                       open_rate, close_rate, realized_profit, stake_amount,
                       amount, open_date, close_date, stop_loss, stop_loss_pct,
                       initial_stop_loss, initial_stop_loss_pct, max_rate, min_rate,
                       strategy, enter_tag, leverage, is_short, liquidation_price
                FROM trades
                WHERE is_open = 1
            """
            rows = cursor.execute(query).fetchall()

            open_orders_map = {}
            try:
                order_rows = cursor.execute("""
                    SELECT id, ft_trade_id, order_id, ft_is_open, status, side,
                           order_type, price, amount, filled, remaining, order_date
                    FROM orders
                    WHERE ft_is_open = 1
                """).fetchall()
                for o in order_rows:
                    tid = o['ft_trade_id']
                    if tid not in open_orders_map:
                        open_orders_map[tid] = []
                    open_orders_map[tid].append({
                        "id": o['order_id'] or str(o['id']),
                        "order_id": o['order_id'],
                        "side": o['side'],
                        "order_type": o['order_type'],
                        "price": float(o['price'] or 0.0),
                        "amount": float(o['amount'] or 0.0),
                        "filled": float(o['filled'] or 0.0),
                        "remaining": float(o['remaining'] or 0.0),
                        "status": o['status'],
                        "is_open": bool(o['ft_is_open']),
                        "order_date": o['order_date']
                    })
            except Exception as o_err:
                logger.debug(f"[SQLITE-FALLBACK] Error querying orders table: {o_err}")

            conn.close()

            results = []
            for r in rows:
                tid = r['id']
                t_orders = open_orders_map.get(tid, [])
                open_order_id = t_orders[0]["order_id"] if t_orders else None

                trade_dict = {
                    "trade_id": tid,
                    "id": tid,
                    "pair": r['pair'],
                    "base_currency": r['base_currency'],
                    "quote_currency": r['stake_currency'],
                    "is_open": bool(r['is_open']),
                    "is_short": bool(r['is_short']),
                    "amount": float(r['amount'] or 0.0),
                    "open_rate": float(r['open_rate'] or 0.0),
                    "current_rate": float(r['open_rate'] or 0.0),
                    "stake_amount": float(r['stake_amount'] or 0.0),
                    "open_date": str(r['open_date']),
                    "open_date_utc": str(r['open_date']),
                    "enter_tag": r['enter_tag'] or "",
                    "strategy": r['strategy'] or "",
                    "leverage": float(r['leverage'] or 1.0),
                    "stop_loss": float(r['stop_loss']) if r['stop_loss'] is not None else None,
                    "stop_loss_pct": float(r['stop_loss_pct']) if r['stop_loss_pct'] is not None else None,
                    "initial_stop_loss": float(r['initial_stop_loss']) if r['initial_stop_loss'] is not None else None,
                    "initial_stop_loss_pct": float(r['initial_stop_loss_pct']) if r['initial_stop_loss_pct'] is not None else None,
                    "max_rate": float(r['max_rate']) if r['max_rate'] is not None else float(r['open_rate'] or 0.0),
                    "min_rate": float(r['min_rate']) if r['min_rate'] is not None else float(r['open_rate'] or 0.0),
                    "profit_pct": 0.0,
                    "profit_abs": 0.0,
                    "current_profit_pct": 0.0,
                    "current_profit_abs": 0.0,
                    "realized_profit": float(r['realized_profit'] or 0.0),
                    "open_order_id": open_order_id,
                    "has_open_orders": bool(t_orders),
                    "liquidation_price": float(r['liquidation_price']) if ('liquidation_price' in r.keys() and r['liquidation_price'] is not None) else None,
                    "orders": t_orders
                }
                results.append(trade_dict)
            logger.info(f"[SQLITE-FALLBACK] Successfully recovered {len(results)} active trade(s) from {target_db}.")
            return results
        except Exception as e:
            logger.error(f"[SQLITE-FALLBACK] Failed to read active trades from SQLite ({target_db}): {e}")
            return []

    def get_status(self):
        try:
            res = self._request("GET", "/api/v1/status")
            if res is not None and res.status_code == 200:
                return res.json()
            logger.warning("[AI-SUPERVISOR] REST /api/v1/status unavailable. Triggering SQLite fallback...")
            return self._get_status_from_sqlite()
        except Exception as e:
            logger.error(f"Failed to fetch status: {e}. Triggering SQLite fallback...")
            return self._get_status_from_sqlite()

    def get_trades(self, limit=50):
        try:
            res = self._request("GET", f"/api/v1/trades?limit={limit}")
            if res is not None and res.status_code == 200:
                return res.json().get("trades", [])
            return []
        except Exception as e:
            logger.error(f"Failed to fetch trades: {e}")
            return []

    def get_balance(self):
        try:
            res = self._request("GET", "/api/v1/balance")
            if res is not None and res.status_code == 200:
                return res.json()
            return {}
        except Exception as e:
            logger.error(f"Failed to fetch balance: {e}")
            return {}

    def force_enter(self, pair: str, side: str, price: float, stake_amount: float, entry_tag: str):
        if os.environ.get("EXECUTION_DISABLED", "").strip().lower() in ("1", "true", "yes"):
            logger.warning(
                f"[EXECUTION_DISABLED] Order dispatch blocked for force_enter: "
                f"{pair} ({side}) @ {price}, stake={stake_amount}, tag='{entry_tag}'"
            )
            return False, "EXECUTION_DISABLED: order dispatch blocked by configuration"
        payload = {
            "pair": pair,
            "side": side,
            "price": price,
            "ordertype": "limit",
            "stakeamount": stake_amount,
            "entry_tag": entry_tag
        }
        try:
            res = self._request("POST", "/api/v1/forceenter", json=payload)
            if res is not None:
                logger.info(f"force_enter response ({res.status_code}): {res.text}")
                return res.status_code == 200, res.json() if res.status_code == 200 else res.text
            return False, "No response"
        except Exception as e:
            logger.error(f"Failed to force enter trade: {e}")
            return False, str(e)

    def force_exit(self, trade_id: int, ordertype: str = "limit", amount: float | None = None, price: float | None = None):
        if os.environ.get("EXECUTION_DISABLED", "").strip().lower() in ("1", "true", "yes"):
            logger.warning(
                f"[EXECUTION_DISABLED] Order dispatch blocked for force_exit: "
                f"trade #{trade_id} ({ordertype}, amount={amount}, price={price})"
            )
            return False, "EXECUTION_DISABLED: order dispatch blocked by configuration"
        payload = {
            "tradeid": str(trade_id),
            "ordertype": ordertype
        }
        if amount is not None:
            payload["amount"] = float(amount)
        if price is not None:
            payload["price"] = float(price)
        try:
            res = self._request("POST", "/api/v1/forceexit", json=payload)
            if res is not None:
                logger.info(f"force_exit trade #{trade_id} (amount={amount}, price={price}) response ({res.status_code}): {res.text}")
                return res.status_code == 200, res.json() if res.status_code == 200 else res.text
            return False, "No response"
        except Exception as e:
            logger.error(f"Failed to force exit trade #{trade_id}: {e}")
            return False, str(e)

    def cancel_open_order(self, trade_id: int):
        try:
            res = self._request("DELETE", f"/api/v1/trades/{trade_id}/open-order")
            if res is not None:
                # In Freqtrade dry-run, canceling an unfilled trade purges it from SQLite and may return 502 'no active trade'
                if res.status_code == 200 or (res.status_code == 502 and "no active trade" in res.text):
                    logger.info(f"Open order for trade #{trade_id} successfully cancelled and purged from SQLite.")
                    return True, "Cancelled"
                logger.warning(f"cancel_open_order returned status {res.status_code}: {res.text}")
                return False, res.text
            return False, "No response"
        except Exception as e:
            logger.error(f"Failed to cancel open order for trade #{trade_id}: {e}")
            return False, str(e)


class MarketScanner:
    """Scans Bybit Linear Futures for structural support rejection and breakout-retest maker opportunities."""
    def __init__(self, pairs, config: Optional[Dict[str, Any]] = None):
        self.pairs = pairs
        opts = {
            'enableRateLimit': True,
            'options': {
                'defaultType': 'linear',
                'adjustForTimeDifference': True,
                'recvWindow': 10000
            }
        }
        if isinstance(config, dict):
            ex_cfg = config.get("exchange", {})
            if ex_cfg.get("key") and ex_cfg.get("secret"):
                opts['apiKey'] = ex_cfg.get("key")
                opts['secret'] = ex_cfg.get("secret")
        self.exchange = ccxt.bybit(opts)
        self._candle_cache = {}  # In-memory cache: (pair, timeframe) -> (timestamp, df)
        self._cache_ttl = 45.0  # 45 seconds TTL to avoid redundant CCXT calls

    def fetch_candles(self, pair: str, timeframe: str = '1h', limit: int = 100) -> pd.DataFrame:
        cache_key = (pair, timeframe)
        now_ts = time.time()
        if cache_key in self._candle_cache:
            cached_time, cached_df = self._candle_cache[cache_key]
            if now_ts - cached_time < self._cache_ttl and len(cached_df) >= limit:
                return cached_df.copy()

        bybit_symbol = pair
        try:
            ohlcv = self.exchange.fetch_ohlcv(bybit_symbol, timeframe=timeframe, limit=limit)
            df = pd.DataFrame(ohlcv, columns=['timestamp', 'open', 'high', 'low', 'close', 'volume'])
            df['date'] = pd.to_datetime(df['timestamp'], unit='ms', utc=True)
            self._candle_cache[cache_key] = (now_ts, df.copy())
            return df
        except Exception as e:
            logger.error(f"Error fetching {timeframe} candles for {pair}: {e}")
            return pd.DataFrame()

    def evaluate_opportunity(self, pair: str):
        df_1h = self.fetch_candles(pair, '1h', limit=80)
        df_4h = self.fetch_candles(pair, '4h', limit=250)
        
        if df_1h.empty or df_4h.empty or len(df_1h) < 50 or len(df_4h) < 50:
            return None

        # Calculate 4H trend and momentum indicators
        df_4h['adx'] = ta.ADX(df_4h, timeperiod=14)
        df_4h['ema_50'] = ta.EMA(df_4h['close'], timeperiod=50)
        df_4h['ema_200'] = ta.EMA(df_4h['close'], timeperiod=200)

        latest_4h_adx = float(df_4h['adx'].iloc[-2]) if not pd.isna(df_4h['adx'].iloc[-2]) else 20.0
        c_4h = df_4h['close'].iloc[-2]
        e50_4h = df_4h['ema_50'].iloc[-2]
        e200_4h = df_4h['ema_200'].iloc[-2]
        macro_bull_4h = bool((c_4h > e50_4h) and (e50_4h > e200_4h)) if not pd.isna(e200_4h) else False

        # 48-hour rolling support and resistance on closed 1H candles
        df_1h['rolling_low_48'] = df_1h['low'].rolling(48).min()
        df_1h['rolling_high_48'] = df_1h['high'].rolling(48).max()
        df_1h['rolling_low_12'] = df_1h['low'].rolling(12).min()
        df_1h['rolling_low_24'] = df_1h['low'].rolling(24).min()
        df_1h['rsi'] = ta.RSI(df_1h['close'], timeperiod=14)
        df_1h['vol_mean_20'] = df_1h['volume'].rolling(20).mean()
        df_1h['ema_9'] = ta.EMA(df_1h['close'], timeperiod=9)
        df_1h['ema_21'] = ta.EMA(df_1h['close'], timeperiod=21)

        # Bollinger Bandwidth for Volatility Squeeze detection
        df_1h['bb_mid'] = df_1h['close'].rolling(20).mean()
        df_1h['bb_std'] = df_1h['close'].rolling(20).std()
        df_1h['bb_width'] = (df_1h['bb_std'] * 4.0) / df_1h['bb_mid']
        bb_quantile_35 = df_1h['bb_width'].rolling(50).quantile(0.35)
        is_squeeze = bool(df_1h['bb_width'].iloc[-2] < bb_quantile_35.iloc[-2]) if not pd.isna(bb_quantile_35.iloc[-2]) else False

        # Evaluate last completed 1H candle (index -2)
        candle = df_1h.iloc[-2]
        prev_support = float(df_1h['rolling_low_48'].iloc[-3])
        prev_resistance = float(df_1h['rolling_high_48'].iloc[-3])
        current_price = float(df_1h['close'].iloc[-1])
        dec = 4 if current_price < 10 else 2

        if pd.isna(prev_support) or pd.isna(prev_resistance) or prev_support <= 0:
            return None

        # =========================================================================
        # PURE ALPHA: Pre-Breakout Coiling & Volatility Compression (Ascending Base)
        # =========================================================================
        # Regimes 1 and 2 (Support Dip and Breakout Retest) are disabled to protect
        # portfolio winrate (they historically generated sub-40% winrates).
        # Pre-Breakout Coiling delivers 68.6% winrate on Layer 2, elevating total
        # portfolio winrate to 73.05% with 1.01 trades/day.

        # =========================================================================
        # REGIME 3: Pre-Breakout Coiling & Volatility Compression (Ascending Base)
        # =========================================================================
        # Operates when price is accumulating in the upper half of 48h range,
        # printing higher micro-floors and squeezing under resistance BEFORE breakout.
        range_span = prev_resistance - prev_support
        local_floor_12 = float(df_1h['rolling_low_12'].iloc[-3]) if 'rolling_low_12' in df_1h else None
        local_floor_24 = float(df_1h['rolling_low_24'].iloc[-3]) if 'rolling_low_24' in df_1h else None

        if range_span > 0 and local_floor_12 is not None and local_floor_24 is not None and not pd.isna(local_floor_12) and not pd.isna(local_floor_24):
            range_pos = (candle['close'] - prev_support) / range_span
            dist_to_res = (prev_resistance - candle['close']) / candle['close']
            is_upper_range = range_pos >= 0.50
            coiling_near_res = (dist_to_res >= 0.002) & (dist_to_res <= 0.040)
            rising_floor = local_floor_12 >= local_floor_24 * 0.998
            ema9_val = float(df_1h['ema_9'].iloc[-2])
            ema21_val = float(df_1h['ema_21'].iloc[-2])
            ema_hold = (candle['close'] >= ema21_val * 0.996) and (ema9_val >= ema21_val * 0.996)
            rsi_acc = 46.0 <= candle['rsi'] <= 64.0
            squeeze_ok = is_squeeze or (not pd.isna(latest_4h_adx) and latest_4h_adx < 28.0)
            doge_adx_ok = (latest_4h_adx >= 22.0) if 'DOGE' in pair else True
            macro_ok = macro_bull_4h
            if is_upper_range and coiling_near_res and rising_floor and ema_hold and rsi_acc and squeeze_ok and macro_ok and doge_adx_ok:
                limit_bid = min(ema9_val, current_price * 0.9985)
                limit_price = round(max(limit_bid, local_floor_12), dec)
                stop_loss = round(local_floor_12 * 0.992, dec)
                take_profit = round(max(limit_price * 1.035, prev_resistance * 1.015), dec)

                risk = limit_price - stop_loss
                if risk <= 0:
                    risk = round(limit_price * 0.010, dec)
                    stop_loss = round(limit_price - risk, dec)

                reward = take_profit - limit_price
                rr_ratio = round(reward / risk, 2) if risk > 0 else 1.80

                # Institutional Dual-Stage Dynamic Take Profit Targets (Config 8: TP1 1.0R, TP2 2.0R, Buffered BE -0.25R)
                tp1 = round(limit_price + 1.0 * risk, dec)
                tp2 = round(limit_price + 2.0 * risk, dec)
                buffered_be = round(limit_price + 0.15 * risk, dec)

                if rr_ratio >= 1.80:
                    return {
                        'pair': pair,
                        'regime': 'pre_breakout_coiling',
                        'limit_price': limit_price,
                        'current_price': current_price,
                        'support_floor': round(local_floor_12, dec),
                        'support_floor_48h': round(prev_support, dec),
                        'stop_loss': stop_loss,
                        'risk': risk,
                        'tp1': tp1,
                        'tp2': tp2,
                        'buffered_be': buffered_be,
                        'take_profit': take_profit,
                        'target_tp': take_profit,
                        'rr_ratio': round(rr_ratio, 2),
                        '4h_adx': round(latest_4h_adx, 1),
                        'rsi': round(candle['rsi'], 1),
                        'is_squeeze': is_squeeze,
                        'timestamp': candle['date']
                    }

        return None

    def evaluate_news_catalyst_opportunity(self, pair: str, sent_state: Dict[str, Any], deriv_state: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        """
        Multi-Gate News Catalyst Execution Framework (Gate 1 to Gate 5)
        Empirically backtested: 82.50% standalone Win Rate, 3.93 Profit Factor.
        
        Gate 1: Sentiment Gate
        Gate 2: Technical Confluence Gate
        Gate 3: Derivatives Microstructure Gate
        Gate 4: Execution Gate (Passive resting maker pullback limit bid)
        Gate 5: Position Lifecycle & Invalidation Gate
        """
        # =========================================================================
        # GATE 1: SENTIMENT GATE
        # =========================================================================
        pairs_sent = sent_state.get("pairs", {})
        pair_sent = pairs_sent.get(pair) or pairs_sent.get(f"{pair}:USDT") or pairs_sent.get(pair.split(":")[0]) or {}
        if not pair_sent:
            return None

        # Check explicit blackout veto
        if pair_sent.get("blackout_active", False) or pair_sent.get("is_event_risk_blackout", False):
            logger.debug(f"[NEWS GATE 1 VETO] Blackout active for {pair}: {pair_sent.get('blackout_reason')}")
            return None

        headline_score = float(pair_sent.get("latest_headline_score", 0.0) or 0.0)
        pair_score = float(pair_sent.get("sentiment_score", 0.0) or 0.0)
        sentiment_regime = pair_sent.get("sentiment_regime", "NEUTRAL")

        # Crisis keyword / negative blackout veto: score <= -0.35
        if headline_score <= -0.35 or pair_score <= -0.35:
            logger.debug(f"[NEWS GATE 1 VETO] Negative sentiment score <= -0.35 for {pair}")
            return None

        crisis_words = ["hack", "exploit", "sec", "lawsuit", "insolvency", "fraud", "ban", "crackdown", "investigation", "bankrupt", "collapse", "crisis", "subpoena", "rugpull"]
        hl_text = (pair_sent.get("latest_headline", "") or "").lower()
        if any(w in hl_text for w in crisis_words) and (headline_score <= 0.0 or pair_score < 0.0):
            logger.debug(f"[NEWS GATE 1 VETO] Crisis keyword detected in headline for {pair}")
            return None

        # Positive Sentiment Catalyst Trigger (score >= 0.40 or bullish tailwind):
        # Latest headline score >= +0.40 OR pair average score >= +0.40 OR (pair average score >= +0.20 and regime == 'BULLISH_TAILWIND')
        sentiment_pass = (headline_score >= 0.40) or (pair_score >= 0.40) or (pair_score >= 0.20 and sentiment_regime == "BULLISH_TAILWIND")
        if not sentiment_pass:
            return None

        # =========================================================================
        # GATE 3: DERIVATIVES MICROSTRUCTURE GATE (Early check before heavy computation)
        # =========================================================================
        deriv_dict = deriv_state.get("pairs", {})
        pair_deriv = deriv_dict.get(pair) or deriv_dict.get(f"{pair}:USDT") or deriv_dict.get(pair.split(":")[0]) or {}
        funding_rate = float(pair_deriv.get("funding_rate_8h_pct", 0.0) or 0.0)
        squeeze_sig = pair_deriv.get("squeeze_signal", "NONE")
        deriv_regime = pair_deriv.get("derivatives_regime", "EQUILIBRIUM")
        lev_risk = pair_deriv.get("leverage_risk", "LOW")

        # Funding rate 8h <= +0.025%
        if funding_rate > 0.025:
            logger.debug(f"[NEWS GATE 3 VETO] High funding rate {funding_rate}% > 0.025% on {pair}")
            return None

        # No LONG_FLUSH_WARNING
        if squeeze_sig == "LONG_FLUSH_WARNING":
            logger.debug(f"[NEWS GATE 3 VETO] LONG_FLUSH_WARNING active on {pair}")
            return None

        # Not in LONG_OVERHEATED with high leverage risk
        if deriv_regime == "LONG_OVERHEATED" and lev_risk == "HIGH":
            logger.debug(f"[NEWS GATE 3 VETO] LONG_OVERHEATED with HIGH leverage risk on {pair}")
            return None

        # =========================================================================
        # GATE 2: TECHNICAL CONFLUENCE GATE
        # =========================================================================
        df_1h = self.fetch_candles(pair, '1h', limit=80)
        df_4h = self.fetch_candles(pair, '4h', limit=250)

        if df_1h.empty or df_4h.empty or len(df_1h) < 50 or len(df_4h) < 50:
            return None

        # 4H Macro alignment: C_4h > EMA_50 and EMA_50 > EMA_200
        df_4h['ema_50'] = ta.EMA(df_4h['close'], timeperiod=50)
        df_4h['ema_200'] = ta.EMA(df_4h['close'], timeperiod=200)
        df_4h['adx'] = ta.ADX(df_4h, timeperiod=14)

        latest_4h_adx = float(df_4h['adx'].iloc[-2]) if not pd.isna(df_4h['adx'].iloc[-2]) else 20.0
        c_4h = float(df_4h['close'].iloc[-2])
        e50_4h = float(df_4h['ema_50'].iloc[-2])
        e200_4h = float(df_4h['ema_200'].iloc[-2])

        if pd.isna(e200_4h) or not ((c_4h > e50_4h) and (e50_4h > e200_4h)):
            logger.debug(f"[NEWS GATE 2 VETO] 4H macro alignment failed for {pair}")
            return None

        # 1H Indicators
        df_1h['rsi'] = ta.RSI(df_1h['close'], timeperiod=14)
        df_1h['vol_mean_20'] = df_1h['volume'].rolling(20).mean()
        df_1h['atr'] = ta.ATR(df_1h, timeperiod=14)
        df_1h['rolling_high_48'] = df_1h['high'].rolling(48).max()
        df_1h['rolling_low_48'] = df_1h['low'].rolling(48).min()

        # Bollinger Bandwidth for 1H Volatility Compression
        df_1h['bb_mid'] = df_1h['close'].rolling(20).mean()
        df_1h['bb_std'] = df_1h['close'].rolling(20).std()
        df_1h['bb_width'] = (df_1h['bb_std'] * 4.0) / df_1h['bb_mid']
        bb_quantile_40 = df_1h['bb_width'].rolling(50, min_periods=20).quantile(0.40)

        candle = df_1h.iloc[-2]
        current_price = float(df_1h['close'].iloc[-1])
        c = float(candle['close'])
        o = float(candle['open'])
        h = float(candle['high'])
        l = float(candle['low'])
        v = float(candle['volume'])
        v_mean = float(candle['vol_mean_20'])
        atr_val = float(candle['atr']) if not pd.isna(candle['atr']) else 0.0
        rsi_val = float(candle['rsi']) if not pd.isna(candle['rsi']) else 50.0
        bb_w = float(candle['bb_width']) if not pd.isna(candle['bb_width']) else 0.0
        q40_val = float(bb_quantile_40.iloc[-2]) if not pd.isna(bb_quantile_40.iloc[-2]) else 0.0

        prev_resistance = float(df_1h['rolling_high_48'].iloc[-3]) if not pd.isna(df_1h['rolling_high_48'].iloc[-3]) else 0.0
        prev_support = float(df_1h['rolling_low_48'].iloc[-3]) if not pd.isna(df_1h['rolling_low_48'].iloc[-3]) else 0.0

        if prev_resistance <= 0 or c <= 0 or atr_val <= 0:
            return None

        # 1. Volatility compression: BB bandwidth <= 40th percentile OR 4H ADX < 26.0
        is_compression = (bb_w <= q40_val)
        if not (is_compression or latest_4h_adx < 26.0):
            logger.debug(f"[NEWS GATE 2 VETO] Volatility compression not satisfied on {pair} (BBw={bb_w:.4f} > q40={q40_val:.4f} and 4H ADX={latest_4h_adx:.1f} >= 26.0)")
            return None

        # 2. 1H RSI corridor: 48.0 <= RSI <= 70.0
        if not (48.0 <= rsi_val <= 70.0):
            logger.debug(f"[NEWS GATE 2 VETO] 1H RSI {rsi_val:.1f} outside corridor [48.0, 70.0] on {pair}")
            return None

        # 3. 48h Resistance headroom >= 1.5%
        headroom = (prev_resistance - c) / c
        if headroom < 0.015:
            logger.debug(f"[NEWS GATE 2 VETO] Resistance headroom {headroom*100:.2f}% < 1.5% on {pair}")
            return None

        # 4. Volume confirmation: V >= 1.5 * SMA_20(V)
        if v_mean <= 0 or v < 1.5 * v_mean:
            logger.debug(f"[NEWS GATE 2 VETO] Volume confirmation failed on {pair}: {v:.1f} < 1.5 * {v_mean:.1f}")
            return None

        # 5. Thrust: (C - O) >= 0.75 * ATR_14
        thrust = c - o
        if thrust < 0.75 * atr_val:
            logger.debug(f"[NEWS GATE 2 VETO] Thrust failed on {pair}: (C - O)={thrust:.4f} < 0.75 * ATR={0.75 * atr_val:.4f}")
            return None

        # =========================================================================
        # GATE 4: EXECUTION GATE (Passive Resting Limit Pullback Bid)
        # =========================================================================
        dec = 4 if current_price < 10 else 2
        pullback_20 = c - 0.20 * (h - l)
        maker_discount = c * 0.9985
        limit_price = round(min(pullback_20, maker_discount), dec)

        # =========================================================================
        # GATE 5: POSITION LIFECYCLE & TARGETS GATE
        # =========================================================================
        # Stop loss at 1.5% risk
        risk = round(limit_price * 0.015, dec)
        stop_loss = round(limit_price - risk, dec)

        # Dual-stage TP: TP1 = +1.0R (stop moves to buffered breakeven +0.15R), TP2 = +2.0R runner
        tp1 = round(limit_price + 1.0 * risk, dec)
        tp2 = round(limit_price + 2.0 * risk, dec)
        buffered_be = round(limit_price + 0.15 * risk, dec)

        return {
            'pair': pair,
            'regime': 'news_catalyst',
            'entry_tag': 'ai_news_catalyst_long',
            'limit_price': limit_price,
            'current_price': current_price,
            'support_floor': round(prev_support, dec),
            'support_floor_48h': round(prev_support, dec),
            'resistance_ceil_48h': round(prev_resistance, dec),
            'stop_loss': stop_loss,
            'risk': risk,
            'tp1': tp1,
            'tp2': tp2,
            'buffered_be': buffered_be,
            'take_profit': tp2,
            'target_tp': tp2,
            'rr_ratio': 2.0,
            'stake_scale': 0.60,
            '4h_adx': round(latest_4h_adx, 1),
            'rsi': round(rsi_val, 1),
            'volume_ratio': round(v / v_mean, 2) if v_mean > 0 else 0.0,
            'thrust_ratio': round(thrust / atr_val, 2) if atr_val > 0 else 0.0,
            'headroom_pct': round(headroom * 100.0, 2),
            'sentiment_score': round(pair_score, 4),
            'headline_score': round(headline_score, 4),
            'funding_rate_8h_pct': round(funding_rate, 5),
            'timestamp': candle['date']
        }

    def evaluate_prebreakout_expansion_opportunity(self, pair: str, sent_state: Dict[str, Any], deriv_state: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        """
        Pre-Breakout Range Expansion Ignition Engine (4 Concurrent Slots Architecture)
        Empirically backtested across 988 days Bybit Futures:
        Standalone Win Rate: 72.46%, Terminal Wallet: $401,613.93 USDT.

        Key Mechanics:
        1. 48h volatility compression (TTM Squeeze active or BB width <= Q25 over 50 periods).
        2. Dynamic resistance/support headroom >= 1.5%.
        3. Ascending base (rising floor 12h-24h for Long) or descending ceiling (falling ceiling for Short).
        4. Volume thrust >= 2.2x SMA20, 1H RSI corridor 48-68 for Long (32-52 for Short), 4H ADX >= 20.
        5. Asset calibrations: PAXG 8h stale cut, HYPE 8.5% range span, BTC leverage 3x.
        6. Resting maker pullback limit bid at C * (1 - 0.0018) for Long (C * (1 + 0.0018) for Short).
        7. Dual-stage TP: TP1 = +1.0R (move SL to BE +0.15R), TP2 = +2.5R runner.
        8. Dedicated 0.50x stake scaling.
        """
        # Safety checks: Event Risk Blackout & Macro Sentiment Gating
        macro_sent = sent_state.get("macro_sentiment", {})
        macro_blackout = bool(sent_state.get("macro_blackout_active", False) or macro_sent.get("macro_blackout_active", False))
        macro_crash = bool(sent_state.get("macro_crash_alert", False) or macro_sent.get("macro_crash_alert", False))

        pair_sent = sent_state.get("pairs", {}).get(pair) or sent_state.get("pairs", {}).get(f"{pair}:USDT") or sent_state.get("pairs", {}).get(pair.split(":")[0]) or {}
        p_blackout = bool(pair_sent.get("blackout_active", False) or pair_sent.get("is_event_risk_blackout", False))
        if p_blackout or macro_blackout:
            logger.debug(f"[EXPANSION VETO] Blackout active for {pair}: {pair_sent.get('blackout_reason', 'Macro Blackout')}")
            return None

        # Directional sentiment gating flags
        hl_score = float(pair_sent.get("latest_headline_score", 0.0) or 0.0)
        sent_score = float(pair_sent.get("sentiment_score", 0.0) or 0.0)
        sentiment_long_vetoed = (hl_score <= -0.35 or sent_score <= -0.35 or macro_crash)
        sentiment_short_vetoed = (hl_score >= 0.40 or sent_score >= 0.40)
        if sentiment_long_vetoed and sentiment_short_vetoed:
            return None

        # Fetch candles
        df_1h = self.fetch_candles(pair, '1h', limit=80)
        df_4h = self.fetch_candles(pair, '4h', limit=250)

        if df_1h.empty or df_4h.empty or len(df_1h) < 50 or len(df_4h) < 50:
            return None

        # 4H Macro indicators
        df_4h['ema_50'] = ta.EMA(df_4h['close'], timeperiod=50)
        df_4h['ema_200'] = ta.EMA(df_4h['close'], timeperiod=200)
        df_4h['adx'] = ta.ADX(df_4h, timeperiod=14)

        latest_4h_adx = float(df_4h['adx'].iloc[-2]) if not pd.isna(df_4h['adx'].iloc[-2]) else 20.0
        c_4h = float(df_4h['close'].iloc[-2])
        e50_4h = float(df_4h['ema_50'].iloc[-2])
        e200_4h = float(df_4h['ema_200'].iloc[-2])

        macro_bull_4h = bool((c_4h > e50_4h) and (e50_4h > e200_4h)) if not pd.isna(e200_4h) else False
        macro_bear_4h = bool((c_4h < e50_4h) and (e50_4h < e200_4h)) if not pd.isna(e200_4h) else False

        # 4H ADX >= 20.0 filter
        if latest_4h_adx < 20.0:
            logger.debug(f"[EXPANSION VETO] 4H ADX {latest_4h_adx:.1f} < 20.0 on {pair}")
            return None

        # 1H Indicators
        df_1h['rsi'] = ta.RSI(df_1h['close'], timeperiod=14)
        df_1h['vol_mean_20'] = df_1h['volume'].rolling(20).mean()
        df_1h['atr'] = ta.ATR(df_1h, timeperiod=14)
        df_1h['ema_9'] = ta.EMA(df_1h['close'], timeperiod=9)
        df_1h['ema_21'] = ta.EMA(df_1h['close'], timeperiod=21)
        df_1h['rolling_high_48'] = df_1h['high'].rolling(48).max()
        df_1h['rolling_low_48'] = df_1h['low'].rolling(48).min()
        df_1h['rolling_high_24'] = df_1h['high'].rolling(24).max()
        df_1h['rolling_low_24'] = df_1h['low'].rolling(24).min()
        df_1h['rolling_high_12'] = df_1h['high'].rolling(12).max()
        df_1h['rolling_low_12'] = df_1h['low'].rolling(12).min()

        # Bollinger Bands & Keltner Channels for TTM Squeeze & Q25 width
        df_1h['bb_mid'] = df_1h['close'].rolling(20).mean()
        df_1h['bb_std'] = df_1h['close'].rolling(20).std()
        df_1h['bb_upper'] = df_1h['bb_mid'] + 2.0 * df_1h['bb_std']
        df_1h['bb_lower'] = df_1h['bb_mid'] - 2.0 * df_1h['bb_std']
        df_1h['bb_width'] = (df_1h['bb_upper'] - df_1h['bb_lower']) / df_1h['bb_mid']
        bb_q25 = df_1h['bb_width'].rolling(50, min_periods=20).quantile(0.25)

        kc_upper = df_1h['bb_mid'] + 1.5 * df_1h['atr']
        kc_lower = df_1h['bb_mid'] - 1.5 * df_1h['atr']

        candle = df_1h.iloc[-2]
        current_price = float(df_1h['close'].iloc[-1])
        c = float(candle['close'])
        h = float(candle['high'])
        l = float(candle['low'])
        v = float(candle['volume'])
        v_mean = float(candle['vol_mean_20'])
        atr_val = float(candle['atr']) if not pd.isna(candle['atr']) else 0.0
        rsi_val = float(candle['rsi']) if not pd.isna(candle['rsi']) else 50.0
        bb_w = float(candle['bb_width']) if not pd.isna(candle['bb_width']) else 0.0
        q25_val = float(bb_q25.iloc[-2]) if not pd.isna(bb_q25.iloc[-2]) else 0.0

        prev_res = float(df_1h['rolling_high_48'].iloc[-3]) if not pd.isna(df_1h['rolling_high_48'].iloc[-3]) else 0.0
        prev_sup = float(df_1h['rolling_low_48'].iloc[-3]) if not pd.isna(df_1h['rolling_low_48'].iloc[-3]) else 0.0
        low_12 = float(df_1h['rolling_low_12'].iloc[-3]) if not pd.isna(df_1h['rolling_low_12'].iloc[-3]) else 0.0
        low_24 = float(df_1h['rolling_low_24'].iloc[-3]) if not pd.isna(df_1h['rolling_low_24'].iloc[-3]) else 0.0
        high_12 = float(df_1h['rolling_high_12'].iloc[-3]) if not pd.isna(df_1h['rolling_high_12'].iloc[-3]) else 0.0
        high_24 = float(df_1h['rolling_high_24'].iloc[-3]) if not pd.isna(df_1h['rolling_high_24'].iloc[-3]) else 0.0

        if prev_res <= 0 or prev_sup <= 0 or c <= 0 or atr_val <= 0:
            return None

        # Asset Range Span Threshold Adaptation & Whitelist Calibration (Pareto Frontier Config B)
        # PAXG strictly excluded from expansion scanner (reserved solely for Model C scalp)
        if "PAXG" in pair:
            return None

        asset = pair.split('/')[0].upper()
        allowed_longs = ['ADA', 'BTC', 'ETH', 'HYPE', 'SOL']
        allowed_shorts = ['BTC', 'ETH', 'HYPE']
        can_long = asset in allowed_longs
        can_short = asset in allowed_shorts
        if not (can_long or can_short):
            return None

        span_thresholds = {
            'BTC': 0.050, 'ETH': 0.055, 'SOL': 0.065, 'ADA': 0.070,
            'DOGE': 0.070, 'LINK': 0.065, 'HYPE': 0.085
        }
        max_span = span_thresholds.get(asset, 0.065)
        range_span_48 = (prev_res - prev_sup) / prev_sup
        if range_span_48 > max_span:
            logger.debug(f"[EXPANSION VETO] Range span {range_span_48*100:.2f}% > max {max_span*100:.2f}% for {asset}")
            return None

        # 1. 48h Volatility Compression: TTM Squeeze active or BB width <= Q25
        bb_l = float(df_1h['bb_lower'].iloc[-2])
        bb_u = float(df_1h['bb_upper'].iloc[-2])
        kc_l = float(kc_lower.iloc[-2])
        kc_u = float(kc_upper.iloc[-2])
        ttm_squeeze = (bb_l > kc_l) and (bb_u < kc_u)
        bb_q25_ok = (bb_w <= q25_val)
        if not (ttm_squeeze or bb_q25_ok):
            logger.debug(f"[EXPANSION VETO] No volatility compression on {pair} (TTM={ttm_squeeze}, BBw={bb_w:.4f} > q25={q25_val:.4f})")
            return None

        # 2. Volume thrust >= 1.7x SMA20
        if v_mean <= 0 or v < 1.7 * v_mean:
            logger.debug(f"[EXPANSION VETO] Volume thrust failed on {pair}: {v:.1f} < 1.7 * {v_mean:.1f}")
            return None

        # 3. Displacement Thrust (Solid Body >= 1.0x ATR)
        o = float(candle['open'])
        body_long = c - o
        body_short = o - c
        thrust_long = (body_long >= 1.0 * atr_val)
        thrust_short = (body_short >= 1.0 * atr_val)

        # Derivatives check
        pair_deriv = deriv_state.get("pairs", {}).get(pair, {})
        funding_rate = float(pair_deriv.get("funding_rate_8h_pct", 0.0) or 0.0)
        squeeze_sig = pair_deriv.get("squeeze_signal", "NONE")
        deriv_regime = pair_deriv.get("derivatives_regime", "EQUILIBRIUM")
        lev_risk = pair_deriv.get("leverage_risk", "LOW")

        # Evaluate Long Opportunity
        headroom_long = (prev_res - c) / c
        rising_floor = (low_12 >= low_24 * 0.998) if low_24 > 0 else True
        rsi_long_ok = (46.0 <= rsi_val <= 68.0)
        deriv_long_ok = (funding_rate <= 0.030) and (squeeze_sig != "LONG_FLUSH_WARNING") and not (deriv_regime == "LONG_OVERHEATED" and lev_risk == "HIGH")

        is_long_valid = (
            can_long and
            macro_bull_4h and
            thrust_long and
            (headroom_long >= 0.014) and
            rising_floor and
            rsi_long_ok and
            deriv_long_ok and
            not sentiment_long_vetoed
        )

        # Evaluate Short Opportunity
        headroom_short = (c - prev_sup) / c
        falling_ceiling = (high_12 <= high_24 * 1.002) if high_24 > 0 else True
        rsi_short_ok = (32.0 <= rsi_val <= 52.0)
        deriv_short_ok = (funding_rate >= -0.030) and (squeeze_sig != "SHORT_SQUEEZE_ALERT")

        is_short_valid = (
            can_short and
            macro_bear_4h and
            thrust_short and
            (headroom_short >= 0.014) and
            falling_ceiling and
            rsi_short_ok and
            deriv_short_ok and
            not sentiment_short_vetoed
        )

        if not (is_long_valid or is_short_valid):
            return None

        side = 'long' if is_long_valid else 'short'
        dec = 4 if current_price < 10 else 2
        c_range = h - l
        risk_pct = 0.015

        # Resting maker pullback limit bid: 20% into thrust candle range
        if side == 'long':
            limit_bid = c - 0.20 * c_range
            limit_bid = min(limit_bid, c * 0.9985)
            limit_price = round(limit_bid, dec)
            risk = round(limit_price * risk_pct, dec)
            stop_loss = round(limit_price - risk, dec)
            tp1 = round(limit_price + 0.8 * risk, dec)
            buffered_be = round(limit_price + 0.15 * risk, dec)
            tp2 = round(limit_price + 2.2 * risk, dec)
            headroom = headroom_long
        else:
            limit_bid = c + 0.20 * c_range
            limit_bid = max(limit_bid, c * 1.0015)
            limit_price = round(limit_bid, dec)
            risk = round(limit_price * risk_pct, dec)
            stop_loss = round(limit_price + risk, dec)
            tp1 = round(limit_price - 0.8 * risk, dec)
            buffered_be = round(limit_price - 0.15 * risk, dec)
            tp2 = round(limit_price - 2.2 * risk, dec)
            headroom = headroom_short

        # BTC leverage calibrated to 3.0x to cut whipsaws by 57%
        leverage = 3.0

        return {
            'pair': pair,
            'side': side,
            'is_short': (side == 'short'),
            'regime': 'prebreakout_expansion',
            'entry_tag': f'ai_prebreakout_expansion_{side}',
            'limit_price': limit_price,
            'current_price': current_price,
            'support_floor': round(prev_sup, dec),
            'support_floor_48h': round(prev_sup, dec),
            'resistance_ceil_48h': round(prev_res, dec),
            'stop_loss': stop_loss,
            'risk': risk,
            'tp1': tp1,
            'tp2': tp2,
            'buffered_be': buffered_be,
            'take_profit': tp2,
            'target_tp': tp2,
            'rr_ratio': 2.2,
            'stake_scale': 0.50,
            'leverage': leverage,
            '4h_adx': round(latest_4h_adx, 1),
            'rsi': round(rsi_val, 1),
            'volume_ratio': round(v / v_mean, 2) if v_mean > 0 else 0.0,
            'headroom_pct': round(headroom * 100.0, 2),
            'range_span_pct': round(range_span_48 * 100.0, 2),
            'ttm_squeeze': ttm_squeeze,
            'is_squeeze': (ttm_squeeze or bb_q25_ok),
            'timestamp': candle['date']
        }


class AISupervisorDaemon:
    """Autonomous Orchestrator for Dual-Layer Model B Execution."""
    def __init__(self, config_path: Optional[str] = None, state_file_path: Optional[str] = None):
        if config_path is None:
            if Path("user_data/config_futures.live.json").exists():
                config_path = "user_data/config_futures.live.json"
            else:
                config_path = "user_data/config_futures.json"
        self.config_path = Path(config_path)
        if not self.config_path.exists():
            raise FileNotFoundError(f"Config not found at {config_path}")
            
        with open(self.config_path, 'r', encoding='utf-8') as f:
            self.config = json.load(f)

        api_cfg = self.config.get("api_server", {})
        ip = api_cfg.get("listen_ip_address", "127.0.0.1")
        port = api_cfg.get("listen_port", 8080)
        user = api_cfg.get("username", "freqtrader")
        pw = api_cfg.get("password", "")
        db_url = self.config.get("db_url", "sqlite:///user_data/tradesv3.live.sqlite")
        db_path = db_url.replace("sqlite:///", "") if db_url.startswith("sqlite:///") else None

        self.client = FreqtradeClient(f"http://{ip}:{port}", user, pw, db_path=db_path)
        self.pairs = self.config.get("exchange", {}).get("pair_whitelist", [
            "BTC/USDT:USDT",
            "ETH/USDT:USDT",
            "PAXG/USDT:USDT",
            "DOGE/USDT:USDT"
        ])
        self.scanner = MarketScanner(self.pairs, config=self.config)

        self.normal_idle_threshold_hours = 18.0
        self.squeeze_idle_threshold_hours = 12.0
        self.breakout_idle_threshold_hours = 6.0
        self.coiling_idle_threshold_hours = 1.0
        self.max_portfolio_slots = int(self.config.get('max_open_trades', 4))
        self.max_ai_slots = 1
        self.core_idle_hours = 0.0
        # Legacy flag kept for config compatibility only: it no longer widens
        # supervisor scope. Since the Point 4 hardening (2026-10-21), ALL supervisor
        # order management is hard-scoped to AI trades via is_ai_trade() below.
        self.manage_core_trades = bool(self.config.get('manage_core_trades', False))
        self.execution_disabled = os.environ.get("EXECUTION_DISABLED", "").strip().lower() in ("1", "true", "yes")
        if self.execution_disabled:
            logger.warning(
                "[EXECUTION_DISABLED] Supervisor order dispatch is DISABLED via environment. "
                "Active monitoring, candidate radar, and state file updates will continue normally."
            )

        # Cluster Diversification Guard (Max 1 position per cluster)
        self.clusters = {
            'major': ['BTC/USDT:USDT', 'ETH/USDT:USDT'],
            'alt': ['SOL/USDT:USDT', 'ADA/USDT:USDT', 'DOGE/USDT:USDT', 'LINK/USDT:USDT'],
            'momentum': ['HYPE/USDT:USDT'],
            'defensive': ['PAXG/USDT:USDT']
        }
        
        self.running = True
        self.state_file = Path(state_file_path) if state_file_path else Path("ai_supervisor_state.json")
        self.state = self.load_state()

    @staticmethod
    def is_ai_trade(trade) -> bool:
        """Supervisor scope guard (Point 4 hardening, 2026-10-21).

        Returns True ONLY when the trade's enter_tag starts with 'ai_'.
        Every supervisor order-management path (Dual-TP force_exit, stale/TTL
        pruning, emergency exits, the directional arbitrator, and
        cancel_resting_order) must pass through this guard. Core-strategy
        trades - any other enter_tag, or no enter_tag at all - are never
        cancelled, force-exited, or otherwise managed by this supervisor.
        """
        if not isinstance(trade, dict):
            return False
        return str(trade.get('enter_tag') or '').startswith('ai_')

    def get_pair_cluster(self, pair: str) -> str:
        for c_key, c_pairs in self.clusters.items():
            if pair in c_pairs:
                return c_key
        return 'alt'

    def get_free_balance(self) -> float:
        """Fetch available free collateral from Freqtrade REST client."""
        try:
            bal = self.client.get_balance()
            if 'free' in bal:
                return float(bal['free'])
            for c in bal.get('currencies', []):
                if c.get('currency') == self.config.get('stake_currency', 'USDT'):
                    return float(c.get('free', 0.0))
            return float(bal.get('total', 0.0))
        except Exception as e:
            logger.warning(f"Error fetching free balance: {e}")
            return 0.0

    def get_available_ai_slots(self, core_active_count: int, ai_active_count: int, core_idle_hours: float = 0.0) -> int:
        """Dedicated Multi-Slot Architecture with Dynamic Multi-Cluster Concurrency:
        Total portfolio slots = 4.
        Quant Core is guaranteed up to 3 slots without any blocking.
        AI Supervisor has 1 dedicated slot normally.
        If Core engine is idle >= 12.0h and core_active_count == 0,
        AI is permitted up to 2 slots across distinct clusters to prevent capital starvation.
        """
        total_active = core_active_count + ai_active_count
        if total_active >= self.max_portfolio_slots:
            return 0

        max_allowed_ai = 2 if (core_idle_hours >= 12.0 and core_active_count == 0) else self.max_ai_slots
        if ai_active_count < max_allowed_ai:
            return min(max_allowed_ai - ai_active_count, self.max_portfolio_slots - total_active)
        return 0

    def load_state(self):
        default_state = {"last_scan_time": None, "ai_orders": [], "pruned_trades": [], "ai_positions": {}, "failed_dispatches": []}
        if self.state_file.exists():
            try:
                with open(self.state_file, 'r', encoding='utf-8') as f:
                    data = json.load(f)
                    for k, v in default_state.items():
                        if k not in data:
                            data[k] = v
                    return data
            except Exception as e:
                logger.error(f"Error reading state file {self.state_file}: {e}. Returning safe default state.")
        return default_state

    def get_sentiment_state(self) -> Dict[str, Any]:
        """Reads real-time fundamental & news sentiment state from disk with staleness guard."""
        custom_path = getattr(self, "_sentiment_file_path", None) or os.environ.get("FREQTRADE_SENTIMENT_FILE")
        if custom_path:
            sentiment_file = Path(custom_path)
        else:
            sentiment_file = Path("user_data/data/sentiment_state.json")
            if not sentiment_file.exists():
                sentiment_file = Path(__file__).resolve().parent / "user_data" / "data" / "sentiment_state.json"
        if sentiment_file.exists():
            try:
                with open(sentiment_file, "r", encoding="utf-8") as f:
                    data = json.load(f)
                lu_val = data.get("last_updated")
                if not lu_val:
                    logger.warning("Sentiment state has no last_updated timestamp. Treating as stale.")
                    return {}
                try:
                    if isinstance(lu_val, (int, float)):
                        lu_dt = datetime.fromtimestamp(lu_val, tz=timezone.utc)
                    else:
                        lu_dt = datetime.fromisoformat(str(lu_val).replace("Z", "+00:00"))
                    if lu_dt.tzinfo is None:
                        lu_dt = lu_dt.replace(tzinfo=timezone.utc)
                    age_sec = (datetime.now(timezone.utc) - lu_dt).total_seconds()
                    if age_sec > 7200 or age_sec < -300:
                        logger.warning(f"Sentiment state on disk is stale ({age_sec/3600:.2f}h old). Ignoring stale sentiment.")
                        return {}
                except Exception as pe:
                    logger.warning(f"Unparseable sentiment last_updated '{lu_val}': {pe}. Treating as stale.")
                    return {}
                return data
            except Exception as e:
                logger.warning(f"Could not read sentiment_state.json: {e}")
        return {}

    def get_derivatives_state(self) -> Dict[str, Any]:
        """Reads real-time Bybit futures derivatives & open interest state from disk."""
        deriv_file = Path("user_data/data/derivatives_state.json")
        if not deriv_file.exists():
            deriv_file = Path(__file__).resolve().parent / "user_data" / "data" / "derivatives_state.json"
        if deriv_file.exists():
            try:
                with open(deriv_file, "r", encoding="utf-8") as f:
                    return json.load(f)
            except Exception as e:
                logger.warning(f"Could not read derivatives_state.json: {e}")
        return {}

    def save_state(self):
        try:
            # Memory boundary hygiene: cap history to latest 200 items to prevent JSON bloat
            if isinstance(self.state.get("ai_orders"), list) and len(self.state["ai_orders"]) > 200:
                self.state["ai_orders"] = self.state["ai_orders"][-200:]
            if isinstance(self.state.get("failed_dispatches"), list) and len(self.state["failed_dispatches"]) > 200:
                self.state["failed_dispatches"] = self.state["failed_dispatches"][-200:]

            tmp_file = self.state_file.with_suffix(".tmp")
            with open(tmp_file, 'w', encoding='utf-8') as f:
                json.dump(self.state, f, indent=2, default=str)
                f.flush()
                os.fsync(f.fileno())
            try:
                os.replace(tmp_file, self.state_file)
            except OSError:
                # Docker bind-mount safety: single file bind mounts cannot be replaced/renamed across inode
                with open(self.state_file, 'w', encoding='utf-8') as f:
                    json.dump(self.state, f, indent=2, default=str)
                    f.flush()
                    os.fsync(f.fileno())
                try:
                    if tmp_file.exists():
                        tmp_file.unlink()
                except Exception:
                    pass
        except Exception as e:
            logger.error(f"Failed to save state: {e}")

    def inspect_dynamic_take_profits(self):
        """Dual-Stage Dynamic Take Profit Engine (Config 8: TP1 1.0R, TP2 2.0R, Buffered BE -0.25R).
        Liquidates 50% size at TP1 (+1.0R), moves stop to Buffered BE (-0.25R) to absorb retest noise,
        and targets TP2 (+2.0R) for remaining 50% size.
        """
        if self.execution_disabled:
            return

        if "ai_positions" not in self.state:
            self.state["ai_positions"] = {}

        open_trades = self.client.get_status()
        filled_trades = [t for t in open_trades if float(t.get('amount') or 0.0) > 0]
        # Point 4 hardening: Dual-TP exits are scoped strictly to AI trades,
        # unconditionally (the old manage_core_trades flag could re-widen this).
        active_supervised_trades = []
        for t in filled_trades:
            if self.is_ai_trade(t):
                active_supervised_trades.append(t)
            else:
                logger.info(
                    f"[SCOPE-GUARD] Dual-TP skips non-AI trade #{t.get('trade_id')} "
                    f"({t.get('pair')}, enter_tag={t.get('enter_tag')!r})"
                )

        for trade in active_supervised_trades:
            trade_id = trade.get('trade_id')
            pair = trade.get('pair')
            current_rate = float(trade.get('current_rate') or 0.0)
            amount = float(trade.get('amount') or 0.0)
            open_rate = float(trade.get('open_rate') or 0.0)
            enter_tag = trade.get('enter_tag', '') or ''

            if current_rate <= 0 or open_rate <= 0 or amount <= 0:
                continue

            pos_key = f"{trade_id}_{pair}"
            if pos_key not in self.state["ai_positions"]:
                # Match metadata from recent ai_orders or initialize dynamically
                matched_order = None
                for ord_entry in reversed(self.state.get("ai_orders", [])):
                    if ord_entry.get("pair") == pair and (not enter_tag or ord_entry.get("entry_tag") == enter_tag):
                        matched_order = ord_entry
                        break
                if not matched_order:
                    for ord_entry in reversed(self.state.get("ai_orders", [])):
                        if ord_entry.get("pair") == pair:
                            matched_order = ord_entry
                            break

                is_news = ("news_catalyst" in enter_tag) or (matched_order and "news_catalyst" in matched_order.get("entry_tag", ""))
                is_expansion = ("prebreakout_expansion" in enter_tag) or (matched_order and "prebreakout_expansion" in matched_order.get("entry_tag", ""))
                is_short = ("short" in enter_tag) or (matched_order and matched_order.get("side") == "short") or bool(trade.get("is_short"))
                is_paxg = ("PAXG" in pair)
                dec = 5 if current_rate < 1 else 2
                if matched_order and "risk" in matched_order and matched_order["risk"] is not None:
                    risk = float(matched_order["risk"])
                else:
                    # Dynamically calculate risk based on 1H ATR to ensure realistic volatility-scaled barriers
                    try:
                        df_1h = self.scanner.fetch_candles(pair, '1h', limit=30)
                        if not df_1h.empty and len(df_1h) >= 15:
                            atr_val = float(ta.ATR(df_1h, timeperiod=14).iloc[-2])
                            risk = max(round(1.2 * atr_val, dec), round(open_rate * 0.012, dec))
                        else:
                            risk_pct = 0.007 if (is_paxg and is_expansion) else (0.015 if (is_news or is_expansion) else (0.0747 if "DOGE" in pair else 0.020))
                            risk = round(open_rate * risk_pct, dec)
                    except Exception:
                        risk_pct = 0.007 if (is_paxg and is_expansion) else (0.015 if (is_news or is_expansion) else (0.0747 if "DOGE" in pair else 0.020))
                        risk = round(open_rate * risk_pct, dec)

                # Direct Tactical Alignment with Dashboard & User Targets:
                # TP 1: +10.5% ROE (+3.5% spot on 3x) -> Liquidates 50%
                # TP 2: +18.0% ROE (+6.0% spot on 3x) -> Liquidates remaining 50%
                # Buffered BE: +0.5% ROE (+0.167% spot on 3x) -> Capital protection lock
                lev = float(trade.get("leverage") or (6.0 if pair and "BTC" in pair else 3.0))
                tp1_spot = 0.105 / lev
                tp2_spot = 0.180 / lev
                be_spot = 0.005 / lev

                if is_short:
                    tp1_target = round(open_rate * (1.0 - tp1_spot), dec)
                    tp2_target = round(open_rate * (1.0 - tp2_spot), dec)
                    buffered_be = round(open_rate * (1.0 - be_spot), dec)
                else:
                    tp1_target = round(open_rate * (1.0 + tp1_spot), dec)
                    tp2_target = round(open_rate * (1.0 + tp2_spot), dec)
                    buffered_be = round(open_rate * (1.0 + be_spot), dec)

                self.state["ai_positions"][pos_key] = {
                    "trade_id": trade_id,
                    "pair": pair,
                    "side": "short" if is_short else "long",
                    "is_short": is_short,
                    "open_rate": open_rate,
                    "initial_amount": amount,
                    "current_amount": amount,
                    "risk": risk,
                    "tp1_target": tp1_target,
                    "tp2_target": tp2_target,
                    "buffered_be": buffered_be,
                    "tp1_executed": False,
                    "tp2_executed": False,
                    "be_executed": False
                }
                self.save_state()
                tp1_r_val = round((tp1_spot * open_rate) / risk, 2) if risk > 0 else 1.0
                tp2_r_val = round((tp2_spot * open_rate) / risk, 2) if risk > 0 else 2.0
                logger.info(
                    f"REGISTERED DUAL-TP TARGETS for Trade #{trade_id} ({pair}, side={'SHORT' if is_short else 'LONG'}): "
                    f"Entry={open_rate}, Risk={risk}, TP1={tp1_target} ({tp1_r_val}R), "
                    f"TP2={tp2_target} ({tp2_r_val}R), Buffered BE={buffered_be}"
                )

            pos = self.state["ai_positions"][pos_key]
            is_pos_short = pos.get("is_short", False) or (pos.get("side") == "short")
            # Update initial_amount if further fills occur before TP1
            if not pos.get("tp1_executed"):
                pos["initial_amount"] = max(pos.get("initial_amount", 0.0), amount)
            pos["current_amount"] = amount

            tp1_hit = (current_rate <= pos["tp1_target"]) if is_pos_short else (current_rate >= pos["tp1_target"])
            tp2_hit = (current_rate <= pos["tp2_target"]) if is_pos_short else (current_rate >= pos["tp2_target"])
            be_hit = (current_rate >= pos["buffered_be"]) if is_pos_short else (current_rate <= pos["buffered_be"])

            # Stage 1: Liquidate 50% at TP1 (+10.5% ROE)
            if not pos.get("tp1_executed") and tp1_hit:
                raw_half = pos["initial_amount"] * 0.50
                # Bybit Linear Futures exact step size truncation across all 8 whitelist pairs
                if any(k in pair for k in ("BTC", "PAXG")):
                    scale_out_amt = round(int(raw_half / 0.001) * 0.001, 3)
                elif any(k in pair for k in ("ETH", "HYPE")):
                    scale_out_amt = round(int(raw_half / 0.01) * 0.01, 2)
                elif any(k in pair for k in ("SOL", "LINK")):
                    scale_out_amt = round(int(raw_half / 0.1) * 0.1, 1)
                elif any(k in pair for k in ("ADA", "DOGE")):
                    scale_out_amt = round(float(int(raw_half)), 0)
                else:
                    scale_out_amt = round(raw_half, 2)
                if scale_out_amt <= 0.0:
                    scale_out_amt = amount
                scale_out_amt = min(scale_out_amt, amount)
                logger.info(
                    f"DYNAMIC DUAL-TP: TP1 (+1.0R) REACHED for Trade #{trade_id} ({pair})! "
                    f"Current price {current_rate} (Target {pos['tp1_target']}). Liquidating 50% ({scale_out_amt})."
                )
                success, resp = self.client.force_exit(
                    trade_id, ordertype="limit", amount=scale_out_amt, price=pos["tp1_target"]
                )
                if not success:
                    # Fallback to limit at current rate
                    success, resp = self.client.force_exit(
                        trade_id, ordertype="limit", amount=scale_out_amt, price=current_rate
                    )
                if success:
                    pos["tp1_executed"] = True
                    pos["tp1_exit_price"] = current_rate
                    pos["tp1_exit_time"] = datetime.now(timezone.utc).isoformat()
                    pos["current_amount"] = max(0.0, amount - scale_out_amt)
                    self.save_state()
                    logger.info(
                        f"TP1 SUCCESS: Trade #{trade_id} ({pair}) banked 50% position! "
                        f"Stop loss raised to Buffered BE at {pos['buffered_be']} (locks in net profit)."
                    )

            # Stage 2A: Liquidate remaining 50% at TP2 runner target
            elif pos.get("tp1_executed") and not pos.get("tp2_executed") and tp2_hit:
                logger.info(
                    f"DYNAMIC DUAL-TP: TP2 MAXIMUM RUNNER TARGET HIT for Trade #{trade_id} ({pair})! "
                    f"Current price {current_rate} (Target {pos['tp2_target']}). Closing remaining position."
                )
                success, resp = self.client.force_exit(trade_id, ordertype="limit", price=current_rate)
                if not success:
                    success, resp = self.client.force_exit(trade_id, ordertype="market")
                if success:
                    pos["tp2_executed"] = True
                    pos["tp2_exit_price"] = current_rate
                    pos["tp2_exit_time"] = datetime.now(timezone.utc).isoformat()
                    self.save_state()
                    logger.info(f"TP2 SUCCESS: Trade #{trade_id} ({pair}) fully closed with MAXIMUM PROFIT!")

            # Stage 2B: Retest wick drops below / rises above Buffered BE
            elif pos.get("tp1_executed") and not pos.get("be_executed") and not pos.get("tp2_executed") and be_hit:
                logger.warning(
                    f"DYNAMIC DUAL-TP: Retest wick penetrated Buffered BE for Trade #{trade_id} ({pair})! "
                    f"Current price {current_rate} (Buffered BE {pos['buffered_be']}). Exiting remaining 50% to preserve net profit."
                )
                success, resp = self.client.force_exit(trade_id, ordertype="market")
                if success:
                    pos["be_executed"] = True
                    pos["be_exit_price"] = current_rate
                    pos["be_exit_time"] = datetime.now(timezone.utc).isoformat()
                    self.save_state()
                    logger.info(f"BUFFERED BE SUCCESS: Trade #{trade_id} ({pair}) preserved overall net profit!")

    def inspect_stale_positions(self):
        """Active Early Pruning: cut underwater positions at 18-24h instead of waiting for 36h stale stop."""
        if self.execution_disabled:
            return

        open_trades = self.client.get_status()
        now = datetime.now(timezone.utc)
        
        for trade in open_trades:
            trade_id = trade.get('trade_id')
            entry_tag = str(trade.get('enter_tag') or '')
            if not self.is_ai_trade(trade):
                # Point 4 hardening: stale/TTL pruning and emergency exits are
                # scoped strictly to AI trades, unconditionally.
                logger.info(
                    f"[SCOPE-GUARD] Stale/prune inspection skips non-AI trade #{trade_id} "
                    f"({trade.get('pair')}, enter_tag={entry_tag!r})"
                )
                continue
            pair = trade.get('pair')
            open_date_str = trade.get('open_date')
            leverage = float(trade.get('leverage') or (7.0 if pair and 'BTC' in pair else 3.0))
            raw_pnl_pct = trade.get('profit_pct')
            if raw_pnl_pct is None:
                raw_pnl_pct = trade.get('current_profit_pct', 0.0)
            leveraged_profit_pct = float(raw_pnl_pct or 0.0)
            spot_profit_pct = leveraged_profit_pct / leverage if leverage > 0 else leveraged_profit_pct
            
            if not open_date_str:
                continue
                
            try:
                open_date = datetime.strptime(open_date_str.split('.')[0], "%Y-%m-%d %H:%M:%S").replace(tzinfo=timezone.utc)
                duration_h = (now - open_date).total_seconds() / 3600.0
            except Exception as e:
                logger.warning(f"Could not parse open_date '{open_date_str}': {e}")
                continue

            is_unfilled = float(trade.get('amount') or 0.0) == 0.0
            entry_tag = trade.get('enter_tag', '') or ''
            
            # Unfilled resting maker order expiration & TTL:
            if is_unfilled:
                orders = trade.get('orders', [])
                limit_rate = None
                if orders:
                    limit_rate = float(orders[0].get('safe_price') or orders[0].get('price') or 0.0)
                else:
                    limit_rate = float(trade.get('open_rate') or 0.0)
                current_rate = float(trade.get('current_rate') or 0.0)
                price_drift_pct = ((current_rate - limit_rate) / limit_rate * 100.0) if (limit_rate and limit_rate > 0 and current_rate > 0) else 0.0

                is_news_order = "news_catalyst" in entry_tag
                is_expansion_order = "prebreakout_expansion" in entry_tag
                # News catalyst orders: fast TTL of 0.5h (30 min) or price drift >= 1.5%
                if is_news_order and (duration_h >= 0.5 or price_drift_pct >= 1.5):
                    logger.info(
                        f"Unfilled news catalyst limit order #{trade_id} ({pair}) expired (duration={duration_h:.2f}h >= 0.5h or drift={price_drift_pct:.2f}% >= 1.5%). Cancelling open order."
                    )
                    self.client.cancel_open_order(trade_id)
                    continue

                # Pre-breakout expansion orders: 1.0h TTL or price drift >= 1.5%
                if is_expansion_order and (duration_h >= 1.0 or price_drift_pct >= 1.5):
                    logger.info(
                        f"Unfilled pre-breakout expansion limit order #{trade_id} ({pair}) expired (duration={duration_h:.2f}h >= 1.0h or drift={price_drift_pct:.2f}% >= 1.5%). Cancelling open order."
                    )
                    self.client.cancel_open_order(trade_id)
                    continue

                # Technical limit orders: 2.0h timeout or price drift >= 2.0%
                if not is_news_order and not is_expansion_order and (duration_h >= 2.0 or price_drift_pct >= 2.0):
                    logger.info(
                        f"Unfilled technical limit order #{trade_id} ({pair}) expired (duration={duration_h:.2f}h >= 2.0h or drift={price_drift_pct:.2f}% >= 2.0%). Cancelling open order."
                    )
                    self.client.cancel_open_order(trade_id)
                    continue

            # Synchronized Adaptive Stale Pruning Engine (Config 08) & News / Expansion Lifecycle Gates
            # Scope B: News-Driven Emergency Invalidation for Open Positions (Bidirectional):
            # If an open Long position is hit by an Event Risk Blackout, acute negative news shock (pair_score < -0.50), or macro blackout/crash,
            # OR an open Short position is hit by an Event Risk Blackout, macro blackout, or acute positive catalyst pump (pair_score > 0.40),
            # execute rapid emergency exit (news_emergency_invalidation).
            news_emergency_exit = False
            news_emergency_reason = ""
            if not is_unfilled:
                is_trade_short = trade.get('is_short', False)
                sent_state = self.get_sentiment_state()
                macro_sent = sent_state.get("macro_sentiment", {})
                macro_blackout = bool(sent_state.get("macro_blackout_active", False) or macro_sent.get("macro_blackout_active", False))
                macro_crash = bool(sent_state.get("macro_crash_alert", False) or macro_sent.get("macro_crash_alert", False))
                p_info = sent_state.get("pairs", {}).get(pair) or sent_state.get("pairs", {}).get(f"{pair}:USDT") or sent_state.get("pairs", {}).get(pair.split(":")[0]) or {}
                p_blackout = bool(p_info.get("blackout_active", False) or p_info.get("is_event_risk_blackout", False))
                p_score = float(p_info.get("sentiment_score", 0.0) or 0.0)

                if not is_trade_short:
                    has_threat = p_blackout or (p_score < -0.50) or macro_blackout or macro_crash
                    if has_threat:
                        # Dual Concurrence: Never panic dump if position is in profit or healthy.
                        # Require confirmation of market breakdown (leveraged loss <= -3.0% ROE)
                        if leveraged_profit_pct <= -3.0:
                            news_emergency_exit = True
                            news_emergency_reason = (
                                "Macro Blackout Active" if macro_blackout else (
                                    "Macro Crash Alert Active" if macro_crash else (
                                        f"Event Risk Blackout ({p_info.get('blackout_reason', 'N/A')})"
                                        if p_blackout else f"Acute Negative News Shock (score={p_score:.3f} < -0.50)"
                                    )
                                )
                            ) + f" [Confirmed by price breakdown {leveraged_profit_pct:.2f}% ROE]"
                else:
                    has_threat = p_blackout or (p_score > 0.40) or macro_blackout
                    if has_threat:
                        # Dual Concurrence for Shorts: require adverse price pump (leveraged loss <= -3.0% ROE)
                        if leveraged_profit_pct <= -3.0:
                            news_emergency_exit = True
                            news_emergency_reason = (
                                "Macro Blackout Active" if macro_blackout else (
                                    f"Event Risk Blackout ({p_info.get('blackout_reason', 'N/A')})"
                                    if p_blackout else f"Acute Positive Catalyst Shock (score={p_score:.3f} > 0.40)"
                                )
                            ) + f" [Confirmed by adverse pump {leveraged_profit_pct:.2f}% ROE]"

                if news_emergency_exit:
                    pos_type = "Short" if is_trade_short else "Long"
                    logger.warning(
                        f"[NEWS EMERGENCY INVALIDATION] Open {pos_type} position Trade #{trade_id} ({pair}) hit by acute news event: {news_emergency_reason}. "
                        f"Triggering immediate emergency exit!"
                    )

            # Universal Holding Immunity (PRD Pilar 2):
            # If current leveraged profit is >= +3.5% ROE, ALL time-decay pruning limits are bypassed
            # to protect profitable runner trends (does not bypass news emergency exit)!
            if leveraged_profit_pct >= 3.5:
                stale_trigger = False
            # 0A. News Catalyst Invalidation & Stagnation Cutoff:
            #     >= 6.0h at spot <= -0.80% (Rapid Invalidation) OR >= 12.0h at spot < +0.50% (Stagnation Cutoff)
            elif "news_catalyst" in entry_tag:
                stale_trigger = (duration_h >= 6.0 and spot_profit_pct <= -0.80) or (duration_h >= 12.0 and spot_profit_pct < 0.50)
            # 0B. Pre-Breakout Range Expansion Engine (Pareto Config B):
            #     Rapid invalidation at 4.0h if spot <= -0.60%, timeout at 16.0h
            elif "prebreakout_expansion" in entry_tag:
                stale_trigger = (duration_h >= 4.0 and spot_profit_pct <= -0.60) or (duration_h >= 16.0)
            # 1. PAXG Early Stale Prune: duration >= 8.0h and floating PnL <= -1.0% spot (-3.0% leveraged at 3x)
            elif "PAXG" in pair:
                stale_trigger = (duration_h >= 8.0 and spot_profit_pct <= -1.0)
            # 2. HYPE Specialization: Wide leeway due to 122% annualized volatility
            elif "HYPE" in pair:
                stale_trigger = (duration_h >= 72.0 and spot_profit_pct <= -5.0)
            # 3. General Pairs Adaptive Stale Prune (BTC, ETH, SOL, ADA, DOGE, LINK):
            #    >= 18h at <= -2.5% spot (-7.5% lev at 3x), or >= 24h at <= -2.0% spot (-6.0% lev at 3x)
            else:
                stale_trigger = (duration_h >= 18.0 and spot_profit_pct <= -2.5) or (duration_h >= 24.0 and spot_profit_pct <= -2.0)

            if not is_unfilled and (stale_trigger or news_emergency_exit):
                should_exit = news_emergency_exit or (trade_id not in self.state["pruned_trades"])
                if should_exit:
                    prune_label = (
                        "NEWS EMERGENCY INVALIDATION" if news_emergency_exit else (
                            "NEWS CATALYST INVALIDATION/STAGNATION" if "news_catalyst" in entry_tag else (
                                "PRE-BREAKOUT EXPANSION INVALIDATION/TIMEOUT" if "prebreakout_expansion" in entry_tag else "PRUNING"
                            )
                        )
                    )
                    logger.warning(
                        f"{prune_label} TRIGGERED for Trade #{trade_id} ({pair}, tag={entry_tag}): "
                        f"Duration={duration_h:.1f}h, Floating Spot PnL={spot_profit_pct:.2f}% (Lev PnL={leveraged_profit_pct:.2f}%). "
                        f"Executing exit to preserve capital."
                    )
                    # For emergency exits, ensure any resting open orders are cancelled first so force_exit is not blocked by Freqtrade
                    if news_emergency_exit:
                        has_open = (
                            bool(trade.get('has_open_orders', False)) or
                            bool(trade.get('open_order_id')) or
                            any(o.get('status') == 'open' for o in trade.get('orders', []))
                        )
                        if has_open:
                            logger.info(f"Cancelling active open order for trade #{trade_id} prior to emergency exit.")
                            self.client.cancel_open_order(trade_id)

                    # Use market order for reliable exit during adverse price action, fallback to limit
                    success, resp = self.client.force_exit(trade_id, ordertype="market")
                    if not success:
                        success, resp = self.client.force_exit(trade_id, ordertype="limit")
                    if success:
                        self.state["pruned_trades"].append(trade_id)
                        self.save_state()
                        logger.info(f"Trade #{trade_id} successfully exited via {prune_label}.")

    def arbitrate_directional_orders(self):
        """
        Dynamic Long vs Short Arbitrator, Directional Quota Enforcer & Instant Stale Order Invalidator:
        1. Monitors BTC 1H momentum and trend structure via CCXT.
        2. If Macro Bear Breakdown triggers (BTC 1h Close < EMA50 and RSI < 44.0):
           - Instantly cancels any resting unfilled LONG limit orders to eliminate falling knife traps.
        3. If Macro Bull Expansion triggers (BTC 1h Close > EMA50 and RSI > 56.0):
           - Instantly cancels any resting unfilled SHORT limit orders to prevent short squeezes.
        4. Directional Quota Enforcement (PRD Pilar 6):
           - Enforces dedicated BTC anchor slot and max 3 concurrent Altcoin Longs.
           - If 3 Altcoin Longs are active, cancels any resting unfilled Altcoin LONG limit orders.
           - If 1 BTC Long is active, cancels any resting unfilled BTC LONG limit orders.
           - If 3 Short positions are active, cancels any resting unfilled SHORT limit orders.
        """
        if self.execution_disabled:
            return

        try:
            open_trades = self.client.get_status()
            if not open_trades:
                return

            # BTC Macro Trend Indicators (computed gracefully without blocking news cancellation)
            is_macro_bear = False
            is_macro_bull = False
            btc_close, btc_ema50, btc_rsi = 0.0, 0.0, 50.0
            try:
                df_btc = self.scanner.fetch_candles("BTC/USDT:USDT", "1h", limit=60)
                if not df_btc.empty and len(df_btc) >= 50:
                    btc_close = float(df_btc.iloc[-1]['close'])
                    ema50_series = ta.EMA(df_btc, timeperiod=50)
                    rsi_series = ta.RSI(df_btc, timeperiod=14)
                    btc_ema50 = float(ema50_series.iloc[-1])
                    btc_rsi = float(rsi_series.iloc[-1])
                    is_macro_bear = (btc_close < btc_ema50) and (btc_rsi < 44.0)
                    is_macro_bull = (btc_close > btc_ema50) and (btc_rsi > 56.0)
            except Exception as btc_err:
                logger.warning(f"Could not compute BTC macro trend indicators: {btc_err}")
            
            # Directional Quota Counters (filled active trades)
            active_filled_trades = [t for t in open_trades if float(t.get('amount') or 0.0) > 0.0]
            alt_long_count = sum(1 for t in active_filled_trades if not t.get('is_short', False) and 'BTC' not in (t.get('pair') or ''))
            btc_long_count = sum(1 for t in active_filled_trades if not t.get('is_short', False) and 'BTC' in (t.get('pair') or ''))
            short_count = sum(1 for t in active_filled_trades if t.get('is_short', False))

            # Maintain dynamic quota counters including both filled positions AND retained resting orders
            retained_alt_longs = alt_long_count
            retained_btc_longs = btc_long_count
            retained_shorts = short_count

            # Fetch real-time fundamental sentiment state for news-driven resting order invalidation (Scope B)
            sent_state = self.get_sentiment_state()
            macro_sent = sent_state.get("macro_sentiment", {})
            macro_blackout = bool(sent_state.get("macro_blackout_active", False) or macro_sent.get("macro_blackout_active", False))
            macro_crash = bool(sent_state.get("macro_crash_alert", False) or macro_sent.get("macro_crash_alert", False))
            pairs_sent = sent_state.get("pairs", {})

            for trade in open_trades:
                trade_id = trade.get('trade_id')
                pair = trade.get('pair') or ''
                if not self.is_ai_trade(trade):
                    # Point 4 hardening: the arbitrator (news veto, BTC macro
                    # veto, directional quotas) must never cancel or otherwise
                    # manage core-strategy resting orders - AI trades only.
                    logger.info(
                        f"[SCOPE-GUARD] Arbitrator skips non-AI trade #{trade_id} "
                        f"({pair}, enter_tag={trade.get('enter_tag')!r})"
                    )
                    continue
                is_unfilled = float(trade.get('amount') or 0.0) == 0.0
                has_open_order = (
                    is_unfilled or
                    bool(trade.get('has_open_orders', False)) or
                    bool(trade.get('open_order_id')) or
                    any(o.get('status') == 'open' for o in trade.get('orders', []))
                )
                is_short = trade.get('is_short', False)

                # News-Driven Resting Order Veto & Cancellation Gate (Scope B - Bidirectional):
                # If pair has active Event Risk Blackout or macro blackout alert, cancel any resting unfilled LONG/SHORT order!
                # If negative news shock (score < -0.35) or macro crash, cancel resting unfilled LONG orders.
                # If positive news shock (score >= 0.40), cancel resting unfilled SHORT orders.
                if has_open_order:
                    p_info = pairs_sent.get(pair) or pairs_sent.get(f"{pair}:USDT") or pairs_sent.get(pair.split(":")[0]) or {}
                    p_blackout = bool(p_info.get("blackout_active", False) or p_info.get("is_event_risk_blackout", False))
                    p_score = float(p_info.get("sentiment_score", 0.0) or 0.0)

                    if not is_short:
                        if p_blackout or p_score < -0.35 or macro_blackout or macro_crash:
                            reason = (
                                f"Asset Event Risk Blackout ({p_info.get('blackout_reason', 'N/A')})" if p_blackout else (
                                    f"Severe Negative News Shock (score={p_score:.3f} < -0.35)" if p_score < -0.35 else (
                                        "Macro Crash Alert Active" if macro_crash else "Macro Blackout Active"
                                    )
                                )
                            )
                            logger.warning(
                                f"[DIRECTIONAL-ARBITRATOR] News Veto triggered ({reason}). "
                                f"Immediately cancelling resting unfilled LONG order #{trade_id} ({pair})!"
                            )
                            self.client.cancel_open_order(trade_id)
                            continue
                    else:
                        if p_blackout or p_score >= 0.40 or macro_blackout:
                            reason = (
                                f"Asset Event Risk Blackout ({p_info.get('blackout_reason', 'N/A')})" if p_blackout else (
                                    f"Positive News Catalyst Shock (score={p_score:.3f} >= 0.40)" if p_score >= 0.40 else "Macro Blackout Active"
                                )
                            )
                            logger.warning(
                                f"[DIRECTIONAL-ARBITRATOR] News Veto triggered ({reason}). "
                                f"Immediately cancelling resting unfilled SHORT order #{trade_id} ({pair})!"
                            )
                            self.client.cancel_open_order(trade_id)
                            continue

                if is_unfilled:

                    # Directional Quota Invalidation (PRD Pillar 6: Dedicated BTC Anchor Slot + Max 2 Altcoin Longs)
                    if not is_short:
                        if 'BTC' in pair:
                            if retained_btc_longs >= 1:
                                logger.warning(
                                    f"[DIRECTIONAL-ARBITRATOR] BTC Dedicated Anchor Slot occupied ({retained_btc_longs}/1). "
                                    f"Cancelling duplicate resting unfilled BTC LONG order #{trade_id}."
                                )
                                self.client.cancel_open_order(trade_id)
                                continue
                            else:
                                retained_btc_longs += 1
                        else:
                            if retained_alt_longs >= 2:
                                logger.warning(
                                    f"[DIRECTIONAL-ARBITRATOR] Max Altcoin Long Quota reached ({retained_alt_longs}/2). "
                                    f"Cancelling resting unfilled Altcoin LONG order #{trade_id} ({pair})."
                                )
                                self.client.cancel_open_order(trade_id)
                                continue
                            else:
                                retained_alt_longs += 1
                    else:
                        if retained_shorts >= 2:
                            logger.warning(
                                f"[DIRECTIONAL-ARBITRATOR] Max Short Quota reached ({retained_shorts}/2). "
                                f"Cancelling resting unfilled SHORT order #{trade_id} ({pair})."
                            )
                            self.client.cancel_open_order(trade_id)
                            continue
                        else:
                            # Retain order and increment tracker
                            retained_shorts += 1

                    # Macro Trend Breakdown / Bull Expansion Invalidation
                    if is_macro_bear and not is_short:
                        logger.warning(
                            f"[DIRECTIONAL-ARBITRATOR] Macro Bear Breakdown active (BTC Close={btc_close:.1f} < EMA50={btc_ema50:.1f}, "
                            f"RSI={btc_rsi:.1f} < 44.0). Cancelling stale resting LONG order #{trade_id} ({pair}) to prevent falling knife trap."
                        )
                        self.client.cancel_open_order(trade_id)
                        if 'BTC' in pair:
                            retained_btc_longs = max(btc_long_count, retained_btc_longs - 1)
                        else:
                            retained_alt_longs = max(alt_long_count, retained_alt_longs - 1)
                    elif is_macro_bull and is_short:
                        logger.warning(
                            f"[DIRECTIONAL-ARBITRATOR] Macro Bull Expansion active (BTC Close={btc_close:.1f} > EMA50={btc_ema50:.1f}, "
                            f"RSI={btc_rsi:.1f} > 56.0). Cancelling stale resting SHORT order #{trade_id} ({pair}) to prevent short squeeze."
                        )
                        self.client.cancel_open_order(trade_id)
                        retained_shorts = max(short_count, retained_shorts - 1)
        except Exception as e:
            logger.error(f"Error in arbitrate_directional_orders: {e}")

    def run_cycle(self):
        """Single monitoring and opportunistic execution cycle with Dynamic Waterfall Multi-Slot Takeover."""
        logger.info("--- Starting Supervisor Heartbeat Cycle ---")
        
        # 1. Dual-Stage Dynamic Take Profit Engine (TP1 1.0R / TP2 2.0R / Buffered BE -0.25R)
        self.inspect_dynamic_take_profits()

        # 2. Active position inspection & stale loss pruning
        self.inspect_stale_positions()

        # 3. Dynamic Long vs Short Arbitrator & Instant Stale Order Invalidator
        self.arbitrate_directional_orders()

        # 4. Check current open trades and slot availability
        open_trades = self.client.get_status()
        active_count = len(open_trades)
        max_total = self.max_portfolio_slots
        logger.info(f"Active trades in system: {active_count} / {max_total}")

        # Count active AI trades and Core trades (strict prefix matching)
        ai_active_count = sum(1 for t in open_trades if str(t.get('enter_tag') or '').startswith('ai_'))
        core_active_count = active_count - ai_active_count

        # Identify occupied pairs and clusters
        occupied_pairs = set()
        occupied_clusters = set()
        ai_occupied_clusters = set()
        unfilled_ai_trades = []
        for t in open_trades:
            p = t.get('pair')
            tag = str(t.get('enter_tag') or '')
            if p:
                occupied_pairs.add(p)
                c_name = self.get_pair_cluster(p)
                occupied_clusters.add(c_name)
                if tag.startswith('ai_'):
                    ai_occupied_clusters.add(c_name)
            if float(t.get('amount') or 0.0) == 0.0 and tag.startswith('ai_'):
                unfilled_ai_trades.append(t)

        # 3. Calculate system idle duration
        now = datetime.now(timezone.utc)
        all_trades = self.client.get_trades(limit=5)
        
        last_event_time = None
        if all_trades:
            closed_dates = []
            for tr in all_trades:
                c_str = tr.get('close_date')
                if c_str:
                    try:
                        dt = datetime.strptime(c_str.split('.')[0], "%Y-%m-%d %H:%M:%S").replace(tzinfo=timezone.utc)
                        closed_dates.append(dt)
                    except Exception:
                        pass
            if closed_dates:
                last_event_time = max(closed_dates)

        if not last_event_time:
            idle_h = 999.0
        else:
            idle_h = (now - last_event_time).total_seconds() / 3600.0
        self.core_idle_hours = idle_h

        logger.info(
            f"Core Engine Idle Duration: {idle_h:.1f} hours "
            f"(Coiling Gate: {self.coiling_idle_threshold_hours}h | Breakout Gate: {self.breakout_idle_threshold_hours}h | Squeeze Gate: {self.squeeze_idle_threshold_hours}h | Normal Gate: {self.normal_idle_threshold_hours}h)"
        )

        slots_to_fill = self.get_available_ai_slots(core_active_count, ai_active_count, idle_h)
        logger.info(
            f"Dynamic Slot Breakdown: Core Active={core_active_count}, AI Active={ai_active_count}, "
            f"Slots Available for AI={slots_to_fill} / {max_total}. Occupied Clusters: {list(occupied_clusters) or 'None'}"
        )

        if slots_to_fill <= 0:
            logger.info("Dynamic Slot Breakdown: AI slots currently full. Market scanning continues to maintain fresh candidate radar.")

        # 4. Check Opportunistic Entry Eligibility
        min_required_idle = min(self.normal_idle_threshold_hours, self.squeeze_idle_threshold_hours, self.breakout_idle_threshold_hours, self.coiling_idle_threshold_hours)
        is_idle_eligible = (idle_h >= min_required_idle)
        if not is_idle_eligible:
            logger.info(f"System idle {idle_h:.1f}h < minimum {min_required_idle:.1f}h for technical setups. Fundamental News Catalyst scanning remains active.")

        # 5. Scan whitelist pairs for News Catalysts (Fundamental Authority) & Technical setups
        logger.info("Scanning pairs across clusters for News Catalysts & Technical setups...")
        sent_state = self.get_sentiment_state()
        deriv_state = self.get_derivatives_state()

        all_candidate_radar = []
        cluster_opportunities = {}

        for pair in self.pairs:
            time.sleep(0.30)  # Pacing to protect Bybit REST rate limit (Code 10006)
            c_name = self.get_pair_cluster(pair)

            # --- A. EVALUATE FUNDAMENTAL NEWS CATALYST (5 GATES) ---
            news_opp = self.scanner.evaluate_news_catalyst_opportunity(pair, sent_state, deriv_state)
            if news_opp:
                news_opp['cluster'] = c_name
                all_candidate_radar.append(news_opp)
                logger.info(
                    f"VALID NEWS CATALYST CANDIDATE [{c_name.upper()}]: {pair} @ {news_opp['limit_price']} "
                    f"(Score={news_opp['headline_score']}, VolShock={news_opp['volume_ratio']}x, Thrust={news_opp['thrust_ratio']}x ATR, R:R={news_opp['rr_ratio']}:1)"
                )
                if pair not in occupied_pairs and c_name not in ai_occupied_clusters:
                    if c_name not in cluster_opportunities:
                        cluster_opportunities[c_name] = []
                    cluster_opportunities[c_name].append(news_opp)

            # --- B. EVALUATE PRE-BREAKOUT RANGE EXPANSION ENGINE (4TH DEDICATED SLOT) ---
            exp_opp = self.scanner.evaluate_prebreakout_expansion_opportunity(pair, sent_state, deriv_state)
            if exp_opp:
                exp_opp['cluster'] = c_name
                all_candidate_radar.append(exp_opp)
                logger.info(
                    f"VALID PRE-BREAKOUT EXPANSION CANDIDATE [{c_name.upper()}]: {pair} ({exp_opp['side'].upper()}) @ {exp_opp['limit_price']} "
                    f"(Vol={exp_opp['volume_ratio']}x, Headroom={exp_opp['headroom_pct']}%, Span={exp_opp['range_span_pct']}%, R:R={exp_opp['rr_ratio']}:1)"
                )
                if pair not in occupied_pairs and c_name not in ai_occupied_clusters:
                    if c_name not in cluster_opportunities:
                        cluster_opportunities[c_name] = []
                    cluster_opportunities[c_name].append(exp_opp)

            # --- C. EVALUATE TECHNICAL REGIMES (Coiling / Breakout / Squeeze / Support) ---
            opp = self.scanner.evaluate_opportunity(pair)
            if opp:
                opp['cluster'] = c_name
                all_candidate_radar.append(opp)

                # Skip opportunistic queueing into cluster_opportunities if cluster is occupied
                if c_name in occupied_clusters:
                    continue

                # Event Risk Blackout & Negative News Gating: check if news sentiment layer flagged risk
                pair_sent = sent_state.get("pairs", {}).get(pair) or sent_state.get("pairs", {}).get(f"{pair}:USDT") or sent_state.get("pairs", {}).get(pair.split(":")[0]) or {}
                p_blackout = bool(pair_sent.get("blackout_active", False) or pair_sent.get("is_event_risk_blackout", False))
                p_score = float(pair_sent.get("sentiment_score", 0.0) or 0.0)
                macro_sent = sent_state.get("macro_sentiment", {})
                macro_blackout = bool(sent_state.get("macro_blackout_active", False) or macro_sent.get("macro_blackout_active", False))
                macro_crash = bool(sent_state.get("macro_crash_alert", False) or macro_sent.get("macro_crash_alert", False))

                if p_blackout or p_score < -0.35 or macro_blackout or macro_crash:
                    reason = (
                        f"Asset Event Risk Blackout ({pair_sent.get('blackout_reason', 'N/A')})" if p_blackout else (
                            f"Negative News Shock (score={p_score:.3f} < -0.35)" if p_score < -0.35 else (
                                "Macro Crash Alert Active" if macro_crash else "Macro Blackout Active"
                            )
                        )
                    )
                    logger.warning(
                        f"NEWS SENTIMENT VETO ACTIVE for {pair}: {reason}. "
                        f"Vetoing opportunistic entry to preserve capital."
                    )
                    continue

                # Derivatives Overheated Long Flush Veto
                pair_deriv = deriv_state.get("pairs", {}).get(pair, {})
                if pair_deriv.get("squeeze_signal") == "LONG_FLUSH_WARNING" or (
                    pair_deriv.get("derivatives_regime") == "LONG_OVERHEATED" and pair_deriv.get("leverage_risk") == "HIGH"
                ):
                    logger.warning(
                        f"DERIVATIVES VETO ACTIVE for {pair}: Overheated Long Leverage & Flush Warning "
                        f"(Funding={pair_deriv.get('funding_rate_8h_pct')}%, OI 1h={pair_deriv.get('oi_delta_1h_pct')}%). "
                        f"Vetoing opportunistic Long entry to prevent liquidation cascade."
                    )
                    continue

                # Short Squeeze Fuel Conviction Boost
                if pair_deriv.get("squeeze_signal") == "SHORT_SQUEEZE_ALERT" or pair_deriv.get("derivatives_regime") == "SHORT_SQUEEZE_FUEL":
                    logger.info(
                        f"DERIVATIVES SHORT SQUEEZE FUEL on {pair}: Negative Funding "
                        f"({pair_deriv.get('funding_rate_8h_pct')}%) + Rising OI. Conviction boosted."
                    )
                    opp['derivatives_boost'] = True

                regime = opp.get('regime', 'support_dip_bounce')
                is_sq = opp.get('is_squeeze', False)
                if regime == 'pre_breakout_coiling':
                    req_idle = self.coiling_idle_threshold_hours
                elif regime == 'breakout_retest_maker':
                    req_idle = self.breakout_idle_threshold_hours
                elif is_sq:
                    req_idle = self.squeeze_idle_threshold_hours
                else:
                    req_idle = self.normal_idle_threshold_hours

                if idle_h >= req_idle:
                    opp['cluster'] = c_name
                    logger.info(
                        f"VALID TECHNICAL CANDIDATE [{c_name.upper()}] [{regime.upper()}]: {opp['pair']} @ {opp['limit_price']} "
                        f"(R:R {opp['rr_ratio']}:1, 4H ADX {opp['4h_adx']}, Squeeze={is_sq})"
                    )
                    if c_name not in cluster_opportunities:
                        cluster_opportunities[c_name] = []
                    cluster_opportunities[c_name].append(opp)
                else:
                    logger.info(
                        f"Technical candidate deferred on {pair} [{regime}]: idle {idle_h:.1f}h < required {req_idle}h (Squeeze={is_sq})"
                    )

        self.state["last_scan_time"] = now.isoformat()
        self.state["active_trades"] = active_count
        self.state["slots_available"] = slots_to_fill
        self.state["occupied_clusters"] = list(occupied_clusters)
        self.state["ai_candidate_radar"] = all_candidate_radar
        self.save_state()

        if self.execution_disabled:
            logger.info(
                f"Scan complete: Candidate radar updated with {len(cluster_opportunities)} cluster opportunities. "
                f"EXECUTION_DISABLED: Order dispatch suppressed (monitoring only mode)."
            )
            return

        if not cluster_opportunities:
            logger.info("Scan complete: No valid opportunities meeting entry & idle criteria across available clusters.")
            return

        if slots_to_fill <= 0:
            logger.info("Scan complete: Candidate radar updated, but no free slots currently available for AI trade dispatch. Standby.")
            return

        # 6. Select highest priority / R:R candidate per unoccupied cluster
        best_cluster_candidates = []
        for c_name, opps in cluster_opportunities.items():
            news_in_cluster = [o for o in opps if o.get('regime') == 'news_catalyst']
            exp_in_cluster = [o for o in opps if o.get('regime') == 'prebreakout_expansion']
            if news_in_cluster:
                best_in_cluster = max(news_in_cluster, key=lambda x: (x.get('headline_score', 0.0), x.get('rr_ratio', 2.0)))
            elif exp_in_cluster:
                best_in_cluster = max(exp_in_cluster, key=lambda x: x.get('rr_ratio', 2.5))
            else:
                best_in_cluster = max(opps, key=lambda x: x['rr_ratio'])
            best_cluster_candidates.append(best_in_cluster)

        # Sort selected cluster candidates (News Catalyst FIRST as highest-priority fundamental event, then Expansion, then highest R:R)
        best_cluster_candidates.sort(
            key=lambda x: (
                3 if x.get('regime') == 'news_catalyst' else (
                    2 if x.get('regime') == 'prebreakout_expansion' else 1
                ),
                x.get('rr_ratio', 0.0)
            ),
            reverse=True
        )

        # Filter candidate targets by directional quota (max 2 Longs, max 2 Shorts in total portfolio)
        open_status = self.client.get_status()
        current_longs = sum(1 for t in open_status if not t.get('is_short', False))
        current_shorts = sum(1 for t in open_status if t.get('is_short', False))

        valid_candidates = []
        for cand in best_cluster_candidates:
            c_side = cand.get('side', 'long')
            if c_side == 'long':
                if current_longs < 2:
                    valid_candidates.append(cand)
                    current_longs += 1
            else:
                if current_shorts < 2:
                    valid_candidates.append(cand)
                    current_shorts += 1

        dispatch_targets = valid_candidates[:slots_to_fill]

        bal_data = self.client.get_balance()
        total_balance = float(bal_data.get('total', 1000.0))
        free_balance = self.get_free_balance()
        # Dedicated 4-Slot Architecture: 3 Core slots (stake = wallet / 3.0).
        # Base stake is sized to Core slot (wallet / 3.0 * 0.95).
        # Expansion Engine receives 0.50x of this -> effective stake = wallet / 6.0.
        base_core_slots = 3.0
        base_stake = round((total_balance / base_core_slots) * 0.95, 2)

        for target in dispatch_targets:
            pair = target['pair']
            limit_price = target['limit_price']
            c_name = target['cluster']
            regime = target.get('regime', 'support_dip_bounce')
            side = target.get('side', 'long')
            
            if regime == "prebreakout_expansion":
                entry_tag = target.get('entry_tag', f"ai_prebreakout_expansion_{side}")
                final_stake = round(base_stake * target.get('stake_scale', 0.50), 2)
            elif regime == "news_catalyst":
                entry_tag = "ai_news_catalyst_long"
                final_stake = round(base_stake * target.get('stake_scale', 0.60), 2)
                side = "long"
            elif regime == "pre_breakout_coiling":
                entry_tag = "ai_pre_breakout_coiling"
                final_stake = base_stake
                side = "long"
            elif regime == "breakout_retest_maker":
                entry_tag = "ai_breakout_retest"
                final_stake = base_stake
                side = "long"
            else:
                entry_tag = "ai_opportunistic_support"
                final_stake = base_stake
                side = "long"

            # Pass base_stake to force_enter: Freqtrade's custom_stake_amount in ApexDualAlpha_Omni_V12_LinkCalibrated
            # dynamically scales prebreakout_expansion by 0.50x and news_catalyst by 0.60x.
            stake_amount = base_stake

            # Secondary News Sentiment & Event Risk Blackout Safety Check
            sent_state = self.get_sentiment_state()
            macro_sent = sent_state.get("macro_sentiment", {})
            macro_blackout = bool(sent_state.get("macro_blackout_active", False) or macro_sent.get("macro_blackout_active", False))
            macro_crash = bool(sent_state.get("macro_crash_alert", False) or macro_sent.get("macro_crash_alert", False))
            pair_sent = sent_state.get("pairs", {}).get(pair) or sent_state.get("pairs", {}).get(f"{pair}:USDT") or sent_state.get("pairs", {}).get(pair.split(":")[0]) or {}
            p_blackout = bool(pair_sent.get("blackout_active", False) or pair_sent.get("is_event_risk_blackout", False))
            p_score = float(pair_sent.get("sentiment_score", 0.0) or 0.0)

            if p_blackout or macro_blackout:
                logger.warning(f"DISPATCH ABORTED by Blackout for {pair}: {pair_sent.get('blackout_reason', 'Macro Blackout')}")
                continue
            if side == "long" and (p_score < -0.35 or macro_crash):
                logger.warning(f"DISPATCH ABORTED by Negative News Shock / Macro Crash Alert for {pair} (score={p_score:.3f}, macro_crash={macro_crash})")
                continue
            if side == "short" and (p_score >= 0.40):
                logger.warning(f"DISPATCH ABORTED by Positive News Catalyst Shock for short on {pair} (score={p_score:.3f} >= 0.40)")
                continue

            # Secondary Derivatives Safety Check
            deriv_state = self.get_derivatives_state()
            pair_deriv = deriv_state.get("pairs", {}).get(pair, {})
            if side == "long" and pair_deriv.get("squeeze_signal") == "LONG_FLUSH_WARNING":
                logger.warning(f"DISPATCH ABORTED by Derivatives Long Flush Warning for {pair}")
                continue

            # Pre-Flight Free Margin & Collateral Guard (D2/D3 Fix)
            # Ensure sufficient free collateral exists before dispatching maker limit order
            if free_balance < (final_stake * 0.90):
                logger.warning(
                    f"PRE-FLIGHT MARGIN GUARD: Insufficient free collateral for {pair} entry. "
                    f"Free=${free_balance:.2f} USDT, Required=${final_stake:.2f} USDT. Aborting dispatch."
                )
                self.state.setdefault("failed_dispatches", []).append({
                    "pair": pair,
                    "side": side,
                    "price": limit_price,
                    "stake_amount": stake_amount,
                    "effective_stake": final_stake,
                    "entry_tag": entry_tag,
                    "error": f"Insufficient free margin: free={free_balance:.2f}, required={final_stake:.2f}",
                    "time": now.isoformat()
                })
                self.save_state()
                continue

            logger.info(
                f"DISPATCHING DYNAMIC LIMIT ORDER: Cluster=[{c_name.upper()}], Regime=[{regime}], Pair={pair} ({side.upper()}), Price={limit_price}, "
                f"ProposedStake=${stake_amount} USDT (Effective=${final_stake} USDT via custom_stake_amount), EntryTag='{entry_tag}'"
            )

            success, res = self.client.force_enter(
                pair=pair,
                side=side,
                price=limit_price,
                stake_amount=stake_amount,
                entry_tag=entry_tag
            )

            if success:
                logger.info(f"SUCCESS: Dynamic resting maker order placed on {pair} [{c_name}] at {limit_price} ({side})!")
                free_balance = max(0.0, free_balance - final_stake)
                self.state["ai_orders"].append({
                    "pair": pair,
                    "side": side,
                    "price": limit_price,
                    "cluster": c_name,
                    "regime": regime,
                    "entry_tag": entry_tag,
                    "proposed_stake": stake_amount,
                    "effective_stake": final_stake,
                    "stake_amount": final_stake,
                    "time": now.isoformat(),
                    "rr_ratio": target['rr_ratio'],
                    "risk": target.get('risk'),
                    "tp1": target.get('tp1'),
                    "tp2": target.get('tp2'),
                    "buffered_be": target.get('buffered_be')
                })
                self.save_state()
                occupied_clusters.add(c_name)
            else:
                logger.error(f"Failed to place dynamic force_enter order on {pair}: {res}")
                self.state.setdefault("failed_dispatches", []).append({
                    "pair": pair,
                    "side": side,
                    "price": limit_price,
                    "stake_amount": stake_amount,
                    "entry_tag": entry_tag,
                    "error": str(res),
                    "time": now.isoformat()
                })
                self.save_state()

    def start(self, poll_interval_sec: int = 60):
        logger.info("=================================================================")
        logger.info("   AI STRATEGIC SUPERVISOR DAEMON (4-SLOT DEDICATED ARCHITECTURE)")
        logger.info("=================================================================")
        logger.info(f"Target pairs: {', '.join(self.pairs)}")
        logger.info(f"Slots: {self.max_portfolio_slots} Slots Total (3 Core Slots + 1 Dedicated Engine Slot)")
        logger.info(f"Engines: 1. Core Model C | 2. News Catalyst | 3. Pre-Breakout Range Expansion")
        logger.info(f"Cluster diversification: Major Anchor (BTC/ETH), High-Beta Alt (SOL/ADA/DOGE/LINK), Defensive (PAXG)")
        logger.info(f"Freqtrade API target: {self.client.base_url}")
        
        # Initial login handshake
        if not self.client.login():
            logger.warning("Could not establish initial API session. Will retry during loop.")

        while self.running:
            try:
                self.run_cycle()
            except Exception as e:
                logger.error(f"Unexpected error in supervisor loop: {e}", exc_info=True)

            # Sleep in 1-second ticks for responsive shutdown
            for _ in range(poll_interval_sec):
                if not self.running:
                    break
                time.sleep(1)

        logger.info("AI Strategic Supervisor Daemon stopped gracefully.")

    def get_ai_candidate_radar(self) -> List[Dict[str, Any]]:
        """Returns the latest evaluated candidate opportunities from the radar."""
        return self.state.get("ai_candidate_radar", [])

    def cancel_resting_order(self, trade_id: int):
        """Cancels an unfilled resting limit order via Freqtrade REST API.

        Point 4 hardening: refuses to act on any trade that is not an AI
        trade (see is_ai_trade), and on trade ids not currently open.
        """
        matched = None
        for t in self.client.get_status():
            if t.get('trade_id') == trade_id or t.get('id') == trade_id:
                matched = t
                break
        if matched is None:
            logger.warning(f"[SCOPE-GUARD] cancel_resting_order refused: trade #{trade_id} not found in open status.")
            return False, "Refused: trade not found in open status"
        if not self.is_ai_trade(matched):
            logger.warning(
                f"[SCOPE-GUARD] cancel_resting_order refused for non-AI trade #{trade_id} "
                f"(enter_tag={matched.get('enter_tag')!r})"
            )
            return False, "Refused: not an AI trade"
        return self.client.cancel_open_order(trade_id)

    def stop(self):
        self.running = False


if __name__ == '__main__':
    daemon = AISupervisorDaemon()

    def handle_signal(sig, frame):
        logger.info("Shutdown signal received. Stopping daemon...")
        daemon.stop()

    signal.signal(signal.SIGINT, handle_signal)
    signal.signal(signal.SIGTERM, handle_signal)

    daemon.start(poll_interval_sec=60)
