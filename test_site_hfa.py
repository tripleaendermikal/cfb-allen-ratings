"""Tests for same-state site home field advantage."""

from __future__ import annotations

import unittest

from cfb_rating.site_hfa import (
    DEFAULT_SITE_HFA,
    SAME_STATE_SITE_HFA,
    home_field_points,
    same_state_home_game,
    win_probability_home,
)


class SiteHfaTests(unittest.TestCase):
    def test_same_state_detection(self):
        self.assertTrue(same_state_home_game("251", "2641"))  # Texas, Texas Tech
        self.assertFalse(same_state_home_game("251", "61"))

    def test_home_field_points(self):
        self.assertEqual(
            home_field_points(False, "home", "251", "2641"), SAME_STATE_SITE_HFA
        )
        self.assertEqual(
            home_field_points(False, "away", "251", "2641"), -SAME_STATE_SITE_HFA
        )
        self.assertEqual(
            home_field_points(False, "home", "251", "61"), DEFAULT_SITE_HFA
        )
        self.assertEqual(home_field_points(True, "home", "251", "2641"), 0.0)

    def test_same_state_lower_home_win_pct_at_equal_ratings(self):
        p_diff = win_probability_home(
            0.0, neutral_site=False, home_team_id="251", away_team_id="61"
        )
        p_same = win_probability_home(
            0.0, neutral_site=False, home_team_id="251", away_team_id="2641"
        )
        self.assertGreater(p_diff, p_same)


if __name__ == "__main__":
    unittest.main()