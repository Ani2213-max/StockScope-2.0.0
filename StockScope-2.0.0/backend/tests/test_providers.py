import pandas as pd

from app.providers import ProviderHub


def test_normalize_fmp_stable_fundamentals():
    hub = ProviderHub()
    raw = {
        "profile": [{"companyName": "Example Corp", "sector": "Technology", "marketCap": 1_000_000_000, "beta": 1.2, "currency": "USD"}],
        "ratios": [{"priceEarningsRatioTTM": 24, "priceToBookRatioTTM": 4, "debtToEquityRatioTTM": 0.5,
                    "grossProfitMarginTTM": 0.6, "operatingProfitMarginTTM": 0.2, "netProfitMarginTTM": 0.15,
                    "dividendYieldTTM": 0.01, "dividendPayoutRatioTTM": 0.25}],
        "key_metrics": [{"returnOnEquity": 0.2, "returnOnInvestedCapital": 0.12, "evToEBITDA": 15}],
        "income": [{"revenue": 120, "netIncome": 24}, {"revenue": 100, "netIncome": 20}],
        "cashflow": [{"freeCashFlow": 18}],
    }
    result = hub._normalize_fundamentals(raw)
    assert result["name"] == "Example Corp"
    assert result["pe"] == 24
    assert result["roe"] == 0.2
    assert abs(result["revenue_growth"] - 0.2) < 1e-9
    assert abs(result["earnings_growth"] - 0.2) < 1e-9
    assert result["fcf"] == 18
    assert result["currency"] == "USD"


def test_quote_falls_back_to_latest_daily_close(monkeypatch):
    import app.providers as providers

    monkeypatch.setattr(providers, "FINNHUB_API_KEY", "")
    monkeypatch.setattr(providers, "cache_get", lambda _key: None)
    monkeypatch.setattr(providers.yahoo, "quote_from_chart", lambda _s: (_ for _ in ()).throw(RuntimeError("down")))
    monkeypatch.setattr(providers.yahoo, "breaker_open", lambda _n: True)
    monkeypatch.setattr(providers, "cache_set", lambda *_args, **_kwargs: None)
    dates = pd.date_range("2026-01-01", periods=2, freq="D")
    history = pd.DataFrame({"Close": [100.0, 102.0]}, index=dates)
    quote = ProviderHub().get_quote("TEST", history)
    assert quote["price"] == 102.0
    assert quote["intraday_quote"] is False
    assert "daily close" in quote["source"].lower()
