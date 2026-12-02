#!/usr/bin/env python3
"""Model B preseason blended CSV writer."""

from __future__ import annotations

import csv
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent


class WritePreseasonModelBlendedTests(unittest.TestCase):
    def test_write_season_csv_columns_and_sort(self) -> None:
        from scripts.write_preseason_model_blended import write_season

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write_season(2025, root=root, mirror_committed=False, apply_coaching=True)
            path = root / "Preseason_2025_blended.csv"
            self.assertTrue(path.is_file())
            with path.open(encoding="utf-8-sig", newline="") as handle:
                rows = list(csv.DictReader(handle))
            self.assertGreaterEqual(len(rows), 120)
            margins = [float(r["combined_FPI"]) for r in rows]
            self.assertEqual(margins, sorted(margins, reverse=True))
            self.assertIn("Team Proper Name", rows[0])

    def test_export_prefers_committed_preseason_blended(self) -> None:
        from export_previous_years import default_paths_for_season

        paths = default_paths_for_season(2025)
        pre = paths["preseason"]
        self.assertEqual(pre.parent.name, "preseason_blended")
        self.assertTrue(pre.is_file(), "run scripts/write_preseason_model_blended.py")


if __name__ == "__main__":
    unittest.main()