/* Reconstruct normalized inputs from the pinned public CSV sources.
   Node 18+; actual network access necessary. No market data distributed. */
const fs=require("node:fs"),crypto=require("node:crypto");
(async()=>{
 const manifest=JSON.parse(fs.readFileSync("sources.json","utf8"));
 fs.mkdirSync("data",{recursive:true});let i=0;
 for(const task of manifest.filter(x=>x.status==="downloaded")){
  const r=await fetch(task.url);if(!r.ok)throw Error(task.symbol+" HTTP "+r.status);
  const rows=[];for(const line of (await r.text()).split(/\r?\n/)){
   let p=line.split(","),date=p[0],o,h,l,c,adj;
   if(task.type==="spyRaw"){const a=date.split("/");if(a.length!==3)continue;date=a[2]+"-"+a[1].padStart(2,"0")+"-"+a[0].padStart(2,"0");[c,o,h,l]=p.slice(1,5).map(Number);adj=c;}
   else if(task.type==="spyAdj"){[c,h,l,o]=p.slice(1,5).map(Number);adj=c;}
   else{[o,h,l,c,adj]=p.slice(1,6).map(Number);}
   if(!/^\d{4}-\d{2}-\d{2}$/.test(date)||date<"2013-01-01"||date>"2024-03-08")continue;
   if(![o,h,l,c].every(x=>Number.isFinite(x)&&x>0)||h<Math.max(o,c,l)-1e-6||l>Math.min(o,c)+1e-6){rows.push(date+",NaN,NaN,NaN");continue;}
   rows.push([date,o,c,Number.isFinite(adj)&&adj>0?adj:"NaN"].join(","));
  }
  const file="Date,Open,Close,AdjClose\n"+rows.join("\n")+"\n";
  const sha=crypto.createHash("sha256").update(file).digest("hex");
  if(sha!==task.sha256)throw Error("Checksum mismatch "+task.symbol+"; do not score inconsistent inputs.");
  fs.writeFileSync("data/"+task.symbol+".csv",file);console.log(++i,task.symbol,"verified");
 }
})().catch(e=>{console.error(e);process.exitCode=1});
