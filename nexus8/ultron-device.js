/* ULTRON's optional on-device engine. No model file is fetched on page load or ordinary search.
   Pin the entire runtime and model, including the compatibility build used by WebKit.
   These are independent of the service worker shell. Delete only this feature's cache. */
const UltronDevice=(()=>{
  const name='ss-ultron-smol-v1';
  const cdn='https://cdn.jsdelivr.net/npm/@wllama/';
  const js=[cdn+'wllama@4.1.0/esm/index.min.js',117737,'2ecbe275d43cfcfb853d431dc4a988bfb39252410b4d647f51db867aa7d117c7'];
  const wasm=[cdn+'wllama@4.1.0/esm/wasm/wllama.wasm',10126184,'4479bbad00e1d88b434c846313ceac3e47b4fb96107e691546e78ea3d99f62f5'];
  const compat=[cdn+'wllama-compat@4.1.0/wasm/wllama.wasm',16841276,'2e2607e958db4acb1938fdda61bced292eefbde8d79bb6e3293db2392be8cd3d'];
  const weights=['https://huggingface.co/bartowski/SmolLM2-360M-Instruct-GGUF/resolve/7be6f65f1db715fe5dc5a4634c0d459b4eed42ec/SmolLM2-360M-Instruct-Q4_K_M.gguf',270590880,'2fa3f013dcdd7b99f9b237717fa0b12d75bbb89984cc1274be1471a465bac9c2'];
  let stored=false,machine=null,loading=null,idle=null;
  const aborted=signal=>{if(signal.aborted)throw new Error("Stopped");};
  // A dedicated database keeps downloaded files separate from both paper books.
  // Some WebKit sessions lose CacheStorage entries on navigation.
  function openFiles(){
    return new Promise((ok,fail)=>{
      const q=indexedDB.open(name,1);
      q.onupgradeneeded=()=>q.result.createObjectStore('parts');
      q.onerror=()=>fail(q.error);
      q.onsuccess=()=>{
        const db=q.result;
        db.onversionchange=()=>db.close();
        const run=(mode,op)=>new Promise((resolve,reject)=>{
          const tx=db.transaction('parts',mode),req=op(tx.objectStore('parts'));
          tx.oncomplete=()=>resolve(req.result);
          tx.onabort=()=>reject(tx.error||Error('Storage unavailable'));
        });
        ok({read:key=>run('readonly',s=>s.get(key)),
            write:(key,data)=>run('readwrite',s=>s.put(data,key)),
            delete:key=>run('readwrite',s=>s.delete(key)),
            close:()=>db.close()});
      };
    });
  }
  async function check(blob,[,bytes,expected]){
    if(blob.size!==bytes)throw Error('Incomplete file');
    const sum=await crypto.subtle.digest('SHA-256',await blob.arrayBuffer());
    const hex=Array.from(new Uint8Array(sum),n=>n.toString(16).padStart(2,'0')).join('');
    if(hex!==expected)throw Error('File check failed');
  }
  async function asset(spec,cache,download,signal,progress){
    const [url,size]=spec;
    aborted(signal);
    // Small buffers avoid browser limits on single large database records.
    const chunk=12*1024*1024;
    const parts=Math.ceil(size/chunk);
    const key=i=>parts===1?url:url+'?local-part='+i;
    if(cache){
      const pieces=[];
      for(let i=0;i<parts;i++){
        aborted(signal);
        const hit=await cache.read(key(i)).catch(()=>null);
        if(!hit)break;
        pieces.push(new Blob([hit]));
      }
      if(pieces.length===parts){
        const saved=new Blob(pieces);
        try{await check(saved,spec);return saved;}
        catch{await cache.delete(key(0));}
      }
    }
    if(!download)throw Error('Download device AI first.');
    const res=await fetch(url,{credentials:'omit',referrerPolicy:'no-referrer',cache:'no-store',signal});
    if(!res.ok)throw Error('Could not download a model file.');
    const reader=res.body?.getReader();
    let blob;
    if(!reader)blob=await res.blob();
    else{
      let received=0,last=-1;
      const stream=new ReadableStream({
        async pull(controller){
          const {value,done}=await reader.read();
          if(done){controller.close();return;}
          received+=value.byteLength;
          if(received>size){await reader.cancel();throw Error('File larger than expected');}
          const mb=Math.floor(received/1e6);
          if(mb!==last){progress(mb,Math.ceil(size/1e6));last=mb;}
          controller.enqueue(value);
        },cancel(){return reader.cancel();}
      });
      blob=await new Response(stream).blob();
    }
    aborted(signal);await check(blob,spec);aborted(signal);
    if(!cache)stored=false;
    else try{
      for(let i=0;i<parts;i++){
        aborted(signal);
        await cache.write(key(i),await blob.slice(i*chunk,(i+1)*chunk).arrayBuffer());
      }
    }catch{stored=false;aborted(signal);}
    return blob;
  }
  function freeLater(){
    clearTimeout(idle);
    idle=setTimeout(()=>{release();},5*60000);
  }
  async function release(){
    clearTimeout(idle);
    const old=machine;machine=null;
    if(old)await old.exit().catch(()=>{});
  }
  async function remove(){
    await release();stored=false;
    if(!globalThis.indexedDB)return;
    await new Promise((resolve,reject)=>{
      const req=indexedDB.deleteDatabase(name);
      req.onsuccess=()=>resolve();
      req.onerror=req.onblocked=()=>reject(Error('Storage is busy'));
    });
  }
  async function load(download,signal,report){
    if(machine)return machine;
    stored=true;
    if(!globalThis.crypto?.subtle||typeof WebAssembly==='undefined')throw Error('Device AI unavailable in this browser.');
    const cache=await openFiles().catch(()=>null);
    let ll;
    const urls=[];
    function url(blob,type){
      const value=URL.createObjectURL(blob.slice(0,blob.size,type));urls.push(value);return value;
    }
    const get=(spec,label)=>asset(spec,cache,download,signal,(done,total)=>report(label+' · '+done+' / '+total+' MB'));
    try{
      report('Checking device AI…');
      const script=url(await get(js,'AI software'),'text/javascript');
      aborted(signal);
      const {Wllama}=await import(script);
      // We provide verified blobs ourselves, including on browsers without OPFS.
      ll=new Wllama({default:script},{cacheManager:{},modelManager:{},suppressNativeLog:true});
      ll.setCompat({wasm:script});
      const spec=ll.getWorkerResources().compat?compat:wasm;
      const runtime=url(await get(spec,'AI engine'),'application/wasm');
      ll=new Wllama({default:runtime},{cacheManager:{},modelManager:{},suppressNativeLog:true});
      ll.setCompat({wasm:runtime});
      const model=await get(weights,'SmolLM2');
      aborted(signal);report('Starting AI on this device…');
      await ll.loadModel([model],{n_threads:1,n_batch:128,n_ubatch:128,n_ctx:1024,n_gpu_layers:0});
      aborted(signal);
      machine=ll;
      return machine;
    }catch(e){if(ll)await ll.exit().catch(()=>{});throw e;}
    finally{cache?.close();for(const item of urls)URL.revokeObjectURL(item);}
  }
  async function ready(download,signal,report){
    if(loading)throw Error('Device AI is busy.');
    clearTimeout(idle);
    try{
      loading=load(download,signal,report);
      return await loading;
    }finally{loading=null;freeLater();}
  }
  async function ask(messages,signal,report){
    const ll=await ready(false,signal,report);
    aborted(signal);clearTimeout(idle);
    report('Thinking on this device…');
    try{
      const r=await ll.createChatCompletion({messages,max_tokens:80,temperature:0,abortSignal:signal});
      aborted(signal);
      const text=r?.choices?.[0]?.message?.content;
      if(!text||r.choices[0].finish_reason==='length')throw Error('Incomplete answer');
      return text.trim();
    }finally{freeLater();}
  }
  return {ready,ask,release,remove,stored:()=>stored};
})();
