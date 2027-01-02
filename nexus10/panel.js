/* Read-only board. Verification uses a public key obtained separately from the registry owner.
   No signing, approval, trading, data entry into the registry or access to its workspace. */
const N10=(()=>{
  'use strict';
  const gates=[
    ['Idea','Describe the effect, why it might disappear and what a fair comparison would be.'],
    ['Evidence','Record supporting and conflicting research. Keep rejected ideas on file.'],
    ['Rules','Lock the costs, dates, variants, control, test budget and stopping rules.'],
    ['Build','Match the approved rules exactly. Test with earlier data and fixed examples.'],
    ['Validation','Compare all allowed versions after costs. A study can finish with no winner.'],
    ['Audit','An independent reviewer checks the timing, data and results.'],
    ['Locked test','Use unseen data once. The board receives a verdict without hidden trades.'],
    ['Paper test','Ani must approve the exact schedule. Missing or late observations can stop it.'],
    ['Decision','Review future evidence and any failures. No decision here enables real trades.']
  ];
  const states={'INTAKE':0,'EVIDENCE':1,'SCREEN':1,'RECIPE':2,'DATA':3,'BUILD':3,
    'VALIDATION':4,'RUNNING':4,'AUDIT':5,'LOCKED READY':6,'LOCKED RESERVED':6,
    'AWAIT PAPER APPROVAL':7,'AUTHORIZED':7,'FORWARD':7,'PAPER AUDIT':8,'RISK REVIEW':8,'BOARD':8,
    'PAPER CANDIDATE':8,'STOP':-1,'INSUFFICIENT EVIDENCE':-1,'REJECT':-1,'REVISE AS NEW EXPERIMENT':-1};
  const display={'AWAIT PAPER APPROVAL':'Waiting for Ani’s paper approval','LOCKED RESERVED':'Locked test reserved',
    'PAPER CANDIDATE':'Paper candidate only','STOP':'Stopped','REJECT':'Rejected','FORWARD':'Paper test in progress'};
  function check(ok){if(!ok)throw Error('Invalid registry summary');}
  function canonical(v){
    if(Array.isArray(v))return '['+v.map(canonical).join(',')+']';
    if(v&&typeof v==='object')return '{'+Object.keys(v).sort().map(k=>canonical(k)+':'+canonical(v[k])).join(',')+'}';
    if(typeof v==='number')check(Number.isSafeInteger(v));
    return JSON.stringify(v).replace(/[\u007f-\uffff]/g,x=>'\\u'+x.charCodeAt(0).toString(16).padStart(4,'0'));
  }
  function unpack(s,n){
    check(typeof s==='string'&&s.length===n*2&&/^[0-9a-f]+$/i.test(s));
    return Uint8Array.from(s.match(/../g),x=>parseInt(x,16));
  }
  async function verify(env,key){
    const p=env.payload,subtle=globalThis.crypto?.subtle;
    if(!subtle)throw Error('Verification needs a secure browser.');
    const bytes=unpack(key,32);
    check(bytes.some(x=>x!==0));
    const pk=await subtle.importKey('raw',bytes,'Ed25519',false,['verify']);
    check(await subtle.verify('Ed25519',pk,unpack(env.signature,64),new TextEncoder().encode(canonical(p))));
    check(p.format==='StockScope/10'&&typeof p.sandbox==='boolean'&&p.sandbox===p.test&&p.readiness===0&&p.verdict==='PROMOTE NOTHING');
    check(p.asof>0&&p.asof<=Math.floor(Date.now()/1000)+300);
    const count=x=>Number.isSafeInteger(x)&&x>=0;
    const c=p.counts;
    check(['ideas','reserved','tried','attempts','failed_versions','denied','capacity'].every(k=>count(c[k])));
    check(c.prior===null||['ideas','variants','attempts'].every(k=>count(c.prior[k])));
    check(Array.isArray(p.experiments)&&p.experiments.length===c.ideas&&c.ideas<=5000);
    const ids=new Set();
    for(const e of p.experiments){
      check(typeof e.id==='string'&&!ids.has(e.id)&&Object.hasOwn(states,e.stage)&&
        ['US','CA'].includes(e.market)&&count(e.variants)&&count(e.paper_sessions)&&
        ['NOT RELEASED','REJECT','PAPER ONLY','INSUFFICIENT EVIDENCE'].includes(e.locked));
      ids.add(e.id);
    }
    check(c.tried<=c.reserved&&c.reserved<=c.capacity&&c.attempts>=c.tried);
    check(p.experiments.reduce((n,e)=>n+e.variants,0)===c.reserved);
    check(p.experiments.filter(e=>states[e.stage]<0).length===c.failed_versions);
    return p;
  }
  function mount(){
    const host=$('n10Factory'),jump=$('n10Jump');if(!host||!jump)return;
    host.innerHTML=`<summary>Strategy Factory <span>Paper only</span></summary>
    <div class="sfInner">
      <p class="sfKicker">RESEARCH STATUS</p>
      <h3>No proven edge</h3>
      <p>New strategies must pass independent checks. This page cannot approve a study or place an order.</p>
      <div class="sfBoard" aria-live="polite"></div>
      <button type="button" data-example>Try an example with invented data</button>
      <details class="sfImport"><summary>Check a signed report</summary>
      <p>Choose a dashboard JSON file. Enter the registry’s <b>public</b> key from its owner. Never enter a private key.</p>
      <label>Public key<input data-public type="text" autocomplete="off" autocapitalize="off" spellcheck="false" maxlength="64" placeholder="64 hexadecimal characters"></label>
      <label>Dashboard file<input data-file type="file" accept="application/json,.json"></label>
      <button type="button" data-check>Verify and view</button>
      <p data-error role="status"></p><small>Checked on this device. For the latest status, get a new signed report.</small>
      </details>
      <h4>How a study moves forward</h4>
      <div class="sfTabs" aria-label="Research stages"></div>
      <p class="sfExplain" aria-live="polite"></p>
      <button type="button" data-jump="Forecast">Back to stock</button>
    </div>`;
    jump.onclick=()=>{host.open=true;host.scrollIntoView({block:'start'});};
    const el=q=>host.querySelector(q);
    const put=(node,tag,txt,cls='')=>{
      const x=document.createElement(tag);x.textContent=txt;x.className=cls;node.appendChild(x);return x;
    };
    const tabs=el('.sfTabs');
    function select(i){
      [...tabs.children].forEach((b,k)=>b.setAttribute('aria-pressed',String(k===i)));
      el('.sfExplain').textContent=gates[i][1];
    }
    gates.forEach(([name],i)=>put(tabs,'button',(i+1)+' · '+name).onclick=()=>select(i));
    select(0);
    let seq=0;
    function show(p){
      const board=el('.sfBoard');board.replaceChildren();
      el('[data-example]').hidden=!!p;
      if(!p){
        put(board,'strong','No registry report loaded');
        put(board,'p','Counts are unknown. The stock chart and your saved price checks are separate from factory experiments.');
        return;
      }
      put(board,'strong',p.sandbox?'EXAMPLE ONLY · Invented data':'Signature checked against your key');
      put(board,'p','Snapshot · '+new Date(p.asof*1000).toISOString().slice(0,16).replace('T',' ')+' UTC');
      const c=p.counts,grid=put(board,'div','','sfGrid');
      for(const [key,label] of [['ideas','Ideas'],['tried','Variants tried'],['attempts','Run attempts'],
        ['reserved','Reserved'],['failed_versions','Stopped or failed'],['denied','Denied requests']]){
        const item=put(grid,'div','');put(item,'strong',String(c[key]));put(item,'small',label);
      }
      put(board,'p',c.prior===null?'Earlier trial counts are unknown. Locked testing is blocked.':
        'Earlier history · '+c.prior.ideas+' ideas · '+c.prior.variants+' variants · '+c.prior.attempts+' attempts.');
      const filter=put(board,'div','','sfTabs'),list=put(board,'div','');
      const draw=market=>{
        list.replaceChildren();
        [...filter.children].forEach(b=>b.setAttribute('aria-pressed',String(b.textContent===market)));
        for(const item of p.experiments.filter(x=>market==='All'||market===x.market)){
          const row=put(list,'div','','sfStudy');
          put(row,'b',item.id+' · '+item.market);put(row,'span',display[item.stage]||item.stage);
          put(row,'small',item.variants+' variants · '+item.paper_sessions+' paper sessions · Locked result '+item.locked.toLowerCase());
        }
        if(!list.children.length)put(list,'p','No matching studies in this report.');
      };
      for(const title of ['All','US','CA'])put(filter,'button',title).onclick=()=>draw(title);
      draw('All');
      put(board,'button','Clear report').onclick=()=>{seq++;show(null);el('[data-file]').value='';el('[data-public]').value='';el('[data-error]').textContent='';};
    }
    show(null);
    el('[data-example]').onclick=async()=>{
      const ticket=++seq;
      el('[data-file]').value='';el('[data-public]').value='';el('[data-error]').textContent='';
      try{
        const p=await verify(N10_SAMPLE.report,N10_SAMPLE.key);
        check(p.sandbox===true);
        if(ticket===seq){show(p);el('.sfBoard').scrollIntoView({block:'start'});}
      }catch{
        if(ticket===seq){
          show(null);el('.sfImport').open=true;
          el('[data-error]').textContent='This browser could not check the example. Try the local app or the offline verifier.';
        }
      }
    };
    el('[data-check]').onclick=async()=>{
      const ticket=++seq,err=el('[data-error]');err.textContent='Checking…';
      show(null);
      try{
        const file=el('[data-file]').files[0],key=el('[data-public]').value.trim();
        check(file&&file.size<=2000000);
        const p=await verify(JSON.parse(await file.text()),key);
        if(ticket===seq){show(p);err.textContent='Report checked.';}
      }catch(e){
        if(ticket===seq)err.textContent=e.name==='NotSupportedError'||!globalThis.crypto?.subtle?
          'This browser cannot check signatures. Open the secure app or use the offline verifier.':
          'Could not verify this report. Check the dashboard file and public key.';
      }
    };
    for(const q of ['[data-file]','[data-public]'])el(q).oninput=()=>{seq++;show(null);el('[data-error]').textContent='';};
  }
  return {mount,verify};
})();
if(typeof module!=='undefined'&&module.exports)module.exports=N10;

