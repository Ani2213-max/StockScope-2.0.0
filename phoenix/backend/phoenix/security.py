"""Security checks: no secrets in client payloads, input bounds, rate-limit budget."""
import re
_SECRET = re.compile(r"(api[_-]?key|secret|token|password|bearer\s)", re.I)

def scan_payload(text):
    return {"ok": not _SECRET.search(text or ""),
            "note": "Secrets must never ship in the static app or public repo."}

class RateBudget:
    """Shared relay budget: discovery yields to user lookups; 429 -> cooldown."""
    def __init__(self, per_minute=30, cooldown_s=600):
        self.per_minute, self.cooldown_s = per_minute, cooldown_s
        self.events, self.cooling_until = [], {}
    def allow(self, relay, now, priority=False):
        if self.cooling_until.get(relay, 0) > now: return False
        recent = [t for t in self.events if now - t < 60]
        return priority or len(recent) < self.per_minute
    def record(self, relay, now, status=200):
        self.events.append(now)
        if status == 429: self.cooling_until[relay] = now + self.cooldown_s
