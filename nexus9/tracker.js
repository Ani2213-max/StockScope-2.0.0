/* Local prospective audit only. Neither book can write to the other. */
const N9Tracker=((M,E)=>{
  'use strict';
  const dbName='stockscope.nexus9.price',table='forecasts';
  function candidate(snap,record,now){
    const f=record?.f;
    if(!snap?.live||!f)return null;
    const ticket=E.issue(snap,f,now);
    if(!ticket)return null;
    const {symbol,h,asOf,expected}=ticket;
    const rows=snap.data.stocks.find(v=>v.symbol===symbol)?.rows;
    const price=record.range?.levels?.[1];
    if(!rows||rows.at(-1)?.close!==ticket.reference||record.paths?.length!==h+1||
      record.paths.at(-1)?.q?.[1]!==price||record.paths.some((v,i)=>v.date!==expected[i+1]))return null;
    const input=M.project(rows,snap.data.market,asOf,h,price);
    if(!input)return null;
    return {id:M.version+':'+ticket.id,model:M.version,asOf,symbol,h,calendar:ticket.calendarId,
      end:expected.at(-1),status:'pending',ticket,...input};
  }
  function resolve(r,snap,now){
    if(r.model!==M.version||r.status!=='pending'||!snap?.live||snap.data.cal.id!==r.calendar)return r;
    const p=r.ticket;
    const review=reason=>({...r,status:'review',reason});
    if(!p||p.status!=='pending'||r.id!==M.version+':'+p.id||p.engine!=='nexus8-1'||
       p.calendarId!==r.calendar||p.symbol!==r.symbol||p.asOf!==r.asOf||p.h!==r.h||p.expected?.at(-1)!==r.end||
       p.reference!==r.predictions?.flat||!(p.sourceFetchedAt<=p.issuedAt&&p.issuedAt-p.sourceFetchedAt<=1500000))
      return review('Record mismatch');
    const y=E.resolve(p,snap,now);
    if(y.status==='pending')return r;
    if(y.status!=='settled'||y.exitDate!==r.end)return review(y.reason||'Date mismatch');
    const s=snap.data.stocks.find(x=>x.symbol===r.symbol),end=s?.rows[snap.data.days.indexOf(r.end)];
    const errors=M.losses(r.predictions,end?.close);
    return end?.date===r.end&&errors?{...r,status:'settled',actual:end.close,errors,checkedAt:now}:review('Missing close');
  }
  function store(fn){
    return new Promise((ok,fail)=>{
      const req=indexedDB.open(dbName,1);
      req.onupgradeneeded=()=>req.result.createObjectStore(table,{keyPath:'id'});
      req.onerror=()=>fail(req.error);
      req.onsuccess=()=>{
        const db=req.result;
        db.onversionchange=()=>db.close();
        const tx=db.transaction(table,fn?'readwrite':'readonly'),s=tx.objectStore(table),get=s.getAll();
        let rows;
        get.onsuccess=()=>{
          rows=get.result;
          if(fn)try{fn(rows,s);}catch{tx.abort();}
        };
        tx.oncomplete=()=>{db.close();ok(rows);};
        tx.onabort=()=>{db.close();fail(Error('Local price test storage unavailable'));};
      };
    });
  }
  async function refresh(snap,record,now){
    const p=candidate(snap,record,now);
    let result='';
    await store((rows,s)=>{
      for(const r of rows){
        const next=resolve(r,snap,now);
        if(next!==r)s.put(next);
      }
      if(!p)return;
      if(rows.some(r=>r.id===p.id)){result='This price test was already saved.';return;}
      if(rows.length>=5000){result='Price test storage is full. Existing results kept.';return;}
      s.add(p);result='Saved a price test on this device.';
    });
    return result;
  }
  function report(rows,calendar,h){
    const group=rows.filter(r=>r.model===M.version&&r.calendar===calendar&&r.h===h);
    const complete=group.filter(r=>r.status==='settled');
    const clean=[];
    for(const r of complete){
      const e=M.losses(r.predictions,r.actual);
      if(r.id!==M.version+':'+r.ticket?.id||r.ticket?.symbol!==r.symbol||r.ticket?.calendarId!==calendar||
        r.ticket.h!==h||r.ticket.asOf!==r.asOf||r.ticket.expected?.at(-1)!==r.end||r.ticket.reference!==r.predictions?.flat||
        !e||!M.names.every(k=>e[k]===r.errors?.[k]))continue;
      clean.push(r);
    }
    const pending=group.filter(r=>r.status==='pending').length;
    return {matched:clean.length,pending,review:group.length-pending-clean.length,...M.monitor(clean)};
  }
  // Attribute the change to a different starting price and a different multiplier.
  function change(rows,calendar,symbol,point){
    if(!point)return '';
    const prev=rows.filter(r=>r.model===M.version&&r.calendar===calendar&&r.symbol===symbol&&
      r.h===point.h&&r.asOf<point.asof&&r.status!=='review'&&r.predictions?.history>0&&r.predictions?.flat>0)
      .sort((a,b)=>b.asOf.localeCompare(a.asOf))[0];
    if(!prev)return 'Refresh on another trading day to compare estimates for the same period.';
    const f=prev.predictions,old=f.history/f.flat;
    const signed=x=>(x>=0?'+':'')+x.toFixed(2);
    return 'Since '+prev.asOf+', the estimate changed by '+signed(point.amount-f.history)+' '+prev.ticket.currency+
      '. The new close accounts for '+signed((point.close-f.flat)*old)+' and the change in past moves for '+
      signed(point.amount-point.close*old)+'. The forecast date also moved forward.';
  }
  return {candidate,resolve,refresh,report,change,list:()=>store()};
})(...(typeof module!=='undefined'&&module.exports?[require('./model.js'),require('../nexus8/engine.js')]:[N9Model,N8Engine]));
if(typeof module!=='undefined'&&module.exports)module.exports=N9Tracker;
