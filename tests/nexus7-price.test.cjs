const {test}=require("node:test"), assert=require("node:assert/strict");
const fs=require("node:fs"), path=require("node:path"), vm=require("node:vm");
const read=file=>fs.readFileSync(path.join(__dirname,"..",file),"utf8");
const html=read("docs/index.html"), N7=require("../research/nexus7.js");
const context={N7};
const helpers=["fwDay","esc","fmt","pct","curOf","isCanadian"].map(name=>
  html.split("\n").find(s=>s.startsWith("function "+name+"("))).join("\n");
vm.runInNewContext(helpers+"\n"+read("research/nexus7-ui.js"),context);
const {n7PriceSeries:series,n7PriceChart:draw,n7BindPriceChart:bind}=context;
const day=i=>new Date(Date.UTC(2024,0,1+i)).toISOString().slice(0,10);
function example(symbol="AAPL",price=100) {
  const rows=Array.from({length:40},(_,i)=>({date:day(i),close:i>33?999:price,open:price}));
  const data={days:rows.map(b=>b.date),stocks:[{symbol,rows}]};
  const forecasts=N7.horizons.map(h=>({symbol,asOf:day(33),reference:price,mode:"single",h,
    net:{q:[-.053,.017,.097]},excess:{q:[-.73,-.23,.02]}}));
  return {data,forecasts};
}
test("price forecast uses the stock, adds the cost back once and stops at the observed close",()=>{
  const {data,forecasts}=example(),original=JSON.stringify({data,forecasts});
  for (const f of forecasts) {
    const plot=series(f,forecasts,data);
    assert.equal(plot.closes.at(-1).date,day(33));
    assert(plot.closes.every(b=>b.price===100 && b.t<=0));
    assert.deepEqual(Array.from(plot.estimates,a=>a.h),N7.horizons.filter(h=>h<=f.h));
    for (const a of plot.estimates) {
      assert.equal(a.t,a.h+1);
      assert.deepEqual(Array.from(a.levels,v=>v.toFixed(2)),["95.00","102.00","110.00"]);
    }
    const h=draw(f,forecasts,data);
    assert.match(h,/Last close US\$100\.00/);
    assert.match(h,/\+2\.00% vs close/);
    assert.match(h,/10th percentile US\$95\.00, median US\$102\.00, 90th percentile US\$110\.00/);
    assert.equal((h.match(/data-n7-day=/g)||[]).length,plot.estimates.length);
    assert.doesNotMatch(h,/999\.00|NaN|Infinity|undefined/);
  }
  assert.equal(JSON.stringify({data,forecasts}),original);
});
test("only matching checkpoints are connected and unavailable history never draws a false price",()=>{
  const {data,forecasts}=example(),[a,b,f]=forecasts;
  for (const mismatch of [{symbol:"RY.TO"},{reference:75},{asOf:day(31)},{mode:"pooled"}]) {
    const p=series(f,[{...a,...mismatch},f],data);
    assert.deepEqual(Array.from(p.estimates,z=>z.h),[21]);
  }
  for(const q of [null,[0,0],[1,0,2],[0,NaN,1],[-2,.01,.02]]) {
    assert.doesNotMatch(draw({...b,net:{q}},forecasts,data),/<svg/);
  }
  assert.equal(series(f,forecasts,{...data,stocks:[]}),null);
  data.stocks[0].rows[33].close=80;
  assert.equal(series(f,forecasts,data),null);
  data.stocks[0].rows[33].close=100;
  data.stocks[0].rows[28]=null;
  assert.doesNotMatch(draw(f,forecasts,data),/<svg/);
});
test("CAD, USD, sub-dollar, falling, and flat scenarios have readable labels and finite geometry",()=>{
  for (const [symbol,price,shown] of [["RY.TO",120,"C$120.00"],["ABC.V",.052,"C$0.0520"],["ETF-U.TO",8888,"US$8,888.00"]]) {
    const {data,forecasts}=example(symbol,price);
    for (const a of forecasts) a.net.q=Array(3).fill(-N7.cost);
    const h=draw(forecasts[2],forecasts,data);
    assert(h.includes(shown));
    assert.doesNotMatch(h,/NaN|Infinity|undefined/);
    const ys=Array.from(h.matchAll(/<rect x="250" y="([\d.]+)"/g),m=>Number(m[1])).sort((a,b)=>a-b);
    assert.equal(ys.length,3);
    assert(ys[1]-ys[0]>=36 && ys[2]-ys[1]>=36);
    forecasts[0].net.q=[-.3,-.103,-.04];
    assert.match(draw(forecasts[0],forecasts,data),/-10\.00% vs close/);
  }
});
test("real engine outputs feed the two Safari pages with the same sampled median and price band",()=>{
  const bars=Array.from({length:520},(_,i)=>({date:day(i),open:50,close:50+Math.sin(i/16)}));
  const data=N7.panel([{symbol:"AAPL",bars}],bars,day(520));
  const fc=N7.horizons.map(h=>N7.forecast(data,h,"AAPL")[0]);
  for(const f of fc) {
    const a=series(f,fc,data).estimates.at(-1), h=draw(f,fc,data);
    for (const [k,p] of a.levels.entries()) assert(Math.abs(p/f.reference-1-N7.cost-f.net.q[k])<1e-12);
    assert(h.includes("US$"+a.levels[1].toFixed(2)));
    for (const c of ["n7observed","n7band","n7median"]) assert(h.includes('class="'+c+'"'));
  }
  assert.equal(read("StockScope-Safari.html"),html);
  assert(html.includes(read("research/nexus7-ui.js").trim()));
  assert(read("docs/sw.js").includes("nexus-7.0-price-chart"));
});
test("touch and keyboard inspection snap to observations and modeled horizons, including on a scaled chart",()=>{
  const {data,forecasts}=example(), h=draw(forecasts[1],forecasts,data);
  const points=h.match(/data-points="([^"]+)"/)[1].replaceAll("&quot;",'"');
  const attrs={},note={textContent:"inspect"};
  const line={setAttribute:(k,v)=>attrs[k]=v,querySelector:()=>line};
  const svg={viewBox:{baseVal:{width:328}},getBoundingClientRect:()=>({width:164,left:12}),querySelector:()=>line};
  const slider={dataset:{points},querySelector:()=>svg,setAttribute:line.setAttribute,getAttribute:k=>attrs[k]};
  bind({querySelector:q=>q===".n7inspect"?slider:note});
  const key=key=>slider.onkeydown({key,preventDefault(){}});
  slider.onpointerdown({clientX:12,pointerType:"touch"});
  assert.equal(attrs["aria-valuenow"],0);
  assert.equal(note.textContent,day(22)+" · Close US$100.00");
  slider.onpointermove({clientX:164});
  assert.equal(note.textContent,"Day 10 · $102.00 ($95.00–$110.00)");
  assert.match(attrs["aria-valuetext"],/Day 10 · Median US\$102\.00/);
  key("ArrowLeft");assert.match(note.textContent,/Day 5/);
  key("ArrowLeft");assert(note.textContent.includes(day(33)));
  key("End");assert.equal(attrs["aria-valuenow"],JSON.parse(points).length-1);
  key("Escape");assert.equal(attrs.visibility,"hidden");assert.equal(note.textContent,"inspect");
});
