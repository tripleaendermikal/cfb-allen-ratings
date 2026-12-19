"""Title odds respect completed CFP bracket games."""

from __future__ import annotations

import unittest

from cfb_playoff_forced_results import forced_playoff_winners
from cfb_playoff_odds import championship_odds_exact


BRACKET_NAMES = [
    "Georgia Bulldogs",
    "Utah Utes",
    "Notre Dame Fighting Irish",
    "Wake Forest Demon Deacons",
    "Texas Longhorns",
    "Tennessee Volunteers",
    "Miami Hurricanes",
    "BYU Cougars",
    "Indiana Hoosiers",
    "Texas Tech Red Raiders",
    "Iowa Hawkeyes",
    "Boise State Broncos",
]


def _flat_ratings(value: float = 10.0) -> list[float]:
    return [value] * 12


class PlayoffForcedResultsTests(unittest.TestCase):
    def test_forced_r1_eliminates_loser(self):
        games = [
            {
                "game_id": "401874295",
                "home_away": "home",
                "game_completed": "true",
                "team_name": "BYU Cougars",
                "opponent_name": "Indiana Hoosiers",
                "team_score": "31",
                "opponent_score": "21",
            },
        ]
        forced = forced_playoff_winners(
            BRACKET_NAMES, games, playoff_game_ids=frozenset({"401874295"})
        )
        self.assertEqual(forced[frozenset({7, 8})], 7)

        baseline = championship_odds_exact(_flat_ratings())
        with_forced = championship_odds_exact(_flat_ratings(), forced_winners=forced)
        self.assertGreater(baseline[8], 0.0)
        self.assertEqual(with_forced[8], 0.0)
        self.assertGreater(with_forced[7], baseline[7])