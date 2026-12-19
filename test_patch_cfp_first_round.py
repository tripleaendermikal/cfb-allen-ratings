"""CFP first-round patch must not erase final scores."""

from __future__ import annotations

import unittest

from patch_cfp_first_round import build_perspective_row, row_is_completed


class PatchCfpFirstRoundTests(unittest.TestCase):
    def test_preserves_completed_scores_from_prior_row(self):
        prior = {
            "game_completed": "True",
            "team_score": "31",
            "opponent_score": "21",
            "team_yards": "332",
            "opponent_yards": "353",
        }
        row = build_perspective_row(
            {"week": "16"},
            {"team_id": "252", "team_name": "BYU Cougars", "conference": "Big 12", "team_fpi": "10"},
            {"team_id": "84", "team_name": "Indiana Hoosiers", "conference": "Big Ten", "team_fpi": "20"},
            game_id="401874295",
            game_date="2026-12-19",
            home_away="home",
            neutral_site="False",
            prior=prior,
        )
        self.assertTrue(row_is_completed(row))
        self.assertEqual(row["team_score"], "31")
        self.assertEqual(row["opponent_score"], "21")


if __name__ == "__main__":
    unittest.main()