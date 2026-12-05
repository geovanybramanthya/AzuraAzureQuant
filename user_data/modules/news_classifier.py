"""
AzuraQuant News Layer V2 (NL-V2) — 2-Stage Hybrid Structured Event Classifier.

Ultra-lightweight (< 15 MiB RAM, < 5 ms/article Stage 1), zero-heavy-ML-dependency
event classifier designed for VPS deployment alongside Freqtrade.

Stage 1 (Deterministic):
  - Strict Core-8 Entity Resolver (zero ordinary-English false positives)
  - Deduplication & Corroboration Fingerprinter (Jaccard >= 0.55)
  - Novelty Classifier (BREAKING | FOLLOWUP | RECAP)
  - Event Taxonomy (EXCHANGE_HALT | HACK_EXPLOIT | MACRO_SHOCK | REGULATORY |
                    ETF_FLOW | GEOPOLITICAL | MARKET_FLOW | OPINION_NOISE)
  - Negation, Denial, & Rebound-Aware Polarity Scorer
  - Severity (0..3) & Pair/Systemic Blackout Resolver

Stage 2 (Optional, Flag-Gated LLM JSON Refiner):
  - Disabled by default unless BOTH NEWS_LLM_API_KEY and NEWS_LLM_ENDPOINT are set
  - Bounded hash cache, daily rate limit (<= 30/day), timeout <= 5.0s
  - Strict JSON schema validation & 100% deterministic fallback to Stage 1
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import re
import threading
import urllib.error
import urllib.request
from collections import OrderedDict
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Set, Tuple, Union

try:
    from vaderSentiment.vaderSentiment import SentimentIntensityAnalyzer
    HAS_VADER = True
except ImportError:  # pragma: no cover - fallback only if vaderSentiment missing
    SentimentIntensityAnalyzer = None  # type: ignore[assignment]
    HAS_VADER = False

logger = logging.getLogger("NewsClassifier")

# ---------------------------------------------------------------------------
# Core-8 Whitelist & Taxonomy Constants
# ---------------------------------------------------------------------------

CORE8_PAIRS: Tuple[str, ...] = (
    "BTC/USDT:USDT",
    "ETH/USDT:USDT",
    "SOL/USDT:USDT",
    "ADA/USDT:USDT",
    "DOGE/USDT:USDT",
    "LINK/USDT:USDT",
    "PAXG/USDT:USDT",
    "HYPE/USDT:USDT",
)

VALID_NOVELTIES: Set[str] = {"BREAKING", "FOLLOWUP", "RECAP"}

VALID_EVENT_TYPES: Set[str] = {
    "EXCHANGE_HALT",
    "HACK_EXPLOIT",
    "MACRO_SHOCK",
    "REGULATORY",
    "ETF_FLOW",
    "GEOPOLITICAL",
    "MARKET_FLOW",
    "OPINION_NOISE",
}

VALID_DIRECTIONS: Set[str] = {"BEARISH", "BULLISH", "NEUTRAL"}

DEFAULT_JACCARD_THRESHOLD: float = 0.55
MAX_LLM_CALLS_PER_DAY: int = 30
MAX_LLM_CACHE_ENTRIES: int = 512
LLM_TIMEOUT_SECONDS: float = 4.5

# ---------------------------------------------------------------------------
# 1. Strict Core-8 Entity Patterns & Anti-Collision Guards
# ---------------------------------------------------------------------------

_CRYPTO_CONTEXT_RE = re.compile(
    r"\b(?:"
    r"crypto|cryptocurrency|token|coin|altcoin|memecoin|blockchain|defi|nft|dex|"
    r"staking|validator|wallet|exchange|binance|bybit|coinbase|okx|kraken|"
    r"usdt|usdc|perp|perpetual|futures|whale|etf|spot|airdrop|tvl|on-?chain|"
    r"liquidation|liquidations|short|long|bullish|bearish|rally|surge|plunge|"
    r"crash|rebound|hack|exploit|protocol|network|layer-?1|l1|btc|eth|bitcoin|"
    r"ethereum|price|market|trading|volume|inflow|outflow|delist|listing|"
    r"sec|cftc|ecosystem|mainnet|upgrade|gas|fees"
    r")\b",
    re.IGNORECASE,
)

# Unconditional per-pair patterns (case-insensitive)
_PAIR_UNCONDITIONAL_RE: Dict[str, re.Pattern[str]] = {
    "BTC/USDT:USDT": re.compile(
        r"(?:(?:^|(?<!\w))\$btc\b|\bbtc\s*/\s*usdt\b|\bbtc\b|\bbitcoin\b|\bsatoshi\b)",
        re.IGNORECASE,
    ),
    "ETH/USDT:USDT": re.compile(
        r"(?:(?:^|(?<!\w))\$eth\b|\beth\s*/\s*usdt\b|\beth\b|\bethereum\b|\bether\b|\bvitalik\b)",
        re.IGNORECASE,
    ),
    "SOL/USDT:USDT": re.compile(
        r"(?:(?:^|(?<!\w))\$sol\b|\bsol\s*/\s*usdt\b|\bsolana\b)",
        re.IGNORECASE,
    ),
    "ADA/USDT:USDT": re.compile(
        r"(?:(?:^|(?<!\w))\$ada\b|\bada\s*/\s*usdt\b|\bcardano\b|\bhoskinson\b)",
        re.IGNORECASE,
    ),
    "DOGE/USDT:USDT": re.compile(
        r"(?:(?:^|(?<!\w))\$doge\b|\bdoge\s*/\s*usdt\b|\bdogecoin\b)",
        re.IGNORECASE,
    ),
    "LINK/USDT:USDT": re.compile(
        r"(?:(?:^|(?<!\w))\$link\b|\blink\s*/\s*usdt\b|\bchainlink\b)",
        re.IGNORECASE,
    ),
    "PAXG/USDT:USDT": re.compile(
        r"(?:(?:^|(?<!\w))\$paxg\b|\bpaxg\s*/\s*usdt\b|\bpaxg\b|\bpax\s+gold\b|\bpaxos\s+gold\b|\btokenized\s+gold\b|\bgold[-\s]backed\s+token\b)",
        re.IGNORECASE,
    ),
    "HYPE/USDT:USDT": re.compile(
        r"(?:(?:^|(?<!\w))\$hype\b|\bhype\s*/\s*usdt\b|\bhyperliquid\b)",
        re.IGNORECASE,
    ),
}

# Case-sensitive uppercase ticker fallbacks with collision guards
_SOL_UPPER_RE = re.compile(r"(?<!del\s)(?<!Del\s)(?<!DEL\s)\bSOL\b")
_SOL_EXCLUDE_RE = re.compile(r"\bcosta\s+del\s+sol\b", re.IGNORECASE)

_ADA_UPPER_RE = re.compile(r"\bADA\b")
_ADA_EXCLUDE_RE = re.compile(
    r"\b(?:"
    r"americans?\s+with\s+disabilities|"
    r"ada\s+complianc\w*|"
    r"ada\s+compliant|"
    r"ada\s+accessib\w*|"
    r"ada\s+standards?|"
    r"ada\s+title\s+[ivx\d]+|"
    r"american\s+dental\s+association|"
    r"american\s+diabetes\s+association|"
    r"assistant\s+district\s+attorney|"
    r"disability\s+act|"
    r"wheelchair\s+access"
    r")\b",
    re.IGNORECASE,
)

_DOGE_BARE_RE = re.compile(r"\bdoge\b", re.IGNORECASE)
_DOGE_GOV_EXCLUDE_RE = re.compile(
    r"\b(?:"
    r"department\s+of\s+government\s+efficiency|"
    r"government\s+efficiency|"
    r"d\.o\.g\.e\.?|"
    r"federal\s+(?:budget|judge|court|agency|agencies|workers?|employees?|data|payroll|grant|spending|funding|contract)|"
    r"doge\s+(?:agency|access|staffers?|team|cuts?|audit|probes?|office|officials?|workers?|lawsuit)|"
    r"usaid|treasury\s+data|social\s+security|white\s+house|pentagon|irs\s+data|elon\s+musk'?s\s+doge"
    r")\b",
    re.IGNORECASE,
)

_ETH_IDIOM_EXCLUDE_RE = re.compile(r"\binto\s+the\s+ether\b", re.IGNORECASE)
_ETH_EXPLICIT_RE = re.compile(
    r"(?:(?:^|(?<!\w))\$eth\b|\beth\s*/\s*usdt\b|\beth\b|\bethereum\b|\bvitalik\b)",
    re.IGNORECASE,
)
_PAXG_XAUT_EXCLUDE_RE = re.compile(r"\b(?:tether\s+gold|xaut)\b", re.IGNORECASE)
_PAXG_EXPLICIT_RE = re.compile(
    r"(?:(?:^|(?<!\w))\$paxg\b|\bpaxg\s*/\s*usdt\b|\bpaxg\b|\bpax\s+gold\b|\bpaxos\s+gold\b)",
    re.IGNORECASE,
)

# ---------------------------------------------------------------------------
# 1b. Market-Domain Relevance Guard (NL-V3)
# ---------------------------------------------------------------------------

GENERAL_MACRO_FEEDS: Set[str] = {
    "cnbc",
    "cnbc markets",
    "yahoo finance",
    "yahoo finance macro",
    "reuters",
    "bloomberg",
    "wsj",
    "wall street journal",
    "ap news",
    "bbc",
    "cnbc.com",
    "finance.yahoo.com",
}

_MARKET_DOMAIN_RE = re.compile(
    r"\b(?:"
    # Crypto, digital assets, exchanges, Core-8 (unambiguous names; tickers handled by extract_pairs)
    r"bitcoin|btc|ethereum|eth|solana|cardano|dogecoin|"
    r"chainlink|paxg|pax\s+gold|paxos\s+gold|hyperliquid|"
    r"crypto|cryptocurrency|cryptocurrencies|digital\s+assets?|altcoin|altcoins|"
    r"memecoin|memecoins|stablecoin|stablecoins|usdt|usdc|tether|blockchain|"
    r"defi|web3|nft|dex|cex|token|tokens|coin|coins|on-?chain|wallet|wallets|"
    r"validator|validators|staking|mining|miner|miners|halving|airdrop|tvl|"
    r"binance|bybit|coinbase|okx|kraken|ftx|mt\.?\s*gox|bitfinex|kucoin|deribit|"
    r"grayscale|blackrock|fidelity|microstrategy|arkb|ibit|fbtc|gbtc|bitb|etf|etfs|"
    # Central banks & macroeconomic indicators
    r"fed|fomc|powell|federal\s+reserve|ecb|boj|bank\s+of\s+japan|boe|bank\s+of\s+england|"
    r"pboc|central\s+banks?|cpi|ppi|pce|nfp|nonfarm\s+payrolls?|payrolls?|jobs\s+report|"
    r"retail\s+sales|pmi|ism|credit\s+rating|downgrades?|economy|economic|"
    r"inflation|deflation|stagflation|disinflation|recession|gdp|unemployment|"
    r"labor\s+market|wage\s+growth|consumer\s+spending|"
    r"jobless|interest\s+rates?|rate\s+hike|rate\s+cut|treasur(?:y|ies)|"
    r"treasury\s+yields?|bond\s+yields?|treasury\s+bonds?|sovereign\s+bonds?|"
    r"sovereign\s+debt|debt\s+ceiling|quantitative\s+(?:easing|tightening)|"
    r"liquidity|carry\s+trade|dollar|usd|dxy|yen|forex|currency|currencies|"
    r"monetary\s+policy|fiscal|macro|macroeconomic|"
    # Financial markets, equities, commodities, banking
    r"market|markets|stock|stocks|equit(?:y|ies)|s&p\s*500|nasdaq|dow\s+jones|"
    r"wall\s+street|futures|options|derivatives|perpetual|perp|trading|trader|traders|"
    r"investor|investors|institutional|hedge\s+fund|asset\s+manager|"
    r"banking|banking\s+crisis|bank\s+run|bank\s+failure|bank\s+collapse|credit\s+crunch|"
    r"insolvenc\w*|insolvent|bankrupt\w*|chapter\s+11|bailout|fdic|"
    r"gold\s+price|spot\s+gold|gold\s+futures|bullion|silver|crude|oil|brent|wti|opec|commodit(?:y|ies)|"
    r"earnings|ipo|valuation|short\s+squeeze|liquidation|liquidations|"
    r"sell-?off|selloff|flash\s+crash|bull\s+market|bear\s+market|volatility|vix|"
    r"risk-?off|risk-?on|inflow|inflows|outflow|outflows|redemptions?|delist\w*|"
    r"exchange|exchanges|withdrawals?|deposits?|proof\s+of\s+reserves|"
    # Financial & crypto regulators
    r"sec|cftc|finra|fincen|mica|fsa|securities|wells\s+notice|aml|kyc|"
    r"money\s+laundering|customer\s+funds|investor\s+protection|stablecoin\s+bill|"
    # Geopolitical-market shocks
    r"tariff|tariffs|trade\s+war|sanctions?|embargo|strait\s+of\s+hormuz|"
    r"airstrike|airstrikes|missile\s+strike|military\s+strike|invasion|nuclear|"
    r"war\s+escalat\w*|middle\s+east\s+conflict|geopolitical"
    r")\b",
    re.IGNORECASE,
)

_NON_FINANCIAL_NOISE_RE = re.compile(
    r"\b(?:"
    # Sports & recreation
    r"golf\s+courses?|golf\s+tournament|pga\s+tour|nba|nfl|mlb|nhl|fifa|uefa|"
    r"premier\s+league|champions\s+league|world\s+cup|olympics?|tennis|wimbledon|"
    r"formula\s+1|f1\s+race|marathon|boxing|ufc|baseball|basketball|"
    r"football\s+(?:coach|team|game|match|player)|soccer|"
    # Entertainment, celebrity, lifestyle, travel, food
    r"movie|movies|box\s+office|hollywood|oscars?|grammys?|emmys?|"
    r"netflix\s+(?:series|show|movie)|celebrity|red\s+carpet|pop\s+star|"
    r"concert\s+tour|album\s+release|video\s+game|esports|restaurant|michelin|"
    r"recipe|fashion\s+week|luxury\s+handbag|theme\s+park|cruise\s+ship|"
    r"hotel\s+bookings?|summer\s+bookings?|tourism|wedding|divorce|horoscope|"
    r"dating\s+app|pet\s+food|sleep\s+quality"
    r")\b",
    re.IGNORECASE,
)


def _is_general_macro_source(source: str) -> bool:
    src = (source or "").strip().lower()
    if not src:
        return False
    if src in GENERAL_MACRO_FEEDS:
        return True
    return "cnbc" in src or "yahoo finance" in src


def is_market_domain_relevant(
    title: str,
    summary: str = "",
    source: str = "",
    pairs: Optional[List[str]] = None,
) -> bool:
    """
    NL-V3 Market-Domain Relevance Guard.

    - General macro feeds (e.g. CNBC Markets, Yahoo Finance Macro) MUST contain
      at least one financial/macro/central-bank/market/crypto/exchange/geopolitical-market
      term (or resolve to a Core-8 pair); otherwise non-financial articles are filtered out.
    - Unlabelled headlines with clear non-financial lifestyle/sports/entertainment signals
      and zero market-domain terms are also filtered out.
    - Real financial/macro/crypto headlines pass 100% untouched.
    """
    combined = f"{title} {summary}".strip()
    if not combined:
        return False

    resolved_pairs = pairs if pairs is not None else extract_pairs(title, summary)
    if resolved_pairs:
        return True

    if _MARKET_DOMAIN_RE.search(combined):
        return True

    if _is_general_macro_source(source):
        return False

    if _NON_FINANCIAL_NOISE_RE.search(combined):
        return False

    return True


# ---------------------------------------------------------------------------
# 2. Deduplication & Corroboration Fingerprinter Patterns
# ---------------------------------------------------------------------------

_PREFIX_STRIP_RE = re.compile(
    r"^\s*(?:\[?(?:breaking|just\s+in|update|exclusive|alert|urgent|developing|watch|opinion|analysis|report)\]?\s*[:\-–—|]+\s*)+",
    re.IGNORECASE,
)
_SUFFIX_SOURCE_RE = re.compile(
    r"\s*[\-–—|]\s*(?:coindesk|cointelegraph|decrypt|blockworks|beincrypto|reuters|bloomberg|cnbc|wsj|the\s+block|dl\s+news|cryptoslate|u\.today|bitcoinist|newsbtc|yahoo\s+finance)\s*$",
    re.IGNORECASE,
)
_NON_ALNUM_RE = re.compile(r"[^a-z0-9\s]+")

_STOPWORDS: Set[str] = {
    "a", "an", "the", "is", "are", "was", "were", "be", "been", "being",
    "to", "of", "in", "on", "at", "for", "with", "by", "from", "as", "into",
    "about", "over", "after", "before", "between", "out", "up", "down", "off",
    "and", "or", "but", "if", "then", "than", "that", "this", "these", "those",
    "it", "its", "his", "her", "their", "our", "your", "my", "we", "they",
    "he", "she", "will", "would", "could", "should", "may", "might", "can",
    "has", "have", "had", "do", "does", "did", "not", "no", "so", "just",
    "now", "says", "said", "amid", "via", "per", "vs", "more", "new", "all",
    "what", "when", "where", "who", "how", "why",
}

# ---------------------------------------------------------------------------
# 3. Novelty Classifier Patterns (RECAP / FOLLOWUP / BREAKING)
# ---------------------------------------------------------------------------

_OFFICIAL_ENTITY_RE = re.compile(
    r"\b(?:fed|fomc|powell|federal\s+reserve|sec|cftc|doj|treasury|ecb|boj|bank\s+of\s+japan|white\s+house|imf|bis|finra|fincen)\b",
    re.IGNORECASE,
)

_RECAP_TITLE_PATTERNS: Tuple[re.Pattern[str], ...] = (
    re.compile(r"\bhere(?:'s|\s+is)\s+why\b", re.IGNORECASE),
    re.compile(r"\bthis\s+is\s+why\b", re.IGNORECASE),
    re.compile(
        r"\bwhy\s+(?:did\s+)?[\w\s\-$]{1,45}\b(?:crash|crashed|drop|dropped|plunge|plunged|dump|dumped|fall|fell|tank|tanked|rally|rallied|surge|surged|pump|pumped|is\s+down|is\s+up|are\s+down|are\s+up)\b",
        re.IGNORECASE,
    ),
    re.compile(
        r"\b(?:analyst|analysts|trader|traders|strategist|expert|pundit|influencer|veteran\s+trader|crypto\s+analyst|top\s+analyst)s?\s+(?:warns?|predicts?|says?|believes?|thinks?|expects?|forecasts?|claims?|sees?)\b",
        re.IGNORECASE,
    ),
    re.compile(r"\bprice\s+(?:prediction|forecast|outlook|analysis|target)\b", re.IGNORECASE),
    re.compile(r"\b(?:technical|chart)\s+analysis\b", re.IGNORECASE),
    re.compile(r"\b(?:daily|weekly|monthly|market)\s+(?:recap|wrap|roundup|digest|briefing)\b", re.IGNORECASE),
    re.compile(r"\b(?:week|month|year)\s+in\s+review\b", re.IGNORECASE),
    re.compile(r"\bwhat\s+happened\b", re.IGNORECASE),
    re.compile(r"\beverything\s+you\s+need\s+to\s+know\b", re.IGNORECASE),
    re.compile(r"\btop\s+(?:3|5|7|10|15|20)\b", re.IGNORECASE),
    re.compile(r"\b\d+\s+(?:reasons|coins|tokens|altcoins|things|ways|signs)\b", re.IGNORECASE),
    re.compile(r"(?:^|\b)(?:opinion|op-?ed|editorial|commentary|column|podcast|sponsored|advertorial|press\s+release|explainer|deep\s+dive)\s*[:|\-–—]?", re.IGNORECASE),
    re.compile(r"\b(?:is\s+it\s+time\s+to\s+buy|should\s+you\s+buy|will\s+[\w\s]{1,20}\s+(?:crash|hit|reach)|can\s+[\w\s]{1,20}\s+(?:reach|hit|survive))\b", re.IGNORECASE),
)

_SPECULATIVE_MODAL_TITLE_RE = re.compile(
    r"\b(?:could|might|may)\s+(?:soon\s+)?(?:crash|plunge|drop|dump|tank|collapse|fall|hit|reach|soar|skyrocket|surge|wipe\s+out|go\s+to\s+zero)\b",
    re.IGNORECASE,
)

_FOLLOWUP_PATTERNS: Tuple[re.Pattern[str], ...] = (
    re.compile(r"\b(?:days?|weeks?|months?|years?)\s+(?:after|later|since|following)\b", re.IGNORECASE),
    re.compile(
        r"\bafter\s+(?:[a-z]+|\d+)\s+(?:days?|weeks?|months?|years?)\s+of\s+(?:silence|dormancy|inactivity)\b",
        re.IGNORECASE,
    ),
    re.compile(
        r"\b(?:hack|hacker|exploiter|drainer|stolen)\s+wallets?\s+(?:move|moves|moved|transfer|transfers|transferred|awaken|awakens|shift|shifts)\b",
        re.IGNORECASE,
    ),
    re.compile(r"\bdormant\b.{0,30}\b(?:hack|hacker|exploiter|stolen)\b", re.IGNORECASE),
    re.compile(r"\b(?:mt\.?\s*gox|ftx\s+estate|celsius\s+estate|blockfi\s+estate)\b", re.IGNORECASE),
    re.compile(r"\b(?:201\d|202[0-4])\s+(?:hack|exploit|attack|collapse|breach)\b", re.IGNORECASE),
    re.compile(
        r"\b(?:recovers?|recovered|returns?|returned|reclaims?|reclaimed)\s+(?:[\$\d\.,]+\s*(?:million|billion|m|b|k)?\s*(?:in\s+)?)?(?:stolen|hacked|exploited)\b",
        re.IGNORECASE,
    ),
    re.compile(r"\baftermath\b", re.IGNORECASE),
    re.compile(r"^\s*update\s*:", re.IGNORECASE),
    re.compile(r"\brecovers?\s+from\s+(?:last\s+week|last\s+month|yesterday|recent)\b", re.IGNORECASE),
    re.compile(r"\bpast\s+(?:hack|exploit|attack|crash|collapse)\b", re.IGNORECASE),
    re.compile(r"\bhistorical\s+(?:hack|exploit|attack|crash|collapse)\b", re.IGNORECASE),
    re.compile(r"\b(?:one|two|three|six|\d+)[-\s]+(?:year|month|week)s?\s+(?:anniversary|on\s+from)\b", re.IGNORECASE),
    re.compile(r"\b(?:probe|investigation|trial|manhunt)\s+continues\b", re.IGNORECASE),
    re.compile(r"\bfollow[-\s]?up\b", re.IGNORECASE),
)

# ---------------------------------------------------------------------------
# 4. Event Taxonomy & False-Positive / Denial / Rebound Guards
# ---------------------------------------------------------------------------

FALSE_POSITIVE_PATTERNS: Tuple[re.Pattern[str], ...] = (
    re.compile(r"\bhack\s+vc\b", re.IGNORECASE),
    re.compile(r"\bhackathons?\b", re.IGNORECASE),
    re.compile(r"\bwhite[-\s]?hat\b", re.IGNORECASE),
    re.compile(r"\banti[-\s]?fraud\b", re.IGNORECASE),
    re.compile(r"\bbug\s+bount(?:y|ies)\b", re.IGNORECASE),
    re.compile(r"\bsecurity\s+audit\b", re.IGNORECASE),
    re.compile(r"\b(?:rate|hiring|budget|spending|wage|price)\s+freeze\b", re.IGNORECASE),
    re.compile(r"\b(?:critics?|senators?|lawmakers?|analysts?|pundits?)\s+attacked\b", re.IGNORECASE),
    re.compile(
        r"\b(?:months?|weeks?|years?|days?)\s+after\s+(?:the\s+)?[\$\w\s]{0,30}?(?:hack|exploit|attack|collapse)\b",
        re.IGNORECASE,
    ),
    re.compile(
        r"\b(?:hack|hacker|exploiter|drainer|stolen)\s+wallets?\s+(?:move|moves|moved|transfer|transfers|transferred|awaken|awakens|shift|shifts)\b",
        re.IGNORECASE,
    ),
    re.compile(
        r"\b(?:recovers?|recovered|returns?|returned|reclaims?|reclaimed)\s+(?:[\$\d\.,]+\s*(?:million|billion|m|b|k)?\s*(?:in\s+)?)?(?:stolen|hacked|exploited)\b",
        re.IGNORECASE,
    ),
    re.compile(r"\bpast\s+(?:hack|exploit|attack)\b", re.IGNORECASE),
    re.compile(r"\bhistorical\s+(?:hack|exploit|attack)\b", re.IGNORECASE),
)

# Denial / Dismissal / Resolution patterns (must NOT trigger bearish crisis or blackout)
_DENIAL_PATTERNS: Tuple[re.Pattern[str], ...] = (
    re.compile(
        r"\b(?:denies?|denied|refutes?|refuted|debunks?|debunked|rejects?|rejected)\b.{0,45}\b(?:hack|hacked|exploit|breach|insolvenc\w*|insolvent|bankrupt\w*|freeze|frozen|halt|rumor|rumors|fud|fraud|scam|allegation|claims?)\b",
        re.IGNORECASE,
    ),
    re.compile(
        r"\b(?:no\s+evidence\s+of|false\s+rumors?\s+of|unfounded\s+rumors?\s+of|not\s+hacked|was\s+not\s+hacked|were\s+not\s+hacked|funds\s+are\s+safe|safu)\b",
        re.IGNORECASE,
    ),
    re.compile(
        r"\b(?:is|are|was|were|has|have)\s+not\s+(?:halting|halted|freezing|frozen|suspending|suspended|pausing|paused|insolvent|bankrupt|hacked|exploited|shutting\s+down)\b",
        re.IGNORECASE,
    ),
    re.compile(
        r"\bnot\s+(?:halting|freezing|suspending|pausing)\s+(?:withdrawals?|trading|deposits?|accounts?|operations?)\b",
        re.IGNORECASE,
    ),
    re.compile(
        r"^\s*no,\s+.{0,80}\bnot\b",
        re.IGNORECASE,
    ),
    re.compile(
        r"\bdespite\s+(?:viral\s+|false\s+|unfounded\s+)?rumors?\b",
        re.IGNORECASE,
    ),
)

_DISMISSAL_PATTERNS: Tuple[re.Pattern[str], ...] = (
    re.compile(
        r"\b(?:sec|cftc|doj|court|judge|regulator|prosecutor|jury)s?\b.{0,45}\b(?:drops?|dropped|dismisses?|dismissed|ends?|ended|closes?|closed|withdraws?|withdrew|clears?|cleared|acquits?|acquitted)\b.{0,45}\b(?:lawsuit|case|probe|investigation|charges?|enforcement|action|fraud|suit|claims?)\b",
        re.IGNORECASE,
    ),
    re.compile(
        r"\b(?:lawsuit|charges?|case|investigation|probe)\b.{0,30}\b(?:dropped|dismissed|closed|ended|thrown\s+out|settled)\b",
        re.IGNORECASE,
    ),
    re.compile(
        r"\b(?:resumes?|resumed|restores?|restored|reopens?|reopened)\b.{0,35}\b(?:withdrawals?|trading|deposits?|operations?|services?)\b",
        re.IGNORECASE,
    ),
    re.compile(
        r"\b(?:lifts?|lifted|removes?|removed|overturns?|overturned|repeals?|repealed|reverses?|reversed)\b.{0,35}\b(?:ban|bans|restriction|restrictions|freeze|suspension|sanctions?|embargo)\b",
        re.IGNORECASE,
    ),
)

# Rebound / Recovery patterns (must score POSITIVE >= +0.15, NEVER negative)
_NEGATED_REBOUND_RE = re.compile(
    r"\b(?:fails?\s+to|failed\s+to|unable\s+to|no|without|struggles?\s+to|stalls?)\s+(?:rebound|recover|bounce|rally)\b",
    re.IGNORECASE,
)

_REBOUND_PATTERNS: Tuple[re.Pattern[str], ...] = (
    re.compile(
        r"\b(?:rebounds?|rebounded|rebounding|recovers?|recovered|recovering|bounces?\s+back|bounced\s+back|claws?\s+back|stages?\s+(?:a\s+)?(?:(?:sharp|strong|rapid|v-shaped)\s+)?(?:rebound|recovery|comeback)|rallies\s+back|surges?\s+back)\b",
        re.IGNORECASE,
    ),
    re.compile(
        r"\b(?:reclaims?|snaps?\s+back|erases?\s+(?:losses|drop|plunge|crash)|(?:pare|pares|pared|paring|trim|trims|trimmed)\s+(?:early\s+|steep\s+|heavy\s+)?losses)\b",
        re.IGNORECASE,
    ),
    re.compile(
        r"\b(?:recovery|rally|rallies|rallied|bounce|bounces)\b.{0,45}\bafter\b.{0,40}\b(?:crash|plunge|drop|sell-?off|rout|liquidation|panic)\b",
        re.IGNORECASE,
    ),
)

_STRONG_REBOUND_BOOST_RE = re.compile(
    r"\b(?:sharply|strongly|rapidly|v-shaped|[5-9]\d?%|\d{2,}%)\b",
    re.IGNORECASE,
)

# Event taxonomy matchers
_MAJOR_EXCHANGE_RE = re.compile(
    r"\b(?:bybit|binance|coinbase|okx|kraken|tether|usdt|(?:major\s+|top\s+)?crypto\s+exchange|major\s+exchange)\b",
    re.IGNORECASE,
)
_EXCHANGE_HALT_ACTION_RE = re.compile(
    r"\b(?:halts?|halted|halting|suspends?|suspended|suspending|suspension|freezes?|frozen|freezing|insolvent|insolvency|bankrupt|bankruptcy|withdrawals?\s+(?:halted|suspended|paused|frozen|disabled)|depegs?|depegged|de-?pegs?|de-?pegged)\b",
    re.IGNORECASE,
)

_HACK_EXPLOIT_RE = re.compile(
    r"\b(?:hacked|hack|exploit|exploited|exploiter|rug\s*pull|rugpull|drained|drains|stolen|security\s+breach|bridge\s+attack|flash\s+loan\s+attack|private\s+key\s+compromised|compromised\s+wallet|million\s+stolen)\b",
    re.IGNORECASE,
)

_ETF_FLOW_RE = re.compile(
    r"\b(?:etf|etfs|ibit|fbtc|gbtc|arkb|bitb|spot\s+(?:bitcoin|btc|ether|ethereum|eth|solana|sol)\s+etf)\b",
    re.IGNORECASE,
)

_GEOPOLITICAL_RE = re.compile(
    r"\b(?:airstrike|airstrikes|missile|missiles|invasion|invades|military\s+strike|war\s+escalat\w*|escalates?\s+conflict|nuclear|tariffs?|trade\s+war|embargo|sanctions?|strait\s+of\s+hormuz|ceasefire|geopolitical)\b",
    re.IGNORECASE,
)

_MACRO_SHOCK_RE = re.compile(
    r"\b(?:fed|fomc|powell|federal\s+reserve|cpi|nfp|nonfarm\s+payrolls?|pce|inflation|rate\s+hike|rate\s+cut|interest\s+rates?|emergency\s+hike|emergency\s+cut|recession|stagflation|treasury\s+yields?|bond\s+yields?|ecb|boj|bank\s+of\s+japan|carry\s+trade|banking\s+crisis|bank\s+failure|bank\s+collapse|liquidity\s+crisis|debt\s+ceiling|government\s+shutdown|gdp)\b",
    re.IGNORECASE,
)

_REGULATORY_RE = re.compile(
    r"\b(?:sec|cftc|doj|fincen|mica|fsa|regulator|regulators|regulatory|lawsuit|sues|sued|suing|subpoena|wells\s+notice|enforcement\s+action|crackdown|indicted|indictment|arrested|guilty|fraud\s+charges?|crypto\s+ban|bans?\s+crypto|banned|legislation|crypto\s+bill|stablecoin\s+bill|court\s+ruling|judge\s+rules?)\b",
    re.IGNORECASE,
)

# Acute bearish shock detectors (used for severity & polarity floor)
_ACUTE_MACRO_BEAR_RE = re.compile(
    r"\b(?:"
    r"emergency\s+rate\s+hike|"
    r"surprise\s+rate\s+hike|"
    r"surprises?\s+(?:markets?\s+)?with\s+(?:an?\s+)?(?:emergency\s+)?(?:\d+\s*bps?\s+)?rate\s+hike|"
    r"(?:hotter|higher)[-\s]+than[-\s]+expected\s+(?:cpi|inflation|pce)|"
    r"(?:cpi|inflation|pce)\b.{0,30}\b(?:hotter|higher)[-\s]+than[-\s]+expected|"
    r"inflation\s+(?:surges|spikes|jumps|accelerates)|"
    r"sweeping\s+\d*%?\s*tariffs?|"
    r"100%\s+tariffs?|"
    r"massive\s+tariffs?|"
    r"bank\s+collapse|"
    r"banking\s+crisis|"
    r"carry\s+trade\s+unwind|"
    r"recession\s+fears?\s+trigger"
    r")\b",
    re.IGNORECASE,
)

_ACUTE_GEO_BEAR_RE = re.compile(
    r"\b(?:airstrikes?|missile\s+strikes?|launches?\s+strikes?|invasion|war\s+escalat\w*|sweeping\s+(?:\d+%\s+)?tariffs?|100%\s+tariffs?|all-out\s+war|sanctions?\s+on\s+crypto)\b",
    re.IGNORECASE,
)

_ACUTE_REG_BEAR_RE = re.compile(
    r"\b(?:sues|sued|indicts?|indicted|arrests?|arrested|bans?\s+(?:crypto|bitcoin|trading|exchanges?)|crackdown|charges?\s+[\w\s]{1,30}\s+with\s+(?:fraud|unregistered|money\s+laundering)|freezes?\s+assets|seizes?\s+assets|wells\s+notice)\b",
    re.IGNORECASE,
)

_ACUTE_MARKET_CRASH_RE = re.compile(
    r"\b(?:flash\s+crash|liquidation\s+cascade|liquidations?\s+(?:hit|top|exceed|surge|wipe|pass)|bloodbath|freefall|wiped\s+out|plunges?\s+(?:\d+(?:\.\d+)?%|sharply)|crashes?\s+(?:\d+(?:\.\d+)?%|below)|tumbles?\s+\d+(?:\.\d+)?%|sinks?\s+\d+(?:\.\d+)?%|billions?\s+(?:wiped|liquidated))\b",
    re.IGNORECASE,
)

# Crisis keywords for sentence-level pair blackouts
CRISIS_KEYWORDS: Tuple[str, ...] = (
    "hack", "hacked", "exploit", "exploited", "rugpull", "rug pull",
    "scam", "fraud", "stolen", "drained", "insolvent", "insolvency",
    "bankrupt", "bankruptcy", "lawsuit", "sued", "suing", "subpoena",
    "delist", "delists", "delisting", "delisted", "ban", "banned", "freeze", "frozen",
    "halt", "halted", "suspend", "suspended", "attacked", "depeg", "depegged",
)

_CRISIS_KW_RE = re.compile(
    r"\b(?:" + "|".join(re.escape(kw) for kw in CRISIS_KEYWORDS) + r")\b",
    re.IGNORECASE,
)

# ---------------------------------------------------------------------------
# 4b. Speculative / Future-Tense / Opinion Attribution Crisis Guard (NL-V3.1)
# ---------------------------------------------------------------------------

_SPEC_CRISIS_ALL_TOKENS = (
    r"stolen|steal|steals|stealing|"
    r"hacked|hack|hacks|hacking|"
    r"exploited|exploit|exploits|exploiting|"
    r"drained|drain|drains|draining|"
    r"delisted|delist|delists|delisting|"
    r"collapsed|collapse|collapses|collapsing|"
    r"banned|ban|bans|banning|"
    r"frozen|freeze|freezes|freezing|"
    r"halted|halt|halts|halting|"
    r"suspended|suspend|suspends|suspending|"
    r"attacked|attack|attacks|attacking|"
    r"compromised|compromise|"
    r"insolvent|insolvency|bankrupt|bankruptcy|"
    r"depegged|depeg|depegs|de-?pegged|de-?peg|"
    r"rug\s*pull|rugpull|rugged|"
    r"sued|sue|sues|lawsuit|wiped\s+out|cracked|crack"
)

# Crisis events that cannot be officially scheduled in advance (unlike e.g. "Binance will delist X Friday")
_SPEC_CRISIS_UNSCHEDULABLE_TOKENS = (
    r"stolen|steal|steals|"
    r"hacked|hack|hacks|"
    r"exploited|exploit|exploits|"
    r"drained|drain|drains|"
    r"collapsed|collapse|collapses|"
    r"attacked|attack|"
    r"compromised|compromise|"
    r"insolvent|insolvency|bankrupt|bankruptcy|"
    r"depegged|depeg|depegs|de-?pegged|de-?peg|"
    r"rug\s*pull|rugpull|rugged|wiped\s+out|cracked|crack"
)

# Optional adverbs that can appear around auxiliaries (e.g. "eventually be completely stolen")
_SPEC_ADV_OPT = (
    r"(?:(?:soon|eventually|likely|probably|potentially|easily|ultimately|"
    r"inevitably|one\s+day|completely|totally|fully|quietly|suddenly|permanently|"
    r"effectively|forcibly|temporarily)\s+){0,2}"
)

# Auxiliaries / infinitives / linking verbs directly governing a crisis verb or noun
_SPEC_LINK_OPT = (
    r"(?:"
    r"(?:(?:be|get|become|go|being|getting)\s+(?:(?:forced|compelled|required|made|pushed|ordered)\s+to\s+)?)|"
    r"(?:(?:have|need)\s+to\s+)|"
    r"(?:(?:face|facing|suffer|trigger|cause|spark|experience|undergo|see)\s+"
    r"(?:(?:an?|the|another|major|massive|severe|critical|catastrophic|quantum|potential|possible|"
    r"bitcoin|btc|ethereum|eth|solana|sol|cardano|ada|crypto|defi|network|protocol|bridge|exchange)\s+){0,3})|"
    r"(?:lose\s+(?:its|their)\s+peg\s+and\s+)"
    r")?"
)

_SPEC_MODAL_CRISIS_RE = re.compile(
    r"\b(?:"
    r"(?:could|might|may|would|should)\s+" + _SPEC_ADV_OPT + _SPEC_LINK_OPT + _SPEC_ADV_OPT + r"|"
    r"(?:risks?|at\s+risk\s+of|in\s+danger\s+of|threatens?\s+to|poised\s+to|likely\s+to|bound\s+to|destined\s+to|going\s+to)\s+"
    + _SPEC_ADV_OPT + _SPEC_LINK_OPT + _SPEC_ADV_OPT
    + r")(?:" + _SPEC_CRISIS_ALL_TOKENS + r")\b",
    re.IGNORECASE,
)

_SPEC_FUTURE_UNSCHEDULABLE_RE = re.compile(
    r"\b(?:will|(?:(?:is|are)\s+)?set\s+to)\s+"
    + _SPEC_ADV_OPT + _SPEC_LINK_OPT + _SPEC_ADV_OPT
    + r"(?:" + _SPEC_CRISIS_UNSCHEDULABLE_TOKENS + r")\b",
    re.IGNORECASE,
)

_SPEC_OPINION_FUTURE_CRISIS_RE = re.compile(
    r"\b(?:"
    r"(?:claims?|claimed|warns?|warned|predicts?|predicted|"
    r"fears?|feared|believes?|believed|thinks?|thought|argues?|argued|"
    r"speculates?|speculated|suggests?|suggested|expects?|expected|"
    r"forecasts?|forecasted|opines?|reckons?|worries?|worried|cautions?|cautioned)\b"
    r".{0,90}?"
    r"\b(?:will|would|could|might|may|going\s+to|bound\s+to|destined\s+to|likely\s+to|set\s+to|risks?\s+being|threatens?\s+to)\s+"
    + _SPEC_ADV_OPT + _SPEC_LINK_OPT + _SPEC_ADV_OPT
    + r"(?:" + _SPEC_CRISIS_ALL_TOKENS + r")\b"
    r"|"
    r"(?:says?|said)\b"
    r".{0,90}?"
    r"\b(?:"
    r"(?:would|could|might|may|going\s+to|bound\s+to|destined\s+to|likely\s+to|risks?\s+being|threatens?\s+to)\s+"
    + _SPEC_ADV_OPT + _SPEC_LINK_OPT + _SPEC_ADV_OPT
    + r"(?:" + _SPEC_CRISIS_ALL_TOKENS + r")\b"
    r"|"
    r"(?:will|set\s+to)\s+"
    + _SPEC_ADV_OPT + _SPEC_LINK_OPT + _SPEC_ADV_OPT
    + r"(?:" + _SPEC_CRISIS_UNSCHEDULABLE_TOKENS + r")\b"
    r")"
    r")",
    re.IGNORECASE,
)

_SPEC_HYPOTHETICAL_NOUN_CRISIS_RE = re.compile(
    r"\b(?:"
    r"(?:potential|possible|hypothetical|future|theoretical|predicted|looming)\s+(?:[\w\-]+\s+){0,2}(?:hack|exploit|theft|breach|delisting|collapse|bankruptcy|insolvency|depeg|ban|halt|freeze)|"
    r"(?:hack|exploit|breach|collapse|delisting|depeg)\s+(?:could|might|may|would|will)\s+(?:happen|occur|hit|strike|drain|wipe|threaten|target|affect)|"
    r"(?:vulnerable|exposed|susceptible|prone)\s+to\s+(?:(?:an?|the|future|potential|possible|quantum|ai|cyber|smart[-\s]?contract|protocol|network|major|massive|critical)\s+){0,3}(?:" + _SPEC_CRISIS_ALL_TOKENS + r"|theft|breach|attacks?)|"
    r"(?:study|report|research|researchers?|paper|audit|analysis)\s+(?:finds?|shows?|warns?|suggests?|reveals?|estimates?)\b.{0,70}?\b(?:vulnerable|exposed|susceptible|at\s+risk)\b.{0,40}?\b(?:" + _SPEC_CRISIS_ALL_TOKENS + r"|theft|breach)|"
    r"what\s+if\b.{0,50}?\b(?:" + _SPEC_CRISIS_ALL_TOKENS + r")"
    r")\b",
    re.IGNORECASE,
)

_SPEC_QUESTION_CRISIS_CLAUSE_RE = re.compile(
    r"(?:^|[.!:;,\-–—]\s*)(?:"
    r"(?:will|would|could|might|may|can|should|is|are)\b|"
    r"(?:how|when|why|what|where)\s+(?:will|would|could|might|may|can|should|if)\b"
    r")[^?!.]{0,140}\?",
    re.IGNORECASE,
)

_CLAUSE_SPLIT_RE = re.compile(
    r"(?<=[.!?])\s+|[:;,]\s+|\s+-\s+|\s*\u2014\s*|\s+\u2013\s+|\u2013\s+|\n+"
)


def _split_clauses(text: str) -> List[str]:
    """Splits text into trimmed non-empty clauses on unified sentence/clause boundaries."""
    t = (text or "").strip()
    if not t:
        return []
    parts = [c.strip() for c in _CLAUSE_SPLIT_RE.split(t) if c.strip()]
    return parts if parts else [t]

# ---------------------------------------------------------------------------
# 5. Calibrated Crypto-Macro VADER Lexicon
# ---------------------------------------------------------------------------

CRYPTO_LEXICON_UPDATES: Dict[str, float] = {
    # Bullish / Positive
    "bullish": 3.2,
    "breakout": 2.5,
    "ath": 3.0,
    "all-time high": 3.2,
    "all-time-high": 3.2,
    "rally": 2.4,
    "rallies": 2.5,
    "rallied": 2.4,
    "surge": 2.5,
    "surges": 2.5,
    "surging": 2.6,
    "soar": 2.6,
    "soars": 2.7,
    "pump": 2.2,
    "skyrockets": 3.0,
    "rebound": 2.6,
    "rebounds": 2.6,
    "rebounded": 2.5,
    "recover": 2.2,
    "recovers": 2.4,
    "recovered": 2.3,
    "recovery": 2.2,
    "bounce": 2.0,
    "bounces": 2.2,
    "reclaims": 2.2,
    "inflow": 2.0,
    "inflows": 2.2,
    "accumulate": 2.0,
    "accumulation": 2.2,
    "approval": 2.8,
    "approved": 2.8,
    "approves": 2.8,
    "adoption": 2.2,
    "partnership": 2.0,
    "upgrade": 1.8,
    "mainnet": 1.5,
    "halving": 1.8,
    "short squeeze": 2.5,
    "outperform": 2.2,
    "resumes": 2.0,
    "restored": 2.0,
    "dismissed": 1.6,
    "cleared": 1.8,
    # Bearish / Negative
    "bearish": -3.2,
    "breakdown": -2.5,
    "dump": -2.5,
    "dumps": -2.5,
    "dumping": -2.6,
    "plunge": -2.8,
    "plunges": -2.8,
    "plunged": -2.8,
    "crash": -3.2,
    "crashes": -3.2,
    "crashed": -3.0,
    "tumbles": -2.6,
    "tanks": -2.8,
    "slumps": -2.4,
    "sinks": -2.4,
    "freefall": -3.4,
    "liquidation": -2.4,
    "liquidations": -2.6,
    "outflow": -2.0,
    "outflows": -2.2,
    "selloff": -2.5,
    "sell-off": -2.5,
    "bloodbath": -3.5,
    "wipeout": -3.2,
    "tariff": -2.2,
    "tariffs": -2.4,
    "airstrike": -3.2,
    "airstrikes": -3.2,
    "missile": -3.0,
    "invasion": -3.4,
    "war": -2.8,
    "sanctions": -2.6,
    "crackdown": -2.8,
    "hawkish": -2.0,
    "recession": -2.8,
    # Critical Crisis
    "hack": -3.8,
    "hacked": -4.0,
    "exploit": -3.8,
    "exploited": -4.0,
    "drained": -3.6,
    "breach": -3.2,
    "rugpull": -4.0,
    "rug pull": -4.0,
    "scam": -3.5,
    "fraud": -3.8,
    "stolen": -3.5,
    "insolvent": -4.0,
    "insolvency": -4.0,
    "bankrupt": -4.0,
    "bankruptcy": -4.0,
    "lawsuit": -2.8,
    "sues": -3.0,
    "sued": -3.0,
    "suing": -2.8,
    "subpoena": -2.8,
    "indicted": -3.2,
    "arrested": -3.0,
    "delist": -3.5,
    "delists": -3.6,
    "delisting": -3.8,
    "delisted": -3.8,
    "ban": -3.0,
    "banned": -3.2,
    "freeze": -3.0,
    "frozen": -3.2,
    "halt": -3.0,
    "halts": -3.0,
    "halted": -3.0,
    "suspend": -2.8,
    "suspends": -3.0,
    "suspended": -3.0,
    "depeg": -3.6,
    "depegs": -3.6,
    "depegged": -3.6,
}


# ---------------------------------------------------------------------------
# Internal Helpers
# ---------------------------------------------------------------------------

def _strip_false_positives(text: str) -> str:
    """Removes known non-crisis false-positive phrases before crisis/sentiment matching."""
    cleaned = text
    for pat in FALSE_POSITIVE_PATTERNS:
        cleaned = pat.sub(" ", cleaned)
    return cleaned


def _is_denial_or_dismissal(text: str) -> bool:
    """Returns True if the headline/text describes a rumor denial, lawsuit dismissal, or resumption."""
    for pat in _DENIAL_PATTERNS:
        if pat.search(text):
            return True
    for pat in _DISMISSAL_PATTERNS:
        if pat.search(text):
            return True
    return False


def _is_rebound(title: str, summary: str = "") -> bool:
    """Returns True if the headline describes an active rebound or recovery."""
    if _NEGATED_REBOUND_RE.search(title):
        return False
    for pat in _REBOUND_PATTERNS:
        if pat.search(title):
            return True
    # Only check summary if title is empty
    if not title.strip() and summary:
        if _NEGATED_REBOUND_RE.search(summary):
            return False
        for pat in _REBOUND_PATTERNS:
            if pat.search(summary):
                return True
    return False


def _is_speculative_crisis_clause(clause: str) -> bool:
    """
    Returns True if a single clause/sentence frames a crisis keyword as a
    hypothetical, future-tense prediction, opinion warning, or rhetorical question
    rather than an actual ongoing or past incident.
    """
    c = (clause or "").strip()
    if not c:
        return False
    if _SPEC_MODAL_CRISIS_RE.search(c):
        return True
    if _SPEC_FUTURE_UNSCHEDULABLE_RE.search(c):
        return True
    if _SPEC_OPINION_FUTURE_CRISIS_RE.search(c):
        return True
    if _SPEC_HYPOTHETICAL_NOUN_CRISIS_RE.search(c):
        return True
    for qm in _SPEC_QUESTION_CRISIS_CLAUSE_RE.finditer(c):
        if _CRISIS_KW_RE.search(qm.group(0)) or _HACK_EXPLOIT_RE.search(qm.group(0)) or _EXCHANGE_HALT_ACTION_RE.search(qm.group(0)):
            return True
    return False


def _has_factual_crisis_clause(title: str) -> bool:
    """Returns True if at least one clause in the title reports a non-speculative crisis incident."""
    t = _strip_false_positives((title or "").strip())
    if not t or _is_denial_or_dismissal(t):
        return False
    clauses = _split_clauses(t)
    for cl in clauses:
        has_crisis = bool(
            _HACK_EXPLOIT_RE.search(cl)
            or (_MAJOR_EXCHANGE_RE.search(cl) and _EXCHANGE_HALT_ACTION_RE.search(cl))
        )
        if has_crisis and not _is_speculative_crisis_clause(cl):
            return True
    return False


def is_speculative_crisis_headline(title: str, summary: str = "") -> bool:
    """
    NL-V3.1 Speculative / Future-Tense / Opinion Attribution Crisis Guard.

    Returns True when crisis triggers in the headline are purely speculative,
    hypothetical, future-tense predictions, opinion warnings, or rhetorical
    questions (with NO factual past/ongoing crisis clause in the headline).
    Actual past/ongoing incidents (e.g. "CEO Says $50M Was Stolen Today",
    "Bybit Was Hacked for $1.5B") return False so 100% crisis recall is preserved.
    """
    t = _strip_false_positives((title or "").strip())
    if not t:
        return False

    clauses = _split_clauses(t)

    has_spec_crisis = False
    has_factual_crisis = False
    for cl in clauses:
        has_crisis_mention = bool(
            _CRISIS_KW_RE.search(cl)
            or _HACK_EXPLOIT_RE.search(cl)
            or _EXCHANGE_HALT_ACTION_RE.search(cl)
        )
        if not has_crisis_mention:
            continue
        if _is_speculative_crisis_clause(cl):
            has_spec_crisis = True
        else:
            has_factual_crisis = True

    if has_factual_crisis:
        return False
    if has_spec_crisis:
        return True

    # Also check full title if attribution verb and future/modal crisis span a colon/comma
    if _SPEC_OPINION_FUTURE_CRISIS_RE.search(t):
        return True
    return False


def _direction_from_score(score: float) -> str:
    if score >= 0.15:
        return "BULLISH"
    if score <= -0.15:
        return "BEARISH"
    return "NEUTRAL"


# ---------------------------------------------------------------------------
# Public Deterministic Functions (Stage 1)
# ---------------------------------------------------------------------------

def extract_pairs(title: str, summary: str = "") -> List[str]:
    """
    Strict Core-8 Entity Resolver with zero ordinary-English false positives.

    Args:
        title: Article headline (or full text if summary omitted).
        summary: Optional article summary/body.

    Returns:
        Deduplicated list of Core-8 perpetual pair symbols in canonical order.
    """
    text = f"{title} {summary}".strip() if summary else (title or "")
    if not text:
        return []

    has_crypto_ctx = bool(_CRYPTO_CONTEXT_RE.search(text))
    matched: List[str] = []

    for pair in CORE8_PAIRS:
        if _PAIR_UNCONDITIONAL_RE[pair].search(text):
            if pair == "ETH/USDT:USDT" and _ETH_IDIOM_EXCLUDE_RE.search(text) and not _ETH_EXPLICIT_RE.search(text):
                continue
            if pair == "PAXG/USDT:USDT" and _PAXG_XAUT_EXCLUDE_RE.search(text) and not _PAXG_EXPLICIT_RE.search(text):
                continue
            matched.append(pair)
            continue

        if pair == "SOL/USDT:USDT":
            if has_crypto_ctx and not _SOL_EXCLUDE_RE.search(text) and _SOL_UPPER_RE.search(text):
                matched.append(pair)
        elif pair == "ADA/USDT:USDT":
            if not _ADA_EXCLUDE_RE.search(text) and _ADA_UPPER_RE.search(text):
                matched.append(pair)
        elif pair == "DOGE/USDT:USDT":
            if _DOGE_BARE_RE.search(text) and not _DOGE_GOV_EXCLUDE_RE.search(text):
                matched.append(pair)

    return matched


def compute_story_fingerprint(title: str) -> str:
    """
    Computes a canonical token fingerprint for story deduplication & corroboration.

    Normalizes lowercase, strips source prefixes/suffixes, punctuation, and
    stopwords, returning sorted unique tokens joined by a single space.
    """
    if not title:
        return ""
    cleaned = _PREFIX_STRIP_RE.sub("", title.strip())
    cleaned = _SUFFIX_SOURCE_RE.sub("", cleaned)
    cleaned = _NON_ALNUM_RE.sub(" ", cleaned.lower())
    tokens = sorted({
        tok for tok in cleaned.split()
        if tok not in _STOPWORDS and (len(tok) >= 2 or tok.isdigit())
    })
    return " ".join(tokens)


def are_similar_stories(
    fp1: str,
    fp2: str,
    threshold: float = DEFAULT_JACCARD_THRESHOLD,
) -> bool:
    """
    Returns True if two story fingerprints (or raw titles) represent the same
    underlying story based on token Jaccard similarity (>= threshold).
    """
    if not fp1 or not fp2:
        return False
    # Idempotent normalization so callers can pass either fingerprints or raw titles
    s1 = set(compute_story_fingerprint(fp1).split())
    s2 = set(compute_story_fingerprint(fp2).split())
    if not s1 or not s2:
        return False
    union = len(s1 | s2)
    if union == 0:
        return False
    return (len(s1 & s2) / union) >= threshold


def classify_novelty(title: str, summary: str = "") -> str:
    """
    Classifies article novelty as 'BREAKING', 'FOLLOWUP', or 'RECAP'.

    - RECAP: post-mortem explainers, analyst opinions, price predictions,
      speculative clickbait, daily/weekly wraps, listicles, sponsored/podcast.
    - FOLLOWUP: delayed aftermath, updates, historical references.
    - BREAKING: fresh primary news / catalysts.
    """
    t = (title or "").strip()
    s = (summary or "").strip()

    # 1. RECAP / Opinion / Clickbait checks (primarily on title)
    #    Preserve breaking recall if a headline reports a factual hack/halt in one clause
    #    followed by analyst commentary (e.g. "Bridge Hacked for $25M; Analysts Warn ...").
    has_factual_crisis = _has_factual_crisis_clause(t)
    for idx, pat in enumerate(_RECAP_TITLE_PATTERNS):
        if idx == 3 and has_factual_crisis:
            continue
        if pat.search(t):
            return "RECAP"

    # Speculative modal clickbait ("could crash", "might drop") unless official institution or factual crisis
    if not has_factual_crisis and _SPECULATIVE_MODAL_TITLE_RE.search(t) and not _OFFICIAL_ENTITY_RE.search(t):
        return "RECAP"

    # Interrogative / conditional speculative questions ("Could Bybit freeze accounts if...?")
    if not has_factual_crisis and t.endswith("?") and re.search(
        r"^\s*(?:could|might|may|would|will|can|should|is\s+it|are\s+we)\b|\b(?:could|might|may|would)\b.{0,80}\bif\b",
        t,
        re.IGNORECASE,
    ):
        return "RECAP"

    # Sponsored/press release/recap tag in summary lead
    if s and re.search(r"^\s*(?:sponsored|press\s+release|opinion|daily\s+recap|weekly\s+wrap)\b", s, re.IGNORECASE):
        return "RECAP"

    # 2. FOLLOWUP checks
    combined = f"{t}. {s}" if s else t
    for pat in _FOLLOWUP_PATTERNS:
        if pat.search(combined):
            return "FOLLOWUP"

    return "BREAKING"


def classify_event_type(
    title: str,
    summary: str = "",
    novelty: Optional[str] = None,
    source: str = "",
) -> str:
    """
    Classifies an article into one of the 8 NL-V2/V3 event taxonomy categories:
    EXCHANGE_HALT, HACK_EXPLOIT, MACRO_SHOCK, REGULATORY, ETF_FLOW,
    GEOPOLITICAL, MARKET_FLOW, OPINION_NOISE.
    """
    t = (title or "").strip()
    s = (summary or "").strip()

    if not is_market_domain_relevant(t, s, source=source):
        return "OPINION_NOISE"

    eff_novelty = novelty if novelty in VALID_NOVELTIES else classify_novelty(t, s)

    if eff_novelty == "RECAP":
        return "OPINION_NOISE"

    raw_text = f"{t}. {s}" if s else t
    clean_title = _strip_false_positives(t)
    clean_text = _strip_false_positives(raw_text)

    is_denial_or_dismiss = _is_denial_or_dismissal(clean_title) or _is_denial_or_dismissal(clean_text)
    is_spec_crisis = is_speculative_crisis_headline(t, s)

    title_clauses = _split_clauses(clean_title)
    text_clauses = _split_clauses(clean_text)

    # 1. EXCHANGE_HALT (major exchange/issuer + halt/suspend/freeze/insolvent/bankrupt)
    if not is_denial_or_dismiss and not is_spec_crisis:
        if _MAJOR_EXCHANGE_RE.search(clean_text) and _EXCHANGE_HALT_ACTION_RE.search(clean_text):
            # Require co-occurrence across non-speculative title clauses or in the same non-speculative clause
            factual_title_joined = " ; ".join(
                cl for cl in title_clauses if not _is_speculative_crisis_clause(cl)
            )
            if _MAJOR_EXCHANGE_RE.search(factual_title_joined) and _EXCHANGE_HALT_ACTION_RE.search(factual_title_joined):
                return "EXCHANGE_HALT"
            for cl in text_clauses:
                if (
                    _MAJOR_EXCHANGE_RE.search(cl)
                    and _EXCHANGE_HALT_ACTION_RE.search(cl)
                    and not _is_speculative_crisis_clause(cl)
                ):
                    return "EXCHANGE_HALT"

    # 2. HACK_EXPLOIT (active security breach / exploit / stolen funds)
    if not is_denial_or_dismiss and not is_spec_crisis and eff_novelty != "FOLLOWUP":
        for cl in title_clauses:
            if _HACK_EXPLOIT_RE.search(cl) and not _is_speculative_crisis_clause(cl):
                return "HACK_EXPLOIT"
        if _HACK_EXPLOIT_RE.search(clean_text) and not _REBOUND_PATTERNS[0].search(clean_title):
            for cl in text_clauses:
                if _HACK_EXPLOIT_RE.search(cl) and not _is_speculative_crisis_clause(cl):
                    return "HACK_EXPLOIT"

    # Speculative / opinion / future-tense crisis warnings are downgraded to OPINION_NOISE
    # so they never trigger critical_crisis / HACK_EXPLOIT / hard long_block.
    if is_spec_crisis:
        return "OPINION_NOISE"

    # 3. ETF_FLOW (check before REGULATORY so "SEC approves spot ETF" maps to ETF_FLOW)
    if _ETF_FLOW_RE.search(clean_title) or (
        _ETF_FLOW_RE.search(clean_text) and not _REGULATORY_RE.search(clean_title)
    ):
        return "ETF_FLOW"

    # 4. GEOPOLITICAL (war, airstrikes, tariffs, sanctions, trade war)
    if _GEOPOLITICAL_RE.search(clean_title):
        return "GEOPOLITICAL"

    # 5. MACRO_SHOCK (Fed, FOMC, CPI, NFP, rate hikes/cuts, recession, banking crisis)
    if _MACRO_SHOCK_RE.search(clean_title):
        return "MACRO_SHOCK"

    # 6. REGULATORY (SEC/CFTC/DOJ lawsuits, rulings, bans, dismissals, legislation)
    if _REGULATORY_RE.search(clean_title):
        return "REGULATORY"

    # Secondary checks on summary if title was generic
    if _GEOPOLITICAL_RE.search(clean_text):
        return "GEOPOLITICAL"
    if _MACRO_SHOCK_RE.search(clean_text):
        return "MACRO_SHOCK"
    if _REGULATORY_RE.search(clean_text):
        return "REGULATORY"

    # 7. Default non-opinion market news
    return "MARKET_FLOW"


# ---------------------------------------------------------------------------
# Classifier Engine (Stage 1 + Optional Stage 2 LLM Refiner)
# ---------------------------------------------------------------------------

class NewsClassifier:
    """
    2-Stage Hybrid Event Classifier.

    Thread-safe, bounded memory, zero network calls unless Stage 2 LLM env vars
    (NEWS_LLM_API_KEY and NEWS_LLM_ENDPOINT) are explicitly configured.
    """

    def __init__(self, llm_cache_path: Optional[str] = None) -> None:
        self._analyzer: Optional[Any] = None
        if HAS_VADER and SentimentIntensityAnalyzer is not None:
            analyzer = SentimentIntensityAnalyzer()
            analyzer.lexicon.update(CRYPTO_LEXICON_UPDATES)
            self._analyzer = analyzer

        self._lock = threading.Lock()
        self._llm_cache: OrderedDict[str, Dict[str, Any]] = OrderedDict()
        self._llm_cache_path = llm_cache_path
        self._llm_calls_date: str = ""
        self._llm_calls_today: int = 0

        if self._llm_cache_path:
            self._load_llm_cache_from_disk()

    def _raw_vader_compound(self, text: str) -> float:
        if not text.strip():
            return 0.0
        if self._analyzer is not None:
            return float(self._analyzer.polarity_scores(text)["compound"])
        # Minimal fallback if vaderSentiment is unavailable
        tokens = re.findall(r"[a-z]+", text.lower())
        total = sum(CRYPTO_LEXICON_UPDATES.get(tok, 0.0) for tok in tokens)
        if total == 0.0:
            return 0.0
        return max(-1.0, min(1.0, total / (abs(total) + 4.0)))

    def score_polarity(
        self,
        title: str,
        summary: str = "",
        *,
        event_type: Optional[str] = None,
        novelty: Optional[str] = None,
    ) -> float:
        """
        Computes negation, denial, and rebound-aware polarity score in [-1.0, +1.0].
        """
        t = (title or "").strip()
        s = (summary or "").strip()
        if not t and not s:
            return 0.0

        clean_t = _strip_false_positives(t)
        clean_s = _strip_false_positives(s)
        clean_full = f"{clean_t}. {clean_s}" if clean_s else clean_t

        t_score = self._raw_vader_compound(clean_t)
        if clean_s:
            s_score = self._raw_vader_compound(clean_s)
            score = 0.72 * t_score + 0.28 * s_score
        else:
            score = t_score

        eff_novelty = novelty if novelty in VALID_NOVELTIES else classify_novelty(t, s)
        eff_event = event_type if event_type in VALID_EVENT_TYPES else classify_event_type(t, s, eff_novelty)

        # Override A: Rebound / Recovery MUST be positive (>= +0.15)
        if _is_rebound(clean_t, clean_s):
            floor = 0.45 if _STRONG_REBOUND_BOOST_RE.search(clean_t) else 0.32
            score = max(score, floor)
            return round(max(-1.0, min(1.0, score)), 4)

        # Override B: Denial / Dismissal / Resumption MUST NOT be bearish crisis
        if _is_denial_or_dismissal(clean_t) or _is_denial_or_dismissal(clean_full):
            is_dismiss = any(p.search(clean_full) for p in _DISMISSAL_PATTERNS)
            if is_dismiss:
                # Regulatory dismissal or withdrawal resumption is relief / bullish
                score = max(score, 0.28)
            else:
                # Rumor denial is neutral-to-mildly-positive, never crisis negative
                score = max(0.05, min(0.35, score if score > 0.05 else 0.08))
            return round(max(-1.0, min(1.0, score)), 4)

        # Override C: Acute Breaking Shocks (only for BREAKING non-opinion events)
        if eff_novelty == "BREAKING" and eff_event != "OPINION_NOISE":
            if eff_event == "EXCHANGE_HALT":
                score = min(score, -0.78)
            elif eff_event == "HACK_EXPLOIT":
                score = min(score, -0.68)
            elif eff_event == "MACRO_SHOCK" and _ACUTE_MACRO_BEAR_RE.search(clean_full):
                score = min(score, -0.58)
            elif eff_event == "GEOPOLITICAL" and _ACUTE_GEO_BEAR_RE.search(clean_full):
                score = min(score, -0.58)
            elif eff_event == "REGULATORY" and _ACUTE_REG_BEAR_RE.search(clean_full):
                score = min(score, -0.55)
            elif re.search(r"\bdelist(?:s|ed|ing)?\b", clean_t, re.IGNORECASE):
                score = min(score, -0.50)
            elif _ACUTE_MARKET_CRASH_RE.search(clean_full):
                score = min(score, -0.58)

        return round(max(-1.0, min(1.0, score)), 4)

    def _compute_severity(
        self,
        event_type: str,
        novelty: str,
        compound_score: float,
        clean_full: str,
        is_denial_or_dismiss: bool,
    ) -> int:
        if event_type == "OPINION_NOISE" or novelty == "RECAP":
            return 0
        if novelty == "FOLLOWUP":
            return 1

        # BREAKING non-opinion events
        if event_type == "EXCHANGE_HALT":
            return 3
        if event_type == "HACK_EXPLOIT":
            return 3 if compound_score <= -0.45 else 2
        if event_type in ("MACRO_SHOCK", "GEOPOLITICAL"):
            if (
                compound_score <= -0.50
                or _ACUTE_MACRO_BEAR_RE.search(clean_full)
                or _ACUTE_GEO_BEAR_RE.search(clean_full)
                or _ACUTE_MARKET_CRASH_RE.search(clean_full)
            ):
                return 3
            if abs(compound_score) >= 0.25:
                return 2
            return 1
        if event_type == "REGULATORY":
            if not is_denial_or_dismiss and (compound_score <= -0.50 or _ACUTE_REG_BEAR_RE.search(clean_full)):
                return 3
            if abs(compound_score) >= 0.25:
                return 2
            return 1
        if event_type == "ETF_FLOW":
            if abs(compound_score) >= 0.25 or re.search(
                r"\b(?:approv\w*|reject\w*|record|billion|surge|plunge|outflow|inflow)\b",
                clean_full,
                re.IGNORECASE,
            ):
                return 2
            return 1
        # MARKET_FLOW
        if is_denial_or_dismiss and not any(p.search(clean_full) for p in _DISMISSAL_PATTERNS):
            return 1
        if _ACUTE_MARKET_CRASH_RE.search(clean_full) and compound_score <= -0.50:
            return 3
        if abs(compound_score) >= 0.30:
            return 2
        return 1

    def _resolve_blackouts(
        self,
        title: str,
        summary: str,
        pairs: List[str],
        compound_score: float,
        event_type: str,
        novelty: str,
        is_denial_or_dismiss: bool,
    ) -> Tuple[bool, List[str], Optional[str], bool]:
        """Returns (blackout, blackout_pairs, blackout_reason, is_exchange_halt)."""
        if (
            event_type == "OPINION_NOISE"
            or novelty != "BREAKING"
            or is_denial_or_dismiss
            or is_speculative_crisis_headline(title, summary)
        ):
            return False, [], None, False

        if event_type == "EXCHANGE_HALT":
            reason = f"Systemic exchange halt detected: '{title[:110]}'"
            return True, list(pairs), reason, True

        if compound_score > -0.35 or not pairs:
            return False, [], None, False

        # Only HACK_EXPLOIT, REGULATORY, or severe pair-specific crisis triggers pair blackout
        if event_type not in ("HACK_EXPLOIT", "REGULATORY", "MARKET_FLOW"):
            return False, [], None, False

        clean_text = _strip_false_positives(f"{title}. {summary}" if summary else title)
        clauses = _split_clauses(clean_text)
        blackout_map: Dict[str, str] = {}

        for pair in pairs:
            for cl in clauses:
                s_clean = cl.strip()
                if not s_clean or _is_speculative_crisis_clause(s_clean):
                    continue
                if pair in extract_pairs(s_clean):
                    kws = sorted({m.group(0).lower() for m in _CRISIS_KW_RE.finditer(s_clean)})
                    if kws:
                        blackout_map[pair] = (
                            f"Critical crisis trigger ({', '.join(kws)}) in: '{s_clean[:100]}'"
                        )
                        break

        if not blackout_map:
            return False, [], None, False

        bpairs = list(blackout_map.keys())
        return True, bpairs, blackout_map[bpairs[0]], False

    # -----------------------------------------------------------------------
    # Stage 2: Optional Flag-Gated LLM JSON Refiner
    # -----------------------------------------------------------------------

    def _load_llm_cache_from_disk(self) -> None:
        if not self._llm_cache_path or not os.path.exists(self._llm_cache_path):
            return
        try:
            with open(self._llm_cache_path, "r", encoding="utf-8") as fh:
                data = json.load(fh)
            if isinstance(data, dict):
                for k, v in list(data.items())[-MAX_LLM_CACHE_ENTRIES:]:
                    if isinstance(k, str) and isinstance(v, dict):
                        self._llm_cache[k] = v
        except Exception as exc:
            logger.debug("Ignoring unreadable LLM cache file: %s", exc)

    def _save_llm_cache_to_disk(self) -> None:
        if not self._llm_cache_path:
            return
        try:
            parent = os.path.dirname(self._llm_cache_path)
            if parent:
                os.makedirs(parent, exist_ok=True)
            tmp_path = f"{self._llm_cache_path}.tmp"
            with open(tmp_path, "w", encoding="utf-8") as fh:
                json.dump(dict(self._llm_cache), fh, ensure_ascii=False)
            os.replace(tmp_path, self._llm_cache_path)
        except Exception as exc:
            logger.debug("Ignoring LLM cache disk write error: %s", exc)

    def _validate_llm_payload(self, payload: Any) -> Optional[Dict[str, Any]]:
        if not isinstance(payload, dict):
            return None
        try:
            score = float(payload["compound_score"])
            if not (-1.0 <= score <= 1.0):
                return None
            event_type = str(payload["event_type"])
            if event_type not in VALID_EVENT_TYPES:
                return None
            novelty = str(payload["novelty"])
            if novelty not in VALID_NOVELTIES:
                return None
            severity = int(payload["severity"])
            if severity not in (0, 1, 2, 3):
                return None
            raw_halt = payload.get("is_exchange_halt", event_type == "EXCHANGE_HALT")
            if isinstance(raw_halt, bool):
                is_halt = raw_halt
            elif isinstance(raw_halt, str) and raw_halt.strip().lower() in ("true", "false"):
                is_halt = raw_halt.strip().lower() == "true"
            else:
                return None
            # Enforce invariant: is_exchange_halt can ONLY be True when event_type == EXCHANGE_HALT
            is_halt = bool(is_halt and event_type == "EXCHANGE_HALT")
            if event_type == "OPINION_NOISE" or novelty == "RECAP":
                severity = 0
                is_halt = False
            return {
                "compound_score": round(score, 4),
                "event_type": event_type,
                "novelty": novelty,
                "severity": severity,
                "is_exchange_halt": is_halt,
            }
        except (KeyError, TypeError, ValueError):
            return None

    def _maybe_refine_with_llm(
        self,
        title: str,
        summary: str,
        stage1: Dict[str, Any],
    ) -> Dict[str, Any]:
        api_key = os.environ.get("NEWS_LLM_API_KEY", "").strip()
        endpoint = os.environ.get("NEWS_LLM_ENDPOINT", "").strip()
        if not api_key or not endpoint:
            return stage1

        # Only invoke Stage 2 on BREAKING events with severity >= 2
        if stage1["novelty"] != "BREAKING" or stage1["severity"] < 2:
            return stage1

        cache_key = hashlib.sha256(f"{title}\n{summary}".encode("utf-8", errors="ignore")).hexdigest()[:24]

        with self._lock:
            cached = self._llm_cache.get(cache_key)
            if cached is not None:
                self._llm_cache.move_to_end(cache_key)
                return self._merge_llm_result(stage1, cached)

            today_utc = datetime.now(timezone.utc).strftime("%Y-%m-%d")
            if self._llm_calls_date != today_utc:
                self._llm_calls_date = today_utc
                self._llm_calls_today = 0

            if self._llm_calls_today >= MAX_LLM_CALLS_PER_DAY:
                return stage1
            self._llm_calls_today += 1

        model = os.environ.get("NEWS_LLM_MODEL", "gpt-4o-mini").strip() or "gpt-4o-mini"
        prompt = (
            "Classify this crypto/macro news item strictly as JSON with keys: "
            "compound_score (float -1..1), event_type (EXCHANGE_HALT|HACK_EXPLOIT|MACRO_SHOCK|"
            "REGULATORY|ETF_FLOW|GEOPOLITICAL|MARKET_FLOW|OPINION_NOISE), novelty "
            "(BREAKING|FOLLOWUP|RECAP), severity (int 0..3), is_exchange_halt (bool).\n"
            f"Title: {title}\nSummary: {summary[:400]}"
        )
        body = json.dumps({
            "model": model,
            "temperature": 0.0,
            "response_format": {"type": "json_object"},
            "messages": [
                {"role": "system", "content": "Return valid JSON only."},
                {"role": "user", "content": prompt},
            ],
        }).encode("utf-8")

        req = urllib.request.Request(
            endpoint,
            data=body,
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {api_key}",
            },
            method="POST",
        )

        try:
            with urllib.request.urlopen(req, timeout=LLM_TIMEOUT_SECONDS) as resp:
                raw = resp.read().decode("utf-8", errors="replace")
            parsed_resp = json.loads(raw)
            content = parsed_resp["choices"][0]["message"]["content"]
            llm_json = json.loads(content) if isinstance(content, str) else content
            validated = self._validate_llm_payload(llm_json)
            if validated is None:
                return stage1

            with self._lock:
                self._llm_cache[cache_key] = validated
                if len(self._llm_cache) > MAX_LLM_CACHE_ENTRIES:
                    self._llm_cache.popitem(last=False)
                self._save_llm_cache_to_disk()

            return self._merge_llm_result(stage1, validated)
        except (urllib.error.URLError, TimeoutError, ValueError, KeyError, OSError) as exc:
            safe_msg = str(exc).replace(api_key, "***")
            logger.debug("Stage 2 LLM fallback to Stage 1: %s", safe_msg)
            return stage1
        except Exception as exc:
            safe_msg = str(exc).replace(api_key, "***")
            logger.debug("Stage 2 LLM unexpected error, fallback to Stage 1: %s", safe_msg)
            return stage1

    def _merge_llm_result(self, stage1: Dict[str, Any], llm: Dict[str, Any]) -> Dict[str, Any]:
        merged = dict(stage1)
        merged["compound_score"] = llm["compound_score"]
        merged["direction"] = _direction_from_score(llm["compound_score"])
        merged["event_type"] = llm["event_type"]
        merged["novelty"] = llm["novelty"]
        merged["severity"] = llm["severity"]
        merged["is_exchange_halt"] = llm["is_exchange_halt"]
        merged["shock_eligible"] = bool(
            merged["novelty"] == "BREAKING"
            and merged["event_type"] != "OPINION_NOISE"
            and merged["severity"] >= 2
        )
        merged["is_shock"] = merged["shock_eligible"]
        if merged["event_type"] == "OPINION_NOISE" or merged["novelty"] != "BREAKING":
            merged["blackout"] = False
            merged["blackout_pairs"] = []
            merged["blackout_reason"] = None
            merged["is_exchange_halt"] = False
        elif merged["is_exchange_halt"]:
            merged["blackout"] = True
            if not merged["blackout_reason"]:
                merged["blackout_reason"] = "Systemic exchange halt (LLM refined)"
        merged["classifier_stage"] = "llm_refined"
        return merged

    # -----------------------------------------------------------------------
    # Main Classification Entrypoint
    # -----------------------------------------------------------------------

    def classify_article(
        self,
        title_or_article: Union[str, Dict[str, Any]],
        summary: str = "",
        source: str = "",
        published_at: Optional[str] = None,
        use_llm: bool = True,
    ) -> Dict[str, Any]:
        """
        Runs Stage 1 deterministic classification (+ optional flag-gated Stage 2 LLM).

        Accepts either (title, summary=...) or an article dict containing
        'title' and optional 'summary'/'source'/'published_at'.
        """
        if isinstance(title_or_article, dict):
            title = str(title_or_article.get("title") or "")
            summary = str(title_or_article.get("summary") or summary or "")
            source = str(title_or_article.get("source") or source or "")
        else:
            title = str(title_or_article or "")
            summary = str(summary or "")
            source = str(source or "")

        pairs = extract_pairs(title, summary)
        story_fp = compute_story_fingerprint(title)
        novelty = classify_novelty(title, summary)
        domain_filtered = not is_market_domain_relevant(
            title, summary, source=source, pairs=pairs
        )

        if domain_filtered:
            return {
                "compound_score": 0.0,
                "direction": "NEUTRAL",
                "event_type": "OPINION_NOISE",
                "novelty": novelty,
                "severity": 0,
                "shock_eligible": False,
                "is_shock": False,
                "domain_filtered": True,
                "pairs": [],
                "story_fingerprint": story_fp,
                "blackout": False,
                "blackout_pairs": [],
                "blackout_reason": None,
                "is_exchange_halt": False,
                "classifier_stage": "deterministic",
            }

        event_type = classify_event_type(title, summary, novelty=novelty, source=source)
        compound_score = self.score_polarity(
            title,
            summary,
            event_type=event_type,
            novelty=novelty,
        )
        direction = _direction_from_score(compound_score)

        clean_full = _strip_false_positives(f"{title}. {summary}" if summary else title)
        is_denial_or_dismiss = _is_denial_or_dismissal(clean_full)

        severity = self._compute_severity(
            event_type=event_type,
            novelty=novelty,
            compound_score=compound_score,
            clean_full=clean_full,
            is_denial_or_dismiss=is_denial_or_dismiss,
        )

        shock_eligible = bool(
            novelty == "BREAKING"
            and event_type != "OPINION_NOISE"
            and severity >= 2
        )

        blackout, blackout_pairs, blackout_reason, is_exchange_halt = self._resolve_blackouts(
            title=title,
            summary=summary,
            pairs=pairs,
            compound_score=compound_score,
            event_type=event_type,
            novelty=novelty,
            is_denial_or_dismiss=is_denial_or_dismiss,
        )

        result: Dict[str, Any] = {
            "compound_score": compound_score,
            "direction": direction,
            "event_type": event_type,
            "novelty": novelty,
            "severity": severity,
            "shock_eligible": shock_eligible,
            "is_shock": shock_eligible,
            "domain_filtered": False,
            "pairs": pairs,
            "story_fingerprint": story_fp,
            "blackout": blackout,
            "blackout_pairs": blackout_pairs,
            "blackout_reason": blackout_reason,
            "is_exchange_halt": is_exchange_halt,
            "classifier_stage": "deterministic",
        }

        if use_llm:
            result = self._maybe_refine_with_llm(title, summary, result)

        return result


# ---------------------------------------------------------------------------
# Module-Level Singleton & Convenience Wrappers
# ---------------------------------------------------------------------------

_DEFAULT_CLASSIFIER: Optional[NewsClassifier] = None
_DEFAULT_LOCK = threading.Lock()


def get_default_classifier() -> NewsClassifier:
    global _DEFAULT_CLASSIFIER
    if _DEFAULT_CLASSIFIER is None:
        with _DEFAULT_LOCK:
            if _DEFAULT_CLASSIFIER is None:
                _DEFAULT_CLASSIFIER = NewsClassifier()
    return _DEFAULT_CLASSIFIER


def score_polarity(title: str, summary: str = "") -> float:
    return get_default_classifier().score_polarity(title, summary)


def classify_article(
    title_or_article: Union[str, Dict[str, Any]],
    summary: str = "",
    source: str = "",
    published_at: Optional[str] = None,
    use_llm: bool = True,
) -> Dict[str, Any]:
    return get_default_classifier().classify_article(
        title_or_article,
        summary=summary,
        source=source,
        published_at=published_at,
        use_llm=use_llm,
    )
