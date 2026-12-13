import pytest
from fastapi.testclient import TestClient

import app.main as main
from app.main import app
from app.providers import DataUnavailable

H = {"X-Device-Id": "device-aaaa1111"}


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setattr(main, "API_KEY", "")
    monkeypatch.setattr(main, "get_smart_money", lambda *args: {"available": False, "status": "test_stub", "score": None, "activity": [], "note": "Test stub"})
    main.limiter.hits.clear()
    main.ai_chat_limiter.hits.clear()
    with TestClient(app) as c:
        yield c


def test_public_endpoints(client):
    assert client.get("/").status_code == 200
    h = client.get("/api/health").json()
    assert h["status"] == "ok" and h["schema_version"] >= 3
    cfg = client.get("/api/config").json()
    assert {m["code"] for m in cfg["markets"]} == {"US", "CA"}
    assert cfg["default_weights"]["technical"] == pytest.approx(0.30)
    assert "educational market research" in cfg["disclaimer"]
    ids = {u["id"] for u in client.get("/api/universes").json()["universes"]}
    assert ids == {"SP500", "NASDAQ100", "TSX50"}
    assert "rsi_14" in client.get("/api/indicators/explain").json()["explanations"]


def test_auth_required_when_key_set(monkeypatch):
    monkeypatch.setattr(main, "API_KEY", "secret-key-123")
    main.limiter.hits.clear()
    with TestClient(app) as c:
        assert c.get("/api/health").status_code == 200                       # health stays open for uptime checks
        assert c.get("/api/watchlist").status_code == 401
        assert c.get("/api/watchlist", headers={"X-API-Key": "wrong"}).status_code == 401
        assert c.get("/api/watchlist", headers={"X-API-Key": "secret-key-123", **H}).status_code == 200
        assert c.get("/api/watchlist", headers={"X-API-Key": "secret-key-123", "X-Device-Id": "bad id!"}).status_code == 400


def test_rate_limit(monkeypatch):
    monkeypatch.setattr(main, "API_KEY", "")
    monkeypatch.setattr(main, "limiter", main.RateLimiter(5))
    with TestClient(app) as c:
        codes = [c.get("/api/watchlist", headers=H).status_code for _ in range(8)]
    assert codes[:5] == [200] * 5 and 429 in codes[5:]


def test_device_isolation_and_crud(client):
    other = {"X-Device-Id": "device-bbbb2222"}
    assert client.post("/api/watchlist", json={"symbol": "msft", "market": "US"}, headers=H).json() == {"symbol": "MSFT", "market": "US"}
    assert client.post("/api/watchlist", json={"symbol": "tcs", "market": "XX"}, headers=H).status_code == 400
    assert client.get("/api/watchlist?market=XX", headers=H).status_code == 400
    assert client.get("/api/watchlist", headers=other).json()["items"] == []
    assert client.delete("/api/watchlist/US/MSFT", headers=other).json()["deleted"] is False
    assert client.delete("/api/watchlist/US/MSFT", headers=H).json()["deleted"] is True
    p = client.post("/api/portfolio", json={"symbol": "NVDA", "market": "US", "quantity": 2, "avg_cost": 100}, headers=H)
    assert p.status_code == 200
    assert client.delete(f"/api/portfolio/{p.json()['id']}", headers=other).json()["deleted"] is False
    assert client.delete(f"/api/portfolio/{p.json()['id']}", headers=H).json()["deleted"] is True


def test_input_validation(client):
    assert client.post("/api/watchlist", json={"symbol": "NV/DA"}, headers=H).status_code == 400
    assert client.post("/api/watchlist", json={"symbol": "AAPL", "market": "XX"}, headers=H).status_code == 400
    assert client.post("/api/portfolio", json={"symbol": "AAPL", "quantity": -1, "avg_cost": 1}, headers=H).status_code == 422
    assert client.post("/api/alerts", json={"symbol": "AAPL", "kind": "rsi_above"}, headers=H).status_code == 400
    assert client.get("/api/analysis/AAPL?technical=500").status_code == 422
    assert client.get("/api/screener?sort=nonsense").status_code == 400
    r = client.post("/api/portfolio/position-size", json={"capital": 10000, "risk_pct": 1, "entry": 100, "stop": 101})
    assert r.status_code == 400


def test_position_size_endpoint(client):
    r = client.post("/api/portfolio/position-size", json={"capital": 10000, "risk_pct": 1, "entry": 100, "stop": 95, "fee_pct": 0, "max_position_pct": 100})
    assert r.status_code == 200 and r.json()["shares"] == 20
    assert client.post("/api/portfolio/position-size", json={"capital": 10000, "risk_pct": 9, "entry": 100, "stop": 95}).status_code == 422


def test_analysis_endpoint_and_threshold_params(client, fake_hub):
    r = client.get("/api/analysis/TEST")
    assert r.status_code == 200
    a = r.json()
    assert a["quote"]["delay_label"] and a["quote"]["provider"] and a["quote"]["as_of_utc"]
    assert a["thresholds"] == {"strong_buy": 85.0, "buy": 70.0, "hold": 45.0}
    custom = client.get("/api/analysis/TEST?strong_buy=99&buy=98&hold=97").json()
    assert custom["verdict"] == "Avoid" and custom["thresholds"]["buy"] == 98
    assert client.get("/api/analysis/TEST?strong_buy=50&buy=60&hold=40").status_code == 400
    w = client.get("/api/analysis/TEST?technical=100&fundamental=0&sentiment=0&risk=0").json()
    assert w["weights"]["technical"] == 1.0


def test_smart_money_is_context_only_and_never_changes_signal_weights(client, fake_hub, monkeypatch):
    monkeypatch.setattr(main, "get_smart_money", lambda *args: {
        "available": True, "status": "reported_activity", "score": 100.0,
        "new_count": 1, "added_count": 1, "reduced_count": 0, "exited_count": 0,
        "activity": [], "note": "Delayed quarterly filings",
    })
    result = client.get("/api/analysis/TEST").json()
    assert result["smart_money"]["available"] is True
    assert result["smart_money"]["context_only"] is True
    assert result["smart_money"]["score_influence"] is False
    assert "smart_money" not in result["dimensions"]
    assert "smart_money" not in result["weights"]
    assert "smart_money" not in result["weights_used"]
    assert "score_before_smart_money" not in result


def test_portfolio_review_analyzes_saved_us_and_canadian_positions(client, monkeypatch):
    from app import service as svc

    headers = {"X-Device-Id": "review-device-1"}
    assert client.post("/api/portfolio", json={
        "symbol": "NVDA", "market": "US", "quantity": 2, "avg_cost": 100,
    }, headers=headers).status_code == 200
    assert client.post("/api/portfolio", json={
        "symbol": "SHOP", "market": "CA", "quantity": 3, "avg_cost": 100,
    }, headers=headers).status_code == 200

    def fake_analysis(symbol, market, weights=None, persist=True, thresholds=None, use_cache=True, **kwargs):
        price = 120.0 if symbol == "NVDA" else 90.0
        verdict = "Buy" if symbol == "NVDA" else "Hold"
        return {
            "symbol": symbol, "market": market, "name": symbol + " Inc.",
            "price": price, "currency": "USD" if market == "US" else "CAD",
            "score": 78.0 if verdict == "Buy" else 58.0,
            "verdict": verdict, "risk_level": "Medium", "horizon": "1–6 months",
            "signal_valid": True, "data_coverage": 85.0,
            "quote": {"delay_label": "Yahoo quote may be delayed", "as_of_utc": "2026-12-11T15:00:00Z"},
            "sources": {"price_as_of": "2026-12-11", "quote_as_of": "2026-12-11T15:00:00Z"},
            "bull_case": ["Revenue trend improved."],
            "key_risks": ["Valuation risk."],
        }

    monkeypatch.setattr(svc, "analyze_stock", fake_analysis)
    response = client.get("/api/portfolio/review", headers=headers)
    assert response.status_code == 200
    payload = response.json()
    assert payload["count"] == 2
    assert payload["summary"]["positive_signals"] == 1
    assert payload["summary"]["neutral_signals"] == 1
    by_symbol = {p["symbol"]: p for p in payload["positions"]}
    assert by_symbol["NVDA"]["unrealized_pl"] == 40.0
    assert by_symbol["NVDA"]["return_pct"] == 20.0
    assert by_symbol["SHOP"]["unrealized_pl"] == -30.0
    assert by_symbol["SHOP"]["currency"] == "CAD"
    assert by_symbol["SHOP"]["quote_label"] == "Yahoo quote may be delayed"


def test_unsupported_markets_and_exchange_suffixes_are_rejected(client, fake_hub):
    assert client.get("/api/analysis/RELIANCE?market=XX").status_code == 400
    assert client.get("/api/analysis/EXAMPLE.ZZ").status_code == 400


def test_canadian_market_config_watchlist_and_cad_portfolio(client, fake_hub):
    config = client.get("/api/config").json()
    markets = {item["code"]: item for item in config["markets"]}
    assert markets["CA"]["currency"] == "CAD"
    assert "TSX" in markets["CA"]["name"]
    added = client.post("/api/watchlist", json={"symbol": "SHOP", "market": "CA"}, headers=H)
    assert added.status_code == 200 and added.json()["symbol"] == "SHOP"
    from app.service import normalize_symbol
    assert normalize_symbol("ABST.NE", "CA") == "ABST.NE"
    rows = client.get("/api/watchlist?market=CA", headers=H).json()["items"]
    assert rows[0]["symbol"] == "SHOP" and rows[0]["market"] == "CA"
    position = client.post("/api/portfolio", json={
        "symbol": "RY", "market": "CA", "quantity": 2, "avg_cost": 140,
    }, headers=H)
    assert position.status_code == 200 and position.json()["currency"] == "CAD"


def test_failure_handling_provider_outage(client, monkeypatch):
    from app import service as svc
    monkeypatch.setattr(svc.HUB, "get_history", lambda s, p="2y": (_ for _ in ()).throw(DataUnavailable("all providers down")))
    r = client.get("/api/analysis/AAPL")
    assert r.status_code == 503 and "unavailable" in r.json()["detail"].lower()
    # the app stays usable
    assert client.get("/api/health").status_code == 200
    assert client.post("/api/watchlist", json={"symbol": "AAPL"}, headers=H).status_code == 200
    assert client.get("/api/screener").status_code == 200


def test_graceful_degradation_news_and_fundamentals_down(client, fake_hub, monkeypatch):
    monkeypatch.setattr(fake_hub, "get_news", lambda s, limit=12: ([], []))
    monkeypatch.setattr(fake_hub, "get_fundamentals", lambda s: ({}, []))
    a = client.get("/api/analysis/TEST").json()
    assert set(a["unavailable_components"]) == {"fundamental", "sentiment"}
    assert a["score"] is not None and a["confidence"] < 70


def test_backtest_endpoint(client, fake_hub):
    r = client.get("/api/backtest/TEST?horizon_days=20&signal_threshold=55")
    assert r.status_code == 200 and r.json()["trade_count"] > 0 and r.json()["price_source"] == "Test provider"
    assert client.get("/api/backtest/TEST?horizon_days=7").status_code == 400


def test_home_and_screener_after_analysis(client, fake_hub, monkeypatch):
    from app import service as svc
    monkeypatch.setattr(svc.HUB, "get_news", lambda s, limit=12: ([{"title": "Market rallies", "summary": "", "source": "x", "url": "u", "published_at": ""}], ["T"]))
    client.get("/api/analysis/TEST")
    s = client.get("/api/screener?market=US").json()
    assert s["count"] == 1 and s["results"][0]["symbol"] == "TEST"
    h = client.get("/api/home?market=US", headers=H).json()
    assert {"indices", "top_opportunities", "movers", "market_sentiment", "watchlist", "news", "scans"} <= set(h)


def test_alert_flow_and_device_registration(client, fake_hub):
    r = client.post("/api/alerts", json={"symbol": "TEST", "kind": "price_above", "threshold": 0.01}, headers=H)
    assert r.status_code == 200
    assert client.post("/api/devices", json={"fcm_token": "tok"}, headers=H).json()["registered"] is True
    fired = client.post("/api/alerts/check", headers=H).json()["triggered"]
    assert len(fired) == 1
    assert len(client.get("/api/notifications", headers=H).json()["items"]) == 1


def test_bearer_authorization_accepted(monkeypatch):
    import app.main as m
    monkeypatch.setattr(m, "API_KEY", "secret-key-123")
    from fastapi.testclient import TestClient
    c = TestClient(m.app)
    assert c.get("/api/config").status_code == 401
    assert c.get("/api/config", headers={"Authorization": "Bearer secret-key-123"}).status_code == 200
    assert c.get("/api/config", headers={"X-API-Key": "secret-key-123"}).status_code == 200
    assert c.get("/api/config", headers={"Authorization": "Bearer wrong"}).status_code == 401


def test_stock_chat_requires_server_ai_configuration(client, monkeypatch):
    monkeypatch.setattr(main, "GEMINI_API_KEY", "")
    r = client.post("/api/chat/stock", json={
        "symbol": "AAPL", "market": "US",
        "messages": [{"role": "user", "content": "I own 3 shares. Review my position."}],
        "stock_context": {"score": 75, "verdict": "Buy"},
    }, headers=H)
    assert r.status_code == 503
    assert "GEMINI_API_KEY" in r.json()["detail"]


def test_stock_chat_uses_stock_context_and_saved_position(client, monkeypatch):
    monkeypatch.setattr(main, "GEMINI_API_KEY", "test-server-only-key")
    captured = {}

    class FakeResponse:
        def raise_for_status(self):
            return None

        def json(self):
            return {"candidates": [{"content": {"parts": [{"text": "Your saved position is above its average entry, but review the downside risks."}]}}]}

    class FakeClient:
        def __init__(self, timeout):
            captured["timeout"] = timeout

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def post(self, url, headers, json):
            captured["url"] = url
            captured["headers"] = headers
            captured["body"] = json
            return FakeResponse()

    monkeypatch.setattr(main.httpx, "Client", FakeClient)
    added = client.post("/api/portfolio", json={
        "symbol": "AAPL", "market": "US", "quantity": 4, "avg_cost": 150,
    }, headers=H)
    assert added.status_code == 200

    r = client.post("/api/chat/stock", json={
        "symbol": "AAPL", "market": "US",
        "messages": [
            {"role": "user", "content": "Review my position."},
        ],
        "stock_context": {"symbol": "AAPL", "quote": {"price": 165}, "score": 72, "verdict": "Buy"},
    }, headers=H)
    assert r.status_code == 200
    data = r.json()
    assert "above its average entry" in data["reply"]
    assert data["position_context"]["quantity"] == 4
    assert data["position_context"]["average_entry_price"] == 150
    assert data["position_context"]["current_price"] == 165
    assert data["position_context"]["unrealized_pl"] == 60
    assert captured["url"].endswith(":generateContent")
    assert captured["headers"]["x-goog-api-key"] == "test-server-only-key"
    system_text = captured["body"]["systemInstruction"]["parts"][0]["text"]
    assert "stockscope" in system_text.lower()
    assert "saved_portfolio_position" in system_text


def test_stock_chat_validates_last_message_role(client, monkeypatch):
    monkeypatch.setattr(main, "GEMINI_API_KEY", "test-key")
    r = client.post("/api/chat/stock", json={
        "symbol": "AAPL", "messages": [{"role": "assistant", "content": "Hello"}],
    }, headers=H)
    assert r.status_code == 422
