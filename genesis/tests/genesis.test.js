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
 const shellPath=fs.existsSync(path.join(__dirname,"../docs/index.html"))?"../docs/index.html":"../preview.html";
 const html=fs.readFileSync(path.join(__dirname,shellPath),"utf8");
 for(const s of["HOME","OPPORTUNITIES","PORTFOLIO","INTELLIGENCE","GENESIS CHAT","PAPER LAB","CONTROL",
  "safe-area-inset","data-theme","manifest.webmanifest","NO QUALIFYING OPPORTUNITY","localStorage"])
  assert.ok(html.includes(s),"missing "+s);
 const sw=fs.readFileSync(path.join(__dirname,fs.existsSync(path.join(__dirname,"../docs/sw.js"))?"../docs/sw.js":"../sw.js"),"utf8");
 assert.ok(sw.includes("genesis"));
 const man=JSON.parse(fs.readFileSync(path.join(__dirname,fs.existsSync(path.join(__dirname,"../docs/manifest.webmanifest"))?"../docs/manifest.webmanifest":"../manifest.webmanifest"),"utf8"));
 assert.strictEqual(man.display,"standalone");});

for(const v of V.vote_vectors)t("parity votes measurable: "+v.name,()=>{
 const votes=G.gVotes(v.input);assert.deepStrictEqual(votes.map(x=>x.stance),v.expect.stances);
 votes.forEach((x,i)=>{assert.ok(x.metricLabel,"metric label "+x.name);
  if(v.expect.metrics[i]!==null)assert.strictEqual(x.metricValue,v.expect.metrics[i],x.name);});});
for(const v of V.vault_complete_vectors)t("parity vault complete: "+v.name,()=>{
 const r=G.gVaultComplete(v.input);for(const k in v.expect)assert.strictEqual(r[k],v.expect[k],k);});
for(const v of V.coverage_vectors)t("parity coverage display: "+v.name,()=>{
 const r=G.gCoverageDisplay(v.input,v.symbol);assert.strictEqual(r.coverage,v.expect.coverage);
 assert.strictEqual(r.availableCount,v.expect.availableCount);assert.strictEqual(r.total,v.expect.total);
 assert.deepStrictEqual(r.rows.map(x=>x.state),v.expect.states);
 assert.ok(r.institutionalNote.includes(v.expect.note_contains));});
for(const v of V.candidate_vectors)t("parity live candidate: "+v.name,()=>{
 const r=G.gCandidateFromLive(v.result,v.linked,v.vault);
 for(const k in v.expect)assert.strictEqual(r[k],v.expect[k],k);
 assert.strictEqual(G.gDecision(r).version,G.GENESIS_VERSION);});
for(const v of V.relay_vectors)t("parity relay decision: "+v.name,()=>{
 const r=G.gRelayDecision(v.state,v.now);assert.strictEqual(r.action,v.expect.action);
 assert.strictEqual(r.waitMs,v.expect.waitMs);});
for(const v of V.yahoo_vectors)t("parity yahoo parse: "+v.name,()=>{
 const r=G.gParseYahooChart(v.input);
 if(v.expect.error_contains)assert.ok(r.error.includes(v.expect.error_contains));
 else for(const k in v.expect)assert.strictEqual(r[k],v.expect[k],k);});
t("live wiring present in built shell (relays/cooldown/cache/vault/notifications)",()=>{
 const shellPath=fs.existsSync(path.join(__dirname,"../docs/index.html"))?"../docs/index.html":"../preview.html";
 const html=fs.readFileSync(path.join(__dirname,shellPath),"utf8");
 for(const x of["corsproxy.site","COOLDOWN","USE_CACHE","UNAVAILABLE","emergency","Notifications","email","13F","SEDAR","metric"])
  assert.ok(html.toLowerCase().includes(x.toLowerCase()),"missing "+x);});
console.log(`\n${n} JS tests passed`);
