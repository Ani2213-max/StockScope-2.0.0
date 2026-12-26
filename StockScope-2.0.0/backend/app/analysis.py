from __future__ import annotations

import math

import pandas as pd
from typing import Any

from .indicators import calculate_indicators, latest_indicators


def _parse_kv(text: str, default: dict) -> dict:
    out = dict(default)
    for part in (text or "").split(","):
        if "=" in part:
            k, v = part.split("=", 1)
            try:
                out[k.strip()] = float(v)
            except ValueError:
                pass
    return out


DEFAULT_WEIGHTS = {"technical": 0.30, "fundamental": 0.35, "sentiment": 0.15, "risk": 0.20}
DEFAULT_THRESHOLDS = {"strong_buy": 85.0, "buy": 70.0, "hold": 45.0}
try:  # operator-configurable defaults (percent points in env)
    from .config import DEFAULT_WEIGHTS_ENV, VERDICT_THRESHOLDS_ENV
    _w = _parse_kv(DEFAULT_WEIGHTS_ENV, {k: v * 100 for k, v in DEFAULT_WEIGHTS.items()})
    _t = _parse_kv(VERDICT_THRESHOLDS_ENV, DEFAULT_THRESHOLDS)
    if sum(max(0, v) for v in _w.values()) > 0:
        DEFAULT_WEIGHTS = {k: max(0, _w[k]) / sum(max(0, v) for v in _w.values()) for k in DEFAULT_WEIGHTS}
    DEFAULT_THRESHOLDS = {k: _t[k] for k in DEFAULT_THRESHOLDS}
except Exception:  # pragma: no cover
    pass


def _num(value: Any) -> float | None:
    try:
        number = float(value)
        return number if math.isfinite(number) else None
    except (TypeError, ValueError):
        return None


def _clamp(value: float, low: float = 0, high: float = 100) -> float:
    return max(low, min(high, value))


def _norm_ratio(value: Any) -> float | None:
    n = _num(value)
    if n is None:
        return None
    # Financial ratios expressed as fractions in provider data; values like 18 are percent-ish.
    return n * 100 if abs(n) <= 1.5 else n


def technical_score(ind: dict[str, Any]) -> tuple[float, list[str]]:
    score, reasons = 50.0, []
    close, sma20, sma50, sma200 = (_num(ind.get(k)) for k in ("close", "sma_20", "sma_50", "sma_200"))
    rsi, macd_hist, adx = (_num(ind.get(k)) for k in ("rsi_14", "macd_hist", "adx_14"))
    vol_ratio = _num(ind.get("volume_ratio"))
    if close and sma20:
        score += 7 if close > sma20 else -5
        reasons.append("Price is above the 20-day average" if close > sma20 else "Price is below the 20-day average")
    if close and sma50:
        reasons.append("Price is above the 50-day average" if close > sma50 else "Price is below the 50-day average")
    if close and sma200:
        reasons.append("Price is above the 200-day average" if close > sma200 else "Price is below the 200-day average")
    if close and sma50:
        score += 8 if close > sma50 else -7
    if close and sma200:
        score += 10 if close > sma200 else -10
    if sma50 and sma200:
        score += 6 if sma50 > sma200 else -6
    if rsi is not None:
        if 52 <= rsi <= 68:
            score += 9
            reasons.append("RSI shows positive momentum without an extreme reading")
        elif 45 <= rsi < 52:
            score += 3
        elif 68 < rsi <= 75:
            score += 1
            reasons.append("Momentum is strong but getting stretched")
        elif rsi > 75:
            score -= 7
            reasons.append("RSI is overbought")
        elif rsi < 30:
            score += 2
            reasons.append("RSI is oversold; a reversal is not confirmed")
        else:
            score -= 5
    if macd_hist is not None:
        score += 8 if macd_hist > 0 else -6
        reasons.append("MACD histogram is positive" if macd_hist > 0 else "MACD histogram is negative")
    if ind.get("macd_cross_up"):
        reasons.append("MACD crossed above its signal line recently, a bullish momentum clue that needs confirmation")
    elif ind.get("macd_cross_down"):
        reasons.append("MACD crossed below its signal line recently, a bearish momentum clue that needs confirmation")

    # Additional confirmations use small, capped adjustments to avoid letting
    # correlated indicators dominate the composite score.
    supertrend = ind.get("supertrend_bull")
    if supertrend is not None:
        score += 3 if supertrend else -3
        reasons.append("Supertrend is bullish" if supertrend else "Supertrend is bearish")

    vwap = _num(ind.get("vwap_20"))
    if close is not None and vwap is not None:
        score += 2 if close > vwap else -2
        reasons.append("Price is above the rolling VWAP proxy" if close > vwap else "Price is below the rolling VWAP proxy")

    span_a, span_b = _num(ind.get("ichimoku_span_a")), _num(ind.get("ichimoku_span_b"))
    if close is not None and span_a is not None and span_b is not None:
        cloud_top, cloud_bottom = max(span_a, span_b), min(span_a, span_b)
        if close > cloud_top:
            score += 3
            reasons.append("Price is above the Ichimoku cloud")
        elif close < cloud_bottom:
            score -= 3
            reasons.append("Price is below the Ichimoku cloud")

    stoch_k, stoch_d = _num(ind.get("stoch_k")), _num(ind.get("stoch_d"))
    if stoch_k is not None and stoch_d is not None:
        if stoch_k > stoch_d and stoch_k < 80:
            score += 2
            reasons.append("Stochastic momentum is positive without an extreme reading")
        elif stoch_k < stoch_d and stoch_k > 20:
            score -= 2
            reasons.append("Stochastic momentum is weakening")

    if ind.get("breakout_up"):
        if (vol_ratio or 0) >= 1.2 and not ind.get("breakout_false_warning"):
            score += 5
            reasons.append("Price broke above its prior 20-session range with volume confirmation")
        else:
            score += 1
            reasons.append("A possible upside breakout lacks strong volume confirmation")
    if ind.get("breakout_down"):
        if (vol_ratio or 0) >= 1.2 and not ind.get("breakout_false_warning"):
            score -= 5
            reasons.append("Price broke below its prior 20-session range with volume confirmation")
        else:
            score -= 1
            reasons.append("A possible downside breakdown lacks strong volume confirmation")

    volume_trend = _num(ind.get("volume_trend_20_60"))
    if volume_trend is not None:
        if volume_trend >= 1.15:
            score += 2 if (macd_hist or 0) > 0 else -1
        elif volume_trend <= 0.85:
            score -= 1
    if adx is not None:
        if adx >= 25:
            score += 5 if (_num(ind.get("plus_di")) or 0) > (_num(ind.get("minus_di")) or 0) else -4
        elif adx < 15:
            score -= 1
    if vol_ratio is not None and vol_ratio >= 1.5:
        score += 3 if (macd_hist or 0) > 0 else -2
    rs = _num(ind.get("relative_strength_3m"))
    if rs is not None:
        score += 4 if rs > 3 else -4 if rs < -3 else 0
        reasons.append(f"Relative strength vs benchmark over ~3 months: {rs:+.1f} pts")
    if ind.get("golden_cross"):
        score += 5
        reasons.append("A 50/200-day golden cross was detected")
    if ind.get("death_cross"):
        score -= 6
        reasons.append("A 50/200-day death cross was detected")
    return _clamp(score), reasons


def fundamental_score(f: dict[str, Any]) -> tuple[float, list[str], int]:
    score, reasons, available = 50.0, [], 0
    def add(value: Any, good: bool, bad: bool, weight: float, good_text: str = "", bad_text: str = "") -> None:
        nonlocal score, available
        n = _num(value)
        if n is None:
            return
        available += 1
        score += weight if good else -weight if bad else 0
        if good and good_text:
            reasons.append(good_text)
        elif bad and bad_text:
            reasons.append(bad_text)

    pe = _num(f.get("pe"))
    add(pe, pe is not None and 0 < pe <= 28, pe is not None and (pe > 55 or pe <= 0), 6, "Valuation P/E is not extreme", "P/E valuation is elevated or earnings are negative")
    peg = _num(f.get("peg"))
    add(peg, peg is not None and 0 < peg <= 1.8, peg is not None and (peg > 3.0 or peg <= 0), 5, "PEG ratio is reasonably priced", "PEG ratio is elevated")
    pb = _num(f.get("pb"))
    add(pb, pb is not None and 0 < pb <= 5, pb is not None and (pb > 12 or pb <= 0), 3)
    roe = _norm_ratio(f.get("roe"))
    add(roe, roe is not None and roe >= 15, roe is not None and roe < 5, 6, "Return on equity is strong", "Return on equity is weak")
    roic = _norm_ratio(f.get("roic"))
    add(roic, roic is not None and roic >= 10, roic is not None and roic < 4, 7, "ROIC indicates efficient capital use", "ROIC is low")
    debt = _num(f.get("debt_equity"))
    # yfinance reports debt/equity as percent; FMP may report a ratio.
    debt_ratio = debt / 100 if debt is not None and debt > 10 else debt
    add(debt_ratio, debt_ratio is not None and debt_ratio < 0.8, debt_ratio is not None and debt_ratio > 2.0, 6, "Balance-sheet leverage is moderate", "Balance-sheet leverage is high")
    rev = _norm_ratio(f.get("revenue_growth"))
    add(rev, rev is not None and rev >= 8, rev is not None and rev < -5, 6, "Revenue growth is positive", "Revenue is contracting")
    eps = _norm_ratio(f.get("earnings_growth"))
    add(eps, eps is not None and eps >= 8, eps is not None and eps < -10, 5, "Earnings growth is positive", "Earnings growth is negative")
    margin = _norm_ratio(f.get("operating_margin"))
    add(margin, margin is not None and margin >= 15, margin is not None and margin < 0, 5, "Operating margin is healthy", "Operating margin is negative")
    fcf = _num(f.get("fcf"))
    add(fcf, fcf > 0 if fcf is not None else False, fcf < 0 if fcf is not None else False, 4,
        "Free cash flow is positive", "Free cash flow is negative")
    div_yield = _norm_ratio(f.get("dividend_yield"))
    payout = _norm_ratio(f.get("payout_ratio"))
    if div_yield is not None:
        available += 1
        if div_yield > 0 and (payout is None or payout <= 80):
            score += 2
            reasons.append("Dividend payout appears covered by earnings where data is available")
        elif payout is not None and payout > 100:
            score -= 3
            reasons.append("Dividend payout ratio may be difficult to sustain")
    return _clamp(score), reasons, available


def risk_score(ind: dict[str, Any], f: dict[str, Any], context: dict[str, Any]) -> tuple[float, str, list[str]]:
    score, flags = 75.0, []
    atr_pct = _num(ind.get("atr_pct"))
    if atr_pct is not None:
        if atr_pct > 6:
            score -= 24
            flags.append("Very high daily volatility (ATR as % of price)")
        elif atr_pct > 4:
            score -= 15
            flags.append("High daily volatility")
        elif atr_pct > 2.5:
            score -= 7
        else:
            score += 3
    beta = _num(f.get("beta"))
    if beta is not None:
        if beta > 1.8:
            score -= 15
            flags.append("High market sensitivity (beta)")
        elif beta > 1.3:
            score -= 8
        elif beta < 0.7:
            score += 3
    debt = _num(f.get("debt_equity"))
    if debt is not None:
        debt_ratio = debt / 100 if debt > 10 else debt
        if debt_ratio > 2.0:
            score -= 12
            flags.append("High debt-to-equity ratio")
    macro_flags = context.get("macro_risk_flags") or []
    if macro_flags:
        score -= min(8, 2 * len(macro_flags))
        flags.extend(macro_flags)
    vix = _num(context.get("vix"))
    if vix is not None and vix >= 30:
        score -= 10
        flags.append("Market volatility (VIX) is elevated")
    elif vix is not None and vix >= 22:
        score -= 4
    score = _clamp(score)
    atr_risk = atr_pct or 0
    if score < 40 or atr_risk > 6:
        level = "Very High"
    elif score < 58 or atr_risk > 4:
        level = "High"
    elif score < 76 or atr_risk > 2.5:
        level = "Medium"
    else:
        level = "Low"
    return score, level, flags


INDICATOR_EXPLAINERS = {
    "rsi_14": "RSI (14): momentum oscillator from 0 to 100. Above 70 is often called overbought, below 30 oversold. In strong trends it can stay extreme for a long time.",
    "macd": "MACD compares the 12-day and 26-day exponential averages; its signal line is a 9-day average of MACD. MACD crossing above the signal line is a bullish momentum clue; crossing below is bearish. The clue is more convincing when MACD is above or below zero and price trend, volume and ADX agree. Crosses lag and can whipsaw in sideways markets; they are not probabilities.",
    "bollinger": "Bollinger Bands: 20-day average plus/minus 2 standard deviations. Price near the upper band shows strength or stretch; narrow bands often precede larger moves.",
    "sma": "SMA 20/50/200: simple moving averages of closing price. Price above a rising average indicates an uptrend over that window.",
    "ema": "EMA 20/50/200: exponential averages that weight recent prices more, so they react faster than SMAs.",
    "adx_14": "ADX (14): trend strength, not direction. Below 20 is a weak or ranging trend; above 25 is a firm trend. +DI vs -DI gives direction.",
    "atr_14": "ATR (14): average true range, the typical daily price movement. StockScope uses it to size stop-losses and targets.",
    "volume_ratio": "Volume ratio: today's volume divided by the 20-day average. Above 1.5 is unusual activity; it confirms or questions a price move.",
    "support_resistance": "Support/resistance: lowest low and highest high over 20 and 60 sessions. These are historical reference zones, not guarantees.",
    "cross": "Golden cross: 50-day average crosses above the 200-day. Death cross: it crosses below. Both are lagging, slow signals.",
    "relative_strength_3m": "Relative strength: the stock's ~3-month return minus its market benchmark (SPY for US, XIC for Canada). Positive means it has outperformed.",
}

SCORE_NOTE = ("Scores are analytical signals from rules applied to available data. A high score is not a probability of profit.")


def normalize_weights(weights: dict[str, float] | None) -> dict[str, float]:
    provided = {**DEFAULT_WEIGHTS, **{k: v for k, v in (weights or {}).items() if v is not None}}
    clean = {k: max(0.0, float(provided.get(k, 0))) for k in DEFAULT_WEIGHTS}
    total = sum(clean.values())
    if total <= 0:
        return DEFAULT_WEIGHTS.copy()
    return {k: v / total for k, v in clean.items()}


_normalized_weights = normalize_weights


def normalize_thresholds(th: dict[str, float] | None) -> dict[str, float]:
    out = {**DEFAULT_THRESHOLDS, **{k: float(v) for k, v in (th or {}).items() if v is not None and k in DEFAULT_THRESHOLDS}}
    if not (0 < out["hold"] < out["buy"] < out["strong_buy"] <= 100):
        raise ValueError("Thresholds must satisfy 0 < hold < buy < strong_buy <= 100")
    return out


def classify(score: float, th: dict[str, float]) -> str:
    if score >= th["strong_buy"]:
        return "Strong Buy"
    if score >= th["buy"]:
        return "Buy"
    if score >= th["hold"]:
        return "Hold"
    return "Avoid"


def compute_trade_plan(price: float | None, atr: float | None, ind: dict[str, Any], verdict: str) -> dict[str, Any] | None:
    """A research reference. Entry eligibility requires separate, dated evidence."""
    support = _num(ind.get("support_20"))
    resistance = _num(ind.get("resistance_20")) or _num(ind.get("resistance_60"))
    if not price or not atr or atr <= 0 or not support or not resistance or resistance <= support:
        return None
    entry_lo = round(support, 4)
    entry_hi = round(support + min(atr / 2, (resistance - support) / 4), 4)
    midpoint = (entry_lo + entry_hi) / 2
    stop = round(max(0, support - atr / 2), 4)
    risk = midpoint - stop
    targets = [round(midpoint + f * (resistance - midpoint), 4) for f in (0.5, 0.75, 1)]
    if risk <= 0 or not midpoint < targets[0] < targets[1] < targets[2]:
        return None
    return {"entry_range": [entry_lo, entry_hi], "stop_loss": stop,
            **{f"target_{i}": t for i, t in enumerate(targets, 1)},
            "risk_per_share": round(risk, 4),
            "risk_reward": {f"t{i}": round((t-midpoint)/risk, 2) for i, t in enumerate(targets, 1)},
            "explanations": [
                f"ATR(14) is {atr:.2f}, the recent typical daily range.",
                f"Anchor at 20-session support {support:.2f}.",
                "Watch up to half an ATR above support, capped at one quarter of the range.",
                f"Stop reference {stop:.2f} is half an ATR below support. Gaps can cost more.",
                f"Mark 50%, 75% and 100% of the distance from the midpoint to resistance {resistance:.2f}.",
            ], "actionable": False, "note": "Illustrative price levels before costs. Wait for a confirmed setup."}


def build_analysis(symbol: str, market: str, history, fundamentals: dict[str, Any],
                   news: list[dict[str, Any]], sentiment: dict[str, Any],
                   context: dict[str, Any], weights: dict[str, float] | None = None,
                   sources: dict[str, Any] | None = None, quote: dict[str, Any] | None = None,
                   thresholds: dict[str, float] | None = None,
                   benchmark_history=None) -> dict[str, Any]:
    th = normalize_thresholds(thresholds)
    frame = calculate_indicators(history)
    ind = latest_indicators(frame)
    bars = int(ind.get("bars") or len(frame))
    ind["volume_ratio_partial_day"] = False
    qsess = (quote or {}).get("market_session")
    if qsess == "Open" and len(frame) > 21:
        # Today's bar is incomplete: use the last completed session for volume comparisons.
        prev_vr = frame["VOLUME_RATIO"].iloc[-2]
        ind["volume_ratio"] = float(prev_vr) if pd.notna(prev_vr) else None
        ind["volume_ratio_partial_day"] = True
    if benchmark_history is not None and len(frame) >= 64:
        try:
            bclose = benchmark_history["Close"].astype(float).dropna()
            if len(bclose) >= 64:
                ind["relative_strength_3m"] = float((frame["Close"].iloc[-1] / frame["Close"].iloc[-64] - 1) * 100
                                                    - (bclose.iloc[-1] / bclose.iloc[-64] - 1) * 100)
        except Exception:
            pass
    if ind.get("relative_strength_3m") is None:
        ind["relative_strength_3m"] = None
    # --- availability of each component -----------------------------------
    signal_valid = bars >= 60
    tech, tech_reasons = technical_score(ind) if signal_valid else (None, ["Fewer than 60 daily bars: technical signals withheld."])
    fund, fund_reasons, fund_cov = fundamental_score(fundamentals)
    fund_ok = fund_cov >= 3
    if not fund_ok:
        fund_reasons = ["Fundamental data unavailable or too sparse (<3 metrics); excluded from the score, not assumed positive."]
    sent_val = _num(sentiment.get("score"))
    sent_ok = bool(news) and sent_val is not None
    risk, risk_level, risk_flags = risk_score(ind, fundamentals, context)
    risk_ok = _num(ind.get("atr_pct")) is not None
    comps = {"technical": tech if signal_valid else None, "fundamental": fund if fund_ok else None,
             "sentiment": sent_val if sent_ok else None, "risk": risk if risk_ok else None}
    w = normalize_weights(weights)
    avail = {k: v for k, v in comps.items() if v is not None}
    unavailable = [k for k, v in comps.items() if v is None]
    wsum = sum(w[k] for k in avail)
    if wsum <= 0 or not signal_valid:
        composite = None
    else:
        composite = sum(avail[k] * w[k] for k in avail) / wsum
    weights_used = {k: round(w[k] / wsum, 4) for k in avail} if wsum > 0 else {}

    regime = context.get("regime", "Unknown")
    adjusted = composite
    regime_adj = 0
    if composite is not None:
        regime_adj = -4 if regime == "Bear" else 2 if regime == "Bull" else 0
        adjusted = _clamp(composite + regime_adj)

    # --- confidence (independent of score) --------------------------------
    price_cov = min(1.0, bars / 252)
    fund_cov_ratio = min(1.0, fund_cov / 11)
    news_cov = min(1.0, len(news) / 5)
    macro_cov = 0.0 if regime == "Unknown" else 1.0
    coverage = 0.50 * price_cov + 0.30 * fund_cov_ratio + 0.10 * news_cov + 0.10 * macro_cov
    conf = 100 * coverage
    factors = [f"Data coverage {coverage * 100:.0f}% (history {bars} bars, {fund_cov}/11 fundamentals, {len(news)} headlines, macro {'ok' if macro_cov else 'unavailable'})"]
    stale_history = bool((sources or {}).get("stale"))
    q = quote or {}
    if stale_history:
        conf -= 20; factors.append("-20: price history is stale")
    if q.get("price") is not None and q.get("data_status") in ("stale",):
        conf -= 12; factors.append("-12: quote is stale")
    elif q.get("price") is None:
        conf -= 8; factors.append("-8: no usable quote")
    if len(avail) >= 2:
        spread = max(avail.values()) - min(avail.values())
        if spread > 40:
            pen = min(15, (spread - 40) * 0.5)
            conf -= pen; factors.append(f"-{pen:.0f}: components disagree (spread {spread:.0f} pts)")
    if unavailable:
        factors.append("Unavailable components: " + ", ".join(unavailable))
    conf = _clamp(conf, 5, 90)
    if bars < 200:
        conf = min(conf, 60); factors.append("Capped at 60: under 200 bars of history")
    confidence = round(conf, 1)

    # --- verdict -----------------------------------------------------------
    verdict_note = None
    if adjusted is None:
        verdict, adjusted_score = "Hold", None
        verdict_note = "Insufficient data to generate a signal. Showing Hold as a neutral placeholder."
    else:
        adjusted_score = round(adjusted, 2)
        verdict = classify(adjusted, th)
        if verdict == "Strong Buy" and confidence < 55:
            verdict, verdict_note = "Buy", "Downgraded from Strong Buy because confidence is below 55%."
        elif verdict == "Buy" and confidence < 40:
            verdict, verdict_note = "Hold", "Downgraded from Buy because confidence is below 40%."
    # --- trade plan --------------------------------------------------------
    price = _num(q.get("price")) or _num(ind.get("close"))
    atr = _num(ind.get("atr_14"))
    plan = compute_trade_plan(price, atr, ind, verdict) if signal_valid else None
    horizon = "Not determined"
    if adjusted is not None:
        horizon = "6–18 months" if verdict in ("Strong Buy", "Buy") and (fund or 0) >= 60 and fund_ok else "1–6 months"
        if risk_level in ("High", "Very High"):
            horizon = "1–3 months (elevated risk)"
    # --- scenarios & evidence ---------------------------------------------
    bull = (tech_reasons[:2] if signal_valid else []) + (fund_reasons[:2] if fund_ok else [])
    bull = bull or ["Upside depends on future earnings, valuation and market conditions."]
    bear_f = [x for x in (fund_reasons if fund_ok else []) if any(t in x.lower() for t in ("weak", "negative", "high", "elevated", "contract", "low"))][:2]
    bear = risk_flags[:2] + bear_f or ["A weaker market, valuation compression or an earnings miss could invalidate the thesis."]
    key_risks = list(dict.fromkeys(risk_flags + list(sentiment.get("flags", []))))
    if unavailable:
        key_risks.append("Missing data: " + ", ".join(unavailable))
    key_risks = key_risks or ["Company-specific and broad market risks remain; review the next earnings release."]
    bull_scenario = bear_scenario = None
    if plan and price:
        bull_scenario = (f"Bull: momentum and fundamentals hold; price could work toward Target 2 {plan['target_2']:.2f} "
                         f"({(plan['target_2'] / price - 1) * 100:+.1f}%). Drivers: " + "; ".join(bull[:2]) + ".")
        bear_scenario = (f"Bear: support fails and price reaches the stop {plan['stop_loss']:.2f} "
                         f"({(plan['stop_loss'] / price - 1) * 100:+.1f}%). Drivers: " + "; ".join(bear[:2]) + ".")
    evidence = []
    for t in tech_reasons if signal_valid else []:
        evidence.append({"category": "Technical", "text": t})
    for t in fund_reasons:
        evidence.append({"category": "Fundamental", "text": t})
    for t in (sentiment.get("bull_points") or [])[:2] + (sentiment.get("bear_points") or [])[:2]:
        evidence.append({"category": "News", "text": str(t)})
    if sentiment.get("flags"):
        evidence.append({"category": "News", "text": "Headline themes detected: " + ", ".join(sentiment["flags"])})
    evidence.append({"category": "Market", "text": f"Market regime: {regime}; VIX {context.get('vix') if context.get('vix') is not None else 'unavailable'}"})
    regime_txt = regime.lower()
    label = (verdict.lower() if adjusted is not None else "neutral (insufficient data)")
    summary = (f"{symbol} is rated {label}" + (f" with a composite score of {adjusted_score:.0f}/100 and " if adjusted is not None else " with ")
               + f"{confidence:.0f}% data-coverage score. Market regime: {regime_txt}. This is a rule-based analytical signal, not a prediction or advice.")
    dims = {k: (round(v, 1) if v is not None else None) for k, v in comps.items()}
    result = {
        "symbol": symbol, "market": market, "name": fundamentals.get("name") or symbol,
        "sector": fundamentals.get("sector"), "industry": fundamentals.get("industry"),
        "currency": (q.get("currency") or fundamentals.get("currency") or ("CAD" if market == "CA" else "USD")),
        "price": price, "score": adjusted_score, "raw_composite": round(composite, 2) if composite is not None else None,
        "verdict": verdict, "verdict_note": verdict_note, "signal_valid": signal_valid and adjusted is not None,
        "confidence": confidence, "confidence_factors": factors,
        "confidence_label": "Data coverage (not probability of profit)",
        "confidence_note": "This score measures the availability and consistency of inputs. It is not a forecast probability, win rate, or guarantee.",
        "risk_level": risk_level,
        "horizon": horizon, "dimensions": dims, "unavailable_components": unavailable,
        "weights": {k: round(v, 4) for k, v in w.items()}, "weights_used": weights_used, "thresholds": th,
        "regime_adjustment": regime_adj,
        "trade_plan": plan,
        "entry_range": plan["entry_range"] if plan else None, "stop_loss": plan["stop_loss"] if plan else None,
        "target_1": plan["target_1"] if plan else None, "target_2": plan["target_2"] if plan else None,
        "target_3": plan["target_3"] if plan else None,
        "bull_case": bull, "bear_case": bear, "bull_scenario": bull_scenario, "bear_scenario": bear_scenario,
        "key_risks": key_risks, "evidence": evidence,
        "technical_reasons": tech_reasons, "fundamental_reasons": fund_reasons,
        "sentiment": sentiment, "news": news[:10], "indicators": ind,
        "fundamentals": fundamentals, "fundamentals_available": fund_ok,
        "market_context": context, "sources": sources or {},
        "data_coverage": round(coverage * 100, 1), "summary": summary, "score_note": SCORE_NOTE,
        "disclaimer": DISCLAIMER,
    }
    rows = []
    for index, row in frame.tail(520).iterrows():
        rows.append({
            "date": str(index)[:10], "open": _num(row.get("Open")), "high": _num(row.get("High")),
            "low": _num(row.get("Low")), "close": _num(row.get("Close")), "volume": _num(row.get("Volume")),
            "sma20": _num(row.get("SMA_20")), "sma50": _num(row.get("SMA_50")), "sma200": _num(row.get("SMA_200")),
            "ema20": _num(row.get("EMA_20")), "bbUpper": _num(row.get("BB_UPPER")), "bbLower": _num(row.get("BB_LOWER")),
            "rsi": _num(row.get("RSI_14")), "macd": _num(row.get("MACD")), "macdSignal": _num(row.get("MACD_SIGNAL")),
        })
    from .eligibility import session
    last = session(market)["last_session"]
    completed = [row for row in rows if last and row["date"] <= last]
    if len(completed) >= 21:
        recent = completed[-21:-1]
        result["completed_bar"] = dict(completed[-1], avg_volume=sum(x["volume"] or 0 for x in recent)/20
                                      if all(x["volume"] is not None for x in recent) else None)
        high = max((row["high"] or 0 for row in completed[-252:]), default=0)
        ind["high_52w"] = high if len(completed) >= 250 and high else None
        ind["below_high_pct"] = round((1-price/high)*100, 2) if ind["high_52w"] and price else None
        ind["extension_atr"] = round((price - ind["sma_20"])/atr, 2) if price and atr and ind.get("sma_20") else None
    result["chart"] = rows
    return result


DISCLAIMER = ("StockScope provides educational market research and analytical signals. It does not provide guaranteed predictions "
              "or personalized financial advice. Market data may be delayed or incomplete. Investing involves risk, including possible loss of principal.")
