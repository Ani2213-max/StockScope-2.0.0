# StockScope 3.7.0 — Android + Safari PWA

StockScope is a dark-first stock research app for Android and iPhone Safari, backed by a FastAPI/Python research service. Version 3.7 improves the Command Center (portfolio health, warnings, clickable holdings/watchlist, market toggle and optional auto-refresh) on top of the 3.6 portfolio-wide research review for saved US and Canadian holdings, alongside the installable Safari PWA and Kotlin/Jetpack Compose Android app. It focuses on US and Canadian listings and combines evidence-backed stock research, ranked discovery, backtesting, alerts, portfolio tracking and institutional-holdings context. Signals are not guaranteed predictions or personalized financial advice. Market data can be delayed, incomplete or unavailable. Investing involves risk, including loss of principal.

## Core research experience

- Reworked the primary navigation into six dedicated destinations: Markets, Watchlist, Charts, Alerts, Screener and Settings. Portfolio and the stock research/chat pages remain accessible.
- Dual-market coverage: US listings (NYSE/NASDAQ) and Canadian listings (TSX, TSXV and CSE). Canadian TSX symbols default to Yahoo Finance .TO tickers; use .V for TSXV and .CN for CSE. A curated TSX leaders basket can be scanned.
- Added a dark-first theme with an optional light palette that follows the device appearance.
- Added a dedicated Charts launcher and one-tap handoff to TradingView in the installed app or browser. The in-app chart remains available in stock detail.
- Expanded technical calculations with VWAP, Stochastic, Supertrend, Ichimoku components, OBV, pivot levels, Bollinger squeeze and prior-range breakout/breakdown checks.
- Added a breakout monitor with prior 20-bar levels, volume confirmation, a heuristic confidence estimate and a low-volume/weak-close false-break warning.
- Improved dark-theme contrast with a brighter cyan-blue accent and clearer inactive navigation text.
- Added stock ticker search directly to the Charts tab; removed the Portfolio shortcut from Charts and placed it in Settings.
- Optimized the TradingView WebView with resource caching, hardware rendering, a loading state and no reload on ordinary UI recomposition.
- Android version metadata is now 3.7.0 (versionCode 14).

## Command Center

- One live snapshot combining signal, research, peers, market regime, saved portfolio, watchlist and data-worker health, with explicit staleness and warning labels.
- Portfolio health summarizes the latest saved verdict per holding (positive/neutral/weak), a value-weighted score, the largest position and concentration alerts. Run Portfolio review for a fresh analysis of every holding.
- Holdings, watchlist and peer rows are tappable to analyze that ticker; the market (US/Canada), last ticker and optional 5-minute auto-refresh are remembered on the device.
- Signal card shows all three targets, risk level, data coverage, day change and key indicators; peer lab reports relative growth and score divergence when peer analyses exist.
- AI quick prompts cover bull vs bear, risks, peer comparison and portfolio health, grounded in the current snapshot.

## Quote freshness and market sessions

- The stock detail screen fetches the Yahoo Finance chart quote directly from the Android device, avoiding an extra StockScope-backend hop for the displayed price.
- While the market is in regular, pre-market or post-market trading, the screen requests a fresh quote every 5 seconds. When the market is closed or the session is unknown, it refreshes every 30 seconds.
- When Yahoo returns extended-hours fields, StockScope uses the pre-market or post-market price for the matching session.
- Every quote shows the provider timestamp and exchange. The app labels Nasdaq and supported Canadian listings (TSX, TSXV, CSE and Cboe Canada) as real-time only when the returned exchange matches Yahoo's published real-time venue list. Other US venues are marked as potentially delayed; stale or missing timestamps are not presented as live.
- Five-second polling is not a streaming feed and cannot remove delays imposed upstream by an exchange or data vendor. Thinly traded securities can also have an older last-trade timestamp.
- Yahoo's published data page states that its information must not be redistributed. This no-key feed is suitable only within the limits of Yahoo's terms; a public/commercial release needs a separately licensed display-data provider and exchange permissions. See [Yahoo Finance exchange coverage and data-delay table](https://help.yahoo.com/kb/finance/article-exchanges-data-delays-sln2310.html).

## Smart money tracker

- Stock detail includes a Smart Money / institutional-holdings panel sourced from official SEC EDGAR Form 13F filings.
- Compares the latest two reported quarters for selected institutional managers (Berkshire Hathaway, Citadel Advisors, Bridgewater Associates and Pershing Square Capital Management) and labels positions as new, added, reduced, held or exited when the issuer name can be matched.
- Institutional holdings are shown as separate context and never change the technical/fundamental score or verdict.
- Data is cached server-side for four hours and requires no paid market-data API key.
- Important limitations: 13F reports are delayed (filed up to 45 days after quarter-end), show only specified reportable securities, omit short positions and do not reveal current trades. This initial feed covers selected US institutional filers; Canadian listings are not reliably covered.
- Official source: https://www.sec.gov/edgar/search/ and SEC Form 13F FAQ: https://www.sec.gov/rules-regulations/staff-guidance/frequently-asked-questions-about-form-13f.

## Portfolio intelligence review

- The Portfolio screen can run a research review across saved US and Canadian holdings.
- Each holding displays the current StockScope verdict, score, risk level, data-coverage score, recent price context, and estimated unrealized P/L against the saved average cost where prices are available.
- Holdings with missing or stale data are labelled unavailable rather than being assigned a positive or negative signal.
- CAD and USD are kept separate; the review does not silently convert currencies or place trades.
- Review uses a bounded set of concurrent requests and reviews up to 20 holdings per run.

## Markets and data

- Supported markets: US-listed stocks and ETFs (NYSE/NASDAQ), plus Canadian listings (TSX/TSXV/CSE). CAD and USD portfolios are valued separately; totals are not converted between currencies.
- Starter universes: S&P 500 and NASDAQ 100 curated baskets. They are not represented as guaranteed current index constituents.
- Yahoo Finance is the no-key quote/history source where available, including Canadian symbols. Quote freshness is explicitly labelled; data is not described as real-time when it is delayed or stale.
- Optional providers (FRED, Finnhub, FMP, NewsAPI and Gemini) require server-side configuration. No provider secret is embedded in the Android app.

## Technical analysis

Current calculations include RSI, MACD, Bollinger Bands, SMA/EMA, ATR, ADX and directional movement, volume ratio, support/resistance, golden/death crosses, VWAP, Stochastic %K/%D, Supertrend, Ichimoku Tenkan/Kijun/Spans, OBV, classic pivots, squeeze state and prior-range breakout/breakdown detection. These calculations use completed historical bars supplied by the provider; they are not a guarantee of future price movement.

The breakout confidence figure is a rule-based heuristic, not a statistically calibrated probability. A low-volume or weak-close warning is intended to prompt confirmation, not to predict a reversal.

## Safari on iPhone (installable web app)

The same Render service now serves a Safari-friendly Progressive Web App (PWA) at its root URL. It uses the existing FastAPI endpoints and does not require a separate frontend host or a paid Apple Developer account.

1. Deploy the updated `fix/safari-pwa-and-api` branch (or merge its pull request into the branch tracked by Render).
2. Open the Render service URL in Safari on your iPhone.
3. Tap Share → Add to Home Screen. Keep **Open as Web App** enabled, then tap Add.
4. Launch StockScope from the new Home Screen icon. (The installed web app has separate browser storage, so configure it after installing.)
5. Open Settings (gear), paste the `STOCKSCOPE_API_KEY` value from Render → Environment, and tap **Save & connect**. The backend URL is filled in automatically.

The PWA includes Overview, Daily Picks (with the current local date), Watchlist, and ticker research/detail views for US and Canadian listings. Its service worker caches only the app shell; live API data is always requested from the server. If a free Render instance is asleep, the app retries slow startup requests and shows an actionable error instead of spinning forever.

**Security:** the API key is entered by the owner and stored in that browser's local storage. Do not share the key or publish it in frontend source. The existing API uses one shared server key, so this PWA is intended for personal/private use unless authentication is replaced with per-user accounts. Free Render instances can sleep while idle; the first request may be slow. The free plan's filesystem is ephemeral, so SQLite data can be lost on a redeploy/restart unless persistent storage or an external database is configured.

## Build an installable debug APK

Requirements: JDK 17, Android SDK 34 and Gradle 8.x.

```bash
cd StockScope-2.0.0/android
gradle --no-daemon assembleDebug
```

APK output:
`StockScope-2.0.0/android/app/build/outputs/apk/debug/app-debug.apk`

The repository's GitHub Actions workflow also builds this APK on pushes to the Android/backend source paths. Open **Actions → Build StockScope Android APK** and download the `StockScope-3.5.0-debug-apk` artifact when the run succeeds. The debug APK has the `.debug` application ID suffix and can be installed alongside a release build. It is debug-signed, not a Play Store release. Installing a release over an existing release requires the same signing key.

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
