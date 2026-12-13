"""Conservative publication metadata extraction; never infer a date from discovery."""
import json
import re
from datetime import date
from html.parser import HTMLParser

RETENTION_DAYS = 400

def valid_day(value):
    if not isinstance(value, str):
        return None
    match = re.fullmatch(r"(\d{4}-\d{2}-\d{2})(?:T[^\s]+)?", value.strip())
    if not match:
        return None
    try:
        return date.fromisoformat(match[1]).isoformat()
    except ValueError:
        return None

class PublicationMetadata(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.values = []
        self.jsonld = None

    def add(self, value, source):
        day = valid_day(value)
        if day:
            self.values.append((day, source))

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "script" and (a.get("type") or "").lower() == "application/ld+json":
            self.jsonld = []
        if tag == "meta":
            key = (a.get("property") or a.get("name") or a.get("itemprop") or "").lower()
            if key in {"article:published_time", "datepublished", "citation_publication_date", "dc.date.issued"}:
                self.add(a.get("content"), "article_publication_meta")
        if tag == "time" and (a.get("itemprop") or "").lower() == "datepublished":
            self.add(a.get("datetime"), "publication_time_element")

    def handle_data(self, value):
        if self.jsonld is not None:
            self.jsonld.append(value)

    def handle_endtag(self, tag):
        if tag == "script" and self.jsonld is not None:
            try:
                self.read_graph(json.loads("".join(self.jsonld)))
            except (ValueError, TypeError):
                pass
            self.jsonld = None

    def read_graph(self, node):
        if isinstance(node, list):
            for value in node:
                self.read_graph(value)
        elif isinstance(node, dict):
            types = node.get("@type", [])
            if isinstance(types, str):
                types = [types]
            if isinstance(types, list) and any(t in {"Article", "NewsArticle", "BlogPosting", "TechArticle", "Report", "ScholarlyArticle", "WebPage"} for t in types):
                self.add(node.get("datePublished"), "article_jsonld")
            if "@graph" in node:
                self.read_graph(node["@graph"])
            if "mainEntity" in node:
                self.read_graph(node["mainEntity"])

def publication_metadata(page):
    parser = PublicationMetadata()
    parser.feed(page)
    distinct = {day for day, _ in parser.values}
    if len(distinct) == 1:
        return parser.values[0]
    return None, "conflicting_publication_metadata" if distinct else "no_publication_metadata"

def retain_record(record, cutoff):
    """Keep recent discoveries or dated activity even when a source fails."""
    candidates = [valid_day(record.get(field)) for field in
                  ("first_seen", "published_at", "event_at", "event_end", "event_end_at")]
    return any(day and day >= cutoff for day in candidates)
