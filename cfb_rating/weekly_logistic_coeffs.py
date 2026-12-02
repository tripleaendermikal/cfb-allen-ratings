"""Load fitted weekly logistic coefficients for in-season win probability."""

from __future__ import annotations

import json
import math
from functools import lru_cache
from pathlib import Path
from typing import Sequence

from cfb_paths import REPO_ROOT

MODEL_JSON = REPO_ROOT / "data" / "weekly_logistic_win_model.json"
DEFAULT_MAX_WEEK = 14
DEFAULT_SMOOTH_SIGMA = 1.25

# Legacy fallbacks if JSON is missing (pre-calibration production).
LEGACY_BETA_MARGIN = 0.175
LEGACY_BETA_HFA_DIFF = 0.475
LEGACY_BETA_HFA_SAME = LEGACY_BETA_HFA_DIFF  # approximate; same-state used margin bump


def smooth_beta_margin_weekly(
    weeks: Sequence[int],
    betas: Sequence[float],
    ses: Sequence[float],
    *,
    sigma: float = DEFAULT_SMOOTH_SIGMA,
) -> list[float]:
    """Gaussian kernel smooth of β_margin; kernel weights scaled by 1/SE²."""
    if not weeks:
        return []
    out: list[float] = []
    for w in weeks:
        num = 0.0
        den = 0.0
        for wj, bj, se in zip(weeks, betas, ses, strict=True):
            k = math.exp(-0.5 * ((float(w) - float(wj)) / sigma) ** 2)
            var = max(float(se) ** 2, 1e-10)
            wt = k / var
            num += wt * float(bj)
            den += wt
        out.append(num / den if den > 0 else float(bj))
    return out


def attach_smoothed_margin(
    by_week: list[dict],
    *,
    sigma: float = DEFAULT_SMOOTH_SIGMA,
) -> list[float]:
    """Add ``beta_margin_smoothed`` to each row; return smoothed series in week order."""
    weeks = [int(r["week"]) for r in by_week]
    betas = [float(r["beta_margin"]) for r in by_week]
    ses = [float(r.get("se_beta_margin") or 0.05) for r in by_week]
    smoothed = smooth_beta_margin_weekly(weeks, betas, ses, sigma=sigma)
    for row, val in zip(by_week, smoothed, strict=True):
        row["beta_margin_smoothed"] = round(val, 6)
    return smoothed


def _clamp_week(week: int | None, max_week: int) -> int | None:
    if week is None:
        return None
    w = int(week)
    if w < 1:
        return 1
    return min(w, max_week)


@lru_cache(maxsize=1)
def _load_payload() -> dict | None:
    if not MODEL_JSON.is_file():
        return None
    return json.loads(MODEL_JSON.read_text(encoding="utf-8"))


def model_max_week() -> int:
    payload = _load_payload()
    if not payload:
        return DEFAULT_MAX_WEEK
    return int(payload.get("max_week") or DEFAULT_MAX_WEEK)


def global_hfa_log_odds() -> tuple[float, float]:
    """(β_hfa_diff, β_hfa_same) in log-odds."""
    payload = _load_payload()
    if not payload:
        return LEGACY_BETA_HFA_DIFF, LEGACY_BETA_HFA_SAME
    g = payload.get("global_hfa") or {}
    return (
        float(g.get("beta_hfa_diff", LEGACY_BETA_HFA_DIFF)),
        float(g.get("beta_hfa_same", LEGACY_BETA_HFA_SAME)),
    )


def beta_margin_for_week(game_week: int | None) -> float:
    """Smoothed β_margin used in sims; week None → season-average of smoothed values."""
    payload = _load_payload()
    if not payload:
        return LEGACY_BETA_MARGIN
    by_week = payload.get("by_week") or []
    if not by_week:
        return LEGACY_BETA_MARGIN
    max_w = model_max_week()
    smoothed_by_week = {
        int(r["week"]): float(
            r.get("beta_margin_smoothed", r.get("beta_margin", LEGACY_BETA_MARGIN))
        )
        for r in by_week
    }
    if game_week is None:
        vals = list(smoothed_by_week.values())
        return sum(vals) / len(vals) if vals else LEGACY_BETA_MARGIN
    w = _clamp_week(game_week, max_w)
    assert w is not None
    return smoothed_by_week.get(w, smoothed_by_week.get(max_w, LEGACY_BETA_MARGIN))


def production_beta_table() -> dict[int, float]:
    """Week → smoothed β_margin for sim lookup."""
    payload = _load_payload()
    if not payload:
        return {w: LEGACY_BETA_MARGIN for w in range(1, DEFAULT_MAX_WEEK + 1)}
    out: dict[int, float] = {}
    for row in payload.get("by_week") or []:
        week = int(row["week"])
        out[week] = float(
            row.get("beta_margin_smoothed", row.get("beta_margin", LEGACY_BETA_MARGIN))
        )
    return out