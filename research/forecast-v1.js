/* BEGIN FORECAST_V1 — pure, deterministic, testable. See research/FORECAST_PROTOCOL.md. */
const FW_VERSION="forward-v1",FW_EVENT_VERSION="form4-cluster-v1";
const FW_HORIZON=10,FW_LAG=2,FW_LOOKBACK=63,FW_STEP=12,FW_COST=.003,FW_MAX=2000;
function fwDay(s){return typeof s==="string"&&/^\d{4}-\d{2}-\d{2}$/.test(s)&&Number.isFinite(Date.parse(s))&&new Date(Date.parse(s)).toISOString().slice(0,10)===s;}
function fwCalendarDay(now=Date.now()){
  const p=new Intl.DateTimeFormat("en-CA",{timeZone:"America/Toronto",year:"numeric",month:"2-digit",day:"2-digit"}).formatToParts(new Date(now));
  const val=k=>p.find(x=>x.type===k)?.value;return val("year")+"-"+val("month")+"-"+val("day");
}
function fwBars(rows,before){
  const m=new Map(),dupes=new Set();
  for(const b of Array.isArray(rows)?rows:[]){
    if(!b||!fwDay(b.date)||(before&&b.date>=before))continue;
    if(m.has(b.date)){dupes.add(b.date);continue;}
    const valid=Number.isFinite(b.open)&&b.open>0&&Number.isFinite(b.close)&&b.close>0&&b.openObserved!==false;
    m.set(b.date,valid?{date:b.date,open:b.open,close:b.close}:null);
  }
  for(const d of dupes)m.set(d,null);
  return m;
}
function fwSeries(stock,benchmark,before){
  const s=fwBars(stock,before),b=fwBars(benchmark,before);
  return [...b.keys()].sort().map(date=>({date,stock:s.get(date)||null,bench:b.get(date)||null}));
}
function fwState(rows,i){
  if(i<FW_LOOKBACK||!rows[i]?.stock||!rows[i]?.bench||!rows[i-FW_LOOKBACK]?.stock||!rows[i-FW_LOOKBACK]?.bench)return null;
  // Reject missing sessions in the feature window, not merely the endpoints.
  for(let j=i-FW_LOOKBACK;j<=i;j++)if(!rows[j].stock||!rows[j].bench)return null;
  const a=rows[i],z=rows[i-FW_LOOKBACK];
  return (a.stock.close/z.stock.close-1)-(a.bench.close/z.bench.close-1)>0?"relative-leading":"relative-lagging";
}
function fwOutcome(rows,i,issuedDay){
  const start=i+FW_LAG,end=start+FW_HORIZON-1;
  if(!rows[start]||!rows[end])return {status:"pending"};
  if(issuedDay&&rows[start].date<=issuedDay)return {status:"unscorable",reason:"Precommitted entry already passed"};
  for(let j=i;j<=end;j++)if(!rows[j]?.stock||!rows[j]?.bench)return {status:"unscorable",reason:"Missing matched session or observed open"};
  const a=rows[start],z=rows[end],gross=z.stock.close/a.stock.open-1,bench=z.bench.close/a.bench.open-1;
  let gap=false;
  for(let j=i+1;j<=end;j++)if(Math.abs(rows[j].stock.open/rows[j-1].stock.close-1)>=.30||Math.abs(rows[j].bench.open/rows[j-1].bench.close-1)>=.30)gap=true;
  return {status:gap?"review":"settled",reason:gap?"Large overnight move: corporate action / gap must be reviewed":null,
    entryDate:a.date,exitDate:z.date,entry:a.stock.open,exit:z.stock.close,gross,bench,
    net:gross-FW_COST,excess:gross-FW_COST-bench,win:gross-FW_COST-bench>0};
}
function fwEstimate(past,state){
  const clean=past.filter(o=>o.status==="settled");
  const hits=clean.filter(o=>o.win).length,base=(hits+1)/(clean.length+2);
  const match=clean.filter(o=>o.state===state),wins=match.filter(o=>o.win).length;
  const probability=(wins+20*base)/(match.length+20);
  return {n:clean.length,conditionalN:match.length,base,probability,
    selected:clean.length>=20&&match.length>=8&&probability>=.55&&probability-base>=.05};
}
function fwQuantile(a,q){if(!a.length)return null;const s=a.slice().sort((x,y)=>x-y),i=(s.length-1)*q,l=Math.floor(i);return s[l]+(s[Math.min(l+1,s.length-1)]-s[l])*(i-l);}
function fwHistorical(rows,includeGapReview=false){
  const past=[],predictions=[];let review=0,missing=0;
  for(let i=FW_LOOKBACK;i+FW_LAG+FW_HORIZON-1<rows.length;i+=FW_STEP){
    const state=fwState(rows,i);
    if(!state){missing++;continue;}
    const est=fwEstimate(past,state);let o=fwOutcome(rows,i);
    if(o.status==="review"){review++;if(includeGapReview)o={...o,status:"settled"};}
    else if(o.status!=="settled")missing++;
    if(o.status==="settled"&&est.n>=20)predictions.push({...o,...est,state,asOf:rows[i].date});
    past.push({...o,state,asOf:rows[i].date});
  }
  return {past,predictions,review,missing};
}
function fwMetrics(predictions){
  const valid=predictions.filter(p=>p.status==="settled"&&typeof p.win==="boolean"&&Number.isFinite(p.probability)&&Number.isFinite(p.base));
  const n=valid.length,selected=valid.filter(p=>p.selected),m=selected.length;
  const brier=n?valid.reduce((s,p)=>s+(p.probability-Number(p.win))**2,0)/n:null;
  const baseBrier=n?valid.reduce((s,p)=>s+(p.base-Number(p.win))**2,0)/n:null;
  return {n,selected:m,brier,baseBrier,skill:baseBrier>0?1-brier/baseBrier:null,
    hit:m?selected.filter(p=>p.win).length/m:null,positive:m?selected.filter(p=>p.net>0).length/m:null,
    meanExcess:m?selected.reduce((s,p)=>s+p.excess,0)/m:null,meanNet:m?selected.reduce((s,p)=>s+p.net,0)/m:null};
}
function fwForecast(stock,benchmark,before){
  const rows=fwSeries(stock,benchmark,before),i=rows.length-1;
  const state=fwState(rows,i);
  if(!state)return {available:false,reason:"Need at least 64 matched completed stock and benchmark sessions"};
  const h=fwHistorical(rows),e=fwEstimate(h.past,state),returns=h.past.filter(p=>p.status==="settled").map(p=>p.gross);
  return {available:true,version:FW_VERSION,asOf:rows[i].date,state,reference:rows[i].stock.close,
    ...e,range:returns.length>=12?[.1,.5,.9].map(q=>fwQuantile(returns,q)):null,
    diagnostics:fwMetrics(h.predictions),review:h.review,missing:h.missing};
}
function fwRecord(ledger,f,symbol,benchmark,issuedAt){
  if(!f?.available||f.n<20||!fwDay(f.asOf)||!Number.isFinite(issuedAt)||!/^[-.A-Z0-9]{1,24}$/.test(symbol)||!/^[-.A-Z0-9]{1,24}$/.test(benchmark))return null;
  const issuedDay=fwCalendarDay(issuedAt);
  if(f.asOf>=issuedDay||issuedAt-Date.parse(f.asOf)>8*86400000||ledger.length>=FW_MAX)return null;
  if(ledger.some(x=>x.symbol===symbol&&x.version===FW_VERSION&&(x.asOf===f.asOf||x.status==="pending")))return null;
  return {id:FW_VERSION+":"+symbol+":"+f.asOf,version:FW_VERSION,symbol,benchmark,asOf:f.asOf,issuedAt,issuedDay,
    status:"pending",state:f.state,n:f.n,conditionalN:f.conditionalN,base:f.base,probability:f.probability,
    selected:f.selected,reference:f.reference,cost:FW_COST,lag:FW_LAG,horizon:FW_HORIZON};
}
function fwSettle(p,stock,benchmark,before){
  if(p.status!=="pending"||![FW_VERSION,FW_EVENT_VERSION].includes(p.version))return p;
  const rows=fwSeries(stock,benchmark,before),i=rows.findIndex(r=>r.date===p.asOf);
  if(i<0){
    if(rows[0]?.date>p.asOf)return {...p,status:"unscorable",reason:"Signal session no longer in fetched history"};
    return p;
  }
  const o=fwOutcome(rows,i,p.issuedDay);
  // Accounting is append-only at the observation level: terminal results never rewritten.
  return o.status==="pending"?p:{...p,...o};
}
/* Direct parsed Form 4 evidence only. Matched third-party rows are context.
   Codes P + A cover purchases, not proof of open-exchange or future price gains. */
function fwInsiderEvent(filings,source,recentCount,observedAt){
  if(!Number.isFinite(observedAt))return null;
  const day=fwCalendarDay(observedAt),cutoff=observedAt-30*86400000;
  const recent=Array.isArray(filings)?filings.filter(f=>fwDay(f.date)&&f.date<=day&&Date.parse(f.date)>=cutoff):[];
  if(source!=="SEC Form 4"&&recentCount!==0)return {status:"unavailable",reason:"Direct transaction details not verified"};
  const owners=new Map(),covered=new Set();
  for(const f of recent){
    if(typeof f.url!=="string"||!/^https:\/\/www\.sec\.gov\/Archives\/edgar\/data\/\d+\/\d{18}\/\d{10}-\d{2}-\d{6}-index\.html$/.test(f.url))continue;
    covered.add(f.url);
    const owner=String(f.owner||"").trim().toUpperCase().replace(/\s+/g," ");
    if(!owner||owner==="?"||!Array.isArray(f.txns))continue;
    const purchase=f.txns.some(t=>t.code==="P"&&t.ad==="A"&&fwDay(t.date)&&t.date<=f.date&&Date.parse(t.date)>=cutoff&&
      Number.isFinite(t.shares)&&t.shares>0&&Number.isFinite(t.price)&&t.price>0);
    if(purchase&&!owners.has(owner))owners.set(owner,{owner:owner.slice(0,120),filed:f.date,url:f.url});
  }
  const list=[...owners.values()].sort((a,b)=>a.owner.localeCompare(b.owner)).slice(0,6);
  if(list.length>=2)return {status:"cluster",owners:list,observedAt,covered:covered.size,recentCount};
  // No-cluster controls only when the entire recent Form 4 count is accounted for.
  if(Number.isInteger(recentCount)&&recentCount>=0&&covered.size===recentCount)return {status:"no-cluster-observed",owners:list,observedAt,covered:covered.size,recentCount};
  return {status:"unavailable",reason:"Incomplete direct filing sample",covered:covered.size,recentCount};
}
function fwRecordEvent(ledger,f,event,symbol,benchmark,issuedAt){
  if(!f?.available||!event||!["cluster","no-cluster-observed"].includes(event.status)||!Number.isFinite(event.observedAt)||
    event.observedAt>issuedAt||issuedAt-event.observedAt>6*3600000||ledger.length>=FW_MAX)return null;
  // A signed local time is not assumed; observation is recorded at actual client receipt.
  const day=fwCalendarDay(issuedAt);
  if(!fwDay(f.asOf)||f.asOf>=day||issuedAt-Date.parse(f.asOf)>8*86400000||
    !/^[-.A-Z0-9]{1,24}$/.test(symbol)||!/^[-.A-Z0-9]{1,24}$/.test(benchmark))return null;
  if(ledger.some(x=>x.symbol===symbol&&x.version===FW_EVENT_VERSION&&(x.asOf===f.asOf||x.status==="pending")))return null;
  return {id:FW_EVENT_VERSION+":"+symbol+":"+f.asOf,version:FW_EVENT_VERSION,symbol,benchmark,asOf:f.asOf,issuedAt,issuedDay:day,
    status:"pending",selected:event.status==="cluster",event,reference:f.reference,cost:FW_COST,lag:FW_LAG,horizon:FW_HORIZON};
}
/* END FORECAST_V1 */
