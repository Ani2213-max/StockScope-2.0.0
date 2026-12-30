"use strict";
const {test}=require("node:test"),assert=require("node:assert/strict");
const S=require("../research/nexus7-sessions.js"),P=S.paired;
const day=i=>new Date(Date.UTC(2022,0,1+i)).toISOString().slice(0,10);
const c=S.calendar({id:"unit",revision:"r1",zone:"America/New_York",currency:"USD",venues:["V"],benchmark:"B",
  from:day(0),through:day(559),entries:Array.from({length:560},(_,i)=>({date:day(i),status:"open"}))});
const make=(end=520,edit=()=>{})=>{
  const feed=(symbol,j)=>({symbol,venue:"V",currency:"USD",calendarId:c.id,sector:j<5?"one":"two",
    bars:Array.from({length:560},(_,i)=>{
      const close=100+Math.sin((i+j)/4),b={date:day(i),open:100,close,adjClose:close};
      edit(symbol,i,b);return b;
    })});
  return S.panel(Array.from({length:10},(_,j)=>feed("X"+j,j)),feed("B",10),day(end),c);
};
test("Paired protocol preserves complete histories and the original calibrated weight indexing",()=>{
  const d=make();
  assert.deepEqual(P.build(d,10),S.build(d,10));
  assert.deepEqual(P.forecast(d,10),S.forecast(d,10));
});
test("Paired history removes contested observations and rebuilds weights, own sample, sector and date denominators",()=>{
  for(const field of ["missing","changed"]) {
    const d=make(520,(s,i,b)=>{if(s==="X0"&&i===511){if(field==="missing")delete b.adjClose;else b.adjClose*=.95;}});
    const m=P.build(d,10),a=S.build(d,10);
    assert.equal(m.reviewed,a.reviewed+1);
    assert.equal(m.own.get("X0").length,a.own.get("X0").length-1);
    assert(m.history.every((r,i)=>r.id===i));
    assert.equal(m.own.get("X1")[0].count,9);assert.equal(m.own.get("X1")[0].sectorCount,4);
    assert.equal(P.outcome(d,"X0",508,10).status,"review");
    assert.equal(P.forecast(d,10).length,10);
  }
});
test("Missing benchmark adjustment history prevents paired estimation but does not rewrite the original study",()=>{
  const d=make(520,(s,i,b)=>{if(s==="B")delete b.adjClose;});
  assert.equal(P.forecast(d,10).length,0);assert.equal(S.forecast(d,10).length,10);
  assert.match(P.outcome(d,"X0",508,10).reason,/Missing adjustment factor B/);
});
test("Paired records have a separate namespace and require the same controls on maturity",()=>{
  const d=make(),f=P.forecast(d,10,"X0")[0],stamp=Date.parse(day(520)+"T16:00Z"),p=P.issue(f,stamp);
  assert(p&&p.version===P.version);assert.equal(S.issue(f,stamp),null);
  assert.equal(P.issue(S.forecast(d,10,"X0")[0],stamp),null);
  assert.equal(S.settle(p,make(550)),p);assert.equal(P.settle(p,make(550)).status,"settled");
  for(const id of ["X0","B"]){
    const bad=make(550,(s,i,b)=>{if(s===id&&i===524)delete b.adjClose;});
    const q=P.settle(p,bad);
    assert.equal(q.status,"review");assert.match(q.reason,/Missing adjustment/);assert(!("win" in q));
    assert.equal(P.settle(q,make(550)),q);
  }
});
