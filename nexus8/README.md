# StockScope Safari · NEXUS 8 engine in NEXUS 10

See [NEXUS 9](../nexus9/README.md) for current price tests, release details and browser instructions.

The production [Safari PWA](https://ani2213-max.github.io/StockScope-2.0.0/) is served from the repository's docs directory. The same single file is available as StockScope-Safari.html. Keep the manifest identity and existing settings namespace on upgrades. The prior model and paper log remain available for review and export. New recordings use their own IndexedDB store.

## Factory

Select Factory at the top of the stock page to check a signed status report or try a fictional example. Obtain the public key independently from the registry owner. No real experiment is loaded by default. The site does not run the private registry, locked tests or paper operation. Keep those services and their files off the public site.

## Usage

Search once on the stock page. Forecast, Research, News, Chart and Tools jump to sections on that page. A search changes the whole page’s stock. Changing the forecast period leaves the research in place. The initial stock preview does not record a research observation. Imported CSV prices and stocks outside the study have research only.

The dashed line shows one possible path based on past prices. Its last value is the existing middle estimate for the scheduled exit session, including the study's entry delay. The dated close is the model input. Research may have a newer daily price. Missing or inconsistent results have no estimate. This view changes neither the underlying study nor its accuracy.

Select US or Canada, a symbol, and 5, 10 or 21 sessions. The embedded views show dated historical research only. Refresh market requests only the fixed public study symbols through the existing StockScope price relay. It checks venues, currencies, time zones, duplicate dates, freshness and adjustment data. It excludes the current local day. If any required listing fails, the release falls back to its labeled display snapshot and keeps recording disabled. No price data in the display snapshot can authorize an observation.

Save an eligible paper observation before the scheduled T+2 open. Refresh in the same browser and market after the planned exit to check pending outcomes. Export from Ledger. This is local browser storage. It is not an independently timestamped public performance record. A static web app cannot check a closed page continuously.

Discover links to Scan. The screener reads the public stock-screener static manifest, validates the dated chunks as a unit, and shows the provider's separate preset scoreboard. Quotes and scores do not trigger any trade. Factors and Risk summarize fixed research runs. The embedded historical comparison is unchanged by the refresh actions. Historical coverage, costs and sample selection matter. The study found no reliable improvement at the primary 10-session horizon.

## Rebuild and verify

Run from the repository root. Python 3.12 and Node 24 were used for this build. No market request is required for the first three commands.

```sh
python nexus8/build.py
node --test tests/*.test.cjs
cmp docs/index.html StockScope-Safari.html
python nexus8/serve.py --open
```

The local HTTP server provides a loopback-only data bridge for development. The GitHub Pages release uses HTTPS, the original StockScope relay and the public screener. The hosted Android API is independent.

The offline research pipeline uses the additional packages in requirements-research.txt. The selected Vibe-Trading and AlphaSift functions are attributed under vendor. The app retains TradingView Lightweight Charts with attribution. Skfolio, Alphalens Reloaded and QuantStats run during research. They do not execute in Safari. Both the existing code and the added research models are paper only.

The review data export is deliberately external to the repository. Rebuild with a verified evidence directory only to refresh the frozen report. The default build reuses its current display data. Unreviewed raw histories, exported ledgers and user settings must stay outside docs. For a fresh experiment, prepare a separate working directory and keep all outputs there. Never replace the original benchmark vintage with a later fetch.

```sh
python nexus8/feeds.py /path/to/new/raw
python nexus8/prepare.py /path/to/new/raw /path/to/new/evidence YYYY-MM-DD
python nexus8/screener.py /path/to/new/evidence
python nexus8/preview.py /path/to/new/raw YYYY-MM-DD /path/to/new/evidence
node nexus8/replay.cjs /path/to/new/evidence
python nexus8/study.py /path/to/new/evidence
python nexus8/verify.py /path/to/new/evidence > /path/to/new/evidence/independent.json
```

Reconcile the six matched comparisons and adjustment sensitivity before updating the public display using `python nexus8/build.py /path/to/verified/evidence`. This exports only the UI inputs, summarized comparisons and provider screener fields. The schedule is bounded through December 2027. Renew the calendar before it expires. The 31 equity symbols are a research set of current constituents. Historical findings have selection bias and cannot verify a future edge.

## Asking ULTRON

Open Research and choose Ask ULTRON. Stock data answers are calculations or summaries using this listing's dated data. They can combine questions and use the last example for a follow-up. All examples assume the listing's currency and whole shares before fees and taxes. The current chat clears when you switch listings.

Device AI runs a local SmolLM2 model. Small uses up to 123 MB and Standard uses up to 288 MB. The app checks each model part, supports resuming an interrupted download and keeps the optional download separate from the paper books. See the NEXUS 9 guide for the file option, browser limits and host names.

My model supports an explicitly selected Ollama or compatible chat server. The server receives the typed question, stock context and at most one earlier exchange in that mode. Do not put private details in your questions. Only the server address and model name are remembered. The page clears legacy saved keys and uses a session-only key. Disconnect or reload to forget that key. API keys accessible to a live page should have limited permissions. A phone's localhost points to the phone itself. Imported CSV research disables both AI modes.

## Reading the evidence

The paper ledger compares forecasts for one benchmark, market and period at a time. It pairs settled outcomes with the same stock's historical benchmark win rate recorded before entry. Brier skill is one minus the model's sum of squared errors divided by the base rate's sum of squared errors. A zero denominator has no score. Calibration is a logistic regression of the recorded outcome on the log odds of the original probability with a free intercept. The slope is undefined for separated outcomes, constant predictions or boundary probabilities. A slope near one alone does not validate a model.

Records are user-selected. Multiple issues can share a date or overlap. For origin counts n_i, effective dates by weight are (sum n_i)^2 / sum(n_i^2). This measures concentration only. It cannot establish how many independent forecasts there are. The figures are descriptive, with no automatic promotion rule or p-value.

Rebuild the historical ranges from the original private NEXUS 8 study folder with Python and NumPy.

```sh
python nexus8/uncertainty.py /path/to/evidence > /tmp/stockscope-intervals.json
cmp nexus8/risk-intervals.json /tmp/stockscope-intervals.json
```

The procedure uses 4,000 circular block bootstrap paths, 20 trading days per block and seed 20270101. Blocks start on five-day boundaries and all methods within a market share the sampled dates. Each path starts at one. Sharpe uses daily sample standard deviation, zero risk-free rate and 252 trading days per year. Drawdown is path dependent. Percentile ranges describe the resampled histories, without adjusting for strategy search, changing constituents or regime changes. Doubling costs changes each active five-day round trip from 30 to 60 basis points. Passive benchmarks stay gross. This calculation applies only to the included historical portfolios. It cannot validate other experiments.
