# StockScope GENESIS — live publish record & rollback

**Live link:** https://ani2213-max.github.io/StockScope-2.0.0/
**Authorization:** Ani, 2026-12-27 — "do everything": publish GENESIS experimental/paper to the live
branch `feature/galaxy-infinity` (GitHub Pages `docs/`), honesty labels on, main untouched, no spend, no deletions.
**Prior live (rollback target):** `e9e496c4ff4d50aa4ab84a73d62a30853dfba3c3` (OMEGA,
docs/index.html sha256 `8fd7d67a489c210af13f4f7c62fb30da978f727e893fa1c45abef246c8d300d9`, verified
byte-identical to Pages before publish).
**GENESIS source:** `genesis-rc1` @ `b3235a8dbbcde26d46d12f028584ac3935e6750e` (score defect fixed),
completed as `genesis-live-1` in this publish. **Main:** `bd10414` untouched.

## What shipped (integrated, not a downgrade)
The live app keeps every OMEGA/Daily-Intelligence feature (Discover 61 CA + 80 US, company-name
search, live free-relay research with 429 cooldowns/cache/stale labels, Smart Money, agents,
portfolio/plan/journal/alerts) and adds GENESIS on top (header **G**, Today entry, persistent banner):
- Honesty banner everywhere: EXPERIMENTAL · PAPER ONLY · UNTESTED; original engine failed
  validation (-28% vs +128.7%); default **NO QUALIFYING OPPORTUNITY**; legacy score record-only (IC~0).
- Live scanner/research real inputs: `analyseSymbol` + `fetchLinked` mapped via `gCandidateFromLive`;
  relay failure = UNAVAILABLE + SENTINEL DATA_ERROR veto, never invented bars/coverage.
- Institutional/news coverage display: news/social/insider-institutional/events/fundamentals each
  AVAILABLE|UNAVAILABLE with score + evidence count; 13F labelled delayed; SEDAR+/SEDI unavailable (CA).
- VAULT complete: cash/monthly/months/goal/income/expenses/debt/holdings/max-position/max-drawdown/FX,
  phone-only; emergency months, debt/income, net worth, required return, whole-share sizing,
  $500–$1,000/mo capital-at-7% realism (~$85,714/$171,429 CAD).
- 9 services with measurable metricLabel/metricValue each (verdict, legacy score, veto codes,
  coverage %, linked score, candidate bar, position cap %, paper elapsed days, missing fields).
- Paper lab: 5 frozen portfolios from 2026-12-27T08:15:03Z, elapsed computed, cash decisions ledgered
  (tamper-evident, NOT independent).
- PWA: GENESIS manifest, service worker `stockscope-genesis-live-1` (offline shell, relay data never
  cached), safe-area, dark/light theme (system default + toggle, persisted).
- Notifications UI + email status: inbox unread, quiet hours; closed-app email schedule
  (weekday 08:00 Toronto + hourly meaningful-change) configured outside public code; push UNAVAILABLE
  (no hosted server, free/no-card). Backend code in `genesis/backend/` is local-only, NOT hosted.
- Parity: `genesis/spec/parity-vectors.json` executed by BOTH JS and Python suites
  (decision/vault/paper/scanner/votes/vault-complete/coverage/candidate/relay/Yahoo vectors).
- Standalone preview: `genesis/preview.html` (price-only live fetch via free relays w/ cooldown+cache,
  labelled; full linked coverage is in the integrated live app).

## Rollback (no deletions needed)
Restore the two parity files from prior live commit `e9e496c` on `feature/galaxy-infinity`:
`docs/index.html` and `StockScope-Safari.html` (sha256 above), plus `docs/manifest.webmanifest`
and `docs/sw.js` from that commit (bump SW cache name so phones drop the GENESIS shell).
`genesis/` folder can stay — it does not affect the live app. Main is never touched.
Equivalent: revert the GENESIS-live commit on `feature/galaxy-infinity` in GitHub, then verify
Pages serves sha256 `8fd7d67a…` again.

## Limits (honest)
No proven edge; paper/experimental only; free relays delayed/429-prone; backend not hosted;
no closed-app push; Ani's physical-iPhone check still decides usability; screenshots are
synthetic-labelled, not iPhone captures.
