from app.sentiment import keyword_sentiment


def n(t, pub=""):
    return {"title": t, "summary": "", "source": "x", "url": "u", "published_at": pub}


def test_no_news_is_unavailable_not_neutral():
    r = keyword_sentiment([])
    assert r["score"] is None and "Unavailable" in r["label"]


def test_positive_and_negative_headlines_and_tags():
    pos = keyword_sentiment([n("Analyst upgrades ACME after company beats earnings estimates"), n("ACME raises full-year guidance")])
    neg = keyword_sentiment([n("ACME faces class action lawsuit"), n("SEC investigation into ACME; CEO steps down"), n("Analyst downgrades ACME")])
    assert pos["score"] > 60 > 40 > neg["score"]
    assert {"earnings", "upgrade", "guidance"} <= set(pos["flags"])
    assert {"lawsuit", "regulatory", "management", "downgrade"} <= set(neg["flags"])
    assert neg["drivers"] and neg["drivers"][0]["impact"] < 0 and neg["drivers"][0]["matched"]


def test_old_news_is_discounted():
    fresh = keyword_sentiment([n("ACME upgrades guidance upgrade", "Tue, 08 Dec 2026 10:00:00 +0000")])
    from datetime import datetime, timezone, timedelta
    now = datetime.now(timezone.utc)
    recent = keyword_sentiment([n("Analyst upgrade", now.strftime("%a, %d %b %Y %H:%M:%S +0000")), n("Analyst downgrade", (now - timedelta(days=30)).strftime("%a, %d %b %Y %H:%M:%S +0000"))])
    assert recent["score"] > 50   # fresh upgrade outweighs month-old downgrade
