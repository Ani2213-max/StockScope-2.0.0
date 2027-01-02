# StockScope NEXUS 9

[Open the stock page in Safari](https://ani2213-max.github.io/StockScope-2.0.0/). Use one search for the forecast, price chart, evidence, risk examples and ULTRON. The summary flags older prices or disagreements. The research section can show a daily price newer than the last completed study session. Refresh market checks the full US or Canadian study group. Listings outside the study, such as SERV.V, still have research. Missing data never substitutes for a second source.

### What changed

- One visible price and path from the existing price estimator. A dated replay and the separate local test appear in Forecast test results. No model was promoted and the original failed GENESIS validation remains disclosed.
- Four paper challengers, a no-change reference, and a warning when the gap against no change deteriorates. No trade instructions or order routing. A separate manual paper ledger still checks benchmark outperformance after costs and tracks calibration.
- A compact daily trend and risk summary, dated company reports and Form 4 links. A reported purchase is distinct from simply finding a filing. Awards, exercises, contradictory directions, missing values and future dates cannot count as buys or sales. Third-party trade matches remain separate from the direct filing event study. A published report does not confirm a future earnings date.
- A temporary price transport error can retry Yahoo’s second endpoint through the existing relay. Rate limits, access denials, wrong tickers or invalid listings cannot trigger this retry. A partial study cannot become a fresh forecast.
- ULTRON includes follow-ups about changes, market conditions and earnings dates. Stock data uses calculations. For generated explanations, open Ask ULTRON, choose Device AI, Small, then Download or resume. New installs default to SmolLM2-135M-Instruct Q4_K_M. Standard retains the older 360M option. These models can misunderstand questions and the explanation is never a source for the numeric forecast.

### Local AI

No model is requested by normal stock searches. The public files are pinned in nexus8/ultron-device.js. The software comes from jsDelivr with an exact-content unpkg fallback. The engine is wllama 4.1.0 with a separate compatibility binary. The models are Hugging Face GGUF downloads. The first Small transfer is at most 123 MB of unique files, or 288 MB for Standard. Retries can consume additional bandwidth. The browser also needs working memory.

Model checks use a SHA-256 digest for each 12 MiB piece. A browser reload rechecks the pieces, resumes from the first missing or damaged one, or skips a saved prefix if the server ignores Range. A file from the linked download can be selected locally if the model host is unreliable. It must match the selected size and pinned bytes. The software files still need to have downloaded once. Browser storage may be evicted. Remove downloads clears this database only. No automatic switch to a remote model is allowed.

### Price test

The visible estimate is the reference close multiplied by the middle eligible historical ratio of exit close to origin close. The entry convention waits one trading day and enters at the following open. The price target is the close at offset h + 1. A change between saved estimates decomposes exactly into the change in starting close times the previous multiplier plus the new close times the change in multiplier. This describes what changed in the calculation and makes no claim about the cause of a price move.

See PLAN.md and model.js for the fixed comparison. Each challenger uses only 61 matching past observations, with adjusted log returns clipped at three within-window standard deviations. The trend projects the last 20-day mean. Reversal offsets the last five days. Market projects the benchmark mean times a bounded sensitivity. Each projected log move is capped at half the stock’s daily volatility times the square root of h + 1. The combined model halves the mean log move toward no change and halves it again in unusually volatile conditions. Those constants are assumptions. The descriptive Research label uses quoted closes and can differ from the adjusted-return challengers.

Score = 100 × absolute difference between exit price and forecast ÷ starting close. A point of error is one percent of the starting price. This is different from predicting a profitable trade or beating an index. Each date has equal weight, including dates with few eligible stocks. Row-weighted results, exclusions, an all-available-quote sensitivity and 2026 stability checks are in validation.json. Lower error is better.

| Market | Sessions | Matched | Dates | No change | Visible | Combined test | 95% interval for combined minus no change |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| US | 5 | 2,523 | 129 | 3.670 | 3.737 | 3.700 | −0.004 to 0.069 |
| US | 10 | 1,263 | 69 | 5.039 | 5.200 | 5.033 | −0.061 to 0.054 |
| US | 21 | 187 | 30 | 10.475 | 11.317 | 10.598 | −0.166 to 0.379 |
| Canada | 5 | 1,215 | 132 | 2.677 | 2.681 | 2.707 | 0.001 to 0.056 |
| Canada | 10 | 569 | 68 | 3.873 | 3.896 | 3.910 | −0.023 to 0.096 |
| Canada | 21 | 59 | 27 | 9.573 | 9.513 | 9.736 | −0.167 to 0.516 |

Of 8,318 scheduled cases, 958 had no forecast and 1,544 were held for review. The 5,816 matched outcomes reuse securities, dates and horizons. They are dependent. Adjustment changes account for most exclusions and may bias the sample. The 21-day coverage is particularly thin. The study uses a fixed universe, retrospectively available history and a previously inspected period beginning in 2023 and ending before December 29, 2026. Descriptive intervals use a fixed seed and 2,000 circular four-date block bootstrap replications. No multiplicity-adjusted discovery or prospective improvement is claimed.

### Reproduce

From the repository root with Node and Python, rebuild and run the offline tests.

```sh
python nexus8/build.py
cmp docs/index.html StockScope-Safari.html
node --test tests/*.test.cjs
```

The private evidence bundle is separate from the public site. Use the original prices.json.gz and six market and horizon extracts. The replay recomputes the historical estimate from the prefix for every row and verifies the scheduled outcome and actual close. A different price vintage cannot be expected to reproduce these figures. The report contains fingerprints of the model and the normalized input price JSON. The pipeline for reconstructing the extracts from prices is in nexus8/README.md.

```sh
node nexus8/replay.cjs /path/to/copy-of-evidence
node nexus9/replay.cjs /path/to/copy-of-evidence > /tmp/nexus9-replay.json
cmp nexus9/validation.json /tmp/nexus9-replay.json
```

### Prospective checks and rollback

The price test starts empty in stockscope.nexus9.price on this browser. Refresh market records an eligible selected stock and period once before entry, then revisits pending results for that market on future refreshes. Saved snapshots, imported data and stale observations cannot issue. Calendar changes, adjusted price breaks and inconsistent prices go to review. No server runs while the app is closed. A local clock and user-selected sample cannot provide independent certification. Export price tests from Forecast test results. Storage stops adding rows at 5,000 instead of overwriting old tests.

The original Safari address, manifest ID, service worker scope and paper book names stay the same. Revert the release commit and redeploy the prior docs tree to roll back the app. No schedule, relay configuration, portfolio or existing paper book needs to be restored.
