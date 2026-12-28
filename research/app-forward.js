/* BEGIN FORWARD UI — local only; no account or external credential access. */
let fwStorageMessage="";
function fwLedger(){
  const raw=store.get("forecast_observations_v1",[]);
  return Array.isArray(raw)?raw.filter(p=>p&&typeof p.id==="string"&&[FW_VERSION,FW_EVENT_VERSION].includes(p.version)).slice(0,FW_MAX):[];
}
function fwWrite(rows){const ok=store.set("forecast_observations_v1",rows);fwStorageMessage=ok?"":"Local storage is full or unavailable; observation was NOT saved. Export before clearing space.";return ok;}
function fwBenchmark(r){
  const sym=r?.symbol||"";
  return nxIsCA(sym)?(curOf(sym)==="CAD"?"XIU.TO":null):"SPY";
}
// This wrapper is evidence hygiene only. The frozen forward-v1 model is unchanged.
function fwDataState(r,day=fwCalendarDay()){
  if(!r||r.error)return "No usable price history.";
  if(r.imported)return "Imported data is descriptive only; no prospective observation.";
  if(r.stale||!recentHistory(r.barsData))return "Stock daily history is stale.";
  if(!fwBenchmark(r)||r.symbol===fwBenchmark(r))return "No separate same-currency benchmark for this listing.";
  if(!r.benchBars?.length||!recentHistory(r.benchBars))return "Fresh benchmark unavailable; retry Research.";
  const stock=r.barsData.filter(b=>fwDay(b.date)&&b.date<day).at(-1);
  const bench=r.benchBars.filter(b=>fwDay(b.date)&&b.date<day).at(-1);
  if(!stock||!bench||stock.date!==bench.date)return "Latest completed stock and benchmark sessions do not match.";
  return null;
}
function fwAdjCoverage(bars){
  const rows=Array.isArray(bars)?bars:[],n=rows.filter(b=>Number.isFinite(b.adjClose)&&b.adjClose>0).length;
  return {n,total:rows.length,status:n===0?"Not supplied":n===rows.length?"Supplied on every bar":"Partial — not used"};
}
// Only explicit adjusted close is used, and only for an independent research series.
// Never replace the displayed quotes or silently mix raw and adjusted rows.
function fwAdjustedSeries(bars){
  if(!Array.isArray(bars)||!bars.length||fwAdjCoverage(bars).n!==bars.length)return null;
  if(bars.some(b=>![b.open,b.high,b.low,b.close].every(x=>Number.isFinite(x)&&x>0)||b.openObserved===false))return null;
  const adjusted=bars.map(b=>{const f=b.adjClose/b.close;return {...b,open:b.open*f,high:b.high*f,low:b.low*f,close:b.adjClose};});
  return adjusted.every(b=>[b.open,b.high,b.low,b.close].every(x=>Number.isFinite(x)&&x>0))?adjusted:null;
}
function fwGuardedSettle(p,r,day){
  if(p.status!=="pending")return p;
  const old=r.barsData.find(b=>b.date===p.asOf),bench=r.benchBars.find(b=>b.date===p.asOf);
  const changed=(value,reference)=>Number.isFinite(reference)&&reference>0&&Number.isFinite(value)&&Math.abs(value/reference-1)>.001;
  // Providers can revise split-adjusted history. Do not silently score an observation on changed price units.
  if(changed(old?.close,p.reference)||changed(bench?.close,p.benchmarkReference))
    return {...p,status:"review",reason:"Signal-date close changed by >0.1%; price basis requires review"};
  const outcome=fwSettle(p,r.barsData,r.benchBars,day);
  if(outcome.status!=="settled")return outcome;
  // A provider-supplied adjustment factor change is an action/revision warning.
  // Partial coverage is disclosed; do not infer absent corporate actions.
  const hasRevision=bars=>{
    const segment=bars.filter(b=>b.date>=p.asOf&&b.date<=outcome.exitDate);
    if(!segment.length||fwAdjCoverage(segment).n!==segment.length)return false;
    return segment.some((b,i)=>i>0&&Math.abs((b.adjClose/b.close)/(segment[i-1].adjClose/segment[i-1].close)-1)>.001);
  };
  if(hasRevision(r.barsData)||hasRevision(r.benchBars))
    return {...outcome,status:"review",reason:"Provider-adjusted factor changed within the observation; corporate action requires review"};
  return outcome;
}
function fwCalibration(rows){
  const valid=rows.filter(p=>p.version===FW_VERSION&&p.status==="settled"&&p.selected&&
    typeof p.win==="boolean"&&Number.isFinite(p.probability)&&p.probability>=0&&p.probability<=1);
  return {n:valid.length,dates:new Set(valid.map(p=>p.asOf)).size,estimated:valid.length?valid.reduce((s,p)=>s+p.probability,0)/valid.length:null,
    observed:valid.length?valid.filter(p=>p.win).length/valid.length:null};
}
function fwAttach(r){
  if(!r||r.error)return;
  const day=fwCalendarDay(),reason=fwDataState(r,day);
  if(reason||(typeof navigator!=="undefined"&&navigator.onLine===false)){
    r.forward={available:false,reason:reason||"Offline; no prospective observation."};return;
  }
  try{if(OM.demo||GEN.demo){r.forward={available:false,reason:"Demo mode."};return;}}catch(e){}
  const f=fwForecast(r.barsData,r.benchBars,day);r.forward=f;
  if(!f.available)return;
  const benchmark=fwBenchmark(r),rows=fwLedger(),now=Date.now();
  const benchmarkReference=r.benchBars.find(b=>b.date===f.asOf)?.close;
  let changed=false;
  const next=rows.map(p=>{if(p.symbol!==r.symbol||p.benchmark!==benchmark)return p;
    const settled=fwGuardedSettle(p,r,day);if(settled!==p)changed=true;return settled;});
  const p=fwRecord(next,f,r.symbol,benchmark,now);
  if(p){next.push({...p,benchmarkReference,study:fwStudyTag(p.symbol,p.benchmark)});changed=true;}
  const ev=r.linked?.components?.find(c=>c.key==="insider")?.forwardEvent;
  const e=fwRecordEvent(next,f,ev,r.symbol,benchmark,now);
  if(e){next.push({...e,benchmarkReference,study:fwStudyTag(e.symbol,e.benchmark)});changed=true;}
  if(changed)fwWrite(next);
}
function fwResearchHtml(r){
  const f=r.forward,ev=r.linked?.components?.find(c=>c.key==="insider")?.forwardEvent;
  let h='<section class="panel"><p class="eyebrow">Forecast evidence · paper observation</p><h2 style="margin-top:0">Next 10 completed sessions</h2>'+
    '<p><b>No validated directional forecast.</b> The fixed relative-strength challenger failed the separate 2003–2007 test (91 selected, 35.2% beat SPY after assumed costs). The later 2020–March 2024 replay also failed calibration (47.6% benchmark wins, 60.4% estimated; adjusted-price sensitivity underperformed SPY). Model weight 0.</p>';
  if(!f?.available)h+='<p class="muted">'+esc(f?.reason||"Fresh matching stock and benchmark history is required; retry Research if the benchmark did not arrive.")+'</p>';
  else{
    h+='<div class="kv"><span>Observed close</span><b>'+esc(f.asOf)+'</b></div><div class="kv"><span>63-session relative trend</span><b>'+esc(f.state)+'</b></div>'+
      '<div class="kv"><span>Historical matched samples</span><b>'+f.n+' / 20 minimum · '+f.review+' gap reviews</b></div>';
    if(f.n<20)h+='<p class="muted">Insufficient training samples for a prospective price observation.</p>';
    h+='<p class="muted"><small>Historical sample requirement is not evidence of an edge. Conditional sample: '+f.conditionalN+' / 8 minimum.</small></p>';
    if(f.range)h+='<div class="grid2">'+
      '<div class="stat"><div class="k">Historical 10th percentile</div><div class="v">'+esc(pct(f.range[0]))+'</div></div>'+
      '<div class="stat"><div class="k">Historical median</div><div class="v">'+esc(pct(f.range[1]))+'</div></div>'+
      '<div class="stat"><div class="k">Historical 90th percentile</div><div class="v">'+esc(pct(f.range[2]))+'</div></div></div>'+
      '<p class="muted"><small>Actual historical price moves after delayed paper entry, excluding ' + f.review + ' gap-review outcomes; descriptive, not projected prices, stops, targets or profit probabilities. Dividend, FX and corporate-action completeness not verified.</small></p>';
    else h+='<p class="muted">Too few non-overlapping observations for a historical range.</p>';
  }
  const adj=fwAdjCoverage(r.barsData);
  h+='<div class="kv"><span>Daily bars / adjusted close</span><b>'+adj.total+' · '+esc(adj.status)+'</b></div><p class="muted"><small>Displayed prices and the frozen paper engine use the provider close, not an inferred adjusted series. Split/dividend completeness remains unverified.</small></p>';
  if(ev?.status==="cluster"){
    h+='<div class="kv"><span>Verified Form 4 research event</span><b>'+ev.owners.length+' distinct reported purchasers</b></div><p>Recorded for a prospective paper-only event study, not a buy recommendation.</p>'+
      ev.owners.map(o=>{const u=safeHref(o.url);return '<p><small>'+esc(o.owner)+' · filed '+esc(o.filed)+(u?' · <a href="'+esc(u)+'" target="_blank" rel="noopener noreferrer">SEC filing</a>':'')+'</small></p>';}).join("");
  }else h+='<p class="muted"><small>Form 4 cluster: '+esc(ev?.status==="no-cluster-observed"?"No cluster observed in the checked direct filing sample.":"Not verified / incomplete; absence is not evidence of no buying.")+'</small></p>';
  if(fwStorageMessage)h+='<p class="warn">'+esc(fwStorageMessage)+'</p>';
  return h+'<p class="muted"><small>Observation is frozen on this phone before the next eligible open. Outcomes are checked on future app visits. No closed-app monitoring, real orders or proven edge.</small></p></section>';
}
function fwLedgerHtml(){
  const rows=fwLedger(),p=rows.filter(x=>x.version===FW_VERSION),e=rows.filter(x=>x.version===FW_EVENT_VERSION);
  const done=rows.filter(x=>x.status==="settled"),eventDone=e.filter(x=>x.status==="settled"),clusters=eventDone.filter(x=>x.selected),controls=eventDone.filter(x=>!x.selected);
  const m=fwMetrics(p),cal=fwCalibration(p),study=fwPairedStudy(rows),mean=a=>a.length?pct(a.reduce((s,x)=>s+x.excess,0)/a.length):"—";
  return '<section class="panel"><p class="eyebrow">Prospective evidence · local paper lab</p><h2 style="margin-top:0">Measured, not guessed</h2>'+
    '<div class="kv"><span>Observed forecasts &amp; events</span><b>'+rows.length+' / '+FW_MAX+'</b></div>'+
    '<div class="kv"><span>Mature / pending / gap reviews</span><b>'+done.length+' / '+rows.filter(x=>x.status==="pending").length+' / '+rows.filter(x=>x.status!=="pending"&&x.status!=="settled").length+'</b></div>'+
    '<div class="kv"><span>Forecast Brier skill vs base rate</span><b>'+(m.skill===null?"Not measured":esc(pct(m.skill)))+'</b></div>'+
    '<div class="kv"><span>Selected mature / distinct signal dates</span><b>'+cal.n+' / '+cal.dates+'</b></div>'+
    '<div class="kv"><span>Estimated vs observed benchmark wins</span><b>'+(cal.n<20?"Insufficient sample":esc(pct(cal.estimated))+' / '+esc(pct(cal.observed)))+'</b></div>'+
    '<p class="muted"><small>Calibration diagnostic only. Even 20 records do not establish a reliable future probability.</small></p>'+
    '<div class="kv"><span>Cluster vs control, mature observations</span><b>'+clusters.length+' / '+controls.length+'</b></div>'+
    '<div class="kv"><span>Mean net excess — cluster / control</span><b>'+esc(mean(clusters))+' / '+esc(mean(controls))+'</b></div>'+
    '<p class="muted"><small>Positive excess means beating the matched benchmark after an assumed 0.30% round-trip cost. Observational, price-only, no cash invested. Multiple securities share market sessions; counts are not independent.</small></p>'+
    (rows.length?'<details><summary>Recent observations</summary>'+rows.slice(-12).reverse().map(x=>'<div class="kv"><span>'+esc(x.symbol+' · '+x.asOf+' · '+(x.version===FW_EVENT_VERSION?"Form 4":"Price"))+'</span><b>'+esc(x.status==="settled"?pct(x.excess):x.status)+'</b></div>').join("")+'</details>':'<p class="muted">Run a live Research lookup or Discover scan to collect the first observations. No past observations will be invented.</p>')+
    '<h3 style="margin-top:16px">New prospective research — insider evidence</h3>'+
    '<p class="muted">Does verified Form 4 buying add value beyond the price trend? Compare same-signal-date and same-trend US stocks, only from observations enrolled in this release. No historical backfill or new trading signal.</p>'+
    '<div class="kv"><span>Mature matched listings (cluster / control)</span><b>'+study.clusters+' / '+study.controls+'</b></div>'+
    '<div class="kv"><span>Pending pairs / unmatched / review</span><b>'+study.pending+' / '+study.unmatched+' / '+study.review+'</b></div>'+
    '<div class="kv"><span>Non-overlapping matched windows</span><b>'+study.nonOverlappingWindows+' / '+study.minimumDates+'</b></div>'+
    '<div class="kv"><span>Cluster minus control benchmark excess</span><b>'+(study.difference===null?"Not enough future evidence":esc(pct(study.difference)))+'</b></div>'+
    '<p class="muted"><small>Open US Discover regularly and recheck pending outcomes on this device. This is observational, not causal; even when the minimum is reached it cannot authorize trading. Export before reaching the storage limit. Missing filings do not become controls.</small></p>'+
    '<button type="button" class="wide" id="fwStudyScan">Open US Discover for study observations</button>'+
    '<button type="button" class="wide" id="fwRefresh" style="margin-top:8px">Check pending outcomes (up to 8 listings)</button><button type="button" class="wide" id="fwExport" style="margin-top:8px">Export observation ledger (JSON)</button>'+
    '<p class="muted" id="fwStatus"><small>Local browser only. Export regularly; clearing site data removes this ledger. No passwords or portfolio details are included.</small></p></section>';
}
function fwPendingBatch(rows,cursor,limit=8){
  const symbols=[...new Set(rows.filter(p=>p.status==="pending").map(p=>p.symbol))].sort();
  if(!symbols.length)return{symbols:[],next:""};
  const above=symbols.findIndex(s=>s>String(cursor||"")),start=above<0?0:above;
  const batch=symbols.slice(start).concat(symbols.slice(0,start)).slice(0,limit);
  return {symbols:batch,next:batch.at(-1)||""};
}
function fwBind(){
  $("fwStudyScan")?.addEventListener("click",()=>{S.market="US";save();go("discover");});
  $("fwRefresh")?.addEventListener("click",async()=>{
    const btn=$("fwRefresh"),status=$("fwStatus");
    const batch=fwPendingBatch(fwLedger(),store.get("forecast_refresh_cursor","")),pending=batch.symbols;
    if(!pending.length){status.textContent="No pending observations.";return;}
    btn.disabled=true;store.set("forecast_refresh_cursor",batch.next);let checked=0;
    await mapPool(pending,2,async sym=>{
      try{await analyseSymbol(sym,{range:"2y",force:true});}catch(e){}
      checked++;if(status)status.textContent="Checked "+checked+" / "+pending.length+" listings; only complete matching bars settle outcomes.";
    });
    if(view==="nexus")renderNexus();
  });
  $("fwExport")?.addEventListener("click",()=>{
    const data=JSON.stringify({version:FW_VERSION,study:FW_STUDY_ID,exportedAt:new Date().toISOString(),observations:fwLedger()},null,2);
    const url=URL.createObjectURL(new Blob([data],{type:"application/json"})),a=document.createElement("a");
    a.href=url;a.download="stockscope-forward-observations.json";a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);
  });
}
/* END FORWARD UI */
