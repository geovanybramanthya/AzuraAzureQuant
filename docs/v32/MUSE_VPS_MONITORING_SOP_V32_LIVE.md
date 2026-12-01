# SOP & Instruksi Monitoring Berkala VPS Live Trading untuk Muse: Apex Omni V32-R4 (Core-8)

**Dokumen Handoff Operasional untuk:** Agent Executor `Muse`  
**Status Dokumen:** Aktif (menggantikan SOP V29/V31 & V32 Paper; paper trading dinonaktifkan dan dihapus permanen)  
**Target Sistem Live Trading:** VPS Bybit Linear Futures Mainnet (`<VPS_HOST>`, `/home/ubuntu/freqtrade/`, kontainer `freqtrade-core`, REST API `127.0.0.1:8080`, `tradesv3.live.sqlite`)  
**Runtime Engine:** `Python 3.12` + `Freqtrade 2026.10` + `CCXT 4.5.94` (Unified Image `freqtrade-apex:latest` untuk seluruh 5 kontainer)  
**Guard Wajib Bybit WS:** `exchange.enable_ws = {"ohlcv": true, "orderbook": false}` (mencegah bug orderbook WS Issue `#13742` di Freqtrade `2026.10`)  
**Strategi Live Aktif:** `ApexDualAlpha_Omni_V32_LiveReady` (`SHA-256: 74416575fb6e564faa16b9674f846df00802e72f8cd01131410eeb74f3ef09e1`, `0` BOM)  
**Skrip Health Check Otomatis:** [`ops/healthcheck_v32_live.py`](../../ops/healthcheck_v32_live.py)

---

## 1. Arsitektur Produksi Aktif (5 Kontainer)

1. `freqtrade-core` - Bot **Live Real Funds** menjalankan `ApexDualAlpha_Omni_V32_LiveReady` (`dry_run = false`, REST API `127.0.0.1:8080`).
2. `freqtrade-dashboard` - Live Dashboard Warm Parchment V3 (`0.0.0.0:5050`, Zero-Trust auth, sumber saldo langsung `bybit_unified_direct`, dynamic conviction score 8 pair Core-8, mobile touch-scroll responsive).
3. `freqtrade-supervisor` - Daemon pengawas pasif (`EXECUTION_DISABLED=1`).
4. `freqtrade-derivatives` - Kolektor feed derivatif (`user_data/data/derivatives_state.json`).
5. `freqtrade-sentiment` - Kolektor feed sentimen (`user_data/data/sentiment_state.json`).
- **Paper Trading (`freqtrade-paper`) TIDAK ADA:** Kontainer dihapus dari Docker & `docker-compose.yml`, port `:8081` wajib tertutup.

---

## 2. Perilaku Normal V32-R4 Live (Hindari False Alarm)

1. **Whitelist Ketat Core-8 (`StaticPairList`):** `BTC/USDT:USDT`, `ETH/USDT:USDT`, `SOL/USDT:USDT`, `ADA/USDT:USDT`, `DOGE/USDT:USDT`, `LINK/USDT:USDT`, `PAXG/USDT:USDT`, `HYPE/USDT:USDT`.
2. **Fase Diam 3 - 7 Hari adalah Normal:** Pada backtest 32 bulan V32-R4, jeda >= 3 hari tanpa entry terjadi 52 kali (terlama 7.79 hari), dan di Holdout OOS 5 bulan terjadi 10 kali (terlama 7.75 hari). Selama `all_8_pairs_analyzed_ok == true` (`149` kolom, `0` NaN) dan heartbeat `RUNNING`, `0` open trade berarti filter anti-chop (`ADX 4H < 20` / `ER` / `funding crowding`) bekerja normal.
3. **Dynamic Sizing & Leverage (`stake_amount = "unlimited"`, `tradable_balance_ratio = 0.95`, `max_open_trades = 8`):** Leverage otomatis disesuaikan `1.0x - 4.0x` berdasarkan `atr_pct_4h` (isolated margin).
4. **Zero-SL-Churn (`stoploss = -0.280`, `use_custom_stoploss = True`, `stoploss_on_exchange = True`):** `custom_stoploss` mengembalikan `None` pada kondisi normal agar tidak memicu API churn di Bybit, lalu merapatkan SL sekali ke breakeven (`-1.5%` ROE) setelah TP1 partial scale-out.
5. **Maker Limit Timeout (`unfilledtimeout.entry = 240`, `exit = 60`, `exit_timeout_count = 2`):** Order entry maker limit (`price_side = same`, `GTC`) wajar menggantung hingga 4 jam (`240` menit).
6. **Perbedaan Tampilan `USDT` vs `USD` di Bybit:** Saldo koin asli di Freqtrade & Dashboard adalah dalam **`USDT`**, sedangkan UI Bybit Unified Trading menampilkan **`USD`** mengikuti kurs *mark* `USDT/USD` (~`0.999`). Dashboard menampilkan kedua angka tersebut berdampingan.
7. **Prosedur Setelah User Top-Up / Withdraw Saldo Bybit:** Dashboard langsung membaca saldo baru dari Bybit Unified API (`cache 20s`), sedangkan cache internal `freqtrade-core` dapat disegarkan tanpa restart kontainer via `POST http://127.0.0.1:8080/api/v1/reload_config`.

---

## 3. Invarian Keamanan & Batasan Mutlak

1. **Zero Secret Exposure:** Kredensial hanya dibaca di memori dari environment variable atau `<LOCAL_VAULT_PATH>`. Dilarang keras mencetak password, API key, secret, JWT, atau header Authorization.
2. **Dilarang Restart `freqtrade-core` Sembarangan:** Jangan pernah me-restart atau menghentikan `freqtrade-core` saat ada posisi terbuka (`open_trades_count > 0`) atau open order aktif tanpa instruksi eksplisit dari user.
3. **Read-Only SQLite Access:** Selalu baca `user_data/tradesv3.live.sqlite` memakai URI `file:...?mode=ro` dengan `PRAGMA busy_timeout = 15000`.
4. **Batas Resource VPS (`1.93 GiB` Fisik + `2.0 GiB` Swap):** Pastikan `available_ram_mb >= 200 MiB` dan `disk_used_pct < 85%`.
5. **Port Security:** `:8080` wajib hanya bind ke `127.0.0.1:8080` (dilarang `0.0.0.0:8080`), dan `:8081` wajib tertutup.
6. **Backup Rollback:** Pertahankan snapshot pre-switch di `/home/ubuntu/freqtrade/backups/pre_v32_live_*/`.

---

## 4. Cara Eksekusi Health Check Berkala

```bash
export VPS_HOST="<VPS_HOST>"
export VPS_USER="ubuntu"
export VPS_SSH_PASSWORD="<SSH_PASSWORD>"
export DASHBOARD_PASSCODE="<DASHBOARD_PASSCODE>"
python ops/healthcheck_v32_live.py
```

- Wajib keluar dengan **`Exit Code 0`** dan `"overall_status": "HEALTHY"`.
- Jika `Exit Code != 0`, laporkan langsung isi array `"alerts"` dan gate yang `false` tanpa melakukan modifikasi destruktif pada `freqtrade-core`.

---

## 5. Ringkasan 10 Gerbang Audit Live V32-R4

1. `strategy_sha256_match`: `ApexDualAlpha_Omni_V32_LiveReady.py` SHA-256 `74416575...`, `0` BOM.
2. `live_api_and_config_ok`: `:8080 pong`, `Freqtrade 2026.10`, `ApexDualAlpha_Omni_V32_LiveReady`, `running`, `dry_run=False`, live keys aktif, `stoploss=-0.28`, `stoploss_on_exchange=True`, `max_open_trades=8`, `entry_timeout=240`, `exit_timeout_count=2`, `force_entry_enable=False`, `enable_ws={"ohlcv": true, "orderbook": false}`, whitelist tepat Core-8.
3. `all_8_pairs_analyzed_ok`: 8/8 pair segar (`< 7500s`) dan seluruh 11 kolom inti V32-R4 finite (`0` NaN).
4. `sqlite_integrity_and_parity_ok`: `PRAGMA integrity_check == ok`, `db_open == api_open`, histori closed trades utuh.
5. `auxiliary_feeds_fresh_ok`: `derivatives_state.json`, `sentiment_state.json`, dan `ai_supervisor_state.json` `< 180s`.
6. `all_5_containers_healthy_and_paper_removed_ok`: tepat 5 kontainer `Up` dengan 1 image digest `freqtrade-apex:latest`, dan `freqtrade-paper` tidak ada.
7. `system_resources_ok`: `available_ram_mb >= 200 MiB` dan `disk_used_pct < 85%`.
8. `live_logs_zero_warning_ok`: `>= 1` heartbeat `RUNNING`; `0` `Fail-closed`, `CRITICAL`, `ERROR`, `Traceback`, `ErrCode`, `already subscribed`, maupun raw `WARNING`.
9. `port_8080_loopback_and_8081_closed_ok`: `127.0.0.1:8080` loopback-only dan `:8081` tertutup.
10. `dashboard_live_v32_payload_ok`: unauth `401` -> login `200` -> `/api/data?mode=live` melaporkan `ApexDualAlpha_Omni_V32_LiveReady`, `is_real_funds=True`, `accounts_online={live: True, paper: False}`, `total_equity > 0`.

---

## 6. Rollback Cepat ke Versi Sebelumnya (Hanya Atas Instruksi User & Saat 0 Open Trades)

```bash
cd /home/ubuntu/freqtrade
cp backups/<pre_v32_backup_dir>/docker-compose.yml ./docker-compose.yml
cp backups/<pre_v32_backup_dir>/config_futures.live.json ./user_data/config_futures.live.json
docker compose up -d --no-deps freqtrade-core
```
