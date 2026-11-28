"""Empirical coaching-change adjustments for forward preseason projections."""

from __future__ import annotations

import json
from pathlib import Path

from cfb_paths import REPO_ROOT

# Mean Δ(Y1 overall_margin − Y0) by outgoing-coach departure_initiator
# (FBS changes carousel 2022–2025 vs previous_years.json finals; see preseason_regression.md)
COACHING_ADJ_VOLUNTARY = 4.17
COACHING_ADJ_INVOLUNTARY = -5.91

DEFAULT_COACHING_JSON = REPO_ROOT / "data" / "coaching_changes.json"


def load_coaching_changes(path: Path | None = None) -> list[dict]:
    p = path or DEFAULT_COACHING_JSON
    if not p.is_file():
        return []
    payload = json.loads(p.read_text(encoding="utf-8"))
    return list(payload.get("changes") or [])


def coaching_change_for_season(
    team_id: str,
    target_season: int,
    changes: list[dict],
) -> dict | None:
    """Return the coaching-change row if this team gets a new HC in ``target_season``."""
    for row in changes:
        if row.get("team_id") == str(team_id) and int(row.get("carousel_cycle")) == target_season:
            return row
    return None


def margin_adjustment_for_change(change: dict | None) -> float:
    if not change:
        return 0.0
    initiator = change.get("departure_initiator")
    if initiator == "voluntary":
        return COACHING_ADJ_VOLUNTARY
    if initiator == "involuntary":
        return COACHING_ADJ_INVOLUNTARY
    return 0.0


def margin_adjustment(team_id: str, target_season: int, changes: list[dict] | None = None) -> float:
    ch = coaching_change_for_season(team_id, target_season, changes or load_coaching_changes())
    return margin_adjustment_for_change(ch)