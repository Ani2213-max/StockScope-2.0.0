/* Answer from one stock's displayed data. No portfolio, saved plan or model input affects the math. */
function ultronScenario(q,r,previous){
  const currency=curOf(r.symbol),cash=n=>money(n,currency);
  const prior=previous?.symbol===r.symbol?previous.scenario:null;
  const ask=q.replace(/\$\s+/g,"$").replace(/(\d),(?=\d{3}\b)/g,'$1');
  const funds=ask.match(/(?:\$|\b(?:invest|spend|put|with|investing|for|cad|usd)\s+\$?)(\d+(?:\.\d+)?)(k)?(?![\w.]|\s*(?:%|percent|shares?|days?|weeks?|months?))/i)
    ||ask.match(/(\d+(?:\.\d+)?)(k)?\s*(?:dollars?|cad|usd|bucks)\b/i);
  const units=ask.match(/(\d+(?:\.\d+)?)\s*shares?\b/);
  const change=ask.match(/([+-]?\d+(?:\.\d+)?)\s*(?:%|percent\b)/);
  const basis=ask.match(/\b(?:bought|buy|paid|cost basis|average|purchased|shares?)\b[^?!]{0,40}?\b(?:at|of)\s*(?:us|c)?\$(\d+(?:\.\d+)?)/);
  const target=ask.match(/\b(?:hits?|reach(?:es)?|to)\s*(?:us|c)?\$(\d+(?:\.\d+)?)/);
  const follow=prior&&(/\b(?:what if|what about|instead|and if|then|same|how about|what happens)\b/.test(q)||/^[+-]?\d+\s*%/.test(q));
  const price=basis?Number(basis[1]):follow&&prior.basis!=null?prior.basis:r.price;
  const down=/\b(?:down|fell|fallen|fall\w*|drop\w*|los\w*|dip\w*|declin\w*|crash\w*|lower|decreas\w*)\b/.test(q);
  const up=/\b(?:up|rose|ris\w*|gain\w*|higher|grow\w*|increas\w*)\b/.test(q);
  if(!units&&!funds&&!(change&&(follow||/\b(if|would|suppose|imagine)\b/.test(q)))&&!target)return null;
  const error=text=>({text,invalid:true});
  if((currency==='USD'?/\b(?:cad\b|c\$)/:/\b(?:usd\b|us\$)/).test(q))
    return error('This listing uses '+currency+'. Enter an amount in '+currency+' so no exchange rate is assumed.');
  if((q.match(/%|\bpercent\b/g)||[]).length>1||/[-−]\s*\$|\$\s*-/.test(q))
    return error('Use a positive amount and one price move at a time.');
  const budget=funds&&(!basis||funds.index<basis.index)&&(!target||funds.index<target.index)?Number(funds[1])*(funds[2]?1000:1):null;
  const amount=units?null:budget??(follow?prior.amount:null);
  const shares=units?Number(units[1]):amount!=null?Math.floor((amount+1e-10)/price):follow?prior.shares:null;
  if(change&&down&&up)return error('Choose one direction for the price move.');
  if(target&&change)return error('Choose a target price or a percentage move for this example.');
  if(change&&!up&&!down&&!/^[+-]/.test(change[1])&&!follow)
    return error('Should the price rise or fall? Try a drop of '+change[1]+'%.');
  const lower=down||(!up&&follow&&prior.move<0&&!change?.[1].startsWith('+'));
  const move=target?Number(target[1])/price-1:change?
    (lower?-Math.abs(Number(change[1])):Number(change[1]))/100:
    basis&&/\b(bought|paid|purchased|cost basis|average)\b/.test(q)?r.price/price-1:
    follow&&prior.move!=null?prior.move:null;
  if(/-\s*\d+(?:\.\d+)?\s*shares?/.test(q))return error('Enter a positive number of whole shares.');
  if(!Number.isFinite(price)||price<=0||amount!=null&&(!(amount>0)||amount>1e10)||
    shares!=null&&(!Number.isSafeInteger(shares)||shares<0||shares>1e10)||
    move!=null&&(!Number.isFinite(move)||move < -1||move>1000))
    return error('Check the amount, number of whole shares and size of the move.');
  if(shares===0)return error('One whole share costs '+cash(price)+'.');
  const end=price*(1+(move??0)),n=shares??1,cost=price*n,diff=(end-price)*n;
  const lines=amount!=null?['At '+cash(price)+', '+cash(amount)+' covers '+shares+' whole shares with '+cash(Math.max(0,amount-cost))+' left.']:
    [n+' share'+(n===1?'':'s')+' at '+cash(price)+' would cost '+cash(cost)+'.'];
  if(move!=null)lines.push('A '+Math.abs(move*100).toFixed(2)+'% '+(move<0?'drop':move>0?'rise':'move')+
    ' to '+cash(end)+' would mean '+(diff<0?'a loss of ':diff>0?'a gain of ':'a change of ')+cash(Math.abs(diff))+
    (shares===null?' per share':'')+'. '+(amount!=null?'Total including cash would be '+cash(amount+diff)+'.':''));
  return {text:lines.join(' ').trim()+' Example before fees and taxes.',amount,shares,move,basis:basis||follow&&prior.basis!=null?price:null};
}
function ultronResearch(r,question,previous=null){
  const q=String(question||'').trim().toLowerCase().replace(/’/g,"'").slice(0,800);
  const {symbol,ind={},plan={},linked}=r,cur=curOf(symbol),cash=v=>money(v,cur);
  if(previous?.symbol!==symbol)previous=null;
  const refs=[],facts=[],topics=[];
  const add=(topic,text)=>{if(text&&!topics.includes(topic)){facts.push(text);topics.push(topic);}};
  const num=Number.isFinite;
  const clip=s=>String(s||'').replace(/\s+/g,' ').slice(0,230);
  const source=k=>linked?.components?.find(c=>c.key===k);
  const link=e=>{const href=safeHref(e?.url||e?.link);if(href&&e.title&&!refs.some(x=>x.href===href))refs.push({href,title:clip(e.title)});};
  const quote=symbol+' closed at '+cash(r.price)+' on '+shortDate(r.date)+'.';
  const mentioned=String(question||'').match(/(?:^|\s)\$?([A-Z]{2,5}(?:\.(?:TO|V|CN|NE))?)\b/g)||[];
  const other=mentioned.map(x=>x.trim().replace(/^\$/,'')).find(t=>t!==symbol&&t!==fwBenchmark(r)&&
    typeof N8_ARCHIVE!=='undefined'&&['US','CA'].some(c=>Object.hasOwn(N8_ARCHIVE.markets?.[c]?.display||{},t)));
  if(other)return {symbol,refs:[],topics:['ticker'],text:'You are viewing '+symbol+'. Search for '+other+' first to use its data.',blocked:true};
  const scenario=ultronScenario(q,r,previous);
  const follow=previous&&/^(why|explain|what about|how about|and|more|tell me more|what does that mean|what if|how so|then|same)\b/.test(q);
  const fromLast=k=>follow&&previous.topics.includes(k);
  const base=r.authority?researchWhy(r):'';
  const overview=/\b(verdict|summary|summari[sz]e|overview|outlook|thoughts|your take|tell me about|research|what do you think|explain simply)\b/.test(q);
  const movement=/\b(rose|rise|risen|rising|up|down|dropped|dropping|falling|fell|jumped|crash|rally|moving|moved|change|trend|performance|momentum|red|green|volume|higher|lower)\b/.test(q);
  const requested=q.match(/\b(\d+)[ -]?(?:trading )?(?:d|days?)\b/);
  const forecast=/\b(forecasts?|predict\w*|estimate\w*|possible|prediction|price in|in the next|project\w*|future|next week|tomorrow|price target|will it|could it|where (?:can|will|could)|going to)\b/.test(q)||
    (requested&&fromLast('forecast'))||/^(?:5|10|21)[ -]?d(?:ays?)?\??$/.test(q);
  if(!scenario&&typeof N9Research!=='undefined'){
    const brief=N9Research.facts(r);
    if(/\b(regime|market (?:trend|conditions?)|trend|strength|weakness)\b/.test(q))add('condition',brief.trend+' '+brief.entry);
    if(/\b(earnings|next report|quarterly results|results date)\b/.test(q)){
      add('calendar',brief.earnings);
      if(brief.results)link({url:brief.results.href,title:brief.results.title});
    }
    if(/\b(insider|insiders)\b/.test(q)&&brief.insider&&!/\b(sell|sold|sales?)\b/.test(q)){
      add('report','Purchase reported on '+brief.insider.date+' by '+brief.insider.source+'.');
      link({url:brief.insider.href,title:brief.insider.title});
    }
    if(brief.unchecked&&/\binsiders?\b/.test(q))add('unverified','A filing was found, but the trade could not be confirmed.');
    if((forecast||fromLast('forecast'))&&/\b(change\w*|different|revised|updated|why)\b/.test(q)){
      const p=!r.imported&&N8.forecastFor(symbol,requested?Number(requested[1]):undefined);
      if(p)add('revision',N9Review.change(symbol,p));
    }
  }
  if(scenario)add('scenario',scenario.text);
  if(forecast&&!scenario){
    const h=requested?Number(requested[1]):/tomorrow/.test(q)?1:/next week/.test(q)?5:undefined;
    const point=!r.imported&&typeof N8!=='undefined'&&N8.forecastFor?.(symbol,h);
    if(point?.amount){
      add('forecast','One possible price for '+symbol+' is '+cash(point.amount)+' on '+shortDate(point.end)+
        '. The '+point.h+'-day estimate uses the '+shortDate(point.asof)+' close of '+cash(point.close)+'. It can be wrong.'+(r.date>point.asof?' Research has a newer price. Refresh market to check the estimate.':''));
    }else add('forecast',r.imported?'This imported file has no online estimate.':
      h!=null&&![5,10,21].includes(h)?'There is no '+h+'-day estimate. StockScope checks 5, 10 and 21 trading days.':
      'No '+(h?h+'-day ':'')+'estimate is available for '+symbol+'. '+quote);
  }
  if(!scenario&&!forecast&&(overview||/\b(price|quote|close|closing|worth|trading at|last trade|cost|today|right now|how much is)\b/.test(q)))
    add('price',quote+(/\b(live|current|now|right now|today)\b/.test(q)?' This is a daily price. See Chart for the quote time.':''));
  if(!scenario&&!forecast&&(movement||overview||/\b(past|last week|last month)\b/.test(q))){
    const span=requested?Number(requested[1]):/month/.test(q)?21:/\b(today|yesterday|daily)\b/.test(q)?1:5;
    const history=r.barsData||[],before=history.at(-span-1);
    if(span!==5)add('move',span>0&&before?.close>0?
      'Over '+span+' trading days '+symbol+' moved '+pct(r.price/before.close-1)+' from '+cash(before.close)+' to '+cash(r.price)+'.':
      'There are not enough prices to check that period.');
    else add('move',priceContext(r)||'There are not enough prices to measure the recent move.');
    if(/\b(why|cause|reason|because|drove)\b/.test(q))add('cause','The price history alone cannot tell us what caused the move.');
  }
  if(/\b(what is volume|what does volume|explain volume|volume mean)\b/.test(q))
    add('volume','Volume counts shares traded. Here the latest five trading days are compared with the prior twenty. It does not tell you who bought shares.');
  if(/\b(rsi|relative strength index|overbought|oversold)\b/.test(q))
    add('rsi',num(ind.rsi)?'RSI is '+fmt(ind.rsi,1)+' out of 100. It compares recent gains with losses. '+(ind.rsi===50?'They were balanced.':ind.rsi>50?'Gains were stronger.':'Losses were stronger.')+' It cannot tell us when the price will reverse.':'There is not enough history for RSI.');
  if(/\b(risk\w*|safe|danger\w*|bear\w*|downside|volatil\w*|atr|worst|bad)\b/.test(q)){
    const recent=(r.barsData||[]).slice(-21).map(b=>b.close);
    const high=recent.length===21?Math.max(...recent):null;
    add('risk',[num(ind.atr)?'The typical daily price range is '+cash(ind.atr)+' ('+fmt(100*ind.atr/r.price,1)+'% of the close). Bigger moves are possible.':'',
      high>r.price?'It is '+fmt(100*(1-r.price/high),1)+'% below the highest close in the last 21 sessions.':'',
      (!linked||!linked.coverage)?base:''].filter(Boolean).join(' ')||'Risk data is incomplete for '+symbol+'.');
  }
  if(/\b(support|resistance|highs?|lows?|peak|bottom)\b/.test(q)&&!scenario){
    add('levels',[num(ind.support)?'Recent support was '+cash(ind.support)+'.':'',
      num(ind.resistance)?'Recent resistance was '+cash(ind.resistance)+'.':'',
      num(ind.hi52)&&num(ind.lo52)?'The observed range was '+cash(ind.lo52)+' to '+cash(ind.hi52)+'.':''].filter(Boolean).join(' '));
  }
  if(/\b(insiders?|institutions?|whales?|big (?:buyers?|buying)|who (?:is |has |are |was )?(?:buying|selling|bought|sold|owns))\b/.test(q)){
    const c=source('insider'),filings=c?.evidence||[];
    const sale=/\b(sold|selling|sales?)\b/.test(q);
    const matches=filings.filter(e=>/^Form 4/.test(e.title)&&(sale?/\bSale\b/:/\bBuy\b/).test(e.meta||'')).slice(0,2);
    (matches.length?matches:filings.slice(0,1)).forEach(link);
    add('insider',[...matches.map(e=>clip(e.title)+' · '+clip(e.meta)),clip(c?.status)||'No insider report is available for '+symbol+'.',
      'Trading volume cannot identify buyers or sellers.'].join(' '));
  }
  if(/\b(news|stories|story|headline\w*|catalyst\w*|happened|announcement\w*|recent developments|updates?)\b/.test(q)||topics.includes('cause')||fromLast('news')&&/\b(source|link|more)\b/.test(q)){
    const now=Date.now(),items=(source('news')?.evidence||[]).filter(e=>{
      const age=now-Date.parse(e.date);return e.title&&safeHref(e.url||e.link)&&age>=0&&age<90*86400000;
    }).sort((a,b)=>Date.parse(b.date)-Date.parse(a.date));
    const fresh=items.filter(e=>!e.context&&now-Date.parse(e.date)<14*86400000);
    const out=(fresh.length?fresh:items).slice(0,2);
    out.forEach(link);
    add('news',out.length?(fresh.length?'Recent news':'Background only')+' for '+symbol+'\n'+out.map(e=>new Date(e.date).toISOString().slice(0,10)+' · '+clip(e.title)).join('\n'):
      r.imported?'News is off for imported prices.':!linked?'News checks are still running.':'No recent story was verified for '+symbol+'. This does not rule out news.');
  }
  for(const [topic,re] of [['fundamentals',/\b(revenue|profitability|annual|earnings|financials?|margin|fundamentals?|company reports?)\b/],
    ['events',/\b(filings?|sec|dilution|financing|events?)\b/],['social',/\b(social|reddit|stocktwits|sentiment)\b/]]){
    if(!re.test(q))continue;
    const c=source(topic);(c?.evidence||[]).slice(0,2).forEach(link);
    add(topic,[c?.status,...(c?.notes||[])].filter(Boolean).map(clip).join(' ')||'No verified '+(topic==='events'?'filings':topic==='social'?'social posts':'financial figures')+' are available here.');
  }
  if(/\b(compare|vs|versus|market|benchmark|spy|xiu|outperform\w*|beat)\b/.test(q)){
    const bench=fwBenchmark(r),bars=r.barsData||[],b=new Map((r.benchBars||[]).map(v=>[v.date,v.close]));
    const span=requested?Number(requested[1]):63,first=bars.at(-1-span);
    if(span>0&&first?.close>0&&b.get(first.date)>0&&b.get(r.date)>0){
      const own=r.price/first.close-1,other=b.get(r.date)/b.get(first.date)-1;
      add('compare','Over '+span+' trading days, '+symbol+' moved '+pct(own)+' and '+bench+' moved '+pct(other)+
        '. The difference was '+fmt((own-other)*100,2)+' percentage points, before costs and dividends.');
    }else add('compare','I need matching dates for '+symbol+' and '+(bench||'the benchmark')+' to compare those price moves.');
  }
  if(/\b(cancel\w*|invalid\w*|stop|wrong|change your mind|sell|exit|take profit)\b/.test(q)&&!scenario)
    add('exit','There is no proven sell signal. '+(num(plan.stop)?'The example stop is '+cash(plan.stop)+', '+fmt(Math.abs(1-plan.stop/r.price)*100,1)+'% '+(plan.stop<=r.price?'below':'above')+' the close. A sale could happen at a worse price.':''));
  if(/\b(buy|entry|enter|wait|hold|invest|worth it|good time|timing|should i)\b/.test(q)&&!scenario&&!topics.includes('exit')){
    add('entry',[researchTitle(r)+'.',base,'There is no proven buy signal.',num(ind.s50)?'The close is '+(r.price>=ind.s50?'at or above':'below')+' the 50-day average of '+cash(ind.s50)+'.':''].filter(Boolean).join(' '));
  }
  if(/\b(score|coverage|evidence|confidence|reliable|accuracy|chances?|probability|odds|explain simply|not enough|unverified)\b/.test(q)||overview){
    add('score',[base,'The old score of '+r.score+'/100 describes past data. It does not mean a '+r.score+'% chance of making money.'].filter(Boolean).join(' '));
  }
  if(!facts.length&&follow){
    add('explain',fromLast('scenario')?'Multiply the share count by the price change per share. Cash left over stays unchanged.':
      fromLast('forecast')?'StockScope checks past price moves over the selected period. The estimate uses the dated close on the chart. It cannot predict unexpected news.':
      fromLast('rsi')?'RSI compares the size of recent gains and losses. A high reading can persist while prices keep rising.':
      [priceContext(r),base].filter(Boolean).join(' ')||quote);
  }
  const unknown=!facts.length;
  if(unknown)add('unknown','I could not match that question to a figure for '+symbol+'. '+quote+' Try asking about a news story, a price change or a specific dollar amount.');
  if(r.stale)facts.unshift('Saved prices may be old. Refresh before using these figures.');
  return {symbol,topics,unknown,blocked:!!scenario?.invalid,scenario:scenario&&!scenario.invalid?scenario:null,refs:refs.slice(0,5),text:facts.join('\n\n')};
}
function ultronAnswer(r,q){return ultronResearch(r,q).text;}
