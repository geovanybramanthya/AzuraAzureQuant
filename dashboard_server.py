"""
AZURA QUANT Dashboard Server (Zero-Trust Multi-Mode Bridge API & Static Host).
Serves the Swiss Editorial 4-view trading desk on :5050 with strict isolation between
Live (:8080, tradesv3.live.sqlite) and Paper (:8081, tradesv3.dryrun.sqlite).
Zero external CDN dependencies, zero stale version fallbacks, read-only SQLite URI access.
"""
import base64
import hashlib
import hmac
import html as html_lib
import http.cookies as http_cookies
import ipaddress
import json
import math
import os
import re
import secrets
import sqlite3
import threading
import time
import urllib.parse
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import ccxt
import psutil
import requests

PORT = 5050
BASE_DIR = Path(__file__).resolve().parent
USER_DATA_DIR = Path("user_data") if Path("user_data").exists() else (BASE_DIR / "user_data")
DASHBOARD_DIR = USER_DATA_DIR / "dashboard"
DB_LIVE_PATH = USER_DATA_DIR / "tradesv3.live.sqlite"
DB_DRY_PATH = USER_DATA_DIR / "tradesv3.dryrun.sqlite"
CONFIG_LIVE_PATH = USER_DATA_DIR / "config_futures.live.json"
CONFIG_PAPER_PATH = USER_DATA_DIR / "config_futures.json"
EQUITY_SNAPSHOTS_FILE = USER_DATA_DIR / "live_equity_snapshots.json"
BENCHMARK_ACTIVE_PATH = DASHBOARD_DIR / "data" / "benchmark_active.json"

CORE8_WHITELIST = [
    "BTC/USDT:USDT",
    "ETH/USDT:USDT",
    "SOL/USDT:USDT",
    "ADA/USDT:USDT",
    "DOGE/USDT:USDT",
    "LINK/USDT:USDT",
    "PAXG/USDT:USDT",
    "HYPE/USDT:USDT",
]

# --- ZERO-TRUST SECURITY CONFIGURATION ---
DASHBOARD_PASSWORD = os.environ.get("DASHBOARD_PASSWORD", "")
SECRET_FILE = USER_DATA_DIR / ".dashboard_secret"
ALLOWED_IPS_FILE = USER_DATA_DIR / "allowed_ips.json"
SESSION_FILE = USER_DATA_DIR / "dashboard_sessions.json"
TRUSTED_PROXIES = {"127.0.0.1", "::1", "localhost"}
SESSION_TTL = 7 * 24 * 3600
MAX_FAILED_ATTEMPTS = 5
LOCKOUT_DURATION = 15 * 60

_security_lock = threading.RLock()
_active_sessions: dict = {}
_ip_lockouts: dict = {}
_failed_login_attempts: dict = {}

# Runtime TTL caches (lightweight in-memory, low VPS RAM)
_bybit_balance_cache = {"time": 0.0, "data": None}
_paper_balance_cache = {"time": 0.0, "data": None}
_tickers_cache = {"time": 0.0, "data": {}}
_candles_cache: dict = {}
_market_intel_cache: dict = {}
_benchmark_cache = {"time": 0.0, "data": None}
_cache_lock = threading.RLock()

MIME_TYPES = {
    ".html": "text/html; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".js": "application/javascript; charset=utf-8",
    ".mjs": "application/javascript; charset=utf-8",
    ".json": "application/json; charset=utf-8",
    ".woff2": "font/woff2",
    ".svg": "image/svg+xml",
    ".ico": "image/x-icon",
    ".png": "image/png",
}

PUBLIC_ASSET_PATHS = {
    "/assets/css/fonts.css",
    "/assets/css/tokens.css",
    "/assets/css/auth.css",
}


def _get_server_secret() -> str:
    env_secret = os.environ.get("DASHBOARD_SECRET")
    if env_secret and len(env_secret) >= 32:
        return env_secret
    if SECRET_FILE.exists():
        try:
            s = SECRET_FILE.read_text(encoding="utf-8").strip()
            if len(s) >= 32:
                return s
        except Exception:
            pass
    new_secret = secrets.token_hex(32)
    try:
        SECRET_FILE.parent.mkdir(parents=True, exist_ok=True)
        SECRET_FILE.write_text(new_secret, encoding="utf-8")
    except Exception:
        pass
    return new_secret


SERVER_SECRET = _get_server_secret()


def sign_session_token(raw_token: str) -> str:
    sig = hmac.new(SERVER_SECRET.encode("utf-8"), raw_token.encode("utf-8"), hashlib.sha256).hexdigest()
    return f"{raw_token}.{sig}"


def verify_session_token(signed_token: str) -> str:
    if not signed_token or "." not in signed_token:
        return ""
    try:
        raw_token, sig = signed_token.rsplit(".", 1)
        expected = hmac.new(SERVER_SECRET.encode("utf-8"), raw_token.encode("utf-8"), hashlib.sha256).hexdigest()
        if hmac.compare_digest(sig, expected):
            return raw_token
    except Exception:
        pass
    return ""


def _load_security_state():
    global _active_sessions, _ip_lockouts, _failed_login_attempts
    if not SESSION_FILE.exists():
        return
    try:
        data = json.loads(SESSION_FILE.read_text(encoding="utf-8"))
        now = time.time()
        _active_sessions = {k: v for k, v in data.get("sessions", {}).items() if v.get("expires", 0) > now}
        _ip_lockouts = {k: v for k, v in data.get("lockouts", {}).items() if v > now}
        _failed_login_attempts = {
            k: [t for t in v if now - t < LOCKOUT_DURATION]
            for k, v in data.get("failed_attempts", {}).items()
            if v
        }
    except Exception:
        pass


def _save_security_state():
    with _security_lock:
        try:
            SESSION_FILE.parent.mkdir(parents=True, exist_ok=True)
            now = time.time()
            payload = {
                "sessions": {k: v for k, v in _active_sessions.items() if v.get("expires", 0) > now},
                "lockouts": {k: v for k, v in _ip_lockouts.items() if v > now},
                "failed_attempts": _failed_login_attempts,
                "saved_at": now,
            }
            tmp = SESSION_FILE.with_suffix(".json.tmp")
            tmp.write_text(json.dumps(payload, indent=2), encoding="utf-8")
            os.replace(tmp, SESSION_FILE)
        except Exception as e:
            print("Warning saving security state:", e)


_load_security_state()


def get_ip_whitelist_config() -> dict:
    if ALLOWED_IPS_FILE.exists():
        try:
            cfg = json.loads(ALLOWED_IPS_FILE.read_text(encoding="utf-8"))
            if isinstance(cfg, dict):
                return {
                    "enabled": bool(cfg.get("enabled", False)),
                    "allowed_ips": list(cfg.get("allowed_ips", [])),
                }
        except Exception:
            pass
    return {"enabled": False, "allowed_ips": ["127.0.0.1", "::1"]}


def is_ip_whitelisted(client_ip: str) -> tuple[bool, str]:
    cfg = get_ip_whitelist_config()
    if not cfg.get("enabled", False):
        return True, "Whitelist disabled"
    allowed_list = cfg.get("allowed_ips", [])
    if not allowed_list:
        return True, "Empty whitelist"
    try:
        ip_obj = ipaddress.ip_address(client_ip)
        for entry in allowed_list:
            entry = str(entry).strip()
            if not entry:
                continue
            try:
                if "/" in entry:
                    if ip_obj in ipaddress.ip_network(entry, strict=False):
                        return True, f"Matched {entry}"
                elif ip_obj == ipaddress.ip_address(entry):
                    return True, f"Matched {entry}"
            except ValueError:
                if client_ip == entry:
                    return True, f"Matched {entry}"
        return False, "IP not in allowed whitelist"
    except Exception:
        return (client_ip in allowed_list), "Fallback match"


def is_trusted_proxy_ip(ip_str: str) -> bool:
    return ip_str in TRUSTED_PROXIES


def get_client_ip(handler) -> str:
    remote_ip = handler.client_address[0] if handler.client_address else "0.0.0.0"
    if is_trusted_proxy_ip(remote_ip):
        fwd = handler.headers.get("X-Forwarded-For")
        if fwd:
            return fwd.split(",")[0].strip()
        real_ip = handler.headers.get("X-Real-IP")
        if real_ip:
            return real_ip.strip()
    return remote_ip


def is_ip_locked(ip: str) -> tuple[bool, int]:
    with _security_lock:
        now = time.time()
        unlock_at = _ip_lockouts.get(ip, 0)
        if unlock_at > now:
            return True, int(unlock_at - now)
        if ip in _ip_lockouts:
            del _ip_lockouts[ip]
        return False, 0


def record_login_attempt(ip: str, success: bool):
    with _security_lock:
        now = time.time()
        if success:
            _failed_login_attempts.pop(ip, None)
            _ip_lockouts.pop(ip, None)
            _save_security_state()
            return
        attempts = [t for t in _failed_login_attempts.get(ip, []) if now - t < LOCKOUT_DURATION]
        attempts.append(now)
        _failed_login_attempts[ip] = attempts
        if len(attempts) >= MAX_FAILED_ATTEMPTS:
            _ip_lockouts[ip] = now + LOCKOUT_DURATION
            _failed_login_attempts[ip] = []
        _save_security_state()


def create_session(ip: str) -> str:
    raw = secrets.token_urlsafe(32)
    signed = sign_session_token(raw)
    with _security_lock:
        _active_sessions[raw] = {
            "ip": ip,
            "created": time.time(),
            "expires": time.time() + SESSION_TTL,
        }
        _save_security_state()
    return signed


def validate_session(token: str) -> bool:
    if not token:
        return False
    raw = verify_session_token(token)
    if not raw:
        return False
    with _security_lock:
        info = _active_sessions.get(raw)
        if not info:
            return False
        if info.get("expires", 0) < time.time():
            _active_sessions.pop(raw, None)
            _save_security_state()
            return False
        return True


def get_cookie_value(handler, cookie_name: str) -> str:
    cookie_header = handler.headers.get("Cookie", "")
    if not cookie_header:
        return ""
    try:
        c = http_cookies.SimpleCookie()
        c.load(cookie_header)
        if cookie_name in c:
            return c[cookie_name].value
    except Exception:
        pass
    return ""


def check_auth(handler, client_ip: str = None) -> bool:
    ip = client_ip or get_client_ip(handler)
    locked, _ = is_ip_locked(ip)
    if locked:
        return False
    for cname in ("apex_session", "session_token"):
        tok = get_cookie_value(handler, cname)
        if tok and validate_session(tok):
            return True
    auth_hdr = handler.headers.get("Authorization", "")
    if auth_hdr.startswith("Bearer "):
        tok = auth_hdr[7:].strip()
        if validate_session(tok):
            return True
    return False


def add_security_headers(handler, cacheable: bool = False):
    handler.send_header("X-Frame-Options", "DENY")
    handler.send_header("X-Content-Type-Options", "nosniff")
    handler.send_header("Referrer-Policy", "strict-origin-when-cross-origin")
    handler.send_header(
        "Content-Security-Policy",
        "default-src 'self'; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'; "
        "font-src 'self'; img-src 'self' data: blob:; connect-src 'self'; frame-ancestors 'none'; "
        "base-uri 'self'; form-action 'self'",
    )
    if cacheable:
        handler.send_header("Cache-Control", "public, max-age=86400")
    else:
        handler.send_header("Cache-Control", "no-store, no-cache, must-revalidate, max-age=0")
        handler.send_header("Pragma", "no-cache")
        handler.send_header("Expires", "0")


# --- MODE & FREQTRADE LOOPBACK BRIDGE HELPERS ---
def normalize_mode(mode: str | None) -> str:
    m = (mode or "live").strip().lower()
    if m in ("paper", "dryrun"):
        return "paper"
    return "live"


def get_active_db_path(mode: str | None = None) -> Path:
    if mode in ("dryrun", "paper"):
        return DB_DRY_PATH
    if mode == "live":
        return DB_LIVE_PATH
    if DB_LIVE_PATH.exists() and DB_LIVE_PATH.stat().st_size > 0:
        return DB_LIVE_PATH
    return DB_DRY_PATH


def get_config_path_for_mode(mode: str | None) -> Path:
    return CONFIG_LIVE_PATH if normalize_mode(mode) == "live" else CONFIG_PAPER_PATH


def _get_ft_api_target(mode: str) -> tuple[str, tuple[str, str]]:
    is_live = normalize_mode(mode) == "live"
    cfg_path = CONFIG_LIVE_PATH if is_live else CONFIG_PAPER_PATH
    default_port = 8080 if is_live else 8081
    if cfg_path.exists():
        try:
            cfg = json.loads(cfg_path.read_text(encoding="utf-8"))
            api = cfg.get("api_server", {})
            port = int(api.get("listen_port", default_port))
            user = str(api.get("username", ""))
            pwd = str(api.get("password", ""))
            return f"http://127.0.0.1:{port}", (user, pwd)
        except Exception:
            pass
    return f"http://127.0.0.1:{default_port}", ("", "")


def _ft_api_get(mode: str, endpoint: str, timeout: float = 6.0):
    base_url, auth = _get_ft_api_target(mode)
    try:
        res = requests.get(f"{base_url}/api/v1/{endpoint}", auth=auth, timeout=timeout)
        if res.status_code == 200:
            return res.json()
    except Exception:
        pass
    return None


def _cmd_matches_mode(cmd_str: str, mode: str | None = None) -> bool:
    if "freqtrade" not in cmd_str or "trade" not in cmd_str:
        return False
    is_paper_proc = ("config_futures.json" in cmd_str and "config_futures.live.json" not in cmd_str)
    is_live_proc = ("config_futures.live.json" in cmd_str)
    if mode in ("dryrun", "paper"):
        return is_paper_proc
    if mode == "live":
        return is_live_proc
    return True


def get_freqtrade_pid(mode: str | None = None):
    candidates = []
    for proc in psutil.process_iter(["pid", "name", "cmdline"]):
        try:
            cmd = " ".join(proc.info.get("cmdline") or [])
            if _cmd_matches_mode(cmd, mode=mode):
                candidates.append(proc.info["pid"])
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            pass
    return candidates[-1] if candidates else None


def get_freqtrade_strategy(mode: str | None = None) -> str:
    for proc in psutil.process_iter(["pid", "name", "cmdline"]):
        try:
            cmdline = proc.info.get("cmdline") or []
            cmd_str = " ".join(cmdline)
            if _cmd_matches_mode(cmd_str, mode=mode) and "--strategy" in cmdline:
                idx = cmdline.index("--strategy")
                if idx + 1 < len(cmdline):
                    return cmdline[idx + 1]
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            pass
    sc = _ft_api_get(normalize_mode(mode), "show_config", timeout=3.0)
    if isinstance(sc, dict) and sc.get("strategy"):
        return str(sc["strategy"])
    return ""


def get_session_start_time(mode: str = "live") -> str:
    for proc in psutil.process_iter(["pid", "name", "cmdline", "create_time"]):
        try:
            cmd = " ".join(proc.info.get("cmdline") or [])
            if _cmd_matches_mode(cmd, mode=mode):
                ct = proc.info.get("create_time")
                if ct:
                    return datetime.fromtimestamp(ct, tz=timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            pass
    db_file = get_active_db_path(mode)
    if db_file.exists():
        try:
            db_posix = db_file.resolve().as_posix()
            with sqlite3.connect(f"file:{db_posix}?mode=ro", uri=True, timeout=5.0) as conn:
                conn.execute("PRAGMA busy_timeout = 15000;")
                row = conn.execute("SELECT MIN(open_date) FROM trades").fetchone()
                if row and row[0]:
                    return str(row[0])[:16] + " UTC"
        except Exception:
            pass
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")


def _parse_db_utc(val):
    if not val:
        return None
    s = str(val).strip()
    for fmt in ("%Y-%m-%d %H:%M:%S.%f", "%Y-%m-%d %H:%M:%S", "%Y-%m-%dT%H:%M:%S.%fZ", "%Y-%m-%dT%H:%M:%SZ"):
        try:
            return datetime.strptime(s, fmt).replace(tzinfo=timezone.utc)
        except ValueError:
            continue
    try:
        dt = datetime.fromisoformat(s.replace("Z", "+00:00"))
        return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
    except Exception:
        return None


def get_bybit_live_balance() -> dict:
    with _cache_lock:
        now = time.time()
        if _bybit_balance_cache["data"] and (now - _bybit_balance_cache["time"] < 20):
            return _bybit_balance_cache["data"]

    equity_usdt = 0.0
    wallet_usdt = 0.0
    free_usdt = 0.0
    used_usdt = 0.0
    unrealised_pnl_usdt = 0.0
    equity_usd = 0.0
    usdt_usd_rate = 1.0
    has_live_keys = False
    positions = []
    source = "unavailable"
    balance_ok = False

    # Primary: Direct read-only Bybit V5 Unified Wallet API (exact USDT equity + exact Bybit USD UI equity, zero UPL double-count)
    if CONFIG_LIVE_PATH.exists():
        try:
            cfg = json.loads(CONFIG_LIVE_PATH.read_text(encoding="utf-8"))
            exch = cfg.get("exchange", {})
            key = exch.get("key")
            secret = exch.get("secret")
            if key and secret:
                has_live_keys = True
                exchange = ccxt.bybit({
                    "apiKey": key,
                    "secret": secret,
                    "enableRateLimit": True,
                    "options": {"defaultType": "swap", "adjustForTimeDifference": True, "recvWindow": 10000},
                    "timeout": 7000,
                })
                wb = exchange.private_get_v5_account_wallet_balance({"accountType": "UNIFIED"})
                acct_list = wb.get("result", {}).get("list", [])
                if acct_list:
                    acct = acct_list[0]
                    coins = acct.get("coin", [])
                    usdt_c = next((c for c in coins if c.get("coin") == "USDT"), None)
                    if usdt_c is not None:
                        wallet_usdt = float(usdt_c.get("walletBalance") or 0.0)
                        equity_usdt = float(usdt_c.get("equity") or wallet_usdt)
                        unrealised_pnl_usdt = float(usdt_c.get("unrealisedPnl") or 0.0)
                        used_usdt = (
                            float(usdt_c.get("totalPositionIM") or 0.0)
                            + float(usdt_c.get("totalOrderIM") or 0.0)
                            + float(usdt_c.get("locked") or 0.0)
                        )
                        free_usdt = max(0.0, wallet_usdt - used_usdt)
                        raw_usd = acct.get("totalEquity") or usdt_c.get("usdValue")
                        equity_usd = float(raw_usd) if raw_usd not in (None, "") else equity_usdt
                        usdt_usd_rate = (equity_usd / equity_usdt) if equity_usdt > 0 else 1.0
                        st_api = _ft_api_get("live", "status", timeout=4.0)
                        positions = st_api if isinstance(st_api, list) else []
                        balance_ok = True
                        source = "bybit_unified_direct"
        except Exception as e:
            print("Warning fetching direct Bybit unified balance, falling back to Freqtrade API:", e)

    # Fallback: Freqtrade :8080 loopback REST API
    # Note: In Freqtrade 2026.10 Futures RPC._rpc_balance:
    #   bal_api["total"] = free_USDT + sum(pos.collateral + unrealized_pnl)  [TOTAL EQUITY]
    #   usdt["balance"]  = walletBalance (USDT excluding unrealized PnL)     [WALLET BALANCE]
    if not balance_ok:
        bal_api = _ft_api_get("live", "balance", timeout=5.0)
        st_api = _ft_api_get("live", "status", timeout=5.0)
        if isinstance(bal_api, dict) and "total" in bal_api:
            usdt = next(
                (c for c in bal_api.get("currencies", []) if c.get("currency") == "USDT" and not c.get("is_position")),
                {},
            )
            equity_usdt = float(bal_api["total"])
            wallet_usdt = float(usdt["balance"]) if usdt.get("balance") is not None else equity_usdt
            free_usdt = float(usdt["free"]) if usdt.get("free") is not None else max(0.0, wallet_usdt)
            used_usdt = float(usdt["used"]) if usdt.get("used") is not None else max(0.0, wallet_usdt - free_usdt)
            unrealised_pnl_usdt = equity_usdt - wallet_usdt
            val_usd = bal_api.get("value")
            equity_usd = float(val_usd) if val_usd not in (None, 0, 0.0) else equity_usdt
            usdt_usd_rate = (equity_usd / equity_usdt) if equity_usdt > 0 else 1.0
            positions = st_api if isinstance(st_api, list) else []
            has_live_keys = True
            balance_ok = True
            source = "freqtrade_live_api"
        else:
            with _cache_lock:
                if _bybit_balance_cache["data"]:
                    return _bybit_balance_cache["data"]

    res = {
        "total_equity": round(equity_usdt, 2),
        "total_equity_exact": equity_usdt,
        "total_equity_usd": round(equity_usd, 2),
        "usdt_usd_rate": round(usdt_usd_rate, 6),
        "wallet_balance": round(wallet_usdt, 2),
        "free_collateral": round(free_usdt, 2),
        "used_margin": round(used_usdt, 2),
        "unrealised_pnl": round(unrealised_pnl_usdt, 2),
        "has_live_keys": has_live_keys,
        "balance_ok": balance_ok,
        "source": source,
        "positions_count": len(positions),
        "updated_at": time.time(),
    }
    with _cache_lock:
        _bybit_balance_cache["time"] = time.time()
        _bybit_balance_cache["data"] = res
    return res


def get_paper_live_balance() -> dict:
    with _cache_lock:
        now = time.time()
        if _paper_balance_cache["data"] and (now - _paper_balance_cache["time"] < 10):
            return _paper_balance_cache["data"]

    bal_api = _ft_api_get("paper", "balance", timeout=4.0)
    if isinstance(bal_api, dict) and "total" in bal_api:
        usdt = next(
            (c for c in bal_api.get("currencies", []) if c.get("currency") == "USDT" and not c.get("is_position")),
            {},
        )
        equity_usdt = float(bal_api["total"])
        wallet_usdt = float(usdt["balance"]) if usdt.get("balance") is not None else equity_usdt
        free_usdt = float(usdt["free"]) if usdt.get("free") is not None else max(0.0, wallet_usdt)
        used_usdt = float(usdt["used"]) if usdt.get("used") is not None else max(0.0, wallet_usdt - free_usdt)
        res = {
            "total_equity": round(equity_usdt, 2),
            "wallet_balance": round(wallet_usdt, 2),
            "free_collateral": round(free_usdt, 2),
            "used_margin": round(used_usdt, 2),
            "unrealised_pnl": round(equity_usdt - wallet_usdt, 2),
            "balance_ok": True,
            "source": "freqtrade_paper_api",
            "updated_at": time.time(),
        }
        with _cache_lock:
            _paper_balance_cache["time"] = time.time()
            _paper_balance_cache["data"] = res
        return res

    with _cache_lock:
        if _paper_balance_cache["data"]:
            return _paper_balance_cache["data"]
    return {"balance_ok": False, "source": "sqlite_fallback"}


def get_config_info(mode: str | None = None) -> dict:
    is_live = normalize_mode(mode) == "live"
    cfg_file = CONFIG_LIVE_PATH if is_live else CONFIG_PAPER_PATH
    whitelist = list(CORE8_WHITELIST)
    max_open_trades = 8
    initial_wallet = 205.20

    if is_live:
        bybit_bal = get_bybit_live_balance()
        initial_wallet = bybit_bal["wallet_balance"]

    if cfg_file.exists():
        try:
            cfg = json.loads(cfg_file.read_text(encoding="utf-8"))
            if not is_live:
                initial_wallet = float(cfg.get("dry_run_wallet", 205.20))
            wl = cfg.get("exchange", {}).get("pair_whitelist")
            if wl and isinstance(wl, list):
                whitelist = wl
            max_open_trades = int(cfg.get("max_open_trades", 8))
        except Exception:
            pass

    return {
        "initial_wallet": initial_wallet,
        "whitelist": whitelist,
        "max_open_trades": max_open_trades,
        "is_live": is_live,
    }


def get_or_update_live_equity_curve(current_equity: float, pnl_pct: float = 0.0) -> list:
    snapshots = []
    if EQUITY_SNAPSHOTS_FILE.exists():
        try:
            snapshots = json.loads(EQUITY_SNAPSHOTS_FILE.read_text(encoding="utf-8"))
        except Exception:
            snapshots = []
    now_utc = datetime.now(timezone.utc)
    now_str = now_utc.strftime("%Y-%m-%d %H:%M")
    if not snapshots:
        snapshots.append({"time": now_str, "equity": round(current_equity, 2), "pnl_pct": round(pnl_pct, 2)})
    else:
        last_time = snapshots[-1].get("time", "")
        if last_time != now_str and abs(float(snapshots[-1].get("equity", 0)) - current_equity) >= 0.01:
            snapshots.append({"time": now_str, "equity": round(current_equity, 2), "pnl_pct": round(pnl_pct, 2)})
            snapshots = snapshots[-600:]
            try:
                EQUITY_SNAPSHOTS_FILE.parent.mkdir(parents=True, exist_ok=True)
                EQUITY_SNAPSHOTS_FILE.write_text(json.dumps(snapshots, indent=2), encoding="utf-8")
            except Exception:
                pass
        else:
            snapshots[-1]["equity"] = round(current_equity, 2)
            snapshots[-1]["pnl_pct"] = round(pnl_pct, 2)
    return snapshots


def get_dryrun_equity_curve() -> list:
    db_path = DB_DRY_PATH
    start_bal = float(get_config_info(mode="paper").get("initial_wallet", 205.20))
    now_str = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M")
    if not db_path.exists():
        return [{"time": now_str, "equity": round(start_bal, 2), "pnl_pct": 0.0}]
    conn = None
    try:
        db_posix = db_path.resolve().as_posix()
        conn = sqlite3.connect(f"file:{db_posix}?mode=ro", uri=True, timeout=15.0)
        conn.execute("PRAGMA busy_timeout = 15000;")
        if not conn.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='trades'").fetchone():
            return [{"time": now_str, "equity": round(start_bal, 2), "pnl_pct": 0.0}]
        rows = conn.execute(
            "SELECT close_date, close_profit_abs, close_profit, stake_amount, leverage FROM trades WHERE is_open = 0 ORDER BY id ASC"
        ).fetchall()
        running_equity = start_bal
        start_time_str = str(rows[0][0]).replace("T", " ")[:16] if (rows and rows[0][0]) else now_str
        curve = [{"time": start_time_str, "equity": round(start_bal, 2), "pnl_pct": 0.0}]
        for r in rows:
            c_date = r[0] or ""
            p_usd = float(r[1]) if r[1] is not None else float(r[2] or 0.0) * float(r[3] or 25.0) * float(r[4] or 3.0)
            running_equity += p_usd
            t_str = str(c_date).replace("T", " ")[:16] if c_date else now_str
            curve.append({
                "time": t_str,
                "equity": round(running_equity, 2),
                "pnl_pct": round(((running_equity - start_bal) / start_bal) * 100.0, 2) if start_bal > 0 else 0.0,
            })
        if curve[-1]["time"] != now_str:
            curve.append({
                "time": now_str,
                "equity": round(running_equity, 2),
                "pnl_pct": round(((running_equity - start_bal) / start_bal) * 100.0, 2) if start_bal > 0 else 0.0,
            })
        return curve
    except Exception as e:
        print("Error calculating paper equity curve:", e)
        return [{"time": now_str, "equity": round(start_bal, 2), "pnl_pct": 0.0}]
    finally:
        if conn is not None:
            try:
                conn.close()
            except Exception:
                pass


_CORE8_BASES = {p.split("/")[0].upper() for p in CORE8_WHITELIST}

_HIGH_IMPACT_EVENT_TYPES = {
    "SECURITY_INCIDENT",
    "EXCHANGE_HALT",
    "MACRO_POLICY",
    "REGULATORY",
    "SYSTEMIC_CRASH",
    "PROTOCOL_EXPLOIT",
}

_MEDIUM_IMPACT_EVENT_TYPES = {
    "ETF_FLOW",
    "WHALE_FLOW",
    "LIQUIDATION_CASCADE",
    "EXCHANGE_LISTING",
}


def _safe_http_url(url) -> str:
    s = _safe_str(url)
    if s.startswith("https://") or s.startswith("http://"):
        return s
    return ""


def _enrich_news_screening(data: dict) -> dict:
    """
    Build a deterministic, at-a-glance News Layer V3.1 screening intelligence
    payload for the Overview dashboard card without altering legacy fields.
    """
    nl_contract = _safe_str(data.get("nl_v3_contract_version"))
    nl_version = "NL-V3.1" if nl_contract.startswith("3.") else (f"NL-V{nl_contract}" if nl_contract else "NL-V3.1")

    v35 = data.get("v35_asymmetric") if isinstance(data.get("v35_asymmetric"), dict) else {}
    pair_guards_raw = v35.get("pair_guards") if isinstance(v35.get("pair_guards"), dict) else {}
    active_guards = []
    if _safe_bool(v35.get("systemic_halt"), False):
        active_guards.append({"pair": "ALL", "side": "SYSTEMIC HALT", "reason": "Systemic crisis halt active"})
    if _safe_bool(v35.get("global_long_block"), False):
        active_guards.append({"pair": "ALL", "side": "LONG BLOCK", "reason": "Global long entry guard active"})
    if _safe_bool(v35.get("global_short_block"), False):
        active_guards.append({"pair": "ALL", "side": "SHORT BLOCK", "reason": "Global short entry guard active"})
    for pair_key, pg in pair_guards_raw.items():
        if not isinstance(pg, dict):
            continue
        sym = str(pair_key).split("/")[0].upper()
        reason = _safe_str(pg.get("reason"), "Policy guard active")
        if _safe_bool(pg.get("long_block"), False):
            active_guards.append({"pair": sym, "side": "LONG BLOCK", "reason": reason})
        if _safe_bool(pg.get("short_block"), False):
            active_guards.append({"pair": sym, "side": "SHORT BLOCK", "reason": reason})

    macro_cal = data.get("macro_calendar") if isinstance(data.get("macro_calendar"), dict) else {}
    next_ev = macro_cal.get("next_event") if isinstance(macro_cal.get("next_event"), dict) else {}
    active_ev = macro_cal.get("active_event") if isinstance(macro_cal.get("active_event"), dict) else {}
    raw_upcoming = macro_cal.get("upcoming_events") if isinstance(macro_cal.get("upcoming_events"), list) else []
    upcoming_events = []
    for uev in raw_upcoming[:6]:
        if not isinstance(uev, dict):
            continue
        ev_type_u = _safe_str(uev.get("event_type"))
        ev_title_u = _safe_str(uev.get("title"))
        if not ev_type_u and not ev_title_u:
            continue
        upcoming_events.append({
            "id": _safe_str(uev.get("id")),
            "event_type": ev_type_u or "EVENT",
            "title": ev_title_u or ev_type_u,
            "timestamp_utc": _safe_str(uev.get("timestamp_utc")),
            "minutes_to_event": _safe_float(uev.get("minutes_to_event")),
            "impact": _safe_str(uev.get("impact"), "MEDIUM").upper(),
            "source_type": _safe_str(uev.get("source_type"), "CALENDAR").upper(),
            "confidence": _safe_str(uev.get("confidence"), "OFFICIAL").upper(),
            "news_mentions": int(_safe_float(uev.get("news_mentions"), 0.0) or 0),
            "source_title": _safe_str(uev.get("source_title")),
            "source_link": _safe_http_url(uev.get("source_link")),
        })

    if not upcoming_events and next_ev:
        upcoming_events.append({
            "id": _safe_str(next_ev.get("id")),
            "event_type": _safe_str(next_ev.get("event_type"), "EVENT"),
            "title": _safe_str(next_ev.get("title")),
            "timestamp_utc": _safe_str(next_ev.get("timestamp_utc")),
            "minutes_to_event": _safe_float(macro_cal.get("minutes_to_next_event")),
            "impact": _safe_str(next_ev.get("impact"), "HIGH").upper(),
            "source_type": "CALENDAR",
            "confidence": "OFFICIAL",
            "news_mentions": 0,
            "source_title": "",
            "source_link": "",
        })

    primary_next = upcoming_events[0] if upcoming_events else None
    macro_window = {
        "state": _safe_str(macro_cal.get("window_state"), "NONE"),
        "pad_eligible": _safe_bool(macro_cal.get("pad_eligible"), False),
        "active_event_title": _safe_str(active_ev.get("title")),
        "next_event_title": _safe_str(primary_next["title"]) if primary_next else _safe_str(next_ev.get("title")),
        "next_event_type": _safe_str(primary_next["event_type"]) if primary_next else _safe_str(next_ev.get("event_type")),
        "next_event_source": _safe_str(primary_next["source_type"]) if primary_next else "CALENDAR",
        "minutes_to_next": primary_next["minutes_to_event"] if primary_next else _safe_float(macro_cal.get("minutes_to_next_event")),
        "upcoming_events": upcoming_events,
        "news_extracted_count": int(_safe_float(macro_cal.get("news_extracted_count"), 0.0) or 0),
        "news_matched_total": int(_safe_float(macro_cal.get("news_matched_total"), 0.0) or 0),
    }

    fast_shock = data.get("fast_shock") if isinstance(data.get("fast_shock"), dict) else {}
    raw_feed = data.get("recent_feed") if isinstance(data.get("recent_feed"), list) else []

    sev_base_map = {1: 18, 2: 38, 3: 58, 4: 78, 5: 92}
    screened_items = []
    for raw in raw_feed:
        if not isinstance(raw, dict):
            continue
        title = _safe_str(raw.get("title"))
        if not title:
            continue
        sev = int(_clamp(_safe_float(raw.get("severity"), 1.0) or 1.0, 1, 5))
        comp = _safe_float(raw.get("compound_score"), _safe_float(raw.get("score"), 0.0)) or 0.0
        corrob = max(1, int(_safe_float(raw.get("corroboration_count"), 1.0) or 1))
        blackout = _safe_bool(raw.get("blackout"), False)
        is_halt = _safe_bool(raw.get("is_exchange_halt"), False)
        is_shock = _safe_bool(raw.get("is_shock"), False)
        shock_elig = _safe_bool(raw.get("shock_eligible"), False)
        ev_type = _safe_str(raw.get("event_type"), "MARKET_FLOW").upper()
        direction = _safe_str(raw.get("direction"), "NEUTRAL").upper()
        raw_pairs = raw.get("pairs") if isinstance(raw.get("pairs"), list) else []
        bp_pairs = raw.get("blackout_pairs") if isinstance(raw.get("blackout_pairs"), list) else []
        norm_pairs = []
        for p in list(raw_pairs) + list(bp_pairs):
            sym = str(p).split("/")[0].upper().strip()
            if sym and sym not in norm_pairs:
                norm_pairs.append(sym)
        core8_hit = any(sym in _CORE8_BASES for sym in norm_pairs)

        score = sev_base_map.get(sev, 18)
        if blackout or is_halt:
            score += 22
        if is_shock:
            score += 14
        elif shock_elig:
            score += 8
        score += min(12, max(0, corrob - 1) * 6)
        score += int(round(min(1.0, abs(comp)) * 12.0))
        if ev_type in _HIGH_IMPACT_EVENT_TYPES:
            score += 8
        elif ev_type in _MEDIUM_IMPACT_EVENT_TYPES:
            score += 4
        if core8_hit:
            score += 6
        impact_score = int(_clamp(score, 5, 99))

        if blackout or is_halt or impact_score >= 80:
            risk_tier = "CRITICAL"
        elif is_shock or impact_score >= 60:
            risk_tier = "HIGH"
        elif impact_score >= 38:
            risk_tier = "WATCH"
        else:
            risk_tier = "LOW"

        if blackout:
            policy_effect = "ENTRY BLOCKED"
        elif is_halt:
            policy_effect = "EXCHANGE HALT"
        elif is_shock and direction == "BEARISH":
            policy_effect = "BEAR SHOCK"
        elif is_shock and direction == "BULLISH":
            policy_effect = "BULL SHOCK"
        elif ev_type == "MACRO_POLICY":
            policy_effect = "MACRO CATALYST"
        else:
            policy_effect = "MONITOR"

        blackout_reason = _safe_str(raw.get("blackout_reason"))
        if blackout_reason:
            impact_reason = blackout_reason
        else:
            parts = [f"Severity {sev}/5"]
            if corrob > 1:
                parts.append(f"Confirmed by {corrob} sources")
            if core8_hit:
                parts.append("Core-8: " + ", ".join(s for s in norm_pairs if s in _CORE8_BASES)[:32])
            elif norm_pairs:
                parts.append("Pairs: " + ", ".join(norm_pairs[:3]))
            if abs(comp) >= 0.35:
                parts.append(f"Strong {direction.lower()} polarity ({comp:+.2f})")
            impact_reason = " · ".join(parts)

        screened_items.append({
            "title": title,
            "source": _safe_str(raw.get("source"), "Feed"),
            "link": _safe_http_url(raw.get("link")),
            "published_at": _safe_str(raw.get("published_at") or raw.get("published")),
            "published_wib": _safe_str(raw.get("published_wib")),
            "impact_score": impact_score,
            "risk_tier": risk_tier,
            "policy_effect": policy_effect,
            "direction": direction,
            "event_type": ev_type,
            "severity": sev,
            "compound_score": round(float(comp), 3),
            "corroboration_count": corrob,
            "pairs": norm_pairs[:5],
            "core8_hit": core8_hit,
            "blackout": blackout,
            "is_shock": is_shock,
            "impact_reason": impact_reason,
        })

    tier_rank = {"CRITICAL": 0, "HIGH": 1, "WATCH": 2, "LOW": 3}
    screened_items.sort(
        key=lambda x: (
            tier_rank.get(x["risk_tier"], 3),
            -x["impact_score"],
            x["published_at"] or "",
        )
    )
    # Within same tier & score, newest published_at first
    screened_items.sort(key=lambda x: x["published_at"] or "", reverse=True)
    screened_items.sort(key=lambda x: -x["impact_score"])
    screened_items.sort(key=lambda x: tier_rank.get(x["risk_tier"], 3))

    critical_count = sum(1 for x in screened_items if x["risk_tier"] == "CRITICAL")
    high_count = sum(1 for x in screened_items if x["risk_tier"] in ("CRITICAL", "HIGH"))
    top_score = screened_items[0]["impact_score"] if screened_items else 0

    if _safe_bool(v35.get("systemic_halt"), False) or critical_count > 0 or any(g["pair"] == "ALL" for g in active_guards):
        threat_level = "CRITICAL"
        threat_label = "CRITICAL ALERT · GUARD ACTIVE"
    elif active_guards or _safe_bool(fast_shock.get("burst_active"), False) or macro_window["state"] != "NONE" or high_count > 0:
        threat_level = "ELEVATED"
        threat_label = "ELEVATED WATCH"
    else:
        threat_level = "CALM"
        threat_label = "ALL CLEAR · MONITORING"

    return {
        "nl_version": nl_version,
        "threat_level": threat_level,
        "threat_label": threat_label,
        "total_screened": int(_safe_float(data.get("total_articles_cached"), len(screened_items)) or len(screened_items)),
        "feed_count": len(screened_items),
        "critical_count": critical_count,
        "high_impact_count": high_count,
        "top_impact_score": top_score,
        "active_guards": active_guards[:8],
        "macro_window": macro_window,
        "items": screened_items[:20],
    }


def get_sentiment_data() -> dict:
    sent_path = USER_DATA_DIR / "data" / "sentiment_state.json"
    if sent_path.exists():
        try:
            data = json.loads(sent_path.read_text(encoding="utf-8"))
            data["age_sec"] = round(time.time() - sent_path.stat().st_mtime, 1)
            data["screened_intelligence"] = _enrich_news_screening(data)
            return data
        except Exception:
            pass
    fallback = {
        "last_updated": None,
        "age_sec": None,
        "daemon_status": "UNAVAILABLE",
        "macro_sentiment": {"score": 0.0, "regime": "NEUTRAL", "sample_size": 0, "bullish_count": 0, "bearish_count": 0, "neutral_count": 0},
        "pairs": {},
        "recent_feed": [],
    }
    fallback["screened_intelligence"] = _enrich_news_screening(fallback)
    return fallback


def get_derivatives_data() -> dict:
    deriv_path = USER_DATA_DIR / "data" / "derivatives_state.json"
    if deriv_path.exists():
        try:
            data = json.loads(deriv_path.read_text(encoding="utf-8"))
            data["age_sec"] = round(time.time() - deriv_path.stat().st_mtime, 1)
            return data
        except Exception:
            pass
    return {
        "last_updated": None,
        "age_sec": None,
        "collector_status": "UNAVAILABLE",
        "macro_derivatives": {
            "total_open_interest_usd": 0.0,
            "total_turnover_24h_usd": 0.0,
            "weighted_funding_rate_8h_pct": 0.0,
            "weighted_funding_apr_pct": 0.0,
            "macro_leverage_state": "UNAVAILABLE",
            "active_squeeze_alerts": [],
        },
        "pairs": {},
    }


def get_public_tickers(pairs: list[str]) -> dict:
    with _cache_lock:
        now = time.time()
        if _tickers_cache["data"] and (now - _tickers_cache["time"] < 15):
            return _tickers_cache["data"]
    try:
        ex = ccxt.bybit({
            "enableRateLimit": True,
            "options": {"defaultType": "linear", "adjustForTimeDifference": True, "recvWindow": 10000},
            "timeout": 8000,
        })
        tks = ex.fetch_tickers(pairs)
        with _cache_lock:
            _tickers_cache["time"] = time.time()
            _tickers_cache["data"] = tks
        return tks
    except Exception:
        with _cache_lock:
            return _tickers_cache["data"]


def get_candles(pair: str = "BTC/USDT:USDT", tf: str = "1h", limit: int = 120) -> list:
    if pair not in CORE8_WHITELIST:
        pair = CORE8_WHITELIST[0]
    if tf not in ("1h", "4h", "1d"):
        tf = "1h"
    limit = max(20, min(300, int(limit)))
    cache_key = f"{pair}_{tf}_{limit}"
    now = time.time()
    with _cache_lock:
        cached = _candles_cache.get(cache_key)
        if cached and (now - cached["time"] < 15):
            return cached["data"]
    try:
        ex = ccxt.bybit({
            "enableRateLimit": True,
            "options": {"defaultType": "linear", "adjustForTimeDifference": True, "recvWindow": 10000},
            "timeout": 8000,
        })
        ohlcv = ex.fetch_ohlcv(pair, tf, limit=limit)
        res = [
            {
                "time": int(r[0] // 1000),
                "open": float(r[1]),
                "high": float(r[2]),
                "low": float(r[3]),
                "close": float(r[4]),
                "volume": float(r[5]),
            }
            for r in ohlcv
        ]
        with _cache_lock:
            _candles_cache[cache_key] = {"time": time.time(), "data": res}
        return res
    except Exception:
        with _cache_lock:
            return (_candles_cache.get(cache_key) or {}).get("data", [])


def _safe_float(val, default=None):
    try:
        if val is None or isinstance(val, bool):
            return default
        f = float(val)
        return f if math.isfinite(f) else default
    except Exception:
        return default


def _safe_bool(val, default: bool = False) -> bool:
    if val is None:
        return default
    if isinstance(val, bool):
        return val
    if isinstance(val, (int, float)):
        if isinstance(val, float) and not math.isfinite(val):
            return default
        return val != 0
    s = str(val).strip().lower()
    if s in ("true", "1", "yes", "on"):
        return True
    if s in ("false", "0", "no", "off", "", "nan", "none"):
        return False
    return default


def _safe_int_flag(val) -> int:
    return 1 if _safe_bool(val, False) else 0


def _safe_str(val, default: str = "") -> str:
    if val is None:
        return default
    if isinstance(val, float) and not math.isfinite(val):
        return default
    s = str(val).strip()
    return default if s.lower() in ("nan", "none") else s


def _clamp(val: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, val))


def _lerp_score(val: float, x0: float, x1: float, y0: float, y1: float) -> float:
    if x1 == x0:
        return y1 if val >= x1 else y0
    t = _clamp((val - x0) / (x1 - x0), 0.0, 1.0)
    return y0 + t * (y1 - y0)


def _derive_short_model_label(strategy_name: str) -> str:
    name = _safe_str(strategy_name)
    if not name:
        return "OFFLINE"
    upper = name.upper()
    if "V32" in upper:
        return "V32-R4"
    m = re.search(r"V(\d+)(?:[-_]?R(\d+))?", upper)
    if m:
        return f"V{m.group(1)}-R{m.group(2)}" if m.group(2) else f"V{m.group(1)}"
    parts = [p for p in re.split(r"[_\-\s]+", name) if p]
    return (parts[-1] if parts else name)[:12]


def _derive_display_model_name(strategy_name: str) -> str:
    short_lbl = _derive_short_model_label(strategy_name)
    if short_lbl == "OFFLINE":
        return "Engine Offline"
    upper = _safe_str(strategy_name).upper()
    if "OMNI" in upper or "APEX" in upper:
        return f"Apex Omni {short_lbl}"
    return f"Model {short_lbl}"


def build_active_model_meta(strategy_name: str, cfg_info: dict, is_real: bool) -> dict:
    clean_name = _safe_str(strategy_name)
    return {
        "name": clean_name or "Engine Offline",
        "short_label": _derive_short_model_label(clean_name),
        "display_name": _derive_display_model_name(clean_name),
        "execution_mode": "Live Real Funds" if is_real else "Paper Dry-Run",
        "exchange": "Bybit Linear Futures",
        "margin_mode": "Isolated",
        "timeframe": "1H / 4H / 1D",
        "whitelist_count": len(cfg_info.get("whitelist") or []),
        "max_open_trades": int(cfg_info.get("max_open_trades") or 8),
        "news_layer_version": "NL-V3.1",
    }


def compute_pair_conviction(col_val, model_label: str = "V35-R2") -> dict:
    """
    Compute deterministic 0..100 execution conviction from real Freqtrade Omni
    pair_candles columns across 5 pillars (max 88 when monitoring; 94..99 when armed).
    """
    if not callable(col_val):
        col_val = lambda _name: None

    close = _safe_float(col_val("close"))
    rsi = _safe_float(col_val("rsi"))
    adx_4h = _safe_float(col_val("adx_4h"))
    adx_rising_4h = _safe_bool(col_val("adx_rising_4h"), False)
    atr_pct_4h = _safe_float(col_val("atr_pct_4h"))
    if atr_pct_4h is None:
        atr_pct_4h = _safe_float(col_val("atr_pct_4h_4h"))
    atr_pctile_raw = _safe_float(col_val("atr_pct_pctile_672"))
    atr_pctile = None
    if atr_pctile_raw is not None:
        atr_pctile = _clamp(atr_pctile_raw / 100.0 if atr_pctile_raw > 1.0 else atr_pctile_raw, 0.0, 1.0)

    ema_20_4h = _safe_float(col_val("ema_20_4h"))
    ema_21 = _safe_float(col_val("ema_21"))
    ema_50 = _safe_float(col_val("ema_50"))
    ema_200 = _safe_float(col_val("ema_200"))
    ema168_slope24 = _safe_float(col_val("ema168_slope24"))

    macro_bull_4h = _safe_bool(col_val("macro_bull_4h_4h"), False)
    macro_bear_4h = _safe_bool(col_val("macro_bear_4h_4h"), False)
    macro_bull_ad = _safe_bool(col_val("macro_bull_4h_adaptive_4h"), False)
    macro_bear_ad = _safe_bool(col_val("macro_bear_4h_adaptive_4h"), False)

    er_24 = _safe_float(col_val("er_24"))
    cs_er12_mean = _safe_float(col_val("cs_er12_mean"))
    slowk = _safe_float(col_val("slowk"))
    slowd = _safe_float(col_val("slowd"))
    bb_upper = _safe_float(col_val("bb_upperband"))
    bb_mid = _safe_float(col_val("bb_middleband"))
    bb_lower = _safe_float(col_val("bb_lowerband"))

    volume = _safe_float(col_val("volume"))
    volume_mean_20 = _safe_float(col_val("volume_mean_20"))
    fr_zscore = _safe_float(col_val("fr_zscore_168"))
    funding_rate = _safe_float(col_val("funding_rate"))
    cs_bull_breadth = _safe_float(col_val("cs_bull_breadth"))
    cs_mom_rank = _safe_float(col_val("cs_mom_rank"))
    in_squeeze = _safe_bool(col_val("in_squeeze"), False)

    enter_long = _safe_int_flag(col_val("enter_long"))
    enter_short = _safe_int_flag(col_val("enter_short"))
    enter_tag = _safe_str(col_val("enter_tag"))

    has_data = any(v is not None for v in (close, rsi, adx_4h, atr_pctile, ema_21, ema_200))
    if not has_data and not enter_long and not enter_short:
        return {
            "conviction_score": 0,
            "candidate_direction": "NEUTRAL",
            "candidate_status": "STANDBY",
            "setup_hint": "Feed Pending",
            "passed_gates": ["Feed Pending"],
            "blocking_gate": "Awaiting Freqtrade indicator feed",
            "gate_breakdown": {"regime": 0, "trend": 0, "location": 0, "volatility": 0, "funding": 0},
        }

    # --- Pillar 1: Macro 4H Regime & Trend Alignment (0..25 pts) ---
    def _score_regime(side: str) -> int:
        pts = 0.0
        if side == "LONG":
            if macro_bull_4h:
                pts += 12.0
            elif macro_bull_ad:
                pts += 9.0
            elif not macro_bear_4h and not macro_bear_ad:
                pts += 4.0

            if close is not None and ema_200 is not None and ema_200 > 0.0:
                if close > ema_200:
                    pts += 5.0
                    if (ema_50 is not None and ema_50 > ema_200) or (ema_20_4h is not None and close > ema_20_4h):
                        pts += 2.0
                    elif ema_50 is not None and close > ema_50:
                        pts += 1.0
                elif ((ema_200 - close) / ema_200) <= 0.015:
                    pts += 2.0
            elif close is not None and ema_20_4h is not None and ema_20_4h > 0.0 and close > ema_20_4h:
                pts += 4.0

            if ema168_slope24 is not None:
                pts += _lerp_score(ema168_slope24, -0.002, 0.008, 0.0, 6.0)
            else:
                pts += 2.0
        else:
            if macro_bear_4h:
                pts += 12.0
            elif macro_bear_ad:
                pts += 9.0
            elif not macro_bull_4h and not macro_bull_ad:
                pts += 4.0

            if close is not None and ema_200 is not None and ema_200 > 0.0:
                if close < ema_200:
                    pts += 5.0
                    if (ema_50 is not None and ema_50 < ema_200) or (ema_20_4h is not None and close < ema_20_4h):
                        pts += 2.0
                    elif ema_50 is not None and close < ema_50:
                        pts += 1.0
                elif ((close - ema_200) / ema_200) <= 0.015:
                    pts += 2.0
            elif close is not None and ema_20_4h is not None and ema_20_4h > 0.0 and close < ema_20_4h:
                pts += 4.0

            if ema168_slope24 is not None:
                pts += _lerp_score(-ema168_slope24, -0.002, 0.008, 0.0, 6.0)
            else:
                pts += 2.0
        return int(_clamp(round(pts), 0, 25))

    long_regime = _score_regime("LONG")
    short_regime = _score_regime("SHORT")

    # --- Pillar 2: Trend Strength & Anti-Chop Efficiency (0..22 pts) ---
    adx_pts = 0.0
    if adx_4h is not None:
        if adx_4h <= 10.0:
            adx_pts = 0.0
        elif adx_4h <= 20.0:
            adx_pts = _lerp_score(adx_4h, 10.0, 20.0, 0.0, 9.0)
        elif adx_4h <= 26.0:
            adx_pts = _lerp_score(adx_4h, 20.0, 26.0, 9.0, 14.0)
        else:
            adx_pts = 14.0
        if adx_rising_4h and adx_4h >= 12.0:
            adx_pts += 2.0

    if er_24 is not None:
        er_pts = _lerp_score(er_24, 0.08, 0.25, 0.0, 6.0)
    elif cs_er12_mean is not None:
        er_pts = _lerp_score(cs_er12_mean, 0.08, 0.25, 0.0, 4.0)
    else:
        er_pts = 0.0

    trend_score = int(_clamp(round(adx_pts + er_pts), 0, 22))

    # --- Pillar 3: Entry Zone / Location Proximity (0..20 pts) ---
    bb_pos = None
    if close is not None and bb_upper is not None and bb_lower is not None and (bb_upper - bb_lower) > 1e-12:
        bb_pos = (close - bb_lower) / (bb_upper - bb_lower)

    dist_e21 = ((close - ema_21) / ema_21) if (close is not None and ema_21 is not None and ema_21 > 0.0) else None
    dist_bbm = ((close - bb_mid) / bb_mid) if (close is not None and bb_mid is not None and bb_mid > 0.0) else None

    # Long location: pullback proximity to ema_21 / bb_middleband / bb_lowerband + RSI zone
    long_loc_price = 0.0
    if dist_e21 is not None:
        abs_e21 = abs(dist_e21)
        if abs_e21 <= 0.008:
            e21_pts = 10.0
        elif abs_e21 <= 0.035:
            e21_pts = _lerp_score(abs_e21, 0.008, 0.035, 10.0, 2.0)
        else:
            e21_pts = 1.0
        if dist_e21 > 0.025:
            e21_pts *= 0.65
        long_loc_price = max(long_loc_price, e21_pts)
    if dist_bbm is not None:
        abs_bbm = abs(dist_bbm)
        if abs_bbm <= 0.010:
            long_loc_price = max(long_loc_price, 9.5)
    if bb_pos is not None:
        if 0.08 <= bb_pos <= 0.45:
            bb_l_pts = 11.0
        elif bb_pos < 0.08:
            bb_l_pts = 9.0
        elif bb_pos <= 0.70:
            bb_l_pts = _lerp_score(bb_pos, 0.45, 0.70, 11.0, 4.0)
        elif bb_pos <= 0.95:
            bb_l_pts = _lerp_score(bb_pos, 0.70, 0.95, 4.0, 1.0)
        else:
            bb_l_pts = 0.5
        long_loc_price = (0.55 * bb_l_pts + 0.45 * long_loc_price) if long_loc_price > 0.0 else bb_l_pts

    long_loc_osc = 0.0
    if rsi is not None:
        if 34.0 <= rsi <= 48.0:
            long_loc_osc = 7.0
        elif 24.0 <= rsi < 34.0:
            long_loc_osc = _lerp_score(rsi, 24.0, 34.0, 4.5, 7.0)
        elif rsi < 24.0:
            long_loc_osc = 4.0
        elif rsi <= 62.0:
            long_loc_osc = _lerp_score(rsi, 48.0, 62.0, 7.0, 2.5)
        else:
            long_loc_osc = _lerp_score(rsi, 62.0, 76.0, 2.5, 0.0)
    if slowk is not None:
        if slowk <= 45.0 and (slowd is None or slowk >= slowd - 2.0):
            long_loc_osc += 2.0
        elif slowk <= 35.0:
            long_loc_osc += 1.0
    long_location = int(_clamp(round(long_loc_price + long_loc_osc), 0, 20))

    # Short location: (A) Resistance Fade near bb_upperband/ema_21 vs (B) Breakdown Momentum
    fade_price = 0.0
    if bb_pos is not None:
        if 0.62 <= bb_pos <= 1.02:
            fade_price = 11.0
        elif bb_pos > 1.02:
            fade_price = 9.5
        elif bb_pos >= 0.40:
            fade_price = _lerp_score(bb_pos, 0.40, 0.62, 5.0, 11.0)
        else:
            fade_price = _lerp_score(bb_pos, 0.15, 0.40, 1.5, 5.0)
    if dist_e21 is not None and -0.006 <= dist_e21 <= 0.018:
        fade_price = max(fade_price, 9.5)

    fade_osc = 0.0
    if rsi is not None:
        if 55.0 <= rsi <= 72.0:
            fade_osc = 7.0
        elif rsi > 72.0:
            fade_osc = _lerp_score(rsi, 72.0, 84.0, 7.0, 4.5)
        elif rsi >= 44.0:
            fade_osc = _lerp_score(rsi, 44.0, 55.0, 3.0, 7.0)
        else:
            fade_osc = _lerp_score(rsi, 28.0, 44.0, 0.5, 3.0)
    if slowk is not None:
        if slowk >= 55.0 and (slowd is None or slowk <= slowd + 2.0):
            fade_osc += 2.0
        elif slowk >= 65.0:
            fade_osc += 1.0
    short_fade_score = fade_price + fade_osc

    brk_price = 0.0
    if close is not None and ema_21 is not None and close < ema_21:
        brk_price = 7.5
        if ema_50 is not None and close < ema_50:
            brk_price += 1.5
        if bb_pos is not None and 0.10 <= bb_pos <= 0.42:
            brk_price += 1.5
        elif bb_pos is not None and bb_pos < 0.05:
            brk_price -= 2.5
    elif bb_pos is not None and 0.12 <= bb_pos <= 0.40:
        brk_price = 6.0

    brk_osc = 0.0
    if rsi is not None:
        if 34.0 <= rsi <= 47.0:
            brk_osc = 7.5
        elif 47.0 < rsi <= 54.0:
            brk_osc = _lerp_score(rsi, 47.0, 54.0, 7.5, 4.0)
        elif 25.0 <= rsi < 34.0:
            brk_osc = _lerp_score(rsi, 25.0, 34.0, 3.0, 7.5)
        else:
            brk_osc = 1.0
    if slowk is not None and slowd is not None and slowk < slowd and slowk > 18.0:
        brk_osc += 2.0
    short_brk_score = brk_price + brk_osc

    short_subfamily = "Resistance Fade" if short_fade_score >= short_brk_score else "Breakdown Watch"
    short_location = int(_clamp(round(max(short_fade_score, short_brk_score)), 0, 20))

    # --- Pillar 4: Volatility & Volume Participation (0..13 pts) ---
    if atr_pctile is not None:
        if atr_pctile <= 0.01:
            vol_atr_pts = 0.0
        elif atr_pctile <= 0.05:
            vol_atr_pts = _lerp_score(atr_pctile, 0.01, 0.05, 0.0, 1.0)
        elif atr_pctile <= 0.30:
            vol_atr_pts = _lerp_score(atr_pctile, 0.05, 0.30, 1.0, 7.0)
        else:
            vol_atr_pts = 7.0
    elif atr_pct_4h is not None:
        vol_atr_pts = _lerp_score(atr_pct_4h, 0.004, 0.016, 1.0, 6.0)
    else:
        vol_atr_pts = 2.0

    vol_ratio = None
    if volume is not None and volume_mean_20 is not None and volume_mean_20 > 0.0:
        vol_ratio = volume / volume_mean_20
        vol_part_pts = _lerp_score(vol_ratio, 0.40, 1.40, 0.0, 6.0)
    else:
        vol_part_pts = 2.0

    squeeze_bonus = 2.0 if in_squeeze else 0.0
    vol_score = int(_clamp(round(vol_atr_pts + vol_part_pts + squeeze_bonus), 0, 13))

    # --- Pillar 5: Funding & Cross-Sectional Alignment (0..8 pts) ---
    def _score_funding(side: str) -> int:
        if fr_zscore is not None:
            if side == "LONG":
                if fr_zscore <= -0.5:
                    f_pts = 4.0
                elif fr_zscore <= 1.0:
                    f_pts = _lerp_score(fr_zscore, -0.5, 1.0, 4.0, 2.0)
                else:
                    f_pts = _lerp_score(fr_zscore, 1.0, 2.2, 2.0, 0.0)
            else:
                if fr_zscore >= 0.5:
                    f_pts = 4.0
                elif fr_zscore >= -1.0:
                    f_pts = _lerp_score(fr_zscore, -1.0, 0.5, 2.0, 4.0)
                else:
                    f_pts = _lerp_score(fr_zscore, -2.2, -1.0, 0.0, 2.0)
        elif funding_rate is not None:
            if side == "LONG":
                f_pts = 3.5 if funding_rate <= 0.0 else (2.0 if funding_rate <= 0.0002 else 0.5)
            else:
                f_pts = 3.5 if funding_rate >= 0.0001 else (2.0 if funding_rate >= -0.0001 else 0.5)
        else:
            f_pts = 2.0

        cs_pts = 0.0
        if cs_mom_rank is not None:
            if side == "LONG":
                cs_pts += _lerp_score(cs_mom_rank, 6.5, 1.5, 0.0, 3.0)
            else:
                cs_pts += _lerp_score(cs_mom_rank, 1.5, 6.5, 0.0, 3.0)
        else:
            cs_pts += 1.5

        if cs_bull_breadth is not None:
            if side == "LONG":
                cs_pts += 1.0 if cs_bull_breadth >= 0.50 else (0.5 if cs_bull_breadth >= 0.25 else 0.0)
            else:
                cs_pts += 1.0 if cs_bull_breadth <= 0.35 else (0.5 if cs_bull_breadth <= 0.55 else 0.0)
        else:
            cs_pts += 0.5

        return int(_clamp(round(f_pts + min(4.0, cs_pts)), 0, 8))

    long_funding = _score_funding("LONG")
    short_funding = _score_funding("SHORT")

    long_total = long_regime + trend_score + long_location + vol_score + long_funding
    short_total = short_regime + trend_score + short_location + vol_score + short_funding

    # Build 3-4 factual data pills from live indicators
    passed_gates = []
    if macro_bull_4h or macro_bull_ad:
        passed_gates.append("4H Bull")
    elif macro_bear_4h or macro_bear_ad:
        passed_gates.append("4H Bear")
    else:
        passed_gates.append("4H Neutral")

    if adx_4h is not None:
        passed_gates.append(f"ADX {adx_4h:.1f}")
    if rsi is not None:
        passed_gates.append(f"RSI {rsi:.1f}")
    if atr_pctile is not None:
        passed_gates.append(f"Vol {int(round(atr_pctile * 100))}%")
    elif in_squeeze:
        passed_gates.append("Squeeze")
    elif er_24 is not None:
        passed_gates.append(f"ER {er_24:.2f}")

    # Armed override when active Omni live entry signal fires
    if enter_long or enter_short:
        direction = "LONG" if enter_long else "SHORT"
        side_total = long_total if direction == "LONG" else short_total
        breakdown = {
            "regime": long_regime if direction == "LONG" else short_regime,
            "trend": trend_score,
            "location": long_location if direction == "LONG" else short_location,
            "volatility": vol_score,
            "funding": long_funding if direction == "LONG" else short_funding,
        }
        armed_score = int(_clamp(94 + round((side_total / 88.0) * 5.0), 94, 99))
        lbl = _safe_str(model_label) or "V35-R2"
        return {
            "conviction_score": armed_score,
            "candidate_direction": direction,
            "candidate_status": "ARMED",
            "setup_hint": enter_tag or (f"{lbl} {direction.title()} Signal"),
            "passed_gates": passed_gates[:4],
            "blocking_gate": f"Live {lbl} entry signal active",
            "gate_breakdown": breakdown,
        }

    # Monitoring state (strictly 0..88)
    best_side = "LONG" if long_total >= short_total else "SHORT"
    best_total = int(_clamp(max(long_total, short_total), 0, 88))
    if best_total < 24:
        direction = "NEUTRAL"
    else:
        direction = best_side

    breakdown = {
        "regime": long_regime if best_side == "LONG" else short_regime,
        "trend": trend_score,
        "location": long_location if best_side == "LONG" else short_location,
        "volatility": vol_score,
        "funding": long_funding if best_side == "LONG" else short_funding,
    }

    if best_total >= 65:
        status = "HIGH WATCH"
    elif best_total >= 42:
        status = "WATCHING"
    else:
        status = "STANDBY"

    # Setup hint
    if trend_score <= 7:
        setup_hint = "Chop Filter Active"
    elif direction == "NEUTRAL":
        setup_hint = "Range / No Edge"
    elif direction == "LONG":
        if in_squeeze:
            setup_hint = "Long Squeeze Coil"
        elif bb_pos is not None and bb_pos <= 0.35:
            setup_hint = "Lower Band Rebound"
        else:
            setup_hint = "4H Trend Pullback"
    else:
        if in_squeeze:
            setup_hint = "Short Squeeze Watch"
        else:
            setup_hint = short_subfamily

    # Exact weakest pillar driving blocking_gate
    pillar_ratios = [
        ("volatility", breakdown["volatility"] / 13.0),
        ("trend", breakdown["trend"] / 22.0),
        ("regime", breakdown["regime"] / 25.0),
        ("location", breakdown["location"] / 20.0),
        ("funding", breakdown["funding"] / 8.0),
    ]
    weakest_key, weakest_ratio = min(pillar_ratios, key=lambda kv: kv[1])

    if weakest_ratio >= 0.72:
        blocking_gate = "Waiting on 1H candle confirmation"
    elif weakest_key == "trend":
        if adx_4h is not None and adx_4h < 20.0:
            blocking_gate = f"ADX {adx_4h:.1f} below 20 chop gate"
        elif er_24 is not None and er_24 < 0.14:
            blocking_gate = f"Low trend efficiency (ER {er_24:.2f})"
        else:
            blocking_gate = "Weak 4H trend momentum"
    elif weakest_key == "volatility":
        if atr_pctile is not None and atr_pctile < 0.25:
            blocking_gate = f"Low 4H volatility ({int(round(atr_pctile * 100))}% pctile)"
        elif vol_ratio is not None and vol_ratio < 0.75:
            blocking_gate = f"Thin volume ({vol_ratio:.2f}x 20h avg)"
        else:
            blocking_gate = "Muted volatility & volume expansion"
    elif weakest_key == "regime":
        if not (macro_bull_4h or macro_bull_ad or macro_bear_4h or macro_bear_ad):
            blocking_gate = "4H macro regime neutral / transitional"
        elif direction == "LONG" and not (macro_bull_4h or macro_bull_ad):
            blocking_gate = "Counter to 4H bearish structure"
        elif direction == "SHORT" and not (macro_bear_4h or macro_bear_ad):
            blocking_gate = "Counter to 4H bullish structure"
        else:
            blocking_gate = "Awaiting 4H EMA200 & slope alignment"
    elif weakest_key == "location":
        if direction == "LONG":
            if rsi is not None and rsi > 62.0:
                blocking_gate = f"Extended RSI {rsi:.1f} — awaiting pullback"
            else:
                blocking_gate = "Waiting on pullback trigger"
        elif direction == "SHORT":
            if rsi is not None and rsi < 34.0:
                blocking_gate = f"Oversold RSI {rsi:.1f} — awaiting bounce"
            else:
                blocking_gate = "Waiting on resistance / breakdown trigger"
        else:
            blocking_gate = "Price mid-range — awaiting setup"
    else:
        if fr_zscore is not None and abs(fr_zscore) >= 1.2:
            blocking_gate = f"Crowded funding (z={fr_zscore:+.2f})"
        else:
            blocking_gate = "Weak cross-sectional momentum rank"

    return {
        "conviction_score": best_total,
        "candidate_direction": direction,
        "candidate_status": status,
        "setup_hint": setup_hint,
        "passed_gates": passed_gates[:4],
        "blocking_gate": blocking_gate,
        "gate_breakdown": breakdown,
    }


def get_bot_market_intelligence(mode: str) -> list:
    norm = normalize_mode(mode)
    now = time.time()
    with _cache_lock:
        cached = _market_intel_cache.get(norm)
        if cached and (now - cached["time"] < 15):
            return cached["data"]

    cfg_info = get_config_info(mode=norm)
    pairs = cfg_info["whitelist"]
    sc_cfg = _ft_api_get(norm, "show_config", timeout=3.0) or {}
    active_model_label = _derive_short_model_label(sc_cfg.get("strategy") or cfg_info.get("strategy") or "")
    if active_model_label == "OFFLINE":
        active_model_label = "V35-R2"
    tickers = get_public_tickers(pairs)
    deriv = get_derivatives_data()
    deriv_pairs = deriv.get("pairs", {})

    rows = []
    for p in pairs:
        sym = p.split("/")[0]
        tk = tickers.get(p) or {}
        d_pair = deriv_pairs.get(p) or deriv_pairs.get(sym) or {}

        q = urllib.parse.urlencode({"pair": p, "timeframe": "1h", "limit": 2})
        pc = _ft_api_get(norm, f"pair_candles?{q}", timeout=4.0)

        mark_price = _safe_float(tk.get("last") or tk.get("close"))
        change_24h = _safe_float(tk.get("percentage"), 0.0)
        rsi = None
        adx_4h = None
        atr_pct_4h = None
        fr_8h = _safe_float(d_pair.get("funding_rate_8h_pct"))
        fr_zscore = None
        enter_long = 0
        enter_short = 0
        enter_tag = ""
        last_candle_utc = None

        conviction = None
        if isinstance(pc, dict) and pc.get("data") and pc.get("columns"):
            cols = pc["columns"]
            last = pc["data"][-1]
            col_idx = {c: i for i, c in enumerate(cols)}

            def col_val(name):
                i = col_idx.get(name)
                return last[i] if i is not None and i < len(last) else None

            c_close = _safe_float(col_val("close"))
            if mark_price is None and c_close is not None:
                mark_price = c_close
            rsi = _safe_float(col_val("rsi"))
            adx_4h = _safe_float(col_val("adx_4h"))
            atr_raw = _safe_float(col_val("atr_pct_4h"))
            atr_pct_4h = round(atr_raw * 100.0, 2) if atr_raw is not None else None
            fr_raw = _safe_float(col_val("funding_rate"))
            if fr_8h is None and fr_raw is not None:
                fr_8h = round(fr_raw * 100.0, 4)
            fr_zscore = _safe_float(col_val("fr_zscore_168"))
            enter_long = _safe_int_flag(col_val("enter_long"))
            enter_short = _safe_int_flag(col_val("enter_short"))
            enter_tag = _safe_str(col_val("enter_tag"))
            last_candle_utc = col_val("date")
            conviction = compute_pair_conviction(col_val, model_label=active_model_label)

        if conviction is None:
            conviction = compute_pair_conviction(lambda _name: None, model_label=active_model_label)

        if enter_long:
            signal_state = "LONG SIGNAL"
        elif enter_short:
            signal_state = "SHORT SIGNAL"
        else:
            signal_state = "MONITORING"

        rows.append({
            "pair": p,
            "symbol": sym,
            "mark_price": mark_price,
            "change_24h_pct": round(change_24h, 2) if change_24h is not None else None,
            "rsi": round(rsi, 1) if rsi is not None else None,
            "adx_4h": round(adx_4h, 1) if adx_4h is not None else None,
            "atr_pct_4h_pct": atr_pct_4h,
            "funding_rate_8h_pct": round(fr_8h, 4) if fr_8h is not None else None,
            "fr_zscore_168": round(fr_zscore, 2) if fr_zscore is not None else None,
            "open_interest_usd": _safe_float(d_pair.get("open_interest_usd")),
            "turnover_24h_usd": _safe_float(d_pair.get("turnover_24h_usd") or tk.get("quoteVolume")),
            "enter_long": enter_long,
            "enter_short": enter_short,
            "enter_tag": enter_tag,
            "signal_state": signal_state,
            "last_candle_utc": last_candle_utc,
            "conviction_score": conviction["conviction_score"],
            "candidate_direction": conviction["candidate_direction"],
            "candidate_status": conviction["candidate_status"],
            "setup_hint": conviction["setup_hint"],
            "passed_gates": conviction["passed_gates"],
            "blocking_gate": conviction["blocking_gate"],
            "gate_breakdown": conviction["gate_breakdown"],
        })

    with _cache_lock:
        _market_intel_cache[norm] = {"time": time.time(), "data": rows}
    return rows


def load_benchmark_data() -> dict:
    with _cache_lock:
        now = time.time()
        if _benchmark_cache["data"] and (now - _benchmark_cache["time"] < 60):
            return _benchmark_cache["data"]

    if BENCHMARK_ACTIVE_PATH.exists():
        try:
            data = json.loads(BENCHMARK_ACTIVE_PATH.read_text(encoding="utf-8"))
            with _cache_lock:
                _benchmark_cache["time"] = time.time()
                _benchmark_cache["data"] = data
            return data
        except Exception as e:
            print("Error loading active benchmark JSON:", e)

    return {"available": False, "source_note": "No certified benchmark dataset loaded.", "datasets": {}}


def get_live_db_data(mode: str | None = None) -> dict:
    norm = normalize_mode(mode)
    active_db = get_active_db_path(mode=norm)
    is_live_mode = (norm == "live")
    cfg_info = get_config_info(mode=norm)
    init_bal = cfg_info["initial_wallet"]

    bybit_wallet = None
    if is_live_mode:
        bybit_wallet = get_bybit_live_balance()
        current_wallet_balance = bybit_wallet["wallet_balance"]
        current_free_collateral = bybit_wallet["free_collateral"]
    else:
        current_wallet_balance = init_bal
        current_free_collateral = init_bal

    session_start_str = get_session_start_time(mode=norm)
    now_utc = datetime.now(timezone.utc)
    default_summary = {
        "start_time": session_start_str,
        "current_date": now_utc.strftime("%Y-%m-%d"),
        "current_month": now_utc.strftime("%B %Y"),
        "closed_count": 0,
        "wins_count": 0,
        "losses_count": 0,
        "win_rate_pct": 0.0,
        "profit_factor": 0.0,
        "avg_win_usd": 0.0,
        "avg_loss_usd": 0.0,
        "max_drawdown_pct": 0.0,
        "session_pnl_usd": 0.0,
        "session_pnl_pct": 0.0,
        "floating_pnl_usd": 0.0,
        "floating_pnl_pct": 0.0,
        "balance": round(current_wallet_balance, 2),
        "free_collateral": round(current_free_collateral, 2),
        "total_equity": round(current_wallet_balance, 2),
        "equity_pnl_pct": 0.0,
        "total_open_stake": 0.0,
        "equity_free_collateral": round(current_free_collateral, 2),
        "daily_map": {},
        "monthly_heatmaps": {},
        "available_months": [now_utc.strftime("%Y-%m")],
        "win_days_count": 0,
        "loss_days_count": 0,
        "is_live_mode": is_live_mode,
    }

    if not active_db.exists():
        return {"open_trades": [], "open_orders": [], "closed_trades": [], "session_summary": default_summary}

    conn = None
    try:
        db_posix = active_db.resolve().as_posix()
        conn = sqlite3.connect(f"file:{db_posix}?mode=ro", uri=True, timeout=15.0)
        cursor = conn.cursor()
        cursor.execute("PRAGMA busy_timeout = 15000;")

        if not cursor.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='trades'").fetchone():
            return {"open_trades": [], "open_orders": [], "closed_trades": [], "session_summary": default_summary}

        open_rows = cursor.execute(
            "SELECT id, pair, is_open, amount, open_rate, close_rate, close_profit, open_date, close_date, "
            "strategy, enter_tag, exit_reason, is_short, leverage, stake_amount, stop_loss "
            "FROM trades WHERE is_open = 1 ORDER BY id DESC"
        ).fetchall()

        closed_rows = cursor.execute(
            "SELECT id, pair, is_open, amount, open_rate, close_rate, close_profit, close_profit_abs, "
            "open_date, close_date, strategy, enter_tag, exit_reason, is_short, leverage, stake_amount "
            "FROM trades WHERE is_open = 0 ORDER BY id DESC"
        ).fetchall()

        open_orders_raw = cursor.execute(
            "SELECT id, ft_trade_id, ft_order_side, ft_pair, ft_is_open, ft_amount, ft_price, status, "
            "order_type, side, price, filled, remaining, order_id, order_date "
            "FROM orders WHERE ft_is_open = 1 ORDER BY id DESC"
        ).fetchall()

        open_order_map = {}
        for tr_row in open_rows:
            tid = tr_row[0]
            ord_r = cursor.execute(
                "SELECT order_id, order_type, side, price, filled, remaining, status, ft_is_open, ft_order_tag "
                "FROM orders WHERE ft_trade_id = ? ORDER BY id ASC LIMIT 1",
                (tid,),
            ).fetchone()
            open_order_map[tid] = ord_r

        conn.close()
        conn = None

        # Enrich open trades with live Freqtrade API mark/profit if available, else ticker
        api_open_by_id = {}
        api_status = _ft_api_get(norm, "status", timeout=4.0)
        if isinstance(api_status, list):
            for t in api_status:
                if t.get("trade_id") is not None:
                    api_open_by_id[int(t["trade_id"])] = t

        tickers = get_public_tickers(cfg_info["whitelist"]) if open_rows else {}

        open_trades = []
        total_open_stake = 0.0
        total_floating_pnl = 0.0

        for r in open_rows:
            tid = int(r[0])
            pair = str(r[1])
            crypto_amount = float(r[3] or 0.0)
            open_rate = float(r[4] or 0.0)
            is_short = bool(r[12])
            lev = float(r[13] or 1.0)
            stk = float(r[14] or 0.0)
            stop_loss_abs = _safe_float(r[15])
            total_open_stake += stk

            api_t = api_open_by_id.get(tid) or {}
            tk = tickers.get(pair) or {}
            mark_price = _safe_float(api_t.get("current_rate")) or _safe_float(tk.get("last")) or open_rate
            is_resting_limit = (crypto_amount == 0.0)

            if is_resting_limit:
                profit_pct = 0.0
                profit_abs = 0.0
                order_status = "PENDING LIMIT"
            else:
                if api_t.get("profit_abs") is not None:
                    profit_abs = float(api_t["profit_abs"])
                    profit_pct = float(api_t.get("profit_pct") or 0.0)
                else:
                    raw_ratio = ((open_rate - mark_price) / open_rate if is_short else (mark_price - open_rate) / open_rate) if open_rate > 0 else 0.0
                    profit_pct = raw_ratio * 100.0 * lev
                    profit_abs = raw_ratio * stk * lev
                order_status = "OPEN"

            total_floating_pnl += profit_abs
            dt_open = _parse_db_utc(r[7])
            iso_open = dt_open.isoformat().replace("+00:00", "Z") if dt_open else str(r[7] or "")
            ord_r = open_order_map.get(tid)

            open_trades.append({
                "id": tid,
                "trade_id": tid,
                "pair": pair,
                "symbol": pair.split("/")[0],
                "is_short": is_short,
                "side": "SHORT" if is_short else "LONG",
                "amount": crypto_amount,
                "open_rate": open_rate,
                "mark_price": mark_price,
                "stop_loss_abs": _safe_float(api_t.get("stop_loss_abs")) or stop_loss_abs,
                "liquidation_price": _safe_float(api_t.get("liquidation_price")),
                "leverage": round(lev, 2),
                "stake_amount": round(stk, 2),
                "notional": round(stk * lev, 2),
                "profit_abs": round(profit_abs, 2),
                "profit_pct": round(profit_pct, 2),
                "open_date": iso_open,
                "enter_tag": str(r[10] or ""),
                "order_status": order_status,
                "has_open_order": bool(is_resting_limit or (ord_r and ord_r[7]) or api_t.get("has_open_orders")),
                "order_id": ord_r[0] if ord_r else None,
            })

        open_orders_list = [
            {
                "order_db_id": o[0],
                "trade_id": o[1],
                "order_side": o[2],
                "pair": o[3],
                "symbol": str(o[3]).split("/")[0] if o[3] else "",
                "is_open": bool(o[4]),
                "amount": float(o[5] or 0.0),
                "price": float(o[6] or 0.0),
                "status": o[7],
                "order_type": o[8],
                "side": o[9],
                "limit_price": float(o[10] or o[6] or 0.0),
                "filled": float(o[11] or 0.0),
                "remaining": float(o[12] or 0.0),
                "order_id": o[13],
                "order_date": o[14],
            }
            for o in open_orders_raw
        ]

        # Full closed trades & aggregate metrics (complete history, no row cap)
        closed_trades = []
        daily_map: dict = {}
        monthly_heatmaps: dict = {}
        current_m_key = now_utc.strftime("%Y-%m")
        monthly_heatmaps[current_m_key] = {"daily_map": {}, "total_pnl": 0.0, "win_days": set(), "loss_days": set(), "total_deals": 0}

        session_pnl = 0.0
        gross_win = 0.0
        gross_loss = 0.0
        wins_count = 0
        losses_count = 0

        for r in closed_rows:
            p_ratio = float(r[6] or 0.0)
            stk = float(r[15] or 0.0)
            lev = float(r[14] or 1.0)
            p_usd = float(r[7]) if r[7] is not None else (p_ratio * stk)
            session_pnl += p_usd

            if p_usd > 0:
                wins_count += 1
                gross_win += p_usd
            elif p_usd < 0:
                losses_count += 1
                gross_loss += abs(p_usd)

            dt_open = _parse_db_utc(r[8])
            dt_close = _parse_db_utc(r[9])
            iso_open = dt_open.isoformat().replace("+00:00", "Z") if dt_open else str(r[8] or "")
            iso_close = dt_close.isoformat().replace("+00:00", "Z") if dt_close else str(r[9] or "")

            dur_min = 0
            dur_str = "-"
            if dt_open and dt_close:
                diff_sec = max(0, int((dt_close - dt_open).total_seconds()))
                dur_min = diff_sec // 60
                hrs, mins = divmod(dur_min, 60)
                secs = diff_sec % 60
                dur_str = f"{hrs}h {mins}m" if hrs > 0 else (f"{mins}m {secs}s" if mins > 0 else f"{secs}s")

            c_str = str(r[9] or "")
            if len(c_str) >= 10:
                try:
                    day_key = c_str[:10]
                    m_key = c_str[:7]
                    d_num = int(c_str[8:10])
                    dm = daily_map.setdefault(day_key, {"pnl": 0.0, "count": 0})
                    dm["pnl"] += p_usd
                    dm["count"] += 1
                    me = monthly_heatmaps.setdefault(m_key, {"daily_map": {}, "total_pnl": 0.0, "win_days": set(), "loss_days": set(), "total_deals": 0})
                    me["total_pnl"] += p_usd
                    me["total_deals"] += 1
                    md = me["daily_map"].setdefault(d_num, {"pnl": 0.0, "count": 0})
                    md["pnl"] += p_usd
                    md["count"] += 1
                except Exception:
                    pass

            closed_trades.append({
                "id": int(r[0]),
                "pair": str(r[1]),
                "symbol": str(r[1]).split("/")[0],
                "is_short": bool(r[13]),
                "side": "SHORT" if r[13] else "LONG",
                "amount": float(r[3] or 0.0),
                "open_rate": float(r[4] or 0.0),
                "close_rate": float(r[5] or 0.0),
                "profit_ratio": round(p_ratio, 6),
                "profit_abs": round(p_usd, 4),
                "profit_pct": round(p_ratio * 100.0, 2),
                "open_date": iso_open,
                "close_date": iso_close,
                "duration_str": dur_str,
                "duration_minutes": dur_min,
                "strategy": str(r[10] or ""),
                "enter_tag": str(r[11] or ""),
                "exit_reason": str(r[12] or ""),
                "leverage": round(lev, 2),
                "stake_amount": round(stk, 2),
            })

        # Compute max drawdown over chronological closed equity path
        base_eq = max(1.0, (current_wallet_balance - session_pnl) if is_live_mode else init_bal)
        eq = base_eq
        peak = base_eq
        max_dd_pct = 0.0
        for tr in reversed(closed_trades):
            eq += tr["profit_abs"]
            if eq > peak:
                peak = eq
            dd = ((peak - eq) / peak * 100.0) if peak > 0 else 0.0
            if dd > max_dd_pct:
                max_dd_pct = dd

        win_days = set()
        loss_days = set()
        for d, v in daily_map.items():
            v["pnl"] = round(v["pnl"], 4)
            if v["pnl"] > 0:
                win_days.add(d)
            elif v["pnl"] < 0:
                loss_days.add(d)

        for m_val in monthly_heatmaps.values():
            m_val["total_pnl"] = round(m_val["total_pnl"], 2)
            for d_k, d_v in m_val["daily_map"].items():
                d_v["pnl"] = round(d_v["pnl"], 4)
                if d_v["pnl"] > 0:
                    m_val["win_days"].add(d_k)
                elif d_v["pnl"] < 0:
                    m_val["loss_days"].add(d_k)
            m_val["win_days_count"] = len(m_val["win_days"])
            m_val["loss_days_count"] = len(m_val["loss_days"])
            m_val["win_days"] = sorted(list(m_val["win_days"]))
            m_val["loss_days"] = sorted(list(m_val["loss_days"]))

        total_closed_count = len(closed_trades)
        win_rate_pct = round((wins_count / total_closed_count * 100.0), 2) if total_closed_count else 0.0
        profit_factor = round((gross_win / gross_loss), 2) if gross_loss > 0 else (99.0 if gross_win > 0 else 0.0)
        avg_win_usd = round((gross_win / wins_count), 2) if wins_count else 0.0
        avg_loss_usd = round(-(gross_loss / losses_count), 2) if losses_count else 0.0

        if is_live_mode and bybit_wallet and bybit_wallet.get("balance_ok"):
            live_balance = bybit_wallet["wallet_balance"]
            total_equity = bybit_wallet["total_equity"]
            free_collateral = round(bybit_wallet["free_collateral"], 2)
            eff_floating_pnl = (
                bybit_wallet["unrealised_pnl"]
                if bybit_wallet.get("source") == "bybit_unified_direct"
                else round(total_floating_pnl, 2)
            )
            starting_capital = round(live_balance - session_pnl, 2) if session_pnl != 0 else live_balance
            session_pnl_pct = round((session_pnl / starting_capital) * 100.0, 2) if starting_capital > 0 else 0.0
            equity_pnl_pct = round(((total_equity - starting_capital) / starting_capital) * 100.0, 2) if starting_capital > 0 else 0.0
            floating_pnl_pct = round((eff_floating_pnl / live_balance) * 100.0, 2) if live_balance > 0 else 0.0
        else:
            paper_wallet = get_paper_live_balance() if not is_live_mode else {"balance_ok": False}
            if paper_wallet.get("balance_ok"):
                live_balance = paper_wallet["wallet_balance"]
                total_equity = paper_wallet["total_equity"]
                free_collateral = paper_wallet["free_collateral"]
                eff_floating_pnl = round(total_floating_pnl, 2)
            else:
                live_balance = round(init_bal + session_pnl, 2)
                total_equity = round(live_balance + total_floating_pnl, 2)
                free_collateral = round(max(0.0, live_balance - total_open_stake), 2)
                eff_floating_pnl = round(total_floating_pnl, 2)
            session_pnl_pct = round((session_pnl / init_bal) * 100.0, 2) if init_bal > 0 else 0.0
            equity_pnl_pct = round(((total_equity - init_bal) / init_bal) * 100.0, 2) if init_bal > 0 else 0.0
            floating_pnl_pct = round((eff_floating_pnl / init_bal) * 100.0, 2) if init_bal > 0 else 0.0

        return {
            "open_trades": open_trades,
            "open_orders": open_orders_list,
            "closed_trades": closed_trades,
            "session_summary": {
                "start_time": session_start_str,
                "current_date": now_utc.strftime("%Y-%m-%d"),
                "current_month": now_utc.strftime("%B %Y"),
                "closed_count": total_closed_count,
                "wins_count": wins_count,
                "losses_count": losses_count,
                "win_rate_pct": win_rate_pct,
                "profit_factor": profit_factor,
                "avg_win_usd": avg_win_usd,
                "avg_loss_usd": avg_loss_usd,
                "max_drawdown_pct": round(max_dd_pct, 2),
                "session_pnl_usd": round(session_pnl, 2),
                "session_pnl_pct": session_pnl_pct,
                "floating_pnl_usd": round(eff_floating_pnl, 2),
                "floating_pnl_pct": floating_pnl_pct,
                "balance": live_balance,
                "total_equity": total_equity,
                "equity_pnl_pct": equity_pnl_pct,
                "total_open_stake": round(total_open_stake, 2),
                "free_collateral": free_collateral,
                "equity_free_collateral": round(free_collateral + eff_floating_pnl, 2),
                "daily_map": daily_map,
                "monthly_heatmaps": monthly_heatmaps,
                "available_months": sorted(list(monthly_heatmaps.keys()), reverse=True),
                "win_days_count": len(win_days),
                "loss_days_count": len(loss_days),
                "is_live_mode": is_live_mode,
            },
        }
    except Exception as e:
        return {"error": str(e), "open_trades": [], "open_orders": [], "closed_trades": [], "session_summary": default_summary}
    finally:
        if conn is not None:
            try:
                conn.close()
            except Exception:
                pass


def get_engine_health(mode: str, freq_pid) -> dict:
    norm = normalize_mode(mode)
    sc = _ft_api_get(norm, "show_config", timeout=3.0)
    ping = _ft_api_get(norm, "ping", timeout=3.0)
    now_utc = datetime.now(timezone.utc)
    next_hr = (now_utc.replace(minute=0, second=0, microsecond=0) + timedelta(hours=1))

    feeds_age = {}
    for key, rel in (
        ("derivatives", USER_DATA_DIR / "data" / "derivatives_state.json"),
        ("sentiment", USER_DATA_DIR / "data" / "sentiment_state.json"),
        ("supervisor", BASE_DIR / "ai_supervisor_state.json"),
    ):
        feeds_age[key] = round(time.time() - rel.stat().st_mtime, 1) if rel.exists() else None

    return {
        "api_reachable": bool(isinstance(ping, dict) and ping.get("status") == "pong"),
        "freqtrade_version": str(sc.get("version", "")) if isinstance(sc, dict) else "",
        "bot_state": str(sc.get("state", "stopped")).upper() if isinstance(sc, dict) else ("RUNNING" if freq_pid else "STOPPED"),
        "dry_run": bool(sc.get("dry_run", norm != "live")) if isinstance(sc, dict) else (norm != "live"),
        "pid": freq_pid,
        "feeds_age_sec": feeds_age,
        "next_candle_close_utc": next_hr.isoformat().replace("+00:00", "Z"),
        "seconds_to_next_candle": max(0, int((next_hr - now_utc).total_seconds())),
    }


# --- SWISS EDITORIAL LOGIN & FORBIDDEN PAGES (ZERO EXTERNAL CDN) ---
LOGIN_PAGE_HTML = """<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>AZURA QUANT | Sign In</title>
  <link rel="stylesheet" href="/assets/css/fonts.css">
  <link rel="stylesheet" href="/assets/css/tokens.css">
  <link rel="stylesheet" href="/assets/css/auth.css">
  <script>
    (function(){
      try {
        var t = localStorage.getItem('aq_theme');
        if (t === 'dark') document.documentElement.setAttribute('data-theme', 'dark');
      } catch (e) {}
    })();
  </script>
</head>
<body class="auth-body">
  <header class="auth-topbar">
    <div class="brand-lockup">
      <svg class="brand-mark" width="18" height="18" viewBox="0 0 18 18" aria-hidden="true">
        <rect x="1" y="2" width="3" height="14" fill="currentColor"></rect>
        <rect x="7" y="6" width="3" height="10" fill="currentColor"></rect>
        <polygon points="13,2 17,2 17,16 13,16" fill="var(--accent)"></polygon>
      </svg>
      <span class="brand-name">AZURA QUANT</span>
    </div>
    <button type="button" id="theme-toggle" class="btn-ghost" aria-label="Toggle color theme">Dark Mode</button>
  </header>

  <main class="auth-main">
    <section class="auth-panel" aria-labelledby="auth-heading">
      <div class="auth-header">
        <h1 id="auth-heading" class="auth-title">Trading Desk Access</h1>
        <p class="auth-subtitle">Authenticate with your desk passcode to monitor your live Bybit perpetuals account.</p>
      </div>

      <div class="auth-meta-row">
        <span class="meta-label">Client IP</span>
        <span class="meta-value mono">{{CLIENT_IP}}</span>
      </div>

      <div id="alert-box" class="auth-alert" role="alert" hidden>
        <span id="alert-msg"></span>
      </div>

      <form id="login-form" class="auth-form" novalidate>
        <div class="field-group">
          <label for="password" class="field-label">Access Passcode</label>
          <div class="input-wrap">
            <input
              type="password"
              id="password"
              name="password"
              required
              autocomplete="current-password"
              placeholder="Enter passcode"
              class="text-input mono"
            >
            <button type="button" id="toggle-pw" class="btn-inline" aria-label="Show passcode" aria-pressed="false">Show</button>
          </div>
        </div>

        <button type="submit" id="submit-btn" class="btn-primary">Sign In</button>
      </form>

      <footer class="auth-footer">
        <span>HTTP-only signed session (7 days). Automatic 15-minute lockout after 5 failed attempts.</span>
      </footer>
    </section>
  </main>

  <script>
    (function() {
      var themeBtn = document.getElementById('theme-toggle');
      function syncThemeLabel() {
        var isDark = document.documentElement.getAttribute('data-theme') === 'dark';
        themeBtn.textContent = isDark ? 'Light Mode' : 'Dark Mode';
      }
      syncThemeLabel();
      themeBtn.addEventListener('click', function() {
        var isDark = document.documentElement.getAttribute('data-theme') === 'dark';
        var next = isDark ? 'light' : 'dark';
        if (next === 'dark') document.documentElement.setAttribute('data-theme', 'dark');
        else document.documentElement.removeAttribute('data-theme');
        try { localStorage.setItem('aq_theme', next); } catch (e) {}
        syncThemeLabel();
      });

      var pwInput = document.getElementById('password');
      var togglePw = document.getElementById('toggle-pw');
      togglePw.addEventListener('click', function() {
        var showing = pwInput.type === 'text';
        pwInput.type = showing ? 'password' : 'text';
        togglePw.textContent = showing ? 'Show' : 'Hide';
        togglePw.setAttribute('aria-pressed', String(!showing));
        togglePw.setAttribute('aria-label', showing ? 'Show passcode' : 'Hide passcode');
      });

      var form = document.getElementById('login-form');
      var submitBtn = document.getElementById('submit-btn');
      var alertBox = document.getElementById('alert-box');
      var alertMsg = document.getElementById('alert-msg');

      function showAlert(kind, msg) {
        alertBox.className = 'auth-alert auth-alert--' + kind;
        alertMsg.textContent = msg;
        alertBox.hidden = false;
      }

      form.addEventListener('submit', async function(e) {
        e.preventDefault();
        var password = pwInput.value.trim();
        if (!password) {
          showAlert('error', 'Enter your access passcode before signing in.');
          pwInput.focus();
          return;
        }
        submitBtn.disabled = true;
        submitBtn.textContent = 'Verifying...';
        try {
          var res = await fetch('/api/login', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ password: password })
          });
          var data = await res.json();
          if (res.status === 200 && data.success) {
            showAlert('success', 'Authenticated. Opening trading desk...');
            window.location.href = data.redirect || '/';
            return;
          }
          showAlert('error', data.error || 'Authentication failed. Check your passcode and retry.');
          pwInput.value = '';
          pwInput.focus();
        } catch (err) {
          showAlert('error', 'Unable to reach authentication service: ' + err.message);
        } finally {
          submitBtn.disabled = false;
          submitBtn.textContent = 'Sign In';
        }
      });
    })();
  </script>
</body>
</html>
"""

FORBIDDEN_PAGE_HTML = """<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>AZURA QUANT | Access Restricted</title>
  <link rel="stylesheet" href="/assets/css/fonts.css">
  <link rel="stylesheet" href="/assets/css/tokens.css">
  <link rel="stylesheet" href="/assets/css/auth.css">
</head>
<body class="auth-body">
  <main class="auth-main">
    <section class="auth-panel" aria-labelledby="forbid-heading">
      <div class="auth-header">
        <div class="brand-lockup" style="margin-bottom: 16px;">
          <span class="brand-name">AZURA QUANT</span>
        </div>
        <h1 id="forbid-heading" class="auth-title">Access Restricted (403)</h1>
        <p class="auth-subtitle">This trading desk only accepts connections from allowlisted IP addresses.</p>
      </div>
      <div class="auth-meta-row">
        <span class="meta-label">Detected IP</span>
        <span class="meta-value mono">{{CLIENT_IP}}</span>
      </div>
      <footer class="auth-footer">
        <span>Add this address to <code class="mono">user_data/allowed_ips.json</code> on the host to grant access.</span>
      </footer>
    </section>
  </main>
</body>
</html>
"""


class DashboardHandler(BaseHTTPRequestHandler):
    def log_message(self, format, *args):
        pass

    def _send_bytes(self, status: int, content_type: str, body: bytes, cacheable: bool = False, extra_headers: list | None = None):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        if extra_headers:
            for k, v in extra_headers:
                self.send_header(k, v)
        add_security_headers(self, cacheable=cacheable)
        self.end_headers()
        self.wfile.write(body)

    def _send_json(self, status: int, obj: dict, extra_headers: list | None = None):
        body = json.dumps(obj).encode("utf-8")
        self._send_bytes(status, "application/json; charset=utf-8", body, cacheable=False, extra_headers=extra_headers)

    def _serve_static(self, rel_url_path: str, allowed_root: Path | None = None) -> bool:
        try:
            dash_root = DASHBOARD_DIR.resolve()
            confinement = (allowed_root or dash_root).resolve()
            clean_rel = urllib.parse.unquote(rel_url_path).lstrip("/")
            target = (dash_root / clean_rel).resolve()
            if not target.is_relative_to(confinement) or not target.is_file():
                return False
            ext = target.suffix.lower()
            ctype = MIME_TYPES.get(ext, "application/octet-stream")
            cacheable = ext in (".woff2",) or clean_rel.startswith("assets/vendor/")
            self._send_bytes(200, ctype, target.read_bytes(), cacheable=cacheable)
            return True
        except Exception:
            return False

    def _revoke_request_sessions(self):
        tokens_to_revoke = []
        for cname in ("apex_session", "session_token"):
            tok = get_cookie_value(self, cname)
            if tok:
                tokens_to_revoke.append(tok)
        auth_hdr = self.headers.get("Authorization", "")
        if auth_hdr.startswith("Bearer "):
            tok = auth_hdr[7:].strip()
            if tok:
                tokens_to_revoke.append(tok)
        if tokens_to_revoke:
            with _security_lock:
                changed = False
                for tok in tokens_to_revoke:
                    raw = verify_session_token(tok)
                    if raw and raw in _active_sessions:
                        _active_sessions.pop(raw, None)
                        changed = True
                if changed:
                    _save_security_state()

    def do_GET(self):
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path
        client_ip = get_client_ip(self)

        # 0. IP Whitelist check
        whitelisted, _ = is_ip_whitelisted(client_ip)
        safe_ip = html_lib.escape(client_ip)
        if not whitelisted:
            if path.startswith("/api/"):
                self._send_json(403, {"error": f"IP {client_ip} is not on the device allowlist.", "client_ip": client_ip})
            else:
                html = FORBIDDEN_PAGE_HTML.replace("{{CLIENT_IP}}", safe_ip).encode("utf-8")
                self._send_bytes(403, "text/html; charset=utf-8", html)
            return

        # 1. Public styling/font assets strictly required by the login screen
        if path in PUBLIC_ASSET_PATHS:
            if self._serve_static(path, allowed_root=DASHBOARD_DIR / "assets" / "css"):
                return
            self._send_bytes(404, "text/plain; charset=utf-8", b"Not Found")
            return
        if path.startswith("/assets/fonts/") and path.endswith(".woff2"):
            if self._serve_static(path, allowed_root=DASHBOARD_DIR / "assets" / "fonts"):
                return
            self._send_bytes(404, "text/plain; charset=utf-8", b"Not Found")
            return

        if path == "/api/client_ip":
            self._send_json(200, {"client_ip": client_ip, "whitelisted": True})
            return

        if path in ("/logout", "/api/logout"):
            self._revoke_request_sessions()
            clear_cookies = [
                ("Set-Cookie", "apex_session=; Path=/; HttpOnly; SameSite=Lax; Max-Age=0; Expires=Thu, 01 Jan 1970 00:00:00 GMT"),
                ("Set-Cookie", "session_token=; Path=/; HttpOnly; SameSite=Lax; Max-Age=0; Expires=Thu, 01 Jan 1970 00:00:00 GMT"),
            ]
            if path.startswith("/api/"):
                self._send_json(200, {"success": True, "redirect": "/"}, extra_headers=clear_cookies)
            else:
                self.send_response(302)
                self.send_header("Location", "/")
                for k, v in clear_cookies:
                    self.send_header(k, v)
                add_security_headers(self)
                self.end_headers()
            return

        # 2. Authentication Gate
        if not check_auth(self, client_ip):
            if path.startswith("/api/") or path.startswith("/assets/") or path.startswith("/data/"):
                locked, remaining = is_ip_locked(client_ip)
                if locked:
                    self._send_json(429, {"error": f"Too many failed attempts. Retry in {remaining}s.", "lockout": True, "remaining_seconds": remaining})
                else:
                    self._send_json(401, {"error": "Unauthorized. Sign in required."})
                return
            html = LOGIN_PAGE_HTML.replace("{{CLIENT_IP}}", safe_ip).encode("utf-8")
            self._send_bytes(200, "text/html; charset=utf-8", html)
            return

        # 3. Authenticated SPA Pages & Static Assets
        if path in ("/", "/index.html", "/overview", "/market", "/ledger", "/benchmark", "/benchmark_explorer.html"):
            index_file = DASHBOARD_DIR / "index.html"
            if index_file.exists():
                self._send_bytes(200, "text/html; charset=utf-8", index_file.read_bytes())
            else:
                self._send_bytes(404, "text/plain; charset=utf-8", b"Dashboard index.html missing")
            return

        if path.startswith("/assets/") or path.startswith("/data/"):
            if self._serve_static(path):
                return
            self._send_bytes(404, "text/plain; charset=utf-8", b"Asset not found")
            return

        # 4. Authenticated APIs
        if path == "/api/data":
            query = urllib.parse.parse_qs(parsed.query)
            raw_mode = query.get("mode", ["live"])[0].lower()
            req_mode = "live" if raw_mode == "live" else ("paper" if raw_mode in ("paper", "dryrun") else "live")
            is_real = (req_mode == "live")

            bybit_wallet = get_bybit_live_balance() if is_real else None
            account_data = get_live_db_data(mode=req_mode)
            cfg_info = get_config_info(mode=req_mode)
            freq_pid = get_freqtrade_pid(mode=req_mode)
            core_status = f"ONLINE (PID {freq_pid})" if freq_pid else "STOPPED"
            strategy_name = get_freqtrade_strategy(mode=req_mode)
            session_sum = account_data.get("session_summary", {})
            init_bal = cfg_info["initial_wallet"]

            if is_real and bybit_wallet and bybit_wallet.get("balance_ok"):
                chart_points = get_or_update_live_equity_curve(
                    bybit_wallet["total_equity"],
                    pnl_pct=session_sum.get("session_pnl_pct", 0.0),
                )
                # total_equity from Bybit UTA / Freqtrade RPC._rpc_balance ALREADY includes unrealized PnL (zero double-counting!)
                total_equity = bybit_wallet["total_equity"]
                total_equity_usd = bybit_wallet.get("total_equity_usd", 0.0)
                usdt_usd_rate = bybit_wallet.get("usdt_usd_rate", 1.0)
                balance_source = bybit_wallet.get("source", "unavailable")
                wallet_balance = bybit_wallet["wallet_balance"]
                free_balance = bybit_wallet["free_collateral"]
                used_margin = bybit_wallet["used_margin"]
            else:
                paper_wallet = get_paper_live_balance() if not is_real else {"balance_ok": False}
                chart_points = get_dryrun_equity_curve()
                if paper_wallet.get("balance_ok"):
                    total_equity = paper_wallet["total_equity"]
                    wallet_balance = paper_wallet["wallet_balance"]
                    free_balance = paper_wallet["free_collateral"]
                    used_margin = paper_wallet["used_margin"]
                    balance_source = paper_wallet["source"]
                else:
                    total_equity = session_sum.get("total_equity", init_bal)
                    wallet_balance = session_sum.get("balance", init_bal)
                    free_balance = session_sum.get("free_collateral", init_bal)
                    used_margin = session_sum.get("total_open_stake", 0.0)
                    balance_source = "sqlite_fallback"
                total_equity_usd = None
                usdt_usd_rate = None

            market_intel = get_bot_market_intelligence(req_mode)
            engine_health = get_engine_health(req_mode, freq_pid)
            deriv_data = get_derivatives_data()
            sent_data = get_sentiment_data()

            # Check availability of peer mode (for clean switcher badges)
            live_pid = freq_pid if is_real else get_freqtrade_pid(mode="live")
            paper_pid = freq_pid if not is_real else get_freqtrade_pid(mode="paper")

            closed_list = account_data.get("closed_trades", [])
            open_list = account_data.get("open_trades", [])
            true_closed_count = int(session_sum.get("closed_count", len(closed_list)))
            active_model = build_active_model_meta(strategy_name, cfg_info, is_real)
            execution_candidates = sorted(
                [dict(item) for item in market_intel],
                key=lambda x: (
                    -int(x.get("conviction_score") or 0),
                    -(float(x["adx_4h"]) if x.get("adx_4h") is not None else 0.0),
                ),
            )

            payload = {
                "server_time": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
                "status": "online",
                "active_mode": req_mode,
                "is_real_funds": is_real,
                "daemon_pid": freq_pid,
                "core_status": core_status,
                "strategy": strategy_name,
                "active_model": active_model,
                "accounts_online": {"live": bool(live_pid), "paper": bool(paper_pid)},
                "total_equity": round(float(total_equity), 2),
                "total_equity_usd": round(float(total_equity_usd), 2) if total_equity_usd is not None else None,
                "usdt_usd_rate": usdt_usd_rate,
                "balance_source": balance_source,
                "wallet_balance": round(float(wallet_balance), 2),
                "free_balance": round(float(free_balance), 2),
                "used_margin": round(float(used_margin), 2),
                "realized_pnl": session_sum.get("session_pnl_usd", 0.0),
                "realized_pnl_pct": session_sum.get("session_pnl_pct", 0.0),
                "unrealized_pnl": session_sum.get("floating_pnl_usd", 0.0),
                "unrealized_pnl_pct": session_sum.get("floating_pnl_pct", 0.0),
                "open_trades": open_list,
                "open_orders": account_data.get("open_orders", []),
                "closed_trades": closed_list,
                "open_trades_count": len(open_list),
                "closed_trades_count": true_closed_count,
                "session_summary": session_sum,
                "equity_curve": chart_points,
                "config": {
                    "exchange": "Bybit Linear Futures",
                    "margin_mode": "Isolated",
                    "whitelist": cfg_info["whitelist"],
                    "max_open_trades": cfg_info["max_open_trades"],
                    "initial_wallet": init_bal,
                    "current_wallet": round(float(wallet_balance), 2),
                },
                "market_intelligence": market_intel,
                "execution_candidates": execution_candidates,
                "derivatives_market": deriv_data,
                "news_sentiment": sent_data,
                "engine_health": engine_health,
                "emergency_controls": {"close_position": True, "cancel_order": True, "manual_entry": False},
                "client_ip": client_ip,
            }
            self._send_json(200, payload)
            return

        if path == "/api/candles":
            query = urllib.parse.parse_qs(parsed.query)
            pair = query.get("pair", [CORE8_WHITELIST[0]])[0]
            tf = query.get("tf", ["1h"])[0]
            try:
                limit = int(query.get("limit", [120])[0])
            except ValueError:
                limit = 120
            candles = get_candles(pair=pair, tf=tf, limit=limit)
            self._send_json(200, {"pair": pair, "tf": tf, "candles": candles})
            return

        if path == "/api/benchmark":
            self._send_json(200, load_benchmark_data())
            return

        self._send_json(404, {"error": "Endpoint not found"})

    def do_POST(self):
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path
        content_length = int(self.headers.get("Content-Length", 0))
        post_data = self.rfile.read(min(content_length, 65536)) if content_length > 0 else b"{}"
        client_ip = get_client_ip(self)

        whitelisted, _ = is_ip_whitelisted(client_ip)
        if not whitelisted:
            self._send_json(403, {"error": f"IP {client_ip} is not on the device allowlist.", "client_ip": client_ip})
            return

        if path in ("/api/login", "/login"):
            locked, remaining = is_ip_locked(client_ip)
            if locked:
                self._send_json(429, {"error": f"Too many failed attempts. Retry in {remaining}s.", "lockout": True, "remaining_seconds": remaining})
                return
            data = {}
            try:
                data = json.loads(post_data.decode("utf-8"))
            except Exception:
                pass
            password = str(data.get("password") or data.get("pin") or data.get("passcode") or "")
            if DASHBOARD_PASSWORD and hmac.compare_digest(password, DASHBOARD_PASSWORD):
                record_login_attempt(client_ip, True)
                token = create_session(client_ip)
                cookies = [
                    ("Set-Cookie", f"apex_session={token}; Path=/; HttpOnly; SameSite=Lax; Max-Age={SESSION_TTL}"),
                    ("Set-Cookie", f"session_token={token}; Path=/; HttpOnly; SameSite=Lax; Max-Age={SESSION_TTL}"),
                ]
                self._send_json(200, {"success": True, "redirect": "/", "client_ip": client_ip}, extra_headers=cookies)
                return
            record_login_attempt(client_ip, False)
            locked, remaining = is_ip_locked(client_ip)
            if locked:
                self._send_json(429, {"error": "Maximum failed attempts reached. IP locked for 15 minutes.", "lockout": True, "remaining_seconds": remaining})
            else:
                with _security_lock:
                    rem = max(0, MAX_FAILED_ATTEMPTS - len(_failed_login_attempts.get(client_ip, [])))
                self._send_json(401, {"error": f"Invalid passcode. {rem} attempt(s) remaining before 15-minute lockout.", "remaining_attempts": rem})
            return

        if path in ("/api/logout", "/logout"):
            self._revoke_request_sessions()
            clear_cookies = [
                ("Set-Cookie", "apex_session=; Path=/; HttpOnly; SameSite=Lax; Max-Age=0; Expires=Thu, 01 Jan 1970 00:00:00 GMT"),
                ("Set-Cookie", "session_token=; Path=/; HttpOnly; SameSite=Lax; Max-Age=0; Expires=Thu, 01 Jan 1970 00:00:00 GMT"),
            ]
            self._send_json(200, {"success": True, "redirect": "/"}, extra_headers=clear_cookies)
            return

        if not check_auth(self, client_ip):
            self._send_json(401, {"error": "Unauthorized. Sign in required."})
            return

        # Manual entry permanently disabled (Emergency Controls Only policy)
        if path in ("/api/forceenter", "/api/market_fill"):
            self._send_json(403, {"error": "Manual entry is disabled. Only emergency position close and order cancellation are permitted."})
            return

        try:
            data = json.loads(post_data.decode("utf-8"))
        except Exception:
            data = {}

        if path in ("/api/forceexit", "/api/cancel_order"):
            raw_mode = str(data.get("mode", "")).strip().lower()
            if raw_mode not in ("live", "paper", "dryrun"):
                self._send_json(400, {"error": "Explicit mode ('live' or 'paper') is required for emergency actions."})
                return
            norm_mode = normalize_mode(raw_mode)
            trade_id = data.get("trade_id")
            confirm_symbol = str(data.get("confirm_symbol", "")).strip().upper()
            if not trade_id or not confirm_symbol:
                self._send_json(400, {"error": "Both trade_id and confirm_symbol are required."})
                return

            # Server-side double verification: ensure trade_id exists on the requested mode & symbol matches
            open_list = _ft_api_get(norm_mode, "status", timeout=5.0)
            if not isinstance(open_list, list):
                self._send_json(502, {"error": f"Unable to verify open trade on {norm_mode} engine."})
                return
            matched = next((t for t in open_list if str(t.get("trade_id")) == str(trade_id)), None)
            if not matched:
                self._send_json(404, {"error": f"Trade #{trade_id} is not open on the {norm_mode} account."})
                return
            actual_sym = str(matched.get("pair", "")).split("/")[0].upper()
            if confirm_symbol != actual_sym:
                self._send_json(400, {"error": f"Confirmation symbol mismatch: expected '{actual_sym}'."})
                return

            ft_url, ft_auth = _get_ft_api_target(norm_mode)
            try:
                if path == "/api/cancel_order":
                    res = requests.delete(f"{ft_url}/api/v1/trades/{trade_id}/open-order", auth=ft_auth, timeout=10)
                    if res.status_code == 200:
                        self._send_json(200, {"success": True, "mode": norm_mode, "message": f"Open order for {actual_sym} (#{trade_id}) cancelled."})
                    else:
                        self._send_json(res.status_code, {"error": res.text or "Cancel order failed."})
                else:
                    ordertype = str(data.get("ordertype", "market")).lower()
                    if ordertype not in ("market", "limit"):
                        ordertype = "market"
                    res = requests.post(
                        f"{ft_url}/api/v1/forceexit",
                        auth=ft_auth,
                        json={"tradeid": str(trade_id), "ordertype": ordertype},
                        timeout=10,
                    )
                    if res.status_code == 200:
                        self._send_json(200, {"success": True, "mode": norm_mode, "message": f"Emergency exit submitted for {actual_sym} (#{trade_id})."})
                    else:
                        self._send_json(res.status_code, {"error": res.text or "Emergency exit failed."})
            except Exception as e:
                self._send_json(500, {"error": str(e)})
            return

        self._send_json(404, {"error": "Endpoint not found"})


def run_server():
    print(f"Starting AZURA QUANT Dashboard Server on 0.0.0.0:{PORT}...")
    while True:
        try:
            server = ThreadingHTTPServer(("0.0.0.0", PORT), DashboardHandler)
            server.serve_forever()
        except (KeyboardInterrupt, SystemExit):
            break
        except Exception as e:
            print(f"Server restarted after exception: {e}")
            time.sleep(1)


if __name__ == "__main__":
    run_server()
