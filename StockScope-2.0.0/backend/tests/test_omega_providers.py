"""OMEGA provider layer: normalization, failover, 403/429/outage simulation,
stale, holiday, FX, token bucket, circuit breaker, backoff, dedupe, restart."""
import json
import random
import threading
import time
from datetime import datetime, timezone

import pytest

from app.omega.core import (DataState, ProviderError, assert_no_proxy,
                            bar_staleness, is_proxy_url, session_state,
                            validate_ticker)
from app.omega.providers import (OmegaProviderHub, RawResponse, parse_fred_csv,
                                 parse_form4_xml, parse_frankfurter,
                                 parse_sec_submissions, parse_stocktwits,
                                 parse_stooq_csv, parse_treasury,
                                 parse_yahoo_chart, stooq_symbol,
                                 unavailable_source)
from app.omega.resilience import (CircuitBreaker, HealthRegistry,
                                  InFlightDedupe, ResilientCaller, TTLCache,
                                  TokenBucket, backoff_delays)


def yahoo_payload(n=80, start=100.0, drift=0.4):
    ts, closes = [], []
    base = datetime(2026, 9, 1, tzinfo=timezone.utc).timestamp()
    for i in range(n):
        ts.append(int(base + i * 86400))
        closes.append(start + drift * i)
    return {"chart": {"result": [{
        "meta": {"regularMarketPrice": closes[-1], "chartPreviousClose": closes[-2],
                 "currency": "USD", "exchangeName": "NMS",
                 "regularMarketTime": ts[-1]},
        "timestamp": ts,
        "indicators": {"quote": [{"open": closes, "high": [c + 1 for c in closes],
                                  "low": [c - 1 for c in closes], "close": closes,
                                  "volume": [1_000_000] * n}],
                       "adjclose": [{"adjclose": closes}]}}], "error": None}}


STOOQ_CSV = "Date,Open,High,Low,Close,Volume\n" + "\n".join(
    f"2026-11-{d:02d},{100+d},{102+d},{99+d},{101+d},500000" for d in range(1, 29))


def transport_factory(routes):
    """routes: substring -> RawResponse or callable or Exception"""
    calls = []
    def transport(url, headers, params, timeout):
        calls.append(url)
        for key, val in routes.items():
            if key in url:
                if isinstance(val, Exception):
                    raise val
                return val() if callable(val) else val
        return RawResponse(404, {}, "not found")
    transport.calls = calls
    return transport


# ------------------------------------------------------------------ ticker
@pytest.mark.parametrize("raw,expected", [("aapl", "AAPL"), ("SHOP.TO", "SHOP.TO"),
                                          ("BRK.B", "BRK.B"), ("TD.TO", "TD.TO")])
def test_validate_ticker_ok(raw, expected):
    assert validate_ticker(raw) == expected


@pytest.mark.parametrize("bad", ["", "  ", "AA PL", "../etc/passwd", "AAPL;DROP",
                                 "http://evil.com", "TOOLONGTICKERX", "AAPL.XYZ",
                                 "123", None, 42, "AAPL\nNVDA"])
def test_validate_ticker_invalid(bad):
    with pytest.raises(ValueError):
        validate_ticker(bad)


def test_no_cors_proxies():
    assert is_proxy_url("https://corsproxy.io/?https://example.com")
    with pytest.raises(ValueError):
        assert_no_proxy("https://api.allorigins.win/raw?url=x")
    assert_no_proxy("https://query1.finance.yahoo.com/v8/finance/chart/NVDA")


# ---------------------------------------------------------------- calendar
def test_holiday_2026_12_28_ca_closed_us_open():
    when = datetime(2026, 12, 28, 15, 0, tzinfo=timezone.utc)  # 10:00 Toronto
    assert session_state("CA", when)["reason"] == "holiday"
    assert session_state("US", when)["open"] is True


def test_weekend_and_early_close():
    sat = datetime(2026, 12, 26, 15, 0, tzinfo=timezone.utc)
    assert session_state("US", sat)["reason"] == "weekend"
    # Dec 24 2026 early close 13:00 Toronto = 18:00 UTC; 19:00 UTC is after
    assert session_state("US", datetime(2026, 12, 24, 19, 0, tzinfo=timezone.utc))["open"] is False
    assert session_state("US", datetime(2026, 12, 24, 16, 0, tzinfo=timezone.utc))["open"] is True


def test_bar_staleness_weekend_not_stale_missing_session_stale():
    sun = datetime(2026, 12, 27, 15, 0, tzinfo=timezone.utc)
    assert bar_staleness("US", "2026-12-24", sun)["state"] == "ok"  # 25th holiday
    wed = datetime(2026, 12, 30, 20, 0, tzinfo=timezone.utc)
    stale = bar_staleness("US", "2026-12-24", wed)
    assert stale["state"] == "stale" and stale["sessions_behind"] >= 2


# -------------------------------------------------------------- normalization
def test_parse_yahoo_and_stooq():
    bars, meta = parse_yahoo_chart(yahoo_payload(), "NVDA")
    assert len(bars) == 80 and bars[-1].close > bars[0].close and meta["currency"] == "USD"
    bars = parse_stooq_csv(STOOQ_CSV, "AAPL")
    assert len(bars) == 28 and bars[0].date == "2026-11-01"
    with pytest.raises(ProviderError):
        parse_stooq_csv("No data", "ZZZZ")
    assert stooq_symbol("SHOP.TO") == "shop.to"
    assert stooq_symbol("NVDA") == "nvda.us"


def test_parse_sec_submissions_13f_delayed_label():
    payload = {"cik": 1045810, "filings": {"recent": {
        "form": ["8-K", "4", "13F-HR", "SC 13D"],
        "filingDate": ["2026-12-20", "2026-12-19", "2026-11-14", "2026-12-01"],
        "reportDate": ["2026-12-20", "", "2026-09-30", ""],
        "accessionNumber": ["0001-26-000001"] * 4,
        "primaryDocument": ["a.htm", "b.xml", "c.htm", "d.htm"],
        "items": ["2.02,7.01", "", "", ""]}}}
    filings = parse_sec_submissions(payload)
    by_form = {f["form"]: f for f in filings}
    assert by_form["13F-HR"]["delayed"] is True
    assert "45 days" in by_form["13F-HR"]["delay_note"]
    assert by_form["8-K"]["items"] == "2.02,7.01"
    assert by_form["8-K"]["url"].startswith("https://www.sec.gov/Archives/")


FORM4_XML = """<?xml version="1.0"?>
<ownershipDocument>
 <reportingOwner><reportingOwnerId><rptOwnerName>DOE JANE</rptOwnerName></reportingOwnerId>
 <reportingOwnerRelationship><isOfficer>1</isOfficer><officerTitle>CEO</officerTitle>
 </reportingOwnerRelationship></reportingOwner>
 <nonDerivativeTable><nonDerivativeTransaction>
  <securityTitle><value>Common Stock</value></securityTitle>
  <transactionDate><value>2026-12-18</value></transactionDate>
  <transactionCoding><transactionCode>P</transactionCode></transactionCoding>
  <transactionAmounts>
   <transactionShares><value>10000</value></transactionShares>
   <transactionPricePerShare><value>150.0</value></transactionPricePerShare>
   <transactionAcquiredDisposedCode><value>A</value></transactionAcquiredDisposedCode>
  </transactionAmounts>
 </nonDerivativeTransaction></nonDerivativeTable>
</ownershipDocument>"""


def test_parse_form4():
    txns = parse_form4_xml(FORM4_XML)
    assert txns[0]["owner"] == "DOE JANE" and txns[0]["code"] == "P"
    assert txns[0]["value_usd"] == 1_500_000 and txns[0]["open_market"] is True
    assert "CEO" in txns[0]["role"]


def test_parse_stocktwits_neutral_vs_unavailable():
    payload = {"messages": [
        {"id": 1, "created_at": "x", "body": "hi",
         "entities": {"sentiment": {"basic": "Bullish"}}},
        {"id": 2, "created_at": "x", "body": "hi",
         "entities": {"sentiment": {"basic": "Bearish"}}}]}
    out = parse_stocktwits(payload, "NVDA")
    assert out["bullish_pct_of_tagged"] == 50.0 and out["state"] == "neutral"
    assert parse_stocktwits({"messages": []}, "NVDA")["state"] == "unavailable"


def test_parse_fx_treasury_fred():
    fx = parse_frankfurter({"base": "USD", "date": "2026-12-24", "rates": {"CAD": 1.36}})
    assert fx["rates"]["CAD"] == 1.36
    rows = parse_treasury({"data": [{"record_date": "2026-11-30",
                                     "security_desc": "Treasury Bonds",
                                     "avg_interest_rate_amt": "3.1"}]})
    assert rows[0]["avg_rate_pct"] == 3.1
    fred = parse_fred_csv("DATE,DGS10\n2026-12-22,4.10\n2026-12-23,.\n2026-12-24,4.15\n", "DGS10")
    assert fred["latest"]["value"] == 4.15 and fred["change"] == pytest.approx(0.05)


def test_unavailable_sources_honest():
    for name in ("sedar_plus", "reddit", "x_twitter", "options_flow"):
        env = unavailable_source(name)
        assert env.state == DataState.UNAVAILABLE and env.data is None
        assert env.error["kind"] == "not_available_free"


# ------------------------------------------------------------------ failover
def test_failover_yahoo_429_to_stooq():
    transport = transport_factory({
        "yahoo": RawResponse(429, {"Retry-After": "1"}, "rate limited"),
        "stooq": RawResponse(200, {}, STOOQ_CSV)})
    hub = OmegaProviderHub(transport=transport)
    env = hub.get_bars("AAPL", "6mo")
    assert env.provider == "stooq" and env.data
    assert any("failover" in n for n in env.notes)


def test_outage_all_providers_unavailable_not_neutral():
    transport = transport_factory({
        "yahoo": RawResponse(503, {}, "down"),
        "stooq": ProviderError("transport", "network", "dns fail", retryable=True)})
    hub = OmegaProviderHub(transport=transport)
    env = hub.get_bars("AAPL", "6mo")
    assert env.state == DataState.UNAVAILABLE and env.data is None
    assert len(env.error["errors"]) == 2


def test_403_opens_circuit_and_health_records():
    transport = transport_factory({"yahoo": RawResponse(403, {}, "forbidden"),
                                   "stooq": RawResponse(200, {}, STOOQ_CSV)})
    hub = OmegaProviderHub(transport=transport)
    hub.get_bars("AAPL", "6mo")
    health = hub.health_snapshot()["providers"]
    assert health["yahoo"]["failures"] >= 1
    assert health["yahoo"]["circuit"] == "open"
    assert health["stooq"]["successes"] >= 1


def test_stale_cache_fallback_labelled():
    clock = [1000.0]
    cache = TTLCache(clock=lambda: clock[0])
    ok = transport_factory({"yahoo": RawResponse(200, {}, json.dumps(yahoo_payload()))})
    hub = OmegaProviderHub(transport=ok, cache=cache)
    first = hub.get_bars("NVDA", "6mo")
    assert first.data
    clock[0] += 7200  # expire TTL
    hub.transport = transport_factory({"yahoo": RawResponse(503, {}, "down"),
                                       "stooq": RawResponse(503, {}, "down")})
    hub.yahoo.transport = hub.transport
    hub.stooq.transport = hub.transport
    for caller in hub._callers.values():
        caller.breaker = CircuitBreaker()
    env = hub.get_bars("NVDA", "6mo")
    assert env.state == DataState.STALE and env.data
    assert any("stale" in n or "cache aged" in n for n in env.notes)


def test_cache_restart_persistence(tmp_path):
    path = tmp_path / "cache.json"
    cache = TTLCache(disk_path=path)
    cache.set("k", {"v": 1}, ttl_s=3600)
    reloaded = TTLCache(disk_path=path)  # simulated restart
    assert reloaded.get("k") == {"v": 1}


# ---------------------------------------------------------------- resilience
def test_token_bucket():
    now = [0.0]
    bucket = TokenBucket(rate_per_s=1.0, burst=2, clock=lambda: now[0])
    assert bucket.try_acquire() and bucket.try_acquire()
    assert not bucket.try_acquire()
    now[0] += 1.0
    assert bucket.try_acquire()


def test_circuit_breaker_half_open():
    now = [0.0]
    breaker = CircuitBreaker(fail_threshold=2, cooldown_s=60, clock=lambda: now[0])
    breaker.record_failure(); breaker.record_failure()
    assert not breaker.allow()
    now[0] += 61
    assert breaker.allow() and breaker.state == "half_open"
    breaker.record_success()
    assert breaker.state == "closed"


def test_backoff_jitter_bounds():
    delays = backoff_delays(5, base_s=0.5, cap_s=4, rng=random.Random(7))
    assert len(delays) == 4
    assert all(0 <= d <= min(4, 0.5 * 2 ** i) for i, d in enumerate(delays))


def test_dedupe_in_flight():
    dedupe = InFlightDedupe()
    calls = []
    def slow():
        calls.append(1)
        time.sleep(0.15)
        return 42
    results = []
    threads = [threading.Thread(target=lambda: results.append(dedupe.run("k", slow)))
               for _ in range(5)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert results == [42] * 5 and len(calls) == 1 and dedupe.deduped == 4


def test_resilient_caller_retries_then_succeeds():
    attempts = [0]
    def flaky():
        attempts[0] += 1
        if attempts[0] < 3:
            raise ProviderError("yahoo", "http_503", "down", retryable=True)
        return "ok"
    caller = ResilientCaller("yahoo", TokenBucket(10, burst=10), CircuitBreaker(),
                             HealthRegistry(), attempts=3, sleep=lambda s: None)
    assert caller.call(flaky) == "ok" and attempts[0] == 3


def test_resilient_caller_local_rate_limit():
    caller = ResilientCaller("yahoo", TokenBucket(0.001, burst=0), CircuitBreaker(),
                             HealthRegistry(), sleep=lambda s: None)
    # burst=0 -> capacity max(1, int(rate))=1 via constructor default logic? force empty:
    caller.bucket.tokens = 0
    with pytest.raises(ProviderError) as exc:
        caller.call(lambda: "never")
    assert exc.value.kind == "rate_limited_local"
