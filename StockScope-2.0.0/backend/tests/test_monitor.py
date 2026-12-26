"""Offline checks. A fake accepting provider does not verify phone delivery."""
import base64
import json
import time
import uuid
from pathlib import Path

import pytest
from cryptography.fernet import Fernet
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec
from fastapi import FastAPI, Header
from fastapi.testclient import TestClient

from app.db import db_session


def test_shell_only_worker():
    script = (Path(__file__).parents[1] / "app/web/sw.js").read_text()
    assert 'startsWith("stockscope-shell-")' in script
    assert 'showNotification(' in script
    assert 'notificationclick' in script
    assert 'skipWaiting(' not in script


@pytest.fixture
def monitor(monkeypatch):
    from app import monitor as m

    def authenticated(x_owner: str = Header("one")):
        return x_owner

    m.init_monitor()
    app = FastAPI()
    app.include_router(m.router_for(authenticated))
    client = TestClient(app)
    monkeypatch.setenv("STOCKSCOPE_PUSH_KEY", Fernet.generate_key().decode())
    monkeypatch.setenv("STOCKSCOPE_JOB_SECRET", "test" * 12)
    key = ec.generate_private_key(ec.SECP256R1())
    pub = key.public_key().public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)
    monkeypatch.setenv("VAPID_PUBLIC_KEY", base64.urlsafe_b64encode(pub).decode().rstrip("="))
    monkeypatch.setenv("VAPID_PRIVATE_KEY", base64.urlsafe_b64encode(key.private_numbers().private_value.to_bytes(32, "big")).decode())
    monkeypatch.setenv("VAPID_SUBJECT", "mailto:test@example.org")
    return m, client


def test_transition_rearm_restart_and_owner_scope(monitor):
    m, c = monitor
    assert c.post("/jobs/monitor").status_code == 401
    assert c.put("/monitor", json={"enabled": True}).is_success
    assert c.get("/monitor").json()["status"]["state"] == "Awaiting scheduler"

    def record(state):
        m.transition("one", "watch:TSLA", state, "risk", "Review holding" if state else None)

    record("risk")
    m.init_monitor()  # simulated restart
    record("risk")
    assert c.get("/monitor").json()["unread"] == 1
    record("")
    record("risk")
    assert c.get("/monitor").json()["unread"] == 2
    event = c.get("/monitor/inbox").json()["items"][0]
    assert c.post("/monitor/inbox/" + event["id"], headers={"X-Owner": "two"}).status_code == 404
    assert c.get("/monitor/inbox", headers={"X-Owner": "two"}).json()["items"] == []
    assert c.post("/monitor/inbox/" + event["id"]).is_success
    assert c.get("/monitor").json()["unread"] == 1
    assert c.put("/monitor", json={"enabled": False}).is_success
    record("")
    record("risk")
    assert c.get("/monitor").json()["unread"] == 1


def register(c):
    request = dict(installation=str(uuid.uuid4()), subscription={
        "endpoint": "https://" + "web.push.apple.com/" + uuid.uuid4().hex,
        "keys": {"p256dh": c.get("/monitor").json()["public_key"], "auth": base64.urlsafe_b64encode(uuid.uuid4().bytes).decode()}})
    assert c.post("/monitor/subscription", json=request).is_success
    return request


def test_retry_expiry_encryption_revoke(monitor, monkeypatch):
    m, c = monitor
    c.put("/monitor", json=dict(enabled=True, quiet_start=0, quiet_end=0))
    body = register(c)
    c.put("/monitor", json=dict(enabled=True), headers={"X-Owner": "two"})
    assert c.post("/monitor/subscription", json=body, headers={"X-Owner": "two"}).status_code == 409
    body["subscription"]["endpoint"] = "https://localhost.example.org/path"
    assert c.post("/monitor/subscription", json=body).status_code == 400
    calls = []

    def fake_push(sealed, payload, ttl):
        assert b"endpoint" not in sealed
        assert "PRIVATE" not in json.dumps(payload)
        calls.append(payload)
        return [429, 201, 410][len(calls)-1]

    monkeypatch.setattr(m.webpush, "send", fake_push)
    m.transition("one", "past", "Confirmed", "plans", "Expired", ttl=-1)
    m.transition("one", "today", "risk", "risk", "PRIVATE")
    m.dispatch()
    assert len(calls) == 1
    m.dispatch()
    assert len(calls) == 1  # backoff
    with db_session() as db:
        db.execute("UPDATE monitor_outbox SET due=0")
    m.dispatch()
    items = c.get("/monitor/inbox").json()["items"]
    assert items[0]["delivery"] == "Provider accepted" and items[0]["opened"] is None
    assert items[1]["delivery"] == "Expired"
    c.post("/monitor/test")
    assert c.get("/monitor").json()["status"]["devices"] == 0
    install = register(c)["installation"]
    assert c.delete("/monitor/subscription/" + install).is_success
    assert c.get("/monitor").json()["status"]["devices"] == 0


def test_quiet_hours_and_deletion(monitor):
    m, c = monitor
    hour = m.datetime.fromtimestamp(time.time(), m.TORONTO).hour
    c.put("/monitor", json=dict(enabled=True, quiet_start=hour, quiet_end=(hour + 1) % 24))
    register(c)
    m.transition("one", "watch", "risk", "risk", "Test change")
    assert c.get("/monitor/inbox").json()["items"][0]["delivery"] is None
    with db_session() as db:
        assert len(m.export(db, "one")["events"]) == 1
        m.purge(db, "one")
        assert not db.execute("SELECT * FROM monitor_devices").fetchall()
        assert not db.execute("SELECT * FROM monitor_events").fetchall()


def test_pay_to_plan_push_and_journal(monitor, monkeypatch):
    """Real signing and encryption. Only the upstream quote and HTTP transport are fakes."""
    from datetime import datetime
    import pandas as pd
    import requests
    from app import main, money, owners, service, monitor_job

    m, _ = monitor
    monkeypatch.setenv("STOCKSCOPE_DURABLE", "true")
    stamp = datetime.fromisoformat("2026-05-14T10:30:00-04:00").timestamp()
    monkeypatch.setattr(time, "time", lambda: stamp)
    day = datetime.fromtimestamp(stamp, m.TORONTO).date()
    monkeypatch.setattr(money, "today", lambda: day)
    history = [dict(date=d.date().isoformat(), open=103, low=100, close=103, high=104, volume=200000)
               for d in pd.bdate_range(end="2026-05-13", periods=60)]

    def data(symbol, market, **kwargs):
        normalized = service.normalize_symbol(symbol, market)
        quote = dict(price=100.5, currency="CAD", market_session="Open", data_status="realtime",
                     delay_seconds=0, as_of_utc=stamp, retrieved_at_utc=stamp)
        return dict(symbol=normalized, market=market, price=100.5, listing_id="CA:"+normalized,
                    signal_valid=True, verdict="Hold", quote=quote, chart=history, sources={"stale":False},
                    generated_at_utc=stamp,
                    completed_bar=history[-1], fundamentals={}, news=[])

    monkeypatch.setattr(service, "analyze_stock", data)
    packets = []

    def post(self, url, **kw):
        packets.append(kw)
        response = requests.Response()
        response.status_code = 201
        response._content = b""
        return response

    monkeypatch.setattr(requests.Session, "post", post)
    with TestClient(main.app, base_url="https://testserver") as c:
        response = c.post("/api/session", json=dict(username="demo", passphrase="synthetic test phrase", invite=owners.invite()),
                          headers={"X-StockScope": "1"})
        c.headers["X-CSRF-Token"] = response.json()["csrf"]

        def submit(path, **kwargs):
            response = c.post("/api/"+path, json=kwargs)
            assert response.is_success, response.text
            return response.json()

        submit("money/job", id="demo", name="Work", amount=500, next=day.isoformat(), frequency="monthly")
        result = submit("money/event", id="deposit", kind="pay", ref="demo:"+day.isoformat(), amount=500)
        assert result["summary"]["bank_cad"] == 500 and result["summary"]["free_cad"] == 0
        submit("money/event", id="holding", kind="opening", quantity=1, price=90, currency="CAD",
               account="Paper", symbol="HELD.TO", market="CA")
        submit("watchlist", symbol="WAVE.TO", market="CA")
        plan = submit("setups", symbol="WAVE.TO", market="CA")
        assert plan["state"] == "Watching"
        response = c.put("/api/monitor", json=dict(enabled=True, morning=False, opportunities=False))
        key = response.json()["public_key"]
        body = {"endpoint": "https://" + "web.push.apple.com/" + uuid.uuid4().hex,
                "keys":{"p256dh": key, "auth": base64.urlsafe_b64encode(uuid.uuid4().bytes).decode()}}
        submit("monitor/subscription", installation=str(uuid.uuid4()), subscription=body)
        job = {"Authorization": "Bearer " + m.job_secret()}
        assert c.post("/api/jobs/monitor", headers=job).json()["state"] == "Complete"
        assert c.post("/api/jobs/monitor", headers=job).json()["state"] == "Already claimed"
        assert len(packets) == 1
        assert packets[0]["allow_redirects"] is False and b"WAVE" not in packets[0]["data"]
        assert "authorization" in {k.lower() for k in packets[0]["headers"]}
        m.init_monitor()  # all persistent records remain available
        item, = c.get("/api/monitor/inbox").json()["items"]
        assert item["delivery"] == "Provider accepted" and item["opened"] is None
        event = submit("monitor/inbox/"+item["id"])
        assert event["current"] and event["symbol"] == "WAVE.TO"
        assert c.get("/api/monitor").json()["unread"] == 0
        assert c.get("/api/setups").json()["journal"][0]["state"] == "Touched"
        stamp += 900
        monkeypatch.setattr(monitor_job, "_fetch", lambda pair: None)
        assert c.post("/api/jobs/monitor", headers=job).json()["state"] == "Interrupted"
        status = c.get("/api/monitor").json()["status"]
        assert status["missed_cycles"] == 2 and status["state"] == "Monitoring interrupted"
        assert c.get("/api/setups").json()["journal"][0]["state"] == "Touched"


def test_external_scheduler_requires_https_and_fixed_path(monitor, monkeypatch):
    from app import schedule

    monkeypatch.setenv("STOCKSCOPE_ORIGIN", "http://example.org/")
    with pytest.raises(ValueError):
        schedule.invoke()
    monkeypatch.setenv("STOCKSCOPE_ORIGIN", "https://example.org/")

    def request(url, **kwargs):
        assert str(url) == "https://example.org/api/jobs/monitor"
        assert not kwargs["follow_redirects"]
        assert set(kwargs["headers"]) == {"Authorization"}
        return schedule.httpx.Response(200, json={"state": "Complete"}, request=schedule.httpx.Request("POST", url))

    monkeypatch.setattr(schedule.httpx, "post", request)
    schedule.invoke()


def test_dispatch_rejects_stale_confirmation(monitor, monkeypatch):
    from app import monitor_job
    m, c = monitor
    c.put("/monitor", json=dict(enabled=True, quiet_start=0, quiet_end=0))
    register(c)
    event = m.transition("one", "plan:US:X:test:1:1", "Confirmed", "plans", "Test only", "X", "US", ttl=300)
    monkeypatch.setattr(monitor_job, "_analysis", lambda pair: {"market": "US", "quote":{"data_status":"stale"}})
    monkeypatch.setattr(monitor_job.setups, "evaluate", lambda *args: [
        dict(symbol="X", market="US", id=1, revision=1, strategy="test", state="Confirmed", size={"units":2})])
    monkeypatch.setattr(m.webpush, "send", lambda *args: pytest.fail("stale confirmation reached provider"))
    m.dispatch()
    assert c.get("/monitor/inbox").json()["items"][0]["delivery"] == "Expired"
    assert not c.post("/monitor/inbox/"+event).json()["current"]
