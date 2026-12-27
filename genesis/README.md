# StockScope GENESIS RC1 — EXPERIMENTAL / PAPER ONLY
Original engine FAILED validation (-28% vs +128.7% benchmark). Nothing here is proven or advice. No broker.
- Verified 2026-12-27 via GitHub connector: live `feature/galaxy-infinity` @ e9e496c, `phoenix-rc1` @ e20d5aa. Live app untouched by this work.
- Preview locally: open `docs/index.html` (Galaxy nav HOME/OPPORTUNITIES/PORTFOLIO/INTELLIGENCE/GENESIS CHAT/PAPER LAB/CONTROL, dark/light, safe-area, offline PWA manifest+SW).
- Single source of truth: `spec/genesis-spec.json`; `spec/parity-vectors.json` executed by BOTH JS and Python suites.
- Rebuild: `python3 src/build.py` · Tests: `node tests/genesis.test.js` (24) · `python3 -m unittest tests.test_genesis_backend` (17).
- 9 deterministic services: GENESIS PRIME, QUANTUM, SENTINEL (veto), NEXUS, PULSE, RADAR, VAULT (phone-only profile), CHRONOS, ARGUS. Default: NO QUALIFYING OPPORTUNITY.
- Backend `backend/genesis/` stdlib-only, locally tested, **NOT HOSTED** (no spend/card/hosting approved): provider adapters, priority queue, backoff, circuit breaker, TTL cache, health, scheduler, fail-closed auth, automated paper lab (original/phoenix/genesis/passive/risk-matched, frozen versions, explicit cash decisions, prospective start 2026-12-27T08:15:03Z, no fabricated elapsed), SHA-256 hash-chain ledger (tamper-evident, NOT independent), export/backup with checksum.
- Screenshot `screenshots/genesis-synthetic-390x844.png` is a labelled synthetic mock, NOT an iPhone capture.
- Gates: no spend/signup/card, no broker, merge-to-main/hosting/deletions NOT approved, RC branch only. See PUBLISH-DECISION.md.
