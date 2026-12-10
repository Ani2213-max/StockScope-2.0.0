import pytest
from fastapi.testclient import TestClient

import app.main as main
from app.main import app
from app.providers import DataUnavailable

H = {"X-Device-Id": "device-aaaa1111"}


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setattr(main, "API_KEY", "")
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
    assert {"SP500", "NASDAQ100", "TSX60"} <= ids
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
    assert client.post("/api/watchlist", json={"symbol": "shop", "market": "CA"}, headers=H).status_code == 200
    assert [i["symbol"] for i in client.get("/api/watchlist?market=CA", headers=H).json()["items"]] == ["SHOP"]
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


def test_canadian_symbols(client, fake_hub):
    a = client.get("/api/analysis/SHOP?market=CA").json()
    assert a["provider_symbol"] == "SHOP.TO" and a["symbol"] == "SHOP"
    b = client.get("/api/analysis/ABC.V?market=CA").json()
    assert b["provider_symbol"] == "ABC.V" and b["symbol"] == "ABC.V"
    assert a["currency"] in ("CAD", "USD")  # fake hub may supply its own currency


def test_india_is_no_longer_a_market(client):
    assert client.get("/api/analysis/TCS?market=IN").status_code == 400
    assert client.get("/api/watchlist?market=IN", headers=H).status_code == 400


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
            {"role": "assistant", "content": "The supplied analysis shows moderate upside but some valuation risk."},
            {"role": "user", "content": "How does that change if I hold for a year?"},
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
    system = captured["body"]["systemInstruction"]["parts"][0]["text"]
    assert "stockscope" in system.lower()
    assert "saved_portfolio_position" in system
    assert [turn["role"] for turn in captured["body"]["contents"]] == ["user", "model", "user"]
    assert "valuation risk" in captured["body"]["contents"][1]["parts"][0]["text"]
    assert "hold for a year" in captured["body"]["contents"][2]["parts"][0]["text"]

    # TSX positions are stored without the default .TO suffix; AI context must still find them.
    from app import service as svc
    canadian = svc.add_position("SHOP", "CA", 2, 100, device_id="device-aaaa1111")
    assert canadian["currency"] == "CAD"
    ca_context = main._saved_position_context("device-aaaa1111", "SHOP", "CA", 120)
    assert ca_context["quantity"] == 2
    assert ca_context["average_entry_price"] == 100
    assert ca_context["current_price"] == 120


def test_stock_chat_validates_last_message_role(client, monkeypatch):
    monkeypatch.setattr(main, "GEMINI_API_KEY", "test-key")
    r = client.post("/api/chat/stock", json={
        "symbol": "AAPL", "messages": [{"role": "assistant", "content": "Hello"}],
    }, headers=H)
    assert r.status_code == 422
