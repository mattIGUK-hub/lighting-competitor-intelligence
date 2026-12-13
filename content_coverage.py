"""Supplementary discovery runs for every brand, including those with no Hub score."""
import re
import gzip
from io import BytesIO
from datetime import date
from urllib.parse import urlsplit, quote
from xml.etree import ElementTree
from urllib.request import Request
from coverage_extensions import urlopen, Deferred
from urllib.error import HTTPError


def extra_sources(sources):
    existing = {(s["brand"], s["url"]) for s in sources}
    feeds = {s["domain"]: s for s in sources if s.get("list_format") == "trade_press"}
    for brand in sorted({s["brand"] for s in sources}):
        official = next((s for s in sources if s["brand"] == brand and s.get("list_format") != "trade_press"), None)
        if not official:
            continue
        for template in feeds.values():
            other = template["brand"]
            item = dict(template)
            for field in ("url", "listing_feed"):
                item[field] = item[field].replace("search="+quote(other), "search="+quote(brand)).replace("?s="+quote(other), "?s="+quote(brand))
            item.update(brand=brand, name=template["name"].replace(other, brand), secondary=True)
            if (brand, item["url"]) not in existing:
                yield item
        host = urlsplit(official["url"]).hostname
        if brand=="ERCO":
            host="www.erco.com"
            official=dict(official,domain="erco.com")
        yield dict(brand=brand, name=brand+" content sitemap", url="https://"+host+"/sitemap.xml",
                   domain=official["domain"], paths=["/"], secondary=True,
                   scope="Sitemap discovery", list_format="sitemap")
    yield dict(brand="TRILUX", name="TRILUX UK editorial archive", url="https://www.trilux.com/gb/blog/",
               domain="trilux.com", paths=["/gb/blog/"], scope="UK website", secondary=True)


def sitemap_links(source, headers, day):
    domain = source["domain"]
    def permitted(link):
        u = urlsplit(link)
        return u.scheme == "https" and u.netloc in {domain, "www."+domain, urlsplit(source["url"]).netloc}
    def read(link):
        with urlopen(Request(link, headers={**headers,"Accept":"application/xml,text/xml,*/*;q=0.1"}), timeout=8) as res:
            if not permitted(res.url):
                raise ValueError("Unexpected sitemap domain")
            data = res.read(4000001)
        if len(data)<=4000000 and data.startswith(b"\x1f\x8b"):
            with gzip.GzipFile(fileobj=BytesIO(data)) as stream:
                data = stream.read(4000001)
        if len(data)>4000000 or b"<!DOCTYPE" in data.upper() or b"<!ENTITY" in data.upper():
            raise ValueError("Unsupported sitemap")
        root = ElementTree.fromstring(data)
        if root.tag.split("}")[-1] not in {"urlset","sitemapindex"}:
            raise ValueError("Expected sitemap XML")
        return root.tag.endswith("sitemapindex"), [x.text.strip() for x in root.iter() if x.tag.split("}")[-1]=="loc" and x.text and permitted(x.text.strip())]
    def stop(exc):
        if isinstance(exc,Deferred) or isinstance(exc,HTTPError) and exc.code==429:
            raise exc
    visited = set()
    root_url = source["url"]
    candidates = []
    erco = source.get("brand") == "ERCO"
    if erco:
        # Vary parity each four-day source cycle so both roots get first turn.
        candidates = [root_url, "https://www.erco.com/legacy/sitemap.xml"]
        ordinal = date.fromisoformat(day).toordinal()
        if (ordinal + ordinal // 4) % 2:
            candidates.reverse()
    elif source.get("brand"):
        try:
            robots = root_url.rsplit("/",1)[0]+"/robots.txt"
            with urlopen(Request(robots,headers={**headers,"Accept":"text/plain,*/*;q=0.1"}),timeout=5) as res:
                if permitted(res.url):
                    candidates = [s for s in re.findall(r"(?im)^sitemap:\s*(https://[^\s#]+)",res.read(250000).decode("utf8","replace")) if permitted(s)]
        except Exception as exc:
            stop(exc)
    if source.get("brand")=="Signify":
        candidates.append("https://www.signify.com/sitemap-signify-en_GB-web-index.xml")
    topic = re.compile(r"(project|case-stud|reference|news|blog|article|insight|press|publication|guide|webinar|whitepaper|report|stories|magazine|inspiration)",re.I)
    def rank(u):
        return (0 if re.search(r"[/_-](gb|uk|en[-_]gb)[/_.-]",u,re.I) else
                1 if re.search(r"[/_-]en[/_.-]",u,re.I) else 2, not bool(topic.search(u)))
    remembered = source.get("remembered")
    if not erco and remembered and permitted(remembered):
        candidates.insert(0,remembered)
    candidates = sorted(dict.fromkeys(candidates),key=rank)
    # Keep the UK root first, then sample another declared root each day.
    if len(candidates)>2:
        candidates = [candidates[0],candidates[1+date.fromisoformat(day).toordinal()%(len(candidates)-1)]]
    roots = list(dict.fromkeys(candidates+[root_url]))
    urls = []
    for root in roots:
        try:
            index, entries = read(root)
            if not entries:
                raise ValueError("No supported sitemap entries")
            queue = [(index,entries)]
            budget = 6
            while queue:
                nested, children = queue.pop(0)
                if not nested:
                    urls.extend(children)
                    continue
                children = sorted(set(children), key=rank)
                rest = children[2:]
                start = date.fromisoformat(day).toordinal()*4 % max(1,len(rest))
                for child in children[:2]+(rest[start:]+rest[:start])[:4]:
                    if not budget:
                        break
                    if child in visited:
                        continue
                    budget -= 1
                    visited.add(child)
                    try:
                        result = read(child)
                        if result[0]:
                            queue.insert(0,(nested,[c for c in children if c not in visited]))
                            queue.insert(0,result)
                            break
                        else:
                            urls.extend(result[1])
                    except Exception as exc:
                        stop(exc)
                        source["partial"] = True
            if not urls:
                raise ValueError("No readable child sitemaps")
            if root != roots[-1] and not any(topic.search(urlsplit(u).path) for u in urls):
                urls.clear()
                continue
            source["resolved_url"] = root
            break
        except Exception as exc:
            stop(exc)
            if root == roots[-1]:
                raise
    hits = []
    for link in sorted(set(urls)):
        path = urlsplit(link).path.rstrip("/")
        slug = path.split("/")[-1]
        if re.match(r"^/[a-z]{2}(?:-[a-z]{2})?/",path,re.I) and not re.match(r"^/(?:en|uk|gb|en-gb|en-uk)/",path,re.I):
            continue
        if not topic.search(path) or len(slug)<10 or "." in slug or len(path.split("/"))<3:
            continue
        hits.append((link, slug.replace("-", " ").replace("_"," ").strip().capitalize()))
    uk = re.compile(r"[/_-](?:uk|gb|london|britain|england|scotland|wales|leeds|manchester|birmingham|bristol|edinburgh|glasgow|belfast)[/_-]|-uk$|-london$", re.I)
    local = [h for h in hits if uk.search(h[0])]
    rest = [h for h in hits if not uk.search(h[0])]
    def rotate(items, size):
        start = date.fromisoformat(day).toordinal()*size % max(len(items),1)
        return (items[start:]+items[:start])[:size]
    return rotate(local, 12)+rotate(rest, 4)


def track_listing(src, rows, status, prior, day, old):
    count = status.get("items_found",0)+status.get("asset_candidates_found",0)
    before = prior.get("items_found",0)+prior.get("asset_candidates_found",0)
    status["secondary"] = bool(src.get("secondary"))
    status["last_productive_at"] = prior.get("last_productive_at")
    if status["status"] != "ok":
        status["coverage"] = "Deferred" if status["status"]=="deferred" else "Unavailable"
        return
    if count:
        status["last_productive_at"] = day
    streak = 0 if count else prior.get("empty_runs", int(prior.get("status")=="ok" and not before))+1
    status["empty_runs"] = streak
    drop = before>=5 and count*2<before
    status["coverage"] = "Investigate" if drop or streak>=2 else "Healthy" if count else "Limited"
    if drop:
        status["drop_from"] = before
    if not drop and status.get("search_complete") is True and not count:
        status.update(coverage="No recent activity", empty_runs=0)
    elif not drop and (status.get("search_complete") is False or status.get("partial")):
        status["coverage"] = "Investigate" if streak >= 2 else "Limited"
    if src.get("secondary") or not rows or status["coverage"]!="Healthy" or len(rows)>=85:
        return
    ids = sorted({r["id"] for r in rows})
    status.update(snapshot=ids, snapshot_day=day)
    last = prior.get("snapshot_day")
    previous = set(prior.get("snapshot",[]))
    if not last or not previous or not 0 < (date.fromisoformat(day)-date.fromisoformat(last)).days <= 7:
        return
    # Require listing continuity. Never reward a cold start, backfill or site redesign.
    if len(previous)<4 or len(previous.intersection(ids)) < .75*len(previous) or len(set(ids)-previous)>3:
        return
    for row in rows:
        if row["id"] not in old and row["id"] not in previous and not row.get("published_at"):
            row["listing_change"] = {"after":last,"date":day,"source":src["url"]}


def connect_launches(records):
    assets = {(r["brand"], r["source_url"].rstrip("/")):r for r in records}
    for article in records:
        day = article.get("published_at")
        if not day or article.get("publication_date_conflict") or not article.get("uk_evidence"):
            continue
        for link in article.get("launch_links", []):
            asset = assets.get((article["brand"], link.rstrip("/")))
            if not asset or asset is article or asset.get("published_at") or day>asset["first_seen"] or asset.get("publication_date_conflict"):
                continue
            if day < asset.get("launch_evidence",{}).get("date","9999"):
                asset["launch_evidence"] = {"date":day, "source":article["source_url"]}
