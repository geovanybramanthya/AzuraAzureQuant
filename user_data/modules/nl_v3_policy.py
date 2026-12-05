"""AzuraQuant V35 NL-V3 Policy Engine (Deterministic Macro-Calendar + Asymmetric Live Sentiment).

Pure Python standard library with optional NumPy support. Dual Docker (`/freqtrade/user_data`)
and local repo import safe. Zero external runtime dependencies, zero lookahead, and 100%
backtest/live parity for the deterministic macro-calendar engine.
"""

from __future__ import annotations

import bisect
import json
import logging
import math
import os
import sys
import threading
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, Optional, Tuple, Union

logger = logging.getLogger(__name__)


def _import_macro_calendar():
    """Import macro_calendar cleanly in both local repo and Docker container layouts."""
    try:
        from user_data.modules import macro_calendar as mc  # type: ignore

        return mc
    except ImportError:
        pass
    try:
        from modules import macro_calendar as mc  # type: ignore

        return mc
    except ImportError:
        pass
    mod_dir = str(Path(__file__).resolve().parent)
    if mod_dir not in sys.path:
        sys.path.insert(0, mod_dir)
    import macro_calendar as mc  # type: ignore

    return mc


_MC = _import_macro_calendar()

WINDOW_NONE = _MC.WINDOW_NONE
WINDOW_PRE_EVENT = _MC.WINDOW_PRE_EVENT
WINDOW_LIVE_SHOCK = _MC.WINDOW_LIVE_SHOCK
WINDOW_PAD_DRIFT = _MC.WINDOW_PAD_DRIFT

WINDOW_CODE_NONE = _MC.WINDOW_CODE_NONE
WINDOW_CODE_PRE_EVENT = _MC.WINDOW_CODE_PRE_EVENT
WINDOW_CODE_LIVE_SHOCK = _MC.WINDOW_CODE_LIVE_SHOCK
WINDOW_CODE_PAD_DRIFT = _MC.WINDOW_CODE_PAD_DRIFT

_EVENT_TABLE = _MC.get_event_table_utc()
_EVENT_EPOCHS: Tuple[float, ...] = tuple(row[0] for row in _EVENT_TABLE)
_EVENT_TYPES: Tuple[str, ...] = tuple(row[1] for row in _EVENT_TABLE)


def _safe_float(val: Any, default: float = 0.0) -> float:
    try:
        f = float(val)
        return f if math.isfinite(f) else default
    except Exception:
        return default


def _to_epoch_utc(ts: Union[datetime, float, int, str, None]) -> Optional[float]:
    if ts is None or isinstance(ts, bool):
        return None
    if isinstance(ts, (int, float)):
        f = float(ts)
        return f if math.isfinite(f) else None
    if isinstance(ts, datetime):
        try:
            dt = ts if ts.tzinfo is not None else ts.replace(tzinfo=timezone.utc)
            ep = float(dt.astimezone(timezone.utc).timestamp())
            return ep if math.isfinite(ep) else None
        except (TypeError, ValueError, OSError, OverflowError):
            return None
    if isinstance(ts, str):
        raw = ts.strip()
        if not raw:
            return None
        try:
            if raw.endswith("Z"):
                raw = raw[:-1] + "+00:00"
            dt = datetime.fromisoformat(raw)
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            ep = float(dt.astimezone(timezone.utc).timestamp())
            return ep if math.isfinite(ep) else None
        except (TypeError, ValueError, OSError, OverflowError):
            return None
    return None


# ---------------------------------------------------------------------------
# 1. Deterministic Macro-Calendar Engine (100% Backtest-Live Parity)
# ---------------------------------------------------------------------------

def classify_epoch_fast(ts_sec: float) -> Tuple[int, str, float, float]:
    """Direct wrapper around macro_calendar.classify_epoch_fast (O(log N), zero lookahead)."""
    return _MC.classify_epoch_fast(ts_sec)


def classify_epochs_vectorized(epochs_sec: Iterable[float]) -> Dict[str, Any]:
    """Direct wrapper around macro_calendar.classify_epochs_vectorized."""
    return _MC.classify_epochs_vectorized(epochs_sec)


def classify_macro_context(ts: Union[datetime, float, int, str]) -> Dict[str, Any]:
    """Classify a UTC timestamp into deterministic macro windows with exact next/last event types.

    Zero lookahead: relies solely on pre-published 2024-2026 FOMC/CPI/NFP schedules.
    Handles 1h-candle alignment cleanly:
      - CPI / NFP release at XX:30 UTC -> 1h open HH:00 has mins_to_next = 30.0 (PRE_30M & PRE_60M)
      - FOMC releases at XX:00 UTC -> 1h open HH-1:00 has mins_to_next = 60.0 (PRE_60M)
    """
    epoch = _to_epoch_utc(ts)
    if epoch is None:
        return {
            "window_code": WINDOW_CODE_NONE,
            "window_state": WINDOW_NONE,
            "event_type": "NONE",
            "last_event_type": "NONE",
            "next_event_type": "NONE",
            "mins_since_last": float("inf"),
            "mins_to_next": float("inf"),
            "is_pre_30m": False,
            "is_pre_60m": False,
            "is_live_shock": False,
            "is_pad_1h_6h": False,
            "is_pad_6h_12h": False,
            "is_pad_1h_12h": False,
            "pad_subwindow": "NONE",
        }
    w_code, active_ev, mins_since_last, mins_to_next = _MC.classify_epoch_fast(epoch)

    idx = bisect.bisect_right(_EVENT_EPOCHS, epoch)
    last_ev = _EVENT_TYPES[idx - 1] if idx > 0 else "NONE"
    next_ev = _EVENT_TYPES[idx] if idx < len(_EVENT_TYPES) else "NONE"

    is_live = w_code == WINDOW_CODE_LIVE_SHOCK
    is_pre_30m = (not is_live) and (mins_to_next <= 30.0)
    is_pre_60m = (not is_live) and (mins_to_next <= 60.0)
    is_pad_1h_12h = w_code == WINDOW_CODE_PAD_DRIFT
    is_pad_1h_6h = is_pad_1h_12h and (60.0 <= mins_since_last <= 360.0)
    is_pad_6h_12h = is_pad_1h_12h and (360.0 < mins_since_last <= 720.0)

    if is_pad_1h_6h:
        pad_sub = "PAD_1H_6H"
    elif is_pad_6h_12h:
        pad_sub = "PAD_6H_12H"
    else:
        pad_sub = "NONE"

    return {
        "window_code": w_code,
        "window_state": _MC.WINDOW_CODE_TO_STATE.get(w_code, WINDOW_NONE),
        "event_type": active_ev,
        "last_event_type": last_ev,
        "next_event_type": next_ev,
        "mins_since_last": mins_since_last,
        "mins_to_next": mins_to_next,
        "is_pre_30m": is_pre_30m,
        "is_pre_60m": is_pre_60m,
        "is_live_shock": is_live,
        "is_pad_1h_6h": is_pad_1h_6h,
        "is_pad_6h_12h": is_pad_6h_12h,
        "is_pad_1h_12h": is_pad_1h_12h,
        "pad_subwindow": pad_sub,
    }


def eval_macro_open_shield(
    ts: Union[datetime, float, int, str],
    is_short: bool,
    is_unscaled: bool,
    gross_roe: float,
    mode: str = "off",
    window: str = "pre60",
    events: Tuple[str, ...] = ("NFP", "FOMC"),
    underwater_roe: float = 0.0,
    profit_lock_min: float = 0.005,
    profit_lock_max: float = 0.015,
) -> Optional[str]:
    """Deterministic pre-event defensive shield for open unscaled SHORT positions.

    Modes:
      - 'off': disabled
      - 'exit_underwater': exit unscaled SHORT if gross_roe < underwater_roe
      - 'lock_small_green': exit unscaled SHORT if profit_lock_min <= gross_roe <= profit_lock_max
      - 'both': exit unscaled SHORT if gross_roe < underwater_roe OR profit_lock_min <= gross_roe <= profit_lock_max
    """
    if mode == "off" or (not is_short) or (not is_unscaled):
        return None
    ctx = classify_macro_context(ts)
    in_win = ctx["is_pre_30m"] if window == "pre30" else ctx["is_pre_60m"]
    if not in_win:
        return None
    if ctx["next_event_type"] not in events:
        return None
    if mode in ("exit_underwater", "both") and gross_roe < underwater_roe:
        return "macro_pre_short_underwater_shield"
    if mode in ("lock_small_green", "both") and (profit_lock_min <= gross_roe <= profit_lock_max):
        return "macro_pre_short_profit_lock"
    return None


def eval_macro_pre_stoploss_roe(
    ts: Union[datetime, float, int, str],
    is_short: bool,
    is_unscaled: bool,
    tight_sl_roe: float = 0.0,
    window: str = "pre60",
    events: Tuple[str, ...] = ("NFP", "FOMC"),
) -> Optional[float]:
    """Return tightened stoploss-from-open ROE (negative float, e.g. -0.04) before NFP/FOMC, or None."""
    if tight_sl_roe >= 0.0 or (not is_short) or (not is_unscaled):
        return None
    ctx = classify_macro_context(ts)
    in_win = ctx["is_pre_30m"] if window == "pre30" else ctx["is_pre_60m"]
    if not in_win:
        return None
    if ctx["next_event_type"] not in events:
        return None
    return float(tight_sl_roe)


def eval_macro_entry_policy(
    ts: Union[datetime, float, int, str],
    is_short: bool,
    pre_mode: str = "off",
    pre_taper: float = 0.50,
    pad_long_boost: float = 1.0,
    pad_cpi_6h12h_boost: float = 1.0,
) -> Tuple[bool, float, str]:
    """Evaluate deterministic macro-calendar entry filter and conviction stake multiplier.

    Returns (allow_entry, stake_multiplier, reason_tag).
    Never blanket-blocks LIVE_SHOCK or PRE_30M SHORT.
    """
    ctx = classify_macro_context(ts)

    # Trial B: Targeted Pre-Event Whiplash Filter (PRE_30M LONG & PRE_30M CPI only)
    if pre_mode != "off" and ctx["is_pre_30m"]:
        next_ev = ctx["next_event_type"]
        hit_pre_long = not is_short
        hit_pre_cpi = next_ev == "CPI"
        if hit_pre_long or hit_pre_cpi:
            tag = "macro_pre30_long" if hit_pre_long else "macro_pre30_cpi"
            if pre_mode == "veto":
                return False, 0.0, f"{tag}_veto"
            if pre_mode == "taper":
                return True, max(0.25, min(1.0, float(pre_taper))), f"{tag}_taper"

    # Trial C: PAD Drift Conviction Boost (PAD_1H_6H FOMC/NFP LONG + PAD_6H_12H CPI)
    if pad_long_boost > 1.0 and (not is_short) and ctx["is_pad_1h_6h"]:
        if ctx["last_event_type"] in ("FOMC", "NFP"):
            return True, float(pad_long_boost), "macro_pad_1h6h_fomc_nfp_long"
    if pad_cpi_6h12h_boost > 1.0 and ctx["is_pad_6h_12h"]:
        if ctx["last_event_type"] == "CPI":
            return True, float(pad_cpi_6h12h_boost), "macro_pad_6h12h_cpi"

    return True, 1.0, "macro_neutral"


def is_macro_pad_runway_eligible(
    ts: Union[datetime, float, int, str],
    is_short: bool,
    enable_fomc_nfp_long: bool = True,
    enable_cpi_6h12h: bool = True,
) -> bool:
    """Return True if trade timestamp is in a high-PF Post-Announcement Drift runway regime."""
    ctx = classify_macro_context(ts)
    if enable_fomc_nfp_long and (not is_short) and ctx["is_pad_1h_6h"] and ctx["last_event_type"] in ("FOMC", "NFP"):
        return True
    if enable_cpi_6h12h and ctx["is_pad_6h_12h"] and ctx["last_event_type"] == "CPI":
        return True
    return False


# ---------------------------------------------------------------------------
# 2. Clean NL-V3 Live Asymmetric Sentiment Engine
# ---------------------------------------------------------------------------

SAFE_NEUTRAL_STATE: Dict[str, Any] = {
    "last_updated": None,
    "daemon_status": "STALE_OR_UNAVAILABLE",
    "is_stale": True,
    "macro_sentiment": {
        "score": 0.0,
        "regime": "NEUTRAL",
        "macro_blackout_active": False,
        "is_macro_blackout_active": False,
        "macro_crash_alert": False,
        "is_macro_crash_alert": False,
    },
    "macro_blackout_active": False,
    "is_macro_blackout_active": False,
    "macro_crash_alert": False,
    "is_macro_crash_alert": False,
    "pairs": {},
    "v35_asymmetric": {
        "systemic_halt": False,
        "directional_shock": {"bias": "NEUTRAL", "intensity": 0.0, "corroborated_sources": 0, "category": "NONE"},
        "global_long_block": False,
        "global_short_block": False,
        "pair_guards": {},
    },
}


class NLv3SentimentReader:
    """Thread-safe cached reader for sentiment_state.json with strict staleness & backtest neutrality."""

    def __init__(self, cache_ttl_sec: float = 15.0, stale_cutoff_sec: float = 180.0) -> None:
        self._cache: Dict[str, Any] = {}
        self._cache_time: float = 0.0
        self._cache_by_path: Dict[str, Tuple[float, Dict[str, Any]]] = {}
        self._lock = threading.Lock()
        self._cache_ttl = float(cache_ttl_sec)
        self._stale_cutoff = float(stale_cutoff_sec)

    @staticmethod
    def _resolve_cache_key_and_candidates(custom_path: Optional[str]) -> Tuple[str, Tuple[Path, ...]]:
        if custom_path:
            try:
                resolved = str(Path(custom_path).resolve())
            except Exception:
                resolved = str(custom_path)
            return f"custom:{resolved}", (Path(custom_path),)
        env_path = os.environ.get("FREQTRADE_SENTIMENT_FILE")
        module_fallback = Path(__file__).resolve().parent.parent / "data" / "sentiment_state.json"
        if env_path:
            try:
                resolved = str(Path(env_path).resolve())
            except Exception:
                resolved = str(env_path)
            return f"env:{resolved}", (
                Path(env_path),
                module_fallback,
                Path("/freqtrade/user_data/data/sentiment_state.json"),
            )
        return "default", (
            Path("user_data/data/sentiment_state.json"),
            module_fallback,
            Path("/freqtrade/user_data/data/sentiment_state.json"),
        )

    def get_raw_state(self, is_backtest: bool = False, custom_path: Optional[str] = None) -> Dict[str, Any]:
        if is_backtest:
            return SAFE_NEUTRAL_STATE
        now_mono = time.monotonic()
        cache_key, cands = self._resolve_cache_key_and_candidates(custom_path)
        entry = None if (self._cache_time == 0.0 or not self._cache) else self._cache_by_path.get(cache_key)
        cache_valid = (
            entry is not None
            and (now_mono - entry[0] < self._cache_ttl)
            and bool(entry[1])
            and (
                entry[1].get("is_stale", False)
                or not self._is_stale(entry[1].get("last_updated"), time.time())
            )
        )
        if not cache_valid:
            with self._lock:
                if self._cache_time == 0.0 or not self._cache:
                    self._cache_by_path.clear()
                entry = self._cache_by_path.get(cache_key)
                now_mono = time.monotonic()
                now_wall = time.time()
                cache_valid = (
                    entry is not None
                    and (now_mono - entry[0] < self._cache_ttl)
                    and bool(entry[1])
                    and (
                        entry[1].get("is_stale", False)
                        or not self._is_stale(entry[1].get("last_updated"), now_wall)
                    )
                )
                if not cache_valid:
                    loaded: Any = None
                    for fp in cands:
                        try:
                            if fp.is_file():
                                loaded = json.loads(fp.read_text(encoding="utf-8"))
                                if isinstance(loaded, dict) and loaded:
                                    break
                        except Exception as exc:
                            logger.debug(f"NLv3SentimentReader failed reading {fp}: {exc}")
                    if not isinstance(loaded, dict):
                        state = SAFE_NEUTRAL_STATE
                    else:
                        is_stale = self._is_stale(loaded.get("last_updated"), now_wall)
                        state = SAFE_NEUTRAL_STATE if is_stale else loaded
                    self._cache_by_path[cache_key] = (now_mono, state)
                    self._cache = state
                    self._cache_time = now_mono
                    return state
        return entry[1] or SAFE_NEUTRAL_STATE

    def _is_stale(self, lu_val: Any, now: float) -> bool:
        if not lu_val or isinstance(lu_val, bool):
            return True
        if not math.isfinite(now):
            return True
        try:
            if isinstance(lu_val, (int, float)):
                lu_epoch = float(lu_val)
            elif isinstance(lu_val, str):
                raw = lu_val.strip()
                raw = raw[:-1] + "+00:00" if raw.endswith("Z") else raw
                dt = datetime.fromisoformat(raw)
                if dt.tzinfo is None:
                    dt = dt.replace(tzinfo=timezone.utc)
                lu_epoch = dt.astimezone(timezone.utc).timestamp()
            else:
                return True
            if not math.isfinite(lu_epoch):
                return True
            return (now - lu_epoch) > self._stale_cutoff
        except Exception:
            return True


_DEFAULT_READER = NLv3SentimentReader()


def get_cached_sentiment_state(is_backtest: bool = False, custom_path: Optional[str] = None) -> Dict[str, Any]:
    return _DEFAULT_READER.get_raw_state(is_backtest=is_backtest, custom_path=custom_path)


def _lookup_pair_entry(mapping: Dict[str, Any], pair: str) -> Dict[str, Any]:
    if not isinstance(mapping, dict):
        return {}
    hit = mapping.get(pair) or mapping.get(f"{pair}:USDT") or mapping.get(pair.split(":")[0])
    return hit if isinstance(hit, dict) else {}


def resolve_asymmetric_guard(raw_state: Dict[str, Any], pair: str) -> Dict[str, Any]:
    """Resolve unified NL-V3 asymmetric guard state for `pair` with graceful V2/V1 fallback."""
    if not isinstance(raw_state, dict) or raw_state.get("is_stale", False):
        return {
            "systemic_halt": False,
            "global_long_block": False,
            "global_short_block": False,
            "pair_long_block": False,
            "pair_short_block": False,
            "pair_score": 0.0,
            "shock_bias": "NEUTRAL",
            "reason": "neutral_or_stale",
        }

    pairs_dict = raw_state.get("pairs") if isinstance(raw_state.get("pairs"), dict) else {}
    pair_sent = _lookup_pair_entry(pairs_dict, pair)
    p_score = _safe_float(pair_sent.get("sentiment_score"), 0.0)
    v35 = raw_state.get("v35_asymmetric")

    if isinstance(v35, dict):
        systemic_halt = bool(v35.get("systemic_halt", False))
        global_long_block = bool(systemic_halt or v35.get("global_long_block", False))
        # Strict asymmetry: bear shock NEVER blocks SHORT; only systemic_halt or bull shock does.
        global_short_block = bool(systemic_halt or v35.get("global_short_block", False))
        pg = _lookup_pair_entry(v35.get("pair_guards") or {}, pair)
        pair_long_block = bool(global_long_block or pg.get("long_block", False))
        pair_short_block = bool(global_short_block or pg.get("short_block", False))
        if pg.get("bias_score") is not None:
            p_score = _safe_float(pg.get("bias_score"), p_score)
        dshock = v35.get("directional_shock") if isinstance(v35.get("directional_shock"), dict) else {}
        shock_bias = str(dshock.get("bias") or "NEUTRAL").upper()
        reason = str(pg.get("reason") or ("systemic_exchange_halt" if systemic_halt else "clear"))
        return {
            "systemic_halt": systemic_halt,
            "global_long_block": global_long_block,
            "global_short_block": global_short_block,
            "pair_long_block": pair_long_block,
            "pair_short_block": pair_short_block,
            "pair_score": p_score,
            "shock_bias": shock_bias,
            "reason": reason,
        }

    # Graceful V2/V1 fallback (fixes V34's symmetric global_abort bug!)
    macro_sent = raw_state.get("macro_sentiment") if isinstance(raw_state.get("macro_sentiment"), dict) else {}
    m_blk = bool(
        raw_state.get("macro_blackout_active", False)
        or raw_state.get("is_macro_blackout_active", False)
        or macro_sent.get("macro_blackout_active", False)
        or macro_sent.get("is_macro_blackout_active", False)
    )
    m_crash = bool(
        raw_state.get("macro_crash_alert", False)
        or raw_state.get("is_macro_crash_alert", False)
        or macro_sent.get("macro_crash_alert", False)
        or macro_sent.get("is_macro_crash_alert", False)
    )
    m_raw = macro_sent.get("score") if macro_sent.get("score") is not None else raw_state.get("macro_score")
    m_score = _safe_float(m_raw, 0.0)
    pair_blk = bool(pair_sent.get("blackout_active", False) or pair_sent.get("is_event_risk_blackout", False))

    systemic_halt = bool(m_blk or m_crash)
    global_long_block = bool(systemic_halt or (m_score <= -0.45))
    global_short_block = bool(systemic_halt or (m_score >= 0.55))
    pair_long_block = bool(global_long_block or pair_blk)
    pair_short_block = bool(global_short_block)
    shock_bias = "BEAR" if (systemic_halt or m_score <= -0.35) else ("BULL" if m_score >= 0.40 else "NEUTRAL")
    return {
        "systemic_halt": systemic_halt,
        "global_long_block": global_long_block,
        "global_short_block": global_short_block,
        "pair_long_block": pair_long_block,
        "pair_short_block": pair_short_block,
        "pair_score": p_score,
        "shock_bias": shock_bias,
        "reason": "v2_fallback",
    }


def allow_live_entry(
    pair: str,
    is_short: bool,
    is_backtest: bool = False,
    raw_state: Optional[Dict[str, Any]] = None,
    custom_path: Optional[str] = None,
) -> Tuple[bool, str]:
    """Asymmetric NL-V3 live entry gate. Returns (allowed, reason)."""
    if is_backtest:
        return True, "backtest_neutral"
    state = raw_state if raw_state is not None else get_cached_sentiment_state(False, custom_path)
    g = resolve_asymmetric_guard(state, pair)
    if g["systemic_halt"]:
        return False, "systemic_halt"
    if not is_short:
        if g["pair_long_block"] or g["global_long_block"] or (g["pair_score"] < -0.35):
            return False, f"long_blocked:{g['reason']}"
        return True, "clear"
    if g["pair_short_block"] or g["global_short_block"] or (g["pair_score"] >= 0.40):
        return False, f"short_blocked:{g['reason']}"
    return True, "clear"


def check_live_emergency_exit(
    pair: str,
    is_short: bool,
    spot_profit: float,
    close_t1: float,
    ema_21: float,
    rsi: float,
    has_candle: bool = True,
    is_backtest: bool = False,
    raw_state: Optional[Dict[str, Any]] = None,
    custom_path: Optional[str] = None,
) -> Optional[str]:
    """NL-V3 live emergency invalidation with ZERO force-exit trap on healthy/flat trades.

    Rules:
      1. NEVER force-exit profitable or flat trades (spot_profit >= -0.002).
      2. If systemic_halt is True (corroborated EXCHANGE_HALT) and trade is underwater (spot_profit < -0.002),
         exit with 'news_emergency_invalidation'.
      3. Otherwise, ONLY exit when directional shock is strictly AGAINST the open position AND
         price confirms deep structural breakdown (spot_profit <= -1.5% AND EMA21/RSI break).
    """
    if is_backtest:
        return None
    if spot_profit is None or isinstance(spot_profit, bool):
        return None
    try:
        sp = float(spot_profit)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(sp) or sp >= -0.002:
        return None

    state = raw_state if raw_state is not None else get_cached_sentiment_state(False, custom_path)
    g = resolve_asymmetric_guard(state, pair)

    if g["systemic_halt"]:
        return "news_emergency_invalidation"

    if sp > -0.015:
        return None

    if not is_short:
        against_pos = bool(g["pair_long_block"] or g["global_long_block"] or (g["pair_score"] < -0.50))
        if not against_pos:
            return None
        if has_candle:
            tech_break = (
                False
                if (close_t1 is None or ema_21 is None or rsi is None)
                else bool((close_t1 < ema_21) and (rsi < 45.0))
            )
        else:
            tech_break = True
        return "news_emergency_invalidation" if tech_break else None

    against_pos = bool(g["pair_short_block"] or g["global_short_block"] or (g["pair_score"] > 0.40))
    if not against_pos:
        return None
    if has_candle:
        tech_break = (
            False
            if (close_t1 is None or ema_21 is None or rsi is None)
            else bool((close_t1 > ema_21) and (rsi > 55.0))
        )
    else:
        tech_break = True
    return "news_emergency_invalidation" if tech_break else None
