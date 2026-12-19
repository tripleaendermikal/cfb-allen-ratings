"""Primary nav shows only Rankings + Conferences; other pages live under More."""

import re
import unittest

from app import create_app


class NavMoreTests(unittest.TestCase):
    def setUp(self):
        self.client = create_app().test_client()

    def test_primary_nav_is_rankings_and_conferences_only(self):
        resp = self.client.get("/")
        self.assertEqual(resp.status_code, 200)
        html = resp.get_data(as_text=True)
        primary = re.search(
            r'<nav class="nav-primary"[^>]*>(.*?)</nav>',
            html,
            re.DOTALL,
        )
        self.assertIsNotNone(primary)
        inner = primary.group(1)
        self.assertIn("Rankings", inner)
        self.assertIn("Conferences", inner)
        self.assertNotIn("Schedule", inner)
        self.assertNotIn("Bracket", inner)
        self.assertNotIn("How it works", inner)

    def test_more_panel_includes_schedule_bracket_methodology(self):
        resp = self.client.get("/")
        html = resp.get_data(as_text=True)
        panel = re.search(
            r'class="nav-more-panel"[^>]*>(.*?)</div>',
            html,
            re.DOTALL,
        )
        self.assertIsNotNone(panel)
        inner = panel.group(1)
        self.assertIn("Schedule", inner)
        self.assertIn("Bracket", inner)
        self.assertIn("How it works", inner)


if __name__ == "__main__":
    unittest.main()