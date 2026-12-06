#!/usr/bin/env python3
"""Assign Playoff (week 15) and Bowls (week 16) on the in-season games CSV."""

from __future__ import annotations

import argparse
import csv
import sys
from pathlib import Path

from cfb_in_season_postseason_weeks import apply_in_season_postseason_weeks
from cfb_paths import data_root

DEFAULT_GAMES = data_root() / "cfb_2026_fbs_games_with_fpi.csv"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("games_csv", nargs="?", type=Path, default=DEFAULT_GAMES)
    parser.add_argument("-o", "--output", type=Path, default=None)
    parser.add_argument("--season-year", type=int, default=2026)
    args = parser.parse_args()

    if not args.games_csv.is_file():
        print(f"Input not found: {args.games_csv}", file=sys.stderr)
        return 1

    with args.games_csv.open(newline="", encoding="utf-8-sig") as f:
        reader = csv.DictReader(f)
        fieldnames = list(reader.fieldnames or [])
        rows = list(reader)

    playoff_week, bowls_week, updated = apply_in_season_postseason_weeks(
        rows, season_year=args.season_year
    )
    out_path = args.output or args.games_csv
    with out_path.open("w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)

    print(
        f"Postseason weeks: Playoff={playoff_week}, Bowls={bowls_week}; "
        f"updated {updated} row(s) -> {out_path}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())