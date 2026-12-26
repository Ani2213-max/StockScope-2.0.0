"""Transparent headline sentiment: weighted lexicon + event tags + recency decay.

Slice A: negation/denial/cancellation/speculation classification, repost
dedupe, and timestamp freshness quarantine (unknown/old/future headlines
can never produce a breaking alert; a denial is a correction candidate).
Explains which headlines drove the score.
"""
from __future__ import annotations

import hashlib
import re
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from typing import Any, Iterable, Mapping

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


# --------------------------------------------------------------------------
# Slice A: negation / denial / cancellation / speculation classification.
# "Denies rumors of takeover and buyback" is a denial (correction-alert
# candidate), not two positive events. Speculation is dampened and never
# confirmed. Cancellation of a positive event is negative.
# --------------------------------------------------------------------------
_POSITIVE_EVENTS = [
    (r"takeover|buyout|acquisition|merger|to acquire", "takeover"),
    (r"buyback|repurchase", "buyback"),
    (r"dividend (hike|increase|raise)", "dividend"),
    (r"(raises?|lifts?|boosts?).{0,20}(guidance|outlook|forecast)", "guidance_up"),
    (r"beats? (earnings|estimates|expectations)", "earnings_beat"),
    (r"upgrad\w*", "upgrade"),
    (r"contract win|wins? (contract|deal|order)|partnership", "contract"),
]
_NEGATIVE_EVENTS = [
    (r"(cuts?|lowers?|slashes?|withdraws?).{0,20}(guidance|outlook|forecast)", "guidance_down"),
    (r"misses? (earnings|estimates|expectations)", "earnings_miss"),
    (r"downgrad\w*", "downgrade"),
    (r"lawsuit|investigation|probe|bankruptcy|default|fraud|layoffs?|recall", "adverse"),
]
_DENIAL = re.compile(r"\b(denies|denied|deny|denying|no plans?|not (planning|considering|"
                     r"pursuing)|rules? out|dismiss\w*|rejects?|refutes?|"
                     r"no (takeover|buyback|merger|deal|talks))\b", re.I)
_CANCELLATION = re.compile(r"\b(cancels?|cancelled|canceled|withdraws?|withdrawn|"
                           r"terminates?|calls? off|scraps?|suspends?|halts?)\b", re.I)
_SPECULATION = re.compile(r"\b(rumou?rs?|speculat\w*|reportedly|may consider|"
                          r"could consider|weighing|exploring|sources say|"
                          r"unconfirmed|allegedly)\b", re.I)


def classify_headline(text: str) -> dict[str, Any]:
    """Negation/cancellation/speculation-aware headline classification."""
    t = text or ""
    pos = [tag for pat, tag in _POSITIVE_EVENTS if re.search(pat, t, re.I)]
    neg = [tag for pat, tag in _NEGATIVE_EVENTS if re.search(pat, t, re.I)]
    denied = bool(_DENIAL.search(t)) and bool(pos)
    cancelled = bool(_CANCELLATION.search(t)) and bool(pos)
    speculative = bool(_SPECULATION.search(t))
    if denied:
        return {"impact": -0.5, "tags": pos, "event_status": "denied",
                "speculative": speculative, "correction_alert_candidate": True,
                "reason": "denial of a rumoured positive event; not positive"}
    if cancelled:
        return {"impact": -1.5, "tags": pos, "event_status": "cancelled",
                "speculative": speculative, "correction_alert_candidate": True,
                "reason": "positive event cancelled/withdrawn"}
    impact = 1.2 * len(pos) - 1.2 * len(neg)
    if speculative and impact > 0:
        impact *= 0.35
    return {"impact": round(max(-3.0, min(3.0, impact)), 3),
            "tags": pos + neg,
            "event_status": "speculative" if speculative else "reported",
            "speculative": speculative, "correction_alert_candidate": False,
            "reason": "speculation dampened, unconfirmed" if speculative else "reported event"}


def _parse_dt(published: Any) -> datetime | None:
    if published is None or published == "":
        return None
    if isinstance(published, datetime):
        dt = published
    else:
        try:
            dt = parsedate_to_datetime(str(published))
        except Exception:
            try:
                dt = datetime.fromisoformat(str(published).replace("Z", "+00:00"))
            except Exception:
                return None
    if dt is None:
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def _age_days(published: str, now: datetime | None = None) -> float | None:
    """Signed age in days (future dates are negative, never clamped to 0)."""
    dt = _parse_dt(published)
    if dt is None:
        return None
    return ((now or datetime.now(timezone.utc)) - dt).total_seconds() / 86400


def _dedupe_key(item: Mapping[str, Any]) -> str:
    title = re.sub(r"[^a-z0-9 ]", "", str(item.get("title", "")).lower())
    title = re.sub(r"\s+", " ", title).strip()
    title = re.sub(r"^(update|breaking|reuters|ap|bloomberg)\s+", "", title)
    seed = title or str(item.get("url", ""))
    return hashlib.sha256(seed.encode()).hexdigest()[:16]


def _dedupe(news: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], int]:
    """Collapse syndicated reposts of the same headline into one item."""
    seen: dict[str, dict[str, Any]] = {}
    duplicates = 0
    for n in news:
        k = _dedupe_key(n)
        if k in seen:
            duplicates += 1
            seen[k]["repost_count"] = seen[k].get("repost_count", 1) + 1
            continue
        seen[k] = dict(n)
    return list(seen.values()), duplicates


# Freshness quarantine bounds: old/future headlines are excluded from the
# weighted score and can never break; unknown-timestamp headlines are
# discounted (never treated as freshest) and can never break either.
MAX_SCORE_AGE = timedelta(days=14)
BREAKING_WINDOW = timedelta(hours=6)
FUTURE_SKEW = timedelta(minutes=5)
UNKNOWN_DATE_DECAY = 0.25  # ~10 days of half-life decay, not 1.0


def score_headlines(items: Iterable[Mapping[str, Any]], *, now: datetime | None = None,
                    breaking_window: timedelta = BREAKING_WINDOW,
                    max_age: timedelta = MAX_SCORE_AGE) -> dict[str, Any]:
    """Dedupe reposts; event clock and publication clock are separate.

    Breaking requires a fresh publication *and* a fresh event time when the
    event time is known — a fresh repost of an old event is not breaking.
    Denials surface as correction candidates. Unknown/old/future publication
    timestamps cannot create a breaking alert.
    """
    now = now or datetime.now(timezone.utc)
    deduped, duplicates = _dedupe([dict(i) for i in items])
    scored, breaking, quarantined = [], [], []
    total = weight_sum = 0.0
    for it in deduped:
        cls = classify_headline(f"{it.get('title','')} {it.get('summary','')}")
        pub = _parse_dt(it.get("published_at"))
        evt = _parse_dt(it.get("event_at"))
        entry = {**it, **cls, "dedupe_key": _dedupe_key(it),
                 "repost_count": it.get("repost_count", 1)}
        if pub is None or pub > now + FUTURE_SKEW or now - pub > max_age:
            entry["freshness"] = ("unknown_timestamp" if pub is None else
                                  "future_timestamp" if pub > now else "old")
            entry["breaking"] = False
            quarantined.append(entry)
            scored.append(entry)
            continue
        age_days = (now - pub).total_seconds() / 86400
        decay = 0.5 ** (age_days / 5.0)
        total += cls["impact"] * decay
        weight_sum += decay
        event_fresh = evt is None or (now - evt <= breaking_window
                                      and evt <= now + FUTURE_SKEW)
        is_breaking = bool(now - pub <= breaking_window and event_fresh
                           and abs(cls["impact"]) >= 1.0
                           and cls["event_status"] != "speculative")
        entry.update({"freshness": "fresh", "breaking": is_breaking})
        if is_breaking or (cls["correction_alert_candidate"]
                           and now - pub <= breaking_window):
            breaking.append(entry)
        scored.append(entry)
    avg = total / weight_sum if weight_sum else 0.0
    score = round(max(5.0, min(95.0, 50 + 16 * avg)), 1) if weight_sum else None
    return {"score": score, "items": scored, "breaking": breaking,
            "quarantined": quarantined, "duplicates_removed": duplicates,
            "correction_candidates": [i for i in scored
                                      if i.get("correction_alert_candidate")]}


def keyword_sentiment(news: list[dict[str, Any]], now: datetime | None = None) -> dict[str, Any]:
    """Weighted lexicon sentiment with slice-A negation/freshness rules.

    Preserves the historical output keys. Additions: ``breaking``,
    ``correction_candidates``, ``quarantined``, ``duplicates_removed`` and
    per-item event_status/freshness/breaking/repost_count. Old (>14d) and
    future-dated headlines are quarantined from the score; unknown-date
    headlines are discounted and flagged, never treated as freshest, and
    none of unknown/old/future can produce a breaking alert. A denial is a
    correction candidate with non-positive impact.
    """
    now = now or datetime.now(timezone.utc)
    if not news:
        return {"score": None, "label": "Unavailable (no headlines)", "method": "No usable news", "flags": [],
                "items": [], "drivers": [], "summary": "No headlines were available, so sentiment is excluded from the score.",
                "breaking": [], "correction_candidates": [], "quarantined": [],
                "duplicates_removed": 0, "bull_points": [], "bear_points": []}
    deduped, duplicates = _dedupe(news)
    items, flags, total, weight_sum = [], set(), 0.0, 0.0
    breaking, correction, quarantined = [], [], []
    for n in deduped:
        text = f"{n.get('title', '')} {n.get('summary', '')}"
        hits = [(w, t, m.group(0)) for rx, w, t in COMPILED for m in [rx.search(text)] if m]
        raw = max(-3.0, min(3.0, sum(w for w, _, _ in hits)))
        cls = classify_headline(text)
        if cls["event_status"] in ("denied", "cancelled"):
            raw = cls["impact"]  # denial/cancellation overrides lexicon positives
        elif cls["speculative"] and raw > 0:
            raw *= 0.35
        pub = _parse_dt(n.get("published_at"))
        evt = _parse_dt(n.get("event_at"))
        if pub is None:
            freshness, decay = "unknown_timestamp", UNKNOWN_DATE_DECAY
        elif pub > now + FUTURE_SKEW:
            freshness, decay = "future_timestamp", 0.0
        elif now - pub > MAX_SCORE_AGE:
            freshness, decay = "old", 0.0
        else:
            freshness = "fresh"
            decay = 0.5 ** (((now - pub).total_seconds() / 86400) / 5.0)
        if decay:
            total += raw * decay
            weight_sum += decay
        tags = sorted({t for _, t, _ in hits} |
                      ({cls["event_status"]} if cls["event_status"] != "reported" else set()))
        flags.update(t for t in tags if t not in ("price", "analyst", "business"))
        event_fresh = evt is None or (now - evt <= BREAKING_WINDOW
                                      and evt <= now + FUTURE_SKEW)
        is_breaking = bool(freshness == "fresh" and pub is not None
                           and now - pub <= BREAKING_WINDOW and event_fresh
                           and abs(raw) >= 1.0
                           and cls["event_status"] != "speculative")
        item = {"title": n.get("title", ""), "source": n.get("source", ""), "url": n.get("url", ""),
                "published_at": n.get("published_at", ""), "impact": round(raw, 2), "tags": tags,
                "matched": [m for _, _, m in hits][:4],
                "event_status": cls["event_status"], "speculative": cls["speculative"],
                "freshness": freshness, "breaking": is_breaking,
                "correction_alert_candidate": cls["correction_alert_candidate"],
                "repost_count": n.get("repost_count", 1)}
        items.append(item)
        if freshness in ("old", "future_timestamp"):
            quarantined.append(item)
        if cls["correction_alert_candidate"]:
            correction.append(item)
        if is_breaking or (cls["correction_alert_candidate"] and freshness == "fresh"
                           and pub is not None and now - pub <= BREAKING_WINDOW):
            breaking.append(item)
    if not weight_sum:
        return {"score": None, "label": "Unavailable (no fresh headlines)",
                "method": "All headlines quarantined as old/future-dated",
                "flags": sorted(flags), "items": items[:12], "drivers": [],
                "summary": "Every headline was old or future-dated, so sentiment is excluded from the score.",
                "breaking": [], "correction_candidates": correction,
                "quarantined": quarantined, "duplicates_removed": duplicates,
                "bull_points": [], "bear_points": []}
    avg = total / weight_sum
    score = max(5.0, min(95.0, 50 + 16 * avg))
    ranked = sorted(items, key=lambda i: abs(i["impact"]), reverse=True)
    drivers = [i for i in ranked if i["impact"] != 0
               and i["freshness"] not in ("old", "future_timestamp")][:4]
    label = "Positive" if score >= 60 else "Negative" if score <= 40 else "Neutral / mixed"
    return {"score": round(score, 1), "label": label,
            "method": "Transparent keyword + event-tag model with 5-day recency half-life, negation/denial handling and freshness quarantine (not an LLM)",
            "flags": sorted(flags), "items": items[:12], "drivers": drivers,
            "summary": (f"{len(deduped)} headlines analysed"
                        + (f" ({duplicates} repost(s) removed)" if duplicates else "")
                        + f"; {len(drivers)} carried a measurable signal. "
                        "Keyword models miss nuance, so read the articles before acting."),
            "breaking": breaking, "correction_candidates": correction,
            "quarantined": quarantined, "duplicates_removed": duplicates,
            "bull_points": [d["title"] for d in drivers if d["impact"] > 0][:2],
            "bear_points": [d["title"] for d in drivers if d["impact"] < 0][:2]}
