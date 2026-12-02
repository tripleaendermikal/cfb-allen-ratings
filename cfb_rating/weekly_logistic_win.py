"""Pooled weekly logistic models: home win vs Overall margin + split site HFA."""

from __future__ import annotations

import csv
import json
import math
from dataclasses import dataclass
from pathlib import Path
from typing import Sequence

import numpy as np

from cfb_historical_conferences import fbs_team_ids_for_season
from cfb_paths import REPO_ROOT, data_root
from cfb_rating.fbs_team_us_states import state_for_team
from cfb_rating.in_season import load_preseason_margins
from cfb_rating.site_hfa import same_state_home_game

DEFAULT_SEASONS = tuple(range(2021, 2026))
PREVIOUS_YEARS_JSON = REPO_ROOT / "data" / "previous_years.json"
DEFAULT_MAX_WEEK = 14
MIN_GAMES_DEFAULT = 80

PARAM_NAMES = ("intercept", "beta_margin", "beta_hfa_diff", "beta_hfa_same")


@dataclass(frozen=True)
class GameObservation:
    season: int
    week: int
    rating_week: int
    game_id: str
    home_team_id: str
    away_team_id: str
    margin_home: float
    hfa_diff_state: float
    hfa_same_state: float
    home_win: int


@dataclass
class FitResult:
    week: int
    n_games: int
    n_neutral: int
    n_same_state: int
    n_diff_state: int
    converged: bool
    params: dict[str, float]
    stderr: dict[str, float]
    log_loss: float
    pseudo_r2: float


def _parse_bool_neutral(raw: object) -> bool:
    return str(raw or "").strip().lower() in ("true", "1", "yes")


def _parse_int(raw: object) -> int | None:
    try:
        return int(str(raw).strip())
    except (TypeError, ValueError):
        return None


def _parse_score(raw: object) -> float | None:
    try:
        return float(str(raw).strip())
    except (TypeError, ValueError):
        return None


def preseason_overall_for_season(season: int) -> dict[str, float]:
    """Preseason anchor (Model B blended or local CSV) keyed by team_id."""
    for path in (
        REPO_ROOT / "data" / "preseason_blended" / f"Preseason_{season}_blended.csv",
        data_root() / f"Preseason_{season}_blended.csv",
    ):
        if path.is_file():
            return load_preseason_margins(path)
    return {}


def load_weekly_overall(path: Path = PREVIOUS_YEARS_JSON) -> dict[tuple[int, int], dict[str, float]]:
    """(season, week) -> team_id -> overall_margin (through that week)."""
    payload = json.loads(path.read_text(encoding="utf-8"))
    out: dict[tuple[int, int], dict[str, float]] = {}
    for season_str, season_obj in (payload.get("seasons") or {}).items():
        season = int(season_str)
        for week_str, rows in (season_obj.get("by_week") or {}).items():
            week = int(week_str)
            table: dict[str, float] = {}
            for row in rows:
                tid = str(row.get("team_id") or "").strip()
                if not tid:
                    continue
                om = row.get("overall_margin")
                if om is None:
                    continue
                table[tid] = float(om)
            if table:
                out[(season, week)] = table
    return out


def load_games_csv(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8-sig", newline="") as handle:
        return list(csv.DictReader(handle))


def hfa_indicators(
    *,
    neutral: bool,
    home_team_id: str,
    away_team_id: str,
) -> tuple[float, float]:
    if neutral:
        return (0.0, 0.0)
    if same_state_home_game(home_team_id, away_team_id):
        return (0.0, 1.0)
    hs = state_for_team(home_team_id)
    aws = state_for_team(away_team_id)
    if not hs or not aws:
        return (0.0, 0.0)
    return (1.0, 0.0)


def resolve_rating_table(
    season: int,
    game_week: int,
    overall: dict[tuple[int, int], dict[str, float]],
    preseason_by_season: dict[int, dict[str, float]],
    *,
    pregame: bool,
    ratings_week_offset: int,
) -> tuple[dict[str, float] | None, int]:
    """Map a game week to the Overall snapshot used (never season final week)."""
    if pregame:
        rating_week = game_week - 1
        if rating_week < 1:
            return preseason_by_season.get(season), 0
        return overall.get((season, rating_week)), rating_week
    rating_week = game_week + ratings_week_offset
    if rating_week < 1:
        return None, rating_week
    return overall.get((season, rating_week)), rating_week


def build_observations(
    seasons: Sequence[int],
    *,
    max_week: int = DEFAULT_MAX_WEEK,
    pregame: bool = True,
    ratings_week_offset: int = 0,
    weekly_overall: dict[tuple[int, int], dict[str, float]] | None = None,
    games_root: Path | None = None,
) -> tuple[list[GameObservation], dict[str, int]]:
    """Join ESPN games with per-game Overall (pre-game by default).

    Default ``pregame=True``: week W games use Overall through week W−1; week 1
    uses ``Preseason_*_blended.csv``. This avoids same-week leakage from
    ``previous_years.json`` snapshots that already include that week's scores.
    """
    root = games_root or data_root()
    overall = weekly_overall if weekly_overall is not None else load_weekly_overall()
    preseason_by_season: dict[int, dict[str, float]] = {}
    if pregame:
        for season in seasons:
            preseason_by_season[season] = preseason_overall_for_season(season)
    rows: list[GameObservation] = []
    stats = {
        "games_skipped_week": 0,
        "games_skipped_fbs": 0,
        "games_skipped_rating": 0,
        "games_skipped_score": 0,
        "games_skipped_state_unknown_non_neutral": 0,
    }

    for season in seasons:
        games_path = root / f"cfb_{season}_espn_games.csv"
        if not games_path.is_file():
            raise FileNotFoundError(f"Missing games CSV: {games_path}")
        fbs_ids = fbs_team_ids_for_season(season)
        if not fbs_ids:
            fbs_ids = set()
        for g in load_games_csv(games_path):
            week = _parse_int(g.get("week"))
            if week is None or week < 1 or week > max_week:
                stats["games_skipped_week"] += 1
                continue
            home_id = str(g.get("home_team_id") or "").strip()
            away_id = str(g.get("away_team_id") or "").strip()
            if fbs_ids and (home_id not in fbs_ids or away_id not in fbs_ids):
                stats["games_skipped_fbs"] += 1
                continue
            ratings, rating_week = resolve_rating_table(
                season,
                week,
                overall,
                preseason_by_season,
                pregame=pregame,
                ratings_week_offset=ratings_week_offset,
            )
            if not ratings or home_id not in ratings or away_id not in ratings:
                stats["games_skipped_rating"] += 1
                continue
            home_pts = _parse_score(g.get("home_points"))
            away_pts = _parse_score(g.get("away_points"))
            if home_pts is None or away_pts is None:
                stats["games_skipped_score"] += 1
                continue
            neutral = _parse_bool_neutral(g.get("neutral_site"))
            hfa_diff, hfa_same = hfa_indicators(
                neutral=neutral,
                home_team_id=home_id,
                away_team_id=away_id,
            )
            if not neutral and hfa_diff == 0.0 and hfa_same == 0.0:
                stats["games_skipped_state_unknown_non_neutral"] += 1
                continue
            home_win = 1 if home_pts > away_pts else 0
            rows.append(
                GameObservation(
                    season=season,
                    week=week,
                    rating_week=rating_week,
                    game_id=str(g.get("game_id") or ""),
                    home_team_id=home_id,
                    away_team_id=away_id,
                    margin_home=ratings[home_id] - ratings[away_id],
                    hfa_diff_state=hfa_diff,
                    hfa_same_state=hfa_same,
                    home_win=home_win,
                )
            )
    return rows, stats


def observations_to_matrix(obs: Sequence[GameObservation]) -> tuple[np.ndarray, np.ndarray]:
    n = len(obs)
    X = np.ones((n, 4), dtype=float)
    y = np.empty(n, dtype=float)
    for i, row in enumerate(obs):
        X[i, 1] = row.margin_home
        X[i, 2] = row.hfa_diff_state
        X[i, 3] = row.hfa_same_state
        y[i] = float(row.home_win)
    return X, y


def observations_to_hfa_matrix(obs: Sequence[GameObservation]) -> tuple[np.ndarray, np.ndarray]:
    """Feature matrix with intercept fixed at zero: margin + HFA indicators only."""
    n = len(obs)
    X = np.zeros((n, 3), dtype=float)
    y = np.empty(n, dtype=float)
    for i, row in enumerate(obs):
        X[i, 0] = row.margin_home
        X[i, 1] = row.hfa_diff_state
        X[i, 2] = row.hfa_same_state
        y[i] = float(row.home_win)
    return X, y


def _logistic_prob(z: np.ndarray) -> np.ndarray:
    z = np.clip(z, -35.0, 35.0)
    return 1.0 / (1.0 + np.exp(-z))


def _nll_and_grad(
    beta: np.ndarray,
    X: np.ndarray,
    y: np.ndarray,
    *,
    ridge_hfa: float = 0.0,
    ridge_hfa_idxs: tuple[int, ...] = (2, 3),
) -> tuple[float, np.ndarray]:
    z = X @ beta
    p = _logistic_prob(z)
    eps = 1e-12
    p = np.clip(p, eps, 1.0 - eps)
    nll = float(-np.sum(y * np.log(p) + (1.0 - y) * np.log(1.0 - p)))
    grad = X.T @ (p - y)
    if ridge_hfa > 0:
        for i in ridge_hfa_idxs:
            if i >= len(beta):
                continue
            nll += 0.5 * ridge_hfa * beta[i] ** 2
            grad[i] += ridge_hfa * beta[i]
    return nll, grad


def fit_logistic_irls(
    X: np.ndarray,
    y: np.ndarray,
    *,
    max_iter: int = 100,
    tol: float = 1e-8,
    ridge_hfa: float = 1.0,
    ridge_hfa_idxs: tuple[int, ...] = (2, 3),
) -> tuple[np.ndarray, np.ndarray, bool]:
    """Logistic regression (L-BFGS), optional ridge on selected coefficients."""
    from scipy.optimize import minimize

    beta0 = np.zeros(X.shape[1], dtype=float)

    def obj(b: np.ndarray) -> float:
        return _nll_and_grad(b, X, y, ridge_hfa=ridge_hfa, ridge_hfa_idxs=ridge_hfa_idxs)[0]

    def jac(b: np.ndarray) -> np.ndarray:
        return _nll_and_grad(b, X, y, ridge_hfa=ridge_hfa, ridge_hfa_idxs=ridge_hfa_idxs)[1]

    res = minimize(
        obj,
        beta0,
        jac=jac,
        method="L-BFGS-B",
        options={"maxiter": max_iter * 20, "ftol": tol},
    )
    beta = res.x
    converged = bool(res.success)

    z = X @ beta
    p = _logistic_prob(z)
    w = np.maximum(p * (1.0 - p), 1e-9)
    xtw = X.T * w
    hess = xtw @ X
    if ridge_hfa > 0:
        for i in ridge_hfa_idxs:
            if i < len(beta):
                hess[i, i] += ridge_hfa
    try:
        cov = np.linalg.inv(hess)
        stderr = np.sqrt(np.maximum(np.diag(cov), 0.0))
    except np.linalg.LinAlgError:
        stderr = np.full(X.shape[1], float("nan"))
    return beta, stderr, converged


def fit_pooled_hfa_zero_intercept(
    obs: Sequence[GameObservation],
    *,
    ridge_hfa: float = 1.0,
) -> tuple[float, float, dict[str, float], bool]:
    """Pooled β_hfa_diff and β_hfa_same with intercept 0; margin included in same fit."""
    X, y = observations_to_hfa_matrix(obs)
    beta, stderr, converged = fit_logistic_irls(
        X,
        y,
        ridge_hfa=ridge_hfa,
        ridge_hfa_idxs=(1, 2),
    )
    params = {
        "intercept": 0.0,
        "beta_margin": float(beta[0]),
        "beta_hfa_diff": float(beta[1]),
        "beta_hfa_same": float(beta[2]),
    }
    se = {
        "intercept": 0.0,
        "beta_margin": float(stderr[0]),
        "beta_hfa_diff": float(stderr[1]),
        "beta_hfa_same": float(stderr[2]),
    }
    return params["beta_hfa_diff"], params["beta_hfa_same"], se, converged


def fit_margin_only_week(
    week_obs: Sequence[GameObservation],
    *,
    beta_hfa_diff: float,
    beta_hfa_same: float,
) -> tuple[float, float, bool]:
    """Fit only β_margin with intercept 0 and fixed HFA coefficients."""
    margins = np.array([r.margin_home for r in week_obs], dtype=float)
    offset = np.array(
        [
            beta_hfa_diff * r.hfa_diff_state + beta_hfa_same * r.hfa_same_state
            for r in week_obs
        ],
        dtype=float,
    )
    y = np.array([r.home_win for r in week_obs], dtype=float)
    beta_m = 0.15
    converged = False
    for _ in range(80):
        z = beta_m * margins + offset
        p = _logistic_prob(z)
        w = np.maximum(p * (1.0 - p), 1e-9)
        grad = float(np.sum(margins * (p - y)))
        hess = float(np.sum((margins**2) * w))
        if hess < 1e-12:
            break
        step = grad / hess
        beta_m -= step
        if abs(step) < 1e-8:
            converged = True
            break
    se = math.sqrt(1.0 / hess) if hess >= 1e-12 else float("nan")
    return beta_m, se, converged


def _log_loss(y: np.ndarray, p: np.ndarray) -> float:
    eps = 1e-12
    p = np.clip(p, eps, 1.0 - eps)
    return float(-np.mean(y * np.log(p) + (1.0 - y) * np.log(1.0 - p)))


def fit_week(
    obs: Sequence[GameObservation],
    *,
    week: int,
    min_n: int = MIN_GAMES_DEFAULT,
    beta_hfa_diff: float,
    beta_hfa_same: float,
) -> FitResult | None:
    week_obs = [r for r in obs if r.week == week]
    n = len(week_obs)
    if n < min_n:
        return None
    beta_m, se_m, converged = fit_margin_only_week(
        week_obs,
        beta_hfa_diff=beta_hfa_diff,
        beta_hfa_same=beta_hfa_same,
    )
    margins = np.array([r.margin_home for r in week_obs])
    offset = np.array(
        [
            beta_hfa_diff * r.hfa_diff_state + beta_hfa_same * r.hfa_same_state
            for r in week_obs
        ]
    )
    y = np.array([r.home_win for r in week_obs], dtype=float)
    p = _logistic_prob(beta_m * margins + offset)
    ll = _log_loss(y, p)
    p_null = float(np.mean(y))
    ll_null = _log_loss(y, np.full_like(y, p_null))
    pseudo_r2 = 1.0 - (ll / ll_null) if ll_null > 0 else float("nan")
    params = {
        "intercept": 0.0,
        "beta_margin": beta_m,
        "beta_hfa_diff": beta_hfa_diff,
        "beta_hfa_same": beta_hfa_same,
    }
    se = {
        "intercept": 0.0,
        "beta_margin": se_m,
        "beta_hfa_diff": 0.0,
        "beta_hfa_same": 0.0,
    }
    n_neutral = sum(1 for r in week_obs if r.hfa_diff_state == 0 and r.hfa_same_state == 0)
    n_same = sum(1 for r in week_obs if r.hfa_same_state > 0)
    n_diff = sum(1 for r in week_obs if r.hfa_diff_state > 0)
    return FitResult(
        week=week,
        n_games=n,
        n_neutral=n_neutral,
        n_same_state=n_same,
        n_diff_state=n_diff,
        converged=converged,
        params=params,
        stderr=se,
        log_loss=ll,
        pseudo_r2=pseudo_r2,
    )


def fit_all_weeks(
    obs: Sequence[GameObservation],
    *,
    max_week: int = DEFAULT_MAX_WEEK,
    min_n: int = MIN_GAMES_DEFAULT,
    beta_hfa_diff: float,
    beta_hfa_same: float,
) -> list[FitResult]:
    results: list[FitResult] = []
    for week in range(1, max_week + 1):
        fit = fit_week(
            obs,
            week=week,
            min_n=min_n,
            beta_hfa_diff=beta_hfa_diff,
            beta_hfa_same=beta_hfa_same,
        )
        if fit is not None:
            results.append(fit)
    return results


def fit_pooled(obs: Sequence[GameObservation]) -> FitResult | None:
    if not obs:
        return None
    X, y = observations_to_matrix(obs)
    beta, stderr, converged = fit_logistic_irls(X, y)
    p = _logistic_prob(X @ beta)
    ll = _log_loss(y, p)
    p_null = float(np.mean(y))
    ll_null = _log_loss(y, np.full_like(y, p_null))
    pseudo_r2 = 1.0 - (ll / ll_null) if ll_null > 0 else float("nan")
    params = {name: float(beta[i]) for i, name in enumerate(PARAM_NAMES)}
    se = {name: float(stderr[i]) for i, name in enumerate(PARAM_NAMES)}
    n_neutral = sum(1 for r in obs if r.hfa_diff_state == 0 and r.hfa_same_state == 0)
    n_same = sum(1 for r in obs if r.hfa_same_state > 0)
    n_diff = sum(1 for r in obs if r.hfa_diff_state > 0)
    return FitResult(
        week=0,
        n_games=len(obs),
        n_neutral=n_neutral,
        n_same_state=n_same,
        n_diff_state=n_diff,
        converged=converged,
        params=params,
        stderr=se,
        log_loss=ll,
        pseudo_r2=pseudo_r2,
    )


def _fit_unstable(stderr: dict[str, float], *, se_cap: float = 25.0) -> bool:
    return any((not math.isnan(v)) and v > se_cap for v in stderr.values())


def fit_result_to_dict(fit: FitResult) -> dict:
    unstable = _fit_unstable(fit.stderr)
    return {
        "week": fit.week,
        "n_games": fit.n_games,
        "n_neutral": fit.n_neutral,
        "n_same_state": fit.n_same_state,
        "n_diff_state": fit.n_diff_state,
        "converged": fit.converged,
        "unstable": unstable,
        "log_loss": round(fit.log_loss, 6),
        "pseudo_r2": round(fit.pseudo_r2, 6),
        **{k: round(v, 6) for k, v in fit.params.items()},
        **{f"se_{k}": round(v, 6) if not math.isnan(v) else None for k, v in fit.stderr.items()},
    }


def build_chart_payload(
    fits: Sequence[FitResult],
    *,
    global_hfa: dict[str, float] | None = None,
    beta_margin_smoothed: Sequence[float] | None = None,
) -> dict:
    weeks = [f.week for f in fits]

    def series(key: str) -> list[float | None]:
        out: list[float | None] = []
        for f in fits:
            out.append(round(f.params[key], 6))
        return out

    def ci_series(key: str, delta: float) -> tuple[list[float | None], list[float | None]]:
        lo: list[float | None] = []
        hi: list[float | None] = []
        for f in fits:
            b = f.params[key]
            se = f.stderr.get(key, float("nan"))
            if math.isnan(se):
                lo.append(None)
                hi.append(None)
            else:
                lo.append(round(b - delta * se, 6))
                hi.append(round(b + delta * se, 6))
        return lo, hi

    m_lo, m_hi = ci_series("beta_margin", 1.96)
    if global_hfa:
        bd = round(global_hfa["beta_hfa_diff"], 6)
        bs = round(global_hfa["beta_hfa_same"], 6)
        hfa_diff = [bd] * len(weeks)
        hfa_same = [bs] * len(weeks)
        d_lo = [round(bd - 1.96 * global_hfa.get("se_beta_hfa_diff", 0.0), 6)] * len(weeks)
        d_hi = [round(bd + 1.96 * global_hfa.get("se_beta_hfa_diff", 0.0), 6)] * len(weeks)
        s_lo = [round(bs - 1.96 * global_hfa.get("se_beta_hfa_same", 0.0), 6)] * len(weeks)
        s_hi = [round(bs + 1.96 * global_hfa.get("se_beta_hfa_same", 0.0), 6)] * len(weeks)
    else:
        d_lo, d_hi = ci_series("beta_hfa_diff", 1.96)
        s_lo, s_hi = ci_series("beta_hfa_same", 1.96)
        hfa_diff = series("beta_hfa_diff")
        hfa_same = series("beta_hfa_same")
    margin_smoothed = (
        [round(float(v), 6) for v in beta_margin_smoothed]
        if beta_margin_smoothed is not None
        else None
    )
    out = {
        "weeks": weeks,
        "beta_margin": series("beta_margin"),
        "beta_margin_ci_lo": m_lo,
        "beta_margin_ci_hi": m_hi,
        "beta_hfa_diff": hfa_diff,
        "beta_hfa_diff_ci_lo": d_lo,
        "beta_hfa_diff_ci_hi": d_hi,
        "beta_hfa_same": hfa_same,
        "beta_hfa_same_ci_lo": s_lo,
        "beta_hfa_same_ci_hi": s_hi,
    }
    if margin_smoothed is not None:
        out["beta_margin_smoothed"] = margin_smoothed
    return out