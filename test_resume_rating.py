#!/usr/bin/env python3
"""Tests for resume margin calibration."""

import unittest

from cfb_rating.clopper_pearson import clopper_pearson_midpoint
from cfb_rating.rating_algorithm import GameRecord
from cfb_rating.resume import (
    bayesian_win_pct,
    calibrate_resume_rating,
    calibrate_resume_to_target,
    expected_win_pct,
    forecast_target_win_pct,
    team_record_from_games,
)
from cfb_rating.win_prob import team_win_probability


def _game(
    home: str,
    away: str,
    home_score: float,
    away_score: float,
    *,
    neutral: bool = False,
) -> GameRecord:
    return GameRecord(
        home_team_id=home,
        away_team_id=away,
        home_score=home_score,
        away_score=away_score,
        home_yards=400.0,
        away_yards=400.0,
        neutral_site=neutral,
    )


class TestResumeRating(unittest.TestCase):
    def test_bayesian_win_pct(self):
        self.assertAlmostEqual(bayesian_win_pct(0, 0), 0.5)
        self.assertAlmostEqual(
            bayesian_win_pct(10, 12),
            clopper_pearson_midpoint(10, 12, confidence=0.5),
        )
        self.assertAlmostEqual(
            bayesian_win_pct(10, 10),
            (0.25**0.1 + 1.0) / 2.0,
        )

    def test_team_record_from_games(self):
        games = [_game("1", "2", 28, 14), _game("3", "1", 21, 24)]
        self.assertEqual(team_record_from_games(games, "1"), (2, 2))

    def test_expected_win_pct_matches_team_win_probability(self):
        games = [_game("194", "213", 35, 14, neutral=False)]
        overall = {"194": 10.0, "213": 0.0}
        resume = 12.0
        fast = expected_win_pct("194", resume, overall, games)
        home_r = resume
        away_r = overall["213"]
        slow = team_win_probability(
            "194", "194", "213", home_r, away_r, neutral_site=False
        )
        self.assertAlmostEqual(fast, slow, places=12)

    def test_higher_resume_raises_expected_win_pct(self):
        games = [_game("1", "2", 0, 0)]  # unused scores; only structure matters
        games[0] = _game("1", "2", 35, 10)
        overall = {"1": 10.0, "2": 0.0}
        low = expected_win_pct("1", 5.0, overall, games)
        high = expected_win_pct("1", 20.0, overall, games)
        self.assertGreater(high, low)

    def test_team_win_probability_home_favorite(self):
        p = team_win_probability("h", "h", "a", 15.0, 0.0, neutral_site=False)
        self.assertGreater(p, 0.5)

    def test_zero_games_returns_overall(self):
        overall = {"1": 12.5}
        result = calibrate_resume_rating("1", 12.5, 0, 0, overall, [])
        self.assertEqual(result, 12.5)

    def test_forecast_target_win_pct(self):
        self.assertAlmostEqual(
            forecast_target_win_pct(9.0, 12.0),
            clopper_pearson_midpoint(9, 12, confidence=0.5),
        )
        self.assertAlmostEqual(
            forecast_target_win_pct(6.0, 12.0),
            clopper_pearson_midpoint(6, 12, confidence=0.5),
        )
        self.assertAlmostEqual(
            forecast_target_win_pct(9.0, 9.0),
            clopper_pearson_midpoint(9, 9, confidence=0.5),
        )

    def test_calibration_moves_toward_forecast_target(self):
        games = [_game("1", "2", 35, 7), _game("1", "3", 42, 0)]
        overall = {"1": 5.0, "2": 0.0, "3": -5.0}
        target = forecast_target_win_pct(10.5, 12.0)
        resume = calibrate_resume_to_target("1", 5.0, target, overall, games)
        expected = expected_win_pct("1", resume, overall, games)
        self.assertLessEqual(abs(expected - target), 0.011)

    def test_calibration_moves_toward_bayesian(self):
        games = [_game("1", "2", 35, 7), _game("1", "3", 42, 0)]
        overall = {"1": 5.0, "2": 0.0, "3": -5.0}
        wins, gp = team_record_from_games(games, "1")
        target = bayesian_win_pct(wins, gp)
        resume = calibrate_resume_rating("1", 5.0, wins, gp, overall, games)
        expected = expected_win_pct("1", resume, overall, games)
        self.assertLessEqual(abs(expected - target), 0.011)

    def test_undefeated_tough_slate_calibrates_above_iteration_cap(self):
        """Old +0.01×1000 cap from Overall could not reach undefeated CP targets."""
        overall = {
            "u": 23.0,
            "e1": 30.0,
            "e2": 28.0,
            "e3": 22.0,
            "e4": 18.0,
        }
        games = [_game("u", f"o{i}", 35, 7, neutral=True) for i in range(12)]
        overall.update({f"o{i}": 5.0 for i in range(12)})
        wins, gp = team_record_from_games(games, "u")
        self.assertEqual((wins, gp), (12, 12))
        resume = calibrate_resume_rating("u", 23.0, wins, gp, overall, games)
        self.assertGreater(resume, 33.0)
        target = bayesian_win_pct(wins, gp)
        expected = expected_win_pct("u", resume, overall, games)
        self.assertLessEqual(abs(expected - target), 0.011)


if __name__ == "__main__":
    unittest.main()
