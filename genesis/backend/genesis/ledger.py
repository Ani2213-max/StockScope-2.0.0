"""SHA-256 hash-chained ledger. Tamper-EVIDENT only vs a separately kept head hash.
NOT independent, NOT notarized, proves nothing about real entry times."""
import hashlib, json
from . import VERSION
FIELDS=("ts","portfolio","symbol","decision","verdict","score","version","prev")
def _hash(entry): return hashlib.sha256(json.dumps(entry,sort_keys=True).encode()).hexdigest()
def append(ledger,ts,portfolio="genesis",symbol="CASH",decision="NO_TRADE_CASH",
           verdict="NO QUALIFYING OPPORTUNITY",score=None):
    ledger=list(ledger or [])
    e={"ts":ts,"portfolio":portfolio,"symbol":str(symbol).upper(),"decision":decision,
       "verdict":verdict,"score":score,"version":VERSION,
       "prev":ledger[-1]["hash"] if ledger else "GENESIS"}
    e["hash"]=_hash(e); ledger.append(e); return ledger
def verify(ledger):
    prev="GENESIS"
    for i,e in enumerate(ledger or []):
        if not isinstance(e,dict) or any(k not in e for k in FIELDS+("hash",)): return {"ok":False,"at":i,"reason":"malformed entry"}
        if e.get("prev")!=prev: return {"ok":False,"at":i,"reason":"prev mismatch"}
        if _hash({k:e[k] for k in FIELDS})!=e.get("hash"):
            return {"ok":False,"at":i,"reason":"hash mismatch — entry altered"}
        prev=e["hash"]
    return {"ok":True,"count":len(ledger or []),"head":prev if ledger else None,
            "honesty":"Tamper-evident only against a separately kept head hash. NOT independent."}
