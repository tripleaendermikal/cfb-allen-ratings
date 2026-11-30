"""Resume margin: calibrate Overall to target win% via sim win probabilities."""

from __future__ import annotations

import math
from collections import defaultdict
from typing import Mapping, Sequence

from cfb_rating.clopper_pearson import (
    RESUME_TARGET_CONFIDENCE,
    clopper_pearson_midpoint,
)
from cfb_rating.rating_algorithm import GameRecord
from cfb_rating.site_hfa import SAME_STATE_SITE_HFA, same_state_home_game

RESUME_STEP = 0.01
MAX_RESUME_ITERATIONS = 1000
WIN_PCT_TOLERANCE = 0.01


def smoothed_win_pct(wins: float, games: float) -> float:
    """Legacy prior-smoothed win rate: +0.5 wins and +1 game (not used for resume)."""
    if games < 0:
        return 0.0
    return (wins + 0.5) / (games + 1)


def bayesian_win_pct(wins: int, games: int) -> float:
    """Resume target win rate: midpoint of the 50% Clopper–Pearson interval."""
    if games < 1:
        return 0.5
    return clopper_pearson_midpoint(wins, games, confidence=RESUME_TARGET_CONFIDENCE)


def forecast_target_win_pct(projected_wins: float, projected_games: float) -> float:
    """Projected target win rate (rounded W/G, same CP midpoint as resume)."""
    if projected_games <= 0:
        return 0.0
    k = int(round(projected_wins))
    n = int(round(projected_games))
    if n < 1:
        return 0.0
    k = max(0, min(k, n))
    return clopper_pearson_midpoint(k, n, confidence=RESUME_TARGET_CONFIDENCE)


def team_record_from_games(
    games: Sequence[GameRecord], team_id: str
) -> tuple[int, int]:
    wins = 0
    games_played = 0
    for game in games:
        if team_id == game.home_team_id:
            games_played += 1
            if game.home_score > game.away_score:
                wins += 1
            elif game.home_score == game.away_score:
                wins += 0
        elif team_id == game.away_team_id:
            games_played += 1
            if game.away_score > game.home_score:
                wins += 1
    return wins, games_played


def _games_by_team(
    games: Sequence[GameRecord],
) -> dict[str, list[GameRecord]]:
    by_team: dict[str, list[GameRecord]] = defaultdict(list)
    for game in games:
        by_team[game.home_team_id].append(game)
        by_team[game.away_team_id].append(game)
    return by_team


def _home_logit_addend(game: GameRecord) -> float:
    """Additive term so logistic(0.175 * margin_home + addend) matches site HFA."""
    if game.neutral_site:
        return 0.0
    if same_state_home_game(game.home_team_id, game.away_team_id):
        return 0.175 * SAME_STATE_SITE_HFA
    return 0.475


def _logistic_p_home(margin_home: float, addend: float) -> float:
    x = 0.175 * margin_home + addend
    return math.exp(x) / (1.0 + math.exp(x))


def _rating_for_side(
    team_id: str,
    subject_id: str,
    subject_resume: float,
    overall_by_team: Mapping[str, float],
) -> float:
    if team_id == subject_id:
        return subject_resume
    return overall_by_team.get(team_id, 0.0)


def expected_win_pct(
    team_id: str,
    resume_rating: float,
    overall_by_team: Mapping[str, float],
    games: Sequence[GameRecord],
) -> float:
    probs: list[float] = []
    for game in games:
        if team_id not in (game.home_team_id, game.away_team_id):
            continue
        home_r = _rating_for_side(
            game.home_team_id, team_id, resume_rating, overall_by_team
        )
        away_r = _rating_for_side(
            game.away_team_id, team_id, resume_rating, overall_by_team
        )
        p_home = _logistic_p_home(
            home_r - away_r, _home_logit_addend(game)
        )
        if team_id == game.home_team_id:
            probs.append(p_home)
        else:
            probs.append(1.0 - p_home)
    if not probs:
        return 0.0
    return sum(probs) / len(probs)


def _expected_from_sides(
    resume: float,
    sides: Sequence[tuple[bool, float, float]],
) -> float:
    """sides: (is_home, opponent_overall, home_logit_addend)."""
    if not sides:
        return 0.0
    total = 0.0
    for is_home, opp, addend in sides:
        if is_home:
            p_home = _logistic_p_home(resume - opp, addend)
            total += p_home
        else:
            p_home = _logistic_p_home(opp - resume, addend)
            total += 1.0 - p_home
    return total / len(sides)


def calibrate_resume_to_target(
    team_id: str,
    overall_margin: float,
    target_win_pct: float,
    overall_by_team: Mapping[str, float],
    week_games: Sequence[GameRecord],
    *,
    max_iterations: int = MAX_RESUME_ITERATIONS,
) -> float:
    team_games = [
        g for g in week_games if team_id in (g.home_team_id, g.away_team_id)
    ]
    if not team_games:
        return overall_margin

    sides = _sides_for_team(team_id, team_games, overall_by_team)
    resume = overall_margin
    for _ in range(max_iterations):
        expected = _expected_from_sides(resume, sides)
        if abs(expected - target_win_pct) <= WIN_PCT_TOLERANCE:
            break
        if expected > target_win_pct:
            resume -= RESUME_STEP
        else:
            resume += RESUME_STEP

    return resume


def _sides_for_team(
    team_id: str,
    team_games: Sequence[GameRecord],
    overall_by_team: Mapping[str, float],
) -> list[tuple[bool, float, float]]:
    sides: list[tuple[bool, float, float]] = []
    addend_by_game = {id(game): _home_logit_addend(game) for game in team_games}
    for game in team_games:
        addend = addend_by_game[id(game)]
        if team_id == game.home_team_id:
            opp = overall_by_team.get(game.away_team_id, 0.0)
            sides.append((True, opp, addend))
        elif team_id == game.away_team_id:
            opp = overall_by_team.get(game.home_team_id, 0.0)
            sides.append((False, opp, addend))
    return sides


def calibrate_resume_rating(
    team_id: str,
    overall_margin: float,
    wins: int,
    games_played: int,
    overall_by_team: Mapping[str, float],
    week_games: Sequence[GameRecord],
    *,
    max_iterations: int = MAX_RESUME_ITERATIONS,
) -> float:
    if games_played <= 0:
        return overall_margin

    target = bayesian_win_pct(wins, games_played)
    return calibrate_resume_to_target(
        team_id,
        overall_margin,
        target,
        overall_by_team,
        week_games,
        max_iterations=max_iterations,
    )


def compute_resume_margins(
    team_ids: Sequence[str],
    week_games: Sequence[GameRecord],
    overall_by_team: Mapping[str, float],
) -> dict[str, float]:
    by_team = _games_by_team(week_games)
    out: dict[str, float] = {}
    for team_id in team_ids:
        team_games = by_team.get(team_id, [])
        wins, gp = team_record_from_games(team_games, team_id)
        overall = overall_by_team[team_id]
        if gp <= 0:
            out[team_id] = overall
            continue
        target = bayesian_win_pct(wins, gp)
        sides = _sides_for_team(team_id, team_games, overall_by_team)
        resume = overall
        for _ in range(MAX_RESUME_ITERATIONS):
            expected = _expected_from_sides(resume, sides)
            if abs(expected - target) <= WIN_PCT_TOLERANCE:
                break
            if expected > target:
                resume -= RESUME_STEP
            else:
                resume += RESUME_STEP
        out[team_id] = resume
    return out
