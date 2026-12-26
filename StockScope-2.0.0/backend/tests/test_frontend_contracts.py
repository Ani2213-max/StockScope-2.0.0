"""Frontend contract/a11y regression tests (gap #6). Synthetic data only.

These pin the TypeScript contracts to the real /api/command-center shapes in
app/command_center.py and keep DEMO mock generators isolated from production
screens. Runtime checks execute the shipped JS with node when available.
"""
import pathlib
import shutil
import subprocess

import pytest

WEB = pathlib.Path(__file__).resolve().parent.parent / "app" / "web"


def read(name):
    return (WEB / name).read_text()


def node(*args):
    exe = shutil.which("node")
    if not exe:
        pytest.skip("node unavailable")
    result = subprocess.run([exe, *args], cwd=WEB.parent.parent,
                            capture_output=True, text=True, timeout=60)
    assert result.returncode == 0, result.stdout + result.stderr
    return result.stdout


def test_live_contracts_match_structured_api_shapes():
    ts = read("stockscope_contracts.ts")
    live = ts[ts.index("Live API response contracts"):]
    # Real API: margins/valuation are structured objects, never label strings.
    assert "margins: LiveMargins" in live
    assert "valuation: LiveValuation" in live
    assert "gross_pct" in live and "operating_pct" in live and "net_pct" in live
    assert "forward_pe" in live and "ev_ebitda" in live
    assert 'margins: string' not in live and 'valuation: string' not in live
    # Fields the server actually sends (app/command_center.py).
    for field in ("listing_id", "eligibility", "targets", "risk_level",
                  "data_coverage", "quote_as_of", "day_change_pct",
                  "earnings_growth_pct", "roe_pct", "dividend_yield_pct",
                  "free_cad", "reserved_cad", "incomplete", "health",
                  "peer_average_growth_pct", "peer_average_score",
                  "summary: { positive_signals", "warnings", "quote_delay_label"):
        assert field in live, field
    # Live signal is research-only: neutral direction, watch-or-null state.
    assert 'direction: "neutral"' in live
    assert 'signal_state: "watch" | null' in live


def test_demo_generators_are_labelled_and_isolated():
    ts = read("stockscope_contracts.ts")
    assert "DEMO_LABEL" in ts and 'data_kind: "demo"' in ts
    assert "demo:true" in ts  # every mock envelope carries the marker
    assert "DemoCommandCenterSnapshot" in ts
    # Production screens must never import the contracts/mocks.
    for name in ("app.js", "research.js", "chart.js", "command-center.js",
                 "alerts.js", "money.js", "sw.js", "index.html"):
        text = read(name)
        assert "stockscope_contracts" not in text, name
        assert "mockCommandCenter" not in text and "MOCK_QUOTES" not in text, name


def test_demo_snapshot_runtime_markers_and_validation():
    out = node("--experimental-strip-types", "-e", """
import('./app/web/stockscope_contracts.ts').then(m=>{
  const now=new Date('2026-12-25T12:00:00Z');
  const s=m.mockCommandCenterSnapshot({fxRate:1.35,seed:42,now});
  if(s.demo!==true||s.signal.demo!==true||s.research.data_kind!=='demo')process.exit(2);
  const errs=m.validateSnapshot(s,now);
  if(errs.length){console.error(errs);process.exit(3)}
  console.log(m.DEMO_LABEL);
})""")
    assert "DEMO" in out


def test_news_never_invents_event_time_or_source():
    js = read("research.js")
    assert "event_at" not in js  # API supplies published_at only
    assert "Publication time unavailable" in js
    assert "Source unavailable" in js
    out = node("-e", """
import('./app/web/research.js').then(m=>{
  const e=s=>String(s??'');
  const html=m.renderNews([{title:'Synthetic headline',url:'https://example.com/x'}],e,()=>'—');
  if(!html.includes('Source unavailable')||!html.includes('Publication time unavailable'))process.exit(2);
  if(!m.renderNews([],e,()=>'—').includes('unverified'))process.exit(3);
  console.log('ok');
})""")
    assert "ok" in out


def test_unverified_earnings_hidden_and_filings_dated():
    js = read("research.js")
    assert "earnings_verified===true" in js
    assert "Unverified — date hidden" in js
    assert "Report period" in js and "Filed" in js  # 13F period + filing dates
    assert "never trigger entries" in js


def test_chart_annotations_and_text_equivalent_runtime():
    out = node("-e", """
import('./app/web/chart.js').then(m=>{
  const rows=Array.from({length:40},(_,i)=>({date:'2026-10-'+String(i%28+1).padStart(2,'0'),
    open:50,high:53,low:49,close:51+i*0.1,volume:1000,sma20:50,sma50:49,rsi:55,macd:1.5}));
  const plan={low:50,high:51,stop:49,target:60,currency:'CAD'};
  const svg=m.plot(rows,plan,{interactive:true,indicators:true,
    events:[{date:'2026-10-10',label:'Earnings'}],currency:'CAD'});
  for(const needle of ['Watch zone','Stop','Target','Earnings','role="slider"','arrow keys'])
    if(!svg.includes(needle))process.exit(2);
  const summary=m.chartSummary(rows,plan,{basis:52,currency:'CAD'});
  for(const needle of ['Watch zone 50.00 to 51.00','stop reference 49.00','Target 60.00','cost basis 52.00'])
    if(!summary.includes(needle))process.exit(3);
  const cmp=m.chartSummary(rows.map((r,i)=>({...r,series:[100,100+i]})),{},{compare:['US:X','CA:X.TO']});
  if(!cmp.includes('no FX adjustment'))process.exit(4);
  if(!m.plot([],{}).includes('unavailable'))process.exit(5);
  console.log('ok');
})""")
    assert "ok" in out
    chart = read("chart.js")
    assert "onkeydown" in chart and "ArrowLeft" in chart  # keyboard cursor
    assert 'aria-live="polite"' in chart  # spoken bar readout
    assert "sessionStorage" in chart  # range/candle prefs survive back-nav


def test_shell_disclosure_and_css_accessibility_floor():
    html = read("index.html")
    assert "Educational research only" in html
    assert "Not financial advice" in html
    assert "maximum-scale" not in html  # pinch zoom stays available
    assert 'lang="en"' in html and "viewport-fit=cover" in html
    css = read("styles.css")
    assert "min-height:44px" in css and "min-width:44px" in css
    assert "overflow-x:clip" in css  # no sideways scroll at 375px
    assert "prefers-reduced-motion" in css
    assert "body.keyboard" in css  # keyboard clearance hook from app.js
    assert "scroll-margin" in css
    assert ":focus-visible" in css


def test_command_center_validates_structured_shapes_and_shows_evidence():
    js = read("command-center.js")
    assert 'typeof f?.valuation!=="object"' in js
    assert 'typeof f?.margins!=="object"' in js
    assert "renderNews(r.news" in js  # source-backed catalysts with dates
    assert "d.disclaimer" in js
    assert "decorative:true" in js  # no nested img role inside chart button


def test_edited_javascript_parses():
    for name in ("app.js", "alerts.js", "money.js", "research.js", "chart.js", "command-center.js", "sw.js"):
        node("--check", f"app/web/{name}")


def test_today_written_pay_date_and_check_line_runtime():
    # Synthetic Today payloads only. Next pay must read "May 22", never
    # "05/22"; an unscheduled check must say so with an Alerts action, and a
    # scheduled one must show its written time in the header area.
    out = node("-e", """
import('./app/web/command-center.js').then(m=>{
  const esc=s=>String(s??'');
  const day=x=>new Date(String(x)+'T12:00:00')
    .toLocaleDateString('en-CA',{month:'short',day:'numeric'});
  const stamp=x=>new Date(x*1000).toLocaleString('en-CA',
    {timeZone:'America/Toronto',month:'short',day:'numeric',hour:'numeric',minute:'2-digit'});
  const ctx={esc,cash:(x,c='CAD')=>'C$'+x,stamp,day,row:()=>'',go:()=>{},stock:()=>{},
    market:'CA',api:async()=>({}),news:()=>'',pairs:()=>'',toast:()=>{}};
  const base={now:1778846400,visited:0,sessions:{CA:{session:'open'}},risk:[],watch:[],
    money:{configured:true,free_cad:100,reserved_cad:0,next_pay:'2026-05-22',
      due_pay:0,positions:[]}};
  const plans={items:[],journal:[]};
  const render=status=>{
    const root={innerHTML:'',querySelector:sel=>sel==='#lead'||sel==='#markets'?{}:null};
    m.renderToday(root,ctx,{...base,monitor:{status}},plans);
    return root.innerHTML;
  };
  const off=render({state:'Off',next_check:null,last_success:null,covered:0,requested:0});
  if(!off.includes('Next pay</small><b>May 22</b>'))process.exit(2);
  if(off.includes('05/22'))process.exit(3);
  if(!off.includes('No check scheduled')||!off.includes('Enable monitoring')
     ||!off.includes('data-go="alerts"'))process.exit(4);
  const on=render({state:'Scheduled',next_check:1778850000,last_success:null,covered:1,requested:1});
  if(!on.includes('Next check May')||on.includes('No check scheduled'))process.exit(5);
  console.log('ok');
})""")
    assert "ok" in out
    today = read("command-center.js")
    assert 'slice(5).replace("-","/")' not in today  # numeric pay date is gone
    assert "paydays" in today  # due_pay is a count, labelled as one


def test_rating_and_entry_timing_are_separately_labelled():
    detail = read("research.js")
    assert "Entry timing" in detail and "Research rating" in detail
    assert "Rating ${e(" not in detail  # no blurred "Rating Buy" line
    assert "Rating judges the company; entry timing decides" in detail
    center = read("command-center.js")
    assert "Entry timing" in center and "Research rating" in center
    assert "no validated entry" in center  # timing never overclaims an entry
    css = read("styles.css")
    assert ".verdicts" in css and ".chip.timing" in css
    assert "min-height:44px" in css  # check-line action keeps the touch floor


def test_plan_dates_are_written_not_numeric():
    money = read("money.js")
    assert "monthName(data.summary.month)" in money  # "May 2026", not 2026-05
    assert "stampTime(item.recorded*1000)" in money  # ledger, not 05/22/2026
    assert "stampTime(item.as_of)" in money  # portfolio mark
    # Server session marks ("2026-12-24 close") must render, not "Unknown".
    assert r"/^\d{4}-\d{2}-\d{2} close$/" in money
    app = read("app.js")
    assert "function day(x)" in app and "day(d.session_date)" in app
