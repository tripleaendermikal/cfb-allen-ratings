"""Model C: prior margins + athletic spend + coaching-change dummies."""

from __future__ import annotations

import json
from pathlib import Path

from cfb_paths import REPO_ROOT
from cfb_rating.athletics_spend import load_athletics_expenses_usd, log_expense_feature
from cfb_rating.coaching_adjustment import (
    coaching_change_for_season,
    load_coaching_changes,
    margin_adjustment_for_change,
)
from scripts.preseason_regression import group_for_team, model_b_base_margin

DEFAULT_COEFFICIENTS_JSON = REPO_ROOT / "data" / "preseason_resource_model.json"

FEATURE_NAMES = (
    "r_lag1",
    "r_lag2",
    "r_lag3",
    "r_lag4",
    "log_expense_musd",
    "group_1",
    "group_2",
    "group_3",
    "group_4",
    "coaching_voluntary",
    "coaching_involuntary",
)


def load_resource_model(path: Path | None = None) -> dict:
    p = path or DEFAULT_COEFFICIENTS_JSON
    if not p.is_file():
        raise FileNotFoundError(p)
    return json.loads(p.read_text(encoding="utf-8"))


def _coef_vector(payload: dict) -> tuple[float, list[float]]:
    intercept = float(payload["intercept"])
    coefs = [float(payload["coefficients"][name]) for name in FEATURE_NAMES]
    return intercept, coefs


def coaching_dummies_for_season(
    team_id: str,
    target_season: int,
    changes: list[dict] | None = None,
) -> tuple[float, float]:
    ch = coaching_change_for_season(team_id, target_season, changes or load_coaching_changes())
    if not ch:
        return 0.0, 0.0
    ini = (ch.get("departure_initiator") or "").strip()
    if ini == "voluntary":
        return 1.0, 0.0
    if ini == "involuntary":
        return 0.0, 1.0
    return 0.0, 0.0


def feature_vector(
    team_id: str,
    conference: str,
    lag_margins: tuple[float, float, float, float],
    *,
    expenses_usd: int | None = None,
    target_season: int | None = None,
    coaching_changes: list[dict] | None = None,
    log_expense_center: float | None = None,
) -> list[float]:
    spend = expenses_usd
    if spend is None:
        spend = load_athletics_expenses_usd().get(str(team_id))
    if spend is None:
        raise KeyError(f"No athletics expense for team_id {team_id}")

    g = group_for_team(team_id, conference)
    groups = [0.0] * 4
    groups[g] = 1.0
    vol, inv = (
        coaching_dummies_for_season(team_id, target_season, coaching_changes)
        if target_season is not None
        else (0.0, 0.0)
    )
    return [
        lag_margins[0],
        lag_margins[1],
        lag_margins[2],
        lag_margins[3],
        (
            log_expense_feature(spend, center=log_expense_center)
            if log_expense_center is not None
            else log_expense_feature(spend)
        ),
        *groups,
        vol,
        inv,
    ]


def predict_margin(
    team_id: str,
    conference: str,
    lag_margins: tuple[float, float, float, float],
    *,
    target_season: int | None = None,
    coaching_changes: list[dict] | None = None,
    model: dict | None = None,
) -> float:
    payload = model or load_resource_model()
    intercept, coefs = _coef_vector(payload)
    center = payload.get("log_expense_center")
    log_center = float(center) if center is not None else None
    x = feature_vector(
        team_id,
        conference,
        lag_margins,
        target_season=target_season,
        coaching_changes=coaching_changes,
        log_expense_center=log_center,
    )
    return intercept + sum(c * xi for c, xi in zip(coefs, x))


def model_b_with_coaching(
    team_id: str,
    conference: str,
    lag_years: tuple[int, ...],
    data: dict[int, dict[str, float]],
    target_season: int,
    coaching_changes: list[dict] | None = None,
) -> float:
    base = model_b_base_margin(team_id, conference, lag_years, data)
    ch = coaching_change_for_season(team_id, target_season, coaching_changes or load_coaching_changes())
    return base + margin_adjustment_for_change(ch)


def describe_model(payload: dict | None = None) -> str:
    data = payload or load_resource_model()
    lines = [
        f"Model C (train through {data.get('train_seasons_through')}, "
        f"holdout {data.get('holdout_season')})",
        f"  MAE train={data.get('metrics', {}).get('train_mae')} "
        f"holdout={data.get('metrics', {}).get('holdout_mae')}",
        f"  vs Model B+coaching holdout MAE={data.get('baseline', {}).get('model_b_coaching_holdout_mae')}",
    ]
    return "\n".join(lines)