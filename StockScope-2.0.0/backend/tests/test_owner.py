import pytest
from fastapi.testclient import TestClient
from app.main import app


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setenv("STOCKSCOPE_DURABLE", "true")
    with TestClient(app, base_url="https://testserver") as c:
        yield c


def enter(c, name="tester"):
    from app.owners import invite
    result = c.post("/api/session", headers={"X-StockScope":"1"},
                    json=dict(username=name, passphrase="temporary passphrase", invite=invite()))
    assert result.is_success
    assert all(x in result.headers["set-cookie"] for x in ["Secure","HttpOnly","SameSite=strict"])
    c.headers["X-CSRF-Token"] = result.json()["csrf"]


def test_no_device_auth_or_cross_owner_reads(client):
    c = client
    assert c.get("/api/watchlist", headers={"X-Device-Id":"device-aaaa1111"}).status_code == 401
    enter(c)
    assert c.post("/api/watchlist", json={"symbol":"ABC"}).is_success
    assert c.post("/api/watchlist", headers={"X-CSRF-Token":"wrong"},json={"symbol":"XYZ"}).status_code == 403
    assert c.get("/api/watchlist").headers["cache-control"] == "no-store"
    assert c.get("/api/account").json()["watchlist"][0]["symbol"]=="ABC"
    token = c.cookies.get("__Host-stockscope")
    assert c.delete("/api/session?all_sessions=true").is_success
    assert c.get("/api/watchlist",headers={"Cookie":f"__Host-stockscope={token}"}).status_code==401
    enter(c,"second")
    assert not c.get("/api/watchlist").json()["items"]
    assert c.delete("/api/account").is_success
    assert c.get("/api/account").status_code==401


def test_shell_has_no_stored_credentials(client):
    assert 'localStorage.getItem("ss_api_key")' not in client.get("/app.js").text
    assert "api-key" not in client.get("/").text


def test_export_and_deletion_include_legacy_paper_alerts_and_monitor(client):
    from app import monitor, owners, setups
    from app.db import db_session
    setups.init_setups()
    monitor.init_monitor()
    with db_session() as db:
        db.execute("INSERT INTO watchlist VALUES('legacydev1','RY','CA',0)")
        db.execute("INSERT INTO portfolio_positions(device_id,symbol,market,quantity,avg_cost,currency,created_at)"
                   " VALUES('legacydev1','RY','CA',5,100,'CAD',0)")
        db.execute("INSERT INTO alerts(device_id,symbol,market,created_at) VALUES('legacydev1','RY','CA',0)")
        db.execute("INSERT INTO notifications(device_id,title,body,created_at) VALUES('legacydev1','t','b',0)")
    result = client.post("/api/session", headers={"X-StockScope": "1"}, json=dict(
        username="recoverer", passphrase="temporary passphrase", invite=owners.invite("legacydev1")))
    assert result.is_success
    client.headers["X-CSRF-Token"] = result.json()["csrf"]
    uid = client.get("/api/account").json()
    assert uid["watchlist"][0]["symbol"] == "RY"          # recovered legacy rows exported
    assert uid["portfolio_positions"][0]["quantity"] == 5
    assert uid["alerts"] and uid["notifications"]
    assert uid["recovered_legacy"] == ["legacydev1"]
    with db_session() as db:
        owner_id = db.execute("SELECT id FROM owners WHERE username='recoverer'").fetchone()[0]
        db.execute("INSERT INTO paper_results VALUES(?,1,'CA:RY.TO','{}',NULL)", (owner_id,))
        db.execute("INSERT INTO money_profile VALUES(?,'profile','default','{}')", (owner_id,))
        db.execute("INSERT INTO monitor_profiles VALUES(?,'{}','{}')", (owner_id,))
        db.execute("INSERT INTO monitor_events(id,owner,category,body,created) VALUES('e1',?,'plan','x',0)",
                   (owner_id,))
    exported = client.get("/api/account").json()
    assert exported["paper_results"] and exported["money_profile"]
    assert exported["monitor"]["events"][0]["id"] == "e1"
    assert client.delete("/api/account").is_success
    with db_session() as db:
        for table, key in [("watchlist", "device_id"), ("portfolio_positions", "device_id"),
                           ("alerts", "device_id"), ("notifications", "device_id"),
                           ("paper_results", "owner"), ("money_profile", "owner"),
                           ("monitor_profiles", "owner"), ("monitor_events", "owner"),
                           ("sessions", "owner"), ("recovered", "owner")]:
            assert not db.execute(f"SELECT 1 FROM {table} WHERE {key} IN (?,?)",
                                  (owner_id, "legacydev1")).fetchone(), table
        assert not db.execute("SELECT 1 FROM owners WHERE id=?", (owner_id,)).fetchone()


def test_cross_owner_money_isolation_and_session_rules(client):
    enter(client, "first")
    assert client.post("/api/money/profile", json=dict(settled_cad=777)).is_success
    assert client.get("/api/money").json()["summary"]["settled_cad"] == 777
    # Mutations without CSRF, and with a foreign Origin, are refused.
    assert client.post("/api/money/profile", headers={"X-CSRF-Token": "wrong"},
                       json=dict(settled_cad=1)).status_code == 403
    assert client.delete("/api/account", headers={"X-CSRF-Token": "wrong"}).status_code == 403
    # A second installation: single logout leaves it signed in.
    from fastapi.testclient import TestClient
    from app.main import app
    with TestClient(app, base_url="https://testserver") as other:
        login = other.post("/api/session", headers={"X-StockScope": "1"}, json=dict(
            username="first", passphrase="temporary passphrase"))
        assert login.is_success
        assert client.delete("/api/session").is_success
        assert other.get("/api/money").json()["summary"]["settled_cad"] == 777
        other.headers["X-CSRF-Token"] = login.json()["csrf"]
        assert other.delete("/api/session?all_sessions=true").is_success
        assert other.get("/api/money").status_code == 401
    enter(client, "second")
    assert client.get("/api/money").json()["summary"]["settled_cad"] == 0
    assert not client.get("/api/account").json()["money_profile"]


def test_first_owner_bootstrap_closes_after_one_account(client):
    c = client
    status = c.get("/api/session")
    assert status.status_code == 401 and status.json()["bootstrap_available"] is True
    # Weak passphrase rules are unchanged for the bootstrap account.
    assert c.post("/api/session", headers={"X-StockScope": "1"}, json=dict(
        username="ani", passphrase="short")).status_code == 422
    created = c.post("/api/session", headers={"X-StockScope": "1"}, json=dict(
        username="ani", passphrase="temporary passphrase"))
    assert created.is_success
    assert all(x in created.headers["set-cookie"] for x in ["Secure", "HttpOnly", "SameSite=strict"])
    # Bootstrap is now permanently closed: no second account without invite.
    from fastapi.testclient import TestClient
    from app.main import app
    with TestClient(app, base_url="https://testserver") as other:
        assert other.get("/api/session").json()["bootstrap_available"] is False
        assert other.post("/api/session", headers={"X-StockScope": "1"}, json=dict(
            username="second", passphrase="temporary passphrase")).status_code == 401
        # Invite flow is unchanged after bootstrap.
        from app.owners import invite
        assert other.post("/api/session", headers={"X-StockScope": "1"}, json=dict(
            username="second", passphrase="temporary passphrase",
            invite=invite())).is_success


def test_concurrent_bootstrap_creates_exactly_one_owner(client):
    from concurrent.futures import ThreadPoolExecutor
    from fastapi.testclient import TestClient
    from app.main import app

    def attempt(name):
        with TestClient(app, base_url="https://testserver") as c:
            return c.post("/api/session", headers={"X-StockScope": "1"}, json=dict(
                username=name, passphrase="temporary passphrase")).status_code

    with ThreadPoolExecutor(max_workers=2) as pool:
        codes = sorted(pool.map(attempt, ["first", "second"]))
    assert codes == [200, 401]
    from app.db import db_session
    with db_session() as db:
        assert db.execute("SELECT COUNT(*) FROM owners").fetchone()[0] == 1
