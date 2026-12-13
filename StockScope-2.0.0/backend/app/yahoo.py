"""Direct Yahoo Finance chart/search adapter (no crumb needed) with throttling, retries and session labelling."""
from __future__ import annotations

import logging
import threading
import time
from datetime import datetime, timedelta, timezone
from typing import Any

import httpx
import pandas as pd

from .config import REQUEST_TIMEOUT_SECONDS

log = logging.getLogger("stockscope.yahoo")
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124 Safari/537.36"
_lock = threading.Lock()
_last_call = 0.0
MIN_INTERVAL = 0.12  # seconds between outbound Yahoo calls (client-side rate limiting)

# Circuit breaker so a rate-limited provider is skipped for a cool-down instead of slowing every request.
_breaker: dict[str, float] = {}


def breaker_open(name: str) -> bool:
    return _breaker.get(name, 0) > time.time()


def breaker_trip(name: str, seconds: int = 300) -> None:
    _breaker[name] = time.time() + seconds


class YahooError(RuntimeError):
    pass


def _throttle() -> None:
    global _last_call
    with _lock:
        wait = MIN_INTERVAL - (time.time() - _last_call)
        if wait > 0:
            time.sleep(wait)
        _last_call = time.time()


def get_json(url: str, params: dict[str, Any] | None = None, attempts: int = 3) -> Any:
    last: Exception | None = None
    for attempt in range(attempts):
        _throttle()
        try:
            with httpx.Client(timeout=REQUEST_TIMEOUT_SECONDS, follow_redirects=True, headers={"User-Agent": UA}) as c:
                r = c.get(url, params=params)
            if r.status_code == 404:
                raise YahooError("Symbol not found")
            if r.status_code in (429, 500, 502, 503, 504):
                raise YahooError(f"HTTP {r.status_code}")
            r.raise_for_status()
            return r.json()
        except YahooError as exc:
            last = exc
            if str(exc) == "Symbol not found":
                raise
        except (httpx.HTTPError, ValueError) as exc:
            last = exc
        time.sleep(0.5 * (2 ** attempt))
    raise YahooError(f"Yahoo request failed after {attempts} attempts: {last}")


def chart(symbol: str, rng: str = "2y", interval: str = "1d", include_pre_post: bool = False) -> dict[str, Any]:
    data = get_json(f"https://query1.finance.yahoo.com/v8/finance/chart/{symbol}",
                    {"range": rng, "interval": interval, "includePrePost": "true" if include_pre_post else "false",
                     "events": "div,splits"})
    chart_obj = (data or {}).get("chart") or {}
    if chart_obj.get("error"):
        raise YahooError(str(chart_obj["error"].get("description") or chart_obj["error"]))
    result = (chart_obj.get("result") or [None])[0]
    if not result or not result.get("timestamp"):
        raise YahooError(f"No chart data for {symbol}")
    return result


def history_frame(result: dict[str, Any]) -> pd.DataFrame:
    ts = result["timestamp"]
    q = result["indicators"]["quote"][0]
    tz_off = int((result.get("meta") or {}).get("gmtoffset") or 0)
    idx = [datetime.fromtimestamp(t + tz_off, timezone.utc).strftime("%Y-%m-%d") for t in ts]
    df = pd.DataFrame({"Date": idx, "Open": q.get("open"), "High": q.get("high"), "Low": q.get("low"),
                       "Close": q.get("close"), "Volume": q.get("volume")})
    adj = ((result["indicators"].get("adjclose") or [{}])[0] or {}).get("adjclose")
    if adj and len(adj) == len(df):
        factor = pd.Series(adj, dtype="float64") / pd.to_numeric(df["Close"], errors="coerce")
        for col in ("Open", "High", "Low", "Close"):
            df[col] = pd.to_numeric(df[col], errors="coerce") * factor
    df = df.dropna(subset=["Close"]).drop_duplicates("Date", keep="last")
    if df.empty:
        raise YahooError("Empty history")
    return df.set_index("Date")


def session_status(meta: dict[str, Any], now: float | None = None) -> str:
    now = now or time.time()
    period = (meta.get("currentTradingPeriod") or {})
    try:
        tz = float(meta.get("gmtoffset") or 0)
        local_weekday = datetime.fromtimestamp(now + tz, timezone.utc).weekday()
        if local_weekday >= 5:
            return "Closed (weekend)"
        for key, label in (("regular", "Open"), ("pre", "Pre-market"), ("post", "After-hours")):
            p = period.get(key) or {}
            if p.get("start") and p.get("end") and p["start"] <= now < p["end"]:
                return label
        return "Closed"
    except Exception:
        return "Unknown"


def label_quote(price: float, previous: float | None, as_of: float | None, session: str,
                currency: str | None, provider: str, extra: dict[str, Any] | None = None) -> dict[str, Any]:
    now = time.time()
    age_min = (now - as_of) / 60 if as_of else None
    details = extra or {}
    exchange = str(details.get("exchange") or "").lower()
    canadian_exchange = any(name in exchange for name in ("toronto", "tsx", "canadian securities", "tsx venture", "cboe canada"))
    nasdaq_exchange = "nasdaq" in exchange
    extended_hours_price = bool(details.get("extended_hours_price"))
    if session == "Unknown" or as_of is None:
        status, label = "unknown", "Timestamp unavailable: treat as delayed or stale"
    elif session.startswith("Closed"):
        status, label = "last_close", "Market closed: latest available close"
    elif age_min is not None and age_min > 15:
        status, label = "stale", f"Last reported trade is {age_min:.0f} min old; quote may be stale or illiquid"
    elif session in ("Pre-market", "After-hours") and extended_hours_price:
        status, label = "extended_hours", "Extended-hours price supplied by Yahoo; spreads and liquidity can be thinner"
    elif session in ("Pre-market", "After-hours"):
        status, label = "extended_unavailable", "Extended session active, but no extended-hours price was supplied; showing regular-session price"
    elif session == "Open" and (canadian_exchange or nasdaq_exchange):
        status, label = "realtime", "Yahoo lists this exchange as a real-time venue; timestamp is the last reported trade, not a streaming feed"
    else:
        status, label = "delayed", "Yahoo does not confirm real-time delivery for this exchange; treat as potentially delayed"
    change = (price - previous) if previous else None
    q = {"price": float(price), "previous_close": previous, "change": change,
         "change_pct": (change / previous * 100) if previous else None, "currency": currency,
         "as_of_utc": datetime.fromtimestamp(as_of, timezone.utc).isoformat() if as_of else None,
         "retrieved_at_utc": datetime.fromtimestamp(now, timezone.utc).isoformat(),
         "age_minutes": round(age_min, 1) if age_min is not None else None,
         "market_session": session, "data_status": status, "delay_label": label,
         "provider": provider, "source": provider,
         "intraday_quote": status in ("realtime", "delayed", "stale", "extended_hours")}
    q.update(details)
    return q


def quote_from_chart(symbol: str) -> dict[str, Any]:
    result = chart(symbol, "5d", "1d", include_pre_post=True)
    meta = result.get("meta") or {}
    closes = [c for c in (result["indicators"]["quote"][0].get("close") or []) if c is not None]
    market_state = str(meta.get("marketState") or "").upper()
    pre_market_price = meta.get("preMarketPrice") if market_state == "PRE" else None
    post_market_price = meta.get("postMarketPrice") if market_state == "POST" else None
    use_extended_price = pre_market_price is not None or post_market_price is not None
    price = pre_market_price or post_market_price or meta.get("regularMarketPrice") or (closes[-1] if closes else None)
    if price is None:
        raise YahooError("No price in chart meta")
    prev = closes[-2] if len(closes) >= 2 else meta.get("chartPreviousClose")
    as_of = (meta.get("preMarketTime") if pre_market_price is not None else
             meta.get("postMarketTime") if post_market_price is not None else meta.get("regularMarketTime"))
    session = session_status(meta)
    return label_quote(price, prev, as_of, session, meta.get("currency"),
                       "Yahoo Finance (chart API)",
                       {"day_high": meta.get("regularMarketDayHigh"), "day_low": meta.get("regularMarketDayLow"),
                        "volume": meta.get("regularMarketVolume"), "exchange": meta.get("fullExchangeName"),
                        "name": meta.get("longName") or meta.get("shortName"),
                        "market_state": market_state, "extended_hours_price": use_extended_price})


def search_profile(symbol: str) -> dict[str, Any]:
    data = get_json("https://query1.finance.yahoo.com/v1/finance/search",
                    {"q": symbol, "quotesCount": 5, "newsCount": 0}, attempts=2)
    for item in data.get("quotes", []):
        if str(item.get("symbol", "")).upper() == symbol.upper():
            return {"name": item.get("longname") or item.get("shortname"), "sector": item.get("sector"),
                    "industry": item.get("industry"), "exchange": item.get("exchDisp")}
    return {}


# ---- Fundamentals from Yahoo's statement time-series (crumb-free) ---------------------------
_TS_TYPES = [
    "trailingOperatingRevenue", "trailingNetIncomeCommonStockholders", "trailingFreeCashFlow", "trailingCashDividendsPaid",
    "trailingDepreciationAndAmortization", "annualDepreciationAndAmortization",
    "quarterlyOperatingRevenue", "quarterlyNetIncomeCommonStockholders", "quarterlyOperatingIncome", "quarterlyGrossProfit",
    "annualOperatingRevenue", "annualNetIncomeCommonStockholders", "annualGrossProfit", "annualOperatingIncome",
    "annualCashDividendsPaid", "annualTaxRateForCalcs", "annualFreeCashFlow",
    "quarterlyStockholdersEquity", "quarterlyTotalDebt", "quarterlyCashAndCashEquivalents", "quarterlyOrdinarySharesNumber",
    "quarterlyInvestedCapital", "quarterlyCashCashEquivalentsAndShortTermInvestments",
]


def fundamentals_timeseries(symbol: str) -> dict[str, list[tuple[str, float]]]:
    """Returns {type: [(asOfDate, value), ...]} ascending by date. Types with no data are omitted."""
    data = get_json(f"https://query1.finance.yahoo.com/ws/fundamentals-timeseries/v1/finance/timeseries/{symbol}",
                    {"symbol": symbol, "type": ",".join(_TS_TYPES), "period1": 1451606400,
                     "period2": int(time.time()) + 86400}, attempts=2)
    out: dict[str, list[tuple[str, float]]] = {}
    for item in ((data.get("timeseries") or {}).get("result") or []):
        typ = (item.get("meta") or {}).get("type", [None])[0]
        rows = item.get(typ) if typ else None
        if not rows:
            continue
        pts = [(r["asOfDate"], float(r["reportedValue"]["raw"])) for r in rows if r and r.get("reportedValue") and r["reportedValue"].get("raw") is not None]
        if pts:
            out[typ] = sorted(pts)
    return out


def derive_fundamentals(ts: dict[str, list[tuple[str, float]]], price: float | None) -> dict[str, Any]:
    """Compute ratios from statements. Anything that cannot be computed stays None (never defaulted)."""
    def last(t, n=1):
        v = ts.get(t) or []
        return v[-n][1] if len(v) >= n else None

    def safe_div(a, b):
        return a / b if a is not None and b not in (None, 0) else None

    def ttm(q, tr, an):
        v = ts.get(q) or []
        if len(v) >= 4:
            return sum(x[1] for x in v[-4:])
        return last(tr) if last(tr) is not None else last(an)

    rev_ttm = ttm("quarterlyOperatingRevenue", "trailingOperatingRevenue", "annualOperatingRevenue")
    ni_ttm = ttm("quarterlyNetIncomeCommonStockholders", "trailingNetIncomeCommonStockholders", "annualNetIncomeCommonStockholders")
    opinc = ttm("quarterlyOperatingIncome", "trailingOperatingIncome", "annualOperatingIncome")
    gross = ttm("quarterlyGrossProfit", "trailingGrossProfit", "annualGrossProfit")
    da = last("trailingDepreciationAndAmortization") if last("trailingDepreciationAndAmortization") is not None else last("annualDepreciationAndAmortization")
    ebitda = opinc + da if opinc is not None and da is not None else None
    fcf = last("trailingFreeCashFlow") if last("trailingFreeCashFlow") is not None else last("annualFreeCashFlow")
    equity, debt = last("quarterlyStockholdersEquity"), last("quarterlyTotalDebt")
    cash = last("quarterlyCashCashEquivalentsAndShortTermInvestments") or last("quarterlyCashAndCashEquivalents")
    shares, invested = last("quarterlyOrdinarySharesNumber"), last("quarterlyInvestedCapital")
    eps = ni_ttm / shares if ni_ttm is not None and shares else None
    tax = last("annualTaxRateForCalcs")
    tax = tax if tax is not None and 0 <= tax <= 0.5 else 0.21
    rev_growth = safe_div(last("annualOperatingRevenue"), last("annualOperatingRevenue", 2))
    ni_growth = None
    ni_a, ni_p = last("annualNetIncomeCommonStockholders"), last("annualNetIncomeCommonStockholders", 2)
    if ni_a is not None and ni_p and ni_p > 0:
        ni_growth = ni_a / ni_p - 1
    mcap = price * shares if price and shares else None
    pe = price / eps if price and eps and eps > 0 else None
    div = abs(last("trailingCashDividendsPaid") or last("annualCashDividendsPaid") or 0) or None
    growth_pct = ni_growth * 100 if ni_growth is not None else None
    ev = (mcap + (debt or 0) - (cash or 0)) if mcap else None
    out = {
        "market_cap": mcap, "pe": pe, "forward_pe": None,
        "peg": (pe / growth_pct) if pe and growth_pct and growth_pct > 0 else None,
        "pb": safe_div(mcap, equity) if equity and equity > 0 else None,
        "ev_ebitda": safe_div(ev, ebitda) if ebitda and ebitda > 0 else None,
        "roe": safe_div(ni_ttm, equity) if equity and equity > 0 else None,
        "roic": safe_div(opinc * (1 - tax), invested) if opinc is not None and invested and invested > 0 else None,
        "debt_equity": safe_div(debt, equity) if equity and equity > 0 and debt is not None else None,
        "revenue_growth": (rev_growth - 1) if rev_growth else None, "earnings_growth": ni_growth,
        "gross_margin": safe_div(gross, rev_ttm), "operating_margin": safe_div(opinc, rev_ttm), "net_margin": safe_div(ni_ttm, rev_ttm),
        "fcf": fcf, "dividend_yield": safe_div(div, mcap) if div and mcap else None,
        "payout_ratio": safe_div(div, ni_ttm) if div and ni_ttm and ni_ttm > 0 else None,
        "dividend_fcf_coverage": safe_div(fcf, div) if div and fcf is not None else None,
        "eps": eps,
        "_basis": "Computed from Yahoo statements: TTM where available, otherwise latest fiscal year; ROIC approximate (operating income x (1 - tax) / invested capital).",
    }
    return {k: v for k, v in out.items() if v is not None or k in ("forward_pe",)}
