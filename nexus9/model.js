/* Independent paper forecasts. A close target is different from a return after costs.
   Never select the winner of a replay to generate the displayed price. */
const N9Model=(()=>{
  'use strict';
  const version='price-9.0.0', names=['flat','history','trend','reversal','market','blend'];
  const good=x=>Number.isFinite(x)&&x>0;
  const mean=a=>a.reduce((s,x)=>s+x,0)/a.length;
  const cap=(x,m)=>Math.min(m,Math.max(-m,x));
  const date=x=>typeof x==='string'&&/^\d{4}-\d\d-\d\d$/.test(x)&&Number.isFinite(Date.parse(x))&&new Date(x).toISOString().slice(0,10)===x;
  function stats(rows,field='adjClose'){
    if(!Array.isArray(rows)||rows.length!==61)return null;
    const r=[];
    for(let i=0;i<rows.length;i++){
      const b=rows[i],prev=rows[i-1];
      if(!b||!date(b.date)||!good(b[field])||!good(b.close)||b.disputed||b.volume===0)return null;
      if(!i)continue;
      const gap=Date.parse(b.date)-Date.parse(prev.date);
      if(gap<86400000||gap>5*86400000)return null;
      const change=Math.log(b[field]/prev[field]);
      if(!Number.isFinite(change)||Math.abs(change)>Math.log(1.4))return null;
      r.push(change);
    }
    const avg=mean(r),vol=Math.sqrt(r.reduce((s,x)=>s+(x-avg)**2,0)/(r.length-1));
    if(!(vol>1e-7)||r.filter(x=>x===0).length>12)return null;
    // The cap applies only to the model. Outcomes are never clipped.
    const moves=r.map(x=>cap(x,3*vol)),last=moves.slice(-20);
    const recent=Math.sqrt(mean(last.map(x=>x*x)));
    const strength=mean(last)*Math.sqrt(20)/vol;
    const state=recent>1.5*vol?'Unusually volatile':strength>1?'Rising':strength< -1?'Falling':'Mixed';
    return {state,moves,vol,recent};
  }
  function project(stock,market,asOf,h,history){
    if(![5,10,21].includes(h)||!good(history)||!date(asOf))return null;
    const cut=a=>Array.isArray(a)?a.slice(-61):[];
    const x=cut(stock),b=cut(market);
    if(x.at(-1)?.date!==asOf||b.at(-1)?.date!==asOf||x.some((v,i)=>!v||v.date!==b[i]?.date))return null;
    const sx=stats(x),sb=stats(b);
    if(!sx||!sb)return null;
    const flat=x.at(-1).close,days=h+1;
    const a=sx.moves,m=sb.moves,am=mean(a),mm=mean(m);
    const variance=mean(m.map(v=>(v-mm)**2));
    if(variance<1e-14)return null;
    const beta=cap(mean(m.map((v,i)=>(v-mm)*(a[i]-am)))/variance,2);
    const bound=0.5*sx.vol*Math.sqrt(days);
    const trend=cap(days*mean(a.slice(-20)),bound);
    const reversal=cap(-mean(a.slice(-5))*Math.min(days,5),bound);
    const macro=cap(days*beta*mean(m.slice(-20)),bound);
    const damping=sb.state==='Unusually volatile'||sx.state==='Unusually volatile'?0.5:1;
    // Fixed shrinkage toward no change. No future-fitted coefficients.
    const blend=damping*(trend+reversal+macro)/6;
    const price=v=>flat*Math.exp(v);
    const predictions={flat,history,trend:price(trend),reversal:price(reversal),market:price(macro),blend:price(blend)};
    return names.every(k=>good(predictions[k]))?{predictions,market:sb.state,stock:sx.state}:null;
  }
  function losses(predictions,end){
    if(!good(end)||!names.every(k=>good(predictions?.[k])))return null;
    const r=Object.fromEntries(names.map(k=>[k,100*Math.abs(predictions[k]-end)/predictions.flat]));
    return names.every(k=>Number.isFinite(r[k]))?r:null;
  }
  // A date receives equal weight regardless of how many tickers were viewed.
  function byDate(rows){
    const map=new Map();
    for(const row of rows){
      if(!date(row.asOf)||!date(row.end)||row.asOf>=row.end||!names.every(k=>Number.isFinite(row.errors?.[k])&&row.errors[k]>=0))continue;
      if(!map.has(row.asOf))map.set(row.asOf,[]);
      map.get(row.asOf).push(row);
    }
    return [...map].sort(([a],[b])=>a.localeCompare(b)).map(([asOf,g])=>({asOf,end:g.map(r=>r.end).sort().at(-1),n:g.length,
      errors:Object.fromEntries(names.map(k=>[k,mean(g.map(r=>r.errors[k]))]))}));
  }
  function monitor(rows){
    let until='';
    const dates=byDate(rows).filter(row=>{
      if(row.asOf<=until)return false;
      until=row.end;return true;
    });
    const report=g=>Object.fromEntries(names.map(k=>[k,mean(g.map(row=>row.errors[k]))]));
    const recent=dates.length>=8?report(dates.slice(-8)):null;
    const prior=dates.length>=16?report(dates.slice(-16,-8)):null;
    return {dates:dates.length,all:dates.length?report(dates):null,recent,prior,
      worse:!!(prior&&recent.history-recent.flat>0&&recent.history-recent.flat>prior.history-prior.flat)};
  }
  return Object.freeze({version,names:Object.freeze(names),project,stats,losses,byDate,monitor});
})();
if(typeof module!=='undefined'&&module.exports)module.exports=N9Model;
