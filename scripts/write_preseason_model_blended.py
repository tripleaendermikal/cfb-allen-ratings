#!/usr/bin/env python3
"""Write Preseason_YYYY_blended.csv from Model B (coaching bumps, 2020 ESPN FPI lag)."""

from __future__ import annotations

import argparse
import csv
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from cfb_paths import REPO_ROOT as CFB_REPO, data_root
from scripts.preseason_regression import predict_season_rankings

DEFAULT_SEASONS = (2021, 2022, 2023, 2024, 2025)
COMMITTED_DIR = CFB_REPO / "data" / "preseason_blended"


def write_blended_csv(rows: list[dict], path: Path, *, margin_key: str) -> int:
    """Emit ESPN-style blended preseason file (combined_FPI column holds margin)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    sorted_rows = sorted(rows, key=lambda r: -float(r[margin_key]))
    with path.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(
            handle, fieldnames=["Team Proper Name", "Team", "combined_FPI"]
        )
        writer.writeheader()
        for row in sorted_rows:
            name = row["team_name"]
            margin = float(row[margin_key])
            writer.writerow(
                {
                    "Team Proper Name": name,
                    "Team": name,
                    "combined_FPI": f"{margin:.10f}",
                }
            )
    return len(sorted_rows)


def write_season(
    season: int,
    *,
    root: Path,
    mirror_committed: bool,
    apply_coaching: bool,
) -> Path:
    margin_key = f"predicted_overall_margin_{season}"
    rows = predict_season_rankings(
        season,
        lag_margin_source="final",
        apply_coaching=apply_coaching,
    )
    if not rows:
        raise SystemExit(f"No Model B rows for {season}")
    out = root / f"Preseason_{season}_blended.csv"
    n = write_blended_csv(rows, out, margin_key=margin_key)
    print(f"Wrote {n} teams to {out} (Model B, lag final weeks + 2020 ESPN FPI)")
    if mirror_committed:
        committed = COMMITTED_DIR / f"Preseason_{season}_blended.csv"
        write_blended_csv(rows, committed, margin_key=margin_key)
        print(f"  mirrored to {committed}")
    return out


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--seasons",
        type=int,
        nargs="+",
        default=list(DEFAULT_SEASONS),
        metavar="YEAR",
    )
    parser.add_argument(
        "--data-root",
        type=Path,
        default=None,
        help="CFB_DATA_ROOT (default: cfb_paths.data_root())",
    )
    parser.add_argument(
        "--no-coaching-adjustment",
        action="store_true",
        help="Omit coaching-change margin bumps",
    )
    parser.add_argument(
        "--no-mirror",
        action="store_true",
        help="Do not copy CSVs into data/preseason_blended/",
    )
    args = parser.parse_args()
    root = args.data_root or data_root()
    apply_coaching = not args.no_coaching_adjustment
    for season in args.seasons:
        write_season(
            season,
            root=root,
            mirror_committed=not args.no_mirror,
            apply_coaching=apply_coaching,
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())