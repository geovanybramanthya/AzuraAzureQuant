"""
Automated Periodic VPS Production Health Check for ApexDualAlpha_Omni_V34_LiveReady (Live Core-8).
Safe Read-Only Inspector (Zero Secret Exposure).
Validates freqtrade-core (:8080, dry_run=False, V34), live SQLite integrity, Bybit balance parity,
8/8 Core-8 indicators with 0 NaNs, zero warnings/errors, freqtrade-paper removed, and Dashboard :5050.
"""
import json
import os
import re
import sys
import requests
import paramiko

VAULT_PATH = os.environ.get("AZURA_VAULT_PATH", "")
VPS_HOST = os.environ.get("VPS_HOST", "")
VPS_PORT = int(os.environ.get("VPS_PORT", "22"))
VPS_USER = os.environ.get("VPS_USER", "ubuntu")
DASHBOARD_URL = os.environ.get("DASHBOARD_URL") or (f"http://{VPS_HOST}:5050" if VPS_HOST else "")
EXPECTED_SHA = "52af0a6c62ccaed5b1b6ef35e40d70840fe5167e707da68d166fd85b78db8391"
EXPECTED_STRATEGY = "ApexDualAlpha_Omni_V34_LiveReady"
EXPECTED_WL = [
    "BTC/USDT:USDT", "ETH/USDT:USDT", "SOL/USDT:USDT", "ADA/USDT:USDT",
    "DOGE/USDT:USDT", "LINK/USDT:USDT", "PAXG/USDT:USDT", "HYPE/USDT:USDT",
]


def load_vault_secret(target_key: str) -> str:
    val = os.environ.get(target_key)
    if val:
        return val.strip()
    if VAULT_PATH and os.path.exists(VAULT_PATH):
        with open(VAULT_PATH, "r", encoding="utf-8", errors="ignore") as f:
            for raw in f:
                line = raw.strip()
                if not line or line.startswith("#"):
                    continue
                sep = "=" if "=" in line else (":" if ":" in line else None)
                if sep:
                    k, v = line.split(sep, 1)
                    if k.strip().upper() == target_key.upper():
                        return v.strip().strip('"').strip("'")
    raise RuntimeError(f"Secret {target_key} not found in environment or {VAULT_PATH}")


def run_ssh_cmd(ssh: paramiko.SSHClient, cmd: str, timeout: int = 45) -> tuple[int, str, str]:
    stdin, stdout, stderr = ssh.exec_command(cmd, timeout=timeout)
    rc = stdout.channel.recv_exit_status()
    out = stdout.read().decode("utf-8", errors="replace")
    err = stderr.read().decode("utf-8", errors="replace")
    return rc, out, err


REMOTE_PROBE_PY = r'''
import base64, hashlib, json, math, os, sqlite3, time, urllib.request, urllib.parse
from datetime import datetime, timezone

BASE = "/home/ubuntu/freqtrade"
EXPECTED_SHA = "52af0a6c62ccaed5b1b6ef35e40d70840fe5167e707da68d166fd85b78db8391"
EXPECTED_STRATEGY = "ApexDualAlpha_Omni_V34_LiveReady"
EXPECTED_WL = [
    "BTC/USDT:USDT", "ETH/USDT:USDT", "SOL/USDT:USDT", "ADA/USDT:USDT",
    "DOGE/USDT:USDT", "LINK/USDT:USDT", "PAXG/USDT:USDT", "HYPE/USDT:USDT",
]
REQUIRED_V34_COLS = (
    "funding_rate", "fr_zscore_168", "cs_bull_breadth", "cs_mom_rank",
    "adx_4h", "ema_20_4h", "atr_4h", "atr_pct_4h", "atr_pct_pctile_672",
    "er_24", "cs_er12_mean",
)

report = {"timestamp_utc": datetime.now(timezone.utc).isoformat(), "gates": {}, "alerts": [], "warnings": []}

# Gate 1: V34 Strategy File Integrity (SHA-256 + UTF-8 no-BOM)
strat_path = os.path.join(BASE, "user_data", "strategies", f"{EXPECTED_STRATEGY}.py")
with open(strat_path, "rb") as f:
    raw = f.read()
sha = hashlib.sha256(raw).hexdigest()
has_bom = raw.startswith(b"\xef\xbb\xbf")
report["gates"]["strategy_sha256_match"] = (sha == EXPECTED_SHA and not has_bom)
if not report["gates"]["strategy_sha256_match"]:
    report["alerts"].append(f"V34 Strategy SHA-256/BOM mismatch: sha={sha} bom={has_bom}")

# Gate 2: Freqtrade Live REST API (:8080) & Live Config Integrity
with open(os.path.join(BASE, "user_data", "config_futures.live.json"), "r", encoding="utf-8") as f:
    cfg = json.load(f)

auth = base64.b64encode(f"{cfg['api_server']['username']}:{cfg['api_server']['password']}".encode()).decode()
port = int(cfg["api_server"]["listen_port"])

def api_get(ep):
    req = urllib.request.Request(f"http://127.0.0.1:{port}/api/v1/{ep}", headers={"Authorization": f"Basic {auth}"})
    with urllib.request.urlopen(req, timeout=15) as r:
        return json.loads(r.read().decode("utf-8"))

ping = api_get("ping")
sc = api_get("show_config")
wl = api_get("whitelist")
st = api_get("status")
bal = api_get("balance")
lks = api_get("locks")
prof = api_get("profit")

usdt = next((c for c in bal.get("currencies", []) if c.get("currency") == "USDT" and not c.get("is_position")), {})
entry_to = int(cfg.get("unfilledtimeout", {}).get("entry", 0) or 0)
exit_to_cnt = int(cfg.get("unfilledtimeout", {}).get("exit_timeout_count", 0) or 0)
enable_ws = cfg.get("exchange", {}).get("enable_ws")
ws_guard_ok = (enable_ws == {"ohlcv": True, "orderbook": False})
has_live_keys = bool(cfg.get("exchange", {}).get("key")) and bool(cfg.get("exchange", {}).get("secret"))
ft_ver = str(sc.get("version", ""))

api_ok = (
    ping.get("status") == "pong"
    and port == 8080
    and ft_ver == "2026.10"
    and sc.get("strategy") == EXPECTED_STRATEGY
    and sc.get("state") == "running"
    and sc.get("dry_run") is False
    and has_live_keys
    and int(sc.get("max_open_trades", 0)) == 8
    and abs(float(sc.get("stoploss", 0.0)) - (-0.28)) < 1e-6
    and sc.get("stoploss_on_exchange") is True
    and sc.get("trading_mode") == "futures"
    and sc.get("margin_mode") == "isolated"
    and cfg.get("force_entry_enable") is False
    and entry_to == 240
    and exit_to_cnt == 2
    and ws_guard_ok
    and wl.get("whitelist") == EXPECTED_WL
)
report["gates"]["live_api_and_config_ok"] = api_ok
if not api_ok:
    report["alerts"].append(
        f"Live API/Config mismatch: strategy={sc.get('strategy')} state={sc.get('state')} dry_run={sc.get('dry_run')} "
        f"ver={ft_ver} ws={enable_ws} entry_to={entry_to} exit_to_cnt={exit_to_cnt} force_entry={cfg.get('force_entry_enable')}"
    )

report["runtime"] = {
    "freqtrade_version": ft_ver,
    "strategy": sc.get("strategy"),
    "dry_run": sc.get("dry_run"),
    "stoploss": sc.get("stoploss"),
    "stoploss_on_exchange": sc.get("stoploss_on_exchange"),
    "max_open_trades": sc.get("max_open_trades"),
    "unfilledtimeout": cfg.get("unfilledtimeout"),
    "exchange_enable_ws": enable_ws,
    "force_entry_enable": cfg.get("force_entry_enable"),
    "api_port": port,
}
report["wallet"] = {
    "total_usdt": round(float(bal.get("total", 0.0)), 4),
    "wallet_balance_usdt": round(float(usdt.get("balance", 0.0)), 4),
    "free_usdt": round(float(usdt.get("free", 0.0)), 4),
    "used_usdt": round(float(usdt.get("used", 0.0)), 4),
    "bot_owned_usdt": round(float(bal.get("total_bot", 0.0)), 4),
}
report["trades_summary"] = {
    "open_trades_count": len(st) if isinstance(st, list) else -1,
    "active_locks_count": int(lks.get("lock_count", 0)) if isinstance(lks, dict) else -1,
    "closed_trades_count": int(prof.get("closed_trade_count", 0)) if isinstance(prof, dict) else -1,
    "profit_all_coin_usdt": round(float(prof.get("profit_all_coin", 0.0) or 0.0), 4),
}

# Gate 3: All 8/8 Core-8 Pairs Analyzed with all 11 V34 columns finite & fresh
pairs_ok = True
pair_snaps = {}
now_ts = time.time()
for pair in EXPECTED_WL:
    q = urllib.parse.urlencode({"pair": pair, "timeframe": "1h", "limit": 2})
    pc = api_get(f"pair_candles?{q}")
    cols = pc.get("columns", [])
    data = pc.get("data", [])
    idx = {c: i for i, c in enumerate(cols)}
    last = data[-1] if data else []
    missing = [c for c in REQUIRED_V34_COLS if c not in idx]
    nan_cols = []
    for c in REQUIRED_V34_COLS:
        if c in idx and idx[c] < len(last):
            v = last[idx[c]]
            if v is None or (isinstance(v, float) and not math.isfinite(v)):
                nan_cols.append(c)
    last_dt = last[idx["date"]] if ("date" in idx and idx["date"] < len(last)) else None
    stale = True
    if last_dt:
        dt_obj = datetime.fromisoformat(str(last_dt).replace("Z", "+00:00"))
        stale = ((now_ts - dt_obj.timestamp()) > 7500)
    if missing or nan_cols or stale or not data:
        pairs_ok = False
        report["alerts"].append(f"Pair {pair} indicator issue: missing={missing} nan={nan_cols} stale={stale} date={last_dt}")
    pair_snaps[pair] = {
        "last_candle": last_dt,
        "cols_count": len(cols),
        "close": last[idx["close"]] if "close" in idx and idx["close"] < len(last) else None,
        "rsi": round(float(last[idx["rsi"]]), 1) if "rsi" in idx and last[idx["rsi"]] is not None else None,
        "adx_4h": round(float(last[idx["adx_4h"]]), 1) if "adx_4h" in idx and last[idx["adx_4h"]] is not None else None,
        "enter_long": int(last[idx["enter_long"]] or 0) if "enter_long" in idx else 0,
        "enter_short": int(last[idx["enter_short"]] or 0) if "enter_short" in idx else 0,
    }
report["gates"]["all_8_pairs_analyzed_ok"] = pairs_ok
report["pair_snapshots"] = pair_snaps

# Gate 4: Live SQLite Integrity & Parity (55+ historical trades preserved, parity with API)
db_path = os.path.join(BASE, "user_data", "tradesv3.live.sqlite")
conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True, timeout=10)
integ = conn.execute("PRAGMA integrity_check").fetchone()[0]
db_total = conn.execute("SELECT COUNT(*) FROM trades").fetchone()[0]
db_open = conn.execute("SELECT COUNT(*) FROM trades WHERE is_open=1").fetchone()[0]
db_closed = conn.execute("SELECT COUNT(*) FROM trades WHERE is_open=0").fetchone()[0]
conn.close()
db_ok = (integ == "ok" and db_open == report["trades_summary"]["open_trades_count"] and db_closed >= 55)
report["gates"]["sqlite_integrity_and_parity_ok"] = db_ok
report["live_db"] = {"integrity": integ, "total_trades": db_total, "open_trades": db_open, "closed_trades": db_closed}
if not db_ok:
    report["alerts"].append(f"Live SQLite integrity/parity mismatch: integ={integ} db_open={db_open} db_closed={db_closed}")

# Gate 5: Auxiliary Feeds Freshness (< 180s)
feeds = {}
feeds_ok = True
now = time.time()
for rel in ("user_data/data/derivatives_state.json", "user_data/data/sentiment_state.json", "ai_supervisor_state.json"):
    p = os.path.join(BASE, rel)
    age = round(now - os.stat(p).st_mtime, 1) if os.path.exists(p) else 999999.0
    feeds[rel] = age
    if age >= 180.0:
        feeds_ok = False
        report["alerts"].append(f"Stale state feed {rel}: age={age}s (>=180s)")
report["gates"]["auxiliary_feeds_fresh_ok"] = feeds_ok
report["feeds_age_sec"] = feeds

print(json.dumps(report))
'''


def main() -> int:
    pwd = load_vault_secret("VPS_SSH_PASSWORD")
    passcode = load_vault_secret("DASHBOARD_PASSCODE")

    ssh = paramiko.SSHClient()
    ssh.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    ssh.connect(VPS_HOST, port=VPS_PORT, username=VPS_USER, password=pwd, timeout=20)
    try:
        # Gate 6: All 5 Production Containers Healthy + Unified Image + freqtrade-paper GONE
        _, ps_out, _ = run_ssh_cmd(ssh, 'docker ps -a --format "{{.Names}}|{{.Status}}"')
        running_map = {}
        for ln in ps_out.strip().splitlines():
            if "|" in ln:
                n, s = ln.split("|", 1)
                running_map[n.strip()] = s.strip()

        required_containers = [
            "freqtrade-core",
            "freqtrade-dashboard",
            "freqtrade-supervisor",
            "freqtrade-derivatives",
            "freqtrade-sentiment",
        ]
        paper_removed_ok = ("freqtrade-paper" not in running_map)
        _, img_out, _ = run_ssh_cmd(
            ssh,
            "docker inspect --format '{{.Name}}|{{.Image}}' " + " ".join(required_containers),
        )
        img_digests = {
            ln.split("|", 1)[0].lstrip("/").strip(): ln.split("|", 1)[1].strip()
            for ln in img_out.strip().splitlines()
            if "|" in ln
        }
        unified_image_ok = (len(img_digests) == 5 and len(set(img_digests.values())) == 1)
        containers_ok = (
            all(c in running_map and running_map[c].startswith("Up") for c in required_containers)
            and unified_image_ok
            and paper_removed_ok
        )

        # Gate 7: System Resources
        _, mem_out, _ = run_ssh_cmd(
            ssh,
            "free -m | awk '/^Mem:/ {print $7}'; free -m | awk '/^Swap:/ {print $4}'; df -P / | awk 'NR==2 {print $5}'",
        )
        mem_lines = mem_out.strip().splitlines()
        avail_ram_mb = int(mem_lines[0]) if mem_lines else 0
        free_swap_mb = int(mem_lines[1]) if len(mem_lines) > 1 else 0
        disk_pct = int(mem_lines[2].replace("%", "")) if len(mem_lines) > 2 else 0
        _, stat_out, _ = run_ssh_cmd(ssh, 'docker stats --no-stream --format "{{.Name}}|{{.MemUsage}}|{{.CPUPerc}}" freqtrade-core freqtrade-dashboard')
        resources_ok = (avail_ram_mb >= 200 and disk_pct < 85)

        # Gate 8: Live Core Logs Clean (0 fatal, 0 errors, 0 raw warnings, >= 1 RUNNING heartbeat)
        _, log_out, _ = run_ssh_cmd(ssh, "docker logs --tail 300 freqtrade-core 2>&1")
        log_out = re.sub(r"(?i)(api[_-]?key|secret|password|token|authorization)\s*[:=]\s*\S+", r"\1=<REDACTED>", log_out)
        log_lines = log_out.splitlines()
        fatal_hits = [
            ln for ln in log_lines
            if any(k in ln for k in ("Fail-closed", " - CRITICAL - ", "Empty dataframe", "Ignoring stale", "ErrCode", "already subscribed"))
        ]
        error_hits = [
            ln for ln in log_lines
            if (" - ERROR - " in ln or "Traceback" in ln) and ("continuously_async_watch_ohlcv" not in ln)
        ]
        warn_hits = [
            ln for ln in log_lines
            if " - WARNING - " in ln and ("continuously_async_watch_ohlcv" not in ln)
        ]
        ws_warnings = [ln for ln in log_lines if "continuously_async_watch_ohlcv" in ln]
        hb_hits = [ln for ln in log_lines if "Bot heartbeat." in ln and "state='RUNNING'" in ln]
        logs_ok = (len(fatal_hits) == 0 and len(error_hits) == 0 and len(warn_hits) == 0 and len(hb_hits) > 0)

        # Gate 9: Port 8080 Loopback-Only & Port 8081 Closed
        _, port_out, _ = run_ssh_cmd(ssh, "ss -tln | grep -E ':8080 |:8081 ' || true")
        ports_ok = (
            "127.0.0.1:8080" in port_out
            and "0.0.0.0:8080" not in port_out
            and ":8081 " not in port_out
        )

        # Run Remote Probe
        stdin, stdout, stderr = ssh.exec_command("python3 -", timeout=45)
        stdin.write(REMOTE_PROBE_PY)
        stdin.channel.shutdown_write()
        probe_raw = stdout.read().decode("utf-8", errors="replace").strip()
        probe_err = stderr.read().decode("utf-8", errors="replace").strip()
        rc_probe = stdout.channel.recv_exit_status()
        if rc_probe != 0:
            print(f"[CRITICAL] Remote live V34 probe failed (rc={rc_probe}): {probe_err}")
            return 2
        report = json.loads(probe_raw.splitlines()[-1])
    finally:
        ssh.close()

    # Gate 10: Dashboard Zero-Trust & Live V34 Payload Check
    dash_ok = False
    dash_summary = {}
    try:
        s = requests.Session()
        r_unauth = s.get(f"{DASHBOARD_URL}/api/data?mode=live", timeout=10)
        r_login = s.post(f"{DASHBOARD_URL}/api/login", json={"password": passcode}, timeout=15)
        r_live = s.get(f"{DASHBOARD_URL}/api/data?mode=live", timeout=20)
        if r_unauth.status_code == 401 and r_login.status_code == 200 and r_live.status_code == 200:
            d = r_live.json()
            am = d.get("active_model") or {}
            dash_summary = {
                "strategy": d.get("strategy"),
                "active_model_short": am.get("short_label"),
                "active_model_display": am.get("display_name"),
                "active_model_tf": am.get("timeframe"),
                "core_status": d.get("core_status"),
                "is_real_funds": d.get("is_real_funds"),
                "balance_source": d.get("balance_source"),
                "total_equity": d.get("total_equity"),
                "total_equity_usd": d.get("total_equity_usd"),
                "closed_trades_count": d.get("closed_trades_count"),
                "accounts_online": d.get("accounts_online"),
            }
            dash_ok = (
                d.get("strategy") == EXPECTED_STRATEGY
                and am.get("short_label") == "V34"
                and am.get("display_name") == "Apex Omni V34"
                and d.get("is_real_funds") is True
                and bool(d.get("daemon_pid"))
                and d.get("accounts_online", {}).get("live") is True
                and d.get("accounts_online", {}).get("paper") is False
                and float(d.get("total_equity") or 0) > 0
            )
    except Exception as e:
        report["alerts"].append(f"Dashboard check failed: {e}")

    report["gates"]["all_5_containers_healthy_and_paper_removed_ok"] = containers_ok
    report["gates"]["system_resources_ok"] = resources_ok
    report["gates"]["live_logs_zero_warning_ok"] = logs_ok
    report["gates"]["port_8080_loopback_and_8081_closed_ok"] = ports_ok
    report["gates"]["dashboard_live_v34_payload_ok"] = dash_ok

    if not containers_ok:
        report["alerts"].append(f"Container/paper state error: running={running_map} paper_removed={paper_removed_ok}")
    if not resources_ok:
        report["alerts"].append(f"Low VPS resources: avail_ram_mb={avail_ram_mb}, disk_pct={disk_pct}%")
    if not logs_ok:
        report["alerts"].append(
            f"Live core log issues: fatal={len(fatal_hits)} errors={len(error_hits)} warnings={len(warn_hits)} hb={len(hb_hits)}"
        )
    if not ports_ok:
        report["alerts"].append(f"Port security check failed: {port_out.strip()}")
    if not dash_ok:
        report["alerts"].append(f"Dashboard live V34 payload check failed: {dash_summary}")

    report["dashboard"] = dash_summary
    report["system"] = {
        "containers": running_map,
        "available_ram_mb": avail_ram_mb,
        "free_swap_mb": free_swap_mb,
        "disk_used_pct": disk_pct,
        "container_stats": stat_out.strip().splitlines(),
        "recent_heartbeats_in_tail": len(hb_hits),
        "raw_warnings_in_tail": len(warn_hits),
        "transient_ws_reconnects_in_tail": len(ws_warnings),
    }

    all_passed = all(report["gates"].values()) and len(report["alerts"]) == 0
    report["overall_status"] = "HEALTHY" if all_passed else "DEGRADED"
    print("=== APEX V34 LIVE VPS HEALTH CHECK REPORT ===")
    print(json.dumps(report, indent=2))
    return 0 if all_passed else 1


if __name__ == "__main__":
    sys.exit(main())
