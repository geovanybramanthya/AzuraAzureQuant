"""
News & Fundamental Sentiment Daemon V2 (AzuraQuant News Layer V2 / NL-V2).

Dual-speed event intelligence daemon designed for ultra-low memory (< 80 MiB RSS),
strict latency budgets (<= 15s cycle, 30s default interval << V34 180s TTL),
100% V1 schema backward-compatibility, and V34 asymmetric SHORT protection.

Key capabilities:
  - Docker PYTHONPATH-safe sibling imports (EC-02)
  - Multi-source concurrent RSS fetcher + optional env-gated CryptoPanic API
  - Per-source circuit breaker (3 failures -> 300s cooldown, bozo/WAF detection)
  - 2-Stage Hybrid Classifier integration (`news_classifier.py`)
  - URL canonicalization + Jaccard story clustering & corroboration tracking
  - Fast Shock Engine (1.5h half-life, 4h window, 30m burst velocity detector)
  - Slow Regime Engine (18h half-life, non-systemic -0.44 soft-floor for V34 safety)
  - Deterministic Macro Calendar (`macro_calendar.py`) + Shadow Catalyst Advisory
  - Atomic cross-platform I/O + [INSTR-BLACKOUT] logs + hourly & JSONL archives
"""

from __future__ import annotations

import calendar
import concurrent.futures
import email.utils
import html
import json
import logging
import math
import os
import re
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from logging.handlers import RotatingFileHandler
from typing import Any, Dict, List, Optional, Set, Tuple, Union

try:
    import dateutil.parser
    HAS_DATEUTIL = True
except ImportError:
    HAS_DATEUTIL = False

import feedparser

# Docker PYTHONPATH-safe 3-tier import guard (EC-02 / Lens 3 MED-1)
try:
    from user_data.modules.news_classifier import (
        CORE8_PAIRS,
        NewsClassifier,
        are_similar_stories,
        classify_article,
        compute_story_fingerprint,
        extract_pairs as classifier_extract_pairs,
    )
    from user_data.modules.macro_calendar import build_upcoming_catalyst_radar, evaluate_macro_window
except ImportError:
    try:
        from modules.news_classifier import (  # type: ignore[no-redef]
            CORE8_PAIRS,
            NewsClassifier,
            are_similar_stories,
            classify_article,
            compute_story_fingerprint,
            extract_pairs as classifier_extract_pairs,
        )
        from modules.macro_calendar import (  # type: ignore[no-redef]
            build_upcoming_catalyst_radar,
            evaluate_macro_window,
        )
    except ImportError:
        from news_classifier import (  # type: ignore[no-redef]
            CORE8_PAIRS,
            NewsClassifier,
            are_similar_stories,
            classify_article,
            compute_story_fingerprint,
            extract_pairs as classifier_extract_pairs,
        )
        from macro_calendar import (  # type: ignore[no-redef]
            build_upcoming_catalyst_radar,
            evaluate_macro_window,
        )

# Deep scrape via Scrapling is DISABLED by default to keep VPS RSS < 80 MiB (EC-04)
ENABLE_DEEP_SCRAPE: bool = os.environ.get("NEWS_ENABLE_DEEP_SCRAPE", "0") == "1"
HAS_SCRAPLING: bool = False
Fetcher: Any = None
if ENABLE_DEEP_SCRAPE:
    try:
        from scrapling import Fetcher as _ScraplingFetcher  # type: ignore[import-not-found]
        Fetcher = _ScraplingFetcher
        HAS_SCRAPLING = True
    except Exception:
        HAS_SCRAPLING = False

# ---------------------------------------------------------------------------
# Constants & Tuning Parameters
# ---------------------------------------------------------------------------

WIB_TZ = timezone(timedelta(hours=7))

TZINFOS: Dict[str, int] = {
    "UTC": 0,
    "GMT": 0,
    "BST": 3600,
    "CET": 3600,
    "CEST": 7200,
    "EST": -18000,
    "EDT": -14400,
    "CST": -21600,
    "CDT": -18000,
    "MST": -25200,
    "MDT": -21600,
    "PST": -28800,
    "PDT": -25200,
    "WIB": 25200,
}

# Target Whitelist Assets (Core-8)
WHITELIST_PAIRS: List[str] = list(CORE8_PAIRS)

# Minimum deduplicated story clusters before a pair score becomes non-neutral
MIN_PAIR_HEADLINE_COUNT: int = 3

# Macro crash / blackout thresholds (EC-03 V34 asymmetric protection)
MACRO_CRASH_ALERT_THRESHOLD: float = -0.45
NON_SYSTEMIC_MACRO_SCORE_FLOOR: float = -0.44
SYSTEMIC_HALT_WINDOW_HOURS: float = 6.0

# Dual-speed decay & window constants
FAST_SHOCK_MAX_AGE_HOURS: float = 4.0
FAST_SHOCK_HALF_LIFE_HOURS: float = 1.5
FAST_SHOCK_BURST_WINDOW_HOURS: float = 0.5  # 30 minutes
FAST_SHOCK_BURST_MIN_SOURCES: int = 3
FAST_SHOCK_SCORE_THRESHOLD: float = 0.45

SLOW_REGIME_HALF_LIFE_HOURS: float = 18.0
PAIR_BLACKOUT_MAX_AGE_HOURS: float = 18.0
CLUSTER_WINDOW_HOURS: float = 6.0
STORY_JACCARD_THRESHOLD: float = 0.55

# Cache, fetch, circuit-breaker, and archive limits (EC-01, EC-04, EC-16, EC-17)
ARTICLE_CACHE_MAX_AGE_HOURS: float = 36.0
ARTICLE_CACHE_MAX_ITEMS: int = 300
ARCHIVED_EVENT_KEYS_MAX: int = 1000

FEED_TIMEOUT_SECONDS: float = 8.0
CYCLE_FETCH_BUDGET_SECONDS: float = 15.0
MAX_FEED_BYTES: int = 2 * 1024 * 1024  # 2 MiB hard cap per feed response
MAX_FETCH_WORKERS: int = 6
DEFAULT_INTERVAL_SECONDS: int = 30

CIRCUIT_BREAKER_THRESHOLD: int = 3
CIRCUIT_BREAKER_COOLDOWN_SEC: float = 300.0

# NL-V3.1 Adaptive Per-Feed HTTP 429 Pacing
DEFAULT_FEED_MIN_POLL_SECONDS: float = 30.0
MAX_ADAPTIVE_POLL_SECONDS: float = 180.0
MAX_RETRY_AFTER_SECONDS: float = 600.0
RATE_LIMIT_DECAY_SUCCESSES: int = 3
FEED_MIN_POLL_INTERVALS: Dict[str, float] = {
    "CoinDesk": 90.0,
    "CryptoPotato": 60.0,
}

_RATE_LIMIT_RETRY_AFTER_RE = re.compile(r"retry_after=([0-9]+(?:\.[0-9]+)?)s", re.IGNORECASE)
_HTTP_429_STATUS_RE = re.compile(
    r"\bhttp(?:\s+error)?\s*429\b|too\s+many\s+requests|status[=:\s]+429\b",
    re.IGNORECASE,
)

SENTIMENT_ARCHIVE_RETENTION_DAYS: int = 30
EVENTS_ARCHIVE_RETENTION_DAYS: int = 60
EVENTS_ARCHIVE_MAX_BYTES: int = 50 * 1024 * 1024  # 50 MiB cap

# RSS Feed Pool (5 core feeds + fast crypto/macro wire RSS sources)
RSS_FEEDS: List[Dict[str, str]] = [
    {"source": "CoinDesk", "url": "https://www.coindesk.com/arc/outboundfeeds/rss/"},
    {"source": "Cointelegraph", "url": "https://cointelegraph.com/rss"},
    {"source": "Decrypt", "url": "https://decrypt.co/feed"},
    {"source": "Blockworks", "url": "https://blockworks.co/feed"},
    {"source": "BeInCrypto", "url": "https://beincrypto.com/feed/"},
    {"source": "The Block", "url": "https://www.theblock.co/rss.xml"},
    {"source": "CryptoPotato", "url": "https://cryptopotato.com/feed/"},
    {"source": "DL News", "url": "https://www.dlnews.com/arc/outboundfeeds/rss/"},
    {
        "source": "Yahoo Finance Macro",
        "url": "https://feeds.finance.yahoo.com/rss/2.0/headline?s=%5EGSPC,BTC-USD&region=US&lang=en-US",
    },
    {
        "source": "CNBC Markets",
        "url": "https://search.cnbc.com/rs/search/combinedcms/view.xml?partnerId=wrss01&id=10000664",
    },
]

TIER1_SOURCES: Set[str] = {
    "CoinDesk",
    "Cointelegraph",
    "Decrypt",
    "Blockworks",
    "The Block",
    "DL News",
    "CNBC Markets",
    "Yahoo Finance Macro",
    "Reuters",
    "Bloomberg",
}

_MAJOR_EXCHANGE_VERIFIED_RE = re.compile(
    r"\b(?:bybit|binance|coinbase|okx|kraken|tether|usdt)\b",
    re.IGNORECASE,
)
_EXPLICIT_HALT_VERIFIED_RE = re.compile(
    r"\b(?:halts?|halted|halting|suspends?|suspended|freezes?|frozen|insolvent|insolvency|bankrupt|bankruptcy|depegs?|depegged|withdrawals?\s+(?:halted|suspended|paused|frozen))\b",
    re.IGNORECASE,
)
_CLOUDFLARE_CHALLENGE_RE = re.compile(
    r"(?:<title>\s*just\s+a\s+moment\.\.\.\s*</title>|cf-browser-verification|attention\s+required!\s*\|\s*cloudflare|challenge-platform)",
    re.IGNORECASE,
)
_TRACKING_PARAMS: Set[str] = {
    "ref",
    "fbclid",
    "gclid",
    "mc_cid",
    "mc_eid",
    "yclid",
    "igshid",
    "s",
    "source",
}

# ---------------------------------------------------------------------------
# Rotating Logging Configuration (EC-17)
# ---------------------------------------------------------------------------

LOG_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "logs")
os.makedirs(LOG_DIR, exist_ok=True)
LOG_FILE = os.path.join(LOG_DIR, "news_sentiment.log")

logger = logging.getLogger("NewsSentimentDaemon")
if not logger.handlers:
    logger.setLevel(logging.INFO)
    _fmt = logging.Formatter("%(asctime)s [%(levelname)s] %(message)s")
    try:
        _fh = RotatingFileHandler(
            LOG_FILE,
            maxBytes=10 * 1024 * 1024,
            backupCount=3,
            encoding="utf-8",
        )
        _fh.setFormatter(_fmt)
        logger.addHandler(_fh)
    except OSError:
        pass
    _sh = logging.StreamHandler(sys.stdout)
    _sh.setFormatter(_fmt)
    logger.addHandler(_sh)
    logger.propagate = False


# ---------------------------------------------------------------------------
# Text, URL, & Timestamp Hygiene Helpers (EC-07, EC-08, EC-09, EC-15)
# ---------------------------------------------------------------------------

def clean_html_text(text: str) -> str:
    """Strips HTML tags, unescapes HTML entities, and normalizes smart quotes/dashes."""
    if not text:
        return ""
    stripped = re.sub(r"<[^>]+>", " ", str(text))
    unescaped = html.unescape(stripped)
    normalized = (
        unescaped.replace("\u2018", "'")
        .replace("\u2019", "'")
        .replace("\u201c", '"')
        .replace("\u201d", '"')
        .replace("\u2013", "-")
        .replace("\u2014", "-")
        .replace("\xa0", " ")
    )
    return re.sub(r"\s+", " ", normalized).strip()


def canonicalize_url(url: str) -> str:
    """Canonicalizes article URLs by stripping tracking params (utm_*, ref, etc.) and fragments."""
    raw = (url or "").strip()
    if not raw:
        return ""
    try:
        parsed = urllib.parse.urlsplit(raw)
        if not parsed.scheme or not parsed.netloc:
            return raw
        scheme = parsed.scheme.lower()
        netloc = parsed.netloc.lower()
        path = parsed.path.rstrip("/") or "/"
        query_pairs = urllib.parse.parse_qsl(parsed.query, keep_blank_values=False)
        filtered = [
            (k, v)
            for k, v in query_pairs
            if not k.lower().startswith("utm_") and k.lower() not in _TRACKING_PARAMS
        ]
        filtered.sort()
        query = urllib.parse.urlencode(filtered)
        return urllib.parse.urlunsplit((scheme, netloc, path, query, ""))
    except Exception:
        return raw


def _safe_float(val: Any, default: float = 0.0) -> float:
    try:
        f = float(val)
        if math.isnan(f) or math.isinf(f):
            return default
        return f
    except (TypeError, ValueError):
        return default


def _parse_retry_after_header(headers: Any, now_utc: Optional[datetime] = None) -> Optional[float]:
    """Parses HTTP Retry-After header (delta-seconds or HTTP-date) into clamped seconds."""
    if headers is None:
        return None
    raw_val: Optional[Any] = None
    try:
        if isinstance(headers, dict):
            for k, v in headers.items():
                if str(k).strip().lower() == "retry-after":
                    raw_val = v
                    break
        elif hasattr(headers, "get"):
            raw_val = headers.get("Retry-After") or headers.get("retry-after")
            if raw_val is None and hasattr(headers, "items"):
                for k, v in headers.items():
                    if str(k).strip().lower() == "retry-after":
                        raw_val = v
                        break
    except Exception:
        raw_val = None
    if raw_val is None or isinstance(raw_val, bool):
        return None
    s = str(raw_val).strip()
    if not s:
        return None
    try:
        sec = float(s)
        if math.isnan(sec) or math.isinf(sec) or sec <= 0.0:
            return None
        return min(MAX_RETRY_AFTER_SECONDS, sec)
    except ValueError:
        pass
    try:
        dt = email.utils.parsedate_to_datetime(s)
        if dt is not None:
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            else:
                dt = dt.astimezone(timezone.utc)
            ref = now_utc or datetime.now(timezone.utc)
            if ref.tzinfo is None:
                ref = ref.replace(tzinfo=timezone.utc)
            delta = (dt - ref).total_seconds()
            if delta > 0.0:
                return min(MAX_RETRY_AFTER_SECONDS, delta)
    except Exception:
        pass
    return None


def _parse_rate_limit_error(error_msg: str) -> Tuple[bool, Optional[float]]:
    """Detects HTTP 429 rate-limit errors and extracts optional Retry-After seconds."""
    msg = str(error_msg or "")
    if not _HTTP_429_STATUS_RE.search(msg):
        return False, None
    m = _RATE_LIMIT_RETRY_AFTER_RE.search(msg)
    if m:
        try:
            return True, min(MAX_RETRY_AFTER_SECONDS, max(1.0, float(m.group(1))))
        except ValueError:
            pass
    return True, None


def format_wib_timestamp(dt_utc: datetime) -> Tuple[str, str]:
    """
    Standardizes UTC datetime into:
    - published_at: ISO-8601 UTC string (e.g. '2026-09-25T13:00:00+00:00')
    - published_wib: Formatted string in local WIB:
      - 'HH:MM WIB' if published on current day (WIB)
      - 'DD/MM HH:MM' if published earlier this year
      - 'DD/MM/YYYY HH:MM' if published in previous years
    """
    if dt_utc.tzinfo is None:
        dt_utc = dt_utc.replace(tzinfo=timezone.utc)
    else:
        dt_utc = dt_utc.astimezone(timezone.utc)

    dt_wib = dt_utc.astimezone(WIB_TZ)
    now_wib = datetime.now(timezone.utc).astimezone(WIB_TZ)

    if dt_utc.microsecond == 0:
        iso_str = dt_utc.strftime("%Y-%m-%dT%H:%M:%S+00:00")
    else:
        iso_str = dt_utc.isoformat()
        if iso_str.endswith("Z"):
            iso_str = iso_str[:-1] + "+00:00"

    if dt_wib.date() == now_wib.date():
        wib_str = dt_wib.strftime("%H:%M WIB")
    elif dt_wib.year == now_wib.year:
        wib_str = dt_wib.strftime("%d/%m %H:%M")
    else:
        wib_str = dt_wib.strftime("%d/%m/%Y %H:%M")

    return iso_str, wib_str


def _clamp_future_timestamp(
    dt_utc: datetime,
    now_utc: datetime,
) -> Tuple[datetime, bool]:
    """Clamps timestamps > now_utc + 5m to now_utc to defeat future clock-skew (EC-07)."""
    if dt_utc.tzinfo is None:
        dt_utc = dt_utc.replace(tzinfo=timezone.utc)
    else:
        dt_utc = dt_utc.astimezone(timezone.utc)
    if now_utc.tzinfo is None:
        now_utc = now_utc.replace(tzinfo=timezone.utc)
    else:
        now_utc = now_utc.astimezone(timezone.utc)

    if dt_utc > now_utc + timedelta(minutes=5):
        return now_utc, True
    return dt_utc, False


def parse_feed_timestamp_detailed(
    entry: Any = None,
    fallback_raw: Optional[Union[str, int, float]] = None,
    now_utc: Optional[datetime] = None,
) -> Tuple[str, str, bool, bool]:
    """
    Parses an RSS entry or raw date string/epoch into:
      (published_at_iso, published_wib, clock_skew_clamped, timestamp_inferred)
    Clamps future timestamps (> now + 5m) to now_utc (EC-07).
    Marks missing/unparseable dates as timestamp_inferred=True (EC-08).
    """
    ref_now = now_utc or datetime.now(timezone.utc)
    if ref_now.tzinfo is None:
        ref_now = ref_now.replace(tzinfo=timezone.utc)

    parsed_dt: Optional[datetime] = None

    # 1. Try struct_time from entry (supports FeedParserDict, dict, or object)
    st = None
    if entry is not None:
        if isinstance(entry, dict):
            st = entry.get("published_parsed") or entry.get("updated_parsed")
        else:
            st = getattr(entry, "published_parsed", None) or getattr(entry, "updated_parsed", None)

    if st:
        try:
            ts = calendar.timegm(st)
            parsed_dt = datetime.fromtimestamp(ts, tz=timezone.utc)
        except Exception:
            parsed_dt = None

    # 2. Extract raw date string or numeric timestamp from entry or fallback
    if parsed_dt is None:
        raw = None
        if entry is not None:
            if isinstance(entry, dict):
                raw = (
                    entry.get("published")
                    or entry.get("updated")
                    or entry.get("pubDate")
                    or entry.get("created")
                    or entry.get("date")
                    or entry.get("published_raw")
                )
            else:
                raw = (
                    getattr(entry, "published", None)
                    or getattr(entry, "updated", None)
                    or getattr(entry, "pubDate", None)
                    or getattr(entry, "created", None)
                    or getattr(entry, "date", None)
                    or getattr(entry, "published_raw", None)
                )

        if not raw and fallback_raw is not None:
            raw = fallback_raw

        if raw is not None:
            if isinstance(raw, (int, float)):
                try:
                    ts = raw / 1000.0 if raw > 1e11 else float(raw)
                    parsed_dt = datetime.fromtimestamp(ts, tz=timezone.utc)
                except Exception:
                    parsed_dt = None
            elif isinstance(raw, str):
                clean_raw = raw.strip()
                if clean_raw:
                    if clean_raw.replace(".", "", 1).isdigit() and len(clean_raw) >= 9:
                        try:
                            val = float(clean_raw)
                            ts = val / 1000.0 if val > 1e11 else val
                            parsed_dt = datetime.fromtimestamp(ts, tz=timezone.utc)
                        except Exception:
                            parsed_dt = None

                    if parsed_dt is None and HAS_DATEUTIL:
                        try:
                            dt = dateutil.parser.parse(clean_raw, tzinfos=TZINFOS)
                            parsed_dt = (
                                dt.replace(tzinfo=timezone.utc)
                                if dt.tzinfo is None
                                else dt.astimezone(timezone.utc)
                            )
                        except Exception:
                            parsed_dt = None

                    if parsed_dt is None:
                        try:
                            dt = email.utils.parsedate_to_datetime(clean_raw)
                            parsed_dt = (
                                dt.replace(tzinfo=timezone.utc)
                                if dt.tzinfo is None
                                else dt.astimezone(timezone.utc)
                            )
                        except Exception:
                            parsed_dt = None

                    if parsed_dt is None:
                        try:
                            dt = datetime.fromisoformat(clean_raw.replace("Z", "+00:00"))
                            parsed_dt = (
                                dt.replace(tzinfo=timezone.utc)
                                if dt.tzinfo is None
                                else dt.astimezone(timezone.utc)
                            )
                        except Exception:
                            parsed_dt = None

    # 3. Clamp future timestamps or infer fallback
    if parsed_dt is not None:
        clamped_dt, was_clamped = _clamp_future_timestamp(parsed_dt, ref_now)
        iso_str, wib_str = format_wib_timestamp(clamped_dt)
        return iso_str, wib_str, was_clamped, False

    iso_str, wib_str = format_wib_timestamp(ref_now)
    return iso_str, wib_str, False, True


def parse_feed_timestamp(
    entry: Any = None,
    fallback_raw: Optional[Union[str, int, float]] = None,
) -> Tuple[str, str]:
    """V1-compatible wrapper returning (published_at_iso, published_wib)."""
    iso_str, wib_str, _, _ = parse_feed_timestamp_detailed(entry=entry, fallback_raw=fallback_raw)
    return iso_str, wib_str


def _parse_iso_to_utc(ts_str: Optional[str]) -> Optional[datetime]:
    if not ts_str or not isinstance(ts_str, str):
        return None
    raw = ts_str.strip()
    if not raw:
        return None
    try:
        dt = datetime.fromisoformat(raw.replace("Z", "+00:00"))
        return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt.astimezone(timezone.utc)
    except Exception:
        pass
    if HAS_DATEUTIL:
        try:
            dt = dateutil.parser.parse(raw, tzinfos=TZINFOS)
            return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt.astimezone(timezone.utc)
        except Exception:
            pass
    return None


def get_article_age_hours(item: Dict[str, Any], now_utc: datetime) -> float:
    """Calculates article age in hours from publication timestamp."""
    ts_str = item.get("published_at") or item.get("fetched_at")
    dt = _parse_iso_to_utc(ts_str)
    if dt is None:
        return 999.0
    if now_utc.tzinfo is None:
        now_utc = now_utc.replace(tzinfo=timezone.utc)
    return max(0.0, (now_utc - dt).total_seconds() / 3600.0)


# ---------------------------------------------------------------------------
# Main Daemon Class (NL-V2)
# ---------------------------------------------------------------------------

class NewsSentimentDaemon:
    def __init__(self, state_file_path: Optional[str] = None):
        base_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        self.state_file = state_file_path or os.path.join(base_dir, "data", "sentiment_state.json")
        os.makedirs(os.path.dirname(self.state_file), exist_ok=True)
        self.events_archive_file = os.path.join(
            os.path.dirname(self.state_file), "news_events_archive.jsonl"
        )

        # 2-Stage Hybrid Classifier (Stage 1 deterministic + optional flag-gated Stage 2 LLM)
        llm_cache_path = os.path.join(os.path.dirname(self.state_file), "news_llm_cache.json")
        self.classifier = NewsClassifier(llm_cache_path=llm_cache_path)

        # Scrapling deep-scrape is strictly opt-in (NEWS_ENABLE_DEEP_SCRAPE=1)
        self.scrapling_fetcher = None
        if ENABLE_DEEP_SCRAPE and HAS_SCRAPLING and Fetcher is not None:
            try:
                self.scrapling_fetcher = Fetcher()
                logger.info("Scrapling Fetcher enabled via NEWS_ENABLE_DEEP_SCRAPE=1.")
            except Exception as exc:
                logger.warning("Could not initialize Scrapling Fetcher: %s", exc)

        # Rolling in-memory article cache (capped at ARTICLE_CACHE_MAX_ITEMS / 36h)
        self.article_cache: Dict[str, Dict[str, Any]] = {}

        # Per-source circuit breaker state (mutated ONLY on main thread)
        self._source_health: Dict[str, Dict[str, Any]] = {}
        for feed_cfg in RSS_FEEDS:
            self._init_source_health(feed_cfg["source"])

        # Observability state (origin/main parity + JSONL dedup)
        self._io_lock = threading.Lock()
        self._prev_blackouts: Dict[str, bool] = {}
        self._last_archive_hour: Optional[str] = None
        self._archived_event_keys: List[str] = []
        self._archived_event_set: Set[str] = set()
        self._last_cycle_feeds_ok: int = 1  # Assume healthy until a live cycle proves all failed

        self._seed_archived_event_keys()
        self.load_existing_state()

    def _seed_archived_event_keys(self) -> None:
        """Seeds deduplication set from tail of news_events_archive.jsonl on startup (ATK-11)."""
        if not os.path.exists(self.events_archive_file):
            return
        try:
            with open(self.events_archive_file, "r", encoding="utf-8", errors="replace") as rf:
                lines = rf.readlines()
            for raw_line in lines[-ARCHIVED_EVENT_KEYS_MAX:]:
                s = raw_line.strip()
                if not s:
                    continue
                try:
                    obj = json.loads(s)
                    if not isinstance(obj, dict):
                        continue
                    fp = (
                        obj.get("story_fingerprint")
                        or compute_story_fingerprint(str(obj.get("title") or ""))
                        or obj.get("title")
                        or ""
                    )
                    pub_prefix = str(obj.get("published_at") or "")[:13]
                    ev_key = f"{fp}|{pub_prefix}"
                    if ev_key not in self._archived_event_set:
                        self._archived_event_set.add(ev_key)
                        self._archived_event_keys.append(ev_key)
                except Exception:
                    continue
        except Exception as exc:
            logger.debug("Could not seed archived event keys: %s", exc)

    def _init_source_health(self, source: str) -> Dict[str, Any]:
        if source not in self._source_health:
            base_poll = float(FEED_MIN_POLL_INTERVALS.get(source, DEFAULT_FEED_MIN_POLL_SECONDS))
            self._source_health[source] = {
                "state": "CLOSED",  # CLOSED | OPEN | HALF_OPEN
                "consecutive_failures": 0,
                "cooldown_until_epoch": 0.0,
                "cooldown_until": None,
                "last_success_at": None,
                "last_error": None,
                "articles_fetched": 0,
                # NL-V3.1 per-feed adaptive pacing fields
                "base_poll_interval_sec": base_poll,
                "effective_poll_interval_sec": base_poll,
                "next_poll_after_epoch": 0.0,
                "consecutive_429s": 0,
                "consecutive_successes": 0,
                "last_retry_after_sec": None,
            }
        return self._source_health[source]

    def _is_source_open(self, source: str, now_epoch: float) -> bool:
        h = self._init_source_health(source)
        if h["state"] == "OPEN":
            if now_epoch < h["cooldown_until_epoch"]:
                return True
            # Cooldown expired -> allow half-open probe
            h["state"] = "HALF_OPEN"
            h["cooldown_until"] = None
            h["cooldown_until_epoch"] = 0.0
        return False

    def _is_source_paced(self, source: str, now_epoch: float) -> bool:
        """Returns True if the source should be skipped this cycle due to per-feed pacing/backoff."""
        h = self._init_source_health(source)
        return now_epoch < float(h.get("next_poll_after_epoch", 0.0))

    def _record_source_success(
        self,
        source: str,
        count: int,
        now_iso: str,
        now_epoch: Optional[float] = None,
    ) -> None:
        h = self._init_source_health(source)
        ts = time.time() if now_epoch is None else float(now_epoch)
        h["state"] = "CLOSED"
        h["consecutive_failures"] = 0
        h["consecutive_429s"] = 0
        h["cooldown_until_epoch"] = 0.0
        h["cooldown_until"] = None
        h["last_success_at"] = now_iso
        h["last_error"] = None
        h["last_retry_after_sec"] = None
        h["articles_fetched"] = count

        # Smoothly decay adaptive poll interval back toward baseline after consecutive successes
        h["consecutive_successes"] = int(h.get("consecutive_successes", 0)) + 1
        base_poll = float(h.get("base_poll_interval_sec", DEFAULT_FEED_MIN_POLL_SECONDS))
        eff_poll = float(h.get("effective_poll_interval_sec", base_poll))
        if eff_poll > base_poll and h["consecutive_successes"] >= RATE_LIMIT_DECAY_SUCCESSES:
            eff_poll = max(base_poll, round(eff_poll / 2.0, 2))
            h["effective_poll_interval_sec"] = eff_poll
            h["consecutive_successes"] = 0
        h["next_poll_after_epoch"] = ts + eff_poll

    def _record_source_failure(self, source: str, error_msg: str, now_epoch: float) -> None:
        h = self._init_source_health(source)
        was_half_open = h["state"] == "HALF_OPEN"
        h["consecutive_successes"] = 0
        h["last_error"] = str(error_msg)[:180]
        h["articles_fetched"] = 0

        is_429, retry_after_sec = _parse_rate_limit_error(error_msg)
        if is_429:
            h["consecutive_429s"] = int(h.get("consecutive_429s", 0)) + 1
            h["last_retry_after_sec"] = retry_after_sec
            base_poll = float(h.get("base_poll_interval_sec", DEFAULT_FEED_MIN_POLL_SECONDS))
            prev_poll = float(h.get("effective_poll_interval_sec", base_poll))
            new_poll = min(MAX_ADAPTIVE_POLL_SECONDS, max(base_poll, prev_poll * 2.0))
            h["effective_poll_interval_sec"] = new_poll
            wait_sec = max(new_poll, retry_after_sec) if retry_after_sec is not None else new_poll
            h["next_poll_after_epoch"] = now_epoch + wait_sec

            total_consecutive = int(h["consecutive_failures"]) + int(h["consecutive_429s"])
            if was_half_open or total_consecutive >= CIRCUIT_BREAKER_THRESHOLD:
                h["consecutive_failures"] = max(total_consecutive, CIRCUIT_BREAKER_THRESHOLD)
                cooldown = max(CIRCUIT_BREAKER_COOLDOWN_SEC, wait_sec)
                until = now_epoch + cooldown
                h["state"] = "OPEN"
                h["cooldown_until_epoch"] = until
                h["cooldown_until"] = datetime.fromtimestamp(until, tz=timezone.utc).isoformat()
                logger.warning(
                    "Circuit breaker TRIPPED for %s after %d consecutive failures (%d HTTP 429s; cooldown %ds): %s",
                    source,
                    h["consecutive_failures"],
                    h["consecutive_429s"],
                    int(cooldown),
                    h["last_error"],
                )
            else:
                logger.info(
                    "Feed %s HTTP 429 rate-limited (#%d); adaptive poll=%.0fs, next poll in %.0fs (cached articles preserved)",
                    source,
                    h["consecutive_429s"],
                    new_poll,
                    wait_sec,
                )
            return

        h["consecutive_failures"] = int(h["consecutive_failures"]) + 1
        total_consecutive = int(h["consecutive_failures"]) + int(h.get("consecutive_429s", 0))
        if was_half_open or total_consecutive >= CIRCUIT_BREAKER_THRESHOLD:
            h["consecutive_failures"] = max(total_consecutive, int(h["consecutive_failures"]))
            until = now_epoch + CIRCUIT_BREAKER_COOLDOWN_SEC
            h["state"] = "OPEN"
            h["cooldown_until_epoch"] = until
            h["cooldown_until"] = datetime.fromtimestamp(until, tz=timezone.utc).isoformat()
            logger.warning(
                "Circuit breaker TRIPPED for %s (%d consecutive failures; cooldown %ds): %s",
                source,
                h["consecutive_failures"],
                int(CIRCUIT_BREAKER_COOLDOWN_SEC),
                h["last_error"],
            )

    def get_source_health_snapshot(self) -> Dict[str, Dict[str, Any]]:
        snapshot: Dict[str, Dict[str, Any]] = {}
        for src, h in self._source_health.items():
            next_ep = float(h.get("next_poll_after_epoch", 0.0))
            snapshot[src] = {
                "state": h["state"],
                "consecutive_failures": h["consecutive_failures"],
                "last_success_at": h["last_success_at"],
                "last_error": h["last_error"],
                "cooldown_until": h["cooldown_until"],
                "articles_fetched": h["articles_fetched"],
                "base_poll_interval_sec": float(h.get("base_poll_interval_sec", DEFAULT_FEED_MIN_POLL_SECONDS)),
                "effective_poll_interval_sec": float(h.get("effective_poll_interval_sec", DEFAULT_FEED_MIN_POLL_SECONDS)),
                "consecutive_429s": int(h.get("consecutive_429s", 0)),
                "next_poll_after": (
                    datetime.fromtimestamp(next_ep, tz=timezone.utc).isoformat()
                    if next_ep > 0.0
                    else None
                ),
            }
        return snapshot

    # -----------------------------------------------------------------------
    # State Persistence Loading
    # -----------------------------------------------------------------------

    def load_existing_state(self) -> None:
        """Loads previous state from disk if available to maintain continuity."""
        if not os.path.exists(self.state_file):
            return
        try:
            with open(self.state_file, "r", encoding="utf-8") as f:
                data = json.load(f)
            if not isinstance(data, dict):
                return
            now_utc = datetime.now(timezone.utc)
            for item in data.get("recent_feed", []):
                if not isinstance(item, dict):
                    continue
                raw_link = item.get("link") or ""
                item_id = canonicalize_url(raw_link) or item.get("title")
                if not item_id:
                    continue

                # Discard legacy poisoned entries with no true publication timestamp
                if not item.get("published_raw") and item.get("published_at") == item.get("fetched_at"):
                    continue

                # Backfill or clamp publication timestamps
                pub_at = item.get("published_at")
                if not pub_at:
                    iso_s, wib_s, clamped, inferred = parse_feed_timestamp_detailed(
                        None,
                        fallback_raw=item.get("published_raw") or item.get("fetched_at"),
                        now_utc=now_utc,
                    )
                    item["published_at"] = iso_s
                    item["published_wib"] = wib_s
                    item["clock_skew_clamped"] = clamped
                    item["timestamp_inferred"] = inferred
                else:
                    dt_parsed = _parse_iso_to_utc(pub_at)
                    if dt_parsed is not None:
                        clamped_dt, was_clamped = _clamp_future_timestamp(dt_parsed, now_utc)
                        if was_clamped:
                            iso_s, wib_s = format_wib_timestamp(clamped_dt)
                            item["published_at"] = iso_s
                            item["published_wib"] = wib_s
                            item["clock_skew_clamped"] = True

                if get_article_age_hours(item, now_utc) > ARTICLE_CACHE_MAX_AGE_HOURS:
                    continue

                # Re-classify through NL-V2 classifier so legacy V1 false-positives clear immediately
                reclassified = self.analyze_article(item)
                self.article_cache[item_id] = reclassified

            logger.info("Loaded %d cached articles from %s", len(self.article_cache), self.state_file)
        except Exception as exc:
            logger.warning("Could not load existing sentiment state (%s): %s", self.state_file, exc)

    # -----------------------------------------------------------------------
    # Feed Fetching (Concurrent + Circuit Breaker + Optional CryptoPanic)
    # -----------------------------------------------------------------------

    def fetch_deep_article_body(self, link: str) -> str:
        """Optional deep scrape via Scrapling (ONLY when NEWS_ENABLE_DEEP_SCRAPE=1)."""
        if not ENABLE_DEEP_SCRAPE or not self.scrapling_fetcher or not link:
            return ""
        parts = link.split("/")
        if (
            not link.startswith(("http://", "https://"))
            or len(parts) < 3
            or "." not in parts[2]
            or "test" in parts[2]
        ):
            return ""
        try:
            res = self.scrapling_fetcher.get(link, timeout=5)
            if getattr(res, "status", 0) == 200:
                paragraphs = res.css("p::text").getall()
                full_text = " ".join(p.strip() for p in paragraphs if len(p.strip()) > 30)
                if full_text:
                    return clean_html_text(full_text)[:1500]
        except Exception as exc:
            logger.debug("Deep article scrape failed for %s: %s", link, exc)
        return ""

    def _fetch_single_feed_raw(
        self,
        feed_cfg: Dict[str, str],
    ) -> Tuple[str, List[Dict[str, Any]], Optional[str]]:
        """Worker function for ThreadPoolExecutor; does NOT mutate shared daemon state."""
        source = feed_cfg["source"]
        url = feed_cfg["url"]
        now_utc = datetime.now(timezone.utc)
        now_iso = now_utc.isoformat()

        try:
            req = urllib.request.Request(
                url,
                headers={
                    "User-Agent": "Mozilla/5.0 (compatible; AzuraQuantNL2/2.0; +https://azuraquant.local)",
                    "Accept": "application/rss+xml, application/xml, text/xml;q=0.9, */*;q=0.8",
                },
            )
            with urllib.request.urlopen(req, timeout=FEED_TIMEOUT_SECONDS) as resp:
                status = getattr(resp, "status", 200)
                if status and int(status) != 200:
                    if int(status) == 429:
                        ra = _parse_retry_after_header(getattr(resp, "headers", None), now_utc=now_utc)
                        if ra is not None:
                            return source, [], f"HTTP 429 Too Many Requests (retry_after={ra:.1f}s)"
                        return source, [], "HTTP 429 Too Many Requests"
                    return source, [], f"HTTP {status}"
                content = resp.read(MAX_FEED_BYTES)
        except urllib.error.HTTPError as exc:
            if int(getattr(exc, "code", 0) or 0) == 429:
                ra = _parse_retry_after_header(getattr(exc, "headers", None), now_utc=now_utc)
                if ra is not None:
                    return source, [], f"HTTP 429 Too Many Requests (retry_after={ra:.1f}s)"
                return source, [], f"HTTP 429 Too Many Requests: {exc}"
            return source, [], f"Fetch error: {exc}"
        except Exception as exc:
            return source, [], f"Fetch error: {exc}"

        if not content:
            return source, [], "Empty response body"

        # Detect Cloudflare/WAF HTTP-200 challenge pages (EC-10) & XML entity bombs (ATK-06)
        head_sample = content[:65536].decode("utf-8", errors="ignore")
        if _CLOUDFLARE_CHALLENGE_RE.search(head_sample[:4096]):
            return source, [], "Cloudflare/WAF HTML challenge page"
        if re.search(r"<!\s*entity\b", head_sample, re.IGNORECASE):
            return source, [], "Blocked XML DTD/ENTITY expansion payload"

        try:
            parsed = feedparser.parse(content)
            entries = getattr(parsed, "entries", []) or []
            if len(entries) == 0 and getattr(parsed, "bozo", False):
                bozo_exc = getattr(parsed, "bozo_exception", "bozo XML")
                return source, [], f"Bozo/empty XML: {bozo_exc}"

            articles: List[Dict[str, Any]] = []
            for entry in entries[:25]:
                title = clean_html_text(getattr(entry, "title", "") or "")[:300]
                if not title:
                    continue

                raw_summary = getattr(entry, "summary", "") or getattr(entry, "description", "") or ""
                clean_summary = clean_html_text(raw_summary)[:800]
                raw_link = (
                    getattr(entry, "link", "")
                    or getattr(entry, "id", "")
                    or getattr(entry, "guid", "")
                    or ""
                )
                link = canonicalize_url(str(raw_link))
                pub_raw = (
                    getattr(entry, "published", "")
                    or getattr(entry, "updated", "")
                    or getattr(entry, "pubDate", "")
                    or getattr(entry, "created", "")
                    or getattr(entry, "date", "")
                    or ""
                )
                pub_iso, pub_wib, skew_clamped, ts_inferred = parse_feed_timestamp_detailed(
                    entry, fallback_raw=pub_raw, now_utc=now_utc
                )

                articles.append(
                    {
                        "source": source,
                        "title": title,
                        "summary": clean_summary,
                        "link": link,
                        "published_at": pub_iso,
                        "published_wib": pub_wib,
                        "published_raw": str(pub_raw),
                        "fetched_at": now_iso,
                        "clock_skew_clamped": skew_clamped,
                        "timestamp_inferred": ts_inferred,
                    }
                )
            return source, articles, None
        except Exception as exc:
            return source, [], f"Parse error: {exc}"

    def _fetch_cryptopanic_raw(self, api_key: str) -> Tuple[str, List[Dict[str, Any]], Optional[str]]:
        """Optional env-gated CryptoPanic API fetcher (active only if CRYPTOPANIC_API_KEY is set)."""
        source = "CryptoPanic"
        now_utc = datetime.now(timezone.utc)
        now_iso = now_utc.isoformat()
        qs = urllib.parse.urlencode({"auth_token": api_key, "public": "true", "kind": "news"})
        url = f"https://cryptopanic.com/api/v1/posts/?{qs}"
        try:
            req = urllib.request.Request(
                url,
                headers={"User-Agent": "Mozilla/5.0 (compatible; AzuraQuantNL2/2.0)"},
            )
            with urllib.request.urlopen(req, timeout=FEED_TIMEOUT_SECONDS) as resp:
                status = getattr(resp, "status", 200)
                if status and int(status) != 200:
                    if int(status) == 429:
                        ra = _parse_retry_after_header(getattr(resp, "headers", None), now_utc=now_utc)
                        if ra is not None:
                            return source, [], f"HTTP 429 Too Many Requests (retry_after={ra:.1f}s)"
                        return source, [], "HTTP 429 Too Many Requests"
                    return source, [], f"HTTP {status}"
                raw_bytes = resp.read(MAX_FEED_BYTES)
            payload = json.loads(raw_bytes.decode("utf-8", errors="replace"))
            results = payload.get("results", []) if isinstance(payload, dict) else []
            articles: List[Dict[str, Any]] = []
            for item in results[:25]:
                if not isinstance(item, dict):
                    continue
                title = clean_html_text(str(item.get("title") or ""))
                if not title:
                    continue
                src_info = item.get("source")
                src_name = (
                    str(src_info.get("title") or source)
                    if isinstance(src_info, dict)
                    else source
                )
                link = canonicalize_url(str(item.get("url") or ""))
                pub_raw = str(item.get("published_at") or item.get("created_at") or "")
                pub_iso, pub_wib, skew_clamped, ts_inferred = parse_feed_timestamp_detailed(
                    None, fallback_raw=pub_raw, now_utc=now_utc
                )
                articles.append(
                    {
                        "source": src_name,
                        "title": title,
                        "summary": "",
                        "link": link,
                        "published_at": pub_iso,
                        "published_wib": pub_wib,
                        "published_raw": pub_raw,
                        "fetched_at": now_iso,
                        "clock_skew_clamped": skew_clamped,
                        "timestamp_inferred": ts_inferred,
                    }
                )
            return source, articles, None
        except urllib.error.HTTPError as exc:
            safe_err = str(exc).replace(api_key, "***")
            if int(getattr(exc, "code", 0) or 0) == 429:
                ra = _parse_retry_after_header(getattr(exc, "headers", None), now_utc=now_utc)
                if ra is not None:
                    return source, [], f"HTTP 429 Too Many Requests (retry_after={ra:.1f}s)"
                return source, [], f"HTTP 429 Too Many Requests: {safe_err}"
            return source, [], f"CryptoPanic error: {safe_err}"
        except Exception as exc:
            # Never leak API key in error message
            safe_err = str(exc).replace(api_key, "***")
            return source, [], f"CryptoPanic error: {safe_err}"

    def fetch_feed(self, feed_cfg: Dict[str, str]) -> List[Dict[str, Any]]:
        """Public single-feed fetch method (V1-compatible) with circuit-breaker & adaptive 429 pacing."""
        source = feed_cfg["source"]
        now_epoch = time.time()
        if self._is_source_open(source, now_epoch) or self._is_source_paced(source, now_epoch):
            return []
        _, articles, err = self._fetch_single_feed_raw(feed_cfg)
        if err is None:
            self._record_source_success(
                source, len(articles), datetime.now(timezone.utc).isoformat(), now_epoch=now_epoch
            )
            return articles
        self._record_source_failure(source, err, now_epoch)
        return []

    # -----------------------------------------------------------------------
    # NLP Classification & V1-Compatible Wrappers
    # -----------------------------------------------------------------------

    def extract_pairs(self, text: str) -> List[str]:
        """Strict Core-8 entity resolver delegated to news_classifier."""
        return classifier_extract_pairs(text)

    def check_pair_blackouts(
        self,
        title: str,
        summary: str,
        pairs: List[str],
        compound_score: float,
    ) -> Dict[str, str]:
        """V1-compatible blackout check delegated to NL-V2 classifier."""
        res = self.classifier.classify_article(title, summary=summary, use_llm=False)
        if not res.get("blackout"):
            return {}
        reason = res.get("blackout_reason") or "Critical crisis trigger"
        return {p: reason for p in (res.get("blackout_pairs") or []) if not pairs or p in pairs}

    def analyze_article(self, article: Dict[str, Any]) -> Dict[str, Any]:
        """Runs NL-V2 structured classification on an article while preserving all V1 keys."""
        title = clean_html_text(str(article.get("title") or ""))[:300]
        summary = clean_html_text(str(article.get("summary") or ""))[:800]
        link = canonicalize_url(str(article.get("link") or ""))
        source = str(article.get("source") or "Unknown")

        # Optional deep scrape (OFF by default)
        if ENABLE_DEEP_SCRAPE and len(summary) < 70 and link and self.scrapling_fetcher:
            deep_body = self.fetch_deep_article_body(link)
            if deep_body:
                summary = deep_body[:500]

        now_utc = datetime.now(timezone.utc)
        pub_at = article.get("published_at")
        pub_wib = article.get("published_wib")
        clock_skew_clamped = bool(article.get("clock_skew_clamped", False))
        timestamp_inferred = bool(article.get("timestamp_inferred", False))

        if not pub_at:
            pub_raw_val = article.get("published_raw")
            pub_at, pub_wib, skew_c, ts_inf = parse_feed_timestamp_detailed(
                None,
                fallback_raw=pub_raw_val if pub_raw_val else article.get("fetched_at"),
                now_utc=now_utc,
            )
            clock_skew_clamped = clock_skew_clamped or skew_c
            if not pub_raw_val and not article.get("fetched_at"):
                timestamp_inferred = True
            else:
                timestamp_inferred = timestamp_inferred or ts_inf
        else:
            dt_p = _parse_iso_to_utc(str(pub_at))
            if dt_p is not None:
                clamped_dt, was_clamped = _clamp_future_timestamp(dt_p, now_utc)
                if was_clamped:
                    pub_at, pub_wib = format_wib_timestamp(clamped_dt)
                    clock_skew_clamped = True
                elif not pub_wib:
                    _, pub_wib = format_wib_timestamp(clamped_dt)
            else:
                pub_at, pub_wib = format_wib_timestamp(now_utc)
                timestamp_inferred = True

        cls_res = self.classifier.classify_article(
            title,
            summary=summary,
            source=source,
            published_at=pub_at,
        )

        compound = round(_safe_float(cls_res.get("compound_score"), 0.0), 4)
        pairs = list(cls_res.get("pairs") or [])
        has_blackout = bool(cls_res.get("blackout", False))
        blackout_pairs = list(cls_res.get("blackout_pairs") or [])
        blackout_reason = cls_res.get("blackout_reason")
        event_type = str(cls_res.get("event_type") or "MARKET_FLOW")
        novelty = str(cls_res.get("novelty") or "BREAKING")
        severity = int(cls_res.get("severity", 0))
        is_exchange_halt = bool(cls_res.get("is_exchange_halt", False))
        story_fp = str(cls_res.get("story_fingerprint") or compute_story_fingerprint(title))

        # Undated articles are excluded from fast_shock BREAKING eligibility (EC-08)
        shock_eligible = bool(cls_res.get("shock_eligible", False)) and not timestamp_inferred

        if has_blackout:
            regime = "CRITICAL_BLACKOUT"
        elif compound >= 0.20:
            regime = "BULLISH"
        elif compound <= -0.20:
            regime = "BEARISH"
        else:
            regime = "NEUTRAL"

        fetched_at = str(article.get("fetched_at") or now_utc.isoformat())

        return {
            # V1 mandatory keys
            "title": title,
            "summary": summary,
            "source": source,
            "link": link,
            "published_at": pub_at,
            "published_wib": pub_wib,
            "published_raw": str(article.get("published_raw") or ""),
            "fetched_at": fetched_at,
            "pairs": pairs,
            "compound_score": compound,
            "regime": regime,
            "blackout": has_blackout,
            "blackout_pairs": blackout_pairs,
            "blackout_reason": blackout_reason,
            # EC-18 Dashboard V2 compatibility aliases
            "score": compound,
            "published": pub_at,
            # NL-V2 structured intelligence metadata
            "direction": str(cls_res.get("direction") or "NEUTRAL"),
            "event_type": event_type,
            "novelty": novelty,
            "severity": severity,
            "shock_eligible": shock_eligible,
            "is_shock": shock_eligible,
            "domain_filtered": bool(cls_res.get("domain_filtered", False)),
            "is_exchange_halt": is_exchange_halt,
            "story_fingerprint": story_fp,
            "corroboration_count": int(article.get("corroboration_count", 1)),
            "corroborating_sources": list(article.get("corroborating_sources") or [source]),
            "clock_skew_clamped": clock_skew_clamped,
            "timestamp_inferred": timestamp_inferred,
            "classifier_stage": str(cls_res.get("classifier_stage") or "deterministic"),
        }

    # -----------------------------------------------------------------------
    # Story Clustering & Corroboration (EC-15)
    # -----------------------------------------------------------------------

    def _cluster_articles(
        self,
        sorted_articles: List[Dict[str, Any]],
        now: datetime,
    ) -> List[Dict[str, Any]]:
        """
        Groups similar stories within CLUSTER_WINDOW_HOURS using story_fingerprint
        Jaccard similarity so syndicated clones do not spam-inflate scores or
        fake burst velocity, while distinct sources increment corroboration_count.
        """
        clusters: List[Dict[str, Any]] = []

        for item in sorted_articles:
            fp = item.get("story_fingerprint") or compute_story_fingerprint(item.get("title", ""))
            item_age = get_article_age_hours(item, now)
            item_src = str(item.get("source") or "Unknown").strip() or "Unknown"
            item_url = canonicalize_url(str(item.get("link") or ""))

            matched_cluster: Optional[Dict[str, Any]] = None
            for cl in clusters:
                if abs(cl["rep_age_h"] - item_age) > CLUSTER_WINDOW_HOURS:
                    continue
                if item_url and cl["rep_url"] and item_url == cl["rep_url"]:
                    matched_cluster = cl
                    break
                if fp and cl["fingerprint"] and (
                    fp == cl["fingerprint"]
                    or are_similar_stories(fp, cl["fingerprint"], threshold=STORY_JACCARD_THRESHOLD)
                ):
                    matched_cluster = cl
                    break

            if matched_cluster is None:
                clusters.append(
                    {
                        "fingerprint": fp,
                        "rep_age_h": item_age,
                        "rep_url": item_url,
                        "canonical": item,
                        "sources": {item_src},
                        "items": [item],
                    }
                )
            else:
                matched_cluster["sources"].add(item_src)
                matched_cluster["items"].append(item)
                # Prefer higher severity, then Tier-1 source, then newer timestamp
                cur_rep = matched_cluster["canonical"]
                cur_rank = (
                    int(cur_rep.get("severity", 0)),
                    1 if cur_rep.get("source") in TIER1_SOURCES else 0,
                    -matched_cluster["rep_age_h"],
                )
                new_rank = (
                    int(item.get("severity", 0)),
                    1 if item_src in TIER1_SOURCES else 0,
                    -item_age,
                )
                if new_rank > cur_rank:
                    matched_cluster["canonical"] = item
                    matched_cluster["rep_age_h"] = item_age

        canonical_list: List[Dict[str, Any]] = []
        for cl in clusters:
            src_list = sorted(cl["sources"])
            corr_cnt = len(src_list)
            rep = cl["canonical"]
            # Merge union of pairs across corroborating cluster items
            merged_pairs: List[str] = []
            for p in WHITELIST_PAIRS:
                if any(p in (it.get("pairs") or []) for it in cl["items"]):
                    merged_pairs.append(p)
            for it in cl["items"]:
                it["corroboration_count"] = corr_cnt
                it["corroborating_sources"] = src_list
            rep_copy = dict(rep)
            rep_copy["pairs"] = merged_pairs if merged_pairs else list(rep.get("pairs") or [])
            rep_copy["corroboration_count"] = corr_cnt
            rep_copy["corroborating_sources"] = src_list
            canonical_list.append(rep_copy)

        return canonical_list

    # -----------------------------------------------------------------------
    # Dual-Speed Aggregation + Macro Calendar + Catalyst Advisory
    # -----------------------------------------------------------------------

    def _is_verified_systemic_halt(self, cluster: Dict[str, Any], now: datetime) -> bool:
        """
        EC-03 Guard: macro_crash_alert / macro_blackout_active ONLY fires on
        corroborated EXCHANGE_HALT (>= 2 distinct sources within 6h) OR single
        Tier-1 verified EXCHANGE_HALT with severity == 3 and explicit halt/insolvency
        on a major exchange / USDT.
        """
        if cluster.get("event_type") != "EXCHANGE_HALT":
            return False
        if cluster.get("novelty") != "BREAKING":
            return False
        if int(cluster.get("severity", 0)) < 3:
            return False
        if get_article_age_hours(cluster, now) > SYSTEMIC_HALT_WINDOW_HOURS:
            return False

        corr = int(cluster.get("corroboration_count", 1))
        if corr >= 2:
            return True

        # Single Tier-1 verified major exchange halt / USDT depeg
        sources = set(cluster.get("corroborating_sources") or [cluster.get("source", "")])
        if sources & TIER1_SOURCES:
            text = f"{cluster.get('title', '')} {cluster.get('summary', '')}"
            if _MAJOR_EXCHANGE_VERIFIED_RE.search(text) and _EXPLICIT_HALT_VERIFIED_RE.search(text):
                return True
        return False

    @staticmethod
    def _is_pair_scoped_hack(item: Dict[str, Any]) -> bool:
        """Return True for pair-scoped HACK_EXPLOIT items isolated to pair_guards."""
        ev_type = item.get("event_type") or item.get("category")
        return ev_type == "HACK_EXPLOIT" and bool(item.get("pairs"))

    def _compute_fast_shock(
        self,
        canonical_clusters: List[Dict[str, Any]],
        all_articles: List[Dict[str, Any]],
        now: datetime,
    ) -> Dict[str, Any]:
        """Computes Fast Shock Engine (1.5h half-life, 4h window, 30m burst detector)."""
        active_shocks: List[Dict[str, Any]] = []
        weighted_sum = 0.0
        weight_total = 0.0
        bear_corroborated_sev3 = False
        bull_corroborated_sev3 = False

        for cl in canonical_clusters:
            if not cl.get("shock_eligible"):
                continue
            if cl.get("timestamp_inferred"):
                continue
            if self._is_pair_scoped_hack(cl):
                continue
            age_h = get_article_age_hours(cl, now)
            if age_h > FAST_SHOCK_MAX_AGE_HOURS:
                continue

            active_shocks.append(cl)
            score = _safe_float(cl.get("compound_score"), 0.0)
            corr = max(1, int(cl.get("corroboration_count", 1)))
            decay_w = 0.5 ** (age_h / FAST_SHOCK_HALF_LIFE_HOURS)
            corr_boost = min(2.0, 1.0 + 0.25 * (corr - 1))
            w = decay_w * corr_boost
            weighted_sum += score * w
            weight_total += w

            if (
                int(cl.get("severity", 0)) >= 3
                and cl.get("event_type") in ("MACRO_SHOCK", "GEOPOLITICAL", "EXCHANGE_HALT")
                and (corr >= 2 or self._is_verified_systemic_halt(cl, now))
            ):
                if score <= -0.15:
                    bear_corroborated_sev3 = True
                elif score >= 0.15:
                    bull_corroborated_sev3 = True

        fast_score = round(weighted_sum / weight_total, 4) if weight_total > 0.0 else 0.0
        fast_score = max(-1.0, min(1.0, fast_score))

        # Burst Velocity Detector: distinct sources within 30 minutes
        bear_sources_30m: Set[str] = set()
        bull_sources_30m: Set[str] = set()
        for item in all_articles:
            if not item.get("shock_eligible") or item.get("timestamp_inferred"):
                continue
            if self._is_pair_scoped_hack(item):
                continue
            age_h = get_article_age_hours(item, now)
            if age_h > FAST_SHOCK_BURST_WINDOW_HOURS:
                continue
            src = str(item.get("source") or "").strip()
            if not src:
                continue
            sc = _safe_float(item.get("compound_score"), 0.0)
            if sc <= -0.15:
                bear_sources_30m.add(src)
            elif sc >= 0.15:
                bull_sources_30m.add(src)

        if fast_score <= -0.15:
            direction = "BEARISH"
            distinct_sources_30m = len(bear_sources_30m)
        elif fast_score >= 0.15:
            direction = "BULLISH"
            distinct_sources_30m = len(bull_sources_30m)
        else:
            direction = "NEUTRAL"
            distinct_sources_30m = max(len(bear_sources_30m), len(bull_sources_30m))

        bear_burst = bool(
            len(bear_sources_30m) >= FAST_SHOCK_BURST_MIN_SOURCES
            or bear_corroborated_sev3
        )
        bull_burst = bool(
            len(bull_sources_30m) >= FAST_SHOCK_BURST_MIN_SOURCES
            or bull_corroborated_sev3
        )
        burst_active = bool(bear_burst or bull_burst)

        bearish_shock = bool(fast_score <= -FAST_SHOCK_SCORE_THRESHOLD and bear_burst)
        bullish_shock = bool(fast_score >= FAST_SHOCK_SCORE_THRESHOLD and bull_burst)

        top_event_type = "NONE"
        top_headline = ""
        if active_shocks:
            top_item = max(
                active_shocks,
                key=lambda x: (
                    int(x.get("severity", 0)),
                    int(x.get("corroboration_count", 1)),
                    abs(_safe_float(x.get("compound_score"), 0.0)),
                    -get_article_age_hours(x, now),
                ),
            )
            top_event_type = str(top_item.get("event_type") or "MARKET_FLOW")
            top_headline = str(top_item.get("title") or "")

        return {
            "score": fast_score,
            "direction": direction,
            "burst_active": burst_active,
            "distinct_sources_30m": distinct_sources_30m,
            "bearish_shock": bearish_shock,
            "bullish_shock": bullish_shock,
            "top_event_type": top_event_type,
            "top_headline": top_headline,
            "active_shock_count": len(active_shocks),
        }

    def _build_catalyst_advisory(
        self,
        fast_shock: Dict[str, Any],
        macro_cal: Dict[str, Any],
        macro_crash_alert: bool,
        raw_macro_score: float,
    ) -> Dict[str, Any]:
        """Builds shadow-only catalyst advisory (execution_enabled is ALWAYS False)."""
        window_state = str(macro_cal.get("window_state") or "NONE")
        active_ev = macro_cal.get("active_event") or {}
        ev_title = active_ev.get("title", "Macro Event") if isinstance(active_ev, dict) else "Macro Event"

        anti_chase = (
            "Anti-Chase Guard: avoid entering after >2.5% 1H impulse or RSI<25/RSI>75 "
            "capitulation; prefer T+1H..T+12H PAD structure or clean pullback."
        )

        if macro_crash_alert:
            signal = "STAND_DOWN"
            reason = "Systemic EXCHANGE_HALT corroborated; stand down both directions."
        elif window_state in ("PRE_EVENT_30M", "LIVE_SHOCK_0_60M"):
            signal = "STAND_DOWN"
            reason = f"Macro calendar {window_state} active ({ev_title}); avoid whipsaw."
        elif fast_shock.get("bearish_shock"):
            signal = "SHORT_BIAS_WATCH"
            reason = (
                f"Fast bearish shock ({fast_shock['score']:+.2f}, "
                f"{fast_shock['distinct_sources_30m']} sources/30m, {fast_shock['top_event_type']})."
            )
        elif fast_shock.get("bullish_shock"):
            signal = "LONG_BIAS_WATCH"
            reason = (
                f"Fast bullish shock ({fast_shock['score']:+.2f}, "
                f"{fast_shock['distinct_sources_30m']} sources/30m, {fast_shock['top_event_type']})."
            )
        elif window_state == "PAD_DRIFT_1H_12H":
            if fast_shock["score"] <= -0.25 or raw_macro_score <= -0.20:
                signal = "SHORT_BIAS_WATCH"
                reason = f"PAD_DRIFT_1H_12H ({ev_title}) with bearish catalyst alignment."
            elif fast_shock["score"] >= 0.25 or raw_macro_score >= 0.20:
                signal = "LONG_BIAS_WATCH"
                reason = f"PAD_DRIFT_1H_12H ({ev_title}) with bullish catalyst alignment."
            else:
                signal = "NONE"
                reason = f"PAD_DRIFT_1H_12H ({ev_title}) active; directional bias neutral."
        else:
            signal = "NONE"
            reason = "No active fast shock burst or macro catalyst window."

        return {
            "mode": "SHADOW_ONLY",
            "signal": signal,
            "reason": reason,
            "anti_chase_reminder": anti_chase,
            "execution_enabled": False,
        }

    def _build_v35_asymmetric_block(
        self,
        *,
        systemic_halt: bool,
        fast_shock: Dict[str, Any],
        canonical_clusters: List[Dict[str, Any]],
        pair_state: Dict[str, Any],
        macro_cal: Dict[str, Any],
        now: datetime,
    ) -> Dict[str, Any]:
        """
        Builds the additive NL-V3 `v35_asymmetric` live contract cleanly separating
        2-way systemic halts from 1-way directional shocks and per-pair guards.
        """
        fast_score = _safe_float(fast_shock.get("score"), 0.0)
        bearish_shock = bool(fast_shock.get("bearish_shock", False))
        bullish_shock = bool(fast_shock.get("bullish_shock", False))

        # Corroborated sources: max of 30m burst distinct sources and active shock cluster corroboration
        max_cluster_corr = 0
        for cl in canonical_clusters:
            if not cl.get("shock_eligible") or cl.get("timestamp_inferred") or self._is_pair_scoped_hack(cl):
                continue
            if get_article_age_hours(cl, now) <= FAST_SHOCK_MAX_AGE_HOURS:
                c_cnt = int(cl.get("corroboration_count", 1))
                if c_cnt > max_cluster_corr:
                    max_cluster_corr = c_cnt

        corroborated_sources = max(
            int(fast_shock.get("distinct_sources_30m", 0)),
            max_cluster_corr if (bearish_shock or bullish_shock or systemic_halt) else 0,
        )

        category = str(fast_shock.get("top_event_type") or "NONE")
        if systemic_halt and category == "NONE":
            category = "EXCHANGE_HALT"

        if systemic_halt or bearish_shock:
            bias = "BEAR"
        elif bullish_shock:
            bias = "BULL"
        elif fast_score <= -0.25:
            bias = "BEAR"
        elif fast_score >= 0.25:
            bias = "BULL"
        else:
            bias = "NEUTRAL"

        intensity = abs(fast_score)
        if systemic_halt:
            intensity = max(intensity, 0.85)
        intensity = round(max(0.0, min(1.0, intensity)), 4)

        # Asymmetric global directional blocks:
        # - global_long_block: systemic_halt OR corroborated severe bear shock
        # - global_short_block: systemic_halt OR corroborated severe bull shock
        #   (NEVER set True by bear shocks!)
        global_long_block = bool(systemic_halt or bearish_shock)
        global_short_block = bool(systemic_halt or (bullish_shock and not bearish_shock))

        pair_guards: Dict[str, Dict[str, Any]] = {}
        for pair in WHITELIST_PAIRS:
            p_info = pair_state.get(pair) or {}
            p_blackout = bool(p_info.get("blackout_active", False))
            p_score = round(_safe_float(p_info.get("sentiment_score"), 0.0), 4)

            p_long_block = bool(global_long_block or p_blackout)
            p_short_block = bool(global_short_block)

            if systemic_halt:
                p_reason = "systemic_exchange_halt"
            elif p_blackout:
                p_reason = str(p_info.get("blackout_reason") or "pair_event_blackout")
            elif global_long_block:
                p_reason = f"global_bear_shock:{category}"
            elif global_short_block:
                p_reason = f"global_bull_shock:{category}"
            else:
                p_reason = "clear"

            pair_guards[pair] = {
                "long_block": p_long_block,
                "short_block": p_short_block,
                "bias_score": p_score,
                "reason": p_reason,
            }

        return {
            "systemic_halt": bool(systemic_halt),
            "directional_shock": {
                "bias": bias,
                "intensity": intensity,
                "corroborated_sources": corroborated_sources,
                "category": category,
            },
            "global_long_block": global_long_block,
            "global_short_block": global_short_block,
            "pair_guards": pair_guards,
            "macro_window": dict(macro_cal),
        }

    def aggregate_sentiment(self) -> Dict[str, Any]:
        """Computes dual-speed macro sentiment, fast shock, per-pair risk states, and V2 telemetry."""
        now = datetime.now(timezone.utc)

        def get_article_sort_ts(item: Dict[str, Any]) -> float:
            ts_str = item.get("published_at") or item.get("fetched_at")
            dt = _parse_iso_to_utc(ts_str)
            if dt is None:
                return 0.0
            # Clamp sort key to now so future timestamps can never pin index 0 (EC-07)
            clamped_dt, _ = _clamp_future_timestamp(dt, now)
            return clamped_dt.timestamp()

        # Prune articles older than 36h and cap rolling cache at 300 entries (EC-17)
        self.article_cache = {
            k: v
            for k, v in self.article_cache.items()
            if get_article_age_hours(v, now) <= ARTICLE_CACHE_MAX_AGE_HOURS
        }
        all_articles = list(self.article_cache.values())
        all_articles.sort(key=get_article_sort_ts, reverse=True)

        if len(all_articles) > ARTICLE_CACHE_MAX_ITEMS:
            kept = all_articles[:ARTICLE_CACHE_MAX_ITEMS]
            self.article_cache = {
                canonicalize_url(str(it.get("link") or "")) or str(it.get("title") or ""): it
                for it in kept
            }
            all_articles = kept

        # Deduplicate & cluster stories for corroboration tracking (EC-15)
        canonical_clusters = self._cluster_articles(all_articles, now)

        # 1. Fast Shock Engine (1.5h half-life, 4h window, 30m burst velocity)
        fast_shock = self._compute_fast_shock(canonical_clusters, all_articles, now)

        # 2. Slow Regime Engine (18h half-life over deduplicated domain-relevant clusters)
        domain_clusters = [cl for cl in canonical_clusters if not cl.get("domain_filtered")]
        macro_weighted = 0.0
        macro_weights = 0.0
        for cl in domain_clusters[:100]:
            age_h = get_article_age_hours(cl, now)
            w = 0.5 ** (age_h / SLOW_REGIME_HALF_LIFE_HOURS) if age_h >= 0 else 1.0
            macro_weighted += _safe_float(cl.get("compound_score"), 0.0) * w
            macro_weights += w

        raw_macro_score = (
            round(max(-1.0, min(1.0, macro_weighted / macro_weights)), 4)
            if macro_weights > 0.0
            else 0.0
        )

        # EC-03 CRITICAL GUARD:
        # Remove V1's bearish_cnt > bullish_cnt * 3 hair-trigger completely!
        # Fire macro_blackout_active & macro_crash_alert ONLY on corroborated EXCHANGE_HALT.
        systemic_halt_clusters = [
            cl for cl in canonical_clusters if self._is_verified_systemic_halt(cl, now)
        ]
        macro_blackout_active = len(systemic_halt_clusters) > 0
        macro_crash_alert = macro_blackout_active

        # Soft-floor non-systemic macro_sentiment.score at -0.44 so frozen V34's
        # symmetric `macro_score <= -0.45` bug NEVER chokes SHORT alpha!
        if macro_crash_alert:
            macro_score = round(min(raw_macro_score, MACRO_CRASH_ALERT_THRESHOLD), 4)
        else:
            macro_score = round(max(NON_SYSTEMIC_MACRO_SCORE_FLOOR, raw_macro_score), 4)

        if macro_score >= 0.12:
            macro_regime = "BULLISH"
        elif macro_score <= -0.12:
            macro_regime = "BEARISH"
        else:
            macro_regime = "NEUTRAL"

        # 24h sample counts over deduplicated domain-relevant clusters
        recent_clusters = [
            cl for cl in domain_clusters if get_article_age_hours(cl, now) <= 24.0
        ]
        sample_clusters = recent_clusters[:100] if recent_clusters else domain_clusters[:100]
        scores = [_safe_float(cl.get("compound_score"), 0.0) for cl in sample_clusters]
        bullish_cnt = sum(1 for s in scores if s >= 0.15)
        bearish_cnt = sum(1 for s in scores if s <= -0.15)
        neutral_cnt = len(scores) - bullish_cnt - bearish_cnt

        # 3. Per-pair risk state (all 8 WHITELIST_PAIRS always populated, EC-20)
        pair_state: Dict[str, Any] = {}
        for pair in WHITELIST_PAIRS:
            pair_clusters = [cl for cl in canonical_clusters if pair in (cl.get("pairs") or [])]

            weighted_sum = 0.0
            weights_sum = 0.0
            active_blackouts: List[Dict[str, Any]] = []

            for cl in pair_clusters:
                age_h = get_article_age_hours(cl, now)
                sc = _safe_float(cl.get("compound_score"), 0.0)
                w = 0.5 ** (age_h / SLOW_REGIME_HALF_LIFE_HOURS) if age_h >= 0 else 1.0
                weighted_sum += sc * w
                weights_sum += w

                if (
                    age_h <= PAIR_BLACKOUT_MAX_AGE_HOURS
                    and cl.get("blackout")
                    and cl.get("novelty") == "BREAKING"
                    and cl.get("event_type") != "OPINION_NOISE"
                    and pair in (cl.get("blackout_pairs") or [])
                ):
                    active_blackouts.append(cl)

            avg_score = (
                round(max(-1.0, min(1.0, weighted_sum / weights_sum)), 4)
                if weights_sum > 0.0
                else 0.0
            )

            # Enforce MIN_PAIR_HEADLINE_COUNT on deduplicated canonical clusters (EC-15)
            if len(pair_clusters) < MIN_PAIR_HEADLINE_COUNT:
                avg_score = 0.0

            blackout_active = len(active_blackouts) > 0
            blackout_reason = active_blackouts[0].get("blackout_reason") if blackout_active else None

            if blackout_active:
                pair_regime = "BLACKOUT_RISK"
            elif avg_score >= 0.15:
                pair_regime = "BULLISH_TAILWIND"
            elif avg_score <= -0.15:
                pair_regime = "BEARISH_HEADWIND"
            else:
                pair_regime = "NEUTRAL"

            latest_item = pair_clusters[0] if pair_clusters else None

            pair_state[pair] = {
                "pair": pair,
                "sentiment_score": avg_score,
                "sentiment_regime": pair_regime,
                "headline_count": len(pair_clusters),
                "blackout_active": blackout_active,
                "is_event_risk_blackout": blackout_active,
                "blackout_reason": blackout_reason,
                "latest_headline": (
                    latest_item["title"] if latest_item else "No recent asset-specific headlines"
                ),
                "latest_headline_score": (
                    _safe_float(latest_item.get("compound_score"), 0.0) if latest_item else 0.0
                ),
                "latest_headline_source": latest_item["source"] if latest_item else "-",
            }

        # 4. Macro Calendar & Shadow Catalyst Advisory
        try:
            macro_cal = evaluate_macro_window(now)
        except Exception as exc:
            logger.warning("Macro calendar evaluation failed: %s", exc)
            macro_cal = {
                "window_state": "NONE",
                "active_event": None,
                "hours_since_event": None,
                "next_event": None,
                "minutes_to_next_event": None,
                "pad_eligible": False,
            }

        # 4b. Additive Upcoming Seasonal + Narrow-Context News-RAG Catalyst Radar
        try:
            radar = build_upcoming_catalyst_radar(now, articles=all_articles, limit=6)
            macro_cal["upcoming_events"] = radar.get("upcoming_events", [])
            macro_cal["news_extracted_count"] = int(radar.get("news_extracted_count", 0))
            macro_cal["news_matched_total"] = int(radar.get("news_matched_total", 0))
        except Exception as exc:
            logger.warning("Upcoming catalyst radar failed: %s", exc)
            macro_cal.setdefault("upcoming_events", [])
            macro_cal.setdefault("news_extracted_count", 0)
            macro_cal.setdefault("news_matched_total", 0)

        catalyst_advisory = self._build_catalyst_advisory(
            fast_shock=fast_shock,
            macro_cal=macro_cal,
            macro_crash_alert=macro_crash_alert,
            raw_macro_score=raw_macro_score,
        )

        v35_asymmetric = self._build_v35_asymmetric_block(
            systemic_halt=macro_blackout_active,
            fast_shock=fast_shock,
            canonical_clusters=canonical_clusters,
            pair_state=pair_state,
            macro_cal=macro_cal,
            now=now,
        )

        # 5. [INSTR-BLACKOUT] transition logging (origin/main parity, EC-05)
        for _pair, _pstate in pair_state.items():
            _cur = bool(_pstate["blackout_active"])
            _old = self._prev_blackouts.get(_pair)
            if _old is not None and _old != _cur:
                logger.info(
                    "[INSTR-BLACKOUT] pair=%s blackout %s->%s reason=%s at=%s",
                    _pair,
                    _old,
                    _cur,
                    _pstate.get("blackout_reason"),
                    now.isoformat(),
                )
            self._prev_blackouts[_pair] = _cur

        for _key, _cur in (
            ("MACRO_BLACKOUT", macro_blackout_active),
            ("MACRO_CRASH", macro_crash_alert),
        ):
            _old = self._prev_blackouts.get(_key)
            if _old is not None and _old != _cur:
                logger.info(
                    "[INSTR-BLACKOUT] pair=%s blackout %s->%s reason=macro at=%s",
                    _key,
                    _old,
                    _cur,
                    now.isoformat(),
                )
            self._prev_blackouts[_key] = _cur

        # Ensure EC-18 Dashboard V2 aliases exist on every deduplicated recent_feed item (ATK-10)
        recent_feed: List[Dict[str, Any]] = []
        for it in canonical_clusters[:50]:
            feed_item = dict(it)
            feed_item["score"] = _safe_float(feed_item.get("compound_score"), 0.0)
            feed_item["published"] = str(feed_item.get("published_at") or "")
            recent_feed.append(feed_item)

        daemon_status = "ONLINE" if (self._last_cycle_feeds_ok > 0 or len(all_articles) > 0) else "DEGRADED"

        state_payload: Dict[str, Any] = {
            "last_updated": now.isoformat(),
            "daemon_status": daemon_status,
            "schema_version": "2.0",
            "nl_v3_contract_version": "3.0",
            "total_articles_cached": len(all_articles),
            "macro_sentiment": {
                "score": macro_score,
                "raw_score": raw_macro_score,
                "regime": macro_regime,
                "macro_blackout_active": macro_blackout_active,
                "is_macro_blackout_active": macro_blackout_active,
                "macro_crash_alert": macro_crash_alert,
                "is_macro_crash_alert": macro_crash_alert,
                "sample_size": len(scores),
                "bullish_count": bullish_cnt,
                "bearish_count": bearish_cnt,
                "neutral_count": neutral_cnt,
            },
            "macro_blackout_active": macro_blackout_active,
            "is_macro_blackout_active": macro_blackout_active,
            "macro_crash_alert": macro_crash_alert,
            "is_macro_crash_alert": macro_crash_alert,
            "pairs": pair_state,
            "recent_feed": recent_feed,
            # NL-V2 additive blocks
            "fast_shock": fast_shock,
            "macro_calendar": macro_cal,
            "catalyst_advisory": catalyst_advisory,
            "source_health": self.get_source_health_snapshot(),
            # NL-V3 additive V35 asymmetric live contract
            "v35_asymmetric": v35_asymmetric,
        }

        return state_payload

    # -----------------------------------------------------------------------
    # Atomic I/O & Fail-Safe Archives (EC-05, EC-06)
    # -----------------------------------------------------------------------

    def _atomic_write_json(self, target_path: str, payload: Dict[str, Any]) -> None:
        """Writes JSON atomically with writer lock, unique tmp filename, fsync, and Windows retry."""
        with self._io_lock:
            parent = os.path.dirname(target_path)
            if parent:
                os.makedirs(parent, exist_ok=True)
            tmp_file = f"{target_path}.{os.getpid()}.{threading.get_ident()}.{time.time_ns()}.tmp"
            try:
                with open(tmp_file, "w", encoding="utf-8") as f:
                    json.dump(payload, f, indent=2, ensure_ascii=False)
                    f.flush()
                    try:
                        os.fsync(f.fileno())
                    except OSError:
                        pass

                last_err: Optional[Exception] = None
                for attempt in range(1, 16):
                    try:
                        os.replace(tmp_file, target_path)
                        return
                    except (PermissionError, OSError) as exc:
                        last_err = exc
                        time.sleep(0.02 * attempt)
                if last_err is not None:
                    raise last_err
            finally:
                if os.path.exists(tmp_file):
                    try:
                        os.remove(tmp_file)
                    except OSError:
                        pass

    def _write_hourly_sentiment_archive(self, state_payload: Dict[str, Any]) -> None:
        """Preserves origin/main hourly sentiment_archive/ (30-day retention, atomic, fail-safe)."""
        _now_utc = datetime.now(timezone.utc)
        _hour_key = _now_utc.strftime("%Y%m%d-%H")
        if self._last_archive_hour == _hour_key:
            return

        _archive_dir = os.path.join(os.path.dirname(self.state_file), "sentiment_archive")
        os.makedirs(_archive_dir, exist_ok=True)
        _archive_path = os.path.join(
            _archive_dir,
            f"sentiment_state_{_now_utc.strftime('%Y%m%d-%H%M')}.json",
        )
        self._atomic_write_json(_archive_path, state_payload)
        self._last_archive_hour = _hour_key

        # Prune archives older than 30 days
        _cutoff = _now_utc - timedelta(days=SENTIMENT_ARCHIVE_RETENTION_DAYS)
        for _fname in os.listdir(_archive_dir):
            if _fname.startswith("sentiment_state_") and _fname.endswith(".json"):
                _fpath = os.path.join(_archive_dir, _fname)
                try:
                    if datetime.fromtimestamp(os.path.getmtime(_fpath), tz=timezone.utc) < _cutoff:
                        os.remove(_fpath)
                except OSError:
                    pass

    def _append_events_archive(self, state_payload: Dict[str, Any]) -> None:
        """
        Append-only news_events_archive.jsonl logging deduplicated breaking events
        (severity >= 1) + fast_shock + macro_calendar + catalyst_advisory, with
        60-day retention and 50 MiB size cap. Fail-safe isolated.
        """
        now_utc = datetime.now(timezone.utc)
        now_iso = now_utc.isoformat()
        new_records: List[Dict[str, Any]] = []

        with self._io_lock:
            for item in state_payload.get("recent_feed", []):
                if item.get("novelty") != "BREAKING" or int(item.get("severity", 0)) < 1:
                    continue
                fp = (
                    item.get("story_fingerprint")
                    or compute_story_fingerprint(str(item.get("title") or ""))
                    or item.get("title")
                    or ""
                )
                ev_key = f"{fp}|{str(item.get('published_at') or '')[:13]}"
                if ev_key in self._archived_event_set:
                    continue

                self._archived_event_set.add(ev_key)
                self._archived_event_keys.append(ev_key)
                if len(self._archived_event_keys) > ARCHIVED_EVENT_KEYS_MAX:
                    oldest = self._archived_event_keys.pop(0)
                    self._archived_event_set.discard(oldest)

                new_records.append(
                    {
                        "logged_at": now_iso,
                        "story_fingerprint": fp,
                        "title": item.get("title"),
                        "source": item.get("source"),
                        "link": item.get("link"),
                        "published_at": item.get("published_at"),
                        "pairs": item.get("pairs", []),
                        "compound_score": item.get("compound_score", 0.0),
                        "event_type": item.get("event_type"),
                        "novelty": item.get("novelty"),
                        "severity": item.get("severity", 0),
                        "shock_eligible": item.get("shock_eligible", False),
                        "corroboration_count": item.get("corroboration_count", 1),
                        "blackout": item.get("blackout", False),
                        "blackout_pairs": item.get("blackout_pairs", []),
                        "fast_shock": state_payload.get("fast_shock"),
                        "macro_calendar": state_payload.get("macro_calendar"),
                        "catalyst_advisory": state_payload.get("catalyst_advisory"),
                    }
                )

            if not new_records:
                return

            with open(self.events_archive_file, "a", encoding="utf-8") as af:
                for rec in new_records:
                    af.write(json.dumps(rec, ensure_ascii=False) + "\n")

        # Enforce 50 MiB size cap & 60-day retention if file exceeds threshold
        try:
            fsize = os.path.getsize(self.events_archive_file)
            if fsize > EVENTS_ARCHIVE_MAX_BYTES:
                cutoff = now_utc - timedelta(days=EVENTS_ARCHIVE_RETENTION_DAYS)
                kept_lines: List[str] = []
                with open(self.events_archive_file, "r", encoding="utf-8", errors="replace") as rf:
                    for line in rf:
                        line_s = line.strip()
                        if not line_s:
                            continue
                        try:
                            obj = json.loads(line_s)
                            ts = _parse_iso_to_utc(obj.get("logged_at") or obj.get("published_at"))
                            if ts is None or ts >= cutoff:
                                kept_lines.append(line_s)
                        except Exception:
                            continue
                # Trim oldest lines if still above 80% of 50 MiB cap
                target_bytes = int(EVENTS_ARCHIVE_MAX_BYTES * 0.8)
                trimmed: List[str] = []
                acc_bytes = 0
                for line_s in reversed(kept_lines):
                    b_len = len(line_s.encode("utf-8")) + 1
                    if acc_bytes + b_len > target_bytes:
                        break
                    trimmed.append(line_s)
                    acc_bytes += b_len
                trimmed.reverse()

                tmp_arch = f"{self.events_archive_file}.{os.getpid()}.{time.time_ns()}.tmp"
                try:
                    with open(tmp_arch, "w", encoding="utf-8") as wf:
                        wf.write("\n".join(trimmed) + ("\n" if trimmed else ""))
                    os.replace(tmp_arch, self.events_archive_file)
                finally:
                    if os.path.exists(tmp_arch):
                        try:
                            os.remove(tmp_arch)
                        except OSError:
                            pass
        except OSError:
            pass

    def save_state(self, state_payload: Dict[str, Any]) -> None:
        """Atomically saves sentiment state to disk + fail-safe archives."""
        try:
            self._atomic_write_json(self.state_file, state_payload)
            logger.info(
                "Sentiment state updated (%s). Macro: %+.4f (raw %+.4f, %s) | FastShock: %+.4f (burst=%s)",
                self.state_file,
                state_payload["macro_sentiment"]["score"],
                state_payload["macro_sentiment"].get("raw_score", state_payload["macro_sentiment"]["score"]),
                state_payload["macro_sentiment"]["regime"],
                state_payload.get("fast_shock", {}).get("score", 0.0),
                state_payload.get("fast_shock", {}).get("burst_active", False),
            )
        except Exception as exc:
            logger.error("Error saving sentiment state: %s", exc)
            return

        # Fail-safe hourly archive (origin/main parity, EC-05)
        try:
            self._write_hourly_sentiment_archive(state_payload)
        except Exception as arch_exc:
            logger.warning("[INSTR-ARCHIVE] hourly archive failed (main save unaffected): %s", arch_exc)

        # Fail-safe append-only breaking events JSONL archive (EC-05)
        try:
            self._append_events_archive(state_payload)
        except Exception as ev_exc:
            logger.warning("[INSTR-EVENTS-ARCHIVE] events archive failed (main save unaffected): %s", ev_exc)

    # -----------------------------------------------------------------------
    # Main Concurrent Cycle & Loop (EC-01, EC-16)
    # -----------------------------------------------------------------------

    def run_cycle(self) -> Dict[str, Any]:
        """Executes a single concurrent fetch, classify, aggregate, and persist cycle."""
        cycle_start = time.monotonic()
        logger.info("Executing NL-V2 news sentiment scan cycle...")

        now_epoch = time.time()
        now_iso = datetime.now(timezone.utc).isoformat()
        cp_api_key = os.environ.get("CRYPTOPANIC_API_KEY", "").strip()

        active_feeds = [
            cfg
            for cfg in RSS_FEEDS
            if not self._is_source_open(cfg["source"], now_epoch)
            and not self._is_source_paced(cfg["source"], now_epoch)
        ]
        use_cp = (
            bool(cp_api_key)
            and not self._is_source_open("CryptoPanic", now_epoch)
            and not self._is_source_paced("CryptoPanic", now_epoch)
        )

        fetched_batches: List[Tuple[str, List[Dict[str, Any]], Optional[str]]] = []
        pool = concurrent.futures.ThreadPoolExecutor(max_workers=MAX_FETCH_WORKERS)
        try:
            futures: Dict[concurrent.futures.Future[Tuple[str, List[Dict[str, Any]], Optional[str]]], str] = {}
            for cfg in active_feeds:
                fut = pool.submit(self._fetch_single_feed_raw, cfg)
                futures[fut] = cfg["source"]
            if use_cp:
                fut = pool.submit(self._fetch_cryptopanic_raw, cp_api_key)
                futures[fut] = "CryptoPanic"

            done, not_done = concurrent.futures.wait(
                futures.keys(),
                timeout=CYCLE_FETCH_BUDGET_SECONDS,
            )

            for fut in done:
                src_name = futures[fut]
                try:
                    fetched_batches.append(fut.result())
                except Exception as exc:
                    fetched_batches.append((src_name, [], f"Worker exception: {exc}"))

            for fut in not_done:
                src_name = futures[fut]
                fut.cancel()
                fetched_batches.append((src_name, [], f"Cycle budget timeout (>{CYCLE_FETCH_BUDGET_SECONDS}s)"))
        finally:
            pool.shutdown(wait=False, cancel_futures=True)

        # Mutate circuit breakers & article_cache ONLY on main thread (EC-16)
        feeds_ok = 0
        new_count = 0
        for src_name, raw_articles, err in fetched_batches:
            if err is None:
                feeds_ok += 1
                self._record_source_success(src_name, len(raw_articles), now_iso, now_epoch=time.time())
                for raw in raw_articles:
                    item_key = canonicalize_url(str(raw.get("link") or "")) or str(raw.get("title") or "")
                    if not item_key:
                        continue
                    if item_key not in self.article_cache:
                        evaluated = self.analyze_article(raw)
                        self.article_cache[item_key] = evaluated
                        new_count += 1
                    else:
                        cached = self.article_cache[item_key]
                        if cached.get("timestamp_inferred") and not raw.get("timestamp_inferred"):
                            cached["published_at"] = raw["published_at"]
                            cached["published_wib"] = raw["published_wib"]
                            cached["published"] = raw["published_at"]
                            cached["published_raw"] = raw.get("published_raw", "")
                            cached["timestamp_inferred"] = False
            else:
                self._record_source_failure(src_name, err, time.time())
                is_429, _ = _parse_rate_limit_error(err)
                if not is_429:
                    logger.warning("Feed %s failed: %s", src_name, err)

        if fetched_batches:
            self._last_cycle_feeds_ok = feeds_ok
        elapsed = time.monotonic() - cycle_start
        logger.info(
            "NL-V2 scan complete in %.2fs. Feeds OK: %d/%d | New: %d | Cached: %d",
            elapsed,
            feeds_ok,
            len(fetched_batches),
            new_count,
            len(self.article_cache),
        )

        state = self.aggregate_sentiment()
        self.save_state(state)
        return state

    def run_forever(self, interval_seconds: int = DEFAULT_INTERVAL_SECONDS) -> None:
        """Main daemon loop (default 30s interval << V34 180s staleness TTL)."""
        logger.info("Starting NewsSentimentDaemon V2 loop (interval: %ds)...", interval_seconds)
        while True:
            try:
                self.run_cycle()
            except Exception as exc:
                logger.error("Unexpected error in daemon cycle: %s", exc, exc_info=True)
            time.sleep(interval_seconds)


if __name__ == "__main__":
    daemon = NewsSentimentDaemon()
    if "--once" in sys.argv:
        print("Running single NL-V2 cycle...")
        st = daemon.run_cycle()
        print("\n--- MACRO SENTIMENT ---")
        print(json.dumps(st["macro_sentiment"], indent=2))
        print("\n--- FAST SHOCK ---")
        print(json.dumps(st["fast_shock"], indent=2))
        print("\n--- MACRO CALENDAR ---")
        print(json.dumps(st["macro_calendar"], indent=2))
        print("\n--- CATALYST ADVISORY ---")
        print(json.dumps(st["catalyst_advisory"], indent=2))
        print("\n--- ASSET BREAKDOWN ---")
        for p, d in st["pairs"].items():
            print(
                f"{p:16} | Score: {d['sentiment_score']:+.3f} | {d['sentiment_regime']:16} | "
                f"Blackout: {str(d['blackout_active']):5} | Clusters: {d['headline_count']}"
            )
    else:
        daemon.run_forever(interval_seconds=DEFAULT_INTERVAL_SECONDS)
