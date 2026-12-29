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
// Interpret each net-return quantile as an exit price, conditional on the unknown
// second open matching the signal close. The model already deducted one round trip.
function n7PriceSeries(f,forecasts,data) {
  if (!f || !N7.horizons.includes(f.h) || !fwDay(f.asOf)) return null;
  const rows=data?.stocks.find(s=>s.symbol===f.symbol)?.rows;
  const end=data?.days.indexOf(f.asOf), start=end-Math.max(10,f.h+1);
  if (!rows || start<0 || rows[end]?.close!==f.reference) return null;
  const closes=[];
  for (let i=start;i<=end;i++) {
    const b=rows[i];
    if (!b || !fwDay(b.date) || b.date!==data.days[i] || (i>start && b.date<=rows[i-1].date)
        || !Number.isFinite(b.close) || b.close<=0) return null;
    closes.push({date:b.date,price:b.close,t:i-end});
  }
  const estimates=[];
  for (const h of N7.horizons) {
    if (h>f.h) break;
    const a=h===f.h?f:forecasts.find(x=>x.h===h);
    if (!a || a.symbol!==f.symbol || a.mode!==f.mode || a.asOf!==f.asOf || a.reference!==f.reference) continue;
    const q=a.net?.q;
    if (!Array.isArray(q) || q.length!==3 || !q.every(Number.isFinite) || q[0]>q[1] || q[1]>q[2]) continue;
    const levels=q.map(v=>f.reference*(1+(v+N7.cost)));
    if (levels.every(v=>Number.isFinite(v) && v>0)) estimates.push({h,t:h+1,levels});
  }
  if (estimates.at(-1)?.h!==f.h) return null;
  return {closes,estimates};
}

function n7PriceChart(f,forecasts,data) {
  const series=n7PriceSeries(f,forecasts,data);
  if (!series) return n7Muted("Price chart unavailable for this history.");
  const {closes,estimates}=series, [low,median,high]=estimates.at(-1).levels;
  const currency=curOf(f.symbol);
  const amount=v=>"$"+fmt(v,v>=1?2:Math.min(8,Math.max(4,2-Math.floor(Math.log10(v)))));
  const dollars=v=>(currency==="CAD"?"C":"US")+amount(v);
  const date=d=>new Date(d+"T00:00:00Z").toLocaleDateString("en-US",{month:"short",day:"numeric",timeZone:"UTC"});
  const change=median/f.reference-1;
  const label=f.symbol+" · "+currency+" · Last close "+dollars(f.reference)+" on "+f.asOf+
    ". Day "+f.h+" price estimates. 10th percentile "+dollars(low)+", median "+dollars(median)+
    ", 90th percentile "+dollars(high)+". Assumes entry at the last close.";

  // A single trading-session clock. t=0 is the last close, t=1 the waiting
  // session's close and t=h+1 the exit. There are no invented daily prices.
  const left=7, right=231, top=16, bottom=166, width=328, height=198;
  const first=closes[0].t, last=f.h+1, x=t=>left+(t-first)*(right-left)/(last-first);
  const prices=closes.map(b=>b.price).concat(estimates.flatMap(a=>a.levels));
  const min=Math.min(...prices),max=Math.max(...prices);
  const span=Math.max(max-min,f.reference*.01), center=min+(max-min)/2;
  const y=v=>top+(bottom-top)*(.5+(center-v)/span), n=v=>+v.toFixed(2);
  const xy=(t,p)=>n(x(t))+","+n(y(p));
  const history=closes.map(b=>xy(b.t,b.price)).join(" ");
  const start=xy(0,f.reference), entry=xy(1,f.reference);
  const path=k=>[entry,...estimates.map(a=>xy(a.t,a.levels[k]))];
  const point=(t,p,r,color)=>`<circle cx="${n(x(t))}" cy="${n(y(p))}" r="${r}" fill="${color}" stroke="var(--panel)" stroke-width="1.6"/>`;
  const axis=(at,anchor,text)=>`<text x="${n(at)}" y="191" text-anchor="${anchor}">${esc(text)}</text>`;

  // Keep the three price labels legible even when quantiles coincide.
  const midY=Math.max(58,Math.min(124,y(median)));
  const labels=[Math.max(midY+38,Math.min(160,y(low))),midY,Math.min(midY-38,Math.max(20,y(high)))];
  const tags=[low,median,high].map((v,i)=>{
    const cy=n(labels[i]),value=amount(v);
    const fit=value.length>8?' textLength="75" lengthAdjust="spacingAndGlyphs"':"";
    return `<g class="n7priceTag${i===1?" n7center":""}">
      <path d="M${right} ${n(y(v))} L246 ${cy} H251" stroke="var(--n7violet)" stroke-opacity=".63" fill="none"/>
      <rect x="250" y="${cy-18}" width="78" height="36" rx="7"/>
      <text x="289" y="${cy-4}">${["10th","Median","90th"][i]}</text>
      <text x="289" y="${cy+11}"${fit}>${esc(value)}</text></g>`;
  }).join("");
  const checkpoints=estimates.map(a=>`<g data-n7-day="${a.h}">${
    [0,2,1].map(k=>point(a.t,a.levels[k],k===1?4:2.8,"var(--n7violet)")).join("")}</g>`).join("");
  const markers=closes.map(b=>({x:n(x(b.t)),y:n(y(b.price)),detail:b.date+" · Close "+dollars(b.price)}));
  for (const {h,t,levels:[lo,mid,hi]} of estimates) {
    markers.push({x:n(x(t)),y:n(y(mid)),detail:"Day "+h+" · Median "+dollars(mid)+" · "+dollars(lo)+" – "+dollars(hi),
      compact:"Day "+h+" · "+amount(mid)+" ("+amount(lo)+"–"+amount(hi)+")"});
  }
  return `<figure class="n7outlook" aria-label="${esc(label)}">
    <div class="row spread"><h3>Price forecast</h3>
      <span class="n7change ${change<0?"n7fall":""}">${esc(pct(change,2))} vs close</span></div>
    <div class="n7quotes">
      <div><small>Last close</small><strong>${esc(dollars(f.reference))}</strong></div>
      <div><small>Day ${f.h} median</small><strong>${esc(dollars(median))}</strong></div>
    </div>
    <div class="n7inspect" tabindex="0" role="slider" aria-label="Inspect historical and projected prices" data-points="${esc(JSON.stringify(markers))}"
      aria-valuemin="0" aria-valuemax="${markers.length-1}" aria-valuenow="${markers.length-1}" aria-valuetext="${esc(markers.at(-1).detail)}">
      <svg class="n7pricePlot" viewBox="0 0 ${width} ${height}" width="100%" aria-hidden="true">
        <defs>
          <linearGradient id="n7HistShade" x1="0" x2="0" y1="0" y2="1">
            <stop stop-color="var(--mint)" stop-opacity=".21"/><stop offset="1" stop-color="var(--mint)" stop-opacity="0"/>
          </linearGradient>
          <linearGradient id="n7Cone"><stop stop-color="var(--n7violet)" stop-opacity=".06"/>
            <stop offset="1" stop-color="var(--n7violet)" stop-opacity=".23"/></linearGradient>
        </defs>
        <path d="M${left} 16H${right} M${left} 66H${right} M${left} 116H${right} M${left} 166H${right}" stroke="var(--line)"/>
        <path d="M${n(x(0))} 5V174" stroke="var(--muted)" stroke-dasharray="3 4" opacity=".65"/>
        <polygon fill="url(#n7HistShade)" points="${left},174 ${history} ${n(x(0))},174"/>
        <polyline class="n7observed" points="${history}" fill="none" stroke="var(--mint)" stroke-linejoin="round" stroke-linecap="round" stroke-width="2.3"/>
        <polyline points="${start} ${entry}" fill="none" stroke="var(--muted)" stroke-dasharray="2 2"/>
        <polygon class="n7band" points="${path(2).concat(path(0).reverse()).join(" ")}" fill="url(#n7Cone)"/>
        ${[0,2].map(k=>`<polyline points="${path(k).join(" ")}" stroke="var(--n7violet)" opacity=".6" fill="none" stroke-width="1.3"/>`).join("")}
        <polyline class="n7median" points="${path(1).join(" ")}" stroke="var(--n7violet)" stroke-dasharray="5 4" stroke-linecap="round" stroke-width="2.3" fill="none"/>
        ${tags}${checkpoints}${point(0,f.reference,4.5,"var(--mint)")}
        <g class="n7axis">${axis(left,"start",date(closes[0].date))}${axis(x(0),"middle",date(f.asOf))}${axis(right+3,"end","Day "+f.h)}</g>
        <g class="n7probe" visibility="hidden"><line y1="4" y2="174" stroke="var(--ink)" stroke-width="1" opacity=".75"/>
          <circle r="4.5" fill="var(--panel)" stroke="var(--ink)" stroke-width="2"/></g>
      </svg>
    </div>
    <div class="n7key"><span>Closes</span><span>Median</span><span>Price range</span></div>
    <div class="n7readout">Tap or slide to inspect prices</div>
    <figcaption class="n7note">The chart assumes the next entry matches the last close. Shading connects the 10th and 90th percentiles before costs. Prices can move outside this range.</figcaption>
  </figure>`;
}

function n7BindPriceChart(box) {
  const slider=box.querySelector(".n7inspect");
  if (!slider) return;
  const svg=slider.querySelector("svg"), marks=JSON.parse(slider.dataset.points);
  const line=svg.querySelector(".n7probe"), note=box.querySelector(".n7readout"), hint=note.textContent;
  const end=marks.length-1;
  function show(i,active=true) {
    const mark=marks[i];
    slider.setAttribute("aria-valuenow",i);
    slider.setAttribute("aria-valuetext",mark.detail);
    line.setAttribute("transform","translate("+mark.x+" 0)");
    line.querySelector("circle").setAttribute("cy",mark.y);
    line.setAttribute("visibility",active?"visible":"hidden");
    note.textContent=active?(mark.compact||mark.detail):hint;
  }
  function inspect(event) {
    const rect=svg.getBoundingClientRect();
    if (!rect.width || event.isPrimary===false) return;
    const x=(event.clientX-rect.left)*svg.viewBox.baseVal.width/rect.width;
    const distance=m=>Math.abs(m.x-x);
    show(marks.reduce((best,m,i)=>distance(m)<distance(marks[best])?i:best,0));
  }
  slider.onpointerdown=slider.onpointermove=inspect;
  slider.onpointerleave=e=>{if (e.pointerType==="mouse") show(end,false);};
  slider.onpointercancel=slider.onblur=()=>show(end,false);
  slider.onkeydown=e=>{
    const i=Number(slider.getAttribute("aria-valuenow"));
    const target={ArrowLeft:i-1,ArrowDown:i-1,ArrowRight:i+1,ArrowUp:i+1,Home:0,End:end,Escape:end}[e.key];
    if (!Number.isInteger(target)) return;
    e.preventDefault();
    show(Math.max(0,Math.min(end,target)),e.key!=="Escape");
  };
}
function n7Detail(f,benchmark,forecasts,data) {
  if (!f) return n7Muted("Too little matched history. Refresh with two years of completed prices.");
  const section=f.mode==="pooled"?"Pooled · "+f.universe+" stocks":"Single stock · no peer pooling";
  const comparison=f.residual==null?"Too few peers":n7PP(f.residual)+" vs "+f.peers+" peers";
  const block=(k,v)=>'<div><small>'+esc(k)+'</small><strong>'+esc(v)+'</strong></div>';
  return n7PriceChart(f,forecasts,data)+
    '<div class="n7meta">'+esc(section)+' · '+f.n+' prior windows</div>'+
    '<div class="n7stats">'+block("Chance of gain",n7Percent(f.net.p))+block("Chance to beat "+benchmark,n7Percent(f.excess.p))+
      block("Mean net return",pct(f.net.mean,2))+block("Mean vs "+benchmark,n7PP(f.excess.mean))+'</div>'+
    '<h3>Estimated return range</h3>'+n7Plot(f)+
    n7Muted("The dot marks the median. The vertical line marks zero. These are experimental estimates from past price moves. Losses can exceed the range.")+
    '<details><summary>What drives this estimate?</summary>'+
    n7Muted("The chart uses the last completed close as a stand-in for the unknown entry price. Only the marked holding periods have estimates. The return figures below the chart include the 0.30% cost.")+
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
    $("n7Body").innerHTML=n7Detail(forecasts.find(f=>f.h===h),benchmark,forecasts,data);
    n7BindPriceChart(box);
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
