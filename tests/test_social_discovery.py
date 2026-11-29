import unittest
from social_discovery import candidate, canonical_post, DAILY_LIMIT, MONTHLY_LIMIT, BRANDS, QUERIES
class SocialDiscoveryTests(unittest.TestCase):
    def test_budget(self):
        self.assertEqual(len(QUERIES), 1)
        self.assertEqual(len(BRANDS)*len(QUERIES),DAILY_LIMIT)
        self.assertEqual(DAILY_LIMIT, len(BRANDS))
        self.assertEqual(MONTHLY_LIMIT, min(1000, len(BRANDS)*31))
        self.assertLessEqual(DAILY_LIMIT*31,MONTHLY_LIMIT)
    def test_post_identity(self):
        a=candidate("ERCO","https://uk.linkedin.com/posts/erco_lighting-activity-1234567890123456789-abc?trk=foo","2026-11-29")
        b=candidate("ERCO","https://www.linkedin.com/feed/update/urn:li:activity:1234567890123456789/","2026-11-30")
        self.assertEqual(a["id"],b["id"])
        self.assertIsNone(a["published_at"])
        self.assertEqual(a["review_status"],"unverified_social_candidate")
    def test_reject_nonpost(self):
        for url in ("https://linkedin.com.evil.example/posts/test","http://linkedin.com/posts/test","https://linkedin.com/company/erco","https://linkedin.com/in/user","https://linkedin.com/jobs/view/123","https://user@linkedin.com/posts/test"):
            self.assertIsNone(canonical_post(url))
