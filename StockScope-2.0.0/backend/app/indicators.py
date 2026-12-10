from __future__ import annotations

import numpy as np
import pandas as pd


REQUIRED_COLUMNS = ["Open", "High", "Low", "Close", "Volume"]


def _series(frame: pd.DataFrame, col: str) -> pd.Series:
    if col not in frame.columns:
        return pd.Series(np.nan, index=frame.index, dtype=float)
    return pd.to_numeric(frame[col], errors="coerce").astype(float)


def calculate_indicators(history: pd.DataFrame) -> pd.DataFrame:
    """Calculate common daily indicators with no forward-looking values."""
    if history is None or history.empty or "Close" not in history:
        raise ValueError("Price history must contain at least one Close value")
    df = history.copy().sort_index()
    for col in REQUIRED_COLUMNS:
        if col not in df.columns:
            df[col] = np.nan
        df[col] = pd.to_numeric(df[col], errors="coerce")
    close, high, low, volume = _series(df, "Close"), _series(df, "High"), _series(df, "Low"), _series(df, "Volume")

    # Trend averages
    for period in (20, 50, 200):
        df[f"SMA_{period}"] = close.rolling(period, min_periods=period).mean()
        df[f"EMA_{period}"] = close.ewm(span=period, adjust=False, min_periods=period).mean()

    # RSI (Wilder smoothing)
    delta = close.diff()
    gain = delta.clip(lower=0)
    loss = -delta.clip(upper=0)
    avg_gain = gain.ewm(alpha=1 / 14, adjust=False, min_periods=14).mean()
    avg_loss = loss.ewm(alpha=1 / 14, adjust=False, min_periods=14).mean()
    rs = avg_gain / avg_loss.replace(0, np.nan)
    rsi = 100 - (100 / (1 + rs))
    rsi = rsi.mask((avg_loss == 0) & (avg_gain > 0), 100)
    rsi = rsi.mask((avg_gain == 0) & (avg_loss > 0), 0)
    rsi = rsi.mask((avg_gain == 0) & (avg_loss == 0), 50)
    df["RSI_14"] = rsi

    # MACD 12/26/9
    ema12 = close.ewm(span=12, adjust=False, min_periods=12).mean()
    ema26 = close.ewm(span=26, adjust=False, min_periods=26).mean()
    df["MACD"] = ema12 - ema26
    df["MACD_SIGNAL"] = df["MACD"].ewm(span=9, adjust=False, min_periods=9).mean()
    df["MACD_HIST"] = df["MACD"] - df["MACD_SIGNAL"]

    # Bollinger Bands
    mid = close.rolling(20, min_periods=20).mean()
    std = close.rolling(20, min_periods=20).std(ddof=0)
    df["BB_MIDDLE"] = mid
    df["BB_UPPER"] = mid + 2 * std
    df["BB_LOWER"] = mid - 2 * std
    df["BB_WIDTH_PCT"] = (df["BB_UPPER"] - df["BB_LOWER"]) / mid.replace(0, np.nan) * 100

    # True range, ATR, directional movement / ADX
    prev_close = close.shift(1)
    tr = pd.concat([(high - low), (high - prev_close).abs(), (low - prev_close).abs()], axis=1).max(axis=1)
    df["TR"] = tr
    atr = tr.ewm(alpha=1 / 14, adjust=False, min_periods=14).mean()
    df["ATR_14"] = atr
    plus_dm = high.diff()
    minus_dm = -low.diff()
    plus_dm = plus_dm.where((plus_dm > minus_dm) & (plus_dm > 0), 0.0)
    minus_dm = minus_dm.where((minus_dm > plus_dm) & (minus_dm > 0), 0.0)
    plus_di = 100 * plus_dm.ewm(alpha=1 / 14, adjust=False, min_periods=14).mean() / atr.replace(0, np.nan)
    minus_di = 100 * minus_dm.ewm(alpha=1 / 14, adjust=False, min_periods=14).mean() / atr.replace(0, np.nan)
    dx = 100 * (plus_di - minus_di).abs() / (plus_di + minus_di).replace(0, np.nan)
    df["PLUS_DI"] = plus_di
    df["MINUS_DI"] = minus_di
    df["ADX_14"] = dx.ewm(alpha=1 / 14, adjust=False, min_periods=14).mean()

    # Volume trend and simple support/resistance bands; these are lookback extrema, not guarantees.
    df["VOLUME_SMA_20"] = volume.rolling(20, min_periods=20).mean()
    df["VOLUME_RATIO"] = volume / df["VOLUME_SMA_20"].replace(0, np.nan)
    df["SUPPORT_20"] = low.rolling(20, min_periods=5).min()
    df["RESISTANCE_20"] = high.rolling(20, min_periods=5).max()
    df["SUPPORT_60"] = low.rolling(60, min_periods=10).min()
    df["RESISTANCE_60"] = high.rolling(60, min_periods=10).max()
    df["ATR_PCT"] = atr / close.replace(0, np.nan) * 100
    df["GOLDEN_CROSS"] = (df["SMA_50"] > df["SMA_200"]) & (df["SMA_50"].shift(1) <= df["SMA_200"].shift(1))
    df["DEATH_CROSS"] = (df["SMA_50"] < df["SMA_200"]) & (df["SMA_50"].shift(1) >= df["SMA_200"].shift(1))

    # VWAP (rolling 20-bar proxy for daily histories; intraday feeds use the same formula per session).
    typical = (high + low + close) / 3
    pv = typical * volume
    df["VWAP_20"] = pv.rolling(20, min_periods=1).sum() / volume.rolling(20, min_periods=1).sum().replace(0, np.nan)

    # Stochastic oscillator (14,3).
    low14, high14 = low.rolling(14, min_periods=14).min(), high.rolling(14, min_periods=14).max()
    df["STOCH_K"] = 100 * (close - low14) / (high14 - low14).replace(0, np.nan)
    df["STOCH_D"] = df["STOCH_K"].rolling(3, min_periods=3).mean()

    # Ichimoku components (unshifted values for analysis; chart displacement is a presentation concern).
    tenkan = (high.rolling(9, min_periods=9).max() + low.rolling(9, min_periods=9).min()) / 2
    kijun = (high.rolling(26, min_periods=26).max() + low.rolling(26, min_periods=26).min()) / 2
    span_b = (high.rolling(52, min_periods=52).max() + low.rolling(52, min_periods=52).min()) / 2
    df["ICHIMOKU_TENKAN"] = tenkan
    df["ICHIMOKU_KIJUN"] = kijun
    df["ICHIMOKU_SPAN_A"] = (tenkan + kijun) / 2
    df["ICHIMOKU_SPAN_B"] = span_b

    # On-balance volume and classic daily pivot levels.
    direction = np.sign(close.diff()).fillna(0)
    df["OBV"] = (direction * volume.fillna(0)).cumsum()
    df["PIVOT"] = (high.shift(1) + low.shift(1) + close.shift(1)) / 3
    df["PIVOT_R1"] = 2 * df["PIVOT"] - low.shift(1)
    df["PIVOT_S1"] = 2 * df["PIVOT"] - high.shift(1)

    # Supertrend (10, 3); state is calculated sequentially to avoid look-ahead.
    st_atr = tr.ewm(alpha=1 / 10, adjust=False, min_periods=10).mean()
    mid_hl = (high + low) / 2
    upper = mid_hl + 3 * st_atr
    lower = mid_hl - 3 * st_atr
    final_upper = upper.copy()
    final_lower = lower.copy()
    for i in range(1, len(df)):
        if pd.notna(final_upper.iloc[i - 1]) and pd.notna(close.iloc[i - 1]):
            final_upper.iloc[i] = upper.iloc[i] if (upper.iloc[i] < final_upper.iloc[i - 1] or close.iloc[i - 1] > final_upper.iloc[i - 1]) else final_upper.iloc[i - 1]
            final_lower.iloc[i] = lower.iloc[i] if (lower.iloc[i] > final_lower.iloc[i - 1] or close.iloc[i - 1] < final_lower.iloc[i - 1]) else final_lower.iloc[i - 1]
    trend = pd.Series(index=df.index, dtype=float)
    for i in range(len(df)):
        if i == 0 or pd.isna(st_atr.iloc[i]):
            trend.iloc[i] = np.nan
        elif pd.isna(trend.iloc[i - 1]):
            trend.iloc[i] = final_lower.iloc[i] if close.iloc[i] >= mid_hl.iloc[i] else final_upper.iloc[i]
        elif close.iloc[i] > final_upper.iloc[i - 1]:
            trend.iloc[i] = final_lower.iloc[i]
        elif close.iloc[i] < final_lower.iloc[i - 1]:
            trend.iloc[i] = final_upper.iloc[i]
        else:
            trend.iloc[i] = trend.iloc[i - 1]
    df["SUPERTREND_10_3"] = trend
    df["SUPERTREND_BULL"] = close >= trend

    # Squeeze and breakout checks use prior-bar levels, not a range containing the breakout bar.
    df["BB_SQUEEZE"] = df["BB_WIDTH_PCT"] <= df["BB_WIDTH_PCT"].rolling(120, min_periods=30).quantile(0.20)
    prior_resistance = high.shift(1).rolling(20, min_periods=10).max()
    prior_support = low.shift(1).rolling(20, min_periods=10).min()
    df["BREAKOUT_LEVEL"] = prior_resistance
    df["BREAKDOWN_LEVEL"] = prior_support
    df["BREAKOUT_UP"] = (close > prior_resistance) & (close.shift(1) <= prior_resistance.shift(1))
    df["BREAKOUT_DOWN"] = (close < prior_support) & (close.shift(1) >= prior_support.shift(1))
    df["BREAKOUT_FALSE_WARNING"] = ((close > prior_resistance) & (close <= prior_resistance * 1.005) & (df["VOLUME_RATIO"] < 1.2)) | ((close < prior_support) & (close >= prior_support * 0.995) & (df["VOLUME_RATIO"] < 1.2))
    df["BREAKOUT_CONFIDENCE"] = (
        35
        + (df["VOLUME_RATIO"].fillna(0).clip(0, 3) / 3 * 30)
        + df["ADX_14"].fillna(0).clip(0, 40) / 40 * 20
        + df["BB_SQUEEZE"].fillna(False).astype(float) * 15
    ).clip(0, 100)

    return df.replace([np.inf, -np.inf], np.nan)


def latest_indicators(frame: pd.DataFrame) -> dict:
    row = frame.iloc[-1]
    fields = [
        "Close", "Open", "High", "Low", "Volume", "RSI_14", "MACD", "MACD_SIGNAL", "MACD_HIST",
        "BB_UPPER", "BB_MIDDLE", "BB_LOWER", "BB_WIDTH_PCT", "SMA_20", "SMA_50", "SMA_200",
        "EMA_20", "EMA_50", "EMA_200", "ADX_14", "ATR_14", "ATR_PCT", "VOLUME_SMA_20", "VOLUME_RATIO",
        "SUPPORT_20", "RESISTANCE_20", "SUPPORT_60", "RESISTANCE_60", "PLUS_DI", "MINUS_DI",
        "VWAP_20", "STOCH_K", "STOCH_D", "ICHIMOKU_TENKAN", "ICHIMOKU_KIJUN", "ICHIMOKU_SPAN_A",
        "ICHIMOKU_SPAN_B", "OBV", "PIVOT", "PIVOT_R1", "PIVOT_S1", "SUPERTREND_10_3",
        "BREAKOUT_LEVEL", "BREAKDOWN_LEVEL", "BREAKOUT_CONFIDENCE",
    ]
    output = {}
    for key in fields:
        value = row.get(key)
        output[key.lower()] = float(value) if pd.notna(value) else None
    recent = frame.tail(20)
    output["golden_cross"] = bool(recent["GOLDEN_CROSS"].fillna(False).any())   # within last 20 sessions
    output["death_cross"] = bool(recent["DEATH_CROSS"].fillna(False).any())
    s50, s200 = output.get("sma_50"), output.get("sma_200")
    output["trend_state"] = ("golden (50d above 200d)" if s50 > s200 else "death (50d below 200d)") if s50 is not None and s200 is not None else "unavailable (needs 200 bars)"
    hist = frame["MACD_HIST"].dropna().tail(4)
    output["macd_cross_up"] = bool(len(hist) >= 2 and hist.iloc[-1] > 0 >= hist.iloc[-2]) or bool(len(hist) >= 3 and hist.iloc[-1] > 0 >= hist.iloc[-3])
    output["macd_cross_down"] = bool(len(hist) >= 2 and hist.iloc[-1] < 0 <= hist.iloc[-2]) or bool(len(hist) >= 3 and hist.iloc[-1] < 0 <= hist.iloc[-3])
    vol = frame["Volume"]
    v20, v60 = vol.tail(20).mean(), vol.tail(60).mean()
    output["volume_trend_20_60"] = float(v20 / v60) if len(vol.dropna()) >= 60 and v60 else None
    latest = frame.iloc[-1]
    output["supertrend_bull"] = bool(latest.get("SUPERTREND_BULL")) if pd.notna(latest.get("SUPERTREND_BULL")) else None
    output["bb_squeeze"] = bool(latest.get("BB_SQUEEZE")) if pd.notna(latest.get("BB_SQUEEZE")) else False
    output["breakout_up"] = bool(latest.get("BREAKOUT_UP")) if pd.notna(latest.get("BREAKOUT_UP")) else False
    output["breakout_down"] = bool(latest.get("BREAKOUT_DOWN")) if pd.notna(latest.get("BREAKOUT_DOWN")) else False
    output["breakout_false_warning"] = bool(latest.get("BREAKOUT_FALSE_WARNING")) if pd.notna(latest.get("BREAKOUT_FALSE_WARNING")) else False
    output["breakout_confidence"] = output.get("breakout_confidence")
    # Lightweight 20-bar geometry classifier. These are candidate patterns, not chartist certainty.
    recent = frame.tail(20)
    pattern = "none"
    pattern_strength = 0.0
    if len(recent) >= 15 and recent["High"].notna().all() and recent["Low"].notna().all():
        x = np.arange(len(recent), dtype=float)
        hs = float(np.polyfit(x, recent["High"].to_numpy(dtype=float), 1)[0] / max(abs(float(recent["Close"].mean())), 1e-9))
        ls = float(np.polyfit(x, recent["Low"].to_numpy(dtype=float), 1)[0] / max(abs(float(recent["Close"].mean())), 1e-9))
        if hs < -0.0004 and ls > 0.0004:
            pattern, pattern_strength = "symmetrical_triangle", min(1.0, (abs(hs) + ls) / 0.004)
        elif abs(hs) <= 0.0003 and ls > 0.0004:
            pattern, pattern_strength = "ascending_triangle", min(1.0, ls / 0.003)
        elif abs(ls) <= 0.0003 and hs < -0.0004:
            pattern, pattern_strength = "descending_triangle", min(1.0, abs(hs) / 0.003)
        elif hs * ls > 0 and abs(hs - ls) <= 0.00035:
            pattern, pattern_strength = "parallel_channel", min(1.0, (abs(hs) + abs(ls)) / 0.004)
        closes = frame["Close"].dropna()
        if len(closes) >= 16:
            impulse = float(closes.iloc[-6] / closes.iloc[-16] - 1)
            flag_move = float(closes.iloc[-1] / closes.iloc[-6] - 1)
            if impulse >= 0.08 and -0.04 <= flag_move <= 0.005:
                pattern, pattern_strength = "bull_flag_candidate", min(1.0, impulse / 0.20)
            elif impulse <= -0.08 and -0.005 <= flag_move <= 0.04:
                pattern, pattern_strength = "bear_flag_candidate", min(1.0, abs(impulse) / 0.20)
    output["chart_pattern"] = pattern
    output["pattern_strength"] = round(pattern_strength * 100, 1)
    output["bars"] = int(frame["Close"].notna().sum())
    return output
