#!/usr/bin/env python3
"""FBS regular-season in-state home-field residual analysis (multi-season)."""

from __future__ import annotations

import argparse
import csv
import json
import math
import random
import statistics
import sys
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from cfb_paths import REPO_ROOT as ROOT, data_root  # noqa: E402
from cfb_rating.fbs_team_us_states import state_for_team  # noqa: E402

MAX_REG_WEEK = 14


@dataclass(frozen=True)
class GameResidual:
    season: int
    game_id: str
    week: int
    home_team_id: str
    away_team_id: str
    home_team: str
    away_team: str
    home_state: str
    away_state: str
    actual_margin: float
    neutral_expected: float
    residual: float
    same_state: bool


def load_overall_final(season: int) -> dict[str, tuple[str, float]]:
    path = ROOT / "data" / "previous_years.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    key = str(season)
    if key not in data.get("seasons", {}):
        raise KeyError(f"Season {season} not in previous_years.json")
    season_obj = data["seasons"][key]
    week_rows = season_obj["by_week"].get(str(season_obj["final_week"]), [])
    out: dict[str, tuple[str, float]] = {}
    for row in week_rows:
        tid = str(row["team_id"]).strip()
        out[tid] = (row.get("team_name") or "", float(row["overall_margin"]))
    return out


def load_games(path: Path) -> list[dict]:
    with path.open(encoding="utf-8-sig", newline="") as handle:
        return list(csv.DictReader(handle))


def parse_bool_neutral(raw: str) -> bool:
    return str(raw or "").strip().lower() in ("true", "1", "yes")


def parse_int(raw: str) -> int | None:
    try:
        return int(str(raw).strip())
    except (TypeError, ValueError):
        return None


def parse_score(raw: str) -> float | None:
    try:
        return float(str(raw).strip())
    except (TypeError, ValueError):
        return None


def build_game_table(
    games: list[dict],
    overall: dict[str, tuple[str, float]],
    *,
    season: int,
) -> list[GameResidual]:
    rows: list[GameResidual] = []
    for g in games:
        week = parse_int(g.get("week"))
        if week is None or week > MAX_REG_WEEK:
            continue
        if parse_bool_neutral(g.get("neutral_site", "")):
            continue
        home_id = str(g.get("home_team_id") or "").strip()
        away_id = str(g.get("away_team_id") or "").strip()
        if home_id not in overall or away_id not in overall:
            continue
        home_state = state_for_team(home_id)
        away_state = state_for_team(away_id)
        if not home_state or not away_state:
            continue
        home_pts = parse_score(g.get("home_points"))
        away_pts = parse_score(g.get("away_points"))
        if home_pts is None or away_pts is None:
            continue
        home_overall = overall[home_id][1]
        away_overall = overall[away_id][1]
        neutral_expected = home_overall - away_overall
        actual = home_pts - away_pts
        residual = actual - neutral_expected
        rows.append(
            GameResidual(
                season=season,
                game_id=str(g.get("game_id") or ""),
                week=week,
                home_team_id=home_id,
                away_team_id=away_id,
                home_team=g.get("home_team") or overall[home_id][0],
                away_team=g.get("away_team") or overall[away_id][0],
                home_state=home_state,
                away_state=away_state,
                actual_margin=actual,
                neutral_expected=neutral_expected,
                residual=residual,
                same_state=home_state == away_state,
            )
        )
    return rows


@dataclass
class Summary:
    n: int
    mean: float
    median: float
    std: float
    stderr: float


def summarize(residuals: list[float]) -> Summary | None:
    if not residuals:
        return None
    n = len(residuals)
    mean = statistics.mean(residuals)
    median = statistics.median(residuals)
    std = statistics.pstdev(residuals) if n > 1 else 0.0
    stderr = std / math.sqrt(n) if n else 0.0
    return Summary(n=n, mean=mean, median=median, std=std, stderr=stderr)


def bootstrap_mean_diff(
    a: list[float],
    b: list[float],
    *,
    n_iter: int = 5000,
    seed: int = 2025,
) -> tuple[float, float, float]:
    rng = random.Random(seed)
    if not a or not b:
        return (float("nan"), float("nan"), float("nan"))
    diffs: list[float] = []
    for _ in range(n_iter):
        sa = [a[rng.randrange(len(a))] for _ in range(len(a))]
        sb = [b[rng.randrange(len(b))] for _ in range(len(b))]
        diffs.append(statistics.mean(sa) - statistics.mean(sb))
    diffs.sort()
    lo = diffs[int(0.025 * n_iter)]
    hi = diffs[int(0.975 * n_iter)]
    return (statistics.mean(diffs), lo, hi)


def welch_t_pvalue(a: list[float], b: list[float]) -> float:
    if len(a) < 2 or len(b) < 2:
        return float("nan")
    ma, mb = statistics.mean(a), statistics.mean(b)
    va = statistics.pvariance(a)
    vb = statistics.pvariance(b)
    na, nb = len(a), len(b)
    se = math.sqrt(va / na + vb / nb)
    if se == 0:
        return float("nan")
    t = (ma - mb) / se
    from math import erf

    z = abs(t)
    p = 2.0 * (1.0 - 0.5 * (1.0 + erf(z / math.sqrt(2))))
    return p


def premium_stats(same: list[float], diff: list[float]) -> dict:
    same_s = summarize(same)
    diff_s = summarize(diff)
    out: dict = {}
    if not same_s or not diff_s:
        return out
    premium = same_s.mean - diff_s.mean
    _, lo, hi = bootstrap_mean_diff(same, diff)
    pval = welch_t_pvalue(same, diff)
    out = {
        "n_same_state": same_s.n,
        "n_different_state": diff_s.n,
        "same_state_mean_residual": same_s.mean,
        "different_state_mean_residual": diff_s.mean,
        "in_state_premium": premium,
        "premium_bootstrap_ci": [lo, hi],
        "premium_p_approx": pval,
    }
    return out


def print_report(rows: list[GameResidual], *, label: str) -> dict:
    all_res = [r.residual for r in rows]
    same = [r.residual for r in rows if r.same_state]
    diff = [r.residual for r in rows if not r.same_state]

    all_s = summarize(all_res)
    same_s = summarize(same)
    diff_s = summarize(diff)
    prem = premium_stats(same, diff)

    print(f"=== {label} ===")
    print(f"Games analyzed: {len(rows)}")
    print(f"Same-state matchups: {len(same)}")
    print(f"Different-state matchups: {len(diff)}")
    if all_s:
        print(
            f"\nAll home games — mean residual vs neutral expectation: "
            f"{all_s.mean:+.2f} (n={all_s.n}, SE {all_s.stderr:.2f})"
        )
        print(f"  (Logistic HFA reference ≈ {0.475 / 0.175:.2f} margin units; display HFA +3.0)")
    if same_s:
        print(
            f"\nSame-state — mean residual: {same_s.mean:+.2f} "
            f"(median {same_s.median:+.1f}, n={same_s.n}, SE {same_s.stderr:.2f})"
        )
    if diff_s:
        print(
            f"Different-state — mean residual: {diff_s.mean:+.2f} "
            f"(median {diff_s.median:+.1f}, n={diff_s.n}, SE {diff_s.stderr:.2f})"
        )
    if prem:
        print(
            f"\nIn-state premium (same − different mean residual): {prem['in_state_premium']:+.2f} pts"
        )
        lo, hi = prem["premium_bootstrap_ci"]
        print(f"  Bootstrap 95% CI for premium: [{lo:+.2f}, {hi:+.2f}]")
        print(f"  Welch-style p (normal approx): {prem['premium_p_approx']:.4f}")

    stats = {
        "n_games": len(rows),
        "all_mean_residual": all_s.mean if all_s else None,
        **prem,
    }
    return stats


def load_season_rows(season: int) -> list[GameResidual]:
    games_path = data_root() / f"cfb_{season}_espn_games.csv"
    if not games_path.is_file():
        raise FileNotFoundError(games_path)
    overall = load_overall_final(season)
    return build_game_table(load_games(games_path), overall, season=season)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--season",
        type=int,
        action="append",
        help="Season year (repeatable). Default: 2021–2025",
    )
    parser.add_argument(
        "--games",
        type=Path,
        default=None,
        help="Single-season override: one games CSV (use with one --season)",
    )
    parser.add_argument("--json-out", type=Path, default=None)
    args = parser.parse_args()
    seasons = args.season or list(range(2021, 2026))

    if args.games is not None:
        if len(seasons) != 1:
            raise SystemExit("--games requires exactly one --season")
        overall = load_overall_final(seasons[0])
        rows = build_game_table(load_games(args.games), overall, season=seasons[0])
    else:
        rows = []
        for year in seasons:
            try:
                rows.extend(load_season_rows(year))
            except (FileNotFoundError, KeyError) as exc:
                print(f"warn: skip {year}: {exc}", file=sys.stderr)

    if not rows:
        raise SystemExit("No games loaded")

    ymin, ymax = min(seasons), max(seasons)
    label = (
        f"FBS regular-season home games {ymin}–{ymax} (weeks 1–14, non-neutral)"
        if len(seasons) > 1
        else f"{ymin} FBS regular-season home games (weeks 1–14, non-neutral)"
    )
    stats = print_report(rows, label=label)

    if len(seasons) > 1:
        by_year: dict[int, list[GameResidual]] = defaultdict(list)
        for r in rows:
            by_year[r.season].append(r)
        print("\n--- Per-season in-state premium ---")
        year_stats: dict[str, dict] = {}
        for year in sorted(by_year):
            ys = print_report(by_year[year], label=f"{year}")
            year_stats[str(year)] = ys
        stats["by_season"] = year_stats

    if args.json_out:
        args.json_out.write_text(json.dumps(stats, indent=2), encoding="utf-8")
        print(f"\nWrote summary JSON -> {args.json_out}")


if __name__ == "__main__":
    main()