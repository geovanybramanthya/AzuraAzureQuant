<p align="center">
  <img src="https://files.catbox.moe/i956k3.png" alt="AzuraAzureQuant Logo" width="680">
</p>

<p align="center">
  <b>Quantitative Dual-Alpha Trading Framework &amp; Warm Parchment Live Desk for Bybit Linear Perpetual Futures</b>
</p>

<p align="center">
  <a href="https://www.python.org/"><img src="https://img.shields.io/badge/Python-3.12-3776AB.svg?style=flat&amp;logo=python&amp;logoColor=white" alt="Python 3.12"></a>
  <a href="https://www.freqtrade.io/"><img src="https://img.shields.io/badge/Engine-Freqtrade%202026.10-00F2FE.svg?style=flat" alt="Freqtrade 2026.10"></a>
  <a href="https://www.bybit.com/"><img src="https://img.shields.io/badge/Exchange-Bybit%20Linear%20Futures-F7A600.svg?style=flat" alt="Bybit Linear Futures"></a>
  <a href="https://www.docker.com/"><img src="https://img.shields.io/badge/Stack-Docker%205--Container-2496ED.svg?style=flat&amp;logo=docker&amp;logoColor=white" alt="Docker 5-Container"></a>
  <a href="https://opensource.org/licenses/MIT"><img src="https://img.shields.io/badge/License-MIT-blue.svg?style=flat" alt="License: MIT"></a>
</p>

---

## 1. Executive Overview

**AzuraAzureQuant** is a production-grade quantitative futures trading system built for **Bybit USDT-Margined Linear Perpetuals** on a calibrated **Core-8** universe (`BTC`, `ETH`, `SOL`, `ADA`, `DOGE`, `LINK`, `PAXG`, `HYPE`). Extending Freqtrade `2026.10` + CCXT `4.5.94`, the framework eliminates retail **Winrate Fallacy** through strictly causal `T-1` zero-lookahead multi-timeframe signals, native derivatives microstructure filtering, dynamic portfolio heat caps, and real-time operational observability.

The active production model is **`ApexDualAlpha_Omni_V32_LiveReady`** (**V32-R4**), paired with a self-hosted **Zero-Trust Warm Parchment Live Desk** (`dashboard_server.py` + `user_data/dashboard/`) running in a unified 5-container Docker stack.

---

## 2. Production Model: Apex Omni V32-R4 (`ApexDualAlpha_Omni_V32_LiveReady`)

### Core Architectural Pillars
- **Strictly Causal `T-1` Pure-1H Execution (`no_bias=True`):** Eliminates 15m intrabar lookahead while fusing **8 informative streams** (`4h`, `1d`, `btc_1h`, `btc_4h`, `btc_1d`, `funding_rate`, `open_interest`, `premiumIndex`).
- **Dual-Alpha Engine with Anti-Squeeze & Secular Guards:**
  - **Long Alpha:** Trend-pullback continuation, lower-BB oversold washouts, squeeze expansion, and secular liquidity/carry guards (`R3-F1`, `R4-G1`).
  - **Short Alpha:** Resistance exhaustion fades, crowded funding/premium reversals, and bear swing setups guarded by `T2` Anti-Squeeze Shield and `T3` Squeeze Veto.
- **Portfolio Risk Layer & Zero-SL-Churn (`max_open_trades = 8`, Isolated Margin `1.0x - 4.0x`):**
  - Dynamic leverage capped by `atr_pct_4h` and crowded-derivatives scaling, post-loss cooldown (`96h`), rolling 30-day drawdown taper (`R4-G2`), and unscaled heat caps.
  - Exchange-native stoploss (`stoploss = -0.280`, `stoploss_on_exchange = True`) with zero-churn `custom_stoploss` returning `None` until TP1 partial scale-out tightens SL once to breakeven (`-1.5%` ROE).
- **Bybit WebSocket Safety Guard:** Enforces `exchange.enable_ws = {"ohlcv": true, "orderbook": false}` to avoid Freqtrade `2026.10` orderbook WebSocket subscription issues.

### Verified Historical Backtest Benchmarks (Core-8, 1H Execution, Maker/Taker Fees Modeled)

| Benchmark Dataset | Period | Return | Trades | Win Rate | Profit Factor | Max DD | Sharpe | Green Months |
| :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **Out-of-Sample Holdout** (`205.20 USDT` start) | Jul 2026 - Nov 2026 | **+155.57%** | 136 | 64.71% | 2.73 | 5.09% | 6.10 | **5 / 5** |
| **Full 32-Month Cycle** (`1,000 USDT` fixed base) | Feb 2024 - Sep 2026 | **+1,472.72%** | 1,108 | 73.29% | 3.46 | 1.20% | 9.53 | **32 / 32** |

*Full per-pair breakdown, monthly return matrix, and quiet-period distribution are documented in [docs/v32/v32_r4_architecture_and_benchmarks.md](docs/v32/v32_r4_architecture_and_benchmarks.md).*

---

## 3. System Architecture (5-Container Unified Production Stack)

```mermaid
graph TD
    Bybit[Bybit Linear Mainnet WS/REST] --> Core[freqtrade-core :8080<br/>ApexDualAlpha_Omni_V32_LiveReady]
    Bybit --> Deriv[freqtrade-derivatives<br/>derivatives_state.json]
    News[Macro & Crypto News Feeds] --> Sent[freqtrade-sentiment<br/>sentiment_state.json]
    Core --> Sup[freqtrade-supervisor<br/>Passive Monitor EXECUTION_DISABLED=1]
    Core --> DB[(tradesv3.live.sqlite<br/>Read-Only URI)]
    Deriv --> Dash[freqtrade-dashboard :5050<br/>Zero-Trust Warm Parchment Desk]
    Sent --> Dash
    Sup --> Dash
    DB --> Dash
    Bybit -->|Unified Balance API| Dash
```

1. **`freqtrade-core`** - Live trading engine running `ApexDualAlpha_Omni_V32_LiveReady` (`127.0.0.1:8080` loopback-only REST API).
2. **`freqtrade-dashboard`** - Zero-Trust live telemetry server (`dashboard_server.py`) & self-hosted Warm Parchment V3 SPA (`user_data/dashboard/`) on `:5050`.
3. **`freqtrade-supervisor`** - Passive risk & telemetry supervisor (`ai_supervisor_daemon.py`, `EXECUTION_DISABLED=1`).
4. **`freqtrade-derivatives`** - Real-time Bybit funding/OI/squeeze collector (`user_data/modules/derivatives_feed_collector.py`).
5. **`freqtrade-sentiment`** - Macro & pair news blackout/sentiment engine (`user_data/modules/news_sentiment_daemon.py`) with hourly state archiving.

---

## 4. Warm Parchment Live Desk V3 (`user_data/dashboard/` + `dashboard_server.py`)

- **Zero-Trust Security:** Passcode authentication (`DASHBOARD_PASSWORD` via `.env`), HMAC-signed HttpOnly cookies, brute-force lockout, optional CIDR IP allowlist, and read-only SQLite URI access (`mode=ro`, `busy_timeout=15000`).
- **Warm Parchment Light-First + Warm Charcoal Dark Theme:** All 28 color pairings verified >= WCAG AA (`contrast-check.py`), self-hosted `IBM Plex Sans` + `IBM Plex Mono` (`tabular-nums`), zero external CDNs.
- **Live Execution Clarity:** Floating warm ivory capsule (`LIVE V32-R4`) with clickable diagnostic popover (`Apex Omni V32-R4`, margin mode, open slots, sync time), live `USDT` + Bybit Unified `USD` equivalent display, and **Dynamic 5-Pillar V32-R4 Conviction Score (`0-100`)** cards across Core-8 pairs.
- **4 Views + Mobile Responsive Touch-Scroll:** `Overview`, `Market & Chart` (self-hosted `lightweight-charts`), `Trade Ledger` (full history, daily PnL calendar, CSV export), and `Benchmark` (real V32-R4 historical dataset). Mobile viewports (`<= 639px`) enforce `minmax(0, 1fr)` grid constraints, smooth iOS horizontal touch-scrolling, and sticky `PAIR` first columns without altering desktop (`>= 1024px`) layout.

---

## 5. Repository Structure

```text
.
|-- .gitignore                                   # Strict zero-leakage policy (secrets, live configs, DBs, OHLCV)
|-- Dockerfile                                   # Unified Python 3.12 + Freqtrade 2026.10 + CCXT 4.5.94 + TA-Lib 0.8.2
|-- docker-compose.yml                           # 5-container V32-R4 live production stack
|-- dashboard_server.py                          # Zero-Trust dashboard API server & static host (:5050)
|-- ai_supervisor_daemon.py                      # Passive AI supervisor daemon (EXECUTION_DISABLED gate)
|-- ops/
|   `-- healthcheck_v32_live.py                  # Env-driven 10-gate automated VPS health check
|-- docs/
|   |-- instrumentation-20261111.md              # V26 & sentiment daemon observability instrumentation
|   |-- v26/                                     # V26 ablation, Monte Carlo, and final analysis docs
|   |-- v29/                                     # V29 Core-8 hardening, 8-gate audit, and Muse SOP
|   `-- v32/                                     # V32-R4 architecture/benchmarks, Dashboard V3 spec, Live SOP
|-- tests/
|   `-- test_v29_liveready_safety.py             # Live-safety regression test suite
`-- user_data/
    |-- config_futures.json                      # Sanitized V32-R4 Core-8 configuration template (empty secrets)
    |-- dashboard/                               # Self-hosted Warm Parchment V3 SPA (HTML/CSS/JS/Fonts/Benchmark)
    |-- modules/
    |   |-- derivatives_feed_collector.py        # Bybit derivatives funding/OI telemetry collector
    |   `-- news_sentiment_daemon.py             # News sentiment & blackout transition engine
    `-- strategies/
        |-- ApexDualAlpha_Omni_V32_LiveReady.py  # Active Production Model (V32-R4)
        |-- ApexDualAlpha_Omni_V32_Champion.py   # V32-R4 Research Champion
        `-- ...                                  # Historical V1 - V32 R1-R4 strategy lineage
```

---

## 6. Quickstart & Deployment

### 1. Prepare Local Config & Environment (Never Commit Secrets)
```bash
cp user_data/config_futures.json user_data/config_futures.live.json
```
Populate `exchange.key`, `exchange.secret`, `api_server.jwt_secret_key`, and `api_server.password` inside `user_data/config_futures.live.json` (git-ignored). Create `.env` with `DASHBOARD_PASSWORD=<strong-passcode>` (also git-ignored).

### 2. Build & Launch the 5-Container Stack
```bash
docker compose build
docker compose up -d
```

### 3. Backtesting `ApexDualAlpha_Omni_V32_LiveReady`
```bash
freqtrade backtesting \
  --config user_data/config_futures.json \
  --strategy ApexDualAlpha_Omni_V32_LiveReady \
  --timeframe 1h \
  --timerange 20260701-20261126
```

### 4. Automated 10-Gate Health Check
```bash
export VPS_HOST="<your-vps-host>"
export VPS_USER="ubuntu"
export VPS_SSH_PASSWORD="<ssh-password>"
export DASHBOARD_PASSCODE="<dashboard-passcode>"
python ops/healthcheck_v32_live.py
```

---

## 7. Documentation Index

- **[V32-R4 Architecture & Verified Benchmarks](docs/v32/v32_r4_architecture_and_benchmarks.md)** - R1-R4 strategy synthesis, 8 informative streams, full-cycle & OOS holdout metrics, quiet-period statistics.
- **[Warm Parchment Live Desk V3 Design & Mobile Engineering](docs/v32/dashboard_v3_warm_parchment_design.md)** - Color tokens (28/28 WCAG AA), typography scale, floating capsule UX, dynamic conviction scoring, and mobile touch-scroll architecture.
- **[Muse VPS Production Monitoring SOP (V32-R4 Live)](docs/v32/MUSE_VPS_MONITORING_SOP_V32_LIVE.md)** - Sanitized operational runbook, 10-gate health check contract, normal live behaviors, and rollback guide.
- **[V29 Core-8 Hardening & Audit Docs](docs/v29/v29_optimization_and_8gate_audit.md)** & **[V26 Optimization Docs](docs/v26/v26_final_analysis.md)** - Historical strategy evolution archive.

---

## 8. Zero-Leakage Security Policy

Enforced strictly via `.gitignore`:
- **Secrets & Live Configs:** `.env`, `*.live.json`, `user_data/.dashboard_secret`, `user_data/allowed_ips.json`, `user_data/dashboard_sessions.json`, `*.key`, `*.pem` are excluded from version control.
- **Trading State & Raw Data:** SQLite journals (`tradesv3.*`, `*.sqlite`), raw OHLCV caches (`user_data/data/`, `*.feather`, `*.parquet`), backtest `.zip` archives, and runtime logs are excluded.

---

## 9. Disclaimer & License

*This software is published strictly for quantitative research and engineering documentation. Leveraged cryptocurrency futures trading involves substantial risk of capital loss; past backtested performance does not guarantee future live results.*

- **Author:** Geovany Bramanthya Samuel Sihombing (Azura)
- **License:** MIT Open Source License
