from __future__ import annotations

import hashlib
import json
import logging
import math
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from typing import Any

import pandas as pd

from . import decision as decision_engine
from . import eligibility
from .analysis import build_analysis, normalize_thresholds, normalize_weights
from .config import CACHE_TTL_SECONDS, SCAN_THROTTLE_SECONDS
from .db import cache_get, cache_set, db_session, save_snapshot
from .providers import DataUnavailable, ProviderHub
from .universes import UNIVERSES

log = logging.getLogger("stockscope.service")
HUB = ProviderHub()
DEFAULT_DEVICE = "local"


# ---------------------------------------------------------------- symbols
def normalize_symbol(symbol: str, market: str = "US") -> str:
    """Return the Yahoo Finance provider ticker for a US or Canadian listing."""
    value = re.sub(r"\s+", "", symbol.upper())
    if not re.fullmatch(r"[A-Z0-9.^=_&-]{1,20}", value):
        raise ValueError("Invalid ticker symbol")
    market = market.upper()
    if market == "CA":
        if value.endswith((".TO", ".V", ".CN", ".NE")):
            return value
        if re.search(r"\.[A-Z]{2}$", value):
            raise ValueError("Use .TO (TSX), .V (TSXV), or .CN (CSE) for Canadian listings")
        return value + ".TO"
    if market != "US":
        raise ValueError("Supported markets are US and CA")
    if re.search(r"\.(TO|V|CN|NE)$", value) or re.search(r"\.[A-Z]{2}$", value):
        raise ValueError("Use a US-listed ticker without a Canadian or unsupported exchange suffix")
    return value


def display_symbol(symbol: str, market: str) -> str:
    value = symbol.upper()
    return value[:-3] if market.upper() == "CA" and value.endswith(".TO") else value


def listing_id(symbol: str, market: str) -> str:
    return f"{market.upper()}:{normalize_symbol(symbol, market)}"


def _listing(row):
    return dict(row, symbol=display_symbol(row["symbol"],row["market"]), listing_id=listing_id(row["symbol"], row["market"]))


def provider_symbol(symbol: str, market: str) -> str:
    return normalize_symbol(symbol, market)


def get_universe_symbols(universe_id: str) -> tuple[list[str], str]:
    key = universe_id.upper()
    if key not in UNIVERSES:
        raise ValueError("Unknown universe")
    if key == "SP500":
        current = HUB.get_sp500_symbols()
        if current:
            return current, "FMP Stable API current S&P 500 constituents"
    note = "Curated starter basket of liquid constituents; not guaranteed to match current index membership"
    return UNIVERSES[key]["symbols"], note


# ---------------------------------------------------------------- analysis
def _weights_key(weights, thresholds) -> str:
    return hashlib.md5(json.dumps([weights, thresholds], sort_keys=True).encode()).hexdigest()[:10]


def analyze_stock(symbol: str, market: str = "US", weights: dict[str, float] | None = None,
                  persist: bool = True, thresholds: dict[str, float] | None = None,
                  use_cache: bool = True, peer_universe_fallback: bool = True, scheduled: bool = False) -> dict[str, Any]:
    market = market.upper()
    normalized = normalize_symbol(symbol, market)
    normalize_weights(weights)           # validates numeric input
    normalize_thresholds(thresholds)     # raises ValueError on bad config
    peer_mode = "universe" if peer_universe_fallback else "provider"
    # Daily Intelligence: scheduled (reduced) payloads get their own cache
    # slot so they can never replace richer interactive research, and a
    # cache hit returns the stored evidence verbatim (no re-decision), so
    # first response, cache hit and scheduled refresh agree for the same
    # evidence version.
    mode = "scheduled" if scheduled else "interactive"
    ckey = f"analysis:v5:{mode}:{market}:{normalized}:{_weights_key(weights, thresholds)}:{peer_mode}"
    if use_cache:
        cached = cache_get(ckey)
        if cached:
            return cached
    history, price_source, stale = HUB.get_history(normalized, "2y")
    if history is None or history.empty:
        raise DataUnavailable(f"Price history not available for {normalized}")
    try:
        latest_bar = pd.Timestamp(history.index[-1])
        if latest_bar.tzinfo is None:
            latest_bar = latest_bar.tz_localize("UTC")
        stale = stale or (pd.Timestamp.now(tz="UTC") - latest_bar).days > 6
    except Exception:
        stale = True
    quote = HUB.get_quote(normalized, history)
    fundamentals, fundamental_sources = HUB.get_fundamentals(normalized)
    news, news_sources = HUB.get_news(normalized)
    from .sentiment import keyword_sentiment
    sentiment = keyword_sentiment(news)
    context = cache_get("market-context-v2")
    if context is None:
        context = HUB.market_context()
        cache_set("market-context-v2", context, min(CACHE_TTL_SECONDS, 1800))
    benchmark = HUB.get_benchmark_history(market)
    sources = {
        "prices": price_source, "quote": quote.get("provider") or quote.get("source", "Quote unavailable"),
        "quote_as_of": quote.get("as_of_utc") or "Provider timestamp unavailable",
        "price_as_of": str(history.index[-1])[:10],
        "fundamentals": fundamental_sources or ["No fundamentals provider returned usable fields"],
        "news": news_sources or ["No news feed returned usable headlines"],
        "sentiment": sentiment.get("method", "Unknown"), "stale": bool(stale),
        "macro": (context.get("macro") or {}).get("source_notes", []),
    }
    result = build_analysis(display_symbol(normalized, market), market, history, fundamentals, news, sentiment,
                            context, weights, sources, quote=quote, thresholds=thresholds, benchmark_history=benchmark)
    result["provider_symbol"] = normalized
    result["listing_id"] = listing_id(normalized, market)
    result["quote"] = quote
    result["generated_at_utc"] = datetime.now(timezone.utc).isoformat()
    # Peer comparison is populated BEFORE the decision attaches, and the
    # merged/ranked news stories (rank-before-truncate, deduped origins)
    # travel with the payload so Today/detail/chat share one evidence set.
    result["peer_comparison"] = [] if scheduled else peer_comparison(result, normalized, allow_universe_fallback=peer_universe_fallback)
    try:
        from .leads import merge_provider_news
        result["news_stories"] = merge_provider_news(news, symbol=normalized)
    except Exception as exc:  # leads are enrichment, never a hard failure
        log.info("news story merge skipped: %s", exc)
        result["news_stories"] = {"items": [], "rejected": [], "input_items": len(news or [])}
    result["evidence_version"] = "daily-intelligence/1"
    _decision(result)
    summary = None if scheduled else HUB.write_research_summary(result)
    if summary:
        result["summary"], result["summary_method"] = summary, "Claude-generated from supplied research data"
    else:
        result["summary_method"] = "Rule-based (optional Claude summary not configured)"
    cache_set(ckey, result, 120)
    if persist and not weights and not thresholds and result.get("score") is not None and math.isfinite(float(result["score"])):
        # The snapshots schema requires a numeric score. Keep valid analyses usable
        # even when a provider returns insufficient data for a composite score.
        save_snapshot(result["symbol"], market, _compact(result))
        evaluate_alerts_for(result["symbol"], market, result)
        if not stale:
            from .paper import capture
            capture(result,benchmark)
    return result


def _decision(a):
    """Attach Decision Engine v2 headline verdict (app.decision).

    One decisive verdict (BUY NOW / BUY THE DIP / HOLD / TRIM / SELL /
    DON'T BUY / WAIT-rare) from the documented 0-100 composite.  Missing
    bid/ask/delay/earnings degrade confidence, never block the verdict.
    ``actionable`` stays False: only a saved paper setup confirmed
    through setups/swing (eligibility + disqualifier, unchanged) may
    become actionable.  Risk warnings are preserved regardless.
    """
    a["quote"] = eligibility.refresh_quote(a.get("quote") or {})
    a["eligibility"] = eligibility.assess(a)
    a["actionable"] = False
    a["strategy_label"] = eligibility.STRATEGY_LABEL
    a["risk_warnings"] = eligibility.risk_warnings(a)
    return decision_engine.attach(a)


def _compact(a: dict[str, Any]) -> dict[str, Any]:
    """Snapshots keep everything except the heavy chart/news payloads."""
    return {**{k: v for k, v in a.items() if k not in ("chart", "news")}, "bars": (a.get("chart") or [])[-61:]}


def peer_comparison(result: dict[str, Any], normalized: str, limit: int = 4, allow_universe_fallback: bool = True) -> list[dict[str, Any]]:
    """Peers: Finnhub peer list when configured, otherwise same-sector stocks already scanned by StockScope."""
    rows: list[dict[str, Any]] = []
    sector, market, symbol = result.get("sector"), result["market"], result["symbol"]
    for peer in HUB.get_peers(normalized, limit):
        try:
            f, src = HUB.get_fundamentals(peer)
            rows.append({"symbol": peer, "sector": f.get("sector"), "market_cap": f.get("market_cap"), "pe": f.get("pe"),
                         "roe": f.get("roe"), "revenue_growth": f.get("revenue_growth"), "source": ", ".join(src)})
        except Exception as exc:
            log.info("Peer %s unavailable: %s", peer, exc)
    if len(rows) < limit and sector:
        for snap in latest_snapshots(market):
            if snap["symbol"] != symbol and snap.get("sector") == sector and all(r["symbol"] != snap["symbol"] for r in rows):
                f = snap.get("fundamentals") or {}
                rows.append({"symbol": snap["symbol"], "sector": sector, "market_cap": f.get("market_cap"), "pe": f.get("pe"),
                             "roe": f.get("roe"), "revenue_growth": f.get("revenue_growth"), "score": snap.get("score"),
                             "verdict": snap.get("verdict"), "source": "StockScope scan snapshot"})
            if len(rows) >= limit:
                break
    if allow_universe_fallback and len(rows) < limit and sector:
        rows.extend(_universe_peers(result, rows, limit - len(rows)))
    return rows


def _universe_peers(result: dict[str, Any], have: list[dict[str, Any]], need: int) -> list[dict[str, Any]]:
    """Find same-sector peers by profiling the first liquid members of the market's starter universe (bounded time)."""
    from concurrent.futures import ThreadPoolExecutor, as_completed
    from .universes import UNIVERSES
    uni = "TSX50" if result["market"] == "CA" else "SP500"
    taken = {result["symbol"]} | {r["symbol"] for r in have}
    cands = [normalize_symbol(x, result["market"]) for x in UNIVERSES[uni]["symbols"][:24]]
    cands = [c for c in cands if c.split(".")[0] not in {t.split(".")[0] for t in taken}][:18]
    out: list[dict[str, Any]] = []

    def work(sym):
        f, src = HUB.get_fundamentals(sym)
        return sym, f, src

    ex = ThreadPoolExecutor(max_workers=6)
    try:
        futs = [ex.submit(work, c) for c in cands]
        for fut in as_completed(futs, timeout=15):
            try:
                sym, f, src = fut.result()
            except Exception:
                continue
            if f.get("sector") == result.get("sector") and f.get("pe") is not None:
                out.append({"symbol": sym, "sector": f.get("sector"), "market_cap": f.get("market_cap"), "pe": f.get("pe"),
                            "roe": f.get("roe"), "revenue_growth": f.get("revenue_growth"), "source": ", ".join(src)})
            if len(out) >= need:
                break
    except Exception as exc:
        log.info("Universe peer search stopped: %s", exc)
    finally:
        ex.shutdown(wait=False, cancel_futures=True)
    return out[:need]


# ---------------------------------------------------------------- watchlist
def get_watchlist(device_id: str = DEFAULT_DEVICE, market: str | None = None) -> list[dict[str, Any]]:
    with db_session() as conn:
        if market:
            rows = conn.execute("SELECT symbol,market,added_at FROM watchlist WHERE device_id=? AND market=? ORDER BY added_at",
                                (device_id, market.upper())).fetchall()
        else:
            rows = conn.execute("SELECT symbol,market,added_at FROM watchlist WHERE device_id=? ORDER BY market,added_at",
                                (device_id,)).fetchall()
    return [_listing(r) for r in rows]


def add_watchlist(symbol: str, market: str = "US", device_id: str = DEFAULT_DEVICE) -> dict[str, Any]:
    market = market.upper()
    sym = display_symbol(normalize_symbol(symbol, market), market)
    with db_session() as conn:
        n = conn.execute("SELECT COUNT(*) AS c FROM watchlist WHERE device_id=?", (device_id,)).fetchone()["c"]
        if n >= 100:
            raise ValueError("Watchlist limit (100) reached")
        conn.execute("INSERT OR IGNORE INTO watchlist(device_id,symbol,market,added_at) VALUES(?,?,?,?)",
                     (device_id, normalize_symbol(sym, market), market, time.time()))
    return {"symbol": sym, "market": market}


def remove_watchlist(symbol: str, market: str = "US", device_id: str = DEFAULT_DEVICE) -> bool:
    sym = display_symbol(normalize_symbol(symbol, market), market.upper())
    with db_session() as conn:
        cur = conn.execute("DELETE FROM watchlist WHERE device_id=? AND symbol IN (?,?) AND market=?",
                           (device_id, sym, normalize_symbol(sym, market), market.upper()))
    return cur.rowcount > 0


def watchlist_with_quotes(device_id: str, market: str | None = None) -> list[dict[str, Any]]:
    out = []
    snaps = {(s["symbol"], s["market"]): s for s in latest_snapshots(None)}
    for item in get_watchlist(device_id, market):
        row = dict(item)
        try:
            row["quote"] = eligibility.refresh_quote(
                HUB.get_quote(normalize_symbol(item["symbol"], item["market"])))
        except Exception as exc:
            row["quote"] = {"price": None, "data_status": "unavailable",
                            "delay_label": "Quote unavailable", "error": str(exc)[:100]}
        snap = snaps.get((item["symbol"], item["market"]))
        if snap:
            row.update({"score": snap.get("score"), "verdict": snap.get("verdict"), "confidence": snap.get("confidence"),
                        "risk_level": snap.get("risk_level"), "name": snap.get("name"), "sector": snap.get("sector")})
        out.append(row)
    return out


# ---------------------------------------------------------------- snapshots / screener
def latest_snapshots(market: str | None = None, max_age_days: float = 14) -> list[dict[str, Any]]:
    cutoff = time.time() - max_age_days * 86400
    with db_session() as conn:
        q = ("SELECT s.payload, s.created_at FROM analysis_snapshots s JOIN "
             "(SELECT symbol, market, MAX(id) AS mid FROM analysis_snapshots WHERE created_at>=? "
             + ("AND market=? " if market else "") + "GROUP BY symbol, market) m ON s.id=m.mid")
        rows = conn.execute(q, (cutoff, market.upper()) if market else (cutoff,)).fetchall()
    out = []
    for r in rows:
        try:
            p = json.loads(r["payload"])
            p["snapshot_at"] = r["created_at"]
            out.append(_decision(p))
        except (json.JSONDecodeError, TypeError, AttributeError):
            continue
    return out


SORTS = {
    "score": lambda a: a.get("score") or -1,
    "technical": lambda a: (a.get("dimensions") or {}).get("technical") or -1,
    "fundamental": lambda a: (a.get("dimensions") or {}).get("fundamental") or -1,
    "risk": lambda a: (a.get("dimensions") or {}).get("risk") or -1,   # higher risk score = lower risk
    "confidence": lambda a: a.get("confidence") or -1,
}


def _cap_band(cap: float | None) -> str | None:
    if cap is None:
        return None
    return "Mega" if cap >= 2e11 else "Large" if cap >= 1e10 else "Mid" if cap >= 2e9 else "Small"


def summarize(a: dict[str, Any]) -> dict[str, Any]:
    # Re-assess and re-age the quote at display time: a snapshot that was
    # eligible when saved must not keep presenting as eligible later.
    q = eligibility.refresh_quote(a.get("quote") or {})
    ind, f = a.get("indicators") or {}, a.get("fundamentals") or {}
    card = a.get("decision_engine") if isinstance(a.get("decision_engine"), dict) \
        else decision_engine.decide(a)
    return {"symbol": a["symbol"], "market": a["market"], "eligibility": eligibility.assess(a),
            "actionable": False, "strategy_label": eligibility.STRATEGY_LABEL,
            "risk_warnings": eligibility.risk_warnings(a),
            "decision": card["verdict"], "headline_verdict": card["verdict"],
            "decision_score": card["score"], "decision_confidence": card["confidence"],
            "decision_engine": card, "listing_id": listing_id(a["symbol"], a["market"]), "name": a.get("name"), "sector": a.get("sector"),
            "price": a.get("price"), "currency": a.get("currency"), "change_pct": q.get("change_pct"),
            "score": a.get("score"), "verdict": a.get("verdict"), "confidence": a.get("confidence"),
            "data_coverage": a.get("data_coverage"),
            "risk_level": a.get("risk_level"), "horizon": a.get("horizon"), "dimensions": a.get("dimensions"),
            "market_cap": f.get("market_cap"), "cap_band": _cap_band(f.get("market_cap")),
            "volume": ind.get("volume"), "revenue_growth": f.get("revenue_growth"),
            "data_status": q.get("data_status"), "delay_label": q.get("delay_label"),
            "quote_as_of": q.get("as_of_utc"),
            "snapshot_at": a.get("snapshot_at"), "original_snapshot_at": a.get("snapshot_at"),
            "signal_valid": a.get("signal_valid")}


def screen(filters: dict[str, Any]) -> dict[str, Any]:
    market = (filters.get("market") or "US").upper()
    rows = latest_snapshots(market)
    out = []
    for a in rows:
        s = summarize(a)
        f = filters
        if f.get("sector") and (s["sector"] or "").lower() != f["sector"].lower():
            continue
        if f.get("verdict") and s["verdict"] not in f["verdict"]:
            continue
        if f.get("risk") and s["risk_level"] not in f["risk"]:
            continue
        if f.get("cap_band") and s["cap_band"] not in f["cap_band"]:
            continue
        if f.get("min_score") is not None and (s["score"] is None or s["score"] < f["min_score"]):
            continue
        if f.get("max_score") is not None and (s["score"] is None or s["score"] > f["max_score"]):
            continue
        if f.get("min_price") is not None and (s["price"] is None or s["price"] < f["min_price"]):
            continue
        if f.get("max_price") is not None and (s["price"] is None or s["price"] > f["max_price"]):
            continue
        if f.get("budget") is not None and (s["price"] is None or s["price"] > f["budget"]):
            continue
        if f.get("min_volume") is not None and (s["volume"] is None or s["volume"] < f["min_volume"]):
            continue
        if f.get("min_revenue_growth") is not None:
            rg = s["revenue_growth"]
            if rg is None or (rg * 100 if abs(rg) <= 1.5 else rg) < f["min_revenue_growth"]:
                continue
        if f.get("horizon") and f["horizon"].lower() not in (s["horizon"] or "").lower():
            continue
        out.append(s)
    key = f"{filters.get('sort', 'score')}"
    fn = SORTS.get(key, SORTS["score"])
    out.sort(key=lambda s: fn(s), reverse=True)
    sectors = sorted({(a.get("sector") or "") for a in rows if a.get("sector")})
    shown = out[: int(filters.get("limit", 100))]
    return {"market": market, "count": len(out), "universe_size": len(rows), "sectors": sectors,
            "coverage": {"snapshots_considered": len(rows), "matched": len(out),
                         "shown": len(shown),
                         "coverage_pct": round(100 * len(out) / len(rows), 1) if rows else None,
                         "note": "Coverage is snapshot/match counts, not odds of profit."},
            "strategy_label": eligibility.STRATEGY_LABEL,
            "sort": key, "results": shown,
            "note": ("Results come from StockScope's latest scans (up to 14 days old). Run or wait for a scan to refresh. "
                     "Stocks missing a field are excluded when you filter on that field. "
                     "Research only; check a saved paper setup before acting.")}


# ---------------------------------------------------------------- scans
_scan_lock = threading.Lock()
_running: dict[str, float] = {}


def scan_symbols(symbols: list[str], market: str, weights: dict[str, float] | None = None, throttle: float = 0.0,
                 workers: int = 3) -> dict[str, Any]:
    uniq = list(dict.fromkeys(symbols))[:600]
    results, errors = [], []

    def one(sym: str):
        try:
            if throttle:
                time.sleep(throttle)
            return analyze_stock(sym, market, weights, use_cache=False, scheduled=True), None
        except Exception as exc:
            log.warning("Scan failed for %s (%s): %s", sym, market, exc)
            return None, {"symbol": sym, "error": str(exc)[:200]}

    with ThreadPoolExecutor(max_workers=workers) as ex:
        for res, err in ex.map(one, uniq):
            (results if res else errors).append(res or err)
    results.sort(key=lambda x: x["score"] if x["score"] is not None else -1, reverse=True)
    requested = len(uniq)
    return {"market": market, "requested": requested, "scanned": len(results),
            "failed": len(errors), "results": results, "errors": errors,
            "coverage_pct": round(100 * len(results) / requested, 1) if requested else None,
            "progress_pct": round(100 * (len(results) + len(errors)) / requested, 1)
                            if requested else None}


def run_scan(universe: str, device_id: str | None = None) -> dict[str, Any]:
    """Run one scan synchronously and record its completeness in scan_runs."""
    key = universe.upper()
    if key == "WATCHLIST":
        items = get_watchlist(device_id or DEFAULT_DEVICE)
        by_market: dict[str, list[str]] = {}
        for it in items:
            by_market.setdefault(it["market"], []).append(it["symbol"])
        jobs = list(by_market.items())
        source_note = "User watchlist"
    else:
        syms, source_note = get_universe_symbols(key)
        jobs = [(UNIVERSES[key]["market"], syms)]
    summaries = []
    for market, syms in jobs:
        label = key if key != "WATCHLIST" else f"WATCHLIST:{market}"
        # Requested must match what scan_symbols will actually attempt
        # (deduplicated, capped), or coverage would never reach 100%.
        requested = len(list(dict.fromkeys(syms))[:600])
        with db_session() as conn:
            conn.execute("INSERT INTO scan_runs(universe,market,status,started_at,requested) VALUES(?,?,?,?,?)",
                         (label, market, "running", time.time(), requested))
            run_id = conn.execute("SELECT last_insert_rowid() AS i").fetchone()["i"]
        try:
            res = scan_symbols(syms, market, throttle=SCAN_THROTTLE_SECONDS)
            complete = res["failed"] == 0 and res["scanned"] > 0 and res["scanned"] == requested
            note = source_note + (f"; {res['failed']} failed: " + ", ".join(e["symbol"] for e in res["errors"][:8]) if res["failed"] else "")
            status = "complete" if complete else ("partial" if res["scanned"] else "failed")
            with db_session() as conn:
                conn.execute("UPDATE scan_runs SET status=?,finished_at=?,succeeded=?,failed=?,complete=?,note=? WHERE id=?",
                             (status, time.time(), res["scanned"], res["failed"], 1 if complete else 0, note, run_id))
            summaries.append({"universe": label, "status": status, "requested": requested,
                              "succeeded": res["scanned"], "failed": res["failed"],
                              "coverage_pct": res["coverage_pct"],
                              "progress_pct": res["progress_pct"]})
        except Exception as exc:
            with db_session() as conn:
                conn.execute("UPDATE scan_runs SET status='failed',finished_at=?,note=? WHERE id=?", (time.time(), str(exc)[:300], run_id))
            summaries.append({"universe": label, "status": "failed", "requested": requested,
                              "coverage_pct": 0.0, "progress_pct": None,
                              "error": str(exc)[:200]})
    prune_snapshots()
    return {"runs": summaries}


def start_scan_background(universe: str, device_id: str | None = None) -> bool:
    key = universe.upper() + (f":{device_id}" if universe.upper() == "WATCHLIST" else "")
    with _scan_lock:
        if key in _running and time.time() - _running[key] < 3600:
            return False
        _running[key] = time.time()

    def work():
        try:
            run_scan(universe, device_id)
        except Exception:
            log.exception("Background scan failed: %s", universe)
        finally:
            with _scan_lock:
                _running.pop(key, None)
    threading.Thread(target=work, daemon=True, name=f"scan-{universe}").start()
    return True


def scan_status() -> dict[str, Any]:
    """Latest run per universe with real coverage and progress data.

    coverage_pct = succeeded/requested and progress_pct counts finished
    attempts; a running scan reports elapsed time and its requested total
    instead of a fabricated percentage.
    """
    now = time.time()
    with db_session() as conn:
        latest = conn.execute("SELECT * FROM scan_runs WHERE id IN (SELECT MAX(id) FROM scan_runs GROUP BY universe) ORDER BY started_at DESC").fetchall()
    runs = []
    for row in latest:
        if row["universe"].startswith("WATCHLIST"):
            continue
        run = dict(row)
        requested = run.get("requested") or 0
        succeeded, failed = run.get("succeeded") or 0, run.get("failed") or 0
        run["coverage_pct"] = round(100 * succeeded / requested, 1) if requested else None
        run["progress_pct"] = round(min(100.0, 100 * (succeeded + failed) / requested), 1) \
            if requested and run.get("status") != "running" else None
        run["age_seconds"] = round(now - run["finished_at"]) if run.get("finished_at") else None
        run["elapsed_seconds"] = round(now - run["started_at"]) \
            if run.get("status") == "running" and run.get("started_at") else None
        runs.append(run)
    running = sorted(key for key in _running if not key.startswith("WATCHLIST"))
    return {"runs": runs, "running": running,
            "running_detail": [{"universe": key, "started_at": _running[key],
                                "elapsed_seconds": round(now - _running[key])}
                               for key in running]}


def prune_snapshots(days: int = 30) -> None:
    with db_session() as conn:
        conn.execute("DELETE FROM analysis_snapshots WHERE created_at<?", (time.time() - days * 86400,))


# ---------------------------------------------------------------- portfolio
def get_portfolio(device_id: str = DEFAULT_DEVICE) -> list[dict[str, Any]]:
    with db_session() as conn:
        rows = conn.execute("SELECT * FROM portfolio_positions WHERE device_id=? ORDER BY created_at DESC", (device_id,)).fetchall()
    return [_listing(r) for r in rows]


def add_position(symbol: str, market: str, quantity: float, avg_cost: float, currency: str | None = None,
                 device_id: str = DEFAULT_DEVICE) -> dict[str, Any]:
    if not (quantity > 0) or avg_cost < 0 or not math.isfinite(quantity) or not math.isfinite(avg_cost):
        raise ValueError("Quantity must be positive and average cost cannot be negative")
    market = market.upper()
    sym = display_symbol(normalize_symbol(symbol, market), market)
    cur = currency or ("CAD" if market == "CA" else "USD")
    with db_session() as conn:
        conn.execute("INSERT INTO portfolio_positions(device_id,symbol,market,quantity,avg_cost,currency,created_at) VALUES(?,?,?,?,?,?,?)",
                     (device_id, sym, market, quantity, avg_cost, cur, time.time()))
        row = conn.execute("SELECT * FROM portfolio_positions WHERE id=last_insert_rowid()").fetchone()
    return dict(row)


def remove_position(position_id: int, device_id: str = DEFAULT_DEVICE) -> bool:
    with db_session() as conn:
        cur = conn.execute("DELETE FROM portfolio_positions WHERE id=? AND device_id=?", (position_id, device_id))
    return cur.rowcount > 0


def portfolio_metrics(positions: list[dict[str, Any]]) -> dict[str, Any]:
    """Pure calculation: positions need quantity, avg_cost, currency, last_price (or None), sector."""
    by_cur: dict[str, dict[str, Any]] = {}
    for p in positions:
        cur = p["currency"]
        d = by_cur.setdefault(cur, {"invested": 0.0, "market_value": 0.0, "priced_cost": 0.0, "unpriced": 0, "sectors": {}, "weights": []})
        cost = p["quantity"] * p["avg_cost"]
        d["invested"] += cost
        if p.get("last_price") is None:
            d["unpriced"] += 1
            continue
        mv = p["quantity"] * p["last_price"]
        d["market_value"] += mv
        d["priced_cost"] += cost
        sector = p.get("sector") or "Unknown"
        d["sectors"][sector] = d["sectors"].get(sector, 0) + mv
    out = {}
    for cur, d in by_cur.items():
        mv = d["market_value"]
        sectors = [{"sector": k, "market_value": round(v, 2), "weight_pct": round(100 * v / mv, 1) if mv else 0}
                   for k, v in sorted(d["sectors"].items(), key=lambda kv: -kv[1])]
        weights = []
        for p in positions:
            if p["currency"] == cur and p.get("last_price") is not None and mv:
                weights.append(p["quantity"] * p["last_price"] / mv)
        hhi = sum(w * w for w in weights)
        warnings = []
        if weights and max(weights) > 0.25:
            warnings.append(f"Largest position is {max(weights) * 100:.0f}% of the portfolio (above 25%).")
        if sectors and sectors[0]["weight_pct"] > 40 and len(sectors) >= 1 and mv:
            warnings.append(f"{sectors[0]['sector']} is {sectors[0]['weight_pct']:.0f}% of the portfolio (above 40%).")
        if 0 < len(weights) < 5:
            warnings.append("Fewer than 5 priced holdings: limited diversification.")
        if "Unknown" in d["sectors"]:
            warnings.append("Some sectors are unknown, so concentration may be understated.")
        if d["unpriced"]:
            warnings.append(f"{d['unpriced']} position(s) have no available price and are excluded from market value.")
        pl = mv - d["priced_cost"]
        out[cur] = {"invested": round(d["invested"], 2), "market_value": round(mv, 2),
                    "unrealized_pl": round(pl, 2), "unrealized_pl_pct": round(pl / d["priced_cost"] * 100, 2) if d["priced_cost"] else None,
                    "sector_exposure": sectors, "positions_priced": len(weights),
                    "effective_holdings": round(1 / hhi, 1) if hhi else None,
                    "diversification_score": round(min(100, (1 - hhi) * 100 * min(1, len(weights) / 10)), 1) if hhi else None,
                    "warnings": warnings}
    return out


def portfolio_view(device_id: str = DEFAULT_DEVICE) -> dict[str, Any]:
    positions = get_portfolio(device_id)
    snaps = {(display_symbol(s["symbol"],s["market"]), s["market"]): s for s in latest_snapshots(None, 60)}
    enriched = []
    for p in positions:
        row = dict(p)
        try:
            q = eligibility.refresh_quote(HUB.get_quote(normalize_symbol(p["symbol"], p["market"])))
        except Exception:
            q = {"data_status": "unavailable", "delay_label": "Quote unavailable"}
        row["quote"] = q
        price = q.get("price")
        row["last_price"] = price if eligibility.finite(price) and price > 0 else None
        row["cost_basis"] = round(p["quantity"] * p["avg_cost"], 2)
        sector = (snaps.get((p["symbol"], p["market"])) or {}).get("sector")
        if not sector:
            try:
                sector = HUB.get_fundamentals(normalize_symbol(p["symbol"], p["market"]))[0].get("sector")
            except Exception:
                sector = None
        row["sector"] = sector
        if row["last_price"] is not None:
            row["market_value"] = round(p["quantity"] * row["last_price"], 2)
            row["unrealized_pl"] = round(row["market_value"] - row["cost_basis"], 2)
            row["unrealized_pl_pct"] = round(row["unrealized_pl"] / row["cost_basis"] * 100, 2) if row["cost_basis"] else None
        enriched.append(row)
    metrics = portfolio_metrics(enriched)
    for row in enriched:
        mv = metrics.get(row["currency"], {}).get("market_value")
        row["allocation_pct"] = round(row["market_value"] / mv * 100, 1) if row.get("market_value") and mv else None
    return {"positions": enriched, "totals": metrics,
            "notes": ["USD and CAD holdings are valued separately; no currency conversion is applied.",
                      "Market values use the latest available (possibly delayed) quote; see each position's quote label."]}


def position_size(capital: float, risk_pct: float, entry: float, stop: float, fee_pct: float = 0.1,
                  max_position_pct: float = 25.0) -> dict[str, Any]:
    if not (0 < risk_pct <= 5):
        raise ValueError("risk_pct must be above 0 and at most 5")
    if stop >= entry:
        raise ValueError("For a long position, the stop must be below the entry")
    if not (0 < max_position_pct <= 100):
        raise ValueError("max_position_pct must be between 0 and 100")
    risk_budget = capital * risk_pct / 100
    per_share_risk = (entry - stop) + entry * fee_pct / 100 * 2   # round-trip costs added to risk
    by_risk = int(risk_budget // per_share_risk)
    by_cap = int((capital * max_position_pct / 100) // entry)
    by_cash = int(capital // entry)
    shares = max(0, min(by_risk, by_cap, by_cash))
    binding = "risk budget" if shares == by_risk else "max position size" if shares == by_cap else "available capital"
    return {"risk_budget": round(risk_budget, 2), "per_share_risk": round(per_share_risk, 4), "shares": shares,
            "position_value": round(shares * entry, 2), "position_pct": round(shares * entry / capital * 100, 1),
            "max_loss_at_stop": round(shares * per_share_risk, 2), "binding_constraint": binding,
            "note": "Maximum loss assumes the stop fills at its price. Gaps and slippage can cause larger losses. Costs are included as a round-trip fee estimate."}


# ---------------------------------------------------------------- alerts
ALERT_KINDS = {"verdict", "price_above", "price_below", "rsi_above", "rsi_below", "macd_cross_up", "macd_cross_down",
               "golden_cross", "death_cross", "unusual_volume", "news", "earnings"}


def create_alert(symbol: str, market: str, kind: str = "verdict", threshold: float | None = None, verdict: str = "Buy",
                 device_id: str = DEFAULT_DEVICE) -> dict[str, Any]:
    if kind not in ALERT_KINDS:
        raise ValueError(f"Unknown alert kind. Use one of {sorted(ALERT_KINDS)}")
    if kind in ("price_above", "price_below", "rsi_above", "rsi_below") and threshold is None:
        raise ValueError("threshold is required for this alert")
    if kind in ("rsi_above", "rsi_below") and not 0 < threshold < 100:
        raise ValueError("RSI threshold must be between 0 and 100")
    if kind == "verdict" and verdict not in ("Strong Buy", "Buy"):
        raise ValueError("verdict alerts support Buy or Strong Buy")
    market = market.upper()
    sym = display_symbol(normalize_symbol(symbol, market), market)
    with db_session() as conn:
        n = conn.execute("SELECT COUNT(*) AS c FROM alerts WHERE device_id=?", (device_id,)).fetchone()["c"]
        if n >= 200:
            raise ValueError("Alert limit reached")
        conn.execute("INSERT INTO alerts(device_id,symbol,market,kind,threshold,verdict,created_at) VALUES(?,?,?,?,?,?,?)",
                     (device_id, normalize_symbol(sym, market), market, kind, threshold, verdict, time.time()))
        row = conn.execute("SELECT * FROM alerts WHERE id=last_insert_rowid()").fetchone()
    return dict(row)


def get_alerts(device_id: str = DEFAULT_DEVICE) -> list[dict[str, Any]]:
    with db_session() as conn:
        return [_listing(r) for r in conn.execute("SELECT * FROM alerts WHERE device_id=? ORDER BY created_at DESC", (device_id,)).fetchall()]


def remove_alert(alert_id: int, device_id: str = DEFAULT_DEVICE) -> bool:
    with db_session() as conn:
        return conn.execute("DELETE FROM alerts WHERE id=? AND device_id=?", (alert_id, device_id)).rowcount > 0


def _informational_evidence_ok(a: dict[str, Any], max_age: float = 86400) -> bool:
    """News/earnings are watch-only information, not entries, so they do not
    need an open eligible feed — but positively stale evidence (stale
    sources, an old or future-dated snapshot) must not alert as current.
    Production snapshots always carry generated_at_utc and sources.stale.
    """
    sources = a.get("sources")
    if isinstance(sources, dict) and sources.get("stale") is True:
        return False
    now = time.time()
    for key in ("snapshot_at", "generated_at_utc"):
        if key in a and not 0 <= now - eligibility.timestamp(a[key]) <= max_age:
            return False
    return True


def evaluate_alert(alert: dict[str, Any], a: dict[str, Any]) -> str | None:
    """Return a human message if the alert condition holds right now, else None. Pure function.

    Every price/indicator/verdict kind requires an eligible feed at
    evaluation time (open exchange, verified zero-delay fresh quote,
    dated analysis, completed-session liquidity).  News/earnings are
    informational and instead require non-stale evidence; earnings also
    requires a verified calendar date.
    """
    kind, th = alert["kind"], alert.get("threshold")
    if kind in ("news", "earnings"):
        if not _informational_evidence_ok(a):
            return None
    elif not eligibility.assess(a)["eligible"]:
        return None
    ind, q = a.get("indicators") or {}, a.get("quote") or {}
    price = q.get("price") if eligibility.finite(q.get("price")) else None
    sym = a["symbol"]
    if kind == "verdict":
        v = a.get("verdict")
        if a.get("signal_valid") is True and eligibility.finite(a.get("score")) and eligibility.finite(a.get("confidence")) and (v == "Strong Buy" or (alert.get("verdict") == "Buy" and v == "Buy")):
            return (f"{sym} research rating is {v}. Score {a['score']:.0f}, data coverage "
                    f"{a['confidence']:.0f}% (not odds of profit). Review timing separately; "
                    f"this is not an entry. {eligibility.STRATEGY_LABEL}")
        return None
    if kind == "price_above" and price is not None and eligibility.finite(th) and price >= th:
        return f"{sym} is at {price:.2f}, at or above your level {th:.2f}."
    if kind == "price_below" and price is not None and eligibility.finite(th) and price <= th:
        return f"{sym} is at {price:.2f}, at or below your level {th:.2f}."
    rsi = ind.get("rsi_14")
    if kind == "rsi_above" and eligibility.finite(rsi) and eligibility.finite(th) and rsi >= th:
        return f"{sym} RSI is {rsi:.0f} (above {th:.0f})."
    if kind == "rsi_below" and eligibility.finite(rsi) and eligibility.finite(th) and rsi <= th:
        return f"{sym} RSI is {rsi:.0f} (below {th:.0f})."
    if kind == "macd_cross_up" and ind.get("macd_cross_up"):
        return f"{sym} MACD crossed above its signal line recently."
    if kind == "macd_cross_down" and ind.get("macd_cross_down"):
        return f"{sym} MACD crossed below its signal line recently."
    if kind == "golden_cross" and ind.get("golden_cross"):
        return f"{sym} had a 50-day SMA golden cross above its 200-day SMA within the last 20 sessions."
    if kind == "death_cross" and ind.get("death_cross"):
        return f"{sym} had a 50-day SMA death cross below its 200-day SMA within the last 20 sessions."
    if kind == "breakout_up" and ind.get("breakout_up"):
        level = ind.get("breakout_level")
        return f"{sym} broke above its prior 20-bar range high" + (f" near {level:.2f}." if level is not None else ".")
    if kind == "breakout_down" and ind.get("breakout_down"):
        level = ind.get("breakdown_level")
        return f"{sym} broke below its prior 20-bar range low" + (f" near {level:.2f}." if level is not None else ".")
    if kind == "bb_squeeze" and ind.get("bb_squeeze"):
        return f"{sym} Bollinger bandwidth is in a low-volatility squeeze; wait for direction confirmation."
    if kind == "supertrend_bull" and ind.get("supertrend_bull"):
        return f"{sym} Supertrend (10,3) is bullish."
    if kind == "unusual_volume":
        vr = ind.get("volume_ratio")
        threshold = th if eligibility.finite(th) and th > 0 else 2.0
        if eligibility.finite(vr) and vr >= threshold:
            return f"{sym} volume is {vr:.1f}x its 20-day average."
    if kind == "news":
        # Daily Intelligence: only fresh, breaking-classified headlines may
        # alert. Old/future/unknown-timestamp items are quarantined by
        # sentiment scoring and must never surface as current news; a fresh
        # denial is a correction alert, labelled as such.
        sent = a.get("sentiment") or {}
        breaking = [d for d in sent.get("breaking", []) if isinstance(d, dict) and d.get("title")]
        if breaking:
            d = breaking[0]
            if d.get("correction_alert_candidate"):
                return f"{sym} correction: {str(d['title'])[:130]}"
            return f"{sym}: {str(d['title'])[:140]}"
        drivers = sent.get("drivers", [])
        big = [d for d in drivers if isinstance(d, dict) and d.get("title")
               and (d.get("freshness") == "fresh" and d.get("breaking") is True
                    or "freshness" not in d)  # legacy payloads: snapshot gate above applies
               and eligibility.finite(d.get("impact")) and abs(d["impact"]) >= 1.5]
        if big:
            return f"{sym}: {str(big[0]['title'])[:140]}"
    if kind == "earnings":
        fundamentals = a.get("fundamentals") or {}
        ne = fundamentals.get("next_earnings")
        # Hide unverified earnings countdowns entirely.
        if isinstance(ne, str) and fundamentals.get("earnings_verified") is True:
            try:
                earnings_day = datetime.fromisoformat(ne.strip()).date()
            except ValueError:
                return None
            # Planning calendar is Toronto time, not UTC.
            days = (earnings_day - datetime.now(eligibility.EAST).date()).days
            window = th if eligibility.finite(th) and th >= 0 else 7
            if 0 <= days <= window:
                return f"{sym} reports earnings on {earnings_day.isoformat()} ({days} day(s))."
    return None


def _notify(device_id: str, alert: dict[str, Any], message: str) -> dict[str, Any]:
    title = f"StockScope alert: {alert['symbol']}"
    with db_session() as conn:
        # A persisted latch re-arms only after an observed exit from the condition.
        if not conn.execute("UPDATE alerts SET last_triggered=? WHERE id=? AND last_triggered IS NULL AND enabled=1",
                            (time.time(), alert["id"])).rowcount:
            return None
        conn.execute("INSERT INTO notifications(device_id,alert_id,title,body,symbol,market,created_at) VALUES(?,?,?,?,?,?,?)",
                     (device_id, alert["id"], title, message, alert["symbol"], alert["market"], time.time()))
        token = conn.execute("SELECT fcm_token FROM devices WHERE device_id=?", (device_id,)).fetchone()
    try:
        from .fcm import send_push
        if token and token["fcm_token"]:
            send_push(token["fcm_token"], title, message)
    except Exception as exc:  # push is optional
        log.info("FCM push skipped: %s", exc)
    return {"alert_id": alert["id"], "title": title, "body": message, "symbol": alert["symbol"]}


def _transition(al, analysis, fired):
    msg = evaluate_alert(al, analysis)
    if msg:
        result = _notify(al["device_id"], al, msg)
        if result:
            fired.append(result)
    elif al["last_triggered"] and (
            _informational_evidence_ok(analysis) if al["kind"] in ("news", "earnings")
            else eligibility.assess(analysis)["eligible"]):
        with db_session() as conn:
            conn.execute("UPDATE alerts SET last_triggered=NULL WHERE id=? AND last_triggered=?",
                         (al["id"], al["last_triggered"]))


def evaluate_alerts_for(symbol: str, market: str, analysis: dict[str, Any], cooldown_s: float = 12 * 3600) -> list[dict[str, Any]]:
    triggered = []
    with db_session() as conn:
        rows = [dict(r) for r in conn.execute("SELECT * FROM alerts WHERE symbol IN (?,?) AND market=? AND enabled=1", (symbol, normalize_symbol(symbol, market), market)).fetchall()]
    for al in rows:
        _transition(al, analysis, triggered)
    return triggered


def check_alerts(device_id: str) -> list[dict[str, Any]]:
    """Evaluate all of one device's alerts against fresh analysis; returns newly triggered notifications."""
    fired = []
    seen: dict[tuple[str, str], dict[str, Any]] = {}
    for al in get_alerts(device_id):
        if not al["enabled"]:
            continue
        key = (al["symbol"], al["market"])
        try:
            if key not in seen:
                seen[key] = analyze_stock(al["symbol"] if al["market"] == "US" else al["symbol"], al["market"], persist=False)
            _transition(al, seen[key], fired)
        except Exception as exc:
            log.info("Alert check failed for %s: %s", key, exc)
    return fired


def list_notifications(device_id: str, limit: int = 50) -> list[dict[str, Any]]:
    with db_session() as conn:
        rows = conn.execute("SELECT * FROM notifications WHERE device_id=? ORDER BY created_at DESC LIMIT ?", (device_id, limit)).fetchall()
    return [dict(r) for r in rows]


def register_device(device_id: str, fcm_token: str | None) -> None:
    now = time.time()
    with db_session() as conn:
        conn.execute("INSERT INTO devices(device_id,fcm_token,created_at,last_seen) VALUES(?,?,?,?) "
                     "ON CONFLICT(device_id) DO UPDATE SET fcm_token=COALESCE(excluded.fcm_token, fcm_token), last_seen=excluded.last_seen",
                     (device_id, fcm_token, now, now))


# ---------------------------------------------------------------- home
def home_view(market: str, device_id: str) -> dict[str, Any]:
    market = market.upper()
    idx_syms = (
        [("^GSPTSE", "S&P/TSX Composite"), ("XIU.TO", "S&P/TSX 60 ETF"), ("^VIX", "VIX")]
        if market == "CA"
        else [("SPY", "S&P 500 (SPY ETF)"), ("QQQ", "NASDAQ 100 (QQQ ETF)"), ("^VIX", "VIX")]
    )
    indices = []
    for sym, label in idx_syms:
        try:
            q = eligibility.refresh_quote(HUB.get_quote(sym))
            indices.append({"symbol": sym, "label": label, **{k: q.get(k) for k in (
                "price", "change", "change_pct", "as_of_utc", "market_session", "delay_label", "data_status", "provider", "currency")}})
        except Exception as exc:
            indices.append({"symbol": sym, "label": label, "price": None, "data_status": "unavailable",
                            "delay_label": "Unavailable", "error": str(exc)[:80]})
    snaps = [summarize(s) for s in latest_snapshots(market, 7)]
    # A stale/closed/unverified Buy is research, never a top opportunity.
    ranked = sorted([s for s in snaps if s["verdict"] in ("Strong Buy", "Buy") and s["signal_valid"]],
                    key=lambda s: (s["score"] or 0) * (s["confidence"] or 0), reverse=True)
    opps = [s for s in ranked if s["eligibility"]["eligible"]][:8]
    research = [dict(s) for s in ranked
                if not s["eligibility"]["eligible"]][:8]
    with_chg = [s for s in snaps if s.get("change_pct") is not None]
    movers = {"gainers": sorted(with_chg, key=lambda s: s["change_pct"], reverse=True)[:5],
              "losers": sorted(with_chg, key=lambda s: s["change_pct"])[:5]}
    ctx = cache_get("market-context-v2")
    if ctx is None:
        try:
            ctx = HUB.market_context()
            cache_set("market-context-v2", ctx, 1800)
        except Exception:
            ctx = {}
    news = market_news(market)
    return {"market": market, "indices": indices, "top_opportunities": opps,
            "research_candidates": research,
            "coverage": {"snapshots_considered": len(snaps),
                         "eligible_opportunities": len(opps),
                         "research_candidates": len(research),
                         "note": "Coverage is snapshot counts, not odds of profit."},
            "strategy_label": eligibility.STRATEGY_LABEL, "movers": movers,
            "market_sentiment": {"regime": ctx.get("regime", "Unknown"), "vix": ctx.get("vix"), "risk_note": ctx.get("risk_note"),
                                 "breadth": ctx.get("breadth"), "macro_flags": ctx.get("macro_risk_flags", []),
                                 "headline_sentiment": news.get("sentiment")},
            "watchlist": watchlist_with_quotes(device_id, market), "news": news.get("items", []),
            "scans": scan_status()["runs"], "generated_at_utc": datetime.now(timezone.utc).isoformat()}


def market_news(market: str) -> dict[str, Any]:
    key = f"market-news:{market}"
    cached = cache_get(key)
    if cached:
        return cached
    try:
        items, _ = HUB.get_news("XIC.TO" if market.upper() == "CA" else "SPY", 14)
    except Exception:
        items = []
    from .sentiment import keyword_sentiment
    sent = keyword_sentiment(items)
    out = {"items": sent.get("items", [])[:10], "sentiment": {k: sent.get(k) for k in ("score", "label", "method")}}
    cache_set(key, out, 900)
    return out


# ---------------------------------------------------------------- Daily Intelligence
def today_view(device_id: str, market: str = "US") -> dict[str, Any]:
    """20-second Today: one decision, one explaining number, next trigger.

    Candidates come from latest snapshots (threatened holdings first, then
    eligible setups, then high-impact changes). Zero candidates is an
    honest quiet day. Free CAD is read from the money overview when the
    owner has configured it; otherwise 0 with the gap named in missing.
    """
    from .daily_today import CandidateKind, ExplainingNumber, TodayCandidate, build_today
    now = datetime.now(timezone.utc)
    held = {p["symbol"] for p in get_portfolio(device_id)}
    snaps = latest_snapshots(market, 7)
    candidates: list[TodayCandidate] = []
    checked: list[str] = []
    for s in snaps:
        summ = summarize(s)
        checked.append(summ["symbol"])
        verdict = summ.get("headline_verdict") or summ.get("decision") or summ.get("verdict") or "Watch"
        score = summ.get("score")
        if summ["symbol"] in held and verdict in ("SELL", "TRIM", "DON'T BUY", "Sell"):
            kind = CandidateKind.THREATENED_HOLDING
        elif summ.get("eligibility", {}).get("eligible") and verdict in ("BUY NOW", "BUY THE DIP", "Buy", "Strong Buy"):
            kind = CandidateKind.ELIGIBLE
        elif score is not None and abs(float(score) - 50) >= 25:
            kind = CandidateKind.HIGH_IMPACT
        else:
            continue
        candidates.append(TodayCandidate(
            listing_id=summ.get("listing_id") or listing_id(summ["symbol"], market),
            symbol=summ["symbol"], kind=kind,
            decision=f"{verdict}: {summ['symbol']}",
            explaining_number=ExplainingNumber(
                label="composite score", value=float(score) if score is not None else 0.0,
                unit="/100"),
            action="Open research and verify price before acting",
            next_trigger=(summ.get("decision_engine") or {}).get("next_trigger") or "A fresh eligible quote and completed-bar confirmation",
            blocker=None if summ.get("eligibility", {}).get("eligible") else "Not currently eligible (see failed checks in research)",
            urgency=float(score or 0)))
    free_cad, missing = 0.0, []
    try:
        from . import money
        overview = money.overview(device_id) if hasattr(money, "overview") else {}
        if overview.get("free_cad") is not None:
            free_cad = max(0.0, float(overview["free_cad"]))
        else:
            missing.append("free CAD not configured in cash plan")
    except Exception:
        missing.append("free CAD unavailable (cash plan not configured)")
    last_check = None
    if snaps:
        try:
            last_check = datetime.fromtimestamp(max(float(s.get("created_at") or 0) for s in snaps), tz=timezone.utc)
        except Exception:
            last_check = None
    model = build_today(now, candidates=candidates, last_successful_check=last_check,
                        free_cad=free_cad, checked=tuple(sorted(set(checked))),
                        missing=tuple(missing))
    out = model.to_dict()
    out["summary_lines"] = model.summary_lines()
    out["candidates"] = [{"symbol": c.symbol, "kind": c.kind.value, "decision": c.decision,
                          "listing_id": c.listing_id} for c in sorted(candidates, key=lambda c: c.sort_key())]
    out["evidence_version"] = "daily-intelligence/1"
    return out


def feed_view(device_id: str, market: str = "US", limit: int = 30) -> dict[str, Any]:
    """News & filings feed from merged snapshot stories, ranked, deduped."""
    from .leads import merge_provider_news, social_status_board
    items: list[dict[str, Any]] = []
    for s in latest_snapshots(market, 7):
        for n in (s.get("news") or []):
            if isinstance(n, dict):
                items.append({**n, "symbol": s.get("symbol")})
    merged = merge_provider_news(items, limit=limit)
    return {"market": market, "stories": merged["items"],
            "stories_before_truncate": merged["stories_before_truncate"],
            "input_items": merged["input_items"],
            "social_sources": social_status_board(),
            "coverage_note": "Feed covers tracked snapshot names only; not whole-market coverage.",
            "generated_at_utc": datetime.now(timezone.utc).isoformat()}
