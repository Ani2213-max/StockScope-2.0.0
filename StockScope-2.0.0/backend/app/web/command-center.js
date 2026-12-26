import {plot,chartSummary} from "./chart.js"
import {renderNews} from "./research.js"

export function renderToday(root,ctx,data,plans){
 const {esc:e,cash,stamp,day,row,go,stock,api}=ctx
 const {money:m,monitor:{status:s},sessions,risk,watch}=data
 const recent=plans.journal.filter(x=>x.created_at>data.visited)
 const urgent=plans.items.find(p=>p.state==="Stop threatened")
 const confirmed=plans.items.filter(p=>p.state==="Confirmed").sort((a,b)=>b.size.reward_risk-a.size.reward_risk)
 const plan=urgent||(!risk.length&&confirmed[0])||(!risk.length&&plans.items[0])
 const focus=plan||risk[0]||watch[0]||m.positions[0]
 const market=focus?.market||ctx.market, exchange=sessions[market]
 const date=new Date(data.now*1000).toLocaleDateString("en-CA",{timeZone:"America/Toronto",weekday:"short",month:"short",day:"numeric"})
 let lead
 if(plan){
  const p=plan,price=cash(p.price,p.currency)
  const headline=urgent?"Review the stop.":p.state==="Confirmed"?"Review the paper setup.":p.state==="Touched"?"Wait for confirmation.":p.path==="breakout"?"Watch the breakout.":"Wait for the pullback."
  lead=`<div class="row"><strong>${e(p.symbol)} · ${price}</strong><span class="${urgent?"danger":p.state==="Confirmed"?"mint":"amber"}">${e(p.state)}</span></div>
  <h1>${headline}</h1>
  <p>${urgent?e(p.reason):p.state==="Confirmed"?"Estimated stop risk "+cash(p.size.loss_cad)+". Recheck size.":e(p.trigger)}</p>
  <button class="chartTap" id="expand" aria-label="Expand daily chart for ${e(p.symbol)}. ${e(chartSummary(p.bars||[],p,{currency:p.currency}))}">${plot(p.bars||[],p,{compact:true,decorative:true,currency:p.currency})}</button>
  <div class="row"><small class="mint">Zone ${p.low}–${p.high}</small><small class="danger">Cancel below ${p.stop}</small></div>`
 }else if(risk.length){
  lead=`<span class="danger">Holding at risk · ${e(focus.symbol)}</span><h1>${e(focus.headline_verdict||focus.decision||"Review your position.")}${focus.decision_score!=null?" · "+e(focus.decision_score)+"/100":""}</h1>
  <p>Research rating: Avoid · score ${e(focus.score)}/100. Verify the latest price before changing your holding.</p><small>Assessment ${stamp(focus.snapshot_at)}</small>`
 }else if(m.due_pay){
  lead=`<span class="amber">Payday</span><h1>Confirm your pay.</h1><p>${m.due_pay} ${m.due_pay===1?"payday":"paydays"} due${m.next_pay?" · next pay "+e(day(m.next_pay)):""}. Expected pay adds C$0 until you confirm the deposit.</p>`
 }else if(focus&&(focus.headline_verdict||focus.decision)){
  const card=focus.decision_engine||{}
  lead=`<span class="eyebrow">Today’s decision · ${e(focus.symbol)}</span><h1>${e(focus.headline_verdict||focus.decision)}${focus.decision_score!=null?" · "+e(focus.decision_score)+"/100":""}</h1><p>${e(card.why||"Open the stock for the score breakdown, entry zone and sell rules.")}</p>${card.entry_zone?`<div class="row"><small class="mint">Entry zone ${e(card.entry_zone[0])}–${e(card.entry_zone[1])}</small><small class="danger">Stop ${e(card.stop)}</small></div>`:""}`
 }else{
  lead=`<span class="eyebrow">Today’s decision</span><h1>${focus?"Review the verdict.":"Start with one stock."}</h1><p>${focus?e(focus.symbol)+" — open it for the decision score, entry zone and sell rules.":"Find a company, review its price levels and save a plan. You can research without sharing financial details."}</p>`
 }
 const pay=!plan&&!risk.length&&m.due_pay
 const next=s.next_check
  ?`<small class="stamp">Next check ${e(stamp(s.next_check))}</small>`
  :`<small class="stamp amber">${e(s.state)} · No check scheduled</small><button class="link" data-go="alerts">Enable monitoring →</button>`
 root.innerHTML=`<div class="row"><b>${date} · ${market} ${e(exchange.session)}</b><small>${s.last_success?"Checked "+stamp(s.last_success,true):"No scan yet"}</small></div>
 <div class="row checkline">${next}</div>
 <section class="lead">${lead}
 <button id="lead" class="primary">${pay?"Confirm pay":plan?"Review setup":risk.length?"Review holding":focus?"Review levels":"Find a stock"} →</button></section>
 <div class="cash"><div><small>Free cash</small><strong>${m.configured?cash(m.free_cad):"Unset"}</strong></div><div><small>Reserved</small><b>${m.configured?cash(m.reserved_cad):"Unset"}</b></div><div><small>Next pay</small><b>${m.next_pay?e(day(m.next_pay)):"—"}</b></div></div>
 <div class="row"><small>Educational research only</small><button class="link" data-go="plan">${m.configured?"Cash plan":"Set up cash"} →</button></div>
 <div class="row"><h2>Since your last visit</h2><button class="link" data-go="journal">Journal</button></div>
 ${recent.slice(0,3).map(x=>row(x,x.state,stamp(x.created_at))).join("")||"<p class=muted>No new setup transitions.</p>"}
 <h2>Holdings at risk</h2>${risk.map(x=>row(x,x.verdict,stamp(x.snapshot_at))).join("")||"<p class=muted>No flagged research in saved reviews. Verify coverage below.</p>"}
 <div id="health" aria-live="polite"></div>
 <h2>Opportunities</h2>${confirmed.slice(0,3).map(p=>row(p,"Paper · "+p.state,p.size.reward_risk+"× net R/R")).join("")||"<p class=muted>No confirmed setups. Keep your cash available.</p>"}
 <div class="row"><h2>Pinned watchlist</h2><button data-go="research" class="link">Add stock</button></div>
 ${watch.map(x=>row(x,x.headline_verdict||x.decision,x.decision_score!=null?"Score "+x.decision_score+"/100":undefined)).join("")||"<p class=muted>Pin a listing in Research.</p>"}
 <button data-go="alerts" class="listing"><span>Monitoring · ${e(s.state)}<small>${s.covered} of ${s.requested} checked</small></span><span>Alerts →</span></button>
 <div id="diagnostics"></div>
 <details id="markets"><summary>Market indices &amp; news</summary><section aria-live="polite"></section></details>`
 root.querySelector("#lead").onclick=()=>pay?go("plan"):focus?stock(focus.symbol,market):go("research")
 const expand=root.querySelector("#expand")
 if(expand)expand.onclick=()=>go("chart/"+market+"/"+focus.symbol)
 const markets=root.querySelector("#markets")
 markets.ontoggle=async()=>{
  if(!markets.open)return
  const box=markets.querySelector("section")
  box.textContent="Checking market sources…"
  try{
   const d=await api("/home?market="+market)
   box.innerHTML=d.indices.map(i=>`<p>${e(i.label)} · ${cash(i.price,i.currency)}<br><small>${e(i.delay_label)} · ${stamp(i.as_of_utc)}</small></p>`).join("")+ctx.news(d.news?.items||d.news?.headlines||d.news)
  }catch(err){box.textContent=err.message}
 }
 if(focus){
  const diagnostics=root.querySelector("#diagnostics"),health=root.querySelector("#health")
  diagnostics.innerHTML=`<button class="listing" data-go="center/${market}/${e(focus.symbol)}">Command Center · ${e(focus.symbol)} →</button>`
  health.textContent="Checking portfolio coverage…"
  command(ctx,market,focus.symbol).then(d=>{
   const h=d.portfolio.health
   health.innerHTML=`<small>${h.priced_count}/${h.position_count} priced · ${h.unavailable} unrated · ${e(d.regime.current_regime||"Regime unavailable")}</small>`+
    d.portfolio.alerts.map(a=>`<p class="amber">${e(a.message)}</p>`).join("")
  }).catch(()=>health.textContent="Portfolio coverage unavailable. Check Command Center.")
 }
 api("/visited?stamp="+data.now,{method:"POST"}).catch(()=>{})
}

async function command(ctx,market,symbol,refresh=false){
 const d=await ctx.api("/command-center?market="+market+"&ticker="+encodeURIComponent(symbol)+"&refresh="+refresh)
 const f=d.research?.fundamentals
 if(!["1.0.0","2.0.0"].includes(d.schema_version)||!d.portfolio?.health||typeof f?.valuation!=="object"||f.valuation===null||typeof f?.margins!=="object"||f.margins===null||!Array.isArray(d.orchestrator?.agents))throw Error("Unsupported Command Center response. Update StockScope and retry.")
 return d
}

const num=(v,suffix="")=>v==null||!Number.isFinite(+v)?"Unavailable":(+v).toLocaleString("en-CA",{maximumFractionDigits:2})+suffix

export async function center(root,ctx,market,symbol,refresh=false){
 const {esc:e,row,stamp,pairs,cash}=ctx
 const d=await command(ctx,market,symbol,refresh)
 const p=d.portfolio,peer=d.peer_lab,o=d.orchestrator,r=d.research,f=r.fundamentals||{}
 const list=(title,items)=>`<h3>${title}</h3>${items?.length?`<ul>${items.map(x=>`<li>${e(x)}</li>`).join("")}</ul>`:"<p>None reported by the available sources.</p>"}`
 root.innerHTML=`<h1>Command Center</h1>
 <div class="row"><button class="link" data-go="stock/${market}/${e(symbol)}" aria-label="Back to ${e(symbol)} research">${e(symbol)} · Research</button><button id="renew">Refresh</button></div>
 <small>${stamp(d.generated_at)} ET · feed ${e(o.market_feed)} · ${e(o.quote_delay_label||"Quote delay not specified")} · risk engine ${e(o.risk_engine)}${o.data_stale?" · data may be stale":""}</small>
 ${(o.warnings||[]).map(w=>`<p class="amber">${e(w)}</p>`).join("")}
 <h2>Signal &amp; regime</h2>
 ${d.signal.headline_verdict?`<h1>${e(d.signal.headline_verdict)}${d.signal.decision_score!=null?" · "+e(d.signal.decision_score)+"/100":""}</h1><p>${e(d.signal.decision_engine?.why||"")}</p>`:""}
 <div class="verdicts"><div class="chip timing"><small>Entry timing</small><strong>${e(d.signal.headline_verdict||(d.signal.signal_state==="watch"?"Watch — no validated entry":"Research only — no validated entry"))}</strong></div>
 <div class="chip"><small>Research rating</small><strong>${e(d.signal.verdict)}</strong></div></div>
 <p>Regime ${e(d.regime.current_regime||"unavailable")}${d.regime.vix!=null?" · VIX "+num(d.regime.vix):""}</p>
 <p>${e(d.signal.reasoning||"Reasoning unavailable.")}</p>
 ${pairs({"Score":d.signal.score==null?"Unavailable":d.signal.score+"/100","Data coverage":d.signal.data_coverage==null?"Unavailable":d.signal.data_coverage+"%",
   "Entry range":d.signal.entry_range?d.signal.entry_range.map(v=>cash(v,d.currency)).join(" – "):"Unavailable",
   "Stop reference":d.signal.stop==null?"Unavailable":cash(d.signal.stop,d.currency),
   "Targets":(d.signal.targets||[]).map(v=>v==null?"—":cash(v,d.currency)).join(" · "),
   "Reward/risk":d.signal.rr_ratio==null?"Unavailable":d.signal.rr_ratio+"×","Risk level":d.signal.risk_level||"Unavailable"})}
 ${d.signal.trade_plan_note?`<p><small>${e(d.signal.trade_plan_note)}</small></p>`:""}
 <details><summary>Indicators</summary>${Object.keys(d.signal.indicators||{}).length?pairs(d.signal.indicators):"<p>Indicators unavailable.</p>"}</details>
 <h2>Research evidence</h2><p>${e(r.summary||"Summary unavailable.")}</p>
 ${r.fundamentals_available?"":"<p class=amber>Fundamentals unavailable from every configured provider; fields below stay unavailable rather than estimated.</p>"}
 ${pairs({"Revenue growth":num(f.revenue_growth_pct,"%"),"Earnings growth":num(f.earnings_growth_pct,"%"),
   "Gross margin":num(f.margins?.gross_pct,"%"),"Operating margin":num(f.margins?.operating_pct,"%"),"Net margin":num(f.margins?.net_pct,"%"),
   "P/E":num(f.valuation?.pe),"Forward P/E":num(f.valuation?.forward_pe),"PEG":num(f.valuation?.peg),
   "Price/book":num(f.valuation?.pb),"EV/EBITDA":num(f.valuation?.ev_ebitda),
   "Return on equity":num(f.roe_pct,"%"),"Dividend yield":num(f.dividend_yield_pct,"%"),"Beta":num(f.beta),"Sector":f.sector||"Unavailable"})}
 ${list("Bull case",r.bull_case)}${list("Bear case",r.bear_case)}${list("Key risks",r.risks)}
 <h3>Potential catalysts · source-backed headlines</h3>${renderNews(r.news,e,stamp)}
 <p><small>Sources: ${r.data_sources?.length?e(r.data_sources.join(", ")):"unavailable"} · ${e(r.source_quality||"")} ${e(r.ai_note||"")}</small></p>
 <h2>Peer Lab</h2><p>${e(peer.insight)}</p>
 ${pairs({"Relative P/E":peer.metrics.relative_pe==null?"Unavailable":peer.metrics.relative_pe+"× peer average",
   "Growth vs peers":peer.metrics.relative_growth==null?"Unavailable":peer.metrics.relative_growth+" pts",
   "Peer average growth":num(peer.metrics.peer_average_growth_pct,"%"),
   "Peer average score":num(peer.metrics.peer_average_score),
   "Signal divergence":peer.metrics.signal_divergence_z==null?"Unavailable":peer.metrics.signal_divergence_z+"σ",
   "Reading":peer.metrics.signal_divergence_label})}
 ${peer.peers.length?peer.peers.map(x=>row({...x,symbol:x.ticker,market},"P/E "+(x.pe??"—"),"Growth "+(x.growth_pct??"—")+"%")).join(""):"<p>No provider-backed peer rows available for this listing.</p>"}
 <h2>Portfolio</h2>
 ${pairs({"Cash CAD":p.cash.CAD==null?"Unconfigured":cash(p.cash.CAD),"Cash USD":p.cash.USD==null?"Unconfigured":cash(p.cash.USD,"USD"),
   "Free CAD":p.free_cad==null?"Unconfigured":cash(p.free_cad),"Reserved CAD":p.reserved_cad==null?"Unconfigured":cash(p.reserved_cad),
   "Holdings CAD":p.total_cad==null?"Unavailable — incomplete pricing or FX":cash(p.total_cad),
   "Holdings USD":p.total_usd==null?"Unavailable":cash(p.total_usd,"USD"),
   "Day change USD":p.day_change_usd==null?"Unavailable":cash(p.day_change_usd,"USD"),
   "Priced holdings":p.health.priced_count+" of "+p.health.position_count,
   "Weighted review score":p.health.weighted_score==null?"Unavailable":p.health.weighted_score+"/100"})}
 ${p.positions.length?p.positions.map(x=>row({...x,symbol:x.ticker},x.review_status,stamp(x.snapshot_at))).join(""):"<p>No saved holdings. Add positions in Portfolio to populate this panel.</p>"}
 ${p.alerts.map(a=>`<p class="amber">${e(a.message)}</p>`).join("")}
 <p><small>${e(p.portfolio_scope)}. ${(p.notes||[]).map(n=>e(n)).join(" ")}</small></p>
 <h2>Watchlist</h2>${d.watchlist.items.length?d.watchlist.items.map(x=>row(x)).join(""):"<p>Nothing pinned yet. Pin a listing in Research.</p>"}
 <h2>Source health</h2>${o.agents.map(x=>`<div class="line"><span>${e(x.agent)}${x.error?.message?`<small>${e(x.error.message)}</small>`:""}</span><b>${e(x.status)}</b></div>`).join("")}
 <p>${e(d.ai_available?"Cloud AI configured":"Rules only")} · ${o.data_latency_ms} ms · ${o.health?o.health.complete_agents+" of "+o.health.total_agents+" sources complete":""}</p>
 <footer>${e(d.disclaimer||"Educational research only. Not financial advice.")}</footer>`
 root.querySelector("#renew").onclick=()=>center(root,ctx,market,symbol,true).catch(x=>ctx.toast(x.message))
}
