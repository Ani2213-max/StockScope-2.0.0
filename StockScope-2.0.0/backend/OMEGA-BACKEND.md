# StockScope OMEGA — Backend

Layered on the Daily Intelligence backend (copy; live branch untouched,
nothing pushed). Research/paper-trading only. Free/no-card: no host, no
spend, no signup, no broker, no live orders, **no CORS proxies in backend**
(enforced by `assert_no_proxy`).

## Package `app/omega/`
| Module | What |
|---|---|
| `core.py` | Honest states (`ok/stale/unavailable/neutral/negative/positive`), structured `ProviderError`, ticker validation, CA/US holiday calendar + session state, bar staleness (weekend ≠ stale), stdlib indicators |
| `resilience.py` | Token bucket, TTL cache (+stale reads, disk persistence/restart), circuit breaker (half-open), exp backoff + full jitter, in-flight dedupe, provider health |
| `providers.py` | Yahoo chart/quote, Stooq CSV, SEC EDGAR (submissions/companyfacts/Form 4 XML/13F-delayed/13D-G/8-K), StockTwits, Frankfurter FX, Treasury FiscalData, FRED keyless CSV; failover hub; unavailable-source registry |
| `research.py` | Findings `{source,date,relevance,confidence,impact,confirmed/reported/rumor}`, insider cluster, 8-K item severity, volume anomaly, macro, competitors map, earnings/analyst honest-unavailable |
| `agents.py` | 12 deterministic agents (Technical, Valuation, Quality, SmartMoney, Catalyst, Sentiment, MacroSector, VolumeLiquidity, Earnings, RelativeStrength, Risk, **CriticalReview**) + Director (composite, coverage, dissent, conviction cap) |
| `recommendation.py` | Verdict incl. `INSUFFICIENT EVIDENCE`, technical-only label, valuation, overextension, entry/pullback, S/R, targets, invalidation, R:R, 5–10 session hold, catalysts, scenarios, confidence+coverage, change conditions |
| `scanner.py` | Transparent CA (30) / US (30) ranking; published weights; score re-derivable from factors |
| `profile.py` | $500–1000 CAD/mo realism, required-return solver, risk-based sizing with FX/fees, CA tax notes, no leverage |
| `alerts.py` | Dedupe/cooldown/threshold-crossing alerts, persistent state, Toronto holiday-aware scheduler — **code only, not hosted** |
| `validation.py` | Backtest/walk-forward/OOS/paper, costs (spread/slippage/fees/FX), drawdown/PF/Sharpe/win/avg/benchmark/calibration, anti-lookahead (signal close t → fill open t+1) |
| `security.py` | Bearer auth (fail-closed in production), rate limit, input/env validation, secret redaction, prompt-injection guard, structured JSON logs, health |
| `engine.py` / `api.py` | Orchestration + FastAPI router `/api/omega/*` (wired optionally in `app/main.py`; failure cannot break existing API) |

## Endpoints
`GET /api/omega/health` (no secrets), `/session`, `/report/{ticker}`,
`/quote/{ticker}`, `/scanner?market=CA|US`, `/validation/{ticker}`,
`/sources`, `/alerts/schedule`; `POST /profile/realism`,
`/profile/position-size`, `/portfolio/review`, `/alerts/rules`.
Auth: `OMEGA_API_TOKEN` bearer (required when `OMEGA_ENV=production`).

## Run
```bash
python -m pytest tests/test_omega_*.py -q      # OMEGA suite
python -m pytest tests/ -q                      # full suite
python scripts/omega_live_probe.py --json out.json
python scripts/omega_validation_run.py --json out.json
uvicorn app.main:app --port 8000                # local only; not hosted
```

## Evidence (2026-12-27, this VM)
- Live probe: `docs/omega-live-probe-2026-12-27.json`
- Validation: `docs/omega-validation-2026-12-27.json`, summary in
  `docs/omega-validation-results.md`
- Provider matrix + unavailable-source proof: `docs/omega-providers.md`
- Backup/migration/rollback: `docs/omega-operations.md`

## Honest limits
- SEC EDGAR returned 403 "Request Rate Threshold Exceeded" from this VM's
  shared egress IP (both `www.sec.gov` and `data.sec.gov`), and Stooq
  returned a JS bot-check page. Code paths are fixture-tested; live SEC/
  Stooq success must be re-probed from a non-blocked network (e.g. Ani's
  laptop). Until then US reports are labelled technical-only.
- Validation: the technical signal **fails/downgrades** on most names
  (see results doc). Verdicts are research, not a proven edge.
- Scheduler/alerts/email/push: not hosted. Nothing sends anything.
