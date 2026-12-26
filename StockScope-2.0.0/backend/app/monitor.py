"""Owner opt-in, transition journal, transactional outbox and delivery."""
from __future__ import annotations

import hmac
import json
import os
import time
import uuid
from datetime import datetime
from typing import Literal
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, Header, HTTPException
from pydantic import BaseModel, ConfigDict, Field

from . import webpush
from .db import db_session, init_db

TORONTO = ZoneInfo("America/Toronto")
INTERVAL = 300
OVERDUE = 2 * INTERVAL + 60


class Preferences(BaseModel):
    model_config = ConfigDict(extra="forbid")
    enabled: bool = False
    frequency: Literal["changes", "digest", "inbox"] = "changes"
    private: bool = True
    risk: bool = True
    plans: bool = True
    watch: bool = True
    custom: bool = True
    opportunities: bool = True
    payday: bool = True
    weekly: bool = True
    morning: bool = True
    closing: bool = True
    morning_hour: int = Field(default=8, ge=5, le=11)
    quiet_start: int = Field(default=22, ge=0, le=23)
    quiet_end: int = Field(default=7, ge=0, le=23)


def init_monitor():
    # Monitor tables are versioned migration 8 in app.db; databases that
    # created them unversioned are adopted in place there.
    init_db()


def purge(conn, owner):
    conn.execute("DELETE FROM monitor_profiles WHERE owner=?", (owner,))


def export(conn, owner):
    return {"settings": prefs(conn, owner).model_dump(),
            "events": [dict(r) for r in conn.execute("SELECT * FROM monitor_events WHERE owner=?", (owner,))]}


def prefs(db, owner):
    row = db.execute("SELECT settings FROM monitor_profiles WHERE owner=?", (owner,)).fetchone()
    return Preferences.model_validate_json(row[0]) if row else Preferences()


def _unread(db, owner):
    return db.execute("SELECT COUNT(*) FROM monitor_events WHERE owner=? AND opened IS NULL", (owner,)).fetchone()[0]


def _push_allowed(settings, category, now):
    if category == "test":
        return True
    hour = datetime.fromtimestamp(now, TORONTO).hour
    start, end = settings.quiet_start, settings.quiet_end
    if (hour - start) % 24 < (end - start) % 24:
        return False
    digest = category in ("morning", "closing", "weekly", "payday", "health")
    return settings.frequency == "changes" or (settings.frequency == "digest" and digest)


def transition(owner, topic, state, category, body, symbol=None, market=None, *,
               ttl=86400, initial=True, now=None):
    """A changed predicate creates one event even across overlapping scans.

    A false observation re-arms. Missing evidence is *not* a false observation.
    """
    now = time.time() if now is None else now
    with db_session() as db:
        db.execute("BEGIN IMMEDIATE")
        settings = prefs(db, owner)
        if not settings.enabled:
            return None
        last = db.execute("SELECT state FROM monitor_states WHERE owner=? AND topic=?", (owner, topic)).fetchone()
        if last and last[0] == state:
            return None
        db.execute("INSERT OR REPLACE INTO monitor_states VALUES(?,?,?,?)", (owner, topic, state, now))
        if not body or (not last and not initial) or not getattr(settings, category, True):
            return None
        event = uuid.uuid4().hex
        db.execute("INSERT INTO monitor_events VALUES(?,?,?,?,?,?,?,?,?,?,NULL)",
                   (event, owner, category, body, symbol, market, topic, state, now, now + ttl))
        if _push_allowed(settings, category, now):
            db.execute("""INSERT INTO monitor_outbox(event,owner,installation,due)
                SELECT ?,owner,installation,? FROM monitor_devices WHERE owner=?""", (event, now, owner))
        return event


def _still_valid(row, now):
    if now >= row["expires"]:
        return False
    with db_session() as db:
        state = db.execute("SELECT state FROM monitor_states WHERE owner=? AND topic=?",
                           (row["owner"], row["topic"])).fetchone()
    if not state or row["state"] != state[0]:
        return False
    if row["state"] in ("Confirmed", "Approaching", "Touched", "Stop threatened") or row["category"] in ("opportunities", "custom"):
        from .monitor_job import recheck
        try:
            return recheck(row) and time.time() < row["expires"]
        except Exception:
            return False
    return True


def _claim(event=None):
    now = time.time()
    with db_session() as db:
        db.execute("BEGIN IMMEDIATE")
        row = db.execute("""SELECT e.*, b.attempts,b.installation,d.sealed FROM monitor_outbox b
            JOIN monitor_events e ON b.event=e.id AND e.owner=b.owner
            JOIN monitor_devices d ON d.owner=e.owner AND d.installation=b.installation
            WHERE b.status='Queued' AND b.due<=? AND (? IS NULL OR e.id=?) ORDER BY b.due LIMIT 1""",
                         (now, event, event)).fetchone()
        if row:
            db.execute("UPDATE monitor_outbox SET due=?,attempts=attempts+1 WHERE event=? AND installation=?",
                       (now + 90, row["id"], row["installation"]))
            return dict(row)


def _deliver(row):
    if row["attempts"] >= 4 or not _still_valid(row, time.time()):
        return "Expired"
    with db_session() as db:
        owner = row["owner"]
        p = prefs(db, owner)
        unread = _unread(db, owner)
        device = db.execute("SELECT 1 FROM monitor_devices WHERE owner=? AND installation=? AND sealed=?",
                            (owner, row["installation"], row["sealed"])).fetchone()
    category = row["category"]
    if not device or not p.enabled or not getattr(p, category, True) or not _push_allowed(p, category, time.time()):
        return "Suppressed"
    message = row["body"]
    if (p.private and category != "test") or category in ("payday", "weekly", "morning", "closing"):
        message = "Your StockScope update is ready. Open the app to review."
    ttl = int(row["expires"] - time.time())
    if ttl <= 0:
        return "Expired"
    code = webpush.send(row["sealed"], {"body": message, "id": row["id"], "unread": unread}, ttl)
    if code in (404, 410):
        with db_session() as db:
            db.execute("DELETE FROM monitor_devices WHERE owner=? AND installation=? AND sealed=?",
                       (owner, row["installation"], row["sealed"]))
        return "Unsubscribed"
    if 200 <= code < 300:
        return "Provider accepted"
    if (code in (408, 429) or code >= 500) and row["attempts"] < 3:
        return "Queued"
    return "Failed"


def dispatch(event=None, limit=20):
    for _ in range(limit):
        row = _claim(event)
        if not row:
            break
        result = _deliver(row)
        with db_session() as db:
            db.execute("UPDATE monitor_outbox SET status=?,due=? WHERE event=? AND installation=?",
                       (result, time.time() + 30 * 2 ** row["attempts"], row["id"], row["installation"]))


def job_secret():
    secret = os.getenv("STOCKSCOPE_JOB_SECRET", "")
    return secret if len(secret) >= 32 else None


def summary(owner):
    now = time.time()
    with db_session() as db:
        p = prefs(db, owner)
        row = db.execute("SELECT status FROM monitor_profiles WHERE owner=?", (owner,)).fetchone()
        devices = db.execute("SELECT COUNT(*) FROM monitor_devices WHERE owner=?", (owner,)).fetchone()[0]
        unread = _unread(db, owner)
    key = webpush.public_key()
    status = dict(last_success=None, next_check=None, missed_cycles=0, covered=0, requested=0, cadence_seconds=None)
    if row:
        status.update(json.loads(row[0]))
    last = status["last_success"]
    if not p.enabled:
        state = "Off"
    elif not job_secret():
        state = "Scheduler unavailable"
    elif status.get("failed"):
        state = "Monitoring interrupted"
    elif not last:
        state = "Awaiting scheduler"
    elif now - last > OVERDUE:
        state = "Monitoring overdue"
        status["missed_cycles"] += max(0, int((now - last) / INTERVAL) - 1)
    elif status["covered"] < status["requested"]:
        state = "Partial coverage"
    else:
        state = "Scheduled"
    if state not in ("Scheduled", "Partial coverage"):
        status["next_check"] = None
    status.update(state=state, overdue_seconds=OVERDUE, push_ready=bool(key), devices=devices)
    return dict(unread=unread, status=status, settings=p.model_dump(), public_key=key)


def router_for(auth):
    router = APIRouter()

    @router.post("/jobs/monitor")
    def tick(authorization: str = Header("")):
        secret = job_secret()
        if not secret or not hmac.compare_digest(authorization.encode(), ("Bearer " + secret).encode()):
            raise HTTPException(401, "Scheduler authentication required")
        from .owners import durable
        if not durable():
            raise HTTPException(503, "Private storage disabled")
        from .monitor_job import run
        return run()

    @router.get("/monitor")
    def get(owner: str = Depends(auth)):
        return summary(owner)

    @router.put("/monitor")
    def settings(p: Preferences, owner: str = Depends(auth)):
        with db_session() as db:
            db.execute("""INSERT INTO monitor_profiles(owner,settings) VALUES(?,?)
                ON CONFLICT(owner) DO UPDATE SET settings=excluded.settings""", (owner, p.model_dump_json()))
            if not p.enabled:
                db.execute("UPDATE monitor_profiles SET status='{}' WHERE owner=?", (owner,))
                db.execute("DELETE FROM monitor_devices WHERE owner=?", (owner,))
        return summary(owner)

    @router.post("/monitor/subscription")
    def register(body: dict, owner: str = Depends(auth)):
        with db_session() as db:
            if not prefs(db, owner).enabled:
                raise HTTPException(409, "Enable monitoring first")
            webpush.subscribe(db, owner, body, time.time())
        return {"registered": True}

    @router.delete("/monitor/subscription/{installation}")
    def remove(installation: uuid.UUID, owner: str = Depends(auth)):
        with db_session() as db:
            db.execute("DELETE FROM monitor_devices WHERE owner=? AND installation=?", (owner, str(installation)))
        return {"removed": True}

    @router.post("/monitor/test")
    def test(owner: str = Depends(auth)):
        with db_session() as db:
            if db.execute("SELECT COUNT(*) FROM monitor_events WHERE owner=? AND category='test' AND created>?",
                          (owner, time.time() - 600)).fetchone()[0] >= 5:
                raise HTTPException(429, "Test limit reached. Try again in ten minutes.")
        event = transition(owner, "test", uuid.uuid4().hex, "test", "Test alert. Tap to check your inbox.", ttl=600)
        if not event:
            raise HTTPException(409, "Enable monitoring first")
        dispatch(event)
        return {"id": event}

    @router.get("/monitor/inbox")
    def inbox(before: float | None = None, owner: str = Depends(auth)):
        with db_session() as db:
            items = [dict(r) for r in db.execute("""SELECT id,category,body,symbol,market,created,expires,opened,
                (SELECT group_concat(DISTINCT status) FROM monitor_outbox WHERE event=e.id) AS delivery
                FROM monitor_events e WHERE owner=? AND created<? ORDER BY created DESC LIMIT 40""",
                                                (owner, before or time.time() + 1))]
            return {"items": items, "unread": _unread(db, owner)}

    @router.post("/monitor/inbox/{event}")
    def open_event(event: str, owner: str = Depends(auth)):
        with db_session() as db:
            row = db.execute("SELECT * FROM monitor_events WHERE owner=? AND id=?", (owner, event)).fetchone()
            if not row:
                raise HTTPException(404, "This update isn't in this account.")
            db.execute("UPDATE monitor_events SET opened=COALESCE(opened,?) WHERE id=?", (time.time(), event))
        return {"current": _still_valid(row, time.time()), "symbol": row["symbol"],
                "market": row["market"], "category": row["category"]}

    return router
