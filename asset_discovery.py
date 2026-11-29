"""Named asset leads, not verified evidence or publication dates."""
import re
import hashlib
from urllib.parse import urljoin, urlsplit, unquote
ASSET = re.compile(r"\b(?:brochures?|catalogues?|catalogs?|white\s?papers?|research reports?|industry reports?|(?:technical|application|lighting) guides?|(?:project|brand|campaign) (?:films?|videos?)|cpd (?:materials?|resources?|presentations?|packs?)|educational materials?|learning resources?|campaign (?:assets?|leaflets?|booklets?))\b", re.I)
UK = re.compile(r"\b(?:UK|U\.K\.|United Kingdom|Britain|British|England|Scotland|Wales|Northern Ireland|London|Manchester|Birmingham|Glasgow|Edinburgh|Bristol|Cardiff|Belfast|CIBSE|RIBA|BREEAM)\b", re.I)
EXCLUDED = re.compile(r"\b(?:newsletters?|datasheets?|data sheets?|installation instructions?|product sheets?|certificates?|declarations? of conformity|global (?:product|brochure|catalogue|catalog|guide)|international (?:brochure|catalogue|catalog))\b", re.I)
GENERIC = re.compile(r"^(?:learn more|read more|download(?: now| here)?|view|view brochure|more|here|click here|find out more)$", re.I)
INDEX = re.compile(r"^(?:downloads?|catalogues?|catalogs?|brochures?|publications?|whitepapers?|resources?|overview|trilux whitepaper)$", re.I)

def discover_assets(links, source, day):
    results = {}
    allowed = source["domain"].lower()
    for href, label in links:
        link = urljoin(source["url"], href).split("#", 1)[0]
        parsed = urlsplit(link)
        host = (parsed.hostname or "").lower()
        if parsed.scheme != "https" or not (host == allowed or host.endswith("." + allowed)):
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
