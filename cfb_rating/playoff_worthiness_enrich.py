"""Backfill playoff worthiness on viewer rankings from games.json + weekly margins."""

from __future__ import annotations

from collections.abc import Mapping, MutableMapping
from typing import AbstractSet

from cfb_rating.in_season import DEFAULT_MAX_WEEK
from cfb_rating.playoff_worthiness import compute_playoff_worthiness
from cfb_rating.rating_algorithm import GameRecord


def week_rankings_missing_playoff_worthiness(entries: list[dict]) -> bool:
    if not entries:
        return False
    return any(e.get("playoff_worthiness_resume_margin") is None for e in entries)


def game_records_from_viewer_games(
    games_by_id: Mapping[str, Mapping[str, object]],
    fbs_team_ids: AbstractSet[str],
    through_week: int,
    *,
    max_week: int = DEFAULT_MAX_WEEK,
) -> list[GameRecord]:
    """Completed FBS-vs-FBS games through ``through_week`` from exported games.json."""
    records: list[GameRecord] = []
    for raw in games_by_id.values():
        if not raw.get("completed"):
            continue
        week = raw.get("week")
        if week is None:
            continue
        week_int = int(week)
        if week_int > through_week or week_int > max_week:
            continue
        home_id = str(raw.get("home_team_id") or "")
        away_id = str(raw.get("away_team_id") or "")
        if home_id not in fbs_team_ids or away_id not in fbs_team_ids:
            continue
        home_score = raw.get("home_score")
        away_score = raw.get("away_score")
        if home_score is None or away_score is None:
            continue
        records.append(
            GameRecord(
                home_team_id=home_id,
                away_team_id=away_id,
                home_score=float(home_score),
                away_score=float(away_score),
                home_yards=100.0,
                away_yards=100.0,
                week=week_int,
                neutral_site=bool(raw.get("neutral_site")),
            )
        )
    return records


def enrich_week_playoff_worthiness(
    entries: list[dict],
    week_games: list[GameRecord],
) -> bool:
    """Write playoff_worthiness_* on ``entries`` in place. Returns False if margins are incomplete."""
    if not entries:
        return False
    team_ids = [str(e["team_id"]) for e in entries]
    overall: dict[str, float] = {}
    resume: dict[str, float] = {}
    for entry in entries:
        tid = str(entry["team_id"])
        om = entry.get("overall_margin")
        rm = entry.get("resume_margin")
        if om is None or rm is None:
            return False
        overall[tid] = float(om)
        resume[tid] = float(rm)
    names = {str(e["team_id"]): str(e.get("team_name") or e["team_id"]) for e in entries}
    pw = compute_playoff_worthiness(team_ids, week_games, overall, resume, names)
    for entry in entries:
        tid = str(entry["team_id"])
        margin, rank = pw[tid]
        entry["playoff_worthiness_resume_margin"] = margin
        entry["playoff_worthiness_rank"] = rank
    return True


def enrich_rankings_from_viewer_games(
    rankings: MutableMapping[str, object],
    games_by_id: Mapping[str, Mapping[str, object]],
    fbs_team_ids: AbstractSet[str],
    *,
    only_if_missing: bool = True,
) -> int:
    """Mutate rankings ``by_week`` entries. Returns count of weeks enriched."""
    by_week = rankings.get("by_week")
    if not isinstance(by_week, Mapping):
        return 0
    weeks_enriched = 0
    for week_key, rows in by_week.items():
        if not isinstance(rows, list):
            continue
        if only_if_missing and not week_rankings_missing_playoff_worthiness(rows):
            continue
        week = int(week_key)
        week_games = game_records_from_viewer_games(
            games_by_id, fbs_team_ids, week
        )
        if enrich_week_playoff_worthiness(rows, week_games):
            weeks_enriched += 1
    return weeks_enriched