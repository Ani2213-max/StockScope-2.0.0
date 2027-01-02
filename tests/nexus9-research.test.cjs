'use strict';
const {test}=require('node:test'),a=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm'),path=require('node:path');
const read=name=>fs.readFileSync(path.join(__dirname,'..',name),'utf8');
const app=read('docs/index.html').split('<script>')[1].split('/* --- Init --- */')[0];
const now=Date.parse('2027-01-01T15:00Z');
function api(){
  const output={hidden:true};
  const ctx={URL,setTimeout,clearTimeout,AbortController,document:{getElementById(){return output;}},
    localStorage:{getItem(){return null;},setItem(){}},N9Model:require('../nexus9/model.js'),
    N8:{forecastFor:()=>({asof:'2026-12-30',close:100})}};
  vm.runInNewContext(app+'\nglobalThis.subject={reportedOrders,safeHref,curOf,money,fwBenchmark,isCanadian,esc};\n}',ctx);
  Object.assign(ctx,ctx.subject,{$:()=>output});
  vm.runInNewContext(read('nexus9/research.js')+read('nexus9/review.js')+'\nglobalThis.subject={N9Research,N9Review,reportedOrders};',ctx);
  return {...ctx.subject,output};
}
test('Do not count grants, option exercises, future trades, zero values or reversed transaction directions as insider trades',()=>{
  const {reportedOrders}=api();
  const purchase={code:'P',shares:4,price:3,value:12,ad:'A',date:'2026-12-29'};
  const txns=[purchase,{...purchase,code:'S',ad:'D'},{...purchase,code:'A'},{...purchase,code:'M'},
    {...purchase,code:'S'},{...purchase,ad:'D'},{...purchase,price:0},{...purchase,date:'2026-12-31'},
    {...purchase,date:'2027-01-06'},{...purchase,date:'2026-01-01'}];
  const rows=reportedOrders([{date:'2026-12-30',txns}],'SEC Form 4',now);
  a.equal(rows.length,1);a.equal(rows[0].txns.length,2);
  a.equal(rows[0].txns[0].code,'P');a.equal(rows[0].txns[1].code,'S');
  a.equal(reportedOrders([{date:'2027-02-01',txns}],'SEC Form 4',now).length,0);
  a.equal(txns.length,10);
});
test('An unread filing stays unconfirmed. Earnings use past dates and an authenticated link only',()=>{
  const {N9Research:R}=api();
  const ev={title:'4 — filed 2026-12-29',url:'https://www.sec.gov/Archives/edgar/data/1/2',date:'2026-12-29'};
  const r={symbol:'NVDA',price:100,linked:{components:[
    {key:'insider',evidence:[{...ev,unconfirmed:true},{...ev,url:'https://other.invalid/',title:'Form 4',purchase:true}]},
    {key:'events',evidence:[{...ev,title:'8-K',meta:'items 2.02'},{...ev,title:'10-Q',date:'2027-01-02'}]},
    {key:'news',evidence:[{...ev,url:'javascript:alert()'},{...ev,date:'2026-01-01'}]}
  ]}};
  const f=R.facts(r,now);
  a.equal(f.unchecked.date,ev.date);a.equal(f.insider,undefined);a.equal(f.news,undefined);
  a.equal(f.results.title,'8-K');a.match(f.earnings,/next earnings date is unconfirmed/);
  r.linked.components[0].evidence=[{...ev,title:'Form 4 — A',purchase:true,source:'SEC Form 4'}];
  a.equal(R.facts(r,now).insider.source,'SEC Form 4');
});
test('Research and forecast warn on a stale quote or closing-price conflict and clear the warning when the dates agree',()=>{
  const {N9Review:R,output}=api();
  const r={symbol:'NVDA',price:100,date:'2026-12-31'};
  R.dates(r);a.match(output.textContent,/newer price/);
  R.dates({...r,date:'2026-12-30',price:105});a.match(output.textContent,/disagree/);
  R.dates({...r,date:'2026-12-30'});a.equal(output.hidden,true);
});
