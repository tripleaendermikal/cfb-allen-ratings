#!/usr/bin/env python3
"""Refresh data/espn_fpi_2020_by_team_id.json from ESPN FPI API."""

from __future__ import annotations

import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))

from cfb_rating.espn_fpi_proxy import write_fpi_2020_proxy


def main() -> None:
    path = write_fpi_2020_proxy(refresh=True)
    print(f"Wrote {path}")


if __name__ == "__main__":
    main()