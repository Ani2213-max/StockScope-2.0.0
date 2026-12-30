"""Selected pure functions from alphasift-0.5.0-py3-none-any.whl
Source wheel SHA256 ec3aa7ef2b066cdd082f966442a4b1df404599da0892d8dc206e3c3f163cb15e
Modified for StockScope: omitted unrelated dependencies and regrouped imports, no agent or trading runtime.
See adjacent licenses, attribution and NOTICE.
"""
from __future__ import annotations
import numpy as np
import math
from collections.abc import Sequence
NEWEY_WEST_MIN_LAG=4

# alphasift/jsonutil.py
def _is_bool_like(value: object) -> bool:
    return isinstance(value, bool) or type(value).__name__ in {"bool", "bool_"}

def finite_float(value: object) -> float | None:
    """Coerce non-boolean numeric value to finite float, returning None otherwise."""
    if value is None or _is_bool_like(value):
        return None
    try:
        num = float(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return None
    return num if math.isfinite(num) else None

def safe_int(value: object, *, default: int = 0) -> int:
    """Coerce numeric value to int without crashing on NaN, Inf, bool, or invalid strings."""
    if value is None or _is_bool_like(value):
        return default
    if isinstance(value, float) and not math.isfinite(value):
        return default
    try:
        return int(value)  # type: ignore[arg-type]
    except (TypeError, ValueError, OverflowError):
        num = finite_float(value)
        return int(num) if num is not None else default

# alphasift/pattern_replay.py
def _classify_split_half(signal_date: str, exit_date: object, mid_date: str) -> str:
    """Classify an observation into H1/H2, purging H1 entries whose exit crosses mid_date."""
    if signal_date >= mid_date:
        return "h2"
    ex_str = "" if exit_date is None else str(exit_date).strip()
    if ex_str and ex_str >= mid_date:
        return "purged"
    return "h1"

def _newey_west_t_stat(
    daily_vals: Sequence[object],
    cal_indices: Sequence[int] | None = None,
    *,
    max_lag: int = NEWEY_WEST_MIN_LAG,
) -> float | None:
    """Bartlett-kernel Newey-West HAC t-statistic aligned to trading-day grid."""
    has_cal = cal_indices is not None and len(cal_indices) == len(daily_vals)
    filtered_vals: list[float] = []
    filtered_idx: list[int] = []
    for pos, raw in enumerate(daily_vals):
        val = finite_float(raw)
        if val is None:
            continue
        filtered_vals.append(val)
        if has_cal and cal_indices is not None:
            filtered_idx.append(int(cal_indices[pos]))

    m = len(filtered_vals)
    if m < 2:
        return None
    mu = float(np.mean(filtered_vals))
    residuals = [v - mu for v in filtered_vals]
    indices = filtered_idx if has_cal else list(range(m))
    min_idx = min(indices)
    max_idx = max(indices)
    span = max_idx - min_idx + 1
    u = np.zeros(span, dtype=np.float64)
    for idx, resid in zip(indices, residuals):
        u[idx - min_idx] += resid

    lag_cap = max(0, safe_int(max_lag, default=NEWEY_WEST_MIN_LAG))
    s_nw = float(np.dot(u, u))
    for lag in range(1, min(lag_cap + 1, span)):
        weight = 1.0 - lag / (lag_cap + 1.0)
        s_nw += 2.0 * weight * float(np.dot(u[:-lag], u[lag:]))
    s_nw = max(s_nw, 0.0)
    se = math.sqrt(s_nw * (m / (m - 1.0))) / m
    if not math.isfinite(se) or se <= 1e-12:
        return None
    t_stat = mu / se
    return round(t_stat, 2) if math.isfinite(t_stat) else None

def _two_sided_p_from_t(t_val: float | None) -> float | None:
    if t_val is None or not math.isfinite(t_val):
        return None
    return float(math.erfc(abs(float(t_val)) / math.sqrt(2.0)))

def _positive_gate_p_value(t_val: float | None) -> float:
    if t_val is None or not math.isfinite(t_val) or float(t_val) <= 0.0:
        return 1.0
    p = _two_sided_p_from_t(float(t_val))
    return 1.0 if p is None else p

def _benjamini_hochberg_q_values(p_values: Sequence[float | None]) -> list[float | None]:
    """Benjamini-Hochberg step-up FDR q-values preserving input ordering."""
    indexed = [
        (idx, min(1.0, max(0.0, num)))
        for idx, p in enumerate(p_values)
        if (num := finite_float(p)) is not None
    ]
    out: list[float | None] = [None] * len(p_values)
    if not indexed:
        return out
    indexed.sort(key=lambda item: item[1])
    m = len(indexed)
    running_min = 1.0
    for rev_idx in range(m - 1, -1, -1):
        orig_idx, p_val = indexed[rev_idx]
        rank = rev_idx + 1
        q_raw = min(1.0, p_val * m / rank)
        running_min = min(running_min, q_raw)
        out[orig_idx] = round(running_min, 6)
    return out
