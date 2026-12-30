/* BEGIN NEXUS7 MODEL · same source in the browser and historical replay */
const N7 = (() => {
  "use strict";
  const version = "nexus7-v1", horizons = [5,10,21], cost = 0.003;
  const stages = ["strength","pool","sector","regime","decay"];
  const validDay = d => typeof d === "string" && /^\d{4}-\d{2}-\d{2}$/.test(d) &&
    Number.isFinite(Date.parse(d)) && new Date(d).toISOString().slice(0,10) === d;
  const price = n => Number.isFinite(n) && n > 0;
  const valid = b => b && price(b.open) && price(b.close) && b.openObserved !== false;
  const kernel = d => 1/(1+d*d);

  function index(bars, before) {
    const m = new Map();
    for (const b of bars || []) {
      if (!validDay(b?.date) || b.date >= before) continue;
      // Preserve an invalid benchmark date as a hole, never compress a disputed session.
      m.set(b.date, m.has(b.date) || !valid(b) ? null : b);
    }
    return m;
  }
  function panel(listings, bench, before) {
    if (!validDay(before)) throw Error("An exclusive date boundary is required");
    const ref = index(bench,before), days = [...ref.keys()].sort().slice(-520);
    const market = days.map(d=>ref.get(d)), stocks = [], used = new Set();
    for (const item of listings) {
      if (!item.symbol || used.has(item.symbol)) throw Error("Missing or duplicate listing");
      used.add(item.symbol);
      const data = index(item.bars,before);
      stocks.push({symbol:item.symbol,sector:item.sector||null,rows:days.map(d=>data.get(d))});
    }
    return {market,days,stocks};
  }

  // Only the outcome evaluator sees the post-signal prices. Later revisions are quarantined
  // separately in the prospective book so a published estimate never gets silently recomputed.
  function outcome(stock, market, i, h, issuedDay) {
    if (!horizons.includes(h) || i<0) return {status:"review",reason:"Unmatched origin"};
    const a=i+2, z=a+h-1;
    if (z>=market.length) return {status:"pending"};
    for (let k=i;k<=z;k++) {
      for (const series of [stock,market]) {
        if (!valid(series[k]) || series[k].date!==market[k]?.date)
          return {status:"review",reason:"Missing or invalid session"};
        if (k>i && Math.abs(series[k].open/series[k-1].close-1)>=.30)
          return {status:"review",reason:"Large overnight gap"};
      }
    }
    if (issuedDay && market[a].date<=issuedDay) return {status:"review",reason:"Entry predates recording"};
    const net=stock[z].close/stock[a].open-1-cost, benchmarkReturn=market[z].close/market[a].open-1;
    return {status:"settled",entryDate:market[a].date,exitDate:market[z].date,net,
      benchmarkReturn,excess:net-benchmarkReturn,win:net>benchmarkReturn};
  }
  function features(data,i) {
    const {market,stocks}=data, out=[];
    if (i<63) return out;
    for (let k=i-63;k<=i;k++) if (!valid(market[k])) return out;
    let sum=0,squares=0;
    for (let k=i-20;k<=i;k++) {
      const change=market[k].close/market[k-1].close-1;
      sum+=change; squares+=change*change;
    }
    const vol=Math.sqrt(Math.max(0,(squares-sum*sum/21)*252/20));
    const down=market[i].close<market[i-21].close, high=vol>=.22;
    const bench=market[i].close/market[i-63].close;
    for (const {symbol,sector,rows} of stocks) {
      let ok=true;
      for (let k=i-63;k<=i;k++) if (!valid(rows[k])) {ok=false;break;}
      if (!ok) continue;
      out.push({symbol,sector,rs:rows[i].close/rows[i-63].close-bench,high,down,vol,i,
        date:market[i].date,reference:rows[i].close,marketReference:market[i].close});
    }
    for (const f of out) {
      const a=out.filter(x=>x.sector && x.sector===f.sector && x!==f).map(x=>x.rs).sort((a,b)=>a-b);
      f.peers=a.length;
      f.residual=a.length<2?null:f.rs-(a[(a.length-1)>>1]+a[a.length>>1])/2;
    }
    return out;
  }
  function build(data,h) {
    if (!horizons.includes(h)) throw Error("Invalid horizon");
    const end=data.days.length-1, current=features(data,end);
    const symbols=new Map(data.stocks.map(x=>[x.symbol,x.rows])), history=[], own=new Map();
    let reviewed=0;
    for (let i=end-h-1;i>=63;i-=h+2) {
      const frame=features(data,i), settled=[];
      for (const f of frame) {
        const y=outcome(symbols.get(f.symbol),data.market,i,h);
        if (y.status!=="settled") {reviewed++; continue;}
        const row={...f,net:y.net,excess:y.excess,age:end-i,id:history.length,win:+y.win};
        history.push(row); settled.push(row);
        if (!own.has(f.symbol)) own.set(f.symbol,[]);
        own.get(f.symbol).push(row);
      }
      const counts=new Map();
      for (const r of settled) counts.set(r.sector,(counts.get(r.sector)||0)+1);
      for (const r of settled) {r.count=settled.length;r.sectorCount=counts.get(r.sector);}
    }
    const supply=current.filter(f=>(own.get(f.symbol)?.length||0)>=(h===21?12:20));
    const pooled=supply.length>=8 && new Set(supply.map(x=>x.sector).filter(Boolean)).size>=2;
    return {h,current,supply,pooled,history,own,reviewed,byNet:history.slice().sort((a,b)=>a.net-b.net),
      byExcess:history.slice().sort((a,b)=>a.excess-b.excess)};
  }

  // Weighted empirical CDF, q10/50/90, mean and the E|X-X'|/2 term of CRPS.
  function distribution(sorted,weights,key,retain) {
    let mass=0,moment=0,half=0,above=0;
    const q=[],values=retain?[]:null;
    for (const row of sorted) {
      const w=weights[row.id];
      if (!(w>0)) continue;
      const v=row[key];
      half+=w*(mass*v-moment); moment+=w*v; mass+=w;
      if (v>0) above+=w;
      if (retain) values.push([v,w]);
      while (q.length<3 && mass>=[.1,.5,.9][q.length]) q.push(v);
    }
    if (Math.abs(mass-1)>1e-7) throw Error("Invalid probability mass");
    return {q,mean:moment,p:Math.min(1,above),...(retain?{values,half}:{})};
  }
  function crps(d,y) {
    if (!Number.isFinite(y) || !d.values?.length) throw Error("Distribution and finite outcome required");
    return d.values.reduce((s,[x,w])=>s+w*Math.abs(x-y),0)-d.half;
  }

  function estimate(model,target,retain=false) {
    const {history,own,pooled,supply,h}=model, sample=own.get(target.symbol);
    if (!sample || !supply.includes(target)) return null;
    const n=sample.length, base=sample.reduce((s,x)=>s+x.win,0)/n;
    const weights=new Float64Array(history.length);
    let ownWeight=0,ownHits=0;
    for (const r of sample) {
      const w=kernel((r.rs-target.rs)/.15);
      weights[r.id]=w;ownWeight+=w;ownHits+=w*r.win;
    }
    const probs={strength:(ownHits+20*base)/(20+ownWeight)};
    const split=pooled && target.peers>=2 && supply.filter(x=>x.sector!==target.sector).length>=2;
    if (!pooled) {
      for (const r of sample) weights[r.id]=(weights[r.id]+20/n)/(20+ownWeight);
    } else {
      // Disjoint groups: other sectors, the target's peers and the stock itself.
      // Each date contributes at most one effective observation per layer.
      const layer=new Uint8Array(history.length), totals=new Float64Array(12), hits=new Float64Array(12);
      const seenOwn=new Set(sample.map(x=>x.i));
      const sectorCounts=new Map();
      if (split) for (const r of history) if (r.sector===target.sector) sectorCounts.set(r.i,r.sectorCount);
      for (const r of history) {
        const g=r.symbol===target.symbol?2:split && r.sector===target.sector?1:0;
        const count=g===2?1:g===1?r.sectorCount-Number(seenOwn.has(r.i)):
          r.count-(split?(sectorCounts.get(r.i)||0):Number(seenOwn.has(r.i)));
        layer[r.id]=g;
        let w=kernel((r.rs-target.rs)/.15)/count;
        for (let step=0;step<4;step++) {
          if (step===1 && target.residual!==null && r.residual!==null)
            w*=kernel((r.residual-target.residual)/.12);
          if (step===2) w*=(target.high===r.high?1:.5)*(target.down===r.down?1:.5);
          if (step===3) w*=Math.pow(.5,r.age/252);
          totals[step*3+g]+=w; hits[step*3+g]+=w*r.win;
        }
        weights[r.id]=w;
      }
      for (let k=0;k<4;k++) {
        const a=k*3;
        if (!(totals[a]>0)) return null;
        // Posterior predictive update of a market CDF by group, then by company.
        const stock=1/(totals[a+2]+20), group=20*stock/(totals[a+1]+12), other=12*group/totals[a];
        probs[stages[k+1]]=other*hits[a]+group*hits[a+1]+stock*hits[a+2];
        if (k===3) {
          const scale=[other,group,stock];
          for (let j=0;j<weights.length;j++) weights[j]*=scale[layer[j]];
        }
      }
    }
    const net=distribution(model.byNet,weights,"net",false);
    const excess=distribution(model.byExcess,weights,"excess",retain);
    const predictions=Object.values(probs);
    const out={symbol:target.symbol,h,asOf:target.date,n,universe:supply.length,
      mode:pooled?"pooled":"single",groupLayer:split,reference:target.reference,
      marketReference:target.marketReference,sector:target.sector,rs:target.rs,residual:target.residual,
      peers:target.peers,down:target.down,high:target.high,vol:target.vol,base,net,excess,probs,
      disagreement:pooled?Math.max(...predictions)-Math.min(...predictions):null};
    if (retain) {
      const simple=new Float64Array(history.length);
      for (const r of sample) simple[r.id]=1/n;
      out.naive=distribution(model.byExcess,simple,"excess",true);
    }
    return out;
  }
  function forecast(data,h,symbol) {
    const model=build(data,h);
    return model.supply.filter(t=>!symbol||t.symbol===symbol).map(t=>estimate(model,t)).filter(Boolean);
  }
  function issue(f,benchmark,day,issuedAt) {
    if (!f || !validDay(day) || !Number.isFinite(issuedAt) || !validDay(f.asOf) || f.asOf>=day ||
        issuedAt-Date.parse(f.asOf)>8*86400000 || !horizons.includes(f.h) || f.symbol===benchmark) return null;
    return {id:[version,benchmark,f.symbol,f.h,f.asOf].join(":"),version,benchmark,issuedDay:day,issuedAt,
      status:"pending",symbol:f.symbol,h:f.h,asOf:f.asOf,reference:f.reference,marketReference:f.marketReference,
      mode:f.mode,n:f.n,universe:f.universe,base:f.base,p:f.excess.p,pGain:f.net.p,expected:f.excess.mean,
      netRange:f.net.q,probs:f.probs,rs:f.rs,residual:f.residual,vol:f.vol,down:f.down,high:f.high,cost};
  }
  function settle(p,data,benchmark) {
    if (p.status!=="pending" || p.version!==version || p.benchmark!==benchmark) return p;
    const stock=data.stocks.find(s=>s.symbol===p.symbol)?.rows;
    if (!stock) return p;
    const i=data.days.indexOf(p.asOf);
    const flag=reason=>({...p,status:"review",reason});
    if (i<0) return data.days[0]>p.asOf?flag("Origin outside history"):p;
    if (!(p.issuedDay>p.asOf) || p.cost!==cost || !horizons.includes(p.h)) return flag("Invalid observation");
    if (!valid(stock[i]) || !valid(data.market[i]) || !price(p.reference) || !price(p.marketReference) ||
        Math.abs(stock[i].close/p.reference-1)>.001 || Math.abs(data.market[i].close/p.marketReference-1)>.001)
      return flag("Reference price changed");
    const y=outcome(stock,data.market,i,p.h,p.issuedDay);
    if (y.status==="pending") return p;
    if (y.status==="settled") for (const series of [stock,data.market]) {
      let factor=null;
      for (let j=i;j<=i+p.h+1;j++) {
        const b=series[j];
        if (!price(b.adjClose)) continue;
        const next=b.adjClose/b.close;
        if (factor!==null && Math.abs(next/factor-1)>.001) return flag("Adjustment factor changed");
        factor=next;
      }
    }
    return {...p,...y};
  }
  return Object.freeze({version,horizons:Object.freeze(horizons),cost,stages:Object.freeze(stages),panel,
    features,outcome,build,estimate,forecast,issue,settle,crps});
})();
if (typeof module!=="undefined" && module.exports && typeof document==="undefined") module.exports=N7;
/* END NEXUS7 MODEL */
