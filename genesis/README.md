# StockScope GENESIS — EXPERIMENTAL / PAPER ONLY (live-1)
Original engine FAILED validation (-28% vs +128.7% benchmark). Nothing here is proven or advice. No broker.
- Live: https://ani2213-max.github.io/StockScope-2.0.0/ (branch `feature/galaxy-infinity`, Pages `docs/`),
  authorized by Ani 2026-12-27. Prior live OMEGA `e9e496c` is the rollback target — see GENESIS-LIVE.md.
  Main (`bd10414`) untouched; no spend/hosting/deletions.
- Integrated live app = OMEGA features preserved + GENESIS layer (header G): SENTINEL veto,
  NO QUALIFYING OPPORTUNITY default, 9 measurable services, VAULT complete, coverage display,
  paper lab, notifications/email status, dark/light + safe-area + offline PWA.
- Live data: free relays with rotation, persisted 429 cooldowns, cache/stale labels; failure =
  UNAVAILABLE + veto, never invented. Legacy composite score record-only (IC~0), never a gate/rank.
- Single source of truth: `spec/genesis-spec.json`; `spec/parity-vectors.json` executed by BOTH suites.
- Tests: `node tests/genesis.test.js` · `python3 -m unittest tests.test_genesis_backend` (from genesis/).
  Standalone preview rebuild: `python3 src/build.py` → `docs/index.html` (= `genesis/preview.html` in repo).
- Backend `backend/genesis/` stdlib-only, locally tested, **NOT HOSTED** (no spend/card/hosting):
  providers, backoff, circuit breaker, TTL cache, health, scheduler, fail-closed auth, paper lab,
  SHA-256 hash-chain ledger (tamper-evident, NOT independent), export/backup.
- Screenshots are labelled synthetic mocks, NOT iPhone captures.
