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
  const state = { market:"US", tab:"home", connected:false, busy:false, currentSymbol:null, watchAdded:false, chartRows:[], chartRange:"6M", analysis:null, aiAvailable:false, aiProvider:null, chatMessages:[], chatBusy:false, picksSort:"confidence", picksData:null };
  const watchlistKey = market => "ss_watchlist_" + String(market || "US").toUpperCase();
  function localWatchlist(market) {
    try {
      const items=JSON.parse(localStorage.getItem(watchlistKey(market))||"[]");
      return Array.isArray(items)?items.filter(x=>x&&x.symbol).map(x=>({...x,symbol:String(x.symbol).toUpperCase(),market:String(x.market||market).toUpperCase()})):[];
    } catch (_) { return []; }
  }
  function saveLocalWatchlist(market, items) {
    localStorage.setItem(watchlistKey(market),JSON.stringify(items));
  }
  function mergeWatchlists(localItems, serverItems, market) {
    const merged=new Map();
    for(const item of [...localItems,...(serverItems||[])]) {
      const symbol=String(item.symbol||"").toUpperCase();
      if(symbol) merged.set(symbol,{...(merged.get(symbol)||{}),...item,symbol,market:String(item.market||market).toUpperCase()});
    }
    return [...merged.values()];
  }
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
    ["home","picks","watchlist","search","detail","command"].forEach(id => { const page=$(id+"-page"); if(page) page.hidden = id !== tab; });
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
    const config=await request("/api/config"); state.aiProvider=config.providers?.nvidia_nim==="configured"?"NVIDIA Nemotron":(config.providers?.gemini==="configured"?"Google Gemini":null); state.aiAvailable=!!state.aiProvider;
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
  function renderPicks(d){
    if(!d)return;
    const date=d.daily_date_utc?new Date(d.daily_date_utc+"T00:00:00Z").toLocaleDateString(undefined,{month:"long",day:"numeric",year:"numeric",timeZone:"UTC"}):new Date().toLocaleDateString(undefined,{month:"long",day:"numeric",year:"numeric"});
    const picks=[...(Array.isArray(d.picks)?d.picks:[])];
    const priceOf=x=>Number(x.price??x.quote?.price);
    const confidenceOf=x=>Number(x.confidence);
    if(state.picksSort==="price")picks.sort((a,b)=>{const ap=priceOf(a),bp=priceOf(b);const av=Number.isFinite(ap)&&ap>0?ap:Infinity,bv=Number.isFinite(bp)&&bp>0?bp:Infinity;return av-bv;});
    else picks.sort((a,b)=>{const ac=confidenceOf(a),bc=confidenceOf(b);return (Number.isFinite(bc)?bc:-Infinity)-(Number.isFinite(ac)?ac:-Infinity);});
    const scanRunning=d.status==="scanning";
    const sortControl='<label class="picks-sort-label" for="picks-sort">Sort buy candidates</label><select id="picks-sort" class="picks-sort"><option value="confidence"'+(state.picksSort==="confidence"?' selected':'')+'>Highest confidence first</option><option value="price"'+(state.picksSort==="price"?' selected':'')+'>Lowest share price first</option></select>';
    $("picks-page").innerHTML='<div class="section-head"><div><p class="eyebrow">RESEARCH SHORTLIST</p><h2>Daily Picks — '+esc(date)+'</h2><p class="muted">'+esc(scanRunning?"Market scan is running":d.status==="fresh"?"Latest scheduled scan":"Using cached analysis; scheduled scan is not fresh")+'</p></div><button class="secondary" data-retry="picks">Refresh</button></div><div class="card muted">'+esc(d.note||"Signals are research candidates, not instructions to trade.")+(scanRunning?' Tap Refresh in about a minute to check results.':'')+'</div><div class="picks-sort-row">'+sortControl+'</div><p class="small">Confidence is StockScope\'s research confidence score, not a measured historical win rate or probability of profit. Stocks without a valid price/confidence are placed last.</p><div class="section-head"><h2>Buy candidates</h2><span class="pill">'+picks.length+' stocks</span></div>'+stockRows(picks)+'<div class="section-head"><h2>Watch / Hold</h2></div>'+stockRows(d.watch||[])+'<div class="section-head"><h2>Removed from picks</h2></div>'+stockRows(d.removed||[]);
  }
  async function loadPicks(){
    const d=await request("/api/daily-picks?market="+state.market);
    state.picksData=d;
    renderPicks(d);
  }
  async function loadWatchlist(){
    const local=localWatchlist(state.market);
    let serverItems=[], syncNote="";
    try {
      const d=await request("/api/watchlist?market="+state.market+"&quotes=true");
      serverItems=d.items||[];
    } catch (_) {
      syncNote='<p class="small muted">Showing this device\'s saved watchlist. Cloud sync is temporarily unavailable.</p>';
    }
    const items=mergeWatchlists(local,serverItems,state.market);
    saveLocalWatchlist(state.market,items);
    $("watchlist-page").innerHTML='<div class="section-head"><div><p class="eyebrow">YOUR TRACKED STOCKS</p><h2>Watchlist</h2></div><button class="secondary" data-retry="watchlist">Refresh</button></div>'+syncNote+stockRows(items);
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


  const TECH_DESC={
    rsi_14:"RSI (14): above 70 is often stretched; below 30 is often oversold. Neither alone confirms a reversal.",
    macd:"MACD (12,26): compare with its signal line and zero line to judge momentum.",
    macd_hist:"MACD histogram: positive means MACD is above its signal; shrinking bars can mean momentum is fading.",
    adx_14:"ADX: above 25 often signals a stronger trend; below 20 often signals a weak/ranging trend. Direction comes from +DI versus -DI.",
    atr_14:"ATR (14): typical daily range in price units, not a direction forecast.",
    atr_pct:"ATR as % of price: higher values mean larger typical daily swings.",
    volume_ratio:"Volume divided by its 20-session average. High volume can confirm a move; direction still matters.",
    bb_width_pct:"Bollinger Band width. Very narrow bands can signal volatility compression.",
    vwap_20:"Rolling 20-session VWAP proxy, not a true intraday session VWAP.",
    support_20:"20-session lowest low; a reference zone, not guaranteed support.",
    resistance_20:"20-session highest high; a reference zone, not guaranteed resistance.",
    support_60:"60-session lowest low; broader support reference.",
    resistance_60:"60-session highest high; broader resistance reference.",
    relative_strength_3m:"Approximate three-month return minus benchmark return; positive means outperformance.",
    breakout_confidence:"Rule-based breakout setup score, not a probability of success.",
    pattern_strength:"Heuristic pattern-fit score, not a probability the pattern completes."
  };
  function metricValue(k,v,d){
    if(v===null||v===undefined)return "Unavailable";
    if(typeof v==="boolean")return v?"Yes":"No";
    if(typeof v==="number"){
      if(["volume","obv"].includes(k))return new Intl.NumberFormat().format(v);
      if(["rsi_14","stoch_k","stoch_d","adx_14","plus_di","minus_di","atr_pct","bb_width_pct","volume_ratio","volume_trend_20_60","breakout_confidence","pattern_strength"].includes(k))return number(v,1);
      if(k==="relative_strength_3m")return number(v,1)+" pts";
      return money(v,d.currency||currency());
    }
    return String(v).replaceAll("_"," ");
  }
  function renderTechnical(d){
    const i=d.indicators||{};
    const groups=[
      ["Trend structure",["close","sma_20","sma_50","sma_200","ema_20","ema_50","ema_200","trend_state","golden_cross","death_cross"]],
      ["Momentum",["rsi_14","macd","macd_signal","macd_hist","macd_cross_up","macd_cross_down","stoch_k","stoch_d"]],
      ["Trend strength",["adx_14","plus_di","minus_di","supertrend_bull","supertrend_10_3","ichimoku_tenkan","ichimoku_kijun","ichimoku_span_a","ichimoku_span_b"]],
      ["Volatility",["atr_14","atr_pct","bb_upper","bb_middle","bb_lower","bb_width_pct","bb_squeeze"]],
      ["Volume and relative strength",["volume","volume_ratio","volume_trend_20_60","obv","relative_strength_3m"]],
      ["Levels and chart patterns",["support_20","resistance_20","support_60","resistance_60","pivot","pivot_r1","pivot_s1","breakout_level","breakdown_level","breakout_up","breakout_down","breakout_confidence","chart_pattern","pattern_strength"]]
    ];
    const html=groups.map(([title,keys])=>{
      const rows=keys.filter(k=>i[k]!==null&&i[k]!==undefined).map(k=>{
        const label=k.replaceAll("_"," ").replace(/\b\w/g,x=>x.toUpperCase());
        return '<div class="research-metric"><div class="row"><span>'+esc(label)+'</span><strong>'+esc(metricValue(k,i[k],d))+'</strong></div><p>'+esc(TECH_DESC[k]||"Calculated from available daily market history. Compare with price action and other indicators.")+'</p></div>';
      }).join("");
      return rows?'<section class="research-group"><h3>'+esc(title)+'</h3><div class="research-metric-grid">'+rows+'</div></section>':"";
    }).join("");
    const reasons=(d.technical_reasons||[]).map(x=>'<li>'+esc(x)+'</li>').join("");
    return '<div class="card muted">Technical readings are based on daily history. Crossovers lag, patterns are heuristic, and missing values are not treated as positive signals.</div>'+html+(reasons?'<section class="research-group"><h3>Model interpretation</h3><ul class="analysis-list">'+reasons+'</ul></section>':"");
  }
  function renderFundamentals(d){
    const f=d.fundamentals||{},groups=[
      ["Valuation",["pe","forward_pe","peg","pb","ev_ebitda","market_cap"]],
      ["Growth and profitability",["revenue_growth","earnings_growth","eps","roe","roic","gross_margin","operating_margin","net_margin"]],
      ["Balance sheet and shareholder returns",["debt_equity","fcf","beta","dividend_yield","payout_ratio"]]
    ];
    const html=groups.map(([title,keys])=>{
      const rows=keys.filter(k=>f[k]!==null&&f[k]!==undefined).map(k=>{
        const v=f[k],isPct=["revenue_growth","earnings_growth","roe","roic","gross_margin","operating_margin","net_margin","dividend_yield","payout_ratio"].includes(k);
        const value=typeof v==="number"?(isPct?pct(v*100):number(v,2)):String(v);
        return '<div class="research-metric"><div class="row"><span>'+esc(k.replaceAll("_"," "))+'</span><strong>'+esc(value)+'</strong></div><p>Provider-reported or derived metric. Compare against sector peers and the company&#39;s own history.</p></div>';
      }).join("");
      return rows?'<section class="research-group"><h3>'+esc(title)+'</h3><div class="research-metric-grid">'+rows+'</div></section>':"";
    }).join("");
    return html||'<div class="card muted">Fundamental data is unavailable. Missing data is not a positive signal.</div>';
  }
  function renderNews(d){
    const news=d.news||[],s=d.sentiment||{};
    const drivers=[...(s.bull_points||[]).map(x=>'<li class="positive">Potential upside: '+esc(x)+'</li>'),...(s.bear_points||[]).map(x=>'<li class="negative">Potential downside: '+esc(x)+'</li>')].join("");
    const sourceList=(d.sources?.news||[]).join(", ")||"No news source reported";
    const summary='<div class="card"><div class="row"><strong>Headline sentiment</strong><span class="pill">'+esc(s.label||s.classification||"Unclassified")+'</span></div><div class="row"><span class="muted">Rule / AI sentiment score</span><strong>'+metricValue("rsi_14",s.score,d)+'/100</strong></div><p>'+esc(s.summary||s.method||"No reliable sentiment conclusion is available.")+'</p>'+(drivers?'<ul class="analysis-list">'+drivers+'</ul>':"")+'<p class="small">News providers: '+esc(sourceList)+'. Headlines can move expectations, but do not establish financial impact. Verify the article, facts and company response.</p></div>';
    if(!news.length)return summary+'<div class="card muted">No company headlines were returned. This is a data gap, not evidence that no news exists.</div>';
    const cards=news.slice(0,12).map(n=>{
      const t=(String(n.title||"")+" "+String(n.summary||"")).toLowerCase();
      const pos=/beats? estimates|raises? guidance|upgrade|record revenue|profit growth|buyback|dividend increase|approval|contract win|strong demand/.test(t);
      const neg=/miss(es|ed)? estimates|cuts? guidance|downgrade|investigation|lawsuit|probe|recall|layoff|default|bankruptcy|weak demand|regulatory|fine|fraud/.test(t);
      const impact=pos&&neg?"Mixed / review":pos?"Potential positive catalyst":neg?"Potential risk catalyst":"Needs context";
      const tone=pos&&!neg?"positive":neg&&!pos?"negative":"neutral";
      const dt=n.published_at?new Date(n.published_at):null,date=dt&&!Number.isNaN(dt.getTime())?dt.toLocaleString():"Publication date unavailable";
      let url="#";try{const u=new URL(n.url);if(["https:","http:"].includes(u.protocol))url=u.href;}catch(_){}
      const why=tone==="positive"?"Could affect revenue, margins, demand or expectations; verify the figures.":tone==="negative"?"Could affect earnings, legal exposure, costs or confidence; assess severity and company response.":"The headline alone does not show direction. Check materiality, timing and whether it is confirmed.";
      return '<article class="news-card"><div class="row"><span class="pill '+tone+'">'+impact+'</span><span class="small">'+esc(date)+'</span></div><a href="'+esc(url)+'" target="_blank" rel="noopener noreferrer">'+esc(n.title||"Untitled headline")+' ↗</a><p>'+esc(n.summary||"No summary supplied by the feed.")+'</p><p class="small">Source: '+esc(n.source||"Unknown")+'</p><p class="small">Potential relevance: '+why+'</p></article>';
    }).join("");
    return summary+'<div class="list">'+cards+'</div><p class="small">Impact tags are keyword-based screening hints, not verified causal conclusions.</p>';
  }
  function renderBreakdown(d){
    const dims=d.dimensions||{},weights=d.weights_used||{};
    const rows=Object.entries(dims).filter(([,v])=>v!==null).map(([k,v])=>'<div class="research-metric"><div class="row"><strong>'+esc(k)+'</strong><strong>'+number(v,1)+'/100</strong></div><div class="score-track"><span style="width:'+Math.max(0,Math.min(100,Number(v)))+'%"></span></div><p>Effective weight: '+number((weights[k]??d.weights?.[k]??0)*100,1)+'%</p></div>').join("");
    const factors=(d.confidence_factors||[]).map(x=>'<li>'+esc(x)+'</li>').join("");
    return '<div class="detail-columns"><div class="card"><h3>Score components</h3>'+rows+'</div><div class="card"><h3>Data confidence</h3><div class="metric">'+number(d.confidence,1)+'/100</div><p class="small">Coverage and consistency, not a probability of profit.</p><ul class="analysis-list">'+factors+'</ul><p class="small">Unavailable: '+esc((d.unavailable_components||[]).join(", ")||"None")+'</p></div></div>';
  }
  function renderChat(){
    const transcript=state.chatMessages.map(m=>'<div class="chat-message '+(m.role==="user"?"user":"assistant")+'"><strong>'+(m.role==="user"?"You":"StockScope AI")+'</strong><p>'+esc(m.content).replace(/\n/g,"<br>")+'</p></div>').join("");
    return '<section class="research-group ai-panel"><div class="section-head"><div><p class="eyebrow">RESEARCH COPILOT</p><h3>StockScope AI agent</h3></div><span class="pill">'+(state.aiAvailable?state.aiProvider+" connected":"AI not configured")+'</span></div><p class="muted">Ask about this company&#39;s news, conflicting indicators, valuation, risks or what could change the thesis. The agent receives this stock&#39;s actual analysis as context.</p>'+(state.aiAvailable?'<div id="ai-transcript" class="chat-transcript">'+(transcript||'<div class="card muted">Try: “Explain the bull and bear case, and the three biggest risks.”</div>')+(state.chatBusy?'<div class="chat-message assistant"><strong>StockScope AI</strong><p>Reviewing the data…</p></div>':"")+'</div><form id="ai-chat-form" class="chat-form"><textarea id="ai-chat-input" rows="2" maxlength="2400" placeholder="Ask about '+esc(state.currentSymbol)+'…" required></textarea><button class="primary" type="submit" '+(state.chatBusy?"disabled":"")+'>'+(state.chatBusy?"Thinking…":"Ask AI")+'</button></form>':'<div class="card muted">To enable the AI agent, add NVIDIA_API_KEY (recommended for NVIDIA Nemotron) or GEMINI_API_KEY in Render → stockscope-api → Environment. This is separate from your StockScope API key.</div>')+'</section>';
  }
  function aiContext(d){
    return {symbol:d.symbol,market:d.market,name:d.name,quote:d.quote,score:d.score,verdict:d.verdict,confidence:d.confidence,confidence_factors:d.confidence_factors,risk_level:d.risk_level,dimensions:d.dimensions,weights_used:d.weights_used,indicators:d.indicators,fundamentals:d.fundamentals,sentiment:d.sentiment,news:d.news,technical_reasons:d.technical_reasons,fundamental_reasons:d.fundamental_reasons,key_risks:d.key_risks,bull_case:d.bull_case,bear_case:d.bear_case,trade_plan:d.trade_plan,sources:d.sources,summary:d.summary,generated_at_utc:d.generated_at_utc};
  }
  async function sendAIMessage(raw){
    const content=String(raw||"").trim();
    if(!content||state.chatBusy||!state.analysis||!state.aiAvailable)return;
    state.chatMessages.push({role:"user",content});state.chatBusy=true;
    const input=$("ai-chat-input");if(input)input.value="";
    const panel=document.querySelector(".ai-panel");
    if(panel)panel.outerHTML=renderChat();
    try{
      const result=await request("/api/chat/stock",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({symbol:state.currentSymbol,market:state.market,messages:state.chatMessages.slice(-12),stock_context:aiContext(state.analysis)})});
      state.chatMessages.push({role:"assistant",content:result.reply||"The AI returned an empty response."});
    }catch(e){state.chatMessages.push({role:"assistant",content:"I couldn't complete that response: "+e.message});}
    finally{state.chatBusy=false;const p=document.querySelector(".ai-panel");if(p)p.outerHTML=renderChat();const box=$("ai-transcript");if(box)box.scrollTop=box.scrollHeight;}
  }

  async function loadDetail(symbol){
    state.currentSymbol=symbol.toUpperCase();showPage("detail");status("Analysing "+state.currentSymbol+"… This can take a little while.");
    $("detail-page").innerHTML='<div class="skeleton"></div><div class="skeleton" style="margin-top:12px"></div>';
    try{
      const d=await request("/api/analysis/"+encodeURIComponent(state.currentSymbol)+"?market="+state.market);
      const q=d.quote||{},ind=d.indicators||{},fund=d.fundamentals||{};
      state.analysis=d;state.chatMessages=[];state.chartRows=Array.isArray(d.chart)?d.chart:[];
      const localWl=localWatchlist(state.market);
      state.watchAdded=localWl.some(x=>x.symbol===state.currentSymbol||x.symbol===d.symbol);
      try{
        const wl=await request("/api/watchlist?market="+state.market);
        const combined=mergeWatchlists(localWl,wl.items||[],state.market);
        saveLocalWatchlist(state.market,combined);
        state.watchAdded=combined.some(x=>x.symbol===state.currentSymbol||x.symbol===d.symbol);
      }catch(_){}
      const evidence=(d.evidence||[]).slice(0,8).map(e=>'<div class="stock-row"><div><strong>'+esc(e.category||"Evidence")+'</strong><p class="muted">'+esc(e.text||"")+'</p></div></div>').join("");
      const indicators=renderTechnical(d);
      const fundamentals=renderFundamentals(d);
      $("detail-page").innerHTML='<div class="section-head"><div><button class="secondary" data-tab="search">← Research</button><p class="eyebrow" style="margin-top:18px">'+esc(d.market||state.market)+' LISTING</p><h2>'+esc(d.name||d.symbol)+' · '+esc(d.symbol)+'</h2></div><button class="secondary" id="add-watch" aria-pressed="'+(state.watchAdded?'true':'false')+'" class="'+(state.watchAdded?'secondary watch-added':'secondary')+'">'+(state.watchAdded?'✓ Added':'＋ Watchlist')+'</button></div><div class="detail-columns"><div class="card"><div class="small">Last price · '+esc(q.delay_label||"Data status unknown")+'</div><div class="metric">'+money(q.price??d.price,d.currency||currency())+'</div><p class="'+priceTone(q.change_pct)+'">'+pct(q.change_pct)+' today</p><p class="small">Provider: '+esc(q.provider||"—")+' · '+esc(q.as_of_utc||"Timestamp unavailable")+'</p></div><div class="card"><div class="small">StockScope research score</div><div class="detail-score">'+number(d.score,1)+'</div><span class="pill '+verdictClass(d.verdict)+'">'+esc(d.verdict||"Unavailable")+'</span><p class="small">Confidence: '+number(d.confidence,1)+' · Risk: '+esc(d.risk_level||"—")+'</p></div></div><div class="section-head"><h2>Price chart</h2></div>'+renderChart(state.chartRows,state.chartRange)+'<div class="section-head"><h2>Research overview and score</h2></div><div class="card"><p>'+esc(d.summary||"No summary returned.")+'</p><p class="muted">'+esc(d.verdict_note||"")+'</p><p class="small">'+esc(d.score_note||"")+'</p></div>'+renderBreakdown(d)+'<div class="section-head"><h2>Detailed technical analysis</h2></div>'+indicators+'<div class="section-head"><h2>Company news and potential catalysts</h2></div>'+renderNews(d)+'<div class="section-head"><h2>Fundamental analysis</h2></div>'+fundamentals+'<div class="section-head"><h2>Risk and scenarios</h2></div><div class="detail-columns"><div class="card"><h3>Bull case</h3><ul class="analysis-list">'+(d.bull_case||[]).map(x=>'<li>'+esc(x)+'</li>').join("")+'</ul><p>'+esc(d.bull_scenario||"No quantified upside scenario available.")+'</p></div><div class="card"><h3>Bear case</h3><ul class="analysis-list">'+(d.bear_case||[]).map(x=>'<li>'+esc(x)+'</li>').join("")+'</ul><p>'+esc(d.bear_scenario||"No quantified downside scenario available.")+'</p></div></div><div class="card"><h3>Trade-plan reference levels</h3>'+(d.trade_plan?'<p>Entry range: '+d.trade_plan.entry_range.map(x=>money(x,d.currency)).join(" – ")+'</p><p>Stop reference: '+money(d.trade_plan.stop_loss,d.currency)+' · Targets: '+[d.trade_plan.target_1,d.trade_plan.target_2,d.trade_plan.target_3].map(x=>money(x,d.currency)).join(" / ")+'</p><ul class="analysis-list">'+(d.trade_plan.explanations||[]).map(x=>'<li>'+esc(x)+'</li>').join("")+'</ul><p class="small">'+esc(d.trade_plan.note||"Reference levels only; execution and gap risk may differ.")+'</p>':'<p class="muted">A trade plan is unavailable because price or ATR history is incomplete.</p>')+'</div><div class="section-head"><h2>Ask the AI agent</h2></div>'+renderChat()+'<p class="hint">'+esc(d.disclaimer||"Educational research only. Not personalized financial advice.")+'</p>';
      status("");
    }catch(e){$("detail-page").innerHTML='<div class="card"><h2>Could not load '+esc(state.currentSymbol)+'</h2><p class="muted">'+esc(e.message)+'</p><button class="primary" data-retry-detail="'+esc(state.currentSymbol)+'">Retry analysis</button></div>';status(e.message,"error");}
  }
  document.addEventListener("click",async e=>{
    const watch=e.target.closest("#add-watch");
    if(watch){
      watch.disabled=true;
      const market=state.market, symbol=state.currentSymbol, local=localWatchlist(market);
      if(state.watchAdded){
        saveLocalWatchlist(market,local.filter(x=>x.symbol!==symbol));
        state.watchAdded=false;
        try{await request("/api/watchlist/"+market+"/"+encodeURIComponent(symbol),{method:"DELETE"});}
        catch(_){}
        status(symbol+" removed from your watchlist on this device.","success");
      }else{
        saveLocalWatchlist(market,mergeWatchlists(local,[{symbol,market,added_at:Date.now()/1000}],market));
        state.watchAdded=true;
        try{await request("/api/watchlist",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({symbol,market})});}
        catch(_){status(symbol+" saved on this device. Cloud sync is temporarily unavailable.","success");}
        if(!$("status").textContent)status(symbol+" added to your watchlist.","success");
      }
      setWatchButton(watch,state.watchAdded);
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
  document.addEventListener("change",e=>{if(e.target.id==="picks-sort"){state.picksSort=e.target.value;renderPicks(state.picksData);}});
  document.addEventListener("submit",async e=>{if(e.target.id==="search-form"){e.preventDefault();const s=$("ticker").value.trim().toUpperCase();if(s)await loadDetail(s);}});
  document.addEventListener("submit",async e=>{if(e.target.id==="ai-chat-form"){e.preventDefault();await sendAIMessage($("ai-chat-input")?.value||"");}});
  $("settings-open").addEventListener("click",openSettings);$("connect-open").addEventListener("click",openSettings);
  $("save-settings").addEventListener("click",async()=>{status("Connecting to your backend…");try{await connect();}catch(e){status(e.message,"error");}});
  $("disconnect").addEventListener("click",()=>{localStorage.removeItem("ss_api_url");localStorage.removeItem("ss_api_key");state.connected=false;$("settings-dialog").close();$("main-view").hidden=true;$("welcome").hidden=false;$("connection").textContent="Not connected";$("connection").classList.remove("ok");status("Disconnected.");});
  if("serviceWorker" in navigator) window.addEventListener("load",()=>navigator.serviceWorker.register("./sw.js").catch(()=>{}));
  if(store.url){$("api-url").value=store.url;$("api-key").value=store.key;connect().catch(e=>{status(e.message,"error");$("welcome").hidden=false;$("main-view").hidden=true;});}
})();