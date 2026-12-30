/* BEGIN NEXUS7 BOOK · a separate, transactional local research record */
const n7DBName="stockscope.nexus7";
function n7DB(mode,fn) {
  return new Promise((resolve,reject)=>{
    if(typeof indexedDB==="undefined"){reject(Error("Private storage unavailable"));return;}
    const req=indexedDB.open(n7DBName,1);
    req.onupgradeneeded=()=>req.result.createObjectStore("observations",{keyPath:"id"});
    req.onerror=()=>reject(req.error);
    req.onsuccess=()=>{
      const db=req.result;
      db.onversionchange=()=>db.close();
      const tx=db.transaction("observations",mode),book=tx.objectStore("observations");
      let result,problem;
      tx.oncomplete=()=>{db.close();resolve(result);};
      tx.onabort=()=>{db.close();reject(problem||tx.error||Error("Local storage unavailable"));};
      const read=book.getAll();
      read.onsuccess=()=>{
        try{result=fn(read.result.filter(x=>x.version===N7.version),book);}
        catch(e){problem=e;tx.abort();}
      };
    };
  });
}
function n7List() {
  return n7DB("readonly",rows=>rows.sort((a,b)=>b.issuedAt-a.issuedAt||a.symbol.localeCompare(b.symbol)));
}
function n7Update(panels,records) {
  return n7DB("readwrite",(rows,book)=>{
    let settled=0,review=0,saved=0;
    const held=new Set(),ids=new Set(rows.map(p=>p.id));
    const slot=p=>[p.benchmark,p.symbol,p.h].join("|");
    for (const p of rows) {
      if (p.status!=="pending") continue;
      const data=panels.get(p.benchmark),next=data?N7.settle(p,data,p.benchmark):p;
      if (next.status==="pending") held.add(slot(p));
      else { book.put(next); if(next.status==="settled")settled++;else review++; }
    }
    for (const p of records) {
      if (!p || ids.has(p.id) || held.has(slot(p))) continue;
      if (rows.length+saved>=12000) throw Error("Local book full. Export your observations.");
      book.add(p); saved++; ids.add(p.id);held.add(slot(p));
    }
    return {saved,settled,review};
  });
}
function n7Reset() {
  if (typeof indexedDB==="undefined") return Promise.resolve();
  return new Promise((resolve,reject)=>{
    const req=indexedDB.deleteDatabase(n7DBName);
    req.onsuccess=()=>resolve();
    req.onerror=req.onblocked=()=>reject(Error("Close other StockScope tabs and retry to clear NEXUS forecasts."));
  });
}
function n7Stats(rows) {
  const groups=new Map();
  for (const p of rows) {
    const key=[p.benchmark,p.h,p.mode].join("|");
    if (!groups.has(key)) groups.set(key,{symbol:p.benchmark,h:p.h,mode:p.mode,n:0,pending:0,review:0,
      paired:0,error6:0,error7:0,brier:0,base:0,observed:0,predicted:0,excess:0,inside:0,dates:new Set()});
    const g=groups.get(key);
    if (p.status!=="settled") {if(p.status==="pending")g.pending++;else g.review++;continue;}
    g.n++;g.dates.add(p.asOf);g.observed+=+p.win;g.predicted+=p.p;
    if (p.h===10 && Number.isFinite(p.v1)) {g.paired++;g.error6+=(p.v1-Number(p.win))**2;g.error7+=(p.p-Number(p.win))**2;}
    g.brier+=(p.p-Number(p.win))**2;g.base+=(p.base-Number(p.win))**2;
    g.excess+=p.excess;g.inside+=+(p.net>=p.netRange[0]&&p.net<=p.netRange[2]);
  }
  return [...groups.values()].sort((a,b)=>a.symbol.localeCompare(b.symbol)||a.h-b.h||a.mode.localeCompare(b.mode));
}
/* END NEXUS7 BOOK */
