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
  const document={getElementById:id=>elements[id]??={innerHTML:"",firstElementChild:id==="discProg"?{style:{}}:null,setAttribute(){},
    querySelectorAll(){return [];},addEventListener(){}}};
  const ctx={setTimeout,clearTimeout,AbortController,URL,document,localStorage,fetch,
    requestAnimationFrame:fn=>setTimeout(fn,1),cancelAnimationFrame:clearTimeout};
  vm.runInNewContext(script.split("/* --- Init --- */")[0]+`
    view="research";
    const linked=fetchLinked;
    fetchLinked=()=>new Promise(()=>{});
    paintResearch=r=>{$("researchOut").innerHTML=r.symbol;};
    globalThis.api={normalizeSymbol,historyPath,stockAnalysisListings,stockAnalysisBars,yahooBars,
      parseCSV,rankListings,localSearch,fetchBars,hedgedRace,submitSearch,runResearch,relayCooldown,
      PRESETS,store,$,S,scanDiscover,linked,linkedHtml,researchListing,quoteTime,analyse,headlineSentiment,
      discover(mkt){view="discover";S.market=mkt;return renderDiscover();},
      leave(){view="plan";},scan(){return discoverResults;}};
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

test("leaving at 2 of 80 resumes the remaining US list and keeps all rows visible",async()=>{
  const names=new Set(),prices=history();
  let resume;
  const gate=new Promise(resolve=>{resume=resolve;});
  const a=app(async url=>{
    const name=decodeURIComponent(url).match(/\/(?:s|e)\/([^/]+)\/history/)[1];
    names.add(name);
    if(!["AAPL","MSFT","SPY"].includes(name))await gate;
    return response(url,prices);
  });
  const first=a.discover("US");
  await new Promise(setImmediate);
  assert.equal(a.scan().rows.size,2);
  a.leave();
  const second=a.discover("US");
  assert.match(a.$("discNote").textContent,/2 of 80 US/);
  assert.equal(a.$("discProg").hidden,false);
  resume();
  await Promise.all([first,second]);
  assert.equal(names.size,80);
  assert.equal(a.scan().rows.size,80);
  assert.match(a.$("discNote").textContent,/80 of 80 US symbols · 80 loaded/);
  assert.equal((a.$("discPicks").innerHTML.match(/data-open=/g)||[]).length,80);
  assert.equal(a.$("discProg").hidden,true);
});

test("switching markets ignores late replies and counts only unique pins in that market",async()=>{
  let release;
  const gate=new Promise(resolve=>{release=resolve;}),prices=history();
  const a=app(async url=>{
    if(!decodeURIComponent(url).includes("/symbol/a/"))await gate;
    return response(url,prices);
  });
  a.S.watchlist=["AAPL","RY.TO","EXTRA","EXTRA","OTHER.V"];
  const us=a.discover("US");
  await new Promise(setImmediate);
  await a.discover("CA");
  release();await us;
  assert.equal(a.scan().total,62);
  assert.equal(a.scan().rows.size,62);
  assert.ok(a.scan().rows.has("OTHER.V"));
  assert.ok(!a.scan().rows.has("AAPL"));
  await a.discover("US");
  assert.equal(a.scan().rows.size,81);
  assert.ok(a.scan().rows.has("EXTRA"));
  a.S.watchlist.push("NEWPIN");
  await a.discover("US");
  assert.equal(a.scan().rows.size,82);
  assert.ok(a.scan().rows.has("NEWPIN"));
});

test("filters do not reduce scan coverage and Retry fetches only missing or stale symbols",async()=>{
  const prices=history(),requests=[];
  let down=true;
  const a=app(async url=>{
    const target=decodeURIComponent(url);
    requests.push(target);
    if(down&&/ZZTEST|ZZOLD/i.test(target))return response(url,"timeout",408);
    return response(url,prices);
  });
  a.S.screener.minScore=100;
  a.S.watchlist=["ZZTEST","ZZOLD"];
  const old=history(60,45).data.map(b=>({date:b.t,open:b.o,high:b.h,low:b.l,close:b.c,volume:b.v})).reverse();
  a.store.set("bars_ZZOLD",{bars:old,currency:"USD",ts:1});
  await a.discover("US");
  assert.match(a.$("discNote").textContent,/82 of 82 US symbols · 80 loaded · 1 stale · 1 unavailable/);
  assert.equal(a.$("discFilters").hidden,false);
  assert.equal(a.$("discRetry").hidden,false);
  requests.length=0;down=false;
  await a.scanDiscover("US","retry");
  assert.equal(requests.length,2);
  assert.ok(requests.every(url=>/ZZTEST|ZZOLD/.test(url)));
  assert.match(a.$("discNote").textContent,/82 of 82 US symbols · 82 loaded/);
  assert.equal(a.$("discRetry").hidden,true);
});

// The public quote feed has an independent table of references per node.
function nodeData(value){
  const data=[];
  function ref(x){
    const i=data.push(null)-1;
    data[i]=Array.isArray(x)?x.map(ref):x&&typeof x==="object"?
      Object.fromEntries(Object.entries(x).map(([k,v])=>[k,ref(v)])):x;
    return i;
  }
  ref(value);
  return{type:"data",data};
}
const timeAgo=days=>new Date(Date.now()-days*86400000).toISOString();
const year=new Date().getUTCFullYear();
function profile(uid,opts={}){
  const info={uid,nameFull:"Example Resources",name:"Example",subtype:opts.etf?"etf":"stock",curr:{financial:"USD"}};
  const data=opts.stories??[
    {title:"Example executive changes",url:"/news/pr/123-example/",time:timeAgo(2),source:"Issuer",
      text:opts.cross?"Example Resources (TSX: EXM; NYSE: EXR) announced today":"New appointments"},
    {title:"Example report",url:"/quote/tsx/EXM/filings/121/",time:timeAgo(5),source:"Filings"},
    {title:"Unsafe headline",url:"javascript:alert(1)",time:timeAgo(1),source:"Unknown"}];
  const financialChart=opts.years??[
    {year:String(year-2),revenue:100,earnings:8},{year:String(year-1),revenue:120,earnings:12}];
  return{type:"data",nodes:[null,nodeData({info}),nodeData({news:{data},financialChart})]};
}
function stream(symbol,count=3){
  return{symbol:{symbol},messages:Array.from({length:count},(_,i)=>({id:i+1,symbols:[{symbol}],
    created_at:timeAgo(i+1),entities:{sentiment:{basic:i===2?"Bearish":"Bullish"}}}))};
}
const component=(result,key)=>result.components.find(c=>c.key===key);
test("Canadian research uses the exchange, dated documents, and reporting currency even when RSS fails",async()=>{
  const requests=[];
  const a=app(async url=>{
    const target=decodeURIComponent(url);
    requests.push(target);
    if(target.includes("/quote/tsx/EXM/"))return response(url,profile("TSX-EXM"));
    if(target.includes("/symbol/EXM.TSX.json"))return response(url,stream("EXM.TSX"));
    return response(url,"Too Many Requests",429);
  });
  const L=await a.linked("EXM.TO");
  assert.equal(L.coverage,55);
  assert.equal(component(L,"news").evidence.length,1);
  assert.equal(component(L,"social").score,64);
  assert.match(component(L,"fundamentals").status,/USD/);
  assert.equal(component(L,"fundamentals").score,69);
  assert.equal(component(L,"insider").score,null);
  assert.equal(component(L,"events").score,null);
  assert.match(component(L,"events").evidence[0].url,/filings\/121/);
  assert.equal(a.headlineSentiment("Example executive changes"),0);
  const panel=a.linkedHtml({symbol:"EXM.TO",score:52,techScore:50,linked:L,linkedWeight:22});
  assert.doesNotMatch(panel,/javascript:|Attention proxy|HTTP |SEC XBRL|AllOrigins/);
  assert.match(panel,/SEDAR\+/);
  await a.linked("EXM.TO");
  assert.equal(requests.length,2);
  await a.linked("EXM.TO",undefined,true);
  assert.equal(requests.length,4);
  assert.ok(requests.every(t=>!t.includes("sec.gov")&&!t.includes("rss")&&!t.includes("symbol/EXM.json")));
});
test("a quote for another exchange or a bare US social ticker cannot affect the Canadian verdict",async()=>{
  const a=app(async url=>response(url,url.includes("stocktwits")?stream("EXM"):profile("EXM")));
  const L=await a.linked("EXM.TO");
  assert.equal(L.coverage,0);
  assert.equal(L.composite,null);
  assert.equal(L.qualityScore,null);
  const panel=a.linkedHtml({symbol:"EXM.TO",score:51,techScore:51,linked:L});
  assert.match(panel,/Price only · 51\/100/);
  assert.doesNotMatch(panel,/22%|Example Resources|HTTP |Attention proxy/);
  assert.match(panel,/Refresh research/);
});
test("US social fallback needs a matching security ID and a release naming both markets",async()=>{
  for(const match of [true,false]){
    const requested=[];
    const a=app(async url=>{
      const t=decodeURIComponent(url);requested.push(t);
      if(t.includes("/company/")){
        const us=t.includes("/exr/");
        return response(url,{type:"data",nodes:[nodeData({info:{uid:us?"EXR":"TSX-EXM"},
          details:{isin:us&&!match?"CA0000000002":"CA0000000001"}})]});
      }
      if(t.includes("stockanalysis"))return response(url,profile("TSX-EXM",{cross:true}));
      if(t.includes("EXR.json"))return response(url,stream("EXR"));
      return response(url,stream("EXM.TSX",1));
    });
    const social=component(await a.linked("EXM.TO"),"social");
    assert.equal(social.score,match?64:null);
    assert.equal(requested.some(t=>t.includes("EXR.json")),match);
    if(match)assert.match(social.notes[0],/US EXR/);
  }
});
test("old, future, duplicate, unrelated and untagged posts do not qualify, nor do stale headlines or missing profit",async()=>{
  const feed=stream("EXM.CSE",5);
  feed.messages[1].created_at=timeAgo(22);feed.messages[2].created_at=timeAgo(-1);
  feed.messages[3].symbols=[{symbol:"EXM"}];feed.messages[4].entities={};
  feed.messages.push(feed.messages[0],feed.messages[0]);
  const a=app(async url=>{
    if(url.includes("stocktwits"))return response(url,feed);
    if(url.includes("stockanalysis"))return response(url,profile("CSE-EXM",{
      stories:[{title:"Old upgrade",url:"https://example.com/",time:timeAgo(30)},
        {title:"Future",url:"https://example.com/",time:timeAgo(-2)}],
      years:[{year:year-2,revenue:30},{year:year-1,revenue:34,earnings:null}]}));
    return response(url,"Rate limited",429);
  });
  const L=await a.linked("EXM.CN");
  assert.equal(L.composite,null);
  assert.equal(L.coverage,0);
  assert.equal(L.bear.length+L.bull.length,0);
  assert.equal(component(L,"news").evidence[0].context,true);
  assert.match(component(L,"social").status,/1 bullish/);
  assert.equal(a.quoteTime("Dec 17, 2026, 6:08 AM EST"),Date.parse("2026-12-17T11:08:00Z"));
  assert.equal(a.quoteTime("Jul 3, 2026, 12:30 PM EDT"),Date.parse("2026-07-03T16:30:00Z"));
});
test("US insider evidence requires the right issuer and Form 4 accession, never a proposed sale",async()=>{
  const filingDate=timeAgo(2).slice(0,10);
  const d=new Date(timeAgo(3));
  const day=d.toLocaleDateString("en-US",{month:"short",day:"numeric",timeZone:"UTC"})+" '"+String(d.getUTCFullYear()).slice(2);
  const accession="0000000001-26-000002",id=accession.replace(/-/g,"");
  function row(action,cik=320193,ref=id){
    const fields=["Example Person","CFO",day,action,"50.25","1,000","50,250","3,000",
      '<a href="http://www.sec.gov/Archives/edgar/data/'+cik+'/'+ref+'/xslF345X06/form4.xml">View</a>'];
    return '<tr class="fv-insider-row is-sale-2">'+fields.map(t=>"<td>"+t+"</td>").join("")+"</tr>";
  }
  const a=app(async url=>{
    const target=decodeURIComponent(url);
    if(target.includes("/submissions/"))return response(url,{cik:"0000320193",tickers:["AAPL"],filings:{recent:{
      form:["4","8-K"],filingDate:[filingDate,filingDate],accessionNumber:[accession,"0000000001-26-000003"],
      primaryDocument:["form4.xml","notice.htm"],items:["","2.02"]}}});
    if(target.includes("finviz.com"))return response(url,'<!DOCTYPE html><link rel="canonical" href="/stock?t=AAPL">'+
      row("Sale")+row("Sale")+row("Buy",42)+row("Buy",320193,"000000000126000003")+row("Proposed Sale"));
    if(target.includes("stockanalysis"))return response(url,profile("AAPL"));
    if(target.includes("stocktwits"))return response(url,stream("AAPL"));
    return response(url,"unavailable",403);
  });
  const L=await a.linked("AAPL"),ins=component(L,"insider");
  assert.equal(L.coverage,100);
  assert.equal(ins.score,22);
  assert.match(ins.status,/0 buys .*1 sales? /);
  assert.ok(ins.evidence[0].url.includes(accession+"-index.html"));
  assert.match(component(L,"fundamentals").status,/Stock Analysis/);
});
test("US company facts use distinct fiscal years and missing filings stay unscored",async()=>{
  const fact=(offset,val)=>({fp:"FY",form:"10-K",end:(year-offset)+"-06-30",val});
  const a=app(async url=>{
    const target=decodeURIComponent(url);
    if(target.includes("/submissions/"))return response(url,{cik:"0000320193",tickers:["AAPL"],filings:{recent:{form:[]}}});
    if(target.includes("/companyfacts/"))return response(url,{cik:320193,facts:{"us-gaap":{
      Revenues:{units:{USD:[fact(2,100),fact(1,120),fact(1,120)]}},
      NetIncomeLoss:{units:{USD:[fact(1,12)]}}
    }}});
    if(target.includes("stockanalysis"))return response(url,profile("AAPL"));
    return response(url,"unavailable",403);
  });
  const L=await a.linked("AAPL");
  assert.equal(L.coverage,40);
  assert.equal(component(L,"fundamentals").score,69);
  assert.match(component(L,"fundamentals").label,/SEC XBRL/);
  assert.equal(component(L,"insider").score,null);
  assert.equal(component(L,"events").score,null);
});
test("the price baseline is unchanged and fundamentals enter the blend only once",()=>{
  const a=app();
  const bars=history(260).data.map(b=>({date:b.t,open:b.o,high:b.h,low:b.l,close:b.c,volume:b.v})).reverse();
  const p=a.analyse(bars,{symbol:"AAPL"}),r=a.analyse(bars,{symbol:"AAPL",qualityScore:80,linkedScore:80,linkedCoverage:15});
  assert.equal(p.score,p.techScore);
  assert.equal(p.linkedWeight,0);
  assert.equal(r.linkedWeight,22);
  assert.equal(r.techScore,p.score);
  assert.equal(r.score,Math.round((p.score*78+80*22)/100));
});
test("funds only use news and social coverage and a cancelled lookup cannot overwrite the next result",async()=>{
  const a=app(async url=>{
    const target=decodeURIComponent(url);
    if(target.includes("/etf/spy/"))return response(url,profile("SPY",{etf:true}));
    if(target.includes("/symbol/SPY.json"))return response(url,stream("SPY"));
    throw Error("offline");
  });
  const L=await a.linked("SPY");
  assert.equal(L.coverage,100);
  assert.equal(L.components.length,2);
  assert.equal(L.qualityScore,null);
  const stop=new AbortController();
  const pending=a.linked("SHOP.TO",stop.signal);
  stop.abort();
  await assert.rejects(pending,/superseded/);
});

test("price parser rejects conflicting duplicates and excludes invalid OHLC",()=>{
 const a=app(),h=history(60);
 h.data.push({...h.data[0],c:10.5});
 assert.throws(()=>a.stockAnalysisBars(JSON.stringify(h),"ABC","2y"),/Conflicting daily bars/);
 const x=history(60);x.data[0].c=20;
 assert.equal(a.stockAnalysisBars(JSON.stringify(x),"ABC","2y").bars.length,59);
});
test("adjusted close is separate from quoted close in Yahoo and CSV",()=>{
 const a=app(),data=yahoo("ABC",60);
 data.chart.result[0].indicators.adjclose=[{adjclose:Array(60).fill(8)}];
 const b=a.yahooBars(data,"ABC").bars[0];
 assert.equal(b.close,11);assert.equal(b.adjClose,8);
 const rows=a.parseCSV("Date,Adj Close,Open,High,Low,Close,Volume\n2024-01-02,8,10,12,9,11,30");
 assert.equal(rows[0].close,11);assert.equal(rows[0].adjClose,8);
 assert.equal(a.parseCSV("Date,Adj Close,Open,High,Low,Volume\n2024-01-02,8,10,12,9,30").length,0);
});
test("short requests do not downgrade a fresh long-history cache",async()=>{
 const a=app(async url=>response(url,history(600)));
 await a.fetchBars("ABC",{range:"2y",force:true});
 await a.fetchBars("ABC",{range:"1y",force:true});
 const b=a.store.get("bars_ABC",null);
 assert.equal(b.range,"2y");assert.equal(b.bars.length,520);
});
