"""Tests for 2025 in-state home-field residual helpers."""

from __future__ import annotations

import importlib.util
import sys
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent


def _load_analysis_module():
    path = REPO_ROOT / "scripts" / "analyze_same_state_home_field_2025.py"
    spec = importlib.util.spec_from_file_location("analyze_same_state_home_field_2025", path)
    mod = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod


class SameStateHomeFieldTests(unittest.TestCase):
    def test_residual_and_filters(self):
        mod = _load_analysis_module()
        overall = {
            "1": ("Home", 10.0),
            "2": ("Away", 5.0),
            "3": ("Other", 0.0),
        }
        games = [
            {
                "game_id": "g1",
                "week": "5",
                "neutral_site": "false",
                "home_team_id": "1",
                "away_team_id": "2",
                "home_team": "Home",
                "away_team": "Away",
                "home_points": "28",
                "away_points": "20",
            },
            {
                "game_id": "g2",
                "week": "5",
                "neutral_site": "true",
                "home_team_id": "1",
                "away_team_id": "2",
                "home_points": "28",
                "away_points": "20",
            },
            {
                "game_id": "g3",
                "week": "15",
                "neutral_site": "false",
                "home_team_id": "1",
                "away_team_id": "2",
                "home_points": "28",
                "away_points": "20",
            },
        ]
        import cfb_rating.fbs_team_us_states as states

        original = dict(states.FBS_TEAM_US_STATE)
        states.FBS_TEAM_US_STATE["1"] = "TX"
        states.FBS_TEAM_US_STATE["2"] = "TX"
        states.FBS_TEAM_US_STATE["3"] = "CA"
        try:
            rows = mod.build_game_table(games, overall, season=2025)
            self.assertEqual(len(rows), 1)
            g = rows[0]
            self.assertEqual(g.actual_margin, 8.0)
            self.assertEqual(g.neutral_expected, 5.0)
            self.assertEqual(g.residual, 3.0)
            self.assertTrue(g.same_state)
        finally:
            states.FBS_TEAM_US_STATE.clear()
            states.FBS_TEAM_US_STATE.update(original)


if __name__ == "__main__":
    unittest.main()