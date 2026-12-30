# Collaboration cycle 1 — independent validation and integration

## Scope and verdict
Muse supplied a ZIP with the exact same baseline commit, 40 passing member checksums,
research scripts, reports and output CSVs. No application patch was supplied; Muse explicitly
marked its engineering work unexecuted. No raw Yahoo or strategy sleeve inputs were bundled.
Reviewed the source as text and independently audited output arithmetic; did not execute Muse's
scripts or upload its ZIP, CSVs or any account information. No strategy is promoted.

## Why the two experiments differ
Our locked replay is 2015–2019 and 2020–2024-03-08 separately; it uses all 76 requested app
US equities, 74 available, 193,194 historical stock rows including the 2013+ warm-up. It has
13,041 scored predictions across the two evaluation windows. The primary 2020–2024 window
has 6,143 scored predictions, 269 selected (52.4% positive, 47.6% outperforming SPY after
0.30% assumed cost; estimated 60.4%; Brier skill -0.77%). Raw diagnostic portfolio +82.62%
vs buy-and-hold SPY +57.88%; adjusted sensitivity +30.90% vs adjusted SPY +68.13%.
Primary results were recomputed byte-identically. No proof of edge and no tuned parameters.
These data are from pinned research snapshots, not current quotes, include survivorship bias,
and do not represent a point-in-time constituent universe.

Muse selected the first 74 alphabetically eligible stocks from a different dataset (2018–2026),
used expanding training versus our rolling 520-bar app path, and compounded same-date trades
sequentially using full capital. Its implementation also omits benchmark gap checks and the
daily mark skips entry-day returns and cost. Therefore its compounded result/drawdown cannot
be compared to our portfolio. The supplied selected-rows CSV independently confirms 385
selections, 53.5% positive, 50.9% beat benchmark, mean excess -0.0311% per selection.
Sequential compounding is +62.68%; the disclosed settled selections grouped by common
entry/exit and equal-weighted only within that group give +107.30% and -33.20% endpoint
drawdown, **not** a complete portfolio: missing/reviewed trades are unavailable.
The 15 daily series match their claimed total returns and close-marked drawdowns, but we cannot
verify sleeve formation or the underlying point-in-time price data. E5 +142.31% vs SPY CAD
+174.43%, C08 +309.22% / -23.90% drawdown / Sharpe 1.06. C08 is survivorship-inflated
and tested on inspected dates, and no strategy met all aspirational gates. No promotion.

## New risk diagnostics, not a recommendation or fitted strategy
Same exact selections in the fixed replay; invest equal fractions of initial block cash at
second subsequent session open, mark daily closes for ten sessions, deduct assumed cost once
on entry, remaining cash earns zero. Skip incomplete blocks retrospectively (not a feasible
live decision). No intraday marking, taxes, FX, or dividends in raw run. The 10% cap and
50% exposure limit are illustrations chosen without optimizing; neither is enabled as a new
automated trade strategy. See daily-risk-results.json for all periods and adjusted results.

| 2020–Mar 2024 | Raw return | Daily max DD | Adjusted return | Daily max DD |
|---|---:|---:|---:|---:|
| Original | 82.62% | -53.73% | 30.90% | -58.63% |
| 50% max exposure | 40.94% | -30.86% | 19.35% | -34.57% |
| 10% per-position cap | 33.63% | -17.51% | 24.73% | -17.81% |
| Both | 33.28% | -17.51% | 20.96% | -17.21% |

## Engineering changes
- Discover and OMEGA history request 2y instead of 1y; 260 bars produced at most 16
  training examples, versus 38 at 520. Reject old one-year Discover cache for the new scan.
  No promise of 520 sessions or fresh two-year history from every provider.
- Detect invalid/conflicting OHLC records, preserve explicit Yahoo/CSV adjusted closes,
  no inferred adjustments or alteration of displayed provider closes. Preserve good long
  cache if short request finishes; invalidate future-dated cache entries.
- Evidence wrapper blocks stale, offline, demo, imported and mismatched completed-session
  recordings. It explains missing benchmark and too-short history; flags pending observation
  revisions rather than silently scoring them. Provider adjustment factor changes greater
  than 0.1% inside a newly settled observation cause review. This is a data-quality policy,
  not a fitted strategy. Older terminal observations are never overwritten.
- Chronological data and currency coverage remain provider-dependent. No verified full
  exchange holiday calendar or corporate-action feed; a provider can revise its history.
- Actual measured vs estimated hit diagnostic is explicitly inadequate below 20 selected
  records (not a sufficient sample for promotion); keep frozen forward-v1 model at weight 0.
- GENESIS scanner display orders NEXUS research tiers before coverage, de-duplicates, and
  gives authoritative reasons rather than misleading legacy green candidates. Document
  cash-only phone lab and unmonitored NAV/drawdown limits. No modifications to standalone
  GENESIS JS/Python backend, five portfolio rules, prior paper data, cron or Cloudflare.

## Unresolved and release gate
Muse raised further standalone GENESIS numeric, provider TTL and paper-lab issues: not
independently tested/fixed in this cycle, not running the package or altering frozen paper
portfolios. Need authoritative corporate-actions/calendar and broader Canadian sources,
complete Muse data/strategy sleeve definitions, and held-out or prospective evidence prior
to promotion. No real trades, capital allocation, monitoring, or model promotion.
This is an isolated engineering branch derived from the agreed baseline. Run Node tests and
real browser/mobile smoke on the exact resulting code before deploying/merging. Browser
launch in current execution environment failed due to missing Chromium binary; no false
claim of a fresh live-device test. Preserve original branch and baseline for Muse.

## Release follow-up (NEXUS 6.2)
The missing Chromium blocker was resolved using the available Playwright WebKit 26.5 engine.
The release build passed 72 offline tests and mock-provider browser smoke checks at 390x844
and 320x844. Both rendered 42 visible daily candles, labeled levels, local ledger, tagged
prospective observations, and no horizontal overflow or uncaught page errors. These are
automated browser checks, not a physical iPhone or real-provider reproduction.
The new prospective paired Form 4 study protocol is in research/PAIRED_STUDY_PROTOCOL.md.
Existing forward-v1 code and historical validation selections remain byte-identical. No
strategy promoted, no background service or old paper portfolio changed. The PWA cache
version is bumped to nexus-6.2 so online navigation can load the verified app shell.
