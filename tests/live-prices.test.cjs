// Run with node --test tests/*.cjs. These trades are fixtures, isolated from market data.
const {test}=require("node:test");
const assert=require("node:assert/strict");
const {readFileSync}=require("node:fs");
const {join}=require("node:path");
const vm=require("node:vm");
const html=readFileSync(join(__dirname,"../docs/index.html"),"utf8");
const code=html.split("<script>")[1].split("/* --- Init --- */")[0];
const now=Date.parse("2026-12-23T15:01:05Z");
function setup(response){
  const timers=new Map(),sockets=[],requests=[],storage=new Map(),nodes=new Map();
  let serial=0;
  class MockSocket{
    constructor(url){this.url=url;this.readyState=0;this.sent=[];sockets.push(this);}
    send(raw){this.sent.push(JSON.parse(raw));}
    open(){this.readyState=1;this.onopen();}
    batch(...data){this.onmessage({data:JSON.stringify({type:"trade",data})});}
    close(){this.readyState=3;this.onclose?.({code:1000});}
  }
  const ctx={
    Date:class extends Date {static now(){return now;}},
    document:{getElementById(id){
      if(!nodes.has(id))nodes.set(id,{setAttribute(){}});
      return nodes.get(id);
    }},
    fetch:async (url,opts)=>{
      requests.push({url,opts});
      if(response)return response(url,opts);
      throw Error("offline");
    },
    WebSocket:MockSocket,URL,AbortController,queueMicrotask,
    localStorage:{getItem:k=>storage.get(k),setItem:(k,v)=>storage.set(k,v)},
    setTimeout(fn,ms){timers.set(++serial,{fn,ms});return serial;},clearTimeout(id){timers.delete(id);}
  };
  vm.runInNewContext(code+`
    globalThis.api={prices,S,usTicker,fiveMinuteBars,readIntraday,appendTrade,dailyPlot,holdingResult,
      plotIndicators,freshTick,mergeImport,save,tradeDay,subscriptionList,analyseSymbol,scanCache};
  }`,ctx);
  function fire(ms){
    const entry=[...timers.entries()].find(([,timer])=>timer.ms===ms);
    assert.ok(entry,"expected a "+ms+"ms timer");
    timers.delete(entry[0]);entry[1].fn();
  }
  return {...ctx.api,timers,sockets,requests,storage,fire};
}
const fixture="mock-personal-token";
const tick=(p=110,t=now,s="AAPL",v=8)=>({s,p,t,v});
const endTurn=()=>new Promise(setImmediate);
test("US subscription cap, priority and listing isolation",()=>{
  const {prices,S,sockets,usTicker}=setup();
  for(const s of ["RY.TO","X.V","SHOP.CN","ABC.NE","CASH-U.TO","A&B","AAPL.IL",""])assert.equal(usTicker(s),null);
  assert.equal(usTicker("BRK-B"),"BRK.B");
  S.watchlist=["SHOP.TO","BRK-B","AAPL",...Array.from({length:60},(_,i)=>String.fromCharCode(65+Math.floor(i/26),65+i%26))];
  S.priceAlerts=[{sym:"NVDA"}];S.holdings=[{sym:"AAPL"}];
  prices.sync("AMD");assert.equal(sockets.length,0);
  prices.configure(fixture);
  assert.equal(sockets.length,1);
  sockets[0].open();
  const names=sockets[0].sent.map(x=>x.symbol);
  assert.equal(new Set(names).size,50);
  assert.deepEqual(names.slice(0,4),["AMD","NVDA","AAPL","BRK.B"]);
  assert.ok(!names.includes("SHOP"));
  prices.sync("MSFT");
  assert.deepEqual(sockets[0].sent.slice(-2),[{type:"unsubscribe",symbol:"AMD"},{type:"subscribe",symbol:"MSFT"}]);
  assert.equal(sockets.length,1);
  assert.equal(prices.book("AMD"),undefined);
});
test("no stream for a Canadian-only portfolio, including USD units",()=>{
  const {prices,S,sockets,requests}=setup();
  S.watchlist=["SHOP.TO","DOL.TO","U-U.TO"];prices.configure(fixture);prices.sync("AB.CN");
  assert.equal(requests.length+sockets.length,0);
  prices.sync("SHOP");assert.equal(sockets.length,1);
  prices.sync("SHOP.TO");assert.equal(sockets[0].readyState,3);
});
test("minute OHLC, volume, ET date rollover and daily history isolation",()=>{
  const {appendTrade,dailyPlot,tradeDay}=setup(),b={minutes:[]};
  for(const t of [tick(105,now-9000),tick(111,now-8000),tick(101,now-7000),tick(108,now-6000),tick(109)])assert.ok(appendTrade(b,t,now));
  assert.equal(b.minutes.length,2);
  assert.deepEqual(JSON.parse(JSON.stringify(b.minutes[0])),{time:Math.floor((now-9000)/60000)*60,open:105,high:111,low:101,close:108,volume:32});
  const hist=Object.freeze([Object.freeze({date:"2026-12-23",open:103,high:107,low:99,close:106,volume:5000})]);
  const chart=dailyPlot(hist,b);
  assert.equal(chart[0].high,111);assert.equal(chart[0].close,109);assert.equal(chart[0].volume,5000);
  assert.equal(hist[0].close,106);
  const next=now+86400000;
  assert.ok(appendTrade(b,tick(112,next),next));assert.equal(b.minutes.length,1);
  assert.equal(dailyPlot(hist,b).length,2);
  assert.equal(tradeDay(Date.parse("2026-12-23T01:00:00Z")),"2026-12-22");
});
test("bad, foreign, future, stale and out-of-order trades never change the displayed price",()=>{
  const {prices,sockets,freshTick}=setup();
  prices.sync("AAPL");prices.configure(fixture);const ws=sockets[0];ws.open();
  ws.onmessage({data:"invalid"});ws.onmessage({data:'{"type":"ping"}'});
  ws.batch(null,tick(0),tick(-1),tick(155,now-90001),tick(190,now+30000),tick(151,now,"RY"),tick(12,now,"AAPL",-1));
  assert.equal(prices.quote("AAPL"),undefined);
  ws.batch(tick(110),tick(108,now-100));
  ws.batch(tick(103,now-200));
  const q=prices.quote("AAPL");assert.equal(q.price,110);assert.ok(prices.live(q));
  assert.equal(prices.book("AAPL").minutes[0].open,108);
  assert.equal(freshTick(q,now+90001),false);
  ws.close();assert.equal(prices.live(q),false);
});
test("background, reconnect, stalled connection, key rejection and late messages",()=>{
  const {prices,sockets,fire}=setup();
  prices.sync("AAPL");prices.configure(fixture);sockets[0].open();
  const old=sockets[0].onmessage;
  sockets[0].batch(tick());sockets[0].close();fire(1000);
  sockets[1].open();assert.equal(prices.live(prices.quote("AAPL")),false);
  old({data:JSON.stringify({type:"trade",data:[tick(300)]})});
  assert.equal(prices.quote("AAPL").price,110);
  prices.pause(true);assert.equal(sockets[1].readyState,3);
  prices.pause(false);sockets[2].open();fire(65000);
  assert.equal(sockets[2].readyState,3);
  fire(1000);sockets[3].open();
  sockets[3].onmessage({data:JSON.stringify({type:"error",msg:fixture})});
  assert.equal(prices.enabled,false);assert.equal(prices.blocked,true);
  assert.equal(prices.quote("AAPL"),null);assert.ok(!prices.status.includes(fixture));
});
test("REST snapshots are never live and never trigger alerts or expose the key to public relays or backups",async()=>{
  const {prices,sockets,S,requests,storage,save}=setup(async()=>({ok:true,text:async()=>JSON.stringify({c:122,t:now/1000,pc:110})}));
  S.priceAlerts=[{sym:"AAPL",price:118,side:"above",since:now-10000}];
  prices.configure(fixture);sockets[0].open();await endTurn();
  assert.equal(prices.quote("AAPL").price,122);assert.equal(prices.live(prices.quote("AAPL")),false);
  assert.equal(S.inbox.length,0);
  assert.equal(requests.length,1);
  assert.equal(requests[0].url,"https://finnhub.io/api/v1/quote?symbol=AAPL");
  assert.equal(requests[0].opts.headers["X-Finnhub-Token"],fixture);
  assert.equal(requests[0].opts.redirect,"error");assert.equal(requests[0].opts.cache,"no-store");
  save();assert.ok(!JSON.stringify([...storage]).includes(fixture));
  assert.ok(!JSON.stringify(S).includes(fixture));
  prices.configure("");assert.equal(sockets[0].readyState,3);assert.equal(prices.quote("AAPL"),null);
});
test("one-time thresholds fire on qualifying trades only, once per alert",async()=>{
  for(const [side,pass,wait] of [["above",120,110],["below",110,120]]){
    const {prices,sockets,S}=setup();
    S.priceAlerts=[{sym:"AAPL",side,price:115,since:now-500}];
    prices.configure(fixture);sockets[0].open();
    sockets[0].batch(tick(pass,now-1000),tick(wait,now-100));
    assert.equal(S.inbox.length,0);
    sockets[0].batch(tick(pass),tick(pass));await endTurn();
    assert.equal(S.inbox.length,1);assert.equal(S.inbox[0].type,"price");assert.equal(S.priceAlerts.length,0);
    assert.equal(S.lastVerdicts.AAPL,undefined);
  }
});
test("a stale snapshot cannot arrive after disconnect or change a fresher tick",async()=>{
  let finish;
  const {prices,sockets}=setup(()=>new Promise(resolve=>{finish=resolve;}));
  prices.sync("AAPL");prices.configure(fixture);sockets[0].open();sockets[0].batch(tick());
  finish({ok:true,text:async()=>JSON.stringify({c:95,t:now/1000-900})});
  await endTurn();assert.equal(prices.quote("AAPL").price,110);
  prices.sync("MSFT");prices.configure("");
  finish({ok:true,text:async()=>JSON.stringify({c:200,t:now/1000})});
  await endTurn();assert.equal(prices.quote("MSFT"),null);
});
test("intraday data is tied to listing, interval, currency, freshness and valid OHLC",()=>{
  const {readIntraday}=setup(),meta={symbol:"RY.TO",currency:"CAD",dataGranularity:"5m"};
  const quote={open:[11,12,12],high:[12,13,13],low:[10,11,11],close:[12,11,11],volume:[20,22,3]};
  const data=()=>JSON.stringify({chart:{result:[{meta,timestamp:[now/1000-300,now/1000-300,now/1000+3600],indicators:{quote:[quote]}}]}});
  assert.equal(readIntraday(data(),"RY.TO",now).length,1);
  assert.throws(()=>readIntraday(data(),"RY",now));
  assert.throws(()=>readIntraday(data(),"RY.TO",now+9*86400000));
  meta.currency="USD";assert.throws(()=>readIntraday(data(),"RY.TO",now));
  meta.currency="CAD";meta.dataGranularity="1d";assert.throws(()=>readIntraday(data(),"RY.TO",now));
  meta.dataGranularity="5m";quote.high=[1,1,1];assert.throws(()=>readIntraday(data(),"RY.TO",now));
});
test("profit and loss only combine amounts with the same currency",()=>{
  const {holdingResult}=setup(),h={sym:"AAPL",avg:120,qty:2,currency:"USD"};
  assert.match(holdingResult(h,123).text,/\+US\$6\.00/);
  assert.match(holdingResult(h,119).text,/−US\$2\.00/);
  assert.equal(holdingResult({...h,currency:"CAD"},119).color,"warn");
  assert.match(holdingResult(h,0).text,/unavailable/);
});
test("EMA, RSI and MACD on a constant series stay flat",()=>{
  const {plotIndicators}=setup();
  const i=plotIndicators(Array.from({length:48},()=>({close:100})));
  assert.equal(i.rs[13],undefined);assert.equal(i.rs.at(-1),50);
  assert.ok(Math.abs(i.ema.at(-1)-100)<1e-9);
  assert.ok(Math.abs(i.macd.at(-1))<1e-9);assert.ok(Math.abs(i.signal.at(-1))<1e-9);
});
test("imported prices do not modify cached analysis or generate daily alerts",async()=>{
  const {analyseSymbol,scanCache,S}=setup();
  const bars=Array.from({length:60},(_,i)=>({date:new Date(now-i*86400000).toISOString().slice(0,10),open:100,high:105,low:95,close:101,volume:100}));
  await analyseSymbol("AAPL",{imported:true,bars,skipBench:true});
  assert.equal(scanCache.AAPL,undefined);assert.equal(S.lastVerdicts.AAPL,undefined);
});
test("5-minute candles use only observed trades, preserve gaps and never mutate minute data",()=>{
  const {fiveMinuteBars}=setup();
  const t=Math.floor(now/300000)*300;
  const minutes=[
    {time:t,open:104,high:110,low:98,close:109,volume:20},
    {time:t+240,open:109,high:111,low:101,close:106,volume:18},
    {time:t+600,open:102,high:104,low:99,close:100,volume:7}
  ].map(x=>Object.freeze(x));
  const out=fiveMinuteBars(minutes);
  assert.equal(out.length,2);
  assert.deepEqual({...out[0]},{time:t,open:104,high:111,low:98,close:106,volume:38});
  assert.deepEqual({...out[1]},minutes[2]);
  assert.equal(minutes[0].volume,20);
});
