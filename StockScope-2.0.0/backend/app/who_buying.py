"""Who-is-buying classifiers/parsers (Daily Intelligence slice B, integrated).

Adapted from the slice-b overlay as ``app.who_buying``.  Classifiers are
pure and fixture-driven (plain dicts in, plain dicts out, no keys).  The
only I/O is the EDGAR fetch helpers at the bottom: httpx, SEC-compliant
identifying User-Agent (same string as ``app.smart_money`` -- duplicated
rather than imported so smart_money can later import this module without a
cycle), polite sequential throttling, sec.gov-https-only URLs, and an
injectable client so tests run offline via httpx.MockTransport.

Hard rules encoded here:

* A signing is not a completion; an authorization is not a purchase.
* Form 4 code P venue is unknown (open-market OR private) -- never assume.
* 13F is delayed quarter-end context; it never proves buying *now*.
* "Newly / no longer reported" (13F) only with complete coverage of both
  periods; otherwise the honest label is "cannot tell".
* Canada (SEDAR+/SEDI) is manual-check links; missing != negative.
* Coverage is over followed names only -- never a whole-market claim.
* Paper-trading research only; nothing here emits an order.
"""
from __future__ import annotations

import logging
import re
import threading
import time
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from urllib.parse import urlparse

import httpx

from .events import Stage, parse_datetime_utc

log = logging.getLogger("stockscope.who_buying")

__all__ = [
    "LargeContext", "large_context", "classify_strategic_stage",
    "compare_13dg", "parse_form4", "insider_cluster", "compare_13f",
    "buyback_status", "index_flow_estimate", "canada_manual_links",
    "FollowTarget", "FollowRegistry", "FOLLOW_KINDS", "VERIFICATION_STATES",
    "SEC_USER_AGENT", "SEC_HEADERS", "normalize_cik", "classify_edgar_form",
    "fetch_edgar_submissions", "fetch_edgar_document", "parse_form4_xml",
]

# --------------------------------------------------------------------------
# "Large" context
# --------------------------------------------------------------------------

@dataclass(frozen=True)
class LargeContext:
    value: float | None                 # shares x price
    currency: str | None
    pct_of_outstanding: float | None
    pct_of_float: float | None
    adv_multiple: float | None          # shares / average daily volume
    adv_as_of: date | None              # denominator is dated, always shown
    dilution_pct_after_issuance: float | None
    unknowns: tuple[str, ...]
    label: str                          # large / notable / small / unknown

    def describe(self) -> str:
        bits = []
        if self.value is not None:
            bits.append(f"{self.currency} {self.value:,.0f}")
        if self.pct_of_outstanding is not None:
            bits.append(f"{self.pct_of_outstanding:.2f}% of shares outstanding")
        if self.pct_of_float is not None:
            bits.append(f"{self.pct_of_float:.2f}% of float")
        if self.adv_multiple is not None:
            bits.append(f"{self.adv_multiple:.1f}x ADV (ADV as of {self.adv_as_of})")
        if self.dilution_pct_after_issuance is not None:
            bits.append(f"new shares = {self.dilution_pct_after_issuance:.2f}% "
                        "of post-issuance count")
        if self.unknowns:
            bits.append("unknown: " + ", ".join(self.unknowns))
        return "; ".join(bits) or "size unknown"


def large_context(*, shares: int | None, price: float | None,
                  currency: str | None = None,
                  shares_outstanding: int | None = None,
                  float_shares: int | None = None,
                  adv_shares: float | None = None,
                  adv_as_of: date | None = None,
                  newly_issued: bool = False) -> LargeContext:
    unknowns: list[str] = []
    value = shares * price if (shares is not None and price is not None) else None
    if value is None:
        unknowns.append("transaction value (shares and/or price not disclosed)")
    if value is not None and not currency:
        unknowns.append("currency")
    pct_out = (100.0 * shares / shares_outstanding
               if shares is not None and shares_outstanding else None)
    if pct_out is None:
        unknowns.append("% of shares outstanding (denominator missing)")
    pct_float = (100.0 * shares / float_shares
                 if shares is not None and float_shares else None)
    if pct_float is None:
        unknowns.append("% of float (denominator missing)")
    adv_mult = None
    if shares is not None and adv_shares:
        if adv_as_of is None:
            unknowns.append("ADV multiple (ADV denominator undated -- not shown)")
        else:
            adv_mult = shares / adv_shares
    else:
        unknowns.append("ADV multiple (ADV missing)")
    dilution = None
    if newly_issued:
        if shares is not None and shares_outstanding:
            dilution = 100.0 * shares / (shares_outstanding + shares)
        else:
            unknowns.append("post-issuance dilution (pre-issuance count missing)")
    basis = pct_out if pct_out is not None else pct_float
    if basis is None:
        label = "unknown"
    elif basis >= 5.0:
        label = "large"
    elif basis >= 1.0:
        label = "notable"
    else:
        label = "small"
    return LargeContext(value, currency, pct_out, pct_float, adv_mult,
                        adv_as_of if adv_mult is not None else None,
                        dilution, tuple(unknowns), label)


# --------------------------------------------------------------------------
# Strategic investment staging
# --------------------------------------------------------------------------

_STAGE_SIGNALS: list[tuple[Stage, tuple[str, ...]]] = [
    (Stage.DENIED, ("denies", "denied", "no agreement", "not in talks",
                    "withdrawn", "terminated")),
    (Stage.DELAYED, ("delayed", "postponed", "pushed back", "extended closing")),
    (Stage.COMPLETED, ("completed the issuance", "closed the", "has closed",
                       "issuance and sale of", "completed its investment")),
    (Stage.SIGNED, ("securities purchase agreement", "entered into",
                    "agreed to purchase", "definitive agreement", "signed")),
    (Stage.REPORTED, ("reportedly", "in talks", "considering", "sources say",
                      "planning to invest")),
]


def classify_strategic_stage(text: str, *, primary_source: bool) -> dict:
    """Stage from disclosure text.  Non-primary text can never rise above
    REPORTED on its own; conditional language is surfaced, not dropped."""
    low = (text or "").lower()
    stage = Stage.UNVERIFIED
    for candidate, needles in _STAGE_SIGNALS:
        if any(n in low for n in needles):
            stage = candidate
            break
    if not primary_source and stage in (Stage.SIGNED, Stage.COMPLETED):
        stage = Stage.REPORTED
    conditional = any(n in low for n in (
        "subject to", "closing conditions", "regulatory approval",
        "antitrust", "customary conditions"))
    return {
        "stage": stage,
        "conditional": conditional,
        "is_buying_now": stage is Stage.COMPLETED,
        "caveat": ("signed != completed; shares not yet issued"
                   if stage is Stage.SIGNED else
                   "unverified report; no primary source" if stage in
                   (Stage.UNVERIFIED, Stage.REPORTED) else ""),
    }


# --------------------------------------------------------------------------
# Schedule 13D / 13G
# --------------------------------------------------------------------------

def compare_13dg(prior: dict | None, current: dict) -> dict:
    """prior/current: {form: '13D'|'13G', shares, pct_of_class, filed_date,
    event_date, purpose_text}.  A filing-date change is not a trade date."""
    form = str(current.get("form", "")).upper()
    caveats = []
    if form == "13D":
        caveats.append("13D: filer discloses possible intent to influence "
                       "control; read Item 4 purpose before inferring intent")
    elif form == "13G":
        caveats.append("13G: passive certification by filer; not proof of "
                       "future passivity, and amendments lag the event date")
    else:
        caveats.append("form not 13D/13G -- do not classify as beneficial-"
                       "ownership intent")
    if prior is None:
        return {"change": "first_filing_seen", "share_delta": None,
                "pct_delta": None, "caveats": caveats + [
                    "no prior filing in coverage; 'new position' is unproven"],
                "current": current}
    share_delta = (current["shares"] - prior["shares"]
                   if current.get("shares") is not None
                   and prior.get("shares") is not None else None)
    pct_delta = (round(current["pct_of_class"] - prior["pct_of_class"], 4)
                 if current.get("pct_of_class") is not None
                 and prior.get("pct_of_class") is not None else None)
    if share_delta is None:
        change = "unknown"
    elif share_delta > 0:
        change = "increased_reported"
    elif share_delta < 0:
        change = "decreased_reported"
    else:
        change = "unchanged_shares"
    if pct_delta not in (None, 0) and share_delta == 0:
        caveats.append("% of class moved with unchanged shares -- likely a "
                       "denominator (shares outstanding) change, not trading")
    caveats.append("delta is between filing snapshots; trades may have "
                   "occurred any time since the prior event date")
    return {"change": change, "share_delta": share_delta,
            "pct_delta": pct_delta, "caveats": caveats, "current": current,
            "prior": prior}


# --------------------------------------------------------------------------
# Form 4 insider transactions
# --------------------------------------------------------------------------

_FORM4_BUCKETS = {
    "P": "purchase", "S": "sale", "A": "grant_award", "G": "gift",
    "M": "option_exercise", "F": "tax_withholding", "D": "disposition_to_issuer",
    "C": "conversion", "X": "option_exercise", "J": "other",
}


def parse_form4(transactions: list[dict]) -> dict:
    """Each tx: {insider, code, shares, price, date, accession?}.
    Grants/gifts/exercises/withholding are separated and NEVER counted as
    buying.  Code P venue is unknown.  Exact duplicates are merged."""
    seen: set[tuple] = set()
    buckets: dict[str, list[dict]] = {}
    duplicates = 0
    for tx in transactions:
        code = str(tx.get("code", "")).upper()
        key = (str(tx.get("insider", "")).lower(), code, tx.get("shares"),
               tx.get("price"), str(tx.get("date")))
        if key in seen:
            duplicates += 1
            continue
        seen.add(key)
        bucket = _FORM4_BUCKETS.get(code, "other")
        entry = dict(tx)
        entry["code"] = code
        entry["venue"] = "unknown (open-market or private)" if code == "P" else None
        entry["counts_as_buying"] = code == "P"
        buckets.setdefault(bucket, []).append(entry)
    purchases = buckets.get("purchase", [])
    return {
        "buckets": buckets,
        "duplicates_merged": duplicates,
        "purchase_shares": sum(t.get("shares") or 0 for t in purchases),
        "purchase_value": sum((t.get("shares") or 0) * (t.get("price") or 0)
                              for t in purchases),
        "distinct_buyers": sorted({t.get("insider") for t in purchases if t.get("insider")}),
        "note": "only code P counts as buying; venue unknown; grants (A), "
                "gifts (G), exercises (M/X) and withholding (F) excluded",
    }


def insider_cluster(transactions: list[dict], *, window_days: int = 30,
                    min_distinct_buyers: int = 3) -> dict:
    parsed = parse_form4(transactions)
    purchases = sorted(parsed["buckets"].get("purchase", []),
                       key=lambda t: str(t.get("date")))
    dated: list[tuple[date, dict]] = []
    for t in purchases:
        try:
            dated.append((date.fromisoformat(str(t["date"])[:10]), t))
        except (KeyError, TypeError, ValueError):
            continue  # undated purchase cannot prove a cluster window
    best: list[dict] = []
    for i, (start_d, _start) in enumerate(dated):
        group = [t for d, t in dated[i:] if d - start_d <= timedelta(days=window_days)]
        if len({t.get("insider") for t in group if t.get("insider")}) > \
                len({t.get("insider") for t in best if t.get("insider")}):
            best = group
    buyers = sorted({t.get("insider") for t in best if t.get("insider")})
    return {
        "is_cluster": len(buyers) >= min_distinct_buyers,
        "distinct_buyers": buyers,
        "window_days": window_days,
        "purchase_shares": sum(t.get("shares") or 0 for t in best),
        "duplicates_merged": parsed["duplicates_merged"],
        "note": "cluster = distinct insiders with code-P purchases inside "
                "the window, duplicates merged; still not an entry signal alone",
    }


# --------------------------------------------------------------------------
# 13F (delayed institutional context)
# --------------------------------------------------------------------------

def compare_13f(prior: dict, current: dict) -> dict:
    """prior/current: {manager, period_end, filed_date, coverage_complete,
    holdings: {ticker: shares}}.  Delayed by design (filed up to 45 days
    after quarter-end); never evidence of buying today."""
    both_complete = bool(prior.get("coverage_complete")
                         and current.get("coverage_complete"))

    def _shares_map(holdings: dict) -> dict:
        # Accept both {ticker: shares} and app.smart_money's 13F shape
        # {cusip: {"shares": ..., "value_usd": ..., "issuer": ...}}.
        out = {}
        for key, value in (holdings or {}).items():
            out[key] = value.get("shares") if isinstance(value, dict) else value
        return out

    ph, ch = _shares_map(prior.get("holdings", {})), _shares_map(current.get("holdings", {}))
    rows = []
    for ticker in sorted(set(ph) | set(ch)):
        before, after = ph.get(ticker), ch.get(ticker)
        if before is None and after is not None:
            label = "newly reported" if both_complete else "cannot tell (coverage incomplete)"
        elif after is None and before is not None:
            label = "no longer reported" if both_complete else "cannot tell (coverage incomplete)"
        elif after is not None and before is not None and after != before:
            label = "increased reported" if after > before else "decreased reported"
        else:
            label = "unchanged reported"
        rows.append({"ticker": ticker, "prior_shares": before,
                     "current_shares": after, "label": label})
    lag = None
    if current.get("period_end") and current.get("filed_date"):
        lag = (date.fromisoformat(str(current["filed_date"])[:10])
               - date.fromisoformat(str(current["period_end"])[:10])).days
    return {
        "manager": current.get("manager"),
        "period_end": current.get("period_end"),
        "filed_date": current.get("filed_date"),
        "filing_lag_days": lag,
        "coverage_complete_both_periods": both_complete,
        "rows": rows,
        "caveat": "13F is a delayed quarter-end snapshot (long positions "
                  "only, no shorts/options context here); it does NOT show "
                  "current buying and must not be used as an entry trigger",
        "current_buy_inference": False,
    }


# --------------------------------------------------------------------------
# Buybacks and index flows
# --------------------------------------------------------------------------

def buyback_status(*, authorized_amount: float | None, currency: str | None,
                   actual_repurchased_amount: float | None = None,
                   actual_shares: int | None = None,
                   remaining_amount: float | None = None,
                   as_of: date | None = None) -> dict:
    """Authorization != actual repurchase.  Remaining is derived only when
    both authorization and actuals are known for the same program."""
    remaining = remaining_amount
    derived = False
    if remaining is None and authorized_amount is not None \
            and actual_repurchased_amount is not None:
        remaining = authorized_amount - actual_repurchased_amount
        derived = True
    return {
        "authorized_amount": authorized_amount, "currency": currency,
        "actual_repurchased_amount": actual_repurchased_amount,
        "actual_shares": actual_shares,
        "remaining_amount": remaining, "remaining_derived": derived,
        "as_of": as_of.isoformat() if as_of else None,
        "is_buying_evidence": actual_repurchased_amount is not None
        or actual_shares is not None,
        "caveat": "an authorization alone is not buying; only reported "
                  "actual repurchases (10-Q/10-K issuer purchases table) are",
    }


def index_flow_estimate(*, index_name: str, ticker: str,
                        estimated_shares: float | None,
                        methodology: str, effective_date: date | None) -> dict:
    return {
        "index": index_name, "ticker": ticker,
        "estimated_shares": estimated_shares,
        "methodology": methodology,
        "effective_date": effective_date.isoformat() if effective_date else None,
        "label": "ESTIMATE -- modelled index flow, not confirmed buying",
        "is_confirmed_buying": False,
    }


# --------------------------------------------------------------------------
# Canada: SEDAR+ / SEDI manual links
# --------------------------------------------------------------------------

def canada_manual_links(issuer_name: str) -> dict:
    """No free/keyless SEDAR+/SEDI feed is assumed.  We hand Ani labelled
    manual-check links; absence of a result here is NOT a negative signal."""
    return {
        "issuer": issuer_name,
        "status": "manual_check_required",
        "links": [
            {"label": "SEDAR+ (issuer filings, manual search)",
             "url": "https://www.sedarplus.ca/"},
            {"label": "SEDI (insider reports, manual search)",
             "url": "https://www.sedi.ca/"},
        ],
        "missing_is_negative": False,
        "caveat": "Canadian insider/early-warning data not auto-checked; "
                  "'nothing found' here means 'not checked', never 'nobody bought'",
    }


# --------------------------------------------------------------------------
# Follow registry + coverage
# --------------------------------------------------------------------------

FOLLOW_KINDS = ("company", "manager", "insider", "issuer")
VERIFICATION_STATES = ("verified", "pending", "unverified", "rejected")


@dataclass
class FollowTarget:
    name: str
    kind: str
    identifier: str | None = None        # CIK / ticker / SEDI profile id
    verification: str = "unverified"
    last_checked: datetime | None = None
    periods_checked: tuple[str, ...] = ()
    failures: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if self.kind not in FOLLOW_KINDS:
            raise ValueError(f"kind must be one of {FOLLOW_KINDS}")
        if self.verification not in VERIFICATION_STATES:
            raise ValueError(f"verification must be one of {VERIFICATION_STATES}")


@dataclass
class FollowRegistry:
    targets: list[FollowTarget] = field(default_factory=list)

    def add(self, target: FollowTarget) -> FollowTarget:
        for existing in self.targets:
            if (existing.kind, existing.name.lower()) == (target.kind, target.name.lower()):
                return existing          # idempotent; no duplicate follows
        self.targets.append(target)
        return target

    def verified(self) -> list[FollowTarget]:
        return [t for t in self.targets if t.verification == "verified"]

    def coverage_report(self, now: datetime) -> dict:
        checked = [t for t in self.targets if t.last_checked is not None]
        return {
            "followed": len(self.targets),
            "verified": len(self.verified()),
            "checked": len(checked),
            "unchecked": [t.name for t in self.targets if t.last_checked is None],
            "periods_checked": sorted({p for t in self.targets
                                       for p in t.periods_checked}),
            "failures": [{"name": t.name, "failures": list(t.failures)}
                         for t in self.targets if t.failures],
            "last_check": (max((t.last_checked for t in checked), default=None).isoformat()
                           if checked else None),
            "generated_at": now.isoformat() if isinstance(now, datetime) else now,
            "scope_claim": "followed names only -- this is NOT whole-market "
                           "coverage and silence outside the follow list "
                           "means nothing",
        }


# --------------------------------------------------------------------------
# EDGAR fetch helpers (the only I/O in this module)
#
# Mirrors app.smart_money's SEC etiquette: identifying User-Agent, polite
# sequential requests (SEC fair access is <=10 req/s; we stay far below),
# no keys.  ``client`` is injectable so tests use httpx.MockTransport and
# never touch the network.  Fetching is NOT wired into service.py yet --
# parent wiring decides when these run (see module report).
# --------------------------------------------------------------------------

# Same identifying UA as app.smart_money.SEC_USER_AGENT.  Duplicated on
# purpose: importing smart_money here would create a cycle the moment
# smart_money is wired to these classifiers.
SEC_USER_AGENT = "StockScope research app (https://github.com/Ani2213-max/StockScope-2.0.0)"
SEC_HEADERS = {"User-Agent": SEC_USER_AGENT, "Accept": "application/json, text/xml, */*"}
_SEC_MIN_INTERVAL = 0.12  # seconds between requests, as in smart_money
_sec_lock = threading.Lock()
_last_sec_request = 0.0


def normalize_cik(cik: str | int) -> str:
    """CIK as the zero-padded 10-digit string EDGAR submissions require."""
    digits = re.sub(r"\D", "", str(cik or ""))
    if not digits or len(digits) > 10:
        raise ValueError(f"invalid CIK: {cik!r}")
    return digits.zfill(10)


def _sec_get(client: httpx.Client, url: str) -> httpx.Response:
    """GET an https sec.gov URL only (SSRF guard), throttled, with UA."""
    parsed = urlparse(url)
    if parsed.scheme != "https" or not (parsed.hostname or "").endswith("sec.gov"):
        raise ValueError(f"EDGAR fetch restricted to https://*.sec.gov, got: {url!r}")
    global _last_sec_request
    with _sec_lock:
        wait = _SEC_MIN_INTERVAL - (time.monotonic() - _last_sec_request)
        if wait > 0:
            time.sleep(wait)
        _last_sec_request = time.monotonic()
    response = client.get(url, headers=SEC_HEADERS)
    response.raise_for_status()
    return response


_FORM_CATEGORIES = {
    "SC 13D": ("beneficial_ownership_13d",
               "possible control intent; read Item 4 purpose before inferring"),
    "SC 13D/A": ("beneficial_ownership_13d",
                 "amendment; delta is between filing snapshots, not a trade date"),
    "SC 13G": ("beneficial_ownership_13g",
               "passive certification; amendments lag the event date"),
    "SC 13G/A": ("beneficial_ownership_13g",
                 "amendment; % moves may be denominator changes, not trading"),
    "4": ("insider_form4",
          "only transaction code P counts as buying; venue unknown"),
    "4/A": ("insider_form4", "amended Form 4; supersedes the original filing"),
    "13F-HR": ("institutional_13f_delayed",
               "delayed quarter-end snapshot; never current-buying evidence"),
    "13F-HR/A": ("institutional_13f_delayed",
                 "amended delayed snapshot; never current-buying evidence"),
    "8-K": ("current_report_8k",
            "check Item numbers; signing/announcement/completion are distinct stages"),
    "10-Q": ("periodic_report", "issuer-purchases table = actual buybacks, if any"),
    "10-K": ("periodic_report", "issuer-purchases table = actual buybacks, if any"),
}


def classify_edgar_form(form: str) -> dict:
    """Map an EDGAR form type to a who-is-buying category + caveat."""
    normalized = str(form or "").strip().upper()
    category, caveat = _FORM_CATEGORIES.get(
        normalized, ("other_filing", "not a who-is-buying signal by form alone"))
    return {"form": normalized, "category": category, "caveat": caveat,
            "is_buying_evidence_by_itself": False}


def fetch_edgar_submissions(cik: str | int, *, forms: tuple[str, ...] | None = None,
                            limit: int = 50,
                            client: httpx.Client | None = None) -> list[dict]:
    """Recent filings for one CIK from data.sec.gov submissions JSON.

    Returns rows newest-first: form/category/caveat, accession, filing and
    report dates, acceptance_datetime (aware UTC ISO -- the knowability
    clock for events.Event.filing_acceptance_time), primary document and
    its https Archives URL, origin_id for independent-origin counting.
    ``forms`` filters exact form types (e.g. ("SC 13D", "SC 13G", "4")).
    Raises httpx errors / ValueError on bad CIK; callers record failures
    in FollowRegistry coverage rather than treating silence as negative.
    """
    padded = normalize_cik(cik)
    url = f"https://data.sec.gov/submissions/CIK{padded}.json"
    own_client = client is None
    client = client or httpx.Client(timeout=22.0, follow_redirects=True)
    try:
        data = _sec_get(client, url).json()
    finally:
        if own_client:
            client.close()
    recent = (data.get("filings") or {}).get("recent") or {}
    columns = ("form", "accessionNumber", "filingDate", "reportDate",
               "acceptanceDateTime", "primaryDocument", "primaryDocDescription")
    wanted = {f.upper() for f in forms} if forms else None
    rows: list[dict] = []
    for values in zip(*(recent.get(key, []) for key in columns)):
        form, accession, filed, report, accepted, primary_doc, description = values
        if wanted and str(form).upper() not in wanted:
            continue
        compact = str(accession).replace("-", "")
        doc_url = (f"https://www.sec.gov/Archives/edgar/data/{int(padded)}/"
                   f"{compact}/{primary_doc}") if primary_doc else None
        accepted_dt = parse_datetime_utc(accepted)
        rows.append({
            "cik": padded,
            **classify_edgar_form(form),
            "accession": accession,
            "filing_date": filed or None,
            "report_date": report or None,
            "acceptance_datetime": accepted_dt.isoformat() if accepted_dt else None,
            "primary_document": primary_doc or None,
            "description": description or None,
            "url": doc_url,
            "origin_id": f"sec:{accession}" if accession else None,
            "source_quality": "primary_filing",
        })
        if len(rows) >= limit:
            break
    return rows


def fetch_edgar_document(url: str, *, client: httpx.Client | None = None) -> str:
    """Fetch one EDGAR document's text (https sec.gov only, throttled)."""
    own_client = client is None
    client = client or httpx.Client(timeout=22.0, follow_redirects=True)
    try:
        return _sec_get(client, url).text
    finally:
        if own_client:
            client.close()


def _xml_local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def _xml_child_text(node: ET.Element, name: str) -> str | None:
    # Form 4 wraps most values: <transactionShares><value>1000</value>...
    for child in node.iter():
        if _xml_local(child.tag) != name:
            continue
        if child.text and child.text.strip():
            return child.text.strip()
        for sub in child.iter():
            if _xml_local(sub.tag) == "value" and sub.text and sub.text.strip():
                return sub.text.strip()
    return None


def parse_form4_xml(xml_text: str, *, accession: str | None = None) -> list[dict]:
    """Parse Form 4 ownership XML into parse_form4()-shaped transactions.

    Non-derivative and derivative transactions are both returned, flagged
    via ``derivative``; bucketing (only code P = buying, venue unknown)
    stays in parse_form4/insider_cluster.  Malformed XML raises
    xml.etree.ElementTree.ParseError -- a parse failure is a coverage
    failure to record, never 'no insider buying'."""
    root = ET.fromstring(xml_text)
    insider = None
    for node in root.iter():
        if _xml_local(node.tag) == "reportingOwner":
            insider = _xml_child_text(node, "rptOwnerName")
            break
    issuer = None
    for node in root.iter():
        if _xml_local(node.tag) == "issuer":
            issuer = _xml_child_text(node, "issuerName")
            break
    transactions: list[dict] = []
    for node in root.iter():
        local = _xml_local(node.tag)
        if local not in ("nonDerivativeTransaction", "derivativeTransaction"):
            continue
        code = _xml_child_text(node, "transactionCode")
        if not code:
            continue
        def _num(name: str) -> float | None:
            raw = _xml_child_text(node, name)
            try:
                return float(raw) if raw is not None else None
            except ValueError:
                return None
        shares = _num("transactionShares")
        transactions.append({
            "insider": insider,
            "issuer": issuer,
            "code": code.upper(),
            "shares": int(shares) if shares is not None and shares == int(shares) else shares,
            "price": _num("transactionPricePerShare"),
            "date": _xml_child_text(node, "transactionDate"),
            "acquired_disposed": _xml_child_text(node, "transactionAcquiredDisposedCode"),
            "derivative": local == "derivativeTransaction",
            "accession": accession,
        })
    return transactions
