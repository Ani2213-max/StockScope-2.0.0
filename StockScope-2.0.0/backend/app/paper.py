"""Forward paper report. No brokerage actions. Use only evidence captured after issuance."""
from __future__ import annotations

from collections import Counter
from datetime import datetime
import json
import math
import time

from . import eligibility as feed
from .backtest import _max_drawdown
from .db import db_session


def init(db=None):
    # Paper tables are versioned migration 8 in app.db (applied by
    # init_db()); kept as a no-op shim for existing callers.
    return None


def issue(db,owner,plan):
    # Only the first confirmation of each immutable revision enters this track.
    signal = {key: plan[key] for key in ("market","currency","checked_at","limit","stop","target","expires_at","size")}
    db.execute("""INSERT OR IGNORE INTO paper_results(owner,setup_id,listing_id,signal)
                  VALUES(?,?,?,?)""",(owner,plan["id"],plan["listing_id"],json.dumps(signal,allow_nan=False)))


def _dates(signal):
    market = signal["market"]
    cal = feed.calendar(market)
    day = datetime.fromtimestamp(signal["checked_at"],feed.EAST).date().isoformat()
    expiry = datetime.fromtimestamp(signal["expires_at"],feed.EAST).date().isoformat()
    return [str(x.date()) for x in cal.sessions_in_range(day,expiry)[1:]]


def _result(signal,bars,bench,now):
    """No use of the issuance day's high/low, which could predate the signal."""
    dates = _dates(signal)
    if not dates:
        return {"state":"missed"}
    usable = feed.session(signal["market"],now)["last_session"]
    entry = None
    for i,date in enumerate(dates):
        if not usable or date > usable:
            return None
        b = bars.get(date,{})
        if any(not feed.finite(b.get(k)) or b[k]<=0 for k in ("open","low","high","close")):
            return None
        op,stop,target = b["open"],signal["stop"],signal["target"]
        if entry is None:
            if not stop < op <= signal["limit"]:
                return {"state":"missed"}
            entry = op
        if op <= stop or op >= target:
            exit_price = op
        elif b["low"] <= stop:
            exit_price = stop
        elif b["high"] >= target:
            exit_price = target
        elif date == dates[-1]:
            exit_price = b["close"]
        else:
            continue
        size = signal["size"]
        friction = size["friction"]
        fee = size["fee_cad"]/size["fx"]/size["units"]
        net = (exit_price*(1-friction)-fee)/(entry*(1+friction)+fee)-1
        first = bench.get(dates[0],{}).get("open")
        last = bench.get(date,{}).get("close")
        passive = 100*(last/first-1) if first and last else None
        return dict(state="closed", start=dates[0],end=date,days=i+1, net=100*net, passive=passive)
    return None


def capture(snapshot,benchmark):
    """Attach the first completed outcome. Rescanning never changes a closed result."""
    with db_session() as db:
        if not db.execute("SELECT 1 FROM sqlite_master WHERE name='paper_results'").fetchone():
            return
        pending = db.execute("""SELECT * FROM paper_results WHERE listing_id=? AND outcome IS NULL""",
                             (snapshot["listing_id"],)).fetchall()
        if not pending:
            return
        rows = {b["date"]:b for b in snapshot["chart"][-61:]}
        bench = {}
        if benchmark is not None and not benchmark.empty:
            for index,row in benchmark.tail(61).iterrows():
                o,c = row.get("Open"),row.get("Close")
                if o and c and math.isfinite(o) and math.isfinite(c):
                    bench[str(index)[:10]] = dict(open=float(o),close=float(c))
        for p in pending:
            result = _result(json.loads(p["signal"]),rows,bench,time.time())
            if result:
                db.execute("""UPDATE paper_results SET outcome=? WHERE owner=? AND setup_id=? AND outcome IS NULL""",
                           (json.dumps(result),p["owner"],p["setup_id"]))


def _stats(rows,market,now):
    outcomes = []
    missing = opened = missed = overlap = 0
    for row in rows:
        signal = json.loads(row["signal"])
        if signal["market"] != market:
            continue
        if not row["outcome"]:
            if signal["expires_at"] < now:
                missing += 1
            else:
                opened += 1
            continue
        out = json.loads(row["outcome"])
        if out["state"] == "missed":
            missed += 1
        elif outcomes and outcomes[-1]["end"] >= out["start"]:
            overlap += 1
        else:
            outcomes.append(out)
    n = len(outcomes)
    returns = [r["net"] for r in outcomes]
    passive = [r["passive"] for r in outcomes if r["passive"] is not None]
    def compound(xs):
        return round((math.prod(1+x/100 for x in xs)-1)*100,2) if xs else None
    exposure = None
    if n:
        window = feed.calendar(market).sessions_in_range(outcomes[0]["start"],outcomes[-1]["end"])
        exposure = round(100*sum(o["days"] for o in outcomes)/len(window),2)
    return dict(currency="CAD" if market=="CA" else "USD",benchmark="XIC.TO" if market=="CA" else "SPY",
                sample_size=n, expectancy_pct=round(sum(returns)/n,2) if n else None,
                worst_pct=round(min(returns),2) if n else None, drawdown_pct=round(_max_drawdown(returns),2) if n else None,
                time_in_market_pct=exposure,return_pct=compound(returns),benchmark_pct=compound(passive) if len(passive)==n else None,
                cash_pct=0,out_of_sample_pct=compound(returns[int(.6*n):]) if n>=10 else None,missing=missing,open=opened,
                benchmark_missing=n-len(passive),missed=missed,overlap=overlap)


def report(owner):
    now=time.time()
    with db_session() as db:
        counts=Counter("Expired" if r["active"] and r["expires_at"]<=now else r["state"] for r in
                       db.execute("SELECT active,state,expires_at FROM setups WHERE owner=?",(owner,)))
        rows=db.execute("SELECT * FROM paper_results WHERE owner=? ORDER BY json_extract(signal,'$.checked_at'),setup_id",
                        (owner,)).fetchall()
    return dict(version=1,issued=sum(counts.values()),expired=counts["Expired"],invalidated=counts["Invalidated"],
                states=dict(counts),confirmed=len(rows),tracks=[_stats(rows,m,now) for m in ("CA","US")],
                note="Unvalidated forward paper track. First confirmation per revision, next open within limits, stop first when ambiguous. One position per currency. Net of estimated trading costs at fixed FX. Passive ETF uses the same dates at open and close before fees. Cash earns zero. Closed-trade drawdown omits intraday losses. Last 40% shown after ten results. Missing follow-up bars, incomplete coverage and survivorship bias can skew returns.")
