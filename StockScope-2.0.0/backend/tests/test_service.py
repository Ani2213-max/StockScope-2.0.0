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
