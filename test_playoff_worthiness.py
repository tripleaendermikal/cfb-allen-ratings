"""Tests for playoff worthiness resume counterfactual."""

from __future__ import annotations

import unittest

from cfb_rating.playoff_worthiness import (
    QUALITY_ANCHOR_OVERALL_RANKS,
    compute_playoff_worthiness,
    overall_anchor_team_ids,
    synthetic_quality_wins,
)
from cfb_rating.rating_algorithm import GameRecord


class PlayoffWorthinessTests(unittest.TestCase):
    def test_anchor_ranks_from_overall(self) -> None:
        team_ids = ["1", "2", "3", "4", "5", "6", "7", "8", "9", "10", "11", "12"]
        overall = {tid: float(13 - int(tid)) for tid in team_ids}
        anchors = overall_anchor_team_ids(team_ids, overall)
        self.assertEqual(anchors, ["1", "4", "8", "12"])

    def test_synthetic_includes_all_anchors_including_self(self) -> None:
        games = synthetic_quality_wins("4", ["1", "4", "8", "12"])
        self.assertEqual(len(games), 4)
        self.assertTrue(all(g.neutral_site for g in games))
        self.assertTrue(all(g.home_team_id == "4" and g.home_score > g.away_score for g in games))
        self.assertCountEqual(
            [g.away_team_id for g in games],
            ["1", "4", "8", "12"],
        )

    def test_worthiness_rank_improves_with_quality_wins(self) -> None:
        """Weak resume team moves up when given neutral wins vs top overall anchors."""
        team_ids = [str(i) for i in range(1, 13)]
        names = {tid: f"T{tid}" for tid in team_ids}
        overall = {tid: float(13 - int(tid)) for tid in team_ids}
        actual_resume = {tid: float(int(tid) - 7) for tid in team_ids}
        games = [
            GameRecord("12", "11", 10, 7, 0, 0, neutral_site=True),
        ]
        pw = compute_playoff_worthiness(
            team_ids, games, overall, actual_resume, names
        )
        self.assertEqual(
            overall_anchor_team_ids(team_ids, overall, names),
            ["1", "4", "8", "12"],
        )
        hypo, rank = pw["12"]
        self.assertGreater(hypo, actual_resume["12"])
        self.assertLess(rank, 12)


if __name__ == "__main__":
    unittest.main()