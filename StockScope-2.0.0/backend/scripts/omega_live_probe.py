#!/usr/bin/env python3
"""Bounded, polite live probe of every OMEGA provider + the accurately-
unavailable sources. Read-only GETs, small counts, declared UA for SEC.
Usage: python scripts/omega_live_probe.py [--json out.json]"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.omega.providers import (UNAVAILABLE_SOURCES, OmegaProviderHub,
                                 RawResponse, urllib_transport)
from app.omega.engine import OmegaEngine


def probe_unavailable() -> dict:
    """Actually test the 'unavailable' claims with one bounded GET each."""
    checks = {
        "reddit": "https://www.reddit.com/r/stocks/search.json?q=NVDA&restrict_sr=1&limit=1",
        "x_twitter": "https://api.twitter.com/2/tweets/search/recent?query=NVDA",
        "sedar_plus": "https://www.sedarplus.ca/csa-party/records/document.html",
        "options_flow": "https://query1.finance.yahoo.com/v7/finance/options/NVDA",
    }
    out = {}
    for name, url in checks.items():
        try:
            resp: RawResponse = urllib_transport(
                url, {"User-Agent": "StockScope-Omega research probe"}, None, 10)
            out[name] = {"http_status": resp.status,
                         "body_prefix": resp.text[:120].replace("\n", " "),
                         "conclusion": UNAVAILABLE_SOURCES[name]["reason"]}
        except Exception as e:  # noqa: BLE001
            out[name] = {"error": str(e)[:200],
                         "conclusion": UNAVAILABLE_SOURCES[name]["reason"]}
        time.sleep(0.5)
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--json", default=None)
    ap.add_argument("--reports", default="NVDA,AAPL,MSFT,TSLA,SHOP.TO,TD.TO")
    args = ap.parse_args()
    hub = OmegaProviderHub()
    results: dict = {"providers": {}, "reports": {}}

    def record(name, env):
        data = env.data
        summary = None
        if isinstance(data, list):
            summary = {"rows": len(data), "last": str(data[-1])[:160] if data else None}
        elif isinstance(data, dict):
            summary = {k: str(v)[:120] for k, v in list(data.items())[:8]}
        results["providers"][name] = {"provider": env.provider, "state": env.state.value,
                                      "notes": env.notes, "error": env.error,
                                      "summary": summary}
        print(f"{name:22s} {env.provider:12s} {env.state.value:12s} {str(summary)[:130]}")

    record("yahoo_bars_NVDA", hub.get_bars("NVDA", "6mo"))
    record("yahoo_quote_AAPL", hub.get_quote("AAPL"))
    # Stooq directly (failover would mask it)
    from app.omega.core import Envelope, DataState
    try:
        bars, _ = hub._call("stooq", lambda: hub.stooq.bars("SHOP.TO", "6mo"))
        record("stooq_bars_SHOP.TO", Envelope("stooq", DataState.OK, bars))
    except Exception as e:  # noqa: BLE001
        print("stooq_bars_SHOP.TO FAILED", e)
        results["providers"]["stooq_bars_SHOP.TO"] = {"state": "unavailable", "error": str(e)}
    record("sec_submissions_NVDA", hub.get_sec_submissions("NVDA"))
    record("sec_companyfacts_AAPL", hub.get_companyfacts("AAPL"))
    record("stocktwits_NVDA", hub.get_sentiment("NVDA"))
    record("fx_usdcad", hub.get_fx_usdcad())
    for name, env in hub.get_macro().items():
        record(f"macro_{name}", env)
    record("sec_submissions_SHOP.TO(CA)", hub.get_sec_submissions("SHOP.TO"))

    print("\n-- unavailable-source probes --")
    results["unavailable_probes"] = probe_unavailable()
    for k, v in results["unavailable_probes"].items():
        print(k, v.get("http_status", v.get("error")))

    print("\n-- full reports (verdict spread) --")
    engine = OmegaEngine(hub)
    for ticker in [t.strip() for t in args.reports.split(",") if t.strip()]:
        rep = engine.report(ticker)
        results["reports"][ticker] = {
            "verdict": rep["verdict"], "price": rep["price"], "currency": rep["currency"],
            "as_of_bar": rep["as_of_bar"], "bars_state": rep["bars_state"],
            "adjusted_score": rep["adjusted_score"], "coverage_pct": rep["coverage_pct"],
            "confidence": rep["confidence"], "technical_only": rep["technical_only"],
            "overextended": rep["overextended"], "entry_zone": rep["entry_zone"],
            "invalidation": rep["invalidation"], "targets": rep["targets"],
            "risk_reward": rep["risk_reward_to_target1"],
            "providers": rep["providers"],
            "findings": rep["findings_summary"],
            "critical": rep["director"]["critical_challenges"],
        }
        print(f"{ticker:9s} {rep['verdict']:22s} score={rep['adjusted_score']} "
              f"cov={rep['coverage_pct']}% price={rep['price']} {rep['currency']} "
              f"bar={rep['as_of_bar']} state={rep['bars_state']}")
    results["health"] = hub.health_snapshot()
    if args.json:
        Path(args.json).write_text(json.dumps(results, indent=2, default=str))
        print(f"\nwrote {args.json}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
