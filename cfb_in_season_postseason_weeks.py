"""Split in-season ESPN postseason into Playoff and Bowls schedule weeks."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from cfb_paths import REPO_ROOT

DEFAULT_CONFIG_PATH = REPO_ROOT / "data" / "playoff_revealed_field.json"

# CFP bracket games (first round through title) for 2026–27; extend via JSON.
DEFAULT_PLAYOFF_GAME_IDS = frozenset(
    {
        "401874295",
        "401874296",
        "401874297",
        "401874298",
        "401874299",
        "401874320",
        "401874342",
        "401874321",
        "401874300",
        "401874301",
        "401874322",
    }
)

PLAYOFF_WEEK_OFFSET = 1
BOWLS_WEEK_OFFSET = 2


def load_playoff_game_ids(cfg_path: Path | None = None) -> frozenset[str]:
    path = cfg_path or DEFAULT_CONFIG_PATH
    if not path.is_file():
        return DEFAULT_PLAYOFF_GAME_IDS
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return DEFAULT_PLAYOFF_GAME_IDS
    extra = data.get("playoff_game_ids") or []
    ids = set(DEFAULT_PLAYOFF_GAME_IDS)
    for raw in extra:
        gid = str(raw).strip()
        if gid:
            ids.add(gid)
    for game in data.get("first_round_games") or []:
        gid = str(game.get("game_id") or "").strip()
        if gid:
            ids.add(gid)
    return frozenset(ids)


def regular_season_max_week_from_rows(rows: list[dict[str, str]]) -> int:
    """Highest week on regular-season rows (in-season games CSV uses ``game_date``)."""
    weeks: list[int] = []
    for row in rows:
        if (row.get("season_type") or "").strip() != "regular-season":
            continue
        raw = (row.get("week") or "").strip()
        if raw.isdigit():
            weeks.append(int(raw))
    return max(weeks) if weeks else 0


def playoff_and_bowls_week_numbers(
    rows: list[dict[str, str]], season_year: int
) -> tuple[int, int] | None:
    _ = season_year
    reg_max = regular_season_max_week_from_rows(rows)
    if not reg_max:
        return None
    return reg_max + PLAYOFF_WEEK_OFFSET, reg_max + BOWLS_WEEK_OFFSET


def apply_in_season_postseason_weeks(
    rows: list[dict[str, str]],
    *,
    season_year: int = 2026,
    playoff_game_ids: frozenset[str] | None = None,
) -> tuple[int, int, int]:
    """
    Renumber post-season rows to reg_max+1 (Playoff) and reg_max+2 (Bowls).

    Returns (playoff_week, bowls_week, rows_updated).
    """
    playoff_ids = playoff_game_ids or load_playoff_game_ids()
    weeks = playoff_and_bowls_week_numbers(rows, season_year)
    if weeks is None:
        return 0, 0, 0
    playoff_week, bowls_week = weeks
    updated = 0
    for row in rows:
        if (row.get("season_type") or "").strip() != "post-season":
            continue
        gid = (row.get("game_id") or "").strip()
        new_week = playoff_week if gid in playoff_ids else bowls_week
        if (row.get("week") or "").strip() != str(new_week):
            row["week"] = str(new_week)
            updated += 1
    return playoff_week, bowls_week, updated


def in_season_week_labels(playoff_week: int, bowls_week: int) -> dict[str, str]:
    if playoff_week <= 0 or bowls_week <= 0:
        return {}
    return {str(playoff_week): "Playoff", str(bowls_week): "Bowls"}


def load_postseason_week_meta(
    rows: list[dict[str, str]], season_year: int
) -> dict[str, Any]:
    weeks = playoff_and_bowls_week_numbers(rows, season_year)
    if weeks is None:
        return {}
    playoff_week, bowls_week = weeks
    labels = in_season_week_labels(playoff_week, bowls_week)
    return {
        "regular_season_final_week": playoff_week - PLAYOFF_WEEK_OFFSET,
        "playoff_week": playoff_week,
        "bowls_week": bowls_week,
        "week_labels": labels,
    }