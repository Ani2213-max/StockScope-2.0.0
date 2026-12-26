"""Daily Intelligence wiring: deterministic payload, Today/feed, migration v9,
news-alert freshness gate. No network."""
from datetime import datetime, timedelta, timezone

from app import db, service
from app.daily_today import build_today
from app.events import Event, Stage, dedupe_stories
from app.leads import merge_provider_news


def test_migration_v9_tables_exist(tmp_path):
    path = tmp_path / "t.db"
    assert db.init_db(path) == db.LATEST_VERSION == 9
    conn = db.connect(path)
    try:
        names = {r[0] for r in conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table'")}
    finally:
        conn.close()
    assert {"daily_events", "daily_follows", "daily_alert_dedupe",
            "daily_run_records"} <= names


def test_today_quiet_day_is_honest():
    out = service.today_view("nobody", "US")
    assert out["evidence_version"] == "daily-intelligence/1"
    assert out["summary_lines"]
    assert "free_cad" in out


def test_feed_shape_and_social_honesty():
    out = service.feed_view("nobody", "US")
    assert out["stories"] == [] or isinstance(out["stories"], list)
    assert "not whole-market" in out["coverage_note"]
    assert out["social_sources"]  # status board, unavailable labelled


def test_news_alert_requires_fresh_breaking():
    now = datetime.now(timezone.utc)
    old = {"symbol": "ACME", "sentiment": {"drivers": [
        {"title": "ACME takeover", "impact": 3.0, "freshness": "old",
         "breaking": False}], "breaking": []}}
    assert service.evaluate_alert({"kind": "news", "threshold": None}, old) is None
    fresh = {"symbol": "ACME", "sentiment": {"breaking": [
        {"title": "ACME denies takeover rumor", "impact": -1.2,
         "correction_alert_candidate": True}], "drivers": []}}
    msg = service.evaluate_alert({"kind": "news", "threshold": None}, fresh)
    assert msg and "correction" in msg


def test_complete_path_event_to_today():
    public = datetime(2025, 9, 18, tzinfo=timezone.utc)
    ev = Event(issuer_id="INTC", listing_ids=("NASDAQ:INTC",), event_type="strategic_investment",
               stage=Stage.SIGNED,
               public_time=public, primary_url="https://www.sec.gov/Archives/edgar/data/50863/000005086325000155/intc-20250915.htm")
    assert not ev.is_knowable(datetime(2025, 9, 16, tzinfo=timezone.utc))
    assert ev.is_knowable(public + timedelta(hours=1))
    clusters = dedupe_stories([ev, ev.revised(revision=2)])
    assert len(clusters) == 1
    model = build_today(public + timedelta(days=1), candidates=(),
                        last_successful_check=public, free_cad=0.0,
                        checked=("INTC",), missing=())
    assert model.quiet_day is True


def test_merge_provider_news_ranks_before_truncate():
    now = datetime.now(timezone.utc)
    items = [{"title": f"Old story {i}", "url": f"https://example.com/{i}",
              "source": "Wire", "published_at": (now - timedelta(days=3)).isoformat()}
             for i in range(20)]
    items.append({"title": "ACME files 8-K strategic investment",
                  "url": "https://www.sec.gov/Archives/edgar/data/1/x.htm",
                  "source": "SEC EDGAR", "published_at": now.isoformat()})
    merged = merge_provider_news(items, symbol="ACME", limit=5, now=now)
    assert merged["stories_before_truncate"] >= 5
    assert any("8-K" in s.get("title", "") or "8-K" in str(s) for s in merged["items"])
