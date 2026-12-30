"""Fixed sources. Never promote a failed response to a fresh observation."""
from pathlib import Path
import json, urllib.request, urllib.parse, time, gzip, datetime as dt, concurrent.futures as cf
ROOT = Path(__file__).resolve().parent.parent
MARKETS = json.loads((ROOT/'nexus8/universe.json').read_text())
ASSETS = [sym for m in MARKETS.values() for sym in [*m['sectors'],m['benchmark']]]
STATIC='https://xang1234.github.io/stock-screener/static-data/'

def get(url,limit=16_000_000):
    req=urllib.request.Request(url,headers={'User-Agent':'StockScopeResearch/8'})
    with urllib.request.urlopen(req, timeout=35) as resp:
        raw=resp.read(limit+1)
        if len(raw)>limit: raise ValueError('Source exceeds size limit')
        if raw.startswith(b'\x1f\x8b'): raw=gzip.decompress(raw)
        if len(raw)>limit: raise ValueError('Payload exceeds size limit')
        json.loads(raw)
        return raw

def yahoo(sym,period='10y'):
    if sym not in ASSETS+['CAD=X'] or period not in ('10y','5y'): raise ValueError('Unsupported listing')
    b=get('https://query1.finance.yahoo.com/v8/finance/chart/'+sym+'?range='+period+'&interval=1d')
    j=json.loads(b)['chart']
    if j['error'] or len(j['result'])!=1 or j['result'][0]['meta']['symbol']!=sym: raise ValueError('Listing mismatch')
    return b

def download(where):
    where.mkdir(exist_ok=True,parents=True)
    def task(t):
        p=where/(t+'.json')
        if p.exists(): return
        b=yahoo(t)
        p.write_bytes(b)
        print(t,len(b),flush=True)
        time.sleep(0.45)
    with cf.ThreadPoolExecutor(3) as ex:
        list(ex.map(task,ASSETS+['CAD=X']))

if __name__=='__main__':
    import sys
    download(Path(sys.argv[1]))
