"use strict";
const fs=require("node:fs"),path=require("node:path"),zlib=require("node:zlib");
const S=require("../research/nexus7-sessions.js"),N=require("../research/nexus7.js");
const E=require("./engine.js"),F=require("../research/nexus7-factors.js"),C=require("../research/nexus7-candidates.js");
const dir=path.resolve(process.argv[2]||path.join(__dirname,"../evidence"));
const raw=JSON.parse(zlib.gunzipSync(fs.readFileSync(path.join(dir,"prices.json.gz"))));
const v1=require("node:vm").runInNewContext(fs.readFileSync(path.join(__dirname,"../research/forecast-v1.js"),"utf8")+"\n({fwEstimate,fwHistorical,fwState})");
const avg=a=>a.length?a.reduce((s,x)=>s+x,0)/a.length:null;
function run(code,h){
 const {data:d,stocks,ref}=E.archive(raw.markets[code],raw.before,true);
 const history=[],observations=[],omitted=[];
 let attempted=0,review=0,legacy=0,legacyBrier=0,dates=0,legacySkips=0;
 for(let i=d.days.findIndex(x=>x>="2023-01-01");i+h+1<d.days.length;i+=h+2){
   const w=S.windowAt(d,i),date=d.days[i],exitDate=d.days[i+h+1],rows=[],m=S.paired.build(w,h);
   const prev=N.panel(stocks,ref.bars,w.before);
   const old=new Map(N.forecast(prev,h).filter(f=>f.asOf===date).map(f=>[f.symbol,f.excess.p]));
   dates++;attempted+=stocks.length;
   for(const s of w.stocks){
     const symbol=s.symbol,y0=S.outcome(d,symbol,i,h),y=S.paired.outcome(d,symbol,i,h);
     if(old.has(symbol)&&y0.status==="settled"){
       legacy++;legacyBrier+=(old.get(symbol)-Number(y0.win))**2;
       if(y.status!=="settled")legacySkips++;
     }
     const t=m.supply.find(x=>x.symbol===symbol),p=t&&N.estimate(m,t);
     if(!p){omitted.push([date,symbol,'no forecast',m.own.get(symbol)?.length||0]);continue;}
     const r={date,h,symbol,exitDate,entryDate:d.days[i+2],p:p.excess.p,prior:(p.n*p.base+1)/(p.n+2),
       x:F.factors(t,s.rows,w.market),original:old.get(symbol)??null,mode:p.mode,n:p.n,y:null,
       level:F.closeRange(m,t,s.rows).levels,probGain:p.net.p,mu:p.excess.mean};
     if(h===10){
       const a=w.market.map((bench,k)=>({bench,stock:s.rows[k]})),state=v1.fwState(a,a.length-1);
       const v=v1.fwEstimate(v1.fwHistorical(a).past,state);r.old=v.probability;
     }
     if(y.status==="settled"){
       Object.assign(r,{y:Number(y.win),net:y.net,excess:y.excess,exitClose:d.stocks.find(z=>z.symbol===symbol).rows[i+h+1].close});
     } else {r.reason=y.reason;review++;}
     rows.push(r);
   }
   if(!rows.length)continue;
   // Labels stay outside the current model input, even though recorded in the same evidence file.
   const inputs=rows.map(({date,h,symbol,p,prior,x,old})=>({date,h,symbol,p,prior,x,old}));
   const fit=C.predict(history,inputs);
   rows.forEach((r,k)=>{r.estimates=fit.predictions[k];r.trainingDates=fit.dates;});
   history.push(rows);observations.push(...rows);
 }
 const settled=observations.filter(r=>r.y!==null),common=settled.filter(r=>r.original!==null);
 const metrics={};
 for(const key of ['original',...Object.keys(common[0]?.estimates||{})]){
   const probs=common.map(r=>key==='original'?r.original:r.estimates[key]);
   metrics[key]={brier:avg(common.map((r,j)=>(probs[j]-r.y)**2)),predicted:avg(probs),
     logLoss:avg(common.map((r,j)=>-Math.log(Math.max(1e-12,r.y?probs[j]:1-probs[j]))))};
 }
 const summary={code,h,dates,attempted,legacy,legacyBrier:legacy?legacyBrier/legacy:null,legacySkips,
    eligible:observations.length,review,settled:settled.length,common:common.length,metrics,hit:avg(common.map(r=>r.y)),
    intervalCoverage:avg(common.map(r=>+(r.exitClose>=r.level[0]&&r.exitClose<=r.level[2]))),
    gainHit:avg(common.map(r=>+(r.net>0))),brierGain:avg(common.map(r=>(r.probGain-Number(r.net>0))**2))};
 if(observations.length+omitted.length!==attempted||observations.length!==settled.length+review)throw Error('Unaccounted observations');
 fs.writeFileSync(path.join(dir,code+'-'+h+'.json.gz'),zlib.gzipSync(JSON.stringify({summary,observations,omitted})));
 console.log(code,h,attempted,settled.length,common.length,metrics.original.brier,metrics.n7?.brier,metrics.expanding?.brier);
 return summary;
}
const results=[];
for(const code of ["US","CA"])for(const h of [5,10,21])results.push(run(code,h));
fs.writeFileSync(path.join(dir,"paired.json"),JSON.stringify(results,null,2)+"\n");
