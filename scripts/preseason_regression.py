#!/usr/bin/env python3
"""Reproduce preseason lag-rating regressions (see docs/preseason_regression.md)."""

from __future__ import annotations

import argparse
import csv
import json
from collections import Counter, defaultdict
from pathlib import Path

from cfb_paths import REPO_ROOT, data_root
from cfb_rating.coaching_adjustment import (
    COACHING_ADJ_INVOLUNTARY,
    COACHING_ADJ_VOLUNTARY,
    coaching_change_for_season,
    load_coaching_changes,
    margin_adjustment_for_change,
)
from cfb_rating.espn_fpi_proxy import load_fpi_2020_tables

PREVIOUS_YEARS = REPO_ROOT / "data" / "previous_years.json"
RANKINGS_JSON = REPO_ROOT / "data" / "rankings.json"
WEEKLY_RANKINGS_CSV = data_root() / "cfb_2026_in_season_weekly_rankings.csv"

# Model B coefficients (fixed after fit on 2025 holdout; see docs/preseason_regression.md)
MODEL_B_BETA_BY_SLOT = (0.027752, 0.132481, 0.038620, 0.443463)
MODEL_B_ALPHAS = (2.6515, 2.1851, -3.2675, -8.3003)

GROUP_NAMES = [
    "SEC / Notre Dame / Big Ten",
    "ACC / Big 12",
    "Pac-12 / MWC / American / Sun Belt",
    "Rest",
]


def group_for_team(team_id: str, conference: str) -> int:
    conf = (conference or "").strip()
    if str(team_id) == "87" or conf in ("SEC", "Big Ten"):
        return 0
    if conf in ("ACC", "Big 12"):
        return 1
    if conf in ("Pac-12", "Mountain West", "American", "Sun Belt"):
        return 2
    return 3


def final_season_table(season: int) -> tuple[dict[str, float], dict[str, tuple[str, str]]]:
    payload = json.loads(PREVIOUS_YEARS.read_text(encoding="utf-8"))
    season_row = payload["seasons"][str(season)]
    final_week = season_row["final_week"]
    rows = season_row["by_week"].get(str(final_week)) or season_row["by_week"][final_week]
    margins: dict[str, float] = {}
    meta: dict[str, tuple[str, str]] = {}
    for row in rows:
        team_id = row["team_id"]
        margins[team_id] = float(row["overall_margin"])
        meta[team_id] = (row["team_name"], row.get("conference", "") or "")
    return margins, meta


def in_season_margins(season_year: int) -> tuple[dict[str, float], dict[str, tuple[str, str]], int]:
    if WEEKLY_RANKINGS_CSV.is_file():
        week_rows: dict[int, list[dict[str, str]]] = defaultdict(list)
        with WEEKLY_RANKINGS_CSV.open(newline="", encoding="utf-8-sig") as handle:
            for row in csv.DictReader(handle):
                week_raw = row.get("week")
                if not week_raw:
                    continue
                week_rows[int(week_raw)].append(row)
        if week_rows:
            week = max(week_rows)
            rows = week_rows[week]
            margins: dict[str, float] = {}
            meta: dict[str, tuple[str, str]] = {}
            for row in rows:
                overall = row.get("overall_margin")
                if not overall:
                    continue
                team_id = row["team_id"]
                margins[team_id] = float(overall)
                meta[team_id] = (row["team_name"], row.get("conference", "") or "")
            return margins, meta, week

    payload = json.loads(RANKINGS_JSON.read_text(encoding="utf-8"))
    if payload.get("current_week") is None:
        raise SystemExit("rankings.json missing current_week")
    week = int(payload["current_week"])
    rows = payload["by_week"].get(str(week)) or payload["by_week"][week]
    margins: dict[str, float] = {}
    meta: dict[str, tuple[str, str]] = {}
    for row in rows:
        overall = row.get("overall_margin")
        if overall is None:
            continue
        team_id = row["team_id"]
        margins[team_id] = float(overall)
        meta[team_id] = (row["team_name"], row.get("conference", "") or "")
    return margins, meta, week


def lag_season_table(
    year: int,
    archived: dict[str, object],
) -> tuple[dict[str, float], dict[str, tuple[str, str]]]:
    if year == 2020 and str(year) not in archived:
        return load_fpi_2020_tables()
    return final_season_table(year)


def model_b_base_margin(
    team_id: str,
    conf: str,
    lag_years: tuple[int, ...],
    data: dict[int, dict[str, float]],
) -> float:
    linear = 0.0
    for i, year in enumerate(lag_years):
        if team_id in data.get(year, {}):
            linear += MODEL_B_BETA_BY_SLOT[i] * data[year][team_id]
    return linear + MODEL_B_ALPHAS[group_for_team(team_id, conf)]


def predict_season_rankings(
    target_season: int,
    *,
    write_csv: Path | None = None,
    apply_coaching: bool = True,
    coaching_changes: list[dict] | None = None,
    lag_margin_source: str = "auto",
) -> list[dict]:
    """Model B forward projection for ``target_season`` using prior four lag years.

    ``lag_margin_source``:
    - ``auto``: final weeks for archived seasons; use in-season only for the lag
      year immediately before ``target_season`` when that year is still in progress.
    - ``final``: preseason backtest — all four lags from archived final weeks.
  """
    lag_years = tuple(range(target_season - 4, target_season))
    if lag_years[-1] >= target_season:
        raise ValueError("target_season too early for four-year lag")

    payload = json.loads(PREVIOUS_YEARS.read_text(encoding="utf-8"))
    archived = payload.get("seasons", {})

    data: dict[int, dict[str, float]] = {}
    meta: dict[int, dict[str, tuple[str, str]]] = {}
    latest_week: int | None = None
    latest_lag = lag_years[-1]
    if lag_margin_source == "final":
        for year in lag_years:
            data[year], meta[year] = lag_season_table(year, archived)
    else:
        for year in lag_years[:-1]:
            data[year], meta[year] = lag_season_table(year, archived)
        use_in_season = target_season == latest_lag + 1 and str(latest_lag) in archived
        if use_in_season:
            data[latest_lag], meta[latest_lag], latest_week = in_season_margins(latest_lag)
        elif str(latest_lag) in archived:
            data[latest_lag], meta[latest_lag] = lag_season_table(latest_lag, archived)
        else:
            data[latest_lag], meta[latest_lag], latest_week = in_season_margins(latest_lag)

    anchor_meta = meta.get(lag_years[-1]) or meta.get(lag_years[-2], {})
    team_ids = sorted(anchor_meta.keys(), key=lambda tid: anchor_meta.get(tid, ("", ""))[0])
    changes = coaching_changes if coaching_changes is not None else load_coaching_changes()

    def lag_value(tid: str, year: int) -> str:
        if tid not in data.get(year, {}):
            return ""
        return f"{data[year][tid]:.4f}"

    scored: list[tuple[str, float]] = []
    row_by_team: dict[str, dict] = {}
    for team_id in team_ids:
        conf = anchor_meta.get(team_id, meta.get(lag_years[-2], {}).get(team_id, ("", "")))[1]
        base = model_b_base_margin(team_id, conf, lag_years, data)
        change = coaching_change_for_season(team_id, target_season, changes) if apply_coaching else None
        adj = margin_adjustment_for_change(change)
        predicted = base + adj
        scored.append((team_id, predicted))
        name = anchor_meta.get(team_id, ("", ""))[0]
        row_by_team[team_id] = {
            "team_id": team_id,
            "team_name": name,
            "conference": conf,
            "group": group_for_team(team_id, conf) + 1,
            "base_predicted_margin": round(base, 4),
            "coaching_adjustment": round(adj, 4),
            f"predicted_overall_margin_{target_season}": round(predicted, 4),
            "coaching_departure_initiator": (change or {}).get("departure_initiator") or "",
            "coaching_outgoing": (change or {}).get("outgoing_coach") or "",
            "coaching_incoming": (change or {}).get("incoming_coach") or "",
            **{f"r_{y}": lag_value(team_id, y) for y in lag_years},
        }

    rows_out: list[dict] = []
    for rank, (team_id, _) in enumerate(sorted(scored, key=lambda x: -x[1]), start=1):
        row = dict(row_by_team[team_id])
        row["rank"] = rank
        rows_out.append(row)

    if write_csv:
        write_csv.parent.mkdir(parents=True, exist_ok=True)
        with write_csv.open("w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=list(rows_out[0].keys()))
            writer.writeheader()
            writer.writerows(rows_out)
        week_note = f"week {latest_week}" if latest_week else "final week"
        print(
            f"Wrote {len(rows_out)} projected {target_season} rows to {write_csv} "
            f"({lag_years[-1]} inputs: {week_note}; coaching_adj={apply_coaching})"
        )
    return rows_out


def predict_2027_rankings(**kwargs) -> list[dict]:
    out = REPO_ROOT / "data" / f"preseason_2027_predicted_rankings.csv"
    return predict_season_rankings(2027, write_csv=kwargs.pop("write_csv", out), **kwargs)


def main() -> None:
    import numpy as np
    from scipy.optimize import lsq_linear, nnls

    years = [2021, 2022, 2023, 2024, 2025]
    data: dict[int, dict[str, float]] = {}
    meta: dict[int, dict[str, tuple[str, str]]] = {}
    for year in years:
        data[year], meta[year] = final_season_table(year)

    team_ids = sorted(set.intersection(*[set(data[y]) for y in years]))
    n = len(team_ids)
    x_rating = np.column_stack([[data[y][tid] for tid in team_ids] for y in years[:-1]])
    y = np.array([data[2025][tid] for tid in team_ids])

    groups = [
        group_for_team(tid, meta[2025][tid][1] or meta[2024][tid][1]) for tid in team_ids
    ]

    betas_a, _ = nnls(x_rating, y)
    y_a = x_rating @ betas_a
    ss_tot = np.sum((y - np.mean(y)) ** 2)

    dummies = np.zeros((n, 4))
    for i, g in enumerate(groups):
        dummies[i, g] = 1.0
    x_full = np.hstack([x_rating, dummies])
    lower = [0.0, 0.0, 0.0, 0.0, -np.inf, -np.inf, -np.inf, -np.inf]
    result = lsq_linear(x_full, y, bounds=(lower, np.inf), method="trf")
    betas_b = result.x[:4]
    alphas = result.x[4:]
    y_b = x_full @ result.x

    def metrics(y_hat: np.ndarray) -> tuple[float, float, float]:
        ss_res = np.sum((y - y_hat) ** 2)
        return (
            float(np.sqrt(ss_res / n)),
            float(np.mean(np.abs(y - y_hat))),
            float(1 - ss_res / ss_tot),
        )

    print(f"Teams in all seasons: {n}\n")

    print("Model A (intercept = 0, betas >= 0)")
    for year, beta in zip(years[:-1], betas_a):
        print(f"  {year}: {beta:.6f}")
    print(f"  beta sum: {betas_a.sum():.6f}")
    rmse, mae, r2 = metrics(y_a)
    print(f"  RMSE={rmse:.4f} MAE={mae:.4f} R2={r2:.4f}\n")

    print("Model B (group intercepts, betas >= 0)")
    for year, beta in zip(years[:-1], betas_b):
        print(f"  {year}: {beta:.6f}")
    print(f"  beta sum: {betas_b.sum():.6f}")
    for idx, (name, alpha) in enumerate(zip(GROUP_NAMES, alphas)):
        print(f"  alpha group {idx + 1} ({name}): {alpha:.4f}")
    rmse, mae, r2 = metrics(y_b)
    print(f"  RMSE={rmse:.4f} MAE={mae:.4f} R2={r2:.4f}\n")

    by_group: dict[int, Counter[str]] = defaultdict(Counter)
    for tid, g in zip(team_ids, groups):
        conf = meta[2025][tid][1] or meta[2024][tid][1] or "?"
        by_group[g][conf] += 1
    for g in range(4):
        print(f"Group {g + 1} conferences: {dict(by_group[g])}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--predict-season",
        type=int,
        default=None,
        metavar="YEAR",
        help="Forward Model B projection season (e.g. 2027)",
    )
    parser.add_argument(
        "--predict-2027-only",
        action="store_true",
        help="Shortcut: project 2027 only (skip refit)",
    )
    parser.add_argument(
        "--no-coaching-adjustment",
        action="store_true",
        help="Omit coaching-change margin bumps",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=None,
        help="CSV output path (default: data/preseason_<YEAR>_predicted_rankings.csv)",
    )
    args = parser.parse_args()

    apply_coaching = not args.no_coaching_adjustment

    if args.predict_2027_only or args.predict_season == 2027:
        target = 2027
        out = args.output or REPO_ROOT / "data" / f"preseason_{target}_predicted_rankings.csv"
        rows = predict_season_rankings(
            target,
            write_csv=out,
            apply_coaching=apply_coaching,
        )
        for row in rows[:25]:
            adj = row["coaching_adjustment"]
            adj_s = f" (coaching {adj:+.1f})" if adj else ""
            print(
                f"{row['rank']:3d}  {row[f'predicted_overall_margin_{target}']:7.2f}{adj_s}  "
                f"{row['team_name']} ({row['conference']})"
            )
    elif args.predict_season:
        out = args.output or REPO_ROOT / "data" / f"preseason_{args.predict_season}_predicted_rankings.csv"
        predict_season_rankings(
            args.predict_season,
            write_csv=out,
            apply_coaching=apply_coaching,
        )
    else:
        main()