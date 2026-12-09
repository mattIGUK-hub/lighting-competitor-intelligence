import unittest
from datetime import date
from unittest.mock import patch
import official_films as films

class OfficialFilmTests(unittest.TestCase):
    def test_location(self):
        self.assertFalse(films.screening("Project in London, Ontario","Contact our London office"))
        self.assertFalse(films.screening("International product launch","https://example.com/london-project"))
        self.assertTrue(films.screening("Project film","Lighting the London Aquatics Centre."))

    def test_personal_channel_brand_filter(self):
        rows=[("https://vimeo.com/123","London exhibition highlights","2026-12-01","")]
        with patch.object(films,"uploads",return_value=rows):
            health,found,seen=films.scan_channel(("iGuzzini","vimeo",258044881),date(2026,12,9))
        self.assertEqual(health["status"],"ok")
        self.assertFalse(found)
        self.assertEqual(len(seen),1)

    def test_outage_retention(self):
        day=date(2026,12,9)
        old=dict(url="https://vimeo.com/1",brand="iGuzzini",platform="vimeo",owner=258044881,published_at="2026-11-30")
        with patch.object(films,"uploads",side_effect=TimeoutError):
            latest=films.scan({"films":[old]},day)
        self.assertIn(old,latest["films"])
        self.assertIn("unavailable",{r["status"] for r in latest["channels"]})
