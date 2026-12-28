const fs=require("node:fs"),vm=require("node:vm"),path=require("node:path"),assert=require("node:assert/strict"),crypto=require("node:crypto");
const {dailyRisk}=require("./risk-diagnostics.cjs"),riskRuns=[];
const C={};vm.runInNewContext(fs.readFileSync("../research/forecast-v1.js","utf8")+"\nglobalThis.api={fwSeries,fwState,fwHistorical,fwEstimate,fwForecast,fwOutcome,fwMetrics};",C);
const api=C.api,universe=JSON.parse(fs.readFileSync("universe.json")),manifest=JSON.parse(fs.readFileSync("sources.json"));
const read=s=>{const bytes=fs.readFileSync("data/"+s+".csv");assert.equal(crypto.createHash("sha256").update(bytes).digest("hex"),manifest.find(m=>m.symbol===s).sha256,"Input checksum "+s);return bytes.toString("utf8").trim().split("\n").slice(1).map(row=>{const [date,o,c,a]=row.split(",");return{date,open:Number(o),close:Number(c),adj:Number(a)}}).sort((a,b)=>a.date.localeCompare(b.date));};
const adjRows=r=>r.map(x=>({...x,open:x.open*(x.adj/x.close),close:x.adj}));
const rawSpy=read("SPY"),adjSpy=read("SPY_ADJ"),dates=new Set(adjSpy.map(x=>x.date)),rawSet=new Set(rawSpy.map(x=>x.date));
const benchmark=rawSpy.filter(x=>dates.has(x.date)),benchmarkAdj=adjSpy.filter(x=>rawSet.has(x.date));
assert.equal(benchmark.length,2815);assert.equal(benchmark.length,benchmarkAdj.length);
const bySym=new Map(universe.filter(x=>manifest.find(z=>z.symbol===x[0]&&z.status==="downloaded")).map(x=>[x[0],read(x[0])]));
const windows=[{name:"2015–2019",from:"2015-01-01",to:"2019-12-31"},{name:"2020–2024",from:"2020-01-01",to:"2024-03-08"}];
const avg=a=>a.length?a.reduce((s,x)=>s+x,0)/a.length:null;
const summarize=rows=>{
 const scored=rows.filter(x=>x.status==="settled"),selected=scored.filter(x=>x.selected);
 const m=api.fwMetrics(scored);return {...m,candidateCount:rows.filter(x=>x.selected).length,unscorable:rows.filter(x=>x.status==="unscorable").length,review:rows.filter(x=>x.status==="review").length,pending:rows.filter(x=>x.status==="pending").length,
  meanProb:avg(selected.map(x=>x.probability)),hitCount:selected.filter(x=>x.win).length,positiveCount:selected.filter(x=>x.net>0).length,
  baselineHit:avg(scored.map(x=>+x.win)),baselineExcess:avg(scored.map(x=>x.excess)),baselineNet:avg(scored.map(x=>x.net)),
  leading:{n:scored.filter(x=>x.state==="relative-leading").length,meanExcess:avg(scored.filter(x=>x.state==="relative-leading").map(x=>x.excess))},
  lagging:{n:scored.filter(x=>x.state==="relative-lagging").length,meanExcess:avg(scored.filter(x=>x.state==="relative-lagging").map(x=>x.excess))}};
};
function rank(a){const out=Array(a.length),idx=a.map((v,i)=>[v,i]).sort((a,b)=>a[0]-b[0]);let i=0;while(i<idx.length){let j=i+1;while(j<idx.length&&idx[j][0]===idx[i][0])j++;for(let k=i;k<j;k++)out[idx[k][1]]=(i+j-1)/2;i=j;}return out;}
function correlation(a,b){const ma=avg(a),mb=avg(b);let x=0,y=0,z=0;for(let i=0;i<a.length;i++){const d=a[i]-ma,e=b[i]-mb;x+=d*e;y+=d*d;z+=e*e;}return y*z>0?x/Math.sqrt(y*z):null;}
function group(rows,key){const m=new Map();for(const x of rows){const k=key(x);if(!m.has(k))m.set(k,[]);m.get(k).push(x);}return m;}
function groupedCI(rows){
 const g=[...group(rows.filter(x=>x.status==="settled"&&x.selected),x=>x.asOf).values()].map(a=>({n:a.length,s:a.reduce((v,x)=>v+x.excess,0)}));
 if(g.length<2)return null;let state=0x6e657875;const rand=()=>((state=(Math.imul(1664525,state)+1013904223)>>>0)/4294967296);
 const samples=[];for(let j=0;j<4000;j++){let n=0,s=0;for(let i=0;i<g.length;i++){const a=g[Math.floor(rand()*g.length)];n+=a.n;s+=a.s;}samples.push(s/n)}
 samples.sort((a,b)=>a-b);return{dates:g.length,lo:samples[100],hi:samples[3900],method:"date-cluster resampling, 4000 draws; descriptive; ignores serial dependence"};
}
function altOutcome(full,i,lag,cost,endDate){
 const start=i+lag,end=start+9;if(!full[end]||full[end].date>endDate)return null;
 for(let j=i;j<=end;j++)if(!full[j].stock||!full[j].bench)return null;
 for(let j=i+1;j<=end;j++)if(Math.abs(full[j].stock.open/full[j-1].stock.close-1)>=.30||Math.abs(full[j].bench.open/full[j-1].bench.close-1)>=.30)return null;
 const a=full[start],b=full[end],net=b.stock.close/a.stock.open-1-cost,benchmark=b.bench.close/a.bench.open-1;
 return {net,excess:net-benchmark,win:net>benchmark};
}
function replay(b,adjusted,window,stress){
 const days=b.map(x=>x.date),start=days.findIndex(d=>d>=window.from),end=days.findLastIndex(d=>d<=window.to);
 const indices=[];for(let i=start;i+11<=end;i+=12)indices.push(i);
 const obs=[],candidates=[],coverage={names:universe.length,available:bySym.size,signalDates:indices.length,attempted:bySym.size*indices.length,notAvailable:0,tooFew:0,discoverEligible:0,discoverMaxTrain:0,maxTrain:0,exactCrosschecks:0};
 const stressRows={};let counter=0;
 for(const [sym,raw] of bySym){
  const stocks=adjusted?adjRows(raw):raw,full=api.fwSeries(stocks,b);
  let stockEnd=-1;
  for(const i of indices){
   while(stockEnd+1<stocks.length&&stocks[stockEnd+1].date<=days[i])stockEnd++;
   // All stock dates were audited to match benchmark sessions; if the stock has
   // fewer than 520 observations, the market calendar's leading gaps are retained.
   const hist=full.slice(Math.max(0,i-519),i+1);
   const state=api.fwState(hist,hist.length-1);
   if(!state){coverage.notAvailable++;continue;}
   const h=api.fwHistorical(hist),est=api.fwEstimate(h.past,state);
   coverage.maxTrain=Math.max(coverage.maxTrain,est.n);
   if(counter++%139===0){
    const exact=api.fwForecast(stocks.slice(Math.max(0,stockEnd-519),stockEnd+1),b.slice(Math.max(0,i-519),i+1));
    for(const k of ["state","n","conditionalN","base","probability","selected"])assert.equal(k==="state"?state:est[k],exact[k],sym+" "+days[i]+" "+k);
    coverage.exactCrosschecks++;
   }
   const mini=full.slice(Math.max(0,i-259),i+1),mstate=api.fwState(mini,mini.length-1);
   if(mstate){const e=api.fwEstimate(api.fwHistorical(mini).past,mstate);
     coverage.discoverMaxTrain=Math.max(coverage.discoverMaxTrain,e.n);if(e.n>=20)coverage.discoverEligible++;}
   if(est.n<20){coverage.tooFew++;continue;}
   const outcome=api.fwOutcome(full,i);
   const p={symbol:sym,asOf:days[i],...est,...outcome,state};obs.push(p);
   if(!p.selected)continue;
   candidates.push(p);
   if(stress){for(const [lag,cost] of [[2,0],[2,.003],[2,.006],[2,.01],[1,.003],[3,.003],[5,.003]]){
     const key=lag+"/"+cost;if(!stressRows[key])stressRows[key]=[];
     const o=altOutcome(full,i,lag,cost,window.to);if(o)stressRows[key].push(o);
   }}
  }
 }
 const datesGroup=group(obs,x=>x.asOf),ics=[];
 for(const rows of datesGroup.values()){const valid=rows.filter(x=>x.status==="settled");
  if(valid.length>=10){const c=correlation(rank(valid.map(x=>x.probability)),rank(valid.map(x=>x.excess)));if(c!==null)ics.push(c);}}
 let nav=1,peak=1,dd=0,matched=1,allNav=1,allPeak=1,allDD=0,complete=0,incomplete=0,active=0;
 const blocks=[];
 for(const i of indices){
  const rows=datesGroup.get(days[i])||[],sel=rows.filter(x=>x.selected);
  const valid=rows.filter(x=>x.status==="settled");
  if(valid.length){allNav*=1+avg(valid.map(x=>x.net));allPeak=Math.max(allPeak,allNav);allDD=Math.min(allDD,allNav/allPeak-1);}
  if(sel.length&&sel.some(x=>x.status!=="settled")){incomplete++;blocks.push({date:days[i],candidate:sel.length,complete:false,nav});continue;}
  const a=sel.length?avg(sel.map(x=>x.net)):0,bench=sel.length?avg(sel.map(x=>x.bench)):0;
  nav*=1+a;matched*=1+bench;peak=Math.max(peak,nav);dd=Math.min(dd,nav/peak-1);
  complete++;if(sel.length)active++;
  blocks.push({date:days[i],candidate:sel.length,complete:true,net:a,bench,nav});
 }
 const first=indices[0]+2,last=indices.at(-1)+11;
 const buyHold=b[last].close/b[first].open-1;
 const byYear=Object.fromEntries([...group(obs,x=>x.asOf.slice(0,4))].map(([k,v])=>[k,summarize(v)]));
 const byStock=Object.fromEntries([...group(obs,x=>x.symbol)].map(([k,v])=>[k,summarize(v)]));
 const stressResult=Object.fromEntries(Object.entries(stressRows).map(([key,v])=>[key,{n:v.length,hit:avg(v.map(x=>+x.win)),positive:avg(v.map(x=>+(x.net>0))),meanExcess:avg(v.map(x=>x.excess)),meanNet:avg(v.map(x=>x.net))}]));
 if(process.argv.includes("--daily-risk")){
  const risk=dailyRisk(b,indices,group(candidates,x=>x.asOf),new Map([...bySym].map(([s,r])=>[s,adjusted?adjRows(r):r])));
  assert.ok(Math.abs(risk[0].return-(nav-1))<1e-10);
  riskRuns.push({window,adjusted,risk});
 }
 const rawReview=obs.map(x=>x.status==="review"?{...x,status:"settled"}:x);
 return {window,adjusted,coverage,metrics:summarize(obs),rawGapSensitivity:summarize(rawReview),bootstrap:groupedCI(obs),meanSpearmanIC:avg(ics),icDates:ics.length,
  portfolio:{completeBlocks:complete,incompleteBlocks:incomplete,activeBlocks:active,return:nav-1,drawdown:dd,matchedSPY:matched-1,buyHoldSPY:buyHold,
  allScoredEqualWeightReturn:allNav-1,allScoredEqualWeightDrawdown:allDD,periodStart:b[first].date,periodEnd:b[last].date,blocks},
  stress:stressResult,byYear,byStock};
}
const results={protocol:"NEXUS 6.1 price-only exact rolling replay",sample:{stockRecords:[...bySym.values()].reduce((n,x)=>n+x.length,0),stockNames:bySym.size,requested:universe.length,
 calendarDays:benchmark.length,sourceRawBenchmarkRows:rawSpy.length,excludedCalendar:rawSpy.filter(x=>!dates.has(x.date)).map(x=>x.date),sources:manifest.filter(x=>x.status!=="downloaded")},runs:[]};
for(const window of windows){results.runs.push(replay(benchmark,false,window,true));console.error("raw "+window.name+" complete");}
results.runs.push(replay(benchmarkAdj,true,windows[1],false));console.error("adjusted sensitivity complete");
fs.writeFileSync("results.json",JSON.stringify(results,null,2));
if(riskRuns.length)fs.writeFileSync("daily-risk-results.json",JSON.stringify({method:"Fixed original selections, lag-2 open entry, 10-day close marks, cost deducted once; missing/gap blocks skipped retrospectively; no dividends/FX in raw case, no intraday drawdown. Not a deployable simulation.",runs:riskRuns},null,2));
for(const r of results.runs)console.log(JSON.stringify({window:r.window.name,adjusted:r.adjusted,coverage:r.coverage,metrics:r.metrics,bootstrap:r.bootstrap,IC:r.meanSpearmanIC,portfolio:Object.fromEntries(Object.entries(r.portfolio).filter(([k])=>k!=="blocks")),stress:r.stress}));
