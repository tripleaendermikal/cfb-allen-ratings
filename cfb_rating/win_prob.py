"""Win probability from rating margin (in-season sim logistic)."""

from __future__ import annotations

import math

from cfb_rating.site_hfa import win_probability_home


def site_home_flag(neutral_site: bool, home_away: str) -> float:
    if neutral_site:
        return 0.0
    if home_away == "home":
        return 1.0
    if home_away == "away":
        return -1.0
    return 0.0


def win_probability_from_margin(
    margin: float,
    home_flag_val: float,
    *,
    game_week: int | None = None,
) -> float:
    """P(home win) with diff-state HFA flag (1=full, 0=neutral); uses weekly β when set."""
    from cfb_rating.weekly_logistic_coeffs import (
        beta_margin_for_week,
        global_hfa_log_odds,
    )

    beta_m = beta_margin_for_week(game_week)
    beta_diff, _ = global_hfa_log_odds()
    x = beta_m * margin + beta_diff * float(home_flag_val)
    return math.exp(x) / (1.0 + math.exp(x))


def equivalent_opponent_margin(
    team_margin: float,
    mean_win_pct: float,
    *,
    game_week: int | None = None,
) -> float:
    """Neutral-site opponent margin with the same logistic as in-season sim."""
    from cfb_rating.weekly_logistic_coeffs import beta_margin_for_week

    beta_m = beta_margin_for_week(game_week)
    p = min(max(float(mean_win_pct), 1e-9), 1.0 - 1e-9)
    logit = math.log(p / (1.0 - p))
    return float(team_margin) - logit / beta_m


def team_win_probability(
    team_id: str,
    home_team_id: str,
    away_team_id: str,
    home_rating: float,
    away_rating: float,
    *,
    neutral_site: bool = False,
    game_week: int | None = None,
) -> float:
    """P(team_id wins) given home/away ratings on the game."""
    margin_home = home_rating - away_rating
    p_home = win_probability_home(
        margin_home,
        neutral_site=neutral_site,
        home_team_id=home_team_id,
        away_team_id=away_team_id,
        game_week=game_week,
    )
    if team_id == home_team_id:
        return p_home
    if team_id == away_team_id:
        return 1.0 - p_home
    raise ValueError(f"team {team_id} not in matchup")
