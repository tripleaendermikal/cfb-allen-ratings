"""ESPN FPI as a preseason lag proxy when a season has no archived overall_margin."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

from cfb_paths import REPO_ROOT

FPI_2020_JSON = REPO_ROOT / "data" / "espn_fpi_2020_by_team_id.json"

POWER_INDEX_URL = (
    "https://site.web.api.espn.com/apis/fitt/v3/sports/football/college-football/"
    "powerindex?region=us&lang=en&season={year}&sort=fpi.fpi%3Adesc&limit=500"
)

TEAMS_JSON = REPO_ROOT / "data" / "teams.json"


def fetch_espn_fpi_map(season_year: int) -> dict[str, tuple[str, float]]:
    import urllib.request

    req = urllib.request.Request(
        POWER_INDEX_URL.format(year=season_year),
        headers={"User-Agent": "cfb-allen-ratings/1.0", "Accept": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=60) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    out: dict[str, tuple[str, float]] = {}
    for entry in data.get("teams") or []:
        tid = str(entry.get("team", {}).get("id", "")).strip()
        name = (entry.get("team", {}).get("displayName") or "").strip()
        fpi = None
        for cat in entry.get("categories") or []:
            if cat.get("name") == "fpi" and cat.get("values"):
                try:
                    fpi = float(cat["values"][0])
                except (TypeError, ValueError):
                    pass
                break
        if tid and fpi is not None and name:
            out[tid] = (name, fpi)
    return out


def team_conference_lookup() -> dict[str, tuple[str, str]]:
    if not TEAMS_JSON.is_file():
        return {}
    teams = json.loads(TEAMS_JSON.read_text(encoding="utf-8"))
    return {
        str(t["team_id"]): (t.get("team_name") or "", t.get("conference") or "")
        for t in teams
    }


def write_fpi_2020_proxy(path: Path | None = None, *, refresh: bool = False) -> Path:
    """Persist ESPN 2020 FPI keyed by team_id for Model B lag slot."""
    out = path or FPI_2020_JSON
    if out.is_file() and not refresh:
        return out
    fpi_map = fetch_espn_fpi_map(2020)
    conf_lookup = team_conference_lookup()
    by_team_id: dict[str, float] = {}
    meta: dict[str, dict] = {}
    for tid, (name, fpi) in fpi_map.items():
        by_team_id[tid] = round(fpi, 4)
        cname, conf = conf_lookup.get(tid, (name, ""))
        meta[tid] = {"team_name": cname or name, "conference": conf}
    payload = {
        "season_year": 2020,
        "metric": "espn_fpi",
        "label": "ESPN FPI (pre-season proxy for 2020 overall_margin lag)",
        "fetched_at": datetime.now(timezone.utc).isoformat(),
        "team_count": len(by_team_id),
        "by_team_id": by_team_id,
        "meta_by_team_id": meta,
    }
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    return out


def load_fpi_2020_tables() -> tuple[dict[str, float], dict[str, tuple[str, str]]]:
    """Return (margins, meta) for 2020 using committed ESPN FPI proxy."""
    if not FPI_2020_JSON.is_file():
        write_fpi_2020_proxy()
    payload = json.loads(FPI_2020_JSON.read_text(encoding="utf-8"))
    margins = {str(k): float(v) for k, v in payload["by_team_id"].items()}
    meta_raw = payload.get("meta_by_team_id") or {}
    meta: dict[str, tuple[str, str]] = {}
    for tid, row in meta_raw.items():
        if isinstance(row, dict):
            meta[str(tid)] = (row.get("team_name") or "", row.get("conference") or "")
    conf_lookup = team_conference_lookup()
    for tid in margins:
        if tid not in meta:
            meta[tid] = conf_lookup.get(tid, ("", ""))
    return margins, meta

