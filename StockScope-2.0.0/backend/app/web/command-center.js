/* StockScope Command Center — live StockScope data, with explicit source/staleness labels. */
(() => {
  "use strict";
  const esc = v => String(v ?? "—").replace(/[&<>"']/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
  const num = (v,d=1) => v == null || !Number.isFinite(Number(v)) ? "—" : Number(v).toFixed(d);
  const pct = v => v == null || !Number.isFinite(Number(v)) ? "—" : (Number(v)>0?"+":"")+Number(v).toFixed(2)+"%";
  const money = (v,c="USD") => v == null || !Number.isFinite(Number(v)) ? "—" : new Intl.NumberFormat(undefined,{style:"currency",currency:c,maximumFractionDigits:2}).format(Number(v));
  const list = (v,n=6) => Array.isArray(v) ? v.slice(0,n) : [];
  const apiUrl = () => (localStorage.getItem("ss_api_url") || window.location.origin).replace(/\/$/,"");
  function headers(){
    const h={"X-Device-Id":localStorage.getItem("ss_device_id") || "local"};
    const key=localStorage.getItem("ss_api_key") || "";
    if(key){h["X-API-Key"]=key;h.Authorization="Bearer "+key;}
    return h;
  }
  const css = `
  #command-page{color:#e7f0ec;background:#0a0d0b;border:1px solid #244338;border-radius:18px;padding:16px;margin:12px 0;font-family:ui-monospace,SFMono-Regular,Menlo,monospace}
  #command-page *{box-sizing:border-box}.cc-head{display:flex;justify-content:space-between;align-items:center;gap:12px;flex-wrap:wrap}
  .cc-kicker,.cc-label{font-size:10px;letter-spacing:.13em;color:#8aa79a;text-transform:uppercase}.cc-title{font-size:clamp(22px,4vw,30px);margin:5px 0;color:#e7f0ec}
  .cc-tag{font-size:10px;letter-spacing:.08em;border:1px solid #52634f;padding:6px 9px;border-radius:6px;color:#d9c28c}
  .cc-controls{display:flex;gap:8px;flex-wrap:wrap;margin-top:14px}.cc-controls input{min-width:100px;flex:1;background:#111a15;color:#e7f0ec;border:1px solid #345341;border-radius:7px;padding:10px;font:inherit}
  .cc-controls button,.cc-ai button{background:#173b2b;color:#e7f0ec;border:1px solid #397453;border-radius:7px;padding:9px 13px;font:inherit;cursor:pointer}
  .cc-grid{display:grid;grid-template-columns:repeat(12,minmax(0,1fr));gap:10px;margin-top:14px}
  .cc-card{background:#101613;border:1px solid #244338;border-radius:10px;padding:13px;min-width:0}
  .cc-span-4{grid-column:span 4}.cc-span-6{grid-column:span 6}.cc-span-8{grid-column:span 8}.cc-span-12{grid-column:span 12}
  .cc-value{font-size:23px;font-weight:700;margin:8px 0;color:#e7f0ec;overflow-wrap:anywhere}.cc-muted{font-size:11px;color:#91a49a;line-height:1.55}
  .cc-green{color:#3ddc97}.cc-amber{color:#e6b35a}.cc-red{color:#ff8d83}
  .cc-table{width:100%;border-collapse:collapse;font-size:11px;table-layout:fixed}.cc-table td,.cc-table th{padding:7px 4px;border-bottom:1px solid #203329;text-align:left;overflow-wrap:anywhere}.cc-table th{color:#8aa79a;font-weight:500}
  .cc-agents{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:8px;margin-top:10px}
  .cc-agent{padding:9px;border:1px solid #29473a;border-radius:8px;background:#0c110e;min-width:0}.cc-agent strong{display:block;font-size:11px;margin:5px 0;overflow-wrap:anywhere}
  .cc-dot{display:inline-block;width:7px;height:7px;border-radius:50%;background:#3ddc97;margin-right:6px}.cc-dot.idle{background:#e6b35a}.cc-dot.error{background:#ff746b}
  .cc-list{margin:8px 0;padding-left:18px;font-size:11px;line-height:1.6}.cc-list li{margin:4px 0}.cc-row{display:flex;justify-content:space-between;gap:8px;padding:7px 0;border-bottom:1px solid #203329;font-size:11px}
  .cc-note{padding:9px;border:1px solid #4e482d;background:#17150e;border-radius:7px;color:#d8c58f;font-size:11px;line-height:1.5;margin-top:9px}
  .cc-status{font-size:11px;color:#9db1a5;margin-top:9px;min-height:16px}.cc-foot{border-top:1px solid #244338;margin-top:14px;padding-top:10px;display:flex;gap:12px;flex-wrap:wrap;font-size:10px;color:#8aa79a}
  .cc-ai textarea{width:100%;min-height:64px;margin:8px 0;background:#0c110e;color:#e7f0ec;border:1px solid #345341;border-radius:7px;padding:10px;font:inherit}.cc-chat{font-size:11px;line-height:1.6;white-space:pre-wrap;margin:8px 0}
  @media(max-width:700px){#command-page{padding:11px}.cc-span-4,.cc-span-6,.cc-span-8{grid-column:span 12}.cc-agents{grid-template-columns:repeat(2,minmax(0,1fr))}.cc-value{font-size:21px}}
  `;
  const style=document.createElement("style");style.textContent=css;document.head.appendChild(style);
  let snapshot=null, chat=[];
  function marketNow(){return document.querySelector(".market.active")?.dataset.market || "US";}
  function show(){
    const nav=document.querySelector(".tabs"),main=document.getElementById("main-view");
    if(!nav||!main||document.getElementById("command-page"))return;
    const btn=document.createElement("button");btn.className="tab";btn.dataset.ccTab="command";btn.textContent="Command Center";nav.appendChild(btn);
    const page=document.createElement("section");page.id="command-page";page.className="page";page.hidden=true;
    page.innerHTML='<div class="cc-head"><div><div class="cc-kicker">STOCKSCOPE / RESEARCH OPERATIONS</div><h2 class="cc-title">Command Center</h2><div class="cc-muted">StockScope data services · device-scoped portfolio and watchlist</div></div><span class="cc-tag" id="cc-feed-tag">NOT LOADED</span></div><form class="cc-controls" id="cc-load-form"><input id="cc-ticker" maxlength="20" value="AAPL" aria-label="Ticker symbol" placeholder="Ticker"><button type="submit">Refresh analysis</button></form><div class="cc-status" id="cc-status" role="status">Open Command Center to load a live StockScope snapshot.</div><div id="cc-content"></div>';
    main.appendChild(page);
    function open(){
      document.querySelectorAll("#main-view .page").forEach(p=>p.hidden=true);
      page.hidden=false;
      document.querySelectorAll(".tabs .tab").forEach(t=>t.classList.toggle("active",t===btn));
      if(!snapshot) load();
    }
    btn.addEventListener("click",open);
    page.addEventListener("submit",async e=>{
      if(e.target.id==="cc-load-form"){e.preventDefault();chat=[];await load(true);}
      if(e.target.id==="cc-ai-form"){e.preventDefault();await askAI();}
    });
    page.addEventListener("click",e=>{if(e.target.closest("[data-cc-refresh]"))load(true);});
  }
  function renderAgent(a){
    const status=a.status||"idle",label=status.toUpperCase().replaceAll("_"," ");
    return '<div class="cc-agent"><span class="cc-dot '+esc(status)+'"></span><span class="cc-muted">'+esc(label)+'</span><strong>'+esc(a.agent)+'</strong><div class="cc-muted">Confidence '+num((a.confidence||0)*100,0)+'% · '+esc(a.last_activity_at||"No run")+'</div>'+(a.error?'<div class="cc-note">'+esc(a.error.message)+'</div>':'')+'</div>';
  }
  function render(d){
    const s=d.signal||{},r=d.research||{},p=d.portfolio||{},peer=d.peer_lab||{},reg=d.regime||{},w=d.watchlist||{},o=d.orchestrator||{};
    const q=s.quote||{},cur=d.currency||"USD",tag=o.market_feed==="down"?"FEED UNAVAILABLE":(o.quote_delay_label||"DELAY STATUS UNKNOWN").toUpperCase();
    document.getElementById("cc-feed-tag").textContent=tag;
    const agentCards=list(o.agents).map(renderAgent).join("");
    const levels=[["Entry",s.entry],["Stop",s.stop],["Target 1",s.target],["Risk / reward",s.rr_ratio==null?null:s.rr_ratio+"R"]];
    const signalRows=levels.map(([k,v])=>'<tr><td>'+esc(k)+'</td><td>'+esc(typeof v==="number"?money(v,cur):v??"Unavailable")+'</td></tr>').join("");
    const totals=p.totals_by_currency||{};
    const portfolioTotals=Object.entries(totals).map(([c,v])=>'<div class="cc-row"><span>'+esc(c)+' holdings value</span><strong>'+money(v.market_value,c)+'</strong></div><div class="cc-row"><span>'+esc(c)+' unrealized P/L</span><strong class="'+(Number(v.unrealized_pl)>=0?"cc-green":"cc-red")+'">'+money(v.unrealized_pl,c)+' ('+pct(v.unrealized_pl_pct)+')</strong></div>').join("");
    const positions=list(p.positions,20).map(x=>'<tr><td>'+esc(x.symbol)+'<div class="cc-muted">'+esc(x.market)+'</div></td><td>'+num(x.quantity,3)+'</td><td>'+money(x.last_price,x.currency||"USD")+'</td><td class="'+(Number(x.unrealized_pl)>=0?"cc-green":"cc-red")+'">'+money(x.unrealized_pl,x.currency||"USD")+'</td></tr>').join("");
    const f=r.fundamentals_raw||r.fundamentals||{},fundKeys=[["P/E",f.pe],["Revenue growth",f.revenue_growth==null?null:pct(Number(f.revenue_growth)*((Math.abs(Number(f.revenue_growth))<=1.5)?100:1))],["ROE",f.roe==null?null:pct(Number(f.roe)*((Math.abs(Number(f.roe))<=1.5)?100:1))],["Free cash flow",f.fcf==null?null:num(f.fcf,0)],["Sector",f.sector]];
    const fundRows=fundKeys.map(([k,v])=>'<div class="cc-row"><span>'+esc(k)+'</span><strong>'+esc(v??"Unavailable")+'</strong></div>').join("");
    const news=list(r.news,5).map(n=>{let url="#";try{const u=new URL(n.url);if(["https:","http:"].includes(u.protocol))url=u.href;}catch(_){}return '<li><a href="'+esc(url)+'" target="_blank" rel="noopener noreferrer">'+esc(n.title||"Headline")+'</a><div class="cc-muted">'+esc(n.source||"Source unavailable")+' · '+esc(n.published_at||"Date unavailable")+'</div></li>';}).join("");
    const peerRows=list(peer.peers,6).map(x=>'<tr><td>'+esc(x.ticker)+'</td><td>'+num(x.pe,1)+'</td><td>'+pct(x.growth_pct)+'</td><td>'+num(x.signal_score,1)+'</td></tr>').join("");
    const breadth=reg.breadth;
    const macro=reg.macro?.fred||{};
    const macroRows=Object.entries(macro).slice(0,4).map(([k,v])=>'<div class="cc-row"><span>'+esc(k.replaceAll("_"," "))+'</span><strong>'+esc(v?.value==null?"—":num(v.value,2))+'</strong></div>').join("");
    const watchRows=list(w.items,12).map(x=>'<tr><td>'+esc(x.symbol)+'</td><td>'+esc(x.market)+'</td><td>'+money(x.quote?.price,x.quote?.currency|| (x.market==="CA"?"CAD":"USD"))+'</td><td>'+esc(x.verdict||"—")+'</td></tr>').join("");
    const alerts=list(w.alerts,8).map(x=>'<li>'+esc(x.symbol||x.ticker||"Alert")+' · '+esc(x.message||x.kind||x.condition||"Watchlist alert")+'</li>').join("");
    const fx=d.fx?.cad_per_usd;
    document.getElementById("cc-content").innerHTML=
      '<div class="cc-grid">'+
      '<section class="cc-card cc-span-8"><div class="cc-label">Live data workers · '+esc(o.environment||"unknown")+'</div><div class="cc-agents">'+agentCards+'</div><div class="cc-foot">Snapshot '+esc(d.generated_at)+' · '+num(o.data_latency_ms,0)+' ms · '+(o.data_stale?"Some inputs may be stale":"No stale flag reported")+'</div></section>'+
      '<section class="cc-card cc-span-4"><div class="cc-label">Signal · '+esc(s.ticker||d.ticker)+'</div><div class="cc-value '+(s.direction==="long"?"cc-green":"")+'">'+esc(s.verdict||"Unavailable")+' · '+(s.score==null?"—":num(s.score,1)+"/100")+'</div><div class="cc-muted">'+esc(s.direction||"neutral").toUpperCase()+' · '+esc(s.timeframe||"Timeframe unavailable")+' · '+esc(cur)+'</div><div class="cc-muted">Price '+money(q.price,cur)+' · '+esc(q.delay_label||"Delay not reported")+'</div><table class="cc-table">'+signalRows+'</table><p class="cc-muted">'+esc(s.reasoning||"No validated signal summary available.")+'</p></section>'+
      '<section class="cc-card cc-span-6"><div class="cc-label">Portfolio monitor · actual saved positions</div>'+(positions?'<div class="cc-row"><span>Priced holdings · USD equivalent</span><strong>'+money(p.total_usd,"USD")+'</strong></div><div class="cc-muted">'+esc(p.portfolio_scope||"Saved StockScope positions")+'</div>'+portfolioTotals+'<table class="cc-table"><thead><tr><th>Holding</th><th>Qty</th><th>Last</th><th>P/L</th></tr></thead><tbody>'+positions+'</tbody></table>':'<div class="cc-note">No saved holdings found. Add positions in StockScope Portfolio. No demo balance is substituted.</div>')+'<p class="cc-muted">'+esc(p.notes?.join(" ")||"Cash and brokerage balances are not connected.")+'</p></section>'+
      '<section class="cc-card cc-span-6"><div class="cc-label">Research · '+esc(r.name||r.ticker||"Selected stock")+'</div><p class="cc-muted">'+esc(r.summary||"No research summary available.")+'</p>'+fundRows+'<div class="cc-label" style="margin-top:10px">Potential catalysts from provider headlines</div><ul class="cc-list">'+(news||'<li>No current headlines returned.</li>')+'</ul><div class="cc-label">Key risks</div><ul class="cc-list">'+list(r.risks,5).map(x=>'<li>'+esc(x)+'</li>').join("")+'</ul><div class="cc-muted">Sentiment: '+esc(r.sentiment?.label||"Unavailable")+' · '+num(r.sentiment?.score,0)+'/100</div></section>'+
      '<section class="cc-card cc-span-6"><div class="cc-label">Peer lab · provider-backed comparables</div><div class="cc-muted">'+esc(peer.insight||"Peer comparison unavailable.")+'</div><table class="cc-table"><thead><tr><th>Ticker</th><th>P/E</th><th>Growth</th><th>Score</th></tr></thead><tbody><tr><td>'+esc(peer.target?.ticker||d.ticker)+'</td><td>'+num(peer.target?.pe,1)+'</td><td>'+pct(peer.target?.growth_pct)+'</td><td>'+num(peer.target?.signal_score,1)+'</td></tr>'+peerRows+'</tbody></table><p class="cc-muted">Missing peer scores remain blank until a matching StockScope analysis snapshot exists.</p></section>'+
      '<section class="cc-card cc-span-6"><div class="cc-label">Market regime · macro and breadth</div><div class="cc-value">'+esc(reg.current_regime||"unknown").toUpperCase()+'</div><div class="cc-muted">VIX '+num(reg.vix,1)+' · Volatility '+esc(reg.volatility||"unknown")+' · '+esc(reg.notes||"")+'</div>'+(breadth?'<div class="cc-row"><span>Sector ETFs above 50-day</span><strong>'+num(breadth.pct,1)+'%</strong></div>':'')+macroRows+'<div class="cc-muted">FX USD/CAD: '+(fx?num(fx,4)+" CAD per USD":"Unavailable")+'</div></section>'+
      '<section class="cc-card cc-span-6"><div class="cc-label">Device watchlist · '+num(w.count,0)+' symbols</div>'+(watchRows?'<table class="cc-table"><thead><tr><th>Ticker</th><th>Market</th><th>Quote</th><th>Verdict</th></tr></thead><tbody>'+watchRows+'</tbody></table>':'<div class="cc-note">Your saved watchlist is empty for this device.</div>')+'<ul class="cc-list">'+(alerts||'<li>No saved alerts are currently triggered or configured.</li>')+'</ul></section>'+
      '<section class="cc-card cc-span-12 cc-ai"><div class="cc-label">StockScope AI research copilot · '+(d.ai_available?"configured":"not configured")+'</div><div class="cc-muted">Ask NVIDIA Nemotron/Gemini about the selected stock. The chat receives this snapshot as context and must distinguish sourced facts from interpretation.</div><div id="cc-chat-log">'+chat.map(m=>'<div class="cc-chat"><strong>'+esc(m.role==="user"?"You":"StockScope AI")+'</strong><br>'+esc(m.content)+'</div>').join("")+'</div><form id="cc-ai-form"><textarea id="cc-ai-prompt" maxlength="2400" placeholder="Explain the bull and bear case using the data above…"></textarea><button type="submit">Ask AI</button></form></section>'+
      '</div><div class="cc-foot"><span>DATA: '+esc(o.market_feed||"unknown").toUpperCase()+'</span><span>RISK ENGINE: '+esc(o.risk_engine||"unknown").toUpperCase()+'</span><span>FX RATE SHOWN ONLY WHEN QUOTED</span><span>NO BROKERAGE CONNECTION</span></div>';
  }
  async function load(refresh=false){
    const status=document.getElementById("cc-status"),ticker=document.getElementById("cc-ticker");
    if(!status)return;
    const market=marketNow();let symbol=(ticker?.value||"").trim().toUpperCase()||(market==="CA"?"RY":"AAPL");if(market==="CA"&&symbol==="AAPL")symbol="RY";if(market==="US"&&symbol==="RY")symbol="AAPL";
    if(ticker) ticker.value=symbol;
    status.textContent="Loading provider-backed analysis, portfolio and watchlist…";
    try{
      const url=apiUrl()+"/api/command-center?market="+encodeURIComponent(market)+"&ticker="+encodeURIComponent(symbol)+(refresh?"&refresh=true":"");
      const response=await fetch(url,{headers:headers(),cache:"no-store"});
      const body=await response.json().catch(()=>({detail:"Server returned invalid JSON."}));
      if(!response.ok)throw new Error(body.detail||"Command Center request failed ("+response.status+")");
      snapshot=body;render(body);
      status.textContent="Snapshot loaded · "+new Date(body.generated_at).toLocaleString()+" · "+(body.orchestrator?.data_stale?"stale inputs flagged":"check provider timestamps below");
    }catch(e){status.textContent="Could not load Command Center: "+e.message;document.getElementById("cc-content").innerHTML='<div class="cc-note">Check the StockScope API connection and retry. No mock values are displayed as a fallback.</div>';}
  }
  async function askAI(){
    const prompt=document.getElementById("cc-ai-prompt"),value=(prompt?.value||"").trim();
    if(!value||!snapshot)return;
    chat.push({role:"user",content:value});prompt.value="";
    const log=document.getElementById("cc-chat-log");if(log)log.innerHTML=chat.map(m=>'<div class="cc-chat"><strong>'+esc(m.role==="user"?"You":"StockScope AI")+'</strong><br>'+esc(m.content)+'</div>').join("");
    try{
      const response=await fetch(apiUrl()+"/api/chat/stock",{method:"POST",headers:{...headers(),"Content-Type":"application/json"},body:JSON.stringify({symbol:snapshot.ticker,market:snapshot.market,messages:chat.slice(-12),stock_context:snapshot.ai_context})});
      const body=await response.json().catch(()=>({detail:"AI service returned invalid JSON."}));
      if(!response.ok)throw new Error(body.detail||"AI request failed ("+response.status+")");
      chat.push({role:"assistant",content:body.reply||"The AI returned an empty response."});
    }catch(e){chat.push({role:"assistant",content:"AI request failed: "+e.message});}
    if(snapshot)render(snapshot);
  }
  if(document.readyState==="loading")document.addEventListener("DOMContentLoaded",show);else show();
})();