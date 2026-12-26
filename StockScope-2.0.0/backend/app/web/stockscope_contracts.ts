// StockScope Command Center contracts v1.0.0
//
// Two clearly separated halves:
//  1. DEMO types + deterministic mock generators (top). Synthetic data for
//     demos/tests ONLY. Every generated envelope carries `demo: true` and
//     `data_kind: "demo"`, and any UI showing it MUST display DEMO_LABEL.
//     Production screens must never import the mock generators.
//  2. Live* types (bottom) mirroring the real /api/command-center response
//     built by app/command_center.py. Fields are null whenever a provider or
//     the account has not supplied data; nothing is invented server-side.
export const DEMO_LABEL = "DEMO — synthetic data, not market data" as const;
export const SCHEMA_VERSION = "1.0.0" as const;
export type AgentStatus = "idle" | "running" | "complete" | "error";
export type AgentId = "orchestrator" | "signal" | "research" | "portfolio" | "peer_lab" | "regime" | "watchlist";
export type WorkerId = Exclude<AgentId, "orchestrator">;
export type Currency = "USD" | "CAD";
export type Decimal = string;
export type ISOTime = string;
export interface Envelope<A extends AgentId> {
  schema_version: typeof SCHEMA_VERSION; agent: A; run_id: string; status: AgentStatus;
  confidence: number; generated_at: ISOTime; stale_after_s: number;
  error?: { code: string; message: string };
}
/** Envelope produced only by the mock generators below. */
export interface DemoEnvelope<A extends AgentId> extends Envelope<A> {
  demo: true; data_kind: "demo";
}
export type Direction = "long" | "short" | "neutral";
export type SignalState = "active" | "triggered" | "expired" | "invalidated";
export type Timeframe = "intraday" | "swing" | "position";
export interface DemoSignalOutput extends DemoEnvelope<"signal"> {
  ticker: string; currency: Currency; direction: Direction; score: number;
  entry: Decimal; stop: Decimal; target: Decimal; rr_ratio: number;
  timeframe: Timeframe; reasoning: string; signal_state: SignalState;
}
export type Valuation = "cheap" | "fair" | "rich";
export type MarginTrend = "expanding" | "stable" | "compressing";
export interface DemoResearchOutput extends DemoEnvelope<"research"> {
  ticker: string; summary: string;
  fundamentals: { revenue_growth_pct: number; margins: MarginTrend; valuation: Valuation };
  catalysts: string[]; risks: string[]; sentiment: number;
  sources: { title: string; url: string; published_at: ISOTime }[];
}
export interface Position {
  ticker: string; currency: Currency; qty: number; avg_cost: Decimal;
  current: Decimal; pnl_usd: Decimal; weight: number;
}
export type AlertSeverity = "info" | "warn" | "critical";
export interface AlertItem {
  code: "NEAR_TARGET" | "NEAR_STOP" | "HIGH_CORRELATION" | "CONCENTRATION";
  severity: AlertSeverity; ticker?: string; message: string;
}
export interface DemoPortfolioOutput extends DemoEnvelope<"portfolio"> {
  fx_rate: number; fx_as_of: ISOTime; total_usd: Decimal; total_cad: Decimal;
  cash: Record<Currency, Decimal>; cash_weight: number; day_change_pct: number;
  day_change_usd: Decimal; positions: Position[]; alerts: AlertItem[];
}
export interface PeerRow { ticker: string; pe: number; growth_pct: number; signal_score: number }
export interface DemoPeerLabOutput extends DemoEnvelope<"peer_lab"> {
  target: PeerRow; peers: PeerRow[];
  metrics: { relative_pe: number; relative_growth: number; signal_divergence_z: number; signal_divergence_label: string };
  insight: string;
}
export type RegimeLabel = "risk-on" | "risk-off" | "transition";
export type VolLevel = "low" | "normal" | "elevated" | "extreme";
export interface DemoRegimeOutput extends DemoEnvelope<"regime"> {
  current_regime: RegimeLabel; volatility: VolLevel; vix?: number; notes: string;
}
export interface WatchlistAlert {
  ticker: string; condition: string; triggered_at: ISOTime; severity: AlertSeverity; signal?: DemoSignalOutput;
}
export interface DemoWatchlistOutput extends DemoEnvelope<"watchlist"> { tickers: string[]; alerts: WatchlistAlert[] }
export interface AgentStatusEntry {
  agent: WorkerId; status: AgentStatus; last_activity_at: ISOTime; last_run_id: string; confidence: number;
}
export interface FleetLink { from: AgentId; to: AgentId; kind: "hub" | "data" }
export interface DemoOrchestratorOutput extends DemoEnvelope<"orchestrator"> {
  agents: AgentStatusEntry[]; links: FleetLink[]; data_latency_ms: number;
  market_feed: "live" | "delayed" | "down"; risk_engine: "ok" | "degraded" | "down";
  environment: "dev" | "staging" | "prod";
}
export type AnyDemoOutput = DemoSignalOutput | DemoResearchOutput | DemoPortfolioOutput | DemoPeerLabOutput | DemoRegimeOutput | DemoWatchlistOutput | DemoOrchestratorOutput;
export type WorkerDemoOutput = Exclude<AnyDemoOutput, DemoOrchestratorOutput>;
/** @deprecated Demo-only alias; use Demo* for mocks or Live* for real API data. */
export type SignalOutput = DemoSignalOutput;
/** @deprecated Demo-only alias; use Demo* for mocks or Live* for real API data. */
export type ResearchOutput = DemoResearchOutput;
/** @deprecated Demo-only alias; use Demo* for mocks or Live* for real API data. */
export type PortfolioOutput = DemoPortfolioOutput;
/** @deprecated Demo-only alias; use Demo* for mocks or Live* for real API data. */
export type PeerLabOutput = DemoPeerLabOutput;
/** @deprecated Demo-only alias; use Demo* for mocks or Live* for real API data. */
export type RegimeOutput = DemoRegimeOutput;
/** @deprecated Demo-only alias; use Demo* for mocks or Live* for real API data. */
export type WatchlistOutput = DemoWatchlistOutput;
/** @deprecated Demo-only alias; use Demo* for mocks or Live* for real API data. */
export type OrchestratorOutput = DemoOrchestratorOutput;
/** @deprecated Demo-only alias. */
export type AnyOutput = AnyDemoOutput;
/** @deprecated Demo-only alias. */
export type WorkerOutput = WorkerDemoOutput;
export type WorkerOutput = Exclude<AnyOutput, OrchestratorOutput>;

export function rng(seed: number) {
  let s = seed >>> 0;
  return () => { s = (s + 0x6d2b79f5) >>> 0; let t = s;
    t = Math.imul(t ^ (t >>> 15), t | 1); t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296; };
}
export interface MockCtx { now: Date; seed: number; fxRate: number }
export const FX_MAX_AGE_S = 300;
export const MOCK_QUOTES: Record<string, { price: number; currency: Currency }> = {
  AAPL:{price:192.4,currency:"USD"}, MSFT:{price:412.5,currency:"USD"},
  GOOGL:{price:151.2,currency:"USD"}, AMZN:{price:176.8,currency:"USD"},
  "RY.TO":{price:142,currency:"CAD"}
};
const iso=(d:Date):ISOTime=>d.toISOString().replace(/\.\d{3}Z$/,"Z");
const ago=(d:Date,s:number)=>new Date(d.getTime()-s*1000);
const dec=(n:number):Decimal=>n.toFixed(2);
const between=(r:()=>number,a:number,b:number)=>a+r()*(b-a);
const pick=<T,>(r:()=>number,a:readonly T[]):T=>a[Math.floor(r()*a.length)];
function envelope<A extends AgentId>(agent:A,ctx:MockCtx,r:()=>number,maxAge=600,stale=900):DemoEnvelope<A>{
  return {demo:true,data_kind:"demo",schema_version:SCHEMA_VERSION,agent,run_id:agent+"-"+Math.floor(r()*1e8).toString(36),
    status:"complete",confidence:+between(r,.62,.94).toFixed(2),
    generated_at:iso(ago(ctx.now,Math.floor(between(r,8,maxAge)))),stale_after_s:stale};
}
export function withStatus<T extends DemoEnvelope<AgentId>>(out:T,status:AgentStatus):T {
  if(status==="error") return {...out,status,error:{code:"MOCK_FAILURE",message:"Simulated agent failure"}};
  const copy:Partial<T>={...out}; delete copy.error; return {...(copy as T),status};
}
export interface SignalOpts { nearTarget?:boolean; price?:number; currency?:Currency }
export function mockSignal(ctx:MockCtx,ticker="AAPL",opts:SignalOpts={}):DemoSignalOutput {
  const r=rng(ctx.seed^0x51),q=MOCK_QUOTES[ticker],price=opts.price??q?.price;
  if(price===undefined) throw new Error("mockSignal: pass a price for "+ticker);
  const currency=opts.currency??q?.currency??"USD",direction:Direction=opts.nearTarget?"long":pick(r,["long","short"] as const);
  const sign=direction==="long"?1:-1,risk=price*between(r,.02,.04),reward=risk*between(r,1.8,3);
  const target=opts.nearTarget?price*1.006:price+sign*reward,entry=opts.nearTarget?target-reward:price,stop=entry-sign*risk;
  const e=+dec(entry),s=+dec(stop),t=+dec(target);
  return {...envelope("signal",ctx,r),ticker,currency,direction,score:Math.round(between(r,58,91)),
    entry:dec(e),stop:dec(s),target:dec(t),rr_ratio:+(Math.abs(t-e)/Math.abs(e-s)).toFixed(2),
    timeframe:pick(r,["intraday","swing","position"] as const),
    reasoning:"Relative strength with volume confirmation above key level",signal_state:"active"};
}
export function mockResearch(ctx:MockCtx,ticker="AAPL"):DemoResearchOutput {
  const r=rng(ctx.seed^0x72);
  return {...envelope("research",ctx,r,900,3600),ticker,
    summary:`${ticker} shows steady growth with stable margins; valuation is in line with history.`,
    fundamentals:{revenue_growth_pct:+between(r,4,16).toFixed(1),margins:pick(r,["expanding","stable","compressing"] as const),valuation:pick(r,["cheap","fair","rich"] as const)},
    catalysts:["Product cycle","Buyback program"],risks:["Regulatory pressure","Margin compression"],
    sentiment:+between(r,-.25,.85).toFixed(2),
    sources:[{title:"Mock source",url:"https://example.com/mock",published_at:iso(ago(ctx.now,3600))}]};
}
export interface PortfolioOpts { concentrated?:boolean; correlated?:boolean; concentrationThreshold?:number }
export function mockPortfolio(ctx:MockCtx,signals:DemoSignalOutput[]=[],opts:PortfolioOpts={}):DemoPortfolioOutput {
  const r=rng(ctx.seed^0x93),threshold=opts.concentrationThreshold??.22;
  const seeds=[{t:"AAPL",q:1200,c:178.2},{t:"MSFT",q:opts.concentrated?2800:600,c:380},
    {t:"GOOGL",q:900,c:135},{t:"AMZN",q:700,c:150},{t:"RY.TO",q:500,c:130}];
  const toUsd=(v:number,c:Currency)=>c==="USD"?v:v/ctx.fxRate;
  const raw=seeds.map(x=>({...x,p:MOCK_QUOTES[x.t].price,cur:MOCK_QUOTES[x.t].currency,
    v:toUsd(x.q*MOCK_QUOTES[x.t].price,MOCK_QUOTES[x.t].currency)}));
  const cashNative={USD:between(r,1e6,1.4e6),CAD:between(r,4e5,7e5)};
  const cashUsd=toUsd(cashNative.USD,"USD")+toUsd(cashNative.CAD,"CAD");
  const total=raw.reduce((a,x)=>a+x.v,0)+cashUsd;
  const positions:Position[]=raw.map(x=>({ticker:x.t,currency:x.cur,qty:x.q,avg_cost:dec(x.c),current:dec(x.p),
    pnl_usd:dec(toUsd((x.p-x.c)*x.q,x.cur)),weight:+(x.v/total).toFixed(4)}));
  const dayPct=+between(r,-1.6,1.7).toFixed(2),dayUsd=total-total/(1+dayPct/100),alerts:AlertItem[]=[];
  for(const sig of signals){const pos=positions.find(p=>p.ticker===sig.ticker);
    if(!pos||sig.direction==="neutral"||pos.currency!==sig.currency) continue;
    const cur=+pos.current;
    if(Math.abs(+sig.target-cur)/cur<=.012) alerts.push({code:"NEAR_TARGET",severity:"info",ticker:sig.ticker,message:`${sig.ticker} within 1.2% of target`});
    if(Math.abs(cur-+sig.stop)/cur<=.012) alerts.push({code:"NEAR_STOP",severity:"warn",ticker:sig.ticker,message:`${sig.ticker} within 1.2% of stop`});
  }
  for(const p of positions) if(p.weight>threshold) alerts.push({code:"CONCENTRATION",severity:"warn",ticker:p.ticker,message:`${p.ticker} weight ${(p.weight*100).toFixed(1)}%`});
  if(opts.correlated) alerts.push({code:"HIGH_CORRELATION",severity:"warn",message:"MSFT / GOOGL / AMZN 30-day correlation above 0.85"});
  return {...envelope("portfolio",ctx,r,45,120),fx_rate:ctx.fxRate,fx_as_of:iso(ago(ctx.now,90)),
    total_usd:dec(total),total_cad:dec(total*ctx.fxRate),cash:{USD:dec(cashNative.USD),CAD:dec(cashNative.CAD)},
    cash_weight:+(cashUsd/total).toFixed(4),day_change_pct:dayPct,day_change_usd:dec(dayUsd),positions,alerts};
}
export function mockPeerLab(ctx:MockCtx):DemoPeerLabOutput {
  const r=rng(ctx.seed^0xa4),row=(ticker:string):PeerRow=>({ticker,pe:+between(r,21,38).toFixed(1),growth_pct:+between(r,5,19).toFixed(1),signal_score:Math.round(between(r,48,92))});
  const target=row("AAPL"),peers=["MSFT","GOOGL","AMZN"].map(row),avg=(f:(p:PeerRow)=>number)=>peers.reduce((a,p)=>a+f(p),0)/peers.length;
  const mu=avg(p=>p.signal_score),sd=Math.sqrt(avg(p=>(p.signal_score-mu)**2))||1,z=(target.signal_score-mu)/sd,relPe=target.pe/avg(p=>p.pe);
  return {...envelope("peer_lab",ctx,r,900,3600),target,peers,metrics:{relative_pe:+relPe.toFixed(2),
    relative_growth:+(target.growth_pct/avg(p=>p.growth_pct)).toFixed(2),signal_divergence_z:+z.toFixed(2),
    signal_divergence_label:z>.55?"target stronger momentum":z<-.55?"target weaker momentum":"in line"},
    insight:`Target trades at ${relPe>=1?"a premium":"a discount"} to peers on P/E.`};
}
export function mockRegime(ctx:MockCtx):DemoRegimeOutput {
  const r=rng(ctx.seed^0xb5),vix=+between(r,11.5,31).toFixed(1);
  const volatility:VolLevel=vix<14?"low":vix<20?"normal":vix<27?"elevated":"extreme";
  const current_regime:RegimeLabel=volatility==="low"||volatility==="normal"?"risk-on":volatility==="extreme"?"risk-off":"transition";
  return {...envelope("regime",ctx,r,600,1800),current_regime,volatility,vix,notes:`VIX ${vix} (${volatility}); regime classified as ${current_regime}.`};
}
export function mockWatchlist(ctx:MockCtx):DemoWatchlistOutput {
  const r=rng(ctx.seed^0xc6);
  return {...envelope("watchlist",ctx,r,50,120),tickers:["NVDA","TSLA","JPM","RY.TO"],
    alerts:[{ticker:"NVDA",condition:"Price crossed 20-day high",triggered_at:iso(ago(ctx.now,280)),severity:"info"},
      {ticker:"TSLA",condition:"Unusual volume spike",triggered_at:iso(ago(ctx.now,620)),severity:"warn"}]};
}
export function mockOrchestrator(ctx:MockCtx,agents:AgentStatusEntry[]):DemoOrchestratorOutput {
  const r=rng(ctx.seed^0xd7),hub:FleetLink[]=agents.map(a=>({from:"orchestrator",to:a.agent,kind:"hub"}));
  const data:FleetLink[]=[{from:"signal",to:"portfolio",kind:"data"},{from:"research",to:"signal",kind:"data"},
    {from:"regime",to:"signal",kind:"data"},{from:"peer_lab",to:"research",kind:"data"},{from:"watchlist",to:"signal",kind:"data"}];
  return {...envelope("orchestrator",ctx,r,30,60),agents,links:[...hub,...data],
    data_latency_ms:Math.round(between(r,18,65)),market_feed:"delayed",
    risk_engine:agents.some(a=>a.status==="error")?"degraded":"ok",environment:"dev"};
}
/** Synthetic snapshot from mockCommandCenterSnapshot. Label with DEMO_LABEL. */
export interface DemoCommandCenterSnapshot { demo: true; data_kind: "demo"; orchestrator:DemoOrchestratorOutput; signal:DemoSignalOutput; research:DemoResearchOutput; portfolio:DemoPortfolioOutput; peer_lab:DemoPeerLabOutput; regime:DemoRegimeOutput; watchlist:DemoWatchlistOutput }
/** @deprecated Demo-only alias; the live snapshot is LiveCommandCenterSnapshot. */
export type CommandCenterSnapshot = DemoCommandCenterSnapshot;
export interface SnapshotOptions { fxRate:number; seed?:number; now?:Date; signalTicker?:string; statusOverrides?:Partial<Record<WorkerId,AgentStatus>>; nearTarget?:boolean; concentrated?:boolean; correlated?:boolean }
export function mockCommandCenterSnapshot(opts:SnapshotOptions):DemoCommandCenterSnapshot {
  if(!(opts.fxRate>0)) throw new Error("fxRate must be a positive CAD-per-USD rate");
  const ctx:MockCtx={now:opts.now??new Date(),seed:opts.seed??42,fxRate:opts.fxRate},ov=opts.statusOverrides??{};
  const apply=<T extends DemoEnvelope<WorkerId>>(o:T):T=>ov[o.agent]?withStatus(o,ov[o.agent] as AgentStatus):o;
  const ticker=opts.signalTicker??"AAPL",signal=apply(mockSignal(ctx,ticker,{nearTarget:opts.nearTarget}));
  const research=apply(mockResearch(ctx,ticker)),portfolio=apply(mockPortfolio(ctx,[signal],{concentrated:opts.concentrated,correlated:opts.correlated}));
  const peer_lab=apply(mockPeerLab(ctx)),regime=apply(mockRegime(ctx)),watchlist=apply(mockWatchlist(ctx));
  const workers:WorkerDemoOutput[]=[signal,research,portfolio,peer_lab,regime,watchlist];
  const agents:AgentStatusEntry[]=workers.map(o=>({agent:o.agent,status:o.status,last_activity_at:o.generated_at,last_run_id:o.run_id,confidence:o.confidence}));
  return {demo:true,data_kind:"demo",orchestrator:mockOrchestrator(ctx,agents),signal,research,portfolio,peer_lab,regime,watchlist};
}
export function validateSnapshot(snap:DemoCommandCenterSnapshot,now:Date):string[] {
  const errs:string[]=[];
  if(snap.demo!==true||snap.data_kind!=="demo") errs.push("snapshot: missing DEMO markers");
  for(const o of [snap.orchestrator,snap.signal,snap.research,snap.portfolio,snap.peer_lab,snap.regime,snap.watchlist] as AnyDemoOutput[]){
    if(o.demo!==true||o.data_kind!=="demo") errs.push(`${o.agent}: missing DEMO markers`);
    const generated=new Date(o.generated_at).getTime();
    if(!Number.isFinite(generated)) errs.push(`${o.agent}: generated_at invalid`);
    else if(generated>now.getTime()) errs.push(`${o.agent}: generated_at is in the future`);
    if(o.confidence<0||o.confidence>1) errs.push(`${o.agent}: confidence out of range`);
    if(o.status==="error"&&!o.error) errs.push(`${o.agent}: status error without error object`);
    if(o.status!=="error"&&o.error) errs.push(`${o.agent}: error object on non-error status`);
    if(o.schema_version!==SCHEMA_VERSION) errs.push(`${o.agent}: schema_version mismatch`);
  }
  const p=snap.portfolio;
  if(!(p.fx_rate>0)) errs.push("portfolio: fx_rate must be positive");
  if(Math.abs(+p.total_usd*p.fx_rate-+p.total_cad)>.02) errs.push("portfolio: total_cad != total_usd * fx_rate");
  const weights=p.positions.reduce((a,x)=>a+x.weight,0)+p.cash_weight;
  if(Math.abs(weights-1)>.001) errs.push(`portfolio: weights sum to ${weights.toFixed(4)}`);
  const fxAt=new Date(p.fx_as_of).getTime();
  if(!Number.isFinite(fxAt)) errs.push("portfolio: fx_as_of invalid");
  else if(fxAt>now.getTime()) errs.push("portfolio: fx_as_of is in the future");
  else if((now.getTime()-fxAt)/1000>FX_MAX_AGE_S) errs.push(`portfolio: fx_as_of older than ${FX_MAX_AGE_S}s`);
  const toUsd=(v:number,c:Currency)=>c==="USD"?v:v/p.fx_rate; let posValue=0;
  for(const pos of p.positions){
    const expected=toUsd((+pos.current-+pos.avg_cost)*pos.qty,pos.currency);
    if(Math.abs(expected-+pos.pnl_usd)>.02) errs.push(`portfolio: ${pos.ticker} pnl_usd inconsistent with fx conversion`);
    posValue+=toUsd(+pos.current*pos.qty,pos.currency);
  }
  const cashUsd=toUsd(+p.cash.USD,"USD")+toUsd(+p.cash.CAD,"CAD");
  if(Math.abs(posValue+cashUsd-+p.total_usd)>.05) errs.push("portfolio: positions + cash do not sum to total_usd");
  const s=snap.signal;
  if(s.score<0||s.score>100) errs.push("signal: score out of range");
  const held=p.positions.find(x=>x.ticker===s.ticker);
  if(held&&held.currency!==s.currency) errs.push("signal: currency does not match held position");
  const e=+s.entry,st=+s.stop,t=+s.target;
  if(s.direction==="long"&&!(st<e&&e<t)) errs.push("signal: long levels out of order");
  if(s.direction==="short"&&!(t<e&&e<st)) errs.push("signal: short levels out of order");
  if(Math.abs(Math.abs(t-e)/Math.abs(e-st)-s.rr_ratio)>.01) errs.push("signal: rr_ratio inconsistent with levels");
  const ids=new Set(snap.orchestrator.agents.map(a=>a.agent));
  for(const id of ["signal","research","portfolio","peer_lab","regime","watchlist"] as const) if(!ids.has(id)) errs.push(`orchestrator: missing agent entry for ${id}`);
  if(snap.regime.current_regime==="risk-on"&&snap.regime.volatility==="extreme") errs.push("regime: risk-on with extreme volatility");
  return errs;
}


// ---------------------------------------------------------------------------
// Live API response contracts: GET /api/command-center (app/command_center.py).
// Unlike the DEMO generators above, these carry no demo markers and every
// provider/account field is nullable when the underlying data is missing.
// ---------------------------------------------------------------------------
export interface LiveMargins { gross_pct: number | null; operating_pct: number | null; net_pct: number | null }
export interface LiveValuation {
  pe: number | null; forward_pe: number | null; peg: number | null;
  pb: number | null; ev_ebitda: number | null; market_cap: number | null;
}
export interface LiveFundamentals {
  revenue_growth_pct: number | null; earnings_growth_pct: number | null;
  margins: LiveMargins; valuation: LiveValuation;
  roe_pct: number | null; beta: number | null; dividend_yield_pct: number | null;
  sector: string | null;
}
export interface LiveNewsItem {
  title: string; summary?: string; url: string; source: string;
  /** Provider publication time; format varies by feed and may be empty. */
  published_at: string;
  [key: string]: unknown;
}
export interface LiveSentiment {
  score: number | null; label: string; method: string;
  flags?: string[]; summary?: string;
  bull_points?: string[]; bear_points?: string[];
  [key: string]: unknown;
}
export interface LiveSignalOutput extends Envelope<"signal"> {
  ticker: string; provider_symbol: string; market: "US" | "CA"; currency: Currency;
  listing_id: string; eligibility: Record<string, unknown>;
  /** The live signal is research-only; direction is always "neutral". */
  direction: "neutral"; verdict: string; score: number | null; confidence_pct: number | null;
  entry_range: number[] | null; entry: number | null; stop: number | null; target: number | null;
  targets: (number | null)[]; rr_ratio: number | null;
  risk_level: string | null; data_coverage: number | null;
  dimensions: Record<string, number | null>; weights_used: Record<string, number>;
  quote_as_of: ISOTime | null; day_change_pct: number | null;
  timeframe: "swing" | "position";
  /** "watch" when validated, otherwise null. Never an actionable entry state. */
  signal_state: "watch" | null;
  reasoning: string | null; signal_valid: boolean; quote: Record<string, unknown>;
  indicators: Record<string, number>; trade_plan_note: string | null;
}
export interface LiveResearchOutput extends Envelope<"research"> {
  ticker: string; name: string | null; summary: string | null;
  fundamentals: LiveFundamentals;
  fundamentals_raw: Record<string, unknown>; fundamentals_available: boolean;
  /** Headline titles only — use `news`/`sources` for source and date. */
  catalysts: string[]; risks: string[]; bull_case: string[]; bear_case: string[];
  sentiment: LiveSentiment | Record<string, never>;
  news: LiveNewsItem[];
  sources: { title: string; url: string; published_at: ISOTime | null }[];
  data_sources: string[]; source_quality: string; ai_provider_configured: boolean; ai_note: string;
}
export interface LivePortfolioPosition {
  symbol: string; ticker: string; market: "US" | "CA"; currency: Currency;
  quantity: number; qty: number; avg_cost: Decimal; last_price: number | null;
  current: Decimal | null; unrealized_pl: number | null; pnl_usd: Decimal | null; weight: number | null;
  verdict: string | null; score: number | null;
  review_status: "positive" | "neutral" | "weak" | "unavailable";
  review_age_seconds: number | null; review_as_of: number | null; review_only: true;
  refresh_failed?: boolean;
  [key: string]: unknown;
}
export interface LivePortfolioHealth {
  positive_signals: number; neutral_signals: number; weak_signals: number; unavailable: number;
  priced_count: number; position_count: number;
  largest_position: { ticker: string; weight: number } | null;
  weighted_score: number | null; note: string;
}
export interface LivePortfolioOutput extends Envelope<"portfolio"> {
  fx_rate: number | null; fx_as_of: ISOTime | null; total_usd: Decimal | null; total_cad: Decimal | null;
  /** Settled cash as decimal strings; null per currency when cash is unconfigured. */
  cash: Record<Currency, Decimal | null>;
  free_cad: Decimal | null; reserved_cad: Decimal | null; incomplete: boolean;
  cash_weight: number | null; day_change_pct: number | null;
  day_change_usd: Decimal | null; positions: LivePortfolioPosition[]; health: LivePortfolioHealth;
  alerts: AlertItem[];
  totals_by_currency: Record<string, unknown>; notes: string[]; cash_tracking: boolean; portfolio_scope: string;
}
export interface LivePeerLabOutput extends Envelope<"peer_lab"> {
  target: { ticker: string; pe: number | null; growth_pct: number | null; signal_score: number | null };
  peers: { ticker: string; sector: string | null; market_cap: number | null; pe: number | null;
    growth_pct: number | null; signal_score: number | null; verdict: string | null; source: string }[];
  metrics: { relative_pe: number | null; relative_growth: number | null;
    peer_average_growth_pct: number | null; peer_average_score: number | null;
    signal_divergence_z: number | null; signal_divergence_label: string };
  insight: string;
}
export interface LiveRegimeOutput extends Envelope<"regime"> {
  current_regime: RegimeLabel | null; source_regime: string;
  volatility: VolLevel | "unknown" | null; vix: number | null;
  breadth: Record<string, unknown> | null; indices: Record<string, unknown>; macro: Record<string, unknown>;
  macro_risk_flags: string[]; notes: string; unavailable: string[];
}
export interface LiveWatchlistOutput extends Envelope<"watchlist"> {
  tickers: string[]; items: Record<string, unknown>[]; alerts: Record<string, unknown>[]; count: number;
  summary: { positive_signals: number; neutral_signals: number; weak_signals: number; alert_count: number };
}
export interface LiveAgentStatusEntry extends AgentStatusEntry {
  error?: { code: string; message: string } | null;
}
export interface LiveOrchestratorOutput extends Envelope<"orchestrator"> {
  health: { complete_agents: number; total_agents: number; status: "healthy" | "degraded" };
  warnings: string[];
  agents: LiveAgentStatusEntry[]; links: FleetLink[]; data_latency_ms: number;
  market_feed: "live" | "delayed" | "down"; risk_engine: "ok" | "degraded" | "down";
  environment: "dev" | "staging" | "prod"; data_stale: boolean; quote_delay_label: string;
}
export interface LiveCommandCenterSnapshot {
  schema_version: typeof SCHEMA_VERSION; generated_at: ISOTime; market: "US" | "CA";
  ticker: string; currency: Currency; orchestrator: LiveOrchestratorOutput;
  signal: LiveSignalOutput; research: LiveResearchOutput; portfolio: LivePortfolioOutput;
  peer_lab: LivePeerLabOutput; regime: LiveRegimeOutput; watchlist: LiveWatchlistOutput;
  fx: { cad_per_usd: number; quote: Record<string, unknown> } | null;
  ai_available: boolean; ai_context: Record<string, unknown>; disclaimer: string;
}
