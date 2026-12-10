import numpy as np
from app.indicators import calculate_indicators, latest_indicators


def test_indicators_create_expected_columns(history):
    result = calculate_indicators(history)
    for column in ["RSI_14", "MACD", "MACD_SIGNAL", "BB_UPPER", "BB_LOWER",
                   "SMA_20", "SMA_50", "SMA_200", "ADX_14", "ATR_14", "VOLUME_RATIO"]:
        assert column in result.columns
    latest = latest_indicators(result)
    assert 0 <= latest["rsi_14"] <= 100
    assert latest["atr_14"] > 0
    assert latest["close"] > 0


def test_indicators_do_not_rewrite_past_values(history):
    baseline = calculate_indicators(history)
    changed = history.copy()
    changed.iloc[-1, changed.columns.get_loc("Close")] *= 1.4
    altered = calculate_indicators(changed)
    # Earlier rolling values should be independent of a future bar.
    assert np.isclose(baseline.iloc[-3]["RSI_14"], altered.iloc[-3]["RSI_14"], equal_nan=True)
    assert np.isclose(baseline.iloc[-3]["SMA_20"], altered.iloc[-3]["SMA_20"], equal_nan=True)



def test_extended_indicators_and_breakout_fields_are_available(history):
    result = calculate_indicators(history)
    expected = [
        "VWAP_20", "STOCH_K", "STOCH_D", "SUPERTREND_10_3",
        "ICHIMOKU_TENKAN", "ICHIMOKU_KIJUN", "ICHIMOKU_SPAN_A",
        "ICHIMOKU_SPAN_B", "OBV", "PIVOT", "PIVOT_R1", "PIVOT_S1",
        "BB_SQUEEZE", "BREAKOUT_UP", "BREAKOUT_DOWN", "BREAKOUT_CONFIDENCE",
    ]
    for column in expected:
        assert column in result.columns
    latest = latest_indicators(result)
    assert 0 <= latest["breakout_confidence"] <= 100
    assert isinstance(latest["bb_squeeze"], bool)
    assert isinstance(latest["breakout_up"], bool)
    assert isinstance(latest["breakout_down"], bool)
    assert latest["obv"] is not None
    assert latest["chart_pattern"] in {"none", "symmetrical_triangle", "ascending_triangle", "descending_triangle", "parallel_channel", "bull_flag_candidate", "bear_flag_candidate"}
    assert 0 <= latest["pattern_strength"] <= 100


def test_breakout_levels_exclude_the_current_bar(history):
    result = calculate_indicators(history)
    expected_resistance = history["High"].shift(1).rolling(20, min_periods=10).max().iloc[-1]
    expected_support = history["Low"].shift(1).rolling(20, min_periods=10).min().iloc[-1]
    assert np.isclose(result["BREAKOUT_LEVEL"].iloc[-1], expected_resistance, equal_nan=True)
    assert np.isclose(result["BREAKDOWN_LEVEL"].iloc[-1], expected_support, equal_nan=True)
