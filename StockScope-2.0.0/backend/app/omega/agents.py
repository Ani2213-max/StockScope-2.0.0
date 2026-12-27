"""12 deterministic specialist agents + Director.

No LLM, no randomness: same evidence in -> same structured verdict out.
Each agent returns score (-100..+100 or None=unavailable), confidence,
weight, honest state and evidence lines. The Critical Review agent's job
is to attack the emerging verdict; the Director must surface dissent and
coverage, and a strong critical challenge caps conviction downstream.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any

from .core import DataState


@dataclass
class AgentView:
    name: str
    score: float | None          # -100..100; None = unavailable (not zero)
    confidence: float            # 0..1
    weight: float
    state: str
    evidence: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _clamp(v: float, lo: float = -100.0, hi: float = 100.0) -> float:
    return max(lo, min(hi, v))


def _state_for(score: float | None) -> str:
    if score is None:
        return DataState.UNAVAILABLE.value
    if abs(score) < 8:
        return DataState.NEUTRAL.value
    return DataState.NEGATIVE.value if score < 0 else DataState.POSITIVE.value


def _view(name: str, score: float | None, conf: float, weight: float,
          evidence: list[str]) -> AgentView:
    s = None if score is None else round(_clamp(score), 1)
    return AgentView(name, s, round(max(0.0, min(1.0, conf)), 3), weight,
                     _state_for(s), evidence)


# ------------------------------------------------------------------ agents
def agent_technical(ctx: dict[str, Any]) -> AgentView:
    snap = ctx.get("snapshot") or {}
    if snap.get("state") != "ok" or snap.get("price") is None:
        return _view("Technical", None, 0.0, 1.4, ["No usable bars; technical view unavailable."])
    price, ev, score = snap["price"], [], 0.0
    for label, key, pts in (("SMA50", "sma50", 18), ("SMA200", "sma200", 22)):
        v = snap.get(key)
        if v:
            above = price > v
            score += pts if above else -pts
            ev.append(f"Price {'above' if above else 'below'} {label} ({v:.2f}).")
    rsi = snap.get("rsi14")
    if rsi is not None:
        if rsi >= 75:
            score -= 18; ev.append(f"RSI {rsi:.0f}: overbought, chase risk.")
        elif rsi >= 55:
            score += 10; ev.append(f"RSI {rsi:.0f}: healthy momentum.")
        elif rsi <= 30:
            score += 6; ev.append(f"RSI {rsi:.0f}: oversold; bounce possible, knife risk.")
        elif rsi < 45:
            score -= 8; ev.append(f"RSI {rsi:.0f}: weak momentum.")
        else:
            ev.append(f"RSI {rsi:.0f}: neutral.")
    if snap.get("macd") is not None and snap.get("macd_signal") is not None:
        bull = snap["macd"] > snap["macd_signal"]
        score += 10 if bull else -10
        ev.append(f"MACD {'above' if bull else 'below'} signal.")
    ret20 = snap.get("ret_20d_pct")
    if ret20 is not None:
        score += _clamp(ret20 * 1.2, -20, 20)
        ev.append(f"20-session return {ret20:+.1f}%.")
    dist200 = snap.get("dist_sma200_pct")
    if dist200 is not None and dist200 > 35:
        score -= 15; ev.append(f"{dist200:.0f}% above SMA200: extended.")
    bars = snap.get("bars", 0)
    return _view("Technical", score, 0.9 if bars >= 200 else 0.6 if bars >= 60 else 0.35,
                 1.4, ev)


def agent_valuation(ctx: dict[str, Any]) -> AgentView:
    f = ctx.get("fundamentals") or {}
    price = (ctx.get("snapshot") or {}).get("price")
    ev, score, used = [], 0.0, 0
    eps = (f.get("eps_diluted") or {}).get("value")
    if eps and price:
        pe = price / eps if eps > 0 else None
        if pe is None:
            score -= 25; ev.append("Negative diluted EPS; P/E not meaningful.")
        elif pe < 15:
            score += 25; ev.append(f"P/E ~{pe:.1f} on filed diluted EPS: inexpensive.")
        elif pe < 28:
            score += 8; ev.append(f"P/E ~{pe:.1f}: reasonable.")
        elif pe < 45:
            score -= 12; ev.append(f"P/E ~{pe:.1f}: priced for growth.")
        else:
            score -= 28; ev.append(f"P/E ~{pe:.1f}: demanding; little margin for disappointment.")
        used += 1
    fcf = (f.get("free_cash_flow") or {}).get("value")
    shares = (f.get("shares_outstanding") or {}).get("value")
    if fcf is not None and shares and price:
        fcf_yield = fcf / (price * shares) * 100
        score += _clamp(fcf_yield * 4, -20, 25)
        ev.append(f"FCF yield ~{fcf_yield:.1f}% (filed FCF / market value).")
        used += 1
    if not used:
        return _view("Valuation", None, 0.0, 1.1,
                     ["No filed EPS/FCF available (non-SEC issuer or missing XBRL); "
                      "valuation unavailable, not assumed cheap or expensive."])
    return _view("Valuation", score, 0.55 + 0.2 * used, 1.1, ev)


def agent_quality(ctx: dict[str, Any]) -> AgentView:
    f = ctx.get("fundamentals") or {}
    ev, score, used = [], 0.0, 0
    roe = f.get("roe_approx")
    if roe is not None:
        score += _clamp(roe * 120, -25, 30)
        ev.append(f"ROE approx {roe * 100:.1f}% from filed net income/equity.")
        used += 1
    de = f.get("debt_to_equity_approx")
    if de is not None:
        score += 12 if de < 0.8 else 0 if de < 1.8 else -18
        ev.append(f"Liabilities/equity approx {de:.2f}.")
        used += 1
    ni = (f.get("net_income") or {}).get("value")
    if ni is not None:
        score += 12 if ni > 0 else -20
        ev.append(f"Net income {'positive' if ni > 0 else 'negative'} in latest filed period.")
        used += 1
    if not used:
        return _view("Quality", None, 0.0, 1.0, ["Filed fundamentals unavailable."])
    return _view("Quality", score, 0.5 + 0.15 * used, 1.0, ev)


def agent_smart_money(ctx: dict[str, Any]) -> AgentView:
    findings = [f for f in ctx.get("findings", [])
                if f.get("kind") in ("insider_buy", "insider_sell", "insider_cluster_buy",
                                     "activist_13d", "passive_13g", "institutional_13f")]
    if not findings:
        if ctx.get("sec_state") == DataState.UNAVAILABLE.value:
            return _view("SmartMoney", None, 0.0, 1.2,
                         ["SEC EDGAR unavailable (e.g. rate-threshold 403); smart-money "
                          "evidence not measured -- unavailable, not neutral."])
        state_note = ("No insider/13D/13G filings in the fetched window. Absence of "
                      "filings is neutral information, not a sell signal.")
        v = _view("SmartMoney", 0.0, 0.35, 1.2, [state_note])
        v.state = DataState.NEUTRAL.value
        return v
    total = sum(f.get("weighted_impact", 0) for f in findings)
    ev = [f["title"] for f in findings[:5]]
    if any(f["kind"] == "institutional_13f" for f in findings):
        ev.append("13F context is delayed (<=45 days after quarter-end); not current positioning.")
    return _view("SmartMoney", total * 110, 0.85, 1.2, ev)


def agent_catalyst(ctx: dict[str, Any]) -> AgentView:
    findings = [f for f in ctx.get("findings", [])
                if f.get("kind") in ("filing_8k", "periodic_report")]
    if not findings:
        return _view("Catalyst", None, 0.0, 0.9,
                     ["No recent 8-K/periodic filings fetched; catalyst view unavailable."])
    total = sum(f.get("weighted_impact", 0) for f in findings)
    return _view("Catalyst", total * 100, 0.8, 0.9, [f["title"] for f in findings[:5]])


def agent_sentiment(ctx: dict[str, Any]) -> AgentView:
    s = ctx.get("sentiment") or {}
    pct = s.get("bullish_pct_of_tagged")
    if pct is None:
        return _view("Sentiment", None, 0.0, 0.5,
                     ["No tagged StockTwits sentiment; unavailable (Reddit/X have no free feed)."])
    # Crowded extremes are contrarian-dampened, not chased.
    raw = (pct - 50) * 1.2
    if pct >= 85:
        raw = 15.0
    elif pct <= 15:
        raw = -10.0
    return _view("Sentiment", raw, 0.35, 0.5,
                 [f"StockTwits {pct:.0f}% bullish of tagged (rumor-grade, low weight)."])


def agent_macro_sector(ctx: dict[str, Any]) -> AgentView:
    findings = [f for f in ctx.get("findings", []) if f.get("kind", "").startswith("macro_")]
    rel = ctx.get("sector_relative") or {}
    ev, score, used = [], 0.0, 0
    for f in findings:
        score += f.get("weighted_impact", 0) * 60
        ev.append(f["title"]); used += 1
    if rel.get("excess_pct") is not None:
        score += _clamp(rel["excess_pct"] * 2.5, -25, 25)
        ev.append(f"Excess vs sector/benchmark {rel['excess_pct']:+.1f}% over "
                  f"{rel.get('window_sessions', 20)} sessions.")
        used += 1
    if not used:
        return _view("MacroSector", None, 0.0, 0.8, ["Macro/sector inputs unavailable."])
    return _view("MacroSector", score, 0.6, 0.8, ev)


def agent_volume_liquidity(ctx: dict[str, Any]) -> AgentView:
    snap = ctx.get("snapshot") or {}
    if snap.get("avg_volume_20d") is None:
        return _view("VolumeLiquidity", None, 0.0, 0.8, ["Volume history unavailable."])
    ev, score = [], 0.0
    avg_vol, price = snap["avg_volume_20d"], snap.get("price") or 0
    dollar_vol = avg_vol * price
    if dollar_vol >= 50_000_000:
        score += 15; ev.append(f"Deep liquidity (~${dollar_vol/1e6:.0f}M/day).")
    elif dollar_vol >= 5_000_000:
        score += 5; ev.append(f"Adequate liquidity (~${dollar_vol/1e6:.1f}M/day).")
    elif dollar_vol >= 500_000:
        score -= 10; ev.append(f"Thin liquidity (~${dollar_vol/1e6:.2f}M/day); wider spreads.")
    else:
        score -= 30; ev.append(f"Very thin liquidity (~${dollar_vol:,.0f}/day); exit risk.")
    ratio = snap.get("vol_ratio_20d")
    if ratio:
        ret5 = snap.get("ret_5d_pct") or 0
        if ratio >= 1.8 and ret5 > 0:
            score += 15; ev.append(f"Volume {ratio:.1f}x average on strength.")
        elif ratio >= 1.8 and ret5 < 0:
            score -= 18; ev.append(f"Volume {ratio:.1f}x average on weakness (distribution risk).")
        elif ratio < 0.6:
            ev.append(f"Volume {ratio:.1f}x average: quiet tape.")
    return _view("VolumeLiquidity", score, 0.8, 0.8, ev)


def agent_earnings(ctx: dict[str, Any]) -> AgentView:
    e = ctx.get("earnings") or {}
    days = e.get("days_since_last_earnings")
    if days is None:
        return _view("Earnings", None, 0.0, 0.9,
                     ["Earnings timing unavailable (no earnings 8-K fetched; "
                      "estimates/next date are licensed data)."])
    if days <= 5:
        return _view("Earnings", -5, 0.6, 0.9,
                     [f"Earnings filed {days}d ago; post-earnings drift/volatility window."])
    if days >= 80:
        return _view("Earnings", -12, 0.55, 0.9,
                     [f"Last earnings {days}d ago; next report likely within weeks -- "
                      "binary-event risk for a 5-10 session hold."])
    return _view("Earnings", 5, 0.55, 0.9, [f"Last earnings {days}d ago; no imminent print inferred."])


def agent_relative(ctx: dict[str, Any]) -> AgentView:
    rel = ctx.get("benchmark_relative") or {}
    peers = ctx.get("competitors") or {}
    if rel.get("excess_pct") is None:
        return _view("RelativeStrength", None, 0.0, 0.9,
                     ["Benchmark-relative strength unavailable."])
    ev = [f"Excess vs benchmark {rel['excess_pct']:+.1f}% / {rel.get('window_sessions', 20)} sessions."]
    if peers.get("peers"):
        ev.append(f"Peers: {', '.join(peers['peers'])}.")
    return _view("RelativeStrength", _clamp(rel["excess_pct"] * 3, -45, 45), 0.75, 0.9, ev)


def agent_risk(ctx: dict[str, Any]) -> AgentView:
    snap = ctx.get("snapshot") or {}
    if snap.get("price") is None:
        return _view("Risk", None, 0.0, 1.2, ["Risk inputs unavailable."])
    ev, score = [], 0.0
    vol = snap.get("realized_vol_20d_pct")
    if vol is not None:
        if vol >= 60:
            score -= 35; ev.append(f"Realized vol {vol:.0f}% annualized: very high.")
        elif vol >= 40:
            score -= 20; ev.append(f"Realized vol {vol:.0f}%: high.")
        elif vol >= 25:
            score -= 8; ev.append(f"Realized vol {vol:.0f}%: elevated.")
        else:
            score += 10; ev.append(f"Realized vol {vol:.0f}%: contained.")
    atr_pct = snap.get("atr_pct")
    if atr_pct is not None and atr_pct >= 4:
        score -= 15; ev.append(f"ATR {atr_pct:.1f}% of price per session: stops must be wide.")
    if snap.get("high_52w") and snap["price"] >= 0.98 * snap["high_52w"]:
        ev.append("At/near 52-week high: breakout or exhaustion; no overhead supply.")
    findings = ctx.get("findings", [])
    severe = [f for f in findings if f.get("weighted_impact", 0) <= -0.4]
    if severe:
        score -= 25
        ev.append(f"Severe confirmed negative finding: {severe[0]['title']}")
    return _view("Risk", score, 0.8, 1.2, ev or ["No outsized risk flags."])


def agent_critical_review(ctx: dict[str, Any],
                          views: list[AgentView] | None = None) -> AgentView:
    """Attacks the consensus: stale data, thin coverage, extension,
    rumor-dependence, dissent, binary events, illiquidity."""
    snap = ctx.get("snapshot") or {}
    challenges: list[str] = []
    penalty = 0.0
    if ctx.get("bars_state") == DataState.STALE.value:
        challenges.append("Price bars are STALE; any verdict is provisional.")
        penalty -= 30
    if ctx.get("bars_state") == DataState.UNAVAILABLE.value:
        challenges.append("No price bars at all; there is nothing to verdict on.")
        penalty -= 60
    rsi = snap.get("rsi14")
    if rsi is not None and rsi >= 78:
        challenges.append(f"RSI {rsi:.0f}: buying here is chasing; pullback risk dominates.")
        penalty -= 22
    dist = snap.get("dist_sma50_pct")
    if dist is not None and dist > 18:
        challenges.append(f"{dist:.0f}% above SMA50: mean-reversion risk.")
        penalty -= 18
    findings = ctx.get("findings", [])
    confirmed = [f for f in findings if f.get("evidence_class") == "confirmed"]
    rumor = [f for f in findings if f.get("evidence_class") == "rumor"]
    if rumor and not confirmed:
        challenges.append("Only rumor-grade evidence supports the story; no confirmed filings.")
        penalty -= 20
    if views:
        scored = [v for v in views if v.score is not None]
        coverage = len(scored) / max(len(views), 1)
        if coverage < 0.5:
            challenges.append(f"Agent coverage only {coverage:.0%}; missing evidence could flip this.")
            penalty -= 20
        signs = [1 if v.score > 10 else -1 if v.score < -10 else 0 for v in scored]
        if signs and sum(1 for s in signs if s > 0) >= 2 and sum(1 for s in signs if s < 0) >= 2:
            challenges.append("Agents materially disagree (bullish and bearish camps both present).")
            penalty -= 12
    e = ctx.get("earnings") or {}
    if (e.get("days_since_last_earnings") or 0) >= 80:
        challenges.append("Earnings likely imminent; a 5-10 session thesis can be invalidated overnight.")
        penalty -= 12
    vol = snap.get("realized_vol_20d_pct")
    if vol is not None and vol >= 55:
        challenges.append(f"Volatility {vol:.0f}% makes position sizing, not direction, the main risk.")
        penalty -= 12
    if not challenges:
        return _view("CriticalReview", 10, 0.7, 1.0,
                     ["No material challenge found: data fresh, coverage adequate, not extended."])
    return _view("CriticalReview", penalty, 0.85, 1.0, challenges)


AGENT_FUNCS = [agent_technical, agent_valuation, agent_quality, agent_smart_money,
               agent_catalyst, agent_sentiment, agent_macro_sector,
               agent_volume_liquidity, agent_earnings, agent_relative, agent_risk]
AGENT_NAMES = ["Technical", "Valuation", "Quality", "SmartMoney", "Catalyst",
               "Sentiment", "MacroSector", "VolumeLiquidity", "Earnings",
               "RelativeStrength", "Risk", "CriticalReview"]


def run_agents(ctx: dict[str, Any]) -> dict[str, Any]:
    """11 evidence agents + CriticalReview (12th) + Director aggregation."""
    views = [fn(ctx) for fn in AGENT_FUNCS]
    critical = agent_critical_review(ctx, views)
    all_views = views + [critical]
    scored = [v for v in views if v.score is not None]
    total_weight = sum(v.weight for v in views)
    avail_weight = sum(v.weight for v in scored)
    coverage = avail_weight / total_weight if total_weight else 0.0
    if scored:
        wsum = sum(v.weight * v.confidence for v in scored)
        composite = sum(v.score * v.weight * v.confidence for v in scored) / wsum if wsum else 0.0
    else:
        composite = None
    # Critical review adjusts, never silently overrides: capped influence.
    adjusted = None
    if composite is not None:
        adjusted = _clamp(composite + max(-25.0, min(5.0, (critical.score or 0) * 0.35)))
    dissent = [v.name for v in scored
               if composite is not None and abs(composite) > 10
               and (v.score > 10) != (composite > 0) and abs(v.score) > 15]
    director = {
        "composite_score": None if composite is None else round(composite, 1),
        "adjusted_score": None if adjusted is None else round(adjusted, 1),
        "coverage_pct": round(coverage * 100, 1),
        "agents_scored": len(scored), "agents_total": 12,
        "dissenting_agents": dissent,
        "critical_challenges": critical.evidence if (critical.score or 0) < 0 else [],
        "critical_score": critical.score,
        "conviction_cap": ("low" if (critical.score or 0) <= -40 else
                           "medium" if (critical.score or 0) <= -20 else "normal"),
        "state": (DataState.UNAVAILABLE.value if composite is None else
                  DataState.NEUTRAL.value if abs(adjusted or 0) < 8 else
                  DataState.NEGATIVE.value if (adjusted or 0) < 0 else DataState.POSITIVE.value),
    }
    return {"agents": [v.to_dict() for v in all_views], "director": director}
