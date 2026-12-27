/* GENESIS app shell — deterministic, offline-first. VAULT profile: phone localStorage ONLY. */
(function(){
"use strict";
var TABS=["HOME","OPPORTUNITIES","PORTFOLIO","INTELLIGENCE","GENESIS CHAT","PAPER LAB","CONTROL"];
var $=function(id){return document.getElementById(id);};
var store={get:function(k,d){try{var v=localStorage.getItem("genesis:"+k);return v?JSON.parse(v):d;}catch(e){return d;}},
 set:function(k,v){try{localStorage.setItem("genesis:"+k,JSON.stringify(v));}catch(e){}}};
var vault=store.get("vault",{cashCAD:750,monthlyCAD:100,months:12,maxPositionPct:25,maxDrawdownPct:15});
var control=store.get("control",{killSwitch:false});
var ledger=store.get("ledger",[]);
var theme=store.get("theme","dark");
document.documentElement.setAttribute("data-theme",theme);
function esc(s){return String(s).replace(/[&<>"]/g,function(c){return{"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;"}[c];});}
function candidate(){return{symbol:($("c-sym").value||"—").toUpperCase(),
 score:parseFloat($("c-score").value),coverage:parseFloat($("c-cov").value),
 bars:parseFloat($("c-bars").value),linkedScore:parseFloat($("c-linked").value),
 stale:$("c-stale").checked,killSwitch:control.killSwitch,
 maxDrawdownPct:vault.maxDrawdownPct,maxPositionPct:vault.maxPositionPct};}
function renderDecision(){var r=candidate(),d=gDecision(r),votes=gVotes(r);
 $("verdict").innerHTML='<div class="verdict '+(d.vetoed||d.verdict.indexOf("NO ")===0?"no":"ok")+'">'+esc(d.verdict)+"</div>"+
  "<p>"+esc(d.reasons.join(" "))+"</p><p class='mut'>"+esc(d.note)+"</p>";
 $("votes").innerHTML=votes.map(function(v){return'<div class="row"><span><b>'+esc(v.name)+'</b> <span class="tag">'+
  esc(v.status)+'</span><br><span class="mut">'+esc(v.why)+'</span></span><b>'+esc(v.stance)+"</b></div>";}).join("");
 return d;}
function renderScan(){var demo=[candidate(),
 {symbol:"DEMO-A",score:82,coverage:90,bars:250,linkedScore:50},
 {symbol:"DEMO-B",score:61,coverage:80,bars:250,linkedScore:50}];
 var s=gScan(demo);
 $("scan").innerHTML=s.ranked.map(function(x){return'<div class="row"><span><b>'+esc(x.symbol)+
  '</b> <span class="mut">coverage '+(x.coverage===null?"—":Math.round(x.coverage)+'%')+'</span></span><span>'+esc(x.verdict)+"</span></div>";}).join("")+
  (s.alternatives.length?"<p><b>Alternatives:</b></p>"+s.alternatives.map(function(a){return"<p class='mut'>• "+esc(a)+"</p>";}).join(""):"")+
  "<p class='mut'>DEMO rows are synthetic, labelled, not market data. "+esc(s.note)+"</p>";}
function renderVault(){var v=gVault(vault);
 $("vault-out").innerHTML="<p>Contributed over "+v.months+" mo: <b>$"+v.contributedCAD.toLocaleString()+" CAD</b></p>"+
  v.scenarios.map(function(s){return'<div class="row"><span>'+esc(s.name)+"</span><b>$"+s.valueCAD.toLocaleString()+"</b></div>";}).join("")+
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
function chat(q){q=(q||"").toLowerCase();var d=gDecision(candidate());
 if(q.indexOf("why")>=0||q.indexOf("verdict")>=0)return d.verdict+" — "+d.reasons.join(" ");
 if(q.indexOf("cash")>=0)return "Cash is the default and a recorded decision. NO QUALIFYING OPPORTUNITY means stay there.";
 if(q.indexOf("proven")>=0||q.indexOf("trust")>=0)return "Nothing here is proven. Original engine failed validation (-28% vs +128.7%). GENESIS is paper-only until the prospective ledger says otherwise.";
 if(q.indexOf("sentinel")>=0)return "SENTINEL is a hard veto: data error, kill switch, stale, <60 bars, <50% coverage , drawdown (failed composite score is NOT a gate — IC~0) or position cap. GENESIS PRIME cannot override it.";
 return "Deterministic GENESIS guidance (not an LLM, no live data): current verdict is "+d.verdict+". Ask about why, cash, sentinel, or proven.";}
function show(tab){TABS.forEach(function(t){$("tab-"+t).classList.toggle("on",t===tab);});
 Array.prototype.forEach.call(document.querySelectorAll("nav button"),function(b){
  b.classList.toggle("on",b.textContent===tab);});window.scrollTo(0,0);}
document.addEventListener("DOMContentLoaded",function(){
 var nav=$("nav");TABS.forEach(function(t){var b=document.createElement("button");b.textContent=t;
  b.onclick=function(){show(t);};nav.appendChild(b);});
 ["c-sym","c-score","c-cov","c-bars","c-linked","c-stale"].forEach(function(id){
  $(id).addEventListener("input",function(){renderDecision();renderScan();});});
 $("v-cash").value=vault.cashCAD;$("v-monthly").value=vault.monthlyCAD;$("v-months").value=vault.months;
 $("v-save").onclick=function(){vault={cashCAD:+$("v-cash").value||0,monthlyCAD:+$("v-monthly").value||0,
  months:+$("v-months").value||12,maxPositionPct:25,maxDrawdownPct:15};
  store.set("vault",vault);renderVault();renderDecision();};
 $("kill").checked=control.killSwitch;
 $("kill").onchange=function(){control.killSwitch=$("kill").checked;store.set("control",control);renderDecision();};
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
 renderDecision();renderScan();renderVault();renderPaper();renderServices();show("HOME");
 if("serviceWorker" in navigator)navigator.serviceWorker.register("./sw.js").catch(function(){});
});
})();
