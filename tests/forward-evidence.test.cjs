const {test}=require("node:test"),assert=require("node:assert/strict"),fs=require("node:fs"),vm=require("node:vm"),path=require("node:path");
const root=path.join(__dirname,".."),html=fs.readFileSync(path.join(root,"docs/index.html"),"utf8");
const core=fs.readFileSync(path.join(root,"research/forecast-v1.js"),"utf8").trim();
assert.ok(html.includes(core),"tested source embedded identically");
const ctx={};vm.runInNewContext(core+"\nglobalThis.a={fwDay,fwCalendarDay,fwBars,fwSeries,fwOutcome,fwState,fwHistorical,fwEstimate,fwMetrics,fwForecast,fwRecord,fwSettle,fwInsiderEvent,fwRecordEvent};",ctx);
const a=ctx.a;
const stamp=Date.parse("2026-01-01T12:00:00Z");
function bars(n=450,slope=.03){return Array.from({length:n},(_,i)=>{const close=100+i*slope+2*Math.sin(i/5);return{date:new Date(stamp+i*86400000).toISOString().slice(0,10),open:close-.1,close};});}
function fixture(){const s=bars(),b=bars(450,.01),before=s.at(-1).date;return{s,b,before,f:a.fwForecast(s,b,before)};}
test("excludes incomplete/future session and aligns benchmark dates",()=>{const {s,b,before,f}=fixture();assert.equal(f.asOf,s.at(-2).date);assert.equal(a.fwSeries(s,b,before).length,s.length-1);});
test("rejects duplicate, invalid and fabricated open rows",()=>{const s=bars(6);s[1].openObserved=false;s[2].open=0;const x=a.fwBars([...s,s[3]],"2029-01-01");assert.equal(x.get(s[1].date),null);assert.equal(x.get(s[2].date),null);assert.equal(x.get(s[3].date),null);});
test("fixed lag and horizon, cost and same benchmark calendar",()=>{const s=bars(90,.2),b=bars(90,.05),r=a.fwSeries(s,b),o=a.fwOutcome(r,63);assert.equal(o.status,"settled");assert.equal(o.entryDate,s[65].date);assert.equal(o.exitDate,s[74].date);assert.ok(Math.abs(o.excess-(s[74].close/s[65].open-b[74].close/b[65].open-.003))<1e-10);});
test("no backdated fill, unknown bar cannot become fill",()=>{const s=bars(90),b=bars(90),r=a.fwSeries(s,b);assert.equal(a.fwOutcome(r,63,s[65].date).status,"unscorable");s[68].openObserved=false;assert.equal(a.fwOutcome(a.fwSeries(s,b),63).status,"unscorable");});
test("large overnight jump goes to review, not a conveniently omitted win",()=>{const s=bars(90),b=bars(90);s[69].open*=.5;const o=a.fwOutcome(a.fwSeries(s,b),63);assert.equal(o.status,"review");assert.equal(typeof o.excess,"number");});
test("later prices cannot alter prior observations/forecast",()=>{const {s,b,before,f}=fixture();s.at(-1).close=999999;assert.deepEqual(a.fwForecast(s,b,before),f);const h=a.fwHistorical(a.fwSeries(s,b,before));for(let i=1;i<h.past.length;i++)assert.ok(h.past[i].asOf>h.past[i-1].exitDate);});
test("one pending record per symbol, different symbols independent",()=>{const {f,before}=fixture(),now=Date.parse(before+"T17:00:00Z"),p=a.fwRecord([],f,"ABC","SPY",now);assert.ok(p);assert.equal(a.fwRecord([p],f,"ABC","SPY",now),null);assert.ok(a.fwRecord([p],f,"XYZ","SPY",now));assert.equal(a.fwRecord([],f,"ABC","SPY",Date.parse(f.asOf+"T15:00:00Z")),null);});
test("observation settles only when maturity exists and never rewrites settled result",()=>{const s=bars(500),b=bars(500),before=s[450].date,f=a.fwForecast(s,b,before),p=a.fwRecord([],f,"ABC","SPY",Date.parse(before+"T17:00:00Z"));assert.ok(p);assert.equal(a.fwSettle(p,s,b,s[453].date).status,"pending");const x=a.fwSettle(p,s,b,s[470].date);assert.equal(x.status,"settled");assert.equal(a.fwSettle(x,s,b,s[480].date),x);});
test("invalid coverage and arbitrary legacy BUY NOW cannot produce executable verdict",()=>{const c={};const script=html.split("<script>")[1].split("/* ================= App state")[0];vm.runInNewContext(script+"\nglobalThis.auth=nxAuthority;",c);
const base={symbol:"AAPL",legacyCode:"BUY_NOW",legacyScore:99,coverage:100,linkedScore:99,bars:300,cash:9999,shares:50,planValid:true,inZone:true};assert.equal(c.auth(base).execution,"BLOCKED");assert.match(c.auth(base).reasons.join(" "),/No prospectively validated/);assert.equal(c.auth({...base,coverage:101}).verdict,"NO QUALIFYING OPPORTUNITY");});
const now=Date.parse("2026-12-27T18:00:00Z");
function filing(owner,idx,ad="A",day="2026-12-22"){return {owner,date:day,url:"https://www.sec.gov/Archives/edgar/data/123/00000001232600000"+idx+"/0000000123-26-00000"+idx+"-index.html",txns:[{date:day,code:"P",ad,shares:100,price:10}]};}
test("direct Form 4 distinct buyers only; incomplete third party never qualifies",()=>{const x=filing("Owner A",1),y=filing("Owner B",2);assert.equal(a.fwInsiderEvent([x,y],"SEC Form 4",2,now).status,"cluster");assert.equal(a.fwInsiderEvent([x,y],"Finviz matched to SEC Form 4",2,now).status,"unavailable");assert.equal(a.fwInsiderEvent([x,filing(" owner a ",2)],"SEC Form 4",2,now).status,"no-cluster-observed");assert.equal(a.fwInsiderEvent([x,filing("Owner B",2,"D")],"SEC Form 4",2,now).status,"no-cluster-observed");assert.equal(a.fwInsiderEvent([x,filing("Owner C",3,"A","2026-12-28")],"SEC Form 4",2,now).status,"unavailable");});
test("incomplete samples abstain; verified zero filings is a control, not negative signal",()=>{assert.equal(a.fwInsiderEvent([],"SEC Form 4",2,now).status,"unavailable");assert.equal(a.fwInsiderEvent([],"",0,now).status,"no-cluster-observed");});
test("event observation never fabricates probability or uses future evidence",()=>{const f={available:true,asOf:"2026-12-24",reference:100};const e=a.fwInsiderEvent([filing("Owner A",1),filing("Owner B",2)],"SEC Form 4",2,now);const p=a.fwRecordEvent([],f,e,"ABC","SPY",now);assert.equal(p.selected,true);assert.equal(p.probability,undefined);assert.equal(a.fwRecordEvent([p],f,e,"ABC","SPY",now),null);assert.equal(a.fwRecordEvent([],f,{...e,observedAt:now+1},"ABC","SPY",now),null);});
test("browser app integration: forecast panel and ledger render frozen real-path fixture, no network or personal data",()=>{
 const script=html.split("<script>")[1].split("/* --- Init --- */")[0],db=new Map(),nodes={};
 const now=Date.parse("2026-12-27T18:00:00Z"),DateMock=class extends Date{static now(){return now;}};
 const env={document:{getElementById:id=>nodes[id]??={addEventListener(){},querySelectorAll(){return[];}}},navigator:{onLine:true},window:{},location:{hash:""},
  localStorage:{getItem:k=>db.get(k),setItem:(k,v)=>db.set(k,v)},URL,AbortController,Date:DateMock,setTimeout,clearTimeout,
  requestAnimationFrame:()=>1,cancelAnimationFrame:()=>{}};
 vm.runInNewContext(script+"\nglobalThis.testApp={fwAttach,fwResearchHtml,fwLedgerHtml,fwLedger};\n}",env);
 const series=Array.from({length:520},(_,i)=>{const c=100+i*.03+Math.sin(i/7);return{date:new Date(now-(520-i)*86400000).toISOString().slice(0,10),open:c-.1,close:c,high:c+1,low:c-1,volume:1000};});
 const r={symbol:"AAPL",barsData:series,benchBars:series,source:"Synthetic test fixture",stale:false};
 env.testApp.fwAttach(r);assert.equal(env.testApp.fwLedger().length,1);assert.match(env.testApp.fwResearchHtml(r),/No validated directional forecast/);
 assert.match(env.testApp.fwLedgerHtml(),/1 \/ 2000/);env.testApp.fwAttach(r);assert.equal(env.testApp.fwLedger().length,1);
 env.testApp.fwAttach({...r,symbol:"OTHER",imported:true});assert.equal(env.testApp.fwLedger().length,1);
 env.testApp.fwAttach({...r,symbol:"OTHER",stale:true});assert.equal(env.testApp.fwLedger().length,1);
});

test("data/ledger safeguards preserve original price units and refuse mismatched sessions",()=>{
 const now=Date.parse("2026-12-27T18:00:00Z"),DateMock=class extends Date{static now(){return now;}};
 const env={Date:DateMock,recentHistory:()=>true,nxIsCA:()=>false,curOf:()=>"USD"};
 vm.runInNewContext(fs.readFileSync(path.join(root,"research/forecast-v1.js"),"utf8")+"\n"+fs.readFileSync(path.join(root,"research/app-forward.js"),"utf8")+"\nglobalThis.guard={fwDataState,fwGuardedSettle,fwAdjustedSeries,fwCalibration};",env);
 const g=env.guard,stock=[{date:"2026-12-24",open:100,high:103,low:98,close:102,adjClose:51,volume:200}],bench=stock.map(b=>({...b}));
 const r={symbol:"AAPL",barsData:stock,benchBars:bench};
 assert.equal(g.fwDataState(r),null);
 assert.match(g.fwDataState({...r,benchBars:[{...bench[0],date:"2026-12-23"}]}),/do not match/);
 assert.match(g.fwDataState({...r,stale:true}),/stale/);
 const adj=g.fwAdjustedSeries(stock);assert.equal(adj[0].open,50);assert.equal(adj[0].close,51);assert.equal(adj[0].volume,200);assert.equal(stock[0].close,102);
 assert.equal(g.fwAdjustedSeries([...stock,{...stock[0],adjClose:null}]),null);
 assert.equal(g.fwAdjustedSeries([{...stock[0],openObserved:false}]),null);
 const p={status:"pending",asOf:"2026-12-24",reference:204,benchmarkReference:102,version:"forward-v1"};
 assert.equal(g.fwGuardedSettle(p,r,"2026-12-27").status,"review");
 const done={...p,status:"settled"};assert.equal(g.fwGuardedSettle(done,r,"2026-12-27"),done);
 const cal=g.fwCalibration([{version:"forward-v1",status:"settled",selected:true,win:false,probability:.65,asOf:p.asOf},{version:"forward-v1",status:"pending",selected:true,probability:.90}]);
 assert.equal(cal.n,1);assert.equal(cal.dates,1);assert.equal(cal.estimated,.65);assert.equal(cal.observed,0);
});

test("provider adjustment-factor change quarantines an otherwise mature paper observation",()=>{
 const env={};
 vm.runInNewContext(fs.readFileSync(path.join(root,"research/forecast-v1.js"),"utf8")+"\n"+fs.readFileSync(path.join(root,"research/app-forward.js"),"utf8")+"\nglobalThis.settle=fwGuardedSettle;",env);
 const stock=Array.from({length:20},(_,i)=>({date:"2026-12-"+String(i+1).padStart(2,"0"),open:100,close:100,adjClose:i<5?95:100,high:101,low:99,volume:100}));
 const bench=stock.map(x=>({...x,adjClose:100}));
 const p={status:"pending",version:"forward-v1",asOf:stock[0].date,issuedDay:stock[0].date,reference:100,benchmarkReference:100};
 const q=env.settle(p,{barsData:stock,benchBars:bench},"2026-12-21");
 assert.equal(q.status,"review");assert.match(q.reason,/adjusted factor/);
 const normal=stock.map(x=>({...x,adjClose:100}));
 assert.equal(env.settle(p,{barsData:normal,benchBars:bench},"2026-12-21").status,"settled");
});

test("GENESIS public scanner places NEXUS research watch above blocked higher coverage",()=>{
 const script=html.split("<script>")[1].split("/* --- Init --- */")[0],db=new Map();
 const env={localStorage:{getItem:k=>db.get(k),setItem:(k,v)=>db.set(k,v)},document:{getElementById:()=>null},
  navigator:{onLine:true},window:{},location:{hash:""},setTimeout,clearTimeout,URL,AbortController};
 vm.runInNewContext(script+"\nglobalThis.rank={genAuthoritativeScan,nxAuthority};\n}",env);
 const {genAuthoritativeScan,nxAuthority}=env.rank;
 const bad={symbol:"ZZZ",coverage:100,linkedScore:99,bars:520,stale:true},good={symbol:"AAA",coverage:70,linkedScore:60,bars:520};
 const rows=[{...bad,authority:nxAuthority(bad)},{...good,authority:nxAuthority(good)},{...good,authority:nxAuthority(good)}];
 const scan=genAuthoritativeScan(rows);
 assert.equal(scan.ranked.length,2);assert.equal(scan.ranked[0].symbol,"AAA");
 assert.equal(scan.qualifying.length,0);
});
