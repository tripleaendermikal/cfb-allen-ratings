"""Revealed committee picks constrain the playoff field."""

from __future__ import annotations

import unittest

from cfb_playoff_elig import elig_by_team_id_for_col, eligibility_count
from cfb_playoff_revealed_field import (
    announced_row_indices,
    compute_column_eligibility_revealed,
)

ANNOUNCED = [
    "Georgia",
    "Utah",
    "Texas",
    "Notre Dame",
    "Tennessee",
    "Wake Forest",
    "Texas Tech",
    "BYU",
    "Iowa",
    "Miami",
]


def _espn_rows():
    return [
        {"team_id": "61", "team_name": "Georgia Bulldogs", "conference": "SEC"},
        {"team_id": "254", "team_name": "Utah Utes", "conference": "Big 12"},
        {"team_id": "251", "team_name": "Texas Longhorns", "conference": "SEC"},
        {"team_id": "87", "team_name": "Notre Dame Fighting Irish", "conference": "FBS Indep."},
        {"team_id": "2633", "team_name": "Tennessee Volunteers", "conference": "SEC"},
        {"team_id": "154", "team_name": "Wake Forest Demon Deacons", "conference": "ACC"},
        {"team_id": "2641", "team_name": "Texas Tech Red Raiders", "conference": "Big 12"},
        {"team_id": "252", "team_name": "BYU Cougars", "conference": "Big 12"},
        {"team_id": "2294", "team_name": "Iowa Hawkeyes", "conference": "Big Ten"},
        {"team_id": "2390", "team_name": "Miami Hurricanes", "conference": "ACC"},
        {"team_id": "2483", "team_name": "Oregon Ducks", "conference": "Big Ten"},
        {"team_id": "235", "team_name": "Memphis Tigers", "conference": "American"},
        {"team_id": "130", "team_name": "Michigan Wolverines", "conference": "Big Ten"},
    ]


class PlayoffRevealedFieldTests(unittest.TestCase):
    def test_announced_indices_cover_ten_schools(self):
        idx = announced_row_indices(_espn_rows(), ANNOUNCED)
        self.assertEqual(len(idx), 10)

    def test_field_is_announced_plus_big_ten_and_g6(self):
        source = _espn_rows()
        for row in source:
            row["sim_0001"] = "10"
        conf_champs = {"sim_0001": {"Big Ten": "2483"}}
        g6_pts = {
            "235": {"sim_0001": 100},
            "130": {"sim_0001": 0},
        }
        out = [{**row, "sim_0001": 0} for row in source]
        compute_column_eligibility_revealed(
            out,
            source,
            "sim_0001",
            conf_champs,
            ANNOUNCED,
            sos_by_team_id={},
            g6_points_by_team_id=g6_pts,
        )
        self.assertEqual(eligibility_count(out, "sim_0001"), 12)
        elig = elig_by_team_id_for_col(out, "sim_0001")
        self.assertEqual(elig["2483"], 1)
        self.assertEqual(elig["235"], 1)
        for tid in ("61", "254", "251", "87", "2633", "154", "2641", "252", "2294", "2390"):
            self.assertEqual(elig[tid], 1)


if __name__ == "__main__":
    unittest.main()