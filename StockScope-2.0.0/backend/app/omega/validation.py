"""Validation: backtest / walk-forward / out-of-sample / paper evaluation.

Anti-lookahead contract: a signal computed from bars up to close of day t
may only execute at day t+1 open (or later). Costs (commission, spread,
slippage, FX) are charged on entry and exit. Metrics: total return,
max drawdown, profit factor, Sharpe (trade-return based, labelled),
win rate, avg win/loss, benchmark comparison, calibration bins.
A strategy that fails OOS is downgraded in the verdict, not hidden.
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any, Callable, Sequence

from .core import Bar, technical_snapshot


@dataclass
class CostModel:
    commission_per_trade: float = 0.0      # account currency
    spread_bps: float = 5.0                # half-spread paid each side
    slippage_bps: float = 5.0
    fx_spread_pct: float = 0.0             # extra if foreign currency
    fx_rate: float = 1.0                   # to account currency

    def round_trip_cost_pct(self, position_value: float = 5000.0) -> float:
        bps = 2 * (self.spread_bps + self.slippage_bps) / 100  # in %
        fees = 2 * self.commission_per_trade / position_value * 100 if position_value else 0
        return bps + fees + 2 * self.fx_spread_pct


def momentum_trend_signal(bars: Sequence[Bar]) -> float:
    """Deterministic score in [-100,100] from bars up to *now* only.
    Mirrors scanner/agent logic so validation tests the shipped idea."""
    snap = technical_snapshot(bars)
    if snap.get("state") != "ok" or snap.get("bars", 0) < 60:
        return 0.0
    price, score = snap["price"], 0.0
    if snap.get("sma50"):
        score += 25 if price > snap["sma50"] else -25
    if snap.get("sma200"):
        score += 25 if price > snap["sma200"] else -25
    score += max(-30.0, min(30.0, (snap.get("ret_20d_pct") or 0) * 2.5))
    rsi = snap.get("rsi14") or 50
    score += 10 if 50 <= rsi <= 68 else -15 if rsi > 75 else 0
    if (snap.get("dist_sma50_pct") or 0) > 15:
        score -= 15
    return max(-100.0, min(100.0, score))


def _adj_open(bar: Bar) -> float:
    if bar.adj_close is not None and bar.close:
        return bar.open * bar.adj_close / bar.close
    return bar.open


def _adj_close(bar: Bar) -> float:
    return bar.adj_close if bar.adj_close is not None else bar.close


def run_backtest(bars: Sequence[Bar], signal_fn: Callable[[Sequence[Bar]], float] = momentum_trend_signal,
                 entry_threshold: float = 30.0, exit_threshold: float = 0.0,
                 max_hold_sessions: int = 10, costs: CostModel | None = None,
                 benchmark_bars: Sequence[Bar] | None = None,
                 start_idx: int = 60, end_idx: int | None = None,
                 position_fraction: float = 0.20) -> dict[str, Any]:
    """Long-only, one position at a time. Signal at close t -> fill open t+1.
    Exit on signal <= exit_threshold (next open) or max hold. Equity
    compounds at `position_fraction` of account (product max position 20%),
    not 100% all-in per trade. Prices are dividend-adjusted."""
    costs = costs or CostModel()
    bars = list(bars)
    end_idx = len(bars) - 1 if end_idx is None else min(end_idx, len(bars) - 1)
    trades: list[dict[str, Any]] = []
    equity = [1.0]
    i = start_idx
    cost_pct = costs.round_trip_cost_pct()
    while i < end_idx:
        score = signal_fn(bars[:i + 1])          # only past+current bars
        if score < entry_threshold:
            i += 1
            continue
        entry_i = i + 1                          # next session open: no lookahead
        if entry_i > end_idx:
            break
        entry_price = _adj_open(bars[entry_i])
        exit_i, exit_reason = None, None
        for j in range(entry_i, min(entry_i + max_hold_sessions, end_idx)):
            s = signal_fn(bars[:j + 1])
            if s <= exit_threshold and j + 1 <= end_idx:
                exit_i, exit_reason = j + 1, "signal_exit"
                break
        if exit_i is None:
            exit_i = min(entry_i + max_hold_sessions, end_idx)
            exit_reason = "max_hold"
        exit_price = _adj_open(bars[exit_i]) if exit_reason == "signal_exit" else _adj_close(bars[exit_i])
        gross_pct = (exit_price / entry_price - 1) * 100 if entry_price else 0.0
        net_pct = gross_pct - cost_pct
        trades.append({"signal_date": bars[i].date, "entry_date": bars[entry_i].date,
                       "exit_date": bars[exit_i].date, "entry_price": round(entry_price, 4),
                       "exit_price": round(exit_price, 4), "signal_score": round(score, 1),
                       "gross_pct": round(gross_pct, 3), "net_pct": round(net_pct, 3),
                       "cost_pct": round(cost_pct, 3), "hold_sessions": exit_i - entry_i,
                       "exit_reason": exit_reason})
        equity.append(equity[-1] * (1 + position_fraction * net_pct / 100))
        i = exit_i + 1
    metrics = _metrics(trades, equity)
    metrics["position_fraction"] = position_fraction
    in_market = sum(t["hold_sessions"] for t in trades)
    metrics["exposure_pct"] = round(in_market / max(end_idx - start_idx, 1) * 100, 1)
    if benchmark_bars and len(benchmark_bars) > start_idx:
        b = list(benchmark_bars)
        # benchmark buy-hold over the same bar window (by index alignment)
        lo = _adj_close(b[min(start_idx, len(b) - 1)])
        hi = _adj_close(b[min(end_idx, len(b) - 1)])
        metrics["benchmark_buy_hold_pct"] = round((hi / lo - 1) * 100, 2) if lo else None
        metrics["excess_vs_benchmark_pct"] = (
            round(metrics["total_return_pct"] - metrics["benchmark_buy_hold_pct"], 2)
            if metrics["benchmark_buy_hold_pct"] is not None else None)
    metrics["trades"] = trades
    metrics["cost_model"] = {"spread_bps": costs.spread_bps, "slippage_bps": costs.slippage_bps,
                             "commission_per_trade": costs.commission_per_trade,
                             "fx_spread_pct": costs.fx_spread_pct,
                             "round_trip_cost_pct": round(cost_pct, 3)}
    metrics["anti_lookahead"] = "signal at close t, execution at open t+1; signal fn sees bars[:t+1] only"
    return metrics


def _metrics(trades: list[dict[str, Any]], equity: list[float]) -> dict[str, Any]:
    rets = [t["net_pct"] for t in trades]
    wins = [r for r in rets if r > 0]
    losses = [r for r in rets if r <= 0]
    peak, max_dd = equity[0], 0.0
    for v in equity:
        peak = max(peak, v)
        max_dd = min(max_dd, (v / peak - 1) * 100)
    sharpe = None
    if len(rets) >= 5:
        mean = sum(rets) / len(rets)
        var = sum((r - mean) ** 2 for r in rets) / (len(rets) - 1)
        if var > 0:
            # ~25 trades/yr at 10-session holds -> annualize by sqrt(25)
            sharpe = round(mean / math.sqrt(var) * math.sqrt(25), 3)
    return {
        "trade_count": len(trades),
        "total_return_pct": round((equity[-1] - 1) * 100, 2),
        "win_rate_pct": round(len(wins) / len(rets) * 100, 1) if rets else None,
        "avg_win_pct": round(sum(wins) / len(wins), 3) if wins else None,
        "avg_loss_pct": round(sum(losses) / len(losses), 3) if losses else None,
        "avg_trade_pct": round(sum(rets) / len(rets), 3) if rets else None,
        "profit_factor": (round(sum(wins) / abs(sum(losses)), 3)
                          if wins and losses and sum(losses) != 0 else None),
        "max_drawdown_pct": round(max_dd, 2),
        "sharpe_trade_based_annualized": sharpe,
        "best_trade_pct": round(max(rets), 2) if rets else None,
        "worst_trade_pct": round(min(rets), 2) if rets else None,
    }


def walk_forward(bars: Sequence[Bar], folds: int = 4,
                 signal_fn: Callable[[Sequence[Bar]], float] = momentum_trend_signal,
                 costs: CostModel | None = None, **kw: Any) -> dict[str, Any]:
    """Expanding-window walk-forward: fold k tests on the next unseen slice.
    The signal has no fitted parameters, so this is pure OOS slicing; if
    parameters are ever tuned, tuning must use only data before each fold."""
    n = len(bars)
    if n < 200:
        return {"state": "unavailable", "reason": f"need >=200 bars, have {n}", "folds": []}
    fold_size = (n - 60) // folds
    results = []
    for k in range(folds):
        start = 60 + k * fold_size
        end = n - 1 if k == folds - 1 else start + fold_size
        res = run_backtest(bars, signal_fn, costs=costs, start_idx=start, end_idx=end, **kw)
        results.append({"fold": k + 1, "test_from": bars[start].date,
                        "test_to": bars[end].date,
                        **{m: res[m] for m in ("trade_count", "total_return_pct",
                                               "win_rate_pct", "profit_factor",
                                               "max_drawdown_pct", "avg_trade_pct")}})
    oos_trades = sum(r["trade_count"] for r in results)
    compounded = 1.0
    for r in results:
        compounded *= 1 + r["total_return_pct"] / 100
    return {"state": "ok", "folds": results, "oos_trade_count": oos_trades,
            "oos_compounded_return_pct": round((compounded - 1) * 100, 2),
            "note": "Each fold is out-of-sample relative to prior bars; no parameter fitting."}


def calibration(bars: Sequence[Bar],
                signal_fn: Callable[[Sequence[Bar]], float] = momentum_trend_signal,
                horizon: int = 10) -> dict[str, Any]:
    """Does a higher score actually predict a better forward return?
    Forward return measured from t+1 open to t+1+horizon close."""
    buckets: dict[str, list[float]] = {"<=-30": [], "-30..0": [], "0..30": [],
                                       "30..60": [], ">60": []}
    for i in range(60, len(bars) - horizon - 1):
        score = signal_fn(bars[:i + 1])
        entry = _adj_open(bars[i + 1])
        fwd = (_adj_close(bars[i + 1 + horizon]) / entry - 1) * 100 if entry else 0.0
        key = ("<=-30" if score <= -30 else "-30..0" if score <= 0 else
               "0..30" if score <= 30 else "30..60" if score <= 60 else ">60")
        buckets[key].append(fwd)
    out = {}
    for key, vals in buckets.items():
        out[key] = {"n": len(vals),
                    "avg_forward_pct": round(sum(vals) / len(vals), 3) if vals else None,
                    "hit_rate_pct": (round(sum(1 for v in vals if v > 0) / len(vals) * 100, 1)
                                     if vals else None)}
    hi = out[">60"]["avg_forward_pct"] or out["30..60"]["avg_forward_pct"]
    lo = out["<=-30"]["avg_forward_pct"]
    monotonic = (hi is not None and lo is not None and hi > lo)
    return {"horizon_sessions": horizon, "buckets": out,
            "score_separates_outcomes": monotonic,
            "note": "Overlapping windows; treat as calibration evidence, not independent trades."}


def paper_evaluate(recommendations: list[dict[str, Any]],
                   bars_by_ticker: dict[str, Sequence[Bar]],
                   costs: CostModel | None = None) -> dict[str, Any]:
    """Score past paper recommendations against subsequent bars.
    Each rec: {ticker, date, verdict, price}. BUY* = long paper trade held
    10 sessions; DON'T BUY/SELL evaluated as avoided return."""
    costs = costs or CostModel()
    rows = []
    for rec in recommendations:
        bars = list(bars_by_ticker.get(rec["ticker"], []))
        idx = next((i for i, b in enumerate(bars) if b.date >= rec["date"]), None)
        if idx is None or idx + 11 >= len(bars):
            rows.append({**rec, "state": "unavailable",
                         "reason": "insufficient bars after recommendation"})
            continue
        entry, exit_ = _adj_open(bars[idx + 1]), _adj_close(bars[idx + 11])
        fwd = (exit_ / entry - 1) * 100 - costs.round_trip_cost_pct()
        bullish = rec["verdict"] in ("BUY NOW", "BUY THE DIP")
        bearish = rec["verdict"] in ("DON'T BUY", "SELL", "TRIM")
        correct = (fwd > 0) if bullish else (fwd < 0) if bearish else None
        rows.append({**rec, "state": "ok", "forward_10s_pct_net": round(fwd, 3),
                     "direction_correct": correct})
    scored = [r for r in rows if r.get("direction_correct") is not None]
    return {"rows": rows, "scored": len(scored),
            "directional_accuracy_pct": (round(sum(r["direction_correct"] for r in scored)
                                               / len(scored) * 100, 1) if scored else None),
            "note": "Paper only; 10-session horizon; costs charged."}


def validation_verdict(full: dict[str, Any], wf: dict[str, Any],
                       calib: dict[str, Any]) -> dict[str, Any]:
    """Downgrade honestly when validation fails."""
    problems = []
    if full.get("trade_count", 0) < 10:
        problems.append(f"only {full.get('trade_count', 0)} trades: statistically thin")
    if (full.get("profit_factor") or 0) < 1.0 and full.get("trade_count", 0) >= 10:
        problems.append(f"profit factor {full.get('profit_factor')} < 1 after costs")
    if wf.get("state") == "ok" and wf.get("oos_compounded_return_pct", 0) <= 0:
        problems.append("out-of-sample compounded return <= 0")
    if calib.get("score_separates_outcomes") is False:
        problems.append("score does not separate forward outcomes in calibration")
    if (full.get("max_drawdown_pct") or 0) < -25:
        problems.append(f"max drawdown {full.get('max_drawdown_pct')}% is severe")
    grade = "pass" if not problems else "downgraded" if len(problems) <= 2 else "fail"
    return {"grade": grade, "problems": problems,
            "effect": ("Verdicts may use full conviction." if grade == "pass" else
                       "Conviction capped; treat BUY NOW as BUY THE DIP until revalidated."
                       if grade == "downgraded" else
                       "Do not act on this signal; research only until it revalidates.")}
