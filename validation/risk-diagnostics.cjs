/* Daily close-marked NAV on the original, simultaneous selections.
   Diagnostic only, not a strategy, execution simulation or parameter search. */
const assert=require("node:assert/strict");
const scenarios=[
 {name:"original-full-exposure",exposure:1,cap:1},
 {name:"half-max-exposure",exposure:.5,cap:1},
 {name:"ten-percent-position-cap",exposure:1,cap:.1},
 {name:"both-limits",exposure:.5,cap:.1}
];
function dailyRisk(benchmark,indices,selectedByDate,bySymbol,cost=.003){
 const first=indices[0]+2,last=indices.at(-1)+11,stockMaps=new Map([...bySymbol].map(([sym,bars])=>[sym,new Map(bars.map(b=>[b.date,b]))]));
 const stats=[];
 for(const rule of scenarios){
  const path=[];let nav=1,complete=0,skipped=0,maxExposure=0;
  for(const i of indices){
   const sel=selectedByDate.get(benchmark[i].date)||[];
   const valid=sel.every(p=>p.status==="settled");
   if(valid)complete++;else skipped++;
   const weight=valid&&sel.length?Math.min(rule.exposure/sel.length,rule.cap):0;
   maxExposure=Math.max(maxExposure,weight*sel.length);
   const before=nav,entry=i+2,exit=i+11;
   for(let j=i;j<=exit;j++){
    if(j<first)continue;
    let change=0;
    if(valid&&j>=entry)for(const p of sel){
      const rows=stockMaps.get(p.symbol),open=rows.get(benchmark[entry].date).open,close=rows.get(benchmark[j].date).close;
      assert.ok(Number.isFinite(open)&&open>0&&Number.isFinite(close)&&close>0);
      change+=weight*(close/open-1-cost);
    }
    nav=before*(1+change);path.push(nav);
   }
  }
  assert.equal(path.length,last-first+1);
  let peak=1,dd=0,prior=1;const ret=[];
  for(const value of path){peak=Math.max(peak,value);dd=Math.min(dd,value/peak-1);ret.push(value/prior-1);prior=value;}
  const mean=ret.reduce((s,r)=>s+r,0)/ret.length,sd=Math.sqrt(ret.reduce((s,r)=>s+(r-mean)**2,0)/(ret.length-1));
  stats.push({...rule,return:nav-1,dailyDrawdown:dd,sharpeZeroCashRate:sd>0?mean/sd*Math.sqrt(252):null,completeBlocks:complete,skippedBlocks:skipped,maxExposure,sessions:path.length});
 }
 return stats;
}
module.exports={dailyRisk};
