import pytest
from app.service import normalize_symbol


def test_symbol_normalization():
    assert normalize_symbol("aapl", "US") == "AAPL"
    assert normalize_symbol("reliance", "IN") == "RELIANCE.NS"
    assert normalize_symbol("M&M", "IN") == "M&M.NS"
    assert normalize_symbol("RELIANCE.BO", "IN") == "RELIANCE.BO"


def test_rejects_invalid_ticker():
    with pytest.raises(ValueError):
        normalize_symbol("NVIDIA/BUY", "US")
