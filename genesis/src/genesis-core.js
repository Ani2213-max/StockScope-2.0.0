/* GENESIS core — EXPERIMENTAL/PAPER ONLY, deterministic, Node-testable.
   Implements spec/genesis-spec.json (single source of truth). Parity: spec/parity-vectors.json.
   Original engine FAILED validation (-28% vs +128.7%). Default: NO QUALIFYING OPPORTUNITY. */
var GENESIS_VERSION="genesis-live-1 (from genesis-rc1 b3235a8)";
var GENESIS_BANNER="EXPERIMENTAL · PAPER ONLY · UNTESTED — original engine failed validation (-28% vs +128.7% benchmark). Not advice. No broker.";
var GENESIS_SERVICES=[
 ["GENESIS PRIME","Coordinator — combines service votes, never overrides SENTINEL"],
 ["QUANTUM","Forecast/uncertainty display — failed composite score is NOT a gate (IC~0)"],
 ["SENTINEL","Risk veto — hard gate, can block any candidate"],
 ["NEXUS","Data-source health, coverage, staleness"],
 ["PULSE","News/social context, rumor-labelled, never a trigger"],
 ["RADAR","Scanner — candidates and alternatives only"],
 ["VAULT","Phone-only profile, sizing, $500-$1,000 realism"],
 ["CHRONOS","Paper lab + hash-chained ledger (tamper-evident, NOT independent)"],
 ["ARGUS","Evidence audit — missing/stale labels, parity checks"]];
var GENESIS_PAPER_START_UTC="2026-12-27T08:15:03Z";
var GENESIS_FROZEN={original:"decision-engine-v2 (FAILED VALIDATION)",phoenix:"phoenix-rc1 @ e20d5aa",
 genesis:"genesis-rc1 (this spec)",passive:"index-hold reference","risk-matched":"genesis bar + tighter 10% position cap"};
function gNum(x){return (typeof x==="number"&&isFinite(x))?x:null;}
function gSentinel(r){r=r||{};var codes=[],reasons=[];
 function add(c,m){codes.push(c);reasons.push(m);}
 if(r.error)add("DATA_ERROR","Data error: "+r.error);
 if(r.killSwitch)add("KILL_SWITCH","Kill switch ON in CONTROL.");
 if((gNum(r.coverage)!==null&&(r.coverage<0||r.coverage>100))||(gNum(r.linkedScore)!==null&&(r.linkedScore<0||r.linkedScore>100)))add("INVALID_RANGE","Coverage/linked evidence must be 0-100.");
 if(r.stale)add("STALE","Stale/snapshot data — refresh required.");
 if(gNum(r.bars)===null||r.bars<60)add("BARS","Bars "+(gNum(r.bars)===null?"unknown":r.bars)+" (<60 gate).");
 if(gNum(r.coverage)===null||r.coverage<50)add("COVERAGE","Coverage "+(gNum(r.coverage)===null?"unknown":Math.round(r.coverage)+"%")+" (<50% gate).");
 var maxDD=gNum(r.maxDrawdownPct)===null?15:r.maxDrawdownPct;
 if(gNum(r.drawdownPct)!==null&&r.drawdownPct>=maxDD)add("DRAWDOWN","Paper drawdown limit reached ("+r.drawdownPct+"% >= "+maxDD+"%).");
 var maxPos=gNum(r.maxPositionPct)===null?25:r.maxPositionPct;
 if(gNum(r.proposedPositionPct)!==null&&r.proposedPositionPct>maxPos)add("POSITION_CAP","Proposed position "+r.proposedPositionPct+"% exceeds cap "+maxPos+"%.");
 return{veto:codes.length>0,codes:codes,reasons:reasons};}
function gVotes(r){r=r||{};var s=gNum(r.score),c=gNum(r.coverage),l=gNum(r.linkedScore),sen=gSentinel(r),d=gDecision(r);
 function v(n,st,why,ml,mv){return{name:n,stance:st,why:why,status:"UNTESTED",metricLabel:ml,metricValue:mv};}
 var missing=["bars","coverage","linkedScore"].filter(function(k){return gNum(r[k])===null;});
 return[
  v("GENESIS PRIME",d.verdict==="PAPER CANDIDATE — UNTESTED"?"CANDIDATE":"NO QUALIFYING OPPORTUNITY","Coordinator; SENTINEL veto is final.","verdict",d.verdict),
  v("QUANTUM","ABSTAIN","Composite score has IC~0 — displayed for record only, never a gate or rank.","legacy score (record only)",s===null?"unavailable":s),
  v("SENTINEL",sen.veto?"VETO":"PASS",sen.reasons.join(" ")||"No veto trigger.","veto codes",sen.codes.length?sen.codes.join(","):"0 vetoes"),
  v("NEXUS",c===null||c<50?"OPPOSE":c>=70?"SUPPORT":"ABSTAIN",c===null?"Coverage unknown.":"Coverage "+Math.round(c)+"%.","coverage %",c===null?"unavailable":Math.round(c)),
  v("PULSE",l===null?"ABSTAIN":l>=60?"SUPPORT":l<40?"OPPOSE":"ABSTAIN",l===null?"No linked evidence — abstains.":"Linked score "+Math.round(l)+"; context only, never a trigger.","linked score",l===null?"unavailable":Math.round(l)),
  v("RADAR",d.verdict==="PAPER CANDIDATE — UNTESTED"?"CANDIDATE":"ABSTAIN","Ranks by evidence coverage/linked evidence, never by failed score.","candidate bar","coverage>=70 & linked>=60: "+((c!==null&&c>=70&&l!==null&&l>=60)?"met":"not met")),
  v("VAULT","ABSTAIN","Sizing from VAULT profile (phone-only).","position cap %",gNum(r.maxPositionPct)===null?25:r.maxPositionPct),
  v("CHRONOS","ABSTAIN","Records decisions; does not predict.","paper elapsed days",gElapsedDays()),
  v("ARGUS",r.stale||c===null||c<50?"OPPOSE":"SUPPORT",r.stale?"Stale evidence.":"Evidence labels present.","missing fields",missing.length?missing.join(","):"none")];}
function gDecision(r){r=r||{};var sen=gSentinel(r);
 if(sen.veto)return{verdict:"NO QUALIFYING OPPORTUNITY",vetoed:true,vetoCodes:sen.codes,reasons:sen.reasons,
  note:"SENTINEL veto. Doing nothing is a valid, often correct, answer.",version:GENESIS_VERSION};
 var s=gNum(r.score),c=gNum(r.coverage),l=gNum(r.linkedScore),miss=[];
 if(c===null||c<70)miss.push("coverage "+(c===null?"missing":Math.round(c)+"%")+" < 70%");
 if(l===null||l<60)miss.push("linked "+(l===null?"missing (abstain ≠ support)":Math.round(l))+" < 60");
 if(miss.length)return{verdict:"NO QUALIFYING OPPORTUNITY",vetoed:false,vetoCodes:[],
  reasons:["Below candidate bar: "+miss.join("; ")+"."],note:"No candidate cleared the bar. Paper-watch only.",version:GENESIS_VERSION};
 return{verdict:"PAPER CANDIDATE — UNTESTED",vetoed:false,vetoCodes:[],
  reasons:["Cleared SENTINEL + candidate bar. Still unproven: paper-trade and ledger it, do not fund it."],
  note:GENESIS_BANNER,version:GENESIS_VERSION};}
function gScan(list){var rows=(list||[]).map(function(r){var d=gDecision(r);
  return{symbol:String(r.symbol||"?").toUpperCase(),score:gNum(r.score),coverage:gNum(r.coverage),linkedScore:gNum(r.linkedScore),verdict:d.verdict,vetoed:d.vetoed,reasons:d.reasons};});
 rows.sort(function(a,b){var ca=a.coverage===null?-1:a.coverage,cb=b.coverage===null?-1:b.coverage;if(cb!==ca)return cb-ca;var la=a.linkedScore===null?-1:a.linkedScore,lb=b.linkedScore===null?-1:b.linkedScore;return lb!==la?lb-la:(a.symbol<b.symbol?-1:a.symbol>b.symbol?1:0);});
 var q=rows.filter(function(x){return x.verdict==="PAPER CANDIDATE — UNTESTED";});
 return{ranked:rows,qualifying:q.map(function(x){return x.symbol;}),
  alternatives:q.length?[]:["CASH — hold, record the cash decision",
   "PASSIVE INDEX REFERENCE — the benchmark that won validation",
   "WATCH — re-scan after fresh data, do not lower the bar"],
  note:q.length?"Paper candidates only — untested.":"NO QUALIFYING OPPORTUNITY. Alternatives are the honest answer."};}
function gVault(inp){inp=inp||{};var cash=Math.max(0,+inp.cashCAD||750),monthly=Math.max(0,+inp.monthlyCAD||0),months=Math.max(0,Math.floor(+inp.months||12));
 if(inp.monthlyCAD===0)monthly=0; if(inp.cashCAD===0)cash=0;
 var contributed=cash+monthly*months;
 function fv(rate){var m=Math.pow(1+rate,1/12)-1,v=cash;for(var i=0;i<months;i++)v=v*(1+m)+monthly;return Math.round(v*100)/100;}
 return{cashCAD:cash,monthlyCAD:monthly,months:months,contributedCAD:contributed,
  scenarios:[{name:"Cash (0%)",valueCAD:fv(0)},{name:"Illustrative 5%/yr",valueCAD:fv(0.05)},
   {name:"Illustrative 10%/yr (optimistic)",valueCAD:fv(0.10)},{name:"-20% drawdown year",valueCAD:fv(-0.20)}],
  note:"Illustrative arithmetic, not a forecast. On $500-$1,000 contributions matter more than picks; whole shares, fees, spreads, FX reduce every number. Profile stays on this phone."};}
function gSize(inp){inp=inp||{};var cash=+inp.cashCAD||0,priceCAD=+inp.priceCAD||0,
 cap=gNum(inp.maxPositionPct)===null?25:inp.maxPositionPct;
 if(!(priceCAD>0)||!(cash>0))return{ok:false,reason:"Enter cash and a CAD price."};
 var budget=cash*cap/100,shares=Math.floor(budget/priceCAD);
 return{ok:true,budgetCAD:Math.round(budget*100)/100,wholeShares:shares,costCAD:Math.round(shares*priceCAD*100)/100,
  note:shares===0?"One whole share exceeds your "+cap+"% cap — that is the answer, not a reason to raise the cap.":"Whole shares only; cap "+cap+"% of cash."};}
function gPaperTrade(inp){inp=inp||{};var cash=+inp.cashCAD||0,price=+inp.price||0,
 shares=Math.floor(+inp.shares||0),fee=+inp.feeCAD||0,fxSpread=+inp.fxSpreadPct||0,
 fx=+inp.fx||1.36,cur=inp.currency||"CAD",side=inp.side||"BUY";
 if(!(price>0)||shares<=0||fee<0||fxSpread<0)return{ok:false,reason:"Enter a valid price, whole shares, and non-negative fee/spread."};
 if(side==="SELL"&&gNum(inp.holdings)!==null&&shares>inp.holdings)return{ok:false,reason:"Paper sell exceeds holdings."};
 var priceCAD=cur==="USD"?price*fx*(1+(side==="BUY"?fxSpread:-fxSpread)/100):price;
 var gross=shares*priceCAD,total=side==="BUY"?gross+fee:gross-fee;
 total=Math.round(total*100)/100;
 if(side==="BUY"&&total>cash)return{ok:false,reason:"Paper cost $"+total.toFixed(2)+" CAD exceeds paper cash $"+cash.toFixed(2)+"."};
 return{ok:true,side:side,shares:shares,priceCAD:Math.round(priceCAD*10000)/10000,totalCAD:total,
  cashAfterCAD:Math.round((side==="BUY"?cash-total:cash+total)*100)/100,version:GENESIS_VERSION,
  note:"Paper only. Fee + FX spread assumption included; real costs differ."};}
function gHash(str){var h=5381;for(var i=0;i<str.length;i++)h=((h<<5)+h+str.charCodeAt(i))>>>0;return h.toString(16);}
function gLedgerAppend(ledger,entry){ledger=Array.isArray(ledger)?ledger.slice():[];
 var prev=ledger.length?ledger[ledger.length-1].hash:"GENESIS";
 var e={ts:entry.ts||new Date().toISOString(),portfolio:entry.portfolio||"genesis",
  symbol:String(entry.symbol||"CASH").toUpperCase(),decision:String(entry.decision||"NO_TRADE_CASH"),
  verdict:String(entry.verdict||"NO QUALIFYING OPPORTUNITY"),score:gNum(entry.score),
  version:GENESIS_VERSION,prev:prev};
 e.hash=gHash(JSON.stringify(e));ledger.push(Object.freeze(e));return ledger;}
function gLedgerVerify(ledger){var prev="GENESIS";
 for(var i=0;i<(ledger||[]).length;i++){var e=ledger[i];if(e.prev!==prev)return{ok:false,at:i,reason:"prev mismatch"};
  var copy={ts:e.ts,portfolio:e.portfolio,symbol:e.symbol,decision:e.decision,verdict:e.verdict,score:e.score,version:e.version,prev:e.prev};
  if(gHash(JSON.stringify(copy))!==e.hash)return{ok:false,at:i,reason:"hash mismatch — entry altered"};
  prev=e.hash;}return{ok:true,count:(ledger||[]).length,
  honesty:"Tamper-evident only against a separately kept head hash. NOT independent, NOT notarized."};}
function gPaperPortfolios(){return Object.keys(GENESIS_FROZEN).map(function(k){
 return{name:k,frozenVersion:GENESIS_FROZEN[k],startingCashCAD:1000,cashCAD:1000,positions:{},
  startUTC:GENESIS_PAPER_START_UTC};});}
function gElapsedDays(nowMs){var start=Date.parse(GENESIS_PAPER_START_UTC);
 var ms=(nowMs||Date.now())-start;return Math.max(0,Math.round(ms/864000)/100);}

/* --- GENESIS live completion: real-input mapping, coverage, VAULT, relays --- */
function gCandidateFromLive(result,linked,vault){result=result||{};vault=vault||{};
 return{symbol:String(result.symbol||"?").toUpperCase(),
  score:gNum(result.score),bars:gNum(result.bars),stale:!!result.stale,
  error:result.error?String(result.error):null,price:gNum(result.price),
  coverage:linked?gNum(linked.coverage):null,
  linkedScore:linked?gNum(linked.composite):null,
  maxDrawdownPct:gNum(vault.maxDrawdownPct)===null?15:vault.maxDrawdownPct,
  maxPositionPct:gNum(vault.maxPositionPct)===null?25:vault.maxPositionPct,
  proposedPositionPct:gNum(result.proposedPositionPct)};}
var GENESIS_COVERAGE_KEYS=[["news","Company news"],["social","Social sentiment (StockTwits)"],
 ["insider","Insider / institutional (SEC Form 4, 13D/G; 13F delayed)"],
 ["events","Filings & events (8-K, dilution)"],["fundamentals","Fundamentals (XBRL)"]];
function gCoverageDisplay(linked,symbol){linked=linked||{};var comps=linked.components||[];
 var rows=GENESIS_COVERAGE_KEYS.map(function(kv){
  var c=null;for(var i=0;i<comps.length;i++)if(comps[i].key===kv[0])c=comps[i];
  var score=c?gNum(c.score):null,ev=c&&Array.isArray(c.evidence)?c.evidence.length:0;
  return{key:kv[0],label:kv[1],state:score===null?"UNAVAILABLE":"AVAILABLE",score:score,
   evidenceCount:ev,status:c&&c.status?String(c.status):"No evidence returned — unavailable, not negative."};});
 var avail=rows.filter(function(r){return r.state==="AVAILABLE";}).length;
 var cov=gNum(linked.coverage);
 var canadian=/\.(TO|NE|V|CN)$/i.test(String(symbol||""));
 return{coverage:cov===null?Math.round(avail/rows.length*100):Math.round(cov),
  availableCount:avail,total:rows.length,rows:rows,
  institutionalNote:canadian?
   "Canadian listing: SEDAR+/SEDI have no free API here — institutional/insider coverage is UNAVAILABLE unless a source above answered; never faked.":
   "US listing: SEC Form 4/13D-G are filed evidence; 13F institutional holdings are quarterly and DELAYED — context only, positions may have changed."};}
function gRound2(x){return Math.round(x*100)/100;}
function gVaultComplete(inp){inp=inp||{};var base=gVault(inp);
 var cash=base.cashCAD,expenses=Math.max(0,+inp.expensesCAD||0),income=Math.max(0,+inp.incomeCAD||0),
  debt=Math.max(0,+inp.debtCAD||0),holdings=Math.max(0,+inp.holdingsCAD||0),goal=Math.max(0,+inp.goalCAD||0);
 return{cashCAD:cash,monthlyCAD:base.monthlyCAD,months:base.months,contributedCAD:base.contributedCAD,
  scenarios:base.scenarios,netWorthCAD:gRound2(cash+holdings-debt),
  emergencyMonths:expenses>0?gRound2(cash/expenses):null,
  debtToAnnualIncomePct:income>0?Math.round(debt/(income*12)*1000)/10:null,
  requiredReturnPct:(goal>0&&base.contributedCAD>0)?Math.round((goal/base.contributedCAD-1)*1000)/10:null,
  monthlyNeededCAD:(goal>0&&base.months>0)?gRound2(Math.max(0,(goal-cash)/base.months)):null,
  capitalFor500MonthlyAt7PctCAD:Math.round(500*12/0.07),
  capitalFor1000MonthlyAt7PctCAD:Math.round(1000*12/0.07),
  note:"Phone-only profile. $500-$1,000/month income needs roughly $85,714/$171,429 CAD at a 7% average return — no GENESIS engine is proven to pay it. Illustrative arithmetic, not a forecast."};}
function gRelayDecision(state,nowMs){state=state||{};var now=nowMs||Date.now();
 var cooldownUntil=+state.cooldownUntil||0,cachedAt=+state.cachedAt||0,ttl=+state.cacheTtlMs||600000;
 var age=cachedAt?now-cachedAt:null;
 if(age!==null&&age>=0&&age<ttl)return{action:"USE_CACHE",waitMs:0,cacheAgeMs:age};
 if(now<cooldownUntil)return{action:"COOLDOWN",waitMs:cooldownUntil-now,cacheAgeMs:age};
 return{action:"FETCH",waitMs:0,cacheAgeMs:age};}
function gParseYahooChart(json){try{var r=json.chart.result[0];
 var closes=(r.indicators.quote[0].close||[]).filter(function(x){return gNum(x)!==null;});
 if(!closes.length)return{error:"Yahoo chart returned no closes — unavailable, not neutral."};
 return{bars:closes.length,lastClose:closes[closes.length-1],firstClose:closes[0],
  changePct:gRound2((closes[closes.length-1]/closes[0]-1)*100),
  currency:(r.meta&&r.meta.currency)||null,exchange:(r.meta&&r.meta.exchangeName)||null};
 }catch(e){return{error:"Yahoo chart parse failed — unavailable, not neutral."};}}
var GENESIS_RELAYS=["https://corsproxy.site/?","https://corsproxy.net/?","https://corsproxy.link/?"];
if(typeof module!=="undefined"&&module.exports)module.exports={GENESIS_VERSION,GENESIS_BANNER,GENESIS_SERVICES,
 GENESIS_PAPER_START_UTC,GENESIS_FROZEN,gSentinel,gVotes,gDecision,gScan,gVault,gSize,gPaperTrade,
 gHash,gLedgerAppend,gLedgerVerify,gPaperPortfolios,gElapsedDays,gCandidateFromLive,gCoverageDisplay,gVaultComplete,gRelayDecision,gParseYahooChart,GENESIS_RELAYS,GENESIS_COVERAGE_KEYS};
