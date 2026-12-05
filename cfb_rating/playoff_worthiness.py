"""Playoff worthiness: resume rank after four neutral wins vs Overall #1, #4, #8, #12."""

from __future__ import annotations

from typing import Mapping, Sequence

from cfb_rating.rating_algorithm import GameRecord
from cfb_rating.resume import calibrate_resume_rating, team_record_from_games

QUALITY_ANCHOR_OVERALL_RANKS = (1, 4, 8, 12)


def overall_anchor_team_ids(
    team_ids: Sequence[str],
    overall_by_team: Mapping[str, float],
    team_names: Mapping[str, str] | None = None,
) -> list[str]:
    """Teams at overall ranks 1, 4, 8, and 12 for the current snapshot."""
    names = team_names or {}
    ordered = sorted(
        team_ids,
        key=lambda tid: (-overall_by_team[tid], names.get(tid, tid)),
    )
    anchors: list[str] = []
    for rank in QUALITY_ANCHOR_OVERALL_RANKS:
        if rank <= len(ordered):
            anchors.append(ordered[rank - 1])
    return anchors


def synthetic_quality_wins(
    team_id: str,
    anchor_ids: Sequence[str],
) -> list[GameRecord]:
    """Neutral synthetic wins vs each Overall #1, #4, #8, #12 team (same four for everyone, including self)."""
    synthetic: list[GameRecord] = []
    for opp_id in anchor_ids:
        synthetic.append(
            GameRecord(
                home_team_id=team_id,
                away_team_id=opp_id,
                home_score=1.0,
                away_score=0.0,
                home_yards=0.0,
                away_yards=0.0,
                neutral_site=True,
            )
        )
    return synthetic


def hypothetical_resume_margin(
    team_id: str,
    week_games: Sequence[GameRecord],
    overall_by_team: Mapping[str, float],
    anchor_ids: Sequence[str],
    actual_resume: float,
) -> float:
    """Resume margin if the team adds neutral wins vs the quality anchors."""
    team_games = [
        g for g in week_games if team_id in (g.home_team_id, g.away_team_id)
    ]
    # Always append four synthetic wins; rematches vs anchors still count separately.
    augmented = list(team_games) + synthetic_quality_wins(team_id, anchor_ids)
    wins, games_played = team_record_from_games(augmented, team_id)
    overall = overall_by_team[team_id]
    if games_played <= 0:
        return actual_resume
    return calibrate_resume_rating(
        team_id,
        overall,
        wins,
        games_played,
        overall_by_team,
        augmented,
        min_resume=actual_resume,
    )


def compute_playoff_worthiness(
    team_ids: Sequence[str],
    week_games: Sequence[GameRecord],
    overall_by_team: Mapping[str, float],
    actual_resume_by_team: Mapping[str, float],
    team_names: Mapping[str, str] | None = None,
) -> dict[str, tuple[float, int]]:
    """
    Return ``team_id -> (playoff_worthiness_resume_margin, playoff_worthiness_rank)``.

    Each team's rank uses its hypothetical resume vs every other team's **actual** resume.
    """
    names = team_names or {}
    anchor_ids = overall_anchor_team_ids(team_ids, overall_by_team, names)
    hypothetical: dict[str, float] = {}
    for team_id in team_ids:
        hypothetical[team_id] = hypothetical_resume_margin(
            team_id,
            week_games,
            overall_by_team,
            anchor_ids,
            actual_resume_by_team[team_id],
        )

    out: dict[str, tuple[float, int]] = {}
    for subject_id in team_ids:
        effective = {
            tid: (
                hypothetical[subject_id]
                if tid == subject_id
                else actual_resume_by_team[tid]
            )
            for tid in team_ids
        }
        ordered = sorted(
            team_ids,
            key=lambda tid: (-effective[tid], names.get(tid, tid)),
        )
        rank = ordered.index(subject_id) + 1
        out[subject_id] = (hypothetical[subject_id], rank)
    return out