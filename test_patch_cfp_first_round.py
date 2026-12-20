"""CFP first-round patch must not erase final scores."""

from __future__ import annotations

import unittest

from patch_cfp_first_round import (
    build_perspective_row,
    game_needs_team_patch,
    neutral_site_flag,
    row_is_completed,
)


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

    def test_detects_tbd_quarterfinal_row(self):
        rows = [
            {
                "game_id": "401874299",
                "team_id": "254",
                "team_name": "Utah Utes",
                "opponent_id": "-2",
                "opponent_name": "TBD",
            },
            {
                "game_id": "401874299",
                "team_id": "-2",
                "team_name": "TBD",
                "opponent_id": "254",
                "opponent_name": "Utah Utes",
            },
        ]
        self.assertTrue(game_needs_team_patch(rows, "401874299"))

    def test_neutral_site_flag_from_spec(self):
        self.assertEqual(neutral_site_flag({"neutral_site": True}), "True")
        self.assertEqual(neutral_site_flag({}), "False")


if __name__ == "__main__":
    unittest.main()