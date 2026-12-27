"""Financial-profile realism + position sizing (CAD planning).

Answers, with arithmetic shown: what does $500-$1000 CAD/month actually
become, what return would a goal require, and how big can a position be
under a fixed risk budget after FX/fees. No leverage is ever recommended.
Tax notes are general Canadian information, not personal tax advice.
"""
from __future__ import annotations

import math
from typing import Any

from .security import validate_number


def future_value_monthly(monthly_cad: float, years: float,
                         annual_return_pct: float, starting_cad: float = 0.0) -> float:
    monthly_cad = validate_number(monthly_cad, "monthly_cad", 0, 1_000_000)
    years = validate_number(years, "years", 0, 60)
    r = annual_return_pct / 100 / 12
    n = int(round(years * 12))
    if r == 0:
        return starting_cad + monthly_cad * n
    return starting_cad * (1 + r) ** n + monthly_cad * (((1 + r) ** n - 1) / r)


def required_annual_return_pct(monthly_cad: float, years: float, target_cad: float,
                               starting_cad: float = 0.0) -> float | None:
    """Bisection solve for the annual return a goal requires. Returns None
    if even 60%/yr cannot reach it (i.e. the goal is not a market problem)."""
    if target_cad <= starting_cad + monthly_cad * years * 12:
        return 0.0
    lo, hi = 0.0, 60.0
    if future_value_monthly(monthly_cad, years, hi, starting_cad) < target_cad:
        return None
    for _ in range(80):
        mid = (lo + hi) / 2
        if future_value_monthly(monthly_cad, years, mid, starting_cad) < target_cad:
            lo = mid
        else:
            hi = mid
    return round((lo + hi) / 2, 2)


def realism_report(monthly_cad: float, years: float, target_cad: float | None = None,
                   starting_cad: float = 0.0) -> dict[str, Any]:
    monthly_cad = validate_number(monthly_cad, "monthly_cad", 0, 100_000)
    contributed = starting_cad + monthly_cad * years * 12
    scenarios = {}
    for label, ret in (("cash_0pct", 0), ("conservative_4pct", 4),
                       ("balanced_7pct", 7), ("optimistic_10pct", 10)):
        fv = future_value_monthly(monthly_cad, years, ret, starting_cad)
        scenarios[label] = {"annual_return_pct": ret, "future_value_cad": round(fv, 2),
                            "growth_cad": round(fv - contributed, 2)}
    out: dict[str, Any] = {
        "monthly_cad": monthly_cad, "years": years, "starting_cad": starting_cad,
        "total_contributed_cad": round(contributed, 2), "scenarios": scenarios,
        "assumptions": "Monthly contributions, compounded monthly, before tax/fees/inflation. "
                       "Returns are scenarios, not promises; markets do not pay a salary.",
        "leverage": "Not recommended. Borrowing to invest magnifies losses and can force selling.",
    }
    if target_cad:
        req = required_annual_return_pct(monthly_cad, years, target_cad, starting_cad)
        out["target_cad"] = target_cad
        out["required_annual_return_pct"] = req
        if req is None:
            out["verdict"] = (f"Target ${target_cad:,.0f} CAD is unreachable even at 60%/yr on "
                              f"${monthly_cad:,.0f}/mo for {years:g} years. Change the "
                              "contribution, horizon, or target -- not the risk.")
        elif req <= 7:
            out["verdict"] = f"Requires ~{req:.1f}%/yr: within long-run balanced-portfolio territory, not guaranteed."
        elif req <= 12:
            out["verdict"] = f"Requires ~{req:.1f}%/yr sustained: aggressive; most investors will not achieve this."
        else:
            out["verdict"] = (f"Requires ~{req:.1f}%/yr sustained: unrealistic as a plan. "
                              "Any product promising this is a red flag.")
    return out


def position_size(account_cad: float, entry_price: float, invalidation_price: float,
                  currency: str = "CAD", fx_usdcad: float | None = None,
                  risk_pct: float = 1.0, max_position_pct: float = 20.0,
                  fee_per_trade_cad: float = 0.0, fx_spread_pct: float = 0.5) -> dict[str, Any]:
    """Risk-based sizing: shares = risk budget / per-share risk, capped by
    max position weight. FX conversion cost and fees are explicit."""
    account_cad = validate_number(account_cad, "account_cad", 1, 100_000_000)
    entry_price = validate_number(entry_price, "entry_price", 0.01, 1_000_000)
    invalidation_price = validate_number(invalidation_price, "invalidation_price", 0.01, 1_000_000)
    risk_pct = validate_number(risk_pct, "risk_pct", 0.05, 5.0)
    if invalidation_price >= entry_price:
        raise ValueError("invalidation must be below entry for a long position")
    if currency == "USD":
        if not fx_usdcad:
            return {"state": "unavailable",
                    "reason": "USD position needs a USD/CAD rate; not guessed."}
        rate = fx_usdcad * (1 + fx_spread_pct / 100)
    elif currency == "CAD":
        rate = 1.0
    else:
        raise ValueError("currency must be CAD or USD")
    risk_budget_cad = account_cad * risk_pct / 100
    per_share_risk_cad = (entry_price - invalidation_price) * rate
    shares_by_risk = math.floor(risk_budget_cad / per_share_risk_cad)
    max_value_cad = account_cad * max_position_pct / 100
    shares_by_cap = math.floor(max_value_cad / (entry_price * rate))
    shares = max(0, min(shares_by_risk, shares_by_cap))
    value_cad = shares * entry_price * rate
    return {
        "state": "ok", "shares": shares, "currency": currency,
        "entry_price": entry_price, "invalidation_price": invalidation_price,
        "position_value_cad": round(value_cad, 2),
        "position_weight_pct": round(value_cad / account_cad * 100, 2),
        "risk_budget_cad": round(risk_budget_cad, 2),
        "risk_if_invalidated_cad": round(shares * per_share_risk_cad + 2 * fee_per_trade_cad, 2),
        "fx_rate_used": round(rate, 6) if currency == "USD" else None,
        "fx_spread_pct": fx_spread_pct if currency == "USD" else 0,
        "fees_round_trip_cad": round(2 * fee_per_trade_cad, 2),
        "capped_by": "risk" if shares_by_risk <= shares_by_cap else "max_position",
        "note": "Sizing assumes exit at invalidation; gaps can exceed planned risk. No leverage.",
    }


TAX_NOTES_CA = [
    "TFSA: growth/withdrawals generally tax-free in Canada; US dividends still face 15% US withholding inside a TFSA (treaty exemption applies to RRSP, not TFSA).",
    "RRSP: contributions may deduct, withdrawals taxed as income; US-listed dividends generally exempt from US withholding under the treaty when held directly.",
    "Non-registered: capital gains are taxed on realization (inclusion rate set by current law -- verify before acting); adjusted cost base must be tracked in CAD, including FX.",
    "Frequent trading can be treated as business income by CRA. This is general information, not tax advice.",
]
