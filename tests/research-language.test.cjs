'use strict';
const test=require("node:test"), assert=require("node:assert/strict");
const fs=require("node:fs"),path=require("node:path"),vm=require("node:vm");
const read=n=>fs.readFileSync(path.join(__dirname,"..",n),"utf8");
const html=read("docs/index.html"),source=html.split("<script>")[1].split("/* --- Init --- */")[0];
const now=Date.parse("2026-12-30T23:00:00Z");
// The archive is embedded separately after the first UI script.
const N8_ARCHIVE=JSON.parse(html.split('const N8_ARCHIVE=')[1].split(';\n')[0]);
const env={N8_ARCHIVE,document:{getElementById:()=>({addEventListener(){},querySelectorAll(){return[];}})},
  localStorage:{getItem(){return null;},setItem(){}},URL,AbortController,setTimeout,clearTimeout,
  Date:class extends Date{constructor(...args){super(...(args.length?args:[now]));}static now(){return now;}}};
vm.runInNewContext(source+"\nglobalThis.x={nxAuthority,analyse,researchSummary,researchTitle,priceContext,sourceNote,forecastAccess,scoreNews,annualFundamentals,linkedComposite,ultronAnswer};\n}",env);
const x=env.x;
// Synthetic history. No live feed or saved user data is required.
function sample(symbol="SERV.V"){
  const bars=Array.from({length:210},(_,n)=>{
    const close=n===209?2.67:n>=204?2.63:2+n*.003;
    return {date:new Date(now-(210-n)*86400000).toISOString().slice(0,10),open:close,high:close+.04,low:close-.03,close,volume:n>=205?290:1000};
  });
  const r=x.analyse(bars,{symbol});
  r.linked={coverage:0,composite:null,components:[]};
  r.authority=x.nxAuthority({symbol,bars:bars.length,coverage:0,linkedScore:null,legacyScore:r.score});
  return r;
}
test("a TSXV research card separates market history and source coverage",()=>{
  const r=sample(),s=x.researchSummary(r);
  assert.equal(r.authority.verdict,"INSUFFICIENT EVIDENCE");
  assert.equal(r.authority.execution,"BLOCKED");
  assert.equal(s.split("Not enough information").length,2);
  assert.match(s,/16% coverage/);assert.match(s,/0%/);assert.ok(s.includes(r.score+"/100"));
  assert.match(s,/Price rose 1\.5% over 5 trading days/);assert.match(s,/29% of the previous 20-day average/);
  assert.doesNotMatch(s,/sellers in control|buyers stepping in|attainable|Good \(|BUY NOW/i);
  assert.ok(x.ultronAnswer(r,"Explain simply").includes("does not mean a "+r.score+"% chance"));
});
test("volume reports what was measured and omits unavailable comparisons",()=>{
  assert.equal(x.priceContext({ind:{dir5:-.04,relVol5:1.4}}),"Price fell 4.0% over 5 trading days. Volume averaged 140% of the previous 20-day average.");
  assert.equal(x.priceContext({ind:{dir5:0,relVol5:null}}),"Price was nearly flat over 5 trading days.");
  assert.equal(x.priceContext({}),"");
});
test("Canadian stock research tiers remain 16 and 28, distinct from ETF and US tiers",()=>{
  for(const [symbol,etf,lo,hi] of [["SERV.V",false,16,28],["RY.TO",false,16,28],["XIU.TO",true,40,70],["SERV",false,40,70]]){
    for(const [cov,expected] of [[0,"INSUFFICIENT"],[lo-1,"INSUFFICIENT"],[lo,"THIN"],[hi-1,"THIN"],[hi,"ELIGIBLE"],[100,"ELIGIBLE"]]){
      const r=x.nxAuthority({symbol,etf,coverage:cov,linkedScore:cov?81:null,bars:200});
      assert.equal(r.minimumCoverage,lo);assert.equal(r.watchCoverage,hi);
      assert.equal(r.research,expected);assert.equal(r.execution,"BLOCKED");
    }
  }
  const ref=x.nxAuthority({symbol:"ABC.V",coverage:55,linkedScore:70});
  assert.equal(ref.coverage,55);
  assert.equal(ref.execution,"BLOCKED");
});
test("not checked, offline and blocked results never masquerade as a scored zero",()=>{
  const r=sample();r.linked=null;
  r.authority=x.nxAuthority({symbol:r.symbol,bars:220});
  assert.match(x.researchSummary(r),/Checking sources/);
  assert.doesNotMatch(x.researchSummary(r),/>0%<\/strong>/);
  r.imported=true;assert.match(x.researchSummary(r),/Offline import/);
  r.imported=false;r.authority=x.nxAuthority({symbol:r.symbol,stale:true});
  assert.match(x.researchSummary(r),/Stale\/snapshot prices/);
  assert.equal(r.authority.execution,"BLOCKED");
});
test("news at the fourteen-day boundary is background, never scored, and links are safe",()=>{
  const r=sample(),story={title:"Financing <img onerror=foo>",date:new Date(now-14*86400000).toISOString(),
    context:true,url:"https://example.org/report",link:"https://example.org/report",source:"Example"};
  const news={key:"news",score:null,evidence:[story]};r.linked.components=[news];
  assert.equal(x.scoreNews([story],now).score,null);
  assert.match(x.sourceNote(r),/Older news/);assert.match(x.sourceNote(r),/&lt;img/);
  assert.doesNotMatch(x.sourceNote(r),/<img/);
  assert.equal(x.linkedComposite(r.linked.components).coverage,0);
  for(const url of ["javascript:bad","https://user@example.org/","data:text/html,abc"]){
    news.evidence=[{...story,url}];assert.equal(x.sourceNote(r),"");
  }
  for(const age of [13,91,-1]){
    news.evidence=[{...story,date:new Date(now-age*86400000).toISOString()}];assert.equal(x.sourceNote(r),"");
  }
  news.evidence=[story];news.score=50;assert.equal(x.sourceNote(r),"");
});
test("missing prior-year revenue is identified without assigning a neutral score",()=>{
  const listing={url:"https://example.org/"},profile={company:"Example",years:[{year:"2024",revenue:null},{year:"2025",revenue:50,earnings:2}]};
  const c=x.annualFundamentals(listing,profile);
  assert.equal(c.score,null);assert.match(c.status,/Revenue for 2024 is missing/);
  assert.equal(x.linkedComposite([c]).coverage,0);
  profile.years[0].revenue=40;
  assert.equal(x.annualFundamentals(listing,profile).score,68);
});
test("research-only listings lead to Scan, eligible listings to Forecast",()=>{
  assert.match(x.forecastAccess("SERV.V"),/10 Canadian stocks/);
  assert.match(x.forecastAccess("SERV.V"),/Find SERV.V in Scan/);
  assert.match(x.forecastAccess("RY.TO"),/forecast for RY.TO/);
  assert.match(x.forecastAccess("NVDA"),/forecast for NVDA/);
});
