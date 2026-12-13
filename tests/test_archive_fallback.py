import json
import unittest
from io import BytesIO
from unittest.mock import patch
from urllib.error import HTTPError
from marketing_activity_collector import (CONFIG,archive_fallback,archive_pages,erco_order,
    extract_links,fetch_source,record_source_health)
from content_coverage import extra_sources, sitemap_links, track_listing
from coverage_extensions import Deferred

DAY="2026-12-13"
SOURCES=json.loads(CONFIG.read_text())["sources"]
MAPS=[s for s in extra_sources(SOURCES) if s.get("list_format")=="sitemap"]
ERCO=next(s for s in SOURCES if s["name"]=="ERCO reference projects")

def response(url,body):
    obj=BytesIO(body.encode())
    obj.url=url
    obj.headers={"Content-Type":"text/html"}
    return obj

class Archives(unittest.TestCase):
    def test_portfolios(self):
        self.assertEqual(len(MAPS),11)
        for src in MAPS:
            brand=src["brand"]
            listing=next(s for s in SOURCES if s.get("project_path") and s["brand"]==brand)
            item=dict(brand=brand,source_url=listing["url"]+"/example",published_at=DAY)
            known=dict(item,source_url=item["source_url"]+"-old")
            status={"status":"unavailable"}
            rows=[]
            with patch("marketing_activity_collector.urlopen",side_effect=TimeoutError()):
                archive_fallback([(listing,[],dict(status="ok",_cards=[item,known,item])),
                    (src,rows,status)],{"old":known},DAY)
            self.assertEqual(rows,[item])
            self.assertIsNone(item["published_at"])
            self.assertNotIn("listing_change",item)
            self.assertEqual(status["status"],"unavailable")
            self.assertEqual(status["archive_links"],1)

    def test_formats(self):
        links=[("/en/inspiration/projects/framing-light-exhibition-london/","Framing Light Exhibition London"),
               ("/en/projects/culture/barbican-centre-london-6201/","Barbican Centre London"),
               ("/en/inspiration/projects/","Project archive"),
               ("https://unrelated.org/en/inspiration/projects/office/","Office")]
        self.assertEqual(len(extract_links(links,ERCO,DAY)),2)

    def test_archive_path(self):
        urls=list(archive_pages(ERCO,[("?page=2","Next"),("https://unrelated.org/?page=2","Next"),("?foo=2","Bad")]))
        self.assertEqual(urls,[ERCO["url"]+"?page=2"])

    def test_rotate(self):
        sources=SOURCES+MAPS
        self.assertEqual(len({erco_order(sources,"2026-12-"+str(i))[0]["url"] for i in range(10,13)}),3)

    def test_deferred(self):
        with patch("marketing_activity_collector.urlopen",side_effect=Deferred("cooldown")):
            src,items,status=fetch_source(ERCO,DAY)
        track_listing(src,items,status,{},DAY,{})
        self.assertEqual(status["coverage"],"Deferred")
        prior=dict(status,status="ok")
        record_source_health(dict(source_status=[status],official_video={"channels":[]},generated_at=DAY),
                             dict(source_status=[prior],generated_at="2026-12-11"))
        self.assertEqual(status["last_success_at"],"2026-12-11")
        self.assertNotIn("unavailable_since",status)

    def test_legacy_map(self):
        src=next(s.copy() for s in MAPS if s["brand"]=="ERCO")
        def fetch(req,timeout):
            if "/legacy/" not in req.full_url:
                raise HTTPError(req.full_url,404,"missing",{},None)
            return response(req.full_url,"<urlset><url><loc>https://www.erco.com/en/inspiration/projects/london-exhibition/</loc></url></urlset>")
        with patch("content_coverage.urlopen",side_effect=fetch):
            self.assertEqual(len(sitemap_links(src,{},DAY)),1)
        self.assertIn("/legacy/",src["resolved_url"])

    def test_full_index(self):
        src=next(s for s in MAPS if s["brand"]=="iGuzzini")
        listing=next(s for s in SOURCES if "/urban/" in s["url"])
        rows=[]
        def fetch(req,timeout):
            self.assertTrue(req.full_url.endswith("all-urban-projects-listing/"))
            return response(req.full_url,'<a href="/en/inspiration/urban/london-riverside/">London riverside</a>')
        with patch("marketing_activity_collector.urlopen",side_effect=fetch):
            archive_fallback([(listing,[],dict(status="ok")),(src,rows,dict(status="unavailable"))],{},DAY)
        self.assertEqual(len(rows),1)
        self.assertIsNone(rows[0]["published_at"])

    def test_no_extra_on_healthy(self):
        src=MAPS[0]
        status=dict(status="ok")
        archive_fallback([(src,[dict(brand=src["brand"],source_url="https://example.org/")],status)],{},DAY)
        self.assertNotIn("archive_checked",status)
