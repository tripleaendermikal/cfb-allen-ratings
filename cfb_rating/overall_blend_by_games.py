"""Overall margin blend weights by FBS games played (end-of-season fit)."""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path

from cfb_paths import REPO_ROOT

DEFAULT_JSON = REPO_ROOT / "data" / "overall_blend_by_fbs_games.json"
DEFAULT_FULL_ALGO_AT_GAMES = 10


@lru_cache(maxsize=1)
def _payload() -> dict:
    if DEFAULT_JSON.is_file():
        return json.loads(DEFAULT_JSON.read_text(encoding="utf-8"))
    return {}


def full_algorithm_at_fbs_games() -> int:
    p = _payload()
    return int(p.get("full_algorithm_at_games") or DEFAULT_FULL_ALGO_AT_GAMES)


@lru_cache(maxsize=1)
def _table() -> dict[int, tuple[float, float, float]]:
    p = _payload()
    raw = p.get("by_fbs_games") or {}
    out: dict[int, tuple[float, float, float]] = {}
    for key, triple in raw.items():
        g = int(key)
        w_pre, w_some, w_algo = (float(triple[0]), float(triple[1]), float(triple[2]))
        out[g] = (w_pre, w_some, w_algo)
    return out


def overall_blend_weights_from_fit(games_played: int) -> tuple[float, float, float]:
    """Weights for Overall: preseason / some preseason / no preseason by FBS games."""
    g = max(int(games_played), 0)
    if g == 0:
        return (1.0, 0.0, 0.0)
    if g >= full_algorithm_at_fbs_games():
        return (0.0, 0.0, 1.0)
    row = _table().get(g)
    if row is None:
        # Fallback: nearest lower games bucket or pure algorithm.
        keys = sorted(k for k in _table() if k <= g)
        if keys:
            return _table()[keys[-1]]
        return (0.0, 0.0, 1.0)
    return row