// The only value persisted by this module is a random, non-authorizing installation id.
const DEVICE = "stockscope.installation";
const CATEGORIES = {
  private: "Hide stock names on my lock screen", risk: "Portfolio risk",
  plans: "Saved setups", watch: "Watchlist changes", opportunities: "New paper opportunities",
  custom: "Custom alerts", morning: "Morning plan", closing: "After-close review",
  payday: "Pay reminders", weekly: "Weekly scorecard"
};
const options = {
  price_above: "Price at or above", price_below: "Price at or below",
  rsi_above: "RSI at or above", rsi_below: "RSI at or below", macd_cross_up: "MACD cross up",
  macd_cross_down: "MACD cross down", unusual_volume: "Unusual volume", news: "Material news"
};
const stamp = t => t ? new Date(t * 1000).toLocaleString("en-CA", {
  timeZone: "America/Toronto", month: "short", day: "numeric", hour: "numeric", minute: "2-digit"
}) : "—";
let registration;
let preparing;

export function prepareAlerts() {
  if (!window.isSecureContext || !navigator.serviceWorker) return;
  preparing ||= navigator.serviceWorker.register("./sw.js", {updateViaCache: "none"})
    .then(() => navigator.serviceWorker.ready)
    .then(worker => {registration = worker; return worker;})
    .catch(() => {preparing = null;});
  return preparing;
}

function bytes(text) {
  const raw = atob(text.replaceAll("-", "+").replaceAll("_", "/").padEnd(Math.ceil(text.length / 4) * 4, "="));
  return Uint8Array.from(raw, c => c.charCodeAt(0));
}

export async function revokePush(ctx) {
  let id;
  try { id = localStorage.getItem(DEVICE); } catch { return; }
  if (!id) return;
  const worker = registration || await navigator.serviceWorker?.getRegistration();
  const sub = await worker?.pushManager?.getSubscription().catch(() => null);
  await sub?.unsubscribe().catch(() => false);
  await ctx.api("/monitor/subscription/" + id, {method:"DELETE"});
  localStorage.removeItem(DEVICE);
  await navigator.clearAppBadge?.().catch(() => {});
}

function issue(state) {
  if (!window.isSecureContext) return "Web Push requires HTTPS.";
  if (!("PushManager" in window && "Notification" in window))
    return "This browser doesn’t offer Web Push here. Your inbox is available.";
  if (Notification.permission === "denied")
    return "Permission denied. Allow notifications in Settings, then enable alerts again.";
  if (!state.public_key) return "Push isn’t configured on the server. Use the inbox for now.";
  if (!registration?.pushManager) return "Preparing notifications. Check again in a moment.";
  return "";
}

async function enable(ctx, state) {
  // Call subscribe directly in the button handler, before any permission-losing await.
  const subscription = await registration.pushManager.subscribe({
    userVisibleOnly: true, applicationServerKey: bytes(state.public_key)
  });
  try {
    const installation = localStorage.getItem(DEVICE) || crypto.randomUUID();
    localStorage.setItem(DEVICE, installation);
    await ctx.api("/monitor", {method:"PUT",body:{...state.settings, enabled:true}});
    await ctx.api("/monitor/subscription", {method:"POST",body:{installation,subscription:subscription.toJSON()}});
  } catch (error) {
    await subscription.unsubscribe().catch(() => false);
    throw error;
  }
}

function renderPreferences(p) {
  const hour = (name,label,min=0,max=23) => `<label>${label}
    <input type="number" min="${min}" max="${max}" name="${name}" value="${p[name]}" required></label>`;
  return `<details class="panel"><summary>Delivery &amp; quiet hours</summary>
    <form class="stack" data-settings>
      <p>Times are Toronto hours, from 0 to 23. Use the same start and end to turn quiet hours off. Quiet updates stay in your inbox.</p>
      <label>Send notifications<select name="frequency">${Object.entries({changes:"On changes and digests",digest:"Digests and reminders",inbox:"Inbox only"})
        .map(([value,text]) => `<option value="${value}" ${p.frequency===value?"selected":""}>${text}</option>`).join("")}</select></label>
      ${hour("quiet_start","Quiet from")}${hour("quiet_end","Until")}${hour("morning_hour","Morning plan hour",5,11)}
      ${Object.entries(CATEGORIES).map(([key,label]) => `<label class="row">${label}
        <input type="checkbox" name="${key}" ${p[key]?"checked":""}></label>`).join("")}
      <button class="primary">Save preferences</button>
    </form></details>`;
}

function renderRules(rules, esc) {
  return `<details class="panel"><summary>Custom alerts · ${rules.length}</summary>
    ${rules.map(r => `<div class="row"><span>${esc(r.symbol)} · ${esc(r.market)}<br>
      ${esc(options[r.kind] || r.kind)} ${esc(r.threshold ?? "")}</span><button data-remove="${r.id}">Remove</button></div>`).join("")}
    <form class="stack" data-rule>
      <label>Symbol<input name="symbol" required maxlength="20" autocapitalize="characters" placeholder="Ticker with venue suffix"></label>
      <label>Market<select name="market"><option>US</option><option>CA</option></select></label>
      <label>Alert me about<select name="kind">${Object.entries(options).map(([value,label]) =>
        `<option value="${value}">${label}</option>`).join("")}</select></label>
      <label>Threshold<input name="threshold" required type="number" min="0.0001" step="any" inputmode="decimal"></label>
      <button>Add custom alert</button>
    </form></details>`;
}

function renderItems(items,esc) {
  return items.map(item => `<button data-event="${item.id}" class="stack" style="text-align:left;white-space:normal">
    <span class="eyebrow">${item.opened ? "Read" : "Unread"} · ${stamp(item.created)}${item.expires < Date.now()/1000 ? " · Expired" : ""}</span>
    <span>${esc(item.body)}</span><span class="muted">${esc(item.delivery || "Inbox only")} · Review ›</span></button>`).join("");
}

export async function renderAlerts(root,ctx) {
  const {api,esc,toast} = ctx;
  const refresh = () => root.isConnected && renderAlerts(root,ctx);
  prepareAlerts();
  const [state,inbox,rules] = await Promise.all([api("/monitor"),api("/monitor/inbox"),api("/alerts")]);
  if (!root.isConnected) return;
  const {settings:p,status:s} = state;
  let id;
  try { id = localStorage.getItem(DEVICE); } catch { /* inbox only */ }
  if (id && window.Notification?.permission === "denied") {
    await revokePush(ctx).catch(() => {});
    id = null;
  }
  const issueText = issue(state);
  const elapsed = s.cadence_seconds ? Math.round(s.cadence_seconds / 60) + " min" : "pending";
  root.innerHTML = `<div class="stack">
    <div class="row"><h1>Alerts</h1><button data-refresh>Refresh</button></div>
    <div class="panel stack">
      <span class="eyebrow">Monitoring · ${esc(s.state)}</span>
      ${p.enabled ? `<div>Last job ${stamp(s.last_success)}<br>Expected next job ${stamp(s.next_check)}</div>
        <div class="muted">Toronto · ${s.covered} of ${s.requested} listings due checked · ${elapsed} between jobs · ${s.missed_cycles} missed.
        Jobs are overdue after ${s.overdue_seconds/60} minutes. Quotes may be delayed separately.</div>`
        : "<p>Check my holdings, watchlist, setups, paydays and potential opportunities on the server.</p>"}
      ${issueText ? `<div>${esc(issueText)}</div>` : `<button class="primary" data-enable>${id?"Re-register alerts":"Enable alerts"}</button>`}
      ${p.enabled ? `<button data-test>Send test alert</button>
        ${id ? '<button data-unsubscribe>Unsubscribe this device</button>' : ""}
        <button data-toggle>Stop monitoring everywhere</button>` :
        '<button data-toggle>Enable inbox monitoring</button>'}
      <details><summary>iPhone setup &amp; delivery</summary>
        <p>In Safari, tap Share → Add to Home Screen → Open as Web App → Add. Open the icon and sign in with the same account. Choose Enable alerts, then Allow.</p>
        <p>${s.devices} registered devices. Provider acceptance doesn’t prove a notification reached your screen. Check Focus and notification permissions.</p>
        <p>Balances and pay details stay private. Time-sensitive alerts expire. Delivery times vary.</p></details>
    </div>
    <h2>Inbox · ${inbox.unread} unread</h2>
    <div class="stack" data-items>${renderItems(inbox.items,esc) || '<p class="muted">No updates yet. New alerts will appear here.</p>'}</div>
    <button data-older ${inbox.items.length < 40 ? "hidden" : ""}>Older updates</button>
    ${renderPreferences(p)}${renderRules(rules.items,esc)}
  </div>`;
  const find = selector => root.querySelector(selector);
  const guard = async action => {
    try { await action(); }
    catch (error) { toast(error.name==="NotAllowedError" ? "Permission denied. Use the inbox or allow notifications in Settings." : error.message); }
  };
  const open = async event => {
    const item = await api("/monitor/inbox/" + event,{method:"POST"});
    if (!root.isConnected) return;
    ctx.refreshBell();
    if (!item.current) toast("Expired. Check the latest assessment before acting.");
    if (item.symbol) return ctx.stock(item.symbol,item.market);
    if (["payday","weekly"].includes(item.category)) return ctx.go("plan");
    if (["morning","closing"].includes(item.category)) return ctx.go("today");
    return refresh();
  };
  let before = inbox.items.at(-1)?.created;
  find("[data-items]").onclick = e => {
    const item = e.target.closest("[data-event]");
    if (item) guard(() => open(item.dataset.event));
  };
  find("[data-older]").onclick = e => guard(async () => {
    const {items} = await api("/monitor/inbox?before=" + before);
    before = items.at(-1)?.created;
    find("[data-items]").insertAdjacentHTML("beforeend",renderItems(items,esc));
    e.target.hidden = items.length < 40;
  });
  const click = (selector, action) => {
    const button = find(selector);
    if (button) button.onclick = () => guard(async () => {
      button.disabled = true;
      try { await action(); await refresh(); }
      finally { button.disabled = false; }
    });
  };
  click("[data-refresh]", async () => ctx.refreshBell());
  click("[data-enable]", () => enable(ctx,state));
  click("[data-unsubscribe]", () => revokePush(ctx));
  click("[data-toggle]", async () => {
    if (p.enabled && id) await revokePush(ctx);
    await api("/monitor",{method:"PUT",body:{...p,enabled:!p.enabled}});
  });
  click("[data-test]",async () => {
    await api("/monitor/test",{method:"POST"});
    ctx.refreshBell();
    toast("Test added to the inbox. Check delivery below.");
  });
  const form = find("[data-settings]");
  form.onsubmit = e => {
    e.preventDefault();
    guard(async () => {
      const data = new FormData(form);
      const body = {...p,frequency:data.get("frequency")};
      for (const key in CATEGORIES) body[key] = data.has(key);
      for (const key of ["quiet_start","quiet_end","morning_hour"]) body[key] = Number(data.get(key));
      await api("/monitor",{method:"PUT",body});
      toast("Preferences saved.");
      await refresh();
    });
  };
  const rule = find("[data-rule]");
  rule.elements.kind.onchange = e => {
    const threshold = rule.elements.threshold;
    threshold.disabled = !/^(rsi|price)_/.test(e.target.value);
    threshold.parentElement.hidden = threshold.disabled;
  };
  rule.onsubmit = e => {
    e.preventDefault();
    guard(async () => {
      const body = Object.fromEntries(new FormData(rule));
      if (body.threshold) body.threshold = Number(body.threshold);
      await api("/alerts",{method:"POST",body});
      toast(p.enabled ? "Rule saved." : "Rule saved. Enable monitoring to receive alerts.");
      await refresh();
    });
  };
  root.querySelectorAll("[data-remove]").forEach(btn => btn.onclick = () => guard(async () => {
    await api("/alerts/" + btn.dataset.remove,{method:"DELETE"});
    await refresh();
  }));
  const deep = location.hash.match(/^#alerts\?id=([0-9a-f]{32})$/);
  if (deep) {
    history.replaceState(history.state,"","#alerts");
    await guard(() => open(deep[1]));
  }
}
