/* Shared answers for Research and ULTRON. Never blend these into the trading score. */
const N9Research=(()=>{
  'use strict';
  function latest(rows,key,days,now){
    const group=rows.find(g=>g.key===key);
    return (group?.evidence||[]).map(e=>{
      const stamp=Date.parse(e.date);
      const href=safeHref(e.url||e.link);
      if(!href||!e.title||!Number.isFinite(stamp)||stamp>now||now-stamp>=days*86400000||e.context)return null;
      return {href,purchase:e.purchase===true,unconfirmed:e.unconfirmed===true,source:e.source,time:stamp,date:new Date(stamp).toISOString().slice(0,10),title:String(e.title).slice(0,155),meta:String(e.meta||'').slice(0,220)};
    }).filter(Boolean).sort((a,b)=>b.time-a.time);
  }
  function facts(r,now=Date.now()){
    const {symbol,price,ind={},plan={}}=r;
    const format=n=>money(n,curOf(symbol));
    const data=(r.barsData||[]).slice(-61),bench=(r.benchBars||[]).slice(-61);
    const s=data.at(-1)?.date===r.date&&data.at(-1)?.close===price?N9Model.stats(data,'close'):null;
    const b=s&&data.every((v,i)=>v.date===bench[i]?.date)?N9Model.stats(bench,'close'):null;
    const name=fwBenchmark(r);
    const stock=s?s.state:'Too little reliable data';
    const market=b&&name?name+' · '+b.state.toLowerCase():'No matching market history';
    const trend=stock+'. '+market+'.';
    const example=Number.isFinite(ind.s50)&&ind.s50>0&&price>0;
    const entry=example?'The close is '+(price>=ind.s50?'at or above':'below')+' the 50-day average of '+format(ind.s50)+'.':'The 50-day average is missing.';
    const exit=Number.isFinite(plan.stop)&&plan.stop>0&&plan.stop<price?
      'A fall of '+(100*(price-plan.stop)/price).toFixed(1)+'% would reach the example stop of '+format(plan.stop)+'. A real loss could be larger.':'No reliable downside level is available.';
    const rows=r.linked?.components||[];
    const event=latest(rows,'events',90,now);
    const news=latest(rows,'news',14,now)[0];
    const filing=event[0];
    const results=event.find(x=>/^(10-Q|10-K)\b/.test(x.title)||/^8-K\b/.test(x.title)&&/\b2\.02\b/.test(x.meta));
    const transactions=latest(rows,'insider',30,now).filter(x=>
      /^https:\/\/(?:www\.)?sec\.gov\/Archives\/edgar\/data\//i.test(x.href));
    const insider=transactions.find(x=>/^Form 4\b/.test(x.title)&&x.purchase);
    const unchecked=transactions.find(x=>x.unconfirmed);
    const earnings=(results?'Latest results filing found on '+results.date+'. ':'')+'The next earnings date is unconfirmed.';
    return {stock,market,trend,entry,exit,news,filing,insider,unchecked,results,earnings};
  }
  function render(r){
    const f=facts(r);
    const link=(e,label)=>e?`<a href="${esc(e.href)}" target="_blank" rel="noopener noreferrer">${esc(label)} · ${esc(e.date)}<span>${esc(e.title)}</span></a>`:'';
    return `<section id="n9Context" aria-label="What to watch">
      <h3>What to watch</h3><div class="n9pair"><b>${esc(r.symbol)} · ${esc(f.stock.toLowerCase())}</b><span>${esc(f.market)}</span></div>
      <p>Based on daily closing prices. ${esc(f.entry)}</p>
      <p><b>Practice risk</b> · ${esc(f.exit)}</p>
      ${r.imported?'<p>Company checks are off for imported prices.</p>':!r.linked?'<p>Checking recent company reports…</p>':
        `<div class="n9sources">${link(f.news,'Recent news')}${link(f.filing,'Company filing')}
        ${link(f.insider,f.insider?.source==='SEC Form 4'?'Reported insider purchase':'Purchase reported by Finviz')}${!f.insider?link(f.unchecked,'Insider filing · trade unconfirmed'):''}${f.results!==f.filing?link(f.results,'Financial results'):''}</div>
        <p>${esc(f.earnings)} ${f.insider?'A filing alone does not explain a price move.':isCanadian(r.symbol)?'For insider trades, check SEDI under News.':f.unchecked?'The filing was found, but no purchase or sale could be confirmed.':'No verified insider purchase found in the past 30 days.'}</p>`}
      <small>These checks cannot tell you when to buy or sell.</small></section>`;
  }
  return {facts,render};
})();
