"""Resume margin: calibrate Overall to target win% via sim win probabilities."""

from __future__ import annotations

from collections import defaultdict
from typing import Mapping, Sequence

from cfb_rating.clopper_pearson import (
    RESUME_TARGET_CONFIDENCE,
    clopper_pearson_midpoint,
)
from cfb_rating.rating_algorithm import GameRecord
from cfb_rating.site_hfa import win_probability_home

WIN_PCT_TOLERANCE = 0.01
# Resume search span below/above Overall when calibrating to CP target win rate.
RESUME_SEARCH_BELOW = 40.0
RESUME_SEARCH_ABOVE = 80.0
RESUME_SEARCH_EXPAND = 5.0
RESUME_SEARCH_MAX_ABOVE = 120.0
RESUME_BINARY_SEARCH_STEPS = 64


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
        p_home = win_probability_home(
            home_r - away_r,
            neutral_site=game.neutral_site,
            home_team_id=game.home_team_id,
            away_team_id=game.away_team_id,
            game_week=game.week,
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
    """sides: (is_home, opponent_overall, game)."""
    if not sides:
        return 0.0
    total = 0.0
    for is_home, opp, game in sides:
        if is_home:
            margin_home = resume - opp
        else:
            margin_home = opp - resume
        p_home = win_probability_home(
            margin_home,
            neutral_site=game.neutral_site,
            home_team_id=game.home_team_id,
            away_team_id=game.away_team_id,
            game_week=game.week,
        )
        total += p_home if is_home else 1.0 - p_home
    return total / len(sides)


def _bracket_resume_for_target(
    overall_margin: float,
    target_win_pct: float,
    sides: Sequence[tuple[bool, float, GameRecord]],
    *,
    min_resume: float | None = None,
) -> tuple[float, float]:
    """``low``, ``high`` resume margins bracketing ``target_win_pct`` (expected win rate rises in resume)."""
    low = overall_margin - RESUME_SEARCH_BELOW
    if min_resume is not None:
        low = max(low, min_resume)
    high = max(overall_margin + RESUME_SEARCH_ABOVE, low)
    high_cap = overall_margin + RESUME_SEARCH_MAX_ABOVE

    exp_low = _expected_from_sides(low, sides)
    if target_win_pct <= exp_low:
        return low, low
    while high < high_cap:
        exp_high = _expected_from_sides(high, sides)
        if exp_high >= target_win_pct:
            break
        high += RESUME_SEARCH_EXPAND
    else:
        exp_high = _expected_from_sides(high, sides)
        if target_win_pct >= exp_high:
            return high, high

    if _expected_from_sides(low, sides) >= target_win_pct:
        while low > overall_margin - RESUME_SEARCH_MAX_ABOVE:
            low -= RESUME_SEARCH_EXPAND
            if _expected_from_sides(low, sides) < target_win_pct:
                break

    return low, high


def calibrate_resume_to_target(
    team_id: str,
    overall_margin: float,
    target_win_pct: float,
    overall_by_team: Mapping[str, float],
    week_games: Sequence[GameRecord],
    *,
    min_resume: float | None = None,
) -> float:
    team_games = [
        g for g in week_games if team_id in (g.home_team_id, g.away_team_id)
    ]
    if not team_games:
        return overall_margin

    sides = _sides_for_team(team_id, team_games, overall_by_team)
    low, high = _bracket_resume_for_target(
        overall_margin, target_win_pct, sides, min_resume=min_resume
    )
    if low == high:
        return low

    best_mid = (low + high) / 2.0
    best_err = float("inf")
    for _ in range(RESUME_BINARY_SEARCH_STEPS):
        mid = (low + high) / 2.0
        expected = _expected_from_sides(mid, sides)
        err = abs(expected - target_win_pct)
        if err < best_err:
            best_err = err
            best_mid = mid
        if expected < target_win_pct:
            low = mid
        else:
            high = mid
    return best_mid


def _sides_for_team(
    team_id: str,
    team_games: Sequence[GameRecord],
    overall_by_team: Mapping[str, float],
) -> list[tuple[bool, float, GameRecord]]:
    sides: list[tuple[bool, float, GameRecord]] = []
    for game in team_games:
        if team_id == game.home_team_id:
            opp = overall_by_team.get(game.away_team_id, 0.0)
            sides.append((True, opp, game))
        elif team_id == game.away_team_id:
            opp = overall_by_team.get(game.home_team_id, 0.0)
            sides.append((False, opp, game))
    return sides


def calibrate_resume_rating(
    team_id: str,
    overall_margin: float,
    wins: int,
    games_played: int,
    overall_by_team: Mapping[str, float],
    week_games: Sequence[GameRecord],
    *,
    min_resume: float | None = None,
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
        min_resume=min_resume,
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
        out[team_id] = calibrate_resume_rating(
            team_id,
            overall,
            wins,
            gp,
            overall_by_team,
            team_games,
        )
    return out
