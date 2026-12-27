// Run offline from the repo root with node --test tests/safari-market.test.cjs
const {test}=require("node:test");
const assert=require("node:assert/strict");
const {readFileSync}=require("node:fs");
const {join}=require("node:path");
const vm=require("node:vm");
const read=file=>readFileSync(join(__dirname,"..",file),"utf8");
const html=read("docs/index.html");
const script=html.split("<script>")[1].split("</script>")[0];

// Exercise the single-file app itself, before it boots the browser UI.
function app(fetch=()=>{throw Error("offline");}){
  const elements={},storage=new Map();
  const localStorage={getItem:k=>storage.get(k),setItem:(k,v)=>storage.set(k,v)};
  const document={getElementById:id=>elements[id]??={innerHTML:"",setAttribute(){},
    querySelectorAll(){return [];},addEventListener(){}}};
  const ctx={setTimeout,clearTimeout,AbortController,URL,document,localStorage,fetch};
  vm.runInNewContext(script.split("/* --- Init --- */")[0]+`
    view="research";
    fetchLinked=()=>new Promise(()=>{});
    paintResearch=r=>{$("researchOut").innerHTML=r.symbol;};
    globalThis.api={normalizeSymbol,historyPath,stockAnalysisListings,stockAnalysisBars,yahooBars,
      rankListings,localSearch,fetchBars,hedgedRace,submitSearch,runResearch,relayCooldown,
      PRESETS,store,$};
  }`,ctx);
  return ctx.api;
}
const days=(n,skip=0)=>Array.from({length:n},(_,i)=>new Date(Date.now()-(i+skip)*86400000).toISOString().slice(0,10));
const history=(n=60,skip=0)=>({status:200,data:days(n,skip).map(t=>({t,o:10,h:12,l:9,c:11,v:4200}))});
function response(url,data,status=200){
  const contents=typeof data==="string"?data:JSON.stringify(data);
  const wrap=url.includes("/get?url=");
  return{ok:status===200,status,text:async()=>wrap?JSON.stringify({contents,status:{http_code:status}}):contents};
}
function yahoo(symbol,count){
  const price=Array(count).fill(11);
  return{chart:{result:[{meta:{symbol,currency:"USD"},timestamp:days(count).map(d=>Date.parse(d)/1000),
    indicators:{quote:[{close:price,high:price,low:price,open:price,volume:price}]}}]}};
}

test("Safari download and Pages have identical code",()=>{
  assert.equal(read("StockScope-Safari.html")===html,true);
});
test("exchange prefixes, lowercase, share classes and every Discover symbol map to the correct market",()=>{
  const a=app();
  for(const [input,sym,path] of [
    ["tsx:cco","CCO.TO","a/TSX-CCO"],["TSXV:png","PNG.V","a/TSXV-PNG"],
    ["gtii.cn","GTII.CN","a/CSE-GTII"],["defi.ne","DEFI.NE","a/NEO-DEFI"],
    ["brk.b","BRK-B","s/BRK.B"],["teck.b.to","TECK-B.TO","a/TSX-TECK.B"],
    ["US:shop","SHOP","s/SHOP"],["aapl","AAPL","s/AAPL"],["spy","SPY","e/SPY"]
  ]){
    assert.equal(a.normalizeSymbol(input),sym);
    assert.equal(a.historyPath(sym),path);
  }
  for(const [market,syms] of Object.entries(a.PRESETS)){
    assert.ok(syms.length);
    for(const sym of syms){
      assert.equal(a.normalizeSymbol(sym.toLowerCase()),sym);
      assert.match(a.historyPath(sym),market==="CA"?/^a\//:/^[se]\//);
      assert.ok(a.localSearch(sym).some(r=>r.symbol===sym));
    }
  }
});
test("bare symbols show separate listings, and company searches work outside Discover",async()=>{
  const data=[{id:"XYZ",t:"s",n:"Xylophone"},{id:"TSX-XYZ",t:"sy",st:"s",n:"Yarrow Labs"},
    {id:"ASX-XYZ",t:"sy",st:"s",n:"Foreign"},{id:"TSX-XYZ",t:"sy",st:"s",n:"Yarrow Labs"}];
  const a=app(async url=>response(url,url.includes("search")?{status:200,data}:history()));
  await a.submitSearch("xyz");
  const results=a.$("searchResults").innerHTML;
  assert.match(results,/XYZ\.TO.*Yarrow Labs.*CAD.*XYZ.*Xylophone.*USD/);
  assert.equal((results.match(/data-pick=/g)||[]).length,2);
  await a.submitSearch("Yarrow Labs");
  assert.equal(a.$("researchOut").innerHTML,"XYZ.TO");
});
test("one-day, duplicate, obsolete and wrong-listing responses cannot become current history",()=>{
  const a=app(),single=history(1);
  assert.throws(()=>a.yahooBars(yahoo("ABC",1),"ABC"),/Too few/);
  assert.throws(()=>a.yahooBars(yahoo("XYZ",60),"ABC"),/Wrong listing/);
  assert.throws(()=>a.stockAnalysisBars(JSON.stringify({status:200,data:Array(60).fill(single.data[0])}),"ABC"),/Too few/);
  assert.throws(()=>a.stockAnalysisBars(JSON.stringify(history(60,30)),"ABC"),/History ends/);
  const out=a.stockAnalysisBars(JSON.stringify(history(600)),"XYZ.V","2y");
  assert.equal(out.bars.length,520);
  assert.equal(out.bars.at(-1).date,days(1)[0]);
  assert.equal(out.currency,"CAD");
});
test("Yahoo rate limiting cannot disable another provider, and failed requests are retryable",async()=>{
  let down=true;
  const a=app(async url=>{
    const target=decodeURIComponent(url);
    if(target.includes("finance.yahoo.com"))return response(url,"Too Many Requests",429);
    if(!down&&target.includes("/a/TSXV-XYZ/"))return response(url,history());
    return response(url,"timed out",408);
  });
  await assert.rejects(a.fetchBars("XYZ.V"),/30 daily closes/);
  assert.ok(Object.keys(a.relayCooldown).some(k=>k.startsWith("finance.yahoo.com|")));
  down=false;
  const good=await a.fetchBars("XYZ.V");
  assert.match(good.source,/Stock Analysis/);
  down=true;
  assert.equal((await a.fetchBars("XYZ.V",{force:true})).stale,true);
  await assert.rejects(a.fetchBars("XYZ"),/30 daily closes/);
});
test("Yahoo still loads the requested US stock if the first provider is down",async()=>{
  const a=app(async url=>url.includes("finance.yahoo.com")?response(url,yahoo("ZXQ",55)):response(url,"busy",503));
  const data=await a.fetchBars("ZXQ");
  assert.match(data.source,/Yahoo/);
  assert.equal(data.bars.length,55);
});
test("advancing on failure cannot also fire the same backup via its timer",async()=>{
  let starts=0;
  const a=app();
  const out=await a.hedgedRace([{name:"down",run(){throw Error("offline");}},
    {name:"ok",run(){starts++;return new Promise(r=>setTimeout(()=>r(42),20));}}],3);
  assert.equal(out.value,42);
  assert.equal(starts,1);
});
test("late directory or chart responses cannot overwrite the next ticker",async()=>{
  let delayed=0;
  const a=app(async (url,{signal})=>{
    const target=decodeURIComponent(url);
    if(target.includes("search?q=Slow")||target.includes("TSX-OLD/")){
      delayed++;
      return new Promise((resolve,reject)=>signal.addEventListener("abort",()=>reject(Error("aborted"))));
    }
    return response(url,history());
  });
  const directory=a.submitSearch("Slow company");
  await new Promise(setImmediate);
  const chart=a.runResearch("OLD.TO");
  await new Promise(setImmediate);
  await Promise.all([directory,chart,a.runResearch("NEW.TO")]);
  assert.equal(delayed,2);
  assert.equal(a.$("researchOut").innerHTML,"NEW.TO");
  assert.equal(a.$("searchResults").innerHTML,"");
  assert.equal(a.store.get("bars_OLD.TO",null),null);
});
