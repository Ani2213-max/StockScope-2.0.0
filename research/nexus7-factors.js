/* Pure research features. All indices below are relative to a prefix ending at T. */
const N7Factors=(()=>{
  "use strict";
  const mean=a=>a.reduce((s,x)=>s+x,0)/a.length;
  function factors(f,s,b) {
    const i=f.i;
    if(i<63||s[i]?.date!==f.date||b[i]?.date!==f.date)throw Error("Mismatched date");
    const active=[];
    for(let k=i-62;k<=i;k++)active.push(s[k].close/s[k-1].close-b[k].close/b[k-1].close);
    const center=mean(active);
    const sd=Math.sqrt(active.reduce((q,x)=>q+(x-center)**2,0)/62);
    return [f.rs/Math.max(.01,sd*Math.sqrt(63)),
      b[i].close/b[i-5].close-s[i].close/s[i-5].close,b[i].close/b[i-21].close-1,f.residual];
  }
  function interval(a) {
    if(!a.length||a.some(x=>!Number.isFinite(x)))throw Error("Missing observations");
    const sorted=a.slice().sort((x,y)=>x-y);
    return [.1,.5,.9].map(q=>sorted[Math.ceil(q*sorted.length)-1]);
  }
  function closeRange(m,f,series) {
    const own=m.own.get(f.symbol),end=f.i;
    if(!own||own.length<(m.h===21?12:20)||series[end]?.date!==f.date||series[end].close!==f.reference)return null;
    const ratios=own.map(r=>{
      const z=r.i+m.h+1;
      if(z>end||series[r.i]?.date!==r.date||series[r.i].close!==r.reference||!series[z])throw Error("Immature or mismatched label");
      return series[z].close/r.reference;
    });
    if(ratios.some(x=>!(x>0&&Number.isFinite(x))))return null;
    const q=interval(ratios);
    return {asOf:f.date,exitOffset:m.h+1,n:own.length,q,levels:q.map(v=>v*f.reference)};
  }
  function weightReport(m,p) {
    const values=p.excess.values;
    if(!values||values.length!==m.byExcess.length)throw Error("Need pooled, retained distribution");
    const dates=new Map(),sectors=new Map();
    let squares=0,mass=0;
    for(let i=0;i<values.length;i++){
      const [x,w]=values[i],r=m.byExcess[i];
      if(x!==r.excess||!(w>0))throw Error("Weight order or mass");
      dates.set(r.date,(dates.get(r.date)||0)+w);
      sectors.set(r.sector,(sectors.get(r.sector)||0)+w);
      mass+=w;squares+=w*w;
    }
    if(Math.abs(mass-1)>1e-7)throw Error("Weight sum");
    const grouped=[...dates.values()];
    return {effRows:mass*mass/squares,effDates:mass*mass/grouped.reduce((s,w)=>s+w*w,0),
      maxDate:Math.max(...grouped),maxSector:Math.max(...sectors.values()),nDates:dates.size};
  }
  return Object.freeze({factors,interval,closeRange,weightReport});
})();
if(typeof module!=="undefined"&&module.exports)module.exports=N7Factors;
