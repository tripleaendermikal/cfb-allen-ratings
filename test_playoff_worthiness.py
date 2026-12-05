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
from cfb_rating.resume import (
    _sides_for_team,
    bayesian_win_pct,
    calibrate_resume_rating,
    team_record_from_games,
)


class PlayoffWorthinessTests(unittest.TestCase):
    def test_anchor_ranks_from_overall(self) -> None:
        team_ids = ["1", "2", "3", "4", "5", "6", "7", "8", "9", "10", "11", "12"]
        overall = {tid: float(13 - int(tid)) for tid in team_ids}
        anchors = overall_anchor_team_ids(team_ids, overall)
        self.assertEqual(anchors, ["1", "4", "8", "12"])

    def test_synthetic_includes_all_anchors_including_self(self) -> None:
        anchors = ["1", "4", "8", "12"]
        games = synthetic_quality_wins("4", anchors)
        self.assertEqual(len(games), 4)
        self.assertTrue(all(g.neutral_site for g in games))
        self.assertTrue(all(g.home_team_id == "4" and g.home_score > g.away_score for g in games))
        self.assertCountEqual([g.away_team_id for g in games], anchors)

    def test_same_four_anchor_opponents_for_anchor_teams(self) -> None:
        """Georgia and Miami both get four synthetics vs the same anchor team IDs."""
        anchors = ["61", "251", "2390", "252"]
        geo = [g.away_team_id for g in synthetic_quality_wins("61", anchors)]
        mia = [g.away_team_id for g in synthetic_quality_wins("2390", anchors)]
        self.assertEqual(geo, anchors)
        self.assertEqual(mia, anchors)
        self.assertEqual(geo, mia)

    def test_repeat_opponent_real_and_synthetic_both_count(self) -> None:
        """A real game vs an anchor plus the synthetic rematch are separate games."""
        overall = {str(i): float(13 - i) for i in (1, 4, 8, 12)}
        anchors = ["1", "4", "8", "12"]
        real = GameRecord("12", "4", 10.0, 17.0, 100.0, 100.0, neutral_site=False)
        augmented = [real] + synthetic_quality_wins("12", anchors)
        wins, gp = team_record_from_games(augmented, "12")
        self.assertEqual(gp, 5)
        self.assertEqual(wins, 4)
        sides = _sides_for_team("12", augmented, overall)
        vs_four = sum(
            1
            for _is_home, _opp, game in sides
            if "4" in (game.home_team_id, game.away_team_id)
        )
        self.assertEqual(vs_four, 2)

        w_no_real, gp_no_real = team_record_from_games(
            synthetic_quality_wins("12", anchors), "12"
        )
        self.assertEqual(gp_no_real, 4)
        self.assertLess(
            bayesian_win_pct(wins, gp),
            bayesian_win_pct(w_no_real, gp_no_real),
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

    def test_hypothetical_exceeds_actual_for_elite_undefeated(self) -> None:
        """Undefeated teams need headroom above resume for four anchor wins to matter."""
        team_ids = [str(i) for i in range(1, 13)]
        names = {tid: f"T{tid}" for tid in team_ids}
        overall = {tid: 30.0 - float(int(tid)) for tid in team_ids}
        overall["5"] = 23.0
        games = [
            GameRecord("5", f"o{i}", 1.0, 0.0, 0.0, 0.0, neutral_site=True)
            for i in range(12)
        ]
        actual_resume = {
            tid: calibrate_resume_rating(
                tid,
                overall[tid],
                *team_record_from_games(
                    [g for g in games if tid in (g.home_team_id, g.away_team_id)], tid
                ),
                overall,
                [g for g in games if tid in (g.home_team_id, g.away_team_id)],
            )
            if tid == "5"
            else overall[tid] - 5.0
            for tid in team_ids
        }
        pw = compute_playoff_worthiness(
            team_ids, games, overall, actual_resume, names
        )
        hypo, _rank = pw["5"]
        self.assertGreater(hypo, actual_resume["5"] + 0.5)

if __name__ == "__main__":
    unittest.main()