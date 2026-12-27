"""Scheduler logic — tested locally, NOT HOSTED (no free/no-card host). Pure functions."""
from datetime import datetime, time
try:
    from zoneinfo import ZoneInfo
    TORONTO = ZoneInfo("America/Toronto")
except Exception:  # pragma: no cover
    TORONTO = None

def due_jobs(now=None):
    """Return job names due at `now` (Toronto). Email briefings are the live substitute."""
    now = now or (datetime.now(TORONTO) if TORONTO else datetime.now())
    jobs = []
    if now.weekday() < 5 and time(8, 0) <= now.time() < time(8, 5):
        jobs.append("morning_briefing_email")
    if now.weekday() < 5 and time(9, 30) <= now.time() < time(16, 0) and now.minute < 5:
        jobs.append("intraday_meaningful_change_check")
    if now.weekday() < 5 and time(16, 5) <= now.time() < time(16, 10):
        jobs.append("ledger_scoring_review")
    return jobs
