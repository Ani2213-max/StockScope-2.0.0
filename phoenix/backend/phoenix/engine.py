"""Decision engine (separate from legacy decision.py) + SENTINEL veto + ORACLE scenarios."""
from . import BANNER

def sentinel(score=None, coverage=None, bars=None, stale=False, error=None, kill_switch=False,
             drawdown_pct=None, max_drawdown_pct=15):
    reasons = []
    if error: reasons.append("Data error.")
    if bars is not None and bars < 60: reasons.append(f"Only {bars} bars (<60).")
    if coverage is None or coverage < 50:
        reasons.append(f"Coverage {'unknown' if coverage is None else round(coverage)}% (<50% gate).")
    if score is None or score < 55: reasons.append("Score missing or below 55 candidate floor.")
    if stale: reasons.append("Stale/snapshot data.")
    if kill_switch: reasons.append("Kill switch ON.")
    if drawdown_pct is not None and drawdown_pct >= max_drawdown_pct:
        reasons.append("Paper drawdown limit reached.")
    return {"veto": bool(reasons), "reasons": reasons}

AGENTS = ["OMEGA PRIME","ORACLE","MOMENTUM","ROTATION","HUNTER","SENTINEL","WHALE",
          "PULSE","ATLAS","RADAR","VAULT","CHRONOS","NEXUS","ARGUS"]

def decide(score=None, coverage=None, bars=None, linked_score=None, **kw):
    s = sentinel(score, coverage, bars, **kw)
    support = sum([score is not None and score >= 60, linked_score is not None and linked_score >= 60,
                   coverage is not None and coverage >= 50, score is not None and score >= 70])
    if s["veto"] or support < 3:
        return {"verdict": "NO QUALIFYING OPPORTUNITY", "vetoed": s["veto"],
                "reasons": s["reasons"] or [f"Agent support {support} below bar (untested)."],
                "agents": AGENTS, "banner": BANNER}
    return {"verdict": "PAPER CANDIDATE — UNTESTED", "vetoed": False,
            "reasons": ["Cleared SENTINEL. Paper-trade + ledger only; do not fund."],
            "agents": AGENTS, "banner": BANNER}

def oracle_scenarios(price, stop, target):
    """Illustrative levels only; returns None rather than inventing."""
    if not all(isinstance(x, (int, float)) and x > 0 for x in (price, stop, target)) or stop >= price:
        return None
    risk = price - stop
    return {"risk_per_share": risk, "reward_risk": (target - price) / risk,
            "note": "Illustrative arithmetic, not a forecast."}
