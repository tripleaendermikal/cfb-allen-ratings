"""Tests for athletics spend data and Model C coefficients."""

from __future__ import annotations

import unittest

from cfb_rating.athletics_spend import load_athletics_expenses_usd
from cfb_rating.preseason_resource_model import FEATURE_NAMES, load_resource_model, predict_margin
from scripts.preseason_regression import final_season_table


class PreseasonResourceModelTests(unittest.TestCase):
    def test_eada_expenses_cover_fbs_snapshot(self) -> None:
        expenses = load_athletics_expenses_usd()
        self.assertEqual(len(expenses), 128)
        self.assertGreater(expenses["194"], 200_000_000)
        self.assertLess(expenses["2433"], 30_000_000)

    def test_resource_model_json_matches_features(self) -> None:
        payload = load_resource_model()
        self.assertEqual(set(payload["coefficients"]), set(FEATURE_NAMES))
        self.assertEqual(payload["holdout_season"], 2025)
        self.assertGreater(payload["metrics"]["holdout_mae"], 0)

    def test_predict_margin_ohio_state_2025_holdout(self) -> None:
        margins: list[float] = []
        for year in (2021, 2022, 2023, 2024):
            table, _ = final_season_table(year)
            margins.append(table["194"])
        pred = predict_margin(
            "194",
            "Big Ten",
            (margins[0], margins[1], margins[2], margins[3]),
            target_season=2025,
        )
        table_2025, _ = final_season_table(2025)
        actual = table_2025["194"]
        self.assertLess(abs(pred - actual), 12.0)


if __name__ == "__main__":
    unittest.main()