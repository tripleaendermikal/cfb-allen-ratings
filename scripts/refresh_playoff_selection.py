#!/usr/bin/env python3
"""Recompute playoff eligibility (sims 1–2000), title odds, and viewer JSON."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT))

from cfb_paths import data_root  # noqa: E402
from cfb_in_season_sim import IN_SEASON_PREFIX  # noqa: E402
PYTHON = sys.executable
DATA = data_root()
CONF = DATA / "espn_cfb_teams_conferences.csv"

STEPS = [
    (
        "Playoff eligibility (traditional sims)",
        [PYTHON, str(REPO_ROOT / "cfb_2026_FBS_playoff_elig_v2.py"), "--in-season"],
    ),
    (
        "Resume playoff eligibility (sims 1001–2000)",
        [
            PYTHON,
            str(REPO_ROOT / "append_resume_playoff_eligibility.py"),
            "--elig",
            str(DATA / f"{IN_SEASON_PREFIX}_FBS_playoff_elig_v2.csv"),
            "--records",
            str(DATA / f"{IN_SEASON_PREFIX}_fbs_team_sim_records_v2.csv"),
            "--games-sim",
            str(DATA / f"{IN_SEASON_PREFIX}_fbs_games_with_fpi_simulated.csv"),
            "--games-fpi",
            str(DATA / f"{IN_SEASON_PREFIX}_fbs_games_with_fpi.csv"),
            "--conferences",
            str(CONF),
        ],
    ),
    (
        "National title odds",
        [
            PYTHON,
            str(REPO_ROOT / "cfb_playoff_odds_calc.py"),
            "--from-data",
            "--elig",
            str(DATA / f"{IN_SEASON_PREFIX}_FBS_playoff_elig_v2.csv"),
            "--games-fpi",
            str(DATA / f"{IN_SEASON_PREFIX}_fbs_games_with_fpi.csv"),
            "--output",
            str(DATA / f"{IN_SEASON_PREFIX}_FBS_playoff_champ_odds_fpi_seed.csv"),
        ],
    ),
    (
        "Export viewer JSON",
        [PYTHON, str(REPO_ROOT / "export_in_season_data.py")],
    ),
]


def main() -> int:
    for label, cmd in STEPS:
        print(f"\n==> {label}", flush=True)
        subprocess.run(cmd, cwd=REPO_ROOT, check=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())