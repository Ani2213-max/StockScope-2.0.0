"""Health report — honest: backend is code only, not hosted."""
from . import VERSION
def health(pool=None,lab=None):
    return {"version":VERSION,"hosted":False,
            "note":"Backend runs locally only. No hosting/spend/card approved; email alerts are the live substitute.",
            "providers":pool.health() if pool else {},
            "paperLab":lab.state() if lab else None}
