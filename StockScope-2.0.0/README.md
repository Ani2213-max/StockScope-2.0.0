# StockScope

StockScope 2.0.0 is an Android stock research app (Kotlin, Jetpack Compose, Material 3) with a FastAPI + Python analysis backend.
Educational market research and analytical signals only. Not guaranteed predictions or personalized financial advice. Market data may be delayed or incomplete. Investing involves risk, including possible loss of principal.

## Version 2.0.0 changes
- Added StockScope AI chat inside an individual stock detail page only. There is no AI chat entry on Home, Discover, Portfolio, Watchlist, or More.
- The assistant receives the selected stock's analysis context and reads the authenticated device's saved position for that ticker from the backend. It can use quantity, weighted average entry, current price, and unrealized P/L when available.
- Added retry handling, suggested questions, and a dedicated conversation view.
- Simplified the bottom navigation to Home, Discover, Portfolio, Watchlist, and More. Screener, Alerts, and Settings are grouped under More.
- Updated Android versionName/versionCode to 2.0.0 / 2.

## Build and install the APK
This source bundle contains the v2.0.0 project, not a prebuilt release APK. To build it, use JDK 17, Android SDK 34, and Gradle 8.x:
```
cd android
echo "sdk.dir=/path/to/android-sdk" > local.properties
gradle assembleDebug
```
The debug APK is created at `android/app/build/outputs/apk/debug/app-debug.apk`. For release builds, create your own signing key and `keystore.properties` from `keystore.properties.example`; never commit either file. Then run:
```
gradle assembleRelease -PSTOCKSCOPE_API_URL=https://your-host/
```

Before installing the v2 release over an existing install, it must be signed with the same private signing key as the installed app. If that key is unavailable or has been rotated, uninstalling the older version may be required.


## Build the APK without installing Android Studio locally
The repository includes a GitHub Actions workflow at `.github/workflows/build-android-apk.yml`. Upload this project to a GitHub repository, then open **Actions → Build StockScope Android APK → Run workflow**. When it finishes, download the `StockScope-2.0.0-debug-apk` artifact and extract `app-debug.apk`. The debug package uses the `.debug` application ID suffix, so it can be installed alongside your existing release app for testing. This is a debug-signed build, not a Play Store release.

The hosted workflow builds the Android app only. AI chat requires the v2 backend to be deployed with `GEMINI_API_KEY` configured, as described below.

## Cloud backend
Default URL baked into the APK: `https://stockscope-api.pplx.app/port/8000/` (hosted on the Perplexity publishing platform).
Notes: it runs SQLite inside the hosted app, so cache, watchlists, scans and portfolio data can be lost on republish or restart; the host may pause when idle, which delays the first request and any daily scan. The URL and key are editable in Settings. For a hobby deployment use the free `render.yaml` Blueprint below. Free hosting has cold starts and does not preserve local SQLite data.
The proxy removes the `X-API-Key` header, so the app sends the key as `Authorization: Bearer <key>` (the backend accepts both). Re-publish or redeploy this v2 backend before using AI chat; the old v1 server does not contain `/api/chat/stock`.

### Enable StockScope AI chat
Set these variables in the backend environment (never in the Android app):
```
ANTHROPIC_API_KEY=<your Anthropic API key>
CLAUDE_MODEL=claude-haiku-5-5
```
The chat feature is disabled with a clear message when `ANTHROPIC_API_KEY` is absent. AI-provider usage may incur charges under the server owner's provider account. The app does not ship an AI provider key.

### Deploy elsewhere (Render, Fly, any Docker host)
```
cd backend
docker build -t stockscope .
docker run -p 8000:8000 -v stockscope-data:/data -e STOCKSCOPE_API_KEY=<long random> -e ENABLE_DAILY_SCAN=true stockscope
```
`render.yaml` is a Render free web-service Blueprint (no persistent disk; SQLite data may reset after restarts or sleep, and the service wakes slowly after inactivity). After deploying, rebuild the APK with `-PSTOCKSCOPE_API_URL=https://your-host/` or change the URL in Settings.

## Run locally
```
cd backend && python -m venv .venv && . .venv/bin/activate
pip install -r requirements-dev.txt
cp .env.example .env     # set STOCKSCOPE_API_KEY
uvicorn app.main:app --port 8000
python -m pytest -q      # 69 tests
```
Environment variables (see `.env.example`): STOCKSCOPE_API_KEY, STOCKSCOPE_DB, RATE_LIMIT_PER_MIN, ENABLE_DAILY_SCAN, DAILY_SCAN_UTC, CACHE_TTL_SECONDS, optional FINNHUB_API_KEY, FMP_API_KEY, FRED_API_KEY, NEWSAPI_API_KEY, GEMINI_API_KEY, GEMINI_MODEL, FCM_SERVICE_ACCOUNT_JSON. No secrets are compiled into the APK.

## Features
- Markets: US (NYSE/NASDAQ, S&P 500, NASDAQ 100 starter baskets) and India (NSE `.NS`, BSE `.BO`, Nifty 50); switchable.
- Data: Yahoo Finance with SQLite cache, retries, rate limiting and provider fallback. Every quote shows timestamp, session status, provider and a delayed/stale label. Data is never labelled live.
- Technicals: RSI14, MACD, Bollinger, SMA/EMA 20/50/200, ADX, ATR, volume trend, support/resistance, golden/death cross, relative strength, with explanations. No signals from insufficient history.
- Fundamentals: valuation, profitability, growth, leverage, FCF, dividends, peers from the same-sector universe. Missing values are shown as Unavailable, never as positive.
- News and sentiment from Yahoo and RSS, with the headlines that drove the score. Optional AI summaries; the app works without them.
- StockScope AI chat on a stock detail page, with analysis context and the matching saved portfolio position when available. Requires `GEMINI_API_KEY` on the backend.
- Macro: VIX, Treasury yields (FRED), sector ETFs, breadth proxy, bull/bear/sideways regime; unavailable items are labelled.
- Scoring: technical, fundamental, sentiment, risk (default 30/35/15/20, adjustable); verdicts Strong Buy 85+, Buy 70-84, Hold 45-69, Avoid below 45 (configurable); separate confidence; risk class; horizon; entry range, ATR stop-loss, three targets, risk/reward, bull and bear cases.
- Screener with filters and sorts, scans of S&P 500, NASDAQ 100, Nifty 50 and watchlists with last-run and completeness shown.
- Portfolio: cost basis, market value, P/L, allocation, sector concentration, position sizing with a risk cap.
- Backtesting: signal entries/exits, stop, target, holding period, costs and slippage, in/out-of-sample split, win rate, drawdown, profit factor.
- Alerts: verdicts, price targets, stop-loss, RSI, MACD cross, unusual volume, news, earnings; hourly background check with local notifications. No trades are ever placed.

## Limitations
- The v2 source was updated and backend tests pass. The APK was not built in this environment because the Android SDK and Gradle executable were unavailable, and no emulator/device validation was possible.
- Push notifications use local notifications from a background check; the Firebase client is not compiled in (server-side token registration and sender exist).
- SQLite only. PostgreSQL is not implemented or tested.
- Universes are curated starter baskets, not guaranteed current index membership; no survivorship-bias-free history.
- Forward P/E is unavailable from free data; ROIC is approximate; fundamentals come from Yahoo statements and may lag.
- Yahoo data is delayed (about 15 minutes) and may be rate-limited; the backend degrades to cached data and labels it stale.
- Backtests use technical signals only.
