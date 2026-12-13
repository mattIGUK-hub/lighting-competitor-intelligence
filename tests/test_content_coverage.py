import json
import unittest
from unittest.mock import patch
from content_coverage import extra_sources, track_listing, connect_launches, sitemap_links
from marketing_activity_collector import CONFIG
from monitoring_dates import publication_metadata

class ContentTests(unittest.TestCase):
    def test_secondary(self):
        config=json.loads(CONFIG.read_text())["sources"]
        full=config+list(extra_sources(config))
        for brand in {x["brand"] for x in config}:
            entries=[s for s in full if s["brand"]==brand]
            self.assertEqual(sum(s.get("list_format")=="trade_press" for s in entries),2)
            self.assertEqual(sum(s.get("list_format")=="sitemap" for s in entries),1)

    def check(self, ids, previous=None):
        rows=[dict(id=i) for i in ids]
        health=dict(status="ok",items_found=len(rows))
        track_listing({"url":"https://example.com"},rows,health,previous or {},"2026-12-10",{})
        return rows,health

    def test_empty(self):
        _,a=self.check([])
        self.assertEqual(a["coverage"],"Limited")
        self.assertEqual(self.check([],a)[1]["coverage"],"Investigate")
        self.assertEqual(self.check([1],dict(items_found=9))[1]["coverage"],"Investigate")

    def test_snapshot(self):
        rows,a=self.check(range(5))
        self.assertNotIn("listing_change",rows[-1])
        a["snapshot_day"]="2026-12-09"
        rows,_=self.check(range(6),a)
        self.assertEqual(rows[-1]["listing_change"]["after"],"2026-12-09")
        self.assertNotIn("listing_change",rows[0])
        self.assertNotIn("listing_change",self.check(range(6,12),a)[0][-1])

    def test_launch(self):
        asset=dict(brand="A",source_url="https://example.com/guide",first_seen="2026-12-10")
        launch=dict(brand="B",source_url="https://example.com/blog",published_at="2026-12-09",uk_evidence=True,launch_links=[asset["source_url"]])
        connect_launches([launch,asset])
        self.assertNotIn("launch_evidence",asset)
        launch["brand"]="A"
        connect_launches([launch,asset])
        self.assertEqual(asset["launch_evidence"]["date"],"2026-12-09")

    def test_old(self):
        self.assertEqual(publication_metadata('<script type="application/ld+json">{"@type":"WebPage","datePublished":"2025-06-13","dateModified":"2026-12-09"}</script>')[0],"2025-06-13")

    @patch("content_coverage.urlopen")
    def test_sitemap(self, get):
        source=dict(url="https://example.com/sitemap.xml",domain="example.com")
        res=get.return_value.__enter__.return_value
        res.url=source["url"]
        res.read.return_value=b"<urlset><url><loc>https://example.com/news/london-office-opening</loc></url><url><loc>https://unrelated.com/news/london-office-opening</loc></url></urlset>"
        self.assertEqual(len(sitemap_links(source,{},"2026-12-09")),1)
