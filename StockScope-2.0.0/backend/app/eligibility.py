"""Exchange clock and evidence checks shared by read, evaluation and dispatch.

One policy for generation, display, alert evaluation, dispatch and tap:
a stale, incomplete, closed, unverified, unknown-delay or incompatible
quote is never eligible, and eligibility alone is never an actionable
entry.  Entry confirmation additionally requires the swing disqualifier
(bid/ask, earnings calendar, sizing, reward/risk) in app/swing.py.
"""
from __future__ import annotations

import math
import time
from datetime import datetime
from functools import lru_cache
from zoneinfo import ZoneInfo

import exchange_calendars as xc

EAST = ZoneInfo("America/Toronto")
MAX_AGE = 300
# The 5-10 session swing strategy has no independently verified predictive
# performance.  Every surface that shows its levels must carry this label.
STRATEGY_LABEL = "Unvalidated paper research — not a validated strategy, order or recommendation."
DISCLAIMER = ("Educational market research only. Not personalized financial advice. "
              "Market data may be delayed or incomplete; stops can fill worse than expected.")


@lru_cache(maxsize=2)
def calendar(market):
    return xc.get_calendar({"US": "XNYS", "CA": "XTSE"}[market])


def session(market, now=None):
    """Exchange session clock.  Holidays, early closes and DST come from the
    exchange calendar (XNYS/XTSE), never from weekday arithmetic.

    ``last_session``/``completed_session`` is the most recent session whose
    close has passed; during today's session it is the prior session, after
    today's close (or on a weekend/holiday) it is the latest completed day.
    ``next_session`` is today's session while it is still ahead/open, else
    the following session.  ``early_close`` describes that next/current
    session (regular XNYS/XTSE sessions run 6.5 hours).
    """
    now = time.time() if now is None else now
    try:
        if not finite(now):
            raise ValueError("invalid clock")
        cal = calendar(market)
        date = datetime.fromtimestamp(now, EAST).date().isoformat()
        day = cal.date_to_session(date, direction="next")
        start = cal.session_open(day).timestamp()
        close = cal.session_close(day).timestamp()
        opened = start <= now < close
        if now >= close:
            day = cal.next_session(day)
            start = cal.session_open(day).timestamp()
            close = cal.session_close(day).timestamp()
        previous = cal.previous_session(day)
        return {"session": "open" if opened else "closed",
                "last_session": str(previous.date()),
                "completed_session": str(previous.date()),
                "last_close": cal.session_close(previous).timestamp(),
                "next_session": str(day.date()), "open": start, "close": close,
                "early_close": (close - start) < 6.5 * 3600 - 60,
                "next_check": min(close, now + MAX_AGE) if opened else start}
    except (KeyError, TypeError, ValueError, OverflowError):
        return {"session": "unknown", "next_check": None, "last_session": None,
                "completed_session": None, "last_close": None, "next_session": None,
                "open": None, "close": None, "early_close": None}


def expiry(market, sessions, now=None):
    """Close of the ``sessions``-th session counting the current/next one."""
    if type(sessions) is not int or not 1 <= sessions <= 60:
        raise ValueError("sessions must be an integer between 1 and 60")
    cal = calendar(market)
    day = session(market, now)["next_session"]
    if day is None:
        raise ValueError("unknown market")
    return cal.session_close(cal.sessions_window(day, sessions)[-1]).timestamp()


def timestamp(value):
    # bool is an int subclass; True/False are never timestamps.
    if type(value) in (float, int) and math.isfinite(value) and value > 0:
        return float(value)
    if isinstance(value, str):
        try:
            dt = datetime.fromisoformat(value.strip())
            if dt.tzinfo:
                stamp = dt.timestamp()
                return stamp if stamp > 0 else 0
        except (ValueError, OverflowError):
            pass
    return 0


def finite(value):
    return type(value) in (int, float) and math.isfinite(value)


def _zero_delay(value):
    """Only an explicit numeric zero verifies a realtime claim.

    Missing, ``None``, string or boolean delay metadata is unknown delay.
    """
    return type(value) in (int, float) and math.isfinite(value) and value == 0


def refresh_quote(quote, now=None):
    """Re-evaluate age without changing either of the provider/cache clocks.

    A quote may keep the ``realtime`` label only while both the provider
    timestamp and the retrieval timestamp are fresh, the delay is verified
    as exactly zero, and any quoted bid/ask is not crossed or non-positive.
    Anything else is relabelled stale/delayed so display, evaluation,
    dispatch and tap all see the same status.
    """
    now = time.time() if now is None else now
    q = dict(quote) if isinstance(quote, dict) else {}
    as_of = timestamp(q.get("as_of_utc"))
    retrieved = timestamp(q.get("retrieved_at_utc"))
    age = now - as_of if as_of else None
    cached = now - retrieved if retrieved else None
    q["age_minutes"] = round(age / 60, 1) if age is not None and age >= 0 else None
    bid, ask = q.get("bid"), q.get("ask")
    crossed = (finite(bid) and finite(ask) and (bid <= 0 or ask < bid))
    if q.get("data_status") == "realtime":
        if crossed:
            q.update(data_status="stale",
                     delay_label="Crossed or invalid bid/ask. Treat as unverified.")
        elif not (age is not None and 0 <= age <= MAX_AGE
                  and cached is not None and 0 <= cached <= MAX_AGE):
            q.update(data_status="stale",
                     delay_label="Provider or cache timestamp missing or stale")
        elif not _zero_delay(q.get("delay_seconds")):
            q.update(data_status="delayed",
                     delay_label="Zero delay unverified. Treat as delayed.")
    return q


def risk_warnings(snapshot):
    """Preserve stated risks even when the feed is ineligible.

    Suppressing an entry must never suppress the warning that came with it.
    """
    if not isinstance(snapshot, dict):
        return []
    warnings = []
    for key in ("key_risks", "risk_warnings", "warnings"):
        value = snapshot.get(key)
        if isinstance(value, (list, tuple)):
            warnings.extend(str(item) for item in value if item)
        elif isinstance(value, str) and value:
            warnings.append(value)
    return list(dict.fromkeys(warnings))[:8]


def _incompatible_listing(snapshot, quote):
    """True when quote identity fields, when present, name another listing."""
    snap_id, quote_id = snapshot.get("listing_id"), quote.get("listing_id")
    if snap_id and quote_id and str(snap_id) != str(quote_id):
        return True
    snap_sym = str(snapshot.get("provider_symbol") or snapshot.get("symbol") or "").upper()
    quote_sym = str(quote.get("provider_symbol") or quote.get("symbol") or "").upper()
    if snap_sym and quote_sym and snap_sym != quote_sym:
        # Display symbols strip .TO; accept a bare/display pair, reject others.
        if not (snap_sym.startswith(quote_sym + ".") or quote_sym.startswith(snap_sym + ".")):
            return True
    return False


def assess(snapshot, now=None):
    """An eligible feed is necessary but insufficient for a paper entry.

    ``actionable`` is always False here: only a saved setup that also
    passes swing.disqualifier (spread, earnings, sizing, reward/risk,
    correlation) at confirmation time may become actionable.
    """
    now = time.time() if now is None else now
    snapshot = snapshot if isinstance(snapshot, dict) else {}
    market = snapshot.get("market")
    clock = session(market, now)
    q = snapshot.get("quote")
    bar = snapshot.get("completed_bar")
    sources = snapshot.get("sources")
    warnings = risk_warnings(snapshot)
    reason = None
    if clock["session"] != "open":
        reason = "Exchange closed or unknown. Review after the next open."
    elif not isinstance(q, dict) or not finite(q.get("price")) or q["price"] <= 0:
        reason = "No valid price."
    elif _incompatible_listing(snapshot, q):
        reason = "Quote is for a different listing."
    elif q.get("market_session") != "Open" or q.get("currency") != ("CAD" if market == "CA" else "USD"):
        reason = "Incompatible currency or trading session."
    elif timestamp(q.get("as_of_utc")) < clock["open"] or refresh_quote(q, now).get("data_status") != "realtime":
        reason = "Quote delayed, stale or missing a verified timestamp."
    elif not any(k in snapshot for k in ("snapshot_at", "generated_at_utc")) or any(
            not 0 <= now - timestamp(snapshot[k]) <= MAX_AGE
            for k in ("snapshot_at", "generated_at_utc") if k in snapshot):
        # A fresh quote grafted onto undated analysis is incomplete evidence:
        # indicators/fundamentals could be arbitrarily old.
        reason = "Cached analysis has expired or is undated."
    elif not isinstance(sources, dict) or sources.get("stale") is not False or (
            "feed_healthy" in q and q.get("feed_healthy") is not True):
        reason = "Feed health unavailable."
    elif not isinstance(bar, dict) or bar.get("date") != clock["last_session"] \
            or not finite(bar.get("close")) or bar["close"] <= 0:
        reason = "Last completed session unavailable."
    elif not finite(bar.get("volume")) or bar["volume"] < 100000:
        reason = "Liquidity under 100,000 shares or unknown."
    if isinstance(q, dict) and reason is None:
        bid, ask = q.get("bid"), q.get("ask")
        if not (finite(bid) and finite(ask) and 0 < bid <= q["price"] <= ask):
            warnings.append("No reliable bid/ask: a paper entry cannot confirm.")
        fundamentals = snapshot.get("fundamentals") or {}
        if isinstance(fundamentals, dict) and fundamentals.get("asset") != "etfs" \
                and fundamentals.get("earnings_verified") is not True:
            warnings.append("Earnings calendar unverified: a paper entry cannot confirm.")
    return dict(clock, eligible=reason is None, actionable=False, reason=reason,
                warnings=warnings, strategy_label=STRATEGY_LABEL)
