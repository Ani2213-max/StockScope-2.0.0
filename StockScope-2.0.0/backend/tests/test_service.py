import pytest
from app.service import normalize_symbol, display_symbol


def test_symbol_normalization():
    assert normalize_symbol("aapl", "US") == "AAPL"
    with pytest.raises(ValueError):
        normalize_symbol("reliance", "IN")
    with pytest.raises(ValueError):
        normalize_symbol("RELIANCE.NS", "US")
    with pytest.raises(ValueError):
        normalize_symbol("RELIANCE.BO", "US")
    assert normalize_symbol("shop", "CA") == "SHOP.TO"
    assert normalize_symbol("SHOP.TO", "CA") == "SHOP.TO"
    assert normalize_symbol("BAM.V", "CA") == "BAM.V"
    assert normalize_symbol("ABC.CN", "CA") == "ABC.CN"
    assert display_symbol("SHOP.TO", "CA") == "SHOP"
    with pytest.raises(ValueError):
        normalize_symbol("SHOP.TO", "US")


def test_rejects_invalid_ticker():
    with pytest.raises(ValueError):
        normalize_symbol("NVIDIA/BUY", "US")


def test_peer_comparison_can_skip_slow_universe_fallback(monkeypatch):
    from app import service as svc

    monkeypatch.setattr(svc.HUB, "get_peers", lambda *args, **kwargs: [])
    monkeypatch.setattr(svc, "latest_snapshots", lambda *args, **kwargs: [])
    monkeypatch.setattr(
        svc, "_universe_peers",
        lambda *args, **kwargs: pytest.fail("slow universe fallback must be skipped"),
    )
    result = {"symbol": "AAPL", "market": "US", "sector": "Technology"}
    assert svc.peer_comparison(result, "AAPL", allow_universe_fallback=False) == []
