"""Daily Intelligence — local (GitHub Pages / Safari) edition parity
and data portability.

The local edition is a single self-contained HTML file. Two copies exist by
design: the published ``docs/index.html`` and the reference
``StockScope-Safari.html``. They must never drift silently — parity is a
hash comparison, checked in CI, with generation as an explicit step.

Honesty rules for the local edition:
- It checks when opened. It must say so ("Checks when opened") and show the
  latest bar date it actually used.
- It must NEVER advertise closed-app alerts: with no hosted scheduler and
  no verified device test, that claim would be false. ``lint_local_copy``
  fails copy that makes the claim.

Export/import of pins + saved plans is pure and previewable: importing
first produces a preview (adds / duplicates / conflicts) and only an
explicit apply mutates anything. Duplicate-safe by stable ids.
"""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from datetime import datetime

SCHEMA_VERSION = "local-edition/1"
EXPORT_SCHEMA = "stockscope-export/1"

# Phrases the local edition must never use about alerts. Closed-app alerts
# require a hosted scheduler + verified device test (see app.monitor_policy).
FORBIDDEN_ALERT_CLAIMS = (
    "alerts while the app is closed",
    "closed-app alerts",
    "we'll notify you",
    "we will notify you",
    "push notifications enabled",
    "real-time alerts",
    "instant alerts",
)

REQUIRED_LOCAL_LABELS = ("Checks when opened",)


# --------------------------------------------------------------------------
# Parity: docs/index.html vs StockScope-Safari.html
# --------------------------------------------------------------------------
def content_hash(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


@dataclass(frozen=True)
class ParityResult:
    in_parity: bool
    reference_hash: str
    published_hash: str
    reference_bytes: int
    published_bytes: int
    detail: str

    def to_dict(self) -> dict:
        return {"in_parity": self.in_parity,
                "reference_hash": self.reference_hash,
                "published_hash": self.published_hash,
                "reference_bytes": self.reference_bytes,
                "published_bytes": self.published_bytes,
                "detail": self.detail}


def check_parity(reference: bytes, published: bytes) -> ParityResult:
    """Byte-exact parity. Any difference is drift and must be explained,
    not waved through — the published file is generated from the
    reference, never hand-edited."""
    ref_h, pub_h = content_hash(reference), content_hash(published)
    same = ref_h == pub_h
    return ParityResult(
        in_parity=same, reference_hash=ref_h, published_hash=pub_h,
        reference_bytes=len(reference), published_bytes=len(published),
        detail=("docs/index.html matches StockScope-Safari.html byte for byte"
                if same else
                "DRIFT: docs/index.html differs from StockScope-Safari.html — "
                "regenerate it from the reference; do not hand-edit either copy"))


def generate_published(reference: bytes) -> bytes:
    """Generation is a deliberate, reviewable copy of the reference bytes.
    Kept as a named step (not an ad-hoc cp) so CI and humans run the same
    operation and the diff is visible in review."""
    if not reference.strip():
        raise ValueError("reference HTML is empty — refusing to generate")
    return bytes(reference)


CI_PARITY_SNIPPET = """\
# .github/workflows/parity.yml — fail the build if the published local
# edition drifts from the reference Safari file.
name: local-edition-parity
on: [push, pull_request]
jobs:
  parity:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - name: docs/index.html must match StockScope-Safari.html
        run: |
          ref=$(sha256sum StockScope-Safari.html | cut -d' ' -f1)
          pub=$(sha256sum docs/index.html | cut -d' ' -f1)
          echo "reference: $ref"
          echo "published: $pub"
          if [ "$ref" != "$pub" ]; then
            echo "::error::Local edition drift — regenerate docs/index.html from StockScope-Safari.html"
            exit 1
          fi
"""


# --------------------------------------------------------------------------
# Honest labelling for the local edition
# --------------------------------------------------------------------------
@dataclass(frozen=True)
class LocalEditionLabels:
    checks_label: str          # always "Checks when opened"
    latest_bar_date: str | None
    alerts_label: str          # what alerts honestly do in this edition

    def render(self) -> str:
        bar = (f"Latest bar: {self.latest_bar_date}"
               if self.latest_bar_date else "Latest bar: unknown yet")
        return f"{self.checks_label} · {bar} · {self.alerts_label}"


def local_labels(latest_bar_date: str | None) -> LocalEditionLabels:
    return LocalEditionLabels(
        checks_label="Checks when opened",
        latest_bar_date=latest_bar_date,
        alerts_label=("Alerts appear in the inbox when you open the app — "
                      "nothing runs while it is closed"),
    )


def lint_local_copy(text: str) -> list[str]:
    """Return honesty violations in local-edition copy (empty = clean)."""
    lowered = text.lower()
    problems = [f"forbidden alert claim: {phrase!r}"
                for phrase in FORBIDDEN_ALERT_CLAIMS if phrase in lowered]
    for label in REQUIRED_LOCAL_LABELS:
        if label.lower() not in lowered:
            problems.append(f"missing required label: {label!r}")
    return problems


# --------------------------------------------------------------------------
# Hosted-app route config placeholder
# --------------------------------------------------------------------------
@dataclass(frozen=True)
class HostedRouteConfig:
    """Placeholder until a hosted app actually exists. ``base_url`` stays
    None and ``enabled`` False; the local edition must behave identically
    with this config present, and must not link anywhere."""
    base_url: str | None = None
    enabled: bool = False
    today_path: str = "/api/today"
    inbox_path: str = "/api/monitor/inbox"

    def __post_init__(self) -> None:
        if self.enabled and not self.base_url:
            raise ValueError("cannot enable hosted routes without a base_url")
        if self.base_url and not self.base_url.startswith("https://"):
            raise ValueError("hosted base_url must be https")

    @property
    def status(self) -> str:
        if not self.enabled:
            return ("No hosted app yet — local edition only. "
                    "Checks when opened; no closed-app alerts.")
        return f"Hosted app configured at {self.base_url}"


# --------------------------------------------------------------------------
# Export / import pins + saved plans (pure, previewable, duplicate-safe)
# --------------------------------------------------------------------------
@dataclass(frozen=True)
class Pin:
    pin_id: str
    listing_id: str
    symbol: str
    pinned_at: str            # ISO timestamp, kept opaque for portability
    note: str = ""


@dataclass(frozen=True)
class SavedPlan:
    plan_id: str
    listing_id: str
    symbol: str
    revision: str
    zone_low: float
    zone_high: float
    stop: float
    target: float
    saved_at: str

    def __post_init__(self) -> None:
        if not (0 < self.stop < self.zone_low <= self.zone_high < self.target):
            raise ValueError("require stop < zone_low <= zone_high < target")


def export_bundle(pins: list[Pin], plans: list[SavedPlan],
                  *, exported_at: datetime) -> dict:
    if exported_at.tzinfo is None:
        raise ValueError("exported_at must be timezone-aware")
    return {
        "schema": EXPORT_SCHEMA,
        "exported_at": exported_at.isoformat(),
        "pins": [vars(p) for p in pins],
        "saved_plans": [vars(p) for p in plans],
    }


def export_json(pins: list[Pin], plans: list[SavedPlan],
                *, exported_at: datetime) -> str:
    return json.dumps(export_bundle(pins, plans, exported_at=exported_at),
                      indent=2, sort_keys=True)


@dataclass(frozen=True)
class ImportPreview:
    pins_to_add: tuple[Pin, ...]
    pins_duplicate: tuple[str, ...]        # pin_ids already present
    plans_to_add: tuple[SavedPlan, ...]
    plans_duplicate: tuple[str, ...]       # plan_ids already present, same revision
    plans_conflict: tuple[str, ...]        # plan_ids present, DIFFERENT revision
    errors: tuple[str, ...]

    @property
    def is_clean(self) -> bool:
        return not self.errors and not self.plans_conflict

    def summary(self) -> str:
        return (f"{len(self.pins_to_add)} pin(s) to add, "
                f"{len(self.pins_duplicate)} duplicate pin(s) skipped; "
                f"{len(self.plans_to_add)} plan(s) to add, "
                f"{len(self.plans_duplicate)} duplicate plan(s) skipped, "
                f"{len(self.plans_conflict)} conflicting plan(s) held back"
                + (f"; errors: {'; '.join(self.errors)}" if self.errors else ""))


def preview_import(bundle: dict, *, existing_pins: list[Pin],
                   existing_plans: list[SavedPlan]) -> ImportPreview:
    """Pure preview: nothing is mutated. Duplicates (same id, same content
    revision) are skipped; conflicts (same plan id, different revision)
    are held back for Ani to decide — import never silently overwrites
    a saved plan."""
    errors: list[str] = []
    if bundle.get("schema") != EXPORT_SCHEMA:
        errors.append(f"unknown export schema: {bundle.get('schema')!r}")
        return ImportPreview((), (), (), (), (), tuple(errors))

    existing_pin_ids = {p.pin_id for p in existing_pins}
    existing_plan_by_id = {p.plan_id: p for p in existing_plans}

    pins_to_add, pins_dup = [], []
    seen_pin_ids: set[str] = set()
    for raw in bundle.get("pins", []):
        try:
            pin = Pin(**raw)
        except (TypeError, ValueError) as exc:
            errors.append(f"bad pin {raw!r}: {exc}")
            continue
        if pin.pin_id in existing_pin_ids or pin.pin_id in seen_pin_ids:
            pins_dup.append(pin.pin_id)
        else:
            seen_pin_ids.add(pin.pin_id)
            pins_to_add.append(pin)

    plans_to_add, plans_dup, plans_conflict = [], [], []
    seen_plan_ids: set[str] = set()
    for raw in bundle.get("saved_plans", []):
        try:
            plan = SavedPlan(**raw)
        except (TypeError, ValueError) as exc:
            errors.append(f"bad saved plan {raw!r}: {exc}")
            continue
        existing = existing_plan_by_id.get(plan.plan_id)
        if plan.plan_id in seen_plan_ids:
            plans_dup.append(plan.plan_id)
        elif existing is None:
            seen_plan_ids.add(plan.plan_id)
            plans_to_add.append(plan)
        elif existing.revision == plan.revision:
            plans_dup.append(plan.plan_id)
        else:
            plans_conflict.append(plan.plan_id)

    return ImportPreview(tuple(pins_to_add), tuple(pins_dup),
                         tuple(plans_to_add), tuple(plans_dup),
                         tuple(plans_conflict), tuple(errors))


def apply_import(preview: ImportPreview, *, existing_pins: list[Pin],
                 existing_plans: list[SavedPlan],
                 ) -> tuple[list[Pin], list[SavedPlan]]:
    """Apply a previewed import, returning NEW lists (inputs untouched).
    Conflicts and duplicates from the preview are not applied."""
    if preview.errors:
        raise ValueError(f"refusing to apply import with errors: {preview.errors}")
    return (list(existing_pins) + list(preview.pins_to_add),
            list(existing_plans) + list(preview.plans_to_add))
