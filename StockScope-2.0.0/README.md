# StockScope 3.4.0

StockScope is a high-contrast Android stock research app built with Kotlin, Jetpack Compose and Material 3, backed by a FastAPI/Python research service. Version 3.4 supports US and Canadian listings and adds a portfolio-wide research review. It provides evidence-backed research signals, not guaranteed predictions or personalized financial advice. Market data can be delayed, incomplete or unavailable. Investing involves risk, including loss of principal.

## Product overview (3.4.0)

- Reworked the primary navigation into six dedicated destinations: Markets, Watchlist, Charts, Alerts, Screener and Settings. Portfolio and the stock research/chat pages remain accessible.
- Dual-market coverage: US listings (NYSE/NASDAQ) and Canadian listings (TSX, TSXV and CSE). Canadian TSX symbols default to Yahoo Finance .TO tickers; use .V for TSXV and .CN for CSE. A curated TSX leaders basket can be scanned.
- Uses a high-contrast light palette with white surfaces, dark text and clear control states.
- Added a dedicated Charts launcher and one-tap handoff to TradingView in the installed app or browser. The in-app chart remains available in stock detail.
- Expanded technical calculations with VWAP, Stochastic, Supertrend, Ichimoku components, OBV, pivot levels, Bollinger squeeze and prior-range breakout/breakdown checks.
- Added a breakout monitor with prior 20-bar levels, volume confirmation, a heuristic confidence estimate and a low-volume/weak-close false-break warning.
- Keeps the interface readable with high-contrast text, light surfaces and clear navigation states.
- Added stock ticker search directly to the Charts tab; removed the Portfolio shortcut from Charts and placed it in Settings.
- Optimized the TradingView WebView with resource caching, hardware rendering, a loading state and no reload on ordinary UI recomposition.
- Android version metadata is now 3.4.0 (versionCode 9).

## Smart money tracker

- Stock detail includes a Smart Money / institutional-holdings panel sourced from official SEC EDGAR Form 13F filings.
- Compares the latest two reported quarters for selected institutional managers (Berkshire Hathaway, Citadel Advisors, Bridgewater Associates and Pershing Square Capital Management) and labels positions as new, added, reduced, held or exited when the issuer name can be matched.
- Institutional holdings are shown as separate context and never change the technical/fundamental score or verdict.
- Data is cached server-side for four hours and requires no paid market-data API key.
- Important limitations: 13F reports are delayed (filed up to 45 days after quarter-end), show only specified reportable securities, omit short positions and do not reveal current trades. This initial feed covers selected US institutional filers; Canadian listings are not reliably covered.
- Official source: https://www.sec.gov/edgar/search/ and SEC Form 13F FAQ: https://www.sec.gov/rules-regulations/staff-guidance/frequently-asked-questions-about-form-13f.

## Portfolio intelligence review\n\n- The Portfolio screen can run a research review across saved US and Canadian holdings.\n- Each holding displays the current StockScope verdict, score, risk level, data-coverage score, recent price context, and estimated unrealized P/L against the saved average cost where prices are available.\n- Holdings with missing or stale data are labelled unavailable rather than being assigned a positive or negative signal.\n- CAD and USD are kept separate; the review does not silently convert currencies or place trades.\n- Review uses a bounded set of concurrent requests and reviews up to 20 holdings per run.\n\n## Markets and data

- Supported markets: US-listed stocks and ETFs (NYSE/NASDAQ), plus Canadian listings (TSX/TSXV/CSE). CAD and USD portfolios are valued separately; totals are not converted between currencies.
- Starter universes: S&P 500 and NASDAQ 100 curated baskets. They are not represented as guaranteed current index constituents.
- Yahoo Finance is the no-key quote/history source where available, including Canadian symbols. Quote freshness is explicitly labelled; data is not described as real-time when it is delayed or stale.
- Optional providers (FRED, Finnhub, FMP, NewsAPI and Gemini) require server-side configuration. No provider secret is embedded in the Android app.

## Technical analysis

Current calculations include RSI, MACD, Bollinger Bands, SMA/EMA, ATR, ADX and directional movement, volume ratio, support/resistance, golden/death crosses, VWAP, Stochastic %K/%D, Supertrend, Ichimoku Tenkan/Kijun/Spans, OBV, classic pivots, squeeze state and prior-range breakout/breakdown detection. These calculations use completed historical bars supplied by the provider; they are not a guarantee of future price movement.

The breakout confidence figure is a rule-based heuristic, not a statistically calibrated probability. A low-volume or weak-close warning is intended to prompt confirmation, not to predict a reversal.

## Build an installable debug APK

Requirements: JDK 17, Android SDK 34 and Gradle 8.x.

```bash
cd StockScope-2.0.0/android
gradle --no-daemon assembleDebug
```

APK output:
`StockScope-2.0.0/android/app/build/outputs/apk/debug/app-debug.apk`

The repository's GitHub Actions workflow also builds this APK on pushes to the Android/backend source paths. Open **Actions → Build StockScope Android APK** and download the `StockScope-3.4.0-debug-apk` artifact when the run succeeds. The debug APK has the `.debug` application ID suffix and can be installed alongside a release build. It is debug-signed, not a Play Store release. Installing a release over an existing release requires the same signing key.

## Backend

```bash
cd StockScope-2.0.0/backend
python -m venv .venv
# activate the virtual environment
pip install -r requirements-dev.txt
cp .env.example .env
uvicorn app.main:app --port 8000
```

Set `STOCKSCOPE_API_KEY` on the backend and configure the matching API URL/key in the app's Settings. StockScope AI includes a free on-device evidence assistant with no API key or subscription. It explains the loaded analysis and saved holding using transparent rules/templates; it is not a hosted generative LLM and does not invent price targets. Optional Gemini cloud chat requires server-side `GEMINI_API_KEY`. Do not put API keys in source control or the APK.

Run backend tests with:

```bash
python -m pytest -q
```

## Limitations and follow-up

- The current TradingView integration is a secure external app/browser handoff. It does not embed TradingView's paid charting library or bypass its licensing.
- Triangle, flag and channel labels are lightweight 20-bar geometry heuristics. They are candidate patterns, not a trained pattern-recognition model or a probability of success.
- Intraday 1m-to-1M timeframes depend on the data provider's available history. The current backend's core analysis path is daily-history oriented.
- The Android workflow validates compilation and produces an APK; a real-device install, notification permission flow and visual performance still require device testing.
