"""Daily Intelligence — one versioned unified decision result.

Every surface (Today, Research, alerts, paper eval) renders from this single
object so the verdict can never disagree with itself across screens.

Hard rules:
- Research strength, evidence quality, timing, and portfolio fit are FOUR
  separate axes. They are never blended into one score here.
- Evidence state (what the facts support) is separate from setup state
  (where price sits versus the plan).
- Position size is OMITTED (None, with a stated reason) when FX or cash is
  not reliable. A guessed size is worse than no size.
- Move-since-disclosure is labelled with daily-bar coarseness: daily bars
  cannot prove intraday sequencing, and this module never pretends they can.
- No probability is derived from sentiment or coverage anywhere here.
Paper/educational only; nothing here places or implies an order.
"""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from enum import Enum

SCHEMA_VERSION = "decision/1"


def _aware(dt: datetime, name: str) -> datetime:
    if dt.tzinfo is None:
        raise ValueError(f"{name} must be timezone-aware")
    return dt


class DecisionCode(str, Enum):
    BUY_NOW = "BUY_NOW"
    BUY_THE_DIP = "BUY_THE_DIP"
    HOLD = "HOLD"
    TRIM = "TRIM"
    SELL = "SELL"
    DONT_BUY = "DONT_BUY"
    WAIT = "WAIT"            # evidence/setup not ready; trigger named
    NO_DECISION = "NO_DECISION"  # insufficient evidence — say so plainly


class EvidenceState(str, Enum):
    """What the facts support, independent of price."""
    STRONG = "strong"
    SUPPORTIVE = "supportive"
    MIXED = "mixed"
    WEAK = "weak"
    CONTRADICTED = "contradicted"   # e.g. denial / restatement kills thesis
    INSUFFICIENT = "insufficient"   # not enough verified evidence


class SetupState(str, Enum):
    """Where price sits versus the plan, independent of evidence."""
    IN_ZONE = "in_zone"
    ABOVE_ZONE = "above_zone"
    BELOW_ZONE = "below_zone"       # through the floor: plan invalid, not 'cheap'
    EXTENDED = "extended"           # run too far to chase
    AT_TARGET = "at_target"
    THREATENED = "threatened"       # holding near/below stop
    NO_PLAN = "no_plan"


@dataclass(frozen=True)
class AxisScore:
    """One axis, 0..100, with its own plain-English basis. Axes are
    reported side by side and deliberately never averaged in this module."""
    score: float
    basis: str

    def __post_init__(self) -> None:
        if not 0.0 <= self.score <= 100.0:
            raise ValueError("axis score must be within 0..100")


@dataclass(frozen=True)
class Scenario:
    name: str               # "bull" / "base" / "bear"
    thesis: str
    trigger: str            # what would confirm this path
    invalidation: str       # what would kill this path
    price_reference: float | None = None  # level, NOT a probability-weighted target


@dataclass(frozen=True)
class MoveSinceDisclosure:
    """Price move since an event became public, versus benchmarks.

    Computed from daily bars, therefore coarse: the disclosure-day bar may
    include pre-disclosure trading. ``coarseness`` must be shown to Ani
    wherever these numbers appear.
    """
    disclosure_date: str               # ISO date the event became public
    stock_pct: float
    sector_pct: float | None
    spy_pct: float | None              # US broad market
    xic_pct: float | None              # Canada broad market (iShares XIC)
    bars_used: int
    coarseness: str = (
        "Daily bars only: the disclosure-day move may include trading from "
        "before the news was public, so treat the first day as approximate."
    )

    @property
    def excess_vs_spy_pct(self) -> float | None:
        return None if self.spy_pct is None else round(self.stock_pct - self.spy_pct, 4)

    @property
    def excess_vs_xic_pct(self) -> float | None:
        return None if self.xic_pct is None else round(self.stock_pct - self.xic_pct, 4)

    @property
    def excess_vs_sector_pct(self) -> float | None:
        return None if self.sector_pct is None else round(self.stock_pct - self.sector_pct, 4)


def move_since_disclosure(
    disclosure_date: str,
    stock_closes: list[tuple[str, float]],
    *,
    sector_closes: list[tuple[str, float]] | None = None,
    spy_closes: list[tuple[str, float]] | None = None,
    xic_closes: list[tuple[str, float]] | None = None,
) -> MoveSinceDisclosure:
    """Percent move from the last close BEFORE disclosure to the latest close.

    Series are (ISO date, close) pairs, ascending. Using the pre-disclosure
    close as the base avoids crediting the event with a move that happened
    before anyone could know — at the cost of the labelled coarseness.
    """
    def pct(series: list[tuple[str, float]] | None) -> tuple[float | None, int]:
        if not series:
            return None, 0
        before = [c for d, c in series if d < disclosure_date]
        after = [c for d, c in series if d >= disclosure_date]
        if not before or not after or before[-1] == 0:
            return None, 0
        return round((after[-1] / before[-1] - 1.0) * 100.0, 4), len(after)

    stock_pct, bars = pct(stock_closes)
    if stock_pct is None:
        raise ValueError("need at least one close before and one on/after disclosure")
    sector_pct, _ = pct(sector_closes)
    spy_pct, _ = pct(spy_closes)
    xic_pct, _ = pct(xic_closes)
    return MoveSinceDisclosure(
        disclosure_date=disclosure_date, stock_pct=stock_pct,
        sector_pct=sector_pct, spy_pct=spy_pct, xic_pct=xic_pct, bars_used=bars)


@dataclass(frozen=True)
class MissedEntry:
    """Honest accounting when the zone was left behind."""
    zone_high: float
    current_price: float
    missed_by_pct: float
    verdict: str        # e.g. "Do not chase — wait for a new base or zone"

    @classmethod
    def assess(cls, *, zone_high: float, current_price: float,
               chase_limit_pct: float = 5.0) -> "MissedEntry | None":
        if zone_high <= 0 or current_price <= zone_high:
            return None
        missed = (current_price / zone_high - 1.0) * 100.0
        verdict = ("Do not chase — entry missed; wait for a new base or a "
                   "revised plan with a fresh stop"
                   if missed > chase_limit_pct else
                   "Slightly above zone — only with a stop that still "
                   "keeps risk per share inside budget")
        return cls(zone_high=zone_high, current_price=current_price,
                   missed_by_pct=round(missed, 4), verdict=verdict)


@dataclass(frozen=True)
class CadRisk:
    """Risk in CAD for a Canadian account, all-in: gap, fees, slippage, FX.

    ``size_shares`` / ``size_cad`` are None whenever FX or cash is not
    reliable, with ``size_omitted_reason`` stating exactly why.
    """
    entry_price: float
    stop_price: float
    currency: str                       # listing currency: "CAD" or "USD"
    fx_rate_to_cad: float | None        # CAD per 1 unit of listing currency
    fx_as_of: datetime | None
    fx_max_age_hours: float = 24.0
    free_cash_cad: float | None = None
    risk_budget_cad: float | None = None
    gap_buffer_pct: float = 3.0         # stop may gap through; budget for it
    fee_cad: float = 0.0                # round-trip commissions/fees estimate
    slippage_pct: float = 0.2           # per side, on entry notional
    size_shares: int | None = None
    size_cad: float | None = None
    risk_cad_at_size: float | None = None
    size_omitted_reason: str | None = None

    @classmethod
    def compute(cls, *, entry_price: float, stop_price: float, currency: str,
                fx_rate_to_cad: float | None, fx_as_of: datetime | None,
                now: datetime, free_cash_cad: float | None,
                risk_budget_cad: float | None,
                fx_max_age_hours: float = 24.0, gap_buffer_pct: float = 3.0,
                fee_cad: float = 0.0, slippage_pct: float = 0.2) -> "CadRisk":
        _aware(now, "now")
        base = dict(entry_price=entry_price, stop_price=stop_price,
                    currency=currency, fx_rate_to_cad=fx_rate_to_cad,
                    fx_as_of=fx_as_of, fx_max_age_hours=fx_max_age_hours,
                    free_cash_cad=free_cash_cad, risk_budget_cad=risk_budget_cad,
                    gap_buffer_pct=gap_buffer_pct, fee_cad=fee_cad,
                    slippage_pct=slippage_pct)

        def omitted(reason: str) -> CadRisk:
            return cls(**base, size_omitted_reason=reason)

        if entry_price <= 0 or stop_price <= 0 or stop_price >= entry_price:
            return omitted("Entry/stop levels are not a valid long plan")
        if currency == "CAD":
            fx = 1.0
        else:
            if fx_rate_to_cad is None or fx_rate_to_cad <= 0 or fx_as_of is None:
                return omitted(f"No reliable {currency}/CAD rate — size omitted")
            _aware(fx_as_of, "fx_as_of")
            age_h = (now - fx_as_of).total_seconds() / 3600.0
            if age_h < 0 or age_h > fx_max_age_hours:
                return omitted(
                    f"{currency}/CAD rate is {age_h:.1f}h old "
                    f"(limit {fx_max_age_hours:g}h) — size omitted")
            fx = fx_rate_to_cad
        if free_cash_cad is None or free_cash_cad <= 0:
            return omitted("Free CAD cash unknown or zero — size omitted")
        if risk_budget_cad is None or risk_budget_cad <= 0:
            return omitted("No CAD risk budget set — size omitted")

        # Per-share CAD risk: price risk + gap-through buffer + slippage.
        price_risk = (entry_price - stop_price) * fx
        gap_risk = stop_price * (gap_buffer_pct / 100.0) * fx
        slip_risk = entry_price * (slippage_pct / 100.0) * 2 * fx
        per_share_risk = price_risk + gap_risk + slip_risk
        entry_cad = entry_price * fx * (1 + slippage_pct / 100.0)

        by_risk = int((risk_budget_cad - fee_cad) // per_share_risk) \
            if risk_budget_cad > fee_cad else 0
        by_cash = int(free_cash_cad // entry_cad)
        shares = max(0, min(by_risk, by_cash))
        if shares == 0:
            return omitted(
                "Even one share breaches the CAD risk budget or free cash "
                "once gap, fees and slippage are included — size omitted")
        return cls(**base, size_shares=shares,
                   size_cad=round(shares * entry_cad, 2),
                   risk_cad_at_size=round(shares * per_share_risk + fee_cad, 2))


@dataclass(frozen=True)
class UnifiedDecision:
    listing_id: str
    symbol: str
    code: DecisionCode
    as_of: datetime
    evidence_revisions: tuple[str, ...]     # revision ids this decision rests on
    research_strength: AxisScore
    evidence_quality: AxisScore
    timing: AxisScore
    portfolio_fit: AxisScore
    evidence_state: EvidenceState
    setup_state: SetupState
    reasons_for: tuple[str, ...]
    reasons_against: tuple[str, ...]
    prior_state: str | None                 # previous code/state, for change alerts
    trigger: str | None                     # what would change this decision
    failed_checks: tuple[str, ...]          # checks that did NOT pass, named
    owner_risk: str                         # risk to Ani in plain English
    expires_at: datetime
    next_check: datetime
    scenarios: tuple[Scenario, ...] = ()    # bull / base / bear
    move: MoveSinceDisclosure | None = None
    missed_entry: MissedEntry | None = None
    cad_risk: CadRisk | None = None
    schema_version: str = SCHEMA_VERSION

    def __post_init__(self) -> None:
        _aware(self.as_of, "as_of")
        _aware(self.expires_at, "expires_at")
        _aware(self.next_check, "next_check")
        if self.expires_at <= self.as_of:
            raise ValueError("decision must expire after its as-of time")
        if self.code in (DecisionCode.BUY_NOW, DecisionCode.BUY_THE_DIP):
            if self.evidence_state is EvidenceState.INSUFFICIENT:
                raise ValueError("cannot recommend buying on insufficient evidence")
            if self.evidence_state is EvidenceState.CONTRADICTED:
                raise ValueError("cannot recommend buying on contradicted evidence")
            if self.failed_checks:
                raise ValueError(
                    "buy decision with failed checks must be WAIT/DONT_BUY, "
                    f"failed: {self.failed_checks}")
        names = [s.name for s in self.scenarios]
        if names and sorted(names) != ["base", "bear", "bull"]:
            raise ValueError("scenarios must be exactly bull/base/bear when present")

    @property
    def decision_id(self) -> str:
        """Stable id: same listing + as-of + evidence revisions + code =>
        same id, so alerts and paper records dedupe naturally."""
        payload = json.dumps({
            "listing_id": self.listing_id,
            "as_of": self.as_of.isoformat(),
            "evidence_revisions": list(self.evidence_revisions),
            "code": self.code.value,
            "schema_version": self.schema_version,
        }, sort_keys=True)
        return "dec_" + hashlib.sha256(payload.encode()).hexdigest()[:20]

    def is_expired(self, now: datetime) -> bool:
        return _aware(now, "now") >= self.expires_at

    def five_questions(self) -> dict[str, str]:
        """The plain-English five questions every decision must answer."""
        move_txt = "No single disclosure drives this; see reasons."
        if self.move is not None:
            m = self.move
            bench = []
            if m.spy_pct is not None:
                bench.append(f"SPY {m.spy_pct:+.1f}%")
            if m.xic_pct is not None:
                bench.append(f"XIC {m.xic_pct:+.1f}%")
            if m.sector_pct is not None:
                bench.append(f"sector {m.sector_pct:+.1f}%")
            move_txt = (f"Since it became public ({m.disclosure_date}) the stock "
                        f"moved {m.stock_pct:+.1f}%"
                        + (f" vs {', '.join(bench)}" if bench else "")
                        + f". {m.coarseness}")
        size_txt = "No size suggested."
        if self.cad_risk is not None:
            if self.cad_risk.size_shares is not None:
                size_txt = (f"Paper size {self.cad_risk.size_shares} shares "
                            f"(~${self.cad_risk.size_cad:,.2f} CAD), risking "
                            f"~${self.cad_risk.risk_cad_at_size:,.2f} CAD including "
                            "gap buffer, fees and slippage.")
            elif self.cad_risk.size_omitted_reason:
                size_txt = self.cad_risk.size_omitted_reason + "."
        return {
            "what_should_i_do": f"{self.code.value.replace('_', ' ')} — {self.symbol}",
            "why": "; ".join(self.reasons_for) or "No supporting reasons recorded.",
            "what_could_go_wrong": (
                "; ".join(self.reasons_against) or "No counter-reasons recorded.")
                + f" Owner risk: {self.owner_risk}",
            "what_happened_since_it_became_public": move_txt,
            "what_would_change_this_and_when_do_we_recheck": (
                f"Trigger: {self.trigger or 'none set'}. "
                f"Next check: {self.next_check.isoformat()}. "
                f"This decision expires {self.expires_at.isoformat()}. "
                f"{size_txt}"),
        }

    def to_dict(self) -> dict:
        def axis(a: AxisScore) -> dict:
            return {"score": a.score, "basis": a.basis}
        return {
            "schema_version": self.schema_version,
            "decision_id": self.decision_id,
            "listing_id": self.listing_id,
            "symbol": self.symbol,
            "code": self.code.value,
            "as_of": self.as_of.isoformat(),
            "evidence_revisions": list(self.evidence_revisions),
            "axes": {
                "research_strength": axis(self.research_strength),
                "evidence_quality": axis(self.evidence_quality),
                "timing": axis(self.timing),
                "portfolio_fit": axis(self.portfolio_fit),
            },
            "evidence_state": self.evidence_state.value,
            "setup_state": self.setup_state.value,
            "reasons_for": list(self.reasons_for),
            "reasons_against": list(self.reasons_against),
            "prior_state": self.prior_state,
            "trigger": self.trigger,
            "failed_checks": list(self.failed_checks),
            "owner_risk": self.owner_risk,
            "expires_at": self.expires_at.isoformat(),
            "next_check": self.next_check.isoformat(),
            "scenarios": [
                {"name": s.name, "thesis": s.thesis, "trigger": s.trigger,
                 "invalidation": s.invalidation,
                 "price_reference": s.price_reference}
                for s in self.scenarios],
            "move_since_disclosure": (
                {"disclosure_date": self.move.disclosure_date,
                 "stock_pct": self.move.stock_pct,
                 "sector_pct": self.move.sector_pct,
                 "spy_pct": self.move.spy_pct, "xic_pct": self.move.xic_pct,
                 "excess_vs_spy_pct": self.move.excess_vs_spy_pct,
                 "excess_vs_xic_pct": self.move.excess_vs_xic_pct,
                 "excess_vs_sector_pct": self.move.excess_vs_sector_pct,
                 "bars_used": self.move.bars_used,
                 "coarseness": self.move.coarseness}
                if self.move else None),
            "missed_entry": (
                {"zone_high": self.missed_entry.zone_high,
                 "current_price": self.missed_entry.current_price,
                 "missed_by_pct": self.missed_entry.missed_by_pct,
                 "verdict": self.missed_entry.verdict}
                if self.missed_entry else None),
            "cad_risk": (
                {"entry_price": self.cad_risk.entry_price,
                 "stop_price": self.cad_risk.stop_price,
                 "currency": self.cad_risk.currency,
                 "fx_rate_to_cad": self.cad_risk.fx_rate_to_cad,
                 "fx_as_of": (self.cad_risk.fx_as_of.isoformat()
                              if self.cad_risk.fx_as_of else None),
                 "gap_buffer_pct": self.cad_risk.gap_buffer_pct,
                 "fee_cad": self.cad_risk.fee_cad,
                 "slippage_pct": self.cad_risk.slippage_pct,
                 "size_shares": self.cad_risk.size_shares,
                 "size_cad": self.cad_risk.size_cad,
                 "risk_cad_at_size": self.cad_risk.risk_cad_at_size,
                 "size_omitted_reason": self.cad_risk.size_omitted_reason}
                if self.cad_risk else None),
            "five_questions": self.five_questions(),
        }


def default_expiry(as_of: datetime, *, hours: float = 24.0) -> datetime:
    """Decisions are perishable: default 24h, caller may shorten."""
    return _aware(as_of, "as_of") + timedelta(hours=hours)
