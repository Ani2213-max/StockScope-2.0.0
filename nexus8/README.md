# NEXUS 8 for StockScope Safari

The production [Safari PWA](https://ani2213-max.github.io/StockScope-2.0.0/?nexus=8#forecast) is served from the repository's docs directory. The same single file is available as StockScope-Safari.html. Keep the manifest identity and existing settings namespace on upgrades. The prior model and paper log remain available for review and export. New recordings use their own IndexedDB store.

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
