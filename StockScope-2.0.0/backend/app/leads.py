"""Early-leads layer (Daily Intelligence slice B, integrated): news + social.

Adapted from the slice-b overlay as ``app.leads``.  ``merge_provider_news``
is the adapter for the existing ``providers.ProviderHub.get_news`` dict
shape ({title, summary, url, source, published_at}); providers.py itself is
left untouched -- parent wiring swaps its headline-dedupe/truncate tail
for this merge (collecting more than ``limit`` per source first).

Hard rules encoded here:
* Merge/validate/group/rank happen BEFORE any truncation, and a primary
  source is the representative of its story -- it can never be hidden
  behind 40 aggregator copies or cut by a naive top-N on raw items.
* Ambiguous symbols (AI, ON, T, SHOP...) need a cashtag or company-name
  context; a bare English word is not a ticker mention.
* Social adapters without approved access are *visibly* unavailable --
  never silently empty (empty would read as "no interest").
* Social has ZERO entry weight.  It can surface a lead to verify against a
  primary source; it can never move a verdict by itself.
* Headline-only items are labelled and cannot confirm deal terms.
"""
from __future__ import annotations

import hashlib
import logging
import re
from urllib.parse import quote, urlparse

import httpx
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from .events import (SourceQuality, canonical_url, parse_datetime_utc,
                     validate_https_url)

SOCIAL_ENTRY_WEIGHT = 0.0

log = logging.getLogger("stockscope.leads")

__all__ = [
    "SOCIAL_ENTRY_WEIGHT", "AMBIGUOUS_SYMBOLS", "DEFAULT_ALIASES",
    "SymbolResolution", "resolve_symbol", "extract_cashtags",
    "NewsItem", "NewsStory", "merge_news", "infer_source_quality",
    "news_items_from_provider_dicts", "merge_provider_news",
    "SocialAdapter", "SOCIAL_ADAPTERS", "social_status_board",
    "fetch_stocktwits", "verify_pasted_claim", "mention_velocity",
    "detect_coordinated", "detect_recycled",
]

# --------------------------------------------------------------------------
# Symbol / alias resolution
# --------------------------------------------------------------------------

# Symbols that are also ordinary words / abbreviations.  Bare use is
# ambiguous; $CASHTAG or company-name context resolves them.
AMBIGUOUS_SYMBOLS = {"AI", "ON", "T", "SHOP", "ALL", "NOW", "IT", "GO",
                     "CAT", "KEY", "LOW", "ARE", "SO", "A", "C", "F"}

DEFAULT_ALIASES: dict[str, dict] = {
    "INTC": {"names": ["intel"], "listing": "NASDAQ:INTC"},
    "NVDA": {"names": ["nvidia"], "listing": "NASDAQ:NVDA"},
    "AI": {"names": ["c3.ai", "c3 ai"], "listing": "NYSE:AI"},
    "ON": {"names": ["onsemi", "on semiconductor"], "listing": "NASDAQ:ON"},
    "T": {"names": ["at&t", "at and t"], "listing": "NYSE:T"},
    "SHOP": {"names": ["shopify"], "listing": "TSX:SHOP / NASDAQ:SHOP"},
    "RY": {"names": ["royal bank"], "listing": "TSX:RY / NYSE:RY"},
}


@dataclass(frozen=True)
class SymbolResolution:
    symbol: str | None
    status: str          # resolved_cashtag / resolved_name / resolved_bare /
                         # ambiguous / unknown
    listing: str | None
    evidence: str


def resolve_symbol(text: str, symbol: str,
                   aliases: dict[str, dict] | None = None) -> SymbolResolution:
    aliases = aliases or DEFAULT_ALIASES
    symbol = symbol.upper().lstrip("$")
    info = aliases.get(symbol, {})
    listing = info.get("listing")
    if re.search(r"\$" + re.escape(symbol) + r"\b", text or "", re.I):
        return SymbolResolution(symbol, "resolved_cashtag", listing,
                                f"${symbol} cashtag present")
    low = (text or "").lower()
    for name in info.get("names", []):
        if name in low:
            return SymbolResolution(symbol, "resolved_name", listing,
                                    f"company name '{name}' present")
    if symbol in AMBIGUOUS_SYMBOLS:
        return SymbolResolution(None, "ambiguous", listing,
                                f"bare '{symbol}' is also an ordinary word; "
                                "needs cashtag or company-name context")
    if re.search(r"\b" + re.escape(symbol) + r"\b", text or ""):
        return SymbolResolution(symbol, "resolved_bare", listing,
                                f"bare ticker {symbol} (unambiguous symbol)")
    return SymbolResolution(None, "unknown", listing, "no mention found")


def extract_cashtags(text: str) -> list[str]:
    return sorted({m.upper() for m in re.findall(r"\$([A-Za-z]{1,5}(?:\.[A-Za-z])?)\b",
                                                 text or "")})


# --------------------------------------------------------------------------
# News merge / validate / group / rank (before truncate)
# --------------------------------------------------------------------------

@dataclass
class NewsItem:
    title: str
    url: str
    source_name: str
    published_time: datetime
    quality: SourceQuality = SourceQuality.UNKNOWN
    origin_id: str | None = None        # wire/origin identity
    symbols: tuple[str, ...] = ()
    body: str | None = None
    story_hint: str | None = None       # provider story id if any

    @property
    def headline_only(self) -> bool:
        return not (self.body and len(self.body.strip()) >= 80)

    def validate(self) -> list[str]:
        problems = []
        if not self.title or not self.title.strip():
            problems.append("missing title")
        try:
            validate_https_url(self.url)
        except ValueError as exc:
            problems.append(str(exc))
        if self.published_time is None or self.published_time.tzinfo is None:
            problems.append("published_time must be timezone-aware")
        return problems

    def group_key(self) -> tuple:
        if self.story_hint:
            return ("hint", self.story_hint)
        normalized = re.sub(r"[^a-z0-9 ]", "", self.title.lower())
        words = tuple(sorted(set(normalized.split()))[:12])
        return ("title", words, tuple(sorted(self.symbols)))


@dataclass
class NewsStory:
    key: tuple
    items: list[NewsItem]

    @property
    def independent_origins(self) -> int:
        return len({i.origin_id or canonical_url(i.url) or i.source_name
                    for i in self.items})

    @property
    def representative(self) -> NewsItem:
        """Primary source first, then earliest -- never an aggregator copy
        standing in front of the filing/release it copied."""
        return sorted(self.items,
                      key=lambda i: (i.quality.rank, i.published_time))[0]

    @property
    def has_primary(self) -> bool:
        return any(i.quality.is_primary for i in self.items)

    @property
    def headline_only(self) -> bool:
        return all(i.headline_only for i in self.items)

    @property
    def labels(self) -> tuple[str, ...]:
        out = []
        if self.headline_only:
            out.append("headline-only: terms unconfirmed")
        if not self.has_primary:
            out.append("no primary source yet")
        if self.independent_origins == 1 and len(self.items) > 1:
            out.append(f"{len(self.items)} copies, 1 independent origin")
        return tuple(out)

    def rank_score(self, now: datetime) -> tuple:
        """Sort key, best first: primary presence, independent origins,
        representative quality, recency."""
        age_hours = max(0.0, (now - self.representative.published_time)
                        .total_seconds() / 3600)
        return (0 if self.has_primary else 1,
                -self.independent_origins,
                self.representative.quality.rank,
                age_hours)

    def to_dict(self) -> dict:
        """JSON-safe story view; representative is the primary source when
        one exists, copies collapse into origin/copy counts + labels."""
        rep = self.representative
        return {
            "title": rep.title,
            "summary": rep.body or "",
            "url": rep.url,
            "source": rep.source_name,
            "published_at": rep.published_time.isoformat(),
            "source_quality": rep.quality.value,
            "has_primary_source": self.has_primary,
            "headline_only": self.headline_only,
            "independent_origins": self.independent_origins,
            "copy_count": len(self.items),
            "symbols": list(rep.symbols),
            "labels": list(self.labels),
            "sources": sorted({i.source_name for i in self.items}),
        }


def merge_news(items: list[NewsItem], *, now: datetime,
               limit: int | None = None) -> dict:
    """Validate -> group -> rank -> ONLY THEN truncate.  Invalid items are
    reported, not silently dropped."""
    valid, rejected = [], []
    for item in items:
        problems = item.validate()
        if problems:
            rejected.append({"title": item.title, "problems": problems})
        else:
            valid.append(item)
    # Union-find grouping: same story_hint, same canonical URL, or same
    # normalized-title key all join one story (transitively).
    parent = list(range(len(valid)))

    def find(i: int) -> int:
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    seen: dict[tuple, int] = {}
    for i, item in enumerate(valid):
        signals = [item.group_key()]
        url = canonical_url(item.url)
        if url:
            signals.append(("url", url))
        for signal in signals:
            if signal in seen:
                ri, rj = find(i), find(seen[signal])
                if ri != rj:
                    parent[max(ri, rj)] = min(ri, rj)
            else:
                seen[signal] = i
    grouped: dict[int, list[NewsItem]] = {}
    for i, item in enumerate(valid):
        grouped.setdefault(find(i), []).append(item)
    groups = {root: NewsStory(members[0].group_key(), members)
              for root, members in grouped.items()}
    stories = sorted(groups.values(), key=lambda s: s.rank_score(now))
    truncated = 0
    if limit is not None and len(stories) > limit:
        truncated = len(stories) - limit
        stories = stories[:limit]
    return {"stories": stories, "rejected": rejected,
            "input_items": len(items), "stories_before_truncate":
            len(groups), "truncated_stories": truncated}


# --------------------------------------------------------------------------
# Social adapter registry (status is part of the product surface)
# --------------------------------------------------------------------------

@dataclass(frozen=True)
class SocialAdapter:
    name: str
    status: str            # working / unavailable / restricted
    detail: str
    endpoint_design: str | None = None
    entry_weight: float = SOCIAL_ENTRY_WEIGHT


SOCIAL_ADAPTERS: dict[str, SocialAdapter] = {
    "stocktwits": SocialAdapter(
        "StockTwits", "implemented_not_wired",
        "public symbol-stream fetcher implemented (app.leads.fetch_stocktwits) "
        "but not yet wired into service/feed and not live-verified; "
        "cashtag-native; still zero entry weight",
        "GET https://api.stocktwits.com/api/2/streams/symbol/{symbol}.json "
        "(no key; cache + respect rate limits; parse cashtags, dedupe by "
        "message id, store origin=stocktwits)"),
    "reddit": SocialAdapter(
        "Reddit", "restricted",
        "requires approved API access/OAuth; not configured -- shown as "
        "unavailable, never as 'no discussion'"),
    "x": SocialAdapter(
        "X", "unavailable",
        "no approved access configured; paste-a-claim/URL verification is "
        "the supported path"),
    "youtube": SocialAdapter(
        "YouTube", "restricted",
        "requires API key/quota approval; not configured (free/no-key rule)"),
    "tiktok": SocialAdapter(
        "TikTok", "unavailable",
        "no approved research access; paste-a-claim/URL verification only"),
}


def social_status_board() -> list[dict]:
    """Visible status for every adapter, working or not."""
    return [{"name": a.name, "status": a.status, "detail": a.detail,
             "endpoint_design": a.endpoint_design,
             "entry_weight": a.entry_weight}
            for a in SOCIAL_ADAPTERS.values()]


def verify_pasted_claim(text: str, url: str | None = None) -> dict:
    """Ani pastes a social claim/URL: extract what's checkable and label it
    unverified until a primary source confirms it.  Never auto-trusts."""
    problems = []
    if url:
        try:
            validate_https_url(url)
        except ValueError as exc:
            problems.append(str(exc))
    urls = re.findall(r"https://[^\s)]+", text or "")
    all_urls = urls + ([url] if url else [])
    primary_urls = [u for u in all_urls
                    if infer_source_quality("", u).is_primary]
    # Claimed amounts are extracted as *claims to check*, never as terms.
    claimed_amounts = re.findall(
        r"\$\s?[\d,.]+\s?(?:billion|million|B|M)\b", text or "", re.I)
    return {
        "cashtags": extract_cashtags(text),
        "urls_in_text": urls,
        "provided_url": url,
        "primary_source_urls": primary_urls,
        "claimed_amounts_unverified": claimed_amounts,
        "problems": problems,
        "status": "unverified_lead",
        "entry_weight": SOCIAL_ENTRY_WEIGHT,
        "next_step": "verify against primary filing/issuer release before "
                     "any paper-trade consideration",
    }


# --------------------------------------------------------------------------
# Mention velocity, coordination / recycling
# --------------------------------------------------------------------------

def mention_velocity(current_count: int, baseline_counts: list[int], *,
                     min_baseline_samples: int = 7,
                     min_current: int = 10) -> dict:
    """Velocity vs baseline with sample guards: thin data says so instead
    of printing a scary multiple off 2 mentions."""
    if len(baseline_counts) < min_baseline_samples:
        return {"status": "insufficient_baseline",
                "samples": len(baseline_counts),
                "required": min_baseline_samples, "ratio": None,
                "entry_weight": SOCIAL_ENTRY_WEIGHT}
    baseline = sum(baseline_counts) / len(baseline_counts)
    if current_count < min_current:
        return {"status": "below_minimum_current", "current": current_count,
                "baseline_mean": baseline, "ratio": None,
                "entry_weight": SOCIAL_ENTRY_WEIGHT}
    if baseline <= 0:
        return {"status": "zero_baseline", "current": current_count,
                "baseline_mean": baseline, "ratio": None,
                "entry_weight": SOCIAL_ENTRY_WEIGHT}
    ratio = current_count / baseline
    return {"status": "elevated" if ratio >= 3 else
            "above_baseline" if ratio >= 1.5 else "normal",
            "current": current_count, "baseline_mean": baseline,
            "ratio": round(ratio, 2), "samples": len(baseline_counts),
            "entry_weight": SOCIAL_ENTRY_WEIGHT}


def _text_hash(text: str) -> str:
    normalized = re.sub(r"[^a-z0-9 ]", "", (text or "").lower())
    normalized = re.sub(r"\s+", " ", normalized).strip()
    return hashlib.sha256(normalized.encode()).hexdigest()[:16]


def detect_coordinated(posts: list[dict], *, window: timedelta = timedelta(minutes=30),
                       min_accounts: int = 5) -> dict:
    """posts: {account, text, time}.  Same normalized text from many
    accounts inside a short window = coordinated/recycled flag."""
    by_hash: dict[str, list[dict]] = {}
    for p in posts:
        by_hash.setdefault(_text_hash(p.get("text", "")), []).append(p)
    flags = []
    for h, group in by_hash.items():
        accounts = {p.get("account") for p in group}
        times = sorted(p["time"] for p in group if p.get("time"))
        span = (times[-1] - times[0]) if len(times) >= 2 else timedelta(0)
        if len(accounts) >= min_accounts and span <= window:
            flags.append({"text_hash": h, "accounts": len(accounts),
                          "posts": len(group),
                          "span_minutes": span.total_seconds() / 60})
    return {"coordinated": bool(flags), "flags": flags,
            "entry_weight": SOCIAL_ENTRY_WEIGHT,
            "note": "flagged clusters are discounted to zero and labelled; "
                    "they never count as independent confirmation"}


def detect_recycled(headline: str, claimed_time: datetime,
                    original_time: datetime | None, *,
                    max_age: timedelta = timedelta(days=2)) -> dict:
    """An old headline recirculating as if fresh."""
    if original_time is None:
        return {"recycled": None, "status": "original_date_unknown",
                "headline": headline}
    age = claimed_time - original_time
    return {"recycled": age > max_age, "age_days": age.total_seconds() / 86400,
            "status": "recycled_old_headline" if age > max_age else "fresh",
            "headline": headline, "entry_weight": SOCIAL_ENTRY_WEIGHT}


# --------------------------------------------------------------------------
# Adapter for the existing providers.get_news dict shape
#
# WIRING POINT (parent, providers.py untouched by slice B): in
# ProviderHub.get_news, collect MORE than `limit` per source (today each
# source is truncated to `limit` and the tail dedupes by headline then
# truncates -- a primary source can be cut before ranking ever sees it),
# then replace that tail with:
#     merged = merge_provider_news(items, symbol=symbol, limit=limit)
#     result = merged["items"]            # ranked story dicts
#     cache_set(cache_key, {"items": result, "sources": ...}, 20*60)
# Story dicts keep title/summary/url/source/published_at so existing
# sentiment/service consumers keep working, plus quality/origin/labels.
# --------------------------------------------------------------------------

_REPUTABLE = ("reuters", "associated press", "ap news", "bloomberg",
              "wall street journal", "financial times", "cnbc", "barron")
_AGGREGATORS = ("yahoo finance", "google news", "msn", "aol", "seeking alpha",
                "benzinga", "marketwatch aggregator", "stocktwits")


def infer_source_quality(source_name: str, url: str) -> SourceQuality:
    """Conservative quality from source name / host.  Unknown stays
    UNKNOWN -- never upgraded on a guess; only sec.gov (and SEDAR+/SEDI
    hosts) count as primary filings from a bare news dict."""
    host = (urlparse(url or "").hostname or "").lower()
    if host.endswith("sec.gov") or host.endswith("sedarplus.ca") \
            or host.endswith("sedi.ca"):
        return SourceQuality.PRIMARY_FILING
    name = (source_name or "").lower()
    if any(token in name for token in _REPUTABLE):
        return SourceQuality.REPUTABLE_NEWS
    if any(token in name for token in _AGGREGATORS) or "finance.yahoo" in host \
            or "news.google" in host:
        return SourceQuality.AGGREGATOR
    if host.startswith("investor.") or host.startswith("ir."):
        return SourceQuality.PRIMARY_ISSUER
    return SourceQuality.UNKNOWN


def news_items_from_provider_dicts(items: list[dict], *, symbol: str | None = None,
                                   now: datetime | None = None) -> tuple[list[NewsItem], list[dict]]:
    """Convert {title, summary, url, source, published_at} dicts to
    NewsItems.  Unparseable/missing times and invalid URLs are reported in
    the rejected list with reasons -- never silently dropped, never
    stamped 'now'.  For ambiguous symbols (SHOP/AI/ON/T...) the symbol is
    only attributed when cashtag/company-name context resolves it;
    otherwise the item is kept, unattributed, and labelled downstream."""
    now = now or datetime.now(timezone.utc)
    converted: list[NewsItem] = []
    rejected: list[dict] = []
    for raw in items or []:
        title = str(raw.get("title") or "").strip()
        url = str(raw.get("url") or "").strip()
        source = str(raw.get("source") or "unknown").strip() or "unknown"
        published = parse_datetime_utc(raw.get("published_at"))
        problems = []
        if not title:
            problems.append("missing title")
        try:
            validate_https_url(url)
        except ValueError as exc:
            problems.append(str(exc))
        if published is None:
            problems.append("published_at missing/unparseable (unknown time, not 'now')")
        if problems:
            rejected.append({"title": title, "url": url, "source": source,
                             "problems": problems})
            continue
        summary = str(raw.get("summary") or "")
        symbols: tuple[str, ...] = ()
        if symbol:
            resolution = resolve_symbol(f"{title} {summary}", symbol)
            if resolution.symbol:
                symbols = (resolution.symbol,)
            elif symbol.upper().lstrip("$") not in AMBIGUOUS_SYMBOLS:
                # Provider queried this exact unambiguous symbol; keep the
                # attribution but the headline need not repeat the ticker.
                symbols = (symbol.upper().lstrip("$"),)
            # Ambiguous + unresolved: symbols stays () -- not guessed.
        converted.append(NewsItem(
            title=title, url=url, source_name=source,
            published_time=published,
            quality=infer_source_quality(source, url),
            # True origin is the publisher/wire named by the provider
            # (Google News RSS carries the publisher title); aggregator
            # copies of one wire story share that origin name.
            origin_id=f"publisher:{source.lower()}",
            symbols=symbols, body=summary or None,
            story_hint=raw.get("story_hint") or raw.get("story_id")))
    return converted, rejected


def merge_provider_news(items: list[dict], *, symbol: str | None = None,
                        limit: int | None = 12,
                        now: datetime | None = None) -> dict:
    """Rank-before-truncate merge for provider news dicts.

    Returns {"items": [story dicts, best first, truncated to limit only
    AFTER grouping/ranking], "rejected": [...], "input_items": n,
    "stories_before_truncate": n, "truncated_stories": n,
    "ambiguous_unattributed": n}."""
    now = now or datetime.now(timezone.utc)
    converted, rejected = news_items_from_provider_dicts(items, symbol=symbol, now=now)
    merged = merge_news(converted, now=now, limit=limit)
    stories = []
    ambiguous = 0
    for story in merged["stories"]:
        row = story.to_dict()
        if symbol and symbol.upper().lstrip("$") in AMBIGUOUS_SYMBOLS \
                and not row["symbols"]:
            row["labels"] = row["labels"] + [
                f"ambiguous symbol {symbol.upper()} unconfirmed in text; "
                "not attributed"]
            ambiguous += 1
        stories.append(row)
    return {
        "items": stories,
        "rejected": rejected + merged["rejected"],
        "input_items": len(items or []),
        "stories_before_truncate": merged["stories_before_truncate"],
        "truncated_stories": merged["truncated_stories"],
        "ambiguous_unattributed": ambiguous,
    }


# --------------------------------------------------------------------------
# StockTwits public stream (implemented; not yet wired into service)
# --------------------------------------------------------------------------

def fetch_stocktwits(symbol: str, *, limit: int = 30,
                     client: httpx.Client | None = None) -> dict:
    """Fetch the public StockTwits symbol stream (no key).

    Lead generation ONLY: every post carries entry_weight 0.0 and
    status unverified_lead.  ``client`` is injectable for offline tests.
    Raises httpx errors on transport/HTTP failure -- the caller must
    surface 'unavailable', never render failure as 'no discussion'."""
    clean = re.sub(r"[^A-Za-z0-9.\-]", "", str(symbol or "").upper().lstrip("$"))
    if not clean:
        raise ValueError("symbol required")
    url = f"https://api.stocktwits.com/api/2/streams/symbol/{quote(clean)}.json"
    own_client = client is None
    client = client or httpx.Client(timeout=15.0, follow_redirects=True)
    try:
        response = client.get(url, headers={
            "User-Agent": "StockScope research app "
                          "(https://github.com/Ani2213-max/StockScope-2.0.0)",
            "Accept": "application/json"})
        response.raise_for_status()
        payload = response.json()
    finally:
        if own_client:
            client.close()
    posts = []
    seen_ids: set = set()
    for message in (payload.get("messages") or [])[:limit]:
        message_id = message.get("id")
        if message_id in seen_ids:
            continue
        seen_ids.add(message_id)
        body = str(message.get("body") or "")
        created = parse_datetime_utc(message.get("created_at"))
        posts.append({
            "id": message_id,
            "account": (message.get("user") or {}).get("username"),
            "text": body,
            "time": created.isoformat() if created else None,
            "cashtags": extract_cashtags(body),
            "sentiment": ((message.get("entities") or {}).get("sentiment") or {}).get("basic"),
            "origin_id": "stocktwits",
            "status": "unverified_lead",
            "entry_weight": SOCIAL_ENTRY_WEIGHT,
        })
    return {"symbol": clean, "source": "StockTwits", "posts": posts,
            "entry_weight": SOCIAL_ENTRY_WEIGHT,
            "caveat": "social lead only; verify against a primary source; "
                      "zero entry weight"}
