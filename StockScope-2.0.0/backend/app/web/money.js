// A save always replaces the projection with the owner's server ledger.
// Never put balances or drafts into web storage, query strings or analytics.
const fmt = new Intl.NumberFormat("en-CA", {minimumFractionDigits:2, maximumFractionDigits:2});
const money = (n, c="CAD") => n == null ? "Unavailable" :
  (n < 0 ? "−" : "") + (c === "USD" ? "US$" : "C$") + fmt.format(Math.abs(n));
const qty = n => Number(n).toLocaleString("en-CA", {maximumFractionDigits:8});
const stamp = value => { const d=new Date(String(value).slice(0,10)+"T12:00:00");
  return Number.isFinite(+d) ? d.toLocaleDateString("en-CA", {month:"short",day:"numeric"}) : "Unknown"; };
const stampTime = value => { const text=String(value??"");
  // Server marks can be a session label like "2026-12-24 close".
  if (/^\d{4}-\d{2}-\d{2} close$/.test(text)) return stamp(text)+" close";
  const d=new Date(value);
  return Number.isFinite(+d) ? d.toLocaleString("en-CA",{timeZone:"America/Toronto",month:"short",day:"numeric",hour:"numeric",minute:"2-digit"}) : "Unknown"; };
const monthName = value => { const d=new Date(String(value).slice(0,7)+"-15T12:00:00");
  return Number.isFinite(+d) ? d.toLocaleDateString("en-CA",{month:"long",year:"numeric"}) : String(value??""); };
const uid = () => crypto.randomUUID();
const esc = value => String(value ?? "").replace(/[&<>"']/g, ch =>
  ({"&":"&amp;", "<":"&lt;", ">":"&gt;", '"':"&quot;", "'":"&#39;"})[ch]);
const note = text => '<p class="money-note">'+text+'</p>';
const line = (label, value) => '<div class="money-line"><span>'+label+'</span><b>'+value+'</b></div>';
const disclosure = (title, body, open=false) => '<details '+(open ? "open" : "")+'><summary>'+title+'</summary>'+body+'</details>';
const field = (name, label, value="", type="number", options="") =>
  '<label>'+label+'<input name="'+name+'" type="'+type+'" value="'+esc(value)+'" '
  +(type==="number" ? 'inputmode="decimal" min="0" step="any" ' : "")+options+'></label>';
const hidden = (name,val) => '<input type="hidden" name="'+name+'" value="'+esc(val)+'">';
const choices = (name,label,values,current) => '<label>'+label+'<select name="'+name+'">'+
  values.map(val=>'<option '+(val===current?"selected":"")+'>'+esc(val)+'</option>').join("")+'</select></label>';
const check = (name,label,value,checked) => '<label class="money-check"><input type="checkbox" name="'+name+
  '" value="'+value+'" '+(checked?"checked":"")+'>'+label+'</label>';
const form = (path, fields, label) => '<form data-endpoint="'+path+'" autocomplete="off">'+fields+
  '<div role="alert" hidden></div><button class="primary">'+label+'</button></form>';
const event = (kind, content, label) => form("event",hidden("id",uid())+hidden("kind",kind)+content,label);
const inputs = (data, map) => '<div class="money-fields">'+Object.entries(map)
  .map(([name,label])=>field(name,label,data[name]??"", "number", "required")).join("")+'</div>';

function settings(data) {
  const {profile:p, summary:s} = data;
  const cash = form("profile",
    note("Enter starting balances once. Later deposits, transfers and fills go in the ledger. Edit here only to correct the starting point.")+
    inputs(p, {bank_cad:"Bank cash · CAD", settled_cad:"Settled at broker · CAD", settled_usd:"Settled at broker · USD",
      pending_cad:"Pending external deposit · CAD", unsettled_cad:"Unsettled sale · CAD",
      reserved_cad:"Other brokerage reserves · CAD", committed_cad:"Open orders · CAD", committed_usd:"Open orders · USD"})+
    note("Exclude expected pay. Bank cash includes emergency savings and the minimum balance you set below."), "Save opening cash");
  const limits = form("profile", note("Keep these two amounts separate to avoid protecting the same cash twice.")+
    inputs(p,{minimum_cad:"Minimum bank balance", emergency_cad:"Additional emergency savings",
      pay_cap:"Maximum contribution per pay", surplus_pct:"Or % of safe surplus"})+
    note("Use 0 to skip one limit. If both are set, the lower amount wins. If both are zero, suggestions stay at C$0."), "Save limits");
  const budgets = form("profile", inputs(p,{long_budget_cad:"Long-term investing · CAD",trade_budget_cad:"Short trades · CAD",
    dip_budget_cad:"Reserved for dips · CAD"})+note("Saved setups use the dip reserve first. Limits can leave money unallocated. Limits use the higher of cost and latest reliable value for each holding."), "Save budgets");
  const risk = form("profile", note("Cash only, long only. Keep actual losses and open risk up to date. New signals pause if essential limits are missing.")+
    inputs(p,{risk_cad:"Maximum loss per trade", open_risk_limit_cad:"Maximum across open trades",
      monthly_limit_cad:"Monthly loss ceiling",open_risk_cad:"Open risk outside this ledger",monthly_losses_cad:"Other losses this month",
      pause_pct:"Pause at drawdown %",drawdown_pct:"Current drawdown %",exposure_limit_cad:"Maximum total invested",
      position_limit_cad:"Maximum per stock",sector_limit_cad:"Maximum per sector",correlation_pct:"Correlation ceiling %"})+
    field("horizon","How long can you stay invested?",p.horizon,"text")+
    choices("assets","What can you hold?",["stocks","etfs","both"],p.assets),"Save risk limits");
  const broker = form("profile", inputs(p,{fee_cad:"Commission each way · CAD",fx_pct:"FX charge %",spread_bps:"Spread in basis points",
    slippage_bps:"Slippage in basis points",increment:"Smallest share increment"})+
    note("Use 1 for whole shares. 100 basis points = 1%."), "Save broker terms");
  return '<h2>Your plan</h2>'+
    disclosure("How much do you have today?",cash,!s.configured)+
    disclosure("What stays protected?",limits)+disclosure("How would you split it?",budgets)+
    disclosure("What can you afford to lose?",risk)+disclosure("What does your broker charge?",broker)+
    disclosure("What is today’s exchange rate?",form("profile",
      note("Your manual rate expires at midnight in Toronto. USD stays separate until you confirm an FX transaction.")+
      field("fx","CAD per US$1",s.fx??"","number",'required'), "Confirm today’s rate"));
}

function schedules(data,kind) {
  const job = kind === "job";
  const label = job ? "job" : "bill";
  const rows = job ? data.jobs : data.bills;
  function editor(item={}) {
    return form(kind,hidden("id",item.id || uid())+
      field("name",job?"Job nickname":"What’s due?",item.name,"text",'required maxlength="64"')+
      field("amount",job?"Typical pay after deductions":"Expected payment",item.amount,"number","required")+
      field("next",item.id?"First scheduled date":"Next date",item.next || data.today,"date","required")+
      choices("frequency","How often?",["irregular","weekly","biweekly","twice monthly","monthly"],item.frequency)+
      note("Biweekly means every two weeks. Irregular amounts appear once and stay outside projected income.")+
      field("second_day","Second day for twice monthly",item.second_day||15,"number",'max="31"')+
      (job ? check("gross","Only know gross pay","true",item.gross)+
       field("deduction_pct","Estimated deductions % if gross",item.deduction_pct??25,"number",'max="100"')+
       note("Gross pay estimates are provisional. Enter actual hours, tips and deductions through the deposit total when paid.")
       : choices("category","Category",["bill","debt","tax","essential","saving","withdrawal"],item.category))+
      (item.id ? check("archived","Stop showing this schedule","true",item.archived)+
       note("Changing dates updates this schedule. Prior payments remain in the ledger.") : ""),
      item.id?"Save changes":"Add "+label);
  }
  return '<h2>'+(job?"Jobs & paydays":"Bills & commitments")+'</h2>'+
    rows.filter(x=>!x.archived).map(x=>disclosure(esc(x.name)+' · '+money(x.amount)+' · '+x.frequency,editor(x))).join("")+
    disclosure(job?"What does each job pay?":"Add a bill or savings commitment",editor());
}

function calendarItem(row) {
  const pay = row.type==="pay", confirmed = row.actual != null;
  const ref = hidden("ref",row.ref);
  let details = line("Expected",money(row.expected)) + (confirmed ? line("Actual",money(row.actual)) : "");
  if (pay) {
    if (row.provisional) details += note("Provisional estimate assuming "+row.deduction_pct+"% deducted.");
    if (row.irregular) details += note("Irregular pay stays outside the forecast until confirmed.");
    details += line("Unpaid bills in 90 days",money(row.obligations))+line("Protected",money(row.protected))+
      line("Reserved at broker",money(row.reserved))+line("Suggested contribution",money(row.suggestion))+
      line("Buffer after suggestions",money(row.buffer));
    if (row.suggestion > 0) {
      details += note("Record only a transfer you made yourself. Funds stay unavailable until cleared.")+
        event("transfer",ref+field("amount","Amount sent",row.suggestion,"number","required"),"Record transfer");
    }
    if (row.due) {
      const edit = event("pay",ref+field("amount","Actual deposit excluding tips",row.actual??"","number","required")+
        field("tips","Additional tips received",0)+note("Enter zero for missed pay. Edit later if it arrives. The new total replaces the previous one."),
        confirmed?"Update pay":"Confirm pay");
      details += confirmed ? disclosure("Correct actual deposit",edit) : edit;
    }
  } else if (!confirmed) {
    details += event("bill",ref+field("amount","Actual amount paid",row.expected,"number","required"),"Mark paid");
  }
  const status = confirmed ? (pay && !row.actual ? "Missed" : "Paid") : row.due ? "Due" : "Expected";
  return disclosure('<span class="money-date">'+stamp(row.date)+'</span> · '+esc(row.name)+
    line(status+(row.irregular && pay?" · irregular":""),money(row.actual??row.expected)),details,
    pay && (row.suggestion>0 || (row.due && !confirmed)));
}

function calendarView(data) {
  const s = data.summary;
  const balances = [s.bank_cad,...data.calendar.map(x=>x.projection)];
  const low = Math.min(...balances), span = Math.max(...balances)-low || 1;
  let y = 72 - (balances[0]-low)*64/span;
  const path = ["M 0 "+y];
  for (const r of data.calendar) {
    const x = Math.max(0, (Date.parse(r.date)-Date.parse(data.today))/86400000)*320/89;
    y = 72 - (r.projection-low)*64/span;
    path.push("H "+x+" V "+y);
  }
  return '<h2>90-day calendar</h2>'+
    note("Toronto · "+stamp(data.today)+" onward. Forecast includes future regular pay. Suggestions use confirmed pay only.")+
    '<svg class="money-plot" aria-hidden="true" viewBox="0 0 320 80" preserveAspectRatio="none"><path fill="none" stroke="var(--mint)" stroke-width="2" d="'+path.join(" ")+' H 320"/></svg>'+
    line("Lowest projected bank balance",money(s.low_cad))+
    line("Without future pay",money(s.bank_cad-s.obligations_cad))+
    (data.calendar.map(calendarItem).join("") || note("Add your next payday or bill to see what’s ahead."));
}

function goals(data) {
  const p=data.profile;
  const rates = pair => pair ? pair[0]+"% – "+pair[1]+"%" : "No starting capital confirmed";
  const outcomes = data.goals.map(row=>{
    const risk = ["gains","distributions"].includes(row.goal);
    return '<div class="money-item">'+line("Net "+row.goal,money(row.actual))+
      line("Gap to C$500 – C$1,000",row.gap? row.gap.map(n=>money(n)).join(" – "):"Need FX")+
      (risk ? line("Whole portfolio required",rates(row.portfolio_pct))+line("Trading allocation required",rates(row.trade_pct)):"")+'</div>';
  }).join("");
  return '<h2>Monthly goals</h2>'+outcomes+
    disclosure("What does C$500–C$1,000 mean?",form("profile",
      ["contributions","gains","distributions","withdrawals"].map((key,i)=>check("goals",["Saving & contributions","Realized gains","Net distributions","Cash withdrawals"][i],key,p.goals.includes(key))).join("")+
      note("Confirm starting balances for "+monthName(data.summary.month)+". Include settled brokerage cash and holdings at their start-of-month value.")+
      field("start_cad","Whole portfolio · CAD",p.start_cad)+field("start_trade_cad","Trading allocation · CAD",p.start_trade_cad), "Save goals"))+
    note("Required returns are before costs and taxes. Investing can earn nothing or lose money. Don’t add risk to close a gap. Saving is the part you control.");
}

function pending(data) {
  return data.pending.length ? '<h2>Waiting to clear</h2>'+data.pending.map(x=>
    disclosure("Pending "+x.kind+" · "+money(x.amount,x.currency),
      event("settle",hidden("ref",x.id),"Confirm cleared at broker"))).join("") : "";
}

function plan(data) {
  const s=data.summary;
  return '<h1>Plan</h1><div class="money-hero"><div class="eyebrow">SUGGESTED CONTRIBUTION</div>'+
    '<div class="money-lead">'+money(s.suggestion_cad)+'</div>'+note(s.reason)+
    line("Confirmed in bank",money(s.bank_cad))+line("Upcoming bills",money(s.obligations_cad))+
    line("Protected",money(s.protected_cad))+line("Safe surplus",money(s.surplus_cad))+'</div>'+
    pending(data)+(s.configured?calendarView(data):settings(data))+schedules(data,"job")+schedules(data,"bill")+
    (s.configured?settings(data):calendarView(data))+goals(data);
}

function holdingFields(kind, item={}) {
  const opening = kind==="opening" || kind==="correct";
  return field("symbol","Ticker",item.symbol,"text",'required maxlength="20" autocapitalize="characters"')+
    choices("market","Listing",["CA","US"],item.market||"CA")+
    note("Include .TO, .V, .CN or .NE for Canada. US uses USD and Canada uses CAD.")+
    field("account","Account nickname",item.account||"Brokerage","text","required")+
    field("quantity",kind==="split"?"Ratio · new shares per old share":kind==="correct"?"Current quantity · 0 to remove":"Quantity",
      item.quantity,"number","required")+
    (kind==="split" ? "" : field("price",opening?"Average cost per share":"Price per share",item.avg_cost,"number","required")+
      field("fee",kind==="correct"?"Additional fees not in cost":"Total fees",0))+
    (opening || kind==="buy" ?
      choices("intent","Purpose",["long","trade"],item.intent)+
      field("sector","Sector, if known",item.sector,"text")+
      field("date_paid","Purchase date, if known",item.date_paid,"date")+
      field("horizon","How long do you plan to hold?",item.horizon,"text")+
      field("risk","Trade downside · CAD",item.risk??0) : "");
}

function brokerageActivity(data) {
  const types = [["buy","Record a buy"],["sell","Record a sale"],["dividend","Record a dividend"],
    ["deposit","External deposit"],["withdrawal","Withdrawal"],["split","Stock split"],["fee","Broker fee"],["fx","Currency exchange"]];
  return '<h2>Broker activity</h2>'+note("Record actual transactions in order. This journal cannot place trades or move money.")+
    types.map(([kind,label])=>{
      let body = ["buy","sell","split"].includes(kind) ? holdingFields(kind) :
        choices("currency",kind==="fx"?"Currency paid":"Currency",["CAD","USD"])+
        field("amount",kind==="fx"?"Amount converted":"Amount","","number","required")+
        (kind==="fx" ? field("received","Amount actually received in the other currency","","number","required") : "")+
        (kind==="fee" ? "" : field("fee","Fee in selected currency",0));
      if (kind==="buy" && data.active_plans.length) {
        body += '<label>Finish a tracked setup?<select name="setup_id"><option value="">No, use free cash</option>'+
          data.active_plans.map(p=>'<option value="'+p.id+'">'+esc(p.listing_id)+'</option>').join("")+'</select></label>'+
          note("Selecting a matching setup ends tracking and releases its hold. Record any remaining partial fills separately.");
      }
      if (kind==="sell") body += note("Proceeds are unsettled until you mark them cleared.");
      if (kind==="deposit") body = note("For money outside these balances only. Record pay transfers in Plan so they aren’t counted twice.")+body;
      return disclosure(label,event(kind,body,"Record "+kind));
    }).join("");
}

function performance(data) {
  return '<h2>Performance</h2>'+note("FIFO lots in each account, including buy and sale fees. Opening history may be incomplete. Missing dates use ledger order, with undated openings first. These are not tax figures.")+
    Object.entries(data.performance).map(([cur,p])=>disclosure(cur+" · "+money(p.realized,cur)+" realized",
      line("Realized P/L",money(p.realized,cur))+line("Unrealized P/L",money(p.unrealized,cur))+
      line("Net distributions",money(p.distributions,cur))+line("Net external flows",money(p.flows,cur))+
      line("Fees recorded",money(p.fees,cur))+line("Priced holdings",p.priced+" / "+p.held)+
      note("Unrealized P/L needs a reliable mark on every holding. See a position for the source date."))).join("")+
    disclosure("Transaction ledger · "+data.ledger.length,data.ledger.map(item=>{
      const when = stampTime(item.recorded*1000);
      return '<div class="money-item"><b>'+esc(item.kind)+" "+esc(item.symbol)+'</b>'+
        note(esc(when)+" Toronto · "+esc(item.ref||item.account))+
        (item.quantity ? line("Shares or ratio",qty(item.quantity)) : "")+
        (item.price ? line("Price",money(item.price,item.currency)) : "")+
        (item.kind==="settle" ? line("Cleared",money(item.amount,item.currency)) : line("Cash or pay",money(item.amount+item.tips,item.currency)))+
        (item.fee ? line("Fee",money(item.fee,item.currency)) : "")+
        (item.received ? line("Received",money(item.received,item.currency==="CAD"?"USD":"CAD")) : "")+
        note("ID "+esc(item.id))+'</div>';
    }).join("") || note("No transactions recorded."));
}

function portfolio(data) {
  const s = data.summary;
  return '<h1>Portfolio</h1><div class="money-hero"><div class="eyebrow">FREE BROKERAGE CASH</div>'+
    '<div class="money-lead">'+money(s.free_cad)+'</div>'+
    line("Settled CAD",money(s.settled_cad))+line("Reserved",money(s.reserved_cad))+
    line("Free USD",money(s.free_usd,"USD"))+line("Settled USD",money(s.settled_usd,"USD"))+
    (s.settled_usd && !s.fx ? note("USD kept separate. Confirm today’s FX rate in Plan.") : "")+
    line("Trade budget left",money(s.trade_budget_cad))+line("Long-term budget left",money(s.long_cad))+
    (s.paused ? '<div class="money-alert">Entries paused · '+esc(s.pause_reason)+'</div>' :
    line("Available loss budget",money(Math.min(s.risk_cad,s.remaining_open_risk_cad,s.remaining_monthly_risk_cad))))+
    '<button data-plan type="button">Edit cash & limits</button></div>'+
    pending(data)+'<h2>Holdings</h2>'+
    (data.positions.map((item,index)=>'<div class="money-item">'+
      line('<button type="button" class="money-stock" data-holding="'+index+'">'+esc(item.symbol)+'</button>',qty(item.quantity)+' × '+money(item.avg_cost,item.currency))+
      note(esc(item.account)+" · "+(item.intent==="long"?"Long term":"Trade")+" · "+(item.opening?"Opening balance":"Recorded fill"))+
      (item.last_price ? line("Unrealized",money((item.last_price-item.avg_cost)*item.quantity,item.currency))+note("Mark · "+esc(stampTime(item.as_of))) : note("Current value unavailable. Run a holdings review to update research."))+
      (item.opening ? disclosure("Correct opening position",event("correct",hidden("ref",item.id)+holdingFields("correct",item),"Save correction")) : "")+'</div>').join("") ||
      note("Add what you already own. No cash will be deducted for opening holdings."))+
    disclosure("Add a holding",event("opening",holdingFields("opening"),"Save holding"))+
    disclosure("Import holdings from CSV",note("One row per lot. Required header")+ '<code>symbol,market,currency,account,quantity,price</code>'+
      note("Use CA or US. Optional columns include date_paid (YYYY-MM-DD), fee, sector, intent (long or trade), horizon and risk.")+
      form("csv",'<label>Choose a CSV file<input required type="file" name="csv" accept=".csv,text/csv"></label><div data-preview></div>',"Preview import"))+
    brokerageActivity(data)+performance(data);
}

export async function renderMoney(root, ctx, mode) {
  const view = document.createElement("section");
  view.className = "money-view";
  root.replaceChildren(view);
  view.setAttribute("aria-busy","true");
  view.innerHTML=note("Checking your ledger…");
  const data=await ctx.api("/money");
  if (!view.isConnected) return;
  view.removeAttribute("aria-busy");
  let current = data;
  let previewText;
  function paint(next) {
    current = next;
    previewText = null;
    view.innerHTML = mode==="plan" ? plan(current) : portfolio(current);
  }
  paint(data);
  view.addEventListener("click",e=>{
    const action=e.target.closest("button");
    if (!action) return;
    if (action.hasAttribute("data-plan")) ctx.go("plan");
    if (action.hasAttribute("data-holding")) {
      const item=current.positions[+action.dataset.holding];
      ctx.stock(item.symbol,item.market);
    }
  });
  view.addEventListener("change",e=>{
    if (e.target.type==="file") {
      previewText=null;
      e.target.form.querySelector("[data-preview]").replaceChildren();
      e.target.form.querySelector("button").textContent="Preview import";
    }
  });
  view.addEventListener("submit",async e=>{
    const target = e.target;
    const path = target.dataset.endpoint;
    if (!path) return;
    e.preventDefault();
    const alert = target.querySelector("[role=alert]"), button = target.querySelector("button");
    if (button.disabled) return;
    button.disabled=true;
    alert.hidden=true;
    const fields=new FormData(target);
    let body=Object.fromEntries([...fields].filter(([,v])=>v!==""));
    const post=()=>ctx.api("/money/"+path,{method:"POST",body});
    try {
      if (path==="csv") {
        const file=fields.get("csv");
        if (file.size>100000) throw Error("Choose a CSV under 100 KB.");
        const text=await file.text();
        body={text,commit:text===previewText};
        if (!body.commit) {
          const {rows,duplicates}=await post();
          target.querySelector("[data-preview]").innerHTML=rows.map((r,i)=>
            line(esc(r.symbol)+" · "+esc(r.account),qty(r.quantity)+" × "+money(r.price,r.currency))+
            (duplicates.includes(i+2) ? note("Duplicate on row "+(i+2)):"")).join("");
          if (duplicates.length) throw Error("Remove duplicates and select the corrected file.");
          previewText=text;
          button.textContent="Import "+rows.length+" holdings";
          return;
        }
      }
      if (target.querySelector('[name="goals"]')) body.goals=fields.getAll("goals");
      if (body.market) body.currency=body.market==="CA"?"CAD":"USD";
      const saved=await post();
      if (!view.isConnected) return;
      paint(saved);
      ctx.toast("Saved to your plan");
      view.scrollIntoView({block:"start"});
    } catch(error) {
      alert.hidden=false;
      alert.textContent=error.message || "Couldn’t save. Check the details and try again.";
      alert.scrollIntoView({block:"center"});
    } finally {
      button.disabled=false;
    }
  });
}
