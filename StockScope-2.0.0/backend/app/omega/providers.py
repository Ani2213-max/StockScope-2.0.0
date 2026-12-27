"""OMEGA provider layer: multiple free, no-key providers with failover.

Providers (all direct, NO CORS proxies -- enforced by assert_no_proxy):
  Yahoo chart/quote, Stooq CSV, SEC EDGAR (submissions / companyfacts /
  Form 4 / 13F index / 13D-G / 8-K), StockTwits public stream,
  Frankfurter FX (ECB reference), US Treasury FiscalData rates,
  FRED keyless CSV (fredgraph).
Accurately-unavailable sources (SEDAR+, Reddit, X, options chains) are
registered with reasons instead of being faked; see UNAVAILABLE_SOURCES
and docs/omega-providers.md for live-probe evidence.

Transport is injectable for tests: callable(url, headers, params, timeout)
-> RawResponse. Default transport is stdlib urllib (no extra dependency).
"""
from __future__ import annotations

import csv
import gzip
import io
import time as _time
import json
import os
import re
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from datetime import datetime, date, timezone, timedelta
from typing import Any, Callable

from .core import (Bar, DataState, Envelope, ProviderError, assert_no_proxy,
                   bar_staleness, currency_of, market_of, unavailable,
                   validate_ticker)
from .resilience import (CircuitBreaker, HealthRegistry, InFlightDedupe,
                         ResilientCaller, TTLCache, TokenBucket)

UTC = timezone.utc
DEFAULT_UA = "StockScope-Omega research (https://github.com/Ani2213-max/StockScope-2.0.0)"
# SEC fair-access: declare app + contact. Override via env with a real contact.
SEC_UA = os.getenv("OMEGA_SEC_USER_AGENT",
                   "StockScope-Omega research app (https://github.com/Ani2213-max/StockScope-2.0.0)")


@dataclass
class RawResponse:
    status: int
    headers: dict[str, str]
    text: str


Transport = Callable[[str, dict[str, str], dict[str, Any] | None, float], RawResponse]


def urllib_transport(url: str, headers: dict[str, str],
                     params: dict[str, Any] | None, timeout: float) -> RawResponse:
    assert_no_proxy(url)
    if params:
        url = url + "?" + urllib.parse.urlencode(params)
    req = urllib.request.Request(url, headers=headers, method="GET")
    def _decode(body: bytes, hdrs: dict[str, str]) -> str:
        if (hdrs.get("Content-Encoding") == "gzip" or body[:2] == b"\x1f\x8b"):
            try:
                body = gzip.decompress(body)
            except OSError:
                pass
        return body.decode("utf-8", "replace")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:  # noqa: S310 - fixed https hosts
            hdrs = dict(resp.headers)
            return RawResponse(resp.status, hdrs, _decode(resp.read(), hdrs))
    except urllib.error.HTTPError as e:
        hdrs = dict(e.headers or {})
        return RawResponse(e.code, hdrs, _decode(e.read(), hdrs) if e.fp else "")
    except (urllib.error.URLError, TimeoutError, OSError) as e:
        raise ProviderError("transport", "network", str(e), retryable=True) from e


def _raise_for_status(provider: str, resp: RawResponse) -> None:
    if 200 <= resp.status < 300:
        return
    retry_after = None
    ra = resp.headers.get("Retry-After") or resp.headers.get("retry-after")
    if ra:
        try:
            retry_after = float(ra)
        except ValueError:
            retry_after = None
    kind = {403: "http_403", 404: "not_found", 429: "http_429"}.get(
        resp.status, "http_5xx" if resp.status >= 500 else f"http_{resp.status}")
    raise ProviderError(provider, kind, f"HTTP {resp.status}: {resp.text[:200]}",
                        status=resp.status,
                        retryable=resp.status in (429, 500, 502, 503, 504),
                        retry_after_s=retry_after)


def _get_json(provider: str, transport: Transport, url: str,
              headers: dict[str, str], params: dict[str, Any] | None = None,
              timeout: float = 12.0) -> Any:
    assert_no_proxy(url)
    try:
        resp = transport(url, headers, params, timeout)
    except ProviderError as e:
        e.provider = provider
        raise
    _raise_for_status(provider, resp)
    try:
        return json.loads(resp.text)
    except ValueError as e:
        raise ProviderError(provider, "parse", f"invalid JSON from {url}", retryable=False) from e


def _get_text(provider: str, transport: Transport, url: str,
              headers: dict[str, str], params: dict[str, Any] | None = None,
              timeout: float = 12.0) -> str:
    assert_no_proxy(url)
    try:
        resp = transport(url, headers, params, timeout)
    except ProviderError as e:
        e.provider = provider
        raise
    _raise_for_status(provider, resp)
    return resp.text


# --------------------------------------------------------------- Yahoo
def parse_yahoo_chart(payload: Any, ticker: str) -> tuple[list[Bar], dict[str, Any]]:
    chart = (payload or {}).get("chart") or {}
    if chart.get("error"):
        raise ProviderError("yahoo", "not_found",
                            str(chart["error"].get("description") or chart["error"]))
    result = (chart.get("result") or [None])[0]
    if not result or not result.get("timestamp"):
        raise ProviderError("yahoo", "not_found", f"no chart data for {ticker}")
    meta = result.get("meta") or {}
    quote = ((result.get("indicators") or {}).get("quote") or [{}])[0]
    adj = ((result.get("indicators") or {}).get("adjclose") or [{}])[0].get("adjclose") or []
    bars: list[Bar] = []
    for i, ts in enumerate(result["timestamp"]):
        def at(key: str) -> float | None:
            seq = quote.get(key) or []
            v = seq[i] if i < len(seq) else None
            return float(v) if v is not None else None
        close = at("close")
        if close is None:
            continue
        d = datetime.fromtimestamp(ts, UTC).date().isoformat()
        bars.append(Bar(date=d, open=at("open") or close, high=at("high") or close,
                        low=at("low") or close, close=close,
                        volume=at("volume") or 0.0,
                        adj_close=float(adj[i]) if i < len(adj) and adj[i] is not None else None))
    if not bars:
        raise ProviderError("yahoo", "parse", f"empty bars for {ticker}")
    bars.sort(key=lambda b: b.date)
    # de-dupe same session (Yahoo occasionally repeats the live bar)
    deduped: list[Bar] = []
    for b in bars:
        if deduped and deduped[-1].date == b.date:
            deduped[-1] = b
        else:
            deduped.append(b)
    return deduped, meta


class YahooProvider:
    name = "yahoo"
    def __init__(self, transport: Transport = urllib_transport, timeout: float = 12.0):
        self.transport, self.timeout = transport, timeout
        self.headers = {"User-Agent": "Mozilla/5.0 (compatible; StockScope-Omega/1.0)",
                        "Accept": "application/json"}

    def bars(self, ticker: str, rng: str = "2y") -> tuple[list[Bar], dict[str, Any]]:
        t = validate_ticker(ticker)
        if rng not in {"5d", "1mo", "3mo", "6mo", "1y", "2y", "5y", "10y", "max"}:
            raise ValueError(f"unsupported range {rng}")
        payload = _get_json(self.name, self.transport,
                            f"https://query1.finance.yahoo.com/v8/finance/chart/{urllib.parse.quote(t)}",
                            self.headers,
                            {"range": rng, "interval": "1d", "events": "div,splits"},
                            self.timeout)
        return parse_yahoo_chart(payload, t)

    def quote(self, ticker: str) -> dict[str, Any]:
        bars, meta = self.bars(ticker, "5d")
        price = meta.get("regularMarketPrice") or bars[-1].close
        prev = meta.get("chartPreviousClose") or (bars[-2].close if len(bars) > 1 else price)
        ts = meta.get("regularMarketTime")
        return {"ticker": validate_ticker(ticker), "price": float(price),
                "previous_close": float(prev) if prev else None,
                "change_pct": ((float(price) / float(prev) - 1) * 100) if prev else None,
                "currency": meta.get("currency") or currency_of(ticker),
                "exchange": meta.get("exchangeName"),
                "as_of": datetime.fromtimestamp(ts, UTC).isoformat() if ts else bars[-1].date,
                "last_bar_date": bars[-1].date, "provider": self.name}


# --------------------------------------------------------------- Stooq
def stooq_symbol(ticker: str) -> str:
    t = validate_ticker(ticker).lower()
    if t.endswith(".to"):
        return t  # shop.to
    if "." in t:
        return t.replace(".", "-") + ".us" if len(t.split(".")[-1]) == 1 else t
    return t + ".us"


def parse_stooq_csv(text: str, ticker: str) -> list[Bar]:
    if text and ("requires JavaScript" in text[:500] or "<html" in text[:100].lower()):
        # Observed live 2026-12-27 from this network: JS browser-verification
        # page instead of CSV. Honest state: blocked here, not "no data".
        raise ProviderError("stooq", "http_403",
                            "Stooq returned a JS bot-check page, not CSV", status=403)
    if not text or "No data" in text[:100]:
        raise ProviderError("stooq", "not_found", f"no Stooq data for {ticker}")
    bars = []
    for row in csv.DictReader(io.StringIO(text)):
        try:
            bars.append(Bar(date=row["Date"], open=float(row["Open"]), high=float(row["High"]),
                            low=float(row["Low"]), close=float(row["Close"]),
                            volume=float(row.get("Volume") or 0)))
        except (KeyError, TypeError, ValueError):
            continue
    if not bars:
        raise ProviderError("stooq", "parse", f"unparseable Stooq CSV for {ticker}")
    bars.sort(key=lambda b: b.date)
    return bars


class StooqProvider:
    name = "stooq"
    def __init__(self, transport: Transport = urllib_transport, timeout: float = 12.0):
        self.transport, self.timeout = transport, timeout
        self.headers = {"User-Agent": DEFAULT_UA, "Accept": "text/csv"}

    def bars(self, ticker: str, rng: str = "2y") -> tuple[list[Bar], dict[str, Any]]:
        t = validate_ticker(ticker)
        text = _get_text(self.name, self.transport, "https://stooq.com/q/d/l/",
                         self.headers, {"s": stooq_symbol(t), "i": "d"}, self.timeout)
        bars = parse_stooq_csv(text, t)
        days = {"5d": 7, "1mo": 35, "3mo": 100, "6mo": 200, "1y": 400,
                "2y": 800, "5y": 1900, "10y": 3800, "max": 10 ** 9}[rng]
        cutoff = (date.today() - timedelta(days=days)).isoformat()
        return [b for b in bars if b.date >= cutoff] or bars[-5:], {"currency": currency_of(t)}

    def quote(self, ticker: str) -> dict[str, Any]:
        bars, _ = self.bars(ticker, "5d")
        prev = bars[-2].close if len(bars) > 1 else bars[-1].close
        return {"ticker": validate_ticker(ticker), "price": bars[-1].close,
                "previous_close": prev,
                "change_pct": (bars[-1].close / prev - 1) * 100 if prev else None,
                "currency": currency_of(ticker), "exchange": None,
                "as_of": bars[-1].date, "last_bar_date": bars[-1].date,
                "provider": self.name, "note": "Stooq daily close, not intraday"}


# --------------------------------------------------------------- SEC EDGAR
SEC_FORMS_OF_INTEREST = ("4", "13F-HR", "13F-HR/A", "SC 13D", "SC 13D/A",
                         "SC 13G", "SC 13G/A", "8-K", "10-K", "10-Q")


def parse_sec_submissions(payload: Any, forms: tuple[str, ...] = SEC_FORMS_OF_INTEREST,
                          limit: int = 60) -> list[dict[str, Any]]:
    recent = ((payload or {}).get("filings") or {}).get("recent") or {}
    n = len(recent.get("form") or [])
    out = []
    for i in range(n):
        form = recent["form"][i]
        if forms and form not in forms:
            continue
        accession = (recent.get("accessionNumber") or [""] * n)[i]
        cik = str((payload or {}).get("cik") or "").lstrip("0")
        doc = (recent.get("primaryDocument") or [""] * n)[i]
        out.append({
            "form": form,
            "filed_date": (recent.get("filingDate") or [""] * n)[i],
            "report_date": (recent.get("reportDate") or [""] * n)[i] or None,
            "accession": accession,
            "primary_document": doc,
            "items": (recent.get("items") or [""] * n)[i] or None,
            "url": (f"https://www.sec.gov/Archives/edgar/data/{cik}/"
                    f"{accession.replace('-', '')}/{doc}") if cik and doc else None,
            "delayed": form.startswith("13F"),
            "delay_note": ("13F is quarterly and filed up to 45 days after quarter-end; "
                           "it is NOT current positioning." if form.startswith("13F") else None),
        })
        if len(out) >= limit:
            break
    return out


def _xml_text(node: ET.Element | None, path: str) -> str | None:
    if node is None:
        return None
    el = node.find(path)
    return el.text.strip() if el is not None and el.text else None


def parse_form4_xml(xml_text: str) -> list[dict[str, Any]]:
    """Parse an ownershipDocument (Form 4) into insider transactions.
    Transaction codes: P=open-market purchase, S=open-market sale,
    A=grant/award, M=option exercise, F=tax withholding, G=gift."""
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError as e:
        raise ProviderError("sec", "parse", f"Form 4 XML parse failed: {e}") from e
    owner = _xml_text(root, ".//reportingOwner/reportingOwnerId/rptOwnerName")
    rel = root.find(".//reportingOwner/reportingOwnerRelationship")
    role = []
    if rel is not None:
        for tag, label in (("isDirector", "director"), ("isOfficer", "officer"),
                           ("isTenPercentOwner", "10% owner")):
            if (_xml_text(rel, tag) or "0") in ("1", "true"):
                role.append(label)
        title = _xml_text(rel, "officerTitle")
        if title:
            role.append(title)
    txns = []
    for table in ("nonDerivativeTable/nonDerivativeTransaction",
                  "derivativeTable/derivativeTransaction"):
        for tx in root.findall(f".//{table}"):
            def val(path: str) -> float | None:
                v = _xml_text(tx, path)
                try:
                    return float(v) if v is not None else None
                except ValueError:
                    return None
            code = _xml_text(tx, "transactionCoding/transactionCode")
            shares = val("transactionAmounts/transactionShares/value")
            price = val("transactionAmounts/transactionPricePerShare/value")
            ad = _xml_text(tx, "transactionAmounts/transactionAcquiredDisposedCode/value")
            txns.append({
                "owner": owner, "role": ", ".join(role) or None,
                "date": _xml_text(tx, "transactionDate/value"),
                "code": code, "acquired_disposed": ad,
                "shares": shares, "price": price,
                "value_usd": (shares * price) if shares and price else None,
                "open_market": code in ("P", "S"),
                "direction": ("buy" if code == "P" else "sell" if code == "S"
                              else "acquire" if ad == "A" else "dispose" if ad == "D" else None),
                "security": _xml_text(tx, "securityTitle/value"),
            })
    return txns


def parse_companyfacts(payload: Any) -> dict[str, Any]:
    """Latest annual/quarterly fundamentals from XBRL companyfacts.
    Missing concepts stay None (unavailable), never zero-filled."""
    facts = ((payload or {}).get("facts") or {}).get("us-gaap") or {}

    def latest(concepts: list[str], unit_hint: str = "USD") -> dict[str, Any] | None:
        for concept in concepts:
            units = (facts.get(concept) or {}).get("units") or {}
            for unit, rows in units.items():
                if unit_hint and unit_hint not in unit and unit != "shares":
                    continue
                usable = [r for r in rows if r.get("val") is not None and r.get("end")]
                if usable:
                    usable.sort(key=lambda r: (r["end"], r.get("filed") or ""))
                    r = usable[-1]
                    return {"concept": concept, "value": r["val"], "unit": unit,
                            "period_end": r["end"], "form": r.get("form"),
                            "filed": r.get("filed"), "frame": r.get("frame")}
        return None

    revenue = latest(["RevenueFromContractWithCustomerExcludingAssessedTax",
                      "Revenues", "SalesRevenueNet"])
    net_income = latest(["NetIncomeLoss"])
    eps = latest(["EarningsPerShareDiluted"], unit_hint="USD/shares")
    equity = latest(["StockholdersEquity"])
    assets = latest(["Assets"])
    liabilities = latest(["Liabilities"])
    op_cf = latest(["NetCashProvidedByUsedInOperatingActivities"])
    capex = latest(["PaymentsToAcquirePropertyPlantAndEquipment"])
    shares = latest(["EntityCommonStockSharesOutstanding"], unit_hint="shares") or \
        latest(["WeightedAverageNumberOfDilutedSharesOutstanding"], unit_hint="shares")
    fcf = None
    if op_cf and capex:
        fcf = {"value": op_cf["value"] - abs(capex["value"]), "unit": "USD",
               "period_end": op_cf["period_end"], "note": "operating CF - capex (periods may differ)"}
    roe = None
    if net_income and equity and equity["value"]:
        roe = net_income["value"] / equity["value"]
    return {"entity": (payload or {}).get("entityName"), "cik": (payload or {}).get("cik"),
            "revenue": revenue, "net_income": net_income, "eps_diluted": eps,
            "equity": equity, "assets": assets, "liabilities": liabilities,
            "operating_cash_flow": op_cf, "capex": capex, "free_cash_flow": fcf,
            "shares_outstanding": shares, "roe_approx": roe,
            "debt_to_equity_approx": (liabilities["value"] / equity["value"]
                                      if liabilities and equity and equity["value"] else None),
            "source": "SEC EDGAR companyfacts (XBRL)"}


# Curated CIK fallback for well-known issuers, used only if the SEC ticker
# map fetch fails (e.g. SEC rate-threshold 403 from a shared egress IP,
# observed live 2026-12-27). The live ticker map always takes precedence.
CURATED_CIK = {
    "AAPL": "0000320193", "MSFT": "0000789019", "NVDA": "0001045810",
    "TSLA": "0001318605", "AMZN": "0001018724", "META": "0001326801",
    "GOOGL": "0001652044", "AMD": "0000002488", "INTC": "0000050863",
    "JPM": "0000019617", "BRK.B": "0001067983", "SHOP": "0001594805",
}


class SECProvider:
    name = "sec"
    def __init__(self, transport: Transport = urllib_transport, timeout: float = 15.0,
                 cache: TTLCache | None = None):
        self.transport, self.timeout, self.cache = transport, timeout, cache
        self.headers = {"User-Agent": SEC_UA, "Accept": "application/json, text/xml, */*",
                        "Accept-Encoding": "gzip, deflate", "Host": "data.sec.gov"}

    def _headers_for(self, url: str) -> dict[str, str]:
        h = dict(self.headers)
        h["Host"] = urllib.parse.urlparse(url).netloc
        return h

    def ticker_cik_map(self) -> dict[str, dict[str, Any]]:
        if self.cache:
            hit = self.cache.get("sec:ticker_map")
            if hit:
                return hit
        url = "https://www.sec.gov/files/company_tickers.json"
        payload = _get_json(self.name, self.transport, url, self._headers_for(url),
                            timeout=self.timeout)
        out = {}
        for row in (payload.values() if isinstance(payload, dict) else []):
            out[str(row["ticker"]).upper()] = {
                "cik": str(row["cik_str"]).zfill(10), "title": row.get("title")}
        if self.cache:
            self.cache.set("sec:ticker_map", out, 24 * 3600)
        return out

    def cik_for(self, ticker: str) -> dict[str, Any] | None:
        t = validate_ticker(ticker)
        base = t.split(".")[0].replace("-", ".")
        try:
            mapping = self.ticker_cik_map()
            hit = mapping.get(base) or mapping.get(t.split(".")[0])
            if hit:
                return hit
        except ProviderError:
            pass  # fall through to curated map; submissions call will surface errors
        cik = CURATED_CIK.get(t) or CURATED_CIK.get(base)
        return {"cik": cik, "title": None, "source": "curated_fallback"} if cik else None

    def submissions(self, ticker: str) -> dict[str, Any]:
        info = self.cik_for(ticker)
        if not info:
            raise ProviderError("sec", "not_found",
                                f"{ticker} not in SEC ticker map (non-US issuer?)")
        url = f"https://data.sec.gov/submissions/CIK{info['cik']}.json"
        payload = _get_json(self.name, self.transport, url, self._headers_for(url),
                            timeout=self.timeout)
        return {"ticker": validate_ticker(ticker), "cik": info["cik"],
                "name": payload.get("name") or info.get("title"),
                "sic_description": payload.get("sicDescription"),
                "tickers": payload.get("tickers"), "exchanges": payload.get("exchanges"),
                "filings": parse_sec_submissions(payload)}

    def companyfacts(self, ticker: str) -> dict[str, Any]:
        info = self.cik_for(ticker)
        if not info:
            raise ProviderError("sec", "not_found", f"{ticker} not in SEC ticker map")
        url = f"https://data.sec.gov/api/xbrl/companyfacts/CIK{info['cik']}.json"
        payload = _get_json(self.name, self.transport, url, self._headers_for(url),
                            timeout=self.timeout)
        return parse_companyfacts(payload)

    def form4_transactions(self, filing_url: str) -> list[dict[str, Any]]:
        # primaryDocument is often the XSLT-rendered .xml path; fetch raw XML.
        url = re.sub(r"/xslF345X\d+/", "/", filing_url)
        text = _get_text(self.name, self.transport, url, self._headers_for(url),
                         timeout=self.timeout)
        return parse_form4_xml(text)


# --------------------------------------------------------------- StockTwits
def parse_stocktwits(payload: Any, ticker: str) -> dict[str, Any]:
    msgs = (payload or {}).get("messages") or []
    bullish = bearish = untagged = 0
    posts = []
    for m in msgs:
        sentiment = (((m.get("entities") or {}).get("sentiment") or {}).get("basic"))
        if sentiment == "Bullish":
            bullish += 1
        elif sentiment == "Bearish":
            bearish += 1
        else:
            untagged += 1
        posts.append({"id": m.get("id"), "created_at": m.get("created_at"),
                      "sentiment": sentiment,
                      "body": (m.get("body") or "")[:280]})
    tagged = bullish + bearish
    return {"ticker": ticker, "messages": len(msgs), "bullish": bullish,
            "bearish": bearish, "untagged": untagged,
            "bullish_pct_of_tagged": round(bullish / tagged * 100, 1) if tagged else None,
            "state": (DataState.NEUTRAL.value if tagged and abs(bullish - bearish) <= max(1, tagged * 0.1)
                      else DataState.OK.value if tagged else DataState.UNAVAILABLE.value),
            "posts": posts[:10],
            "note": "Self-tagged retail sentiment; rumor-grade, never confirmation."}


class StockTwitsProvider:
    name = "stocktwits"
    def __init__(self, transport: Transport = urllib_transport, timeout: float = 12.0):
        self.transport, self.timeout = transport, timeout

    def sentiment(self, ticker: str) -> dict[str, Any]:
        t = validate_ticker(ticker)
        symbol = t.split(".")[0]
        payload = _get_json(self.name, self.transport,
                            f"https://api.stocktwits.com/api/2/streams/symbol/{urllib.parse.quote(symbol)}.json",
                            {"User-Agent": DEFAULT_UA, "Accept": "application/json"},
                            timeout=self.timeout)
        return parse_stocktwits(payload, t)


# --------------------------------------------------------------- FX / rates
def parse_frankfurter(payload: Any) -> dict[str, Any]:
    rates = (payload or {}).get("rates") or {}
    if not rates:
        raise ProviderError("frankfurter", "parse", "no rates in Frankfurter payload")
    return {"base": payload.get("base"), "date": payload.get("date"),
            "rates": {k: float(v) for k, v in rates.items()},
            "source": "Frankfurter (ECB reference rates, daily)"}


class FrankfurterProvider:
    name = "frankfurter"
    def __init__(self, transport: Transport = urllib_transport, timeout: float = 12.0):
        self.transport, self.timeout = transport, timeout

    def fx(self, base: str = "USD", symbols: str = "CAD") -> dict[str, Any]:
        if not re.fullmatch(r"[A-Z]{3}", base) or not re.fullmatch(r"[A-Z,]{3,20}", symbols):
            raise ValueError("invalid currency code")
        payload = _get_json(self.name, self.transport,
                            "https://api.frankfurter.dev/v1/latest",
                            {"User-Agent": DEFAULT_UA, "Accept": "application/json"},
                            {"base": base, "symbols": symbols}, self.timeout)
        return parse_frankfurter(payload)


def parse_treasury(payload: Any) -> list[dict[str, Any]]:
    rows = (payload or {}).get("data") or []
    out = []
    for r in rows:
        try:
            out.append({"date": r.get("record_date"),
                        "security": r.get("security_desc"),
                        "avg_rate_pct": float(r["avg_interest_rate_amt"])})
        except (KeyError, TypeError, ValueError):
            continue
    if not out:
        raise ProviderError("treasury", "parse", "no Treasury rows")
    return out


class TreasuryProvider:
    name = "treasury"
    def __init__(self, transport: Transport = urllib_transport, timeout: float = 12.0):
        self.transport, self.timeout = transport, timeout

    def avg_rates(self) -> list[dict[str, Any]]:
        payload = _get_json(
            self.name, self.transport,
            "https://api.fiscaldata.treasury.gov/services/api/fiscal_service/"
            "v2/accounting/od/avg_interest_rates",
            {"User-Agent": DEFAULT_UA, "Accept": "application/json"},
            {"sort": "-record_date", "page[size]": 12}, self.timeout)
        return parse_treasury(payload)


def parse_fred_csv(text: str, series: str) -> dict[str, Any]:
    rows = []
    for row in csv.DictReader(io.StringIO(text)):
        date_key = next((k for k in row if k.lower() in ("date", "observation_date")), None)
        val_key = next((k for k in row if k != date_key), None)
        if not date_key or not val_key:
            continue
        try:
            rows.append({"date": row[date_key], "value": float(row[val_key])})
        except (TypeError, ValueError):
            continue  # FRED uses "." for missing
    if not rows:
        raise ProviderError("fred", "parse", f"no FRED observations for {series}")
    rows.sort(key=lambda r: r["date"])
    return {"series": series, "latest": rows[-1],
            "previous": rows[-2] if len(rows) > 1 else None,
            "change": (rows[-1]["value"] - rows[-2]["value"]) if len(rows) > 1 else None,
            "source": "FRED keyless CSV (fredgraph)"}


class FredProvider:
    """Keyless FRED via fredgraph CSV. Series: DGS10, DGS2, VIXCLS, FEDFUNDS."""
    name = "fred"
    ALLOWED = {"DGS10", "DGS2", "DGS3MO", "VIXCLS", "FEDFUNDS", "UNRATE", "CPIAUCSL"}
    def __init__(self, transport: Transport = urllib_transport, timeout: float = 12.0):
        self.transport, self.timeout = transport, timeout

    def series(self, series: str = "DGS10") -> dict[str, Any]:
        if series not in self.ALLOWED:
            raise ValueError(f"FRED series not allowlisted: {series}")
        text = _get_text(self.name, self.transport,
                         "https://fred.stlouisfed.org/graph/fredgraph.csv",
                         {"User-Agent": DEFAULT_UA}, {"id": series}, self.timeout)
        return parse_fred_csv(text, series)


# ------------------------------------------- accurately-unavailable sources
UNAVAILABLE_SOURCES: dict[str, dict[str, Any]] = {
    "sedar_plus": {
        "state": DataState.UNAVAILABLE.value,
        "reason": "SEDAR+ (Canadian filings) has no free public API; the portal "
                  "requires interactive search/session. Not scraped.",
        "alternative": "SEC EDGAR for cross-listed issuers; TSX/company releases "
                       "are not machine-readable free sources here."},
    "reddit": {
        "state": DataState.UNAVAILABLE.value,
        "reason": "Reddit JSON endpoints return 403 to unauthenticated clients "
                  "and API access requires OAuth app registration/approval.",
        "alternative": "StockTwits public stream (rumor-grade sentiment)."},
    "x_twitter": {
        "state": DataState.UNAVAILABLE.value,
        "reason": "X API requires paid/authenticated access; no legitimate free tier "
                  "for search/stream.",
        "alternative": "StockTwits public stream."},
    "options_flow": {
        "state": DataState.UNAVAILABLE.value,
        "reason": "No legitimate free options-chain/flow feed (OPRA data is licensed). "
                  "Yahoo options endpoint requires crumb auth and is not relied on.",
        "alternative": "Volume anomalies + realized volatility from bars."},
    "analyst_estimates": {
        "state": DataState.UNAVAILABLE.value,
        "reason": "Consensus estimates/price targets are licensed data; no free "
                  "legitimate feed. Yahoo quoteSummary requires crumb auth.",
        "alternative": "SEC filings (guidance in 8-K/10-Q text is filing-grade, "
                       "parsed only as filed documents, not estimates)."},
    "short_interest": {
        "state": DataState.UNAVAILABLE.value,
        "reason": "FINRA short interest is published bi-monthly via files requiring "
                  "registration for API; not wired as a live free feed.",
        "alternative": "None claimed."},
}


def unavailable_source(name: str) -> Envelope:
    info = UNAVAILABLE_SOURCES.get(name)
    if info is None:
        raise ValueError(f"unknown source {name}")
    env = unavailable(name, info["reason"], kind="not_available_free")
    env.notes.append(f"alternative: {info['alternative']}")
    return env


# --------------------------------------------------------------- failover hub
class OmegaProviderHub:
    """Failover + cache + dedupe + health over the free providers."""

    def __init__(self, transport: Transport = urllib_transport,
                 cache: TTLCache | None = None, sleep=None):
        self.transport = transport
        self.cache = cache or TTLCache()
        self.health = HealthRegistry()
        self.dedupe = InFlightDedupe()
        self.yahoo = YahooProvider(transport)
        self.stooq = StooqProvider(transport)
        self.sec = SECProvider(transport, cache=self.cache)
        self.stocktwits = StockTwitsProvider(transport)
        self.frankfurter = FrankfurterProvider(transport)
        self.treasury = TreasuryProvider(transport)
        self.fred = FredProvider(transport)
        # Polite rates: SEC fair-access ceiling is 10 req/s; we stay far below.
        rates = {"yahoo": 2.0, "stooq": 1.0, "sec": 5.0, "stocktwits": 1.0,
                 "frankfurter": 2.0, "treasury": 1.0, "fred": 1.0}
        self._negative_cache: dict[str, tuple[float, Envelope]] = {}
        self._callers = {
            name: ResilientCaller(provider=name,
                                  bucket=TokenBucket(rate, burst=max(2, int(rate * 2))),
                                  breaker=CircuitBreaker(),
                                  health=self.health,
                                  sleep=sleep or (lambda s: None))
            for name, rate in rates.items()}

    def _call(self, provider: str, fn: Callable[[], Any]) -> Any:
        return self._callers[provider].call(fn)

    # -- bars with failover + stale-cache fallback -------------------------
    def get_bars(self, ticker: str, rng: str = "2y") -> Envelope:
        t = validate_ticker(ticker)
        key = f"bars:{t}:{rng}"
        cached = self.cache.get(key)
        if cached:
            return self._bars_envelope(t, cached["provider"],
                                       [Bar(**b) for b in cached["bars"]], cached=True)
        return self.dedupe.run(key, lambda: self._fetch_bars(t, rng, key))

    def _fetch_bars(self, t: str, rng: str, key: str) -> Envelope:
        errors: list[dict[str, Any]] = []
        for provider, fn in (("yahoo", self.yahoo.bars), ("stooq", self.stooq.bars)):
            try:
                bars, _meta = self._call(provider, lambda fn=fn: fn(t, rng))
                self.cache.set(key, {"provider": provider,
                                     "bars": [b.to_dict() for b in bars]}, ttl_s=3600)
                env = self._bars_envelope(t, provider, bars)
                if errors:
                    env.notes.append(f"failover after: {[e['kind'] for e in errors]}")
                return env
            except ProviderError as e:
                errors.append(e.to_dict())
        stale = self.cache.get_stale(key)
        if stale:
            value, age = stale
            env = self._bars_envelope(t, value["provider"],
                                      [Bar(**b) for b in value["bars"]], cached=True)
            env.state = DataState.STALE
            env.notes.append(f"all live providers failed; serving cache aged {age:.0f}s")
            env.error = {"errors": errors}
            return env
        env = unavailable("bars", f"all bar providers failed for {t}")
        env.error = {"errors": errors}
        return env

    def _bars_envelope(self, t: str, provider: str, bars: list[Bar],
                       cached: bool = False) -> Envelope:
        last = bars[-1].date if bars else None
        stale_info = bar_staleness(market_of(t), last) if last else {"state": "unavailable"}
        state = DataState(stale_info["state"]) if bars else DataState.UNAVAILABLE
        env = Envelope(provider=provider, state=state, data=bars,
                       as_of=datetime.fromisoformat(last).replace(tzinfo=UTC) if last else None,
                       fetched_at=datetime.now(UTC),
                       notes=[f"sessions_behind={stale_info.get('sessions_behind')}",
                              "cache" if cached else "live"])
        return env

    def get_quote(self, ticker: str) -> Envelope:
        t = validate_ticker(ticker)
        key = f"quote:{t}"
        cached = self.cache.get(key)
        if cached:
            return Envelope(provider=cached["provider"], state=DataState.OK, data=cached,
                            fetched_at=datetime.now(UTC), notes=["cache"])
        errors = []
        for provider, fn in (("yahoo", self.yahoo.quote), ("stooq", self.stooq.quote)):
            try:
                data = self._call(provider, lambda fn=fn: fn(t))
                self.cache.set(key, data, ttl_s=60)
                return Envelope(provider=provider, state=DataState.OK, data=data,
                                fetched_at=datetime.now(UTC))
            except ProviderError as e:
                errors.append(e.to_dict())
        stale = self.cache.get_stale(key)
        if stale:
            value, age = stale
            return Envelope(provider=value["provider"], state=DataState.STALE, data=value,
                            fetched_at=datetime.now(UTC),
                            notes=[f"stale cache aged {age:.0f}s"], error={"errors": errors})
        env = unavailable("quote", f"all quote providers failed for {t}")
        env.error = {"errors": errors}
        return env

    def _simple(self, provider: str, key: str, ttl: float,
                fn: Callable[[], Any]) -> Envelope:
        neg = self._negative_cache.get(key)
        if neg and _time.time() - neg[0] < 600:
            return neg[1]  # do not hammer a 403/429 provider (SEC fair access)
        cached = self.cache.get(key)
        if cached is not None:
            return Envelope(provider=provider, state=DataState.OK, data=cached,
                            fetched_at=datetime.now(UTC), notes=["cache"])
        try:
            data = self._call(provider, fn)
            self.cache.set(key, data, ttl_s=ttl)
            return Envelope(provider=provider, state=DataState.OK, data=data,
                            fetched_at=datetime.now(UTC))
        except ProviderError as e:
            stale = self.cache.get_stale(key)
            if stale:
                value, age = stale
                return Envelope(provider=provider, state=DataState.STALE, data=value,
                                fetched_at=datetime.now(UTC),
                                notes=[f"stale cache aged {age:.0f}s"], error=e.to_dict())
            env = unavailable(provider, e.message, kind=e.kind)
            env.error = e.to_dict()
            if e.kind in ("http_403", "http_429", "circuit_open"):
                self._negative_cache[key] = (_time.time(), env)
            return env

    def get_fx_usdcad(self) -> Envelope:
        return self._simple("frankfurter", "fx:USD:CAD", 6 * 3600,
                            lambda: self.frankfurter.fx("USD", "CAD"))

    def get_sec_submissions(self, ticker: str) -> Envelope:
        t = validate_ticker(ticker)
        if market_of(t) == "CA":
            env = unavailable("sec", f"{t} is a Canadian listing; SEC EDGAR may not "
                                     "cover it and SEDAR+ has no free API")
            env.notes.append(UNAVAILABLE_SOURCES["sedar_plus"]["reason"])
            return env
        return self._simple("sec", f"sec:sub:{t}", 3600, lambda: self.sec.submissions(t))

    def get_companyfacts(self, ticker: str) -> Envelope:
        t = validate_ticker(ticker)
        return self._simple("sec", f"sec:facts:{t}", 6 * 3600,
                            lambda: self.sec.companyfacts(t))

    def get_sentiment(self, ticker: str) -> Envelope:
        t = validate_ticker(ticker)
        env = self._simple("stocktwits", f"st:{t}", 900,
                           lambda: self.stocktwits.sentiment(t))
        if env.state == DataState.OK and isinstance(env.data, dict):
            env.state = DataState(env.data.get("state", "ok"))
        return env

    def get_macro(self) -> dict[str, Envelope]:
        return {
            "treasury_avg_rates": self._simple("treasury", "treasury:avg", 12 * 3600,
                                               self.treasury.avg_rates),
            "fred_dgs10": self._simple("fred", "fred:DGS10", 12 * 3600,
                                       lambda: self.fred.series("DGS10")),
            "fred_vix": self._simple("fred", "fred:VIXCLS", 12 * 3600,
                                     lambda: self.fred.series("VIXCLS")),
            "fx_usdcad": self.get_fx_usdcad(),
        }

    def health_snapshot(self) -> dict[str, Any]:
        return {"providers": self.health.snapshot(),
                "cache": {"hits": self.cache.hits, "misses": self.cache.misses,
                          "stale_hits": self.cache.stale_hits},
                "deduped_requests": self.dedupe.deduped,
                "unavailable_sources": {k: v["state"] for k, v in UNAVAILABLE_SOURCES.items()}}
