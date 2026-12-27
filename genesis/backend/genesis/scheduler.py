"""Scheduler logic — pure functions, tested locally, NOT HOSTED."""
from datetime import datetime, time
try:
    from zoneinfo import ZoneInfo; TORONTO=ZoneInfo("America/Toronto")
except Exception: TORONTO=None
def due_jobs(now=None):
    now=now or (datetime.now(TORONTO) if TORONTO else datetime.now())
    jobs=[]; wd=now.weekday()<5; t=now.time()
    if wd and time(8,0)<=t<time(8,5): jobs.append("morning_briefing_email")
    if wd and time(9,30)<=t<time(16,0) and now.minute<5: jobs.append("intraday_meaningful_change_check")
    if wd and time(16,5)<=t<time(16,10): jobs.append("paper_lab_automated_run")
    if wd and time(16,10)<=t<time(16,15): jobs.append("ledger_scoring_review")
    return jobs
