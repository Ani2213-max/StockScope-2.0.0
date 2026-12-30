"""Independent adjusted-price research. Cannot modify the PWA ledger."""
from pathlib import Path
import json, gzip, sys, os, math
from prepare import ROOT, dump, writegz
import pandas as pd
import numpy as np
from vendor import vibe_trading as vibe, alphasift as gate
from skfolio.optimization import MeanRisk
from skfolio import RiskMeasure
import quantstats as qs
import alphalens as al
import lightgbm as lgb

FACTORS=['Momentum','Reversal','Near high','Low RSI','LightGBM']
def matrix(m,before):
    c=m['calendar']
    dates=[d for d,k in zip(pd.date_range(c['from'],c['through']),c['codes'],strict=True)
           if k in 'oe' and str(d.date())<before]
    data={}
    for sym,x in m['feeds'].items():
        frame=pd.DataFrame(x['values'],columns=['date','open','high','low','close','volume','adj'])
        frame.index=pd.to_datetime(frame.pop('date'))
        if frame.index.has_duplicates or not frame.index.isin(dates).all(): raise ValueError('Duplicate or non-session '+sym)
        data[sym]=frame.reindex(dates)
    fields={k:pd.DataFrame({s:f[k] for s,f in data.items()}) for k in frame}
    for k,v in fields.items():
        if not np.isfinite(v.values).all() or (v.values<(0 if k=='volume' else 1e-15)).any():
            raise ValueError('Incomplete panel, cannot replace assets retrospectively: '+k)
    if ((fields['open']>fields['high'])|(fields['open']<fields['low'])|
        (fields['close']>fields['high'])|(fields['close']<fields['low'])).values.any():raise ValueError('Impossible OHLC')
    return fields['open']*(fields['adj']/fields['close']),fields['adj']

def features(px):
    panel={'close':px}
    d=px.diff(); pos=d.clip(lower=0).rolling(14).sum(); den=d.abs().rolling(14).sum()
    return {'Momentum':vibe.carhart_mom(panel),'Reversal':vibe.strev(panel),'Near high':vibe.high52w(panel),
            'Low RSI':vibe.zscore(-100*pos/den.where(den>0)),
            'Volatility':vibe.zscore(px.pct_change(fill_method=None).rolling(21).std()),
            'Trend':vibe.zscore(px/px.shift(63)-1)}
def allocation(returns,sectors):
    if len(returns)!=252 or not np.isfinite(returns).all().all(): raise ValueError('Incomplete optimization window')
    groups=sorted(set(sectors.values()))
    G=np.array([[float(sectors[k]==g) for k in returns.columns] for g in groups])
    model=MeanRisk(risk_measure=RiskMeasure.VARIANCE,min_weights=0,max_weights=.20,budget=1.,
                   left_inequality=G,right_inequality=np.full(len(groups),.40),solver='CLARABEL')
    model.fit(returns)
    w=np.array(model.weights_,float)
    if not np.isfinite(w).all() or w.min() < -1e-7 or abs(sum(w)-1)>1e-7: raise ValueError('Optimizer infeasible')
    w=np.maximum(w,0);w=w/sum(w)
    if w.max()>.2000001 or (G@w).max()>.4000001:raise ValueError('Cap breached')
    return w

def rank_weights(scores,k=5):
    if len(scores)<k or not np.isfinite(scores).all():raise ValueError('No valid ranking')
    # Series is in deterministic, alphabetical ticker order for ties.
    order=np.argsort(-np.asarray(scores),kind='stable')
    w=np.zeros(len(scores));w[order[:k]]=1/k
    return w
def fit_model(history,origin):
    if not history or max(z[0] for z in history)>=origin: raise ValueError('Immature training target')
    X=np.vstack([z[1] for z in history]);y=np.hstack([z[2] for z in history])
    return lgb.train(dict(objective='binary',max_depth=3,num_leaves=7,learning_rate=.05,min_data_in_leaf=60,
                          lambda_l2=5,verbosity=-1,seed=83,num_threads=1,deterministic=True,force_col_wise=True),
                     lgb.Dataset(X,label=y),num_boost_round=40)
def diagnostics(frame,name):
    x=frame[['date','asset',name,'5D']].rename(columns={name:'factor'}).set_index(['date','asset']).sort_index()
    x['factor_quantile']=x.groupby(level='date')['factor'].transform(
        lambda r:pd.qcut(r.rank(method='first'),5,labels=False)+1)
    ic=al.performance.factor_information_coefficient(x)['5D']
    means=al.performance.mean_return_by_quantile(x,by_date=True,demeaned=False)[0]['5D'].groupby(level='factor_quantile').mean()
    hac=gate._newey_west_t_stat(ic.tolist(),max_lag=4)
    origins=ic.index
    mid=origins[len(origins)//2]
    ends=frame.groupby('date')['exit'].first()
    halves=[gate._classify_split_half(str(t.date()),str(ends.loc[t].date()),str(mid.date())) for t in origins]
    half=[ic[np.array(halves)==k] for k in ('h1','h2')]
    return dict(name=name,dates=int(ic.count()),ic=float(ic.mean()),halves=[float(g.mean()) for g in half],
                halfT=[gate._newey_west_t_stat(g.tolist(),max_lag=4) for g in half],
                t=hac,p=gate._positive_gate_p_value(hac),quintiles=means.tolist(),
                spread=float(means.loc[5]-means.loc[1]))
def risk(nav):
    returns=nav.pct_change(fill_method=None).dropna()
    dd=float(qs.stats.max_drawdown(nav*1000))
    assert abs(dd-float((nav/nav.cummax()-1).min()))<1e-9
    return dict(total=float(nav.iloc[-1]-1),maxDD=dd,sharpe=float(qs.stats.sharpe(returns,rf=0.,periods=252)),
                volatility=float(qs.stats.volatility(returns,periods=252)),
                annual=float(nav.iloc[-1]**(365.2425/(nav.index[-1]-nav.index[0]).days)-1))
def cad_translation(code,fx,nav):
    if code=='CA':return float(nav.iloc[-1]*1000)
    # Same-date reference marks, never used to select or value an intraday fill.
    a=fx.get(str(nav.index[0].date()));b=fx.get(str(nav.index[-1].date()))
    return float(nav.iloc[-1]*1000*b/a) if a and b and a>0 and b>0 else None

def portfolio(bars,code,fx,passive=False):
    start=bars[0]['start'];dates=[start]
    vals=[1.0];scale=1.;endpoints={bp:1.0 for bp in [10,30,50]}
    for item in bars:
        gross=np.array(item['ratios'])
        dates.extend(item['dates'])
        if passive:
            vals.extend(gross.tolist());continue
        path=scale*gross
        path[-1]-=scale*.003
        if min(path)<=0: raise ValueError('Wipeout')
        vals.extend(path.tolist());scale=vals[-1]
        for bp in endpoints:endpoints[bp]*=gross[-1]-bp/10000
    nav=pd.Series(vals,index=dates)
    assert nav.index.is_monotonic_increasing and nav.index.is_unique
    if passive:endpoints={bp:nav.iloc[-1] for bp in endpoints}
    assert abs(endpoints[30]-nav.iloc[-1])<1e-9
    return {**risk(nav),'cad1000':cad_translation(code,fx,nav),'endingMultipliers':endpoints},nav

def run(raw,code,out):
    m=raw['markets'][code];cal=m['calendar'];syms=sorted(cal['sectors']);b=cal['benchmark']
    op,cl=matrix(m,raw['before']);dt=cl.index;f=features(cl[syms]);rets=cl[syms].pct_change(fill_method=None)
    first=dt.searchsorted('2023-01-01');last=len(dt)-7
    train,tests,orders=[],[],[]
    start=first-5*((first-max(253,dt.searchsorted('2018-01-01')))//5)
    bars={n:[] for n in [*FACTORS,'Equal','Min variance',b]}
    for i in range(start,last+1,5):
        X=np.column_stack([a.iloc[i].values for a in f.values()])
        if not np.isfinite(X).all(): raise ValueError('Invalid feature at '+str(dt[i]))
        if i>=first:
            hist=[o for o in train if o[0]<i]
            if len(tests)%13==0:
                model=fit_model(hist,i);fit_exit=hist[-1][0]
            pred=model.predict(X,num_threads=1)
            scores={n:f[n].iloc[i].values for n in FACTORS[:-1]};scores['LightGBM']=pred
            w={n:rank_weights(v) for n,v in scores.items()}
            w['Equal']=np.full(len(syms),1/len(syms))
            w['Min variance']=allocation(rets.iloc[i-251:i+1],cal['sectors'])
            orders.append(dict(signal=str(dt[i].date()),trainedThrough=str(dt[fit_exit].date()),
                               entry=str(dt[i+2].date()),exit=str(dt[i+6].date()),
                               weights={n:v.tolist() for n,v in w.items()}))
        # Read the future only after deciding which stocks to hold.
        exit_rel=cl.iloc[i+6]/op.iloc[i+2]
        active=exit_rel[syms].values-exit_rel[b]-.003
        train.append((i+6,X,(active>0).astype(int)))
        if i<first:continue
        tests.append(pd.DataFrame({'date':dt[i],'exit':dt[i+6],'asset':syms,'5D':active,**scores}))
        rel=(cl[syms].iloc[i+2:i+7]/op[syms].iloc[i+2]).values
        span={'dates':dt[i+2:i+7],'start':dt[i+1]}
        for n,v in w.items():bars[n].append({**span,'ratios':rel@v})
        bars[b].append({**span,'ratios':cl[b].iloc[i+2:i+7].values/op[b].iloc[first+2]})
    table=pd.concat(tests,ignore_index=True)
    diag=[diagnostics(table,n) for n in FACTORS]
    risks={};navs={}
    for n,items in bars.items():
        risks[n],navs[n]=portfolio(items,code,raw['fx'],n==b)
    nav=pd.DataFrame(navs)
    assert np.isfinite(nav.values).all()
    export=table.copy()
    for col in ['date','exit']:export[col]=export[col].dt.strftime('%Y-%m-%d')
    writegz(out/(code+'-factor-rows.json.gz'),dict(symbols=syms,orders=orders,columns=list(export.columns),
                                                  rows=export.values.tolist(),navDates=nav.index.strftime('%Y-%m-%d').tolist(),
                                                  nav={n:v.tolist() for n,v in navs.items()}))
    weights=allocation(rets.tail(252),cal['sectors'])
    riskEx=float((rets.tail(252)@weights).std()*math.sqrt(252))
    fx=[raw['fx'].get(str(d.date())) for d in [nav.index[0],nav.index[-1]]] if code=='US' else [1.,1.]
    stride=list(range(0,len(nav)-1,5))+[len(nav)-1]
    return dict(start=str(nav.index[0].date()),firstEntry=orders[0]['entry'],end=orders[-1]['exit'],periods=len(tests),
                fx=fx,risks=risks,diagnostics=diag,asOf=str(dt[-1].date()),weights=dict(zip(syms,weights.tolist())),
                volatility=riskEx,chart=dict(dates=nav.index[stride].strftime('%Y-%m-%d').tolist(),
                nav={n:v.iloc[stride].round(6).tolist() for n,v in navs.items()}))
def main(out):
    raw=json.loads(gzip.decompress((out/'prices.json.gz').read_bytes()))
    study={code:run(raw,code,out) for code in ('US','CA')}
    family=[d for m in study.values() for d in m['diagnostics']]
    for d,q in zip(family,gate._benjamini_hochberg_q_values([d['p'] for d in family]),strict=True):
        d['q']=q
        d['researchGate']=bool(d['dates']>=200 and q<=.05 and min(d['halves'])>0 and all(t is not None and t>=1.96 for t in d['halfT']))
        print(d['name'],d['dates'],round(d['ic'],4),q,d['researchGate'])
    (out/'study.json').write_bytes(dump(study))
if __name__=='__main__':
    main(Path(sys.argv[1]) if len(sys.argv)>1 else ROOT/'evidence')
