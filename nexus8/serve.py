"""Optional read-only localhost bridge for the two fixed listing sets. Standard library only."""
import concurrent.futures as cf, json, threading, time, sys, webbrowser
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from urllib.parse import urlparse
from feeds import ROOT, MARKETS, yahoo
from screener import parse

def market(code):
    m=MARKETS[code]
    def task(sym):
        data=json.loads(yahoo(sym,'5y'))
        ts=int(time.time()*1000)
        return dict(symbol=sym,requestSymbol=sym,payload=data,fetchedAt=ts,source='yahoo')
    with cf.ThreadPoolExecutor(3) as pool:
        return list(pool.map(task,[*m['sectors'],m['benchmark']]))

_FILES={'/':'index.html','/index.html':'index.html','/sw.js':'sw.js','/manifest.webmanifest':'manifest.webmanifest',
        '/icons/icon.svg':'icons/icon.svg'}
_ENDPOINTS={'/data/'+service+'/'+code:(func,code) for service,func in [('market',market),('scan',parse)] for code in MARKETS}
_locks={k:threading.Lock() for k in _ENDPOINTS};_cache={}
def retrieve(key):
    func,code=_ENDPOINTS[key]
    with _locks[key]:
        t,data=_cache.get(key,(-1,None))
        if data and time.monotonic()-t<300:return data
        data=json.dumps(func(code),allow_nan=False,separators=(',',':')).encode()
        _cache[key]=(time.monotonic(),data)
        return data

class Local(BaseHTTPRequestHandler):
    def do_GET(self):
        port=self.server.server_address[1]
        host=self.headers.get('Host','')
        if host not in ('localhost:'+str(port),'127.0.0.1:'+str(port)) or self.headers.get('Origin','http://'+host)!='http://'+host:
            return self.send_error(403)
        if self.path in _FILES:
            f=ROOT/'docs'/_FILES[self.path]
            body=f.read_bytes()
            typ={'.html':'text/html','.svg':'image/svg+xml','.js':'text/javascript','.webmanifest':'application/manifest+json'}[f.suffix]
        elif self.path in _ENDPOINTS:
            if self.headers.get('X-StockScope')!='8' or self.headers.get('Sec-Fetch-Site','same-origin')!='same-origin':
                return self.send_error(403)
            typ='application/json'
            try:
                body=retrieve(self.path)
            except Exception as e:
                print('Feed unavailable',type(e).__name__,str(e)[:90],flush=True)
                return self.send_error(502,'Feed unavailable or inconsistent')
        else:return self.send_error(404)
        self.send_response(200);self.send_header('Cache-Control','no-store')
        self.send_header('Content-Type',typ+'; charset=utf-8')
        self.send_header('X-Content-Type-Options','nosniff')
        self.send_header('Content-Length',str(len(body)))
        self.end_headers();self.wfile.write(body)

if __name__=='__main__':
    args=[x for x in sys.argv[1:] if x!='--open']
    server=ThreadingHTTPServer(('127.0.0.1',int(args[0]) if args else 8878),Local)
    url='http://127.0.0.1:'+str(server.server_address[1])+'/'
    print('StockScope NEXUS 10   '+url+'   Ctrl+C to stop',flush=True)
    if '--open' in sys.argv:webbrowser.open(url)
    try:server.serve_forever()
    except KeyboardInterrupt:pass
    finally:server.server_close()
