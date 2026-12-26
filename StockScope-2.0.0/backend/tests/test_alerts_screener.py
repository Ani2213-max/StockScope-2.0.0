from app import service as svc
from app.db import save_snapshot


def base(**kw):
    a = {"symbol": "ACME", "market": "US", "verdict": "Buy", "score": 75, "confidence": 70, "signal_valid": True,
         "price": 100, "quote": {"price": 100}, "indicators": {"rsi_14": 72, "volume_ratio": 3.0, "macd_cross_up": True},
         "sentiment": {"drivers": [{"title": "ACME faces lawsuit", "impact": -1.8}]}, "fundamentals": {"next_earnings": "2099-01-01"}}
    a.update(kw)
    return a


def al(kind, th=None, verdict="Buy"):
    return {"kind": kind, "threshold": th, "verdict": verdict}


def test_alert_rules(monkeypatch):
    monkeypatch.setattr(svc.eligibility,"assess",lambda _: {"eligible": True})
    a = base()
    assert svc.evaluate_alert(al("verdict"), a)
    assert svc.evaluate_alert(al("verdict", verdict="Strong Buy"), base(verdict="Buy")) is None
    assert svc.evaluate_alert(al("verdict", verdict="Strong Buy"), base(verdict="Strong Buy"))
    assert svc.evaluate_alert(al("verdict"), base(verdict="Hold")) is None
    assert svc.evaluate_alert(al("verdict"), base(signal_valid=False)) is None
    assert svc.evaluate_alert(al("price_above", 99), a) and svc.evaluate_alert(al("price_above", 101), a) is None
    assert svc.evaluate_alert(al("price_below", 101), a) and svc.evaluate_alert(al("price_below", 99), a) is None
    assert svc.evaluate_alert(al("rsi_above", 70), a) and svc.evaluate_alert(al("rsi_below", 30), a) is None
    assert svc.evaluate_alert(al("macd_cross_up"), a) and svc.evaluate_alert(al("macd_cross_down"), a) is None
    assert svc.evaluate_alert(al("unusual_volume", 2.0), a) and svc.evaluate_alert(al("unusual_volume", 5.0), a) is None
    assert svc.evaluate_alert(al("news"), a) and svc.evaluate_alert(al("earnings", 7), a) is None


def test_alert_creation_validation_and_rearm(fake_hub, monkeypatch):
    monkeypatch.setattr(svc.eligibility,"assess",lambda _: {"eligible": True})
    import pytest
    with pytest.raises(ValueError):
        svc.create_alert("AAPL", "US", "price_above")                  # threshold required
    with pytest.raises(ValueError):
        svc.create_alert("AAPL", "US", "rsi_above", 150)
    with pytest.raises(ValueError):
        svc.create_alert("AAPL", "US", "nonsense")
    a = svc.create_alert("TEST", "US", "price_above", 0.01, device_id="dev-aaaa1111")   # always true
    fired = svc.check_alerts("dev-aaaa1111")
    assert len(fired) == 1 and "TEST" in fired[0]["title"]
    assert svc.check_alerts("dev-aaaa1111") == []
    notes = svc.list_notifications("dev-aaaa1111")
    assert len(notes) == 1 and svc.list_notifications("dev-bbbb2222") == []
    svc.evaluate_alerts_for("TEST", "US", base(symbol="TEST",quote={"price":0.001}))
    assert len(svc.check_alerts("dev-aaaa1111")) == 1


def snap(sym, score, verdict, conf, risk="Medium", sector="Tech", price=50, cap=5e10, rg=0.1, vol=1e6, tech=60, fund=60, market="US"):
    save_snapshot(sym, market, {"symbol": sym, "market": market, "name": sym, "sector": sector, "price": price, "score": score,
                                "verdict": verdict, "confidence": conf, "risk_level": risk, "horizon": "1–6 months",
                                "dimensions": {"technical": tech, "fundamental": fund, "sentiment": 50, "risk": 100 - score},
                                "fundamentals": {"market_cap": cap, "revenue_growth": rg}, "indicators": {"volume": vol},
                                "quote": {"change_pct": 1.0, "data_status": "delayed"}, "signal_valid": True})


def test_screener_filters_and_sorting():
    snap("AAA", 90, "Strong Buy", 80, "Low", "Tech", 20, 3e11, 0.3, 5e6, tech=95, fund=70)
    snap("BBB", 72, "Buy", 60, "High", "Energy", 150, 5e9, 0.02, 2e5, tech=50, fund=90)
    snap("CCC", 30, "Avoid", 90, "Very High", "Tech", 10, 1e9, -0.1, 1e4, tech=20, fund=30)
    snap("SHOP", 82, "Buy", 72, "Medium", "Technology", 90, 1e10, 0.15, 2e6, market="CA")
    r = svc.screen({"market": "US", "sort": "score"})
    assert [x["symbol"] for x in r["results"]] == ["AAA", "BBB", "CCC"]
    assert [x["symbol"] for x in svc.screen({"market": "US", "sort": "fundamental"})["results"]][0] == "BBB"
    assert [x["symbol"] for x in svc.screen({"market": "US", "sort": "technical"})["results"]][0] == "AAA"
    assert [x["symbol"] for x in svc.screen({"market": "US", "sort": "confidence"})["results"]][0] == "CCC"
    assert [x["symbol"] for x in svc.screen({"market": "US", "sort": "risk"})["results"]][0] == "CCC"   # highest risk-quality score first
    assert [x["symbol"] for x in svc.screen({"market": "US", "verdict": ["Buy", "Strong Buy"]})["results"]] == ["AAA", "BBB"]
    assert [x["symbol"] for x in svc.screen({"market": "US", "risk": ["Low"]})["results"]] == ["AAA"]
    assert [x["symbol"] for x in svc.screen({"market": "US", "sector": "energy"})["results"]] == ["BBB"]
    assert [x["symbol"] for x in svc.screen({"market": "US", "budget": 30})["results"]] == ["AAA", "CCC"]
    assert [x["symbol"] for x in svc.screen({"market": "US", "min_volume": 1e6})["results"]] == ["AAA"]
    assert [x["symbol"] for x in svc.screen({"market": "US", "min_revenue_growth": 5})["results"]] == ["AAA"]
    assert [x["symbol"] for x in svc.screen({"market": "US", "cap_band": ["Mega"]})["results"]] == ["AAA"]
    assert [x["symbol"] for x in svc.screen({"market": "US", "min_score": 70, "max_price": 100})["results"]] == ["AAA"]
    assert [x["symbol"] for x in svc.screen({"market": "CA"})["results"]] == ["SHOP"]


def test_scan_records_completeness(fake_hub, monkeypatch):
    from app import universes
    monkeypatch.setitem(universes.UNIVERSES["SP500"], "symbols", ["AAA", "BBB"])
    monkeypatch.setattr(svc.HUB, "get_sp500_symbols", lambda: [])
    orig = svc.analyze_stock

    def flaky(sym, *a, **k):
        if sym == "BBB":
            raise RuntimeError("provider down")
        return orig(sym, *a, **k)
    monkeypatch.setattr(svc, "analyze_stock", flaky)
    out = svc.run_scan("SP500")
    assert out["runs"][0]["status"] == "partial" and out["runs"][0]["failed"] == 1
    st = svc.scan_status()["runs"][0]
    assert st["universe"] == "SP500" and st["complete"] == 0 and "BBB" in st["note"] and st["finished_at"]
    assert any(s["symbol"] == "AAA" for s in svc.latest_snapshots("US"))
