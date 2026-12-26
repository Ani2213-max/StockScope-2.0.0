import pytest
from fastapi.testclient import TestClient

import app.main as main
from app.main import app
from app.providers import DataUnavailable

def _stub_auth(request: main.Request):
    """Test-only stand-in for the owner-cookie dependency.

    Production auth is solely the owner session cookie (app.owners); the
    shared-key legacy_auth was removed. This stub keeps the v3 contract
    suite exercising per-device data isolation via X-Device-Id without
    reintroducing any credential path in app code.
    """
    from fastapi import HTTPException
    device = request.headers.get("x-device-id") or "local"
    if not main.limiter.allow(device):
        raise HTTPException(429, "Rate limit exceeded; slow down")
    return device


@pytest.fixture(autouse=True)
def stubbed_auth():
    app.dependency_overrides[main.auth] = _stub_auth
    yield
    app.dependency_overrides.pop(main.auth, None)


H = {"X-Device-Id": "device-aaaa1111"}


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setattr(main, "get_smart_money", lambda *args: {"available": False, "status": "test_stub", "score": None, "activity": [], "note": "Test stub"})
    main.limiter.hits.clear()
    main.ai_chat_limiter.hits.clear()
    with TestClient(app) as c:
        yield c


def test_public_endpoints(client):
    root = client.get("/")
    assert root.status_code == 200 and "text/html" in root.headers.get("content-type", "")
    assert "StockScope" in root.text
    assert "text/javascript" in client.get("/app.js").headers.get("content-type", "")
    app_js = "\n".join(client.get("/"+name+".js").text for name in ("app","research","chart","command-center"))
    assert "renderChart" in app_js and "data-chart-range" in app_js
    assert "renderTechnical" in app_js and "renderNews" in app_js
    assert "renderChat" in app_js and "/chat/stock" in app_js and 'fetch("/api"+path' in app_js
    assert "Detailed technical analysis" in app_js and "Company news and potential catalysts" in app_js
    assert 'id="picks-sort"' in app_js and "Lowest share price first" in app_js
    assert "not a measured historical win rate" in app_js
    assert 'aria-pressed="' in app_js and "watch-added" in app_js
    assert client.get("/styles.css").status_code == 200
    assert client.get("/manifest.webmanifest").status_code == 200
    assert client.get("/sw.js").status_code == 200
    h = client.get("/api/health").json()
    assert h["status"] == "ok" and h["schema_version"] >= 3
    cfg = client.get("/api/config").json()
    assert {m["code"] for m in cfg["markets"]} == {"US", "CA"}
    assert cfg["default_weights"]["technical"] == pytest.approx(0.30)
    assert "educational market research" in cfg["disclaimer"]
    ids = {u["id"] for u in client.get("/api/universes").json()["universes"]}
    assert ids == {"SP500", "NASDAQ100", "TSX50"}
    assert "rsi_14" in client.get("/api/indicators/explain").json()["explanations"]


def test_owner_cookie_is_sole_auth_path():
    # Real dependency, no stub: device-id / shared-key headers never
    # authenticate; only the owner session cookie does.
    assert not hasattr(main, "legacy_auth")
    from app import config
    assert not hasattr(config, "API_KEY")
    app.dependency_overrides.pop(main.auth)
    main.limiter.hits.clear()
    with TestClient(app) as c:
        assert c.get("/api/health").status_code == 200  # health stays open for uptime checks
        assert c.get("/api/watchlist").status_code == 401
        assert c.get("/api/watchlist", headers=H).status_code == 401
        assert c.get("/api/watchlist", headers={"X-API-Key": "secret-key-123", **H}).status_code == 401
        assert c.get("/api/watchlist", headers={"Authorization": "Bearer secret-key-123", **H}).status_code == 401


def test_rate_limit(monkeypatch):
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



def test_stock_ai_chat_rules_fallback_when_gemini_is_not_configured(client, monkeypatch):
    monkeypatch.setattr(main, "GEMINI_API_KEY", "")
    monkeypatch.setattr(main, "NVIDIA_API_KEY", "")
    response = client.post("/api/chat/stock", json={
        "symbol": "AAPL", "market": "US",
        "messages": [{"role": "user", "content": "Give me a detailed stock analysis."}],
        "stock_context": {"symbol": "AAPL", "news": []},
    }, headers=H)
    assert response.status_code == 200
    assert response.json()["provider"] == "StockScope rules"


def test_analysis_endpoint_and_threshold_params(client, fake_hub):
    r = client.get("/api/analysis/TEST")
    assert r.status_code == 200
    a = r.json()
    assert a["quote"]["delay_label"] and a["quote"]["provider"] and a["quote"]["as_of_utc"]
    assert len(a["chart"]) >= 200 and {"date", "close", "sma20", "sma50"} <= set(a["chart"][-1])
    assert a["thresholds"] == {"strong_buy": 85.0, "buy": 70.0, "hold": 45.0}
    custom = client.get("/api/analysis/TEST?strong_buy=99&buy=98&hold=97").json()
    assert custom["verdict"] == "Avoid" and custom["thresholds"]["buy"] == 98
    assert client.get("/api/analysis/TEST?strong_buy=50&buy=60&hold=40").status_code == 400
    w = client.get("/api/analysis/TEST?technical=100&fundamental=0&sentiment=0&risk=0").json()
    assert w["weights"]["technical"] == 1.0


def test_analysis_sanitizes_non_finite_market_data(client, monkeypatch):
    monkeypatch.setattr(main.svc, "analyze_stock", lambda *args, **kwargs: {
        "symbol": "TEST", "score": float("nan"),
        "quote": {"price": float("inf")},
        "dimensions": {"technical": float("-inf")},
    })
    response = client.get("/api/analysis/TEST")
    assert response.status_code == 200
    payload = response.json()
    assert payload["score"] is None
    assert payload["quote"]["price"] is None
    assert payload["dimensions"]["technical"] is None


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
    assert fired == []  # closed quote in fake_hub cannot trigger
    assert client.get("/api/notifications", headers=H).json()["items"] == []


def test_shared_key_headers_do_not_authenticate():
    import app.main as m
    app.dependency_overrides.pop(main.auth)
    c = TestClient(m.app)
    assert c.get("/api/config").status_code == 401
    assert c.get("/api/config", headers={"Authorization": "Bearer secret-key-123"}).status_code == 401
    assert c.get("/api/config", headers={"X-API-Key": "secret-key-123"}).status_code == 401
    assert c.get("/api/config", headers=H).status_code == 401


def test_stock_chat_rules_answer_without_server_ai(client, monkeypatch):
    monkeypatch.setattr(main, "GEMINI_API_KEY", "")
    monkeypatch.setattr(main, "NVIDIA_API_KEY", "")
    r = client.post("/api/chat/stock", json={
        "symbol": "AAPL", "market": "US",
        "messages": [{"role": "user", "content": "Why wait?"}],
        "stock_context": {"score": 75, "verdict": "Buy"},
    }, headers=H)
    assert r.status_code == 200
    assert r.json()["provider"] == "StockScope rules" and r.json()["deterministic"] is True
    assert "rules-based" in r.json()["reply"]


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
    assert "saved_portfolio_position" not in system_text  # personal finance never goes to a model


def test_stock_chat_validates_last_message_role(client, monkeypatch):
    monkeypatch.setattr(main, "GEMINI_API_KEY", "test-key")
    r = client.post("/api/chat/stock", json={
        "symbol": "AAPL", "messages": [{"role": "assistant", "content": "Hello"}],
    }, headers=H)
    assert r.status_code == 422


def test_canadian_daily_picks_starts_scan_when_cache_is_empty(client, monkeypatch):
    started = []
    monkeypatch.setattr(main.svc, "scan_status", lambda: {"runs": [], "running": []})
    monkeypatch.setattr(main.svc, "latest_snapshots", lambda *args, **kwargs: [])
    monkeypatch.setattr(main.svc, "start_scan_background", lambda universe, device: started.append((universe, device)) or True)
    response = client.get("/api/daily-picks?market=CA", headers=H)
    assert response.status_code == 200
    payload = response.json()
    assert payload["status"] == "scanning"
    assert "Canadian TSX scan is running" in payload["note"]
    assert started == [("TSX50", "device-aaaa1111")]

def test_us_daily_picks_starts_both_scans_when_cache_is_empty(client, monkeypatch):
    started = []
    monkeypatch.setattr(main.svc, "scan_status", lambda: {"runs": [], "running": []})
    monkeypatch.setattr(main.svc, "latest_snapshots", lambda *args, **kwargs: [])
    monkeypatch.setattr(main.svc, "start_scan_background", lambda universe, device: started.append((universe, device)) or True)
    response = client.get("/api/daily-picks?market=US", headers=H)
    assert response.status_code == 200
    payload = response.json()
    assert payload["status"] == "scanning"
    assert "US S&P 500 and Nasdaq 100 scan is running" in payload["note"]
    assert started == [("SP500", "device-aaaa1111"), ("NASDAQ100", "device-aaaa1111")]


def test_stock_chat_prefers_nvidia_nim_when_configured(client, monkeypatch):
    monkeypatch.setattr(main, "NVIDIA_API_KEY", "test-nvidia-key")
    monkeypatch.setattr(main, "NVIDIA_MODEL", "nvidia/nemotron-3-ultra-550b-a55b")
    monkeypatch.setattr(main, "GEMINI_API_KEY", "test-gemini-key")
    captured = {}

    class FakeResponse:
        def raise_for_status(self):
            return None

        def json(self):
            return {"choices": [{"message": {"content": "NVIDIA research reply"}}]}

    class FakeClient:
        def __init__(self, timeout):
            pass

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
    response = client.post("/api/chat/stock", json={
        "symbol": "NVDA", "market": "US",
        "messages": [{"role": "user", "content": "Analyze this stock."}],
        "stock_context": {"quote": {"price": 100}},
    }, headers=H)
    assert response.status_code == 200
    assert response.json()["provider"] == "NVIDIA NIM"
    assert response.json()["model"] == "nvidia/nemotron-3-ultra-550b-a55b"
    assert response.json()["reply"] == "NVIDIA research reply"
    assert captured["url"] == "https://integrate.api.nvidia.com/v1/chat/completions"
    assert captured["headers"]["Authorization"] == "Bearer test-nvidia-key"
    assert captured["body"]["messages"][0]["role"] == "system"


def test_command_center_returns_real_usd_cad_snapshot(client, monkeypatch):
    from app import service as svc

    analysis = {
        "symbol": "RY", "currency": "CAD", "verdict": "Buy", "score": 78.0,
        "confidence": 81.0, "signal_valid": True, "horizon": "Swing",
        "summary": "Provider-backed test summary.", "risk_level": "Moderate",
        "data_coverage": 92.0, "quote": {
            "price": 110.0, "change_pct": 1.25, "delay_label": "Delayed quote", "data_status": "last_close",
            "provider": "Test", "as_of_utc": "2026-12-15T15:00:00+00:00",
        },
        "sources": {"prices": "Test provider", "stale": False},
        "indicators": {"rsi_14": 55.0}, "fundamentals": {
            "pe": 12.0, "revenue_growth": 0.12, "roe": 0.15,
            "operating_margin": 0.30, "dividend_yield": 0.04, "beta": 0.8,
        },
        "trade_plan": {"entry_range": [108.0, 111.0], "stop_loss": 102.0,
                       "target_1": 124.0, "target_2": 132.0, "target_3": 140.0,
                       "risk_reward": {"t1": 2.0}},
        "news": [{"title": "Test catalyst", "url": "https://example.com/news",
                  "source": "Test", "published_at": "2026-12-15T12:00:00Z"}],
        "key_risks": ["Test risk"], "bull_case": [], "bear_case": [],
        "sentiment": {"score": 62, "label": "positive", "method": "test"},
        "peer_comparison": [
            {"symbol": "TD", "sector": "Financials", "pe": 11.0, "revenue_growth": 0.06},
            {"symbol": "BNS", "sector": "Financials", "pe": 10.0, "revenue_growth": 0.04},
        ],
        "market_context": {"regime": "Bull", "vix": 16.0, "indices": {},
                           "macro": {}, "macro_risk_flags": []},
    }
    monkeypatch.setattr(svc, "analyze_stock", lambda *a, **k: analysis)
    monkeypatch.setattr(svc, "latest_snapshots", lambda *a, **k: [
        {"symbol": "RY", "score": 78.0, "verdict": "Buy"},
        {"symbol": "TD", "score": 70.0, "verdict": "Buy"},
        {"symbol": "BNS", "score": 60.0, "verdict": "Hold"},
    ])
    monkeypatch.setattr(svc, "portfolio_view", lambda device: {
        "positions": [{
            "symbol": "RY", "market": "CA", "currency": "CAD", "quantity": 2,
            "avg_cost": 100.0, "last_price": 110.0, "unrealized_pl": 20.0,
            "unrealized_pl_pct": 10.0, "sector": "Financials",
        }],
        "totals": {"CAD": {"market_value": 220.0, "unrealized_pl": 20.0,
                           "unrealized_pl_pct": 10.0}},
        "notes": [],
    })
    monkeypatch.setattr(svc, "watchlist_with_quotes", lambda device: [
        {"symbol": "SHOP", "market": "CA", "quote": {"price": 100.0, "currency": "CAD"},
         "verdict": "Hold"}
    ])
    monkeypatch.setattr(svc, "get_alerts", lambda device: [])
    monkeypatch.setattr(svc.HUB, "get_quote", lambda symbol, history=None: {
        "price": 1.35, "currency": "CAD", "as_of_utc": "2026-12-15T15:00:00Z"
    } if symbol == "CAD=X" else {})

    response = client.get("/api/command-center?ticker=RY&market=CA", headers=H)
    assert response.status_code == 200
    data = response.json()
    assert data["market"] == "CA" and data["currency"] == "CAD"
    assert data["signal"]["score"] == 78.0
    assert data["research"]["sources"][0]["url"] == "https://example.com/news"
    assert data["portfolio"]["total_usd"] == "162.96"
    assert data["portfolio"]["total_cad"] == "220.00"
    assert data["portfolio"]["positions"][0]["pnl_usd"] == "14.81"
    assert data["watchlist"]["tickers"] == ["SHOP"]
    assert data["watchlist"]["items"][0]["symbol"] == "SHOP"
    assert len(data["orchestrator"]["agents"]) == 6
    # Command Center improvements (3.7)
    assert data["signal"]["targets"] == [124.0, 132.0, 140.0]
    assert data["signal"]["risk_level"] == "Moderate"
    assert data["signal"]["data_coverage"] == 92.0
    assert data["signal"]["day_change_pct"] == 1.25
    assert data["research"]["fundamentals"]["margins"]["operating_pct"] == 30.0
    assert data["research"]["fundamentals"]["valuation"]["pe"] == 12.0
    assert data["research"]["fundamentals"]["dividend_yield_pct"] == 4.0
    assert data["peer_lab"]["metrics"]["relative_growth"] == 7.0
    assert data["peer_lab"]["metrics"]["peer_average_score"] == 65.0
    assert data["peer_lab"]["metrics"]["signal_divergence_z"] == 2.6
    assert data["portfolio"]["positions"][0]["verdict"] == "Buy"
    assert data["portfolio"]["positions"][0]["review_status"] == "positive"
    assert data["portfolio"]["health"]["positive_signals"] == 1
    assert data["portfolio"]["health"]["weighted_score"] == 78.0
    assert data["portfolio"]["health"]["largest_position"]["ticker"] == "RY"
    assert data["watchlist"]["summary"]["neutral_signals"] == 1
    assert data["orchestrator"]["health"]["total_agents"] == 6
    assert any("100.0% of priced holdings" in warning for warning in data["orchestrator"]["warnings"])


def test_command_center_does_not_invent_missing_signal_or_portfolio_data(client, monkeypatch):
    from app import service as svc

    monkeypatch.setattr(svc, "analyze_stock", lambda *a, **k: {
        "symbol": "AAPL", "quote": {}, "sources": {}, "indicators": {},
        "fundamentals": {}, "trade_plan": {}, "score": None, "confidence": None,
        "signal_valid": False, "verdict": "Insufficient data",
        "peer_comparison": [], "market_context": {},
    })
    monkeypatch.setattr(svc, "latest_snapshots", lambda *a, **k: [])
    monkeypatch.setattr(svc, "portfolio_view", lambda device: {
        "positions": [], "totals": {}, "notes": [],
    })
    monkeypatch.setattr(svc, "watchlist_with_quotes", lambda device: [])
    monkeypatch.setattr(svc, "get_alerts", lambda device: [])
    monkeypatch.setattr(svc.HUB, "get_quote", lambda *a, **k: {})

    response = client.get("/api/command-center?ticker=AAPL&market=US", headers=H)
    assert response.status_code == 200
    data = response.json()
    assert data["signal"]["status"] == "idle"
    assert data["signal"]["signal_state"] is None
    assert data["signal"]["score"] is None
    assert data["signal"]["entry"] is None
    assert data["research"]["sources"] == []
    assert data["portfolio"]["total_usd"] is None
    assert data["portfolio"]["total_cad"] is None
    assert data["orchestrator"]["market_feed"] == "down"
    assert data["signal"]["targets"] == [None, None, None]
    assert data["portfolio"]["health"]["position_count"] == 0
    assert data["portfolio"]["health"]["weighted_score"] is None
    assert data["peer_lab"]["metrics"]["signal_divergence_z"] is None
    assert any("not validated" in warning for warning in data["orchestrator"]["warnings"])
