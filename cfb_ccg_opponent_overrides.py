"""Override week-14 CCG opponents when ESPN resolves TBD placeholders."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Mapping

from cfb_paths import REPO_ROOT

DEFAULT_OVERRIDES_PATH = REPO_ROOT / "cfb_ccg_opponent_overrides.json"


def load_ccg_opponent_overrides(path: Path | None = None) -> dict[str, dict[str, Any]]:
    path = path or DEFAULT_OVERRIDES_PATH
    if not path.is_file():
        return {}
    with path.open(encoding="utf-8") as handle:
        data = json.load(handle)
    if not isinstance(data, dict):
        raise ValueError(f"CCG overrides must be a JSON object: {path}")
    return {str(gid): spec for gid, spec in data.items() if isinstance(spec, dict)}


def apply_ccg_opponent_overrides(
    rows: list[dict[str, str]],
    *,
    conf_by_id: Mapping[str, str] | None = None,
) -> list[str]:
    """Apply opponent_id/name overrides to schedule CSV rows (home rows). Returns game_ids."""
    overrides = load_ccg_opponent_overrides()
    if not overrides:
        return []

    conf_by_id = conf_by_id or {}
    applied: list[str] = []
    for row in rows:
        if (row.get("home_away") or "").strip() != "home":
            continue
        gid = (row.get("game_id") or "").strip()
        spec = overrides.get(gid)
        if not spec:
            continue
        opp_id = str(spec.get("opponent_id") or "").strip()
        opp_name = str(spec.get("opponent_name") or "").strip()
        if not opp_id or not opp_name:
            continue
        row["opponent_id"] = opp_id
        row["opponent_name"] = opp_name
        if "opponent_fpi" in row and spec.get("opponent_fpi") is not None:
            row["opponent_fpi"] = str(spec["opponent_fpi"])
        if conf_by_id.get(opp_id):
            pass
        applied.append(gid)
    return applied