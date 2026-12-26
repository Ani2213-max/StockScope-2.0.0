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

import math
from datetime import date, datetime

VERDICTS = ("BUY NOW", "BUY THE DIP", "HOLD", "TRIM", "SELL", "DON'T BUY", "WAIT")
WEIGHTS = {"trend": 25, "momentum": 20, "volume": 10, "relative_strength": 15,
           "quality": 15, "valuation": 10, "catalyst_risk": 5}
LABELS = {"trend": "Trend", "momentum": "Momentum", "volume": "Volume",
          "relative_strength": "Relative strength", "quality": "Quality",
          "valuation": "Valuation", "catalyst_risk": "Catalyst / risk"}
DISCLAIMER = ("Paper/educational research only — not an order, broker instruction "
              "or personalised financial advice. Levels are references; stops "
              "can fill worse than shown.")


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
    supports = [s for s in (_num(ind.get("support_20")), _num(ind.get("support_60")), sma50)
                if s and 0 < s < price]
    anchor = max(supports) if supports else price - atr
    zone_high = min(anchor + 0.25 * atr, price - 0.1 * atr)
    if zone_high <= 0 or zone_high >= price:
        zone_high = price - 0.5 * atr
    zone_low = max(0.01, zone_high - 0.75 * atr)
    entry = (zone_low + zone_high) / 2
    stop = max(0.01, min(zone_low - 0.75 * atr, entry - 1.25 * atr))
    if entry - stop > 0.12 * entry:  # cap reference risk at ~12% of entry
        stop = entry * 0.88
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


def decide(a, position=None, cash=None, risk_pct=None, max_position_pct=25.0):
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
    in_zone = bool(price and levels and price <= levels["entry_zone"][1] * 1.01)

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

    # --- confidence: degrade, never block ----------------------------------
    limitations = []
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


def attach(a, position=None, cash=None, risk_pct=None):
    """Attach the v2 card to an analysis dict; headline becomes ``decision``.

    ``actionable`` stays False: only a saved paper setup confirmed through
    setups/swing (eligibility + disqualifier) may become actionable.
    """
    card = decide(a, position=position, cash=cash, risk_pct=risk_pct)
    a["decision_engine"] = card
    a["headline_verdict"] = card["verdict"]
    a["decision"] = card["verdict"]
    a["decision_score"] = card["score"]
    a["decision_confidence"] = card["confidence"]
    return a
