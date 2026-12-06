"""Playoff vs Bowls week labels on in-season schedule."""

from __future__ import annotations

import unittest

from cfb_in_season_postseason_weeks import (
    apply_in_season_postseason_weeks,
    in_season_week_labels,
    load_playoff_game_ids,
)


def _row(gid: str, season_type: str = "post-season", week: str = "1") -> dict[str, str]:
    return {
        "game_id": gid,
        "season_type": season_type,
        "week": week,
        "game_date_utc": "2026-12-20",
    }


class InSeasonPostseasonWeekTests(unittest.TestCase):
    def test_playoff_ids_include_first_round_from_config(self):
        ids = load_playoff_game_ids()
        self.assertIn("401874295", ids)

    def test_splits_postseason_into_playoff_and_bowls_weeks(self):
        rows = [
            {"game_id": "1", "season_type": "regular-season", "week": "14", "game_date_utc": "2026-11-29"},
            _row("401874295"),
            _row("401874403"),
            _row("401874322"),
        ]
        playoff_week, bowls_week, updated = apply_in_season_postseason_weeks(
            rows, season_year=2026
        )
        self.assertEqual(playoff_week, 15)
        self.assertEqual(bowls_week, 16)
        self.assertEqual(updated, 3)
        by_id = {r["game_id"]: r["week"] for r in rows if r["season_type"] == "post-season"}
        self.assertEqual(by_id["401874295"], "15")
        self.assertEqual(by_id["401874322"], "15")
        self.assertEqual(by_id["401874403"], "16")
        self.assertEqual(in_season_week_labels(15, 16), {"15": "Playoff", "16": "Bowls"})


if __name__ == "__main__":
    unittest.main()