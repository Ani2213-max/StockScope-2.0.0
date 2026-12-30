/* Node 18+. Execute from validation/. No fitting to the replay output. */
"use strict";
const fs=require("node:fs"),assert=require("node:assert/strict"),crypto=require("node:crypto"),vm=require("node:vm");
const hash=b=>crypto.createHash("sha256").update(b).digest("hex");
const n7=require("../research/nexus7.js"), hashes=require("./nexus7-inputs.json");
const manifest=require("./sources.json"), universe=require("./universe.json");
const frozen=fs.readFileSync("../research/forecast-v1.js","utf8");
assert.equal(hash(frozen),"0f51128eb22c42e69a558ed7f57bd9cbf6a36ba1576bcc247cac55e4a1c7e99d");
const v1=vm.runInNewContext(frozen+"\n({fwState,fwHistorical,fwEstimate})");
const directory=process.env.NEXUS_SOURCE_DIR||"data/full";
const mean=a=>a.length?a.reduce((s,v)=>s+v,0)/a.length:null;
const sq=x=>x*x;
const windows=[
  ["2015-01-01","2019-12-31"],["2020-01-01","2024-03-08"],["2008-01-01","2012-12-31"]
];

async function read(t) {
  const filename=directory+"/"+t.symbol+".csv";
  if (!fs.existsSync(filename)) {
    if (!process.argv.includes("--fetch")) throw Error("Missing "+filename+" (use --fetch)");
    const r=await fetch(t.url);
    if (!r.ok) throw Error(t.symbol+" HTTP "+r.status);
    const bytes=Buffer.from(await r.arrayBuffer());
    assert.equal(hash(bytes),hashes[t.symbol],t.symbol+" source mismatch");
    fs.mkdirSync(directory,{recursive:true});
    fs.writeFileSync(filename,bytes);
  }
  const bytes=fs.readFileSync(filename);
  assert.equal(hash(bytes),hashes[t.symbol],"SHA-256 "+t.symbol);
  const rows=[],normalized=[],seen=new Set();
  for (const line of bytes.toString().split(/\r?\n/)){
    const p=line.split(",");
    let date=p[0],o,h,l,c,adj;
    if (t.type==="spyRaw"){
      const a=date.split("/");
      if (a.length!==3) continue;
      date=a[2]+"-"+a[1].padStart(2,"0")+"-"+a[0].padStart(2,"0");
      [c,o,h,l]=p.slice(1,5).map(Number);adj=c;
    } else if (t.type==="spyAdj") {[c,h,l,o]=p.slice(1,5).map(Number);adj=c;}
    else [o,h,l,c,adj]=p.slice(1,6).map(Number);
    if (!/^\d{4}-\d{2}-\d{2}$/.test(date)||date<"2005-01-01"||date>"2024-03-08") continue;
    assert(!seen.has(date),"Duplicate source date "+t.symbol+" "+date);seen.add(date);
    if (![o,h,l,c].every(x=>Number.isFinite(x)&&x>0)||h<Math.max(o,c,l)-1e-6||l>Math.min(o,c)+1e-6)
      o=c=adj=NaN;
    if (!Number.isFinite(adj)||adj<=0) adj=NaN;
    if (date>="2013-01-01") normalized.push([date,o,c,adj].join(","));
    rows.push({date,open:o,close:c,adj});
  }
  assert.equal(hash("Date,Open,Close,AdjClose\n"+normalized.join("\n")+"\n"),t.sha256,t.symbol+" 6.2 parity");
  return rows.sort((a,b)=>a.date.localeCompare(b.date));
}

function rank(a) {
  const order=a.map((v,i)=>i).sort((i,j)=>a[i]-a[j]),r=[];
  for (let i=0;i<order.length;) {
    let j=i+1;
    while (j<order.length && a[order[i]]===a[order[j]]) j++;
    { // Use exactly the same midrank for every tied observation.
      const mid=(i+j-1)/2-(order.length-1)/2;
      while (i<j) r[order[i++]]=mid;
    }
  }
  return r;
}
function ic(prob,y){
  if (y.length<5) return null;
  const p=rank(prob),t=rank(y);
  let x=0,z=0,c=0;
  for (let i=0;i<y.length;i++) {x+=p[i]**2;z+=t[i]**2;c+=t[i]*p[i];}
  return x*z?c/Math.sqrt(x*z):null;
}
function ci(dates) {
  if (dates.length<10) return null;
  let state=0x713579, draws=[];
  const random=()=>(state=(Math.imul(1664525,state)+1013904223)>>>0)/4294967296;
  for (let k=0;k<2000;k++) {
    let v=0,n=0;
    while (n<dates.length) {
      let start=Math.floor(random()*dates.length);
      for (let i=0;i<5&&n<dates.length;i++,n++) v+=dates[(start+i)%dates.length];
    }
    draws.push(v/dates.length);
  }
  draws.sort((a,b)=>a-b);
  return [draws[49],draws[1949]];
}
function wealth(net) {
  let value=1,peak=1,dd=0;
  for (const r of net) {value*=1+r;peak=Math.max(peak,value);dd=Math.min(dd,value/peak-1);}
  return {return:value-1,endpointDrawdown:dd};
}
function summarize(dates,key) {
  const rows=dates.flat().filter(r=>r.y!==null),loss=r=>sq(r.p[key]-r.y),brier=mean(rows.map(loss));
  const baseBrier=mean(rows.map(r=>sq(r.p.base-r.y)));
  const gains=[],ranking=[],adv=[],portfolio=[],all=[],top=[],omitted=[];
  for (const group of dates) {
    const valid=group.filter(r=>r.y!==null);
    if (!valid.length) continue;
    gains.push(mean(valid.map(r=>sq(r.p.base-r.y)-loss(r))));
    const rho=ic(valid.map(r=>r.p[key]),valid.map(r=>r.excess));
    if (rho!==null) ranking.push(rho);
    // Sort before examining outcomes. A missing row invalidates the whole portfolio comparison.
    const pick=group.slice().sort((a,b)=>b.p[key]-a.p[key]||a.symbol.localeCompare(b.symbol)).slice(0,5);
    if (valid.length!==group.length||pick.length<5) {omitted.push(group[0].date);continue;}
    const chosen=mean(pick.map(r=>r.net)),others=mean(group.map(r=>r.net));
    top.push(...pick);portfolio.push(chosen);all.push(others);adv.push(chosen-others);
  }
  const bins=Array.from({length:10},(_,i)=>rows.filter(r=>Math.min(9,Math.floor(10*r.p[key]))===i))
    .map((g,i)=>({lower:i/10,n:g.length,estimate:mean(g.map(r=>r.p[key])),observed:mean(g.map(r=>r.y))})).filter(g=>g.n);
  return {brier,skill:1-brier/baseBrier,meanDateBrierGain:mean(gains),brierGain95:ci(gains),
    meanRankIC:mean(ranking),rankDates:ranking.length,bins,
    top5:{dates:portfolio.length,omitted,estimated:mean(top.map(r=>r.p[key])),hit:mean(top.map(r=>r.y)),
      meanExcess:mean(top.map(r=>r.excess)),meanExcessDoubleCost:mean(top.map(r=>r.excess-.003)),
      advantage:mean(adv),advantage95:ci(adv),...wealth(portfolio),allEligible:wealth(all)}};
}

function score(b,stocks,window,h,adjusted) {
  const begin=b.findIndex(x=>x.date>=window[0]), end=b.findLastIndex(x=>x.date<=window[1]);
  const tally={dates:0,attempted:0,missingFeature:0,shortTraining:0,missingV1:0,noPool:0,review:0,scored:0,trainingReviews:0};
  const dates=[], scores=[], baseScores=[], coverage=[], gains=[], v1selected=[];
  const frames=stocks.map(s=>({...s,pairs:b.map((bench,i)=>({stock:s.rows[i],bench}))}));
  const keys=["base",...(h===10?["v1"]:[]),...n7.stages];
  for(let t=begin;t+h+1<=end;t+=h+2) {
    const start=Math.max(0,t-519),cut=a=>a.slice(start,t+1);
    const data={market:cut(b),days:cut(b).map(x=>x.date),stocks:frames.map(s=>({symbol:s.symbol,sector:s.sector,rows:cut(s.rows)}))};
    const m=n7.build(data,h),group=[];
    tally.attempted+=frames.length; tally.dates++;tally.trainingReviews+=m.reviewed;
    tally.missingFeature+=frames.length-m.current.length;tally.shortTraining+=m.current.length-m.supply.length;
    if (!m.pooled) {tally.noPool+=m.supply.length;continue;}
    for(const f of m.supply){
      const s=frames.find(x=>x.symbol===f.symbol),pred=n7.estimate(m,f,true);
      assert(pred && pred.mode==="pooled");
      const p={base:(pred.n*pred.base+1)/(pred.n+2),...pred.probs};
      let old=null;
      if(h===10) {
        const hist=cut(s.pairs),state=v1.fwState(hist,hist.length-1);
        old=v1.fwEstimate(v1.fwHistorical(hist).past,state);
        if (!state || old.n<20) {tally.missingV1++; continue;}
        p.base=old.base;p.v1=old.probability;
      }
      for(const k of keys) assert(p[k]>=0&&p[k]<=1);
      const y=n7.outcome(s.rows,b,t,h);
      const row={symbol:s.symbol,date:f.date,p,y:null};
      group.push(row);
      if (y.status!=="settled") {tally.review++;continue;}
      tally.scored++;
      Object.assign(row,{y:+y.win,net:y.net,excess:y.excess});
      if (old?.selected) v1selected.push(row);
      scores.push(n7.crps(pred.excess,y.excess));baseScores.push(n7.crps(pred.naive,y.excess));
      coverage.push(+(y.net>=pred.net.q[0] && y.net<=pred.net.q[2]));
      gains.push({p:pred.net.p,y:+(y.net>0)});
    }
    if (group.length) dates.push(group);
  }
  // Preserve incomplete groups for portfolio censoring. Only settled rows enter probability scores.
  assert.equal(tally.attempted,tally.missingFeature+tally.shortTraining+tally.noPool+tally.missingV1+tally.review+tally.scored);
  const models=Object.fromEntries(keys.map(k=>[k,summarize(dates,k)]));
  return {window,adjusted,h,tally,models,oldSelection:h===10?{n:v1selected.length,hit:mean(v1selected.map(r=>r.y))}:null,
    distribution:{crps:mean(scores),reference:mean(baseScores),skill:1-mean(scores)/mean(baseScores),net80Coverage:mean(coverage),
      gainBrier:mean(gains.map(q=>sq(q.p-q.y))),gainEstimate:mean(gains.map(q=>q.p)),gainObserved:mean(gains.map(q=>q.y))}};
}

(async()=>{
 const raw=new Map();
 for(const t of manifest.filter(t=>t.status==="downloaded")) raw.set(t.symbol,await read(t));
 const b1=raw.get("SPY"),b2=raw.get("SPY_ADJ"),days=new Set(b2.map(x=>x.date));
 const aligned=b1.filter(x=>days.has(x.date)),common=new Set(aligned.map(x=>x.date));
 const findings={model:hash(fs.readFileSync("../research/nexus7.js")),protocol:hash(fs.readFileSync("NEXUS7-PROTOCOL.md")),
   inputs:hash(fs.readFileSync("nexus7-inputs.json")),sessions:aligned.length,excludedRawDates:b1.filter(r=>!days.has(r.date)).map(r=>r.date),
   missing:universe.map(x=>x[0]).filter(x=>!raw.has(x)),runs:[]};
 assert.equal(aligned.filter(b=>b.date>="2013-01-01").length,2815);
 const prev=require("./results.json");
 for (const win of windows) for(const adj of [false,true]) {
   // Keep the 2013 warm-up boundary of the 6.2 comparison. Earlier bars belong only to the extra stress window.
   const b=(adj?b2.filter(x=>common.has(x.date)):aligned).filter(x=>win[0]<"2013"||x.date>="2013-01-01");
   const stocks=universe.filter(([s])=>raw.has(s)).map(([symbol,,sector])=>{
     const data=new Map(raw.get(symbol).map(x=>[x.date,adj?{date:x.date,open:x.open*(x.adj/x.close),close:x.adj}:x]));
     return {symbol,sector,rows:b.map(x=>data.get(x.date))};
   });
   for(const h of [10,5,21]){
     const r=score(b,stocks,win,h,adj);
     assert(r.tally.scored>0);
     const match=prev.runs.find(k=>k.adjusted===adj && k.window.from===win[0]);
     if (match && h===10 && r.tally.scored===match.metrics.n) {
       assert.equal(r.oldSelection.n,match.metrics.selected);
       assert.equal(r.oldSelection.hit,match.metrics.hit);
       assert(Math.abs(r.models.v1.brier-match.metrics.brier)<1e-12);
     }
     findings.runs.push(r);
     console.log(win[0],adj?"adjusted":"raw",h,r.tally.scored);
   }
 }
 fs.writeFileSync("nexus7-results.json",JSON.stringify(findings,null,2)+"\n");
})().catch(e=>{console.error(e);process.exitCode=1;});
