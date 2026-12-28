// Run offline with node --test tests/*.cjs. Use the published app and synthetic fixtures.
const {test}=require("node:test");
const assert=require("node:assert/strict");
const {readFileSync}=require("node:fs");
const {join}=require("node:path");
const vm=require("node:vm");
const code=readFileSync(join(__dirname,"../docs/index.html"),"utf8")
  .split("<script>")[1].split("/* --- Init --- */")[0];
const now=Date.parse("2026-12-22T17:00Z"),minute=60000;
const flush=()=>new Promise(resolve=>setImmediate(resolve));

function fixture(n=260,slope=.115){
  return Array.from({length:n},(_,i)=>{
    const close=50+i*slope+1.5*Math.sin(i*.44);
    return {date:new Date(now-(n-i)*86400000).toISOString().slice(0,10),
      close,low:close-1.12,high:close+1.03,open:close-.06,volume:i===n-1?22000:10000};
  });
}
function linked(coverage=100,composite=91,fetchedAt=now){
  const components=["news","fundamentals","social","insider","events"].map((key,i)=>({
    key,label:key,score:i*20<coverage?composite:null,status:"Test source",evidence:[]}));
  return {coverage,composite,fetchedAt:new Date(fetchedAt),components,bull:[],bear:[],sellRules:[]};
}
function app(){
  const nodes={},network=[],timers=new Map(),storage=new Map();
  let ts=now,serial=0;
  const schedule=(fn,ms)=>{timers.set(++serial,{fn,due:ts+ms});return serial;};
  const ctx={
    document:{hidden:false,getElementById:id=>nodes[id]??={innerHTML:"",firstElementChild:{style:{}},
      setAttribute(){},addEventListener(){},querySelectorAll(){return [];}}},
    navigator:{onLine:true},localStorage:{getItem:k=>storage.get(k),setItem:(k,v)=>storage.set(k,v)},
    URL,AbortController,Date:class extends Date{static now(){return ts;}},
    setTimeout:schedule,clearTimeout:id=>timers.delete(id),
    requestAnimationFrame:fn=>schedule(fn,1),cancelAnimationFrame:id=>timers.delete(id),
    research:(sym,signal,force)=>new Promise((resolve,reject)=>network.push({sym,signal,force,resolve,reject})),
    history:fixture()
  };
  vm.runInNewContext(code+`
    fetchLinked=research;
    fetchBars=async sym=>({bars:history,source:"Fixture",currency:curOf(sym)});
    view="discover";
    globalThis.api={S,OM,GEN,PRESETS,scanCache,$,discoverSignal,analyseDaily,signalCard,discoverSources,genCandidateFor,
      omKnownResults,scanDiscover,closeDiscover,requestDiscoverCheck,checkDiscoverAge,paintPicks,paintDiscoverDetails,
      scan:()=>discoverResults,filter:k=>{discoverGroup=k;paintPicks();}};
  }`,ctx);
  const a=ctx.api;
  function advance(ms){
    ts+=ms;
    for(const [key,t] of [...timers])if(t.due<=ts&&timers.delete(key))t.fn();
  }
  function result(sym="ABC",bars=fixture()){
    return {...a.analyseDaily(sym,bars,bars,null),source:"Fixture",range:"2y",benchBars:bars,cachedAt:ts,linked:null,stale:false};
  }
  return {...a,result,advance,network,document:ctx.document,navigator:ctx.navigator};
}

test("GENESIS and Command Centre use a single blend, preserve raw data and share a dated paper plan",()=>{
  const a=app(),r=a.result(),L=linked(),before=JSON.stringify(r);
  const m=a.discoverSignal(r,L,"done");
  assert.equal(m.kind,"watch");
  assert.equal(m.authority.execution,"BLOCKED");
  assert.equal(m.report.agents.agents.length,12);
  assert.equal(m.report.score,Math.round((78*r.techScore+22*L.composite)/100));
  assert.equal(m.report.entry.zoneHigh,m.r.price);
  assert.equal(m.report.invalidation,m.r.plan.stop);
  assert.ok(m.report.targets.t1>m.r.price);
  assert.equal(a.discoverSignal(m.r,L,"done").r.score,m.report.score);
  assert.equal(JSON.stringify(r),before);
  assert.equal(a.S.inbox.length,0);
  assert.match(a.signalCard(m),/Research watch/);
  assert.match(a.signalCard(m),/USD/);
  assert.match(a.signalCard(a.discoverSignal(a.result("ABC.TO"),L,"done")),/CAD/);
});

test("a bullish daily setup cannot bypass missing research, minimum coverage or evidence thresholds",()=>{
  const a=app(),r=a.result();
  assert.equal(r.code,"BUY_NOW");
  for(const [phase,evidence,kind] of [
    ["waiting",null,"pending"],["checking",null,"pending"],["failed",null,"blocked"],
    ["done",linked(0,null),"blocked"],["done",linked(49),"watch"],["done",linked(50),"watch"],
    ["done",linked(69),"watch"],["done",linked(70,59),"watch"],["done",linked(95,null),"blocked"],
    ["done",linked(101),"blocked"],["done",linked(100,123),"blocked"],
    ["done",linked(100,91,now-10*minute),"blocked"],["done",linked(100,91,now+1),"blocked"]
  ]){
    const m=a.discoverSignal(r,evidence,phase);
    assert.equal(m.kind,kind);
    assert.doesNotMatch(a.signalCard(m),/BUY NOW|Paper entry|Paper add/i);
  }
  const m=a.discoverSignal(r,linked(70,60),"done");
  assert.equal(m.authority.execution,"BLOCKED");
});

test("SENTINEL, age, demo, bad history and offline checks fail closed",()=>{
  const a=app(),r=a.result();
  for(const raw of [{...r,stale:true},{...r,historyAt:now-25*minute},{...r,imported:true},{...r,error:"Unavailable"},
    {...r,drawdownPct:15},{...r,proposedPositionPct:26},a.result("ABC",fixture(59)),
    {...r,barsData:[{date:"2020-01-01"}]},{...r,price:0},{...r,plan:null}]){
    const m=a.discoverSignal(raw,linked(),"done");
    assert.equal(m.kind,"blocked");
    assert.equal(m.canCheck,false);
  }
  for(const [obj,key,value] of [[a.GEN.control,"killSwitch",true],[a.GEN,"demo",true],[a.OM,"demo",true],
    [a.navigator,"onLine",false]]){
    obj[key]=value;
    assert.equal(a.discoverSignal(r,linked(),"done").kind,"blocked");
    obj[key]=!value;
  }
});

test("Command Centre can withhold a GENESIS candidate on timing or conflicting evidence",()=>{
  const a=app(),hot=a.discoverSignal(a.result("XYZ",fixture(260,.15)),linked(),"done");
  assert.equal(hot.decision.vetoed,false);
  assert.equal(hot.kind,"watch");
  assert.match(hot.why,/No prospectively validated single-stock forecast/);
  const L=linked();
  L.components.slice(0,3).forEach((c,i)=>c.score=i===0?40:39);
  L.composite=60;
  const conflicting=a.discoverSignal(a.result(),L,"done");
  assert.equal(conflicting.decision.vetoed,false);
  assert.ok(conflicting.report.agents.against>=3);
  assert.equal(conflicting.kind,"watch");
});

test("saved stops and held-position warnings take priority, even without news",()=>{
  const a=app(),r=a.result();
  a.S.holdings=[{sym:"ABC",qty:1,currency:"USD",avg:r.price}];
  a.S.setups=[{sym:"ABC",stop:r.price*.98}];
  const near=a.discoverSignal(r,null,"waiting");
  assert.equal(near.kind,"risk");
  assert.match(near.why,/5%/);
  a.S.setups[0].stop=r.price;
  const hit=a.discoverSignal(r,linked(),"done");
  assert.equal(hit.kind,"risk");
  assert.equal(hit.label,"Review stop");
  assert.equal(hit.stop,r.price);
});

test("shared evidence is reused, filtered, and removed when it expires while the page is open",async()=>{
  const a=app();
  a.PRESETS.US=["ABC","XYZ"];a.OM.linked.ABC=linked();a.OM.linked.XYZ=linked(0,null);
  await a.scanDiscover("US");
  assert.equal(a.network.length,0);
  assert.equal(a.$("discCount-entry").textContent,0);
  assert.equal(a.$("discCount-watch").textContent,1);
  a.filter("blocked");
  assert.match(a.$("discPicks").innerHTML,/data-open="XYZ"/);
  assert.doesNotMatch(a.$("discPicks").innerHTML,/data-open="ABC"/);
  a.filter("watch");
  const scan=a.scan();scan.selected="ABC";a.paintDiscoverDetails(scan);
  assert.match(a.$("discBody").innerHTML,/GENESIS votes/);
  assert.match(a.$("discBody").innerHTML,/Command Centre agents/);
  assert.match(a.$("discBody").innerHTML,/Model stop/);
  assert.equal(a.genCandidateFor("ABC").candidate.coverage,100);
  assert.equal(a.omKnownResults().find(r=>r.symbol==="ABC").linkedScore,91);
  a.advance(10*minute);a.checkDiscoverAge();a.advance(1);
  assert.equal(scan.signals.get("ABC").kind,"blocked");
  assert.equal(a.genCandidateFor("ABC").candidate.coverage,null);
  assert.doesNotMatch(a.$("discBody").innerHTML,/Paper entry/);
  assert.equal(a.$("discCount-entry").textContent,0);
  a.advance(15*minute);a.checkDiscoverAge();a.advance(1);
  assert.equal(a.$("discRetry").hidden,false);
  a.closeDiscover();
});


test("checks are bounded and reprioritized without letting old US work write to Canadian rows",async()=>{
  const a=app();
  a.PRESETS.US=["ABC","DEF","GHI","JKL"];a.PRESETS.CA=["ABC.TO"];
  a.S.watchlist=["ABC","ABC.TO"];
  a.S.holdings=[{sym:"HLD",qty:1,avg:30}];
  a.S.setups=[{sym:"EXT",stop:10}];
  await a.scanDiscover("US");
  const us=a.scan();
  assert.equal(us.rows.size,6);
  assert.equal(a.network.length,1);
  assert.equal(us.signals.get("GHI").kind,"pending");
  a.requestDiscoverCheck(us,"GHI",false);
  a.advance(2500);
  assert.equal(a.network[1].sym,"GHI");
  assert.equal(us.running.size,2);
  a.advance(2500);
  assert.equal(a.network.length,2);
  await a.scanDiscover("CA");
  assert.ok(a.network.slice(0,2).every(n=>n.signal.aborted));
  assert.equal(a.scan().rows.size,1);
  a.network[0].resolve(linked());
  a.network[1].resolve(linked());
  a.network[2].resolve(linked(0,null));
  await flush();a.advance(5);
  assert.equal(a.OM.linked.GHI,undefined);
  assert.equal(a.scan().signals.get("ABC.TO").kind,"blocked");
  assert.equal(a.$("discCount-entry").textContent,0);
  assert.doesNotMatch(a.$("discPicks").innerHTML,/GHI/);
  a.closeDiscover();
});

test("hidden tabs suspend research, retry recovers from a failed request and leaving cancels work",async()=>{
  const a=app();
  a.PRESETS.US=["ABC"];
  await a.scanDiscover("US");
  a.document.hidden=true;a.checkDiscoverAge();
  assert.equal(a.network[0].signal.aborted,true);
  a.advance(2500);
  assert.equal(a.network.length,1);
  a.document.hidden=false;a.checkDiscoverAge();
  a.network[1].reject(Error("unreachable"));
  await flush();a.advance(2500);
  assert.equal(a.scan().signals.get("ABC").kind,"blocked");
  a.requestDiscoverCheck(a.scan(),"ABC",true);
  assert.equal(a.network[2].force,true);
  a.network[2].resolve(linked());await flush();a.advance(2500);
  assert.equal(a.scan().signals.get("ABC").kind,"watch");
  a.requestDiscoverCheck(a.scan(),"ABC",true);
  assert.equal(a.scan().signals.get("ABC").kind,"pending");
  a.closeDiscover();
  assert.equal(a.network[3].signal.aborted,true);
  a.network[3].resolve(linked());await flush();a.advance(2500);
  assert.equal(a.OM.linked.ABC,undefined);
});

test("repeated source failures back off while a requested ticker can still be checked next",async()=>{
  const a=app();
  a.PRESETS.US=["ABC","DEF","GHI","JKL"];
  await a.scanDiscover("US");
  for(let i=0;i<2;i++){
    a.network[i].resolve(linked(0,null));await flush();a.advance(2500);
  }
  a.advance(7000);
  assert.equal(a.network.length,2);
  const last=[...a.scan().signals.values()].find(m=>m.phase==="waiting");
  a.requestDiscoverCheck(a.scan(),last.sym,false);
  assert.equal(a.network[2].sym,last.sym);
  a.closeDiscover();
});

test("source details escape upstream content and filter unsafe URLs",()=>{
  const a=app(),L=linked();
  L.components[0].evidence=[{url:"javascript:alert(1)",title:"Danger"},{url:"https://example.test/news",title:"<img onerror=bad>"}];
  const markup=a.discoverSources(L);
  assert.doesNotMatch(markup,/javascript:|<img|Danger/);
  assert.match(markup,/&lt;img/);
  assert.match(markup,/rel="noopener noreferrer"/);
});

test("a failed manual recheck cannot revive a cached positive result on reopening Discover",async()=>{
  const a=app();
  a.PRESETS.US=["ABC"];
  const r=a.result(),L=linked();
  a.scanCache.ABC=a.discoverSignal(r,L,"done").r;
  await a.scanDiscover("US");
  assert.equal(a.scan().signals.get("ABC").kind,"watch");
  a.requestDiscoverCheck(a.scan(),"ABC",true);
  a.network[0].reject(Error("timeout"));await flush();
  assert.equal(a.scan().signals.get("ABC").kind,"blocked");
  a.closeDiscover();
  await a.scanDiscover("US");
  assert.equal(a.scan().signals.get("ABC").kind,"pending");
  assert.equal(a.scan().signals.get("ABC").linked,null);
  assert.equal(a.scan().signals.get("ABC").r.score,r.techScore);
  a.closeDiscover();
});
