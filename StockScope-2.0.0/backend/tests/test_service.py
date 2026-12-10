import pytest
from app.service import normalize_symbol


def test_symbol_normalization():
    assert normalize_symbol("aapl", "US") == "AAPL"
    assert normalize_symbol("shop", "CA") == "SHOP.TO"
    assert normalize_symbol("RY.TO", "CA") == "RY.TO"
    assert normalize_symbol("ABC.V", "CA") == "ABC.V"
    assert normalize_symbol("abc.cn", "CA") == "ABC.CN"
    assert normalize_symbol("RCI.B", "CA") == "RCI-B.TO"
    assert normalize_symbol("^GSPTSE", "CA") == "^GSPTSE"
    with pytest.raises(ValueError):
        normalize_symbol("TCS", "IN")


def test_rejects_invalid_ticker():
    with pytest.raises(ValueError):
        normalize_symbol("NVIDIA/BUY", "US")
