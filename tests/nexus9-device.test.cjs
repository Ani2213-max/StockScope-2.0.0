'use strict';
const {test}=require('node:test'),a=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm');
const path=require('node:path'),crypto=require('node:crypto');
const read=name=>fs.readFileSync(path.join(__dirname,'..',name),'utf8');
const script=read('nexus8/ultron-device.js'),hash=x=>crypto.createHash('sha256').update(x).digest('hex');
function subject(bytes,fetch,cache=new Map(),engine=false){
  const c={crypto:crypto.webcrypto,Uint8Array,Blob,setTimeout,clearTimeout,AbortController,fetch};
  // Test tiny pieces with the production transport logic. No browser or external data required.
  vm.runInNewContext(script.replace('const chunk=12*1024*1024;','const chunk=4;')
    .replace('return {ready,ask,release,remove','return {signatures,asset,ready,ask,release,remove')+'\nglobalThis.dev=UltronDevice;',c);
  const spec=[engine?'https://cdn.jsdelivr.net/npm/@wllama/engine':'https://example.org/file',bytes.length,hash(bytes)];
  if(!engine)c.dev.signatures.set(spec,Array.from({length:Math.ceil(bytes.length/4)},(_,i)=>hash(bytes.slice(i*4,i*4+4))));
  const db={write:async(k,b)=>cache.set(k,b),read:async k=>cache.get(k),delete:async k=>cache.delete(k)};
  return {cache,run:(online=true,file=null,signal=new AbortController().signal)=>c.dev.asset(spec,db,online,signal,()=>{},file)};
}
test('An interrupted model resumes at the last checked chunk, then opens offline without any fetch',async()=>{
  let n=0;
  const {run,cache}=subject('abcdefghij',async(u,o)=>{
    n++;a.equal(o.credentials,'omit');a.equal(o.referrerPolicy,'no-referrer');
    if(n===1)return new Response('abcde');
    a.equal(o.headers.Range,'bytes=4-');return new Response('efghij',{status:206});
  });
  await a.rejects(run(),/interrupted/);a.equal(cache.size,1);
  a.equal(await (await run()).text(),'abcdefghij');
  a.equal(await (await run(false)).text(),'abcdefghij');a.equal(n,2);
});
test('When Range is ignored, skip the saved prefix and never trust a mismatched model',async()=>{
  let n=0;
  const {run,cache}=subject('abcdefghij',async()=>new Response(++n===1?'abcdxxxx':'abcdefghij'));
  await a.rejects(run(),/safety check/);a.equal(cache.size,1);
  a.equal(await (await run()).text(),'abcdefghij');
  cache.set([...cache.keys()][1],Buffer.from('XXXX'));
  await a.rejects(run(false),/needs the AI files/);
  a.equal(await (await run()).text(),'abcdefghij');
});
test('An engine outage tries the pinned backup. Altered software fails both checks',async()=>{
  const seen=[];
  const {run}=subject('runtime',async u=>{
    seen.push(u);
    if(seen.length===1)throw Error('Unavailable');
    return new Response('runtime');
  },new Map(),true);
  a.equal(await (await run()).text(),'runtime');
  a.ok(seen[0].startsWith('https://cdn.jsdelivr.net/'));a.ok(seen[1].startsWith('https://unpkg.com/'));
  await a.rejects(subject('runtime',async()=>new Response('ruined!'),new Map(),true).run(),/safety check/);
});
test('Manual files are checked locally and cancellation does not start a fetch',async()=>{
  let calls=0;
  const {run}=subject('verified',async()=>{calls++;throw Error('Should be offline');});
  const ctl=new AbortController();ctl.abort();
  await a.rejects(run(true,null,ctl.signal),/Stopped/);
  await a.rejects(run(true,new Blob(['short'])),/Wrong model/);
  await a.rejects(run(true,new Blob(['invalid!'])),/safety check/);
  a.equal(await (await run(true,new Blob(['verified']))).text(),'verified');
  a.equal(calls,0);
});
test('Backup market host handles temporary outages only. Identity failures and rate limits stop the refresh',async()=>{
  const src=read('nexus8/safari-data.js'),m={calendar:{sectors:{RY:'x'},benchmark:'SPY'}};
  const calls=[];
  let fail=true;
  const ctx={RELAYS:{fortress:{wrap:u=>u}},fetch:async url=>{
    calls.push(url);
    if(url.includes('query1')&&fail)return {ok:false,status:fail===true?503:429};
    const symbol=fail?url.split('chart/')[1].split('?')[0]:'WRONG';
    return new Response(JSON.stringify({chart:{result:[{meta:{symbol},timestamp:[1]}]}}));
  }};
  vm.runInNewContext(src+'\nglobalThis.api=N8Safari;',ctx);
  const rows=await ctx.api.market(m);
  a.equal(rows.length,2);a.equal(calls.filter(u=>u.includes('query2')).length,2);
  calls.length=0;fail=false;
  await a.rejects(ctx.api.market(m),/Unexpected/);a.ok(!calls.some(u=>u.includes('query2')));
  fail=429;
  await a.rejects(ctx.api.market(m),/429/);a.ok(!calls.some(u=>u.includes('query2')));
});
