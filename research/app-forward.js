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
function fwAttach(r){
  if(!r||r.error||r.imported||r.stale||!r.benchBars?.length||!fwBenchmark(r)||r.symbol===fwBenchmark(r)||
     (typeof navigator!=="undefined"&&navigator.onLine===false))return;
  try{if(OM.demo||GEN.demo)return;}catch(e){}
  const day=fwCalendarDay(),f=fwForecast(r.barsData,r.benchBars,day);r.forward=f;
  // History from a fallback snapshot, or a later quote rather than a completed session, cannot be recorded.
  if(!f.available||!recentHistory(r.barsData)||!recentHistory(r.benchBars))return;
  const benchmark=fwBenchmark(r),rows=fwLedger(),now=Date.now();
  let changed=false;
  const next=rows.map(p=>{if(p.symbol!==r.symbol||p.benchmark!==benchmark)return p;
    const settled=fwSettle(p,r.barsData,r.benchBars,day);if(settled!==p)changed=true;return settled;});
  const p=fwRecord(next,f,r.symbol,benchmark,now);
  if(p){next.push(p);changed=true;}
  const ev=r.linked?.components?.find(c=>c.key==="insider")?.forwardEvent;
  const e=fwRecordEvent(next,f,ev,r.symbol,benchmark,now);
  if(e){next.push(e);changed=true;}
  if(changed)fwWrite(next);
}
function fwResearchHtml(r){
  const f=r.forward,ev=r.linked?.components?.find(c=>c.key==="insider")?.forwardEvent;
  let h='<section class="panel"><p class="eyebrow">Forecast evidence · paper observation</p><h2 style="margin-top:0">Next 10 completed sessions</h2>'+
    '<p><b>No validated directional forecast.</b> The fixed relative-strength challenger failed the separate 2003–2007 test (91 selected, 35.2% beat SPY after assumed costs). Model weight 0.</p>';
  if(!f?.available)h+='<p class="muted">'+esc(f?.reason||"Fresh matching stock and benchmark history is required; retry Research if the benchmark did not arrive.")+'</p>';
  else{
    h+='<div class="kv"><span>Observed close</span><b>'+esc(f.asOf)+'</b></div><div class="kv"><span>63-session relative trend</span><b>'+esc(f.state)+'</b></div>'+
      '<div class="kv"><span>Historical matched samples</span><b>'+f.n+' · '+f.review+' gap reviews</b></div>';
    if(f.range)h+='<div class="grid2">'+
      '<div class="stat"><div class="k">Historical 10th percentile</div><div class="v">'+esc(pct(f.range[0]))+'</div></div>'+
      '<div class="stat"><div class="k">Historical median</div><div class="v">'+esc(pct(f.range[1]))+'</div></div>'+
      '<div class="stat"><div class="k">Historical 90th percentile</div><div class="v">'+esc(pct(f.range[2]))+'</div></div></div>'+
      '<p class="muted"><small>Actual historical price moves after delayed paper entry; descriptive, not projected prices, stops, targets or profit probabilities. Dividend, FX and corporate-action completeness not verified.</small></p>';
    else h+='<p class="muted">Too few non-overlapping observations for a historical range.</p>';
  }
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
  const m=fwMetrics(p),mean=a=>a.length?pct(a.reduce((s,x)=>s+x.excess,0)/a.length):"—";
  return '<section class="panel"><p class="eyebrow">Prospective evidence · local paper lab</p><h2 style="margin-top:0">Measured, not guessed</h2>'+
    '<div class="kv"><span>Observed forecasts &amp; events</span><b>'+rows.length+' / '+FW_MAX+'</b></div>'+
    '<div class="kv"><span>Mature / pending / gap reviews</span><b>'+done.length+' / '+rows.filter(x=>x.status==="pending").length+' / '+rows.filter(x=>x.status!=="pending"&&x.status!=="settled").length+'</b></div>'+
    '<div class="kv"><span>Forecast Brier skill vs base rate</span><b>'+(m.skill===null?"Not measured":esc(pct(m.skill)))+'</b></div>'+
    '<div class="kv"><span>Cluster vs control, mature observations</span><b>'+clusters.length+' / '+controls.length+'</b></div>'+
    '<div class="kv"><span>Mean net excess — cluster / control</span><b>'+esc(mean(clusters))+' / '+esc(mean(controls))+'</b></div>'+
    '<p class="muted"><small>Positive excess means beating the matched benchmark after an assumed 0.30% round-trip cost. Observational, price-only, no cash invested. Multiple securities share market sessions; counts are not independent.</small></p>'+
    (rows.length?'<details><summary>Recent observations</summary>'+rows.slice(-12).reverse().map(x=>'<div class="kv"><span>'+esc(x.symbol+' · '+x.asOf+' · '+(x.version===FW_EVENT_VERSION?"Form 4":"Price"))+'</span><b>'+esc(x.status==="settled"?pct(x.excess):x.status)+'</b></div>').join("")+'</details>':'<p class="muted">Run a live Research lookup or Discover scan to collect the first observations. No past observations will be invented.</p>')+
    '<button type="button" class="wide" id="fwRefresh">Check pending outcomes (up to 8 listings)</button><button type="button" class="wide" id="fwExport" style="margin-top:8px">Export observation ledger (JSON)</button>'+
    '<p class="muted" id="fwStatus"><small>Local browser only. Export regularly; clearing site data removes this ledger. No passwords or portfolio details are included.</small></p></section>';
}
function fwBind(){
  $("fwRefresh")?.addEventListener("click",async()=>{
    const btn=$("fwRefresh"),status=$("fwStatus");
    const pending=[...new Set(fwLedger().filter(x=>x.status==="pending").map(x=>x.symbol))].slice(0,8);
    if(!pending.length){status.textContent="No pending observations.";return;}
    btn.disabled=true;let checked=0;
    await mapPool(pending,2,async sym=>{
      try{await analyseSymbol(sym,{range:"2y",force:true});}catch(e){}
      checked++;if(status)status.textContent="Checked "+checked+" / "+pending.length+" listings; only complete matching bars settle outcomes.";
    });
    if(view==="nexus")renderNexus();
  });
  $("fwExport")?.addEventListener("click",()=>{
    const data=JSON.stringify({version:FW_VERSION,exportedAt:new Date().toISOString(),observations:fwLedger()},null,2);
    const url=URL.createObjectURL(new Blob([data],{type:"application/json"})),a=document.createElement("a");
    a.href=url;a.download="stockscope-forward-observations.json";a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);
  });
}
/* END FORWARD UI */
