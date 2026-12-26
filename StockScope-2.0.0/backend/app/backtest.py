from __future__ import annotations

import numpy as np
import pandas as pd

from .analysis import technical_score
from .indicators import calculate_indicators

METHOD = ("Signal = StockScope technical score >= threshold, computed only from data available at that day's close. "
          "Entry at the NEXT session's open plus slippage; exit at the first of: ATR stop, ATR-multiple target, or the holding-period limit. "
          "Gap-through stops/targets fill at the open. If stop and target both trade inside one daily bar, the stop is assumed first. "
          "Costs and slippage are charged on both sides. Trades never overlap. "
          "Only the technical component is tested because point-in-time fundamentals and news history are not available (using today's would be look-ahead bias). "
          "Survivorship bias: only the symbol you chose, which is listed today, is tested; delisted names are absent. "
          "Historical results do not guarantee future results.")


def _max_drawdown(returns_pct: list[float]) -> float:
    equity, peak, mdd = 1.0, 1.0, 0.0
    for r in returns_pct:
        equity *= 1 + r / 100
        peak = max(peak, equity)
        mdd = max(mdd, (peak - equity) / peak)
    return mdd * 100


def _stats(trades: list[dict]) -> dict:
    if not trades:
        return {"trade_count": 0, "win_rate_pct": None, "avg_return_pct": None, "profit_factor": None, "max_drawdown_pct": None}
    r = np.array([t["return_pct"] for t in trades], dtype=float)
    wins, losses = r[r > 0].sum(), -r[r < 0].sum()
    return {"trade_count": len(trades), "win_rate_pct": round(float((r > 0).mean() * 100), 1),
            "avg_return_pct": round(float(r.mean()), 2), "expectancy_pct": round(float(r.mean()), 2), "median_return_pct": round(float(np.median(r)), 2),
            "best_return_pct": round(float(r.max()), 2), "worst_return_pct": round(float(r.min()), 2),
            "profit_factor": round(float(wins / losses), 2) if losses > 0 else None,
            "profit_factor_note": "no losing trades" if losses == 0 and wins > 0 else None,
            "max_drawdown_pct": round(_max_drawdown(list(r)), 2),
            "avg_holding_days": round(float(np.mean([t["days_held"] for t in trades])), 1),
            "total_compounded_return_pct": round(float((np.prod(1 + r / 100) - 1) * 100), 2)}


def run_backtest(history: pd.DataFrame, horizon_days: int = 20, signal_threshold: float = 65.0, max_trades: int = 250,
                 cost_bps: float = 10.0, slippage_bps: float = 5.0, stop_atr: float = 1.5, target_atr: float = 2.5) -> dict:
    if horizon_days not in (10, 20, 60, 120):
        raise ValueError("horizon_days must be one of 10, 20, 60, or 120")
    if not (40 <= signal_threshold <= 95):
        raise ValueError("signal_threshold must be between 40 and 95")
    if not (0 <= cost_bps <= 200 and 0 <= slippage_bps <= 200):
        raise ValueError("cost_bps and slippage_bps must be between 0 and 200")
    if stop_atr <= 0 or target_atr <= 0:
        raise ValueError("stop_atr and target_atr must be positive")
    frame = calculate_indicators(history)
    if len(frame) < 260:
        raise ValueError("At least 260 daily bars are required (200 for the trend average plus a test window)")
    side_cost = (cost_bps + slippage_bps) / 10000
    trades = []
    start = 205
    i = start
    last_signal = len(frame) - 2
    while i <= last_signal:
        row = frame.iloc[i]
        ind = {k.lower(): (float(row[k]) if pd.notna(row.get(k)) else None) for k in [
            "Close", "SMA_20", "SMA_50", "SMA_200", "RSI_14", "MACD_HIST", "ADX_14", "VOLUME_RATIO", "PLUS_DI", "MINUS_DI", "ATR_14", "ATR_PCT"]}
        ind["golden_cross"] = bool(frame["GOLDEN_CROSS"].iloc[max(0, i - 19):i + 1].fillna(False).any())
        ind["death_cross"] = bool(frame["DEATH_CROSS"].iloc[max(0, i - 19):i + 1].fillna(False).any())
        score, _ = technical_score(ind)
        atr = ind.get("atr_14")
        if score < signal_threshold or not atr or atr <= 0:
            i += 1
            continue
        eb = frame.iloc[i + 1]
        raw_open = float(eb["Open"]) if pd.notna(eb["Open"]) else 0.0
        if raw_open <= 0:
            i += 1
            continue
        entry = raw_open * (1 + slippage_bps / 10000)
        stop, target = entry - stop_atr * atr, entry + target_atr * atr
        exit_idx = min(i + horizon_days, len(frame) - 1)
        exit_price, outcome = float(frame.iloc[exit_idx]["Close"]), "time"
        for j in range(i + 1, exit_idx + 1):
            bar = frame.iloc[j]
            o = float(bar["Open"]) if pd.notna(bar["Open"]) else None
            lo = float(bar["Low"]) if pd.notna(bar["Low"]) else float(bar["Close"])
            hi = float(bar["High"]) if pd.notna(bar["High"]) else float(bar["Close"])
            if j > i + 1 and o is not None and o <= stop:
                exit_price, outcome, exit_idx = o, "stop (gap)", j; break
            if j > i + 1 and o is not None and o >= target:
                exit_price, outcome, exit_idx = o, "target (gap)", j; break
            if lo <= stop:
                exit_price, outcome, exit_idx = stop, "stop", j; break
            if hi >= target:
                exit_price, outcome, exit_idx = target, "target", j; break
        exit_net = exit_price * (1 - side_cost)
        entry_net = entry * (1 + cost_bps / 10000)
        ret = (exit_net / entry_net - 1) * 100
        trades.append({"signal_date": str(frame.index[i])[:10], "entry_date": str(frame.index[i + 1])[:10],
                       "exit_date": str(frame.index[exit_idx])[:10], "entry": round(entry, 4), "exit": round(exit_price, 4),
                       "stop": round(stop, 4), "target": round(target, 4), "return_pct": round(ret, 2),
                       "truncated": outcome == "time" and exit_idx < i + horizon_days,
                       "outcome": outcome, "days_held": int(exit_idx - i), "signal_score": round(score, 1)})
        i = exit_idx + 1       # no overlapping trades; next signal only after exit
        if len(trades) >= max_trades:
            break
    first, last = frame["Close"].iloc[start], frame["Close"].iloc[-1]
    buy_hold = (last / first - 1) * 100 if first else None
    split = int(len(trades) * 0.6)
    result = {"horizon_days": horizon_days, "signal_threshold": signal_threshold,
              "assumptions": {"cost_bps_per_side": cost_bps, "slippage_bps_per_side": slippage_bps, "stop_atr": stop_atr,
                              "target_atr": target_atr, "entry": "next session open"},
              **_stats(trades), "buy_and_hold_return_pct": round(float(buy_hold), 2) if buy_hold is not None else None,
              "test_window": [str(frame.index[start])[:10], str(frame.index[-1])[:10]],
              "in_sample": _stats(trades[:split]) if len(trades) >= 10 else None,
              "out_of_sample": _stats(trades[split:]) if len(trades) >= 10 else None,
              "trades": trades, "cash_return_pct": 0,
              "time_in_market_pct": round(100 * sum(t["days_held"] for t in trades) / (len(frame)-start-1), 2),
              "track": "Technical only · paper", "methodology": METHOD,
              "warnings": (["Fewer than 20 trades: results are statistically weak."] if len(trades) < 20 else [])}
    if not trades:
        result["warnings"].append("No signals fired in the test window at this threshold.")
    return result
