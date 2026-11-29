"""Coaching-change bumps for forward preseason projections (Model B surplus)."""

from __future__ import annotations

import csv
import json
import statistics
from datetime import datetime, timezone
from pathlib import Path

from cfb_paths import REPO_ROOT

DEFAULT_COACHING_JSON = REPO_ROOT / "data" / "coaching_changes.json"
SURPLUS_ANALYSIS_CSV = REPO_ROOT / "data" / "coaching_change_vs_preseason_model.csv"
SURPLUS_CONSTANTS_JSON = REPO_ROOT / "data" / "coaching_surplus_constants.json"

# Fallback if analysis CSV is missing (carousel 2022–2026, 2020 ESPN FPI lag)
_FALLBACK_VOLUNTARY = 0.80
_FALLBACK_INVOLUNTARY = -3.36


def _mean_surplus_by_initiator(rows: list[dict]) -> dict[str, float]:
    out: dict[str, list[float]] = {"voluntary": [], "involuntary": []}
    for row in rows:
        ini = (row.get("departure_initiator") or "").strip()
        if ini not in out:
            continue
        try:
            out[ini].append(float(row["surplus_vs_no_coaching_model"]))
        except (KeyError, TypeError, ValueError):
            continue
    return {
        ini: round(statistics.mean(vals), 4) if vals else 0.0 for ini, vals in out.items()
    }


def refresh_surplus_constants(
    *,
    csv_path: Path | None = None,
    json_path: Path | None = None,
) -> dict[str, object]:
    """Recompute mean surplus vs no-coaching Model B; persist for projections."""
    csv_in = csv_path or SURPLUS_ANALYSIS_CSV
    json_out = json_path or SURPLUS_CONSTANTS_JSON
    if not csv_in.is_file():
        payload = {
            "voluntary_surplus": _FALLBACK_VOLUNTARY,
            "involuntary_surplus": _FALLBACK_INVOLUNTARY,
            "source": "fallback",
            "updated_at": datetime.now(timezone.utc).isoformat(),
        }
        json_out.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
        return payload

    with csv_in.open(newline="", encoding="utf-8") as handle:
        rows = list(csv.DictReader(handle))
    means = _mean_surplus_by_initiator(rows)
    payload: dict[str, object] = {
        "metric": "mean_surplus_vs_no_coaching_model",
        "description": (
            "Added to Model B level prediction when carousel_cycle matches target season "
            "(empirical YoY beat/miss vs lag-only forecast)."
        ),
        "voluntary_surplus": means.get("voluntary", _FALLBACK_VOLUNTARY),
        "involuntary_surplus": means.get("involuntary", _FALLBACK_INVOLUNTARY),
        "sample_size": {
            "voluntary": sum(1 for r in rows if r.get("departure_initiator") == "voluntary"),
            "involuntary": sum(1 for r in rows if r.get("departure_initiator") == "involuntary"),
        },
        "source_csv": str(csv_in.relative_to(REPO_ROOT)),
        "updated_at": datetime.now(timezone.utc).isoformat(),
    }
    json_out.parent.mkdir(parents=True, exist_ok=True)
    json_out.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    return payload


def load_surplus_constants() -> tuple[float, float]:
    if SURPLUS_CONSTANTS_JSON.is_file():
        data = json.loads(SURPLUS_CONSTANTS_JSON.read_text(encoding="utf-8"))
        return (
            float(data.get("voluntary_surplus", _FALLBACK_VOLUNTARY)),
            float(data.get("involuntary_surplus", _FALLBACK_INVOLUNTARY)),
        )
    if SURPLUS_ANALYSIS_CSV.is_file():
        refresh_surplus_constants()
        return load_surplus_constants()
    return _FALLBACK_VOLUNTARY, _FALLBACK_INVOLUNTARY


COACHING_ADJ_VOLUNTARY, COACHING_ADJ_INVOLUNTARY = load_surplus_constants()


def reload_coaching_adjustments() -> tuple[float, float]:
    """Refresh module-level constants from disk (after regenerating analysis CSV)."""
    global COACHING_ADJ_VOLUNTARY, COACHING_ADJ_INVOLUNTARY
    refresh_surplus_constants()
    COACHING_ADJ_VOLUNTARY, COACHING_ADJ_INVOLUNTARY = load_surplus_constants()
    return COACHING_ADJ_VOLUNTARY, COACHING_ADJ_INVOLUNTARY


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