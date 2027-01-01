'use strict';
const test=require('node:test'),assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path'),vm=require('node:vm');
const read=n=>fs.readFileSync(path.join(__dirname,'..',n),'utf8');
const html=read('docs/index.html'),source=html.split('<script>')[1].split('/* --- Init --- */')[0];
const now=Date.parse('2026-12-30T23:45:00Z');
function sandbox(){
 const storage={ss_ultron_cfg:JSON.stringify({endpoint:'https://server.example/v1',model:'x',key:'old-secret'})};
 const calls=[];
 const env={N8_ARCHIVE:{markets:{US:{display:{AMD:{}}}}},URL,AbortController,clearTimeout,setTimeout,document:{getElementById(){return {addEventListener(){},querySelectorAll(){return [];}};}},
   localStorage:{getItem:k=>storage[k]||null,setItem:(k,v)=>storage[k]=v},N8:{forecastFor:(symbol,h=10)=>
     symbol==='NVDA'&&h===10?{amount:102,asof:'2026-12-29',close:101,end:'2027-01-14',h}:null},
   Date:class extends Date{constructor(...args){super(...(args.length?args:[now]));}static now(){return now;}},
   fetch:async(url,opts)=>{calls.push({url,...opts});return {ok:true,text:async()=>JSON.stringify({choices:[{message:{content:'test reply'}}]})};}};
 vm.runInNewContext(source+'\nglobalThis.u={ultronReview,ultronResearch,ultronTarget,ultronAskEndpoint,ultronMessages};\n}',env);
 return {...env.u,calls,storage};
}
const stock=(symbol='NVDA')=>({symbol,date:'2026-12-30',price:100,score:67,ind:{dir5:.05,relVol5:.29,rsi:68,atr:2},
  linked:{components:[{key:'insider',status:'Two filings were found.',evidence:[{title:'Form 4 — Example',
    url:'https://example.org/a',meta:'Buy · 20 shares'}]}],coverage:0},
  authority:{verdict:'INSUFFICIENT EVIDENCE',coverage:0,minimumCoverage:40},plan:{stop:90},
  sizing:{shares:12345},portfolio:{balance:2345678}});
test('Current stock, forecast date and real question drive the answer',()=>{
 const {ultronResearch:ask}=sandbox(),r=stock();
 const answers=['What is the price?','Any news?','Forecast?','Why is it up?','What does RSI mean?','Who bought and what are the risks?'].map(q=>ask(r,q));
 assert.equal(new Set(answers.map(x=>x.text)).size,6);
 assert.ok(answers.every(x=>!x.unknown));
 assert.match(answers[0].text,/US\$100\.00/);
 assert.match(answers[2].text,/US\$102\.00.*Jan 14, 2027/);
 assert.match(answers[3].text,/5\.0%/);
 assert.match(answers[5].text,/range/);assert.match(answers[5].text,/Form 4/);
 assert.match(ask(r,'How about 21 days?',answers[2]).text,/No 21-day estimate/);
 assert.doesNotMatch(ask(stock('SERV.V'),'Forecast?').text,/US\$102/);
 assert.match(ask({...r,imported:true},'Forecast?').text,/imported/);
});
test('Cash, percent and share scenarios retain only same-stock context and reject mismatched currencies',()=>{
 const {ultronResearch:ask}=sandbox(),r=stock();
 const answer=ask(r,'How much would I lose if I invested $540 and it falls 10%?');
 assert.match(answer.text,/5 whole shares.*US\$40\.00 left.*loss of US\$50\.00.*US\$490\.00/);
 assert.match(ask(r,'And if it rises 5%?',answer).text,/gain of US\$25\.00/);
 assert.match(ask(stock('SERV.V'),'What if it falls 10%?',answer).text,/C\$10\.00 per share/);
 assert.match(ask(r,'What if 3 shares drop 12%?').text,/loss of US\$36\.00/);
 assert.match(ask(r,'Can I invest C$1000?').text,/amount in USD/);
 assert.match(ask(r,'What if $2,000 drops by 101%?').text,/Check the amount/);
 assert.match(ask(r,'What if I invested $1,000 and it hits $120?').text,/gain of US\$200\.00/);
 assert.match(ask(r,'What if I invest $50?').text,/One whole share/);
});
test('Dated news uses only safe links, with stale and future stories excluded from recent news',()=>{
 const {ultronResearch:ask}=sandbox(),r=stock();
 const days=[-1,1,15,92],evidence=days.map(n=>({title:'Story '+n,date:new Date(now-86400000*n).toISOString(),url:'https://example.org/'+n}));
 evidence.push({...evidence[1],title:'unsafe',url:'javascript:alert(1)'});
 r.linked.components.push({key:'news',evidence});
 const a=ask(r,'any news?');assert.equal(a.refs.length,1);assert.equal(a.refs[0].title,'Story 1');
 assert.doesNotMatch(a.text,/Story 15|unsafe|Story 92|Story -1/);
});
test('Market comparisons require the same two dates',()=>{
 const {ultronResearch:ask}=sandbox(),r=stock();
 r.barsData=[{date:'2026-12-29',close:80},{date:r.date,close:100}];
 r.benchBars=[{date:'2026-12-28',close:50},{date:r.date,close:55}];
 assert.match(ask(r,'compare vs SPY over 1 day').text,/matching dates/);
 r.benchBars[0].date='2026-12-29';
 assert.match(ask(r,'compare vs SPY over 1 day').text,/15.00 percentage points/);
});
test('No key persists. A real submission uses the selected model, a single v1 path and only allowed fields',async()=>{
 const {ultronTarget:target,ultronAskEndpoint:ask,ultronMessages:prompt,ultronResearch:answer,calls,storage}=sandbox();
 assert.equal(JSON.parse(storage.ss_ultron_cfg).key,undefined);
 assert.equal(target('http://localhost:11434').target,'http://localhost:11434/api/chat');
 assert.equal(target('https://server.example/api/chat').ollama,true);
 for(const u of ['http://localhost.evil.example/','http://127.0.0.1.evil.example/','http://localhost@example.org','https://x:y@server.example','https://server.example?secret','javascript:1'])assert.throws(()=>target(u));
 const r=stock(),q='Why wait?',messages=prompt(r,q,answer(r,q),null,true);
 assert.equal(calls.length,0);assert.doesNotMatch(JSON.stringify(messages),/2345678|12345|old-secret/);
 const response=await ask({endpoint:'https://server.example/v1/',model:'x',key:'memory-only'},messages,new AbortController().signal);
 assert.equal(response,'test reply');assert.equal(calls[0].url,'https://server.example/v1/chat/completions');
 assert.equal(calls[0].credentials,'omit');assert.equal(calls[0].redirect,'error');
 assert.equal(calls[0].headers.Authorization,'Bearer memory-only');
 assert.doesNotMatch(calls[0].body,/memory-only/);
});
test('Do not present invented numbers, explanations of a price cause or trading instructions as verified facts',()=>{
 const {ultronReview:review,ultronResearch:ask}=sandbox(),r=stock(),a=ask(r,'Why is it moving?');
 for(const msg of ['Buy now!','It rose because of new orders.','High trading volume is positive.','It will rise','It gained 82%.','<script>bad</script>'])assert.equal(review(msg,a,r),null);
 assert.equal(review('The cause is unclear.',a,r),'The cause is unclear.');
});
test('Safari build includes the exact runtime and uses dynamic data without implicit downloads',()=>{
 for(const file of ['ultron.js','ultron-device.js','ultron-chat.js','calibration.js'])assert.ok(html.includes(read('nexus8/'+file).trim()));
 assert.ok(!html.includes('key:$("ultronKey").value'));
 assert.ok(!read("docs/sw.js").includes('.gguf'));
});

test('A historic entry price is distinct from a future price and foreign tickers are not silently substituted',()=>{
 const {ultronResearch:ask}=sandbox(),r=stock();
 aMatch(ask(r,'I bought 3 shares at $80. How am I doing?'),/gain of US\$60\.00/);
 aMatch(ask(r,'What if I buy 3 shares at $80 and it falls 10%?'),/loss of US\$24\.00/);
 aMatch(ask(r,'What if I buy 3 shares and it rises to $120?'),/gain of US\$60\.00/);
 aMatch(ask(r,'What if I put $1,000 in and it fell 10%?'),/loss of US\$100\.00/);
 aMatch(ask(r,'What if I had -5 shares?'),/positive number/);
 aMatch(ask(r,'What is the price of AMD?'),/Search for AMD/);
 function aMatch(answer,re){assert.match(answer.text,re);}
});
