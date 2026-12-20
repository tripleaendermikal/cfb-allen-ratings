#!/usr/bin/env python3
"""Patch CFP bracket games: first round from config, later rounds from config + ESPN."""

from __future__ import annotations

import argparse
import csv
import json
import sys
from pathlib import Path

from cfb_paths import REPO_ROOT, data_root
from cfb_rating.team_display import team_name_school_only

DEFAULT_GAMES = data_root() / "cfb_2026_fbs_games_with_fpi.csv"
DEFAULT_IN_SEASON_GAMES = (
    data_root() / "cfb_2026_in_season_fbs_games_with_fpi.csv"
)
DEFAULT_IN_SEASON_SIM = (
    data_root() / "cfb_2026_in_season_fbs_games_with_fpi_simulated.csv"
)
DEFAULT_CONFIG = REPO_ROOT / "data" / "playoff_revealed_field.json"
PLACEHOLDER_TEAM_IDS = frozenset({"-1", "-2"})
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


def load_patch_specs(cfg_path: Path) -> tuple[list[dict], frozenset[str]]:
    data = json.loads(cfg_path.read_text(encoding="utf-8"))
    specs: list[dict] = []
    for key in ("first_round_games", "bracket_games"):
        specs.extend(data.get(key) or [])
    if not specs:
        raise SystemExit(
            f"No first_round_games or bracket_games in {cfg_path}"
        )
    playoff_ids = frozenset(
        str(gid).strip() for gid in (data.get("playoff_game_ids") or []) if gid
    )
    return specs, playoff_ids


def load_first_round_games(cfg_path: Path) -> list[dict[str, str]]:
    specs, _ = load_patch_specs(cfg_path)
    return specs


def game_needs_team_patch(rows: list[dict[str, str]], game_id: str) -> bool:
    gid = game_id.strip()
    for row in rows:
        if (row.get("game_id") or "").strip() != gid:
            continue
        for tid in (
            (row.get("team_id") or "").strip(),
            (row.get("opponent_id") or "").strip(),
        ):
            if tid in PLACEHOLDER_TEAM_IDS:
                return True
        if (row.get("team_name") or "").strip().upper() == "TBD":
            return True
        if (row.get("opponent_name") or "").strip().upper() == "TBD":
            return True
    return False


def espn_bracket_spec(game_id: str) -> dict | None:
    from cfb_espn_summary import SUMMARY_URL, fetch_json

    payload = fetch_json(f"{SUMMARY_URL}?event={game_id}")
    comp = payload.get("header", {}).get("competitions", [{}])[0]
    home_school: str | None = None
    away_school: str | None = None
    for competitor in comp.get("competitors", []):
        tid = str(competitor.get("team", {}).get("id", "")).strip()
        if tid in PLACEHOLDER_TEAM_IDS or not tid:
            return None
        name = competitor.get("team", {}).get("displayName") or ""
        school = team_name_school_only(name)
        if (competitor.get("homeAway") or "").strip().lower() == "home":
            home_school = school
        else:
            away_school = school
    if not home_school or not away_school:
        return None
    date_raw = comp.get("date") or ""
    game_date = date_raw[:10] if len(date_raw) >= 10 else ""
    return {
        "game_id": game_id,
        "game_date": game_date,
        "home_school": home_school,
        "away_school": away_school,
        "neutral_site": bool(comp.get("neutralSite")),
    }


def neutral_site_flag(spec: dict) -> str:
    neutral = spec.get("neutral_site")
    if neutral is True or str(neutral).strip().lower() in {"true", "1", "yes"}:
        return "True"
    return "False"


def collect_patch_specs(
    rows: list[dict[str, str]],
    manual_specs: list[dict],
    playoff_ids: frozenset[str],
) -> list[dict]:
    specs = list(manual_specs)
    manual_ids = {str(s["game_id"]).strip() for s in manual_specs}
    for gid in sorted(playoff_ids):
        if gid in manual_ids:
            continue
        if not game_needs_team_patch(rows, gid):
            continue
        auto = espn_bracket_spec(gid)
        if auto:
            specs.append(auto)
    return specs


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
    neutral_site = neutral_site_flag(spec)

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
            neutral_site=neutral_site,
            prior=priors.get("home"),
        ),
        build_perspective_row(
            template,
            away_row,
            home_row,
            game_id=game_id,
            game_date=game_date,
            home_away="away",
            neutral_site=neutral_site,
            prior=priors.get("away"),
        ),
    ]
    for i, new_row in zip(sorted(indices, reverse=True), new_rows):
        for key, val in new_row.items():
            rows[i][key] = val
    return 1


def patch_games_csv(path: Path, config: Path, *, output: Path | None = None) -> int:
    if not path.is_file():
        print(f"Input not found: {path}", file=sys.stderr)
        return 0
    manual_specs, playoff_ids = load_patch_specs(config)
    out_path = output or path

    with path.open(newline="", encoding="utf-8-sig") as f:
        reader = csv.DictReader(f)
        fieldnames = list(reader.fieldnames or [])
        rows = list(reader)

    specs = collect_patch_specs(rows, manual_specs, playoff_ids)
    rows_by_id = team_rows_by_id(rows)
    by_school: dict[str, str] = {}
    patched = 0
    seen_ids: set[str] = set()
    for spec in specs:
        gid = str(spec["game_id"]).strip()
        if gid in seen_ids:
            continue
        seen_ids.add(gid)
        patched += patch_game(rows, rows_by_id, by_school, spec)

    with out_path.open("w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)

    label = "CFP bracket game(s)" if patched != 1 else "CFP bracket game"
    print(f"Patched {patched} {label} -> {out_path}")
    return patched


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("games_csv", nargs="?", type=Path, default=DEFAULT_GAMES)
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG)
    parser.add_argument("-o", "--output", type=Path, default=None)
    parser.add_argument(
        "--also-in-season",
        action="store_true",
        help="When patching the base schedule, also patch the in-season games CSV",
    )
    args = parser.parse_args()

    if not args.config.is_file():
        print(f"Config not found: {args.config}", file=sys.stderr)
        return 1

    if not args.games_csv.is_file():
        print(f"Input not found: {args.games_csv}", file=sys.stderr)
        return 1

    total = patch_games_csv(args.games_csv, args.config, output=args.output)
    if args.also_in_season or (
        args.games_csv.resolve() == DEFAULT_GAMES.resolve() and args.output is None
    ):
        if DEFAULT_IN_SEASON_GAMES.is_file():
            total += patch_games_csv(DEFAULT_IN_SEASON_GAMES, args.config)
        if DEFAULT_IN_SEASON_SIM.is_file():
            total += patch_games_csv(DEFAULT_IN_SEASON_SIM, args.config)

    return 0 if total >= 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())