# Apex Omni V32-R4 (`ApexDualAlpha_Omni_V32_LiveReady`) - Architecture & Verified Benchmarks

**Production Strategy File:** [`user_data/strategies/ApexDualAlpha_Omni_V32_LiveReady.py`](../../user_data/strategies/ApexDualAlpha_Omni_V32_LiveReady.py)  
**SHA-256 (UTF-8, 0 BOM):** `74416575fb6e564faa16b9674f846df00802e72f8cd01131410eeb74f3ef09e1`  
**Execution Venue:** Bybit USDT-Margined Linear Perpetual Futures (Isolated Margin, `1h` Base Timeframe)  
**Active Universe (Core-8 `StaticPairList`):** `BTC/USDT:USDT`, `ETH/USDT:USDT`, `SOL/USDT:USDT`, `ADA/USDT:USDT`, `DOGE/USDT:USDT`, `LINK/USDT:USDT`, `PAXG/USDT:USDT`, `HYPE/USDT:USDT`

---

## 1. Evolutionary Synthesis (V30 -> V31 -> V32 R1-R4)

`ApexDualAlpha_Omni_V32_LiveReady` achieves exact `$0.00` backtest parity with `ApexDualAlpha_Omni_V32_Champion` while integrating full live-exchange operational hardening:

### 1.1 Causal Data & Pure-1H Execution (`no_bias=True`)
- **8 Informative Streams:** `4h`, `1d`, `btc_1h`, `btc_4h`, `btc_1d`, `funding_rate`, `open_interest`, and `premiumIndex`.
- **Pure-1H Clean Exit Architecture (`V32-R2 T4`):** Removed `15m` intrabar dependency to guarantee strict `T-1` causality across stock CLI lookahead checks (`8/8` pairs `no_bias=True`) and eliminate backtest-to-live fill drift.
- **2-Bar API Gap Tolerance & Fail-Closed Guard:** Tolerates transient derivatives/candle gaps cleanly without emitting NaN-driven phantom entries.

### 1.2 Alpha & Microstructure Layers
- **R1-R2 Universal Core (`T1`):** Cross-sectional breadth (`cs_bull_breadth`), momentum rank (`cs_mom_rank`), benchmark calm-trend filters, panic volatility cap (`R2_T1_PANIC_VOL_CAP = 0.068`), and ATR dead-on-arrival guard.
- **R2 Dual Swing & Derivatives Alpha (`T3`):** Basis dispersion scaling (`R2_T3_CS_SPOT_LEAD_MULT = 1.18`, `R2_T3_CS_CROWD_LAG_MULT = 1.16`), crowded funding/premium veto (`T3_C4_CROWD_LEV_CAP = 2.5x`), and Bear Swing Anti-Squeeze shield (`T2`).
- **R3 Secular & Tail Guards (`F1` + `F2` + `F3`):**
  - `F1`: Secular daily EMA-120 guard (`R3_D1_EMA_SPAN = 120`), thin liquidity cap (`R3_THIN_LIQ_MAX = 0.006`), and 30-day negative funding guard.
  - `F2`: Actual-ROE tail cap (`V32_EMG_CAP_ROE = -0.185`), early lower-BB tail stop (`5h`, `-15.5%` ROE), and short cooldown drawdown strip (`3.4%`).
- **R4 Depth/Carry & Equity Taper (`G1` + `G2`):**
  - `G1`: Liquidity depth/value guard (`R4_VAL_MAX = 0.0048`) and long-pullback 30-day carry floor (`R4_LP_FR30_MIN = 6.6e-05`).
  - `G2`: Rolling drawdown equity taper (`R4_FIX_EQ_TAPER_MULT = 2.15`, floor `0.35`) and cold-restart MFE/pyramid/withdrawal resilience.

### 1.3 Portfolio Risk & Live Execution Contract
- **Slots & Sizing:** `max_open_trades = 8`, `stake_amount = "unlimited"`, `tradable_balance_ratio = 0.95`, dynamic isolated leverage (`1.0x - 4.0x` governed by `atr_pct_4h`, black-swan `1.0x` floor).
- **Post-Loss Cooldown & Heat Caps (`R2-T2`):** `96h` cooldown triggered on single-trade loss >= `1.5%` equity or net drawdown <= `-1.75%`, unscaled heat cap (`R2_T2_H3_MAX_HEAT = 0.0245`), solo budget reallocation up to `1.28x`.
- **Zero-SL-Churn Exchange Protection:** Static exchange stop `stoploss = -0.280` (`stoploss_on_exchange = True`, `stoploss_on_exchange_interval = 60`). `custom_stoploss` returns `None` during normal operation to prevent Bybit rate-limit churn, tightening once to `-1.5%` ROE breakeven after TP1 partial scale-out.
- **Order Execution:** Maker limit entries (`entry_pricing.price_side = "same"`, `GTC`, `unfilledtimeout.entry = 240` min), limit exits (`exit = 60` min, `exit_timeout_count = 2`), `force_entry_enable = False`.

---

## 2. Verified Backtest Performance

Metrics sourced directly from [`user_data/dashboard/data/benchmark_active.json`](../../user_data/dashboard/data/benchmark_active.json) (Bybit Linear Futures Core-8, `1h` execution, maker/taker fees modeled).

### 2.1 Out-of-Sample Holdout (Jul 1, 2026 - Nov 26, 2026 | `205.20 USDT` Starting Capital)

| Metric | Verified Value |
| :--- | :--- |
| Final Balance / Net PnL | `524.42 USDT` (`+319.22 USDT` / **`+155.57%`**) |
| Total Trades (Wins / Losses) | `136` (`88` W / `48` L) |
| Win Rate / Profit Factor | **`64.71%`** / **`2.73`** |
| Avg Win / Avg Loss | `+5.72 USDT` / `-3.83 USDT` |
| Max Drawdown | **`5.09%`** (`22.34 USDT`) |
| Sharpe / Calmar | `6.10` / `394.37` |
| Green Months | **`5 / 5`** (`2026-07` through `2026-11`) |

#### Holdout Per-Pair Breakdown

| Pair | Trades | Win Rate | Profit Factor | Net PnL (USDT) | Avg Duration |
| :--- | :---: | :---: | :---: | :---: | :---: |
| `ADA/USDT:USDT` | 29 | 75.9% | 5.37 | `+103.46` | 14.7h |
| `LINK/USDT:USDT` | 22 | 77.3% | 4.05 | `+98.44` | 14.1h |
| `DOGE/USDT:USDT` | 18 | 55.6% | 3.37 | `+82.29` | 14.8h |
| `SOL/USDT:USDT` | 23 | 60.9% | 2.44 | `+41.94` | 21.0h |
| `BTC/USDT:USDT` | 9 | 55.6% | 2.17 | `+8.61` | 15.3h |
| `HYPE/USDT:USDT` | 14 | 57.1% | 0.76 | `-4.19` | 14.6h |
| `PAXG/USDT:USDT` | 11 | 54.5% | 0.58 | `-5.15` | 19.5h |
| `ETH/USDT:USDT` | 10 | 60.0% | 0.77 | `-6.18` | 23.3h |

---

### 2.2 Full 32-Month Multi-Regime Cycle (Feb 5, 2024 - Sep 25, 2026 | `1,000 USDT` Fixed Base)

| Metric | Verified Value |
| :--- | :--- |
| Final Balance / Net PnL | `15,727.19 USDT` (`+14,727.19 USDT` / **`+1,472.72%`**) |
| Total Trades (Wins / Losses) | `1,108` (`812` W / `296` L) |
| Win Rate / Profit Factor | **`73.29%`** / **`3.46`** |
| Avg Win / Avg Loss | `+25.50 USDT` / `-20.21 USDT` |
| Max Drawdown | **`1.20%`** (`155.56 USDT`) |
| Sharpe / Calmar | `9.53` / `2,432.16` |
| Green Months | **`32 / 32`** (zero losing calendar months) |

#### Full-Cycle Per-Pair Breakdown

| Pair | Trades | Win Rate | Profit Factor | Net PnL (USDT) | Avg Duration |
| :--- | :---: | :---: | :---: | :---: | :---: |
| `SOL/USDT:USDT` | 200 | 70.0% | 3.18 | `+2,795.73` | 12.8h |
| `ADA/USDT:USDT` | 182 | 73.1% | 4.14 | `+2,773.43` | 12.0h |
| `DOGE/USDT:USDT` | 162 | 75.3% | 3.77 | `+2,337.05` | 12.0h |
| `HYPE/USDT:USDT` | 103 | 79.6% | 5.30 | `+1,880.68` | 11.1h |
| `ETH/USDT:USDT` | 135 | 73.3% | 3.24 | `+1,833.33` | 15.5h |
| `LINK/USDT:USDT` | 168 | 70.8% | 2.59 | `+1,766.29` | 11.4h |
| `BTC/USDT:USDT` | 67 | 85.1% | 4.25 | `+862.46` | 15.2h |
| `PAXG/USDT:USDT` | 91 | 65.9% | 2.38 | `+478.21` | 25.2h |

---

## 3. Normal Trade-Frequency & Quiet-Period Behavior

Because V32-R4 enforces strict anti-chop (`ADX 4H`, efficiency ratio, funding/premium crowding, and secular EMA filters), **multi-day quiet periods without new entries are expected behavior**:
- **Full 32-Month Backtest:** Gaps >= 3 days without a new entry occurred **52 times** (longest observed quiet stretch: **7.79 days**).
- **5-Month Holdout OOS:** Gaps >= 3 days occurred **10 times** (longest observed quiet stretch: **7.75 days**).
- Live operational readiness during quiet stretches is confirmed via the 10-gate healthcheck (`all_8_pairs_analyzed_ok == true`, `0` NaNs across all 11 core V32-R4 indicator columns, and active `RUNNING` heartbeat).
