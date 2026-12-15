(() => {
  "use strict";
  const $ = (id) => document.getElementById(id);
  const store = {
    get url(){ return localStorage.getItem("ss_api_url") || ""; },
    get key(){ return localStorage.getItem("ss_api_key") || ""; },
    get device(){
      let id = localStorage.getItem("ss_device_id");
      if (!id) { id = (crypto.randomUUID ? crypto.randomUUID() : "device-" + Math.random().toString(36).slice(2) + Date.now().toString(36)).replace(/[^A-Za-z0-9_-]/g,"").slice(0,64); localStorage.setItem("ss_device_id", id); }
      return id;
    }
  };
  const state = { market:"US", tab:"home", connected:false, busy:false, currentSymbol:null, watchAdded:false, chartRows:[], chartRange:"6M" };
  const currency = () => state.market === "CA" ? "CAD" : "USD";
  const money = (v, cur=currency()) => v == null || !Number.isFinite(Number(v)) ? "—" : new Intl.NumberFormat(undefined,{style:"currency",currency:cur,maximumFractionDigits:2}).format(Number(v));
  const number = (v,d=1) => v == null || !Number.isFinite(Number(v)) ? "—" : Number(v).toFixed(d);
  const pct = (v) => v == null || !Number.isFinite(Number(v)) ? "—" : (Number(v)>0?"+":"")+Number(v).toFixed(2)+"%";
  const esc = (s) => String(s ?? "").replace(/[&<>"']/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
  const symbolButton = (s,n="") => `<button data-symbol="${esc(s)}" data-name="${esc(n)}"><span class="ticker">${esc(s)}</span><span class="stock-name">${esc(n)}</span></button>`;
  const verdictClass = (v) => /buy/i.test(v||"") ? "buy" : /avoid|sell/i.test(v||"") ? "avoid" : "hold";
  const priceTone = (v) => Number(v)>0 ? "positive" : Number(v)<0 ? "negative" : "";
  function status(message="", type="") { $("status").textContent=message; $("status").className="status "+type; }
  function showPage(tab) {
    state.tab=tab;
    ["home","picks","watchlist","search","detail"].forEach(id => $(id+"-page").hidden = id !== tab);
    document.querySelectorAll(".tab").forEach(b=>b.classList.toggle("active",b.dataset.tab===tab));
  }
  function headers() {
    const h={"X-Device-Id":store.device};
    if(store.key) { h["X-API-Key"]=store.key; h.Authorization="Bearer "+store.key; }
    return h;
  }
  async function request(path, options={}) {
    if(!store.url) throw new Error("Add your backend URL in Settings first.");
    let last;
    for(let attempt=0;attempt<2;attempt++){
      const controller=new AbortController();
      const timer=setTimeout(()=>controller.abort(),65000);
      try{
        const response=await fetch(store.url.replace(/\/$/,"")+path,{...options,headers:{...headers(),...(options.headers||{})},signal:controller.signal,cache:"no-store"});
        const body=await response.json().catch(()=>({detail:"The server returned an unreadable response."}));
        if(!response.ok){
          const msg=body.detail||body.message||("Request failed ("+response.status+")");
          if([502,503,504,429].includes(response.status)&&attempt===0){last=new Error(msg);await new Promise(r=>setTimeout(r,1200));continue;}
          if(response.status===401) throw new Error("API key rejected. Check the key in Settings → Render environment variables.");
          throw new Error(msg);
        }
        return body;
      }catch(e){
        last=e.name==="AbortError"?new Error("The server took over 65 seconds to respond. A free Render service may be waking up; tap Retry."):e;
        if(attempt===0 && (e.name==="AbortError" || e instanceof TypeError)){await new Promise(r=>setTimeout(r,1600));continue;}
        throw last;
      }finally{clearTimeout(timer);}
    }
    throw last||new Error("Could not reach StockScope.");
  }
  async function connect(){
    const url=$("api-url").value.trim().replace(/\/$/,"");
    const key=$("api-key").value.trim();
    if(!/^https:\/\//i.test(url)) throw new Error("Enter the full HTTPS Render URL.");
    localStorage.setItem("ss_api_url",url); localStorage.setItem("ss_api_key",key);
    const health=await request("/api/health");
    if(health.status!=="ok") throw new Error("StockScope backend is not healthy yet.");
    await request("/api/config");
    state.connected=true;
    $("connection").textContent="Connected · v"+(health.version||"");
    $("connection").classList.add("ok");
    $("welcome").hidden=true; $("main-view").hidden=false;
    $("settings-dialog").close();
    await loadTab("home");
  }
  function openSettings(){ $("api-url").value=store.url || window.location.origin; $("api-key").value=store.key; $("settings-dialog").showModal(); }
  async function loadTab(tab){
    if(!state.connected)return;
    showPage(tab); status("Loading "+(tab==="picks"?"daily picks":tab)+"…");
    try{
      if(tab==="home") await loadHome();
      if(tab==="picks") await loadPicks();
      if(tab==="watchlist") await loadWatchlist();
      if(tab==="search") renderSearch();
      status("");
    }catch(e){status(e.message+" Use Retry to try again.", "error"); renderRetry(tab);}
  }
  function renderRetry(tab){const page=$(tab+"-page");if(page)page.insertAdjacentHTML("afterbegin",'<div class="card"><p class="muted">Data could not be loaded.</p><button class="primary" data-retry="'+tab+'">Retry</button></div>');}
  function stockRows(rows){
    if(!rows?.length)return '<div class="card muted">No saved research yet. Search for a ticker to analyse it.</div>';
    return '<div class="list">'+rows.map(x=>'<div class="stock-row">'+symbolButton(x.symbol,x.name||x.sector||"")+'<div class="price"><div>'+money(x.price??x.quote?.price,x.currency||currency())+'</div><div class="'+priceTone(x.change_pct??x.quote?.change_pct)+' small">'+pct(x.change_pct??x.quote?.change_pct)+'</div><div class="pill '+verdictClass(x.verdict)+'">'+esc(x.verdict||"Research")+'</div></div></div>').join("")+'</div>';
  }
  async function loadHome(){
    const d=await request("/api/home?market="+state.market);
    const indices=(d.indices||[]).map(x=>'<div class="card"><div class="small">'+esc(x.label||x.symbol)+'</div><div class="metric">'+money(x.price,x.currency||currency())+'</div><div class="'+priceTone(x.change_pct)+' small">'+pct(x.change_pct)+'</div><div class="small">'+esc(x.delay_label||"Data status unavailable")+'</div></div>').join("");
    const opps=stockRows(d.top_opportunities||[]);
    const sentiment=d.market_sentiment||{};
    $("home-page").innerHTML='<div class="section-head"><div><p class="eyebrow">MARKET SNAPSHOT</p><h2>Good research starts here.</h2><p class="muted">Updated '+esc(d.generated_at_utc?new Date(d.generated_at_utc).toLocaleString():"just now")+'</p></div><button class="secondary" data-retry="home">Refresh</button></div><div class="grid">'+(indices||'<div class="card">Index data unavailable</div>')+'</div><div class="section-head"><h2>Market conditions</h2><span class="pill">'+esc(sentiment.regime||"Unknown")+'</span></div><div class="card"><div class="row"><span class="muted">VIX</span><strong>'+number(sentiment.vix,2)+'</strong></div><p class="muted">'+esc(sentiment.risk_note||"Market context is indicative, not a forecast.")+'</p></div><div class="section-head"><h2>Top opportunities</h2><button class="secondary" data-tab="picks">Daily picks</button></div>'+opps+'<div class="section-head"><h2>Market news</h2></div>'+((d.news||[]).length?'<div class="list">'+d.news.slice(0,5).map(n=>'<a class="stock-row" href="'+esc(n.url||"#")+'" target="_blank" rel="noopener"><span><strong>'+esc(n.title)+'</strong><span class="stock-name">'+esc(n.source||"News")+'</span></span><span>↗</span></a>').join("")+'</div>':'<div class="card muted">No news feed available right now.</div>');
    $("updated-at").textContent="Updated "+new Date().toLocaleTimeString();
  }
  async function loadPicks(){
    const d=await request("/api/daily-picks?market="+state.market);
    const date=new Date().toLocaleDateString(undefined,{month:"long",day:"numeric",year:"numeric"});
    $("picks-page").innerHTML='<div class="section-head"><div><p class="eyebrow">RESEARCH SHORTLIST</p><h2>Daily Picks — '+esc(date)+'</h2><p class="muted">'+esc(d.status==="fresh"?"Latest scheduled scan":"Using cached analysis; scheduled scan is not fresh")+'</p></div><button class="secondary" data-retry="picks">Refresh</button></div><div class="card muted">'+esc(d.note||"Signals are research candidates, not instructions to trade.")+'</div><div class="section-head"><h2>Buy candidates</h2><span class="pill">'+(d.picks||[]).length+' stocks</span></div>'+stockRows(d.picks||[])+'<div class="section-head"><h2>Watch / Hold</h2></div>'+stockRows(d.watch||[])+'<div class="section-head"><h2>Removed from picks</h2></div>'+stockRows(d.removed||[]);
  }
  async function loadWatchlist(){
    const d=await request("/api/watchlist?market="+state.market+"&quotes=true");
    $("watchlist-page").innerHTML='<div class="section-head"><div><p class="eyebrow">YOUR TRACKED STOCKS</p><h2>Watchlist</h2></div><button class="secondary" data-retry="watchlist">Refresh</button></div>'+stockRows(d.items||[]);
  }
  function renderSearch(){
    $("search-page").innerHTML='<p class="eyebrow">STOCK RESEARCH</p><h2>Research a ticker</h2><p class="muted">Enter a US or Canadian ticker. Canadian listings use the CA market setting.</p><form id="search-form" class="searchbar"><input id="ticker" maxlength="20" autocapitalize="characters" placeholder="e.g. NVDA or SHOP" required><button class="primary">Analyse</button></form><div class="muted">Data can be delayed or unavailable. StockScope scores are rule-based research signals, not probabilities of profit.</div>';
  }

  function renderChart(rows, range=state.chartRange){
    const counts={"1M":22,"3M":66,"6M":130,"1Y":260,"2Y":520};
    const valid=(rows||[]).filter(p=>Number.isFinite(Number(p.close))&&Number(p.close)>0).slice(-(counts[range]||130));
    if(valid.length<2)return '<div class="card muted">Price history is not available for this chart yet.</div>';
    const prices=valid.map(p=>Number(p.close));
    const min=Math.min(...prices),max=Math.max(...prices),span=max-min||Math.max(1,max*.01);
    const x=i=>20+i*680/(valid.length-1), y=v=>190-(Number(v)-min)/span*160;
    const pathFor=key=>{let started=false;return valid.map((p,i)=>{const v=Number(p[key]);if(!Number.isFinite(v)||v<=0)return "";const part=(started?"L":"M")+x(i).toFixed(1)+" "+y(v).toFixed(1);started=true;return part;}).filter(Boolean).join(" ");};
    const line=pathFor("close"),sma20=pathFor("sma20"),sma50=pathFor("sma50");
    const last=valid[valid.length-1],first=valid[0],change=(Number(last.close)/Number(first.close)-1)*100;
    return '<div class="card chart-card"><div class="chart-toolbar"><div><strong>'+money(last.close)+'</strong><span class="small '+priceTone(change)+'">'+pct(change)+' in '+range+'</span></div><div class="chart-ranges">'+["1M","3M","6M","1Y","2Y"].map(r=>'<button class="chart-range '+(r===range?"active":"")+'" data-chart-range="'+r+'">'+r+'</button>').join("")+'</div></div><svg class="price-chart" viewBox="0 0 720 220" role="img" aria-label="Historical closing price chart"><line x1="20" y1="30" x2="700" y2="30" class="chart-grid"/><line x1="20" y1="110" x2="700" y2="110" class="chart-grid"/><line x1="20" y1="190" x2="700" y2="190" class="chart-grid"/><path d="'+line+'" class="chart-line"/>'+(sma20?'<path d="'+sma20+'" class="chart-sma20"/>':"")+(sma50?'<path d="'+sma50+'" class="chart-sma50"/>':"")+'</svg><div class="chart-legend"><span><i class="legend-price"></i> Close</span><span><i class="legend-sma20"></i> SMA 20</span><span><i class="legend-sma50"></i> SMA 50</span><span class="small">'+esc(first.date||"")+' — '+esc(last.date||"")+'</span></div></div>';
  }
  function setWatchButton(button, added){
    if(!button)return;
    button.disabled=false;
    button.textContent=added?"✓ Added":"＋ Watchlist";
    button.classList.toggle("watch-added",added);
    button.setAttribute("aria-pressed",String(added));
  }

  async function loadDetail(symbol){
    state.currentSymbol=symbol.toUpperCase();showPage("detail");status("Analysing "+state.currentSymbol+"… This can take a little while.");
    $("detail-page").innerHTML='<div class="skeleton"></div><div class="skeleton" style="margin-top:12px"></div>';
    try{
      const d=await request("/api/analysis/"+encodeURIComponent(state.currentSymbol)+"?market="+state.market);
      const q=d.quote||{},ind=d.indicators||{},fund=d.fundamentals||{};
      state.chartRows=Array.isArray(d.chart)?d.chart:[];
      try{const wl=await request("/api/watchlist?market="+state.market);state.watchAdded=(wl.items||[]).some(x=>x.symbol===state.currentSymbol||x.symbol===d.symbol);}catch(_){state.watchAdded=false;}
      const evidence=(d.evidence||[]).slice(0,8).map(e=>'<div class="stock-row"><div><strong>'+esc(e.category||"Evidence")+'</strong><p class="muted">'+esc(e.text||"")+'</p></div></div>').join("");
      const indicators=Object.entries(ind).filter(([,v])=>v!==null&&typeof v!=="object").slice(0,18).map(([k,v])=>'<div class="row"><span class="muted">'+esc(k.replaceAll("_"," "))+'</span><strong>'+esc(typeof v==="number"?number(v,2):v)+'</strong></div>').join("");
      const fundamentals=Object.entries(fund).filter(([,v])=>v!==null&&typeof v!=="object").slice(0,16).map(([k,v])=>'<div class="row"><span class="muted">'+esc(k.replaceAll("_"," "))+'</span><strong>'+esc(typeof v==="number"?number(v,2):v)+'</strong></div>').join("");
      $("detail-page").innerHTML='<div class="section-head"><div><button class="secondary" data-tab="search">← Research</button><p class="eyebrow" style="margin-top:18px">'+esc(d.market||state.market)+' LISTING</p><h2>'+esc(d.name||d.symbol)+' · '+esc(d.symbol)+'</h2></div><button class="secondary" id="add-watch" aria-pressed="'+(state.watchAdded?'true':'false')+'" class="'+(state.watchAdded?'secondary watch-added':'secondary')+'">'+(state.watchAdded?'✓ Added':'＋ Watchlist')+'</button></div><div class="detail-columns"><div class="card"><div class="small">Last price · '+esc(q.delay_label||"Data status unknown")+'</div><div class="metric">'+money(q.price??d.price,d.currency||currency())+'</div><p class="'+priceTone(q.change_pct)+'">'+pct(q.change_pct)+' today</p><p class="small">Provider: '+esc(q.provider||"—")+' · '+esc(q.as_of_utc||"Timestamp unavailable")+'</p></div><div class="card"><div class="small">StockScope research score</div><div class="detail-score">'+number(d.score,1)+'</div><span class="pill '+verdictClass(d.verdict)+'">'+esc(d.verdict||"Unavailable")+'</span><p class="small">Confidence: '+number(d.confidence,1)+' · Risk: '+esc(d.risk_level||"—")+'</p></div></div><div class="section-head"><h2>Price chart</h2></div>'+renderChart(state.chartRows,state.chartRange)+'<div class="section-head"><h2>Research summary</h2></div><div class="card"><p>'+esc(d.summary||"No summary returned.")+'</p><p class="muted">'+esc(d.verdict_note||"")+'</p></div><div class="section-head"><h2>Evidence</h2></div><div class="list">'+(evidence||'<div class="card muted">No evidence items returned.</div>')+'</div><div class="detail-columns" style="margin-top:14px"><div class="card"><h3>Technical indicators</h3>'+indicators+'</div><div class="card"><h3>Fundamentals</h3>'+fundamentals+'</div></div><p class="hint">'+esc(d.disclaimer||"Educational research only. Not personalized financial advice.")+'</p>';
      status("");
    }catch(e){$("detail-page").innerHTML='<div class="card"><h2>Could not load '+esc(state.currentSymbol)+'</h2><p class="muted">'+esc(e.message)+'</p><button class="primary" data-retry-detail="'+esc(state.currentSymbol)+'">Retry analysis</button></div>';status(e.message,"error");}
  }
  document.addEventListener("click",async e=>{
    const watch=e.target.closest("#add-watch");
    if(watch){
      watch.disabled=true;
      try{
        if(state.watchAdded){
          const result=await request("/api/watchlist/"+state.market+"/"+encodeURIComponent(state.currentSymbol),{method:"DELETE"});
          if(!result.deleted)throw new Error("The stock was not found in your watchlist.");
          state.watchAdded=false;status(state.currentSymbol+" removed from your watchlist.","success");
        }else{
          await request("/api/watchlist",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({symbol:state.currentSymbol,market:state.market})});
          state.watchAdded=true;status(state.currentSymbol+" added to your watchlist.","success");
        }
        setWatchButton(watch,state.watchAdded);
      }catch(err){setWatchButton(watch,state.watchAdded);status(err.message,"error");}
      return;
    }
    const chartRange=e.target.closest("[data-chart-range]");
    if(chartRange){
      state.chartRange=chartRange.dataset.chartRange;
      const chart=chartRange.closest(".chart-card");
      if(chart)chart.outerHTML=renderChart(state.chartRows,state.chartRange);
      return;
    }
    const tab=e.target.closest("[data-tab]");if(tab){if(tab.dataset.tab==="detail")return;await loadTab(tab.dataset.tab);return;}
    const market=e.target.closest("[data-market]");if(market){state.market=market.dataset.market;document.querySelectorAll(".market").forEach(b=>b.classList.toggle("active",b===market));await loadTab(state.tab==="detail"?"home":state.tab);return;}
    const sym=e.target.closest("[data-symbol]");if(sym){await loadDetail(sym.dataset.symbol);return;}
    const retry=e.target.closest("[data-retry]");if(retry){await loadTab(retry.dataset.retry);return;}
    const retryDetail=e.target.closest("[data-retry-detail]");if(retryDetail){await loadDetail(retryDetail.dataset.retryDetail);return;}
  });
  document.addEventListener("submit",async e=>{if(e.target.id==="search-form"){e.preventDefault();const s=$("ticker").value.trim().toUpperCase();if(s)await loadDetail(s);}});
  $("settings-open").addEventListener("click",openSettings);$("connect-open").addEventListener("click",openSettings);
  $("save-settings").addEventListener("click",async()=>{status("Connecting to your backend…");try{await connect();}catch(e){status(e.message,"error");}});
  $("disconnect").addEventListener("click",()=>{localStorage.removeItem("ss_api_url");localStorage.removeItem("ss_api_key");state.connected=false;$("settings-dialog").close();$("main-view").hidden=true;$("welcome").hidden=false;$("connection").textContent="Not connected";$("connection").classList.remove("ok");status("Disconnected.");});
  if("serviceWorker" in navigator) window.addEventListener("load",()=>navigator.serviceWorker.register("./sw.js").catch(()=>{}));
  if(store.url){$("api-url").value=store.url;$("api-key").value=store.key;connect().catch(e=>{status(e.message,"error");$("welcome").hidden=false;$("main-view").hidden=true;});}
})();