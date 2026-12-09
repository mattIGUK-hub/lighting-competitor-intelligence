"""Read the upload date of a film linked by a Signify case study."""
import json
import re
from html.parser import HTMLParser
from urllib.parse import parse_qs, urlsplit
from urllib.request import Request, urlopen
from monitoring_dates import valid_day


def film_url(link):
    p = urlsplit(link)
    if p.scheme != "https":
        return None
    host = (p.hostname or "").lower()
    if host in {"vimeo.com", "www.vimeo.com", "player.vimeo.com"}:
        m = re.fullmatch(r"/(?:video/)?(\d+)/?", p.path)
        return "https://vimeo.com/" + m[1] if m else None
    if host == "youtu.be":
        ident = p.path[1:]
    elif host in {"youtube.com", "www.youtube.com", "www.youtube-nocookie.com"}:
        ident = (parse_qs(p.query).get("v", [""])[0] if p.path == "/watch"
                 else p.path.removeprefix("/embed/") if p.path.startswith("/embed/") else "")
    else:
        return None
    if re.fullmatch(r"[\w-]{11}", ident, re.ASCII):
        return "https://www.youtube.com/watch?v=" + ident


class LinkedFilm(HTMLParser):
    def __init__(self):
        super().__init__()
        self.hidden = 0
        self.links = set()

    def handle_starttag(self, tag, attrs):
        if tag in {"header", "footer", "nav", "aside"}:
            self.hidden += 1
        if not self.hidden and tag in {"a", "iframe"}:
            a = dict(attrs)
            link = film_url((a.get("href") if tag == "a" else a.get("src") or a.get("data-src")) or "")
            if link:
                self.links.add(link)

    def handle_endtag(self, tag):
        if tag in {"header", "footer", "nav", "aside"}:
            self.hidden = max(0, self.hidden - 1)


class UploadMetadata(HTMLParser):
    def __init__(self):
        super().__init__()
        self.days = set()

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "meta" and a.get("itemprop") == "uploadDate":
            self.days.add(valid_day(a.get("content")))


def record_video_date(record, page, today):
    if record.get("brand") != "Signify" or record.get("discovery_kind") != "project_portfolio":
        return
    if record.get("published_at") or record.get("publication_date_conflict"):
        record.pop("linked_video_date", None)
        return
    parser = LinkedFilm()
    parser.feed(page)
    old = record.get("linked_video_date", {})
    if len(parser.links) != 1 or old.get("url") not in parser.links:
        record.pop("linked_video_date", None)
    if len(parser.links) != 1:
        return
    link = next(iter(parser.links))
    endpoint = "https://vimeo.com/api/oembed.json?url=" + link if "vimeo.com/" in link else link
    try:
        with urlopen(Request(endpoint, headers={"User-Agent":"Mozilla/5.0"}), timeout=10) as response:
            raw = response.read(4_000_000).decode("utf-8", "replace")
        if "vimeo.com/" in link:
            data = json.loads(raw)
            if str(data.get("video_id")) != link.rsplit("/",1)[1]:
                return
            day = valid_day(str(data.get("upload_date","")).split(" ")[0])
        else:
            meta = UploadMetadata()
            meta.feed(raw)
            day = next(iter(meta.days)) if len(meta.days) == 1 else None
        if day and day <= today:
            record["linked_video_date"] = {"date":day, "url":link}
    except (OSError, ValueError):
        pass  # Keep a prior verified date only while the same film remains linked.
