"""Live Command Center aggregation built only from StockScope's existing data services.

No synthetic holdings, prices, returns, win rates, or agent-completion claims are generated here.
"""
from __future__ import annotations

from decimal import Decimal
import time
import uuid
from datetime import datetime, timezone
from typing import Any

from . import decision as decision_engine
from . import service as svc, eligibility, money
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


def _num(value: Any) -> float | None:
    return float(value) if isinstance(value, (int, float)) and value == value else None


def _pct(value: Any) -> float | None:
    """Provider ratios arrive as fractions (0.12) or percents (12); normalize to percent."""
    number = _num(value)
    if number is None:
        return None
    return round(number * 100, 2) if abs(number) <= 1.5 else round(number, 2)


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
    policy = eligibility.assess(dict(analysis,market=market))
    card = analysis.get("decision_engine") if isinstance(
        analysis.get("decision_engine"), dict) else decision_engine.decide(analysis)
    currency = analysis.get("currency") or ("CAD" if market == "CA" else "USD")

    signal_status = "complete" if valid else "idle"
    signal = {
        **_envelope("signal", signal_status, confidence, generated, 1800,
                    None if valid else "Insufficient validated price history or composite inputs."),
        "ticker": analysis.get("symbol") or ticker.upper(),
        "provider_symbol": normalized,
        "market": market,
        "currency": currency,
        "listing_id": svc.listing_id(ticker,market),
        "eligibility": policy,
        "direction": "neutral",
        "verdict": verdict,
        "headline_verdict": card["verdict"],
        "decision_score": card["score"],
        "decision_engine": card,
        "score": score,
        "confidence_pct": confidence_pct,
        "entry_range": plan.get("entry_range"),
        "entry": (sum(plan["entry_range"]) / 2 if len(plan.get("entry_range") or []) == 2 else None),
        "stop": plan.get("stop_loss"),
        "target": plan.get("target_1"),
        "targets": [plan.get("target_1"), plan.get("target_2"), plan.get("target_3")],
        "rr_ratio": (plan.get("risk_reward") or {}).get("t1"),
        "risk_level": analysis.get("risk_level"),
        "data_coverage": analysis.get("data_coverage"),
        "dimensions": analysis.get("dimensions") or {},
        "weights_used": analysis.get("weights_used") or analysis.get("weights") or {},
        "quote_as_of": quote.get("as_of_utc"),
        "day_change_pct": _num(quote.get("change_pct")),
        "day_change_label": ("Current session" if quote.get("data_status") in ("realtime", "delayed")
                             and quote.get("market_session") == "Open"
                             else f"As of quote status: {quote.get('data_status') or 'unknown'}"),
        "timeframe": "position" if "month" in str(analysis.get("horizon") or "").lower() else "swing",
        # Levels are research structure only.  Nothing here is an actionable
        # entry: that requires a saved paper setup confirmed on an eligible
        # feed through setups/swing, and the strategy is unvalidated.
        "actionable": False,
        "strategy_label": eligibility.STRATEGY_LABEL,
        "risk_warnings": eligibility.risk_warnings(analysis),
        "levels_label": ("Research levels only — confirm a saved paper setup before acting."
                         if policy["eligible"] and valid else
                         f"Research levels only — not actionable: "
                         f"{policy['reason'] or 'signal not validated.'}"),
        "signal_state": ("watch" if policy["eligible"] else "research_only") if valid else None,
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
            "revenue_growth_pct": _pct(fundamentals.get("revenue_growth")),
            "earnings_growth_pct": _pct(fundamentals.get("earnings_growth")),
            "margins": {
                "gross_pct": _pct(fundamentals.get("gross_margin")),
                "operating_pct": _pct(fundamentals.get("operating_margin")),
                "net_pct": _pct(fundamentals.get("net_margin")),
            },
            "valuation": {
                "pe": _num(fundamentals.get("pe")),
                "forward_pe": _num(fundamentals.get("forward_pe")),
                "peg": _num(fundamentals.get("peg")),
                "pb": _num(fundamentals.get("pb")),
                "ev_ebitda": _num(fundamentals.get("ev_ebitda")),
                "market_cap": _num(fundamentals.get("market_cap")),
            },
            "roe_pct": _pct(fundamentals.get("roe")),
            "beta": _num(fundamentals.get("beta")),
            "dividend_yield_pct": _pct(fundamentals.get("dividend_yield")),
            "sector": fundamentals.get("sector"),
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
    target_growth = _pct(fundamentals.get("revenue_growth"))
    peer_growths = [float(p["growth_pct"]) for p in peer_rows if isinstance(p.get("growth_pct"), (int, float))]
    relative_growth = (round(target_growth - sum(peer_growths) / len(peer_growths), 2)
                       if target_growth is not None and peer_growths else None)
    peer_scores = [float(p["signal_score"]) for p in peer_rows if isinstance(p.get("signal_score"), (int, float))]
    divergence_z = None
    if isinstance(score, (int, float)) and len(peer_scores) >= 2:
        mean = sum(peer_scores) / len(peer_scores)
        variance = sum((value - mean) ** 2 for value in peer_scores) / len(peer_scores)
        if variance > 0:
            divergence_z = round((float(score) - mean) / variance ** 0.5, 2)
    if divergence_z is None:
        divergence_label = "unavailable until peer analysis scores exist"
    elif divergence_z >= 1:
        divergence_label = "scoring well above available peers"
    elif divergence_z <= -1:
        divergence_label = "scoring well below available peers"
    else:
        divergence_label = "scoring in line with available peers"
    peer_lab = {
        **_envelope("peer_lab", "complete" if peer_rows else "idle", confidence if peer_rows else 0, generated, 3600,
                    None if peer_rows else "No provider-backed peer rows were available."),
        "target": {
            "ticker": analysis.get("symbol") or ticker.upper(),
            "pe": target_pe,
            "growth_pct": target_growth,
            "signal_score": score,
        },
        "peers": peer_rows,
        "metrics": {
            "relative_pe": round(relative_pe, 3) if relative_pe is not None else None,
            "relative_growth": relative_growth,
            "peer_average_growth_pct": round(sum(peer_growths) / len(peer_growths), 2) if peer_growths else None,
            "peer_average_score": round(sum(peer_scores) / len(peer_scores), 1) if peer_scores else None,
            "signal_divergence_z": divergence_z,
            "signal_divergence_label": divergence_label,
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
    cash = money.summary(device)
    portfolio_raw = svc.portfolio_view(device)
    positions = portfolio_raw.get("positions") or []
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
    holdings_usd = Decimal(0)
    day_usd = Decimal(0)
    day_complete = bool(positions)
    positions_out = []
    for row in positions:
        cur = str(row.get("currency") or ("CAD" if row.get("market") == "CA" else "USD")).upper()
        qty = Decimal(str(row.get("quantity") or 0))
        avg_cost = float(row.get("avg_cost") or 0)
        current = row.get("last_price")
        value_native = qty * Decimal(str(current)) if isinstance(current, (int, float)) else None
        rate = Decimal(1) if cur == "USD" else Decimal(str(fx_rate)) if fx_rate else None
        value_usd = value_native / rate if value_native is not None and rate else None
        quote_row = eligibility.refresh_quote(row.get("quote") or {})
        previous = _num(quote_row.get("previous_close"))
        # Day change only from a current-session quote; last-close, stale,
        # extended-hours or unknown-delay quotes make it incomplete rather
        # than silently mixing sessions.
        if previous and previous > 0 and value_native is not None and rate \
                and quote_row.get("data_status") in ("realtime", "delayed") \
                and quote_row.get("market_session") == "Open":
            day_usd += (value_native - qty*Decimal(str(previous))) / rate
        else:
            day_complete = False
        pnl_native = row.get("unrealized_pl")
        pnl_usd = (pnl_native if cur == "USD" else float(pnl_native) / fx_rate) if pnl_native is not None and (cur == "USD" or fx_rate) else None
        if value_usd is not None:
            holdings_usd += value_usd
        positions_out.append({
            **row,
            "ticker": row.get("symbol"),
            "qty": float(qty),
            "avg_cost": f"{avg_cost:.4f}",
            "current": f"{float(current):.4f}" if isinstance(current, (int, float)) else None,
            "pnl_usd": f"{pnl_usd:.2f}" if pnl_usd is not None else None,
            "weight": None,
            "_value_usd": value_usd,
        })
    incomplete = any(
        position.get("_value_usd") is None
        for position in positions_out
    )
    if not incomplete and holdings_usd > 0:
        for position in positions_out:
            position["weight"] = round(float(position["_value_usd"] / holdings_usd), 6) if position["_value_usd"] is not None else None
    for position in positions_out:
        position.pop("_value_usd", None)

    # Attach the most recent saved analysis verdict per holding (no new provider
    # calls) so Command Center shows portfolio health, not just balances.
    snapshots_by_market: dict[str, dict[str, dict[str, Any]]] = {market: snap_by_symbol}
    for position in positions_out:
        pos_market = str(position.get("market") or "US").upper()
        if pos_market not in snapshots_by_market:
            try:
                rows = svc.latest_snapshots(pos_market, max_age_days=14)
            except Exception:
                rows = []
            snapshots_by_market[pos_market] = {
                str(row.get("symbol", "")).upper(): row for row in rows if isinstance(row, dict)
            }
        symbol = svc.display_symbol(position["ticker"],pos_market)
        snap = snapshots_by_market[pos_market].get(symbol) or {}
        if refresh:
            try:
                snap = svc.analyze_stock(symbol, pos_market, persist=False, use_cache=False,
                                         scheduled=True, peer_universe_fallback=False)
            except Exception:
                position["refresh_failed"] = True
        at = eligibility.timestamp(snap.get("generated_at_utc") or snap.get("snapshot_at"))
        position["review_age_seconds"] = round(time.time() - at) if at else None
        position["review_as_of"] = at or None
        position["review_only"] = True
        position["actionable"] = False
        position["review_stale"] = not at or not 0 <= time.time() - at <= eligibility.MAX_AGE
        position["risk_warnings"] = eligibility.risk_warnings(snap)
        snap_verdict = snap.get("verdict")
        position["verdict"] = snap_verdict
        position["score"] = _num(snap.get("score"))
        position["review_status"] = (
            "positive" if snap_verdict in ("Buy", "Strong Buy")
            else "weak" if snap_verdict == "Avoid"
            else "neutral" if snap_verdict
            else "unavailable"
        )
    priced = [position for position in positions_out if position.get("weight") is not None]
    weighted_scores = [
        (position["score"], position["weight"]) for position in priced
        if position.get("score") is not None and position.get("weight")
    ]
    portfolio_health = {
        "positive_signals": sum(1 for position in positions_out if position["review_status"] == "positive"),
        "neutral_signals": sum(1 for position in positions_out if position["review_status"] == "neutral"),
        "weak_signals": sum(1 for position in positions_out if position["review_status"] == "weak"),
        "unavailable": sum(1 for position in positions_out if position["review_status"] == "unavailable"),
        "priced_count": len(priced),
        "position_count": len(positions_out),
        "largest_position": (
            {"ticker": max(priced, key=lambda row: row["weight"])["ticker"],
             "weight": max(priced, key=lambda row: row["weight"])["weight"]}
            if priced else None
        ),
        "weighted_score": (
            round(sum(score_value * weight for score_value, weight in weighted_scores)
                  / sum(weight for _, weight in weighted_scores), 1)
            if weighted_scores else None
        ),
        "note": "Review only. Check analysis times and refresh holdings before acting.",
    }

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
        "total_usd": f"{holdings_usd:.2f}" if not incomplete and holdings_usd > 0 else None,
        "total_cad": f"{holdings_usd * Decimal(str(fx_rate)):.2f}" if fx_rate and not incomplete and holdings_usd > 0 else None,
        "cash": {"USD": cash["settled_usd"], "CAD": cash["settled_cad"]} if cash["configured"] else {"USD": None, "CAD": None},
        "free_cad": cash["free_cad"] if cash["configured"] else None,
        "reserved_cad": cash["reserved_cad"] if cash["configured"] else None,
        "incomplete": incomplete,
        "cash_weight": None,
        "day_change_pct": round(float(100 * day_usd/(holdings_usd-day_usd)),2) if day_complete and holdings_usd>day_usd else None,
        "day_change_usd": f"{day_usd:.2f}" if day_complete else None,
        "positions": positions_out,
        "health": portfolio_health,
        "alerts": portfolio_alerts,
        "totals_by_currency": portfolio_raw.get("totals") or {},
        "notes": _safe_list(portfolio_raw.get("notes"), 6) + ["Totals exclude cash. Day change uses current quantities and constant FX. Conversion is indicative only."],
        "cash_tracking": bool(cash["configured"]),
        "portfolio_scope": "saved StockScope positions only; brokerage accounts are not connected",
    }
    watch_verdicts = [str(row.get("verdict") or "") for row in watch_rows if isinstance(row, dict)]
    watchlist = {
        **_envelope("watchlist", "complete", 1.0, generated, 180),
        "tickers": [str(row.get("symbol") or "").upper() for row in watch_rows if row.get("symbol")],
        "items": watch_rows,
        "alerts": _safe_list(alert_rows, 30),
        "count": len(watch_rows),
        "summary": {
            "positive_signals": sum(1 for verdict in watch_verdicts if verdict in ("Buy", "Strong Buy")),
            "neutral_signals": sum(1 for verdict in watch_verdicts if verdict and verdict not in ("Buy", "Strong Buy", "Avoid")),
            "weak_signals": sum(1 for verdict in watch_verdicts if verdict == "Avoid"),
            "alert_count": len(alert_rows) if isinstance(alert_rows, (list, tuple)) else 0,
        },
    }

    quote_available = isinstance(quote.get("price"), (int, float)) and float(quote.get("price")) > 0
    stale = not policy["eligible"] or bool(sources.get("stale")) or quote.get("data_status") in ("stale", "last_close")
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
    warnings: list[str] = []
    if stale:
        warnings.append("Some market inputs are stale or from the last close; check quote timestamps.")
    if not valid:
        warnings.append("Signal is not validated yet; treat levels as unavailable.")
    warnings.extend(alert["message"] for alert in portfolio_alerts)
    warnings.extend(str(flag) for flag in _safe_list(context.get("macro_risk_flags"), 4))
    if portfolio_health["weak_signals"]:
        warnings.append(
            f"{portfolio_health['weak_signals']} saved holding(s) currently score Avoid in their latest analysis."
        )
    if not peer_rows:
        warnings.append("Peer comparison is unavailable for this ticker.")
    complete_agents = sum(1 for output in worker_outputs if output["status"] == "complete")
    orchestrator = {
        **_envelope("orchestrator", "complete", confidence, generated, 60),
        "health": {
            "complete_agents": complete_agents,
            "total_agents": len(worker_outputs),
            "status": "healthy" if complete_agents == len(worker_outputs) and not stale else "degraded",
        },
        "warnings": warnings[:8],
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
        # Never rename delayed/stale data "live", and never call a verified
        # realtime eligible quote merely "delayed".
        "market_feed": ("down" if not quote_available
                        else "realtime" if policy["eligible"]
                        and quote.get("data_status") == "realtime"
                        else "stale" if quote.get("data_status") in
                        ("stale", "last_close", "unknown", "unavailable", "extended_hours")
                        else "delayed"),
        "risk_engine": "ok" if valid and regime_label != "Unknown" else "degraded",
        "environment": "prod",
        "data_stale": stale,
        "quote_delay_label": quote.get("delay_label") or "Provider delay not specified",
        "generated_at": generated,
    }

    # Model-bound context is whitelist-only (coach.model_safe_context):
    # no cash, reserves, position size, pay, bills or balances, and no
    # untrusted news/summary free text.  It is not sent automatically.
    from . import coach
    ai_context = coach.model_safe_context(
        dict(analysis, market=market, eligibility=policy,
             quote=eligibility.refresh_quote(quote)))
    ai_context["name"] = analysis.get("name")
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
