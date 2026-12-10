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

from .analysis import build_analysis, normalize_thresholds, normalize_weights
from .config import CACHE_TTL_SECONDS, SCAN_THROTTLE_SECONDS
from .db import cache_get, cache_set, db_session, save_snapshot
from .providers import DataUnavailable, ProviderHub
from .universes import UNIVERSES

log = logging.getLogger("stockscope.service")
HUB = ProviderHub()
DEFAULT_DEVICE = "local"
MARKETS = ("US", "CA")
CA_SUFFIXES = (".TO", ".V", ".CN", ".NE")
CURRENCY_BY_MARKET = {"US": "USD", "CA": "CAD"}
BASE_CURRENCY = "CAD"


# ---------------------------------------------------------------- symbols
def normalize_symbol(symbol: str, market: str = "US") -> str:
    value = re.sub(r"\s+", "", symbol.upper())
    if not re.fullmatch(r"[A-Z0-9.^=_&-]{1,20}", value):
        raise ValueError("Invalid ticker symbol")
    market = market.upper()
    if market not in MARKETS:
        raise ValueError("Market must be US or CA")
    if market == "CA" and not value.endswith(CA_SUFFIXES) and not value.startswith("^") and "=" not in value:
        # Yahoo writes Canadian share classes with a hyphen (RCI-B.TO); accept RCI.B or RCI-B.
        return value.replace(".", "-") + ".TO"
    return value


def display_symbol(symbol: str, market: str) -> str:
    # Hide the default TSX suffix; keep .V/.CN/.NE so other Canadian listings remain distinct.
    return symbol.removesuffix(".TO") if market == "CA" else symbol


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
    note = "Curated starter basket of liquid constituents; not guaranteed to match the current index membership"
    return UNIVERSES[key]["symbols"], note


# ---------------------------------------------------------------- analysis
def _weights_key(weights, thresholds) -> str:
    return hashlib.md5(json.dumps([weights, thresholds], sort_keys=True).encode()).hexdigest()[:10]


def analyze_stock(symbol: str, market: str = "US", weights: dict[str, float] | None = None,
                  persist: bool = True, thresholds: dict[str, float] | None = None,
                  use_cache: bool = True) -> dict[str, Any]:
    market = market.upper()
    normalized = normalize_symbol(symbol, market)
    normalize_weights(weights)           # validates numeric input
    normalize_thresholds(thresholds)     # raises ValueError on bad config
    ckey = f"analysis:{normalized}:{_weights_key(weights, thresholds)}"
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
    sentiment = HUB.sentiment_summary(normalized, news)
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
    result["quote"] = quote
    result["generated_at_utc"] = datetime.now(timezone.utc).isoformat()
    result["peer_comparison"] = peer_comparison(result, normalized)
    summary = HUB.write_research_summary(result)
    if summary:
        result["summary"], result["summary_method"] = summary, "Claude-generated from supplied research data"
    else:
        result["summary_method"] = "Rule-based (optional Claude summary not configured)"
    cache_set(ckey, result, 120)
    if persist:
        save_snapshot(result["symbol"], market, _compact(result))
        evaluate_alerts_for(result["symbol"], market, result)
    return result


def _compact(a: dict[str, Any]) -> dict[str, Any]:
    """Snapshots keep everything except the heavy chart/news payloads."""
    return {k: v for k, v in a.items() if k not in ("chart", "news")}


def peer_comparison(result: dict[str, Any], normalized: str, limit: int = 4) -> list[dict[str, Any]]:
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
    if len(rows) < limit and sector:
        rows.extend(_universe_peers(result, rows, limit - len(rows)))
    return rows


def _universe_peers(result: dict[str, Any], have: list[dict[str, Any]], need: int) -> list[dict[str, Any]]:
    """Find same-sector peers by profiling the first liquid members of the market's starter universe (bounded time)."""
    from concurrent.futures import ThreadPoolExecutor, as_completed
    from .universes import UNIVERSES
    uni = "SP500" if result["market"] == "US" else "TSX60"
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
                out.append({"symbol": sym.replace(".NS", ""), "sector": f.get("sector"), "market_cap": f.get("market_cap"), "pe": f.get("pe"),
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
    return [dict(r) for r in rows]


def add_watchlist(symbol: str, market: str = "US", device_id: str = DEFAULT_DEVICE) -> dict[str, Any]:
    market = market.upper()
    sym = display_symbol(normalize_symbol(symbol, market), market)
    with db_session() as conn:
        n = conn.execute("SELECT COUNT(*) AS c FROM watchlist WHERE device_id=?", (device_id,)).fetchone()["c"]
        if n >= 100:
            raise ValueError("Watchlist limit (100) reached")
        conn.execute("INSERT OR IGNORE INTO watchlist(device_id,symbol,market,added_at) VALUES(?,?,?,?)",
                     (device_id, sym, market, time.time()))
    return {"symbol": sym, "market": market}


def remove_watchlist(symbol: str, market: str = "US", device_id: str = DEFAULT_DEVICE) -> bool:
    sym = display_symbol(normalize_symbol(symbol, market), market.upper())
    with db_session() as conn:
        cur = conn.execute("DELETE FROM watchlist WHERE device_id=? AND symbol=? AND market=?", (device_id, sym, market.upper()))
    return cur.rowcount > 0


def watchlist_with_quotes(device_id: str, market: str | None = None) -> list[dict[str, Any]]:
    out = []
    snaps = {(s["symbol"], s["market"]): s for s in latest_snapshots(None)}
    for item in get_watchlist(device_id, market):
        row = dict(item)
        try:
            row["quote"] = HUB.get_quote(normalize_symbol(item["symbol"], item["market"]))
        except Exception as exc:
            row["quote"] = {"price": None, "delay_label": "Quote unavailable", "error": str(exc)[:100]}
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
            out.append(p)
        except json.JSONDecodeError:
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
    q, ind, f = a.get("quote") or {}, a.get("indicators") or {}, a.get("fundamentals") or {}
    return {"symbol": a["symbol"], "market": a["market"], "name": a.get("name"), "sector": a.get("sector"),
            "price": a.get("price"), "currency": a.get("currency"), "change_pct": q.get("change_pct"),
            "score": a.get("score"), "verdict": a.get("verdict"), "confidence": a.get("confidence"),
            "risk_level": a.get("risk_level"), "horizon": a.get("horizon"), "dimensions": a.get("dimensions"),
            "market_cap": f.get("market_cap"), "cap_band": _cap_band(f.get("market_cap")),
            "volume": ind.get("volume"), "revenue_growth": f.get("revenue_growth"),
            "data_status": q.get("data_status"), "snapshot_at": a.get("snapshot_at"), "signal_valid": a.get("signal_valid")}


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
    return {"market": market, "count": len(out), "universe_size": len(rows), "sectors": sectors,
            "sort": key, "results": out[: int(filters.get("limit", 100))],
            "note": ("Results come from StockScope's latest scans (up to 14 days old). Run or wait for a scan to refresh. "
                     "Stocks missing a field are excluded when you filter on that field.")}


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
            return analyze_stock(sym, market, weights, use_cache=False), None
        except Exception as exc:
            log.warning("Scan failed for %s (%s): %s", sym, market, exc)
            return None, {"symbol": sym, "error": str(exc)[:200]}

    with ThreadPoolExecutor(max_workers=workers) as ex:
        for res, err in ex.map(one, uniq):
            (results if res else errors).append(res or err)
    results.sort(key=lambda x: x["score"] if x["score"] is not None else -1, reverse=True)
    return {"market": market, "scanned": len(results), "failed": len(errors), "results": results, "errors": errors}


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
        with db_session() as conn:
            conn.execute("INSERT INTO scan_runs(universe,market,status,started_at,requested) VALUES(?,?,?,?,?)",
                         (label, market, "running", time.time(), len(syms)))
            run_id = conn.execute("SELECT last_insert_rowid() AS i").fetchone()["i"]
        try:
            res = scan_symbols(syms, market, throttle=SCAN_THROTTLE_SECONDS)
            complete = res["failed"] == 0 and res["scanned"] > 0
            note = source_note + (f"; {res['failed']} failed: " + ", ".join(e["symbol"] for e in res["errors"][:8]) if res["failed"] else "")
            status = "complete" if complete else ("partial" if res["scanned"] else "failed")
            with db_session() as conn:
                conn.execute("UPDATE scan_runs SET status=?,finished_at=?,succeeded=?,failed=?,complete=?,note=? WHERE id=?",
                             (status, time.time(), res["scanned"], res["failed"], 1 if complete else 0, note, run_id))
            summaries.append({"universe": label, "status": status, "succeeded": res["scanned"], "failed": res["failed"]})
        except Exception as exc:
            with db_session() as conn:
                conn.execute("UPDATE scan_runs SET status='failed',finished_at=?,note=? WHERE id=?", (time.time(), str(exc)[:300], run_id))
            summaries.append({"universe": label, "status": "failed", "error": str(exc)[:200]})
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
    with db_session() as conn:
        latest = conn.execute("SELECT * FROM scan_runs WHERE id IN (SELECT MAX(id) FROM scan_runs GROUP BY universe) ORDER BY started_at DESC").fetchall()
    return {"runs": [dict(r) for r in latest], "running": sorted(_running.keys())}


def prune_snapshots(days: int = 30) -> None:
    with db_session() as conn:
        conn.execute("DELETE FROM analysis_snapshots WHERE created_at<?", (time.time() - days * 86400,))


# ---------------------------------------------------------------- portfolio
def get_portfolio(device_id: str = DEFAULT_DEVICE) -> list[dict[str, Any]]:
    with db_session() as conn:
        rows = conn.execute("SELECT * FROM portfolio_positions WHERE device_id=? ORDER BY created_at DESC", (device_id,)).fetchall()
    return [dict(r) for r in rows]


def add_position(symbol: str, market: str, quantity: float, avg_cost: float, currency: str | None = None,
                 device_id: str = DEFAULT_DEVICE) -> dict[str, Any]:
    if not (quantity > 0) or avg_cost < 0 or not math.isfinite(quantity) or not math.isfinite(avg_cost):
        raise ValueError("Quantity must be positive and average cost cannot be negative")
    market = market.upper()
    sym = display_symbol(normalize_symbol(symbol, market), market)
    cur = currency or CURRENCY_BY_MARKET.get(market, "USD")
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


def combine_totals(metrics: dict[str, Any], usd_cad: float | None) -> dict[str, Any] | None:
    """Fold USD and CAD totals into CAD; legacy/unrecognized currencies stay excluded."""
    if not metrics:
        return None
    rates: dict[str, float] = {"CAD": 1.0}
    if usd_cad and usd_cad > 0 and math.isfinite(usd_cad):
        rates["USD"] = float(usd_cad)
    invested = value = 0.0
    used, excluded = [], []
    for cur, item in metrics.items():
        rate = rates.get(cur)
        if rate is None:
            excluded.append(cur)
            continue
        invested += item["invested"] * rate
        value += item["market_value"] * rate
        used.append(cur)
    if not used:
        return None
    priced_cost = sum((metrics[c]["market_value"] - metrics[c]["unrealized_pl"]) * rates[c] for c in used)
    pl = sum(metrics[c]["unrealized_pl"] * rates[c] for c in used)
    return {
        "base_currency": BASE_CURRENCY, "usd_cad_rate": rates.get("USD"),
        "currencies_included": used, "excluded_currencies": excluded,
        "invested": round(invested, 2), "market_value": round(value, 2),
        "unrealized_pl": round(pl, 2),
        "unrealized_pl_pct": round(pl / priced_cost * 100, 2) if priced_cost else None,
    }


def _usd_cad_rate() -> tuple[float | None, str | None]:
    try:
        quote = HUB.get_quote("USDCAD=X")
        price = quote.get("price")
        return (float(price) if price else None), quote.get("as_of_utc")
    except Exception as exc:
        log.info("USD/CAD rate unavailable: %s", exc)
        return None, None


def portfolio_view(device_id: str = DEFAULT_DEVICE) -> dict[str, Any]:
    positions = get_portfolio(device_id)
    snaps = {(s["symbol"], s["market"]): s for s in latest_snapshots(None, 60)}
    enriched = []
    for p in positions:
        row = dict(p)
        try:
            q = HUB.get_quote(normalize_symbol(p["symbol"], p["market"]))
        except Exception:
            q = {}
        row["quote"] = q
        row["last_price"] = q.get("price")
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

    notes = [
        "Per-currency totals are exact. The combined CAD figure converts USD holdings at the latest USD/CAD rate (delayed), so it moves with the exchange rate.",
        "Market values use the latest available (possibly delayed) quote; see each position's quote label.",
    ]
    combined = None
    if len(metrics) > 1 or "USD" in metrics:
        rate, rate_time = _usd_cad_rate() if "USD" in metrics else (None, None)
        combined = combine_totals(metrics, rate)
        if combined is not None:
            combined["fx_as_of"] = rate_time
            if "USD" in metrics and rate is None:
                notes.append("USD/CAD rate unavailable right now; USD holdings are left out of the combined figure.")
            if combined["excluded_currencies"]:
                notes.append("Legacy positions in " + ", ".join(combined["excluded_currencies"]) +
                             " are shown separately and excluded from the combined figure.")
    return {"positions": enriched, "totals": metrics, "combined": combined, "notes": notes}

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
               "unusual_volume", "news", "earnings"}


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
                     (device_id, sym, market, kind, threshold, verdict, time.time()))
        row = conn.execute("SELECT * FROM alerts WHERE id=last_insert_rowid()").fetchone()
    return dict(row)


def get_alerts(device_id: str = DEFAULT_DEVICE) -> list[dict[str, Any]]:
    with db_session() as conn:
        return [dict(r) for r in conn.execute("SELECT * FROM alerts WHERE device_id=? ORDER BY created_at DESC", (device_id,)).fetchall()]


def remove_alert(alert_id: int, device_id: str = DEFAULT_DEVICE) -> bool:
    with db_session() as conn:
        return conn.execute("DELETE FROM alerts WHERE id=? AND device_id=?", (alert_id, device_id)).rowcount > 0


def evaluate_alert(alert: dict[str, Any], a: dict[str, Any]) -> str | None:
    """Return a human message if the alert condition holds right now, else None. Pure function."""
    kind, th = alert["kind"], alert.get("threshold")
    ind, q = a.get("indicators") or {}, a.get("quote") or {}
    price = q.get("price") or a.get("price")
    sym = a["symbol"]
    if kind == "verdict":
        v = a.get("verdict")
        if a.get("signal_valid") and (v == "Strong Buy" or (alert["verdict"] == "Buy" and v == "Buy")):
            return f"{sym} is now {v} (score {a['score']:.0f}, confidence {a['confidence']:.0f}%)."
        return None
    if kind == "price_above" and price is not None and price >= th:
        return f"{sym} is at {price:.2f}, at or above your level {th:.2f}."
    if kind == "price_below" and price is not None and price <= th:
        return f"{sym} is at {price:.2f}, at or below your level {th:.2f}."
    rsi = ind.get("rsi_14")
    if kind == "rsi_above" and rsi is not None and rsi >= th:
        return f"{sym} RSI is {rsi:.0f} (above {th:.0f})."
    if kind == "rsi_below" and rsi is not None and rsi <= th:
        return f"{sym} RSI is {rsi:.0f} (below {th:.0f})."
    if kind == "macd_cross_up" and ind.get("macd_cross_up"):
        return f"{sym} MACD crossed above its signal line recently."
    if kind == "macd_cross_down" and ind.get("macd_cross_down"):
        return f"{sym} MACD crossed below its signal line recently."
    if kind == "unusual_volume":
        vr = ind.get("volume_ratio")
        if vr is not None and vr >= (th or 2.0):
            return f"{sym} volume is {vr:.1f}x its 20-day average."
    if kind == "news":
        big = [d for d in (a.get("sentiment") or {}).get("drivers", []) if abs(d.get("impact", 0)) >= 1.5]
        if big:
            return f"{sym}: {big[0]['title'][:140]}"
    if kind == "earnings":
        ne = (a.get("fundamentals") or {}).get("next_earnings")
        if ne:
            try:
                days = (datetime.fromisoformat(ne).date() - datetime.now(timezone.utc).date()).days
                if 0 <= days <= (th or 7):
                    return f"{sym} reports earnings on {ne} ({days} day(s))."
            except ValueError:
                pass
    return None


def _notify(device_id: str, alert: dict[str, Any], message: str) -> dict[str, Any]:
    title = f"StockScope alert: {alert['symbol']}"
    with db_session() as conn:
        conn.execute("INSERT INTO notifications(device_id,alert_id,title,body,symbol,market,created_at) VALUES(?,?,?,?,?,?,?)",
                     (device_id, alert["id"], title, message, alert["symbol"], alert["market"], time.time()))
        conn.execute("UPDATE alerts SET last_triggered=? WHERE id=?", (time.time(), alert["id"]))
        token = conn.execute("SELECT fcm_token FROM devices WHERE device_id=?", (device_id,)).fetchone()
    try:
        from .fcm import send_push
        if token and token["fcm_token"]:
            send_push(token["fcm_token"], title, message)
    except Exception as exc:  # push is optional
        log.info("FCM push skipped: %s", exc)
    return {"alert_id": alert["id"], "title": title, "body": message, "symbol": alert["symbol"]}


def evaluate_alerts_for(symbol: str, market: str, analysis: dict[str, Any], cooldown_s: float = 12 * 3600) -> list[dict[str, Any]]:
    triggered = []
    with db_session() as conn:
        rows = [dict(r) for r in conn.execute("SELECT * FROM alerts WHERE symbol=? AND market=? AND enabled=1", (symbol, market)).fetchall()]
    for al in rows:
        if al["last_triggered"] and time.time() - al["last_triggered"] < cooldown_s:
            continue
        msg = evaluate_alert(al, analysis)
        if msg:
            triggered.append(_notify(al["device_id"], al, msg))
    return triggered


def check_alerts(device_id: str) -> list[dict[str, Any]]:
    """Evaluate all of one device's alerts against fresh analysis; returns newly triggered notifications."""
    fired = []
    seen: dict[tuple[str, str], dict[str, Any]] = {}
    for al in get_alerts(device_id):
        if not al["enabled"] or (al["last_triggered"] and time.time() - al["last_triggered"] < 12 * 3600):
            continue
        key = (al["symbol"], al["market"])
        try:
            if key not in seen:
                seen[key] = analyze_stock(al["symbol"] if al["market"] == "US" else al["symbol"], al["market"], persist=False)
            msg = evaluate_alert(al, seen[key])
            if msg:
                fired.append(_notify(device_id, al, msg))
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
    idx_syms = [("SPY", "S&P 500 (SPY ETF)"), ("QQQ", "NASDAQ 100 (QQQ ETF)"), ("^VIX", "VIX")] if market == "US" else \
        [("^GSPTSE", "S&P/TSX Composite"), ("XIU.TO", "S&P/TSX 60 (XIU ETF)"), ("^VIX", "VIX")]
               [("^NSEI", "Nifty 50"), ("^BSESN", "Sensex")]
    indices = []
    for sym, label in idx_syms:
        try:
            q = HUB.get_quote(sym)
            indices.append({"symbol": sym, "label": label, **{k: q.get(k) for k in (
                "price", "change", "change_pct", "as_of_utc", "market_session", "delay_label", "data_status", "provider", "currency")}})
        except Exception as exc:
            indices.append({"symbol": sym, "label": label, "price": None, "delay_label": "Unavailable", "error": str(exc)[:80]})
    snaps = [summarize(s) for s in latest_snapshots(market, 7)]
    opps = sorted([s for s in snaps if s["verdict"] in ("Strong Buy", "Buy") and s["signal_valid"]],
                  key=lambda s: (s["score"] or 0) * (s["confidence"] or 0), reverse=True)[:8]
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
    return {"market": market, "indices": indices, "top_opportunities": opps, "movers": movers,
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
        items, _ = HUB.get_news("^GSPTSE" if market == "CA" else "SPY", 14)
    except Exception:
        items = []
    from .sentiment import keyword_sentiment
    sent = keyword_sentiment(items)
    out = {"items": sent.get("items", [])[:10], "sentiment": {k: sent.get(k) for k in ("score", "label", "method")}}
    cache_set(key, out, 900)
    return out
