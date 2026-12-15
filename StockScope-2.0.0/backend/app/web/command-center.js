/* StockScope Command Center UI — demo-only until backed by verified live agent APIs. */
(() => {
  "use strict";
  const css = `
  #command-page{color:#e7f0ec;background:#0a0a0a;border:1px solid #244338;border-radius:18px;padding:18px;margin:12px 0;font-family:ui-monospace,SFMono-Regular,Menlo,monospace}
  #command-page *{box-sizing:border-box} .cc-head{display:flex;justify-content:space-between;align-items:center;gap:12px;flex-wrap:wrap}
  .cc-kicker{font-size:10px;letter-spacing:.18em;color:#8aa79a}.cc-title{font-size:clamp(22px,4vw,32px);margin:5px 0;color:#e7f0ec}
  .cc-demo{font-size:10px;letter-spacing:.12em;color:#e6b35a;border:1px solid #725a2d;padding:6px 9px;border-radius:5px}
  .cc-grid{display:grid;grid-template-columns:repeat(12,minmax(0,1fr));gap:10px;margin-top:14px}
  .cc-card{background:#101613;border:1px solid #244338;border-radius:10px;padding:13px;min-width:0}
  .cc-span-8{grid-column:span 8}.cc-span-4{grid-column:span 4}.cc-span-6{grid-column:span 6}.cc-span-12{grid-column:span 12}
  .cc-label{font-size:10px;letter-spacing:.12em;color:#8aa79a;text-transform:uppercase}.cc-value{font-size:24px;font-weight:700;margin:8px 0;color:#e7f0ec}
  .cc-muted{font-size:11px;color:#91a49a;line-height:1.55}.cc-mint{color:#3ddc97}.cc-amber{color:#e6b35a}
  .cc-agents{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:8px;margin-top:10px}
  .cc-agent{padding:10px;border:1px solid #29473a;border-radius:8px;background:#0c110e}.cc-agent strong{display:block;font-size:12px;margin:5px 0}
  .cc-dot{display:inline-block;width:7px;height:7px;border-radius:50%;background:#3ddc97;margin-right:6px}
  .cc-fleet{height:170px;position:relative;display:flex;align-items:center;justify-content:center;overflow:hidden}
  .cc-hub{border:1px solid #3ddc97;border-radius:50%;width:94px;height:94px;display:flex;align-items:center;justify-content:center;text-align:center;color:#3ddc97;font-size:11px;box-shadow:0 0 28px #3ddc9720}
  .cc-orbit{position:absolute;border:1px solid #3ddc9730;border-radius:50%;width:250px;height:145px}
  .cc-node{position:absolute;background:#142019;border:1px solid #3a6651;border-radius:6px;padding:5px 7px;font-size:9px;color:#d4e4db}
  .cc-n1{top:6px;left:8%}.cc-n2{top:6px;right:8%}.cc-n3{bottom:7px;left:5%}.cc-n4{bottom:7px;right:5%}.cc-n5{top:45%;left:2%}.cc-n6{top:45%;right:2%}
  .cc-bar{height:5px;background:#1e2c24;border-radius:5px;overflow:hidden;margin:8px 0}.cc-bar i{display:block;height:100%;background:#3ddc97}
  .cc-table{width:100%;border-collapse:collapse;font-size:11px}.cc-table td,.cc-table th{padding:8px 5px;border-bottom:1px solid #203329;text-align:left}.cc-table th{color:#8aa79a;font-weight:500}
  .cc-alert{padding:8px 0;border-bottom:1px solid #203329;font-size:11px}.cc-foot{border-top:1px solid #244338;margin-top:14px;padding-top:10px;display:flex;gap:12px;flex-wrap:wrap;font-size:10px;color:#8aa79a}
  @media(max-width:620px){#command-page{padding:12px}.cc-span-8,.cc-span-4,.cc-span-6{grid-column:span 12}.cc-agents{grid-template-columns:repeat(2,minmax(0,1fr))}.cc-value{font-size:21px}.cc-fleet{height:150px}.cc-orbit{width:190px}.cc-node{font-size:8px}}
  `;
  const style=document.createElement("style");style.textContent=css;document.head.appendChild(style);
  function mount(){
    const nav=document.querySelector(".tabs"),main=document.getElementById("main-view");
    if(!nav||!main||document.getElementById("command-page"))return;
    const btn=document.createElement("button");btn.className="tab";btn.dataset.tab="command";btn.textContent="Command Center";nav.appendChild(btn);
    const page=document.createElement("section");page.id="command-page";page.className="page";page.hidden=true;
    page.innerHTML=`
      <div class="cc-head"><div><div class="cc-kicker">STOCKSCOPE / MULTI-AGENT SYSTEM</div><h2 class="cc-title">Command Center</h2><div class="cc-muted">Agent fleet · signal intelligence · portfolio risk</div></div><span class="cc-demo">DEMO DATA · NOT LIVE</span></div>
      <div class="cc-grid">
        <div class="cc-card cc-span-8"><div class="cc-label">Agent fleet topology</div><div class="cc-fleet"><div class="cc-orbit"></div><div class="cc-hub">ORCHESTRATOR<br><small>CONTROL</small></div><span class="cc-node cc-n1">SIGNAL</span><span class="cc-node cc-n2">RESEARCH</span><span class="cc-node cc-n3">PORTFOLIO</span><span class="cc-node cc-n4">PEER LAB</span><span class="cc-node cc-n5">REGIME</span><span class="cc-node cc-n6">WATCHLIST</span></div><div class="cc-agents" id="cc-agents"></div></div>
        <div class="cc-card cc-span-4"><div class="cc-label">Signal terminal · AAPL</div><div class="cc-value cc-mint">78 / 100</div><div class="cc-muted">LONG · SWING · DEMO ONLY</div><div class="cc-bar"><i style="width:78%"></i></div><table class="cc-table"><tr><td>Entry</td><td>$192.40</td></tr><tr><td>Stop</td><td>$185.67</td></tr><tr><td>Target</td><td>$208.15</td></tr><tr><td>Risk / reward</td><td>2.34 : 1</td></tr></table><p class="cc-muted">Illustrative generated signal. Not a market quote or trading instruction.</p></div>
        <div class="cc-card cc-span-6"><div class="cc-label">Portfolio monitor · USD equivalent</div><div class="cc-value">$2.41M</div><div class="cc-muted">SYNTHETIC TEST PORTFOLIO · NO BROKERAGE CONNECTION</div><div class="cc-agents"><div><div class="cc-label">Cash weight</div><strong>61.8%</strong></div><div><div class="cc-label">Day change</div><strong class="cc-mint">+0.84%</strong></div><div><div class="cc-label">FX</div><strong>1 USD = 1.37 CAD</strong></div></div></div>
        <div class="cc-card cc-span-6"><div class="cc-label">Research & regime brief</div><strong style="display:block;margin:9px 0">AAPL · Demo research snapshot</strong><p class="cc-muted">Illustrative fundamentals, catalysts and risk factors are shown here to preview the agent output format. Live verified research is not connected to this panel.</p><div class="cc-agents"><div><div class="cc-label">Regime</div><strong class="cc-amber">TRANSITION</strong></div><div><div class="cc-label">Volatility</div><strong>ELEVATED</strong></div></div></div>
        <div class="cc-card cc-span-6"><div class="cc-label">Peer lab</div><table class="cc-table"><thead><tr><th>Ticker</th><th>P/E</th><th>Growth</th><th>Signal</th></tr></thead><tbody><tr><td>AAPL</td><td>29.4</td><td>8.2%</td><td>78</td></tr><tr><td>MSFT</td><td>31.1</td><td>12.4%</td><td>82</td></tr><tr><td>GOOGL</td><td>24.8</td><td>11.1%</td><td>74</td></tr><tr><td>AMZN</td><td>35.2</td><td>14.6%</td><td>80</td></tr></tbody></table></div>
        <div class="cc-card cc-span-6"><div class="cc-label">Watchlist alerts</div><div class="cc-alert"><span class="cc-amber">WARN</span> · NVDA · Unusual volume spike</div><div class="cc-alert"><span class="cc-mint">INFO</span> · TSLA · Price crossed 20-day high</div><div class="cc-alert"><span class="cc-amber">WARN</span> · Portfolio concentration threshold</div></div>
      </div><div class="cc-foot"><span>ENVIRONMENT: DEMO</span><span>MARKET FEED: NOT CONNECTED</span><span>RISK ENGINE: SIMULATED</span><span id="cc-clock"></span></div>`;
    main.appendChild(page);
    const names=["Signal","Research","Portfolio","Peer Lab","Regime","Watchlist"];
    document.getElementById("cc-agents").innerHTML=names.map(n=>'<div class="cc-agent"><span class="cc-dot"></span><span class="cc-muted">COMPLETE · DEMO</span><strong>'+n+'</strong><div class="cc-muted">Contract loaded · mock output</div></div>').join("");
    function open(){document.querySelectorAll("#main-view .page").forEach(p=>p.hidden=true);page.hidden=false;document.querySelectorAll(".tabs .tab").forEach(t=>t.classList.toggle("active",t===btn));}
    btn.addEventListener("click",open);
    document.addEventListener("click",e=>{if(e.target.closest('[data-tab="command"]')){e.preventDefault();open();}});
    const clock=()=>{const el=document.getElementById("cc-clock");if(el)el.textContent="LOCAL TIME "+new Date().toLocaleTimeString();};clock();setInterval(clock,1000);
  }
  if(document.readyState==="loading")document.addEventListener("DOMContentLoaded",mount);else mount();
})();