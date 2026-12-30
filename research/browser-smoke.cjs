const {chromium,webkit}=require("playwright"),http=require("node:http"),fs=require("node:fs"),path=require("node:path"),assert=require("node:assert/strict");
const root=path.resolve(__dirname,"../docs"),server=http.createServer((req,res)=>{
 const file=path.join(root,req.url.split("?")[0]==="/"?"index.html":req.url.split("?")[0]);
 if(!file.startsWith(root)||!fs.existsSync(file)){res.writeHead(404);res.end();return;}
 res.setHeader("Content-Type",file.endsWith(".html")?"text/html":file.endsWith(".js")?"text/javascript":"application/octet-stream");res.end(fs.readFileSync(file));
});
(async()=>{
 await new Promise(r=>server.listen(0,"127.0.0.1",r));const port=server.address().port;
 const engine=process.env.BROWSER_ENGINE||"webkit";
 const browser=engine==="webkit"?await webkit.launch({headless:true}):await chromium.launch({headless:true,...(process.env.CHROMIUM_EXECUTABLE?{executablePath:process.env.CHROMIUM_EXECUTABLE}:{}),args:["--no-sandbox"]});
 const page=await browser.newPage({viewport:{width:Number(process.env.VIEWPORT_WIDTH||390),height:844},deviceScaleFactor:1,serviceWorkers:"block"});
 const errors=[];page.on("pageerror",e=>errors.push(e.message));
 const bars=[];for(let i=800;i>=1;i--){const d=new Date(Date.now()-i*86400000);if(![0,6].includes(d.getUTCDay())){const c=100+bars.length*.045+Math.sin(bars.length/11);bars.push({t:d.toISOString().slice(0,10),o:c-.1,h:c+1,l:c-1,c,v:2000000});}}
 await page.route("**/*",async route=>{
  const url=route.request().url(),decoded=decodeURIComponent(url);
  if(url.startsWith("http://127.0.0.1:"))return route.continue();
  if(decoded.includes("stockanalysis.com/api/symbol/")&&decoded.includes("/history?"))return route.fulfill({status:200,headers:{"access-control-allow-origin":"*"},contentType:"application/json",body:JSON.stringify({status:200,data:bars})});
  return route.fulfill({status:503,body:"unavailable"});
 });
 try{
  await page.goto("http://127.0.0.1:"+port+"/");
  if(process.env.DEBUG_BROWSER){console.log("URL",page.url(),"errors",errors,"buttons",await page.locator("button").allTextContents()); console.log("body",(await page.locator("body").innerText()).slice(0,1600));}
  await page.locator("#tabs button").filter({hasText:/NEXUS/i}).click({timeout:10000});
  await page.getByText("Measured, not guessed",{exact:true}).waitFor();
  assert.equal(await page.locator("#fwExport").count(),1);assert.equal(await page.locator("#fwRefresh").count(),1);
  assert.equal(await page.locator("#fwStudyScan").count(),1);
  await page.getByText("Not enough future evidence",{exact:true}).waitFor();
  await page.locator("#tabs button").filter({hasText:/RESEARCH/i}).click();
  await page.locator("#ticker").fill("AAPL");
  await page.locator("#ticker").press("Enter");
  await page.getByText("Next 10 completed sessions",{exact:true}).waitFor({timeout:20000});
  const content=await page.locator("#researchOut").innerText();assert.match(content,/No validated directional forecast/);
  assert.match(content,/Historical matched samples/);
  assert.match(content,/Daily bars \/ adjusted close/);
  await page.waitForFunction(()=>{const plot=document.querySelector('section[aria-label="Historical price chart and hypothetical trading levels"] svg.history-plot');if(!plot)return false;const box=plot.getBoundingClientRect();return plot.querySelectorAll(".history-candle").length===42&&box.width>200&&box.height>120;});
  assert.ok(await page.locator(".plan-levels").first().isVisible(),"full level legend");
  assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth<=window.innerWidth),true);
  let count=await page.evaluate(()=>JSON.parse(localStorage.getItem("ss_forecast_observations_v1")||"[]").length);
  assert.ok(count>0,"live-path fixture should create frozen local observation");
  assert.ok(await page.evaluate(()=>JSON.parse(localStorage.getItem("ss_forecast_observations_v1")).some(x=>x.study==="form4-incremental-v1")),"new observation is tagged for prospective study");
  assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth<=window.innerWidth),true);
  await page.locator("#tabs button").filter({hasText:/NEXUS/i}).click();
  await page.getByText("Measured, not guessed",{exact:true}).waitFor();
  assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth<=window.innerWidth),true);
  assert.equal(errors.length,0,errors.join("\n"));
  console.log("Mobile "+engine+" "+await browser.version()+" "+page.viewportSize().width+"px: 42 visible OHLC candles, level legend, live-path mocked Research, forward panel, local observation, NEXUS ledger, no overflow or uncaught page errors. Synthetic fixture, not actual iPhone or live-provider verification.");
 }finally{await browser.close();server.close();}
})().catch(e=>{console.error(e);server.close();process.exitCode=1;});
