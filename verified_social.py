"""Publish verified Tavily discoveries through the Hub's reviewed context feed."""
import json
import re
from datetime import date, datetime, timezone, timedelta
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urlsplit
from urllib.request import Request, urlopen
from concurrent.futures import ThreadPoolExecutor

from social_discovery import ACCOUNTS, ACTIVITY, canonical_post, publisher_matches

DOCS = Path(__file__).resolve().parent / "docs"
MARKER = "verified_tavily_social"
XAL_URL = "https://www.linkedin.com/posts/xal_where-light-meets-atmosphere-for-the-past-activity-7473330258679795712-C7qw"
# Independent source review: XAL's post metadata and caption, 4 December 2026.
REVIEWED = {XAL_URL: ("2026-06-18", "XAL welcomes visitors to its Shoreditch showroom",
                      "our London showroom has been a place for inspiration", "London",
                      "summer-nights-london-2026")}


class PostMetadata(HTMLParser):
    def __init__(self):
        super().__init__()
        self.active = False
        self.blocks = []

    def handle_starttag(self, tag, attrs):
        self.active = tag == "script" and dict(attrs).get("type") == "application/ld+json"

    def handle_endtag(self, tag):
        if tag == "script":
            self.active = False

    def handle_data(self, data):
        if self.active:
            try:
                value = json.loads(data)
            except ValueError:
                return
            if isinstance(value, dict):
                self.blocks.append(value)


def verify(brand, link, blocks):
    account = ACCOUNTS[brand]
    for post in blocks:
        if post.get("@type") != "SocialMediaPosting" or canonical_post(post.get("@id")) != link:
            continue
        author = post.get("author")
        if not isinstance(author, dict) or author.get("@type") != "Organization":
            continue
        if not re.fullmatch(r"https://(?:[a-z]+\.)?linkedin\.com/company/" + re.escape(account) + "/?", str(author.get("url", "")), re.I):
            continue
        try:
            timestamp = datetime.fromisoformat(post["datePublished"].replace("Z", "+00:00"))
            if timestamp.tzinfo is None or timestamp > datetime.now(timezone.utc):
                continue
            published = timestamp.astimezone(timezone.utc).date()
        except (AttributeError, KeyError, TypeError, ValueError):
            continue
        body = post.get("articleBody", "")
        if not isinstance(body, str):
            continue
        # Narrow automated route: an explicit first-person participation statement
        # for a known London event, with venue or city in that same sentence.
        for sentence in re.split(r"[.!?\n]+", body):
            event = re.search(r"\bLiGHT\s?(2[0-9])\b", sentence, re.I)
            if not event or not re.search(r"\b(?:London|Business Design Centre)\b", sentence, re.I):
                continue
            if not re.search(r"\b(?:we(?:'re|’re| are| were) (?:exhibiting|hosting|showcasing)|we exhibited|visit us at|join us at|our stand at)\b", sentence, re.I):
                continue
            if re.search(r"\b(?:not|cancelled|canceled|unable|won't|won’t)\b", sentence, re.I) or len(sentence.strip()) > 260:
                continue
            year = "20" + event[1]
            if abs(int(year) - published.year) > 1:
                continue
            return (published.isoformat(), f"{brand} at LiGHT{event[1]} in London",
                    sentence.strip(), "London", "light"+event[1]+"-"+year)
    return None


def read_post(link):
    request = Request(link, headers={"User-Agent": "UK-Marketing-Hub public evidence verification"})
    try:
        with urlopen(request, timeout=5) as response:
            if canonical_post(response.geturl()) != link:
                return []
            parser = PostMetadata()
            parser.feed(response.read(1_500_000).decode("utf-8", errors="replace"))
            return parser.blocks
    except (OSError, ValueError):
        return []


def integrate(feed, discoveries, today, reader=read_post):
    editorial = [r for r in feed["items"] if r.get("discovery_method") != MARKER]
    previous = {r["source_url"]: r for r in feed["items"] if r.get("discovery_method") == MARKER}
    accepted = {}
    def check(candidate):
        brand = candidate.get("brand")
        link = canonical_post(candidate.get("source_url"))
        if not link or not publisher_matches(brand, link) or not ACTIVITY.search(link):
            return None
        result = REVIEWED.get(link)
        if not result and link in previous:
            return previous[link]
        if not result and candidate.get("uk_screen_status") == "possible_uk_activity":
            result = verify(brand, link, reader(link))
        if result:
            pub, title, quote, place, campaign = result
            return dict(brand=brand, category="Social Media", source_url=link, published_at=pub,
                        title=title, quote=quote, place=place, campaign=campaign, discovery_method=MARKER)
    with ThreadPoolExecutor(max_workers=4) as pool:
        checked = list(pool.map(check, discoveries["candidates"]))
    for item in sorted(filter(None, checked), key=lambda r: (r["published_at"], r["source_url"])):
        published = date.fromisoformat(item["published_at"])
        if not 0 <= (today-published).days <= 366:
            continue
        if any(r.get("source_url")==item["source_url"] for r in editorial):
            continue
        accepted.setdefault((item["brand"], item["campaign"]), item)
    return {**feed, "items": editorial + list(accepted.values())}


if __name__ == "__main__":
    path = DOCS / "uk-reviewed-context.json"
    feed = json.loads(path.read_text())
    discoveries = json.loads((DOCS / "social-discovery.json").read_text())
    if discoveries["status"] in ("ok", "partial"):
        updated = integrate(feed, discoveries, datetime.now(timezone.utc).date())
        if updated != feed:
            updated["reviewed_at"] = datetime.now(timezone.utc).date().isoformat()
            tmp = path.with_suffix(".tmp")
            tmp.write_text(json.dumps(updated, ensure_ascii=False, indent=2) + "\n")
            tmp.replace(path)
