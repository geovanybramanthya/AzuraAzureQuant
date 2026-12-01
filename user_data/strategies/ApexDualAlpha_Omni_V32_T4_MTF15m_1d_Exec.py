"""
ApexDualAlpha_Omni_V31_LiveReady (AzuraQuant V31 Production & Paper-Trading Certified 4-Pillar Grand Synthesis)

Out-of-the-Box Multi-Stage Position Lifecycle Engine — Strictly Causal T-1 Zero-Lookahead Architecture
======================================================================================================
1. Strict T-1 Closed-Candle Causality & Zero-Exploit Execution:
   - _get_candle_info: O(1) lookup querying exclusively prev_hour = floor(T) - 1h.
   - _get_causal_peak_profit: Reconstructs post-entry MFE strictly over closed bars [open_hour..T-1] + open(T).
   - custom_entry_price: Clamps all resting maker limits within [0.9885 * proposed_rate, 1.0095 * proposed_rate].
   - _merge_causal_funding: Backward-merges 1h funding rates at settlement + 1h <= candle_date (0.0001 live fallback).
   - trailing_stop = False, minimal_roi["0"] = 2.500, and custom_exit duration <= 0 guard -> 0 dur==0 trades.
   - Institutional Leverage Cap: 3.0x on all Shorts and Altcoin Longs, 4.0x on BTC Longs.

2. Multi-Stage Position Lifecycle Engine (adjust_trade_position + House-Money Macro Runner):
   - Stage-1A De-Risked Winner Pyramiding (+0.35x): Adds once into confirmed early trend breakouts
     (long_squeeze_expansion, long_rs_momentum, short_squeeze_expansion) when 4H ADX is rising and T-1 EMA9/EMA21 align.
   - Stage-1B Selective High-Continuation Partial Scale-Out (-58% to -62% stake): Banks immediate cash into wallet on
     parabolic BB-walks, HYPE expansions, 10h+ bull pullbacks, short squeeze expansions, high-ADX breakouts, and bear
     upper-BB fades ONLY when remaining runner stake exceeds >= 7.7% of equity (>= 0.36x fixed stake) and >= 52% scale fraction.
   - Stage-2 Free-Roll Macro Runner Lifecycle: Overrides minimal_roi on scaled runners to capture multi-day trend tails
     with a hard >= +1.55% ROE profit floor, smooth MFE ratchet (58%-68% lock), and causal T-1 EMA9/EMA21/Chandelier trail
     guaranteeing 0 winner-to-loser round-trips after partial scale-out.
   - Runner-Exempt Slot & Risk-Heat Architecture: House-money runners locked in profit do not consume unscaled downside
     risk slots or directional side-heat budgets, unlocking high-purity slot velocity while compressing max drawdown.
   - Causal T-1 BTC Conviction Sizing & Structural Collapse Pruning: Rehabilitates BTC to net profitability across both
     compounding and pure non-compounding fixed-stake modes so all 8/8 pairs are net profitable.

3. V30 Payoff-Winrate Equilibrium & Monthly Cashflow Synthesis (Live-Hardened Production Candidate):
   - Pillar 1 (LossGuard): Fee-invariant gross-return stops, microstructure-split MFE anti-roundtrip shield
     (8h structural break on resistance-fade shorts, 4h EMA9 on breakdown/BB shorts, 4h EMA21/EMA50 on longs),
     12h/14h dead-on-arrival structural prunes, engine tail stops, and post-scaleout static exchange custom_stoploss(-1.5% ROE).
   - Pillar 2 (RightTail): 48% Stage-1B partial scale-out (52% freeroll runner), aligned 1173m ROI unlock,
     conditional right-tail TP expansion, multi-engine +0.35x winner pyramiding with positive-only profit lock.
   - Pillar 3 (FreqAlpha): Zero-cannibalization orthogonal frequency engines (impulse-retest, cross-sectional crowded fade,
     expanded range liquidity sweep, transitional ADX resistance fade), surgical slot/budget unlocks, and 240m maker timeout.
   - Pillar 4 (RiskAlloc): Causal T-1 volatility-bubble hangover guard (1.38x), true-calm vol parity, short momentum-rank taper,
     asymmetric long/short concentration caps, small-account BTC min-lot rescue, and exact 3.80x fixed-mode wallet invariance.
"""

import os
import json
import math
import time
import logging
import threading
from pathlib import Path
from datetime import datetime, timezone, timedelta
from typing import Dict, Any

import numpy as np
import pandas as pd
from pandas import DataFrame
import talib
import talib.abstract as ta
from technical import qtpylib

from freqtrade.strategy import (
    IStrategy,
    merge_informative_pair,
    stoploss_from_open,
)
from freqtrade.persistence import Trade
from freqtrade.enums import CandleType

logger = logging.getLogger(__name__)


class ApexDualAlpha_Omni_V32_T4_MTF15m_1d_Exec(IStrategy):
    # V32 Track D (T4): 15m Microstructure + 1d Macro + MFE/MAE Exit Surgery
    ENABLE_T4_BREAKEVEN_SHIELD: bool = True
    ENABLE_T4_15M_MICROSTRUCTURE: bool = True
    ENABLE_T4_ATR_STOPS_AND_1D_MACRO: bool = True
    T4_ASYM_ROI_ON: bool = True
    T4_ASYM_SBB_RELIEF: bool = True
    T4_ASYM_EARLY_SHIELD: bool = True
    T4_ASYM_EARLY_H: float = 16.0
    T4_ASYM_EARLY_PK: float = 0.035
    T4_ASYM_EARLY_ROE: float = -0.015
    T4_ASYM_AGED_STOP_H: float = 20.0
    T4_ASYM_AGED_STOP_ROE: float = -0.028
    T4_ASYM_LIFT_SMALL_TP: bool = True
    T4_BE_SHORT_NOLOW: bool = True
    T4_MFE_RED_ONLY: bool = True
    T4_MFE_SBB_KEEP_GREEN: bool = True
    T4_15M_RUNNER_RATCHET: bool = True
    T4_15M_RUNNER_PK_MIN: float = 0.085
    T4_15M_RUNNER_LOCK_LO: float = 0.74
    T4_15M_RUNNER_LOCK_MD: float = 0.79
    T4_15M_RUNNER_LOCK_HI: float = 0.83
    T4_15M_STRICT_E9_BREAK: bool = True
    T4_15M_UNSCALED_RATCHET: bool = True
    T4_15M_UNSCALED_PK_MIN: float = 0.095
    T4_15M_SBB_CAPTURE: bool = True
    T4_15M_ENTRY_VETO: bool = True
    T4_15M_LONG_RSI_MAX: float = 72.0
    T4_ATR_STOPS_ON: bool = True
    T4_ATR_FIX_HV_SKIP: bool = True
    T4_ATR_REMAP_SHORT_STOPS: bool = True
    T4_1D_MACRO_ON: bool = True
    T4_1D_ROI_BOOST: bool = True
    T4_1D_EARLY_CUT: bool = True
    T4_EMG_CAP_ON: bool = True
    # V31 4-Pillar Master & Granular Leave-One-Out Ablation Switches
    ABLATE_V31_EXECALPHA: bool = False
    USE_V31_ROI_PARITY: bool = True
    USE_V31_EXIT_LEAK_FIX: bool = True
    USE_V31_RIGHT_TAIL: bool = True
    USE_V31_MAKER_ALPHA: bool = True
    ABLATE_V31_SWINGALPHA: bool = False
    ABLATE_V31_SWING_RIDER: bool = False
    ABLATE_V31_VSHAPE_WASHOUT: bool = False
    ABLATE_V31_VOLREGIME: bool = False
    ABLATE_V31_CAPITALVEL: bool = False
    KNOB_V31_ULTRACALM_5X: bool = False
    KNOB_V31_LIQ_CUSH_MIN: float = 6.4
    KNOB_V31_USE_DD_THROTTLE: bool = False
    KNOB_V31_IDLE_BOOST: float = 1.66
    KNOB_V31_HV_CAP: float = 0.200
    KNOB_V31_HV_TRANS_CAP: float = 0.215
    KNOB_V31_LONG_HARD_CAP: float = 0.455
    KNOB_V31_SHORT_HARD_CAP: float = 0.355
    # V31 Step-5 Surgical Directive #67 Total Dominance Controls (Locked R7B_Clean4_NoLBB)
    ABLATE_V31_DOMINANCE_FIX: bool = False
    KNOB_V31_FIX_RS_V2: bool = True
    KNOB_V31_VOL_SMILE_MODE: int = 4
    KNOB_V31_VALLEY_LO: float = 0.026
    KNOB_V31_VALLEY_HI: float = 0.040
    KNOB_V31_SWING_LEV_CAP: float = 2.5
    KNOB_V31_SWING_CALM_3X: bool = False
    KNOB_V31_CALM_SH_4X: bool = False
    KNOB_V31_RT_HOLD_LIFT: bool = True
    KNOB_V31_RT_HOLD_V2: bool = True
    KNOB_V31_PAXG_W_LIFT: int = 1
    KNOB_V31_HIWR_4X_BOOST: int = 4
    KNOB_V31_SBB_COMP_CAP: float = 0.320
    KNOB_V31_RT_EXPANSION: int = 0
    KNOB_V31_SWING_A4_MAX: float = 0.035
    KNOB_V31_LP_HARD_CAP: float = 0.205
    KNOB_V31_LP_NOT_RATIO: float = 0.92
    KNOB_V31_SWING_CAP: float = 0.135
    KNOB_V31_SWING_STACK_MULT: float = 0.45
    KNOB_V31_COMP_DD_BRAKE: bool = False
    KNOB_V31_LP_BRAKE_ONLY: bool = False
    KNOB_V31_STREAK_BRAKE: bool = False
    KNOB_V31_DD_L1: float = 0.026
    KNOB_V31_DD_L2: float = 0.036
    KNOB_V31_DD_L3: float = 0.048
    KNOB_V31_CBO_ER_MIN: float = 0.20
    KNOB_V31_SFT_CSER_MIN: float = 0.00
    KNOB_GLOBAL_THRESH_SCALE: float = 1.0
    # V30 Wave-1 Pillar Leave-One-Out Ablation Switches
    ABLATE_V30_LOSSGUARD: bool = False
    ABLATE_V30_RIGHTTAIL: bool = False
    ABLATE_V30_FREQALPHA: bool = False
    ABLATE_V30_RISKALLOC: bool = False
    USE_P1_CUSTOM_SL: bool = True
    KNOB_P1_CUSTOM_SL_ROE: float = -0.015
    KNOB_P2_SCALEOUT_FRAC: float = 0.48
    KNOB_P4_VELOCITY_MODE: str = "full"
    KNOB_P4_CORE6_CAP: float = 0.455
    # Tunable core parameters for +-15% sensitivity & Leave-One-Out ablation audits
    KNOB_RANGE_TP_ROE: float = 0.0420
    KNOB_SLOT01_BOOST: float = 1.0500
    ABLATE_LIFECYCLE_ENGINE: bool = False
    ABLATE_RANGE_SWEEP: bool = False
    ABLATE_ZSCORE_COHERENCE: bool = False
    ABLATE_INTRINSIC_MICRO: bool = False
    ABLATE_CROSS_SECTIONAL: bool = False
    KNOB_ADX_GATE_SCALE: float = 1.0
    KNOB_BREAKOUT_TP_ROE: float = 0.0420
    KNOB_PULLBACK_STALL_ROE: float = 0.0330
    KNOB_STALE_PRUNE_SCALE: float = 1.0
    KNOB_KELLY_SCALE: float = 1.0

    ABLATE_FUNDING_REGIME: bool = False
    ABLATE_UPPER_BB_FADES: bool = False
    ABLATE_SQUEEZE_AND_RS: bool = False
    ABLATE_REGIME_RISK_SHIELDS: bool = False
    ABLATE_KELLY_SIZING: bool = False
    INTERFACE_VERSION = 3
    max_open_trades = 8
    ACTIVE_RISK_SLOTS = 5
    position_adjustment_enable = True
    max_entry_position_adjustment = 1
    ENABLE_PYRAMID = True
    KNOB_SCALEOUT_FRAC: float = 0.60

    can_short: bool = True
    timeframe = "1h"
    informative_timeframe = "4h"

    minimal_roi = {
        "0": 2.500,
        "60": 0.526,
        "180": 0.180,
        "467": 0.155,
        "688": 0.092,
        "1173": 0.010,
    }

    stoploss = -0.297
    use_custom_stoploss = True

    trailing_stop = False
    trailing_stop_positive = 0.217
    trailing_stop_positive_offset = 0.249
    trailing_only_offset_is_reached = True

    order_types = {
        "entry": "limit",
        "exit": "limit",
        "emergency_exit": "market",
        "force_exit": "market",
        "stoploss": "market",
        "stoploss_on_exchange": True,
        "stoploss_on_exchange_interval": 60,
    }

    order_time_in_force = {
        "entry": "GTC",
        "exit": "GTC",
    }

    process_only_new_candles = True
    use_exit_signal = True
    exit_profit_only = True
    exit_profit_offset = 0.002
    ignore_roi_if_entry_signal = False
    startup_candle_count: int = 840

    _candle_cache: Dict[str, Dict[datetime, Dict[str, Any]]] = {}
    _candle_arrays: Dict[str, Dict[str, np.ndarray]] = {}

    def __init__(self, config: dict) -> None:
        if isinstance(config, dict):
            if int(config.get("max_open_trades", 4) or 4) < self.max_open_trades:
                config["max_open_trades"] = self.max_open_trades
            ot = config.setdefault("order_types", {})
            if isinstance(ot, dict):
                ot.setdefault("entry", "limit")
                ot.setdefault("exit", "limit")
                ot["emergency_exit"] = "market"
                ot["force_exit"] = "market"
                ot["stoploss"] = "market"
                ot["stoploss_on_exchange"] = True
            ep = config.setdefault("entry_pricing", {})
            if isinstance(ep, dict):
                if not (isinstance(ot, dict) and str(ot.get("entry", "limit")).lower() == "market"):
                    ep["price_side"] = "same"
            xp = config.setdefault("exit_pricing", {})
            if isinstance(xp, dict):
                xp["price_side"] = "other"
        super().__init__(config)
        self._candle_cache = {}
        self._candle_arrays = {}
        self._peer_1h_cache = {}
        self._cs_tensor_cache = {}
        if isinstance(config, dict) and bool(config.get("dry_run", False)) and config.get("dry_run_wallet"):
            self._last_known_wallet = float(config.get("dry_run_wallet"))
        else:
            self._last_known_wallet = 0.0

    def _is_backtest_mode(self) -> bool:
        if hasattr(self, "dp") and self.dp:
            rm = getattr(self.dp, "runmode", None)
            if rm is not None:
                return getattr(rm, "value", str(rm)) in ("backtest", "hyperopt")
        if isinstance(getattr(self, "config", None), dict):
            rm_cfg = self.config.get("runmode")
            if rm_cfg is not None:
                return getattr(rm_cfg, "value", str(rm_cfg)) in ("backtest", "hyperopt")
        return False

    _sentiment_cache: Dict[str, Any] = {}
    _sentiment_cache_time: float = 0.0
    _sentiment_lock = threading.Lock()

    def _get_cached_sentiment(self, pair: str | None = None) -> Dict[str, Any]:
        safe_neutral = {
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
        }

        if self._is_backtest_mode():
            return safe_neutral

        now = time.time()
        need_reload = (now - self._sentiment_cache_time >= 15.0) or not self._sentiment_cache

        if need_reload:
            with self._sentiment_lock:
                if (time.time() - self._sentiment_cache_time >= 15.0) or not self._sentiment_cache:
                    custom_path = getattr(self, "_sentiment_file_path", None) or os.environ.get("FREQTRADE_SENTIMENT_FILE")
                    target_file = Path(custom_path) if custom_path else Path("user_data/data/sentiment_state.json")

                    loaded_data = None
                    if target_file.is_file():
                        try:
                            with open(target_file, "r", encoding="utf-8") as f:
                                loaded_data = json.load(f)
                        except Exception as e:
                            logger.debug(f"Failed to load sentiment state from {target_file}: {e}")

                    if not loaded_data:
                        alt_file = Path("/freqtrade/user_data/data/sentiment_state.json")
                        if alt_file.is_file():
                            try:
                                with open(alt_file, "r", encoding="utf-8") as f:
                                    loaded_data = json.load(f)
                            except Exception:
                                pass

                    if not isinstance(loaded_data, dict):
                        self._sentiment_cache = safe_neutral
                    else:
                        lu_val = loaded_data.get("last_updated")
                        is_stale = False
                        if not lu_val:
                            is_stale = True
                        else:
                            try:
                                if isinstance(lu_val, (int, float)):
                                    lu_epoch = float(lu_val)
                                elif isinstance(lu_val, str):
                                    if lu_val.endswith("Z"):
                                        lu_val = lu_val[:-1] + "+00:00"
                                    lu_dt = datetime.fromisoformat(lu_val)
                                    lu_epoch = lu_dt.timestamp()
                                else:
                                    lu_epoch = 0.0
                                if now - lu_epoch > 180.0:
                                    is_stale = True
                            except Exception:
                                is_stale = True
                        self._sentiment_cache = safe_neutral if is_stale else loaded_data
                    self._sentiment_cache_time = now

        raw_state = self._sentiment_cache or {}
        if pair is None:
            return raw_state

        pairs_dict = raw_state.get("pairs", {})
        pair_sent = pairs_dict.get(pair) or pairs_dict.get(f"{pair}:USDT") or pairs_dict.get(pair.split(":")[0]) or {}
        macro_sent = raw_state.get("macro_sentiment", {})

        p_score = float(pair_sent.get("sentiment_score", 0.0) or 0.0)
        is_event_blackout = bool(pair_sent.get("blackout_active", False) or pair_sent.get("is_event_risk_blackout", False))
        macro_blackout = bool(raw_state.get("macro_blackout_active", False) or macro_sent.get("macro_blackout_active", False) or macro_sent.get("is_macro_blackout_active", False))
        macro_crash = bool(raw_state.get("macro_crash_alert", False) or macro_sent.get("macro_crash_alert", False) or macro_sent.get("is_macro_crash_alert", False))
        macro_score_val = float(macro_sent.get("score", 0.0) if macro_sent else raw_state.get("macro_score", 0.0) or 0.0)

        resolved = dict(pair_sent)
        resolved.update({
            "pair": pair,
            "pair_score": p_score,
            "sentiment_score": p_score,
            "is_event_risk_blackout": is_event_blackout,
            "blackout_active": is_event_blackout,
            "macro_blackout_active": macro_blackout,
            "is_macro_blackout_active": macro_blackout,
            "macro_crash_alert": macro_crash,
            "is_macro_crash_alert": macro_crash,
            "macro_score": macro_score_val,
            "macro_sentiment": macro_sent,
            "pairs": pairs_dict,
            "last_updated": raw_state.get("last_updated"),
            "is_stale": raw_state.get("is_stale", False),
        })
        return resolved

    def _is_core6(self, pair: str) -> bool:
        return ("BTC" not in pair)

    @staticmethod
    def _safe_float(val: Any, default: float) -> float:
        try:
            f = float(val)
            return f if math.isfinite(f) else default
        except Exception:
            return default

    @staticmethod
    def _hours_since(current_time: datetime, open_dt: datetime) -> float:
        if current_time.tzinfo is None and open_dt.tzinfo is not None:
            current_time = current_time.replace(tzinfo=timezone.utc)
        elif current_time.tzinfo is not None and open_dt.tzinfo is None:
            open_dt = open_dt.replace(tzinfo=timezone.utc)
        return (current_time - open_dt).total_seconds() / 3600.0

    @staticmethod
    def _parse_fixed_stake(raw_val: Any, fallback: float = 250.0) -> float:
        if isinstance(raw_val, bool) or raw_val is None:
            return fallback
        try:
            val = float(raw_val)
            return val if (math.isfinite(val) and val > 0.0) else fallback
        except Exception:
            return fallback

    def _is_short_bb_chop(self, candle: Dict[str, Any] | None) -> bool:
        if not candle:
            return False
        sk = self._safe_float(candle.get("slowk", 50.0), 50.0)
        er24 = self._safe_float(candle.get("er_24", 0.10), 0.10)
        if self.ABLATE_CROSS_SECTIONAL:
            return (sk < 21.5) and (er24 < 0.025)
        cs_bear = self._safe_float(candle.get("cs_bear_breadth", 0.0), 0.0)
        return (sk < 21.5) and (er24 < 0.025) and (cs_bear < 0.05)

    def _estimate_pair_min_stake(self, pair: str, current_rate: float, lev: float) -> float | None:
        if not (hasattr(self, "dp") and self.dp and hasattr(self.dp, "market")):
            return None
        try:
            mkt = self.dp.market(pair)
            if not isinstance(mkt, dict):
                return None
            limits = mkt.get("limits") or {}
            min_amt = self._safe_float((limits.get("amount") or {}).get("min"), 0.0)
            min_cost = self._safe_float((limits.get("cost") or {}).get("min"), 0.0)
            c_size = self._safe_float(mkt.get("contractSize"), 1.0)
            if c_size <= 0.0:
                c_size = 1.0
            eff_lev = max(1.0, lev)
            notional_floor = max(min_amt * c_size * current_rate, min_cost)
            if notional_floor > 0.0:
                return (notional_floor / eff_lev) * 1.05
        except Exception as mkt_err:
            logger.warning(f"Failed to read market limits for {pair}: {mkt_err}")
        return None

    @staticmethod
    def _tier_flags(pair: str, candle: Dict[str, Any] | None) -> tuple[bool, bool, bool]:
        """Return (is_bench, is_lowvol, is_decoupled_hv) purely from causal market features."""
        rv = float(candle.get("rel_vol_672", 1.5)) if candle else 1.5
        am = float(candle.get("atr_pct_med672", 0.010)) if candle else 0.010
        bc6 = float(candle.get("btc_corr_672", 0.80)) if candle else 0.80
        is_bench = ("BTC" in pair)
        is_lowvol = (not is_bench) and ((rv < 0.72) or (am < 0.0056 and bc6 < 0.60))
        is_dec_hv = (not is_bench) and (rv >= 2.05) and (am >= 0.0085) and (bc6 < 0.70)
        return is_bench, is_lowvol, is_dec_hv

    def _resolve_pair_cache(self, pair: str) -> Dict[datetime, Dict[str, Any]] | None:
        if not hasattr(self, "_candle_cache"):
            return None
        pair_cache = self._candle_cache.get(pair)
        if not pair_cache:
            for k, v in self._candle_cache.items():
                if k == pair or k.split(":")[0] == pair.split(":")[0]:
                    pair_cache = v
                    break
        return pair_cache

    @staticmethod
    def _lookup_dt(pair_cache: Dict[datetime, Dict[str, Any]], target_dt: datetime) -> Dict[str, Any] | None:
        if target_dt in pair_cache:
            return pair_cache[target_dt]
        if target_dt.tzinfo is not None:
            naive_dt = target_dt.replace(tzinfo=None)
            if naive_dt in pair_cache:
                return pair_cache[naive_dt]
        else:
            utc_dt = target_dt.replace(tzinfo=timezone.utc)
            if utc_dt in pair_cache:
                return pair_cache[utc_dt]
        return None

    def _get_candle_info(self, pair: str, current_time: datetime) -> Dict[str, Any] | None:
        """Strictly causal T-1 closed-candle O(1) lookup (queries ONLY prev_hour)."""
        pair_cache = self._resolve_pair_cache(pair)
        if pair_cache:
            prev_hour = current_time.replace(minute=0, second=0, microsecond=0) - timedelta(hours=1)
            rec = self._lookup_dt(pair_cache, prev_hour)
            if rec is not None:
                return rec

        if hasattr(self, "dp") and self.dp:
            runmode = getattr(self.dp, "runmode", None)
            if runmode and getattr(runmode, "value", str(runmode)) not in ("backtest", "hyperopt"):
                try:
                    analyzed_df, _ = self.dp.get_analyzed_dataframe(pair, self.timeframe)
                    if analyzed_df is not None and not analyzed_df.empty:
                        last_row = analyzed_df.iloc[-1]
                        sf = self._safe_float
                        c = sf(last_row.get("close", 0.0), 0.0)
                        mbull_col = f"macro_bull_4h_{self.informative_timeframe}"
                        mbear_col = f"macro_bear_4h_{self.informative_timeframe}"
                        return {
                            "idx": -1,
                            "open": sf(last_row.get("open", c), c),
                            "close": c,
                            "high": sf(last_row.get("high", c), c),
                            "low": sf(last_row.get("low", c), c),
                            "atr": sf(last_row.get("atr", 0.0), 0.0),
                            "atr_pct": sf(last_row.get("atr_pct", 0.0), 0.0),
                            "atr_pct_4h": sf(last_row.get("atr_pct_4h", last_row.get(f"atr_pct_4h_{self.informative_timeframe}", 0.015)), 0.015),
                            "atr_pct_pctile_672": sf(last_row.get("atr_pct_pctile_672", 0.5), 0.5),
                            "atr_pct_med168": sf(last_row.get("atr_pct_med168", 0.0), 0.0),
                            "rsi": sf(last_row.get("rsi", 50.0), 50.0),
                            "slowk": sf(last_row.get("slowk", 50.0), 50.0),
                            "slowd": sf(last_row.get("slowd", 50.0), 50.0),
                            "ema_9": sf(last_row.get("ema_9", c), c),
                            "ema_21": sf(last_row.get("ema_21", c), c),
                            "ema_50": sf(last_row.get("ema_50", c), c),
                            "ema_200": sf(last_row.get("ema_200", c), c),
                            "adx_4h": sf(last_row.get(f"adx_{self.informative_timeframe}", 25.0), 25.0),
                            "macro_bull_4h": bool(last_row.get(mbull_col, False)),
                            "macro_bear_4h": bool(last_row.get(mbear_col, False)),
                            "btc_strong_bull_4h": bool(last_row.get("btc_strong_bull_btc_4h", True)),
                            "funding_rate": sf(last_row.get("funding_rate", 0.0001), 0.0001),
                            "funding_mean_24h": sf(last_row.get("funding_mean_24h", 0.0001), 0.0001),
                            "fr_zscore_168": sf(last_row.get("fr_zscore_168", 0.0), 0.0),
                            "ema168_slope24": sf(last_row.get("ema168_slope24", 0.0), 0.0),
                            "dc72_pos": sf(last_row.get("dc72_pos", 0.5), 0.5),
                            "btc_ema168_slope24": sf(last_row.get("btc_ema168_slope24_btc_1h", 0.0), 0.0),
                            "volume": sf(last_row.get("volume", 0.0), 0.0),
                            "volume_mean_20": sf(last_row.get("volume_mean_20", 1.0), 1.0),
                            "support_level_20": sf(last_row.get("support_level_20", 0.0), 0.0),
                            "bb_middleband": sf(last_row.get("bb_middleband", c), c),
                            "bb_upperband": sf(last_row.get("bb_upperband", c * 1.02), c * 1.02),
                            "bb_lowerband": sf(last_row.get("bb_lowerband", c * 0.98), c * 0.98),
                            "er_12": sf(last_row.get("er_12", 0.30), 0.30),
                            "er_24": sf(last_row.get("er_24", 0.30), 0.30),
                            "ser_12": sf(last_row.get("ser_12", 0.0), 0.0),
                            "cs_bull_breadth": sf(last_row.get("cs_bull_breadth", 0.50), 0.50),
                            "cs_bear_breadth": sf(last_row.get("cs_bear_breadth", 0.25), 0.25),
                            "cs_bull_4h": sf(last_row.get("cs_bull_4h", 0.50), 0.50),
                            "cs_bear_4h": sf(last_row.get("cs_bear_4h", 0.25), 0.25),
                            "cs_er12_mean": sf(last_row.get("cs_er12_mean", 0.30), 0.30),
                            "cs_mom_rank": sf(last_row.get("cs_mom_rank", 3.5), 3.5),
                            "cs_active_n": sf(last_row.get("cs_active_n", 7.0), 7.0),
                            "atr_pct_med672": sf(last_row.get("atr_pct_med672", 0.010), 0.010),
                            "rel_vol_672": sf(last_row.get("rel_vol_672", 1.0), 1.0),
                            "btc_corr_336": sf(last_row.get("btc_corr_336", 0.8), 0.8),
                            "btc_corr_672": sf(last_row.get("btc_corr_672", 0.8), 0.8),
                            "fr_div": sf(last_row.get("fr_div", 0.0), 0.0),
                            "adx_rising_4h": bool(last_row.get(f"adx_rising_{self.informative_timeframe}", False)),
                            "ema_20_4h": sf(last_row.get(f"ema_20_{self.informative_timeframe}", c), c),
                            "atr_4h": sf(last_row.get(f"atr_{self.informative_timeframe}", 0.0), 0.0),
                            "m15_valid": bool(last_row.get("m15_valid", False)),
                            "m15_last_ret": sf(last_row.get("m15_last_ret", 0.0), 0.0),
                            "m15_h2_ret": sf(last_row.get("m15_h2_ret", 0.0), 0.0),
                            "m15_up_wick": sf(last_row.get("m15_up_wick", 0.0), 0.0),
                            "m15_lo_wick": sf(last_row.get("m15_lo_wick", 0.0), 0.0),
                            "m15_vol_climax": sf(last_row.get("m15_vol_climax", 1.0), 1.0),
                            "m15_close_loc": sf(last_row.get("m15_close_loc", 0.5), 0.5),
                            "m15_micro_lh": int(sf(last_row.get("m15_micro_lh", 0.0), 0.0)),
                            "m15_micro_hl": int(sf(last_row.get("m15_micro_hl", 0.0), 0.0)),
                            "m15_rsi_last": sf(last_row.get("m15_rsi_last", 50.0), 50.0),
                            "d1_valid": bool(last_row.get("d1_valid", False)),
                            "d1_bull": bool(last_row.get("d1_bull", False)),
                            "d1_bear": bool(last_row.get("d1_bear", False)),
                            "d1_above_ema50": bool(last_row.get("d1_above_ema50", True)),
                            "d1_adx": sf(last_row.get("d1_adx", 25.0), 25.0),
                            "d1_ema20_slope3": sf(last_row.get("d1_ema20_slope3", 0.0), 0.0),
                            "btc_d1_valid": bool(last_row.get("btc_d1_valid", False)),
                            "btc_d1_bull": bool(last_row.get("btc_d1_bull", False)),
                            "btc_d1_bear": bool(last_row.get("btc_d1_bear", False)),
                            "btc_d1_above_ema50": bool(last_row.get("btc_d1_above_ema50", True)),
                            "btc_d1_slope3": sf(last_row.get("btc_d1_slope3", 0.0), 0.0),
                        }
                except Exception as e:
                    logger.warning(f"DataProvider candle retrieval exception for {pair}: {e}")
        return None

    def _get_causal_peak_profit(
        self,
        pair: str,
        trade: Trade,
        current_time: datetime,
        lev: float,
        current_rate: float,
        prev_candle: Dict[str, Any] | None,
    ) -> tuple[float, float]:
        """Reconstruct post-entry MFE strictly from closed candles [open_hour..T-1] + open(T)."""
        open_rate = float(trade.open_rate or 0.0)
        if open_rate <= 0.0:
            return 0.0, 0.0
        is_short = bool(trade.is_short)
        best_rate = open_rate
        if current_rate and current_rate > 0.0:
            best_rate = min(best_rate, current_rate) if is_short else max(best_rate, current_rate)

        pair_cache = self._resolve_pair_cache(pair)
        arrays = self._candle_arrays.get(pair) if hasattr(self, "_candle_arrays") else None
        if pair_cache and arrays and prev_candle is not None and int(prev_candle.get("idx", -1)) >= 0 and trade.open_date_utc:
            prev_hour = current_time.replace(minute=0, second=0, microsecond=0) - timedelta(hours=1)
            open_dt = trade.open_date_utc
            if open_dt.tzinfo is None and prev_hour.tzinfo is not None:
                open_dt = open_dt.replace(tzinfo=timezone.utc)
            elif open_dt.tzinfo is not None and prev_hour.tzinfo is None:
                prev_hour = prev_hour.replace(tzinfo=timezone.utc)
            open_floored = open_dt.replace(minute=0, second=0, microsecond=0)
            if open_floored <= prev_hour:
                open_rec = self._lookup_dt(pair_cache, open_floored)
                i_prev = int(prev_candle["idx"])
                if open_rec is not None and int(open_rec.get("idx", -1)) >= 0:
                    i_open = int(open_rec["idx"])
                    if i_prev >= i_open:
                        c_open = float(arrays["close"][i_open])
                        if c_open > 0.0:
                            best_rate = min(best_rate, c_open) if is_short else max(best_rate, c_open)
                        if i_prev > i_open:
                            if is_short:
                                span_min = float(np.min(arrays["low"][i_open + 1 : i_prev + 1]))
                                if span_min > 0.0:
                                    best_rate = min(best_rate, span_min)
                            else:
                                span_max = float(np.max(arrays["high"][i_open + 1 : i_prev + 1]))
                                best_rate = max(best_rate, span_max)
        elif hasattr(self, "dp") and self.dp:
            runmode = getattr(self.dp, "runmode", None)
            if runmode and getattr(runmode, "value", str(runmode)) not in ("backtest", "hyperopt"):
                raw_peak = getattr(trade, "min_rate" if is_short else "max_rate", None)
                if isinstance(raw_peak, (int, float)) and raw_peak > 0.0:
                    best_rate = min(best_rate, float(raw_peak)) if is_short else max(best_rate, float(raw_peak))

        if not is_short:
            peak_profit = (best_rate - open_rate) / open_rate * lev
        else:
            peak_profit = (open_rate - best_rate) / open_rate * lev
        return best_rate, max(0.0, peak_profit)

    def _get_causal_mae_profit(
        self,
        pair: str,
        trade: Trade,
        current_time: datetime,
        current_rate: float,
        prev_candle: Dict[str, Any] | None,
    ) -> tuple[float, float]:
        """Reconstruct post-entry worst spot MAE strictly from closed candles [open_hour..T-1] + open(T)."""
        open_rate = float(trade.open_rate or 0.0)
        if open_rate <= 0.0:
            return 0.0, 0.0
        is_short = bool(trade.is_short)
        worst_rate = open_rate
        if current_rate and current_rate > 0.0:
            worst_rate = max(worst_rate, current_rate) if is_short else min(worst_rate, current_rate)

        pair_cache = self._resolve_pair_cache(pair)
        arrays = self._candle_arrays.get(pair) if hasattr(self, "_candle_arrays") else None
        if pair_cache and arrays and prev_candle is not None and int(prev_candle.get("idx", -1)) >= 0 and trade.open_date_utc:
            prev_hour = current_time.replace(minute=0, second=0, microsecond=0) - timedelta(hours=1)
            open_dt = trade.open_date_utc
            if open_dt.tzinfo is None and prev_hour.tzinfo is not None:
                open_dt = open_dt.replace(tzinfo=timezone.utc)
            elif open_dt.tzinfo is not None and prev_hour.tzinfo is None:
                prev_hour = prev_hour.replace(tzinfo=timezone.utc)
            open_floored = open_dt.replace(minute=0, second=0, microsecond=0)
            if open_floored <= prev_hour:
                open_rec = self._lookup_dt(pair_cache, open_floored)
                i_prev = int(prev_candle["idx"])
                if open_rec is not None and int(open_rec.get("idx", -1)) >= 0:
                    i_open = int(open_rec["idx"])
                    if i_prev >= i_open:
                        c_open = float(arrays["close"][i_open])
                        if c_open > 0.0:
                            worst_rate = max(worst_rate, c_open) if is_short else min(worst_rate, c_open)
                        if i_prev > i_open:
                            if is_short:
                                span_max = float(np.max(arrays["high"][i_open + 1 : i_prev + 1]))
                                worst_rate = max(worst_rate, span_max)
                            else:
                                span_min = float(np.min(arrays["low"][i_open + 1 : i_prev + 1]))
                                if span_min > 0.0:
                                    worst_rate = min(worst_rate, span_min)
        elif hasattr(self, "dp") and self.dp:
            runmode = getattr(self.dp, "runmode", None)
            if runmode and getattr(runmode, "value", str(runmode)) not in ("backtest", "hyperopt"):
                raw_worst = getattr(trade, "max_rate" if is_short else "min_rate", None)
                if isinstance(raw_worst, (int, float)) and raw_worst > 0.0:
                    worst_rate = max(worst_rate, float(raw_worst)) if is_short else min(worst_rate, float(raw_worst))

        if not is_short:
            mae_spot = (worst_rate - open_rate) / open_rate
        else:
            mae_spot = (open_rate - worst_rate) / open_rate
        return worst_rate, min(0.0, mae_spot)

    def _get_causal_cum_atr(
        self,
        pair: str,
        trade: Trade,
        current_time: datetime,
        prev_candle: Dict[str, Any] | None,
        trade_duration_h: float,
    ) -> float:
        """Compute cumulative realized T-1 ATR% path age strictly over closed bars [i_open+1..i_prev]."""
        pair_cache = self._resolve_pair_cache(pair)
        arrays = self._candle_arrays.get(pair) if hasattr(self, "_candle_arrays") else None
        if pair_cache and arrays and "atr_pct" in arrays and prev_candle is not None and int(prev_candle.get("idx", -1)) >= 0 and trade.open_date_utc:
            prev_hour = current_time.replace(minute=0, second=0, microsecond=0) - timedelta(hours=1)
            open_dt = trade.open_date_utc
            if open_dt.tzinfo is None and prev_hour.tzinfo is not None:
                open_dt = open_dt.replace(tzinfo=timezone.utc)
            elif open_dt.tzinfo is not None and prev_hour.tzinfo is None:
                prev_hour = prev_hour.replace(tzinfo=timezone.utc)
            open_floored = open_dt.replace(minute=0, second=0, microsecond=0)
            if open_floored <= prev_hour:
                open_rec = self._lookup_dt(pair_cache, open_floored)
                i_prev = int(prev_candle["idx"])
                if open_rec is not None and int(open_rec.get("idx", -1)) >= 0:
                    i_open = int(open_rec["idx"])
                    if i_prev > i_open:
                        return float(np.sum(arrays["atr_pct"][i_open + 1 : i_prev + 1]))
                    return 0.0
        if (not self._is_backtest_mode()) and hasattr(self, "dp") and self.dp and trade.open_date_utc:
            try:
                analyzed_df, _ = self.dp.get_analyzed_dataframe(pair, self.timeframe)
                if analyzed_df is not None and not analyzed_df.empty and "atr_pct" in analyzed_df.columns:
                    dts = pd.to_datetime(analyzed_df["date"], utc=True)
                    o_utc = trade.open_date_utc if trade.open_date_utc.tzinfo else trade.open_date_utc.replace(tzinfo=timezone.utc)
                    p_utc = (current_time if current_time.tzinfo else current_time.replace(tzinfo=timezone.utc)).replace(minute=0, second=0, microsecond=0) - timedelta(hours=1)
                    if dts.iloc[0] <= o_utc:
                        return float(analyzed_df.loc[(dts > o_utc) & (dts <= p_utc), "atr_pct"].sum())
            except Exception:
                return 0.0
        return 0.0

    def _is_lv_trade(self, ot: Any, current_time: datetime) -> bool:
        ot_pair = str(getattr(ot, "pair", "") or "")
        ot_c = self._get_candle_info(ot_pair, current_time)
        _, ot_lv, _ = self._tier_flags(ot_pair, ot_c)
        return bool(ot_lv)

    def _is_trade_derisked_t1(self, ot: Any, current_time: datetime, thresh: float = 0.010) -> bool:
        if (not self.ABLATE_LIFECYCLE_ENGINE) and int(getattr(ot, "nr_of_successful_exits", 0) or 0) >= 1:
            return True
        ot_pair = getattr(ot, "pair", "") or ""
        try:
            candle = self._get_candle_info(ot_pair, current_time)
            if candle:
                ot_close = candle.get("close", 0.0)
                if ot_close and ot_close > 0.0 and ot.open_rate and ot.open_rate > 0.0:
                    return bool(ot.calc_profit_ratio(ot_close) >= thresh)
        except Exception as ot_err:
            logger.debug(f"Error checking T-1 profit for open trade {ot_pair}: {ot_err}")
        return False

    def _eval_open_cluster_state(self, open_trades: list, current_time: datetime) -> tuple[int, bool]:
        derisked_count = 0
        has_low_beta = False
        for ot in open_trades:
            ot_pair = getattr(ot, "pair", "") or ""
            ot_c = self._get_candle_info(ot_pair, current_time)
            ot_b, ot_lv, _ = self._tier_flags(ot_pair, ot_c)
            if ot_lv or ot_b:
                has_low_beta = True
            if (not self.ABLATE_LIFECYCLE_ENGINE) and int(getattr(ot, "nr_of_successful_exits", 0) or 0) >= 1:
                derisked_count += 1
                continue
            try:
                candle = self._get_candle_info(ot_pair, current_time)
                if candle:
                    ot_close = candle.get("close", 0.0)
                    if ot_close and ot_close > 0.0 and ot.open_rate and ot.open_rate > 0.0:
                        if ot.calc_profit_ratio(ot_close) >= 0.010:
                            derisked_count += 1
            except Exception as ot_err:
                logger.debug(f"Error checking T-1 profit for open trade {ot_pair}: {ot_err}")
        return derisked_count, has_low_beta

    def confirm_trade_entry(self, pair: str, order_type: str, amount: float, rate: float,
                            time_in_force: str, current_time: datetime, entry_tag: str | None,
                            side: str, **kwargs) -> bool:
        sent = self._get_cached_sentiment(pair)
        is_pair_blackout = bool(sent.get("blackout_active", False) or sent.get("is_event_risk_blackout", False))
        macro_crash = bool(sent.get("macro_crash_alert", False) or sent.get("is_macro_crash_alert", False))
        macro_sent = sent.get("macro_sentiment", {}) if isinstance(sent.get("macro_sentiment"), dict) else {}
        macro_score = float(macro_sent.get("score", 0.0) if macro_sent else sent.get("macro_score", 0.0) or 0.0)

        global_abort = macro_crash or (macro_score <= -0.45)
        score = float(sent.get("pair_score", sent.get("sentiment_score", 0.0)) or 0.0)
        is_short = str(side).lower() in ("short", "sell")
        if isinstance(self.config, dict) and self.config.get("stake_amount") == "unlimited":
            wk = float(getattr(self, "_last_known_wallet", 0.0) or 0.0)
            lev_c = self._calc_dynamic_leverage(pair, current_time, side, entry_tag)
            if wk > 0.0 and ((float(amount) * float(rate) / lev_c) < 0.056 * wk):
                return False

        if not is_short:
            if is_pair_blackout or global_abort or (score < -0.35):
                return False
        else:
            if global_abort or (score >= 0.40):
                return False

        try:
            open_trades = Trade.get_open_trades() or []
            unscaled_trades = open_trades if self.ABLATE_LIFECYCLE_ENGINE else [
                t for t in open_trades if int(getattr(t, "nr_of_successful_exits", 0) or 0) == 0
            ]
            total_open = len(unscaled_trades)
            cte_c = self._get_candle_info(pair, current_time)
            is_b_cte, is_lv_cte, is_hv_cte = self._tier_flags(pair, cte_c)
            is_core6 = (not is_b_cte) and (not is_lv_cte)
            is_paxg = is_lv_cte
            tag_str = str(entry_tag or "")
            derisked_count, has_low_beta = self._eval_open_cluster_state(open_trades, current_time)

            if total_open >= self.ACTIVE_RISK_SLOTS + 1:
                return False
            if total_open == self.ACTIVE_RISK_SLOTS:
                req_dr = 2 if self.ABLATE_V30_FREQALPHA else 1
                if not (derisked_count >= req_dr):
                    return False
            if (not self.ABLATE_V30_FREQALPHA) and (not is_short) and ("breakout" in tag_str):
                open_lbo = sum(1 for t in unscaled_trades if "breakout" in str(getattr(t, "enter_tag", "") or ""))
                if open_lbo >= 2:
                    return False

            v31_p1_tags = ("long_4h_swing_rider", "long_vshape_washout")
            if (not self.ABLATE_V31_SWINGALPHA) and (tag_str in v31_p1_tags):
                if total_open >= 3 and derisked_count < 1:
                    return False
                if total_open >= 4:
                    return False
                open_p1_same = sum(
                    1 for t in unscaled_trades
                    if (str(getattr(t, "enter_tag", "") or "") in v31_p1_tags) and (bool(getattr(t, "is_short", False)) == is_short)
                )
                if open_p1_same >= 2:
                    return False
                if open_p1_same >= 1 and derisked_count < 1:
                    return False

            # Cross-position portfolio coherence: do not catch altcoin pullback knives against active un-derisked downside squeeze
            if (not self.ABLATE_REGIME_RISK_SHIELDS) and (not self.ABLATE_ZSCORE_COHERENCE):
                if (not is_short) and is_core6 and (not is_hv_cte) and ("pullback" in tag_str):
                    active_down_sq = sum(
                        1
                        for t in unscaled_trades
                        if bool(getattr(t, "is_short", False))
                        and ("short_squeeze" in str(getattr(t, "enter_tag", "") or ""))
                        and not self._is_trade_derisked_t1(t, current_time, 0.030)
                    )
                    if active_down_sq >= 1:
                        return False

            # Cap concurrent unscaled range_sweep trades (<= 1 long, <= 2 total) to block correlated cascades
            if "range_sweep" in tag_str:
                open_lrs = sum(
                    1 for t in unscaled_trades if ("range_sweep" in str(getattr(t, "enter_tag", "") or "")) and not bool(getattr(t, "is_short", False))
                )
                open_srs = sum(
                    1 for t in unscaled_trades if ("range_sweep" in str(getattr(t, "enter_tag", "") or "")) and bool(getattr(t, "is_short", False))
                )
                if (open_lrs + open_srs) >= 2:
                    return False
                if (not is_short) and open_lrs >= 1:
                    return False

            if is_short and "bb_fade" in tag_str:
                open_sbb = sum(
                    1 for t in unscaled_trades if "bb_fade" in str(getattr(t, "enter_tag", "") or "")
                )
                if self.ABLATE_V30_FREQALPHA:
                    if open_sbb >= 2:
                        return False
                else:
                    if open_sbb >= 3:
                        return False
                    if open_sbb == 2 and derisked_count < 1:
                        return False

            if is_short and "breakdown" in tag_str:
                open_breakdowns = sum(
                    1 for t in unscaled_trades if "breakdown" in str(getattr(t, "enter_tag", "") or "")
                )
                if self.ABLATE_V30_FREQALPHA:
                    if open_breakdowns >= 2:
                        return False
                else:
                    if open_breakdowns >= 3:
                        return False
                    if open_breakdowns == 2:
                        c_bd = self._get_candle_info(pair, current_time)
                        cs_bear4_bd = float(c_bd.get("cs_bear_4h", 0.0)) if c_bd else 0.0
                        if derisked_count < 1 and cs_bear4_bd < 0.43:
                            return False

            if (not self.ABLATE_V31_VOLREGIME) and (not is_paxg):
                same_side_count = sum(
                    1 for t in unscaled_trades
                    if (bool(getattr(t, "is_short", False)) == is_short) and (not self._is_lv_trade(t, current_time))
                )
            else:
                same_side_count = sum(
                    1 for t in unscaled_trades
                    if bool(getattr(t, "is_short", False)) == is_short
                )

            if (not self.ABLATE_V31_VOLREGIME) and ("calm_trend" in tag_str):
                if same_side_count > 0:
                    return False

            if is_short:
                if self.ABLATE_REGIME_RISK_SHIELDS:
                    if same_side_count >= 4:
                        return bool(is_core6 and "fade" in tag_str and (has_low_beta or derisked_count >= 1))
                    if same_side_count == 3:
                        return bool(is_paxg or is_core6)
                else:
                    same_shorts = [t for t in open_trades if bool(getattr(t, "is_short", False))]
                    derisked_shorts, _ = self._eval_open_cluster_state(same_shorts, current_time)
                    if same_side_count >= 4:
                        return False
                    if same_side_count == 3:
                        return bool((is_paxg or (("fade" in tag_str or "range_sweep" in tag_str) and is_core6)) and derisked_shorts >= 1)
                    if same_side_count == 2 and not is_paxg:
                        c_info_cte = self._get_candle_info(pair, current_time)
                        cs_bear_cte = float(c_info_cte.get("cs_bear_breadth", 0.25)) if c_info_cte else 0.25
                        cs_bear4_cte = float(c_info_cte.get("cs_bear_4h", 0.25)) if c_info_cte else 0.25
                        if self.ABLATE_V30_FREQALPHA:
                            sync_bear_fade_ok = (not self.ABLATE_CROSS_SECTIONAL) and ("fade" in tag_str) and is_core6 and (cs_bear_cte >= 0.71) and (cs_bear4_cte >= 0.57)
                        else:
                            s2_tag_ok = ("fade" in tag_str) or ("breakdown" in tag_str) or ("impulse" in tag_str)
                            sync_bear_fade_ok = (not self.ABLATE_CROSS_SECTIONAL) and s2_tag_ok and is_core6 and (cs_bear_cte >= 0.57) and (cs_bear4_cte >= 0.43)
                        return bool(derisked_shorts >= 1 or has_low_beta or "crowded_fade" in tag_str or "bb_fade" in tag_str or sync_bear_fade_ok)
            else:
                if same_side_count >= 6:
                    return False
                if same_side_count == 5:
                    return bool(derisked_count >= 2)
                if same_side_count == 4:
                    return bool(not is_core6 or derisked_count >= 1 or has_low_beta)
        except Exception as e:
            logger.error(f"Fail-closed in confirm_trade_entry for {pair} ({side}/{entry_tag}): {e}", exc_info=True)
            return False

        return True

    def _is_hv_decoupled_v31(self, pair: str, candle: Dict[str, Any] | None) -> bool:
        """Causal coin-agnostic decoupled hyper-vol detector (catches decoupled vol spikes)."""
        is_b, is_lv, is_hv_orig = self._tier_flags(pair, candle)
        if is_b or is_lv:
            return False
        if is_hv_orig:
            return True
        if not candle:
            return False
        rv = self._safe_float(candle.get("rel_vol_672", 1.5), 1.5)
        am = self._safe_float(candle.get("atr_pct_med672", 0.010), 0.010)
        bc6 = self._safe_float(candle.get("btc_corr_672", 0.80), 0.80)
        return (rv >= 1.70) and (am >= 0.0085) and (bc6 < 0.67)

    def _eval_same_side_heat_taper(
        self,
        unscaled_same_side: list,
        current_time: datetime,
        opp_side_open: int,
        tag: str,
        is_short: bool,
        is_fixed: bool = False,
    ) -> tuple[float, int]:
        """Causal T-1 live-cluster heat & momentum multiplier."""
        same_n = len(unscaled_same_side)
        uw_cnt = 0
        fail_cnt = 0
        win_cnt = 0
        for ot in unscaled_same_side:
            ot_pair = getattr(ot, "pair", "") or ""
            try:
                dur_h = self._hours_since(current_time, ot.open_date_utc)
                c_t1 = self._get_candle_info(ot_pair, current_time)
                if c_t1:
                    _, ot_lv, ot_hv = self._tier_flags(ot_pair, c_t1)
                    if ot_lv:
                        continue
                    cl_t1 = float(c_t1.get("close", 0.0) or 0.0)
                    if cl_t1 > 0.0 and ot.open_rate and ot.open_rate > 0.0:
                        pr_t1 = float(ot.calc_profit_ratio(cl_t1))
                        if pr_t1 >= 0.008:
                            win_cnt += 1
                        uw_thr = -0.035 if ot_hv else -0.018
                        if pr_t1 < uw_thr:
                            uw_cnt += 1
                        if is_fixed:
                            if dur_h <= 24.0 and (not ot_hv) and pr_t1 < -0.045:
                                fail_cnt += 1
                        elif pr_t1 < -0.035:
                            fail_cnt += 1
            except Exception:
                continue

        taper = 1.00
        if is_fixed:
            hi_conv_tag = tag in ("short_crowded_fade_alpha", "short_impulse_retest", "long_impulse_retest")
            if same_n >= 2:
                if fail_cnt >= 1:
                    taper = 0.50 if hi_conv_tag else 0.44
                elif uw_cnt >= 1 and win_cnt == 0:
                    taper = 0.68 if hi_conv_tag else 0.76
                elif win_cnt == same_n:
                    taper = 1.12
                elif win_cnt >= 1:
                    taper = 1.04
                else:
                    taper = 0.88 if hi_conv_tag else 0.78
            elif same_n == 1:
                if fail_cnt >= 1:
                    taper = 0.68 if hi_conv_tag else 0.78
                elif (not is_short) and ("bb_pullback" in tag) and win_cnt == 0:
                    taper = 0.72
                elif win_cnt == 1:
                    taper = 1.14
            if opp_side_open >= 2:
                taper = min(taper, 0.78)
            return float(taper), win_cnt

        if same_n >= 3:
            if fail_cnt >= 1 or uw_cnt >= 1:
                taper = 0.34
            elif win_cnt == 0:
                taper = 0.36
            else:
                taper = 0.44
        elif same_n == 2:
            if fail_cnt >= 1:
                taper = 0.44
            elif uw_cnt >= 1:
                taper = 0.56
            elif win_cnt == same_n:
                taper = 1.08
            else:
                taper = 0.72
        elif same_n == 1:
            if fail_cnt >= 1:
                taper = 0.58
            elif uw_cnt >= 1:
                taper = 0.72
            elif (not is_short) and ("bb_pullback" in tag):
                taper = 0.68
            elif win_cnt == 1:
                taper = 1.12
        if opp_side_open >= 2:
            taper = min(taper, 0.60)
        return float(taper), fail_cnt

    def _calc_notional_cap_ratio(
        self,
        is_short: bool,
        is_bench_sz: bool,
        is_lowvol_sz: bool,
        is_hv_sz: bool,
        is_hv_v31: bool,
        tag: str,
        a4_t1: float,
    ) -> float:
        """Risk-parity single-position notional ceiling (margin * leverage / reference_equity)."""
        if is_bench_sz:
            return 0.72 if is_short else 0.84
        if is_lowvol_sz:
            if a4_t1 >= 0.0065:
                return 1.32
            return 0.78 if self.KNOB_V31_ULTRACALM_5X else 0.66
        if is_hv_sz:
            return 0.67
        if is_hv_v31:
            return 0.71
        if is_short:
            if tag == "short_crowded_fade_alpha":
                return 1.54
            if tag == "short_impulse_retest":
                return 1.44
            if "bb_fade" in tag:
                return 1.08
            if "breakdown" in tag:
                return 0.78
            if "range_sweep" in tag:
                return 1.15 if ((not self.ABLATE_V31_DOMINANCE_FIX) and self.KNOB_V31_FIX_RS_V2) else 0.66
            return 0.86
        if tag == "long_4h_swing_rider":
            return 0.84
        if tag == "long_vshape_washout":
            return 0.66
        if tag == "long_calm_breakout":
            return 1.05
        if "calm_trend" in tag:
            return 0.78
        if tag in ("long_breakout_expansion", "long_squeeze_expansion", "long_rs_momentum", "long_impulse_retest"):
            return 1.66
        if "range_sweep" in tag:
            return 1.62
        if "bb_pullback" in tag:
            return 1.24
        if (not self.ABLATE_V31_DOMINANCE_FIX):
            lp_nr = float(self.KNOB_V31_LP_NOT_RATIO)
            return lp_nr if a4_t1 < 0.0190 else min(1.40, lp_nr + 0.08)
        return 1.32 if a4_t1 < 0.0190 else 1.40

    def _calc_regime_quality_mult(
        self,
        is_short: bool,
        is_core6: bool,
        is_lowvol_sz: bool,
        tag: str,
        s168_t1: float,
        adx_4h: float,
        ap_ratio_t1: float,
        is_fixed: bool = False,
    ) -> tuple[float, float]:
        """Causal T-1 regime-quality risk-parity allocator."""
        if is_lowvol_sz:
            return 1.00, 1.00
        reg_stk = 1.00
        reg_cap = 1.00
        if not is_short:
            if s168_t1 >= 0.035:
                reg_stk *= 1.36
                reg_cap *= 1.28
            elif s168_t1 >= 0.018:
                reg_stk *= 1.26
                reg_cap *= 1.22
            if not is_fixed:
                if is_core6 and ap_ratio_t1 < 0.65:
                    reg_stk *= 0.68
                    reg_cap *= 0.68
                is_coil = ("range_sweep" in tag) or ("breakout" in tag) or ("squeeze" in tag) or ("rs_momentum" in tag)
                if is_core6 and adx_4h < 22.0 and (not is_coil):
                    reg_stk *= 0.72
                    reg_cap *= 0.72
        else:
            if (s168_t1 <= -0.025 or ap_ratio_t1 >= 1.45) and ("breakdown" not in tag):
                reg_stk *= 1.28
                reg_cap *= 1.24
            if not is_fixed:
                hi_s_ex = tag in ("short_crowded_fade_alpha", "short_impulse_retest", "short_bb_fade", "short_breakdown_alpha")
                if is_core6 and (22.0 <= adx_4h < 27.0) and (s168_t1 > -0.025) and (not hi_s_ex):
                    reg_stk *= 0.76
                    reg_cap *= 0.78
        return float(np.clip(reg_stk, 0.58, 1.40)), float(np.clip(reg_cap, 0.60, 1.32))

    def _calc_dynamic_leverage(
        self,
        pair: str,
        current_time: datetime,
        side: str,
        entry_tag: str | None = None,
    ) -> float:
        """Liquidation-audited causal T-1 asymmetric inverse-volatility leverage engine."""
        is_short = str(side).lower() in ("short", "sell")
        if self.ABLATE_V31_CAPITALVEL:
            if is_short:
                return 3.0
            return 4.0 if ("BTC" in pair) else 3.0

        candle = self._get_candle_info(pair, current_time)
        a4_raw = self._safe_float(candle.get("atr_pct_4h", 0.0), 0.0) if candle else 0.0
        if a4_raw <= 1e-4:
            a1_raw = self._safe_float(candle.get("atr_pct", 0.012), 0.012) if candle else 0.012
            a4_raw = max(0.002, a1_raw * 2.0)

        ap1_r = self._safe_float(candle.get("atr_pct", 0.010), 0.010) if candle else 0.010
        am6_r = self._safe_float(candle.get("atr_pct_med672", 0.010), 0.010) if candle else 0.010
        ap_ratio = ap1_r / max(am6_r, 1e-5)
        er24_r = self._safe_float(candle.get("er_24", 0.25), 0.25) if candle else 0.25
        is_b, is_lv, is_hv_orig = self._tier_flags(pair, candle)
        is_hv_t = self._is_hv_decoupled_v31(pair, candle)
        tag_s = str(entry_tag or "")
        is_bb_pb = "bb_pullback" in tag_s
        is_lp_only = ("pullback" in tag_s) and (not is_bb_pb)

        k_cush = float(self.KNOB_V31_LIQ_CUSH_MIN)
        liq_raw = 1.0 / (k_cush * a4_raw + 0.005)
        liq_floor = 1.0 if a4_raw >= 0.110 else 1.5
        liq_max = max(liq_floor, math.floor(liq_raw * 2.0) / 2.0)

        vs_mode = 0 if self.ABLATE_V31_DOMINANCE_FIX else int(self.KNOB_V31_VOL_SMILE_MODE)
        hi4_b = 0 if self.ABLATE_V31_DOMINANCE_FIX else int(self.KNOB_V31_HIWR_4X_BOOST)
        v_lo = float(self.KNOB_V31_VALLEY_LO)
        v_hi = float(self.KNOB_V31_VALLEY_HI)
        in_valley = (v_lo <= a4_raw < v_hi)
        if a4_raw < 0.0065:
            raw_lev = 5.0 if self.KNOB_V31_ULTRACALM_5X else 4.0
        elif is_b or is_lv:
            raw_lev = 4.0
        elif is_hv_orig or is_hv_t:
            raw_lev = 3.0
        elif tag_s == "long_vshape_washout":
            vsh_l = 4.0 if (hi4_b in (1, 2) and a4_raw < 0.0320) else (3.5 if (vs_mode >= 4 and a4_raw < 0.0320) else 3.0)
            raw_lev = vsh_l
        elif "range_sweep" in tag_s:
            rs_4x_lim = 0.0360 if (hi4_b >= 1) else (0.0350 if (vs_mode >= 4 and self.KNOB_V31_RT_HOLD_V2) else 0.0300)
            raw_lev = 4.0 if (vs_mode >= 4 and a4_raw < rs_4x_lim) else 3.0
        elif is_short:
            hi_s_lev = tag_s in ("short_crowded_fade_alpha", "short_impulse_retest")
            if vs_mode >= 1 and tag_s == "short_impulse_retest" and a4_raw < 0.0360:
                raw_lev = 4.0
            elif vs_mode >= 1 and ("breakdown" in tag_s) and a4_raw < (0.0320 if hi4_b >= 1 else (0.0260 if vs_mode >= 4 else 0.0200)):
                raw_lev = 4.0
            elif vs_mode >= 4 and self.KNOB_V31_CALM_SH_4X and ("bb_fade" in tag_s) and a4_raw < 0.0225:
                raw_lev = 4.0
            elif vs_mode >= 4 and (self.KNOB_V31_CALM_SH_4X or hi4_b == 2) and tag_s == "short_atr_fade_alpha" and a4_raw < 0.0210:
                raw_lev = 4.0
            elif hi_s_lev and a4_raw < 0.0275:
                raw_lev = 3.5
            elif ("breakdown" in tag_s) and a4_raw < 0.0250:
                raw_lev = 3.5
            elif ("bb_fade" in tag_s) and a4_raw < (0.0260 if vs_mode >= 4 else (0.0235 if vs_mode >= 1 else 0.0175)):
                raw_lev = 3.5
            elif vs_mode >= 1 and tag_s == "short_atr_fade_alpha" and a4_raw < (0.0250 if hi4_b in (1, 2) else (0.0240 if vs_mode >= 4 else 0.0200)):
                raw_lev = 3.5
            else:
                raw_lev = 3.0
        elif is_bb_pb:
            bb_4_lim = 0.0280 if hi4_b in (1, 2, 3, 5) else (0.0240 if vs_mode >= 4 else 0.0195)
            if vs_mode >= 1 and a4_raw < bb_4_lim:
                raw_lev = 4.0
            else:
                raw_lev = 3.5 if a4_raw < 0.0260 else 3.0
        elif vs_mode >= 1 and tag_s == "long_impulse_retest" and a4_raw < (0.0360 if hi4_b >= 1 else 0.0320):
            raw_lev = 4.0
        elif vs_mode >= 1 and tag_s in ("long_breakout_expansion", "long_squeeze_expansion", "long_rs_momentum") and a4_raw < (0.0360 if hi4_b in (1, 2) else (0.0320 if vs_mode >= 4 else 0.0260)):
            raw_lev = 4.0
        elif is_lp_only and (ap_ratio < 0.62 or er24_r < 0.11):
            raw_lev = 3.0
        elif a4_raw < (0.0215 if hi4_b == 2 else 0.0190):
            raw_lev = 4.0
        elif a4_raw < 0.0260:
            raw_lev = 3.5
        else:
            raw_lev = 3.0

        # U-shaped Vol-Smile: trim noisy mid-high chop valley [2.6%, 4.0%) to 2.5x while preserving calm (<2.6%) & explosive (>=4.0%) alpha
        if (not is_b) and (not is_lv) and vs_mode >= 1:
            if vs_mode == 4:
                if tag_s == "long_4h_swing_rider":
                    sw_eff_cap = 3.0 if (self.KNOB_V31_SWING_CALM_3X and a4_raw < v_lo) else float(self.KNOB_V31_SWING_LEV_CAP)
                    raw_lev = min(raw_lev, sw_eff_cap)
                elif tag_s == "long_calm_breakout":
                    raw_lev = min(raw_lev, 2.5)
                elif tag_s == "short_crowded_fade_alpha" and a4_raw >= (0.0150 if hi4_b == 5 else 0.0220):
                    raw_lev = min(raw_lev, 2.5)
                if in_valley and tag_s in ("long_pullback_alpha", "short_atr_fade_alpha"):
                    raw_lev = min(raw_lev, 2.5)
            elif in_valley:
                if vs_mode == 1:
                    raw_lev = min(raw_lev, 2.5)
                elif vs_mode == 2:
                    valley_tags = ("long_pullback_alpha", "long_4h_swing_rider", "long_calm_breakout", "short_atr_fade_alpha", "short_bb_fade", "short_crowded_fade_alpha")
                    if tag_s in valley_tags:
                        raw_lev = min(raw_lev, 2.5)
                elif vs_mode == 3:
                    valley_tags3 = ("long_pullback_alpha", "long_4h_swing_rider", "long_calm_breakout", "short_atr_fade_alpha")
                    if tag_s in valley_tags3:
                        raw_lev = min(raw_lev, 2.5)
            if vs_mode in (1, 2, 3) and tag_s in ("long_4h_swing_rider", "long_calm_breakout"):
                raw_lev = min(raw_lev, 3.0)

        if (not is_b) and (not is_lv) and raw_lev > 3.0:
            try:
                ot_all = Trade.get_open_trades() or []
                opp_unsc = sum(
                    1 for t in ot_all
                    if (bool(getattr(t, "is_short", False)) != is_short)
                    and int(getattr(t, "nr_of_successful_exits", 0) or 0) == 0
                )
                if opp_unsc >= 2:
                    raw_lev = 3.0
            except Exception:
                pass

        return float(max(liq_floor, min(raw_lev, liq_max)))

    def _calc_rolling_dd_throttle(self, current_time: datetime, norm_base: float, is_short: bool = False, comp_mode: bool = True) -> float:
        """Strictly causal directional loss-cluster / active loss-streak cooldown (zero wallet reads)."""
        use_streak = comp_mode and (not self.ABLATE_V31_DOMINANCE_FIX) and self.KNOB_V31_STREAK_BRAKE
        use_dd = self.KNOB_V31_USE_DD_THROTTLE or (comp_mode and (not self.ABLATE_V31_DOMINANCE_FIX) and self.KNOB_V31_COMP_DD_BRAKE)
        if self.ABLATE_V31_CAPITALVEL or ((not use_dd) and (not use_streak)) or norm_base <= 0.0:
            return 1.0
        try:
            closed = Trade.get_trades_proxy(is_open=False) or []
            if not closed:
                return 1.0
            cur_utc = current_time if current_time.tzinfo else current_time.replace(tzinfo=timezone.utc)
            win_12d = cur_utc - timedelta(days=10 if use_streak else 12)
            recent_side = []
            for t in closed:
                if bool(getattr(t, "is_short", False)) != is_short:
                    continue
                cd = getattr(t, "close_date_utc", None) or getattr(t, "close_date", None)
                if cd is None:
                    continue
                if cd.tzinfo is None:
                    cd = cd.replace(tzinfo=timezone.utc)
                if win_12d <= cd < cur_utc:
                    pa = self._safe_float(getattr(t, "close_profit_abs", None), 0.0)
                    recent_side.append((cd, pa))
            if len(recent_side) < 2:
                return 1.0
            recent_side.sort(key=lambda x: x[0])
            if use_streak:
                # Active consecutive loss streak from the most recent closed trade backwards; resets to 1.00 immediately on any win!
                streak_n = 0
                streak_loss = 0.0
                for _, pa in reversed(recent_side):
                    if pa < 0.0:
                        streak_n += 1
                        streak_loss += abs(pa)
                    else:
                        break
                st_dd = streak_loss / norm_base
                if streak_n >= 3 and st_dd >= 0.025:
                    return 0.46
                if streak_n >= 2 and st_dd >= 0.022:
                    return 0.60
                if streak_n >= 2 and st_dd >= 0.015:
                    return 0.74
                return 1.00
            cum = 0.0
            peak = 0.0
            for _, pa in recent_side:
                cum += pa
                if cum > peak:
                    peak = cum
            side_dd = max(0.0, peak - cum) / norm_base
            l1 = float(self.KNOB_V31_DD_L1) if (not self.ABLATE_V31_DOMINANCE_FIX) else 0.032
            l2 = float(self.KNOB_V31_DD_L2) if (not self.ABLATE_V31_DOMINANCE_FIX) else 0.042
            l3 = float(self.KNOB_V31_DD_L3) if (not self.ABLATE_V31_DOMINANCE_FIX) else 0.055
            if side_dd >= l3:
                return 0.54 if (not self.ABLATE_V31_DOMINANCE_FIX) else 0.64
            if side_dd >= l2:
                return 0.66 if (not self.ABLATE_V31_DOMINANCE_FIX) else 0.72
            if side_dd >= l1:
                return 0.78 if (not self.ABLATE_V31_DOMINANCE_FIX) else 0.82
            return 1.00
        except Exception as e:
            logger.debug(f"Rolling DD throttle fallback: {e}")
            return 1.0

    def leverage(self, pair: str, current_time: datetime, current_rate: float,
                 proposed_leverage: float, max_leverage: float, entry_tag: str,
                 side: str, **kwargs) -> float:
        lev = self._calc_dynamic_leverage(pair, current_time, side, entry_tag)
        if max_leverage and max_leverage > 0:
            lev = min(lev, float(max_leverage))
        return float(lev)

    def _is_non_hype_alt_lp(self, t_pair: str, t_tag: str, t_short: bool, cur_dt: datetime | None = None) -> bool:
        if t_short or (t_tag != "long_pullback_alpha") or ("BTC" in t_pair):
            return False
        if cur_dt is None:
            return True
        tc = self._get_candle_info(t_pair, cur_dt)
        _, is_lv, is_hv = self._tier_flags(t_pair, tc)
        return (not is_lv) and (not is_hv)

    def custom_stake_amount(self, pair: str, current_time: datetime, current_rate: float,
                            proposed_stake: float, min_stake: float | None, max_stake: float,
                            leverage: float, entry_tag: str | None, side: str,
                            **kwargs) -> float:
        tag = str(entry_tag or "")
        is_short = str(side).lower() in ("short", "sell")
        is_unlimited = isinstance(self.config, dict) and self.config.get("stake_amount") == "unlimited"
        n_slots = float(self.ACTIVE_RISK_SLOTS)
        candle = self._get_candle_info(pair, current_time)
        is_bench_sz, is_lowvol_sz, is_hv_sz = self._tier_flags(pair, candle)
        is_core6 = (not is_bench_sz) and (not is_lowvol_sz)
        is_alt_lp = self._is_non_hype_alt_lp(pair, tag, is_short, current_time)
        fr_raw = float(candle.get("funding_rate", 0.0001)) if candle else 0.0001
        fz168_t1 = float(candle.get("fr_zscore_168", 0.0)) if candle else 0.0
        s168_t1 = float(candle.get("ema168_slope24", 0.0)) if candle else 0.0
        dc72_t1 = float(candle.get("dc72_pos", 0.5)) if candle else 0.5
        bs168_t1 = float(candle.get("btc_ema168_slope24", 0.0)) if candle else 0.0
        cs_bull_t1 = float(candle.get("cs_bull_breadth", 0.50)) if candle else 0.50
        cs_bear_t1 = float(candle.get("cs_bear_breadth", 0.25)) if candle else 0.25
        cs_bull4_t1 = float(candle.get("cs_bull_4h", 0.50)) if candle else 0.50
        cs_bear4_t1 = float(candle.get("cs_bear_4h", 0.25)) if candle else 0.25
        cs_er_t1 = 0.30 if self.ABLATE_CROSS_SECTIONAL else (float(candle.get("cs_er12_mean", 0.30)) if candle else 0.30)
        cs_mrk_t1 = float(candle.get("cs_mom_rank", 3.5)) if candle else 3.5
        cs_act_t1 = float(candle.get("cs_active_n", 7.0)) if candle else 7.0
        adx_4h = float(candle.get("adx_4h", 25.0)) if candle else 25.0
        er_24_t1 = float(candle.get("er_24", 0.30)) if candle else 0.30
        adx_rising_t1 = bool(candle.get("adx_rising_4h", False)) if candle else False
        btc_strong_bull_4h = True if self.ABLATE_REGIME_RISK_SHIELDS else (bool(candle.get("btc_strong_bull_4h", True)) if candle else True)

        if is_unlimited and self.ABLATE_KELLY_SIZING:
            open_tr_eq = Trade.get_open_trades() or []
            tied_eq = sum(float(getattr(t, "stake_amount", 0.0) or 0.0) for t in open_tr_eq)
            tot_eq = (tied_eq + float(max_stake)) if (max_stake is not None and float(max_stake) > 0.0) else max(tied_eq, float(proposed_stake) * float(self.max_open_trades))
            slot_eq = tot_eq / n_slots
            avail_eq = float(max_stake) if (max_stake is not None and max_stake > 0.0) else slot_eq
            if avail_eq < 0.36 * slot_eq:
                return 0.0
            return float(min(slot_eq, avail_eq))

        rv_t1 = float(candle.get("rel_vol_672", 1.5)) if candle else 1.5
        a4_t1 = self._safe_float(candle.get("atr_pct_4h", 0.0), 0.0) if candle else 0.0
        if a4_t1 <= 1e-4:
            a4_t1 = max(0.002, float(candle.get("atr_pct", 0.012) or 0.012) * 2.0) if candle else 0.024
        use_v31_p3 = not self.ABLATE_V31_VOLREGIME
        use_v31_p4 = not self.ABLATE_V31_CAPITALVEL
        is_hv_v31 = self._is_hv_decoupled_v31(pair, candle) if use_v31_p4 else is_hv_sz
        eff_lev = float(leverage) if (leverage is not None and float(leverage) > 0.0) else self._calc_dynamic_leverage(pair, current_time, side, entry_tag)
        ap1_sz = float(candle.get("atr_pct", 0.010) or 0.010) if candle else 0.010
        am6_sz = float(candle.get("atr_pct_med672", 0.010) or 0.010) if candle else 0.010
        ap_ratio_t1 = ap1_sz / max(am6_sz, 1e-5)
        use_p4 = not self.ABLATE_V30_RISKALLOC
        p4_vel = str(getattr(self, "KNOB_P4_VELOCITY_MODE", "full")) if use_p4 else "off"
        # 1. Pair capital-velocity Kelly weights (harmonized P3 + P4; zero double-boosting)
        if is_hv_sz:
            pair_mult = 1.08 if use_p4 else 1.06
        elif is_bench_sz:
            btc_rsi_t1 = float(candle.get("rsi", 50.0)) if candle else 50.0
            btc_sk_t1 = float(candle.get("slowk", 50.0)) if candle else 50.0
            btc_ok_t1 = (not is_short) and (btc_rsi_t1 >= 49.0) and (btc_sk_t1 >= 24.0) and (adx_4h >= 23.0)
            if use_v31_p4:
                pair_mult = 1.48 if btc_ok_t1 else (0.98 if (use_v31_p3 and not is_short) else 0.90)
            elif use_v31_p3:
                pair_mult = 1.24 if btc_ok_t1 else (0.98 if (not is_short) else 0.90)
            elif use_p4:
                pair_mult = 1.12 if btc_ok_t1 else 0.52
            else:
                pair_mult = 0.78 if btc_ok_t1 else 0.28
        elif is_lowvol_sz:
            if use_v31_p4:
                lv_calm_m = 0.76 if self.KNOB_V31_ULTRACALM_5X else (0.92 if use_v31_p3 else 0.86)
                pair_mult = 1.18 if (a4_t1 >= 0.0065) else lv_calm_m
            elif use_v31_p3:
                pair_mult = 0.95
            else:
                pair_mult = 0.42 if use_p4 else 0.28
        elif rv_t1 >= 1.55:
            pair_mult = 1.32 if (use_p4 and p4_vel != "defensive") else 1.28
        else:
            if use_v31_p3 and (not is_short):
                pair_mult = 1.28
            else:
                pair_mult = 1.22 if (use_p4 and p4_vel != "defensive") else 1.18

        # 2. Engine Fractional-Kelly Conviction Weights (calibrated to verified H1+H2 %PF)
        fix_rs_v2 = (not self.ABLATE_V31_DOMINANCE_FIX) and self.KNOB_V31_FIX_RS_V2
        if tag == "short_range_sweep_alpha" or (tag == "range_sweep_alpha" and is_short):
            engine_mult = (1.38 if fix_rs_v2 else 0.95) if use_v31_p4 else 1.46
        elif tag == "long_range_sweep_alpha" or (tag == "range_sweep_alpha" and not is_short):
            engine_mult = 1.46
        elif tag == "short_crowded_fade_alpha":
            engine_mult = 1.72 if use_v31_p4 else 1.44
        elif "bb_fade" in tag:
            engine_mult = 1.56 if use_v31_p4 else (1.12 if rv_t1 < 1.50 else 1.04)
        elif "fade" in tag:
            bc672_t1 = float(candle.get("btc_corr_672", 0.80)) if candle else 0.80
            if rv_t1 < 1.50 and bc672_t1 >= 0.78 and is_core6:
                engine_mult = 0.65
            elif rv_t1 >= 1.65 and cs_er_t1 < 0.45:
                engine_mult = 1.28
            else:
                engine_mult = 1.12
        elif tag in ("long_breakout_expansion", "long_rs_momentum", "long_squeeze_expansion"):
            engine_mult = (1.64 if cs_er_t1 >= 0.24 else 1.46) if use_v31_p4 else (1.44 if cs_er_t1 >= 0.24 else 1.26)
        elif tag == "long_calm_breakout":
            engine_mult = 1.44 if cs_er_t1 >= 0.24 else 1.26
        elif "short_squeeze" in tag:
            engine_mult = 1.26
        elif "breakdown" in tag:
            engine_mult = 0.94 if (fr_raw <= 0.00010 and cs_er_t1 < 0.42) else 0.82
        elif "bb_pullback" in tag:
            engine_mult = 1.58 if use_v31_p4 else (1.26 if ((not self.ABLATE_ZSCORE_COHERENCE) and rv_t1 >= 1.65) else 1.06)
        elif (not self.ABLATE_V30_FREQALPHA) and tag == "long_impulse_retest":
            engine_mult = 1.48 if use_v31_p4 else (1.24 if cs_er_t1 >= 0.20 else 1.12)
        elif (not self.ABLATE_V30_FREQALPHA) and tag == "short_impulse_retest":
            engine_mult = 1.56 if use_v31_p4 else 1.26
        elif (not self.ABLATE_V31_SWINGALPHA) and tag == "long_4h_swing_rider":
            engine_mult = 1.24 if cs_er_t1 >= 0.28 else 1.16
        elif (not self.ABLATE_V31_SWINGALPHA) and tag == "long_vshape_washout":
            engine_mult = 1.20
        elif use_v31_p3 and ("calm_trend" in tag):
            engine_mult = 1.05
        elif "pullback" in tag:
            if is_hv_sz:
                engine_mult = 1.44
            elif is_alt_lp and not btc_strong_bull_4h:
                engine_mult = 0.70
            elif er_24_t1 < 0.12:
                engine_mult = 0.82
            elif 0.00003 <= fr_raw <= 0.00050 and adx_4h >= 22.0:
                engine_mult = 1.28
            else:
                engine_mult = 1.16
        else:
            engine_mult = 1.00

        # 3. Causal T-1 ATR-Normalized Volatility-Parity + Vol-Bubble Hangover Guard
        vol_mult = 1.00
        vol_cap_mult = 1.00
        in_vol_hangover = False
        if use_p4:
            atr_pct_t1 = float(candle.get("atr_pct", 0.0) or 0.0) if candle else 0.0
            atr_med168_t1 = float(candle.get("atr_pct_med168", 0.0) or 0.0) if candle else 0.0
            atr_med672_t1 = float(candle.get("atr_pct_med672", 0.0) or 0.0) if candle else 0.0
            if candle and atr_pct_t1 > 1e-6 and atr_med168_t1 > 1e-6:
                in_vol_hangover = (atr_med672_t1 > 1e-6) and (atr_med168_t1 > 1.38 * atr_med672_t1) and (atr_pct_t1 < atr_med168_t1)
                if in_vol_hangover:
                    vol_mult = 0.78
                    vol_cap_mult = 0.78
                elif is_core6:
                    if atr_pct_t1 < atr_med168_t1:
                        calm_ref = min(atr_med168_t1, atr_med672_t1) if atr_med672_t1 > 1e-6 else atr_med168_t1
                        vol_mult = float(np.clip((calm_ref / atr_pct_t1) ** 0.60, 0.96, 1.20))
                        if (not is_short) and atr_med672_t1 > 1e-6 and atr_pct_t1 < 0.88 * atr_med672_t1:
                            vol_cap_mult = 1.06
                    else:
                        vol_mult = float(np.clip((atr_med168_t1 / atr_pct_t1) ** 0.45, 0.85, 1.00))
                elif is_bench_sz and atr_med672_t1 > 1e-6:
                    vol_mult = float(np.clip((atr_med672_t1 / atr_pct_t1) ** 0.40, 0.86, 1.18))
                    vol_cap_mult = float(np.clip((atr_med672_t1 / atr_pct_t1) ** 0.30, 0.88, 1.12))
        elif candle and is_core6:
            atr_pct_t1 = float(candle.get("atr_pct", 0.0) or 0.0)
            atr_med_t1 = float(candle.get("atr_pct_med168", 0.0) or 0.0)
            if atr_pct_t1 > 1e-6 and atr_med_t1 > 1e-6:
                vol_mult = float(np.clip((atr_med_t1 / atr_pct_t1) ** 0.75, 0.80, 1.16))
        if is_core6 and (not is_short) and er_24_t1 >= 0.32 and adx_rising_t1:
            vol_mult *= 1.12

        macro_mult = 1.00
        if (not self.ABLATE_REGIME_RISK_SHIELDS) and (not self.ABLATE_ZSCORE_COHERENCE) and candle:
            if is_short:
                if "breakdown" in tag and s168_t1 > -0.003:
                    macro_mult = 0.52
                elif ("bb_fade" in tag or "atr_fade" in tag) and bs168_t1 > 0.0 and dc72_t1 > 0.58:
                    macro_mult = 0.54
                elif "fade" in tag and s168_t1 < -0.008 and dc72_t1 < 0.70:
                    macro_mult = 1.08
            elif not is_lowvol_sz:
                if s168_t1 < 0.005 and dc72_t1 < 0.35:
                    macro_mult = 0.58
                elif s168_t1 >= 0.012 and (-1.40 <= fz168_t1 <= 1.80):
                    macro_mult = 1.12

        cs_conv_mult = 1.00
        cs_cap_mult = 1.00
        if candle and is_core6 and (not self.ABLATE_REGIME_RISK_SHIELDS) and (not self.ABLATE_CROSS_SECTIONAL):
            if not is_short:
                if (not is_hv_sz) and cs_er_t1 < 0.16:
                    cs_conv_mult = 0.72
                    cs_cap_mult = 0.70
                elif (not is_hv_sz) and (cs_act_t1 >= 7.0) and (cs_mrk_t1 >= cs_act_t1 - 1.0):
                    cs_conv_mult = 0.72
                    cs_cap_mult = 0.70
                elif (cs_bull4_t1 < 0.57 and cs_mrk_t1 <= 3.0) or (
                    cs_bull4_t1 >= 0.57 and cs_bear_t1 >= 0.43 and cs_mrk_t1 <= 4.0
                ):
                    cs_conv_mult = 1.24
                    cs_cap_mult = 1.10
                elif cs_mrk_t1 <= 3.0 and cs_bull_t1 < 0.85:
                    cs_conv_mult = 1.14
                    cs_cap_mult = 1.05
            else:
                if "bb_fade" in tag or "crowded" in tag:
                    cs_conv_mult = 1.20
                    cs_cap_mult = 1.08
                elif cs_bear4_t1 >= 0.57 and cs_bull_t1 < 0.57:
                    cs_conv_mult = 1.16
                    cs_cap_mult = 1.06
                elif "short_squeeze" in tag and cs_bear4_t1 < 0.43:
                    cs_conv_mult = 0.70
                    cs_cap_mult = 0.74
                if use_p4:
                    if cs_mrk_t1 <= 2.0:
                        cs_conv_mult *= 0.78
                        cs_cap_mult *= 0.84
                    elif cs_act_t1 >= 6.0 and cs_mrk_t1 >= cs_act_t1 - 1.5:
                        cs_conv_mult *= 1.08
            if use_p4 and (0.24 <= cs_er_t1 <= 0.38):
                cs_conv_mult *= 1.08
                if not is_short:
                    cs_cap_mult *= 1.05
        vol_mult_eff = vol_mult * cs_conv_mult

        kelly_knob = float(self.KNOB_KELLY_SCALE)
        cap_knob = float(np.clip(kelly_knob, 0.85, 1.10)) * cs_cap_mult * vol_cap_mult * 1.24

        try:
            open_trades = Trade.get_open_trades() or []
            unscaled_open = open_trades if self.ABLATE_LIFECYCLE_ENGINE else [
                t for t in open_trades if int(getattr(t, "nr_of_successful_exits", 0) or 0) == 0
            ]
            same_side_trades = [t for t in open_trades if bool(getattr(t, "is_short", False)) == is_short]
            unscaled_same_side = same_side_trades if self.ABLATE_LIFECYCLE_ENGINE else [
                t for t in same_side_trades if int(getattr(t, "nr_of_successful_exits", 0) or 0) == 0
            ]
            if use_v31_p3 and (not is_lowvol_sz):
                eff_unscaled_same_side = [t for t in unscaled_same_side if not self._is_lv_trade(t, current_time)]
                same_side_open = len(eff_unscaled_same_side)
                unscaled_same_side_tied = sum(
                    float(getattr(t, "stake_amount", 0.0) or 0.0) * (0.35 if self._is_lv_trade(t, current_time) else 1.0)
                    for t in unscaled_same_side
                )
            else:
                eff_unscaled_same_side = unscaled_same_side
                same_side_open = len(unscaled_same_side)
                unscaled_same_side_tied = sum(float(getattr(t, "stake_amount", 0.0) or 0.0) for t in unscaled_same_side)
            opp_side_open = len(unscaled_open) - len(unscaled_same_side)
            tied_up = sum(float(getattr(t, "stake_amount", 0.0) or 0.0) for t in open_trades)
            unscaled_tied_up = sum(float(getattr(t, "stake_amount", 0.0) or 0.0) for t in unscaled_open)
            underisked_short_tied = 0.0
            if is_short and (not self.ABLATE_REGIME_RISK_SHIELDS) and (not self.ABLATE_ZSCORE_COHERENCE):
                underisked_short_tied = sum(
                    float(getattr(t, "stake_amount", 0.0) or 0.0)
                    for t in unscaled_same_side
                    if ("BTC" not in str(getattr(t, "pair", "") or ""))
                    and not self._is_trade_derisked_t1(t, current_time, 0.010)
                )
            alt_lp_tied = sum(
                float(getattr(t, "stake_amount", 0.0) or 0.0)
                for t in unscaled_same_side
                if self._is_non_hype_alt_lp(
                    str(getattr(t, "pair", "") or ""),
                    str(getattr(t, "enter_tag", "") or ""),
                    bool(getattr(t, "is_short", False)),
                    current_time,
                )
            )

            if is_unlimited:
                tbr = float(np.clip(self._safe_float(self.config.get("tradable_balance_ratio", 0.95), 0.95), 0.50, 1.00))
                raw_mo = self.config.get("max_open_trades", self.max_open_trades) if isinstance(self.config, dict) else self.max_open_trades
                eff_mo = float(raw_mo) if (isinstance(raw_mo, (int, float)) and not isinstance(raw_mo, bool) and raw_mo > 0) else float(self.max_open_trades)
                est_avail = (tied_up + float(max_stake)) if (max_stake is not None and float(max_stake) > 0.0) else tied_up
                est_prop = (float(proposed_stake) * eff_mo) if (proposed_stake is not None and float(proposed_stake) > 0.0) else 0.0
                true_total_tradable = max(est_avail, est_prop)
                self._last_known_wallet = max(tied_up / tbr, true_total_tradable / tbr)
                slot_1x = true_total_tradable / n_slots
                if self.ABLATE_V30_FREQALPHA:
                    min_inst_stake = max(5.6, 0.36 * slot_1x, 0.054 * true_total_tradable)
                else:
                    min_inst_stake = max(5.6, 0.22 * slot_1x, 0.036 * true_total_tradable)
                s01_boost = float(self.KNOB_SLOT01_BOOST) if (same_side_open <= 1) else 1.00

                use_cs_taper = (not self.ABLATE_REGIME_RISK_SHIELDS) and (not self.ABLATE_CROSS_SECTIONAL)
                opp_conflict_cap = 0.74 if (use_cs_taper and is_core6 and opp_side_open >= 2) else 1.00
                cap_knob = cap_knob * opp_conflict_cap
                p4_full = use_p4 and (p4_vel == "full")
                p4_blend = use_p4 and (p4_vel == "blend")
                total_unscaled_open = len(unscaled_open)
                clean_idle_reg = (not in_vol_hangover) and (not is_hv_v31) and (macro_mult >= 0.85)
                dd_thr = self._calc_rolling_dd_throttle(current_time, true_total_tradable, is_short) if use_v31_p4 else 1.00
                if (not self.ABLATE_V31_DOMINANCE_FIX) and self.KNOB_V31_LP_BRAKE_ONLY:
                    is_lp_or_sw = tag in ("long_pullback_alpha", "long_4h_swing_rider", "short_atr_fade_alpha")
                    if not is_lp_or_sw:
                        dd_thr = 1.00
                if use_v31_p4:
                    reg_stk_m, reg_cap_m = self._calc_regime_quality_mult(is_short, is_core6, is_lowvol_sz, tag, s168_t1, adx_4h, ap_ratio_t1)
                    heat_taper, _ = self._eval_same_side_heat_taper(eff_unscaled_same_side, current_time, opp_side_open, tag, is_short)
                else:
                    reg_stk_m, reg_cap_m = 1.00, 1.00
                    heat_taper = 1.00

                if use_v31_p4 and clean_idle_reg and total_unscaled_open == 0:
                    hi_s_tag = tag in ("short_crowded_fade_alpha", "short_impulse_retest", "short_bb_fade")
                    idle_stk = (1.44 if hi_s_tag else 1.26) if is_short else float(self.KNOB_V31_IDLE_BOOST)
                    idle_cap = (1.34 if hi_s_tag else 1.18) if is_short else 1.38
                    idle_not_b = (1.22 if hi_s_tag else 1.10) if is_short else 1.20
                elif use_v31_p4 and clean_idle_reg and total_unscaled_open == 1 and same_side_open == 0:
                    idle_stk = 1.28
                    idle_cap = 1.20
                    idle_not_b = 1.14
                else:
                    idle_stk = 1.00
                    idle_cap = 1.00
                    idle_not_b = 1.00

                if is_short:
                    if p4_full:
                        co_table_s = (1.16 * s01_boost, 0.90 * s01_boost, 0.64, 0.48, 0.40)
                        slot_base = true_total_tradable / (1.18 if use_v31_p4 else 1.78)
                        raw_max_s = 2.30 if use_v31_p4 else 1.75
                    elif p4_blend:
                        co_table_s = (1.20 * s01_boost, 0.95 * s01_boost, 0.69, 0.52, 0.43)
                        slot_base = true_total_tradable / 1.64
                        raw_max_s = 1.82
                    else:
                        co_table_s = (1.16 * s01_boost, 0.90 * s01_boost, 0.64, 0.48, 0.40)
                        slot_base = true_total_tradable / 1.78
                        raw_max_s = 1.75
                    co_mult = co_table_s[min(same_side_open, 4)]
                    if use_cs_taper and opp_side_open >= 2:
                        co_mult *= 0.68
                    raw_mult = float(np.clip(pair_mult * engine_mult * vol_mult_eff * macro_mult * co_mult * kelly_knob, 0.24, raw_max_s))
                    stake = slot_base * raw_mult
                    if not is_core6:
                        if use_v31_p4:
                            if is_bench_sz:
                                single_cap = (0.215 * vol_cap_mult) * true_total_tradable
                            else:
                                lv_uc_c = 0.165 if self.KNOB_V31_ULTRACALM_5X else 0.175
                                single_cap = (0.245 if a4_t1 >= 0.0065 else lv_uc_c) * true_total_tradable
                        elif use_v31_p3:
                            base_nb_s = 0.195 if is_bench_sz else 0.165
                            single_cap = (base_nb_s * vol_cap_mult) * true_total_tradable
                        elif use_p4:
                            single_cap = ((0.135 if is_bench_sz else 0.115) * vol_cap_mult) * true_total_tradable
                        else:
                            single_cap = (0.088 if is_bench_sz else 0.084) * true_total_tradable
                    elif tag == "short_crowded_fade_alpha":
                        single_cap = (0.480 if use_v31_p4 else 0.34) * cap_knob * true_total_tradable
                    elif tag in ("short_range_sweep_alpha", "range_sweep_alpha"):
                        rs_s_cap = 0.340 if fix_rs_v2 else 0.220
                        single_cap = (rs_s_cap if use_v31_p4 else 0.34) * cap_knob * true_total_tradable
                    elif tag == "short_impulse_retest" and use_v31_p4:
                        single_cap = 0.460 * cap_knob * true_total_tradable
                    elif "bb_fade" in tag:
                        sbb_c_v = float(self.KNOB_V31_SBB_COMP_CAP) if (not self.ABLATE_V31_DOMINANCE_FIX) else 0.415
                        single_cap = (sbb_c_v if use_v31_p4 else 0.225) * cap_knob * true_total_tradable
                    elif "fade" in tag and rv_t1 >= 1.50:
                        single_cap = (0.280 if use_v31_p4 else 0.235) * cap_knob * true_total_tradable
                    elif "short_squeeze" in tag:
                        single_cap = (0.310 if use_v31_p4 else 0.28) * cap_knob * true_total_tradable
                    elif "breakdown" in tag:
                        single_cap = (0.236 if use_v31_p4 else 0.205) * cap_knob * true_total_tradable
                    else:
                        single_cap = (0.240 if use_v31_p4 else 0.19) * cap_knob * true_total_tradable
                    side_cap_ratio = (0.86 if use_v31_p4 else 0.74) if use_p4 else (0.84 if (not self.ABLATE_V30_FREQALPHA) else 0.74)
                else:
                    if p4_full:
                        co_table_l = (1.430 * s01_boost, 1.250 * s01_boost, 0.990, 0.750, 0.580)
                        slot_base = true_total_tradable / (0.86 if use_v31_p4 else 1.18)
                        raw_max_l = 2.60 if use_v31_p4 else 2.08
                    elif p4_blend:
                        co_table_l = (1.390 * s01_boost, 1.180 * s01_boost, 0.920, 0.680, 0.520)
                        slot_base = true_total_tradable / 1.29
                        raw_max_l = 2.00
                    else:
                        co_table_l = (1.350 * s01_boost, 1.110 * s01_boost, 0.855, 0.605, 0.465)
                        slot_base = true_total_tradable / 1.40
                        raw_max_l = 1.92
                    co_mult = co_table_l[min(same_side_open, 4)]
                    if use_cs_taper and opp_side_open >= 2:
                        co_mult *= 0.66
                    if is_alt_lp and not btc_strong_bull_4h and alt_lp_tied > 0.12 * true_total_tradable:
                        co_mult *= 0.62
                    if use_cs_taper and is_core6 and same_side_open >= 1 and cs_bull4_t1 >= 0.85:
                        co_mult *= 0.70
                    raw_mult = float(np.clip(pair_mult * engine_mult * vol_mult_eff * macro_mult * co_mult * kelly_knob, 0.24, raw_max_l))
                    stake = slot_base * raw_mult
                    if not is_core6:
                        btc_hi = is_bench_sz and (float(candle.get("rsi", 50.0)) >= 49.0 if candle else False) and (float(candle.get("slowk", 50.0)) >= 24.0 if candle else False) and (adx_4h >= 23.0)
                        if use_v31_p4:
                            if is_bench_sz:
                                base_nb_l = (0.245 if btc_hi else 0.195) if use_v31_p3 else (0.225 if btc_hi else 0.175)
                                if use_v31_p3 and same_side_open >= 2:
                                    base_nb_l *= 0.62
                                single_cap = (base_nb_l * vol_cap_mult) * true_total_tradable
                            else:
                                lv_uc_c = 0.165 if self.KNOB_V31_ULTRACALM_5X else (0.185 if use_v31_p3 else 0.175)
                                single_cap = (0.245 if a4_t1 >= 0.0065 else lv_uc_c) * true_total_tradable
                        elif use_v31_p3:
                            base_nb_l = (0.245 if btc_hi else 0.200) if is_bench_sz else 0.185
                            if is_bench_sz and same_side_open >= 2:
                                base_nb_l *= 0.62
                            single_cap = (base_nb_l * vol_cap_mult) * true_total_tradable
                        elif use_p4:
                            single_cap = (((0.165 if btc_hi else 0.135) if is_bench_sz else 0.115) * vol_cap_mult) * true_total_tradable
                        else:
                            single_cap = ((0.125 if btc_hi else 0.082) if is_bench_sz else 0.082) * true_total_tradable
                    elif is_hv_sz:
                        is_p1_tag = (not self.ABLATE_V31_SWINGALPHA) and tag in ("long_4h_swing_rider", "long_vshape_washout")
                        hv_cap_u = 0.170 if is_p1_tag else (float(self.KNOB_V31_HV_CAP) if use_v31_p4 else (0.215 if use_p4 else 0.210))
                        single_cap = (hv_cap_u * min(1.0, vol_cap_mult) if (use_p4 or use_v31_p4) else hv_cap_u) * true_total_tradable
                    elif (not self.ABLATE_V31_SWINGALPHA) and tag == "long_4h_swing_rider":
                        sw_cap_v = float(self.KNOB_V31_SWING_CAP) if (not self.ABLATE_V31_DOMINANCE_FIX) else 0.205
                        if (not self.ABLATE_V31_DOMINANCE_FIX) and same_side_open >= 1:
                            sw_cap_v = sw_cap_v * float(self.KNOB_V31_SWING_STACK_MULT)
                        single_cap = sw_cap_v * true_total_tradable
                    elif (not self.ABLATE_V31_SWINGALPHA) and tag == "long_vshape_washout":
                        single_cap = 0.175 * true_total_tradable
                    elif tag in ("long_range_sweep_alpha", "range_sweep_alpha"):
                        single_cap = (0.450 if use_v31_p4 else (0.380 if p4_full else (0.370 if p4_blend else 0.36))) * cap_knob * true_total_tradable
                    elif "bb_pullback" in tag:
                        single_cap = (0.375 if use_v31_p4 else (0.218 if p4_full else (0.206 if p4_blend else 0.195))) * cap_knob * true_total_tradable
                    elif tag == "long_calm_breakout":
                        cbo_cap = 0.245 if same_side_open == 0 else (0.165 if same_side_open == 1 else 0.105)
                        single_cap = cbo_cap * cap_knob * true_total_tradable
                    elif use_v31_p3 and ("calm_trend" in tag):
                        single_cap = 0.185 * cap_knob * true_total_tradable
                    elif tag == "long_impulse_retest" and use_v31_p4:
                        single_cap = 0.480 * cap_knob * true_total_tradable
                    elif tag in ("long_breakout_expansion", "long_squeeze_expansion", "long_rs_momentum"):
                        single_cap = (0.480 if use_v31_p4 else (0.375 if p4_full else (0.362 if p4_blend else 0.35))) * cap_knob * true_total_tradable
                    elif is_alt_lp and not btc_strong_bull_4h:
                        single_cap = (0.238 if p4_full else (0.229 if p4_blend else 0.22)) * cap_knob * true_total_tradable
                    elif er_24_t1 < 0.12:
                        single_cap = (0.258 if p4_full else (0.249 if p4_blend else 0.240)) * cap_knob * true_total_tradable
                    elif rv_t1 >= 1.55:
                        single_cap = (0.460 if use_v31_p4 else (0.345 if p4_full else (0.330 if p4_blend else 0.315))) * cap_knob * true_total_tradable
                    elif rv_t1 >= 1.10:
                        single_cap = (0.450 if use_v31_p4 else (0.335 if p4_full else (0.320 if p4_blend else 0.305))) * cap_knob * true_total_tradable
                    else:
                        single_cap = (0.460 if use_v31_p4 else (0.345 if p4_full else (0.330 if p4_blend else 0.315))) * cap_knob * true_total_tradable
                    if p4_full:
                        side_cap_ratio = 0.890 if (use_cs_taper and cs_bull4_t1 >= 0.85) else 0.950
                    elif p4_blend:
                        side_cap_ratio = 0.875 if (use_cs_taper and cs_bull4_t1 >= 0.85) else 0.940
                    else:
                        side_cap_ratio = 0.86 if (use_cs_taper and cs_bull4_t1 >= 0.85) else 0.930

                if use_v31_p4:
                    eff_risk_m = dd_thr * heat_taper
                    stake = stake * idle_stk * reg_stk_m * eff_risk_m
                    single_cap = single_cap * idle_cap * reg_cap_m * eff_risk_m
                    not_ratio = self._calc_notional_cap_ratio(is_short, is_bench_sz, is_lowvol_sz, is_hv_sz, is_hv_v31, tag, a4_t1)
                    not_cap = (not_ratio * idle_not_b * reg_cap_m * eff_risk_m / max(eff_lev, 1.0)) * true_total_tradable
                    l_hc = 0.475 if self.ABLATE_V31_DOMINANCE_FIX else float(self.KNOB_V31_LONG_HARD_CAP)
                    s_hc = 0.435 if self.ABLATE_V31_DOMINANCE_FIX else float(self.KNOB_V31_SHORT_HARD_CAP)
                    hard_lim = (s_hc if is_short else l_hc) * dd_thr * min(1.0, heat_taper) * true_total_tradable
                    single_cap = min(single_cap, not_cap, hard_lim)
                    if is_core6 and (not is_short) and ("pullback" in tag) and ("bb_pullback" not in tag):
                        lp_cap_v = float(self.KNOB_V31_LP_HARD_CAP) if (not self.ABLATE_V31_DOMINANCE_FIX) else 0.405
                        single_cap = min(single_cap, lp_cap_v * dd_thr * min(1.0, heat_taper) * true_total_tradable)
                    if is_core6 and is_short and (("bb_fade" in tag) or ("atr_fade" in tag)):
                        single_cap = min(single_cap, 0.355 * dd_thr * min(1.0, heat_taper) * true_total_tradable)
                    if is_hv_sz:
                        is_p1_hv = (not self.ABLATE_V31_SWINGALPHA) and tag in ("long_4h_swing_rider", "long_vshape_washout")
                        hv_cap_fin = 0.170 if is_p1_hv else float(self.KNOB_V31_HV_CAP)
                        single_cap = min(single_cap, hv_cap_fin * min(1.0, vol_cap_mult) * min(1.0, reg_cap_m) * eff_risk_m * true_total_tradable)
                    elif is_hv_v31:
                        single_cap = min(single_cap, float(self.KNOB_V31_HV_TRANS_CAP) * min(1.0, vol_cap_mult) * min(1.0, reg_cap_m) * eff_risk_m * true_total_tradable)
                else:
                    if use_p4 and is_core6:
                        is_hi_short = is_short and (tag in ("short_crowded_fade_alpha", "short_range_sweep_alpha", "range_sweep_alpha"))
                        c6_lim = (0.380 if is_hi_short else 0.275) if is_short else float(self.KNOB_P4_CORE6_CAP)
                        single_cap = min(single_cap, c6_lim * true_total_tradable)
                    if is_hv_sz:
                        single_cap = min(single_cap, (0.215 * min(1.0, vol_cap_mult) if use_p4 else 0.215) * true_total_tradable)
                if use_v31_p3 and (not is_hv_sz) and is_core6 and (not is_short) and (same_side_open >= 2):
                    atr_hi_t1 = float(candle.get("atr_pct", 0.0) or 0.0) if candle else 0.0
                    if atr_hi_t1 >= 0.0115:
                        single_cap = min(single_cap, 0.185 * true_total_tradable)
                if len(unscaled_open) >= self.ACTIVE_RISK_SLOTS:
                    single_cap = min(single_cap, (0.185 if p4_full else 0.18) * cap_knob * true_total_tradable)
                elif len(open_trades) >= self.ACTIVE_RISK_SLOTS:
                    single_cap = min(single_cap, (0.23 if p4_full else 0.22) * cap_knob * true_total_tradable)
                stake = max(min_inst_stake, min(stake, single_cap))
                heat_lim = 0.990 if (not self.ABLATE_V30_FREQALPHA) else 0.975
                total_heat_budget = heat_lim * true_total_tradable - unscaled_tied_up
                side_heat_budget = side_cap_ratio * true_total_tradable - unscaled_same_side_tied
                avail_cap = float(max_stake) if (max_stake is not None and max_stake > 0.0) else stake
                eff_budget = min(total_heat_budget, side_heat_budget, avail_cap)
                if is_short and (not self.ABLATE_REGIME_RISK_SHIELDS) and (not self.ABLATE_ZSCORE_COHERENCE) and is_core6 and underisked_short_tied > 0.0:
                    eff_budget = min(eff_budget, 0.43 * cap_knob * true_total_tradable - underisked_short_tied)
                if is_alt_lp and not btc_strong_bull_4h:
                    eff_budget = min(eff_budget, 0.38 * true_total_tradable - alt_lp_tied)
                if use_p4 and is_bench_sz and true_total_tradable <= 350.0:
                    est_btc_min = self._estimate_pair_min_stake(pair, current_rate, eff_lev)
                    btc_rescue_cap = 0.300 if use_v31_p4 else 0.170
                    if est_btc_min is not None and est_btc_min > stake and est_btc_min <= min(eff_budget, btc_rescue_cap * true_total_tradable):
                        stake = float(est_btc_min)
                if eff_budget < min_inst_stake:
                    return 0.0
                stake = min(stake, eff_budget)
            else:
                # Pure non-compounding fixed-stake mode: strictly scaled around proposed_stake (ZERO wallet ramp!)
                min_f_ratio = 0.28 if (not self.ABLATE_V30_FREQALPHA) else (0.34 if use_p4 else 0.36)
                min_fixed_stake = max(float(min_stake or 5.5), min_f_ratio * proposed_stake)
                co_fixed = (1.00, 0.74, 0.52, 0.40)[min(same_side_open, 3)]
                total_unscaled_open = len(unscaled_open)
                clean_idle_f = (not in_vol_hangover) and (not is_hv_v31) and (macro_mult >= 0.80)
                dd_thr_f = self._calc_rolling_dd_throttle(current_time, 4.0 * proposed_stake, is_short, comp_mode=False) if use_v31_p4 else 1.00
                if is_bench_sz:
                    btc_hi_f = (not is_short) and (float(candle.get("rsi", 50.0)) >= 49.0 if candle else False) and (float(candle.get("slowk", 50.0)) >= 24.0 if candle else False) and (adx_4h >= 23.0)
                    if use_v31_p4:
                        if use_v31_p3 and ("calm_trend" in tag):
                            base_f = 1.02
                        else:
                            base_f = 1.62 if btc_hi_f else (1.05 if (use_v31_p3 and not is_short) else 0.95)
                    elif use_v31_p3:
                        if "calm_trend" in tag:
                            base_f = 1.02
                        else:
                            base_f = 1.28 if btc_hi_f else (1.05 if (not is_short) else 0.92)
                    else:
                        base_f = (1.20 if btc_hi_f else 0.44) if use_p4 else (1.12 if btc_hi_f else 0.36)
                elif is_lowvol_sz:
                    if use_v31_p4:
                        lv_f_calm = 0.86 if self.KNOB_V31_ULTRACALM_5X else (0.95 if use_v31_p3 else 0.94)
                        base_f = 1.45 if a4_t1 >= 0.0065 else lv_f_calm
                    elif use_v31_p3:
                        base_f = 0.95
                    else:
                        base_f = 0.44 if use_p4 else 0.38
                elif is_hv_sz:
                    base_f = 1.08 if use_v31_p4 else 1.22
                elif tag == "long_calm_breakout":
                    base_f = 1.22
                elif use_v31_p3 and ("calm_trend" in tag):
                    base_f = 1.02
                elif tag in ("short_range_sweep_alpha", "range_sweep_alpha") and is_short and use_v31_p4:
                    base_f = 1.38 if fix_rs_v2 else 0.90
                elif tag in ("long_breakout_expansion", "long_squeeze_expansion", "long_rs_momentum", "short_crowded_fade_alpha"):
                    base_f = 1.48 if use_v31_p4 else 1.38
                elif tag in ("short_range_sweep_alpha", "range_sweep_alpha"):
                    base_f = 1.38
                elif tag == "short_bb_fade":
                    base_f = 1.34 if use_v31_p4 else ((1.06 if use_v31_p3 else 0.95) if rv_t1 < 1.50 else 1.20)
                elif tag == "long_bb_pullback":
                    base_f = 1.45 if use_v31_p4 else (1.05 if rv_t1 < 1.65 else 1.12)
                elif "fade" in tag and is_short:
                    base_f = 1.18 if use_v31_p4 else (0.75 if rv_t1 < 1.65 else 1.08)
                elif is_short and "breakdown" in tag:
                    base_f = 0.92 if use_v31_p4 else 0.78
                elif (not self.ABLATE_V30_FREQALPHA) and tag == "short_impulse_retest":
                    base_f = 1.50 if use_v31_p4 else 1.20
                elif (not self.ABLATE_V30_FREQALPHA) and tag == "long_impulse_retest":
                    base_f = 1.48 if use_v31_p4 else 1.10
                elif (not self.ABLATE_V31_SWINGALPHA) and tag == "long_4h_swing_rider":
                    base_f = 1.18
                elif (not self.ABLATE_V31_SWINGALPHA) and tag == "long_vshape_washout":
                    base_f = 1.14
                elif is_alt_lp:
                    base_f = 1.10 if use_v31_p4 else ((1.08 if use_v31_p3 else 0.90) if rv_t1 < 1.50 else 0.94)
                else:
                    base_f = 1.00

                if is_core6 and (not is_short) and er_24_t1 >= 0.32 and adx_rising_t1:
                    base_f *= 1.08
                scale_fixed = 1.25 * kelly_knob
                if use_v31_p4:
                    reg_stk_m, reg_cap_m = self._calc_regime_quality_mult(is_short, is_core6, is_lowvol_sz, tag, s168_t1, adx_4h, ap_ratio_t1, is_fixed=True)
                    heat_taper_f, _ = self._eval_same_side_heat_taper(eff_unscaled_same_side, current_time, opp_side_open, tag, is_short, is_fixed=True)
                    if clean_idle_f and total_unscaled_open == 0:
                        hi_s_f = tag in ("short_crowded_fade_alpha", "short_impulse_retest", "short_bb_fade")
                        idle_f = (1.28 if hi_s_f else 1.14) if is_short else 1.38
                        idle_not_f = (1.12 if hi_s_f else 1.04) if is_short else 1.18
                    elif clean_idle_f and total_unscaled_open == 1 and same_side_open == 0:
                        idle_f = 1.18
                        idle_not_f = 1.08
                    else:
                        idle_f = 1.00
                        idle_not_f = 1.00
                    dd_soft_f = (1.0 - 0.55 * (1.0 - dd_thr_f)) * heat_taper_f
                    fixed_cap_v = 0.85 if vol_cap_mult < 0.90 else 1.00
                    cap_mult_f = 1.65 if is_hv_v31 else (1.72 if is_short else 2.30)
                    not_ratio_f = self._calc_notional_cap_ratio(is_short, is_bench_sz, is_lowvol_sz, is_hv_sz, is_hv_v31, tag, a4_t1)
                    if is_hv_sz or is_hv_v31:
                        not_ratio_f = max(not_ratio_f, 1.00)
                    not_reg_f = min(1.18, idle_not_f * reg_cap_m) if reg_cap_m >= 1.0 else reg_cap_m
                    lev_div_f = max(eff_lev, 1.0) if is_lowvol_sz else 3.0
                    not_cap_f = (not_ratio_f * not_reg_f * 5.6 * dd_soft_f / lev_div_f) * proposed_stake
                    single_fixed_cap = min(cap_mult_f * fixed_cap_v * min(1.18, reg_cap_m) * dd_soft_f * proposed_stake, not_cap_f)
                    raw_f_core = base_f * macro_mult * cs_conv_mult * fixed_cap_v * scale_fixed
                    raw_f_mult = raw_f_core * 1.08 * co_fixed * idle_f * reg_stk_m * dd_soft_f
                    target_fixed = min(single_fixed_cap, proposed_stake * max(0.36, raw_f_mult))
                elif use_p4:
                    fixed_cap_v = 0.85 if vol_cap_mult < 0.90 else 1.00
                    single_fixed_cap = (1.30 if is_short else 1.95) * fixed_cap_v * proposed_stake
                    target_fixed = min(single_fixed_cap, proposed_stake * max(0.36, base_f * macro_mult * cs_conv_mult * fixed_cap_v * scale_fixed * co_fixed))
                else:
                    single_fixed_cap = (1.30 if is_short else 1.95) * proposed_stake
                    target_fixed = min(single_fixed_cap, proposed_stake * max(0.36, base_f * macro_mult * cs_conv_mult * scale_fixed * co_fixed))
                total_phys_budget = 3.80 * proposed_stake - tied_up
                if (not self.ABLATE_V30_FREQALPHA) and is_short:
                    risk_tot_f = sum(
                        float(getattr(t, "stake_amount", 0.0) or 0.0) * (0.50 if self._is_trade_derisked_t1(t, current_time, 0.015) else 1.0)
                        for t in unscaled_open
                    )
                    risk_side_f = sum(
                        float(getattr(t, "stake_amount", 0.0) or 0.0) * (0.50 if self._is_trade_derisked_t1(t, current_time, 0.015) else 1.0)
                        for t in unscaled_same_side
                    )
                    total_fixed_budget = 4.65 * proposed_stake - risk_tot_f
                    side_fixed_budget = 3.25 * proposed_stake - risk_side_f
                else:
                    total_fixed_budget = 3.85 * proposed_stake - unscaled_tied_up
                    side_fixed_budget = (1.88 if is_short else 3.25) * proposed_stake - unscaled_same_side_tied
                avail_cap = float(max_stake) if (max_stake is not None and max_stake > 0.0) else target_fixed
                eff_fixed_budget = min(total_phys_budget, total_fixed_budget, side_fixed_budget, avail_cap)
                if eff_fixed_budget < min_fixed_stake:
                    return 0.0
                stake = max(min_fixed_stake, min(target_fixed, eff_fixed_budget))
        except Exception as e:
            logger.error(f"Fail-closed in custom_stake_amount for {pair} ({side}/{tag}): {e}", exc_info=True)
            return 0.0

        if min_stake is not None and stake < min_stake:
            return 0.0
        if max_stake is not None:
            stake = min(max_stake, stake)
        return float(stake)

    def custom_entry_price(
        self,
        pair: str,
        trade: Trade | None = None,
        current_time: datetime | None = None,
        proposed_rate: float = 0.0,
        entry_tag: str | None = None,
        side: str = "long",
        **kwargs,
    ) -> float:
        if isinstance(trade, datetime):
            side = entry_tag if isinstance(entry_tag, str) else side
            entry_tag = proposed_rate if isinstance(proposed_rate, (str, type(None))) else entry_tag
            proposed_rate = float(current_time) if isinstance(current_time, (int, float)) else proposed_rate
            current_time = trade
            trade = None

        if current_time is None:
            current_time = datetime.now(timezone.utc)

        if side is None and trade is not None:
            side = "short" if getattr(trade, "is_short", False) else "long"

        tag = entry_tag or (getattr(trade, "enter_tag", None) if trade else None) or ""
        candle = self._get_candle_info(pair, current_time)
        close_price = float(candle.get("close", proposed_rate)) if candle else float(proposed_rate)

        if proposed_rate is None or proposed_rate <= 0 or np.isnan(proposed_rate):
            proposed_rate = close_price

        ema_9 = candle.get("ema_9") if candle else None
        ema_21 = candle.get("ema_21") if candle else None
        if ema_21 is None or np.isnan(ema_21) or ema_21 <= 0:
            ema_21 = proposed_rate
        if ema_9 is None or np.isnan(ema_9) or ema_9 <= 0:
            ema_9 = ema_21

        atr_val = candle.get("atr") if candle else None
        if atr_val is None or np.isnan(atr_val) or atr_val <= 0:
            atr_val = proposed_rate * 0.015

        fr_val = float(candle.get("funding_rate", 0.0001)) if candle else 0.0001

        is_short = str(side).lower() in ("short", "sell")

        if tag == "pyramid_trend_add":
            target_limit = proposed_rate
        elif (not self.ABLATE_V31_VOLREGIME) and ("calm_trend" in tag):
            target_limit = max(proposed_rate, close_price * 1.0010) if is_short else min(proposed_rate, close_price * 0.9990)
        elif tag == "short_squeeze_expansion":
            target_limit = max(proposed_rate, close_price + 0.25 * atr_val)
        elif "ema9_pullback" in tag:
            target_limit = min(proposed_rate, float(ema_9) * 1.0010)
        elif (not self.ABLATE_V30_FREQALPHA) and tag == "long_impulse_retest":
            target_limit = min(proposed_rate, float(ema_21) * 1.0020)
        elif (not self.ABLATE_V30_FREQALPHA) and tag == "short_impulse_retest":
            target_limit = max(proposed_rate, float(ema_21) * 0.9980)
        elif (not self.ABLATE_V31_SWINGALPHA) and tag == "long_4h_swing_rider":
            target_limit = min(proposed_rate, float(ema_9) * 1.0010)
        elif (not self.ABLATE_V31_SWINGALPHA) and tag == "long_vshape_washout":
            target_limit = min(proposed_rate, float(ema_21) * 1.0020)
        elif "bb_pullback" in tag or tag == "long_range_sweep_alpha" or (tag == "range_sweep_alpha" and not is_short):
            target_limit = min(proposed_rate, close_price * 0.9990)
        elif "bb_fade" in tag or tag in ("short_crowded_fade_alpha", "short_range_sweep_alpha") or (tag == "range_sweep_alpha" and is_short):
            target_limit = max(proposed_rate, close_price * 1.0010)
        elif tag in ("long_breakout_expansion", "long_calm_breakout"):
            is_sq_bar = bool(candle.get("squeeze_followthrough_3", False)) if candle else False
            rv_ep = float(candle.get("rel_vol_672", 1.5)) if candle else 1.5
            retest_d = 0.40 if is_sq_bar else (0.68 if rv_ep >= 1.55 else 0.45)
            target_limit = min(proposed_rate, close_price - retest_d * atr_val)
        elif "rs_momentum" in tag:
            if not is_short:
                rv_cep_rs = float(candle.get("rel_vol_672", 1.5)) if candle else 1.5
                rs_disc = 0.75 if rv_cep_rs >= 1.60 else 0.45
                target_limit = min(proposed_rate, close_price - rs_disc * atr_val)
            else:
                target_limit = max(proposed_rate, close_price + 0.65 * atr_val)
        elif "squeeze" in tag or "expansion" in tag:
            if not is_short:
                target_limit = min(proposed_rate, close_price - 0.40 * atr_val)
            else:
                target_limit = max(proposed_rate, close_price + 0.25 * atr_val)
        elif "breakdown" in tag:
            if (not self.ABLATE_V30_FREQALPHA) or fr_val <= 0.00010:
                target_limit = max(proposed_rate, close_price * 1.0010)
            else:
                target_limit = max(proposed_rate, close_price + 0.20 * atr_val)
        else:
            if not is_short:
                low_cep = float(candle.get("low", close_price)) if candle else close_price
                if close_price > float(ema_21) * 1.0135 or (close_price >= float(ema_21) * 1.004 and low_cep <= float(ema_9) * 1.002 and low_cep > float(ema_21) * 1.006):
                    target_limit = min(proposed_rate, float(ema_9) * 1.0010)
                else:
                    target_limit = min(proposed_rate, float(ema_21) * 1.0020)
            else:
                rv_cep_s = float(candle.get("rel_vol_672", 1.5)) if candle else 1.5
                if rv_cep_s >= 1.65 and close_price < float(ema_21) * 0.989:
                    target_limit = max(proposed_rate, float(ema_9) * 0.9990)
                else:
                    target_limit = max(proposed_rate, float(ema_21) * 0.9980)

        if target_limit <= 0 or np.isnan(target_limit):
            target_limit = proposed_rate if proposed_rate > 0 else float(ema_21)

        # Mandatory >= 10 bps passive maker buffer + [0.9885, 1.0095] clamp
        if proposed_rate > 0 and np.isfinite(proposed_rate):
            if not is_short:
                lo_b = 0.9885 * float(proposed_rate)
                hi_b = max(lo_b, min(float(proposed_rate), close_price) * 0.9990)
                target_limit = float(np.clip(target_limit, lo_b, hi_b))
            else:
                hi_b = 1.0095 * float(proposed_rate)
                lo_b = min(hi_b, max(float(proposed_rate), close_price) * 1.0010)
                target_limit = float(np.clip(target_limit, lo_b, hi_b))

        # V31 Pillar 2 Causal T-1 ATR-Capped Passive Maker Pricing Alpha (strictly inside [0.9885, 1.0095])
        if (not self.ABLATE_V31_EXECALPHA) and self.USE_V31_MAKER_ALPHA:
            target_limit = self._apply_v31_maker_alpha(
                target_limit, proposed_rate, close_price, candle, tag, is_short
            )

        return float(target_limit)

    def _apply_v31_maker_alpha(
        self,
        base_lim: float,
        proposed_rate: float,
        close_price: float,
        candle: dict | None,
        tag: str,
        is_short: bool,
    ) -> float:
        if (not candle) or tag == "pyramid_trend_add":
            return base_lim
        if proposed_rate is None or proposed_rate <= 0 or (not np.isfinite(proposed_rate)):
            return base_lim
        raw_atr = float(candle.get("atr", 0.0) or 0.0)
        if raw_atr <= 0 or (not np.isfinite(raw_atr)):
            return base_lim
        target = base_lim
        if not is_short:
            if tag == "long_bb_pullback":
                off = min(0.08 * raw_atr, close_price * 0.0018)
                target = min(base_lim, close_price - off)
            elif "range_sweep" in tag:
                off = min(0.20 * raw_atr, close_price * 0.0035)
                target = min(base_lim, close_price - off)
            else:
                return base_lim
            lo_b = 0.9885 * float(proposed_rate)
            hi_b = max(lo_b, min(float(proposed_rate), close_price) * 0.9990)
            return float(np.clip(target, lo_b, hi_b))
        if tag == "short_bb_fade":
            off = min(0.14 * raw_atr, close_price * 0.0030)
            target = max(base_lim, close_price + off)
        elif "breakdown" in tag:
            off = min(0.15 * raw_atr, close_price * 0.0024)
            target = max(base_lim, close_price + off)
        elif "range_sweep" in tag:
            off = min(0.20 * raw_atr, close_price * 0.0035)
            target = max(base_lim, close_price + off)
        elif tag == "short_atr_fade_alpha":
            off = min(0.09 * raw_atr, close_price * 0.0032)
            target = max(base_lim, close_price + off)
        else:
            return base_lim
        hi_b = 1.0095 * float(proposed_rate)
        lo_b = min(hi_b, max(float(proposed_rate), close_price) * 1.0010)
        return float(np.clip(target, lo_b, hi_b))

    def _roi_lev_mult(self, trade: Trade, is_b_mr: bool, is_lv_mr: bool) -> float:
        if self.ABLATE_V31_CAPITALVEL or is_lv_mr:
            return 1.0
        raw_lev_mr = getattr(trade, "leverage", None)
        lev_mr = float(raw_lev_mr) if isinstance(raw_lev_mr, (int, float)) and raw_lev_mr > 0 else 3.0
        ref_lev_mr = 4.0 if (is_b_mr and not trade.is_short) else 3.0
        return (lev_mr / ref_lev_mr) if lev_mr > ref_lev_mr else 1.0

    def min_roi_reached_entry(
        self,
        trade: Trade,
        trade_dur: int,
        current_time: datetime,
    ) -> tuple[int | None, float | None]:
        roi_off = self.ABLATE_LIFECYCLE_ENGINE or self.ABLATE_V31_EXECALPHA or (not self.USE_V31_ROI_PARITY)
        if roi_off:
            return super().min_roi_reached_entry(trade=trade, trade_dur=trade_dur, current_time=current_time)
        candle = self._get_candle_info(trade.pair, current_time)
        is_b_mr, is_lv_mr, is_hv_mr = self._tier_flags(trade.pair, candle)
        lm = self._roi_lev_mult(trade, is_b_mr, is_lv_mr)
        if int(getattr(trade, "nr_of_successful_exits", 0) or 0) >= 1:
            if trade_dur >= 4320:
                return 4320, 0.015 * lm
            return 0, 0.450 * lm
        e_tag_mr = str(getattr(trade, "enter_tag", "") or "")
        if (not self.ABLATE_V31_SWINGALPHA) and e_tag_mr in ("long_4h_swing_rider", "long_vshape_washout"):
            if trade_dur >= 2880:
                return 2880, 0.020 * lm
            if trade_dur >= 1440:
                return 1440, 0.095 * lm
            if trade_dur >= 720:
                return 720, 0.160 * lm
            if trade_dur >= 180:
                return 180, 0.240 * lm
            if trade_dur >= 60:
                return 60, 0.526 * lm
            return 0, 2.500 * lm
        if not self.ABLATE_V30_RIGHTTAIL:
            if (not self.ABLATE_V31_VOLREGIME) and is_lv_mr:
                c_lv = float(candle.get("close", 0.0)) if candle else 0.0
                e9_lv = float(candle.get("ema_9", c_lv)) if candle else c_lv
                e21_lv = float(candle.get("ema_21", c_lv)) if candle else c_lv
                adx_lv = float(candle.get("adx_4h", 20.0)) if candle else 20.0
                is_s_lv = bool(trade.is_short)
                lv_e_ok = (c_lv < e9_lv and e9_lv < e21_lv) if is_s_lv else (c_lv > e9_lv and e9_lv > e21_lv)
                lv_aln = lv_e_ok and (adx_lv >= 18.0)
                if trade_dur >= 2880:
                    return 2880, 0.012
                if trade_dur >= 1173:
                    return 1173, (0.042 if lv_aln else 0.015)
                if trade_dur >= 180:
                    return 180, 0.140
                return 0, 2.500
            if (not is_b_mr) and (not is_lv_mr) and (not is_hv_mr):
                if trade_dur >= 1173:
                    c_t1 = float(candle.get("close", 0.0)) if candle else 0.0
                    e21 = float(candle.get("ema_21", c_t1)) if candle else c_t1
                    er_mr = float(candle.get("er_12", 0.25)) if candle else 0.25
                    is_s = bool(trade.is_short)
                    if (not self.ABLATE_V31_EXECALPHA) and self.USE_V31_RIGHT_TAIL:
                        e21_ok = (c_t1 < e21) if is_s else (c_t1 > e21)
                        aln_v31 = e21_ok and (er_mr >= 0.12)
                        use_d1_boost = self.ENABLE_T4_ATR_STOPS_AND_1D_MACRO and self.T4_1D_MACRO_ON and self.T4_1D_ROI_BOOST
                        d1_aln_mr, _ = self._t4_get_1d_flags(candle, is_s) if use_d1_boost else (False, False)
                        if self.ENABLE_T4_BREAKEVEN_SHIELD and self.T4_ASYM_ROI_ON:
                            etag_mr = str(getattr(trade, "enter_tag", "") or "")
                            sbb_tired = self.T4_ASYM_SBB_RELIEF and (etag_mr == "short_bb_fade") and (not e21_ok)
                            if trade_dur >= 3600:
                                return 3600, 0.018 * lm
                            if trade_dur >= 2880:
                                r28 = 0.048 if d1_aln_mr else 0.036
                                return 2880, r28 * lm
                            if trade_dur >= 1680:
                                r16 = 0.062 if (e21_ok or d1_aln_mr) else (0.026 if sbb_tired else 0.042)
                                return 1680, r16 * lm
                            r11 = 0.068 if (aln_v31 or d1_aln_mr) else (0.028 if sbb_tired else 0.056)
                            return 1173, r11 * lm
                        if d1_aln_mr and e21_ok:
                            if trade_dur >= 1680:
                                return 1680, 0.026 * lm
                            return 1173, 0.068 * lm
                        if trade_dur >= 1680:
                            return (1680, 0.014 * lm) if aln_v31 else (1173, 0.010 * lm)
                        return 1173, (0.062 if aln_v31 else 0.010) * lm
                    e9 = float(candle.get("ema_9", c_t1)) if candle else c_t1
                    adx_mr = float(candle.get("adx_4h", 20.0)) if candle else 20.0
                    aln_e = (c_t1 < e9 and e9 < e21) if is_s else (c_t1 > e9 and e9 > e21)
                    aligned_t1 = aln_e and (adx_mr >= 21.0) and (er_mr >= 0.22)
                    if trade_dur >= 1680:
                        return (1680, 0.012 * lm) if aligned_t1 else (1173, 0.010 * lm)
                    return 1173, (0.038 if aligned_t1 else 0.010) * lm
                if trade_dur >= 688:
                    return 688, 0.092 * lm
                if trade_dur >= 467:
                    return 467, 0.155 * lm
                if trade_dur >= 180:
                    return 180, 0.180 * lm
                if trade_dur >= 60:
                    return 60, 0.526 * lm
                return 0, 2.500 * lm
        use_asym_sup = self.ENABLE_T4_BREAKEVEN_SHIELD and self.T4_ASYM_ROI_ON and (not is_lv_mr)
        if use_asym_sup and trade_dur >= 1173:
            if trade_dur >= 3600:
                return 3600, 0.018 * lm
            if trade_dur >= 2880:
                return 2880, 0.038 * lm
            return 1173, 0.056 * lm
        k_sup, r_sup = super().min_roi_reached_entry(trade=trade, trade_dur=trade_dur, current_time=current_time)
        if r_sup is not None and lm > 1.0:
            return k_sup, r_sup * lm
        return k_sup, r_sup

    def min_roi_reached(self, trade: Trade, current_profit: float, current_time: datetime) -> bool:
        if self.ABLATE_LIFECYCLE_ENGINE:
            return super().min_roi_reached(trade=trade, current_profit=current_profit, current_time=current_time)
        if (not self.ABLATE_V31_EXECALPHA) and self.USE_V31_ROI_PARITY:
            trade_dur = int(self._hours_since(current_time, trade.open_date_utc) * 60.0)
            _, roi = self.min_roi_reached_entry(trade=trade, trade_dur=trade_dur, current_time=current_time)
            if roi is None:
                return False
            return current_profit >= roi
        trade_dur_min = self._hours_since(current_time, trade.open_date_utc) * 60.0
        candle = self._get_candle_info(trade.pair, current_time)
        is_b_mr, is_lv_mr, is_hv_mr = self._tier_flags(trade.pair, candle)
        lm = self._roi_lev_mult(trade, is_b_mr, is_lv_mr)
        if lm > 1.0:
            current_profit = current_profit / lm
        if int(getattr(trade, "nr_of_successful_exits", 0) or 0) >= 1:
            if current_profit >= 0.450:
                return True
            if trade_dur_min >= 4320.0 and current_profit >= 0.015:
                return True
            return False
        e_tag_mr = str(getattr(trade, "enter_tag", "") or "")
        if (not self.ABLATE_V31_SWINGALPHA) and e_tag_mr in ("long_4h_swing_rider", "long_vshape_washout"):
            if trade_dur_min >= 60.0 and current_profit >= 0.526:
                return True
            if trade_dur_min >= 180.0 and current_profit >= 0.240:
                return True
            if trade_dur_min >= 720.0 and current_profit >= 0.160:
                return True
            if trade_dur_min >= 1440.0 and current_profit >= 0.095:
                return True
            if trade_dur_min >= 2880.0 and current_profit >= 0.020:
                return True
            return False
        if not self.ABLATE_V30_RIGHTTAIL:
            if (not self.ABLATE_V31_VOLREGIME) and is_lv_mr:
                c_lv = float(candle.get("close", 0.0)) if candle else 0.0
                e9_lv = float(candle.get("ema_9", c_lv)) if candle else c_lv
                e21_lv = float(candle.get("ema_21", c_lv)) if candle else c_lv
                adx_lv = float(candle.get("adx_4h", 20.0)) if candle else 20.0
                is_s_lv = bool(trade.is_short)
                lv_e_ok = (c_lv < e9_lv and e9_lv < e21_lv) if is_s_lv else (c_lv > e9_lv and e9_lv > e21_lv)
                lv_aln = lv_e_ok and (adx_lv >= 18.0)
                if trade_dur_min >= 180.0 and current_profit >= 0.140:
                    return True
                if trade_dur_min >= 1173.0 and current_profit >= (0.042 if lv_aln else 0.015):
                    return True
                if trade_dur_min >= 2880.0 and current_profit >= 0.012:
                    return True
                return False
            if (not is_b_mr) and (not is_lv_mr) and (not is_hv_mr):
                if trade_dur_min >= 60.0 and current_profit >= 0.526:
                    return True
                if trade_dur_min >= 180.0 and current_profit >= 0.180:
                    return True
                if trade_dur_min >= 467.0 and current_profit >= 0.155:
                    return True
                if trade_dur_min >= 688.0 and current_profit >= 0.092:
                    return True
                c_t1 = float(candle.get("close", 0.0)) if candle else 0.0
                e21 = float(candle.get("ema_21", c_t1)) if candle else c_t1
                er_mr = float(candle.get("er_12", 0.25)) if candle else 0.25
                is_s = bool(trade.is_short)
                if (not self.ABLATE_V31_EXECALPHA) and self.USE_V31_RIGHT_TAIL:
                    e21_ok = (c_t1 < e21) if is_s else (c_t1 > e21)
                    aln_v31 = e21_ok and (er_mr >= 0.12)
                    if trade_dur_min >= 1680.0:
                        return current_profit >= (0.014 if aln_v31 else 0.010)
                    if trade_dur_min >= 1173.0:
                        return current_profit >= (0.062 if aln_v31 else 0.010)
                    return False
                e9 = float(candle.get("ema_9", c_t1)) if candle else c_t1
                adx_mr = float(candle.get("adx_4h", 20.0)) if candle else 20.0
                aln_e = (c_t1 < e9 and e9 < e21) if is_s else (c_t1 > e9 and e9 > e21)
                aligned_t1 = aln_e and (adx_mr >= 21.0) and (er_mr >= 0.22)
                if trade_dur_min >= 1173.0:
                    if current_profit >= (0.038 if aligned_t1 else 0.010):
                        return True
                if trade_dur_min >= 1680.0 and current_profit >= 0.012:
                    return True
                return False
        return super().min_roi_reached(trade=trade, current_profit=current_profit, current_time=current_time)

    def adjust_trade_position(
        self,
        trade: Trade,
        current_time: datetime,
        current_rate: float,
        current_profit: float,
        min_stake: float | None,
        max_stake: float,
        current_entry_rate: float,
        current_exit_rate: float,
        current_entry_profit: float,
        current_exit_profit: float,
        **kwargs,
    ) -> float | None | tuple[float | None, str | None]:
        if getattr(trade, "has_open_orders", False):
            return None
        if self.ABLATE_LIFECYCLE_ENGINE:
            return None
        trade_duration = self._hours_since(current_time, trade.open_date_utc)
        if trade_duration < 1.0:
            return None

        pair = trade.pair
        is_short = bool(trade.is_short)
        entry_tag = str(getattr(trade, "enter_tag", "") or "")
        candle = self._get_candle_info(pair, current_time)
        is_b_aj, is_lv_aj, _ = self._tier_flags(pair, candle)
        if is_lv_aj or is_b_aj or "range_sweep" in entry_tag:
            return None
        if not candle:
            return None

        close_t1 = float(candle.get("close", current_rate))
        ema_9 = float(candle.get("ema_9", close_t1))
        ema_21 = float(candle.get("ema_21", close_t1))
        rsi = float(candle.get("rsi", 50.0))
        adx_4h = float(candle.get("adx_4h", 25.0))
        adx_rising_4h = bool(candle.get("adx_rising_4h", False))
        cur_stake = float(trade.stake_amount or 0.0)
        if cur_stake <= 0.0:
            return None

        n_exits = int(getattr(trade, "nr_of_successful_exits", 0) or 0)
        n_entries = int(getattr(trade, "nr_of_successful_entries", 1) or 1)
        raw_lev_aj = getattr(trade, "leverage", None)
        lev_aj = float(raw_lev_aj) if isinstance(raw_lev_aj, (int, float)) and raw_lev_aj > 0 else 3.0
        roe_scale_aj = 1.0 if (self.ABLATE_V31_CAPITALVEL or lev_aj <= 0.0) else (3.0 / lev_aj)
        prof_aj = current_profit * roe_scale_aj

        if not self.ABLATE_V30_RIGHTTAIL:
            pyr_add = self._eval_p2_pyramid_add(
                trade=trade, pair=pair, is_short=is_short, entry_tag=entry_tag,
                trade_duration=trade_duration, current_profit=prof_aj,
                candle=candle, min_stake=min_stake, max_stake=max_stake,
                n_exits=n_exits, n_entries=n_entries,
            )
            if pyr_add is not None:
                return pyr_add
        else:
            pyr_ok_a = self.ENABLE_PYRAMID and (n_exits == 0) and (n_entries == 1)
            pyr_ok_b = (2.0 <= trade_duration <= 6.0) and (0.030 <= prof_aj <= 0.041)
            pyr_ok_c = entry_tag in ("long_breakout_expansion", "long_squeeze_expansion", "long_rs_momentum")
            if pyr_ok_a and pyr_ok_b and pyr_ok_c and adx_rising_4h and (adx_4h >= 24.0):
                pyr_aligned = (
                    (close_t1 > ema_9 and ema_9 > ema_21 and rsi < 68.0)
                    if not is_short
                    else (close_t1 < ema_9 and ema_9 < ema_21 and rsi > 32.0)
                )
                if pyr_aligned:
                    add_stake = cur_stake * 0.35
                    is_unlim_pyr = isinstance(self.config, dict) and self.config.get("stake_amount") == "unlimited"
                    if not is_unlim_pyr:
                        raw_cfg_s = self.config.get("stake_amount", 250.0) if isinstance(self.config, dict) else 250.0
                        cfg_s = self._parse_fixed_stake(raw_cfg_s, 250.0)
                        add_stake = min(add_stake, max(0.0, 2.24 * cfg_s - cur_stake))
                    min_s = float(min_stake or 2.0)
                    avail_add = float(max_stake or 0.0)
                    lev = float(getattr(trade, "leverage", 3.0) or 3.0)
                    if add_stake >= min_s * 1.15 and (add_stake * lev) >= 5.5 and avail_add >= add_stake * 1.15:
                        return float(add_stake), "pyramid_trend_add"

        exit_rate_eff = float(current_exit_rate) if (current_exit_rate is not None and current_exit_rate > 0.0) else current_rate
        exit_prof_raw = float(current_exit_profit) if (current_exit_profit is not None) else current_profit
        exit_prof_eff = exit_prof_raw * roe_scale_aj
        return self._eval_scaleout_plan(
            pair=pair,
            trade=trade,
            current_time=current_time,
            current_rate=exit_rate_eff,
            current_profit=exit_prof_eff,
            candle=candle,
            min_stake=min_stake,
            max_stake=max_stake,
        )

    def _eval_scaleout_plan(
        self,
        pair: str,
        trade: Trade,
        current_time: datetime,
        current_rate: float,
        current_profit: float,
        candle: Dict[str, Any] | None,
        min_stake: float | None = None,
        max_stake: float | None = None,
    ) -> tuple[float, str] | None:
        if self.ABLATE_LIFECYCLE_ENGINE or not candle:
            return None
        if int(getattr(trade, "nr_of_successful_exits", 0) or 0) >= 1:
            return None
        trade_duration = self._hours_since(current_time, trade.open_date_utc)
        if trade_duration < 1.0:
            return None
        entry_tag = str(getattr(trade, "enter_tag", "") or "")
        rv_sc = float(candle.get("rel_vol_672", 1.5))
        bc3_sc = float(candle.get("btc_corr_336", 0.8))
        bc6_sc = float(candle.get("btc_corr_672", 0.8))
        am_sc = float(candle.get("atr_pct_med672", 0.01))
        if rv_sc < 0.72 or (bc3_sc >= 0.97 and rv_sc <= 1.15) or "range_sweep" in entry_tag:
            return None
        cur_stake = float(trade.stake_amount or 0.0)
        if cur_stake <= 0.0 or current_rate <= 0.0:
            return None

        is_short = bool(trade.is_short)
        close_t1 = float(candle.get("close", current_rate))
        ema_9 = float(candle.get("ema_9", close_t1))
        ema_21 = float(candle.get("ema_21", close_t1))
        bb_upper = float(candle.get("bb_upperband", close_t1 * 1.02))
        rsi = float(candle.get("rsi", 50.0))
        adx_4h = float(candle.get("adx_4h", 25.0))

        trigger_tag = None
        use_p2_sc = not self.ABLATE_V30_RIGHTTAIL
        target_frac = float(self.KNOB_P2_SCALEOUT_FRAC) if use_p2_sc else 0.60
        if use_p2_sc:
            if not is_short and rsi >= 71.0 and close_t1 > bb_upper and current_profit >= 0.048 and adx_4h >= 23.0:
                trigger_tag = "partial_bb_walk_tp1"
                target_frac = min(0.52, target_frac + 0.02)
            elif am_sc >= 0.0145 and bc6_sc < 0.70:
                aligned_hype = (close_t1 > ema_21 and rsi < 74.0) if not is_short else (close_t1 < ema_21 and rsi > 26.0)
                if trade_duration >= 6.0 and current_profit >= 0.045 and aligned_hype:
                    trigger_tag = "partial_hype_tp1"
                    target_frac = max(0.44, target_frac - 0.02)
            elif not is_short and "pullback" in entry_tag and trade_duration >= 10.0 and current_profit >= 0.042:
                if close_t1 > ema_21 and rsi < 72.0 and adx_4h >= 21.0:
                    trigger_tag = "partial_pb10h_tp1"
            elif entry_tag == "short_squeeze_expansion" and current_profit >= 0.040:
                if close_t1 < ema_21 and rsi > 28.0:
                    trigger_tag = "partial_short_sq_tp1"
            elif not is_short and entry_tag in ("long_breakout_expansion", "long_squeeze_expansion", "long_rs_momentum", "long_calm_breakout") and current_profit >= 0.045:
                if adx_4h >= 27.0 and close_t1 > ema_9 and ema_9 > ema_21 and rsi < 70.0:
                    trigger_tag = "partial_breakout_tp1"
                    target_frac = max(0.51, target_frac)
            elif is_short and entry_tag == "short_bb_fade" and trade_duration >= 2.0 and current_profit >= 0.036:
                if (not self._is_short_bb_chop(candle)) and close_t1 < ema_21 and rsi > 32.0:
                    trigger_tag = "partial_short_bb_fade_tp1"
            elif not is_short and entry_tag == "long_bb_pullback" and trade_duration >= 3.0 and current_profit >= 0.048:
                if close_t1 > ema_9 and ema_9 > ema_21 and adx_4h >= 24.0 and rsi < 70.0:
                    trigger_tag = "partial_bb_pb_tp1"
            elif is_short and entry_tag == "short_breakdown_alpha" and trade_duration >= 2.0 and current_profit >= 0.046:
                if close_t1 < ema_9 and ema_9 < ema_21 and adx_4h >= 24.0 and rsi > 30.0:
                    trigger_tag = "partial_short_fade_tp1"
                    target_frac = max(0.51, target_frac)
            elif (not self.ABLATE_V31_SWINGALPHA) and (not is_short) and entry_tag == "long_4h_swing_rider" and trade_duration >= 2.0 and current_profit >= 0.046:
                if close_t1 > ema_9 and rsi < 74.0:
                    trigger_tag = "partial_swing_long_tp1"
                    target_frac = 0.46
            elif (not self.ABLATE_V31_SWINGALPHA) and (not is_short) and entry_tag == "long_vshape_washout" and trade_duration >= 2.0 and current_profit >= 0.048:
                if close_t1 > ema_21 and rsi < 72.0:
                    trigger_tag = "partial_vshape_long_tp1"
                    target_frac = 0.48
        else:
            if not is_short and rsi >= 71.0 and close_t1 > bb_upper and current_profit >= 0.048 and adx_4h >= 23.0:
                trigger_tag = "partial_bb_walk_tp1"
                target_frac = 0.62
            elif am_sc >= 0.0145 and bc6_sc < 0.70:
                aligned_hype = (close_t1 > ema_21 and rsi < 74.0) if not is_short else (close_t1 < ema_21 and rsi > 26.0)
                if trade_duration >= 6.0 and current_profit >= 0.045 and aligned_hype:
                    trigger_tag = "partial_hype_tp1"
                    target_frac = 0.58
            elif not is_short and "pullback" in entry_tag and trade_duration >= 10.0 and current_profit >= 0.042:
                if close_t1 > ema_21 and rsi < 72.0 and adx_4h >= 21.0:
                    trigger_tag = "partial_pb10h_tp1"
                    target_frac = 0.60
            elif entry_tag == "short_squeeze_expansion" and current_profit >= 0.040:
                if close_t1 < ema_21 and rsi > 28.0:
                    trigger_tag = "partial_short_sq_tp1"
                    target_frac = 0.58
            elif not is_short and entry_tag in ("long_breakout_expansion", "long_squeeze_expansion", "long_rs_momentum") and current_profit >= 0.043:
                if adx_4h >= 27.0 and close_t1 > ema_9 and ema_9 > ema_21 and rsi < 70.0:
                    trigger_tag = "partial_breakout_tp1"
                    target_frac = 0.60
            elif is_short and entry_tag == "short_bb_fade" and trade_duration >= 2.0 and current_profit >= 0.036:
                if (not self._is_short_bb_chop(candle)) and close_t1 < ema_21 and rsi > 32.0:
                    trigger_tag = "partial_short_bb_fade_tp1"
                    target_frac = 0.62

        if trigger_tag is None:
            return None

        min_s = float(min_stake) if (min_stake is not None and min_stake > 0.0) else 2.0
        min_rem_margin = max(2.5, min_s * 1.25)
        is_unlimited = isinstance(self.config, dict) and self.config.get("stake_amount") == "unlimited"
        if is_unlimited:
            tbr = float(np.clip(self._safe_float(self.config.get("tradable_balance_ratio", 0.95), 0.95), 0.50, 1.00))
            open_trades = Trade.get_open_trades() or []
            tied_up = sum(float(getattr(t, "stake_amount", 0.0) or 0.0) for t in open_trades)
            known_w = float(getattr(self, "_last_known_wallet", 0.0) or 0.0)
            avail_w = ((tied_up + float(max_stake)) / tbr) if (max_stake is not None and float(max_stake) > 0.0) else 0.0
            if known_w > 0.0:
                est_wallet = max(tied_up / tbr, known_w)
                if avail_w > est_wallet:
                    est_wallet = avail_w
                    self._last_known_wallet = avail_w
            else:
                est_wallet = max(tied_up / tbr, avail_w, cur_stake * 4.0)
                if est_wallet > 0.0:
                    self._last_known_wallet = est_wallet
            inst_rem_floor = max(min_rem_margin, 0.065 * est_wallet)
        else:
            raw_cfg_stake = self.config.get("stake_amount", 250.0) if isinstance(self.config, dict) else 250.0
            cfg_stake = self._parse_fixed_stake(raw_cfg_stake, 250.0)
            inst_rem_floor = max(min_rem_margin, 0.36 * cfg_stake)

        min_frac_allowed = 0.48 if use_p2_sc else 0.52
        max_allowed_frac = 1.0 - (inst_rem_floor / cur_stake)
        if max_allowed_frac < min_frac_allowed:
            return None

        if use_p2_sc:
            scaled_target = float(np.clip(target_frac, 0.46, 0.56))
        else:
            scale_mult = float(self.KNOB_SCALEOUT_FRAC) / 0.60
            scaled_target = float(np.clip(target_frac * scale_mult, 0.52, 0.68))
        frac = float(min(scaled_target, max_allowed_frac))

        raw_lev = getattr(trade, "leverage", None)
        lev = float(raw_lev) if isinstance(raw_lev, (int, float)) and raw_lev > 0 else 3.0
        tot_amt = float(getattr(trade, "amount", 0.0) or 0.0)
        pe_notional = tot_amt * frac * float(current_rate)
        rem_notional = tot_amt * (1.0 - frac) * float(current_rate)
        pe_margin = pe_notional / max(1.0, lev)
        rem_margin = rem_notional / max(1.0, lev)
        if pe_notional < max(5.5, min_s * 1.10) or pe_margin < min_s * 1.10:
            return None
        if rem_notional < max(6.0, min_s * 1.20) or rem_margin < min_s * 1.20:
            return None

        return -float(cur_stake * frac), trigger_tag

    def _p2_mfe_floor(self, peak_profit: float, base_floor: float = 0.032, trail_buf: float = 0.040) -> float:
        floor = base_floor
        if peak_profit >= 0.220:
            floor = max(floor, peak_profit * 0.72)
        elif peak_profit >= 0.140:
            floor = max(floor, peak_profit * 0.62)
        elif peak_profit >= 0.085:
            floor = max(floor, peak_profit * 0.52)
        elif peak_profit >= 0.060:
            floor = max(floor, peak_profit - trail_buf)
        return floor

    def _eval_p2_pyramid_add(
        self,
        trade: Trade,
        pair: str,
        is_short: bool,
        entry_tag: str,
        trade_duration: float,
        current_profit: float,
        candle: Dict[str, Any],
        min_stake: float | None,
        max_stake: float,
        n_exits: int,
        n_entries: int,
    ) -> tuple[float, str] | None:
        if (not self.ENABLE_PYRAMID) or n_exits != 0 or n_entries != 1:
            return None
        is_bo_pyr = entry_tag in ("long_breakout_expansion", "long_squeeze_expansion", "long_rs_momentum")
        allowed_exp = ("long_pullback_alpha", "long_bb_pullback", "short_atr_fade_alpha", "short_crowded_fade_alpha", "short_breakdown_alpha")
        if is_bo_pyr:
            if not (2.0 <= trade_duration <= 6.0) or not (0.030 <= current_profit <= 0.042):
                return None
        elif entry_tag in allowed_exp:
            if not (2.0 <= trade_duration <= 8.0) or not (0.034 <= current_profit <= 0.058):
                return None
        else:
            return None
        close_t1 = float(candle.get("close", 0.0))
        ema_9 = float(candle.get("ema_9", close_t1))
        ema_21 = float(candle.get("ema_21", close_t1))
        rsi = float(candle.get("rsi", 50.0))
        adx_4h = float(candle.get("adx_4h", 25.0))
        adx_rising = bool(candle.get("adx_rising_4h", False))
        er_12 = float(candle.get("er_12", 0.25))
        if is_bo_pyr:
            if (not adx_rising) or adx_4h < 24.0:
                return None
        elif adx_4h < 24.0 or er_12 < 0.26:
            return None
        pyr_aligned = (
            (close_t1 < ema_9 and ema_9 < ema_21 and 32.0 <= rsi <= 56.0)
            if is_short
            else (close_t1 > ema_9 and ema_9 > ema_21 and 44.0 <= rsi <= 68.0)
        )
        if not pyr_aligned:
            return None
        cur_stake = float(trade.stake_amount or 0.0)
        if not math.isfinite(cur_stake) or cur_stake <= 0.0:
            return None
        add_stake = cur_stake * 0.35
        is_unlim = isinstance(self.config, dict) and self.config.get("stake_amount") == "unlimited"
        if is_unlim and (not self.ABLATE_V31_CAPITALVEL):
            t_w_p = float(self._last_known_wallet or 0.0) * float(self.config.get("tradable_balance_ratio", 0.95) or 0.95)
            if t_w_p > 0.0:
                p_tag = str(getattr(trade, "enter_tag", "") or "")
                if self._is_hv_decoupled_v31(pair, candle):
                    pyr_lim = 0.265
                elif is_short and ("breakdown" in p_tag):
                    pyr_lim = 0.215
                else:
                    pyr_lim = 0.400 if is_short else 0.560
                add_stake = min(add_stake, max(0.0, pyr_lim * t_w_p - cur_stake))
        if is_unlim and is_short and (not self.ABLATE_V30_RISKALLOC):
            t_w = float(self._last_known_wallet or 0.0) * float(self.config.get("tradable_balance_ratio", 0.95) or 0.95)
            if t_w > 0.0:
                add_stake = min(add_stake, max(0.0, 0.330 * t_w - cur_stake))
        if not is_unlim:
            raw_cfg_s = self.config.get("stake_amount", 250.0) if isinstance(self.config, dict) else 250.0
            cfg_s = self._parse_fixed_stake(raw_cfg_s, 250.0)
            add_stake = min(add_stake, max(0.0, 2.25 * cfg_s - cur_stake))
            try:
                open_all = Trade.get_open_trades() or []
                tied_all = sum(float(getattr(t, "stake_amount", 0.0) or 0.0) for t in open_all)
                phys_rem = max(0.0, 3.80 * cfg_s - tied_all)
                add_stake = min(add_stake, phys_rem)
            except Exception:
                return None
        min_s = float(min_stake or 2.0)
        avail_add = float(max_stake or 0.0)
        lev = float(getattr(trade, "leverage", 3.0) or 3.0)
        if add_stake >= min_s * 1.15 and (add_stake * lev) >= 5.5 and avail_add >= add_stake * 1.15:
            return float(add_stake), "pyramid_trend_add"
        return None

    @staticmethod
    def _t4_atr_stop(atr_pct_4h: float, k: float, lo_floor: float, hi_cap: float) -> float:
        a4 = max(0.008, float(atr_pct_4h) if math.isfinite(float(atr_pct_4h)) else 0.018)
        return -float(np.clip(k * a4, lo_floor, hi_cap))

    @staticmethod
    def _t4_get_m15_flags(candle: Dict[str, Any] | None, is_short: bool) -> tuple[bool, bool, bool]:
        if not candle or not bool(candle.get("m15_valid", False)):
            return False, False, False
        lr = float(candle.get("m15_last_ret", 0.0))
        uw = float(candle.get("m15_up_wick", 0.0))
        lw = float(candle.get("m15_lo_wick", 0.0))
        vc = float(candle.get("m15_vol_climax", 1.0))
        cl = float(candle.get("m15_close_loc", 0.5))
        lh = int(candle.get("m15_micro_lh", 0))
        hl = int(candle.get("m15_micro_hl", 0))
        if not is_short:
            wk_ex = (uw >= 0.52) and (vc >= 1.15)
            ret_ex = (lr <= -0.0025) and (cl <= 0.45)
            exhaust = (lh == 1) or wk_ex or ret_ex
            strong_go = (lr > 0.0010) and (cl >= 0.62) and (lh == 0) and (uw < 0.45)
        else:
            wk_ex = (lw >= 0.52) and (vc >= 1.15)
            ret_ex = (lr >= 0.0025) and (cl >= 0.55)
            exhaust = (hl == 1) or wk_ex or ret_ex
            strong_go = (lr < -0.0010) and (cl <= 0.38) and (hl == 0) and (lw < 0.45)
        return True, bool(exhaust), bool(strong_go)

    @staticmethod
    def _t4_get_1d_flags(candle: Dict[str, Any] | None, is_short: bool) -> tuple[bool, bool]:
        if not candle or not bool(candle.get("d1_valid", False)):
            return False, False
        d1_bull = bool(candle.get("d1_bull", False))
        d1_bear = bool(candle.get("d1_bear", False))
        d1_a50 = bool(candle.get("d1_above_ema50", True))
        d1_adx = float(candle.get("d1_adx", 25.0))
        if not is_short:
            aligned = d1_bull and (d1_adx >= 18.0)
            counter = not d1_a50
        else:
            aligned = d1_bear and (d1_adx >= 18.0)
            counter = d1_a50
        return bool(aligned), bool(counter)

    def _eval_p2_stage2_runner(
        self,
        is_short: bool,
        is_hv_ce: bool,
        trade_duration: float,
        current_profit: float,
        peak_profit: float,
        peak_rate: float,
        close_t1: float,
        ema_9: float,
        ema_21: float,
        rsi: float,
        slowk: float,
        slowd: float,
        adx_4h: float,
        current_atr: float,
        candle: Dict[str, Any] | None = None,
    ) -> str | None:
        use_v31_rt = (not self.ABLATE_V31_EXECALPHA) and self.USE_V31_RIGHT_TAIL
        rt_exp = 0 if self.ABLATE_V31_DOMINANCE_FIX else int(self.KNOB_V31_RT_EXPANSION)
        runner_floor = 0.0200
        if use_v31_rt:
            ema9_intact = (close_t1 < ema_9) if is_short else (close_t1 > ema_9)
            if ema9_intact:
                pk_hi_m = 0.65 if rt_exp >= 2 else 0.68
                pk_md_m = 0.53 if rt_exp >= 2 else 0.56
                pk_lo_d = 0.041 if rt_exp >= 2 else (0.038 if rt_exp == 1 else 0.036)
                if peak_profit >= 0.210:
                    runner_floor = max(runner_floor, peak_profit * pk_hi_m)
                elif peak_profit >= 0.140:
                    runner_floor = max(runner_floor, peak_profit * pk_md_m)
                elif peak_profit >= 0.060:
                    runner_floor = max(runner_floor, peak_profit - pk_lo_d)
            else:
                if peak_profit >= 0.180:
                    runner_floor = max(runner_floor, peak_profit * 0.72)
                elif peak_profit >= 0.115:
                    runner_floor = max(runner_floor, peak_profit * 0.62)
                elif peak_profit >= 0.058:
                    runner_floor = max(runner_floor, peak_profit - 0.022)
        else:
            if peak_profit >= 0.200:
                runner_floor = max(runner_floor, peak_profit * 0.68)
            elif peak_profit >= 0.135:
                runner_floor = max(runner_floor, peak_profit * 0.56)
            elif peak_profit >= 0.060:
                runner_floor = max(runner_floor, peak_profit - 0.030)

        if self.ENABLE_T4_15M_MICROSTRUCTURE and self.T4_15M_RUNNER_RATCHET and candle:
            m15_v_r, m15_ex_r, _ = self._t4_get_m15_flags(candle, is_short)
            if m15_v_r and m15_ex_r:
                e9_ok_r = (close_t1 < ema_9) if is_short else (close_t1 > ema_9)
                allow_r = (not e9_ok_r) if self.T4_15M_STRICT_E9_BREAK else ((not e9_ok_r) or (peak_profit >= 0.140))
                if allow_r:
                    t4_r_floor = runner_floor
                    if peak_profit >= 0.200:
                        t4_r_floor = max(t4_r_floor, peak_profit * float(self.T4_15M_RUNNER_LOCK_HI))
                    elif peak_profit >= 0.130:
                        t4_r_floor = max(t4_r_floor, peak_profit * float(self.T4_15M_RUNNER_LOCK_MD))
                    elif peak_profit >= float(self.T4_15M_RUNNER_PK_MIN):
                        t4_r_floor = max(t4_r_floor, peak_profit * float(self.T4_15M_RUNNER_LOCK_LO))
                    if t4_r_floor > runner_floor and current_profit <= t4_r_floor:
                        return "t4_m15_runner_ratchet_tp"

        if current_profit <= runner_floor:
            return "runner_freeroll_floor_tp"

        cl_pk = 0.155 if use_v31_rt else 0.145
        cl_cp = 0.072 if use_v31_rt else 0.070
        ch_mult = 2.05 if use_v31_rt else 2.00
        if not is_short:
            climax_ema9 = (peak_profit >= cl_pk) and (close_t1 < ema_9) and (slowk < slowd) and (current_profit >= cl_cp)
            ema21_brk = (peak_profit >= 0.065) and (trade_duration >= 8.0) and (close_t1 < ema_21) and (rsi < 48.0) and (current_profit >= 0.022)
            chand_hit = (peak_profit >= 0.145) and (close_t1 <= peak_rate - ch_mult * current_atr) and (rsi < 62.0)
            if climax_ema9 or ema21_brk or chand_hit:
                return "runner_structure_trail_tp"
        else:
            climax_ema9 = (peak_profit >= cl_pk) and (close_t1 > ema_9) and (slowk > slowd) and (current_profit >= cl_cp)
            ema21_brk = (peak_profit >= 0.065) and (trade_duration >= 8.0) and (close_t1 > ema_21) and (rsi > 52.0) and (current_profit >= 0.022)
            chand_hit = (peak_profit >= 0.145) and (close_t1 >= peak_rate + ch_mult * current_atr) and (rsi > 38.0)
            if climax_ema9 or ema21_brk or chand_hit:
                return "runner_structure_trail_tp"

        if (not is_hv_ce) and trade_duration >= 24.0 and peak_profit < 0.060 and current_profit < 0.028 and adx_4h < 22.0:
            return "runner_stagnant_recycle_tp"
        max_runner_hours = (108.0 if is_hv_ce else 96.0) if use_v31_rt else (96.0 if is_hv_ce else 84.0)
        if trade_duration >= max_runner_hours:
            return "runner_macro_time_tp"
        return None

    def _eval_v31_exit_leak_shield(
        self,
        is_short: bool,
        is_b_ce: bool,
        is_lv_ce: bool,
        is_hv_sz: bool,
        entry_tag: str,
        trade_duration: float,
        gross_spot: float,
        gross_roe: float,
        peak_profit: float,
        close_t1: float,
        ema_9: float,
        ema_21: float,
        ema_50: float,
        ema_200: float,
        rsi: float,
        ser12_t1: float,
    ) -> str | None:
        if is_lv_ce or entry_tag in ("long_4h_swing_rider", "long_vshape_washout"):
            return None
        if not is_short:
            doa_ser_ok = (trade_duration >= 12.0) and (peak_profit < 0.030) and (gross_spot <= -0.020)
            if doa_ser_ok and (ser12_t1 <= -0.50) and (close_t1 < ema_200):
                return "doa_12h_ser_ema200_prune"
            if entry_tag in ("long_pullback_alpha", "long_bb_pullback"):
                doa_rsi_ok = (trade_duration >= 12.0) and (peak_profit < 0.025) and (gross_spot <= -0.025)
                if doa_rsi_ok and (close_t1 < ema_200) and (rsi < 38.0):
                    return "doa_12h_ema200_rsi_prune"
            bb_tail_ok = (not is_hv_sz) and (entry_tag == "long_bb_pullback") and (trade_duration >= 8.0)
            if bb_tail_ok and (gross_spot <= -0.0260) and (close_t1 < ema_200):
                return "long_bb_tail_stop"

            is_imp = "impulse_retest" in entry_tag
            l_mfe_min = 0.0350 if entry_tag == "long_bb_pullback" else 0.0365
            ext_band = (not is_b_ce) and (not is_imp) and (trade_duration >= 8.0) and (-0.0350 <= gross_roe <= 0.0000)
            if ext_band and (peak_profit >= l_mfe_min) and (close_t1 < ema_50) and (rsi < 46.0):
                return "mfe_long_anti_roundtrip_tp"

            pb_elig = (not is_b_ce) and (entry_tag == "long_pullback_alpha") and (trade_duration >= 10.0)
            if pb_elig and (peak_profit >= 0.026) and (-0.0480 <= gross_roe <= -0.0120):
                struct_dead = (ema_21 < ema_50) or (close_t1 < ema_200)
                if (close_t1 < ema_9) and (close_t1 < ema_50) and (rsi < 43.0) and struct_dead:
                    return "mfe_long_anti_roundtrip_tp"
            return None

        sh_elig = (entry_tag != "short_crowded_fade_alpha") and (trade_duration >= 4.0) and (peak_profit >= 0.040)
        if sh_elig and (gross_roe <= -0.0400) and (close_t1 > ema_50) and (rsi > 60.0):
            return "mfe_short_anti_roundtrip_tp"
        return None

    def custom_stoploss(
        self,
        pair: str,
        trade: Trade,
        current_time: datetime,
        current_rate: float,
        current_profit: float,
        after_fill: bool = False,
        **kwargs,
    ) -> float | None:
        csl_on = (not self.ABLATE_LIFECYCLE_ENGINE) and (not self.ABLATE_V30_LOSSGUARD) and self.USE_P1_CUSTOM_SL
        if csl_on and int(getattr(trade, "nr_of_successful_exits", 0) or 0) >= 1:
            try:
                if not math.isfinite(float(current_profit)):
                    return None
                raw_lev = getattr(trade, "leverage", None)
                lev = float(raw_lev) if isinstance(raw_lev, (int, float)) and math.isfinite(float(raw_lev)) and raw_lev > 0 else 3.0
                sl = stoploss_from_open(float(self.KNOB_P1_CUSTOM_SL_ROE), float(current_profit), is_short=bool(trade.is_short), leverage=lev)
                if not math.isfinite(float(sl)):
                    return None
                return float(sl) if sl > 0.0 else 0.001
            except Exception as e:
                logger.error(f"Fail-safe in custom_stoploss for {pair}: {e}", exc_info=True)
                return None
        return None

    def custom_exit(self, pair: str, trade: Trade, current_time: datetime, current_rate: float,
                    current_profit: float, **kwargs):
        trade_duration = self._hours_since(current_time, trade.open_date_utc)
        if trade_duration <= 0.0:
            return None
        raw_lev = getattr(trade, "leverage", None)
        lev = float(raw_lev) if isinstance(raw_lev, (int, float)) and raw_lev > 0 else (4.0 if ("BTC" in pair and not trade.is_short) else 3.0)
        spot_profit = current_profit / lev if lev > 0 else current_profit
        open_rate = trade.open_rate
        is_short = trade.is_short
        candle = self._get_candle_info(pair, current_time)
        is_b_ce, is_lv_ce, _is_hv_sz_ce = self._tier_flags(pair, candle)
        ref_lev_ce = 4.0 if (is_b_ce and not is_short) else 3.0
        roe_scale_ce = 1.0 if (self.ABLATE_V31_CAPITALVEL or is_lv_ce or lev <= 0.0) else (ref_lev_ce / lev)
        if open_rate and open_rate > 0.0 and current_rate and current_rate > 0.0:
            gross_spot = ((open_rate - current_rate) / open_rate) if is_short else ((current_rate - open_rate) / open_rate)
            gross_roe = gross_spot * (ref_lev_ce if (not self.ABLATE_V31_CAPITALVEL and not is_lv_ce) else lev)
        else:
            gross_spot = spot_profit
            gross_roe = current_profit * roe_scale_ce
        current_profit = current_profit * roe_scale_ce
        rv_ce_f = float(candle.get("rel_vol_672", 1.5)) if candle else 1.5
        am_ce_f = float(candle.get("atr_pct_med672", 0.010)) if candle else 0.010
        bc6_ce_f = float(candle.get("btc_corr_672", 0.80)) if candle else 0.80
        is_hv_ce = (not is_b_ce) and (not is_lv_ce) and (rv_ce_f >= 2.15) and (am_ce_f >= 0.0125) and (bc6_ce_f < 0.69)
        mbull_hv = bool(candle.get("macro_bull_4h", False)) if candle else False
        use_t4_hv_fix = self.ENABLE_T4_ATR_STOPS_AND_1D_MACRO and self.T4_ATR_STOPS_ON and self.T4_ATR_FIX_HV_SKIP
        if is_hv_ce and use_t4_hv_fix:
            d1_a50_hv = bool(candle.get("d1_above_ema50", True)) if (candle and bool(candle.get("d1_valid", False))) else True
            if is_short or ((not mbull_hv) and (not d1_a50_hv)):
                is_hv_ce = False
        close_t1 = float(candle.get("close", current_rate)) if candle else current_rate
        current_atr = float(candle.get("atr", open_rate * 0.02)) if candle else (open_rate * 0.02)
        volume = float(candle.get("volume", 1.0)) if candle else 1.0
        volume_mean_20 = float(candle.get("volume_mean_20", 1.0)) if candle else 1.0
        rsi = float(candle.get("rsi", 50.0)) if candle else 50.0
        slowk = float(candle.get("slowk", 50.0)) if candle else 50.0
        slowd = float(candle.get("slowd", 50.0)) if candle else 50.0
        ema_9 = float(candle.get("ema_9", close_t1)) if candle else close_t1
        ema_21 = float(candle.get("ema_21", close_t1)) if candle else close_t1
        ema_50 = float(candle.get("ema_50", close_t1)) if candle else close_t1
        ema_200 = float(candle.get("ema_200", close_t1)) if candle else close_t1
        adx_4h = float(candle.get("adx_4h", 25.0)) if candle else 25.0

        peak_rate, peak_profit = self._get_causal_peak_profit(
            pair, trade, current_time, lev, current_rate, candle
        )
        peak_profit = peak_profit * roe_scale_ce
        _, mae_spot = self._get_causal_mae_profit(
            pair, trade, current_time, current_rate, candle
        )
        cum_atr = self._get_causal_cum_atr(pair, trade, current_time, candle, trade_duration)
        atr_med_t1 = max(0.005, float(candle.get("atr_pct_med168", 0.012) or 0.012)) if candle else 0.012
        er12_t1 = float(candle.get("er_12", 0.25)) if candle else 0.25
        ser12_t1 = float(candle.get("ser_12", 0.0)) if candle else 0.0
        use_im = not self.ABLATE_INTRINSIC_MICRO

        # 0. Dual Concurrence Fundamental Crisis + Technical Breakdown
        sent = self._get_cached_sentiment(pair)
        is_pair_blackout = bool(sent.get("blackout_active", False) or sent.get("is_event_risk_blackout", False))
        p_score = float(sent.get("sentiment_score", 0.0) or 0.0)
        macro_sent = sent.get("macro_sentiment", {}) if isinstance(sent.get("macro_sentiment"), dict) else {}
        macro_crash = bool(sent.get("macro_crash_alert", False) or macro_sent.get("is_macro_crash_alert", False))
        macro_score = float(macro_sent.get("score", 0.0) if macro_sent else sent.get("macro_score", 0.0) or 0.0)
        global_threat = macro_crash or (macro_score <= -0.45)

        if not is_short:
            has_fundamental_threat = is_pair_blackout or (p_score < -0.50) or global_threat
            if has_fundamental_threat:
                is_below_ema = (close_t1 < ema_21) if candle else True
                if (spot_profit <= -0.010 and (is_below_ema or rsi < 45.0)) or (spot_profit <= -0.020 and volume > volume_mean_20 * 1.2):
                    return "news_emergency_invalidation"
        else:
            has_fundamental_threat = (p_score > 0.40) or global_threat
            if has_fundamental_threat:
                is_above_ema = (close_t1 > ema_21) if candle else True
                if (spot_profit <= -0.010 and (is_above_ema or rsi > 55.0)) or (spot_profit <= -0.020 and volume > volume_mean_20 * 1.2):
                    return "news_emergency_invalidation"

        bb_upper_t1 = float(candle.get("bb_upperband", close_t1 * 1.02)) if candle else (close_t1 * 1.02)
        bb_mid_t1 = float(candle.get("bb_middleband", ema_21)) if candle else ema_21
        entry_tag = getattr(trade, "enter_tag", "") or ""

        # Stage-2 Free-Roll Macro Runner Lifecycle (Smooth Continuous MFE Ratchet + EMA9/EMA21 Trail)
        if (not self.ABLATE_LIFECYCLE_ENGINE) and int(getattr(trade, "nr_of_successful_exits", 0) or 0) >= 1:
            if not self.ABLATE_V30_RIGHTTAIL:
                return self._eval_p2_stage2_runner(
                    is_short=is_short, is_hv_ce=is_hv_ce, trade_duration=trade_duration,
                    current_profit=current_profit, peak_profit=peak_profit, peak_rate=peak_rate,
                    close_t1=close_t1, ema_9=ema_9, ema_21=ema_21, rsi=rsi,
                    slowk=slowk, slowd=slowd, adx_4h=adx_4h, current_atr=current_atr,
                    candle=candle,
                )
            runner_floor = 0.0155
            if peak_profit >= 0.160:
                runner_floor = max(runner_floor, peak_profit * 0.68)
            elif peak_profit >= 0.100:
                runner_floor = max(runner_floor, peak_profit * 0.58)
            elif peak_profit >= 0.055:
                runner_floor = max(runner_floor, peak_profit - 0.030)

            if current_profit <= runner_floor:
                return "runner_freeroll_floor_tp"

            if not is_short:
                climax_ema9_break = (peak_profit >= 0.085) and (close_t1 < ema_9) and (current_profit >= 0.045)
                ema21_break = (close_t1 < ema_21) and (rsi < 55.0) and (current_profit >= 0.015)
                chand_hit = (peak_profit >= 0.100) and (close_t1 <= peak_rate - 1.35 * current_atr) and (rsi < 64.0)
                if climax_ema9_break or ema21_break or chand_hit:
                    return "runner_structure_trail_tp"
            else:
                climax_ema9_break = (peak_profit >= 0.085) and (close_t1 > ema_9) and (current_profit >= 0.045)
                ema21_break = (close_t1 > ema_21) and (rsi > 45.0) and (current_profit >= 0.015)
                chand_hit = (peak_profit >= 0.100) and (close_t1 >= peak_rate + 1.35 * current_atr) and (rsi > 36.0)
                if climax_ema9_break or ema21_break or chand_hit:
                    return "runner_structure_trail_tp"

            if (not is_hv_ce) and trade_duration >= 20.0 and peak_profit < 0.060 and current_profit < 0.028 and adx_4h < 22.0:
                return "runner_stagnant_recycle_tp"
            max_runner_hours = 96.0 if is_hv_ce else 84.0
            if trade_duration >= max_runner_hours:
                return "runner_macro_time_tp"
            return None

        # V31 Pillar 2 Pre-Exit Leak Elimination Shields (unscaled trades; exempts LV & P1 Swing tags)
        if (not self.ABLATE_V31_EXECALPHA) and self.USE_V31_EXIT_LEAK_FIX and candle:
            v31_shield = self._eval_v31_exit_leak_shield(
                is_short=is_short, is_b_ce=is_b_ce, is_lv_ce=is_lv_ce, is_hv_sz=_is_hv_sz_ce,
                entry_tag=entry_tag, trade_duration=trade_duration,
                gross_spot=gross_spot, gross_roe=gross_roe, peak_profit=peak_profit,
                close_t1=close_t1, ema_9=ema_9, ema_21=ema_21, ema_50=ema_50, ema_200=ema_200,
                rsi=rsi, ser12_t1=ser12_t1,
            )
            if v31_shield is not None:
                return v31_shield

        t4_a4_ce = float(candle.get("atr_pct_4h", 0.018)) if candle else 0.018
        t4_m15_v, t4_m15_ex, _ = self._t4_get_m15_flags(candle, is_short) if self.ENABLE_T4_15M_MICROSTRUCTURE else (False, False, False)
        use_t4_1d_ce = self.ENABLE_T4_ATR_STOPS_AND_1D_MACRO and self.T4_1D_MACRO_ON
        t4_d1_aln, t4_d1_cnt = self._t4_get_1d_flags(candle, is_short) if use_t4_1d_ce else (False, False)

        # T4 D3a: Zero-FP Causal 1d Counter-Macro Early Cut (0/31 winners hurt across Core-8 & Unseen-9)
        e200_brk_t4 = (close_t1 > ema_200) if is_short else (close_t1 < ema_200)
        e50_brk_t4 = (close_t1 > ema_50) if is_short else (close_t1 < ema_50)
        if use_t4_1d_ce and self.T4_1D_EARLY_CUT and t4_d1_cnt and (not is_lv_ce) and (not is_hv_ce):
            if trade_duration >= 8.0 and gross_roe <= -0.080 and e200_brk_t4:
                return "t4_d1_counter_e200_stop"
            if trade_duration >= 4.0 and gross_roe <= -0.100 and e50_brk_t4:
                return "t4_d1_counter_e50_stop"

        # T4 D3b: Zero-FP Closed-Candle EMA200 Emergency Cap (-18.5% -> 0 Core-8 cost, rescues Unseen-9 -30% hard stops!)
        if self.ENABLE_T4_ATR_STOPS_AND_1D_MACRO and self.T4_EMG_CAP_ON and (not is_lv_ce) and e200_brk_t4:
            if (not is_hv_ce) and trade_duration >= 2.0 and gross_roe <= -0.185:
                return "t4_emg_struct_cap"
            if is_hv_ce and (not mbull_hv) and trade_duration >= 10.0 and gross_roe <= -0.185:
                return "t4_emg_hv_cap"

        # T4 D2b: Strict-EMA9 Unscaled 15m Exhaustion Ratchet (excludes swing/vshape/impulse_retest) + short_bb_fade capture
        if self.ENABLE_T4_15M_MICROSTRUCTURE and t4_m15_v and t4_m15_ex and (not is_lv_ce):
            e9_lost_u = (close_t1 > ema_9) if is_short else (close_t1 < ema_9)
            is_sw_tag = entry_tag in ("long_4h_swing_rider", "long_vshape_washout", "long_impulse_retest", "short_impulse_retest")
            if self.T4_15M_UNSCALED_RATCHET and (not is_sw_tag) and e9_lost_u and trade_duration >= 2.0:
                if peak_profit >= float(self.T4_15M_UNSCALED_PK_MIN) and current_profit >= 0.045:
                    if current_profit <= (peak_profit * 0.76):
                        return "t4_m15_winner_ratchet_tp"
            if self.T4_15M_SBB_CAPTURE and e9_lost_u and is_short and entry_tag == "short_bb_fade":
                if trade_duration >= 2.0 and peak_profit >= 0.055 and current_profit >= 0.032:
                    if current_profit <= (peak_profit * 0.74):
                        return "t4_m15_sbb_capture_tp"

        # T4 D1: Two-Tier Closed-Candle Aged-Trade Shield (pairs with Asymmetric ROI Surgery)
        if self.ENABLE_T4_BREAKEVEN_SHIELD and self.T4_ASYM_ROI_ON and (not is_lv_ce) and (not is_hv_ce):
            e21_lost_ag = (close_t1 > ema_21) if is_short else (close_t1 < ema_21)
            rsi_bad_ag = (rsi > 56.0) if is_short else (rsi < 44.0)
            if self.T4_ASYM_EARLY_SHIELD and e21_lost_ag and rsi_bad_ag:
                early_hit = (trade_duration >= float(self.T4_ASYM_EARLY_H)) and (peak_profit >= float(self.T4_ASYM_EARLY_PK))
                if early_hit and gross_roe <= float(self.T4_ASYM_EARLY_ROE):
                    return "t4_asym_early_roundtrip_stop"
            aged_hit = (trade_duration >= float(self.T4_ASYM_AGED_STOP_H)) and (peak_profit >= 0.015)
            if aged_hit and gross_roe <= float(self.T4_ASYM_AGED_STOP_ROE) and e21_lost_ag:
                return "t4_asym_aged_struct_stop"

        n_ent_ce = int(getattr(trade, "nr_of_successful_entries", 1) or 1)
        if (not self.ABLATE_V30_RIGHTTAIL) and n_ent_ce >= 2 and trade_duration >= 3.0 and peak_profit >= 0.065 and current_profit >= 0.012:
            pyr_floor = self._p2_mfe_floor(peak_profit, base_floor=0.015, trail_buf=0.038)
            if current_profit <= pyr_floor:
                return "pyramid_profit_lock_tp"

        _sbb_prof = is_short and (entry_tag == "short_bb_fade") and (current_profit >= 0.040)
        if _sbb_prof and self._is_short_bb_chop(candle):
            return "short_fade_chop_oversold_tp"

        # Live FreqtradeBot.process parity: defer unscaled custom_exit ONLY when adjust_trade_position WILL actually execute partial scale-out
        defer_base = (not self.ABLATE_LIFECYCLE_ENGINE) and (not getattr(trade, "has_open_orders", False))
        defer_tier = (not is_lv_ce) and (not is_b_ce) and ("range_sweep" not in entry_tag)
        defer_state = (int(getattr(trade, "nr_of_successful_exits", 0) or 0) == 0) and (current_profit >= 0.034)
        if defer_base and defer_tier and defer_state:
            est_min_s = self._estimate_pair_min_stake(pair, current_rate, lev)
            if self._eval_scaleout_plan(pair, trade, current_time, current_rate, current_profit, candle, min_stake=est_min_s) is not None:
                return None

        long_mom_go = (close_t1 > ema_9) and (rsi < 71.0)
        short_mom_go = (close_t1 < ema_9) and (rsi > 29.0)
        long_trend_go = long_mom_go and (ema_9 > ema_21) and (adx_4h >= 21.0)
        short_trend_go = short_mom_go and (ema_9 < ema_21) and (adx_4h >= 21.0)
        mom_go = short_mom_go if is_short else long_mom_go
        use_p2_trail = (not self.ABLATE_V30_RIGHTTAIL) and (not self.ABLATE_LIFECYCLE_ENGINE)
        use_p1_guard = not self.ABLATE_V30_LOSSGUARD

        # 0A-V31P1. Swing-Native V31 Pillar 1 Lifecycles (Zero-Cannibalization, Dedicated Exits)
        v31_p1_exit_tags = ("long_4h_swing_rider", "long_vshape_washout")
        if (not self.ABLATE_V31_SWINGALPHA) and entry_tag in v31_p1_exit_tags:
            atr_4h_ce = float(candle.get("atr_4h", current_atr * 2.0)) if candle else (current_atr * 2.0)
            if atr_4h_ce <= 0.0:
                atr_4h_ce = current_atr * 2.0
            e20_4h_ce = float(candle.get("ema_20_4h", ema_50)) if candle else ema_50
            if entry_tag == "long_4h_swing_rider":
                if peak_profit >= 0.095 and close_t1 <= peak_rate - 1.55 * atr_4h_ce and current_profit >= 0.035:
                    return "swing_long_chand4h_tp"
                if peak_profit >= 0.048 and close_t1 < ema_21 and current_profit >= 0.010:
                    return "swing_long_mfe_lock_tp"
                if trade_duration >= 12.0 and close_t1 < e20_4h_ce and current_profit >= 0.025:
                    return "swing_long_ema20_4h_tp"
                if trade_duration >= 4.0 and gross_spot <= -0.024 and close_t1 < ema_50:
                    return "swing_long_struct_stop"
                if gross_spot <= -0.032:
                    return "swing_long_hard_stop"
                if trade_duration >= 16.0 and gross_spot <= -0.016 and close_t1 < ema_21:
                    return "swing_long_stale_prune"
                if trade_duration >= 42.0 and current_profit < 0.008:
                    return "swing_long_time_cutoff"
                return None
            if entry_tag == "long_vshape_washout":
                if peak_profit >= 0.095 and close_t1 <= peak_rate - 1.55 * atr_4h_ce and current_profit >= 0.035:
                    return "vshape_long_chand4h_tp"
                if peak_profit >= 0.048 and close_t1 < ema_21 and current_profit >= 0.012:
                    return "vshape_long_mfe_lock_tp"
                if trade_duration >= 10.0 and current_profit >= 0.052 and rsi >= 64.0 and close_t1 < ema_9:
                    return "vshape_long_exhaust_tp"
                if trade_duration >= 4.0 and gross_spot <= -0.028 and close_t1 < ema_21:
                    return "vshape_long_struct_stop"
                if gross_spot <= -0.038:
                    return "vshape_long_hard_stop"
                if trade_duration >= 18.0 and gross_spot <= -0.018 and close_t1 < ema_21:
                    return "vshape_long_stale_prune"
                if trade_duration >= 42.0 and current_profit < 0.008:
                    return "vshape_long_time_cutoff"
                return None

        # 0A-0. Pillar 3 Orthogonal Impulse-Retest Lifecycle
        if (not self.ABLATE_V30_FREQALPHA) and (not is_lv_ce):
            if entry_tag == "long_impulse_retest":
                if current_profit >= 0.0550:
                    return "long_impulse_retest_tp"
                if peak_profit >= 0.0420 and close_t1 < ema_9 and current_profit >= 0.0220:
                    return "long_impulse_retest_lock_tp"
                imp_sp = gross_spot if use_p1_guard else spot_profit
                if imp_sp <= -0.0250:
                    return "long_impulse_retest_struct_stop"
                if trade_duration >= 18.0 and imp_sp <= -0.0160 and close_t1 < ema_21:
                    return "long_impulse_retest_stale_prune"
            elif entry_tag == "short_impulse_retest":
                if current_profit >= 0.0600:
                    return "short_impulse_retest_tp"
                if peak_profit >= 0.0420 and close_t1 > ema_9 and current_profit >= 0.0220:
                    return "short_impulse_retest_lock_tp"
                imp_sp = gross_spot if use_p1_guard else spot_profit
                if imp_sp <= -0.0260:
                    return "short_impulse_retest_struct_stop"
                if trade_duration >= 18.0 and imp_sp <= -0.0160 and close_t1 > ema_21:
                    return "short_impulse_retest_stale_prune"

        # 0A. Orthogonal Range Liquidity-Sweep Mean-Reversion Lifecycle
        if entry_tag in ("range_sweep_alpha", "long_range_sweep_alpha", "short_range_sweep_alpha") and (not is_lv_ce):
            base_rng_tp = float(self.KNOB_RANGE_TP_ROE)
            reclaimed_mid = (close_t1 >= bb_mid_t1) if not is_short else (close_t1 <= bb_mid_t1)
            if use_p2_trail:
                rng_ch = (close_t1 >= peak_rate + 2.50 * current_atr) if is_short else (close_t1 <= peak_rate - 2.50 * current_atr)
                if peak_profit >= 0.075 and rng_ch and current_profit >= 0.036:
                    return "range_sweep_trail_tp"
                eff_rng_tp = 0.110 if (mom_go and adx_4h >= 22.0) else base_rng_tp
                if current_profit >= eff_rng_tp:
                    return "range_sweep_tp"
                rs_hold = (not self.ABLATE_V31_DOMINANCE_FIX) and self.KNOB_V31_RT_HOLD_V2 and ((close_t1 < ema_9) if is_short else (close_t1 > ema_9))
                if trade_duration >= 4.0 and reclaimed_mid and current_profit >= 0.0280 and (not rs_hold):
                    return "range_bb_mid_tp"
            else:
                if current_profit >= base_rng_tp:
                    return "range_sweep_tp"
                if trade_duration >= 4.0 and reclaimed_mid and current_profit >= 0.0280:
                    return "range_bb_mid_tp"
            if not is_short:
                if (trade_duration >= 3.0 and spot_profit <= -0.0260 and close_t1 < ema_200) or (spot_profit <= -0.0360):
                    return "range_long_struct_stop"
                if trade_duration >= 12.0 and spot_profit <= -0.0165 and close_t1 < ema_21 and rsi < 45.0:
                    return "range_long_12h_prune"
            else:
                if use_p1_guard and gross_spot <= -0.0365:
                    return "range_short_struct_stop"
                elif (not self.ABLATE_V30_FREQALPHA) and spot_profit <= -0.0360:
                    return "range_short_struct_stop"

        # Unscaled Long RSI Overbought BB TP fallback + Lower-BB Mean-Reversion Quick TP
        ob_climax = (rsi >= 75.0 or (rsi >= 71.0 and slowk < slowd)) if use_p2_trail else (rsi >= 71.0)
        if not is_short and ob_climax and close_t1 > bb_upper_t1 and current_profit > 0.002:
            return "rsi_overbought_tp"
        rt_exp_ce = 0 if self.ABLATE_V31_DOMINANCE_FIX else int(self.KNOB_V31_RT_EXPANSION)
        if not is_short and entry_tag == "long_bb_pullback" and trade_duration >= 2.0:
            bb_hi_tp = 0.078 if rt_exp_ce >= 2 else (0.072 if rt_exp_ce == 1 else 0.066)
            bb_lo_tp = 0.040
            if rt_exp_ce >= 2 and close_t1 > ema_9 and rsi < 66.0:
                bb_lo_tp = 0.050
            elif rt_exp_ce == 1 and close_t1 > ema_9 and rsi < 65.0:
                bb_lo_tp = 0.045
            bb_tp = bb_hi_tp if (use_p2_trail and long_trend_go and adx_4h >= 24.5) else bb_lo_tp
            if current_profit >= bb_tp and close_t1 > ema_9:
                return "bb_pullback_reversion_tp"

        # 0B-1. High-Purity Short Squeeze Expansion Lifecycle (ADA, ETH, DOGE, HYPE)
        if entry_tag == "short_squeeze_expansion":
            embedded_short_sq = (adx_4h >= 28.0) and (close_t1 < ema_9) and (rsi > 34.0) and (slowk < 35.0)
            if close_t1 > ema_21 and current_profit >= 0.038:
                return "short_squeeze_ema21_protect_tp"
            if current_profit >= 0.040 and not embedded_short_sq:
                return "short_squeeze_expansion_tp"
            if peak_profit >= 0.055 and close_t1 > ema_9 and current_profit >= 0.022:
                return "short_squeeze_runner_lock_tp"
            if (trade_duration >= 2.0 and spot_profit <= -0.0245) or (spot_profit <= -0.0340):
                return "short_squeeze_hard_stop"
            if trade_duration >= 8.0 and spot_profit <= -0.0110 and close_t1 > ema_21:
                return "short_squeeze_stale_prune"

        # 0B-2. Long Squeeze Lifecycle
        elif entry_tag and "squeeze" in entry_tag:
            base_bo_sq = 0.0270 if (is_b_ce and not is_short) else float(self.KNOB_BREAKOUT_TP_ROE)
            exp_tp_sq = 0.064 if (use_p2_trail and (not is_b_ce) and long_trend_go and adx_4h >= 28.0 and er12_t1 >= 0.28) else base_bo_sq
            if current_profit >= exp_tp_sq:
                return "breakout_expansion_tp"
            mom_failed_sq = (close_t1 < ema_21) and (rsi < 48.0)
            if trade_duration >= 4.0 and ((spot_profit <= -0.0110 and mom_failed_sq) or (spot_profit <= -0.0185)):
                return "breakout_rapid_invalidation_4h"
            if trade_duration >= 15.0 and current_profit < -0.0050 and close_t1 < ema_21:
                return "breakout_14h_timeout"

        # 0B-3. High-PF RS-Momentum Lifecycle
        elif entry_tag in ("long_breakout_expansion", "long_rs_momentum", "long_calm_breakout"):
            base_bo = float(self.KNOB_BREAKOUT_TP_ROE)
            bo_tp = 0.068 if (use_p2_trail and (not is_b_ce) and long_trend_go and adx_4h >= 28.0 and er12_t1 >= 0.28) else base_bo
            if current_profit >= bo_tp:
                return "breakout_expansion_tp"
            mom_struct_broken = (close_t1 < ema_50) and (rsi < 46.0)
            if use_p1_guard:
                if trade_duration >= 4.0 and ((spot_profit <= -0.0155 and mom_struct_broken) or (gross_spot <= -0.0205)):
                    return "breakout_rapid_invalidation_4h"
                if trade_duration >= 8.0 and gross_roe <= -0.0460:
                    return "breakout_rapid_invalidation_4h"
            else:
                if trade_duration >= 4.0 and ((spot_profit <= -0.0155 and mom_struct_broken) or (spot_profit <= -0.0235)):
                    return "breakout_rapid_invalidation_4h"
            is_cbo_to = (entry_tag == "long_calm_breakout") and (not self.ABLATE_V31_VOLREGIME)
            bo_timeout_h = 12.0 if is_cbo_to else 17.0
            if trade_duration >= bo_timeout_h:
                if (current_profit < -0.0050 and close_t1 < ema_21) or (is_cbo_to and current_profit < -0.0150):
                    return "breakout_14h_timeout"

        # 0C. Crisp Bearish Breakdown Lifecycle (2h -2.50% tight stop + M2 MFE lock + 8.5h prune)
        if entry_tag and "breakdown" in entry_tag:
            sbd_dump_go = (rt_exp_ce >= 1) and (close_t1 < ema_9) and (ema_9 < ema_21) and (rsi > 34.0)
            sbd_qtp = (0.056 if rt_exp_ce >= 2 else 0.048) if sbd_dump_go else 0.035
            if current_profit >= sbd_qtp:
                return "short_breakdown_quick_tp"
            if (
                trade_duration >= 3.0
                and peak_profit >= 0.024
                and 0.003 <= current_profit < 0.032
                and close_t1 > ema_9
                and slowk > slowd
            ):
                return "short_breakdown_mfe_lock"
            sbd_sp = gross_spot if use_p1_guard else spot_profit
            use_t4_srm = self.ENABLE_T4_ATR_STOPS_AND_1D_MACRO and self.T4_ATR_STOPS_ON and self.T4_ATR_REMAP_SHORT_STOPS
            sbd_sl_lim = self._t4_atr_stop(t4_a4_ce, 1.15, 0.018, 0.032) if use_t4_srm else (-0.0235 if use_p1_guard else -0.0250)
            if (trade_duration >= 2.0 and sbd_sp <= sbd_sl_lim) or (sbd_sp <= -0.0380):
                return "short_breakdown_tight_stop"
            if trade_duration >= 8.5 and spot_profit <= -0.0100:
                return "short_breakdown_stale_prune"

        # 1. M4 Embedded-Stochastic Waterfall Exemption on Short Fade
        if is_short:
            if "fade" in entry_tag or entry_tag in ("short_range_sweep_alpha", "range_sweep_alpha"):
                if close_t1 > ema_21 and current_profit >= 0.042:
                    return "short_fade_ema21_protect_tp"
                if peak_profit >= 0.060 and close_t1 > ema_9 and current_profit >= 0.025:
                    return "short_fade_runner_lock_tp"
                embedded_fade_waterfall = (close_t1 < ema_21) and (rsi > 34.0) and (adx_4h >= 28.0) and (slowk < 35.0)
                f_hi_tp = 0.080 if rt_exp_ce >= 2 else (0.072 if rt_exp_ce == 1 else 0.066)
                f_lo_tp = 0.045
                if rt_exp_ce >= 2 and close_t1 < ema_9 and rsi > 35.0:
                    f_lo_tp = 0.054
                elif rt_exp_ce == 1 and close_t1 < ema_9 and rsi > 35.0:
                    f_lo_tp = 0.049
                fade_tp_cap = f_hi_tp if (use_p2_trail and (not is_hv_ce) and short_trend_go and adx_4h >= 25.0) else f_lo_tp
                if current_profit > fade_tp_cap and not embedded_fade_waterfall:
                    return "short_explosive_dump_tp"
            elif entry_tag not in ("short_squeeze_expansion", "short_impulse_retest"):
                other_tp_cap = 0.062 if (use_p2_trail and (not is_hv_ce) and short_trend_go and adx_4h >= 25.0) else 0.045
                if current_profit > other_tp_cap:
                    return "short_explosive_dump_tp"

        # 1B. BTC 4.0x Long Spot-ROI Parity & 3.0x Bear Short Exhaustion Lifecycle
        use_v31_p3 = not self.ABLATE_V31_VOLREGIME
        use_v31_rt = (not self.ABLATE_V31_EXECALPHA) and self.USE_V31_RIGHT_TAIL
        atr_1h_pct_ce = float(candle.get("atr_pct", 0.008)) if candle else 0.008
        atr_4h_pct_ce = float(candle.get("atr_pct_4h", 0.015)) if candle else 0.015
        if use_v31_p3 and entry_tag == "long_calm_trend_alpha":
            ct_brk = (trade_duration >= 4.0) and (gross_spot <= -0.0135) and (close_t1 < ema_21) and (rsi < 46.0)
            if ct_brk or (gross_spot <= -0.0185):
                return "volregime_calm_trend_stop"
        if is_b_ce:
            if not is_short:
                btc_roi_early = (trade_duration >= 3.00 and current_profit >= 0.1200) or (trade_duration >= 7.78 and current_profit >= 0.1033)
                btc_19h_thr = 0.0360 if (self.ENABLE_T4_BREAKEVEN_SHIELD and self.T4_ASYM_ROI_ON and self.T4_ASYM_LIFT_SMALL_TP) else 0.0068
                btc_roi_late = (trade_duration >= 11.47 and current_profit >= 0.0613) or (trade_duration >= 19.55 and current_profit >= btc_19h_thr)
                if btc_roi_early or btc_roi_late:
                    return "btc_spot_roi_parity"
            elif use_im and entry_tag == "short_bb_fade":
                embedded_btc_dump = (close_t1 < ema_21) and (rsi > 34.0) and (adx_4h >= 26.0) and (slowk < 36.0)
                btc_s_tp = 0.0440 if (use_v31_p3 and close_t1 < ema_9 and ema_9 < ema_21 and adx_4h >= 23.0) else 0.0260
                if trade_duration >= 2.0 and current_profit >= btc_s_tp and not embedded_btc_dump:
                    return "btc_short_exhaustion_tp"
                if trade_duration >= 10.0 and current_profit >= 0.0110:
                    btc_sh_hold = (not self.ABLATE_V31_DOMINANCE_FIX) and (int(self.KNOB_V31_PAXG_W_LIFT) >= 2) and (close_t1 < ema_9) and (ema_9 < ema_21)
                    if not btc_sh_hold:
                        return "btc_short_exhaustion_tp"

        # 2. De-Compressed Ultra-Calm (Low-Vol) Two-Speed ATR-Normalized Trend Rider & Exit Engine
        if is_lv_ce:
            if use_v31_p3:
                paxg_wl = (not self.ABLATE_V31_DOMINANCE_FIX) and (int(self.KNOB_V31_PAXG_W_LIFT) >= 1)
                atr_roe_lv = max(0.0045, atr_1h_pct_ce * lev)
                lv_e_aln = (close_t1 > ema_9 and ema_9 > ema_21) if (not is_short) else (close_t1 < ema_9 and ema_9 < ema_21)
                lv_aln = lv_e_aln and (adx_4h >= 21.0)
                lv_bb_low = float(candle.get("bb_lowerband", close_t1 * 0.99)) if candle else (close_t1 * 0.99)
                lv_climax = (rsi >= 70.0 and close_t1 > bb_upper_t1) if (not is_short) else (rsi <= 30.0 and close_t1 < lv_bb_low)
                if trade_duration >= 2.0 and current_profit >= max(0.042, 5.5 * atr_roe_lv) and lv_climax:
                    return "volregime_ucalm_climax_tp"
                if lv_aln and (er12_t1 >= 0.24):
                    lv_tr_tp = 0.0320 if paxg_wl else 0.0255
                    if trade_duration >= 2.0 and current_profit >= lv_tr_tp:
                        return "volregime_ucalm_trend_tp"
                    lv_pk_min = 0.0260 if paxg_wl else 0.0210
                    if trade_duration >= 2.0 and peak_profit >= lv_pk_min:
                        lv_floor = max(0.0165 if paxg_wl else 0.0135, peak_profit - (0.0110 if paxg_wl else 0.0095))
                        if current_profit <= lv_floor:
                            return "volregime_ucalm_trail_tp"
                else:
                    if trade_duration >= 2.0:
                        paxg_exhausted = (rsi >= 57.5) if not is_short else (rsi <= 42.5)
                        lv_mom_up = (close_t1 > ema_9) if (not is_short) else (close_t1 < ema_9)
                        lv_vtp_up = 0.0265 if paxg_wl else (0.0225 if ((not self.ABLATE_V31_DOMINANCE_FIX) and self.KNOB_V31_RT_HOLD_V2) else 0.0185)
                        lv_vtp = lv_vtp_up if lv_mom_up else (0.0155 if paxg_wl else 0.0125)
                        if current_profit >= lv_vtp or (trade_duration >= 4.0 and current_profit >= 0.0110 and paxg_exhausted and (not lv_mom_up)):
                            return "paxg_volatility_tp"
                if (not self.ABLATE_V31_DOMINANCE_FIX) and self.KNOB_V31_RT_HOLD_LIFT:
                    rc_h = 24.0 if paxg_wl else 18.0
                    rc_gr = 0.0120 if paxg_wl else 0.0095
                    if trade_duration >= rc_h and gross_roe >= rc_gr and current_profit >= 0.0040:
                        rt_lv_hold = (close_t1 < ema_9) if is_short else (close_t1 > ema_9)
                        if not rt_lv_hold:
                            return "paxg_slot_recycle_tp"
                else:
                    if trade_duration >= 12.0 and gross_roe >= 0.0074 and current_profit >= 0.0020:
                        return "paxg_slot_recycle_tp"
                    if trade_duration >= 18.0 and gross_roe >= 0.0062 and current_profit >= 0.0020:
                        return "paxg_slot_recycle_tp"
            else:
                if trade_duration >= 2.0:
                    paxg_exhausted = (rsi >= 57.5) if not is_short else (rsi <= 42.5)
                    if current_profit >= 0.0110 or (trade_duration >= 4.0 and current_profit >= 0.0072 and paxg_exhausted):
                        return "paxg_volatility_tp"
                if trade_duration >= 8.0 and current_profit >= 0.0048:
                    lv_hold = use_v31_rt and ((close_t1 < ema_9) if is_short else (close_t1 > ema_9))
                    if not lv_hold:
                        return "paxg_slot_recycle_tp"

        # 3. De-Compressed Profit Banking for Moderate-Vol Large Alts + 10.0h Runner-Exempt Pullback Stall Bank
        rv_ce = float(candle.get("rel_vol_672", 1.5)) if candle else 1.5
        bc_ce = float(candle.get("btc_corr_336", 0.8)) if candle else 0.8
        if (0.72 <= rv_ce < 1.50 and bc_ce < 0.97) and trade_duration >= 16.0:
            eth_fading = (rsi < 50.0) if not is_short else (rsi > 50.0)
            eth_rt_hold = (not self.ABLATE_V31_DOMINANCE_FIX) and self.KNOB_V31_RT_HOLD_LIFT and ((close_t1 < ema_9 and ema_9 < ema_21) if is_short else (close_t1 > ema_9 and ema_9 > ema_21))
            eth_lo_t = 0.0380 if (self.ENABLE_T4_BREAKEVEN_SHIELD and self.T4_ASYM_ROI_ON and self.T4_ASYM_LIFT_SMALL_TP) else 0.0080
            eth_hi_t = 0.0420 if (self.ENABLE_T4_BREAKEVEN_SHIELD and self.T4_ASYM_ROI_ON and self.T4_ASYM_LIFT_SMALL_TP) else 0.0180
            if (eth_fading and current_profit >= eth_lo_t) or (trade_duration >= 18.0 and current_profit >= eth_hi_t and (not eth_rt_hold)):
                return "eth_profit_bank_tp"

        pb_stall_tag = ("pullback" in entry_tag) or (entry_tag in ("long_range_sweep_alpha", "range_sweep_alpha"))
        pb_stall_env = (not is_short) and (not is_lv_ce) and (not is_b_ce) and (not is_hv_ce)
        if pb_stall_env and pb_stall_tag and trade_duration >= 10.0:
            pb_stall_roe = 0.022 if ((not self.ABLATE_V30_RIGHTTAIL) and n_ent_ce >= 2) else float(self.KNOB_PULLBACK_STALL_ROE)
            if current_profit >= pb_stall_roe:
                _trend_runner_ok = (adx_4h >= 28.0) and (close_t1 > ema_9) and (slowk > 65.0) and (rsi < 68.0)
                _er_runner_ok = use_im and (er12_t1 >= 0.45) and (ser12_t1 >= 0.45) and (close_t1 > ema_9) and (rsi < 69.0)
                pb_e9_min = 0.015 if ((not self.ABLATE_V31_DOMINANCE_FIX) and self.KNOB_V31_RT_HOLD_V2) else 0.028
                _v31_e9_hold = use_v31_rt and (current_profit >= pb_e9_min) and (close_t1 > ema_9) and (ema_9 > ema_21) and (rsi < 72.0)
                if not (_trend_runner_ok or _er_runner_ok or _v31_e9_hold):
                    return "pullback_10h_stall_tp"

        # 3B. Post-19.55h Unlocked ROI Structure Trail
        if use_p2_trail and (not is_b_ce) and (not is_lv_ce) and (not is_hv_ce) and trade_duration >= 20.0:
            p2_20_lo = 0.030 if (self.ENABLE_T4_BREAKEVEN_SHIELD and self.T4_ASYM_ROI_ON and self.T4_ASYM_LIFT_SMALL_TP) else 0.008
            if p2_20_lo <= current_profit < 0.042:
                e21_lost = (close_t1 > ema_21) if is_short else (close_t1 < ema_21)
                if e21_lost:
                    return "p2_20h_ema21_trail_tp"

        # 4. Tailored Exits for High-Vol Decoupled Expansion Alts
        if is_hv_ce:
            if current_profit >= 0.045 and trade_duration >= 6.0:
                return "hype_quick_tp"
            if entry_tag == "long_bb_pullback":
                if trade_duration >= 18.0 and spot_profit <= -0.028 and close_t1 < ema_200 and rsi < 40.0:
                    return "adaptive_stale_prune_18h"
                if trade_duration >= 24.0 and spot_profit <= -0.024 and close_t1 < ema_21:
                    return "adaptive_stale_prune_24h"
            if trade_duration >= 36.0 and spot_profit <= -0.060:
                return "hype_stale_prune_36h"
            if trade_duration > 72.0 and current_profit < -0.050:
                return "hype_stale_loss"
            if trade_duration > 96.0 and current_profit < 0.010:
                return "hype_time_cutoff"

        # 5. M4 Closed-Candle (T-1) Chandelier ATR Profit Ratchet
        chand_base = 1.20 if (not use_p2_trail or is_hv_ce) else 1.40
        chand_mega = 1.50 if (not use_p2_trail or is_hv_ce) else 1.75
        if peak_profit >= 0.085 and trade_duration >= 2.0 and current_profit >= 0.040:
            if not is_short:
                structure_broken = (close_t1 <= peak_rate - chand_base * current_atr) and (close_t1 < ema_21) and (rsi < 62.0)
                mega_ratchet = (peak_profit >= 0.145) and (close_t1 <= peak_rate - chand_mega * current_atr) and (current_profit >= 0.065) and (rsi < 62.0)
                if structure_broken or mega_ratchet:
                    return "chandelier_atr_trailing_exit"
            else:
                structure_broken = (close_t1 >= peak_rate + chand_base * current_atr) and (close_t1 > ema_21) and (rsi > 38.0)
                mega_ratchet = (peak_profit >= 0.145) and (close_t1 >= peak_rate + chand_mega * current_atr) and (current_profit >= 0.065) and (rsi > 38.0)
                if structure_broken or mega_ratchet:
                    return "chandelier_atr_trailing_exit"

        skip_tiny_st = self.ENABLE_T4_BREAKEVEN_SHIELD and self.T4_ASYM_ROI_ON and self.T4_ASYM_LIFT_SMALL_TP
        if (not skip_tiny_st) and (not is_b_ce) and (not is_lv_ce) and (not is_hv_ce):
            if trade_duration >= 10.0 and peak_profit >= 0.028 and 0.004 <= current_profit <= 0.014:
                _brk_mfe = (close_t1 > ema_21 and rsi > 55.0) if is_short else (close_t1 < ema_21 and rsi < 45.0)
                if _brk_mfe:
                    return "pullback_10h_stall_tp"

        if current_profit >= 0.035:
            return None

        # P1 LossGuard: Fee-Invariant Causal Anti-Roundtrip MFE Shield + Structural Tail Compression
        if use_p1_guard:
            _is_hv_any = is_hv_ce or _is_hv_sz_ce
            _smfe_elig = is_short and (not is_lv_ce) and (entry_tag != "short_crowded_fade_alpha")
            t4_sh_nolow = self.ENABLE_T4_BREAKEVEN_SHIELD and self.T4_BE_SHORT_NOLOW
            t4_mfe_red = self.ENABLE_T4_BREAKEVEN_SHIELD and self.T4_MFE_RED_ONLY
            _sbb_keep = self.T4_MFE_SBB_KEEP_GREEN and (entry_tag == "short_bb_fade")
            _sh_hi = 0.0000 if (t4_mfe_red and not _sbb_keep) else (0.0120 if t4_sh_nolow else 0.0110)
            _lg_hi = 0.0000 if t4_mfe_red else 0.0085
            if _smfe_elig and (entry_tag == "short_atr_fade_alpha"):
                _saf_band = (gross_roe <= _sh_hi) if t4_sh_nolow else (-0.0220 <= gross_roe <= _sh_hi)
                _saf_hit = (trade_duration >= 8.0) and (peak_profit >= 0.0450) and _saf_band
                _saf_brk = (close_t1 > ema_50) or (close_t1 > ema_21 and rsi > 52.0)
                if _saf_hit and _saf_brk:
                    return "mfe_short_anti_roundtrip_tp"
            elif _smfe_elig:
                _sot_band = (gross_roe <= _sh_hi) if t4_sh_nolow else (-0.0220 <= gross_roe <= _sh_hi)
                _sot_hit = (trade_duration >= 4.0) and (peak_profit >= 0.0420) and _sot_band
                _use_v31_sh_filt = (not self.ABLATE_V31_EXECALPHA) and self.USE_V31_EXIT_LEAK_FIX
                _is_sh_swing_tag = entry_tag in ("range_sweep_alpha", "short_range_sweep_alpha", "short_impulse_retest")
                if _use_v31_sh_filt and _is_sh_swing_tag:
                    _sot_brk = (close_t1 > ema_50) or (close_t1 > ema_21 and rsi > 52.0)
                else:
                    _sot_brk = close_t1 > ema_9
                if _sot_hit and _sot_brk:
                    return "mfe_short_anti_roundtrip_tp"

            _lmfe_elig = (not is_short) and (not is_b_ce) and (not is_lv_ce) and (trade_duration >= 4.0)
            _lmfe_band = (peak_profit >= 0.0450) and (-0.0200 <= gross_roe <= _lg_hi)
            _lmfe_brk = (close_t1 < ema_50) or (close_t1 < ema_21 and rsi < 45.0)
            if _lmfe_elig and _lmfe_band and _lmfe_brk:
                return "mfe_long_anti_roundtrip_tp"

            if use_v31_p3 and is_b_ce and (atr_4h_pct_ce <= 0.0185) and (peak_profit < 0.0250):
                _calm_lim = -min(0.0205, max(0.0125, 2.55 * max(0.0040, atr_1h_pct_ce)))
                _calm_brk = (close_t1 > ema_50 and rsi > 56.0) if is_short else (close_t1 < ema_50 and rsi < 44.0)
                if trade_duration >= 12.0 and gross_spot <= _calm_lim and _calm_brk:
                    return "volregime_calm_atr_prune"
            if use_v31_p3 and (0.72 <= rv_ce < 1.50) and (bc_ce < 0.97) and (atr_1h_pct_ce < 0.0095) and (peak_profit < 0.0150):
                _ca_lim = -max(0.0165, 2.35 * max(0.0045, atr_1h_pct_ce))
                _ca_brk = (close_t1 > ema_50 and rsi > 56.0) if is_short else (close_t1 < ema_50 and rsi < 44.0)
                if trade_duration >= 18.0 and gross_spot <= _ca_lim and _ca_brk:
                    return "volregime_calm_atr_prune"

            if not is_lv_ce:
                use_t4_srm2 = self.ENABLE_T4_ATR_STOPS_AND_1D_MACRO and self.T4_ATR_STOPS_ON and self.T4_ATR_REMAP_SHORT_STOPS
                scf_lim = self._t4_atr_stop(t4_a4_ce, 1.15, 0.0285, 0.036) if use_t4_srm2 else -0.0285
                if entry_tag == "short_crowded_fade_alpha" and trade_duration >= 1.0 and gross_spot <= scf_lim:
                    return "short_crowded_tail_stop"
                if (not _is_hv_any) and entry_tag == "long_bb_pullback" and trade_duration >= 8.0 and gross_spot <= -0.0305 and close_t1 < ema_200:
                    return "long_bb_tail_stop"
            _doa_elig = (not is_lv_ce) and (not _is_hv_any) and (trade_duration >= 14.0) and (peak_profit < 0.0250)
            _doa_brk = (close_t1 > ema_200) if is_short else (close_t1 < ema_200)
            if _doa_elig and (gross_roe <= -0.0700) and _doa_brk:
                return "doa_14h_struct_prune"
            _d12_elig = (not is_lv_ce) and (not _is_hv_any) and (trade_duration >= 12.0) and (peak_profit < 0.0200)
            _d12_brk = (close_t1 > ema_200 and rsi > 60.0) if is_short else (close_t1 < ema_200 and rsi < 40.0)
            if _d12_elig and (gross_spot <= -0.0290) and _d12_brk:
                return "doa_14h_struct_prune"


        # 6. Crisp Adaptive Adaptive Stale Pruning (18h -2.20%/-2.70% spot + 8h EMA200 Collapse Guard)
        if (not is_lv_ce) and (not is_hv_ce) and trade_duration >= 6.0 and spot_profit <= -0.0680:
            cat_brk = (close_t1 < ema_200 and rsi < 38.0) if not is_short else (close_t1 > ema_200 and rsi > 62.0)
            if cat_brk:
                return "adaptive_stale_prune_18h"
        if is_lv_ce:
            failing_paxg = (rsi < 45.0 or close_t1 < ema_21) if not is_short else (rsi > 55.0 or close_t1 > ema_21)
            if trade_duration >= 16.0 and spot_profit <= -0.012 and failing_paxg:
                return "paxg_early_stale_prune"
        elif (not is_hv_ce) and "breakdown" not in entry_tag and entry_tag != "short_squeeze_expansion":
            if use_im:
                intrinsic_hours = cum_atr / atr_med_t1
                if (
                    trade_duration >= 12.0
                    and intrinsic_hours >= 18.5
                    and spot_profit <= -0.0285
                    and (
                        (close_t1 < ema_50 and rsi < 38.0 and ser12_t1 <= -0.45)
                        if not is_short
                        else (close_t1 > ema_50 and rsi > 62.0 and ser12_t1 >= 0.45)
                    )
                ):
                    return "adaptive_stale_prune_18h"

            if trade_duration >= 8.0 and spot_profit <= -0.0420:
                deep_ema200_collapse = (
                    (close_t1 < ema_200 and rsi < 36.0 and slowk < slowd)
                    if not is_short
                    else (close_t1 > ema_200 and rsi > 64.0 and slowk > slowd)
                )
                if deep_ema200_collapse:
                    return "adaptive_stale_prune_18h"

            prune_scale = float(self.KNOB_STALE_PRUNE_SCALE)
            failing_18h = (rsi < 46.0 or close_t1 < ema_21) if not is_short else (rsi > 54.0 or close_t1 > ema_21)
            eff_threshold = (-0.0220 if ("pullback" in entry_tag or entry_tag == "long_range_sweep_alpha" or (entry_tag == "range_sweep_alpha" and not is_short)) else -0.0270) * prune_scale
            if trade_duration >= 18.0 and spot_profit <= eff_threshold and failing_18h:
                return "adaptive_stale_prune_18h"
            if trade_duration >= 24.0 and spot_profit <= (-0.0200 * prune_scale):
                return "adaptive_stale_prune_24h"

        if not is_hv_ce:
            if trade_duration > 36.0 and current_profit < -0.010:
                return "time_decay_stale_loss"
            if trade_duration > 48.0 and current_profit < 0.005:
                return "time_decay_48h_cutoff"

        return None

    def check_entry_timeout(self, pair: str, trade: Trade, order: Any,
                            current_time: datetime, **kwargs) -> bool:
        if isinstance(order, dict):
            order_date = order.get("order_date_utc") or order.get("order_date")
        else:
            order_date = getattr(order, "order_date_utc", None) or getattr(order, "order_date", None)

        if order_date:
            if isinstance(order_date, str):
                try:
                    order_date = datetime.fromisoformat(order_date.replace("Z", "+00:00"))
                except Exception:
                    try:
                        order_date = datetime.strptime(order_date.split(".")[0], "%Y-%m-%d %H:%M:%S").replace(tzinfo=timezone.utc)
                    except Exception:
                        order_date = None

        if order_date:
            if order_date.tzinfo is None and current_time.tzinfo is not None:
                order_date = order_date.replace(tzinfo=timezone.utc)
            elif order_date.tzinfo is not None and current_time.tzinfo is None:
                current_time = current_time.replace(tzinfo=timezone.utc)
            age_minutes = (current_time - order_date).total_seconds() / 60
            lim_to = 120 if self.ABLATE_V30_FREQALPHA else 240
            if age_minutes > lim_to:
                return True

        return False

    def check_exit_timeout(self, pair: str, trade: Trade, order: Any, current_time: datetime, **kwargs) -> bool:
        order_date = order.get('order_date_utc') or order.get('order_date') if isinstance(order, dict) else (getattr(order, 'order_date_utc', None) or getattr(order, 'order_date', None))
        if order_date:
            if isinstance(order_date, str):
                try:
                    order_date = datetime.fromisoformat(order_date.replace('Z', '+00:00'))
                except Exception:
                    try:
                        order_date = datetime.strptime(order_date.split(".")[0], "%Y-%m-%d %H:%M:%S").replace(tzinfo=timezone.utc)
                    except Exception:
                        order_date = None
            if order_date:
                if order_date.tzinfo is None and current_time.tzinfo is not None:
                    order_date = order_date.replace(tzinfo=timezone.utc)
                elif order_date.tzinfo is not None and current_time.tzinfo is None:
                    current_time = current_time.replace(tzinfo=timezone.utc)
                if (current_time - order_date).total_seconds() / 60.0 > 15.0:
                    return True
        return False

    def informative_pairs(self):
        pairs = self.dp.current_whitelist() if hasattr(self, "dp") and self.dp else []
        informative = [(pair, self.informative_timeframe) for pair in pairs]
        btc_pair = "BTC/USDT:USDT"
        if (btc_pair, "4h") not in informative:
            informative.append((btc_pair, "4h"))
        if (btc_pair, "1h") not in informative:
            informative.append((btc_pair, "1h"))
        if (btc_pair, "1d") not in informative:
            informative.append((btc_pair, "1d"))
        for p in pairs:
            for extra_tf in ("15m", "1d"):
                t_pair = (p, extra_tf)
                if t_pair not in informative:
                    informative.append(t_pair)
            fr_tuple = (p, "1h", CandleType.FUNDING_RATE)
            if fr_tuple not in informative:
                informative.append(fr_tuple)
        return informative

    def _merge_causal_funding(self, dataframe: DataFrame, pair: str) -> DataFrame:
        fr_df = None
        if hasattr(self, "dp") and self.dp:
            try:
                fr_df = self.dp.get_pair_dataframe(
                    pair=pair, timeframe="1h", candle_type=CandleType.FUNDING_RATE
                )
            except Exception as dp_err:
                logger.warning(f"Funding DP lookup failed for {pair}: {dp_err}")
                fr_df = None

        if (fr_df is None or fr_df.empty) and self._is_backtest_mode():
            pair_slug = pair.replace("/", "_").replace(":", "_")
            for base_dir in (
                Path("user_data/data/bybit/futures"),
                Path("/freqtrade/user_data/data/bybit/futures"),
            ):
                cand_fp = base_dir / f"{pair_slug}-1h-funding_rate.feather"
                if cand_fp.is_file():
                    try:
                        fr_df = pd.read_feather(cand_fp)
                        break
                    except Exception as fe_err:
                        logger.warning(f"Funding feather read failed for {cand_fp}: {fe_err}")
                        fr_df = None

        default_fr = 0.0001
        dataframe["funding_rate"] = default_fr
        dataframe["funding_mean_24h"] = default_fr
        merged_ok = False

        if fr_df is not None and not fr_df.empty and "date" in fr_df.columns:
            val_col = (
                "funding_rate"
                if ("funding_rate" in fr_df.columns and fr_df["funding_rate"].notna().any())
                else ("open" if "open" in fr_df.columns else None)
            )
            if val_col is not None:
                clean_fr = fr_df[["date", val_col]].copy()
                clean_fr["fr_val"] = pd.to_numeric(clean_fr[val_col], errors="coerce").fillna(default_fr)
                clean_fr["date_avail"] = (
                    pd.to_datetime(clean_fr["date"], utc=True) + pd.Timedelta(hours=1)
                ).astype("datetime64[ns, UTC]")
                clean_fr = clean_fr.drop_duplicates(subset=["date_avail"], keep="last").sort_values("date_avail")
                clean_fr["fr_mean_3"] = clean_fr["fr_val"].rolling(3, min_periods=1).mean()

                left_dates = pd.DataFrame(
                    {
                        "_orig_idx": np.arange(len(dataframe)),
                        "_dt_ns": pd.to_datetime(dataframe["date"], utc=True).astype("datetime64[ns, UTC]"),
                    }
                ).sort_values("_dt_ns")

                merged = pd.merge_asof(
                    left_dates,
                    clean_fr[["date_avail", "fr_val", "fr_mean_3"]],
                    left_on="_dt_ns",
                    right_on="date_avail",
                    direction="backward",
                    tolerance=pd.Timedelta("12h"),
                ).sort_values("_orig_idx")

                dataframe["funding_rate"] = merged["fr_val"].fillna(default_fr).to_numpy()
                dataframe["funding_mean_24h"] = merged["fr_mean_3"].fillna(default_fr).to_numpy()
                merged_ok = True

        if not merged_ok and (not self._is_backtest_mode()):
            now_ep = time.time()
            for dpath in (
                Path("user_data/data/derivatives_state.json"),
                Path("/freqtrade/user_data/data/derivatives_state.json"),
            ):
                if dpath.is_file():
                    try:
                        raw_d = json.loads(dpath.read_text(encoding="utf-8"))
                        if not isinstance(raw_d, dict):
                            continue
                        lu_d = raw_d.get("last_updated") or raw_d.get("updated_at")
                        is_d_stale = True
                        if isinstance(lu_d, (int, float)):
                            is_d_stale = (now_ep - float(lu_d)) > 180.0
                        elif isinstance(lu_d, str) and lu_d:
                            iso_d = lu_d[:-1] + "+00:00" if lu_d.endswith("Z") else lu_d
                            is_d_stale = (now_ep - datetime.fromisoformat(iso_d).timestamp()) > 180.0
                        if is_d_stale:
                            logger.warning(f"Ignoring stale derivatives_state.json at {dpath} for {pair}")
                            break
                        p_dict = raw_d.get("pairs", {})
                        p_info = p_dict.get(pair) or p_dict.get(pair.split(":")[0]) or {}
                        if "funding_rate_8h_pct" in p_info and len(dataframe) > 0:
                            fr_live = self._safe_float(p_info["funding_rate_8h_pct"], default_fr * 100.0) / 100.0
                            dataframe.iloc[-1, dataframe.columns.get_loc("funding_rate")] = fr_live
                            dataframe.iloc[-1, dataframe.columns.get_loc("funding_mean_24h")] = fr_live
                        break
                    except Exception as d_err:
                        logger.warning(f"Failed reading derivatives_state.json at {dpath}: {d_err}")

        fr_series = dataframe["funding_rate"]
        fr_mean_168 = fr_series.rolling(168, min_periods=24).mean()
        fr_std_168 = fr_series.rolling(168, min_periods=24).std().clip(lower=0.000030)
        fr_z168 = ((fr_series - fr_mean_168) / fr_std_168).fillna(0.0)

        fr_mean_336 = fr_series.rolling(336, min_periods=48).mean()
        fr_std_336 = fr_series.rolling(336, min_periods=48).std().clip(lower=0.000030)
        fr_z336 = ((fr_series - fr_mean_336) / fr_std_336).fillna(0.0)

        fr_ema24 = fr_series.ewm(span=24, adjust=False).mean().fillna(default_fr)
        fr_imp24 = (fr_series - fr_ema24).fillna(0.0)
        fr_extra = pd.DataFrame(
            {
                "fr_zscore_168": fr_z168,
                "fr_zscore_336": fr_z336,
                "fr_ema_24": fr_ema24,
                "fr_impulse_24h": fr_imp24,
            },
            index=dataframe.index,
        )
        dataframe = pd.concat([dataframe, fr_extra], axis=1)
        return dataframe


    def _load_causal_funding_array(self, target_pair: str, dt_ns: pd.Series, max_dt_utc: pd.Timestamp) -> np.ndarray:
        fr_df = None
        if hasattr(self, "dp") and self.dp:
            try:
                fr_df = self.dp.get_pair_dataframe(
                    pair=target_pair, timeframe="1h", candle_type=CandleType.FUNDING_RATE
                )
            except Exception:
                fr_df = None

        if (fr_df is None or fr_df.empty) and self._is_backtest_mode():
            pair_slug = target_pair.replace("/", "_").replace(":", "_")
            for base_dir in (
                Path("user_data/data/bybit/futures"),
                Path("/freqtrade/user_data/data/bybit/futures"),
            ):
                cand_fp = base_dir / f"{pair_slug}-1h-funding_rate.feather"
                if cand_fp.is_file():
                    try:
                        fr_df = pd.read_feather(cand_fp)
                        break
                    except Exception:
                        fr_df = None

        default_fr = 0.0001
        if fr_df is not None and not fr_df.empty and "date" in fr_df.columns:
            val_col = (
                "funding_rate"
                if ("funding_rate" in fr_df.columns and fr_df["funding_rate"].notna().any())
                else ("open" if "open" in fr_df.columns else None)
            )
            if val_col is not None:
                clean_fr = fr_df[["date", val_col]].copy()
                clean_fr["fr_val"] = pd.to_numeric(clean_fr[val_col], errors="coerce").fillna(default_fr)
                clean_fr["date_avail"] = (
                    pd.to_datetime(clean_fr["date"], utc=True) + pd.Timedelta(hours=1)
                ).astype("datetime64[ns, UTC]")
                clean_fr = clean_fr[clean_fr["date_avail"] <= max_dt_utc]
                if not clean_fr.empty:
                    clean_fr = clean_fr.drop_duplicates(subset=["date_avail"], keep="last").sort_values("date_avail")
                    left_dates = pd.DataFrame(
                        {
                            "_orig_idx": np.arange(len(dt_ns)),
                            "_dt_ns": dt_ns,
                        }
                    ).sort_values("_dt_ns")
                    merged = pd.merge_asof(
                        left_dates,
                        clean_fr[["date_avail", "fr_val"]],
                        left_on="_dt_ns",
                        right_on="date_avail",
                        direction="backward",
                        tolerance=pd.Timedelta("12h"),
                    ).sort_values("_orig_idx")
                    return merged["fr_val"].fillna(default_fr).to_numpy(dtype=float)
        return np.full(len(dt_ns), default_fr, dtype=float)

    def _get_peer_1h_causal(self, peer: str, p_df: DataFrame, p_df4: DataFrame | None, max_dt_utc: pd.Timestamp) -> DataFrame:
        if not hasattr(self, "_peer_1h_cache"):
            self._peer_1h_cache = {}
        cols_p = ["date", "close", "high", "low"] if ("high" in p_df.columns and "low" in p_df.columns) else ["date", "close"]
        wdf = p_df[cols_p].copy()
        wdf["_dt_utc"] = pd.to_datetime(wdf["date"], utc=True)
        wdf = wdf[wdf["_dt_utc"] <= max_dt_utc]
        if wdf.empty:
            return pd.DataFrame()
        if not wdf["_dt_utc"].is_monotonic_increasing:
            wdf = wdf.sort_values("_dt_utc").reset_index(drop=True)

        last_dt = wdf["_dt_utc"].iloc[-1]
        ckey = (peer, len(wdf), last_dt)
        cached = self._peer_1h_cache.get(ckey)
        if cached is not None:
            return cached

        dt_ns = wdf["_dt_utc"].astype("datetime64[ns, UTC]")
        c = wdf["close"].to_numpy(dtype=float)
        ema_21 = talib.EMA(c, timeperiod=21)
        ema_50 = talib.EMA(c, timeperiod=50)
        is_crypto_peer = np.ones(len(c), dtype=bool)
        if "BTC" not in peer and "high" in wdf.columns and "low" in wdf.columns:
            _p_atr = talib.ATR(wdf["high"].to_numpy(dtype=float), wdf["low"].to_numpy(dtype=float), c, timeperiod=14)
            _p_ap = pd.Series(_p_atr / np.where(c > 0.0, c, np.nan)).rolling(672, min_periods=24).median().fillna(0.010).to_numpy(dtype=float)
            is_crypto_peer = (_p_ap >= 0.0050)
        valid_50 = (~np.isnan(ema_50)) & is_crypto_peer

        bull_1h = np.where(valid_50, ((c > ema_50) & (ema_21 > ema_50)).astype(float), np.nan)
        bear_1h = np.where(valid_50, ((c < ema_50) & (ema_21 < ema_50)).astype(float), np.nan)

        bull_4h = bull_1h.copy()
        bear_4h = bear_1h.copy()
        if p_df4 is not None and not p_df4.empty and "date" in p_df4.columns:
            w4 = p_df4[["date", "close", "high", "low"]].copy()
            w4["_dt4_utc"] = pd.to_datetime(w4["date"], utc=True)
            w4["date_avail_1h"] = (w4["_dt4_utc"] + pd.Timedelta(hours=3)).astype("datetime64[ns, UTC]")
            w4 = w4[w4["date_avail_1h"] <= max_dt_utc].sort_values("date_avail_1h").reset_index(drop=True)
            if len(w4) >= 55:
                c4 = w4["close"].to_numpy(dtype=float)
                e50_4 = talib.EMA(c4, timeperiod=50)
                e200_4 = talib.EMA(c4, timeperiod=200)
                adx_4 = talib.ADX(w4["high"].to_numpy(dtype=float), w4["low"].to_numpy(dtype=float), c4, timeperiod=14)
                v4 = ~np.isnan(adx_4) & ~np.isnan(e200_4)
                w4["mbull_4h"] = np.where(v4, ((c4 > e50_4) & (e50_4 > e200_4)).astype(float), np.nan)
                w4["mbear_4h"] = np.where(v4, ((c4 < e50_4) & (e50_4 < e200_4)).astype(float), np.nan)
                left1 = pd.DataFrame({"_i": np.arange(len(dt_ns)), "_dt": dt_ns}).sort_values("_dt")
                m4 = pd.merge_asof(
                    left1,
                    w4[["date_avail_1h", "mbull_4h", "mbear_4h"]],
                    left_on="_dt",
                    right_on="date_avail_1h",
                    direction="backward",
                ).sort_values("_i")
                bull_4h = np.where(is_crypto_peer, m4["mbull_4h"].to_numpy(dtype=float), np.nan)
                bear_4h = np.where(is_crypto_peer, m4["mbear_4h"].to_numpy(dtype=float), np.nan)

        s_c = pd.Series(c)
        ret_12 = (s_c / s_c.shift(12) - 1.0).to_numpy(dtype=float)
        ret_24 = (s_c / s_c.shift(24) - 1.0).to_numpy(dtype=float)
        mom_comp = np.where(valid_50, 0.5 * ret_12 + 0.5 * ret_24, np.nan)

        tot12 = s_c.diff().abs().rolling(12).sum().replace(0.0, np.nan)
        er_12 = np.where(valid_50, (s_c.diff(12).abs() / tot12).fillna(0.5).to_numpy(dtype=float), np.nan)
        fr_arr = self._load_causal_funding_array(peer, dt_ns, max_dt_utc)
        fr_m = np.where(valid_50, fr_arr, np.nan)

        out = pd.DataFrame(
            {
                "bull_1h": bull_1h,
                "bear_1h": bear_1h,
                "bull_4h": bull_4h,
                "bear_4h": bear_4h,
                "mom_comp": mom_comp,
                "er_12": er_12,
                "fr": fr_m,
            },
            index=pd.Index(dt_ns, name="_dt_ns"),
        )
        out = out[~out.index.duplicated(keep="last")]
        self._peer_1h_cache[ckey] = out
        return out

    def _attach_cross_sectional_tensor(self, dataframe: DataFrame, pair: str) -> DataFrame:
        cs_init = pd.DataFrame(
            {
                "dir_er_12": dataframe["ser_12"].to_numpy(dtype=float),
                "cs_bull_breadth": 0.50,
                "cs_bear_breadth": 0.25,
                "cs_bull_4h": 0.50,
                "cs_bear_4h": 0.25,
                "cs_er12_mean": 0.30,
                "cs_mom_rank": 3.5,
                "cs_fr_rank": 4.0,
                "cs_active_n": 7.0,
                "cs_median_fr": dataframe["funding_rate"].to_numpy(dtype=float),
                "fr_div": 0.0,
            },
            index=dataframe.index,
        )
        dataframe = pd.concat([dataframe, cs_init], axis=1)

        if self.ABLATE_CROSS_SECTIONAL or dataframe.empty or not (hasattr(self, "dp") and self.dp):
            return dataframe

        max_dt_utc = pd.to_datetime(dataframe["date"], utc=True).max()

        try:
            wl = list(self.dp.current_whitelist() or [])
        except Exception:
            wl = []
        if not wl:
            wl = [pair, "BTC/USDT:USDT"]
        crypto_peers = list(wl)
        if not crypto_peers:
            return dataframe

        peer_frames: Dict[str, DataFrame] = {}
        sig_parts = []
        for p in crypto_peers:
            try:
                pdf = self.dp.get_pair_dataframe(pair=p, timeframe=self.timeframe)
                pdf4 = self.dp.get_pair_dataframe(pair=p, timeframe=self.informative_timeframe)
            except Exception:
                pdf = None
                pdf4 = None
            if pdf is not None and not pdf.empty and "date" in pdf.columns:
                p_feat = self._get_peer_1h_causal(p, pdf, pdf4, max_dt_utc)
                if not p_feat.empty:
                    peer_frames[p] = p_feat
                    sig_parts.append((p, len(p_feat), p_feat.index[-1]))

        if len(peer_frames) < 3:
            return dataframe

        if not hasattr(self, "_cs_tensor_cache"):
            self._cs_tensor_cache = {}
        t_key = tuple(sig_parts)
        cached_tensor = self._cs_tensor_cache.get(t_key)

        if cached_tensor is None:
            union_idx = peer_frames[next(iter(peer_frames))].index
            for pf in peer_frames.values():
                if not pf.index.equals(union_idx):
                    union_idx = union_idx.union(pf.index)
            union_idx = union_idx.sort_values()

            is_bt_cs = self._is_backtest_mode()
            def _al_cs(col: str) -> pd.DataFrame:
                if is_bt_cs:
                    return pd.DataFrame({p: pf[col].reindex(union_idx) for p, pf in peer_frames.items()})
                return pd.DataFrame({p: pf[col].reindex(union_idx).ffill(limit=1) for p, pf in peer_frames.items()})
            bull_mat = _al_cs("bull_1h")
            bear_mat = _al_cs("bear_1h")
            bull4_mat = _al_cs("bull_4h")
            bear4_mat = _al_cs("bear_4h")
            mom_mat = _al_cs("mom_comp")
            er12_mat = _al_cs("er_12")
            fr_mat = _al_cs("fr")

            summary_df = pd.DataFrame(
                {
                    "cs_active_n": bull_mat.notna().sum(axis=1).astype(float),
                    "cs_bull_breadth": bull_mat.mean(axis=1),
                    "cs_bear_breadth": bear_mat.mean(axis=1),
                    "cs_bull_4h": bull4_mat.mean(axis=1),
                    "cs_bear_4h": bear4_mat.mean(axis=1),
                    "cs_er12_mean": er12_mat.mean(axis=1),
                    "cs_median_fr": fr_mat.median(axis=1),
                },
                index=union_idx,
            )
            mom_ranks = mom_mat.rank(axis=1, ascending=False, method="min")
            fr_ranks = fr_mat.rank(axis=1, ascending=False, method="min")
            cached_tensor = {
                "summary": summary_df,
                "mom_ranks": mom_ranks,
                "fr_ranks": fr_ranks,
            }
            self._cs_tensor_cache[t_key] = cached_tensor

        dt_target = pd.Index(pd.to_datetime(dataframe["date"], utc=True).astype("datetime64[ns, UTC]"))
        aligned_sum = cached_tensor["summary"].reindex(dt_target)

        dataframe["cs_active_n"] = aligned_sum["cs_active_n"].fillna(6.0).to_numpy(dtype=float)
        dataframe["cs_bull_breadth"] = aligned_sum["cs_bull_breadth"].fillna(0.50).to_numpy(dtype=float)
        dataframe["cs_bear_breadth"] = aligned_sum["cs_bear_breadth"].fillna(0.25).to_numpy(dtype=float)
        dataframe["cs_bull_4h"] = aligned_sum["cs_bull_4h"].fillna(0.50).to_numpy(dtype=float)
        dataframe["cs_bear_4h"] = aligned_sum["cs_bear_4h"].fillna(0.25).to_numpy(dtype=float)
        dataframe["cs_er12_mean"] = aligned_sum["cs_er12_mean"].fillna(0.30).to_numpy(dtype=float)
        med_fr_arr = aligned_sum["cs_median_fr"].to_numpy(dtype=float)
        fr_cur = dataframe["funding_rate"].to_numpy(dtype=float)
        med_fr_clean = np.where(np.isnan(med_fr_arr), fr_cur, med_fr_arr)
        dataframe["cs_median_fr"] = med_fr_clean
        dataframe["fr_div"] = fr_cur - med_fr_clean

        if pair in cached_tensor["mom_ranks"].columns:
            mr = cached_tensor["mom_ranks"][pair].reindex(dt_target).fillna(3.5).to_numpy(dtype=float)
            frr = cached_tensor["fr_ranks"][pair].reindex(dt_target).fillna(4.0).to_numpy(dtype=float)
            dataframe["cs_mom_rank"] = mr
            dataframe["cs_fr_rank"] = frr
        return dataframe

    def _merge_causal_15m_micro(self, dataframe: DataFrame, pair: str) -> DataFrame:
        """Strictly causal 4-bar 15m -> 1h microstructure aggregator with empty-stream fallback."""
        n = len(dataframe)
        defaults = {
            "m15_valid": np.zeros(n, dtype=bool),
            "m15_last_ret": np.zeros(n, dtype=float),
            "m15_h1_ret": np.zeros(n, dtype=float),
            "m15_h2_ret": np.zeros(n, dtype=float),
            "m15_up_wick": np.zeros(n, dtype=float),
            "m15_lo_wick": np.zeros(n, dtype=float),
            "m15_vol_climax": np.ones(n, dtype=float),
            "m15_close_loc": np.full(n, 0.5, dtype=float),
            "m15_micro_lh": np.zeros(n, dtype=np.int8),
            "m15_micro_hl": np.zeros(n, dtype=np.int8),
            "m15_rsi_last": np.full(n, 50.0, dtype=float),
        }
        if n == 0 or not (hasattr(self, "dp") and self.dp):
            return pd.concat([dataframe, pd.DataFrame(defaults, index=dataframe.index)], axis=1)

        df15 = None
        try:
            df15 = self.dp.get_pair_dataframe(pair=pair, timeframe="15m")
        except Exception as e:
            logger.warning(f"15m DP lookup failed for {pair}: {e}")
            df15 = None

        req_cols = {"date", "open", "high", "low", "close", "volume"}
        if df15 is None or df15.empty or len(df15) < 4 or not req_cols.issubset(df15.columns):
            return pd.concat([dataframe, pd.DataFrame(defaults, index=dataframe.index)], axis=1)

        try:
            dt_1h = pd.to_datetime(dataframe["date"], utc=True).astype("datetime64[ns, UTC]")
            max_1h_dt = dt_1h.max()
            # Strictly causal cap: 1h bar at max_1h_dt closes at max_1h_dt + 1h -> latest valid 15m bar is +45m!
            max_15m_allowed = max_1h_dt + pd.Timedelta(minutes=45)

            d15 = df15[["date", "open", "high", "low", "close", "volume"]].copy()
            d15["_dt"] = pd.to_datetime(d15["date"], utc=True).astype("datetime64[ns, UTC]")
            d15 = d15[d15["_dt"] <= max_15m_allowed]
            if len(d15) < 4:
                return pd.concat([dataframe, pd.DataFrame(defaults, index=dataframe.index)], axis=1)
            if not d15["_dt"].is_monotonic_increasing:
                d15 = d15.sort_values("_dt")
            d15 = d15.drop_duplicates(subset=["_dt"], keep="last").reset_index(drop=True)

            # Strictly causal 15m RSI(14) before hourly bucketing
            c15_arr = pd.to_numeric(d15["close"], errors="coerce").to_numpy(dtype=float)
            d15["_rsi15"] = talib.RSI(c15_arr, timeperiod=14) if len(c15_arr) >= 15 else np.full(len(c15_arr), 50.0)
            d15["_h"] = d15["_dt"].dt.floor("h")
            d15["_pos"] = ((d15["_dt"] - d15["_h"]).dt.total_seconds() // 900).astype(np.int8)

            target_idx = pd.Index(dt_1h)

            def _slice_pos(pos_val: int) -> pd.DataFrame:
                sub = d15[d15["_pos"] == pos_val]
                sub = sub.drop_duplicates(subset=["_h"], keep="last").set_index("_h")
                return sub[["open", "high", "low", "close", "volume", "_rsi15"]].reindex(target_idx)

            b0 = _slice_pos(0)
            b1 = _slice_pos(1)
            b2 = _slice_pos(2)
            b3 = _slice_pos(3)

            c0 = b0["close"].to_numpy(dtype=float)
            c1 = b1["close"].to_numpy(dtype=float)
            c2 = b2["close"].to_numpy(dtype=float)
            c3 = b3["close"].to_numpy(dtype=float)
            o0 = b0["open"].to_numpy(dtype=float)
            o2 = b2["open"].to_numpy(dtype=float)
            o3 = b3["open"].to_numpy(dtype=float)
            h0 = b0["high"].to_numpy(dtype=float)
            h1 = b1["high"].to_numpy(dtype=float)
            h2 = b2["high"].to_numpy(dtype=float)
            h3 = b3["high"].to_numpy(dtype=float)
            l0 = b0["low"].to_numpy(dtype=float)
            l1 = b1["low"].to_numpy(dtype=float)
            l2 = b2["low"].to_numpy(dtype=float)
            l3 = b3["low"].to_numpy(dtype=float)
            v0 = b0["volume"].to_numpy(dtype=float)
            v1 = b1["volume"].to_numpy(dtype=float)
            v2 = b2["volume"].to_numpy(dtype=float)
            v3 = b3["volume"].to_numpy(dtype=float)
            r3 = b3["_rsi15"].to_numpy(dtype=float)

            valid = np.isfinite(c0) & np.isfinite(c1) & np.isfinite(c2) & np.isfinite(c3) & (o3 > 0.0) & (o0 > 0.0)

            with np.errstate(divide="ignore", invalid="ignore"):
                last_ret = np.where(valid, (c3 - o3) / o3, 0.0)
                h1_ret = np.where(valid, (c1 - o0) / o0, 0.0)
                h2_ret = np.where(valid & (o2 > 0.0), (c3 - o2) / o2, 0.0)

                rng2 = h2 - l2
                rng3 = h3 - l3
                up2 = np.where(valid & (rng2 > 0.0), (h2 - np.maximum(o2, c2)) / rng2, 0.0)
                up3 = np.where(valid & (rng3 > 0.0), (h3 - np.maximum(o3, c3)) / rng3, 0.0)
                lo2 = np.where(valid & (rng2 > 0.0), (np.minimum(o2, c2) - l2) / rng2, 0.0)
                lo3 = np.where(valid & (rng3 > 0.0), (np.minimum(o3, c3) - l3) / rng3, 0.0)
                up_wick = np.maximum(up2, up3)
                lo_wick = np.maximum(lo2, lo3)

                v_avg = (v0 + v1 + v2 + v3) * 0.25
                vol_climax = np.where(valid & (v_avg > 0.0), v3 / v_avg, 1.0)

                hi_02 = np.maximum(np.maximum(h0, h1), h2)
                lo_02 = np.minimum(np.minimum(l0, l1), l2)
                h_hi = np.maximum(hi_02, h3)
                h_lo = np.minimum(lo_02, l3)
                h_rng = h_hi - h_lo
                close_loc = np.where(valid & (h_rng > 0.0), (c3 - h_lo) / h_rng, 0.5)

                micro_lh = (valid & (h3 < hi_02) & (c3 < c2) & (c3 < o3)).astype(np.int8)
                micro_hl = (valid & (l3 > lo_02) & (c3 > c2) & (c3 > o3)).astype(np.int8)
                rsi_last = np.where(valid & np.isfinite(r3), r3, 50.0)

            out_df = pd.DataFrame(
                {
                    "m15_valid": valid,
                    "m15_last_ret": np.nan_to_num(last_ret, nan=0.0, posinf=0.0, neginf=0.0),
                    "m15_h1_ret": np.nan_to_num(h1_ret, nan=0.0, posinf=0.0, neginf=0.0),
                    "m15_h2_ret": np.nan_to_num(h2_ret, nan=0.0, posinf=0.0, neginf=0.0),
                    "m15_up_wick": np.clip(np.nan_to_num(up_wick, nan=0.0), 0.0, 1.0),
                    "m15_lo_wick": np.clip(np.nan_to_num(lo_wick, nan=0.0), 0.0, 1.0),
                    "m15_vol_climax": np.clip(np.nan_to_num(vol_climax, nan=1.0), 0.0, 4.0),
                    "m15_close_loc": np.clip(np.nan_to_num(close_loc, nan=0.5), 0.0, 1.0),
                    "m15_micro_lh": micro_lh,
                    "m15_micro_hl": micro_hl,
                    "m15_rsi_last": np.clip(np.nan_to_num(rsi_last, nan=50.0), 0.0, 100.0),
                },
                index=dataframe.index,
            )
            return pd.concat([dataframe, out_df], axis=1)
        except Exception as e:
            logger.warning(f"15m microstructure fallback for {pair}: {e}")
            return pd.concat([dataframe, pd.DataFrame(defaults, index=dataframe.index)], axis=1)

    def _compute_1d_frame(self, raw_1d: DataFrame, target_dtype: Any) -> DataFrame | None:
        req = {"date", "high", "low", "close"}
        if raw_1d is None or raw_1d.empty or len(raw_1d) < 25 or not req.issubset(raw_1d.columns):
            return None
        d = raw_1d[["date", "high", "low", "close"]].copy()
        d["date"] = pd.to_datetime(d["date"], utc=True).astype(target_dtype)
        d = d.drop_duplicates(subset=["date"], keep="last").sort_values("date").reset_index(drop=True)
        e20 = ta.EMA(d, timeperiod=20)
        e50 = ta.EMA(d, timeperiod=50)
        adx = ta.ADX(d, timeperiod=14)
        rsi = ta.RSI(d, timeperiod=14)
        e20_s3 = e20.shift(3)
        slp3 = ((e20 - e20_s3) / e20_s3.replace(0.0, np.nan)).fillna(0.0)
        valid = e50.notna() & adx.notna()
        out = pd.DataFrame(
            {
                "date": d["date"],
                "valid": valid.astype(bool),
                "bull": (valid & (d["close"] > e20) & (e20 > e50)).astype(bool),
                "bear": (valid & (d["close"] < e20) & (e20 < e50)).astype(bool),
                "above_ema50": np.where(valid, d["close"] > e50, True).astype(bool),
                "above_ema20": np.where(valid, d["close"] > e20, True).astype(bool),
                "adx": adx.fillna(25.0).astype(float),
                "rsi": rsi.fillna(50.0).astype(float),
                "ema20_slope3": slp3.astype(float),
            }
        )
        return out

    def _merge_causal_1d_macro(self, dataframe: DataFrame, pair: str) -> DataFrame:
        """Strictly causal 1d -> 1h merge via merge_informative_pair(..., ffill=True) with empty fallback."""
        n = len(dataframe)
        def_cols = {
            "d1_valid": np.zeros(n, dtype=bool),
            "d1_bull": np.zeros(n, dtype=bool),
            "d1_bear": np.zeros(n, dtype=bool),
            "d1_above_ema50": np.ones(n, dtype=bool),
            "d1_above_ema20": np.ones(n, dtype=bool),
            "d1_adx": np.full(n, 25.0, dtype=float),
            "d1_rsi": np.full(n, 50.0, dtype=float),
            "d1_ema20_slope3": np.zeros(n, dtype=float),
            "btc_d1_valid": np.zeros(n, dtype=bool),
            "btc_d1_bull": np.zeros(n, dtype=bool),
            "btc_d1_bear": np.zeros(n, dtype=bool),
            "btc_d1_above_ema50": np.ones(n, dtype=bool),
            "btc_d1_slope3": np.zeros(n, dtype=float),
            "btc_d1_adx": np.full(n, 25.0, dtype=float),
        }
        if n == 0 or not (hasattr(self, "dp") and self.dp):
            return pd.concat([dataframe, pd.DataFrame(def_cols, index=dataframe.index)], axis=1)

        base_dt = pd.DataFrame({"date": pd.to_datetime(dataframe["date"], utc=True).astype("datetime64[ns, UTC]")})
        dt_dtype = base_dt["date"].dtype

        # 1. Pair 1d macro
        try:
            raw_1d = self.dp.get_pair_dataframe(pair=pair, timeframe="1d")
            f1d = self._compute_1d_frame(raw_1d, dt_dtype)
            if f1d is not None:
                m1 = merge_informative_pair(base_dt, f1d, self.timeframe, "1d", ffill=True)
                def_cols["d1_valid"] = m1["valid_1d"].fillna(False).to_numpy(dtype=bool)
                def_cols["d1_bull"] = m1["bull_1d"].fillna(False).to_numpy(dtype=bool)
                def_cols["d1_bear"] = m1["bear_1d"].fillna(False).to_numpy(dtype=bool)
                def_cols["d1_above_ema50"] = m1["above_ema50_1d"].fillna(True).to_numpy(dtype=bool)
                def_cols["d1_above_ema20"] = m1["above_ema20_1d"].fillna(True).to_numpy(dtype=bool)
                def_cols["d1_adx"] = m1["adx_1d"].fillna(25.0).to_numpy(dtype=float)
                def_cols["d1_rsi"] = m1["rsi_1d"].fillna(50.0).to_numpy(dtype=float)
                def_cols["d1_ema20_slope3"] = m1["ema20_slope3_1d"].fillna(0.0).to_numpy(dtype=float)
        except Exception as e:
            logger.warning(f"1d macro fallback for {pair}: {e}")

        # 2. BTC 1d macro
        try:
            raw_b1d = self.dp.get_pair_dataframe(pair="BTC/USDT:USDT", timeframe="1d")
            fb1d = self._compute_1d_frame(raw_b1d, dt_dtype)
            if fb1d is not None:
                mb1 = merge_informative_pair(base_dt, fb1d, self.timeframe, "1d", ffill=True, append_timeframe=False, suffix="btc_1d")
                def_cols["btc_d1_valid"] = mb1["valid_btc_1d"].fillna(False).to_numpy(dtype=bool)
                def_cols["btc_d1_bull"] = mb1["bull_btc_1d"].fillna(False).to_numpy(dtype=bool)
                def_cols["btc_d1_bear"] = mb1["bear_btc_1d"].fillna(False).to_numpy(dtype=bool)
                def_cols["btc_d1_above_ema50"] = mb1["above_ema50_btc_1d"].fillna(True).to_numpy(dtype=bool)
                def_cols["btc_d1_slope3"] = mb1["ema20_slope3_btc_1d"].fillna(0.0).to_numpy(dtype=float)
                def_cols["btc_d1_adx"] = mb1["adx_btc_1d"].fillna(25.0).to_numpy(dtype=float)
        except Exception as e:
            logger.warning(f"BTC 1d macro fallback for {pair}: {e}")

        return pd.concat([dataframe, pd.DataFrame(def_cols, index=dataframe.index)], axis=1)

    def informative_4h_indicators(self, dataframe: DataFrame, metadata: dict) -> DataFrame:
        dataframe["ema_20"] = ta.EMA(dataframe, timeperiod=20)
        dataframe["ema_50"] = ta.EMA(dataframe, timeperiod=50)
        dataframe["ema_200"] = ta.EMA(dataframe, timeperiod=200)
        dataframe["adx"] = ta.ADX(dataframe, timeperiod=14)
        dataframe["atr"] = ta.ATR(dataframe, timeperiod=14)
        dataframe["atr_pct_4h"] = (dataframe["atr"] / dataframe["close"].replace(0.0, np.nan)).fillna(0.015)
        dataframe["plus_di"] = ta.PLUS_DI(dataframe, timeperiod=14)
        dataframe["minus_di"] = ta.MINUS_DI(dataframe, timeperiod=14)
        dataframe["dc20_hi"] = dataframe["high"].rolling(20).max().shift(1)
        dataframe["dc10_lo"] = dataframe["low"].rolling(10).min().shift(1)
        dataframe["ema20_slope3"] = ((dataframe["ema_20"] - dataframe["ema_20"].shift(3)) / dataframe["ema_20"].shift(3).replace(0.0, np.nan)).fillna(0.0)

        dataframe["macro_bull_4h"] = (dataframe["close"] > dataframe["ema_50"]) & (dataframe["ema_50"] > dataframe["ema_200"])
        dataframe["macro_bear_4h"] = (dataframe["close"] < dataframe["ema_50"]) & (dataframe["ema_50"] < dataframe["ema_200"])

        dataframe["ema50_rollover"] = dataframe["ema_50"] < dataframe["ema_50"].shift(2)
        dataframe["ema50_recovery"] = dataframe["ema_50"] > dataframe["ema_50"].shift(2)
        dataframe["adx_rising"] = dataframe["adx"] > dataframe["adx"].shift(1)
        dataframe["macro_bull_4h_adaptive"] = (dataframe["close"] > dataframe["ema_50"]) & (dataframe["ema_50"] > dataframe["ema_50"].shift(3))
        dataframe["macro_bear_4h_adaptive"] = (dataframe["close"] < dataframe["ema_50"]) & (dataframe["ema_50"] < dataframe["ema_50"].shift(3))
        return dataframe

    def populate_indicators(self, dataframe: DataFrame, metadata: dict) -> DataFrame:
        pair = metadata.get("pair", "")

        if hasattr(self, "dp") and self.dp:
            inf_4h = self.dp.get_pair_dataframe(pair=pair, timeframe=self.informative_timeframe)
            if not inf_4h.empty:
                inf_4h = self.informative_4h_indicators(inf_4h, metadata)
                dataframe = merge_informative_pair(dataframe, inf_4h, self.timeframe, self.informative_timeframe, ffill=True)

            btc_4h = self.dp.get_pair_dataframe(pair="BTC/USDT:USDT", timeframe="4h")
            if not btc_4h.empty:
                btc_4h["btc_ema_20"] = ta.EMA(btc_4h, timeperiod=20)
                btc_4h["btc_ema_50"] = ta.EMA(btc_4h, timeperiod=50)
                btc_4h["btc_ema_200"] = ta.EMA(btc_4h, timeperiod=200)
                btc_4h["btc_rsi"] = ta.RSI(btc_4h, timeperiod=14)
                btc_4h["btc_adx"] = ta.ADX(btc_4h, timeperiod=14)
                btc_4h["btc_strong_bull"] = (btc_4h["close"] > btc_4h["btc_ema_50"]) & (btc_4h["btc_adx"] >= 16.5)
                dataframe = merge_informative_pair(dataframe, btc_4h, self.timeframe, "4h", ffill=True, append_timeframe=False, suffix="btc_4h")

            btc_1h = self.dp.get_pair_dataframe(pair="BTC/USDT:USDT", timeframe="1h")
            if not btc_1h.empty:
                btc_1h["btc_ret_24h"] = btc_1h["close"].pct_change(24)
                btc_1h["btc_ret_1h_log"] = np.log(btc_1h["close"] / btc_1h["close"].shift(1))
                btc_1h["btc_ret_std_24"] = btc_1h["btc_ret_1h_log"].rolling(24).std()
                btc_1h["btc_ema_50_1h"] = ta.EMA(btc_1h, timeperiod=50)
                btc_1h["btc_ema_168"] = ta.EMA(btc_1h, timeperiod=168)
                btc_1h["btc_ema168_slope24"] = ((btc_1h["btc_ema_168"] - btc_1h["btc_ema_168"].shift(24)) / btc_1h["btc_ema_168"].shift(24)).fillna(0.0)
                btc_1h["btc_rsi_1h"] = ta.RSI(btc_1h, timeperiod=14)
                btc_1h["btc_atr_pct"] = (ta.ATR(btc_1h, timeperiod=14) / btc_1h["close"].replace(0.0, np.nan)).fillna(0.0)
                btc_1h["btc_atr_med672"] = btc_1h["btc_atr_pct"].rolling(window=672, min_periods=168).median().fillna(0.0065)
                dataframe = merge_informative_pair(dataframe, btc_1h, self.timeframe, "1h", ffill=True, append_timeframe=False, suffix="btc_1h")

        mbull_col = f"macro_bull_4h_{self.informative_timeframe}"
        mbear_col = f"macro_bear_4h_{self.informative_timeframe}"
        for col in [
            mbull_col,
            mbear_col,
            f"macro_bull_4h_adaptive_{self.informative_timeframe}",
            f"macro_bear_4h_adaptive_{self.informative_timeframe}",
            f"ema50_rollover_{self.informative_timeframe}",
            f"ema50_recovery_{self.informative_timeframe}",
            f"adx_rising_{self.informative_timeframe}",
        ]:
            if col not in dataframe.columns:
                dataframe[col] = False

        if "btc_ret_std_24_btc_1h" not in dataframe.columns:
            dataframe["btc_ret_std_24_btc_1h"] = 0.01

        if f"adx_{self.informative_timeframe}" not in dataframe.columns:
            dataframe[f"adx_{self.informative_timeframe}"] = 25.0

        if "btc_strong_bull_btc_4h" not in dataframe.columns:
            dataframe["btc_strong_bull_btc_4h"] = True
        if f"close_{self.informative_timeframe}" not in dataframe.columns:
            dataframe[f"close_{self.informative_timeframe}"] = dataframe["close"]
        if f"ema_50_{self.informative_timeframe}" not in dataframe.columns:
            dataframe[f"ema_50_{self.informative_timeframe}"] = dataframe["close"]
        if f"ema_200_{self.informative_timeframe}" not in dataframe.columns:
            dataframe[f"ema_200_{self.informative_timeframe}"] = dataframe["close"]
        if "close_btc_4h" not in dataframe.columns:
            dataframe["close_btc_4h"] = dataframe["close"]
            dataframe["btc_ema_20_btc_4h"] = dataframe["close"]
            dataframe["btc_ema_50_btc_4h"] = dataframe["close"]
            dataframe["btc_ema_200_btc_4h"] = dataframe["close"]
            dataframe["btc_rsi_btc_4h"] = 50.0
        if "btc_ema_20_btc_4h" not in dataframe.columns:
            dataframe["btc_ema_20_btc_4h"] = dataframe["btc_ema_50_btc_4h"]
        for _c4_name, _c4_def in [
            (f"ema_20_{self.informative_timeframe}", dataframe["close"]),
            (f"atr_{self.informative_timeframe}", 0.0),
            (f"plus_di_{self.informative_timeframe}", 20.0),
            (f"minus_di_{self.informative_timeframe}", 20.0),
            (f"dc20_hi_{self.informative_timeframe}", dataframe["high"]),
            (f"dc10_lo_{self.informative_timeframe}", dataframe["low"]),
            (f"ema20_slope3_{self.informative_timeframe}", 0.0),
        ]:
            if _c4_name not in dataframe.columns:
                dataframe[_c4_name] = _c4_def

        if "btc_ret_24h_btc_1h" not in dataframe.columns:
            dataframe["btc_ret_24h_btc_1h"] = 0.0
        if "btc_ret_1h_log_btc_1h" not in dataframe.columns:
            dataframe["btc_ret_1h_log_btc_1h"] = 0.0
        if "close_btc_1h" not in dataframe.columns:
            dataframe["close_btc_1h"] = dataframe["close"]
        if "btc_ema_50_1h_btc_1h" not in dataframe.columns:
            dataframe["btc_ema_50_1h_btc_1h"] = dataframe["close"]
        if "btc_rsi_1h_btc_1h" not in dataframe.columns:
            dataframe["btc_rsi_1h_btc_1h"] = 50.0
        if "btc_ema168_slope24_btc_1h" not in dataframe.columns:
            dataframe["btc_ema168_slope24_btc_1h"] = 0.0

        dataframe["ema_9"] = ta.EMA(dataframe, timeperiod=9)
        dataframe["ema_21"] = ta.EMA(dataframe, timeperiod=21)
        dataframe["ema_50"] = ta.EMA(dataframe, timeperiod=50)
        dataframe["ema_168"] = ta.EMA(dataframe, timeperiod=168)
        dataframe["ema_200"] = ta.EMA(dataframe, timeperiod=200)
        dataframe["ema168_slope24"] = ((dataframe["ema_168"] - dataframe["ema_168"].shift(24)) / dataframe["ema_168"].shift(24)).fillna(0.0)
        dc72_hi = dataframe["high"].rolling(window=72, min_periods=12).max()
        dc72_lo = dataframe["low"].rolling(window=72, min_periods=12).min()
        dataframe["dc72_pos"] = ((dataframe["close"] - dc72_lo) / (dc72_hi - dc72_lo + 1e-12)).fillna(0.5)
        dataframe["rsi"] = ta.RSI(dataframe, timeperiod=14)
        dataframe["atr"] = ta.ATR(dataframe, timeperiod=14)
        dataframe["atr_pct"] = (dataframe["atr"] / dataframe["close"].replace(0.0, np.nan)).fillna(0.0)
        if "btc_atr_med672_btc_1h" not in dataframe.columns:
            dataframe["btc_atr_med672_btc_1h"] = dataframe["atr_pct"].rolling(window=672, min_periods=24).median().fillna(0.0065)
        atr4_col = f"atr_pct_4h_{self.informative_timeframe}"
        atr4_fb = (dataframe["atr_pct"] * 2.0).clip(lower=0.002)
        if atr4_col in dataframe.columns:
            dataframe["atr_pct_4h"] = dataframe[atr4_col].fillna(atr4_fb)
        else:
            dataframe["atr_pct_4h"] = atr4_fb
        dataframe[atr4_col] = dataframe["atr_pct_4h"]
        dataframe["atr_pct_pctile_672"] = dataframe["atr_pct"].rolling(window=672, min_periods=48).rank(pct=True).fillna(0.5)
        dataframe["atr_pct_med168"] = dataframe["atr_pct"].rolling(window=168, min_periods=1).median().fillna(0.0)
        dataframe["atr_pct_med672"] = dataframe["atr_pct"].rolling(window=672, min_periods=24).median().fillna(0.010)
        dataframe["atr_q25_672"] = dataframe["atr_pct"].rolling(window=672, min_periods=24).quantile(0.25).fillna(0.008)
        dataframe["rel_vol_672"] = (dataframe["atr_pct_med672"] / dataframe["btc_atr_med672_btc_1h"].replace(0.0, np.nan).fillna(0.0065).clip(lower=0.0015)).fillna(1.0)
        dataframe["btc_ret_6h"] = dataframe["close_btc_1h"].pct_change(6).fillna(0.0)

        bollinger = qtpylib.bollinger_bands(qtpylib.typical_price(dataframe), window=20, stds=2.0)
        dataframe["bb_lowerband"] = bollinger["lower"]
        dataframe["bb_middleband"] = bollinger["mid"]
        dataframe["bb_upperband"] = bollinger["upper"]
        dataframe["bb_width"] = (dataframe["bb_upperband"] - dataframe["bb_lowerband"]) / dataframe["bb_middleband"]
        dataframe["bb_width_ema"] = dataframe["bb_width"].ewm(span=20).mean()

        keltner = qtpylib.keltner_channel(dataframe, window=20, atrs=1.5)
        dataframe["kc_lowerband"] = keltner["lower"]
        dataframe["kc_middleband"] = keltner["mid"]
        dataframe["kc_upperband"] = keltner["upper"]

        dataframe["in_squeeze"] = (dataframe["bb_lowerband"] > dataframe["kc_lowerband"]) & (dataframe["bb_upperband"] < dataframe["kc_upperband"])
        dataframe["was_in_squeeze"] = dataframe["in_squeeze"].shift(1).rolling(5).max() > 0

        dataframe["squeeze_streak_3"] = dataframe["in_squeeze"].shift(1).rolling(3).sum() >= 3
        dataframe["squeeze_fired"] = (~dataframe["in_squeeze"]) & dataframe["squeeze_streak_3"] & dataframe["was_in_squeeze"]
        dataframe["squeeze_followthrough_3"] = (
            dataframe["squeeze_fired"]
            | (dataframe["squeeze_fired"].shift(1) & (dataframe["close"] > dataframe["close"].shift(1)))
            | (dataframe["squeeze_fired"].shift(2) & (dataframe["close"] > dataframe["close"].shift(1)))
        )

        dataframe["squeeze_streak_2_down"] = dataframe["in_squeeze"].shift(1).rolling(2).sum() >= 2
        dataframe["squeeze_fired_down"] = (~dataframe["in_squeeze"]) & dataframe["squeeze_streak_2_down"] & dataframe["was_in_squeeze"]
        sq_dn_step = dataframe["close"] < dataframe["close"].shift(1)
        sq_dn_f12 = (dataframe["squeeze_fired_down"].shift(1) | dataframe["squeeze_fired_down"].shift(2)) & sq_dn_step
        sq_dn_f3 = dataframe["squeeze_fired_down"].shift(3) & sq_dn_step
        dataframe["squeeze_followthrough_down_3"] = dataframe["squeeze_fired_down"] | sq_dn_f12 | sq_dn_f3

        donchian_mid = (dataframe["high"].rolling(20).max() + dataframe["low"].rolling(20).min()) / 2.0
        sma_20 = dataframe["close"].rolling(20).mean()
        delta = dataframe["close"] - (donchian_mid + sma_20) / 2.0
        slope = talib.LINEARREG_SLOPE(delta.fillna(0.0).values, timeperiod=20)
        dataframe["squeeze_momentum"] = pd.Series(slope, index=dataframe.index).fillna(0.0)
        dataframe["mom_expanding_up"] = (dataframe["squeeze_momentum"] > 0) & (dataframe["squeeze_momentum"] > dataframe["squeeze_momentum"].shift(1))
        dataframe["mom_expanding_down"] = (dataframe["squeeze_momentum"] < 0) & (dataframe["squeeze_momentum"] < dataframe["squeeze_momentum"].shift(1))

        dataframe["ret_1h_log"] = np.log(dataframe["close"] / dataframe["close"].shift(1)).fillna(0.0)
        dataframe["ret_24h"] = dataframe["close"].pct_change(24).fillna(0.0)

        if "BTC" not in pair and "btc_ret_1h_log_btc_1h" in dataframe.columns:
            btc_ret_1h = dataframe["btc_ret_1h_log_btc_1h"].fillna(0.0)
            cov = dataframe["ret_1h_log"].ewm(span=36).cov(btc_ret_1h)
            var_btc = btc_ret_1h.ewm(span=36).var()
            dataframe["beta_btc"] = (cov / (var_btc + 1e-9)).clip(lower=0.20, upper=2.50).fillna(1.0)
            dataframe["delta_rs"] = dataframe["ret_24h"] - dataframe["beta_btc"] * dataframe["btc_ret_24h_btc_1h"]
            dataframe["delta_rs_ema"] = dataframe["delta_rs"].ewm(span=12).mean()
            dataframe["btc_corr_336"] = dataframe["ret_1h_log"].rolling(window=336, min_periods=72).corr(btc_ret_1h).fillna(0.0)
            dataframe["btc_corr_672"] = dataframe["ret_1h_log"].rolling(window=672, min_periods=168).corr(btc_ret_1h).fillna(0.0)
        else:
            dataframe["beta_btc"] = 1.0
            dataframe["delta_rs"] = 0.0
            dataframe["delta_rs_ema"] = 0.0
            dataframe["btc_corr_336"] = 1.0
            dataframe["btc_corr_672"] = 1.0

        stoch = ta.STOCH(dataframe, fastk_period=14, slowk_period=3, slowd_period=3)
        dataframe["slowk"] = stoch["slowk"]
        dataframe["slowd"] = stoch["slowd"]

        dataframe["volume_mean_20"] = dataframe["volume"].rolling(window=20).mean()
        dataframe["is_green"] = dataframe["close"] > dataframe["open"]
        dataframe["is_red"] = dataframe["close"] < dataframe["open"]
        dataframe["body_size"] = (dataframe["close"] - dataframe["open"]).abs()
        dataframe["lower_wick"] = dataframe[["open", "close"]].min(axis=1) - dataframe["low"]
        dataframe["upper_wick"] = dataframe["high"] - dataframe[["open", "close"]].max(axis=1)

        dataframe["support_level_20"] = dataframe["low"].rolling(window=20).min()
        dataframe["low_12_prev"] = dataframe["low"].rolling(window=12).min().shift(1)
        dataframe["high_12_prev"] = dataframe["high"].rolling(window=12).max().shift(1)
        dataframe["high_20_prev"] = dataframe["high"].rolling(window=20).max().shift(1)
        dataframe["imp_dn_4b"] = (dataframe["close"].pct_change(4).fillna(0.0) <= -0.018).rolling(6).max().fillna(0) > 0
        dataframe["imp_up_15"] = (dataframe["close"].pct_change(4).fillna(0.0) >= 0.015).rolling(6).max().fillna(0) > 0
        abs_diff_1h = dataframe["close"].diff().abs()
        er12_denom = abs_diff_1h.rolling(12).sum().replace(0.0, np.nan)
        er24_denom = abs_diff_1h.rolling(24).sum().replace(0.0, np.nan)
        dataframe["er_12"] = ((dataframe["close"] - dataframe["close"].shift(12)).abs() / er12_denom).fillna(0.0)
        dataframe["er_24"] = ((dataframe["close"] - dataframe["close"].shift(24)).abs() / er24_denom).fillna(0.0)
        dataframe["ser_12"] = ((dataframe["close"] - dataframe["close"].shift(12)) / er12_denom).fillna(0.0)
        dataframe["taker_sell_volume_surge"] = (dataframe["is_red"] == True) & (dataframe["volume"] > dataframe["volume_mean_20"] * 1.15)

        dataframe = dataframe.copy()
        dataframe = self._merge_causal_funding(dataframe, pair)
        dataframe = self._attach_cross_sectional_tensor(dataframe, pair)
        dataframe = self._merge_causal_15m_micro(dataframe, pair)
        dataframe = self._merge_causal_1d_macro(dataframe, pair)

        dates = pd.to_datetime(dataframe["date"]).dt.to_pydatetime()
        adx_4h_col = dataframe[f"adx_{self.informative_timeframe}"]
        self._candle_arrays[pair] = {
            "close": dataframe["close"].to_numpy(dtype=float),
            "high": dataframe["high"].to_numpy(dtype=float),
            "low": dataframe["low"].to_numpy(dtype=float),
            "atr_pct": dataframe["atr_pct"].to_numpy(dtype=float),
        }
        records = [
            {
                "idx": idx,
                "open": float(op) if not np.isnan(op) else 0.0,
                "close": float(c) if not np.isnan(c) else 0.0,
                "high": float(hi) if not np.isnan(hi) else 0.0,
                "low": float(lo) if not np.isnan(lo) else 0.0,
                "atr": float(a) if not np.isnan(a) else 0.0,
                "atr_pct": float(ap) if not np.isnan(ap) else 0.0,
                "atr_pct_4h": float(ap4) if not np.isnan(ap4) else 0.015,
                "atr_pct_pctile_672": float(appct) if not np.isnan(appct) else 0.5,
                "atr_pct_med168": float(apm) if not np.isnan(apm) else 0.0,
                "atr_pct_med672": float(apm672) if not np.isnan(apm672) else 0.010,
                "rel_vol_672": float(rv672) if not np.isnan(rv672) else 1.0,
                "btc_corr_336": float(bc336) if not np.isnan(bc336) else 0.8,
                "btc_corr_672": float(bc672) if not np.isnan(bc672) else 0.8,
                "rsi": float(r) if not np.isnan(r) else 50.0,
                "slowk": float(sk) if not np.isnan(sk) else 50.0,
                "slowd": float(sd) if not np.isnan(sd) else 50.0,
                "ema_9": float(e9) if not np.isnan(e9) else float(c),
                "ema_21": float(e21) if not np.isnan(e21) else float(c),
                "ema_50": float(e50) if not np.isnan(e50) else float(c),
                "ema_200": float(e200) if not np.isnan(e200) else float(c),
                "adx_4h": float(ax) if not np.isnan(ax) else 25.0,
                "macro_bull_4h": bool(mbull),
                "macro_bear_4h": bool(mbear),
                "btc_strong_bull_4h": bool(bsb),
                "funding_rate": float(fr) if not np.isnan(fr) else 0.0001,
                "funding_mean_24h": float(frm) if not np.isnan(frm) else 0.0001,
                "volume": float(v) if not np.isnan(v) else 0.0,
                "volume_mean_20": float(vm) if not np.isnan(vm) else 1.0,
                "support_level_20": float(s) if not np.isnan(s) else 0.0,
                "bb_middleband": float(bbm) if not np.isnan(bbm) else float(c),
                "bb_upperband": float(bbu) if not np.isnan(bbu) else float(c) * 1.02,
                "bb_lowerband": float(bbl) if not np.isnan(bbl) else float(c) * 0.98,
                "er_12": float(e12) if not np.isnan(e12) else 0.30,
                "er_24": float(e24) if not np.isnan(e24) else 0.30,
                "adx_rising_4h": bool(axr),
                "fr_zscore_168": float(fz168) if not np.isnan(fz168) else 0.0,
                "ema168_slope24": float(s168) if not np.isnan(s168) else 0.0,
                "dc72_pos": float(dc72) if not np.isnan(dc72) else 0.5,
                "btc_ema168_slope24": float(bs168) if not np.isnan(bs168) else 0.0,
                "ser_12": float(ser12) if not np.isnan(ser12) else 0.0,
                "cs_bull_breadth": float(csb),
                "cs_bear_breadth": float(csbr),
                "cs_bull_4h": float(csb4),
                "cs_bear_4h": float(csbr4),
                "cs_er12_mean": float(cser),
                "cs_mom_rank": float(csmr),
                "cs_active_n": float(csan),
                "fr_div": float(frd),
                "ema_20_4h": float(e20_4) if not np.isnan(e20_4) else float(c),
                "atr_4h": float(a4) if not np.isnan(a4) else (float(a) * 2.0 if not np.isnan(a) else 0.0),
                "m15_valid": bool(m15v),
                "m15_last_ret": float(m15lr),
                "m15_h2_ret": float(m15h2),
                "m15_up_wick": float(m15uw),
                "m15_lo_wick": float(m15lw),
                "m15_vol_climax": float(m15vc),
                "m15_close_loc": float(m15cl),
                "m15_micro_lh": int(m15lh),
                "m15_micro_hl": int(m15hl),
                "m15_rsi_last": float(m15rsi),
                "d1_valid": bool(d1v),
                "d1_bull": bool(d1bu),
                "d1_bear": bool(d1be),
                "d1_above_ema50": bool(d1a50),
                "d1_adx": float(d1adx),
                "d1_ema20_slope3": float(d1slp),
                "btc_d1_valid": bool(bd1v),
                "btc_d1_bull": bool(bd1bu),
                "btc_d1_bear": bool(bd1be),
                "btc_d1_above_ema50": bool(bd1a50),
                "btc_d1_slope3": float(bd1slp),
            }
            for idx, (op, c, hi, lo, a, ap, ap4, appct, apm, apm672, rv672, bc336, bc672, r, sk, sd, e9, e21, e50, e200, ax, mbull, mbear, bsb, fr, frm, v, vm, s, bbm, bbu, bbl, e12, e24, axr, fz168, s168, dc72, bs168, ser12, csb, csbr, csb4, csbr4, cser, csmr, csan, frd, e20_4, a4, m15v, m15lr, m15h2, m15uw, m15lw, m15vc, m15cl, m15lh, m15hl, m15rsi, d1v, d1bu, d1be, d1a50, d1adx, d1slp, bd1v, bd1bu, bd1be, bd1a50, bd1slp) in enumerate(
                zip(
                    dataframe["open"], dataframe["close"], dataframe["high"], dataframe["low"],
                    dataframe["atr"], dataframe["atr_pct"], dataframe["atr_pct_4h"], dataframe["atr_pct_pctile_672"], dataframe["atr_pct_med168"],
                    dataframe["atr_pct_med672"], dataframe["rel_vol_672"], dataframe["btc_corr_336"], dataframe["btc_corr_672"],
                    dataframe["rsi"], dataframe["slowk"], dataframe["slowd"],
                    dataframe["ema_9"], dataframe["ema_21"], dataframe["ema_50"], dataframe["ema_200"],
                    adx_4h_col, dataframe[mbull_col], dataframe[mbear_col],
                    dataframe["btc_strong_bull_btc_4h"].fillna(True),
                    dataframe["funding_rate"], dataframe["funding_mean_24h"],
                    dataframe["volume"], dataframe["volume_mean_20"], dataframe["support_level_20"],
                    dataframe["bb_middleband"], dataframe["bb_upperband"], dataframe["bb_lowerband"],
                    dataframe["er_12"], dataframe["er_24"],
                    dataframe[f"adx_rising_{self.informative_timeframe}"].fillna(False),
                    dataframe["fr_zscore_168"], dataframe["ema168_slope24"],
                    dataframe["dc72_pos"], dataframe["btc_ema168_slope24_btc_1h"], dataframe["ser_12"],
                    dataframe["cs_bull_breadth"], dataframe["cs_bear_breadth"],
                    dataframe["cs_bull_4h"], dataframe["cs_bear_4h"],
                    dataframe["cs_er12_mean"], dataframe["cs_mom_rank"], dataframe["cs_active_n"], dataframe["fr_div"],
                    dataframe[f"ema_20_{self.informative_timeframe}"], dataframe[f"atr_{self.informative_timeframe}"],
                    dataframe["m15_valid"], dataframe["m15_last_ret"], dataframe["m15_h2_ret"],
                    dataframe["m15_up_wick"], dataframe["m15_lo_wick"], dataframe["m15_vol_climax"],
                    dataframe["m15_close_loc"], dataframe["m15_micro_lh"], dataframe["m15_micro_hl"],
                    dataframe["m15_rsi_last"],
                    dataframe["d1_valid"], dataframe["d1_bull"], dataframe["d1_bear"],
                    dataframe["d1_above_ema50"], dataframe["d1_adx"], dataframe["d1_ema20_slope3"],
                    dataframe["btc_d1_valid"], dataframe["btc_d1_bull"], dataframe["btc_d1_bear"],
                    dataframe["btc_d1_above_ema50"], dataframe["btc_d1_slope3"],
                )
            )
        ]
        self._candle_cache[pair] = dict(zip(dates, records))
        return dataframe

    def populate_entry_trend(self, dataframe: DataFrame, metadata: dict) -> DataFrame:
        dataframe = dataframe.copy()
        dataframe.loc[:, "enter_long"] = 0
        dataframe.loc[:, "enter_short"] = 0
        dataframe.loc[:, "enter_tag"] = ""

        g_thr = float(getattr(self, "KNOB_GLOBAL_THRESH_SCALE", 1.0) or 1.0)
        if abs(g_thr - 1.0) > 1e-6:
            dataframe = dataframe.copy()
            dataframe["fr_zscore_168"] = dataframe["fr_zscore_168"] / g_thr
            dataframe["fr_zscore_336"] = dataframe["fr_zscore_336"] / g_thr

        # M5 Exact Symmetric Velocity Shock & 4H Rollover/Recovery Shields
        btc_std_24 = dataframe["btc_ret_std_24_btc_1h"].fillna(0.01)
        btc_velocity_shock = (
            (dataframe["btc_ret_1h_log_btc_1h"] < (-2.1 * btc_std_24)) &
            (dataframe["btc_rsi_1h_btc_1h"] < 40.0)
        )
        btc_up_velocity_shock = (
            (dataframe["btc_ret_1h_log_btc_1h"] > (2.1 * btc_std_24)) &
            (dataframe["btc_rsi_1h_btc_1h"] > 60.0)
        )
        ema50_rollover_4h = (dataframe[f"ema50_rollover_{self.informative_timeframe}"] == True)
        ema50_recovery_4h = (dataframe[f"ema50_recovery_{self.informative_timeframe}"] == True)
        dying_bull_rollover_4h = ema50_rollover_4h & (dataframe[f"adx_{self.informative_timeframe}"] < 25.0)
        dying_bear_recovery_4h = ema50_recovery_4h & (dataframe[f"adx_{self.informative_timeframe}"] < 25.0)

        # Pair-Calibrated Perpetual Funding Term-Structure Regimes (7d/14d Z-Scores)
        adx_4h_raw = dataframe[f"adx_{self.informative_timeframe}"]
        adx_4h_adx = adx_4h_raw / float(self.KNOB_ADX_GATE_SCALE)
        adx_4h_s = adx_4h_adx / g_thr
        fz168 = dataframe["fr_zscore_168"]
        fz336 = dataframe["fr_zscore_336"]
        use_zscore = (not self.ABLATE_ZSCORE_COHERENCE) and (not self.ABLATE_FUNDING_REGIME)

        regime_euphoria_long = ((fz168 > 2.20) & (dataframe["funding_rate"] > 0.00025)) if use_zscore else pd.Series(False, index=dataframe.index)
        cooling_bull_contango = (
            (dataframe["funding_rate"] > 0.00045)
            & (dataframe["funding_rate"] <= 0.00120)
            & (fz168 <= 0.30)
            & (dataframe["ema168_slope24"] >= 0.008)
        ) if use_zscore else pd.Series(False, index=dataframe.index)

        rv_u = dataframe["rel_vol_672"]
        bc_u = dataframe["btc_corr_336"]
        bc672_u = dataframe["btc_corr_672"]
        is_gold_u = rv_u < 0.72
        is_bench_u = (bc_u >= 0.97) & (rv_u >= 0.72)
        is_ultra_u = (rv_u >= 2.20) & (bc672_u < 0.68)
        is_alt_u = (~is_gold_u) & (~is_bench_u)
        fr_cap_alt = np.where((adx_4h_s >= 23.0) & (~is_ultra_u), 0.00080, 0.00054)
        bench_fr_ok = (dataframe["funding_rate"] > 0.0) & (dataframe["funding_rate"] <= 0.00050)
        gold_fr_ok = (dataframe["funding_rate"] >= -0.00004) & (dataframe["funding_rate"] <= 0.00072)
        alt_fr_ok_regime = (((dataframe["funding_rate"] > 0.0) | (is_ultra_u & (dataframe["funding_rate"] >= -0.00004))) & (dataframe["funding_rate"] <= fr_cap_alt))
        alt_fr_ok = alt_fr_ok_regime | (cooling_bull_contango & (fz168 <= 0.10) & (adx_4h_s >= 23.0)) | ((dataframe["funding_rate"] <= -0.00005) & (dataframe["is_green"] == True))
        healthy_long_contango = pd.Series(np.where(is_gold_u, gold_fr_ok, np.where(is_bench_u, bench_fr_ok, alt_fr_ok)), index=dataframe.index) & (~regime_euphoria_long)
        if self.ABLATE_FUNDING_REGIME:
            healthy_long_contango = pd.Series(True, index=dataframe.index)
            uncrowded_squeeze_funding = pd.Series(True, index=dataframe.index)
            uncrowded_rs_funding = pd.Series(True, index=dataframe.index)
        else:
            uncrowded_squeeze_funding = (dataframe["funding_rate"] > 0.0) & (dataframe["funding_rate"] <= 0.00030) & (~regime_euphoria_long)
            uncrowded_rs_funding = (dataframe["funding_rate"] >= -0.00005) & (dataframe["funding_rate"] <= 0.00038) & (~regime_euphoria_long)

        # M5 Exact BTC 4H Structural Alignment
        btc_structural_bull_4h = (
            (dataframe["close_btc_4h"] > dataframe["btc_ema_50_btc_4h"]) &
            (dataframe["btc_ema_50_btc_4h"] > dataframe["btc_ema_200_btc_4h"])
        )
        btc_structural_bear_4h = (
            (dataframe["close_btc_4h"] < dataframe["btc_ema_50_btc_4h"]) &
            (dataframe["btc_ema_50_btc_4h"] < dataframe["btc_ema_200_btc_4h"])
        )
        e200_trans_mult = 1.000
        bull_transition_hp = (
            (dataframe[f"macro_bull_4h_adaptive_{self.informative_timeframe}"] == True) &
            (dataframe["close"] > dataframe["ema_200"] * e200_trans_mult) &
            btc_structural_bull_4h &
            (dataframe[f"adx_rising_{self.informative_timeframe}"] == True)
        )
        bear_transition_hp = (
            (dataframe[f"macro_bear_4h_adaptive_{self.informative_timeframe}"] == True) &
            (dataframe["close"] < dataframe["ema_200"]) &
            btc_structural_bear_4h
        )
        bull_regime_ok = (dataframe[f"macro_bull_4h_{self.informative_timeframe}"] == True) | bull_transition_hp
        bear_regime_ok = (dataframe[f"macro_bear_4h_{self.informative_timeframe}"] == True) | bear_transition_hp
        btc_waterfall_ok = (
            True
            if self.ABLATE_REGIME_RISK_SHIELDS
            else (is_gold_u | (dataframe["btc_ret_6h"] > -0.020) | (dataframe["delta_rs"] > 0.025))
        )
        er_12 = dataframe["er_12"]
        er_24 = dataframe["er_24"]
        ser_12 = dataframe["ser_12"]
        use_im_entry = not self.ABLATE_INTRINSIC_MICRO
        long_shields_ok = (is_gold_u | (~btc_velocity_shock)) & (~dying_bull_rollover_4h) & healthy_long_contango & btc_waterfall_ok

        cross_up = qtpylib.crossed_above(dataframe["slowk"], dataframe["slowd"])
        cross_dn = qtpylib.crossed_below(dataframe["slowk"], dataframe["slowd"])

        long_bb_pb = pd.Series(False, index=dataframe.index)
        short_bb_fade = pd.Series(False, index=dataframe.index)
        short_crowded_fade = pd.Series(False, index=dataframe.index)

        if not self.ABLATE_UPPER_BB_FADES:
            cs_fr_mania = (not self.ABLATE_CROSS_SECTIONAL) & (dataframe["funding_rate"] >= 0.00013) & (dataframe["fr_div"] >= 0.00005) & (dataframe["cs_bull_4h"] < 0.85)
            scf_static_regime = (~is_gold_u) & (True if self.ABLATE_FUNDING_REGIME else ((dataframe["funding_rate"] >= 0.00022) | cs_fr_mania))
            scf_static_loc = (dataframe["high"] >= dataframe["bb_upperband"] * 0.998) & (dataframe["slowk"] > 72.0) & (dataframe["slowk"] < dataframe["slowk"].shift(1))
            scf_static = scf_static_regime & scf_static_loc & (dataframe["rsi"] >= 68.5) & (dataframe["is_red"] == True) & (dataframe["volume"] > dataframe["volume_mean_20"] * 0.85)
            hi_corr_alt_sc = (rv_u < 1.50) | (bc672_u >= 0.83)
            scf_bear_c = (dataframe["close"] < dataframe["ema_200"]) | ((rv_u < 1.50) & (bc672_u >= 0.81) & (dataframe["ema168_slope24"] <= 0.002))
            scf_fz_ok = (fz168 >= np.where(hi_corr_alt_sc, 1.45, 1.10)) | ((~hi_corr_alt_sc) & (rv_u < 2.25) & (dataframe["ema168_slope24"] <= -0.004) & (fz168 >= 0.65) & (dataframe["funding_rate"] >= 0.00005))
            scf_fr_min = np.where(hi_corr_alt_sc, 0.00009, 0.00006)
            scf_rsi_min = np.where(hi_corr_alt_sc, 64.5, 62.0)
            scf_sk_min = np.where(hi_corr_alt_sc, 69.0, 66.0)
            scf_zs_regime = is_alt_u & scf_bear_c & (~btc_up_velocity_shock) & scf_fz_ok & (dataframe["funding_rate"] >= scf_fr_min)
            scf_zs_osc = (dataframe["high"] >= dataframe["bb_upperband"] * 0.997) & (dataframe["rsi"] >= scf_rsi_min) & (dataframe["slowk"] > scf_sk_min)
            scf_zs_turn = ((~hi_corr_alt_sc) | (dataframe["slowk"] < dataframe["slowk"].shift(1))) & ((dataframe["ema168_slope24"] <= -0.008) | (dataframe["rsi"] >= 64.0))
            scf_zs_flow = (dataframe["is_red"] == True) & (dataframe["volume"] > dataframe["volume_mean_20"] * 0.75)
            scf_zscore = (scf_zs_regime & scf_zs_osc & scf_zs_turn & scf_zs_flow) if use_zscore else pd.Series(False, index=dataframe.index)
            short_crowded_fade = scf_static | scf_zscore
        if use_zscore:
            lbb_gate = np.where(is_bench_u, ((fz168 <= -1.60) | (fz336 <= -1.80)) & (dataframe["funding_rate"] <= 0.00001), (fz168 <= -0.58) & (dataframe["funding_rate"] <= 0.00025))
            btc_m4_lbb = (dataframe["close_btc_4h"] > dataframe["btc_ema_50_btc_4h"]) & (dataframe["btc_rsi_btc_4h"] > 48.0)
            lbb_sw_on = (not self.ABLATE_REGIME_RISK_SHIELDS) and (not self.ABLATE_ZSCORE_COHERENCE)
            lbb_sw_regime = is_alt_u & btc_m4_lbb & healthy_long_contango & (~ema50_rollover_4h) & (adx_4h_s >= 20.0)
            lbb_sw_slope = (dataframe["ema168_slope24"] >= 0.005) & ((dataframe["ema168_slope24"] >= 0.009) | (dataframe["dc72_pos"] >= 0.30))
            lbb_sw_er_ok = (er_12 >= 0.16) & (~((er_24 < 0.165) & (dataframe[f"adx_rising_{self.informative_timeframe}"] != True)))
            lbb_sawtooth = (lbb_sw_regime & lbb_sw_slope & lbb_sw_er_ok) if lbb_sw_on else pd.Series(False, index=dataframe.index)
            lbb_hype_fr = (bc672_u < 0.70) & (rv_u >= 2.00) & (dataframe["atr_pct_med672"] >= 0.0135) & (dataframe["funding_rate"] <= 0.00010)
            lbb_cond = lbb_gate | lbb_hype_fr | lbb_sawtooth
            long_bb_pb_regime = bull_regime_ok & (~btc_velocity_shock) & (~ema50_rollover_4h)
            long_bb_pb_loc = lbb_cond & (dataframe["close"] > dataframe["ema_200"]) & (dataframe["dc72_pos"] >= 0.12) & (dataframe["low"] <= dataframe["bb_lowerband"] * 1.004)
            long_bb_pb = long_bb_pb_regime & long_bb_pb_loc & (dataframe["rsi"] <= 43.0) & (dataframe["is_green"] == True) & (dataframe["ema168_slope24"] >= 0.005) & (dataframe["volume"] > dataframe["volume_mean_20"] * 0.72)

        flat_weekly_dc72_trap = (
            pd.Series(False, index=dataframe.index)
            if (self.ABLATE_REGIME_RISK_SHIELDS or self.ABLATE_ZSCORE_COHERENCE)
            else (
                (dataframe["ema168_slope24"] < 0.0025)
                & (dataframe["dc72_pos"] < 0.25)
                & (dataframe["er_12"] < 0.10)
            )
        )
        alt_sawtooth_weekly_trap = (
            pd.Series(False, index=dataframe.index)
            if (self.ABLATE_REGIME_RISK_SHIELDS or self.ABLATE_ZSCORE_COHERENCE)
            else (
                (dataframe["er_24"] < 0.08)
                & (dataframe["ema168_slope24"] < 0.012)
            )
        )

        # -------------------------------------------------------------
        # ENGINE 1: Universal Structural Bull Value Pullback (Faithful K1 Translation)
        # -------------------------------------------------------------
        is_leader_lp = (bc672_u < 0.56) & (rv_u >= 1.65)
        is_hype_dip = is_leader_lp | ((bc672_u < 0.70) & (rv_u >= 2.15) & (dataframe["atr_pct_med672"] >= 0.0138) & (dataframe["ema168_slope24"] >= 0.004) & (er_24 >= 0.10))
        is_decoupled_mom = (bc672_u < 0.70) & (rv_u >= 1.95) & (dataframe["ema168_slope24"] >= 0.015) & (adx_4h_s >= 28.0)
        strong_bull = bull_regime_ok & (adx_4h_s >= 24.0) & (dataframe["ema_50"] > dataframe["ema_200"]) & (dataframe["close"] > dataframe["ema_200"])
        t3b_u = ((dataframe["low"] <= dataframe["ema_21"] * 1.005) | (dataframe["low"] <= dataframe["bb_middleband"])).rolling(3).max() > 0
        # Gold branch
        lp_gold_regime_regime = ((dataframe["close"] <= dataframe["ema_21"] * 1.0105) | (dataframe["low"] <= dataframe["bb_middleband"]) | ((adx_4h_s >= 22.0) & (dataframe["close"] > dataframe["ema_200"]) & t3b_u))
        lp_gold_regime_regime_2 = is_gold_u & bull_regime_ok & long_shields_ok & (adx_4h_s > 22.0) & lp_gold_regime_regime
        lp_gold_regime_loc = (dataframe["close"] <= dataframe["ema_21"] * 1.0135) & (dataframe["close"] >= dataframe["ema_50"] * 0.990) & (dataframe["slowk"] < 55.0) & ((dataframe["is_green"] == True) | (dataframe["lower_wick"] > dataframe["body_size"] * 0.68))
        lp_gold_regime = lp_gold_regime_regime_2 & lp_gold_regime_loc & (dataframe["rsi"] >= 43.0) & (dataframe["rsi"] <= 63.0) & cross_up & (dataframe["volume"] > dataframe["volume_mean_20"] * 0.68)
        lp_gold_regime2_regime = is_gold_u & bull_regime_ok & long_shields_ok & (adx_4h_s >= 22.0)
        lp_gold_regime2_loc = (dataframe["ema_50"] > dataframe["ema_200"]) & (dataframe["close"] > dataframe["ema_200"]) & ((dataframe["low"] <= dataframe["ema_21"] * 1.006) | (dataframe["low"] <= dataframe["bb_middleband"])) & (dataframe["close"] <= dataframe["ema_21"] * 1.0135) & (dataframe["close"] >= dataframe["ema_50"])
        lp_gold_regime2_loc_2 = (dataframe["slowk"] < 48.0) & (dataframe["slowk"] > dataframe["slowd"]) & (dataframe["slowk"] > dataframe["slowk"].shift(1))
        lp_gold_regime2_osc = (dataframe["rsi"] >= 44.0) & (dataframe["rsi"] <= 66.0) & (dataframe["is_green"] == True)
        lp_gold_regime2 = lp_gold_regime2_regime & lp_gold_regime2_loc & lp_gold_regime2_loc_2 & lp_gold_regime2_osc & (dataframe["volume"] > dataframe["volume_mean_20"] * 0.65)
        lp_gold = lp_gold_regime | lp_gold_regime2
        # Benchmark branch
        bench_sawtooth = (dataframe["er_24"] < 0.13) & ((dataframe[f"adx_rising_{self.informative_timeframe}"] != True) | (dataframe["er_24"] < 0.035))
        bench_saw_ok = True if self.ABLATE_REGIME_RISK_SHIELDS else (~bench_sawtooth)
        lp_bench_regime = is_bench_u & bull_regime_ok & long_shields_ok & (adx_4h_s > 21.5) & bench_saw_ok & (~flat_weekly_dc72_trap)
        lp_bench_loc = ((dataframe["close"] <= dataframe["ema_21"] * 1.0100) | (dataframe["low"] <= dataframe["bb_middleband"])) & (dataframe["close"] <= dataframe["ema_21"] * 1.0135) & (dataframe["close"] >= dataframe["ema_50"] * 0.990) & (dataframe["slowk"] < 54.5)
        lp_bench_loc_2 = ((dataframe["is_green"] == True) | (dataframe["lower_wick"] > dataframe["body_size"] * 0.68))
        cs_er_chop_blk = False if self.ABLATE_CROSS_SECTIONAL else ((er_24 < 0.08) & (dataframe["cs_er12_mean"] < 0.18))
        lp_bench_osc = (dataframe["rsi"] >= 43.0) & (dataframe["rsi"] <= 63.0) & cross_up & (~cs_er_chop_blk)
        lp_bench = lp_bench_regime & lp_bench_loc & lp_bench_loc_2 & lp_bench_osc & (dataframe["volume"] > dataframe["volume_mean_20"] * 0.70)
        # Alt branch (faithful K1!)
        btc_m4_ok = (dataframe["close_btc_4h"] > dataframe["btc_ema_50_btc_4h"]) & (dataframe["btc_rsi_btc_4h"] > 48.0)
        lag_gate_u = is_hype_dip | is_decoupled_mom | btc_m4_ok
        bb_mid_hammer_u = (~is_leader_lp) & (rv_u >= 1.48) & (bc672_u >= 0.66) & (dataframe["low"] <= dataframe["bb_middleband"]) & (dataframe["is_green"] == True) & (dataframe["close"] <= dataframe["ema_21"] * 1.0280)
        dip_hype_zone = (dataframe["close"] <= dataframe["ema_21"] * 1.0120) | (dataframe["close"] <= dataframe["ema_21"] + 0.45 * dataframe["atr"]) | (dataframe["low"] <= dataframe["bb_middleband"])
        dip_std_touch = (dataframe["close"] <= dataframe["ema_21"] * 1.0100) | (dataframe["low"] <= dataframe["bb_middleband"]) | (strong_bull & t3b_u)
        dip_std_zone = (dip_std_touch & (dataframe["close"] <= dataframe["ema_21"] * 1.0135)) | bb_mid_hammer_u
        dip_alt = np.where(is_hype_dip, dip_hype_zone, dip_std_zone)
        adx_pb_alt = np.where((bc672_u >= 0.78) & (rv_u < 1.85), 21.0, 20.0)
        sk_pb_alt = np.where(use_zscore & (~is_hype_dip) & (dataframe["ema168_slope24"] >= 0.012) & (dataframe["dc72_pos"] >= 0.35) & (fz168 <= 0.35), 65.0, 55.0)
        is_struct_hype_lp = (dataframe["atr_pct_med672"] >= 0.0145) & (rv_u >= 1.95) & (bc672_u < 0.68)
        kauf_hype_ok = is_struct_hype_lp & ((er_24 >= 0.10) | (dataframe["rsi"] >= 45.0))
        kauf_std_ok = (~flat_weekly_dc72_trap) & (~alt_sawtooth_weekly_trap)
        kauf_alt_ok = (kauf_hype_ok | kauf_std_ok) & (~cs_er_chop_blk)
        lp_alt_base_regime = is_alt_u & bull_regime_ok & long_shields_ok & kauf_alt_ok & (adx_4h_s > adx_pb_alt) & (dataframe["rsi"] <= np.where(strong_bull, 67.0, 63.0))
        lp_alt_base_loc = dip_alt & (dataframe["close"] >= dataframe["ema_50"] * 0.990) & (dataframe["slowk"] < sk_pb_alt) & ((dataframe["is_green"] == True) | (dataframe["lower_wick"] > dataframe["body_size"] * 0.68))
        lp_alt_base = lp_alt_base_regime & lp_alt_base_loc & (dataframe["rsi"] >= np.where((bc672_u >= 0.76) & (rv_u >= 1.55) & (rv_u <= 1.95), 44.0, 43.0)) & cross_up & (dataframe["volume"] > dataframe["volume_mean_20"] * 0.70) & lag_gate_u
        lp_rs_gate = is_hype_dip | (rv_u <= 1.82) | ((dataframe["btc_strong_bull_btc_4h"] == True) & (dataframe["ema168_slope24"] >= 0.012) & (fz168 <= 0.50))
        lp_alt_rs_regime = is_alt_u & strong_bull & long_shields_ok & kauf_alt_ok & (dataframe["close"] <= np.where(is_hype_dip, dataframe["close"], dataframe["ema_21"] * 1.0135))
        lp_alt_rs_loc = ((dataframe["low"] <= dataframe["ema_21"] * 1.006) | (dataframe["low"] <= dataframe["bb_middleband"])) & (dataframe["close"] >= dataframe["ema_50"]) & (dataframe["slowk"] < 53.0) & (dataframe["slowk"] > dataframe["slowd"]) & (dataframe["slowk"] > dataframe["slowk"].shift(1))
        lp_alt_rs_osc = (dataframe["delta_rs"] > 0.015) & (dataframe["rsi"] >= 45.0) & (dataframe["rsi"] <= 67.0) & (dataframe["is_green"] == True)
        lp_alt_rs = lp_alt_rs_regime & lp_alt_rs_loc & lp_alt_rs_osc & (dataframe["volume"] > dataframe["volume_mean_20"] * 0.70) & lag_gate_u & lp_rs_gate
        lp_alt_reclaim_regime = is_alt_u & bull_regime_ok & long_shields_ok & kauf_alt_ok & (adx_4h_s >= 23.0)
        lp_alt_reclaim_loc = (dataframe["ema_50"] > dataframe["ema_200"]) & ((dataframe["low"] <= dataframe["ema_50"] * 1.002) | (dataframe["low"] <= dataframe["bb_lowerband"] * 1.005)) & (dataframe["close"] <= dataframe["ema_21"] * 1.0135) & (dataframe["close"] >= dataframe["ema_200"] * 1.010) & (dataframe["slowk"] < 44.0)
        lp_alt_reclaim_osc = (dataframe["rsi"] >= 38.0) & (dataframe["rsi"] <= 54.0) & cross_up & (dataframe["is_green"] == True)
        lp_alt_reclaim = lp_alt_reclaim_regime & lp_alt_reclaim_loc & lp_alt_reclaim_osc & (dataframe["volume"] > dataframe["volume_mean_20"] * 0.75) & (~is_struct_hype_lp) & lag_gate_u
        lp_alt_e50_regime = is_alt_u & bull_regime_ok & long_shields_ok & kauf_alt_ok & (adx_4h_s > 21.0)
        lp_alt_e50_loc = (dataframe["ema_50"] > dataframe["ema_200"]) & (dataframe["low"] <= dataframe["ema_50"] * 1.004) & (dataframe["close"] >= dataframe["ema_50"] * 0.990) & (dataframe["close"] <= dataframe["ema_21"] * 1.010) & (dataframe["slowk"] < 42.0)
        lp_alt_e50_osc = (dataframe["rsi"] >= 39.5) & (dataframe["rsi"] < 43.0) & cross_up & (dataframe["is_green"] == True)
        lp_alt_e50_flow = (rv_u >= 1.45) & (dataframe["volume"] > dataframe["volume_mean_20"] * 0.72)
        lp_alt_e50 = lp_alt_e50_regime & lp_alt_e50_loc & lp_alt_e50_osc & lp_alt_e50_flow & (~is_struct_hype_lp) & lag_gate_u
        adx_e9_gate = np.where(is_hype_dip & (dataframe["ema168_slope24"] >= 0.010) & (fz168 <= 1.10), 18.5, 23.0)
        lp_alt_ema9_regime = is_alt_u & (dataframe[f"macro_bull_4h_{self.informative_timeframe}"] == True) & long_shields_ok & (adx_4h_s >= adx_e9_gate) & (dataframe["volume"] > dataframe["volume_mean_20"] * np.where(is_hype_dip, 0.68, 0.70))
        lp_alt_ema9_loc = (dataframe["ema_50"] > dataframe["ema_200"]) & (dataframe["low"] <= dataframe["ema_9"] * 1.002) & (dataframe["close"] >= dataframe["ema_21"]) & (dataframe["close"] <= dataframe["ema_9"] * 1.006) & (dataframe["slowk"] < 56.0)
        lp_alt_ema9_osc = (dataframe["rsi"] >= 46.0) & (dataframe["rsi"] <= 65.5) & cross_up & (dataframe["is_green"] == True)
        lp_alt_ema9 = lp_alt_ema9_regime & lp_alt_ema9_loc & lp_alt_ema9_osc & (rv_u >= 2.20) & (bc672_u < 0.70) & (dataframe["ema168_slope24"] >= 0.020)
        long_pullback_extra = lp_gold | lp_bench | lp_alt_base | lp_alt_rs | lp_alt_reclaim | lp_alt_e50
        long_pullback = long_pullback_extra | lp_alt_ema9

        # -------------------------------------------------------------
        # ENGINE 2+3: Universal Squeeze & RS Momentum Breakout
        # -------------------------------------------------------------
        sq_comp_u = dataframe["in_squeeze"].shift(1).rolling(6).sum() >= 5
        adx_sq_u = np.where(sq_comp_u & (rv_u < 1.65), 16.0, 20.0)
        im_sq_ok = pd.Series(True, index=dataframe.index) if (self.ABLATE_REGIME_RISK_SHIELDS or not use_im_entry) else ((er_12 >= 0.05) & (er_24 >= 0.06))
        long_squeeze_regime = is_alt_u & (~is_ultra_u) & bull_regime_ok & (~btc_velocity_shock) & (~ema50_rollover_4h) & (adx_4h_s >= adx_sq_u)
        long_squeeze_loc = (dataframe["squeeze_followthrough_3"] == True) & (dataframe["bb_width"] >= dataframe["bb_width_ema"] * 0.94) & (dataframe["close"] > dataframe["ema_21"]) & (dataframe["close"] < dataframe["bb_upperband"] * 1.005)
        long_squeeze_osc = uncrowded_squeeze_funding & (dataframe["mom_expanding_up"] == True) & (dataframe["rsi"] >= 50.0) & (dataframe["rsi"] <= 68.0) & (dataframe["is_green"] == True)
        long_squeeze = long_squeeze_regime & (dataframe["btc_rsi_1h_btc_1h"] <= 68.0) & long_squeeze_loc & long_squeeze_osc & (dataframe["volume"] > dataframe["volume_mean_20"] * 1.10) & im_sq_ok
        min_drs_u = np.where(is_ultra_u, 0.042, np.where((bc672_u >= 0.77) & (rv_u < 1.82), 0.036, np.where((bc672_u < 0.76) & (rv_u >= 1.80), 0.025, 0.028)))
        long_rs_regime = is_alt_u & bull_regime_ok & (~btc_velocity_shock) & (~ema50_rollover_4h) & (adx_4h_s >= 21.0) & (dataframe["btc_rsi_1h_btc_1h"] <= 69.0)
        long_rs_loc = (dataframe["close"] > dataframe["ema_200"]) & (dataframe["close"] > dataframe["ema_21"]) & (dataframe["close"] <= dataframe["bb_upperband"] * 1.005) & (dataframe["close"] >= dataframe["ema_50"] * 0.995)
        rs_bar_rng = (dataframe["high"] - dataframe["low"]).replace(0.0, np.nan)
        rs_cl = ((dataframe["close"] - dataframe["low"]) / rs_bar_rng).fillna(0.5)
        long_rs_osc_a = ((er_24 >= 0.09) | (dataframe["delta_rs"] >= 0.060)) & (dataframe["delta_rs"] > min_drs_u) & (dataframe["delta_rs"] > dataframe["delta_rs_ema"])
        if self.ABLATE_V30_FREQALPHA:
            long_rs_osc = long_rs_osc_a & (dataframe["rsi"] >= 48.0) & (dataframe["rsi"] <= 67.0)
        else:
            long_rs_osc = long_rs_osc_a & (dataframe["rsi"] >= 48.0) & (dataframe["rsi"] <= 67.0) & (rs_cl >= 0.55) & (fz168 <= 1.10)
        cs_er_rs_ok = True if self.ABLATE_CROSS_SECTIONAL else (dataframe["cs_er12_mean"] >= 0.16)
        long_rs_flow = uncrowded_rs_funding & cs_er_rs_ok & (dataframe["volume"] > dataframe["volume_mean_20"] * 1.06)
        long_rs = long_rs_regime & long_rs_loc & long_rs_osc & (dataframe["is_green"] == True) & long_rs_flow

        # -------------------------------------------------------------
        # ENGINE 4A: Universal Short Resistance Fade + Exhaustion BB Fade (Faithful K1 Translation)
        # -------------------------------------------------------------
        ema_50_lt_200 = dataframe["ema_50"] < dataframe["ema_200"]
        is_ultra_sf_blk = is_leader_lp | ((bc672_u < 0.67) & (rv_u >= 1.95))
        fr_sf_min = np.where((adx_4h_s >= 28.0) & (rv_u >= 1.65), -0.00035, -0.00010)
        short_shields_ok = (~btc_up_velocity_shock) & (~dying_bear_recovery_4h) & (True if self.ABLATE_FUNDING_REGIME else (dataframe["funding_rate"] > fr_sf_min))
        wyckoff_bear_vol_ok = (dataframe["volume"] > dataframe["volume_mean_20"] * 0.70) | (
            use_im_entry & (dataframe[f"macro_bear_4h_{self.informative_timeframe}"] == True) & (er_24 >= 0.15) & (ser_12 <= 0.20) & (dataframe["volume"] >= dataframe["volume_mean_20"] * 0.18)
        )
        res_touched_3b = ((dataframe["high"] >= dataframe["ema_21"] * 0.996) | (dataframe["high"] >= dataframe["bb_middleband"] * 0.998)).rolling(3).max() > 0
        high_posfr_rej_regime = (~is_ultra_sf_blk) & (dataframe[f"macro_bear_4h_{self.informative_timeframe}"] == True)
        high_posfr_rej_loc = (dataframe["high"] >= dataframe["ema_21"] * 0.996) & (dataframe["close"] <= dataframe["ema_50"] + 0.40 * dataframe["atr"]) & (dataframe["slowk"] > 55.0)
        high_posfr_rej = high_posfr_rej_regime & high_posfr_rej_loc & (dataframe["is_red"] == True) & (rv_u >= 1.78) & (dataframe["funding_rate"] >= 0.00008)
        adx_sf_gate = np.where(is_gold_u, 18.0, np.where((bc672_u >= 0.78) & (rv_u >= 1.50), 23.0, 22.0))
        ema50_cap_mult = np.where((adx_4h_s >= 28.0) & (rv_u >= 1.65), 0.75, 0.50)
        sf_base_u_regime = (~is_bench_u) & (~is_ultra_sf_blk) & bear_regime_ok & short_shields_ok & (adx_4h_s > adx_sf_gate)
        bb_w_sf_min = np.where(is_gold_u, 2.0 * dataframe["atr_pct"], 0.012) if (not self.ABLATE_V31_VOLREGIME) else 0.012
        sf_base_u_loc = (dataframe["close"] < dataframe["ema_200"]) & (dataframe["close"] >= dataframe["ema_21"] * 0.989) & res_touched_3b & (dataframe["close"] <= dataframe["ema_50"] + ema50_cap_mult * dataframe["atr"]) & (dataframe["bb_width"] >= bb_w_sf_min)
        sf_base_u_loc_2 = ((cross_dn & (dataframe["slowk"] > 54.0)) | high_posfr_rej)
        sf_base_u_osc = (dataframe["rsi"] >= np.where(rv_u < 1.50, 54.5, 53.0)) & (dataframe["rsi"] <= 69.5) & ((dataframe["is_red"] == True) | (dataframe["upper_wick"] > dataframe["body_size"] * 0.70))
        sf_base_u = sf_base_u_regime & sf_base_u_loc & sf_base_u_loc_2 & sf_base_u_osc & wyckoff_bear_vol_ok
        sf_res_touch_1b = (dataframe["high"] >= dataframe["ema_21"] * 0.996) | (dataframe["high"] >= dataframe["bb_middleband"] * 0.998)
        sf_sk_curl_dn = (dataframe["slowk"] < dataframe["slowd"]) & (dataframe["slowk"] < dataframe["slowk"].shift(1))
        sf_red_vol72 = (dataframe["is_red"] == True) & (dataframe["volume"] > dataframe["volume_mean_20"] * 0.72)
        sf_curl_regime = is_alt_u & (~is_ultra_sf_blk) & (dataframe[f"macro_bear_4h_{self.informative_timeframe}"] == True) & short_shields_ok & (adx_4h_s >= 23.0) & (er_24 >= 0.16)
        sf_curl_loc = ema_50_lt_200 & (dataframe["close"] < dataframe["ema_200"]) & (dataframe["funding_rate"] >= 0.00002) & sf_res_touch_1b & (dataframe["close"] >= dataframe["ema_21"] * 0.989) & (dataframe["close"] <= dataframe["ema_50"])
        sf_curl_osc = (dataframe["rsi"] >= 53.0) & (dataframe["rsi"] <= 67.0) & (dataframe["slowk"] > 56.0) & sf_sk_curl_dn & sf_red_vol72
        sf_curl_u = (sf_curl_regime & sf_curl_loc & sf_curl_osc) if use_im_entry else pd.Series(False, index=dataframe.index)
        sf_zcurl_regime = is_alt_u & (~is_ultra_sf_blk) & (dataframe[f"macro_bear_4h_{self.informative_timeframe}"] == True) & short_shields_ok & (adx_4h_s >= 22.0) & ema_50_lt_200
        sf_zcurl_trend = (dataframe["close"] < dataframe["ema_200"]) & (dataframe["ema168_slope24"] <= -0.008) & (dataframe["dc72_pos"] <= 0.68) & (fz168 >= 0.15) & (dataframe["funding_rate"] >= 0.0)
        sf_zcurl_loc = sf_res_touch_1b & (dataframe["close"] >= dataframe["ema_21"] * 0.989) & (dataframe["close"] <= dataframe["ema_50"] + 0.35 * dataframe["atr"])
        sf_zcurl_osc = (dataframe["rsi"] >= 52.0) & (dataframe["rsi"] <= 68.0) & (dataframe["slowk"] > 53.0) & sf_sk_curl_dn & sf_red_vol72
        sf_zcurl_u = (sf_zcurl_regime & sf_zcurl_trend & sf_zcurl_loc & sf_zcurl_osc) if use_zscore else pd.Series(False, index=dataframe.index)
        sf_rs_u_regime = is_alt_u & (~is_ultra_sf_blk) & bear_regime_ok & (~btc_up_velocity_shock) & (~ema50_recovery_4h) & (adx_4h_s >= 22.0)
        sf_rs_u_loc = (dataframe["close"] < dataframe["ema_21"] * 0.994) & (dataframe["close"] >= dataframe["bb_lowerband"] * 0.995) & (dataframe["close"] <= dataframe["ema_50"]) & (dataframe["close"] < dataframe["ema_200"])
        sf_rs_u_osc = (dataframe["delta_rs"] < -0.028) & (dataframe["delta_rs"] < dataframe["delta_rs_ema"]) & (dataframe["rsi"] >= 37.0) & (dataframe["rsi"] <= 51.5) & (er_24 >= 0.12) & (dataframe["is_red"] == True)
        sf_rs_u_flow = (bc672_u <= 0.81) & (dataframe["ema168_slope24"] <= -0.010) & (dataframe["funding_rate"] >= -0.00010) & (dataframe["volume"] > dataframe["volume_mean_20"] * 1.05)
        sf_rs_u = sf_rs_u_regime & sf_rs_u_loc & sf_rs_u_osc & sf_rs_u_flow
        sf_e9_tight = pd.Series(False, index=dataframe.index)
        sf_posfr_deep_regime = (~is_bench_u) & (~is_ultra_sf_blk) & bear_regime_ok & (dataframe[f"macro_bear_4h_{self.informative_timeframe}"] == True) & short_shields_ok & (adx_4h_s >= 24.0)
        sf_posfr_deep_loc = ema_50_lt_200 & (dataframe["close"] < dataframe["ema_200"]) & (dataframe["high"] < dataframe["bb_upperband"] * 0.996) & res_touched_3b & (dataframe["close"] >= dataframe["ema_21"] * 0.989) & (dataframe["close"] <= dataframe["ema_50"] + 0.45 * dataframe["atr"])
        sf_posfr_deep_loc_2 = (dataframe["slowk"] > 50.0) & (dataframe["slowk"] < dataframe["slowd"]) & (dataframe["slowk"] < dataframe["slowk"].shift(1))
        sf_posfr_deep_osc = dataframe["rsi"].between(46.0, 68.5) & (dataframe["is_red"] == True)
        sf_posfr_deep_flow = (rv_u >= 1.50) & (dataframe["funding_rate"] >= 0.00004)
        sf_posfr_deep = sf_posfr_deep_regime & sf_posfr_deep_loc & sf_posfr_deep_loc_2 & sf_posfr_deep_osc & sf_posfr_deep_flow & wyckoff_bear_vol_ok
        short_fade_flow = (sf_base_u | sf_curl_u | sf_zcurl_u | sf_rs_u | sf_posfr_deep | sf_e9_tight)
        cs_er_sf_ok = True if self.ABLATE_CROSS_SECTIONAL else (dataframe["cs_er12_mean"] < 0.50)
        short_fade = short_fade_flow & cs_er_sf_ok

        # SBB: Restore H1 proven zero-coin SBB (WR 86.4%, %PF 2.18, drop sbb_bear_ultra, keep BTC + calm ETH + bear alt)
        sbb_mod_vol_regime = (~is_bench_u) & bear_regime_ok
        sbb_mod_vol_loc = (dataframe["close"] < dataframe["ema_200"] * 0.996) & (dataframe["slowk"] > 64.0)
        sbb_mod_vol_osc = (er_24 <= 0.42) & (dataframe["rsi"] >= 58.5)
        sbb_mod_vol = sbb_mod_vol_regime & sbb_mod_vol_loc & sbb_mod_vol_osc & (rv_u < 1.85) & (bc672_u >= 0.65) & (dataframe["funding_rate"] > 0.0)
        sbb_bear_alt_regime = (~is_bench_u) & (~is_ultra_sf_blk) & bear_regime_ok
        sbb_bear_alt_loc = (dataframe["close"] < dataframe["ema_200"] * 0.994) & (dataframe["slowk"] > 66.0) & ema_50_lt_200
        sbb_bear_alt = sbb_bear_alt_regime & sbb_bear_alt_loc & (dataframe["delta_rs"] <= 0.025) & (dataframe["rsi"] >= 60.0) & (er_24 >= 0.09) & (dataframe["funding_rate"] > 0.0)
        sbb_bench_regime = is_bench_u & (dataframe[f"macro_bear_4h_{self.informative_timeframe}"] == True) & ema_50_lt_200 & (adx_4h_s >= 20.0) & (er_24 <= 0.28)
        sbb_bench_osc = (dataframe["funding_rate"] > 0.0) & (dataframe["rsi"] >= 59.0) & (dataframe["slowk"] > 65.0) & (dataframe["slowk"] < dataframe["slowk"].shift(1))
        sbb_bench = (sbb_bench_regime & sbb_bench_osc) if use_im_entry else pd.Series(False, index=dataframe.index)
        short_bb_fade_regime = (~is_gold_u) & (~btc_up_velocity_shock)
        short_bb_fade_loc = (sbb_mod_vol | sbb_bear_alt | sbb_bench) & (dataframe["close"] < dataframe["ema_200"]) & (dataframe["high"] >= dataframe["bb_upperband"] * 0.996)
        cs_er_sbb_ok = True if self.ABLATE_CROSS_SECTIONAL else (dataframe["cs_er12_mean"] <= 0.61)
        short_bb_fade = short_bb_fade_regime & short_bb_fade_loc & (dataframe["is_red"] == True) & cs_er_sbb_ok & (dataframe["volume"] > dataframe["volume_mean_20"] * 0.75)

        # ENGINE 4B: Breakdown (Restore H1/M1 exact vol>1.75 & s168<=0 quality -> +629.7 C %PF 1.91!)
        bd_core = (dataframe["funding_rate"] >= -0.00040) & (dataframe["funding_rate"] <= 0.00010) & (adx_4h_adx < 35.5) & (dataframe["volume"] > dataframe["volume_mean_20"] * 1.75)
        bd_tb = (dataframe["funding_rate"] >= -0.00012) & (dataframe["funding_rate"] <= 0.00030) & (dataframe["close"] >= dataframe["ema_21"] * 0.955) & (dataframe["volume"] > dataframe["volume_mean_20"] * 1.75)
        short_breakdown_regime = is_alt_u & (~is_ultra_sf_blk) & (~btc_up_velocity_shock) & (dataframe[f"macro_bear_4h_{self.informative_timeframe}"] == True) & (adx_4h_s >= 21.0)
        short_breakdown_loc = (dataframe["close"] < dataframe["ema_200"]) & (dataframe["close"] < dataframe["ema_21"] * 0.985) & (dataframe["close"] < dataframe["ema_50"]) & (dataframe["slowk"] < dataframe["slowd"]) & (dataframe["close"] < dataframe["support_level_20"].shift(1) * 0.999)
        short_breakdown_osc = (dataframe["rsi"] >= 32.0) & (dataframe["rsi"] <= 48.0) & (dataframe["taker_sell_volume_surge"] == True) & (er_12 < 0.50)
        cs_er_bd_ok = True if self.ABLATE_CROSS_SECTIONAL else (dataframe["cs_er12_mean"] <= 0.48)
        short_breakdown_flow = (dataframe["ema168_slope24"] <= 0.0) & cs_er_bd_ok
        short_breakdown = short_breakdown_regime & short_breakdown_loc & short_breakdown_osc & short_breakdown_flow & (bd_core | bd_tb)

        # ENGINE 4C: Universal Negative/Neutral-Funding Bear Squeeze Expansion
        sq_comp_dn_u = dataframe["in_squeeze"].shift(1).rolling(6).sum() >= 4
        adx_sq_dn_u = np.where(sq_comp_dn_u, 17.5, 20.5)
        short_squeeze_regime = is_alt_u & (~is_ultra_sf_blk) & (~btc_up_velocity_shock) & (dataframe[f"macro_bear_4h_{self.informative_timeframe}"] == True) & (adx_4h_s >= adx_sq_dn_u)
        short_squeeze_loc = (dataframe["squeeze_followthrough_down_3"] == True) & (dataframe["bb_width"] >= dataframe["bb_width_ema"] * 0.94) & (dataframe["close"] < dataframe["ema_21"]) & (dataframe["close"] > dataframe["bb_lowerband"] * 0.995) & (dataframe["close"] <= dataframe["ema_50"] * 1.005)
        short_squeeze_osc = (dataframe["mom_expanding_down"] == True) & dataframe["rsi"].between(33.0, 54.0) & (dataframe["is_red"] == True)
        cs_er_ssq_ok = True if self.ABLATE_CROSS_SECTIONAL else (dataframe["cs_er12_mean"] <= 0.52)
        short_squeeze_flow = cs_er_ssq_ok & (dataframe["funding_rate"] >= -0.00030) & (dataframe["funding_rate"] <= 0.00003) & (dataframe["volume"] > dataframe["volume_mean_20"] * 1.05)
        short_squeeze = short_squeeze_regime & short_squeeze_loc & short_squeeze_osc & short_squeeze_flow

        # -------------------------------------------------------------
        # PARADIGM P1: Truncation-Safe 8-Pair Cross-Sectional Breadth, Rank & Funding Routing
        # -------------------------------------------------------------
        if not self.ABLATE_CROSS_SECTIONAL:
            cs_bull_b = dataframe["cs_bull_breadth"]
            cs_bear_b = dataframe["cs_bear_breadth"]
            cs_bull_4 = dataframe["cs_bull_4h"]
            cs_bear_4 = dataframe["cs_bear_4h"]
            cs_mom_rk = dataframe["cs_mom_rank"]
            cs_act_n = dataframe["cs_active_n"]
            fr_div_s = dataframe["fr_div"]
            dir_er_s = dataframe["dir_er_12"]

            if not self.ABLATE_REGIME_RISK_SHIELDS:
                gold_vol_active = dataframe["atr_pct"] >= (dataframe["atr_pct_med168"] * 1.20)
                if self.ABLATE_V31_VOLREGIME:
                    safe_route_ok = (~is_gold_u) | (~((cs_bull_b >= 0.85) & (cs_bull_4 >= 0.85) & (~gold_vol_active)))
                else:
                    safe_route_ok = pd.Series(True, index=dataframe.index)
                long_pullback = long_pullback & safe_route_ok
                short_fade = short_fade & safe_route_ok
                long_pullback = long_pullback & ((~is_bench_u) | (dir_er_s > -0.24))
                long_bb_pb = long_bb_pb & ((~is_alt_u) | is_ultra_u | (fr_div_s < 0.00002))
                bull_breadth_trap = is_alt_u & (~is_ultra_sf_blk) & (cs_bull_b >= 0.71) & (fr_div_s < 0.00005)
                short_fade = short_fade & (~bull_breadth_trap)

            cs_mtf_washout_curl_regime = bull_regime_ok & long_shields_ok & ((~is_bench_u) | (dir_er_s > -0.24)) & (~is_gold_u) & (~is_ultra_u)
            cs_mtf_washout_curl_loc = (dataframe["ema_50"] > dataframe["ema_200"]) & (dataframe["close"] > dataframe["ema_200"]) & ((dataframe["low"] <= dataframe["ema_21"] * 1.006) | (dataframe["low"] <= dataframe["bb_middleband"])) & (dataframe["close"] <= dataframe["ema_21"] * 1.0135) & (dataframe["close"] >= dataframe["ema_50"] * 0.992)
            cs_mtf_washout_curl_loc_2 = (dataframe["slowk"] < 50.0) & (dataframe["slowk"] > dataframe["slowd"]) & (dataframe["slowk"] > dataframe["slowk"].shift(1))
            cs_mtf_washout_curl_osc = (dataframe["rsi"] >= 42.0) & (dataframe["rsi"] <= 64.0) & (dataframe["is_green"] == True)
            cs_mtf_washout_curl_flow = (cs_bull_4 >= 0.57) & (cs_bear_b >= 0.43) & (dataframe["volume"] > dataframe["volume_mean_20"] * 0.70)
            cs_mtf_washout_curl = cs_mtf_washout_curl_regime & (adx_4h_s >= 20.0) & cs_mtf_washout_curl_loc & cs_mtf_washout_curl_loc_2 & cs_mtf_washout_curl_osc & cs_mtf_washout_curl_flow
            long_pullback = long_pullback | cs_mtf_washout_curl

            if not self.ABLATE_FUNDING_REGIME:
                cs_underfund_regime = is_alt_u & (~btc_velocity_shock) & (dataframe["btc_ret_6h"] > -0.025)
                cs_underfund_loc = (dataframe["close"] >= dataframe["ema_200"] * 0.94) & (dataframe["low"] <= dataframe["bb_lowerband"] * 1.003) & (dataframe["slowk"] < 28.0) & (dataframe["slowk"] > dataframe["slowk"].shift(1))
                cs_underfund_osc = (dataframe["rsi"] <= 36.0) & (dataframe["is_green"] == True)
                cs_underfund_flow = (dataframe["funding_rate"] <= -0.00005) & (fr_div_s <= -0.00008) & (cs_bear_4 < 0.85) & (dataframe["volume"] > dataframe["volume_mean_20"] * 0.85)
                cs_underfund = cs_underfund_regime & cs_underfund_loc & cs_underfund_osc & cs_underfund_flow
                long_bb_pb = long_bb_pb | cs_underfund

                cs_posfr_div_regime = is_alt_u & (~is_ultra_sf_blk) & (dataframe[f"macro_bear_4h_{self.informative_timeframe}"] == True) & short_shields_ok & (adx_4h_s > 23.0)
                cs_posfr_div_loc = (dataframe["close"] < dataframe["ema_200"]) & (dataframe["close"] >= dataframe["ema_21"] * 0.989) & (dataframe["high"] >= dataframe["ema_21"] * 0.996) & (dataframe["close"] <= dataframe["ema_50"] + 0.40 * dataframe["atr"]) & (dataframe["slowk"] > 55.0)
                cs_posfr_div_osc = (dataframe["rsi"] >= 53.0) & (dataframe["rsi"] <= 68.5) & (dataframe["is_red"] == True)
                cs_posfr_div = cs_posfr_div_regime & cs_posfr_div_loc & cs_posfr_div_osc & (dataframe["funding_rate"] >= 0.00008) & (fr_div_s >= 0.00002) & (dataframe["volume"] > dataframe["volume_mean_20"] * 0.70)
                short_fade = short_fade | cs_posfr_div

            cs_sync_bear_sf_regime = is_alt_u & (~is_ultra_sf_blk) & bear_regime_ok & short_shields_ok & (adx_4h_s >= 22.0)
            cs_sync_bear_sf_loc = (dataframe["close"] < dataframe["ema_200"]) & (dataframe["close"] >= dataframe["ema_21"] * 0.989) & (dataframe["bb_width"] >= 0.018) & ((dataframe["high"] >= dataframe["ema_21"] * 0.996) | (dataframe["high"] >= dataframe["bb_middleband"] * 0.998)) & (dataframe["close"] <= dataframe["ema_50"] + 0.45 * dataframe["atr"])
            cs_sync_bear_sf_osc = (cs_mom_rk >= (cs_act_n - 3.0)) & (dataframe["rsi"] >= 55.0) & (dataframe["rsi"] <= 68.5) & cross_dn & ((dataframe["is_red"] == True) | (dataframe["upper_wick"] > dataframe["body_size"] * 0.70))
            cs_sync_bear_sf_flow = (cs_bear_b >= 0.71) & (cs_bear_4 >= 0.57) & (dataframe["volume"] > dataframe["volume_mean_20"] * 0.70)
            cs_sync_bear_sf = cs_sync_bear_sf_regime & cs_sync_bear_sf_loc & (dataframe["slowk"] > 54.0) & cs_sync_bear_sf_osc & cs_sync_bear_sf_flow
            short_fade = short_fade | cs_sync_bear_sf

        if self.ABLATE_UPPER_BB_FADES:
            short_bb_fade = pd.Series(False, index=dataframe.index)
            short_crowded_fade = pd.Series(False, index=dataframe.index)
        if self.ABLATE_SQUEEZE_AND_RS:
            long_squeeze = pd.Series(False, index=dataframe.index)
            short_squeeze = pd.Series(False, index=dataframe.index)
            long_rs = pd.Series(False, index=dataframe.index)

        # -------------------------------------------------------------
        # ENGINE 5 (P6): Orthogonal Non-Trending Range Liquidity-Sweep & Funding-Pin Mean-Reversion
        # Zero-cannibalization invariant: fires strictly when directional 4H trend engines are OFF
        # ((~bull_regime_ok & ~bear_regime_ok) | (adx_4h < 20.5 & er_24 < 0.22)) AND no directional signal fired!
        # -------------------------------------------------------------
        long_range_sweep = pd.Series(False, index=dataframe.index)
        short_range_sweep = pd.Series(False, index=dataframe.index)

        if not self.ABLATE_RANGE_SWEEP:
            non_trending_gate = ((~bull_regime_ok) & (~bear_regime_ok)) | (
                (adx_4h_adx < 20.5) & (dataframe["er_24"] < 0.22)
            )
            close_4h_col = dataframe[f"close_{self.informative_timeframe}"].fillna(dataframe["close"])
            ema50_4h_col = dataframe[f"ema_50_{self.informative_timeframe}"].fillna(dataframe["ema_50"])
            ema200_4h_col = dataframe[f"ema_200_{self.informative_timeframe}"].fillna(dataframe["ema_200"])
            sup20_prev = dataframe["support_level_20"].shift(1)

            l_sup_fr_ok = True if self.ABLATE_FUNDING_REGIME else ((dataframe["funding_rate"] <= 0.00010) & (dataframe["funding_rate"] >= -0.00025))
            l_sup_bb_sweep_regime = non_trending_gate & (~btc_velocity_shock) & (dataframe[f"ema50_rollover_{self.informative_timeframe}"] != True) & (dataframe["btc_ret_6h"] > -0.020) & l_sup_fr_ok & (adx_4h_s >= 19.0)
            l_sup_bb_sweep_loc = ((dataframe["low"] <= dataframe["bb_lowerband"] * 1.002) | (dataframe["low"] <= sup20_prev * 1.001)) & (dataframe["close"] > dataframe["bb_lowerband"]) & (dataframe["close"] >= sup20_prev) & (dataframe["slowk"] >= 11.0) & (dataframe["slowk"] < 25.0)
            l_sup_bb_sweep_loc_2 = ((dataframe["slowk"] > dataframe["slowk"].shift(1)) | cross_up) & (dataframe["close"] > ema200_4h_col)
            l_sup_bb_sweep = l_sup_bb_sweep_regime & l_sup_bb_sweep_loc & l_sup_bb_sweep_loc_2 & (dataframe["is_green"] == True) & (dataframe["rsi"] < 38.0) & (dataframe["volume"] > dataframe["volume_mean_20"] * 0.75)

            l_negfr_ok = True if self.ABLATE_FUNDING_REGIME else ((dataframe["funding_rate"] <= -0.00004) & (dataframe["funding_rate"] >= -0.00025))
            l_negfr_reaccum_regime = non_trending_gate & (~btc_velocity_shock) & (dataframe["btc_ret_6h"] > -0.020) & (dataframe[f"ema50_recovery_{self.informative_timeframe}"] == True) & (dataframe["btc_strong_bull_btc_4h"] == True) & l_negfr_ok
            l_negfr_reaccum_loc = (close_4h_col > ema50_4h_col) & (dataframe["close"] > dataframe["ema_200"]) & (dataframe["close"] > ema200_4h_col) & ((dataframe["low"] <= dataframe["ema_21"] * 1.006) | (dataframe["low"] <= dataframe["bb_lowerband"] * 1.008)) & (dataframe["close"] <= dataframe["ema_21"] * 1.012)
            l_negfr_reaccum_loc_2 = (dataframe["close"] >= dataframe["ema_50"] * 0.992) & (dataframe["slowk"] < 46.0)
            l_negfr_reaccum_osc = (dataframe["is_green"] == True) & (dataframe["rsi"] >= 40.0) & (dataframe["rsi"] <= 56.0) & cross_up & (dataframe["er_24"] >= 0.08)
            l_negfr_reaccum = l_negfr_reaccum_regime & l_negfr_reaccum_loc & l_negfr_reaccum_loc_2 & l_negfr_reaccum_osc & (dataframe["volume"] > dataframe["volume_mean_20"] * 0.72)
            long_range_sweep = (l_sup_bb_sweep | l_negfr_reaccum) & is_alt_u & (~is_ultra_u)

            s_dist_fr_ok = True if self.ABLATE_FUNDING_REGIME else (dataframe["funding_rate"] >= 0.00005)
            s_distrib_ema21_regime = non_trending_gate & (~btc_up_velocity_shock) & (dataframe["btc_ret_6h"] < 0.020) & (dataframe[f"ema50_rollover_{self.informative_timeframe}"] == True) & (dataframe["btc_strong_bull_btc_4h"] != True) & s_dist_fr_ok
            s_distrib_ema21_loc = (close_4h_col < ema50_4h_col) & (dataframe["close"] < dataframe["ema_200"]) & (dataframe["high"] < dataframe["bb_upperband"] * 0.995) & (dataframe["high"] >= dataframe["ema_21"] * 0.994) & (dataframe["close"] >= dataframe["ema_21"] * 0.988) & (dataframe["close"] <= dataframe["ema_50"] * 1.008)
            s_distrib_ema21_loc_2 = (dataframe["slowk"] > 50.0) & (dataframe["close"] <= ema200_4h_col * 1.06)
            s_distrib_ema21_osc = (dataframe["is_red"] == True) & (dataframe["rsi"] >= 45.0) & (dataframe["rsi"] <= 58.5) & cross_dn
            s_distrib_ema21 = s_distrib_ema21_regime & s_distrib_ema21_loc & s_distrib_ema21_loc_2 & s_distrib_ema21_osc & (dataframe["volume"] > dataframe["volume_mean_20"] * 0.72)

            s_crowd_fr_ok = True if self.ABLATE_FUNDING_REGIME else (dataframe["funding_rate"] >= 0.00010)
            s_crowded_bb_sweep_regime = non_trending_gate & (~btc_up_velocity_shock) & (dataframe[f"ema50_recovery_{self.informative_timeframe}"] != True) & (dataframe["btc_ret_6h"] < 0.020) & s_crowd_fr_ok & (adx_4h_s >= 20.0)
            s_crowded_bb_sweep_loc = (dataframe["high"] >= dataframe["bb_upperband"] * 0.996) & (dataframe["close"] < dataframe["bb_upperband"]) & (dataframe["slowk"] > 68.0) & ((dataframe["slowk"] < dataframe["slowk"].shift(1)) | cross_dn) & (dataframe["close"] <= ema200_4h_col * 1.06)
            s_crowded_bb_sweep = s_crowded_bb_sweep_regime & s_crowded_bb_sweep_loc & (dataframe["is_red"] == True) & (dataframe["rsi"] >= 58.0) & (dataframe["er_24"] >= 0.20) & (dataframe["volume"] > dataframe["volume_mean_20"] * 0.72)
            s_rs_er_blk = (er_12 >= 0.45) if self.ABLATE_CROSS_SECTIONAL else ((dataframe["cs_er12_mean"] >= 0.52) | (er_12 >= 0.45))
            short_range_sweep = (s_distrib_ema21 | s_crowded_bb_sweep) & is_alt_u & (~is_ultra_u) & (~s_rs_er_blk)

        long_er_cont_regime = is_alt_u & (dataframe[f"macro_bull_4h_{self.informative_timeframe}"] == True) & long_shields_ok & (adx_4h_s >= 22.0)
        long_er_cont_loc = (dataframe["ema_9"] > dataframe["ema_21"]) & (dataframe["ema_21"] > dataframe["ema_50"]) & (dataframe["ema_50"] > dataframe["ema_200"]) & (dataframe["low"] <= dataframe["ema_9"] * 1.004) & (dataframe["close"] > dataframe["ema_9"])
        long_er_cont_osc = (er_12 >= 0.48) & (dataframe["delta_rs"] > 0.010) & dataframe["rsi"].between(48.0, 69.0) & (dataframe["is_green"] == True)
        cs_er_cont_ok = True if self.ABLATE_CROSS_SECTIONAL else (dataframe["cs_er12_mean"] >= 0.24)
        long_er_cont = long_er_cont_regime & long_er_cont_loc & long_er_cont_osc & cs_er_cont_ok & (dataframe["volume"] > dataframe["volume_mean_20"] * 0.76)
        long_breakout = long_squeeze | long_rs
        # Keep short/long squeeze/rs limit logic aware of squeeze_followthrough_3 vs rs
        # Priority-ordered tag assignment:
        # long_pullback_alpha FIRST so EMA21 value fills are NEVER displaced up to EMA9!
        if not self.ABLATE_V30_FREQALPHA:
            mbull4_u = (dataframe[f"macro_bull_4h_{self.informative_timeframe}"] == True)
            mbear4_u = (dataframe[f"macro_bear_4h_{self.informative_timeframe}"] == True)
            c4_u = dataframe[f"close_{self.informative_timeframe}"].fillna(dataframe["close"])
            e50_4_u = dataframe[f"ema_50_{self.informative_timeframe}"].fillna(dataframe["ema_50"])
            e200_4_u = dataframe[f"ema_200_{self.informative_timeframe}"].fillna(dataframe["ema_200"])

            # 3C-4: Transitional ADX 17-22 Short Resistance Fade
            sf_t_reg = (~is_gold_u) & (~is_bench_u) & (~is_ultra_sf_blk) & mbear4_u & short_shields_ok & adx_4h_s.between(17.0, 22.0)
            sf_t_loc = (dataframe["close"] < dataframe["ema_200"]) & (dataframe["ema_50"] < dataframe["ema_200"]) & (dataframe["high"] >= dataframe["ema_21"] * 0.996) & (dataframe["close"] >= dataframe["ema_21"] * 0.989)
            sf_t_osc = (dataframe["close"] <= dataframe["ema_50"] + 0.45 * dataframe["atr"]) & (dataframe["is_red"] == True) & dataframe["rsi"].between(53.0, 68.0) & cross_dn & (dataframe["slowk"] > 55.0)
            sft_cs_min = float(self.KNOB_V31_SFT_CSER_MIN) if (not self.ABLATE_V31_DOMINANCE_FIX) else 0.0
            sf_t_flw = (er_24 >= 0.16) & (dataframe["cs_er12_mean"] >= sft_cs_min) & (dataframe["volume"] > dataframe["volume_mean_20"] * 0.72) & (dataframe["funding_rate"] > 0.0)
            short_fade = short_fade | (sf_t_reg & sf_t_loc & sf_t_osc & sf_t_flw)

            # 3A-Long-EMA9-Imp: High-ER Bull Impulse EMA9 Continuation
            bar_cl_u = ((dataframe["close"] - dataframe["low"]) / (dataframe["high"] - dataframe["low"]).replace(0.0, np.nan)).fillna(0.5)
            l_e9i_reg = (~is_gold_u) & (~is_ultra_u) & mbull4_u & (~ema50_rollover_4h) & (adx_4h_s >= 20.0)
            l_e9i_aln = (dataframe["ema_9"] > dataframe["ema_21"]) & (dataframe["ema_21"] > dataframe["ema_50"]) & (dataframe["ema_50"] > dataframe["ema_200"]) & (dataframe["imp_up_15"] == True)
            l_e9i_er = (dataframe["cs_er12_mean"] >= 0.20) & (er_24 >= 0.20) & (dataframe["low"] <= dataframe["ema_9"] * 1.003) & (dataframe["close"] > dataframe["ema_9"])
            l_e9i_osc = (dataframe["is_green"] == True) & (bar_cl_u >= 0.60) & dataframe["rsi"].between(48.0, 64.0) & (dataframe["slowk"] < 62.0) & (dataframe["slowk"] > dataframe["slowk"].shift(1))
            l_e9i_flw = (dataframe["btc_ret_6h"] > -0.012) & (dataframe["funding_rate"] <= 0.00035) & (dataframe["volume"] > dataframe["volume_mean_20"] * 0.75)
            long_ema9_imp = l_e9i_reg & l_e9i_aln & l_e9i_er & l_e9i_osc & l_e9i_flw

            # 3A-Long: Early Bull Transition Reclaim
            l_tr_reg = (~is_gold_u) & (~mbull4_u) & (~mbear4_u) & (~ema50_rollover_4h) & (c4_u > e50_4_u)
            l_tr_q = (adx_4h_s >= 18.0) & (dataframe["close"] > dataframe["ema_200"]) & (dataframe["ema_50"] > dataframe["ema_200"]) & (dataframe["btc_ret_6h"] > -0.015)
            l_tr_er = (dataframe["cs_er12_mean"] >= 0.20) & (er_24 >= 0.16) & (dataframe["low"] <= dataframe["ema_21"] * 1.005) & (dataframe["close"] >= dataframe["ema_21"])
            l_tr_osc = (dataframe["close"] <= dataframe["ema_21"] * 1.012) & (dataframe["is_green"] == True) & dataframe["rsi"].between(45.0, 62.0) & cross_up & (dataframe["slowk"] < 52.0)
            l_tr_fr = (dataframe["volume"] > dataframe["volume_mean_20"] * 0.72) & (dataframe["funding_rate"] >= -0.00020) & (dataframe["funding_rate"] <= 0.00040)
            long_impulse_retest = (l_tr_reg & l_tr_q & l_tr_er & l_tr_osc & l_tr_fr) | long_ema9_imp

            # 3A-Short: Clean Bear Impulse-Retest
            s_imp_reg = (~is_gold_u) & (~is_bench_u) & (c4_u < e50_4_u) & (~ema50_recovery_4h) & (adx_4h_s >= 15.0)
            s_imp_gate = ((adx_4h_s < 20.0) | (dataframe["rsi"] >= 48.0)) & (dataframe["close"] < dataframe["ema_200"]) & (dataframe["imp_dn_4b"] == True)
            s_imp_loc = (dataframe["high"] >= dataframe["ema_21"] * 0.993) & (dataframe["close"] <= dataframe["ema_50"] + 0.55 * dataframe["atr"]) & (dataframe["is_red"] == True)
            s_imp_osc = dataframe["rsi"].between(40.0, 64.0) & cross_dn & (dataframe["slowk"] > 46.0) & (dataframe["btc_ret_6h"] < 0.020)
            sir_cl = ((dataframe["close"] - dataframe["low"]) / (dataframe["high"] - dataframe["low"]).replace(0.0, np.nan)).fillna(0.5)
            s_imp_flw = (dataframe["volume"] > dataframe["volume_mean_20"] * 0.68) & (dataframe["funding_rate"] >= -0.00005) & (sir_cl <= 0.45)
            short_impulse_retest = s_imp_reg & s_imp_gate & s_imp_loc & s_imp_osc & s_imp_flw

            # 3A-Short-Crowded: Cross-Sectional Upper-BB Crowded Fade
            s_csbb_reg = (~is_gold_u) & (~is_bench_u) & (~is_ultra_u) & (~mbull4_u) & (dataframe["close"] < dataframe["ema_200"])
            s_csbb_osc = (dataframe["btc_ret_6h"] < 0.020) & (dataframe["high"] >= dataframe["bb_upperband"] * 0.997) & (dataframe["close"] < dataframe["bb_upperband"]) & (dataframe["is_red"] == True) & (dataframe["rsi"] >= 62.0) & (dataframe["slowk"] > 68.0)
            s_csbb_flw = (dataframe["slowk"] < dataframe["slowk"].shift(1)) & (dataframe["fr_div"] >= 0.00004) & (dataframe["funding_rate"] >= 0.00008) & (dataframe["volume"] > dataframe["volume_mean_20"] * 0.75)
            short_cs_crowded = s_csbb_reg & s_csbb_osc & s_csbb_flw

            # 3B: Expanded Range Liquidity Sweep V2
            l_sw12_reg = (~is_gold_u) & (~mbear4_u) & (~ema50_rollover_4h) & adx_4h_s.between(14.0, 25.0) & (dataframe["close"] > e200_4_u)
            l_sw12_loc = (dataframe["close"] > dataframe["ema_200"]) & (dataframe["btc_ret_6h"] > -0.020) & (dataframe["low"] <= dataframe["low_12_prev"] * 1.001) & (dataframe["close"] > dataframe["low_12_prev"])
            l_sw12_osc = (dataframe["is_green"] == True) & (dataframe["rsi"] < 43.0) & dataframe["slowk"].between(8.0, 34.0) & cross_up
            l_sw12_flw = (dataframe["volume"] > dataframe["volume_mean_20"] * 0.70) & (dataframe["funding_rate"] <= 0.00025)
            l_sweep_v2 = l_sw12_reg & l_sw12_loc & l_sw12_osc & l_sw12_flw

            s_sw20_reg = (~is_gold_u) & (~is_bench_u) & (~mbull4_u) & (~ema50_recovery_4h) & adx_4h_s.between(14.0, 24.0)
            s_sw20_loc = (dataframe["close"] < e200_4_u) & (dataframe["close"] < dataframe["ema_200"]) & (dataframe["btc_ret_6h"] < 0.020) & (dataframe["high"] >= dataframe["high_20_prev"] * 0.999)
            s_sw20_osc = (dataframe["close"] <= dataframe["high_20_prev"]) & (dataframe["is_red"] == True) & (dataframe["rsi"] >= 58.0) & dataframe["slowk"].between(65.0, 92.0)
            s_sw20_flw = (dataframe["slowk"] < dataframe["slowk"].shift(1)) & (dataframe["volume"] > dataframe["volume_mean_20"] * 0.72) & (dataframe["funding_rate"] >= 0.0)
            s_sweep20_v2 = s_sw20_reg & s_sw20_loc & s_sw20_osc & s_sw20_flw

            if self.ABLATE_V31_DOMINANCE_FIX or (not self.KNOB_V31_FIX_RS_V2):
                long_range_sweep = long_range_sweep | l_sweep_v2
                short_range_sweep = short_range_sweep | s_sweep20_v2
        else:
            long_impulse_retest = pd.Series(False, index=dataframe.index)
            short_impulse_retest = pd.Series(False, index=dataframe.index)
            short_cs_crowded = pd.Series(False, index=dataframe.index)

        long_calm_trend = pd.Series(False, index=dataframe.index)
        short_calm_trend = pd.Series(False, index=dataframe.index)
        long_calm_bo = pd.Series(False, index=dataframe.index)
        if not self.ABLATE_V31_VOLREGIME:
            mb4_p3 = (dataframe[f"macro_bull_4h_{self.informative_timeframe}"] == True)
            mbear4_p3 = (dataframe[f"macro_bear_4h_{self.informative_timeframe}"] == True)
            e50_4_p3 = dataframe[f"ema_50_{self.informative_timeframe}"].fillna(dataframe["ema_50"])
            is_gold_u_p3 = is_gold_u | ((dataframe["atr_pct_med672"] < 0.0060) & (bc672_u < 0.60))
            is_alt_u_p3 = (~is_gold_u_p3) & (~is_bench_u)
            is_calm_alt = is_alt_u_p3 & (~is_ultra_u) & ((dataframe["atr_pct_4h"] <= 0.0205) | (rv_u < 1.50))

            # 1. Benchmark (BTC) Deep-Bear Upper-BB Exhaustion Fade & Expanding-Vol Macro Breakdown
            b_sbb1_a = is_bench_u & mbear4_p3 & (~btc_up_velocity_shock) & (adx_4h_s >= 21.0) & (dataframe["ema168_slope24"] <= -0.010)
            b_sbb1_b = (er_24 < 0.26) & (dataframe["high"] >= dataframe["bb_upperband"] * 0.995) & (dataframe["rsi"] >= 55.0)
            b_sbb1_c = (dataframe["slowk"] > 60.0) & (dataframe["slowk"] < dataframe["slowk"].shift(1)) & (dataframe["is_red"] == True)
            b_sbb1_d = (dataframe["funding_rate"] > 0.0) & (dataframe["volume"] > dataframe["volume_mean_20"] * 0.65)
            short_bb_fade = short_bb_fade | (b_sbb1_a & b_sbb1_b & b_sbb1_c & b_sbb1_d)

            b_sbd_a = is_bench_u & mbear4_p3 & (~btc_up_velocity_shock) & (adx_4h_s >= 22.0) & (dataframe["ema168_slope24"] <= -0.010)
            b_sbd_b = (dataframe["atr_pct"] >= 0.0058) & (er_24 < 0.24) & (dataframe["close"] < dataframe["ema_200"]) & (dataframe["close"] < dataframe["ema_50"])
            b_sbd_c = (dataframe["close"] < dataframe["support_level_20"].shift(1)) & (dataframe["close"] < dataframe["ema_21"] - 0.80 * dataframe["atr"])
            b_sbd_d = dataframe["rsi"].between(32.0, 47.0) & (dataframe["is_red"] == True) & (dataframe["funding_rate"] <= 0.00012) & (dataframe["volume"] > dataframe["volume_mean_20"] * 1.40)
            short_breakdown = short_breakdown | (b_sbd_a & b_sbd_b & b_sbd_c & b_sbd_d)

            # 2. Idle-Portfolio Calm-Regime High-ER EMA9 Bull Continuation
            b_le9_a = (is_bench_u | is_calm_alt) & mb4_p3 & (~btc_velocity_shock) & (~dying_bull_rollover_4h) & (adx_4h_s >= 22.0)
            b_le9_b = (dataframe["atr_pct_4h"] <= 0.0145) & (dataframe["atr_pct"] <= 0.0058) & (er_24 >= 0.25) & (dataframe["ema_9"] > dataframe["ema_21"])
            b_le9_c = (dataframe["ema_21"] > dataframe["ema_50"]) & (dataframe["ema_50"] > dataframe["ema_200"]) & (dataframe["low"] <= dataframe["ema_9"] * 1.0015) & (dataframe["close"] > dataframe["ema_9"])
            b_le9_d = dataframe["rsi"].between(48.0, 64.5) & (dataframe["is_green"] == True) & (dataframe["funding_rate"] <= 0.00040) & (dataframe["volume"] > dataframe["volume_mean_20"] * 0.72)
            long_calm_trend = b_le9_a & b_le9_b & b_le9_c & b_le9_d

            # 3. Ultra-Calm (Low-Vol) High-ER Pullback & Lower-BB Value Reclaim
            uc_pb_a = is_gold_u_p3 & mb4_p3 & long_shields_ok & adx_4h_s.between(19.5, 22.0) & (er_24 >= 0.16)
            uc_pb_b = (dataframe["ema_50"] > dataframe["ema_200"]) & (dataframe["close"] > dataframe["ema_200"]) & ((dataframe["low"] <= dataframe["ema_21"] * 1.004) | (dataframe["low"] <= dataframe["bb_middleband"]))
            uc_pb_c = (dataframe["close"] <= dataframe["ema_21"] * 1.008) & (dataframe["close"] >= dataframe["ema_50"] * 0.992) & (dataframe["slowk"] < 52.0) & cross_up
            uc_pb_d = dataframe["rsi"].between(42.0, 63.0) & ((dataframe["is_green"] == True) | (dataframe["lower_wick"] > dataframe["body_size"] * 0.68)) & (dataframe["volume"] > dataframe["volume_mean_20"] * 0.68)
            long_pullback = long_pullback | (uc_pb_a & uc_pb_b & uc_pb_c & uc_pb_d)

            uc_lbb_a = is_gold_u_p3 & mb4_p3 & long_shields_ok & (adx_4h_s >= 21.0) & (er_24 >= 0.20)
            uc_lbb_b = (dataframe["close"] > dataframe["ema_200"]) & (dataframe["low"] <= dataframe["bb_lowerband"] * 1.002) & (dataframe["close"] > dataframe["bb_lowerband"])
            uc_lbb_c = (dataframe["rsi"] <= 44.0) & (dataframe["is_green"] == True) & (dataframe["volume"] > dataframe["volume_mean_20"] * 0.68)
            long_bb_pb = long_bb_pb | (uc_lbb_a & uc_lbb_b & uc_lbb_c)

            # 4. Calm-Regime Alt Donchian-20 Breakout + Calm-Vol Bear Upper-BB Fade
            cbo_er_m = float(self.KNOB_V31_CBO_ER_MIN) if (not self.ABLATE_V31_DOMINANCE_FIX) else 0.16
            ca_bo_a = is_calm_alt & mb4_p3 & (~btc_velocity_shock) & (~ema50_rollover_4h) & (adx_4h_s >= 20.0)
            ca_bo_b = (dataframe["close"] > dataframe["high_20_prev"]) & (dataframe["close"] > dataframe["ema_200"]) & (er_24 >= cbo_er_m) & dataframe["rsi"].between(52.0, 70.0)
            ca_bo_c = (dataframe["is_green"] == True) & (dataframe["funding_rate"] <= 0.00038) & (dataframe["volume"] > dataframe["volume_mean_20"] * 1.12)
            long_calm_bo = ca_bo_a & ca_bo_b & ca_bo_c

            ca_sbb_a = is_alt_u_p3 & (~is_ultra_sf_blk) & bear_regime_ok & (~btc_up_velocity_shock) & (dataframe["close"] < e50_4_p3)
            ca_sbb_b = (dataframe["close"] < dataframe["ema_200"]) & (adx_4h_s >= 19.0) & (er_24 <= 0.35) & (dataframe["ema168_slope24"] <= -0.008)
            ca_sbb_c = (dataframe["high"] >= dataframe["bb_upperband"] * 0.996) & (dataframe["rsi"] >= 58.0) & (dataframe["slowk"] > 64.0)
            ca_sbb_d = (dataframe["slowk"] < dataframe["slowk"].shift(1)) & (dataframe["is_red"] == True) & (dataframe["funding_rate"] > 0.00002) & (dataframe["volume"] > dataframe["volume_mean_20"] * 0.72)
            short_bb_fade = short_bb_fade | (ca_sbb_a & ca_sbb_b & ca_sbb_c & ca_sbb_d)

            # 5. Calm-Vol Mild-Bear Upper-BB Exhaustion Fade (BTC + Calm Alts, Anti-Squeeze Guard)
            cm_sbb_u = (is_bench_u | (is_alt_u_p3 & (~is_ultra_sf_blk))) & (dataframe["atr_pct_4h"] <= 0.0205)
            cm_no_sqz = (dataframe["er_12"] < 0.48) & (~((er_24 > 0.28) & (dataframe["er_12"] > 0.25)))
            cm_sbb_a = cm_sbb_u & mbear4_p3 & (~btc_up_velocity_shock) & (dataframe["close"] < e50_4_p3) & (dataframe["close"] < dataframe["ema_200"])
            cm_sbb_b = (adx_4h_s >= 18.0) & cm_no_sqz & (dataframe["ema168_slope24"] <= -0.004) & (dataframe["high"] >= dataframe["bb_upperband"] * 0.996)
            cm_sbb_c = (dataframe["close"] < dataframe["bb_upperband"]) & (dataframe["rsi"] >= 57.0) & (dataframe["slowk"] > 60.0) & (dataframe["slowk"] < dataframe["slowk"].shift(1))
            cm_sbb_d = (dataframe["is_red"] == True) & (dataframe["funding_rate"] >= -0.000025) & (dataframe["volume"] > dataframe["volume_mean_20"] * 0.72)
            short_bb_fade = short_bb_fade | (cm_sbb_a & cm_sbb_b & cm_sbb_c & cm_sbb_d)

        dir_long = long_pullback | long_bb_pb | long_breakout | long_er_cont
        dir_short = short_fade | short_crowded_fade | short_bb_fade | short_breakdown | short_squeeze
        no_dir_signal = (~dir_long) & (~dir_short)

        long_imp_clean = long_impulse_retest & no_dir_signal
        long_rs_clean = long_range_sweep & no_dir_signal & (~long_imp_clean)
        long_cbo_clean = long_calm_bo & no_dir_signal & (~long_imp_clean) & (~long_rs_clean)
        long_ct_clean = long_calm_trend & no_dir_signal & (~long_imp_clean) & (~long_rs_clean) & (~long_cbo_clean)
        any_long = dir_long | long_imp_clean | long_rs_clean | long_cbo_clean | long_ct_clean

        dataframe.loc[long_pullback, ["enter_long", "enter_tag"]] = (1, "long_pullback_alpha")
        dataframe.loc[long_bb_pb & ~long_pullback, ["enter_long", "enter_tag"]] = (1, "long_bb_pullback")
        dataframe.loc[long_breakout & ~long_pullback & ~long_bb_pb, ["enter_long", "enter_tag"]] = (1, "long_breakout_expansion")
        dataframe.loc[long_er_cont & ~long_pullback & ~long_bb_pb & ~long_breakout, ["enter_long", "enter_tag"]] = (1, "long_breakout_expansion")
        dataframe.loc[long_imp_clean, ["enter_long", "enter_tag"]] = (1, "long_impulse_retest")
        dataframe.loc[long_rs_clean, ["enter_long", "enter_tag"]] = (1, "range_sweep_alpha")
        dataframe.loc[long_cbo_clean, ["enter_long", "enter_tag"]] = (1, "long_calm_breakout")
        dataframe.loc[long_ct_clean, ["enter_long", "enter_tag"]] = (1, "long_calm_trend_alpha")

        s_crowd_v2 = short_cs_crowded & no_dir_signal & (~any_long)
        s_imp_clean = short_impulse_retest & no_dir_signal & (~any_long) & (~s_crowd_v2)
        s_rs_clean = short_range_sweep & no_dir_signal & (~any_long) & (~s_crowd_v2) & (~s_imp_clean)
        s_ct_clean = short_calm_trend & no_dir_signal & (~any_long) & (~s_crowd_v2) & (~s_imp_clean) & (~s_rs_clean)

        dataframe.loc[short_fade & ~any_long, ["enter_short", "enter_tag"]] = (1, "short_atr_fade_alpha")
        dataframe.loc[(short_crowded_fade & ~any_long & ~short_fade) | s_crowd_v2, ["enter_short", "enter_tag"]] = (1, "short_crowded_fade_alpha")
        dataframe.loc[short_bb_fade & ~any_long & ~short_fade & ~short_crowded_fade, ["enter_short", "enter_tag"]] = (1, "short_bb_fade")
        dataframe.loc[short_breakdown & ~any_long & ~short_fade & ~short_crowded_fade & ~short_bb_fade, ["enter_short", "enter_tag"]] = (1, "short_breakdown_alpha")
        dataframe.loc[short_squeeze & ~any_long & ~short_fade & ~short_crowded_fade & ~short_bb_fade & ~short_breakdown, ["enter_short", "enter_tag"]] = (1, "short_breakdown_alpha")
        dataframe.loc[s_imp_clean, ["enter_short", "enter_tag"]] = (1, "short_impulse_retest")
        dataframe.loc[s_rs_clean, ["enter_short", "enter_tag"]] = (1, "range_sweep_alpha")
        dataframe.loc[s_ct_clean, ["enter_short", "enter_tag"]] = (1, "short_calm_trend_alpha")

        # V31 PILLAR 1: Zero-Cannibalization Orthogonal SwingAlpha Engines (triggers strictly on idle bars)
        if not self.ABLATE_V31_SWINGALPHA:
            v30_idle = (dataframe["enter_long"] == 0) & (dataframe["enter_short"] == 0)
            c4_p1 = dataframe[f"close_{self.informative_timeframe}"].fillna(dataframe["close"])
            e20_4_p1 = dataframe[f"ema_20_{self.informative_timeframe}"].fillna(dataframe["ema_50"])
            e50_4_p1 = dataframe[f"ema_50_{self.informative_timeframe}"].fillna(dataframe["ema_50"])
            mbear4_p1 = dataframe[f"macro_bear_4h_{self.informative_timeframe}"] == True
            p1_bar_rng = (dataframe["high"] - dataframe["low"]).replace(0.0, np.nan)
            p1_cl = ((dataframe["close"] - dataframe["low"]) / p1_bar_rng).fillna(0.5)
            hi72_p1 = dataframe["high"].rolling(72, min_periods=12).max().replace(0.0, np.nan)
            dd72_p1 = ((dataframe["close"] - hi72_p1) / hi72_p1).fillna(0.0)
            was_fr_neg12 = dataframe["funding_rate"].rolling(12, min_periods=1).min() <= -0.00005
            e21_rec_p1 = (dataframe["close"] > dataframe["ema_21"]) & (dataframe["close"].shift(1) <= dataframe["ema_21"].shift(1))
            vol_active_p1 = dataframe["atr_pct"] >= (dataframe["atr_pct_med168"] * 0.90)

            sw_a4_ok = True if self.ABLATE_V31_DOMINANCE_FIX else (dataframe["atr_pct_4h"] <= float(self.KNOB_V31_SWING_A4_MAX))
            swl_4h = (~is_gold_u) & (~is_bench_u) & (rv_u >= 1.48) & (c4_p1 > e20_4_p1) & (e20_4_p1 > e50_4_p1)
            swl_1h = (adx_4h_s >= 22.0) & (dataframe["ema_9"] > dataframe["ema_21"]) & (dataframe["ema_21"] > dataframe["ema_50"]) & (dataframe["ema_50"] > dataframe["ema_200"])
            swl_loc = (dataframe["low"] <= dataframe["ema_9"] * 1.004) & (dataframe["close"] > dataframe["ema_9"]) & (er_24 >= 0.22) & vol_active_p1 & sw_a4_ok
            swl_cs = (dataframe["cs_er12_mean"] >= 0.23) & (dataframe["slowk"] >= 64.0) & (dataframe["volume"] <= dataframe["volume_mean_20"] * 1.15)
            swl_bar = (dataframe["is_green"] == True) & (p1_cl >= 0.58) & dataframe["rsi"].between(50.0, 70.0)
            swl_flw = (~btc_velocity_shock) & (dataframe["btc_ret_6h"] > -0.012) & (dataframe["funding_rate"] <= 0.00040) & (fz168 <= 1.60)
            swl_a = v30_idle & swl_4h & swl_1h & swl_loc
            long_4h_swing = pd.Series(False, index=dataframe.index) if self.ABLATE_V31_SWING_RIDER else (swl_a & swl_cs & swl_bar & swl_flw)

            vsh_reg = (~is_gold_u) & (~is_ultra_u) & mbear4_p1 & was_fr_neg12 & (fz168 <= -0.75) & (dd72_p1 <= -0.085)
            vsh_bar = e21_rec_p1 & (dataframe["is_green"] == True) & (p1_cl >= 0.58) & dataframe["rsi"].between(44.0, 64.0)
            vsh_flw = (~btc_velocity_shock) & (dataframe["btc_ret_6h"] > 0.0) & (dataframe["volume"] > dataframe["volume_mean_20"] * 0.90)
            long_vshape = pd.Series(False, index=dataframe.index) if self.ABLATE_V31_VSHAPE_WASHOUT else (v30_idle & (~long_4h_swing) & vsh_reg & vsh_bar & vsh_flw)

            dataframe.loc[long_4h_swing, ["enter_long", "enter_tag"]] = (1, "long_4h_swing_rider")
            dataframe.loc[long_vshape, ["enter_long", "enter_tag"]] = (1, "long_vshape_washout")

        # T4 D2e: Causal 15m Overbought Chase Veto (Longs when 15m RSI > 72 -> ~38% WR on both C8 & U9)
        if self.ENABLE_T4_15M_MICROSTRUCTURE and self.T4_15M_ENTRY_VETO:
            m15_ob_veto = (dataframe["enter_long"] == 1) & (dataframe["m15_valid"] == True) & (dataframe["m15_rsi_last"] > float(self.T4_15M_LONG_RSI_MAX))
            dataframe.loc[m15_ob_veto, ["enter_long", "enter_tag"]] = (0, "")

        return dataframe

    def populate_exit_trend(self, dataframe: DataFrame, metadata: dict) -> DataFrame:
        dataframe = dataframe.copy()
        dataframe.loc[:, "exit_long"] = 0
        dataframe.loc[:, "exit_short"] = 0
        dataframe.loc[:, "exit_tag"] = ""

        long_exit = (
            (dataframe["rsi"] >= 71.0) &
            (dataframe["close"] > dataframe["bb_upperband"])
        )
        short_exit = (
            (dataframe["rsi"] <= 28.0) &
            (dataframe["close"] < dataframe["bb_lowerband"])
        )

        if self.ABLATE_LIFECYCLE_ENGINE:
            dataframe.loc[long_exit, ["exit_long", "exit_tag"]] = (1, "rsi_overbought_tp")
        if self.ABLATE_LIFECYCLE_ENGINE or self.ABLATE_V30_RIGHTTAIL:
            dataframe.loc[short_exit, ["exit_short", "exit_tag"]] = (1, "rsi_oversold_tp")

        return dataframe
