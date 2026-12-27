"""Research engine + Smart Money Radar.

Every finding carries source, date, relevance, confidence, impact and an
evidence class: `confirmed` (primary filing / exchange data), `reported`
(reputable secondary), or `rumor` (social/unverified). Rumor can never be
upgraded by repetition. External text passes the prompt-injection guard
before it is stored or shown to any model.
"""
from __future__ import annotations

import re
from dataclasses import asdict, dataclass, field
from datetime import date, datetime, timezone
from typing import Any, Sequence

from .core import Bar, DataState, technical_snapshot
from .security import sanitize_external_text

UTC = timezone.utc
EVIDENCE_CLASSES = ("confirmed", "reported", "rumor")


@dataclass
class Finding:
    kind: str                 # insider_buy, filing_8k, volume_anomaly, ...
    title: str
    source: str
    date: str | None
    relevance: float          # 0..1 for this ticker/horizon
    confidence: float         # 0..1 that the fact is as stated
    impact: float             # -1..1 signed directional impact if true
    evidence_class: str       # confirmed | reported | rumor
    state: str = DataState.OK.value
    detail: dict[str, Any] = field(default_factory=dict)
    url: str | None = None

    def __post_init__(self):
        assert self.evidence_class in EVIDENCE_CLASSES
        self.relevance = max(0.0, min(1.0, self.relevance))
        self.confidence = max(0.0, min(1.0, self.confidence))
        self.impact = max(-1.0, min(1.0, self.impact))
        self.title = sanitize_external_text(self.title, max_len=240)

    @property
    def weighted_impact(self) -> float:
        # Rumor is discounted hard; confirmed filings count fully.
        class_w = {"confirmed": 1.0, "reported": 0.6, "rumor": 0.2}[self.evidence_class]
        return self.impact * self.relevance * self.confidence * class_w

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["weighted_impact"] = round(self.weighted_impact, 4)
        return d


def _age_days(d: str | None, today: date | None = None) -> int | None:
    if not d:
        return None
    try:
        return ((today or datetime.now(UTC).date()) - date.fromisoformat(d[:10])).days
    except ValueError:
        return None


def freshness_decay(age_days: int | None, half_life_days: float = 30.0) -> float:
    if age_days is None:
        return 0.5
    return 0.5 ** (max(age_days, 0) / half_life_days)


# ------------------------------------------------------------ smart money
def insider_findings(transactions: list[dict[str, Any]],
                     today: date | None = None) -> list[Finding]:
    """Form 4 open-market buys/sells -> findings; cluster detection across
    distinct insiders within 30 days (a materially stronger signal)."""
    findings: list[Finding] = []
    buys = [t for t in transactions if t.get("code") == "P"]
    sells = [t for t in transactions if t.get("code") == "S"]
    for t in buys + sells:
        age = _age_days(t.get("date"), today)
        value = t.get("value_usd") or 0
        size_w = min(1.0, value / 1_000_000) if value else 0.3
        findings.append(Finding(
            kind="insider_buy" if t["code"] == "P" else "insider_sell",
            title=f"Insider {t.get('owner') or 'unknown'} ({t.get('role') or 'insider'}) "
                  f"{'bought' if t['code'] == 'P' else 'sold'} "
                  f"{t.get('shares') or '?'} shares"
                  + (f" (~${value:,.0f})" if value else ""),
            source="SEC EDGAR Form 4", date=t.get("date"),
            relevance=round(0.5 + 0.5 * size_w, 3),
            confidence=0.95,
            impact=round((0.55 if t["code"] == "P" else -0.35) * (0.5 + 0.5 * size_w)
                         * freshness_decay(age, 45), 3),
            evidence_class="confirmed",
            detail={"transaction": t, "age_days": age,
                    "note": "Open-market transaction (code P/S). Grants/exercises excluded."}))
    # cluster: >=3 distinct buyers within any 30-day window
    dated_buys = sorted([t for t in buys if t.get("date")], key=lambda t: t["date"])
    for i, t in enumerate(dated_buys):
        start = date.fromisoformat(t["date"][:10])
        window = [x for x in dated_buys[i:]
                  if (date.fromisoformat(x["date"][:10]) - start).days <= 30]
        owners = {x.get("owner") for x in window}
        if len(owners) >= 3:
            findings.append(Finding(
                kind="insider_cluster_buy",
                title=f"Insider cluster buy: {len(owners)} distinct insiders bought "
                      f"within 30 days from {t['date']}",
                source="SEC EDGAR Form 4", date=t["date"], relevance=0.95,
                confidence=0.95,
                impact=round(0.8 * freshness_decay(_age_days(t["date"], today), 45), 3),
                evidence_class="confirmed",
                detail={"owners": sorted(o for o in owners if o),
                        "transactions": len(window)}))
            break
    return findings


_8K_ITEMS = {
    "1.01": ("material agreement", 0.2), "1.02": ("agreement terminated", -0.3),
    "1.03": ("bankruptcy", -1.0), "2.01": ("acquisition/disposition completed", 0.1),
    "2.02": ("results of operations (earnings)", 0.0), "2.03": ("new material debt", -0.15),
    "2.04": ("debt acceleration/default trigger", -0.7),
    "2.05": ("exit/restructuring costs", -0.25), "2.06": ("material impairment", -0.5),
    "3.01": ("delisting notice", -0.9), "3.02": ("unregistered equity sale (dilution)", -0.4),
    "4.01": ("auditor change", -0.3), "4.02": ("financials restatement / non-reliance", -0.8),
    "5.02": ("officer/director departure or appointment", -0.1),
    "7.01": ("Reg FD disclosure", 0.0), "8.01": ("other material event", 0.0),
}


def filing_findings(filings: list[dict[str, Any]],
                    today: date | None = None) -> list[Finding]:
    findings = []
    for f in filings:
        form, filed = f.get("form", ""), f.get("filed_date")
        age = _age_days(filed, today)
        if form == "8-K":
            items = [i.strip() for i in (f.get("items") or "").split(",") if i.strip()]
            labels = [_8K_ITEMS.get(i, (f"item {i}", 0.0)) for i in items]
            impact = sum(v for _, v in labels)
            findings.append(Finding(
                kind="filing_8k",
                title="8-K: " + ("; ".join(l for l, _ in labels) or "material event"),
                source="SEC EDGAR 8-K", date=filed, relevance=0.85, confidence=0.95,
                impact=round(max(-1.0, min(1.0, impact)) * freshness_decay(age, 60), 3),
                evidence_class="confirmed", url=f.get("url"),
                detail={"items": items, "age_days": age,
                        "note": "Item labels only; direction of earnings (2.02) needs the release text."}))
        elif form.startswith("SC 13D"):
            findings.append(Finding(
                kind="activist_13d", title=f"{form} filed (activist/beneficial ownership >5%)",
                source="SEC EDGAR 13D", date=filed, relevance=0.8, confidence=0.95,
                impact=round(0.35 * freshness_decay(age, 90), 3),
                evidence_class="confirmed", url=f.get("url"),
                detail={"age_days": age, "note": "13D implies intent to influence; read purpose section."}))
        elif form.startswith("SC 13G"):
            findings.append(Finding(
                kind="passive_13g", title=f"{form} filed (passive beneficial ownership >5%)",
                source="SEC EDGAR 13G", date=filed, relevance=0.55, confidence=0.95,
                impact=round(0.15 * freshness_decay(age, 90), 3),
                evidence_class="confirmed", url=f.get("url"), detail={"age_days": age}))
        elif form.startswith("13F"):
            findings.append(Finding(
                kind="institutional_13f",
                title=f"{form} (quarterly holdings snapshot, DELAYED up to 45 days)",
                source="SEC EDGAR 13F", date=filed, relevance=0.4, confidence=0.9,
                impact=0.0, evidence_class="confirmed",
                state=DataState.STALE.value, url=f.get("url"),
                detail={"report_date": f.get("report_date"), "age_days": age,
                        "delayed": True,
                        "note": "13F is not current positioning and excludes shorts/derivatives detail."}))
        elif form in ("10-K", "10-Q"):
            findings.append(Finding(
                kind="periodic_report", title=f"{form} filed (period {f.get('report_date')})",
                source="SEC EDGAR", date=filed, relevance=0.5, confidence=0.95,
                impact=0.0, evidence_class="confirmed", url=f.get("url"),
                detail={"age_days": age}))
    return findings


def volume_anomaly(bars: Sequence[Bar]) -> Finding | None:
    if len(bars) < 25:
        return None
    snap = technical_snapshot(bars)
    ratio, ret5 = snap.get("vol_ratio_20d"), snap.get("ret_5d_pct")
    if ratio is None or ratio < 1.8:
        return None
    direction = 1 if (ret5 or 0) > 0 else -1 if (ret5 or 0) < 0 else 0
    return Finding(
        kind="volume_anomaly",
        title=f"Volume {ratio:.1f}x the 20-day average with 5-day move {ret5:+.1f}%",
        source="Exchange bars (Yahoo/Stooq)", date=bars[-1].date,
        relevance=0.7, confidence=0.9,
        impact=round(direction * min(0.6, 0.2 * ratio), 3),
        evidence_class="confirmed",
        detail={"vol_ratio_20d": ratio, "ret_5d_pct": ret5,
                "note": "Unusual volume confirms attention, not direction by itself."})


def sentiment_finding(sentiment: dict[str, Any] | None) -> Finding | None:
    if not sentiment or sentiment.get("bullish_pct_of_tagged") is None:
        return None
    pct = sentiment["bullish_pct_of_tagged"]
    n = sentiment.get("bullish", 0) + sentiment.get("bearish", 0)
    impact = (pct - 50) / 50 * 0.4
    return Finding(
        kind="social_sentiment",
        title=f"StockTwits self-tagged sentiment {pct:.0f}% bullish ({n} tagged posts)",
        source="StockTwits public stream", date=None,
        relevance=0.35, confidence=0.4, impact=round(impact, 3),
        evidence_class="rumor",
        state=DataState.NEUTRAL.value if abs(pct - 50) <= 5 else DataState.OK.value,
        detail={"messages": sentiment.get("messages"),
                "note": "Rumor-grade. Crowded bullishness can be contrarian; never confirmation."})


# ------------------------------------------------------------ competitors
# Curated peer map (small, honest, extendable). Unknown ticker -> unavailable,
# never an invented peer list.
COMPETITORS: dict[str, list[str]] = {
    "NVDA": ["AMD", "AVGO", "INTC", "TSM", "MU"],
    "AAPL": ["MSFT", "GOOGL", "AMZN", "META"],
    "MSFT": ["AAPL", "GOOGL", "AMZN", "ORCL"],
    "TSLA": ["GM", "F", "RIVN", "LCID"],
    "AMZN": ["MSFT", "GOOGL", "WMT", "SHOP.TO"],
    "META": ["GOOGL", "SNAP", "PINS"],
    "GOOGL": ["META", "MSFT", "AMZN"],
    "AMD": ["NVDA", "INTC", "AVGO"],
    "SHOP.TO": ["AMZN", "WIX", "BIGC"],
    "SHOP": ["AMZN", "WIX", "BIGC"],
    "TD.TO": ["RY.TO", "BMO.TO", "BNS.TO", "CM.TO"],
    "RY.TO": ["TD.TO", "BMO.TO", "BNS.TO", "CM.TO"],
    "BMO.TO": ["RY.TO", "TD.TO", "BNS.TO"],
    "ENB.TO": ["TRP.TO", "PPL.TO"],
    "CNR.TO": ["CP.TO", "UNP", "CSX"],
    "SPY": ["QQQ", "IWM", "DIA"],
    "QQQ": ["SPY", "IWM"],
}
SECTOR_ETFS = {"Technology": "XLK", "Financials": "XLF", "Energy": "XLE",
               "Health Care": "XLV", "Consumer Discretionary": "XLY",
               "Communication": "XLC", "Industrials": "XLI", "Materials": "XLB"}


def competitors_for(ticker: str) -> dict[str, Any]:
    peers = COMPETITORS.get(ticker.upper())
    if peers is None:
        return {"ticker": ticker, "peers": [], "state": DataState.UNAVAILABLE.value,
                "note": "No curated peer map for this ticker; peers are not invented."}
    return {"ticker": ticker, "peers": peers, "state": DataState.OK.value,
            "note": "Curated peer map; relative strength computed from bars when fetched."}


def relative_strength(stock_bars: Sequence[Bar], bench_bars: Sequence[Bar],
                      n: int = 20) -> dict[str, Any]:
    def ret(bars: Sequence[Bar]) -> float | None:
        if len(bars) <= n or bars[-1 - n].close == 0:
            return None
        return (bars[-1].close / bars[-1 - n].close - 1) * 100
    s, b = ret(stock_bars), ret(bench_bars)
    if s is None or b is None:
        return {"state": DataState.UNAVAILABLE.value, "excess_pct": None}
    excess = s - b
    return {"state": (DataState.NEUTRAL.value if abs(excess) < 0.5 else DataState.OK.value),
            "stock_ret_pct": round(s, 2), "benchmark_ret_pct": round(b, 2),
            "excess_pct": round(excess, 2), "window_sessions": n}


def earnings_status(filings: list[dict[str, Any]], today: date | None = None) -> dict[str, Any]:
    """Earnings/guidance/analyst: filed facts only. Estimates are licensed
    data -> explicitly unavailable, never fabricated."""
    earnings_8k = [f for f in filings if f.get("form") == "8-K"
                   and "2.02" in (f.get("items") or "")]
    last = earnings_8k[0] if earnings_8k else None
    return {
        "last_earnings_8k": last,
        "days_since_last_earnings": _age_days(last.get("filed_date"), today) if last else None,
        "next_earnings_date": None,
        "next_earnings_state": DataState.UNAVAILABLE.value,
        "guidance": {"state": DataState.UNAVAILABLE.value,
                     "note": "Guidance lives in release text; not parsed as a number here."},
        "analyst_estimates": {"state": DataState.UNAVAILABLE.value,
                              "note": "Licensed data; no legitimate free feed (see providers)."},
    }


def macro_findings(macro: dict[str, Any]) -> list[Finding]:
    findings = []
    vix = (macro.get("fred_vix") or {}).get("data") if isinstance(macro.get("fred_vix"), dict) else None
    if vix and vix.get("latest"):
        v = vix["latest"]["value"]
        impact = -0.4 if v >= 30 else -0.15 if v >= 22 else 0.1 if v <= 15 else 0.0
        findings.append(Finding(
            kind="macro_vix", title=f"VIX {v:.1f} ({vix['latest']['date']})",
            source="FRED VIXCLS", date=vix["latest"]["date"], relevance=0.5,
            confidence=0.9, impact=impact, evidence_class="confirmed",
            state=DataState.NEUTRAL.value if impact == 0 else DataState.OK.value,
            detail={"vix": v}))
    dgs = (macro.get("fred_dgs10") or {}).get("data") if isinstance(macro.get("fred_dgs10"), dict) else None
    if dgs and dgs.get("latest"):
        findings.append(Finding(
            kind="macro_rates",
            title=f"US 10Y yield {dgs['latest']['value']:.2f}% ({dgs['latest']['date']})",
            source="FRED DGS10", date=dgs["latest"]["date"], relevance=0.45,
            confidence=0.9, impact=0.0, evidence_class="confirmed",
            state=DataState.NEUTRAL.value,
            detail={"yield_pct": dgs["latest"]["value"], "change": dgs.get("change"),
                    "note": "Level shown; rate direction matters more than level for growth names."}))
    return findings


def summarize_findings(findings: list[Finding]) -> dict[str, Any]:
    by_class: dict[str, int] = {}
    for f in findings:
        by_class[f.evidence_class] = by_class.get(f.evidence_class, 0) + 1
    total = sum(f.weighted_impact for f in findings)
    return {"count": len(findings), "by_evidence_class": by_class,
            "weighted_impact_sum": round(total, 4),
            "state": (DataState.UNAVAILABLE.value if not findings else
                      DataState.NEUTRAL.value if abs(total) < 0.05 else
                      DataState.NEGATIVE.value if total < 0 else DataState.POSITIVE.value),
            "top": [f.to_dict() for f in sorted(findings, key=lambda x: -abs(x.weighted_impact))[:8]]}
