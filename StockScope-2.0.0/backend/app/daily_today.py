"""Daily Intelligence — 20-second Today model, news/filings feed rows, digest ranking,
and Toronto briefing schedule logic.

Pure and clock-injected: every function takes ``now`` explicitly; nothing here
reads the wall clock, the network, or disk. Paper/educational only.

Design rules enforced here:
- Exactly ONE decision, ONE explaining number, ONE action on Today.
- Priority: threatened holding > eligible setup > high-impact event.
- Zero candidates is a valid, honest quiet day that states what was
  checked and what is missing — never padded with filler candidates.
- Digest is a ranked list with reasons, never generic counts
  ("3 new filings" tells Ani nothing; "XYZ insider cluster buy, unread" does).
- Feed rows stay unread until actually displayed; refreshing the feed
  preserves row position so the list never jumps under Ani's thumb.
"""
from __future__ import annotations

from dataclasses import dataclass, field, replace
from datetime import datetime, time, timedelta
from enum import Enum
from zoneinfo import ZoneInfo

TORONTO = ZoneInfo("America/Toronto")
SCHEMA_VERSION = "today/1"


def _aware(dt: datetime, name: str = "now") -> datetime:
    if dt.tzinfo is None:
        raise ValueError(f"{name} must be timezone-aware")
    return dt


# --------------------------------------------------------------------------
# Market session (CA + US listings both trade 09:30-16:00 Toronto time)
# --------------------------------------------------------------------------
class Session(str, Enum):
    PRE_MARKET = "pre_market"
    REGULAR = "regular"
    AFTER_HOURS = "after_hours"
    CLOSED = "closed"          # evening / overnight on a trading day
    NON_TRADING_DAY = "non_trading_day"


@dataclass(frozen=True)
class SessionInfo:
    session: Session
    label: str
    toronto_now: datetime
    next_open: datetime | None  # next 09:30 Toronto on a weekday (holiday-naive)

    def to_dict(self) -> dict:
        return {
            "session": self.session.value,
            "label": self.label,
            "toronto_now": self.toronto_now.isoformat(),
            "next_open": self.next_open.isoformat() if self.next_open else None,
        }


def _next_weekday_open(local: datetime) -> datetime:
    """Next 09:30 Toronto on a weekday. Holiday calendars are the caller's
    job (pass is_trading_day); this is the honest weekday approximation."""
    candidate = datetime.combine(local.date(), time(9, 30), tzinfo=TORONTO)
    if candidate <= local:
        candidate += timedelta(days=1)
    while candidate.weekday() >= 5:
        candidate += timedelta(days=1)
    return candidate


def market_session(now: datetime, *, is_trading_day: bool | None = None) -> SessionInfo:
    """Session for CA/US listings from an injected clock.

    ``is_trading_day`` lets the caller inject a real TSX/NYSE holiday
    calendar; when omitted, weekdays are assumed trading days.
    """
    local = _aware(now).astimezone(TORONTO)
    trading = local.weekday() < 5 if is_trading_day is None else is_trading_day
    if not trading:
        return SessionInfo(Session.NON_TRADING_DAY, "Markets closed today",
                           local, _next_weekday_open(local))
    t = local.time()
    if time(4, 0) <= t < time(9, 30):
        return SessionInfo(Session.PRE_MARKET, "Pre-market", local,
                           datetime.combine(local.date(), time(9, 30), tzinfo=TORONTO))
    if time(9, 30) <= t < time(16, 0):
        return SessionInfo(Session.REGULAR, "Market open", local, None)
    if time(16, 0) <= t < time(20, 0):
        return SessionInfo(Session.AFTER_HOURS, "After hours", local,
                           _next_weekday_open(local))
    return SessionInfo(Session.CLOSED, "Market closed", local, _next_weekday_open(local))


# --------------------------------------------------------------------------
# Today: one decision, one number, one action
# --------------------------------------------------------------------------
class CandidateKind(str, Enum):
    THREATENED_HOLDING = "threatened_holding"
    ELIGIBLE = "eligible"
    HIGH_IMPACT = "high_impact"


_PRIORITY = {
    CandidateKind.THREATENED_HOLDING: 0,
    CandidateKind.ELIGIBLE: 1,
    CandidateKind.HIGH_IMPACT: 2,
}


@dataclass(frozen=True)
class ExplainingNumber:
    """The single number that explains the decision, e.g. distance to stop."""
    label: str            # "Distance to stop"
    value: float
    unit: str = "%"       # "%", "CAD", "x volume", ...

    def render(self) -> str:
        sign = "+" if self.value > 0 and self.unit == "%" else ""
        return f"{self.label}: {sign}{self.value:g}{self.unit}"


@dataclass(frozen=True)
class TodayCandidate:
    listing_id: str
    symbol: str
    kind: CandidateKind
    decision: str                    # "Trim XYZ" / "Buy the dip: ABC" / "Watch DEF"
    explaining_number: ExplainingNumber
    action: str                      # the single next action, imperative
    next_trigger: str | None = None  # what would change this
    blocker: str | None = None       # what prevents acting now
    urgency: float = 0.0             # tie-breaker within a kind, higher first

    def sort_key(self) -> tuple:
        return (_PRIORITY[self.kind], -self.urgency, self.symbol)


@dataclass(frozen=True)
class TodayModel:
    schema_version: str
    as_of: datetime
    session: SessionInfo
    last_successful_check: datetime | None
    decision: str
    explaining_number: ExplainingNumber | None
    next_trigger: str | None
    blocker: str | None
    free_cad: float
    single_action: str
    quiet_day: bool
    checked: tuple[str, ...] = ()
    missing: tuple[str, ...] = ()
    lead_listing_id: str | None = None
    also_waiting: tuple[str, ...] = ()   # symbols of lower-priority candidates

    @property
    def check_age_minutes(self) -> float | None:
        if self.last_successful_check is None:
            return None
        return (self.as_of - self.last_successful_check).total_seconds() / 60.0

    def summary_lines(self) -> list[str]:
        """The 20-second read: at most 7 short lines."""
        lines = [f"{self.session.label} · {self.session.toronto_now:%a %b %d, %H:%M} Toronto"]
        if self.last_successful_check is None:
            lines.append("Last successful check: never — data not yet verified")
        else:
            lines.append(f"Last successful check: {self.last_successful_check.astimezone(TORONTO):%H:%M} Toronto")
        lines.append(f"Decision: {self.decision}")
        if self.explaining_number is not None:
            lines.append(self.explaining_number.render())
        if self.blocker:
            lines.append(f"Blocker: {self.blocker}")
        elif self.next_trigger:
            lines.append(f"Next trigger: {self.next_trigger}")
        if self.quiet_day:
            if self.checked:
                lines.append("Checked: " + ", ".join(self.checked))
            if self.missing:
                lines.append("Missing: " + ", ".join(self.missing))
        lines.append(f"Free CAD: ${self.free_cad:,.2f}")
        lines.append(f"Do this: {self.single_action}")
        return lines

    def estimated_read_seconds(self, words_per_minute: int = 180) -> float:
        words = sum(len(line.split()) for line in self.summary_lines())
        return words / words_per_minute * 60.0

    def to_dict(self) -> dict:
        return {
            "schema_version": self.schema_version,
            "as_of": self.as_of.isoformat(),
            "session": self.session.to_dict(),
            "last_successful_check": (
                self.last_successful_check.isoformat() if self.last_successful_check else None),
            "decision": self.decision,
            "explaining_number": (
                {"label": self.explaining_number.label,
                 "value": self.explaining_number.value,
                 "unit": self.explaining_number.unit}
                if self.explaining_number else None),
            "next_trigger": self.next_trigger,
            "blocker": self.blocker,
            "free_cad": self.free_cad,
            "single_action": self.single_action,
            "quiet_day": self.quiet_day,
            "checked": list(self.checked),
            "missing": list(self.missing),
            "lead_listing_id": self.lead_listing_id,
            "also_waiting": list(self.also_waiting),
            "summary_lines": self.summary_lines(),
        }


def build_today(
    now: datetime,
    *,
    candidates: list[TodayCandidate] | tuple[TodayCandidate, ...] = (),
    last_successful_check: datetime | None = None,
    free_cad: float = 0.0,
    checked: tuple[str, ...] = (),
    missing: tuple[str, ...] = (),
    is_trading_day: bool | None = None,
    stale_after_minutes: float = 24 * 60,
) -> TodayModel:
    """Build the Today model. Zero candidates => honest quiet day."""
    _aware(now)
    if last_successful_check is not None:
        _aware(last_successful_check, "last_successful_check")
    if free_cad < 0:
        raise ValueError("free_cad cannot be negative; clamp upstream and say why")
    session = market_session(now, is_trading_day=is_trading_day)

    stale_blocker = None
    if last_successful_check is None:
        stale_blocker = "No successful check yet — nothing here is verified"
    elif (now - last_successful_check).total_seconds() / 60.0 > stale_after_minutes:
        stale_blocker = "Last successful check is stale — recheck before acting"

    ordered = sorted(candidates, key=lambda c: c.sort_key())
    if not ordered:
        return TodayModel(
            schema_version=SCHEMA_VERSION,
            as_of=now,
            session=session,
            last_successful_check=last_successful_check,
            decision="No action today",
            explaining_number=None,
            next_trigger=None,
            blocker=stale_blocker,
            free_cad=free_cad,
            single_action=("Run a check now" if stale_blocker
                           else "Nothing to do — check again after the next session"),
            quiet_day=True,
            checked=tuple(checked),
            missing=tuple(missing),
        )

    lead = ordered[0]
    return TodayModel(
        schema_version=SCHEMA_VERSION,
        as_of=now,
        session=session,
        last_successful_check=last_successful_check,
        decision=lead.decision,
        explaining_number=lead.explaining_number,
        next_trigger=lead.next_trigger,
        blocker=lead.blocker or stale_blocker,
        free_cad=free_cad,
        single_action=lead.action,
        quiet_day=False,
        checked=tuple(checked),
        missing=tuple(missing),
        lead_listing_id=lead.listing_id,
        also_waiting=tuple(c.symbol for c in ordered[1:]),
    )


# --------------------------------------------------------------------------
# News & filings feed rows
# --------------------------------------------------------------------------
class FeedStatus(str, Enum):
    NEW = "new"
    CONFIRMED = "confirmed"
    AMENDED = "amended"
    DENIED = "denied"
    WITHDRAWN = "withdrawn"
    STALE = "stale"


@dataclass(frozen=True)
class FeedRow:
    row_id: str
    company: str
    exchange: str                    # "TSX", "NYSE", "NASDAQ", ...
    actor: str                       # "Insider (CEO)", "Company", "SEC", ...
    status: FeedStatus
    headline: str
    size_label: str | None = None    # "12,400 shares", "$2.1M CAD"
    happened_at: datetime | None = None   # when the event occurred
    public_at: datetime | None = None     # when it became public
    reaction: str | None = None      # price/volume reaction since disclosure
    risk: str | None = None          # plain-English risk note
    next_check: str | None = None    # what to verify next, and when
    actions: tuple[str, ...] = ("open_research", "pin", "dismiss")
    materiality: float = 0.0         # 0..1, for digest ranking
    unread: bool = True
    displayed_at: datetime | None = None

    def __post_init__(self) -> None:
        if not 0.0 <= self.materiality <= 1.0:
            raise ValueError("materiality must be within 0..1")
        for name in ("happened_at", "public_at", "displayed_at"):
            value = getattr(self, name)
            if value is not None:
                _aware(value, name)
        if self.unread and self.displayed_at is not None:
            raise ValueError("a displayed row cannot still be unread")

    def mark_displayed(self, at: datetime) -> "FeedRow":
        """Unread clears ONLY when the row was actually on screen."""
        _aware(at, "at")
        if not self.unread:
            return self
        return replace(self, unread=False, displayed_at=at)

    def to_dict(self) -> dict:
        return {
            "row_id": self.row_id, "company": self.company,
            "exchange": self.exchange, "actor": self.actor,
            "status": self.status.value, "headline": self.headline,
            "size_label": self.size_label,
            "happened_at": self.happened_at.isoformat() if self.happened_at else None,
            "public_at": self.public_at.isoformat() if self.public_at else None,
            "reaction": self.reaction, "risk": self.risk,
            "next_check": self.next_check, "actions": list(self.actions),
            "materiality": self.materiality, "unread": self.unread,
            "displayed_at": self.displayed_at.isoformat() if self.displayed_at else None,
        }


class Feed:
    """Ordered feed that preserves position across refreshes.

    Upserting an existing row updates its fields in place (same index,
    read state kept unless the update is a material amendment flagged by
    the caller via ``reset_unread``). New rows append. Nothing re-sorts
    under the reader; ranking lives in the digest, not the feed order.
    """

    def __init__(self, rows: list[FeedRow] | None = None) -> None:
        self._rows: list[FeedRow] = []
        self._index: dict[str, int] = {}
        for row in rows or []:
            self.upsert(row)

    def upsert(self, row: FeedRow, *, reset_unread: bool = False) -> int:
        if row.row_id in self._index:
            i = self._index[row.row_id]
            old = self._rows[i]
            merged = row
            if not reset_unread:
                merged = replace(row, unread=old.unread,
                                 displayed_at=old.displayed_at)
            self._rows[i] = merged
            return i
        self._index[row.row_id] = len(self._rows)
        self._rows.append(row)
        return self._index[row.row_id]

    def mark_displayed(self, row_ids: list[str], at: datetime) -> int:
        changed = 0
        for row_id in row_ids:
            i = self._index.get(row_id)
            if i is not None and self._rows[i].unread:
                self._rows[i] = self._rows[i].mark_displayed(at)
                changed += 1
        return changed

    @property
    def rows(self) -> tuple[FeedRow, ...]:
        return tuple(self._rows)

    @property
    def unread_count(self) -> int:
        return sum(1 for r in self._rows if r.unread)


# --------------------------------------------------------------------------
# Digest ranking — ranked reasons, not generic counts
# --------------------------------------------------------------------------
@dataclass(frozen=True)
class DigestItem:
    item_id: str
    headline: str
    kind: CandidateKind | None = None   # None = plain feed item
    materiality: float = 0.0            # 0..1
    public_at: datetime | None = None
    unread: bool = False
    reason: str = ""                    # why this rank, in plain English


def rank_digest(items: list[DigestItem], now: datetime,
                *, limit: int = 5) -> list[DigestItem]:
    """Rank by consequence first, then materiality, unread, recency.

    A threatened holding always outranks a merely interesting filing.
    The returned items carry a ``reason``; callers must not replace this
    with counts.
    """
    _aware(now)

    def key(item: DigestItem) -> tuple:
        kind_rank = _PRIORITY[item.kind] if item.kind is not None else 3
        age_hours = ((now - item.public_at).total_seconds() / 3600.0
                     if item.public_at else 1e9)
        return (kind_rank, -item.materiality, 0 if item.unread else 1, age_hours)

    ranked = sorted(items, key=key)[:limit]
    out = []
    for item in ranked:
        if item.reason:
            out.append(item)
            continue
        if item.kind is CandidateKind.THREATENED_HOLDING:
            reason = "A holding you own is threatened"
        elif item.kind is CandidateKind.ELIGIBLE:
            reason = "Setup is eligible now"
        elif item.kind is CandidateKind.HIGH_IMPACT:
            reason = "High-impact event for a tracked name"
        elif item.materiality >= 0.7:
            reason = "Material filing/news"
        elif item.unread:
            reason = "Unread"
        else:
            reason = "Recent"
        out.append(replace(item, reason=reason))
    return out


# --------------------------------------------------------------------------
# Briefings: 08:00 Toronto morning, intraday changes, after-close,
# weekly review, quiet hours. Pure, clock-injected, DST-aware.
# --------------------------------------------------------------------------
class BriefingKind(str, Enum):
    MORNING = "morning"            # 08:00 Toronto, trading days
    INTRADAY_CHANGE = "intraday"   # only when something material changed
    AFTER_CLOSE = "after_close"    # 16:15 Toronto, trading days
    WEEKLY_REVIEW = "weekly"       # Sunday 18:00 Toronto


@dataclass(frozen=True)
class BriefingSchedule:
    morning_at: time = time(8, 0)
    after_close_at: time = time(16, 15)
    weekly_weekday: int = 6        # Sunday
    weekly_at: time = time(18, 0)
    quiet_start: time = time(22, 0)
    quiet_end: time = time(7, 0)


DEFAULT_SCHEDULE = BriefingSchedule()


def _local_on(day, at: time) -> datetime:
    # 08:00 / 16:15 / 18:00 never fall in the 02:00 DST gap or fold, so a
    # plain ZoneInfo construction is unambiguous for this schedule.
    return datetime.combine(day, at, tzinfo=TORONTO)


def is_quiet_hours(now: datetime,
                   schedule: BriefingSchedule = DEFAULT_SCHEDULE) -> bool:
    t = _aware(now).astimezone(TORONTO).time()
    if schedule.quiet_start <= schedule.quiet_end:
        return schedule.quiet_start <= t < schedule.quiet_end
    return t >= schedule.quiet_start or t < schedule.quiet_end


def should_send(kind: BriefingKind, now: datetime, *, urgent: bool = False,
                schedule: BriefingSchedule = DEFAULT_SCHEDULE) -> bool:
    """Quiet hours suppress everything except urgent (e.g. a denial that
    kills a thesis, or a threatened holding). Urgency is the caller's
    explicit claim, never inferred from materiality alone."""
    if urgent:
        return True
    return not is_quiet_hours(now, schedule)


def next_briefing(now: datetime, kind: BriefingKind,
                  schedule: BriefingSchedule = DEFAULT_SCHEDULE) -> datetime:
    """Next scheduled instant for a briefing kind, Toronto wall-clock,
    correct across DST transitions."""
    local = _aware(now).astimezone(TORONTO)
    if kind is BriefingKind.INTRADAY_CHANGE:
        raise ValueError("intraday briefings are change-driven, not scheduled")
    for offset in range(0, 8):
        day = (local + timedelta(days=offset)).date()
        if kind is BriefingKind.MORNING:
            if day.weekday() >= 5:
                continue
            candidate = _local_on(day, schedule.morning_at)
        elif kind is BriefingKind.AFTER_CLOSE:
            if day.weekday() >= 5:
                continue
            candidate = _local_on(day, schedule.after_close_at)
        else:  # WEEKLY_REVIEW
            if day.weekday() != schedule.weekly_weekday:
                continue
            candidate = _local_on(day, schedule.weekly_at)
        if candidate > local:
            return candidate
    raise AssertionError("unreachable: a weekly schedule repeats within 8 days")


def due_briefings(now: datetime,
                  last_sent: dict[BriefingKind, datetime],
                  schedule: BriefingSchedule = DEFAULT_SCHEDULE,
                  *, is_trading_day: bool | None = None) -> list[BriefingKind]:
    """Which scheduled briefings are due at ``now`` and not yet sent today
    (weekly: not yet sent this week). Intraday is never 'due' by clock —
    it fires on material change via should_send()."""
    local = _aware(now).astimezone(TORONTO)
    trading = local.weekday() < 5 if is_trading_day is None else is_trading_day
    due: list[BriefingKind] = []

    def sent_since(kind: BriefingKind, boundary: datetime) -> bool:
        sent = last_sent.get(kind)
        return sent is not None and _aware(sent) >= boundary

    if trading and local.time() >= schedule.morning_at:
        if not sent_since(BriefingKind.MORNING, _local_on(local.date(), time(0, 0))):
            due.append(BriefingKind.MORNING)
    if trading and local.time() >= schedule.after_close_at:
        if not sent_since(BriefingKind.AFTER_CLOSE, _local_on(local.date(), time(0, 0))):
            due.append(BriefingKind.AFTER_CLOSE)
    if local.weekday() == schedule.weekly_weekday and local.time() >= schedule.weekly_at:
        week_start = _local_on(local.date() - timedelta(days=6), time(0, 0))
        if not sent_since(BriefingKind.WEEKLY_REVIEW, week_start):
            due.append(BriefingKind.WEEKLY_REVIEW)
    return due
