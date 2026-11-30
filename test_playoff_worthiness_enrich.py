"""Tests for viewer playoff worthiness backfill."""

import unittest

from cfb_rating.playoff_worthiness_enrich import (
    enrich_rankings_from_viewer_games,
    game_records_from_viewer_games,
)


class PlayoffWorthinessEnrichTests(unittest.TestCase):
    def test_game_records_filters_week_and_fbs(self) -> None:
        games = {
            "1": {
                "completed": True,
                "week": 2,
                "home_team_id": "10",
                "away_team_id": "20",
                "home_score": 24,
                "away_score": 17,
                "neutral_site": False,
            },
            "2": {
                "completed": True,
                "week": 3,
                "home_team_id": "10",
                "away_team_id": "20",
                "home_score": 10,
                "away_score": 7,
            },
        }
        fbs = frozenset({"10", "20"})
        w2 = game_records_from_viewer_games(games, fbs, 2)
        self.assertEqual(len(w2), 1)
        self.assertEqual(w2[0].week, 2)

    def test_enrich_writes_playoff_fields(self) -> None:
        games = {
            "1": {
                "completed": True,
                "week": 1,
                "home_team_id": "1",
                "away_team_id": "2",
                "home_score": 31,
                "away_score": 14,
                "neutral_site": True,
            },
        }
        rankings = {
            "by_week": {
                "1": [
                    {
                        "team_id": "1",
                        "team_name": "A",
                        "overall_margin": 5.0,
                        "resume_margin": 4.0,
                    },
                    {
                        "team_id": "2",
                        "team_name": "B",
                        "overall_margin": -1.0,
                        "resume_margin": -2.0,
                    },
                ]
            }
        }
        enrich_rankings_from_viewer_games(
            rankings, games, frozenset({"1", "2"}), only_if_missing=True
        )
        row = rankings["by_week"]["1"][0]
        self.assertIsNotNone(row.get("playoff_worthiness_resume_margin"))
        self.assertIsNotNone(row.get("playoff_worthiness_rank"))


if __name__ == "__main__":
    unittest.main()