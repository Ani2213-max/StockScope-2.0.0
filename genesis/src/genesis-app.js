/* GENESIS app shell — EXPERIMENTAL/PAPER. Live price via free relays w/ cooldown+cache;
   linked research/coverage in integrated live app; here price-only is labelled honestly.
   VAULT profile: phone localStorage ONLY. */
(function(){
"use strict";
var TABS=["HOME","OPPORTUNITIES","PORTFOLIO","INTELLIGENCE","GENESIS CHAT","PAPER LAB","CONTROL"];
var $=function(id){return document.getElementById(id);};
var store={get:function(k,d){try{var v=localStorage.getItem("genesis:"+k);return v?JSON.parse(v):d;}catch(e){return d;}},
 set:function(k,v){try{localStorage.setItem("genesis:"+k,JSON.stringify(v));}catch(e){}}};
var vault=store.get("vault",{cashCAD:750,monthlyCAD:100,months:12,goalCAD:5000,incomeCAD:0,expensesCAD:0,debtCAD:0,holdingsCAD:0,maxPositionPct:25,maxDrawdownPct:15});
var control=store.get("control",{killSwitch:false,quietFrom:"22:00",quietTo:"07:00"});
var ledger=store.get("ledger",[]);
var theme=store.get("theme",null)||((window.matchMedia&&matchMedia("(prefers-color-scheme: light)").matches)?"light":"dark");
document.documentElement.setAttribute("data-theme",theme);
var liveError=null,liveMeta="No live fetch yet — manual/demo inputs only, labelled synthetic.";
function esc(s){return String(s).replace(/[&<>"]/g,function(c){return{"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;"}[c];});}
function candidate(){return{symbol:($("c-sym").value||"—").toUpperCase(),
 score:parseFloat($("c-score").value),coverage:parseFloat($("c-cov").value),
 bars:parseFloat($("c-bars").value),linkedScore:parseFloat($("c-linked").value),
 stale:$("c-stale").checked,killSwitch:control.killSwitch,error:liveError,
 maxDrawdownPct:vault.maxDrawdownPct,maxPositionPct:vault.maxPositionPct};}
function renderDecision(){var r=candidate(),d=gDecision(r),votes=gVotes(r);
 $("verdict").innerHTML='<div class="verdict '+(d.vetoed||d.verdict.indexOf("NO ")===0?"no":"ok")+'">'+esc(d.verdict)+"</div>"+
  "<p>"+esc(d.reasons.join(" "))+"</p><p class='mut'>"+esc(d.note)+"</p><p class='mut'>"+esc(liveMeta)+"</p>";
 $("votes").innerHTML=votes.map(function(v){return'<div class="row"><span><b>'+esc(v.name)+'</b> <span class="tag">'+
  esc(v.status)+'</span><br><span class="mut">'+esc(v.why)+'<br>metric: '+esc(v.metricLabel)+" = <b>"+esc(v.metricValue)+"</b></span></span><b>"+esc(v.stance)+"</b></div>";}).join("");
 renderCoverage();return d;}
function renderCoverage(){var el=$("coverage");if(!el)return;
 var cov=gCoverageDisplay(null,candidate().symbol);
 el.innerHTML="<p>Linked coverage here: <b>"+cov.coverage+"%</b> ("+cov.availableCount+"/"+cov.total+
  " sources) — standalone preview is price-only; full news/social/insider/filings/fundamentals coverage runs in the integrated live app.</p>"+
  cov.rows.map(function(r){return'<div class="row"><span>'+esc(r.label)+'<br><span class="mut">'+esc(r.status)+
  '</span></span><b>'+esc(r.state)+"</b></div>";}).join("")+"<p class='mut'>"+esc(cov.institutionalNote)+"</p>";}
function renderScan(){var demo=[candidate(),
 {symbol:"DEMO-A",score:82,coverage:90,bars:250,linkedScore:50},
 {symbol:"DEMO-B",score:61,coverage:80,bars:250,linkedScore:50}];
 var s=gScan(demo);
 $("scan").innerHTML=s.ranked.map(function(x){return'<div class="row"><span><b>'+esc(x.symbol)+
  '</b> <span class="mut">coverage '+(x.coverage===null?"—":Math.round(x.coverage)+'%')+'</span></span><span>'+esc(x.verdict)+"</span></div>";}).join("")+
  (s.alternatives.length?"<p><b>Alternatives:</b></p>"+s.alternatives.map(function(a){return"<p class='mut'>• "+esc(a)+"</p>";}).join(""):"")+
  "<p class='mut'>DEMO rows are synthetic, labelled, not market data. "+esc(s.note)+"</p>";}
function renderVault(){var v=gVaultComplete(vault);
 $("vault-out").innerHTML="<p>Contributed over "+v.months+" mo: <b>$"+v.contributedCAD.toLocaleString()+" CAD</b> · net worth (cash+holdings−debt) <b>$"+v.netWorthCAD.toLocaleString()+"</b></p>"+
  v.scenarios.map(function(s){return'<div class="row"><span>'+esc(s.name)+"</span><b>$"+s.valueCAD.toLocaleString()+"</b></div>";}).join("")+
  '<div class="row"><span>Emergency cover (cash ÷ monthly expenses)</span><b>'+(v.emergencyMonths===null?"enter expenses":v.emergencyMonths+" months")+"</b></div>"+
  '<div class="row"><span>Debt ÷ annual income</span><b>'+(v.debtToAnnualIncomePct===null?"enter income":v.debtToAnnualIncomePct+"%")+"</b></div>"+
  '<div class="row"><span>Required return to goal (on contributions)</span><b>'+(v.requiredReturnPct===null?"—":v.requiredReturnPct+"%")+"</b></div>"+
  '<div class="row"><span>Monthly needed for goal (0% return)</span><b>'+(v.monthlyNeededCAD===null?"—":"$"+v.monthlyNeededCAD.toLocaleString()+" CAD")+"</b></div>"+
  "<p class='mut'>"+esc(v.note)+"</p>";}
function renderPaper(){var pfs=gPaperPortfolios(),ver=gLedgerVerify(ledger);
 $("paper-out").innerHTML="<p>Prospective start: <b>"+GENESIS_PAPER_START_UTC+"</b> · elapsed <b>"+
  gElapsedDays()+" days</b> (computed, never backfilled)</p>"+
  pfs.map(function(p){return'<div class="row"><span><b>'+esc(p.name)+'</b><br><span class="mut">'+
   esc(p.frozenVersion)+'</span></span><span>$'+p.cashCAD.toLocaleString()+" CAD paper</span></div>";}).join("")+
  "<p class='mut'>Ledger entries on this phone: "+ledger.length+" · verify: "+(ver.ok?"OK":"FAILED at "+ver.at)+
  ". "+esc(ver.honesty||"")+"</p>";}
function renderServices(){$("services").innerHTML=GENESIS_SERVICES.map(function(s){
 return'<div class="row"><span><b>'+esc(s[0])+'</b><br><span class="mut">'+esc(s[1])+
 '</span></span><span class="tag">DETERMINISTIC · UNTESTED</span></div>';}).join("");}
function renderNotify(){var el=$("notify-out");if(!el)return;
 el.innerHTML="<p><b>Email (closed-app channel):</b> weekday 08:00 Toronto briefing + hourly market-hours meaningful-change checks, configured outside this public app — your address is not stored in repo code. Status shown here is schedule, not a delivery receipt.</p>"+
 "<p><b>Push:</b> UNAVAILABLE — no hosted server (free/no-card). In-app inbox fills when you open StockScope.</p>"+
 "<p class='mut'>Quiet hours on this phone: "+esc(control.quietFrom)+"–"+esc(control.quietTo)+" Toronto. Meaningful changes only.</p>";}
function chat(q){q=(q||"").toLowerCase();var d=gDecision(candidate());
 if(q.indexOf("why")>=0||q.indexOf("verdict")>=0)return d.verdict+" — "+d.reasons.join(" ");
 if(q.indexOf("cash")>=0)return "Cash is the default and a recorded decision. NO QUALIFYING OPPORTUNITY means stay there.";
 if(q.indexOf("proven")>=0||q.indexOf("trust")>=0)return "Nothing here is proven. Original engine failed validation (-28% vs +128.7%). GENESIS is paper-only until the prospective ledger says otherwise.";
 if(q.indexOf("sentinel")>=0)return "SENTINEL is a hard veto: data error, kill switch, stale, <60 bars, <50% coverage, drawdown or position cap (failed composite score is NOT a gate — IC~0). GENESIS PRIME cannot override it.";
 return "Deterministic GENESIS guidance (not an LLM): current verdict is "+d.verdict+". Ask about why, cash, sentinel, or proven.";}
/* Live price fetch: free relays, rotation, persisted 429 cooldown, 10-min cache.
   Failure = honest UNAVAILABLE + DATA_ERROR veto, never invented bars. */
function fetchLive(){
 var sym=($("c-sym").value||"").trim().toUpperCase();if(!sym)return;
 var cacheKey="relaycache:"+sym,cached=store.get(cacheKey,null);
 var decision=gRelayDecision({cachedAt:cached?cached.at:0,cacheTtlMs:600000},Date.now());
 if(decision.action==="USE_CACHE"&&cached){applyLive(sym,cached.data,"cache ("+Math.round(decision.cacheAgeMs/1000)+"s old, labelled)");return;}
 var cooldowns=store.get("relaycooldown",{});
 var url="https://query1.finance.yahoo.com/v8/finance/chart/"+encodeURIComponent(sym)+"?range=2y&interval=1d";
 var relays=GENESIS_RELAYS.filter(function(r){return !(cooldowns[r]>Date.now());});
 if(!relays.length){liveError="All free relays in COOLDOWN after rate limits — UNAVAILABLE, try later. No data invented.";
  liveMeta=liveError;renderDecision();return;}
 liveMeta="Fetching "+sym+" via free relays ("+relays.length+" available, cooldowns respected)…";renderDecision();
 var i=0;
 function attempt(){
  if(i>=relays.length){liveError="All free relays failed for "+sym+" — UNAVAILABLE, not neutral. SENTINEL vetoes on data error.";
   liveMeta=liveError;renderDecision();renderScan();return;}
  var relay=relays[i++];var ctl=("AbortController" in window)?new AbortController():null;
  var timer=ctl?setTimeout(function(){ctl.abort();},8000):null;
  fetch(relay+encodeURIComponent(url),ctl?{signal:ctl.signal}:{}).then(function(res){
   if(timer)clearTimeout(timer);
   if(res.status===429){cooldowns[relay]=Date.now()+600000;store.set("relaycooldown",cooldowns);
    liveMeta="Relay rate-limited (429) — 10-min COOLDOWN recorded, rotating…";attempt();return null;}
   if(!res.ok)throw new Error("HTTP "+res.status);
   return res.json();
  }).then(function(json){if(!json)return;var parsed=gParseYahooChart(json);
   if(parsed.error){liveError=parsed.error;liveMeta=parsed.error;renderDecision();return;}
   store.set(cacheKey,{at:Date.now(),data:parsed});
   applyLive(sym,parsed,"live via "+relay.replace("https://","").replace("/?","")+" · delayed daily bars");
  }).catch(function(){if(timer)clearTimeout(timer);attempt();});
 }
 attempt();}
function applyLive(sym,parsed,source){liveError=null;
 $("c-bars").value=parsed.bars;$("c-stale").checked=false;
 liveMeta=sym+" "+parsed.bars+" bars, last close "+parsed.lastClose+" "+(parsed.currency||"")+
  " ("+parsed.changePct+"% over window) · "+source+". Price-only here: coverage/linked stay missing until integrated research runs, so SENTINEL may veto — that is honesty, not a bug.";
 renderDecision();renderScan();}
function show(tab){TABS.forEach(function(t){$("tab-"+t).classList.toggle("on",t===tab);});
 Array.prototype.forEach.call(document.querySelectorAll("nav button"),function(b){
  b.classList.toggle("on",b.textContent===tab);});window.scrollTo(0,0);}
document.addEventListener("DOMContentLoaded",function(){
 var nav=$("nav");TABS.forEach(function(t){var b=document.createElement("button");b.textContent=t;
  b.onclick=function(){show(t);};nav.appendChild(b);});
 ["c-sym","c-score","c-cov","c-bars","c-linked","c-stale"].forEach(function(id){
  $(id).addEventListener("input",function(){renderDecision();renderScan();});});
 var lf=$("live-fetch");if(lf)lf.onclick=fetchLive;
 var fields=[["v-cash","cashCAD"],["v-monthly","monthlyCAD"],["v-months","months"],["v-goal","goalCAD"],
  ["v-income","incomeCAD"],["v-expenses","expensesCAD"],["v-debt","debtCAD"],["v-holdings","holdingsCAD"],
  ["v-maxpos","maxPositionPct"],["v-maxdd","maxDrawdownPct"]];
 fields.forEach(function(f){if($(f[0]))$(f[0]).value=vault[f[1]];});
 $("v-save").onclick=function(){fields.forEach(function(f){if($(f[0]))vault[f[1]]=parseFloat($(f[0]).value)||0;});
  store.set("vault",vault);renderVault();renderDecision();};
 $("kill").checked=control.killSwitch;
 $("kill").onchange=function(){control.killSwitch=$("kill").checked;store.set("control",control);renderDecision();};
 if($("q-from"))$("q-from").value=control.quietFrom;if($("q-to"))$("q-to").value=control.quietTo;
 var qs=$("q-save");if(qs)qs.onclick=function(){control.quietFrom=$("q-from").value;control.quietTo=$("q-to").value;
  store.set("control",control);renderNotify();};
 $("theme").onclick=function(){theme=theme==="dark"?"light":"dark";
  document.documentElement.setAttribute("data-theme",theme);store.set("theme",theme);};
 $("chat-send").onclick=function(){$("chat-out").textContent=chat($("chat-in").value);};
 $("paper-run").onclick=function(){var d=renderDecision();
  gPaperPortfolios().forEach(function(p){
   ledger=gLedgerAppend(ledger,{portfolio:p.name,symbol:"CASH",decision:"NO_TRADE_CASH",
    verdict:d.verdict,score:candidate().score});});
  store.set("ledger",ledger);renderPaper();};
 $("export").onclick=function(){var blob=new Blob([JSON.stringify(
   {format:"genesis-export-v1",version:GENESIS_VERSION,vault:vault,ledger:ledger,
    note:"Phone-only export. Ledger is tamper-evident, NOT independent."},null,2)],
   {type:"application/json"});var a=document.createElement("a");
  a.href=URL.createObjectURL(blob);a.download="genesis-backup.json";a.click();};
 renderDecision();renderScan();renderVault();renderPaper();renderServices();renderNotify();show("HOME");
 if("serviceWorker" in navigator)navigator.serviceWorker.register("./sw.js").catch(function(){});
});
})();
