const N8=(()=>{
  "use strict";
  const E=N8Engine,B=N8Book,A=N8_ARCHIVE,scans=A.scans;
  const tabs=['Forecast','Scan','Factors','Risk','Ledger'];
  const state={code:"US",symbol:"NVDA",h:10,page:'Forecast',factor:'Momentum',query:'',limit:30,only:false,order:'rs'};
  const panels={},saved={},connected=location.protocol==="https:"&&location.hostname==="ani2213-max.github.io";
  const local=location.protocol==="http:"&&["127.0.0.1","localhost"].includes(location.hostname);
  const canRefresh=connected||local;
  let chart=null,active=null,stamp=0,note='',busy=false;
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
      saved[code]={live:false,data:{cal:m.calendar,days:[m.asof]}};
    }
    return panels[code]||saved[code];
  }
  function selectMarket(code){
    if(!['US','CA'].includes(code))return;
    state.code=code;state.symbol=code==='US'?'NVDA':'RY.TO';state.query='';state.limit=30;
    if(!A.study[code].risks[state.factor])state.factor='Momentum';
  }
  function open(page='Forecast',symbol='',code=''){
    if(code&&code!==state.code)selectMarket(code);
    if(symbol){
      const c=['US','CA'].find(c=>all(c).includes(symbol));
      if(c){if(c!==state.code)selectMarket(c);state.symbol=symbol;}
      else{selectMarket(/\.(TO|V)$/.test(symbol)?'CA':'US');page='Scan';state.query=symbol;}
    }
    state.page=page;note='';go('nexus');
  }
  function destroy(){chart?.remove();chart=null;active=null;stamp++;document.body.classList.remove("n8-on");}
  function plot(lines){
    const target=$('n8chart');if(!target)return;
    const L=window.LightweightCharts;
    if(!L){target.innerText="Chart unavailable. Values are shown below.";return;}
    chart=L.createChart(target,{autoSize:true,layout:{background:{type:L.ColorType.Solid,color:'#101b18'},textColor:'#a9beb6',fontSize:11,attributionLogo:true},
      rightPriceScale:{borderVisible:false,scaleMargins:{top:.1,bottom:.14}},grid:{vertLines:{visible:false},horzLines:{color:'#21332e'}},
      timeScale:{borderVisible:false,rightOffset:1,timeVisible:false,fixLeftEdge:true},handleScroll:{vertTouchDrag:false},handleScale:{axisPressedMouseMove:true,pinch:true}});
    for(const [data,color,style,width] of lines){
      const series=chart.addSeries(L.LineSeries,{color,lineStyle:style,lineWidth:width,lastValueVisible:false,priceLineVisible:false,
        crosshairMarkerVisible:true,priceFormat:{type:'price',precision:2,minMove:.01}});
      series.setData(data);
    }
    chart.timeScale().fitContent();
  }
  function historyGraph(r){
    const points=r.s.rows.slice(-59).filter(Boolean).map(x=>({time:x.date,value:x.close}));
    const last=points.at(-1);
    plot([[points,'#55e1ae',0,2],...[0,2,1].map(k=>[[last,...r.paths.map(t=>({time:t.date,value:t.q[k]}))],
      k===1?'#bca6ff':'#95aaa4',k===1?2:1,k===1?2:1])]);
  }
  function tools(){
    const {code,h,symbol}=state;
    return `<div class="ntools">${sel("n8stock","Forecast listing",all(code).map(k=>[k,k]),symbol)}
      ${pick("h",[[5,'5D'],[10,'10D'],[21,'21D']],h)}</div>`;
  }
  function compare(){
    const {code,h}=state;
    const row=A.paired.find(x=>x.code===code&&x.h===h),m=row.metrics;
    const score=(k)=>fmt(m[k]?.brier,5);
    const best=Math.min(m.half.brier,m.expanding.brier),check=A.checks.find(x=>x.code===code&&x.h===h);
    const [lo,hi]=check.interval;
    return pane('Does it beat a simple forecast?',`<p>Historical error · ${h} sessions · ${num(row.common)} matched outcomes. A smaller Brier score is better.</p>
      <div class="ngrid">${cell('NEXUS 7',score('original'))}${cell('Paired',score('n7'),'nv') +cell('Base rate',score('expanding'))}</div>
      ${info((m.n7.brier<best?'Lower historical error here. Future improvement is unverified.':'A simple baseline did at least as well.')+' Paper research only.',true)}
      <p>Change vs NEXUS 7 · ${fmt(check.brierDifference,5)}. The 95% block bootstrap interval runs from ${fmt(lo,5)} to ${fmt(hi,5)}. ${lo>0?'Higher error in this replay.':hi<0?'Lower error in this replay.':'The direction is uncertain.'}</p>
      <details><summary>See coverage and all models</summary>
      <p>${num(row.attempted)} attempts across ${row.dates} dates. ${num(row.attempted-row.eligible)} had no eligible estimate. ${num(row.review)} needed review. ${num(row.settled)} settled. Empirical close band coverage was ${pct(row.intervalCoverage)}.</p>
      <table class="ntable"><thead><tr><th>Forecast</th><th>Brier</th><th>Log loss</th></tr></thead><tbody>
      ${Object.entries(m).map(([k,a])=>`<tr><td>${esc(({n7:'Paired',v1:'6.2',half:'50%',original:'NEXUS 7',cal:'Recalibrated',ticker:'Stock prior',expanding:'Base rate',scaled:'Scaled RS',trend:'+ Trend',sector:'+ Sector',reversal:'+ Reversal'})[k]||k)}</td><td>${score(k)}</td><td>${fmt(a.logLoss,5)}</td></tr>`).join('')}</tbody></table>
      <p>January 2023 through December 2026. Fixed current constituents and revised prices limit this replay. Adjustments and gaps can exclude results after issue. Rankings are exploratory.</p></details>`);
  }
  function refreshButton(scan=false){
    return `<button id="n8refresh" type="button" ${canRefresh&&!busy?'':'disabled'}>${busy?'Checking…':scan?'Refresh scan':'Refresh market'}</button>`;
  }
  const guide=()=>connected?'<p>Refresh checks the entire study group and updates pending records. Only completed sessions before today are eligible.</p>':local?'<p>Using the local bridge. Refresh checks pending observations for this market.</p>':
    '<p>Display snapshot. Open StockScope in Safari at the official Pages address for market refreshes and paper tracking.</p>';
  function forecast(){
    const {code,h,symbol}=state;
    const snap=getPanel(code),d=snap.data,c=d.cal,asof=d.days.at(-1);
    const preview=A.markets[code].display[symbol];
    const record=snap.live?E.forecast(d,symbol,h):{...preview[h],s:{rows:preview.closes}};
    const mode=snap.live?(Date.now()-snap.earliest>1500000?'Expired refresh':'Refreshed'):'Snapshot';
    const label=`<div class="nline"><div><span class="ntag">${esc(symbol)} · ${c.currency}</span>
        <span class="nprice">${fmt(record.s.rows.at(-1)?.close)}</span></div>
        <div class="nright"><span class="ntag">${mode}</span><small>${asof}</small></div></div>`;
    if(!record.f)return tools()+pane('',label+info(esc(record.error)+'. '+record.n+' eligible historical windows. A minimum of '+(h===21?12:20)+' is required.',true)+
      `<div class="nbtns">${refreshButton()}</div>`+guide())+compare();
    const {f,range,dates,weights}=record,q=range.levels;
    const can=!!E.issue(snap,f,Date.now());
    active={snap,f,record};
    return tools()+pane('',label+`<div id="n8chart" class="nchart" role="img" aria-label="Recent closes and empirical price scenarios ending ${dates.at(-1)}"></div>
      <div class="nlegend"><span class="ng">Close</span><span class="nv">Median</span><span>10th–90th</span></div>
      <div class="ngrid">${cell('Lower',fmt(q[0]))+cell('Median',fmt(q[1]),'nv')+cell('Upper',fmt(q[2]))}</div>
      <p>Possible close on <b>${dates.at(-1)}</b> · ${c.currency}. Based on ${range.n} earlier paths in ${esc(symbol)}. The lines show historical percentiles, with no guaranteed coverage.</p>`,'nhero')+
    pane('Paper forecast',`<div class="nline"><small>${h} sessions · ${esc(c.benchmark)} comparison</small><span class="npaper">Experimental</span></div>
      <div class="ngrid two">${cell('Chance of net gain',pct(f.net.p),'ng')+cell('Chance of beating '+esc(c.benchmark),pct(f.excess.p),'nv')}</div>
      <p>Paper window from the ${dates[1]} open to the ${dates.at(-1)} close. The stock pays a modeled 0.30% round trip. The benchmark is gross.</p>
      <div class="nbtns">${refreshButton()}<button type="button" class="nmain" id="n8record" ${can&&!busy?'':'disabled'}>Save to ledger</button></div>${guide()}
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
      </details>`)+compare()+`<div class="nbtns"><button id="n8research">Open ${esc(symbol)} in Research</button><button id="n8archive">NEXUS 7 history</button></div>`;
  }
  function scan(){
    const {code,query,order}=state,m=scans[code],b=m.board;
    return pane('Market screener',`<div class="nline"><b>${num(m.rows.length)} listings</b><small>${esc(m.day)} · ${scope(code).currency}</small></div>
      <p>End-of-day snapshot from stock-screener. Includes funds and other securities. ${num(m.rows.filter(x=>x[4]!=null).length)} have relative strength ratings.</p>
      ${m.externalWarnings.length?'<p class="nw">Excluded stale outside reference · '+esc(m.externalWarnings.join(', '))+'</p>':''}
      <div class="ninput"><input id="n8search" aria-label="Ticker or company" type="search" autocomplete="off" placeholder="Search ticker or company" value="${esc(query)}"></div>
      ${sel('n8sort','Sort listings',[['rs','Relative strength · high first'],['az','Ticker · A to Z'],['score','Provider score · high first']],order)}
      <label class="ncheck"><input id="n8only" type="checkbox" ${state.only?'checked':''}>Only the ${all(code).length} stocks in the forecast study</label>
      <div class="nbtns">${refreshButton(true)}</div><p>Refresh loads the latest published end-of-day files. The full market download can use significant mobile data.</p><p>Ratings are vendor research. A dash means missing. Stocks marked ◇ open in Forecast. Others open in Research.</p>`)+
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
    return pane("Historical risk",`${sel("n8strategy","Research portfolio",Object.keys(v.risks).map(k=>[k,k]),factor)}
       <p>${v.firstEntry} to ${v.end} · ${scope(code).currency} · growth of 100</p>
       <div id="n8chart" class="nchart" role="img" aria-label="Relative growth vs local benchmark"></div>
       <div class="nlegend"><span class="ng">${esc(factor)}</span>${factor===b?'':'<span class="nv">'+esc(b)+'</span>'}</div>
       <div class="ngrid">${cell('Total',pct(r.total),'ng')+cell('Drawdown',pct(r.maxDD),'nr')+cell('Sharpe',fmt(r.sharpe))}</div>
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
    plot([[points(factor),'#55e1ae',0,2],...(factor===b?[]:[[points(b),'#bca6ff',2,2]])]);
  }
  async function book(ticket){
    try{
      const {code,h}=state,id=scope(code).id;
      const allRows=await B.list();
      if(ticket!==stamp||!$('n8book'))return;
      const rows=allRows.filter(p=>p.calendarId===id&&p.h===h).sort((a,b)=>b.issuedAt-a.issuedAt);
      const s=E.summary(rows);
      $('n8book').innerHTML=pane('Forward paper ledger',`<div class="nline"><span class="ntag">${code} · ${h} sessions</span><small>${num(s.total)} saved</small></div>
       <div class="ngrid">${cell('Pending',s.total-s.n-s.review)+cell('Settled',s.n)+cell('Review',s.review)}</div>
       ${s.n?'<div class="ngrid">'+cell('Beat rate',pct(s.hit))+cell('Brier',fmt(s.brier,4))+cell('Avg excess',pct(s.excess))+'</div>':''}
       <p>Only refreshed estimates saved before entry can settle. A new market refresh rechecks pending outcomes. Changes in dates, adjustment factors and missing prices are held for review.</p>
       <div class="nbtns">${refreshButton()}<button id="n8archive">NEXUS 7 history</button><button id="n8export" ${allRows.length?'':'disabled'}>Export all JSON</button></div>${guide()}`)+
       (rows.length?rows.map(x=>pane(esc(x.symbol)+' · '+esc(x.status),`<p>Signal ${esc(x.asOf)} · ${x.h} sessions · probability of beating ${esc(x.benchmark)} ${pct(x.p)}</p>
       <p>Scheduled ${esc(x.expected[2])} to ${esc(x.expected.at(-1))}</p>${x.reason?info(esc(x.reason),true):''}
       ${x.status==='settled'?line('Net',pct(x.net),'Excess',pct(x.excess)):''}`)).join(''):
       info('No saved observations in this view. Refresh a market in Forecast and save a paper estimate. Historical simulations are kept separate.'));
    }catch(e){if(ticket===stamp&&$('n8book'))$('n8book').innerHTML=info(esc(e.message),true);}
  }
  async function refresh(){
    if(busy||!canRefresh)return;
    const {code,page,symbol}=state,type=page==='Scan'?'scan':'market';
    busy=true;note='Checking '+code+' '+type+'…';render();
    if(type==='market')delete panels[code];
    const ac=new AbortController(),timer=setTimeout(()=>ac.abort(),110000);
    try{
      let data;
      if(connected){
        const tick=(n,total)=>{
          note="Checking "+code+" "+(type==="scan"?"scan files":"price histories")+" · "+n+" of "+total;
          const p=$("n8progress");if(p)p.textContent=note;
        };
        data=type==="scan"?await N8Safari.scan(code,ac.signal,tick):await N8Safari.market(A.markets[code],ac.signal,tick);
      }else{
      const reply=await fetch('./data/'+type+'/'+code,{cache:'no-store',headers:{'X-StockScope':'8'},signal:ac.signal});
      if(!reply.ok||!reply.headers.get('content-type')?.startsWith('application/json'))throw Error('The local feed is unavailable.');
      data=await reply.json();
      }
      if(type==='market'){
        const snap=E.fresh(A.markets[code],data,symbol,Date.now());
        if(snap.data.days.at(-1)<A.markets[code].asof)throw Error("Older than embedded snapshot.");
        panels[code]=snap;
        note=code+' checked. Eligible through '+snap.data.days.at(-1)+'.';
        try{await B.settle(snap,Date.now());}catch(e){note+=' Ledger unavailable.';}
      }else{
        if(data.code!==code||data.day<scans[code].day||!data.rows?.length||!data.board)throw Error('Outdated or incomplete scan.');
        scans[code]=data;note=code+' screener updated through '+data.day+'.';
      }
    }catch(e){note=code+' refresh failed. '+e.message+' Snapshot retained.';}
    finally{ac.abort();clearTimeout(timer);busy=false;if(view==='nexus')render();}
  }
  async function save(){
    if(!active||busy)return;
    const {snap,f}=active,p=E.issue(snap,f,Date.now());
    if(!p){note='Refresh required before recording.';render();return;}
    try{await B.record(p);note='Saved '+f.symbol+' · '+f.h+' sessions on '+p.issuedDay+'.';}
    catch(e){note=e.message;}
    if(view==='nexus')render();
  }
  async function download(){
    const list=await B.list(),file=new Blob([JSON.stringify(list,null,2)],{type:'application/json'});
    const a=document.createElement('a');a.href=URL.createObjectURL(file);a.download='StockScope-NEXUS8-ledger.json';a.click();
    setTimeout(()=>URL.revokeObjectURL(a.href),10000);
  }
  function draw(){
    const {code,h,page}=state;
    const body=page==='Forecast'?forecast():page==='Scan'?scan():page==='Risk'?risk():page==='Factors'?factors():
      pick("h",[[5,'5 sessions'],[10,'10 sessions'],[21,'21 sessions']],h)+'<div id="n8book" aria-live="polite"></div>';
    return `<div class="nh"><div><span class="ntag">NEXUS 8 · Paper only</span><h1>${page==='Scan'?'Market scan':page}</h1></div>
      ${pick("market",[["US","US"],["CA","Canada"]],code)}</div>${pick('page',tabs,page,'nnav')}
      ${note?'<div class="ninfo" role="status" id="n8progress">'+esc(note)+'</div>':''}${body}`;
  }
  function render(){
    destroy();document.body.classList.add('n8-on');
    const host=$('view');host.innerHTML='<div id="n8"></div>';const root=$('n8');
    try{root.innerHTML=draw();
      if(active)historyGraph(active.record);
      if(state.page==='Risk')plotRisk();
      if(state.page==='Ledger')book(stamp);
      if(state.page==='Scan')scanRows();
    }catch(e){root.innerHTML=info('Workspace unavailable. '+esc(e.message),true);console.error(e);}
    root.onclick=e=>{
      const btn=e.target.closest("button");if(!btn)return;
      const d=btn.dataset;note='';
      if(d.page)state.page=d.page;
      else if(d.market)selectMarket(d.market);
      else if(d.h)state.h=Number(d.h);
      else if(d.listing){
        if(all(state.code).includes(d.listing))open('Forecast',d.listing);
        else openResearch(d.listing);
        return;
      }else if(btn.id==='n8refresh')return refresh();
      else if(btn.id==='n8record')return save();
      else if(btn.id==='n8export')return download();
      else if(btn.id==='n8archive')return go('archive');
      else if(btn.id==='n8research')return openResearch(state.symbol);
      else if(btn.id==='n8more'){state.limit+=30;scanRows();return;}
      else return;
      render();
    };
    root.onchange=e=>{
      const {id,value,checked}=e.target;
      if(id==='n8stock')state.symbol=value;
      else if(id==='n8strategy')state.factor=value;
      else if(id==='n8sort'){state.order=value;state.limit=30;scanRows();return;}
      else if(id==='n8only'){state.only=checked;state.limit=30;scanRows();return;}
      else return;
      note='';render();
    };
    root.oninput=e=>{if(e.target.id==='n8search'){state.query=e.target.value;state.limit=30;scanRows();}};
  }
  return Object.freeze({render,open,destroy});
})();
