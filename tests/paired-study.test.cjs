const {test}=require("node:test"),assert=require("node:assert/strict"),fs=require("node:fs"),vm=require("node:vm"),path=require("node:path");
const root=path.join(__dirname,".."),read=f=>fs.readFileSync(path.join(root,f),"utf8"),core=read("research/forecast-v1.js"),study=read("research/paired-study-v1.js");
const ctx={};vm.runInNewContext(core+"\n"+study+"\n"+read("research/app-forward.js")+"\nglobalThis.api={FW_STUDY_ID,FW_STUDY_US,fwStudyTag,fwPairedStudy,fwPendingBatch};",ctx);
const a=ctx.api,day=(i)=>new Date(Date.UTC(2027,0,1+i)).toISOString().slice(0,10);
function pair(symbol,i,cluster,excess,state="relative-leading"){
 const signal=day(i),issued=day(i+1),issuedAt=Date.parse(issued+"T16:00:00Z"),entry=day(i+2),exit=day(i+11),common={symbol,benchmark:"SPY",asOf:signal,issuedDay:issued,issuedAt,entryDate:entry,exitDate:exit,excess,bench:.01,status:"settled",study:a.FW_STUDY_ID};
 return [{...common,id:"forward-v1:"+symbol+":"+signal,version:"forward-v1",state,selected:false},
 {...common,id:"form4-cluster-v1:"+symbol+":"+signal,version:"form4-cluster-v1",selected:cluster,event:{status:cluster?"cluster":"no-cluster-observed",observedAt:issuedAt-1000}}];
}
test("prospective universe frozen; pure engine and actual public app embed identical study",()=>{
 const symbols=JSON.parse(read("validation/universe.json")).map(x=>x[0]);
 assert.deepEqual([...a.FW_STUDY_US],symbols);assert.equal(a.fwStudyTag("AAPL","SPY"),a.FW_STUDY_ID);
 assert.equal(a.fwStudyTag("XIU.TO","SPY"),null);assert.equal(a.fwStudyTag("AAPL","XIU.TO"),null);
 assert.ok(read("docs/index.html").includes(study.trim()));assert.ok(read("docs/index.html").includes(core.trim()));
});
test("no backfill, no fabricated control, same date and same price state required",()=>{
 const old=pair("AAPL",0,true,.2).map(p=>({...p,study:null})),p=pair("AAPL",12,true,.02),q=pair("MSFT",12,false,.01,"relative-lagging"),r=pair("AMZN",12,false,.015);
 const m=a.fwPairedStudy([...old,...p,...q,r[0]]);
 assert.equal(m.enrolled,5);assert.equal(m.paired,2);assert.equal(m.unmatched,1);assert.equal(m.comparableDates,0);assert.equal(m.difference,null);
});
test("non-overlap, complete-case maturity, and minimum date gate",()=>{
 const rows=[];
 for(let d=0;d<30;d++){rows.push(...pair("AAPL",d*12,true,.02),...pair("MSFT",d*12,false,.01));}
 // Overlaps with the earliest observation; not an extra window.
 rows.push(...pair("NVDA",1,true,.90),...pair("AMZN",1,false,.0));
 const m=a.fwPairedStudy(rows);assert.equal(m.comparableDates,31);assert.equal(m.nonOverlappingWindows,30);assert.ok(Math.abs(m.difference-.01)<1e-12);
 assert.equal(a.fwPairedStudy(rows.slice(0,29*4)).difference,null);
});
test("mismatched fills, pending, duplicate and post-issuance event all refuse scoring",()=>{
 const bad=pair("AAPL",0,true,.02);bad[1].excess=.03;
 const pending=pair("MSFT",0,false,.01);pending[1].status="pending";
 const future=pair("AMZN",0,false,.01);future[1].event.observedAt=future[1].issuedAt+1000;
 const dup=pair("NVDA",0,false,.01);
 const m=a.fwPairedStudy([...bad,...pending,...future,...dup,dup[1]]);
 assert.equal(m.paired,0);assert.equal(m.pending,1);assert.equal(m.review,2);assert.equal(m.unmatched,1);
});
test("pending refresh rotates through all symbols rather than retrying the first eight forever",()=>{
 const rows=Array.from({length:12},(_,i)=>({symbol:"X"+String(i).padStart(2,"0"),status:"pending"}));
 rows.push({symbol:"X02",status:"pending"},{symbol:"Z",status:"settled"});
 const one=a.fwPendingBatch(rows,""),two=a.fwPendingBatch(rows,one.next);
 assert.equal(one.symbols.length,8);assert.equal(new Set([...one.symbols,...two.symbols]).size,12);
});
