#!/usr/bin/env python3
"""Run OMEGA validation on real fetched history for the required tickers.
Usage: python scripts/omega_validation_run.py [--json out.json]"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.omega.providers import OmegaProviderHub
from app.omega.validation import (CostModel, calibration, run_backtest,
                                  validation_verdict, walk_forward)

TICKERS = ["NVDA", "AAPL", "MSFT", "TSLA", "SHOP.TO", "TD.TO"]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--json", default=None)
    ap.add_argument("--range", default="5y")
    args = ap.parse_args()
    hub = OmegaProviderHub()
    bench_us = hub.get_bars("SPY", args.range).data
    bench_ca = hub.get_bars("XIC.TO", args.range).data
    out: dict = {}
    for ticker in TICKERS:
        env = hub.get_bars(ticker, args.range)
        bars = env.data or []
        bench = bench_ca if ticker.endswith(".TO") else bench_us
        # Align benchmark by date for buy-hold comparison window
        dates = {b.date for b in bars}
        bench_aligned = [b for b in (bench or []) if b.date in dates]
        fx = 0.5 if ticker.endswith(".TO") is False else 0.0  # USD names: FX spread for CAD account
        costs = CostModel(commission_per_trade=0.0, spread_bps=5, slippage_bps=5,
                          fx_spread_pct=fx)
        full = run_backtest(bars, costs=costs, benchmark_bars=bench_aligned or None)
        trades = full.pop("trades")
        wf = walk_forward(bars, costs=costs)
        calib = calibration(bars)
        verdict = validation_verdict(full, wf, calib)
        out[ticker] = {"provider": env.provider, "bars": len(bars),
                       "bars_state": env.state.value,
                       "first_bar": bars[0].date if bars else None,
                       "last_bar": bars[-1].date if bars else None,
                       "backtest": full, "walk_forward": wf,
                       "calibration": calib, "verdict": verdict,
                       "sample_trades": trades[:3]}
        print(f"{ticker:9s} bars={len(bars)} {out[ticker]['first_bar']}..{out[ticker]['last_bar']} "
              f"trades={full['trade_count']} ret={full['total_return_pct']}% "
              f"win={full['win_rate_pct']}% PF={full['profit_factor']} "
              f"maxDD={full['max_drawdown_pct']}% Sharpe={full['sharpe_trade_based_annualized']} "
              f"bench={full.get('benchmark_buy_hold_pct')}% "
              f"OOS={wf.get('oos_compounded_return_pct')}% grade={verdict['grade']} "
              f"problems={verdict['problems']}")
    if args.json:
        Path(args.json).write_text(json.dumps(out, indent=2, default=str))
        print(f"wrote {args.json}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
