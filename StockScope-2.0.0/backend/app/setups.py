"""Owner-private, revisioned paper setups and evaluations.

A writer reads the money ledger and all other holds under the same SQLite write
lock. An eligible confirmation locks its own spending and risk while active.
Only the money ledger can record an actual fill.
"""
from __future__ import annotations

import json
import statistics
import time
from collections import Counter
from datetime import datetime
from decimal import Decimal
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field

from . import decision as decision_engine
from . import eligibility as feed, money, service as svc, swing
from .db import db_session, init_db
from . import paper
from .swing import d

TERMINAL = {"Filled","Cancelled","Revised","Expired","Invalidated","Entry missed","Target reached"}
Path = Literal["pullback","breakout"]


class SetupInput(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    market: Literal["US","CA"]
    symbol: str = Field(min_length=1, max_length=20)
    path: Path = "pullback"
    sessions: int = Field(ge=5, le=10, default=10)
    rationale: str = Field(default="", max_length=280)
    reserve_cad: Decimal = Field(ge=0, lt=10**12, decimal_places=2, default=Decimal(0))
    revision: int | None = Field(default=None, ge=1)


def init_setups():
    # Setup/paper tables are versioned migration 8 in app.db; databases
    # that created them unversioned are adopted in place there.
    init_db()


def reserved(owner,conn=None):
    if conn is None:
        with db_session() as db:
            return reserved(owner,db)
    if not conn.execute("SELECT 1 FROM sqlite_master WHERE name='setups'").fetchone():
        return 0
    row = conn.execute("SELECT SUM(reserve_cents) FROM setups WHERE owner=? AND active=1 AND expires_at>?",
                       (owner,time.time())).fetchone()
    return (row[0] or 0)/100


def auto_holds(owner,conn):
    """Automatic spending holds are separate from an explicitly requested dip budget."""
    if not conn.execute("SELECT 1 FROM sqlite_master WHERE name='setups'").fetchone():
        return 0
    rows = conn.execute("""SELECT payload FROM setups WHERE owner=? AND active=1 AND expires_at>?
                           AND state='Confirmed'""", (owner,time.time()))
    plans = (json.loads(row[0]) for row in rows)
    return float(sum(d(p["held_cad"]) - d(p["reserve_cad"]) for p in plans))


def _tracked(db,owner):
    return [json.loads(row[0]) for row in db.execute(
        "SELECT payload FROM setups WHERE owner=? AND active=1 ORDER BY id DESC",(owner,))]


def active(owner):
    # Include due setups so an outage cannot silently drop expiry events.
    with db_session() as db:
        return _tracked(db,owner)


def _write(db,owner,plan,note=None):
    plan["actionable"] = plan["state"] == "Confirmed"
    plan.setdefault("strategy_label",feed.STRATEGY_LABEL)
    active_now = plan["state"] not in TERMINAL
    hold = d(plan["reserve_cad"]) if active_now else d(0)
    if plan["state"] == "Confirmed":
        hold = max(hold, d(plan["size"]["required_cad"]))
    plan["held_cad"] = float(hold)
    if not active_now:
        plan["next_check"] = None
    payload = json.dumps(plan,allow_nan=False)
    db.execute("UPDATE setups SET payload=?,state=?,active=?,reserve_cents=? WHERE owner=? AND id=?",
               (payload,plan["state"],active_now,int(hold*100),owner,plan["id"]))
    if plan["state"] == "Confirmed":
        paper.issue(db,owner,plan)
    if note:
        db.execute("""INSERT INTO setup_events(owner,setup_id,state,created_at,note,symbol,market,payload)
                      VALUES(?,?,?,?,?,?,?,?)""",
                   (owner,plan["id"],plan["state"],time.time(),note,plan["symbol"],plan["market"],payload))
    return plan


def _end(db,owner,plan,state,reason):
    plan.update(state=state, reason=reason)
    return _write(db,owner,plan,reason)


def finish_fill(db,owner,setup_id,listing_id):
    """Release this reservation within the writer's transaction, including a partial fill."""
    plan = next((p for p in _tracked(db,owner) if p["id"] == setup_id),None)
    if not plan or plan["listing_id"] != listing_id or plan["expires_at"] <= time.time():
        raise HTTPException(409,"Select an active reservation for this listing.")
    held = plan["held_cad"]
    _end(db,owner,plan,"Filled","Owner linked a recorded purchase. Reservation released.")
    return held


def _spread(a):
    """Spread in bps, or None when bid/ask is missing or crossed.

    None is honest: sizing then excludes the spread and says so, and
    swing.disqualifier blocks confirmation until a reliable bid/ask exists.
    Returning 0 would pretend the spread was verified as free.
    """
    quote = a.get("quote") or {}
    bid, ask = quote.get("bid"), quote.get("ask")
    if feed.finite(bid) and feed.finite(ask) and 0 < bid <= ask:
        return (ask/bid-1)*10000
    return None


def _key(symbol,market):
    try:
        return svc.listing_id(symbol, market)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


def save(owner,data,a):
    now = time.time()
    key = _key(data.symbol,data.market)
    if a.get("listing_id") != key:
        raise HTTPException(409,"Listing changed. Reopen the correct venue.")
    plan = swing.candidate(a,data.path,data.sessions,now)
    if plan is None:
        raise HTTPException(409,"Insufficient history or no room to the next resistance level.")
    with db_session() as db:
        db.execute("BEGIN IMMEDIATE")
        tracked = _tracked(db,owner)
        old = next((p for p in tracked if p["listing_id"] == key),None)
        if (old and old["revision"] != data.revision) or (not old and data.revision):
            raise HTTPException(409,"Setup changed. Review its current revision first.")
        if old:
            if not data.rationale:
                raise HTTPException(422,"Explain why you are revising the setup.")
            _end(db,owner,old,"Revised",data.rationale)
        elif len(tracked) >= 100:
            raise HTTPException(409,"Review or end an existing plan before saving another.")
        summary = money.summary(owner,conn=db)
        available = d(summary["reservable_cad"])
        if data.reserve_cad > available:
            raise HTTPException(409,"Only uncommitted, settled CAD can be reserved.")
        plan["revision"] = db.execute(
            "SELECT COALESCE(MAX(revision),0)+1 FROM setups WHERE owner=? AND listing_id=?",(owner,key)).fetchone()[0]
        plan["id"] = db.execute("""INSERT INTO setups(owner,listing_id,revision,state,active,expires_at,reserve_cents,payload)
            VALUES(?,?,?,'Watching',1,?,?, '{}')""",
            (owner,key,plan["revision"],plan["expires_at"],int(data.reserve_cad*100))).lastrowid
        if data.rationale:
            plan["rationale"] += " " + data.rationale
        plan.update(held_cad=float(data.reserve_cad),reserve_cad=float(data.reserve_cad),checked_at=now)
        plan["spread_bps"] = _spread(a)
        plan["size"] = swing.size(plan,money.summary(owner,conn=db),tracked,_spread(a))
        plan["reason"] = feed.assess(a,now)["reason"] or plan["trigger"]
        return _write(db,owner,plan,plan["rationale"])


def _correlated(a,summary,snapshots):
    def prices(snapshot):
        return {r["date"]:r["close"] for r in swing.bars(snapshot)
                if feed.finite(r.get("close")) and r["close"]>0}
    def returns(vals,dates):
        return [vals[y]/vals[x]-1 for x,y in zip(dates,dates[1:])]
    current = prices(a)
    for lot in summary.get("positions",[]):
        key = _key(lot["symbol"],lot["market"])
        if key == a["listing_id"]:
            continue
        other = prices(snapshots.get(key,{}))
        dates = sorted(set(current) & set(other))[-31:]
        if len(dates)<21 or dates[-1] != max(current):
            return "Insufficient matching dates for portfolio correlation."
        try:
            corr = statistics.correlation(returns(current,dates),returns(other,dates))
        except statistics.StatisticsError:
            return "Correlation unavailable."
        if corr*100 >= summary["correlation_pct"]:
            return "Portfolio correlation limit reached."
    return None


def _confirmed(plan, bar):
    strong = all(feed.finite(bar.get(k)) and bar[k] > 0 for k in ("volume","avg_volume","close","low","high"))
    if not strong or bar["volume"] <= bar["avg_volume"] or bar["close"] <= plan["high"]:
        return False
    if plan["path"] == "breakout":
        return bar["low"] <= plan["high"] or plan.get("tested")
    return plan.get("tested") or bar["low"] <= plan["high"] and bar["high"] >= plan["low"]


def _state(plan,a,summary,now):
    check = feed.assess(a,now)
    quote = a.get("quote") or {}
    bar = a.get("completed_bar") or {}
    price = quote.get("price")
    if plan["expires_at"] <= now:
        return "Expired","Review window ended. Reassess the current structure."
    complete = (bar.get("date") == check["last_session"] and feed.finite(bar.get("close"))
                and check.get("last_close",0) > plan["created_at"] and (a.get("sources") or {}).get("stale") is False)
    if complete and bar["close"] < plan["stop"]:
        return "Invalidated",plan["failure"]
    if not check["eligible"]:
        # Suppress the entry, preserve the risk warning: a last-known price
        # at/below the stop is surfaced as unverified risk, never as a
        # current-price claim and never as an actionable entry.
        if feed.finite(price) and price <= plan["stop"]:
            return "Stop threatened",(
                f"Last known price {price:.2f} is at or below the stop reference "
                f"{plan['stop']:.2f}, but the feed is not eligible ({check['reason']}) "
                "Verify the current price before acting; no entry is actionable.")
        return "Watching",check["reason"]
    if price <= plan["stop"]:
        return "Stop threatened","Price is at or below the stop reference. Check existing risk."
    if plan.get("was_confirmed") and price >= plan["target"]:
        return "Target reached","Review the original paper target and any existing position."
    if complete and _confirmed(plan,bar):
        if price > plan["limit"]:
            return "Entry missed","Don’t chase. The original risk limit no longer fits."
        if price >= plan["low"]:
            blocked = swing.disqualifier(a,plan,summary,now)
            if not blocked and summary.get("positions"):
                blocked = _correlated(a,summary,{s.get("listing_id"):s for s in svc.latest_snapshots()})
            if not blocked:
                return "Confirmed","Paper setup confirmed. Recheck size and gap risk before acting."
            return "Touched",blocked
    if plan["low"] <= price <= plan["high"]:
        return "Touched","Zone touched. Wait for a completed close and stronger volume."
    if abs(price-plan["high"])/plan["high"] <= .02:
        return "Approaching","Within 2% of the watch zone. Wait for confirmation."
    return "Watching",plan["trigger"]


def evaluate(owner,symbol,market,snapshot):
    key = _key(symbol,market)
    if snapshot and (snapshot.get("listing_id") or _key(snapshot["symbol"],snapshot["market"])) != key:
        return []
    now = time.time()
    with db_session() as db:
        db.execute("BEGIN IMMEDIATE")
        tracked = _tracked(db,owner)
        plan = next((p for p in tracked if p["listing_id"] == key),None)
        if not plan:
            return []
        summary = money.summary(owner,conn=db)
        new_at = feed.timestamp((snapshot.get("quote") or {}).get("as_of_utc"))
        if plan["expires_at"] > now and (not snapshot or new_at and new_at < feed.timestamp(plan.get("price_time"))):
            return []
        plan["spread_bps"] = _spread(snapshot)
        plan["size"] = swing.size(plan,summary,tracked,plan["spread_bps"])
        previous = plan["state"]
        state,reason = _state(plan,snapshot,summary,now)
        if state == "Confirmed":
            plan["was_confirmed"] = True
        if state == "Touched":
            plan["tested"] = True
        rows = swing.bars(snapshot)
        if rows:
            plan["bars"] = rows
        quote = snapshot.get("quote") or {}
        if feed.finite(quote.get("price")):
            plan.update(price=quote["price"],price_time=quote.get("as_of_utc"))
        plan.update(state=state, reason=reason, checked_at=now,next_check=feed.session(market,now)["next_check"])
        return [_write(db,owner,plan,reason if state != previous else None)]


def _view(plan,summary,tracked,now):
    """Display/tap revalidation: a stored Confirmed state is only actionable
    while its evidence is fresh, the exchange is open and size still fits.
    Future or missing timestamps are unverified, not fresh."""
    p = dict(plan)
    p.setdefault("strategy_label",feed.STRATEGY_LABEL)
    p.setdefault("risk_warnings",[])
    if p["expires_at"] <= now:
        p.update(state="Expired",reason="Review window ended.",held_cad=0,
                 next_check=None,actionable=False,fresh=False)
    else:
        p["size"] = swing.size(p,summary,tracked,p.get("spread_bps"))
        checked_age = now-feed.timestamp(p.get("checked_at"))
        price_age = now-feed.timestamp(p.get("price_time"))
        fresh = 0 <= checked_age <= feed.MAX_AGE and 0 <= price_age <= feed.MAX_AGE
        p["fresh"] = fresh
        if p["state"] == "Confirmed" and (
            not fresh or feed.session(p["market"],now)["session"] != "open"
            or not p["size"]["units"]):
            p.update(state="Watching",
                     reason="Confirmation needs fresh evidence and affordable size.")
        p["actionable"] = p["state"] == "Confirmed" and fresh and bool(p["size"]["units"])
    return p


def overview(owner):
    now = time.time()
    with db_session() as db:
        db.execute("BEGIN")
        tracked = _tracked(db,owner)
        summary = money.summary(owner,conn=db)
        plans = [_view(p,summary,tracked,now) for p in tracked]
        history = [json.loads(row[0]) for row in db.execute(
            "SELECT payload FROM setups WHERE owner=? AND active=0 ORDER BY id DESC LIMIT 50",(owner,))]
        events = [dict(r) for r in db.execute(
            "SELECT id,setup_id,state,created_at,note,symbol,market FROM setup_events WHERE owner=? ORDER BY id DESC LIMIT 200",(owner,))]
    return dict(version=1,items=[p for p in plans if p["state"] != "Expired"],
                history=[p for p in plans if p["state"] == "Expired"]+history,journal=events,
                strategy_label=feed.STRATEGY_LABEL)


def alternatives(owner,market,symbol=None):
    """Qualified alternatives vs the original idea vs holding cash.

    Ranking is net reward per dollar of stop risk after costs, then net
    gain; every candidate is sized against the same settled free cash
    (the original reserve stays separate), so the comparison never
    allocates the same dollar twice.  The closest miss is evidence-based:
    each exclusion carries the gate it failed and a closeness score from
    measured evidence (see swing.disqualifier_detail), and the highest
    score wins — not whichever exclusion happened to be encountered last.
    """
    now = time.time()
    key = _key(symbol,market) if symbol else None
    summary = money.summary(owner)
    tracked = active(owner)
    snapshots = {s["listing_id"]:s for s in svc.latest_snapshots() if s.get("listing_id")}
    excluded = Counter()
    candidates = []
    misses = []

    def miss(a, reason, gate, closeness, evidence=None):
        excluded[reason] += 1
        score = a.get("score") if feed.finite(a.get("score")) else 0
        confidence = a.get("confidence") if feed.finite(a.get("confidence")) else 0
        misses.append({"symbol":a.get("symbol"),"listing_id":a.get("listing_id"),
                       "reason":reason,"gate":gate,"closeness":round(closeness,3),
                       "evidence":evidence or {},
                       "_tiebreak":score*confidence})

    considered = 0
    for listing,a in snapshots.items():
        if listing == key or a["market"] != market:
            continue
        considered += 1
        check = feed.assess(a,now)
        if check["reason"]:
            miss(a,check["reason"],"feed_eligibility",10,
                 {"session":check.get("session"),"last_session":check.get("last_session")})
            continue
        if any(p["listing_id"] == listing for p in tracked) or any(
            _key(lot["symbol"],lot["market"]) == listing for lot in summary["positions"]):
            miss(a,"Already held or tracked.","already_held",30)
            continue
        # The setup must predate its confirming bar. Derive levels without that bar.
        earlier = [b for b in swing.bars(a) if b["date"] < a["completed_bar"]["date"]]
        plan = swing.candidate(dict(a,chart=earlier,bars=[]),"pullback",10,now)
        if not plan:
            miss(a,"No tested range or insufficient history.","structure",35,
                 {"completed_bars":len(earlier)})
            continue
        plan["size"] = swing.size(plan,summary,tracked,_spread(a))
        detail = swing.disqualifier_detail(a,plan,summary,now)
        if detail:
            miss(a,detail["reason"],detail["gate"],detail["closeness"],detail["evidence"])
            continue
        correlated = _correlated(a,summary,snapshots)
        if correlated:
            miss(a,correlated,"correlation",65)
            continue
        price = a["quote"]["price"]
        if not _confirmed(plan,a["completed_bar"]) or not plan["low"] <= price <= plan["limit"]:
            # Passed every other gate; only confirmation/price position
            # remains.  Nearer to the entry limit is a nearer miss.
            distance = 0 if plan["low"] <= price <= plan["limit"] else \
                min(abs(price-plan["low"]),abs(price-plan["limit"]))/plan["limit"]
            miss(a,"Awaiting confirmed close and volume inside the entry limit.",
                 "confirmation",max(95.0,100-100*distance),
                 {"price":price,"low":plan["low"],"high":plan["high"],
                  "limit":plan["limit"],"distance_pct":round(distance*100,2)})
            continue
        plan.update(state="Confirmed",actionable=True,checked_at=now,
                    reason="Net reward per dollar of stop risk, after costs.",
                    overlap="A ten-session hold can outlast the preferred trigger. Its reserve stays separate.")
        candidates.append(plan)
    candidates.sort(key=lambda p:(p["size"]["reward_risk"],p["size"]["gain_cad"]),reverse=True)
    for index,plan in enumerate(candidates[:3]):
        plan["rank"] = index+1
    closest = max(misses,key=lambda m:(m["closeness"],m["_tiebreak"])) if misses else None
    if closest:
        closest = {k:v for k,v in closest.items() if not k.startswith("_")}
    original = next((_view(p,summary,tracked,now) for p in tracked
                     if key and p["listing_id"] == key),None)
    comparison = {
        "cash":{"free_cad":summary["free_cad"],"reserved_cad":summary.get("reserved_cad"),
                "decision":"Holding cash risks C$0 and keeps the original reserve intact."},
        "original":({k:original.get(k) for k in
                     ("symbol","listing_id","state","actionable","low","high","limit",
                      "stop","target","reserve_cad","held_cad","expires_at")}
                    | {"size":original.get("size")}) if original else None,
        "alternatives":[{"rank":p["rank"],"symbol":p["symbol"],"listing_id":p["listing_id"],
                         "reward_risk":p["size"]["reward_risk"],
                         "gain_cad":p["size"]["gain_cad"],"loss_cad":p["size"]["loss_cad"],
                         "required_cad":p["size"]["required_cad"]}
                        for p in candidates[:3]],
        "ranking":"Net reward per dollar of stop risk after costs, then net gain. "
                  "Each alternative is sized against the same free cash; compare one at a time.",
    }
    coverage_detail = {"considered":considered,"qualified":len(candidates),
                       "excluded":sum(excluded.values()),"excluded_by_reason":dict(excluded),
                       "note":"Snapshots considered in this market; coverage is not odds of profit."}
    return dict(version=1,items=candidates[:3],coverage=considered,
                coverage_detail=coverage_detail,excluded=dict(excluded),
                checked_at=now,
                closest_miss=(f"{closest['symbol']}: {closest['reason']}"
                              if closest else None),
                closest_miss_detail=closest,comparison=comparison,
                cash_cad=summary["free_cad"],strategy_label=feed.STRATEGY_LABEL,
                next_check=feed.session(market,now)["next_check"],
                decision="Compare paper setups one at a time." if candidates else "Keep cash. No eligible alternative.")


def detail(owner,a,path):
    key = a["listing_id"]
    now = time.time()
    summary = money.summary(owner)
    tracked = active(owner)
    saved = next((_view(p,summary,tracked,now) for p in tracked if p["listing_id"]==key),None)
    draft = swing.candidate(a,path,10,now)
    if draft:
        draft["size"] = swing.size(draft,summary,tracked,_spread(a))
        draft["reason"] = feed.assess(a,now)["reason"] or draft["trigger"]
    positions = [p for p in summary["positions"] if _key(p["symbol"],p["market"])==key]
    qty = sum(d(p["quantity"]) for p in positions)
    basis = float(sum(d(p["quantity"])*d(p["avg_cost"]) for p in positions)/qty) if qty else None
    price = a.get("price")
    exposure = float(qty*d(price)) if qty and price else None
    change = "No previous assessment."
    if saved and saved["initial_price"] and price:
        change = f"Since revision {saved['revision']}, price moved {price-saved['initial_price']:+.2f} {a['currency']}. Rating {saved['initial_verdict']} → {a['verdict']}."
    elif qty and price:
        change = f"Price is {price-basis:+.2f} per share versus your basis."
    state = (saved or {}).get("state")
    # Decision Engine v2 headline: holder-aware, decisive, WAIT only when
    # genuinely stretched.  The saved plan's own state stays separate in
    # ``saved.state``; eligibility/disqualifier gates are unchanged.
    free_cad = summary.get("free_cad")
    risk_cad = summary.get("risk_cad")
    card = decision_engine.decide(
        a, position={"quantity": float(qty), "avg_cost": basis} if qty else None,
        cash=free_cad if a.get("currency") == "CAD" else None,
        risk_pct=(min(5.0, 100 * risk_cad / free_cad)
                  if free_cad and risk_cad else None))
    decision = card["verdict"]
    extension = (a.get("indicators") or {}).get("extension_atr")
    stretch = (f"{extension:+.2f} typical daily ranges from the 20-session average. Above +2 is stretched."
               if extension is not None else "Trend extension unavailable.")
    # Short deterministic chat answers tied to this assessment and plan;
    # available with no model configured and used to validate model replies.
    from . import coach
    plan = saved or draft
    quick = {name:coach.deterministic_answer(question,a,plan,now=now)["answer"]
             for name,question in (("why_wait","Why wait?"),
                                   ("what_changed","What changed?"),
                                   ("what_risking","What am I risking?"))}
    return dict(version=1,saved=saved,candidate=draft,decision=decision,
                headline_verdict=decision,decision_engine=card,plan_state=state,
                change=change,basis=basis,exposure=exposure,
                stretch=stretch,eligibility=feed.assess(a,now),
                risk_warnings=feed.risk_warnings(a),quick_answers=quick,
                strategy_label=feed.STRATEGY_LABEL,
                reason=(saved or draft or {}).get("reason") or "Insufficient price structure.")


def router_for(auth):
    router = APIRouter()

    @router.get("/paper")
    def performance(owner: str=Depends(auth)):
        return paper.report(owner)

    @router.post("/setups/{market}/{symbol}/recheck")
    def recheck(market: str,symbol: str,owner: str=Depends(auth)):
        _key(symbol,market)
        a = svc.analyze_stock(symbol,market,scheduled=True,use_cache=False,peer_universe_fallback=False)
        plans = evaluate(owner,symbol,market,a)
        result = detail(owner,a,"pullback")
        if plans and plans[0]["state"] in TERMINAL:
            result.update(saved=plans[0],plan_state=plans[0]["state"],reason=plans[0]["reason"])
        return result

    @router.get("/setups")
    def index(owner: str=Depends(auth)):
        return overview(owner)

    @router.get("/setups/{market}/{symbol}")
    def get(market: str,symbol: str,path: Path="pullback",owner: str=Depends(auth)):
        _key(symbol,market)
        return detail(owner,svc.analyze_stock(symbol,market,scheduled=True,peer_universe_fallback=False),path)

    @router.post("/setups")
    def create(data: SetupInput,owner: str=Depends(auth)):
        _key(data.symbol,data.market)
        a = svc.analyze_stock(data.symbol,data.market,scheduled=True,peer_universe_fallback=False)
        return save(owner,data,a)

    @router.delete("/setups/{setup_id}")
    def cancel(setup_id: int,owner: str=Depends(auth)):
        with db_session() as db:
            db.execute("BEGIN IMMEDIATE")
            plan = next((p for p in _tracked(db,owner) if p["id"]==setup_id),None)
            if not plan:
                raise HTTPException(404,"No active setup found.")
            return _end(db,owner,plan,"Cancelled","Owner stopped tracking. Cash released.")

    @router.get("/alternatives/{market}/{symbol}")
    def compare(market: str,symbol: str,owner: str=Depends(auth)):
        return alternatives(owner,market,symbol)

    return router
