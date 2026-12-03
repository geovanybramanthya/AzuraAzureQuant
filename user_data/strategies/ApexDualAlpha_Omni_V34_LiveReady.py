"""ApexDualAlpha_Omni_V34_LiveReady (AzuraQuant V34 Grand Synthesis: T1 Short-MFE Backstop + T2 Small-Wallet Ruin Cure + T3 Universal Micro-Liquidity Guard; Exact $0.00 parity with V34_Champion)."""

import json, logging, math, os, threading, time
from pathlib import Path
from datetime import datetime, timezone, timedelta
from typing import Dict, Any
import numpy as np, pandas as pd, talib
import talib.abstract as ta
from pandas import DataFrame
from technical import qtpylib
from freqtrade.strategy import IStrategy, merge_informative_pair, stoploss_from_open
from freqtrade.persistence import Trade
from freqtrade.enums import CandleType
logger = logging.getLogger(__name__)
class ApexDualAlpha_Omni_V34_LiveReady(IStrategy):
    ENABLE_V33_T1_FADE_POS_FLOOR: bool = True; V33_T1_REGIME_GATED: bool = True; V33_T1_ALL_MFE_TAGS: bool = True
    V34_T1_LONG_POS_FLOOR: bool = False; V34_T1_SH_BACKSTOP_ROE: float = -0.0200
    V34_T3_MICRO_LIQ_MAX: float = 0.0025; V34_T3_LP_ATR_MIN: float = 0.0170; V34_T3_SW_ATR_MIN: float = 0.0120; V34_T3_SBD_VAL_MAX: float = 0.0040
    V33_T1_FADE_LOCK_FLOOR: float = 0.0020; V33_T1_FADE_LOCK_CEIL: float = 0.0110; V33_T1_SAF_MFE_TRIG: float = 0.0450; V33_T1_SBB_MFE_TRIG: float = 0.0420
    V33_T1_THIN_LIQ_MAX: float = 0.0060; V33_T1_MIN_ATR4H: float = 9.9900; V33_T2_SF_MIN_ATR4H: float = 0.0080; V33_T2_LIR_THIN_LIQ_MAX: float = 0.0060
    ENABLE_V33_T3_ATR_PRUNE: bool = True; V33_T3_COLLAPSE_ATR_K: float = 0.0000; V33_T3_PRUNE18_ATR_K: float = 1.0500; V33_T3_PRUNE24_ATR_K: float = 0.8500
    ENABLE_R3_F1_SECULAR_GUARD: bool = True
    R3_THIN_LIQ_MAX: float = 0.006; R3_NEG_FR30_MAX: float = -4.5e-05; R3_D1_EMA_SPAN: int = 120
    ENABLE_R4_G1_DEPTH_GUARD: bool = True; R4_VAL_MAX: float = 0.0048; R4_LP_FR30_MIN: float = 6.6e-05
    ENABLE_R2_T1_LEV_VOL_CAP: bool = True; ENABLE_R2_T1_BENCH_CALM_TREND: bool = True; ENABLE_R2_T1_STRUCT_CM_SBB: bool = True
    ENABLE_R2_T1_SBB_E50_GUARD: bool = True; R2_T1_PANIC_VOL_CAP: float = 0.068; ENABLE_R2_T1_ATR_DOA_GUARD: bool = True
    ENABLE_R2_UNIVERSAL_VOL_GUARD: bool = True; ENABLE_R2_SCALEOUT_LIFT_TP1: bool = True; ENABLE_T1_CS_PCT_V2: bool = True
    ENABLE_T1_EMG_E200_CAP: bool = True; T1_LP_LAG_S168_MAX: float = 0.015; ENABLE_T2_SHORT_SWING: bool = True
    ENABLE_T2_ANTI_SQUEEZE_SHIELD: bool = True; ENABLE_T2_ANTI_SQUEEZE_LEV: bool = True; ENABLE_T3_SQUEEZE_VETO: bool = True
    ENABLE_T3_DERIV_RISK_SCALING: bool = True; T3_C4_CROWD_LEV_CAP: float = 2.5; T3_C4_LEV_ATR_MIN: float = 0.025
    T3_C4_L_PM4Z_MIN: float = 1.20; T3_C4_L_OI24_MIN: float = 0.060; T3_C4_S_PM_MAX: float = -0.0008
    ENABLE_R2_T2_POST_LOSS_COOLDOWN: bool = True; ENABLE_R2_T2_UNSCALED_HEAT_CAP: bool = True; ENABLE_R2_T2_SOLO_BUDGET_REALLOC: bool = True
    R2_T2_COOL_HOURS: float = 96.0; R2_T2_COOL_SINGLE_LOSS_PCT: float = 0.015; R2_T2_COOL_NET_LOSS_PCT: float = -0.0175
    R2_T2_ANTI_STACK_HEAT_MIN: float = 0.0115; R2_T2_H3_MAX_HEAT: float = 0.0245; R2_T2_SOLO_REALLOC_MULT: float = 1.28
    R2_T2_SOLO_CAP_MULT: float = 1.28; R2_T2_SOLO_MAX_HEAT: float = 0.0480; R2_T2_SHORT_MAX_HEAT: float = 0.0480
    R2_T2_SHORT_HILEV_SIG_MIN: float = 0.105; R2_T2_SHORT_HILEV_MAX_HEAT: float = 0.0185; R2_T2_SHORT_MAX_NOTIONAL: float = 1.70
    R2_T2_LONG_HARD_CEIL: float = 0.500; R2_T2_SHORT_HARD_CEIL: float = 0.490; R2_T2_LP_CAP_ADD: float = 0.035
    R2_T2_IDLE_CAP_ADD: float = 0.42; R2_T2_IDLE1_CAP_ADD: float = 0.22; R2_T2_IDLE_ALLOW_HV_CL0: bool = True
    R2_T2_SOLO_SKIP_CL2_DD: float = 0.012; R2_T2_COOLDOWN_STRIP_SOLO: bool = False; R2_T2_DD_WINDOW_DAYS: float = 30.0
    R2_T2_DD_CD_MIN: float = 0.0720; R2_T2_DD_CD_MULT: float = 0.30; R2_T2_CD_STACK_MULT: float = 0.70
    R2_UNIFIED_SOLO_MAX_MULT: float = 1.28; R2_UNIFIED_SOLO_CAP_MAX: float = 1.28; R2_UNIFIED_LONG_CAP_MAX: float = 1.28
    R2_UNIFIED_SHORT_CAP_MAX: float = 1.28; R2_T3_C1_PREM_Z_MAX: float = -1.50; R2_T3_C1_PREM_CLOSE_MAX: float = -0.0012
    R2_T3_C4_CROWD_STK_MULT: float = 0.80; R2_T3_C4_CROWD_CAP_MULT: float = 0.80; R2_T3_C4_S_CLEAN_PM4Z_MIN: float = -1.00
    R2_T3_C4_S_CROWD_PM4Z_MAX: float = -1.50; ENABLE_R2_T3_SWING_UPGRADE: bool = True; R2_T3_SWING_PCTILE_MAX: float = 0.70
    R2_T3_SWING_OI24_MIN: float = -0.06; R2_T3_SWING_PMZ_MIN: float = -2.00; R2_T3_SWING_SOLO_CAP: float = 0.275
    ENABLE_R2_T3_CS_BASIS_DISPERSION: bool = True; R2_T3_CS_SPOT_LEAD_MULT: float = 1.18; R2_T3_CS_CROWD_LAG_MULT: float = 1.16
    R2_T3_CS_OI_CAP_PCT: float = 1.00; R2_T3_CS_MAX_SAME_OPEN: int = 0; R2_T3_CS_STK_CLIP_MAX: float = 1.40
    R2_T3_C4_CLEAN_STK_MULT: float = 1.25; R2_T3_C4_CLEAN_CAP_MULT: float = 1.22; ENABLE_R2_T4_ZERO_15M_1H_GEO: bool = True
    ENABLE_R2_T4_UNIVERSAL_RUNNER_RR: bool = True; ENABLE_T4_ATR_STOPS_AND_1D_MACRO: bool = True; ENABLE_T4_D1_LIFT_SMALL_TP: bool = True
    V32_EMG_CAP_ROE: float = -0.185; ENABLE_R3_F2_ACTUAL_ROE_CAP: bool = True; ENABLE_R3_F2_EARLY_LBB_TAIL: bool = True
    R3_F2_LBB_EARLY_DUR: float = 5.0; R3_F2_LBB_EARLY_ROE: float = -0.155; R3_F2_SHORT_CD_DD_MIN: float = 0.0340
    ENABLE_R4_G2_FIX_EQ_TAPER: bool = True; R4_FIX_EQ_TAPER_MULT: float = 3.00; R4_FIX_EQ_TAPER_FLOOR: float = 0.25
    ENABLE_V34_T2_PYR_EQ_GATE: bool = True; V34_T2_PYR_EQ_MULT: float = 3.00
    ENABLE_V34_T2_LOW_EQ_LEV_CAP: bool = True; V34_T2_LEV_CAP_MULT: float = 2.60; V34_T2_LEV_CAP_MAX: float = 2.5
    T4_D1_ROI_1173_UNALN: float = 0.012; T4_D1_ROI_1680_UNALN: float = 0.012; T4_D1_ROI_2880_BASE: float = 0.012
    T4_D1_ROI_3600_BASE: float = 0.012; T4_D1_LIFT_BTC_19H: float = 0.0280; T4_D1_LIFT_BTC_19H_UNALN: float = 0.0120
    T4_D1_LIFT_ETH_LO: float = 0.0080; T4_D1_LIFT_ETH_HI: float = 0.0360; T4_D1_LIFT_ETH_HI_UNALN: float = 0.0240
    T4_D1_LIFT_P2_20H: float = 0.0240; T4_E4_RUNNER_MFE_MIN: float = 0.100; T4_E4_RUNNER_LOCK_LO: float = 0.78
    T4_E4_RUNNER_LOCK_MD: float = 0.82; T4_E4_RUNNER_LOCK_HI: float = 0.85; T4_E4_ALN_FLOOR_MID: float = 0.52
    T4_E4_ALN_FLOOR_HI: float = 0.62; T4_E4_CHAND4H_MULT: float = 1.35
    # Core Tunable Parameters (preserved for +-15% perturbation robustness audits)
    KNOB_V31_LIQ_CUSH_MIN: float = 6.4; KNOB_V31_IDLE_BOOST: float = 1.66; KNOB_V31_HV_CAP: float = 0.200
    KNOB_V31_HV_TRANS_CAP: float = 0.215; KNOB_V31_LONG_HARD_CAP: float = 0.455; KNOB_V31_SHORT_HARD_CAP: float = 0.355
    KNOB_V31_VALLEY_LO: float = 0.026; KNOB_V31_VALLEY_HI: float = 0.040; KNOB_V31_SWING_LEV_CAP: float = 2.5
    KNOB_V31_SBB_COMP_CAP: float = 0.320; KNOB_V31_SWING_A4_MAX: float = 0.035; KNOB_V31_LP_HARD_CAP: float = 0.205
    KNOB_V31_LP_NOT_RATIO: float = 0.92; KNOB_V31_SWING_CAP: float = 0.135; KNOB_V31_SWING_STACK_MULT: float = 0.45
    KNOB_GLOBAL_THRESH_SCALE: float = 1.0; KNOB_P1_CUSTOM_SL_ROE: float = -0.015; KNOB_P2_SCALEOUT_FRAC: float = 0.48
    KNOB_RANGE_TP_ROE: float = 0.0420; KNOB_SLOT01_BOOST: float = 1.0500; KNOB_ADX_GATE_SCALE: float = 1.0
    KNOB_BREAKOUT_TP_ROE: float = 0.0420; KNOB_PULLBACK_STALL_ROE: float = 0.0330; KNOB_STALE_PRUNE_SCALE: float = 1.0
    KNOB_KELLY_SCALE: float = 1.0; INTERFACE_VERSION = 3
    max_open_trades = 8
    ACTIVE_RISK_SLOTS = 5
    position_adjustment_enable = True
    max_entry_position_adjustment = 1
    ENABLE_PYRAMID = True
    can_short: bool = True
    timeframe = "1h"
    informative_timeframe = "4h"
    minimal_roi = {"0": 2.500, "60": 0.526, "180": 0.180, "467": 0.155, "688": 0.092, "1173": 0.010}
    stoploss = -0.280
    use_custom_stoploss = True
    trailing_stop = False
    order_types = {"entry": "limit", "exit": "limit", "emergency_exit": "market", "force_exit": "market", "stoploss": "market", "stoploss_on_exchange": True, "stoploss_on_exchange_interval": 60}
    order_time_in_force = {"entry": "GTC", "exit": "GTC"}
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
            raw_mot = config.get("max_open_trades", None)
            if isinstance(raw_mot, (int, float)) and not isinstance(raw_mot, bool):
                if math.isfinite(float(raw_mot)) and 0 < int(raw_mot) < self.max_open_trades:
                    config["max_open_trades"] = self.max_open_trades
            elif raw_mot is None:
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
        self._t2_hist_memo = None
        if isinstance(config, dict) and bool(config.get("dry_run", False)) and config.get("dry_run_wallet"):
            self._last_known_wallet = float(config.get("dry_run_wallet"))
        else:
            self._last_known_wallet = 0.0
        self._wallet_needs_refresh, self._wallet_synced_open_ids = False, set()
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
            "last_updated": None, "daemon_status": "STALE_OR_UNAVAILABLE", "is_stale": True,
            "macro_sentiment": {"score": 0.0, "regime": "NEUTRAL", "macro_blackout_active": False, "is_macro_blackout_active": False, "macro_crash_alert": False, "is_macro_crash_alert": False},
            "macro_blackout_active": False, "is_macro_blackout_active": False, "macro_crash_alert": False, "is_macro_crash_alert": False, "pairs": {},
        }
        if self._is_backtest_mode():
            return safe_neutral
        now = time.time()
        if (now - self._sentiment_cache_time >= 15.0) or not self._sentiment_cache:
            with self._sentiment_lock:
                if (time.time() - self._sentiment_cache_time >= 15.0) or not self._sentiment_cache:
                    custom_path = getattr(self, "_sentiment_file_path", None) or os.environ.get("FREQTRADE_SENTIMENT_FILE")
                    cands = [Path(custom_path) if custom_path else Path("user_data/data/sentiment_state.json"), Path("/freqtrade/user_data/data/sentiment_state.json")]
                    loaded_data = None
                    for fp in cands:
                        if fp.is_file():
                            try:
                                loaded_data = json.loads(fp.read_text(encoding="utf-8"))
                                if loaded_data:
                                    break
                            except Exception as e:
                                logger.debug(f"Failed to load sentiment state from {fp}: {e}")
                    if not isinstance(loaded_data, dict):
                        self._sentiment_cache = safe_neutral
                    else:
                        lu_val = loaded_data.get("last_updated")
                        is_stale = not bool(lu_val)
                        if not is_stale:
                            try:
                                if isinstance(lu_val, (int, float)):
                                    lu_epoch = float(lu_val)
                                elif isinstance(lu_val, str):
                                    lu_epoch = datetime.fromisoformat(lu_val[:-1] + "+00:00" if lu_val.endswith("Z") else lu_val).timestamp()
                                else:
                                    lu_epoch = 0.0
                                is_stale = (now - lu_epoch > 180.0)
                            except Exception:
                                is_stale = True
                        self._sentiment_cache = safe_neutral if is_stale else loaded_data
                    self._sentiment_cache_time = now
        raw_state = self._sentiment_cache or {}
        if pair is None:
            return raw_state
        pairs_dict = raw_state.get("pairs") if isinstance(raw_state.get("pairs"), dict) else {}
        raw_ps = pairs_dict.get(pair) or pairs_dict.get(f"{pair}:USDT") or pairs_dict.get(pair.split(":")[0])
        pair_sent = raw_ps if isinstance(raw_ps, dict) else {}
        macro_sent = raw_state.get("macro_sentiment", {}) if isinstance(raw_state.get("macro_sentiment"), dict) else {}
        p_score = self._safe_float(pair_sent.get("sentiment_score") if isinstance(pair_sent, dict) else None, 0.0)
        is_ev_blk = bool(pair_sent.get("blackout_active", False) or pair_sent.get("is_event_risk_blackout", False))
        m_blk = bool(raw_state.get("macro_blackout_active", False) or macro_sent.get("macro_blackout_active", False) or macro_sent.get("is_macro_blackout_active", False))
        m_crash = bool(raw_state.get("macro_crash_alert", False) or macro_sent.get("macro_crash_alert", False) or macro_sent.get("is_macro_crash_alert", False))
        m_raw = macro_sent.get("score") if macro_sent.get("score") is not None else raw_state.get("macro_score")
        m_score = self._safe_float(m_raw, 0.0)
        resolved = dict(pair_sent)
        resolved.update({
            "pair": pair, "pair_score": p_score, "sentiment_score": p_score, "is_event_risk_blackout": is_ev_blk, "blackout_active": is_ev_blk, "macro_blackout_active": m_blk, "is_macro_blackout_active": m_blk,
            "macro_crash_alert": m_crash, "is_macro_crash_alert": m_crash, "macro_score": m_score, "macro_sentiment": macro_sent, "pairs": pairs_dict, "last_updated": raw_state.get("last_updated"), "is_stale": raw_state.get("is_stale", False),
        })
        return resolved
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
        cs_bear = self._safe_float(candle.get("cs_bear_breadth", 0.0), 0.0)
        return (sk < 21.5) and (er24 < 0.025) and (cs_bear < 0.05)
    def _estimate_pair_min_stake(self, pair: str, current_rate: float, lev: float, include_stoploss: bool = True) -> float | None:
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
            sl_res = 1.05 if (self._is_backtest_mode() or not include_stoploss) else max(min(1.05 / max(0.1, 1.0 - abs(float(self.stoploss))), 1.5), 1.0)
            notional_floor = max(min_amt * c_size * current_rate * 1.05, min_cost * sl_res)
            if notional_floor > 0.0:
                return notional_floor / eff_lev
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
    _CANDLE_FLOAT_SPEC = (
        ("open", "open", 0.0), ("close", "close", 0.0), ("high", "high", 0.0), ("low", "low", 0.0),
        ("atr", "atr", 0.0), ("atr_pct", "atr_pct", 0.0), ("atr_pct_4h", "atr_pct_4h", 0.015),
        ("atr_pct_pctile_672", "atr_pct_pctile_672", 0.5), ("atr_pct_med168", "atr_pct_med168", 0.0),
        ("atr_pct_med672", "atr_pct_med672", 0.010), ("rel_vol_672", "rel_vol_672", 1.0), ("rel_liq_vs_btc_672", "rel_liq_vs_btc_672", 1.0),
        ("btc_corr_336", "btc_corr_336", 0.8), ("btc_corr_672", "btc_corr_672", 0.8),
        ("rsi", "rsi", 50.0), ("slowk", "slowk", 50.0), ("slowd", "slowd", 50.0),
        ("funding_rate", "funding_rate", 0.0001), ("funding_mean_24h", "funding_mean_24h", 0.0001),
        ("volume", "volume", 0.0), ("volume_mean_20", "volume_mean_20", 1.0),
        ("support_level_20", "support_level_20", 0.0), ("er_12", "er_12", 0.30), ("er_24", "er_24", 0.30),
        ("fr_zscore_168", "fr_zscore_168", 0.0), ("ema168_slope24", "ema168_slope24", 0.0),
        ("dc72_pos", "dc72_pos", 0.5), ("btc_ema168_slope24", "btc_ema168_slope24_btc_1h", 0.0),
        ("ser_12", "ser_12", 0.0), ("cs_bull_breadth", "cs_bull_breadth", 0.50),
        ("cs_bear_breadth", "cs_bear_breadth", 0.25), ("cs_bull_4h", "cs_bull_4h", 0.50),
        ("cs_bear_4h", "cs_bear_4h", 0.25), ("cs_er12_mean", "cs_er12_mean", 0.30),
        ("cs_mom_rank", "cs_mom_rank", 3.5), ("cs_mom_pct", "cs_mom_pct", 0.5),
        ("cs_active_n", "cs_active_n", 7.0), ("fr_div", "fr_div", 0.0),
        ("cs_prem_rank_pct", "cs_prem_rank_pct", 0.5), ("cs_prem4_rank_pct", "cs_prem4_rank_pct", 0.5),
        ("cs_oi_chg_pct", "cs_oi_chg_pct", 0.5), ("cs_prem_valid", "cs_prem_valid", 0.0),
        ("cs_oi_valid", "cs_oi_valid", 0.0),
        ("btc_ret_6h", "btc_ret_6h", 0.0),
        ("oi_valid", "oi_valid", 0.0), ("oi_pct_4h", "oi_pct_4h", 0.0), ("oi_pct_24h", "oi_pct_24h", 0.0),
        ("oi_zscore_168", "oi_zscore_168", 0.0), ("oi_chg4_z168", "oi_chg4_z168", 0.0),
        ("prem_valid", "prem_valid", 0.0), ("prem_close", "prem_close", 0.0), ("prem_mean_4h", "prem_mean_4h", 0.0),
        ("prem_zscore_168", "prem_zscore_168", 0.0), ("prem4_zscore_168", "prem4_zscore_168", 0.0),
        ("ret_4h", "ret_4h", 0.0),
        ("h1_body_ret", "h1_body_ret", 0.0), ("h1_up_wick", "h1_up_wick", 0.0),
        ("h1_lo_wick", "h1_lo_wick", 0.0), ("h1_vol_ratio", "h1_vol_ratio", 1.0),
        ("h1_close_loc", "h1_close_loc", 0.5),
        ("d1_adx", "d1_adx", 25.0), ("d1_ema20_slope3", "d1_ema20_slope3", 0.0), ("btc_d1_slope3", "btc_d1_slope3", 0.0),
    )
    _CANDLE_BOOL_SPEC = (
        ("d1_valid", "d1_valid", False), ("d1_bull", "d1_bull", False),
        ("d1_bear", "d1_bear", False), ("d1_above_ema50", "d1_above_ema50", True),
        ("btc_d1_valid", "btc_d1_valid", False), ("btc_d1_bull", "btc_d1_bull", False),
        ("btc_d1_bear", "btc_d1_bear", False), ("btc_d1_above_ema50", "btc_d1_above_ema50", True),
    )
    _CANDLE_INT_SPEC = (
        ("h1_micro_lh", "h1_micro_lh", 0), ("h1_micro_hl", "h1_micro_hl", 0),
    )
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
                        row = analyzed_df.iloc[-1]
                        sf, tf4 = self._safe_float, self.informative_timeframe
                        c = sf(row.get("close", 0.0), 0.0)
                        rec = {"idx": -1}
                        for k, col, dft in self._CANDLE_FLOAT_SPEC:
                            rec[k] = sf(row.get(col, dft), dft)
                        rec["open"] = sf(row.get("open", c), c)
                        rec["high"] = sf(row.get("high", c), c)
                        rec["low"] = sf(row.get("low", c), c)
                        rec["atr_pct_4h"] = sf(row.get("atr_pct_4h", row.get(f"atr_pct_4h_{tf4}", 0.015)), 0.015)
                        for k in ("ema_9", "ema_21", "ema_50", "ema_200", "bb_middleband"):
                            rec[k] = sf(row.get(k, c), c)
                        rec["bb_upperband"] = sf(row.get("bb_upperband", c * 1.02), c * 1.02)
                        rec["bb_lowerband"] = sf(row.get("bb_lowerband", c * 0.98), c * 0.98)
                        rec["adx_4h"] = sf(row.get(f"adx_{tf4}", 25.0), 25.0)
                        rec["ema_20_4h"] = sf(row.get(f"ema_20_{tf4}", c), c)
                        rec["atr_4h"] = sf(row.get(f"atr_{tf4}", 0.0), 0.0)
                        for k, col, dft in (
                            ("macro_bull_4h", f"macro_bull_4h_{tf4}", False), ("macro_bear_4h", f"macro_bear_4h_{tf4}", False),
                            ("btc_strong_bull_4h", "btc_strong_bull_btc_4h", True), ("adx_rising_4h", f"adx_rising_{tf4}", False),
                        ):
                            rv_b = row.get(col, dft)
                            rec[k] = dft if pd.isna(rv_b) else bool(rv_b)
                        for k, col, dft in self._CANDLE_BOOL_SPEC:
                            rv_b = row.get(col, dft)
                            rec[k] = dft if pd.isna(rv_b) else bool(rv_b)
                        for k, col, dft in self._CANDLE_INT_SPEC:
                            rec[k] = int(sf(row.get(col, dft), float(dft)))
                        return rec
                except Exception as e:
                    logger.warning(f"DataProvider candle retrieval exception for {pair}: {e}")
        return None
    def _get_causal_peak_profit(self, pair: str, trade: Trade,
            current_time: datetime, lev: float, current_rate: float, prev_candle: Dict[str, Any] | None) -> tuple[float, float]:
        """Reconstruct post-entry MFE strictly from closed candles [open_hour..T-1] + open(T)."""
        open_rate = float(getattr(trade, "open_rate", 0.0) or 0.0)
        if open_rate <= 0.0:
            return 0.0, 0.0
        is_short = bool(trade.is_short)
        best_rate = open_rate
        if current_rate and current_rate > 0.0:
            best_rate = min(best_rate, current_rate) if is_short else max(best_rate, current_rate)
        found_in_cache = False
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
                        found_in_cache = True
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
            else:
                found_in_cache = True
        if (not found_in_cache) and (not self._is_backtest_mode()):
            raw_peak = getattr(trade, "min_rate" if is_short else "max_rate", None)
            if isinstance(raw_peak, (int, float)) and math.isfinite(float(raw_peak)) and raw_peak > 0.0:
                best_rate = min(best_rate, float(raw_peak)) if is_short else max(best_rate, float(raw_peak))
        if not is_short:
            peak_profit = (best_rate - open_rate) / open_rate * lev
        else:
            peak_profit = (open_rate - best_rate) / open_rate * lev
        return best_rate, max(0.0, peak_profit)
    def _get_causal_cum_atr(self, pair: str, trade: Trade, current_time: datetime, prev_candle: Dict[str, Any] | None, trade_duration_h: float) -> float:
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
        if int(getattr(ot, "nr_of_successful_exits", 0) or 0) >= 1:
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
            if int(getattr(ot, "nr_of_successful_exits", 0) or 0) >= 1:
                derisked_count += 1
                continue
            try:
                if ot_c:
                    ot_close = ot_c.get("close", 0.0)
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
        macro_score = self._safe_float(macro_sent.get("score") if macro_sent.get("score") is not None else sent.get("macro_score"), 0.0)
        global_abort = macro_crash or (macro_score <= -0.45)
        score = self._safe_float(sent.get("pair_score") if sent.get("pair_score") is not None else sent.get("sentiment_score"), 0.0)
        is_short = str(side).lower() in ("short", "sell")
        amt_f = self._safe_float(amount, 0.0)
        rate_f = self._safe_float(rate, 0.0)
        if amt_f <= 0.0 or rate_f <= 0.0:
            return False
        if isinstance(self.config, dict) and self.config.get("stake_amount") == "unlimited":
            wk = float(getattr(self, "_last_known_wallet", 0.0) or 0.0)
            lev_c = self._calc_dynamic_leverage(pair, current_time, side, entry_tag)
            if hasattr(self, "dp") and self.dp and hasattr(self.dp, "market"):
                try:
                    mkt = self.dp.market(pair)
                    m_lev = self._safe_float(((mkt.get("limits") or {}).get("leverage") or {}).get("max") if isinstance(mkt, dict) else None, 0.0)
                    if m_lev > 0.0:
                        lev_c = min(lev_c, m_lev)
                except Exception as mkt_err:
                    logger.warning(f"Failed reading max leverage for {pair} in confirm_trade_entry: {mkt_err}")
            if wk > 0.0 and ((amt_f * rate_f / max(1.0, lev_c)) < 0.053 * wk):
                return False
        if not is_short:
            if is_pair_blackout or global_abort or (score < -0.35):
                return False
        else:
            if global_abort or (score >= 0.40):
                return False
        try:
            open_trades = Trade.get_open_trades() or []
            unscaled_trades = [t for t in open_trades if int(getattr(t, "nr_of_successful_exits", 0) or 0) == 0]
            total_open = len(unscaled_trades)
            cte_c = self._get_candle_info(pair, current_time)
            is_b_cte, is_lv_cte, _ = self._tier_flags(pair, cte_c)
            is_core6 = (not is_b_cte) and (not is_lv_cte)
            tag_str = str(entry_tag or "")
            derisked_count, has_low_beta = self._eval_open_cluster_state(open_trades, current_time)
            if total_open >= self.ACTIVE_RISK_SLOTS + 1:
                return False
            if total_open == self.ACTIVE_RISK_SLOTS and derisked_count < 1:
                return False
            if (not is_short) and ("breakout" in tag_str):
                open_lbo = sum(1 for t in unscaled_trades if "breakout" in str(getattr(t, "enter_tag", "") or ""))
                if open_lbo >= 2:
                    return False
            v31_p1_tags = ("long_4h_swing_rider", "long_vshape_washout")
            t2_sw_tags = ("short_4h_swing_rider",)
            is_sw_cte = (tag_str in v31_p1_tags) or (self.ENABLE_T2_SHORT_SWING and (tag_str in t2_sw_tags))
            if is_sw_cte:
                all_sw_tags = v31_p1_tags + t2_sw_tags
                if (total_open >= 3 and derisked_count < 1) or total_open >= 4:
                    return False
                open_p1_same = sum(1 for t in unscaled_trades if (str(getattr(t, "enter_tag", "") or "") in all_sw_tags) and (bool(getattr(t, "is_short", False)) == is_short))
                if open_p1_same >= 2 or (open_p1_same >= 1 and derisked_count < 1):
                    return False
            if "range_sweep" in tag_str:
                open_lrs = sum(1 for t in unscaled_trades if ("range_sweep" in str(getattr(t, "enter_tag", "") or "")) and not bool(getattr(t, "is_short", False)))
                open_srs = sum(1 for t in unscaled_trades if ("range_sweep" in str(getattr(t, "enter_tag", "") or "")) and bool(getattr(t, "is_short", False)))
                if (open_lrs + open_srs) >= 2 or ((not is_short) and open_lrs >= 1):
                    return False
            if is_short and "bb_fade" in tag_str:
                open_sbb = sum(1 for t in unscaled_trades if "bb_fade" in str(getattr(t, "enter_tag", "") or ""))
                if open_sbb >= 3 or (open_sbb == 2 and derisked_count < 1):
                    return False
            if is_short and "breakdown" in tag_str:
                open_breakdowns = sum(1 for t in unscaled_trades if "breakdown" in str(getattr(t, "enter_tag", "") or ""))
                if open_breakdowns >= 3:
                    return False
                if open_breakdowns == 2:
                    cs_bear4_bd = float(cte_c.get("cs_bear_4h", 0.0)) if cte_c else 0.0
                    if derisked_count < 1 and cs_bear4_bd < 0.43:
                        return False
            if not is_lv_cte:
                same_side_count = sum(1 for t in unscaled_trades if (bool(getattr(t, "is_short", False)) == is_short) and (not self._is_lv_trade(t, current_time)))
            else:
                same_side_count = sum(1 for t in unscaled_trades if bool(getattr(t, "is_short", False)) == is_short)
            if ("calm_trend" in tag_str) and same_side_count > 0:
                return False
            if is_short:
                same_shorts = [t for t in open_trades if bool(getattr(t, "is_short", False))]
                derisked_shorts, _ = self._eval_open_cluster_state(same_shorts, current_time)
                if same_side_count >= 4:
                    return False
                if same_side_count == 3:
                    return bool((is_lv_cte or (("fade" in tag_str or "range_sweep" in tag_str) and is_core6)) and derisked_shorts >= 1)
                if same_side_count == 2 and not is_lv_cte:
                    cs_bear_cte = float(cte_c.get("cs_bear_breadth", 0.25)) if cte_c else 0.25
                    cs_bear4_cte = float(cte_c.get("cs_bear_4h", 0.25)) if cte_c else 0.25
                    s2_tag_ok = ("fade" in tag_str) or ("breakdown" in tag_str) or ("impulse" in tag_str)
                    sync_bear_fade_ok = s2_tag_ok and is_core6 and (cs_bear_cte >= 0.57) and (cs_bear4_cte >= 0.43)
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
    def confirm_trade_exit(self, pair: str, trade: Trade, order_type: str, amount: float, rate: float, time_in_force: str, exit_reason: str, current_time: datetime, **kwargs) -> bool:
        if not self._is_backtest_mode():
            self._wallet_needs_refresh = True
        return True
    def _is_hv_decoupled_v31(self, pair: str, candle: Dict[str, Any] | None) -> bool:
        """Causal coin-agnostic decoupled hyper-vol detector."""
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
    def _eval_same_side_heat_taper(self, unscaled_same_side: list, current_time: datetime,
            opp_side_open: int, tag: str, is_short: bool, is_fixed: bool = False) -> tuple[float, int]:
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
    def _calc_notional_cap_ratio(self, is_short: bool, is_bench_sz: bool, is_lowvol_sz: bool, is_hv_sz: bool, is_hv_v31: bool, tag: str, a4_t1: float) -> float:
        """Risk-parity single-position notional ceiling (margin * leverage / reference_equity)."""
        if is_bench_sz:
            return 0.72 if is_short else 0.84
        if is_lowvol_sz:
            return 1.32 if a4_t1 >= 0.0065 else 0.66
        if is_hv_sz:
            return 0.67
        if is_hv_v31:
            return 0.71
        if is_short:
            if self.ENABLE_T2_SHORT_SWING and tag == "short_4h_swing_rider":
                return 1.00 if self.ENABLE_R2_T3_SWING_UPGRADE else 0.80
            if tag == "short_crowded_fade_alpha":
                return 1.54
            if tag == "short_impulse_retest":
                return 1.44
            if "bb_fade" in tag:
                return 1.08
            if "breakdown" in tag:
                return 0.78
            if "range_sweep" in tag:
                return 1.15
            return 0.86
        if tag == "long_4h_swing_rider":
            return 0.84
        if tag == "long_vshape_washout":
            return 0.66
        if "calm_trend" in tag:
            return 0.78
        if tag in ("long_breakout_expansion", "long_impulse_retest"):
            return 1.66
        if "range_sweep" in tag:
            return 1.62
        if "bb_pullback" in tag:
            return 1.24
        lp_nr = float(self.KNOB_V31_LP_NOT_RATIO)
        return lp_nr if a4_t1 < 0.0190 else min(1.40, lp_nr + 0.08)
    def _calc_regime_quality_mult(self, is_short: bool, is_core6: bool, is_lowvol_sz: bool,
            tag: str, s168_t1: float, adx_4h: float, ap_ratio_t1: float, is_fixed: bool = False) -> tuple[float, float]:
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
                is_coil = ("range_sweep" in tag) or ("breakout" in tag)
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
    def _eval_t3_deriv_risk(self, is_short: bool, is_lowvol: bool, candle: Dict[str, Any] | None) -> tuple[float, float, bool]:
        """Causal T-1 OI + Premium risk allocator (neutral 1.0/1.0/False on missing data)."""
        if (not self.ENABLE_T3_DERIV_RISK_SCALING) or is_lowvol or (not candle):
            return 1.0, 1.0, False
        oi_ok = self._safe_float(candle.get("oi_valid", 0.0), 0.0) > 0.5
        pm_ok = self._safe_float(candle.get("prem_valid", 0.0), 0.0) > 0.5
        if (not oi_ok) and (not pm_ok):
            return 1.0, 1.0, False
        oi4 = self._safe_float(candle.get("oi_pct_4h", 0.0), 0.0)
        oi24 = self._safe_float(candle.get("oi_pct_24h", 0.0), 0.0)
        oi_z = self._safe_float(candle.get("oi_zscore_168", 0.0), 0.0)
        pm_c = self._safe_float(candle.get("prem_close", 0.0), 0.0)
        pm4_z = self._safe_float(candle.get("prem4_zscore_168", 0.0), 0.0)
        ret4 = self._safe_float(candle.get("ret_4h", 0.0), 0.0)
        c_stk, c_cap = float(self.R2_T3_C4_CLEAN_STK_MULT), float(self.R2_T3_C4_CLEAN_CAP_MULT)
        k_stk, k_cap = float(self.R2_T3_C4_CROWD_STK_MULT), float(self.R2_T3_C4_CROWD_CAP_MULT)
        if not is_short:
            l_crowd_pm = pm_ok and (pm4_z > float(self.T3_C4_L_PM4Z_MIN))
            l_crowd_oi = oi_ok and ((oi24 > float(self.T3_C4_L_OI24_MIN)) or ((oi4 > 0.015) and (ret4 < 0.0)))
            if l_crowd_pm or l_crowd_oi:
                return k_stk, k_cap, True
            if oi_ok and pm_ok and (oi_z < 0.0) and (pm4_z <= 0.30) and (oi4 <= 0.015):
                return c_stk, c_cap, False
            return 1.0, 1.0, False
        if pm_ok and (pm4_z <= float(self.R2_T3_C4_S_CROWD_PM4Z_MAX)) and (pm_c < float(self.T3_C4_S_PM_MAX)):
            return k_stk, k_cap, True
        if oi_ok and pm_ok and (oi24 <= 0.0) and (pm4_z >= float(self.R2_T3_C4_S_CLEAN_PM4Z_MIN)) and (oi4 <= 0.015):
            return c_stk, c_cap, False
        return 1.0, 1.0, False
    def _eval_t3_cs_basis_mult(self, is_short: bool, is_lowvol: bool, candle: Dict[str, Any] | None, same_side_open: int = 0, is_deriv_crowded: bool = False) -> tuple[float, float]:
        """Causal T-1 cross-sectional basis & OI relative-value allocator (neutral 1.0/1.0 fallback)."""
        if (not self.ENABLE_R2_T3_CS_BASIS_DISPERSION) or is_lowvol or is_deriv_crowded or (not candle):
            return 1.0, 1.0
        if same_side_open > int(self.R2_T3_CS_MAX_SAME_OPEN):
            return 1.0, 1.0
        sf = self._safe_float
        if (sf(candle.get("cs_prem_valid", 0.0), 0.0) <= 0.5) or (sf(candle.get("cs_active_n", 0.0), 0.0) < 4.0):
            return 1.0, 1.0
        if (sf(candle.get("cs_oi_valid", 0.0), 0.0) > 0.5) and (sf(candle.get("cs_oi_chg_pct", 0.5), 0.5) > float(self.R2_T3_CS_OI_CAP_PCT)):
            return 1.0, 1.0
        cs_pm, cs_pm4, cs_mom = sf(candle.get("cs_prem_rank_pct", 0.5), 0.5), sf(candle.get("cs_prem4_rank_pct", 0.5), 0.5), sf(candle.get("cs_mom_pct", 0.5), 0.5)
        if not is_short:
            if (cs_pm <= 0.35) and (cs_mom <= 0.45):
                bm = float(self.R2_T3_CS_SPOT_LEAD_MULT)
                return bm, min(1.14, 1.0 + 0.75 * (bm - 1.0))
            return 1.0, 1.0
        if (cs_pm4 >= 0.65) and (cs_mom >= 0.55):
            sm = float(self.R2_T3_CS_CROWD_LAG_MULT)
            return sm, min(1.12, 1.0 + 0.75 * (sm - 1.0))
        return 1.0, 1.0
    # --- V32-R2 Track 2: Causal Portfolio Risk-Parity Heat Budget & Cooldown Layer ---
    def _t2_any_enabled(self) -> bool:
        return bool(self.ENABLE_R2_T2_POST_LOSS_COOLDOWN) or bool(self.ENABLE_R2_T2_UNSCALED_HEAT_CAP) or bool(self.ENABLE_R2_T2_SOLO_BUDGET_REALLOC)
    @staticmethod
    def _t2_norm_utc(dt: datetime) -> datetime:
        return dt if dt.tzinfo is not None else dt.replace(tzinfo=timezone.utc)
    def _t2_get_closed_before(self, cur_utc: datetime) -> list:
        try:
            raw_closed = Trade.get_trades_proxy(is_open=False) or []
        except Exception as db_err:
            logger.warning(f"Closed-trade DB query failed in _t2_get_closed_before: {db_err}")
            return []
        strat_name = self.get_strategy_name()
        out = [
            (self._t2_norm_utc(cd), tr) for tr in raw_closed
            if (not (s_tr := getattr(tr, "strategy", None)) or s_tr == strat_name)
            and (cd := (getattr(tr, "close_date_utc", None) or getattr(tr, "close_date", None))) is not None
            and self._t2_norm_utc(cd) < cur_utc
        ]
        out.sort(key=lambda x: x[0])
        return out
    def _t2_resolve_ref_equity(self, closed_before: list, total_realized: float, true_total_tradable: float | None = None) -> float:
        cfg = self.config if isinstance(self.config, dict) else {}
        init_w = self._safe_float(cfg.get("dry_run_wallet", 0.0), 0.0)
        if (self._is_backtest_mode() or bool(cfg.get("dry_run", False))) and init_w > 0.0:
            return max(1.0, init_w + total_realized)
        tbr = float(np.clip(self._safe_float(cfg.get("tradable_balance_ratio", 0.95), 0.95), 0.50, 1.00))
        if true_total_tradable is not None and true_total_tradable > 0.0:
            return max(1.0, float(true_total_tradable) / tbr)
        wk = self._safe_float(getattr(self, "_last_known_wallet", 0.0), 0.0)
        rec_stk = max((self._safe_float(getattr(tr, "max_stake_amount", 0.0) or getattr(tr, "stake_amount", 0.0), 0.0) for _, tr in closed_before[-10:]), default=0.0)
        return max(1.0, wk, init_w + total_realized, 4.0 * rec_stk)
    def _t2_eval_closed_history_state(self, cur_utc: datetime, true_total_tradable: float | None = None) -> Dict[str, Any]:
        closed_before = self._t2_get_closed_before(cur_utc)
        memo_key = (cur_utc, len(closed_before), closed_before[-1][0] if closed_before else None, round(float(true_total_tradable or 0.0), 2))
        memo = getattr(self, "_t2_hist_memo", None)
        if memo is not None and memo[0] == memo_key:
            return memo[1]
        total_realized = sum(self._safe_float(getattr(tr, "close_profit_abs", 0.0), 0.0) for _, tr in closed_before)
        ref_eq = self._t2_resolve_ref_equity(closed_before, total_realized, true_total_tradable)
        cool_cut = cur_utc - timedelta(hours=max(1.0, float(self.R2_T2_COOL_HOURS)))
        dd_cut = (cur_utc - timedelta(days=float(self.R2_T2_DD_WINDOW_DAYS))) if float(self.R2_T2_DD_WINDOW_DAYS) > 0.0 else None
        is_bt, is_dry = self._is_backtest_mode(), bool(self.config.get("dry_run", True))
        max_single_loss, net_96h_abs, win_start_eq, consec_losses = 0.0, 0.0, None, 0
        if is_bt or is_dry:
            cur_eq = max(1.0, ref_eq - total_realized)
            roll_peak, in_dd_win = cur_eq, (dd_cut is None)
            for cd_utc, tr in closed_before:
                eq_before, pa = cur_eq, self._safe_float(getattr(tr, "close_profit_abs", 0.0), 0.0)
                tr_rat = pa / max(1.0, eq_before)
                if is_bt or (dd_cut is None) or (cd_utc >= dd_cut):
                    consec_losses = (consec_losses + 1) if pa < 0.0 else (0 if tr_rat >= 0.0060 else consec_losses)
                if (not in_dd_win) and (dd_cut is not None) and (cd_utc >= dd_cut):
                    in_dd_win, roll_peak = True, eq_before
                cur_eq += pa
                if in_dd_win and cur_eq > roll_peak:
                    roll_peak = cur_eq
                if cd_utc >= cool_cut:
                    win_start_eq = eq_before if win_start_eq is None else win_start_eq
                    max_single_loss = max(max_single_loss, -tr_rat) if pa < 0.0 else max_single_loss
                    net_96h_abs += pa
        else:
            win_cut = min(cool_cut, dd_cut) if dd_cut is not None else cool_cut
            eq_after, eq_floor, roll_peak, in_dd_win, streak_open = float(ref_eq), max(1.0, 0.50 * float(ref_eq)), float(ref_eq), (dd_cut is None), True
            for cd_utc, tr in reversed(closed_before):
                pa = self._safe_float(getattr(tr, "close_profit_abs", 0.0), 0.0)
                eq_before = max(eq_floor, eq_after - pa)
                tr_rat = float(np.clip(pa / max(1.0, eq_before), -1.0, 10.0))
                if streak_open:
                    if dd_cut is not None and cd_utc < dd_cut:
                        streak_open = False
                    else:
                        consec_losses += 1 if pa < 0.0 else 0
                        streak_open = False if (pa >= 0.0 and tr_rat >= 0.0060) else streak_open
                if (dd_cut is None) or (cd_utc >= dd_cut):
                    in_dd_win, roll_peak = True, max(roll_peak, eq_before)
                if cd_utc >= cool_cut:
                    win_start_eq, net_96h_abs = eq_before, net_96h_abs + pa
                    max_single_loss = max(max_single_loss, -tr_rat) if pa < 0.0 else max_single_loss
                eq_after = eq_before
                if (not streak_open) and (cd_utc < win_cut):
                    break
            cur_eq = float(ref_eq)
        net_96h_pct = net_96h_abs / max(1.0, win_start_eq if (win_start_eq is not None) else ref_eq)
        cool_hit = (max_single_loss >= float(self.R2_T2_COOL_SINGLE_LOSS_PCT)) or (net_96h_pct <= float(self.R2_T2_COOL_NET_LOSS_PCT))
        cur_dd = max(0.0, ((roll_peak if in_dd_win else cur_eq) - cur_eq) / max(1.0, roll_peak if in_dd_win else cur_eq))
        if not is_bt:
            cur_dd = min(1.0, cur_dd)
        res = {"ref_eq": float(ref_eq), "in_cooldown": bool(self.ENABLE_R2_T2_POST_LOSS_COOLDOWN) and cool_hit, "consec_losses": int(consec_losses), "cur_dd": float(cur_dd)}
        self._t2_hist_memo = (memo_key, res)
        return res
    def _t2_calc_open_same_dir_heat(self, open_trades: list, is_short: bool, current_time: datetime, ref_eq: float) -> float:
        if ref_eq <= 0.0 or not open_trades:
            return 0.0
        heat = 0.0
        for ot in open_trades:
            if (bool(getattr(ot, "is_short", False)) != is_short) or (int(getattr(ot, "nr_of_successful_exits", 0) or 0) > 0):
                continue
            ot_c = self._get_candle_info(str(getattr(ot, "pair", "") or ""), current_time)
            ot_a4 = self._safe_float(ot_c.get("atr_pct_4h", 0.0), 0.0) if ot_c else 0.0
            ot_a4 = ot_a4 if ot_a4 > 1e-4 else max(0.002, (self._safe_float(ot_c.get("atr_pct", 0.012), 0.012) if ot_c else 0.012) * 2.0)
            ot_lev, ot_stk = self._safe_float(getattr(ot, "leverage", 3.0), 3.0), self._safe_float(getattr(ot, "stake_amount", 0.0), 0.0)
            if ot_stk > 0.0 and ot_lev > 0.0:
                heat += (ot_stk * ot_lev * ot_a4) / ref_eq
        return float(heat)
    def _t2_eval_portfolio_risk(self, current_time: datetime, is_short: bool, is_unlimited: bool, is_lowvol: bool,
                                open_trades: list, same_side_unsc_n: int, true_total_tradable: float | None = None) -> Dict[str, Any]:
        if (not is_unlimited) or (not self._t2_any_enabled()):
            return {"active": False, "ref_eq": 0.0, "in_cooldown": False, "consec_losses": 0, "strip_c4_boost": False, "same_unsc_heat": 0.0, "cur_dd": 0.0}
        hst = self._t2_eval_closed_history_state(self._t2_norm_utc(current_time), true_total_tradable)
        h_min_as = float(self.R2_T2_ANTI_STACK_HEAT_MIN)
        same_heat = self._t2_calc_open_same_dir_heat(open_trades, is_short, current_time, hst["ref_eq"]) if (bool(self.ENABLE_R2_T2_UNSCALED_HEAT_CAP) and (not is_lowvol) and (same_side_unsc_n >= 1)) else 0.0
        as_hit = (same_side_unsc_n >= 2) or ((same_side_unsc_n >= 1) and ((h_min_as <= 0.0) or (same_heat >= h_min_as)))
        anti_stk = bool(self.ENABLE_R2_T2_UNSCALED_HEAT_CAP) and as_hit
        return {"active": True, "ref_eq": float(hst["ref_eq"]), "in_cooldown": bool(hst["in_cooldown"]), "consec_losses": int(hst["consec_losses"]), "strip_c4_boost": bool(hst["in_cooldown"]) or anti_stk, "same_unsc_heat": float(same_heat), "cur_dd": float(hst["cur_dd"])}
    def _calc_dynamic_leverage(self, pair: str, current_time: datetime, side: str, entry_tag: str | None = None) -> float:
        """Liquidation-audited causal T-1 asymmetric inverse-volatility leverage engine."""
        is_short = str(side).lower() in ("short", "sell")
        candle = self._get_candle_info(pair, current_time)
        a4_raw = self._safe_float(candle.get("atr_pct_4h", 0.0), 0.0) if candle else 0.0
        if a4_raw <= 1e-4:
            a1_raw = self._safe_float(candle.get("atr_pct", 0.012), 0.012) if candle else 0.012
            a4_raw = max(0.002, a1_raw * 2.0)
        ap1_r = self._safe_float(candle.get("atr_pct", 0.010), 0.010) if candle else 0.010
        am6_r = self._safe_float(candle.get("atr_pct_med672", 0.010), 0.010) if candle else 0.010
        ap_ratio = ap1_r / max(am6_r, 1e-5)
        er24_r = self._safe_float(candle.get("er_24", 0.25), 0.25) if candle else 0.25
        rv_r = self._safe_float(candle.get("rel_vol_672", 1.5), 1.5) if candle else 1.5
        atrp672_r = self._safe_float(candle.get("atr_pct_pctile_672", 0.50), 0.50) if candle else 0.50
        is_b, is_lv, is_hv_orig = self._tier_flags(pair, candle)
        is_hv_t = self._is_hv_decoupled_v31(pair, candle)
        tag_s = str(entry_tag or "")
        is_bb_pb = "bb_pullback" in tag_s
        is_lp_only = ("pullback" in tag_s) and (not is_bb_pb)
        k_cush = float(self.KNOB_V31_LIQ_CUSH_MIN)
        liq_raw = 1.0 / (k_cush * a4_raw + 0.005)
        liq_floor = 1.0 if a4_raw >= 0.110 else 1.5
        liq_max = max(liq_floor, math.floor(liq_raw * 2.0) / 2.0)
        v_lo = float(self.KNOB_V31_VALLEY_LO)
        v_hi = float(self.KNOB_V31_VALLEY_HI)
        in_valley = (v_lo <= a4_raw < v_hi)
        is_ulv_bench = is_b or is_lv or (a4_raw < 0.0065)
        use_lvc = bool(self.ENABLE_R2_T1_LEV_VOL_CAP)
        if is_ulv_bench:
            raw_lev = 4.0
        elif is_hv_orig or is_hv_t:
            raw_lev = 3.0
        elif tag_s == "long_vshape_washout":
            raw_lev = 3.0
        elif ("range_sweep" in tag_s) or (tag_s in ("short_impulse_retest", "long_impulse_retest")):
            imp_lim = 0.0250 if (("range_sweep" not in tag_s) and use_lvc) else 0.0360
            raw_lev = 4.0 if a4_raw < imp_lim else 3.0
        elif ("breakdown" in tag_s) or (tag_s == "long_breakout_expansion"):
            bd_lim = 0.0320 if (tag_s == "long_breakout_expansion" or not use_lvc) else 0.0270
            raw_lev = 4.0 if a4_raw < bd_lim else 3.0
        elif is_short:
            if tag_s == "short_crowded_fade_alpha":
                raw_lev = 3.0
            elif use_lvc:
                raw_lev = 3.5 if ("bb_fade" in tag_s and a4_raw < 0.0190) else 3.0
            else:
                raw_lev = 3.5 if (a4_raw < (0.0260 if "bb_fade" in tag_s else 0.0240)) else 3.0
        elif is_bb_pb:
            raw_lev = 4.0 if a4_raw < 0.0240 else (3.5 if a4_raw < 0.0260 else 3.0)
        elif is_lp_only and (ap_ratio < 0.62 or er24_r < 0.11):
            raw_lev = 3.0
        elif is_lp_only:
            raw_lev = 4.0 if a4_raw < 0.0220 else (3.5 if a4_raw < 0.0260 else 3.0)
        else:
            raw_lev = 4.0 if a4_raw < 0.0190 else (3.5 if a4_raw < 0.0260 else 3.0)
        # U-shaped Vol-Smile: trim noisy mid-high chop valley [2.6%, 4.0%) to 2.5x
        if (not is_b) and (not is_lv):
            if tag_s == "long_4h_swing_rider":
                raw_lev = min(raw_lev, float(self.KNOB_V31_SWING_LEV_CAP))
            elif self.ENABLE_T2_SHORT_SWING and tag_s == "short_4h_swing_rider":
                raw_lev = min(raw_lev, 3.0 if (a4_raw < 0.026) else float(self.KNOB_V31_SWING_LEV_CAP))
            elif tag_s == "short_crowded_fade_alpha" and a4_raw >= 0.0220:
                raw_lev = min(raw_lev, 2.5)
            if in_valley:
                lp_clean_v = (tag_s == "long_pullback_alpha") and (not is_hv_orig) and (not is_hv_t) and (er24_r >= 0.20) and (ap_ratio >= 0.65)
                if tag_s in ("short_atr_fade_alpha", "short_bb_fade", "long_bb_pullback", "short_breakdown_alpha"):
                    raw_lev = min(raw_lev, 2.5)
                elif (tag_s == "long_pullback_alpha") and (not lp_clean_v):
                    raw_lev = min(raw_lev, 2.5)
        if self.ENABLE_T2_ANTI_SQUEEZE_SHIELD and self.ENABLE_T2_ANTI_SQUEEZE_LEV and is_short and (not is_b) and (not is_lv) and candle:
            if raw_lev >= 4.0 and (a4_raw >= 0.026) and bool(candle.get("adx_rising_4h", False)):
                raw_lev = min(raw_lev, 3.0)
        if (not is_b) and (not is_lv) and raw_lev > 3.0:
            try:
                ot_all = Trade.get_open_trades() or []
                opp_unsc = sum(1 for t in ot_all if (bool(getattr(t, "is_short", False)) != is_short) and int(getattr(t, "nr_of_successful_exits", 0) or 0) == 0)
                if opp_unsc >= 2:
                    raw_lev = 3.0
            except Exception as lev_err:
                logger.warning(f"Open-trade query failed in _calc_dynamic_leverage for {pair}: {lev_err}")
        if self.ENABLE_T3_DERIV_RISK_SCALING and (not is_b) and (not is_lv):
            _, _, is_deriv_crowded = self._eval_t3_deriv_risk(is_short, is_lv, candle)
            if is_deriv_crowded and (a4_raw >= float(self.T3_C4_LEV_ATR_MIN)):
                raw_lev = min(raw_lev, float(self.T3_C4_CROWD_LEV_CAP))
        return float(max(liq_floor, min(raw_lev, liq_max)))
    def leverage(self, pair: str, current_time: datetime, current_rate: float,
                 proposed_leverage: float, max_leverage: float, entry_tag: str,
                 side: str, **kwargs) -> float:
        lev = self._calc_dynamic_leverage(pair, current_time, side, entry_tag)
        if self.ENABLE_V34_T2_LOW_EQ_LEV_CAP and isinstance(self.config, dict) and self.config.get("stake_amount") != "unlimited":
            cfg_s_l = self._parse_fixed_stake(self.config.get("stake_amount", 250.0), 250.0)
            if self._is_backtest_mode() or bool(self.config.get("dry_run", False)):
                cb_l = self._t2_get_closed_before(self._t2_norm_utc(current_time))
                tr_l = sum(self._safe_float(getattr(t, "close_profit_abs", 0.0), 0.0) for _, t in cb_l)
                ref_eq_l = self._t2_resolve_ref_equity(cb_l, tr_l)
            else:
                ref_eq_l = self._safe_float(getattr(self, "_last_known_wallet", 0.0), 0.0)
            if 0.0 < ref_eq_l < (float(self.V34_T2_LEV_CAP_MULT) * cfg_s_l):
                lev = min(lev, float(self.V34_T2_LEV_CAP_MAX))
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
        cs_er_t1 = float(candle.get("cs_er12_mean", 0.30)) if candle else 0.30
        cs_mrk_t1 = float(candle.get("cs_mom_rank", 3.5)) if candle else 3.5
        cs_mpct_t1 = float(candle.get("cs_mom_pct", 0.50)) if candle else 0.50
        cs_act_t1 = float(candle.get("cs_active_n", 7.0)) if candle else 7.0
        atrp672_t1 = float(candle.get("atr_pct_pctile_672", 0.50)) if candle else 0.50
        adx_4h = float(candle.get("adx_4h", 25.0)) if candle else 25.0
        er_24_t1 = float(candle.get("er_24", 0.30)) if candle else 0.30
        adx_rising_t1 = bool(candle.get("adx_rising_4h", False)) if candle else False
        btc_strong_bull_4h = bool(candle.get("btc_strong_bull_4h", True)) if candle else True
        rv_t1 = float(candle.get("rel_vol_672", 1.5)) if candle else 1.5
        a4_t1 = self._safe_float(candle.get("atr_pct_4h", 0.0), 0.0) if candle else 0.0
        if a4_t1 <= 1e-4:
            a4_t1 = max(0.002, float(candle.get("atr_pct", 0.012) or 0.012) * 2.0) if candle else 0.024
        is_hv_v31 = self._is_hv_decoupled_v31(pair, candle)
        eff_lev = float(leverage) if (leverage is not None and float(leverage) > 0.0) else self._calc_dynamic_leverage(pair, current_time, side, entry_tag)
        ap1_sz = float(candle.get("atr_pct", 0.010) or 0.010) if candle else 0.010
        am6_sz = float(candle.get("atr_pct_med672", 0.010) or 0.010) if candle else 0.010
        ap_ratio_t1 = ap1_sz / max(am6_sz, 1e-5)
        # 1. Pair capital-velocity Kelly weights
        if is_hv_sz:
            pair_mult = 1.08
        elif is_bench_sz:
            btc_rsi_t1 = float(candle.get("rsi", 50.0)) if candle else 50.0
            btc_sk_t1 = float(candle.get("slowk", 50.0)) if candle else 50.0
            btc_ok_t1 = (not is_short) and (btc_rsi_t1 >= 49.0) and (btc_sk_t1 >= 24.0) and (adx_4h >= 23.0)
            pair_mult = 1.48 if btc_ok_t1 else (0.98 if (not is_short) else 0.90)
        elif is_lowvol_sz:
            pair_mult = 1.18 if (a4_t1 >= 0.0065) else 0.92
        elif rv_t1 >= 1.55:
            pair_mult = 1.32
        else:
            pair_mult = 1.28 if (not is_short) else 1.22
        # 2. Engine Fractional-Kelly Conviction Weights
        if tag == "range_sweep_alpha" and is_short:
            engine_mult = 1.38
        elif tag == "range_sweep_alpha":
            engine_mult = 1.46
        elif tag == "short_crowded_fade_alpha":
            engine_mult = 1.72
        elif "bb_fade" in tag:
            engine_mult = 1.56
        elif "fade" in tag:
            bc672_t1 = float(candle.get("btc_corr_672", 0.80)) if candle else 0.80
            if rv_t1 < 1.50 and bc672_t1 >= 0.78 and is_core6:
                engine_mult = 0.65
            elif rv_t1 >= 1.65 and cs_er_t1 < 0.45:
                engine_mult = 1.28
            else:
                engine_mult = 1.12
        elif tag == "long_breakout_expansion":
            engine_mult = 1.64 if cs_er_t1 >= 0.24 else 1.46
        elif "breakdown" in tag:
            engine_mult = 0.94 if (fr_raw <= 0.00010 and cs_er_t1 < 0.42) else 0.82
        elif "bb_pullback" in tag:
            engine_mult = 1.58
        elif tag == "long_impulse_retest":
            engine_mult = 1.48
        elif tag == "short_impulse_retest":
            engine_mult = 1.56
        elif tag == "long_4h_swing_rider":
            engine_mult = 1.24 if cs_er_t1 >= 0.28 else 1.16
        elif tag == "long_vshape_washout":
            engine_mult = 1.20
        elif self.ENABLE_T2_SHORT_SWING and tag == "short_4h_swing_rider":
            engine_mult = 1.20 if cs_er_t1 >= 0.28 else 1.14
        elif "calm_trend" in tag:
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
        if is_core6 and (not is_short) and er_24_t1 >= 0.32 and adx_rising_t1:
            vol_mult *= 1.12
        macro_mult = 1.00
        if candle:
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
        if candle and is_core6:
            if not is_short:
                if (not is_hv_sz) and cs_er_t1 < 0.16:
                    cs_conv_mult, cs_cap_mult = 0.72, 0.70
                elif (not is_hv_sz) and (cs_act_t1 >= 5.0) and (cs_mpct_t1 >= 0.75):
                    cs_conv_mult, cs_cap_mult = 0.68, 0.68
                elif (cs_bull4_t1 < 0.57 and cs_mpct_t1 <= 0.36) or (cs_bull4_t1 >= 0.57 and cs_bear_t1 >= 0.43 and cs_mpct_t1 <= 0.52):
                    cs_conv_mult, cs_cap_mult = 1.24, 1.10
                elif cs_mpct_t1 <= 0.36 and cs_bull_t1 < 0.85:
                    cs_conv_mult, cs_cap_mult = 1.14, 1.05
            else:
                if "bb_fade" in tag or "crowded" in tag:
                    cs_conv_mult, cs_cap_mult = 1.20, 1.08
                elif cs_bear4_t1 >= 0.57 and cs_bull_t1 < 0.57:
                    cs_conv_mult, cs_cap_mult = 1.16, 1.06
                if cs_mpct_t1 <= 0.20:
                    cs_conv_mult *= 0.78
                    cs_cap_mult *= 0.84
                elif cs_act_t1 >= 5.0 and cs_mpct_t1 >= 0.75:
                    cs_conv_mult *= 1.08
            if 0.24 <= cs_er_t1 <= 0.38:
                cs_conv_mult *= 1.08
                if not is_short:
                    cs_cap_mult *= 1.05
        vol_mult_eff = vol_mult * cs_conv_mult
        kelly_knob = float(self.KNOB_KELLY_SCALE)
        cap_knob = float(np.clip(kelly_knob, 0.85, 1.10)) * cs_cap_mult * vol_cap_mult * 1.24
        try:
            open_trades = Trade.get_open_trades() or []
            unscaled_open = [t for t in open_trades if int(getattr(t, "nr_of_successful_exits", 0) or 0) == 0]
            same_side_trades = [t for t in open_trades if bool(getattr(t, "is_short", False)) == is_short]
            unscaled_same_side = [t for t in same_side_trades if int(getattr(t, "nr_of_successful_exits", 0) or 0) == 0]
            if not is_lowvol_sz:
                eff_unscaled_same_side = [t for t in unscaled_same_side if not self._is_lv_trade(t, current_time)]
                same_side_open = len(eff_unscaled_same_side)
                unscaled_same_side_tied = sum(float(getattr(t, "stake_amount", 0.0) or 0.0) * (0.35 if self._is_lv_trade(t, current_time) else 1.0) for t in unscaled_same_side)
            else:
                eff_unscaled_same_side = unscaled_same_side
                same_side_open = len(unscaled_same_side)
                unscaled_same_side_tied = sum(float(getattr(t, "stake_amount", 0.0) or 0.0) for t in unscaled_same_side)
            opp_side_open = len(unscaled_open) - len(unscaled_same_side)
            tied_up = sum(float(getattr(t, "stake_amount", 0.0) or 0.0) for t in open_trades)
            unscaled_tied_up = sum(float(getattr(t, "stake_amount", 0.0) or 0.0) for t in unscaled_open)
            underisked_short_tied = 0.0
            if is_short:
                underisked_short_tied = sum(float(getattr(t, "stake_amount", 0.0) or 0.0) for t in unscaled_same_side if ("BTC" not in str(getattr(t, "pair", "") or "")) and not self._is_trade_derisked_t1(t, current_time, 0.010))
            alt_lp_tied = sum(float(getattr(t, "stake_amount", 0.0) or 0.0) for t in unscaled_same_side if self._is_non_hype_alt_lp(str(getattr(t, "pair", "") or ""), str(getattr(t, "enter_tag", "") or ""), bool(getattr(t, "is_short", False)), current_time))
            if is_unlimited:
                tbr = float(np.clip(self._safe_float(self.config.get("tradable_balance_ratio", 0.95), 0.95), 0.50, 1.00))
                raw_mo = self.config.get("max_open_trades", self.max_open_trades) if isinstance(self.config, dict) else self.max_open_trades
                eff_mo = float(raw_mo) if (isinstance(raw_mo, (int, float)) and not isinstance(raw_mo, bool) and math.isfinite(float(raw_mo)) and raw_mo > 0) else float(self.max_open_trades)
                est_avail = (tied_up + float(max_stake)) if (max_stake is not None and float(max_stake) > 0.0) else tied_up
                est_prop = (float(proposed_stake) * eff_mo) if (proposed_stake is not None and float(proposed_stake) > 0.0) else 0.0
                true_total_tradable = max(est_avail, est_prop)
                self._last_known_wallet = max(tied_up / tbr, true_total_tradable / tbr)
                slot_1x = true_total_tradable / n_slots
                min_inst_stake = max(5.6, 0.22 * slot_1x, 0.036 * true_total_tradable)
                s01_boost = float(self.KNOB_SLOT01_BOOST) if (same_side_open <= 1) else 1.00
                opp_conflict_cap = 0.74 if (is_core6 and opp_side_open >= 2) else 1.00
                cap_knob = cap_knob * opp_conflict_cap
                total_unscaled_open = len(unscaled_open)
                clean_idle_reg = (not in_vol_hangover) and (not is_hv_v31) and (macro_mult >= 0.85)
                reg_stk_m, reg_cap_m = self._calc_regime_quality_mult(is_short, is_core6, is_lowvol_sz, tag, s168_t1, adx_4h, ap_ratio_t1)
                heat_taper, _ = self._eval_same_side_heat_taper(eff_unscaled_same_side, current_time, opp_side_open, tag, is_short)
                if clean_idle_reg and total_unscaled_open == 0:
                    hi_s_tag = tag in ("short_crowded_fade_alpha", "short_impulse_retest", "short_bb_fade")
                    idle_stk = (1.44 if hi_s_tag else 1.26) if is_short else float(self.KNOB_V31_IDLE_BOOST)
                    idle_cap = (1.34 if hi_s_tag else 1.18) if is_short else 1.38
                    idle_not_b = (1.22 if hi_s_tag else 1.10) if is_short else 1.20
                elif clean_idle_reg and total_unscaled_open == 1 and same_side_open == 0:
                    idle_stk = 1.28
                    idle_cap = 1.20
                    idle_not_b = 1.14
                else:
                    idle_stk = 1.00
                    idle_cap = 1.00
                    idle_not_b = 1.00
                if is_short:
                    co_table_s = (1.16 * s01_boost, 0.90 * s01_boost, 0.64, 0.48, 0.40)
                    slot_base = true_total_tradable / 1.18
                    co_mult = co_table_s[min(same_side_open, 4)]
                    if opp_side_open >= 2:
                        co_mult *= 0.68
                    raw_mult = float(np.clip(pair_mult * engine_mult * vol_mult_eff * macro_mult * co_mult * kelly_knob, 0.24, 2.30))
                    stake = slot_base * raw_mult
                    if not is_core6:
                        if is_bench_sz:
                            single_cap = (0.215 * vol_cap_mult) * true_total_tradable
                        else:
                            single_cap = (0.245 if a4_t1 >= 0.0065 else 0.175) * true_total_tradable
                    elif tag == "short_crowded_fade_alpha":
                        single_cap = 0.480 * cap_knob * true_total_tradable
                    elif self.ENABLE_T2_SHORT_SWING and tag == "short_4h_swing_rider":
                        sw_solo = float(self.R2_T3_SWING_SOLO_CAP) if self.ENABLE_R2_T3_SWING_UPGRADE else 0.165
                        sw_s_cap = (0.165 * float(self.KNOB_V31_SWING_STACK_MULT)) if same_side_open >= 1 else sw_solo
                        single_cap = sw_s_cap * true_total_tradable
                    elif tag == "range_sweep_alpha":
                        single_cap = 0.340 * cap_knob * true_total_tradable
                    elif tag == "short_impulse_retest":
                        single_cap = 0.460 * cap_knob * true_total_tradable
                    elif "bb_fade" in tag:
                        single_cap = float(self.KNOB_V31_SBB_COMP_CAP) * cap_knob * true_total_tradable
                    elif "fade" in tag and rv_t1 >= 1.50:
                        single_cap = 0.280 * cap_knob * true_total_tradable
                    elif "breakdown" in tag:
                        single_cap = 0.236 * cap_knob * true_total_tradable
                    else:
                        single_cap = 0.240 * cap_knob * true_total_tradable
                    side_cap_ratio = 0.86
                else:
                    co_table_l = (1.430 * s01_boost, 1.250 * s01_boost, 0.990, 0.750, 0.580)
                    slot_base = true_total_tradable / 0.86
                    co_mult = co_table_l[min(same_side_open, 4)]
                    if opp_side_open >= 2:
                        co_mult *= 0.66
                    if is_alt_lp and not btc_strong_bull_4h and alt_lp_tied > 0.12 * true_total_tradable:
                        co_mult *= 0.62
                    if is_core6 and same_side_open >= 1 and cs_bull4_t1 >= 0.85:
                        co_mult *= 0.70
                    raw_mult = float(np.clip(pair_mult * engine_mult * vol_mult_eff * macro_mult * co_mult * kelly_knob, 0.24, 2.60))
                    stake = slot_base * raw_mult
                    if not is_core6:
                        btc_hi = is_bench_sz and (float(candle.get("rsi", 50.0)) >= 49.0 if candle else False) and (float(candle.get("slowk", 50.0)) >= 24.0 if candle else False) and (adx_4h >= 23.0)
                        if is_bench_sz:
                            base_nb_l = 0.245 if btc_hi else 0.195
                            if same_side_open >= 2:
                                base_nb_l *= 0.62
                            single_cap = (base_nb_l * vol_cap_mult) * true_total_tradable
                        else:
                            single_cap = (0.245 if a4_t1 >= 0.0065 else 0.185) * true_total_tradable
                    elif is_hv_sz:
                        hv_cap_u = 0.170 if tag in ("long_4h_swing_rider", "long_vshape_washout") else float(self.KNOB_V31_HV_CAP)
                        single_cap = (hv_cap_u * min(1.0, vol_cap_mult)) * true_total_tradable
                    elif tag == "long_4h_swing_rider":
                        sw_cap_v = float(self.KNOB_V31_SWING_CAP)
                        if same_side_open >= 1:
                            sw_cap_v = sw_cap_v * float(self.KNOB_V31_SWING_STACK_MULT)
                        single_cap = sw_cap_v * true_total_tradable
                    elif tag == "long_vshape_washout":
                        single_cap = 0.175 * true_total_tradable
                    elif tag == "range_sweep_alpha":
                        single_cap = 0.450 * cap_knob * true_total_tradable
                    elif "bb_pullback" in tag:
                        single_cap = 0.375 * cap_knob * true_total_tradable
                    elif "calm_trend" in tag:
                        single_cap = 0.185 * cap_knob * true_total_tradable
                    elif tag in ("long_impulse_retest", "long_breakout_expansion"):
                        single_cap = 0.480 * cap_knob * true_total_tradable
                    elif is_alt_lp and not btc_strong_bull_4h:
                        single_cap = 0.238 * cap_knob * true_total_tradable
                    elif er_24_t1 < 0.12:
                        single_cap = 0.258 * cap_knob * true_total_tradable
                    elif rv_t1 >= 1.55 or rv_t1 < 1.10:
                        single_cap = 0.460 * cap_knob * true_total_tradable
                    else:
                        single_cap = 0.450 * cap_knob * true_total_tradable
                    side_cap_ratio = 0.890 if cs_bull4_t1 >= 0.85 else 0.950
                d_stk_m, d_cap_m, is_d_crowd = self._eval_t3_deriv_risk(is_short, is_lowvol_sz, candle)
                t2_rst = self._t2_eval_portfolio_risk(current_time, is_short, True, is_lowvol_sz, open_trades, same_side_open, true_total_tradable)
                if t2_rst["strip_c4_boost"]:
                    d_stk_m, d_cap_m = min(d_stk_m, 1.0), min(d_cap_m, 1.0)
                cl_n_i, c_dd_i = int(t2_rst["consec_losses"]), float(t2_rst["cur_dd"])
                hv_idl_ok = (not is_hv_sz) or (bool(self.R2_T2_IDLE_ALLOW_HV_CL0) and (cl_n_i == 0) and (c_dd_i < 0.005))
                idl_safe = clean_idle_reg and hv_idl_ok and (not t2_rst["in_cooldown"]) and (c_dd_i < 0.040) and (not (cl_n_i >= 2 and c_dd_i >= float(self.R2_T2_SOLO_SKIP_CL2_DD)))
                if idl_safe and (total_unscaled_open == 0) and (float(self.R2_T2_IDLE_CAP_ADD) > 0.0):
                    idle_cap += float(self.R2_T2_IDLE_CAP_ADD)
                    idle_not_b += float(self.R2_T2_IDLE_CAP_ADD)
                elif idl_safe and (total_unscaled_open == 1) and (same_side_open == 0) and (float(self.R2_T2_IDLE1_CAP_ADD) > 0.0):
                    idle_cap += float(self.R2_T2_IDLE1_CAP_ADD)
                    idle_not_b += float(self.R2_T2_IDLE1_CAP_ADD)
                solo_stk_m, solo_cap_m = 1.0, 1.0
                in_dd_cd = bool(t2_rst["in_cooldown"]) and (float(self.R2_T2_DD_CD_MIN) > 0.0) and (float(t2_rst["cur_dd"]) >= float(self.R2_T2_DD_CD_MIN))
                if (same_side_open == 0) and (not in_vol_hangover) and (not in_dd_cd):
                    s_t2, s_t2_c = 1.0, 1.0
                    if bool(self.ENABLE_R2_T2_SOLO_BUDGET_REALLOC):
                        cl_n, c_dd = int(t2_rst["consec_losses"]), float(t2_rst["cur_dd"])
                        cl2_skip = (float(self.R2_T2_SOLO_SKIP_CL2_DD) > 0.0) and (cl_n >= 2) and (c_dd >= float(self.R2_T2_SOLO_SKIP_CL2_DD))
                        cd_dd_sh = is_short and (not is_lowvol_sz) and (not is_bench_sz) and (c_dd >= float(self.R3_F2_SHORT_CD_DD_MIN))
                        cd_dd_hit = bool(self.R2_T2_COOLDOWN_STRIP_SOLO) or cd_dd_sh or ((cl_n >= 1) and (c_dd >= 0.0150))
                        cd_skip = cd_dd_hit and bool(t2_rst["in_cooldown"])
                        if (not cl2_skip) and (not cd_skip):
                            s_t2, s_t2_c = float(self.R2_T2_SOLO_REALLOC_MULT), float(self.R2_T2_SOLO_CAP_MULT)
                    s_t3, s_t3_c = self._eval_t3_cs_basis_mult(is_short, is_lowvol_sz, candle, same_side_open=0, is_deriv_crowded=is_d_crowd)
                    if t2_rst["in_cooldown"]:
                        s_t3, s_t3_c = 1.0, 1.0
                    solo_stk_m = min(float(self.R2_UNIFIED_SOLO_MAX_MULT), s_t2 * s_t3)
                    solo_cap_m = min(float(self.R2_UNIFIED_SOLO_CAP_MAX), s_t2_c * s_t3_c)
                cap_ceil = float(self.R2_UNIFIED_SHORT_CAP_MAX) if is_short else float(self.R2_UNIFIED_LONG_CAP_MAX)
                comb_cap_m = min(cap_ceil, d_cap_m * solo_cap_m) if (d_cap_m >= 1.0) else (d_cap_m * solo_cap_m)
                d_hc_raw = float(np.clip(d_cap_m, 0.78, 1.18))
                d_hc_m = min(cap_ceil, d_hc_raw * solo_cap_m) if (d_cap_m >= 1.0) else (d_hc_raw * solo_cap_m)
                dd_cd_m = float(self.R2_T2_DD_CD_MULT) if in_dd_cd else 1.0
                cd_stk_on = bool(t2_rst["in_cooldown"]) and (same_side_open >= 1) and (float(t2_rst["cur_dd"]) >= 0.0150)
                cd_stk_m = float(self.R2_T2_CD_STACK_MULT) if cd_stk_on else 1.0
                eff_risk_m = heat_taper * dd_cd_m * cd_stk_m
                stake = stake * idle_stk * reg_stk_m * eff_risk_m * d_stk_m * solo_stk_m
                single_cap = single_cap * idle_cap * reg_cap_m * eff_risk_m * comb_cap_m
                not_ratio = self._calc_notional_cap_ratio(is_short, is_bench_sz, is_lowvol_sz, is_hv_sz, is_hv_v31, tag, a4_t1)
                not_cap = (not_ratio * idle_not_b * reg_cap_m * eff_risk_m * comb_cap_m / max(eff_lev, 1.0)) * true_total_tradable
                hc_ceil = float(self.R2_T2_SHORT_HARD_CEIL) if is_short else float(self.R2_T2_LONG_HARD_CEIL)
                hard_lim = min(hc_ceil, (float(self.KNOB_V31_SHORT_HARD_CAP) if is_short else float(self.KNOB_V31_LONG_HARD_CAP)) * d_hc_m) * min(1.0, eff_risk_m) * true_total_tradable
                single_cap = min(single_cap, not_cap, hard_lim)
                if is_core6 and (not is_short) and ("pullback" in tag) and ("bb_pullback" not in tag):
                    single_cap = min(single_cap, min(hc_ceil, (float(self.KNOB_V31_LP_HARD_CAP) + float(self.R2_T2_LP_CAP_ADD)) * d_hc_m) * min(1.0, eff_risk_m) * true_total_tradable)
                if is_core6 and is_short and (("bb_fade" in tag) or ("atr_fade" in tag)):
                    single_cap = min(single_cap, min(hc_ceil, 0.355 * d_hc_m) * min(1.0, eff_risk_m) * true_total_tradable)
                if is_core6 and is_short and ("crowded" in tag):
                    single_cap = min(single_cap, 0.300 * min(1.0, eff_risk_m) * true_total_tradable)
                if is_hv_sz:
                    hv_cap_fin = 0.170 if tag in ("long_4h_swing_rider", "long_vshape_washout") else float(self.KNOB_V31_HV_CAP)
                    single_cap = min(single_cap, hv_cap_fin * d_hc_m * min(1.0, vol_cap_mult) * min(1.0, reg_cap_m) * eff_risk_m * true_total_tradable)
                elif is_hv_v31:
                    single_cap = min(single_cap, float(self.KNOB_V31_HV_TRANS_CAP) * d_hc_m * min(1.0, vol_cap_mult) * min(1.0, reg_cap_m) * eff_risk_m * true_total_tradable)
                if (not is_hv_sz) and is_core6 and (not is_short) and (same_side_open >= 2) and atr_pct_t1 >= 0.0115:
                    single_cap = min(single_cap, 0.185 * true_total_tradable)
                if len(unscaled_open) >= self.ACTIVE_RISK_SLOTS:
                    single_cap = min(single_cap, 0.185 * cap_knob * true_total_tradable)
                elif len(open_trades) >= self.ACTIVE_RISK_SLOTS:
                    single_cap = min(single_cap, 0.23 * cap_knob * true_total_tradable)
                if is_short and (not is_lowvol_sz) and (float(self.R2_T2_SHORT_MAX_NOTIONAL) > 0.0):
                    sh_n_cap = (float(self.R2_T2_SHORT_MAX_NOTIONAL) * true_total_tradable) / max(eff_lev, 1.0)
                    single_cap = min(single_cap, sh_n_cap)
                if is_short and (not is_lowvol_sz) and (float(self.R2_T2_SHORT_MAX_HEAT) > 0.0) and (t2_rst["ref_eq"] > 0.0):
                    sh_h_lim = float(self.R2_T2_SHORT_MAX_HEAT)
                    if (eff_lev >= 3.5) and (eff_lev * a4_t1 >= float(self.R2_T2_SHORT_HILEV_SIG_MIN)) and (float(self.R2_T2_SHORT_HILEV_MAX_HEAT) > 0.0):
                        sh_h_lim = min(sh_h_lim, float(self.R2_T2_SHORT_HILEV_MAX_HEAT))
                    sh_h_cap = (sh_h_lim * float(t2_rst["ref_eq"])) / max(eff_lev * a4_t1, 1e-6)
                    single_cap = min(single_cap, sh_h_cap)
                elif (not is_short) and (not is_lowvol_sz) and (solo_stk_m > 1.0) and (float(self.R2_T2_SOLO_MAX_HEAT) > 0.0) and (t2_rst["ref_eq"] > 0.0):
                    lg_h_cap = (float(self.R2_T2_SOLO_MAX_HEAT) * float(t2_rst["ref_eq"])) / max(eff_lev * a4_t1, 1e-6)
                    if single_cap > lg_h_cap:
                        single_cap = max(single_cap / max(solo_cap_m, 1.0), lg_h_cap)
                stake = max(min_inst_stake, min(stake, single_cap))
                if bool(self.ENABLE_R2_T2_UNSCALED_HEAT_CAP) and (same_side_open >= 2) and (not is_lowvol_sz) and (t2_rst["ref_eq"] > 0.0):
                    ref_eq_h, ex_heat = float(t2_rst["ref_eq"]), float(t2_rst["same_unsc_heat"])
                    if (ex_heat + (stake * eff_lev * a4_t1) / ref_eq_h) > float(self.R2_T2_H3_MAX_HEAT):
                        heat_stk_cap = (max(0.0, float(self.R2_T2_H3_MAX_HEAT) - ex_heat) * ref_eq_h) / max(eff_lev * a4_t1, 1e-6)
                        if heat_stk_cap < min_inst_stake:
                            return 0.0
                        stake = min(stake, heat_stk_cap)
                total_heat_budget = 0.990 * true_total_tradable - unscaled_tied_up
                side_heat_budget = side_cap_ratio * true_total_tradable - unscaled_same_side_tied
                avail_cap = float(max_stake) if (max_stake is not None and max_stake > 0.0) else stake
                eff_budget = min(total_heat_budget, side_heat_budget, avail_cap)
                if is_short and is_core6 and underisked_short_tied > 0.0:
                    eff_budget = min(eff_budget, 0.43 * cap_knob * true_total_tradable - underisked_short_tied)
                if is_alt_lp and not btc_strong_bull_4h:
                    eff_budget = min(eff_budget, 0.38 * true_total_tradable - alt_lp_tied)
                if is_bench_sz and true_total_tradable <= 350.0:
                    est_btc_min = self._estimate_pair_min_stake(pair, current_rate, eff_lev)
                    if est_btc_min is not None and est_btc_min > stake and est_btc_min <= min(eff_budget, 0.300 * true_total_tradable):
                        stake = float(est_btc_min)
                if eff_budget < min_inst_stake:
                    return 0.0
                stake = min(stake, eff_budget)
                if self._last_known_wallet > 0.0 and stake < 0.056 * self._last_known_wallet:
                    return 0.0
            else:
                # Pure non-compounding fixed-stake mode: strictly scaled around proposed_stake
                min_fixed_stake = max(float(min_stake or 5.5), 0.28 * proposed_stake)
                co_fixed = (1.00, 0.74, 0.52, 0.40)[min(same_side_open, 3)]
                total_unscaled_open = len(unscaled_open)
                clean_idle_f = (not in_vol_hangover) and (not is_hv_v31) and (macro_mult >= 0.80)
                if is_bench_sz:
                    btc_hi_f = (not is_short) and (float(candle.get("rsi", 50.0)) >= 49.0 if candle else False) and (float(candle.get("slowk", 50.0)) >= 24.0 if candle else False) and (adx_4h >= 23.0)
                    if "calm_trend" in tag:
                        base_f = 1.02
                    else:
                        base_f = 1.62 if btc_hi_f else (1.05 if (not is_short) else 0.95)
                elif is_lowvol_sz:
                    base_f = 1.45 if a4_t1 >= 0.0065 else 0.95
                elif is_hv_sz:
                    base_f = 1.08
                elif "calm_trend" in tag:
                    base_f = 1.02
                elif tag == "range_sweep_alpha":
                    base_f = 1.48
                elif tag in ("long_breakout_expansion", "short_crowded_fade_alpha", "long_impulse_retest"):
                    base_f = 1.48
                elif tag == "short_bb_fade":
                    base_f = 1.34
                elif tag == "long_bb_pullback":
                    base_f = 1.45
                elif "fade" in tag and is_short:
                    base_f = 1.26
                elif is_short and "breakdown" in tag:
                    base_f = 0.92
                elif tag == "short_impulse_retest":
                    base_f = 1.50
                elif tag == "long_4h_swing_rider":
                    base_f = 1.18
                elif tag == "long_vshape_washout":
                    base_f = 1.14
                elif self.ENABLE_T2_SHORT_SWING and tag == "short_4h_swing_rider":
                    base_f = 1.42 if (self.ENABLE_R2_T3_SWING_UPGRADE and same_side_open == 0) else 1.24
                elif is_alt_lp:
                    base_f = 1.10
                else:
                    base_f = 1.00
                if is_core6 and (not is_short) and er_24_t1 >= 0.32 and adx_rising_t1:
                    base_f *= 1.08
                scale_fixed = 1.27 * kelly_knob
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
                dd_soft_f = heat_taper_f
                fixed_cap_v = 0.85 if vol_cap_mult < 0.90 else 1.00
                cap_mult_f = 1.65 if is_hv_v31 else (1.72 if is_short else 2.30)
                not_ratio_f = self._calc_notional_cap_ratio(is_short, is_bench_sz, is_lowvol_sz, is_hv_sz, is_hv_v31, tag, a4_t1)
                if is_hv_sz or is_hv_v31:
                    not_ratio_f = max(not_ratio_f, 1.00)
                not_reg_f = min(1.18, idle_not_f * reg_cap_m) if reg_cap_m >= 1.0 else reg_cap_m
                lev_div_f = max(eff_lev, 1.0) if is_lowvol_sz else 3.0
                not_cap_f = (not_ratio_f * not_reg_f * 5.6 * dd_soft_f / lev_div_f) * proposed_stake
                df_stk_m, df_cap_m, is_df_crowd = self._eval_t3_deriv_risk(is_short, is_lowvol_sz, candle)
                csbf_stk_m, csbf_cap_m = self._eval_t3_cs_basis_mult(is_short, is_lowvol_sz, candle, same_side_open=same_side_open, is_deriv_crowded=is_df_crowd)
                df_stk_m = float(np.clip(df_stk_m * csbf_stk_m, 0.72, float(self.R2_T3_CS_STK_CLIP_MAX)))
                df_cap_m = float(np.clip(df_cap_m * csbf_cap_m, 0.74, 1.32))
                single_fixed_cap = min(cap_mult_f * fixed_cap_v * min(1.18, reg_cap_m) * dd_soft_f * df_cap_m * proposed_stake, not_cap_f * df_cap_m)
                raw_f_core = base_f * macro_mult * cs_conv_mult * fixed_cap_v * scale_fixed
                raw_f_mult = raw_f_core * 1.08 * co_fixed * idle_f * reg_stk_m * dd_soft_f * df_stk_m
                target_fixed = min(single_fixed_cap, proposed_stake * max(0.36, raw_f_mult))
                if self.ENABLE_R4_G2_FIX_EQ_TAPER and max_stake is not None and float(max_stake) > 0.0:
                    cfg_d_f = self.config if isinstance(self.config, dict) else {}
                    cfg_stake_f = self._parse_fixed_stake(cfg_d_f.get("stake_amount", proposed_stake), proposed_stake)
                    est_eq_f = tied_up + float(max_stake)
                    if (not self._is_backtest_mode()) and (not bool(cfg_d_f.get("dry_run", False))):
                        tbr_f = float(np.clip(self._safe_float(cfg_d_f.get("tradable_balance_ratio", 0.95), 0.95), 0.50, 1.00))
                        self._last_known_wallet = max(0.0, float(est_eq_f) / tbr_f)
                    eq_thr_f = float(self.R4_FIX_EQ_TAPER_MULT) * cfg_stake_f
                    if 0.0 < est_eq_f < eq_thr_f:
                        target_fixed *= float(np.clip((est_eq_f / eq_thr_f) ** 1.5, float(self.R4_FIX_EQ_TAPER_FLOOR), 1.0))
                total_phys_budget = 3.76 * proposed_stake - tied_up
                if is_short:
                    risk_tot_f = sum(float(getattr(t, "stake_amount", 0.0) or 0.0) * (0.50 if self._is_trade_derisked_t1(t, current_time, 0.015) else 1.0) for t in unscaled_open)
                    risk_side_f = sum(float(getattr(t, "stake_amount", 0.0) or 0.0) * (0.50 if self._is_trade_derisked_t1(t, current_time, 0.015) else 1.0) for t in unscaled_same_side)
                    total_fixed_budget = 4.65 * proposed_stake - risk_tot_f
                    side_fixed_budget = 3.25 * proposed_stake - risk_side_f
                else:
                    total_fixed_budget = 3.85 * proposed_stake - unscaled_tied_up
                    side_fixed_budget = 3.25 * proposed_stake - unscaled_same_side_tied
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
    def custom_entry_price(self, pair: str, trade: Trade | None = None, current_time: datetime | None = None,
            proposed_rate: float = 0.0, entry_tag: str | None = None, side: str = "long", **kwargs) -> float:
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
        raw_prop = self._safe_float(proposed_rate, 0.0)
        raw_close = self._safe_float(candle.get("close", 0.0), 0.0) if candle else 0.0
        close_price = raw_close if raw_close > 0.0 else raw_prop
        proposed_rate = raw_prop if raw_prop > 0.0 else close_price
        if proposed_rate <= 0.0:
            return 0.0
        ema_21 = self._safe_float(candle.get("ema_21", 0.0), 0.0) if candle else 0.0
        if ema_21 <= 0.0:
            ema_21 = proposed_rate
        ema_9 = self._safe_float(candle.get("ema_9", 0.0), 0.0) if candle else 0.0
        if ema_9 <= 0.0:
            ema_9 = ema_21
        atr_val = self._safe_float(candle.get("atr", 0.0), 0.0) if candle else 0.0
        if atr_val <= 0.0:
            atr_val = proposed_rate * 0.015
        is_short = str(side).lower() in ("short", "sell")
        if tag == "pyramid_trend_add":
            target_limit = proposed_rate
        elif "calm_trend" in tag:
            target_limit = max(proposed_rate, close_price * 1.0010) if is_short else min(proposed_rate, close_price * 0.9990)
        elif tag == "long_impulse_retest":
            target_limit = min(proposed_rate, float(ema_21) * 1.0020)
        elif tag == "short_impulse_retest":
            target_limit = max(proposed_rate, float(ema_21) * 0.9980)
        elif tag == "long_4h_swing_rider":
            target_limit = min(proposed_rate, float(ema_9) * 1.0010)
        elif tag == "long_vshape_washout":
            target_limit = min(proposed_rate, float(ema_21) * 1.0020)
        elif self.ENABLE_T2_SHORT_SWING and tag == "short_4h_swing_rider":
            target_limit = max(proposed_rate, float(ema_9) * 0.9990)
        elif "bb_pullback" in tag or (tag == "range_sweep_alpha" and not is_short):
            target_limit = min(proposed_rate, close_price * 0.9990)
        elif "bb_fade" in tag or tag == "short_crowded_fade_alpha" or (tag == "range_sweep_alpha" and is_short):
            target_limit = max(proposed_rate, close_price * 1.0010)
        elif tag == "long_breakout_expansion":
            rv_ep = float(candle.get("rel_vol_672", 1.5)) if candle else 1.5
            retest_d = 0.68 if rv_ep >= 1.55 else 0.45
            target_limit = min(proposed_rate, close_price - retest_d * atr_val)
        elif "breakdown" in tag:
            target_limit = max(proposed_rate, close_price * 1.0010)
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
            ref_px = float(proposed_rate) if tag == "pyramid_trend_add" else close_price
            if not is_short:
                lo_b = 0.9885 * float(proposed_rate)
                hi_b = max(lo_b, min(float(proposed_rate), ref_px) * 0.9990)
                target_limit = float(np.clip(target_limit, lo_b, hi_b))
            else:
                hi_b = 1.0095 * float(proposed_rate)
                lo_b = min(hi_b, max(float(proposed_rate), ref_px) * 1.0010)
                target_limit = float(np.clip(target_limit, lo_b, hi_b))
        target_limit = self._apply_v31_maker_alpha(target_limit, proposed_rate, close_price, candle, tag, is_short)
        return float(target_limit)
    def _apply_v31_maker_alpha(self, base_lim: float, proposed_rate: float, close_price: float, candle: dict | None, tag: str, is_short: bool) -> float:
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
        if is_lv_mr:
            return 1.0
        raw_lev_mr = getattr(trade, "leverage", None)
        lev_mr = float(raw_lev_mr) if isinstance(raw_lev_mr, (int, float)) and raw_lev_mr > 0 else 3.0
        ref_lev_mr = 4.0 if (is_b_mr and not trade.is_short) else 3.0
        return (lev_mr / ref_lev_mr) if lev_mr > ref_lev_mr else 1.0
    def min_roi_reached_entry(self, trade: Trade, trade_dur: int, current_time: datetime) -> tuple[int | None, float | None]:
        candle = self._get_candle_info(trade.pair, current_time)
        if candle is None:
            logger.warning(f"Missing T-1 candle in min_roi_reached_entry for {trade.pair}; deferring ROI exit")
            return None, None
        is_b_mr, is_lv_mr, is_hv_mr = self._tier_flags(trade.pair, candle)
        lm = self._roi_lev_mult(trade, is_b_mr, is_lv_mr)
        if int(getattr(trade, "nr_of_successful_exits", 0) or 0) >= 1:
            if trade_dur >= 4320:
                return 4320, 0.015 * lm
            return 0, 0.450 * lm
        e_tag_mr = str(getattr(trade, "enter_tag", "") or "")
        is_sw_roi = (e_tag_mr in ("long_4h_swing_rider", "long_vshape_washout")) or (self.ENABLE_T2_SHORT_SWING and e_tag_mr == "short_4h_swing_rider")
        if is_sw_roi:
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
        if is_lv_mr:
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
        if (not is_b_mr) and (not is_hv_mr):
            if trade_dur >= 1173:
                c_t1 = float(candle.get("close", 0.0)) if candle else 0.0
                e21 = float(candle.get("ema_21", c_t1)) if candle else c_t1
                er_mr = float(candle.get("er_12", 0.25)) if candle else 0.25
                is_s = bool(trade.is_short)
                e21_ok = (c_t1 < e21) if is_s else (c_t1 > e21)
                aln_v31 = e21_ok and (er_mr >= 0.12)
                d1_aln_mr, _ = self._t4_get_1d_flags(candle, is_s) if self.ENABLE_T4_ATR_STOPS_AND_1D_MACRO else (False, False)
                dbl_aln = self.ENABLE_R2_T4_UNIVERSAL_RUNNER_RR and d1_aln_mr and e21_ok
                if trade_dur >= 3600:
                    return 3600, float(self.T4_D1_ROI_3600_BASE) * lm
                if trade_dur >= 2880:
                    r28 = (0.058 if dbl_aln else 0.048) if d1_aln_mr else float(self.T4_D1_ROI_2880_BASE)
                    return 2880, r28 * lm
                if trade_dur >= 1680:
                    r16 = (0.078 if dbl_aln else 0.062) if (e21_ok or d1_aln_mr) else float(self.T4_D1_ROI_1680_UNALN)
                    return 1680, r16 * lm
                r11 = (0.092 if dbl_aln else 0.068) if (aln_v31 or d1_aln_mr) else float(self.T4_D1_ROI_1173_UNALN)
                return 1173, r11 * lm
            if trade_dur >= 688:
                return 688, 0.092 * lm
            if trade_dur >= 467:
                return 467, 0.155 * lm
            if trade_dur >= 180:
                return 180, 0.180 * lm
            if trade_dur >= 60:
                return 60, 0.526 * lm
            return 0, 2.500 * lm
        if (not is_lv_mr) and trade_dur >= 1173:
            c_b = float(candle.get("close", 0.0)) if candle else 0.0
            e9_b = float(candle.get("ema_9", c_b)) if candle else c_b
            e21_b = float(candle.get("ema_21", c_b)) if candle else c_b
            is_sb = bool(trade.is_short)
            e21_b_ok = (c_b < e21_b) if is_sb else (c_b > e21_b)
            d1_b_aln, _ = self._t4_get_1d_flags(candle, is_sb) if self.ENABLE_T4_ATR_STOPS_AND_1D_MACRO else (False, False)
            if trade_dur >= 3600:
                return 3600, float(self.T4_D1_ROI_3600_BASE) * lm
            if trade_dur >= 2880:
                return 2880, (0.038 if (e21_b_ok or d1_b_aln) else float(self.T4_D1_ROI_2880_BASE)) * lm
            if is_hv_mr:
                hv_tr_ok = (c_b < e9_b and e9_b < e21_b) if is_sb else (c_b > e9_b and e9_b > e21_b)
                if not hv_tr_ok:
                    hv_lev = float(getattr(trade, "leverage", 3.0) or 3.0)
                    _, hv_pk = self._get_causal_peak_profit(trade.pair, trade, current_time, hv_lev, c_b, candle)
                    if (hv_pk * (3.0 / max(hv_lev, 1.0))) < 0.050:
                        return 1173, (0.018 if (e21_b_ok or d1_b_aln) else float(self.T4_D1_ROI_1173_UNALN)) * lm
            return 1173, (0.036 if (e21_b_ok or d1_b_aln) else float(self.T4_D1_ROI_1173_UNALN)) * lm
        k_sup, r_sup = super().min_roi_reached_entry(trade=trade, trade_dur=trade_dur, current_time=current_time)
        if r_sup is not None and lm > 1.0:
            return k_sup, r_sup * lm
        return k_sup, r_sup
    def min_roi_reached(self, trade: Trade, current_profit: float, current_time: datetime) -> bool:
        trade_dur = int(self._hours_since(current_time, trade.open_date_utc) * 60.0)
        _, roi = self.min_roi_reached_entry(trade=trade, trade_dur=trade_dur, current_time=current_time)
        if roi is None:
            return False
        return current_profit >= roi
    def adjust_trade_position(self, trade: Trade, current_time: datetime, current_rate: float, current_profit: float, min_stake: float | None,
            max_stake: float, current_entry_rate: float, current_exit_rate: float, current_entry_profit: float, current_exit_profit: float, **kwargs) -> float | None | tuple[float | None, str | None]:
        if (not self._is_backtest_mode()) and isinstance(self.config, dict) and self.config.get("stake_amount") == "unlimited" and max_stake is not None and math.isfinite(float(max_stake)) and float(max_stake) >= 0.0:
            tbr_aj = float(np.clip(self._safe_float(self.config.get("tradable_balance_ratio", 0.95), 0.95), 0.50, 1.00))
            try:
                ot_aj = Trade.get_open_trades() or []
            except Exception as ot_err:
                logger.warning(f"Failed querying open trades in adjust_trade_position for {trade.pair}: {ot_err}")
                ot_aj = [trade]
            tied_aj = sum(float(getattr(t, "stake_amount", 0.0) or 0.0) for t in ot_aj)
            avail_aj = (tied_aj + float(max_stake)) / tbr_aj
            if avail_aj > 0.0 and avail_aj >= max(tied_aj, float(trade.stake_amount or 0.0)) / tbr_aj:
                self._last_known_wallet, self._wallet_needs_refresh, self._wallet_synced_open_ids = avail_aj, False, {getattr(t, "id", None) or getattr(t, "pair", "") for t in ot_aj}
        if getattr(trade, "has_open_orders", False):
            return None
        trade_duration = self._hours_since(current_time, trade.open_date_utc)
        if trade_duration < 1.0:
            return None
        pair = trade.pair
        is_short = bool(trade.is_short)
        entry_tag = str(getattr(trade, "enter_tag", "") or "")
        candle = self._get_candle_info(pair, current_time)
        is_b_aj, is_lv_aj, _ = self._tier_flags(pair, candle)
        if is_lv_aj or is_b_aj or "range_sweep" in entry_tag or not candle:
            return None
        cur_stake = float(trade.stake_amount or 0.0)
        if cur_stake <= 0.0:
            return None
        n_exits = int(getattr(trade, "nr_of_successful_exits", 0) or 0)
        n_entries = int(getattr(trade, "nr_of_successful_entries", 1) or 1)
        raw_lev_aj = getattr(trade, "leverage", None)
        lev_aj = float(raw_lev_aj) if isinstance(raw_lev_aj, (int, float)) and raw_lev_aj > 0 else 3.0
        roe_scale_aj = (3.0 / lev_aj) if lev_aj > 0.0 else 1.0
        prof_aj = current_profit * roe_scale_aj
        exit_rate_eff = float(current_exit_rate) if (current_exit_rate is not None and current_exit_rate > 0.0) else current_rate
        exit_prof_raw = float(current_exit_profit) if (current_exit_profit is not None) else current_profit
        exit_prof_eff = exit_prof_raw * roe_scale_aj
        sc_plan = self._eval_scaleout_plan(pair=pair, trade=trade, current_time=current_time, current_rate=exit_rate_eff, current_profit=exit_prof_eff, candle=candle, min_stake=min_stake, max_stake=max_stake)
        if sc_plan is not None:
            return sc_plan
        return self._eval_p2_pyramid_add(trade=trade, pair=pair, is_short=is_short, entry_tag=entry_tag, trade_duration=trade_duration, current_profit=prof_aj, candle=candle, min_stake=min_stake, max_stake=max_stake, n_exits=n_exits, n_entries=n_entries)
    def _eval_scaleout_plan(self, pair: str, trade: Trade, current_time: datetime,
            current_rate: float, current_profit: float, candle: Dict[str, Any] | None, min_stake: float | None = None, max_stake: float | None = None, from_custom_exit: bool = False) -> tuple[float, str] | None:
        if not candle or int(getattr(trade, "nr_of_successful_exits", 0) or 0) >= 1:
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
        target_frac = float(self.KNOB_P2_SCALEOUT_FRAC)
        raw_lev = getattr(trade, "leverage", None)
        lev = float(raw_lev) if isinstance(raw_lev, (int, float)) and raw_lev > 0 else 3.0
        if self.ENABLE_R2_SCALEOUT_LIFT_TP1 and not (entry_tag == "long_breakout_expansion" and lev > 3.0):
            current_profit = current_profit - 0.012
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
        elif not is_short and entry_tag == "long_breakout_expansion" and current_profit >= 0.045:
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
        elif (not is_short) and entry_tag == "long_4h_swing_rider" and trade_duration >= 2.0 and current_profit >= 0.046:
            if close_t1 > ema_9 and rsi < 74.0:
                trigger_tag = "partial_swing_long_tp1"
                target_frac = 0.46
        elif (not is_short) and entry_tag == "long_vshape_washout" and trade_duration >= 2.0 and current_profit >= 0.048:
            if close_t1 > ema_21 and rsi < 72.0:
                trigger_tag = "partial_vshape_long_tp1"
                target_frac = 0.48
        elif self.ENABLE_T2_SHORT_SWING and is_short and entry_tag == "short_4h_swing_rider" and trade_duration >= 2.0 and current_profit >= 0.046:
            if close_t1 < ema_9 and rsi > 26.0:
                trigger_tag = "partial_swing_short_tp1"
                target_frac = 0.46
        if trigger_tag is None:
            return None
        min_s = float(min_stake) if (min_stake is not None and min_stake > 0.0) else 2.0
        min_rem_margin = max(2.5, min_s * 1.25)
        is_unlimited = isinstance(self.config, dict) and self.config.get("stake_amount") == "unlimited"
        if is_unlimited:
            tbr = float(np.clip(self._safe_float(self.config.get("tradable_balance_ratio", 0.95), 0.95), 0.50, 1.00))
            try:
                open_trades = Trade.get_open_trades() or []
            except Exception as ot_err:
                logger.warning(f"Failed querying open trades in _eval_scaleout_plan for {pair}: {ot_err}")
                open_trades = [trade]
            tied_up = sum(float(getattr(t, "stake_amount", 0.0) or 0.0) for t in open_trades)
            known_w = float(getattr(self, "_last_known_wallet", 0.0) or 0.0)
            avail_w = ((tied_up + float(max_stake)) / tbr) if (max_stake is not None and float(max_stake) > 0.0) else 0.0
            min_phys_w = max(tied_up, cur_stake) / tbr
            cur_open_ids = {getattr(t, "id", None) or getattr(t, "pair", "") for t in open_trades}
            sync_ids = getattr(self, "_wallet_synced_open_ids", set())
            if (not self._is_backtest_mode()) and from_custom_exit and (known_w <= 0.0 or getattr(self, "_wallet_needs_refresh", False) or (bool(sync_ids) and cur_open_ids != sync_ids)):
                est_wallet = 0.0
            elif (not self._is_backtest_mode()) and avail_w >= min_phys_w:
                est_wallet = avail_w
                self._last_known_wallet, self._wallet_needs_refresh, self._wallet_synced_open_ids = avail_w, False, cur_open_ids
            elif known_w > 0.0:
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
        max_allowed_frac = 1.0 - (inst_rem_floor / cur_stake)
        if max_allowed_frac < 0.48:
            return None
        scaled_target = float(np.clip(target_frac, 0.46, 0.56))
        frac = float(min(scaled_target, max_allowed_frac))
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
    def _eval_p2_pyramid_add(self, trade: Trade, pair: str, is_short: bool, entry_tag: str, trade_duration: float,
            current_profit: float, candle: Dict[str, Any], min_stake: float | None, max_stake: float, n_exits: int, n_entries: int) -> tuple[float, str] | None:
        if (not self.ENABLE_PYRAMID) or n_exits != 0 or n_entries != 1:
            return None
        is_bo_pyr = (entry_tag == "long_breakout_expansion")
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
        pyr_aligned = (close_t1 < ema_9 and ema_9 < ema_21 and 32.0 <= rsi <= 56.0) if is_short else (close_t1 > ema_9 and ema_9 > ema_21 and 44.0 <= rsi <= 68.0)
        if not pyr_aligned:
            return None
        cur_stake = float(trade.stake_amount or 0.0)
        if not math.isfinite(cur_stake) or cur_stake <= 0.0:
            return None
        add_stake = cur_stake * 0.35
        is_unlim = isinstance(self.config, dict) and self.config.get("stake_amount") == "unlimited"
        if is_unlim:
            tbr_p = float(np.clip(self._safe_float(self.config.get("tradable_balance_ratio", 0.95), 0.95), 0.50, 1.00))
            t_w_p = float(self._last_known_wallet or 0.0) * tbr_p
            if t_w_p <= 0.0:
                try:
                    open_p = Trade.get_open_trades() or []
                    tied_p = sum(float(getattr(t, "stake_amount", 0.0) or 0.0) for t in open_p)
                except Exception:
                    tied_p = cur_stake
                avail_p = float(max_stake) if (max_stake is not None and float(max_stake) > 0.0) else 0.0
                t_w_p = max(tied_p + avail_p, cur_stake)
                if t_w_p > 0.0:
                    self._last_known_wallet = t_w_p / tbr_p
            if t_w_p > 0.0:
                p_tag = str(getattr(trade, "enter_tag", "") or "")
                if self._is_hv_decoupled_v31(pair, candle):
                    pyr_lim = 0.265
                elif is_short and ("breakdown" in p_tag):
                    pyr_lim = 0.215
                else:
                    pyr_lim = 0.330 if is_short else 0.560
                add_stake = min(add_stake, max(0.0, pyr_lim * t_w_p - cur_stake))
        else:
            raw_cfg_s = self.config.get("stake_amount", 250.0) if isinstance(self.config, dict) else 250.0
            cfg_s = self._parse_fixed_stake(raw_cfg_s, 250.0)
            add_stake = min(add_stake, max(0.0, 2.25 * cfg_s - cur_stake))
            try:
                open_all = Trade.get_open_trades() or []
                tied_all = sum(float(getattr(t, "stake_amount", 0.0) or 0.0) for t in open_all)
                if self.ENABLE_V34_T2_PYR_EQ_GATE and max_stake is not None and float(max_stake) > 0.0:
                    est_eq_p = tied_all + float(max_stake)
                    if isinstance(self.config, dict) and (not self._is_backtest_mode()) and (not bool(self.config.get("dry_run", False))):
                        tbr_p = float(np.clip(self._safe_float(self.config.get("tradable_balance_ratio", 0.95), 0.95), 0.50, 1.00))
                        self._last_known_wallet = max(0.0, float(est_eq_p) / tbr_p)
                    if 0.0 < est_eq_p < (float(self.V34_T2_PYR_EQ_MULT) * cfg_s):
                        return None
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
    def _t4_get_h1_geo_flags(candle: Dict[str, Any] | None, is_short: bool) -> tuple[bool, bool]:
        if not candle:
            return False, False
        br = float(candle.get("h1_body_ret", 0.0))
        uw = float(candle.get("h1_up_wick", 0.0))
        lw = float(candle.get("h1_lo_wick", 0.0))
        vr = float(candle.get("h1_vol_ratio", 1.0))
        cl = float(candle.get("h1_close_loc", 0.5))
        lh = int(candle.get("h1_micro_lh", 0))
        hl = int(candle.get("h1_micro_hl", 0))
        if not is_short:
            exhaust = (lh == 1) or ((uw >= 0.52) and (vr >= 1.15)) or ((br <= -0.0025) and (cl <= 0.45))
            strong_go = (br > 0.0010) and (cl >= 0.62) and (lh == 0) and (uw < 0.45)
        else:
            exhaust = (hl == 1) or ((lw >= 0.52) and (vr >= 1.15)) or ((br >= 0.0025) and (cl >= 0.55))
            strong_go = (br < -0.0010) and (cl <= 0.38) and (hl == 0) and (lw < 0.45)
        return bool(exhaust), bool(strong_go)
    @staticmethod
    def _t4_get_1d_flags(candle: Dict[str, Any] | None, is_short: bool) -> tuple[bool, bool]:
        if not candle or not bool(candle.get("d1_valid", False)):
            return False, False
        d1_bull = bool(candle.get("d1_bull", False))
        d1_bear = bool(candle.get("d1_bear", False))
        d1_a50 = bool(candle.get("d1_above_ema50", True))
        d1_adx = float(candle.get("d1_adx", 25.0))
        if not is_short:
            return bool(d1_bull and (d1_adx >= 18.0)), bool(not d1_a50)
        return bool(d1_bear and (d1_adx >= 18.0)), bool(d1_a50)
    def _eval_p2_stage2_runner(self, is_short: bool, is_hv_ce: bool, trade_duration: float, current_profit: float, peak_profit: float, peak_rate: float,
            close_t1: float, ema_9: float, ema_21: float, rsi: float, slowk: float, slowd: float, adx_4h: float, current_atr: float,
            candle: Dict[str, Any] | None = None, ch_px: float | None = None) -> str | None:
        px_ch = close_t1 if ch_px is None else float(ch_px)
        runner_floor = 0.0200
        ema9_intact = (close_t1 < ema_9) if is_short else (close_t1 > ema_9)
        if ema9_intact:
            if peak_profit >= 0.210:
                runner_floor = max(runner_floor, peak_profit * 0.68)
            elif peak_profit >= 0.140:
                runner_floor = max(runner_floor, peak_profit * 0.56)
            elif peak_profit >= 0.060:
                runner_floor = max(runner_floor, peak_profit - 0.036)
        else:
            if peak_profit >= 0.180:
                runner_floor = max(runner_floor, peak_profit * 0.72)
            elif peak_profit >= 0.115:
                runner_floor = max(runner_floor, peak_profit * 0.62)
            elif peak_profit >= 0.058:
                runner_floor = max(runner_floor, peak_profit - 0.022)
        e4_on = self.ENABLE_R2_T4_UNIVERSAL_RUNNER_RR
        d1_aln_r = False
        if self.ENABLE_R2_T4_ZERO_15M_1H_GEO and candle:
            h1_ex_r, h1_go_r = self._t4_get_h1_geo_flags(candle, is_short)
            d1_aln_r, _ = self._t4_get_1d_flags(candle, is_short) if self.ENABLE_T4_ATR_STOPS_AND_1D_MACRO else (False, False)
            if e4_on and ema9_intact and (d1_aln_r or h1_go_r) and (not h1_ex_r):
                if peak_profit >= 0.210:
                    runner_floor = max(0.0200, peak_profit * float(self.T4_E4_ALN_FLOOR_HI))
                elif peak_profit >= 0.140:
                    runner_floor = max(0.0200, peak_profit * float(self.T4_E4_ALN_FLOOR_MID))
                elif peak_profit >= 0.060:
                    runner_floor = max(0.0200, peak_profit - 0.044)
            if h1_ex_r and (not ema9_intact):
                t4_r_floor = runner_floor
                pk_min_r = float(self.T4_E4_RUNNER_MFE_MIN)
                lk_hi = float(self.T4_E4_RUNNER_LOCK_HI)
                lk_md = float(self.T4_E4_RUNNER_LOCK_MD)
                lk_lo = float(self.T4_E4_RUNNER_LOCK_LO)
                if peak_profit >= 0.200:
                    t4_r_floor = max(t4_r_floor, peak_profit * lk_hi)
                elif peak_profit >= (0.140 if e4_on else 0.130):
                    t4_r_floor = max(t4_r_floor, peak_profit * lk_md)
                elif peak_profit >= pk_min_r:
                    t4_r_floor = max(t4_r_floor, peak_profit * lk_lo)
                if t4_r_floor > runner_floor and current_profit <= t4_r_floor:
                    return "t4_h1_runner_ratchet_tp"
            if e4_on and (not ema9_intact) and peak_profit >= 0.120 and current_profit >= 0.055:
                atr4_r = float(candle.get("atr_4h", current_atr * 2.0))
                if atr4_r <= 0.0:
                    atr4_r = current_atr * 2.0
                ch4_hit = (px_ch >= peak_rate + float(self.T4_E4_CHAND4H_MULT) * atr4_r) if is_short else (px_ch <= peak_rate - float(self.T4_E4_CHAND4H_MULT) * atr4_r)
                if ch4_hit:
                    return "t4_h1_runner_chand4h_tp"
        if current_profit <= runner_floor:
            return "runner_freeroll_floor_tp"
        if not is_short:
            climax_ema9 = (peak_profit >= 0.155) and (close_t1 < ema_9) and (slowk < slowd) and (current_profit >= 0.072)
            ema21_brk = (peak_profit >= 0.065) and (trade_duration >= 8.0) and (close_t1 < ema_21) and (rsi < 48.0) and (current_profit >= 0.022)
            chand_hit = (peak_profit >= 0.145) and (px_ch <= peak_rate - 2.05 * current_atr) and (rsi < 62.0)
            if climax_ema9 or ema21_brk or chand_hit:
                return "runner_structure_trail_tp"
        else:
            climax_ema9 = (peak_profit >= 0.155) and (close_t1 > ema_9) and (slowk > slowd) and (current_profit >= 0.072)
            ema21_brk = (peak_profit >= 0.065) and (trade_duration >= 8.0) and (close_t1 > ema_21) and (rsi > 52.0) and (current_profit >= 0.022)
            chand_hit = (peak_profit >= 0.145) and (px_ch >= peak_rate + 2.05 * current_atr) and (rsi > 38.0)
            if climax_ema9 or ema21_brk or chand_hit:
                return "runner_structure_trail_tp"
        if (not is_hv_ce) and trade_duration >= 24.0 and peak_profit < 0.060 and current_profit < 0.028 and adx_4h < 22.0:
            return "runner_stagnant_recycle_tp"
        max_run_h = 120.0 if (e4_on and d1_aln_r and ema9_intact) else (108.0 if is_hv_ce else 96.0)
        if trade_duration >= max_run_h:
            return "runner_macro_time_tp"
        return None
    def _eval_v31_exit_leak_shield(self, is_short: bool, is_b_ce: bool, is_lv_ce: bool, is_hv_sz: bool, entry_tag: str, trade_duration: float, gross_spot: float,
            gross_roe: float, peak_profit: float, close_t1: float, ema_9: float, ema_21: float, ema_50: float, ema_200: float, rsi: float, ser12_t1: float, atr_4h_pct: float = 0.018, actual_gross_roe: float | None = None) -> str | None:
        if is_lv_ce or entry_tag in ("long_4h_swing_rider", "long_vshape_washout", "short_4h_swing_rider"):
            return None
        if not is_short:
            ser_lim = -max(0.020, 1.15 * float(atr_4h_pct)) if self.ENABLE_R2_T1_ATR_DOA_GUARD else -0.020
            doa_ser_ok = (trade_duration >= 12.0) and (peak_profit < 0.030) and (gross_spot <= ser_lim)
            if doa_ser_ok and (ser12_t1 <= -0.50) and (close_t1 < ema_200):
                return "doa_12h_ser_ema200_prune"
            if entry_tag in ("long_pullback_alpha", "long_bb_pullback"):
                rsi_lim = -max(0.025, 1.30 * float(atr_4h_pct)) if self.ENABLE_R2_T1_ATR_DOA_GUARD else -0.025
                doa_rsi_ok = (trade_duration >= 12.0) and (peak_profit < 0.025) and (gross_spot <= rsi_lim)
                if doa_rsi_ok and (close_t1 < ema_200) and (rsi < 38.0):
                    return "doa_12h_ema200_rsi_prune"
            bb_tail_base = (not is_hv_sz) and (atr_4h_pct < 0.035) and (entry_tag == "long_bb_pullback")
            if bb_tail_base and (trade_duration >= 8.0) and (gross_spot <= -0.0260) and (close_t1 < ema_200):
                return "long_bb_tail_stop"
            act_roe_s = gross_roe if (actual_gross_roe is None) else float(actual_gross_roe)
            if bool(self.ENABLE_R3_F2_EARLY_LBB_TAIL) and bb_tail_base and (close_t1 < ema_200):
                if (trade_duration >= float(self.R3_F2_LBB_EARLY_DUR)) and (act_roe_s <= float(self.R3_F2_LBB_EARLY_ROE)):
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
    def custom_stoploss(self, pair: str, trade: Trade, current_time: datetime,
            current_rate: float, current_profit: float, after_fill: bool = False, **kwargs) -> float | None:
        if int(getattr(trade, "nr_of_successful_exits", 0) or 0) >= 1:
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
        has_px_ce = bool(open_rate and open_rate > 0.0 and current_rate and math.isfinite(float(current_rate)) and float(current_rate) > 0.0)
        if candle is None:
            gross_sp_nc = (((open_rate - current_rate) / open_rate) if is_short else ((current_rate - open_rate) / open_rate)) if has_px_ce else spot_profit
            act_roe_nc = (gross_sp_nc * lev) if has_px_ce else current_profit
            logger.warning(f"Missing T-1 candle in custom_exit for {pair}; hard price stops active, indicator exits deferred")
            emg_nc = float(self.V32_EMG_CAP_ROE) if self.ENABLE_T4_ATR_STOPS_AND_1D_MACRO else -0.195
            if bool(self.ENABLE_T1_EMG_E200_CAP) and (trade_duration >= 2.0) and math.isfinite(act_roe_nc) and (act_roe_nc <= emg_nc):
                return "v32_emg_e200_cap_stop"
            if (math.isfinite(gross_sp_nc) and gross_sp_nc <= -0.10) or (math.isfinite(spot_profit) and spot_profit <= -0.10):
                return "v32_hard_spot_emergency_stop"
            return None
        is_b_ce, is_lv_ce, _is_hv_sz_ce = self._tier_flags(pair, candle)
        ref_lev_ce = 4.0 if (is_b_ce and not is_short) else 3.0
        roe_scale_ce = 1.0 if (is_lv_ce or lev <= 0.0) else (ref_lev_ce / lev)
        if has_px_ce:
            gross_spot = ((open_rate - current_rate) / open_rate) if is_short else ((current_rate - open_rate) / open_rate)
            gross_roe = gross_spot * (ref_lev_ce if (not is_lv_ce) else lev)
            actual_gross_roe = gross_spot * lev
        else:
            gross_spot = spot_profit
            gross_roe = current_profit * roe_scale_ce
            actual_gross_roe = current_profit
        current_profit = current_profit * roe_scale_ce
        rv_ce_f = float(candle.get("rel_vol_672", 1.5))
        am_ce_f = float(candle.get("atr_pct_med672", 0.010))
        bc6_ce_f = float(candle.get("btc_corr_672", 0.80))
        is_hv_ce = (not is_b_ce) and (not is_lv_ce) and (rv_ce_f >= 2.15) and (am_ce_f >= 0.0125) and (bc6_ce_f < 0.69)
        close_t1 = float(candle.get("close", current_rate))
        live_ch_px = close_t1 if self._is_backtest_mode() else (float(current_rate) if (current_rate and math.isfinite(float(current_rate)) and float(current_rate) > 0.0) else close_t1)
        raw_atr_ce = self._safe_float(candle.get("atr"), 0.0)
        current_atr = raw_atr_ce if raw_atr_ce > 0.0 else (open_rate * 0.02)
        volume = float(candle.get("volume", 1.0))
        volume_mean_20 = float(candle.get("volume_mean_20", 1.0))
        rsi = float(candle.get("rsi", 50.0))
        slowk = float(candle.get("slowk", 50.0))
        slowd = float(candle.get("slowd", 50.0))
        ema_9 = float(candle.get("ema_9", close_t1))
        ema_21 = float(candle.get("ema_21", close_t1))
        ema_50 = float(candle.get("ema_50", close_t1))
        ema_200 = float(candle.get("ema_200", close_t1))
        adx_4h = float(candle.get("adx_4h", 25.0))
        peak_rate, peak_profit = self._get_causal_peak_profit(pair, trade, current_time, lev, current_rate, candle)
        peak_profit = peak_profit * roe_scale_ce
        cum_atr = self._get_causal_cum_atr(pair, trade, current_time, candle, trade_duration)
        atr_med_t1 = max(0.005, float(candle.get("atr_pct_med168", 0.012) or 0.012))
        er12_t1 = float(candle.get("er_12", 0.25))
        ser12_t1 = float(candle.get("ser_12", 0.0))
        # 0. Dual Concurrence Fundamental Crisis + Technical Breakdown
        sent = self._get_cached_sentiment(pair)
        is_pair_blackout = bool(sent.get("blackout_active", False) or sent.get("is_event_risk_blackout", False))
        p_score = self._safe_float(sent.get("sentiment_score"), 0.0)
        macro_sent = sent.get("macro_sentiment", {}) if isinstance(sent.get("macro_sentiment"), dict) else {}
        macro_crash = bool(sent.get("macro_crash_alert", False) or macro_sent.get("is_macro_crash_alert", False))
        macro_score = self._safe_float(macro_sent.get("score") if macro_sent.get("score") is not None else sent.get("macro_score"), 0.0)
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
        # Stage-2 Free-Roll Macro Runner Lifecycle
        if int(getattr(trade, "nr_of_successful_exits", 0) or 0) >= 1:
            return self._eval_p2_stage2_runner(is_short=is_short, is_hv_ce=is_hv_ce, trade_duration=trade_duration, current_profit=current_profit, peak_profit=peak_profit, peak_rate=peak_rate, close_t1=close_t1, ema_9=ema_9, ema_21=ema_21, rsi=rsi, slowk=slowk, slowd=slowd, adx_4h=adx_4h, current_atr=current_atr, candle=candle, ch_px=live_ch_px)
        # V31 Pillar 2 Pre-Exit Leak Elimination Shields
        mbull_ce = bool(candle.get("macro_bull_4h", False)) if candle else False
        mbear_ce = bool(candle.get("macro_bear_4h", False)) if candle else False
        t4_a4_ce = float(candle.get("atr_pct_4h", 0.018)) if candle else 0.018
        hv_trend_ok = (not is_short) and (not mbear_ce)
        hv_stop_skip, hv_sz_stop_skip = is_hv_ce and hv_trend_ok, _is_hv_sz_ce and hv_trend_ok
        if candle:
            v31_shield = self._eval_v31_exit_leak_shield(is_short=is_short, is_b_ce=is_b_ce, is_lv_ce=is_lv_ce, is_hv_sz=hv_sz_stop_skip, entry_tag=entry_tag, trade_duration=trade_duration, gross_spot=gross_spot, gross_roe=gross_roe, peak_profit=peak_profit, close_t1=close_t1, ema_9=ema_9, ema_21=ema_21, ema_50=ema_50, ema_200=ema_200, rsi=rsi, ser12_t1=ser12_t1, atr_4h_pct=t4_a4_ce, actual_gross_roe=actual_gross_roe)
            if v31_shield is not None:
                return v31_shield
        t4_h1_ex, _ = self._t4_get_h1_geo_flags(candle, is_short) if self.ENABLE_R2_T4_ZERO_15M_1H_GEO else (False, False)
        t4_d1_aln, _ = self._t4_get_1d_flags(candle, is_short) if self.ENABLE_T4_ATR_STOPS_AND_1D_MACRO else (False, False)
        e200_brk_v32 = (close_t1 > ema_200) if is_short else (close_t1 < ema_200)
        is_ded_sw = entry_tag in ("long_4h_swing_rider", "long_vshape_washout", "short_4h_swing_rider")
        # E3: Unified Closed-Bar EMA200 Emergency Cap (-18.5% ROE) + R3-F2 Actual-ROE & Pyramid Tail Cap
        use_emg_cap = bool(self.ENABLE_T1_EMG_E200_CAP)
        emg_thr = float(self.V32_EMG_CAP_ROE) if self.ENABLE_T4_ATR_STOPS_AND_1D_MACRO else -0.195
        n_ent_ce = int(getattr(trade, "nr_of_successful_entries", 1) or 1)
        if use_emg_cap and (not is_lv_ce) and (not is_b_ce):
            eff_emg_roe = min(gross_roe, actual_gross_roe) if bool(self.ENABLE_R3_F2_ACTUAL_ROE_CAP) else gross_roe
            if e200_brk_v32:
                if (not hv_stop_skip) and trade_duration >= 2.0 and eff_emg_roe <= emg_thr:
                    return "v32_emg_e200_cap_stop"
                if hv_stop_skip and trade_duration >= 10.0 and eff_emg_roe <= (emg_thr if (not hv_trend_ok) else -0.220):
                    return "v32_emg_hv_cap_stop"
            if bool(self.ENABLE_R3_F2_ACTUAL_ROE_CAP) and (n_ent_ce >= 2) and (trade_duration >= 2.0) and (actual_gross_roe <= emg_thr):
                return "v32_emg_hv_cap_stop" if hv_stop_skip else "v32_emg_e200_cap_stop"
        # E1 + E4: Pure Closed-Bar 1h Native Geometry Unscaled Winner Ratchet + short_bb_fade Capture
        if self.ENABLE_R2_T4_ZERO_15M_1H_GEO and t4_h1_ex and (not is_lv_ce):
            e9_lost_u = (close_t1 > ema_9) if is_short else (close_t1 < ema_9)
            is_sw_r_ex = is_ded_sw or (entry_tag in ("long_impulse_retest", "short_impulse_retest"))
            e4_u = self.ENABLE_R2_T4_UNIVERSAL_RUNNER_RR
            u_pk_min = float(self.T4_E4_RUNNER_MFE_MIN)
            u_lock = 0.79 if e4_u else 0.76
            if (not is_sw_r_ex) and e9_lost_u and trade_duration >= 2.0:
                if peak_profit >= u_pk_min and current_profit >= 0.045 and current_profit <= (peak_profit * u_lock):
                    return "t4_h1_winner_ratchet_tp"
            if e9_lost_u and is_short and entry_tag == "short_bb_fade":
                sbb_pk = 0.100 if e4_u else 0.055
                sbb_lk = 0.78 if e4_u else 0.74
                if trade_duration >= 2.0 and peak_profit >= sbb_pk and current_profit >= 0.032 and current_profit <= (peak_profit * sbb_lk):
                    return "t4_h1_sbb_capture_tp"
        if n_ent_ce >= 2 and trade_duration >= 3.0 and peak_profit >= 0.065 and current_profit >= 0.012:
            pyr_floor = self._p2_mfe_floor(peak_profit, base_floor=0.015, trail_buf=0.038)
            if current_profit <= pyr_floor:
                return "pyramid_profit_lock_tp"
        if is_short and (entry_tag == "short_bb_fade") and (current_profit >= 0.040) and self._is_short_bb_chop(candle):
            return "short_fade_chop_oversold_tp"
        # Defer unscaled custom_exit ONLY when adjust_trade_position WILL actually execute partial scale-out
        defer_base = not getattr(trade, "has_open_orders", False)
        defer_tier = (not is_lv_ce) and (not is_b_ce) and ("range_sweep" not in entry_tag)
        defer_state = (int(getattr(trade, "nr_of_successful_exits", 0) or 0) == 0) and (current_profit >= 0.034)
        if defer_base and defer_tier and defer_state:
            est_min_s = self._estimate_pair_min_stake(pair, current_rate, lev, include_stoploss=False)
            if self._eval_scaleout_plan(pair, trade, current_time, current_rate, current_profit, candle, min_stake=est_min_s, from_custom_exit=True) is not None:
                return None
        long_mom_go = (close_t1 > ema_9) and (rsi < 71.0)
        short_mom_go = (close_t1 < ema_9) and (rsi > 29.0)
        long_trend_go = long_mom_go and (ema_9 > ema_21) and (adx_4h >= 21.0)
        short_trend_go = short_mom_go and (ema_9 < ema_21) and (adx_4h >= 21.0)
        mom_go = short_mom_go if is_short else long_mom_go
        # 0A-V31P1. Swing-Native V31 Pillar 1 Lifecycles
        if entry_tag in ("long_4h_swing_rider", "long_vshape_washout"):
            atr_4h_ce = float(candle.get("atr_4h", current_atr * 2.0)) if candle else (current_atr * 2.0)
            if atr_4h_ce <= 0.0:
                atr_4h_ce = current_atr * 2.0
            e20_4h_ce = float(candle.get("ema_20_4h", ema_50)) if candle else ema_50
            if entry_tag == "long_4h_swing_rider":
                if peak_profit >= 0.095 and live_ch_px <= peak_rate - 1.55 * atr_4h_ce and current_profit >= 0.035:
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
            if peak_profit >= 0.095 and live_ch_px <= peak_rate - 1.55 * atr_4h_ce and current_profit >= 0.035:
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
        # 0A-V32T2. Track B Bear 4H Swing Rider Dedicated Exits + Anti-Squeeze Shield
        if self.ENABLE_T2_SHORT_SWING and entry_tag == "short_4h_swing_rider":
            atr_4h_t2 = float(candle.get("atr_4h", current_atr * 2.0)) if candle else (current_atr * 2.0)
            if atr_4h_t2 <= 0.0:
                atr_4h_t2 = current_atr * 2.0
            a4p_t2 = float(candle.get("atr_pct_4h", 0.020)) if candle else 0.020
            e20_4h_t2 = float(candle.get("ema_20_4h", ema_50)) if candle else ema_50
            sw_hard_sl = -min(0.034, max(0.024, 1.35 * a4p_t2))
            if peak_profit >= 0.095 and live_ch_px >= peak_rate + 1.55 * atr_4h_t2 and current_profit >= 0.035:
                return "swing_short_chand4h_tp"
            if peak_profit >= 0.048 and close_t1 > ema_21 and current_profit >= 0.010:
                return "swing_short_mfe_lock_tp"
            if trade_duration >= 12.0 and close_t1 > e20_4h_t2 and current_profit >= 0.025:
                return "swing_short_ema20_4h_tp"
            if trade_duration >= 4.0 and gross_spot <= -0.024 and close_t1 > ema_50:
                return "swing_short_struct_stop"
            if gross_spot <= sw_hard_sl:
                return "swing_short_hard_stop"
            if trade_duration >= 16.0 and gross_spot <= -0.016 and close_t1 > ema_21:
                return "swing_short_stale_prune"
            if trade_duration >= 42.0 and current_profit < 0.008:
                return "swing_short_time_cutoff"
            return None
        if self.ENABLE_T2_ANTI_SQUEEZE_SHIELD and is_short and (not is_lv_ce) and (not is_b_ce) and (entry_tag == "short_atr_fade_alpha"):
            a4p_sqz = float(candle.get("atr_pct_4h", 0.025)) if candle else 0.025
            sqz_atr_sl = -min(0.050, max(0.035, 1.35 * a4p_sqz))
            if trade_duration >= 2.0 and gross_spot <= sqz_atr_sl and close_t1 > ema_200 and rsi > 60.0:
                return "short_anti_squeeze_atr_stop"
            if trade_duration >= 1.0 and (gross_spot * lev) <= -0.175 and close_t1 > ema_200:
                return "short_anti_squeeze_cap_stop"
        # 0A-0. Pillar 3 Orthogonal Impulse-Retest Lifecycle
        if not is_lv_ce:
            if entry_tag == "long_impulse_retest":
                if current_profit >= 0.0550:
                    return "long_impulse_retest_tp"
                if peak_profit >= 0.0420 and close_t1 < ema_9 and current_profit >= 0.0220:
                    return "long_impulse_retest_lock_tp"
                if gross_spot <= -0.0250:
                    return "long_impulse_retest_struct_stop"
                if trade_duration >= 18.0 and gross_spot <= -0.0160 and close_t1 < ema_21:
                    return "long_impulse_retest_stale_prune"
            elif entry_tag == "short_impulse_retest":
                if current_profit >= 0.0600:
                    return "short_impulse_retest_tp"
                if peak_profit >= 0.0420 and close_t1 > ema_9 and current_profit >= 0.0220:
                    return "short_impulse_retest_lock_tp"
                if gross_spot <= -0.0260:
                    return "short_impulse_retest_struct_stop"
                if trade_duration >= 18.0 and gross_spot <= -0.0160 and close_t1 > ema_21:
                    return "short_impulse_retest_stale_prune"
        # 0A. Orthogonal Range Liquidity-Sweep Mean-Reversion Lifecycle
        if entry_tag == "range_sweep_alpha" and (not is_lv_ce):
            base_rng_tp = float(self.KNOB_RANGE_TP_ROE)
            reclaimed_mid = (close_t1 >= bb_mid_t1) if not is_short else (close_t1 <= bb_mid_t1)
            rng_ch = (live_ch_px >= peak_rate + 2.50 * current_atr) if is_short else (live_ch_px <= peak_rate - 2.50 * current_atr)
            if peak_profit >= 0.075 and rng_ch and current_profit >= 0.036:
                return "range_sweep_trail_tp"
            eff_rng_tp = 0.110 if (mom_go and adx_4h >= 22.0) else base_rng_tp
            if current_profit >= eff_rng_tp:
                return "range_sweep_tp"
            rs_hold = (close_t1 < ema_9) if is_short else (close_t1 > ema_9)
            if trade_duration >= 4.0 and reclaimed_mid and current_profit >= 0.0280 and (not rs_hold):
                return "range_bb_mid_tp"
            if not is_short:
                if (trade_duration >= 3.0 and spot_profit <= -0.0260 and close_t1 < ema_200) or (spot_profit <= -0.0360):
                    return "range_long_struct_stop"
                if trade_duration >= 12.0 and spot_profit <= -0.0165 and close_t1 < ema_21 and rsi < 45.0:
                    return "range_long_12h_prune"
            else:
                if gross_spot <= -0.0365:
                    return "range_short_struct_stop"
        # Unscaled Long RSI Overbought BB TP fallback + Lower-BB Mean-Reversion Quick TP
        ob_climax = (rsi >= 75.0) or (rsi >= 71.0 and slowk < slowd)
        if not is_short and ob_climax and close_t1 > bb_upper_t1 and current_profit > 0.002:
            return "rsi_overbought_tp"
        if not is_short and entry_tag == "long_bb_pullback" and trade_duration >= 2.0:
            bb_tp = 0.066 if (long_trend_go and adx_4h >= 24.5) else 0.040
            if current_profit >= bb_tp and close_t1 > ema_9:
                return "bb_pullback_reversion_tp"
        # 0B. High-PF Breakout Expansion Lifecycle
        if entry_tag == "long_breakout_expansion":
            base_bo = float(self.KNOB_BREAKOUT_TP_ROE)
            bo_tp = 0.068 if ((not is_b_ce) and long_trend_go and adx_4h >= 28.0 and er12_t1 >= 0.28) else base_bo
            if current_profit >= bo_tp:
                return "breakout_expansion_tp"
            mom_struct_broken = (close_t1 < ema_50) and (rsi < 46.0)
            if trade_duration >= 4.0 and ((spot_profit <= -0.0155 and mom_struct_broken) or (gross_spot <= -0.0205)):
                return "breakout_rapid_invalidation_4h"
            if trade_duration >= 8.0 and gross_roe <= -0.0460:
                return "breakout_rapid_invalidation_4h"
            if trade_duration >= 17.0 and current_profit < -0.0050 and close_t1 < ema_21:
                return "breakout_14h_timeout"
        # 0C. Crisp Bearish Breakdown Lifecycle
        if entry_tag and "breakdown" in entry_tag:
            if current_profit >= 0.035:
                return "short_breakdown_quick_tp"
            if trade_duration >= 3.0 and peak_profit >= 0.024 and 0.003 <= current_profit < 0.032 and close_t1 > ema_9 and slowk > slowd:
                return "short_breakdown_mfe_lock"
            sbd_sl_lim = self._t4_atr_stop(t4_a4_ce, 1.15, 0.018, 0.032) if self.ENABLE_T4_ATR_STOPS_AND_1D_MACRO else -0.0235
            if (trade_duration >= 2.0 and gross_spot <= sbd_sl_lim) or (gross_spot <= -0.0380):
                return "short_breakdown_tight_stop"
            if trade_duration >= 8.5 and spot_profit <= -0.0100:
                return "short_breakdown_stale_prune"
        # 1. Embedded-Stochastic Waterfall Exemption on Short Fade
        if is_short:
            if "fade" in entry_tag or entry_tag == "range_sweep_alpha":
                if close_t1 > ema_21 and current_profit >= 0.042:
                    return "short_fade_ema21_protect_tp"
                if peak_profit >= 0.060 and close_t1 > ema_9 and current_profit >= 0.025:
                    return "short_fade_runner_lock_tp"
                embedded_fade_waterfall = (close_t1 < ema_21) and (rsi > 34.0) and (adx_4h >= 28.0) and (slowk < 35.0)
                fade_tp_cap = 0.066 if ((not is_hv_ce) and short_trend_go and adx_4h >= 25.0) else 0.045
                if current_profit > fade_tp_cap and not embedded_fade_waterfall:
                    return "short_explosive_dump_tp"
            elif entry_tag != "short_impulse_retest":
                other_tp_cap = 0.062 if ((not is_hv_ce) and short_trend_go and adx_4h >= 25.0) else 0.045
                if current_profit > other_tp_cap:
                    return "short_explosive_dump_tp"
        # 1B. BTC 4.0x Long Spot-ROI Parity & 3.0x Bear Short Exhaustion Lifecycle
        atr_1h_pct_ce = float(candle.get("atr_pct", 0.008)) if candle else 0.008
        atr_4h_pct_ce = float(candle.get("atr_pct_4h", 0.015)) if candle else 0.015
        if entry_tag == "long_calm_trend_alpha":
            ct_brk = (trade_duration >= 4.0) and (gross_spot <= -0.0135) and (close_t1 < ema_21) and (rsi < 46.0)
            if ct_brk or (gross_spot <= -0.0185):
                return "volregime_calm_trend_stop"
        if is_b_ce:
            if not is_short:
                btc_roi_early = (trade_duration >= 3.00 and current_profit >= 0.1200) or (trade_duration >= 7.78 and current_profit >= 0.1033)
                btc_19h_aln = (close_t1 > ema_21) or t4_d1_aln
                btc_19h_thr = float(self.T4_D1_LIFT_BTC_19H) if btc_19h_aln else float(self.T4_D1_LIFT_BTC_19H_UNALN)
                btc_roi_late = (trade_duration >= 11.47 and current_profit >= 0.0613) or (trade_duration >= 19.55 and current_profit >= btc_19h_thr)
                if btc_roi_early or btc_roi_late:
                    return "btc_spot_roi_parity"
            elif entry_tag == "short_bb_fade":
                embedded_btc_dump = (close_t1 < ema_21) and (rsi > 34.0) and (adx_4h >= 26.0) and (slowk < 36.0)
                btc_s_tp = 0.0440 if (close_t1 < ema_9 and ema_9 < ema_21 and adx_4h >= 23.0) else 0.0260
                if trade_duration >= 2.0 and current_profit >= btc_s_tp and not embedded_btc_dump:
                    return "btc_short_exhaustion_tp"
                if trade_duration >= 10.0 and current_profit >= 0.0110:
                    return "btc_short_exhaustion_tp"
        # 2. De-Compressed Ultra-Calm (Low-Vol) Two-Speed ATR-Normalized Trend Rider & Exit Engine
        if is_lv_ce:
            atr_roe_lv = max(0.0045, atr_1h_pct_ce * lev)
            lv_e_aln = (close_t1 > ema_9 and ema_9 > ema_21) if (not is_short) else (close_t1 < ema_9 and ema_9 < ema_21)
            lv_aln = lv_e_aln and (adx_4h >= 21.0)
            lv_bb_low = float(candle.get("bb_lowerband", close_t1 * 0.99)) if candle else (close_t1 * 0.99)
            lv_climax = (rsi >= 70.0 and close_t1 > bb_upper_t1) if (not is_short) else (rsi <= 30.0 and close_t1 < lv_bb_low)
            if trade_duration >= 2.0 and current_profit >= max(0.042, 5.5 * atr_roe_lv) and lv_climax:
                return "volregime_ucalm_climax_tp"
            if lv_aln and (er12_t1 >= 0.24):
                if trade_duration >= 2.0 and current_profit >= 0.0320:
                    return "volregime_ucalm_trend_tp"
                if trade_duration >= 2.0 and peak_profit >= 0.0260:
                    lv_floor = max(0.0165, peak_profit - 0.0110)
                    if current_profit <= lv_floor:
                        return "volregime_ucalm_trail_tp"
            else:
                if trade_duration >= 2.0:
                    paxg_exhausted = (rsi >= 57.5) if not is_short else (rsi <= 42.5)
                    lv_mom_up = (close_t1 > ema_9) if (not is_short) else (close_t1 < ema_9)
                    lv_vtp = 0.0265 if lv_mom_up else 0.0155
                    if current_profit >= lv_vtp or (trade_duration >= 4.0 and current_profit >= 0.0110 and paxg_exhausted and (not lv_mom_up)):
                        return "paxg_volatility_tp"
            if trade_duration >= 24.0 and gross_roe >= 0.0120 and current_profit >= 0.0040:
                rt_lv_hold = (close_t1 < ema_9) if is_short else (close_t1 > ema_9)
                if not rt_lv_hold:
                    return "paxg_slot_recycle_tp"
        # 3. De-Compressed Profit Banking for Moderate-Vol Large Alts + 10.0h Pullback Stall Bank
        rv_ce = float(candle.get("rel_vol_672", 1.5)) if candle else 1.5
        bc_ce = float(candle.get("btc_corr_336", 0.8)) if candle else 0.8
        if (0.72 <= rv_ce < 1.50 and bc_ce < 0.97) and trade_duration >= 16.0:
            eth_fading = (rsi < 50.0) if not is_short else (rsi > 50.0)
            eth_rt_hold = (close_t1 < ema_9 and ema_9 < ema_21) if is_short else (close_t1 > ema_9 and ema_9 > ema_21)
            e21_lost_eth = (close_t1 > ema_21) if is_short else (close_t1 < ema_21)
            eth_lo_t = float(self.T4_D1_LIFT_ETH_LO) if ((not t4_d1_aln) and e21_lost_eth) else 0.0280
            eth_hi_t = float(self.T4_D1_LIFT_ETH_HI) if (t4_d1_aln or (not e21_lost_eth)) else float(self.T4_D1_LIFT_ETH_HI_UNALN)
            if (eth_fading and current_profit >= eth_lo_t) or (trade_duration >= 18.0 and current_profit >= eth_hi_t and (not eth_rt_hold)):
                return "eth_profit_bank_tp"
        pb_stall_tag = ("pullback" in entry_tag) or (entry_tag == "range_sweep_alpha")
        pb_stall_env = (not is_short) and (not is_lv_ce) and (not is_b_ce) and (not is_hv_ce)
        if pb_stall_env and pb_stall_tag and trade_duration >= 10.0:
            pb_stall_roe = 0.022 if n_ent_ce >= 2 else float(self.KNOB_PULLBACK_STALL_ROE)
            if current_profit >= pb_stall_roe:
                _trend_runner_ok = (adx_4h >= 28.0) and (close_t1 > ema_9) and (slowk > 65.0) and (rsi < 68.0)
                _er_runner_ok = (er12_t1 >= 0.45) and (ser12_t1 >= 0.45) and (close_t1 > ema_9) and (rsi < 69.0)
                _v31_e9_hold = (current_profit >= 0.015) and (close_t1 > ema_9) and (ema_9 > ema_21) and (rsi < 72.0)
                if not (_trend_runner_ok or _er_runner_ok or _v31_e9_hold):
                    return "pullback_10h_stall_tp"
        # 3B. Post-19.55h Unlocked ROI Structure Trail
        if (not is_b_ce) and (not is_lv_ce) and (not is_hv_ce) and trade_duration >= 20.0:
            p2_20_lo = float(self.T4_D1_LIFT_P2_20H) if self.ENABLE_T4_D1_LIFT_SMALL_TP else 0.008
            if p2_20_lo <= current_profit < 0.042:
                e21_lost = (close_t1 > ema_21) if is_short else (close_t1 < ema_21)
                if e21_lost:
                    return "p2_20h_ema21_trail_tp"
        # 4. Tailored Exits for High-Vol Decoupled Expansion Alts
        if is_hv_ce:
            if current_profit >= 0.045 and trade_duration >= 6.0:
                return "hype_quick_tp"
            if hv_stop_skip:
                if entry_tag == "long_bb_pullback":
                    if trade_duration >= 18.0 and spot_profit <= -0.028 and close_t1 < ema_200 and rsi < 40.0:
                        return "adaptive_stale_prune_18h"
                    if trade_duration >= 24.0 and spot_profit <= -0.024 and close_t1 < ema_21:
                        return "adaptive_stale_prune_24h"
                if trade_duration >= 36.0 and spot_profit <= -0.060:
                    return "hype_stale_prune_36h"
                if trade_duration > 48.0 and peak_profit < 0.085 and current_profit < -0.035:
                    return "hype_stale_loss"
                if trade_duration > 72.0 and current_profit < -0.050:
                    return "hype_stale_loss"
                if trade_duration > 96.0 and current_profit < 0.010:
                    return "hype_time_cutoff"
        # 5. Closed-Candle (T-1) Chandelier ATR Profit Ratchet
        chand_base = 1.20 if is_hv_ce else 1.40
        chand_mega = 1.50 if is_hv_ce else 1.75
        if peak_profit >= 0.085 and trade_duration >= 2.0 and current_profit >= 0.040:
            if not is_short:
                structure_broken = (live_ch_px <= peak_rate - chand_base * current_atr) and (close_t1 < ema_21) and (rsi < 62.0)
                mega_ratchet = (peak_profit >= 0.145) and (live_ch_px <= peak_rate - chand_mega * current_atr) and (current_profit >= 0.065) and (rsi < 62.0)
                if structure_broken or mega_ratchet:
                    return "chandelier_atr_trailing_exit"
            else:
                structure_broken = (live_ch_px >= peak_rate + chand_base * current_atr) and (close_t1 > ema_21) and (rsi > 38.0)
                mega_ratchet = (peak_profit >= 0.145) and (live_ch_px >= peak_rate + chand_mega * current_atr) and (current_profit >= 0.065) and (rsi > 38.0)
                if structure_broken or mega_ratchet:
                    return "chandelier_atr_trailing_exit"
        if current_profit >= 0.035:
            return None
        # P1 LossGuard: Fee-Invariant Causal Anti-Roundtrip MFE Shield + Structural Tail Compression
        _is_hv_any = hv_stop_skip or hv_sz_stop_skip
        _rel_liq_ce = float(candle.get("rel_liq_vs_btc_672", 1.0)) if candle else 1.0
        _t1_reg = (not is_b_ce) and ((_rel_liq_ce < float(self.V33_T1_THIN_LIQ_MAX)) or (atr_4h_pct_ce >= float(self.V33_T1_MIN_ATR4H)))
        _t1_on = bool(self.ENABLE_V33_T1_FADE_POS_FLOOR) and (_t1_reg if self.V33_T1_REGIME_GATED else True)
        _smfe_elig = is_short and (not is_lv_ce) and (entry_tag != "short_crowded_fade_alpha")
        _sh_tail = float(self.V34_T1_SH_BACKSTOP_ROE)
        if _smfe_elig and (entry_tag == "short_atr_fade_alpha"):
            _saf_fl, _saf_cl = (float(self.V33_T1_FADE_LOCK_FLOOR), float(self.V33_T1_FADE_LOCK_CEIL)) if _t1_on else (-0.0220, 0.0110)
            _saf_band = (_saf_fl <= gross_roe <= _saf_cl) or (_t1_on and _sh_tail < 0.0 and gross_roe <= _sh_tail)
            _saf_hit = (trade_duration >= 8.0) and (peak_profit >= float(self.V33_T1_SAF_MFE_TRIG)) and _saf_band
            _saf_brk = (close_t1 > ema_50) or (close_t1 > ema_21 and rsi > 52.0)
            if _saf_hit and _saf_brk:
                return "mfe_short_anti_roundtrip_tp"
        elif _smfe_elig:
            _sot_t1 = _t1_on and (self.V33_T1_ALL_MFE_TAGS or entry_tag == "short_bb_fade")
            _sot_fl, _sot_cl = (float(self.V33_T1_FADE_LOCK_FLOOR), float(self.V33_T1_FADE_LOCK_CEIL)) if _sot_t1 else (-0.0220, 0.0110)
            _sot_pk = float(self.V33_T1_SBB_MFE_TRIG) if (entry_tag == "short_bb_fade") else 0.0420
            _sot_band = (_sot_fl <= gross_roe <= _sot_cl) or (_sot_t1 and _sh_tail < 0.0 and gross_roe <= _sh_tail)
            _sot_hit = (trade_duration >= 4.0) and (peak_profit >= _sot_pk) and _sot_band
            _is_sh_swing_tag = entry_tag in ("range_sweep_alpha", "short_impulse_retest")
            _sot_brk = ((close_t1 > ema_50) or (close_t1 > ema_21 and rsi > 52.0)) if _is_sh_swing_tag else (close_t1 > ema_9)
            if _sot_hit and _sot_brk:
                return "mfe_short_anti_roundtrip_tp"
        _lmfe_elig = (not is_short) and (not is_b_ce) and (not is_lv_ce) and (trade_duration >= 4.0)
        _l_fl = float(self.V33_T1_FADE_LOCK_FLOOR) if (_t1_on and self.V33_T1_ALL_MFE_TAGS and self.V34_T1_LONG_POS_FLOOR) else -0.0200
        _lmfe_band = (peak_profit >= 0.0450) and (_l_fl <= gross_roe <= 0.0085)
        _lmfe_brk = (close_t1 < ema_50) or (close_t1 < ema_21 and rsi < 45.0)
        if _lmfe_elig and _lmfe_band and _lmfe_brk:
            return "mfe_long_anti_roundtrip_tp"
        if is_b_ce and (atr_4h_pct_ce <= 0.0185) and (peak_profit < 0.0250):
            _calm_lim = -min(0.0205, max(0.0125, 2.55 * max(0.0040, atr_1h_pct_ce)))
            _calm_brk = (close_t1 > ema_50 and rsi > 56.0) if is_short else (close_t1 < ema_50 and rsi < 44.0)
            if trade_duration >= 12.0 and gross_spot <= _calm_lim and _calm_brk:
                return "volregime_calm_atr_prune"
        if (0.72 <= rv_ce < 1.50) and (bc_ce < 0.97) and (atr_1h_pct_ce < 0.0095) and (peak_profit < 0.0150):
            _ca_lim = -max(0.0165, 2.35 * max(0.0045, atr_1h_pct_ce))
            _ca_brk = (close_t1 > ema_50 and rsi > 56.0) if is_short else (close_t1 < ema_50 and rsi < 44.0)
            if trade_duration >= 18.0 and gross_spot <= _ca_lim and _ca_brk:
                return "volregime_calm_atr_prune"
        if not is_lv_ce:
            if (not _is_hv_any) and (not is_hv_ce) and (atr_4h_pct_ce < 0.035) and entry_tag == "long_bb_pullback" and trade_duration >= 8.0:
                if gross_spot <= -0.0305 and close_t1 < ema_200:
                    return "long_bb_tail_stop"
        doa_atr_on = bool(self.ENABLE_R2_T1_ATR_DOA_GUARD)
        doa_roe_lim = -max(0.0700, 3.0 * 1.25 * atr_4h_pct_ce) if doa_atr_on else -0.0700
        doa_spot_lim = -max(0.0290, 1.35 * atr_4h_pct_ce) if doa_atr_on else -0.0290
        _doa_elig = (not is_lv_ce) and (not _is_hv_any) and (trade_duration >= 14.0) and (peak_profit < 0.0250)
        _doa_brk = (close_t1 > ema_200) if is_short else (close_t1 < ema_200)
        if _doa_elig and (gross_roe <= doa_roe_lim) and _doa_brk:
            return "doa_14h_struct_prune"
        _d12_elig = (not is_lv_ce) and (not _is_hv_any) and (trade_duration >= 12.0) and (peak_profit < 0.0200)
        _d12_brk = (close_t1 > ema_200 and rsi > 60.0) if is_short else (close_t1 < ema_200 and rsi < 40.0)
        if _d12_elig and (gross_spot <= doa_spot_lim) and _d12_brk:
            return "doa_14h_struct_prune"
        # 6. Adaptive Stale Pruning (V33-T3: ATR_4h-normalized + 4 distinct telemetry labels)
        if (not is_lv_ce) and (not hv_stop_skip) and trade_duration >= 6.0 and spot_profit <= -0.0680:
            cat_brk = (close_t1 < ema_200 and rsi < 38.0) if not is_short else (close_t1 > ema_200 and rsi > 62.0)
            if cat_brk:
                return "stale_catastrophic_6h_stop"
        if is_lv_ce:
            failing_paxg = (rsi < 45.0 or close_t1 < ema_21) if not is_short else (rsi > 55.0 or close_t1 > ema_21)
            if trade_duration >= 16.0 and spot_profit <= -0.012 and failing_paxg:
                return "paxg_early_stale_prune"
        elif (not hv_stop_skip) and "breakdown" not in entry_tag:
            intrinsic_hours = cum_atr / atr_med_t1
            if trade_duration >= 12.0 and intrinsic_hours >= 18.5 and spot_profit <= -0.0285 and ((close_t1 < ema_50 and rsi < 38.0 and ser12_t1 <= -0.45) if not is_short else (close_t1 > ema_50 and rsi > 62.0 and ser12_t1 >= 0.45)):
                return "stale_intrinsic_vol_12h_prune"
            _t3_on = bool(self.ENABLE_V33_T3_ATR_PRUNE)
            deep_col_lim = -min(0.0420, max(0.0220, float(self.V33_T3_COLLAPSE_ATR_K) * atr_4h_pct_ce)) if (_t3_on and float(self.V33_T3_COLLAPSE_ATR_K) > 0.0) else -0.0420
            if trade_duration >= 8.0 and spot_profit <= deep_col_lim:
                deep_ema200_collapse = (close_t1 < ema_200 and rsi < 36.0 and slowk < slowd) if not is_short else (close_t1 > ema_200 and rsi > 64.0 and slowk > slowd)
                if deep_ema200_collapse:
                    return "stale_ema200_collapse_8h_stop"
            prune_scale = float(self.KNOB_STALE_PRUNE_SCALE)
            failing_18h = (rsi < 46.0 or close_t1 < ema_21) if not is_short else (rsi > 54.0 or close_t1 > ema_21)
            _pb_tag = ("pullback" in entry_tag) or (entry_tag == "range_sweep_alpha" and not is_short)
            _base18 = 0.0220 if _pb_tag else 0.0270
            _sh_atr_ok = _t3_on and is_short and (entry_tag != "short_crowded_fade_alpha")
            eff_threshold = (-min(0.0350, max(_base18, float(self.V33_T3_PRUNE18_ATR_K) * atr_4h_pct_ce)) if (_sh_atr_ok and float(self.V33_T3_PRUNE18_ATR_K) > 0.0) else -_base18) * prune_scale
            eff_24h_thr = (-min(0.0280, max(0.0200, float(self.V33_T3_PRUNE24_ATR_K) * atr_4h_pct_ce)) if (_sh_atr_ok and float(self.V33_T3_PRUNE24_ATR_K) > 0.0) else -0.0200) * prune_scale
            if trade_duration >= 18.0 and spot_profit <= eff_threshold and failing_18h:
                return "adaptive_stale_prune_18h"
            if trade_duration >= 24.0 and spot_profit <= eff_24h_thr:
                return "adaptive_stale_prune_24h"
        if not hv_stop_skip:
            if trade_duration > 36.0 and current_profit < -0.010:
                return "time_decay_stale_loss"
            if trade_duration > 48.0 and current_profit < 0.005:
                return "time_decay_48h_cutoff"
        return None
    def _is_order_timed_out(self, order: Any, current_time: datetime, max_minutes: float) -> bool:
        od = (order.get("order_date_utc") or order.get("order_date")) if isinstance(order, dict) else (getattr(order, "order_date_utc", None) or getattr(order, "order_date", None))
        if od and isinstance(od, str):
            try:
                od = datetime.fromisoformat(od.replace("Z", "+00:00"))
            except Exception:
                try:
                    od = datetime.strptime(od.split(".")[0], "%Y-%m-%d %H:%M:%S").replace(tzinfo=timezone.utc)
                except Exception:
                    od = None
        return bool(od and self._hours_since(current_time, od) * 60.0 > max_minutes)
    def check_entry_timeout(self, pair: str, trade: Trade, order: Any, current_time: datetime, **kwargs) -> bool:
        return self._is_order_timed_out(order, current_time, 240.0)
    def check_exit_timeout(self, pair: str, trade: Trade, order: Any, current_time: datetime, **kwargs) -> bool:
        return self._is_order_timed_out(order, current_time, 15.0)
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
            t_pair = (p, "1d")
            if t_pair not in informative:
                informative.append(t_pair)
            for c_type in (CandleType.FUNDING_RATE, CandleType.OPEN_INTEREST, CandleType.PREMIUMINDEX):
                ct_tuple = (p, "1h", c_type)
                if ct_tuple not in informative:
                    informative.append(ct_tuple)
        return informative
    def _fetch_funding_df(self, pair: str) -> DataFrame | None:
        fr_df = None
        if hasattr(self, "dp") and self.dp:
            try:
                fr_df = self.dp.get_pair_dataframe(pair=pair, timeframe="1h", candle_type=CandleType.FUNDING_RATE)
            except Exception as dp_err:
                logger.warning(f"Funding DP lookup failed for {pair}: {dp_err}")
        if (fr_df is None or fr_df.empty) and self._is_backtest_mode():
            slug = pair.replace("/", "_").replace(":", "_")
            for base_dir in (Path("user_data/data/bybit/futures"), Path("/freqtrade/user_data/data/bybit/futures")):
                cand_fp = base_dir / f"{slug}-1h-funding_rate.feather"
                if cand_fp.is_file():
                    try:
                        return pd.read_feather(cand_fp)
                    except Exception as fe_err:
                        logger.warning(f"Funding feather read failed for {cand_fp}: {fe_err}")
        return fr_df
    def _asof_funding(self, pair: str, dt_ns: pd.Series, max_dt_utc: pd.Timestamp | None = None, with_mean3: bool = False, return_raw: bool = False):
        default_fr, n_rows = 0.0001, len(dt_ns)
        if n_rows == 0:
            arr0 = np.zeros(0, dtype=float)
            return (arr0, arr0.copy(), False, arr0.copy()) if (with_mean3 and return_raw) else ((arr0, arr0.copy(), False) if with_mean3 else arr0)
        fr_df = self._fetch_funding_df(pair)
        if fr_df is not None and not fr_df.empty and "date" in fr_df.columns:
            val_col = "funding_rate" if ("funding_rate" in fr_df.columns and fr_df["funding_rate"].notna().any()) else ("open" if "open" in fr_df.columns else None)
            if val_col is not None:
                clean_fr = fr_df[["date", val_col]].copy()
                clean_fr["fr_val"] = pd.to_numeric(clean_fr[val_col], errors="coerce").replace([np.inf, -np.inf], np.nan).fillna(default_fr)
                clean_fr["date_avail"] = (pd.to_datetime(clean_fr["date"], utc=True) + pd.Timedelta(hours=1)).astype("datetime64[ns, UTC]")
                if max_dt_utc is not None:
                    clean_fr = clean_fr[clean_fr["date_avail"] <= max_dt_utc]
                if not clean_fr.empty:
                    clean_fr = clean_fr.drop_duplicates(subset=["date_avail"], keep="last").sort_values("date_avail")
                    cols = ["date_avail", "fr_val"]
                    if with_mean3:
                        clean_fr["fr_mean_3"] = clean_fr["fr_val"].rolling(3, min_periods=1).mean()
                        cols.append("fr_mean_3")
                    left = pd.DataFrame({"_orig_idx": np.arange(n_rows), "_dt_ns": dt_ns}).sort_values("_dt_ns")
                    merged = pd.merge_asof(left, clean_fr[cols], left_on="_dt_ns", right_on="date_avail", direction="backward", tolerance=pd.Timedelta("12h")).sort_values("_orig_idx")
                    fr_raw = merged["fr_val"].to_numpy(dtype=float)
                    fr_arr = merged["fr_val"].fillna(default_fr).to_numpy(dtype=float, copy=True)
                    merged_ok = bool(np.isfinite(fr_raw[-1]))
                    if with_mean3:
                        m3 = merged["fr_mean_3"].fillna(default_fr).to_numpy(dtype=float, copy=True)
                        return (fr_arr, m3, merged_ok, fr_raw) if return_raw else (fr_arr, m3, merged_ok)
                    return fr_arr
        arr = np.full(n_rows, default_fr, dtype=float)
        if with_mean3:
            return (arr, arr.copy(), False, np.full(n_rows, np.nan, dtype=float)) if return_raw else (arr, arr.copy(), False)
        return arr
    def _merge_causal_funding(self, dataframe: DataFrame, pair: str) -> DataFrame:
        default_fr, n_rows = 0.0001, len(dataframe)
        dt_ns = pd.to_datetime(dataframe["date"], utc=True).astype("datetime64[ns, UTC]")
        fr_arr, fr_mean_arr, merged_ok, fr_raw_arr = self._asof_funding(pair, dt_ns, max_dt_utc=None, with_mean3=True, return_raw=True)
        is_bt_f = self._is_backtest_mode()
        used_fallback = (not merged_ok) and (not is_bt_f) and (n_rows > 0)
        if used_fallback:
            now_ep = time.time()
            for dpath in (Path("user_data/data/derivatives_state.json"), Path("/freqtrade/user_data/data/derivatives_state.json")):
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
                        if "funding_rate_8h_pct" in p_info:
                            fr_live = self._safe_float(p_info["funding_rate_8h_pct"], default_fr * 100.0) / 100.0
                            fr_arr[-1] = fr_mean_arr[-1] = fr_live
                        break
                    except Exception as d_err:
                        logger.warning(f"Failed reading derivatives_state.json at {dpath}: {d_err}")
        fr_s = pd.Series(fr_arr, index=dataframe.index)
        if used_fallback:
            fr_z168 = pd.Series(0.0, index=dataframe.index)
            fr_z336 = pd.Series(0.0, index=dataframe.index)
        else:
            fr_z168 = ((fr_s - fr_s.rolling(168, min_periods=24).mean()) / fr_s.rolling(168, min_periods=24).std().clip(lower=0.000030)).fillna(0.0)
            fr_z336 = ((fr_s - fr_s.rolling(336, min_periods=48).mean()) / fr_s.rolling(336, min_periods=48).std().clip(lower=0.000030)).fillna(0.0)
        fr_720_s = fr_s if is_bt_f else pd.Series(fr_raw_arr, index=dataframe.index)
        fr_mean_720 = fr_720_s.rolling(720, min_periods=168).mean().fillna(default_fr)
        fr_cols = pd.DataFrame({"funding_rate": fr_arr, "funding_mean_24h": fr_mean_arr, "fr_zscore_168": fr_z168.to_numpy(dtype=float), "fr_zscore_336": fr_z336.to_numpy(dtype=float), "fr_mean_720": fr_mean_720.to_numpy(dtype=float)}, index=dataframe.index)
        drop_dup = [c for c in fr_cols.columns if c in dataframe.columns]
        if drop_dup:
            dataframe = dataframe.drop(columns=drop_dup)
        return pd.concat([dataframe, fr_cols], axis=1)
    def _merge_causal_oi_premium(self, dataframe: DataFrame, pair: str) -> DataFrame:
        """Strictly causal backward date-aligned merge of Bybit 1h OPEN_INTEREST and PREMIUMINDEX."""
        n_rows = len(dataframe)
        zeros = np.zeros(n_rows, dtype=float)
        ret4_arr = dataframe["close"].pct_change(4).replace([np.inf, -np.inf], np.nan).fillna(0.0).to_numpy(dtype=float) if n_rows > 0 else zeros.copy()
        out_cols = {
            "oi_amt": zeros.copy(), "oi_usd": zeros.copy(), "oi_valid": zeros.copy(),
            "oi_pct_4h": zeros.copy(), "oi_pct_24h": zeros.copy(),
            "oi_zscore_168": zeros.copy(), "oi_chg4_z168": zeros.copy(),
            "prem_valid": zeros.copy(), "prem_close": zeros.copy(), "prem_mean_4h": zeros.copy(),
            "prem_zscore_168": zeros.copy(), "prem4_zscore_168": zeros.copy(), "ret_4h": ret4_arr,
        }
        if n_rows == 0 or ("date" not in dataframe.columns) or (not (hasattr(self, "dp") and self.dp)):
            return pd.concat([dataframe, pd.DataFrame(out_cols, index=dataframe.index)], axis=1)
        dt_series = pd.to_datetime(dataframe["date"], utc=True).astype("datetime64[ns, UTC]")
        max_dt_utc = dt_series.max()
        is_bt_op = self._is_backtest_mode()
        min_valid = 24 if is_bt_op else 22
        left_dates = pd.DataFrame({"_orig_idx": np.arange(n_rows), "_dt_ns": dt_series}).sort_values("_dt_ns")
        try:
            oi_df = self.dp.get_pair_dataframe(pair=pair, timeframe="1h", candle_type=CandleType.OPEN_INTEREST)
            if oi_df is not None and (not oi_df.empty) and ("date" in oi_df.columns) and ("open_interest_amount" in oi_df.columns):
                c_oi = oi_df[["date", "open_interest_amount"]].copy()
                c_oi["_dt_oi"] = pd.to_datetime(c_oi["date"], utc=True).astype("datetime64[ns, UTC]")
                c_oi = c_oi[c_oi["_dt_oi"] <= max_dt_utc]
                c_oi["oi_raw"] = pd.to_numeric(c_oi["open_interest_amount"], errors="coerce").replace([np.inf, -np.inf], np.nan)
                c_oi = c_oi.dropna(subset=["oi_raw"]).drop_duplicates(subset=["_dt_oi"], keep="last").sort_values("_dt_oi")
                if len(c_oi) >= 2:
                    m_oi = pd.merge_asof(
                        left_dates, c_oi[["_dt_oi", "oi_raw"]], left_on="_dt_ns", right_on="_dt_oi",
                        direction="backward", tolerance=pd.Timedelta("2h"),
                    ).sort_values("_orig_idx")
                    oi_s = pd.Series(m_oi["oi_raw"].to_numpy(dtype=float), index=dataframe.index)
                    oi_s = oi_s.where(oi_s > 0.0, np.nan)
                    oi_pct4 = (oi_s / oi_s.shift(4) - 1.0).replace([np.inf, -np.inf], np.nan)
                    oi_pct24 = (oi_s / oi_s.shift(24) - 1.0).replace([np.inf, -np.inf], np.nan)
                    oi_z = ((oi_s - oi_s.rolling(168, min_periods=24).mean()) / oi_s.rolling(168, min_periods=24).std().clip(lower=1e-9)).replace([np.inf, -np.inf], np.nan)
                    oi_c4z = ((oi_pct4 - oi_pct4.rolling(168, min_periods=24).mean()) / oi_pct4.rolling(168, min_periods=24).std().clip(lower=0.002)).replace([np.inf, -np.inf], np.nan)
                    oi_v_mask = oi_s.notna() & (oi_s.notna().rolling(24, min_periods=1).sum() >= min_valid)
                    if not is_bt_op:
                        oi_v_mask = oi_v_mask & oi_pct4.notna() & oi_pct24.notna() & oi_z.notna() & oi_c4z.notna()
                    oi_usd = (oi_s * dataframe["open"]).replace([np.inf, -np.inf], np.nan)
                    out_cols["oi_valid"] = oi_v_mask.astype(float).to_numpy()
                    out_cols["oi_amt"] = oi_s.fillna(0.0).to_numpy(dtype=float)
                    out_cols["oi_usd"] = oi_usd.fillna(0.0).to_numpy(dtype=float)
                    out_cols["oi_pct_4h"] = np.where(oi_v_mask, oi_pct4.fillna(0.0).to_numpy(dtype=float), 0.0)
                    out_cols["oi_pct_24h"] = np.where(oi_v_mask, oi_pct24.fillna(0.0).to_numpy(dtype=float), 0.0)
                    out_cols["oi_zscore_168"] = np.where(oi_v_mask, oi_z.fillna(0.0).to_numpy(dtype=float), 0.0)
                    out_cols["oi_chg4_z168"] = np.where(oi_v_mask, oi_c4z.fillna(0.0).to_numpy(dtype=float), 0.0)
        except Exception as oi_err:
            logger.debug(f"OPEN_INTEREST fallback to neutral 0.0 for {pair}: {oi_err}")
        try:
            pm_df = self.dp.get_pair_dataframe(pair=pair, timeframe="1h", candle_type=CandleType.PREMIUMINDEX)
            if pm_df is not None and (not pm_df.empty) and ("date" in pm_df.columns) and ("close" in pm_df.columns):
                c_pm = pm_df[["date", "close"]].copy()
                c_pm["_dt_pm"] = pd.to_datetime(c_pm["date"], utc=True).astype("datetime64[ns, UTC]")
                c_pm = c_pm[c_pm["_dt_pm"] <= max_dt_utc]
                c_pm["pm_raw"] = pd.to_numeric(c_pm["close"], errors="coerce").replace([np.inf, -np.inf], np.nan)
                c_pm = c_pm.dropna(subset=["pm_raw"]).drop_duplicates(subset=["_dt_pm"], keep="last").sort_values("_dt_pm")
                if len(c_pm) >= 2:
                    m_pm = pd.merge_asof(
                        left_dates, c_pm[["_dt_pm", "pm_raw"]], left_on="_dt_ns", right_on="_dt_pm",
                        direction="backward", tolerance=pd.Timedelta("2h"),
                    ).sort_values("_orig_idx")
                    pm_s = pd.Series(m_pm["pm_raw"].to_numpy(dtype=float), index=dataframe.index)
                    pm_active = pm_s.abs().rolling(24, min_periods=1).max() > 1e-8
                    pm_src = pm_s.fillna(0.0) if is_bt_op else pm_s
                    pm_m4 = pm_src.rolling(4, min_periods=1).mean()
                    pm_z = ((pm_src - pm_src.rolling(168, min_periods=24).mean()) / pm_src.rolling(168, min_periods=24).std().clip(lower=0.00010)).replace([np.inf, -np.inf], np.nan)
                    pm4_z = ((pm_m4 - pm_m4.rolling(168, min_periods=24).mean()) / pm_m4.rolling(168, min_periods=24).std().clip(lower=0.00008)).replace([np.inf, -np.inf], np.nan)
                    pm_v_mask = pm_s.notna() & pm_active & (pm_s.notna().rolling(24, min_periods=1).sum() >= min_valid)
                    if not is_bt_op:
                        pm_v_mask = pm_v_mask & pm_z.notna() & pm4_z.notna()
                    out_cols["prem_valid"] = pm_v_mask.astype(float).to_numpy()
                    out_cols["prem_close"] = np.where(pm_v_mask, pm_s.fillna(0.0).to_numpy(dtype=float), 0.0)
                    out_cols["prem_mean_4h"] = np.where(pm_v_mask, pm_m4.fillna(0.0).to_numpy(dtype=float), 0.0)
                    out_cols["prem_zscore_168"] = np.where(pm_v_mask, pm_z.fillna(0.0).to_numpy(dtype=float), 0.0)
                    out_cols["prem4_zscore_168"] = np.where(pm_v_mask, pm4_z.fillna(0.0).to_numpy(dtype=float), 0.0)
        except Exception as pm_err:
            logger.debug(f"PREMIUMINDEX fallback to neutral 0.0 for {pair}: {pm_err}")
        drop_dup = [c for c in out_cols if c in dataframe.columns]
        if drop_dup:
            dataframe = dataframe.drop(columns=drop_dup)
        return pd.concat([dataframe, pd.DataFrame(out_cols, index=dataframe.index)], axis=1)
    def _load_causal_funding_array(self, target_pair: str, dt_ns: pd.Series, max_dt_utc: pd.Timestamp) -> np.ndarray:
        return self._asof_funding(target_pair, dt_ns, max_dt_utc=max_dt_utc, with_mean3=False)
    def _load_causal_peer_derivs(self, peer: str, dt_ns: pd.Series, max_dt_utc: pd.Timestamp) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        """Strictly causal backward merge of peer OPEN_INTEREST & PREMIUMINDEX for cross-sectional dispersion."""
        n_rows = len(dt_ns)
        nan_arr = np.full(n_rows, np.nan, dtype=float)
        pm_z_arr, pm4_z_arr, oi24_arr = nan_arr.copy(), nan_arr.copy(), nan_arr.copy()
        if n_rows == 0 or (not (hasattr(self, "dp") and self.dp)):
            return pm_z_arr, pm4_z_arr, oi24_arr
        left_d = pd.DataFrame({"_i": np.arange(n_rows), "_dt": dt_ns}).sort_values("_dt")
        def _asof_col(ctype: CandleType, val_col: str) -> pd.Series | None:
            raw = self.dp.get_pair_dataframe(pair=peer, timeframe="1h", candle_type=ctype)
            if raw is None or raw.empty or ("date" not in raw.columns) or (val_col not in raw.columns):
                return None
            c_df = raw[["date", val_col]].copy()
            c_df["_dt_r"] = pd.to_datetime(c_df["date"], utc=True).astype("datetime64[ns, UTC]")
            c_df = c_df[c_df["_dt_r"] <= max_dt_utc]
            c_df["_val"] = pd.to_numeric(c_df[val_col], errors="coerce").replace([np.inf, -np.inf], np.nan)
            c_df = c_df.dropna(subset=["_val"]).drop_duplicates(subset=["_dt_r"], keep="last").sort_values("_dt_r")
            if len(c_df) < 2:
                return None
            mg = pd.merge_asof(left_d, c_df[["_dt_r", "_val"]], left_on="_dt", right_on="_dt_r", direction="backward", tolerance=pd.Timedelta("2h")).sort_values("_i")
            return pd.Series(mg["_val"].to_numpy(dtype=float))
        is_bt_pd = self._is_backtest_mode()
        min_valid = 24 if is_bt_pd else 22
        try:
            pm_s = _asof_col(CandleType.PREMIUMINDEX, "close")
            if pm_s is not None:
                pm_ok = pm_s.notna() & (pm_s.abs().rolling(24, min_periods=1).max() > 1e-8) & (pm_s.notna().rolling(24, min_periods=1).sum() >= min_valid)
                pm_src = pm_s.fillna(0.0) if is_bt_pd else pm_s
                pm_m4 = pm_src.rolling(4, min_periods=1).mean()
                pm_z = ((pm_src - pm_src.rolling(168, min_periods=24).mean()) / pm_src.rolling(168, min_periods=24).std().clip(lower=0.00010)).replace([np.inf, -np.inf], np.nan)
                pm4_z = ((pm_m4 - pm_m4.rolling(168, min_periods=24).mean()) / pm_m4.rolling(168, min_periods=24).std().clip(lower=0.00008)).replace([np.inf, -np.inf], np.nan)
                if not is_bt_pd:
                    pm_ok = pm_ok & pm_z.notna() & pm4_z.notna()
                pm_z_arr, pm4_z_arr = np.where(pm_ok, pm_z.to_numpy(dtype=float), np.nan), np.where(pm_ok, pm4_z.to_numpy(dtype=float), np.nan)
        except Exception as pm_err:
            logger.debug(f"CS peer PREMIUMINDEX fallback for {peer}: {pm_err}")
        try:
            oi_s = _asof_col(CandleType.OPEN_INTEREST, "open_interest_amount")
            if oi_s is not None:
                oi_s = oi_s.where(oi_s > 0.0, np.nan)
                oi_ok = oi_s.notna() & (oi_s.notna().rolling(24, min_periods=1).sum() >= min_valid)
                oi24 = (oi_s / oi_s.shift(24) - 1.0).replace([np.inf, -np.inf], np.nan)
                oi24_arr = np.where(oi_ok, oi24.to_numpy(dtype=float), np.nan)
        except Exception as oi_err:
            logger.debug(f"CS peer OPEN_INTEREST fallback for {peer}: {oi_err}")
        return pm_z_arr, pm4_z_arr, oi24_arr
    def _get_peer_1h_causal(self, peer: str, p_df: DataFrame, p_df4: DataFrame | None, max_dt_utc: pd.Timestamp) -> DataFrame:
        if not hasattr(self, "_peer_1h_cache"):
            self._peer_1h_cache = {}
        if p_df is None or p_df.empty or (not {"date", "close"}.issubset(p_df.columns)):
            return pd.DataFrame()
        cols_p = ["date", "close", "high", "low"] if ("high" in p_df.columns and "low" in p_df.columns) else ["date", "close"]
        wdf = p_df[cols_p].copy()
        wdf["_dt_utc"] = pd.to_datetime(wdf["date"], utc=True)
        wdf = wdf[wdf["_dt_utc"] <= max_dt_utc]
        if wdf.empty:
            return pd.DataFrame()
        if not wdf["_dt_utc"].is_monotonic_increasing:
            wdf = wdf.sort_values("_dt_utc").reset_index(drop=True)
        last_dt = wdf["_dt_utc"].iloc[-1]
        if self._is_backtest_mode():
            ckey = (peer, len(wdf), last_dt)
        else:
            dt4_sig = (len(p_df4), p_df4["date"].iloc[-1]) if (p_df4 is not None and not p_df4.empty and "date" in p_df4.columns) else None
            d_sigs = []
            if hasattr(self, "dp") and self.dp:
                for ct in (CandleType.FUNDING_RATE, CandleType.OPEN_INTEREST, CandleType.PREMIUMINDEX):
                    try:
                        ddf = self.dp.get_pair_dataframe(pair=peer, timeframe="1h", candle_type=ct)
                        d_sigs.append((len(ddf), ddf["date"].iloc[-1]) if (ddf is not None and not ddf.empty and "date" in ddf.columns) else None)
                    except Exception:
                        d_sigs.append(None)
            ckey = (peer, len(wdf), last_dt, dt4_sig, tuple(d_sigs))
        cached = self._peer_1h_cache.get(ckey)
        if cached is not None:
            return cached
        dt_ns = wdf["_dt_utc"].astype("datetime64[ns, UTC]")
        c = pd.to_numeric(wdf["close"], errors="coerce").replace([np.inf, -np.inf], np.nan).to_numpy(dtype=float)
        if len(c) == 0 or (not np.isfinite(c).any()) or (np.nanmax(c) <= 0.0):
            return pd.DataFrame()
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
        bull_4h = np.full(len(c), np.nan, dtype=float)
        bear_4h = np.full(len(c), np.nan, dtype=float)
        if p_df4 is not None and (not p_df4.empty) and {"date", "close", "high", "low"}.issubset(p_df4.columns):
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
                m4 = pd.merge_asof(left1, w4[["date_avail_1h", "mbull_4h", "mbear_4h"]], left_on="_dt", right_on="date_avail_1h", direction="backward").sort_values("_i")
                bull_4h = np.where(is_crypto_peer, m4["mbull_4h"].to_numpy(dtype=float), np.nan)
                bear_4h = np.where(is_crypto_peer, m4["mbear_4h"].to_numpy(dtype=float), np.nan)
        s_c = pd.Series(c)
        ret_12 = (s_c / s_c.shift(12).replace(0.0, np.nan) - 1.0).replace([np.inf, -np.inf], np.nan).to_numpy(dtype=float)
        ret_24 = (s_c / s_c.shift(24).replace(0.0, np.nan) - 1.0).replace([np.inf, -np.inf], np.nan).to_numpy(dtype=float)
        mom_comp = np.where(valid_50, 0.5 * ret_12 + 0.5 * ret_24, np.nan)
        tot12 = s_c.diff().abs().rolling(12).sum().replace(0.0, np.nan)
        er_12 = np.where(valid_50, (s_c.diff(12).abs() / tot12).fillna(0.5).to_numpy(dtype=float), np.nan)
        fr_arr = self._load_causal_funding_array(peer, dt_ns, max_dt_utc)
        fr_m = np.where(valid_50, fr_arr, np.nan)
        pmz_arr, pm4z_arr, oi24_arr = self._load_causal_peer_derivs(peer, dt_ns, max_dt_utc)
        out = pd.DataFrame({
            "bull_1h": bull_1h, "bear_1h": bear_1h, "bull_4h": bull_4h, "bear_4h": bear_4h, "mom_comp": mom_comp, "er_12": er_12, "fr": fr_m,
            "pm_z168": np.where(valid_50, pmz_arr, np.nan), "pm4_z168": np.where(valid_50, pm4z_arr, np.nan), "oi_24h": np.where(valid_50, oi24_arr, np.nan),
        }, index=pd.Index(dt_ns, name="_dt_ns"))
        out = out[~out.index.duplicated(keep="last")]
        if (not self._is_backtest_mode()) and len(self._peer_1h_cache) > 64:
            self._peer_1h_cache.clear()
        self._peer_1h_cache[ckey] = out
        return out
    def _attach_cross_sectional_tensor(self, dataframe: DataFrame, pair: str) -> DataFrame:
        n_rows = len(dataframe)
        fr_cur = dataframe["funding_rate"].to_numpy(dtype=float)
        cs_data = {
            "cs_bull_breadth": np.full(n_rows, 0.50, dtype=float), "cs_bear_breadth": np.full(n_rows, 0.25, dtype=float), "cs_bull_4h": np.full(n_rows, 0.50, dtype=float), "cs_bear_4h": np.full(n_rows, 0.25, dtype=float),
            "cs_er12_mean": np.full(n_rows, 0.30, dtype=float), "cs_mom_rank": np.full(n_rows, 3.5, dtype=float), "cs_mom_pct": np.full(n_rows, 0.50, dtype=float), "cs_active_n": np.full(n_rows, 7.0, dtype=float),
            "cs_median_fr": fr_cur.copy(), "fr_div": np.zeros(n_rows, dtype=float), "cs_prem_rank_pct": np.full(n_rows, 0.50, dtype=float), "cs_prem4_rank_pct": np.full(n_rows, 0.50, dtype=float),
            "cs_oi_chg_pct": np.full(n_rows, 0.50, dtype=float), "cs_prem_valid": np.zeros(n_rows, dtype=float), "cs_oi_valid": np.zeros(n_rows, dtype=float),
        }
        if (not dataframe.empty) and hasattr(self, "dp") and self.dp:
            max_dt_utc = pd.to_datetime(dataframe["date"], utc=True).max()
            try:
                wl = list(self.dp.current_whitelist() or [])
            except Exception as wl_err:
                logger.warning(f"Whitelist lookup failed in _attach_cross_sectional_tensor: {wl_err}")
                wl = []
            if not wl:
                wl = [pair, "BTC/USDT:USDT"]
            peer_frames: Dict[str, DataFrame] = {}
            sig_parts = []
            is_bt_cs = self._is_backtest_mode()
            for p in wl:
                try:
                    pdf = self.dp.get_pair_dataframe(pair=p, timeframe=self.timeframe)
                    pdf4 = self.dp.get_pair_dataframe(pair=p, timeframe=self.informative_timeframe)
                except Exception as p_err:
                    logger.warning(f"Peer dataframe lookup failed for {p}: {p_err}")
                    pdf, pdf4 = None, None
                if pdf is not None and (not pdf.empty) and {"date", "close"}.issubset(pdf.columns):
                    try:
                        p_feat = self._get_peer_1h_causal(p, pdf, pdf4, max_dt_utc)
                    except Exception as peer_err:
                        logger.warning(f"Cross-sectional peer fallback for {p}: {peer_err}")
                        p_feat = pd.DataFrame()
                    if not p_feat.empty:
                        peer_frames[p] = p_feat
                        if is_bt_cs:
                            sig_parts.append((p, len(p_feat), p_feat.index[-1]))
                        else:
                            lrow = tuple(None if pd.isna(v) else round(float(v), 8) for v in p_feat.iloc[-1].to_numpy(dtype=float))
                            sig_parts.append((p, len(p_feat), p_feat.index[-1], lrow))
            if len(peer_frames) >= 3:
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
                    def _al_cs(col: str) -> pd.DataFrame:
                        if is_bt_cs:
                            return pd.DataFrame({p: pf[col].reindex(union_idx) for p, pf in peer_frames.items()})
                        return pd.DataFrame({p: pf[col].reindex(union_idx).ffill(limit=1) for p, pf in peer_frames.items()})
                    bull_mat, bear_mat = _al_cs("bull_1h"), _al_cs("bear_1h")
                    bull4_mat, bear4_mat = _al_cs("bull_4h"), _al_cs("bear_4h")
                    mom_mat, er12_mat, fr_mat = _al_cs("mom_comp"), _al_cs("er_12"), _al_cs("fr")
                    pmz_mat, pm4z_mat, oi24_mat = _al_cs("pm_z168"), _al_cs("pm4_z168"), _al_cs("oi_24h")
                    pm_n_s, oi_n_s = pmz_mat.notna().sum(axis=1), oi24_mat.notna().sum(axis=1)
                    pmz_pct = pmz_mat.rank(axis=1, ascending=True, pct=True).where(pm_n_s >= 3)
                    pm4z_pct = pm4z_mat.rank(axis=1, ascending=True, pct=True).where(pm_n_s >= 3)
                    oi24_pct = oi24_mat.rank(axis=1, ascending=True, pct=True).where(oi_n_s >= 3)
                    summary_df = pd.DataFrame({
                        "cs_active_n": bull_mat.notna().sum(axis=1).astype(float),
                        "cs_bull_breadth": bull_mat.mean(axis=1), "cs_bear_breadth": bear_mat.mean(axis=1),
                        "cs_bull_4h": bull4_mat.mean(axis=1), "cs_bear_4h": bear4_mat.mean(axis=1),
                        "cs_er12_mean": er12_mat.mean(axis=1), "cs_median_fr": fr_mat.median(axis=1),
                    }, index=union_idx)
                    mom_ranks = mom_mat.rank(axis=1, ascending=False, method="min")
                    cached_tensor = {"summary": summary_df, "mom_ranks": mom_ranks, "pmz_pct": pmz_pct, "pm4z_pct": pm4z_pct, "oi24_pct": oi24_pct}
                    if (not is_bt_cs) and len(self._cs_tensor_cache) > 16:
                        self._cs_tensor_cache.clear()
                    self._cs_tensor_cache[t_key] = cached_tensor
                dt_target = pd.Index(pd.to_datetime(dataframe["date"], utc=True).astype("datetime64[ns, UTC]"))
                aligned_sum = cached_tensor["summary"].reindex(dt_target)
                act_n = aligned_sum["cs_active_n"].fillna(6.0).to_numpy(dtype=float)
                cs_data["cs_active_n"] = act_n
                cs_data["cs_bull_breadth"] = aligned_sum["cs_bull_breadth"].fillna(0.50).to_numpy(dtype=float)
                cs_data["cs_bear_breadth"] = aligned_sum["cs_bear_breadth"].fillna(0.25).to_numpy(dtype=float)
                cs_data["cs_bull_4h"] = aligned_sum["cs_bull_4h"].fillna(0.50).to_numpy(dtype=float)
                cs_data["cs_bear_4h"] = aligned_sum["cs_bear_4h"].fillna(0.25).to_numpy(dtype=float)
                cs_data["cs_er12_mean"] = aligned_sum["cs_er12_mean"].fillna(0.30).to_numpy(dtype=float)
                med_fr_arr = aligned_sum["cs_median_fr"].to_numpy(dtype=float)
                med_fr_clean = np.where(np.isnan(med_fr_arr), fr_cur, med_fr_arr)
                cs_data["cs_median_fr"] = med_fr_clean
                cs_data["fr_div"] = fr_cur - med_fr_clean
                if pair in cached_tensor["mom_ranks"].columns:
                    mr_s = cached_tensor["mom_ranks"][pair].reindex(dt_target)
                    cs_data["cs_mom_rank"] = mr_s.fillna(3.5).to_numpy(dtype=float)
                    pct_raw = (mr_s.to_numpy(dtype=float) - 1.0) / np.maximum(1.0, act_n - 1.0)
                    cs_data["cs_mom_pct"] = np.where(np.isfinite(pct_raw), np.clip(pct_raw, 0.0, 1.0), 0.50)
                if pair in cached_tensor["pmz_pct"].columns:
                    pm_s_al, pm4_s_al = cached_tensor["pmz_pct"][pair].reindex(dt_target), cached_tensor["pm4z_pct"][pair].reindex(dt_target)
                    pm_v_al = pm_s_al.notna() & pm4_s_al.notna()
                    cs_data["cs_prem_valid"] = pm_v_al.astype(float).to_numpy(dtype=float)
                    cs_data["cs_prem_rank_pct"] = pm_s_al.fillna(0.50).to_numpy(dtype=float)
                    cs_data["cs_prem4_rank_pct"] = pm4_s_al.fillna(0.50).to_numpy(dtype=float)
                if pair in cached_tensor["oi24_pct"].columns:
                    oi_s_al = cached_tensor["oi24_pct"][pair].reindex(dt_target)
                    cs_data["cs_oi_valid"] = oi_s_al.notna().astype(float).to_numpy(dtype=float)
                    cs_data["cs_oi_chg_pct"] = oi_s_al.fillna(0.50).to_numpy(dtype=float)
        cs_df = pd.DataFrame(cs_data, index=dataframe.index)
        drop_dup = [c for c in cs_df.columns if c in dataframe.columns]
        if drop_dup:
            dataframe = dataframe.drop(columns=drop_dup)
        return pd.concat([dataframe, cs_df], axis=1)
    def _compute_1d_frame(self, raw_1d: DataFrame, target_dtype: Any, max_1h_dt: pd.Timestamp | None = None) -> DataFrame | None:
        req = {"date", "high", "low", "close"}
        if raw_1d is None or raw_1d.empty or len(raw_1d) < 25 or not req.issubset(raw_1d.columns):
            return None
        d = raw_1d[["date", "high", "low", "close"]].copy()
        d["date"] = pd.to_datetime(d["date"], utc=True).astype(target_dtype)
        if max_1h_dt is not None:
            d = d[d["date"] <= max_1h_dt]
        for col in ("high", "low", "close"):
            d[col] = pd.to_numeric(d[col], errors="coerce").replace([np.inf, -np.inf], np.nan)
        d = d.dropna(subset=["high", "low", "close"])
        d = d[d["close"] > 0.0].drop_duplicates(subset=["date"], keep="last").sort_values("date").reset_index(drop=True)
        if len(d) < 25:
            return None
        e20, e50 = ta.EMA(d, timeperiod=20), ta.EMA(d, timeperiod=50)
        e_sec = d["close"].ewm(span=int(self.R3_D1_EMA_SPAN), adjust=False, min_periods=30).mean()
        e_sec_ok = e_sec.notna() & (e_sec > 0.0)
        adx, rsi = ta.ADX(d, timeperiod=14), ta.RSI(d, timeperiod=14)
        e20_s3 = e20.shift(3).replace(0.0, np.nan)
        slp3 = ((e20 - e20_s3) / e20_s3).replace([np.inf, -np.inf], np.nan).fillna(0.0)
        valid = e50.notna() & adx.notna()
        return pd.DataFrame({
            "date": d["date"], "valid": valid.astype(bool),
            "bull": (valid & (d["close"] > e20) & (e20 > e50)).astype(bool),
            "bear": (valid & (d["close"] < e20) & (e20 < e50)).astype(bool),
            "above_ema50": np.where(valid, d["close"] > e50, True).astype(bool),
            "above_ema_sec": np.where(e_sec_ok, d["close"] >= e_sec, True).astype(bool),
            "above_ema20": np.where(valid, d["close"] > e20, True).astype(bool),
            "adx": np.where(valid, adx.fillna(25.0), 25.0).astype(float),
            "rsi": np.where(valid, rsi.fillna(50.0), 50.0).astype(float),
            "ema20_slope3": np.where(valid, slp3, 0.0).astype(float),
        })
    def _merge_causal_1d_macro(self, dataframe: DataFrame, pair: str) -> DataFrame:
        """Strictly causal 1d -> 1h merge via merge_informative_pair(..., ffill=True) with empty/NaN/zero fallback."""
        n = len(dataframe)
        def_cols = {
            "d1_valid": np.zeros(n, dtype=bool), "d1_bull": np.zeros(n, dtype=bool), "d1_bear": np.zeros(n, dtype=bool),
            "d1_above_ema50": np.ones(n, dtype=bool), "d1_above_ema20": np.ones(n, dtype=bool), "d1_above_ema_sec": np.ones(n, dtype=bool),
            "d1_adx": np.full(n, 25.0, dtype=float), "d1_rsi": np.full(n, 50.0, dtype=float),
            "d1_ema20_slope3": np.zeros(n, dtype=float),
            "btc_d1_valid": np.zeros(n, dtype=bool), "btc_d1_bull": np.zeros(n, dtype=bool),
            "btc_d1_bear": np.zeros(n, dtype=bool), "btc_d1_above_ema50": np.ones(n, dtype=bool),
            "btc_d1_slope3": np.zeros(n, dtype=float), "btc_d1_adx": np.full(n, 25.0, dtype=float),
        }
        if n == 0 or ("date" not in dataframe.columns) or not (hasattr(self, "dp") and self.dp):
            return pd.concat([dataframe, pd.DataFrame(def_cols, index=dataframe.index)], axis=1)
        base_dt = pd.DataFrame({"date": pd.to_datetime(dataframe["date"], utc=True).astype("datetime64[ns, UTC]")})
        dt_dtype, max_1h_dt = base_dt["date"].dtype, base_dt["date"].max()
        try:
            raw_1d = self.dp.get_pair_dataframe(pair=pair, timeframe="1d")
            f1d = self._compute_1d_frame(raw_1d, dt_dtype, max_1h_dt=max_1h_dt)
            if f1d is not None:
                m1 = merge_informative_pair(base_dt, f1d, self.timeframe, "1d", ffill=True)
                def_cols["d1_valid"] = m1["valid_1d"].fillna(False).to_numpy(dtype=bool)
                def_cols["d1_bull"] = m1["bull_1d"].fillna(False).to_numpy(dtype=bool)
                def_cols["d1_bear"] = m1["bear_1d"].fillna(False).to_numpy(dtype=bool)
                def_cols["d1_above_ema50"] = m1["above_ema50_1d"].fillna(True).to_numpy(dtype=bool)
                def_cols["d1_above_ema_sec"] = m1["above_ema_sec_1d"].fillna(True).to_numpy(dtype=bool)
                def_cols["d1_above_ema20"] = m1["above_ema20_1d"].fillna(True).to_numpy(dtype=bool)
                def_cols["d1_adx"] = m1["adx_1d"].fillna(25.0).to_numpy(dtype=float)
                def_cols["d1_rsi"] = m1["rsi_1d"].fillna(50.0).to_numpy(dtype=float)
                def_cols["d1_ema20_slope3"] = m1["ema20_slope3_1d"].fillna(0.0).to_numpy(dtype=float)
        except Exception as e:
            logger.warning(f"1d macro fallback for {pair}: {e}")
        try:
            raw_b1d = self.dp.get_pair_dataframe(pair="BTC/USDT:USDT", timeframe="1d")
            fb1d = self._compute_1d_frame(raw_b1d, dt_dtype, max_1h_dt=max_1h_dt)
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
        drop_dup = [c for c in def_cols if c in dataframe.columns]
        if drop_dup:
            dataframe = dataframe.drop(columns=drop_dup)
        return pd.concat([dataframe, pd.DataFrame(def_cols, index=dataframe.index)], axis=1)
    def informative_4h_indicators(self, dataframe: DataFrame, metadata: dict) -> DataFrame:
        ema_20 = ta.EMA(dataframe, timeperiod=20)
        ema_50 = ta.EMA(dataframe, timeperiod=50)
        ema_200 = ta.EMA(dataframe, timeperiod=200)
        adx = ta.ADX(dataframe, timeperiod=14)
        atr = ta.ATR(dataframe, timeperiod=14)
        atr_pct_4h = (atr / dataframe["close"].replace(0.0, np.nan)).fillna(0.015)
        return pd.DataFrame({
            "date": dataframe["date"], "close": dataframe["close"], "ema_20": ema_20, "ema_50": ema_50,
            "ema_200": ema_200, "adx": adx, "atr": atr, "atr_pct_4h": atr_pct_4h,
            "macro_bull_4h": (dataframe["close"] > ema_50) & (ema_50 > ema_200),
            "macro_bear_4h": (dataframe["close"] < ema_50) & (ema_50 < ema_200),
            "ema50_rollover": ema_50 < ema_50.shift(2), "ema50_recovery": ema_50 > ema_50.shift(2),
            "adx_rising": adx > adx.shift(1),
            "macro_bull_4h_adaptive": (dataframe["close"] > ema_50) & (ema_50 > ema_50.shift(3)),
            "macro_bear_4h_adaptive": (dataframe["close"] < ema_50) & (ema_50 < ema_50.shift(3)),
        }, index=dataframe.index)
    def populate_indicators(self, dataframe: DataFrame, metadata: dict) -> DataFrame:
        pair = metadata.get("pair", "")
        tf4 = self.informative_timeframe
        if hasattr(self, "dp") and self.dp and (not dataframe.empty) and ("date" in dataframe.columns):
            base_dt_dtype = dataframe["date"].dtype
            def _valid_ohlc(raw_df: DataFrame | None, min_n: int = 5) -> DataFrame | None:
                if raw_df is None or raw_df.empty or len(raw_df) < min_n:
                    return None
                if not {"date", "high", "low", "close"}.issubset(raw_df.columns):
                    return None
                c_pos = pd.to_numeric(raw_df["close"], errors="coerce")
                if int((c_pos > 0.0).sum()) < min_n:
                    return None
                out_d = raw_df.copy()
                if out_d["date"].dtype != base_dt_dtype:
                    out_d["date"] = pd.to_datetime(out_d["date"], utc=True).astype(base_dt_dtype)
                return out_d
            try:
                inf_4h = _valid_ohlc(self.dp.get_pair_dataframe(pair=pair, timeframe=tf4))
                if inf_4h is not None:
                    inf_4h = self.informative_4h_indicators(inf_4h, metadata)
                    dataframe = merge_informative_pair(dataframe, inf_4h, self.timeframe, tf4, ffill=True)
            except Exception as e:
                logger.warning(f"4h informative fallback for {pair}: {e}")
            try:
                btc_4h = _valid_ohlc(self.dp.get_pair_dataframe(pair="BTC/USDT:USDT", timeframe="4h"))
                if btc_4h is not None:
                    b4_e50, b4_e200 = ta.EMA(btc_4h, timeperiod=50), ta.EMA(btc_4h, timeperiod=200)
                    b4_rsi, b4_adx = ta.RSI(btc_4h, timeperiod=14), ta.ADX(btc_4h, timeperiod=14)
                    btc_4h_slim = pd.DataFrame({
                        "date": btc_4h["date"], "close": btc_4h["close"], "btc_ema_50": b4_e50,
                        "btc_ema_200": b4_e200, "btc_rsi": b4_rsi,
                        "btc_strong_bull": (btc_4h["close"] > b4_e50) & (b4_adx >= 16.5),
                    }, index=btc_4h.index)
                    dataframe = merge_informative_pair(dataframe, btc_4h_slim, self.timeframe, "4h", ffill=True, append_timeframe=False, suffix="btc_4h")
            except Exception as e:
                logger.warning(f"BTC 4h informative fallback for {pair}: {e}")
            try:
                btc_1h = _valid_ohlc(self.dp.get_pair_dataframe(pair="BTC/USDT:USDT", timeframe="1h"))
                if btc_1h is not None:
                    b1_c = pd.to_numeric(btc_1h["close"], errors="coerce").where(lambda s: s > 0.0)
                    b1_ret24 = b1_c.pct_change(24).replace([np.inf, -np.inf], np.nan)
                    b1_log = np.log(b1_c / b1_c.shift(1)).replace([np.inf, -np.inf], np.nan)
                    b1_e168 = ta.EMA(btc_1h, timeperiod=168)
                    b1_ap = (ta.ATR(btc_1h, timeperiod=14) / b1_c).replace([np.inf, -np.inf], np.nan).fillna(0.0)
                    b1_s168 = ((b1_e168 - b1_e168.shift(24)) / b1_e168.shift(24).replace(0.0, np.nan)).replace([np.inf, -np.inf], np.nan).fillna(0.0)
                    btc_1h_slim = pd.DataFrame({
                        "date": btc_1h["date"], "close": btc_1h["close"], "btc_ret_24h": b1_ret24,
                        "btc_ret_1h_log": b1_log, "btc_ret_std_24": b1_log.rolling(24).std(),
                        "btc_ema168_slope24": b1_s168, "btc_rsi_1h": ta.RSI(btc_1h, timeperiod=14),
                        "btc_atr_med672": b1_ap.rolling(window=672, min_periods=168).median().fillna(0.0065),
                        "btc_liq_med672": (pd.to_numeric(btc_1h["volume"], errors="coerce").replace([np.inf, -np.inf], np.nan).clip(lower=0.0) * b1_c.replace([np.inf, -np.inf], np.nan)).rolling(window=672, min_periods=72).median() if "volume" in btc_1h.columns else np.nan,
                    }, index=btc_1h.index)
                    dataframe = merge_informative_pair(dataframe, btc_1h_slim, self.timeframe, "1h", ffill=True, append_timeframe=False, suffix="btc_1h")
            except Exception as e:
                logger.warning(f"BTC 1h informative fallback for {pair}: {e}")
        # Drop unused merge date columns
        drop_dates = [c for c in (f"date_{tf4}", "date_btc_4h", "date_btc_1h") if c in dataframe.columns]
        if drop_dates:
            dataframe = dataframe.drop(columns=drop_dates)
        ind_cols: Dict[str, Any] = {}
        mbull_col = f"macro_bull_4h_{tf4}"
        mbear_col = f"macro_bear_4h_{tf4}"
        for col in (
            mbull_col, mbear_col,
            f"macro_bull_4h_adaptive_{tf4}", f"macro_bear_4h_adaptive_{tf4}",
            f"ema50_rollover_{tf4}", f"ema50_recovery_{tf4}", f"adx_rising_{tf4}",
        ):
            if col not in dataframe.columns:
                ind_cols[col] = False
        fallbacks = (
            ("btc_ret_std_24_btc_1h", 0.01), (f"adx_{tf4}", 25.0), ("btc_strong_bull_btc_4h", True),
            (f"close_{tf4}", dataframe["close"]), (f"ema_20_{tf4}", dataframe["close"]),
            (f"ema_50_{tf4}", dataframe["close"]), (f"ema_200_{tf4}", dataframe["close"]),
            (f"atr_{tf4}", 0.0), ("close_btc_4h", dataframe["close"]),
            ("btc_ema_50_btc_4h", dataframe["close"]), ("btc_ema_200_btc_4h", dataframe["close"]),
            ("btc_rsi_btc_4h", 50.0), ("btc_ret_24h_btc_1h", 0.0), ("btc_ret_1h_log_btc_1h", 0.0),
            ("close_btc_1h", dataframe["close"]), ("btc_rsi_1h_btc_1h", 50.0), ("btc_ema168_slope24_btc_1h", 0.0),
        )
        for fname, fval in fallbacks:
            if fname not in dataframe.columns:
                ind_cols[fname] = fval
        close_s = dataframe["close"]
        high_s = dataframe["high"]
        low_s = dataframe["low"]
        open_s = dataframe["open"]
        vol_s = dataframe["volume"]
        ema_9 = ta.EMA(dataframe, timeperiod=9)
        ema_21 = ta.EMA(dataframe, timeperiod=21)
        ema_50 = ta.EMA(dataframe, timeperiod=50)
        ema_168 = ta.EMA(dataframe, timeperiod=168)
        ema_200 = ta.EMA(dataframe, timeperiod=200)
        ema168_slope24 = ((ema_168 - ema_168.shift(24)) / ema_168.shift(24).replace(0.0, np.nan)).replace([np.inf, -np.inf], np.nan).fillna(0.0)
        dc72_hi = high_s.rolling(window=72, min_periods=12).max()
        dc72_lo = low_s.rolling(window=72, min_periods=12).min()
        dc72_pos = ((close_s - dc72_lo) / (dc72_hi - dc72_lo + 1e-12)).fillna(0.5)
        rsi = ta.RSI(dataframe, timeperiod=14)
        atr = ta.ATR(dataframe, timeperiod=14)
        atr_pct = (atr / close_s.replace(0.0, np.nan)).fillna(0.0)
        if "btc_atr_med672_btc_1h" in dataframe.columns:
            btc_atr_med672_s = dataframe["btc_atr_med672_btc_1h"]
        else:
            btc_atr_med672_s = atr_pct.rolling(window=672, min_periods=24).median().fillna(0.0065)
            ind_cols["btc_atr_med672_btc_1h"] = btc_atr_med672_s
        atr4_col = f"atr_pct_4h_{tf4}"
        atr4_fb = (atr_pct * 2.0).clip(lower=0.002)
        if atr4_col in dataframe.columns:
            atr_pct_4h = dataframe[atr4_col].fillna(atr4_fb)
            dataframe[atr4_col] = atr_pct_4h
        else:
            atr_pct_4h = atr4_fb
            ind_cols[atr4_col] = atr_pct_4h
        atr_pct_pctile_672 = atr_pct.rolling(window=672, min_periods=48).rank(pct=True).fillna(0.5)
        atr_pct_med168 = atr_pct.rolling(window=168, min_periods=1).median().fillna(0.0)
        atr_pct_med672 = atr_pct.rolling(window=672, min_periods=24).median().fillna(0.010)
        rel_vol_672 = (atr_pct_med672 / btc_atr_med672_s.replace(0.0, np.nan).fillna(0.0065).clip(lower=0.0015)).fillna(1.0)
        pair_liq_med672 = (vol_s.replace([np.inf, -np.inf], np.nan).clip(lower=0.0) * close_s.replace([np.inf, -np.inf], np.nan).clip(lower=0.0)).rolling(window=672, min_periods=72).median()
        if "btc_liq_med672_btc_1h" in dataframe.columns:
            btc_liq_safe = pd.to_numeric(dataframe["btc_liq_med672_btc_1h"], errors="coerce").replace([np.inf, -np.inf], np.nan).where(lambda s: s > 0.0)
            rel_liq_vs_btc_672 = (pair_liq_med672 / btc_liq_safe).replace([np.inf, -np.inf], np.nan).fillna(1.0)
        else:
            rel_liq_vs_btc_672 = pd.Series(1.0, index=dataframe.index)
        close_btc_1h_s = dataframe["close_btc_1h"] if "close_btc_1h" in dataframe.columns else close_s
        btc_ret_6h = close_btc_1h_s.pct_change(6).replace([np.inf, -np.inf], np.nan).fillna(0.0)
        bollinger = qtpylib.bollinger_bands(qtpylib.typical_price(dataframe), window=20, stds=2.0)
        bb_lower = bollinger["lower"]
        bb_mid = bollinger["mid"]
        bb_upper = bollinger["upper"]
        bb_width_raw = ((bb_upper - bb_lower) / bb_mid.replace(0.0, np.nan)).replace([np.inf, -np.inf], np.nan)
        bb_width_ema = bb_width_raw.ewm(span=20).mean().replace([np.inf, -np.inf], np.nan).fillna(0.0)
        bb_width = bb_width_raw.fillna(0.0)
        keltner = qtpylib.keltner_channel(dataframe, window=20, atrs=1.5)
        kc_lower = keltner["lower"]
        kc_upper = keltner["upper"]
        in_squeeze = (bb_lower > kc_lower) & (bb_upper < kc_upper)
        was_in_squeeze = in_squeeze.shift(1).rolling(5).max() > 0
        sq_s3 = in_squeeze.shift(1).rolling(3).sum() >= 3
        sq_fired = (~in_squeeze) & sq_s3 & was_in_squeeze
        sq_ft3 = sq_fired | (sq_fired.shift(1) & (close_s > close_s.shift(1))) | (sq_fired.shift(2) & (close_s > close_s.shift(1)))
        sq_s2_dn = in_squeeze.shift(1).rolling(2).sum() >= 2
        sq_fired_dn = (~in_squeeze) & sq_s2_dn & was_in_squeeze
        sq_dn_step = close_s < close_s.shift(1)
        sq_dn_f12 = (sq_fired_dn.shift(1) | sq_fired_dn.shift(2)) & sq_dn_step
        sq_dn_f3 = sq_fired_dn.shift(3) & sq_dn_step
        sq_ft_dn3 = sq_fired_dn | sq_dn_f12 | sq_dn_f3
        donchian_mid = (high_s.rolling(20).max() + low_s.rolling(20).min()) / 2.0
        sma_20 = close_s.rolling(20).mean()
        delta = close_s - (donchian_mid + sma_20) / 2.0
        slope = talib.LINEARREG_SLOPE(delta.fillna(0.0).values, timeperiod=20)
        sq_mom = pd.Series(slope, index=dataframe.index).fillna(0.0)
        mom_up = (sq_mom > 0) & (sq_mom > sq_mom.shift(1))
        mom_dn = (sq_mom < 0) & (sq_mom < sq_mom.shift(1))
        c_pos = close_s.where(close_s > 0.0, np.nan)
        ret_1h_log = np.log(c_pos / c_pos.shift(1)).replace([np.inf, -np.inf], np.nan).fillna(0.0)
        ret_24h = ((c_pos - c_pos.shift(24)) / c_pos.shift(24)).replace([np.inf, -np.inf], np.nan).fillna(0.0)
        if "BTC" not in pair and "btc_ret_1h_log_btc_1h" in dataframe.columns:
            btc_ret_1h = dataframe["btc_ret_1h_log_btc_1h"].fillna(0.0)
            cov = ret_1h_log.ewm(span=36).cov(btc_ret_1h)
            var_btc = btc_ret_1h.ewm(span=36).var()
            beta_btc = (cov / (var_btc + 1e-9)).clip(lower=0.20, upper=2.50).fillna(1.0)
            btc_ret_24h_s = dataframe["btc_ret_24h_btc_1h"] if "btc_ret_24h_btc_1h" in dataframe.columns else 0.0
            delta_rs = ret_24h - beta_btc * btc_ret_24h_s
            delta_rs_ema = delta_rs.ewm(span=12).mean()
            btc_corr_336 = ret_1h_log.rolling(window=336, min_periods=72).corr(btc_ret_1h).fillna(0.0)
            btc_corr_672 = ret_1h_log.rolling(window=672, min_periods=168).corr(btc_ret_1h).fillna(0.0)
        else:
            beta_btc = 1.0
            delta_rs = 0.0
            delta_rs_ema = 0.0
            btc_corr_336 = 1.0
            btc_corr_672 = 1.0
        stoch = ta.STOCH(dataframe, fastk_period=14, slowk_period=3, slowd_period=3)
        vol_mean_20 = vol_s.rolling(window=20).mean()
        is_green = close_s > open_s
        is_red = close_s < open_s
        body_size = (close_s - open_s).abs()
        lower_wick = np.minimum(open_s, close_s) - low_s
        upper_wick = high_s - np.maximum(open_s, close_s)
        support_level_20 = low_s.rolling(window=20).min()
        high_20_prev = high_s.rolling(window=20).max().shift(1)
        imp_dn_4b = (close_s.pct_change(4).fillna(0.0) <= -0.018).rolling(6).max().fillna(0) > 0
        imp_up_15 = (close_s.pct_change(4).fillna(0.0) >= 0.015).rolling(6).max().fillna(0) > 0
        abs_diff_1h = close_s.diff().abs()
        er12_denom = abs_diff_1h.rolling(12).sum().replace(0.0, np.nan)
        er24_denom = abs_diff_1h.rolling(24).sum().replace(0.0, np.nan)
        er_12 = ((close_s - close_s.shift(12)).abs() / er12_denom).fillna(0.0)
        er_24 = ((close_s - close_s.shift(24)).abs() / er24_denom).fillna(0.0)
        ser_12 = ((close_s - close_s.shift(12)) / er12_denom).fillna(0.0)
        taker_sell_vol = (is_red == True) & (vol_s > vol_mean_20 * 1.15)
        bar_rng_1h = (high_s - low_s).replace(0.0, np.nan)
        h1_body_ret = ((close_s - open_s) / open_s.replace(0.0, np.nan)).replace([np.inf, -np.inf], np.nan).fillna(0.0)
        h1_up_wick = ((high_s - np.maximum(open_s, close_s)) / bar_rng_1h).clip(0.0, 1.0).fillna(0.0)
        h1_lo_wick = ((np.minimum(open_s, close_s) - low_s) / bar_rng_1h).clip(0.0, 1.0).fillna(0.0)
        h1_close_loc = ((close_s - low_s) / bar_rng_1h).clip(0.0, 1.0).fillna(0.5)
        h1_vol_ma20 = vol_s.rolling(window=20, min_periods=1).mean().replace(0.0, np.nan)
        h1_vol_ratio = (vol_s / h1_vol_ma20).clip(0.0, 4.0).fillna(1.0)
        h1_micro_lh = ((high_s < high_s.shift(1)) & (close_s < close_s.shift(1)) & (close_s < open_s)).astype(np.int8)
        h1_micro_hl = ((low_s > low_s.shift(1)) & (close_s > close_s.shift(1)) & (close_s > open_s)).astype(np.int8)
        ind_cols.update({
            "h1_body_ret": h1_body_ret, "h1_up_wick": h1_up_wick, "h1_lo_wick": h1_lo_wick,
            "h1_close_loc": h1_close_loc, "h1_vol_ratio": h1_vol_ratio,
            "h1_micro_lh": h1_micro_lh, "h1_micro_hl": h1_micro_hl,
            "ema_9": ema_9, "ema_21": ema_21, "ema_50": ema_50, "ema_168": ema_168, "ema_200": ema_200,
            "ema168_slope24": ema168_slope24, "dc72_pos": dc72_pos, "rsi": rsi, "atr": atr,
            "atr_pct": atr_pct, "atr_pct_4h": atr_pct_4h, "atr_pct_pctile_672": atr_pct_pctile_672,
            "atr_pct_med168": atr_pct_med168, "atr_pct_med672": atr_pct_med672, "rel_vol_672": rel_vol_672, "rel_liq_vs_btc_672": rel_liq_vs_btc_672,
            "btc_ret_6h": btc_ret_6h, "bb_lowerband": bb_lower, "bb_middleband": bb_mid, "bb_upperband": bb_upper,
            "bb_width": bb_width, "bb_width_ema": bb_width_ema, "kc_lowerband": kc_lower, "kc_upperband": kc_upper,
            "in_squeeze": in_squeeze, "squeeze_followthrough_3": sq_ft3, "squeeze_followthrough_down_3": sq_ft_dn3,
            "mom_expanding_up": mom_up, "mom_expanding_down": mom_dn, "beta_btc": beta_btc,
            "delta_rs": delta_rs, "delta_rs_ema": delta_rs_ema, "btc_corr_336": btc_corr_336,
            "btc_corr_672": btc_corr_672, "slowk": stoch["slowk"], "slowd": stoch["slowd"],
            "volume_mean_20": vol_mean_20, "is_green": is_green, "is_red": is_red, "body_size": body_size,
            "lower_wick": lower_wick, "upper_wick": upper_wick, "support_level_20": support_level_20,
            "high_20_prev": high_20_prev, "imp_dn_4b": imp_dn_4b, "imp_up_15": imp_up_15,
            "er_12": er_12, "er_24": er_24, "ser_12": ser_12, "taker_sell_volume_surge": taker_sell_vol,
        })
        drop_dup = [c for c in ind_cols if c in dataframe.columns]
        if drop_dup:
            dataframe = dataframe.drop(columns=drop_dup)
        dataframe = pd.concat([dataframe, pd.DataFrame(ind_cols, index=dataframe.index)], axis=1)
        dataframe = self._merge_causal_funding(dataframe, pair)
        dataframe = self._merge_causal_oi_premium(dataframe, pair)
        dataframe = self._attach_cross_sectional_tensor(dataframe, pair)
        dataframe = self._merge_causal_1d_macro(dataframe, pair)
        dataframe = dataframe.copy()
        dates = pd.to_datetime(dataframe["date"]).dt.to_pydatetime()
        self._candle_arrays[pair] = {k: dataframe[k].to_numpy(dtype=float) for k in ("close", "high", "low", "atr_pct")}
        c_s = dataframe["close"].astype(float)
        cache_cols: Dict[str, Any] = {"idx": np.arange(len(dataframe), dtype=int)}
        for k, col, dft in self._CANDLE_FLOAT_SPEC:
            cache_cols[k] = dataframe[col].astype(float).fillna(dft).to_numpy(dtype=float)
        for k in ("ema_9", "ema_21", "ema_50", "ema_200", "bb_middleband"):
            cache_cols[k] = dataframe[k].astype(float).fillna(c_s).to_numpy(dtype=float)
        cache_cols["bb_upperband"] = dataframe["bb_upperband"].astype(float).fillna(c_s * 1.02).to_numpy(dtype=float)
        cache_cols["bb_lowerband"] = dataframe["bb_lowerband"].astype(float).fillna(c_s * 0.98).to_numpy(dtype=float)
        cache_cols["adx_4h"] = dataframe[f"adx_{tf4}"].astype(float).fillna(25.0).to_numpy(dtype=float)
        cache_cols["ema_20_4h"] = dataframe[f"ema_20_{tf4}"].astype(float).fillna(c_s).to_numpy(dtype=float)
        cache_cols["atr_4h"] = dataframe[f"atr_{tf4}"].astype(float).fillna(dataframe["atr"].astype(float).fillna(0.0) * 2.0).to_numpy(dtype=float)
        cache_cols["macro_bull_4h"] = dataframe[mbull_col].fillna(False).astype(bool).to_numpy(dtype=bool)
        cache_cols["macro_bear_4h"] = dataframe[mbear_col].fillna(False).astype(bool).to_numpy(dtype=bool)
        cache_cols["btc_strong_bull_4h"] = dataframe["btc_strong_bull_btc_4h"].fillna(True).astype(bool).to_numpy(dtype=bool)
        cache_cols["adx_rising_4h"] = dataframe[f"adx_rising_{tf4}"].fillna(False).astype(bool).to_numpy(dtype=bool)
        for k, col, dft in self._CANDLE_BOOL_SPEC:
            cache_cols[k] = dataframe[col].fillna(dft).astype(bool).to_numpy(dtype=bool)
        for k, col, dft in self._CANDLE_INT_SPEC:
            cache_cols[k] = dataframe[col].fillna(dft).astype(int).to_numpy(dtype=int)
        self._candle_cache[pair] = dict(zip(dates, pd.DataFrame(cache_cols).to_dict("records")))
        return dataframe
    def populate_entry_trend(self, dataframe: DataFrame, metadata: dict) -> DataFrame:
        dataframe = dataframe.copy()
        tf4 = self.informative_timeframe
        entry_init = pd.DataFrame({"enter_long": 0, "enter_short": 0, "enter_tag": ""}, index=dataframe.index)
        drop_e = [c for c in ("enter_long", "enter_short", "enter_tag") if c in dataframe.columns]
        if drop_e:
            dataframe = dataframe.drop(columns=drop_e)
        dataframe = pd.concat([dataframe, entry_init], axis=1)
        g_thr = float(getattr(self, "KNOB_GLOBAL_THRESH_SCALE", 1.0) or 1.0)
        fz168 = dataframe["fr_zscore_168"] / g_thr if abs(g_thr - 1.0) > 1e-6 else dataframe["fr_zscore_168"]
        fz336 = dataframe["fr_zscore_336"] / g_thr if abs(g_thr - 1.0) > 1e-6 else dataframe["fr_zscore_336"]
        # Symmetric Velocity Shock & 4H Rollover/Recovery Shields
        btc_std_24 = dataframe["btc_ret_std_24_btc_1h"].fillna(0.01)
        btc_velocity_shock = (dataframe["btc_ret_1h_log_btc_1h"] < (-2.1 * btc_std_24)) & (dataframe["btc_rsi_1h_btc_1h"] < 40.0)
        btc_up_velocity_shock = (dataframe["btc_ret_1h_log_btc_1h"] > (2.1 * btc_std_24)) & (dataframe["btc_rsi_1h_btc_1h"] > 60.0)
        ema50_rollover_4h = dataframe[f"ema50_rollover_{tf4}"] == True
        ema50_recovery_4h = dataframe[f"ema50_recovery_{tf4}"] == True
        dying_bull_rollover_4h = ema50_rollover_4h & (dataframe[f"adx_{tf4}"] < 25.0)
        dying_bear_recovery_4h = ema50_recovery_4h & (dataframe[f"adx_{tf4}"] < 25.0)
        adx_4h_adx = dataframe[f"adx_{tf4}"] / float(self.KNOB_ADX_GATE_SCALE)
        adx_4h_s = adx_4h_adx / g_thr
        regime_euphoria_long = (fz168 > 2.20) & (dataframe["funding_rate"] > 0.00025)
        cooling_bull_contango = (
            (dataframe["funding_rate"] > 0.00045)
            & (dataframe["funding_rate"] <= 0.00120)
            & (fz168 <= 0.30)
            & (dataframe["ema168_slope24"] >= 0.008)
        )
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
        uncrowded_squeeze_funding = (dataframe["funding_rate"] > 0.0) & (dataframe["funding_rate"] <= 0.00030) & (~regime_euphoria_long)
        uncrowded_rs_funding = (dataframe["funding_rate"] >= -0.00005) & (dataframe["funding_rate"] <= 0.00038) & (~regime_euphoria_long)
        # BTC 4H Structural Alignment
        btc_structural_bull_4h = (dataframe["close_btc_4h"] > dataframe["btc_ema_50_btc_4h"]) & (dataframe["btc_ema_50_btc_4h"] > dataframe["btc_ema_200_btc_4h"])
        btc_structural_bear_4h = (dataframe["close_btc_4h"] < dataframe["btc_ema_50_btc_4h"]) & (dataframe["btc_ema_50_btc_4h"] < dataframe["btc_ema_200_btc_4h"])
        bull_transition_hp = (
            (dataframe[f"macro_bull_4h_adaptive_{tf4}"] == True)
            & (dataframe["close"] > dataframe["ema_200"])
            & btc_structural_bull_4h
            & (dataframe[f"adx_rising_{tf4}"] == True)
        )
        bear_transition_hp = (
            (dataframe[f"macro_bear_4h_adaptive_{tf4}"] == True)
            & (dataframe["close"] < dataframe["ema_200"])
            & btc_structural_bear_4h
        )
        mbull4_u = dataframe[f"macro_bull_4h_{tf4}"] == True
        mbear4_u = dataframe[f"macro_bear_4h_{tf4}"] == True
        bull_regime_ok = mbull4_u | bull_transition_hp
        bear_regime_ok = mbear4_u | bear_transition_hp
        btc_waterfall_ok = is_gold_u | (dataframe["btc_ret_6h"] > -0.020) | (dataframe["delta_rs"] > 0.025)
        er_12 = dataframe["er_12"]
        er_24 = dataframe["er_24"]
        ser_12 = dataframe["ser_12"]
        long_shields_ok = (is_gold_u | (~btc_velocity_shock)) & (~dying_bull_rollover_4h) & healthy_long_contango & btc_waterfall_ok
        cross_up = qtpylib.crossed_above(dataframe["slowk"], dataframe["slowd"])
        cross_dn = qtpylib.crossed_below(dataframe["slowk"], dataframe["slowd"])
        # Upper-BB Crowded Fade + Lower-BB Pullback
        cs_fr_mania = (dataframe["funding_rate"] >= 0.00013) & (dataframe["fr_div"] >= 0.00005) & (dataframe["cs_bull_4h"] < 0.85)
        scf_static_regime = (~is_gold_u) & ((dataframe["funding_rate"] >= 0.00022) | cs_fr_mania)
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
        short_crowded_fade = scf_static | (scf_zs_regime & scf_zs_osc & scf_zs_turn & scf_zs_flow)
        lbb_gate = np.where(is_bench_u, ((fz168 <= -1.60) | (fz336 <= -1.80)) & (dataframe["funding_rate"] <= 0.00001), (fz168 <= -0.58) & (dataframe["funding_rate"] <= 0.00025))
        btc_m4_lbb = (dataframe["close_btc_4h"] > dataframe["btc_ema_50_btc_4h"]) & (dataframe["btc_rsi_btc_4h"] > 48.0)
        lbb_sw_regime = is_alt_u & btc_m4_lbb & healthy_long_contango & (~ema50_rollover_4h) & (adx_4h_s >= 20.0)
        lbb_sw_slope = (dataframe["ema168_slope24"] >= 0.005) & ((dataframe["ema168_slope24"] >= 0.009) | (dataframe["dc72_pos"] >= 0.30))
        lbb_sw_er_ok = (er_12 >= 0.16) & (~((er_24 < 0.165) & (dataframe[f"adx_rising_{tf4}"] != True)))
        lbb_sawtooth = lbb_sw_regime & lbb_sw_slope & lbb_sw_er_ok
        lbb_hype_fr = (bc672_u < 0.70) & (rv_u >= 2.00) & (dataframe["atr_pct_med672"] >= 0.0135) & (dataframe["funding_rate"] <= 0.00010)
        lbb_cond = lbb_gate | lbb_hype_fr | lbb_sawtooth
        long_bb_pb_regime = bull_regime_ok & (~btc_velocity_shock) & (~ema50_rollover_4h)
        long_bb_pb_loc = lbb_cond & (dataframe["close"] > dataframe["ema_200"]) & (dataframe["dc72_pos"] >= 0.12) & (dataframe["low"] <= dataframe["bb_lowerband"] * 1.004)
        long_bb_pb = long_bb_pb_regime & long_bb_pb_loc & (dataframe["rsi"] <= 43.0) & (dataframe["is_green"] == True) & (dataframe["ema168_slope24"] >= 0.005) & (dataframe["volume"] > dataframe["volume_mean_20"] * 0.72)
        flat_weekly_dc72_trap = (dataframe["ema168_slope24"] < 0.0025) & (dataframe["dc72_pos"] < 0.25) & (er_12 < 0.10)
        alt_sawtooth_weekly_trap = (er_24 < 0.08) & (dataframe["ema168_slope24"] < 0.012)
        # ENGINE 1: Universal Structural Bull Value Pullback
        is_leader_lp = (bc672_u < 0.56) & (rv_u >= 1.65)
        is_hype_dip = is_leader_lp | ((bc672_u < 0.70) & (rv_u >= 2.15) & (dataframe["atr_pct_med672"] >= 0.0138) & (dataframe["ema168_slope24"] >= 0.004) & (er_24 >= 0.10))
        is_decoupled_mom = (bc672_u < 0.70) & (rv_u >= 1.95) & (dataframe["ema168_slope24"] >= 0.015) & (adx_4h_s >= 28.0)
        strong_bull = bull_regime_ok & (adx_4h_s >= 24.0) & (dataframe["ema_50"] > dataframe["ema_200"]) & (dataframe["close"] > dataframe["ema_200"])
        t3b_u = ((dataframe["low"] <= dataframe["ema_21"] * 1.005) | (dataframe["low"] <= dataframe["bb_middleband"])).rolling(3).max() > 0
        # Gold branch
        lp_gold_r1 = ((dataframe["close"] <= dataframe["ema_21"] * 1.0105) | (dataframe["low"] <= dataframe["bb_middleband"]) | ((adx_4h_s >= 22.0) & (dataframe["close"] > dataframe["ema_200"]) & t3b_u))
        lp_gold_r2 = is_gold_u & bull_regime_ok & long_shields_ok & (adx_4h_s > 22.0) & lp_gold_r1
        lp_gold_loc = (dataframe["close"] <= dataframe["ema_21"] * 1.0135) & (dataframe["close"] >= dataframe["ema_50"] * 0.990) & (dataframe["slowk"] < 55.0) & ((dataframe["is_green"] == True) | (dataframe["lower_wick"] > dataframe["body_size"] * 0.68))
        lp_gold_1 = lp_gold_r2 & lp_gold_loc & (dataframe["rsi"] >= 43.0) & (dataframe["rsi"] <= 63.0) & cross_up & (dataframe["volume"] > dataframe["volume_mean_20"] * 0.68)
        lp_gold2_reg = is_gold_u & bull_regime_ok & long_shields_ok & (adx_4h_s >= 22.0)
        lp_gold2_loc = (dataframe["ema_50"] > dataframe["ema_200"]) & (dataframe["close"] > dataframe["ema_200"]) & ((dataframe["low"] <= dataframe["ema_21"] * 1.006) | (dataframe["low"] <= dataframe["bb_middleband"])) & (dataframe["close"] <= dataframe["ema_21"] * 1.0135) & (dataframe["close"] >= dataframe["ema_50"])
        lp_gold2_loc2 = (dataframe["slowk"] < 48.0) & (dataframe["slowk"] > dataframe["slowd"]) & (dataframe["slowk"] > dataframe["slowk"].shift(1))
        lp_gold2_osc = (dataframe["rsi"] >= 44.0) & (dataframe["rsi"] <= 66.0) & (dataframe["is_green"] == True)
        lp_gold = lp_gold_1 | (lp_gold2_reg & lp_gold2_loc & lp_gold2_loc2 & lp_gold2_osc & (dataframe["volume"] > dataframe["volume_mean_20"] * 0.65))
        # Benchmark branch
        bench_sawtooth = (er_24 < 0.13) & ((dataframe[f"adx_rising_{tf4}"] != True) | (er_24 < 0.035))
        cs_er_chop_blk = (er_24 < 0.08) & (dataframe["cs_er12_mean"] < 0.18)
        lp_bench_reg = is_bench_u & bull_regime_ok & long_shields_ok & (adx_4h_s > 21.5) & (~bench_sawtooth) & (~flat_weekly_dc72_trap)
        lp_bench_loc = ((dataframe["close"] <= dataframe["ema_21"] * 1.0100) | (dataframe["low"] <= dataframe["bb_middleband"])) & (dataframe["close"] <= dataframe["ema_21"] * 1.0135) & (dataframe["close"] >= dataframe["ema_50"] * 0.990) & (dataframe["slowk"] < 54.5)
        lp_bench_loc2 = (dataframe["is_green"] == True) | (dataframe["lower_wick"] > dataframe["body_size"] * 0.68)
        lp_bench_osc = (dataframe["rsi"] >= 43.0) & (dataframe["rsi"] <= 63.0) & cross_up & (~cs_er_chop_blk)
        lp_bench = lp_bench_reg & lp_bench_loc & lp_bench_loc2 & lp_bench_osc & (dataframe["volume"] > dataframe["volume_mean_20"] * 0.70)
        # Alt branch
        btc_m4_ok = (dataframe["close_btc_4h"] > dataframe["btc_ema_50_btc_4h"]) & (dataframe["btc_rsi_btc_4h"] > 48.0)
        hv_lead_ok = (is_leader_lp & (dataframe["ema168_slope24"] >= 0.015)) | ((is_hype_dip | is_decoupled_mom) & (dataframe["cs_mom_pct"] <= 0.45) & (dataframe["ema168_slope24"] >= 0.015))
        lag_gate_u = hv_lead_ok | btc_m4_ok
        bb_mid_hammer_u = (~is_leader_lp) & (rv_u >= 1.48) & (bc672_u >= 0.66) & (dataframe["low"] <= dataframe["bb_middleband"]) & (dataframe["is_green"] == True) & (dataframe["close"] <= dataframe["ema_21"] * 1.0280)
        dip_hype_zone = (dataframe["close"] <= dataframe["ema_21"] * 1.0120) | (dataframe["close"] <= dataframe["ema_21"] + 0.45 * dataframe["atr"]) | (dataframe["low"] <= dataframe["bb_middleband"])
        dip_std_touch = (dataframe["close"] <= dataframe["ema_21"] * 1.0100) | (dataframe["low"] <= dataframe["bb_middleband"]) | (strong_bull & t3b_u)
        dip_std_zone = (dip_std_touch & (dataframe["close"] <= dataframe["ema_21"] * 1.0135)) | bb_mid_hammer_u
        dip_alt = np.where(is_hype_dip, dip_hype_zone, dip_std_zone)
        adx_pb_alt = np.where((bc672_u >= 0.78) & (rv_u < 1.85), 21.0, 20.0)
        sk_pb_alt = np.where((~is_hype_dip) & (dataframe["ema168_slope24"] >= 0.012) & (dataframe["dc72_pos"] >= 0.35) & (fz168 <= 0.35), 65.0, 55.0)
        is_struct_hype_lp = (dataframe["atr_pct_med672"] >= 0.0145) & (rv_u >= 1.95) & (bc672_u < 0.68)
        kauf_hype_ok = is_struct_hype_lp & ((er_24 >= 0.10) | (dataframe["rsi"] >= 45.0))
        kauf_std_ok = (~flat_weekly_dc72_trap) & (~alt_sawtooth_weekly_trap)
        kauf_alt_ok = (kauf_hype_ok | kauf_std_ok) & (~cs_er_chop_blk)
        lp_alt_base_reg = is_alt_u & bull_regime_ok & long_shields_ok & kauf_alt_ok & (adx_4h_s > adx_pb_alt) & (dataframe["rsi"] <= np.where(strong_bull, 67.0, 63.0))
        lp_alt_base_loc = dip_alt & (dataframe["close"] >= dataframe["ema_50"] * 0.990) & (dataframe["slowk"] < sk_pb_alt) & ((dataframe["is_green"] == True) | (dataframe["lower_wick"] > dataframe["body_size"] * 0.68))
        lp_alt_base = lp_alt_base_reg & lp_alt_base_loc & (dataframe["rsi"] >= np.where((bc672_u >= 0.76) & (rv_u >= 1.55) & (rv_u <= 1.95), 44.0, 43.0)) & cross_up & (dataframe["volume"] > dataframe["volume_mean_20"] * 0.70) & lag_gate_u
        lp_rs_gate = is_hype_dip | (rv_u <= 1.82) | ((dataframe["btc_strong_bull_btc_4h"] == True) & (dataframe["ema168_slope24"] >= 0.012) & (fz168 <= 0.50))
        lp_alt_rs_reg = is_alt_u & strong_bull & long_shields_ok & kauf_alt_ok & (dataframe["close"] <= np.where(is_hype_dip, dataframe["close"], dataframe["ema_21"] * 1.0135))
        lp_alt_rs_loc = ((dataframe["low"] <= dataframe["ema_21"] * 1.006) | (dataframe["low"] <= dataframe["bb_middleband"])) & (dataframe["close"] >= dataframe["ema_50"]) & (dataframe["slowk"] < 53.0) & (dataframe["slowk"] > dataframe["slowd"]) & (dataframe["slowk"] > dataframe["slowk"].shift(1))
        lp_alt_rs_osc = (dataframe["delta_rs"] > 0.015) & (dataframe["rsi"] >= 45.0) & (dataframe["rsi"] <= 67.0) & (dataframe["is_green"] == True)
        lp_alt_rs = lp_alt_rs_reg & lp_alt_rs_loc & lp_alt_rs_osc & (dataframe["volume"] > dataframe["volume_mean_20"] * 0.70) & lag_gate_u & lp_rs_gate
        lp_alt_rec_reg = is_alt_u & bull_regime_ok & long_shields_ok & kauf_alt_ok & (adx_4h_s >= 23.0)
        lp_alt_rec_loc = (dataframe["ema_50"] > dataframe["ema_200"]) & ((dataframe["low"] <= dataframe["ema_50"] * 1.002) | (dataframe["low"] <= dataframe["bb_lowerband"] * 1.005)) & (dataframe["close"] <= dataframe["ema_21"] * 1.0135) & (dataframe["close"] >= dataframe["ema_200"] * 1.010) & (dataframe["slowk"] < 44.0)
        lp_alt_rec_osc = (dataframe["rsi"] >= 38.0) & (dataframe["rsi"] <= 54.0) & cross_up & (dataframe["is_green"] == True)
        lp_alt_reclaim = lp_alt_rec_reg & lp_alt_rec_loc & lp_alt_rec_osc & (dataframe["volume"] > dataframe["volume_mean_20"] * 0.75) & (~is_struct_hype_lp) & lag_gate_u
        lp_alt_e50_reg = is_alt_u & bull_regime_ok & long_shields_ok & kauf_alt_ok & (adx_4h_s > 21.0)
        lp_alt_e50_loc = (dataframe["ema_50"] > dataframe["ema_200"]) & (dataframe["low"] <= dataframe["ema_50"] * 1.004) & (dataframe["close"] >= dataframe["ema_50"] * 0.990) & (dataframe["close"] <= dataframe["ema_21"] * 1.010) & (dataframe["slowk"] < 42.0)
        lp_alt_e50_osc = (dataframe["rsi"] >= 39.5) & (dataframe["rsi"] < 43.0) & cross_up & (dataframe["is_green"] == True)
        lp_alt_e50_flw = (rv_u >= 1.45) & (dataframe["volume"] > dataframe["volume_mean_20"] * 0.72)
        lp_alt_e50 = lp_alt_e50_reg & lp_alt_e50_loc & lp_alt_e50_osc & lp_alt_e50_flw & (~is_struct_hype_lp) & lag_gate_u
        adx_e9_gate = np.where(is_hype_dip & (dataframe["ema168_slope24"] >= 0.010) & (fz168 <= 1.10), 18.5, 23.0)
        lp_alt_e9_reg = is_alt_u & mbull4_u & long_shields_ok & (adx_4h_s >= adx_e9_gate) & (dataframe["volume"] > dataframe["volume_mean_20"] * np.where(is_hype_dip, 0.68, 0.70))
        lp_alt_e9_loc = (dataframe["ema_50"] > dataframe["ema_200"]) & (dataframe["low"] <= dataframe["ema_9"] * 1.002) & (dataframe["close"] >= dataframe["ema_21"]) & (dataframe["close"] <= dataframe["ema_9"] * 1.006) & (dataframe["slowk"] < 56.0)
        lp_alt_e9_osc = (dataframe["rsi"] >= 46.0) & (dataframe["rsi"] <= 65.5) & cross_up & (dataframe["is_green"] == True)
        lp_alt_ema9 = lp_alt_e9_reg & lp_alt_e9_loc & lp_alt_e9_osc & (rv_u >= 2.20) & (bc672_u < 0.70) & (dataframe["ema168_slope24"] >= 0.020)
        long_pullback_extra = lp_gold | lp_bench | lp_alt_base | lp_alt_rs | lp_alt_reclaim | lp_alt_e50
        long_pullback = long_pullback_extra | lp_alt_ema9
        # ENGINE 2+3: Universal Squeeze & RS Momentum Breakout
        sq_comp_u = dataframe["in_squeeze"].shift(1).rolling(6).sum() >= 5
        adx_sq_u = np.where(sq_comp_u & (rv_u < 1.65), 16.0, 20.0)
        im_sq_ok = (er_12 >= 0.05) & (er_24 >= 0.06)
        long_squeeze_reg = is_alt_u & (~is_ultra_u) & bull_regime_ok & (~btc_velocity_shock) & (~ema50_rollover_4h) & (adx_4h_s >= adx_sq_u)
        long_squeeze_loc = (dataframe["squeeze_followthrough_3"] == True) & (dataframe["bb_width"] >= dataframe["bb_width_ema"] * 0.94) & (dataframe["close"] > dataframe["ema_21"]) & (dataframe["close"] < dataframe["bb_upperband"] * 1.005)
        long_squeeze_osc = uncrowded_squeeze_funding & (dataframe["mom_expanding_up"] == True) & (dataframe["rsi"] >= 50.0) & (dataframe["rsi"] <= 68.0) & (dataframe["is_green"] == True)
        long_squeeze = long_squeeze_reg & (dataframe["btc_rsi_1h_btc_1h"] <= 68.0) & long_squeeze_loc & long_squeeze_osc & (dataframe["volume"] > dataframe["volume_mean_20"] * 1.10) & im_sq_ok
        min_drs_u = np.where(is_ultra_u, 0.042, np.where((bc672_u >= 0.77) & (rv_u < 1.82), 0.036, np.where((bc672_u < 0.76) & (rv_u >= 1.80), 0.025, 0.028)))
        long_rs_reg = is_alt_u & bull_regime_ok & (~btc_velocity_shock) & (~ema50_rollover_4h) & (adx_4h_s >= 21.0) & (dataframe["btc_rsi_1h_btc_1h"] <= 69.0)
        long_rs_loc = (dataframe["close"] > dataframe["ema_200"]) & (dataframe["close"] > dataframe["ema_21"]) & (dataframe["close"] <= dataframe["bb_upperband"] * 1.005) & (dataframe["close"] >= dataframe["ema_50"] * 0.995)
        rs_bar_rng = (dataframe["high"] - dataframe["low"]).replace(0.0, np.nan)
        rs_cl = ((dataframe["close"] - dataframe["low"]) / rs_bar_rng).fillna(0.5)
        long_rs_osc_a = ((er_24 >= 0.09) | (dataframe["delta_rs"] >= 0.060)) & (dataframe["delta_rs"] > min_drs_u) & (dataframe["delta_rs"] > dataframe["delta_rs_ema"])
        long_rs_osc = long_rs_osc_a & (dataframe["rsi"] >= 48.0) & (dataframe["rsi"] <= 67.0) & (rs_cl >= 0.55) & (fz168 <= 1.10)
        long_rs_flow = uncrowded_rs_funding & (dataframe["cs_er12_mean"] >= 0.16) & (dataframe["volume"] > dataframe["volume_mean_20"] * 1.06)
        long_rs = long_rs_reg & long_rs_loc & long_rs_osc & (dataframe["is_green"] == True) & long_rs_flow
        # ENGINE 4A: Universal Short Resistance Fade + Exhaustion BB Fade
        ema_50_lt_200 = dataframe["ema_50"] < dataframe["ema_200"]
        is_ultra_sf_blk = is_leader_lp | ((bc672_u < 0.67) & (rv_u >= 1.95))
        fr_sf_min = np.where((adx_4h_s >= 28.0) & (rv_u >= 1.65), -0.00035, -0.00010)
        short_shields_ok = (~btc_up_velocity_shock) & (~dying_bear_recovery_4h) & (dataframe["funding_rate"] > fr_sf_min)
        wyckoff_bear_vol_ok = (dataframe["volume"] > dataframe["volume_mean_20"] * 0.70) | (
            mbear4_u & (er_24 >= 0.15) & (ser_12 <= 0.20) & (dataframe["volume"] >= dataframe["volume_mean_20"] * 0.18)
        )
        res_touched_3b = ((dataframe["high"] >= dataframe["ema_21"] * 0.996) | (dataframe["high"] >= dataframe["bb_middleband"] * 0.998)).rolling(3).max() > 0
        high_posfr_rej_reg = (~is_ultra_sf_blk) & mbear4_u
        high_posfr_rej_loc = (dataframe["high"] >= dataframe["ema_21"] * 0.996) & (dataframe["close"] <= dataframe["ema_50"] + 0.40 * dataframe["atr"]) & (dataframe["slowk"] > 55.0)
        high_posfr_rej = high_posfr_rej_reg & high_posfr_rej_loc & (dataframe["is_red"] == True) & (rv_u >= 1.78) & (dataframe["funding_rate"] >= 0.00008)
        adx_sf_gate = np.where(is_gold_u, 18.0, np.where((bc672_u >= 0.78) & (rv_u >= 1.50), 23.0, 22.0))
        ema50_cap_mult = np.where((adx_4h_s >= 28.0) & (rv_u >= 1.65), 0.75, 0.50)
        sf_base_u_reg = (~is_bench_u) & (~is_ultra_sf_blk) & bear_regime_ok & short_shields_ok & (adx_4h_s > adx_sf_gate)
        bb_w_sf_min = np.where(is_gold_u, 2.0 * dataframe["atr_pct"], 0.012)
        sf_base_u_loc = (dataframe["close"] < dataframe["ema_200"]) & (dataframe["close"] >= dataframe["ema_21"] * 0.989) & res_touched_3b & (dataframe["close"] <= dataframe["ema_50"] + ema50_cap_mult * dataframe["atr"]) & (dataframe["bb_width"] >= bb_w_sf_min)
        sf_base_u_loc2 = (cross_dn & (dataframe["slowk"] > 54.0)) | high_posfr_rej
        sf_base_u_osc = (dataframe["rsi"] >= np.where(rv_u < 1.50, 54.5, 53.0)) & (dataframe["rsi"] <= 69.5) & ((dataframe["is_red"] == True) | (dataframe["upper_wick"] > dataframe["body_size"] * 0.70))
        sf_base_u = sf_base_u_reg & sf_base_u_loc & sf_base_u_loc2 & sf_base_u_osc & wyckoff_bear_vol_ok
        sf_res_touch_1b = (dataframe["high"] >= dataframe["ema_21"] * 0.996) | (dataframe["high"] >= dataframe["bb_middleband"] * 0.998)
        sf_sk_curl_dn = (dataframe["slowk"] < dataframe["slowd"]) & (dataframe["slowk"] < dataframe["slowk"].shift(1))
        sf_red_vol72 = (dataframe["is_red"] == True) & (dataframe["volume"] > dataframe["volume_mean_20"] * 0.72)
        sf_curl_reg = is_alt_u & (~is_ultra_sf_blk) & mbear4_u & short_shields_ok & (adx_4h_s >= 23.0) & (er_24 >= 0.16)
        sf_curl_loc = ema_50_lt_200 & (dataframe["close"] < dataframe["ema_200"]) & (dataframe["funding_rate"] >= 0.00002) & sf_res_touch_1b & (dataframe["close"] >= dataframe["ema_21"] * 0.989) & (dataframe["close"] <= dataframe["ema_50"])
        sf_curl_osc = (dataframe["rsi"] >= 53.0) & (dataframe["rsi"] <= 67.0) & (dataframe["slowk"] > 56.0) & sf_sk_curl_dn & sf_red_vol72
        sf_curl_u = sf_curl_reg & sf_curl_loc & sf_curl_osc
        sf_zcurl_reg = is_alt_u & (~is_ultra_sf_blk) & mbear4_u & short_shields_ok & (adx_4h_s >= 22.0) & ema_50_lt_200
        sf_zcurl_tr = (dataframe["close"] < dataframe["ema_200"]) & (dataframe["ema168_slope24"] <= -0.008) & (dataframe["dc72_pos"] <= 0.68) & (fz168 >= 0.15) & (dataframe["funding_rate"] >= 0.0)
        sf_zcurl_loc = sf_res_touch_1b & (dataframe["close"] >= dataframe["ema_21"] * 0.989) & (dataframe["close"] <= dataframe["ema_50"] + 0.35 * dataframe["atr"])
        sf_zcurl_osc = (dataframe["rsi"] >= 52.0) & (dataframe["rsi"] <= 68.0) & (dataframe["slowk"] > 53.0) & sf_sk_curl_dn & sf_red_vol72
        sf_zcurl_u = sf_zcurl_reg & sf_zcurl_tr & sf_zcurl_loc & sf_zcurl_osc
        sf_rs_u_reg = is_alt_u & (~is_ultra_sf_blk) & bear_regime_ok & (~btc_up_velocity_shock) & (~ema50_recovery_4h) & (adx_4h_s >= 22.0)
        sf_rs_u_loc = (dataframe["close"] < dataframe["ema_21"] * 0.994) & (dataframe["close"] >= dataframe["bb_lowerband"] * 0.995) & (dataframe["close"] <= dataframe["ema_50"]) & (dataframe["close"] < dataframe["ema_200"])
        sf_rs_u_osc = (dataframe["delta_rs"] < -0.028) & (dataframe["delta_rs"] < dataframe["delta_rs_ema"]) & (dataframe["rsi"] >= 37.0) & (dataframe["rsi"] <= 51.5) & (er_24 >= 0.12) & (dataframe["is_red"] == True)
        sf_rs_u_flw = (bc672_u <= 0.81) & (dataframe["ema168_slope24"] <= -0.010) & (dataframe["funding_rate"] >= -0.00010) & (dataframe["volume"] > dataframe["volume_mean_20"] * 1.05)
        sf_rs_u = sf_rs_u_reg & sf_rs_u_loc & sf_rs_u_osc & sf_rs_u_flw
        sf_pfr_reg = (~is_bench_u) & (~is_ultra_sf_blk) & bear_regime_ok & mbear4_u & short_shields_ok & (adx_4h_s >= 24.0)
        sf_pfr_loc = ema_50_lt_200 & (dataframe["close"] < dataframe["ema_200"]) & (dataframe["high"] < dataframe["bb_upperband"] * 0.996) & res_touched_3b & (dataframe["close"] >= dataframe["ema_21"] * 0.989) & (dataframe["close"] <= dataframe["ema_50"] + 0.45 * dataframe["atr"])
        sf_pfr_loc2 = (dataframe["slowk"] > 50.0) & (dataframe["slowk"] < dataframe["slowd"]) & (dataframe["slowk"] < dataframe["slowk"].shift(1))
        sf_pfr_osc = dataframe["rsi"].between(46.0, 68.5) & (dataframe["is_red"] == True)
        sf_pfr_flw = (rv_u >= 1.50) & (dataframe["funding_rate"] >= 0.00004)
        sf_posfr_deep = sf_pfr_reg & sf_pfr_loc & sf_pfr_loc2 & sf_pfr_osc & sf_pfr_flw & wyckoff_bear_vol_ok
        short_fade_flow = sf_base_u | sf_curl_u | sf_zcurl_u | sf_rs_u | sf_posfr_deep
        short_fade = short_fade_flow & (dataframe["cs_er12_mean"] < 0.50)
        # Short Upper-BB Fade
        sbb_mod_vol_reg = (~is_bench_u) & bear_regime_ok
        sbb_mod_vol_loc = (dataframe["close"] < dataframe["ema_200"] * 0.996) & (dataframe["slowk"] > 64.0)
        sbb_mod_vol = sbb_mod_vol_reg & sbb_mod_vol_loc & (er_24 <= 0.42) & (dataframe["rsi"] >= 58.5) & (rv_u < 1.85) & (bc672_u >= 0.65)
        sbb_mod_vol = sbb_mod_vol & (dataframe["funding_rate"] > 0.0) & (ema_50_lt_200 if self.ENABLE_R2_T1_SBB_E50_GUARD else True)
        sbb_bear_alt_reg = (~is_bench_u) & (~is_ultra_sf_blk) & bear_regime_ok
        sbb_bear_alt_loc = (dataframe["close"] < dataframe["ema_200"] * 0.994) & (dataframe["slowk"] > 66.0) & ema_50_lt_200
        sbb_bear_alt = sbb_bear_alt_reg & sbb_bear_alt_loc & (dataframe["delta_rs"] <= 0.025) & (dataframe["rsi"] >= 60.0) & (er_24 >= 0.09) & (dataframe["funding_rate"] > 0.0)
        sbb_bench_reg = is_bench_u & mbear4_u & ema_50_lt_200 & (adx_4h_s >= 20.0) & (er_24 <= 0.28)
        sbb_bench_osc = (dataframe["funding_rate"] > 0.0) & (dataframe["rsi"] >= 59.0) & (dataframe["slowk"] > 65.0) & (dataframe["slowk"] < dataframe["slowk"].shift(1))
        sbb_bench = sbb_bench_reg & sbb_bench_osc
        short_bb_fade_reg = (~is_gold_u) & (~btc_up_velocity_shock)
        short_bb_fade_loc = (sbb_mod_vol | sbb_bear_alt | sbb_bench) & (dataframe["close"] < dataframe["ema_200"]) & (dataframe["high"] >= dataframe["bb_upperband"] * 0.996)
        short_bb_fade = short_bb_fade_reg & short_bb_fade_loc & (dataframe["is_red"] == True) & (dataframe["cs_er12_mean"] <= 0.61) & (dataframe["volume"] > dataframe["volume_mean_20"] * 0.75)
        # ENGINE 4B: Breakdown
        bd_core = (dataframe["funding_rate"] >= -0.00040) & (dataframe["funding_rate"] <= 0.00010) & (adx_4h_adx < 35.5) & (dataframe["volume"] > dataframe["volume_mean_20"] * 1.75)
        bd_tb = (dataframe["funding_rate"] >= -0.00012) & (dataframe["funding_rate"] <= 0.00030) & (dataframe["close"] >= dataframe["ema_21"] * 0.955) & (dataframe["volume"] > dataframe["volume_mean_20"] * 1.75)
        sbd_reg = is_alt_u & (~is_ultra_sf_blk) & (~btc_up_velocity_shock) & mbear4_u & (adx_4h_s >= 21.0)
        sbd_loc = (dataframe["close"] < dataframe["ema_200"]) & (dataframe["close"] < dataframe["ema_21"] * 0.985) & (dataframe["close"] < dataframe["ema_50"]) & (dataframe["slowk"] < dataframe["slowd"]) & (dataframe["close"] < dataframe["support_level_20"].shift(1) * 0.999)
        sbd_osc = (dataframe["rsi"] >= 32.0) & (dataframe["rsi"] <= 48.0) & (dataframe["taker_sell_volume_surge"] == True) & (er_12 < 0.50)
        sbd_flw = (dataframe["ema168_slope24"] <= 0.0) & (dataframe["cs_er12_mean"] <= 0.48)
        short_breakdown = sbd_reg & sbd_loc & sbd_osc & sbd_flw & (bd_core | bd_tb)
        # ENGINE 4C: Bear Squeeze Expansion (routed to short_breakdown_alpha)
        sq_comp_dn_u = dataframe["in_squeeze"].shift(1).rolling(6).sum() >= 4
        adx_sq_dn_u = np.where(sq_comp_dn_u, 17.5, 20.5)
        ssq_reg = is_alt_u & (~is_ultra_sf_blk) & (~btc_up_velocity_shock) & mbear4_u & (adx_4h_s >= adx_sq_dn_u)
        ssq_loc = (dataframe["squeeze_followthrough_down_3"] == True) & (dataframe["bb_width"] >= dataframe["bb_width_ema"] * 0.94) & (dataframe["close"] < dataframe["ema_21"]) & (dataframe["close"] > dataframe["bb_lowerband"] * 0.995) & (dataframe["close"] <= dataframe["ema_50"] * 1.005)
        ssq_osc = (dataframe["mom_expanding_down"] == True) & dataframe["rsi"].between(33.0, 54.0) & (dataframe["is_red"] == True)
        ssq_flw = (dataframe["cs_er12_mean"] <= 0.52) & (dataframe["funding_rate"] >= -0.00030) & (dataframe["funding_rate"] <= 0.00003) & (dataframe["volume"] > dataframe["volume_mean_20"] * 1.05)
        short_squeeze = ssq_reg & ssq_loc & ssq_osc & ssq_flw
        # Cross-Sectional Breadth, Rank & Funding Routing
        cs_bull_b = dataframe["cs_bull_breadth"]
        cs_bear_b = dataframe["cs_bear_breadth"]
        cs_bull_4 = dataframe["cs_bull_4h"]
        cs_bear_4 = dataframe["cs_bear_4h"]
        cs_mom_rk = dataframe["cs_mom_rank"]
        cs_mom_pct = dataframe["cs_mom_pct"]
        cs_act_n = dataframe["cs_active_n"]
        fr_div_s = dataframe["fr_div"]
        long_pullback = long_pullback & ((~is_bench_u) | (ser_12 > -0.24))
        long_bb_pb = long_bb_pb & ((~is_alt_u) | is_ultra_u | (fr_div_s < 0.00002))
        bull_breadth_trap = is_alt_u & (~is_ultra_sf_blk) & (cs_bull_b >= 0.71) & (fr_div_s < 0.00005)
        short_fade = short_fade & (~bull_breadth_trap)
        cs_mtf_reg = bull_regime_ok & long_shields_ok & ((~is_bench_u) | (ser_12 > -0.24)) & (~is_gold_u) & (~is_ultra_u)
        cs_mtf_loc = (dataframe["ema_50"] > dataframe["ema_200"]) & (dataframe["close"] > dataframe["ema_200"]) & ((dataframe["low"] <= dataframe["ema_21"] * 1.006) | (dataframe["low"] <= dataframe["bb_middleband"])) & (dataframe["close"] <= dataframe["ema_21"] * 1.0135) & (dataframe["close"] >= dataframe["ema_50"] * 0.992)
        cs_mtf_loc2 = (dataframe["slowk"] < 50.0) & (dataframe["slowk"] > dataframe["slowd"]) & (dataframe["slowk"] > dataframe["slowk"].shift(1))
        cs_mtf_osc = (dataframe["rsi"] >= 42.0) & (dataframe["rsi"] <= 64.0) & (dataframe["is_green"] == True)
        cs_mtf_flw = (cs_bull_4 >= 0.57) & (cs_bear_b >= 0.43) & (dataframe["volume"] > dataframe["volume_mean_20"] * 0.70)
        cs_mtf_sig = cs_mtf_reg & (adx_4h_s >= 20.0) & cs_mtf_loc & cs_mtf_loc2 & cs_mtf_osc & cs_mtf_flw
        long_pullback = long_pullback | cs_mtf_sig
        cs_uf_reg = is_alt_u & (~btc_velocity_shock) & (dataframe["btc_ret_6h"] > -0.025)
        cs_uf_loc = (dataframe["close"] >= dataframe["ema_200"] * 0.94) & (dataframe["low"] <= dataframe["bb_lowerband"] * 1.003) & (dataframe["slowk"] < 28.0) & (dataframe["slowk"] > dataframe["slowk"].shift(1))
        cs_uf_osc = (dataframe["rsi"] <= 36.0) & (dataframe["is_green"] == True)
        cs_uf_flw = (dataframe["funding_rate"] <= -0.00005) & (fr_div_s <= -0.00008) & (cs_bear_4 < 0.85) & (dataframe["volume"] > dataframe["volume_mean_20"] * 0.85)
        long_bb_pb = long_bb_pb | (cs_uf_reg & cs_uf_loc & cs_uf_osc & cs_uf_flw)
        cs_pfr_reg = is_alt_u & (~is_ultra_sf_blk) & mbear4_u & short_shields_ok & (adx_4h_s > 23.0)
        cs_pfr_loc = (dataframe["close"] < dataframe["ema_200"]) & (dataframe["close"] >= dataframe["ema_21"] * 0.989) & (dataframe["high"] >= dataframe["ema_21"] * 0.996) & (dataframe["close"] <= dataframe["ema_50"] + 0.40 * dataframe["atr"]) & (dataframe["slowk"] > 55.0)
        cs_pfr_osc = (dataframe["rsi"] >= 53.0) & (dataframe["rsi"] <= 68.5) & (dataframe["is_red"] == True)
        cs_pfr_sig = cs_pfr_reg & cs_pfr_loc & cs_pfr_osc & (dataframe["funding_rate"] >= 0.00008) & (fr_div_s >= 0.00002) & (dataframe["volume"] > dataframe["volume_mean_20"] * 0.70)
        short_fade = short_fade | cs_pfr_sig
        cs_sbsf_reg = is_alt_u & (~is_ultra_sf_blk) & bear_regime_ok & short_shields_ok & (adx_4h_s >= 22.0)
        cs_sbsf_loc = (dataframe["close"] < dataframe["ema_200"]) & (dataframe["close"] >= dataframe["ema_21"] * 0.989) & (dataframe["bb_width"] >= 0.018) & ((dataframe["high"] >= dataframe["ema_21"] * 0.996) | (dataframe["high"] >= dataframe["bb_middleband"] * 0.998)) & (dataframe["close"] <= dataframe["ema_50"] + 0.45 * dataframe["atr"])
        cs_sbsf_rk_ok = (cs_mom_pct >= 0.50) if self.ENABLE_T1_CS_PCT_V2 else (cs_mom_rk >= (cs_act_n - 3.0))
        cs_sbsf_osc = cs_sbsf_rk_ok & (dataframe["rsi"] >= 55.0) & (dataframe["rsi"] <= 68.5) & cross_dn & ((dataframe["is_red"] == True) | (dataframe["upper_wick"] > dataframe["body_size"] * 0.70))
        cs_sbsf_flw = (cs_bear_b >= 0.71) & (cs_bear_4 >= 0.57) & (dataframe["volume"] > dataframe["volume_mean_20"] * 0.70)
        short_fade = short_fade | (cs_sbsf_reg & cs_sbsf_loc & (dataframe["slowk"] > 54.0) & cs_sbsf_osc & cs_sbsf_flw)
        # ENGINE 5: Orthogonal Non-Trending Range Liquidity-Sweep
        non_trending_gate = ((~bull_regime_ok) & (~bear_regime_ok)) | ((adx_4h_adx < 20.5) & (er_24 < 0.22))
        c4_u = dataframe[f"close_{tf4}"].fillna(dataframe["close"])
        e50_4_u = dataframe[f"ema_50_{tf4}"].fillna(dataframe["ema_50"])
        e200_4_u = dataframe[f"ema_200_{tf4}"].fillna(dataframe["ema_200"])
        sup20_prev = dataframe["support_level_20"].shift(1)
        l_sup_fr_ok = (dataframe["funding_rate"] <= 0.00010) & (dataframe["funding_rate"] >= -0.00025)
        l_sup_reg = non_trending_gate & (~btc_velocity_shock) & (~ema50_rollover_4h) & (dataframe["btc_ret_6h"] > -0.020) & l_sup_fr_ok & (adx_4h_s >= 19.0)
        l_sup_loc = ((dataframe["low"] <= dataframe["bb_lowerband"] * 1.002) | (dataframe["low"] <= sup20_prev * 1.001)) & (dataframe["close"] > dataframe["bb_lowerband"]) & (dataframe["close"] >= sup20_prev) & (dataframe["slowk"] >= 11.0) & (dataframe["slowk"] < 25.0)
        l_sup_loc2 = ((dataframe["slowk"] > dataframe["slowk"].shift(1)) | cross_up) & (dataframe["close"] > e200_4_u)
        l_sup_bb_sweep = l_sup_reg & l_sup_loc & l_sup_loc2 & (dataframe["is_green"] == True) & (dataframe["rsi"] < 38.0) & (dataframe["volume"] > dataframe["volume_mean_20"] * 0.75)
        l_negfr_ok = (dataframe["funding_rate"] <= -0.00004) & (dataframe["funding_rate"] >= -0.00025)
        l_negfr_reg = non_trending_gate & (~btc_velocity_shock) & (dataframe["btc_ret_6h"] > -0.020) & ema50_recovery_4h & (dataframe["btc_strong_bull_btc_4h"] == True) & l_negfr_ok
        l_negfr_loc = (c4_u > e50_4_u) & (dataframe["close"] > dataframe["ema_200"]) & (dataframe["close"] > e200_4_u) & ((dataframe["low"] <= dataframe["ema_21"] * 1.006) | (dataframe["low"] <= dataframe["bb_lowerband"] * 1.008)) & (dataframe["close"] <= dataframe["ema_21"] * 1.012)
        l_negfr_loc2 = (dataframe["close"] >= dataframe["ema_50"] * 0.992) & (dataframe["slowk"] < 46.0)
        l_negfr_osc = (dataframe["is_green"] == True) & (dataframe["rsi"] >= 40.0) & (dataframe["rsi"] <= 56.0) & cross_up & (er_24 >= 0.08)
        l_negfr_reaccum = l_negfr_reg & l_negfr_loc & l_negfr_loc2 & l_negfr_osc & (dataframe["volume"] > dataframe["volume_mean_20"] * 0.72)
        long_range_sweep = (l_sup_bb_sweep | l_negfr_reaccum) & is_alt_u & (~is_ultra_u)
        s_dist_reg = non_trending_gate & (~btc_up_velocity_shock) & (dataframe["btc_ret_6h"] < 0.020) & ema50_rollover_4h & (dataframe["btc_strong_bull_btc_4h"] != True) & (dataframe["funding_rate"] >= 0.00005)
        s_dist_loc = (c4_u < e50_4_u) & (dataframe["close"] < dataframe["ema_200"]) & (dataframe["high"] < dataframe["bb_upperband"] * 0.995) & (dataframe["high"] >= dataframe["ema_21"] * 0.994) & (dataframe["close"] >= dataframe["ema_21"] * 0.988) & (dataframe["close"] <= dataframe["ema_50"] * 1.008)
        s_dist_loc2 = (dataframe["slowk"] > 50.0) & (dataframe["close"] <= e200_4_u * 1.06)
        s_dist_osc = (dataframe["is_red"] == True) & (dataframe["rsi"] >= 45.0) & (dataframe["rsi"] <= 58.5) & cross_dn
        s_distrib_ema21 = s_dist_reg & s_dist_loc & s_dist_loc2 & s_dist_osc & (dataframe["volume"] > dataframe["volume_mean_20"] * 0.72)
        s_cbb_reg = non_trending_gate & (~btc_up_velocity_shock) & (~ema50_recovery_4h) & (dataframe["btc_ret_6h"] < 0.020) & (dataframe["funding_rate"] >= 0.00010) & (adx_4h_s >= 20.0)
        s_cbb_loc = (dataframe["high"] >= dataframe["bb_upperband"] * 0.996) & (dataframe["close"] < dataframe["bb_upperband"]) & (dataframe["slowk"] > 68.0) & ((dataframe["slowk"] < dataframe["slowk"].shift(1)) | cross_dn) & (dataframe["close"] <= e200_4_u * 1.06)
        s_crowded_bb_sweep = s_cbb_reg & s_cbb_loc & (dataframe["is_red"] == True) & (dataframe["rsi"] >= 58.0) & (er_24 >= 0.20) & (dataframe["volume"] > dataframe["volume_mean_20"] * 0.72)
        s_rs_er_blk = (dataframe["cs_er12_mean"] >= 0.52) | (er_12 >= 0.45)
        short_range_sweep = (s_distrib_ema21 | s_crowded_bb_sweep) & is_alt_u & (~is_ultra_u) & (~s_rs_er_blk)
        long_er_cont_reg = is_alt_u & mbull4_u & long_shields_ok & (adx_4h_s >= 22.0)
        long_er_cont_loc = (dataframe["ema_9"] > dataframe["ema_21"]) & (dataframe["ema_21"] > dataframe["ema_50"]) & (dataframe["ema_50"] > dataframe["ema_200"]) & (dataframe["low"] <= dataframe["ema_9"] * 1.004) & (dataframe["close"] > dataframe["ema_9"])
        long_er_cont_osc = (er_12 >= 0.48) & (dataframe["delta_rs"] > 0.010) & dataframe["rsi"].between(48.0, 69.0) & (dataframe["is_green"] == True)
        long_er_cont = long_er_cont_reg & long_er_cont_loc & long_er_cont_osc & (dataframe["cs_er12_mean"] >= 0.24) & (dataframe["volume"] > dataframe["volume_mean_20"] * 0.76)
        long_breakout = long_squeeze | long_rs
        if self.ENABLE_T1_CS_PCT_V2:
            lp_laggard_blk = is_alt_u & (cs_mom_pct > 0.70) & (dataframe["ema168_slope24"] < float(self.T1_LP_LAG_S168_MAX))
            long_pullback = long_pullback & (~lp_laggard_blk)
            sf_btcbull_blk = is_alt_u & (dataframe["close_btc_4h"] > dataframe["btc_ema_50_btc_4h"])
            short_fade = short_fade & (~sf_btcbull_blk)
        if self.ENABLE_R2_UNIVERSAL_VOL_GUARD:
            lp_chop_u = is_alt_u & (er_24 < 0.10) & (dataframe["ema168_slope24"] < 0.020)
            vol_spike_u = dataframe["atr_pct_pctile_672"] >= 0.85
            lp_floor_u = is_alt_u & vol_spike_u & (dataframe["dc72_pos"] < 0.35)
            long_pullback = long_pullback & (~lp_chop_u) & (~lp_floor_u)
            sf_spike_u = is_alt_u & vol_spike_u & (adx_4h_s < 24.0)
            short_fade = short_fade & (~sf_spike_u)
        # Impulse-Retest Engines (Long & Short) + Cross-Sectional Crowded Fade
        bar_cl_u = ((dataframe["close"] - dataframe["low"]) / (dataframe["high"] - dataframe["low"]).replace(0.0, np.nan)).fillna(0.5)
        l_e9i_reg = (~is_gold_u) & (~is_ultra_u) & mbull4_u & (~ema50_rollover_4h) & (adx_4h_s >= 20.0)
        l_e9i_aln = (dataframe["ema_9"] > dataframe["ema_21"]) & (dataframe["ema_21"] > dataframe["ema_50"]) & (dataframe["ema_50"] > dataframe["ema_200"]) & (dataframe["imp_up_15"] == True)
        l_e9i_er = (dataframe["cs_er12_mean"] >= 0.20) & (er_24 >= 0.20) & (dataframe["low"] <= dataframe["ema_9"] * 1.003) & (dataframe["close"] > dataframe["ema_9"])
        l_e9i_osc = (dataframe["is_green"] == True) & (bar_cl_u >= 0.60) & dataframe["rsi"].between(48.0, 64.0) & (dataframe["slowk"] < 62.0) & (dataframe["slowk"] > dataframe["slowk"].shift(1))
        l_e9i_flw = (dataframe["btc_ret_6h"] > -0.012) & (dataframe["funding_rate"] <= 0.00035) & (dataframe["volume"] > dataframe["volume_mean_20"] * 0.75)
        long_ema9_imp = l_e9i_reg & l_e9i_aln & l_e9i_er & l_e9i_osc & l_e9i_flw
        l_tr_reg = (~is_gold_u) & (~mbull4_u) & (~mbear4_u) & (~ema50_rollover_4h) & (c4_u > e50_4_u)
        l_tr_q = (adx_4h_s >= 18.0) & (dataframe["close"] > dataframe["ema_200"]) & (dataframe["ema_50"] > dataframe["ema_200"]) & (dataframe["btc_ret_6h"] > -0.015)
        l_tr_er = (dataframe["cs_er12_mean"] >= 0.20) & (er_24 >= 0.16) & (dataframe["low"] <= dataframe["ema_21"] * 1.005) & (dataframe["close"] >= dataframe["ema_21"])
        l_tr_osc = (dataframe["close"] <= dataframe["ema_21"] * 1.012) & (dataframe["is_green"] == True) & dataframe["rsi"].between(45.0, 62.0) & cross_up & (dataframe["slowk"] < 52.0)
        l_tr_fr = (dataframe["volume"] > dataframe["volume_mean_20"] * 0.72) & (dataframe["funding_rate"] >= -0.00020) & (dataframe["funding_rate"] <= 0.00040)
        long_impulse_retest = (l_tr_reg & l_tr_q & l_tr_er & l_tr_osc & l_tr_fr) | long_ema9_imp
        s_imp_reg = (~is_gold_u) & (~is_bench_u) & (c4_u < e50_4_u) & (~ema50_recovery_4h) & (adx_4h_s >= 15.0)
        s_imp_gate = ((adx_4h_s < 20.0) | (dataframe["rsi"] >= 48.0)) & (dataframe["close"] < dataframe["ema_200"]) & (dataframe["imp_dn_4b"] == True)
        s_imp_loc = (dataframe["high"] >= dataframe["ema_21"] * 0.993) & (dataframe["close"] <= dataframe["ema_50"] + 0.55 * dataframe["atr"]) & (dataframe["is_red"] == True)
        s_imp_osc = dataframe["rsi"].between(40.0, 64.0) & cross_dn & (dataframe["slowk"] > 46.0) & (dataframe["btc_ret_6h"] < 0.020)
        s_imp_flw = (dataframe["volume"] > dataframe["volume_mean_20"] * 0.68) & (dataframe["funding_rate"] >= -0.00005) & (bar_cl_u <= 0.45)
        short_impulse_retest = s_imp_reg & s_imp_gate & s_imp_loc & s_imp_osc & s_imp_flw
        s_csbb_reg = (~is_gold_u) & (~is_bench_u) & (~is_ultra_u) & (~mbull4_u) & (dataframe["close"] < dataframe["ema_200"])
        s_csbb_osc = (dataframe["btc_ret_6h"] < 0.020) & (dataframe["high"] >= dataframe["bb_upperband"] * 0.997) & (dataframe["close"] < dataframe["bb_upperband"]) & (dataframe["is_red"] == True) & (dataframe["rsi"] >= 62.0) & (dataframe["slowk"] > 68.0)
        s_csbb_flw = (dataframe["slowk"] < dataframe["slowk"].shift(1)) & (dataframe["fr_div"] >= 0.00004) & (dataframe["funding_rate"] >= 0.00008) & (dataframe["volume"] > dataframe["volume_mean_20"] * 0.75)
        short_cs_crowded = s_csbb_reg & s_csbb_osc & s_csbb_flw
        # V31 VolRegime Engines (Benchmark Bear, Ultra-Calm, Calm Alt)
        is_gold_u_p3 = is_gold_u | ((dataframe["atr_pct_med672"] < 0.0060) & (bc672_u < 0.60))
        is_alt_u_p3 = (~is_gold_u_p3) & (~is_bench_u)
        b_sbb1_a = is_bench_u & mbear4_u & (~btc_up_velocity_shock) & (adx_4h_s >= 21.0) & (dataframe["ema168_slope24"] <= -0.010)
        b_sbb1_b = (er_24 < 0.26) & (dataframe["high"] >= dataframe["bb_upperband"] * 0.995) & (dataframe["rsi"] >= 55.0)
        b_sbb1_c = (dataframe["slowk"] > 60.0) & (dataframe["slowk"] < dataframe["slowk"].shift(1)) & (dataframe["is_red"] == True)
        b_sbb1_d = (dataframe["funding_rate"] > 0.0) & (dataframe["volume"] > dataframe["volume_mean_20"] * 0.65)
        short_bb_fade = short_bb_fade | (b_sbb1_a & b_sbb1_b & b_sbb1_c & b_sbb1_d)
        b_sbd_a = is_bench_u & mbear4_u & (~btc_up_velocity_shock) & (adx_4h_s >= 22.0) & (dataframe["ema168_slope24"] <= -0.010)
        b_sbd_b = (dataframe["atr_pct"] >= 0.0058) & (er_24 < 0.24) & (dataframe["close"] < dataframe["ema_200"]) & (dataframe["close"] < dataframe["ema_50"])
        b_sbd_c = (dataframe["close"] < sup20_prev) & (dataframe["close"] < dataframe["ema_21"] - 0.80 * dataframe["atr"])
        b_sbd_d = dataframe["rsi"].between(32.0, 47.0) & (dataframe["is_red"] == True) & (dataframe["funding_rate"] <= 0.00012) & (dataframe["volume"] > dataframe["volume_mean_20"] * 1.40)
        short_breakdown = short_breakdown | (b_sbd_a & b_sbd_b & b_sbd_c & b_sbd_d)
        b_le9_a = is_bench_u & mbull4_u & (~btc_velocity_shock) & (~dying_bull_rollover_4h) & (adx_4h_s >= 22.0)
        b_le9_b = (dataframe["atr_pct_4h"] <= 0.0145) & (dataframe["atr_pct"] <= 0.0058) & (er_24 >= 0.25) & (dataframe["ema_9"] > dataframe["ema_21"])
        b_le9_c = (dataframe["ema_21"] > dataframe["ema_50"]) & (dataframe["ema_50"] > dataframe["ema_200"]) & (dataframe["low"] <= dataframe["ema_9"] * 1.0015) & (dataframe["close"] > dataframe["ema_9"])
        b_le9_d = dataframe["rsi"].between(48.0, 64.5) & (dataframe["is_green"] == True) & (dataframe["funding_rate"] <= 0.00040) & (dataframe["volume"] > dataframe["volume_mean_20"] * 0.72)
        long_calm_trend = (b_le9_a & b_le9_b & b_le9_c & b_le9_d) if self.ENABLE_R2_T1_BENCH_CALM_TREND else pd.Series(False, index=dataframe.index)
        uc_pb_a = is_gold_u_p3 & mbull4_u & long_shields_ok & adx_4h_s.between(19.5, 22.0) & (er_24 >= 0.16)
        uc_pb_b = (dataframe["ema_50"] > dataframe["ema_200"]) & (dataframe["close"] > dataframe["ema_200"]) & ((dataframe["low"] <= dataframe["ema_21"] * 1.004) | (dataframe["low"] <= dataframe["bb_middleband"]))
        uc_pb_c = (dataframe["close"] <= dataframe["ema_21"] * 1.008) & (dataframe["close"] >= dataframe["ema_50"] * 0.992) & (dataframe["slowk"] < 52.0) & cross_up
        uc_pb_d = dataframe["rsi"].between(42.0, 63.0) & ((dataframe["is_green"] == True) | (dataframe["lower_wick"] > dataframe["body_size"] * 0.68)) & (dataframe["volume"] > dataframe["volume_mean_20"] * 0.68)
        long_pullback = long_pullback | (uc_pb_a & uc_pb_b & uc_pb_c & uc_pb_d)
        uc_lbb_a = is_gold_u_p3 & mbull4_u & long_shields_ok & (adx_4h_s >= 21.0) & (er_24 >= 0.20)
        uc_lbb_b = (dataframe["close"] > dataframe["ema_200"]) & (dataframe["low"] <= dataframe["bb_lowerband"] * 1.002) & (dataframe["close"] > dataframe["bb_lowerband"])
        uc_lbb_c = (dataframe["rsi"] <= 44.0) & (dataframe["is_green"] == True) & (dataframe["volume"] > dataframe["volume_mean_20"] * 0.68)
        long_bb_pb = long_bb_pb | (uc_lbb_a & uc_lbb_b & uc_lbb_c)
        cm_alt_qual = ema_50_lt_200 & (dataframe["funding_rate"] > 0.0) & (rv_u >= 1.40) & (dataframe["rsi"] >= 60.0) & (dataframe["slowk"] > 65.0)
        cm_alt_ok = is_alt_u_p3 & (~is_ultra_sf_blk) & (cm_alt_qual if self.ENABLE_R2_T1_STRUCT_CM_SBB else True)
        cm_sbb_u = (is_bench_u | cm_alt_ok) & (dataframe["atr_pct_4h"] <= 0.0205)
        cm_no_sqz = (er_12 < 0.48) & (~((er_24 > 0.28) & (er_12 > 0.25)))
        cm_sbb_a = cm_sbb_u & mbear4_u & (~btc_up_velocity_shock) & (dataframe["close"] < e50_4_u) & (dataframe["close"] < dataframe["ema_200"])
        cm_sbb_b = (adx_4h_s >= 18.0) & cm_no_sqz & (dataframe["ema168_slope24"] <= -0.004) & (dataframe["high"] >= dataframe["bb_upperband"] * 0.996)
        cm_sbb_c = (dataframe["close"] < dataframe["bb_upperband"]) & (dataframe["rsi"] >= 57.0) & (dataframe["slowk"] > 60.0) & (dataframe["slowk"] < dataframe["slowk"].shift(1))
        cm_sbb_d = (dataframe["is_red"] == True) & (dataframe["funding_rate"] >= -0.000025) & (dataframe["volume"] > dataframe["volume_mean_20"] * 0.72)
        short_bb_fade = short_bb_fade | (cm_sbb_a & cm_sbb_b & cm_sbb_c & cm_sbb_d)
        c1_s_ok = pd.Series(True, index=dataframe.index)
        if self.ENABLE_T3_SQUEEZE_VETO:
            c1_panic = (dataframe["prem_valid"] > 0.5) & (dataframe["prem_zscore_168"] <= float(self.R2_T3_C1_PREM_Z_MAX)) & (dataframe["prem_close"] < float(self.R2_T3_C1_PREM_CLOSE_MAX))
            c1_s_ok = ~c1_panic
            short_fade = short_fade & c1_s_ok
            short_bb_fade = short_bb_fade & c1_s_ok
            short_crowded_fade = short_crowded_fade & c1_s_ok
        if self.ENABLE_R2_UNIVERSAL_VOL_GUARD:
            sbb_cs_ok = is_gold_u | is_bench_u | is_ultra_u | (dataframe["cs_bull_4h"] < 0.50)
            short_bb_fade = short_bb_fade & sbb_cs_ok
            scf_oi_blk = (dataframe["oi_valid"] > 0.5) & (dataframe["oi_pct_24h"] > 0.08)
            scf_q_ok = (~scf_oi_blk) & (er_24 >= 0.15)
            short_crowded_fade = short_crowded_fade & scf_q_ok
            short_cs_crowded = short_cs_crowded & scf_q_ok
            if float(self.R2_T1_PANIC_VOL_CAP) > 0.0:
                no_panic = dataframe["atr_pct_4h"] < float(self.R2_T1_PANIC_VOL_CAP)
                long_pullback = long_pullback & no_panic
                short_fade = short_fade & no_panic
                short_crowded_fade = short_crowded_fade & no_panic
                short_bb_fade = short_bb_fade & no_panic
            short_cs_crowded = short_cs_crowded & c1_s_ok
            short_breakdown = short_breakdown & c1_s_ok
            short_squeeze = short_squeeze & c1_s_ok
            short_impulse_retest = short_impulse_retest & c1_s_ok
            short_range_sweep = short_range_sweep & c1_s_ok
        dir_long = long_pullback | long_bb_pb | long_breakout | long_er_cont
        dir_short = short_fade | short_crowded_fade | short_bb_fade | short_breakdown | short_squeeze
        no_dir_signal = (~dir_long) & (~dir_short)
        long_imp_clean = long_impulse_retest & no_dir_signal
        long_rs_clean = long_range_sweep & no_dir_signal & (~long_imp_clean)
        long_ct_clean = long_calm_trend & no_dir_signal & (~long_imp_clean) & (~long_rs_clean)
        any_long = dir_long | long_imp_clean | long_rs_clean | long_ct_clean
        dataframe.loc[long_pullback, ["enter_long", "enter_tag"]] = (1, "long_pullback_alpha")
        dataframe.loc[long_bb_pb & ~long_pullback, ["enter_long", "enter_tag"]] = (1, "long_bb_pullback")
        dataframe.loc[long_breakout & ~long_pullback & ~long_bb_pb, ["enter_long", "enter_tag"]] = (1, "long_breakout_expansion")
        dataframe.loc[long_er_cont & ~long_pullback & ~long_bb_pb & ~long_breakout, ["enter_long", "enter_tag"]] = (1, "long_breakout_expansion")
        dataframe.loc[long_imp_clean, ["enter_long", "enter_tag"]] = (1, "long_impulse_retest")
        dataframe.loc[long_rs_clean, ["enter_long", "enter_tag"]] = (1, "range_sweep_alpha")
        dataframe.loc[long_ct_clean, ["enter_long", "enter_tag"]] = (1, "long_calm_trend_alpha")
        s_crowd_v2 = short_cs_crowded & no_dir_signal & (~any_long)
        s_imp_clean = short_impulse_retest & no_dir_signal & (~any_long) & (~s_crowd_v2)
        s_rs_clean = short_range_sweep & no_dir_signal & (~any_long) & (~s_crowd_v2) & (~s_imp_clean)
        dataframe.loc[short_fade & ~any_long, ["enter_short", "enter_tag"]] = (1, "short_atr_fade_alpha")
        dataframe.loc[(short_crowded_fade & ~any_long & ~short_fade) | s_crowd_v2, ["enter_short", "enter_tag"]] = (1, "short_crowded_fade_alpha")
        dataframe.loc[short_bb_fade & ~any_long & ~short_fade & ~short_crowded_fade, ["enter_short", "enter_tag"]] = (1, "short_bb_fade")
        dataframe.loc[short_breakdown & ~any_long & ~short_fade & ~short_crowded_fade & ~short_bb_fade, ["enter_short", "enter_tag"]] = (1, "short_breakdown_alpha")
        dataframe.loc[short_squeeze & ~any_long & ~short_fade & ~short_crowded_fade & ~short_bb_fade & ~short_breakdown, ["enter_short", "enter_tag"]] = (1, "short_breakdown_alpha")
        dataframe.loc[s_imp_clean, ["enter_short", "enter_tag"]] = (1, "short_impulse_retest")
        dataframe.loc[s_rs_clean, ["enter_short", "enter_tag"]] = (1, "range_sweep_alpha")
        # V31 PILLAR 1: Zero-Cannibalization Orthogonal SwingAlpha Engines
        v30_idle = (dataframe["enter_long"] == 0) & (dataframe["enter_short"] == 0)
        e20_4_p1 = dataframe[f"ema_20_{tf4}"].fillna(dataframe["ema_50"])
        hi72_p1 = dataframe["high"].rolling(72, min_periods=12).max().replace(0.0, np.nan)
        dd72_p1 = ((dataframe["close"] - hi72_p1) / hi72_p1).fillna(0.0)
        was_fr_neg12 = dataframe["funding_rate"].rolling(12, min_periods=1).min() <= -0.00005
        e21_rec_p1 = (dataframe["close"] > dataframe["ema_21"]) & (dataframe["close"].shift(1) <= dataframe["ema_21"].shift(1))
        vol_active_p1 = dataframe["atr_pct"] >= (dataframe["atr_pct_med168"] * 0.90)
        sw_a4_ok = dataframe["atr_pct_4h"] <= float(self.KNOB_V31_SWING_A4_MAX)
        swl_4h = (~is_gold_u) & (~is_bench_u) & (rv_u >= 1.48) & (c4_u > e20_4_p1) & (e20_4_p1 > e50_4_u)
        swl_1h = (adx_4h_s >= 22.0) & (dataframe["ema_9"] > dataframe["ema_21"]) & (dataframe["ema_21"] > dataframe["ema_50"]) & (dataframe["ema_50"] > dataframe["ema_200"])
        swl_loc = (dataframe["low"] <= dataframe["ema_9"] * 1.004) & (dataframe["close"] > dataframe["ema_9"]) & (er_24 >= 0.22) & vol_active_p1 & sw_a4_ok
        swl_cs = (dataframe["cs_er12_mean"] >= 0.23) & (dataframe["slowk"] >= 64.0) & (dataframe["volume"] <= dataframe["volume_mean_20"] * 1.15)
        swl_bar = (dataframe["is_green"] == True) & (bar_cl_u >= 0.58) & dataframe["rsi"].between(50.0, 70.0)
        swl_flw = (~btc_velocity_shock) & (dataframe["btc_ret_6h"] > -0.012) & (dataframe["funding_rate"] <= 0.00040) & (fz168 <= 1.60)
        swl_a = v30_idle & swl_4h & swl_1h & swl_loc
        long_4h_swing = swl_a & swl_cs & swl_bar & swl_flw
        vsh_reg = (~is_gold_u) & (~is_ultra_u) & mbear4_u & was_fr_neg12 & (fz168 <= -0.75) & (dd72_p1 <= -0.085)
        vsh_bar = e21_rec_p1 & (dataframe["is_green"] == True) & (bar_cl_u >= 0.58) & dataframe["rsi"].between(44.0, 64.0)
        vsh_flw = (~btc_velocity_shock) & (dataframe["btc_ret_6h"] > 0.0) & (dataframe["volume"] > dataframe["volume_mean_20"] * 0.90)
        long_vshape = v30_idle & (~long_4h_swing) & vsh_reg & vsh_bar & vsh_flw
        dataframe.loc[long_4h_swing, ["enter_long", "enter_tag"]] = (1, "long_4h_swing_rider")
        dataframe.loc[long_vshape, ["enter_long", "enter_tag"]] = (1, "long_vshape_washout")
        if self.ENABLE_T2_SHORT_SWING:
            v31_idle = (dataframe["enter_long"] == 0) & (dataframe["enter_short"] == 0)
            btc_bear_4h_t2 = dataframe["close_btc_4h"] < dataframe["btc_ema_50_btc_4h"]
            t2_uni = (~is_gold_u) & (~is_bench_u) & (~is_ultra_sf_blk)
            t2_4h = (c4_u < e20_4_p1) & (e20_4_p1 < e50_4_u) & (adx_4h_s >= 22.0)
            t2_flw = (~btc_up_velocity_shock) & (dataframe["btc_ret_6h"] <= 0.005) & btc_bear_4h_t2 & (dataframe["funding_rate"] >= 0.0)
            sws_1h = (dataframe["ema_9"] < dataframe["ema_21"]) & (dataframe["ema_21"] < dataframe["ema_50"]) & (dataframe["ema_50"] < dataframe["ema_200"])
            sws_vol_ok = dataframe["atr_pct_pctile_672"] <= float(self.R2_T3_SWING_PCTILE_MAX)
            sws_oi_ok = (dataframe["oi_valid"] <= 0.5) | (dataframe["oi_pct_24h"] >= float(self.R2_T3_SWING_OI24_MIN))
            sws_pm_ok = (dataframe["prem_valid"] <= 0.5) | (dataframe["prem_zscore_168"] >= float(self.R2_T3_SWING_PMZ_MIN))
            sws_drv_ok = sws_oi_ok & sws_pm_ok & c1_s_ok
            sws_loc = (dataframe["high"] >= dataframe["ema_9"] * 0.996) & (dataframe["close"] < dataframe["ema_9"]) & (er_24 >= 0.25) & sws_vol_ok
            sws_osc = (dataframe["is_red"] == True) & (bar_cl_u <= 0.42) & dataframe["rsi"].between(34.0, 54.0) & (dataframe["slowk"] >= 22.0) & (dataframe["slowk"] < dataframe["slowk"].shift(1))
            sws_a = v31_idle & t2_uni & (rv_u >= 1.48) & t2_4h & (dataframe["cs_bear_4h"] >= 0.35)
            short_4h_swing = sws_a & sws_1h & sws_loc & sws_osc & t2_flw & sws_drv_ok
            dataframe.loc[short_4h_swing, ["enter_short", "enter_tag"]] = (1, "short_4h_swing_rider")
        if self.ENABLE_R3_F1_SECULAR_GUARD:
            is_thin_alt = is_alt_u_p3 & (dataframe["rel_liq_vs_btc_672"] < float(self.R3_THIN_LIQ_MAX))
            is_sec_bear = ~dataframe["d1_above_ema_sec"]
            neg_fr_long = is_alt_u_p3 & (dataframe["fr_mean_720"] < float(self.R3_NEG_FR30_MAX)) & (is_sec_bear | (rv_u >= 1.5))
            f1_long_blk = (is_thin_alt & is_sec_bear) | neg_fr_long
            dataframe.loc[f1_long_blk & (dataframe["enter_long"] == 1), ["enter_long", "enter_tag"]] = (0, "")
            thin_sbd_blk = is_thin_alt & (dataframe["enter_short"] == 1) & (dataframe["enter_tag"] == "short_breakdown_alpha")
            dataframe.loc[thin_sbd_blk, ["enter_short", "enter_tag"]] = (0, "")
        if self.ENABLE_R4_G1_DEPTH_GUARD:
            val_liq = dataframe["rel_liq_vs_btc_672"] / rv_u.clip(lower=0.50)
            frag_alt = is_alt_u_p3 & (val_liq < float(self.R4_VAL_MAX))
            thin_g1 = is_alt_u_p3 & (dataframe["rel_liq_vs_btc_672"] < float(self.R3_THIN_LIQ_MAX))
            hi_carry = dataframe["fr_mean_720"] > float(self.R4_LP_FR30_MIN)
            micro_g1 = is_alt_u_p3 & (dataframe["rel_liq_vs_btc_672"] < float(self.V34_T3_MICRO_LIQ_MAX))
            micro_bear = micro_g1 & (~dataframe["btc_d1_bull"])
            g1_lp_hc = frag_alt & hi_carry & (dataframe["cs_bull_4h"] < 0.80) & (dataframe["btc_d1_slope3"] < 0.020)
            g1_lp_hv = micro_bear & (dataframe["atr_pct"] > float(self.V34_T3_LP_ATR_MIN))
            g1_lp_blk = (g1_lp_hc | g1_lp_hv) & (dataframe["enter_tag"] == "long_pullback_alpha")
            g1_bo_frag = frag_alt | (is_alt_u_p3 & (val_liq < float(self.R4_VAL_MAX) * 1.25) & (rv_u > 2.0))
            g1_bo_weak = (g1_bo_frag & ((~dataframe["btc_d1_bull"]) | (dataframe["cs_bull_4h"] < 0.30))) | (thin_g1 & (dataframe["btc_d1_slope3"] < 0.012))
            g1_bo_blk = g1_bo_weak & (dataframe["enter_tag"] == "long_breakout_expansion")
            g1_sw_blk = ((thin_g1 & hi_carry) | (micro_g1 & (dataframe["atr_pct"] > float(self.V34_T3_SW_ATR_MIN)))) & (dataframe["enter_tag"] == "long_4h_swing_rider")
            g1_lir_blk = is_alt_u_p3 & (dataframe["rel_liq_vs_btc_672"] < float(self.V33_T2_LIR_THIN_LIQ_MAX)) & (dataframe["enter_tag"] == "long_impulse_retest")
            g1_vsw_blk = thin_g1 & (dataframe["enter_tag"] == "long_vshape_washout")
            dataframe.loc[(g1_lp_blk | g1_bo_blk | g1_sw_blk | g1_lir_blk | g1_vsw_blk) & (dataframe["enter_long"] == 1), ["enter_long", "enter_tag"]] = (0, "")
            g1_sbb_blk = thin_g1 & ((~dataframe["btc_d1_bear"]) | hi_carry) & (dataframe["enter_tag"] == "short_bb_fade")
            g1_rs_bull = frag_alt & thin_g1 & dataframe["d1_above_ema50"]
            g1_rs_blk = (g1_rs_bull | micro_bear) & (dataframe["enter_tag"] == "range_sweep_alpha")
            g1_sf_calm_blk = (is_gold_u_p3 | (dataframe["atr_pct_4h"] < float(self.V33_T2_SF_MIN_ATR4H))) & (dataframe["enter_tag"] == "short_atr_fade_alpha")
            g1_sbd_blk = is_alt_u_p3 & (val_liq < float(self.V34_T3_SBD_VAL_MAX)) & (~dataframe["btc_d1_bear"]) & (dataframe["enter_tag"] == "short_breakdown_alpha")
            dataframe.loc[(g1_sbb_blk | g1_rs_blk | g1_sf_calm_blk | g1_sbd_blk) & (dataframe["enter_short"] == 1), ["enter_short", "enter_tag"]] = (0, "")
        return dataframe
    def populate_exit_trend(self, dataframe: DataFrame, metadata: dict) -> DataFrame:
        dataframe = dataframe.copy()
        exit_init = pd.DataFrame({"exit_long": 0, "exit_short": 0, "exit_tag": ""}, index=dataframe.index)
        drop_x = [c for c in ("exit_long", "exit_short", "exit_tag") if c in dataframe.columns]
        if drop_x:
            dataframe = dataframe.drop(columns=drop_x)
        return pd.concat([dataframe, exit_init], axis=1)
