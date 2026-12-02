"""Tests for CCG opponent overrides."""

from __future__ import annotations

import unittest

from cfb_ccg_opponent_overrides import apply_ccg_opponent_overrides


class CcgOpponentOverrideTests(unittest.TestCase):
    def test_applies_home_row_opponent(self) -> None:
        rows = [
            {
                "game_id": "401874049",
                "home_away": "home",
                "team_id": "167",
                "opponent_id": "-2",
                "opponent_name": "TBD",
            }
        ]
        applied = apply_ccg_opponent_overrides(rows)
        self.assertEqual(applied, ["401874049"])
        self.assertEqual(rows[0]["opponent_id"], "2449")
        self.assertEqual(rows[0]["opponent_name"], "North Dakota State Bison")


if __name__ == "__main__":
    unittest.main()