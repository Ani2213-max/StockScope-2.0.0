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
    ul='/* ULTRON BEGIN */'
    ue='/* ULTRON END */'
    if src.count(ul)!=1 or src.count(ue)!=1:raise ValueError('ULTRON markers missing')
    chat='\n'.join((N/f).read_text() for f in ['ultron.js','ultron-device.js','ultron-chat.js'])
    src=src[:src.index(ul)]+ul+'\n'+chat+'\n'+src[src.index(ue):]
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
    if len(sys.argv)==2:
        summary=json.loads(subprocess.check_output([sys.executable,str(N/'uncertainty.py'),sys.argv[1]]))
    else:
        summary=json.loads((N/'risk-intervals.json').read_text())
    # Prevent mixing simulated ranges from a different set of portfolios or dates.
    # JSON.stringify writes 1.0 as 1. Use the same numeric representation in both inputs.
    normalized=json.loads(json.dumps(data['study']),parse_int=float)
    for code,stats in summary.items():
        v=normalized[code]
        expected=hashlib.sha256(json.dumps([v["risks"],v["chart"]],sort_keys=True).encode()).hexdigest()
        if stats['studySha256']!=expected:raise ValueError('Mismatched risk history for '+code)
    if len(sys.argv)==2:
        (N/'risk-intervals.json').write_text(json.dumps(summary,sort_keys=True,indent=2)+chr(10))
    risk=json.dumps(summary,allow_nan=False,separators=(',',':'))
    if '<' in risk:raise ValueError('Unsafe risk data')
    nine=ROOT/'nexus9'
    report=json.loads((nine/'validation.json').read_text())
    if report['modelSha']!=hashlib.sha256((nine/'model.js').read_bytes()).hexdigest():
        raise ValueError('Price model changed. Replay before embedding scores.')
    if len(report['cells'])!=6 or {(r['code'],r['h']) for r in report['cells']}!={(x,h) for x in ['US','CA'] for h in [5,10,21]}:
        raise ValueError('Missing price comparisons')
    for cell in report['cells']:
        original=next(x for x in data['paired'] if x['code']==cell['code'] and x['h']==cell['h'])
        if any(cell[k]!=original[k] for k in ['attempted','review']) or cell['settled']['n']!=original['settled']:
            raise ValueError('Price replay does not match the outcome panel')
    summary9=json.dumps(report,allow_nan=False,separators=(',',':'))
    if '<' in summary9:raise ValueError('Unsafe replay')
    pieces.extend((nine/f).read_text() for f in ('model.js','tracker.js','research.js','review.js'))
    pieces.append('const N9_REPORT='+summary9+';')
    fixture=ROOT/'example'
    example=json.loads((fixture/'dashboard.json').read_text())
    if example['payload']['sandbox'] is not True or example['payload']['test'] is not True:
        raise ValueError('Only the synthetic demonstration may be bundled')
    panel_data=json.dumps(dict(report=example,key=(fixture/'registry-public.txt').read_text().strip()),
                          allow_nan=False,ensure_ascii=True,separators=(',',':'))
    if '<' in panel_data:raise ValueError('Unsafe display example')
    pieces.append('const N10_SAMPLE='+panel_data+';')
    pieces.append((ROOT/'nexus10/panel.js').read_text())
    pieces.extend(['const N8_ARCHIVE='+payload+';','const N8_RISK='+risk+';',
                   (N/'calibration.js').read_text(),(N/'ui.js').read_text()])
    block=begin+'\n'+'\n'.join(pieces)+'\n'+end
    if src.count(begin)!=1 or src.count(end)!=1:raise ValueError('N8 script tags missing')
    src=src[:src.index(begin)]+block+src[src.index(end)+len(end):]
    a='/* N8 STYLE BEGIN */';b='/* N8 STYLE END */'
    src=src[:src.index(a)]+a+'\n'+(N/'style.css').read_text()+(ROOT/'nexus10/panel.css').read_text()+'\n'+src[src.index(b):]
    for dest in (DOC/'index.html',ROOT/'StockScope-Safari.html'):dest.write_bytes(src.encode())
    sw=DOC/'sw.js'
    sig=hashlib.sha256(src.encode()+(DOC/'manifest.webmanifest').read_bytes()+(DOC/'icons/icon.svg').read_bytes()).hexdigest()
    text,count=re.subn(r'const CACHE = PREFIX \+ "[^"]+";', 'const CACHE = PREFIX + "nexus-10.0-'+sig[:16]+'";',sw.read_text())
    if count!=1:raise ValueError('Service worker cache declaration missing')
    sw.write_bytes(text.encode())
    print('NEXUS 10 Safari',len(src.encode()),hashlib.sha256(src.encode()).hexdigest())
if __name__=='__main__':main()
