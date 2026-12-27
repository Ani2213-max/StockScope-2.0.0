"""OMEGA engine: providers -> research -> agents -> recommendation report.
Also portfolio review (holdings-aware verdicts + concentration/FX)."""
from __future__ import annotations

from typing import Any

from .agents import run_agents
from .core import (DataState, currency_of, market_of, technical_snapshot,
                   validate_ticker)
from .providers import UNAVAILABLE_SOURCES, OmegaProviderHub
from .recommendation import build_report
from .research import (competitors_for, earnings_status, filing_findings,
                       insider_findings, macro_findings, relative_strength,
                       sentiment_finding, summarize_findings, volume_anomaly)

BENCHMARK = {"US": "SPY", "CA": "XIC.TO"}


class OmegaEngine:
    def __init__(self, hub: OmegaProviderHub | None = None):
        self.hub = hub or OmegaProviderHub()
        self._bench_cache: dict[str, Any] = {}

    def _benchmark_bars(self, market: str):
        if market not in self._bench_cache:
            env = self.hub.get_bars(BENCHMARK[market], "6mo")
            self._bench_cache[market] = env.data if env.state != DataState.UNAVAILABLE else None
        return self._bench_cache[market]

    def report(self, ticker: str, position: dict[str, Any] | None = None,
               include_macro: bool = True) -> dict[str, Any]:
        t = validate_ticker(ticker)
        market = market_of(t)
        bars_env = self.hub.get_bars(t, "2y")
        bars = bars_env.data or []
        snap = technical_snapshot(bars) if bars else {"state": "unavailable", "bars": 0}

        findings = []
        filings: list[dict[str, Any]] = []
        fundamentals: dict[str, Any] = {}
        sec_env = self.hub.get_sec_submissions(t)
        if sec_env.data:
            filings = sec_env.data.get("filings", [])
            findings += filing_findings(filings)
            # Bounded Form 4 fetch: most recent 5 insider filings.
            form4 = [f for f in filings if f.get("form") == "4" and f.get("url")][:5]
            txns: list[dict[str, Any]] = []
            for f in form4:
                try:
                    txns += self.hub._call("sec", lambda f=f: self.hub.sec.form4_transactions(f["url"]))
                except Exception:
                    continue  # one bad filing must not sink the report
            findings += insider_findings(txns)
            facts_env = self.hub.get_companyfacts(t)
            if facts_env.data:
                fundamentals = facts_env.data
        va = volume_anomaly(bars)
        if va:
            findings.append(va)
        sentiment_env = self.hub.get_sentiment(t)
        sentiment = sentiment_env.data if sentiment_env.state != DataState.UNAVAILABLE else None
        sf = sentiment_finding(sentiment)
        if sf:
            findings.append(sf)
        macro_envs: dict[str, Any] = {}
        if include_macro:
            macro_envs = {k: v.to_dict() for k, v in self.hub.get_macro().items()}
            findings += macro_findings(macro_envs)

        bench_bars = self._benchmark_bars(market)
        bench_rel = (relative_strength(bars, bench_bars) if bars and bench_bars
                     else {"state": "unavailable", "excess_pct": None})
        findings_dicts = [f.to_dict() for f in findings]
        ctx = {
            "ticker": t, "market": market, "currency": currency_of(t),
            "snapshot": snap, "bars_state": bars_env.state.value,
            "sec_state": sec_env.state.value,
            "fundamentals": fundamentals, "findings": findings_dicts,
            "findings_summary": summarize_findings(findings),
            "sentiment": sentiment, "earnings": earnings_status(filings),
            "competitors": competitors_for(t),
            "benchmark_relative": bench_rel, "sector_relative": bench_rel,
            "position": position,
            "unavailable_sources": {k: {"state": v["state"], "reason": v["reason"]}
                                    for k, v in UNAVAILABLE_SOURCES.items()},
        }
        report = build_report(t, ctx, run_agents(ctx))
        report["providers"] = {
            "bars": {"provider": bars_env.provider, "state": bars_env.state.value,
                     "notes": bars_env.notes, "error": bars_env.error},
            "sec": {"state": sec_env.state.value, "error": sec_env.error},
            "sentiment": {"state": sentiment_env.state.value},
            "macro": {k: v.get("state") for k, v in macro_envs.items()},
        }
        report["findings"] = findings_dicts
        return report

    def portfolio_review(self, positions: list[dict[str, Any]],
                         fx_usdcad: float | None = None) -> dict[str, Any]:
        """Holdings-aware review: per-position verdict (TRIM/SELL aware),
        CAD-normalized weights, concentration flags. Paper/research only."""
        if fx_usdcad is None:
            fx_env = self.hub.get_fx_usdcad()
            fx_usdcad = ((fx_env.data or {}).get("rates") or {}).get("CAD")
        rows, total_cad = [], 0.0
        for pos in positions:
            t = validate_ticker(pos["ticker"])
            shares = float(pos.get("shares") or 0)
            if shares < 0:
                raise ValueError("shares cannot be negative (no shorting/leverage push)")
            rep = self.report(t, position=pos, include_macro=False)
            price, ccy = rep.get("price"), rep.get("currency")
            value_cad = None
            if price is not None:
                value_cad = shares * price * (fx_usdcad if ccy == "USD" and fx_usdcad else 1.0)
                total_cad += value_cad
            avg_cost = pos.get("avg_cost")
            rows.append({"ticker": t, "shares": shares, "price": price, "currency": ccy,
                         "value_cad": round(value_cad, 2) if value_cad is not None else None,
                         "unrealized_pct": (round((price / avg_cost - 1) * 100, 2)
                                            if price and avg_cost else None),
                         "verdict": rep["verdict"], "adjusted_score": rep["adjusted_score"],
                         "invalidation": rep["invalidation"]})
        flags = []
        for row in rows:
            weight = (row["value_cad"] / total_cad * 100) if row["value_cad"] and total_cad else None
            row["weight_pct"] = round(weight, 2) if weight is not None else None
            if weight is not None and weight > 30:
                flags.append(f"{row['ticker']} is {weight:.0f}% of portfolio: concentration risk.")
        if fx_usdcad is None and any(r["currency"] == "USD" for r in rows):
            flags.append("USD/CAD unavailable; USD values shown unconverted and flagged.")
        return {"positions": rows, "total_value_cad": round(total_cad, 2),
                "fx_usdcad": fx_usdcad, "flags": flags,
                "state": DataState.OK.value if rows else DataState.NEUTRAL.value,
                "note": "Research/paper only; weights in CAD for planning."}
