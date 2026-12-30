# StockScope NEXUS 7.0 | Forecast validation

**Decision: keep at zero trading weight.** Probability error decreased from 6.2 in all six 10-session comparisons. The main test still favored a constant 50% guess over either model. Stock ranking deteriorated in the main period. No horizon qualified for trading.

## Reading the results

The frozen [protocol](NEXUS7-PROTOCOL.md) was committed in a6dd4e8aa48db1f08b40ded27bda3f006056a364 before scoring. The [full results](nexus7-results.json) include all 18 runs, score bins, variants, sensitivity tests and omitted dates. The replay uses the same forecast code as the Safari page. The pre-existing 6.2 results reproduced byte for byte on the pinned normalized inputs. The isolated earlier stress window uses a longer warm-up. A comparison assertion caught an initial difference of two old selections when earlier data entered the 2015 warm-up. Restoring its original 2013 start reconciled the old forecasts. All matching 10-session controls now reproduce the archived selection counts, hit rates and Brier errors. No model setting was tuned after evaluation.

The tracked event is outperforming SPY after a 0.30% assumed round trip, from the second subsequent session open through the tenth session close including entry. All scores use decimal returns. Brier error is the mean squared probability error. Lower is better. A 50% forecast scores 0.2500 for any binary sample. That simple extra diagnostic is shown for perspective. The registered control is each stock's smoothed prior rate.

| Window | Basis | Outcomes | Ticker prior | 6.2 | 7.0 | 7.0 rank correlation | Top five vs eligible, pp per period (95% interval) |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 2008–12 | Provider | 6,076 | 0.2557 | 0.2572 | 0.2509 | 0.008 | +0.03 [−0.54, +0.54] |
| 2008–12 | Adjusted | 6,076 | 0.2556 | 0.2571 | 0.2507 | 0.007 | −0.07 [−0.56, +0.40] |
| 2015–19 | Provider | 6,898 | 0.2533 | 0.2547 | 0.2499 | 0.057 | +0.39 [+0.02, +0.76] |
| 2015–19 | Adjusted | 6,898 | 0.2533 | 0.2548 | 0.2499 | 0.048 | +0.24 [−0.11, +0.59] |
| 2020–8 Mar 2024 | Provider | 6,143 | 0.2552 | 0.2572 | 0.2514 | −0.026 | −0.02 [−0.57, +0.50] |
| 2020–8 Mar 2024 | Adjusted | 6,143 | 0.2556 | 0.2577 | 0.2516 | −0.032 | +0.10 [−0.53, +0.71] |

The 62,128 scored stock/date/horizon cases on provider prices were also run on adjusted prices. The windows, symbols, price bases and horizons share information. They do not represent 124,256 independent trades. All 74 available names in the 76-stock US basket were attempted. BRK-B and DEFT had no files. Today's basket and sector labels introduce survivorship and selection effects. Both SPY sources are third-party snapshots. Their calendars were intersected. A missing date in both sources would be invisible.

## Which changes helped

The primary 10-session run had 87 signal dates. The comparisons below share the same 6,143 scored outcomes. The two stock-only models differ in the sampling anchor as well as the strength representation.

| Change | Brier error |
| --- | ---: |
| Original 6.2 rule | 0.257202 |
| Continuous relative strength | 0.256539 |
| Pool market, group and stock histories | 0.252331 |
| Add relative strength versus sector peers | 0.252352 |
| Add current market direction and volatility | 0.251765 |
| Give newer history more weight | 0.251428 |

Pooling accounted for the largest reduction in this sequence. Sector adjustment slightly increased error. The final estimate improved by 2.24% relative to 6.2 and 1.49% relative to the ticker prior. The date-weighted Brier improvement versus the ticker prior had a 95% interval of +0.00124 to +0.00659. The estimate averaged 51.8% in the 50–60% bin but only 47.7% of those 824 cases won. Only two forecasts reached the 60–70% bin. There is no basis for precise high-confidence claims.

The excess-return distribution gained 0.30% in continuous ranked probability score relative to unweighted own history. The central 80% range contained 77.71% of net returns. Estimated gain probability averaged 52.54%, with 53.82% positive after costs. Making a profit and beating SPY are separate events.

## Portfolio diagnostic

Every complete date uses the five highest outperformance estimates, with equal weights. Model selections were frozen before checking outcomes. One 2022-07-29 signal block had a gap under review and was omitted for every portfolio. Subsequent knowledge of missing outcomes makes this a retrospective comparison. The 86 complete dates yielded 430 selections with average probability 52.08% and 48.14% beating SPY. Their mean benchmark excess was +0.024 percentage points per selection and fell to −0.276 at twice the assumed cost. The 6.2 top-five comparison scored 49.30% benchmark wins. Its original threshold-based 269 picks scored 47.58%, which is a different selection rule.

| Main provider-price diagnostic | Five highest 7.0 estimates | All eligible |
| --- | ---: | ---: |
| Compounded net return | +62.69% | +71.61% |
| Maximum drawdown at block endpoints | −39.12% | −31.08% |

Drawdown between observations can be worse. The adjusted-price comparison reversed the relative return (+86.65% versus +79.60%) with wide uncertainty. Five-date circular blocks keep stocks together on each date. The 2,000 resamples provide descriptive intervals, with no family-wide correction for testing several variants. They cannot resolve long historical dependencies or a biased universe.

## Other horizons

| 2020–8 Mar 2024 | Basis | Cases | 7.0 Brier | Top five vs eligible, pp per period (95% interval) |
| --- | --- | ---: | ---: | ---: |
| 5 sessions | Provider | 10,685 | 0.2483 | +0.22 [−0.20, +0.64] |
| 5 sessions | Adjusted | 10,685 | 0.2485 | +0.26 [−0.11, +0.63] |
| 21 sessions | Provider | 3,166 | 0.2522 | −1.94 [−3.19, −0.74] |
| 21 sessions | Adjusted | 3,166 | 0.2520 | −2.02 [−3.16, −0.92] |

The short horizon remains uncertain and the 21-session ranking was harmful in this period. Do not select a horizon from these outcomes. The earlier 2008–2012 stress period was separately specified and evaluated after the model freeze. It remains retrospective. No 2025–26, Canadian, FX, tax, event or true execution-quality validation is claimed.

## Use on the phone

Open Discover, choose Canada or the US and allow prices to load. Open **Compare forecasts in NEXUS 7.0**. Choose a ticker and switch between 5, 10 and 21 trading days. **Research** also shows the chart and a forecast for one ticker. With limited coverage a single-stock estimate is explicitly identified. The multi-stock test cannot validate it. Providers can return fewer than two years of data.

**Save forecasts** records the displayed stock for eligible horizons. **Save loaded group** records the available pooled subset, subject to data and duplicate checks. Each symbol and horizon can have one open record. **My results → Check outcomes** checks up to eight symbols per visit. Estimates and prices are frozen at issuance. Late entries, missing observations and detected price revisions can require review. No background monitor runs while closed. The separate IndexedDB record stays in this browser and is excluded from the general backup. Use **Export JSON** before clearing site data. The cap is 12,000 entries. The existing 6.2 ledger, Form 4 study, risk vetoes, alerts and allocations remain separate.

## Reproduce

Run from the branch root with Node 18+ and network access to the pinned public CSVs.

```sh
node --test tests/*.test.cjs
cd validation
node nexus7-replay.cjs --fetch
```

The first run writes source files under ignored data/full, then verifies [full-file SHA-256s](nexus7-inputs.json) and the original [normalized inputs](sources.json). Later runs can omit --fetch. The code accepts NEXUS_SOURCE_DIR for an existing directory of identical CSVs. The data are not redistributed. This run used the exact pinned GitHub files via the connected repository reader. Reproduction must stop on any checksum failure.

The app and standalone Safari HTML were checked for byte equality. The offline suite passed 84 tests. WebKitGTK 2.54.3 was exercised at 320 × 843 and 390 × 843 with synthetic provider fixtures, blocked external services and a clean origin. Checks covered 42 candles, single-stock forecasts, the US scan of 80 listings, pooled forecasts, USD/CAD separation, switching horizons, an outcome check, duplicates, group enrollment, 231 fixture records after reload, and no horizontal overflow or uncaught errors. These tests do not verify physical iPhone Safari or the availability of a live quote provider. No fixtures were added to a user ledger.
