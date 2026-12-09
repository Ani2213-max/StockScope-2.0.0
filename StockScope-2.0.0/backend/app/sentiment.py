"""Transparent headline sentiment: weighted lexicon + event tags + recency decay. Explains which headlines drove the score."""
from __future__ import annotations

import re
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from typing import Any

# (regex, weight, tag). Weights are in "points" before recency decay.
RULES: list[tuple[str, float, str]] = [
    (r"\b(beats?|tops?|exceeds?|surpass\w*) (earnings|estimates|expectations|forecasts?|profit)", 2.0, "earnings"),
    (r"\b(misses?|falls? short of|lags?) (earnings|estimates|expectations|forecasts?)", -2.0, "earnings"),
    (r"\brecord (revenue|sales|profit|earnings|quarter)", 2.0, "revenue"),
    (r"\brevenue (beat|surprise|jumps?|surges?|growth)", 1.5, "revenue"),
    (r"\brevenue (miss|shortfall|declines?|falls?|drops?)", -1.5, "revenue"),
    (r"\b(raises?|lifts?|boosts?) (full-year |annual |fy)?(guidance|outlook|forecast|target)", 2.0, "guidance"),
    (r"\b(cuts?|lowers?|slashes?|withdraws?) (full-year |annual |fy)?(guidance|outlook|forecast|target)", -2.0, "guidance"),
    (r"\bupgrad\w*", 1.8, "upgrade"), (r"\bdowngrad\w*", -1.8, "downgrade"),
    (r"\b(initiates?|starts?) coverage.*\b(buy|outperform|overweight)", 1.2, "upgrade"),
    (r"\b(price target) (raised|hiked|boosted|increased)", 1.2, "upgrade"),
    (r"\b(price target) (cut|lowered|slashed|reduced)", -1.2, "downgrade"),
    (r"\binsider (buy|purchas)\w*|\b(ceo|cfo|director)s? (buys?|bought|purchases?)", 1.2, "insider"),
    (r"\binsider (sell|sale)\w*|\b(ceo|cfo|director)s? (sells?|sold|dumps?)", -1.0, "insider"),
    (r"\b(lawsuit|sued|class[- ]action|litigation|settlement)", -1.5, "lawsuit"),
    (r"\b(investigation|probe|subpoena|antitrust|sec charges|fined?|penalty|ban(ned)?)\b", -1.8, "regulatory"),
    (r"\b(fda|regulator\w*|approval|approves?|approved|clears?|cleared)\b", 0.8, "regulatory"),
    (r"\b(acquir\w+|acquisition|merger|takeover|buyout|to buy|to acquire)\b", 0.8, "acquisition"),
    (r"\b(ceo|cfo|chief executive|chairman) (steps? down|resigns?|exits?|departs?|ousted|fired)", -1.5, "management"),
    (r"\b(appoints?|names?|hires?) (new )?(ceo|cfo|chief)", 0.3, "management"),
    (r"\b(layoffs?|job cuts?|recall|bankruptcy|default|fraud|halts?|shutdown|outage|warning)\b", -1.6, "business"),
    (r"\b(contract win|wins? (contract|deal|order)|partnership|launch(es|ed)?|new product|expands?|buyback|repurchase|dividend (hike|increase))", 1.2, "business"),
    (r"\b(surges?|soars?|jumps?|rallies|rallied|climbs?|hits? (record|all-time))", 1.0, "price"),
    (r"\b(plunges?|tumbles?|sinks?|slumps?|crashes?|drops?|falls?|slides?)\b", -1.0, "price"),
    (r"\b(strong demand|outperform|overweight|bullish)\b", 1.0, "analyst"),
    (r"\b(weak demand|underperform|underweight|bearish|overvalued)\b", -1.0, "analyst"),
]
COMPILED = [(re.compile(p, re.I), w, t) for p, w, t in RULES]


def _age_days(published: str) -> float | None:
    if not published:
        return None
    try:
        dt = parsedate_to_datetime(published)
    except Exception:
        try:
            dt = datetime.fromisoformat(published.replace("Z", "+00:00"))
        except Exception:
            return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return max(0.0, (datetime.now(timezone.utc) - dt).total_seconds() / 86400)


def keyword_sentiment(news: list[dict[str, Any]]) -> dict[str, Any]:
    if not news:
        return {"score": None, "label": "Unavailable (no headlines)", "method": "No usable news", "flags": [],
                "items": [], "drivers": [], "summary": "No headlines were available, so sentiment is excluded from the score."}
    items, flags, total, weight_sum = [], set(), 0.0, 0.0
    for n in news:
        text = f"{n.get('title', '')} {n.get('summary', '')}"
        hits = [(w, t, m.group(0)) for rx, w, t in COMPILED for m in [rx.search(text)] if m]
        raw = sum(w for w, _, _ in hits)
        raw = max(-3.0, min(3.0, raw))
        age = _age_days(n.get("published_at", ""))
        decay = 1.0 if age is None else 0.5 ** (age / 5.0)  # half-life 5 days
        total += raw * decay
        weight_sum += decay
        tags = sorted({t for _, t, _ in hits})
        flags.update(t for t in tags if t not in ("price", "analyst", "business"))
        items.append({"title": n.get("title", ""), "source": n.get("source", ""), "url": n.get("url", ""),
                      "published_at": n.get("published_at", ""), "impact": round(raw, 2), "tags": tags,
                      "matched": [m for _, _, m in hits][:4]})
    avg = total / max(weight_sum, 1e-9)
    score = max(5.0, min(95.0, 50 + 16 * avg))
    ranked = sorted(items, key=lambda i: abs(i["impact"]), reverse=True)
    drivers = [i for i in ranked if i["impact"] != 0][:4]
    label = "Positive" if score >= 60 else "Negative" if score <= 40 else "Neutral / mixed"
    return {"score": round(score, 1), "label": label,
            "method": "Transparent keyword + event-tag model with 5-day recency half-life (not an LLM)",
            "flags": sorted(flags), "items": items[:12], "drivers": drivers,
            "summary": (f"{len(news)} headlines analysed; {len(drivers)} carried a measurable signal. "
                        "Keyword models miss nuance, so read the articles before acting."),
            "bull_points": [d["title"] for d in drivers if d["impact"] > 0][:2],
            "bear_points": [d["title"] for d in drivers if d["impact"] < 0][:2]}
