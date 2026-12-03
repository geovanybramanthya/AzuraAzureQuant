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

The active production model is **`ApexDualAlpha_Omni_V34_LiveReady`** (**V34**, frozen SHA-256 `52af0a6c`), paired with a self-hosted **Zero-Trust Warm Parchment Live Desk** (`dashboard_server.py` + `user_data/dashboard/`) running in a unified 5-container Docker stack.

---

## 2. Production Model: Apex Omni V34 (`ApexDualAlpha_Omni_V34_LiveReady`)

### Core Architectural Pillars
- **Strictly Causal `T-1` Pure-1H Execution (`no_bias=True`):** Verified `13/13` Stock Freqtrade CLI `lookahead-analysis` (`8/8` Core-8 + thin-alt + fixed-stake) and `StrictMockDP 0/0` (`max_d 2.22e-16`), fusing **8 informative streams** (`4h`, `1d`, `btc_1h`, `btc_4h`, `btc_1d`, `funding_rate`, `open_interest`, `premiumIndex`) with `0/62` hardcoded non-BTC coins.
- **V34 Universal Upgrades Over V32-R4 & V33:**
  - **T1 Holdout DD & Gap-Backstop Guard:** Restores LONG floor `-2.0%` to eliminate thin-alt band-gap stopouts, adds SHORT lower-tail backstop (`-2.0%` ROE), and disables premature `Ab1` ATR stopout while keeping `Ab4`.
  - **T2 Small-Wallet Survival & Fixed-Stake Live Parity:** Raises `R4_FIX_EQ_TAPER_MULT` to `3.00` (floor `0.25`), adds equity-gated pyramiding (`ENABLE_V34_T2_PYR_EQ_GATE`) and low-equity leverage capping (`<= 2.5x`), plus live-safe wallet caching (`dry_run=False`).
  - **T3 Universal Micro-Liquidity & BTC Regime Guard:** Filters micro-liquidity drag (`rel_liq_vs_btc_672 < 0.0025` & BTC daily regime) across `long_pullback_alpha`, `long_4h_swing_rider`, `long_vshape_washout`, `range_sweep_alpha` SHORT, and `short_breakdown_alpha`.
- **Portfolio Risk Layer & Zero-SL-Churn (`max_open_trades = 8`, Isolated Margin `1.0x - 4.0x`):**
  - Dynamic leverage capped by `atr_pct_4h` and crowded-derivatives scaling, post-loss cooldown (`96h`), rolling 30-day drawdown taper, and exchange-native stoploss (`stoploss = -0.280`, `stoploss_on_exchange = True`) verified across `231,071` ticks with `0` SL churn.
- **Bybit WebSocket Safety Guard:** Enforces `exchange.enable_ws = {"ohlcv": true, "orderbook": false}` to avoid Freqtrade `2026.10` orderbook WebSocket subscription issues.

### Verified Historical & Blind Backtest Benchmarks (`V34` vs `V33` vs `V32-R4`, 1H Execution)

| Benchmark Dataset | V32-R4 (`74416575`) | V33 (`8f0c0b80`) | **V34 (`52af0a6c`)** |
| :--- | :---: | :---: | :---: |
| **Core-8 Full Suite A (32m Compounding)** | `+4,817,358` (DD `3.30%`) | `+5,200,409` (DD `3.30%`) | **`+5,247,091`** (DD `3.30%`, `32/32` green) |
| **Core-8 Full Suite C Fix250** | `+14,727.19` | `+14,828.50` | **`+14,819.88`** (`%PF 3.177`, `RR 1.152`) |
| **Out-of-Sample Holdout Paper205 (Dec02)** | `+319.13` (`5/8`, DD `5.09%`) | `+331.38` (`6/8`, DD `5.53%`) | **`+334.95`** (`6/8`, DD `5.10%` / raw `5.0963%`) |
| **Unseen-9 Full (`1k` / `10k`)** | `+3,411` / `+3,405` (`8/9`) | `+3,395` / `+3,390` (`7/9`) | **`+3,425` / `+3,420`** (`8/9`, `%PF 1.234`) |
| **Virgin-Final-8 (`1k` / `10k`)** | `-352` / `-330` (`3/8`) | `+56` / `+75` (`3/8`) | **`+503.21` / `+503.21`** (`6/8`, `%PF 1.043`) |
| **Virgin-V33-8 (`1k` 10bpL Stress)** | `+530` | `-744` (Ruin) | **`+1,484`** (`minW 593`, 0 ruin) |
| **Blind Virgin-V34-8 (`1k` / `10k`, 0/8 overlap)** | `+437.44` / `+493.72` | `+555.73` / `+656.36` | **`+887.77` / `+948.38`** (`12/12` stress sweep) |
| **Alt Aggregate `15bpL` Stress (13 cfg)** | `-647.79` | `-134.86` | **`+3,740.69`** |

*Full V34 quantitative architecture, Wave 1-4 audit methodology, and honest gate report (`17/18` gates / `122/123` checks PASS, with explicit waiver on `+0.0063%` Dec02 Paper205 DD rounding boundary) are documented in [docs/v34/LAPORAN_RISET_DAN_AUDIT_V34_HONEST_VERDICT.md](docs/v34/LAPORAN_RISET_DAN_AUDIT_V34_HONEST_VERDICT.md) and [docs/v34/PRD_V34_QUANT_ARCHITECTURE.md](docs/v34/PRD_V34_QUANT_ARCHITECTURE.md).*

---

## 3. System Architecture (5-Container Unified Production Stack)

```mermaid
graph TD
    Bybit[Bybit Linear Mainnet WS/REST] --> Core[freqtrade-core :8080<br/>ApexDualAlpha_Omni_V34_LiveReady]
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

1. **`freqtrade-core`** - Live trading engine running `ApexDualAlpha_Omni_V34_LiveReady` (`127.0.0.1:8080` loopback-only REST API).
2. **`freqtrade-dashboard`** - Zero-Trust live telemetry server (`dashboard_server.py`) & self-hosted Warm Parchment V3 SPA (`user_data/dashboard/`) on `:5050`.
3. **`freqtrade-supervisor`** - Passive risk & telemetry supervisor (`ai_supervisor_daemon.py`, `EXECUTION_DISABLED=1`).
4. **`freqtrade-derivatives`** - Real-time Bybit funding/OI/squeeze collector (`user_data/modules/derivatives_feed_collector.py`).
5. **`freqtrade-sentiment`** - Macro & pair news blackout/sentiment engine (`user_data/modules/news_sentiment_daemon.py`) with hourly state archiving.

---

## 4. Warm Parchment Live Desk V3 (`user_data/dashboard/` + `dashboard_server.py`)

- **Zero-Trust Security:** Passcode authentication (`DASHBOARD_PASSWORD` via `.env`), HMAC-signed HttpOnly cookies, brute-force lockout, optional CIDR IP allowlist, and read-only SQLite URI access (`mode=ro`, `busy_timeout=15000`).
- **Warm Parchment Light-First + Warm Charcoal Dark Theme:** All 28 color pairings verified >= WCAG AA (`contrast-check.py`), self-hosted `IBM Plex Sans` + `IBM Plex Mono` (`tabular-nums`), zero external CDNs.
- **Live Execution Clarity:** Floating warm ivory capsule (`LIVE V34`) with clickable diagnostic popover (`Apex Omni V34`, `1H / 4H / 1D`, margin mode, open slots, sync time), live `USDT` + Bybit Unified `USD` equivalent display, and **Dynamic 5-Pillar Conviction Score (`0-100`)** cards across Core-8 pairs (dynamically bound to active model metadata).
- **4 Views + Mobile Responsive Touch-Scroll:** `Overview`, `Market & Chart` (self-hosted `lightweight-charts`), `Trade Ledger` (full history, daily PnL calendar, CSV export), and `Benchmark`. Mobile viewports (`<= 639px`) enforce `minmax(0, 1fr)` grid constraints, smooth iOS horizontal touch-scrolling, and sticky `PAIR` first columns without altering desktop (`>= 1024px`) layout.

---

## 5. Repository Structure

```text
.
|-- .gitignore                                   # Strict zero-leakage policy (secrets, live configs, DBs, OHLCV)
|-- Dockerfile                                   # Unified Python 3.12 + Freqtrade 2026.10 + CCXT 4.5.94 + TA-Lib 0.8.2
|-- docker-compose.yml                           # 5-container V34 live production stack
|-- dashboard_server.py                          # Zero-Trust dashboard API server & static host (:5050)
|-- ai_supervisor_daemon.py                      # Passive AI supervisor daemon (EXECUTION_DISABLED gate)
|-- ops/
|   |-- healthcheck_v34_live.py                  # Env-driven 10-gate automated VPS health check (V34)
|   `-- healthcheck_v32_live.py                  # Legacy V32-R4 10-gate health check
|-- docs/
|   |-- instrumentation-20261111.md              # V26 & sentiment daemon observability instrumentation
|   |-- v26/                                     # V26 ablation, Monte Carlo, and final analysis docs
|   |-- v29/                                     # V29 Core-8 hardening, 8-gate audit, and Muse SOP
|   |-- v32/                                     # V32-R4 architecture/benchmarks, Dashboard V3 spec, Live SOP
|   `-- v34/                                     # V34 PRD architecture & honest Wave 1-4 blind audit report
|-- tests/
|   `-- test_v29_liveready_safety.py             # Live-safety regression test suite
`-- user_data/
    |-- config_futures.json                      # Sanitized Core-8 configuration template (empty secrets)
    |-- dashboard/                               # Self-hosted Warm Parchment V3 SPA (HTML/CSS/JS/Fonts/Benchmark)
    |-- modules/
    |   |-- derivatives_feed_collector.py        # Bybit derivatives funding/OI telemetry collector
    |   `-- news_sentiment_daemon.py             # News sentiment & blackout transition engine
    `-- strategies/
        |-- ApexDualAlpha_Omni_V34_LiveReady.py  # Active Production Model (V34, SHA 52af0a6c)
        |-- ApexDualAlpha_Omni_V34_Champion.py   # V34 Research Champion
        `-- ...                                  # Historical V1 - V34 strategy lineage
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

### 3. Backtesting `ApexDualAlpha_Omni_V34_LiveReady`
```bash
freqtrade backtesting \
  --config user_data/config_futures.json \
  --strategy ApexDualAlpha_Omni_V34_LiveReady \
  --timeframe 1h \
  --timerange 20260701-20261202
```

### 4. Automated 10-Gate Health Check
```bash
export VPS_HOST="<your-vps-host>"
export VPS_USER="ubuntu"
export VPS_SSH_PASSWORD="<ssh-password>"
export DASHBOARD_PASSCODE="<dashboard-passcode>"
python ops/healthcheck_v34_live.py
```

---

## 7. Documentation Index

- **[V34 Quantitative Architecture PRD](docs/v34/PRD_V34_QUANT_ARCHITECTURE.md)** - V34 zero-defect contract, T1/T2/T3 engineering specs, and 18-gate validation matrix.
- **[V34 Honest Research & Blind Audit Report](docs/v34/LAPORAN_RISET_DAN_AUDIT_V34_HONEST_VERDICT.md)** - Full V34 vs V33 vs V32-R4 multi-basket scorecard, `Virgin-V34-8` `12/12` stress sweep, and transparent gate audit.
- **[V32-R4 Architecture & Verified Benchmarks](docs/v32/v32_r4_architecture_and_benchmarks.md)** - R1-R4 strategy synthesis, 8 informative streams, full-cycle & OOS holdout metrics, quiet-period statistics.
- **[Warm Parchment Live Desk V3 Design & Mobile Engineering](docs/v32/dashboard_v3_warm_parchment_design.md)** - Color tokens (28/28 WCAG AA), typography scale, floating capsule UX, dynamic conviction scoring, and mobile touch-scroll architecture.
- **[Muse VPS Production Monitoring SOP](docs/v32/MUSE_VPS_MONITORING_SOP_V32_LIVE.md)** - Sanitized operational runbook, 10-gate health check contract, normal live behaviors, and rollback guide.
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
