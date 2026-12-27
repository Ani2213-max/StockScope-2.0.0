"""Export / backup with checksum. Restore verifies before trusting anything."""
import hashlib, json
from . import VERSION
from . import ledger as ledger_mod
def export_state(state):
    payload=json.dumps(state,sort_keys=True)
    return {"format":"genesis-export-v1","version":VERSION,"state":state,
            "sha256":hashlib.sha256(payload.encode()).hexdigest()}
def verify_export(blob):
    if not isinstance(blob,dict) or blob.get("format")!="genesis-export-v1":
        return {"ok":False,"reason":"unknown format"}
    payload=json.dumps(blob.get("state"),sort_keys=True)
    if hashlib.sha256(payload.encode()).hexdigest()!=blob.get("sha256"):
        return {"ok":False,"reason":"checksum mismatch — backup altered or corrupted"}
    led=(blob.get("state") or {}).get("ledger")
    if led is not None:
        v=ledger_mod.verify(led)
        if not v["ok"]: return {"ok":False,"reason":f"ledger verify failed at {v.get('at')}"}
    return {"ok":True,"reason":"checksum + ledger verified"}
def backup_filename(ts): return f"genesis-backup-{ts.replace(':','').replace('-','')}.json"
