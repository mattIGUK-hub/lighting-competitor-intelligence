import unittest
from marketing_activity_collector import categories, matching_title_and_url
from monitoring_dates import publication_metadata, retain_record, RETENTION_DAYS

class RollingMonitoringTests(unittest.TestCase):
    def test_retention(self):
        self.assertEqual(RETENTION_DAYS, 400)
        self.assertTrue(retain_record({"first_seen":"2026-01-01"}, "2025-10-25"))
        self.assertTrue(retain_record({"first_seen":"2025-01-01","published_at":"2026-01-01"}, "2025-10-25"))
        self.assertFalse(retain_record({"first_seen":"2024-01-01"}, "2025-10-25"))

    def test_no_calendar_year_filter(self):
        for year in (2025, 2026, 2027, 2028):
            self.assertTrue(matching_title_and_url(f"London museum project {year}", f"https://example.com/news/{year}/london-museum-project"))

    def test_website_default(self):
        self.assertEqual(categories("New product launch", "https://example.com/news/new-product-launch"), ["Website"])
        self.assertIn("Content", categories("London case study", "https://example.com/projects/london"))
        self.assertIn("Events", categories("London exhibition", "https://example.com/news/london-exhibition"))

    def test_article_metadata(self):
        self.assertEqual(publication_metadata('<script type="application/ld+json">{"@type":"NewsArticle","datePublished":"2026-10-30T09:00:00Z","dateModified":"2026-11-29"}</script>')[0], "2026-10-30")
        self.assertEqual(publication_metadata('<meta property="article:published_time" content="2027-01-02">')[0], "2027-01-02")
        self.assertEqual(publication_metadata('<time itemprop="datePublished" datetime="2028-02-29">29 February</time>')[0], "2028-02-29")

    def test_no_guessed_dates(self):
        self.assertIsNone(publication_metadata('<p>Project year 2026</p><time datetime="2026-11-29">Updated</time><meta property="article:modified_time" content="2026-11-29">')[0])
        self.assertIsNone(publication_metadata('<meta property="article:published_time" content="2027-02-29">')[0])
        self.assertIsNone(publication_metadata('<meta property="article:published_time" content="2026-01-01"><time itemprop="datePublished" datetime="2026-02-01"></time>')[0])
