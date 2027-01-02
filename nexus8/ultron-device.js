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
  const small=['https://huggingface.co/bartowski/SmolLM2-135M-Instruct-GGUF/resolve/09816acd5d99df7be770d85ea30822623dab342c/SmolLM2-135M-Instruct-Q4_K_M.gguf',105454432,'2e8040ceae7815abe0dcb3540b9995eaa1fa0d2ca9e797d0a635ae4433c68c2d'];
  const chunk=12*1024*1024;
  const signatures=new Map([[weights,[
    "4279c5d905c0ad2928bb1816fc2ee662f855da59657896cd01ee70b9f76850fa",
    "c7b29a8c588d93c7f39978b2fc49a3f2c9aef81ef07451feafa80c88cf32a9e5",
    "5885701c26811f20b034b87e9582ce6b7516cfa55aad6d9e2c0d80a756a28209",
    "2462ef687f2954ccd2ebd8139fc24bbe26649e308bd740959f7bfda419d7da4c",
    "f0601a23592f43d2c7ffae7848168e44d4a2c2103ab103b1a126bd6e2d93401d",
    "cb2141e6e997d37a25be64f9a1fd210540434cd2d997bd322a42658084305878",
    "d608b0505f851729d1771b6b47de4fa84f48ab19b47651b41b2b1bd18a8f4a87",
    "8ae5d50a2e5e04a46c37b9d2634abaf38dc1c667f4b00df327fa4b198720faec",
    "ebb97f7c488882fd1b0f6aea7606f1590af4f6c5d7e95be239f06616f23f5bf8",
    "df6ababc27188ba56752f21c615eabf9e6fcee677eaf4f9b7f512b7df0afb01d",
    "2fcd2c305d76f0c37189b40a6abcd09a66dd1aaaf7327a32ab768bc37e9d6228",
    "a36b9ac0648e39602db16a97e931e02e7b62b4dc6e36ee2d7fff68159265e985",
    "107433453d7b80a96b209efce944bb972026e887f76bb425fe70b52926f6648e",
    "731510f566e7bdfbe08a12d2489681a54f6141fb911925ef69b5ee8f4c7d43da",
    "1e7f9c4e6991fc5149994cacbb86bf5eea35f899130fbed48f91be10d22478d7",
    "7a841dab4c9fb5d19897295c082bdeb59f22b8aabd8a946647f2da78ff5ed46c",
    "1fe775861afec35dcb86f8d3c021c7f1055e04b9ca088bcbcdec709871403858",
    "27e6a0168a797c876fe4672e16df5a55293637797c28935ad43c4cb2af5e692c",
    "19d210da0d3db26b1b6dc915383489a507061d837c43704a88044d0584685bbb",
    "71b5a508cd34c447f15c011c1d5815976c61d20bb98da650c59fc7d876057df2",
    "0c05447c250040aa4b34f4533ff80ac95d79b7c7b57373b15b17c9cb6f3b409d",
    "466840b0734bff11570f78c9693c7705285df36e87d5dcb22f20e86035ef18a3"
]],[small,[
    "44ae29c9ff7d5afbb1bc6f9195adb0c66cdb9d39bad87512c13831da18bc81c2",
    "96fefa8f7884579053b3f193ba73101611013e307a14fa1046c6d28b57b301f5",
    "19f79346d77765ce09ccaa9d64a4ec8ef6583ac40185210c6f0bf84bc7eeb394",
    "417f90b9763a435e35c1ae1b0a9b2721c67a8a3ac8d0e27ba764fb41dfd25e68",
    "eb6451c655ab89f3b3e678ef761880cab2eca70df3cc8d9d460605822cf13abe",
    "e3d32163abf1bdf8ca18f8869bcdf52d402a39ce7f278e042095969178c9bc8b",
    "eba52e34ba4c3548c1e914c069c135690c56ba55478f3f432d778d7f1cd83cd5",
    "e00ec49cc6e9ac95c238f3c1e2e3c4682a4e1591df08d63ecc724f8ae250d59d",
    "c4629cc73073adb41ba33e5032ed2b730c0d622c32626aa4e99289275c8dc9cf"
]]]);
  let sizeChoice='small';
  try{if(localStorage.getItem('ss_ultron_device')==='yes'&&localStorage.getItem('ss_ultron_size')!=='small')sizeChoice='standard';}catch{}
  const problem=help=>Object.assign(Error(help),{help});
  async function checked(data,expected){
    const sum=await crypto.subtle.digest('SHA-256',data);
    if(Array.from(new Uint8Array(sum),n=>n.toString(16).padStart(2,'0')).join('')!==expected)
      throw problem('The file failed its safety check. Retry on a trusted connection.');
  }
  async function asset(spec,cache,download,signal,progress,file){
    const [url,size,expected]=spec, hashes=signatures.get(spec),parts=Math.ceil(size/chunk);
    const key=i=>parts===1?url:url+'?local-part='+i;
    const length=i=>Math.min(chunk,size-i*chunk);
    const pieces=[];
    const verify=async(i,b)=>{
      if(b.byteLength!==length(i))throw problem('Part of the download is missing. Tap Download or resume.');
      if(hashes)await checked(b,hashes[i]);
    };
    async function save(b){
      const i=pieces.length;
      aborted(signal);await verify(i,b);aborted(signal);
      if(cache)try{await cache.write(key(i),b);}catch{stored=false;}
      else stored=false;
      pieces.push(new Blob([b]));
      progress(Math.ceil(Math.min(size,pieces.length*chunk)/1e6),Math.ceil(size/1e6));
    }
    if(cache)for(let i=0;i<parts;i++){
      aborted(signal);
      const b=await cache.read(key(i)).catch(()=>null);
      if(!b)break;
      try{await verify(i,b);}catch{await cache.delete(key(i)).catch(()=>{});break;}
      pieces.push(new Blob([b]));
    }
    // Old installations stored the same part keys. Verify each model chunk before use.
    // Only the much smaller executable assets use a whole-file buffer.
    const finish=async()=>{
      const blob=new Blob(pieces);
      if(!hashes)await checked(await blob.arrayBuffer(),expected);
      return blob;
    };
    if(pieces.length===parts)try{return await finish();}catch{
      pieces.length=0;
      if(cache)await cache.delete(key(0)).catch(()=>{});
    }
    if(!download)throw problem('This device needs the AI files. Tap Download or resume first.');
    if(file){
      if(file.size!==size)throw problem('Wrong model file. Choose the linked file for the selected size.');
      for(let i=pieces.length;i<parts;i++)await save(await file.slice(i*chunk,(i+1)*chunk).arrayBuffer());
      return finish();
    }
    const urls=hashes?[url]:[url,url.replace(cdn,'https://unpkg.com/@wllama/')];
    for(const source of urls){
      const stop=new AbortController(),cancel=()=>stop.abort();
      let timer,reader;
      const reset=()=>{clearTimeout(timer);timer=setTimeout(cancel,75000);};
      try{
        aborted(signal);signal.addEventListener('abort',cancel,{once:true});reset();
        const offset=pieces.length*chunk;
        progress(Math.floor(offset/1e6),Math.ceil(size/1e6));
        const fetchFile=range=>fetch(source,{credentials:'omit',referrerPolicy:'no-referrer',cache:'no-store',
          signal:stop.signal,...(range?{headers:{Range:'bytes='+offset+'-'}}:{})});
        let res;
        if(offset)try{res=await fetchFile(true);}catch{aborted(signal);}
        if(!res?.ok)res=await fetchFile(false);
        if(!res.ok)throw problem('Download returned HTTP '+res.status+'. Tap Download or resume.');
        // A server may ignore Range. Skip the verified prefix of a fresh response.
        let skip=res.status===206?0:offset;
        reader=res.body?.getReader();
        if(!reader)throw problem('This browser cannot stream AI files. Use the file option below.');
        let buf=new Uint8Array(length(pieces.length)),used=0;
        while(pieces.length<parts){
          reset();
          const {value,done}=await reader.read();
          if(done)throw problem('Download interrupted. Tap Download or resume to continue.');
          let at=Math.min(skip,value.length);skip-=at;
          while(at<value.length){
            if(pieces.length>=parts)throw problem('Unexpected file size. Retry the download.');
            const n=Math.min(buf.length-used,value.length-at);
            buf.set(value.subarray(at,at+n),used);at+=n;used+=n;
            if(used===buf.length){
              await save(buf.buffer);used=0;
              if(pieces.length<parts)buf=new Uint8Array(length(pieces.length));
            }
          }
        }
        return await finish();
      }catch(e){
        aborted(signal);
        if(source===urls.at(-1))throw e.help?e:problem(stop.signal.aborted?'The connection timed out. Tap Download or resume.':
          hashes?'The model download stopped. Resume or load the linked file below.':'Both software sources failed. Allow jsDelivr or unpkg and try again.');
        pieces.length=0;
      }finally{
        clearTimeout(timer);signal.removeEventListener('abort',cancel);stop.abort();
        reader?.cancel().catch(()=>{});
      }
    }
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
  async function load(download,signal,report,choice,file){
    if(machine&&choice===sizeChoice&&!file)return machine;
    if(machine)await release();
    sizeChoice=choice;
    stored=true;
    if(!globalThis.crypto?.subtle||typeof WebAssembly==='undefined')throw problem('Device AI needs a secure browser with WebAssembly. Open StockScope in Safari.');
    const cache=await openFiles().catch(()=>null);
    let ll;
    const urls=[];
    function url(blob,type){
      const value=URL.createObjectURL(blob.slice(0,blob.size,type));urls.push(value);return value;
    }
    let stage='AI software';
    const get=(spec,label,input)=>{stage=label;return asset(spec,cache,download,signal,(done,total)=>report(label+' · '+done+' / '+total+' MB'),input);};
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
      const model=await get(choice==='standard'?weights:small,'SmolLM2',file);stage='Model startup';
      aborted(signal);report('Starting AI on this device…');
      await ll.loadModel([model],{n_threads:1,n_batch:32,n_ubatch:32,n_ctx:1024,n_gpu_layers:0});
      aborted(signal);
      machine=ll;
      return machine;
    }catch(e){
      if(ll)try{await ll.exit();}catch{}
      aborted(signal);
      throw problem(stage+' — '+(e.help||(stage==='Model startup'?'Close other tabs and retry with Small.':'The browser could not run this file. Reopen StockScope in Safari.')));
    }
    finally{cache?.close();for(const item of urls)URL.revokeObjectURL(item);}
  }
  async function ready(download,signal,report,choice=sizeChoice,file=null){
    if(loading)throw Error('Device AI is busy.');
    clearTimeout(idle);
    try{
      loading=load(download,signal,report,choice,file);
      return await loading;
    }finally{loading=null;freeLater();}
  }
  async function ask(messages,signal,report){
    const ll=await ready(false,signal,report);
    aborted(signal);clearTimeout(idle);
    report('Thinking on this device…');
    try{
      const r=await ll.createChatCompletion({messages,max_tokens:56,temperature:0,abortSignal:signal});
      aborted(signal);
      const text=r?.choices?.[0]?.message?.content;
      // The compact model can continue past its first sentence into unrelated claims.
      // Require a complete sentence, including when it ran out of tokens.
      const sentence=text?.trim().match(/^[^.!?\n]{12,300}[.!?](?=\s|$)/)?.[0];
      if(!sentence)throw Error('Incomplete answer');
      return sentence;
    }finally{freeLater();}
  }
  return {ready,ask,release,remove,stored:()=>stored,choice:()=>sizeChoice,
    link:choice=>(choice==='standard'?weights:small)[0]+'?download=true'};
})();
