"""Freeze the session calendar, exact derived OHLC panel and source digests."""
import datetime as dt, hashlib, gzip, json, sys
from pathlib import Path
from zoneinfo import ZoneInfo
import exchange_calendars as xc
import pandas as pd
from feeds import MARKETS, ROOT
def dump(x):
    return json.dumps(x,allow_nan=False,separators=(',',':'),sort_keys=True).encode()
def writegz(p,x):
    p.write_bytes(gzip.compress(dump(x),mtime=0))
def make_calendar(m):
    begin,end='2017-01-01','2027-12-31'
    cal=xc.get_calendar(m['id'],start=begin,end=end)
    days=set(cal.sessions); early=set(cal.early_closes)
    return dict(m,revision='xcals-'+xc.__version__,venues=['TOR'] if m['id']=='XTSE' else ['NMS','NYQ','PCX'],
                **{'from':begin,'through':end},codes=''.join('e' if d in early else 'o' if d in days else '-' for d in pd.date_range(begin,end)))
def prepare(source,dest,before):
    dest.mkdir(parents=True,exist_ok=True)
    dt.date.fromisoformat(before)
    data={'before':before,'markets':{},'hashes':{}}
    for code,m in MARKETS.items():
        cal=make_calendar(m)
        assert cal['from']<before<=cal['through']
        feeds={}
        for sym in [*m['sectors'],m['benchmark']]:
            b=(source/(sym+'.json')).read_bytes()
            data['hashes'][sym]=hashlib.sha256(b).hexdigest()
            resp=json.loads(b)['chart']
            if resp['error'] or len(resp['result'])!=1: raise ValueError('Provider error')
            x=resp['result'][0]; meta=x['meta']
            if (meta['symbol'],meta['currency'],meta['exchangeTimezoneName'],meta['dataGranularity'])!=(sym,m['currency'],m['zone'],'1d') or meta['exchangeName'] not in cal['venues']:
                raise ValueError('Incompatible listing '+sym)
            if meta['instrumentType']!=('ETF' if sym==m['benchmark'] else 'EQUITY'): raise ValueError('Wrong asset class')
            tz=ZoneInfo(m['zone']);q=x['indicators']['quote'][0];a=x['indicators']['adjclose'][0]['adjclose']
            rows=[]
            for i,t in enumerate(x['timestamp']):
                d=dt.datetime.fromtimestamp(t,tz).date().isoformat()
                if cal['from']<=d<before:
                    rows.append([d,*[q[k][i] for k in ('open','high','low','close','volume')],a[i]])
            feeds[sym]={'symbol':sym,'venue':meta['exchangeName'],'values':rows}
        data['markets'][code]={'calendar':cal,'feeds':feeds}
    # FX is for a separate end-to-end CAD translation, never an input feature.
    b=(source/'CAD=X.json').read_bytes()
    data['hashes']['CAD=X']=hashlib.sha256(b).hexdigest()
    fx=json.loads(b)['chart']['result'][0]; md=fx['meta']
    if (md['symbol'],md['currency'],md['instrumentType'],md['dataGranularity'])!=('CAD=X','CAD','CURRENCY','1d'): raise ValueError('Wrong FX')
    data['fx']={}
    for t,x in zip(fx['timestamp'],fx['indicators']['quote'][0]['close'],strict=True):
        d=dt.datetime.fromtimestamp(t,ZoneInfo(md['exchangeTimezoneName'])).date().isoformat()
        if d in data['fx']: raise ValueError('Duplicate FX')
        if d<before and x and x>0:data['fx'][d]=x
    writegz(dest/'prices.json.gz',data)
    (dest/'sources.json').write_bytes(dump(dict(exclusiveCutoff=before,rawYahooSha256=data['hashes'],normalizedSha256=hashlib.sha256(dump(data)).hexdigest())))
if __name__=='__main__':
    prepare(Path(sys.argv[1]),Path(sys.argv[2]),sys.argv[3])
