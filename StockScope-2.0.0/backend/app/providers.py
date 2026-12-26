from __future__ import annotations

import logging
import math
import re
import time
from datetime import datetime, timedelta, timezone
from typing import Any

import httpx
import pandas as pd

from .config import (
    ANTHROPIC_API_KEY, CACHE_TTL_SECONDS, QUOTE_CACHE_TTL_SECONDS, FINNHUB_API_KEY, FMP_API_KEY,
    FRED_API_KEY, NEWSAPI_API_KEY, CLAUDE_MODEL, REQUEST_TIMEOUT_SECONDS,
)
from .db import cache_get, cache_get_stale, cache_set
from . import yahoo

log = logging.getLogger("stockscope.providers")


class DataUnavailable(RuntimeError):
    pass


class ProviderHub:
    """Provider adapter with persistent TTL caching and explicit source metadata."""

    def __init__(self) -> None:
        self.timeout = REQUEST_TIMEOUT_SECONDS

    def _request_json(self, url: str, params: dict[str, Any] | None = None,
                      headers: dict[str, str] | None = None, cache_ttl: int | None = None) -> Any:
        safe_params = {k: v for k, v in (params or {}).items() if k.lower() not in {"token", "apikey", "api_key"}}
        cache_key = "http:" + url + ":" + repr(sorted(safe_params.items()))
        cached = cache_get(cache_key)
        if cached is not None:
            return cached
        try:
            with httpx.Client(timeout=self.timeout, follow_redirects=True) as client:
                response = client.get(url, params=params, headers=headers)
                response.raise_for_status()
                payload = response.json()
            cache_set(cache_key, payload, CACHE_TTL_SECONDS if cache_ttl is None else cache_ttl)
            return payload
        except Exception as exc:
            log.warning("Provider request failed (%s): %s", url, exc)
            raise DataUnavailable(str(exc)) from exc

    def _yfinance_history(self, symbol: str, period: str = "2y") -> pd.DataFrame:
        cache_key = f"bars:{symbol}:{period}"
        cached = cache_get(cache_key)
        if cached:
            frame = pd.DataFrame(cached)
            if "Date" in frame.columns:
                frame = frame.set_index("Date")
            return frame
        if yahoo.breaker_open("yfinance"):
            raise DataUnavailable("yfinance temporarily skipped after recent failure (circuit breaker)")
        try:
            import yfinance as yf  # optional at runtime, declared in requirements
            hist = yf.Ticker(symbol).history(period=period, auto_adjust=True, actions=False)
            if hist is None or hist.empty:
                raise DataUnavailable(f"No price history returned for {symbol}")
            hist = hist.rename_axis("Date").reset_index()
            # Store ISO dates and plain numeric values for portable SQLite cache.
            hist["Date"] = pd.to_datetime(hist["Date"], utc=True).dt.strftime("%Y-%m-%d")
            records = hist[[c for c in ["Date", "Open", "High", "Low", "Close", "Volume"] if c in hist]].to_dict("records")
            cache_set(cache_key, records, min(CACHE_TTL_SECONDS, 3600))
            return pd.DataFrame(records).set_index("Date")
        except ImportError as exc:
            raise DataUnavailable("yfinance is not installed. Install backend requirements.") from exc
        except Exception as exc:
            log.warning("yfinance history failed for %s: %s", symbol, exc)
            if "ate limit" in str(exc) or "Too Many" in str(exc):
                yahoo.breaker_trip("yfinance", 300)
            raise DataUnavailable(str(exc)) from exc

    def _finnhub_candles(self, symbol: str, days: int = 730) -> pd.DataFrame:
        if not FINNHUB_API_KEY:
            raise DataUnavailable("Finnhub API key not configured")
        end = int(time.time())
        start = end - days * 86400
        data = self._request_json(
            "https://finnhub.io/api/v1/stock/candle",
            {"symbol": symbol, "resolution": "D", "from": start, "to": end,
             "token": FINNHUB_API_KEY},
        )
        if not isinstance(data, dict) or data.get("s") != "ok":
            raise DataUnavailable("Finnhub did not return daily candles")
        frame = pd.DataFrame({
            "Date": pd.to_datetime(data["t"], unit="s", utc=True).strftime("%Y-%m-%d"),
            "Open": data["o"], "High": data["h"], "Low": data["l"],
            "Close": data["c"], "Volume": data["v"],
        }).set_index("Date")
        return frame

    def _yahoo_chart_history(self, symbol: str, period: str = "2y") -> pd.DataFrame:
        cache_key = f"bars:{symbol}:{period}"
        cached = cache_get(cache_key)
        if cached:
            frame = pd.DataFrame(cached)
            return frame.set_index("Date") if "Date" in frame.columns else frame
        try:
            frame = yahoo.history_frame(yahoo.chart(symbol, period, "1d"))
        except yahoo.YahooError as exc:
            raise DataUnavailable(str(exc)) from exc
        records = frame.reset_index().to_dict("records")
        cache_set(cache_key, records, min(CACHE_TTL_SECONDS, 3600))
        return frame

    def get_history(self, symbol: str, period: str = "2y") -> tuple[pd.DataFrame, str, bool]:
        """Provider chain: yfinance -> Yahoo chart API -> Finnhub -> last-known-good cache (flagged stale)."""
        errors: list[str] = []
        providers = [("Yahoo Finance via yfinance", self._yfinance_history),
                     ("Yahoo Finance chart API", self._yahoo_chart_history),
                     ("Finnhub", lambda sym, per: self._finnhub_candles(sym))]
        for name, fn in providers:
            try:
                frame = fn(symbol, period)
                if frame is not None and not frame.empty:
                    cache_set(f"bars_last:{symbol}:{period}", frame.reset_index().to_dict("records"), 14 * 86400)
                    return frame, name, False
            except Exception as exc:
                errors.append(f"{name}: {exc}")
        last = cache_get_stale(f"bars_last:{symbol}:{period}")
        if last:
            frame = pd.DataFrame(last).set_index("Date")
            return frame, "Last-known-good cache (all live providers failed)", True
        raise DataUnavailable("; ".join(errors) or "No price provider available")

    def get_quote(self, symbol: str, history: pd.DataFrame | None = None) -> dict[str, Any]:
        """Best-effort quote with timestamp, session status and an honest delay label (never 'live')."""
        cache_key = f"quote:{symbol}"
        cached = cache_get(cache_key)
        if cached is not None:
            from .eligibility import refresh_quote
            return refresh_quote(cached)
        try:  # Yahoo chart API gives a provider timestamp and exchange session periods
            quote = yahoo.quote_from_chart(symbol)
            cache_set(cache_key, quote, QUOTE_CACHE_TTL_SECONDS)
            return quote
        except Exception as exc:
            log.info("Yahoo chart quote unavailable for %s: %s", symbol, exc)
        if not yahoo.breaker_open("yfinance"):
            try:
                import yfinance as yf
                fast = yf.Ticker(symbol).fast_info
                price = fast.get("last_price") or fast.get("regular_market_price")
                previous = fast.get("previous_close")
                if price is not None and float(price) > 0:
                    quote = yahoo.label_quote(float(price), float(previous) if previous else None, None, "Unknown",
                                              fast.get("currency"), "Yahoo Finance via yfinance (fast_info)")
                    cache_set(cache_key, quote, QUOTE_CACHE_TTL_SECONDS)
                    return quote
            except Exception as exc:
                log.info("yfinance quote unavailable for %s: %s", symbol, exc)
                if "ate limit" in str(exc) or "Too Many" in str(exc):
                    yahoo.breaker_trip("yfinance", 300)
        if FINNHUB_API_KEY:
            try:
                payload = self._request_json("https://finnhub.io/api/v1/quote",
                                             {"symbol": symbol, "token": FINNHUB_API_KEY}, cache_ttl=QUOTE_CACHE_TTL_SECONDS)
                price = payload.get("c") if isinstance(payload, dict) else None
                if price:
                    quote = yahoo.label_quote(float(price), float(payload["pc"]) if payload.get("pc") else None,
                                              payload.get("t"), "Unknown", None, "Finnhub quote")
                    cache_set(cache_key, quote, QUOTE_CACHE_TTL_SECONDS)
                    return quote
            except Exception as exc:
                log.info("Finnhub quote unavailable for %s: %s", symbol, exc)
        if history is not None and not history.empty:
            close = pd.to_numeric(history["Close"], errors="coerce").dropna()
            if not close.empty:
                prev = float(close.iloc[-2]) if len(close) > 1 else None
                quote = yahoo.label_quote(float(close.iloc[-1]), prev, None, "Unknown", None, "Latest daily close (quote providers unavailable)")
                quote.update({"data_status": "last_close", "delay_label": "Latest daily close, not a current quote",
                              "as_of_utc": str(close.index[-1])[:10], "intraday_quote": False})
                cache_set(cache_key, quote, QUOTE_CACHE_TTL_SECONDS)
                return quote
        return {"price": None, "source": "No quote or daily close available", "provider": None,
                "data_status": "unavailable", "delay_label": "Quote unavailable", "intraday_quote": False}

    def get_benchmark_history(self, market: str) -> pd.DataFrame | None:
        try:
            benchmark = "XIC.TO" if market.upper() == "CA" else "SPY"
            return self.get_history(benchmark, "1y")[0]
        except Exception as exc:
            log.info("Benchmark unavailable: %s", exc)
            return None

    def get_fundamentals(self, symbol: str) -> tuple[dict[str, Any], list[str]]:
        cache_key = f"fundamentals:{symbol}"
        cached = cache_get(cache_key)
        if cached:
            return cached.get("data", {}), cached.get("sources", [])
        data: dict[str, Any] = {}
        sources: list[str] = []

        if FMP_API_KEY:
            endpoints = [
                ("profile", "https://financialmodelingprep.com/stable/profile", {"symbol": symbol}),
                ("ratios", "https://financialmodelingprep.com/stable/ratios-ttm", {"symbol": symbol}),
                ("key_metrics", "https://financialmodelingprep.com/stable/key-metrics-ttm", {"symbol": symbol}),
                ("income", "https://financialmodelingprep.com/stable/income-statement", {"symbol": symbol, "limit": 2}),
                ("cashflow", "https://financialmodelingprep.com/stable/cash-flow-statement", {"symbol": symbol, "limit": 2}),
            ]
            for name, url, query in endpoints:
                try:
                    payload = self._request_json(url, {**query, "apikey": FMP_API_KEY})
                    if isinstance(payload, list) and payload:
                        data[name] = payload
                        sources.append("Financial Modeling Prep Stable API")
                except Exception as exc:
                    log.info("FMP %s unavailable for %s: %s", name, symbol, exc)

        if FINNHUB_API_KEY:
            try:
                metrics = self._request_json(
                    "https://finnhub.io/api/v1/stock/metric",
                    {"symbol": symbol, "metric": "all", "token": FINNHUB_API_KEY},
                )
                if isinstance(metrics, dict) and metrics.get("metric"):
                    data["finnhub_metrics"] = metrics["metric"]
                    sources.append("Finnhub")
            except Exception as exc:
                log.info("Finnhub metrics unavailable for %s: %s", symbol, exc)

        # Best-effort public metadata from yfinance. History remains independent of this call.
        if not yahoo.breaker_open("yfinance"):
            try:
                import yfinance as yf
                info = yf.Ticker(symbol).get_info()
                if info:
                    data["yfinance"] = info
                    sources.append("Yahoo Finance")
            except Exception as exc:
                log.info("Yahoo fundamentals unavailable for %s: %s", symbol, exc)
                if "ate limit" in str(exc) or "Too Many" in str(exc):
                    yahoo.breaker_trip("yfinance", 300)
        if "yfinance" not in data and "profile" not in data:
            try:  # crumb-free profile: name / sector / industry only; ratios stay unavailable
                prof = yahoo.search_profile(symbol)
                if prof:
                    data["yfinance"] = {"longName": prof.get("name"), "sector": prof.get("sector"), "industry": prof.get("industry")}
                    sources.append("Yahoo Finance search (profile only)")
            except Exception as exc:
                log.info("Yahoo profile unavailable for %s: %s", symbol, exc)

        data = self._normalize_fundamentals(data, symbol)
        try:  # crumb-free statement-derived ratios fill any field the other sources left empty
            price = None
            try:
                q = self.get_quote(symbol)
                price = (q[0] if isinstance(q, tuple) else q).get("price")
            except Exception:
                price = None
            derived = yahoo.derive_fundamentals(yahoo.fundamentals_timeseries(symbol), price)
            basis = derived.pop("_basis", None)
            filled = [k for k, v in derived.items() if v is not None and data.get(k) is None]
            for k in filled:
                data[k] = derived[k]
            if filled:
                data["derived_fields"] = filled
                data["derived_basis"] = basis
                sources.append("Yahoo Finance statements (computed ratios)")
        except Exception as exc:
            log.info("Statement-derived fundamentals unavailable for %s: %s", symbol, exc)
        cache_set(cache_key, {"data": data, "sources": sorted(set(sources))}, 4 * 3600 if sources else 300)
        return data, sorted(set(sources))

    @staticmethod
    def _first(mapping: dict[str, Any], *keys: str) -> Any:
        for key in keys:
            value = mapping.get(key)
            if value is not None and value != "" and not (isinstance(value, float) and math.isnan(value)):
                return value
        return None

    def _normalize_fundamentals(self, raw: dict[str, Any], symbol: str = "") -> dict[str, Any]:
        profile = (raw.get("profile") or [{}])[0] if raw.get("profile") else {}
        ratios = (raw.get("ratios") or [{}])[0] if raw.get("ratios") else {}
        metrics_fmp = (raw.get("key_metrics") or [{}])[0] if raw.get("key_metrics") else {}
        inc = (raw.get("income") or [{}])[0] if raw.get("income") else {}
        cf = (raw.get("cashflow") or [{}])[0] if raw.get("cashflow") else {}
        yh = raw.get("yfinance") or {}
        fh = raw.get("finnhub_metrics") or {}
        income_latest = inc
        income_previous = (raw.get("income") or [{}, {}])[1] if len(raw.get("income") or []) > 1 else {}
        revenue_growth_fmp = None
        earnings_growth_fmp = None
        try:
            if income_latest.get("revenue") and income_previous.get("revenue"):
                revenue_growth_fmp = float(income_latest["revenue"]) / float(income_previous["revenue"]) - 1
            latest_earnings = income_latest.get("netIncome") or income_latest.get("eps")
            prior_earnings = income_previous.get("netIncome") or income_previous.get("eps")
            if latest_earnings and prior_earnings:
                earnings_growth_fmp = float(latest_earnings) / float(prior_earnings) - 1
        except (TypeError, ValueError, ZeroDivisionError):
            pass
        raw_fields = {
            "asset": {"ETF":"etfs","EQUITY":"stocks"}.get(yh.get("quoteType")),
            "earnings_verified": bool(yh.get("earningsTimestamp") and yh.get("isEarningsDateEstimate") is False),
            "name": self._first(profile, "companyName") or yh.get("longName"),
            "sector": self._first(profile, "sector") or yh.get("sector"),
            "industry": self._first(profile, "industry") or yh.get("industry"),
            "market_cap": self._first(profile, "marketCap", "mktCap") or yh.get("marketCap"),
            "pe": self._first(ratios, "priceEarningsRatioTTM", "priceEarningsRatio") or yh.get("trailingPE") or fh.get("peTTM"),
            "forward_pe": yh.get("forwardPE"),
            "peg": self._first(ratios, "priceToEarningsGrowthRatioTTM", "forwardPriceToEarningsGrowthRatioTTM") or yh.get("pegRatio") or fh.get("pegRatioTTM"),
            "pb": self._first(ratios, "priceToBookRatioTTM") or yh.get("priceToBook"),
            "ev_ebitda": self._first(metrics_fmp, "evToEBITDA", "evToEbitda") or self._first(ratios, "enterpriseValueMultipleTTM") or yh.get("enterpriseToEbitda"),
            "roe": self._first(metrics_fmp, "returnOnEquity") or yh.get("returnOnEquity") or fh.get("roeTTM"),
            "roic": self._first(metrics_fmp, "returnOnInvestedCapital", "returnOnInvestedCapitalTTM") or fh.get("roicTTM"),
            "debt_equity": self._first(ratios, "debtToEquityRatioTTM", "debtEquityRatioTTM") or yh.get("debtToEquity"),
            "revenue_growth": revenue_growth_fmp if revenue_growth_fmp is not None else (yh.get("revenueGrowth") or fh.get("revenueGrowthTTMYoy")),
            "earnings_growth": earnings_growth_fmp if earnings_growth_fmp is not None else (yh.get("earningsGrowth") or fh.get("epsGrowthTTMYoy")),
            "gross_margin": self._first(ratios, "grossProfitMarginTTM") or yh.get("grossMargins"),
            "operating_margin": self._first(ratios, "operatingProfitMarginTTM") or yh.get("operatingMargins"),
            "net_margin": self._first(ratios, "netProfitMarginTTM") or yh.get("profitMargins"),
            "fcf": cf.get("freeCashFlow") or yh.get("freeCashflow"),
            "dividend_yield": self._first(ratios, "dividendYieldTTM") or yh.get("dividendYield"),
            "payout_ratio": self._first(ratios, "dividendPayoutRatioTTM") or yh.get("payoutRatio"),
            "beta": self._first(profile, "beta") or yh.get("beta") or fh.get("beta"),
            "currency": yh.get("currency") or profile.get("currency") or ("CAD" if any(symbol.upper().endswith(suffix) for suffix in (".TO", ".V", ".CN", ".NE")) else "USD"),
            "description": profile.get("description") or yh.get("longBusinessSummary"),
            "employees": yh.get("fullTimeEmployees"),
            "next_earnings": (datetime.fromtimestamp(yh["earningsTimestamp"], timezone.utc).date().isoformat()
                              if isinstance(yh.get("earningsTimestamp"), (int, float)) else None),
            "eps": yh.get("trailingEps"),
        }
        # Fallback financial statement cash flow values when FMP field names vary by plan.
        if raw_fields["fcf"] is None:
            op = cf.get("operatingCashFlow")
            capex = cf.get("capitalExpenditure")
            if isinstance(op, (int, float)) and isinstance(capex, (int, float)):
                raw_fields["fcf"] = op - abs(capex)
        return {k: self._clean_number(v) for k, v in raw_fields.items()}

    @staticmethod
    def _clean_number(value: Any) -> Any:
        if isinstance(value, (int, float)):
            if not math.isfinite(float(value)):
                return None
            return value
        return value

    def get_news(self, symbol: str, limit: int = 12) -> tuple[list[dict[str, Any]], list[str]]:
        cache_key = f"news:{symbol}"
        cached = cache_get(cache_key)
        if cached:
            return cached.get("items", [])[:limit], cached.get("sources", [])
        items: list[dict[str, Any]] = []
        sources: list[str] = []
        if NEWSAPI_API_KEY:
            try:
                payload = self._request_json(
                    "https://newsapi.org/v2/everything",
                    {"q": symbol, "language": "en", "sortBy": "publishedAt", "pageSize": limit,
                     "apiKey": NEWSAPI_API_KEY},
                )
                for item in payload.get("articles", [])[:limit]:
                    items.append({"title": item.get("title", ""), "summary": item.get("description", ""),
                                  "url": item.get("url", ""), "source": (item.get("source") or {}).get("name", "NewsAPI"),
                                  "published_at": item.get("publishedAt", "")})
                if payload.get("articles"):
                    sources.append("NewsAPI")
            except Exception as exc:
                log.info("NewsAPI unavailable for %s: %s", symbol, exc)
        if FINNHUB_API_KEY:
            end = datetime.now(timezone.utc).date()
            start = end - timedelta(days=10)
            try:
                payload = self._request_json(
                    "https://finnhub.io/api/v1/company-news",
                    {"symbol": symbol, "from": start.isoformat(), "to": end.isoformat(), "token": FINNHUB_API_KEY},
                )
                if isinstance(payload, list):
                    for item in payload[:limit]:
                        items.append({
                            "title": item.get("headline", ""), "summary": item.get("summary", ""),
                            "url": item.get("url", ""), "source": item.get("source", "Finnhub"),
                            "published_at": datetime.fromtimestamp(item.get("datetime", 0), timezone.utc).isoformat(),
                        })
                    if payload:
                        sources.append("Finnhub")
            except Exception as exc:
                log.info("Finnhub news unavailable for %s: %s", symbol, exc)

        # Yahoo Finance RSS is a no-key secondary source. Feed parsing is optional.
        try:
            import feedparser
            feed = feedparser.parse(f"https://feeds.finance.yahoo.com/rss/2.0/headline?s={symbol}& region=US&lang=en-US".replace(" ", ""))
            for entry in feed.entries[:limit]:
                published = entry.get("published", "")
                items.append({
                    "title": entry.get("title", ""), "summary": entry.get("summary", ""),
                    "url": entry.get("link", ""), "source": "Yahoo Finance RSS",
                    "published_at": published,
                })
            if feed.entries:
                sources.append("Yahoo Finance RSS")
        except Exception as exc:
            log.info("Yahoo RSS unavailable for %s: %s", symbol, exc)

        # Google News RSS (aggregates Reuters and other publishers); Reuters' own public RSS has been retired.
        try:
            import feedparser
            term = symbol
            query = f"{term}+stock"
            region = "&hl=en-US&gl=US&ceid=US:en"
            feed = feedparser.parse(f"https://news.google.com/rss/search?q={query}{region}")
            for entry in feed.entries[:limit]:
                src = (entry.get("source") or {}).get("title") or "Google News"
                items.append({"title": entry.get("title", ""), "summary": "", "url": entry.get("link", ""),
                              "source": src, "published_at": entry.get("published", "")})
            if feed.entries:
                sources.append("Google News RSS")
        except Exception as exc:
            log.info("Google News RSS unavailable for %s: %s", symbol, exc)

        # Deduplicate by normalized headline.
        dedup: dict[str, dict[str, Any]] = {}
        for item in items:
            key = " ".join(str(item.get("title", "")).lower().split())
            if key:
                dedup.setdefault(key, item)
        result = list(dedup.values())[:limit]
        cache_set(cache_key, {"items": result, "sources": sorted(set(sources))}, 20 * 60)
        return result, sorted(set(sources))

    def get_sp500_symbols(self) -> list[str]:
        """Fetch current S&P 500 constituents from FMP Stable API when configured."""
        if not FMP_API_KEY:
            return []
        try:
            payload = self._request_json(
                "https://financialmodelingprep.com/stable/sp500-constituent",
                {"apikey": FMP_API_KEY},
            )
            if isinstance(payload, list):
                symbols = [str(item.get("symbol", "")).strip().upper() for item in payload if isinstance(item, dict)]
                return list(dict.fromkeys(x.replace(".", "-") for x in symbols if x and re.fullmatch(r"[A-Z0-9.^=_-]{1,20}", x)))
        except Exception as exc:
            log.info("FMP S&P 500 constituents unavailable: %s", exc)
        return []

    def get_peers(self, symbol: str, limit: int = 4) -> list[str]:
        if not FINNHUB_API_KEY:
            return []
        try:
            payload = self._request_json(
                "https://finnhub.io/api/v1/stock/peers",
                {"symbol": symbol, "token": FINNHUB_API_KEY},
            )
            if isinstance(payload, list):
                return [x for x in payload if x and x != symbol][:limit]
        except Exception as exc:
            log.info("Peer lookup unavailable for %s: %s", symbol, exc)
        return []

    def write_research_summary(self, analysis: dict[str, Any]) -> str | None:
        if not ANTHROPIC_API_KEY:
            return None
        try:
            import json as jsonlib
            facts = {
                "symbol": analysis.get("symbol"), "market": analysis.get("market"),
                "verdict": analysis.get("verdict"), "score": analysis.get("score"),
                "confidence": analysis.get("confidence"), "risk_level": analysis.get("risk_level"),
                "horizon": analysis.get("horizon"), "dimensions": analysis.get("dimensions"),
                "indicators": analysis.get("indicators"), "fundamentals": analysis.get("fundamentals"),
                "sentiment": analysis.get("sentiment"), "bull_case": analysis.get("bull_case"),
                "bear_case": analysis.get("bear_case"), "key_risks": analysis.get("key_risks"),
                "market_regime": (analysis.get("market_context") or {}).get("regime"),
            }
            prompt = ("Write a short, balanced, plain-English stock research summary using ONLY the facts below. "
                      "Explain why the score is what it is, mention missing or weak evidence and key downside risks, "
                      "avoid price promises and certainty, and do not give personal financial advice. "
                      "Use 100-150 words. Facts:\n" + jsonlib.dumps(facts, default=str))
            with httpx.Client(timeout=self.timeout) as client:
                response = client.post(
                    "https://api.anthropic.com/v1/messages",
                    headers={"x-api-key": ANTHROPIC_API_KEY, "anthropic-version": "2023-06-01", "content-type": "application/json"},
                    json={"model": CLAUDE_MODEL, "max_tokens": 450,
                          "messages": [{"role": "user", "content": prompt}]},
                )
                response.raise_for_status()
                content = response.json().get("content", [{}])[0].get("text", "").strip()
                return content or None
        except Exception as exc:
            log.warning("Claude research summary unavailable; using deterministic summary: %s", exc)
            return None

    def _fred_series(self, code: str, since_days: int = 460) -> list[tuple[str, float]]:
        """Keyless FRED CSV endpoint; falls back to the keyed JSON API if configured."""
        cache_key = f"fred:{code}"
        cached = cache_get(cache_key)
        if cached is not None:
            return [tuple(x) for x in cached]
        start = (datetime.now(timezone.utc) - timedelta(days=since_days)).date().isoformat()
        rows: list[tuple[str, float]] = []
        try:
            with httpx.Client(timeout=self.timeout, follow_redirects=True) as client:
                r = client.get("https://fred.stlouisfed.org/graph/fredgraph.csv", params={"id": code, "cosd": start})
                r.raise_for_status()
            for line in r.text.splitlines()[1:]:
                d, _, v = line.partition(",")
                try:
                    rows.append((d, float(v)))
                except ValueError:
                    continue
        except Exception as exc:
            log.info("FRED CSV %s unavailable: %s", code, exc)
            if FRED_API_KEY:
                try:
                    payload = self._request_json("https://api.stlouisfed.org/fred/series/observations",
                                                 {"series_id": code, "api_key": FRED_API_KEY, "file_type": "json",
                                                  "observation_start": start})
                    rows = [(o["date"], float(o["value"])) for o in payload.get("observations", []) if o.get("value") not in (None, ".")]
                except Exception as exc2:
                    log.info("FRED API %s unavailable: %s", code, exc2)
        if rows:
            cache_set(cache_key, rows, 6 * 3600)
        return rows

    def get_macro(self) -> dict[str, Any]:
        result: dict[str, Any] = {"fred": {}, "source_notes": [], "unavailable": []}
        series = {"fed_funds_rate": "FEDFUNDS", "10y_yield": "DGS10", "2y_yield": "DGS2", "cpi": "CPIAUCSL", "unemployment": "UNRATE"}
        for label, code in series.items():
            rows = self._fred_series(code)
            if not rows:
                result["unavailable"].append(label)
                continue
            result["fred"][label] = {"value": rows[-1][1], "date": rows[-1][0]}
            if code == "CPIAUCSL" and len(rows) >= 13 and rows[-13][1]:
                result["fred"]["inflation_yoy_pct"] = {"value": (rows[-1][1] / rows[-13][1] - 1) * 100, "date": rows[-1][0]}
        f = result["fred"]
        if "10y_yield" in f and "2y_yield" in f:
            f["10y_2y_spread"] = {"value": f["10y_yield"]["value"] - f["2y_yield"]["value"], "date": f["10y_yield"]["date"]}
        if "inflation_yoy_pct" not in f and "cpi" not in result["unavailable"]:
            result["unavailable"].append("inflation_yoy_pct")
        if f:
            result["source_notes"].append("Federal Reserve Economic Data (FRED)")
        return result

    def sentiment_summary(self, symbol: str, news: list[dict[str, Any]]) -> dict[str, Any]:
        if not news:
            from .sentiment import keyword_sentiment
            return keyword_sentiment(news)
        if ANTHROPIC_API_KEY:
            try:
                import json as jsonlib
                headlines = [{"title": x.get("title", ""), "summary": x.get("summary", "")[:500],
                              "source": x.get("source", ""), "published_at": x.get("published_at", "")}
                             for x in news[:10]]
                prompt = (
                    "Analyze only the supplied headlines for the publicly traded company " + symbol + ". "
                    "Return strict JSON with keys score (0-100; 50 neutral), label, summary, flags (array of categories among earnings, lawsuit, regulation, upgrade, downgrade, insider, guidance, product, macro), "
                    "bull_points (array), bear_points (array). Do not infer unreported facts. Headlines:\n" + jsonlib.dumps(headlines)
                )
                with httpx.Client(timeout=self.timeout) as client:
                    response = client.post(
                        "https://api.anthropic.com/v1/messages",
                        headers={"x-api-key": ANTHROPIC_API_KEY, "anthropic-version": "2023-06-01", "content-type": "application/json"},
                        json={"model": CLAUDE_MODEL, "max_tokens": 700,
                              "messages": [{"role": "user", "content": prompt}]},
                    )
                    response.raise_for_status()
                    content = response.json().get("content", [{}])[0].get("text", "")
                start, end = content.find("{"), content.rfind("}")
                if start >= 0 and end > start:
                    parsed = jsonlib.loads(content[start:end + 1])
                    parsed["score"] = max(0, min(100, float(parsed.get("score", 50))))
                    parsed["method"] = "Claude headline analysis"
                    from .sentiment import keyword_sentiment
                    kw = keyword_sentiment(news)
                    parsed.setdefault("items", kw["items"])
                    parsed.setdefault("drivers", kw["drivers"])
                    return parsed
            except Exception as exc:
                log.warning("Claude sentiment failed; using keyword model: %s", exc)

        from .sentiment import keyword_sentiment
        return keyword_sentiment(news)

    def market_context(self) -> dict[str, Any]:
        tickers = ["SPY", "QQQ", "IWM", "^VIX", "^TNX", "XLY", "XLP", "XLE", "XLF", "XLK", "XLV", "XLI", "XLB", "XLU", "XLRE"]
        context: dict[str, Any] = {"indices": {}, "sectors": {}, "macro": self.get_macro(), "source": "Yahoo Finance via yfinance where available"}
        for ticker in tickers:
            try:
                bars, source, _ = self.get_history(ticker, "6mo")
                closes = pd.to_numeric(bars["Close"], errors="coerce").dropna()
                if len(closes) < 25:
                    continue
                change_1m = (closes.iloc[-1] / closes.iloc[-22] - 1) * 100
                change_3m = (closes.iloc[-1] / closes.iloc[-63] - 1) * 100 if len(closes) >= 63 else None
                item = {"last": float(closes.iloc[-1]), "change_1m_pct": float(change_1m),
                        "change_3m_pct": float(change_3m) if change_3m is not None else None,
                        "above_50d": bool(closes.iloc[-1] > closes.rolling(50).mean().iloc[-1]), "source": source}
                if ticker in ("SPY", "QQQ", "IWM", "^VIX", "^TNX"):
                    context["indices"][ticker] = item
                else:
                    context["sectors"][ticker] = item
            except Exception as exc:
                log.debug("Market context %s unavailable: %s", ticker, exc)
        spy = context["indices"].get("SPY")
        vix = context["indices"].get("^VIX", {}).get("last")
        if spy:
            if spy["above_50d"] and (spy.get("change_3m_pct") or 0) > 2:
                regime = "Bull"
            elif not spy["above_50d"] and (spy.get("change_3m_pct") or 0) < -2:
                regime = "Bear"
            else:
                regime = "Sideways / mixed"
        else:
            regime = "Unknown"
        context["regime"] = regime
        sec = list(context["sectors"].values())
        context["breadth"] = ({"sectors_above_50d": sum(1 for x in sec if x["above_50d"]), "sectors_total": len(sec),
                               "pct": round(100 * sum(1 for x in sec if x["above_50d"]) / len(sec), 1),
                               "note": "Proxy: share of SPDR sector ETFs above their 50-day average, not full exchange breadth."}
                              if sec else None)
        context["unavailable"] = [t for t in ("SPY", "^VIX", "^TNX") if t not in context["indices"]] + list((context.get("macro") or {}).get("unavailable", []))
        context["vix"] = vix
        context["risk_note"] = "Elevated volatility" if isinstance(vix, (int, float)) and vix >= 25 else "Volatility not elevated" if isinstance(vix, (int, float)) else "VIX unavailable"
        fred = (context.get("macro") or {}).get("fred", {})
        macro_flags = []
        inflation = fred.get("inflation_yoy_pct", {}).get("value")
        spread = fred.get("10y_2y_spread", {}).get("value")
        ten_year = fred.get("10y_yield", {}).get("value")
        unemployment = fred.get("unemployment", {}).get("value")
        if isinstance(inflation, (int, float)) and inflation >= 4:
            macro_flags.append("CPI inflation is elevated (4%+ year over year)")
        if isinstance(spread, (int, float)) and spread < 0:
            macro_flags.append("10Y–2Y Treasury yield curve is inverted")
        if isinstance(ten_year, (int, float)) and ten_year >= 5:
            macro_flags.append("10-year Treasury yield is elevated (5%+)")
        if isinstance(unemployment, (int, float)) and unemployment >= 6:
            macro_flags.append("Unemployment rate is elevated (6%+)")
        context["macro_risk_flags"] = macro_flags
        return context
