#!/usr/bin/env python3
"""Test mean-reversion: prior-year Model B surprise vs next-year overall margin."""

from __future__ import annotations

import argparse
import csv
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

import numpy as np

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))

from cfb_paths import REPO_ROOT
from cfb_rating.coaching_adjustment import (
    coaching_change_for_season,
    load_coaching_changes,
    margin_adjustment_for_change,
)
from scripts.preseason_regression import (
    PREVIOUS_YEARS,
    final_season_table,
    lag_season_table,
    model_b_base_margin,
)

TRAIN_TARGETS = (2022, 2023, 2024)
HOLDOUT = 2025
EARLIEST_MARGIN_YEAR = 2017


def load_all_margins(years: range) -> tuple[dict[int, dict[str, float]], dict[int, dict]]:
    archived = json.loads(PREVIOUS_YEARS.read_text(encoding="utf-8")).get("seasons", {})
    margins: dict[int, dict[str, float]] = {}
    meta: dict[int, dict] = {}
    for year in years:
        if str(year) in archived:
            margins[year], meta[year] = final_season_table(year)
        else:
            margins[year], meta[year] = lag_season_table(year, archived)
    return margins, meta


def panel_row(
    target: int,
    team_id: str,
    conf: str,
    margins: dict[int, dict[str, float]],
    changes: list[dict],
) -> dict | None:
    lag_pred = tuple(range(target - 4, target))
    lag_surp = tuple(range(target - 5, target - 1))
    if lag_surp[0] < EARLIEST_MARGIN_YEAR:
        return None
    for y in lag_pred + (target - 1, target):
        if team_id not in margins.get(y, {}):
            return None

    base = model_b_base_margin(team_id, conf, lag_pred, margins)
    pred_prior = model_b_base_margin(team_id, conf, lag_surp, margins)
    actual_prior = margins[target - 1][team_id]
    surprise = actual_prior - pred_prior
    actual = margins[target][team_id]
    ch = coaching_change_for_season(team_id, target, changes)
    coach = margin_adjustment_for_change(ch)

    return {
        "target_season": target,
        "team_id": team_id,
        "conference": conf,
        "actual": actual,
        "model_b": base,
        "model_b_coaching": base + coach,
        "prior_surprise": surprise,
        "coaching_adjustment": coach,
        "residual_b": actual - base,
        "residual_b_coaching": actual - (base + coach),
    }


def fit_gamma(surprise: np.ndarray, residual: np.ndarray) -> tuple[float, float]:
    """OLS residual = gamma * surprise; returns (gamma, intercept)."""
    if len(surprise) < 3:
        return 0.0, 0.0
    x = np.column_stack([surprise, np.ones_like(surprise)])
    coef, _, _, _ = np.linalg.lstsq(x, residual, rcond=None)
    return float(coef[0]), float(coef[1])


def mae(pred: np.ndarray, actual: np.ndarray) -> float:
    return float(np.mean(np.abs(actual - pred)))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--output-json",
        type=Path,
        default=REPO_ROOT / "data" / "preseason_mean_reversion.json",
    )
    parser.add_argument(
        "--output-csv",
        type=Path,
        default=REPO_ROOT / "data" / "preseason_mean_reversion_holdout_2025.csv",
    )
    args = parser.parse_args()

    years = range(EARLIEST_MARGIN_YEAR, HOLDOUT + 1)
    margins, meta = load_all_margins(years)
    changes = load_coaching_changes()

    rows: list[dict] = []
    for target in (*TRAIN_TARGETS, HOLDOUT):
        anchor = meta.get(target - 1, {})
        for team_id, (_, conf) in anchor.items():
            row = panel_row(target, team_id, conf, margins, changes)
            if row:
                name = anchor[team_id][0]
                row["team_name"] = name
                rows.append(row)

    train = [r for r in rows if r["target_season"] in TRAIN_TARGETS]
    hold = [r for r in rows if r["target_season"] == HOLDOUT]

    s_train = np.array([r["prior_surprise"] for r in train])
    res_b = np.array([r["residual_b"] for r in train])
    res_bc = np.array([r["residual_b_coaching"] for r in train])

    gamma_b, intercept_b = fit_gamma(s_train, res_b)
    gamma_bc, intercept_bc = fit_gamma(s_train, res_bc)

    def predict_row(r: dict, *, use_coaching: bool) -> float:
        if use_coaching:
            return r["model_b_coaching"] + intercept_bc + gamma_bc * r["prior_surprise"]
        return r["model_b"] + intercept_b + gamma_b * r["prior_surprise"]

    def eval_split(split: list[dict], *, use_coaching: bool, use_reversion: bool) -> float:
        actual = np.array([r["actual"] for r in split])
        if use_reversion:
            pred = np.array([predict_row(r, use_coaching=use_coaching) for r in split])
        elif use_coaching:
            pred = np.array([r["model_b_coaching"] for r in split])
        else:
            pred = np.array([r["model_b"] for r in split])
        return mae(pred, actual)

    metrics = {
        "train_n": len(train),
        "holdout_n": len(hold),
        "gamma_on_residual_model_b": round(gamma_b, 4),
        "intercept_model_b": round(intercept_b, 4),
        "gamma_on_residual_model_b_coaching": round(gamma_bc, 4),
        "intercept_model_b_coaching": round(intercept_bc, 4),
        "mae_train": {
            "model_b": round(eval_split(train, use_coaching=False, use_reversion=False), 4),
            "model_b_reversion": round(eval_split(train, use_coaching=False, use_reversion=True), 4),
            "model_b_coaching": round(eval_split(train, use_coaching=True, use_reversion=False), 4),
            "model_b_coaching_reversion": round(
                eval_split(train, use_coaching=True, use_reversion=True), 4
            ),
        },
        "mae_holdout_2025": {
            "model_b": round(eval_split(hold, use_coaching=False, use_reversion=False), 4),
            "model_b_reversion": round(eval_split(hold, use_coaching=False, use_reversion=True), 4),
            "model_b_coaching": round(eval_split(hold, use_coaching=True, use_reversion=False), 4),
            "model_b_coaching_reversion": round(
                eval_split(hold, use_coaching=True, use_reversion=True), 4
            ),
        },
    }

    payload = {
        "description": (
            "Prior-year surprise = actual overall_margin in T-1 minus Model B prediction for T-1 "
            "(lags T-5..T-2). Next-year prediction adds gamma * surprise to Model B (or Model B + coaching)."
        ),
        "train_seasons": list(TRAIN_TARGETS),
        "holdout_season": HOLDOUT,
        "metrics": metrics,
        "updated_at": datetime.now(timezone.utc).isoformat(),
    }
    args.output_json.parent.mkdir(parents=True, exist_ok=True)
    args.output_json.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")

    hold_sorted = sorted(hold, key=lambda r: abs(r["prior_surprise"]), reverse=True)
    with args.output_csv.open("w", newline="", encoding="utf-8") as f:
        fields = [
            "team_id",
            "team_name",
            "conference",
            "prior_surprise",
            "model_b",
            "model_b_coaching",
            "pred_b_reversion",
            "pred_b_coaching_reversion",
            "actual_2025",
        ]
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        for r in hold_sorted:
            w.writerow(
                {
                    "team_id": r["team_id"],
                    "team_name": r["team_name"],
                    "conference": r["conference"],
                    "prior_surprise": round(r["prior_surprise"], 4),
                    "model_b": round(r["model_b"], 4),
                    "model_b_coaching": round(r["model_b_coaching"], 4),
                    "pred_b_reversion": round(predict_row(r, use_coaching=False), 4),
                    "pred_b_coaching_reversion": round(predict_row(r, use_coaching=True), 4),
                    "actual_2025": round(r["actual"], 4),
                }
            )

    print(json.dumps(metrics, indent=2))
    print(f"\nWrote {args.output_json} and {args.output_csv}")
    print("\nInterpretation:")
    if gamma_b < 0:
        print("  Negative gamma => teams that beat Model B last year tend to fall back next year.")
    elif gamma_b > 0:
        print("  Positive gamma => surprises persist (momentum), not mean reversion.")
    else:
        print("  Gamma ~ 0 => no detectable surprise signal.")


if __name__ == "__main__":
    main()