import unittest
from datetime import date
from verified_social import integrate, verify, XAL_URL

class VerifiedSocialTests(unittest.TestCase):
    def test_verified_record_and_duplicate(self):
        row = dict(brand="XAL", source_url=XAL_URL, first_seen="2026-12-04")
        result = integrate({"items":[]}, {"candidates":[row,row]}, date(2026,12,4))
        self.assertEqual([item["published_at"] for item in result["items"]], ["2026-06-18"])
        self.assertEqual(integrate(result, {"candidates":[row]}, date(2026,12,4)), result)
        self.assertFalse(integrate(result, {"candidates":[row]}, date(2027,12,4))["items"])

    def test_source_verification(self):
        post = {"@type":"SocialMediaPosting","@id":XAL_URL,"datePublished":"2026-11-18T12:00:00Z",
                "author":{"@type":"Organization","url":"https://uk.linkedin.com/company/xal"},
                "articleBody":"Visit us at LiGHT26 in London."}
        self.assertEqual(verify("XAL",XAL_URL,[post])[0], "2026-11-18")
        for change in ({"datePublished":"5mo"}, {"articleBody":"London showroom"},
                       {"author":{"@type":"Organization","url":"https://uk.linkedin.com/company/other"}},
                       {"articleBody":"We are not exhibiting at LiGHT26 in London."}):
            self.assertIsNone(verify("XAL",XAL_URL,[{**post,**change}]))
