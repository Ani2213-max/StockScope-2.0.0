"""OMEGA research, smart money, 12 agents + Director, recommendation."""
from datetime import date, timedelta

from app.omega.agents import AGENT_NAMES, run_agents
from app.omega.core import Bar, technical_snapshot
from app.omega.recommendation import VERDICTS, build_report
from app.omega.research import (Finding, competitors_for, earnings_status,
                                filing_findings, insider_findings,
                                relative_strength, summarize_findings,
                                volume_anomaly)


def make_bars(n=260, start=50.0, drift=0.15, vol=1_000_000, end=date(2026, 12, 24)):
    bars, d, price = [], end, start
    dates = []
    while len(dates) < n:
        if d.weekday() < 5:
            dates.append(d)
        d -= timedelta(days=1)
    for i, dt in enumerate(reversed(dates)):
        price = start + drift * i
        bars.append(Bar(date=dt.isoformat(), open=price, high=price + 0.8,
                        low=price - 0.8, close=price + 0.2, volume=vol))
    return bars


def ctx_for(bars, **over):
    ctx = {"snapshot": technical_snapshot(bars), "bars_state": "ok",
           "fundamentals": {}, "findings": [], "sentiment": None,
           "earnings": {"days_since_last_earnings": 40},
           "benchmark_relative": {"excess_pct": 3.0, "window_sessions": 20},
           "sector_relative": {"excess_pct": 3.0, "window_sessions": 20},
           "competitors": competitors_for("NVDA"), "currency": "USD"}
    ctx.update(over)
    return ctx


# ---------------------------------------------------------------- research
def test_finding_rumor_discounted_vs_confirmed():
    rumor = Finding("social", "x", "StockTwits", None, 1.0, 1.0, 1.0, "rumor")
    confirmed = Finding("filing", "x", "SEC", None, 1.0, 1.0, 1.0, "confirmed")
    assert rumor.weighted_impact < confirmed.weighted_impact * 0.3


def test_insider_cluster_detection():
    today = date(2026, 12, 24)
    txns = [{"owner": f"Insider {i}", "role": "officer", "date": "2026-12-10",
             "code": "P", "shares": 5000, "price": 100, "value_usd": 500_000,
             "open_market": True} for i in range(3)]
    findings = insider_findings(txns, today=today)
    kinds = [f.kind for f in findings]
    assert "insider_cluster_buy" in kinds and kinds.count("insider_buy") == 3
    assert all(f.evidence_class == "confirmed" for f in findings)


def test_insider_grants_not_open_market_signal():
    txns = [{"owner": "A", "date": "2026-12-10", "code": "A", "shares": 100,
             "price": 0, "value_usd": None, "open_market": False}]
    assert insider_findings(txns, today=date(2026, 12, 24)) == []


def test_filing_findings_8k_severity_and_13f_stale():
    filings = [
        {"form": "8-K", "filed_date": "2026-12-20", "items": "4.02", "url": "u"},
        {"form": "13F-HR", "filed_date": "2026-11-14", "report_date": "2026-09-30", "url": "u"},
        {"form": "SC 13D", "filed_date": "2026-12-01", "url": "u"},
    ]
    findings = filing_findings(filings, today=date(2026, 12, 24))
    by_kind = {f.kind: f for f in findings}
    assert by_kind["filing_8k"].impact < -0.5          # restatement is severe
    assert by_kind["institutional_13f"].state == "stale"
    assert by_kind["institutional_13f"].impact == 0.0  # delayed != directional
    assert by_kind["activist_13d"].impact > 0


def test_volume_anomaly_and_relative_strength():
    bars = make_bars()
    bars[-1] = Bar(**{**bars[-1].to_dict(), "volume": 4_000_000})
    finding = volume_anomaly(bars)
    assert finding and finding.kind == "volume_anomaly"
    rel = relative_strength(bars, make_bars(drift=0.02))
    assert rel["excess_pct"] > 0
    assert relative_strength(bars[:5], bars)["state"] == "unavailable"


def test_competitors_unknown_unavailable_not_invented():
    assert competitors_for("NVDA")["peers"]
    unknown = competitors_for("ZZZZ")
    assert unknown["state"] == "unavailable" and unknown["peers"] == []


def test_earnings_analyst_unavailable_honest():
    status = earnings_status([{"form": "8-K", "items": "2.02",
                               "filed_date": "2026-11-20"}], today=date(2026, 12, 24))
    assert status["days_since_last_earnings"] == 34
    assert status["analyst_estimates"]["state"] == "unavailable"
    assert status["next_earnings_date"] is None


def test_summarize_states_distinct():
    assert summarize_findings([])["state"] == "unavailable"
    neutral = [Finding("macro", "x", "FRED", None, 0.5, 0.9, 0.0, "confirmed")]
    assert summarize_findings(neutral)["state"] == "neutral"
    negative = [Finding("filing_8k", "x", "SEC", None, 1.0, 1.0, -0.9, "confirmed")]
    assert summarize_findings(negative)["state"] == "negative"


# ------------------------------------------------------------------ agents
def test_twelve_agents_plus_director():
    result = run_agents(ctx_for(make_bars()))
    assert [a["name"] for a in result["agents"]] == AGENT_NAMES
    assert len(result["agents"]) == 12
    d = result["director"]
    assert d["agents_total"] == 12 and 0 <= d["coverage_pct"] <= 100
    assert d["adjusted_score"] is not None


def test_agents_unavailable_not_zero_when_no_data():
    ctx = ctx_for([], snapshot={"state": "unavailable", "bars": 0},
                  bars_state="unavailable", benchmark_relative={},
                  sector_relative={}, earnings={})
    result = run_agents(ctx)
    tech = next(a for a in result["agents"] if a["name"] == "Technical")
    assert tech["score"] is None and tech["state"] == "unavailable"
    assert result["director"]["coverage_pct"] < 50


def test_critical_review_challenges_overextension_and_stale():
    bars = make_bars(drift=0.9)  # steep run -> extended
    ctx = ctx_for(bars, bars_state="stale")
    result = run_agents(ctx)
    critical = next(a for a in result["agents"] if a["name"] == "CriticalReview")
    assert critical["score"] < 0
    assert any("STALE" in e for e in critical["evidence"])
    assert result["director"]["critical_challenges"]


def test_director_deterministic():
    ctx = ctx_for(make_bars())
    assert run_agents(ctx) == run_agents(ctx)


# ------------------------------------------------------------ recommendation
def test_report_uptrend_decisive_with_levels():
    ctx = ctx_for(make_bars())
    report = build_report("NVDA", ctx, run_agents(ctx))
    assert report["verdict"] in VERDICTS
    assert report["verdict"] != "INSUFFICIENT EVIDENCE"
    assert report["entry_zone"] and report["invalidation"] < report["price"]
    assert report["targets"]["target_1"] > report["price"]
    assert report["risk_reward_to_target1"] is not None
    assert report["holding_window_sessions"] == "5-10"
    probs = sum(s["probability"] for s in report["scenarios"])
    assert abs(probs - 1.0) < 0.01
    assert report["change_conditions"]


def test_report_insufficient_evidence_no_bars():
    ctx = ctx_for([], snapshot={"state": "unavailable", "bars": 0},
                  bars_state="unavailable", benchmark_relative={},
                  sector_relative={}, earnings={})
    report = build_report("ZZZZ", ctx, run_agents(ctx))
    assert report["verdict"] == "INSUFFICIENT EVIDENCE"
    assert report["entry_zone"] is None


def test_report_technical_only_labelled():
    ctx = ctx_for(make_bars(), fundamentals={})
    report = build_report("SHOP.TO", ctx, run_agents(ctx))
    assert report["technical_only"] is True
    assert report["valuation"]["state"] == "unavailable"


def test_report_downtrend_dont_buy_and_held_sell_trim():
    bars = make_bars(start=120.0, drift=-0.35)
    ctx = ctx_for(bars, benchmark_relative={"excess_pct": -8.0, "window_sessions": 20},
                  sector_relative={"excess_pct": -8.0, "window_sessions": 20})
    report = build_report("XYZ", ctx, run_agents(ctx))
    assert report["verdict"] == "DON'T BUY"
    held = build_report("XYZ", {**ctx, "position": {"shares": 10}}, run_agents(ctx))
    assert held["verdict"] in ("TRIM", "SELL", "HOLD")


def test_report_overextended_buy_the_dip_not_buy_now():
    bars = make_bars(drift=1.1)
    ctx = ctx_for(bars)
    report = build_report("NVDA", ctx, run_agents(ctx))
    if report["overextended"]:
        assert report["verdict"] != "BUY NOW"
