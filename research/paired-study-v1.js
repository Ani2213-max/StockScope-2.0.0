/* BEGIN PAIRED_STUDY_V1 — prospective-only analysis; no execution authority. */
const FW_STUDY_ID="form4-incremental-v1",FW_STUDY_MIN_DATES=30;
const FW_STUDY_US=new Set(["AAPL","MSFT","NVDA","AMZN","GOOGL","META","AVGO","AMD","MU","INTC","CRM","ORCL","CSCO","IBM","PLTR","ARM","MRVL","PANW","CRWD","SNOW","NOW","INTU","AMAT","LRCX","QCOM","TXN","SMCI","TSLA","NFLX","COST","HD","WMT","MCD","NKE","SBUX","DIS","UBER","ABNB","BKNG","TJX","F","GM","PG","KO","PEP","JPM","BAC","WFC","GS","MS","SCHW","BLK","AXP","V","MA","PYPL","COIN","MSTR","DEFT","SHOP","UNH","LLY","JNJ","ABBV","TMO","AMGN","GILD","ISRG","XOM","CVX","CAT","GE","BA","HON","UNP","BRK-B"]);
function fwStudyTag(symbol,benchmark){
  return FW_STUDY_US.has(symbol)&&benchmark==="SPY"?FW_STUDY_ID:null;
}
function fwPairedStudy(records){
  // Only records explicitly enrolled after release; never backfill the study.
  const rows=(Array.isArray(records)?records:[]).filter(p=>p&&p.study===FW_STUDY_ID&&fwStudyTag(p.symbol,p.benchmark)&&
    [FW_VERSION,FW_EVENT_VERSION].includes(p.version)&&fwDay(p.asOf));
  const groups=new Map(),seenIds=new Set(),duplicateIds=new Set();
  for(const p of rows){
    if(seenIds.has(p.id))duplicateIds.add(p.id);seenIds.add(p.id);
    const key=p.symbol+"|"+p.asOf;
    if(!groups.has(key))groups.set(key,[]);
    groups.get(key).push(p);
  }
  let pending=0,unmatched=0,review=0,paired=0,clusters=0,controls=0;
  const dates=new Map(),mean=a=>a.reduce((s,x)=>s+x,0)/a.length;
  for(const group of groups.values()){
    const pp=group.filter(p=>p.version===FW_VERSION),ee=group.filter(p=>p.version===FW_EVENT_VERSION);
    if(pp.length!==1||ee.length!==1||group.some(p=>duplicateIds.has(p.id))){unmatched++;continue;}
    const p=pp[0],e=ee[0];
    // Reject terminal reviews and observations whose fills or receipt timing disagree.
    if(p.status==="pending"||e.status==="pending"){pending++;continue;}
    const valid=p.status==="settled"&&e.status==="settled"&&p.issuedDay===e.issuedDay&&typeof e.selected==="boolean"&&
      ["relative-leading","relative-lagging"].includes(p.state)&&
      e.event?.status===(e.selected?"cluster":"no-cluster-observed")&&
      Number.isFinite(p.issuedAt)&&Number.isFinite(e.issuedAt)&&Number.isFinite(e.event?.observedAt)&&
      e.event.observedAt<=e.issuedAt&&e.issuedAt-e.event.observedAt<=6*3600000&&
      fwDay(p.issuedDay)&&fwDay(p.entryDate)&&fwDay(p.exitDate)&&p.asOf<p.issuedDay&&p.issuedDay<p.entryDate&&p.entryDate<=p.exitDate&&
      p.entryDate===e.entryDate&&p.exitDate===e.exitDate&&
      [p.excess,e.excess,p.bench,e.bench].every(Number.isFinite)&&Math.abs(p.excess-e.excess)<1e-9&&Math.abs(p.bench-e.bench)<1e-9;
    if(!valid){review++;continue;}
    paired++;if(e.selected)clusters++;else controls++;
    const key=p.asOf+"|"+p.state;
    if(!dates.has(key))dates.set(key,{asOf:p.asOf,entry:p.entryDate,exit:p.exitDate,cluster:[],control:[],invalid:false});
    const block=dates.get(key);
    if(block.entry!==p.entryDate||block.exit!==p.exitDate)block.invalid=true;
    (e.selected?block.cluster:block.control).push(p.excess);
  }
  const daily=new Map();
  for(const block of dates.values()){
    if(block.invalid||!block.cluster.length||!block.control.length)continue;
    if(!daily.has(block.asOf))daily.set(block.asOf,{asOf:block.asOf,entry:block.entry,exit:block.exit,differences:[],invalid:false});
    const day=daily.get(block.asOf);
    if(day.entry!==block.entry||day.exit!==block.exit)day.invalid=true;
    day.differences.push(mean(block.cluster)-mean(block.control));
  }
  const comparable=[...daily.values()].filter(x=>!x.invalid).sort((a,b)=>a.asOf.localeCompare(b.asOf));
  // Deterministically take the earliest nonoverlapping entry window before looking at outcomes.
  let lastExit="";const nonOverlapping=[];
  for(const d of comparable)if(d.entry>lastExit){nonOverlapping.push(mean(d.differences));lastExit=d.exit;}
  return {study:FW_STUDY_ID,enrolled:rows.length,groups:groups.size,pending,unmatched,review,paired,clusters,controls,
    comparableDates:comparable.length,nonOverlappingWindows:nonOverlapping.length,
    difference:nonOverlapping.length>=FW_STUDY_MIN_DATES?mean(nonOverlapping):null,
    minimumDates:FW_STUDY_MIN_DATES};
}
/* END PAIRED_STUDY_V1 */
