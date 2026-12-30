"use strict";
const {test}=require("node:test"),assert=require("node:assert/strict");
const S=require("../research/nexus7-sessions.js"),n=require("../research/nexus7.js");
const {buildCalendar}=require("../validation/n7-data.cjs");
const iso=(i)=>new Date(Date.UTC(2022,0,1+i)).toISOString().slice(0,10);
const at=d=>Date.parse(d+"T16:00:00Z");
const near=(a,b)=>assert(Math.abs(a-b)<1e-11);
function meta(changes={}) {
  return {id:"test",revision:"r1",benchmark:"B",zone:"America/New_York",currency:"USD",
    venues:["X"],from:iso(0),through:iso(599),
    entries:Array.from({length:600},(_,i)=>({date:iso(i),status:"open"})),...changes};
}
const cal=S.calendar(meta()),US=buildCalendar();
const feed=(symbol,bars,c=cal)=>({symbol,calendarId:c.id,venue:c.venues[0],currency:c.currency,sector:"IT",bars});
const make=(j=0)=>Array.from({length:600},(_,i)=>({
  date:iso(i),open:100+j+Math.sin(i/9),close:100+j+Math.sin(i/9+.4*j)}));
const A=make(1),B=make();
const panel=(a=A,b=B,end=520,c=cal,others=[])=>S.panel([feed("A",a,c),...others],feed("B",b,c),iso(end),c);
const without=(s,i)=>s.filter((_,k)=>k!==i);
const jan=US.sessions.filter(x=>x>="2024-01-02"&&x<"2024-01-13").map(date=>({date,open:100,close:100}));
const abc=jan.map((b,i)=>({...b,close:i===6?105:i===7?95:100}));
const demo=(a,b)=>S.panel([feed("ABC",a,US)],feed("SPY",b,US),"2024-01-13",US);
const result=d=>S.outcome(d,"ABC",d.days.indexOf("2024-01-02"),5,"2024-01-03");
const assertReview=(y,rx)=>{assert.equal(y.status,"review");assert.match(y.reason,rx);for(const k of ["net","excess","win","exitDate"])assert(!(k in y));};
test("Packet reproduction identifies silent loss in v1. Missing Jan 5 is unscored in v2",()=>{
  const d=n.panel([{symbol:"ABC",bars:abc}],without(jan,3),"2024-01-13");
  const bad=n.outcome(d.stocks[0].rows,d.market,0,5,"2024-01-03");
  assert.equal(bad.exitDate,"2024-01-11");near(bad.net,-.053);assert.equal(bad.win,false);
  const y=result(demo(abc,jan));
  assert.equal(y.entryDate,"2024-01-04");assert.equal(y.exitDate,"2024-01-10");near(y.net,.047);assert.equal(y.win,true);
  assertReview(result(demo(abc,without(jan,3))),/2024-01-05 SPY absent/);
});
test("Every missing position on one or both feeds, including origin, entry and exit, stays a slot",()=>{
  for(let i=0;i<=6;i++)for(const side of [1,2,3]){
    const y=result(demo(side&1?without(abc,i):abc,side&2?without(jan,i):jan));
    assertReview(y,new RegExp(jan[i].date+" "+["","ABC absent","SPY absent","ABC absent, SPY absent"][side]));
  }
});
test("Invalid, duplicate, conflicting, absent and unobserved opens remain distinguishable",()=>{
  const changed=(x)=>jan.map((b,i)=>i===2?{...b,...x}:b);
  for(const [rows,reason] of [[changed({open:0}),/invalid/],[changed({open:NaN}),/invalid/],
    [changed({openObserved:false}),/invalid/],[changed({low:110}),/invalid/],
    [jan.concat({...jan[2]}),/duplicate/],[jan.concat({...jan[2],close:120},jan[2]),/disputed/],
    [changed({disputed:true}),/disputed/],[without(jan,2),/absent/]])assertReview(result(demo(abc,rows)),reason);
});
test("Unordered data join by calendar, exclude same-day and future bars",()=>{
  const before=panel(),a=make(1),b=make();
  for(let i=520;i<600;i++){a[i].close=1;b[i].close=9;}
  const after=panel(a.reverse(),b.reverse());
  assert.deepEqual(S.forecast(before,10),S.forecast(after,10));
  assert.equal(S.forecast(after,10)[0].asOf,iso(519));
});
test("Closures and early closes are authoritative, a noisy peer cannot add a session",()=>{
  assert.equal(US.status["2021-07-05"],"closed");
  assert.equal(US.status["2023-07-03"],"early");
  const bars=US.sessions.filter(x=>x>="2023-06-26"&&x<"2023-07-13").map(date=>({date,open:100,close:100}));
  const bad={date:"2023-07-04",open:1,close:2};
  const d=S.panel([feed("A",bars,US),feed("PEER",[bad],US)],feed("SPY",[...bars,bad],US),"2023-07-13",US);
  assert.deepEqual(d.ref.offSession,[bad.date]);assert(!d.days.includes(bad.date));
  const y=S.outcome(d,"A",d.days.indexOf("2023-06-29"),5);
  assert.equal(y.entryDate,"2023-07-03");assert.equal(y.exitDate,"2023-07-10");near(y.net,-.003);
});
test("Explicit synthetic US and Canadian closures differ, currencies and venues cannot leak",()=>{
  const local=(i,c)=>S.calendar(meta({...c,entries:meta().entries.map((e,k)=>k===i?{...e,status:"closed"}:e)}));
  const ca=local(10,{id:"CA",currency:"CAD",venues:["XTSE"],zone:"America/Toronto"});
  const us=local(12,{id:"US"});
  const d=panel(A,B,50,ca,[feed("peer",A,us),{...feed("BAD",A,ca),currency:"USD"}]);
  const other=panel(A,B,50,us);
  assert(!d.days.includes(iso(10))&&other.days.includes(iso(10)));
  assert(!other.days.includes(iso(12))&&d.days.includes(iso(12)));
  assert.equal(d.stocks.length,1);assert.equal(d.rejected.length,2);
  assert.equal(S.outcome(d,"A",8,5).entryDate,iso(11));
  assert.equal(S.outcome(other,"A",8,5).entryDate,iso(10));
  assert.throws(()=>S.panel([],feed("B",B,ca),iso(50),us),/mismatch/);
});
test("Absent metadata, a gap, an unknown timezone and stale sources fail closed",()=>{
  assert.throws(()=>S.panel([],feed("B",B),iso(520)),/calendar/);
  assert.throws(()=>S.calendar(meta({entries:without(meta().entries,61)})),/gap/);
  assert.throws(()=>S.calendar(meta({zone:"Fake/Zone"})));
  assert.throws(()=>panel(A,B,601),/coverage/);
  assert.throws(()=>S.panel([],{...feed("B",B),stale:true},iso(520),cal),/Ineligible/);
  assert.throws(()=>S.panel([],feed("X",B),iso(520),cal),/benchmark/);
  assertReview(S.outcome({}, "A",0,5),/calendar/);
});
test("Irrelevant bad peer failures stay local",()=>{
  const bad=[feed("D",A),feed("D",A),feed("Z",A.concat(A[518])),{...feed("T",A),bars:null}];
  const d=panel(A,B,520,cal,bad);
  assert.deepEqual(d.rejected.map(x=>x.symbol),["D","D","T"]);
  assert.deepEqual(S.build(d,10).current.map(x=>x.symbol),["A"]);
  assert.equal(S.forecast(d,10,"A").length,1);
});
test("Scheduled history truncates to 520 before features. Gaps suppress invalid windows",()=>{
  const d=panel(A,without(B,100),590);
  assert.equal(d.days.length,520);assert.equal(d.days[0],iso(70));assert.equal(d.market[30],null);
  assert.equal(S.build(panel(A,without(B,456)),10).current.length,0);
  assert.equal(S.build(panel(A,without(B,455)),10).current.length,1);
  assert.equal(S.build(panel(without(A,505)),10).current.length,0);
  assert.equal(S.build(panel(without(A,519),without(B,519)),10).current.length,0);
});
test("All horizons keep anchor stride and exclude contested training labels",()=>{
  for(const h of n.horizons){
    const m=S.build(panel(),h),rows=m.own.get("A"),origin=519-h-1;
    assert.equal(rows[0].i,origin);
    assert(rows.every((r,k)=>r.i===origin-k*(h+2)));
    const x=S.build(panel(A,without(B,origin+2)),h);
    assert.equal(x.reviewed,1);assert.equal(x.own.get("A")[0].i,origin-h-2);
    const y=S.outcome(panel(),"A",origin,h,iso(origin+1));
    assert.equal(y.exitDate,iso(519));assert.equal(y.entryDate,iso(origin+2));
    near(y.net,A[519].close/A[origin+2].open-1-.003);near(y.excess,y.net-B[519].close/B[origin+2].open+1);
    assertReview(S.outcome(panel(),"A",origin,h,iso(origin+2)),/predates/);
  }
});
test("Direct panel and replay prefix have identical features, anchors, estimates and labels",()=>{
  const whole=S.timeline([feed("A",A)],feed("B",B),iso(600),cal);
  assert.throws(()=>S.build(whole,10),/window/);
  const live=panel(A,B,560),d=S.windowAt(whole,559);
  for(const h of n.horizons){
    assert.deepEqual(S.build(live,h),S.build(d,h));
    assert.deepEqual(S.forecast(live,h),S.forecast(d,h));
    assert.deepEqual(S.outcome(whole,"A",559,h),S.outcome(panel(A,B,600),"A",479,h));
  }
});
test("Prospective issuance freezes dates. Pending stays pending, due omissions review and final results stay final",()=>{
  for(const h of n.horizons){
    const f=S.forecast(panel(),h)[0],p=S.issue(f,at(iso(520)));
    assert(p);assert.equal(p.expected[2],iso(521));assert.equal(p.expected.at(-1),iso(520+h));
    assert.equal(S.issue(f,at(iso(521))),null);assert.equal(S.issue({...f},at(iso(520))),null);
    assert.equal(S.settle(p,panel(A,B,520+h)),p);
    const ok=S.settle(p,panel(A,B,521+h));
    assert.equal(ok.status,"settled");assert.equal(ok.version,S.version);assert.equal(ok.exitDate,p.expected.at(-1));
    assert.equal(S.settle(ok,panel()),ok);
    const bad=S.settle(p,panel(A,without(B,520+h),540+h));
    assertReview(bad,/absent/);assert.equal(S.settle(bad,panel(A,B,580)),bad);
    assert.equal(S.settle({...p,version:n.version},panel(A,B,580)).status,"pending");
  }
});
test("Revision, overnight gap, split and changed expected path are quarantined",()=>{
  const p=S.issue(S.forecast(panel(),5)[0],at(iso(520)));
  const edit=(i,patch)=>A.map((v,k)=>i===k?{...v,...patch}:v);
  assertReview(S.settle(p,panel(edit(519,{close:105}),B,550)),/Reference/);
  assertReview(S.settle(p,panel(edit(522,{open:200}),B,550)),/gap/);
  const split=A.map((b,i)=>({...b,adjClose:b.close*(i===523?.5:1)}));
  assertReview(S.settle(p,panel(split,B,550)),/Adjustment/);
  assertReview(S.settle(p,panel(A,B,550,S.calendar(meta({revision:"r2"})))),/revision/);
  const custom=meta();custom.entries[522].status="closed";
  assertReview(S.settle(p,panel(A,B,550,S.calendar(custom))),/path/);
  assertReview(S.settle({...p,cost:0},panel(A,B,550)),/Invalid/);
  assert.equal(S.settle(p,S.panel([],feed("B",B),iso(550),cal)),p);
});
test("No frozen prediction when calendar ends before T+h+1",()=>{
  const x=panel(A,B,596);
  assert.equal(S.issue(S.forecast(x,5)[0],at(iso(596))),null);
});
