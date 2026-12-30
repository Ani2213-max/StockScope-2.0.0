/* NEXUS 8. The only shared state is the injected, frozen version of each engine. */
const N8Engine = ((core,S,F,P)=>{
  "use strict";
  const strict=S.paired, trusted=new WeakSet(),origin=new WeakMap();
  function calendar(m){
    const entries=Array.from(m.codes,(c,i)=>({date:new Date(Date.parse(m.from)+i*86400000).toISOString().slice(0,10),
      status:({o:"open",e:"early","-":"closed"})[c]}));
    return S.calendar({...m,entries});
  }
  function feed(v,m){
    return {symbol:v.symbol,sector:m.sectors[v.symbol],venue:v.venue,currency:m.currency,calendarId:m.id,
      bars:v.values.map(([date,open,high,low,close,volume,adjClose])=>({date,open,high,low,close,volume,adjClose}))};
  }
  function archive(m,before,full=false){
    const cal=calendar(m.calendar),stocks=Object.keys(m.calendar.sectors).map(k=>feed(m.feeds[k],m.calendar));
    const ref=feed(m.feeds[cal.benchmark],m.calendar);
    return {data:(full?S.timeline:S.panel)(stocks,ref,before,cal),stocks,ref,live:false};
  }
  function fresh(m,items,focus,now){
    const cal=calendar(m.calendar), keys=[...Object.keys(m.calendar.sectors),cal.benchmark];
    if(!Object.hasOwn(m.calendar.sectors,focus)||items.length!==keys.length||
       new Set(items.map(r=>r.symbol)).size!==keys.length) throw Error("Incomplete market refresh");
    const desc=keys.map(symbol=>{
      const item=items.find(r=>r.symbol===symbol),meta=item?.payload?.chart?.result?.[0]?.meta;
      const venue=m.feeds[symbol].venue, benchmark=symbol===cal.benchmark;
      if(!item||item.source!=="yahoo"||item.requestSymbol!==symbol||meta?.exchangeName!==venue||
         meta.instrumentType!==(benchmark?"ETF":"EQUITY"))throw Error("Unverified venue or instrument for "+symbol);
      return {...item,kind:benchmark?"ETF":"stock",venue,currency:cal.currency,calendarId:cal.id,
        sector:m.calendar.sectors[symbol]};
    });
    const ref=desc.pop(),primary=desc.find(r=>r.symbol===focus);
    const result=P.panel(primary,ref,desc,cal,now);
    if(result.rejected.length)throw Error("Rejected history. No partial refresh applied.");
    const d=result.data;
    for(const x of [d.ref,...d.stocks]){
      if(x.malformed||x.offSession.length||!(x.rows.at(-1)?.adjClose>0))
        throw Error("Incomplete latest session or off-calendar row for "+x.symbol);
    }
    const resultSnapshot=Object.freeze({data:d,live:true,earliest:Math.min(...items.map(x=>x.fetchedAt))});
    trusted.add(resultSnapshot);return resultSnapshot;
  }
  function issue(snapshot,f,now) {
    if(!trusted.has(snapshot)||!Number.isFinite(now)||!Number.isFinite(snapshot.earliest)||now<snapshot.earliest||now-snapshot.earliest>1500000||
       origin.get(f)!==snapshot.data||snapshot.data.days.at(-1)!==f?.asOf||!snapshot.data.stocks.some(x=>x.symbol===f.symbol))return null;
    const p=strict.issue(f,now);
    if(!p||p.calendarId!==snapshot.data.cal.id)return null;
    return Object.freeze({...p,expectedExcess:f.excess.mean,sourceFetchedAt:snapshot.earliest,engine:"nexus8-1"});
  }
  function resolve(p,snapshot,now){
    if(!trusted.has(snapshot)||!Number.isFinite(now)||!Number.isFinite(snapshot.earliest)||now<snapshot.earliest||now-snapshot.earliest>1500000)return p;
    return strict.settle(p,snapshot.data);
  }
  function forecast(d,symbol,h){
    const model=strict.build(d,h),t=model.supply.find(x=>x.symbol===symbol),s=d.stocks.find(x=>x.symbol===symbol);
    if(!s)return null;
    const f=t&&strict.forecast(d,h,symbol)[0], n=model.own.get(symbol)?.length||0;
    const dates=d.cal.sessions.slice(d.cal.sessions.indexOf(d.days.at(-1))+1).slice(0,h+1);
    const issues=[s,d.ref].flatMap(x=>x.issues.slice(-64).flatMap((e,i)=>e?[x.symbol+' '+d.days.slice(-64)[i]+' '+e]:[]));
    const base={s,n,issues,reviewed:model.reviewed,dates};
    if(!f||dates.length!==h+1)return {...base,error:issues[0]||(!t?'Insufficient eligible history or missing adjustment data':'Calendar or model coverage unavailable')};
    const own=model.own.get(symbol),range=F.closeRange(model,t,s.rows);
    // Each point is a separate empirical quantile at that offset. No synthetic interpolation.
    const paths=dates.map((date,j)=>({date,q:F.interval(own.map(r=>s.rows[r.i+j+1].close/r.reference)).map(q=>q*t.reference)}));
    const distribution=core.estimate(model,t,true);
    const weights=f.mode==="pooled"?F.weightReport(model,distribution):null;
    // Contributions come from exactly the positive masses used in the weighted CDF.
    const ordered=model.byExcess.filter(r=>f.mode==="pooled"||r.symbol===symbol);
    const contributors=distribution.excess.values.map(([value,weight],i)=>{
      const row=ordered[i];
      if(!row||row.excess!==value||d.days[row.i+h+1]>f.asOf)throw Error("Historical exposure mismatch");
      return {symbol:row.symbol,origin:row.date,exit:d.days[row.i+h+1],rs:row.rs,weight,value};
    }).sort((a,b)=>b.weight-a.weight);
    if(Math.abs(contributors.reduce((s,x)=>s+(x.value>0?x.weight:0),0)-f.excess.p)>1e-7)
      throw Error("Historical weights fail reconciliation");
    origin.set(f,d);
    return {...base,f,range,paths,weights,contributors,x:F.factors(t,s.rows,d.market)};
  }
  function summary(rows) {
    const settled=rows.filter(x=>x.status==="settled");
    const avg=fn=>settled.length?settled.reduce((s,x)=>s+fn(x),0)/settled.length:null;
    return {total:rows.length,n:settled.length,review:rows.filter(x=>x.status==="review").length,
      brier:avg(x=>(x.p-Number(x.win))**2),hit:avg(x=>Number(x.win)),excess:avg(x=>x.excess)};
  }
  return Object.freeze({archive,calendar,fresh,issue,resolve,forecast,summary});
})(...(typeof module!=="undefined"&&module.exports?
 [require("../research/nexus7.js"),require("../research/nexus7-sessions.js"),require("../research/nexus7-factors.js"),require("../research/nexus7-provider.js")]:
 [N7,N7Sessions,N7Factors,N7Provider]));
if(typeof module!=="undefined"&&module.exports)module.exports=N8Engine;
