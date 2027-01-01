/* Read-only evaluation of previously issued, settled observations. No trading decisions. */
const N8Calibration=(()=>{
  const probability=p=>Number.isFinite(p)&&p>=0&&p<=1;
  // Logistic recalibration with intercept. Do not manufacture a fit at constant
  // predictions, boundary probabilities, one outcome, or separation.
  function slope(data){
    if(data.length<3||data.some(x=>x.p===0||x.p===1))return null;
    const points=data.map(x=>[Math.log(x.p/(1-x.p)),Number(x.win)]);
    const groups=[points.filter(v=>!v[1]),points.filter(v=>v[1])];
    const maxima=groups.map(g=>g.reduce((m,[x])=>Math.max(m,x),-Infinity));
    const minima=groups.map(g=>g.reduce((m,[x])=>Math.min(m,x),Infinity));
    if(maxima[0]<=minima[1]||maxima[1]<=minima[0])return null;
    let a=0,b=0;
    for(let i=0;i<60;i++){
      let u=0,v=0,w=0,r=0,s=0;
      for(const [x,y] of points){
        const q=1/(1+Math.exp(-a-b*x)),t=q*(1-q);
        u+=t;v+=t*x;w+=t*x*x;r+=y-q;s+=(y-q)*x;
      }
      const det=u*w-v*v;
      if(!(det>1e-12))return null;
      const da=(r*w-s*v)/det,db=(u*s-v*r)/det;
      a+=da;b+=db;
      if(Math.max(Math.abs(da),Math.abs(db))<1e-9)return Number.isFinite(b)?b:null;
    }
    return null;
  }
  function report(rows,calendarId,h,benchmark){
    const completed=rows.filter(r=>r?.calendarId===calendarId&&r.h===h&&r.benchmark===benchmark&&r.status==='settled');
    const ids=new Set(),duplicates=new Set();
    for(const row of completed){if(ids.has(row.id))duplicates.add(row.id);ids.add(row.id);}
    const pairs=completed.filter(r=>r.engine==='nexus8-1'&&r.id&&!duplicates.has(r.id)&&
      typeof r.win==='boolean'&&probability(r.p)&&probability(r.base)&&Array.isArray(r.expected)&&
      r.expected.length===r.h+2&&r.expected[0]===r.asOf&&r.asOf<r.issuedDay&&r.issuedDay<r.expected[2]&&
      r.entryDate===r.expected[2]&&r.exitDate===r.expected.at(-1)&&r.exitDate>r.entryDate&&
      Number.isFinite(r.issuedAt)&&Number.isFinite(r.sourceFetchedAt)&&r.sourceFetchedAt<=r.issuedAt&&r.issuedAt-r.sourceFetchedAt<=1500000);
    const dates=new Map();
    for(const r of pairs)dates.set(r.asOf,(dates.get(r.asOf)||0)+1);
    const n=pairs.length,err=key=>n?pairs.reduce((t,r)=>t+(r[key]-Number(r.win))**2,0)/n:null;
    const model=err('p'),baseline=err('base');
    return {n,excluded:completed.length-n,dates:dates.size,model,baseline,
      effectiveDates:n?n*n/[...dates.values()].reduce((s,k)=>s+k*k,0):0,
      skill:baseline>0?1-model/baseline:null,slope:slope(pairs)};
  }
  return {report};
})();
if(typeof module!=='undefined'&&module.exports)module.exports=N8Calibration;
