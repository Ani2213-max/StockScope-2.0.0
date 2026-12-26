"""Examples reproduced on bd10414. All fixtures are synthetic."""
import pytest
from app import service, analysis, backtest


@pytest.mark.parametrize("ticker,market", [("X"+suffix,"CA") for suffix in (".V",".NE",".CN",".TO")] + [("X","US")])
def test_roundtrip(ticker, market):
    service.add_watchlist(ticker,market)
    row = service.get_watchlist()[0]
    assert service.normalize_symbol(row["symbol"],market) == ticker


def test_price_does_not_move_zone():
    base = {"support_20": 91, "resistance_20": 119}
    original, later = [analysis.compute_trade_plan(p,4,base,"Buy") for p in (100,115)]
    assert original["entry_range"] == later["entry_range"]
    assert not later["actionable"]


@pytest.mark.parametrize("status,kind",[("stale","verdict"),("last_close","price_above"),("unknown","verdict")])
def test_suppress_unusable_quote(status,kind):
    a = {"quote":{"price":100, "data_status":status}, "signal_valid":True,
         "symbol":"X","verdict":"Buy","score":75,"confidence":80}
    assert service.evaluate_alert({"kind":kind, "threshold":90, "verdict":"Buy"},a) is None


@pytest.mark.parametrize("gap",[True,False])
def test_session_one_and_gap_order(monkeypatch,history,gap):
    bars = history.iloc[:266].copy()
    for col in ["Open","High","Low","Close"]:
        bars[col] = 100.
    bars["ATR_14"] = 2.
    bars["GOLDEN_CROSS"] = bars["DEATH_CROSS"] = False
    if gap:
        bars.iloc[207,:4] = [107.,109.,94.,101.]
    monkeypatch.setattr(backtest, "calculate_indicators",lambda h: h)
    monkeypatch.setattr(backtest, "technical_score", lambda _: (85, []))
    trades = backtest.run_backtest(bars,10,cost_bps=0,slippage_bps=0)["trades"]
    if gap:
        assert trades[0]["exit"] == 107
    else:
        assert trades[0]["days_held"] == 10
    assert trades[-1]["truncated"]


def test_holidays_early_close_and_quote_clocks():
    from app.eligibility import session, timestamp, assess
    july = timestamp("2026-07-01T14:00:00Z")
    assert session("CA", july)["session"] == "closed"
    assert session("US", july)["session"] == "open"
    assert session("US", timestamp("2026-11-27T18:01:00Z"))["session"] == "closed"
    assert session("US", timestamp("2026-02-12T14:00:00Z"))["session"] == "closed"
    q = dict(price=100, market_session="Open", currency="USD", as_of_utc=july, retrieved_at_utc=july,
             data_status="realtime", delay_seconds=0)
    a = dict(quote=q, market="US", sources={"stale":False}, generated_at_utc=july,
             completed_bar=dict(date="2026-06-30", volume=1e6, close=99))
    assert assess(a,july)["eligible"]
    for bad in (dict(price=float("nan")),dict(as_of_utc=july-360),dict(retrieved_at_utc=july-360),
                dict(delay_seconds=900),dict(currency="CAD"),dict(feed_healthy=False)):
        assert not assess(dict(a,quote={**q,**bad}),july)["eligible"]
