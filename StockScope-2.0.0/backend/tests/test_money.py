from datetime import date, timedelta

import pytest
from fastapi import FastAPI, Header
from fastapi.testclient import TestClient

from app import money


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setattr(money, "today", lambda: date(2026, 1, 31))
    app = FastAPI()
    money.init_money()
    app.include_router(money.router_for(lambda account=Header("alpha"): account))
    return TestClient(app)


def post(client, route, **body):
    response = client.post("/money/" + route, json=body)
    assert response.status_code == 200, response.text
    return response.json()


def event(client, key, kind, **body):
    return post(client, "event", id=key, kind=kind, **body)


def test_payday_confirmation_shortfall_and_transfer(client):
    post(client, "profile", pay_cap=150, emergency_cad=150)
    post(client, "bill", id="rent", name="Rent", amount=650, next="2026-02-04")
    data = post(client, "job", id="work", name="Work", amount=1000, next="2026-01-31", frequency="monthly")
    assert [row["date"] for row in data["calendar"] if row["type"] == "pay"] == [
        "2026-01-31", "2026-02-28", "2026-03-31", "2026-04-30"]
    assert data["summary"]["suggestion_cad"] == 0
    pay = dict(ref="work:2026-01-31", amount=1000)
    paid = event(client, "payroll", "pay", **pay)
    assert paid["summary"]["suggestion_cad"] == 150
    assert paid["summary"]["surplus_cad"] == 200
    pending = event(client, "transfer", "transfer", amount=150, ref=pay["ref"])
    assert pending["summary"]["free_cad"] == 0
    assert event(client, "transfer", "transfer", amount=150, ref=pay["ref"]) == pending
    assert client.post("/money/event", json=dict(id="repeat", kind="transfer", amount=150, ref=pay["ref"])).status_code == 409
    assert event(client, "clear", "settle", ref="transfer")["summary"]["free_cad"] == 150
    assert client.post("/money/event", json=dict(id="duplicate", kind="settle", ref="transfer")).status_code == 409
    correction = event(client, "adjust", "pay", ref=pay["ref"], amount=900)
    assert correction["summary"]["suggestion_cad"] == 0
    assert correction["summary"]["surplus_cad"] == -50
    assert money.summary("other")["bank_cad"] == 0


def test_multiple_jobs_tips_missed_pay_and_gross(client):
    post(client, "profile", surplus_pct=25)
    for key in ["one", "two", "three"]:
        post(client, "job", id=key, name=key, amount=200, next="2026-01-31", gross=True, deduction_pct=20)
    data = event(client, "missed", "pay", ref="three:2026-01-31", amount=0)
    assert data["summary"]["due_pay"] == 2
    assert data["calendar"][0]["expected"] == 160
    event(client, "pay1", "pay", ref="one:2026-01-31", amount=190, tips=10)
    data = event(client, "pay2", "pay", ref="two:2026-01-31", amount=180, tips=20)
    assert data["summary"]["surplus_cad"] == 400
    assert data["summary"]["suggestion_cad"] == 100
    assert sum(row["suggestion"] for row in data["calendar"] if row["type"] == "pay") == 100
    event(client, "paid", "transfer", amount=80, ref="one:2026-01-31")
    assert money.summary("alpha")["suggestion_cad"] == 20


CA = dict(symbol="RY.TO", market="CA", currency="CAD", account="TFSA")


def test_fifo_pending_sales_fees_and_restart(client):
    post(client, "profile", settled_cad=1000)
    event(client, "buy1", "buy", quantity=2, price=100, fee=1, **CA)
    event(client, "buy2", "buy", quantity=2, price=120, fee=1, **CA)
    sold = event(client, "sale", "sell", quantity=3, price=125, fee=1, **CA)
    assert sold["performance"]["CAD"]["realized"] == 52.5
    assert sold["summary"]["free_cad"] == 558
    assert sold["positions"][0]["quantity"] == 1
    money.init_money()
    assert event(client, "settled", "settle", ref="sale")["summary"]["free_cad"] == 932
    split = event(client, "split", "split", quantity=2, **CA)
    assert split["positions"][0]["avg_cost"] == 60.25
    assert split["positions"][0]["quantity"] == 2
    assert client.post("/money/event", json=dict(id="short", kind="sell", quantity=3, price=110, **CA)).status_code == 409


def test_missing_fx_goals_and_currency(client):
    data = post(client, "profile", settled_usd=100, settled_cad=5000, goals=["gains"], start_cad=5000)
    assert data["summary"]["free_cad"] == 5000
    assert data["summary"]["capital_cad"] is None
    assert data["goals"][0]["portfolio_pct"] == [10, 20]
    assert data["goals"][0]["trade_pct"] is None
    assert post(client, "profile", fx="1.36")["summary"]["capital_cad"] == 5136
    fx = event(client, "fx", "fx", currency="USD", amount=100, received=135)
    assert fx["summary"]["free_cad"] == 5135
    assert fx["summary"]["settled_usd"] == 0


def test_csv_duplicates_validation_and_scope(client):
    line = "symbol,market,currency,account,quantity,price\nSHOP.NE,CA,CAD,TFSA,2,50\n"
    assert post(client, "csv", text=line)["rows"][0]["symbol"] == "SHOP.NE"
    assert not money.summary("alpha")["positions"]
    assert client.post("/money/csv", json={"text": line.replace(",2,", ",-2,")}).status_code == 422
    imported = post(client, "csv", text=line, commit=True)
    assert imported["positions"][0]["symbol"] == "SHOP.NE"
    assert post(client, "csv", text=line)["duplicates"] == [2]
    assert client.post("/money/csv", json={"text": line, "commit": True}).status_code == 409
    assert not client.get("/money", headers={"account": "beta"}).json()["positions"]


def test_fx_expiry_loss_month_and_distributions(client, monkeypatch):
    post(client, "profile", settled_cad=5000, settled_usd=100, fx=1.35, goals=["gains","distributions"],
         monthly_limit_cad=30, open_risk_limit_cad=100, risk_cad=25, pause_pct=5, start_cad=5000, start_trade_cad=1000)
    event(client, "buy", "buy", date_paid="2026-01-31", quantity=5, price=100, **CA)
    event(client, "income", "dividend", date_paid="2026-01-31", amount=12, currency="USD", fee=2)
    loss = event(client, "loss", "sell", date_paid="2026-01-31", quantity=5, price=94, **CA)
    assert loss["goals"][0]["actual"] == -30
    assert loss["goals"][0]["gap"] == [530,1030]
    assert loss["goals"][0]["trade_pct"] == [50,100]
    assert loss["goals"][1]["actual"] == 13.5
    assert loss["summary"]["remaining_monthly_risk_cad"] == 0
    assert loss["summary"]["paused"]
    monkeypatch.setattr(money, "today", lambda: date(2026, 2, 1))
    updated = client.get("/money").json()
    assert updated["summary"]["fx"] is None
    assert updated["goals"][0]["portfolio_pct"] is None
    assert updated["goals"][0]["actual"] == 0


def test_manual_settlement_and_opening_correction(client):
    post(client, "profile", pending_cad=100, unsettled_cad=200, committed_cad=10)
    assert event(client, "deposit", "settle", ref="opening_deposit")["summary"]["free_cad"] == 90
    event(client, "sale", "settle", ref="opening_sale")
    assert event(client, "sale", "settle", ref="opening_sale")["summary"]["free_cad"] == 290
    assert client.post("/money/profile", json={"unsettled_cad":250}).status_code == 409
    event(client, "opening", "opening", quantity=10, price=10, **CA)
    corrected = event(client,"replace","correct",ref="opening",quantity=9,price=9,**CA)
    assert len(corrected["positions"]) == 1
    assert corrected["positions"][0]["avg_cost"] == 9
    assert corrected["summary"]["free_cad"] == 290
    assert not event(client,"remove","correct",ref="replace",quantity=0,**CA)["positions"]


def test_no_double_spending_concurrent_fills(client):
    from concurrent.futures import ThreadPoolExecutor
    post(client, "profile", settled_cad=200, reserved_cad=100)

    def buy(order):
        return client.post("/money/event", json=dict(id=order, kind="buy", quantity=10, price=9, **CA)).status_code

    with ThreadPoolExecutor(2) as pool:
        assert sorted(pool.map(buy, ("order1", "order2"))) == [200,409]
    assert money.summary("alpha")["free_cad"] == 10


def test_linked_fill_releases_only_matching_hold_atomically(client):
    import json
    import time
    from app import setups
    from app.db import db_session
    setups.init_setups()
    post(client, "profile", settled_cad=2000, dip_budget_cad=1200)
    plan = dict(id=10, listing_id="CA:RY.TO", market="CA", symbol="RY", state="Watching",
                held_cad=1000, reserve_cad=1000, expires_at=time.time()+3600)
    with db_session() as db:
        db.execute("INSERT INTO setups VALUES(10,'alpha','CA:RY.TO',1,'Watching',1,?,100000,?)",
                   (plan["expires_at"],json.dumps(plan)))
    assert money.summary("alpha")["free_cad"] == 800
    attempt = dict(id="order", kind="buy", setup_id=10, quantity=10, price=190, **CA)
    assert client.post("/money/event", json=attempt).status_code == 409
    assert setups.reserved("alpha") == 1000
    assert client.post("/money/event", json=attempt | {"price":95,"symbol":"OTHER.TO"}).status_code == 409
    fill = post(client,"event",**(attempt | {"price":95}))
    assert fill["summary"]["settled_cad"] == 1050
    assert setups.reserved("alpha") == 0
    assert not setups.active("alpha")


def test_missing_and_compatible_market_marks(client, monkeypatch):
    from app import eligibility
    from app.db import save_snapshot
    initial = event(client, "holding", "opening", quantity=2, price=10, **CA)
    assert initial["performance"]["CAD"]["unrealized"] is None
    assert initial["summary"]["capital_cad"] is None
    monkeypatch.setattr(eligibility,"assess",lambda snap:dict(eligible=False,session="closed",last_session="2026-01-30"))
    snap = dict(currency="CAD", listing_id="CA:RY.TO", completed_bar=dict(date="2026-01-30",close=12),
                sources=dict(stale=False), score=50, verdict="Hold", confidence=50)
    save_snapshot("RY","CA",snap)
    marked = client.get("/money").json()
    assert marked["performance"]["CAD"]["unrealized"] == 4
    assert marked["summary"]["capital_cad"] == 24
    save_snapshot("RY","CA",snap | {"listing_id":"CA:RY.NE"})
    assert money.summary("alpha")["capital_cad"] is None


NORTH = dict(symbol="NORTH.TO", market="CA", currency="CAD", account="Brokerage")


def test_cedar_north_fixture_exact(client):
    # C$2,000 settled, C$1,000 reserved for Cedar; North 20 @ C$40 + C$1 fee.
    post(client, "profile", settled_cad=2000, reserved_cad=1000)
    assert money.summary("alpha")["free_cad"] == 1000
    bought = event(client, "north", "buy", quantity=20, price=40, fee=1, **NORTH)
    assert bought["summary"]["settled_cad"] == 1199
    assert bought["summary"]["free_cad"] == 199
    assert bought["summary"]["reserved_cad"] == 1000
    assert bought["positions"][0]["avg_cost"] == 40.05
    # Exits, each in its own ledger: target / stop / gap / C$100-net price.
    for owner, price, gain in [("target", "42.80", 54), ("stop", "38.60", -30),
                               ("gap", "37", -62), ("hundred", "45.10", 100)]:
        headers = {"account": owner}
        client.post("/money/profile", json=dict(settled_cad=2000, reserved_cad=1000), headers=headers)
        client.post("/money/event", json=dict(id="buy", kind="buy", quantity=20, price=40, fee=1, **NORTH), headers=headers)
        sold = client.post("/money/event", json=dict(
            id="exit", kind="sell", quantity=20, price=price, fee=1, **NORTH), headers=headers).json()
        assert sold["performance"]["CAD"]["realized"] == gain, owner
        # Proceeds are unsettled: free cash does not move until settlement.
        assert sold["summary"]["free_cad"] == 199
        settled = client.post("/money/event", json=dict(id="clear", kind="settle", ref="exit"), headers=headers).json()
        assert settled["summary"]["free_cad"] == 199 + 20 * float(price) - 1


def test_missed_pay_zero_and_budget_changes(client):
    post(client, "profile", pay_cap=150, emergency_cad=150)
    post(client, "bill", id="rent", name="Rent", amount=650, next="2026-02-04")
    post(client, "job", id="work", name="Work", amount=1000, next="2026-01-31", frequency="monthly")
    missed = event(client, "missed", "pay", ref="work:2026-01-31", amount=0)
    assert missed["summary"]["bank_cad"] == 0
    assert missed["summary"]["suggestion_cad"] == 0
    assert missed["summary"]["settled_cad"] == 0
    paid = event(client, "late", "pay", ref="work:2026-01-31", amount=1000)
    assert paid["summary"]["surplus_cad"] == 200
    assert paid["summary"]["suggestion_cad"] == 150
    # Raising the cap cannot exceed the C$200 safe surplus.
    assert post(client, "profile", pay_cap=500)["summary"]["suggestion_cad"] == 200
    event(client, "part", "transfer", amount=120, ref="work:2026-01-31")
    # Lowering the cap below what already moved proposes nothing further.
    lowered = post(client, "profile", pay_cap=100)
    assert lowered["summary"]["suggestion_cad"] == 0
    assert client.post("/money/event", json=dict(
        id="more", kind="transfer", amount=1, ref="work:2026-01-31")).status_code == 409
    # Brokerage cash changes only on settlement, not on transfer.
    assert money.summary("alpha")["settled_cad"] == 0
    assert event(client, "clear", "settle", ref="part")["summary"]["settled_cad"] == 120


def test_simultaneous_transfer_confirmations(client):
    from concurrent.futures import ThreadPoolExecutor
    post(client, "profile", pay_cap=150, emergency_cad=150)
    post(client, "bill", id="rent", name="Rent", amount=650, next="2026-02-04")
    post(client, "job", id="work", name="Work", amount=1000, next="2026-01-31", frequency="monthly")
    event(client, "payroll", "pay", ref="work:2026-01-31", amount=1000)

    def transfer(key):
        return client.post("/money/event", json=dict(
            id=key, kind="transfer", amount=150, ref="work:2026-01-31")).status_code

    with ThreadPoolExecutor(2) as pool:  # same id: idempotent, one pending
        assert sorted(pool.map(transfer, ("same", "same"))) == [200, 200]
    assert len(client.get("/money").json()["pending"]) == 1
    with ThreadPoolExecutor(2) as pool:  # new ids: cap already consumed
        assert sorted(pool.map(transfer, ("dup1", "dup2"))) == [409, 409]


def test_correct_after_sell_and_ignored_fields_rejected(client):
    post(client, "profile", settled_cad=1000)
    event(client, "opening", "opening", quantity=10, price=10, **CA)
    event(client, "sale", "sell", quantity=5, price=12, **CA)
    assert client.post("/money/event", json=dict(
        id="corr", kind="correct", ref="opening", quantity=10, price=10, **CA)).status_code == 409
    assert client.get("/money").json()["positions"][0]["quantity"] == 5
    # Fields replay would ignore or double-count are refused, not stored.
    for body in [dict(id="f1", kind="dividend", amount=5, fee=9),
                 dict(id="f2", kind="deposit", amount=5, fee=9),
                 dict(id="f3", kind="fee", amount=5, fee=5),
                 dict(id="f4", kind="buy", quantity=1, price=10, amount=10, **CA),
                 dict(id="f5", kind="split", quantity=2, fee=1, **CA)]:
        assert client.post("/money/event", json=body).status_code in (409, 422), body


def test_partial_fills_and_missing_fx_pause(client):
    post(client, "profile", settled_cad=500, settled_usd=1000, risk_cad=25, pause_pct=5)
    event(client, "fill1", "buy", quantity=2, price=100, fee=1, **CA)
    assert client.post("/money/event", json=dict(
        id="fill2", kind="buy", quantity=3, price=100, fee=1, **CA)).status_code == 409
    event(client, "fill2", "buy", quantity=2, price=100, fee=1, **CA)
    assert money.summary("alpha")["free_cad"] == 98
    us = dict(symbol="AAPL", market="US", currency="USD", account="Brokerage")
    bought = event(client, "usbuy", "buy", quantity=1, price=100, **us)
    # No FX rate: USD cash stays separate, capital unknown, sizing paused.
    assert bought["summary"]["settled_usd"] == 900
    assert bought["summary"]["capital_cad"] is None
    assert bought["summary"]["paused"]
