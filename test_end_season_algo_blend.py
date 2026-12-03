#!/usr/bin/env python3
"""Sanity checks for end-season blend analysis output."""

from __future__ import annotations

import json
import unittest
from pathlib import Path


class EndSeasonBlendTests(unittest.TestCase):
    def test_committed_weights_sum_to_100(self) -> None:
        path = Path(__file__).resolve().parent / "data" / "end_season_algo_blend_by_week.json"
        self.assertTrue(path.is_file(), "run scripts/analyze_end_season_algo_blend_by_week.py")
        payload = json.loads(path.read_text(encoding="utf-8"))
        for row in payload["by_week"]:
            if row.get("skipped"):
                continue
            total = (
                row["pct_preseason"]
                + row["pct_some_preseason"]
                + row["pct_no_preseason"]
            )
            self.assertAlmostEqual(total, 100.0, places=1)
            self.assertGreaterEqual(row["w_preseason"], 0.0)
            self.assertGreaterEqual(row["w_some_preseason"], 0.0)
            self.assertGreaterEqual(row["w_no_preseason"], 0.0)


if __name__ == "__main__":
    unittest.main()