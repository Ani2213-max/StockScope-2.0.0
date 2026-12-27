"""Fail-closed auth. No token configured = deny everything. Never log tokens."""
import hashlib, hmac, os
def configured_token(env=None):
    env=os.environ if env is None else env
    tok=env.get("GENESIS_API_TOKEN","")
    return tok or None
def authorize(provided,env=None):
    expected=configured_token(env)
    if expected is None: return {"ok":False,"reason":"auth not configured — fail closed"}
    if not provided: return {"ok":False,"reason":"missing token"}
    ok=hmac.compare_digest(hashlib.sha256(provided.encode()).hexdigest(),
                           hashlib.sha256(expected.encode()).hexdigest())
    return {"ok":ok,"reason":"ok" if ok else "invalid token"}
