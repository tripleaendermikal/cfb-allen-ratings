#!/usr/bin/env python3
"""Fit pooled-by-week logistic win models (Overall margin + split site HFA)."""

from __future__ import annotations

import argparse
import csv
import json
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from cfb_paths import REPO_ROOT as ROOT
from cfb_rating.weekly_logistic_coeffs import (  # noqa: E402
    DEFAULT_SMOOTH_SIGMA,
    attach_smoothed_margin,
)
from cfb_rating.weekly_logistic_win import (  # noqa: E402
    DEFAULT_MAX_WEEK,
    DEFAULT_SEASONS,
    MIN_GAMES_DEFAULT,
    build_chart_payload,
    build_observations,
    fit_all_weeks,
    fit_pooled_hfa_zero_intercept,
    fit_result_to_dict,
)

DEFAULT_CSV = ROOT / "data" / "weekly_logistic_win_model.csv"
DEFAULT_JSON = ROOT / "data" / "weekly_logistic_win_model.json"


def write_csv(path: Path, rows: list[dict]) -> None:
    if not rows:
        return
    fieldnames = list(rows[0].keys())
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--season",
        type=int,
        action="append",
        dest="seasons",
        help="Season year (repeat). Default 2021–2025",
    )
    parser.add_argument("--max-week", type=int, default=DEFAULT_MAX_WEEK)
    parser.add_argument("--min-n", type=int, default=MIN_GAMES_DEFAULT)
    parser.add_argument(
        "--same-week-ratings",
        action="store_true",
        help="Use Overall through game week W (includes that week's games; not pre-game)",
    )
    parser.add_argument(
        "--ratings-week-offset",
        type=int,
        default=0,
        help="Extra week offset when --same-week-ratings (legacy)",
    )
    parser.add_argument("--csv-out", type=Path, default=DEFAULT_CSV)
    parser.add_argument("--json-out", type=Path, default=DEFAULT_JSON)
    parser.add_argument(
        "--smooth-sigma",
        type=float,
        default=DEFAULT_SMOOTH_SIGMA,
        help="Gaussian σ (weeks) for production β_margin smoothing",
    )
    args = parser.parse_args()
    seasons = tuple(args.seasons or DEFAULT_SEASONS)

    pregame = not args.same_week_ratings
    obs, build_stats = build_observations(
        seasons,
        max_week=args.max_week,
        pregame=pregame,
        ratings_week_offset=args.ratings_week_offset,
    )
    if not obs:
        print("No observations; check games CSVs and previous_years.json", file=sys.stderr)
        return 1

    beta_hfa_diff, beta_hfa_same, hfa_se, hfa_ok = fit_pooled_hfa_zero_intercept(obs)
    global_hfa = {
        "intercept": 0.0,
        "beta_hfa_diff": beta_hfa_diff,
        "beta_hfa_same": beta_hfa_same,
        "se_beta_hfa_diff": hfa_se["beta_hfa_diff"],
        "se_beta_hfa_same": hfa_se["beta_hfa_same"],
        "converged": hfa_ok,
    }
    by_week = fit_all_weeks(
        obs,
        max_week=args.max_week,
        min_n=args.min_n,
        beta_hfa_diff=beta_hfa_diff,
        beta_hfa_same=beta_hfa_same,
    )
    week_rows = [fit_result_to_dict(f) for f in by_week]
    margin_smoothed = attach_smoothed_margin(week_rows, sigma=args.smooth_sigma)
    write_csv(args.csv_out, week_rows)

    payload = {
        "seasons": list(seasons),
        "max_week": args.max_week,
        "min_n": args.min_n,
        "pregame_ratings": pregame,
        "ratings_week_offset": args.ratings_week_offset,
        "build_stats": build_stats,
        "n_observations": len(obs),
        "notes": (
            "Pre-game mode: week W games use Overall through week W-1 from previous_years.json; "
            "week 1 uses preseason_blended. Ties count as home losses."
            if pregame
            else "Same-week Overall (includes that week's results). Ties count as home losses."
        ),
        "model_spec": {
            "intercept": 0,
            "hfa_constant_all_weeks": True,
            "beta_margin_varies_by_week": True,
            "production_uses_smoothed_beta_margin": True,
        },
        "smoothing": {
            "method": "gaussian_inverse_variance",
            "sigma_weeks": args.smooth_sigma,
        },
        "global_hfa": global_hfa,
        "ridge_hfa": 1.0,
        "production_reference": {
            "beta_margin": 0.175,
            "beta_hfa_diff": 0.475,
            "beta_hfa_same_margin_bump": 1.56,
            "implied_margin_units_diff_hfa": round(0.475 / 0.175, 4),
        },
        "by_week": week_rows,
        "chart": build_chart_payload(
            by_week,
            global_hfa=global_hfa,
            beta_margin_smoothed=margin_smoothed,
        ),
    }
    args.json_out.parent.mkdir(parents=True, exist_ok=True)
    args.json_out.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")

    print(f"Observations: {len(obs)} (seasons {min(seasons)}–{max(seasons)})")
    for k, v in build_stats.items():
        if v:
            print(f"  {k}: {v}")
    print(f"Fitted {len(by_week)} weeks (min_n={args.min_n})")
    print(f"Wrote {args.csv_out}")
    print(f"Wrote {args.json_out}")
    print(
        f"\nGlobal HFA (intercept 0, constant all weeks): "
        f"hfa_diff={beta_hfa_diff:.4f}, hfa_same={beta_hfa_same:.4f}"
    )
    print("Per-week: only β_margin is estimated.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())