"use strict";
const fs=require("node:fs"),path=require("node:path"),assert=require("node:assert/strict");
const archive=require("./nexus7-results.json");
const avg=a=>a.length?a.reduce((s,x)=>s+x,0)/a.length:null;
const mean=(a,f)=>avg(a.map(f));
const loss=(r,k)=>(r.probs[k]-r.y)**2;
const clean=g=>g.filter(r=>r.y!==null);
function rank(a) {
  const order=a.map((_,i)=>i).sort((i,j)=>a[i]-a[j]),out=[];
  for(let i=0;i<a.length;){
    let j=i+1;
    while(j<a.length&&a[order[i]]===a[order[j]])j++;
    const x=(i+j-a.length)/2;
    while(i<j)out[order[i++]]=x;
  }
  return out;
}
function corr(a,b) {
  const x=rank(a),y=rank(b);
  let xy=0,xx=0,yy=0;
  for(let i=0;i<x.length;i++){xy+=x[i]*y[i];xx+=x[i]**2;yy+=y[i]**2;}
  return xx*yy?xy/Math.sqrt(xx*yy):null;
}
function blocks(a) {
  if(a.length<10)return null;
  let seed=0x713579;
  const draws=[];
  for(let k=0;k<2000;k++){
    let sum=0,n=0;
    while(n<a.length) {
      seed=(Math.imul(1664525,seed)+1013904223)>>>0;
      const start=Math.floor(seed/4294967296*a.length);
      for(let j=0;j<5&&n<a.length;j++,n++)sum+=a[(start+j)%a.length];
    }
    draws.push(sum/a.length);
  }
  draws.sort((x,y)=>x-y);
  return [draws[49],draws[1949]];
}
function paired(a) {return {mean:avg(a),ci95:blocks(a)};}
function wealth(a) {
  let v=1,high=1,drawdown=0;
  for(const r of a){v*=1+r;high=Math.max(high,v);drawdown=Math.min(drawdown,v/high-1);}
  return {net:v-1,drawdown};
}
function reliability(rows,k){
  const bins=Array.from({length:10},()=>[]);
  for(const r of rows)bins[Math.min(9,Math.floor(10*r.probs[k]))].push(r);
  return bins.map((a,i)=>({lower:i/10,n:a.length,forecast:mean(a,r=>r.probs[k]),observed:mean(a,r=>r.y)})).filter(x=>x.n);
}
function report(groups,k) {
  const rows=clean(groups.flat()),dates=groups.map(clean).filter(g=>g.length);
  const full=[],selected=[],equal=[],delta=[],ic=[],omit=[];
  for(const g of groups){
    const eligible=clean(g);
    if(eligible.length>=5) {
      const rho=corr(eligible.map(r=>r.probs[k]),eligible.map(r=>r.excess));
      if(rho!==null)ic.push(rho);
    }
    const pick=g.slice().sort((a,b)=>b.probs[k]-a.probs[k]||a.symbol.localeCompare(b.symbol)).slice(0,5);
    if(eligible.length!==g.length||pick.length<5){omit.push(g[0].date);continue;}
    const ret=mean(pick,r=>r.net),all=mean(g,r=>r.net);
    full.push(...pick);selected.push(ret);equal.push(all);delta.push(ret-all);
  }
  const vs={};
  for(const base of ["half","expanding","n7","ticker"])
    vs[base]=paired(dates.map(g=>mean(g,r=>loss(r,base)-loss(r,k))));
  const dispersion=mean(rows,r=>(r.probs[k]-.5)**2);
  const alignment=2*mean(rows,r=>(r.probs[k]-.5)*(r.y-.5));
  const brier=mean(rows,r=>loss(r,k));
  assert(Math.abs(brier-(.25+dispersion-alignment))<1e-11);
  return {brier,dateBrier:mean(dates,g=>mean(g,r=>loss(r,k))),vs,dispersion,alignment,
    logLoss:mean(rows,r=>-Math.log(Math.max(1e-12,r.y?r.probs[k]:1-r.probs[k]))),
    brier2cost:mean(rows,r=>(r.probs[k]-Number(r.excess>.003))**2),
    forecast:mean(rows,r=>r.probs[k]),observed:mean(rows,r=>r.y),bins:reliability(rows,k),
    rankIC:avg(ic),rankDates:ic.length,top5:{dates:selected.length,omitted:omit,n:full.length,
      estimated:mean(full,r=>r.probs[k]),observed:mean(full,r=>r.y),advantage:paired(delta),
      excess:mean(full,r=>r.excess),excess2cost:mean(full,r=>r.excess-.003),
      portfolio:wealth(selected),eligible:wealth(equal),portfolio2cost:wealth(selected.map(v=>v-.003)),
      eligible2cost:wealth(equal.map(v=>v-.003))}};
}
function interval(a,y) {
  const [lo,mid,hi]=a;
  assert(lo<=mid&&mid<=hi&&Number.isFinite(lo+hi+y));
  return {coverage:+(y>=lo&&y<=hi),width:hi-lo,score:hi-lo+10*Math.max(0,lo-y,y-hi),medianAE:Math.abs(mid-y)};
}
function averages(a) {
  return Object.fromEntries(Object.keys(a[0]).map(k=>[k,mean(a,r=>r[k])]));
}
function distribution(groups) {
  const a=clean(groups.flat());
  const scenario=r=>interval(r.netQ.map(q=>1+q+.003),r.ratio);
  const empirical=r=>interval(r.priceQ,r.ratio);
  return {crps:mean(a,r=>r.crps),ownCRPS:mean(a,r=>r.naive),
    net:averages(a.map(r=>interval(r.netQ,r.net))),conditionalPrice:averages(a.map(scenario)),
    closeToClose:averages(a.map(empirical)),
    scoreBenefit:paired(groups.map(clean).filter(g=>g.length).map(g=>mean(g,r=>scenario(r).score-empirical(r).score))),
    gainPredicted:mean(a,r=>r.gain),gainObserved:mean(a,r=>+(r.net>0)),gainBrier:mean(a,r=>(r.gain-+(r.net>0))**2),
    meanExcessPredicted:mean(a,r=>r.expected),meanExcessActual:mean(a,r=>r.excess),
    meanNetPredicted:mean(a,r=>r.netMean),meanNetActual:mean(a,r=>r.net),
    weights:a[0].weights?averages(a.map(r=>r.weights)):null};
}
function summarize(data) {
  const {window,h,adjusted,tally,groups,archiveMatched}=data;
  const models={};
  for(const k of Object.keys(groups[0][0].probs))models[k]=report(groups,k);
  const dist=distribution(groups),old=archive.runs.find(r=>r.window[0]===window[0]&&r.h===h&&r.adjusted===adjusted);
  if(old) {
    const close=(v,w)=>assert(Math.abs(v-w)<1e-11,v+" != "+w);
    const ref=old.models.decay,m=models.n7;
    close(m.brier,ref.brier);close(m.rankIC,ref.meanRankIC);close(m.top5.advantage.mean,ref.top5.advantage);
    close(m.top5.portfolio.net,ref.top5.return);close(m.top5.portfolio.drawdown,ref.top5.endpointDrawdown);
    close(m.top5.observed,ref.top5.hit);close(m.top5.estimated,ref.top5.estimated);
    close(m.top5.advantage.ci95[0],ref.top5.advantage95[0]);close(m.top5.advantage.ci95[1],ref.top5.advantage95[1]);
    close(dist.crps,old.distribution.crps);close(dist.net.coverage,old.distribution.net80Coverage);
    close(models.ticker.brier,old.models.base.brier);
    if(h===10)close(models.v1.brier,old.models.v1.brier);
  }
  return {window,h,adjusted,tally,archiveMatched,models,distribution:dist};
}
const csvLine=a=>a.map(x=>x===null||x===undefined?"":String(x)).join(",");
if(require.main===module){
  const [dir,out]=process.argv.slice(2);
  fs.mkdirSync(out,{recursive:true});
  const runs=[],ex=[["from","basis","h","date","listing","exclusion","detail"]];
  const compact=[["from","basis","h","method","n","dates","brier","dateBrier","logLoss","rankIC","top5hit","adv","low","high","return","drawdown","brier2cost","top5Excess2cost"]];
  for(const file of fs.readdirSync(dir).filter(f=>/^\d{4}-(raw|adjusted)-(5|10|21)\.json$/.test(f)).sort()){
    const data=JSON.parse(fs.readFileSync(path.join(dir,file)));
    const result=summarize(data),prefix=[data.window[0],data.adjusted?"adjusted":"raw",data.h];
    runs.push(result);
    for(const x of data.exclusions)ex.push([...prefix,...x]);
    for(const [k,m] of Object.entries(result.models)) {
      const t=m.top5;
      compact.push([...prefix,k,data.tally.scored,data.tally.dates,m.brier,m.dateBrier,m.logLoss,m.rankIC,t.observed,
        t.advantage.mean,...t.advantage.ci95,t.portfolio.net,t.portfolio.drawdown,m.brier2cost,t.excess2cost]);
    }
    if(data.h===10&&data.window[0]==="2020-01-01"){
      const keys=Object.keys(data.groups[0][0].probs);
      const a=[["date","symbol","entry","exit","y","net","excess",...keys,"pGain","predExcess","net10","net50","net90","closeRatio","ratio10","ratio50","ratio90","effRows","effDates"]];
      for(const r of data.groups.flat())a.push([r.date,r.symbol,r.entryDate,r.exitDate,r.y,r.net,r.excess,...keys.map(k=>r.probs[k]),
        r.gain,r.expected,...r.netQ,r.ratio,...r.priceQ,r.weights.effRows,r.weights.effDates]);
      fs.writeFileSync(path.join(out,"primary-"+prefix[1]+".csv"),a.map(csvLine).join("\n")+"\n");
      fs.writeFileSync(path.join(out,"coefficients-"+prefix[1]+".json"),JSON.stringify(data.coefficients)+"\n");
    }
    console.log(file,"OK");
  }
  assert.equal(runs.length,24);
  fs.writeFileSync(path.join(out,"metrics.json"),JSON.stringify(runs,null,2)+"\n");
  fs.writeFileSync(path.join(out,"exclusions.csv"),ex.map(csvLine).join("\n")+"\n");
  fs.writeFileSync(path.join(out,"comparison.csv"),compact.map(csvLine).join("\n")+"\n");
}
module.exports={report,rank,corr,interval,blocks,summarize};
