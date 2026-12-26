import numpy as np
import pandas as pd
import pytest


def make_history(n=900, drift=0.00055, vol=0.012, seed=42, end=None):
    rng = np.random.default_rng(seed)
    returns = rng.normal(drift, vol, n)
    close = 100 * np.exp(np.cumsum(returns))
    open_ = close * (1 + rng.normal(0, 0.002, n))
    high = np.maximum(open_, close) * (1 + rng.uniform(0.001, 0.018, n))
    low = np.minimum(open_, close) * (1 - rng.uniform(0.001, 0.018, n))
    volume = rng.integers(800_000, 1_800_000, n)
    dates = pd.bdate_range(end=end, periods=n) if end else pd.bdate_range("2022-01-03", periods=n)
    return pd.DataFrame({"Open": open_, "High": high, "Low": low, "Close": close, "Volume": volume}, index=dates)


@pytest.fixture
def history():
    return make_history()


@pytest.fixture(autouse=True)
def isolated_db(tmp_path, monkeypatch):
    """Every test gets a fresh migrated SQLite file; no test touches the network unless it patches providers."""
    from app import db
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "test.db")
    db.init_db()
    from app import yahoo
    yahoo._breaker.clear()
    from app import main as _main
    _main.login_limiter.hits.clear()  # per-process limiter must not leak across tests
    yield


CTX = {"regime": "Bull", "vix": 16.0, "macro_risk_flags": [], "indices": {}, "sectors": {}, "macro": {"fred": {}}}
GOOD_F = {"name": "Test Corp", "sector": "Technology", "pe": 22, "roe": 0.2, "roic": 0.15, "revenue_growth": 0.12,
          "earnings_growth": 0.18, "operating_margin": 0.22, "fcf": 1000, "debt_equity": 0.3, "beta": 1.1,
          "market_cap": 5e10, "pb": 4, "peg": 1.4, "dividend_yield": 0.01, "payout_ratio": 0.2}
NEWS = [{"title": f"Company beats earnings estimates {i}", "summary": "", "source": "T", "url": "u", "published_at": ""} for i in range(5)]


@pytest.fixture
def fake_hub(monkeypatch, history):
    """Patch the provider hub with deterministic offline data."""
    from app import service as svc
    from app.sentiment import keyword_sentiment
    hub = svc.HUB
    monkeypatch.setattr(hub, "get_history", lambda s, p="2y": (history, "Test provider", False))
    monkeypatch.setattr(hub, "get_benchmark_history", lambda m: make_history(seed=7))
    monkeypatch.setattr(hub, "get_quote", lambda s, h=None: {
        "price": float(history["Close"].iloc[-1]), "previous_close": float(history["Close"].iloc[-2]),
        "change_pct": 0.5, "currency": "USD", "as_of_utc": "2026-01-02T15:00:00+00:00", "provider": "Test",
        "source": "Test", "market_session": "Closed", "data_status": "last_close", "delay_label": "Market closed", "intraday_quote": False})
    monkeypatch.setattr(hub, "get_fundamentals", lambda s: (dict(GOOD_F), ["Test"]))
    monkeypatch.setattr(hub, "get_news", lambda s, limit=12: (list(NEWS), ["Test"]))
    monkeypatch.setattr(hub, "sentiment_summary", lambda s, n: keyword_sentiment(n))
    monkeypatch.setattr(hub, "market_context", lambda: dict(CTX))
    monkeypatch.setattr(hub, "get_peers", lambda s, n=4: [])
    monkeypatch.setattr(hub, "write_research_summary", lambda a: None)
    return hub
