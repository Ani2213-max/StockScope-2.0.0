# OMEGA validation results — real fetched history, 2026-12-27

Method: Yahoo 5y daily bars (dividend-adjusted), signal = deterministic
trend/momentum score (SMA50/200, 20d return, RSI, extension), entry
score ≥30 at close t → fill open t+1 (anti-lookahead), exit score ≤0 next
open or 10-session max hold, costs = 5bp spread + 5bp slippage each side
(+0.5% FX spread each side for USD names in a CAD account), equity at
20% position fraction. Walk-forward = 4 expanding OOS folds.
Evidence: `omega-validation-2026-12-27.json`
(`python scripts/omega_validation_run.py`).

| Ticker | Bars | Trades | Strategy return | Win | Avg win/loss | PF | Max DD | Sharpe* | Bench B&H | Exposure | OOS compounded | Grade |
|---|---:|---:|---:|---:|---|---:|---:|---:|---:|---:|---:|---|
| NVDA | 1255 | 83 | 5.19% | 47.0% | 7.65% / -6.05% | 1.121 | -15.2% | 0.211 | 77.73% (SPY) | 55.8% | 3.64% | **downgraded** |
| AAPL | 1255 | 71 | -8.52% | 39.4% | 4.08% / -3.66% | 0.727 | -10.87% | -0.653 | 77.73% | 49.2% | -8.26% | **downgraded** |
| MSFT | 1255 | 69 | -13.74% | 33.3% | 3.22% / -3.20% | 0.505 | -13.74% | -1.370 | 77.73% | 47.2% | -12.86% | **fail** |
| TSLA | 1255 | 65 | -10.49% | 35.4% | 11.03% / -7.17% | 0.843 | -21.46% | -0.323 | 77.73% | 39.5% | -13.02% | **fail** |
| SHOP.TO | 1255 | 76 | 5.66% | 46.1% | 8.09% / -6.08% | 1.135 | -12.56% | 0.244 | 84.72% (XIC.TO) | 47.8% | 7.38% | **downgraded** |
| TD.TO | 1255 | 72 | 6.67% | 51.4% | 3.08% / -2.31% | 1.410 | -4.31% | 0.667 | 84.72% | 49.5% | 5.69% | **downgraded** |

*Sharpe is trade-return based, annualized at ~25 trades/yr; labelled as such.

## Verdict — downgraded, honestly
**Zero of six names pass.** MSFT/TSLA fail (PF <1, OOS ≤0, calibration
does not separate). Calibration shows low-score buckets often had equal
or better 10-session forward returns than high-score buckets (e.g.
SHOP.TO ≤-30: +4.40% avg vs >60: +0.48%) — in a bull market, buying
weakness beat chasing strength, and this signal chases strength.

Consequences already encoded: `validation_verdict()` returns
pass/downgraded/fail with named problems; downgraded caps conviction
(BUY NOW → BUY THE DIP), fail means research-only. The signal was **not**
re-tuned on this same data to manufacture a pass — that would be
in-sample overfitting. Any future signal change must be validated on
data after the change (paper evaluation) before conviction is restored.

Scope limit: this validates the technical signal only. The full agent
report adds fundamentals/smart-money/catalyst evidence that cannot be
backtested point-in-time with free data without lookahead; it is
paper-evaluated going forward (`paper_evaluate`), not backtest-claimed.
Benchmark is 100% buy-and-hold vs ~40–56% strategy exposure, shown for
context, not as a like-for-like race.
