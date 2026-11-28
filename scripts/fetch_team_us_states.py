#!/usr/bin/env python3
"""Write team_us_states.csv from curated FBS campus-state map (+ optional ESPN names)."""

from __future__ import annotations

import argparse
import csv
import json
import sys
import urllib.request
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from cfb_paths import data_root  # noqa: E402
from cfb_rating.fbs_team_us_states import FBS_TEAM_US_STATE  # noqa: E402

ESPN_TEAMS_URL = (
    "https://site.api.espn.com/apis/site/v2/sports/football/college-football/teams"
    "?groups=80&limit=1000"
)


def fetch_team_names() -> dict[str, str]:
    req = urllib.request.Request(ESPN_TEAMS_URL, headers={"User-Agent": "cfb-allen-ratings/1.0"})
    with urllib.request.urlopen(req, timeout=60) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    names: dict[str, str] = {}
    for entry in data["sports"][0]["leagues"][0].get("teams") or []:
        t = entry.get("team") or {}
        tid = str(t.get("id", "")).strip()
        if tid:
            names[tid] = (t.get("displayName") or "").strip()
    return names


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--output",
        type=Path,
        default=None,
        help="Default: CFB_DATA_ROOT/team_us_states.csv",
    )
    args = parser.parse_args()
    out = args.output or (data_root() / "team_us_states.csv")
    names = fetch_team_names()
    rows: list[dict[str, str]] = []
    for tid in sorted(FBS_TEAM_US_STATE.keys(), key=lambda x: int(x)):
        rows.append(
            {
                "team_id": tid,
                "team_name": names.get(tid, ""),
                "state": FBS_TEAM_US_STATE[tid],
            }
        )
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=["team_id", "team_name", "state"])
        writer.writeheader()
        writer.writerows(rows)
    print(f"Wrote {len(rows)} rows -> {out}")


if __name__ == "__main__":
    main()