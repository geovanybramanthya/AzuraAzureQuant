"""
AzuraQuant News Layer V3 (NL-V3) — Comprehensive Verification Suite.

Covers all NL-V3 co-design contracts for AzuraQuant V35 while guaranteeing
100% V1/V2/V34 backward compatibility:
  1. Market-Domain Relevance Guard (CNBC/Yahoo non-financial crackdown filter + real macro pass-through)
  2. Fast Deterministic macro_calendar.py API (get_event_table_utc, classify_epoch_fast,
     classify_epochs_vectorized), 96-event DST verification, 100% live/backtest parity,
     < 10 ms benchmark on 30,000 timestamps
  3. V35 Asymmetric Live Contract (v35_asymmetric block, nl_v3_contract_version="3.0",
     systemic_halt vs directional_shock vs pair_guards, V34 soft-floor preservation)
  4. Real Process RSS (< 80 MiB after 1,000-article burst), py_compile, UTF-8 no BOM
"""

from __future__ import annotations

import json
import math
import os
import py_compile
import subprocess
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

CORE8_PAIRS = (
    "BTC/USDT:USDT",
    "ETH/USDT:USDT",
    "SOL/USDT:USDT",
    "ADA/USDT:USDT",
    "DOGE/USDT:USDT",
    "LINK/USDT:USDT",
    "PAXG/USDT:USDT",
    "HYPE/USDT:USDT",
)


# ============================================================================
# 1. Market-Domain Relevance Guard (news_classifier.py)
# ============================================================================


def test_nl3_domain_guard_filters_non_financial_articles() -> None:
    from user_data.modules.news_classifier import classify_article, is_market_domain_relevant

    # Exact live overnight VPS audit failure case
    golf_title = "Top Chinese golf courses shut abruptly in 'biggest scale' crackdown"
    for src in ("CNBC Markets", "Yahoo Finance Macro", ""):
        assert is_market_domain_relevant(golf_title, "", source=src) is False
        res = classify_article(golf_title, "", source=src, use_llm=False)
        assert res["event_type"] == "OPINION_NOISE", f"Failed for source={src!r}: {res}"
        assert res["severity"] == 0
        assert res["compound_score"] == 0.0
        assert res["direction"] == "NEUTRAL"
        assert res["shock_eligible"] is False
        assert res["is_shock"] is False
        assert res["domain_filtered"] is True
        assert res["blackout"] is False
        assert res["pairs"] == []

    # Dict input with source="CNBC Markets" must also trigger the guard
    res_dict = classify_article(
        {"title": golf_title, "summary": "Local officials closed private clubs.", "source": "CNBC Markets"},
        use_llm=False,
    )
    assert res_dict["domain_filtered"] is True
    assert res_dict["event_type"] == "OPINION_NOISE"
    assert res_dict["compound_score"] == 0.0

    # Additional general-macro-feed non-financial headlines containing regulatory/crisis words
    non_financial_cases = [
        ("CNBC Markets", "Beijing shuts urban parks in sweeping environmental crackdown", ""),
        ("Yahoo Finance Macro", "Hollywood studios face lawsuit over Oscar nominations rules", ""),
        ("CNBC Markets", "City council bans outdoor dining tents in downtown district", ""),
        ("", "Premier League football team faces suspension after stadium incident", ""),
        ("", "Box office slump hits summer movie releases across theaters", ""),
    ]
    for src, title, summary in non_financial_cases:
        res = classify_article(title, summary, source=src, use_llm=False)
        assert res["domain_filtered"] is True, f"Expected domain_filtered=True for {title!r}"
        assert res["event_type"] == "OPINION_NOISE"
        assert res["severity"] == 0
        assert res["compound_score"] == 0.0
        assert res["is_shock"] is False
        assert res["blackout"] is False


def test_nl3_domain_guard_preserves_real_financial_macro_crypto_headlines() -> None:
    from user_data.modules.news_classifier import classify_article

    real_cases = [
        ("CNBC Markets", "Fed surprises markets with emergency 50 bps rate hike as inflation spikes", "MACRO_SHOCK", "BEARISH"),
        ("Yahoo Finance Macro", "US CPI comes in hotter than expected at 3.9%, Treasury yields surge", "MACRO_SHOCK", "BEARISH"),
        ("CNBC Markets", "US NFP payrolls miss sharply as recession fears hit Wall Street", "MACRO_SHOCK", "BEARISH"),
        ("CNBC Markets", "SEC sues major crypto exchange for operating unregistered securities platform", "REGULATORY", "BEARISH"),
        ("Yahoo Finance Macro", "BlackRock Bitcoin ETF records $1.1 billion single-day net inflow", "ETF_FLOW", "BULLISH"),
        ("CNBC Markets", "White House imposes sweeping 60% emergency tariffs, global markets plunge", "GEOPOLITICAL", "BEARISH"),
        ("CNBC Markets", "Middle East airstrike sends crude oil surging and Bitcoin tumbling", "GEOPOLITICAL", "BEARISH"),
        ("Yahoo Finance Macro", "Regional bank run triggers banking crisis fears across markets", "MACRO_SHOCK", "BEARISH"),
        ("CNBC Markets", "Bybit halts all withdrawals and trading amid severe liquidity crisis", "EXCHANGE_HALT", "BEARISH"),
        ("CNBC Markets", "Netflix stock plunges 15% after earnings miss, Nasdaq tumbles", "MARKET_FLOW", "BEARISH"),
        ("CoinDesk", "Solana validator network hit by critical exploit as $90M in SOL is drained", "HACK_EXPLOIT", "BEARISH"),
    ]
    for src, title, exp_type, exp_dir in real_cases:
        res = classify_article(title, "", source=src, use_llm=False)
        assert res["domain_filtered"] is False, f"False domain filter on real headline: {title!r}"
        assert res["event_type"] == exp_type, f"{title!r}: got {res['event_type']} != {exp_type}"
        assert res["direction"] == exp_dir, f"{title!r}: got {res['direction']} != {exp_dir}"


# ============================================================================
# 2. Fast Deterministic macro_calendar.py API + 100% Parity + Benchmark
# ============================================================================


def test_nl3_macro_calendar_96_events_dst_and_table() -> None:
    from user_data.modules.macro_calendar import (
        _is_us_dst,
        get_all_events,
        get_event_table_utc,
    )

    events_v2 = get_all_events()
    events_all = get_all_events(include_2027=True)
    table = get_event_table_utc()
    assert len(events_v2) == 96
    assert len(events_all) == 128
    assert len(table) == 128

    # Strictly ascending unique epochs matching get_all_events(include_2027=True) 100%
    prev_ep = -1.0
    for ev, (ep, ev_type, iso_utc) in zip(events_all, table):
        assert ep > prev_ep, f"Non-strictly increasing event epoch: {ev}"
        prev_ep = ep
        assert ev_type == ev["event_type"]
        assert iso_utc == ev["timestamp_utc"]

        dt = datetime.fromtimestamp(ep, tz=timezone.utc)
        assert dt.strftime("%Y-%m-%dT%H:%M:%SZ") == iso_utc

        # Verify exact DST UTC hour for every single one of the 96 events
        is_dst = _is_us_dst(dt.date())
        if ev_type == "FOMC":
            expected_hour, expected_min = (18, 0) if is_dst else (19, 0)
        else:  # CPI or NFP (08:30 ET)
            expected_hour, expected_min = (12, 30) if is_dst else (13, 30)
        assert (dt.hour, dt.minute) == (expected_hour, expected_min), (
            f"DST mismatch for {ev['id']} ({iso_utc}): expected {expected_hour:02d}:{expected_min:02d}Z"
        )


def test_nl3_macro_calendar_100pct_live_backtest_parity() -> None:
    from user_data.modules.macro_calendar import (
        WINDOW_CODE_TO_STATE,
        WINDOW_STATE_TO_CODE,
        classify_epoch_fast,
        classify_epochs_vectorized,
        evaluate_macro_window,
        get_event_table_utc,
    )

    table = get_event_table_utc()
    offsets_sec = [
        -7200, -3600, -1801, -1800, -900, -1, 0, 1, 900, 3599, 3600, 3601,
        10800, 43200, 43201, 50000,
    ]
    probe_epochs: List[float] = [
        datetime(2023, 12, 1, 0, 0, tzinfo=timezone.utc).timestamp(),  # before 2024
        datetime(2027, 2, 1, 0, 0, tzinfo=timezone.utc).timestamp(),  # after 2026
    ]
    # Sample first 15 events + both same-day CPI+FOMC overlap days (2024-06-12 & 2025-12-10)
    sample_events = list(table[:15]) + [
        row for row in table if row[2].startswith("2024-06-12") or row[2].startswith("2025-12-10")
    ]
    for ep, _, _ in sample_events:
        for off in offsets_sec:
            probe_epochs.append(ep + off)

    vec = classify_epochs_vectorized(probe_epochs)
    assert len(vec["window_code"]) == len(probe_epochs)

    for i, ts in enumerate(probe_epochs):
        dt = datetime.fromtimestamp(ts, tz=timezone.utc)
        live = evaluate_macro_window(dt)
        wc, ev_t, msl, mtn = classify_epoch_fast(ts)

        # 100% parity: scalar fast vs evaluate_macro_window
        assert WINDOW_CODE_TO_STATE[wc] == live["window_state"], f"Mismatch at {dt.isoformat()}"
        assert wc == WINDOW_STATE_TO_CODE[live["window_state"]]
        exp_ev_type = live["active_event"]["event_type"] if live["active_event"] else "NONE"
        assert ev_t == exp_ev_type, f"Event type mismatch at {dt.isoformat()}: {ev_t} != {exp_ev_type}"

        if live["minutes_to_next_event"] is None:
            assert math.isinf(mtn)
        else:
            assert abs(mtn - live["minutes_to_next_event"]) < 0.02

        # 100% parity: vectorized vs scalar fast
        assert int(vec["window_code"][i]) == wc
        assert str(vec["event_type"][i]) == ev_t
        assert bool(vec["is_pre_30m"][i]) == (live["window_state"] == "PRE_EVENT_30M")
        assert bool(vec["is_live_shock_60m"][i]) == (live["window_state"] == "LIVE_SHOCK_0_60M")
        assert bool(vec["is_pad_1h_12h"][i]) == bool(live["pad_eligible"])
        assert bool(vec["is_pre_60m"][i]) == ((not bool(vec["is_live_shock_60m"][i])) and (mtn <= 60.0))

        if math.isinf(msl):
            assert math.isinf(float(vec["mins_since_last"][i]))
        else:
            assert abs(float(vec["mins_since_last"][i]) - msl) < 1e-9


def test_nl3_macro_calendar_vectorized_speed_benchmark() -> None:
    import numpy as np
    from user_data.modules.macro_calendar import classify_epochs_vectorized

    # 30,000 1h candles (~3.4 years spanning 2024-2026)
    start_ep = datetime(2024, 1, 1, 0, 0, tzinfo=timezone.utc).timestamp()
    epochs = start_ep + np.arange(30_000, dtype=np.float64) * 3600.0

    # Warm-up
    _ = classify_epochs_vectorized(epochs[:100])

    t0 = time.perf_counter()
    res = classify_epochs_vectorized(epochs)
    elapsed_ms = (time.perf_counter() - t0) * 1000.0

    assert res["window_code"].shape == (30_000,)
    assert int(res["is_live_shock_60m"].sum()) >= 90
    assert int(res["is_pad_1h_12h"].sum()) >= 900
    assert elapsed_ms < 10.0, f"classify_epochs_vectorized(30k) took {elapsed_ms:.2f} ms >= 10 ms"


# ============================================================================
# 3. Clean V35 Asymmetric Live Contract (news_sentiment_daemon.py)
# ============================================================================


def test_nl3_v35_asymmetric_contract_all_scenarios(tmp_path: Path) -> None:
    from user_data.modules.news_sentiment_daemon import NewsSentimentDaemon

    now = datetime.now(timezone.utc)
    pub_iso = (now - timedelta(minutes=5)).isoformat()

    # Scenario A: Neutral baseline + CNBC golf non-financial noise filtered cleanly
    d_neu = NewsSentimentDaemon(state_file_path=str(tmp_path / "neu.json"))
    golf_art = d_neu.analyze_article(
        {
            "source": "CNBC Markets",
            "title": "Top Chinese golf courses shut abruptly in 'biggest scale' crackdown",
            "summary": "Regulators closed dozens of golf clubs.",
            "link": "https://cnbc.example.com/golf-crackdown",
            "published_at": pub_iso,
            "published_raw": pub_iso,
            "fetched_at": pub_iso,
        }
    )
    assert golf_art["domain_filtered"] is True
    assert golf_art["event_type"] == "OPINION_NOISE"
    assert golf_art["compound_score"] == 0.0
    d_neu.article_cache[golf_art["link"]] = golf_art
    st_neu = d_neu.aggregate_sentiment()

    assert st_neu["schema_version"] == "2.0"
    assert st_neu["nl_v3_contract_version"] == "3.0"
    assert st_neu["macro_sentiment"]["score"] == 0.0
    v35_n = st_neu["v35_asymmetric"]
    assert v35_n["systemic_halt"] is False
    assert v35_n["global_long_block"] is False
    assert v35_n["global_short_block"] is False
    assert v35_n["directional_shock"]["bias"] == "NEUTRAL"
    assert 0.0 <= v35_n["directional_shock"]["intensity"] <= 1.0
    assert set(v35_n["pair_guards"].keys()) == set(CORE8_PAIRS)
    assert v35_n["macro_window"]["window_state"] == st_neu["macro_calendar"]["window_state"]
    for p in CORE8_PAIRS:
        pg = v35_n["pair_guards"][p]
        assert pg["long_block"] is False and pg["short_block"] is False and pg["reason"] == "clear"

    # Scenario B: Corroborated Bear Macro Shock -> global_long_block=True, global_short_block=False!
    d_bear = NewsSentimentDaemon(state_file_path=str(tmp_path / "bear.json"))
    for idx, (src, title) in enumerate(
        (
            ("CoinDesk", "Fed surprises markets with emergency 50 bps rate hike as Bitcoin plunges 12%"),
            ("Reuters", "Emergency Federal Reserve 50 bps rate hike triggers sharp crypto selloff"),
            ("Bloomberg", "Bitcoin tumbles 12.3% after unscheduled Fed rate hike shock"),
        )
    ):
        art = d_bear.analyze_article(
            {
                "source": src,
                "title": title,
                "summary": "Global risk assets plunged immediately following the surprise tightening.",
                "link": f"https://bear{idx}.example.com/fed",
                "published_at": pub_iso,
                "published_raw": pub_iso,
                "fetched_at": pub_iso,
            }
        )
        d_bear.article_cache[art["link"]] = art
    st_bear = d_bear.aggregate_sentiment()
    v35_b = st_bear["v35_asymmetric"]
    assert v35_b["systemic_halt"] is False
    assert v35_b["directional_shock"]["bias"] == "BEAR"
    assert v35_b["directional_shock"]["intensity"] >= 0.45
    assert v35_b["directional_shock"]["corroborated_sources"] >= 3
    assert v35_b["global_long_block"] is True
    assert v35_b["global_short_block"] is False  # NEVER set True by bear shocks!
    assert st_bear["macro_sentiment"]["score"] >= -0.44  # V34 soft-floor preserved
    assert st_bear["macro_crash_alert"] is False
    assert v35_b["pair_guards"]["BTC/USDT:USDT"]["long_block"] is True
    assert v35_b["pair_guards"]["BTC/USDT:USDT"]["short_block"] is False

    # Scenario C: Corroborated Bull Macro Shock -> global_short_block=True, global_long_block=False!
    d_bull = NewsSentimentDaemon(state_file_path=str(tmp_path / "bull.json"))
    for idx, (src, title) in enumerate(
        (
            ("CoinDesk", "FOMC cuts interest rates by 50 bps as Powell signals dovish pivot, Bitcoin surges"),
            ("Reuters", "Federal Reserve delivers surprise 50 bps rate cut, crypto markets rally strongly"),
            ("Bloomberg", "Bitcoin skyrockets after dovish Fed rate cut fuels massive inflows"),
        )
    ):
        art = d_bull.analyze_article(
            {
                "source": src,
                "title": title,
                "summary": "Risk assets surged immediately on strong institutional inflows and dovish policy.",
                "link": f"https://bull{idx}.example.com/fed-cut",
                "published_at": pub_iso,
                "published_raw": pub_iso,
                "fetched_at": pub_iso,
            }
        )
        d_bull.article_cache[art["link"]] = art
    st_bull = d_bull.aggregate_sentiment()
    v35_u = st_bull["v35_asymmetric"]
    assert v35_u["systemic_halt"] is False
    assert v35_u["directional_shock"]["bias"] == "BULL"
    assert v35_u["global_long_block"] is False
    assert v35_u["global_short_block"] is True

    # Scenario D: Corroborated EXCHANGE_HALT -> systemic_halt=True -> 2-way halt
    d_halt = NewsSentimentDaemon(state_file_path=str(tmp_path / "halt.json"))
    for idx, src in enumerate(("CoinDesk", "Reuters")):
        art = d_halt.analyze_article(
            {
                "source": src,
                "title": "Bybit halts all withdrawals and trading amid severe liquidity crisis",
                "summary": "Users report frozen accounts as the exchange suspends withdrawals globally.",
                "link": f"https://halt{idx}.example.com/bybit",
                "published_at": pub_iso,
                "published_raw": pub_iso,
                "fetched_at": pub_iso,
            }
        )
        d_halt.article_cache[art["link"]] = art
    st_halt = d_halt.aggregate_sentiment()
    v35_h = st_halt["v35_asymmetric"]
    assert v35_h["systemic_halt"] is True
    assert v35_h["global_long_block"] is True
    assert v35_h["global_short_block"] is True
    for p in CORE8_PAIRS:
        pg = v35_h["pair_guards"][p]
        assert pg["long_block"] is True and pg["short_block"] is True
        assert pg["reason"] == "systemic_exchange_halt"

    # Scenario E: Pair-specific HACK_EXPLOIT on ETH -> ETH long_block=True, short_block=False; BTC clear
    d_hack = NewsSentimentDaemon(state_file_path=str(tmp_path / "hack.json"))
    art_eth = d_hack.analyze_article(
        {
            "source": "The Block",
            "title": "Ethereum DeFi bridge suffers $220M hack exploit, attacker drains ETH liquidity",
            "summary": "Security researchers confirm an active exploit draining Ethereum pools.",
            "link": "https://theblock.example.com/eth-hack",
            "published_at": pub_iso,
            "published_raw": pub_iso,
            "fetched_at": pub_iso,
        }
    )
    d_hack.article_cache[art_eth["link"]] = art_eth
    st_hack = d_hack.aggregate_sentiment()
    v35_k = st_hack["v35_asymmetric"]
    assert v35_k["systemic_halt"] is False
    assert v35_k["global_long_block"] is False
    assert v35_k["global_short_block"] is False
    assert v35_k["pair_guards"]["ETH/USDT:USDT"]["long_block"] is True
    assert v35_k["pair_guards"]["ETH/USDT:USDT"]["short_block"] is False
    assert v35_k["pair_guards"]["BTC/USDT:USDT"]["long_block"] is False
    assert v35_k["pair_guards"]["BTC/USDT:USDT"]["short_block"] is False


# ============================================================================
# 4. Hygiene & Real Process RSS (< 80 MiB) on 1,000-Article Burst
# ============================================================================


def test_nl3_hygiene_and_rss_1000_burst(tmp_path: Path) -> None:
    targets = [
        REPO_ROOT / "user_data" / "modules" / "news_classifier.py",
        REPO_ROOT / "user_data" / "modules" / "macro_calendar.py",
        REPO_ROOT / "user_data" / "modules" / "news_sentiment_daemon.py",
        Path(__file__).resolve(),
    ]
    for fp in targets:
        raw = fp.read_bytes()
        assert not raw.startswith(b"\xef\xbb\xbf"), f"UTF-8 BOM detected in {fp}"
        raw.decode("utf-8")
        py_compile.compile(str(fp), doraise=True)

    bench_code = r"""
import json, os, sys, time
from datetime import datetime, timedelta, timezone

sys.path.insert(0, os.getcwd())
from user_data.modules.news_sentiment_daemon import NewsSentimentDaemon

daemon = NewsSentimentDaemon(state_file_path=sys.argv[1])
now = datetime.now(timezone.utc)

for i in range(1000):
    pub_iso = (now - timedelta(minutes=i % 120)).isoformat()
    src = "CNBC Markets" if i % 5 == 0 else f"Source{i % 7}"
    title = (
        f"Top Chinese golf courses shut abruptly in crackdown #{i}"
        if i % 10 == 0
        else f"Bitcoin and Ethereum market update #{i}: BTC volume rises amid macro focus"
    )
    art = daemon.analyze_article({
        "source": src,
        "title": title,
        "summary": "Market update summary.",
        "link": f"https://bench.example.com/v3-art-{i}",
        "published_at": pub_iso,
        "published_raw": pub_iso,
        "fetched_at": pub_iso,
    })
    daemon.article_cache[art["link"]] = art

state = daemon.aggregate_sentiment()
daemon.save_state(state)

rss_bytes = 0
try:
    import psutil
    rss_bytes = psutil.Process(os.getpid()).memory_info().rss
except ImportError:
    if sys.platform == "win32":
        import ctypes
        class PMC(ctypes.Structure):
            _fields_ = [
                ("cb", ctypes.c_ulong), ("PageFaultCount", ctypes.c_ulong),
                ("PeakWorkingSetSize", ctypes.c_size_t), ("WorkingSetSize", ctypes.c_size_t),
                ("QuotaPeakPagedPoolUsage", ctypes.c_size_t), ("QuotaPagedPoolUsage", ctypes.c_size_t),
                ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t), ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
                ("PagefileUsage", ctypes.c_size_t), ("PeakPagefileUsage", ctypes.c_size_t),
            ]
        k32 = ctypes.windll.kernel32
        k32.GetCurrentProcess.restype = ctypes.c_void_p
        psapi = ctypes.windll.psapi
        psapi.GetProcessMemoryInfo.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_ulong]
        pmc = PMC()
        pmc.cb = ctypes.sizeof(pmc)
        if psapi.GetProcessMemoryInfo(k32.GetCurrentProcess(), ctypes.byref(pmc), pmc.cb):
            rss_bytes = pmc.WorkingSetSize
    else:
        import resource
        rss_bytes = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss * 1024

print(json.dumps({
    "rss_mib": round(rss_bytes / (1024 * 1024), 2),
    "cache_len": len(daemon.article_cache),
    "nl_v3_contract_version": state.get("nl_v3_contract_version"),
}))
"""
    res = subprocess.run(
        [sys.executable, "-c", bench_code, str(tmp_path / "v3_rss.json")],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert res.returncode == 0, f"RSS subprocess failed: {res.stderr}"
    metrics = json.loads(res.stdout.strip().splitlines()[-1])
    assert 0.0 < metrics["rss_mib"] < 80.0, f"RSS too high: {metrics}"
    assert metrics["cache_len"] <= 300
    assert metrics["nl_v3_contract_version"] == "3.0"


# ============================================================================
# 5. Wave 3B Round-2 Adversarial Hardening Regression Suite
# ============================================================================


def test_nl3_r2_pair_hack_isolation_3_sources(tmp_path: Path) -> None:
    """Lens 3 HIGH-1: 3-source SOL hack isolates long_block strictly to SOL."""
    from user_data.modules.news_sentiment_daemon import NewsSentimentDaemon

    now = datetime.now(timezone.utc)
    pub_iso = (now - timedelta(minutes=5)).isoformat()
    d = NewsSentimentDaemon(state_file_path=str(tmp_path / "sol_hack.json"))
    for idx, (src, title) in enumerate(
        (
            ("CoinDesk", "Solana DeFi protocol suffers $180M hack exploit as attacker drains SOL pools"),
            ("The Block", "Solana bridge hit by critical $180M exploit, SOL liquidity drained"),
            ("Decrypt", "Security alert: $180M Solana exploit drains user SOL vaults"),
        )
    ):
        art = d.analyze_article(
            {
                "source": src,
                "title": title,
                "summary": "On-chain investigators confirm an active Solana smart-contract exploit.",
                "link": f"https://src{idx}.example.com/sol-hack-{idx}",
                "published_at": pub_iso,
                "published_raw": pub_iso,
                "fetched_at": pub_iso,
            }
        )
        assert art["event_type"] == "HACK_EXPLOIT"
        assert "SOL/USDT:USDT" in art["pairs"]
        d.article_cache[art["link"]] = art

    st = d.aggregate_sentiment()
    v35 = st["v35_asymmetric"]
    assert v35["systemic_halt"] is False
    assert v35["global_long_block"] is False
    assert v35["global_short_block"] is False
    assert v35["pair_guards"]["SOL/USDT:USDT"]["long_block"] is True
    assert v35["pair_guards"]["SOL/USDT:USDT"]["short_block"] is False
    assert v35["pair_guards"]["BTC/USDT:USDT"]["long_block"] is False
    assert v35["pair_guards"]["PAXG/USDT:USDT"]["long_block"] is False


def test_nl3_r2_directional_burst_binding(tmp_path: Path) -> None:
    """Lens 3 MED-3: Opposite-signed bursts must never cross-trigger bearish/bullish shock."""
    from user_data.modules.news_sentiment_daemon import NewsSentimentDaemon

    now = datetime.now(timezone.utc)
    d = NewsSentimentDaemon(state_file_path=str(tmp_path / "dir_burst.json"))
    # 1 older strong bearish cluster (35m ago -> outside 30m burst window) + 3 fresh mild bullish articles
    old_iso = (now - timedelta(minutes=35)).isoformat()
    fresh_iso = (now - timedelta(minutes=3)).isoformat()
    clusters = [
        {
            "title": "Surprise hawkish macro shock",
            "event_type": "MACRO_SHOCK",
            "severity": 2,
            "compound_score": -1.0,
            "corroboration_count": 5,
            "shock_eligible": True,
            "timestamp_inferred": False,
            "published_at": old_iso,
            "pairs": [],
        },
        {
            "title": "Minor bullish headline",
            "event_type": "MARKET_FLOW",
            "severity": 1,
            "compound_score": 0.16,
            "corroboration_count": 1,
            "shock_eligible": True,
            "timestamp_inferred": False,
            "published_at": fresh_iso,
            "pairs": [],
        },
    ]
    articles = [
        {
            "source": src,
            "event_type": "MARKET_FLOW",
            "compound_score": 0.20,
            "shock_eligible": True,
            "timestamp_inferred": False,
            "published_at": fresh_iso,
            "pairs": [],
        }
        for src in ("SrcA", "SrcB", "SrcC")
    ]
    fs = d._compute_fast_shock(clusters, articles, now)
    assert fs["score"] <= -0.45
    assert fs["burst_active"] is True
    assert fs["bearish_shock"] is False
    assert fs["bullish_shock"] is False


def test_nl3_r2_domain_guard_homonyms_and_macro() -> None:
    """Lens 3 HIGH-2: Block all 5 homonym bypasses & pass all 6 real macro headlines."""
    from user_data.modules.news_classifier import classify_article, is_market_domain_relevant

    homonym_bypasses = [
        ("CNBC Markets", "Top Chinese golf courses shut abruptly in crackdown, link to local policy"),
        ("CNBC Markets", "Hollywood hype builds ahead of summer box office blockbuster"),
        ("Yahoo Finance Macro", "ADA accessibility lawsuit filed against downtown restaurant chain"),
        ("CNBC Markets", "New James Bond movie breaks global box office records"),
        ("Yahoo Finance Macro", "Olympic gold medalist announces retirement after Paris games"),
    ]
    for src, title in homonym_bypasses:
        assert is_market_domain_relevant(title, "", source=src) is False, f"Bypass on {title!r}"
        res = classify_article(title, "", source=src, use_llm=False)
        assert res["event_type"] == "OPINION_NOISE", f"Expected OPINION_NOISE for {title!r}, got {res}"
        assert res["severity"] == 0
        assert res["domain_filtered"] is True

    real_macro_headlines = [
        ("CNBC Markets", "US jobs report shocks as payrolls plunge sharply in October"),
        ("Yahoo Finance Macro", "US payrolls rise more than expected in August"),
        ("CNBC Markets", "Fitch downgrades US sovereign credit rating to AA+"),
        ("Yahoo Finance Macro", "ISM Services PMI climbs to 54.5 in September"),
        ("CNBC Markets", "Core retail sales beat estimates as consumer spending holds firm"),
        ("Yahoo Finance Macro", "US economy shrinks 0.3% in first quarter"),
    ]
    for src, title in real_macro_headlines:
        assert is_market_domain_relevant(title, "", source=src) is True, f"False block on {title!r}"
        res = classify_article(title, "", source=src, use_llm=False)
        assert res["domain_filtered"] is False, f"Unexpected domain_filtered=True for {title!r}"


def test_nl3_r2_policy_staleness_and_custom_path_isolation(tmp_path: Path) -> None:
    """Lens 1 MED & Lens 3 MED-2: NaN/Inf/bool/naive-ISO staleness & custom_path cache isolation."""
    from user_data.modules.nl_v3_policy import NLv3SentimentReader

    reader = NLv3SentimentReader(cache_ttl_sec=15.0, stale_cutoff_sec=180.0)
    now = time.time()

    # Non-finite / boolean timestamps must fail stale
    for bad_ts in (float("nan"), float("inf"), float("-inf"), True, False, None, ""):
        assert reader._is_stale(bad_ts, now) is True, f"Expected stale for {bad_ts!r}"

    # Naive ISO strings must be interpreted as UTC
    recent_naive = datetime.now(timezone.utc).replace(tzinfo=None).isoformat()
    old_naive = (datetime.now(timezone.utc) - timedelta(minutes=10)).replace(tzinfo=None).isoformat()
    assert reader._is_stale(recent_naive, now) is False
    assert reader._is_stale(old_naive, now) is True

    # Keyed cache by resolved custom_path: no cross-path bleed within 15s
    p1 = tmp_path / "state_a.json"
    p2 = tmp_path / "state_b.json"
    p_missing = tmp_path / "missing_state.json"
    fresh_iso = datetime.now(timezone.utc).isoformat()
    p1.write_text(json.dumps({"last_updated": fresh_iso, "marker": "A"}), encoding="utf-8")
    p2.write_text(json.dumps({"last_updated": fresh_iso, "marker": "B"}), encoding="utf-8")

    st_a = reader.get_raw_state(is_backtest=False, custom_path=str(p1))
    st_b = reader.get_raw_state(is_backtest=False, custom_path=str(p2))
    st_m = reader.get_raw_state(is_backtest=False, custom_path=str(p_missing))
    assert st_a.get("marker") == "A"
    assert st_b.get("marker") == "B"
    assert st_m.get("is_stale") is True


def test_nl3_r2_macro_calendar_2027_parity() -> None:
    """Lens 2 H3: 2027 FOMC (8), CPI (12), NFP (12) schedule & 100% parity."""
    from user_data.modules.macro_calendar import (
        WINDOW_CODE_TO_STATE,
        classify_epoch_fast,
        classify_epochs_vectorized,
        evaluate_macro_window,
        get_events_in_range,
    )

    ev_2027 = get_events_in_range("2027-01-01T00:00:00Z", "2027-12-31T23:59:59Z")
    assert len(ev_2027) == 32
    types_2027 = [e["event_type"] for e in ev_2027]
    assert types_2027.count("FOMC") == 8
    assert types_2027.count("CPI") == 12
    assert types_2027.count("NFP") == 12

    probes = []
    for ev in ev_2027:
        ep = datetime.fromisoformat(ev["timestamp_utc"].replace("Z", "+00:00")).timestamp()
        probes.extend([ep - 900.0, ep + 600.0, ep + 7200.0])
    vec = classify_epochs_vectorized(probes)
    for i, ts in enumerate(probes):
        live = evaluate_macro_window(datetime.fromtimestamp(ts, tz=timezone.utc))
        wc, ev_t, _, _ = classify_epoch_fast(ts)
        assert WINDOW_CODE_TO_STATE[wc] == live["window_state"]
        assert int(vec["window_code"][i]) == wc
        assert str(vec["event_type"][i]) == ev_t


def test_nl3_r2_docker_modules_import() -> None:
    """Lens 3 MED-1: Docker PYTHONPATH=/freqtrade/user_data import of modules.news_sentiment_daemon."""
    env = dict(os.environ)
    env["PYTHONPATH"] = str(REPO_ROOT / "user_data")
    res = subprocess.run(
        [sys.executable, "-c", "import modules.news_sentiment_daemon as m; assert hasattr(m, 'NewsSentimentDaemon')"],
        cwd=str(REPO_ROOT / "user_data"),
        env=env,
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert res.returncode == 0, f"Docker-style import failed: {res.stderr}"


def test_v35_r2_strategy_live_safety_hardening() -> None:
    """Lens 1 HIGH-1/2/3: Live wallet refresh, age>=1h derisk guard, and B5 live anti-churn floor."""
    from types import SimpleNamespace

    strat_dir = str(REPO_ROOT / "user_data" / "strategies")
    if strat_dir not in sys.path:
        sys.path.insert(0, strat_dir)
    import ApexDualAlpha_Omni_V35_LiveReady as v35_mod

    strat = v35_mod.ApexDualAlpha_Omni_V35_LiveReady({"runmode": "live", "dry_run": False, "stake_amount": "unlimited"})
    strat.dp = SimpleNamespace(runmode=SimpleNamespace(value="live"))
    strat._last_known_wallet = 1000.0

    # HIGH-1: confirm_trade_exit refreshes _last_known_wallet immediately on live loss
    now = datetime(2026, 5, 1, 12, 0, tzinfo=timezone.utc)
    mock_loss_trade = SimpleNamespace(
        open_rate=100.0,
        calc_profit=lambda rate, amount, open_rate=None: -120.0,
    )
    assert strat.confirm_trade_exit("SOL/USDT:USDT", mock_loss_trade, "market", 1.0, 88.0, "GTC", "stop_loss", now) is True
    assert strat._last_known_wallet == pytest.approx(880.0)
    assert strat._wallet_needs_refresh is True

    # HIGH-2: Brand-new (< 60m) trade is NEVER falsely marked derisked
    strat._get_candle_info = lambda pair, ct: {"close": 95.0, "ema_200": 100.0, "rel_liq_vs_btc_672": 0.005}
    fresh_short = SimpleNamespace(
        pair="SOL/USDT:USDT",
        open_rate=100.0,
        open_date_utc=now - timedelta(minutes=15),
        nr_of_successful_exits=0,
        nr_of_successful_entries=1,
        calc_profit_ratio=lambda px: 0.05,
    )
    old_short = SimpleNamespace(
        pair="SOL/USDT:USDT",
        open_rate=100.0,
        open_date_utc=now - timedelta(minutes=65),
        nr_of_successful_exits=0,
        nr_of_successful_entries=1,
        calc_profit_ratio=lambda px: 0.05,
    )
    assert strat._is_trade_derisked_t1(fresh_short, now) is False
    assert strat._is_trade_derisked_t1(old_short, now) is True

    # HIGH-3: B5 live custom_stoploss enforces >= 0.015 floor (never 0.001)
    strat._tier_flags = lambda pair, c: (False, False, False)
    deep_lp_trade = SimpleNamespace(
        is_short=False,
        enter_tag="long_pullback_alpha",
        open_date_utc=now - timedelta(hours=10),
        nr_of_successful_exits=0,
        leverage=3.0,
    )
    sl_live = strat.custom_stoploss("SOL/USDT:USDT", deep_lp_trade, now, 90.0, -0.179)
    assert sl_live is not None and sl_live >= 0.015


# ============================================================================
# 6. NL-V3.1 Hardening: Speculative/Opinion Crisis Guard & Adaptive 429 Pacing
# ============================================================================


def test_nl31_speculative_opinion_crisis_guard_blocks_false_positives(tmp_path: Path) -> None:
    """NL-V3.1: >= 8 speculative/opinion/future-tense/rhetorical headlines NEVER trigger crisis long_block."""
    from user_data.modules.news_classifier import classify_article, is_speculative_crisis_headline
    from user_data.modules.news_sentiment_daemon import NewsSentimentDaemon

    speculative_headlines = [
        # Exact live VPS audit defect headline
        "Charles Hoskinson Says Satoshi's Bitcoin Will Be Stolen.",
        "Quantum Computers Could Hack Bitcoin Within 10 Years, Analyst Warns",
        "Will Ethereum Be Drained By Next Exploit? Experts Weigh In",
        "Could Solana Be Hacked If Validator Concentration Keeps Rising?",
        "Veteran Crypto Researcher Fears Major Exchange Might Go Bankrupt Next Cycle",
        "Founder Predicts DeFi Protocols Risks Being Exploited Without Formal Audits",
        "Pundit Claims Binance Might Delist Cardano ADA Before Year End",
        "Security Expert Warns Bitcoin Could Be Compromised By Future Quantum Attack",
        "Trader Believes Tether USDT Would Depeg In Extreme Liquidity Crisis",
        "What If Ethereum Smart Contracts Are Hacked By AI Agents?",
    ]
    assert len(speculative_headlines) >= 8

    for title in speculative_headlines:
        assert is_speculative_crisis_headline(title) is True, f"Expected speculative=True for {title!r}"
        res = classify_article(title, "", source="CoinDesk", use_llm=False)
        assert res["blackout"] is False, f"False blackout on speculative headline {title!r}: {res}"
        assert res["blackout_pairs"] == [], f"False blackout_pairs on {title!r}: {res}"
        assert res["event_type"] not in ("HACK_EXPLOIT", "EXCHANGE_HALT"), (
            f"Speculative headline misclassified as {res['event_type']}: {title!r}"
        )
        assert res["shock_eligible"] is False, f"False shock_eligible on {title!r}: {res}"
        assert res["is_exchange_halt"] is False

    # End-to-end daemon verification on exact Hoskinson BTC+ADA headline
    now = datetime.now(timezone.utc)
    pub_iso = (now - timedelta(minutes=3)).isoformat()
    d = NewsSentimentDaemon(state_file_path=str(tmp_path / "hoskinson.json"))
    art = d.analyze_article(
        {
            "source": "CoinDesk",
            "title": "Charles Hoskinson Says Satoshi's Bitcoin Will Be Stolen.",
            "summary": "Cardano founder warned that future quantum computing advances could crack old Bitcoin keys.",
            "link": "https://coindesk.example.com/hoskinson-quantum-btc",
            "published_at": pub_iso,
            "published_raw": pub_iso,
            "fetched_at": pub_iso,
        }
    )
    assert art["blackout"] is False
    assert art["event_type"] == "OPINION_NOISE"
    d.article_cache[art["link"]] = art
    st = d.aggregate_sentiment()
    v35 = st["v35_asymmetric"]
    assert st["schema_version"] == "2.0"
    assert st["nl_v3_contract_version"] == "3.0"
    assert v35["systemic_halt"] is False
    assert v35["global_long_block"] is False
    assert v35["pair_guards"]["BTC/USDT:USDT"]["long_block"] is False
    assert v35["pair_guards"]["ADA/USDT:USDT"]["long_block"] is False
    assert st["pairs"]["BTC/USDT:USDT"]["blackout_active"] is False
    assert st["pairs"]["ADA/USDT:USDT"]["blackout_active"] is False


def test_nl31_actual_crisis_headlines_100pct_recall(tmp_path: Path) -> None:
    """NL-V3.1: >= 8 real past/ongoing crisis headlines MUST preserve 100% detection & recall."""
    from user_data.modules.news_classifier import classify_article, is_speculative_crisis_headline
    from user_data.modules.news_sentiment_daemon import NewsSentimentDaemon

    actual_crisis_cases = [
        ("Bybit Was Hacked for $1.5B in Largest Crypto Exploit", "HACK_EXPLOIT", 3, None),
        ("Solana DeFi Protocol Drained of $42M After Smart Contract Exploit", "HACK_EXPLOIT", 3, "SOL/USDT:USDT"),
        ("Exchange Confirms $30M Stolen, Suspends Withdrawals", "HACK_EXPLOIT", 3, None),
        ("CEO Says $50M Was Stolen From Hot Wallet Today", "HACK_EXPLOIT", 3, None),
        ("CEO Says $50M in Ethereum Was Stolen From Hot Wallet Today", "HACK_EXPLOIT", 3, "ETH/USDT:USDT"),
        ("SEC Sues Exchange Over Unregistered Securities", "REGULATORY", 3, None),
        ("Binance Delists Token Effective Friday", "MARKET_FLOW", 2, None),
        ("Binance Delists ADA Effective Friday", "MARKET_FLOW", 2, "ADA/USDT:USDT"),
        ("Bybit Hacked for $1.5B: What Happens Next?", "HACK_EXPLOIT", 3, None),
        ("Cardano Bridge Hacked for $25M; Analysts Warn More DeFi Protocols Could Be Targeted", "HACK_EXPLOIT", 3, "ADA/USDT:USDT"),
    ]
    assert len(actual_crisis_cases) >= 8

    for title, exp_event, min_sev, exp_blackout_pair in actual_crisis_cases:
        assert is_speculative_crisis_headline(title) is False, f"False speculative guard on real crisis: {title!r}"
        res = classify_article(title, "", source="CoinDesk", use_llm=False)
        assert res["event_type"] == exp_event, f"{title!r}: got {res['event_type']} != {exp_event}"
        assert res["severity"] >= min_sev, f"{title!r}: severity {res['severity']} < {min_sev}"
        assert res["direction"] == "BEARISH", f"{title!r}: expected BEARISH, got {res['direction']}"
        assert res["shock_eligible"] is True, f"{title!r}: expected shock_eligible=True"
        if exp_blackout_pair is not None:
            assert res["blackout"] is True, f"{title!r}: expected blackout=True"
            assert exp_blackout_pair in res["blackout_pairs"], f"{title!r}: missing {exp_blackout_pair} in {res['blackout_pairs']}"

    # End-to-end daemon check: real SOL exploit still arms pair_guards.long_block on SOL
    now = datetime.now(timezone.utc)
    pub_iso = (now - timedelta(minutes=2)).isoformat()
    d = NewsSentimentDaemon(state_file_path=str(tmp_path / "real_sol.json"))
    art = d.analyze_article(
        {
            "source": "The Block",
            "title": "Solana DeFi Protocol Drained of $42M After Smart Contract Exploit",
            "summary": "On-chain trackers confirmed $42M in SOL drained from vaults.",
            "link": "https://theblock.example.com/sol-42m-drain",
            "published_at": pub_iso,
            "published_raw": pub_iso,
            "fetched_at": pub_iso,
        }
    )
    d.article_cache[art["link"]] = art
    st = d.aggregate_sentiment()
    assert st["v35_asymmetric"]["pair_guards"]["SOL/USDT:USDT"]["long_block"] is True
    assert st["v35_asymmetric"]["pair_guards"]["SOL/USDT:USDT"]["short_block"] is False
    assert st["v35_asymmetric"]["pair_guards"]["BTC/USDT:USDT"]["long_block"] is False


def test_nl31_adaptive_429_pacing_and_retry_after(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """NL-V3.1: Per-feed min poll interval, smooth 429 backoff (<=180s), Retry-After, and success decay."""
    import urllib.error
    import urllib.request
    from user_data.modules.news_sentiment_daemon import (
        DEFAULT_FEED_MIN_POLL_SECONDS,
        FEED_MIN_POLL_INTERVALS,
        MAX_ADAPTIVE_POLL_SECONDS,
        RATE_LIMIT_DECAY_SUCCESSES,
        NewsSentimentDaemon,
        _parse_retry_after_header,
    )

    daemon = NewsSentimentDaemon(state_file_path=str(tmp_path / "pacing.json"))
    snap0 = daemon.get_source_health_snapshot()
    assert snap0["CoinDesk"]["base_poll_interval_sec"] == FEED_MIN_POLL_INTERVALS["CoinDesk"] == 90.0
    assert snap0["CoinDesk"]["effective_poll_interval_sec"] == 90.0
    assert snap0["Cointelegraph"]["base_poll_interval_sec"] == DEFAULT_FEED_MIN_POLL_SECONDS == 30.0

    # Pre-seed a cached CoinDesk article so we verify cached articles remain served cleanly during 429 pacing
    now = datetime.now(timezone.utc)
    pub_iso = (now - timedelta(minutes=10)).isoformat()
    cached_art = daemon.analyze_article(
        {
            "source": "CoinDesk",
            "title": "Bitcoin trades steady near range highs as spot ETF flows normalize",
            "summary": "Market liquidity remained healthy across major venues.",
            "link": "https://coindesk.example.com/btc-steady",
            "published_at": pub_iso,
            "published_raw": pub_iso,
            "fetched_at": pub_iso,
        }
    )
    daemon.article_cache[cached_art["link"]] = cached_art

    coindesk_cfg = {"source": "CoinDesk", "url": "https://www.coindesk.com/arc/outboundfeeds/rss/"}
    calls = {"n": 0}

    def _raise_429_no_header(*args, **kwargs):
        calls["n"] += 1
        raise urllib.error.HTTPError(coindesk_cfg["url"], 429, "Too Many Requests", {}, None)

    monkeypatch.setattr(urllib.request, "urlopen", _raise_429_no_header)

    # First 429: MUST NOT trip 300s OPEN circuit breaker; doubles 90s -> 180s cap
    assert daemon.fetch_feed(coindesk_cfg) == []
    assert calls["n"] == 1
    h1 = daemon.get_source_health_snapshot()["CoinDesk"]
    assert h1["state"] == "CLOSED"
    assert h1["consecutive_429s"] == 1
    assert h1["consecutive_failures"] == 0
    assert h1["effective_poll_interval_sec"] == MAX_ADAPTIVE_POLL_SECONDS == 180.0
    assert h1["next_poll_after"] is not None

    # Immediate re-poll while paced MUST skip urlopen completely
    assert daemon.fetch_feed(coindesk_cfg) == []
    assert calls["n"] == 1

    # Cached articles remain served cleanly & contract versions stay intact
    st = daemon.aggregate_sentiment()
    assert st["schema_version"] == "2.0"
    assert st["nl_v3_contract_version"] == "3.0"
    assert st["total_articles_cached"] == 1
    assert st["daemon_status"] == "ONLINE"

    # Retry-After header parsing (delta-seconds & HTTP-date)
    assert _parse_retry_after_header({"Retry-After": "120"}) == 120.0
    future_http_date = (now + timedelta(seconds=150)).strftime("%a, %d %b %Y %H:%M:%S GMT")
    parsed_date_sec = _parse_retry_after_header({"Retry-After": future_http_date}, now_utc=now)
    assert parsed_date_sec is not None and 145.0 <= parsed_date_sec <= 155.0

    # Feed starting at 30s hitting 429 with Retry-After: 120 honors Retry-After (> doubled 60s)
    custom_cfg = {"source": "RateLimitedFeed", "url": "https://rl.example.com/rss"}

    def _raise_429_retry_after(*args, **kwargs):
        raise urllib.error.HTTPError(
            custom_cfg["url"], 429, "Too Many Requests", {"Retry-After": "120"}, None
        )

    monkeypatch.setattr(urllib.request, "urlopen", _raise_429_retry_after)
    t_before = time.time()
    assert daemon.fetch_feed(custom_cfg) == []
    h_rl = daemon._source_health["RateLimitedFeed"]
    assert h_rl["state"] == "CLOSED"
    assert h_rl["effective_poll_interval_sec"] == 60.0
    assert h_rl["last_retry_after_sec"] == 120.0
    assert h_rl["next_poll_after_epoch"] >= t_before + 118.0

    # Consecutive successes decay effective_poll_interval_sec smoothly back toward baseline
    valid_rss = b"""<?xml version="1.0" encoding="UTF-8"?>
    <rss version="2.0"><channel><title>Test</title>
    <item><title>Bitcoin steady near highs</title><link>https://rl.example.com/1</link>
    <pubDate>Thu, 04 Dec 2026 00:00:00 GMT</pubDate></item>
    </channel></rss>"""

    class _OkResp:
        status = 200
        headers: Dict[str, str] = {}

        def read(self, n: int = -1) -> bytes:
            return valid_rss[:n] if n >= 0 else valid_rss

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

    monkeypatch.setattr(urllib.request, "urlopen", lambda *a, **kw: _OkResp())
    for _ in range(RATE_LIMIT_DECAY_SUCCESSES):
        daemon._source_health["RateLimitedFeed"]["next_poll_after_epoch"] = 0.0
        arts = daemon.fetch_feed(custom_cfg)
        assert len(arts) == 1
    assert daemon._source_health["RateLimitedFeed"]["effective_poll_interval_sec"] == 30.0
    assert daemon._source_health["RateLimitedFeed"]["consecutive_429s"] == 0


# ============================================================================
# 7. Wave 3C Round-2 Hardening: Clause Splitting, Speculative Bypasses,
#    Daemon 429/Circuit-Breaker, and Policy Edge-Case Guards
# ============================================================================


def test_nl31_r2_compound_real_crises_and_official_responses(tmp_path: Path) -> None:
    """Lens 3 Bugs #1-#4: Compound factual+speculative headlines & official responses preserve crisis recall."""
    from user_data.modules.news_classifier import classify_article, is_speculative_crisis_headline
    from user_data.modules.news_sentiment_daemon import NewsSentimentDaemon

    compound_and_official_cases = [
        # Bug #1: Unicode em-dash & post-normalized ASCII " - "
        ("Bybit Hacked for $1.5B \u2014 Could More Exchanges Be Frozen?", "HACK_EXPLOIT", 3, False, None),
        ("Bybit Hacked for $1.5B - Could More Exchanges Be Frozen?", "HACK_EXPLOIT", 3, False, None),
        # Bug #2: Comma-separated factual crisis + secondary speculative clause
        ("Solana Bridge Hacked for $50M, More Pools Could Be Drained", "HACK_EXPLOIT", 3, True, "SOL/USDT:USDT"),
        ("Bybit Halts Withdrawals After $1.4B Hack, Analysts Warn Exchange Could Collapse", "EXCHANGE_HALT", 3, True, None),
        ("Solana Protocol Hacked for $80M, Facing Potential Collapse", "HACK_EXPLOIT", 3, True, "SOL/USDT:USDT"),
        ("Ethereum DeFi Protocol Exploited for $40M, Users Risk Being Drained", "HACK_EXPLOIT", 3, True, "ETH/USDT:USDT"),
        # Bug #3: Semicolon compound crisis must arm ADA pair blackout
        ("Cardano Bridge Hacked for $25M; Analysts Warn More DeFi Protocols Could Be Hacked", "HACK_EXPLOIT", 3, True, "ADA/USDT:USDT"),
        # Bug #4: Official post-hack responses & scheduled official halts/delists
        ("Bybit Says It Will Cover Losses From $1.5B Hack", "HACK_EXPLOIT", 3, False, None),
        ("Solana Foundation Says Patch Will Fix Active $80M Exploit", "HACK_EXPLOIT", 3, True, "SOL/USDT:USDT"),
        ("CEO Says Police Will Investigate $60M in Ethereum Stolen From Hot Wallet", "HACK_EXPLOIT", 3, True, "ETH/USDT:USDT"),
        ("Binance Says It Will Delist ADA Effective Friday", "MARKET_FLOW", 2, True, "ADA/USDT:USDT"),
        ("Bybit Says It Will Suspend Withdrawals Immediately", "EXCHANGE_HALT", 3, True, None),
    ]

    for title, exp_event, min_sev, exp_blackout, exp_pair in compound_and_official_cases:
        assert is_speculative_crisis_headline(title) is False, f"False speculative guard on {title!r}"
        res = classify_article(title, "", source="CoinDesk", use_llm=False)
        assert res["event_type"] == exp_event, f"{title!r}: got {res['event_type']} != {exp_event}"
        assert res["severity"] >= min_sev, f"{title!r}: severity {res['severity']} < {min_sev}"
        assert res["shock_eligible"] is True, f"{title!r}: expected shock_eligible=True"
        if exp_blackout:
            assert res["blackout"] is True, f"{title!r}: expected blackout=True"
        if exp_pair is not None:
            assert exp_pair in res["blackout_pairs"], f"{title!r}: missing {exp_pair} in {res['blackout_pairs']}"

    # End-to-end daemon check: em-dash normalization + ADA semicolon compound long_block
    now = datetime.now(timezone.utc)
    pub_iso = (now - timedelta(minutes=2)).isoformat()
    d = NewsSentimentDaemon(state_file_path=str(tmp_path / "r2_real.json"))
    art_bybit = d.analyze_article(
        {
            "source": "CoinDesk",
            "title": "Bybit Hacked for $1.5B \u2014 Could More Exchanges Be Frozen?",
            "summary": "",
            "link": "https://coindesk.example.com/bybit-emdash",
            "published_at": pub_iso,
            "published_raw": pub_iso,
            "fetched_at": pub_iso,
        }
    )
    assert art_bybit["event_type"] == "HACK_EXPLOIT"
    assert art_bybit["severity"] == 3

    art_ada = d.analyze_article(
        {
            "source": "The Block",
            "title": "Cardano Bridge Hacked for $25M; Analysts Warn More DeFi Protocols Could Be Hacked",
            "summary": "",
            "link": "https://theblock.example.com/ada-semicolon",
            "published_at": pub_iso,
            "published_raw": pub_iso,
            "fetched_at": pub_iso,
        }
    )
    assert art_ada["event_type"] == "HACK_EXPLOIT"
    assert art_ada["blackout"] is True
    assert "ADA/USDT:USDT" in art_ada["blackout_pairs"]
    d.article_cache[art_ada["link"]] = art_ada
    st = d.aggregate_sentiment()
    assert st["v35_asymmetric"]["pair_guards"]["ADA/USDT:USDT"]["long_block"] is True
    assert st["v35_asymmetric"]["pair_guards"]["ADA/USDT:USDT"]["short_block"] is False


def test_nl31_r2_speculative_bypasses_blocked_end_to_end(tmp_path: Path) -> None:
    """Lens 3 Bug #5: All 11 speculative bypasses blocked from EXCHANGE_HALT/HACK_EXPLOIT/systemic_halt."""
    from user_data.modules.news_classifier import classify_article, is_speculative_crisis_headline
    from user_data.modules.news_sentiment_daemon import NewsSentimentDaemon

    bypass_headlines = [
        # EXCHANGE_HALT / systemic_halt bypasses
        "Bybit Could Be Forced To Halt Withdrawals Under New Rules",
        "Binance Might Have To Suspend Withdrawals Under New Rules",
        "Tether USDT Could Lose Its Peg and Depeg in Recession",
        "Why Might Binance Halt Withdrawals?",
        # HACK_EXPLOIT / pair long_block bypasses
        "Quantum Computers Could Trigger a Bitcoin Hack",
        "Ethereum Could Suffer a Major Exploit Without Upgrade",
        "Quantum Computing Is Set To Hack Bitcoin Within a Decade",
        "Satoshi's Bitcoin Will Eventually Be Completely Stolen",
        "How Could Quantum Computers Hack Bitcoin?",
        "When Will Satoshi's Bitcoin Be Stolen?",
        "Study Finds 25% of Bitcoin Addresses Vulnerable to Quantum Hack",
    ]

    now = datetime.now(timezone.utc)
    pub_iso = (now - timedelta(minutes=2)).isoformat()
    d = NewsSentimentDaemon(state_file_path=str(tmp_path / "r2_spec_bypasses.json"))

    for idx, title in enumerate(bypass_headlines):
        assert is_speculative_crisis_headline(title) is True, f"Bypass on is_speculative_crisis_headline: {title!r}"
        res = classify_article(title, "", source="CoinDesk", use_llm=False)
        assert res["event_type"] not in ("EXCHANGE_HALT", "HACK_EXPLOIT"), (
            f"Speculative bypass misclassified as {res['event_type']}: {title!r}"
        )
        assert res["is_exchange_halt"] is False
        assert res["blackout"] is False, f"False blackout on {title!r}: {res}"
        assert res["blackout_pairs"] == []
        assert res["shock_eligible"] is False

        art = d.analyze_article(
            {
                "source": "CoinDesk",
                "title": title,
                "summary": "",
                "link": f"https://coindesk.example.com/spec-{idx}",
                "published_at": pub_iso,
                "published_raw": pub_iso,
                "fetched_at": pub_iso,
            }
        )
        d.article_cache[art["link"]] = art

    st = d.aggregate_sentiment()
    v35 = st["v35_asymmetric"]
    assert v35["systemic_halt"] is False
    assert v35["global_long_block"] is False
    assert v35["global_short_block"] is False
    assert st["macro_crash_alert"] is False
    for p in CORE8_PAIRS:
        assert v35["pair_guards"][p]["long_block"] is False
        assert v35["pair_guards"][p]["short_block"] is False


def test_nl31_r2_daemon_429_regex_circuit_breaker_and_retry_after(tmp_path: Path) -> None:
    """Lens 3 Daemon Caveats: strict 429 regex, HALF_OPEN re-trip, mixed-error trip, case-insensitive Retry-After."""
    from user_data.modules.news_sentiment_daemon import (
        NewsSentimentDaemon,
        _parse_rate_limit_error,
        _parse_retry_after_header,
    )

    # 1. Strict HTTP 429 status regex (no false positives on XML line numbers or article IDs)
    assert _parse_rate_limit_error("Bozo/empty XML: syntax error: line 429, column 12") == (False, None)
    assert _parse_rate_limit_error("Fetch error: HTTP Error 500 on /article/14290") == (False, None)
    assert _parse_rate_limit_error("HTTP 429 Too Many Requests (retry_after=90.0s)") == (True, 90.0)
    assert _parse_rate_limit_error("Fetch error: HTTP Error 429: Too Many Requests") == (True, None)
    assert _parse_rate_limit_error("status=429") == (True, None)

    # 2. Case-insensitive Retry-After on plain dicts
    assert _parse_retry_after_header({"RETRY-AFTER": "45"}) == 45.0
    assert _parse_retry_after_header({"Retry-after": "75"}) == 75.0
    assert _parse_retry_after_header({"retry-after": "30"}) == 30.0
    assert _parse_retry_after_header({"Retry-After": True}) is None

    # 3. HALF_OPEN probe hitting 429 immediately re-trips to OPEN
    d = NewsSentimentDaemon(state_file_path=str(tmp_path / "cb_r2.json"))
    t0 = 1_700_000_000.0
    for i in range(3):
        d._record_source_failure("FeedA", "Fetch error: HTTP Error 500", t0 + i)
    assert d._source_health["FeedA"]["state"] == "OPEN"
    # Expire cooldown -> HALF_OPEN
    assert d._is_source_open("FeedA", t0 + 400.0) is False
    assert d._source_health["FeedA"]["state"] == "HALF_OPEN"
    # Probe fails with HTTP 429 -> MUST immediately re-trip to OPEN
    d._record_source_failure("FeedA", "HTTP 429 Too Many Requests", t0 + 401.0)
    assert d._source_health["FeedA"]["state"] == "OPEN"
    assert d._source_health["FeedA"]["cooldown_until_epoch"] >= t0 + 701.0

    # 4. Mixed consecutive errors (2x 500 + 1x 429, and 2x 429 + 1x 500) trip OPEN
    d._record_source_failure("FeedB", "Fetch error: HTTP Error 500", t0)
    d._record_source_failure("FeedB", "Fetch error: HTTP Error 500", t0 + 1)
    assert d._source_health["FeedB"]["state"] == "CLOSED"
    d._record_source_failure("FeedB", "HTTP 429 Too Many Requests", t0 + 2)
    assert d._source_health["FeedB"]["state"] == "OPEN"

    d._record_source_failure("FeedC", "HTTP 429 Too Many Requests", t0)
    d._record_source_failure("FeedC", "HTTP 429 Too Many Requests", t0 + 1)
    assert d._source_health["FeedC"]["state"] == "CLOSED"
    d._record_source_failure("FeedC", "Fetch error: HTTP Error 500", t0 + 2)
    assert d._source_health["FeedC"]["state"] == "OPEN"


def test_nl31_r2_policy_defensive_edge_guards(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Lens 1 Policy Caveats: _to_epoch_utc guards, check_live_emergency_exit None, monotonic TTL, V2 top-level keys."""
    import pandas as pd
    from user_data.modules import nl_v3_policy as pol

    # 1. _to_epoch_utc & classify_macro_context fail-neutral on bool, NaN, inf, pd.NaT, None
    for bad_ts in (True, False, float("nan"), float("inf"), float("-inf"), pd.NaT, None, ""):
        assert pol._to_epoch_utc(bad_ts) is None, f"Expected None for {bad_ts!r}"
        ctx = pol.classify_macro_context(bad_ts)
        assert ctx["window_code"] == pol.WINDOW_CODE_NONE
        assert ctx["window_state"] == pol.WINDOW_NONE
        assert ctx["last_event_type"] == "NONE"
        assert ctx["next_event_type"] == "NONE"
        assert ctx["is_pad_1h_6h"] is False

    # 2. check_live_emergency_exit safely guards None / bool spot_profit & None candle indicators
    halt_state = {
        "is_stale": False,
        "v35_asymmetric": {
            "systemic_halt": True,
            "global_long_block": True,
            "global_short_block": True,
            "pair_guards": {},
        },
    }
    assert pol.check_live_emergency_exit("BTC/USDT:USDT", False, None, 100.0, 105.0, 40.0, raw_state=halt_state) is None  # type: ignore[arg-type]
    assert pol.check_live_emergency_exit("BTC/USDT:USDT", False, True, 100.0, 105.0, 40.0, raw_state=halt_state) is None  # type: ignore[arg-type]

    bear_state = {
        "is_stale": False,
        "v35_asymmetric": {
            "systemic_halt": False,
            "global_long_block": True,
            "global_short_block": False,
            "pair_guards": {},
        },
    }
    assert pol.check_live_emergency_exit("BTC/USDT:USDT", False, -0.02, None, 105.0, 40.0, has_candle=True, raw_state=bear_state) is None  # type: ignore[arg-type]

    # 3. NLv3SentimentReader uses time.monotonic() for cache TTL and never serves past stale_cutoff_sec
    p = tmp_path / "mono_state.json"
    t_wall = 1_700_000_200.0
    t_mono = 5000.0
    # File timestamp is 175s old (5s left before 180s stale cutoff)
    p.write_text(json.dumps({"last_updated": t_wall - 175.0, "marker": "fresh"}), encoding="utf-8")

    monkeypatch.setattr(pol.time, "time", lambda: t_wall)
    monkeypatch.setattr(pol.time, "monotonic", lambda: t_mono)
    reader = pol.NLv3SentimentReader(cache_ttl_sec=15.0, stale_cutoff_sec=180.0)
    st1 = reader.get_raw_state(is_backtest=False, custom_path=str(p))
    assert st1.get("marker") == "fresh"

    # Advance 10s (< 15s cache TTL, but now 185s > 180s stale cutoff): MUST NOT serve stale cached entry!
    t_wall += 10.0
    t_mono += 10.0
    st2 = reader.get_raw_state(is_backtest=False, custom_path=str(p))
    assert st2.get("is_stale") is True

    # 4. resolve_asymmetric_guard V2 fallback honors top-level is_macro_blackout_active & is_macro_crash_alert
    g_blk = pol.resolve_asymmetric_guard({"is_stale": False, "is_macro_blackout_active": True}, "BTC/USDT:USDT")
    assert g_blk["systemic_halt"] is True
    assert g_blk["global_long_block"] is True
    assert g_blk["global_short_block"] is True

    g_crash = pol.resolve_asymmetric_guard({"is_stale": False, "is_macro_crash_alert": True}, "ETH/USDT:USDT")
    assert g_crash["systemic_halt"] is True
    assert g_crash["global_long_block"] is True
    assert g_crash["global_short_block"] is True


def test_nl31_upcoming_seasonal_and_news_rag_catalyst_radar() -> None:
    """Verify multi-event seasonal schedule, 2028+ fallback, and narrow-context News-RAG extractor."""
    from user_data.modules.macro_calendar import (
        build_upcoming_catalyst_radar,
        extract_upcoming_events_from_news,
        get_upcoming_macro_events,
    )

    now = datetime(2026, 12, 5, 12, 0, tzinfo=timezone.utc)

    # 1. Seasonal schedule returns FOMC (Dec 9), CPI (Dec 10), PPI (Dec 11), ECB (Dec 17), BOJ/PCE (Dec 18), OPTIONS (Dec 25)
    upcoming = get_upcoming_macro_events(now, limit=8, include_secondary=True, horizon_days=30)
    ev_types = [e["event_type"] for e in upcoming]
    assert ev_types[0] == "FOMC"
    assert "CPI" in ev_types
    assert "PPI" in ev_types
    assert "ECB" in ev_types
    assert "BOJ" in ev_types
    assert "PCE" in ev_types
    assert "OPTIONS" in ev_types

    # 2. 2028+ algorithmic fallback guarantees calendar NEVER goes empty after 2027
    future_2028 = datetime(2028, 3, 1, 0, 0, tzinfo=timezone.utc)
    up_2028 = get_upcoming_macro_events(future_2028, limit=6, include_secondary=True, horizon_days=40)
    types_2028 = [e["event_type"] for e in up_2028]
    assert "NFP" in types_2028
    assert "CPI" in types_2028
    assert "OPTIONS" in types_2028

    # 3. Narrow-context News-RAG extracts grounded future dates, deduplicates official FOMC, and rejects past/noise
    sample_articles = [
        {
            "source": "CoinDesk",
            "title": "SEC sets deadline for Solana spot ETF decision on Dec 15, 2026",
            "summary": "Traders watch the upcoming ETF ruling closely.",
            "link": "https://coindesk.example.com/sol-etf",
            "published_at": "2026-12-05T10:00:00Z",
        },
        {
            "source": "CNBC Markets",
            "title": "Fed Chair Powell testimony scheduled for next Tuesday on monetary policy",
            "summary": "Markets await Powell remarks ahead of the rate path.",
            "link": "https://cnbc.example.com/powell",
            "published_at": "2026-12-05T11:00:00Z",
        },
        {
            "source": "Reuters",
            "title": "Markets brace ahead of FOMC rate decision scheduled for Dec 9",
            "summary": "Federal Reserve policy meeting starts next week.",
            "link": "https://reuters.example.com/fomc",
            "published_at": "2026-12-05T11:30:00Z",
        },
        {
            # Historical date -> MUST be rejected
            "source": "Yahoo Finance Macro",
            "title": "US CPI inflation surprised markets on Nov 12, 2026",
            "summary": "Review of last month's CPI data.",
            "link": "https://yahoo.example.com/old-cpi",
            "published_at": "2026-12-05T09:00:00Z",
        },
        {
            # Domain filtered -> MUST be rejected
            "source": "CNBC Markets",
            "title": "Golf tournament scheduled for Dec 16",
            "summary": "",
            "domain_filtered": True,
            "published_at": "2026-12-05T09:00:00Z",
        },
    ]

    extracted = extract_upcoming_events_from_news(sample_articles, now)
    ext_types = {e["event_type"]: e for e in extracted}
    assert "ETF" in ext_types
    assert ext_types["ETF"]["timestamp_utc"].startswith("2026-12-15")
    assert ext_types["ETF"]["source_type"] == "NEWS_RAG"
    assert ext_types["ETF"]["confidence"] == "HIGH"
    assert "POWELL" in ext_types
    assert ext_types["POWELL"]["source_type"] == "NEWS_RAG"
    assert "CPI" not in ext_types  # historical Nov 12 rejected

    # 4. Unified radar merges without duplicating FOMC and upgrades FOMC news_mentions
    radar = build_upcoming_catalyst_radar(now, articles=sample_articles, limit=8)
    assert radar["news_extracted_count"] == 2  # ETF + POWELL
    fomc_entries = [e for e in radar["upcoming_events"] if e["event_type"] == "FOMC"]
    assert len(fomc_entries) == 1
    assert fomc_entries[0]["source_type"] == "CALENDAR"
    assert fomc_entries[0]["news_mentions"] >= 1
    assert any(e["event_type"] == "ETF" and e["source_type"] == "NEWS_RAG" for e in radar["upcoming_events"])




