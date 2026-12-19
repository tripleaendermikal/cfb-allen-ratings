"""Apply completed CFP/playoff game results to bracket title-odds math."""

from __future__ import annotations

from typing import Mapping, Sequence

from cfb_in_season_sim import is_completed, parse_score
from cfb_in_season_postseason_weeks import load_playoff_game_ids
from cfb_playoff_revealed_field import DEFAULT_CONFIG_PATH, load_revealed_field_config
from cfb_rating.team_display import team_name_school_only


def bracket_full_names_from_schools(
    source_rows: Sequence[dict],
    schools: Sequence[str],
) -> list[str]:
    school_to_name: dict[str, str] = {}
    for row in source_rows:
        name = (row.get("team_name") or "").strip()
        if not name:
            continue
        school = team_name_school_only(name)
        school_to_name.setdefault(school, name)
    return [school_to_name[s] for s in schools]


def name_to_seed_index(team_names: Sequence[str]) -> dict[str, int]:
    out: dict[str, int] = {}
    for i, name in enumerate(team_names):
        out[name] = i
        out[team_name_school_only(name)] = i
    return out


def forced_playoff_winners(
    bracket_team_names: Sequence[str],
    game_rows: Sequence[dict],
    *,
    playoff_game_ids: frozenset[str] | None = None,
) -> dict[frozenset[int], int]:
    """
    Map each completed playoff pairing to the winning seed index (0-based).

    Only games whose game_id is in ``playoff_game_ids`` and whose teams both
    appear in the fixed bracket are included.
    """
    if len(bracket_team_names) != 12:
        return {}
    ids = playoff_game_ids or load_playoff_game_ids()
    lookup = name_to_seed_index(bracket_team_names)
    forced: dict[frozenset[int], int] = {}

    seen_gids: set[str] = set()
    for row in game_rows:
        if (row.get("home_away") or "").strip().lower() != "home":
            continue
        gid = (row.get("game_id") or "").strip()
        if not gid or gid not in ids or gid in seen_gids:
            continue
        seen_gids.add(gid)
        if not is_completed(row):
            continue
        team_score = parse_score(row.get("team_score"))
        opp_score = parse_score(row.get("opponent_score"))
        if team_score is None or opp_score is None:
            continue
        home_name = (row.get("team_name") or "").strip()
        away_name = (row.get("opponent_name") or "").strip()
        home_i = lookup.get(home_name) or lookup.get(team_name_school_only(home_name))
        away_i = lookup.get(away_name) or lookup.get(team_name_school_only(away_name))
        if home_i is None or away_i is None:
            continue
        if team_score > opp_score:
            winner = home_i
        elif team_score < opp_score:
            winner = away_i
        else:
            continue
        forced[frozenset({home_i, away_i})] = winner
    return forced


def load_forced_playoff_winners_for_season(
    source_rows: Sequence[dict],
    game_rows: Sequence[dict],
    config_path=None,
) -> dict[frozenset[int], int]:
    cfg = load_revealed_field_config(config_path or DEFAULT_CONFIG_PATH)
    if not cfg:
        return {}
    schools = cfg.get("final_bracket_schools") or []
    if len(schools) != 12:
        return {}
    names = bracket_full_names_from_schools(source_rows, schools)
    if len(names) != 12:
        return {}
    return forced_playoff_winners(names, game_rows)