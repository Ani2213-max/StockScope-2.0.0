"""Transparent CA/US scanner. Weights are published in every result;
ranking is a deterministic function of bar-derived factors only, so any
rank can be re-derived by hand from the breakdown."""
from __future__ import annotations

from typing import Any, Callable, Sequence

from .core import Bar, DataState, technical_snapshot, validate_ticker

CA_UNIVERSE = ["SHOP.TO", "RY.TO", "TD.TO", "BMO.TO", "BNS.TO", "CM.TO", "ENB.TO",
               "TRP.TO", "CNR.TO", "CP.TO", "BN.TO", "ATD.TO", "CSU.TO", "WCN.TO",
               "MFC.TO", "SLF.TO", "BCE.TO", "T.TO", "SU.TO", "CNQ.TO", "ABX.TO",
               "AEM.TO", "NTR.TO", "L.TO", "DOL.TO", "QSR.TO", "FTS.TO", "EMA.TO",
               "GIB-A.TO", "OTEX.TO"]
US_UNIVERSE = ["AAPL", "MSFT", "NVDA", "AMZN", "GOOGL", "META", "TSLA", "AVGO",
               "JPM", "V", "MA", "UNH", "XOM", "COST", "HD", "PG", "JNJ", "WMT",
               "NFLX", "CRM", "AMD", "ORCL", "BAC", "CVX", "ABBV", "KO", "PEP",
               "MRK", "ADBE", "CSCO"]
# GIB-A.TO uses a hyphen class suffix; validate_ticker allows single-letter
# class suffixes, and Yahoo accepts GIB-A.TO. Keep as-is.

WEIGHTS = {"trend": 0.30, "momentum_20d": 0.20, "relative_volume": 0.10,
           "rsi_health": 0.15, "extension_penalty": 0.15, "liquidity": 0.10}


def score_bars(ticker: str, bars: Sequence[Bar]) -> dict[str, Any]:
    snap = technical_snapshot(bars)
    if snap.get("state") != "ok" or snap.get("bars", 0) < 60:
        return {"ticker": ticker, "state": DataState.UNAVAILABLE.value, "score": None,
                "reason": f"only {snap.get('bars', 0)} bars (<60 needed)"}
    price = snap["price"]
    trend = 0.0
    if snap.get("sma50"):
        trend += 50 if price > snap["sma50"] else -50
    if snap.get("sma200"):
        trend += 50 if price > snap["sma200"] else -50
    momentum = max(-100.0, min(100.0, (snap.get("ret_20d_pct") or 0) * 4))
    ratio = snap.get("vol_ratio_20d") or 1.0
    rel_vol = max(-50.0, min(80.0, (ratio - 1) * 60)) * (1 if (snap.get("ret_5d_pct") or 0) >= 0 else -1)
    rsi = snap.get("rsi14") or 50
    rsi_health = 60 if 50 <= rsi <= 68 else 20 if 42 <= rsi < 50 else -40 if rsi > 75 else -15
    dist = snap.get("dist_sma50_pct") or 0
    extension = -70 if dist > 18 else -35 if dist > 12 else 10 if 0 <= dist <= 8 else -10
    dollar_vol = (snap.get("avg_volume_20d") or 0) * price
    liquidity = 80 if dollar_vol >= 20e6 else 40 if dollar_vol >= 2e6 else -20 if dollar_vol >= 2e5 else -70
    factors = {"trend": trend, "momentum_20d": round(momentum, 1),
               "relative_volume": round(rel_vol, 1), "rsi_health": rsi_health,
               "extension_penalty": extension, "liquidity": liquidity}
    score = sum(factors[k] * WEIGHTS[k] for k in WEIGHTS)
    return {"ticker": ticker, "state": DataState.OK.value, "score": round(score, 2),
            "price": round(price, 2), "last_bar": snap.get("last_date"),
            "factors": factors, "weights": dict(WEIGHTS),
            "rsi14": round(rsi, 1), "ret_20d_pct": snap.get("ret_20d_pct"),
            "formula": "score = sum(factor * weight); factors in -100..100"}


def scan(market: str, fetch_bars: Callable[[str], Sequence[Bar] | None],
         universe: list[str] | None = None, limit: int = 20,
         min_score: float | None = None) -> dict[str, Any]:
    market = market.upper()
    if market not in ("CA", "US"):
        raise ValueError("market must be CA or US")
    tickers = universe or (CA_UNIVERSE if market == "CA" else US_UNIVERSE)
    rows, unavailable = [], []
    for raw in tickers:
        t = validate_ticker(raw)
        try:
            bars = fetch_bars(t)
        except Exception as exc:  # one bad ticker never sinks the scan
            unavailable.append({"ticker": t, "state": "unavailable", "reason": str(exc)[:160]})
            continue
        if not bars:
            unavailable.append({"ticker": t, "state": "unavailable", "reason": "no bars"})
            continue
        row = score_bars(t, bars)
        (rows if row["score"] is not None else unavailable).append(row)
    rows.sort(key=lambda r: -r["score"])
    if min_score is not None:
        rows = [r for r in rows if r["score"] >= min_score]
    for i, row in enumerate(rows):
        row["rank"] = i + 1
    return {"market": market, "weights": dict(WEIGHTS),
            "ranked": rows[:limit], "unavailable": unavailable,
            "scanned": len(tickers), "ranked_count": len(rows),
            "note": "Transparent factor ranking; not a recommendation by itself."}
