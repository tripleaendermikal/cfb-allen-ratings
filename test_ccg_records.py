#!/usr/bin/env python3
"""Tests for conference championship game record adjustments."""

import unittest

from cfb_conf_championship import apply_ccg_win_deltas_to_wins, ccg_participants_by_col
from export_sim_data import build_sim_records_by_team_col


class TestCcgRecords(unittest.TestCase):
    def test_ccg_participants(self):
        finalists = {
            "sim_0001": {"SEC": ["1", "2"], "ACC": ["3", "4"]},
        }
        parts = ccg_participants_by_col(finalists, ["sim_0001"])
        self.assertEqual(parts["sim_0001"], {"1", "2", "3", "4"})

    def test_apply_ccg_win_delta(self):
        wins = {"10": {"sim_0001": 11}}
        apply_ccg_win_deltas_to_wins(
            wins,
            {"sim_0001": {"SEC": "10"}},
            {"sim_0001": {"SEC": ["10", "20"]}},
            ["sim_0001"],
        )
        self.assertEqual(wins["10"]["sim_0001"], 12)
        self.assertEqual(wins.get("20", {}).get("sim_0001", 11), 11)

    def test_apply_ccg_skip_resolved_schedule(self):
        wins = {"10": {"sim_0001": 12}}
        apply_ccg_win_deltas_to_wins(
            wins,
            {"sim_0001": {"SEC": "10"}},
            {"sim_0001": {"SEC": ["10", "20"]}},
            ["sim_0001"],
            skip_confs_with_scheduled_ccg=frozenset({"SEC"}),
        )
        self.assertEqual(wins["10"]["sim_0001"], 12)

    def test_build_sim_records_skip_scheduled_sec_ccg(self):
        records_rows = [
            {"team_id": "251", "sim_0001": "10"},
            {"team_id": "61", "sim_0001": "11"},
        ]
        game_rows = [
            {"team_id": "251", "game_id": f"g{i}", "sim_0001": "1"}
            for i in range(12)
        ]
        game_rows.append(
            {"team_id": "251", "game_id": "ccg", "week": "14", "sim_0001": "0"}
        )
        game_rows += [
            {"team_id": "61", "game_id": f"g{i}", "sim_0001": "1"} for i in range(12)
        ]
        game_rows.append(
            {"team_id": "61", "game_id": "ccg", "week": "14", "sim_0001": "1"}
        )
        finalists = {"sim_0001": {"SEC": ["251", "61"]}}
        champions = {"sim_0001": {"SEC": "61"}}
        conf_by_id = {"251": "SEC", "61": "SEC"}
        by_team = build_sim_records_by_team_col(
            records_rows,
            ["sim_0001"],
            game_rows,
            champions,
            finalists,
            conf_by_id=conf_by_id,
            skip_confs_with_scheduled_ccg=frozenset({"SEC"}),
        )
        self.assertEqual(by_team["251"]["sim_0001"], (10, 3))

    def test_build_sim_records_includes_ccg_loss(self):
        records_rows = [
            {"team_id": "1", "sim_0001": "13"},
            {"team_id": "2", "sim_0001": "12"},
        ]
        game_rows = [{"team_id": "1", "sim_0001": "1"} for _ in range(12)]
        game_rows += [{"team_id": "2", "sim_0001": "1"} for _ in range(12)]
        finalists = {"sim_0001": {"SEC": ["1", "2"]}}
        champions = {"sim_0001": {"SEC": "1"}}
        by_team = build_sim_records_by_team_col(
            records_rows,
            ["sim_0001"],
            game_rows,
            champions,
            finalists,
        )
        self.assertEqual(by_team["1"]["sim_0001"], (13, 0))
        self.assertEqual(by_team["2"]["sim_0001"], (12, 1))


if __name__ == "__main__":
    unittest.main()
