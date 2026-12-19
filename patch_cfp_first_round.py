#!/usr/bin/env python3
"""Patch ESPN TBD placeholders with the announced CFP first-round matchups."""

from __future__ import annotations

import argparse
import csv
import json
import sys
from pathlib import Path

from cfb_paths import REPO_ROOT, data_root
from cfb_rating.team_display import team_name_school_only

DEFAULT_GAMES = data_root() / "cfb_2026_fbs_games_with_fpi.csv"
DEFAULT_CONFIG = REPO_ROOT / "data" / "playoff_revealed_field.json"
WEEK = "1"
SEASON_TYPE = "post-season"
RESULT_FIELDS = (
    "team_score",
    "opponent_score",
    "game_completed",
    "team_yards",
    "opponent_yards",
)


def row_is_completed(row: dict[str, str]) -> bool:
    return (row.get("game_completed") or "").strip().lower() in {"true", "1", "yes"}


def copy_result_from_prior(row: dict[str, str], prior: dict[str, str] | None) -> None:
    if not prior or not row_is_completed(prior):
        return
    for key in RESULT_FIELDS:
        if prior.get(key) not in (None, ""):
            row[key] = prior[key]


def load_first_round_games(cfg_path: Path) -> list[dict[str, str]]:
    data = json.loads(cfg_path.read_text(encoding="utf-8"))
    games = data.get("first_round_games") or []
    if not games:
        raise SystemExit(f"No first_round_games in {cfg_path}")
    return games


def team_rows_by_id(rows: list[dict[str, str]]) -> dict[str, dict[str, str]]:
    by_id: dict[str, dict[str, str]] = {}
    for row in rows:
        tid = (row.get("team_id") or "").strip()
        if tid and tid not in ("-1", "-2") and tid not in by_id:
            by_id[tid] = row
    return by_id


def resolve_team_id(by_school: dict[str, str], school: str, rows_by_id: dict) -> str:
    if school in by_school:
        return by_school[school]
    for tid, row in rows_by_id.items():
        if team_name_school_only(row.get("team_name", "")) == school:
            by_school[school] = tid
            return tid
    raise KeyError(school)


def build_perspective_row(
    template: dict[str, str],
    team_row: dict[str, str],
    opp_row: dict[str, str],
    *,
    game_id: str,
    game_date: str,
    home_away: str,
    neutral_site: str,
    prior: dict[str, str] | None = None,
) -> dict[str, str]:
    row = {k: template.get(k, "") for k in template}
    row.update(
        {
            "game_id": game_id,
            "season_year": "2026",
            "game_date": game_date,
            "week": template.get("week") or WEEK,
            "season_type": SEASON_TYPE,
            "team_id": team_row["team_id"],
            "team_name": team_row["team_name"],
            "conference": team_row.get("conference", ""),
            "opponent_id": opp_row["team_id"],
            "opponent_name": opp_row["team_name"],
            "home_away": home_away,
            "neutral_site": neutral_site,
            "team_fpi": team_row.get("team_fpi", ""),
            "opponent_fpi": opp_row.get("team_fpi", ""),
            "team_score": "0",
            "opponent_score": "0",
            "game_completed": "False",
        }
    )
    copy_result_from_prior(row, prior)
    return row


def patch_game(
    rows: list[dict[str, str]],
    rows_by_id: dict[str, dict[str, str]],
    by_school: dict[str, str],
    spec: dict,
) -> int:
    game_id = str(spec["game_id"]).strip()
    game_date = str(spec.get("game_date") or "").strip()
    home_school = str(spec["home_school"]).strip()
    away_school = str(spec["away_school"]).strip()
    home_id = resolve_team_id(by_school, home_school, rows_by_id)
    away_id = resolve_team_id(by_school, away_school, rows_by_id)
    home_row = rows_by_id[home_id]
    away_row = rows_by_id[away_id]

    indices = [i for i, r in enumerate(rows) if (r.get("game_id") or "").strip() == game_id]
    if len(indices) != 2:
        raise RuntimeError(f"expected 2 rows for game_id {game_id}, found {len(indices)}")

    template = rows[indices[0]]
    priors = {
        (rows[i].get("home_away") or "").strip().lower(): rows[i] for i in indices
    }
    new_rows = [
        build_perspective_row(
            template,
            home_row,
            away_row,
            game_id=game_id,
            game_date=game_date,
            home_away="home",
            neutral_site="False",
            prior=priors.get("home"),
        ),
        build_perspective_row(
            template,
            away_row,
            home_row,
            game_id=game_id,
            game_date=game_date,
            home_away="away",
            neutral_site="False",
            prior=priors.get("away"),
        ),
    ]
    for i, new_row in zip(sorted(indices, reverse=True), new_rows):
        for key, val in new_row.items():
            rows[i][key] = val
    return 1


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("games_csv", nargs="?", type=Path, default=DEFAULT_GAMES)
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG)
    parser.add_argument("-o", "--output", type=Path, default=None)
    args = parser.parse_args()

    if not args.games_csv.is_file():
        print(f"Input not found: {args.games_csv}", file=sys.stderr)
        return 1
    if not args.config.is_file():
        print(f"Config not found: {args.config}", file=sys.stderr)
        return 1

    games = load_first_round_games(args.config)
    out_path = args.output or args.games_csv

    with args.games_csv.open(newline="", encoding="utf-8-sig") as f:
        reader = csv.DictReader(f)
        fieldnames = list(reader.fieldnames or [])
        rows = list(reader)

    rows_by_id = team_rows_by_id(rows)
    by_school: dict[str, str] = {}
    patched = 0
    for spec in games:
        patched += patch_game(rows, rows_by_id, by_school, spec)

    with out_path.open("w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)

    print(f"Patched {patched} CFP first-round game(s) -> {out_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())