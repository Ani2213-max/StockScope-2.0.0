'use strict';
const {test}=require('node:test'),a=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path');
const read=f=>fs.readFileSync(path.join(__dirname,'..',f),'utf8');
const html=read('docs/index.html'),archive=JSON.parse(html.split('const N8_ARCHIVE=')[1].split(';\n')[0]);
const M=require('../nexus9/model.js'),T=require('../nexus9/tracker.js'),E=require('../nexus8/engine.js');
const {summarize}=require('../nexus9/replay.cjs'),market=archive.markets.US;
const days=E.calendar(market.calendar).sessions.filter(x=>x>='2023-01-01').slice(0,580);
function series(j=0){
  return days.map((date,i)=>{
    const close=100+2*Math.sin(i*.8+j*.2)+Math.sin(i*.29)+i/520;
    return {date,close,adjClose:close,volume:2000};
  });
}
function fixture(n=520,adjust=false){
  const now=Date.parse(days[n]+'T16:00Z');
  const items=Object.entries(market.feeds).map(([symbol,feed],j)=>{
    const rows=series(j).slice(0,n),close=rows.map(x=>x.close);
    const result={meta:{symbol,currency:'USD',exchangeName:feed.venue,exchangeTimezoneName:'America/New_York',
      instrumentType:symbol==='SPY'?'ETF':'EQUITY',dataGranularity:'1d'},
      timestamp:rows.map(x=>Date.parse(x.date+'T15:00Z')/1000),
      indicators:{quote:[{open:close,close,high:close.map(x=>x+1),low:close.map(x=>x-1),volume:rows.map(x=>x.volume)}],
      adjclose:[{adjclose:close.map((x,i)=>adjust&&symbol==='NVDA'&&i>=522?x*.95:x)}]}};
    return {source:'yahoo',symbol,requestSymbol:symbol,fetchedAt:now-500,payload:{chart:{result:[result]}}};
  });
  return {now,snap:E.fresh(market,items,'NVDA',now)};
}
test('NEXUS 10 app, report, model and PWA agree. There is still one stock page',()=>{
  a.equal(html,read('StockScope-Safari.html'));
  a.match(html,/<title>StockScope · NEXUS 10/);
  a.match(JSON.parse(read('docs/manifest.webmanifest')).name,/NEXUS 10/);
  for(const name of ['model','tracker','review','research'])a.ok(html.includes(read('nexus9/'+name+'.js').trim()));
  a.equal(html.split('id="stockPage"').length,2);
  const report=JSON.parse(html.split('const N9_REPORT=')[1].split(';\n')[0]);
  a.deepEqual(report,require('../nexus9/validation.json'));
  a.equal(report.modelSha,require('node:crypto').createHash('sha256').update(read('nexus9/model.js')).digest('hex'));
  a.equal(report.cells.length,6);
  for(const row of report.cells){
    a.equal(row.attempted,row.omitted+row.review+row.n+row.excludedByModel);
    a.equal(row.settled.n,row.n+row.excludedByModel);
    a.ok(row.dates<=row.n);
  }
});
test('The same price prefix has the same estimates. Reject future, absent and mismatched observations',()=>{
  const x=series(),b=series(1),i=510;
  const predict=()=>M.project(x.slice(0,i),b.slice(0,i),days[i-1],10,107);
  const old=predict();
  a.ok(old&&old.predictions.history===107&&old.predictions.flat===x[i-1].close);
  x[i].adjClose=99999;b[i+1].close=1;a.deepEqual(predict(),old);
  a.equal(M.project(x,b,days[i-1],10,107),null);
  for(const defect of [{date:days[i-2]},{adjClose:null},{volume:0},{close:0},{disputed:true},{adjClose:9000}]){
    const data=x.slice(0,i);data[i-1]={...data[i-1],...defect};
    a.equal(M.project(data,b.slice(0,i),days[i-1],10,107),null);
  }
  a.equal(M.project(x.slice(0,i),b.slice(0,i),days[i-1],1,107),null);
  a.equal(M.losses(old.predictions,NaN),null);
  a.equal(M.losses({...old.predictions,flat:100,history:105},103).history,2);
});
test('Only branded, fresh records with matching paths issue. Wait for the correct exit and flag adjustment changes',()=>{
  const {snap,now}=fixture(),r=E.forecast(snap.data,'NVDA',5);
  const p=T.candidate(snap,r,now);
  a.ok(p);a.equal(p.status,'pending');a.equal(p.end,days[525]);
  a.equal(T.candidate({...snap},r,now),null);
  a.equal(T.candidate(snap,r,now+1500000),null);
  a.equal(T.candidate(snap,{...r,paths:r.paths.slice(1)},now),null);
  a.equal(T.candidate({live:false},r,now),null);
  const early=fixture(525),later=fixture(526),split=fixture(526,true);
  a.equal(T.resolve(p,early.snap,early.now),p);
  const closed=T.resolve(p,later.snap,later.now);
  a.equal(closed.status,'settled');
  a.equal(closed.actual,later.snap.data.stocks.find(s=>s.symbol==='NVDA').rows.at(-1).close);
  a.equal(T.resolve(closed,later.snap,later.now),closed);
  a.equal(T.resolve(p,split.snap,split.now).status,'review');
  a.equal(T.resolve({...p,h:10},later.snap,later.now).status,'review');
  a.equal(T.report([closed],p.calendar,p.h).matched,1);
  a.equal(T.report([{...closed,actual:1}],p.calendar,p.h).review,1);
  a.equal(T.report([closed],'another',p.h).matched,0);
  a.match(T.change([p],p.calendar,p.symbol,{asof:days[520],h:5,amount:111,close:99}),/new close/);
});
test('Monitoring gives one vote per date, skips overlaps and compares two full sets of eight',()=>{
  const data=Array.from({length:16},(_,i)=>({asOf:days[7*i],end:days[7*i+6],
    errors:Object.fromEntries(M.names.map(k=>[k,k==='history'&&i>=8?4:1]))}));
  a.equal(M.monitor(data.slice(1)).worse,false);
  a.equal(M.monitor(data).worse,true);
  const same={...data[0],errors:{...data[0].errors,flat:3}};
  const overlapping={...same,asOf:days[1],end:days[7]};
  a.equal(M.monitor([same,overlapping,...data]).dates,16);
  a.equal(M.monitor([same,...data]).all.flat,17/16);
  a.deepEqual(summarize(data),summarize(data));
  a.deepEqual(summarize(data.slice(0,6)).intervals,{});
  a.deepEqual(summarize(data).intervals['blend-flat'],[0,0]);
});
