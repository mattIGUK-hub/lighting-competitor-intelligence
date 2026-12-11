import unittest

from marketing_activity_collector import trade_press_rows


class TradePressTests(unittest.TestCase):
    def test_filters_and_dates_review_leads(self):
        source = {"brand": "ERCO", "domain": "example.org", "paths": ["/"],
                  "name": "Lighting journal", "scope": "UK trade coverage"}
        def post(text, year=2026, host="example.org"):
            return {"link": f"https://{host}/design-roadshow/",
                    "title": {"rendered": "Design roadshow"},
                    "date_gmt": f"{year}-04-01T12:00:00",
                    "content": {"rendered": "<p>" + text + "</p>"}}
        body = "ERCO exhibited its latest lighting designs at the design exhibition in London this spring."
        sample = [post(body), post(body.replace("ERCO", "SERCO")),
                  post(body.replace("London", "Vienna")), post(body, 2023),
                  post(body, host="elsewhere.org")]
        rows = trade_press_rows(sample, source, "2026-12-11")
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["published_at"], "2026-04-01")
        self.assertEqual(rows[0]["source_type"], "trade_press")
        self.assertEqual(rows[0]["review_status"], "needs_review")
