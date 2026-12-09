import pytest

from app.backtest import _max_drawdown, _stats, run_backtest
from conftest import make_history


def test_backtest_metrics_and_methodology(history):
    r = run_backtest(history, horizon_days=20, signal_threshold=55)
    assert r["assumptions"]["cost_bps_per_side"] == 10 and r["assumptions"]["slippage_bps_per_side"] == 5
    assert "do not guarantee future results" in r["methodology"] and "Survivorship" in r["methodology"]
    assert r["trade_count"] > 0
    for k in ("win_rate_pct", "avg_return_pct", "max_drawdown_pct", "profit_factor", "buy_and_hold_return_pct", "avg_holding_days"):
        assert k in r
    assert 0 <= r["win_rate_pct"] <= 100
    for t in r["trades"]:
        assert t["entry_date"] > t["signal_date"]          # entry strictly after the signal bar (no look-ahead)
        assert t["exit_date"] >= t["entry_date"] and t["days_held"] <= 21
        assert t["stop"] < t["entry"] < t["target"]


def test_costs_and_slippage_reduce_returns(history):
    free = run_backtest(history, 20, 55, cost_bps=0, slippage_bps=0)
    costly = run_backtest(history, 20, 55, cost_bps=50, slippage_bps=50)
    assert costly["avg_return_pct"] < free["avg_return_pct"]


def test_no_lookahead_truncation_gives_identical_early_trades(history):
    full = run_backtest(history, 20, 55)
    cut = history.iloc[:700]
    part = run_backtest(cut, 20, 55)
    cutoff = str(cut.index[-30])[:10]
    a = [t for t in full["trades"] if t["exit_date"] < cutoff]
    b = [t for t in part["trades"] if t["exit_date"] < cutoff]
    assert b and all(t in a for t in b)       # trades fully inside the shared window are unchanged by later data


def test_drawdown_and_profit_factor_math():
    assert _max_drawdown([10, -10]) == pytest.approx(10.0)
    assert _max_drawdown([5, 5]) == 0
    s = _stats([{"return_pct": 10, "days_held": 5}, {"return_pct": -5, "days_held": 3}, {"return_pct": 5, "days_held": 4}])
    assert s["profit_factor"] == pytest.approx(3.0) and s["win_rate_pct"] == pytest.approx(66.7, abs=0.1)
    assert s["avg_return_pct"] == pytest.approx(3.33, abs=0.01)
    assert _stats([])["trade_count"] == 0


def test_validation_and_insufficient_history(history):
    with pytest.raises(ValueError):
        run_backtest(history, horizon_days=33)
    with pytest.raises(ValueError):
        run_backtest(history, signal_threshold=10)
    with pytest.raises(ValueError):
        run_backtest(make_history(150))


def test_gap_through_stop_fills_at_open():
    import numpy as np, pandas as pd
    h = make_history(400, drift=0.002, vol=0.004)
    # crash at the open for the last 60 bars after strong uptrend
    h.iloc[300:, :4] = h.iloc[300:, :4] * 0.6
    r = run_backtest(h, 20, 50)
    gaps = [t for t in r["trades"] if t["outcome"] == "stop (gap)"]
    assert gaps and all(t["exit"] < t["stop"] for t in gaps)
