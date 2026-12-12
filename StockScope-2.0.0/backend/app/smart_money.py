from __future__ import annotations

"""Free institutional-holdings overlay based on official SEC Form 13F filings.

13F is a delayed, incomplete snapshot, not a live trade feed. This module only
uses public filings and keeps the overlay deliberately small in the stock score.
"""

import difflib
import logging
import re
import threading
import time
import xml.etree.ElementTree as ET
from typing import Any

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
_CACHE_TTL = 4 * 60 * 60
_result_cache: dict[str, tuple[float, dict[str, Any]]] = {}
_manager_cache: dict[str, tuple[float, dict[str, Any]]] = {}
_cache_lock = threading.Lock()
_last_sec_request = 0.0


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


def parse_info_table(xml_text: str) -> dict[str, dict[str, Any]]:
    """Parse an SEC 13F information-table XML into CUSIP-keyed equity holdings."""
    root = ET.fromstring(xml_text)
    holdings: dict[str, dict[str, Any]] = {}
    for node in root.iter():
        if _local_name(node.tag) != "infoTable":
            continue
        issuer = _child_text(node, "nameOfIssuer")
        cusip = _child_text(node, "cusip")
        value = _child_text(node, "value")
        shares = _child_text(node, "sshPrnamt")
        put_call = _child_text(node, "putCall")
        if not issuer or not cusip or not value or put_call:
            continue
        try:
            value_usd = float(value) * 1000.0  # Form 13F value is reported in USD thousands.
            share_count = float(shares) if shares else 0.0
        except (TypeError, ValueError):
            continue
        if value_usd < 0 or share_count < 0:
            continue
        key = cusip.strip().upper()
        row = holdings.setdefault(key, {"cusip": key, "issuer": issuer, "value_usd": 0.0, "shares": 0.0})
        row["value_usd"] += value_usd
        row["shares"] += share_count
    return holdings


def normalize_company_name(name: str | None) -> str:
    words = re.findall(r"[A-Z0-9]+", (name or "").upper())
    ignored = {"INC", "INCORPORATED", "CORP", "CORPORATION", "LTD", "LIMITED", "PLC",
               "COMPANY", "CO", "HOLDINGS", "HOLDING", "CLASS", "THE"}
    return " ".join(w for w in words if w not in ignored and not (len(w) == 1 and w.isalpha()))


def issuer_matches(company_name: str | None, issuer_name: str | None) -> bool:
    company = normalize_company_name(company_name)
    issuer = normalize_company_name(issuer_name)
    if not company or not issuer:
        return False
    if company == issuer or company in issuer or issuer in company:
        return True
    a, b = set(company.split()), set(issuer.split())
    overlap = len(a & b) / max(1, min(len(a), len(b)))
    ratio = difflib.SequenceMatcher(None, company, issuer).ratio()
    return overlap >= 0.8 or ratio >= 0.88


def compare_holding(current: dict[str, Any] | None, previous: dict[str, Any] | None) -> dict[str, Any]:
    if current and not previous:
        action = "New (in latest report)"
    elif previous and not current:
        action = "Exited (not in latest report)"
    elif current and previous:
        delta = float(current.get("shares") or 0) - float(previous.get("shares") or 0)
        if delta > max(1.0, float(previous.get("shares") or 0) * 0.001):
            action = "Added"
        elif delta < -max(1.0, float(previous.get("shares") or 0) * 0.001):
            action = "Reduced"
        else:
            action = "Held"
    else:
        action = "No reported position"
    return {
        "action": action,
        "current_shares": round(float((current or {}).get("shares") or 0), 2) if current else None,
        "previous_shares": round(float((previous or {}).get("shares") or 0), 2) if previous else None,
        "current_value_usd": round(float((current or {}).get("value_usd") or 0), 2) if current else None,
        "previous_value_usd": round(float((previous or {}).get("value_usd") or 0), 2) if previous else None,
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


def _load_filing_holdings(client: httpx.Client, cik: str, filing: dict[str, str]) -> tuple[dict[str, dict[str, Any]], str]:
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
    return parse_info_table(xml_text), f"https://www.sec.gov/Archives/edgar/data/{int(cik)}/{accession_compact}/{filename}"


def _manager_snapshot(manager: dict[str, str]) -> dict[str, Any]:
    cik = manager["cik"]
    now = time.monotonic()
    with _cache_lock:
        cached = _manager_cache.get(cik)
        if cached and now - cached[0] < _CACHE_TTL:
            return cached[1]
    with httpx.Client(timeout=22.0, follow_redirects=True) as client:
        filings = _filing_rows(client, cik)
        if not filings:
            raise ValueError("No recent 13F filings found.")
        current, current_url = _load_filing_holdings(client, cik, filings[0])
        previous: dict[str, dict[str, Any]] = {}
        previous_url = ""
        if len(filings) > 1:
            previous, previous_url = _load_filing_holdings(client, cik, filings[1])
    snapshot = {
        "manager": manager["name"], "cik": cik,
        "report_date": filings[0]["report_date"], "filed_date": filings[0]["filed_date"],
        "previous_report_date": filings[1]["report_date"] if len(filings) > 1 else None,
        "current": current, "previous": previous,
        "filing_url": current_url, "previous_filing_url": previous_url,
    }
    with _cache_lock:
        _manager_cache[cik] = (time.monotonic(), snapshot)
    return snapshot


def get_smart_money(symbol: str, market: str, company_name: str | None) -> dict[str, Any]:
    """Return delayed 13F activity for one issuer, with a deliberately small score overlay."""
    clean_symbol = (symbol or "").upper().strip()
    cache_key = f"{market.upper()}:{clean_symbol}:{normalize_company_name(company_name)}"
    now = time.monotonic()
    with _cache_lock:
        cached = _result_cache.get(cache_key)
        if cached and now - cached[0] < 1800:
            return cached[1]

    if market.upper() != "US":
        return {
            "available": False, "status": "limited_coverage", "symbol": clean_symbol,
            "score": None, "market": market.upper(), "activity": [],
            "note": "The current institutional-holdings feed covers selected US 13F filers and reportable US-listed securities. Canadian listings are not reliably covered.",
            "source": "SEC EDGAR Form 13F",
        }

    activities: list[dict[str, Any]] = []
    errors: list[str] = []
    report_dates: list[str] = []
    for manager in MANAGERS:
        try:
            snapshot = _manager_snapshot(manager)
            current_matches = [v for v in snapshot["current"].values()
                               if issuer_matches(company_name, v.get("issuer"))]
            previous_matches = [v for v in snapshot["previous"].values()
                                if issuer_matches(company_name, v.get("issuer"))]
            current = max(current_matches, key=lambda x: x["value_usd"]) if current_matches else None
            previous = max(previous_matches, key=lambda x: x["value_usd"]) if previous_matches else None
            if current or previous:
                change = compare_holding(current, previous)
                activities.append({
                    "manager": manager["name"], "issuer": (current or previous or {}).get("issuer"),
                    **change, "report_date": snapshot["report_date"],
                    "previous_report_date": snapshot["previous_report_date"],
                    "filed_date": snapshot["filed_date"], "filing_url": snapshot["filing_url"],
                })
                report_dates.append(snapshot["report_date"])
        except Exception as exc:
            log.warning("13F lookup failed for %s: %s", manager["name"], exc)
            errors.append(manager["name"])

    if not activities:
        result = {
            "available": False, "status": "no_matching_reported_position" if not errors else "temporarily_unavailable",
            "symbol": clean_symbol, "company_name": company_name, "market": "US",
            "score": None, "activity": [],
            "note": ("No matching position was found among the selected managers' latest two reports. This does not mean other funds do not own the stock."
                     if not errors else "Institutional filings could not be retrieved from the SEC right now."),
            "source": "SEC EDGAR Form 13F", "errors": errors,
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
            "note": "A delayed quarterly snapshot, not a live trade. Position changes compare reported shares across two quarters; no match is not proof of no ownership.",
            "source": "SEC EDGAR Form 13F",
            "source_url": "https://www.sec.gov/edgar/search/",
        }
    with _cache_lock:
        _result_cache[cache_key] = (time.monotonic(), result)
    return result
