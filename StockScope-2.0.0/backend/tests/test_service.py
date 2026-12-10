import pytest
from app.service import normalize_symbol


def test_symbol_normalization():
    assert normalize_symbol("aapl", "US") == "AAPL"
    with pytest.raises(ValueError):
        normalize_symbol("reliance", "IN")
    with pytest.raises(ValueError):
        normalize_symbol("RELIANCE.NS", "US")
    with pytest.raises(ValueError):
        normalize_symbol("RELIANCE.BO", "US")


def test_rejects_invalid_ticker():
    with pytest.raises(ValueError):
        normalize_symbol("NVIDIA/BUY", "US")
