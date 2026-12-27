# StockScope GENESIS — live publish record & rollback

## GENESIS live-3 · Discover signals · 2026-12-27

[US Discover](https://ani2213-max.github.io/StockScope-2.0.0/#discover-us) and
[Canadian Discover](https://ani2213-max.github.io/StockScope-2.0.0/#discover-ca) combine GENESIS and OMEGA Command Centre on each result.
The previous stand-alone pages are still available.

- Tap **Entry**, **Watch**, **Risk** or **Blocked** to narrow the results. **All** includes stocks awaiting evidence. Filter by ticker or company, use the daily screener, or open the pinned watchlist.
- Tap **Signal details** for the dated price, evidence coverage, GENESIS votes, Command Centre analysis, model zone, stop and target. Source links appear when available. Tap the ticker for the chart.
- **Check next** prioritizes one stock. **Recheck** refreshes its research. **Rescan** requests daily data again. Two companies can be checked at once. The queue backs off after repeated source failures and pauses when hidden.
- A paper entry needs a GENESIS candidate (at least 70% weighted coverage and 60/100 evidence score), no SENTINEL veto, a valid daily plan, favorable Command Centre timing inside the zone and fewer than three opposing agents. Saved stops and holding warnings take precedence over entries. A missing source never counts as support.
- Signals use dated daily history and research. A streamed trade updates the quote separately. Research checks expire after 10 minutes and daily price fetches after 25 minutes. Individual sources may use longer caches, with dates in the details. Missing or stale data can leave an entire market without a paper entry.

This release is experimental and paper only. Investment performance remains untested. There is no order submission.

### Verification and rollback

Run `node --test tests/*.cjs`, `node genesis/tests/genesis.test.js`, `python3 -m unittest discover -s genesis/tests`
and `cmp docs/index.html StockScope-Safari.html`. The service worker cache is `stockscope-genesis-live-3-discover-1`.
To restore the previous web app, restore both HTML files and `docs/sw.js` together from `7e27e238`.

## GENESIS live-2 · price charts · 2026-12-27

[Open StockScope Research](https://ani2213-max.github.io/StockScope-2.0.0/#research) and select a listing.
Interactive charts are bundled in the page and work with existing daily history and CSV imports.
The chart includes candlesticks, line mode, volume, EMA 20, RSI 14 and MACD. Open **Daily plan chart**
to view the original 50-day average, zone, stop and target.

### Using the feed

1. Choose **Connect live US prices** and enter a personal key from the [Finnhub dashboard](https://finnhub.io/dashboard). Never paste the key in an issue or commit.
2. Keep one tab visible and open a US listing such as NVDA. **1m** groups trades received by that tab into one-minute candles. The first and resumed minutes can be incomplete. Gaps are left unfilled. **Live** requires an open socket and a trade within 90 seconds. The initial quote is a timestamped snapshot.
3. Set **Price alert** to record the next qualifying trade in the inbox. Only one pending threshold per symbol is kept. Thresholds persist, but monitoring pauses while hidden, disconnected or offline. Reloading requires reconnecting.
4. **5m** groups observed trades into five-minute candles. With no observed trades it requests a separate delayed Yahoo series about every 90 seconds in the foreground during market hours. If unavailable, the chart keeps the daily history visible. **1M–2Y** use daily history. The latest daily candle can include observed trades. Existing daily volume is kept to avoid double counting. Canadian listings stay on delayed data and never lose their exchange suffix.

The key lives in memory and goes directly to Finnhub via its WebSocket URL and HTTPS quote header.
It may be visible in the device's network inspector. It is excluded from storage, public relays and exports.
One connection covers up to 50 distinct US symbols, in order of current selection, alerts, holdings, pins and saved setups.
A price update does not rewrite a daily score, the GENESIS paper ledger or any order. There is no brokerage connection.

### Verification and rollback

Run from the repository root with Node 22+ and Python 3.

```sh
node --test tests/*.cjs
node genesis/tests/genesis.test.js
python3 -m unittest discover -s genesis/tests
cmp docs/index.html StockScope-Safari.html
```

WebKit and Chromium checks used simulated trades, fixture histories and an offline shell. Physical iPhone and personal-account feed verification remain separate.
Both HTML files contain the unmodified TradingView Lightweight Charts 5.4.0 standalone production bundle
(SHA-256 `c46c8cf0ece6dbb2c827220ac3c4f530b839766b3f87ec604c6e4a4587f48cbd`) and its notices.
The service worker cache is `stockscope-genesis-live-2-charts-2`. To restore live-1, take both HTML files and
`docs/sw.js` from `002099ce6bd9aea5c5f010bc23409c363c6d3ec1` on the Pages branch, give the restored worker a new cache name, and leave local records intact.

## Previous release · GENESIS live-1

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
