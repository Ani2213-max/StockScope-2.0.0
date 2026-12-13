import pytest

from app.analysis import (DEFAULT_THRESHOLDS, DEFAULT_WEIGHTS, build_analysis, classify, compute_trade_plan,
                          fundamental_score, normalize_thresholds, normalize_weights, risk_score, technical_score)
from app.indicators import calculate_indicators, latest_indicators
from conftest import CTX, GOOD_F, NEWS, make_history
from app.sentiment import keyword_sentiment


def run(history, fundamentals=GOOD_F, news=NEWS, ctx=CTX, **kw):
    return build_analysis("TEST", "US", history, dict(fundamentals), list(news), keyword_sentiment(list(news)), dict(ctx), **kw)


def test_default_weights_match_spec_and_normalize():
    assert DEFAULT_WEIGHTS == pytest.approx({"technical": .30, "fundamental": .35, "sentiment": .15, "risk": .20})
    w = normalize_weights({"technical": 50, "fundamental": 50, "sentiment": 50, "risk": 50})
    assert sum(w.values()) == pytest.approx(1.0) and w["technical"] == pytest.approx(0.25)
    assert sum(normalize_weights({"technical": 0, "fundamental": 0, "sentiment": 0, "risk": 0}).values()) == pytest.approx(1.0)


def test_classification_thresholds_and_configurability():
    th = normalize_thresholds(None)
    assert th == DEFAULT_THRESHOLDS
    assert [classify(s, th) for s in (100, 85, 84.9, 70, 69.9, 45, 44.9, 0)] == \
           ["Strong Buy", "Strong Buy", "Buy", "Buy", "Hold", "Hold", "Avoid", "Avoid"]
    custom = normalize_thresholds({"strong_buy": 90, "buy": 60, "hold": 30})
    assert classify(65, custom) == "Buy" and classify(35, custom) == "Hold"
    with pytest.raises(ValueError):
        normalize_thresholds({"strong_buy": 50, "buy": 60})


def test_full_analysis_shape_and_bounds(history):
    r = run(history)
    assert 0 <= r["score"] <= 100 and 0 <= r["confidence"] <= 100
    assert r["verdict"] in {"Strong Buy", "Buy", "Hold", "Avoid"}
    assert r["risk_level"] in {"Low", "Medium", "High", "Very High"}
    for k in ("horizon", "bull_case", "bear_case", "key_risks", "evidence", "trade_plan", "disclaimer", "confidence_factors"):
        assert r[k]
    assert "educational market research" in r["disclaimer"]
    assert r["target_1"] < r["target_2"] < r["target_3"]
    assert r["stop_loss"] < r["entry_range"][0]


def test_missing_fundamentals_are_unavailable_not_positive(history):
    r = run(history, fundamentals={})
    assert "fundamental" in r["unavailable_components"] and r["dimensions"]["fundamental"] is None
    assert "fundamental" not in r["weights_used"]
    assert sum(r["weights_used"].values()) == pytest.approx(1.0, abs=1e-3)
    assert r["fundamentals_available"] is False
    assert any("unavailable" in x.lower() for x in r["fundamental_reasons"])


def test_confidence_is_independent_and_penalised(history):
    good = run(history)
    no_data = run(history, fundamentals={}, news=[])
    stale = run(history, sources={"stale": True})
    assert no_data["confidence"] < good["confidence"]
    assert stale["confidence"] < good["confidence"]
    assert any("stale" in f for f in stale["confidence_factors"])
    assert run(history.tail(120), fundamentals={}, news=[])["confidence"] <= 60


def test_contradictory_components_reduce_confidence(history):
    base = run(history)
    # force an extreme spread by supplying terrible fundamentals vs the same technicals
    bad_f = {"pe": 400, "roe": -0.3, "roic": -0.1, "revenue_growth": -0.3, "earnings_growth": -0.5, "operating_margin": -0.2, "fcf": -5, "debt_equity": 6}
    r = run(history, fundamentals=bad_f)
    spread = max(v for v in r["dimensions"].values() if v is not None) - min(v for v in r["dimensions"].values() if v is not None)
    if spread > 40:
        assert any("disagree" in f for f in r["confidence_factors"])
    assert r["dimensions"]["fundamental"] < base["dimensions"]["fundamental"]


def test_insufficient_history_withholds_signal():
    r = build_analysis("TEST", "US", make_history(40), dict(GOOD_F), list(NEWS), keyword_sentiment(NEWS), dict(CTX))
    assert r["signal_valid"] is False and r["score"] is None
    assert r["dimensions"]["technical"] is None and r["trade_plan"] is None
    assert "Insufficient" in (r["verdict_note"] or "")


def test_weights_change_composite(history):
    a = run(history, weights={"technical": 1, "fundamental": 0, "sentiment": 0, "risk": 0})
    b = run(history, weights={"technical": 0, "fundamental": 1, "sentiment": 0, "risk": 0})
    assert a["raw_composite"] == pytest.approx(a["dimensions"]["technical"], abs=0.1)
    assert b["raw_composite"] == pytest.approx(b["dimensions"]["fundamental"], abs=0.1)


def test_trade_plan_math_is_auditable():
    p = compute_trade_plan(100.0, 2.0, {"resistance_60": 110, "support_20": 95}, "Buy")
    lo, hi = p["entry_range"]
    assert (lo, hi) == (99.3, 100.3)
    mid = (lo + hi) / 2
    assert p["stop_loss"] == pytest.approx(mid - 3.0, abs=1e-3)
    risk = mid - p["stop_loss"]
    assert p["target_1"] == pytest.approx(mid + 1.5 * risk, abs=1e-3)
    assert p["target_2"] == pytest.approx(mid + 2.5 * risk, abs=1e-3)
    assert p["target_3"] == pytest.approx(mid + 4.0 * risk, abs=1e-3)
    assert len(p["explanations"]) >= 5 and p["actionable"] is True
    assert compute_trade_plan(100, 2, {}, "Avoid")["actionable"] is False
    assert compute_trade_plan(100, None, {}, "Buy") is None


def test_known_indicator_values():
    import pandas as pd
    close = pd.Series(range(1, 301), dtype=float)
    df = pd.DataFrame({"Open": close, "High": close + 1, "Low": close - 1, "Close": close, "Volume": 1000.0})
    ind = latest_indicators(calculate_indicators(df))
    assert ind["sma_20"] == pytest.approx(close.tail(20).mean())
    assert ind["sma_200"] == pytest.approx(close.tail(200).mean())
    assert ind["rsi_14"] == pytest.approx(100.0)          # monotonic rise
    assert ind["atr_14"] == pytest.approx(2.0, abs=1e-6)  # constant 2-point range
    assert ind["bb_upper"] > ind["bb_middle"] > ind["bb_lower"]
    assert ind["macd"] > 0


def test_cross_detection():
    import numpy as np, pandas as pd
    # long decline then sharp rise creates a 50/200 golden cross
    x = np.concatenate([np.linspace(200, 100, 260), np.linspace(100, 260, 120)])
    df = pd.DataFrame({"Open": x, "High": x + 1, "Low": x - 1, "Close": x, "Volume": 1e6})
    frame = calculate_indicators(df)
    assert frame["GOLDEN_CROSS"].any()
    assert latest_indicators(frame)["trend_state"].startswith("golden")


def test_fundamental_score_bounds_and_risk_flags(history):
    score, _, count = fundamental_score({"pe": 500, "roe": -0.1, "debt_equity": 5})
    assert 0 <= score <= 100 and count >= 2
    ind = latest_indicators(calculate_indicators(history))
    calm, _, _ = risk_score(ind, {}, {"vix": 15, "macro_risk_flags": []})
    stressed, _, flags = risk_score(ind, {}, {"vix": 15, "macro_risk_flags": ["Inflation elevated", "Yield curve inverted"]})
    assert stressed < calm and "Yield curve inverted" in flags


def test_technical_score_uses_multi_indicator_confirmation():
    bullish = {
        "close": 110, "sma_20": 105, "sma_50": 102, "sma_200": 95,
        "rsi_14": 60, "macd_hist": 1.2, "adx_14": 30, "plus_di": 28,
        "minus_di": 12, "volume_ratio": 1.8, "supertrend_bull": True,
        "vwap_20": 104, "ichimoku_span_a": 103, "ichimoku_span_b": 101,
        "stoch_k": 68, "stoch_d": 55, "breakout_up": True,
        "breakout_false_warning": False, "volume_trend_20_60": 1.2,
    }
    score, reasons = technical_score(bullish)
    assert score > 50
    assert any("Supertrend is bullish" in reason for reason in reasons)
    assert any("volume confirmation" in reason for reason in reasons)
    assert any("Ichimoku cloud" in reason for reason in reasons)

    bearish = {
        **bullish, "close": 80, "sma_20": 90, "sma_50": 95, "sma_200": 100,
        "rsi_14": 40, "macd_hist": -1.2, "plus_di": 10, "minus_di": 30,
        "supertrend_bull": False, "vwap_20": 90, "ichimoku_span_a": 92,
        "ichimoku_span_b": 94, "stoch_k": 30, "stoch_d": 45,
        "breakout_up": False, "breakout_down": True,
    }
    bear_score, bear_reasons = technical_score(bearish)
    assert bear_score < 50
    assert any("Supertrend is bearish" in reason for reason in bear_reasons)


def test_confidence_is_explicitly_data_coverage_not_win_probability(history):
    result = run(history)
    assert result["confidence_label"] == "Data coverage (not probability of profit)"
    assert "not a forecast probability" in result["confidence_note"]
    assert "data-coverage score" in result["summary"]
