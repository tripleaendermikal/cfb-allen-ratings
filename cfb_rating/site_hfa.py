"""Site home-field advantage (margin points) including same-state reduction."""

from __future__ import annotations

import math

from cfb_rating.fbs_team_us_states import state_for_team

DEFAULT_SITE_HFA = 3.0
SAME_STATE_SITE_HFA = 1.56

def _logistic_p_home(margin_home: float, home_flag_val: float) -> float:
    x = 0.175 * margin_home + 0.475 * home_flag_val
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
) -> float:
    """P(home wins) with full logistic home_flag or same-state margin bump."""
    if _is_neutral_site(neutral_site):
        return _logistic_p_home(float(margin_home), 0.0)
    if same_state_home_game(home_team_id, away_team_id):
        return _logistic_p_home(float(margin_home) + SAME_STATE_SITE_HFA, 0.0)
    return _logistic_p_home(float(margin_home), 1.0)