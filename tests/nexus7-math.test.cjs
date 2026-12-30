"use strict";
const {test}=require("node:test"),assert=require("node:assert/strict"),vm=require("node:vm");
const read=file=>require("node:fs").readFileSync(require("node:path").join(__dirname,"../research",file),"utf8");
const C=require("../research/nexus7-candidates.js"),F=require("../research/nexus7-factors.js");
const R=require("../validation/n7-score.cjs"),{walk}=require("../validation/n7-predict.cjs");
const n=require("../research/nexus7.js");
const near=(x,y,t=1e-9)=>assert(Math.abs(x-y)<t,x+" vs "+y);
const iso=i=>new Date(Date.UTC(2020,0,1+i)).toISOString().slice(0,10);
function cohort(i,num=10) {
  return Array.from({length:num},(_,j)=>({symbol:"A"+j,h:10,date:iso(12*i),exitDate:iso(12*i+11),
    y:+(j%3===0),p:.35+.2*(j%3===0),prior:.4,old:.4,x:[i/50,j/10,(i+j)%5,j%2?null:j/7]}));
}
test("Calibration and nested fits satisfy independently calculated ridge score equations",()=>{
  const past=Array.from({length:15},(_,i)=>cohort(i,5+i));
  const {fits}=C.predict(past,cohort(15));
  for(const [name,m] of Object.entries(fits)) {
    const grad=m.beta.slice();
    for(const g of past)for(const r of g) {
      const xs=name==="cal"?[Math.log(r.p/(1-r.p))]:r.x.slice(0,m.beta.length-1);
      const x=[1,...xs.map((v,i)=>v===null||m.sd[i]===0?0:Math.min(4,Math.max(-4,(v-m.mean[i])/m.sd[i])))];
      const pred=1/(1+Math.exp(-x.reduce((s,v,k)=>s+v*m.beta[k],0)));
      near(pred,m.predict(r));x.forEach((v,j)=>grad[j]+=v*(pred-r.y)/g.length);
    }
    for(const x of grad) near(x,0);
  }
});
test("Holdout mutations never influence their own fold or any earlier probabilities",()=>{
  const a=Array.from({length:19},(_,i)=>cohort(i)),b=structuredClone(a);
  for(const r of b[15])r.y=1-r.y;
  for(const r of b[17])r.x[0]=1000;
  walk(a);walk(b);
  for(let i=0;i<=15;i++)assert.deepEqual(a[i].map(x=>x.probs),b[i].map(x=>x.probs));
  assert.notDeepEqual(a[16][0].probs,b[16][0].probs);
});
test("Withhold immature, duplicated, mixed or malformed labels",()=>{
  const g=cohort(2),t=cohort(3);
  const changed=x=>[{...g[0],...x}];
  for(const x of [{exitDate:t[0].date},{y:2},{h:5},{date:"2020-02-31"},{p:NaN},{x:[NaN,0,0,0]}])
    assert.throws(()=>C.predict([changed(x)],t));
  assert.throws(()=>C.predict([g,g],t),/Split/);
  assert.throws(()=>C.predict([g.concat(g[0])],t),/Duplicate/);
  const empty=C.predict([changed({y:null})],t);
  assert.equal(empty.n,0);near(empty.predictions[0].cal,.5);
});
test("Warm-up is past-only, review cases are excluded, constant features remain finite",()=>{
  const groups=Array.from({length:13},(_,i)=>cohort(i).map(r=>({...r,x:[1,1,1,null],p:.5})));
  groups[0][0].y=null;
  const a=C.predict(groups.slice(0,11),groups[11]);
  assert.equal(a.predictions[0].cal,a.predictions[0].expanding);assert.equal(a.n,109);
  near(a.predictions[0].expanding,44/111);
  const b=C.predict(groups.slice(0,12),groups[12]);
  assert.equal(b.dates,12);assert(b.fits.sector.beta.slice(1).every(x=>x===0));
  assert(b.predictions.every(p=>Object.values(p).every(v=>v>=0&&v<=1)));
});
test("Factor windows match independent endpoints and ignore the next trading day",()=>{
  const m=Array.from({length:66},(_,i)=>({date:iso(i),close:100})),s=structuredClone(m);
  s[63].close=102;
  const f={rs:.02,residual:null,i:63,date:iso(63)};
  const expected=[1,-.02,0,null],a=F.factors(f,s,m);
  near(a[0],expected[0]);near(a[1],expected[1]);assert.equal(a[2],0);assert.equal(a[3],null);
  s[64].close=10000;m[65].close=1;assert.deepEqual(F.factors(f,s,m),a);
});
test("Close-to-close distribution uses mature exits and never substitutes an assumed entry",()=>{
  const bars=Array.from({length:150},(_,i)=>({date:iso(i),close:100}));
  const rows=Array.from({length:20},(_,k)=>({date:iso(7*k),reference:100,i:7*k}));
  for(const r of rows)bars[r.i+6].close=105;
  const f={date:iso(142),i:142,symbol:"A",reference:100},m={h:5,own:new Map([["A",rows]])};
  assert.deepEqual(F.closeRange(m,f,bars).levels,[105,105,105]);
  rows[0].i=140;assert.throws(()=>F.closeRange(m,f,bars),/Immature/);
  assert.deepEqual(F.interval([4,3,2,1]),[1,2,4]);
  near(R.interval([1,1.2,1.5],.9).score,1.5);
});
test("Pooled effective sample size by date respects dependent peers",()=>{
  const m={byExcess:[{date:"a",sector:"x",excess:0},{date:"a",sector:"x",excess:1},{date:"b",sector:"y",excess:2}]};
  const p={excess:{values:[[0,.25],[1,.25],[2,.50]]}};
  const w=F.weightReport(m,p);near(w.effRows,8/3);near(w.effDates,2);near(w.maxSector,.5);
  p.excess.values[0][1]=.4;assert.throws(()=>F.weightReport(m,p));
});
test("CRPS, ties and paired resampling have known values",()=>{
  near(n.crps({values:[[0,.5],[1,.5]],half:.25},.25),.25);
  assert.equal(R.corr([1,1,1],[1,2,3]),null);
  near(R.corr([1,1,2,3],[4,4,2,1]),-1);
  assert.deepEqual(R.blocks(Array(15).fill(2)),[2,2]);
  assert.equal(R.blocks([1]),null);
});
test("Paper portfolio censors the entire incomplete date. Scores keep its valid observations",()=>{
  const g=cohort(0).map((r,i)=>({...r,excess:i/100,net:.01,probs:{n7:.5,ticker:.5,half:.5,expanding:.5}}));
  const r=R.report([g,g.map((v,i)=>({...v,y:i===9?null:v.y,date:iso(12)}))],"n7");
  assert.equal(r.top5.dates,1);assert.equal(r.top5.n,5);near(r.brier,.25);near(r.top5.advantage.mean,0);
  assert.equal(r.bins[0].n,19);near(r.top5.portfolio2cost.net,.007);
});
test("Static browser modules coexist with the frozen engine in a clean JS context",()=>{
  const scope={document:{}};
  vm.runInNewContext(["nexus7.js","nexus7-sessions.js","nexus7-provider.js","nexus7-factors.js","nexus7-candidates.js"].map(read).join("\n")+
    "\nglobalThis.names=[N7.version,N7Sessions.version,typeof N7Provider.panel,typeof N7Factors.closeRange,typeof N7Candidates.predict]",scope);
  assert.deepEqual([...scope.names],[n.version,"nexus7-sessions-v2","function","function","function"]);
});
