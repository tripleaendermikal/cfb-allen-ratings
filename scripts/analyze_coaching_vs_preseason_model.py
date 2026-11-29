#!/usr/bin/env python3
"""Compare actual YoY improvement vs Model B expectation (no coaching bump) for HC changes."""

from __future__ import annotations

import argparse
import csv
import json
import statistics
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))

from cfb_paths import REPO_ROOT
from cfb_rating.coaching_adjustment import (
    load_coaching_changes,
    margin_adjustment_for_change,
    reload_coaching_adjustments,
)
from cfb_rating.espn_fpi_proxy import load_fpi_2020_tables
from scripts.preseason_regression import (
    PREVIOUS_YEARS,
    final_season_table,
    in_season_margins,
    model_b_base_margin,
)


def load_lag_season(
    year: int,
    archived: set[str],
) -> tuple[dict[str, float], dict[str, tuple[str, str]]]:
    if year == 2020:
        return load_fpi_2020_tables()
    if str(year) not in archived:
        raise KeyError(year)
    return final_season_table(year)


def lag_years_for_target(target: int, archived: set[str]) -> tuple[int, ...] | None:
    lag_years = tuple(range(target - 4, target))
    for y in lag_years:
        if y == 2020:
            continue
        if str(y) not in archived:
            return None
    return lag_years


def load_final_margin(season: int) -> tuple[dict[str, float], dict[str, tuple[str, str]]]:
    if not PREVIOUS_YEARS.is_file():
        raise SystemExit(f"Missing {PREVIOUS_YEARS}")
    payload = json.loads(PREVIOUS_YEARS.read_text(encoding="utf-8"))
    if str(season) in payload.get("seasons", {}):
        return final_season_table(season)
    margins, meta, _week = in_season_margins(season)
    return margins, meta


def analyze(
    cycles: tuple[int, ...],
    *,
    out_path: Path,
) -> list[dict]:
    archived = set(json.loads(PREVIOUS_YEARS.read_text(encoding="utf-8")).get("seasons", {}))
    changes = load_coaching_changes()
    rows_out: list[dict] = []

    for target in cycles:
        lag_years = lag_years_for_target(target, archived)
        if lag_years is None:
            continue
        data_lags: dict[int, dict[str, float]] = {}
        meta_lags: dict[int, dict[str, tuple[str, str]]] = {}
        for y in lag_years:
            data_lags[y], meta_lags[y] = load_lag_season(y, archived)

        actual_T, meta_T = load_final_margin(target)
        prior_year = target - 1

        season_changes = [c for c in changes if int(c["carousel_cycle"]) == target]
        for change in season_changes:
            team_id = str(change["team_id"])
            if team_id not in actual_T or team_id not in data_lags.get(prior_year, {}):
                continue
            if 2020 in lag_years and team_id not in data_lags.get(2020, {}):
                continue
            conf = meta_T.get(team_id, meta_lags[prior_year].get(team_id, ("", "")))[1]
            if not conf and prior_year in meta_lags:
                conf = meta_lags[prior_year].get(team_id, ("", ""))[1]

            base_pred = model_b_base_margin(team_id, conf, lag_years, data_lags)
            coach_adj = margin_adjustment_for_change(change)
            adj_pred = base_pred + coach_adj

            r_prior = data_lags[prior_year][team_id]
            r_actual = actual_T[team_id]

            expected_improvement_base = base_pred - r_prior
            actual_improvement = r_actual - r_prior
            surplus_vs_base = actual_improvement - expected_improvement_base

            expected_improvement_adj = adj_pred - r_prior
            surplus_vs_adj = actual_improvement - expected_improvement_adj

            rows_out.append(
                {
                    "carousel_cycle": target,
                    "team_id": team_id,
                    "team_name": change.get("team_name") or meta_T.get(team_id, ("", ""))[0],
                    "conference": conf,
                    "departure_initiator": change.get("departure_initiator") or "",
                    "outgoing_coach": change.get("outgoing_coach") or "",
                    "incoming_coach": change.get("incoming_coach") or "",
                    "prior_season_final_margin": round(r_prior, 4),
                    "prior_season": prior_year,
                    "model_b_predicted_no_coaching": round(base_pred, 4),
                    "coaching_adjustment": round(coach_adj, 4),
                    "model_b_predicted_with_coaching": round(adj_pred, 4),
                    "actual_margin": round(r_actual, 4),
                    "expected_improvement_no_coaching": round(expected_improvement_base, 4),
                    "actual_improvement": round(actual_improvement, 4),
                    "surplus_vs_no_coaching_model": round(surplus_vs_base, 4),
                    "expected_improvement_with_coaching": round(expected_improvement_adj, 4),
                    "surplus_vs_coaching_model": round(surplus_vs_adj, 4),
                    "level_error_no_coaching": round(r_actual - base_pred, 4),
                    "level_error_with_coaching": round(r_actual - adj_pred, 4),
                    "r_2020_lag_source": "espn_fpi" if 2020 in lag_years else "",
                }
            )

    rows_out.sort(key=lambda r: (r["carousel_cycle"], r["team_name"]))
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with out_path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows_out[0].keys()) if rows_out else [])
        if rows_out:
            writer.writeheader()
            writer.writerows(rows_out)
    return rows_out


def summarize(rows: list[dict]) -> None:
    def mean_field(group: list[dict], key: str) -> float:
        return statistics.mean(float(r[key]) for r in group)

    def mae(group: list[dict], key: str) -> float:
        return statistics.mean(abs(float(r[key])) for r in group)

    print(f"Teams with HC change and complete data: {len(rows)}\n")

    for label, key in (
        ("Voluntary (school-initiated)", "voluntary"),
        ("Involuntary (coach-initiated)", "involuntary"),
    ):
        grp = [r for r in rows if r["departure_initiator"] == key]
        if not grp:
            continue
        print(f"=== {label} (n={len(grp)}) ===")
        print(
            f"  Mean actual YoY improvement:        {mean_field(grp, 'actual_improvement'):+.2f}"
        )
        print(
            f"  Mean expected YoY (no coaching):    {mean_field(grp, 'expected_improvement_no_coaching'):+.2f}"
        )
        print(
            f"  Mean surplus vs no-coaching model:  {mean_field(grp, 'surplus_vs_no_coaching_model'):+.2f}"
        )
        print(
            f"  Mean expected YoY (with coaching):  {mean_field(grp, 'expected_improvement_with_coaching'):+.2f}"
        )
        print(
            f"  Mean surplus vs coaching model:     {mean_field(grp, 'surplus_vs_coaching_model'):+.2f}"
        )
        print(
            f"  MAE level (no coaching / with):     {mae(grp, 'level_error_no_coaching'):.2f} / {mae(grp, 'level_error_with_coaching'):.2f}\n"
        )

    all_rows = rows
    print("=== All coaching-change teams ===")
    print(f"  Mean surplus vs no-coaching model:  {mean_field(all_rows, 'surplus_vs_no_coaching_model'):+.2f}")
    print(f"  Mean surplus vs coaching model:     {mean_field(all_rows, 'surplus_vs_coaching_model'):+.2f}")
    print(
        f"  MAE level (no coaching / with):     {mae(all_rows, 'level_error_no_coaching'):.2f} / {mae(all_rows, 'level_error_with_coaching'):.2f}"
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--cycles",
        default="2022,2023,2024,2025,2026",
        help="Comma-separated carousel_cycle seasons",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=REPO_ROOT / "data" / "coaching_change_vs_preseason_model.csv",
    )
    args = parser.parse_args()
    cycles = tuple(int(x.strip()) for x in args.cycles.split(",") if x.strip())
    rows = analyze(cycles, out_path=args.output)
    print(f"Wrote {len(rows)} rows to {args.output}\n")
    vol, inv = reload_coaching_adjustments()
    print(
        f"Updated projection bumps from surplus analysis: "
        f"voluntary={vol:+.4f}, involuntary={inv:+.4f}\n"
    )
    summarize(rows)


if __name__ == "__main__":
    main()