import unittest
from asset_discovery import discover_assets

SOURCE = {"brand":"ERCO","url":"https://www.erco.com/gb/erco-united-kingdom/",
          "domain":"erco.com","asset_uk_focus":True}

class AssetDiscoveryTests(unittest.TestCase):
    def test_named_pdf_and_landing_page_are_unscored(self):
        rows=discover_assets([("/media/uk-lighting-guide.pdf","UK lighting guide"),
              ("/gb/education-lighting-brochure/","Learn more")],SOURCE,"2026-11-29")
        self.assertEqual(len(rows),2)
        self.assertTrue(all(r["published_at"] is None and r["review_status"]=="unverified_asset_candidate" for r in rows))

    def test_reject_global_generic_untrusted_and_excluded(self):
        rows=discover_assets([("/global-product-brochure.pdf","Global product brochure"),
             ("/media/technical-datasheets.pdf","Technical datasheets"),
             ("/media/uk-newsletter.pdf","UK newsletter"),
             ("/brochures/","Brochures"),("https://fake.example/uk-lighting-guide.pdf","UK lighting guide")],
             SOURCE,"2026-11-29")
        self.assertEqual(rows,[])

    def test_global_source_requires_explicit_uk_lead(self):
        source={**SOURCE,"asset_uk_focus":False}
        rows=discover_assets([("/media/lighting-guide.pdf","Lighting guide"),
             ("/media/uk-lighting-guide.pdf","UK lighting guide")],source,"2026-11-29")
        self.assertEqual(len(rows),1)
        self.assertEqual(rows[0]["title"],"UK lighting guide")
