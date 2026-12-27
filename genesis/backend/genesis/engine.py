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
