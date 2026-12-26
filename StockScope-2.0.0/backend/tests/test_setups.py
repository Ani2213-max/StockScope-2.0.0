"""Fictional instruments, clocks and amounts. No market network calls."""
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace

from fastapi import FastAPI, Header
from fastapi.testclient import TestClient
import pytest

from app import setups, money, swing, eligibility, service
from app.db import db_session, save_snapshot

START = eligibility.timestamp("2026-04-13T14:00:00Z")
LATER = eligibility.timestamp("2026-04-14T14:00:00Z")
LIMITS = dict(settled_cad=2000, trade_budget_cad=2000, risk_cad=30, monthly_limit_cad=30,
              open_risk_limit_cad=30, position_limit_cad=2000, sector_limit_cad=2000,
              exposure_limit_cad=2000, pause_pct=10, fee_cad=1)


def snapshot(symbol="CEDAR", now=START):
    clock = eligibility.session("CA",now)
    cal = eligibility.calendar("CA")
    dates = cal.sessions_window(clock["last_session"], -61)
    rows = [dict(date=str(day.date()),open=39.75,high=40.25,low=39.25,close=39.75,volume=1e6) for day in dates]
    rows[-17]["high"] = 43.5
    rows[-50]["high"] = 48
    price = 39.9
    bar = dict(rows[-1],close=price,avg_volume=1e6,volume=2e6)
    rows[-1] = bar
    quote = dict(as_of_utc=now, retrieved_at_utc=now, market_session="Open",currency="CAD",
                 price=price,bid=price,ask=price,data_status="realtime",delay_seconds=0)
    return dict(symbol=symbol, market="CA",listing_id=f"CA:{symbol}.TO",currency="CAD",
                generated_at_utc=now,
                quote=quote,price=price,score=88,confidence=65,verdict="Buy",signal_valid=True,
                sources={"stale":False}, fundamentals={"asset":"stocks","earnings_verified":True,
                "next_earnings":"2026-08-15"}, chart=rows,completed_bar=bar)


@pytest.fixture
def fixture(monkeypatch):
    clock = SimpleNamespace(now=START)
    monkeypatch.setattr(setups.time,"time",lambda:clock.now)
    money.init_money()
    setups.init_setups()
    with db_session() as db:
        db.execute("INSERT INTO money_profile VALUES(?,?,?,?)",("a","profile","p",money.Profile(**LIMITS).model_dump_json()))
    return clock


def test_cedar_north_math(fixture):
    summary = money.summary("a")
    plan = dict(symbol="NORTH",market="CA",currency="CAD",limit=40,target=42.80,stop=38.60,gap=37)
    result = swing.size(plan, dict(summary,free_cad=1000))
    assert result["units"] == 20 and result["required_cad"] == 801
    assert result["remaining_cad"] == 199 and result["loss_cad"] == 30
    assert result["gain_cad"] == 54 and result["gap_cad"] == 62
    assert result["price_for_100"] == 45.10 and result["goal_beyond_target"]
    assert swing.size(dict(plan,currency="USD"),summary)["units"] == 0
    assert swing.size(plan,dict(summary,paused=True))["units"] == 0
    assert swing.size(plan,dict(summary,remaining_monthly_risk_cad=1))["units"] == 0
    assert swing.size(plan,dict(summary,position_limit_cad=400))["units"] == 9
    assert swing.size(plan,dict(summary,increment=.25,fee_cad=2))["units"] == 18.5


def start(symbol="CEDAR",amount=0):
    data = setups.SetupInput(market="CA",symbol=symbol,reserve_cad=amount)
    return setups.save("a",data,snapshot(symbol))


def test_two_confirmations_are_serialized(fixture):
    start("CEDAR",1000)
    start("NORTH")
    assert money.summary("a")["free_cad"] == 1000
    fixture.now = LATER
    with ThreadPoolExecutor(2) as pool:
        results = list(pool.map(lambda s:setups.evaluate("a",s,"CA",snapshot(s,LATER))[0],["NORTH","CEDAR"]))
    assert sorted(r["state"] for r in results) == ["Confirmed","Touched"]
    assert sum(p["held_cad"] for p in results) <= 2000
    assert sum(p["size"]["loss_cad"] for p in results if p["state"]=="Confirmed") <= 30
    assert not setups.active("b")


def test_revision_restart_and_expiry(fixture):
    initial = start(amount=1000)
    with pytest.raises(Exception,match="Setup changed"):
        start()
    with pytest.raises(Exception,match="settled"):
        start("OTHER",1001)
    data = setups.SetupInput(market="CA",symbol="CEDAR",reserve_cad=900,revision=1,
                             sessions=5,path="breakout",rationale="Second path against prior resistance.")
    updated = setups.save("a",data,snapshot())
    assert updated["revision"] == 2 and updated["high"] == 43.5
    assert updated["expires_at"] < initial["expires_at"]
    setups.init_setups()
    assert setups.reserved("a") == 900
    fixture.now = updated["expires_at"]+1
    assert setups.evaluate("a","CEDAR","CA",{})[0]["state"] == "Expired"
    assert setups.overview("a")["items"] == [] and setups.reserved("a") == 0
    assert [e["state"] for e in setups.overview("a")["journal"]] == ["Expired","Watching","Revised","Watching"]


@pytest.mark.parametrize("case,expected",[("normal","Confirmed"),("weak","Touched"),("stale","Watching"),
                                          ("gap","Entry missed"),("cancel","Invalidated"),("event","Touched")])
def test_confirmation(fixture,case,expected):
    plan = start()
    fixture.now = LATER
    a = snapshot(now=LATER)
    if case == "weak":
        a["completed_bar"]["volume"] = 2e5
        a["quote"]["price"] = 39.6
    if case == "stale":
        a["quote"]["as_of_utc"] -= 600
    if case == "gap":
        a["quote"]["price"] = 42
    if case == "cancel":
        a["completed_bar"]["close"] = 38
    if case == "event":
        a["fundamentals"]["next_earnings"] = "2026-04-15"
    result = setups.evaluate("a","CEDAR","CA",a)[0]
    assert result["state"] == expected, result["reason"]
    assert result["high"] == plan["high"]
    if expected == "Confirmed":
        setups.evaluate("a","CEDAR","CA",a)
        assert len(setups.overview("a")["journal"]) == 2
        fixture.now += 301
        assert setups.overview("a")["items"][0]["state"] == "Watching"


def test_alternatives(fixture):
    start(amount=1000)
    fixture.now = LATER
    a = snapshot("NORTH",LATER)
    save_snapshot("NORTH","CA",service._compact(a))
    result = setups.alternatives("a","CA","CEDAR")
    assert result["items"],result["excluded"]
    assert result["items"][0]["size"]["required_cad"] <= 1000
    a["quote"].pop("ask")
    save_snapshot("NORTH","CA",service._compact(a))
    assert not setups.alternatives("a","CA","CEDAR")["items"]


def test_setup_api_ownership(fixture,monkeypatch):
    monkeypatch.setattr(service,"analyze_stock",lambda symbol,*args,**kwargs:snapshot(symbol))
    app = FastAPI()
    app.include_router(setups.router_for(lambda account=Header("a"):account))
    with TestClient(app) as client:
        data = {"market":"CA","symbol":"CEDAR","reserve_cad":500}
        plan = client.post("/setups",json=data).json()
        assert client.get("/setups/CA/CEDAR").json()["saved"]["id"] == plan["id"]
        assert client.get("/setups",headers={"account":"b"}).json()["items"] == []
        assert client.delete(f"/setups/{plan['id']}",headers={"account":"b"}).status_code == 404
        assert client.delete(f"/setups/{plan['id']}").status_code == 200
        assert money.summary("a")["free_cad"] == 2000
