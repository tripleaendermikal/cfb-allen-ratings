"""Site home-field advantage (margin points) including same-state reduction."""

from __future__ import annotations

import math

from cfb_rating.fbs_team_us_states import state_for_team

DEFAULT_SITE_HFA = 3.0
SAME_STATE_SITE_HFA = 1.56


def _logistic_p_from_logit(x: float) -> float:
    return math.exp(x) / (1.0 + math.exp(x))


def _is_neutral_site(neutral_site: object) -> bool:
    n = str(neutral_site or "").strip().lower()
    return n in ("true", "1", "yes")


def same_state_home_game(home_team_id: str, away_team_id: str) -> bool:
    hs = state_for_team(home_team_id)
    aws = state_for_team(away_team_id)
    return bool(hs and aws and hs == aws)


def _hfa_points(home_team_id: str, away_team_id: str) -> float:
    if same_state_home_game(home_team_id, away_team_id):
        return SAME_STATE_SITE_HFA
    return DEFAULT_SITE_HFA


def home_field_points(
    neutral_site: object,
    home_away: str,
    home_team_id: str,
    away_team_id: str,
) -> float:
    """Signed margin adjustment for the given team row (home +, away −, neutral 0)."""
    if _is_neutral_site(neutral_site):
        return 0.0
    mag = _hfa_points(home_team_id, away_team_id)
    ha = (home_away or "").strip().lower()
    if ha == "home":
        return mag
    if ha == "away":
        return -mag
    return 0.0


def win_probability_home(
    margin_home: float,
    *,
    neutral_site: object,
    home_team_id: str,
    away_team_id: str,
    game_week: int | None = None,
) -> float:
    """P(home wins) using calibrated global HFA and smoothed weekly β_margin."""
    from cfb_rating.weekly_logistic_coeffs import (
        beta_margin_for_week,
        global_hfa_log_odds,
    )

    beta_m = beta_margin_for_week(game_week)
    beta_diff, beta_same = global_hfa_log_odds()
    m = float(margin_home)
    if _is_neutral_site(neutral_site):
        x = beta_m * m
    elif same_state_home_game(home_team_id, away_team_id):
        x = beta_m * m + beta_same
    else:
        x = beta_m * m + beta_diff
    return _logistic_p_from_logit(x)