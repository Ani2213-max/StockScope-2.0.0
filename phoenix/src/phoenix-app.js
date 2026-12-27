/* ==== PHOENIX app layer — feature-flagged overlay. ?phoenix=0 disables. Base app untouched. ==== */
(function(){
if(/[?&]phoenix=0/.test(location.search))return;
var LS={get:function(k,d){try{var v=localStorage.getItem("phoenix."+k);return v?JSON.parse(v):d;}catch(e){return d;}},
        set:function(k,v){try{localStorage.setItem("phoenix."+k,JSON.stringify(v));}catch(e){}}};
var risk=Object.assign(phxRiskDefaults(),LS.get("risk",{}));
var paper=LS.get("paper",{cashCAD:1000,contributions:[],positions:[],version:PHOENIX_VERSION});
var ledger=LS.get("ledger",[]);
var theme=LS.get("theme","dark");
function esc(s){return String(s==null?"":s).replace(/[&<>"]/g,function(c){return{"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;"}[c];});}
function money(n){return "$"+Number(n||0).toFixed(2);}
var TABS=["GALAXY HOME","RADAR","PORTFOLIO","INTELLIGENCE","OMEGA","CHRONOS","CONTROL"];
var tab="GALAXY HOME";
var el=document.createElement("div");el.id="phoenix-root";el.dataset.theme=theme;
el.innerHTML='<button id="phx-fab" aria-label="Open PHOENIX experimental panel">PHOENIX · PAPER</button>'+
 '<section id="phx-panel" hidden role="dialog" aria-label="StockScope PHOENIX experimental">'+
 '<header><div><strong>StockScope PHOENIX</strong> <span class="phx-badge">EXPERIMENTAL / PAPER</span></div>'+
 '<div><button id="phx-theme">'+(theme==="dark"?"Light":"Dark")+'</button> <button id="phx-close">Close</button></div></header>'+
 '<p class="phx-banner">'+esc(PHOENIX_BANNER)+'</p>'+
 '<nav id="phx-nav">'+TABS.map(function(t){return '<button data-tab="'+t+'"'+(t===tab?' class="on"':"")+">"+t+"</button>";}).join("")+'</nav>'+
 '<main id="phx-main"></main></section>';
document.body.appendChild(el);
var panel=el.querySelector("#phx-panel"),main=el.querySelector("#phx-main");
function open(){panel.hidden=false;render();}
el.querySelector("#phx-fab").onclick=open;
el.querySelector("#phx-close").onclick=function(){panel.hidden=true;};
el.querySelector("#phx-theme").onclick=function(){theme=theme==="dark"?"light":"dark";el.dataset.theme=theme;LS.set("theme",theme);this.textContent=theme==="dark"?"Light":"Dark";};
el.querySelector("#phx-nav").onclick=function(e){var t=e.target.dataset&&e.target.dataset.tab;if(!t)return;tab=t;
  el.querySelectorAll("#phx-nav button").forEach(function(b){b.classList.toggle("on",b.dataset.tab===tab);});render();};
if(location.hash==="#phoenix")open();
function decisionCard(){
  var d=phxDecision({score:+((document.getElementById("phx-score")||{}).value||0),
    coverage:+((document.getElementById("phx-cov")||{}).value||0),
    bars:+((document.getElementById("phx-bars")||{}).value||0),risk:risk});
  return '<div class="phx-verdict"><div class="phx-vlabel">PHOENIX verdict (paper)</div><div class="phx-v">'+esc(d.verdict)+'</div>'+
   '<p>'+esc(d.reasons.join(" "))+'</p><p class="phx-note">'+esc(d.note)+'</p></div>'+
   '<details><summary>Agent votes (14, all UNTESTED)</summary>'+d.votes.map(function(v){
     return '<div class="phx-row"><b>'+esc(v.name)+'</b><span class="phx-stance">'+esc(v.stance)+'</span><small>'+esc(v.why)+'</small></div>';}).join("")+'</details>';}
function render(){
  var h="";
  if(tab==="GALAXY HOME"){
    h='<h2>Galaxy Home</h2><p class="phx-note">Verdict-first, honesty-first. The base app (Today, Discover, name/ticker search, feed, ULTRON guidance) is unchanged behind this panel — close PHOENIX to use it.</p>'+
    '<label>Symbol <input id="phx-sym" placeholder="AAPL / SHOP.TO" autocapitalize="characters"></label>'+
    '<label>Composite score (from base Research) <input id="phx-score" type="number" min="0" max="100" value="0"></label>'+
    '<label>Linked coverage % <input id="phx-cov" type="number" min="0" max="100" value="0"></label>'+
    '<label>Daily bars <input id="phx-bars" type="number" min="0" value="0"></label>'+
    '<button id="phx-eval" class="phx-primary">Evaluate (SENTINEL-gated)</button><div id="phx-decision">'+decisionCard()+'</div>'+
    '<button id="phx-ledger-add">Record prediction in immutable ledger</button>';
  }else if(tab==="RADAR"){
    h='<h2>Radar</h2><p>Discover (61 CA + 80 US, progressive) and name search live in the base app. PHOENIX rule: a scan hit is a <b>candidate for paper review only</b> — SENTINEL + coverage gates still apply, and most days the correct output is NO QUALIFYING OPPORTUNITY.</p>'+
    '<h3>Strategies & validation status</h3>'+PHOENIX_STRATEGIES.map(function(s){
      return '<div class="phx-row"><b>'+esc(s.name)+'</b><span class="phx-stance">'+esc(s.status)+'</span><small>'+esc(s.detail)+'</small></div>';}).join("");
  }else if(tab==="PORTFOLIO"){
    var v=phxVaultRealism({cashCAD:750,monthlyCAD:100,months:12,goalCAD:2000});
    h='<h2>Portfolio — VAULT profile & $500–$1,000 realism</h2><p>'+esc(v.note)+'</p>'+
    v.scenarios.map(function(s){return '<div class="phx-row"><b>'+esc(s.name)+'</b><span>'+money(s.valueCAD)+' CAD</span></div>';}).join("")+
    '<p class="phx-note">Example: $750 start + $100/mo × 12 = '+money(v.contributedCAD)+' contributed. Contributions, not picks, do the heavy lifting at this size.</p>'+
    '<h3>Paper-trading lab (CAD virtual, frozen '+esc(paper.version)+')</h3>'+
    '<p>Paper cash: <b>'+money(paper.cashCAD)+'</b> · positions: '+paper.positions.length+' · contributions logged: '+paper.contributions.length+'</p>'+
    '<label>Contribution CAD <input id="phx-contrib" type="number" min="0" value="100"></label><button id="phx-contrib-add">Add paper contribution</button>'+
    '<label>Symbol <input id="phx-p-sym" placeholder="SHOP.TO"></label><label>Price <input id="phx-p-price" type="number" step="0.01"></label>'+
    '<label>Whole shares <input id="phx-p-shares" type="number" min="1" value="1"></label>'+
    '<label>Currency <select id="phx-p-cur"><option>CAD</option><option>USD</option></select></label>'+
    '<label>Fee CAD <input id="phx-p-fee" type="number" step="0.01" value="0"></label>'+
    '<label>FX spread % <input id="phx-p-fxspread" type="number" step="0.1" value="1.5"></label>'+
    '<button id="phx-p-buy" class="phx-primary">Paper BUY (costs + FX included)</button><div id="phx-p-out"></div>'+
    paper.positions.map(function(p){return '<div class="phx-row"><b>'+esc(p.symbol)+'</b><span>'+p.shares+' sh · '+money(p.totalCAD)+' CAD</span><small>'+esc(p.ts)+'</small></div>';}).join("");
  }else if(tab==="INTELLIGENCE"){
    h='<h2>Intelligence — research & alternatives</h2><p>Base Research provides linked evidence (news, social, SEC insider/13D/G/8-K, XBRL) with coverage % and stale/rumor/denied labels. PHOENIX adds the alternatives frame:</p>'+
    ["Do nothing / hold cash (default, benchmark to beat)","Index benchmark hold (won validation by +128.7% vs -28%)","Paper candidate only after SENTINEL pass + ledger entry","Watchlist-only monitoring with a written invalidation trigger"].map(function(a){
      return '<div class="phx-row"><span>'+esc(a)+'</span></div>';}).join("")+
    '<p class="phx-note">Delayed relay data; filings beat headlines; 13F is quarterly-delayed context, never a trigger.</p>';
  }else if(tab==="OMEGA"){
    h='<h2>Omega — agents</h2><p class="phx-note">Deterministic rule agents, not AI traders. Every agent is UNTESTED; SENTINEL vetoes; OMEGA PRIME cannot override it.</p>'+
    PHOENIX_AGENTS.map(function(a){return '<div class="phx-row"><b>'+esc(a[0])+'</b><small>'+esc(a[1])+'</small><span class="phx-stance">UNTESTED</span></div>';}).join("");
  }else if(tab==="CHRONOS"){
    var ver=phxLedgerVerify(ledger),cc=phxChampionChallenger(ledger,{});
    h='<h2>Chronos — prediction ledger</h2><p>Entries: '+ledger.length+' · chain: '+(ver.ok?"VERIFIED":"BROKEN at "+ver.at+" ("+esc(ver.reason)+")")+' · frozen version '+PHOENIX_VERSION+'</p>'+
    '<p class="phx-note">'+esc(cc.note)+'</p>'+
    ledger.slice(-20).reverse().map(function(e){return '<div class="phx-row"><b>'+esc(e.symbol||"—")+'</b><span>'+esc(e.verdict)+'</span><small>'+esc(e.ts)+' · '+esc(e.engine)+' · #'+esc(e.hash)+'</small></div>';}).join("")+
    '<button id="phx-export">Export ledger JSON</button>';
  }else{ /* CONTROL */
    var online=navigator.onLine;
    h='<h2>Control — risk, data sources, safety</h2>'+
    '<label class="phx-check"><input type="checkbox" id="phx-kill" '+(risk.killSwitch?"checked":"")+'> Kill switch (SENTINEL vetoes everything)</label>'+
    '<label>Max position % <input id="phx-r-pos" type="number" value="'+risk.maxPositionPct+'"></label>'+
    '<label>Max paper drawdown % <input id="phx-r-dd" type="number" value="'+risk.maxDrawdownPct+'"></label>'+
    '<label>Risk per trade % <input id="phx-r-risk" type="number" step="0.1" value="'+risk.riskPerTradePct+'"></label>'+
    '<button id="phx-r-save" class="phx-primary">Save risk controls</button>'+
    '<h3>Data-source status</h3>'+
    [["Device connection",online?"Online":"Offline — cached shell + labelled stale data only"],
     ["Price/research","Yahoo/SEC/StockTwits via free CORS relays (rate-limited; cooldowns persisted by base app)"],
     ["Backend","NOT HOSTED (free/no-card route) — phoenix backend modules are local reference only"],
     ["Alerts","Email briefings replace closed-app push; no push without a server"],
     ["Storage","Phone localStorage only (paper, ledger, risk). Export from CHRONOS to back up."],
     ["Broker","None connected. Paper only. No real orders, ever, in PHOENIX."]]
     .map(function(r){return '<div class="phx-row"><b>'+esc(r[0])+'</b><small>'+esc(r[1])+'</small></div>';}).join("")+
    '<p class="phx-note">Disable PHOENIX anytime with ?phoenix=0. Rollback = previous live file; PHOENIX RC is not published to live.</p>';
  }
  main.innerHTML=h;wire();
}
function wire(){
  var q=function(id){return document.getElementById(id);};
  if(q("phx-eval"))q("phx-eval").onclick=function(){q("phx-decision").innerHTML=decisionCard();};
  if(q("phx-ledger-add"))q("phx-ledger-add").onclick=function(){
    var d=phxDecision({score:+q("phx-score").value,coverage:+q("phx-cov").value,bars:+q("phx-bars").value,risk:risk});
    ledger=phxLedgerAppend(ledger,{symbol:q("phx-sym").value,verdict:d.verdict,score:+q("phx-score").value,engine:"challenger"});
    LS.set("ledger",ledger);alert("Recorded in immutable ledger (#"+ledger[ledger.length-1].hash+"). Paper only.");};
  if(q("phx-contrib-add"))q("phx-contrib-add").onclick=function(){var a=+q("phx-contrib").value||0;
    paper.cashCAD+=a;paper.contributions.push({ts:new Date().toISOString(),amountCAD:a});LS.set("paper",paper);render();};
  if(q("phx-p-buy"))q("phx-p-buy").onclick=function(){
    var t=phxPaperTrade({cashCAD:paper.cashCAD,price:+q("phx-p-price").value,shares:+q("phx-p-shares").value,
      currency:q("phx-p-cur").value,feeCAD:+q("phx-p-fee").value,fxSpreadPct:+q("phx-p-fxspread").value});
    if(!t.ok){q("phx-p-out").innerHTML='<p class="phx-note">'+esc(t.reason)+'</p>';return;}
    paper.cashCAD=t.cashAfterCAD;paper.positions.push(Object.assign({symbol:q("phx-p-sym").value.toUpperCase(),ts:new Date().toISOString()},t));
    LS.set("paper",paper);render();};
  if(q("phx-r-save"))q("phx-r-save").onclick=function(){risk.killSwitch=q("phx-kill").checked;
    risk.maxPositionPct=+q("phx-r-pos").value;risk.maxDrawdownPct=+q("phx-r-dd").value;risk.riskPerTradePct=+q("phx-r-risk").value;
    LS.set("risk",risk);alert("Risk controls saved.");};
  if(q("phx-export"))q("phx-export").onclick=function(){
    var a=document.createElement("a");a.href=URL.createObjectURL(new Blob([JSON.stringify(ledger,null,2)],{type:"application/json"}));
    a.download="phoenix-ledger.json";a.click();};
}
})();
