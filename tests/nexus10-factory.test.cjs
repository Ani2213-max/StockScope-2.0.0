'use strict';
const {test}=require('node:test'),a=require('node:assert/strict');
const fs=require('node:fs'),path=require('node:path'),crypto=require('node:crypto');
const read=f=>fs.readFileSync(path.join(__dirname,'..',f),'utf8');
const N10=require('../nexus10/panel.js');
const file=JSON.parse(read('example/dashboard.json')),key=read('example/registry-public.txt').trim();
const html=read('docs/index.html');
function serialize(x){
  if(Array.isArray(x))return '['+x.map(serialize).join(',')+']';
  if(x!==null&&typeof x==='object')return '{'+Object.keys(x).sort().map(k=>serialize(k)+':'+serialize(x[k])).join(',')+'}';
  return JSON.stringify(x).replace(/[\u007f-\uffff]/g,c=>'\\u'+c.charCodeAt(0).toString(16).padStart(4,'0'));
}
function signPayload(p){
  const keys=crypto.generateKeyPairSync('ed25519');
  const pub=Buffer.from(keys.publicKey.export({format:'jwk'}).x,'base64url').toString('hex');
  const signature=crypto.sign(null,Buffer.from(serialize(p)),keys.privateKey).toString('hex');
  return [{payload:p,signature},pub];
}
test('NEXUS 10 app contains the same read-only panel and the signed synthetic report',async()=>{
  const built=JSON.parse(html.split('const N10_SAMPLE=')[1].split(';\n')[0]);
  a.deepEqual(built,{report:file,key});
  a.ok(html.includes(read('nexus10/panel.js').trim())&&html.includes(read('nexus10/panel.css').trim()));
  a.match(html,/id="n10Jump"/);a.match(html,/id="n10Factory"/);
  a.ok(!/fetch\(|localStorage|indexedDB|sessionStorage|sendBeacon|WebSocket|\.sign\(/.test(read('nexus10/panel.js')));
  a.equal(html,read('StockScope-Safari.html'));
  const p=await N10.verify(file,key);
  a.equal(p.sandbox,true);a.equal(p.verdict,'PROMOTE NOTHING');a.equal(p.readiness,0);
  a.deepEqual(p.experiments.map(x=>x.market),['US','CA']);
  a.equal(p.counts.failed_versions,1);
});
test('report mutation and unrelated or malformed keys fail',async()=>{
  const fake=structuredClone(file);fake.payload.experiments[1].id='CHANGED';
  await a.rejects(N10.verify(fake,key));
  const [,other]=signPayload(file.payload);
  for(const pub of [other,'0'.repeat(64),'public key',key.slice(1)])await a.rejects(N10.verify(file,pub));
});
test('even a correctly signed inconsistent count, future date or live outcome is rejected',async()=>{
  for(const change of [
    p=>p.counts.failed_versions--,p=>p.counts.tried=5,p=>p.counts.reserved=8,
    p=>p.experiments[0].stage='LIVE',p=>p.experiments[0].market='ZZ',p=>p.experiments[1].id='TEST-US',
    p=>p.experiments[0].locked='LIVE',p=>p.readiness=1,p=>p.asof=2e10,p=>p.sandbox=false,
    p=>p.verdict='PROMOTE',p=>p.counts.prior.variants=-1]){
      const p=structuredClone(file.payload);change(p);
      await a.rejects(N10.verify(...signPayload(p)));
  }
});
test('non-ASCII evidence, null earlier history, and mixed markets survive canonicalization',async()=>{
  const p=structuredClone(file.payload);p.counts.prior=null;p.experiments[0].family='Test é · Montréal 🚦';
  a.deepEqual(await N10.verify(...signPayload(p)),p);
});
test('the fixture has complete economics, both baselines, risk and exact multiplicity',()=>{
  const result=JSON.parse(read('example/validation.json'));
  a.equal(result.reports.length,4);
  for(const {metrics:m} of result.reports){
    a.deepEqual(Object.keys(m.comparisons).sort(),['control','placebo','strategy']);
    a.equal(m.paired.comparisons,48);
    for(const side of Object.values(m.comparisons)){
      for(const k of ['win_rate','expectancy','avg_loss','avg_win','drawdown','trades','costs','benchmark_excess'])a.ok(k in side);
      a.ok('slippage' in side.costs);
    }
  }
});
