from __future__ import annotations

"""Free institutional-holdings context based on official SEC Form 13F filings.

13F is a delayed, incomplete snapshot, not a live trade feed. This module only
uses public filings and returns ownership context separately from the stock score.

Daily Intelligence slice A correctness rules:
- 13F ``value`` units depend on the form version: filings on/after the amended
  Form 13F compliance date (2023-01-03) report whole USD; earlier filings
  report USD thousands. Unknown/contradictory units are quarantined, never
  guessed. Raw value + unit are preserved; ``value_usd`` is Decimal.
- Totals are reconciled over *all* rows (options/debt/ADR/...) before any
  filtering to common equity.
- Attribution requires a verified identifier mapping (CUSIP, or CIK with the
  same instrument/class, or ticker+venue+share-class) or an exact registered
  issuer-name match via the SEC ticker->CIK/title mapping. Fuzzy/substring
  name similarity is suggestion-only and never attributes (e.g. Apple Inc
  must never match Apple Hospitality REIT). Ambiguity suppresses attribution.
"""

import copy
import difflib
import logging
import re
import threading
import time
import xml.etree.ElementTree as ET
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from typing import Any, Iterable, Mapping

import httpx

log = logging.getLogger("stockscope.smart_money")

SEC_USER_AGENT = "StockScope research app (https://github.com/Ani2213-max/StockScope-2.0.0)"
SEC_HEADERS = {"User-Agent": SEC_USER_AGENT, "Accept": "application/json, text/xml, */*"}
MANAGERS = [
    {"name": "Berkshire Hathaway", "cik": "0001067983"},
    {"name": "Citadel Advisors", "cik": "0001423053"},
    {"name": "Bridgewater Associates", "cik": "0001350694"},
    {"name": "Pershing Square Capital Management", "cik": "0001336528"},
]
# Bump whenever cached payload semantics change (slice A: 13F units and
# verified attribution changed the meaning of cached values).
_CACHE_VERSION = "v2"
_CACHE_TTL = 4 * 60 * 60
_result_cache: dict[str, tuple[float, dict[str, Any]]] = {}
_manager_cache: dict[str, tuple[float, dict[str, Any]]] = {}
_ticker_map_cache: tuple[float, dict[str, dict[str, str]]] | None = None
_cache_lock = threading.Lock()
_last_sec_request = 0.0

# Curated verified ticker -> CUSIP mapping (extend only with verified CUSIPs;
# unmapped tickers fall back to the SEC ticker->registered-title exact-name
# path, never to fuzzy matching).
VERIFIED_CUSIP_BY_TICKER = {
    "AAPL": "037833100",   # Apple Inc common (13F fixture / SEC filing rows)
    "APLE": "03784Y200",   # Apple Hospitality REIT common — distinct from AAPL
}

MODERN_13F_CUTOFF = date(2023, 1, 3)


def _get(client: httpx.Client, url: str) -> httpx.Response:
    """Make polite, sequential SEC requests with an identifying User-Agent."""
    global _last_sec_request
    with _cache_lock:
        wait = 0.12 - (time.monotonic() - _last_sec_request)
        if wait > 0:
            time.sleep(wait)
        _last_sec_request = time.monotonic()
    response = client.get(url, headers=SEC_HEADERS)
    response.raise_for_status()
    return response


def _local_name(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def _child_text(node: ET.Element, name: str) -> str | None:
    for child in node.iter():
        if _local_name(child.tag) == name and child.text:
            return child.text.strip()
    return None


# --------------------------------------------------------------------------
# 13F value units: modern whole USD vs legacy thousands vs quarantine
# --------------------------------------------------------------------------

def _as_date(v: Any) -> date | None:
    if v is None:
        return None
    if isinstance(v, datetime):
        return v.date()
    if isinstance(v, date):
        return v
    try:
        return date.fromisoformat(str(v)[:10])
    except ValueError:
        return None


def classify_13f_unit(*, filed_date: Any = None, report_date: Any = None,
                      declared_unit: str | None = None) -> dict[str, Any]:
    """Return {unit, quarantined, reason}; unit is 'usd'|'usd_thousands'|None.

    A verified declared unit wins. Otherwise the *filing* date decides which
    form version was used (a Q4-2022 report filed in Feb 2023 is modern).
    A pre-cutoff report date alone is ambiguous (it may have been filed on
    the amended form), so it is quarantined rather than guessed.
    """
    if declared_unit:
        u = declared_unit.strip().lower().replace("-", "_").replace(" ", "_")
        if u in ("usd", "dollars", "whole_usd", "usd_whole"):
            return {"unit": "usd", "quarantined": False, "reason": "declared unit: whole USD"}
        if u in ("usd_thousands", "thousands", "usd_000s", "thousands_usd"):
            return {"unit": "usd_thousands", "quarantined": False,
                    "reason": "declared unit: USD thousands"}
        return {"unit": None, "quarantined": True,
                "reason": f"unrecognised declared unit {declared_unit!r}; quarantined"}
    filed, report = _as_date(filed_date), _as_date(report_date)
    if filed and report and report >= MODERN_13F_CUTOFF > filed:
        return {"unit": None, "quarantined": True,
                "reason": "report date after cutoff but filed before it; contradictory, quarantined"}
    if filed:
        modern = filed >= MODERN_13F_CUTOFF
        return {"unit": "usd" if modern else "usd_thousands", "quarantined": False,
                "reason": f"filed {filed} {'on/after' if modern else 'before'} "
                          f"{MODERN_13F_CUTOFF} amended-form cutoff"}
    if report:
        if report >= MODERN_13F_CUTOFF:
            return {"unit": "usd", "quarantined": False,
                    "reason": f"report date {report} on/after amended-form cutoff"}
        return {"unit": None, "quarantined": True,
                "reason": "only a pre-cutoff report date is known; filing form version "
                          "unknown (could be amended-form dollars), quarantined"}
    return {"unit": None, "quarantined": True,
            "reason": "no filed/report date and no declared unit; quarantined"}


def normalize_13f_value(raw: Any, *, filed_date: Any = None, report_date: Any = None,
                        declared_unit: str | None = None) -> dict[str, Any]:
    """Preserve raw + unit; value_usd is Decimal whole USD or None if quarantined."""
    cls = classify_13f_unit(filed_date=filed_date, report_date=report_date,
                            declared_unit=declared_unit)
    try:
        raw_dec = Decimal(str(raw))
    except (InvalidOperation, ValueError):
        return {"raw": raw, "unit": cls["unit"], "value_usd": None,
                "quarantined": True, "reason": f"non-numeric raw value {raw!r}; quarantined"}
    if raw_dec < 0:
        return {"raw": raw_dec, "unit": cls["unit"], "value_usd": None,
                "quarantined": True, "reason": "negative 13F value; quarantined"}
    if cls["quarantined"]:
        return {"raw": raw_dec, "unit": None, "value_usd": None,
                "quarantined": True, "reason": cls["reason"]}
    mult = Decimal(1) if cls["unit"] == "usd" else Decimal(1000)
    return {"raw": raw_dec, "unit": cls["unit"], "value_usd": raw_dec * mult,
            "quarantined": False, "reason": cls["reason"]}


def _is_common_row(row: Mapping[str, Any]) -> bool:
    it = str(row.get("instrument_type") or "common").lower()
    return it in ("common", "common_stock", "equity") and not row.get("put_call")


def reconcile_13f_holdings(rows: Iterable[Mapping[str, Any]], *,
                           filed_date: Any = None, report_date: Any = None,
                           declared_unit: str | None = None,
                           declared_total_raw: Any = None) -> dict[str, Any]:
    """Reconcile totals BEFORE any filtering (options/debt/etc. included).

    Each row carries ``raw_value`` (or ``value``) plus optional
    ``put_call``/``instrument_type``. Filtering to common equity happens only
    after the unfiltered total is reconciled against the filing's declared
    total, so a dropped row class can never silently change the denominator.
    Quarantined rows are excluded from totals and surfaced, never guessed.
    """
    norm = []
    for r in rows:
        raw = r.get("raw_value", r.get("value"))
        n = normalize_13f_value(raw, filed_date=filed_date, report_date=report_date,
                                declared_unit=declared_unit)
        norm.append({**dict(r), **n})
    quarantined = [r for r in norm if r["quarantined"]]
    usable = [r for r in norm if not r["quarantined"]]
    total_all = sum((r["value_usd"] for r in usable), Decimal(0))
    total_common = sum((r["value_usd"] for r in usable if _is_common_row(r)), Decimal(0))
    declared_usd = None
    reconciles = None
    if declared_total_raw is not None:
        d = normalize_13f_value(declared_total_raw, filed_date=filed_date,
                                report_date=report_date, declared_unit=declared_unit)
        declared_usd = d["value_usd"]
        reconciles = (declared_usd is not None and not quarantined
                      and declared_usd == total_all)
    return {"rows": norm, "total_all_usd": total_all,
            "total_common_equity_usd": total_common,
            "declared_total_usd": declared_usd, "reconciles": reconciles,
            "quarantined_count": len(quarantined),
            "quarantined_rows": quarantined,
            "unit": usable[0]["unit"] if usable else None}


def _instrument_type(title_of_class: str | None, put_call: str | None,
                     amount_type: str | None) -> str:
    pc = (put_call or "").strip().lower()
    if pc == "put":
        return "option_put"
    if pc == "call":
        return "option_call"
    if (amount_type or "").strip().upper() == "PRN":
        return "debt"  # principal amount => debt instrument
    title = (title_of_class or "").upper()
    if re.search(r"\b(ADR|ADS)\b", title):
        return "adr"
    if re.search(r"\bCDR\b", title):
        return "cdr"
    if re.search(r"\b(NOTE|NOTES|BOND|BONDS|DEB|DEBENTURE|DEBENTURES)\b", title):
        return "debt"
    if re.search(r"\b(PFD|PREFERRED|PREF)\b", title):
        return "preferred"
    if "WARRANT" in title or re.search(r"\bWTS?\b", title):
        return "warrant"
    if re.search(r"\b(COM|COMMON|ORD|ORDINARY|SHS|SHARES|CLASS|CL|STOCK)\b", title) or not title:
        return "common"
    return "other"


def _share_class(title_of_class: str | None) -> str | None:
    m = re.search(r"\b(?:CL|CLASS)\s+([A-Z])\b", (title_of_class or "").upper())
    return m.group(1) if m else None


class HoldingsDict(dict):
    """CUSIP-keyed common-equity holdings plus reconciliation metadata.

    Behaves as the plain dict existing callers expect; ``reconciliation``
    carries the pre-filter totals, unit and quarantined rows.
    """

    reconciliation: dict[str, Any] | None = None


def _json_safe(obj: Any) -> Any:
    if isinstance(obj, Decimal):
        return str(obj)
    if isinstance(obj, dict):
        return {k: _json_safe(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [_json_safe(v) for v in obj]
    return obj


def parse_info_table(xml_text: str, *, filed_date: Any = None,
                     report_date: Any = None, declared_unit: str | None = None,
                     declared_total_raw: Any = None) -> HoldingsDict:
    """Parse an SEC 13F information-table XML into CUSIP-keyed equity holdings.

    ``filed_date``/``report_date``/``declared_unit`` determine the value unit
    (see classify_13f_unit); the real filing path always passes them. A bare
    legacy call with no unit context at all preserves the historical
    USD-thousands reading but flags it ``unit_assumed`` in the reconciliation
    metadata — new callers must pass filing dates so unknown units quarantine
    instead of being assumed.
    """
    root = ET.fromstring(xml_text)
    raw_rows: list[dict[str, Any]] = []
    for node in root.iter():
        if _local_name(node.tag) != "infoTable":
            continue
        issuer = _child_text(node, "nameOfIssuer")
        cusip = _child_text(node, "cusip")
        value = _child_text(node, "value")
        shares = _child_text(node, "sshPrnamt")
        amount_type = _child_text(node, "sshPrnamtType")
        put_call = _child_text(node, "putCall")
        title = _child_text(node, "titleOfClass")
        if not issuer or not cusip or value is None:
            continue
        try:
            share_count = Decimal(str(shares)) if shares else Decimal(0)
        except InvalidOperation:
            share_count = Decimal(-1)
        raw_rows.append({
            "cusip": cusip.strip().upper(), "issuer": issuer,
            "issuer_name": issuer, "title_of_class": title,
            "share_class": _share_class(title),
            "put_call": put_call, "amount_type": amount_type,
            "instrument_type": _instrument_type(title, put_call, amount_type),
            "raw_value": value, "shares": share_count,
        })

    unit_assumed = filed_date is None and report_date is None and declared_unit is None
    if unit_assumed:
        log.warning("parse_info_table called without filing dates/unit; "
                    "assuming legacy USD thousands (flagged unit_assumed)")
        declared_unit = "usd_thousands"
    rec = reconcile_13f_holdings(raw_rows, filed_date=filed_date,
                                 report_date=report_date,
                                 declared_unit=declared_unit,
                                 declared_total_raw=declared_total_raw)
    rec["unit_assumed"] = unit_assumed

    holdings = HoldingsDict()
    for row in rec["rows"]:
        if not _is_common_row(row):
            continue  # reconciled above; only common equity is attributed
        if row["shares"] < 0:
            continue
        key = row["cusip"]
        agg = holdings.setdefault(key, {
            "cusip": key, "issuer": row["issuer"], "issuer_name": row["issuer"],
            "title_of_class": row["title_of_class"],
            "share_class": row["share_class"], "instrument_type": "common",
            "value_usd": Decimal(0), "raw_value": Decimal(0),
            "unit": row["unit"], "shares": Decimal(0),
            "quarantined": False,
        })
        agg["shares"] += row["shares"]
        if isinstance(row["raw"], Decimal):
            agg["raw_value"] += row["raw"]
        if row["quarantined"]:
            agg["quarantined"] = True
            agg["value_usd"] = None
            agg["unit"] = None
            agg["quarantine_reason"] = row["reason"]
        elif agg["value_usd"] is not None:
            agg["value_usd"] += row["value_usd"]
    for agg in holdings.values():
        if agg["shares"] == agg["shares"].to_integral_value():
            agg["shares"] = int(agg["shares"])
        if agg["raw_value"] == agg["raw_value"].to_integral_value():
            agg["raw_value"] = int(agg["raw_value"])
    holdings.reconciliation = rec
    return holdings


# --------------------------------------------------------------------------
# Issuer / security matching — verified identifiers or exact registered name
# --------------------------------------------------------------------------

def normalize_company_name(name: str | None) -> str:
    words = re.findall(r"[A-Z0-9]+", (name or "").upper())
    ignored = {"INC", "INCORPORATED", "CORP", "CORPORATION", "LTD", "LIMITED", "PLC",
               "COMPANY", "CO", "HOLDINGS", "HOLDING", "CLASS", "THE"}
    return " ".join(w for w in words if w not in ignored and not (len(w) == 1 and w.isalpha()))


def issuer_matches(company_name: str | None, issuer_name: str | None) -> bool:
    """Exact normalized-name equality ONLY.

    The old substring/overlap/fuzzy version attributed Apple Hospitality
    REIT holdings to Apple Inc ("APPLE" is a substring). Fuzzy similarity is
    now suggestion-only (see name_similarity / match_security).
    """
    company = normalize_company_name(company_name)
    issuer = normalize_company_name(issuer_name)
    return bool(company) and company == issuer


def name_similarity(a: str | None, b: str | None) -> float:
    na, nb = normalize_company_name(a), normalize_company_name(b)
    if not na or not nb:
        return 0.0
    return difflib.SequenceMatcher(None, na, nb).ratio()


def _norm_id(v: Any) -> str | None:
    s = re.sub(r"[^A-Z0-9]", "", str(v).upper()) if v not in (None, "") else ""
    return s or None


def _norm_cik(v: Any) -> str | None:
    s = _norm_id(v)
    return (s.lstrip("0") or None) if s else None


def _instrument(v: Any) -> str:
    s = str(v or "common").strip().lower().replace(" ", "_").replace("-", "_")
    aliases = {"common_stock": "common", "equity": "common", "put": "option_put",
               "call": "option_call", "bond": "debt", "note": "debt",
               "american_depositary_receipt": "adr",
               "canadian_depositary_receipt": "cdr"}
    return aliases.get(s, s)


def _issuer_name_of(row: Mapping[str, Any]) -> str | None:
    return row.get("issuer_name") or row.get("company_name") or row.get("issuer")


def match_security(target: Mapping[str, Any], candidate: Mapping[str, Any]) -> dict[str, Any]:
    """Attribution requires a verified identifier match. Names never attribute.

    Verified = same CUSIP, or same CIK with same instrument/class, or
    ticker+venue+share-class all present and equal. Conflicting identifiers,
    different instrument types (option/debt/ADR/CDR vs common) or different
    share classes are hard non-matches. Name similarity alone is a
    *suggestion* for a mapping table, with attribution suppressed.
    """
    t_it, c_it = _instrument(target.get("instrument_type")), _instrument(candidate.get("instrument_type"))
    sim = name_similarity(_issuer_name_of(target), _issuer_name_of(candidate))
    base = {"name_similarity": round(sim, 4), "attribution_allowed": False}
    if t_it != c_it:
        return {**base, "status": "no_match",
                "reason": f"instrument type differs ({t_it} vs {c_it}); kept distinct"}
    t_cls, c_cls = _norm_id(target.get("share_class")), _norm_id(candidate.get("share_class"))
    if t_cls and c_cls and t_cls != c_cls:
        return {**base, "status": "no_match",
                "reason": f"share class differs ({t_cls} vs {c_cls}); dual-class kept distinct"}
    t_cusip, c_cusip = _norm_id(target.get("cusip")), _norm_id(candidate.get("cusip"))
    t_cik, c_cik = _norm_cik(target.get("cik")), _norm_cik(candidate.get("cik"))
    if t_cusip and c_cusip and t_cusip != c_cusip:
        return {**base, "status": "no_match", "reason": "CUSIP conflict"}
    if t_cik and c_cik and t_cik != c_cik:
        return {**base, "status": "no_match", "reason": "CIK conflict (different issuer)"}
    if t_cusip and c_cusip and t_cusip == c_cusip:
        return {**base, "status": "verified_match", "attribution_allowed": True,
                "reason": "CUSIP match", "matched_on": "cusip"}
    if t_cik and c_cik and t_cik == c_cik:
        return {**base, "status": "verified_match", "attribution_allowed": True,
                "reason": "CIK match with same instrument/class", "matched_on": "cik"}
    t_tv = (_norm_id(target.get("ticker")), _norm_id(target.get("venue")))
    c_tv = (_norm_id(candidate.get("ticker")), _norm_id(candidate.get("venue")))
    if all(t_tv) and t_tv == c_tv and t_cls and t_cls == c_cls:
        return {**base, "status": "verified_match", "attribution_allowed": True,
                "reason": "ticker+venue+share-class match", "matched_on": "ticker_venue_class"}
    if all(t_tv) and t_tv == c_tv and not (t_cls or c_cls):
        return {**base, "status": "ambiguous",
                "reason": "ticker+venue match but share class unverified; attribution suppressed"}
    if sim >= 0.6:
        return {**base, "status": "suggestion_only",
                "reason": "name similarity only; fuzzy match is a suggestion, never attribution"}
    return {**base, "status": "no_match", "reason": "no verified identifier match"}


def resolve_attribution(target: Mapping[str, Any],
                        candidates: Iterable[Mapping[str, Any]]) -> dict[str, Any]:
    """Pick the single verified candidate; ambiguity suppresses attribution."""
    scored = [(c, match_security(target, c)) for c in candidates]
    verified = [(c, m) for c, m in scored if m["status"] == "verified_match"]
    keys = {(_norm_id(c.get("cusip")), _norm_id(c.get("ticker")),
             _norm_id(c.get("venue")), _norm_id(c.get("share_class")),
             _instrument(c.get("instrument_type"))) for c, _ in verified}
    if len(keys) > 1:
        return {"status": "ambiguous", "attribution_allowed": False, "match": None,
                "reason": f"{len(keys)} distinct verified candidates; attribution suppressed",
                "candidates": [m for _, m in scored]}
    if verified:
        c, m = verified[0]
        return {"status": "verified_match", "attribution_allowed": True,
                "match": c, "reason": m["reason"], "matched_on": m.get("matched_on"),
                "candidates": [x for _, x in scored]}
    suggestions = [m for _, m in scored if m["status"] in ("suggestion_only", "ambiguous")]
    return {"status": "ambiguous" if any(m["status"] == "ambiguous" for m in suggestions)
            else "suggestion_only" if suggestions else "no_match",
            "attribution_allowed": False, "match": None,
            "reason": "no verified identifier match; attribution suppressed",
            "candidates": [m for _, m in scored]}


def _decimal_or_none(v: Any) -> Decimal | None:
    if v is None:
        return None
    try:
        return Decimal(str(v))
    except (InvalidOperation, ValueError):
        return None


def compare_holding(current: dict[str, Any] | None, previous: dict[str, Any] | None) -> dict[str, Any]:
    cur_shares = _decimal_or_none((current or {}).get("shares")) or Decimal(0)
    prev_shares = _decimal_or_none((previous or {}).get("shares")) or Decimal(0)
    if current and not previous:
        action = "New (in latest report)"
    elif previous and not current:
        action = "Exited (not in latest report)"
    elif current and previous:
        delta = cur_shares - prev_shares
        threshold = max(Decimal(1), prev_shares * Decimal("0.001"))
        if delta > threshold:
            action = "Added"
        elif delta < -threshold:
            action = "Reduced"
        else:
            action = "Held"
    else:
        action = "No reported position"
    cur_val = _decimal_or_none((current or {}).get("value_usd")) if current else None
    prev_val = _decimal_or_none((previous or {}).get("value_usd")) if previous else None
    return {
        "action": action,
        "current_shares": round(float(cur_shares), 2) if current else None,
        "previous_shares": round(float(prev_shares), 2) if previous else None,
        "current_value_usd": round(float(cur_val), 2) if cur_val is not None else None,
        "previous_value_usd": round(float(prev_val), 2) if prev_val is not None else None,
        # Exact Decimal values at the JSON boundary (str, never float-rounded).
        "current_value_usd_exact": str(cur_val) if cur_val is not None else None,
        "previous_value_usd_exact": str(prev_val) if prev_val is not None else None,
    }


def _filing_rows(client: httpx.Client, cik: str) -> list[dict[str, str]]:
    data = _get(client, f"https://data.sec.gov/submissions/CIK{cik}.json").json()
    recent = data.get("filings", {}).get("recent", {})
    columns = ("form", "reportDate", "accessionNumber", "filingDate")
    rows = []
    for values in zip(*(recent.get(key, []) for key in columns)):
        form, report_date, accession, filed_date = values
        if form in ("13F-HR", "13F-HR/A") and report_date and accession and filed_date:
            rows.append({"form": form, "report_date": report_date, "accession": accession,
                         "filed_date": filed_date})
    # Keep the latest accepted filing (including an amendment) for each report quarter.
    latest_by_period: dict[str, dict[str, str]] = {}
    for row in rows:
        old = latest_by_period.get(row["report_date"])
        if old is None or row["filed_date"] > old["filed_date"]:
            latest_by_period[row["report_date"]] = row
    return sorted(latest_by_period.values(), key=lambda x: x["report_date"], reverse=True)[:2]


def _declared_total_raw(client: httpx.Client, cik: str, accession_compact: str,
                        items: list[dict[str, Any]]) -> str | None:
    """Best-effort filing-summary total (tableValueTotal) for reconciliation."""
    name = next((x.get("name", "") for x in items
                 if "primary_doc" in x.get("name", "").lower()
                 and x.get("name", "").lower().endswith(".xml")), None)
    if not name:
        return None
    try:
        xml_text = _get(client, f"https://www.sec.gov/Archives/edgar/data/"
                                f"{int(cik)}/{accession_compact}/{name}").text
        root = ET.fromstring(xml_text)
        for node in root.iter():
            if _local_name(node.tag) == "tableValueTotal" and node.text:
                return node.text.strip()
    except Exception as exc:  # reconciliation is best-effort, never fatal
        log.warning("13F declared-total lookup failed: %s", exc)
    return None


def _load_filing_holdings(client: httpx.Client, cik: str, filing: dict[str, str]) -> tuple[HoldingsDict, str]:
    accession_compact = filing["accession"].replace("-", "")
    index_url = f"https://www.sec.gov/Archives/edgar/data/{int(cik)}/{accession_compact}/index.json"
    index = _get(client, index_url).json()
    items = index.get("directory", {}).get("item", [])
    candidates = [x.get("name", "") for x in items if x.get("name", "").lower().endswith(".xml")
                  and "primary_doc" not in x.get("name", "").lower()]
    preferred = next((n for n in candidates if "infotable" in n.lower() or "information" in n.lower()), None)
    filename = preferred or (candidates[0] if candidates else None)
    if not filename:
        raise ValueError("No 13F information-table XML was found in the filing.")
    url = f"https://www.sec.gov/Archives/edgar/data/{int(cik)}/{accession_compact}/{filename}"
    xml_text = _get(client, url).text
    declared_total = _declared_total_raw(client, cik, accession_compact, items)
    holdings = parse_info_table(xml_text, filed_date=filing.get("filed_date"),
                                report_date=filing.get("report_date"),
                                declared_total_raw=declared_total)
    return holdings, url


def _reconciliation_summary(holdings: HoldingsDict) -> dict[str, Any] | None:
    rec = getattr(holdings, "reconciliation", None)
    if not rec:
        return None
    return _json_safe({k: rec.get(k) for k in (
        "unit", "unit_assumed", "total_all_usd", "total_common_equity_usd",
        "declared_total_usd", "reconciles", "quarantined_count")})


def _manager_snapshot(manager: dict[str, str]) -> dict[str, Any]:
    cik = manager["cik"]
    cache_key = f"{_CACHE_VERSION}:manager:{cik}"
    now = time.monotonic()
    with _cache_lock:
        cached = _manager_cache.get(cache_key)
        if cached and now - cached[0] < _CACHE_TTL:
            return cached[1]
    with httpx.Client(timeout=22.0, follow_redirects=True) as client:
        filings = _filing_rows(client, cik)
        if not filings:
            raise ValueError("No recent 13F filings found.")
        current, current_url = _load_filing_holdings(client, cik, filings[0])
        previous = HoldingsDict()
        previous_url = ""
        if len(filings) > 1:
            previous, previous_url = _load_filing_holdings(client, cik, filings[1])
    snapshot = {
        "manager": manager["name"], "cik": cik,
        "report_date": filings[0]["report_date"], "filed_date": filings[0]["filed_date"],
        "previous_report_date": filings[1]["report_date"] if len(filings) > 1 else None,
        "current": current, "previous": previous,
        "current_reconciliation": _reconciliation_summary(current),
        "previous_reconciliation": _reconciliation_summary(previous),
        "filing_url": current_url, "previous_filing_url": previous_url,
        "cache_version": _CACHE_VERSION,
    }
    with _cache_lock:
        _manager_cache[cache_key] = (time.monotonic(), snapshot)
    return snapshot


def _sec_ticker_map() -> dict[str, dict[str, str]]:
    """SEC ticker -> {cik, title} verified mapping (cached 24h, best-effort)."""
    global _ticker_map_cache
    now = time.monotonic()
    with _cache_lock:
        if _ticker_map_cache and now - _ticker_map_cache[0] < 24 * 60 * 60:
            return _ticker_map_cache[1]
    mapping: dict[str, dict[str, str]] = {}
    try:
        with httpx.Client(timeout=15.0, follow_redirects=True) as client:
            data = _get(client, "https://www.sec.gov/files/company_tickers.json").json()
        for row in (data.values() if isinstance(data, dict) else []):
            ticker = str(row.get("ticker") or "").upper()
            if ticker:
                mapping[ticker] = {"cik": str(row.get("cik_str") or ""),
                                   "title": str(row.get("title") or "")}
    except Exception as exc:
        log.warning("SEC ticker map lookup failed: %s", exc)
    with _cache_lock:
        _ticker_map_cache = (time.monotonic(), mapping)
    return mapping


def _attribute(target: dict[str, Any], registered_name: str | None,
               holdings: Mapping[str, dict[str, Any]]) -> dict[str, Any]:
    """Resolve one manager's holding for the target, or suppress attribution.

    Verified identifiers (CUSIP/CIK/ticker+venue+class) win via
    resolve_attribution. Otherwise only an exact registered-name match
    attributes; multiple distinct CUSIPs under that exact name (share
    classes) are ambiguous and suppressed. Fuzzy names are suggestions.
    Quarantined rows never attribute.
    """
    candidates = [v for v in holdings.values() if not v.get("quarantined")]
    suggestions = []
    for v in candidates:
        sim = name_similarity(registered_name, v.get("issuer"))
        if sim >= 0.6 and not issuer_matches(registered_name, v.get("issuer")):
            suggestions.append({"issuer": v.get("issuer"), "cusip": v.get("cusip"),
                                "name_similarity": round(sim, 4),
                                "attribution_allowed": False,
                                "note": "fuzzy name suggestion only; not attributed"})
    if target.get("cusip") or target.get("cik") or (target.get("ticker") and target.get("venue")):
        # 13F rows carry no CIK/ticker/venue, so a CIK-only target cannot
        # verify against a row; CUSIP is the operative verified identifier.
        resolved = resolve_attribution(target, candidates)
        if resolved["attribution_allowed"]:
            return {"status": "verified_match", "match": resolved["match"],
                    "matched_on": resolved.get("matched_on"),
                    "reason": resolved["reason"], "suggestions": suggestions}
        if target.get("cusip"):
            # A verified CUSIP mapping is authoritative: no name fallback.
            return {"status": resolved["status"], "match": None,
                    "reason": resolved["reason"], "suggestions": suggestions}
    if not registered_name:
        return {"status": "unmapped", "match": None,
                "reason": "no verified identifier mapping and no registered name; "
                          "attribution suppressed", "suggestions": suggestions}
    exact = [v for v in candidates if issuer_matches(registered_name, v.get("issuer"))]
    distinct = {v.get("cusip") for v in exact}
    if len(distinct) > 1:
        return {"status": "ambiguous", "match": None,
                "reason": f"{len(distinct)} distinct CUSIPs share the exact issuer "
                          "name (share classes); attribution suppressed",
                "suggestions": suggestions}
    if exact:
        return {"status": "exact_name_match", "match": exact[0],
                "matched_on": "exact_registered_name",
                "reason": "exact normalized registered issuer-name match",
                "suggestions": suggestions}
    return {"status": "suggestion_only" if suggestions else "no_match",
            "match": None,
            "reason": "no exact registered-name match; attribution suppressed",
            "suggestions": suggestions}


def get_smart_money(symbol: str, market: str, company_name: str | None, *,
                    cusip: str | None = None, cik: str | None = None,
                    venue: str | None = None,
                    share_class: str | None = None) -> dict[str, Any]:
    """Return delayed 13F ownership context for one issuer; never a live-trade signal."""
    clean_symbol = (symbol or "").upper().strip()
    cache_key = (f"{_CACHE_VERSION}:{market.upper()}:{clean_symbol}:"
                 f"{normalize_company_name(company_name)}:{_norm_id(cusip) or ''}")
    now = time.monotonic()
    with _cache_lock:
        cached = _result_cache.get(cache_key)
        if cached and now - cached[0] < 1800:
            return copy.deepcopy(cached[1])

    if market.upper() != "US":
        return {
            "available": False, "status": "limited_coverage", "symbol": clean_symbol,
            "score": None, "market": market.upper(), "activity": [],
            "note": "The current institutional-holdings feed covers selected US 13F filers and reportable US-listed securities. Canadian listings are not reliably covered.",
            "source": "SEC EDGAR Form 13F", "cache_version": _CACHE_VERSION,
        }

    # Verified mapping: explicit/curated CUSIP first, then SEC ticker->title.
    mapped_cusip = _norm_id(cusip) or VERIFIED_CUSIP_BY_TICKER.get(clean_symbol)
    sec_entry = _sec_ticker_map().get(clean_symbol) or {}
    registered_name = sec_entry.get("title") or company_name
    target = {"ticker": clean_symbol, "venue": venue, "share_class": share_class,
              "cusip": mapped_cusip, "cik": cik or sec_entry.get("cik") or None,
              "issuer_name": registered_name, "instrument_type": "common"}
    mapping = {"symbol": clean_symbol, "cusip": mapped_cusip,
               "cik": target["cik"], "registered_name": registered_name,
               "source": ("curated CUSIP" if mapped_cusip and not cusip else
                          "caller-supplied CUSIP" if cusip else
                          "SEC company_tickers exact title" if sec_entry else
                          "provider company name (exact match only)")}

    activities: list[dict[str, Any]] = []
    errors: list[str] = []
    report_dates: list[str] = []
    attribution_statuses: list[str] = []
    suggested: dict[str, dict[str, Any]] = {}
    for manager in MANAGERS:
        try:
            snapshot = _manager_snapshot(manager)
            cur = _attribute(target, registered_name, snapshot["current"])
            prev = _attribute(target, registered_name, snapshot["previous"])
            for s in cur["suggestions"] + prev["suggestions"]:
                suggested[str(s.get("cusip"))] = s
            if "ambiguous" in (cur["status"], prev["status"]):
                attribution_statuses.append("ambiguous")
                continue  # ambiguity suppresses attribution for this manager
            current, previous = cur["match"], prev["match"]
            attribution_statuses.append(cur["status"] if current else prev["status"])
            if current or previous:
                change = compare_holding(current, previous)
                chosen = current or previous or {}
                activities.append({
                    "manager": manager["name"], "issuer": chosen.get("issuer"),
                    "cusip": chosen.get("cusip"),
                    "attribution": cur["status"] if current else prev["status"],
                    "matched_on": cur.get("matched_on") or prev.get("matched_on"),
                    "raw_value": (str(chosen["raw_value"])
                                  if chosen.get("raw_value") is not None else None),
                    "value_unit": chosen.get("unit"),
                    **change, "report_date": snapshot["report_date"],
                    "previous_report_date": snapshot["previous_report_date"],
                    "filed_date": snapshot["filed_date"], "filing_url": snapshot["filing_url"],
                    "reconciliation": snapshot.get("current_reconciliation"),
                })
                report_dates.append(snapshot["report_date"])
        except Exception as exc:
            log.warning("13F lookup failed for %s: %s", manager["name"], exc)
            errors.append(manager["name"])

    if not activities:
        if errors and len(errors) == len(MANAGERS):
            status = "temporarily_unavailable"
        elif "ambiguous" in attribution_statuses:
            status = "ambiguous_attribution_suppressed"
        elif not registered_name and not mapped_cusip:
            status = "unmapped"
        else:
            status = "no_matching_reported_position"
        result = {
            "available": False, "status": status,
            "symbol": clean_symbol, "company_name": company_name, "market": "US",
            "score": None, "activity": [], "mapping": mapping,
            "suggested_mappings": sorted(suggested.values(),
                                         key=lambda s: -s["name_similarity"])[:5],
            "note": ("Ambiguous issuer mapping — attribution suppressed rather than guessed."
                     if status == "ambiguous_attribution_suppressed" else
                     "No verified identifier mapping for this issuer — attribution suppressed."
                     if status == "unmapped" else
                     "No matching position was found among the selected managers' latest two reports. This does not mean other funds do not own the stock."
                     if status == "no_matching_reported_position" else
                     "Institutional filings could not be retrieved from the SEC right now."),
            "source": "SEC EDGAR Form 13F", "errors": errors,
            "cache_version": _CACHE_VERSION,
        }
    else:
        new_count = sum(x["action"].startswith("New") for x in activities)
        added_count = sum(x["action"] == "Added" for x in activities)
        reduced_count = sum(x["action"] == "Reduced" for x in activities)
        exited_count = sum(x["action"].startswith("Exited") for x in activities)
        held_count = sum(x["action"] == "Held" for x in activities)
        # Neutral at 50; small bounded adjustment so stale institutional disclosures
        # cannot overwhelm price, fundamentals, risk or current news.
        score = max(0.0, min(100.0, 50.0 + 9 * new_count + 5 * added_count
                             - 5 * reduced_count - 8 * exited_count))
        result = {
            "available": True, "status": "reported_activity", "symbol": clean_symbol,
            "company_name": company_name, "market": "US", "score": round(score, 1),
            "manager_count": len(activities), "new_count": new_count, "added_count": added_count,
            "reduced_count": reduced_count, "exited_count": exited_count, "held_count": held_count,
            "report_date": max(report_dates) if report_dates else None,
            "activity": sorted(activities, key=lambda x: x["filed_date"], reverse=True),
            "mapping": mapping,
            "suggested_mappings": sorted(suggested.values(),
                                         key=lambda s: -s["name_similarity"])[:5],
            "note": "A delayed quarterly snapshot, not a live trade. Position changes compare reported shares across two quarters; no match is not proof of no ownership.",
            "source": "SEC EDGAR Form 13F",
            "source_url": "https://www.sec.gov/edgar/search/",
            "cache_version": _CACHE_VERSION,
        }
    with _cache_lock:
        _result_cache[cache_key] = (time.monotonic(), copy.deepcopy(result))
    return result
