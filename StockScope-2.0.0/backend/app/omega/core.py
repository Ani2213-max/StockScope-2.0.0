"""Core types: honest data states, structured errors, ticker validation,
CA/US market calendar, and stdlib technical indicators over normalized bars."""
from __future__ import annotations

import math
import re
from dataclasses import dataclass, field, asdict
from datetime import date, datetime, time, timedelta, timezone
from enum import Enum
from typing import Any, Iterable, Sequence
from zoneinfo import ZoneInfo

TORONTO = ZoneInfo("America/Toronto")
UTC = timezone.utc


class DataState(str, Enum):
    """Distinct honest states. `neutral` = measured and ~zero; `negative` =
    measured and adverse; `unavailable` = not measured; `stale` = measured
    but too old to act on as current. None may masquerade as another."""
    OK = "ok"
    STALE = "stale"
    UNAVAILABLE = "unavailable"
    NEUTRAL = "neutral"
    NEGATIVE = "negative"
    POSITIVE = "positive"


class ProviderError(RuntimeError):
    """Structured provider failure. `kind`: http_403/http_429/http_5xx/
    timeout/network/parse/not_found/rate_limited_local/circuit_open/invalid."""

    def __init__(self, provider: str, kind: str, message: str,
                 status: int | None = None, retryable: bool = False,
                 retry_after_s: float | None = None):
        super().__init__(f"{provider}:{kind}: {message}")
        self.provider, self.kind, self.message = provider, kind, message
        self.status, self.retryable, self.retry_after_s = status, retryable, retry_after_s

    def to_dict(self) -> dict[str, Any]:
        return {"provider": self.provider, "kind": self.kind, "message": self.message,
                "status": self.status, "retryable": self.retryable,
                "retry_after_s": self.retry_after_s, "state": DataState.UNAVAILABLE.value}


_TICKER_RE = re.compile(r"^[A-Z][A-Z0-9]{0,9}([.\-][A-Z]{1,4})?$")
# Yahoo-style suffixes we accept; anything else is rejected before any fetch.
_SUFFIXES = {"TO", "V", "NE", "CN", "US", "F", "L"}
_PROXY_MARKERS = ("corsproxy", "allorigins", "cors-anywhere", "thingproxy",
                  "codetabs", "proxy.cors", "corsproxy.io", "api.codetabs")


def validate_ticker(raw: Any) -> str:
    """Normalize+validate a ticker. Raises ValueError on anything unsafe
    (path traversal, URL injection, whitespace, overlong, bad suffix)."""
    if not isinstance(raw, str):
        raise ValueError("ticker must be a string")
    t = raw.strip().upper()
    if not t or len(t) > 14 or not _TICKER_RE.match(t):
        raise ValueError(f"invalid ticker: {raw!r}")
    if "." in t or "-" in t:
        suffix = re.split(r"[.\-]", t)[-1]
        # BRK.B / BF.B class shares: single-letter suffix is a class, allowed.
        if suffix not in _SUFFIXES and len(suffix) != 1:
            raise ValueError(f"unsupported ticker suffix: {raw!r}")
    return t


def is_proxy_url(url: str) -> bool:
    u = (url or "").lower()
    return any(m in u for m in _PROXY_MARKERS)


def assert_no_proxy(url: str) -> None:
    if is_proxy_url(url):
        raise ValueError(f"CORS proxies are forbidden in the OMEGA backend: {url}")


def market_of(ticker: str) -> str:
    t = validate_ticker(ticker)
    return "CA" if t.endswith((".TO", ".V", ".NE", ".CN")) else "US"


def currency_of(ticker: str) -> str:
    return "CAD" if market_of(ticker) == "CA" else "USD"


@dataclass
class Bar:
    date: str            # YYYY-MM-DD (exchange session date)
    open: float
    high: float
    low: float
    close: float
    volume: float = 0.0
    adj_close: float | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class Envelope:
    """Every provider result travels in an envelope: data + provenance +
    honest state + timestamps. `as_of` is when the data describes;
    `fetched_at` is when we got it."""
    provider: str
    state: DataState
    data: Any = None
    as_of: datetime | None = None
    fetched_at: datetime | None = None
    stale_after_s: float | None = None
    error: dict[str, Any] | None = None
    notes: list[str] = field(default_factory=list)

    def age_s(self, now: datetime | None = None) -> float | None:
        if self.as_of is None:
            return None
        return ((now or datetime.now(UTC)) - self.as_of).total_seconds()

    def refresh_state(self, now: datetime | None = None) -> "Envelope":
        if self.state == DataState.OK and self.stale_after_s is not None:
            age = self.age_s(now)
            if age is not None and age > self.stale_after_s:
                self.state = DataState.STALE
        return self

    def to_dict(self) -> dict[str, Any]:
        return {"provider": self.provider, "state": self.state.value,
                "as_of": self.as_of.isoformat() if self.as_of else None,
                "fetched_at": self.fetched_at.isoformat() if self.fetched_at else None,
                "age_s": self.age_s(), "stale_after_s": self.stale_after_s,
                "error": self.error, "notes": list(self.notes),
                "data": _jsonable(self.data)}


def _jsonable(v: Any) -> Any:
    if isinstance(v, Bar):
        return v.to_dict()
    if isinstance(v, (list, tuple)):
        return [_jsonable(x) for x in v]
    if isinstance(v, dict):
        return {k: _jsonable(x) for k, x in v.items()}
    if isinstance(v, (datetime, date)):
        return v.isoformat()
    if isinstance(v, float) and (math.isnan(v) or math.isinf(v)):
        return None
    return v


def unavailable(provider: str, message: str, kind: str = "unavailable") -> Envelope:
    return Envelope(provider=provider, state=DataState.UNAVAILABLE,
                    fetched_at=datetime.now(UTC),
                    error={"provider": provider, "kind": kind, "message": message,
                           "state": DataState.UNAVAILABLE.value})


# ---------------------------------------------------------------- calendar
# Exchange holidays (full closures). Early closes noted separately. Sourced
# from NYSE/TSX published calendars; 2026-12-28 is a CA holiday (Boxing Day
# observed, Dec 26 is Saturday) while US is open -- a bug class this guards.
US_HOLIDAYS = {
    date(2026, 1, 1), date(2026, 1, 19), date(2026, 2, 16), date(2026, 4, 3),
    date(2026, 5, 25), date(2026, 6, 19), date(2026, 7, 3), date(2026, 9, 7),
    date(2026, 11, 26), date(2026, 12, 25),
    date(2027, 1, 1), date(2027, 1, 18), date(2027, 2, 15), date(2027, 3, 26),
    date(2027, 5, 31), date(2027, 6, 18), date(2027, 7, 5), date(2027, 9, 6),
    date(2027, 11, 25), date(2027, 12, 24),
}
CA_HOLIDAYS = {
    date(2026, 1, 1), date(2026, 2, 16), date(2026, 4, 3), date(2026, 5, 18),
    date(2026, 7, 1), date(2026, 8, 3), date(2026, 9, 7), date(2026, 9, 30),
    date(2026, 10, 12), date(2026, 12, 25), date(2026, 12, 28),
    date(2027, 1, 1), date(2027, 2, 15), date(2027, 3, 26), date(2027, 5, 24),
    date(2027, 7, 1), date(2027, 8, 2), date(2027, 9, 6), date(2027, 9, 30),
    date(2027, 10, 11), date(2027, 12, 24), date(2027, 12, 27),
}
US_EARLY_CLOSE = {date(2026, 11, 27), date(2026, 12, 24), date(2027, 11, 26)}
CA_EARLY_CLOSE = {date(2026, 12, 24), date(2027, 12, 24)}


def is_session(market: str, d: date) -> bool:
    if d.weekday() >= 5:
        return False
    return d not in (CA_HOLIDAYS if market.upper() == "CA" else US_HOLIDAYS)


def next_session(market: str, d: date) -> date:
    cur = d + timedelta(days=1)
    while not is_session(market, cur):
        cur += timedelta(days=1)
    return cur


def prev_session(market: str, d: date) -> date:
    cur = d - timedelta(days=1)
    while not is_session(market, cur):
        cur -= timedelta(days=1)
    return cur


def session_state(market: str, now: datetime | None = None) -> dict[str, Any]:
    """Open/closed for NYSE/TSX (09:30-16:00 Toronto), holiday-aware."""
    now = (now or datetime.now(UTC)).astimezone(TORONTO)
    d, t = now.date(), now.time()
    market = market.upper()
    if not is_session(market, d):
        reason = "weekend" if d.weekday() >= 5 else "holiday"
        return {"market": market, "open": False, "reason": reason, "date": d.isoformat(),
                "next_session": next_session(market, d - timedelta(days=1)).isoformat()
                if reason == "holiday" else next_session(market, d).isoformat(),
                "early_close": False}
    early = d in (CA_EARLY_CLOSE if market == "CA" else US_EARLY_CLOSE)
    close_t = time(13, 0) if early else time(16, 0)
    is_open = time(9, 30) <= t < close_t
    return {"market": market, "open": is_open,
            "reason": "open" if is_open else ("pre_market" if t < time(9, 30) else "after_close"),
            "date": d.isoformat(), "early_close": early,
            "close_time_toronto": close_t.strftime("%H:%M"),
            "next_session": next_session(market, d).isoformat()}


def bar_staleness(market: str, last_bar_date: str, now: datetime | None = None) -> dict[str, Any]:
    """A bar is fresh if it is from the most recent completed/current session.
    Weekend/holiday gaps are NOT stale; missing sessions are."""
    now_t = (now or datetime.now(UTC)).astimezone(TORONTO)
    try:
        last = date.fromisoformat(last_bar_date[:10])
    except ValueError:
        return {"state": DataState.UNAVAILABLE.value, "sessions_behind": None}
    # Expected latest bar: today if session and past open, else prev session.
    if is_session(market, now_t.date()) and now_t.time() >= time(9, 30):
        expected = now_t.date()
    else:
        expected = prev_session(market, now_t.date() + timedelta(days=1)) \
            if not is_session(market, now_t.date()) else prev_session(market, now_t.date())
        if not is_session(market, now_t.date()):
            # walk back from today to last session
            cur = now_t.date()
            while not is_session(market, cur):
                cur -= timedelta(days=1)
            expected = cur
    behind, cur = 0, last
    while cur < expected:
        cur += timedelta(days=1)
        if is_session(market, cur):
            behind += 1
    state = DataState.OK if behind == 0 else DataState.STALE
    return {"state": state.value, "sessions_behind": behind,
            "expected_last_session": expected.isoformat(), "last_bar": last.isoformat()}


# -------------------------------------------------------------- indicators
def closes(bars: Sequence[Bar]) -> list[float]:
    return [b.adj_close if b.adj_close is not None else b.close for b in bars]


def sma(values: Sequence[float], n: int) -> float | None:
    if len(values) < n or n <= 0:
        return None
    return sum(values[-n:]) / n


def ema_series(values: Sequence[float], n: int) -> list[float]:
    if not values:
        return []
    k = 2 / (n + 1)
    out = [values[0]]
    for v in values[1:]:
        out.append(v * k + out[-1] * (1 - k))
    return out


def rsi(values: Sequence[float], n: int = 14) -> float | None:
    if len(values) <= n:
        return None
    gains, losses = [], []
    for i in range(1, len(values)):
        d = values[i] - values[i - 1]
        gains.append(max(d, 0.0)); losses.append(max(-d, 0.0))
    ag, al = sum(gains[:n]) / n, sum(losses[:n]) / n
    for i in range(n, len(gains)):
        ag = (ag * (n - 1) + gains[i]) / n
        al = (al * (n - 1) + losses[i]) / n
    if al == 0:
        return 100.0
    return 100 - 100 / (1 + ag / al)


def atr(bars: Sequence[Bar], n: int = 14) -> float | None:
    if len(bars) <= n:
        return None
    trs = []
    for i in range(1, len(bars)):
        b, p = bars[i], bars[i - 1]
        trs.append(max(b.high - b.low, abs(b.high - p.close), abs(b.low - p.close)))
    a = sum(trs[:n]) / n
    for tr in trs[n:]:
        a = (a * (n - 1) + tr) / n
    return a


def pct_change(values: Sequence[float], n: int) -> float | None:
    if len(values) <= n or values[-1 - n] == 0:
        return None
    return (values[-1] / values[-1 - n] - 1) * 100


def realized_vol_annual(values: Sequence[float], n: int = 20) -> float | None:
    if len(values) <= n:
        return None
    rets = [math.log(values[i] / values[i - 1]) for i in range(len(values) - n, len(values))
            if values[i - 1] > 0 and values[i] > 0]
    if len(rets) < 5:
        return None
    mean = sum(rets) / len(rets)
    var = sum((r - mean) ** 2 for r in rets) / (len(rets) - 1)
    return math.sqrt(var) * math.sqrt(252) * 100


def swing_levels(bars: Sequence[Bar], lookback: int = 60) -> dict[str, Any]:
    """Support/resistance from swing highs/lows + recent range (no lookahead:
    only bars supplied, which callers must truncate to as-of)."""
    rows = list(bars[-lookback:])
    if len(rows) < 10:
        return {"support": [], "resistance": [], "range_high": None, "range_low": None}
    price = rows[-1].close
    supports, resistances = [], []
    for i in range(2, len(rows) - 2):
        lo = rows[i].low
        if lo == min(r.low for r in rows[i - 2:i + 3]) and lo < price:
            supports.append(round(lo, 4))
        hi = rows[i].high
        if hi == max(r.high for r in rows[i - 2:i + 3]) and hi > price:
            resistances.append(round(hi, 4))
    return {"support": sorted(set(supports), reverse=True)[:3],
            "resistance": sorted(set(resistances))[:3],
            "range_high": max(r.high for r in rows), "range_low": min(r.low for r in rows)}


def technical_snapshot(bars: Sequence[Bar]) -> dict[str, Any]:
    c = closes(bars)
    if not c:
        return {"state": DataState.UNAVAILABLE.value, "bars": 0}
    price = c[-1]
    macd = macd_sig = None
    if len(c) >= 35:
        e12, e26 = ema_series(c, 12), ema_series(c, 26)
        macd_line = [a - b for a, b in zip(e12, e26)]
        macd, macd_sig = macd_line[-1], ema_series(macd_line, 9)[-1]
    vols = [b.volume for b in bars]
    vol20 = sma(vols, 20)
    return {
        "state": DataState.OK.value, "bars": len(bars), "price": price,
        "last_date": bars[-1].date,
        "sma20": sma(c, 20), "sma50": sma(c, 50), "sma200": sma(c, 200),
        "ema12": ema_series(c, 12)[-1] if c else None,
        "rsi14": rsi(c), "atr14": atr(bars),
        "atr_pct": (atr(bars) / price * 100) if atr(bars) and price else None,
        "macd": macd, "macd_signal": macd_sig,
        "ret_5d_pct": pct_change(c, 5), "ret_20d_pct": pct_change(c, 20),
        "ret_60d_pct": pct_change(c, 60), "ret_252d_pct": pct_change(c, 252),
        "vol_ratio_20d": (vols[-1] / vol20) if vol20 else None,
        "avg_volume_20d": vol20,
        "realized_vol_20d_pct": realized_vol_annual(c, 20),
        "dist_sma50_pct": ((price / sma(c, 50) - 1) * 100) if sma(c, 50) else None,
        "dist_sma200_pct": ((price / sma(c, 200) - 1) * 100) if sma(c, 200) else None,
        "levels": swing_levels(bars),
        "high_52w": max(b.high for b in bars[-252:]),
        "low_52w": min(b.low for b in bars[-252:]),
    }
