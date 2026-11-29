"""Tests for coaching bumps on forward preseason projections."""

from __future__ import annotations

import unittest

from cfb_rating.coaching_adjustment import (
    COACHING_ADJ_INVOLUNTARY,
    COACHING_ADJ_VOLUNTARY,
    coaching_change_for_season,
    margin_adjustment,
    margin_adjustment_for_change,
)


class PreseasonCoachingTests(unittest.TestCase):
    def test_margin_adjustment_for_initiators(self) -> None:
        self.assertEqual(
            margin_adjustment_for_change({"departure_initiator": "voluntary"}),
            COACHING_ADJ_VOLUNTARY,
        )
        self.assertEqual(
            margin_adjustment_for_change({"departure_initiator": "involuntary"}),
            COACHING_ADJ_INVOLUNTARY,
        )
        self.assertGreater(COACHING_ADJ_VOLUNTARY, 0.0)
        self.assertLess(COACHING_ADJ_INVOLUNTARY, 0.0)
        self.assertEqual(margin_adjustment_for_change(None), 0.0)
        self.assertEqual(margin_adjustment_for_change({"departure_initiator": None}), 0.0)

    def test_coaching_change_matches_carousel_cycle(self) -> None:
        rows = [
            {"team_id": "2", "carousel_cycle": 2027, "departure_initiator": "voluntary"},
            {"team_id": "2", "carousel_cycle": 2026, "departure_initiator": "involuntary"},
        ]
        self.assertEqual(
            coaching_change_for_season("2", 2027, rows)["departure_initiator"],
            "voluntary",
        )
        self.assertEqual(
            coaching_change_for_season("2", 2026, rows)["departure_initiator"],
            "involuntary",
        )
        self.assertIsNone(coaching_change_for_season("2", 2028, rows))

    def test_margin_adjustment_helper(self) -> None:
        rows = [{"team_id": "99", "carousel_cycle": 2027, "departure_initiator": "involuntary"}]
        self.assertEqual(margin_adjustment("99", 2027, rows), COACHING_ADJ_INVOLUNTARY)
        self.assertEqual(margin_adjustment("99", 2026, rows), 0.0)


if __name__ == "__main__":
    unittest.main()