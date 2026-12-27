"""OMEGA scanner, financial profile, alerts/scheduler, portfolio, FX."""
from datetime import date, datetime, timedelta, timezone

import pytest

from app.omega.alerts import (AlertEngine, AlertRule, ScheduleSpec, due_runs,
                              next_run, run_due)
from app.omega.core import Bar
from app.omega.profile import (future_value_monthly, position_size,
                               realism_report, required_annual_return_pct)
from app.omega.scanner import WEIGHTS, scan, score_bars
from tests.test_omega_research_agents import make_bars


# ----------------------------------------------------------------- scanner
def test_scanner_transparent_ranking():
    data = {"NVDA": make_bars(drift=0.4), "AAPL": make_bars(drift=0.05),
            "INTC": make_bars(start=120.0, drift=-0.3)}
    out = scan("US", lambda t: data.get(t), universe=list(data))
    assert out["weights"] == WEIGHTS
    assert out["ranked"][0]["ticker"] == "NVDA"
    assert out["ranked"][-1]["ticker"] == "INTC"
    row = out["ranked"][0]
    # score re-derivable by hand from published factors/weights
    manual = sum(row["factors"][k] * WEIGHTS[k] for k in WEIGHTS)
    assert abs(manual - row["score"]) < 0.05


def test_scanner_unavailable_tickers_listed_not_dropped():
    out = scan("CA", lambda t: None, universe=["SHOP.TO", "TD.TO"])
    assert out["ranked"] == [] and len(out["unavailable"]) == 2
    with pytest.raises(ValueError):
        scan("EU", lambda t: None)


def test_score_bars_thin_history_unavailable():
    assert score_bars("NVDA", make_bars(n=30))["state"] == "unavailable"


# ----------------------------------------------------------------- profile
def test_future_value_and_required_return():
    assert future_value_monthly(1000, 10, 0) == 120_000
    assert future_value_monthly(500, 10, 7) > 60_000
    req = required_annual_return_pct(750, 10, 129_814)
    assert req == pytest.approx(7.0, abs=0.3)
    assert required_annual_return_pct(500, 5, 10_000_000) is None


def test_realism_report_500_to_1000():
    for monthly in (500, 1000):
        out = realism_report(monthly, 10, target_cad=500_000)
        assert out["total_contributed_cad"] == monthly * 120
        assert "unrealistic" in out["verdict"] or "aggressive" in out["verdict"]
        assert "Not recommended" in out["leverage"]


def test_position_size_risk_cap_and_fx():
    out = position_size(20_000, 100, 92, "USD", fx_usdcad=1.36, risk_pct=1.0)
    assert out["shares"] == 18 and out["capped_by"] == "risk"
    assert out["risk_if_invalidated_cad"] <= 200
    assert out["fx_rate_used"] > 1.36  # spread included
    cad = position_size(20_000, 50, 45, "CAD", risk_pct=1.0)
    assert cad["shares"] == 40 and cad["fx_rate_used"] is None


def test_position_size_fx_unavailable_and_invalid():
    assert position_size(20_000, 100, 92, "USD", fx_usdcad=None)["state"] == "unavailable"
    with pytest.raises(ValueError):
        position_size(20_000, 100, 105, "CAD")  # invalidation above entry


# ------------------------------------------------------------------ alerts
def test_alert_crossing_only_no_spam_and_cooldown():
    engine = AlertEngine()
    engine.add_rule(AlertRule("r1", "NVDA", "price_above", 150, cooldown_minutes=60))
    t0 = datetime(2026, 12, 24, 15, 0, tzinfo=timezone.utc)
    assert engine.evaluate({"NVDA": {"price": 140}}, now=t0) == []       # baseline
    fired = engine.evaluate({"NVDA": {"price": 155}}, now=t0 + timedelta(minutes=5))
    assert len(fired) == 1
    # stays above: no crossing, no repeat
    assert engine.evaluate({"NVDA": {"price": 160}}, now=t0 + timedelta(minutes=10)) == []
    # dips and re-crosses inside cooldown: suppressed
    engine.evaluate({"NVDA": {"price": 145}}, now=t0 + timedelta(minutes=15))
    assert engine.evaluate({"NVDA": {"price": 156}}, now=t0 + timedelta(minutes=20)) == []


def test_alert_pct_move_dedupe_per_day_and_verdict_change():
    engine = AlertEngine()
    engine.add_rule(AlertRule("r2", "TSLA", "pct_move_day", 5, cooldown_minutes=30))
    engine.add_rule(AlertRule("r3", "TSLA", "verdict_change", 0, cooldown_minutes=30))
    t0 = datetime(2026, 12, 24, 15, 0, tzinfo=timezone.utc)
    first = engine.evaluate({"TSLA": {"change_pct": 6.2, "verdict": "HOLD"}}, now=t0)
    assert len(first) == 1
    again = engine.evaluate({"TSLA": {"change_pct": 7.0, "verdict": "BUY NOW"}},
                            now=t0 + timedelta(hours=2))
    kinds = [e.kind for e in again]
    assert "verdict_change" in kinds and "pct_move_day" not in kinds  # deduped today


def test_alert_restart_persistence(tmp_path):
    path = tmp_path / "alerts.json"
    engine = AlertEngine(state_path=path)
    engine.add_rule(AlertRule("r1", "NVDA", "price_above", 150, cooldown_minutes=60))
    t0 = datetime(2026, 12, 24, 15, 0, tzinfo=timezone.utc)
    engine.evaluate({"NVDA": {"price": 140}}, now=t0)
    engine.evaluate({"NVDA": {"price": 155}}, now=t0 + timedelta(minutes=5))
    restarted = AlertEngine(state_path=path)  # simulated restart
    assert "r1" in restarted.rules and len(restarted.history) == 1
    # baseline survived restart: still above threshold -> no re-fire
    assert restarted.evaluate({"NVDA": {"price": 160}},
                              now=t0 + timedelta(minutes=30)) == []


def test_scheduler_holiday_aware_and_honest_not_hosted():
    spec = ScheduleSpec()
    # 2026-12-28: CA holiday, US open -> morning brief still due (US)
    monday = datetime(2026, 12, 28, 13, 30, tzinfo=timezone.utc)  # 08:30 Toronto
    due = due_runs(spec, monday)
    assert any(j["job"] == "morning_brief" for j in due)
    assert due[0]["markets_open"] == ["US"]
    # Christmas: both closed -> nothing due
    christmas = datetime(2026, 12, 25, 13, 30, tzinfo=timezone.utc)
    assert due_runs(spec, christmas) == []
    assert next_run(spec, christmas).date() == date(2026, 12, 28)
    out = run_due(spec, monday, None, lambda job: f"ran {job}")
    assert out["hosted"] is False and out["due_count"] >= 1
