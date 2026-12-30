/* Optional adapter for original JSON, before validHistory can drop dated defects.
   Descriptors are created from the authenticated listing directory / actual request.
   This module performs no request, cache, enrollment or storage. */
const N7Provider=((S)=>{
  "use strict";
  const zones=new Map();
  function dateIn(ms,zone){
    if(!Number.isFinite(ms)||Math.abs(ms)>8.64e15)throw Error("Invalid timestamp");
    if(!zones.has(zone))zones.set(zone,new Intl.DateTimeFormat("en-CA",{timeZone:zone,year:"numeric",month:"2-digit",day:"2-digit"}));
    const parts=zones.get(zone)
      .formatToParts(ms);
    return ["year","month","day"].map(t=>parts.find(p=>p.type===t).value).join("-");
  }
  function decode(d,cal,now) {
    if(!d||!d.symbol||d.symbol!==d.requestSymbol||d.currency!==cal.currency||d.calendarId!==cal.id||
      !cal.venues.includes(d.venue)||!Number.isFinite(d.fetchedAt)||!Number.isFinite(now)||now<d.fetchedAt||
      now-d.fetchedAt>25*60000||d.stale||d.offline||d.imported||d.demo||d.error)
      throw Error("Untrusted, stale or mismatched response");
    const payload=d.payload;
    let bars;
    if(d.source==="yahoo"){
      const r=payload?.chart?.result?.[0],q=r?.indicators?.quote?.[0];
      if(payload?.chart?.error||payload?.chart?.result?.length!==1||r?.meta?.symbol!==d.symbol||
        r.meta.currency!==d.currency||r.meta.exchangeTimezoneName!==cal.zone||!q||
        !Array.isArray(r.timestamp)||r.meta.dataGranularity!=="1d")throw Error("Wrong Yahoo listing, zone or interval");
      const adj=r.indicators.adjclose?.[0]?.adjclose;
      bars=r.timestamp.map((t,i)=>{
        if(typeof t!=="number"||!(t>0))throw Error("Unplaceable session");
        return {date:dateIn(1000*t,cal.zone),open:q.open?.[i],close:q.close?.[i],
          high:q.high?.[i]??null,low:q.low?.[i]??null,volume:q.volume?.[i]??null,
          openObserved:Number.isFinite(q.open?.[i])&&q.open[i]>0,adjClose:adj?.[i]??null};
      });
    }else if(d.source==="stockanalysis"){
      if(payload?.status!==200||!Array.isArray(payload?.data))throw Error("Malformed stock history");
      bars=payload.data.map(b=> {
        if(typeof b?.t!=="string"||!/^\d{4}-\d\d-\d\d$/.test(b.t)||!Number.isFinite(Date.parse(b.t))||
          new Date(b.t).toISOString().slice(0,10)!==b.t)throw Error("Unplaceable session");
        return {date:b.t,open:b.o,high:b.h??null,low:b.l??null,close:b.c,volume:b.v??null,
          openObserved:Number.isFinite(b.o)&&b.o>0};
      });
    }else throw Error("Unsupported response");
    if(!bars.length)throw Error("Empty history");
    return {symbol:d.symbol,currency:d.currency,calendarId:d.calendarId,sector:d.sector||null,venue:d.venue,bars};
  }
  function panel(focus,benchmark,peers,cal,now) {
    if(!focus||focus.symbol===cal.benchmark||focus.kind!=="stock"||benchmark?.symbol!==cal.benchmark)
      throw Error("Wrong study universe");
    const before=dateIn(now,cal.zone);
    const ref=decode(benchmark,cal,now),list=[decode(focus,cal,now)],bad=[];
    for(const p of peers||[]){
      if(p?.symbol===focus.symbol)continue;
      try {
        if(p?.kind!=="stock")throw Error("Wrong asset class");
        list.push(decode(p,cal,now));
      }catch(e){bad.push({symbol:p?.symbol,reason:e.message});}
    }
    const data=S.panel(list,ref,before,cal);
    const last=data.days.at(-1);
    if(!last||now-Date.parse(last)>8*86400000)throw Error("No recent scheduled session");
    return {data,rejected:bad.concat(data.rejected)};
  }
  return Object.freeze({decode,panel});
})(typeof module!=="undefined"&&module.exports?require("./nexus7-sessions.js"):N7Sessions);
if(typeof module!=="undefined"&&module.exports)module.exports=N7Provider;
