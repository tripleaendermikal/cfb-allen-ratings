#!/usr/bin/env python3
"""Backfill playoff_worthiness_* fields in data/rankings.json and leaderboard.json."""

from __future__ import annotations

import json
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

import export_sim_data as esd  # noqa: E402
from export_in_season_data import merge_rankings_and_records  # noqa: E402
from cfb_rating.playoff_worthiness_enrich import enrich_rankings_from_viewer_games  # noqa: E402

DATA = REPO / "data"


def main() -> int:
    rankings_path = DATA / "rankings.json"
    games_path = DATA / "games.json"
    leaderboard_path = DATA / "leaderboard.json"
    teams_path = DATA / "teams.json"
    records_path = DATA / "records.json"

    rankings = json.loads(rankings_path.read_text(encoding="utf-8"))
    games = json.loads(games_path.read_text(encoding="utf-8"))
    leaderboard = json.loads(leaderboard_path.read_text(encoding="utf-8"))
    teams = json.loads(teams_path.read_text(encoding="utf-8"))
    records = json.loads(records_path.read_text(encoding="utf-8"))

    fbs_ids = frozenset(
        t["team_id"]
        for t in teams
        if esd.is_fbs_conference(t.get("conference", ""))
    )
    weeks = enrich_rankings_from_viewer_games(
        rankings, games, fbs_ids, only_if_missing=False
    )
    current_week = int(rankings.get("current_week") or 0)
    if current_week:
        merge_rankings_and_records(leaderboard, rankings, records, current_week)

    rankings_path.write_text(
        json.dumps(rankings, indent=2, sort_keys=False) + "\n",
        encoding="utf-8",
    )
    leaderboard_path.write_text(
        json.dumps(leaderboard, indent=2, sort_keys=False) + "\n",
        encoding="utf-8",
    )
    print(f"Updated {weeks} week(s); current_week={current_week}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())