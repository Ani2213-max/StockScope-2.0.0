import time

import pandas as pd
import pytest

from app import yahoo
from app.db import cache_get, cache_set, cache_get_stale, init_db, connect, current_version, MIGRATIONS
from app.providers import DataUnavailable, ProviderHub
import app.providers as providers


def test_migrations_are_idempotent_and_versioned():
    v1 = init_db()
    v2 = init_db()
    assert v1 == v2 == MIGRATIONS[-1][0]
    conn = connect()
    try:
        assert current_version(conn) == v1
        tables = {r["name"] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    finally:
        conn.close()
    assert {"cache", "watchlist", "analysis_snapshots", "portfolio_positions", "alerts", "scan_runs", "notifications", "devices"} <= tables


def test_cache_expiry_and_stale_read():
    cache_set("k", {"a": 1}, 60)
    assert cache_get("k") == {"a": 1}
    cache_set("old", {"a": 2}, -1)
    assert cache_get("old") is None


def test_stale_cache_survives_expiry():
    cache_set("s", {"a": 3}, -1)
    assert cache_get_stale("s") == {"a": 3}


CHART_META = {"gmtoffset": -18000, "currentTradingPeriod": {"regular": {"start": 1000, "end": 2000}, "pre": {"start": 500, "end": 1000}, "post": {"start": 2000, "end": 2500}}}


def test_session_status_windows():
    # 2026-01-07 is a Wednesday; use a time well inside windows
    base = 1767800000  # arbitrary Wednesday
    meta = {"gmtoffset": 0, "currentTradingPeriod": {"regular": {"start": base, "end": base + 100}, "pre": {"start": base - 100, "end": base}, "post": {"start": base + 100, "end": base + 200}}}
    from datetime import datetime, timezone
    assert datetime.fromtimestamp(base, timezone.utc).weekday() < 5
    assert yahoo.session_status(meta, base + 10) == "Open"
    assert yahoo.session_status(meta, base - 10) == "Pre-market"
    assert yahoo.session_status(meta, base + 150) == "After-hours"
    assert yahoo.session_status(meta, base + 999) == "Closed"


def test_quote_labels_never_say_live():
    now = time.time()
    open_q = yahoo.label_quote(100, 99, now - 30, "Open", "USD", "Yahoo")
    assert open_q["data_status"] == "delayed" and "live" not in open_q["delay_label"].lower() and "real-time" in open_q["delay_label"].lower()
    assert "not" in open_q["delay_label"].lower()
    stale = yahoo.label_quote(100, 99, now - 4 * 3600, "Open", "USD", "Yahoo")
    assert stale["data_status"] == "stale"
    closed = yahoo.label_quote(100, 99, now - 4 * 3600, "Closed", "USD", "Yahoo")
    assert closed["data_status"] == "last_close"
    unknown = yahoo.label_quote(100, 99, None, "Unknown", "USD", "Finnhub")
    assert unknown["data_status"] == "unknown" and unknown["as_of_utc"] is None
    canada = yahoo.label_quote(100, 99, now, "Open", "CAD", "Yahoo Finance", {"exchange": "Toronto Stock Exchange"})
    assert canada["data_status"] == "delayed" and "not confirmed" in canada["delay_label"].lower()
    verified = yahoo.label_quote(100, 99, now, "Open", "CAD", "Yahoo Finance",
                                  {"exchange": "Toronto Stock Exchange", "delay_seconds": 0})
    assert verified["data_status"] == "realtime"
    assert open_q["change_pct"] == pytest.approx(1.0101, abs=1e-3)
    for q in (open_q, stale, closed, unknown):
        assert q["provider"] and "live" not in q["delay_label"].lower().replace("not live", "")


def test_history_frame_parsing_and_adjustment():
    result = {"timestamp": [1700000000, 1700086400, 1700172800], "meta": {"gmtoffset": 0},
              "indicators": {"quote": [{"open": [1, 2, 3], "high": [2, 3, 4], "low": [0.5, 1, 2], "close": [1, 2, None], "volume": [10, 20, 30]}],
                             "adjclose": [{"adjclose": [0.5, 1.0, None]}]}}
    df = yahoo.history_frame(result)
    assert len(df) == 2                       # null close dropped
    assert df["Close"].iloc[-1] == pytest.approx(1.0)   # adjusted by factor 0.5
    assert df["Open"].iloc[0] == pytest.approx(0.5)


def test_http_retry_then_success(monkeypatch):
    calls = {"n": 0}

    class R:
        def __init__(self, code): self.status_code, self._c = code, code
        def json(self): return {"ok": True}
        def raise_for_status(self): pass

    class C:
        def __init__(self, *a, **k): pass
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def get(self, url, params=None):
            calls["n"] += 1
            return R(429 if calls["n"] < 3 else 200)

    monkeypatch.setattr(yahoo.httpx, "Client", C)
    monkeypatch.setattr(yahoo.time, "sleep", lambda s: None)
    assert yahoo.get_json("http://x") == {"ok": True}
    assert calls["n"] == 3


def test_http_gives_up_after_retries(monkeypatch):
    class C:
        def __init__(self, *a, **k): pass
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def get(self, url, params=None):
            raise yahoo.httpx.ConnectTimeout("t")
    monkeypatch.setattr(yahoo.httpx, "Client", C)
    monkeypatch.setattr(yahoo.time, "sleep", lambda s: None)
    with pytest.raises(yahoo.YahooError):
        yahoo.get_json("http://x", attempts=2)


def _frame(n=5):
    return pd.DataFrame({"Open": 1.0, "High": 2.0, "Low": 0.5, "Close": 1.5, "Volume": 10},
                        index=pd.Index([f"2026-01-0{i + 1}" for i in range(n)], name="Date"))


def test_provider_fallback_chain_and_stale_cache(monkeypatch):
    hub = ProviderHub()
    monkeypatch.setattr(hub, "_yfinance_history", lambda s, p: (_ for _ in ()).throw(DataUnavailable("rate limited")))
    monkeypatch.setattr(hub, "_yahoo_chart_history", lambda s, p: _frame())
    frame, source, stale = hub.get_history("ZZZ", "2y")
    assert source == "Yahoo Finance chart API" and not stale
    # now every live provider fails: last-known-good cache is used and flagged stale
    monkeypatch.setattr(hub, "_yahoo_chart_history", lambda s, p: (_ for _ in ()).throw(DataUnavailable("down")))
    monkeypatch.setattr(providers, "FINNHUB_API_KEY", "")
    frame, source, stale = hub.get_history("ZZZ", "2y")
    assert stale is True and "cache" in source.lower() and len(frame) == 5
    # no cache at all -> clear error
    with pytest.raises(DataUnavailable):
        hub.get_history("NEVERSEEN", "2y")


def test_yfinance_failure_trips_circuit_breaker(monkeypatch):
    hub = ProviderHub()
    import types, sys
    class T:
        def __init__(self, s): pass
        def history(self, **k): raise RuntimeError("Too Many Requests. Rate limited")
    monkeypatch.setitem(sys.modules, "yfinance", types.SimpleNamespace(Ticker=T))
    with pytest.raises(DataUnavailable):
        hub._yfinance_history("AAA", "1y")
    assert yahoo.breaker_open("yfinance")
    with pytest.raises(DataUnavailable) as e:
        hub._yfinance_history("BBB", "1y")
    assert "circuit" in str(e.value)


def test_quote_prefers_chart_with_timestamp(monkeypatch):
    hub = ProviderHub()
    monkeypatch.setattr(yahoo, "quote_from_chart", lambda s: yahoo.label_quote(10, 9, time.time(), "Open", "USD", "Yahoo Finance (chart API)"))
    q = hub.get_quote("QQQ")
    assert q["as_of_utc"] and q["market_session"] == "Open" and q["data_status"] == "delayed"


def test_normalize_fmp_stable_fundamentals():
    hub = ProviderHub()
    raw = {"profile": [{"companyName": "Example Corp", "sector": "Technology", "marketCap": 1_000_000_000, "beta": 1.2, "currency": "USD"}],
           "ratios": [{"priceEarningsRatioTTM": 24, "priceToBookRatioTTM": 4, "debtToEquityRatioTTM": 0.5, "grossProfitMarginTTM": 0.6,
                       "operatingProfitMarginTTM": 0.2, "netProfitMarginTTM": 0.15, "dividendYieldTTM": 0.01, "dividendPayoutRatioTTM": 0.25}],
           "key_metrics": [{"returnOnEquity": 0.2, "returnOnInvestedCapital": 0.12, "evToEBITDA": 15}],
           "income": [{"revenue": 120, "netIncome": 24}, {"revenue": 100, "netIncome": 20}], "cashflow": [{"freeCashFlow": 18}]}
    r = hub._normalize_fundamentals(raw)
    assert r["pe"] == 24 and r["roe"] == 0.2 and r["fcf"] == 18
    assert abs(r["revenue_growth"] - 0.2) < 1e-9
    assert hub._normalize_fundamentals({})["pe"] is None   # missing stays missing (None), never defaulted
