"""Freeze a new display-only snapshot independently of the evaluation cutoff."""
from feeds import MARKETS,ROOT,ASSETS
from prepare import dump,writegz
from pathlib import Path
from zoneinfo import ZoneInfo
import datetime as dt,hashlib,json,gzip,sys
def preview(source,out,before):
    prices=json.loads(gzip.decompress((out/'prices.json.gz').read_bytes()))
    scans=json.loads(gzip.decompress((out/'screener.json.gz').read_bytes()))
    dst={'before':before,'markets':{},'hashes':{},'crossChecks':{}}
    for code,m in prices['markets'].items():
        cal=m['calendar'];dt.date.fromisoformat(before)
        if not cal['from']<before<=cal['through']: raise ValueError('Calendar coverage')
        tickers={r[0]:r[3] for r in scans[code]['rows']}
        for sym,feed in m['feeds'].items():
            blob=(source/(sym+'.json')).read_bytes()
            dst['hashes'][sym]=hashlib.sha256(blob).hexdigest()
            y=json.loads(blob)['chart']
            if y.get('error') or len(y['result'])!=1:raise ValueError('Feed error')
            x=y['result'][0];meta=x['meta']
            if (meta['symbol'],meta['exchangeName'],meta['currency'],meta['exchangeTimezoneName'],meta['dataGranularity'])!=(sym,feed['venue'],cal['currency'],cal['zone'],'1d'):raise ValueError('Listing mismatch')
            if meta['instrumentType']!=('ETF' if sym==cal['benchmark'] else 'EQUITY'):raise ValueError('Wrong asset type')
            tz=ZoneInfo(cal['zone']);q=x['indicators']['quote'][0];a=x['indicators']['adjclose'][0]['adjclose']
            vals=[]
            for i,t in enumerate(x['timestamp']):
                d=dt.datetime.fromtimestamp(t,tz).date().isoformat()
                if d<before:vals.append([d,*[q[k][i] for k in ('open','high','low','close','volume')],a[i]])
            feed['values']=vals[-525:]
            if vals[-1][0]==scans[code]['day'] and tickers.get(sym) and vals[-1][4]:
                gap=abs(tickers[sym]/vals[-1][4]-1)
                dst['crossChecks'][sym]=gap
                if gap>.001:raise ValueError('Snapshot price conflict '+sym)
        dst['markets'][code]=m
    writegz(out/'preview.json.gz',dst)
    print('Tickers compared',len(dst['crossChecks']),'max relative gap',max(dst['crossChecks'].values(),default=None))
if __name__=='__main__':preview(Path(sys.argv[1]),Path(sys.argv[3]) if len(sys.argv)>3 else ROOT/'evidence',sys.argv[2])
