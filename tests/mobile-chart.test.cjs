const {test}=require("node:test"),assert=require("node:assert/strict"),fs=require("node:fs"),vm=require("node:vm"),path=require("node:path");
const root=path.join(__dirname,".."),html=fs.readFileSync(path.join(root,"docs/index.html"),"utf8");
const i=html.indexOf("function nxHistoryRows("),j=html.indexOf("/* Evidence cache",i);
const ctx={fwDay:d=>/^\d{4}-\d{2}-\d{2}$/.test(d)&&Number.isFinite(Date.parse(d))&&new Date(d).toISOString().slice(0,10)===d,
 curOf:s=>s.endsWith(".TO")?"CAD":"USD",money:(n,c)=>(c==="CAD"?"C$":"US$")+n.toFixed(2),esc:s=>String(s).replaceAll("&","&amp;").replaceAll("<","&lt;").replaceAll(">","&gt;").replaceAll('"',"&quot;")};
vm.runInNewContext(html.slice(i,j)+"\nglobalThis.chart={nxHistoryRows,nxHistoryPlot,nxPlanSvg};",ctx);
const {nxHistoryRows,nxHistoryPlot,nxPlanSvg}=ctx.chart;
const fixture={symbol:"TEST.TO",price:75.25,plan:{zoneLow:74.26,zoneHigh:75.25,target1:81.84,target2:86.79,stop:71.95},
source:"Synthetic chart fixture",barsData:Array.from({length:75},(_,i)=>{const c=72+i*.043+Math.sin(i/5)*1.75;return{date:new Date(Date.UTC(2026,8,1+i)).toISOString().slice(0,10),open:c+Math.sin(i)*.6,high:c+1,low:c-1,close:c};})};
test("plan chart renders actual OHLC bars and full CAD labels outside plot; entry and last can share a value",()=>{
 const h=nxPlanSvg(fixture),svg=h.slice(h.indexOf("<svg"),h.indexOf("</svg>"));
 assert.equal((svg.match(/class="history-candle"/g)||[]).length,42);
 assert.match(svg,/viewBox="0 0 320 242"/);
 assert.doesNotMatch(svg,/Entry zone|Invalidation|Target 1|Target 2|Last research close/);
 for(const text of ["C$75.25","C$74.26","C$71.95","C$81.84","C$86.79"])assert.ok(h.slice(h.indexOf("</svg>")).includes(text));
 assert.match(h,/observed daily sessions/);assert.doesNotMatch(h,/NaN|Infinity/);
});
test("zero history never fabricates candles or shows levels as a price chart",()=>{
 const h=nxPlanSvg({...fixture,barsData:[]});
 assert.match(h,/Daily price history unavailable/);assert.doesNotMatch(h,/<svg|history-candle/);
});
test("invalid OHLC, invalid dates, duplicate sessions rejected; sorting and requested range honored",()=>{
 const rows=fixture.barsData.slice(0,6),b=rows[4],bad={...rows[3],high:1};
 const r={...fixture,barsData:[rows[5],rows[0],rows[2],bad,b,b,{...rows[1],date:"2026-02-30"}]};
 const result=nxHistoryRows(r,2);
 assert.deepEqual(Array.from(result,x=>x.date),[rows[2].date,rows[5].date]);
});
test("constant prices, incomplete plan and stale history render with finite geometry",()=>{
 const barsData=fixture.barsData.map(b=>({...b,open:1,close:1,high:1,low:1}));
 const h=nxPlanSvg({...fixture,barsData,plan:{stop:NaN},price:1,stale:true});
 assert.match(h,/Saved history · stale/);assert.match(h,/Unavailable/);assert.doesNotMatch(h,/NaN|Infinity/);
 for(const m of h.matchAll(/\b(?:x|y|x1|x2|y1|y2)="([\d.]+)"/g))assert.ok(Number(m[1])>=0&&Number(m[1])<=320);
});
test("daily fallback is a responsive SVG; chart displays without canvas or interactive library",()=>{
 assert.match(html,/<div hidden id="mpFallback"/);
 assert.match(html,/fallback\.innerHTML=nxHistoryPlot\(result,\+range,false\)/);
 const h=nxHistoryPlot(fixture,21,false);
 assert.equal((h.match(/class="history-candle"/g)||[]).length,21);assert.doesNotMatch(h,/stroke-dasharray/);
 assert.match(html,/\.history-plot\{display:block;width:100%;height:auto/);
 assert.match(html,/\.plan-levels li\{display:grid;grid-template-columns:14px minmax\(0,1fr\) minmax\(0,auto\)/);
 assert.equal(fs.readFileSync(path.join(root,"StockScope-Safari.html"),"utf8"),html);
});
if(process.env.RENDER_CHART){
 const raw=nxPlanSvg(fixture),svg=raw.match(/<svg[\s\S]+?<\/svg>/)[0].replaceAll('var(--mint)','#3DDC97').replaceAll('var(--coral)','#FF817A').replaceAll('var(--amber)','#E6B35A').replaceAll('var(--line)','#293932').replaceAll('var(--muted)','#AABCB4').replace('<svg ','<svg xmlns="http://www.w3.org/2000/svg" style="background:#090E0D" ');
 fs.writeFileSync("/tmp/stockscope-chart.svg",svg);
}
