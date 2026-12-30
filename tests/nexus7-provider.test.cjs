"use strict";
const {test}=require("node:test"),assert=require("node:assert/strict");
const {buildCalendar}=require("../validation/n7-data.cjs");
const P=require("../research/nexus7-provider.js"),S=require("../research/nexus7-sessions.js");
const cal=buildCalendar(),now=Date.parse("2024-02-02T14:00Z");
const dates=cal.sessions.filter(d=>d<"2024-02-02").slice(-520);
const bar=t=>({t,o:100,h:102,l:98,c:101,v:10});
const input=symbol=>({source:"stockanalysis",symbol,kind:symbol==="SPY"?"benchmark":"stock",requestSymbol:symbol,
  calendarId:cal.id,currency:"USD",venue:"US-equities",fetchedAt:now-1000,
  payload:{status:200,data:dates.map(bar)}});
test("Provider preserves disputed, duplicate, malformed and completely absent sessions before aggregation",()=>{
  const a=input("A"),b=input("SPY");
  b.payload.data[509].o=null;b.payload.data.splice(499,1);b.payload.data.push(bar(dates[502]),{...bar(dates[505]),c:100});
  const {data}=P.panel(a,b,[],cal,now);
  for(const [i,reason] of [[499,"absent"],[502,"duplicate"],[505,"disputed"],[509,"invalid"]])
    assert.equal(data.ref.issues[i],reason);
  assert.equal(S.forecast(data,10).length,0);
});
test("Provider checks time, listing, benchmark and peer integrity. Bad peers cannot mask the focus",()=>{
  const a=input("A"),b=input("SPY");
  for(const broken of [{stale:true},{imported:true},{demo:true},{offline:true},{currency:"CAD"},{fetchedAt:now-1500001},
    {fetchedAt:now+1},{kind:"ETF"},{requestSymbol:"A.TO"},{venue:"XTSE"}])
    assert.throws(()=>P.panel({...a,...broken},b,[],cal,now));
  assert.throws(()=>P.panel(a,input("QQQ"),[],cal,now));
  const {data,rejected}=P.panel(a,b,[{...input("B"),currency:"CAD"},a],cal,now);
  assert.equal(data.stocks.length,1);assert.equal(rejected.length,1);
  assert.equal(S.forecast(data,10)[0].asOf,dates.at(-1));
});
test("Yahoo timestamps use exchange-local day. Missing observed opens never become closes",()=>{
  const meta={symbol:"A",currency:"USD",exchangeTimezoneName:cal.zone,dataGranularity:"1d"};
  const result={meta,timestamp:[Date.parse("2024-02-01T00:01Z")/1000],
    indicators:{quote:[{open:[null],close:[100],high:[101],low:[99],volume:[1]}]}};
  const a={...input("A"),source:"yahoo",payload:{chart:{result:[result]}}};
  const x=P.decode(a,cal,now);
  assert.equal(x.bars[0].date,"2024-01-31");assert.equal(x.bars[0].openObserved,false);
  const {data}=P.panel(a,input("SPY"),[],cal,now);
  assert.equal(data.stocks[0].issues.at(-2),"invalid");
  meta.exchangeTimezoneName="Asia/Tokyo";assert.throws(()=>P.decode(a,cal,now));
  meta.exchangeTimezoneName=cal.zone;meta.symbol="B";assert.throws(()=>P.decode(a,cal,now));
});
test("Removing both most recent rows cannot roll the signal back. Same-day prices cannot repair them",()=>{
  const a=input("A"),b=input("SPY");
  for(const d of [a,b]){d.payload.data.pop();d.payload.data.push(bar("2024-02-02"));}
  const {data}=P.panel(a,b,[],cal,now);
  assert.equal(data.days.at(-1),"2024-02-01");assert.equal(data.market.at(-1),null);
  assert.equal(S.forecast(data,10).length,0);
});
