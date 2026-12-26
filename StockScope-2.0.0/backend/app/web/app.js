import {renderMoney} from "./money.js"
import {prepareAlerts,renderAlerts,revokePush} from "./alerts.js"
import {renderToday,center} from "./command-center.js"
import {research,detail,renderNews,journal} from "./research.js"

const $=selector=>document.querySelector(selector)
const icons={
 Today:"M3 10 12 3l9 7v11h-6v-7H9v7H3Z",
 Discover:"M22 12a10 10 0 1 1-20 0 10 10 0 1 1 20 0ZM16 8l-2 6-6 2 2-6Z",
 Research:"M17 10a7 7 0 1 1-14 0 7 7 0 1 1 14 0Zm-2 5 6 6",
 Portfolio:"M3 7h18v14H3zM8 7V3h8v4M3 12q9 4 18 0M12 12v3",
 Plan:"M3 6h18v15H3zM7 3v5m10-5v5M3 11h18M9 16l2 2 4-4",
 bell:"M4 17h16l-2-4V9a6 6 0 0 0-12 0v4zM10 20q2 3 4 0",
 account:"M22 12a10 10 0 1 1-20 0 10 10 0 0 1 20 0ZM15 9a3 3 0 1 1-6 0 3 3 0 0 1 6 0ZM5 19q7-10 14 0"
}
const icon=k=>`<svg aria-hidden="true" width="23" height="23" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linejoin="round" stroke-linecap="round"><path d="${icons[k]}"/></svg>`
$("nav").innerHTML=Object.keys(icons).slice(0,5).map(k=>`<button data-go="${k.toLowerCase()}">${icon(k)}${k}</button>`).join("")
$("#account").innerHTML=icon("account")
$("#bell").innerHTML=icon("bell")
let csrf="",market="CA",controller,toastTimer,active="",lastSearch="",lastFocus=""
const scrolls=new Map()
const esc=s=>String(s??"").replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]))
const cash=(x,c="CAD")=>x==null||!Number.isFinite(+x)?"—":(c==="USD"?"US$":"C$")+(+x).toLocaleString("en-CA",{minimumFractionDigits:2,maximumFractionDigits:2})
function stamp(x,short=false){
 if(!x)return "—"
 const d=new Date(typeof x==="number"?x*1000:x)
 if(!Number.isFinite(+d))return "Unknown"
 return d.toLocaleString("en-CA",{timeZone:"America/Toronto",...short&&Date.now()-d<86400000?{}:{month:"short",day:"numeric"},hour:"numeric",minute:"2-digit"})
}
// Written dates everywhere ("May 22"), never numeric-only ("05/22").
// Date-only ISO values are read at noon so Toronto conversion cannot shift
// the calendar day; timestamps keep their time via stamp().
function day(x){
 if(!x)return "—"
 const s=String(x),d=new Date(/^\d{4}-\d{2}-\d{2}$/.test(s)?s+"T12:00:00":s)
 if(!Number.isFinite(+d))return "Unknown"
 return /^\d{4}-\d{2}-\d{2}$/.test(s)
  ?d.toLocaleDateString("en-CA",{month:"short",day:"numeric"})
  :stamp(s)
}
function toast(text){
 clearTimeout(toastTimer)
 $("#status").textContent=text
 if(text)toastTimer=setTimeout(()=>$("#status").textContent="",6000)
}
function go(route){if(!csrf)return; if(location.hash==="#"+route)render();else location.hash=route}
const stock=(symbol,m)=>go("stock/"+m+"/"+encodeURIComponent(symbol))
const row=(x,label,caption)=>`<button class="listing" data-go="stock/${esc(x.market||market)}/${encodeURIComponent(x.symbol)}"><span>${esc(x.symbol)} · ${esc(x.market||market)}<small>${esc(x.name||x.sector||x.currency)}</small></span><span>${esc(label??(x.price!=null?cash(x.price,x.currency):"Review"))}<small>${esc(caption??(x.snapshot_at?stamp(x.snapshot_at):x.venue||x.decision||"Open →"))}</small></span></button>`
const pairs=o=>`<dl>${Object.entries(o||{}).map(([k,v])=>`<div class="pair"><dt>${esc(k.replaceAll("_"," "))}</dt><dd>${esc(v==null?"—":typeof v==="object"?JSON.stringify(v):v)}</dd></div>`).join("")}</dl>`

async function request(path,{method="GET",body,signal}={}){
 if(!/^\/[a-z]/i.test(path))throw Error("Invalid API route")
 const abort=new AbortController()
 const cancel=()=>abort.abort()
 if(signal?.aborted)cancel()
 signal?.addEventListener("abort",cancel,{once:true})
 const timer=setTimeout(cancel,45000)
 try{
  const response=await fetch("/api"+path,{method,credentials:"same-origin",cache:"no-store",signal:abort.signal,
   headers:{"Content-Type":"application/json","X-StockScope":"1","X-CSRF-Token":csrf},
   body:body==null?undefined:JSON.stringify(body)})
  const data=await response.json().catch(()=>null)
  if(response.status===401&&csrf){login("Session expired. Sign in again.");throw Error("Sign in again")}
  if(!response.ok||!data){const e=Error(typeof data?.detail==="string"?data.detail:data?.detail?.[0]?.msg||"Server unavailable. Retry shortly.");e.data=data;throw e}
  return data
 }catch(err){
  if(signal?.aborted)throw err
  if(abort.signal.aborted||err instanceof TypeError)throw Error(navigator.onLine?"Server may be asleep. Retry shortly.":"Offline. Reconnect to check current prices and balances.")
  throw err
 }finally{clearTimeout(timer);signal?.removeEventListener("abort",cancel)}
}
function bell(n){
 $("#bell").innerHTML=icon("bell")+(n?`<b>${Number(n)}</b>`:"")
 $("#bell").ariaLabel=`Alerts, ${n} unread`
 if(navigator.setAppBadge)navigator.setAppBadge(n).catch(()=>{})
}
let bellSeq=0
async function refreshBell(){if(!csrf)return;const seq=++bellSeq;try{const d=await request("/monitor");if(csrf&&seq===bellSeq)bell(d.unread)}catch{}}
// Auto-refresh must never destroy an unsaved edit: if focus is in a form
// field, or any field differs from its rendered value, defer the re-render.
function editing(){
 const el=document.activeElement
 if(el&&/^(INPUT|TEXTAREA|SELECT)$/.test(el.tagName))return true
 return [...document.querySelectorAll("#view input,#view textarea,#view select")]
  .some(f=>f.type==="checkbox"||f.type==="radio"?f.checked!==f.defaultChecked:f.value!==f.defaultValue)
}
function chrome(on){$("nav").hidden=$(".actions").hidden=!on}
function login(message="",bootstrap=false){
 csrf="";controller?.abort();chrome(false);scrolls.clear();lastSearch="";lastFocus=""
 $("#view").innerHTML=`<section class="panel"><p class="eyebrow">Private workspace</p><h1>${bootstrap?"Create your account":"Sign in to StockScope"}</h1>
 <p>${bootstrap?"This is the first account on your StockScope server. Choose a username and a passphrase of at least 14 characters.":"Research US and Canadian stocks. Add cash and holdings when you’re ready."}</p>
 <form id="login"><label>Username<input name="username" required minlength="3" autocapitalize="none" autocomplete="username"></label>
 <label>Passphrase<input type="password" name="passphrase" required minlength="14" autocomplete="${bootstrap?"new-password":"current-password"}"></label>
 ${bootstrap?"":`<details><summary>Create an account</summary><p>Use the single-use invitation from your server and choose a passphrase of at least 14 characters.</p>
 <label>Invitation<input name="invite" type="password" autocomplete="off"></label></details>`}
 <p role="alert" class="amber">${esc(message)}</p><button class="primary wide">${bootstrap?"Create account":"Continue"}</button></form></section>
 <p class="muted">Use the same account in Safari and the installed Home Screen app. Each has its own session.</p>`
 $("#login").onsubmit=async e=>{
  e.preventDefault()
  const f=e.target
  f.querySelector("button").disabled=true
  try{csrf=(await request("/session",{method:"POST",body:Object.fromEntries(new FormData(f))})).csrf;render()}
  catch(err){f.querySelector("[role=alert]").textContent=err.message;f.querySelector("button").disabled=false}
 }
}
async function boot(){
 try{csrf=(await request("/session")).csrf;render()}
 catch(err){login(err.message==="Sign in again"?"":err.message,err.data?.bootstrap_available===true)}
}
async function account(root,ctx){
 root.innerHTML=`<h1>Account</h1><p>Personal records stay on your StockScope server. Export files contain sensitive data. Store them securely.</p>
 <div class="stack"><button id="export">Export my records</button><button id="recover">Review verified legacy records</button><section></section>
 <button id="logout">Sign out</button><button id="all">Sign out everywhere</button>
 <button id="delete" class="danger">Delete account &amp; records</button></div>`
 root.onclick=async e=>{
  const id=e.target.id
  if(!id)return
  try{
   if(id==="export"){
    const a=document.createElement("a")
    a.href=URL.createObjectURL(new Blob([JSON.stringify(await ctx.api("/account"))],{type:"application/json"}))
    a.download="stockscope-private.json";a.click();setTimeout(()=>URL.revokeObjectURL(a.href),30000)
   }
   if(id==="recover"){
    const legacy=await ctx.api("/recovery")
    const rows=Object.entries(legacy).flatMap(([table,items])=>items.map(r=>`<p>${esc(table)} · ${esc(r.symbol)} ${esc(r.market)}</p>${r.market==="CA"&&r.symbol&&!/\.(TO|CN|V|NE)$/.test(r.symbol)?`<label>Confirm venue<select name="${table}:${r.rid}" required><option value="">Choose…</option><option>.TO</option><option>.V</option><option>.CN</option><option>.NE</option></select></label>`:""}`))
    root.querySelector("section").innerHTML=rows.length?`<form>${rows.join("")}<button>Import reviewed records</button></form>`:"No records linked to this invitation."
    root.onsubmit=async event=>{
     event.preventDefault()
     try{await ctx.api("/recovery",{method:"POST",body:Object.fromEntries(new FormData(event.target))});go("portfolio")}catch(ex){toast(ex.message)}
    }
   }
   if(["logout","all","delete"].includes(id)){
    if(id==="delete"&&!confirm("Permanently delete all of your StockScope records?"))return
    await revokePush(ctx).catch(()=>{})
    await ctx.api(id==="delete"?"/account":"/session?all_sessions="+(id==="all"),{method:"DELETE"})
    bell(0);login()
   }
  }catch(err){toast(err.message)}
 }
}

async function discover(root,ctx){
 const {api,signal}=ctx
 root.innerHTML=`<h1>Discover</h1><div class="flow">${["CA","US"].map(m=>`<button data-market="${m}" aria-pressed="${market===m}">${m==="CA"?"Canada · CAD":"US · USD"}</button>`).join("")}</div>
 <h2>Pinned watchlist</h2><div id="pins">Checking…</div>
 <details><summary>Screener</summary><form><label>Minimum score<input name="min_score" type="number" min="0" max="100"></label>
 <label>Max share price<input name="max_price" type="number" min="0" step=".01"></label><label>Minimum volume<input name="min_volume" type="number" min="0"></label>
 <label>Sector<input name="sector"></label><label>Sort by<select name="sort"><option>score</option><option>technical</option><option>fundamental</option><option>risk</option></select></label><button>Filter snapshots</button></form><div id="screen"></div></details>
 <h2>Daily Picks</h2><label>Order<select id="picks-sort"><option value="rank">My ranking</option><option value="price">Lowest share price first</option><option value="confidence">Confidence</option></select></label>
 <div id="picks">Checking the latest scan…</div><button id="scan">Run market scan</button>`
 root.querySelectorAll("[data-market]").forEach(b=>b.onclick=()=>{market=b.dataset.market;render()})
 const pins=root.querySelector("#pins"),screen=root.querySelector("#screen"),box=root.querySelector("#picks"),sort=root.querySelector("#picks-sort")
 api("/watchlist?market="+market).then(d=>pins.innerHTML=d.items.map(x=>row(x)).join("")||"Pin stocks from Research.").catch(e=>pins.textContent=e.message)
 root.onsubmit=async e=>{
  e.preventDefault()
  const params=new URLSearchParams([...new FormData(e.target)].filter(([,v])=>v))
  try{
   const d=await api("/screener?market="+market+"&"+params)
   screen.innerHTML=`<p>${d.count} of ${d.universe_size} · ${esc(d.note)}</p>`+d.results.map(x=>row(x,x.decision,stamp(x.snapshot_at))).join("")
  }catch(ex){screen.textContent=ex.message}
 }
 let iteration=0,timer
 async function poll(){
  clearTimeout(timer)
  if(signal.aborted||document.hidden)return
  try{
   const d=await api("/daily-picks?market="+market)
   function display(){
    const picks=[...d.picks]
    if(sort.value==="price")picks.sort((a,b)=>(a.price??Infinity)-(b.price??Infinity))
    if(sort.value==="confidence")picks.sort((a,b)=>b.confidence-a.confidence)
    box.innerHTML=`<p>${esc(d.note)} ${esc(d.ranking)}</p><small>${esc(day(d.session_date))} · Last scan ${stamp(d.last_scan_utc)}</small>
     ${d.scans.map(s=>`<p>${esc(s.universe)} · ${esc(s.status)} · ${s.succeeded}/${s.requested}</p>`).join("")}
     ${picks.map(x=>row(x,x.change,"Score "+x.score+" · coverage "+(x.data_coverage??"—")+"%")).join("")||"<p>No ranked candidates yet.</p>"}
     <details><summary>Watching · ${d.watch.length}</summary>${d.watch.map(x=>row(x)).join("")}</details><details><summary>Removed · ${d.removed.length}</summary>${d.removed.map(x=>row(x)).join("")}</details>
     <p class="muted">Coverage is not a measured historical win rate.</p>`
   }
   sort.onchange=display;display()
   if(d.status==="scanning"||d.scans.some(s=>s.status==="running")){
    if(++iteration<30)timer=setTimeout(poll,10000)
    else box.insertAdjacentHTML("beforeend",'<button data-go="discover">Check progress</button>')
   }
  }catch(e){box.textContent=e.message}
 }
 root.querySelector("#scan").onclick=async()=>{
  try{for(const u of market==="CA"?["TSX50"]:["SP500","NASDAQ100"])await api("/scans/"+u+"/run",{method:"POST"})
   iteration=0;poll()
  }catch(e){toast(e.message)}
 }
 document.addEventListener("visibilitychange",poll,{signal})
 await poll()
}

async function render(){
 if(!csrf)return
 chrome(true);controller?.abort()
 if(active)scrolls.set(active,window.scrollY)
 controller=new AbortController()
 const signal=controller.signal
 active=location.hash.slice(1)||"today"
 const [route,m,ticker]=active.split("?")[0].split("/")
 const symbol=decodeURIComponent(ticker||"")
 if(m==="US"||m==="CA")market=m
 const tab=({chart:"research",stock:"research",center:"research",journal:"plan",review:"portfolio"})[route]||route
 document.querySelectorAll("nav button").forEach(b=>b.dataset.go===tab?b.setAttribute("aria-current","page"):b.removeAttribute("aria-current"))
 const root=document.createElement("div")
 $("#view").replaceChildren(root)
 root.innerHTML='<p role="status">Checking saved data…</p>'
 const ctx={esc,cash,stamp,day,row,pairs,go,stock,toast,market,signal,refreshBell,render,
  news:items=>renderNews(items,esc,stamp),getQuery:()=>lastSearch,setQuery:q=>lastSearch=q,
  api:(path,options)=>request(path,{...options,signal})}
 scrollTo(0,0)
 if(route!=="today")refreshBell()
 try{
  switch(route){
   case "alerts":await renderAlerts(root,ctx);break
   case "account":await account(root,ctx);break
   case "discover":await discover(root,ctx);break
   case "research":await research(root,ctx);break
   case "journal":await journal(root,ctx);break
   case "center":await center(root,ctx,market,symbol);break
   case "stock":case "chart":await detail(root,ctx,market,symbol,route==="chart");break
   case "review":{
    const d=await ctx.api("/portfolio/review")
    root.innerHTML="<h1>Holding reviews</h1>"+(d.positions.map(x=>row(x,x.verdict||"Unavailable",x.quote_label)+pairs({"Return %":x.return_pct,"P/L":cash(x.unrealized_pl,x.currency),"As of":day(x.quote_as_of),"Risks":x.key_risks})).join("")||"Add holdings to request a fresh review.")
    break
   }
   case "plan":case "portfolio":
    root.innerHTML=route==="portfolio"?'<button data-go="review" class="link">Review holdings →</button>':'<button class="link" data-go="journal">Saved setups & journal →</button>'
    const child=document.createElement("div");root.append(child);await renderMoney(child,ctx,route);break
   default:{
    const [data,plans]=await Promise.all([ctx.api("/today"),ctx.api("/setups")])
    if(signal.aborted)return
    if(data.schema_version!==1||plans.version!==1)throw Error("Update StockScope to read this plan.")
    bell(data.monitor.unread);renderToday(root,ctx,data,plans)
   }
  }
  if(!signal.aborted)requestAnimationFrame(()=>{if(!signal.aborted)scrollTo(0,scrolls.get(active)||0)})
 }catch(err){
  if(signal.aborted)return
  root.innerHTML=`<h1>Check paused</h1><p>${esc(err.message)}</p><button data-go="${esc(active)}">Try again</button>`
 }
}
document.addEventListener("click",e=>{const b=e.target.closest("[data-go]");if(b)go(b.dataset.go)})
history.scrollRestoration="manual"
window.addEventListener("hashchange",render)
window.addEventListener("offline",()=>toast("Offline · Saved information may have changed. Reconnect before acting."))
window.addEventListener("online",()=>csrf?(active==="today"&&!editing()?render():refreshBell()):boot())
document.addEventListener("visibilitychange",()=>{
 if(!document.hidden&&csrf){if(active==="today"&&!editing())render();else refreshBell()}
})
window.visualViewport?.addEventListener("resize",()=>document.body.classList.toggle("keyboard",visualViewport.height<innerHeight*.77))
try{localStorage.removeItem("ss_api_key");localStorage.removeItem("ss_api_url")}catch{}
prepareAlerts()
boot()
