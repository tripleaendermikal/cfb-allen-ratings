#!/usr/bin/env python3
"""Bootstrap (if needed) and export prior seasons into data/previous_years.json."""

from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path

from cfb_paths import REPO_ROOT

PYTHON = sys.executable
DEFAULT_SEASONS = [
    2007,
    2008,
    2009,
    2010,
    2011,
    2012,
    2013,
    2014,
    2015,
    2016,
    2017,
    2018,
    2019,
    2021,
    2022,
    2023,
    2024,
    2025,
]


def season_inputs_ready(season: int, data_root: Path, *, model_preseason: bool) -> bool:
    games = data_root / f"cfb_{season}_espn_games.csv"
    if model_preseason:
        from export_previous_years import default_paths_for_season

        pre = default_paths_for_season(season)["preseason"]
    else:
        pre = data_root / f"Preseason_{season}_blended.csv"
    return games.is_file() and pre.is_file()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--seasons",
        type=int,
        nargs="+",
        default=DEFAULT_SEASONS,
        help="Years to export (default: 2007-2019, 2021-2025)",
    )
    parser.add_argument("--skip-bootstrap", action="store_true")
    parser.add_argument(
        "--model-preseason",
        action="store_true",
        help="Use Model B preseason CSV (2020 ESPN FPI lag) instead of bootstrap ESPN FPI",
    )
    parser.add_argument(
        "--refetch-games",
        action="store_true",
        help="Re-download ESPN games (and yards) even when game CSVs already exist",
    )
    parser.add_argument(
        "--skip-yards",
        action="store_true",
        help="Passed to bootstrap (faster but weaker algorithm inputs)",
    )
    parser.add_argument(
        "--data-root",
        type=Path,
        default=None,
        help="CFB_DATA_ROOT override",
    )
    args = parser.parse_args()

    import os

    from cfb_paths import data_root

    root = args.data_root or data_root()
    run_env = {**os.environ, "CFB_DATA_ROOT": str(root)}

    for season in args.seasons:
        ready = season_inputs_ready(season, root, model_preseason=args.model_preseason)
        need_bootstrap = not ready or args.refetch_games
        if not args.skip_bootstrap and need_bootstrap:
            cmd = [PYTHON, str(REPO_ROOT / "bootstrap_prior_season_data.py"), "--season", str(season)]
            if args.skip_yards:
                cmd.append("--skip-yards")
            if args.model_preseason:
                cmd.append("--skip-preseason")
            print(f"\n=== Bootstrap {season} ===")
            rc = subprocess.call(cmd, env=run_env)
            if rc != 0:
                print(f"Bootstrap failed for {season}")
                return rc

        if args.model_preseason:
            print(f"\n=== Model B preseason {season} ===")
            cmd = [
                PYTHON,
                str(REPO_ROOT / "scripts" / "write_preseason_model_blended.py"),
                "--seasons",
                str(season),
                "--data-root",
                str(root),
            ]
            rc = subprocess.call(cmd, env=run_env)
            if rc != 0:
                print(f"Model preseason write failed for {season}")
                return rc

        if not season_inputs_ready(season, root, model_preseason=args.model_preseason):
            print(f"Missing inputs for {season} after bootstrap")
            return 1

        print(f"\n=== Export {season} ===")
        rc = subprocess.call(
            [
                PYTHON,
                str(REPO_ROOT / "export_previous_years.py"),
                "--season",
                str(season),
            ],
            env=run_env,
        )
        if rc != 0:
            print(f"Export failed for {season}")
            return rc

    print(f"\nUpdated {REPO_ROOT / 'data' / 'previous_years.json'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())