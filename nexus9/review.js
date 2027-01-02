/* Read-only views for the archived replay and the user's new local price tests. */
const N9Review=(()=>{
  'use strict';
  const labels={flat:'No change',history:'Shown estimate',trend:'Recent trend',reversal:'Reversal',market:'Market move',blend:'Combined test'};
  const percent=x=>Number.isFinite(x)?x.toFixed(2)+'%':'—';
  const cell=(code,h)=>N9_REPORT.cells.find(r=>r.code===code&&r.h===h);
  let recent=null;
  function change(symbol,point){
    return point&&recent?.symbol===symbol&&recent.h===point.h&&recent.asof===point.asof?
      recent.text:'I need two refreshed estimates for the same stock and period to explain the change.';
  }
  function dates(r){
    const node=$('n9Age');
    if(!node||!r||r.imported||!r.symbol)return;
    const point=N8.forecastFor(r.symbol);
    if(!point)return;
    let message='';
    if(r.date>point.asof)message='Research has a newer price from '+r.date+'. Refresh market to check the estimate.';
    else if(r.date===point.asof&&Number.isFinite(r.price)&&Math.abs(r.price/point.close-1)>.001)
      message='The two sources disagree on the closing price. Check the dates and refresh before comparing.';
    else if(r.date<point.asof)message='The chart has newer prices than Research. Check the date in each section.';
    node.textContent=message;node.hidden=!message;
  }
  function historical(code,h){
    const r=cell(code,h),v=r?.dateMean;
    if(!v)return '';
    const range=r.intervals['blend-flat'];
    return `<section class="npane" id="n9History"><h2>How close were the prices?</h2>
      <p>${code} · ${h} trading days. Average error as a share of the starting price. Smaller is better.</p>
      <div class="ngrid">${['history','flat','blend'].map(k=>`<div><small>${labels[k]}</small><b class="nvalue">${percent(v[k])}</b></div>`).join('')}</div>
      <p>${v.history>=v.flat?'Keeping the price unchanged did at least as well as the estimate shown.':'The estimate shown had less error here.'} This past test cannot prove future accuracy.</p>
      <details><summary>See the test details</summary>
        <p>${r.attempted} attempts. ${r.omitted} had no forecast, ${r.review} needed review and ${r.excludedByModel} lacked usable inputs. We compared ${r.n} results across ${r.dates} dates. Each date has equal weight.</p>
        ${N9Model.names.map(k=>`<div class="nlist"><span>${labels[k]}</span><b>${percent(v[k])}</b></div>`).join('')}
        ${range?`<p>Combined error minus no-change error, in percentage points. The 95% range is ${range[0].toFixed(3)} to ${range[1].toFixed(3)}. We resampled four dates together, keeping stocks on the same date together.</p>`:''}
        <p>Historical replay through ${N9_REPORT.before} (exclusive). The last year was already seen. These comparisons are exploratory. The four new methods are in testing only.</p>
      </details></section>`;
  }
  function guide(code,h){
    const r=cell(code,h);
    if(!r?.dateMean)return '';
    return `<details class="n9guide"><summary>How accurate was this?</summary>
      <p>Across ${code==='US'?'US':'Canadian'} stocks in the ${h}-day study, the average error was ${percent(r.dateMean.history)}. Simply keeping the last price gave ${percent(r.dateMean.flat)}. Smaller is better.</p>
      <p>These are past errors across many stocks. They do not tell you how far this stock will move.</p>
      <p id="n9Change"></p><button type="button" data-jump="Tests">See price tests</button></details>`;
  }
  async function update(calendar,symbol,h,point){
    const node=$('n9Change'),audit=$('n9Audit');
    if(!node&&!audit)return;
    try{
      const rows=await N9Tracker.list();
      if(node?.isConnected&&point){
        const text=N9Tracker.change(rows,calendar,symbol,point);
        recent={symbol,h,asof:point.asof,text};node.textContent=text;
      }
      if(audit?.isConnected){
        const q=N9Tracker.report(rows,calendar,h);
        audit.innerHTML=`<h2>New price tests on this device</h2>
          <p>${q.pending} waiting · ${q.matched} checked · ${q.review} need review.</p>
          ${q.all?`<p>Across ${q.dates} non-overlapping dates, average error was ${percent(q.all.history)} for the shown estimate, ${percent(q.all.flat)} for an unchanged price and ${percent(q.all.blend)} for the combined test.</p>`:''}
          ${q.worse?'<p class="ninfo nw">The shown estimate is losing ground against the unchanged price over the last eight dates.</p>':
            q.prior?'<p>No recent deterioration flag.</p>':'<p>We need 16 non-overlapping dates to check if accuracy is slipping.</p>'}
          <p>Refresh market saves one eligible price test per stock, period and date. Refresh again after the target date to check the result. Your paper ledger stays separate.</p>
          <button type="button" id="n9Export" ${rows.length?'':'disabled'}>Export price tests</button>`;
        audit.querySelector('button').onclick=()=>{
          const a=document.createElement('a');
          a.href=URL.createObjectURL(new Blob([JSON.stringify(rows,null,2)],{type:'application/json'}));
          a.download='StockScope-NEXUS10-price-tests.json';a.click();
          setTimeout(()=>URL.revokeObjectURL(a.href),10000);
        };
      }
    }catch{
      for(const n of [node,audit])if(n?.isConnected)n.textContent='This browser could not open the local price tests.';
    }
  }
  return {historical,guide,update,change,dates};
})();
