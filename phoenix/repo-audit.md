# StockScope — Repo / Architecture Audit (PROJECT PHOENIX, 2026-12-27)

Scope: live app https://ani2213-max.github.io/StockScope-2.0.0/ (branch
`feature/galaxy-infinity`, task-stated head e9e496c), local trees
`stockscope-omega/`, `stockscope-daily-intelligence-integrated/`,
`stockscope-pages-publish/`, `stockscope-galaxy-infinity/`.
Method: file inventory + source inspection (counts below measured 2026-12-27).
**Verdict up front: the original decision engine FAILED validation
(−28% vs +128.7% benchmark, per PHOENIX checkpoint / time-machine evidence).
Nothing in the current app may be presented as proven. PHOENIX is
EXPERIMENTAL / PAPER only, SENTINEL-vetoed, with NO QUALIFYING OPPORTUNITY
as a valid default.**

## Map

| Layer | What exists | State |
|---|---|---|
| Frontend (live) | Single-file parity app `docs/index.html` = `StockScope-Safari.html`. OMEGA local build 365 KB, ~195 JS functions, built on live head d9a8f81 (base kept verbatim in omega tree). Verdict-first Today/Discover/Research/Portfolio/Plan, name+ticker search, Daily Intelligence feed, ULTRON guidance panel. | Working on iPhone per Ani reports 2026-12-26, with relay fragility (below). Dark only — no `prefers-color-scheme`/light theme. Safe-area insets present (8 refs). |
| PWA | OMEGA added `manifest.webmanifest`, `sw.js` (network-first nav, offline shell, cross-origin data never SW-cached), 192/512/maskable/apple-touch icons. | Sound design. Standalone Safari file references manifest/SW relatively — install/offline only under `docs/`. |
| Backend | FastAPI app, 49 Python modules (omega tree), 33 routes in `main.py` + `app/omega/` package (core, engine, agents, recommendation, scanner, research, providers, resilience, security, profile, alerts, validation, api) wired via router include. Daily-Intelligence modules: events, who_buying, leads, daily_today, decision_unified, monitor_policy, local_edition, paper_eval. | **Not hosted.** Fly deleted 2026-12-25; no free/no-card host fits scheduler+push. Backend is dead weight for the live product until hosting is approved — but it is the tested reference implementation. |
| API | `/api/today`, `/api/feed`, decision/research/portfolio/paper/alert endpoints (backend only). Live app calls Yahoo/SEC/StockTwits directly through CORS relays. | Two parallel implementations of the same logic (JS single-file vs Python backend) = drift risk; parity maintained by hand + contract tests. |
| DB | SQLite (backend, migration v9), phone `localStorage` (live: watchlist, holdings, journal, relay cooldowns, optional JARVIS/Ollama endpoint). | Live data is phone-only: no sync, no backup except export/import. Acceptable for free route; must be stated plainly. |
| Decision engine | Decision Engine v2 composite (trend/momentum/volume/RS/quality/valuation/catalyst) → BUY NOW/BUY THE DIP/HOLD/TRIM/SELL/DON'T BUY; OMEGA coverage gates cap confidence, missing ≠ neutral. | **FAILED out-of-sample validation (−28% vs +128.7%).** Decisive verdicts fixed the "always wait" UX failure but decisiveness ≠ edge. Any BUY NOW labelling without an experimental/paper banner is misleading. This is the #1 defect PHOENIX corrects. |
| Research | Linked signals: news sentiment, StockTwits, SEC Form 4 insider/cluster, 13D/G, 8-K, dilution, XBRL; coverage %; 22% blend; evidence-vs-setup state. | Good honesty mechanics (denial corrections, stale quarantine, delayed-13F labels). Coverage often thin via relays; scores must stay capped. |
| Portfolio / paper | Portfolio + Plan/journal in live app; backend `paper.py`/`paper_eval.py`. | No frozen-version paper lab, no immutable prediction ledger, no champion/challenger tracking in live app — PHOENIX adds these (local). |
| Auth | Backend owner auth (legacy shared-key removed); live app has none (static, phone-local). | Correct for free route. Optional JARVIS/Ollama URL in localStorage only — never in repo. |
| Deploy | GitHub Pages from `feature/galaxy-infinity` `docs/`; main untouched at v3.7.0 bd10414. Email alerts via Muse mailbox (weekday 08:00 Toronto + hourly meaningful-change) replace closed-app push. | Merge-to-main, hosting, spend: NOT approved. Workflow-file parity blocked (GitHub App lacks workflows permission). |
| Tests | Backend 32 test files (316 passed/1 skipped at Daily-Intelligence integration; db.py flake fix 393cba9, CI unconfirmed); OMEGA node tests; market-calendar 11/11. | Tests prove mechanics, not market edge — the failed validation proves that gap. WebKit/browser tests skip without playwright. |
| Providers | Yahoo via CORS relays (corsproxy.site/.net first, rotation, persisted 10-min 429 cooldowns, cache/stale labels, labelled snapshot fallback for 10 majors); SEC EDGAR; StockTwits. | Fragile by nature: shared relay IPs get rate-limited (Ani hit 502s then 429s 2026-12-26). Budget concurrency; never race relays. |
| Security | No secrets in static app; secrets server-side rule; holdings kept out of public repo; snapshot-push excludes sync metadata. | Watch: relay responses must be content-validated; user-entered JARVIS endpoint is a phone-local trust decision; no CSP in single file (inline JS makes strict CSP impractical — noted, not fixed). |

## Redundant / broken / misleading

1. **MISLEADING (critical):** decisive BUY NOW/SELL verdicts from an engine
   that failed validation, with no experimental labelling in the live UI.
2. **Redundant trees:** 4+ local copies of overlapping code
   (galaxy-infinity 411 MB incl. venv junk — 4,166 .py mostly site-packages;
   daily-intelligence-integrated 425 files; pages-publish stale 80b6eb5-era
   290 KB copy; omega 194 files). Only omega tracks the live head. Stale
   copies invite publishing a regression (already nearly happened once).
3. **Broken/unhosted:** entire backend + scheduler + webpush/FCM modules
   cannot run on the free route; `fly.toml`/Dockerfiles reference a deleted
   Fly account. Keep as reference, label NOT HOSTED.
4. **Drift:** JS engine vs Python engine duplicated; omega frontend base
   pinned to d9a8f81 while live head moved to e9e496c — rebase before any
   publish.
5. **Missing:** light theme, frozen paper lab, immutable prediction ledger,
   champion/challenger, SENTINEL veto as a hard gate, NO QUALIFYING
   OPPORTUNITY default, data-source status panel, risk-controls UI.
6. **Fragile:** relay dependency; Discover scan (141 names) can exhaust
   relay budget; snapshot fallback covers only 10 majors.

## PHOENIX response (this RC)
Feature-flagged overlay on the OMEGA parity file (base features preserved),
EXPERIMENTAL/PAPER banner everywhere, 14 deterministic agents labelled
UNTESTED, SENTINEL hard veto, NO QUALIFYING OPPORTUNITY default, VAULT
$500–$1,000 realism, CAD paper lab with costs/FX + frozen version +
hash-chained immutable prediction ledger, champion/challenger, data-source
status, risk controls, dark+light, safe-area, manifest/SW offline.
Backend phoenix modules (stdlib-only, locally tested, NOT hosted).
No merge to main, no live publish, no spend — RC branch/local preview only.
