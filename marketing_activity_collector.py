#!/usr/bin/env python3
"""Public first-party marketing activity discoveries for V93.

Collects visible named links from official site news/event/press pages. These
are source discoveries, not inferred strategies, social media monitoring or
evidence of when an activity occurred. First-seen dates are collection dates.
"""
from __future__ import annotations

import concurrent.futures
import hashlib
import html
import json
import re
from datetime import datetime, timezone, timedelta
from html.parser import HTMLParser
from email.utils import parsedate_to_datetime
from pathlib import Path
from urllib.parse import urljoin, urlsplit, unquote
from urllib.request import Request
from coverage_extensions import urlopen
from uk_context import fetch_article_evidence, extract_blocks, uk_activity_evidence
from monitoring_dates import RETENTION_DAYS, retain_record
from official_films import scan as scan_official_films
from project_years import qualify_project
from content_coverage import extra_sources, sitemap_links, track_listing, connect_launches
from asset_discovery import discover_assets, card_links
from coverage_extensions import additional, names, press

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "docs" / "marketing-activity.json"
CONFIG = ROOT / "activity_sources.json"
HEADERS = {
    "User-Agent": "Mozilla/5.0 (compatible; iGuzziniUK-PublicResearch/1.0)",
    "Accept": "text/html,application/xhtml+xml",
}
SKIP = re.compile(
    r"^(?:home|news|press|events?|view|discover|read more|find out more|"
    r"learn more|more|details?|next|previous|back|downloads?|"
    r"en|english|see all|load more|overview|products|projects|"
    r"contact|about|subscribe|privacy|cookie|sign in|search)$", re.I,
)
UK = re.compile(r"\b(?:UK|United Kingdom|London|British|Britain|England|"
                r"Scotland|Wales|Birmingham|Manchester|Liverpool|Oxford|"
                r"Clerkenwell|Glasgow|Leeds|Bristol|Surrey)\b", re.I)
PATTERNS = {
    "Events": r"\bevents?\b|exhib|conference|festival|design week|"
              r"architect.?work|clerkenwell|light\s?[-]?\s?(?:20)?\d{2}|workshop|cpd|"
              r"pavilion|networking|webinar",
    "Content": r"case stud|/projects/|/references/|/cs/|brochure|catalog|lookbook|"
               r"white\s?paper|research report|technical guide|application guide|"
               r"project film|brand film|educational materials|cpd resources|campaign assets",
}


class Links(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.active = None
        self.links = []

    def handle_starttag(self, tag, attrs):
        if tag == "a" and self.active is None:
            properties = dict(attrs)
            self.active = {"href": properties.get("href", ""), "text": []}
        elif tag == "img" and self.active is not None:
            pass

    def handle_data(self, data):
        if self.active is not None:
            self.active["text"].append(data)

    def handle_endtag(self, tag):
        if tag == "a" and self.active is not None:
            self.links.append((
                self.active["href"],
                " ".join(" ".join(self.active["text"]).split())
            ))
            self.active = None


def good_link(link, source):
    host = (urlsplit(link).hostname or "").lower()
    allowed = source["domain"].lower()
    return (
        link.startswith("https://")
        and (host == allowed or host.endswith("." + allowed))
        and len(urlsplit(link).path) > 12
        and any(part in urlsplit(link).path.lower() for part in source["paths"])
        and not re.search(r"\.(?:pdf|zip|docx|xlsx|jpg|jpeg|webp|png)$", link, re.I)
    )


def categories(title, link):
    combined = title + " " + urlsplit(link).path.replace("-", " ")
    found = [kind for kind, pattern in PATTERNS.items() if re.search(pattern, combined, re.I)]
    # Labels are discovery candidates, not scoring or participation decisions.
    return ["Website"] + found


EXCLUDED_WORDS = {
    "iguzzini", "erco", "fagerhult", "zumtobel", "xal", "trilux",
    "deltalight", "delta", "light", "news", "event", "events",
    "press", "release", "company", "insights", "about", "more",
    "from", "this", "that", "with", "find", "read", "view", "the",
    "and", "new", "for",
}


def clean_title(title):
    title = re.sub(r"^(?:Press Release|Insights|Inspirations|General|Events)\s+", "", title, flags=re.I)
    title = re.sub(r"^Find out more\s*about\s*", "", title, flags=re.I)
    title = re.sub(r"^Top stories\s+", "", title, flags=re.I)
    title = re.sub(r"\s+Read More(?:\s.*)?$", "", title, flags=re.I)
    title = re.sub(r"\s+\d{1,2}[. ]\s*(?:January|February|March|April|May|June|July|August|September|October|November|December)\s+\d{4}.*$", "", title, flags=re.I)
    title = re.sub(r"\s+\d{1,2}\s+(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sept?|Oct|Nov|Dec)\s+\d{4}\s*\|\s*NEWS ARTICLE.*$", "", title, flags=re.I)
    return title.strip(" .|-")[:160]


def listing_publication_date(label):
    # Dates on official listing cards, not dates guessed from URL paths.
    pattern = r"\b(\d{1,2})[.\s]+(January|February|March|April|May|June|July|August|September|October|November|December|Jan|Feb|Mar|Apr|Jun|Jul|Aug|Sep|Sept|Oct|Nov|Dec)[.,\s]+(20\d{2})\b"
    match = re.search(pattern, label, re.I)
    if not match:
        return None
    months = dict(jan=1,feb=2,mar=3,apr=4,may=5,jun=6,jul=7,aug=8,sep=9,oct=10,nov=11,dec=12)
    try:
        return datetime(int(match[3]), months[match[2][:3].lower()], int(match[1])).date().isoformat()
    except (ValueError, TypeError):
        return None


def matching_title_and_url(title, link):
    # Avoid headline/link mismatches caused by nested anchors or site menus.
    slug = unquote(urlsplit(link).path).strip("/").split("/")[-1]
    words = lambda t: {w for w in re.findall(r"[a-z0-9]{4,}", t.lower()) if w not in EXCLUDED_WORDS and not re.fullmatch(r"20\d{2}", w)}
    title_words, slug_words = words(title), words(slug)
    if title_words and slug_words and not title_words.intersection(slug_words):
        return False
    # A year in a URL or headline is not a verified publication date.
    # The Hub applies rolling eligibility to actual dates, not archive labels.
    return True


def project_detail(link, source, title):
    """Constrain portfolio candidates to individual project links, not index/filter pages."""
    path = unquote(urlsplit(link).path).lower()
    if not re.fullmatch(source["project_path"], path, re.I):
        return False
    slug = path.rstrip("/").split("/")[-1]
    if re.search(r"^(?:all[-_]|overview(?:[-_]|$)|index(?:[-_]|$)|list(?:[-_]|$))|(?:projects-listing|reference-list|search-results)$", slug):
        return False
    # A manufacturer's own showroom belongs to Website, not a client case study.
    if "showroom" in slug or re.search(r"\bshowroom\b", title, re.I):
        name = re.sub(r"[^a-z0-9]", "", source["brand"].lower())
        identity = re.sub(r"[^a-z0-9]", "", slug + title.lower())
        if name in identity:
            return False
    return True


def extract(page, source, day):
    parser = Links()
    parser.feed(page)
    return extract_links(parser.links, source, day)


def extract_links(links, source, day):
    best = {}
    portfolio = bool(source.get("project_path"))
    for href, label in links:
        title = html.unescape(re.sub(r"\s+", " ", label)).strip()
        if portfolio:
            # Portfolio cards often contain short project names or long credit lists.
            title = re.split(r"\b(?:Architect|Lighting designer|Photographer)\s*:", title, maxsplit=1, flags=re.I)[0].strip()
        if not (4 if portfolio else 17) <= len(title) <= (500 if portfolio else 200) or SKIP.fullmatch(title):
            continue
        target = urljoin(source["url"], href).split("#", 1)[0]
        if portfolio:
            target = target.split("?", 1)[0]
            if not project_detail(target, source, title):
                continue
        if not good_link(target, source):
            continue
        title = clean_title(title)
        if not (4 if portfolio else 15) <= len(title) <= 160 or not matching_title_and_url(title, target):
            continue
        if re.search(r"\bpatent proceedings\b", title, re.I):
            continue
        if re.search(r"\b(privacy|cookies|careers?|login|imprint|"
                     r"terms and conditions|all news|product overview)\b", title, re.I):
            continue
        # Portfolio cards may carry completion years or event dates, never assume
        # these are publication dates. Only individual-page publication metadata
        # may populate published_at for portfolio discoveries.
        published = None if portfolio else listing_publication_date(label)
        labels = ["Content"] if portfolio else categories(title, target)
        key = hashlib.sha256((source["brand"] + "|" + target).encode()).hexdigest()[:20]
        item = {
            "id": key,
            "brand": source["brand"],
            "title": title,
            "summary": "",
            "category": labels[0],
            "categories": labels,
            "discovery_kind": "project_portfolio" if portfolio else "news_listing",
            "source_url": target,
            "source_name": source["name"],
            "source_type": "official_website",
            "scope": "UK mentioned" if UK.search(title) else source["scope"],
            "first_seen": day,
            "published_at": published,
            "date_type": "published" if published else "first_seen",
            "publication_date_source": "official_listing_date" if published else None,
            "review_status": "source_discovery",
        }
        old = best.get(key)
        if not old or len(title) > len(old["title"]):
            best[key] = item
    return list(best.values())


def trade_press_rows(posts, source, day, audit=None):
    """Independent UK coverage is a dated review lead, not a first-party claim."""
    brand = source["brand"]
    named = re.compile(r"\b" + "(?:" + "|".join(map(re.escape,names(brand))) + r")\b", re.I)
    cutoff = (datetime.fromisoformat(day).date() - timedelta(days=RETENTION_DAYS)).isoformat()
    rows = []
    for post in posts:
        link = post["link"]
        title = html.unescape(post["title"]["rendered"])
        published = datetime.fromisoformat(post["date_gmt"]).date().isoformat()
        if not good_link(link, {**source,"domain":source["domain"].removeprefix("www.")}) or not cutoff <= published <= day:
            continue
        article = "<article>" + post["content"]["rendered"] + "</article>"
        blocks = extract_blocks(article,limit=None)
        if blocks and audit is not None:
            audit["readable"] = audit.get("readable",0)+1
        # A search hit alone can be a substring, metadata or an unrelated mention.
        for i, block in enumerate(blocks):
            if not (named.search(title) or named.search(block)):
                continue
            context = " ".join(blocks[max(0, i-1):i+2])
            local = "<article><p>" + html.escape(title + ". " + context) + "</p></article>"
            proof = uk_activity_evidence(local, title, link, day)
            if proof:
                rows.append({
                    "id": hashlib.sha256((brand + "|" + link).encode()).hexdigest()[:20],
                    "brand": brand, "title": title, "summary": proof["quote"],
                    "category": "Trade press", "categories": ["Trade press"],
                    "discovery_kind": "trade_press", "source_type": "trade_press",
                    "source_url": link, "source_name": source["name"], "scope": source["scope"],
                    "first_seen": day, "published_at": published, "date_type": "published",
                    "publication_date_source": "publisher_article_date", "review_status": "needs_review",
                })
                break
    return rows


def fetch_source(source, day):
    try:
        structured = source.get("list_format")
        if structured == "sitemap":
            rows = extract_links(sitemap_links(source, HEADERS, day), source, day)
            for item in rows:
                item["discovery_kind"] = "sitemap"
            return source, rows, dict(brand=source["brand"], name=source["name"], url=source["url"], status="ok", items_found=len(rows), asset_candidates_found=0,
                resolved_url=source.get("resolved_url"), partial=bool(source.get("partial")))
        if structured == "trade_press":
            rows, summary = press(source,day,HEADERS,trade_press_rows)
            return source, rows, dict(brand=source["brand"], name=source["name"], url=source["url"],
                status="ok",items_found=len(rows),asset_candidates_found=0,**summary)
        req = Request(source.get("listing_feed", source["url"]), headers=HEADERS)
        with urlopen(req, timeout=15) as response:
            ctype = response.headers.get("Content-Type", "").lower()
            if not structured and "html" not in ctype:
                raise ValueError("Expected an HTML listing")
            raw = response.read(1_200_000)
        publication_dates = {}
        if structured:
            items = json.loads(raw)
            if not isinstance(items, list):
                raise ValueError("Expected a list of project cards")
            links = []
            for item in items:
                if structured == "phos":
                    links.append((item["URL"], item["PageTitle"]))
                else:
                    title = item["title"]
                    if "Country/United Kingdom" in item.get("tags", []):
                        title += ", United Kingdom"
                    links.append((item["link"], title))
                    try:
                        publication_dates[item["link"]] = parsedate_to_datetime(item["publishedDate"]).date().isoformat()
                    except (KeyError, ValueError, TypeError, OverflowError):
                        pass
        else:
            parser = Links()
            page = raw.decode("utf-8", "replace")
            parser.feed(page)
            links = parser.links
        extra = [] if structured else card_links(page)
        candidates = discover_assets(extra + links, source, day)
        if not structured and not source.get("project_path") and source["brand"] in {"Dextra","Formation","Signify","Delta Light"}:
            # Card descriptions aid discovery only. Never treat surrounding dates as publication dates.
            existing = {urljoin(source["url"],h) for h,t in links if h and len(t)>=17}
            links = links + [(h,t) for h,t in extra
                             if h and not h.startswith("#") and urljoin(source["url"],h) not in existing and not listing_publication_date(t)]
            if source["brand"] in {"Dextra","Formation"} and source["url"].endswith(("/news/","/latest-news/")):
                source = dict(source, paths=["/latest-news/","/news/","/insights/","/blog/","/articles/"])
        discovered = [] if source.get("asset_only") else extract_links(links, source, day)
        for row in discovered:
            publication = publication_dates.get(row["source_url"])
            if publication and publication <= day:
                row.update(published_at=publication, date_type="published",
                           publication_date_source="official_portfolio_publication_field")
        if source.get("project_path"):
            # Prioritise explicitly UK-labelled candidates within the bounded scan.
            # This changes inspection priority only, not eligibility.
            discovered.sort(key=lambda row: not bool(UK.search(row["title"])))
        return source, discovered[:85], {
            "brand": source["brand"], "name": source["name"],
            "url": source["url"], "status": "ok",
            "items_found": len(discovered),
            **({"project_portfolio": True} if source.get("project_path") else {}),
            "asset_candidates_found": len(candidates),
            "_asset_candidates": candidates[:85],
        }
    except Exception as exc:
        return source, [], {
            **({"resolved_url":source["remembered"]} if source.get("remembered") else {}),
            "brand": source["brand"], "name": source["name"],
            "url": source["url"], "status": "unavailable",
            "detail": type(exc).__name__ + ": " + str(exc)[:110],
        }


def record_source_health(payload, previous):
    """Persist successful scan times even across consecutive outages."""
    for current, prior, fields in (
        (payload["source_status"], previous.get("source_status", []), ("brand", "url", "name")),
        (payload["official_video"]["channels"], previous.get("official_video", {}).get("channels", []),
         ("brand", "platform", "owner")),
    ):
        def identity(row):
            return tuple(row.get(field) for field in fields)
        history = {identity(row): row for row in prior}
        for row in current:
            if row["status"] == "no_verified_channel":
                continue
            old = history.get(identity(row), {})
            if row["status"] == "ok":
                row["last_success_at"] = payload["generated_at"]
            else:
                row["last_success_at"] = (previous.get("generated_at") if old.get("status") == "ok"
                                          else old.get("last_success_at"))
                row["unavailable_since"] = old.get("unavailable_since") or payload["generated_at"]


def main():
    day = datetime.now(timezone.utc).date().isoformat()
    sources = json.loads(CONFIG.read_text(encoding="utf-8"))["sources"]
    sources += list(extra_sources(sources))
    sources += list(additional(sources))
    old = {}
    previous_payload = {}
    previous_assets = {}
    if OUT.exists():
        try:
            previous_payload = json.loads(OUT.read_text(encoding="utf-8"))
            old = {r["id"]: r for r in previous_payload.get("records", [])}
            previous_assets = {r["id"]: r for r in previous_payload.get("asset_candidates", [])}
        except (ValueError, KeyError):
            old = {}
    remembered = {s["brand"]:s["resolved_url"] for s in previous_payload.get("source_status",[]) if s.get("resolved_url")}
    for source in sources:
        if source.get("list_format") == "sitemap":
            source["remembered"] = remembered.get(source["brand"])
    status = []
    seen = set()
    counts = {"checked_sources": 0, "unavailable_sources": 0, "newly_seen": 0}
    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
        results = list(pool.map(lambda src: fetch_source(src, day), sources))
    prior = {(r["brand"],r["url"]):r for r in previous_payload.get("source_status", [])}
    for src, discovered, health in results:
        track_listing(src, discovered, health, prior.get((src["brand"],src["url"]),{}), day, old)
        for candidate in health.pop("_asset_candidates", []):
            previous_assets.setdefault(candidate["id"], candidate)
        status.append(health)
        counts["checked_sources" if health["status"] == "ok" else "unavailable_sources"] += 1
        for item in discovered:
            ident = item["id"]
            if src.get("secondary") and ident in seen:
                continue
            if src.get("list_format")=="sitemap" and ident in old:
                continue
            seen.add(ident)
            if ident not in old:
                old[ident] = item
                counts["newly_seen"] += 1
            else:
                previous = old[ident]
                previous["title"] = item["title"]
                previous["categories"] = item["categories"]
                previous["category"] = item["category"]
                previous["scope"] = item["scope"]
                if item.get("discovery_kind") == "project_portfolio":
                    previous["discovery_kind"] = "project_portfolio"
                elif previous.get("discovery_kind") == "sitemap":
                    previous["discovery_kind"] = item["discovery_kind"]
                    previous["source_name"] = item["source_name"]
                if item.get("published_at") and not previous.get("published_at"):
                    previous["published_at"] = item["published_at"]
                    previous["date_type"] = "published"
                    previous["publication_date_source"] = item["publication_date_source"]
    # Inspect one unverified HTML resource per brand per run. Never promote it to a scored record.
    from monitoring_dates import publication_metadata
    for brand in sorted({a["brand"] for a in previous_assets.values()}):
        pending = [a for a in previous_assets.values() if a["brand"]==brand and a.get("asset_format")=="html"
                   and not a.get("reported_publication") and a.get("listing_url") in {s["url"] for s in sources if s["brand"]==brand}]
        if not pending:
            continue
        item = min(pending,key=lambda a:a.get("metadata_checked",""))
        item["metadata_checked"] = day
        try:
            link = item["source_url"]
            u = urlsplit(link)
            if u.scheme != "https" or u.username or not any(s["brand"]==brand and (u.hostname==s["domain"] or u.hostname.endswith("."+s["domain"])) for s in sources):
                continue
            with urlopen(Request(link,headers=HEADERS),timeout=5) as res:
                if urlsplit(res.url).hostname == u.hostname and "html" in res.headers.get("Content-Type",""):
                    stamp, kind = publication_metadata(res.read(600000).decode("utf8","replace"))
                    if stamp and stamp <= day:
                        item.update(reported_publication=stamp, metadata_source=kind)
        except Exception:
            continue
    # Keep at least the full scoring horizon, plus a buffer for leap years.
    cutoff = (datetime.now(timezone.utc).date() - timedelta(days=RETENTION_DAYS)).isoformat()
    kept = [r for r in old.values() if retain_record(r, cutoff)]
    # Migrate retained discoveries as well as newly fetched links.
    for row in kept:
        if row.get("source_type") == "trade_press":
            continue
        labels = (["Content"] if row.get("discovery_kind") == "project_portfolio"
                  else categories(row.get("title", ""), row.get("source_url", "")))
        if row.get("origin") == "editorial_seed":
            labels = list(dict.fromkeys(labels + [x for x in row.get("categories", []) if x in {"Website", "Content", "Events", "Social Media"}]))
        row["categories"] = labels
        row["category"] = labels[0]
    # Collapse duplicates when an editorially checked record and a scraped link share a URL.
    preferred = {}
    for row in kept:
        identity = (row["brand"], row["source_url"].rstrip("/").lower())
        previous = preferred.get(identity)
        if not previous or (row.get("origin") == "editorial_seed" and previous.get("origin") != "editorial_seed"):
            preferred[identity] = row
    kept = list(preferred.values())
    # Read the *individual official article page* for UK place/context evidence.
    # Checking source locale, the page URL and boilerplate is insufficient.
    # Use a bounded, fair sample per brand so no competitor monopolises the scan.
    allowed_domains = {}
    for source in sources:
        if source.get("list_format") == "trade_press":
            continue
        allowed_domains.setdefault(source["brand"], set()).add(source["domain"])
    allowed_domains.setdefault("ERCO", set()).add("erco.com")
    selected = []
    for brand in sorted(allowed_domains):
        brand_rows = [row for row in kept if row["brand"] == brand and row.get("source_type") != "trade_press"]
        # Rotate the bounded sample so older discoveries are not starved.
        # Empty timestamps (never checked) sort before previous checks.
        brand_rows.sort(key=lambda row: (str(row.get("uk_context_checked_at") or ""),
                        not bool(UK.search(row.get("title", "")))))
        primary = [r for r in brand_rows if r.get("discovery_kind") != "sitemap"]
        secondary = [r for r in brand_rows if r.get("discovery_kind") == "sitemap"]
        selected.extend(primary[:18])
        selected.extend(secondary[:6])
    reviewed = {"articles_checked": 0, "uk_context_found": 0,
                "no_uk_context": 0, "articles_unavailable": 0}
    checked_at = datetime.now(timezone.utc).isoformat()
    def inspect(row):
        proof, state = fetch_article_evidence(row, allowed_domains, checked_at, timeout=11)
        return row, proof, state
    with concurrent.futures.ThreadPoolExecutor(max_workers=5) as pool:
        scans = list(pool.map(inspect, selected))
    for row, proof, state in scans:
        reviewed["articles_checked"] += 1
        row["uk_context_status"] = state
        row["uk_context_checked_at"] = checked_at
        if proof:
            row["uk_evidence"] = proof
            row["scope"] = "UK activity evidenced"
            reviewed["uk_context_found"] += 1
        elif state == "no_uk_context":
            # A successful fetch without a supported UK connection invalidates
            # an old extracted evidence snippet; inaccessible pages do not.
            row.pop("uk_evidence", None)
            reviewed["no_uk_context"] += 1
        else:
            reviewed["articles_unavailable"] += 1
    for row in kept:
        if row.get("discovery_kind") == "project_portfolio" or "Content" in row.get("categories", []):
            qualify_project(row, day)
    connect_launches(kept)
    print("Official article UK context:", reviewed)
    kept.sort(key=lambda r: (r["first_seen"], r["brand"], r["title"]), reverse=True)
    payload = {
        "schema_version": 1,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "retention_days": RETENTION_DAYS,
        "description": (
            "Direct links from official sources and separately labelled UK trade press leads for review. "
            "First-seen date is when this system noticed a link, NOT a publication or event date. "
            "New links may be older publications. Selected article bodies are checked for explicit contextual UK place references; all extracted excerpts are source-linked and require review."
        ),
        "counts": {**counts, **reviewed, "total_retained": len(kept)},
        "official_video": scan_official_films(previous_payload.get("official_video", {}), datetime.now(timezone.utc).date()),
        "source_status": status,
        "records": kept,
        # Discovery leads never enter the scoring records by discovery alone.
        "asset_candidates": sorted(
            (r for r in previous_assets.values() if retain_record(r, cutoff)),
            key=lambda r: (r["first_seen"], r["brand"], r["title"]), reverse=True),
    }
    record_source_health(payload, previous_payload)
    OUT.parent.mkdir(exist_ok=True)
    OUT.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print("Marketing activity:", payload["counts"])
    for item in status:
        print(item["brand"], item["name"], item["status"], item.get("items_found", item.get("detail", "")))


if __name__ == "__main__":
    main()
