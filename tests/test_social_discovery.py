import unittest
from social_discovery import company_page_screen
from social_discovery import candidate, canonical_post, DAILY_LIMIT, MONTHLY_LIMIT, BRANDS, QUERIES, searches_per_brand, publisher_matches, ACCOUNTS, date_estimate
class SocialDiscoveryTests(unittest.TestCase):
    def test_budget(self):
        self.assertEqual(len(QUERIES), 3)
        self.assertEqual(MONTHLY_LIMIT, 1000)
        self.assertEqual(DAILY_LIMIT, len(BRANDS)*searches_per_brand(len(BRANDS)))
        self.assertLessEqual(DAILY_LIMIT*31,MONTHLY_LIMIT)
        for count, expected in ((7,3),(10,3),(11,2),(16,2),(17,1),(32,1),(33,0),(0,0)):
            self.assertEqual(searches_per_brand(count),expected)
            self.assertLessEqual(count*expected*31,MONTHLY_LIMIT)
    def test_post_identity(self):
        a=candidate("ERCO","https://uk.linkedin.com/posts/erco_lighting-activity-1234567890123456789-abc?trk=foo","2026-11-29")
        b=candidate("ERCO","https://www.linkedin.com/posts/erco_other-caption-activity-1234567890123456789-def","2026-11-30")
        self.assertEqual(a["id"],b["id"])
        self.assertIsNone(a["published_at"])
        self.assertEqual(a["review_status"],"unverified_social_candidate")
    def test_reject_nonpost(self):
        for url in ("https://linkedin.com.evil.example/posts/test","http://linkedin.com/posts/test","https://linkedin.com/company/erco","https://linkedin.com/in/user","https://linkedin.com/jobs/view/123","https://user@linkedin.com/posts/test"):
            self.assertIsNone(canonical_post(url))

    def test_official_publisher_only(self):
        for brand, account in ACCOUNTS.items():
            self.assertTrue(publisher_matches(brand, f"https://www.linkedin.com/posts/{account}_lighting-activity-1234567890123456789-abc"))
            self.assertFalse(publisher_matches(brand, f"https://www.linkedin.com/posts/{account}-fan_{account}-activity-1234567890123456789-abc"))
        for url in ("https://www.linkedin.com/posts/signifycompany_erco-activity-1234567890123456789-abc",
                    "https://www.linkedin.com/feed/update/urn:li:activity:1234567890123456789/",
                    "https://www.linkedin.com/pulse/erco-lighting"):
            self.assertIsNone(candidate("ERCO", url, "2026-11-29"))
        self.assertIsNone(candidate("Zumtobel", "https://www.linkedin.com/posts/thorn-lighting_zumtobel-activity-1234567890123456789-abc", "2026-11-29"))

    def test_date_estimate(self):
        url = "https://www.linkedin.com/posts/xal_xal-24-news-activity-7175874452373561344-gY4y"
        self.assertEqual(date_estimate(url, "2026-11-29"), "2024-03-19T15:23:10.746+00:00")
        self.assertIsNone(date_estimate(url, "2024-03-18"))
        self.assertIsNone(date_estimate("https://www.linkedin.com/posts/xal_test-activity-123-abc", "2026-11-29"))
        row = candidate("XAL", url, "2026-11-29")
        self.assertFalse(row["date_verified"])
        self.assertIsNone(row["published_at"])
        self.assertEqual(row["first_seen"], "2026-11-29")
        self.assertEqual(row["date_method"], "linkedin_activity_id_undocumented")

    def test_company_page_benchmark(self):
        row = {"url": "https://it.linkedin.com/company/iguzzini",
               "content": "That's a wrap on LiGHT26. Two days at the Business Design Centre."}
        result = company_page_screen("iGuzzini", row)
        self.assertTrue(result["recap_benchmark_match"])
        self.assertFalse(result["uk_relevance_verified"])
        self.assertNotIn("content", result)
        self.assertIsNone(company_page_screen("ERCO", row))
        row["content"] = "Architectural lighting manufacturer."
        self.assertFalse(company_page_screen("iGuzzini", row)["recap_benchmark_match"])
