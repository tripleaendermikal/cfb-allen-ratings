#!/usr/bin/env python3
"""Tests for on-disk pipeline caches."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from cfb_rating.pipeline_cache import load_pickle, save_pickle
from cfb_rating.sim_resume import build_sim_season_games, build_sim_season_index


class PipelineCacheTests(unittest.TestCase):
    def test_roundtrip_and_key_mismatch(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "cache.pickle"
            key = {"a": 1}
            save_pickle(path, key, {"ok": True})
            self.assertEqual(load_pickle(path, key)["ok"], True)
            self.assertIsNone(load_pickle(path, {"a": 2}))

    def test_season_index_matches_build_sim_season_games(self) -> None:
        rows = [
            {
                "game_id": "g1",
                "team_id": "1",
                "opponent_id": "2",
                "home_away": "home",
                "neutral_site": "false",
                "week": "1",
                "sim_0001": "1",
                "sim_0002": "0",
            },
            {
                "game_id": "g1",
                "team_id": "2",
                "opponent_id": "1",
                "home_away": "away",
                "sim_0001": "0",
                "sim_0002": "1",
            },
        ]
        ids = frozenset({"1", "2"})
        index = build_sim_season_index(rows, ["sim_0001", "sim_0002"], fbs_team_ids=ids)
        for col in ("sim_0001", "sim_0002"):
            from_index = index.records_for(col)
            direct = build_sim_season_games(rows, col, fbs_team_ids=ids)
            self.assertEqual(len(from_index), len(direct))
            self.assertEqual(from_index[0].home_team_id, direct[0].home_team_id)
            self.assertEqual(from_index[0].home_score, direct[0].home_score)


if __name__ == "__main__":
    unittest.main()
