/* Isolated paper book. All read/update/write decisions run inside a single IDB transaction. */
const N8Book=(()=>{
  const name="stockscope.nexus8.paper",table="observations";
  function change(fn){
    return new Promise((resolve,reject)=>{
      if(!globalThis.indexedDB)return reject(Error('Storage unavailable'));
      const req=indexedDB.open(name,1);
      req.onupgradeneeded=()=>req.result.createObjectStore(table,{keyPath:'id'});
      req.onerror=()=>reject(Error('Cannot open paper book'));
      req.onsuccess=()=>{
        const db=req.result,tx=db.transaction(table,fn?'readwrite':'readonly'),s=tx.objectStore(table);
        let error,rows;
        const get=s.getAll();
        get.onsuccess=()=>{
          rows=get.result;
          try{if(fn)fn(rows,s);}catch(e){error=e;tx.abort();}
        };
        tx.oncomplete=()=>{db.close();resolve(rows);};
        tx.onabort=()=>{db.close();reject(error||Error('Cannot save. Check available space.'));};
      };
    });
  }
  const list=()=>change(),record=p=>change((rows,s)=>{
    if(!p||p.status!=='pending'||p.version!==N7Sessions.paired.version)throw Error('Invalid paper observation');
    if(rows.some(r=>r.id===p.id))throw Error('This symbol, date and horizon are already recorded.');
    s.add(p);
  });
  const settle=(panel,now)=>change((rows,s)=>{
    for(const r of rows)if(r.status==="pending"){
      const next=N8Engine.resolve(r,panel,now);
      if(next.status==='settled'||next.status==='review')s.put(next);
    }
  });
  const clear=()=>change((rows,s)=>s.clear());
  return Object.freeze({list,record,settle,clear});
})();
