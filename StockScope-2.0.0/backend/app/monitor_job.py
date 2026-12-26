"""One durable, externally invoked evaluation cycle. No in-process timers."""
from __future__ import annotations

import json
import statistics
import time
import uuid
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from decimal import Decimal
from itertools import combinations

from . import eligibility, money, service as svc, setups
from .db import db_session
from .monitor import INTERVAL, OVERDUE, TORONTO, Preferences, dispatch, transition
from .universes import UNIVERSES


def _listing(row):
    return svc.normalize_symbol(row["symbol"], row["market"]), row["market"]


def _key(plan):
    return f"plan:{plan['market']}:{plan['symbol']}:{plan['strategy']}:{plan['id']}:{plan['revision']}"


def _analysis(pair):
    # No chat, model, or peer fan-out. Providers have independent TTLs and circuit breakers.
    return svc.analyze_stock(*pair, scheduled=True, use_cache=False, peer_universe_fallback=False)


def _valid_entry(plan, snap):
    return (plan["state"] == "Confirmed" and float(plan["size"]["units"]) > 0
            and eligibility.assess(snap)["eligible"])


def _choices(owner, market):
    return {_listing(item) for item in setups.alternatives(owner, market)["items"]}


def recheck(event):
    """Check the actual owner, limits, signal and provider clocks at delivery/open."""
    pair = (event["symbol"], event["market"])
    snapshot = _analysis(pair)
    owner = event["owner"]
    if event["category"] == "custom":
        return any(event["topic"] == f"rule:{rule['id']}" and rule["enabled"]
                   and _listing(rule) == pair and svc.evaluate_alert(rule, snapshot)
                   for rule in svc.get_alerts(owner))
    if event["category"] == "opportunities":
        return eligibility.assess(snapshot)["eligible"] and pair in _choices(owner, pair[1])
    plans = setups.evaluate(owner, *pair, snapshot)
    return any(_key(plan) == event["topic"] and plan["state"] == event["state"]
               and (event["state"] != "Confirmed" or _valid_entry(plan, snapshot)) for plan in plans)


def _plans(owner, pair, snap):
    symbol, market = pair
    for plan in setups.evaluate(owner, symbol, market, snap or {}):
        state = plan["state"]
        if state == "Confirmed" and not _valid_entry(plan, snap):
            continue
        if not snap and state != "Expired":
            continue
        price = plan.get("price")
        at = f" at {price:.2f} {plan['currency']}" if eligibility.finite(price) else ""
        message = {
            "Approaching": "is near the watch zone. Wait for the confirmation rule.",
            "Touched": "reached the zone. A touch alone is not confirmation.",
            "Confirmed": f"paper buy setup confirmed{at}. Review size and downside.",
            "Invalidated": "broke the plan’s failure rule. Cancel the entry.",
            "Expired": "reached the end of the review window. Reassess the plan.",
            "Entry missed": "entry missed. Don’t chase beyond the original risk limit.",
            "Target reached": "reached the plan target. Review your holding.",
            "Stop threatened": "is near or through the stop. Review gap risk.",
        }.get(state)
        category = "risk" if state in ("Invalidated", "Stop threatened", "Target reached") else "plans"
        transition(owner, _key(plan), state, category, f"{symbol} {message}" if message else None,
                   *pair, ttl=INTERVAL if state == "Confirmed" else 86400)


def _rules(owner, rules, pair, snapshot):
    eligible = eligibility.assess(snapshot)["eligible"]
    for rule in rules:
        if _listing(rule) != pair or not rule["enabled"]:
            continue
        kind = rule["kind"]
        if kind == "news":
            if not snapshot.get("news"):
                continue
        elif kind == "earnings":
            if not snapshot.get("fundamentals", {}).get("earnings_verified"):
                continue
        elif not eligible:
            continue
        message = svc.evaluate_alert(rule, snapshot)
        state = message if message and kind == "news" else ("met" if message else "")
        transition(owner, f"rule:{rule['id']}", state, "custom",
                   f"{message} Review the evidence." if message else None, *pair,
                   ttl=3600 if kind in ("news", "earnings") else INTERVAL)


def _research(owner, pair, a, held):
    symbol, market = pair
    title = "Investment thesis" if held else "Watchlist rating"
    kind = "risk" if held else "watch"
    rating = a.get("verdict")
    if a.get("signal_valid") and rating:
        transition(owner, f"rating:{kind}:{pair}", rating, kind,
                   f"{symbol} · {title} now rated {rating}. Review evidence and timing separately.",
                   *pair, initial=held and rating == "Avoid")
    if a.get("fundamentals", {}).get("earnings_verified"):
        message = svc.evaluate_alert({"kind": "earnings", "threshold": 7}, a)
        transition(owner, f"earnings:{pair}", a["fundamentals"].get("next_earnings") if message else "",
                   kind, f"{message} Review event risk." if message else None, *pair)


def _returns(snapshot):
    series = {}
    cutoff = (snapshot.get("completed_bar") or {}).get("date")
    for row in snapshot.get("chart", [])[-63:]:
        if cutoff and row.get("date") and row["date"] <= cutoff and eligibility.finite(row.get("close")) and row["close"] > 0:
            series[row["date"]] = row["close"]
    return series


def _portfolio(owner, summary, snapshots):
    positions, sectors, charts = Counter(), Counter(), {}
    complete = True
    for holding in summary.get("positions", []):
        pair = _listing(holding)
        snap = snapshots.get(pair)
        rate = 1 if holding["currency"] == "CAD" else summary.get("fx")
        if not snap:
            complete = False
            continue
        charts[pair] = _returns(snap)
        quote = snap.get("quote", {})
        price = quote.get("price")
        if not (rate and eligibility.finite(price) and price > 0 and quote.get("currency") == holding["currency"]
                and eligibility.assess(snap)["eligible"]):
            complete = False
            continue
        value = Decimal(str(holding["quantity"])) * Decimal(str(price)) * Decimal(str(rate))
        positions[pair] += value
        sector = snap.get("sector") or holding.get("sector")
        if sector:
            sectors[sector] += value
        else:
            complete = False
    for kind, group in (("position", positions), ("sector", sectors)):
        limit = summary.get(kind + "_limit_cad")
        if not limit:
            continue
        for name, value in group.items():
            breach = value > Decimal(str(limit))
            if breach or complete:
                label = name[0] if kind == "position" else name
                transition(owner, f"{kind}:{name}", "breach" if breach else "", "risk",
                           f"{label} exceeds your {kind} cap. Review concentration." if breach else None,
                           *(name if kind == "position" else (None, None)))
    threshold = summary.get("correlation_pct")
    if threshold is None:
        return
    for left, right in combinations(sorted(charts), 2):
        days = sorted(charts[left].keys() & charts[right].keys())
        if len(days) < 31:
            continue
        def changes(prices):
            return [prices[b] / prices[a] - 1 for a, b in zip(days, days[1:])]
        try:
            correlation = statistics.correlation(changes(charts[left]), changes(charts[right]))
        except statistics.StatisticsError:
            continue
        high = correlation * 100 >= threshold
        transition(owner, f"overlap:{left}:{right}", "high" if high else "", "risk",
                   f"{left[0]} and {right[0]} move together ({correlation:.2f} over {len(days)-1} local-currency returns). Review overlap."
                   if high else None, *left)


def _digest(owner, settings, summary, plans, now, clocks):
    local = datetime.fromtimestamp(now, TORONTO)
    day = local.date().isoformat()
    with db_session() as db:
        count = db.execute("SELECT COUNT(*) FROM monitor_events WHERE owner=? AND category='risk' AND created>?",
                           (owner, now - 7 * 86400)).fetchone()[0]
    if local.hour >= settings.morning_hour:
        if any(c.get("next_session") == day for c in clocks.values()):
            transition(owner, "morning", day, "morning",
                       f"Morning plan · {len(plans)} setups to review. Check available cash before adding.")
        if summary.get("due_pay"):
            transition(owner, "payday", day, "payday", "Pay is due. Confirm the actual deposit before allocating it.")
        if local.weekday() == 6:
            transition(owner, "weekly", day, "weekly",
                       f"Weekly review · {count} risk updates over seven days. Review fills and cash commitments.")
    closed = [c for c in clocks.values() if c.get("last_session") == day]
    if closed and not any(c["session"] == "open" for c in clocks.values()):
        transition(owner, "closing", day, "closing",
                   f"After close · {len(plans)} saved setups. Check what changed before the next session.")


def _shortlist(pair):
    """Screen the rotating basket on daily data before fetching full research."""
    try:
        history, _, stale = svc.HUB.get_history(pair[0], "2y")
        if stale or history is None or len(history) < 21:
            return False
        completed = history.iloc[-21:-1]
        last = completed.iloc[-1]
        return (last["Volume"] >= 100_000 and last["Close"] > 0
                and last["Close"] >= completed["Close"].mean())
    except Exception:
        return None


def _fetch(pair):
    try:
        snap = _analysis(pair)
        completed = snap.get("completed_bar") or {}
        clock = eligibility.session(pair[1])
        if (not completed.get("date") or completed["date"] != clock["last_session"]
                or snap.get("sources", {}).get("stale") is not False):
            return None
        return snap
    except Exception:
        return None


def _rotate(items, slot, count):
    if not items:
        return []
    start = (slot * count) % len(items)
    return (items[start:] + items[:start])[:count]


def _evaluate(owner, now, settings, last, snapshots, pool):
    summary = money.summary(owner)
    plans = setups.active(owner)
    clocks = {m: eligibility.session(m, now) for m in ("US", "CA")}
    _digest(owner, settings, summary, plans, now, clocks)
    slot = int(now // INTERVAL)
    held = {_listing(p) for p in summary.get("positions", [])}
    watched = {_listing(w) for w in svc.get_watchlist(owner)}
    planned = {_listing(p) for p in plans}
    rules = svc.get_alerts(owner)
    custom = {_listing(r) for r in rules if r["enabled"]}
    previous = last.get("last_success") or 0
    current = {m for m, c in clocks.items() if c["session"] == "open"
               or (0 <= now - c.get("last_close", 0) < 3600 and previous < c["last_close"])}
    urgent = {p for p in held | planned | custom if p[1] in current}
    routine = {p for p in watched - urgent if p[1] in current and int(previous//900) != int(now//900)}
    work = _rotate(sorted(urgent), slot, 18) + _rotate(sorted(routine), slot, 6)
    requested = len(urgent | routine)
    covered = 0
    broad = []
    if settings.opportunities and int(previous//1800) != int(now//1800):
        for key in ("SP500", "TSX50"):
            market = UNIVERSES[key]["market"]
            if clocks[market]["session"] != "open":
                continue
            universe = [(svc.normalize_symbol(s, market), market) for s in UNIVERSES[key]["symbols"]]
            broad.extend(p for p in _rotate(universe, slot//6, 4) if p not in urgent | routine)
        requested += len(broad)
        for pair, passed in zip(broad, pool.map(_shortlist, broad)):
            if passed:
                work.append(pair)
            elif passed is False:
                covered += 1
    unseen = [pair for pair in work if pair not in snapshots]
    snapshots.update(zip(unseen, pool.map(_fetch, unseen)))
    personal = {}
    for pair in work:
        snap = snapshots.get(pair)
        if not snap:
            continue
        covered += 1
        personal[pair] = snap
        if pair in custom:
            _rules(owner, rules, pair, snap)
        if pair in held | watched | planned:
            _research(owner, pair, snap, pair in held)
    due = {_listing(plan) for plan in plans if plan["expires_at"] <= now}
    # Missing data must not release an existing hold or re-arm a transition.
    for pair in sorted(planned & (personal.keys() | due)):
        _plans(owner, pair, personal.get(pair))
    if held:
        _portfolio(owner, summary, personal)
    if settings.opportunities:
        for market in sorted(current):
            choices = _choices(owner, market)
            for pair, snap in personal.items():
                if pair[1] != market or not eligibility.assess(snap)["eligible"]:
                    continue
                qualifies = pair in choices
                transition(owner, f"alternative:{pair}", "qualifies" if qualifies else "", "opportunities",
                           f"{pair[0]} passes the paper swing screen. Check the setup against cash." if qualifies else None,
                           *pair, ttl=INTERVAL)
    return covered, requested


def _record(owner, last, now, covered, requested, failed):
    previous = last.get("last_attempt")
    cadence = max(0, int(now - previous)) if previous else None
    missed = max(0, round(cadence / INTERVAL) - 1) if cadence else 0
    status = dict(covered=covered, requested=requested, failed=failed, last_attempt=now,
                  last_success=last.get("last_success") if failed else now,
                  next_check=now + INTERVAL, cadence_seconds=cadence,
                  missed_cycles=last.get("missed_cycles", 0) + missed)
    problem = failed or (cadence or 0) > OVERDUE
    transition(owner, "health", "gap" if problem else "", "health",
               "Monitoring interrupted. Check coverage and timestamps before using a signal." if problem else None)
    with db_session() as db:
        db.execute("UPDATE monitor_profiles SET status=? WHERE owner=? AND json_extract(settings,'$.enabled')=1",
                   (json.dumps(status), owner))


def run():
    now = time.time()
    lease = uuid.uuid4().hex
    with db_session() as db:
        db.execute("BEGIN IMMEDIATE")
        job = db.execute("SELECT * FROM monitor_jobs WHERE slot='scan'").fetchone()
        if job and (job["until"] > now or int(job["success"] // INTERVAL) >= int(now // INTERVAL)):
            return {"state": "Already claimed"}
        db.execute("INSERT OR REPLACE INTO monitor_jobs VALUES('scan',?,?,?)",
                   (lease, now + 2 * INTERVAL, job["success"] if job else 0))
        db.execute("DELETE FROM monitor_events WHERE created<?", (now - 90 * 86400,))
        db.execute("DELETE FROM monitor_states WHERE changed<? AND topic LIKE 'rule:%' AND state=''", (now - 90 * 86400,))
        db.execute("DELETE FROM monitor_devices WHERE seen<?", (now - 180 * 86400,))
        profiles = db.execute("SELECT * FROM monitor_profiles WHERE json_extract(settings,'$.enabled')=1").fetchall()
    dispatch()
    interrupted = False
    with ThreadPoolExecutor(max_workers=3) as pool:
        snapshots = {}
        for row in profiles:
            owner, last = row["owner"], json.loads(row["status"])
            with db_session() as db:
                if not db.execute("UPDATE monitor_jobs SET until=? WHERE lease=?", (time.time()+2*INTERVAL, lease)).rowcount:
                    return {"state": "Lease expired"}
            try:
                settings = Preferences.model_validate_json(row["settings"])
                covered, requested = _evaluate(owner, now, settings, last, snapshots, pool)
                failed = requested > 0 and covered == 0
            except Exception:
                # Isolate provider / malformed data failures without logging private inputs.
                covered, requested, failed = 0, 0, True
            _record(owner, last, now, covered, requested, failed)
            interrupted |= failed
            dispatch()
    with db_session() as db:
        db.execute("UPDATE monitor_jobs SET success=?,until=0 WHERE lease=?", (now, lease))
    return {"state": "Interrupted" if interrupted else "Complete"}
