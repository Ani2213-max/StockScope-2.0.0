/* Update only NEXUS 7 modules inside the single-file delivery. */
"use strict";
const fs=require("node:fs"), path=require("node:path"), assert=require("node:assert/strict");
const page=path.resolve(__dirname,"../docs/index.html"),download=path.resolve(__dirname,"../StockScope-Safari.html");
let html=fs.readFileSync(page,"utf8");
for(const [file,label] of [["nexus7.js","MODEL"],["nexus7-ui.js","VIEW"],["nexus7-book.js","BOOK"],["nexus7.css","STYLES"]]){
  const source=fs.readFileSync(path.join(__dirname,file),"utf8").trim();
  const begin="/* BEGIN NEXUS7 "+label,end="/* END NEXUS7 "+label+" */";
  const a=html.indexOf(begin),b=html.indexOf(end);
  assert(a>=0&&b>a&&a===html.lastIndexOf(begin)&&b===html.lastIndexOf(end),file+" markers");
  assert(source.startsWith(begin)&&source.endsWith(end),file+" source");
  html=html.slice(0,a)+source+html.slice(b+end.length);
}
if(process.argv.includes("--check")){
  assert.equal(html,fs.readFileSync(page,"utf8"),"Update the embedded modules");
  assert.equal(html,fs.readFileSync(download,"utf8"),"Safari download differs");
}else{
  fs.writeFileSync(page,html);fs.writeFileSync(download,html);
}
