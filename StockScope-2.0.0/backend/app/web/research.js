import {plot,renderChart,comparison,chartSummary} from "./chart.js"

function source(url,label,e,context=""){
 try{
  const parsed=new URL(url)
  if(["https:","http:"].includes(parsed.protocol))return `<a target="_blank" rel="noopener noreferrer" href="${e(parsed.href)}" aria-label="${e(label)}${context?" — "+e(context):""} (opens in a new tab)">${e(label)}</a>`
 }catch{}
 return e(label)
}
// Headlines are potential catalysts, not verified events. The API supplies a
// publication time only (no event time), so never invent one: show the
// source and publication time, or say plainly when either is missing.
export function renderNews(items,e,stamp){
 const usable=(Array.isArray(items)?items:[]).filter(n=>n&&String(n.title||"").trim())
 if(!usable.length)return "<p>No source-backed headlines available. Catalysts are unverified — check company filings and the earnings calendar before acting.</p>"
 return usable.slice(0,12).map(n=>{
  const when=n.published_at?stamp(n.published_at):""
  const meta=[n.source||"Source unavailable",when&&when!=="—"&&when!=="Unknown"?"Published "+when:"Publication time unavailable"].join(" · ")
  return `<article class="line">${source(n.url,n.title,e,meta)}<small>${e(meta)}</small>${n.summary?`<p>${e(n.summary)}</p>`:""}</article>`
 }).join("")+"<p><small>Headlines are potential catalysts from the named sources, not confirmed events. Open the source before treating one as a reason to act.</small></p>"
}

// Exact verdict state map (slice A). Lookup is by whole string — the old
// /BUY/ regex painted DON'T BUY mint/positive. Every state carries a
// non-colour cue (icon glyph + text label + aria), so meaning never rides
// on colour alone. Mirrors app/decision.py VERDICT_STATES exactly.
export const VERDICT_STATES={
 "BUY NOW":{tone:"mint",icon:"▲",label:"Buy now",aria:"Verdict: buy now (paper research)"},
 "BUY THE DIP":{tone:"mint",icon:"◆",label:"Buy the dip",aria:"Verdict: buy the dip, wait for the entry zone (paper research)"},
 "HOLD":{tone:"amber",icon:"■",label:"Hold",aria:"Verdict: hold, no edge to add here"},
 "TRIM":{tone:"amber",icon:"▼",label:"Trim",aria:"Verdict: trim, take some off"},
 "SELL":{tone:"danger",icon:"✕",label:"Sell",aria:"Verdict: sell (holder)"},
 "DON'T BUY":{tone:"danger",icon:"⊘",label:"Don't buy",aria:"Verdict: do not buy (non-holder)"},
 "WAIT":{tone:"muted",icon:"●",label:"Wait",aria:"Verdict: wait, no edge at this price"}
}
export function verdictState(verdict){
 const key=String(verdict??"").trim().toUpperCase().replace(/’/g,"'")
 const state=VERDICT_STATES[key]
 if(!state)return{verdict:key,tone:"muted",icon:"?",label:String(verdict??""),aria:`Verdict: ${verdict} (unrecognised state)`}
 return{verdict:key,...state}
}

// Decision Engine v2 card: ONE headline verdict first, then the documented
// 0-100 composite breakdown, levels and sell rules. Paper/educational only.
export function renderDecision(card,e,cash){
 if(!card||!card.verdict)return ""
 const cur=card.currency||""
 const state=verdictState(card.verdict)
 const tone=state.tone
 const bar=(pct,label)=>`<div class="scorebar" role="img" aria-label="${e(label)} ${Math.round(pct)} of 100"><span style="width:${Math.max(0,Math.min(100,pct))}%"></span></div>`
 const comps=(card.components||[]).map(x=>`<div class="comp"><span>${e(x.label)}${x.missing?" · missing, scored neutral":""}<small>${e((x.notes||[])[0]||"")}</small></span><b>${e(x.points)}/${e(x.max_points)}</b>${bar(x.pct,x.label)}</div>`).join("")
 const list=(title,items)=>items?.length?`<h3>${title}</h3><ul>${items.map(x=>`<li>${e(x)}</li>`).join("")}</ul>`:""
 const zone=card.entry_zone?`${cash(card.entry_zone[0],cur)}–${cash(card.entry_zone[1],cur)}`:"Unavailable"
 return `<section class="decision-card" aria-label="Decision">
 <p class="eyebrow">Decision · paper research</p>
 <h1 class="${tone}" aria-label="${e(state.aria)}"><span aria-hidden="true">${e(state.icon)}</span> ${e(card.sublabel||card.verdict)}</h1>
 <p>${e(card.why||"")}</p>
 <div class="row"><strong>Score ${e(card.score)}/100</strong><span>Confidence ${e(card.confidence)}% · not odds of profit</span></div>
 ${bar(card.score,"Decision score")}
 ${comps}
 <div class="verdicts"><div class="chip timing"><small>Entry zone</small><strong>${zone}</strong></div>
 <div class="chip"><small>Stop / invalidation</small><strong>${card.stop!=null?cash(card.stop,cur):"Unavailable"}</strong></div></div>
 <p>Targets ${(card.targets||[]).map(t=>cash(t,cur)).join(" · ")||"unavailable"}${card.position_size?` · Paper size ${e(card.position_size.shares)} shares (${cash(card.position_size.position_value,cur)}, max loss at stop ${cash(card.position_size.max_loss_at_stop,cur)})`:""}</p>
 ${list("Bull case",card.bull)}${list("Bear case",card.bear)}
 ${list("Sell rules",card.sell_rules)}
 <p><b>Next catalyst:</b> ${e(card.next_catalyst||"Unverified — check the earnings calendar.")}</p>
 ${list("What changes the verdict",card.what_changes_verdict)}
 ${card.limitations?.length?`<p class="amber">Limitations: ${e(card.limitations.join(" "))}</p>`:""}
 <small>${e(card.disclaimer||"")}</small></section>`
}

const num=(v,suffix="")=>v==null||!Number.isFinite(+v)?"Unavailable":(+v).toLocaleString("en-CA",{maximumFractionDigits:2})+suffix
const pctOf=v=>v==null||!Number.isFinite(+v)?"Unavailable":((Math.abs(+v)<=1.5?+v*100:+v)).toFixed(1)+"%"
function canonical(m,s){return m+":"+s+(m==="CA"&&!/\.(TO|NE|CN|V)$/.test(s)?".TO":"")}
export async function research(root,ctx){
 const {esc:e,api,row}=ctx
 let compareNames=""
 try{compareNames=sessionStorage.getItem("stockscope-compare")||""}catch{}
 root.innerHTML=`<h1>Research</h1>
 <p>Research works without cash or holdings. Add financial details only when you want sizing.</p>
 <form id="find"><label>Company or symbol<input name="query" type="search" placeholder="Shopify or SHOP" value="${e(ctx.getQuery())}" required maxlength="70" enterkeyhint="search" autocomplete="off" autocapitalize="words" spellcheck="false"></label><button class="primary wide">Search both markets</button></form>
 <section id="results" aria-live="polite" aria-label="Search results"></section>
 <details><summary>Compare daily charts</summary>
 <form id="compare"><label>Three to five listings, separated by commas<input name="names" required placeholder="US:RY, CA:RY.TO, CA:TD.TO" value="${e(compareNames)}" autocomplete="off" autocapitalize="characters" spellcheck="false" enterkeyhint="go"></label>
 <small>Rebased to 100 on matching completed sessions, in each listing's own currency with no FX adjustment. Dual listings stay separate.</small>
 <button>Compare</button><section aria-label="Comparison result"></section></form></details>
 <h2>Saved setups</h2><div id="saved" aria-live="polite">Checking…</div><button class="link" data-go="journal">Open journal →</button>`
 const results=root.querySelector("#results"),find=root.querySelector("#find"),saved=root.querySelector("#saved")
 let count=0
 async function search(){
  const q=find.elements.query.value.trim(),seq=++count
  ctx.setQuery(q)
  results.textContent="Checking exchanges…"
  try{
   const d=await api("/search?q="+encodeURIComponent(q))
   if(seq!==count)return
   results.innerHTML=(d.partial?"<p class=amber>Directory unavailable. Showing local matches.</p>":"")+d.items.map(x=>row(x,x.venue,x.currency+" · Review")).join("")+
    (!d.items.length?"<p>No matches in this directory.</p>":"")
  }catch(err){if(seq===count)results.textContent=err.message}
  if(seq===count&&/^[a-z0-9.-]{1,20}$/i.test(q)){
   const s=q.toUpperCase(),ca=/\.(NE|TO|CN|V)$/.test(s)
   results.insertAdjacentHTML("beforeend",`<details><summary>Open a ticker directly</summary><p>Choose the exchange. Verify the listing before saving.</p>${(ca?[s]:[s,s+".TO",s+".NE",s+".CN",s+".V"]).map(t=>row({symbol:t,market:t===s&&!ca?"US":"CA"},t===s&&!ca?"US · USD":"Canada · CAD","Check listing")).join("")}</details>`)
  }
 }
 find.onsubmit=ev=>{ev.preventDefault();search()}
 root.querySelector("#compare").onsubmit=ev=>{
  ev.preventDefault()
  try{sessionStorage.setItem("stockscope-compare",ev.target.elements.names.value)}catch{}
  comparison(ev.target,ctx)
 }
 try{
  const d=await api("/setups")
  saved.innerHTML=d.items.map(p=>row(p,p.state,p.path)).join("")||"<p>No saved setups yet. Research a listing to set a review window.</p>"
 }catch(err){saved.innerHTML=`<p role="alert" class="amber">${e(err.message)}</p>`}
 if(ctx.getQuery())await search()
}

function risk(p,ctx){
 const {esc:e,cash:c,pairs}=ctx,s=p?.size
 if(!s?.units)return `<p class="amber">0 units · ${e(s?.reason||"Complete your limits first.")}</p><button class="link" data-go="plan">Check cash &amp; limits →</button>`
 return `<h3>${s.units} units · ${c(s.required_cad)} needed</h3>
 ${pairs({"Remaining free":c(s.remaining_cad),"Stop loss":c(s.loss_cad),"Worse gap loss":c(s.gap_cad),"Base gain":c(s.base_cad),"Target gain":c(s.gain_cad),"Net reward / risk":s.reward_risk})}
 <p>${e(s.assumptions)}</p>
 ${s.price_for_100?`<p>C$100 net would require ${c(s.price_for_100,p.currency)}.${s.goal_beyond_target?" That exceeds the target.":""}</p>`:""}`
}
function levels(p,ctx){
 const {esc:e,cash:c,stamp}=ctx
 return `<div class="panel">
 <div class="row"><b>${e(p.path)} · ${p.sessions} sessions</b><span class="amber">Setup state: ${e(p.state)}</span></div>
 <h2>${c(p.low,p.currency)}–${c(p.high,p.currency)}</h2>
 <p>${e(p.trigger)}</p><p class="danger">${e(p.failure)}</p>
 <p>Stop reference ${c(p.stop,p.currency)} · target ${c(p.target,p.currency)}–${c(p.target_high,p.currency)}</p>
 <small>Expires ${stamp(p.expires_at)} ET · ${c(p.reserve_cad)} reserved</small>
 <details><summary>Evidence &amp; revision ${p.revision}</summary>
 <p>${e(p.rationale)}</p><p>${e(p.strategy)} · ${stamp(p.created_at)}</p>
 <p>Last completed bar ${e(p.source_times?.bar||"unavailable")} · Quote ${stamp(p.source_times?.quote)} ET</p>
 <small>${p.evidence_ids?.length?"Evidence bars: "+e(p.evidence_ids.join(", ")):"No evidence IDs recorded for this revision."}</small></details>
 <details><summary>Size &amp; downside · ${p.size?.units||0} units</summary>${risk(p,ctx)}</details></div>`
}

async function alternatives(root,ctx,market,symbol){
 const {api,esc:e,row,cash,stamp}=ctx
 root.textContent="Checking other setups…"
 try{
  const a=await api("/alternatives/"+market+"/"+encodeURIComponent(symbol))
  root.innerHTML=`<h3>${e(a.decision)}</h3><p>Cash · ${cash(a.cash_cad)} free. Keep the original reserve separate.</p>
   <small>${a.coverage} checked · ${stamp(a.checked_at)} · Next eligible review ${stamp(a.next_check)}</small>
   ${a.items.map(p=>row(p,p.size.reward_risk+"× net R/R",cash(p.size.gain_cad)+" target gain")+risk(p,ctx)).join("")}
   <p>${e(a.closest_miss)}</p>${ctx.pairs(a.excluded)}
   <small>Ranked by net reward per dollar at risk. Compare one at a time. A second trade may tie up cash past your trigger. No sale or settlement assumed.</small>`
 }catch(err){root.textContent=err.message}
}

// Only a verified earnings date may annotate the chart; estimates stay hidden.
function chartPlan(p,analysis){
 const f=analysis?.fundamentals||{}
 const events=f.earnings_verified===true&&f.next_earnings?[{date:String(f.next_earnings).slice(0,10),label:"Earnings"}]:[]
 return {...(p||{}),events}
}
export async function detail(root,ctx,m,s,expanded=false){
 const {api,esc:e,row,cash:c,stamp,day,go,toast,pairs}=ctx
 if(!/^[A-Z0-9.^=_&-]{1,20}$/.test(s))throw Error("Check the ticker")
 const key=m+"/"+encodeURIComponent(s),id=canonical(m,s)
 root.innerHTML=`<div class="row"><button class="link" data-go="research" aria-label="Back to Research">‹ Research</button><button id="pin" disabled aria-pressed="false" aria-label="Pin ${e(s)} to watchlist">Checking…</button></div>
 <p class="eyebrow">${e(id)} · ${m==="CA"?"CAD":"USD"} · Paper strategy</p>
 <section id="decision"><p>Checking the saved plan…</p></section>
 <section id="details"><p>Loading daily history…</p></section>
 <button data-go="center/${e(key)}" class="listing">Peer Lab &amp; Command Center →</button>
 <details id="others"><summary>What else qualifies in two weeks?</summary><section></section></details>
 <section id="chat"></section>`
 const pin=root.querySelector("#pin"),decision=root.querySelector("#decision"),info=root.querySelector("#details"),others=root.querySelector("#others")
 others.ontoggle=()=>{if(others.open)alternatives(others.querySelector("section"),ctx,m,s)}
 let saved,d,a,watched,path="pullback",version=0
 function pinState(){
  pin.disabled=false;pin.setAttribute("aria-pressed",String(watched))
  pin.classList.toggle("watch-added",watched);pin.textContent=watched?"Unpin stock":"Pin stock"
  pin.setAttribute("aria-label",(watched?"Unpin ":"Pin ")+s+(watched?" from":" to")+" watchlist")
 }
 api("/watchlist").then(x=>{watched=x.items.some(r=>canonical(r.market,r.symbol)===id);pinState()}).catch(()=>pin.textContent="Pins offline")
 pin.onclick=async()=>{
  pin.disabled=true
  try{await api(watched?"/watchlist/"+key:"/watchlist",watched?{method:"DELETE"}:{method:"POST",body:{symbol:s,market:m}})
   watched=!watched
  }catch(err){toast(err.message)}finally{pinState()}
 }
 function paint(){
  const p=saved||d?.candidate
  const price=a?.quote?.price??p?.price
  const card=d?.decision_engine||a?.decision_engine
  decision.innerHTML=`${card?renderDecision(card,e,c):`<h1>${e(d?.decision||saved?.state||"Checking evidence")}</h1>`}
   <p>${e(d?.reason||p?.reason||"Waiting for daily history.")}</p>
   <div class="row"><strong class="amount">${c(price,m==="CA"?"CAD":"USD")}</strong><span>${e(a?.quote?.delay_label||"Saved price")}</span></div>
   <small>${stamp(a?.quote?.as_of_utc||p?.source_times?.quote)} ET</small>
   <div class="verdicts"><div class="chip timing"><small>Entry timing</small><strong>${e(card?card.verdict+" · "+card.score+"/100":d?.decision||saved?.state||"Checking evidence")}</strong></div>
   <div class="chip"><small>Research rating</small><strong>${e(a?.verdict||p?.initial_verdict||"Pending")}</strong></div></div>
   <small>Rating judges the company; entry timing decides whether to act now.</small>
   ${!expanded&&p?`<button class="chartTap" data-go="chart/${e(key)}" aria-label="Expand daily chart. ${e(chartSummary(p.bars,p,{currency:p.currency}))}">${plot(p.bars,p,{compact:true,decorative:true,currency:p.currency})}</button>`:""}
   <section id="bigChart"></section>
   ${d?.basis!=null?`<p>Basis ${c(d.basis,p?.currency||a?.currency)} · exposure ${c(d.exposure,p?.currency||a?.currency)}. Adding requires a new risk check.</p>`:""}
   <p>${e(d?.change)} ${e(d?.stretch)}</p>
   ${p?levels(p,ctx):""}
   ${d?`<div class="flow">${["pullback","breakout"].map(x=>`<button data-path="${x}" aria-pressed="${x===path}">${x==="pullback"?"Pullback":"Breakout"}</button>`).join("")}</div>
   ${d.candidate?`<details id="edit" ${saved?"":"open"}><summary>${saved?"Review a revision":"Track this setup"}</summary>
   ${saved?levels(d.candidate,ctx):""}
   <form><label>Reserve settled CAD<input name="reserve_cad" type="number" inputmode="decimal" step=".01" min="0" required value="${saved?.reserve_cad||0}"></label>
   <label>Trading sessions<input type="number" name="sessions" inputmode="numeric" min="5" max="10" step="1" required value="${saved?.sessions||10}"></label>
   <label>${saved?"Why revise?":"Notes (optional)"}<input name="rationale" maxlength="280" ${saved?"required":""}></label>
   <button class="primary wide">${saved?"Save new revision":"Save watch plan"}</button></form></details>`:"<p>Insufficient room for this path or missing history.</p>"}`:""}
   ${saved?'<div class="flow"><button id="recheck">Recheck</button><button id="cancel" class="danger">Stop tracking</button></div>':""}
   <button data-go="alerts" class="link">Check alert schedule →</button>`
  if(expanded&&(a?.chart||p?.bars))renderChart(decision.querySelector("#bigChart"),a?.chart||p.bars,chartPlan(p),d?.basis,ctx)
  decision.querySelectorAll("[data-path]").forEach(b=>b.onclick=()=>{path=b.dataset.path;load()})
  if(saved){
   decision.querySelector("#cancel").onclick=async()=>{
    if(!confirm("End this setup and release the reserve?"))return
    try{await api("/setups/"+saved.id,{method:"DELETE"});ctx.render()}catch(err){toast(err.message)}
   }
   decision.querySelector("#recheck").onclick=()=>load(true)
  }
  decision.onsubmit=async ev=>{
   ev.preventDefault()
   const f=ev.target,b=f.querySelector("button")
   b.disabled=true
   try{
    await api("/setups",{method:"POST",body:{symbol:s,market:m,path,...Object.fromEntries(new FormData(f)),revision:saved?.revision}})
    toast("Plan saved. Check Alerts for monitoring status.");ctx.render()
   }catch(err){b.disabled=false;toast(err.message)}
  }
  renderChat(root.querySelector("#chat"),ctx,m,s,d,p,a,others)
 }
 async function load(recheck=false){
  const seq=++version
  try{
   const result=await api("/setups/"+key+(recheck?"/recheck":"?path="+path),recheck?{method:"POST"}:{})
   if(seq!==version)return
   d=result;saved=d.saved;paint()
  }catch(err){
   if(!decision.querySelector("h1"))decision.innerHTML="<h1>Insufficient data</h1>"
   decision.insertAdjacentHTML("beforeend",`<p class="amber">${e(err.message)}</p>`)
  }
 }
 const plans=await api("/setups")
 saved=plans.items.find(p=>p.listing_id===id)
 if(saved){path=saved.path;paint()}
 const loading=load()
 api("/analysis/"+encodeURIComponent(s)+"?market="+m+"&filings=false").then(data=>{
  a=data
  if(!decision.querySelector("form")&&!decision.querySelector("#bigChart svg"))paint()
  else if(expanded)renderChart(decision.querySelector("#bigChart"),a.chart,chartPlan(saved||d?.candidate,a),d?.basis,ctx)
  const f=a.fundamentals||{},ind=a.indicators||{},bars=a.chart||[],high=Math.max(...bars.slice(-252).map(x=>x.high||0))
  const missing=Array.isArray(a.unavailable_components)?a.unavailable_components:null
  const sourceRows=a.sources&&typeof a.sources==="object"?Object.entries(a.sources).filter(([k])=>k!=="stale"):[]
  const list=(title,items)=>`<h3>${title}</h3>${items?.length?`<ul>${items.map(x=>`<li>${e(x)}</li>`).join("")}</ul>`:"<p>None reported by the available sources.</p>"}`
  info.innerHTML=`<h2>${e(a.name||s)}</h2><p>${e(a.summary||"Summary unavailable.")}</p>
   <p><b>Against the idea</b> · ${e(a.key_risks?.[0]||a.bear_case?.[0]||"No verified contrary evidence available.")}</p>
   <p>${high&&a.price?((high-a.price)/high*100).toFixed(1)+"% below the available 52-week high.":a.price?"52-week high unavailable from the returned bars.":""} Coverage ${e(a.data_coverage)}%. ${e(a.eligibility?.reason)}</p>
   <button class="link" data-go="${expanded?"stock":"chart"}/${e(key)}">${expanded?"Compact chart":"Expand chart & indicators"}</button>
   <details><summary>Evidence, disagreement &amp; missing data</summary>
   ${a.evidence?.length?a.evidence.map(x=>`<p><b>${e(x.category)}</b> · ${source(x.url||x.source_url,x.text,e)}</p>`).join(""):"<p>No derived evidence was returned for this listing.</p>"}
   ${list("Bull case",a.bull_case)}${list("Bear case",a.bear_case)}${list("Key risks",a.key_risks)}
   <h3>Data sources</h3>${sourceRows.length?sourceRows.map(([k,v])=>`<p><b>${e(k.replaceAll("_"," "))}</b> · ${e(Array.isArray(v)?v.join(", "):v)}</p>`).join(""):"<p>Source list unavailable.</p>"}
   <p>Missing evidence · ${missing===null?"not reported by the server":missing.length?e(missing.join(", ")):"none reported"}</p></details>
   <details><summary>Detailed technical analysis</summary>${renderTechnical(ind,ctx)}</details>
   <details><summary>Business, valuation &amp; cash flow</summary>${fundamentals(f,ctx)}
   <p><small>Historical valuation versus the company's own past, earnings surprises and guidance are unavailable unless a verified source supplies them; they are not estimated here.</small></p></details>
   <details><summary>Company news and potential catalysts</summary>${renderNews(a.news,e,stamp)}</details>
   <details id="filings"><summary>Institutional context · delayed 13F</summary><section aria-live="polite"></section></details>
   <details id="backtest"><summary>Technical-only backtest</summary><section aria-live="polite"></section></details>`
  const filings=info.querySelector("#filings")
  filings.ontoggle=async()=>{
   if(!filings.open)return
   const box=filings.querySelector("section");box.textContent="Checking SEC filings…"
   try{
    const x=await api("/filings/"+key)
    const activity=x.activity||[]
    box.innerHTML=`<p>${e(x.note||"Institutional context unavailable.")} Delayed quarterly reports never trigger entries.</p>
     <p><small>Source ${e(x.source||"SEC EDGAR Form 13F")}${x.report_date?" · Latest report period "+e(day(x.report_date)):""}. Filing dates lag the period end by up to 45 days.</small></p>`+
     (activity.length?activity.map(r=>`<p>${source(r.filing_url,r.manager,e,"13F period "+(r.report_date||"unknown")+", filed "+(r.filed_date||"unknown"))} · ${e(r.action)}<br>
      <small>Report period ${e(day(r.report_date))}${r.previous_report_date?" (previous "+e(day(r.previous_report_date))+")":""} · Filed ${e(day(r.filed_date))}${r.current_shares!=null?" · "+num(r.current_shares)+" shares reported":""}${r.previous_shares!=null?" vs "+num(r.previous_shares)+" previously":""}</small></p>`).join("")
      :"<p>No matching reported position among the selected filers. That is missing evidence, not proof that institutions do not own this listing.</p>")
   }catch(err){box.textContent=err.message}
  }
  const back=info.querySelector("#backtest")
  back.ontoggle=async()=>{
   if(!back.open)return
   const box=back.querySelector("section");box.textContent="Testing completed bars…"
   try{
    const x=await api("/backtest/"+encodeURIComponent(s)+"?market="+m+"&horizon_days=10")
    box.innerHTML=pairs(Object.fromEntries(Object.entries(x).filter(([,v])=>typeof v!=="object")))+"<p>Technical rules only, on completed bars. Read the sample size before the win rate: small samples, survivorship bias and missing fundamentals/news history mean this does not validate the paper strategy.</p>"
   }catch(err){box.textContent=err.message}
  }
 }).catch(err=>info.textContent=err.message)
 await loading
}

// Curated fundamentals: raw provider objects are never dumped, missing values
// read "Unavailable", and an unverified earnings date is hidden entirely.
function fundamentals(f,ctx){
 const {esc:e,pairs}=ctx
 if(!f||!Object.keys(f).length)return "<p>Fundamentals unavailable from every configured provider. The research rating rests on price history only.</p>"
 const rows={
  "Sector":f.sector||"Unavailable","Industry":f.industry||"Unavailable",
  "Market cap":f.market_cap==null?"Unavailable":num(f.market_cap),
  "Revenue growth":pctOf(f.revenue_growth),"Earnings growth":pctOf(f.earnings_growth),
  "Gross margin":pctOf(f.gross_margin),"Operating margin":pctOf(f.operating_margin),"Net margin":pctOf(f.net_margin),
  "P/E":num(f.pe),"Forward P/E":num(f.forward_pe),"PEG":num(f.peg),"Price/book":num(f.pb),"EV/EBITDA":num(f.ev_ebitda),
  "Return on equity":pctOf(f.roe),"Debt/equity":num(f.debt_equity),
  "Free cash flow":f.fcf==null?"Unavailable":num(f.fcf),
  "Dividend yield":pctOf(f.dividend_yield),"Beta":num(f.beta),
  "Next earnings":f.earnings_verified===true&&f.next_earnings?(ctx.day?ctx.day(String(f.next_earnings).slice(0,10)):String(f.next_earnings).slice(0,10))+" (verified)":"Unverified — date hidden"
 }
 return pairs(rows)+(f.description?`<p>${e(f.description)}</p>`:"")
}
function renderTechnical(ind,ctx){
 return "<p>Daily history. Crossovers lag. Relative strength needs a matched benchmark.</p>"+ctx.pairs(ind)
}

function renderChat(root,ctx,market,symbol,d,p,a,others){
 if(root.querySelector("textarea")?.value)return
 const {esc:e,api}=ctx
 root.innerHTML=`<h2>Ask about ${e(symbol)}</h2><div class="flow" role="group" aria-label="Quick questions"><button type="button">Why this verdict?</button><button type="button">What changed?</button><button type="button">What am I risking?</button><button type="button">Other ideas</button></div>
 <form><label>Stock question<textarea name="question" required maxlength="1200"></textarea></label>
 <small>Only send stock questions to cloud AI. Keep personal details in Plan.</small><button class="wide">Ask</button></form><section id="answers" aria-live="polite"></section>`
 const answer=root.querySelector("section")
 const rules=i=>{
  answer.innerHTML=i===2?risk(p,ctx):e(i===1?d?.change||"No prior assessment.":d?.quick_answers?.why_wait||[d?.decision,d?.reason||p?.reason,p?.trigger,p?.failure,a?.key_risks?.[0]].filter(Boolean).join(" ")||"Checking evidence.")
 }
 root.querySelectorAll(".flow button").forEach((b,i)=>b.onclick=()=>{if(i===3){others.open=true;others.scrollIntoView()}else rules(i)})
 const history=[]
 root.onsubmit=async ev=>{
  ev.preventDefault()
  const text=ev.target.elements.question.value
  if(/risk|downside/i.test(text)){rules(2);return}
  const button=ev.target.querySelector("button")
  button.disabled=true;rules(/chang/i.test(text)?1:0)
  try{
   const response=await api("/chat/stock",{method:"POST",body:{market,symbol,messages:[...history.slice(-10),{role:"user",content:text}]}})
   history.push({role:"user",content:text},{role:"assistant",content:response.reply})
   answer.textContent+="\n\n"+response.provider+" · Commentary\n"+response.reply
  }catch(err){answer.textContent+="\n\nRules only · "+err.message}
  finally{button.disabled=false}
 }
}

export async function journal(root,ctx){
 const {api,row,esc:e,stamp,pairs}=ctx,d=await api("/setups")
 root.innerHTML=`<h1>Setup journal</h1><p>Paper research · separate from real fills.</p>
 ${d.items.map(p=>row(p,p.state,stamp(p.expires_at))).join("")||"<p>No active paper setups.</p>"}
 <details><summary>Past plans · ${d.history.length}</summary>${d.history.map(p=>`<h3>${e(p.symbol)}</h3>${levels(p,ctx)}`).join("")||"<p>No past plans recorded. Expired and invalidated plans will appear here with their original levels.</p>"}</details>
 <div id="paper">Checking paper results…</div><h2>Transitions</h2>
 ${d.journal.map(x=>row(x,x.state,stamp(x.created_at))+`<small>${e(x.note)}</small>`).join("")||"No recorded transitions."}`
 const box=root.querySelector("#paper")
 try{
  const p=await api("/paper")
  box.innerHTML=`<h2>Paper scorecard</h2><p>${p.issued} issued · ${p.expired} expired · ${p.invalidated} invalidated</p>
  <p>${e(p.note)}</p>${p.tracks.map(t=>`<details><summary>${e(t.currency)} · ${t.sample_size} observed</summary>${pairs(t)}</details>`).join("")}`
 }catch(err){box.textContent=err.message}
}
