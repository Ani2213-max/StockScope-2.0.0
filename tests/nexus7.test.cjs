const {test}=require("node:test"),assert=require("node:assert/strict"),fs=require("node:fs"),vm=require("node:vm");
const path=require("node:path"),hash=b=>require("node:crypto").createHash("sha256").update(b).digest("hex");
const read=p=>fs.readFileSync(path.join(__dirname,"..",p),"utf8");
const n7=require("../research/nexus7.js"),scores=require("../validation/nexus7-results.json");
const ui=read("research/nexus7-ui.js"),book=read("research/nexus7-book.js");
const context={N7:n7};
vm.runInNewContext(read("research/forecast-v1.js")+"\n"+ui+"\n"+book+
  "\nglobalThis.api={n7Record,n7Stats,n7Evidence,fwForecast};",context);
const {n7Record,n7Stats,n7Evidence,fwForecast}=context.api;
const day=i=>new Date(Date.UTC(2022,0,1+i)).toISOString().slice(0,10);
const bars=(j,n=600)=>Array.from({length:n},(_,i)=>{
 const close=90+Math.sin(i/12+.4*j)*4+(j+1)*i*.005+Math.cos(i/7+j);
 return {date:day(i),open:close-.1,close};
});
function sample(n=10,end=520){
 const listings=Array.from({length:n},(_,j)=>({symbol:"S"+j,sector:j<4?"a":"b",bars:bars(j+1)}));
 return n7.panel(listings,bars(0),day(end));
}
const approx=(x,y,d=1e-10)=>assert.ok(Math.abs(x-y)<d,x+" vs "+y);
test("Both delivery paths embed the exact engine, application logic and style. No test fixtures in app",()=>{
 const app=read("docs/index.html");assert.equal(read("StockScope-Safari.html"),app);
 for (const file of ["research/nexus7.js","research/nexus7.css","research/nexus7-book.js","research/nexus7-ui.js","research/forecast-v1.js"])
   assert(app.includes(read(file).trim()),file);
 assert(!app.includes("window._errors"));assert.match(read("docs/sw.js"),/nexus-10\.0/);
 assert.equal(hash(read("research/forecast-v1.js")),"0f51128eb22c42e69a558ed7f57bd9cbf6a36ba1576bcc247cac55e4a1c7e99d");
});
test("Exact frozen model, protocol and raw hashes match historical evidence",()=>{
 assert.equal(scores.protocol,hash(read("validation/NEXUS7-PROTOCOL.md")));
 assert.equal(scores.model,hash(read("research/nexus7.js")));
 assert.equal(scores.inputs,hash(read("validation/nexus7-inputs.json")));
 assert.equal(scores.runs.length,18);
 const old=require("../validation/results.json");
 for (const r of scores.runs){
   const t=r.tally;
   assert.equal(t.attempted,t.review+t.scored+t.missingFeature+t.shortTraining+t.missingV1+t.noPool);
   for(const m of Object.values(r.models)){
     assert.equal(m.bins.reduce((s,x)=>s+x.n,0),t.scored);
     assert(m.brier>=0&&m.brier<=1);
   }
   if(r.h!==10)continue;
   const ref=old.runs.find(a=>a.adjusted===r.adjusted&&a.window.from===r.window[0]);
   if(!ref)continue;
   assert.equal(t.scored,ref.metrics.n);assert.equal(r.oldSelection.n,ref.metrics.selected);
   approx(r.models.v1.brier,ref.metrics.brier);
   if(r.window[0]==="2020-01-01"){
     const view=r.adjusted?n7Evidence.adjusted:n7Evidence.raw,m=r.models.decay.top5;
     [t.scored,r.models.v1.brier,r.models.decay.brier,m.hit,m.advantage,...m.advantage95]
       .forEach((v,i)=>approx(v,view[i],i===3?.000051:.00000051));
     assert(m.advantage95[0]<0&&m.advantage95[1]>0);assert(r.models.decay.brier>.25);
   }
 }
});
test("No future or same-day bar can alter the estimate or regime",()=>{
 const stocks=bars(1),b=bars(0),make=()=>n7.forecast(n7.panel([{symbol:"S",bars:stocks}],b,day(500)),10);
 const old=make();
 for(let i=500;i<b.length;i++){b[i].close*=3;stocks[i].close=1;}
 assert.deepEqual(old,make());assert.equal(old[0].asOf,day(499));
});
test("Feature discards invalid opens, duplicates and missing benchmark sessions",()=>{
 const a=bars(1),b=bars(0),testData=()=>n7.panel([{symbol:"T",bars:a}],b,day(520));
 a[518].openObserved=false;
 assert.equal(n7.forecast(testData(),10).length,0);
 a[518].openObserved=true;
 b.push({...b[495]});assert.equal(n7.forecast(testData(),10).length,0);
 b.pop();a[502].open=NaN;assert.equal(n7.forecast(testData(),10).length,0);
 assert.throws(()=>n7.panel([{symbol:"T",bars:a},{symbol:"T",bars:a}],b,day(501)),/duplicate/);
});
test("Short history blocks all estimates. One symbol produces only its own model",()=>{
 const data=sample(1);
 for(const h of n7.horizons){
   assert.equal(n7.forecast(sample(2,195),h).length,0);
   const f=n7.forecast(data,h)[0];
   assert.equal(f.mode,"single");assert.equal(f.disagreement,null);approx(f.probs.strength,f.excess.p);
   assert.equal(f.residual,null);assert(f.n>=(h===21?12:20));
 }
 assert.equal(n7.forecast(sample(2,260),5).length,2);assert.equal(n7.forecast(sample(2,260),10).length,0);assert.equal(n7.forecast(sample(2,260),21).length,0);
 assert.throws(()=>n7.build(data,2),/horizon/);
});
test("The estimate uses the full signed lead and the median of other peers only",()=>{
 const d=sample(),f=n7.features(d,519),a=f[0];
 assert.equal(a.peers,3);
 const peer=f.slice(1,4).map(p=>p.rs).sort((x,y)=>x-y)[1];
 approx(a.residual,a.rs-peer);
 const close=d.stocks[0].rows[519].close;
 d.stocks[0].rows[519].close=close*1.10;
 const b=n7.features(d,519)[0];
 approx(b.rs-b.residual,peer);assert.notEqual(a.rs,b.rs);
 assert.equal(n7.forecast(d,10,"S0")[0].groupLayer,true);
});
test("Non-overlapping anchors include only known outcomes and never inspect the next entry",()=>{
 for(const h of n7.horizons){
  const x=n7.build(sample(),h).own.get("S0");
  assert.equal(x[0].i+h+1,519);
  for(let j=1;j<x.length;j++) assert.equal(x[j-1].i-x[j].i,h+2);
 }
});
test("Each pooled distribution integrates to 1 and matches the implied probability, CRPS and ablations",()=>{
 const x=n7.build(sample(12),10);
 for (const target of x.supply){
   const f=n7.estimate(x,target,true);
   assert.equal(f.mode,"pooled");assert.equal(Object.keys(f.probs).length,5);
   for(const prob of Object.values(f.probs))assert(prob>=0&&prob<=1);
   approx(f.probs.decay,f.excess.p);
   const d=f.excess.values;
   approx(d.reduce((s,[v,w])=>s+w,0),1);approx(d.reduce((s,[v,w])=>s+w*v,0),f.excess.mean);
   const y=.0125;
   const brute=d.reduce((s,[v,w])=>s+w*(Math.abs(v-y)-.5*d.reduce((t,[z,m])=>t+m*Math.abs(v-z),0)),0);
   approx(n7.crps(f.excess,y),brute);
   assert(f.net.q[0]<=f.net.q[1]&&f.net.q[1]<=f.net.q[2]);
 }
});
test("Without two sectors no pooling. Sparse sectors cannot smuggle self into the group prior",()=>{
 const d=sample();
 d.stocks.forEach(s=>s.sector="other");assert.equal(n7.forecast(d,5)[0].mode,"single");
 d.stocks[0].sector="alone";const f=n7.forecast(d,5)[0];
 assert.equal(f.groupLayer,false);assert.equal(f.residual,null);assert.equal(f.mode,"pooled");
 approx(f.probs.pool,f.probs.sector);
});
test("Delayed entry and exact exit, one round trip, fixed benchmark, no delayed backfill",()=>{
 const a=bars(1),b=bars(0);
 for(const h of n7.horizons) {
   const r=n7.outcome(a,b,300,h,day(301));assert.equal(r.entryDate,day(302));assert.equal(r.exitDate,day(301+h));
   approx(r.net,a[301+h].close/a[302].open-1-.003);
   approx(r.excess,r.net-b[301+h].close/b[302].open+1);
   assert.equal(n7.outcome(a,b,300,h,day(302)).status,"review");
 }
 a[304].open*=2;assert.equal(n7.outcome(a,b,300,5).status,"review");
});
test("Prospective records freeze the exact v1 comparison and settle once only",()=>{
 const d=sample(),f=n7.forecast(d,10)[0],stamp=Date.parse(day(520)+"T15:00Z");
 const p=n7Record(f,d,"SPY",day(520),stamp);
 approx(p.v1,fwForecast(d.stocks[0].rows,d.market,day(520)).probability);
 assert.equal(n7.issue(f,"SPY",day(519),stamp),null);
 assert.equal(n7.settle(p,d,"SPY"),p);
 const next=sample(10,540);
 assert.equal(n7.settle(p,next,"XIU.TO"),p);
 const q=n7.settle(p,next,"SPY");assert.equal(q.status,"settled");
 assert.equal(q.entryDate,day(521));assert.equal(q.exitDate,day(530));
 assert.equal(n7.settle(q,next,"SPY"),q);
 const g=n7Stats([q])[0];assert.equal(g.paired,1);assert.equal(g.n,1);assert.equal(g.dates.size,1);
 assert.equal(n7Stats([q,{...q,benchmark:"XIU.TO"},{...q,mode:"single"}]).length,3);
});
test("Revisions, gaps and splits move to review without a win or loss",()=>{
 const f=n7.forecast(sample(),5)[0],p=n7.issue(f,"SPY",day(520),Date.parse(day(520)));
 for (const kind of ["origin","missing","gap","split"]){
   const d=sample(10,534),i=d.days.indexOf(p.asOf),s=d.stocks[0].rows;
   if(kind==="origin")s[i].close*=1.5;
   if(kind==="missing")s[i+3]=null;
   if(kind==="gap")s[i+1].open*=.2;
   if(kind==="split"){s[i].adjClose=s[i].close;s[i+1].adjClose=s[i+1].close*.5;}
   const q=n7.settle(p,d,"SPY");assert.equal(q.status,"review");assert(!("win" in q));
 }
});
