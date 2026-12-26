"""Daily Intelligence — monitor policy: scheduler health, coverage,
alert dedupe/cooldown/quiet-hours/obsolescence, push readiness, bounds.

Policy only, deliberately separate from the existing ``app.monitor``
(delivery/preferences) and ``app.monitor_job`` (evaluation cycle),
which this module does not replace or modify.

Pure logic only: no network, no push sending, no storage engine. The hosted
job (app.monitor_job / app.webpush, wired by the parent) calls these models
to decide *whether* something may be sent; sending itself lives there.

Honesty contract: closed-app alerts do NOT work until a hosted scheduler is
deployed AND a real device test notification has been received. Nothing in
this module may be used to claim otherwise — see ``alert_readiness()``.

Rules enforced here:
- Event discovery is separate from the price scan; each reports its own
  coverage per run and per day.
- Auto-watch candidates freeze their levels at creation and can never
  write to the ledger (paper or otherwise).
- Coverage is opt-in per owner; no opt-in, no monitoring, no alerts.
- Idempotent dedupe key: owner / event / transition / plan revision.
- Denials override cooldown; quiet hours still apply unless the denial
  threatens a holding Ani owns.
- Obsolete pushes are prevented: a queued alert whose plan revision or
  decision has been superseded is dropped, never sent late.
- Push permission is requested only behind an explicit tap, followed by a
  test notification; the inbox is always the fallback of record.
- Storage is bounded with explicit caps and eviction order.
"""
from __future__ import annotations

import hashlib
from dataclasses import dataclass, field, replace
from datetime import datetime, timedelta
from enum import Enum

from .daily_today import BriefingSchedule, DEFAULT_SCHEDULE, is_quiet_hours

SCHEMA_VERSION = "monitor/1"


def _aware(dt: datetime, name: str) -> datetime:
    if dt.tzinfo is None:
        raise ValueError(f"{name} must be timezone-aware")
    return dt


# --------------------------------------------------------------------------
# Scheduler health: missed runs are visible, never silent
# --------------------------------------------------------------------------
@dataclass(frozen=True)
class RunRecord:
    run_id: str
    job: str                      # "price_scan" | "event_discovery" | ...
    scheduled_at: datetime
    started_at: datetime | None = None
    finished_at: datetime | None = None
    ok: bool = False
    error: str | None = None

    def __post_init__(self) -> None:
        _aware(self.scheduled_at, "scheduled_at")
        for name in ("started_at", "finished_at"):
            value = getattr(self, name)
            if value is not None:
                _aware(value, name)


@dataclass(frozen=True)
class SchedulerHealth:
    job: str
    expected_interval_minutes: float
    last_success_at: datetime | None
    missed_runs: int              # expected runs with no success in window
    consecutive_failures: int
    status: str                   # "healthy" | "degraded" | "down" | "never_ran"
    detail: str


def scheduler_health(job: str, runs: list[RunRecord], now: datetime, *,
                     expected_interval_minutes: float,
                     window_hours: float = 24.0,
                     grace_minutes: float = 15.0) -> SchedulerHealth:
    """Health from run history. A scheduler that silently stopped must read
    as 'down', not as 'no news'."""
    _aware(now, "now")
    mine = sorted((r for r in runs if r.job == job),
                  key=lambda r: r.scheduled_at)
    if not mine:
        return SchedulerHealth(job, expected_interval_minutes, None, 0, 0,
                               "never_ran",
                               f"{job} has never run — monitoring is not active")
    successes = [r for r in mine if r.ok and r.finished_at is not None]
    last_success = max((r.finished_at for r in successes), default=None)

    window_start = now - timedelta(hours=window_hours)
    expected = int(window_hours * 60 // expected_interval_minutes)
    succeeded_in_window = sum(
        1 for r in successes if r.finished_at >= window_start)
    missed = max(0, expected - succeeded_in_window)

    consecutive_failures = 0
    for run in reversed(mine):
        if run.ok:
            break
        consecutive_failures += 1

    overdue = (last_success is None or
               (now - last_success).total_seconds() / 60.0
               > expected_interval_minutes + grace_minutes)
    if overdue and consecutive_failures >= 3:
        status = "down"
    elif overdue or missed > 0 or consecutive_failures > 0:
        status = "degraded"
    else:
        status = "healthy"
    detail = (f"last success {last_success.isoformat() if last_success else 'never'}; "
              f"{missed} missed run(s) in {window_hours:g}h; "
              f"{consecutive_failures} consecutive failure(s)")
    return SchedulerHealth(job, expected_interval_minutes, last_success,
                           missed, consecutive_failures, status, detail)


# --------------------------------------------------------------------------
# Coverage: event discovery is separate from the price scan
# --------------------------------------------------------------------------
class CoverageKind(str, Enum):
    PRICE_SCAN = "price_scan"
    EVENT_DISCOVERY = "event_discovery"


@dataclass(frozen=True)
class CoverageReport:
    kind: CoverageKind
    run_id: str
    at: datetime
    attempted: int
    succeeded: int
    failed: tuple[str, ...] = ()        # listing/source ids that failed
    opted_in: bool = True               # coverage only counts when opted in

    def __post_init__(self) -> None:
        _aware(self.at, "at")
        if self.attempted < 0 or not 0 <= self.succeeded <= self.attempted:
            raise ValueError("succeeded must be within 0..attempted")

    @property
    def pct(self) -> float | None:
        if not self.opted_in or self.attempted == 0:
            return None     # no opt-in / nothing attempted => no coverage claim
        return round(self.succeeded / self.attempted * 100.0, 2)


def daily_coverage(reports: list[CoverageReport], day_start: datetime,
                   day_end: datetime) -> dict[str, dict]:
    """Per-kind coverage for one day, kinds kept separate on purpose:
    a perfect price scan must never mask broken event discovery."""
    _aware(day_start, "day_start")
    _aware(day_end, "day_end")
    out: dict[str, dict] = {}
    for kind in CoverageKind:
        todays = [r for r in reports
                  if r.kind is kind and day_start <= r.at < day_end]
        attempted = sum(r.attempted for r in todays)
        succeeded = sum(r.succeeded for r in todays)
        opted = any(r.opted_in for r in todays)
        out[kind.value] = {
            "runs": len(todays),
            "attempted": attempted,
            "succeeded": succeeded,
            "pct": (round(succeeded / attempted * 100.0, 2)
                    if opted and attempted else None),
            "opted_in": opted,
            "failed": sorted({f for r in todays for f in r.failed}),
        }
    return out


@dataclass(frozen=True)
class CoverageOptIn:
    """Monitoring exists only where Ani opted in, per scope."""
    owner_id: str
    price_scan: bool = False
    event_discovery: bool = False
    push: bool = False
    opted_in_at: datetime | None = None

    def allows(self, kind: CoverageKind) -> bool:
        return (self.price_scan if kind is CoverageKind.PRICE_SCAN
                else self.event_discovery)


# --------------------------------------------------------------------------
# Auto-watch candidates: frozen levels, cannot touch the ledger
# --------------------------------------------------------------------------
@dataclass(frozen=True)
class AutoWatchCandidate:
    """Created automatically from an event; levels freeze at creation so
    later price action can be judged against what was knowable then.
    ``can_write_ledger`` is structurally False — promotion to a saved plan
    is Ani's explicit action in another slice."""
    candidate_id: str
    listing_id: str
    symbol: str
    created_at: datetime
    zone_low: float
    zone_high: float
    stop: float
    target: float
    source_event_id: str
    frozen: bool = True
    can_write_ledger: bool = False

    def __post_init__(self) -> None:
        _aware(self.created_at, "created_at")
        if not self.frozen:
            raise ValueError("auto-watch levels must be frozen at creation")
        if self.can_write_ledger:
            raise ValueError("auto-watch candidates can never write the ledger")
        if not (0 < self.stop < self.zone_low <= self.zone_high < self.target):
            raise ValueError("require stop < zone_low <= zone_high < target")

    def with_levels(self, **_changes) -> "AutoWatchCandidate":
        raise PermissionError(
            "auto-watch levels are frozen; create a new candidate instead")


# --------------------------------------------------------------------------
# Alert dedupe, cooldown, quiet hours, obsolescence
# --------------------------------------------------------------------------
class Transition(str, Enum):
    ENTERED_ZONE = "entered_zone"
    LEFT_ZONE = "left_zone"
    STOP_THREATENED = "stop_threatened"
    STOP_BREACHED = "stop_breached"
    TARGET_REACHED = "target_reached"
    EVENT_CONFIRMED = "event_confirmed"
    EVENT_DENIED = "event_denied"
    EVENT_AMENDED = "event_amended"
    DECISION_CHANGED = "decision_changed"


@dataclass(frozen=True)
class AlertIntent:
    owner_id: str
    event_id: str
    transition: Transition
    plan_revision: str
    listing_id: str
    symbol: str
    headline: str
    created_at: datetime
    threatens_holding: bool = False
    decision_id: str | None = None
    expires_at: datetime | None = None

    def __post_init__(self) -> None:
        _aware(self.created_at, "created_at")
        if self.expires_at is not None:
            _aware(self.expires_at, "expires_at")

    @property
    def dedupe_key(self) -> str:
        """Idempotent identity: owner/event/transition/plan revision.
        Re-running the monitor can never double-send the same transition
        of the same plan revision."""
        raw = "|".join([self.owner_id, self.event_id,
                        self.transition.value, self.plan_revision])
        return "al_" + hashlib.sha256(raw.encode()).hexdigest()[:24]

    @property
    def is_denial(self) -> bool:
        return self.transition is Transition.EVENT_DENIED


@dataclass(frozen=True)
class SendDecision:
    send_now: bool
    deliver_to_inbox: bool        # inbox is the fallback of record: almost always True
    reason: str
    retry_after: datetime | None = None


def decide_send(intent: AlertIntent, now: datetime, *,
                already_sent_keys: set[str],
                last_sent_at: datetime | None = None,
                cooldown_minutes: float = 60.0,
                current_plan_revision: str | None = None,
                current_decision_id: str | None = None,
                opt_in: CoverageOptIn | None = None,
                schedule: BriefingSchedule = DEFAULT_SCHEDULE) -> SendDecision:
    """The one gate every push must pass. Order matters: obsolescence and
    dedupe first (never send stale or duplicate), then opt-in, then
    cooldown (denials override), then quiet hours (a denial threatening a
    holding Ani owns overrides; other denials wait for morning)."""
    _aware(now, "now")
    if intent.expires_at is not None and now >= intent.expires_at:
        return SendDecision(False, False, "obsolete: alert expired before sending")
    if (current_plan_revision is not None
            and intent.plan_revision != current_plan_revision):
        return SendDecision(
            False, False,
            "obsolete: plan revision superseded — do not send stale levels")
    if (intent.decision_id is not None and current_decision_id is not None
            and intent.decision_id != current_decision_id):
        return SendDecision(
            False, False,
            "obsolete: decision superseded — the inbox shows the current one")
    if intent.dedupe_key in already_sent_keys:
        return SendDecision(False, False, "duplicate: already sent (idempotent)")
    if opt_in is not None and not opt_in.push:
        return SendDecision(False, True, "push not opted in — inbox only")
    if last_sent_at is not None and not intent.is_denial:
        _aware(last_sent_at, "last_sent_at")
        ready_at = last_sent_at + timedelta(minutes=cooldown_minutes)
        if now < ready_at:
            return SendDecision(False, True,
                                "cooldown: recent alert for this name",
                                retry_after=ready_at)
    if is_quiet_hours(now, schedule):
        if intent.is_denial and intent.threatens_holding:
            return SendDecision(
                True, True,
                "denial threatening a holding overrides cooldown and quiet hours")
        return SendDecision(False, True,
                            "quiet hours — inbox now, push after quiet hours")
    if intent.is_denial:
        return SendDecision(True, True, "denial overrides cooldown")
    return SendDecision(True, True, "clear to send")


# --------------------------------------------------------------------------
# Per-device delivery + push permission flow + inbox fallback
# --------------------------------------------------------------------------
class DeliveryStatus(str, Enum):
    QUEUED = "queued"
    SENT = "sent"
    DELIVERED = "delivered"       # device acknowledged (where supported)
    FAILED = "failed"
    EXPIRED = "expired"
    DROPPED_OBSOLETE = "dropped_obsolete"
    INBOX_ONLY = "inbox_only"


@dataclass(frozen=True)
class DeviceDelivery:
    device_id: str
    dedupe_key: str
    status: DeliveryStatus
    attempted_at: datetime | None = None
    detail: str | None = None


class PushPermissionState(str, Enum):
    NOT_ASKED = "not_asked"
    ASKED_BEHIND_TAP = "asked_behind_tap"   # prompt shown after explicit tap
    GRANTED = "granted"
    DENIED = "denied"
    UNSUPPORTED = "unsupported"             # e.g. browser without web push


@dataclass(frozen=True)
class PushSetup:
    """Permission flow state. The browser permission prompt may only be
    triggered from Ani's tap; a test notification must be received on the
    device before anyone claims closed-app alerts work."""
    state: PushPermissionState = PushPermissionState.NOT_ASKED
    test_sent_at: datetime | None = None
    test_received_at: datetime | None = None
    inbox_fallback_active: bool = True    # always true; inbox is the record

    def request_permission(self, *, via_explicit_tap: bool) -> "PushSetup":
        if not via_explicit_tap:
            raise PermissionError(
                "push permission must be requested behind an explicit tap, "
                "never on page load")
        if self.state in (PushPermissionState.GRANTED,
                          PushPermissionState.UNSUPPORTED):
            return self
        return replace(self, state=PushPermissionState.ASKED_BEHIND_TAP)

    def record_permission_result(self, granted: bool) -> "PushSetup":
        return replace(self, state=(PushPermissionState.GRANTED if granted
                                    else PushPermissionState.DENIED))

    def record_test(self, *, sent_at: datetime,
                    received_at: datetime | None) -> "PushSetup":
        _aware(sent_at, "sent_at")
        if received_at is not None:
            _aware(received_at, "received_at")
        return replace(self, test_sent_at=sent_at,
                       test_received_at=received_at)

    @property
    def device_verified(self) -> bool:
        return (self.state is PushPermissionState.GRANTED
                and self.test_received_at is not None)


def alert_readiness(*, hosted_scheduler_deployed: bool,
                    push_setup: PushSetup) -> dict:
    """The only sanctioned wording about closed-app alerts."""
    ready = hosted_scheduler_deployed and push_setup.device_verified
    if ready:
        status = "Closed-app alerts verified on this device."
    elif not hosted_scheduler_deployed:
        status = ("Closed-app alerts are NOT working: no hosted scheduler "
                  "is deployed yet. Checks run when you open the app; "
                  "alerts wait in the inbox.")
    else:
        status = ("Closed-app alerts are NOT verified on this device yet: "
                  "enable notifications and receive the test notification. "
                  "Until then, alerts wait in the inbox.")
    return {
        "closed_app_alerts_working": ready,
        "hosted_scheduler_deployed": hosted_scheduler_deployed,
        "device_verified": push_setup.device_verified,
        "inbox_fallback_active": True,
        "status": status,
    }


# --------------------------------------------------------------------------
# Bounded storage
# --------------------------------------------------------------------------
@dataclass(frozen=True)
class StorageBounds:
    max_inbox_items: int = 200
    max_feed_rows: int = 300
    max_run_records: int = 500
    max_delivery_records: int = 500
    retention_days: int = 90

    def __post_init__(self) -> None:
        for name in ("max_inbox_items", "max_feed_rows", "max_run_records",
                     "max_delivery_records", "retention_days"):
            if getattr(self, name) <= 0:
                raise ValueError(f"{name} must be positive")


def prune(items: list, *, cap: int, now: datetime,
          timestamp_of, retention_days: int = 90,
          protected_ids: set | None = None, id_of=None) -> list:
    """Bound a stored list: drop items older than retention first, then
    oldest-first until within cap. Protected ids (e.g. unread denials,
    threatened holdings) are never evicted by age or cap; they count
    toward the cap, so the bound is only exceeded if protected items
    alone exceed it."""
    _aware(now, "now")
    protected_ids = protected_ids or set()
    cutoff = now - timedelta(days=retention_days)

    def is_protected(item) -> bool:
        return id_of is not None and id_of(item) in protected_ids

    kept = [i for i in items
            if is_protected(i) or timestamp_of(i) >= cutoff]
    if len(kept) <= cap:
        return kept
    # Evict oldest unprotected first, preserving original order of survivors.
    order = sorted(range(len(kept)), key=lambda i: timestamp_of(kept[i]))
    evict: set[int] = set()
    for i in order:
        if len(kept) - len(evict) <= cap:
            break
        if not is_protected(kept[i]):
            evict.add(i)
    return [item for i, item in enumerate(kept) if i not in evict]
