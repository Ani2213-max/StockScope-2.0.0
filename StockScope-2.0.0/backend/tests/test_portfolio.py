import pytest

from app import service as svc


def test_portfolio_metrics_values():
    pos = [{"currency": "USD", "quantity": 10, "avg_cost": 100, "last_price": 120, "sector": "Tech"},
           {"currency": "USD", "quantity": 5, "avg_cost": 200, "last_price": 150, "sector": "Energy"},
           {"currency": "USD", "quantity": 1, "avg_cost": 50, "last_price": None, "sector": "Tech"},
           {"currency": "INR", "quantity": 2, "avg_cost": 1000, "last_price": 1100, "sector": "Banks"}]
    m = svc.portfolio_metrics(pos)
    usd = m["USD"]
    assert usd["invested"] == 2050 and usd["market_value"] == 1950           # 1200 + 750
    assert usd["unrealized_pl"] == pytest.approx(1950 - 2000)                 # priced cost only (1000+1000)
    assert usd["unrealized_pl_pct"] == pytest.approx(-2.5)
    tech = next(s for s in usd["sector_exposure"] if s["sector"] == "Tech")
    assert tech["weight_pct"] == pytest.approx(1200 / 1950 * 100, abs=0.1)
    assert any("no available price" in w for w in usd["warnings"])
    assert any("Fewer than 5" in w for w in usd["warnings"])
    assert m["INR"]["unrealized_pl"] == 200                                    # currencies never mixed


def test_concentration_warnings():
    pos = [{"currency": "USD", "quantity": 1, "avg_cost": 100, "last_price": 100 if i else 900, "sector": "Tech"} for i in range(6)]
    w = svc.portfolio_metrics(pos)["USD"]["warnings"]
    assert any("Largest position" in x for x in w) and any("Tech is" in x for x in w)


def test_position_size_risk_budget():
    r = svc.position_size(10000, 1, 100, 95, fee_pct=0, max_position_pct=100)
    assert r["shares"] == 20 and r["max_loss_at_stop"] == 100 and r["binding_constraint"] == "risk budget"


def test_position_size_caps_and_costs():
    r = svc.position_size(10000, 1, 100, 99, fee_pct=0, max_position_pct=25)   # risk would allow 100 sh; cap = 25
    assert r["shares"] == 25 and r["binding_constraint"] == "max position size" and r["position_pct"] == 25
    with_fees = svc.position_size(10000, 1, 100, 95, fee_pct=0.5, max_position_pct=100)
    assert with_fees["shares"] < 20


def test_position_size_rejects_unsafe_inputs():
    for args in [(10000, 1, 100, 100), (10000, 6, 100, 95), (10000, 0, 100, 95)]:
        with pytest.raises(ValueError):
            svc.position_size(*args)


def test_add_position_validation():
    with pytest.raises(ValueError):
        svc.add_position("AAPL", "US", 0, 10)
    with pytest.raises(ValueError):
        svc.add_position("AAPL", "US", 1, -1)
    p = svc.add_position("shop", "CA", 3, 150, device_id="dev-aaaa1111")
    assert p["currency"] == "CAD" and p["symbol"] == "SHOP"
    assert svc.get_portfolio("dev-bbbb2222") == []     # device isolation


def test_portfolio_view_uses_labelled_quotes(fake_hub):
    svc.add_position("NVDA", "US", 10, 100, device_id="dev-aaaa1111")
    v = svc.portfolio_view("dev-aaaa1111")
    row = v["positions"][0]
    assert row["cost_basis"] == 1000 and row["market_value"] == pytest.approx(row["last_price"] * 10, abs=0.01)
    assert row["quote"]["delay_label"] and row["allocation_pct"] == 100.0


def test_combine_totals_converts_usd_to_cad():
    metrics = {
        "USD": {"invested": 1000.0, "market_value": 1200.0, "unrealized_pl": 200.0},
        "CAD": {"invested": 500.0, "market_value": 450.0, "unrealized_pl": -50.0},
    }
    combined = svc.combine_totals(metrics, 1.40)
    assert combined["base_currency"] == "CAD" and combined["usd_cad_rate"] == 1.40
    assert combined["invested"] == pytest.approx(1000 * 1.4 + 500)
    assert combined["market_value"] == pytest.approx(1200 * 1.4 + 450)
    assert combined["unrealized_pl"] == pytest.approx(200 * 1.4 - 50)


def test_combine_totals_without_fx_rate_excludes_usd():
    metrics = {
        "USD": {"invested": 1000.0, "market_value": 1200.0, "unrealized_pl": 200.0},
        "CAD": {"invested": 500.0, "market_value": 450.0, "unrealized_pl": -50.0},
    }
    combined = svc.combine_totals(metrics, None)
    assert combined["currencies_included"] == ["CAD"]
    assert combined["market_value"] == 450.0
    assert svc.combine_totals({"USD": metrics["USD"]}, None) is None
