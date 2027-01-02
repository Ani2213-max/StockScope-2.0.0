'use strict';
const fs=require('node:fs'),path=require('node:path'),zlib=require('node:zlib'),assert=require('node:assert/strict');
const hash=x=>require('node:crypto').createHash('sha256').update(x).digest('hex');
const E=require('../nexus8/engine.js'),S=require('../research/nexus7-sessions.js');
const F=require('../research/nexus7-factors.js'),M=require('./model.js');
const mean=a=>a.reduce((s,x)=>s+x,0)/a.length;
function summarize(rows){
  const dates=M.byDate(rows);
  const scores=g=>g.length?Object.fromEntries(M.names.map(k=>[k,mean(g.map(v=>v.errors[k]))])):null;
  const deltas={};
  let state=1234567;
  const rand=()=>((state=(Math.imul(1664525,state)+1013904223)>>>0)/4294967296);
  if(dates.length>=12){
    const draws=[];
    for(let j=0;j<2000;j++){
      const g=[];
      while(g.length<dates.length){
        const k=Math.floor(rand()*dates.length);
        for(let t=0;t<4&&g.length<dates.length;t++)g.push(dates[(k+t)%dates.length]);
      }
      draws.push(scores(g));
    }
    for(const model of M.names.slice(1))for(const ref of ['flat','history']){
      if(model===ref)continue;
      const v=draws.map(x=>x[model]-x[ref]).sort((a,b)=>a-b);
      deltas[model+'-'+ref]=[v[49],v[1949]];
    }
  }
  const lastYear=dates.filter(x=>x.asOf.startsWith('2026-'));
  return {n:rows.length,dates:dates.length,perRow:scores(rows),dateMean:scores(dates),
    year2026:{dates:lastYear.length,dateMean:scores(lastYear)},intervals:deltas};
}
function replay(dir){
  const read=f=>JSON.parse(zlib.gunzipSync(fs.readFileSync(path.join(dir,f+'.json.gz'))));
  const raw=read('prices');
  const data={version:M.version,before:raw.before,modelSha:hash(fs.readFileSync(path.join(__dirname,'model.js'))),
    pricesSha:hash(JSON.stringify(raw)),cells:[]};
  for(const code of ['US','CA']){
    const d=E.archive(raw.markets[code],raw.before,true).data;
    for(const h of [5,10,21]){
      const {summary,observations,omitted}=read(code+'-'+h);
      const seen=new Set(),scores=[],all=[],eligible=[];
      const reasons={};
      let anchor,cut,model;
      for(const r of observations){
        assert(!seen.has(r.date+r.symbol));seen.add(r.date+r.symbol);
        const i=d.days.indexOf(r.date);
        assert(i>=0&&r.entryDate===d.days[i+2]&&r.exitDate===d.days[i+h+1]&&h===r.h);
        if(anchor!==i){anchor=i;cut=S.windowAt(d,i);model=S.paired.build(cut,h);}
        const st=cut.stocks.find(x=>x.symbol===r.symbol),signal=model.supply.find(x=>x.symbol===r.symbol);
        const history=F.closeRange(model,signal,st.rows).levels[1];
        assert.equal(history,r.level[1]);
        const forecast=M.project(st.rows,cut.market,r.date,h,history);
        // Only now consult the held-forward price and adjustment path.
        const actual=d.stocks.find(x=>x.symbol===r.symbol).rows[i+h+1]?.close;
        const y=S.paired.outcome(d,r.symbol,i,h);
        const flat=st.rows.at(-1).close;
        const base=Number.isFinite(actual)&&actual>0?{flat:100*Math.abs(actual-flat)/flat,history:100*Math.abs(actual-history)/flat}:null;
        if(base)all.push(base);
        assert.equal(y.status==='settled',r.y!==null);
        if(r.y===null){
          const reason=y.reason.startsWith('Adjustment factor changed')?'Adjustment changed':y.reason;
          reasons[reason]=(reasons[reason]||0)+1;continue;
        }
        assert.equal(actual,r.exitClose);eligible.push(base);
        if(!forecast)continue;
        const errors=M.losses(forecast.predictions,actual);
        assert(errors);
        scores.push({asOf:r.date,end:r.exitDate,errors});
      }
      assert.equal(summary.settled,eligible.length);
      assert.equal(summary.attempted,observations.length+omitted.length);
      const basic=g=>({n:g.length,history:mean(g.map(x=>x.history)),flat:mean(g.map(x=>x.flat))});
      const cell={code,h,attempted:summary.attempted,omitted:omitted.length,review:summary.review,reasons,
        allQuotes:basic(all),settled:basic(eligible),excludedByModel:eligible.length-scores.length,...summarize(scores)};
      data.cells.push(cell);
    }
  }
  return data;
}
if(require.main===module)console.log(JSON.stringify(replay(path.resolve(process.argv[2])),null,2));
module.exports={replay,summarize};
