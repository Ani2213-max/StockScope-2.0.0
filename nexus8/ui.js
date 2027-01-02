const N8=(()=>{
  "use strict";
  const E=N8Engine,B=N8Book,A=N8_ARCHIVE,scans=A.scans;
  const extras={Scan:'Scan stocks',Risk:'Portfolio risk',Factors:'Test strategies',Ledger:'Paper ledger',Tests:'Forecast test results'};
  const state={code:"US",symbol:"NVDA",h:10,imported:false,factor:'Momentum',query:'',limit:30,only:false,order:'rs'};
  const panels={},saved={},connected=location.protocol==="https:"&&location.hostname==="ani2213-max.github.io";
  const local=location.protocol==="http:"&&["127.0.0.1","localhost"].includes(location.hostname);
  const canRefresh=connected||local;
  const charts=new Map();
  let active=null,stamp=0,note='',busy=false,refreshTask=null,revision=0;
  const validHere=()=>view==='nexus'&&!!$('stockPage');
  const dateLabel=day=>new Date(day+'T12:00:00Z').toLocaleDateString('en-US',{timeZone:'UTC',month:'short',day:'numeric',year:'numeric'});
  const price=(v,currency)=>Number.isFinite(v)&&v>0?(currency==='CAD'?'C$':'US$')+fmt(v):'—';
  const fmt=(v,p=2)=>Number.isFinite(v)?v.toLocaleString("en-CA",{minimumFractionDigits:p,maximumFractionDigits:p}):'—';
  const pct=(x,p=1)=>Number.isFinite(x)?fmt(100*x,p)+'%':'—';
  const num=(v)=>Number.isFinite(v)?fmt(v,0):'—';
  const pin=(key,v)=>`data-${key}="${esc(v)}"`;
  const pick=(key,list,value,cls="npick")=>`<div class="${cls}">${list.map(item=>{
    const [v,title]=Array.isArray(item)?item:[item,item];
    return `<button type="button" ${pin(key,v)} aria-pressed="${value===v}">${esc(title)}</button>`;
  }).join('')}</div>`;
  const sel=(id,label,items,value)=>`<select id="${id}" aria-label="${label}">${items.map(([v,t])=>
    `<option value="${esc(v)}" ${v===value?'selected':''}>${esc(t)}</option>`).join("")}</select>`;
  const cell=(label,val,cls='')=>`<div><small>${label}</small><b class="nvalue ${cls}">${val}</b></div>`;
  const line=(title,detail,val,extra='')=>`<div class="nlist"><div>${title}<small>${detail}</small></div><div><b>${val}</b><small>${extra}</small></div></div>`;
  const pane=(title,body,cls='')=>`<section class="npane ${cls}">${title?'<h2>'+title+'</h2>':''}${body}</section>`;
  const info=(body,warning=false)=>`<div class="ninfo ${warning?'nw':''}">${body}</div>`;
  const all=code=>Object.keys(A.markets[code].calendar.sectors);
  function scope(code){return A.markets[code].calendar;}
  function getPanel(code){
    if(!saved[code]){
      const m=A.markets[code];
      saved[code]={live:false,data:{cal:E.calendar(m.calendar),days:[m.asof]}};
    }
    return panels[code]||saved[code];
  }
  function selectMarket(code){
    if(!['US','CA'].includes(code))return;
    state.code=code;state.imported=false;state.symbol=code==='US'?'NVDA':'RY.TO';state.query='';state.limit=30;
    if(!A.study[code].risks[state.factor])state.factor='Momentum';
  }
  function open(page='Forecast',symbol='',code=''){
    const arg={page,symbol,code};
    if(validHere())navigate(arg);else go('nexus',arg);
  }
  function dispose(id){
    charts.get(id)?.remove();charts.delete(id);
  }
  function cancelRefresh(){
    if(refreshTask)refreshTask.abort();
    refreshTask=null;busy=false;note='';
  }
  function destroy(){
    ultronReset();
    window.removeEventListener('scroll',queueMark);
    window.removeEventListener('resize',queueMark);
    cancelAnimationFrame(markFrame);markFrame=0;
    cancelRefresh();revision++;stamp++;active=null;
    for(const id of charts.keys())dispose(id);
    document.body.classList.remove('n8-on');
  }
  function plot(lines,id='n8chart'){
    dispose(id);
    const target=$(id);if(!target)return;
    const L=window.LightweightCharts;
    if(!L){target.innerText="Chart unavailable. The prices are still shown.";return;}
    const light=globalThis.document?.documentElement?.getAttribute?.('data-genesis-theme')==='light';
    const chart=L.createChart(target,{autoSize:true,layout:{background:{type:L.ColorType.Solid,color:light?'#ffffff':'#101b18'},textColor:light?'#405c50':'#a9beb6',fontSize:11,attributionLogo:true},
      rightPriceScale:{borderVisible:false,scaleMargins:{top:.1,bottom:.14}},grid:{vertLines:{visible:false},horzLines:{color:light?'#d7e1db':'#21332e'}},
      timeScale:{borderVisible:false,rightOffset:1,timeVisible:false,lockVisibleTimeRangeOnResize:true,fixLeftEdge:true},handleScroll:{vertTouchDrag:false},handleScale:{axisPressedMouseMove:true,pinch:true}});
    charts.set(id,chart);
    for(const [data,color,style,width] of lines){
      const series=chart.addSeries(L.LineSeries,{color:light?(style===2?'#6741bd':'#066042'):color,lineStyle:style,lineWidth:width,lastValueVisible:false,priceLineVisible:false,
        crosshairMarkerVisible:true,priceFormat:{type:'price',precision:2,minMove:.01}});
      series.setData(data);
    }
    chart.timeScale().fitContent();
  }
  // The existing central price path is the sole estimate. Do not extrapolate missing days.
  function possible(record,symbol,h,asof,sessions){
    const start=sessions.indexOf(asof);
    const f=record?.f,last=record?.s?.rows?.at(-1),days=record?.dates,paths=record?.paths;
    const amount=record?.range?.levels?.[1];
    if(start<0||!f||f.symbol!==symbol||f.h!==h||f.reference!==last?.close||f.asOf!==asof||last?.date!==asof||
      !Number.isFinite(last?.close)||last.close<=0||!Number.isFinite(amount)||amount<=0||
      !Array.isArray(days)||days.length!==h+1||!Array.isArray(paths)||paths.length!==days.length||
      paths.some((p,i)=>typeof p?.date!=='string'||p.date!==days[i]||p.date!==sessions[start+i+1]||
        !Number.isFinite(p.q?.[1])||p.q[1]<=0)||paths.at(-1).q[1]!==amount)return null;
    return {amount,end:days.at(-1),close:last.close,asof};
  }
  function historyGraph(r){
    const points=r.s.rows.slice(-59).filter(Boolean).map(x=>({time:x.date,value:x.close}));
    const path=[points.at(-1),...r.paths.map(t=>({time:t.date,value:t.q[1]}))];
    plot([[points,'#55e1ae',0,2],[path,'#bca6ff',2,2]]);
  }
  function tools(){
    const {code,h,symbol}=state;
    const options=all(code).map(k=>[k,k]);
    if(!all(code).includes(symbol)||state.imported)options.unshift(['',symbol||'Pick a stock']);
    return `<div class="ntools">${sel("n8stock","Choose a forecast stock",options,state.imported?'':symbol)}
      ${pick("h",[[5,'5D'],[10,'10D'],[21,'21D']],h)}</div>`;
  }
  function compare(){
    const {code,h}=state;
    const row=A.paired.find(x=>x.code===code&&x.h===h),m=row.metrics;
    const score=(k)=>fmt(m[k]?.brier,5);
    const best=Math.min(m.half.brier,m.expanding.brier),check=A.checks.find(x=>x.code===code&&x.h===h);
    const [lo,hi]=check.interval;
    return pane('Did stocks beat the market?',`<p>Historical error · ${h} sessions · ${num(row.common)} matched outcomes. A smaller Brier score is better.</p>
      <div class="ngrid">${cell('NEXUS 7',score('original'))}${cell('Paired',score('n7'),'nv') +cell('Base rate',score('expanding'))}</div>
      ${info((m.n7.brier<best?'Lower historical error here. Future improvement is unverified.':'A simple baseline did at least as well.')+' Paper research only.',true)}
      <p>Change vs NEXUS 7 · ${fmt(check.brierDifference,5)}. The 95% block bootstrap interval runs from ${fmt(lo,5)} to ${fmt(hi,5)}. ${lo>0?'Higher error in this replay.':hi<0?'Lower error in this replay.':'The direction is uncertain.'}</p>
      <details><summary>See coverage and all models</summary>
      <p>${num(row.attempted)} attempts across ${row.dates} dates. ${num(row.attempted-row.eligible)} had no eligible estimate. ${num(row.review)} needed review. ${num(row.settled)} settled. Empirical close band coverage was ${pct(row.intervalCoverage)}.</p>
      <table class="ntable"><thead><tr><th>Forecast</th><th>Brier</th><th>Log loss</th></tr></thead><tbody>
      ${Object.entries(m).map(([k,a])=>`<tr><td>${esc(({n7:'Paired',v1:'6.2',half:'50%',original:'NEXUS 7',cal:'Recalibrated',ticker:'Stock prior',expanding:'Base rate',scaled:'Scaled RS',trend:'+ Trend',sector:'+ Sector',reversal:'+ Reversal'})[k]||k)}</td><td>${score(k)}</td><td>${fmt(a.logLoss,5)}</td></tr>`).join('')}</tbody></table>
      <p>January 2023 through December 2026. Fixed current constituents and revised prices limit this replay. Adjustments and gaps can exclude results after issue. Rankings are exploratory.</p></details>`);
  }
  function refreshButton(kind='market'){
    const scan=kind==='scan',id=scan?'n8scanRefresh':kind==='ledger'?'n8ledgerRefresh':'n8refresh';
    return `<button type="button" id="${id}" ${canRefresh&&!busy?'':'disabled'}>${busy?'Checking…':scan?'Refresh scan':'Refresh market'}</button>`;
  }
  const guide=()=>connected?'<p>Refresh checks the entire study group and updates pending records. Only completed sessions before today are eligible.</p>':local?'<p>Using the local bridge. Refresh checks pending observations for this market.</p>':
    '<p>Display snapshot. Open StockScope in Safari at the official Pages address for market refreshes and paper tracking.</p>';
  function forecastFor(symbol,h=state.h){
    if(state.imported||symbol!==state.symbol||![5,10,21].includes(h)||!all(state.code).includes(symbol))return null;
    const snap=getPanel(state.code),d=snap.data,p=A.markets[state.code].display[symbol];
    const r=h===state.h&&active?.snap===snap&&active.f.symbol===symbol?active.record:
      snap.live?E.forecast(d,symbol,h):{...p[h],s:{rows:p.closes}};
    const point=possible(r,symbol,h,d.days.at(-1),d.cal.sessions);
    return point?{...point,h}:null;
  }
  function forecast(){
    const {code,h,symbol,imported}=state;
    if(!symbol)return info('Search for a company or choose a stock above.');
    if(imported)return info('Imported prices are for research only. No online forecast is attached to this file.');
    const market=A.markets[code],preview=market.display[symbol];
    if(!all(code).includes(symbol)||!preview){
      return pane('No price estimate for '+esc(symbol),forecastAccess(symbol)+'<p>You can still review its research below.</p>');
    }
    const snap=getPanel(code),d=snap.data,c=d.cal,asof=d.days.at(-1);
    const r=snap.live?E.forecast(d,symbol,h):{...preview[h],s:{rows:preview.closes}};
    const point=possible(r,symbol,h,asof,c.sessions);
    if(!point){
      return pane('No '+h+'-day estimate for '+esc(symbol),
        info('There is not enough verified data for this period. Try another period or refresh the market.',true)+
        `<div class="nbtns">${refreshButton()}</div>`);
    }
    const fresh=snap.live&&Date.now()-snap.earliest<=1500000&&Date.now()>=snap.earliest;
    const can=!!E.issue(snap,r.f,Date.now());
    active={snap,f:r.f,record:r};
    const value=price(point.amount,c.currency),last=price(point.close,c.currency);
    const end=dateLabel(point.end),start=dateLabel(point.asof);
    return pane('',`<div class="nsingle" aria-live="polite">
      <div><span class="ntag">Possible price</span><strong id="n8possible" class="nprice nv">${value}</strong><small>On ${end}</small></div>
      <div class="nright"><span class="ntag">${fresh?'Last close':'Saved close'}</span><b id="n8close">${last}</b><small>${start}</small></div>
      </div>
      <div id="n8chart" class="nchart" role="img" aria-label="${esc(symbol)}. Close ${last} on ${start}. Possible price ${value} on ${end}."></div>
      <div class="nlegend"><span class="ng">Past prices</span><span class="nv">Possible price</span></div>
      <p>This is one possibility based on past prices. It can be wrong.</p>
      <div id="n9Age" class="ninfo nw" hidden></div>
      ${typeof N9Review==='undefined'?'':N9Review.guide(code,h)}
      <div class="nbtns">${refreshButton()}<button type="button" class="nmain" id="n8record" ${can&&!busy?'':'disabled'}>Save to ledger</button></div>
      ${can?'':'<p class="nm">'+(canRefresh?'Refresh to check completed days and save an eligible price test here.':'Open the original site to refresh.')+'</p>'}`,'nhero');
  }
  function testDetails(){
    const {h,code,symbol}=state,c=scope(code);
    const tests=N9Review.historical(code,h)+'<section id="n9Audit" class="npane"></section>';
    if(!active)return tests+compare();
    const {record,f}=active,{dates,weights}=record;
    return tests+pane('How this estimate works',`<p>${esc(symbol)} · ${h} trading days. The trial waits one session, then runs from the ${dates[1]} open to the ${dates.at(-1)} close. The possible price uses the middle move from ${record.range.n} past periods in this stock.</p>
      <p>Paper returns include a modeled 0.30% round trip. The benchmark is gross.</p>
      <details><summary>What matched and what was excluded</summary>
        ${line('Relative strength','63 sessions vs '+esc(c.benchmark),pct(f.rs))}
        ${line('Market volatility','21 sessions, annualized',pct(f.vol),f.down?'Declining':'Rising or flat')}
        ${line('Historical excess','Weighted average, after costs',pct(f.excess.mean))}
        ${line('Eligible history',esc(f.mode)+' · '+f.universe+' stocks',f.n+' own','windows')}
        ${line('Flagged training rows','All stocks on this grid',num(record.reviewed))}
        ${weights?line('Effective dates','Concentration of historical weights',fmt(weights.effDates,1),'of '+weights.nDates):''}
        <h3>Largest historical contributions</h3>
        <p>The five highest weights in the excess-return distribution. A weight describes model influence. It does not measure the chance of a repeat.</p>
        ${record.contributors.slice(0,5).map(y=>line(esc(y.symbol)+' · '+pct(y.weight,2)+' weight',y.origin+' to '+y.exit,pct(y.value,2)+' excess','RS '+pct(y.rs))).join('')}
        <p>Price paths use this stock’s own close ratios through session ${h+1}. Probabilities use open-to-close returns and may borrow information from peers. Both screen for missing bars and adjustment changes.</p>
      </details>`)+compare();
  }
  function scan(){
    const {code,query,order}=state,m=scans[code],b=m.board;
    return pane('Market screener',`<div class="nline"><b>${num(m.rows.length)} listings</b><small>${esc(m.day)} · ${scope(code).currency}</small></div>
      <p>End-of-day snapshot from stock-screener. Includes funds and other securities. ${num(m.rows.filter(x=>x[4]!=null).length)} have relative strength ratings.</p>
      ${m.externalWarnings.length?'<p class="nw">Excluded stale outside reference · '+esc(m.externalWarnings.join(', '))+'</p>':''}
      <div class="ninput"><input id="n8search" aria-label="Ticker or company" type="search" autocomplete="off" placeholder="Search ticker or company" value="${esc(query)}"></div>
      ${sel('n8sort','Sort listings',[['rs','Relative strength · high first'],['az','Ticker · A to Z'],['score','Provider score · high first']],order)}
      <label class="ncheck"><input id="n8only" type="checkbox" ${state.only?'checked':''}>Only the ${all(code).length} stocks in the forecast study</label>
      <div class="nbtns">${refreshButton('scan')}</div><p>Refresh loads the latest published end-of-day files. The full market download can use significant mobile data.</p><p>Ratings are vendor research. A dash means missing. Stocks marked ◇ open in Forecast. All stocks open on this page with their research.</p>`)+
      `<div id="n8rows"></div>`+
      pane('Forward scoreboard',`<p>Five sessions vs ${esc(b.benchmark)} through ${esc(b.through)}. The provider labels these cohorts live. ${num(b.missing)} missing sessions. No StockScope cost correction or independent verification.</p>
      <details><summary>${num(b.cards.length)} active presets</summary>${b.cards.map(r=>line(esc(r.name),num(r.signal_dates)+' dates · '+num(r.excess_sample_size)+' scored vs benchmark'+(r.thin?' · thin':''),pct(r.beat_benchmark_rate),'beat rate')).join('')}</details>`);
  }
  function scanRows(){
    const {code,query,order,only,limit}=state,allS=new Set(all(code)),key=query.trim().toUpperCase();
    const matches=scans[code].rows.filter(x=>(!only||allS.has(x[0]))&&(!key||x[0].includes(key)||x[1].toUpperCase().includes(key)));
    const field=order==='score'?6:4;
    matches.sort((a,b)=>Number(b[0]===key)-Number(a[0]===key)||(order==='az'?0:(b[field]??-1)-(a[field]??-1))||a[0].localeCompare(b[0]));
    $('n8rows').innerHTML=pane(num(matches.length)+' results',matches.slice(0,limit).map(x=>
      line(`<button class="ntext" type="button" ${pin('listing',x[0])}>${esc(x[0])}${allS.has(x[0])?' ◇':''}<small>${esc(x[1])}</small></button>`,
      esc(x[2])+(x[7]?'':' · limited data'),fmt(x[3]),'RS '+num(x[4])+' · score '+num(x[6]))).join('')+
      (matches.length>limit?'<div class="nbtns"><button type="button" id="n8more">Show 30 more</button></div>':''));
  }
  function factors(){
    const v=A.study[state.code];
    return pane('Factor validation',`<p>${v.periods} consecutive five-session periods · local returns. Rank IC measures whether higher scores preceded higher returns. Zero means no rank correlation.</p>
       <table class="ntable"><thead><tr><th>Signal</th><th>Rank IC</th><th>FDR q</th><th>Q5 − Q1</th></tr></thead><tbody>
       ${v.diagnostics.map(x=>`<tr><td>${esc(x.name)}</td><td>${fmt(x.ic,3)}</td><td>${fmt(x.q,3)}</td><td>${pct(x.spread,2)}</td></tr>`).join('')}</tbody></table>
       ${info('Research only · '+v.diagnostics.filter(x=>x.researchGate).length+' of 5 cleared all checks in this market.',true)}
       <p>The spread compares the highest and lowest fifths. Small samples and repeated comparisons can produce apparent winners. The test requires 200 valid dates, both halves positive with robust t ≥ 1.96, and q ≤ 0.05 across both markets.</p>`)+
       v.diagnostics.map(x=>pane(esc(x.name),`<div class="ngrid">${cell('First half',fmt(x.halves[0],3))+cell('Last half',fmt(x.halves[1],3))+cell('HAC t',fmt(x.t,2))}</div>
       <p>Mean five-session excess by fifth, lowest score first. Each stock pays 0.30% against the gross benchmark.</p>
       <table class="ntable"><thead><tr>${x.quintiles.map((_,i)=>'<th>Q'+(i+1)+'</th>').join('')}</tr></thead>
       <tbody><tr>${x.quintiles.map(z=>'<td>'+pct(z,2)+'</td>').join('')}</tr></tbody></table>`)).join('')+
       info('Vibe-Trading supplies the three price factors. Alphalens measures ranking quality. AlphaSift statistics screen for weak evidence. None of these scores changes the paper forecast.');
  }
  function risk(){
    const {code,factor}=state,v=A.study[code],b=scope(code).benchmark,r=v.risks[factor];
    const sample=N8_RISK[code],bands=sample.rows[factor],range=(pair,fn)=>pair.map(n=>fn(n)).join(' to ');
    return pane("Historical risk",`${sel("n8strategy","Research portfolio",Object.keys(v.risks).map(k=>[k,k]),factor)}
       <p>${v.firstEntry} to ${v.end} · ${scope(code).currency} · growth of 100</p>
       <div id="n8riskchart" class="nchart" role="img" aria-label="Relative growth vs local benchmark"></div>
       <div class="nlegend"><span class="ng">${esc(factor)}</span>${factor===b?'':'<span class="nv">'+esc(b)+'</span>'}</div>
       <div class="ngrid">${cell('Total',pct(r.total),'ng')+cell('Drawdown',pct(r.maxDD),'nr')+cell('Sharpe',fmt(r.sharpe))}</div>
       <p>Estimated 95% ranges from repeated simulations</p>
       <p>Sharpe ratio · ${range(bands.sharpe,fmt)}<br>Worst fall · ${range(bands.drawdown,pct)}</p>
       ${Number.isFinite(bands.doubleCostTotal)?'<p>If trading costs doubled to 0.60% per round trip, the total return would have been '+pct(bands.doubleCostTotal)+'.</p>':''}
       <details><summary>How the ranges were calculated</summary>
         <p>We resampled ${sample.days} daily returns in blocks of ${sample.block} trading days, ${num(sample.draws)} times. The middle 95% of these simulations shows how much the result depends on the sequence of returns. Each simulation starts with the same amount. These ranges cannot account for how stocks were selected or for future events.</p>
       </details>
       <p>Annualized volatility ${pct(r.volatility)} · Annualized growth ${pct(r.annual)}. Daily risk from QuantStats, zero risk-free rate. Chart samples every fifth close.</p>
       <details><summary>What C$1,000 would have tracked</summary>
       <p>Hypothetical ending value <b>C$${fmt(r.cad1000)}</b>. ${code==='US'?'Converted using reference USD/CAD marks of '+fmt(v.fx[0],4)+' and '+fmt(v.fx[1],4)+'. FX spread excluded.':''} Fractional units, no tax. No actual trades.</p>
       ${[10,30,50].map(k=>line(k+' bp per round trip',factor===b?'Passive gross control':'Local cumulative return',pct(r.endingMultipliers[k]-1))).join('')}</details>
       <p>Five-session portfolios exit to cash, including overnight before the next entry. Each complete round trip costs 0.30%. The passive control stays invested with no cost.</p>`)+
      pane("All portfolios",`<table class="ntable"><thead><tr><th>Method</th><th>Total</th><th>Worst fall</th></tr></thead>
      <tbody>${Object.entries(v.risks).map(([k,y])=>`<tr class="${k===factor?'selected':''}"><td>${esc(k)}</td><td>${pct(y.total)}</td><td>${pct(y.maxDD)}</td></tr>`).join('')}</tbody></table>
      <p>Adjusted-price simulation, fixed stock list. These results are sensitive to costs, selection and revised prices. They do not establish future returns.</p>`)+
      pane('Minimum variance example',`<p>As of ${v.asOf} · skfolio · 252 daily returns. Long only. At most 20% per listing and 40% per sector. Estimated historical volatility ${pct(v.volatility)}.</p>
      ${Object.entries(v.weights).sort((a,b)=>b[1]-a[1]).map(([s,w])=>`<div class="ndetail"><div class="nline"><b>${esc(s)}</b><span>${pct(w)}</span></div><span class="nbar"><i style="width:${Math.min(100,w*500)}%"></i></span></div>`).join('')}
      <p>Bars compare weights with the 20% cap. This example uses historical risk alone and ignores your holdings.</p>`);
  }
  function plotRisk(){
    const {code,factor}=state,c=A.study[code].chart,b=scope(code).benchmark;
    const points=n=>c.nav[n].map((x,i)=>({time:c.dates[i],value:100*x}));
    plot([[points(factor),'#55e1ae',0,2],...(factor===b?[]:[[points(b),'#bca6ff',2,2]])],'n8riskchart');
  }
  async function book(ticket){
    try{
      const {code,h}=state,id=scope(code).id;
      const allRows=await B.list();
      if(ticket!==stamp||!$('n8book'))return;
      const rows=allRows.filter(p=>p.calendarId===id&&p.h===h).sort((a,b)=>b.issuedAt-a.issuedAt);
      const s=E.summary(rows),quality=N8Calibration.report(rows,id,h,scope(code).benchmark);
      $('n8book').innerHTML=pane('Forward paper ledger',`<div class="nline"><span class="ntag">${code} · ${h} sessions</span><small>${num(s.total)} saved</small></div>
       <div class="ngrid">${cell('Pending',s.total-s.n-s.review)+cell('Settled',s.n)+cell('Review',s.review)}</div>
       ${s.n?'<div class="ngrid">'+cell('Beat rate',pct(s.hit))+cell('Brier',fmt(s.brier,4))+cell('Avg excess',pct(s.excess))+'</div>':''}
       <details id="n8Calibration"><summary>Did the forecasts beat the usual rate?</summary>
       <p>${quality.n} matched results across ${quality.dates} forecast dates. ${quality.excluded} completed records were left out.</p>
       ${quality.n?line('Brier error','Smaller is better',fmt(quality.model,5),'Usual rate '+fmt(quality.baseline,5))+
         line('Brier skill','Above zero beats the usual rate',pct(quality.skill,2))+
         line('Calibration slope','A well-scaled forecast is near 1',fmt(quality.slope,2))+
         '<p>Effective dates by weight · '+fmt(quality.effectiveDates,1)+'. Several stocks can share a date and time periods can overlap. These results are not independent. A dash means the comparison cannot be measured.</p>':
         '<p>No usable results yet. This check only uses past forecasts after their outcomes are known.</p>'}
       <p>The comparison uses each stock’s historical rate of beating its benchmark, saved before entry. These figures describe your saved examples. They cannot establish a trading advantage.</p></details>
       <p>Only refreshed estimates saved before entry can settle. A new market refresh rechecks pending outcomes. Changes in dates, adjustment factors and missing prices are held for review.</p>
       <div class="nbtns">${refreshButton('ledger')}<button id="n8archive">NEXUS 7 history</button><button id="n8export" ${allRows.length?'':'disabled'}>Export all JSON</button></div>${guide()}`)+
       (rows.length?rows.map(x=>pane(esc(x.symbol)+' · '+esc(x.status),`<p>Signal ${esc(x.asOf)} · ${x.h} sessions · compared with ${esc(x.benchmark)}</p>
       <p>Scheduled ${esc(x.expected[2])} to ${esc(x.expected.at(-1))}</p>${x.reason?info(esc(x.reason),true):''}
       ${x.status==='settled'?line('Net',pct(x.net),'Excess',pct(x.excess)):''}`)).join(''):
       info('No saved observations in this view. Refresh a market in Forecast and save a paper estimate. Historical simulations are kept separate.'));
    }catch(e){if(ticket===stamp&&$('n8book'))$('n8book').innerHTML=info(esc(e.message),true);}
  }
  async function refresh(type='market'){
    if(busy||!canRefresh)return;
    const {code,symbol,h,imported}=state,scanOnly=type==='scan';
    // Ledger refreshes can still check the study when a research-only listing is on screen.
    const focus=all(code).includes(symbol)?symbol:all(code)[0];
    const ac=new AbortController(),timer=setTimeout(()=>ac.abort(),110000);
    refreshTask=ac;busy=true;note='Checking '+code+' '+type+'…';
    if(!scanOnly)delete panels[code];
    redraw();
    const current=()=>validHere()&&refreshTask===ac&&state.code===code&&state.symbol===symbol;
    try{
      let data;
      if(connected){
        const tick=(n,total)=>{
          if(!current())return;
          note="Checking "+code+" "+(scanOnly?"scan files":"price histories")+" · "+n+" of "+total;
          showNote();
        };
        data=scanOnly?await N8Safari.scan(code,ac.signal,tick):await N8Safari.market(A.markets[code],ac.signal,tick);
      }else{
        const reply=await fetch('./data/'+type+'/'+code,{cache:'no-store',headers:{'X-StockScope':'8'},signal:ac.signal});
        if(!reply.ok||!reply.headers.get('content-type')?.startsWith('application/json'))throw Error('The local feed is unavailable.');
        data=await reply.json();
      }
      if(!current())return;
      if(!scanOnly){
        const snap=E.fresh(A.markets[code],data,focus,Date.now());
        if(snap.data.days.at(-1)<A.markets[code].asof)throw Error("Older than embedded snapshot.");
        panels[code]=snap;
        note=code+' checked. Prices through '+snap.data.days.at(-1)+'.';
        try{
          const eligible=symbol===focus&&!imported&&state.h===h&&!state.imported;
          const record=eligible?E.forecast(snap.data,symbol,h):null;
          const outcome=await N9Tracker.refresh(snap,record,Date.now());
          if(current()&&outcome)note+=' '+outcome;
        }catch{if(current())note+=' Price test unavailable.';}
        try{await B.settle(snap,Date.now());}catch(e){if(current())note+=' Ledger unavailable.';}
      }else{
        if(data.code!==code||data.day<scans[code].day||!data.rows?.length||!data.board)throw Error('Outdated or incomplete scan.');
        scans[code]=data;note=code+' screener updated through '+data.day+'.';
      }
    }catch(e){if(current())note=code+' refresh failed. '+e.message+' Saved data retained.';}
    finally{
      clearTimeout(timer);ac.abort();
      if(current()){refreshTask=null;busy=false;redraw();}
    }
  }
  async function save(){
    if(!active||busy)return;
    const {snap,f}=active,p=E.issue(snap,f,Date.now()),ticket=revision;
    if(!p){note='Refresh before saving.';redraw();return;}
    let message;
    try{await B.record(p);message='Saved '+f.symbol+' · '+f.h+' sessions on '+p.issuedDay+'.';}
    catch(e){message=e.message;}
    if(validHere()&&ticket===revision){note=message;redraw();}
  }
  async function download(){
    const list=await B.list(),file=new Blob([JSON.stringify(list,null,2)],{type:'application/json'});
    const a=document.createElement('a');a.href=URL.createObjectURL(file);a.download='StockScope-NEXUS10-ledger.json';a.click();
    setTimeout(()=>URL.revokeObjectURL(a.href),10000);
  }
  function showNote(){
    for(const e of document.querySelectorAll('#stockPage [data-progress]')){
      e.textContent=note;e.hidden=!note;
    }
  }
  function drawExtra(page){
    const host=$('n8'+page);
    if(!host?.open)return;
    const box=host.querySelector('[data-body]');
    try{
      box.innerHTML=(page==='Scan'||page==='Ledger'?'<div class="ninfo" data-progress role="status" hidden></div>':'')+
        (page==='Scan'?scan():page==='Risk'?risk():page==='Factors'?factors():page==='Tests'?testDetails():
        pick("h",[[5,'5 days'],[10,'10 days'],[21,'21 days']],state.h)+'<div id="n8book" aria-live="polite"></div>');
      if(page==='Risk')plotRisk();
      if(page==='Scan')scanRows();
      if(page==='Ledger')book(++stamp);
      if(page==='Tests')N9Review.update(scope(state.code).id,state.symbol,state.h,forecastFor(state.symbol));
      showNote();
    }catch(e){box.innerHTML=info(esc(e.message),true);}
  }
  function redraw(){
    if(!validHere())return;
    ultronUpdateForecast();
    dispose('n8chart');active=null;
    const root=$('n8');
    try{
      const {symbol,code}=state;
      root.innerHTML=`<div class="nh"><h2>Forecast</h2>${pick("market",[["US","US"],["CA","Canada"]],code)}</div>
        ${tools()}<div class="ninfo" id="n8progress" data-progress role="status" hidden></div>
        ${forecast()}`;
      if(active){
        historyGraph(active.record);
        if(ultronSession?.r?.symbol===symbol)N9Review.dates(ultronSession.r);
        N9Review.update(scope(code).id,symbol,state.h,forecastFor(symbol));
      }
    }catch(e){
      active=null;root.innerHTML=tools()+info("Forecast unavailable. "+esc(e.message),true);
    }
    $('researchHeading').textContent=state.symbol?'Research · '+state.symbol:'Research';
    $('studyGroup').textContent=(state.code==='CA'?'Canada':'US')+' · Market tools';
    for(const page of Object.keys(extras))drawExtra(page);
    queueMark();
    showNote();
  }
  // A single selection owns both sections. Edits clear stale forecasts immediately.
  function syncStock(symbol,imported=false){
    ultronReset();
    cancelRefresh();revision++;
    if(symbol){
      const code=isCanadian(symbol)?'CA':'US';
      if(code!==state.code)selectMarket(code);
    }
    state.symbol=symbol;state.imported=imported;
    redraw();
  }
  let markFrame=0;
  function queueMark(){
    if(!markFrame)markFrame=requestAnimationFrame(markSection);
  }
  function markSection(){
    markFrame=0;
    if(!validHere())return;
    const nav=$('stockPage').querySelector('.stockJumps');
    const edge=nav.offsetHeight+24;
    const at=id=>$(id)?.getBoundingClientRect();
    const chart=at('marketPanel'),news=at('linkedPanel');
    const bottom=window.scrollY>0&&window.scrollY+window.innerHeight>=document.documentElement.scrollHeight-2;
    const section=at('n8tools').top<=edge||bottom?'More':
      chart?.height&&chart.top<=edge?'Chart':
      news&&news.top<=edge&&news.bottom>edge?'News':
      at('stockResearch').top<=edge?'Research':'Forecast';
    const tab=['Research','Chart','News'].includes(section)?'research':'nexus';
    for(const b of nav.querySelectorAll('[data-jump]')){
      if(b.dataset.jump===section)b.setAttribute('aria-current','location');
      else b.removeAttribute('aria-current');
    }
    for(const b of $('tabs').querySelectorAll('[data-tab]')){
      if(b.dataset.tab===tab)b.setAttribute('aria-current','page');
      else b.removeAttribute('aria-current');
    }
  }
  function jump(page){
    const dest={Forecast:'stockPage',Research:'stockResearch',News:'linkedPanel',Chart:'marketPanel',More:'n8tools'};
    const target=$(dest[page]||'n8'+page)||$('stockResearch');
    if(Object.hasOwn(extras,page)&&target&&!target.open)target.open=true;
    target?.scrollIntoView({block:'start'});
    if(page==='Forecast')window.scrollTo(0,0);
  }
  function navigate({page='Forecast',symbol='',code=''}={},first=false){
    const switched=code&&state.code!==code;
    if(switched)selectMarket(code);
    if(symbol||first||switched){
      const next=symbol||(!state.imported&&state.symbol)||(state.code==='CA'?'RY.TO':'NVDA');
      // A default selection must not create a paper observation, watchlist event or saved verdict.
      runResearch(next,null,null,false,!symbol);
    }
    if(first&&page==='Research'&&!symbol)window.scrollTo(0,0);
    else jump(page);
  }
  function render(arg){
    document.body.classList.add('n8-on');
    mountStockPage();
    N10.mount();
    window.addEventListener('scroll',queueMark,{passive:true});
    window.addEventListener('resize',queueMark);
    const root=$('stockPage');
    $('n8tools').innerHTML='<h2 id="studyGroup"></h2>'+
      Object.entries(extras).map(([key,title])=>`<details id="n8${key}"><summary data-page="${key}">${title}</summary><div data-body></div></details>`).join('');
    for(const page of Object.keys(extras)){
      const box=$('n8'+page);
      box.ontoggle=()=>{
        if(!box.isConnected)return;
        if(box.open)drawExtra(page);
        else{
          if(page==='Risk')dispose('n8riskchart');
          if(page==='Ledger')stamp++;
          box.querySelector('[data-body]').replaceChildren();
        }
      };
    }
    root.addEventListener('click',e=>{
      const btn=e.target.closest('button');if(!btn)return;
      const d=btn.dataset;
      if(d.jump)return jump(d.jump);
      if(d.market){
        if(d.market!==state.code)navigate({code:d.market});
        return;
      }
      if(d.h){
        const h=Number(d.h);if(![5,10,21].includes(h)||h===state.h)return;
        state.h=h;revision++;if(!busy)note='';redraw();return;
      }
      if(d.listing){runResearch(d.listing);return;}
      if(btn.id==='n8detail'){
        state.only=false;state.query=state.symbol;state.limit=30;
        drawExtra('Scan');jump('Scan');return;
      }
      if(btn.id==='n8refresh'||btn.id==='n8ledgerRefresh')return refresh();
      if(btn.id==='n8scanRefresh')return refresh('scan');
      if(btn.id==='n8record')return save();
      if(btn.id==='n8export')return download();
      if(btn.id==='n8archive')return go('archive');
      if(btn.id==='n8more'){state.limit+=30;scanRows();}
    });
    root.addEventListener('change',e=>{
      const {id,value,checked}=e.target;
      if(id==='n8stock'&&value)runResearch(value);
      if(id==='n8strategy'){state.factor=value;drawExtra('Risk');}
      if(id==='n8sort'){state.order=value;state.limit=30;scanRows();}
      if(id==='n8only'){state.only=checked;state.limit=30;scanRows();}
    });
    root.addEventListener('input',e=>{if(e.target.id==='n8search'){state.query=e.target.value;state.limit=30;scanRows();}});
    navigate(arg||{},true);
  }
  return Object.freeze({render,open,navigate,syncStock,destroy,forecastFor,refreshTheme:redraw});
})();
