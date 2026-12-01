#!/usr/bin/env python3
"""Train Model C: four lag margins + log athletics spend + coaching dummies."""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

import numpy as np

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))

from cfb_paths import REPO_ROOT
from cfb_rating.athletics_spend import expense_metadata, load_athletics_expenses_usd, log_expense_feature
from cfb_rating.coaching_adjustment import (
    coaching_change_for_season,
    load_coaching_changes,
    margin_adjustment_for_change,
)
from cfb_rating.preseason_resource_model import FEATURE_NAMES
from scripts.preseason_regression import (
    final_season_table,
    group_for_team,
    lag_season_table,
    model_b_base_margin,
)

OUT_JSON = REPO_ROOT / "data" / "preseason_resource_model.json"
TRAIN_TARGETS = (2022, 2023, 2024)
HOLDOUT = 2025
LAG_YEARS_BASE = 2018


def build_season_tables(seasons: range | tuple[int, ...]) -> tuple[dict[int, dict[str, float]], dict[int, dict]]:
    import json

    archived = json.loads((REPO_ROOT / "data" / "previous_years.json").read_text()).get("seasons", {})
    margins: dict[int, dict[str, float]] = {}
    meta: dict[int, dict] = {}
    for year in seasons:
        if str(year) in archived:
            margins[year], meta[year] = final_season_table(year)
        else:
            margins[year], meta[year] = lag_season_table(year, archived)
    return margins, meta


def panel_rows(
    target_season: int,
    margins: dict[int, dict[str, float]],
    meta: dict[int, dict],
    expenses: dict[str, int],
    changes: list[dict],
    *,
    log_spend_mean: float,
) -> list[dict]:
    lag_years = tuple(range(target_season - 4, target_season))
    if lag_years[0] < LAG_YEARS_BASE:
        return []
    anchor = meta.get(target_season - 1, {})
    rows: list[dict] = []
    for team_id, (name, conf) in anchor.items():
        if team_id not in expenses:
            continue
        lags: list[float] = []
        ok = True
        for y in lag_years:
            if team_id not in margins.get(y, {}):
                ok = False
                break
            lags.append(margins[y][team_id])
        if not ok or team_id not in margins.get(target_season, {}):
            continue
        y_true = margins[target_season][team_id]
        g = group_for_team(team_id, conf)
        groups = [0.0] * 4
        groups[g] = 1.0
        ch = coaching_change_for_season(team_id, target_season, changes)
        vol = inv = 0.0
        if ch:
            ini = (ch.get("departure_initiator") or "").strip()
            if ini == "voluntary":
                vol = 1.0
            elif ini == "involuntary":
                inv = 1.0
        data_for_b = {y: margins[y] for y in lag_years}
        model_b = model_b_base_margin(team_id, conf, lag_years, data_for_b)
        model_b_coach = model_b + margin_adjustment_for_change(ch)
        rows.append(
            {
                "team_id": team_id,
                "team_name": name,
                "conference": conf,
                "target_season": target_season,
                "y": y_true,
                "features": lags
                + [log_expense_feature(expenses[team_id]) - log_spend_mean]
                + groups
                + [vol, inv],
                "model_b": model_b,
                "model_b_coaching": model_b_coach,
            }
        )
    return rows


def ridge_fit(X: np.ndarray, y: np.ndarray, alpha: float) -> tuple[float, np.ndarray]:
    n_feat = X.shape[1]
    xt_x = X.T @ X
    reg = alpha * np.eye(n_feat)
    beta = np.linalg.solve(xt_x + reg, X.T @ y)
    intercept = float(np.mean(y - X @ beta))
    return intercept, beta


def standardize_train(
    X: np.ndarray, y: np.ndarray
) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, float, float]:
    x_mean = X.mean(axis=0)
    x_std = X.std(axis=0)
    x_std[x_std < 1e-8] = 1.0
    y_mean = float(y.mean())
    y_std = float(y.std()) if y.std() > 1e-8 else 1.0
    Xs = (X - x_mean) / x_std
    ys = (y - y_mean) / y_std
    return Xs, ys, x_mean, x_std, y_mean, y_std


def mae(y: np.ndarray, yhat: np.ndarray) -> float:
    return float(np.mean(np.abs(y - yhat)))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--ridge-alpha",
        type=float,
        default=0.5,
        help="Ridge penalty on standardized features (default 0.5)",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=OUT_JSON,
        help="JSON path for fitted coefficients",
    )
    args = parser.parse_args()

    expenses = load_athletics_expenses_usd()
    if len(expenses) < 120:
        raise SystemExit(f"Expected ~128 expense rows, got {len(expenses)}")

    log_spend = {tid: log_expense_feature(amt) for tid, amt in expenses.items()}
    log_spend_mean = float(np.mean(list(log_spend.values())))

    seasons = range(LAG_YEARS_BASE, HOLDOUT + 1)
    margins, meta = build_season_tables(seasons)
    changes = load_coaching_changes()

    train_rows: list[dict] = []
    for t in TRAIN_TARGETS:
        train_rows.extend(
            panel_rows(t, margins, meta, expenses, changes, log_spend_mean=log_spend_mean)
        )
    holdout_rows = panel_rows(
        HOLDOUT, margins, meta, expenses, changes, log_spend_mean=log_spend_mean
    )

    if not train_rows or not holdout_rows:
        raise SystemExit("Insufficient panel rows for train/holdout")

    X_train = np.array([r["features"] for r in train_rows], dtype=float)
    y_train = np.array([r["y"] for r in train_rows], dtype=float)
    X_hold = np.array([r["features"] for r in holdout_rows], dtype=float)
    y_hold = np.array([r["y"] for r in holdout_rows], dtype=float)

    Xs, ys, x_mean, x_std, y_mean, y_std = standardize_train(X_train, y_train)
    intercept_s, beta_s = ridge_fit(Xs, ys, args.ridge_alpha)

    def predict_raw(X: np.ndarray) -> np.ndarray:
        Xn = (X - x_mean) / x_std
        yhat_s = intercept_s + Xn @ beta_s
        return yhat_s * y_std + y_mean

    yhat_train = predict_raw(X_train)
    yhat_hold = predict_raw(X_hold)

    baseline_hold = np.array([r["model_b_coaching"] for r in holdout_rows])
    baseline_train = np.array([r["model_b_coaching"] for r in train_rows])

    # Unstandardized coefficients for inference on raw features (approximate)
    scale = beta_s * (y_std / x_std)
    intercept_raw = y_mean - float(np.sum(scale * x_mean)) + intercept_s * y_std

    coef_map = {name: float(scale[i]) for i, name in enumerate(FEATURE_NAMES)}

    payload: dict = {
        "model": "preseason_resource_model_c",
        "description": (
            "Ridge regression predicting final overall_margin from four lag seasons, "
            "log10(athletics expenses in millions), conference group dummies, and "
            "coaching-change indicators."
        ),
        "intercept": round(intercept_raw, 6),
        "coefficients": {k: round(v, 6) for k, v in coef_map.items()},
        "feature_names": list(FEATURE_NAMES),
        "ridge_alpha": args.ridge_alpha,
        "train_seasons": list(TRAIN_TARGETS),
        "train_seasons_through": max(TRAIN_TARGETS),
        "holdout_season": HOLDOUT,
        "metrics": {
            "train_mae": round(mae(y_train, yhat_train), 4),
            "holdout_mae": round(mae(y_hold, yhat_hold), 4),
            "train_n": len(train_rows),
            "holdout_n": len(holdout_rows),
        },
        "baseline": {
            "name": "model_b_plus_coaching",
            "train_mae": round(mae(y_train, baseline_train), 4),
            "holdout_mae": round(mae(y_hold, baseline_hold), 4),
        },
        "expenses": expense_metadata(),
        "log_expense_center": round(log_spend_mean, 6),
        "updated_at": datetime.now(timezone.utc).isoformat(),
    }

    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")

    print(
        f"Train MAE Model C={payload['metrics']['train_mae']:.4f} "
        f"(n={payload['metrics']['train_n']})"
    )
    print(
        f"Holdout {HOLDOUT} MAE Model C={payload['metrics']['holdout_mae']:.4f} "
        f"vs Model B+coaching={payload['baseline']['holdout_mae']:.4f}"
    )
    print(f"Wrote {args.output}")
    for name in FEATURE_NAMES:
        print(f"  {name}: {coef_map[name]:+.4f}")


if __name__ == "__main__":
    main()