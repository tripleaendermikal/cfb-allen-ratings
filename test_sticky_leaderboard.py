"""Leaderboard sticky rank/team column markup."""

import unittest

from app import create_app


class StickyLeaderboardTests(unittest.TestCase):
    def setUp(self):
        self.client = create_app().test_client()

    def test_leaderboard_has_sticky_leader_class(self):
        resp = self.client.get("/")
        self.assertEqual(resp.status_code, 200)
        self.assertIn("data-table--sticky-leader", resp.get_data(as_text=True))
        self.assertIn("stickyLeaderboardColumns", resp.get_data(as_text=True))
        html = resp.get_data(as_text=True)
        self.assertIn("Ohio State</a>", html)
        self.assertNotIn("Ohio State Buckeyes</a>", html)


if __name__ == "__main__":
    unittest.main()