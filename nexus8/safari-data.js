/* Only fixed public daily symbols go to the StockScope relay.
   No settings, API keys, holdings, watchlists or ledger data are sent. */
const N8Safari=(()=>{
  "use strict";
  const root="https://xang1234.github.io/stock-screener/static-data/";
  function need(ok,message){if(!ok)throw Error(message);}
  const num=x=>Number.isFinite(x)?x:null;
  const validDate=s=>typeof s==="string"&&/^\d{4}-\d\d-\d\d$/.test(s)&&Number.isFinite(Date.parse(s))&&new Date(s).toISOString().slice(0,10)===s;
  async function read(url,signal,max){
    const response=await fetch(url,{signal,cache:"no-store",credentials:"omit",referrerPolicy:"no-referrer",redirect:"error"});
    need(response.ok,"Provider HTTP "+response.status);
    need(!(Number(response.headers.get("content-length"))>max),"Response size limit");
    const data=await response.text();
    need(data.length<=max,"Response size limit");
    return JSON.parse(data);
  }
  async function batch(list,width,fn,progress){
    const out=new Array(list.length);
    let next=0,completed=0,stopped=false;
    async function task(){
      while(next<list.length&&!stopped){
        const i=next++;
        try{out[i]=await fn(list[i],i);progress?.(++completed,list.length);}
        catch(e){stopped=true;throw e;}
      }
    }
    await Promise.all(Array.from({length:Math.min(width,list.length)},task));
    return out;
  }
  async function market(m,signal,progress){
    const c=m.calendar,symbols=[...Object.keys(c.sectors),c.benchmark];
    need(symbols.length>1&&symbols.length<=25&&symbols.every(s=>/^[A-Z0-9.-]{1,16}$/.test(s)),"Invalid research universe");
    return batch(symbols,3,async symbol=>{
      const url="https://query1.finance.yahoo.com/v8/finance/chart/"+encodeURIComponent(symbol)+"?range=5y&interval=1d";
      let payload;
      try{payload=await read(RELAYS.fortress.wrap(url),signal,2000000);}
      catch(error){
        // Retry transport failures through the same relay. Never retry an identity mismatch.
        if(signal?.aborted||!(error instanceof TypeError||/^Provider HTTP (408|5\d\d)$/.test(error.message)))throw error;
        payload=await read(RELAYS.fortress.wrap(url.replace('query1.','query2.')),signal,2000000);
      }
      const r=payload?.chart?.result?.[0];
      need(!payload?.chart?.error&&r?.meta?.symbol===symbol&&Array.isArray(r.timestamp)&&r.timestamp.length<=1800,
        "Unexpected response for "+symbol);
      return {source:"yahoo",symbol,requestSymbol:symbol,payload,fetchedAt:Date.now()};
    },progress);
  }
  function compact(x,code,date){
    const s=x.symbol,exchange=x.exchange;
    need(typeof s==="string"&&/^[A-Z0-9.-]{1,24}$/.test(s),"Unsupported symbol");
    need(code==="CA"?x.currency==="CAD"&&((exchange==="XTSE"&&s.endsWith(".TO"))||(exchange==="XTNX"&&s.endsWith(".V"))):
      code==="US"&&x.currency==="USD"&&["XNAS","XNYS","XASE"].includes(exchange)&&!s.includes("."),"Scan venue mismatch for "+s);
    const price=num(x.current_price),rs=num(x.rs_rating);
    return [s,String(x.company_name||"").slice(0,120),exchange,price>0?price:null,
            x.rs_as_of_date===date&&rs!==null&&rs>=0&&rs<=100?rs:null,num(x.stage),num(x.composite_score),x.data_status==="complete"];
  }
  async function scan(code,signal,progress){
    need(["US","CA"].includes(code),"Unsupported market");
    const pub=await read(root+"manifest.json",signal,1000000);
    const p=pub.markets[code],d=p.as_of_date,f=p.freshness,base="markets/"+code.toLowerCase()+"/";
    need(/^g\/[A-Za-z0-9_-]+\/$/.test(pub.data_root)&&validDate(d)&&p.market===code&&p.features.scan&&
      ["coherent","partial"].includes(f.date_coherence_status)&&p.pages.scan.path===base+"scan/manifest.json"&&
      f.scan_as_of_date===d&&f.snapshot_as_of_date===d&&p.rs_as_of_date===d,"Inconsistent publication");
    const prefix=root+pub.data_root+base;
    const sm=await read(prefix+"scan/manifest.json",signal,3000000);
    need(sm.schema_version==="static-scan-v2"&&sm.as_of_date===d&&sm.rs_as_of_date===d&&
      Array.isArray(sm.chunks)&&sm.chunks.length>0&&sm.chunks.length<=60,"Scan date or schema mismatch");
    const parts=await batch(sm.chunks,2,async (part,i)=>{
      const path="scan/chunks/chunk-"+String(i+1).padStart(4,"0")+".json";
      need(part.path===base+path,"Invalid scan chunk path");
      const v=await read(prefix+path,signal,16000000);
      need(v.chunk_index===i+1&&Array.isArray(v.rows)&&v.rows.length===part.count&&
        ["run_id","market_rs_run_id","as_of_date","rs_as_of_date","rs_formula_version","schema_version"].every(k=>v[k]===sm[k]),"Scan chunks disagree");
      return v.rows.map(x=>compact(x,code,d));
    },progress);
    const rows=parts.flat(),seen=new Set(rows.map(r=>r[0]));
    need(rows.length===sm.rows_total&&seen.size===rows.length,"Duplicate or missing listings");
    const externalWarnings=(f.key_markets_mismatched_symbols||[]).map(v=>String(v.symbol));
    need(!externalWarnings.some(v=>seen.has(v)),"Provider flagged stale listings");
    const sb=await read(prefix+"scoreboard.json",signal,3000000),cards=[];
    need(sb.market===code&&sb.as_of_date===d&&sb.schema_version==="static-scoreboard-v1"&&Array.isArray(sb.cohorts),"Scoreboard mismatch");
    for(const p of sb.cohorts)if(p.origin==="live"&&!p.retired){
      for(const x of p.horizons)if(x.horizon_sessions===5)cards.push({name:String(p.name),signal_dates:num(x.signal_dates),
        thin:x.thin===true,beat_benchmark_rate:num(x.beat_benchmark_rate),excess_sample_size:num(x.excess_sample_size)});
    }
    return {code,day:d,rows,externalWarnings,board:{through:sb.ledger_through,missing:num(sb.missing_sessions),benchmark:sb.benchmark,cards}};
  }
  return Object.freeze({market,scan,compact});
})();
if(typeof module!=="undefined"&&module.exports)module.exports=N8Safari;
