/* Run on locally obtained CSV data, no network, no optimization. */
const fs=require("node:fs"),path=require("node:path"),vm=require("node:vm");
const ctx={};vm.runInNewContext(fs.readFileSync(path.join(__dirname,"forecast-v1.js"),"utf8")+"\nglobalThis.api={fwSeries,fwHistorical,fwMetrics};",ctx);
const api=ctx.api,dir=process.argv[2]||path.join(__dirname,"sample-data");
function read(f){const [header,...lines]=fs.readFileSync(f,"utf8").trim().split(/\r?\n/),keys=header.toLowerCase().split(",");
 return lines.map(line=>{const p=line.split(",");return {date:p[keys.indexOf("date")],open:Number(p[keys.indexOf("open")]),close:Number(p[keys.indexOf("close")] )};});}
const b=read(path.join(dir,"SPY.csv")).filter(x=>x.date>="2003-01-02"&&x.date<="2007-12-31");
const all=[],raw=[],byStock=[],files=fs.readdirSync(dir).filter(f=>f.endsWith(".csv")&&f!=="SPY.csv").sort();
for(const f of files){
 const rows=api.fwSeries(read(path.join(dir,f)),b),h=api.fwHistorical(rows);all.push(...h.predictions);raw.push(...api.fwHistorical(rows,true).predictions);
 byStock.push({symbol:f.slice(0,-4),...api.fwMetrics(h.predictions),review:h.review,missing:h.missing,train:h.past.length});
}
const dates=new Set(all.map(x=>x.asOf));
console.log(JSON.stringify({window:"2003-01-02 to 2007-12-31",symbols:files.length,benchmarkSessions:b.length,
  distinctSignalDates:dates.size,aggregate:api.fwMetrics(all),rawGapSensitivity:api.fwMetrics(raw),review:byStock.reduce((n,x)=>n+x.review,0),
  missing:byStock.reduce((n,x)=>n+x.missing,0),byStock,limits:"Historical convenience sample, not exchange membership/PIT; unknown corporate action conventions, price-only, correlated signals. Not promotion evidence."},null,2));
