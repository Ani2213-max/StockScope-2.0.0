"""Fast local read models. Slow provider calls live on separate routes.

Also home to the deterministic short chat answers, the model-safe context
whitelist and model-claim validation.  Personal finance text (pay, bills,
balances, reserves, position size) never belongs in a model request; the
deterministic answers are local and may reference the saved paper plan.
"""
import json
import re
import time
from datetime import datetime
from concurrent.futures import ThreadPoolExecutor

import httpx
from fastapi import APIRouter, Depends, HTTPException, Query
from . import decision as decision_engine
from . import eligibility, money, monitor, service as svc
from .db import db_session, cache_get, cache_set
from .smart_money import get_smart_money
from .universes import UNIVERSES

VENUES = {".NE":"Cboe Canada",".TO":"TSX",".CN":"CSE",".V":"TSXV"}
US = {"NMS":"Nasdaq","NGM":"Nasdaq","NCM":"Nasdaq","NYQ":"NYSE","PCX":"NYSE Arca","ASE":"NYSE American","BTS":"Cboe US"}
NAMES = {"AAPL":"Apple","NVDA":"NVIDIA","MSFT":"Microsoft","SHOP.TO":"Shopify","SHOP":"Shopify",
         "RY.TO":"Royal Bank of Canada","RY":"Royal Bank of Canada","TD":"Toronto-Dominion Bank",
         "TD.TO":"Toronto-Dominion Bank","GOOGL":"Alphabet","AMZN":"Amazon","TSLA":"Tesla"}


def search(query):
    key = "listing:"+query.casefold()
    cached = cache_get(key)
    if cached:
        return cached
    found = {}

    def add(ticker, name, venue=None):
        market = "CA" if any(ticker.endswith(s) for s in VENUES) else "US"
        try:
            symbol = svc.normalize_symbol(ticker, market)
        except ValueError:
            return
        found[symbol] = dict(symbol=symbol, name=name, market=market, listing_id=market+":"+symbol,
                             venue=next((v for s,v in VENUES.items() if symbol.endswith(s)),venue or "US · verify venue"),
                             currency="CAD" if market=="CA" else "USD")

    names = NAMES.copy()
    for u in UNIVERSES.values():
        for ticker in u["symbols"]:
            names.setdefault(svc.normalize_symbol(ticker,u["market"]), "")
    for symbol,name in names.items():
        if symbol.startswith(query.upper()) or query.casefold() in name.casefold():
            add(symbol,name)
    partial = False
    try:
        response = httpx.get("https://query1.finance.yahoo.com/v1/finance/search",
                             params={"q":query,"quotesCount":20,"newsCount":0},timeout=3)
        response.raise_for_status()
        for item in response.json()["quotes"]:
            sym,venue = item["symbol"], item.get("exchange")
            if item.get("quoteType") in ("ETF","EQUITY") and (venue in US or sym.endswith(tuple(VENUES))):
                add(sym,item.get("longname") or item.get("shortname"),US.get(venue))
    except (httpx.HTTPError, ValueError, TypeError, AttributeError, KeyError):
        partial = True
    result = {"items":sorted(found.values(),key=lambda x:x["symbol"].split(".")[0]!=query.upper())[:24],
              "partial":partial}
    cache_set(key,result,120 if partial else 3600)
    return result


def _scan_coverage(scans):
    """Real coverage/progress from scan-run counters, never invented.

    coverage_pct = succeeded/requested; progress_pct counts finished
    attempts (succeeded+failed)/requested.  Unknown counters stay None.
    """
    scans = [s for s in (scans or []) if isinstance(s, dict)]
    requested = sum(s["requested"] for s in scans
                    if eligibility.finite(s.get("requested")) and s["requested"] > 0)
    succeeded = sum(s["succeeded"] for s in scans if eligibility.finite(s.get("succeeded")))
    failed = sum(s["failed"] for s in scans if eligibility.finite(s.get("failed")))
    return {
        "requested": requested or None,
        "succeeded": succeeded if scans else None,
        "failed": failed if scans else None,
        "coverage_pct": round(100 * succeeded / requested, 1) if requested else None,
        "progress_pct": round(min(100.0, 100 * (succeeded + failed) / requested), 1)
                        if requested else None,
        "statuses": {s.get("universe"): s.get("status") for s in scans},
        "complete": bool(scans) and all(s.get("status") == "complete" for s in scans),
        "note": "Coverage is scan completion, not odds of profit.",
    }


def _decorate(rows, label, coverage, retained, provisional):
    """Attach edition evidence without reordering or redating any row.

    Server order is the ranking; ``rank`` records it so a client-side
    pinned-first display cannot silently rewrite it, and
    ``original_snapshot_at`` preserves each pick's original date.
    """
    for index, row in enumerate(rows):
        if not isinstance(row, dict):
            continue
        row.setdefault("rank", index + 1)
        row["session_date"] = label
        row["original_snapshot_at"] = row.get("original_snapshot_at", row.get("snapshot_at"))
        row["coverage"] = coverage
        row["coverage_pct"] = coverage["coverage_pct"]
        row["progress_pct"] = coverage["progress_pct"]
        row["edition_retained"] = retained
        row["edition_provisional"] = provisional
        row.setdefault("actionable", False)
        row.setdefault("strategy_label", eligibility.STRATEGY_LABEL)
    return rows


def edition(market, rows, scans, complete, now):
    """Daily Picks edition for the last *completed* exchange session.

    Rules, in order:
    - The label is the last completed session at scan finish (Friday on a
      weekend, the prior session during today's trading, today only after
      today's close) — never an in-progress session.
    - Membership freezes only on a complete scan that finished after that
      session's close.  A later rescan of the same session cannot rewrite
      the frozen order, membership or original dates.
    - Failed, partial or intraday scans retain the last frozen edition
      (with its original session date) instead of rewriting comparisons.
      With no frozen edition they return a clearly provisional result.
    - NEW/CONTINUES/REMOVED compare against the most recent frozen
      edition before this session, so a failed day does not erase the
      baseline; ``baseline_session`` names it.
    """
    rows = [dict(row) for row in (rows or [])]
    scans = list(scans or [])
    coverage = _scan_coverage(scans)
    stamp = min((s["finished_at"] for s in scans if s.get("finished_at")), default=None)
    asof = stamp or max((x.get("snapshot_at") or 0 for x in rows), default=0) or now
    clock = eligibility.session(market, asof)
    label = clock["completed_session"]
    if label is None:
        result = {"picks": _decorate(rows, None, coverage, True, True), "removed": [],
                  "scan": stamp, "coverage": coverage, "progress_pct": coverage["progress_pct"],
                  "baseline_session": None, "provisional": True, "retained": True,
                  "strategy_label": eligibility.STRATEGY_LABEL}
        return None, result, True
    # Freeze only in the window after the completed session's close and
    # before the next session opens.  An intraday scan's rows contain
    # in-progress-session data and must not be frozen under the prior
    # session's label; a pre-open scan of yesterday's close may freeze.
    after_close = bool(clock["last_close"]) and clock["last_close"] <= asof < (clock["open"] or 0)
    freezable = bool(complete) and coverage["complete"] and after_close
    with db_session() as db:
        existing = db.execute("SELECT payload FROM editions WHERE market=? AND session=?",
                              (market, label)).fetchone()
        if existing and freezable:
            # Already frozen for this completed session; keep it verbatim.
            result = json.loads(existing[0])
            result["coverage"] = coverage
            result["progress_pct"] = coverage["progress_pct"]
            _decorate(result["picks"], label, coverage, False, False)
            return label, result, False
        if not freezable:
            last = db.execute(
                "SELECT session,payload FROM editions WHERE market=? ORDER BY session DESC LIMIT 1",
                (market,)).fetchone()
            if last:
                result = json.loads(last[1])
                result.update(coverage=coverage, progress_pct=coverage["progress_pct"],
                              retained=True, provisional=False)
                _decorate(result["picks"], last[0], coverage, True, False)
                return last[0], result, True
        baseline = db.execute(
            "SELECT session,payload FROM editions WHERE market=? AND session<? "
            "ORDER BY session DESC LIMIT 1", (market, label)).fetchone()
    prior = {}
    baseline_session = None
    if baseline:
        baseline_session = baseline[0]
        prior = {x["listing_id"]: dict(x) for x in json.loads(baseline[1])["picks"]
                 if isinstance(x, dict) and x.get("listing_id")}
    for row in rows:
        row["change"] = "CONTINUES" if prior.pop(row.get("listing_id"), None) \
            else "NEW" if baseline else "NO BASELINE"
    removed = []
    for row in prior.values():
        row["change"] = "REMOVED"
        row["session_date"] = baseline_session
        row["original_snapshot_at"] = row.get("original_snapshot_at", row.get("snapshot_at"))
        removed.append(row)
    provisional = not freezable
    result = {"picks": _decorate(rows, label, coverage, provisional, provisional),
              "removed": removed, "scan": stamp, "coverage": coverage,
              "progress_pct": coverage["progress_pct"],
              "baseline_session": baseline_session,
              "provisional": provisional, "retained": provisional,
              "strategy_label": eligibility.STRATEGY_LABEL}
    if freezable:
        cal = eligibility.calendar(market)
        day = cal.date_to_session(label, direction="previous")
        with db_session() as db:
            db.execute("INSERT OR IGNORE INTO editions VALUES(?,?,?)",
                       (market, label, json.dumps(result)))
            # Retention is per market; never prune the other exchange.
            db.execute("DELETE FROM editions WHERE market=? AND session<?",
                       (market, str(cal.session_offset(day, -30).date())))
    return label, result, provisional


# ------------------------------------------------- deterministic chat + models
_PERSONAL_FINANCE = re.compile(
    r"(?i)\b(pay(?:check|day|cheque|roll|stub)?|salary|wages?|tips?|rent|mortgage|"
    r"bills?|debt|loans?|bank(?:\s+account)?|(?:my|account)\s+balance|account\s+number|"
    r"income|savings?|emergency\s+fund|credit\s+card|tax(?:es)?\s+owing|"
    r"my\s+(?:cash|money|budget|portfolio\s+value)|how\s+much\s+(?:i|we)\s+(?:have|earn|make))\b")
_PERSONAL_KEYS = re.compile(
    r"(?i)(pay|salary|wage|tip|rent|mortgage|bill|debt|bank|balance|income|"
    r"cash|reserve|held|budget|position|quantity|avg_cost|cost_basis|"
    r"free_cad|settled|capital|account|owner|device|email|phone)")


def personal_finance_in_text(text):
    """True when free text carries personal-finance content for a model."""
    return bool(_PERSONAL_FINANCE.search(str(text or "")))


def model_safe_context(snapshot, plan=None):
    """Whitelist-only snapshot/plan context that may be sent to a model.

    No cash, reserves, position size, pay, bills, balances or owner data —
    plan *levels* are market structure, plan *sizing* is personal finance.
    External text (news/summary) is excluded; it is untrusted and the
    deterministic answer covers the decision without it.
    """
    snapshot = snapshot if isinstance(snapshot, dict) else {}
    quote = snapshot.get("quote") if isinstance(snapshot.get("quote"), dict) else {}
    fundamentals = snapshot.get("fundamentals") \
        if isinstance(snapshot.get("fundamentals"), dict) else {}
    indicators = snapshot.get("indicators") \
        if isinstance(snapshot.get("indicators"), dict) else {}
    context = {
        "symbol": snapshot.get("symbol"), "market": snapshot.get("market"),
        "listing_id": snapshot.get("listing_id"), "currency": snapshot.get("currency"),
        "price": snapshot.get("price"), "score": snapshot.get("score"),
        "verdict": snapshot.get("verdict"), "confidence": snapshot.get("confidence"),
        "headline_verdict": (snapshot.get("decision_engine") or {}).get("verdict")
            if isinstance(snapshot.get("decision_engine"), dict)
            else snapshot.get("headline_verdict"),
        "decision_score": snapshot.get("decision_score"),
        "data_coverage": snapshot.get("data_coverage"),
        "signal_valid": snapshot.get("signal_valid"),
        "quote": {k: quote.get(k) for k in (
            "price", "bid", "ask", "currency", "market_session", "data_status",
            "delay_label", "delay_seconds", "as_of_utc", "change_pct")},
        "indicators": {k: indicators.get(k) for k in (
            "rsi_14", "macd", "macd_signal", "adx_14", "atr_14", "sma_20",
            "sma_50", "sma_200", "volume_ratio", "relative_strength_3m",
            "support_20", "resistance_20", "extension_atr")},
        "fundamentals": {k: fundamentals.get(k) for k in (
            "sector", "asset", "pe", "forward_pe", "revenue_growth",
            "earnings_growth", "gross_margin", "operating_margin", "net_margin",
            "roe", "beta", "dividend_yield", "next_earnings", "earnings_verified")},
        "eligibility": snapshot.get("eligibility"),
        "key_risks": eligibility.risk_warnings(snapshot),
        "strategy_label": eligibility.STRATEGY_LABEL,
    }
    if isinstance(plan, dict):
        context["plan"] = {k: plan.get(k) for k in (
            "path", "state", "low", "high", "limit", "stop", "target",
            "trigger", "failure", "expires_at", "next_check", "strategy",
            "strategy_label", "risk_warnings")}
    # Belt and braces: no personal key survives at any depth.
    def scrub(value):
        if isinstance(value, dict):
            return {k: scrub(v) for k, v in value.items()
                    if not _PERSONAL_KEYS.search(str(k))}
        if isinstance(value, list):
            return [scrub(v) for v in value]
        return value
    return scrub(context)


def _money(value, currency):
    return f"{value:.2f} {currency}" if eligibility.finite(value) else "unavailable"


def deterministic_answer(question, snapshot, plan=None, alternatives=None, now=None):
    """Short local answer tied to the current assessment and saved plan.

    This is the rules-based fallback when no model is configured and the
    reference a model reply is validated against.  It never invents a
    number: every figure comes from the snapshot or plan passed in.
    """
    snapshot = snapshot if isinstance(snapshot, dict) else {}
    plan = plan if isinstance(plan, dict) else {}
    now = time.time() if now is None else now
    check = snapshot.get("eligibility") if isinstance(snapshot.get("eligibility"), dict) \
        else eligibility.assess(snapshot, now)
    symbol = snapshot.get("symbol") or plan.get("symbol") or "This listing"
    currency = snapshot.get("currency") or plan.get("currency") or ""
    verdict = snapshot.get("verdict") or "Insufficient data"
    price = (snapshot.get("quote") or {}).get("price", snapshot.get("price"))
    state = plan.get("state")
    size = plan.get("size") if isinstance(plan.get("size"), dict) else {}
    text = str(question or "").casefold()
    label = eligibility.STRATEGY_LABEL
    if any(word in text for word in ("risk", "lose", "downside", "gap")):
        if size.get("units"):
            answer = (f"At the {plan.get('limit')} {currency} limit, {size['units']:g} units "
                      f"would use C${size['required_cad']:.2f}; estimated loss at the "
                      f"{plan.get('stop')} stop is C${size['loss_cad']:.2f} and a gap to "
                      f"{size.get('gap_price')} could cost C${size['gap_cad']:.2f}. "
                      f"Stops can fill worse. {label}")
        else:
            answer = (f"No affordable size fits right now"
                      f"{': ' + size['reason'] if size.get('reason') else ''}. "
                      f"Nothing is allocated, so the plan risks C$0. {label}")
    elif any(word in text for word in ("alternative", "else qualifies", "two weeks",
                                       "next 10", "other")):
        items = (alternatives or {}).get("items") if isinstance(alternatives, dict) else None
        if items:
            names = ", ".join(
                f"{item['symbol']} (net reward/risk {item['size']['reward_risk']})"
                for item in items[:3])
            answer = (f"Qualified paper alternatives: {names}. Holding cash remains an "
                      f"option; compare one at a time so no dollar is allocated twice. {label}")
        elif isinstance(alternatives, dict) and alternatives.get("closest_miss"):
            answer = (f"Nothing else qualifies. Closest miss: "
                      f"{alternatives['closest_miss']} Keep cash until the next check. {label}")
        else:
            answer = f"No qualified alternative is available. Keep cash. {label}"
    elif any(word in text for word in ("changed", "change", "since")):
        initial, initial_verdict = plan.get("initial_price"), plan.get("initial_verdict")
        if eligibility.finite(initial) and eligibility.finite(price):
            answer = (f"Since revision {plan.get('revision', 1)}, price moved "
                      f"{price - initial:+.2f} {currency} to {_money(price, currency)}; "
                      f"rating {initial_verdict} → {verdict}. Plan state: "
                      f"{state or 'not saved'}. {label}")
        else:
            answer = (f"No previous assessment is saved for {symbol}. Current rating is "
                      f"{verdict} at {_money(price, currency)}. {label}")
    elif state == "Confirmed" and check.get("eligible"):
        answer = (f"Paper setup confirmed for {symbol} at {_money(price, currency)} inside "
                  f"the {plan.get('low')}–{plan.get('high')} zone; do not chase above "
                  f"{plan.get('limit')}. Recheck size and gap risk before acting. {label}")
    else:
        card = snapshot.get("decision_engine") if isinstance(
            snapshot.get("decision_engine"), dict) else decision_engine.decide(snapshot)
        zone = ""
        if card.get("entry_zone"):
            zone = (f" Entry zone {card['entry_zone'][0]:.2f}–{card['entry_zone'][1]:.2f} "
                    f"{currency}; stop/invalidation {card['stop']:.2f}.")
        if plan.get("low") is not None:
            zone += (f" Saved plan zone {plan['low']}–{plan['high']} {currency}; "
                     f"a close below {plan['stop']} cancels it.")
        limits = (" Limitations: " + " ".join(card["limitations"][:2])
                  if card.get("limitations") else "")
        answer = (f"Verdict: {card['verdict']} on {symbol} — decision score "
                  f"{card['score']:.0f}/100, confidence {card['confidence']:.0f}% "
                  f"(not odds of profit), price {_money(price, currency)}. "
                  f"{card['why']}{zone}{limits} {label}")
    return {"answer": answer, "deterministic": True, "provider": "rules",
            "eligible": bool(check.get("eligible")), "actionable": bool(
                state == "Confirmed" and check.get("eligible")),
            "strategy_label": label}


def _context_numbers(value, out):
    if eligibility.finite(value):
        out.append(float(value))
    elif isinstance(value, dict):
        for item in value.values():
            _context_numbers(item, out)
    elif isinstance(value, (list, tuple)):
        for item in value:
            _context_numbers(item, out)
    elif isinstance(value, str):
        out.extend(float(n) for n in re.findall(r"\d{4}", value)
                   if 2020 <= float(n) <= 2035)


def validate_model_claims(reply, snapshot, plan=None, now=None):
    """Validate a model reply against the snapshot/plan it was given.

    Flags guarantees, profit-probability claims, blanket buy/sell commands,
    realtime/confirmed claims the evidence does not support, personal
    finance content, and numbers that appear nowhere in the context.
    Callers should fall back to deterministic_answer() when not ok.
    """
    text = str(reply or "")
    issues = []
    if re.search(r"(?i)\b(guarantee[ds]?|certain(?:ly)? to|will (?:definitely|certainly)|"
                 r"risk[- ]free|can't lose|cannot lose|sure thing)\b", text):
        issues.append("Guarantee or certainty claim.")
    if re.search(r"(?i)\b\d+(?:\.\d+)?\s*%\s*(?:chance|probability|odds|likelihood)"
                 r"[^.]{0,40}\b(?:profit|gain|win|rise|return)\b", text) or \
            re.search(r"(?i)\b(?:probability|odds|chance) of (?:profit|gain|winning)\b", text):
        issues.append("Data coverage presented as odds of profit.")
    if re.search(r"(?im)^\s*(?:buy|sell)\s+(?:now|it|this|immediately)\b", text):
        issues.append("Blanket buy/sell command.")
    if personal_finance_in_text(text):
        issues.append("Personal finance content in model reply.")
    check = (snapshot or {}).get("eligibility") \
        if isinstance(snapshot, dict) else None
    if not isinstance(check, dict):
        check = eligibility.assess(snapshot or {}, now)
    if re.search(r"(?i)\b(?:real[- ]?time|live) (?:price|quote|data)\b", text) \
            and not check.get("eligible"):
        issues.append("Realtime claim while the feed is not eligible.")
    if re.search(r"(?i)\b(?:setup|entry) (?:is )?confirmed\b", text) \
            and (plan or {}).get("state") != "Confirmed":
        issues.append("Confirmed-entry claim without a confirmed saved plan.")
    allowed = []
    _context_numbers(model_safe_context(snapshot, plan), allowed)
    # Plan sizing is local-only, but a reply echoing it is still grounded.
    if isinstance(plan, dict):
        _context_numbers(plan.get("size") or {}, allowed)
    unsupported = []
    for token in re.findall(r"(?<![\w.])-?\d[\d,]*(?:\.\d+)?", text):
        try:
            value = float(token.replace(",", ""))
        except ValueError:
            continue
        if abs(value) <= 20 and value == int(value):
            continue  # counts, sessions, small ordinals
        if any(abs(value - known) <= max(0.05, abs(known) * 0.01) for known in allowed):
            continue
        # A percent form of a context fraction (0.12 -> 12) is grounded.
        if any(abs(value - known * 100) <= max(0.05, abs(known) * 1) for known in allowed):
            continue
        unsupported.append(token)
    if unsupported:
        issues.append("Numbers not present in the supplied snapshot/plan: "
                      + ", ".join(unsupported[:6]))
    return {"ok": not issues, "issues": issues,
            "unsupported_numbers": unsupported,
            "fallback": None if not issues else
                        deterministic_answer("", snapshot, plan, now=now)["answer"]}


def recovery(db,uid):
    row = db.execute("SELECT legacy FROM recovered WHERE owner=?", (uid,)).fetchone()
    if not row:
        return {}
    return {t:[dict(r) for r in db.execute(f"SELECT rowid AS rid,* FROM {t} WHERE device_id=?", (row[0],))]
            for t in ("watchlist","portfolio_positions","alerts","notifications")}


def router_for(auth):
    api = APIRouter()

    @api.get("/search")
    def lookup(q: str=Query(min_length=1,max_length=70),uid: str=Depends(auth)):
        return search(q.strip())

    @api.get("/filings/{market}/{symbol}")
    def filings(market: str,symbol: str,uid: str=Depends(auth)):
        name = next((s.get("name") for s in svc.latest_snapshots(market) if s.get("listing_id")==svc.listing_id(symbol,market)), None)
        return get_smart_money(svc.normalize_symbol(symbol,market),market,name)

    @api.get("/compare")
    def compare(listings: str=Query(max_length=160),uid: str=Depends(auth)):
        try:
            pairs = [x.strip().upper().split(":") for x in listings.split(",")]
            names = list(dict.fromkeys(svc.normalize_symbol(s,m) for m,s in pairs))
            if not 2 <= len(names) <= 5:
                raise ValueError()
        except ValueError:
            raise HTTPException(422,"Use 2–5 distinct listings such as US:RY, CA:RY.TO, CA:TD.TO")
        def series(name):
            bars,source,stale = svc.HUB.get_history(name,"2y")
            return {str(d)[:10]:float(c) for d,c in bars["Close"].items() if c>0}
        try:
            with ThreadPoolExecutor(3) as pool:
                data = dict(zip(names,pool.map(series,names)))
            dates = sorted(set.intersection(*(set(v) for v in data.values())))
            if len(dates)<2:
                raise ValueError()
            return {"dates":dates,"series":{k:[round(v[d]/v[dates[0]]*100,3) for d in dates] for k,v in data.items()}}
        except Exception:
            raise HTTPException(503,"No overlapping daily closes available for all listings")

    @api.get("/today")
    def today(uid: str=Depends(auth)):
        summary = money.summary(uid)
        watch = svc.get_watchlist(uid)
        snapshots = {svc.listing_id(x["symbol"],x["market"]):x for x in svc.latest_snapshots(max_age_days=7)}
        # Risk warnings are preserved even when their snapshot is too old
        # to support an entry; each row carries its review age and the
        # eligibility verdict so stale research is never shown as live.
        now = time.time()
        risk = []
        for holding in summary["positions"]:
            snap = snapshots.get(svc.listing_id(holding["symbol"],holding["market"]))
            if snap and snap.get("verdict")=="Avoid":
                row = svc.summarize(snap)
                stamp = eligibility.timestamp(snap.get("snapshot_at")
                                              or snap.get("generated_at_utc"))
                row.update(review_age_seconds=round(now-stamp) if stamp else None,
                           review_only=True, actionable=False)
                risk.append(row)
        for row in watch:
            snap = snapshots.get(svc.listing_id(row["symbol"],row["market"]))
            if snap:
                row.update(svc.summarize(snap))
                stamp = eligibility.timestamp(snap.get("snapshot_at")
                                              or snap.get("generated_at_utc"))
                row.update(review_age_seconds=round(now-stamp) if stamp else None,
                           review_only=True, actionable=False)
        with db_session() as db:
            seen = db.execute("SELECT visited FROM owners WHERE id=?",(uid,)).fetchone()
        return {"schema_version":1,"money":summary,"watch":watch,"risk":risk,"monitor":monitor.summary(uid),
                "visited":seen[0] if seen else 0,"now":now,
                "strategy_label":eligibility.STRATEGY_LABEL,
                "sessions":{m:eligibility.session(m) for m in ("US","CA")}}

    @api.post("/visited")
    def visited(stamp: float,uid: str=Depends(auth)):
        with db_session() as db:
            db.execute("UPDATE owners SET visited=MAX(visited,?) WHERE id=?",(min(stamp,time.time()),uid))
        return {"ok":True}

    @api.get("/recovery")
    def recover(uid: str=Depends(auth)):
        with db_session() as db:
            return recovery(db,uid)

    @api.post("/recovery")
    def reconcile(venues: dict[str,str],uid: str=Depends(auth)):
        with db_session() as db:
            db.execute("BEGIN IMMEDIATE")
            for table,records in recovery(db,uid).items():
                for r in records:
                    symbol = r["symbol"]
                    if r["market"]=="CA" and symbol and not symbol.endswith(tuple(VENUES)):
                        suffix = venues.get(table+":"+str(r["rid"]))
                        if suffix not in VENUES:
                            raise HTTPException(422,"Confirm each Canadian listing")
                        symbol = svc.normalize_symbol(symbol+suffix,"CA")
                    try:
                        db.execute(f"UPDATE {table} SET device_id=?,symbol=? WHERE rowid=?", (uid,symbol,r["rid"]))
                    except Exception:
                        raise HTTPException(409,"Resolve duplicate listings before importing")
            db.execute("DELETE FROM recovered WHERE owner=?", (uid,))
        return {"ok":True}
    return api
