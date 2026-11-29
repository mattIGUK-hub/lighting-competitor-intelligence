import unittest
from social_discovery import candidate, canonical_post, DAILY_LIMIT, MONTHLY_LIMIT, BRANDS, QUERIES, searches_per_brand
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
        b=candidate("ERCO","https://www.linkedin.com/feed/update/urn:li:activity:1234567890123456789/","2026-11-30")
        self.assertEqual(a["id"],b["id"])
        self.assertIsNone(a["published_at"])
        self.assertEqual(a["review_status"],"unverified_social_candidate")
    def test_reject_nonpost(self):
        for url in ("https://linkedin.com.evil.example/posts/test","http://linkedin.com/posts/test","https://linkedin.com/company/erco","https://linkedin.com/in/user","https://linkedin.com/jobs/view/123","https://user@linkedin.com/posts/test"):
            self.assertIsNone(canonical_post(url))
