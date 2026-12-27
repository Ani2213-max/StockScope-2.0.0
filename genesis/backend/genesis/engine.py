"""Decision engine implementing spec/genesis-spec.json. Parity: spec/parity-vectors.json (JS+Py)."""
from . import BANNER, VERSION
SERVICES=["GENESIS PRIME","QUANTUM","SENTINEL","NEXUS","PULSE","RADAR","VAULT","CHRONOS","ARGUS"]
def _num(x): return x if isinstance(x,(int,float)) and not isinstance(x,bool) else None
def sentinel(r=None):
    r=r or {}; codes=[]; reasons=[]
    def add(c,m): codes.append(c); reasons.append(m)
    if r.get("error"): add("DATA_ERROR",f"Data error: {r['error']}")
    if r.get("killSwitch"): add("KILL_SWITCH","Kill switch ON in CONTROL.")
    _cov,_lnk=_num(r.get("coverage")),_num(r.get("linkedScore"))
    if (_cov is not None and not 0<=_cov<=100) or (_lnk is not None and not 0<=_lnk<=100): add("INVALID_RANGE","Coverage/linked evidence must be 0-100.")
    if r.get("stale"): add("STALE","Stale/snapshot data — refresh required.")
    bars=_num(r.get("bars"))
    if bars is None or bars<60: add("BARS",f"Bars {'unknown' if bars is None else bars} (<60 gate).")
    cov=_num(r.get("coverage"))
    if cov is None or cov<50: add("COVERAGE",f"Coverage {'unknown' if cov is None else str(round(cov))+'%'} (<50% gate).")
    max_dd=_num(r.get("maxDrawdownPct")); max_dd=15 if max_dd is None else max_dd
    dd=_num(r.get("drawdownPct"))
    if dd is not None and dd>=max_dd: add("DRAWDOWN",f"Paper drawdown limit reached ({dd}% >= {max_dd}%).")
    max_pos=_num(r.get("maxPositionPct")); max_pos=25 if max_pos is None else max_pos
    pos=_num(r.get("proposedPositionPct"))
    if pos is not None and pos>max_pos: add("POSITION_CAP",f"Proposed position {pos}% exceeds cap {max_pos}%.")
    return {"veto":bool(codes),"codes":codes,"reasons":reasons}
def decide(r=None):
    r=r or {}; sen=sentinel(r)
    if sen["veto"]:
        return {"verdict":"NO QUALIFYING OPPORTUNITY","vetoed":True,"vetoCodes":sen["codes"],
                "reasons":sen["reasons"],"note":"SENTINEL veto. Doing nothing is a valid, often correct, answer.",
                "version":VERSION,"banner":BANNER}
    s,c,l=_num(r.get("score")),_num(r.get("coverage")),_num(r.get("linkedScore")); miss=[]
    if c is None or c<70: miss.append(f"coverage {'missing' if c is None else str(round(c))+'%'} < 70%")
    if l is None or l<60: miss.append(f"linked {'missing (abstain is not support)' if l is None else round(l)} < 60")
    if miss:
        return {"verdict":"NO QUALIFYING OPPORTUNITY","vetoed":False,"vetoCodes":[],
                "reasons":["Below candidate bar: "+"; ".join(miss)+"."],
                "note":"No candidate cleared the bar. Paper-watch only.","version":VERSION,"banner":BANNER}
    return {"verdict":"PAPER CANDIDATE — UNTESTED","vetoed":False,"vetoCodes":[],
            "reasons":["Cleared SENTINEL + candidate bar. Still unproven: paper-trade and ledger it, do not fund it."],
            "note":BANNER,"version":VERSION,"banner":BANNER}
def scan(rows):
    out=[]
    for r in rows or []:
        d=decide(r)
        out.append({"symbol":str(r.get("symbol","?")).upper(),"score":_num(r.get("score")),"coverage":_num(r.get("coverage")),"linkedScore":_num(r.get("linkedScore")),
                    "verdict":d["verdict"],"vetoed":d["vetoed"],"reasons":d["reasons"]})
    out.sort(key=lambda x:(-(x["coverage"] if x["coverage"] is not None else -1),-(x["linkedScore"] if x["linkedScore"] is not None else -1),x["symbol"]))
    q=[x["symbol"] for x in out if x["verdict"]=="PAPER CANDIDATE — UNTESTED"]
    return {"ranked":out,"qualifying":q,
            "alternatives":[] if q else ["CASH — hold, record the cash decision",
             "PASSIVE INDEX REFERENCE — the benchmark that won validation",
             "WATCH — re-scan after fresh data, do not lower the bar"]}
def vault(cash_cad=750,monthly_cad=100,months=12):
    def fv(rate):
        m=(1+rate)**(1/12)-1; v=float(cash_cad)
        for _ in range(months): v=v*(1+m)+monthly_cad
        return round(v,2)
    return {"cashCAD":cash_cad,"monthlyCAD":monthly_cad,"months":months,
            "contributedCAD":cash_cad+monthly_cad*months,
            "scenarios":[{"name":"Cash (0%)","valueCAD":fv(0)},
                         {"name":"Illustrative 5%/yr","valueCAD":fv(0.05)},
                         {"name":"Illustrative 10%/yr (optimistic)","valueCAD":fv(0.10)},
                         {"name":"-20% drawdown year","valueCAD":fv(-0.20)}],
            "note":"Illustrative arithmetic, not a forecast."}
def paper_trade(cash_cad,price,shares,currency="CAD",fee_cad=0.0,fx=1.36,fx_spread_pct=0.0,side="BUY"):
    shares=int(shares)  # floor for positive; whole shares only
    if price<=0 or shares<=0 or fee_cad<0 or fx_spread_pct<0: return {"ok":False,"reason":"Enter a valid price, whole shares, and non-negative fee/spread."}
    price_cad=price*fx*(1+(fx_spread_pct if side=="BUY" else -fx_spread_pct)/100) if currency=="USD" else price
    gross=shares*price_cad; total=round(gross+fee_cad if side=="BUY" else gross-fee_cad,2)
    if side=="BUY" and total>cash_cad:
        return {"ok":False,"reason":f"Paper cost ${total:.2f} CAD exceeds paper cash ${cash_cad:.2f}."}
    return {"ok":True,"side":side,"shares":shares,"priceCAD":round(price_cad,4),"totalCAD":total,
            "cashAfterCAD":round(cash_cad-total if side=="BUY" else cash_cad+total,2),
            "version":VERSION,"note":"Paper only. Fee + FX spread assumption included; real costs differ."}

# --- GENESIS live completion mirrors (parity vectors executed JS+Py) ---
import math, re
from datetime import datetime, timezone
COVERAGE_KEYS=[("news","Company news"),("social","Social sentiment (StockTwits)"),
 ("insider","Insider / institutional (SEC Form 4, 13D/G; 13F delayed)"),
 ("events","Filings & events (8-K, dilution)"),("fundamentals","Fundamentals (XBRL)")]
RELAYS=["https://corsproxy.site/?","https://corsproxy.net/?","https://corsproxy.link/?"]
def _round2(x): return math.floor(x*100+0.5)/100 if x>=0 else -math.floor(-x*100+0.5)/100
def _elapsed_days():
    start=datetime(2026,12,27,8,15,3,tzinfo=timezone.utc)
    return max(0,round((datetime.now(timezone.utc)-start).total_seconds()/86400,2))
def votes(r=None):
    r=r or {}; s,c,l=_num(r.get("score")),_num(r.get("coverage")),_num(r.get("linkedScore"))
    sen=sentinel(r); d=decide(r)
    def v(n,st,why,ml,mv): return {"name":n,"stance":st,"why":why,"status":"UNTESTED","metricLabel":ml,"metricValue":mv}
    missing=[k for k in ("bars","coverage","linkedScore") if _num(r.get(k)) is None]
    cand=d["verdict"]=="PAPER CANDIDATE — UNTESTED"
    return [
     v("GENESIS PRIME","CANDIDATE" if cand else "NO QUALIFYING OPPORTUNITY","Coordinator; SENTINEL veto is final.","verdict",d["verdict"]),
     v("QUANTUM","ABSTAIN","Composite score has IC~0 — displayed for record only, never a gate or rank.","legacy score (record only)","unavailable" if s is None else s),
     v("SENTINEL","VETO" if sen["veto"] else "PASS"," ".join(sen["reasons"]) or "No veto trigger.","veto codes",",".join(sen["codes"]) if sen["codes"] else "0 vetoes"),
     v("NEXUS","OPPOSE" if c is None or c<50 else "SUPPORT" if c>=70 else "ABSTAIN","Coverage unknown." if c is None else f"Coverage {round(c)}%.","coverage %","unavailable" if c is None else round(c)),
     v("PULSE","ABSTAIN" if l is None else "SUPPORT" if l>=60 else "OPPOSE" if l<40 else "ABSTAIN","No linked evidence — abstains." if l is None else f"Linked score {round(l)}; context only, never a trigger.","linked score","unavailable" if l is None else round(l)),
     v("RADAR","CANDIDATE" if cand else "ABSTAIN","Ranks by evidence coverage/linked evidence, never by failed score.","candidate bar","coverage>=70 & linked>=60: "+("met" if c is not None and c>=70 and l is not None and l>=60 else "not met")),
     v("VAULT","ABSTAIN","Sizing from VAULT profile (phone-only).","position cap %",25 if _num(r.get("maxPositionPct")) is None else r["maxPositionPct"]),
     v("CHRONOS","ABSTAIN","Records decisions; does not predict.","paper elapsed days",_elapsed_days()),
     v("ARGUS","OPPOSE" if r.get("stale") or c is None or c<50 else "SUPPORT","Stale evidence." if r.get("stale") else "Evidence labels present.","missing fields",",".join(missing) if missing else "none")]
def candidate_from_live(result=None,linked=None,vault_in=None):
    result=result or {}; vault_in=vault_in or {}
    return {"symbol":str(result.get("symbol","?")).upper(),"score":_num(result.get("score")),
     "bars":_num(result.get("bars")),"stale":bool(result.get("stale")),
     "error":str(result["error"]) if result.get("error") else None,"price":_num(result.get("price")),
     "coverage":_num(linked.get("coverage")) if linked else None,
     "linkedScore":_num(linked.get("composite")) if linked else None,
     "maxDrawdownPct":15 if _num(vault_in.get("maxDrawdownPct")) is None else vault_in["maxDrawdownPct"],
     "maxPositionPct":25 if _num(vault_in.get("maxPositionPct")) is None else vault_in["maxPositionPct"],
     "proposedPositionPct":_num(result.get("proposedPositionPct"))}
def coverage_display(linked=None,symbol=""):
    linked=linked or {}; comps=linked.get("components") or []; rows=[]
    for key,label in COVERAGE_KEYS:
        comp=next((x for x in comps if x.get("key")==key),None)
        score=_num(comp.get("score")) if comp else None
        rows.append({"key":key,"label":label,"state":"UNAVAILABLE" if score is None else "AVAILABLE",
         "score":score,"evidenceCount":len(comp.get("evidence") or []) if comp else 0,
         "status":str(comp["status"]) if comp and comp.get("status") else "No evidence returned — unavailable, not negative."})
    avail=sum(1 for r in rows if r["state"]=="AVAILABLE"); cov=_num(linked.get("coverage"))
    canadian=bool(re.search(r"\.(TO|NE|V|CN)$",str(symbol or ""),re.I))
    return {"coverage":round(avail/len(rows)*100) if cov is None else round(cov),
     "availableCount":avail,"total":len(rows),"rows":rows,
     "institutionalNote":("Canadian listing: SEDAR+/SEDI have no free API here — institutional/insider coverage is UNAVAILABLE unless a source above answered; never faked."
      if canadian else "US listing: SEC Form 4/13D-G are filed evidence; 13F institutional holdings are quarterly and DELAYED — context only, positions may have changed.")}
def vault_complete(inp=None):
    inp=inp or {}; base=vault(inp.get("cashCAD",750) if inp.get("cashCAD") is not None else 750,
        inp.get("monthlyCAD",100) if inp.get("monthlyCAD") is not None else 100,
        inp.get("months",12) if inp.get("months") is not None else 12)
    # JS gVault: explicit 0 stays 0; defaults only when missing/non-numeric handled by caller vectors
    cash=base["cashCAD"]; expenses=max(0,inp.get("expensesCAD") or 0); income=max(0,inp.get("incomeCAD") or 0)
    debt=max(0,inp.get("debtCAD") or 0); holdings=max(0,inp.get("holdingsCAD") or 0); goal=max(0,inp.get("goalCAD") or 0)
    return {"cashCAD":cash,"monthlyCAD":base["monthlyCAD"],"months":base["months"],
     "contributedCAD":base["contributedCAD"],"scenarios":base["scenarios"],
     "netWorthCAD":_round2(cash+holdings-debt),
     "emergencyMonths":_round2(cash/expenses) if expenses>0 else None,
     "debtToAnnualIncomePct":math.floor(debt/(income*12)*1000+0.5)/10 if income>0 else None,
     "requiredReturnPct":(math.floor((goal/base["contributedCAD"]-1)*1000+0.5)/10 if goal>0 and base["contributedCAD"]>0 else None),
     "monthlyNeededCAD":_round2(max(0,(goal-cash)/base["months"])) if goal>0 and base["months"]>0 else None,
     "capitalFor500MonthlyAt7PctCAD":round(500*12/0.07),
     "capitalFor1000MonthlyAt7PctCAD":round(1000*12/0.07),
     "note":"Phone-only profile. $500-$1,000/month income needs roughly $85,714/$171,429 CAD at a 7% average return — no GENESIS engine is proven to pay it. Illustrative arithmetic, not a forecast."}
def relay_decision(state=None,now_ms=0):
    state=state or {}; now=now_ms or 0
    cooldown=state.get("cooldownUntil") or 0; cached=state.get("cachedAt") or 0; ttl=state.get("cacheTtlMs") or 600000
    age=now-cached if cached else None
    if age is not None and 0<=age<ttl: return {"action":"USE_CACHE","waitMs":0,"cacheAgeMs":age}
    if now<cooldown: return {"action":"COOLDOWN","waitMs":cooldown-now,"cacheAgeMs":age}
    return {"action":"FETCH","waitMs":0,"cacheAgeMs":age}
def parse_yahoo_chart(payload):
    try:
        r=payload["chart"]["result"][0]
        closes=[x for x in r["indicators"]["quote"][0]["close"] if _num(x) is not None]
        if not closes: return {"error":"Yahoo chart returned no closes — unavailable, not neutral."}
        meta=r.get("meta") or {}
        return {"bars":len(closes),"lastClose":closes[-1],"firstClose":closes[0],
         "changePct":_round2((closes[-1]/closes[0]-1)*100),
         "currency":meta.get("currency"),"exchange":meta.get("exchangeName")}
    except Exception:
        return {"error":"Yahoo chart parse failed — unavailable, not neutral."}
