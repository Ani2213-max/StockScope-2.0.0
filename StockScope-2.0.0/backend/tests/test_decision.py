"""Decision Engine v2: decisive verdicts, WAIT rare, missing data degrades
confidence instead of blocking.  All fixtures synthetic; no network/broker.
"""
import pathlib
import shutil
import subprocess

import pytest

from app import coach, decision, service

WEB = pathlib.Path(__file__).resolve().parent.parent / "app" / "web"


def analysis(price=100.0, sma50=95.0, sma200=88.0, rsi=60.0, hist=0.4,
             rel_vol=1.3, rs=6.0, pe=20.0, quality="good", quote="full",
             earnings=True, support=93.0, resistance=112.0):
    fund = {"pe": pe, "sector": "Tech"}
    if quality == "good":
        fund.update(operating_margin=0.26, net_margin=0.19, fcf=5e9,
                    debt_equity=45, revenue_growth=0.13, earnings_growth=0.15, roe=0.28)
    elif quality == "mid":
        fund.update(operating_margin=0.11, fcf=5e8, debt_equity=95,
                    revenue_growth=0.03, roe=0.11)
    elif quality == "bad":
        fund.update(operating_margin=0.02, fcf=-3e8, debt_equity=280,
                    revenue_growth=-0.05, earnings_growth=-0.18, roe=0.02)
    if earnings:
        fund.update(earnings_verified=True, next_earnings="2027-06-01")
    q = {"price": price, "currency": "USD"}
    if quote == "full":
        q.update(bid=price - 0.02, ask=price + 0.02, data_status="realtime",
                 delay_seconds=0)
    bars = [{"date": f"2026-{(i // 28) + 1:02d}-{(i % 28) + 1:02d}",
             "close": price - (40 - i) * 0.1, "volume": 1_000_000,
             "sma50": sma50 - (40 - i) * 0.05, "sma200": sma200 - (40 - i) * 0.03}
            for i in range(41)]
    return {"symbol": "ACME", "market": "US", "currency": "USD", "price": price,
            "verdict": "Buy", "score": 75, "confidence": 85, "signal_valid": True,
            "quote": q, "fundamentals": fund, "chart": bars,
            "sources": {"stale": False},
            "indicators": {"close": price, "sma_50": sma50, "sma_200": sma200,
                           "rsi_14": rsi, "macd_hist": hist, "atr_14": 2.0,
                           "atr_pct": 2.0, "volume_ratio": rel_vol,
                           "relative_strength_3m": rs, "support_20": support,
                           "support_60": support - 3, "resistance_20": resistance,
                           "resistance_60": resistance + 6}}


def test_buy_now_strong_not_stretched():
    card = decision.decide(analysis())
    assert card["verdict"] == "BUY NOW" and card["score"] >= 68
    assert card["actionable"] is False  # paper research, never an order


def test_buy_the_dip_and_in_zone_upgrade():
    # Constructive but not >=68, price above the entry zone.
    a = analysis(sma50=97, sma200=93, rsi=52, hist=0.0, rel_vol=1.0, rs=-2.0, pe=30, quality="mid")
    card = decision.decide(a)
    assert 58 <= card["score"] < 68 and card["verdict"] == "BUY THE DIP"
    assert card["entry_zone"][1] < card["price"]
    zone_price = (card["entry_zone"][0] + card["entry_zone"][1]) / 2
    in_zone = decision.decide(analysis(price=zone_price, sma50=97, sma200=93,
                                       rsi=52, hist=0.0, rel_vol=1.0, rs=-2.0, pe=30,
                                       quality="mid", support=card["entry_zone"][0]))
    assert in_zone["verdict"] == "BUY NOW"


def test_hold_mid_not_stretched_no_edge():
    card = decision.decide(analysis(sma50=101, sma200=100, rsi=48, hist=-0.1,
                                    rel_vol=0.8, rs=-8.0, pe=36, quality="mid"))
    assert 45 <= card["score"] < 58
    assert card["verdict"] == "HOLD" and card["sublabel"] == "HOLD — no edge"


def test_wait_only_when_mid_and_stretched():
    # RSI 82 and price 3 ATR above the 50DMA, but only a mid-range score.
    card = decision.decide(analysis(price=106, sma50=100, sma200=104, rsi=82,
                                    hist=-0.1, rel_vol=0.8, rs=-4.0, pe=44,
                                    quality="mid", support=98, resistance=110))
    assert card["stretched"] and 45 <= card["score"] < 58
    assert card["verdict"] == "WAIT"


def test_dont_buy_and_sell_holder():
    weak = analysis(sma50=112, sma200=118, rsi=38, hist=-0.5, rel_vol=1.4,
                    rs=-14.0, pe=42, quality="bad", support=90, resistance=104)
    assert decision.decide(weak)["verdict"] == "DON'T BUY"
    assert decision.decide(weak, position={"quantity": 10, "avg_cost": 120})["verdict"] == "SELL"


def test_trim_holder_mid_with_profit_and_hold_holder_strong():
    mid = analysis(sma50=101, sma200=100, rsi=48, hist=-0.1, rel_vol=0.8,
                   rs=-8.0, pe=36, quality="mid")
    card = decision.decide(mid, position={"quantity": 10, "avg_cost": 80})
    assert card["verdict"] == "TRIM" and card["profit_pct"] == 25.0
    strong = decision.decide(analysis(), position={"quantity": 10, "avg_cost": 80})
    assert strong["verdict"] == "HOLD" and "add in zone" in strong["sublabel"]


def test_missing_bid_ask_delay_earnings_never_blocks_verdict():
    full = decision.decide(analysis())
    bare = decision.decide(analysis(quote="bare", earnings=False))
    assert bare["verdict"] in decision.VERDICTS
    assert bare["verdict"] == full["verdict"]
    assert bare["confidence"] < full["confidence"]
    joined = " ".join(bare["limitations"])
    assert "bid/ask" in joined and "delay" in joined and "Earnings" in joined


def test_missing_components_score_neutral_not_zero():
    a = analysis(quality="none", pe=None)
    card = decision.decide(a)
    by_name = {c["name"]: c for c in card["components"]}
    assert by_name["quality"]["points"] == 7.5 and by_name["quality"]["missing"]
    assert by_name["valuation"]["points"] == 5.0 and by_name["valuation"]["missing"]
    assert set(card["missing_components"]) >= {"quality", "valuation"}
    assert card["verdict"] in decision.VERDICTS


def test_composite_weights_documented_and_sum_to_score():
    card = decision.decide(analysis())
    assert {c["name"]: c["weight"] for c in card["components"]} == decision.WEIGHTS
    assert sum(decision.WEIGHTS.values()) == 100
    assert abs(sum(c["points"] for c in card["components"]) - card["score"]) < 0.2
    for c in card["components"]:
        assert c["notes"] and 0 <= c["points"] <= c["max_points"]


def test_research_card_levels_sell_rules_and_sizing():
    card = decision.decide(analysis(), cash=10000, risk_pct=1.0)
    assert card["entry_zone"][0] < card["entry_zone"][1]
    assert card["stop"] < card["entry_zone"][0]
    assert card["targets"] == sorted(card["targets"])
    assert all(t > card["price"] for t in card["targets"])
    rules = " ".join(card["sell_rules"]).lower()
    for needle in ("stop", "target", "trailing", "200dma", "time stop", "earnings"):
        assert needle in rules
    assert card["bull"] and card["bear"] and card["key_numbers"]["rsi_14"] == 60
    assert card["next_catalyst"] and card["what_changes_verdict"]
    size = card["position_size"]
    assert size["shares"] > 0 and size["max_loss_at_stop"] <= 100.01


def test_basket_distribution_wait_is_rare():
    verdicts = []
    for trend in (-14, -7, -2, 2, 6, 12):          # price vs 50DMA %
        for rsi in (35, 50, 62, 78):
            for quality in ("bad", "mid", "good"):
                a = analysis(sma50=100 - trend, sma200=100 - trend * 1.4,
                             rsi=rsi, hist=0.3 if trend > 0 else -0.3,
                             rs=trend * 0.8, quality=quality,
                             pe=18 if quality == "good" else 30)
                verdicts.append(decision.decide(a)["verdict"])
    wait_share = verdicts.count("WAIT") / len(verdicts)
    assert wait_share <= 0.60          # hard cap from the brief
    assert wait_share < 0.25           # aim: WAIT is the exception
    assert len(set(verdicts)) >= 4     # decisive spread, not one default


def test_service_and_coach_lead_with_headline_not_wait_for_dip():
    a = service._decision(analysis())
    assert a["decision"] == "BUY NOW" and a["headline_verdict"] == "BUY NOW"
    assert a["decision_engine"]["score"] == a["decision_score"]
    assert a["actionable"] is False
    row = service.summarize(analysis())
    assert row["decision"] == "BUY NOW" and row["decision_score"] >= 68
    answer = coach.deterministic_answer("Why wait?", a)["answer"]
    assert answer.startswith("Verdict: BUY NOW")
    assert "Wait on" not in answer and "Wait for dip" not in answer


def test_frontend_decision_card_and_today_lead_runtime():
    exe = shutil.which("node")
    if not exe:
        pytest.skip("node unavailable")
    out = subprocess.run([exe, "-e", """
import('./app/web/research.js').then(async m=>{
  const e=s=>String(s??''), cash=(x,c)=>x+' '+c;
  const card={verdict:'BUY THE DIP',sublabel:'BUY THE DIP',why:'Constructive.',
    score:62,confidence:70,currency:'USD',entry_zone:[94,95.5],stop:92.25,
    targets:[104,110],bull:['Trend up'],bear:['RSI warm'],
    sell_rules:['Stop below 92.25','Trailing 2xATR'],next_catalyst:'Earnings unverified',
    what_changes_verdict:['Score >=68'],limitations:['No bid/ask'],
    disclaimer:'Paper only',
    components:[{label:'Trend',points:18,max_points:25,pct:72,notes:['Above 50DMA']}]};
  const html=m.renderDecision(card,e,cash);
  for(const n of ['BUY THE DIP','Score 62/100','Trend','18/25','Entry zone','Sell rules','No bid/ask'])
    if(!html.includes(n))process.exit(2);
  const cc=await import('./app/web/command-center.js');
  const ctx={esc:e,cash:(x,c='CAD')=>'C$'+x,stamp:()=>'May 22',day:()=>'May 22',
    row:()=>'',go:()=>{},stock:()=>{},market:'US',api:async()=>({}),news:()=>'',
    pairs:()=>'',toast:()=>{}};
  const data={now:1778846400,visited:0,sessions:{US:{session:'open'}},risk:[],
    watch:[{symbol:'ACME',market:'US',headline_verdict:'BUY NOW',decision_score:74,
            decision_engine:{why:'Strong.',entry_zone:[94,95],stop:92}}],
    money:{configured:true,free_cad:100,reserved_cad:0,next_pay:null,due_pay:0,positions:[]},
    monitor:{status:{state:'Off',next_check:null,last_success:null,covered:0,requested:0}}};
  const root={innerHTML:'',querySelector:sel=>({})};
  cc.renderToday(root,ctx,data,{items:[],journal:[]});
  if(!root.innerHTML.includes('BUY NOW · 74/100'))process.exit(3);
  if(root.innerHTML.includes('Wait for a setup'))process.exit(4);
  console.log('ok');
})"""], cwd=WEB.parent.parent, capture_output=True, text=True, timeout=60)
    assert out.returncode == 0, out.stdout + out.stderr
