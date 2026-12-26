"""Decision Engine v2: one decisive headline verdict per stock.

Replaces the old display mapping that defaulted almost everything to
"Wait for dip".  The engine is deterministic and paper/educational only:
it never places orders and it does not change alert-dispatch eligibility
(app.eligibility / swing.disqualifier still gate any confirmed paper
setup exactly as before, or stricter).

Composite score (0-100), documented weights:
  Trend 25               price vs 50/200DMA, 50-vs-200 cross state, DMA slopes
  Momentum 20            RSI(14) shape + MACD histogram (price-normalised)
  Volume 10              relative volume + up/down volume balance (OBV proxy)
  Relative strength 15   vs benchmark ~3m if provided, else own ~6m return
  Quality 15             margins / FCF / leverage / growth / ROE when present
  Valuation 10           P/E vs peer median if available, else absolute bands
  Catalyst/risk 5        verified earnings proximity + ATR% volatility

A missing component scores a neutral 50% of its weight and is flagged in
``missing_components``/``limitations`` -- it never scores zero and never
blocks the verdict.  Missing bid/ask, unknown quote delay or an
unverified earnings calendar likewise only degrade ``confidence`` and
add a limitation label.

Headline verdicts: BUY NOW / BUY THE DIP / HOLD / TRIM / SELL (holder) /
DON'T BUY (non-holder) / WAIT.  WAIT is reserved for genuinely stretched
names (overbought RSI *and* extended above the 50DMA in ATR terms) with
a mid-range score; it should be rare, not the default.
"""
from __future__ import annotations

import copy
import math
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, ROUND_CEILING, ROUND_FLOOR, ROUND_HALF_UP
from types import MappingProxyType

VERDICTS = ("BUY NOW", "BUY THE DIP", "HOLD", "TRIM", "SELL", "DON'T BUY", "WAIT")
WEIGHTS = {"trend": 25, "momentum": 20, "volume": 10, "relative_strength": 15,
           "quality": 15, "valuation": 10, "catalyst_risk": 5}
LABELS = {"trend": "Trend", "momentum": "Momentum", "volume": "Volume",
          "relative_strength": "Relative strength", "quality": "Quality",
          "valuation": "Valuation", "catalyst_risk": "Catalyst / risk"}
DISCLAIMER = ("Paper/educational research only — not an order, broker instruction "
              "or personalised financial advice. Levels are references; stops "
              "can fill worse than shown.")

# Exact verdict state map (slice A). Lookup is by whole string — a /BUY/
# regex paints DON'T BUY positive. Every state carries a non-colour cue:
# icon glyph + accessible label, so meaning never rides on colour alone.
# Tones mirror web/research.js VERDICT_STATES exactly.
VERDICT_STATES = {
    "BUY NOW":     {"tone": "mint",   "icon": "▲", "label": "Buy now",
                    "aria": "Verdict: buy now (paper research)"},
    "BUY THE DIP": {"tone": "mint",   "icon": "◆", "label": "Buy the dip",
                    "aria": "Verdict: buy the dip, wait for the entry zone (paper research)"},
    "HOLD":        {"tone": "amber",  "icon": "■", "label": "Hold",
                    "aria": "Verdict: hold, no edge to add here"},
    "TRIM":        {"tone": "amber",  "icon": "▼", "label": "Trim",
                    "aria": "Verdict: trim, take some off"},
    "SELL":        {"tone": "danger", "icon": "✕", "label": "Sell",
                    "aria": "Verdict: sell (holder)"},
    "DON'T BUY":   {"tone": "danger", "icon": "⊘", "label": "Don't buy",
                    "aria": "Verdict: do not buy (non-holder)"},
    "WAIT":        {"tone": "muted",  "icon": "●", "label": "Wait",
                    "aria": "Verdict: wait, no edge at this price"},
}


def verdict_state(verdict):
    """Exact state lookup for a verdict string; unknown states stay neutral."""
    key = str(verdict).strip().upper().replace("’", "'")
    if key not in VERDICT_STATES:
        return {"verdict": key, "tone": "muted", "icon": "?",
                "label": str(verdict),
                "aria": f"Verdict: {verdict} (unrecognised state)"}
    return {"verdict": key, **VERDICT_STATES[key]}


def tick_round(value, tick="0.01", direction="nearest"):
    """Round a price to an exact tick multiple (Decimal, no float drift)."""
    v, t = Decimal(str(value)), Decimal(str(tick))
    if t <= 0:
        raise ValueError("tick must be positive")
    mode = {"floor": ROUND_FLOOR, "ceil": ROUND_CEILING,
            "nearest": ROUND_HALF_UP}[direction]
    return (v / t).quantize(Decimal(1), rounding=mode) * t


def rounded_zone(low, high, tick="0.01"):
    """Zone bounds rounded inward-safe: low up, high down to the tick, so the
    stated zone never includes a price outside the intended bounds."""
    lo = tick_round(low, tick, "ceil")
    hi = tick_round(high, tick, "floor")
    if lo > hi:
        raise ValueError(f"zone {low}-{high} collapses under tick {tick}")
    return lo, hi


def zone_state(price, zone_low, zone_high, tick="0.01", approaching_pct="2"):
    """Exact both-sided zone bounds.

    US$100 vs a 98–99.50 zone is "Approaching", never "In zone"; a crash
    price below the low bound is "Below zone", not in zone. (The old
    one-sided ``price <= zone_high * 1.01`` got both cases wrong.)
    """
    p = Decimal(str(price))
    lo, hi = rounded_zone(zone_low, zone_high, tick)
    if lo <= p <= hi:
        state = "In zone"
    elif p > hi:
        band = hi * (Decimal(1) + Decimal(str(approaching_pct)) / Decimal(100))
        state = "Approaching" if p <= band else "Above zone"
    else:
        state = "Below zone"
    return {"state": state, "in_zone": state == "In zone",
            "price": float(p), "zone_low": float(lo), "zone_high": float(hi),
            "distance_pct": round(float((p / hi - 1) * 100), 4) if p > hi else
                            round(float((p / lo - 1) * 100), 4) if p < lo else 0.0}


def _as_dt(v):
    if v is None:
        return None
    if isinstance(v, datetime):
        dt = v
    elif isinstance(v, date):
        dt = datetime(v.year, v.month, v.day)
    else:
        text = str(v).strip()
        try:
            dt = datetime.fromisoformat(text.replace("Z", "+00:00"))
        except ValueError:
            try:
                d = date.fromisoformat(text[:10])
            except ValueError:
                return None
            dt = datetime(d.year, d.month, d.day)
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def snapshot_freshness(as_of, now=None, max_age=timedelta(days=6),
                       future_skew=timedelta(minutes=5)):
    """Classify a snapshot timestamp: fresh / stale / future / unknown."""
    now = now or datetime.now(timezone.utc)
    dt = _as_dt(as_of)
    if dt is None:
        return {"fresh": False, "status": "unknown_timestamp",
                "reason": "snapshot timestamp unknown; cannot be actionable"}
    age = now - dt
    if age < -future_skew:
        return {"fresh": False, "status": "future_timestamp",
                "reason": "snapshot timestamp is in the future; cannot be actionable"}
    if age > max_age:
        return {"fresh": False, "status": "stale",
                "reason": f"snapshot age {age} exceeds {max_age}"}
    return {"fresh": True, "status": "fresh", "reason": f"snapshot age {age}"}


def actionable_gate(verdict, as_of=None, now=None, stale_flag=False,
                    max_age=timedelta(days=6)):
    """A stale/flagged/future snapshot can never present BUY NOW as actionable.

    Known-bad freshness (stale flag, old or future timestamp) downgrades the
    effective verdict to WAIT. An *unknown* timestamp also blocks
    actionability; ``decide`` keeps the research verdict in that case (with a
    limitation) because synthetic/legacy payloads carry no timestamp at all,
    while real payloads always carry sources.price_as_of / quote timestamps.
    Non-BUY verdicts are never rewritten by staleness.
    """
    fresh = snapshot_freshness(as_of, now=now, max_age=max_age)
    if stale_flag:
        fresh = {"fresh": False, "status": "stale", "reason": "source flagged stale"}
    v = str(verdict).strip().upper().replace("’", "'")
    known_bad = fresh["status"] in ("stale", "future_timestamp")
    if v == "BUY NOW" and known_bad:
        return {"base_verdict": v, "effective_verdict": "WAIT",
                "actionable": False, "freshness": fresh,
                "reason": f"BUY NOW suppressed: {fresh['reason']}"}
    return {"base_verdict": v, "effective_verdict": v,
            "actionable": bool(v == "BUY NOW" and fresh["fresh"]),
            "freshness": fresh, "reason": fresh["reason"]}


SETUP_IMMUTABLE_FIELDS = ("stop", "target", "entry_zone_low", "entry_zone_high",
                          "zone_low", "zone_high", "invalidation")


def freeze_setup_revision(saved):
    """Deep-copied read-only view of a saved setup revision."""
    return MappingProxyType(copy.deepcopy(dict(saved)))


def compare_setup_revision(saved, fresh):
    """Fresh levels are a *proposal*; saved stop/target/zone never silently move.

    Returns the saved revision untouched plus the diff and whether accepting
    the fresh levels requires an explicit new revision.
    """
    moved = {}
    for f in SETUP_IMMUTABLE_FIELDS:
        if f in saved and f in fresh and str(saved[f]) != str(fresh[f]):
            moved[f] = {"saved": saved[f], "fresh": fresh[f]}
    return {"saved_revision": saved.get("revision"),
            "saved": copy.deepcopy(dict(saved)),
            "moved_fields": moved,
            "requires_new_revision": bool(moved),
            "note": ("Fresh levels differ; saved stop/target/zone unchanged until "
                     "a new revision is explicitly saved." if moved else
                     "Fresh levels match the saved revision.")}


def _num(value):
    if type(value) in (int, float) and math.isfinite(value):
        return float(value)
    return None


def _clamp(value, low=0.0, high=1.0):
    return max(low, min(high, value))


def _graded(value, scale):
    """Map a signed value to 0..1, saturating at +/-scale."""
    return 0.5 + 0.5 * _clamp(value / scale, -1.0, 1.0)


def _ratio_pct(value):
    n = _num(value)
    if n is None:
        return None
    return n * 100 if abs(n) <= 1.5 else n


def _bars(a):
    rows = a.get("chart") or a.get("bars") or []
    return [r for r in rows if isinstance(r, dict) and _num(r.get("close"))]


def _slope_pct(rows, key, lookback=20):
    vals = [_num(r.get(key)) for r in rows]
    vals = [v for v in vals if v]
    if len(vals) < 6:
        return None
    prior = vals[-min(lookback + 1, len(vals))]
    return (vals[-1] / prior - 1) * 100 if prior else None


def _component(name, fraction, notes, missing=False):
    weight = WEIGHTS[name]
    fraction = _clamp(fraction)
    return {"name": name, "label": LABELS[name], "weight": weight,
            "points": round(weight * fraction, 2), "max_points": weight,
            "pct": round(fraction * 100, 1), "missing": bool(missing),
            "notes": notes}


def _trend(a, ind, price, rows):
    sma50, sma200 = _num(ind.get("sma_50")), _num(ind.get("sma_200"))
    if not price or not sma50:
        return _component("trend", 0.5, ["50-day average unavailable — trend scored neutral."], missing=True)
    notes, parts = [], []
    vs50 = (price / sma50 - 1) * 100
    parts.append((7, _graded(vs50, 10)))
    notes.append(f"Price {vs50:+.1f}% vs 50DMA ({sma50:.2f}).")
    if sma200:
        vs200 = (price / sma200 - 1) * 100
        parts.append((7, _graded(vs200, 15)))
        notes.append(f"Price {vs200:+.1f}% vs 200DMA ({sma200:.2f}).")
        cross = (sma50 / sma200 - 1) * 100
        parts.append((5, _graded(cross, 6)))
        notes.append("50DMA above 200DMA (golden-cross state)." if cross > 0
                     else "50DMA below 200DMA (death-cross state).")
    else:
        parts.append((12, 0.5))
        notes.append("200DMA unavailable (short history) — that part scored neutral.")
    for key, weight, label in (("sma50", 3, "50DMA"), ("sma200", 3, "200DMA")):
        slope = _slope_pct(rows, key)
        if slope is None:
            parts.append((weight, 0.5))
        else:
            parts.append((weight, _graded(slope, 4)))
            notes.append(f"{label} slope {slope:+.1f}% over ~20 sessions.")
    total = sum(w for w, _ in parts)
    return _component("trend", sum(w * f for w, f in parts) / total, notes)


def _momentum(ind, price):
    rsi, hist = _num(ind.get("rsi_14")), _num(ind.get("macd_hist"))
    if rsi is None and hist is None:
        return _component("momentum", 0.5, ["RSI/MACD unavailable — momentum scored neutral."], missing=True)
    notes, parts = [], []
    if rsi is not None:
        # Peak credit in the 55-65 healthy-momentum band; fade both extremes.
        if 55 <= rsi <= 65:
            frac = 1.0
        elif rsi < 55:
            frac = max(0.35, 1 - abs(rsi - 60) / 50)  # oversold dip keeps some credit
        else:
            frac = _clamp(1.0 - (rsi - 65) / 25 * 0.9)
        parts.append((12, frac))
        notes.append(f"RSI(14) {rsi:.0f}" + (" — overbought." if rsi > 75 else
                     " — healthy momentum." if 52 <= rsi <= 68 else
                     " — oversold, reversal unconfirmed." if rsi < 30 else "."))
    else:
        parts.append((12, 0.5)); notes.append("RSI unavailable — scored neutral.")
    if hist is not None and price:
        parts.append((8, _graded(hist / price * 100, 1.0)))
        notes.append(f"MACD histogram {'positive' if hist > 0 else 'negative'} ({hist:+.3f}).")
    else:
        parts.append((8, 0.5)); notes.append("MACD histogram unavailable — scored neutral.")
    return _component("momentum", sum(w * f for w, f in parts) / 20, notes)


def _volume(ind, rows):
    rel = _num(ind.get("volume_ratio"))
    up = down = 0.0
    closes = [(_num(r.get("close")), _num(r.get("volume"))) for r in rows[-21:]]
    for (prev, _), (close, vol) in zip(closes, closes[1:]):
        if prev and close and vol:
            if close > prev:
                up += vol
            elif close < prev:
                down += vol
    balance = up / (up + down) if up + down > 0 else None
    if rel is None and balance is None:
        return _component("volume", 0.5, ["Volume data unavailable — scored neutral."], missing=True)
    notes, parts = [], []
    if rel is not None:
        # Rising volume helps only when the recent tape is net-buying.
        direction = 1.0 if (balance is None or balance >= 0.5) else -1.0
        parts.append((5, _graded(direction * (rel - 1.0), 1.0)))
        notes.append(f"Relative volume {rel:.2f}x the 20-day average.")
    else:
        parts.append((5, 0.5)); notes.append("Relative volume unavailable — scored neutral.")
    if balance is not None:
        parts.append((5, _clamp(0.5 + (balance - 0.5) * 1.6)))
        notes.append(f"Up-day volume is {balance * 100:.0f}% of recent volume (OBV-style balance).")
    else:
        parts.append((5, 0.5)); notes.append("Up/down volume balance unavailable — scored neutral.")
    return _component("volume", sum(w * f for w, f in parts) / 10, notes)


def _relative_strength(ind, rows):
    rs = _num(ind.get("relative_strength_3m"))
    if rs is not None:
        return _component("relative_strength", _graded(rs, 15),
                          [f"Relative strength vs benchmark ~3m: {rs:+.1f} pts."])
    closes = [_num(r.get("close")) for r in rows]
    closes = [c for c in closes if c]
    if len(closes) >= 40:
        lookback = min(126, len(closes) - 1)
        own = (closes[-1] / closes[-1 - lookback] - 1) * 100
        return _component("relative_strength", _graded(own, 30),
                          [f"No benchmark supplied — own ~{lookback}-session return {own:+.1f}% used instead."])
    return _component("relative_strength", 0.5,
                      ["No benchmark or enough history — relative strength scored neutral."], missing=True)


def _quality(f):
    checks = []  # (fraction, note)
    margin = _ratio_pct(f.get("operating_margin"))
    if margin is not None:
        checks.append((_graded(margin - 8, 18), f"Operating margin {margin:.1f}%."))
    net = _ratio_pct(f.get("net_margin"))
    if net is not None:
        checks.append((_graded(net - 5, 15), f"Net margin {net:.1f}%."))
    fcf = _num(f.get("fcf"))
    if fcf is not None:
        checks.append((0.9 if fcf > 0 else 0.1,
                       "Free cash flow positive." if fcf > 0 else "Free cash flow negative."))
    debt = _num(f.get("debt_equity"))
    if debt is not None:
        ratio = debt / 100 if debt > 10 else debt
        checks.append((_clamp(1.0 - ratio / 2.5), f"Debt/equity {ratio:.2f}."))
    for key, label in (("revenue_growth", "Revenue growth"), ("earnings_growth", "Earnings growth")):
        growth = _ratio_pct(f.get(key))
        if growth is not None:
            checks.append((_graded(growth, 20), f"{label} {growth:+.1f}%."))
    roe = _ratio_pct(f.get("roe"))
    if roe is not None:
        checks.append((_graded(roe - 8, 18), f"ROE {roe:.1f}%."))
    if len(checks) < 2:
        return _component("quality", 0.5,
                          ["Fundamentals too sparse to judge quality — scored neutral, not zero."],
                          missing=True)
    return _component("quality", sum(c[0] for c in checks) / len(checks),
                      [c[1] for c in checks])


def _valuation(a, f):
    pe = _num(f.get("pe"))
    peers = [p for p in (_num(r.get("pe")) for r in (a.get("peer_comparison") or [])
                         if isinstance(r, dict)) if p and p > 0]
    if pe is None:
        return _component("valuation", 0.5,
                          ["No P/E available — valuation scored neutral, not zero."], missing=True)
    if pe <= 0:
        return _component("valuation", 0.15, [f"P/E {pe:.1f} — earnings negative or distorted."])
    notes = [f"P/E {pe:.1f}."]
    if peers:
        peers.sort()
        median = peers[len(peers) // 2] if len(peers) % 2 else (peers[len(peers) // 2 - 1] + peers[len(peers) // 2]) / 2
        frac = _graded((median - pe) / median * 100, 40)
        notes.append(f"Peer median P/E {median:.1f} ({len(peers)} peers).")
    else:
        frac = max(0.05, _clamp(1.15 - pe / 45))
        notes.append("No peer/history P/E supplied — absolute bands used.")
    peg = _num(f.get("peg"))
    if peg is not None and peg > 0:
        frac = 0.75 * frac + 0.25 * _clamp(1.2 - peg / 2.5)
        notes.append(f"PEG {peg:.2f}.")
    return _component("valuation", frac, notes)


def _earnings_days(f, today=None):
    if f.get("earnings_verified") is not True or not f.get("next_earnings"):
        return None
    try:
        day = datetime.fromisoformat(str(f["next_earnings"]).strip()).date()
    except ValueError:
        return None
    return (day - (today or date.today())).days


def _catalyst_risk(ind, f):
    atr_pct = _num(ind.get("atr_pct"))
    days = _earnings_days(f)
    notes, parts = [], []
    if days is None:
        parts.append((2.5, 0.5))
        notes.append("Earnings date unverified/unavailable — catalyst part scored neutral.")
    elif days < 0:
        parts.append((2.5, 0.5)); notes.append("Verified earnings date is in the past — refresh calendar.")
    elif days <= 7:
        parts.append((2.5, 0.15)); notes.append(f"Verified earnings in {days} day(s) — event risk is high.")
    elif days <= 21:
        parts.append((2.5, 0.4)); notes.append(f"Verified earnings in {days} days.")
    else:
        parts.append((2.5, 0.8)); notes.append(f"Verified earnings in {days} days — no immediate event risk.")
    if atr_pct is None:
        parts.append((2.5, 0.5)); notes.append("ATR% unavailable — volatility part scored neutral.")
    else:
        parts.append((2.5, _clamp(1.05 - atr_pct / 6)))
        notes.append(f"ATR is {atr_pct:.1f}% of price per day.")
    return _component("catalyst_risk", sum(w * fr for w, fr in parts) / 5, notes)


def _levels(price, ind):
    """Entry zone / stop / targets from support, 50DMA and ATR geometry."""
    atr = _num(ind.get("atr_14")) or (price * 0.02 if price else None)
    sma50 = _num(ind.get("sma_50"))
    # Anchor the zone to structure (support / 50DMA) near the price, NOT
    # forced below it: a zone capped under the price can never be "in zone"
    # under exact bounds, which is how the old 1% fudge hid the flaw. A
    # far-above anchor (price crashed through the 50DMA) is excluded.
    supports = [s for s in (_num(ind.get("support_20")), _num(ind.get("support_60")), sma50)
                if s and 0 < s <= price + 0.5 * atr]
    anchor = max(supports) if supports else price - atr
    zone_high = anchor + 0.25 * atr
    if zone_high <= 0:
        zone_high = price - 0.5 * atr
    zone_low = max(0.01, zone_high - 0.75 * atr)
    try:  # exact tick-rounded bounds: low up, high down
        lo, hi = rounded_zone(zone_low, zone_high)
        zone_low, zone_high = float(lo), float(hi)
        if zone_low >= zone_high:
            zone_high = float(tick_round(zone_low, direction="ceil") + Decimal("0.01"))
    except ValueError:
        zone_low, zone_high = round(zone_low, 2), round(zone_high, 2)
    entry = (zone_low + zone_high) / 2
    stop = max(0.01, min(zone_low - 0.75 * atr, entry - 1.25 * atr))
    if entry - stop > 0.12 * entry:  # cap reference risk at ~12% of entry
        stop = entry * 0.88
    if stop >= price:  # price below the zone: stop must still sit under price
        stop = max(0.01, price - 0.5 * atr)
    resistances = sorted({r for r in (_num(ind.get("resistance_20")),
                                       _num(ind.get("resistance_60")),
                                       _num(ind.get("high_52w"))) if r and price < r <= price * 1.35})
    targets = []
    for cand in resistances + [price + 2 * atr, price + 4 * atr, price * 1.15]:
        if cand > price * 1.01 and all(abs(cand - t) > 0.5 * atr for t in targets):
            targets.append(round(cand, 2))
        if len(targets) == 3:
            break
    return {"entry_zone": [round(zone_low, 2), round(zone_high, 2)],
            "entry_mid": round(entry, 2), "stop": round(stop, 2),
            "invalidation": round(stop, 2), "targets": sorted(targets),
            "atr": round(atr, 4)}


def decide(a, position=None, cash=None, risk_pct=None, max_position_pct=25.0, now=None):
    """Return the Decision Engine v2 research card for an analysis dict.

    ``position``: {"quantity": n, "avg_cost": x} when the user holds it.
    ``cash``/``risk_pct``: optional sizing inputs (same currency as price).
    Never raises on missing market data; missing inputs degrade confidence.
    """
    a = a if isinstance(a, dict) else {}
    ind = a.get("indicators") if isinstance(a.get("indicators"), dict) else {}
    f = a.get("fundamentals") if isinstance(a.get("fundamentals"), dict) else {}
    quote = a.get("quote") if isinstance(a.get("quote"), dict) else {}
    price = _num(quote.get("price")) or _num(a.get("price")) or _num(ind.get("close"))
    rows = _bars(a)
    currency = a.get("currency") or quote.get("currency") or ""

    components = [_trend(a, ind, price, rows), _momentum(ind, price),
                  _volume(ind, rows), _relative_strength(ind, rows),
                  _quality(f), _valuation(a, f), _catalyst_risk(ind, f)]
    score = round(sum(c["points"] for c in components), 1)
    missing = [c["name"] for c in components if c["missing"]]

    # --- stretch test: the only road to WAIT -------------------------------
    rsi = _num(ind.get("rsi_14"))
    atr = _num(ind.get("atr_14"))
    sma50 = _num(ind.get("sma_50"))
    extension = ((price - sma50) / atr) if (price and sma50 and atr) else _num(ind.get("extension_atr"))
    stretched = bool(rsi is not None and extension is not None
                     and rsi > 75 and extension > 2)
    overbought = bool(rsi is not None and extension is not None
                      and rsi > 72 and extension > 1.5)
    levels = _levels(price, ind) if price else None
    zone = (zone_state(price, levels["entry_zone"][0], levels["entry_zone"][1])
            if price and levels else None)
    in_zone = bool(zone and zone["in_zone"])

    qty = _num((position or {}).get("quantity")) or 0
    avg_cost = _num((position or {}).get("avg_cost"))
    holder = qty > 0
    profit_pct = ((price / avg_cost - 1) * 100) if (holder and price and avg_cost) else None

    # --- verdict ------------------------------------------------------------
    if score >= 68:
        if stretched:
            verdict = "TRIM" if (holder and (profit_pct or 0) > 0) else "HOLD" if holder else "BUY THE DIP"
            why = "Strong score but genuinely stretched (RSI>75 and >2 ATR above the 50DMA) — do not chase here."
        elif holder:
            verdict, why = "HOLD", "Strong score and not stretched — hold; adding is reasonable inside the entry zone."
        else:
            verdict, why = "BUY NOW", "Score ≥68 and not stretched — the setup is actionable at/near this price (paper research)."
    elif score >= 58:
        if holder:
            verdict = "TRIM" if (stretched and (profit_pct or 0) > 0) else "HOLD"
            why = "Constructive score — hold; add only inside the dip zone."
        elif in_zone:
            verdict, why = "BUY NOW", "Constructive score and price is already inside the entry zone."
        else:
            verdict, why = "BUY THE DIP", "Constructive score, but price sits above the entry zone — buy the dip, not the chase."
    elif score >= 45:
        if holder and 45 <= score < 55 and ((profit_pct or 0) > 0 or stretched or overbought):
            verdict, why = "TRIM", "Mid-range score with profit/stretch — take some off and let the rest run with the sell rules."
        elif stretched or overbought:
            verdict = "HOLD" if holder else "WAIT"
            why = "Mid-range score and overbought/extended — the rare genuine WAIT: no edge at this price."
        else:
            verdict, why = "HOLD", "Mid-range score, not stretched — hold/watch; no edge to add here."
    else:
        verdict = "SELL" if holder else "DON'T BUY"
        why = "Score below 45 — trend/momentum/quality do not support owning this here."

    # --- freshness gate: stale snapshot cannot present BUY NOW ------------
    sources = a.get("sources") if isinstance(a.get("sources"), dict) else {}
    as_of = (quote.get("as_of_utc") or quote.get("as_of") or quote.get("timestamp")
             or sources.get("price_as_of") or sources.get("quote_as_of")
             or a.get("as_of_utc") or a.get("as_of"))
    gate = actionable_gate(verdict, as_of=as_of, now=now,
                           stale_flag=sources.get("stale") is True)
    base_verdict = verdict
    if gate["effective_verdict"] != verdict:
        verdict = gate["effective_verdict"]
        why = (f"{why} Suppressed to WAIT: {gate['freshness']['reason']} — "
               "a stale snapshot cannot present BUY NOW as actionable.")

    # --- confidence: degrade, never block ----------------------------------
    limitations = []
    if gate["freshness"]["status"] == "unknown_timestamp":
        limitations.append("Snapshot timestamp unknown — verdict is research-only, not actionable.")
    elif not gate["freshness"]["fresh"]:
        limitations.append(f"Snapshot not fresh ({gate['freshness']['status']}) — "
                           "BUY NOW cannot be actionable on this data.")
    confidence = _num(a.get("confidence"))
    if confidence is None:
        confidence = _num(a.get("data_coverage"))
    confidence = 70.0 if confidence is None else confidence
    bid, ask = _num(quote.get("bid")), _num(quote.get("ask"))
    if not (bid and ask and 0 < bid <= ask):
        confidence -= 8; limitations.append("No reliable bid/ask — spread unverified.")
    delay = quote.get("delay_seconds")
    if quote.get("data_status") != "realtime" or not (type(delay) in (int, float) and delay == 0):
        confidence -= 8; limitations.append("Quote delay unverified/not realtime — treat price as delayed.")
    if f.get("asset") != "etfs" and f.get("earnings_verified") is not True:
        confidence -= 6; limitations.append("Earnings calendar unverified.")
    if (a.get("sources") or {}).get("stale") is True:
        confidence -= 15; limitations.append("Price history flagged stale.")
    for name in missing:
        confidence -= 4
        limitations.append(f"{LABELS[name]} data missing — scored neutral (50% of weight).")
    if not price:
        confidence -= 20; limitations.append("No usable price — levels unavailable.")
    confidence = round(_clamp(confidence, 5, 95), 1)

    # --- research card ------------------------------------------------------
    ranked = sorted(components, key=lambda c: c["pct"], reverse=True)
    bull = [n for c in ranked[:3] if c["pct"] >= 55 for n in c["notes"][:1]] \
        or list(a.get("bull_case") or [])[:2] \
        or ["No component is strongly positive yet."]
    bear = [n for c in ranked[-3:] if c["pct"] <= 45 for n in c["notes"][:1]] \
        or list(a.get("bear_case") or [])[:2] \
        or ["No component is strongly negative; broad market risk remains."]
    days = _earnings_days(f)
    if days is not None and days >= 0:
        catalyst = f"Verified earnings in {days} day(s) ({str(f['next_earnings'])[:10]})."
    elif a.get("news"):
        catalyst = "Earnings date unverified — check the calendar; latest headline is a potential catalyst, not a confirmed event."
    else:
        catalyst = "No verified catalyst date — check earnings calendar and filings."
    sell_rules = []
    if levels and price:
        trail = round(max(price - 2 * levels["atr"], price * 0.92), 2)
        sell_rules = [
            f"Stop/invalidation: exit review on a close below {levels['stop']:.2f} {currency}.",
            f"Target: trim into {levels['targets'][0]:.2f} {currency}" +
            (f", then {levels['targets'][1]:.2f}" if len(levels["targets"]) > 1 else "") + ".",
            f"Trailing stop: 2×ATR / 8% below the highest close (currently ≈{trail:.2f} {currency}).",
            f"Thesis break: close below the 200DMA ({sma200:.2f} {currency}) ends the uptrend thesis."
            if (sma200 := _num(ind.get("sma_200"))) else
            "Thesis break: close below the 50DMA with score <45 ends the thesis.",
            "Time stop: if no progress toward target in ~20 sessions, reassess or exit.",
            "Earnings: reduce/avoid holding full size into a verified earnings print unless that is the plan.",
        ]
    sizing = None
    if cash and _num(cash) and levels and price:
        entry = price if verdict == "BUY NOW" else levels["entry_mid"]
        risk_per_share = max(entry - levels["stop"], 0.01)
        caps = [_num(cash) * max_position_pct / 100 / entry, _num(cash) / entry]
        if risk_pct and _num(risk_pct):
            caps.append(_num(cash) * _num(risk_pct) / 100 / risk_per_share)
        shares = max(0, int(min(caps)))
        sizing = {"shares": shares, "entry": round(entry, 2),
                  "position_value": round(shares * entry, 2),
                  "max_loss_at_stop": round(shares * risk_per_share, 2),
                  "currency": currency,
                  "note": "Paper sizing reference; gaps/slippage can exceed the stop loss."}
    changes = [
        f"Score ≥68 and not stretched → BUY NOW (currently {score:.0f}).",
        f"Price inside {levels['entry_zone'][0]:.2f}–{levels['entry_zone'][1]:.2f} {currency} with score ≥58 → BUY NOW."
        if levels else "A usable price/history would unlock entry levels.",
        "Score <45 → SELL / DON'T BUY.",
        "RSI >75 with price >2 ATR above the 50DMA → stretched: BUY THE DIP / TRIM / WAIT by score.",
    ]
    return {
        "engine": "decision-v2",
        "verdict": verdict,
        "headline": verdict,
        "sublabel": ("HOLD — no edge" if verdict == "HOLD" and not holder and 45 <= score < 58
                     else "HOLD — add in zone" if verdict == "HOLD" and holder and score >= 58
                     else verdict),
        "why": why,
        "score": score,
        "confidence": confidence,
        "confidence_label": "Data confidence (not odds of profit)",
        "components": components,
        "missing_components": missing,
        "limitations": limitations,
        "stretched": stretched, "overbought": overbought,
        "extension_atr_vs_50dma": round(extension, 2) if extension is not None else None,
        "holder": holder, "profit_pct": round(profit_pct, 2) if profit_pct is not None else None,
        "price": price, "currency": currency,
        "entry_zone": levels["entry_zone"] if levels else None,
        "in_entry_zone": in_zone,
        "zone_state": zone["state"] if zone else None,
        "zone": zone,
        "base_verdict": base_verdict,
        "verdict_state": verdict_state(verdict),
        "freshness": gate["freshness"],
        "stop": levels["stop"] if levels else None,
        "invalidation": levels["invalidation"] if levels else None,
        "targets": levels["targets"] if levels else [],
        "position_size": sizing,
        "bull": bull[:4], "bear": bear[:4],
        "key_numbers": {"price": price, "rsi_14": rsi, "sma_50": sma50,
                        "sma_200": _num(ind.get("sma_200")), "atr_14": atr,
                        "atr_pct": _num(ind.get("atr_pct")),
                        "volume_ratio": _num(ind.get("volume_ratio")),
                        "relative_strength_3m": _num(ind.get("relative_strength_3m")),
                        "pe": _num(f.get("pe")), "score": score,
                        "research_rating": a.get("verdict"),
                        "research_score": _num(a.get("score"))},
        "sell_rules": sell_rules,
        "next_catalyst": catalyst,
        "what_changes_verdict": changes,
        "actionable": False,
        "disclaimer": DISCLAIMER,
    }


def attach(a, position=None, cash=None, risk_pct=None, now=None):
    """Attach the v2 card to an analysis dict; headline becomes ``decision``.

    ``actionable`` stays False: only a saved paper setup confirmed through
    setups/swing (eligibility + disqualifier) may become actionable.
    """
    card = decide(a, position=position, cash=cash, risk_pct=risk_pct, now=now)
    a["decision_engine"] = card
    a["headline_verdict"] = card["verdict"]
    a["decision"] = card["verdict"]
    a["decision_score"] = card["score"]
    a["decision_confidence"] = card["confidence"]
    return a
