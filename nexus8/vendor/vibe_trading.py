"""Selected pure functions from vibe_trading_ai-0.1.21-py3-none-any.whl
Source wheel SHA256 346e0bd7cdd624a02dc1d26ba73c7bfe2a7c8036029f9de9b705eef4ce07f7f8
Modified for StockScope: omitted unrelated dependencies and regrouped imports, no agent or trading runtime.
See adjacent licenses, attribution and NOTICE.
"""
from __future__ import annotations
import numpy as np
import pandas as pd

# src/factors/base.py
def _as_float(df: pd.DataFrame) -> pd.DataFrame:
    if df.dtypes.eq(np.float64).all():
        return df
    return df.astype(np.float64)

def zscore(df: pd.DataFrame) -> pd.DataFrame:
    """Cross-sectional z-score per row (axis=1, sample std).

    Rows with zero or NaN standard deviation become NaN — never silent zero.
    """
    df = _as_float(df)
    mean = df.mean(axis=1, skipna=True)
    std = df.std(axis=1, ddof=1, skipna=True)
    result = df.sub(mean, axis=0).div(std.where(std > 0), axis=0)
    return result.replace([np.inf, -np.inf], np.nan)

def ts_max(df: pd.DataFrame, n: int) -> pd.DataFrame:
    """Rolling max per column, warmup → NaN."""
    if n < 1:
        raise ValueError(f"ts_max window must be >= 1, got {n}")
    return df.rolling(window=n, min_periods=n).max()

def delta(df: pd.DataFrame, d: int) -> pd.DataFrame:
    """First difference at lag ``d``: ``df - df.shift(d)``.

    Lookahead ban: ``d >= 1`` strictly. Negative lag forbidden.
    """
    if d < 1:
        raise ValueError(f"delta lag must be >= 1 (lookahead ban), got {d}")
    return df - df.shift(d)

def safe_div(a: pd.DataFrame, b: pd.DataFrame, eps: float = 1e-12) -> pd.DataFrame:
    """Safe division: ``a / (b + eps * sign(b))``.

    Where ``b == 0`` exactly (or NaN), result is NaN — never silently inf or 0.
    """
    a = _as_float(a)
    b = _as_float(b)
    sign = np.sign(b.to_numpy(dtype=np.float64, na_value=np.nan))
    # b == 0 → sign == 0 → denom == 0 → NaN below
    denom_arr = b.to_numpy(dtype=np.float64, na_value=np.nan) + eps * sign
    denom = pd.DataFrame(denom_arr, index=b.index, columns=b.columns)
    result = a.div(denom)
    return result.replace([np.inf, -np.inf], np.nan)

# src/factors/zoo/academic/carhart_mom.py
def carhart_mom(panel: dict[str, pd.DataFrame]) -> pd.DataFrame:
    """Return skip-month (12m-1m) return z-score (Carhart UMD).

    The return is measured from 252 trading days ago to 21 trading days ago,
    so today's price never enters the calculation -- that is what "skipping"
    the most recent month means, and it is what keeps short-term reversal out
    of an intermediate-term momentum signal.

    Uses canonical (252, 21) windows without silent shrink on short panels.
    Short panels produce all-NaN; the registry surfaces this as >95% NaN
    (RegistryError) rather than returning a misleading shrunk-window value.
    """
    close = panel['close']
    skip_month_return = safe_div(close.shift(21) - close.shift(252), close.shift(252))
    return zscore(skip_month_return)

# src/factors/zoo/academic/strev.py
def strev(panel: dict[str, pd.DataFrame]) -> pd.DataFrame:
    """Return inverse 21-day return cross-sectional z-score per stock."""
    close = panel['close']
    ret = safe_div(delta(close, 21), close.shift(21))
    return zscore(-ret)

# src/factors/zoo/academic/high52w.py
def high52w(panel: dict[str, pd.DataFrame]) -> pd.DataFrame:
    """Return close-to-252d-high ratio cross-sectional z-score per stock."""
    close = panel['close']
    ratio = safe_div(close, ts_max(close, 252))
    return zscore(ratio)
