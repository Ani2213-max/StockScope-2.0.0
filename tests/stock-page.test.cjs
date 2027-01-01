'use strict';
const {test}=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs'),path=require('node:path'),vm=require('node:vm');
const read=p=>fs.readFileSync(path.join(__dirname,'..',p),'utf8');
const html=read('docs/index.html'),engine=require('../nexus8/engine.js');
const archive=JSON.parse(html.split('const N8_ARCHIVE=')[1].split(';\n')[0]);
const ui=read('nexus8/ui.js');
const entry='return Object.freeze({render,open,navigate,syncStock,destroy,forecastFor,refreshTheme:redraw});';
function fixture(){
  // Expose private helpers in the VM only. Run the real view with a chart spy.
  const series=[],calls=[];
  const chart={addSeries(type,opts){return {setData(data){series.push({opts,data});}};},
    timeScale(){return {fitContent(){}};},remove(){}};
  const ctx={N8Engine:engine,N8Book:{},N8_ARCHIVE:archive,
    location:{protocol:'https:',hostname:'ani2213-max.github.io'},
    window:{LightweightCharts:{createChart:(target,config)=>{assert.equal(config.timeScale.lockVisibleTimeRangeOnResize,true);return chart;},ColorType:{Solid:'Solid'}},scrollTo(){}},
    $:()=>({scrollIntoView(){}}),esc:String,forecastAccess:x=>'Research only '+x,
    runResearch:(...args)=>calls.push(args)};
  assert.ok(ui.includes(entry));
  vm.runInNewContext(ui.replace(entry,'return {state,forecast,historyGraph,possible,navigate};')+'\nglobalThis.api=N8;',ctx);
  return {...ctx.api,series,calls};
}
const dayLabel=day=>new Date(day+'T12:00:00Z').toLocaleDateString('en-US',
  {timeZone:'UTC',month:'short',day:'numeric',year:'numeric'});
const money=(code,value)=>(code==='CA'?'C$':'US$')+value.toLocaleString('en-CA',
  {minimumFractionDigits:2,maximumFractionDigits:2});
test('Every saved stock and horizon shows one dated estimate or explains why it is missing',()=>{
  const {forecast,state}=fixture();
  for(const [code,m] of Object.entries(archive.markets)){
    const sessions=engine.calendar(m.calendar).sessions,start=sessions.indexOf(m.asof);
    for(const [symbol,rows] of Object.entries(m.display)){
      for(const h of [5,10,21]){
        Object.assign(state,{code,symbol,h});
        const result=forecast(),record=rows[h];
        assert.doesNotMatch(result,/\b(median|lowest|highest|percentile|brier|probability|upper|lower|odds)\b/i);
        if(!record.f){
          assert.ok(result.includes('No '+h+'-day estimate for '+symbol));
          assert.doesNotMatch(result,/n8possible|n8chart|n8record/);
          continue;
        }
        const amount=money(code,record.range.levels[1]);
        assert.equal(result.split('id="n8possible"').length,2);
        assert.ok(result.includes('>'+amount+'</strong>'),symbol+' '+h);
        assert.ok(result.includes('On '+dayLabel(sessions[start+h+1])));
        assert.ok(result.includes('>'+money(code,record.f.reference)+'</b>'));
        assert.ok(result.includes(dayLabel(m.asof)));
        assert.match(result,/id="n8record" disabled/);
      }
    }
  }
});
test('The only dashed series starts at the reference close and ends on the same price and day as the card',()=>{
  const {historyGraph,series}=fixture();
  for(const m of Object.values(archive.markets)){
    for(const rows of Object.values(m.display)){
      for(const h of [5,10,21]){
        const r=rows[h];if(!r.f)continue;
        series.length=0;
        historyGraph({...r,s:{rows:rows.closes}});
        assert.equal(series.length,2);
        const [past,possible]=series;
        assert.equal(past.opts.lineStyle,0);
        assert.equal(possible.opts.lineStyle,2);
        assert.equal(possible.data.length,h+2);
        assert.equal(possible.data[0],past.data.at(-1));
        assert.equal(past.data.at(-1).value,r.f.reference);
        for(const [i,point] of possible.data.slice(1).entries()){
          assert.equal(point.time,r.dates[i]);
          assert.equal(point.value,r.paths[i].q[1]);
        }
        assert.equal(possible.data.at(-1).value,r.range.levels[1]);
      }
    }
  }
});
test('Reject a wrong ticker, period, close, off-calendar session, stale date, incomplete path or invalid price',()=>{
  const {possible}=fixture(),m=archive.markets.US,row=m.display.NVDA;
  const original={...row[10],s:{rows:row.closes}},sessions=engine.calendar(m.calendar).sessions;
  const point=r=>possible(r,'NVDA',10,m.asof,sessions);
  assert.equal(point(original).amount,row[10].range.levels[1]);
  for(const change of [
    r=>r.f.symbol='AMD',r=>r.f.h=5,r=>r.f.reference+=1,r=>r.f.asOf=r.dates[0],
    r=>r.s.rows.pop(),r=>r.paths.pop(),r=>r.paths[1].q[1]=NaN,r=>r.paths[2].q[1]=0,
    r=>r.paths[0].date=r.dates[0]='2027-01-01',r=>r.paths.at(-1).q[1]+=1,
    r=>r.range.levels[1]=Infinity,r=>r.range.levels[1]=-1
  ]){
    const copy=structuredClone(original);change(copy);
    assert.equal(point(copy),null,String(change));
  }
});
test('Research-only and imported symbols never inherit an estimate or trigger online lookup of an imported name',()=>{
  const {forecast,state,navigate,calls}=fixture();
  assert.match(forecast(),/n8possible/);
  Object.assign(state,{code:'CA',symbol:'SERV.V'});
  assert.match(forecast(),/No price estimate for SERV\.V/);
  assert.doesNotMatch(forecast(),/n8possible|n8chart|n8record/);
  Object.assign(state,{symbol:'RY.TO',imported:true});
  assert.match(forecast(),/Imported prices/);
  assert.doesNotMatch(forecast(),/n8possible|n8chart|n8record/);
  state.symbol='LOCALFILE';
  navigate({},true);
  assert.deepEqual(calls,[['RY.TO',null,null,false,true]]);
  navigate({page:'Research'});navigate({page:'Forecast'});
  assert.equal(calls.length,1,'jumping sections must not restart a search');
});
test('Initial preview computes research without recording, explicit research still records',()=>{
  const source=read('research/app-forward.js');
  const fn=source.slice(source.indexOf('function fwAttach('),source.indexOf('function fwResearchHtml('));
  assert.ok(html.includes(fn.trim()));
  const writes=[],ctx={
    fwCalendarDay:()=>archive.before,fwDataState:()=>null,fwForecast:()=>({available:true}),
    fwBenchmark:()=> 'SPY',fwLedger:()=>[],fwRecord:()=>({symbol:'NVDA',benchmark:'SPY'}),
    fwStudyTag:()=> 'test',fwRecordEvent:()=>null,fwWrite:rows=>writes.push(rows)
  };
  vm.runInNewContext(fn,ctx);
  const r={symbol:'NVDA',barsData:[],benchBars:[]};
  ctx.fwAttach(r,true);
  assert.equal(r.forward.available,true);assert.equal(writes.length,0);
  ctx.fwAttach(r);
  assert.equal(writes.length,1);assert.equal(writes[0][0].symbol,'NVDA');
  assert.match(html,/if\(!opts\.preview&&!r\.stale&&!r\.imported\)/);
});
test('One search, a single stock, and in-page destinations for forecast, research, news, charts and tools',()=>{
  const markup=html.slice(html.indexOf('function mountStockPage()'),html.indexOf('function paintSearchResults('));
  for(const id of ['ticker','searchForm','stockPage','stockResearch','researchOut','marketPanel','n8','n8tools']){
    assert.equal(markup.split('id="'+id+'"').length,2,id);
  }
  for(const section of ['Forecast','Research','News','Chart','More'])assert.ok(markup.includes('data-jump="'+section+'"'));
  assert.ok(markup.includes('N8.syncStock("")'));
  assert.ok(html.includes('N8.syncStock(sym,!!bars)'));
  assert.ok(html.includes('id="linkedPanel"'));
});
