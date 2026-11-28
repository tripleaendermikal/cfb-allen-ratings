#!/usr/bin/env python3
"""2025 FBS regular-season in-state home-field residual analysis."""

from __future__ import annotations

import argparse
import csv
import json
import math
import random
import statistics
import sys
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


def load_overall_final_2025() -> dict[str, tuple[str, float]]:
    path = ROOT / "data" / "previous_years.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    season = data["seasons"]["2025"]
    week_rows = season["by_week"].get(str(season["final_week"]), [])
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
    # two-sided normal approximation
    from math import erf

    z = abs(t)
    p = 2.0 * (1.0 - 0.5 * (1.0 + erf(z / math.sqrt(2))))
    return p


def print_report(rows: list[GameResidual]) -> dict:
    all_res = [r.residual for r in rows]
    same = [r.residual for r in rows if r.same_state]
    diff = [r.residual for r in rows if not r.same_state]

    all_s = summarize(all_res)
    same_s = summarize(same)
    diff_s = summarize(diff)

    premium = float("nan")
    boot_mid = boot_lo = boot_hi = float("nan")
    pval = float("nan")
    if same_s and diff_s:
        premium = same_s.mean - diff_s.mean
        boot_mid, boot_lo, boot_hi = bootstrap_mean_diff(same, diff)
        pval = welch_t_pvalue(same, diff)

    print("=== 2025 FBS regular-season home games (weeks 1–14, non-neutral) ===")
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
    if same_s and diff_s:
        print(
            f"\nIn-state premium (same − different mean residual): {premium:+.2f} pts"
        )
        print(
            f"  Bootstrap 95% CI for premium: [{boot_lo:+.2f}, {boot_hi:+.2f}]"
        )
        print(f"  Welch-style p (normal approx): {pval:.4f}")

    same_rows = sorted([r for r in rows if r.same_state], key=lambda r: r.residual, reverse=True)
    if same_rows:
        print("\nTop 5 same-state games (residual):")
        for r in same_rows[:5]:
            print(
                f"  w{r.week} {r.home_team} vs {r.away_team} ({r.home_state}): "
                f"actual {r.actual_margin:+.0f}, neutral exp {r.neutral_expected:+.1f}, "
                f"residual {r.residual:+.1f}"
            )
        print("Bottom 5 same-state games (residual):")
        for r in same_rows[-5:]:
            print(
                f"  w{r.week} {r.home_team} vs {r.away_team} ({r.home_state}): "
                f"actual {r.actual_margin:+.0f}, neutral exp {r.neutral_expected:+.1f}, "
                f"residual {r.residual:+.1f}"
            )

    return {
        "n_games": len(rows),
        "n_same_state": len(same),
        "n_different_state": len(diff),
        "all_mean_residual": all_s.mean if all_s else None,
        "same_state_mean_residual": same_s.mean if same_s else None,
        "different_state_mean_residual": diff_s.mean if diff_s else None,
        "in_state_premium": premium,
        "premium_bootstrap_ci": [boot_lo, boot_hi],
        "premium_p_approx": pval,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--games",
        type=Path,
        default=None,
        help="Default: cfb_2025_espn_games.csv under CFB_DATA_ROOT",
    )
    parser.add_argument("--json-out", type=Path, default=None)
    args = parser.parse_args()
    games_path = args.games or (data_root() / "cfb_2025_espn_games.csv")
    if not games_path.is_file():
        raise SystemExit(f"Games file not found: {games_path}")

    overall = load_overall_final_2025()
    rows = build_game_table(load_games(games_path), overall)
    stats = print_report(rows)
    if args.json_out:
        args.json_out.write_text(json.dumps(stats, indent=2), encoding="utf-8")
        print(f"\nWrote summary JSON -> {args.json_out}")


if __name__ == "__main__":
    main()