const assert=require("assert"),fs=require("fs"),path=require("path");
const G=require("../src/genesis-core.js");
const V=JSON.parse(fs.readFileSync(path.join(__dirname,"../spec/parity-vectors.json"),"utf8"));
let n=0;const t=(name,fn)=>{fn();n++;console.log("ok -",name);};
for(const v of V.decision_vectors)t("parity decision: "+v.name,()=>{
 const d=G.gDecision(v.input);assert.strictEqual(d.verdict,v.expect.verdict);
 assert.strictEqual(d.vetoed,v.expect.vetoed);assert.deepStrictEqual(d.vetoCodes,v.expect.veto_codes);});
for(const v of V.vault_vectors)t("parity vault: "+v.name,()=>{
 const r=G.gVault(v.input);assert.strictEqual(r.contributedCAD,v.expect.contributedCAD);
 assert.strictEqual(r.scenarios[0].valueCAD,v.expect.cashScenarioCAD);});
for(const v of V.paper_vectors)t("parity paper: "+v.name,()=>{
 const r=G.gPaperTrade(v.input);assert.strictEqual(r.ok,v.expect.ok);
 if(v.expect.totalCAD!==undefined)assert.strictEqual(r.totalCAD,v.expect.totalCAD);
 if(v.expect.cashAfterCAD!==undefined)assert.strictEqual(r.cashAfterCAD,v.expect.cashAfterCAD);
 if(v.expect.shares!==undefined)assert.strictEqual(r.shares,v.expect.shares);});
for(const v of V.scanner_vectors)t("parity scanner: "+v.name,()=>{
 const r=G.gScan(v.input);assert.deepStrictEqual(r.qualifying,v.expect.qualifying);
 assert.deepStrictEqual(r.ranked.map(x=>x.symbol),v.expect.ranked);
 assert.strictEqual(r.alternatives.length,v.expect.alternatives_count);});
t("9 services, sentinel present",()=>{assert.strictEqual(G.GENESIS_SERVICES.length,9);
 assert.ok(G.GENESIS_SERVICES.some(s=>s[0]==="SENTINEL"));assert.strictEqual(G.gVotes({}).length,9);});
t("default verdict is NO QUALIFYING OPPORTUNITY",()=>
 assert.strictEqual(G.gDecision().verdict,"NO QUALIFYING OPPORTUNITY"));
t("ledger chain verifies + tamper detected",()=>{let l=[];
 l=G.gLedgerAppend(l,{ts:"2026-12-27T08:15:03Z",decision:"NO_TRADE_CASH"});
 l=G.gLedgerAppend(l,{ts:"2026-12-27T08:16:03Z",decision:"NO_TRADE_CASH"});
 assert.strictEqual(G.gLedgerVerify(l).ok,true);
 const bad=l.map(e=>({...e}));bad[0].verdict="PAPER CANDIDATE — UNTESTED";
 assert.strictEqual(G.gLedgerVerify(bad).ok,false);});
t("paper portfolios: 5 frozen, prospective start, no fabricated elapsed",()=>{
 const p=G.gPaperPortfolios();assert.strictEqual(p.length,5);
 assert.deepStrictEqual(p.map(x=>x.name),["original","phoenix","genesis","passive","risk-matched"]);
 assert.strictEqual(G.gElapsedDays(Date.parse(G.GENESIS_PAPER_START_UTC)),0);});
t("sizing: whole shares + cap honesty",()=>{const s=G.gSize({cashCAD:750,priceCAD:300,maxPositionPct:25});
 assert.strictEqual(s.wholeShares,0);assert.ok(s.note.includes("exceeds"));});
t("built PWA shell: nav, manifest, sw, safe-area, themes",()=>{
 const html=fs.readFileSync(path.join(__dirname,"../docs/index.html"),"utf8");
 for(const s of["HOME","OPPORTUNITIES","PORTFOLIO","INTELLIGENCE","GENESIS CHAT","PAPER LAB","CONTROL",
  "safe-area-inset","data-theme","manifest.webmanifest","NO QUALIFYING OPPORTUNITY","localStorage"])
  assert.ok(html.includes(s),"missing "+s);
 const sw=fs.readFileSync(path.join(__dirname,"../docs/sw.js"),"utf8");
 assert.ok(sw.includes("genesis-rc1"));
 const man=JSON.parse(fs.readFileSync(path.join(__dirname,"../docs/manifest.webmanifest"),"utf8"));
 assert.strictEqual(man.display,"standalone");});
console.log(`\n${n} JS tests passed`);
