from __future__ import annotations

import os
from pathlib import Path
from dotenv import load_dotenv

load_dotenv()

BASE_DIR = Path(__file__).resolve().parents[1]
DB_PATH = Path(os.getenv("STOCKSCOPE_DB", str(BASE_DIR / "data" / "stockscope.db")))
CACHE_TTL_SECONDS = max(60, int(os.getenv("CACHE_TTL_SECONDS", "900")))
# Quotes are time-sensitive; keep this separate from historical/fundamental cache TTLs.
QUOTE_CACHE_TTL_SECONDS = max(1, min(60, int(os.getenv("QUOTE_CACHE_TTL_SECONDS", "5"))))
REQUEST_TIMEOUT_SECONDS = max(3, int(os.getenv("REQUEST_TIMEOUT_SECONDS", "12")))
FINNHUB_API_KEY = os.getenv("FINNHUB_API_KEY", "").strip()
FMP_API_KEY = os.getenv("FMP_API_KEY", "").strip()
FRED_API_KEY = os.getenv("FRED_API_KEY", "").strip()
NEWSAPI_API_KEY = os.getenv("NEWSAPI_API_KEY", "").strip()
# Optional Claude provider; the app remains usable without a paid AI API key.
ANTHROPIC_API_KEY = os.getenv("ANTHROPIC_API_KEY", "").strip()
CLAUDE_MODEL = os.getenv("CLAUDE_MODEL", "claude-3-5-haiku-latest").strip()
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-3.8-flash").strip()
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "").strip()\nNVIDIA_API_KEY = os.getenv("NVIDIA_API_KEY", "").strip()\nNVIDIA_MODEL = os.getenv("NVIDIA_MODEL", "nvidia/nemotron-3-ultra-550b-a55b").strip()
DEFAULT_MARKET = os.getenv("DEFAULT_MARKET", "US").upper()
ENABLE_DAILY_SCAN = os.getenv("ENABLE_DAILY_SCAN", "true").lower() in {"1", "true", "yes"}
DAILY_SCAN_UTC = os.getenv("DAILY_SCAN_UTC", "12:00")
DAILY_SCAN_UNIVERSE = os.getenv("DAILY_SCAN_UNIVERSE", "watchlist").upper()

DB_PATH.parent.mkdir(parents=True, exist_ok=True)

# ---- v2 settings -----------------------------------------------------------
API_KEY = os.getenv("STOCKSCOPE_API_KEY", "").strip()          # shared app key; empty = auth disabled (dev only)
RATE_LIMIT_PER_MIN = max(10, int(os.getenv("RATE_LIMIT_PER_MIN", "120")))
DEFAULT_WEIGHTS_ENV = os.getenv("SCORE_WEIGHTS", "technical=30,fundamental=35,sentiment=15,risk=20")
VERDICT_THRESHOLDS_ENV = os.getenv("VERDICT_THRESHOLDS", "strong_buy=85,buy=70,hold=45")
FCM_SERVICE_ACCOUNT_JSON = os.getenv("FCM_SERVICE_ACCOUNT_JSON", "").strip()
SCAN_THROTTLE_SECONDS = float(os.getenv("SCAN_THROTTLE_SECONDS", "0.4"))
