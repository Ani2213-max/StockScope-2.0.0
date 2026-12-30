"use strict";
const fs=require("node:fs"),path=require("node:path");
const C=require("../research/nexus7-candidates.js");
function walk(groups) {
  const past=[],coefficients=[];
  for(const group of groups) {
    const {predictions,fits,dates,n}=C.predict(past,group);
    for(let i=0;i<group.length;i++)group[i].probs=predictions[i];
    coefficients.push({date:group[0].date,dates,n,models:fits});
    past.push(group);
  }
  return coefficients;
}
if(require.main===module) {
  const [dir,target,basis,h]=process.argv.slice(2);
  fs.mkdirSync(target,{recursive:true});
  for(const year of ["2020","2015","2008","2003"]) {
    const file=year+"-"+basis+"-"+h+".json";
    const data=JSON.parse(fs.readFileSync(path.join(dir,file)));
    data.coefficients=walk(data.groups);
    fs.writeFileSync(path.join(target,file),JSON.stringify(data));
    console.log(file,data.groups.length);
  }
}
module.exports={walk};
