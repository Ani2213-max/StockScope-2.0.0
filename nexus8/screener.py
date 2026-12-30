"""Adapter for xang1234/stock-screener static-scan-v2 and static-scoreboard-v1."""
import concurrent.futures as cf, hashlib, json, gzip, datetime as dt, re, math, sys
from pathlib import Path
from feeds import STATIC, get, MARKETS, ROOT

def require(ok,msg):
    if not ok: raise ValueError(msg)
def number(v):
    return v if type(v) in (int,float) and math.isfinite(v) else None
def parse(code,source=None):
    require(code in MARKETS,'Invalid market')
    digests={}
    def fetch(key,path):
        b=(source/(key+'.json')).read_bytes() if source else get(STATIC+path)
        digests[key]=hashlib.sha256(b).hexdigest()
        return json.loads(b)
    manifest=fetch('scan','manifest.json')
    entry=manifest['markets'][code]; country=code.lower()
    base=manifest['data_root']
    require(re.fullmatch('g/[A-Za-z0-9_-]+/',base),'Unrecognized generation')
    dt.date.fromisoformat(entry['as_of_date'])
    require(entry['market']==code and entry['features']['scan'] and
            entry['freshness']['date_coherence_status'] in ('coherent','partial') and
            entry['freshness']['scan_as_of_date']==entry['as_of_date']==entry['freshness']['snapshot_as_of_date'],'Incoherent scan publication')
    root='markets/'+country+'/'
    require(entry['pages']['scan']['path']==root+'scan/manifest.json','Missing scan endpoint')
    sm=fetch(country+'manifest',base+root+'scan/manifest.json')
    day=sm['as_of_date']
    require(day==entry['as_of_date']==entry['rs_as_of_date']==sm['rs_as_of_date'] and
            sm['schema_version']=='static-scan-v2' and 0<len(sm['chunks'])<=60,'Mismatched scan or RS date')
    def load_chunk(k):
        chunk=sm['chunks'][k]; rel=root+'scan/chunks/chunk-%04d.json'%(k+1)
        require(chunk['path']==rel,'Wrong chunk path')
        obj=fetch(country+str(k),base+rel)
        require(all(obj[t]==sm[t] for t in ['as_of_date','rs_as_of_date','run_id','market_rs_run_id','schema_version','rs_formula_version']) and
                obj['chunk_index']==k+1 and len(obj['rows'])==chunk['count'],'Mixed snapshot or truncated scan')
        rows=[]
        for x in obj['rows']:
            sym=x['symbol'];ex=x['exchange']
            require(re.fullmatch('[A-Z0-9.-]{1,24}',sym) and x['currency']==MARKETS[code]['currency'],'Unsupported symbol or currency')
            require((code=='US' and ex in ['XNAS','XNYS','XASE'] and '.' not in sym) or
                    (code=='CA' and ((ex=='XTSE' and sym.endswith('.TO')) or (ex=='XTNX' and sym.endswith('.V')))),
                    'Venue mismatch '+sym)
            price=number(x.get('current_price'));rs=number(x.get('rs_rating'))
            if x.get('rs_as_of_date')!=day or rs is not None and not 0<=rs<=100:rs=None
            if price is not None and price<=0:price=None
            rows.append([sym,str(x.get('company_name') or '')[:120],ex,price,rs,number(x.get('stage')),
                         number(x.get('composite_score')),x.get('data_status')=='complete'])
        return rows
    with cf.ThreadPoolExecutor(3) as pool:
        rows=[r for arr in pool.map(load_chunk,range(len(sm['chunks']))) for r in arr]
    require(len(rows)==sm['rows_total']==len(set(r[0] for r in rows)),'Duplicate or incomplete listings')
    board=fetch(country+'scoreboard',base+root+'scoreboard.json')
    require(board['market']==code and board['as_of_date']==day and board['schema_version']=='static-scoreboard-v1','Mismatched scoreboard')
    cards=[]
    for item in board['cohorts']:
        if item['origin']!='live' or item['retired']:continue
        for x in item['horizons']:
            if x['horizon_sessions']!=5:continue
            cards.append({k:x.get(k) for k in ('sample_size','signal_dates','pending_windows','thin','beat_benchmark_rate',
                                                'excess_sample_size','median_excess_return_pct','skipped_missing_history')}|
                        {'name':item['name']})
    stale=[v['symbol'] for v in entry['freshness']['key_markets_mismatched_symbols']]
    require(not set(stale).intersection({r[0] for r in rows}),'Stale constituent flagged')
    return dict(code=code,day=day,externalWarnings=stale,generated=sm['generated_at'],generation=base,rows=rows,sha256=digests,
                board=dict(through=board['ledger_through'],benchmark=board['benchmark'],missing=board['missing_sessions'],cards=cards))
if __name__=='__main__':
    out=Path(sys.argv[1]);src=Path(sys.argv[2]) if len(sys.argv)>2 else None
    scans={c:parse(c,src) for c in ('US','CA')}
    for c,s in scans.items():print(c,s['day'],len(s['rows']),sum(r[4]!=None for r in s['rows']),len(s['board']['cards']))
    buf=json.dumps(scans,allow_nan=False,separators=(',',':'),sort_keys=True).encode()
    (out/'screener.json.gz').write_bytes(gzip.compress(buf,mtime=0))
