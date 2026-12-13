"""Named asset leads, not verified evidence or publication dates."""
import re
import hashlib
from urllib.parse import urljoin, urlsplit, unquote
ASSET = re.compile(r"\b(?:webinars?|technical seminars?|cpd (?:courses?|seminars?|webinars?)|brochures?|catalogues?|catalogs?|white\s?papers?|research reports?|industry reports?|(?:technical|application|lighting) guides?|(?:project|brand|campaign) (?:films?|videos?)|cpd (?:materials?|resources?|presentations?|packs?)|educational materials?|learning resources?|campaign (?:assets?|leaflets?|booklets?))\b", re.I)
UK = re.compile(r"\b(?:UK|U\.K\.|United Kingdom|Britain|British|England|Scotland|Wales|Northern Ireland|London|Manchester|Birmingham|Glasgow|Edinburgh|Bristol|Cardiff|Belfast|CIBSE|RIBA|BREEAM)\b", re.I)
EXCLUDED = re.compile(r"\b(?:newsletters?|datasheets?|data sheets?|installation instructions?|product sheets?|certificates?|declarations? of conformity|global (?:product|brochure|catalogue|catalog|guide)|international (?:brochure|catalogue|catalog))\b", re.I)
GENERIC = re.compile(r"^(?:learn more|read more|download(?: now| here)?|view|view brochure|more|here|click here|find out more)$", re.I)
INDEX = re.compile(r"^(?:webinars?|technical seminars?|downloads?|catalogues?|catalogs?|brochures?|publications?|whitepapers?|resources?|overview|trilux whitepaper)$", re.I)

def discover_assets(links, source, day):
    results = {}
    allowed = source["domain"].lower()
    for href, label in links:
        link = urljoin(source["url"], href).split("#", 1)[0]
        parsed = urlsplit(link)
        host = (parsed.hostname or "").lower()
        official_docs = source["brand"] == "Zumtobel" and host == "resources.zumtobel.com"
        if parsed.username is not None or parsed.scheme != "https" or not (official_docs or host == allowed or host.endswith("." + allowed)):
            continue
        if not parsed.path.strip("/") or link.rstrip("/") == source["url"].rstrip("/"):
            continue
        slug = unquote(parsed.path.rstrip("/").split("/")[-1])
        suffix = slug.rsplit(".", 1)[-1].lower() if "." in slug else ""
        if suffix in {"jpg","jpeg","png","webp","svg","zip","exe","msi","docx","xlsx","dwg","ies","ldt"}:
            continue
        slug_text = re.sub(r"[-_]+", " ", re.sub(r"\.(?:pdf|mp4)$", "", slug, flags=re.I))
        title = " ".join(label.split())
        if GENERIC.fullmatch(title) or not title:
            title = slug_text
        words = title + " " + slug_text
        if len(title) < 8 or len(title) > 220 or INDEX.fullmatch(title) or INDEX.fullmatch(slug_text):
            continue
        if suffix == "pdf" and re.search(r"/(?:catalogues?|brochures?|whitepapers?)/",parsed.path,re.I):
            words += " brochure"
        if not ASSET.search(words) or EXCLUDED.search(words):
            continue
        if not source.get("asset_uk_focus") and not UK.search(words):
            continue
        ident = hashlib.sha256((source["brand"]+"|"+link).encode()).hexdigest()[:20]
        results[ident] = {"id":ident, "brand":source["brand"], "title":title,
            "source_url":link, "listing_url":source["url"], "first_seen":day,
            "published_at":None, "review_status":"unverified_asset_candidate",
            "asset_format":suffix if suffix in {"pdf","mp4"} else "html"}
    return list(results.values())

from html.parser import HTMLParser
import json

class Cards(HTMLParser):
    """Keep titles local to a single card. Never attach a page-wide heading."""
    def __init__(self):
        super().__init__()
        self.stack = []
        self.links = []
        self.ld = None

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == 'script' and a.get('type') == 'application/ld+json':
            self.ld = []
        if tag in ('div','article','li','section','figure'):
            card = tag in ('article','li','figure') or re.search('card|tile|teaser|download-item|publication',a.get('class') or '',re.I)
            self.stack.append((tag, ([],[]) if card else None))
        context = next((v for _,v in reversed(self.stack) if v),None)
        if tag == 'a' and a.get('href'):
            label = a.get('aria-label') or a.get('title') or ''
            if label:
                self.links.append((a['href'],label))
            if context:
                context[1].append(a['href'])
        if tag == 'img' and context and a.get('alt'):
            context[0].append(a['alt'])

    def handle_data(self, data):
        if self.ld is not None:
            self.ld.append(data)
        else:
            for _,v in reversed(self.stack):
                if v:
                    v[0].append(data)
                    break

    def handle_endtag(self, tag):
        if tag == 'script' and self.ld is not None:
            try:
                self.entries(json.loads(''.join(self.ld)))
            except (ValueError, RecursionError):
                pass
            self.ld = None
        if self.stack and self.stack[-1][0] == tag:
            _, context = self.stack.pop()
            if context:
                words, links = context
                if len(set(links)) == 1:
                    self.links.append((links[0], ' '.join(words)))

    def entries(self, node):
        if isinstance(node, list):
            for item in node:
                self.entries(item)
        if isinstance(node, dict):
            url = node.get('contentUrl') or node.get('url') or node.get('@id')
            name = node.get('headline') or node.get('name')
            if isinstance(url,str) and isinstance(name,str):
                self.links.append((url,name))
            for k in ('@graph','itemListElement','item','hasPart','associatedMedia','mainEntity'):
                if k in node:
                    self.entries(node[k])

def card_links(page):
    cards = Cards()
    cards.feed(page)
    return cards.links
