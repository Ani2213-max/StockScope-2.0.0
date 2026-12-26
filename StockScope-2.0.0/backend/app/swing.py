"""Paper swing strategy. Observed price structure sets targets, not a fixed R.

Unvalidated paper research: no independently verified predictive
performance exists for this strategy.  Levels are anchored to completed
sessions, sized against settled cash and the tightest risk/concentration
limit, and may only confirm through disqualifier() on an eligible feed.
"""
from __future__ import annotations

import math
from datetime import datetime
from decimal import Decimal, InvalidOperation, ROUND_CEILING, ROUND_DOWN

from .eligibility import EAST, STRATEGY_LABEL, assess, expiry, finite, risk_warnings, session

STRATEGY = "structure-1.0-paper"
MIN_REWARD_RISK = 1.5
MAX_SPREAD_RATIO = 1.005


def d(x):
    """Decimal for trusted internal values; invalid input becomes 0.

    size() validates its inputs with _dec() before relying on this, so a
    malformed value can never silently manufacture units there.
    """
    try:
        value = Decimal(str(x)) if type(x) in (int, float, str, Decimal) else Decimal(0)
    except InvalidOperation:
        return Decimal(0)
    return value if value.is_finite() else Decimal(0)


def _dec(value):
    """Strict Decimal or None: rejects bool, NaN/inf and non-numeric text."""
    if type(value) not in (int, float, str, Decimal):
        return None
    try:
        result = Decimal(str(value))
    except InvalidOperation:
        return None
    return result if result.is_finite() else None


def dollars(value, rounding=ROUND_DOWN):
    return float(value.quantize(Decimal(".01"), rounding=rounding))


def zero(reason):
    return {"units": 0, "reason": reason, "required_cad": 0, "loss_cad": 0, "gain_cad": 0,
            "remaining_cad": None, "gap_cad": 0, "base_cad": 0, "reward_risk": None,
            "spread_verified": False, "strategy_label": STRATEGY_LABEL,
            "assumptions": "No allocation. Check cash, risk and market evidence."}


def size(plan, summary, others=(), spread_bps=0):
    """Size at the worst permitted entry. Use settled CAD only, never expected pay.

    ``spread_bps=None`` means the spread is unverified: the estimate then
    excludes it, says so, and disqualifier() still blocks confirmation.
    Negative fees/spreads/limits or malformed holdings size to zero rather
    than inflating units.
    """
    if not isinstance(plan, dict) or not isinstance(summary, dict):
        return zero("Check trade levels, costs and broker increment.")
    if summary.get("paused"):
        return zero("Risk limit reached. Review existing risk first.")
    if plan.get("currency") not in ("CAD", "USD"):
        return zero("Check trade levels, costs and broker increment.")
    usd = plan["currency"] == "USD"
    fx = _dec(summary.get("fx")) if usd else Decimal(1)
    capital = _dec(summary.get("capital_cad"))
    if fx is None or fx <= 0 or capital is None or capital < 0:
        return zero("Current FX or capital unavailable.")
    entry, stop, target = (_dec(plan.get(k)) for k in ("limit", "stop", "target"))
    fee = _dec(summary.get("fee_cad", 0))
    increment = _dec(summary.get("increment"))
    slippage = _dec(summary.get("slippage_bps", 0))
    fx_pct = _dec(summary.get("fx_pct", 0)) if usd else Decimal(0)
    spread_values = [_dec(v) for v in (spread_bps, summary.get("spread_bps"))
                     if v is not None]
    spread_verified = bool(spread_values) and spread_bps is not None
    if any(v is None or v < 0 for v in spread_values):
        return zero("Check trade levels, costs and broker increment.")
    spread = max(spread_values, default=Decimal(0))
    if None in (entry, stop, target, fee, increment, slippage, fx_pct) \
            or fee < 0 or slippage < 0 or fx_pct < 0 or increment <= 0 \
            or not 0 < stop < entry < target:
        return zero("Check trade levels, costs and broker increment.")
    friction = (slippage + spread / 2) / 10000 + (fx_pct / 100 if usd else 0)
    if not 0 <= friction < 1:
        return zero("Check trade levels, costs and broker increment.")
    purchase = entry * (1 + friction) * fx
    proceeds = fx * (1 - friction)
    per_unit_loss = purchase - stop * proceeds
    if purchase <= 0 or proceeds <= 0 or per_unit_loss <= 0:
        return zero("Check trade levels, costs and broker increment.")
    exposure = sector = position = held_risk = Decimal(0)
    positions = summary.get("positions", [])
    if not isinstance(positions, (list, tuple)):
        return zero("Current holdings unavailable.")
    for lot in positions:
        if not isinstance(lot, dict) or lot.get("currency") not in ("CAD", "USD"):
            return zero("Current holdings unavailable.")
        rate = _dec(summary.get("fx")) if lot["currency"] == "USD" else Decimal(1)
        if rate is None or rate <= 0:
            return zero("Current FX unavailable for a holding.")
        quantity, avg_cost = _dec(lot.get("quantity")), _dec(lot.get("avg_cost"))
        last_price = _dec(lot.get("last_price")) if lot.get("last_price") is not None else None
        if quantity is None or quantity < 0 or avg_cost is None or avg_cost < 0 \
                or (lot.get("last_price") is not None and (last_price is None or last_price < 0)):
            return zero("Current holdings unavailable.")
        value = quantity * max(avg_cost, last_price or Decimal(0)) * rate
        if (lot.get("listing_id") and lot["listing_id"] == plan.get("listing_id")) or \
                (lot.get("symbol") == plan.get("symbol") and lot.get("market") == plan.get("market")):
            position += value
        if not lot.get("sector") or not plan.get("sector") or lot["sector"] == plan["sector"]:
            sector += value
    for other in others or ():
        if not isinstance(other, dict) or other.get("id") == plan.get("id") \
                or other.get("state") != "Confirmed":
            continue
        other_size = other.get("size") if isinstance(other.get("size"), dict) else {}
        loss, hold = _dec(other_size.get("loss_cad")), _dec(other_size.get("required_cad"))
        if loss is None or hold is None or loss < 0 or hold < 0:
            return zero("Another confirmed plan has unverified sizing.")
        held_risk += loss
        exposure += hold
        if other.get("sector") == plan.get("sector") or not other.get("sector"):
            sector += hold
    # A plan may use its own earmark. Never add another plan's or the manual reserve.
    free_cash, held = _dec(summary.get("free_cad")), _dec(plan.get("held_cad", 0))
    limits = [_dec(summary.get(k)) for k in (
        "trade_budget_cad", "exposure_limit_cad", "position_limit_cad",
        "sector_limit_cad", "risk_cad", "remaining_open_risk_cad",
        "remaining_monthly_risk_cad")]
    if free_cash is None or held is None or held < 0 or any(v is None for v in limits):
        return zero("No broker increment fits settled cash, risk, trade and concentration limits.")
    free = free_cash + held
    budget = min(free, limits[0] - exposure, limits[1] - exposure,
                 limits[2] - position, limits[3] - sector)
    risk = min(limits[4], limits[5] - held_risk, limits[6] - held_risk)
    units = min((budget - fee) / purchase, (risk - 2 * fee) / per_unit_loss) // increment * increment
    if units <= 0:
        return zero("No broker increment fits settled cash, risk, trade and concentration limits.")
    required = units * purchase + fee

    def net(price):
        return units * d(price) * proceeds - fee - required

    gain, loss = net(target), -net(stop)
    if gain <= 0 or loss <= 0:
        return zero("Costs exceed the available upside.")
    gap = _dec(plan.get("gap")) if plan.get("gap") is not None else None
    if gap is None or gap < 0 or gap >= stop:
        gap = max(Decimal(0), stop - (entry - stop))
    goal = (100 + required + fee) / (units * proceeds)
    spread_note = "" if spread_verified else \
        " Spread unverified: estimate excludes it and a paper entry cannot confirm."
    return {"friction": float(friction), "fee_cad": float(fee), "fx": float(fx),
            "units": float(units), "required_cad": dollars(required, ROUND_CEILING),
            "remaining_cad": dollars(free - required), "loss_cad": dollars(loss, ROUND_CEILING),
            "gap_price": float(gap), "gap_cad": dollars(-net(gap), ROUND_CEILING),
            "base_cad": dollars(net((target + entry) / 2)), "gain_cad": dollars(gain),
            "reward_risk": float(round(gain / loss, 3)),
            "price_for_100": dollars(goal, ROUND_CEILING),
            "goal_beyond_target": goal > target, "reason": None,
            "spread_verified": spread_verified, "strategy_label": STRATEGY_LABEL,
            "assumptions": f"Estimate at {entry} {plan['currency']}. C${fee} fee + {friction*100:.3f}% per side including half spread, slippage and applicable FX at {fx}. Base case halfway to target. Stops can fill worse.{spread_note}"}


def bars(snapshot):
    if not isinstance(snapshot, dict):
        return []
    rows = snapshot.get("chart") or snapshot.get("bars") or []
    return [{key: row.get(key) for key in ("date", "open", "high", "low", "close", "volume")}
            for row in rows[-61:] if isinstance(row, dict)]


def candidate(snapshot, path, sessions, now):
    """Anchor to completed sessions. A breakout needs a distinct overhead level."""
    if not isinstance(snapshot, dict) or path not in ("pullback", "breakout") \
            or type(sessions) is not int or not 5 <= sessions <= 10:
        return None
    market = snapshot.get("market")
    if market not in ("US", "CA") or not snapshot.get("symbol") or not snapshot.get("listing_id"):
        return None
    clock = session(market, now)
    rows = [r for r in bars(snapshot) if r["date"] and r["date"] <= (clock["last_session"] or "")]
    dates = [r["date"] for r in rows]
    if len(rows) < 21 or snapshot.get("signal_valid") is not True \
            or dates != sorted(set(dates)):
        return None
    if any(not all(finite(r[k]) and r[k] > 0 for k in ("close", "low", "high"))
           or r["low"] > r["high"] for r in rows):
        return None
    recent = rows[-20:]
    support = min(r["low"] for r in recent)
    resistance = max(r["high"] for r in recent)
    # Wilder's ATR can include an in-progress daily bar. Use completed true ranges.
    atr = sum(max(r["high"], p["close"]) - min(r["low"], p["close"])
              for r, p in zip(rows[-14:], rows[-15:-1])) / 14
    if atr <= 0 or not math.isfinite(atr):
        return None
    if path == "breakout":
        low, high = resistance - .25 * atr, resistance
        target = max(r["high"] for r in rows[-60:])
        condition = "Break resistance"
        anchor = "20-session high"
    else:
        low, high = support, support + .5 * atr
        target = resistance
        condition = f"Test {low:.2f}–{high:.2f}"
        anchor = "20-session low"
    stop = low - atr / 2
    limit = high + atr * .25
    # Clip upside to a square-root-of-time range. It is a cap, not a forecast.
    ceiling = min(target, limit + atr * sessions ** .5)
    if not 0 < round(stop, 2) < round(low, 2) < round(high, 2) < round(limit, 2) < round(ceiling, 2):
        return None
    currency = "CAD" if market == "CA" else "USD"
    symbol = snapshot["symbol"]
    quote = snapshot.get("quote") or {}
    return dict(id=None, symbol=symbol, market=market, listing_id=snapshot["listing_id"],
                currency=currency, strategy=STRATEGY, strategy_label=STRATEGY_LABEL,
                actionable=False, risk_warnings=risk_warnings(snapshot),
                revision=1, sessions=sessions, path=path,
                sector=snapshot.get("sector"), low=round(low, 2), high=round(high, 2),
                limit=round(limit, 2), stop=round(stop, 2), gap=max(0, round(stop - atr, 2)),
                target=round(ceiling, 2), target_high=round(target, 2),
                trigger=f"{condition}, then close above {high:.2f} on volume above the prior 20-session average. Don’t chase above {limit:.2f}.",
                failure=f"A close below {stop:.2f} cancels the setup.",
                rationale=f"Use the {anchor} from {rows[-1]['date']} with a 14-session average range of {atr:.2f}. Upside capped by resistance and {sessions} sessions of volatility.",
                state="Watching", reserve_cad=0, held_cad=0, price=snapshot.get("price"),
                created_at=now, expires_at=expiry(market, sessions, now),
                next_check=clock["next_check"],
                bars=bars(snapshot),
                source_times={"bar": rows[-1]["date"], "quote": quote.get("as_of_utc"),
                              "generated_at_utc": snapshot.get("generated_at_utc"),
                              "snapshot_at": snapshot.get("snapshot_at")},
                evidence_ids=[f"{snapshot['listing_id']}:{r['date']}" for r in rows[-20:]],
                initial_price=snapshot.get("price"), initial_verdict=snapshot.get("verdict"))


def _earnings_date(value):
    """Parse an earnings date/datetime strictly; anything else is unverified."""
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        return datetime.fromisoformat(value.strip()).date().isoformat()
    except ValueError:
        return None


def disqualifier_detail(snapshot, plan, summary, now):
    """Entry gate with evidence for closest-miss ranking.

    Returns None when the paper entry may confirm, else a dict with the
    human reason, the gate that failed, a closeness score (higher means
    fewer/nearer gates remain) and the measured evidence behind it.
    """
    def blocked(reason, gate, closeness, **evidence):
        return {"reason": reason, "gate": gate, "closeness": round(closeness, 3),
                "evidence": evidence}

    check = assess(snapshot, now)
    if not check["eligible"]:
        return blocked(check["reason"], "feed_eligibility", 10,
                       session=check.get("session"), last_session=check.get("last_session"))
    if snapshot.get("signal_valid") is not True \
            or snapshot.get("verdict") not in ("Buy", "Strong Buy") \
            or not finite(snapshot.get("score")) or not finite(snapshot.get("confidence")):
        return blocked("Research rating does not support adding.", "research_rating", 40,
                       verdict=snapshot.get("verdict"), signal_valid=snapshot.get("signal_valid"))
    f = snapshot.get("fundamentals") if isinstance(snapshot.get("fundamentals"), dict) else {}
    if summary.get("assets", "both") != "both" and f.get("asset") != summary["assets"]:
        return blocked("Asset outside permitted list or unknown.", "permitted_assets", 45,
                       asset=f.get("asset"), permitted=summary.get("assets"))
    q = snapshot["quote"]
    bid, ask = q.get("bid"), q.get("ask")
    if not finite(bid) or not finite(ask) or not 0 < bid <= q["price"] <= ask:
        return blocked("Spread unverified or over 0.5%.", "spread", 55,
                       bid=bid if finite(bid) else None, ask=ask if finite(ask) else None,
                       price=q["price"])
    spread_ratio = ask / bid
    if spread_ratio > MAX_SPREAD_RATIO:
        # Nearer to the 0.5% cap is a nearer miss.
        closeness = 55 + 20 * max(0.0, 1 - (spread_ratio - MAX_SPREAD_RATIO) / 0.01)
        return blocked("Spread unverified or over 0.5%.", "spread", closeness,
                       bid=bid, ask=ask, spread_pct=round((spread_ratio - 1) * 100, 3),
                       max_spread_pct=0.5)
    if f.get("asset") != "etfs":
        # Missing bid/ask or an unverified earnings calendar blocks entry
        # indefinitely by design; it never defaults to "no earnings".
        end = datetime.fromtimestamp(plan["expires_at"], EAST).date().isoformat()
        earnings = _earnings_date(f.get("next_earnings"))
        if f.get("earnings_verified") is not True or earnings is None or earnings <= end:
            return blocked("Earnings inside the review window or unverified.", "earnings", 60,
                           earnings_verified=f.get("earnings_verified") is True,
                           next_earnings=earnings, review_window_end=end)
    plan_size = plan.get("size") if isinstance(plan.get("size"), dict) else {}
    if not plan_size.get("units"):
        return blocked(plan_size.get("reason") or "No affordable size.", "sizing", 75,
                       units=plan_size.get("units") or 0)
    reward_risk = plan_size.get("reward_risk")
    if not finite(reward_risk) or reward_risk < MIN_REWARD_RISK:
        closeness = 80 + 15 * (reward_risk / MIN_REWARD_RISK) if finite(reward_risk) else 80
        return blocked("Net upside below 1.5 times estimated risk.", "reward_risk",
                       min(closeness, 94), reward_risk=reward_risk,
                       minimum=MIN_REWARD_RISK, gain_cad=plan_size.get("gain_cad"),
                       loss_cad=plan_size.get("loss_cad"))
    return None


def disqualifier(snapshot, plan, summary, now):
    detail = disqualifier_detail(snapshot, plan, summary, now)
    return detail["reason"] if detail else None
