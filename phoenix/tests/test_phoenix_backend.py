import sys, pathlib
sys.path.insert(0, str(pathlib.Path(__file__).parent.parent / "backend"))
from phoenix.engine import decide, sentinel, oracle_scenarios
from phoenix.ledger import append, verify, champion_challenger
from phoenix.paper import paper_trade, vault_realism
from phoenix.scheduler import due_jobs
from phoenix.security import scan_payload, RateBudget
from phoenix.strategies import STRATEGIES
from datetime import datetime

def test_default_no_qualifying_missing_data():
    assert decide()["verdict"] == "NO QUALIFYING OPPORTUNITY"
def test_sentinel_vetoes():
    assert sentinel(90, 20, 200)["veto"] and sentinel(90, 90, 200, kill_switch=True)["veto"]
    assert sentinel(90, 90, 200, stale=True)["veto"]
def test_paper_candidate_only():
    d = decide(80, 85, 250, linked_score=70)
    assert d["verdict"] == "PAPER CANDIDATE — UNTESTED" and "UNTESTED" in d["banner"]
def test_oracle_refuses_bad_levels():
    assert oracle_scenarios(100, 110, 120) is None
    assert oracle_scenarios(100, 90, 120)["reward_risk"] == 2.0
def test_strategies_honest():
    assert STRATEGIES[0]["status"] == "FAILED VALIDATION"
def test_ledger_chain_and_tamper():
    l = append([], "aapl", "NO QUALIFYING OPPORTUNITY", 40, ts="2026-12-27")
    l = append(l, "SHOP.TO", "PAPER CANDIDATE — UNTESTED", 80, ts="2026-12-27")
    assert verify(l)["ok"]
    bad = [dict(x) for x in l]; bad[0]["score"] = 99
    assert not verify(bad)["ok"]
    assert "30" in champion_challenger(l)["note"]
def test_paper_costs_fx_and_overcash():
    b = paper_trade(1000, 100, 2, currency="USD", fee_cad=1)
    assert b["ok"] and b["total_cad"] > 272
    assert not paper_trade(10, 100, 1)["ok"]
def test_vault_realism():
    v = vault_realism(750, 100, 12); assert v["contributed_cad"] == 1950
def test_scheduler_weekday_morning():
    assert "morning_briefing_email" in due_jobs(datetime(2026, 12, 28, 8, 2))  # Monday
    assert due_jobs(datetime(2026, 12, 27, 8, 2)) == []  # Sunday
def test_security_and_rate_limit():
    assert scan_payload("hello")["ok"] and not scan_payload("api_key=xyz")["ok"]
    rb = RateBudget(per_minute=2); rb.record("r", 100); rb.record("r", 101)
    assert not rb.allow("r", 102) and rb.allow("r", 102, priority=True)
    rb.record("r", 103, status=429); assert not rb.allow("r", 200)
def test_mobile_contract():
    html = (pathlib.Path(__file__).parent.parent / "docs" / "index.html").read_text()
    for needle in ["EXPERIMENTAL", "NO QUALIFYING", "safe-area-inset", "manifest.webmanifest",
                   "GALAXY HOME", "CHRONOS", "SENTINEL", "phoenix=0"]:
        assert needle in html, needle
