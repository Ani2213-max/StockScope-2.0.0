"use strict";
const fs=require("node:fs"),path=require("node:path"),assert=require("node:assert/strict");
const sha=b=>require("node:crypto").createHash("sha256").update(b).digest("hex");
const S=require("../research/nexus7-sessions.js");
const metadata=require("./n7-us-calendar.json"), hash=require("./nexus7-inputs.json");
const manifest=require("./sources.json"), universe=require("./universe.json");
const read=name=>fs.readFileSync(path.resolve(__dirname,name));
function buildCalendar(){
  const entries=[...metadata.codes.join("")].map((code,i)=>({
    date:new Date(Date.parse(metadata.from)+86400000*i).toISOString().slice(0,10),
    status:({O:"open",C:"closed",E:"early"})[code]
  }));
  return S.calendar({...metadata,entries});
}
// Mirror the pinned provider formats and OHLC tolerance. Keep invalid dated entries.
function parse(t,dir){
  const file=fs.readFileSync(path.join(dir,t.symbol+".csv"));
  assert.equal(sha(file),hash[t.symbol],t.symbol+" full-file checksum mismatch");
  const set=new Set(),normalized=[],rows=[];
  for(const line of file.toString().split(/\r?\n/)){
    const p=line.split(",");
    let d=p[0],o,h,l,c,a;
    if(t.type==="spyRaw"){
      const v=d.split("/");
      if(v.length!==3)continue;
      d=[v[2],v[1].padStart(2,"0"),v[0].padStart(2,"0")].join("-");
      [c,o,h,l]=p.slice(1,5).map(Number);a=c;
    }else if(t.type==="spyAdj"){[c,h,l,o]=p.slice(1,5).map(Number);a=c;}
    else [o,h,l,c,a]=p.slice(1,6).map(Number);
    if(!/^\d{4}-\d\d-\d\d$/.test(d)||d<metadata.from||d>metadata.through)continue;
    assert.equal(new Date(d).toISOString().slice(0,10),d);
    assert(!set.has(d),t.symbol+" duplicate "+d); set.add(d);
    if(![o,h,l,c].every(x=>Number.isFinite(x)&&x>0)||h<Math.max(o,c,l)-1e-6||l>Math.min(o,c)+1e-6)
      o=c=a=NaN;
    if(!(Number.isFinite(a)&&a>0))a=NaN;
    if(d>="2013-01-01")normalized.push([d,o,c,a].join(","));
    rows.push({date:d,open:o,close:c,adj:a});
  }
  assert.equal(sha("Date,Open,Close,AdjClose\n"+normalized.join("\n")+"\n"),t.sha256,t.symbol+" normalized checksum mismatch");
  return rows.sort((a,b)=>a.date.localeCompare(b.date));
}
function load(dir=process.env.NEXUS_SOURCE_DIR||path.join(__dirname,"data/full")){
  const archived=require("./nexus7-results.json");
  for(const [file,key] of [["../research/nexus7.js","model"],["NEXUS7-PROTOCOL.md","protocol"],["nexus7-inputs.json","inputs"]])
    assert.equal(sha(read(file)),archived[key],file);
  const cal=buildCalendar(),raw=new Map();
  for(const t of manifest)if(t.status==="downloaded")raw.set(t.symbol,parse(t,dir));
  assert.equal(raw.size,Object.keys(hash).length);
  const a=new Set(raw.get("SPY").map(x=>x.date)),b=new Set(raw.get("SPY_ADJ").map(x=>x.date));
  const common=[...a].filter(x=>b.has(x)),differ=(x,y)=>[...x].filter(d=>!y.has(d));
  const independent=new Set(cal.sessions),shared=new Set(common);
  const detail={verified:raw.size,missing:universe.filter(([s])=>!raw.has(s)).map(x=>x[0]),
    rawOnly:differ(a,b),adjustedOnly:differ(b,a),expectedMissing:differ(independent,shared),
    unexpected:differ(shared,independent),agreementFrom2005:false,stocks:{}};
  const original=common.filter(x=>x>="2005-01-01");
  const scheduled=cal.sessions.filter(x=>x>="2005-01-01");
  detail.original=original.length;detail.scheduled=scheduled.length;
  detail.agreementFrom2005=JSON.stringify(original)===JSON.stringify(scheduled);
  for(const [symbol,bars] of raw){
    const set=new Set(bars.map(x=>x.date)),first=bars[0]?.date,last=bars.at(-1)?.date;
    detail.stocks[symbol]={first,last,offSession:differ(set,independent),
      missingAfterFirst:cal.sessions.filter(d=>d>=first&&!set.has(d)),
      invalid:bars.filter(b=>!Number.isFinite(b.open+b.close)).map(b=>b.date),
      invalidAdjusted:bars.filter(b=>!Number.isFinite(b.adj)).map(b=>b.date)};
  }
  function frame(adjusted) {
    const mk=(symbol,sector,bars)=>({symbol,sector,bars,calendarId:cal.id,
      venue:symbol==="SPY"?"ARCX":"US-equities",currency:"USD"});
    const stocks=universe.filter(([symbol])=>raw.has(symbol)).map(([symbol,,sector])=>
      mk(symbol,sector,raw.get(symbol).map(x=>({date:x.date,open:adjusted?x.open*(x.adj/x.close):x.open,
        close:adjusted?x.adj:x.close}))));
    const benchmark=mk("SPY",null,raw.get(adjusted?"SPY_ADJ":"SPY"));
    const d=S.timeline(stocks,benchmark,"2024-03-09",cal);
    assert.equal(d.rejected.length,0);
    // Equality proof for the three frozen windows. Assert every OHLC field N7 consumes.
    // Do not silently continue if the historical sources or calendar change.
    assert(detail.agreementFrom2005,"Calendar differs. Stop the parity experiment and trace changes.");
    for(const f of [benchmark,...stocks]){
      const expected=new Map(f.bars.map(x=>[x.date,x]));
      const rows=f===benchmark?d.market:d.stocks.find(s=>s.symbol===f.symbol).rows;
      for(let k=d.days.length-original.length;k<d.days.length;k++){
        const bar=expected.get(d.days[k]),row=rows[k];
        if(!bar||!(bar.open>0&&bar.close>0))assert.equal(row,null);
        else assert(row&&row.date===bar.date&&row.open===bar.open&&row.close===bar.close);
      }
    }
    return d;
  }
  return {detail,frame};
}
module.exports={load,buildCalendar,sha};
if(require.main===module) {
  const x=load(); x.frame(false); x.frame(true);
  console.log(JSON.stringify(x.detail,null,2));
}
