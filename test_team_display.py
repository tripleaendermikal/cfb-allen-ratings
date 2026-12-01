"""School-only team labels for rankings tables."""

from __future__ import annotations

import json
import unittest
from pathlib import Path

from cfb_rating.team_display import team_name_school_only

DATA = Path(__file__).resolve().parent / "data"


class TeamDisplayTests(unittest.TestCase):
    def test_examples(self) -> None:
        cases = {
            "Ohio State Buckeyes": "Ohio State",
            "Notre Dame Fighting Irish": "Notre Dame",
            "North Carolina Tar Heels": "North Carolina",
            "Wake Forest Demon Deacons": "Wake Forest",
            "Georgia Tech Yellow Jackets": "Georgia Tech",
            "Louisiana Ragin' Cajuns": "Louisiana",
            "Miami (OH) RedHawks": "Miami (OH)",
            "NC State Wolfpack": "NC State",
            "Stanford Cardinal": "Stanford",
            "Texas A&M Aggies": "Texas A&M",
            "Nevada Wolf Pack": "Nevada",
        }
        for full, school in cases.items():
            with self.subTest(full=full):
                self.assertEqual(team_name_school_only(full), school)

    def test_fbs_names_shorten(self) -> None:
        teams = json.loads((DATA / "teams.json").read_text(encoding="utf-8"))
        for row in teams:
            name = row.get("team_name") or ""
            if not name or name == "TBD":
                continue
            short = team_name_school_only(name)
            self.assertTrue(short, msg=name)
            self.assertLess(len(short), len(name), msg=name)
            self.assertNotEqual(short.split()[-1], name.split()[-1], msg=name)


if __name__ == "__main__":
    unittest.main()