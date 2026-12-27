/* ==== PHOENIX pure engine — EXPERIMENTAL / PAPER ONLY, deterministic, Node-testable ====
   Original engine FAILED validation (-28% vs +128.7% benchmark). Nothing here is proven.
   Default answer is NO QUALIFYING OPPORTUNITY. SENTINEL can veto anything. */
var PHOENIX_VERSION="phoenix-rc1";
var PHOENIX_BANNER="EXPERIMENTAL · PAPER ONLY · UNTESTED — original engine failed validation (-28% vs +128.7% benchmark). Not advice.";
var PHOENIX_AGENTS=[
 ["OMEGA PRIME","Coordinator — combines agent votes, never overrides SENTINEL"],
 ["ORACLE","Valuation/quality scenarios (illustrative, untested)"],
 ["MOMENTUM","Trend + relative strength"],
 ["ROTATION","Sector/regime rotation context"],
 ["HUNTER","Setup scanner — candidates only"],
 ["SENTINEL","Risk veto — hard gate, can block any candidate"],
 ["WHALE","Insider/institutional filings context (delayed where 13F)"],
 ["PULSE","News/social sentiment, rumor-labelled"],
 ["ATLAS","Macro/calendar context (TSX/NYSE sessions)"],
 ["RADAR","Watchlist change detection"],
 ["VAULT","Profile, sizing, $500-$1,000 realism"],
 ["CHRONOS","Prediction ledger + champion/challenger review"],
 ["NEXUS","Data-source health / relay status"],
 ["ARGUS","Evidence audit — coverage, stale/missing labels"]];
function phxClamp(x,a,b){return Math.max(a,Math.min(b,x));}
function phxAgentVotes(r){ /* r: {score,coverage,bars,error,linkedScore} -> deterministic votes */
  r=r||{};var s=isFinite(r.score)?r.score:null,c=isFinite(r.coverage)?r.coverage:null;
  var thin=(c===null||c<50),fewBars=(r.bars!=null&&r.bars<60);
  function v(name,stance,why){return{name:name,stance:stance,why:why,status:"UNTESTED"};}
  if(r.error||s===null)return PHOENIX_AGENTS.map(function(a){
    return v(a[0],a[0]==="SENTINEL"?"VETO":"ABSTAIN",r.error?("No usable data: "+r.error):"No score — missing data is never neutral-filled.");});
  return [
   v("OMEGA PRIME",s>=65&&!thin?"CANDIDATE":"NO QUALIFYING OPPORTUNITY","Score "+Math.round(s)+(thin?", coverage thin/absent":"")),
   v("ORACLE",s>=60?"SUPPORT":"ABSTAIN","Scenario math only; no proven valuation edge."),
   v("MOMENTUM",s>=60?"SUPPORT":s<40?"OPPOSE":"ABSTAIN","Composite trend/RS component."),
   v("ROTATION","ABSTAIN","Regime context only in RC1."),
   v("HUNTER",s>=70?"CANDIDATE":"ABSTAIN","Scanner threshold 70 (arbitrary, untested)."),
   v("SENTINEL",phxSentinel(r).veto?"VETO":"PASS",phxSentinel(r).reasons.join(" ")||"No veto trigger."),
   v("WHALE",isFinite(r.linkedScore)?(r.linkedScore>=60?"SUPPORT":r.linkedScore<40?"OPPOSE":"ABSTAIN"):"ABSTAIN",
     isFinite(r.linkedScore)?"Linked filings/sentiment score "+Math.round(r.linkedScore):"No linked evidence — abstains, not neutral."),
   v("PULSE","ABSTAIN","Sentiment is context, never a trigger."),
   v("ATLAS","ABSTAIN","Calendar/macro context only."),
   v("RADAR","ABSTAIN","Change detection runs on watchlist refresh."),
   v("VAULT",fewBars?"OPPOSE":"ABSTAIN",fewBars?"Too few bars to size responsibly.":"Sizing in VAULT tab."),
   v("CHRONOS","ABSTAIN","Ledger records; it does not predict."),
   v("NEXUS",thin?"OPPOSE":"SUPPORT",thin?"Coverage "+(c===null?"unknown":Math.round(c)+"%")+" — data too thin.":"Coverage "+Math.round(c)+"%."),
   v("ARGUS",thin?"OPPOSE":"SUPPORT",thin?"Evidence audit fails coverage gate.":"Evidence labels present.")];}
function phxSentinel(r){r=r||{};var reasons=[];
  if(r.error)reasons.push("Data error.");
  if(r.bars!=null&&r.bars<60)reasons.push("Only "+r.bars+" bars (<60).");
  if(!isFinite(r.coverage)||r.coverage<50)reasons.push("Coverage "+(isFinite(r.coverage)?Math.round(r.coverage)+"%":"unknown")+" (<50% gate).");
  if(isFinite(r.score)&&r.score<55)reasons.push("Score "+Math.round(r.score)+" below 55 candidate floor.");
  if(r.stale)reasons.push("Stale/snapshot data — refresh required.");
  if(r.risk&&r.risk.killSwitch)reasons.push("Kill switch ON in risk controls.");
  if(r.risk&&isFinite(r.risk.maxDrawdownPct)&&isFinite(r.drawdownPct)&&r.drawdownPct>=r.risk.maxDrawdownPct)
    reasons.push("Paper drawdown limit reached.");
  return{veto:reasons.length>0,reasons:reasons};}
function phxDecision(r){ /* The only PHOENIX verdict. Default: NO QUALIFYING OPPORTUNITY. */
  var s=phxSentinel(r),votes=phxAgentVotes(r);
  var support=votes.filter(function(x){return x.stance==="SUPPORT"||x.stance==="CANDIDATE";}).length;
  var oppose=votes.filter(function(x){return x.stance==="OPPOSE";}).length;
  if(s.veto)return{verdict:"NO QUALIFYING OPPORTUNITY",vetoed:true,reasons:s.reasons,votes:votes,
    note:"SENTINEL veto. Doing nothing is a valid, often correct, answer."};
  if(support<4||oppose>1)return{verdict:"NO QUALIFYING OPPORTUNITY",vetoed:false,
    reasons:["Agent support "+support+"/14, oppose "+oppose+" — below RC1 candidate bar (untested thresholds)."],votes:votes,
    note:"No candidate cleared the bar. Paper-watch only."};
  return{verdict:"PAPER CANDIDATE — UNTESTED",vetoed:false,reasons:["Cleared SENTINEL + agent bar. Still unproven: paper-trade and ledger it, do not fund it."],
    votes:votes,note:PHOENIX_BANNER};}
var PHOENIX_STRATEGIES=[
 {name:"Original Decision Engine v2 composite",status:"FAILED VALIDATION",detail:"-28% vs +128.7% benchmark in time-machine validation. Kept for research display only; PHOENIX never promotes its verdicts to actions."},
 {name:"PHOENIX candidate bar (SENTINEL + agents)",status:"UNTESTED",detail:"New gates in RC1. Zero live/paper track record yet. Champion/challenger ledger will judge it."},
 {name:"Benchmark hold (index)",status:"REFERENCE",detail:"The bar everything must beat after costs/FX. In validation it won by a wide margin."},
 {name:"Cash / no trade",status:"REFERENCE",detail:"Default position. NO QUALIFYING OPPORTUNITY means stay here."}];
function phxVaultRealism(inp){inp=inp||{};var cash=+inp.cashCAD||750,monthly=+inp.monthlyCAD||0,
  months=+inp.months||12,goal=+inp.goalCAD||0;
  var contributed=cash+monthly*months;
  function fv(rate){var m=Math.pow(1+rate,1/12)-1,v=cash;for(var i=0;i<months;i++)v=v*(1+m)+monthly;return v;}
  return{cashCAD:cash,monthlyCAD:monthly,months:months,contributedCAD:contributed,
    scenarios:[{name:"Cash (0%)",valueCAD:fv(0)},{name:"Illustrative 5%/yr",valueCAD:fv(0.05)},
      {name:"Illustrative 10%/yr (optimistic)",valueCAD:fv(0.10)},{name:"-20% drawdown year",valueCAD:fv(-0.20)}],
    goalCAD:goal,goalGapCAD:goal?goal-fv(0.05):null,
    note:"Illustrative arithmetic, not a forecast. On $500-$1,000, contributions matter more than stock picks; one bad concentrated bet can erase years of saving. Whole shares, fees, spreads and FX reduce every number."};}
function phxPaperTrade(inp){inp=inp||{};var cash=+inp.cashCAD||0,price=+inp.price||0,shares=Math.floor(+inp.shares||0),
  fee=+inp.feeCAD||0,fxSpreadPct=+inp.fxSpreadPct||0,fx=+inp.fx||1.36,cur=inp.currency||"CAD",side=inp.side||"BUY";
  if(!(price>0)||shares<=0)return{ok:false,reason:"Enter a valid price and whole shares."};
  var priceCAD=cur==="USD"?price*fx*(1+(side==="BUY"?fxSpreadPct:-fxSpreadPct)/100):price;
  var gross=shares*priceCAD,total=side==="BUY"?gross+fee:gross-fee;
  if(side==="BUY"&&total>cash)return{ok:false,reason:"Paper cost $"+total.toFixed(2)+" CAD exceeds paper cash $"+cash.toFixed(2)+"."};
  return{ok:true,side:side,shares:shares,priceCAD:priceCAD,grossCAD:gross,feeCAD:fee,totalCAD:total,
    cashAfterCAD:side==="BUY"?cash-total:cash+total,version:PHOENIX_VERSION,
    note:"Paper only. Includes fee + FX spread assumption; real spreads/slippage differ."};}
function phxHash(str){var h=5381;for(var i=0;i<str.length;i++)h=((h<<5)+h+str.charCodeAt(i))>>>0;return h.toString(16);}
function phxLedgerAppend(ledger,entry){ /* immutable hash-chained prediction ledger (local) */
  ledger=Array.isArray(ledger)?ledger.slice():[];
  var prev=ledger.length?ledger[ledger.length-1].hash:"GENESIS";
  var e={ts:entry.ts||new Date().toISOString(),symbol:String(entry.symbol||"").toUpperCase(),
    verdict:String(entry.verdict||"NO QUALIFYING OPPORTUNITY"),score:isFinite(entry.score)?entry.score:null,
    version:PHOENIX_VERSION,engine:entry.engine||"champion",prev:prev};
  e.hash=phxHash(JSON.stringify(e));ledger.push(Object.freeze(e));return ledger;}
function phxLedgerVerify(ledger){var prev="GENESIS";
  for(var i=0;i<(ledger||[]).length;i++){var e=ledger[i];if(e.prev!==prev)return{ok:false,at:i,reason:"prev mismatch"};
    var copy={ts:e.ts,symbol:e.symbol,verdict:e.verdict,score:e.score,version:e.version,engine:e.engine,prev:e.prev};
    if(phxHash(JSON.stringify(copy))!==e.hash)return{ok:false,at:i,reason:"hash mismatch — entry altered"};
    prev=e.hash;}return{ok:true,count:(ledger||[]).length};}
function phxChampionChallenger(ledger,outcomes){ /* outcomes: {hash: returnPct} */
  var agg={};(ledger||[]).forEach(function(e){var a=agg[e.engine]||(agg[e.engine]={n:0,scored:0,sum:0});
    a.n++;if(outcomes&&isFinite(outcomes[e.hash])){a.scored++;a.sum+=outcomes[e.hash];}});
  Object.keys(agg).forEach(function(k){agg[k].avgReturnPct=agg[k].scored?agg[k].sum/agg[k].scored:null;});
  return{engines:agg,note:"No engine is promoted on fewer than 30 scored predictions, and never on backtest alone. Until then: champion = cash/no-trade."};}
function phxRiskDefaults(){return{killSwitch:false,maxPositionPct:25,maxDrawdownPct:15,riskPerTradePct:1,
  maxCandidatesPerDay:1,requireCoveragePct:50};}
if(typeof module!=="undefined"&&module.exports)module.exports={PHOENIX_VERSION,PHOENIX_BANNER,PHOENIX_AGENTS,
  PHOENIX_STRATEGIES,phxAgentVotes,phxSentinel,phxDecision,phxVaultRealism,phxPaperTrade,
  phxLedgerAppend,phxLedgerVerify,phxChampionChallenger,phxRiskDefaults,phxHash};
