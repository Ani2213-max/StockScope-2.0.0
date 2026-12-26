"""Daily Intelligence slice C tests: Today/feed, unified decision,
monitor policy, local edition, paper eval. Pure models, injected clocks,
no network. Run from backend/: python -m pytest tests/test_daily_intelligence_c.py -q"""
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import pytest

from app.daily_today import (
    TORONTO, BriefingKind, CandidateKind, DigestItem, ExplainingNumber, Feed,
    FeedRow, FeedStatus, Session, TodayCandidate, build_today, due_briefings,
    is_quiet_hours, market_session, next_briefing, rank_digest, should_send,
)
from app.decision_unified import (
    AxisScore, CadRisk, DecisionCode, EvidenceState, MissedEntry, Scenario,
    SetupState, UnifiedDecision, move_since_disclosure,
)
from app.monitor_policy import (
    AlertIntent, AutoWatchCandidate, CoverageKind, CoverageOptIn,
    CoverageReport, PushPermissionState, PushSetup, RunRecord, Transition,
    alert_readiness, daily_coverage, decide_send, prune, scheduler_health,
)
from app.local_edition import (
    CI_PARITY_SNIPPET, HostedRouteConfig, Pin, SavedPlan, apply_import,
    check_parity, export_bundle, generate_published, lint_local_copy,
    local_labels, preview_import,
)
from app.paper_eval import (
    EvalRecord, FrozenComparison, RecordKind, ShadowRanking, StrategySpec,
    assert_point_in_time, compare_strategies, strategy_metrics, walk_forward,
)

UTC = timezone.utc
# Monday 2026-12-28 10:00 Toronto (EST) = 15:00 UTC, market open.
MON_10AM = datetime(2026, 12, 28, 10, 0, tzinfo=TORONTO)


def candidate(kind, symbol="XYZ", urgency=0.0):
    return TodayCandidate(
        listing_id=f"TSX:{symbol}", symbol=symbol, kind=kind,
        decision=f"Decision {symbol}",
        explaining_number=ExplainingNumber("Distance to stop", 1.8, "%"),
        action=f"Act on {symbol}", next_trigger="Close below stop",
        urgency=urgency)


# ---------------- daily_today.py ----------------

def test_session_regular_and_weekend():
    assert market_session(MON_10AM).session is Session.REGULAR
    saturday = datetime(2026, 12, 26, 10, 0, tzinfo=TORONTO)
    info = market_session(saturday)
    assert info.session is Session.NON_TRADING_DAY
    assert info.next_open.weekday() == 0  # Monday
    assert market_session(MON_10AM, is_trading_day=False).session \
        is Session.NON_TRADING_DAY  # holiday injection
    pre = datetime(2026, 12, 28, 8, 0, tzinfo=TORONTO)
    assert market_session(pre).session is Session.PRE_MARKET
    after = datetime(2026, 12, 28, 17, 0, tzinfo=TORONTO)
    assert market_session(after).session is Session.AFTER_HOURS


def test_today_priority_threatened_beats_eligible_beats_high_impact():
    model = build_today(
        MON_10AM,
        candidates=[candidate(CandidateKind.HIGH_IMPACT, "HI", 99),
                    candidate(CandidateKind.ELIGIBLE, "EL", 99),
                    candidate(CandidateKind.THREATENED_HOLDING, "TH", 0)],
        last_successful_check=MON_10AM, free_cad=1234.5)
    assert model.lead_listing_id == "TSX:TH"
    assert model.also_waiting == ("EL", "HI")
    assert model.free_cad == 1234.5
    assert model.explaining_number.label == "Distance to stop"
    assert model.estimated_read_seconds() <= 20


def test_today_quiet_day_zero_candidates_states_checked_and_missing():
    model = build_today(MON_10AM, candidates=[],
                        last_successful_check=MON_10AM, free_cad=0,
                        checked=("holdings", "pins"),
                        missing=("event discovery",))
    assert model.quiet_day and model.decision == "No action today"
    lines = "\n".join(model.summary_lines())
    assert "Checked: holdings, pins" in lines
    assert "Missing: event discovery" in lines


def test_today_stale_or_never_checked_is_a_blocker():
    never = build_today(MON_10AM, candidates=[])
    assert "No successful check yet" in never.blocker
    assert never.single_action == "Run a check now"
    stale = build_today(MON_10AM, candidates=[candidate(CandidateKind.ELIGIBLE)],
                        last_successful_check=MON_10AM - timedelta(days=3))
    assert "stale" in stale.blocker


def feed_row(row_id="r1", **kw):
    base = dict(row_id=row_id, company="Acme", exchange="TSX",
                actor="Insider (CEO)", status=FeedStatus.NEW,
                headline="CEO bought shares", size_label="12,400 shares",
                happened_at=MON_10AM - timedelta(days=2),
                public_at=MON_10AM - timedelta(hours=3),
                reaction="+2.1% since public", risk="Small float",
                next_check="Confirm on SEDI tomorrow", materiality=0.8)
    base.update(kw)
    return FeedRow(**base)


def test_feed_unread_until_displayed_and_position_preserved():
    feed = Feed([feed_row("r1"), feed_row("r2")])
    assert feed.unread_count == 2
    # Refresh r1 with new headline: same position, still unread.
    feed.upsert(feed_row("r1", headline="Updated headline",
                         status=FeedStatus.CONFIRMED))
    assert [r.row_id for r in feed.rows] == ["r1", "r2"]
    assert feed.rows[0].headline == "Updated headline"
    assert feed.rows[0].unread
    # Only display clears unread.
    assert feed.mark_displayed(["r1"], MON_10AM) == 1
    assert not feed.rows[0].unread and feed.rows[1].unread
    # A later refresh does not resurrect unread unless flagged amendment.
    feed.upsert(feed_row("r1"))
    assert not feed.rows[0].unread
    feed.upsert(feed_row("r1", status=FeedStatus.AMENDED), reset_unread=True)
    assert feed.rows[0].unread


def test_digest_ranking_reasons_not_counts():
    items = [
        DigestItem("a", "Minor filing", materiality=0.2, unread=True,
                   public_at=MON_10AM),
        DigestItem("b", "Holding threatened", kind=CandidateKind.THREATENED_HOLDING,
                   materiality=0.1, public_at=MON_10AM - timedelta(hours=5)),
        DigestItem("c", "Eligible setup", kind=CandidateKind.ELIGIBLE,
                   materiality=0.9, public_at=MON_10AM),
    ]
    ranked = rank_digest(items, MON_10AM)
    assert [i.item_id for i in ranked] == ["b", "c", "a"]
    assert all(i.reason for i in ranked)
    assert "threatened" in ranked[0].reason


def test_briefings_dst_and_quiet_hours():
    # Morning briefing stays 08:00 Toronto across the spring DST change
    # (Sun 2026-03-08 clocks jump; Mon 2026-03-09 is EDT, UTC-4).
    before = datetime(2026, 3, 6, 9, 0, tzinfo=TORONTO)   # Friday EST
    nxt = next_briefing(before, BriefingKind.MORNING)
    assert (nxt.hour, nxt.minute) == (8, 0) and nxt.weekday() == 0
    assert nxt.utcoffset() == timedelta(hours=-4)
    # Fall back: Sun 2026-11-01; Mon 2026-11-02 morning is EST, UTC-5.
    before_fall = datetime(2026, 10, 30, 9, 0, tzinfo=TORONTO)
    nxt_fall = next_briefing(before_fall, BriefingKind.MORNING)
    assert nxt_fall.utcoffset() == timedelta(hours=-5)
    # Weekly review Sunday 18:00 Toronto.
    weekly = next_briefing(MON_10AM, BriefingKind.WEEKLY_REVIEW)
    assert weekly.weekday() == 6 and weekly.hour == 18
    with pytest.raises(ValueError):
        next_briefing(MON_10AM, BriefingKind.INTRADAY_CHANGE)
    # Quiet hours 22:00-07:00 Toronto; urgent overrides.
    night = datetime(2026, 12, 28, 23, 30, tzinfo=TORONTO)
    assert is_quiet_hours(night)
    assert not should_send(BriefingKind.INTRADAY_CHANGE, night)
    assert should_send(BriefingKind.INTRADAY_CHANGE, night, urgent=True)
    assert not is_quiet_hours(MON_10AM)


def test_due_briefings_not_sent_twice():
    at_9 = datetime(2026, 12, 28, 9, 0, tzinfo=TORONTO)
    assert due_briefings(at_9, {}) == [BriefingKind.MORNING]
    sent = {BriefingKind.MORNING: datetime(2026, 12, 28, 8, 1, tzinfo=TORONTO)}
    assert due_briefings(at_9, sent) == []
    evening = datetime(2026, 12, 28, 17, 0, tzinfo=TORONTO)
    assert due_briefings(evening, sent) == [BriefingKind.AFTER_CLOSE]
    sunday = datetime(2026, 12, 27, 19, 0, tzinfo=TORONTO)
    assert BriefingKind.WEEKLY_REVIEW in due_briefings(sunday, {})


# ---------------- decision_unified.py ----------------

def make_decision(**kw):
    base = dict(
        listing_id="TSX:XYZ", symbol="XYZ", code=DecisionCode.BUY_THE_DIP,
        as_of=MON_10AM, evidence_revisions=("ev1", "ev2"),
        research_strength=AxisScore(70, "two filings + insider cluster"),
        evidence_quality=AxisScore(80, "primary sources"),
        timing=AxisScore(60, "in zone, not extended"),
        portfolio_fit=AxisScore(50, "new sector for Ani"),
        evidence_state=EvidenceState.SUPPORTIVE,
        setup_state=SetupState.IN_ZONE,
        reasons_for=("insider cluster buy",),
        reasons_against=("small float, gap risk",),
        prior_state="WAIT", trigger="Close below stop cancels",
        failed_checks=(), owner_risk="Gap through stop could exceed budget",
        expires_at=MON_10AM + timedelta(hours=24),
        next_check=MON_10AM + timedelta(hours=6),
        scenarios=(Scenario("bull", "t", "trig", "inv", 15.0),
                   Scenario("base", "t", "trig", "inv", 12.0),
                   Scenario("bear", "t", "trig", "inv", 9.0)))
    base.update(kw)
    return UnifiedDecision(**base)


def test_decision_id_stable_and_axes_separate():
    d1, d2 = make_decision(), make_decision()
    assert d1.decision_id == d2.decision_id
    assert make_decision(code=DecisionCode.WAIT).decision_id != d1.decision_id
    axes = d1.to_dict()["axes"]
    assert set(axes) == {"research_strength", "evidence_quality",
                         "timing", "portfolio_fit"}
    assert "composite" not in str(d1.to_dict()).lower()
    assert len(d1.five_questions()) == 5


def test_buy_blocked_on_insufficient_or_failed_checks():
    with pytest.raises(ValueError):
        make_decision(evidence_state=EvidenceState.INSUFFICIENT)
    with pytest.raises(ValueError):
        make_decision(evidence_state=EvidenceState.CONTRADICTED)
    with pytest.raises(ValueError):
        make_decision(failed_checks=("liquidity",))
    # WAIT with failed checks is the honest shape.
    ok = make_decision(code=DecisionCode.WAIT, failed_checks=("liquidity",),
                       evidence_state=EvidenceState.INSUFFICIENT)
    assert ok.failed_checks == ("liquidity",)


def test_move_since_disclosure_vs_benchmarks_coarse():
    move = move_since_disclosure(
        "2026-12-24",
        [("2026-12-23", 10.0), ("2026-12-24", 11.0), ("2026-12-28", 12.0)],
        sector_closes=[("2026-12-23", 100.0), ("2026-12-28", 102.0)],
        spy_closes=[("2026-12-23", 500.0), ("2026-12-28", 505.0)],
        xic_closes=[("2026-12-23", 40.0), ("2026-12-28", 39.6)])
    assert move.stock_pct == 20.0
    assert move.excess_vs_spy_pct == 19.0
    assert move.excess_vs_xic_pct == 21.0
    assert "Daily bars only" in move.coarseness
    with pytest.raises(ValueError):
        move_since_disclosure("2026-12-24", [("2026-12-28", 12.0)])


def test_missed_entry_and_cad_risk_sizing_rules():
    assert MissedEntry.assess(zone_high=10.0, current_price=9.5) is None
    missed = MissedEntry.assess(zone_high=10.0, current_price=12.0)
    assert missed.missed_by_pct == 20.0 and "Do not chase" in missed.verdict

    sized = CadRisk.compute(
        entry_price=10.0, stop_price=9.0, currency="USD",
        fx_rate_to_cad=1.40, fx_as_of=MON_10AM - timedelta(hours=1),
        now=MON_10AM, free_cash_cad=5000.0, risk_budget_cad=100.0,
        fee_cad=9.95)
    assert sized.size_shares and sized.size_shares > 0
    assert sized.risk_cad_at_size <= 100.0  # gap/fees/slippage included
    assert sized.size_cad <= 5000.0

    stale_fx = CadRisk.compute(
        entry_price=10.0, stop_price=9.0, currency="USD",
        fx_rate_to_cad=1.40, fx_as_of=MON_10AM - timedelta(days=3),
        now=MON_10AM, free_cash_cad=5000.0, risk_budget_cad=100.0)
    assert stale_fx.size_shares is None
    assert "old" in stale_fx.size_omitted_reason

    no_cash = CadRisk.compute(
        entry_price=10.0, stop_price=9.0, currency="CAD",
        fx_rate_to_cad=None, fx_as_of=None, now=MON_10AM,
        free_cash_cad=None, risk_budget_cad=100.0)
    assert no_cash.size_shares is None
    assert "cash" in no_cash.size_omitted_reason.lower()


# ---------------- monitor_policy.py ----------------

def run(job, hours_ago, ok=True):
    at = MON_10AM - timedelta(hours=hours_ago)
    return RunRecord(run_id=f"{job}-{hours_ago}", job=job, scheduled_at=at,
                     started_at=at, finished_at=at, ok=ok,
                     error=None if ok else "boom")


def test_scheduler_health_missed_and_never_ran():
    assert scheduler_health("price_scan", [], MON_10AM,
                            expected_interval_minutes=15).status == "never_ran"
    healthy = [run("price_scan", h / 4) for h in range(0, 96)]
    h = scheduler_health("price_scan", healthy, MON_10AM,
                         expected_interval_minutes=15)
    assert h.status == "healthy" and h.missed_runs == 0
    dead = [run("price_scan", 30, ok=True)] + \
           [run("price_scan", h, ok=False) for h in (3, 2, 1)]
    d = scheduler_health("price_scan", dead, MON_10AM,
                         expected_interval_minutes=15)
    assert d.status == "down" and d.missed_runs > 0
    assert d.consecutive_failures == 3


def test_coverage_kinds_separate_and_opt_in():
    reports = [
        CoverageReport(CoverageKind.PRICE_SCAN, "r1", MON_10AM, 100, 100),
        CoverageReport(CoverageKind.EVENT_DISCOVERY, "r2", MON_10AM, 10, 2,
                       failed=("SEC",)),
        CoverageReport(CoverageKind.EVENT_DISCOVERY, "r3", MON_10AM, 0, 0,
                       opted_in=False),
    ]
    day = daily_coverage(reports, MON_10AM - timedelta(hours=12),
                         MON_10AM + timedelta(hours=12))
    assert day["price_scan"]["pct"] == 100.0
    assert day["event_discovery"]["pct"] == 20.0  # not masked by price scan
    assert day["event_discovery"]["failed"] == ["SEC"]
    opt = CoverageOptIn(owner_id="ani", price_scan=True)
    assert opt.allows(CoverageKind.PRICE_SCAN)
    assert not opt.allows(CoverageKind.EVENT_DISCOVERY)


def test_auto_watch_frozen_and_no_ledger():
    cand = AutoWatchCandidate(
        candidate_id="aw1", listing_id="TSX:XYZ", symbol="XYZ",
        created_at=MON_10AM, zone_low=10, zone_high=10.5, stop=9,
        target=13, source_event_id="ev1")
    assert cand.frozen and not cand.can_write_ledger
    with pytest.raises(PermissionError):
        cand.with_levels(stop=8)
    with pytest.raises(ValueError):
        AutoWatchCandidate(candidate_id="x", listing_id="l", symbol="s",
                           created_at=MON_10AM, zone_low=10, zone_high=10.5,
                           stop=9, target=13, source_event_id="e",
                           can_write_ledger=True)


def intent(transition=Transition.ENTERED_ZONE, **kw):
    base = dict(owner_id="ani", event_id="ev1", transition=transition,
                plan_revision="rev1", listing_id="TSX:XYZ", symbol="XYZ",
                headline="XYZ entered zone", created_at=MON_10AM)
    base.update(kw)
    return AlertIntent(**base)


def test_dedupe_cooldown_denial_and_quiet_hours():
    a = intent()
    assert a.dedupe_key == intent().dedupe_key  # idempotent identity
    dup = decide_send(a, MON_10AM, already_sent_keys={a.dedupe_key})
    assert not dup.send_now and "duplicate" in dup.reason

    cooled = decide_send(a, MON_10AM, already_sent_keys=set(),
                         last_sent_at=MON_10AM - timedelta(minutes=10))
    assert not cooled.send_now and cooled.deliver_to_inbox
    assert cooled.retry_after is not None

    denial = intent(Transition.EVENT_DENIED)
    sent = decide_send(denial, MON_10AM, already_sent_keys=set(),
                       last_sent_at=MON_10AM - timedelta(minutes=10))
    assert sent.send_now and "overrides cooldown" in sent.reason

    night = datetime(2026, 12, 28, 23, 30, tzinfo=TORONTO)
    quiet = decide_send(intent(), night, already_sent_keys=set())
    assert not quiet.send_now and quiet.deliver_to_inbox
    # Denial NOT threatening a holding still respects quiet hours...
    quiet_denial = decide_send(intent(Transition.EVENT_DENIED), night,
                               already_sent_keys=set())
    assert not quiet_denial.send_now
    # ...but a denial threatening Ani's holding overrides.
    urgent = decide_send(
        intent(Transition.EVENT_DENIED, threatens_holding=True), night,
        already_sent_keys=set())
    assert urgent.send_now


def test_obsolete_push_prevention_and_opt_in():
    stale_plan = decide_send(intent(), MON_10AM, already_sent_keys=set(),
                             current_plan_revision="rev2")
    assert not stale_plan.send_now and not stale_plan.deliver_to_inbox
    assert "obsolete" in stale_plan.reason
    expired = decide_send(intent(expires_at=MON_10AM), MON_10AM,
                          already_sent_keys=set())
    assert not expired.send_now
    no_push = decide_send(intent(), MON_10AM, already_sent_keys=set(),
                          opt_in=CoverageOptIn(owner_id="ani", push=False))
    assert not no_push.send_now and no_push.deliver_to_inbox


def test_push_permission_behind_tap_and_readiness_wording():
    setup = PushSetup()
    with pytest.raises(PermissionError):
        setup.request_permission(via_explicit_tap=False)
    setup = setup.request_permission(via_explicit_tap=True)
    assert setup.state is PushPermissionState.ASKED_BEHIND_TAP
    setup = setup.record_permission_result(granted=True)
    assert not setup.device_verified  # granted != verified
    readiness = alert_readiness(hosted_scheduler_deployed=False,
                                push_setup=setup)
    assert not readiness["closed_app_alerts_working"]
    assert "NOT working" in readiness["status"]
    setup = setup.record_test(sent_at=MON_10AM, received_at=MON_10AM)
    assert setup.device_verified
    ready = alert_readiness(hosted_scheduler_deployed=True, push_setup=setup)
    assert ready["closed_app_alerts_working"]
    # Hosted but unverified device: still not claimable.
    unverified = alert_readiness(hosted_scheduler_deployed=True,
                                 push_setup=PushSetup())
    assert not unverified["closed_app_alerts_working"]


def test_storage_bounds_prune_protects_unread():
    items = [{"id": i, "at": MON_10AM - timedelta(days=i)} for i in range(10)]
    kept = prune(items, cap=3, now=MON_10AM, timestamp_of=lambda x: x["at"],
                 retention_days=90, protected_ids={9}, id_of=lambda x: x["id"])
    # Cap is a hard bound; the protected oldest survives inside it.
    assert len(kept) == 3
    assert [x["id"] for x in kept] == [0, 1, 9]
    assert [x["id"] for x in kept] == sorted(x["id"] for x in kept)


# ---------------- local_edition.py ----------------

def test_parity_and_generation():
    html = b"<html>StockScope</html>"
    assert check_parity(html, generate_published(html)).in_parity
    drift = check_parity(html, b"<html>edited</html>")
    assert not drift.in_parity and "DRIFT" in drift.detail
    assert "sha256sum" in CI_PARITY_SNIPPET
    with pytest.raises(ValueError):
        generate_published(b"  ")


def test_local_labels_and_copy_lint():
    labels = local_labels("2026-12-24")
    assert labels.checks_label == "Checks when opened"
    assert "2026-12-24" in labels.render()
    assert lint_local_copy(labels.render()) == []
    bad = "Checks when opened. We'll notify you with real-time alerts!"
    problems = lint_local_copy(bad)
    assert len(problems) == 2
    assert lint_local_copy("no label here")  # missing required label


def test_hosted_route_placeholder():
    cfg = HostedRouteConfig()
    assert not cfg.enabled and cfg.base_url is None
    assert "No hosted app yet" in cfg.status
    with pytest.raises(ValueError):
        HostedRouteConfig(enabled=True)
    with pytest.raises(ValueError):
        HostedRouteConfig(base_url="http://insecure.example", enabled=True)


def test_export_import_preview_duplicate_safe():
    pin = Pin("p1", "TSX:XYZ", "XYZ", "2026-12-28T10:00:00-05:00")
    plan = SavedPlan("pl1", "TSX:XYZ", "XYZ", "rev1", 10, 10.5, 9, 13,
                     "2026-12-28T10:00:00-05:00")
    bundle = export_bundle([pin], [plan], exported_at=MON_10AM)
    preview = preview_import(bundle, existing_pins=[], existing_plans=[])
    assert preview.is_clean and len(preview.pins_to_add) == 1
    pins, plans = apply_import(preview, existing_pins=[], existing_plans=[])
    # Re-importing the same bundle is all duplicates, adds nothing.
    again = preview_import(bundle, existing_pins=pins, existing_plans=plans)
    assert again.pins_to_add == () and again.plans_to_add == ()
    assert again.pins_duplicate == ("p1",) and again.plans_duplicate == ("pl1",)
    # Same plan id, different revision = conflict, held back.
    changed = export_bundle([], [SavedPlan(
        "pl1", "TSX:XYZ", "XYZ", "rev2", 9, 9.5, 8, 12,
        "2026-12-29T10:00:00-05:00")], exported_at=MON_10AM)
    conflict = preview_import(changed, existing_pins=pins, existing_plans=plans)
    assert conflict.plans_conflict == ("pl1",) and not conflict.is_clean
    bad = preview_import({"schema": "nope"}, existing_pins=[], existing_plans=[])
    assert bad.errors
    with pytest.raises(ValueError):
        apply_import(bad, existing_pins=[], existing_plans=[])


# ---------------- paper_eval.py ----------------

def record(kind, strategy="base", days_ago=0, **kw):
    at = MON_10AM - timedelta(days=days_ago)
    base = dict(record_id=f"{strategy}-{kind.value}-{days_ago}-{kw.get('return_pct')}",
                kind=kind, strategy=strategy, listing_id="TSX:XYZ",
                decision_at=at, information_available_at=at)
    base.update(kw)
    return EvalRecord(**base)


def test_frozen_comparison_hash():
    strategies = (StrategySpec("base", "1", "engine only"),
                  StrategySpec("event", "1", "engine + events", True))
    cmp_ = FrozenComparison.freeze(
        frozen_at=MON_10AM, strategies=strategies, universe=("TSX:XYZ",),
        window_start="2026-12-28", window_end="2027-03-28", rules="paper fills")
    assert cmp_.verify_unchanged(strategies=strategies, universe=("TSX:XYZ",),
                                 window_start="2026-12-28",
                                 window_end="2027-03-28", rules="paper fills")
    assert not cmp_.verify_unchanged(
        strategies=strategies, universe=("TSX:XYZ", "TSX:ABC"),
        window_start="2026-12-28", window_end="2027-03-28", rules="paper fills")


def test_point_in_time_guards():
    with pytest.raises(ValueError):
        EvalRecord(record_id="x", kind=RecordKind.CANDIDATE, strategy="base",
                   listing_id="TSX:XYZ", decision_at=MON_10AM,
                   information_available_at=MON_10AM + timedelta(hours=1))
    with pytest.raises(ValueError):
        record(RecordKind.SUPPRESSION, detail="")  # suppression needs a reason
    future = record(RecordKind.OUTCOME, days_ago=-1, return_pct=5.0)
    with pytest.raises(ValueError):
        assert_point_in_time([future], MON_10AM)


def test_shadow_ranking_same_universe():
    shadow = ShadowRanking(as_of=MON_10AM, base_order=("a", "b", "c"),
                           shadow_order=("b", "a", "c"),
                           event_revisions=("ev1",))
    assert shadow.top_pick_differs
    assert set(shadow.disagreements) == {"a", "b"}
    with pytest.raises(ValueError):
        ShadowRanking(as_of=MON_10AM, base_order=("a",), shadow_order=("b",),
                      event_revisions=())


def test_metrics_insufficient_then_verdict():
    few = [record(RecordKind.CANDIDATE, days_ago=5),
           record(RecordKind.OUTCOME, days_ago=4, return_pct=10.0),
           record(RecordKind.SUPPRESSION, days_ago=5, detail="liquidity")]
    m = strategy_metrics("base", few)
    assert m.sample == 1 and m.suppressions == 1
    assert "Insufficient evidence" in m.verdict
    assert m.coverage_pct == 100.0

    many = [record(RecordKind.CANDIDATE, days_ago=60 - i) for i in range(40)] + \
           [record(RecordKind.OUTCOME, days_ago=59 - i,
                   return_pct=2.0 if i % 4 else -3.0) for i in range(40)]
    m2 = strategy_metrics("base", many)
    assert m2.sample == 40 and m2.expectancy_pct == 0.75
    assert m2.max_drawdown_pct < 0
    assert "Insufficient" not in m2.verdict
    folds = walk_forward("base", many, folds=4)
    assert len(folds) == 4 and all(f.sample == 10 for f in folds)


def test_compare_strategies_ignores_unknown_and_no_sentiment_probability():
    strategies = (StrategySpec("base", "1", "engine"),
                  StrategySpec("event", "1", "engine+events", True))
    cmp_ = FrozenComparison.freeze(
        frozen_at=MON_10AM, strategies=strategies, universe=("TSX:XYZ",),
        window_start="2026-12-28", window_end="2027-03-28", rules="paper")
    records = [record(RecordKind.OUTCOME, strategy="base", return_pct=1.0,
                      sentiment=0.9, coverage_pct=95.0),
               record(RecordKind.OUTCOME, strategy="rogue", return_pct=50.0)]
    out = compare_strategies(cmp_, records)
    assert out["ignored_unknown_strategies"] == ["rogue"]
    assert "sentiment" in out["note"]
    assert "probability" not in str(out["metrics"]).lower()


# ---------------- integration guards ----------------

def test_monitor_policy_does_not_replace_existing_monitor():
    from app import monitor, monitor_policy
    assert monitor is not monitor_policy
    assert monitor_policy.decide_send is not None
    # Existing delivery module keeps its own surface.
    assert hasattr(monitor, "dispatch") and hasattr(monitor, "transition")


def test_config_templates_present_and_honest():
    from pathlib import Path
    config = Path(__file__).resolve().parent.parent / "config"
    expected = ["HOSTING.md", "scheduler.cron.example",
                "github-actions-schedule.example.yml",
                "systemd/stockscope-monitor.service.example",
                "systemd/stockscope-monitor.timer.example"]
    for rel in expected:
        text = (config / rel).read_text()
        assert "NOT" in text and "working" in text, rel  # no false alert claim
    cron = (config / "scheduler.cron.example").read_text()
    assert "app.monitor_job" in cron and "not yet present" in cron
    assert "app.monitor_policy" in (config / "HOSTING.md").read_text()
