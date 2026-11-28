"""Validate FBS coaching change archive."""

from __future__ import annotations

import json
import unittest
from datetime import date
from pathlib import Path

REPO = Path(__file__).resolve().parent
JSON_PATH = REPO / "data" / "coaching_changes.json"
TEAMS_PATH = REPO / "data" / "teams.json"


class CoachingChangesTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.payload = json.loads(JSON_PATH.read_text(encoding="utf-8"))
        cls.teams = {t["team_id"] for t in json.loads(TEAMS_PATH.read_text(encoding="utf-8"))}

    def test_changes_non_empty(self) -> None:
        changes = self.payload.get("changes") or []
        self.assertGreaterEqual(len(changes), 100)

    def test_window_and_cycles(self) -> None:
        meta = self.payload["metadata"]
        self.assertEqual(meta["window_start"], "2021-09-01")
        self.assertEqual(meta["window_end"], "2026-01-15")
        cycles = {c["carousel_cycle"] for c in self.payload["changes"]}
        self.assertEqual(cycles, {2022, 2023, 2024, 2025, 2026})

    def test_team_ids_and_uniqueness(self) -> None:
        seen: set[tuple[int, str]] = set()
        for row in self.payload["changes"]:
            self.assertIn(row["team_id"], self.teams)
            key = (row["carousel_cycle"], row["team_id"])
            self.assertNotIn(key, seen, msg=f"Duplicate change: {key}")
            seen.add(key)
            d = date.fromisoformat(row["announcement_date"])
            self.assertGreaterEqual(d, date(2021, 9, 1))
            self.assertLessEqual(d, date(2026, 1, 15))

    def test_departure_initiator_rules(self) -> None:
        for row in self.payload["changes"]:
            reported = row["departure_reported"]
            initiator = row["departure_initiator"]
            if reported == "other":
                self.assertEqual(initiator, "involuntary")
            elif reported in ("fired", "dismissed", "contract_violation"):
                self.assertEqual(initiator, "voluntary")
            elif reported in ("resigned", "retired", "hired_away"):
                self.assertEqual(initiator, "involuntary")

    def test_build_reproduces_json(self) -> None:
        import build_coaching_changes

        built = build_coaching_changes.build()
        self.assertEqual(len(built["changes"]), len(self.payload["changes"]))


if __name__ == "__main__":
    unittest.main()