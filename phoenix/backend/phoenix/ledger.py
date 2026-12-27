"""Immutable hash-chained prediction ledger + champion/challenger."""
import hashlib, json
from . import VERSION

def _hash(entry):
    return hashlib.sha256(json.dumps(entry, sort_keys=True).encode()).hexdigest()[:16]

def append(ledger, symbol, verdict, score=None, engine="challenger", ts=""):
    ledger = list(ledger or [])
    e = {"ts": ts, "symbol": str(symbol).upper(), "verdict": verdict, "score": score,
         "version": VERSION, "engine": engine,
         "prev": ledger[-1]["hash"] if ledger else "GENESIS"}
    e["hash"] = _hash(e); ledger.append(e); return ledger

def verify(ledger):
    prev = "GENESIS"
    for i, e in enumerate(ledger or []):
        if e.get("prev") != prev: return {"ok": False, "at": i}
        body = {k: e[k] for k in ("ts","symbol","verdict","score","version","engine","prev")}
        if _hash(body) != e.get("hash"): return {"ok": False, "at": i}
        prev = e["hash"]
    return {"ok": True, "count": len(ledger or [])}

def champion_challenger(ledger, outcomes=None):
    agg = {}
    for e in ledger or []:
        a = agg.setdefault(e["engine"], {"n": 0, "scored": 0, "sum": 0.0}); a["n"] += 1
        if outcomes and e["hash"] in outcomes:
            a["scored"] += 1; a["sum"] += outcomes[e["hash"]]
    for a in agg.values():
        a["avg_return_pct"] = a["sum"] / a["scored"] if a["scored"] else None
    return {"engines": agg, "note": "No promotion under 30 scored predictions; champion = cash until then."}
