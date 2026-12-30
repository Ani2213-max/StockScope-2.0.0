/* Load after frozen N7. Isolated research module. No UI or ledger writes. */
const N7Sessions = ((core) => {
  "use strict";
  const version = "nexus7-sessions-v2",pairedVersion="nexus7-paired-v1";
  const calendars = new WeakSet(), panels = new WeakSet(), forecasts = new WeakMap();
  const day = d => typeof d === "string" && /^\d{4}-\d\d-\d\d$/.test(d) &&
    Number.isFinite(Date.parse(d)) && new Date(d).toISOString().slice(0,10) === d;
  const next = d => new Date(Date.parse(d)+86400000).toISOString().slice(0,10);
  const good = v => Number.isFinite(v) && v > 0;
  const token = s => typeof s === "string" && /^[\w.-]{1,90}$/.test(s);
  const review = reason => ({status:"review",reason});
  const must = (v,reason) => { if (!v) throw new Error(reason); };
  const freeze = Object.freeze;

  // One authoritative entry per civil date. Missing metadata never means closed.
  function calendar({id,revision,venues,zone,currency,benchmark,from,through,entries}) {
    must([id,revision,currency,benchmark].every(token) && typeof zone==="string" &&
      Array.isArray(venues) && venues.length && venues.every(token), "Missing calendar identity");
    new Intl.DateTimeFormat("en-CA",{timeZone:zone});
    must(day(from)&&day(through)&&from<=through&&Array.isArray(entries), "Invalid calendar coverage");
    let expected=from;
    const sessions=[], status=Object.create(null);
    for (const s of entries) {
      must(s?.date===expected && ["open","early","closed"].includes(s.status),"Calendar gap or duplicate at "+expected);
      status[expected]=s.status;
      if(s.status!=="closed") sessions.push(expected);
      expected=next(expected);
    }
    must(expected===next(through),"Calendar coverage incomplete");
    const cal=freeze({id,revision,venues:freeze([...venues]),zone,currency,benchmark,
      from,through,status:freeze(status),sessions:freeze(sessions)});
    calendars.add(cal);
    return cal;
  }
  function checkFeed(f,cal) {
    must(f && token(f.symbol) && cal.venues.includes(f.venue) && f.calendarId===cal.id &&
      f.currency===cal.currency && Array.isArray(f.bars),"Listing or feed mismatch");
    must(!f.imported && !f.stale && !f.offline && !f.demo && !f.error,"Ineligible source");
  }
  function align(feed,cal,days,before) {
    const rows=[], issues=[], offSession=[], indexed=new Map();
    let malformed=0;
    for(const b of feed.bars) {
      if(!day(b?.date)) {malformed++; continue;}
      const d=b.date;
      if(d>=before || !days.length || d<days[0]) continue;
      if(cal.status[d]==="closed") {offSession.push(d);continue;}
      const old=indexed.get(d);
      if(old) {
        const conflict=["open","close","openObserved","adjClose","high","low","volume"].some(k=>!Object.is(old.bar[k],b[k]));
        old.reason=conflict||old.reason==="disputed"||b.disputed===true?"disputed":"duplicate";
        continue;
      }
      const bad=!good(b.open)||!good(b.close)||b.openObserved===false ||
        (b.high!==undefined && (!good(b.high)||b.high<Math.max(b.open,b.close))) ||
        (b.low!==undefined && (!good(b.low)||b.low>Math.min(b.open,b.close))) ||
        (b.volume!==undefined && (!Number.isFinite(b.volume)||b.volume<0));
      indexed.set(d,{bar:b,reason:b.disputed===true?"disputed":bad?"invalid":null});
    }
    for(const d of days) {
      const item=indexed.get(d), reason=item?item.reason:"absent";
      issues.push(reason);
      rows.push(reason?null:freeze({...item.bar}));
    }
    return freeze({symbol:feed.symbol,sector:feed.sector||null,venue:feed.venue,
      rows:freeze(rows),issues:freeze(issues),offSession:freeze(offSession),malformed});
  }
  function mark(data) {panels.add(data);return freeze(data);}
  function prepare(listings,benchmark,before,cal,full) {
    must(calendars.has(cal),"Verified calendar required");
    must(day(before)&&before>cal.from&&before<=next(cal.through),"Outside calendar coverage");
    checkFeed(benchmark,cal);
    must(benchmark.symbol===cal.benchmark,"Wrong benchmark");
    const all=cal.sessions.filter(d=>d<before),days=freeze(full?all:all.slice(-520));
    const ref=align(benchmark,cal,days,before),stocks=[],rejected=[];
    const counts=new Map();
    for(const f of listings) counts.set(f?.symbol,(counts.get(f?.symbol)||0)+1);
    for(const f of listings) {
      try {
        checkFeed(f,cal);
        must(f.symbol!==benchmark.symbol && counts.get(f.symbol)===1,"Benchmark or duplicate listing");
        stocks.push(align(f,cal,days,before));
      } catch(e) { rejected.push(freeze({symbol:f?.symbol,reason:e.message})); }
    }
    return mark({cal,before,days,market:ref.rows,ref,stocks:freeze(stocks),rejected:freeze(rejected),full});
  }
  const panel=(listings,benchmark,before,cal)=>prepare(listings,benchmark,before,cal,false);
  const timeline=(listings,benchmark,before,cal)=>prepare(listings,benchmark,before,cal,true);
  // Historical forecasts pass only the prefix to the estimator, including no future diagnostics.
  function windowAt(d,i,lower=0) {
    must(panels.has(d)&&Number.isInteger(i)&&i>=0&&i<d.days.length&&Number.isInteger(lower)&&lower>=0&&lower<=i,
      "Invalid forecast origin");
    const start=Math.max(lower,i-519),cut=a=>freeze(a.slice(start,i+1));
    const trim=s=>freeze({symbol:s.symbol,sector:s.sector,venue:s.venue,rows:cut(s.rows),issues:cut(s.issues)});
    const ref=trim(d.ref);
    return mark({cal:d.cal,before:next(d.days[i]),days:cut(d.days),ref,market:ref.rows,
      stocks:freeze(d.stocks.map(trim)),rejected:d.rejected,full:false});
  }
  function build(d,h) {
    must(panels.has(d)&&!d.full&&d.days.length<=520,"Use a scheduled window");
    return core.build(d,h);
  }
  // A separate opt-in protocol requires complete adjustment factors on both feeds.
  // No partial factor path is considered evidence that prices are comparable.
  function factorProblem(d,stock,i,h) {
    for(const s of [stock,d.ref]) {
      let prev=null;
      for(let j=i;j<=i+h+1;j++) {
        const b=s.rows[j];
        if(!good(b?.adjClose)||!good(b.close)||!good(b.adjClose/b.close))
          return "Missing adjustment factor "+s.symbol+" "+d.days[j];
        const factor=b.adjClose/b.close;
        if(prev!==null&&Math.abs(factor/prev-1)>.001)
          return "Adjustment factor changed "+s.symbol+" "+d.days[j];
        prev=factor;
      }
    }
    return null;
  }
  function pairedOutcome(d,symbol,i,h,issuedDay) {
    const y=outcome(d,symbol,i,h,issuedDay);
    if(y.status!=="settled")return y;
    const problem=factorProblem(d,d.stocks.find(s=>s.symbol===symbol),i,h);
    return problem?review(problem):y;
  }
  function pairedBuild(d,h) {
    const m=build(d,h),history=[],own=new Map(),blocks=new Map();
    const sources=new Map(d.stocks.map(s=>[s.symbol,s]));
    const current=m.current.filter(f=>good(d.market[f.i]?.adjClose)&&good(sources.get(f.symbol).rows[f.i]?.adjClose));
    let reviewed=m.reviewed;
    for(const r of m.history) {
      if(factorProblem(d,sources.get(r.symbol),r.i,h)){reviewed++;continue;}
      const row={...r,id:history.length};
      history.push(row);
      if(!own.has(r.symbol))own.set(r.symbol,[]);
      own.get(r.symbol).push(row);
      if(!blocks.has(r.i))blocks.set(r.i,{count:0,sectors:new Map()});
      const b=blocks.get(r.i);b.count++;
      b.sectors.set(r.sector,1+(b.sectors.get(r.sector)||0));
    }
    for(const r of history) {
      const b=blocks.get(r.i);
      r.count=b.count;r.sectorCount=b.sectors.get(r.sector);
    }
    const supply=current.filter(t=>(own.get(t.symbol)?.length||0)>=(h===21?12:20));
    const pooled=supply.length>=8&&new Set(supply.map(t=>t.sector).filter(Boolean)).size>=2;
    return {h,current,supply,pooled,reviewed,history,own,byNet:history.slice().sort((a,b)=>a.net-b.net),
      byExcess:history.slice().sort((a,b)=>a.excess-b.excess)};
  }
  function estimateAll(d,h,symbol,strict) {
    const m=strict?pairedBuild(d,h):build(d,h);
    return m.supply.filter(t=>!symbol||symbol===t.symbol).map(t=>core.estimate(m,t)).filter(Boolean).map(f=>{
      const out=freeze({...f,net:freeze({...f.net,q:freeze([...f.net.q])}),
        excess:freeze({...f.excess,q:freeze([...f.excess.q])}),probs:freeze({...f.probs})});
      forecasts.set(out,{d,strict});
      return out;
    });
  }
  const forecast=(d,h,symbol)=>estimateAll(d,h,symbol,false);
  function outcome(d,symbol,i,h,issuedDay) {
    if(!panels.has(d)||!Number.isInteger(i)||i<0||i>=d.days.length||!core.horizons.includes(h))
      return review("Unmatched origin or calendar");
    const stock=d.stocks.find(s=>s.symbol===symbol);
    if(!stock)return review("Listing unavailable");
    const z=i+h+1;
    if(z>=d.days.length)return {status:"pending"};
    for(let j=i;j<=z;j++){
      const errors=[stock,d.ref].filter(s=>s.issues[j]).map(s=>s.symbol+" "+s.issues[j]);
      if(errors.length)return review(d.days[j]+" "+errors.join(", "));
    }
    if(issuedDay!==undefined&&(!day(issuedDay)||issuedDay<=d.days[i]))return review("Invalid issuance");
    return core.outcome(stock.rows,d.market,i,h,issuedDay);
  }
  function localDay(ms,zone) {
    const parts=new Intl.DateTimeFormat("en-CA",{timeZone:zone,year:"numeric",month:"2-digit",day:"2-digit"})
      .formatToParts(ms);
    return ["year","month","day"].map(k=>parts.find(p=>p.type===k).value).join("-");
  }
  function issueAs(f,issuedAt,strict) {
    const info=forecasts.get(f);
    if(!info||info.strict!==strict)return null;
    const d=info.d,v=strict?pairedVersion:version;
    if(!d||!Number.isFinite(issuedAt)||Math.abs(issuedAt)>8.64e15)return null;
    const c=d.cal,issuedDay=localDay(issuedAt,c.zone),i=c.sessions.indexOf(f.asOf);
    const expected=c.sessions.slice(i,i+f.h+2);
    if(issuedDay!==d.before||i<0||expected.length!==f.h+2||expected[2]<=issuedDay)return null;
    const p=core.issue(f,c.benchmark,issuedDay,issuedAt);
    if(!p)return null;
    return freeze({...p,version:v,id:[v,c.id,c.benchmark,f.symbol,f.h,f.asOf].join(":"),
      calendarId:c.id,revision:c.revision,currency:c.currency,zone:c.zone,
      venue:d.stocks.find(s=>s.symbol===f.symbol).venue,benchmarkVenue:d.ref.venue,
      expected:freeze(expected),expectedStatus:freeze(expected.map(s=>c.status[s]))});
  }
  function settleAs(p,d,strict) {
    if(!p||p.status!=="pending"||p.version!==(strict?pairedVersion:version)||!panels.has(d)||d.full)return p;
    const c=d.cal,stock=d.stocks.find(s=>s.symbol===p.symbol);
    if(!stock||p.benchmark!==c.benchmark||p.calendarId!==c.id)return p;
    const flag=reason=>freeze({...p,status:"review",reason});
    if(p.currency!==c.currency||p.zone!==c.zone||p.venue!==stock.venue||p.benchmarkVenue!==d.ref.venue||
      p.revision!==c.revision)return flag("Calendar or listing revision");
    if(!core.horizons.includes(p.h)||p.cost!==core.cost||!Array.isArray(p.expected)||!Array.isArray(p.expectedStatus)||
      p.expected.length!==p.h+2||p.expectedStatus.length!==p.expected.length||!day(p.asOf)||!day(p.issuedDay)||
      !Number.isFinite(p.issuedAt)||Math.abs(p.issuedAt)>8.64e15||localDay(p.issuedAt,c.zone)!==p.issuedDay||
      p.issuedDay<=p.asOf||p.issuedDay>=p.expected[2]||p.issuedAt-Date.parse(p.asOf)>8*86400000)
      return flag("Invalid observation");
    const origin=c.sessions.indexOf(p.asOf);
    if(origin<0||p.expected.some((v,k)=>v!==c.sessions[origin+k]||p.expectedStatus[k]!==c.status[v]))
      return flag("Calendar path changed");
    if(d.before<=p.expected.at(-1))return p;
    const i=d.days.indexOf(p.asOf);
    if(i<0)return flag("Origin outside history");
    const y=(strict?pairedOutcome:outcome)(d,p.symbol,i,p.h,p.issuedDay);
    if(y.status==="review")return flag(y.reason);
    if(y.status!=="settled"||y.entryDate!==p.expected[2]||y.exitDate!==p.expected.at(-1))
      return flag("Unexpected settlement date");
    // Delegate only pure frozen price and adjustment checks, never the ledger.
    const checked=core.settle({...p,version:core.version},d,c.benchmark);
    return checked.status==="settled"?freeze({...p,...y}):flag(checked.reason||"Incomplete checks");
  }
  const issue=(f,at)=>issueAs(f,at,false),settle=(p,d)=>settleAs(p,d,false);
  const paired=freeze({version:pairedVersion,build:pairedBuild,outcome:pairedOutcome,
    forecast:(d,h,symbol)=>estimateAll(d,h,symbol,true),
    issue:(f,at)=>issueAs(f,at,true),settle:(p,d)=>settleAs(p,d,true)});
  return freeze({version,calendar,panel,timeline,windowAt,build,forecast,outcome,issue,settle,paired});
})(typeof module!=="undefined"&&module.exports?require("./nexus7.js"):N7);
if(typeof module!=="undefined"&&module.exports)module.exports=N7Sessions;
