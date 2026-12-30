"""Embed the Safari app's reviewed display snapshot and modules. No network needed."""
from pathlib import Path
import json,hashlib,re,subprocess,sys
N=Path(__file__).resolve().parent
ROOT=N.parent
DOC=ROOT/'docs'
def once(s,a,b):
    if s.count(a)!=1:raise ValueError('Review embedding point '+a[:70])
    return s.replace(a,b)
def main():
    src=(DOC/'index.html').read_text()
    if (ROOT/'StockScope-Safari.html').read_text()!=src:raise ValueError('Delivery paths disagree')
    begin='/* N8 MODULES BEGIN */'
    end='/* N8 MODULES END */'
    if len(sys.argv)==2:
        payload=subprocess.check_output(['node',str(N/'display.cjs'),sys.argv[1]]).decode()
    else:
        payload=src.split('const N8_ARCHIVE=',1)[1].split(';\n',1)[0]
    data=json.loads(payload)
    if '<' in payload or any('values' in feed for m in data['markets'].values() for feed in m['feeds'].values()):
        raise ValueError('Unsafe data payload')
    pieces=[(ROOT/'research'/('nexus7-'+name+'.js')).read_text() for name in ('sessions','factors','provider')]
    pieces.extend((N/f).read_text() for f in ('engine.js','ledger.js','safari-data.js'))
    pieces.extend(['const N8_ARCHIVE='+payload+';',(N/'ui.js').read_text()])
    block=begin+'\n'+'\n'.join(pieces)+'\n'+end
    if src.count(begin)!=1 or src.count(end)!=1:raise ValueError('N8 script tags missing')
    src=src[:src.index(begin)]+block+src[src.index(end)+len(end):]
    a='/* N8 STYLE BEGIN */';b='/* N8 STYLE END */'
    src=src[:src.index(a)]+a+'\n'+(N/'style.css').read_text()+'\n'+src[src.index(b):]
    for dest in (DOC/'index.html',ROOT/'StockScope-Safari.html'):dest.write_bytes(src.encode())
    sw=DOC/'sw.js'
    sig=hashlib.sha256(src.encode()+(DOC/'manifest.webmanifest').read_bytes()+(DOC/'icons/icon.svg').read_bytes()).hexdigest()
    text,count=re.subn(r'const CACHE = PREFIX \+ "[^"]+";', 'const CACHE = PREFIX + "nexus-8.0-'+sig[:16]+'";',sw.read_text())
    if count!=1:raise ValueError('Service worker cache declaration missing')
    sw.write_bytes(text.encode())
    print('NEXUS 8 Safari',len(src.encode()),hashlib.sha256(src.encode()).hexdigest())
if __name__=='__main__':main()
