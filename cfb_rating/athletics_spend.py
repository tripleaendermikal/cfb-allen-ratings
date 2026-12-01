"""Athletic department total expenses (EADA) keyed by ESPN team_id."""

from __future__ import annotations

import csv
import json
import math
from pathlib import Path

from cfb_paths import REPO_ROOT

DEFAULT_EXPENSES_CSV = REPO_ROOT / "data" / "athletics_department_expenses_eada_fy2025.csv"


def load_athletics_expenses_usd(path: Path | None = None) -> dict[str, int]:
    """Return team_id → total athletics expenses (USD) for the bundled FY snapshot."""
    p = path or DEFAULT_EXPENSES_CSV
    if not p.is_file():
        return {}
    out: dict[str, int] = {}
    with p.open(newline="", encoding="utf-8") as handle:
        for row in csv.DictReader(handle):
            tid = (row.get("team_id") or "").strip()
            raw = row.get("expenses_usd")
            if not tid or not raw:
                continue
            out[tid] = int(raw)
    return out


def log_expense_feature(expenses_usd: int | float, *, center: float | None = None) -> float:
    """Log10 millions, optionally centered on the bundled snapshot mean."""
    raw = math.log10(max(float(expenses_usd), 1.0) / 1_000_000.0)
    if center is None:
        return raw
    return raw - center


def expense_metadata() -> dict[str, object]:
    if not DEFAULT_EXPENSES_CSV.is_file():
        return {}
    with DEFAULT_EXPENSES_CSV.open(newline="", encoding="utf-8") as handle:
        row = next(csv.DictReader(handle), None)
    if not row:
        return {}
    return {
        "fiscal_year_label": row.get("fiscal_year_label"),
        "source": row.get("source"),
        "csv": str(DEFAULT_EXPENSES_CSV.relative_to(REPO_ROOT)),
    }