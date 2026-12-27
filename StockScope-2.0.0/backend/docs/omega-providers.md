# OMEGA provider matrix — live probe 2026-12-27 (this VM, bounded GETs)

Evidence file: `omega-live-probe-2026-12-27.json`
(`python scripts/omega_live_probe.py`). Last bar everywhere: 2026-12-24
(Dec 25 holiday, Dec 26–27 weekend — correctly **not** stale).

| Provider | Endpoint | Live result |
|---|---|---|
| Yahoo chart | `query1.finance.yahoo.com/v8/finance/chart/{t}` | ✅ NVDA 128 bars (6mo), last 2026-12-24 close 141.83 |
| Yahoo quote | chart meta | ✅ AAPL 345.67 USD, +5.15% |
| Stooq CSV | `stooq.com/q/d/l/?s=shop.to&i=d` | ⚠️ HTTP 200 **JS bot-check page**, not CSV, from this network. Parser rejects as `http_403` (blocked ≠ no data). Failover falls to Yahoo. Re-probe from residential IP. |
| SEC submissions | `data.sec.gov/submissions/CIK##########.json` | ⚠️ **403 "Request Rate Threshold Exceeded"** from this VM's shared egress IP (also `www.sec.gov/files/company_tickers.json`). Polite UA declared; negative-cached 10 min so we never hammer. Fixture-tested; curated CIK fallback included. |
| SEC companyfacts | `data.sec.gov/api/xbrl/companyfacts/...` | ⚠️ same 403 |
| SEC Form 4 / 13F / 13D-G / 8-K | Archives XML + submissions index | ⚠️ same 403; parsers fixture-tested, 13F labelled delayed ≤45d |
| StockTwits | `api.stocktwits.com/api/2/streams/symbol/NVDA.json` | ✅ 30 msgs, 12 bullish / 1 bearish / 17 untagged (92.3% of tagged) — rumor-grade |
| Frankfurter FX | `api.frankfurter.dev/v1/latest?base=USD&symbols=CAD` | ✅ USD/CAD 1.4364 (2026-12-24, ECB reference) |
| Treasury FiscalData | `api.fiscaldata.treasury.gov/.../avg_interest_rates` | ✅ 12 rows, latest 2026-11-30 |
| FRED keyless CSV | `fred.stlouisfed.org/graph/fredgraph.csv?id=DGS10/VIXCLS` | ✅ DGS10 5.02% (2026-12-22), VIX 15.68 (2026-12-23). No API key needed. |

## Accurately unavailable (probed, not assumed)
| Source | Probe | Conclusion |
|---|---|---|
| Reddit | `reddit.com/r/stocks/search.json` → **403** | Unauthenticated JSON blocked; API needs OAuth app approval. Unavailable. |
| X/Twitter | `api.twitter.com/2/tweets/search/recent` → **401** | Paid/authenticated only. Unavailable. |
| SEDAR+ | portal → **200 HTML** | Interactive portal, **no free public API**; not scraped. CA filings unavailable (SEC only for cross-listed). |
| Options flow | Yahoo options → **401 Invalid Crumb** | OPRA licensed; no legitimate free feed. Unavailable. |
| Analyst estimates | — | Licensed consensus data; no free legitimate feed. Unavailable, never fabricated. |
| Short interest | — | FINRA bi-monthly files/API registration; not a live free feed. Unavailable. |

## Resilience behaviour (tested)
Failover Yahoo→Stooq; stale-cache fallback labelled `stale`; 403/429 opens
circuit breaker + negative cache; token-bucket local rate limit fails over
instead of queueing; exp backoff + full jitter; in-flight dedupe (5
concurrent → 1 execution); TTL cache survives restart via disk JSON;
provider health snapshot at `/api/omega/health`.
