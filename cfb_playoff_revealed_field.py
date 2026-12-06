"""12-team field when the committee has announced part of the bracket."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Literal, Mapping

from cfb_paths import REPO_ROOT
from cfb_playoff_elig import (
    GROUP_CONFERENCES,
    PLAYOFF_FIELD_SIZE,
    conference_at_cap,
    conference_field_counts,
    conference_for_index,
    group_row_indices,
    g6_points_for_team,
    rank_at_large_candidates,
    team_sos,
    winningest_in_conference,
)
from cfb_playoff_resume_elig import resume_bid_blocked_four_loss_non_champ, resume_rank_indices
from cfb_rating.team_display import team_name_school_only

BIG_TEN = "Big Ten"
DEFAULT_CONFIG_PATH = REPO_ROOT / "data" / "playoff_revealed_field.json"

PlayoffFieldLockKind = Literal["final", "revealed"]
PlayoffFieldLock = tuple[PlayoffFieldLockKind, list[str]]


def load_revealed_field_config(path: Path | None = None) -> dict[str, Any] | None:
    cfg_path = path or DEFAULT_CONFIG_PATH
    if not cfg_path.is_file():
        return None
    data = json.loads(cfg_path.read_text(encoding="utf-8"))
    if not data.get("enabled"):
        return None
    final = data.get("final_bracket_schools") or []
    announced = data.get("announced_schools") or []
    if not final and not announced:
        return None
    return data


def school_row_index(source_rows: list[dict], school: str) -> int | None:
    want = school.strip()
    for i, row in enumerate(source_rows):
        if team_name_school_only((row.get("team_name") or "").strip()) == want:
            return i
    return None


def final_bracket_schools_for_source_rows(
    source_rows: list[dict],
    cfg: dict[str, Any] | None,
) -> list[str] | None:
    if not cfg:
        return None
    schools = list(cfg.get("final_bracket_schools") or [])
    if len(schools) != PLAYOFF_FIELD_SIZE:
        return None
    for school in schools:
        if school_row_index(source_rows, school) is None:
            return None
    return schools


def resolve_playoff_field_lock(
    source_rows: list[dict],
    cfg: dict[str, Any] | None,
) -> PlayoffFieldLock | None:
    """Final 12-team bracket in seed order, or partial revealed list."""
    final = final_bracket_schools_for_source_rows(source_rows, cfg)
    if final is not None:
        return ("final", final)
    revealed = revealed_schools_for_source_rows(source_rows, cfg)
    if revealed is not None:
        return ("revealed", revealed)
    return None


def seed_playoff_indices_final_bracket(
    source_rows: list[dict],
    elig_by_team_id: dict[str, int],
    bracket_schools: list[str],
) -> list[int] | None:
    indices: list[int] = []
    for school in bracket_schools:
        i = school_row_index(source_rows, school)
        if i is None:
            return None
        tid = (source_rows[i].get("team_id") or "").strip()
        if elig_by_team_id.get(tid, 0) != 1:
            return None
        indices.append(i)
    if len(indices) != PLAYOFF_FIELD_SIZE:
        return None
    return indices


def fixed_seed_indices_from_config(
    source_rows: list[dict],
    elig_by_team_id: dict[str, int],
    cfg: dict[str, Any] | None,
) -> list[int] | None:
    lock = resolve_playoff_field_lock(source_rows, cfg)
    if lock is None or lock[0] != "final":
        return None
    return seed_playoff_indices_final_bracket(
        source_rows, elig_by_team_id, lock[1]
    )


def revealed_schools_for_source_rows(
    source_rows: list[dict],
    cfg: dict[str, Any] | None,
) -> list[str] | None:
    if not cfg:
        return None
    schools = list(cfg.get("announced_schools") or [])
    if not schools:
        return None
    if len(announced_row_indices(source_rows, schools)) < len(schools):
        return None
    return schools


def announced_row_indices(source_rows: list[dict], announced_schools: list[str]) -> set[int]:
    want = {s.strip() for s in announced_schools}
    indices: set[int] = set()
    for i, row in enumerate(source_rows):
        school = team_name_school_only((row.get("team_name") or "").strip())
        if school in want:
            indices.add(i)
    return indices


def _team_id_to_index(source_rows: list[dict]) -> dict[str, int]:
    return {
        (row.get("team_id") or "").strip(): i
        for i, row in enumerate(source_rows)
        if (row.get("team_id") or "").strip()
    }


def big_ten_champion_index(
    source_rows: list[dict],
    game_sim_col: str,
    conf_champions_by_sim: Mapping[str, Mapping[str, str]],
) -> int | None:
    tid_map = _team_id_to_index(source_rows)
    champ_tid = (conf_champions_by_sim.get(game_sim_col) or {}).get(BIG_TEN)
    if champ_tid and champ_tid in tid_map:
        return tid_map[champ_tid]
    return winningest_in_conference(source_rows, game_sim_col, BIG_TEN)


def pick_g6_resume_index(
    source_rows: list[dict],
    resume_margins: Mapping[str, float],
    sos_by_team_id: dict,
    blocked,
) -> int | None:
    group_indices = group_row_indices(source_rows)
    g6_candidates = sorted(
        group_indices,
        key=lambda i: (
            float(resume_margins.get(source_rows[i]["team_id"], -999.0)),
            team_sos(sos_by_team_id, source_rows[i]["team_id"]),
            -int(source_rows[i]["team_id"])
            if (source_rows[i]["team_id"] or "").isdigit()
            else 0,
        ),
        reverse=True,
    )
    return next((i for i in g6_candidates if not blocked(i)), None)


def pick_g6_traditional_index(
    source_rows: list[dict],
    col: str,
    g6_points_by_team_id: dict,
    sos_by_team_id: dict,
) -> int | None:
    group_indices = group_row_indices(source_rows)
    if not group_indices:
        return None
    return max(
        group_indices,
        key=lambda i: (
            g6_points_for_team(
                g6_points_by_team_id, source_rows[i]["team_id"], col
            ),
            team_sos(sos_by_team_id, source_rows[i]["team_id"]),
            -int(source_rows[i]["team_id"]),
        ),
    )


def _mark_eligible(
    eligible: set[int],
    output_rows: list[dict],
    source_rows: list[dict],
    col: str,
    index: int,
    counts: dict[str, int],
) -> bool:
    if index in eligible:
        return True
    conf = conference_for_index(source_rows, index)
    if conference_at_cap(conf, counts):
        return False
    eligible.add(index)
    output_rows[index][col] = 1
    if conf:
        counts[conf] = counts.get(conf, 0) + 1
    return True


def compute_column_eligibility_final_bracket(
    output_rows: list[dict],
    source_rows: list[dict],
    col: str,
    bracket_schools: list[str],
) -> None:
    for i in range(len(output_rows)):
        output_rows[i][col] = 0
    for school in bracket_schools:
        i = school_row_index(source_rows, school)
        if i is not None:
            output_rows[i][col] = 1


def compute_column_eligibility_revealed(
    output_rows: list[dict],
    source_rows: list[dict],
    col: str,
    conf_champions_by_sim: Mapping[str, Mapping[str, str]],
    announced_schools: list[str],
    *,
    sos_by_team_id: dict,
    g6_points_by_team_id: dict | None = None,
    h2h_wins_by_col=None,
    h2h_games_by_col=None,
    resume_margins: Mapping[str, float] | None = None,
    game_sim_col: str | None = None,
    losses_by_team_id: Mapping[str, int] | None = None,
) -> None:
    """Announced teams + Big Ten champ + top G6; fill to 12 if needed."""
    game_col = game_sim_col or col
    losses_map = losses_by_team_id or {}

    def blocked(i: int) -> bool:
        if not game_sim_col:
            return False
        tid = (source_rows[i].get("team_id") or "").strip()
        return resume_bid_blocked_four_loss_non_champ(
            tid,
            int(losses_map.get(tid, 0)),
            game_col,
            conf_champions_by_sim,
        )

    for i in range(len(output_rows)):
        output_rows[i][col] = 0

    eligible: set[int] = set()
    counts: dict[str, int] = {}

    for i in announced_row_indices(source_rows, announced_schools):
        _mark_eligible(eligible, output_rows, source_rows, col, i, counts)

    b1g = big_ten_champion_index(source_rows, game_col, conf_champions_by_sim)
    if b1g is not None and not blocked(b1g):
        _mark_eligible(eligible, output_rows, source_rows, col, b1g, counts)

    if resume_margins is not None:
        g6_i = pick_g6_resume_index(
            source_rows, resume_margins, sos_by_team_id, blocked
        )
    else:
        g6_i = pick_g6_traditional_index(
            source_rows, col, g6_points_by_team_id or {}, sos_by_team_id
        )
    if g6_i is not None and not blocked(g6_i):
        _mark_eligible(eligible, output_rows, source_rows, col, g6_i, counts)

    if resume_margins is not None:
        ranked = resume_rank_indices(source_rows, resume_margins)
        for i in ranked:
            if len(eligible) >= PLAYOFF_FIELD_SIZE:
                break
            if source_rows[i]["conference"] in GROUP_CONFERENCES:
                continue
            if blocked(i):
                continue
            _mark_eligible(eligible, output_rows, source_rows, col, i, counts)
    else:
        ranked = rank_at_large_candidates(
            source_rows,
            col,
            sos_by_team_id,
            conf_champions_by_sim,
            h2h_wins_by_col,
            h2h_games_by_col,
        )
        for i in ranked:
            if len(eligible) >= PLAYOFF_FIELD_SIZE:
                break
            if source_rows[i]["conference"] in GROUP_CONFERENCES:
                continue
            _mark_eligible(eligible, output_rows, source_rows, col, i, counts)