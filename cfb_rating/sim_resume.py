"""End-of-season resume margins for a single Monte Carlo sim column."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Mapping, Sequence

from cfb_rating.pipeline_cache import file_stamp, load_pickle, save_pickle
from cfb_rating.rating_algorithm import GameRecord
from cfb_rating.resume import compute_resume_margins

DEFAULT_YARDS = 400.0


@dataclass
class SimSeasonIndex:
    """Home FBS games with per-sim outcomes aligned to ``sim_cols``."""

    metas: list[tuple[str, str, int | None, bool]]
    sim_cols: list[str]
    col_index: dict[str, int]
    outcomes: list[list[str]]

    def records_for(self, sim_col: str) -> list[GameRecord]:
        j = self.col_index[sim_col]
        games: list[GameRecord] = []
        for i, (home_id, away_id, week, neutral) in enumerate(self.metas):
            result = self.outcomes[i][j]
            if result not in ("0", "1"):
                continue
            home_win = result == "1"
            games.append(
                GameRecord(
                    home_team_id=home_id,
                    away_team_id=away_id,
                    home_score=35.0 if home_win else 14.0,
                    away_score=14.0 if home_win else 35.0,
                    home_yards=DEFAULT_YARDS,
                    away_yards=DEFAULT_YARDS,
                    week=week,
                    neutral_site=neutral,
                )
            )
        return games


def build_sim_season_index(
    game_rows: Sequence[Mapping[str, str]],
    sim_cols: Sequence[str],
    fbs_team_ids: frozenset[str] | None = None,
) -> SimSeasonIndex:
    seen: set[str] = set()
    metas: list[tuple[str, str, int | None, bool]] = []
    outcomes: list[list[str]] = []
    cols = list(sim_cols)
    for row in game_rows:
        if (row.get("home_away") or "").strip() != "home":
            continue
        game_id = (row.get("game_id") or "").strip()
        if not game_id or game_id in seen:
            continue
        home_id = (row.get("team_id") or "").strip()
        away_id = (row.get("opponent_id") or "").strip()
        if not home_id or not away_id:
            continue
        if fbs_team_ids is not None and (
            home_id not in fbs_team_ids or away_id not in fbs_team_ids
        ):
            continue
        week_raw = (row.get("week") or "").strip()
        week = int(week_raw) if week_raw.isdigit() else None
        neutral_raw = (row.get("neutral_site") or "").strip().lower()
        metas.append(
            (
                home_id,
                away_id,
                week,
                neutral_raw in ("true", "1", "yes"),
            )
        )
        outcomes.append([(row.get(col) or "").strip() for col in cols])
        seen.add(game_id)
    return SimSeasonIndex(
        metas=metas,
        sim_cols=cols,
        col_index={col: i for i, col in enumerate(cols)},
        outcomes=outcomes,
    )


def build_sim_season_games(
    game_rows: Sequence[Mapping[str, str]],
    sim_col: str,
    fbs_team_ids: frozenset[str] | None = None,
) -> list[GameRecord]:
    """FBS-vs-FBS games with outcomes from one sim column (home rows only)."""
    index = build_sim_season_index(game_rows, [sim_col], fbs_team_ids=fbs_team_ids)
    return index.records_for(sim_col)


def overall_margins_for_sim_col(
    sim_fpi_by_team_id: Mapping[str, Mapping[str, float]],
    sim_col: str,
    team_ids: Sequence[str],
) -> dict[str, float]:
    out: dict[str, float] = {}
    for team_id in team_ids:
        per_sim = sim_fpi_by_team_id.get(team_id) or {}
        value = per_sim.get(sim_col)
        if value is not None:
            out[team_id] = float(value)
    return out


def compute_sim_resume_margins(
    game_rows: Sequence[Mapping[str, str]],
    sim_col: str,
    team_ids: Sequence[str],
    overall_by_team: Mapping[str, float],
    *,
    fbs_team_ids: frozenset[str] | None = None,
    season_index: SimSeasonIndex | None = None,
) -> dict[str, float]:
    if season_index is not None and sim_col in season_index.col_index:
        season_games = season_index.records_for(sim_col)
    else:
        season_games = build_sim_season_games(
            game_rows, sim_col, fbs_team_ids=fbs_team_ids
        )
    ids = [tid for tid in team_ids if tid in overall_by_team]
    return compute_resume_margins(ids, season_games, overall_by_team)


def compute_resume_margins_by_sim_col(
    game_rows: Sequence[Mapping[str, str]],
    sim_cols: Sequence[str],
    sim_fpi_by_team_id: Mapping[str, Mapping[str, float]],
    team_ids: Sequence[str],
    *,
    fbs_team_ids: frozenset[str] | None = None,
) -> dict[str, dict[str, float]]:
    index = build_sim_season_index(game_rows, sim_cols, fbs_team_ids=fbs_team_ids)
    out: dict[str, dict[str, float]] = {}
    for col in sim_cols:
        overall = overall_margins_for_sim_col(sim_fpi_by_team_id, col, team_ids)
        out[col] = compute_sim_resume_margins(
            game_rows,
            col,
            team_ids,
            overall,
            fbs_team_ids=fbs_team_ids,
            season_index=index,
        )
    return out


def resume_cache_path(games_sim_path: Path) -> Path:
    return games_sim_path.with_name(games_sim_path.name + ".resume_margins.pickle")


def load_or_compute_resume_margins_by_sim_col(
    games_sim_path: Path,
    games_fpi_path: Path,
    game_rows: Sequence[Mapping[str, str]],
    sim_cols: Sequence[str],
    sim_fpi_by_team_id: Mapping[str, Mapping[str, float]],
    team_ids: Sequence[str],
    *,
    fbs_team_ids: frozenset[str] | None = None,
) -> dict[str, dict[str, float]]:
    compute_ids = (
        sorted(fbs_team_ids, key=lambda t: int(t) if t.isdigit() else t)
        if fbs_team_ids is not None
        else list(team_ids)
    )
    key = {
        "games_sim": file_stamp(games_sim_path),
        "games_fpi": file_stamp(games_fpi_path),
        "sim_cols": list(sim_cols),
        "compute_ids": compute_ids,
    }
    path = resume_cache_path(games_sim_path)
    cached = load_pickle(path, key)
    if isinstance(cached, dict) and cached:
        return cached
    data = compute_resume_margins_by_sim_col(
        game_rows,
        sim_cols,
        sim_fpi_by_team_id,
        compute_ids,
        fbs_team_ids=fbs_team_ids,
    )
    save_pickle(path, key, data)
    return data


def rank_team_ids_by_resume(
    resume_margins: Mapping[str, float],
    team_ids: Sequence[str],
) -> list[str]:
    return sorted(
        team_ids,
        key=lambda tid: (
            -(resume_margins.get(tid) if resume_margins.get(tid) is not None else -999.0),
            tid,
        ),
    )
