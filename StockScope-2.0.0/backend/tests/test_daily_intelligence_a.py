"""Daily Intelligence slice A regression tests against the real backend.

Covers: 13F units (modern USD vs legacy thousands vs unknown quarantine),
reconcile-before-filtering, verified issuer attribution (Apple Inc vs Apple
Hospitality REIT), exact tick-rounded decision zone bounds, stale snapshot
gate, immutable saved-revision helpers, sentiment negation/freshness/repost
rules, the research.js exact verdict state map, and fly.toml alignment.
All fixtures synthetic; no network.
"""
import pathlib
import shutil
import subprocess
from datetime import datetime, timedelta, timezone
from decimal import Decimal

import pytest

from app import decision, sentiment, smart_money
from app.decision import (actionable_gate, compare_setup_revision,
                          freeze_setup_revision, rounded_zone, verdict_state,
                          zone_state)
from app.sentiment import classify_headline, keyword_sentiment, score_headlines
from app.smart_money import (classify_13f_unit, issuer_matches, match_security,
                             normalize_13f_value, parse_info_table,
                             reconcile_13f_holdings, resolve_attribution)

NOW = datetime(2026, 12, 26, 12, 0, tzinfo=timezone.utc)
BACKEND = pathlib.Path(__file__).resolve().parent.parent

SAMPLE_XML = """<?xml version="1.0" encoding="UTF-8"?>
<informationTable xmlns="http://www.sec.gov/edgar/document/thirteenf/informationtable">
  <infoTable>
    <nameOfIssuer>APPLE INC</nameOfIssuer><titleOfClass>COM</titleOfClass>
    <cusip>037833100</cusip><value>150000</value>
    <shrsOrPrnAmt><sshPrnamt>1000000</sshPrnamt><sshPrnamtType>SH</sshPrnamtType></shrsOrPrnAmt>
  </infoTable>
  <infoTable>
    <nameOfIssuer>APPLE INC</nameOfIssuer><titleOfClass>COM</titleOfClass>
    <cusip>037833100</cusip><value>50000</value>
    <shrsOrPrnAmt><sshPrnamt>300000</sshPrnamt><sshPrnamtType>SH</sshPrnamtType></shrsOrPrnAmt>
  </infoTable>
  <infoTable>
    <nameOfIssuer>APPLE INC</nameOfIssuer><titleOfClass>CALL</titleOfClass>
    <cusip>037833100</cusip><value>25000</value><putCall>CALL</putCall>
    <shrsOrPrnAmt><sshPrnamt>200000</sshPrnamt><sshPrnamtType>SH</sshPrnamtType></shrsOrPrnAmt>
  </infoTable>
  <infoTable>
    <nameOfIssuer>APPLE HOSPITALITY REIT INC</nameOfIssuer><titleOfClass>COM</titleOfClass>
    <cusip>03784Y200</cusip><value>40000</value>
    <shrsOrPrnAmt><sshPrnamt>2000000</sshPrnamt><sshPrnamtType>SH</sshPrnamtType></shrsOrPrnAmt>
  </infoTable>
</informationTable>
"""


# --- 1. 13F units -----------------------------------------------------------
ROWS = [{"raw_value": 150000, "instrument_type": "common"},
        {"raw_value": 50000, "instrument_type": "common"}]


def test_13f_modern_fixture_200k_not_200m():
    r = reconcile_13f_holdings(ROWS, filed_date="2024-02-14",
                               report_date="2023-12-31", declared_total_raw=200000)
    assert r["total_all_usd"] == Decimal(200000)
    assert r["unit"] == "usd" and r["reconciles"] is True


def test_13f_legacy_fixture_200m():
    r = reconcile_13f_holdings(ROWS, filed_date="2022-11-14",
                               report_date="2022-09-30", declared_total_raw=200000)
    assert r["total_all_usd"] == Decimal(200_000_000)
    assert r["unit"] == "usd_thousands" and r["reconciles"] is True


def test_13f_q4_2022_filed_on_amended_form_is_dollars():
    n = normalize_13f_value(150000, filed_date="2023-02-14", report_date="2022-12-31")
    assert n["value_usd"] == Decimal(150000) and n["raw"] == Decimal(150000)
    assert n["unit"] == "usd" and not n["quarantined"]


def test_13f_unknown_unit_quarantined_never_guessed():
    for kw in ({}, {"report_date": "2022-09-30"}, {"declared_unit": "widgets"},
               {"filed_date": "2022-01-01", "report_date": "2023-06-30"}):
        n = normalize_13f_value(150000, **kw)
        assert n["quarantined"] and n["value_usd"] is None, kw
    assert classify_13f_unit()["quarantined"]


def test_13f_reconcile_before_filtering_includes_options_and_debt():
    rows = ROWS + [{"raw_value": 30000, "put_call": "Put", "instrument_type": "option_put"},
                   {"raw_value": 20000, "instrument_type": "debt"}]
    r = reconcile_13f_holdings(rows, filed_date="2024-02-14", declared_total_raw=250000)
    assert r["total_all_usd"] == Decimal(250000) and r["reconciles"] is True
    assert r["total_common_equity_usd"] == Decimal(200000)
    bad = reconcile_13f_holdings(ROWS, filed_date="2024-02-14", declared_total_raw=999999)
    assert bad["reconciles"] is False


def test_parse_info_table_modern_units_raw_preserved_options_reconciled():
    rows = parse_info_table(SAMPLE_XML, filed_date="2024-02-14",
                            report_date="2023-12-31", declared_total_raw=265000)
    assert set(rows) == {"037833100", "03784Y200"}  # options filtered after reconcile
    aapl = rows["037833100"]
    assert aapl["value_usd"] == Decimal(200000)  # modern dollars, not 200M
    assert aapl["raw_value"] == 200000 and aapl["unit"] == "usd"
    assert aapl["shares"] == 1_300_000 and isinstance(aapl["shares"], int)
    rec = rows.reconciliation
    assert rec["total_all_usd"] == Decimal(265000)  # incl. 25k call option
    assert rec["total_common_equity_usd"] == Decimal(240000)
    assert rec["reconciles"] is True and rec["quarantined_count"] == 0


def test_parse_info_table_legacy_units():
    rows = parse_info_table(SAMPLE_XML, filed_date="2022-11-14",
                            report_date="2022-09-30")
    assert rows["037833100"]["value_usd"] == Decimal(200_000_000)
    assert rows["037833100"]["unit"] == "usd_thousands"


def test_parse_info_table_unknown_unit_quarantined_row_surfaced():
    rows = parse_info_table(SAMPLE_XML, report_date="2022-09-30")  # ambiguous form version
    aapl = rows["037833100"]
    assert aapl["quarantined"] is True and aapl["value_usd"] is None
    assert aapl["raw_value"] == 200000  # raw preserved, never guessed
    assert rows.reconciliation["quarantined_count"] == 4
    assert rows.reconciliation["total_all_usd"] == Decimal(0)


# --- 2. Issuer matching ------------------------------------------------------
APPLE = {"issuer_name": "Apple Inc", "cik": "0000320193", "cusip": "037833100",
         "ticker": "AAPL", "venue": "NASDAQ", "share_class": "common",
         "instrument_type": "common"}
APPLE_REIT = {"issuer_name": "Apple Hospitality REIT Inc", "cik": "0001418121",
              "cusip": "03784Y200", "ticker": "APLE", "venue": "NYSE",
              "share_class": "common", "instrument_type": "common"}


def test_apple_inc_never_matches_apple_hospitality_reit():
    assert not issuer_matches("Apple Inc.", "APPLE HOSPITALITY REIT INC")
    assert issuer_matches("Apple Inc.", "APPLE INC")
    m = match_security(APPLE, APPLE_REIT)
    assert m["status"] == "no_match" and not m["attribution_allowed"]
    m2 = match_security({"issuer_name": "Apple Inc"},
                        {"issuer_name": "APPLE HOSPITALITY REIT INC"})
    assert not m2["attribution_allowed"]


def test_verified_cusip_and_cik_match_fuzzy_suggestion_only():
    assert match_security(APPLE, dict(APPLE))["matched_on"] == "cusip"
    no_cusip = {k: v for k, v in APPLE.items() if k != "cusip"}
    assert match_security(no_cusip, dict(no_cusip))["matched_on"] == "cik"
    fuzzy = match_security({"issuer_name": "Apple Inc"},
                           {"issuer_name": "Apple Incorporated"})
    assert fuzzy["status"] == "suggestion_only" and not fuzzy["attribution_allowed"]


def test_instrument_and_class_kept_distinct():
    for variant in ({"instrument_type": "option_call"}, {"instrument_type": "debt"},
                    {"instrument_type": "adr"}, {"instrument_type": "cdr"},
                    {"share_class": "B"}):
        m = match_security(APPLE, {**APPLE, **variant})
        assert m["status"] == "no_match" and not m["attribution_allowed"], variant


def test_ticker_venue_without_class_is_ambiguous_and_ambiguity_suppresses():
    t = {"ticker": "SHOP", "venue": "TSX", "instrument_type": "common"}
    assert match_security(t, dict(t))["status"] == "ambiguous"
    assert match_security({**t, "share_class": "A"},
                          {**t, "share_class": "A"})["attribution_allowed"]
    target = {k: v for k, v in APPLE.items() if k != "cusip"}
    r = resolve_attribution(target, [APPLE, {**APPLE, "cusip": "999999999"}])
    assert r["status"] == "ambiguous" and not r["attribution_allowed"]
    assert resolve_attribution(APPLE, [APPLE_REIT, APPLE])["match"] is APPLE


def test_get_smart_money_attributes_aapl_not_aple(monkeypatch):
    holdings = parse_info_table(SAMPLE_XML, filed_date="2024-02-14",
                                report_date="2023-12-31")
    snapshot = {"manager": "M", "cik": "1", "report_date": "2023-12-31",
                "filed_date": "2024-02-14", "previous_report_date": None,
                "current": holdings, "previous": {},
                "current_reconciliation": smart_money._reconciliation_summary(holdings),
                "previous_reconciliation": None,
                "filing_url": "https://example.invalid/f", "previous_filing_url": ""}
    monkeypatch.setattr(smart_money, "_manager_snapshot", lambda m: snapshot)
    monkeypatch.setattr(smart_money, "MANAGERS", [{"name": "M", "cik": "1"}])
    monkeypatch.setattr(smart_money, "_sec_ticker_map",
                        lambda: {"AAPL": {"cik": "320193", "title": "Apple Inc."}})
    smart_money._result_cache.clear()
    result = smart_money.get_smart_money("AAPL", "US", "Apple Inc.")
    assert result["available"] is True
    assert result["activity"][0]["cusip"] == "037833100"
    assert result["activity"][0]["current_value_usd"] == 200000.0
    assert result["activity"][0]["current_value_usd_exact"] == "200000"
    assert result["activity"][0]["value_unit"] == "usd"
    assert result["cache_version"] == smart_money._CACHE_VERSION


# --- 3. Decision zone / gate / saved setup / verdict states ------------------
def test_zone_exact_bounds_both_sides():
    assert zone_state("98.00", "98", "99.50")["state"] == "In zone"
    assert zone_state("99.50", "98", "99.50")["state"] == "In zone"
    assert zone_state("97.99", "98", "99.50")["state"] == "Below zone"
    assert zone_state("99.51", "98", "99.50")["state"] == "Approaching"


def test_us100_outside_98_9950_is_approaching_only():
    z = zone_state("100", "98", "99.50")
    assert z["state"] == "Approaching" and not z["in_zone"]
    assert zone_state("50", "98", "99.50")["in_zone"] is False  # crash price


def test_tick_rounded_bounds():
    lo, hi = rounded_zone("98.004", "99.506", "0.01")
    assert lo == Decimal("98.01") and hi == Decimal("99.50")
    with pytest.raises(ValueError):
        rounded_zone("99.501", "99.509", "0.01")


def test_stale_snapshot_cannot_buy_now():
    stale = NOW - timedelta(days=30)
    g = actionable_gate("BUY NOW", as_of=stale, now=NOW)
    assert g["effective_verdict"] == "WAIT" and not g["actionable"]
    assert actionable_gate("BUY NOW", as_of=None, now=NOW)["actionable"] is False
    assert actionable_gate("BUY NOW", as_of=NOW + timedelta(days=1),
                           now=NOW)["effective_verdict"] == "WAIT"
    assert actionable_gate("BUY NOW", as_of=NOW, now=NOW,
                           stale_flag=True)["effective_verdict"] == "WAIT"
    ok = actionable_gate("BUY NOW", as_of=NOW - timedelta(hours=1), now=NOW)
    assert ok["effective_verdict"] == "BUY NOW" and ok["actionable"] is True
    assert actionable_gate("HOLD", as_of=stale, now=NOW)["effective_verdict"] == "HOLD"


def _strong_analysis(**over):
    a = {"symbol": "ACME", "market": "US", "currency": "USD", "price": 100.0,
         "confidence": 85, "sources": {"stale": False, "price_as_of": "2026-12-24"},
         "quote": {"price": 100.0, "currency": "USD", "bid": 99.98, "ask": 100.02,
                   "data_status": "realtime", "delay_seconds": 0},
         "fundamentals": {"pe": 20, "operating_margin": 0.26, "net_margin": 0.19,
                          "fcf": 5e9, "debt_equity": 45, "revenue_growth": 0.13,
                          "earnings_growth": 0.15, "roe": 0.28,
                          "earnings_verified": True, "next_earnings": "2027-06-01"},
         "chart": [{"close": 96 + i * 0.1, "volume": 1_000_000,
                    "sma50": 93 + i * 0.05, "sma200": 86 + i * 0.03}
                   for i in range(41)],
         "indicators": {"close": 100.0, "sma_50": 95.0, "sma_200": 88.0,
                        "rsi_14": 60.0, "macd_hist": 0.4, "atr_14": 2.0,
                        "atr_pct": 2.0, "volume_ratio": 1.3,
                        "relative_strength_3m": 6.0, "support_20": 93.0,
                        "support_60": 90.0, "resistance_20": 112.0,
                        "resistance_60": 118.0}}
    a.update(over)
    return a


def test_decide_fresh_buy_now_and_stale_suppressed_to_wait():
    fresh = decision.decide(_strong_analysis(), now=NOW)
    assert fresh["verdict"] == "BUY NOW" and fresh["freshness"]["status"] == "fresh"
    stale = decision.decide(
        _strong_analysis(sources={"stale": True, "price_as_of": "2026-12-24"}), now=NOW)
    assert stale["verdict"] == "WAIT" and stale["base_verdict"] == "BUY NOW"
    assert stale["actionable"] is False
    old = decision.decide(
        _strong_analysis(sources={"stale": False, "price_as_of": "2026-11-01"}), now=NOW)
    assert old["verdict"] == "WAIT" and old["freshness"]["status"] == "stale"


def test_saved_setup_revision_immutable():
    saved = {"revision": 3, "stop": 90.0, "target": 120.0,
             "entry_zone_low": 98.0, "entry_zone_high": 99.5}
    fresh = {"stop": 95.0, "target": 130.0,
             "entry_zone_low": 101.0, "entry_zone_high": 102.0}
    cmp = compare_setup_revision(saved, fresh)
    assert cmp["requires_new_revision"]
    assert set(cmp["moved_fields"]) == {"stop", "target",
                                        "entry_zone_low", "entry_zone_high"}
    assert saved["stop"] == 90.0
    with pytest.raises(TypeError):
        freeze_setup_revision(saved)["stop"] = 1
    assert not compare_setup_revision(saved, dict(saved))["requires_new_revision"]


def test_verdict_state_map_exact_dont_buy_not_mint():
    assert verdict_state("DON'T BUY")["tone"] == "danger"
    assert verdict_state("DON’T BUY")["tone"] == "danger"
    assert verdict_state("BUY NOW")["tone"] == "mint"
    for v in decision.VERDICT_STATES:
        s = verdict_state(v)
        assert s["icon"] and s["label"] and s["aria"]
    assert verdict_state("MAYBE")["tone"] == "muted"


def test_research_js_exact_state_map_runtime():
    node = shutil.which("node")
    if not node:
        pytest.skip("node unavailable")
    out = subprocess.run(
        [node, "-e", """
import('./app/web/research.js').then(m=>{
  const e=s=>String(s??'');
  if(m.verdictState("DON'T BUY").tone!=="danger")process.exit(2);
  if(m.verdictState("BUY NOW").tone!=="mint")process.exit(3);
  for(const v of Object.keys(m.VERDICT_STATES)){
    const s=m.verdictState(v);
    if(!s.icon||!s.label||!s.aria)process.exit(4);
  }
  const html=m.renderDecision({verdict:"DON'T BUY",sublabel:"DON'T BUY",score:30,
    confidence:70,why:"weak",currency:"USD",entry_zone:[98,99.5],stop:95,
    targets:[110],components:[],bull:[],bear:[],sell_rules:[],
    what_changes_verdict:[],limitations:[],disclaimer:"paper"},e,(v,c)=>"$"+v);
  if(!html.includes('class="danger"')||html.includes('class="mint"'))process.exit(5);
  if(!html.includes("⊘")||!html.includes("aria-label"))process.exit(6);
  console.log('ok');
})"""],
        cwd=BACKEND, capture_output=True, text=True, timeout=30)
    assert out.returncode == 0, out.stderr
    assert "ok" in out.stdout
    js = (BACKEND / "app" / "web" / "research.js").read_text()
    assert "/BUY/.test" not in js and "VERDICT_STATES" in js


# --- 4. Sentiment / alert freshness ------------------------------------------
def test_denial_is_not_positive_and_is_correction_candidate():
    c = classify_headline("Company denies rumors of takeover and buyback")
    assert c["impact"] <= 0 and c["event_status"] == "denied"
    assert c["correction_alert_candidate"] is True
    r = keyword_sentiment([{"title": "Company denies rumors of takeover and buyback",
                            "summary": "", "source": "x", "url": "u",
                            "published_at": (NOW - timedelta(minutes=10)).isoformat()}],
                          now=NOW)
    assert r["score"] <= 50 and len(r["correction_candidates"]) == 1
    assert r["items"][0]["event_status"] == "denied"


def test_cancellation_and_speculation():
    c = classify_headline("Company cancels buyback programme")
    assert c["impact"] < 0 and c["event_status"] == "cancelled"
    s = classify_headline("Rumors swirl: company may consider takeover")
    assert s["event_status"] == "speculative" and 0 < s["impact"] < 1.2
    assert classify_headline("Company announces buyback")["impact"] > 0


def _item(title, pub, **kw):
    return {"title": title, "summary": "", "source": "x", "url": "u",
            "published_at": pub, **kw}


def test_repost_dedupe():
    items = [_item("Company announces buyback", NOW.isoformat()),
             _item("Company announces buyback!", NOW.isoformat()),
             _item("UPDATE Company announces buyback", NOW.isoformat())]
    r = score_headlines(items, now=NOW)
    assert r["duplicates_removed"] == 2 and len(r["items"]) == 1
    k = keyword_sentiment(items, now=NOW)
    assert k["duplicates_removed"] == 2 and len(k["items"]) == 1


def test_unknown_old_future_cannot_break():
    items = [_item("Company announces buyback", None),
             _item("Company announces takeover", (NOW - timedelta(days=30)).isoformat()),
             _item("Company beats earnings expectations",
                   (NOW + timedelta(days=1)).isoformat())]
    r = score_headlines(items, now=NOW)
    assert r["breaking"] == [] and len(r["quarantined"]) == 3
    assert r["score"] is None
    k = keyword_sentiment(items, now=NOW)
    assert k["breaking"] == []
    assert {i["freshness"] for i in k["items"]} == {
        "unknown_timestamp", "old", "future_timestamp"}


def test_fresh_material_headline_can_break_speculation_and_old_event_cannot():
    r = score_headlines([_item("Company announces buyback",
                               (NOW - timedelta(minutes=30)).isoformat())], now=NOW)
    assert len(r["breaking"]) == 1
    r2 = score_headlines([_item("Rumors: company may consider takeover and buyback",
                                (NOW - timedelta(minutes=30)).isoformat())], now=NOW)
    assert r2["breaking"] == []
    r3 = score_headlines([_item("Company announces buyback", NOW.isoformat(),
                                event_at=(NOW - timedelta(days=10)).isoformat())],
                         now=NOW)
    assert r3["breaking"] == []  # fresh repost of an old event is not breaking


# --- 5. fly.toml alignment -----------------------------------------------------
def test_fly_toml_copies_aligned_http_checks():
    import tomllib
    root = BACKEND.parent.parent / "fly.toml"
    backend = BACKEND / "fly.toml"
    if not root.exists():
        pytest.skip("repo-root fly.toml not present")
    cfgs = [tomllib.loads(p.read_text()) for p in (root, backend)]
    for cfg in cfgs:
        checks = cfg["http_service"]["checks"]
        assert checks and all(c.get("type") == "http" for c in checks)
        assert all(c.get("path") == "/api/health" for c in checks)
    a, b = cfgs
    a.get("build", {}).pop("dockerfile", None)
    b.get("build", {}).pop("dockerfile", None)
    assert a == b
