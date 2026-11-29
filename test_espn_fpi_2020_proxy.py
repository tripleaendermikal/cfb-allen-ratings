"""ESPN 2020 FPI proxy for Model B lag slot."""

from __future__ import annotations

import json
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent
JSON_PATH = REPO / "data" / "espn_fpi_2020_by_team_id.json"


class EspnFpi2020ProxyTests(unittest.TestCase):
    def test_json_present_and_team_count(self) -> None:
        self.assertTrue(JSON_PATH.is_file(), "run scripts/build_espn_fpi_2020_proxy.py")
        payload = json.loads(JSON_PATH.read_text(encoding="utf-8"))
        self.assertEqual(payload.get("season_year"), 2020)
        by_id = payload.get("by_team_id") or {}
        self.assertGreaterEqual(len(by_id), 120)

    def test_load_tables(self) -> None:
        from cfb_rating.espn_fpi_proxy import load_fpi_2020_tables

        margins, meta = load_fpi_2020_tables()
        self.assertGreaterEqual(len(margins), 120)
        tid = next(iter(margins))
        self.assertIsInstance(margins[tid], float)
        self.assertIn(tid, meta)


if __name__ == "__main__":
    unittest.main()