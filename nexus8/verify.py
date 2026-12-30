"""Standard-library audit independent of JavaScript, the model fit and research packages."""
import math, datetime as dt, gzip, json, random, statistics as st
from pathlib import Path
from collections import defaultdict
ROOT=Path(__file__).resolve().parents[1]
EV=ROOT/'evidence'
def unpack(p):return json.loads(gzip.decompress((EV/p).read_bytes()))
def near(x,y,tol=2e-11):
    if not math.isclose(x,y,abs_tol=tol,rel_tol=tol):raise AssertionError((x,y))
def days(c,before):
    a=dt.date.fromisoformat(c['from'])
    out=[str(a+dt.timedelta(days=i)) for i,k in enumerate(c['codes']) if k in 'oe']
    return [d for d in out if d<before]
def bysymbol(m):
    source={}
    for sym,x in m['feeds'].items():
        source[sym]={v[0]:v for v in x['values']}
        if len(source[sym])!=len(x['values']):raise ValueError('Duplicate')
    return source
def adjusted_price(row,field=4):return row[field]*row[6]/row[4]
def boot(dates,g,seed):
    # Circular moving blocks, preserve the complete same-origin cross-section and zero-coverage origins.
    p=[(sum(g[k]),len(g[k])) for k in dates]
    rng=random.Random(seed);n=len(p);lag=4;v=[]
    for _ in range(4000):
        total=0;count=0
        for offset in range(0,n,lag):
            j=rng.randrange(n)
            for k in range(min(n-offset,lag)):
                q,m=p[(j+k)%n];total+=q;count+=m
        if count:v.append(total/count)
    v.sort()
    return [v[int(frac*(len(v)-1))] for frac in (.025,.975)]
def compare(summary,m,grid):
    code,h=summary['code'],summary['h']
    doc=unpack(code+'-'+str(h)+'.json.gz')
    assert doc['summary']==summary
    symbols=bysymbol(m);b=m['calendar']['benchmark']
    idx={d:j for j,d in enumerate(grid)}
    dates=grid[next(j for j,d in enumerate(grid) if d>='2023-01-01'):len(grid)-h-1:h+2]
    expected={(d,s) for d in dates for s in m['calendar']['sectors']}
    obs=doc['observations']
    seen=[(r['date'],r['symbol']) for r in obs]+[(o[0],o[1]) for o in doc['omitted']]
    assert len(seen)==len(expected)==summary['attempted'] and set(seen)==expected
    costs=defaultdict(list);other=defaultdict(list);adjusted=defaultdict(list)
    adjwins=0;adjn=0;wins=0;n=0;matched=0;crossed=0
    for r in obs:
        d,s=r['date'],r['symbol'];j=idx[d];a=grid[j+2];z=grid[j+h+1]
        assert (r['entryDate'],r['exitDate'])==(a,z)
        for t in (b,s):
            for dd in grid[j:j+h+2]:
                row=symbols[t][dd];assert row[3]<=min(row[1],row[4])<=max(row[1],row[4])<=row[2]
        def gross(t):return symbols[t][z][4]/symbols[t][a][1]
        def total(t):return symbols[t][z][6]/adjusted_price(symbols[t][a],1)
        net=gross(s)-1-.003
        y=int(net>gross(b)-1)
        ya=int(total(s)-1-.003>total(b)-1)
        for name,x in [('original',r['original']),('paired',r['p']),('expanding',r['estimates']['expanding'])]:
            if x is not None:adjusted[name].append((x-ya)**2)
        adjn+=1;adjwins+=ya
        if r['y'] is None:
            assert r['reason']
            continue
        near(net,r['net']);near(net-(gross(b)-1),r['excess']);assert r['y']==y
        near(symbols[s][z][4],r['exitClose'])
        crossed+=int(y!=ya)
        for t in (s,b):
            f=[symbols[t][day][6]/symbols[t][day][4] for day in grid[j:j+h+2]]
            assert all(abs(new/old-1)<=.001 for old,new in zip(f,f[1:]))
        n+=1;wins+=y
        if r['original'] is None:continue
        matched+=1
        for key,x in {'original':r['original'],**r['estimates']}.items():
            assert 0<=x<=1
            costs[key].append((x-y)**2)
        other[d].append(costs['n7'][-1]-costs['original'][-1])
    assert matched==summary['common'] and n==summary['settled'] and len(obs)==summary['eligible']
    for k,v in costs.items():near(st.mean(v),summary['metrics'][k]['brier'])
    assert len(set(map(len,adjusted.values())))==1
    return dict(code=code,h=h,attempted=len(seen),common=matched,dates=len(dates),daysWithMatches=sum(bool(other[d]) for d in dates),
                brierDifference=st.mean(costs['n7'])-st.mean(costs['original']),interval=boot(dates,other,83+h),
                allIssuedAdjusted=dict(n=adjn,hit=adjwins/adjn,brier={k:st.mean(v) for k,v in adjusted.items()}),
                changedBinaryOutcomesInSettled=crossed)
def verify_nav(code,v,m,grid):
    doc=unpack(code+'-factor-rows.json.gz');src=bysymbol(m);bench=m['calendar']['benchmark']
    days_idx={s:j for j,s in enumerate(grid)};syms=doc['symbols']
    assert syms==sorted(m['calendar']['sectors'])
    assert len(doc['orders'])==v['periods'] and len(doc['navDates'])==1+v['periods']*5
    before=None
    for n,order in enumerate(doc['orders']):
        j=days_idx[order['signal']];a=order['entry'];z=order['exit']
        assert order['trainedThrough']<order['signal'] and grid[j+2]==a and grid[j+6]==z
        assert before is None or before==j+1
        before=j+6
        for name,w in order['weights'].items():
            near(sum(w),1);assert min(w)>=-1e-10 and max(w)<=.200001
            if name=='Min variance':
                by=defaultdict(float)
                for s,weight in zip(syms,w):by[m['calendar']['sectors'][s]]+=weight
                assert max(by.values())<=.400001
            nav=doc['nav'][name]
            gross=sum(x*src[s][z][6]/adjusted_price(src[s][a],1) for s,x in zip(syms,w))
            near(nav[(n+1)*5]/nav[n*5],gross-.003)
        near(doc['nav'][bench][(n+1)*5],src[bench][z][6]/adjusted_price(src[bench][v['firstEntry']],1))
    for name,nav in doc['nav'].items():
        risk=v['risks'][name]
        rets=[y/x-1 for x,y in zip(nav,nav[1:])]
        near(nav[-1]-1,risk['total']);near(st.mean(rets)/st.stdev(rets)*math.sqrt(252),risk['sharpe'])
        high=0;dd=0
        for x in nav:
            high=max(high,x);dd=min(dd,x/high-1)
        near(dd,risk['maxDD'])
        if all(v['fx']):near(1000*nav[-1]*v['fx'][1]/v['fx'][0],risk['cad1000'])
    return {'portfolios':len(doc['nav']),'periods':len(doc['orders'])}
def verify():
    if not __debug__:raise RuntimeError('Run without -O')
    raw=unpack('prices.json.gz')
    runs=json.loads((EV/'paired.json').read_bytes());study=json.loads((EV/'study.json').read_bytes())
    check={'forecasts':[],'risk':{}}
    for code in ['US','CA']:
        m=raw['markets'][code];grid=days(m['calendar'],raw['before'])
        for s in runs:
            if s['code']==code:check['forecasts'].append(compare(s,m,grid))
        check['risk'][code]=verify_nav(code,study[code],m,grid)
    return check
if __name__=='__main__':
    import sys
    if len(sys.argv)>1:EV=Path(sys.argv[1])
    print(json.dumps(verify(),allow_nan=False,indent=2))
