"""Recommendation report builder.

Verdicts: BUY NOW / BUY THE DIP / HOLD / TRIM / SELL / DON'T BUY /
INSUFFICIENT EVIDENCE. A technical-only report is labelled as such.
Every report carries valuation, extension, entry/pullback zones,
support/resistance, targets, invalidation, R:R, holding window,
catalysts, scenarios, confidence+coverage, and explicit change conditions.
Research/paper-trading only.
"""
from __future__ import annotations

from typing import Any

from .core import DataState

VERDICTS = ("BUY NOW", "BUY THE DIP", "HOLD", "TRIM", "SELL", "DON'T BUY",
            "INSUFFICIENT EVIDENCE")


def _r(v: float | None, nd: int = 2) -> float | None:
    return None if v is None else round(v, nd)


def build_report(ticker: str, ctx: dict[str, Any], agent_result: dict[str, Any]) -> dict[str, Any]:
    snap = ctx.get("snapshot") or {}
    director = agent_result["director"]
    price = snap.get("price")
    bars_state = ctx.get("bars_state", DataState.UNAVAILABLE.value)
    coverage = director["coverage_pct"]
    adjusted = director["adjusted_score"]
    rsi = snap.get("rsi14")
    dist50 = snap.get("dist_sma50_pct")
    overextended = bool((rsi is not None and rsi >= 75) or
                        (dist50 is not None and dist50 > 15))
    fundamentals_available = any(
        isinstance(v, dict) and v.get("name") in ("Valuation", "Quality")
        and v.get("score") is not None
        for v in agent_result["agents"])
    technical_only = not fundamentals_available
    position = ctx.get("position") or {}
    held = bool(position.get("shares"))

    # ---- verdict logic (deterministic, coverage- and staleness-gated) ----
    reasons: list[str] = []
    if price is None or bars_state == DataState.UNAVAILABLE.value or adjusted is None:
        verdict = "INSUFFICIENT EVIDENCE"
        reasons.append("No usable price history or no scored agents.")
    elif coverage < 35:
        verdict = "INSUFFICIENT EVIDENCE"
        reasons.append(f"Evidence coverage {coverage:.0f}% is below the 35% floor.")
    elif bars_state == DataState.STALE.value and coverage < 60:
        verdict = "INSUFFICIENT EVIDENCE"
        reasons.append("Bars are stale and coverage is thin; refusing a decisive verdict.")
    elif adjusted >= 38 and not overextended:
        verdict = "BUY NOW"
        reasons.append(f"Adjusted score {adjusted:.0f} with {coverage:.0f}% coverage, not extended.")
    elif adjusted >= 22 and overextended:
        verdict = "BUY THE DIP"
        reasons.append(f"Constructive score {adjusted:.0f} but overextended "
                       f"(RSI {rsi:.0f}" + (f", {dist50:+.0f}% vs SMA50" if dist50 is not None else "") + ").")
    elif adjusted >= 22:
        verdict = "BUY NOW" if adjusted >= 30 else "HOLD"
        reasons.append(f"Adjusted score {adjusted:.0f}.")
    elif adjusted >= 5:
        verdict = "HOLD"
        reasons.append(f"Mildly positive score {adjusted:.0f}; no decisive edge.")
    elif adjusted > -12:
        verdict = "HOLD" if held else "DON'T BUY"
        reasons.append(f"Score {adjusted:.0f}: no edge for new money"
                       + ("; existing position not forced out." if held else "."))
    elif adjusted > -30:
        verdict = "TRIM" if held else "DON'T BUY"
        reasons.append(f"Negative score {adjusted:.0f}.")
    else:
        verdict = "SELL" if held else "DON'T BUY"
        reasons.append(f"Strongly negative score {adjusted:.0f}.")
    if director["conviction_cap"] == "low" and verdict == "BUY NOW":
        verdict = "BUY THE DIP"
        reasons.append("Critical Review capped conviction (low): BUY NOW downgraded to BUY THE DIP.")
    if bars_state == DataState.STALE.value and verdict in ("BUY NOW", "SELL"):
        reasons.append("WARNING: verdict computed on stale bars; refresh before acting.")

    # ---- levels ----------------------------------------------------------
    atr = snap.get("atr14")
    levels = snap.get("levels") or {}
    supports = levels.get("support") or []
    resistances = levels.get("resistance") or []
    sma20, sma50 = snap.get("sma20"), snap.get("sma50")
    if price is not None and atr:
        pullback_low = max([s for s in supports if s < price] or [price - 1.5 * atr])
        pullback_zone = [round(min(pullback_low, price - 0.5 * atr), 2),
                         round(price - 0.3 * atr, 2)]
        if pullback_zone[0] > pullback_zone[1]:
            pullback_zone = [round(price - 1.5 * atr, 2), round(price - 0.5 * atr, 2)]
        entry_zone = [round(price - 0.25 * atr, 2), round(price + 0.25 * atr, 2)] \
            if verdict == "BUY NOW" else pullback_zone
        invalidation = round(min(pullback_zone[0] - 0.75 * atr,
                                 (sma50 - 0.5 * atr) if sma50 else price - 2.5 * atr), 2)
        target1 = round(max([r for r in resistances if r > price] or [price + 2 * atr]), 2)
        if target1 <= price:
            target1 = round(price + 2 * atr, 2)
        target2 = round(max(target1 + 1.5 * atr, price + 3.5 * atr), 2)
        risk = (entry_zone[1] - invalidation) if entry_zone else None
        reward = (target1 - entry_zone[1]) if entry_zone else None
        rr = round(reward / risk, 2) if risk and risk > 0 and reward is not None else None
    else:
        pullback_zone = entry_zone = None
        invalidation = target1 = target2 = rr = None

    # ---- valuation summary ----------------------------------------------
    f = ctx.get("fundamentals") or {}
    eps = (f.get("eps_diluted") or {}).get("value")
    valuation = {
        "state": DataState.OK.value if eps and price else DataState.UNAVAILABLE.value,
        "pe_on_filed_eps": _r(price / eps, 1) if eps and price and eps > 0 else None,
        "eps_diluted_filed": eps,
        "note": ("P/E from latest filed diluted EPS (period may not be TTM)."
                 if eps else "No filed EPS available; valuation not guessed."),
    }

    # ---- scenarios (probabilities from score, always sum to 1) ----------
    if adjusted is None or price is None or not atr:
        scenarios = None
    else:
        bull_p = max(0.10, min(0.70, 0.35 + adjusted / 200))
        bear_p = max(0.10, min(0.70, 0.35 - adjusted / 200))
        base_p = max(0.05, 1 - bull_p - bear_p)
        total = bull_p + bear_p + base_p
        scenarios = [
            {"name": "bull", "probability": round(bull_p / total, 3),
             "price": target2, "trigger": "Break/hold above resistance with volume."},
            {"name": "base", "probability": round(base_p / total, 3),
             "price": _r(price + (0.5 * atr if adjusted >= 0 else -0.5 * atr)),
             "trigger": "Range/trend continuation without new catalyst."},
            {"name": "bear", "probability": round(bear_p / total, 3),
             "price": invalidation, "trigger": "Loss of support/invalidation or adverse filing."},
        ]

    confidence = None
    if adjusted is not None:
        confidence = round(max(0.05, min(0.95,
                             (coverage / 100) * 0.6 + min(abs(adjusted), 60) / 60 * 0.4
                             - (0.15 if bars_state == DataState.STALE.value else 0)
                             - (0.1 if director["conviction_cap"] == "low" else 0))), 3)

    if rr is not None and rr < 1.0 and verdict in ("BUY NOW", "BUY THE DIP"):
        reasons.append(f"Risk:reward to target 1 is only {rr}:1 -- poor; "
                       "a deeper pullback or higher target is needed.")
    catalysts = [x["title"] for x in ctx.get("findings", [])
                 if x.get("kind") in ("filing_8k", "insider_cluster_buy", "activist_13d")][:5]
    change_conditions = [
        f"Close below invalidation {invalidation} flips thesis to bearish." if invalidation
        else "Fresh bars/filings could change this verdict.",
        "A confirmed adverse 8-K (restatement, delisting, default) overrides the score.",
        "Insider cluster buying or a 13D filing would upgrade smart-money evidence.",
    ]
    if verdict == "BUY THE DIP" and pullback_zone:
        change_conditions.insert(0, f"Entry only if price reaches pullback zone "
                                    f"{pullback_zone[0]}-{pullback_zone[1]} and holds support.")
    if verdict == "INSUFFICIENT EVIDENCE":
        change_conditions.insert(0, "Restore provider data / coverage above 35% to unlock a verdict.")

    return {
        "ticker": ticker, "verdict": verdict, "verdict_reasons": reasons,
        "technical_only": technical_only,
        "technical_only_note": ("Fundamentals unavailable; this is a technical/evidence "
                                "verdict only." if technical_only else None),
        "price": _r(price), "currency": ctx.get("currency"),
        "as_of_bar": snap.get("last_date"), "bars_state": bars_state,
        "adjusted_score": adjusted, "composite_score": director["composite_score"],
        "confidence": confidence, "coverage_pct": coverage,
        "overextended": overextended,
        "extension": {"rsi14": _r(rsi, 1), "dist_sma50_pct": _r(dist50, 1),
                      "dist_sma200_pct": _r(snap.get("dist_sma200_pct"), 1)},
        "valuation": valuation,
        "entry_zone": entry_zone, "pullback_zone": pullback_zone,
        "support": supports, "resistance": resistances,
        "targets": {"target_1": target1, "target_2": target2},
        "invalidation": invalidation, "risk_reward_to_target1": rr,
        "atr14": _r(atr), "holding_window_sessions": "5-10",
        "catalysts": catalysts, "scenarios": scenarios,
        "change_conditions": change_conditions,
        "director": director, "agents": agent_result["agents"],
        "findings_summary": ctx.get("findings_summary"),
        "earnings": ctx.get("earnings"),
        "competitors": ctx.get("competitors"),
        "unavailable_sources": ctx.get("unavailable_sources"),
        "disclaimer": "Research/paper-trading only. Not financial advice; no broker access.",
    }
