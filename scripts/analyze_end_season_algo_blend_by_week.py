#!/usr/bin/env python3
"""Estimate blend weights (preseason / some preseason / no preseason) by week.

For each regular-season week W and seasons 2021–2025, fit nonnegative weights that
sum to 100% and best predict each team's end-of-regular-season *No Preseason*
(algorithm_margin) from that week's three margin columns.
"""

from __future__ import annotations

import argparse
import csv
import json
import sys
from pathlib import Path

import numpy as np
from scipy.optimize import minimize

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from cfb_rating.in_season import (  # noqa: E402
    load_preseason_margins,
    overall_blend_weights,
)

PREVIOUS_YEARS = REPO_ROOT / "data" / "previous_years.json"
DEFAULT_SEASONS = tuple(range(2021, 2026))
DEFAULT_JSON = REPO_ROOT / "data" / "end_season_algo_blend_by_week.json"
DEFAULT_CSV = REPO_ROOT / "data" / "end_season_algo_blend_by_week.csv"
DEFAULT_OVERALL_JSON = REPO_ROOT / "data" / "overall_blend_by_fbs_games.json"
DEFAULT_FULL_ALGO_GAMES = 10


def _season_target_week(season_obj: dict) -> int:
    reg = season_obj.get("regular_season_final_week")
    if reg is not None:
        return int(reg)
    weeks = season_obj.get("weeks") or []
    if weeks:
        wmax = max(int(w) for w in weeks)
        return max(1, wmax - 1)
    return 14


def _preseason_by_team(season: int) -> dict[str, float]:
    path = REPO_ROOT / "data" / "preseason_blended" / f"Preseason_{season}_blended.csv"
    if not path.is_file():
        path = REPO_ROOT / "cfb_data" / f"Preseason_{season}_blended.csv"
    if not path.is_file():
        return {}
    return load_preseason_margins(path)


def build_rows(
    seasons: tuple[int, ...],
    *,
    max_predictor_week: int = 14,
) -> tuple[dict[int, list[tuple]], dict]:
    payload = json.loads(PREVIOUS_YEARS.read_text(encoding="utf-8"))
    by_week_pool: dict[int, list[tuple[np.ndarray, float]]] = {
        w: [] for w in range(1, max_predictor_week + 1)
    }
    meta: dict = {"seasons": list(seasons), "target": "algorithm_margin_end_regular"}
    season_targets: dict[str, int] = {}

    for season in seasons:
        season_key = str(season)
        season_obj = payload.get("seasons", {}).get(season_key)
        if not season_obj:
            continue
        target_week = _season_target_week(season_obj)
        season_targets[season_key] = target_week
        pre_margins = _preseason_by_team(season)
        target_rows = {
            str(r["team_id"]): float(r["algorithm_margin"])
            for r in season_obj["by_week"].get(str(target_week), [])
            if r.get("team_id") is not None and r.get("algorithm_margin") is not None
        }
        for w in range(1, max_predictor_week + 1):
            week_rows = season_obj["by_week"].get(str(w), [])
            for row in week_rows:
                tid = str(row.get("team_id") or "").strip()
                if not tid or tid not in target_rows:
                    continue
                algo = row.get("algorithm_margin")
                some = row.get("some_preseason_margin")
                if algo is None or some is None:
                    continue
                pre = pre_margins.get(tid)
                if pre is None:
                    continue
                x = np.array([float(pre), float(some), float(algo)], dtype=float)
                y = float(target_rows[tid])
                gp = int(row.get("fbs_games_played") or 0)
                by_week_pool[w].append((x, y, gp, season, tid))

    meta["target_week_by_season"] = season_targets
    return by_week_pool, meta


def fit_simplex_weights(xy_list: list) -> dict:
    if len(xy_list) < 30:
        return {"n": len(xy_list), "skipped": True}
    X = np.array([t[0] for t in xy_list])
    y = np.array([t[1] for t in xy_list])
    gps = [t[2] for t in xy_list]

    def objective(w: np.ndarray) -> float:
        return float(np.sum((y - X @ w) ** 2))

    constraints = {"type": "eq", "fun": lambda w: float(np.sum(w) - 1.0)}
    bounds = [(0.0, 1.0), (0.0, 1.0), (0.0, 1.0)]
    w0 = np.array([1.0 / 3.0, 1.0 / 3.0, 1.0 / 3.0])
    res = minimize(objective, w0, method="SLSQP", bounds=bounds, constraints=constraints)
    w = res.x
    pred = X @ w
    ss_res = float(np.sum((y - pred) ** 2))
    ss_tot = float(np.sum((y - np.mean(y)) ** 2))
    r2 = 1.0 - ss_res / ss_tot if ss_tot > 0 else float("nan")
    rmse = float(np.sqrt(ss_res / len(y)))

    # Production rule at median games played this week (across team-seasons).
    med_gp = int(np.median(gps))
    w_pre_p, w_some_p, w_algo_p = overall_blend_weights(med_gp)
    prod_pred = (
        w_pre_p * X[:, 0] + w_some_p * X[:, 1] + w_algo_p * X[:, 2]
    )
    prod_rmse = float(np.sqrt(np.mean((y - prod_pred) ** 2)))

    return {
        "n": len(xy_list),
        "skipped": False,
        "converged": bool(res.success),
        "pct_preseason": round(100.0 * w[0], 2),
        "pct_some_preseason": round(100.0 * w[1], 2),
        "pct_no_preseason": round(100.0 * w[2], 2),
        "w_preseason": round(float(w[0]), 6),
        "w_some_preseason": round(float(w[1]), 6),
        "w_no_preseason": round(float(w[2]), 6),
        "r2": round(r2, 4),
        "rmse": round(rmse, 4),
        "median_fbs_games_played": med_gp,
        "production_pct_preseason": round(100.0 * w_pre_p, 2),
        "production_pct_some_preseason": round(100.0 * w_some_p, 2),
        "production_pct_no_preseason": round(100.0 * w_algo_p, 2),
        "production_rmse": round(prod_rmse, 4),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--season", type=int, action="append", dest="seasons")
    parser.add_argument("--max-week", type=int, default=14)
    parser.add_argument("--json-out", type=Path, default=DEFAULT_JSON)
    parser.add_argument("--csv-out", type=Path, default=DEFAULT_CSV)
    args = parser.parse_args()
    seasons = tuple(args.seasons or DEFAULT_SEASONS)

    pool, meta = build_rows(seasons, max_predictor_week=args.max_week)
    results: list[dict] = []
    for week in range(1, args.max_week + 1):
        rows = pool[week]
        fit = fit_simplex_weights(rows)
        fit["week"] = week
        results.append(fit)

    payload = {
        **meta,
        "max_predictor_week": args.max_week,
        "notes": (
            "At week W, each observation is one team-season: "
            "X = (preseason_blended, some_preseason_margin@W, algorithm_margin@W); "
            "Y = algorithm_margin at regular_season_final_week (15 in archive). "
            "Weights minimize squared error subject to w>=0 and sum(w)=1."
        ),
        "by_week": results,
    }
    args.json_out.parent.mkdir(parents=True, exist_ok=True)
    args.json_out.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")

    by_games: dict[str, list[float]] = {"0": [1.0, 0.0, 0.0]}
    for row in results:
        if row.get("skipped"):
            continue
        g = int(row["week"])
        if g >= DEFAULT_FULL_ALGO_GAMES:
            continue
        if g < 1:
            continue
        by_games[str(g)] = [
            row["w_preseason"],
            row["w_some_preseason"],
            row["w_no_preseason"],
        ]
    overall_payload = {
        "source": "end_season_algo_blend_by_week",
        "full_algorithm_at_games": DEFAULT_FULL_ALGO_GAMES,
        "notes": (
            "Overall margin weights by FBS games played; "
            f">= {DEFAULT_FULL_ALGO_GAMES} games is 100% no preseason (algorithm)."
        ),
        "by_fbs_games": by_games,
    }
    DEFAULT_OVERALL_JSON.write_text(
        json.dumps(overall_payload, indent=2) + "\n",
        encoding="utf-8",
    )

    fieldnames = [
        "week",
        "n",
        "pct_preseason",
        "pct_some_preseason",
        "pct_no_preseason",
        "r2",
        "rmse",
        "median_fbs_games_played",
        "production_pct_preseason",
        "production_pct_some_preseason",
        "production_pct_no_preseason",
        "production_rmse",
    ]
    with args.csv_out.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames, extrasaction="ignore")
        writer.writeheader()
        for row in results:
            if not row.get("skipped"):
                writer.writerow(row)

    print(f"Wrote {args.json_out}")
    print(f"Wrote {args.csv_out}")
    print(f"Wrote {DEFAULT_OVERALL_JSON}")
    print(f"Target weeks by season: {meta.get('target_week_by_season')}")
    for row in results:
        if row.get("skipped"):
            print(f"  W{row['week']}: n={row['n']} (skipped)")
            continue
        print(
            f"  W{row['week']:2d} n={row['n']:3d}  "
            f"pre={row['pct_preseason']:5.1f}%  some={row['pct_some_preseason']:5.1f}%  "
            f"no_pre={row['pct_no_preseason']:5.1f}%  R²={row['r2']:.3f}  "
            f"(prod no_pre={row['production_pct_no_preseason']:.1f}%)"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())