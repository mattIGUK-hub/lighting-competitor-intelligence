import unittest
from social_uk_screen import screen_uk

class UKScreenTests(unittest.TestCase):
    def test_possible_context_is_never_verified(self):
        r = screen_uk("", "Our lighting installation in Manchester is complete.")
        self.assertEqual(r["uk_screen_status"], "possible_uk_activity")
        self.assertEqual(r["uk_location_terms"], ["manchester"])
        self.assertFalse(r["uk_relevance_verified"])
    def test_missing_or_generic(self):
        self.assertEqual(screen_uk()["uk_screen_status"], "no_excerpt")
        for title, content in (("UK", "Our new showroom"), ("Product UK123", "project"), ("", "A global project in Milan."), ("", "UK. We have an exhibition in Paris.")):
            self.assertEqual(screen_uk(title, content)["uk_screen_status"], "no_clear_uk_context")
    def test_possible_overseas_context_stays_unverified(self):
        self.assertFalse(screen_uk("", "Our UK team visited an exhibition in Paris.")["uk_relevance_verified"])
