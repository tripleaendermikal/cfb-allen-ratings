"""Coaching bumps track surplus analysis CSV."""

from __future__ import annotations

import json
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent


class CoachingSurplusConstantsTests(unittest.TestCase):
    def test_json_matches_module(self) -> None:
        from cfb_rating.coaching_adjustment import (
            COACHING_ADJ_INVOLUNTARY,
            COACHING_ADJ_VOLUNTARY,
            SURPLUS_CONSTANTS_JSON,
        )

        payload = json.loads(SURPLUS_CONSTANTS_JSON.read_text(encoding="utf-8"))
        self.assertEqual(COACHING_ADJ_VOLUNTARY, payload["voluntary_surplus"])
        self.assertEqual(COACHING_ADJ_INVOLUNTARY, payload["involuntary_surplus"])


if __name__ == "__main__":
    unittest.main()