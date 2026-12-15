"""Live Command Center aggregation built only from StockScope's existing data services.

No synthetic holdings, prices, returns, win rates, or agent-completion claims are generated here.
"""
from __future__ import annotations

import time
import uuid
from datetime import datetime, timezone
from typing import Any

from . import service as svc
from .config import NVIDIA_API_KEY, GEMINI_API_KEY


def _iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _envelope(agent: str, status: str, confidence: float, generated: str, stale_after_s: int,
              error: str | None = None) -> dict[str, Any]:
    out = {
        "schema_version": "1.0.0",
        "agent": agent,
        "run_id": f"{agent}-{uuid.uuid4().hex[:12]}",
        "status": status,
        "confidence": round(max(0.0, min(1.0, confidence)), 2),
        "generated_at": generated,
        "stale_after_s": stale_after_s,
    }
    if error:
        out["error"] = {"code": "SOURCE_UNAVAILABLE", "message": error[:240]}
    return out


def _volatility(vix: Any) -> str:
    try:
        value = float(vix)
    except (TypeError, ValueError):
        return "unknown"
    return "low" if value < 14 else "normal" if value < 20 else "elevated" if value < 27 else "extreme"


def _safe_list(value: Any, limit: int = 8) -> list:
    return list(value)[:limit] if isinstance(value, (list, tuple)) else []


def build_command_center(ticker: str, market: str, device: str, refresh: bool = False) -> dict[str, Any]:
    """Build one real-data snapshot for the authenticated device and selected market."""
    started = time.perf_counter()
    generated = _iso()
    market = market.upper()
    normalized = svc.normalize_symbol(ticker, market)

    # This is the same evidence-backed analysis used by StockScope's stock detail page.
    analysis = svc.analyze_stock(ticker, market, persist=False, use_cache=not refresh, peer_universe_fallback=False)
    quote = analysis.get("quote") or {}
    sources = analysis.get("sources") or {}
    indicators = analysis.get("indicators") or {}
    fundamentals = analysis.get("fundamentals") or {}
    plan = analysis.get("trade_plan") or {}
    score = analysis.get("score")
    confidence_pct = analysis.get("confidence")
    confidence = (float(confidence_pct) / 100.0) if isinstance(confidence_pct, (int, float)) else 0.0
    valid = bool(analysis.get("signal_valid")) and score is not None
    verdict = str(analysis.get("verdict") or "Insufficient data")
    is_buy = verdict in ("Buy", "Strong Buy") and valid
    currency = analysis.get("currency") or ("CAD" if market == "CA" else "USD")

    signal_status = "complete" if valid else "idle"
    signal = {
        **_envelope("signal", signal_status, confidence, generated, 1800,
                    None if valid else "Insufficient validated price history or composite inputs."),
        "ticker": analysis.get("symbol") or ticker.upper(),
        "provider_symbol": normalized,
        "market": market,
        "currency": currency,
        "direction": "long" if is_buy else "neutral",
        "verdict": verdict,
        "score": score,
        "confidence_pct": confidence_pct,
        "entry_range": plan.get("entry_range"),
        "entry": (sum(plan["entry_range"]) / 2 if len(plan.get("entry_range") or []) == 2 else None),
        "stop": plan.get("stop_loss"),
        "target": plan.get("target_1"),
        "rr_ratio": (plan.get("risk_reward") or {}).get("t1"),
        "timeframe": "position" if "month" in str(analysis.get("horizon") or "").lower() else "swing",
        "signal_state": "active" if valid else None,
        "reasoning": analysis.get("summary"),
        "signal_valid": valid,
        "quote": quote,
        "indicators": {
            key: indicators.get(key) for key in (
                "close", "rsi_14", "macd", "macd_signal", "adx_14", "atr_14",
                "sma_20", "sma_50", "sma_200", "volume_ratio", "relative_strength_3m",
                "support_20", "resistance_20"
            ) if indicators.get(key) is not None
        },
        "trade_plan_note": plan.get("note"),
    }

    # Research is grounded in the existing fundamental, news and sentiment pipeline.
    news = _safe_list(analysis.get("news"), 8)
    research_sources = []
    for category, value in (sources.items() if isinstance(sources, dict) else []):
        if isinstance(value, list):
            research_sources.extend(str(x) for x in value if x)
        elif value:
            research_sources.append(f"{category}: {value}")
    research = {
        **_envelope("research", "complete", confidence, generated, 3600),
        "ticker": analysis.get("symbol") or ticker.upper(),
        "name": analysis.get("name"),
        "summary": analysis.get("summary"),
        "fundamentals": {
            "revenue_growth_pct": (float(fundamentals["revenue_growth"]) * 100 if isinstance(fundamentals.get("revenue_growth"), (int, float)) and abs(float(fundamentals["revenue_growth"])) <= 1.5 else fundamentals.get("revenue_growth")),
            "margins": None,
            "valuation": None,
        },
        "fundamentals_raw": fundamentals,
        "fundamentals_available": bool(analysis.get("fundamentals_available")),
        "catalysts": [n.get("title") for n in news if isinstance(n, dict) and n.get("title")][:6],
        "risks": _safe_list(analysis.get("key_risks"), 8),
        "bull_case": _safe_list(analysis.get("bull_case"), 5),
        "bear_case": _safe_list(analysis.get("bear_case"), 5),
        "sentiment": analysis.get("sentiment") or {},
        "news": news,
        "sources": [
            {"title": str(n.get("title") or "Company headline"), "url": str(n.get("url") or ""),
             "published_at": str(n.get("published_at")) if n.get("published_at") else None}
            for n in news if isinstance(n, dict)
        ][:8],
        "data_sources": sorted(set(research_sources))[:16],
        "source_quality": "provider-backed; missing fields remain unavailable",
        "ai_provider_configured": bool(NVIDIA_API_KEY or GEMINI_API_KEY),
        "ai_note": "Use the stock AI chat for an on-demand NVIDIA/Gemini synthesis of this evidence." if (NVIDIA_API_KEY or GEMINI_API_KEY) else "Cloud AI is not configured; this panel uses StockScope's rule-based research.",
    }

    # Peer data comes from StockScope's provider peer list and recent saved analysis snapshots.
    snapshots = svc.latest_snapshots(market, max_age_days=14)
    snap_by_symbol = {str(row.get("symbol", "")).upper(): row for row in snapshots}
    peer_rows = []
    for peer in _safe_list(analysis.get("peer_comparison"), 6):
        if not isinstance(peer, dict):
            continue
        peer_symbol = str(peer.get("symbol") or "").upper()
        peer_snap = snap_by_symbol.get(peer_symbol) or {}
        peer_rows.append({
            "ticker": peer_symbol,
            "sector": peer.get("sector"),
            "market_cap": peer.get("market_cap"),
            "pe": peer.get("pe"),
            "growth_pct": (float(peer["revenue_growth"]) * 100 if isinstance(peer.get("revenue_growth"), (int, float)) and abs(float(peer["revenue_growth"])) <= 1.5 else peer.get("revenue_growth")),
            "signal_score": peer_snap.get("score"),
            "verdict": peer_snap.get("verdict"),
            "source": peer.get("source") or "StockScope peer provider",
        })
    target_pe = fundamentals.get("pe")
    peer_pes = [float(p["pe"]) for p in peer_rows if isinstance(p.get("pe"), (int, float)) and float(p["pe"]) > 0]
    relative_pe = (float(target_pe) / (sum(peer_pes) / len(peer_pes))) if isinstance(target_pe, (int, float)) and peer_pes else None
    peer_lab = {
        **_envelope("peer_lab", "complete" if peer_rows else "idle", confidence if peer_rows else 0, generated, 3600,
                    None if peer_rows else "No provider-backed peer rows were available."),
        "target": {
            "ticker": analysis.get("symbol") or ticker.upper(),
            "pe": target_pe,
            "growth_pct": (float(fundamentals["revenue_growth"]) * 100 if isinstance(fundamentals.get("revenue_growth"), (int, float)) and abs(float(fundamentals["revenue_growth"])) <= 1.5 else fundamentals.get("revenue_growth")),
            "signal_score": score,
        },
        "peers": peer_rows,
        "metrics": {
            "relative_pe": round(relative_pe, 3) if relative_pe is not None else None,
            "relative_growth": None,
            "signal_divergence_z": None,
            "signal_divergence_label": "unavailable until peer analysis scores exist",
        },
        "insight": (f"Target P/E is {relative_pe:.2f}x the available peer average." if relative_pe is not None else "Relative valuation is unavailable because comparable P/E data is incomplete."),
    }

    # Macro regime is derived from the same market context used by StockScope's risk model.
    context = analysis.get("market_context") or {}
    vix = context.get("vix")
    regime_label = str(context.get("regime") or "Unknown")
    regime = {
        **_envelope("regime", "complete" if regime_label != "Unknown" else "idle", confidence, generated, 1800),
        "current_regime": "risk-on" if regime_label == "Bull" else "risk-off" if regime_label == "Bear" else ("transition" if regime_label != "Unknown" else None),
        "source_regime": regime_label,
        "volatility": _volatility(vix) if vix is not None else None,
        "vix": vix,
        "breadth": context.get("breadth"),
        "indices": context.get("indices") or {},
        "macro": context.get("macro") or {},
        "macro_risk_flags": _safe_list(context.get("macro_risk_flags"), 8),
        "notes": context.get("risk_note") or "Market regime derived from available index and volatility data.",
        "unavailable": _safe_list(context.get("unavailable"), 12),
    }

    # Portfolio and watchlist are scoped to the authenticated device; never use mock holdings.
    portfolio_raw = svc.portfolio_view(device)
    positions = _safe_list(portfolio_raw.get("positions"), 40)
    watch_rows = svc.watchlist_with_quotes(device)
    alert_rows = svc.get_alerts(device)

    # USD/CAD conversion is displayed only when the FX quote is actually available.
    fx = None
    try:
        fx_quote = svc.HUB.get_quote("CAD=X")
        fx_price = fx_quote.get("price") if isinstance(fx_quote, dict) else None
        if isinstance(fx_price, (int, float)) and float(fx_price) > 0:
            fx = {"cad_per_usd": float(fx_price), "quote": fx_quote}
    except Exception:
        fx = None

    fx_rate = fx.get("cad_per_usd") if fx else None
    holdings_usd = 0.0
    positions_out = []
    for row in positions:
        cur = str(row.get("currency") or ("CAD" if row.get("market") == "CA" else "USD")).upper()
        qty = float(row.get("quantity") or 0)
        avg_cost = float(row.get("avg_cost") or 0)
        current = row.get("last_price")
        value_native = qty * float(current) if isinstance(current, (int, float)) else None
        value_usd = (value_native if cur == "USD" else value_native / fx_rate) if value_native is not None and (cur == "USD" or fx_rate) else None
        pnl_native = row.get("unrealized_pl")
        pnl_usd = (pnl_native if cur == "USD" else float(pnl_native) / fx_rate) if pnl_native is not None and (cur == "USD" or fx_rate) else None
        if value_usd is not None:
            holdings_usd += value_usd
        positions_out.append({
            **row,
            "ticker": row.get("symbol"),
            "qty": qty,
            "avg_cost": f"{avg_cost:.4f}",
            "current": f"{float(current):.4f}" if isinstance(current, (int, float)) else None,
            "pnl_usd": f"{pnl_usd:.2f}" if pnl_usd is not None else None,
            "weight": None,
            "_value_usd": value_usd,
        })
    unconverted_cad = any(
        str(position.get("currency") or "").upper() == "CAD" and position.get("_value_usd") is None
        for position in positions_out
    )
    if not unconverted_cad and holdings_usd > 0:
        for position in positions_out:
            position["weight"] = round((position["_value_usd"] or 0) / holdings_usd, 6) if position["_value_usd"] is not None else None
    for position in positions_out:
        position.pop("_value_usd", None)

    portfolio_alerts = []
    for position in positions_out:
        allocation = position.get("weight")
        if allocation is not None and allocation > 0.25:
            portfolio_alerts.append({
                "code": "CONCENTRATION", "severity": "warn", "ticker": position.get("ticker"),
                "message": f"{position.get('ticker')} is {allocation * 100:.1f}% of priced holdings."
            })
    portfolio = {
        **_envelope("portfolio", "complete" if positions else "idle", 1.0 if positions else 0.0, generated, 180,
                    None if positions else "No saved holdings. Add positions in StockScope Portfolio to populate this panel."),
        "fx_rate": fx_rate,
        "fx_as_of": (fx.get("quote") or {}).get("as_of_utc") if fx else None,
        "total_usd": f"{holdings_usd:.2f}" if not unconverted_cad and holdings_usd > 0 else None,
        "total_cad": f"{holdings_usd * fx_rate:.2f}" if fx_rate and not unconverted_cad and holdings_usd > 0 else None,
        "cash": {"USD": None, "CAD": None},
        "cash_weight": None,
        "day_change_pct": None,
        "day_change_usd": None,
        "positions": positions_out,
        "alerts": portfolio_alerts,
        "totals_by_currency": portfolio_raw.get("totals") or {},
        "notes": _safe_list(portfolio_raw.get("notes"), 6) + ["Cash balances and day P/L are not tracked; totals represent priced saved holdings only."],
        "cash_tracking": False,
        "portfolio_scope": "saved StockScope positions only; brokerage accounts are not connected",
    }
    watchlist = {
        **_envelope("watchlist", "complete", 1.0, generated, 180),
        "tickers": [str(row.get("symbol") or "").upper() for row in watch_rows if row.get("symbol")],
        "items": watch_rows,
        "alerts": _safe_list(alert_rows, 30),
        "count": len(watch_rows),
    }

    quote_available = isinstance(quote.get("price"), (int, float)) and float(quote.get("price")) > 0
    stale = bool(sources.get("stale")) or quote.get("data_status") in ("stale", "last_close")
    worker_outputs = [signal, research, peer_lab, regime, portfolio, watchlist]
    agents = []
    for output in worker_outputs:
        agents.append({
            "agent": output["agent"],
            "status": output["status"],
            "last_activity_at": output["generated_at"],
            "last_run_id": output["run_id"],
            "confidence": output["confidence"],
            "error": output.get("error"),
        })
    orchestrator = {
        **_envelope("orchestrator", "complete", confidence, generated, 60),
        "agents": agents,
        "links": [
            {"from": "orchestrator", "to": item["agent"], "kind": "hub"} for item in agents
        ] + [
            {"from": "research", "to": "signal", "kind": "data"},
            {"from": "regime", "to": "signal", "kind": "data"},
            {"from": "signal", "to": "portfolio", "kind": "data"},
            {"from": "peer_lab", "to": "research", "kind": "data"},
            {"from": "watchlist", "to": "signal", "kind": "data"},
        ],
        "data_latency_ms": round((time.perf_counter() - started) * 1000),
        "market_feed": "down" if not quote_available else "delayed",
        "risk_engine": "ok" if valid and regime_label != "Unknown" else "degraded",
        "environment": "prod",
        "data_stale": stale,
        "quote_delay_label": quote.get("delay_label") or "Provider delay not specified",
        "generated_at": generated,
    }

    # This compact context is used by the existing user-triggered AI chat, not sent automatically.
    ai_context = {
        "symbol": analysis.get("symbol"), "market": market, "name": analysis.get("name"),
        "quote": quote, "score": score, "verdict": verdict, "confidence": confidence_pct,
        "risk_level": analysis.get("risk_level"), "dimensions": analysis.get("dimensions"),
        "indicators": {k: v for k, v in indicators.items() if k in (
            "rsi_14", "macd", "macd_signal", "adx_14", "atr_14", "sma_20", "sma_50",
            "sma_200", "volume_ratio", "relative_strength_3m", "support_20", "resistance_20"
        )},
        "fundamentals": fundamentals, "sentiment": analysis.get("sentiment"),
        "news": news, "key_risks": analysis.get("key_risks"), "bull_case": analysis.get("bull_case"),
        "bear_case": analysis.get("bear_case"), "trade_plan": plan, "summary": analysis.get("summary"),
        "sources": sources,
    }
    return {
        "schema_version": "1.0.0",
        "generated_at": generated,
        "market": market,
        "ticker": analysis.get("symbol") or ticker.upper(),
        "currency": currency,
        "orchestrator": orchestrator,
        "signal": signal,
        "research": research,
        "portfolio": portfolio,
        "peer_lab": peer_lab,
        "regime": regime,
        "watchlist": watchlist,
        "fx": fx,
        "ai_available": bool(NVIDIA_API_KEY or GEMINI_API_KEY),
        "ai_context": ai_context,
        "disclaimer": analysis.get("disclaimer") or "Educational market research only. Not personalized financial advice.",
    }
