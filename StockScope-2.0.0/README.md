# StockScope 3.0.1

StockScope is a dark-first Android stock research app built with Kotlin, Jetpack Compose and Material 3, backed by a FastAPI/Python research service. Version 3.0 is US-market only. It provides evidence-backed research signals, not guaranteed predictions or personalized financial advice. Market data can be delayed, incomplete or unavailable. Investing involves risk, including loss of principal.

## What's new in 3.0.0

- Reworked the primary navigation into six dedicated destinations: Markets, Watchlist, Charts, Alerts, Screener and Settings. Portfolio and the stock research/chat pages remain accessible.
- US-only market scope: removed NSE/BSE, Nifty/Sensex, INR and India-specific ticker handling. A database migration removes legacy India-only watchlist, portfolio, alert, notification, scan and cached market records while retaining US data.
- Added a dark-first theme with an optional light palette that follows the device appearance.
- Added a dedicated Charts launcher and one-tap handoff to TradingView in the installed app or browser. The in-app chart remains available in stock detail.
- Expanded technical calculations with VWAP, Stochastic, Supertrend, Ichimoku components, OBV, pivot levels, Bollinger squeeze and prior-range breakout/breakdown checks.
- Added a breakout monitor with prior 20-bar levels, volume confirmation, a heuristic confidence estimate and a low-volume/weak-close false-break warning.
- Improved dark-theme contrast with a brighter cyan-blue accent and clearer inactive navigation text.\n- Added stock ticker search directly to the Charts tab; removed the Portfolio shortcut from Charts and placed it in Settings.\n- Optimized the TradingView WebView with resource caching, hardware rendering, a loading state and no reload on ordinary UI recomposition.\n- Android version metadata is now 3.0.1 (versionCode 5).

## Markets and data

- Supported market: US-listed stocks and ETFs (NYSE/NASDAQ).
- Starter universes: S&P 500 and NASDAQ 100 curated baskets. They are not represented as guaranteed current index constituents.
- Yahoo Finance is the no-key quote/history source where available. Quote freshness is explicitly labelled; data is not described as real-time when it is delayed or stale.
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

The repository's GitHub Actions workflow also builds this APK on pushes to the Android/backend source paths. Open **Actions → Build StockScope Android APK** and download the `StockScope-3.0.1-debug-apk` artifact when the run succeeds. The debug APK has the `.debug` application ID suffix and can be installed alongside a release build. It is debug-signed, not a Play Store release. Installing a release over an existing release requires the same signing key.

## Backend

```bash
cd StockScope-2.0.0/backend
python -m venv .venv
# activate the virtual environment
pip install -r requirements-dev.txt
cp .env.example .env
uvicorn app.main:app --port 8000
```

Set `STOCKSCOPE_API_KEY` on the backend and configure the matching API URL/key in the app's Settings. Optional AI chat requires a server-side `GEMINI_API_KEY`; the app falls back to its local assistant when remote AI is unavailable. Do not put API keys in source control or the APK.

Run backend tests with:

```bash
python -m pytest -q
```

## Limitations and follow-up

- The current TradingView integration is a secure external app/browser handoff. It does not embed TradingView's paid charting library or bypass its licensing.
- Triangle, flag and channel labels are lightweight 20-bar geometry heuristics. They are candidate patterns, not a trained pattern-recognition model or a probability of success.
- Intraday 1m-to-1M timeframes depend on the data provider's available history. The current backend's core analysis path is daily-history oriented.
- The Android workflow validates compilation and produces an APK; a real-device install, notification permission flow and visual performance still require device testing.
