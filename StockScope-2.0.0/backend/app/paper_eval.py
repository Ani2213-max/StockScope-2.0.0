"""Daily Intelligence — paper evaluation: frozen strategy comparison
and honest metrics.

Purpose: learn whether the decision engine + event layer actually help,
using paper records only. No broker, no real money, ever.

Rules enforced here:
- Strategy comparison is FROZEN before outcomes are seen: the comparison
  spec (strategies, universe, window, rules) is hashed at freeze time;
  changing it afterwards creates a new comparison, never edits history.
- Event-enhanced ranking runs as a SHADOW beside the base ranking; it
  earns promotion only through measured outcomes, not enthusiasm.
- Every candidate, suppression, event revision, availability check, fill,
  miss, and outcome is a record — suppressed candidates are evaluated too,
  or the metrics lie by omission.
- Point-in-time replay guards: a record may only use information whose
  public/available time is <= the decision time. Violations raise.
- Metrics report sample size, coverage, expectancy, drawdown, and
  uncertainty, with walk-forward splits and an explicit
  "insufficient evidence" verdict instead of a confident number.
- NO probability is ever derived from sentiment or coverage. Sentiment is
  a recorded feature; turning it into "73% chance" is fabrication.
"""
from __future__ import annotations

import hashlib
import json
import math
import statistics
from dataclasses import dataclass, field, replace
from datetime import datetime
from enum import Enum

SCHEMA_VERSION = "paper-eval/1"
MIN_SAMPLE_FOR_VERDICT = 30


def _aware(dt: datetime, name: str) -> datetime:
    if dt.tzinfo is None:
        raise ValueError(f"{name} must be timezone-aware")
    return dt


# --------------------------------------------------------------------------
# Frozen strategy comparison
# --------------------------------------------------------------------------
@dataclass(frozen=True)
class StrategySpec:
    name: str
    version: str
    description: str
    uses_event_layer: bool = False


@dataclass(frozen=True)
class FrozenComparison:
    comparison_id: str
    frozen_at: datetime
    strategies: tuple[StrategySpec, ...]
    universe: tuple[str, ...]          # listing ids
    window_start: str                  # ISO date
    window_end: str
    rules: str                         # entry/exit/fill rules, in words
    spec_hash: str

    @classmethod
    def freeze(cls, *, frozen_at: datetime,
               strategies: tuple[StrategySpec, ...],
               universe: tuple[str, ...], window_start: str,
               window_end: str, rules: str) -> "FrozenComparison":
        _aware(frozen_at, "frozen_at")
        if len(strategies) < 2:
            raise ValueError("a comparison needs at least two strategies")
        if not universe:
            raise ValueError("universe cannot be empty")
        payload = json.dumps({
            "strategies": [vars(s) for s in strategies],
            "universe": list(universe),
            "window_start": window_start, "window_end": window_end,
            "rules": rules,
        }, sort_keys=True)
        spec_hash = hashlib.sha256(payload.encode()).hexdigest()
        return cls(comparison_id="cmp_" + spec_hash[:16], frozen_at=frozen_at,
                   strategies=strategies, universe=universe,
                   window_start=window_start, window_end=window_end,
                   rules=rules, spec_hash=spec_hash)

    def verify_unchanged(self, *, strategies: tuple[StrategySpec, ...],
                         universe: tuple[str, ...], window_start: str,
                         window_end: str, rules: str) -> bool:
        """True only if the spec still hashes to the frozen value. Any
        tweak — however innocent — is a new comparison."""
        payload = json.dumps({
            "strategies": [vars(s) for s in strategies],
            "universe": list(universe),
            "window_start": window_start, "window_end": window_end,
            "rules": rules,
        }, sort_keys=True)
        return hashlib.sha256(payload.encode()).hexdigest() == self.spec_hash


# --------------------------------------------------------------------------
# Records: candidate / suppression / event revision / availability /
# fill / missed / outcome
# --------------------------------------------------------------------------
class RecordKind(str, Enum):
    CANDIDATE = "candidate"
    SUPPRESSION = "suppression"        # candidate deliberately not shown/taken
    EVENT_REVISION = "event_revision"
    AVAILABILITY = "availability"      # was data actually available then?
    FILL = "fill"                      # paper fill
    MISSED = "missed"                  # zone left behind / not filled
    OUTCOME = "outcome"


@dataclass(frozen=True)
class EvalRecord:
    record_id: str
    kind: RecordKind
    strategy: str
    listing_id: str
    decision_at: datetime              # when the decision was made (replay clock)
    information_available_at: datetime  # latest info the decision used
    decision_id: str | None = None
    event_revision: str | None = None
    detail: str = ""
    return_pct: float | None = None    # outcomes/fills only, net of modelled costs
    sentiment: float | None = None     # recorded feature, NEVER a probability
    coverage_pct: float | None = None  # recorded feature, NEVER a probability

    def __post_init__(self) -> None:
        _aware(self.decision_at, "decision_at")
        _aware(self.information_available_at, "information_available_at")
        # Point-in-time guard: no lookahead, ever.
        if self.information_available_at > self.decision_at:
            raise ValueError(
                f"lookahead: record {self.record_id} uses information from "
                f"{self.information_available_at.isoformat()} for a decision "
                f"at {self.decision_at.isoformat()}")
        if self.kind is RecordKind.SUPPRESSION and not self.detail:
            raise ValueError("a suppression must record why it was suppressed")


def assert_point_in_time(records: list[EvalRecord],
                         replay_as_of: datetime) -> None:
    """Replay guard: nothing decided after the replay clock may enter."""
    _aware(replay_as_of, "replay_as_of")
    future = [r.record_id for r in records if r.decision_at > replay_as_of]
    if future:
        raise ValueError(
            f"replay contamination: records decided after "
            f"{replay_as_of.isoformat()}: {future}")


# --------------------------------------------------------------------------
# Event-enhanced shadow ranking
# --------------------------------------------------------------------------
@dataclass(frozen=True)
class ShadowRanking:
    """Base ranking vs event-enhanced ranking, side by side. The shadow
    never replaces the base in the UI; it is scored on outcomes until it
    earns promotion through a frozen comparison."""
    as_of: datetime
    base_order: tuple[str, ...]        # listing ids, best first
    shadow_order: tuple[str, ...]
    event_revisions: tuple[str, ...]   # revisions the shadow used

    def __post_init__(self) -> None:
        _aware(self.as_of, "as_of")
        if sorted(self.base_order) != sorted(self.shadow_order):
            raise ValueError("shadow must rank the same universe as base")

    @property
    def disagreements(self) -> tuple[str, ...]:
        return tuple(lid for lid, shadow_lid
                     in zip(self.base_order, self.shadow_order)
                     if lid != shadow_lid)

    @property
    def top_pick_differs(self) -> bool:
        return bool(self.base_order) and self.base_order[0] != self.shadow_order[0]


# --------------------------------------------------------------------------
# Metrics with uncertainty and an honest insufficient-evidence verdict
# --------------------------------------------------------------------------
@dataclass(frozen=True)
class StrategyMetrics:
    strategy: str
    sample: int                        # completed outcomes
    candidates: int
    suppressions: int
    fills: int
    missed: int
    coverage_pct: float | None         # outcomes / candidates
    expectancy_pct: float | None       # mean net return per outcome
    expectancy_ci95: tuple[float, float] | None
    win_rate_pct: float | None
    max_drawdown_pct: float | None     # on cumulative outcome curve, in order
    verdict: str                       # plain English, may be insufficient evidence

    def to_dict(self) -> dict:
        return {**vars(self),
                "expectancy_ci95": (list(self.expectancy_ci95)
                                    if self.expectancy_ci95 else None)}


def _max_drawdown(returns_pct: list[float]) -> float:
    equity, peak, worst = 100.0, 100.0, 0.0
    for r in returns_pct:
        equity *= 1.0 + r / 100.0
        peak = max(peak, equity)
        worst = min(worst, (equity / peak - 1.0) * 100.0)
    return round(worst, 4)


def strategy_metrics(strategy: str, records: list[EvalRecord], *,
                     min_sample: int = MIN_SAMPLE_FOR_VERDICT) -> StrategyMetrics:
    mine = [r for r in records if r.strategy == strategy]
    outcomes = [r for r in mine if r.kind is RecordKind.OUTCOME
                and r.return_pct is not None]
    outcomes.sort(key=lambda r: r.decision_at)
    returns = [r.return_pct for r in outcomes]
    candidates = sum(1 for r in mine if r.kind is RecordKind.CANDIDATE)
    suppressions = sum(1 for r in mine if r.kind is RecordKind.SUPPRESSION)
    fills = sum(1 for r in mine if r.kind is RecordKind.FILL)
    missed = sum(1 for r in mine if r.kind is RecordKind.MISSED)
    coverage = (round(len(outcomes) / candidates * 100.0, 2)
                if candidates else None)

    if not returns:
        return StrategyMetrics(
            strategy, 0, candidates, suppressions, fills, missed, coverage,
            None, None, None, None,
            "Insufficient evidence: no completed paper outcomes yet.")
    expectancy = statistics.fmean(returns)
    if len(returns) >= 2:
        se = statistics.stdev(returns) / math.sqrt(len(returns))
        ci = (round(expectancy - 1.96 * se, 4),
              round(expectancy + 1.96 * se, 4))
    else:
        ci = None
    win_rate = round(sum(1 for r in returns if r > 0) / len(returns) * 100.0, 2)
    if len(returns) < min_sample:
        verdict = (f"Insufficient evidence: {len(returns)} outcome(s), "
                   f"need at least {min_sample} before any verdict. "
                   "Numbers shown are descriptive only.")
    elif ci is not None and ci[0] > 0:
        verdict = ("Positive expectancy with the 95% interval above zero "
                   "on paper outcomes — still paper, still not a promise.")
    elif ci is not None and ci[1] < 0:
        verdict = ("Negative expectancy with the 95% interval below zero "
                   "on paper outcomes — this strategy is hurting.")
    else:
        verdict = ("Inconclusive: the 95% interval crosses zero, so paper "
                   "outcomes cannot distinguish this from noise yet.")
    return StrategyMetrics(
        strategy=strategy, sample=len(returns), candidates=candidates,
        suppressions=suppressions, fills=fills, missed=missed,
        coverage_pct=coverage, expectancy_pct=round(expectancy, 4),
        expectancy_ci95=ci, win_rate_pct=win_rate,
        max_drawdown_pct=_max_drawdown(returns), verdict=verdict)


def walk_forward(strategy: str, records: list[EvalRecord], *,
                 folds: int = 3) -> list[StrategyMetrics]:
    """Chronological walk-forward: outcomes split into sequential folds so
    a strategy that only worked in one period is visible as such.
    Folds never shuffle — time order is the point."""
    if folds < 2:
        raise ValueError("walk-forward needs at least 2 folds")
    outcomes = sorted(
        (r for r in records if r.strategy == strategy
         and r.kind is RecordKind.OUTCOME and r.return_pct is not None),
        key=lambda r: r.decision_at)
    if len(outcomes) < folds:
        return [strategy_metrics(strategy, records)]
    size = len(outcomes) // folds
    result = []
    for i in range(folds):
        chunk = outcomes[i * size:(i + 1) * size] if i < folds - 1 \
            else outcomes[i * size:]
        # Metrics for the fold alone: pass only that fold's outcomes plus
        # the strategy's non-outcome records for context counts.
        fold_records = chunk + [r for r in records
                                if r.strategy == strategy
                                and r.kind is not RecordKind.OUTCOME]
        fold_metrics = strategy_metrics(strategy, fold_records, min_sample=1)
        result.append(replace(
            fold_metrics, strategy=f"{strategy} fold {i + 1}/{folds}"))
    return result


def compare_strategies(comparison: FrozenComparison,
                       records: list[EvalRecord]) -> dict:
    """Score every strategy in a frozen comparison. Records for strategies
    outside the frozen spec are ignored and reported, never silently
    folded in."""
    known = {s.name for s in comparison.strategies}
    unknown = sorted({r.strategy for r in records} - known)
    return {
        "comparison_id": comparison.comparison_id,
        "spec_hash": comparison.spec_hash,
        "frozen_at": comparison.frozen_at.isoformat(),
        "metrics": {s.name: strategy_metrics(s.name, records).to_dict()
                    for s in comparison.strategies},
        "ignored_unknown_strategies": unknown,
        "note": ("Paper outcomes only. No probability here is derived from "
                 "sentiment or coverage; both are recorded features, "
                 "not forecasts."),
    }
