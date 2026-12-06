"""Playoff selection and seeding using end-of-season resume margins."""

from __future__ import annotations

import re
from typing import Mapping

from cfb_playoff_elig import (
    GROUP_CONFERENCES,
    NOTRE_DAME_NAME,
    PLAYOFF_FIELD_SIZE,
    conference_at_cap,
    conference_field_counts,
    conference_for_index,
    group_row_indices,
    is_placeholder_team,
    power_four_conf_champion_indices,
    team_sos,
)
from cfb_rating.sim_resume import rank_team_ids_by_resume

RESUME_PLAYOFF_SIM_OFFSET = 1000
MAX_LOSSES_WITHOUT_CONF_CHAMP_AUTOBID = 3
_SIM_COL = re.compile(r"^sim_(\d+)$")


def is_resume_eligibility_col(col: str) -> bool:
    match = _SIM_COL.match(col or "")
    return bool(match and int(match.group(1)) > RESUME_PLAYOFF_SIM_OFFSET)


def paired_game_sim_col(resume_elig_col: str) -> str:
    match = _SIM_COL.match(resume_elig_col)
    if not match:
        raise ValueError(f"Not a sim column: {resume_elig_col}")
    n = int(match.group(1)) - RESUME_PLAYOFF_SIM_OFFSET
    if n < 1:
        raise ValueError(f"Not a resume eligibility column: {resume_elig_col}")
    return f"sim_{n:04d}"


def paired_resume_elig_col(game_sim_col: str) -> str:
    match = _SIM_COL.match(game_sim_col)
    if not match:
        raise ValueError(f"Not a sim column: {game_sim_col}")
    n = int(match.group(1)) + RESUME_PLAYOFF_SIM_OFFSET
    return f"sim_{n:04d}"


def _team_id_to_index(source_rows: list[dict]) -> dict[str, int]:
    return {
        (row.get("team_id") or "").strip(): i
        for i, row in enumerate(source_rows)
        if (row.get("team_id") or "").strip()
    }


def is_sim_conf_champion(
    team_id: str,
    game_sim_col: str,
    conf_champions_by_sim: Mapping[str, Mapping[str, str]],
) -> bool:
    tid = (team_id or "").strip()
    if not tid:
        return False
    return tid in conf_champions_by_sim.get(game_sim_col, {}).values()


def resume_bid_blocked_four_loss_non_champ(
    team_id: str,
    losses: int,
    game_sim_col: str,
    conf_champions_by_sim: Mapping[str, Mapping[str, str]],
) -> bool:
    """Block at-large / G6 / ND bids for 4+ loss teams that did not win their conference."""
    if losses <= MAX_LOSSES_WITHOUT_CONF_CHAMP_AUTOBID:
        return False
    return not is_sim_conf_champion(team_id, game_sim_col, conf_champions_by_sim)


def resume_rank_indices(
    source_rows: list[dict],
    resume_margins: Mapping[str, float],
) -> list[int]:
    indices = [
        i
        for i, row in enumerate(source_rows)
        if not is_placeholder_team(row)
    ]
    return sorted(
        indices,
        key=lambda i: (
            -float(resume_margins.get(source_rows[i]["team_id"], -999.0)),
            int(source_rows[i]["team_id"])
            if (source_rows[i]["team_id"] or "").isdigit()
            else 0,
            source_rows[i]["team_id"],
        ),
    )


def compute_column_eligibility_resume(
    output_rows: list[dict],
    source_rows: list[dict],
    col: str,
    resume_margins: Mapping[str, float],
    conf_champions_by_sim: dict,
    sos_by_team_id: dict,
    game_sim_col: str,
    losses_by_team_id: Mapping[str, int] | None = None,
    playoff_field_lock=None,
) -> None:
    if playoff_field_lock:
        from cfb_playoff_revealed_field import (
            compute_column_eligibility_final_bracket,
            compute_column_eligibility_revealed,
        )

        kind, schools = playoff_field_lock
        if kind == "final":
            compute_column_eligibility_final_bracket(
                output_rows, source_rows, col, schools
            )
        else:
            compute_column_eligibility_revealed(
                output_rows,
                source_rows,
                col,
                conf_champions_by_sim,
                schools,
                sos_by_team_id=sos_by_team_id,
                resume_margins=resume_margins,
                game_sim_col=game_sim_col,
                losses_by_team_id=losses_by_team_id,
            )
        return

    losses_map = losses_by_team_id or {}

    def blocked(i: int) -> bool:
        src = source_rows[i]
        tid = (src.get("team_id") or "").strip()
        return resume_bid_blocked_four_loss_non_champ(
            tid,
            int(losses_map.get(tid, 0)),
            game_sim_col,
            conf_champions_by_sim,
        )
    for i in range(len(output_rows)):
        output_rows[i][col] = 0

    eligible: set[int] = set()
    for i in power_four_conf_champion_indices(
        source_rows, game_sim_col, conf_champions_by_sim
    ):
        eligible.add(i)
        output_rows[i][col] = 1

    group_indices = group_row_indices(source_rows)
    if group_indices:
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
        counts = conference_field_counts(output_rows, source_rows, col)
        g6_pick = next((i for i in g6_candidates if not blocked(i)), None)
        if g6_pick is not None:
            g6_conf = conference_for_index(source_rows, g6_pick)
            if not conference_at_cap(g6_conf, counts):
                eligible.add(g6_pick)
                output_rows[g6_pick][col] = 1
                counts[g6_conf] = counts.get(g6_conf, 0) + 1
    else:
        counts = conference_field_counts(output_rows, source_rows, col)

    ranked = resume_rank_indices(source_rows, resume_margins)
    nd_index = next(
        (
            i
            for i, row in enumerate(source_rows)
            if (row.get("team_name") or "").strip() == NOTRE_DAME_NAME
        ),
        None,
    )
    if nd_index is not None and nd_index in ranked:
        nd_rank = ranked.index(nd_index)
        nd_conf = conference_for_index(source_rows, nd_index)
        if (
            nd_rank < 12
            and nd_index not in eligible
            and not blocked(nd_index)
            and not conference_at_cap(nd_conf, counts)
        ):
            eligible.add(nd_index)
            output_rows[nd_index][col] = 1
            counts[nd_conf] = counts.get(nd_conf, 0) + 1

    for i in ranked:
        if len(eligible) >= PLAYOFF_FIELD_SIZE:
            break
        if source_rows[i]["conference"] in GROUP_CONFERENCES:
            continue
        if i in eligible:
            continue
        if blocked(i):
            continue
        conf = conference_for_index(source_rows, i)
        if conference_at_cap(conf, counts):
            continue
        eligible.add(i)
        output_rows[i][col] = 1
        counts[conf] = counts.get(conf, 0) + 1


def seed_playoff_indices_resume_col(
    source_rows: list[dict],
    elig_by_team_id: dict[str, int],
    resume_margins: Mapping[str, float],
) -> list[int] | None:
    try:
        from cfb_playoff_revealed_field import (
            fixed_seed_indices_from_config,
            load_revealed_field_config,
        )

        fixed = fixed_seed_indices_from_config(
            source_rows, elig_by_team_id, load_revealed_field_config()
        )
        if fixed is not None:
            return fixed
    except Exception:
        pass

    eligible = [
        i
        for i, src in enumerate(source_rows)
        if elig_by_team_id.get(src["team_id"], 0) == 1
        and not is_placeholder_team(src)
    ]
    if len(eligible) != PLAYOFF_FIELD_SIZE:
        return None

    g6_indices = [
        i for i in eligible if source_rows[i]["conference"] in GROUP_CONFERENCES
    ]
    if len(g6_indices) != 1:
        return None
    g6_i = g6_indices[0]
    eligible_non_g6 = [i for i in eligible if i != g6_i]

    ranked = resume_rank_indices(source_rows, resume_margins)
    seed_indices: list[int] = []
    for i in ranked:
        if i in eligible_non_g6:
            seed_indices.append(i)
    for i in eligible:
        if i != g6_i and i not in seed_indices:
            seed_indices.append(i)
    if len(seed_indices) != PLAYOFF_FIELD_SIZE - 1:
        return None
    seed_indices.append(g6_i)
    return seed_indices


def seed_playoff_field_resume_col(
    source_rows: list[dict],
    elig_by_team_id: dict[str, int],
    sim_fpi_for_col: dict[str, float],
    resume_margins: Mapping[str, float],
) -> list[tuple[str, str, float]] | None:
    indices = seed_playoff_indices_resume_col(
        source_rows, elig_by_team_id, resume_margins
    )
    if not indices:
        return None
    seeded: list[tuple[str, str, float]] = []
    for i in indices:
        src = source_rows[i]
        name = (src.get("team_name") or "").strip()
        if not name or name == "TBD" or name not in sim_fpi_for_col:
            return None
        seeded.append((name, src.get("conference", ""), sim_fpi_for_col[name]))
    return seeded
