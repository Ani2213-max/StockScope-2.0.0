"""Automated paper lab: 5 separate frozen portfolios, explicit cash decisions,
prospective start only (no backfilled/elapsed history claimed). Paper only, no broker."""
from datetime import datetime, timezone
from . import FROZEN, PAPER_START_UTC, VERSION
from .engine import decide, paper_trade
from . import ledger as ledger_mod
STARTING_CASH_CAD=1000.0
def _parse(ts): return datetime.fromisoformat(ts.replace("Z","+00:00"))
class PaperLab:
    def __init__(self,start_utc=PAPER_START_UTC):
        self.start_utc=start_utc
        self.portfolios={name:{"name":name,"frozenVersion":ver,"cashCAD":STARTING_CASH_CAD,
                               "positions":{},"startUTC":start_utc}
                         for name,ver in FROZEN.items()}
        self.ledger=[]
    def elapsed_days(self,now=None):
        now=now or datetime.now(timezone.utc)
        return max(0.0,round((now-_parse(self.start_utc)).total_seconds()/86400,2))
    def _rule(self,name,row):
        """Frozen per-portfolio rule. Returns (trade_bool, verdict, reasons)."""
        if name=="passive":
            return False,"NO QUALIFYING OPPORTUNITY",["Passive reference holds index/cash; no stock picks."]
        if name=="original":
            # Failed engine kept for comparison only: its raw >=65 signal, labelled failed.
            s=row.get("score")
            if isinstance(s,(int,float)) and s>=65 and not row.get("error") and not row.get("stale"):
                return True,"ORIGINAL SIGNAL (FAILED VALIDATION)",["Original v2 >=65. Kept to measure failure prospectively."]
            return False,"NO QUALIFYING OPPORTUNITY",["Original v2 below 65 or unusable data."]
        if name=="phoenix":
            d=decide(row)  # phoenix-rc1 bar approximated by genesis bar; frozen label retained
            return d["verdict"]=="PAPER CANDIDATE — UNTESTED",d["verdict"],d["reasons"]
        if name=="risk-matched":
            d=decide({**row,"maxPositionPct":10})
            return d["verdict"]=="PAPER CANDIDATE — UNTESTED",d["verdict"],d["reasons"]
        d=decide(row)  # genesis
        return d["verdict"]=="PAPER CANDIDATE — UNTESTED",d["verdict"],d["reasons"]
    def run(self,rows,ts):
        """One automated run over candidate rows. Every portfolio records a decision:
        PAPER_BUY or explicit NO_TRADE_CASH. Returns decision records."""
        records=[]
        for name,pf in self.portfolios.items():
            traded=False
            for row in rows or []:
                want,verdict,reasons=self._rule(name,row)
                if not want: continue
                cap=0.10 if name=="risk-matched" else 0.25
                price=row.get("priceCAD")
                if not isinstance(price,(int,float)) or price<=0: continue
                shares=int((pf["cashCAD"]*cap)//price)
                if shares<=0: continue
                t=paper_trade(pf["cashCAD"],price,shares,currency="CAD")
                if not t["ok"]: continue
                pf["cashCAD"]=t["cashAfterCAD"]
                sym=str(row.get("symbol","?")).upper()
                pf["positions"][sym]=pf["positions"].get(sym,0)+shares
                self.ledger=ledger_mod.append(self.ledger,ts,portfolio=name,symbol=sym,
                    decision="PAPER_BUY",verdict=verdict,score=row.get("score"))
                records.append({"portfolio":name,"decision":"PAPER_BUY","symbol":sym,
                                "shares":shares,"totalCAD":t["totalCAD"],"verdict":verdict})
                traded=True; break  # max 1 new candidate per portfolio per run
            if not traded:
                self.ledger=ledger_mod.append(self.ledger,ts,portfolio=name,symbol="CASH",
                    decision="NO_TRADE_CASH",verdict="NO QUALIFYING OPPORTUNITY")
                records.append({"portfolio":name,"decision":"NO_TRADE_CASH","symbol":"CASH",
                                "verdict":"NO QUALIFYING OPPORTUNITY"})
        return records
    def state(self,now=None):
        return {"version":VERSION,"startUTC":self.start_utc,"elapsedDays":self.elapsed_days(now),
                "portfolios":self.portfolios,"ledgerCount":len(self.ledger),
                "ledgerVerify":ledger_mod.verify(self.ledger),
                "note":"Prospective only. Elapsed is computed, never backfilled."}
