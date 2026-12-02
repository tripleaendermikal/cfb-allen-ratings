#!/usr/bin/env python3
"""Tests for weekly logistic production coefficients."""

from __future__ import annotations

import unittest

from cfb_rating.weekly_logistic_coeffs import (
    attach_smoothed_margin,
    beta_margin_for_week,
    global_hfa_log_odds,
    production_beta_table,
    smooth_beta_margin_weekly,
)
from cfb_rating.site_hfa import win_probability_home


class WeeklyLogisticCoeffsTests(unittest.TestCase):
    def test_smooth_is_between_neighbors(self) -> None:
        weeks = [9, 10, 11]
        betas = [0.10, 0.072, 0.078]
        ses = [0.015, 0.01, 0.011]
        smooth = smooth_beta_margin_weekly(weeks, betas, ses, sigma=1.25)
        self.assertGreater(smooth[1], betas[1])
        self.assertLess(smooth[1], betas[0])

    def test_committed_json_has_smoothed_and_global_hfa(self) -> None:
        table = production_beta_table()
        self.assertGreater(len(table), 10)
        self.assertAlmostEqual(beta_margin_for_week(10), table[10], places=6)
        diff, same = global_hfa_log_odds()
        self.assertGreater(diff, 0.2)
        self.assertGreater(same, 0.0)

    def test_week_specific_beta_changes_win_prob(self) -> None:
        p_early = win_probability_home(
            5.0,
            neutral_site=False,
            home_team_id="251",
            away_team_id="61",
            game_week=1,
        )
        p_late = win_probability_home(
            5.0,
            neutral_site=False,
            home_team_id="251",
            away_team_id="61",
            game_week=10,
        )
        self.assertNotAlmostEqual(p_early, p_late, places=3)


if __name__ == "__main__":
    unittest.main()