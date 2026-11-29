import unittest
from project_years import project_year_metadata, capture_project_year, qualify_project

class ProjectYearTests(unittest.TestCase):
    def test_labelled_year(self):
        self.assertEqual(project_year_metadata("<main><dt>Project date</dt><dd>2026</dd></main>")[0],2026)
        self.assertEqual(project_year_metadata("<p>Completed in 2027</p>")[0],2027)
    def test_no_guessed_year(self):
        self.assertIsNone(project_year_metadata("<p>Published 2026</p><footer>Copyright 2026</footer>")[0])
        self.assertIsNone(project_year_metadata("<p>Project date: 2026</p><p>Completion year: 2025</p>")[0])
    def test_qualification_and_transition(self):
        r={"source_url":"https://example.com/project","first_seen":"2026-10-30","uk_evidence":{"quote":"UK project"}}
        capture_project_year(r,"<p>Project year: 2026</p>")
        qualify_project(r,"2026-11-29")
        self.assertEqual(r["project_qualified_at"],"2026-11-29")
        qualify_project(r,"2027-01-01")
        self.assertEqual(r["project_qualified_at"],"2026-11-29")
    def test_previous_year_or_publication_rejected(self):
        for year,pub in [(2025,"2026-10-01"),(2026,"2025-10-01")]:
            r={"project_year":year,"project_year_source":"https://example.com/project","first_seen":"2026-11-29","published_at":pub,"uk_evidence":{"quote":"UK project"}}
            qualify_project(r,"2026-11-29")
            self.assertNotIn("project_qualified_at",r)
    def test_future_year(self):
        r={"project_year":2027,"project_year_source":"https://example.com/project","first_seen":"2027-01-03","uk_evidence":{"quote":"UK project"}}
        qualify_project(r,"2027-01-04")
        self.assertEqual(r["project_qualified_at"],"2027-01-04")
