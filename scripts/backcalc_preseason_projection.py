#!/usr/bin/env python3
"""Compare preseason Model B projections with vs without coaching adjustment."""

from __future__ import annotations

import argparse
import csv
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))

from cfb_paths import REPO_ROOT
from scripts.preseason_regression import PREVIOUS_YEARS, predict_season_rankings


def backcalc_comparison(target_season: int, *, out_path: Path) -> list[dict]:
    if not PREVIOUS_YEARS.is_file():
        raise SystemExit(f"Missing {PREVIOUS_YEARS} (fetch from main)")

    without = {
        row["team_id"]: row
        for row in predict_season_rankings(
            target_season,
            apply_coaching=False,
            lag_margin_source="final",
        )
    }
    with_adj = {
        row["team_id"]: row
        for row in predict_season_rankings(
            target_season,
            apply_coaching=True,
            lag_margin_source="final",
        )
    }
    margin_key = f"predicted_overall_margin_{target_season}"

    rows: list[dict] = []
    for team_id, base_row in without.items():
        adj_row = with_adj[team_id]
        rows.append(
            {
                "team_id": team_id,
                "team_name": base_row["team_name"],
                "conference": base_row["conference"],
                "r_2022": base_row.get("r_2022", ""),
                "r_2023": base_row.get("r_2023", ""),
                "r_2024": base_row.get("r_2024", ""),
                f"r_{target_season - 1}": base_row.get(f"r_{target_season - 1}", ""),
                "projected_margin_no_coaching": base_row["base_predicted_margin"],
                "rank_no_coaching": base_row["rank"],
                "coaching_adjustment": adj_row["coaching_adjustment"],
                "coaching_departure_initiator": adj_row["coaching_departure_initiator"],
                "coaching_outgoing": adj_row["coaching_outgoing"],
                "coaching_incoming": adj_row["coaching_incoming"],
                "projected_margin_with_coaching": adj_row[margin_key],
                "rank_with_coaching": adj_row["rank"],
                "rank_change": adj_row["rank"] - base_row["rank"],
                "margin_change": round(
                    adj_row[margin_key] - base_row["base_predicted_margin"], 4
                ),
            }
        )

    rows.sort(key=lambda r: r["rank_no_coaching"])
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with out_path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0].keys()))
        writer.writeheader()
        writer.writerows(rows)

    changed = [r for r in rows if r["coaching_adjustment"]]
    print(
        f"{target_season} backcalc: {len(rows)} teams, "
        f"{len(changed)} with coaching adjustment → {out_path}"
    )
    for r in sorted(changed, key=lambda x: -abs(x["margin_change"]))[:15]:
        print(
            f"  {r['team_name'][:28]:28s}  "
            f"no-coach {r['projected_margin_no_coaching']:6.2f} (#{r['rank_no_coaching']:3d}) → "
            f"adj {r['projected_margin_with_coaching']:6.2f} (#{r['rank_with_coaching']:3d})  "
            f"{r['coaching_departure_initiator'] or '—'}"
        )
    return rows


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--season", type=int, default=2026)
    parser.add_argument(
        "--output",
        type=Path,
        default=None,
        help="CSV path (default: data/preseason_<season>_backcalc_with_without_coaching.csv)",
    )
    args = parser.parse_args()
    out = args.output or (
        REPO_ROOT / "data" / f"preseason_{args.season}_backcalc_with_without_coaching.csv"
    )
    backcalc_comparison(args.season, out_path=out)


if __name__ == "__main__":
    main()