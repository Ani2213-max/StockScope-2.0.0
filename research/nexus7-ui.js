/* BEGIN NEXUS7 VIEW · read-only market inputs, zero execution weight */
let n7Symbol="", n7H=10;
// Derived from validation/nexus7-results.json. Audited against the full record by tests.
const n7Evidence = {
  raw: [6143,0.257202,0.251428,0.4814,-0.000176,-0.005701,0.004974],
  adjusted: [6143,0.257659,0.251597,0.4744,0.001004,-0.005322,0.007136]
};
const n7Percent=n=>Number.isFinite(n)?(n*100).toFixed(1)+"%":"—";
const n7PP=n=>Number.isFinite(n)?(n>0?"+":"")+(n*100).toFixed(1)+" pp":"—";
const n7Line=(k,v)=>'<div class="kv"><span>'+esc(k)+'</span><b>'+esc(v)+'</b></div>';
const n7Muted=s=>'<p class="n7note">'+esc(s)+'</p>';
function n7Reason(r,day) {
  if (!r || r.error) return "No usable price history.";
  if (r.imported || r.stale || OM.demo || GEN.demo || (typeof navigator!=="undefined"&&navigator.onLine===false))
    return "Only fresh, online provider data is eligible.";
  if (r.currency!==curOf(r.symbol) || isETF(r.symbol) || SECTOR_OF[r.symbol]==="ETF") return "This listing is outside the stock study.";
  if (!discFresh(r.historyAt??r.cachedAt,25*60000,Date.now())) return "Refresh the daily history to check this stock.";
  const reason=fwDataState(r,day);
  if (reason) return reason;
  const last=r.benchBars.filter(b=>b.date<day).at(-1);
  if (!last || Date.now()-Date.parse(last.date)>8*86400000) return "Completed benchmark data is stale.";
  return "";
}
function n7Panel(r,day,isolated=false) {
  const symbol=r.symbol, benchmark=fwBenchmark(r);
  const ref=r.benchBars.filter(b=>b.date<day).at(-1);
  const peers=isolated?[]:Object.values(scanCache).filter(p=>{
    if (p.symbol===symbol || !SECTOR_OF[p.symbol] || fwBenchmark(p)!==benchmark || n7Reason(p,day)) return false;
    const other=p.benchBars.filter(b=>b.date<day).at(-1);
    return other?.date===ref.date && Math.abs(other.close/ref.close-1)<.001;
  });
  return N7.panel([r,...peers].sort((a,b)=>a.symbol.localeCompare(b.symbol)).map(x=>({
    symbol:x.symbol,sector:SECTOR_OF[x.symbol]||null,bars:x.barsData
  })),r.benchBars,day);
}
function n7Plot(f) {
  const [lo,mid,hi]=f.net.q,min=Math.min(0,lo),max=Math.max(0,hi),span=Math.max(.0001,max-min);
  const x=v=>5+90*(v-min)/span;
  const label="Net return. 10th percentile "+pct(lo)+", median "+pct(mid)+", 90th percentile "+pct(hi);
  return '<div class="n7range" role="img" aria-label="'+esc(label)+'"><div class="n7rail">'+
    '<i class="n7fill" style="left:'+x(lo)+'%;width:'+Math.max(.3,x(hi)-x(lo))+'%"></i>'+
    '<i class="n7zero" style="left:'+x(0)+'%"></i><i class="n7mid" style="left:'+x(mid)+'%"></i></div>'+
    '<div class="n7ticks">'+[["10th",lo],["Median",mid],["90th",hi]].map(([k,v])=>
      '<span><small>'+k+'</small><b>'+esc(pct(v))+'</b></span>').join("")+'</div></div>';
}
function n7Detail(f,benchmark) {
  if (!f) return n7Muted("Too little matched history. Refresh with two years of completed prices.");
  const section=f.mode==="pooled"?"Pooled · "+f.universe+" stocks":"Single stock · no peer pooling";
  const comparison=f.residual==null?"Too few peers":n7PP(f.residual)+" vs "+f.peers+" peers";
  const block=(k,v)=>'<div><small>'+esc(k)+'</small><strong>'+esc(v)+'</strong></div>';
  return '<div class="n7meta">'+esc(section)+' · '+f.n+' prior windows</div>'+
    '<div class="n7stats">'+block("Chance of gain",n7Percent(f.net.p))+block("Chance to beat "+benchmark,n7Percent(f.excess.p))+
      block("Mean net return",pct(f.net.mean,2))+block("Mean vs "+benchmark,n7PP(f.excess.mean))+'</div>'+
    '<h3>Estimated return range</h3>'+n7Plot(f)+
    n7Muted("The dot marks the median. The vertical line marks zero. These are experimental estimates from past price moves. Losses can exceed the range.")+
    '<details><summary>What drives this estimate?</summary>'+
    n7Line("Reference close",money(f.reference,curOf(f.symbol)))+
    n7Line("If entry matched that close",money(f.reference*(1+f.net.q[0]+N7.cost),curOf(f.symbol))+" – "+money(f.reference*(1+f.net.q[2]+N7.cost),curOf(f.symbol)))+
    n7Muted("Illustrative 10th–90th percentile exit prices before costs, assuming the future entry equals the observed close. The actual opening price is unknown.")+
    n7Line("63-session lead vs "+benchmark,n7PP(f.rs))+n7Line("Sector comparison",comparison)+
    n7Line("Benchmark trend · 21 sessions",f.down?"Down":"Flat or up")+
    n7Line("Annualized volatility",n7Percent(f.vol)+(f.high?" · high":" · lower"))+
    n7Line("Own historical win rate",n7Percent(f.base))+
    n7Line("Spread across estimates",f.disagreement===null?"Single estimate":n7PP(f.disagreement))+
    (f.mode==="pooled" ? n7Muted((f.groupLayer?"Peer group and market pooling. ":"Market pooling only. ")+
      "Similar past moves receive more weight. Recent sessions and similar volatility and trend matter more. Missing sector comparisons have neutral weight.")+
      Object.entries(f.probs).map(([k,v])=>n7Line(({strength:"Own momentum",pool:"Add market and peer history",sector:"Add sector comparison",regime:"Add market conditions",decay:"Add recency"})[k],n7Percent(v))).join(""):
      n7Muted("This estimate uses only the stock’s prior outcomes and continuous relative strength. Load at least eight eligible stocks across two sectors in Discover to compare peers."))+
    n7Muted("A gain is a positive stock return after costs. Beating "+benchmark+" means doing better than its price return, even if both fall. The spread measures model disagreement, not a confidence interval.")+
    '</details>';
}
function n7Shell() {
  return '<section id="n7Forecast" class="panel n7" aria-label="Experimental forecast"></section>';
}
function n7Record(f,data,benchmark,day,now) {
  const record=N7.issue(f,benchmark,day,now);
  if (!record) return null;
  // Store the contemporaneous 6.2 estimate without touching its paper book.
  if (f.h===10) {
    const stock=data.stocks.find(x=>x.symbol===f.symbol);
    const pairs=data.market.map((bench,i)=>({bench,stock:stock.rows[i]}));
    const state=fwState(pairs,pairs.length-1), prior=fwEstimate(fwHistorical(pairs).past,state);
    if (state && prior.n>=20) {record.v1=prior.probability;record.v1Base=prior.base;}
  }
  return record;
}
function n7Mount(focus) {
  const box=$("n7Forecast");
  if (!box) return;
  const day=fwCalendarDay();
  const list=Object.values(scanCache).filter(p=>!n7Reason(p,day)).sort((a,b)=>a.symbol.localeCompare(b.symbol));
  const r=focus||list.find(p=>p.symbol===n7Symbol)||list.find(p=>p.symbol===researchSym)||
    list.find(p=>fwBenchmark(p)===(S.market==="CA"?"XIU.TO":"SPY"))||list[0];
  const header='<div class="row spread"><span class="eyebrow">NEXUS 7.0</span><span class="n7flag">Paper only</span></div>';
  box.innerHTML=header+'<h2>Forecast lab</h2>';
  const why=r?n7Reason(r,day):"";
  if (!r || why) {
    box.innerHTML+=n7Muted(why||"Search one stock or scan a market to compare 5, 10 and 21 trading sessions.")+
      '<div class="n7actions"><button id="n7Find" type="button" class="primary">Research</button><button id="n7Scan" type="button">Discover</button></div>';
    $("n7Find").onclick=()=>go("research");
    $("n7Scan").onclick=()=>go("discover");
    return;
  }
  const benchmark=fwBenchmark(r);
  n7Symbol=r.symbol;
  let data, forecasts;
  try {
    data=n7Panel(r,day);
    forecasts=N7.horizons.map(h=>N7.forecast(data,h,r.symbol)[0]).filter(Boolean);
  } catch(e) {
    box.innerHTML+=n7Muted("Data quality check failed. Refresh this listing before using the lab.");return;
  }
  const options=list.map(x=>'<option value="'+esc(x.symbol)+'" '+(x.symbol===r.symbol?"selected":"")+'>'+esc(x.symbol+" · "+(NAME_OF[x.symbol]||curOf(x.symbol)))+'</option>').join("");
  if (forecasts.length && !forecasts.some(f=>f.h===n7H)) n7H=forecasts[0].h;
  box.innerHTML=header+'<h2>'+(focus?esc(r.symbol)+' · Forecast lab':'Forecast lab')+'</h2>'+
    (focus?'':'<select id="n7Stock" aria-label="Loaded stock">'+options+'</select>')+
    n7Muted("Through "+(data.days.at(-1)||"unavailable")+" · "+benchmark+" · "+curOf(r.symbol))+
    '<div class="n7tabs" role="group" aria-label="Trading sessions">'+N7.horizons.map(h=>
      '<button type="button" data-n7-h="'+h+'" '+(forecasts.some(f=>f.h===h)?"":"disabled")+' aria-pressed="'+(h===n7H)+'">'+h+' days</button>').join("")+'</div>'+
    '<div id="n7Body" aria-live="polite"></div>'+
    (forecasts.length?n7Muted("Paper entry at the second open after the observed close. Hold for the selected number of trading sessions. Includes a 0.30% round trip. Dividends, taxes and FX are excluded.")+
      '<div class="n7actions"><button type="button" class="primary" id="n7Freeze">Save forecasts</button>'+
      (focus?'<button type="button" id="n7Open">My results</button>':'<button type="button" id="n7Load">Scan peers</button>')+'</div>'+
      (!focus && forecasts.some(f=>f.mode==="pooled")?'<button type="button" class="wide" id="n7All">Save loaded group · '+data.stocks.length+' listings</button>':"")+
      '<div id="n7Status" class="n7note" role="status">Saves all available horizons locally. No trades or alerts.</div>':"")+
    '<p class="n7notice">No validated edge. These numbers have zero weight in the stock verdict.</p>';
  const select=h=>{
    n7H=h;
    box.querySelectorAll("[data-n7-h]").forEach(b=>b.setAttribute("aria-pressed",String(+b.dataset.n7H===h)));
    $("n7Body").innerHTML=n7Detail(forecasts.find(f=>f.h===h),benchmark);
  };
  select(n7H);
  box.querySelectorAll("[data-n7-h]").forEach(b=>b.onclick=()=>select(+b.dataset.n7H));
  if ($("n7Stock")) $("n7Stock").onchange=e=>{n7Symbol=e.target.value;n7Mount();};
  if ($("n7Open")) $("n7Open").onclick=()=>{go("nexus");$("n7Book")?.scrollIntoView({block:"start"});};
  if ($("n7Load")) $("n7Load").onclick=()=>{S.market=benchmark==="SPY"?"US":"CA";save();go("discover");};
  const commit=async e=>{
    const btn=e.currentTarget, status=$("n7Status");btn.disabled=true;
    try {
      const now=Date.now(),issued=fwCalendarDay(now);
      if (day!==issued || n7Reason(r,issued)) {status.textContent="Refresh the stock before saving.";return;}
      const batch=btn.id==="n7All", selected=[];
      if (batch) {
        const ready=()=>data.stocks.every(s=>{
          const row=scanCache[s.symbol];
          return row && !n7Reason(row,day) && fwBenchmark(row)===benchmark;
        });
        if (!ready()) {status.textContent="Refresh this market before saving the group.";return;}
        for (const h of N7.horizons) {
          status.textContent="Calculating "+h+"-session estimates…";
          await new Promise(resolve=>setTimeout(resolve,35));
          if ($("n7Status")!==status) return;
          const model=N7.build(data,h);
          if (!model.pooled) continue;
          for (let i=0;i<model.supply.length;i++) {
            if (i%8===0) await new Promise(resolve=>setTimeout(resolve,0));
            if ($("n7Status")!==status) return;
            const f=N7.estimate(model,model.supply[i]);
            if (f) selected.push(f);
          }
        }
        if (!ready() || fwCalendarDay()!==day) {status.textContent="Market data expired. Refresh before saving.";return;}
      } else selected.push(...forecasts);
      const timestamp=Date.now();
      const pending=selected.map(f=>n7Record(f,data,benchmark,issued,timestamp));
      const result=await n7Update(new Map([[benchmark,data]]),pending);
      status.textContent=result.saved?"Saved "+result.saved+" new forecasts. Recheck outcomes in NEXUS.":"Already tracked or ineligible. One pending forecast per stock and horizon.";
      if ($("n7Book")) n7Book();
    }catch(e){status.textContent="Unable to save. Check available browser storage.";}
    finally{btn.disabled=false;}
  };
  if ($("n7Freeze")) $("n7Freeze").onclick=commit;
  if ($("n7All")) $("n7All").onclick=commit;
}
function n7ResultsHtml() {
  return '<section class="panel n7" id="n7Book" aria-label="My research results"><h2>My results</h2></section>';
}
async function n7Book(message="") {
  const host=$("n7Book");if(!host)return;
  let rows;
  try {rows=await n7List();}
  catch(e){host.innerHTML="<h2>My results</h2>"+n7Muted("Research storage is unavailable in this browser.");return;}
  if ($("n7Book")!==host) return;
  const pending=rows.filter(x=>x.status==="pending"),done=rows.filter(x=>x.status==="settled"),groups=n7Stats(rows);
  host.innerHTML='<div class="row spread"><h2>My results</h2><span class="n7flag">On this device</span></div>'+
    n7Line("Pending · settled · review",pending.length+" · "+done.length+" · "+(rows.length-pending.length-done.length))+
    (rows.length?groups.map(g=>'<details><summary>'+esc(g.symbol+" · "+g.h+" days · "+g.mode)+'</summary>'+
      n7Line("Settled / signal dates",g.n+" / "+g.dates.size)+n7Line("Pending / review",g.pending+" / "+g.review)+
      (g.n?n7Line("Predicted / actual wins",n7Percent(g.predicted/g.n)+" / "+n7Percent(g.observed/g.n))+
        n7Line("Mean net excess",n7PP(g.excess/g.n))+n7Line("Inside 10th–90th range",n7Percent(g.inside/g.n))+
        n7Line("Brier skill vs own rate",g.base>0?pct(1-g.brier/g.base):"Unavailable")+
        n7Line("7.0 / fixed 50% error",(g.brier/g.n).toFixed(4)+" / 0.2500")+
        (g.paired?n7Line("Matched 7.0 / 6.2 error",(g.error7/g.paired).toFixed(4)+" / "+(g.error6/g.paired).toFixed(4)):"")+
        n7Muted("Negative skill means larger probability errors than the historical win rate. Shared dates can make results move together."):
        n7Muted("Recheck after the forecast matures."))+'</details>').join("")+
      '<details><summary>Latest observations</summary>'+rows.slice(0,18).map(p=>n7Line(p.symbol+" · "+p.h+"D · "+p.asOf,
        p.status==="settled"?n7PP(p.excess):p.status)+(p.reason?n7Muted(p.reason):"")).join("")+'</details>':
      n7Muted("Save a forecast above to compare predictions with later market results. Earlier backtests never enter this record."))+
    '<div class="n7actions"><button type="button" id="n7Refresh" '+(pending.length?"":"disabled")+'>Check outcomes</button>'+
    '<button type="button" id="n7Export" '+(rows.length?"":"disabled")+'>Export JSON</button></div>'+
    '<p class="n7note" id="n7Message" role="status">'+esc(message||"Check up to eight symbols per visit. This log is separate from 6.2. Export before clearing site data.")+'</p>';
  $("n7Export").onclick=()=>{
    const url=URL.createObjectURL(new Blob([JSON.stringify({version:N7.version,observations:rows},null,2)],{type:"application/json"}));
    const a=document.createElement("a");a.href=url;a.download="StockScope-NEXUS7-observations.json";a.click();
    setTimeout(()=>URL.revokeObjectURL(url),1500);
  };
  $("n7Refresh").onclick=async e=>{
    const msg=$("n7Message"),btn=e.currentTarget;btn.disabled=true;
    const batch=fwPendingBatch(pending,store.get("n7_cursor",""));
    store.set("n7_cursor",batch.next);
    let reviewed=0,settled=0,failed=0;
    msg.textContent="Checking completed sessions…";
    await mapPool(batch.symbols,2,async symbol=>{
      try{
        // Read the two series directly. Refreshing this book must never enroll a v1 study.
        const benchmark=nxIsCA(symbol)?"XIU.TO":"SPY";
        const [prices,market]=await Promise.all([fetchBars(symbol,{range:"2y",force:true}),fetchBars(benchmark,{range:"2y"})]);
        if (market.stale || market.currency!==curOf(benchmark)) {failed++;return;}
        const r={symbol,barsData:prices.bars,benchBars:market.bars,stale:prices.stale,currency:prices.currency,
          historyAt:prices.historyAt??Date.now()},day=fwCalendarDay();
        if (n7Reason(r,day)){failed++;return;}
        const outcome=await n7Update(new Map([[fwBenchmark(r),n7Panel(r,day,true)]]),[]);
        reviewed+=outcome.review;settled+=outcome.settled;
      }catch(e){failed++;}
    });
    if ($("n7Book")===host) {
      n7Mount();
      await n7Book("Checked "+batch.symbols.length+" listings · "+settled+" settled · "+reviewed+" for review · "+failed+" unavailable.");
    }
  };
}
function n7ReplayHtml(){
  const line=(label,[n,old,current,hit,edge,low,high])=>
    '<h3>'+esc(label)+'</h3>'+n7Line("Forecasts",String(n))+
    n7Line("Brier error · 6.2",old.toFixed(4))+n7Line("Brier error · 7.0",current.toFixed(4))+
    n7Line("Fixed 50% estimate","0.2500")+n7Line("Top five beating SPY",n7Percent(hit))+
    n7Line("Top five vs all",n7PP(edge))+n7Line("95% interval",n7PP(low)+" to "+n7PP(high));
  return '<section class="panel n7" aria-label="Historical test results"><span class="eyebrow">Historical check · US</span>'+
    '<h2>Selection test failed</h2>'+
    n7Muted("The new forecast reduced probability error compared with 6.2. A constant 50% estimate still did better. The five highest estimates showed no reliable return advantage over all eligible stocks.")+
    '<details><summary>See the 10-session comparison</summary>'+
    n7Muted("January 2020 to 8 March 2024 · 74 US stocks with available data · 0.30% round trip. Lower Brier error is better.")+
    line("Provider prices",n7Evidence.raw)+line("Adjusted prices",n7Evidence.adjusted)+
    n7Muted("The two runs use the same dates. One date was skipped for portfolio comparisons because of a large gap. The stock list reflects today’s survivors. Historical simulations do not validate future results or Canadian forecasts.")+
    '</details></section>';
}
/* END NEXUS7 VIEW */
