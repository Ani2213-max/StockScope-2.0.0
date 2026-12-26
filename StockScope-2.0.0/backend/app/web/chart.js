// Daily OHLC only. All displayed values and the touch/keyboard cursor use the
// same slice. Every chart ships a text equivalent: an aria-label on the SVG
// plus a visible summary in renderChart/comparison, so no information is
// carried by colour or position alone.
const palette=["#3DDC97","#E6B35A","#E7F0EC","#FF817A","#93BFEC"]
const ok=Number.isFinite
const fixed=n=>ok(n)?n.toFixed(2):"—"
const escAttr=s=>String(s??"").replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]))
const pct=(a,b)=>ok(a)&&ok(b)&&a!==0?((b/a-1)*100).toFixed(1)+"%":"—"

export function chartSummary(data,plan={},options={}){
 const rows=(data||[]).filter(r=>ok(r.close))
 if(rows.length<2)return "Daily history unavailable. No chart can be drawn from the available bars."
 const first=rows[0],last=rows.at(-1),{basis,compare,events,currency}=options
 const cur=currency?" "+currency:""
 if(compare?.length){
  const parts=compare.map((name,i)=>{
   const end=last.series?.[i],start=first.series?.[i]
   return `${name} ends at ${fixed(end)} (${pct(start,end)} since the base date)`
  })
  return `Comparison rebased to 100 on ${first.date||"the first common date"}, ${rows.length} common daily closes to ${last.date||"the last common date"}. ${parts.join(". ")}. Local listing prices, no FX adjustment, so currency moves are not included.`
 }
 const highs=rows.map(r=>r.high).filter(ok),lows=rows.map(r=>r.low).filter(ok)
 const bits=[`Daily price chart, ${rows.length} bars from ${first.date||"first bar"} to ${last.date||"last bar"}.`,
  `Close ${fixed(first.close)}${cur} to ${fixed(last.close)}${cur} (${pct(first.close,last.close)}).`]
 if(highs.length&&lows.length)bits.push(`Period high ${fixed(Math.max(...highs))}, low ${fixed(Math.min(...lows))}.`)
 if(ok(plan.low)&&ok(plan.high))bits.push(`Watch zone ${fixed(plan.low)} to ${fixed(plan.high)}${cur}.`)
 if(ok(plan.stop))bits.push(`Invalidation/stop reference ${fixed(plan.stop)}${cur}.`)
 if(ok(plan.target))bits.push(`Target ${fixed(plan.target)}${cur}.`)
 if(ok(basis))bits.push(`Your cost basis ${fixed(basis)}${cur}.`)
 for(const ev of events||[])if(ev?.date)bits.push(`${ev.label||"Event"}: ${ev.date}.`)
 if(options.indicators)bits.push("Moving averages, RSI and MACD panels are shown below the price.")
 return bits.join(" ")
}

export function plot(data,plan={},options={}){
 const rows=(data||[]).filter(r=>ok(r.close))
 if(rows.length<2)return "<p>Daily history unavailable.</p>"
 const {candles,indicators,basis,compact,compare,decorative,interactive,events}=options
 const top=compact?110:188, height=top+(compact?16:56)+(indicators?116:0)
 const prices=rows.flatMap(r=>[r.low,r.high,r.close,...(r.series||[]),...(indicators?[r.sma20,r.sma50]:[])]).concat([plan.low,plan.high,plan.stop,basis,plan.price,compact?null:plan.target]).filter(ok)
 const min=Math.min(...prices),max=Math.max(...prices),w=compact?243:257
 const x=i=>5+(w-8)*i/(rows.length-1),y=v=>top-9-(top-20)*(v-min)/(max-min||1)
 const line=(a,b,c,d,color,attr="")=>`<line x1="${a}" y1="${b}" x2="${c}" y2="${d}" stroke="${color}" ${attr}/>`
 const path=(val,transform,color,width=1.8)=>`<polyline fill="none" stroke="${color}" stroke-width="${width}" stroke-linejoin="round" points="${rows.map((r,i)=>ok(val(r))?x(i)+","+transform(val(r)):"").join(" ")}"/>`
 const text=(a,b,str,color="#aabcb4",size=11,anchor="")=>`<text x="${a}" y="${b}" fill="${color}" font-size="${size}"${anchor?` text-anchor="${anchor}"`:""}>${escAttr(str)}</text>`
 let svg=[0,.5,1].map(r=>line(0,y(min+r*(max-min)),w,y(min+r*(max-min)),"#293932")).join("")
 if(ok(plan.high)&&ok(plan.low)){
  const zoneTop=y(plan.high),zoneH=Math.max(2,y(plan.low)-zoneTop)
  svg+=`<rect x="0" y="${zoneTop}" width="${w}" height="${zoneH}" fill="#3DDC97" opacity=".2"/>`
  svg+=line(0,zoneTop,w,zoneTop,palette[0],'stroke-dasharray="4 3"')
  svg+=line(0,y(plan.low),w,y(plan.low),palette[0],'stroke-dasharray="4 3"')
  if(!compact)svg+=text(4,zoneH>16?zoneTop+13:Math.max(11,zoneTop-4),"Watch zone",palette[0],10)
 }
 // Named level annotations in the right gutter: name above value, never
 // colour alone. Skip a label only when it would collide with a nearer one;
 // the text equivalent always lists every level.
 const labels=[]
 const levels=[[plan.price??rows.at(-1).close,palette[2],"Last"],[plan.high,palette[0],"Zone top"],[plan.low,palette[0],"Zone low"],[plan.stop,palette[3],"Stop"],[basis,palette[1],"Basis"],[compact?null:plan.target,palette[0],"Target"]]
 for(const [v,color,name] of levels){
  if(!ok(v))continue
  const py=y(v)
  if(v===plan.stop||v===basis||v===plan.target)svg+=line(0,py,w,py,color,'stroke-dasharray="2 4"')
  if(!labels.some(t=>Math.abs(t-py)<24)){
   labels.push(py)
   svg+=text(w+4,Math.max(10,py-1),name,color,9.5)+text(w+4,Math.min(height-2,py+11),fixed(v),color,11)
  }
 }
 // Dated event markers (e.g. a verified earnings date inside the slice).
 for(const ev of events||[]){
  if(!ev?.date)continue
  let i=rows.findIndex(r=>r.date>=ev.date)
  if(i<0)continue
  const ex=x(i)
  svg+=line(ex,4,ex,top-4,palette[1],'stroke-dasharray="3 3"')
  svg+=text(ex>w-76?ex-3:ex+3,13,ev.label||"Event",palette[1],9.5,ex>w-76?"end":"")
 }
 if(compare)compare.forEach((_,i)=>svg+=path(r=>r.series?.[i],y,palette[i]))
 else if(candles)rows.forEach((r,i)=>{
  const c=r.open>r.close?palette[3]:palette[0]
  if([r.high,r.low,r.open].every(ok))svg+=line(x(i),y(r.high),x(i),y(r.low),c)+line(x(i),y(r.open),x(i),y(r.close),c,`stroke-width="${Math.max(.6,160/rows.length)}"`)
 })
 else svg+=path(r=>r.close,y,palette[0],2.1)
 if(!compare)svg+=`<circle cx="${w-3}" cy="${y(ok(plan.price)?plan.price:rows.at(-1).close)}" r="4" fill="${palette[2]}" stroke="#090E0D" stroke-width="1.5"/>`
 if(!compact&&!compare){
  const vol=Math.max(1,...rows.map(r=>r.volume||0))
  rows.forEach((r,i)=>{if(ok(r.volume))svg+=line(x(i),top+30,x(i),top+30-26*r.volume/vol,"#658878",`stroke-width="${Math.max(.5,155/rows.length)}"`)})
  svg+=text(w+4,top+25,"Vol")
 }
 if(indicators){
  svg+=path(r=>r.sma20,y,palette[1],1)+path(r=>r.sma50,y,palette[2],1)
  const rsiY=v=>top+92-v*.5
  svg+=line(0,rsiY(70),w,rsiY(70),"#40554b",'stroke-dasharray="2 4"')+line(0,rsiY(30),w,rsiY(30),"#40554b",'stroke-dasharray="2 4"')
  svg+=path(r=>r.rsi,rsiY,palette[2])+text(w+4,top+64,"RSI")+text(w+4,rsiY(70)+3,"70",undefined,9)+text(w+4,rsiY(30)+3,"30",undefined,9)
  const scale=Math.max(.001,...rows.map(r=>Math.abs(r.macd||0)))
  svg+=line(0,top+126,w,top+126,"#40554b")
  svg+=path(r=>ok(r.macd)?r.macd/scale:null,v=>top+126-v*20,palette[1])+text(w+4,top+130,"MACD")
 }
 // Date axis: first, middle and last bar.
 const dateY=compact?top+13:indicators?height-4:top+50
 const mid=rows[Math.floor((rows.length-1)/2)]
 if(rows[0].date)svg+=text(2,dateY,rows[0].date,undefined,9.5)
 if(mid?.date&&rows.length>8)svg+=text(w/2,dateY,mid.date,undefined,9.5,"middle")
 if(rows.at(-1).date)svg+=text(w-2,dateY,rows.at(-1).date,undefined,9.5,"end")
 const summary=chartSummary(rows,plan,options)
 const attrs=decorative
  ? `aria-hidden="true" focusable="false"`
  : interactive
   ? `role="slider" tabindex="0" aria-orientation="horizontal" aria-valuemin="0" aria-valuemax="${rows.length-1}" aria-valuenow="${rows.length-1}" aria-label="Chart cursor. Use left and right arrow keys, or touch and drag, to read each daily bar. ${escAttr(summary)}"`
   : `role="img" aria-label="${escAttr(summary)}"`
 return `<svg class="plot" ${attrs} viewBox="0 0 326 ${height}">${svg}<path class="cursor" stroke="#E7F0EC" stroke-dasharray="3 3"/></svg>`
}

const PREFS_KEY="stockscope-chart-prefs"
function loadPrefs(){
 try{return JSON.parse(sessionStorage.getItem(PREFS_KEY))||{}}catch{return {}}
}
function savePrefs(prefs){
 try{sessionStorage.setItem(PREFS_KEY,JSON.stringify(prefs))}catch{}
}

export function renderChart(root,rows,plan,basis,ctx){
 const prefs=loadPrefs()
 let range=[21,63,126,252,520].includes(prefs.range)?prefs.range:63
 let candles=!!prefs.candles,indicators=!!prefs.indicators,cursor=null
 const ranges={"1M":21,"3M":63,"6M":126,"1Y":252,"2Y":520}
 const rangeNames={"1M":"1 month","3M":"3 months","6M":"6 months","1Y":"1 year","2Y":"2 years"}
 const e=ctx?.esc||escAttr
 function draw(){
  savePrefs({range,candles,indicators})
  const data=(rows||[]).slice(-range).filter(r=>ok(r.close))
  const events=plan?.events||[]
  const candleData=candles&&data.some(r=>[r.open,r.high,r.low].every(ok))
  root.innerHTML=`<div class="flow" role="group" aria-label="Chart range">${Object.entries(ranges).map(([label,n])=>`<button data-chart-range="${n}" aria-pressed="${range===n}" aria-label="Show ${rangeNames[label]}">${label}</button>`).join("")}</div>
   ${plot(data,plan,{candles:candleData,indicators,basis,interactive:true,events,currency:plan?.currency})}
   <output class="stamp" aria-live="polite"></output>
   <p class="chartSummary">${e(chartSummary(data,plan,{basis,events,indicators,currency:plan?.currency}))}</p>
   <div class="flow"><button id="candles" aria-pressed="${candles}">Candles</button><button id="indicators" aria-pressed="${indicators}">MA · RSI · MACD</button></div>
   <small>Daily bars only · ${data.length} shown${plan?.source_times?.bar?` · last completed bar ${e(plan.source_times.bar)}`:""}. ${basis!=null?"Basis "+fixed(basis)+". ":""}${indicators?"Amber MA20 · white MA50 · RSI 30/70 guides. ":""}${candles&&!candleData?"Candle OHLC unavailable for these bars; showing closes. ":""}${events.length?"":"No verified earnings marker in this data. "}Intraday feed unavailable.</small>`
  root.querySelectorAll("[data-chart-range]").forEach(b=>b.onclick=()=>{range=+b.dataset.chartRange;cursor=null;draw()})
  root.querySelector("#candles").onclick=()=>{candles=!candles;draw()}
  root.querySelector("#indicators").onclick=()=>{indicators=!indicators;draw()}
  const svg=root.querySelector("svg")
  if(!svg||!data.length)return
  const read=i=>{
   cursor=Math.min(data.length-1,Math.max(0,i))
   const row=data[cursor],px=5+249*cursor/(data.length-1||1)
   svg.querySelector(".cursor").setAttribute("d",`M${px} 0V188`)
   const text=`${row.date||"Bar "+(cursor+1)} · O ${fixed(row.open)} H ${fixed(row.high)} L ${fixed(row.low)} C ${fixed(row.close)} · Vol ${row.volume?.toLocaleString()??"—"}${indicators?" · RSI "+fixed(row.rsi)+" · MACD "+fixed(row.macd):""}`
   root.querySelector("output").textContent=text
   svg.setAttribute("aria-valuenow",String(cursor))
   svg.setAttribute("aria-valuetext",text)
  }
  svg.onpointerdown=svg.onpointermove=ev=>{
   const r=svg.getBoundingClientRect()
   read(Math.round(((ev.clientX-r.left)*326/r.width-5)/249*(data.length-1)))
  }
  svg.onkeydown=ev=>{
   const step={ArrowLeft:-1,ArrowRight:1,PageDown:-10,PageUp:10}[ev.key]
   if(step){ev.preventDefault();read((cursor??data.length-1)+step)}
   else if(ev.key==="Home"){ev.preventDefault();read(0)}
   else if(ev.key==="End"){ev.preventDefault();read(data.length-1)}
  }
  read(cursor??data.length-1)
 }
 draw()
}
export async function comparison(form,ctx){
 const target=form.querySelector("section")
 target.setAttribute("aria-live","polite")
 target.textContent="Aligning daily closes…"
 try{
  const data=await ctx.api("/compare?listings="+encodeURIComponent(form.elements.names.value))
  const series=Object.values(data.series||{}),names=Object.keys(data.series||{})
  if(names.length<2||!data.dates?.length)throw Error("No overlapping daily closes available for all listings")
  const rows=data.dates.map((date,i)=>({date,close:series[0][i],series:series.map(s=>s[i])}))
  target.innerHTML=plot(rows,{},{compare:names})+
   `<ul class="legend">${names.map((name,i)=>`<li><span class="swatch" style="background:${palette[i]}" aria-hidden="true"></span>${ctx.esc(name)} · ends ${fixed(series[i].at(-1))} (${pct(series[i][0],series[i].at(-1))})</li>`).join("")}</ul>`+
   `<p class="chartSummary">${ctx.esc(chartSummary(rows,{},{compare:names}))}</p>`+
   (names.length<3?"<p class=\"amber\">Add a third listing for the full comparison.</p>":"")+
   `<p><small>Matching completed sessions only. Each line is its own listing currency; no FX adjustment.</small></p>`
 }catch(err){target.innerHTML=`<p role="alert" class="amber">${ctx.esc(err.message)}</p>`}
}
