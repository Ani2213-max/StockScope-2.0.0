/* Convert a verified review run to display-only data. Input prices, raw downloads,
   per-date studies, ledger rows and user preferences stay outside the web release. */
"use strict";
const fs=require('node:fs'),path=require('node:path'),z=require('node:zlib'),E=require('./engine.js');
function prepare(dir){
 const load=name=>{
   const f=fs.readFileSync(path.join(dir,name));
   return JSON.parse(name.endsWith(".gz")?z.gunzipSync(f):f);
 };
 const raw=load('preview.json.gz'),scans=load('screener.json.gz');
 const result={before:raw.before,markets:{},scans,paired:load("paired.json"),
   checks:load('independent.json').forecasts,study:load('study.json')};
 for(const code of ['US','CA']){
   const m=raw.markets[code],d=E.archive(m,raw.before).data;
   const panel={calendar:m.calendar,feeds:{},display:{},asof:d.days.at(-1)};
   for(const [s,feed] of Object.entries(m.feeds))panel.feeds[s]={symbol:s,venue:feed.venue};
   for(const symbol of Object.keys(m.calendar.sectors)){
     const x=panel.display[symbol]={};
     for(const h of [5,10,21]){
       const r=E.forecast(d,symbol,h);
       if(!r)throw Error("No preview "+symbol);
       x.closes??=r.s.rows.slice(-59).map(row=>row?{date:row.date,close:row.close}:null);
       const {s,contributors,...summary}=r;
       x[h]={...summary,contributors:contributors?.slice(0,5)};
     }
   }
   result.markets[code]=panel;
   const scan=scans[code];delete scan.sha256;
   scan.rows=scan.rows.map(r=>[r[0],r[1],r[2],r[3]==null?null:+r[3].toFixed(5),...r.slice(4)]);
 }
 return result;
}
if(require.main===module){
 if(!process.argv[2])throw Error("Supply a verified private evidence directory");
 process.stdout.write(JSON.stringify(prepare(process.argv[2])).replaceAll('<','\\u003c'));
}
module.exports=prepare;
