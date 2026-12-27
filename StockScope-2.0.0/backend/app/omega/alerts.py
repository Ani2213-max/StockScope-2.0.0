"""Alerts engine + scheduler (code-complete, tested locally, NOT hosted).

Dedupe by (rule, ticker, direction), cooldowns, threshold-crossing only
(no repeat spam while price sits beyond a level), persistent state so a
restart does not re-fire. The scheduler computes Toronto-time market-hours
runs; nothing here sends email/push or claims a host exists.
"""
from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from datetime import datetime, time, timedelta, timezone
from pathlib import Path
from typing import Any, Callable
from zoneinfo import ZoneInfo

from .core import is_session, validate_ticker

TORONTO = ZoneInfo("America/Toronto")
UTC = timezone.utc
RULE_KINDS = ("price_above", "price_below", "pct_move_day", "verdict_change",
              "score_above", "score_below", "volume_spike")


@dataclass
class AlertRule:
    id: str
    ticker: str
    kind: str
    threshold: float
    cooldown_minutes: int = 240
    enabled: bool = True

    def __post_init__(self):
        self.ticker = validate_ticker(self.ticker)
        if self.kind not in RULE_KINDS:
            raise ValueError(f"unknown alert kind {self.kind}")
        if not (5 <= self.cooldown_minutes <= 60 * 24 * 7):
            raise ValueError("cooldown_minutes out of range")


@dataclass
class AlertEvent:
    rule_id: str
    ticker: str
    kind: str
    message: str
    fired_at: str
    value: float | None
    dedupe_key: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class AlertEngine:
    """State: last value per rule (for crossing detection), last fired per
    dedupe key (cooldown), fired history. JSON-persistable for restart."""

    def __init__(self, state_path: str | Path | None = None):
        self.state_path = Path(state_path) if state_path else None
        self.rules: dict[str, AlertRule] = {}
        self._last_value: dict[str, float] = {}
        self._last_verdict: dict[str, str] = {}
        self._last_fired: dict[str, float] = {}
        self.history: list[dict[str, Any]] = []
        if self.state_path:
            self._load()

    # persistence ---------------------------------------------------------
    def _load(self) -> None:
        try:
            raw = json.loads(self.state_path.read_text())
            self.rules = {k: AlertRule(**v) for k, v in raw.get("rules", {}).items()}
            self._last_value = raw.get("last_value", {})
            self._last_verdict = raw.get("last_verdict", {})
            self._last_fired = raw.get("last_fired", {})
            self.history = raw.get("history", [])
        except Exception:
            pass  # cold start; corrupt state must not crash alerting

    def save(self) -> None:
        if not self.state_path:
            return
        self.state_path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.state_path.with_suffix(".tmp")
        tmp.write_text(json.dumps({
            "rules": {k: asdict(v) for k, v in self.rules.items()},
            "last_value": self._last_value, "last_verdict": self._last_verdict,
            "last_fired": self._last_fired, "history": self.history[-500:]}))
        tmp.replace(self.state_path)

    def add_rule(self, rule: AlertRule) -> AlertRule:
        self.rules[rule.id] = rule
        self.save()
        return rule

    # evaluation ----------------------------------------------------------
    def evaluate(self, observations: dict[str, dict[str, Any]],
                 now: datetime | None = None) -> list[AlertEvent]:
        """observations[ticker] = {price, change_pct, verdict, score, vol_ratio}"""
        now = now or datetime.now(UTC)
        fired: list[AlertEvent] = []
        for rule in list(self.rules.values()):
            if not rule.enabled:
                continue
            obs = observations.get(rule.ticker)
            if not obs:
                continue
            event = self._check(rule, obs, now)
            if event:
                fired.append(event)
                self.history.append(event.to_dict())
        self.save()
        return fired

    def _check(self, rule: AlertRule, obs: dict[str, Any],
               now: datetime) -> AlertEvent | None:
        key = f"{rule.id}:{rule.ticker}:{rule.kind}"
        last_fired = self._last_fired.get(key)
        in_cooldown = (last_fired is not None
                       and now.timestamp() - last_fired < rule.cooldown_minutes * 60)
        triggered, value, message = False, None, ""
        if rule.kind in ("price_above", "price_below", "score_above", "score_below"):
            field_name = "price" if rule.kind.startswith("price") else "score"
            value = obs.get(field_name)
            if value is None:
                return None
            prev = self._last_value.get(rule.id)
            self._last_value[rule.id] = float(value)
            if prev is None:
                return None  # first sighting sets the baseline; no fire
            if rule.kind.endswith("_above"):
                triggered = prev < rule.threshold <= value
            else:
                triggered = prev > rule.threshold >= value
            message = (f"{rule.ticker} {field_name} crossed {rule.threshold} "
                       f"(now {value})")
        elif rule.kind == "pct_move_day":
            value = obs.get("change_pct")
            if value is None:
                return None
            triggered = abs(value) >= rule.threshold
            message = f"{rule.ticker} moved {value:+.2f}% today (threshold {rule.threshold}%)"
            key += f":{now.date().isoformat()}"  # once per day per rule
        elif rule.kind == "volume_spike":
            value = obs.get("vol_ratio")
            if value is None:
                return None
            triggered = value >= rule.threshold
            message = f"{rule.ticker} volume {value:.1f}x average (threshold {rule.threshold}x)"
            key += f":{now.date().isoformat()}"
        elif rule.kind == "verdict_change":
            verdict = obs.get("verdict")
            if not verdict:
                return None
            prev = self._last_verdict.get(rule.ticker)
            self._last_verdict[rule.ticker] = verdict
            triggered = prev is not None and prev != verdict
            message = f"{rule.ticker} verdict changed {prev} -> {verdict}"
            key += f":{prev}->{verdict}"
        if not triggered or in_cooldown:
            return None
        base_key = f"{rule.id}:{rule.ticker}:{rule.kind}"
        if key != base_key and key in self._last_fired:
            return None  # scoped dedupe (per-day / per-verdict-change): once only
        if key in self._last_fired and now.timestamp() - self._last_fired[key] < rule.cooldown_minutes * 60:
            return None
        self._last_fired[key] = now.timestamp()
        return AlertEvent(rule_id=rule.id, ticker=rule.ticker, kind=rule.kind,
                          message=message, fired_at=now.isoformat(),
                          value=float(value) if value is not None else None,
                          dedupe_key=key)


# --------------------------------------------------------------- scheduler
@dataclass
class ScheduleSpec:
    """Weekday Toronto-time runs. Honest: this computes times; a host/cron
    must exist to execute them, and none is provisioned."""
    morning_brief: time = time(8, 0)
    intraday_every_minutes: int = 60
    market_open: time = time(9, 30)
    market_close: time = time(16, 0)
    markets: tuple[str, ...] = ("US", "CA")
    hosted: bool = False
    note: str = "Scheduler code only; not hosted. Runs when a host/cron invokes run_due()."


def due_runs(spec: ScheduleSpec, now: datetime,
             last_run: datetime | None = None) -> list[dict[str, Any]]:
    """Which jobs are due at `now` (Toronto), holiday-aware per market.
    Morning brief fires on any weekday either market is open; intraday
    only while at least one market is in session."""
    local = now.astimezone(TORONTO)
    d = local.date()
    open_markets = [m for m in spec.markets if is_session(m, d)]
    due: list[dict[str, Any]] = []
    if not open_markets or d.weekday() >= 5:
        return due
    brief_at = datetime.combine(d, spec.morning_brief, TORONTO)
    if local >= brief_at and (last_run is None or last_run.astimezone(TORONTO) < brief_at):
        due.append({"job": "morning_brief", "scheduled_for": brief_at.isoformat(),
                    "markets_open": open_markets})
    if spec.market_open <= local.time() < spec.market_close:
        # intraday slots on the hour from open
        slot_minutes = (local.hour * 60 + local.minute
                        - (spec.market_open.hour * 60 + spec.market_open.minute))
        if slot_minutes % spec.intraday_every_minutes < 5:  # 5-min firing window
            if last_run is None or (now - last_run).total_seconds() >= spec.intraday_every_minutes * 60 - 300:
                due.append({"job": "intraday_check", "scheduled_for": local.isoformat(),
                            "markets_open": open_markets})
    return due


def next_run(spec: ScheduleSpec, now: datetime) -> datetime:
    local = now.astimezone(TORONTO)
    for offset in range(0, 14):
        d = local.date() + timedelta(days=offset)
        if d.weekday() >= 5 or not any(is_session(m, d) for m in spec.markets):
            continue
        candidate = datetime.combine(d, spec.morning_brief, TORONTO)
        if candidate > local:
            return candidate
    raise RuntimeError("no run found in 14 days (calendar gap)")


def run_due(spec: ScheduleSpec, now: datetime, last_run: datetime | None,
            job_fn: Callable[[str], Any]) -> dict[str, Any]:
    due = due_runs(spec, now, last_run)
    results = []
    for job in due:
        results.append({"job": job["job"], "result": job_fn(job["job"])})
    return {"ran": results, "due_count": len(due), "hosted": spec.hosted,
            "note": spec.note, "next_morning_brief": next_run(spec, now).isoformat()}
