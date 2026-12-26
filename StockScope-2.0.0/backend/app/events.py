"""Stable event model for StockScope Daily Intelligence (slice B, integrated).

Adapted from the slice-b overlay into the real backend as ``app.events``.
Pure stdlib; sibling modules import it relatively (``from .events import``).

Pure stdlib, no I/O, no network.  Every timestamp is stored timezone-aware
in UTC; America/Toronto is a *display* conversion only.  A date-only source
keeps ``precision="date"`` and must never be presented as an intraday time.

Knowability rule (anti-lookahead): an event is knowable at ``as_of`` only
when its public time (and, if recorded, first-observed time) is <= as_of.
The underlying event/signing time being in the past is NOT sufficient --
that is exactly the Intel/NVIDIA 2025-09-15 signing vs 2025-09-18
announcement trap exercised in replay.py.
"""
from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field, replace
from datetime import date, datetime, time, timedelta, timezone
from enum import Enum
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse
from zoneinfo import ZoneInfo

PARSER_VERSION = "daily-intelligence-events/1.0"
TORONTO = ZoneInfo("America/Toronto")
UTC = timezone.utc

__all__ = [
    "PARSER_VERSION", "TORONTO", "UTC", "Stage", "SourceQuality", "Precision",
    "Actor", "Terms", "Event", "StoryCluster", "validate_https_url",
    "canonical_url", "date_only", "parse_datetime_utc", "dedupe_stories",
    "link_revisions", "apply_correction", "apply_withdrawal",
]


class Stage(str, Enum):
    UNVERIFIED = "unverified"
    REPORTED = "reported"
    SIGNED = "signed"
    COMPLETED = "completed"
    CORRECTED = "corrected"
    DENIED = "denied"
    DELAYED = "delayed"


class SourceQuality(str, Enum):
    PRIMARY_FILING = "primary_filing"      # SEC / SEDAR+ filing
    PRIMARY_ISSUER = "primary_issuer"      # issuer/investor press release
    REGULATOR = "regulator"
    REPUTABLE_NEWS = "reputable_news"
    AGGREGATOR = "aggregator"
    SOCIAL = "social"
    UNKNOWN = "unknown"

    @property
    def rank(self) -> int:
        return {
            "primary_filing": 0, "regulator": 1, "primary_issuer": 2,
            "reputable_news": 3, "aggregator": 4, "social": 5, "unknown": 6,
        }[self.value]

    @property
    def is_primary(self) -> bool:
        return self.rank <= 2


class Precision(str, Enum):
    INSTANT = "instant"
    DATE = "date"          # source gave a calendar date only


def _aware_utc(value: datetime | None, name: str) -> datetime | None:
    if value is None:
        return None
    if value.tzinfo is None:
        raise ValueError(f"{name} must be timezone-aware; naive times are rejected")
    return value.astimezone(UTC)


def validate_https_url(url: str | None) -> str | None:
    """Primary-source URLs must be https with a host; anything else raises."""
    if url is None:
        return None
    parsed = urlparse(url.strip())
    if parsed.scheme != "https" or not parsed.netloc:
        raise ValueError(f"primary URL must be https with a host: {url!r}")
    if parsed.username or parsed.password:
        raise ValueError("primary URL must not embed credentials")
    return url.strip()


_TRACKING = {"utm_source", "utm_medium", "utm_campaign", "utm_term",
             "utm_content", "fbclid", "gclid", "ref", "source"}


def canonical_url(url: str | None) -> str | None:
    if not url:
        return None
    p = urlparse(url.strip())
    query = urlencode([(k, v) for k, v in parse_qsl(p.query)
                       if k.lower() not in _TRACKING])
    path = re.sub(r"/+$", "", p.path) or "/"
    return urlunparse((p.scheme.lower(), p.netloc.lower(), path, "", query, ""))


@dataclass(frozen=True)
class Actor:
    name: str
    role: str                      # issuer / buyer / seller / manager / insider ...
    actor_id: str | None = None    # CIK or internal id when known

    def key(self) -> str:
        return (self.actor_id or self.name).strip().lower()


@dataclass(frozen=True)
class Terms:
    """Deal terms with explicit units; unknown stays None, never 0."""
    amount: float | None = None
    currency: str | None = None            # ISO code, e.g. "USD" / "CAD"
    shares: int | None = None
    price_per_share: float | None = None
    percent_of_class: float | None = None  # 0-100, as reported
    conditional: bool = False              # subject to closing conditions
    conditions: tuple[str, ...] = ()
    extra: tuple[tuple[str, str], ...] = ()  # (label, "value unit") pairs

    def __post_init__(self) -> None:
        if self.amount is not None and not self.currency:
            raise ValueError("amount requires an explicit currency unit")
        if self.price_per_share is not None and not self.currency:
            raise ValueError("price_per_share requires an explicit currency unit")
        if self.shares is not None and self.shares < 0:
            raise ValueError("shares cannot be negative")
        if self.amount is not None and self.amount < 0:
            raise ValueError("amount cannot be negative")
        if self.currency is not None and not re.fullmatch(r"[A-Z]{3}", self.currency):
            raise ValueError("currency must be a 3-letter ISO code, e.g. USD/CAD")
        if self.percent_of_class is not None and not 0 <= self.percent_of_class <= 100:
            raise ValueError("percent_of_class must be within 0-100")

    def fingerprint(self) -> tuple:
        return (self.amount, self.currency, self.shares,
                self.price_per_share, self.percent_of_class)


@dataclass(frozen=True)
class Event:
    event_type: str
    stage: Stage
    issuer_id: str
    listing_ids: tuple[str, ...] = ()        # e.g. ("NASDAQ:INTC", "TSX:SHOP")
    actors: tuple[Actor, ...] = ()
    terms: Terms = field(default_factory=Terms)
    document_id: str | None = None
    accession: str | None = None             # SEC accession number
    primary_url: str | None = None
    evidence_location: str | None = None     # e.g. "Item 3.02, para 1"
    source_quality: SourceQuality = SourceQuality.UNKNOWN
    source_name: str | None = None
    origin_id: str | None = None             # independent-origin identity
    contradictions: tuple[str, ...] = ()
    # Times (all aware UTC after construction)
    event_time: datetime | None = None               # when it happened/signed
    public_time: datetime | None = None              # when public could know
    filing_acceptance_time: datetime | None = None   # EDGAR acceptance
    first_observed_time: datetime | None = None      # when WE first saw it
    retrieval_time: datetime | None = None           # when this copy fetched
    precision: Precision = Precision.INSTANT
    parser_version: str = PARSER_VERSION
    revision: int = 1
    revision_of: str | None = None           # id of the event this revises
    withdrawn: bool = False
    headline_only: bool = False
    id: str | None = None

    def __post_init__(self) -> None:
        object.__setattr__(self, "primary_url", validate_https_url(self.primary_url))
        for name in ("event_time", "public_time", "filing_acceptance_time",
                     "first_observed_time", "retrieval_time"):
            object.__setattr__(self, name, _aware_utc(getattr(self, name), name))
        if self.revision < 1:
            raise ValueError("revision starts at 1")
        if self.id is None:
            object.__setattr__(self, "id", self._stable_id())

    # -- identity ---------------------------------------------------------
    def story_key(self) -> tuple:
        """Identity of the underlying story, independent of who copied it."""
        entities = tuple(sorted(a.key() for a in self.actors)) or (self.issuer_id.lower(),)
        when = self.event_time.date().isoformat() if self.event_time else ""
        # Document/accession is a grouping signal in dedupe_stories, NOT
        # part of story identity: the signing 8-K, the joint release and
        # the completion 8-K are three documents, one story.
        return (self.issuer_id.lower(), self.event_type.lower(), entities,
                self.terms.fingerprint(), when)

    def _stable_id(self) -> str:
        raw = repr((self.story_key(), self.stage.value, self.revision,
                    canonical_url(self.primary_url))).encode()
        return "evt_" + hashlib.sha256(raw).hexdigest()[:20]

    # -- time semantics ---------------------------------------------------
    @property
    def knowable_time(self) -> datetime | None:
        """Earliest moment this could legitimately be shown as known."""
        candidates = [t for t in (self.public_time, self.filing_acceptance_time)
                      if t is not None]
        if not candidates:
            return None
        knowable = min(candidates)
        if self.first_observed_time is not None:
            knowable = max(knowable, self.first_observed_time)
        return knowable

    def is_knowable(self, as_of: datetime) -> bool:
        as_of = _aware_utc(as_of, "as_of")
        kt = self.knowable_time
        if kt is None:
            return False
        if self.precision is Precision.DATE:
            # Date-only: do not claim intraday knowability on that date
            # unless a precise public/acceptance time was also recorded.
            if self.public_time is None and self.filing_acceptance_time is None:
                return as_of.date() > kt.date()
        return kt <= as_of

    def freshness(self, now: datetime) -> str:
        """fresh / recent / stale / unknown, from public+retrieval times."""
        now = _aware_utc(now, "now")
        ref = self.retrieval_time or self.public_time
        if ref is None:
            return "unknown"
        age = now - ref
        if age < timedelta(0):
            return "future_dated"
        if age <= timedelta(hours=36):
            return "fresh"
        if age <= timedelta(days=7):
            return "recent"
        return "stale"

    def display_times_toronto(self) -> dict[str, str | None]:
        out: dict[str, str | None] = {}
        for name in ("event_time", "public_time", "filing_acceptance_time",
                     "first_observed_time", "retrieval_time"):
            value = getattr(self, name)
            if value is None:
                out[name] = None
            elif (self.precision is Precision.DATE
                    and value.hour == value.minute == value.second == 0):
                # Midnight-UTC placeholder from date_only(): show the
                # sourced calendar date itself, not a Toronto-shifted one.
                # A real known instant (e.g. announcement time) on a
                # date-precision event still displays as a clock time.
                out[name] = value.strftime("%Y-%m-%d") + " (date only)"
            else:
                out[name] = value.astimezone(TORONTO).strftime("%Y-%m-%d %H:%M %Z")
        return out

    def revised(self, **changes) -> "Event":
        """Next revision of this event, linked back to it."""
        changes.setdefault("revision", self.revision + 1)
        changes.setdefault("revision_of", self.id)
        changes["id"] = None
        return replace(self, **changes)

    def to_dict(self, *, now: datetime | None = None) -> dict:
        """JSON-safe view for service/API wiring.  Times are ISO-8601 UTC;
        Toronto strings are display-only; date-only facts keep their flag
        so the UI never invents a clock time."""
        def iso(v: datetime | None) -> str | None:
            return v.astimezone(UTC).isoformat() if v is not None else None
        return {
            "id": self.id,
            "event_type": self.event_type,
            "stage": self.stage.value,
            "issuer_id": self.issuer_id,
            "listing_ids": list(self.listing_ids),
            "actors": [{"name": a.name, "role": a.role, "actor_id": a.actor_id}
                       for a in self.actors],
            "terms": {
                "amount": self.terms.amount, "currency": self.terms.currency,
                "shares": self.terms.shares,
                "price_per_share": self.terms.price_per_share,
                "percent_of_class": self.terms.percent_of_class,
                "conditional": self.terms.conditional,
                "conditions": list(self.terms.conditions),
                "extra": [list(pair) for pair in self.terms.extra],
            },
            "document_id": self.document_id,
            "accession": self.accession,
            "primary_url": self.primary_url,
            "evidence_location": self.evidence_location,
            "source_quality": self.source_quality.value,
            "is_primary_source": self.source_quality.is_primary,
            "source_name": self.source_name,
            "origin_id": self.origin_id,
            "contradictions": list(self.contradictions),
            "event_time": iso(self.event_time),
            "public_time": iso(self.public_time),
            "filing_acceptance_time": iso(self.filing_acceptance_time),
            "first_observed_time": iso(self.first_observed_time),
            "retrieval_time": iso(self.retrieval_time),
            "knowable_time": iso(self.knowable_time),
            "precision": self.precision.value,
            "display_times_toronto": self.display_times_toronto(),
            "freshness": self.freshness(now) if now is not None else None,
            "parser_version": self.parser_version,
            "revision": self.revision,
            "revision_of": self.revision_of,
            "withdrawn": self.withdrawn,
            "headline_only": self.headline_only,
        }


def date_only(d: date) -> datetime:
    """Midnight UTC placeholder for a date-only fact (precision flag carries
    the real meaning; never render this as a clock time)."""
    return datetime.combine(d, time.min, tzinfo=UTC)


def parse_datetime_utc(value: str | datetime | None) -> datetime | None:
    """Parse a provider timestamp (ISO-8601 incl. ``Z``, or RFC-822 as used
    by Yahoo/Google News RSS) into aware UTC.  Returns None when the value
    is empty/unparseable -- callers must treat that as *unknown time*, never
    as 'now'.  A naive ISO value is assumed UTC only when it carries no
    offset at all (provider feeds are UTC-stamped); date-only strings stay
    date-only via the caller's Precision flag."""
    if value is None:
        return None
    if isinstance(value, datetime):
        return _aware_utc(value, "value") if value.tzinfo else value.replace(tzinfo=UTC)
    text = str(value).strip()
    if not text:
        return None
    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        from email.utils import parsedate_to_datetime
        try:
            parsed = parsedate_to_datetime(text)
        except (TypeError, ValueError):
            return None
        if parsed is None:
            return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=UTC)
    return parsed.astimezone(UTC)


# --------------------------------------------------------------------------
# Story dedupe / revision linking / contradictions
# --------------------------------------------------------------------------

@dataclass
class StoryCluster:
    key: tuple
    events: list[Event]

    @property
    def independent_origins(self) -> int:
        """40 syndicated copies of one wire story count as ONE origin."""
        origins = set()
        for e in self.events:
            origins.add(e.origin_id or canonical_url(e.primary_url)
                        or e.accession or e.document_id or e.source_name or e.id)
        return len(origins)

    @property
    def representative(self) -> Event:
        """Highest-quality, latest-revision copy; primary source wins."""
        live = [e for e in self.events if not e.withdrawn] or self.events
        return sorted(live, key=lambda e: (e.source_quality.rank,
                                           -e.revision,
                                           e.public_time or datetime.max.replace(tzinfo=UTC)))[0]

    @property
    def withdrawn(self) -> bool:
        return any(e.withdrawn or e.stage is Stage.DENIED for e in self.events)

    @property
    def contradictions(self) -> tuple[str, ...]:
        found = {c for e in self.events for c in e.contradictions}
        # Amounts are compared with their currency: USD 5B vs CAD 5B is a
        # contradiction, not agreement.  Currencies are never mixed silently.
        amounts = {(e.terms.amount, e.terms.currency) for e in self.events
                   if e.terms.amount is not None}
        shares = {e.terms.shares for e in self.events if e.terms.shares is not None}
        stages = {e.stage for e in self.events}
        if len(amounts) > 1:
            found.add("conflicting amounts reported: " + ", ".join(f"{cur} {amt:,.0f}" for amt, cur in sorted(amounts, key=lambda x: (x[1] or "", x[0]))))
        if len(shares) > 1:
            found.add(f"conflicting share counts reported: {sorted(shares)}")
        if Stage.DENIED in stages and stages & {Stage.SIGNED, Stage.COMPLETED}:
            found.add("denied by one source while another reports signed/completed")
        return tuple(sorted(found))

    def to_dict(self, *, now: datetime | None = None) -> dict:
        """JSON-safe story view: representative first-class, copies counted
        by independent origin, contradictions/withdrawal surfaced."""
        return {
            "representative": self.representative.to_dict(now=now),
            "events": [e.to_dict(now=now) for e in self.events],
            "event_count": len(self.events),
            "independent_origins": self.independent_origins,
            "withdrawn": self.withdrawn,
            "contradictions": list(self.contradictions),
        }


def dedupe_stories(events: list[Event]) -> list[StoryCluster]:
    """Group copies/revisions of one story (transitively, order-free).

    Two events join one cluster when they share any of: accession/document
    id, canonical primary URL (same issuer), a revision_of link, or the
    story_key (issuer + type + entities + terms + event date; stage is not
    part of it, so signing and completion are one story).  Union-find makes
    a correction that arrives *before* its original still land in the same
    cluster -- arrival order must not mint a duplicate story."""
    parent = list(range(len(events)))

    def find(i: int) -> int:
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    def union(i: int, j: int) -> None:
        ri, rj = find(i), find(j)
        if ri != rj:
            parent[max(ri, rj)] = min(ri, rj)

    seen: dict[tuple, int] = {}
    id_index = {e.id: i for i, e in enumerate(events) if e.id}
    for i, e in enumerate(events):
        signals: list[tuple] = [("story", e.story_key())]
        doc = (e.accession or e.document_id or "").strip().lower()
        if doc:
            signals.append(("doc", doc))
        url = canonical_url(e.primary_url)
        if url:
            signals.append(("url", e.issuer_id.lower(), url))
        for signal in signals:
            if signal in seen:
                union(i, seen[signal])
            else:
                seen[signal] = i
        if e.revision_of and e.revision_of in id_index:
            union(i, id_index[e.revision_of])
    groups: dict[int, list[Event]] = {}
    for i, e in enumerate(events):
        groups.setdefault(find(i), []).append(e)
    clusters = []
    for members in groups.values():
        members.sort(key=lambda e: (e.revision,
                                    e.public_time or datetime.max.replace(tzinfo=UTC)))
        clusters.append(StoryCluster(members[0].story_key(), members))
    return clusters

def link_revisions(events: list[Event]) -> list[Event]:
    """Return events ordered as a revision chain (oldest first), filling
    revision_of links where a later revision omitted them."""
    ordered = sorted(events, key=lambda e: (e.revision,
                                            e.public_time or datetime.max.replace(tzinfo=UTC)))
    out: list[Event] = []
    for e in ordered:
        if out and e.revision_of is None and e.revision > out[-1].revision:
            e = replace(e, revision_of=out[-1].id)
        out.append(e)
    return out


def apply_correction(original: Event, corrected_terms: Terms,
                     public_time: datetime, note: str) -> Event:
    return original.revised(stage=Stage.CORRECTED, terms=corrected_terms,
                            public_time=public_time,
                            contradictions=(f"correction: {note}",))


def apply_withdrawal(original: Event, public_time: datetime, note: str) -> Event:
    """Withdrawal/denial: the story stays visible as withdrawn, never
    silently deleted, so earlier signals can be audited."""
    return original.revised(stage=Stage.DENIED, withdrawn=True,
                            public_time=public_time,
                            contradictions=(f"withdrawn/denied: {note}",))
