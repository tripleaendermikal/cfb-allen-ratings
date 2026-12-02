#!/usr/bin/env python3
"""Weekly logistic win model tests."""

from __future__ import annotations

import unittest

import numpy as np

from cfb_rating.weekly_logistic_win import (
    GameObservation,
    build_observations,
    fit_logistic_irls,
    fit_pooled,
    fit_week,
    hfa_indicators,
    observations_to_matrix,
)


class WeeklyLogisticWinTests(unittest.TestCase):
    def test_hfa_indicators(self) -> None:
        self.assertEqual(hfa_indicators(neutral=True, home_team_id="251", away_team_id="61"), (0.0, 0.0))
        self.assertEqual(hfa_indicators(neutral=False, home_team_id="251", away_team_id="2641"), (0.0, 1.0))
        self.assertEqual(hfa_indicators(neutral=False, home_team_id="251", away_team_id="61"), (1.0, 0.0))

    def test_synthetic_beta_recovery(self) -> None:
        rng = np.random.default_rng(42)
        beta_true = np.array([0.1, 0.2, 0.5, 0.35])
        n = 2500
        margin = rng.normal(0, 8, size=n)
        hfa_d = np.zeros(n)
        hfa_s = np.zeros(n)
        kind = rng.integers(0, 3, size=n)
        hfa_d[kind == 0] = 1.0
        hfa_s[kind == 1] = 1.0
        X = np.column_stack([np.ones(n), margin, hfa_d, hfa_s])
        p = 1.0 / (1.0 + np.exp(-(X @ beta_true)))
        y = (rng.random(n) < p).astype(float)
        beta_hat, stderr, converged = fit_logistic_irls(X, y)
        self.assertTrue(converged)
        np.testing.assert_allclose(beta_hat, beta_true, rtol=0.25, atol=0.15)

    def test_fit_week_from_synthetic_observations(self) -> None:
        rng = np.random.default_rng(7)
        obs: list[GameObservation] = []
        for _ in range(250):
            m = float(rng.normal(0, 6))
            d = float(rng.integers(0, 2))
            s = 1.0 - d if rng.random() < 0.2 else 0.0
            if d == 0 and s == 0:
                continue
            p = 1.0 / (1.0 + np.exp(-(0.05 + 0.18 * m + 0.4 * d + 0.25 * s)))
            win = 1 if rng.random() < p else 0
            obs.append(
                GameObservation(
                    season=2025,
                    week=5,
                    rating_week=4,
                    game_id="",
                    home_team_id="1",
                    away_team_id="2",
                    margin_home=m,
                    hfa_diff_state=d,
                    hfa_same_state=s,
                    home_win=win,
                )
            )
        fit = fit_week(obs, week=5, min_n=80, beta_hfa_diff=0.5, beta_hfa_same=0.35)
        self.assertIsNotNone(fit)
        assert fit is not None
        self.assertGreater(fit.params["beta_margin"], 0.02)

    def test_pregame_uses_prior_week_overall(self) -> None:
        from cfb_rating.weekly_logistic_win import load_weekly_overall

        overall = load_weekly_overall()
        obs, _ = build_observations([2024], max_week=14, pregame=True)
        w5 = next(x for x in obs if x.season == 2024 and x.week == 5)
        prior = overall.get((2024, 4))
        self.assertIsNotNone(prior)
        expected = prior[w5.home_team_id] - prior[w5.away_team_id]
        self.assertAlmostEqual(w5.margin_home, expected, places=4)
        self.assertEqual(w5.rating_week, 4)

    def test_committed_json_present(self) -> None:
        import json
        from pathlib import Path

        path = Path(__file__).resolve().parent / "data" / "weekly_logistic_win_model.json"
        self.assertTrue(path.is_file(), "run scripts/fit_weekly_logistic_win_model.py")
        payload = json.loads(path.read_text())
        self.assertEqual(payload["model_spec"]["intercept"], 0)
        self.assertTrue(payload["model_spec"]["hfa_constant_all_weeks"])
        g = payload["global_hfa"]
        by_week = payload["by_week"]
        for row in by_week:
            self.assertEqual(row["intercept"], 0.0)
            self.assertAlmostEqual(row["beta_hfa_diff"], g["beta_hfa_diff"], places=5)
            self.assertAlmostEqual(row["beta_hfa_same"], g["beta_hfa_same"], places=5)
            self.assertIn("beta_margin_smoothed", row)

    def test_smoothing_reduces_week10_spike(self) -> None:
        from cfb_rating.weekly_logistic_coeffs import attach_smoothed_margin

        rows = [
            {"week": 9, "beta_margin": 0.10, "se_beta_margin": 0.015},
            {"week": 10, "beta_margin": 0.072, "se_beta_margin": 0.010},
            {"week": 11, "beta_margin": 0.078, "se_beta_margin": 0.011},
        ]
        attach_smoothed_margin(rows, sigma=1.25)
        self.assertGreater(rows[1]["beta_margin_smoothed"], rows[1]["beta_margin"])


if __name__ == "__main__":
    unittest.main()