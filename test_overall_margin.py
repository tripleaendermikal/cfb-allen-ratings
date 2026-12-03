#!/usr/bin/env python3
"""Tests for Overall margin rating weights and blending."""

from __future__ import annotations

import json
import unittest
from pathlib import Path

from cfb_rating.in_season import (
    compute_overall_margin,
    compute_overall_margins_snapshot,
    overall_blend_weights,
    overall_component_weights,
)
from cfb_rating.overall_blend_by_games import (
    full_algorithm_at_fbs_games,
    overall_blend_weights_from_fit,
)


class OverallComponentWeightsTests(unittest.TestCase):
    def test_zero_games(self) -> None:
        self.assertEqual(overall_component_weights(0), (1.0, 0.0, 0.0))

    def test_one_game_base_weights(self) -> None:
        self.assertAlmostEqual(overall_component_weights(1)[0], 0.85)


class OverallBlendWeightsTests(unittest.TestCase):
    def test_zero_games(self) -> None:
        self.assertEqual(overall_blend_weights(0), (1.0, 0.0, 0.0))

    def test_ten_plus_is_algorithm_only(self) -> None:
        self.assertEqual(overall_blend_weights(10), (0.0, 0.0, 1.0))
        self.assertEqual(overall_blend_weights(15), (0.0, 0.0, 1.0))
        self.assertEqual(full_algorithm_at_fbs_games(), 10)

    def test_weights_match_committed_json(self) -> None:
        path = Path(__file__).resolve().parent / "data" / "overall_blend_by_fbs_games.json"
        payload = json.loads(path.read_text(encoding="utf-8"))
        for g_str, triple in payload["by_fbs_games"].items():
            g = int(g_str)
            w = overall_blend_weights_from_fit(g)
            self.assertAlmostEqual(w[0], triple[0], places=5)
            self.assertAlmostEqual(w[1], triple[1], places=5)
            self.assertAlmostEqual(w[2], triple[2], places=5)
            self.assertAlmostEqual(sum(w), 1.0, places=5)

    def test_one_game_from_fit(self) -> None:
        w = overall_blend_weights(1)
        self.assertAlmostEqual(w[0], 0.423568, places=4)
        self.assertGreater(w[1], 0.35)


class ComputeOverallMarginTests(unittest.TestCase):
    def test_zero_games_uses_preseason(self) -> None:
        self.assertAlmostEqual(
            compute_overall_margin(24.0, 0.0, 0.0, 0),
            24.0,
        )

    def test_blend_respects_weights(self) -> None:
        result = compute_overall_margin(30.0, 10.0, 20.0, 5)
        w_pre, w_some, w_algo = overall_blend_weights(5)
        expected = w_pre * 30.0 + w_some * 10.0 + w_algo * 20.0
        self.assertAlmostEqual(result, expected)

    def test_ten_plus_uses_algorithm_only(self) -> None:
        self.assertAlmostEqual(
            compute_overall_margin(30.0, 10.0, 20.0, 10),
            20.0,
        )


class OverallSnapshotTests(unittest.TestCase):
    def test_empty_games_equals_preseason(self) -> None:
        preseason = {"1": 25.0, "2": 15.0}
        margins = compute_overall_margins_snapshot(
            [],
            through_week=1,
            team_ids=["1", "2"],
            preseason_margins=preseason,
        )
        self.assertAlmostEqual(margins["1"], 25.0)
        self.assertAlmostEqual(margins["2"], 15.0)


if __name__ == "__main__":
    unittest.main()