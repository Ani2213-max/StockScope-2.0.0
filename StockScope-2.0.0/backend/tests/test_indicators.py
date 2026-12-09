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
