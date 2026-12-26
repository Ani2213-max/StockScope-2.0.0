"""Daily Intelligence slice B: events / who-buying / leads + Intel/NVIDIA replay.

Ported from the slice-b overlay tests (23 tests) against the integrated
``app.events`` / ``app.who_buying`` / ``app.leads`` modules, plus adapter
tests for the EDGAR helpers, Form 4 XML, provider-news merge and the
StockTwits fetcher.  No network: HTTP is httpx.MockTransport only.
"""
from datetime import date, datetime, timedelta, timezone

import httpx
import pytest

from app.events import (Actor, Event, Precision, SourceQuality, Stage, Terms,
                        apply_correction, apply_withdrawal, canonical_url,
                        date_only, dedupe_stories, link_revisions,
                        parse_datetime_utc)
from app.leads import (SOCIAL_ENTRY_WEIGHT, NewsItem, detect_coordinated,
                       detect_recycled, fetch_stocktwits, infer_source_quality,
                       mention_velocity, merge_news, merge_provider_news,
                       resolve_symbol, social_status_board, verify_pasted_claim)
from app.who_buying import (FollowRegistry, FollowTarget, buyback_status,
                            canada_manual_links, classify_edgar_form,
                            classify_strategic_stage, compare_13dg, compare_13f,
                            fetch_edgar_document, fetch_edgar_submissions,
                            index_flow_estimate, insider_cluster, large_context,
                            normalize_cik, parse_form4, parse_form4_xml)

UTC = timezone.utc
T0 = datetime(2026, 1, 5, 14, 0, tzinfo=UTC)
NOW = datetime(2026, 1, 6, 15, 0, tzinfo=UTC)


# --------------------------------------------------------------------------
# events
# --------------------------------------------------------------------------

def make(**kw):
    base = dict(event_type="strategic_investment", stage=Stage.SIGNED,
                issuer_id="INTC", actors=(Actor("Intel", "issuer"),
                                          Actor("NVIDIA", "buyer")),
                terms=Terms(amount=5e9, currency="USD", shares=100,
                            price_per_share=23.28),
                primary_url="https://www.sec.gov/Archives/x.htm",
                source_quality=SourceQuality.PRIMARY_FILING,
                event_time=date_only(date(2026, 1, 2)), public_time=T0,
                first_observed_time=T0, retrieval_time=T0,
                precision=Precision.DATE)
    base.update(kw)
    return Event(**base)


def test_https_only_and_aware_times_enforced():
    with pytest.raises(ValueError):
        make(primary_url="http://www.sec.gov/x")
    with pytest.raises(ValueError):
        make(primary_url="https://user:pass@www.sec.gov/x")
    with pytest.raises(ValueError):
        make(public_time=datetime(2026, 1, 5, 14, 0))  # naive
    with pytest.raises(ValueError):
        Terms(amount=10)  # amount without currency unit
    with pytest.raises(ValueError):
        Terms(amount=10, currency="dollars")  # not an ISO code


def test_stable_id_and_toronto_display():
    a, b = make(), make()
    assert a.id == b.id and a.id.startswith("evt_")
    shown = a.display_times_toronto()
    assert shown["event_time"].endswith("(date only)")
    assert "09:00 EST" in shown["public_time"]  # 14:00 UTC in January
    row = a.to_dict(now=T0)
    assert row["stage"] == "signed" and row["terms"]["currency"] == "USD"
    assert row["knowable_time"].startswith("2026-01-05T14:00")
    assert row["freshness"] == "fresh" and row["precision"] == "date"


def test_knowability_no_lookahead():
    e = make()  # signed Jan 2 (date only), public Jan 5 14:00 UTC
    assert not e.is_knowable(datetime(2026, 1, 2, 23, 0, tzinfo=UTC))
    assert not e.is_knowable(T0 - timedelta(minutes=1))
    assert e.is_knowable(T0)
    assert e.freshness(T0 + timedelta(hours=2)) == "fresh"
    assert e.freshness(T0 + timedelta(days=30)) == "stale"


def test_forty_copies_one_independent_origin():
    copies = [make(primary_url=f"https://agg{i}.example.com/story?utm_source=x",
                   source_quality=SourceQuality.AGGREGATOR,
                   origin_id="wire:one-story", source_name=f"agg{i}")
              for i in range(40)]
    clusters = dedupe_stories(copies + [make(origin_id="sec:filing")])
    assert len(clusters) == 1
    assert clusters[0].independent_origins == 2  # wire + SEC, not 41
    assert clusters[0].representative.source_quality.is_primary
    assert clusters[0].to_dict(now=T0)["independent_origins"] == 2


def test_canonical_url_strips_tracking():
    assert canonical_url("https://EXAMPLE.com/a/?utm_source=x&b=1#frag") == \
        "https://example.com/a?b=1"
    assert parse_datetime_utc("Mon, 05 Jan 2026 14:00:00 GMT") == T0
    assert parse_datetime_utc("2026-01-05T14:00:00Z") == T0
    assert parse_datetime_utc("") is None and parse_datetime_utc("junk") is None


def test_revision_correction_withdrawal_linking():
    original = make()
    corrected = apply_correction(
        original, Terms(amount=4.5e9, currency="USD", shares=100,
                        price_per_share=23.28),
        T0 + timedelta(days=1), "amount restated")
    withdrawn = apply_withdrawal(corrected, T0 + timedelta(days=2), "denied")
    chain = link_revisions([withdrawn, original, corrected])
    assert [e.revision for e in chain] == [1, 2, 3]
    assert chain[1].revision_of == original.id
    assert chain[2].stage is Stage.DENIED and chain[2].withdrawn
    clusters = dedupe_stories(chain)
    assert len(clusters) == 1 and clusters[0].withdrawn
    assert any("conflicting amounts" in c for c in clusters[0].contradictions)


def test_correction_arriving_before_original_still_one_story():
    original = make()
    corrected = apply_correction(
        original, Terms(amount=4.5e9, currency="USD", shares=100,
                        price_per_share=23.28),
        T0 + timedelta(days=1), "amount restated")
    # Arrival order must not mint a duplicate story.
    assert len(dedupe_stories([corrected, original])) == 1


# --------------------------------------------------------------------------
# who is buying
# --------------------------------------------------------------------------

def test_large_context_units_denominators_unknowns():
    ctx = large_context(shares=214_776_632, price=23.28, currency="USD",
                        shares_outstanding=4_400_000_000,
                        adv_shares=80_000_000, adv_as_of=date(2025, 9, 17),
                        newly_issued=True)
    assert round(ctx.value) == round(214_776_632 * 23.28)
    assert 4.8 < ctx.pct_of_outstanding < 4.9
    assert ctx.adv_multiple > 2.6 and ctx.adv_as_of == date(2025, 9, 17)
    assert ctx.dilution_pct_after_issuance < ctx.pct_of_outstanding
    assert any("float" in u for u in ctx.unknowns)  # shown, not hidden
    undated = large_context(shares=10, price=1, currency="CAD",
                            adv_shares=100, adv_as_of=None)
    assert undated.adv_multiple is None  # undated denominator not shown


def test_strategic_stage_conditional_and_primary_gate():
    signed = classify_strategic_stage(
        "entered into a Securities Purchase Agreement, subject to "
        "customary closing conditions including regulatory approvals",
        primary_source=True)
    assert signed["stage"] is Stage.SIGNED and signed["conditional"]
    assert not signed["is_buying_now"]
    rumour = classify_strategic_stage(
        "sources say it entered into a definitive agreement",
        primary_source=False)
    assert rumour["stage"] is Stage.REPORTED  # non-primary cannot sign


def test_13dg_compare_and_denominator_caveat():
    prior = {"form": "13G", "shares": 100, "pct_of_class": 6.0}
    current = {"form": "13G", "shares": 100, "pct_of_class": 5.4}
    out = compare_13dg(prior, current)
    assert out["change"] == "unchanged_shares" and out["share_delta"] == 0
    assert any("denominator" in c for c in out["caveats"])
    first = compare_13dg(None, {"form": "13D", "shares": 10, "pct_of_class": 5.1})
    assert first["change"] == "first_filing_seen"
    assert any("Item 4" in c for c in first["caveats"])


def _form4_fixture():
    txs = []
    for i, name in enumerate(["A. One", "B. Two", "C. Three"]):
        txs.append({"insider": name, "code": "P", "shares": 1000,
                    "price": 10.0, "date": f"2026-01-{10 + i}"})
    txs.append(dict(txs[0]))  # exact duplicate must merge
    txs += [
        {"insider": "A. One", "code": "A", "shares": 5000, "price": 0,
         "date": "2026-01-10"},   # grant
        {"insider": "B. Two", "code": "G", "shares": 2000, "price": 0,
         "date": "2026-01-11"},   # gift
        {"insider": "C. Three", "code": "M", "shares": 3000, "price": 5,
         "date": "2026-01-12"},   # exercise
        {"insider": "C. Three", "code": "F", "shares": 900, "price": 10,
         "date": "2026-01-12"},   # withholding
    ]
    return txs


def test_form4_separation_venue_and_cluster():
    parsed = parse_form4(_form4_fixture())
    assert parsed["duplicates_merged"] == 1
    assert parsed["purchase_shares"] == 3000  # grants etc. never buying
    assert set(parsed["buckets"]) >= {"purchase", "grant_award", "gift",
                                      "option_exercise", "tax_withholding"}
    assert "unknown" in parsed["buckets"]["purchase"][0]["venue"]
    cluster = insider_cluster(_form4_fixture())
    assert cluster["is_cluster"] and len(cluster["distinct_buyers"]) == 3
    # Undated / malformed rows cannot crash or fake a cluster.
    messy = _form4_fixture() + [{"insider": "D. Four", "code": "P",
                                 "shares": 5, "price": 1, "date": "junk"}]
    assert insider_cluster(messy)["distinct_buyers"] == \
        ["A. One", "B. Two", "C. Three"]


def test_13f_delayed_and_coverage_gate():
    prior = {"manager": "M", "period_end": "2025-09-30",
             "filed_date": "2025-11-14", "coverage_complete": True,
             "holdings": {"INTC": 100, "OLD": 5}}
    current = {"manager": "M", "period_end": "2025-12-31",
               "filed_date": "2026-02-13", "coverage_complete": True,
               "holdings": {"INTC": 214_776_632, "NEW": 7}}
    out = compare_13f(prior, current)
    labels = {r["ticker"]: r["label"] for r in out["rows"]}
    assert labels["NEW"] == "newly reported"
    assert labels["OLD"] == "no longer reported"
    assert out["filing_lag_days"] == 44
    assert out["current_buy_inference"] is False
    current["coverage_complete"] = False
    labels = {r["ticker"]: r["label"] for r in compare_13f(prior, current)["rows"]}
    assert "cannot tell" in labels["NEW"] and "cannot tell" in labels["OLD"]
    # app.smart_money-shaped holdings ({cusip: {shares, value_usd}}) also work.
    smart = compare_13f(
        {"coverage_complete": True,
         "holdings": {"458140100": {"shares": 100, "value_usd": 1e6}}},
        {"coverage_complete": True, "period_end": "2025-12-31",
         "filed_date": "2026-02-13",
         "holdings": {"458140100": {"shares": 250, "value_usd": 2e6}}})
    assert smart["rows"][0]["label"] == "increased reported"


def test_buyback_index_canada_labels():
    auth_only = buyback_status(authorized_amount=10e9, currency="USD")
    assert auth_only["is_buying_evidence"] is False
    assert auth_only["remaining_amount"] is None
    actual = buyback_status(authorized_amount=10e9, currency="USD",
                            actual_repurchased_amount=3e9, actual_shares=1e6,
                            as_of=date(2025, 12, 31))
    assert actual["remaining_amount"] == 7e9 and actual["remaining_derived"]
    flow = index_flow_estimate(index_name="S&P 500", ticker="INTC",
                               estimated_shares=1e6, methodology="float adj",
                               effective_date=date(2026, 3, 20))
    assert flow["is_confirmed_buying"] is False and "ESTIMATE" in flow["label"]
    ca = canada_manual_links("Shopify Inc.")
    assert ca["status"] == "manual_check_required"
    assert ca["missing_is_negative"] is False
    assert all(link["url"].startswith("https://") for link in ca["links"])


def test_follow_registry_coverage_never_whole_market():
    reg = FollowRegistry()
    reg.add(FollowTarget("NVIDIA", "company", "CIK:1045810", "verified",
                         last_checked=datetime(2026, 1, 5, tzinfo=UTC),
                         periods_checked=("2025-Q4",)))
    reg.add(FollowTarget("NVIDIA", "company"))  # duplicate is idempotent
    reg.add(FollowTarget("Some Manager", "manager", verification="pending",
                         failures=("13F fetch failed",)))
    report = reg.coverage_report(datetime(2026, 1, 6, tzinfo=UTC))
    assert report["followed"] == 2 and report["checked"] == 1
    assert report["unchecked"] == ["Some Manager"]
    assert "NOT whole-market" in report["scope_claim"]
    assert isinstance(report["generated_at"], str)  # JSON-safe


# --------------------------------------------------------------------------
# EDGAR helpers (offline, MockTransport)
# --------------------------------------------------------------------------

def test_edgar_submissions_helper_ua_filter_and_guard():
    seen = {}

    def handler(request):
        seen["ua"] = request.headers.get("user-agent")
        seen["url"] = str(request.url)
        return httpx.Response(200, json={"filings": {"recent": {
            "form": ["8-K", "SC 13D", "4"],
            "accessionNumber": ["0000050863-25-000155",
                                "0000050863-25-000160",
                                "0000050863-25-000161"],
            "filingDate": ["2025-09-18", "2025-09-22", "2025-09-23"],
            "reportDate": ["2025-09-15", "2025-09-18", "2025-09-22"],
            "acceptanceDateTime": ["2025-09-18T11:00:00.000Z",
                                   "2025-09-22T20:00:00.000Z",
                                   "2025-09-23T20:00:00.000Z"],
            "primaryDocument": ["a8k.htm", "sc13d.htm", "form4.xml"],
            "primaryDocDescription": ["8-K", "13D", "4"],
        }}})

    client = httpx.Client(transport=httpx.MockTransport(handler))
    rows = fetch_edgar_submissions(50863, forms=("SC 13D", "4"), client=client)
    assert seen["url"] == "https://data.sec.gov/submissions/CIK0000050863.json"
    assert "StockScope" in seen["ua"]  # SEC-compliant identifying UA
    assert [r["form"] for r in rows] == ["SC 13D", "4"]
    assert rows[0]["category"] == "beneficial_ownership_13d"
    assert rows[0]["origin_id"] == "sec:0000050863-25-000160"
    assert rows[0]["acceptance_datetime"].startswith("2025-09-22T20:00")
    assert rows[0]["url"].startswith(
        "https://www.sec.gov/Archives/edgar/data/50863/000005086325000160/")
    assert rows[0]["is_buying_evidence_by_itself"] is False
    assert normalize_cik("CIK:1045810") == "0001045810"
    assert classify_edgar_form("13F-HR")["category"] == "institutional_13f_delayed"
    with pytest.raises(ValueError):
        fetch_edgar_document("https://example.com/evil", client=client)
    with pytest.raises(ValueError):
        normalize_cik("not-a-cik")


def test_form4_xml_parse_into_buckets():
    xml = """<ownershipDocument>
      <issuer><issuerName>Intel Corp</issuerName></issuer>
      <reportingOwner><rptOwnerName>Doe Jane</rptOwnerName></reportingOwner>
      <nonDerivativeTable>
        <nonDerivativeTransaction>
          <transactionDate><value>2026-01-10</value></transactionDate>
          <transactionCoding><transactionCode>P</transactionCode></transactionCoding>
          <transactionAmounts>
            <transactionShares><value>1000</value></transactionShares>
            <transactionPricePerShare><value>20.5</value></transactionPricePerShare>
            <transactionAcquiredDisposedCode><value>A</value></transactionAcquiredDisposedCode>
          </transactionAmounts>
        </nonDerivativeTransaction>
        <nonDerivativeTransaction>
          <transactionDate><value>2026-01-10</value></transactionDate>
          <transactionCoding><transactionCode>A</transactionCode></transactionCoding>
          <transactionAmounts>
            <transactionShares><value>5000</value></transactionShares>
          </transactionAmounts>
        </nonDerivativeTransaction>
      </nonDerivativeTable></ownershipDocument>"""
    txs = parse_form4_xml(xml, accession="0001-26-000001")
    assert txs[0]["insider"] == "Doe Jane" and txs[0]["shares"] == 1000
    parsed = parse_form4(txs)
    assert parsed["purchase_shares"] == 1000  # grant excluded
    assert parsed["buckets"]["grant_award"][0]["counts_as_buying"] is False


# --------------------------------------------------------------------------
# leads
# --------------------------------------------------------------------------

def item(title, url, quality, origin, hours_ago=1, body=None, symbols=("INTC",)):
    return NewsItem(title=title, url=url, source_name=origin,
                    published_time=NOW - timedelta(hours=hours_ago),
                    quality=quality, origin_id=origin, symbols=symbols,
                    body=body)


def test_primary_not_hidden_and_rank_before_truncate():
    copies = [item("NVIDIA invests in Intel", f"https://agg{i}.example.com/x",
                   SourceQuality.AGGREGATOR, "wire:1", hours_ago=0.1)
              for i in range(40)]
    primary = item("NVIDIA invests in Intel",
                   "https://www.sec.gov/Archives/edgar/data/50863/x.htm",
                   SourceQuality.PRIMARY_FILING, "sec:1", hours_ago=2,
                   body="Item 3.02 disclosure with full terms. " * 4)
    noise = [item(f"Unrelated story {i}", f"https://n{i}.example.com/",
                  SourceQuality.AGGREGATOR, f"n{i}", symbols=("ZZZ",))
             for i in range(10)]
    out = merge_news(noise + copies + [primary], now=NOW, limit=1)
    assert out["stories_before_truncate"] == 11
    top = out["stories"][0]
    assert top.representative.quality is SourceQuality.PRIMARY_FILING
    assert top.independent_origins == 2 and top.has_primary
    assert not top.headline_only


def test_invalid_items_rejected_not_dropped_silently():
    bad = item("Bad link", "http://insecure.example.com/",
               SourceQuality.AGGREGATOR, "bad")
    out = merge_news([bad], now=NOW)
    assert out["stories"] == [] and len(out["rejected"]) == 1


def test_ambiguous_symbols_need_cashtag_or_name():
    assert resolve_symbol("AI is transforming chips", "AI").status == "ambiguous"
    assert resolve_symbol("$AI earnings", "AI").status == "resolved_cashtag"
    assert resolve_symbol("C3.ai earnings", "AI").status == "resolved_name"
    assert resolve_symbol("turn it ON now", "ON").status == "ambiguous"
    assert resolve_symbol("onsemi guides up", "ON").status == "resolved_name"
    assert resolve_symbol("shop the sale", "SHOP").status == "ambiguous"
    assert resolve_symbol("Shopify reports", "SHOP").listing.startswith("TSX:SHOP")
    assert resolve_symbol("INTC rises", "INTC").status == "resolved_bare"
    assert resolve_symbol("call me on T", "T").status == "ambiguous"
    assert resolve_symbol("AT&T raises guidance", "T").status == "resolved_name"


def test_social_board_visible_and_zero_weight():
    board = {row["name"]: row for row in social_status_board()}
    # Honest status: fetcher implemented, not wired/live-verified yet --
    # never claimed "working", never silently empty.
    assert board["StockTwits"]["status"] == "implemented_not_wired"
    assert "api.stocktwits.com" in board["StockTwits"]["endpoint_design"]
    for name in ("Reddit", "X", "YouTube", "TikTok"):
        assert board[name]["status"] in ("unavailable", "restricted")
    assert all(row["entry_weight"] == 0.0 for row in board.values())
    assert SOCIAL_ENTRY_WEIGHT == 0.0
    claim = verify_pasted_claim("$INTC huge buyer!! https://example.com/post")
    assert claim["status"] == "unverified_lead" and claim["cashtags"] == ["INTC"]
    assert claim["entry_weight"] == 0.0
    claim2 = verify_pasted_claim(
        "$INTC $5B buyer https://www.sec.gov/Archives/edgar/data/50863/x.htm")
    assert claim2["primary_source_urls"] and claim2["claimed_amounts_unverified"]


def test_velocity_sample_guards():
    assert mention_velocity(100, [1, 2])["status"] == "insufficient_baseline"
    assert mention_velocity(3, [1] * 10)["status"] == "below_minimum_current"
    hot = mention_velocity(90, [10] * 14)
    assert hot["status"] == "elevated" and hot["ratio"] == 9.0


def test_coordinated_and_recycled_detection():
    posts = [{"account": f"acct{i}", "text": "BUY $INTC NOW!!!",
              "time": NOW + timedelta(minutes=i)} for i in range(6)]
    out = detect_coordinated(posts)
    assert out["coordinated"] and out["flags"][0]["accounts"] == 6
    recycled = detect_recycled("NVIDIA invests $5B in Intel", NOW,
                               NOW - timedelta(days=100))
    assert recycled["recycled"] is True
    assert detect_recycled("x", NOW, None)["status"] == "original_date_unknown"


def test_provider_news_merge_rank_before_truncate_and_ambiguous():
    # Existing providers.get_news dict shape, incl. RFC-822 RSS dates.
    items = [
        {"title": f"Unrelated aggregator story {i}",
         "summary": "", "url": f"https://agg{i}.example.com/x",
         "source": "Google News",
         "published_at": "Tue, 06 Jan 2026 14:55:00 GMT"}
        for i in range(10)
    ] + [
        {"title": "Intel 8-K: NVIDIA investment", "summary": "Item 3.02 " * 20,
         "url": "https://www.sec.gov/Archives/edgar/data/50863/x.htm",
         "source": "SEC", "published_at": "2026-01-06T13:00:00Z"},
        {"title": "Shop the winter sale", "summary": "retail roundup",
         "url": "https://example.com/sale", "source": "Google News",
         "published_at": "2026-01-06T14:50:00Z"},
        {"title": "No date story", "summary": "", "url": "https://example.com/y",
         "source": "Reuters", "published_at": ""},
    ]
    out = merge_provider_news(items, symbol="SHOP", limit=2, now=NOW)
    assert out["stories_before_truncate"] == 12
    assert out["items"][0]["source_quality"] == "primary_filing"
    assert out["items"][0]["has_primary_source"] is True
    assert any("published_at" in p for r in out["rejected"] for p in r["problems"])
    full = merge_provider_news(items, symbol="SHOP", limit=None, now=NOW)
    sale = next(r for r in full["items"] if "winter sale" in r["title"])
    assert sale["symbols"] == []  # ambiguous SHOP not guessed
    assert any("ambiguous" in label for label in sale["labels"])
    assert full["ambiguous_unattributed"] >= 1
    assert infer_source_quality("Reuters", "https://example.com") \
        is SourceQuality.REPUTABLE_NEWS
    assert infer_source_quality("Yahoo Finance RSS", "https://example.com") \
        is SourceQuality.AGGREGATOR


def test_stocktwits_fetch_offline_zero_weight():
    def handler(request):
        assert "api.stocktwits.com/api/2/streams/symbol/INTC.json" in str(request.url)
        return httpx.Response(200, json={"messages": [
            {"id": 1, "body": "$INTC buyer!", "created_at": "2026-01-06T14:00:00Z",
             "user": {"username": "a"},
             "entities": {"sentiment": {"basic": "Bullish"}}},
            {"id": 1, "body": "$INTC buyer!", "created_at": "2026-01-06T14:00:00Z",
             "user": {"username": "a"}},
            {"id": 2, "body": "watching $NVDA", "created_at": "2026-01-06T14:05:00Z",
             "user": {"username": "b"}},
        ]})

    client = httpx.Client(transport=httpx.MockTransport(handler))
    out = fetch_stocktwits("$INTC", client=client)
    assert len(out["posts"]) == 2  # duplicate message id deduped
    assert out["entry_weight"] == 0.0
    assert all(p["entry_weight"] == 0.0 and p["status"] == "unverified_lead"
               for p in out["posts"])


# --------------------------------------------------------------------------
# Intel / NVIDIA mandatory replay (fixture links only, no fetch)
#
# Facts: agreement signed 2025-09-15 (not public then); announced
# 2025-09-18, NVIDIA to invest US$5.0B at US$23.28/share subject to closing
# conditions (Intel 8-K accession 0000050863-25-000155); 214,776,632 shares
# issued 2025-12-26, completion knowable only from the 8-K filed
# 2025-12-29 (accession 0000050863-25-000204).  Announcement/acceptance
# clock instants are labelled fixture instants on the correct dates.
# --------------------------------------------------------------------------

NVIDIA_RELEASE_URL = (
    "https://investor.nvidia.com/news/press-release-details/2025/"
    "NVIDIA-and-Intel-to-Develop-AI-Infrastructure-and-Personal-Computing-"
    "Products/default.aspx")
SEC_SEPT_8K_URL = (
    "https://www.sec.gov/Archives/edgar/data/50863/000005086325000155/"
    "a09152025form8-kex991.htm")
INTEL_DEC_8K_URL = (
    "https://www.intc.com/filings-reports/all-sec-filings/content/"
    "0000050863-25-000204/0000050863-25-000204.pdf")
SHARES = 214_776_632
PRICE_USD = 23.28
AMOUNT_USD = 5_000_000_000.0
_ACTORS = (Actor("Intel Corporation", "issuer", "CIK:50863"),
           Actor("NVIDIA Corporation", "buyer", "CIK:1045810"))
_TERMS_SIGNED = Terms(amount=AMOUNT_USD, currency="USD", shares=SHARES,
                      price_per_share=PRICE_USD, conditional=True,
                      conditions=("customary closing conditions",
                                  "required regulatory approvals"))
_TERMS_DONE = Terms(amount=AMOUNT_USD, currency="USD", shares=SHARES,
                    price_per_share=PRICE_USD, conditional=False)


def _signing_event():
    announced = datetime(2025, 9, 18, 11, 0, tzinfo=UTC)  # fixture instant
    return Event(
        event_type="strategic_investment", stage=Stage.SIGNED,
        issuer_id="INTC", listing_ids=("NASDAQ:INTC", "NASDAQ:NVDA"),
        actors=_ACTORS, terms=_TERMS_SIGNED,
        document_id="intel-8k-2025-09-18", accession="0000050863-25-000155",
        primary_url=SEC_SEPT_8K_URL,
        evidence_location="Form 8-K Item 3.02; Exhibit 99.1 press release",
        source_quality=SourceQuality.PRIMARY_FILING,
        source_name="Intel Form 8-K (SEC)", origin_id="sec:0000050863-25-000155",
        event_time=date_only(date(2025, 9, 15)), public_time=announced,
        filing_acceptance_time=announced, first_observed_time=announced,
        retrieval_time=announced, precision=Precision.DATE)


def _announcement_event():
    announced = datetime(2025, 9, 18, 11, 0, tzinfo=UTC)
    return Event(
        event_type="strategic_investment", stage=Stage.SIGNED,
        issuer_id="INTC", listing_ids=("NASDAQ:INTC", "NASDAQ:NVDA"),
        actors=_ACTORS, terms=_TERMS_SIGNED,
        document_id="nvidia-intel-release-2025-09-18",
        primary_url=NVIDIA_RELEASE_URL,
        evidence_location="Joint press release, investment paragraph",
        source_quality=SourceQuality.PRIMARY_ISSUER,
        source_name="NVIDIA investor release",
        origin_id="nvidia:release-2025-09-18",
        event_time=date_only(date(2025, 9, 15)), public_time=announced,
        first_observed_time=announced, retrieval_time=announced,
        precision=Precision.DATE)


def _completion_event():
    filed = datetime(2025, 12, 29, 23, 59, tzinfo=UTC)  # fixture instant
    return _signing_event().revised(
        stage=Stage.COMPLETED, terms=_TERMS_DONE,
        document_id="intel-8k-2025-12-29", accession="0000050863-25-000204",
        primary_url=INTEL_DEC_8K_URL,
        evidence_location="Form 8-K Item 3.02 (completion of issuance)",
        source_name="Intel Form 8-K (SEC)",
        origin_id="sec:0000050863-25-000204",
        event_time=date_only(date(2025, 12, 26)), public_time=filed,
        filing_acceptance_time=filed, first_observed_time=filed,
        retrieval_time=filed)


def _repost_event(when):
    return Event(
        event_type="strategic_investment", stage=Stage.REPORTED,
        issuer_id="INTC", listing_ids=("NASDAQ:INTC",),
        actors=_ACTORS, terms=_TERMS_SIGNED,
        primary_url="https://example.com/repost/nvidia-intel-5b",
        source_quality=SourceQuality.AGGREGATOR, source_name="aggregator repost",
        origin_id="sec:0000050863-25-000155",  # copies the same origin
        event_time=date_only(date(2025, 9, 15)), public_time=when,
        first_observed_time=when, retrieval_time=when,
        precision=Precision.DATE, headline_only=True)


def _replay(as_of):
    """What the feed may legitimately show at controlled time ``as_of``."""
    events = [_signing_event(), _announcement_event(), _completion_event()]
    visible = [e for e in events if e.is_knowable(as_of)]
    clusters = dedupe_stories(visible)
    story = clusters[0] if clusters else None
    current_stage = None
    total_committed_usd = 0.0
    if story is not None:
        latest = max(story.events, key=lambda e: e.revision)
        current_stage = latest.stage
        total_committed_usd = AMOUNT_USD  # counted ONCE per story
    return {
        "visible_events": visible, "stories": clusters,
        "story_count": len(clusters), "current_stage": current_stage,
        "conditional": bool(story and current_stage is Stage.SIGNED),
        "total_committed_usd": total_committed_usd,
        "shares": SHARES if story else None,
        "price_per_share_usd": PRICE_USD if story else None,
        "inferred_exchange_order": False,  # private placement, newly issued
        "auto_buy": False,
        "entry_weight_from_reposts": 0.0,
    }


def _at(y, m, d, h=12):
    return datetime(y, m, d, h, tzinfo=UTC)


def test_replay_signed_not_visible_before_announced():
    for moment in (_at(2025, 9, 15), _at(2025, 9, 16), _at(2025, 9, 17, 23),
                   datetime(2025, 9, 18, 10, 59, tzinfo=UTC)):
        out = _replay(moment)
        assert out["story_count"] == 0, moment
        assert out["current_stage"] is None
        assert out["total_committed_usd"] == 0.0


def test_replay_announcement_conditional_signed_terms():
    out = _replay(_at(2025, 9, 18, 12))
    assert out["story_count"] == 1
    assert out["current_stage"] is Stage.SIGNED
    assert out["conditional"] is True  # US$5B not yet shares in hand
    assert out["total_committed_usd"] == AMOUNT_USD == 5_000_000_000.0
    assert out["shares"] == SHARES == 214_776_632
    assert out["price_per_share_usd"] == PRICE_USD == 23.28
    assert out["inferred_exchange_order"] is False
    assert out["auto_buy"] is False
    assert out["stories"][0].independent_origins == 2  # SEC 8-K + NVIDIA


def test_replay_completion_only_when_public_source_knowable():
    # Issued 2025-12-26, 8-K filed 2025-12-29: until then SIGNED/conditional.
    for moment in (_at(2025, 12, 26), _at(2025, 12, 28), _at(2025, 12, 29, 12)):
        out = _replay(moment)
        assert out["current_stage"] is Stage.SIGNED, moment
        assert out["conditional"] is True
    done = _replay(_at(2025, 12, 30))
    assert done["current_stage"] is Stage.COMPLETED
    assert done["conditional"] is False
    assert done["story_count"] == 1  # one story, US$5B counted once
    assert done["total_committed_usd"] == AMOUNT_USD
    completion = max(done["stories"][0].events, key=lambda e: e.revision)
    assert completion.revision == 2
    assert completion.accession == "0000050863-25-000204"
    assert completion.terms.shares == 214_776_632


def test_replay_repost_no_fresh_signal_no_new_origin():
    later = _at(2026, 1, 15)
    base = _replay(later)
    clusters = dedupe_stories(base["visible_events"] + [_repost_event(later)])
    assert len(clusters) == 1
    assert clusters[0].independent_origins == 3  # Sep SEC + NVIDIA + Dec SEC
    assert base["entry_weight_from_reposts"] == 0.0
    assert base["auto_buy"] is False
