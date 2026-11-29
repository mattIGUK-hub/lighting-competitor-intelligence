import unittest
from marketing_activity_collector import extract, project_detail

SOURCE = {
    "brand": "Delta Light", "name": "Test portfolio",
    "url": "https://deltalight.com/en/projects", "domain": "deltalight.com",
    "paths": ["/projects/"], "project_path": r"^/en(?:-gb|-us)?/projects/[^/]+/?$",
    "scope": "Global project portfolio",
}

class ProjectDiscoveryTests(unittest.TestCase):
    def test_short_titles_and_tracking_links(self):
        rows = extract('<a href="/en/projects/atlas">Atlas</a><a href="/en/projects/atlas?ref=1">Atlas London</a>', SOURCE, "2026-11-29")
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["categories"], ["Content"])
        self.assertEqual(rows[0]["source_url"], "https://deltalight.com/en/projects/atlas")
        self.assertEqual(rows[0]["first_seen"], "2026-11-29")

    def test_project_year_or_listing_date_does_not_supply_publication(self):
        rows = extract('<a href="/en/projects/atlas">Atlas London 30 October 2026</a>', SOURCE, "2026-11-29")
        self.assertEqual(len(rows), 1)
        self.assertIsNone(rows[0]["published_at"])
        self.assertEqual(rows[0]["date_type"], "first_seen")

    def test_exclude_index_and_own_showroom(self):
        self.assertFalse(project_detail("https://deltalight.com/en/projects/all-projects", SOURCE, "All projects"))
        self.assertFalse(project_detail("https://deltalight.com/en/projects/showroom-deltalight-london", SOURCE, "Delta Light London showroom"))
        self.assertTrue(project_detail("https://deltalight.com/en/projects/client-showroom-london", SOURCE, "Client showroom London"))

    def test_untrusted_and_generic_links(self):
        rows = extract('<a href="https://example.com/en/projects/atlas">Atlas London</a><a href="/en/projects/atlas">Read more</a><a href="/en/projects/">Projects</a>', SOURCE, "2026-11-29")
        self.assertEqual(rows, [])
