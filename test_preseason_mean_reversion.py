"""Mean-reversion analysis artifact sanity checks."""

from __future__ import annotations

import json
import unittest
from pathlib import Path

from cfb_paths import REPO_ROOT


class PreseasonMeanReversionTests(unittest.TestCase):
    def test_metrics_json_exists(self) -> None:
        path = REPO_ROOT / "data" / "preseason_mean_reversion.json"
        self.assertTrue(path.is_file(), "Run scripts/analyze_preseason_mean_reversion.py first")
        data = json.loads(path.read_text(encoding="utf-8"))
        m = data["metrics"]
        self.assertGreater(m["holdout_n"], 100)
        self.assertIn("mae_holdout_2025", m)


if __name__ == "__main__":
    unittest.main()