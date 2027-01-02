'use strict';
const {test}=require('node:test'),a=require('node:assert/strict');
const fs=require('node:fs'),path=require('node:path'),vm=require('node:vm');
const read=p=>fs.readFileSync(path.join(__dirname,'..',p),'utf8');
const app=read('docs/index.html');
const bundle=JSON.parse(app.split('const N8_ARCHIVE=')[1].split(';\n')[0]);
const web=require('../nexus8/safari-data.js'),engine=require('../nexus8/engine.js');
test('Safari and download use identical modules, application identity and user storage',()=>{
 a.equal(app,read('StockScope-Safari.html'));
 for(const name of ['engine.js','ledger.js','safari-data.js','ui.js','style.css'])
   a.ok(app.includes(read('nexus8/'+name).trim()),name);
 for(const name of ['sessions','factors','provider'])a.ok(app.includes(read('research/nexus7-'+name+'.js').trim()));
 a.equal(JSON.parse(read('docs/manifest.webmanifest')).id,'./');
 a.match(app,/localStorage\.getItem\("ss_"\+k\)/);
 a.ok(app.includes('stockscope.nexus7')&&app.includes('stockscope.nexus8.paper'));
 a.match(read('docs/sw.js'),/nexus-10\.0-[0-9a-f]{16}/);
 a.ok(app.includes('N8.open("Scan","",mkt)'));
});
test('the web snapshot can never issue. It has no raw research history',()=>{
 let seen=0;
 for(const [code,m] of Object.entries(bundle.markets)){
  const c=engine.calendar(m.calendar),dates=c.sessions;
  a.equal(m.asof,dates.filter(x=>x<bundle.before).at(-1));
  for(const file of Object.values(m.feeds))a.deepEqual(Object.keys(file).sort(),['symbol','venue']);
  for(const [symbol,row] of Object.entries(m.display)){
    seen++;
    a.equal(row.closes.at(-1).date,m.asof);
    a.ok(row.closes.length<=59);
    for(const h of [5,10,21]){
      const r=row[h];
      if(!r.f){a.ok(r.error);a.equal(h,21);continue;}
      a.equal(r.f.symbol,symbol);a.equal(r.f.h,h);
      a.equal(r.dates.at(-1),dates[dates.indexOf(m.asof)+h+1]);
      a.deepEqual(r.range.levels,r.paths.at(-1).q);
      a.ok(r.contributors.every(x=>x.exit<=r.f.asOf&&x.weight>0));
      a.equal(engine.issue({live:true,earliest:Date.now()},r.f,Date.now()),null);
    }
  }
  const rows=bundle.scans[code].rows;
  a.equal(rows.length,new Set(rows.map(r=>r[0])).size);
  a.ok(rows.length>Object.keys(m.display).length);
  a.ok(rows.every(r=>r[4]===null||typeof r[4]==='number'));
 }
 a.equal(seen,31);
});
test('stale strength stays missing and Canadian listing identity is never guessed',()=>{
 const day='2026-12-29',r={symbol:'RY.TO',currency:'CAD',exchange:'XTSE',rs_rating:88,current_price:0,rs_as_of_date:'2026-12-24'};
 const live=web.compact(r,'CA',day);a.equal(live[3],null);a.equal(live[4],null);
 a.equal(web.compact({...r,rs_as_of_date:day},'CA',day)[4],88);
 a.throws(()=>web.compact({...r,symbol:'RY'},'CA',day));
 a.throws(()=>web.compact({...r,currency:'USD'},'CA',day));
});
test('the quote adapter only sends fixed listing and daily range without credentials',async()=>{
 let urls=[];
 const ctx={RELAYS:{fortress:{wrap:url=>url}},module:{exports:{}},fetch:async(url,opts)=>{
    a.equal(opts.credentials,'omit');a.equal(opts.redirect,'error');a.equal(opts.referrerPolicy,'no-referrer');
    const m=url.match(/^https:\/\/query1\.finance\.yahoo\.com\/v8\/finance\/chart\/([A-Z.]+)\?range=5y&interval=1d$/);
    a.ok(m);urls.push(m[1]);
    return {ok:true,headers:{get:()=>null},text:async()=>JSON.stringify({chart:{result:[{meta:{symbol:m[1]},timestamp:[1]}]}})};
 }};
 vm.runInNewContext(read('nexus8/safari-data.js'),ctx);
 const api=ctx.module.exports;await api.market(bundle.markets.CA);
 a.deepEqual(urls.sort(),Object.keys(bundle.markets.CA.feeds).sort());
 await a.rejects(api.market({calendar:{sectors:{'NO?x=1':'test'},benchmark:'SPY'}}),/Invalid research universe/);
});
test('a failed chunk or incoherent generation never replaces a full scan',async()=>{
 const day='2026-12-29',market={market:'CA',as_of_date:day,rs_as_of_date:day,features:{scan:true},pages:{scan:{path:'markets/ca/scan/manifest.json'}},
  freshness:{date_coherence_status:'coherent',scan_as_of_date:day,snapshot_as_of_date:day}};
 const data=[{markets:{CA:market},data_root:'g/generation/'},
  {as_of_date:day,rs_as_of_date:day,schema_version:'static-scan-v2',chunks:[{path:'markets/ca/scan/chunks/chunk-0001.json',count:1}]},
  {chunk_index:1,rows:[],schema_version:'static-scan-v2'}];
 const ctx={module:{exports:{}},fetch:async()=>({ok:true,headers:{get:()=>null},text:async()=>JSON.stringify(data.shift())})};
 vm.runInNewContext(read('nexus8/safari-data.js'),ctx);
 await a.rejects(ctx.module.exports.scan('CA'),/disagree/);
});
