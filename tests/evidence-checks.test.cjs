'use strict';
const test=require('node:test'),a=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path');
const read=p=>fs.readFileSync(path.join(__dirname,'..',p),'utf8');
const html=read('docs/index.html'),checks=require('../nexus8/calibration.js');
function observation(i,p,win,base=.5){
  return {engine:'nexus8-1',calendarId:'us',h:5,benchmark:'SPY',status:'settled',id:'a'+i,
    p,win,base,issuedAt:2000,sourceFetchedAt:1500,asOf:'2026-12-01',issuedDay:'2026-12-02',
    expected:['2026-12-01','2026-12-02','2026-12-03','2026-12-04','2026-12-07','2026-12-08','2026-12-09'],
    entryDate:'2026-12-03',exitDate:'2026-12-09'};
}
const report=rows=>checks.report(rows,'us',5,'SPY');
test('Paired Brier skill and logistic calibration use the recorded base on the same settled rows',()=>{
 const rows=[false,false,false,true,true,true,true,false].map((win,i)=>observation(i,i<4?.25:.75,win));
 const data=report(rows);
 a.equal(data.n,8);a.equal(data.dates,1);a.equal(data.effectiveDates,1);
 a.equal(data.model,.1875);a.equal(data.baseline,.25);a.equal(data.skill,.25);
 a.ok(Math.abs(data.slope-1)<1e-7);
 const rev=report(rows.map(x=>({...x,win:!x.win})));
 a.ok(rev.skill<0);a.ok(Math.abs(rev.slope+1)<1e-7);
 a.equal(report(rows.map(r=>({...r,base:r.p}))).skill,0);
});
test('Do not report undefined skill or infer a slope from separation, boundaries or constant forecasts',()=>{
 a.equal(report([]).skill,null);a.equal(report([]).slope,null);
 const rows=[observation(1,.2,false,0),observation(2,.6,true,1),observation(3,.7,true,1)];
 a.equal(report(rows).skill,null);a.equal(report(rows).slope,null);
 a.equal(report(rows.map(x=>({...x,p:.6}))).slope,null);
 a.equal(report([observation(0,0,false),...rows]).slope,null);
});
test('Unsettled, mixed-market, duplicate, late or unpaired records cannot improve the scoreboard',()=>{
 const one=observation(0,.4,false);
 const rows=[{status:'pending'},{status:'review'},{h:10},{benchmark:'XIU.TO'},{calendarId:'ca'},
    {p:NaN},{base:null},{issuedDay:one.entryDate},{engine:'other'},{sourceFetchedAt:3000},
    {win:'false'},{exitDate:'2030-01-01'}].map((x,i)=>({...one,...x,id:'r'+i}));
 const before=JSON.stringify(rows);
 const value=report([...rows,one,one,observation(20,.1,true)]);
 a.equal(value.n,1);a.equal(JSON.stringify(rows),before);
 a.equal(value.excluded,9);
});
function luminance(hex){
 const c=hex.match(/[a-f0-9]{2}/gi).map(t=>parseInt(t,16)/255).map(x=>x<=.04045?x/12.92:((x+.055)/1.055)**2.4);
 return .05+.2126*c[0]+.7152*c[1]+.0722*c[2];
}
test('Light theme verdicts meet 4.5 to 1 on both surfaces and dark colors remain intact',()=>{
 for(const [tag,dark] of [['BUY_THE_DIP','8FE8BE'],['TRIM','FFB27A']]){
  a.ok(html.includes('.v-'+tag+'{color:#'+dark+'}'));
  const s=html.split('html[data-genesis-theme="light"] .v-'+tag+'{color:#')[1];
  a.ok(s,tag+' requires a light color');
  for(const bg of ['FFFFFF','F4F7F5']){
    a.ok(luminance(bg)/luminance(dark)<2);
    a.ok(luminance(bg)/luminance(s.slice(0,6))>=4.5);
  }
 }
 a.ok(html.indexOf('researchSummary(r)+')<html.indexOf('id="ultronMount"'));
});
test('Risk summaries cover the exact displayed portfolios and use no doubled-cost penalty for passive controls',()=>{
 const archive=JSON.parse(html.split('const N8_ARCHIVE=')[1].split(';\n')[0]);
 const summary=JSON.parse(read('nexus8/risk-intervals.json'));
 a.deepEqual(JSON.parse(html.split('const N8_RISK=')[1].split(';\n')[0]),summary);
 for(const [market,study] of Object.entries(archive.study)){
  const {rows,last,first,draws}=summary[market];
  a.equal(draws,4000);a.equal(last,study.end);a.equal(first,study.firstEntry);
  a.deepEqual(Object.keys(rows).sort(),Object.keys(study.risks).sort());
  for(const [k,row] of Object.entries(rows)){
    for(const band of [row.sharpe,row.drawdown])a.ok(band.length===2&&band.every(Number.isFinite)&&band[0]<=band[1]);
    a.ok(row.drawdown[1]<=0&&row.drawdown[0]>=-1);
    if(k===archive.markets[market].calendar.benchmark)a.equal(row.doubleCostTotal,undefined);
    else a.ok(row.doubleCostTotal<study.risks[k].endingMultipliers['50']-1);
  }
 }
});
