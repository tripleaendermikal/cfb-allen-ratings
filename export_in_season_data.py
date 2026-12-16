#!/usr/bin/env python3
"""Export in-season CFB data to JSON for the CFB Allen Ratings viewer."""

from __future__ import annotations

import csv
import math
import sys
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

from cfb_paths import REPO_ROOT, data_root

APP_DIR = REPO_ROOT
ROOT = data_root()
DATA_DIR = APP_DIR / "data"

if str(APP_DIR) not in sys.path:
    sys.path.insert(0, str(APP_DIR))

import export_sim_data as esd  # noqa: E402
from cfb_conf_championship import compute_conf_results_by_sim  # noqa: E402
from cfb_in_season_sim import is_completed, parse_score  # noqa: E402
from cfb_playoff_elig import build_season_h2h_by_sim, load_sos_by_team_id  # noqa: E402
from cfb_rating.forecast_resume_enrich import (  # noqa: E402
    projected_season_stats_from_sims,
)
from cfb_rating.in_season import compute_overall_margin  # noqa: E402
from cfb_rating.playoff_worthiness_enrich import enrich_rankings_from_viewer_games  # noqa: E402
from cfb_in_season_postseason_weeks import load_postseason_week_meta  # noqa: E402
from cfb_rating.season_data import load_games_for_in_season_rankings  # noqa: E402

IN_SEASON_PREFIX = "cfb_2026_in_season"

IN_SEASON_FPI_SIGMA = 7.3

SOURCES = {
    "champ_odds": ROOT / f"{IN_SEASON_PREFIX}_FBS_playoff_champ_odds_fpi_seed.csv",
    "conf_champ_odds": ROOT / f"{IN_SEASON_PREFIX}_FBS_conf_champ_odds.csv",
    "elig": ROOT / f"{IN_SEASON_PREFIX}_FBS_playoff_elig_v2.csv",
    "records": ROOT / f"{IN_SEASON_PREFIX}_fbs_team_sim_records_v2.csv",
    "games_sim": ROOT / f"{IN_SEASON_PREFIX}_fbs_games_with_fpi_simulated.csv",
    "games_fpi": ROOT / f"{IN_SEASON_PREFIX}_fbs_games_with_fpi.csv",
    "games_margin": ROOT / f"{IN_SEASON_PREFIX}_fbs_games_with_fpi_margin.csv",
    "games_base": ROOT / "cfb_2026_fbs_games_with_fpi.csv",
    "rankings": ROOT / f"{IN_SEASON_PREFIX}_weekly_rankings.csv",
    "conferences": ROOT / "espn_cfb_teams_conferences.csv",
}


def compute_elig_pct_rows(
    elig_rows: list[dict[str, str]], sim_cols: list[str]
) -> list[dict[str, str]]:
    from cfb_playoff_resume_elig import is_resume_eligibility_col

    trad_cols = [c for c in sim_cols if not is_resume_eligibility_col(c)]
    resume_cols = [c for c in sim_cols if is_resume_eligibility_col(c)]
    out: list[dict[str, str]] = []
    for row in elig_rows:
        if not trad_cols:
            pct = 0.0
        else:
            pct = sum(1 for col in trad_cols if (row.get(col) or "").strip() == "1")
            pct = round(pct / len(trad_cols) * 100, 1)
        if not resume_cols:
            resume_pct = 0.0
        else:
            resume_pct = sum(
                1 for col in resume_cols if (row.get(col) or "").strip() == "1"
            )
            resume_pct = round(resume_pct / len(resume_cols) * 100, 1)
        out.append(
            {
                "team_name": row.get("team_name", ""),
                "conference": row.get("conference", ""),
                "eligibility_pct": str(pct),
                "resume_eligibility_pct": str(resume_pct),
            }
        )
    return out


def build_team_records(game_rows: list[dict[str, str]]) -> dict[str, dict[str, int]]:
    """Overall W-L from completed games on the base schedule (all opponents)."""
    from cfb_in_season_sim import actual_team_win

    records: dict[str, dict[str, int]] = defaultdict(lambda: {"wins": 0, "losses": 0})
    for row in game_rows:
        if not is_completed(row):
            continue
        team_id = (row.get("team_id") or "").strip()
        if not team_id:
            continue
        win = actual_team_win(row)
        if win is None:
            continue
        if win == "1":
            records[team_id]["wins"] += 1
        else:
            records[team_id]["losses"] += 1
    return dict(records)


def infer_current_week_from_games(game_rows: list[dict[str, str]]) -> int:
    """Latest regular-season week with at least one completed game."""
    weeks: list[int] = []
    for row in game_rows:
        if (row.get("season_type") or "").strip() == "post-season":
            continue
        if not is_completed(row):
            continue
        week_raw = (row.get("week") or "").strip()
        if week_raw.isdigit():
            weeks.append(int(week_raw))
    if not weeks:
        return 0
    from cfb_rating.in_season import DEFAULT_MAX_WEEK

    return min(max(weeks), DEFAULT_MAX_WEEK)


def _resolve_overall_margin(entry: dict) -> float | None:
    """Use stored overall or compute from components (stale CSV/JSON)."""
    existing = entry.get("overall_margin")
    if existing is not None:
        return existing
    preseason = entry.get("preseason_margin")
    some_preseason = entry.get("some_preseason_margin")
    if some_preseason is None:
        some_preseason = entry.get("opp_adj_margin")
    algorithm = entry.get("algorithm_margin")
    if preseason is None and some_preseason is None and algorithm is None:
        return None
    return compute_overall_margin(
        preseason,
        some_preseason or 0.0,
        algorithm or 0.0,
        int(entry.get("fbs_games_played") or 0),
    )


def load_weekly_rankings(path: Path) -> dict:
    if not path.is_file():
        return {"current_week": 0, "weeks": [], "by_week": {}}

    by_week: dict[int, list[dict]] = defaultdict(list)
    with path.open(encoding="utf-8-sig", newline="") as handle:
        for row in csv.DictReader(handle):
            week = int(row["week"])
            entry = {
                    "week": week,
                    "team_id": row["team_id"],
                    "team_name": row.get("team_name", ""),
                    "conference": row.get("conference", ""),
                    "rank": int(row["rank"]),
                    "blended_margin": float(row["blended_margin"]),
                    "algorithm_margin": float(row["algorithm_margin"]),
                    "raw_algorithm_margin": float(row["raw_algorithm_margin"])
                    if (row.get("raw_algorithm_margin") or "").strip()
                    else None,
                    "some_preseason_margin": float(
                        row.get("some_preseason_margin") or row.get("opp_adj_margin") or ""
                    )
                    if (row.get("some_preseason_margin") or row.get("opp_adj_margin") or "").strip()
                    else None,
                    "overall_margin": float(row["overall_margin"])
                    if (row.get("overall_margin") or "").strip()
                    else None,
                    "resume_margin": float(row["resume_margin"])
                    if (row.get("resume_margin") or "").strip()
                    else None,
                    "forecast_resume_margin": float(row["forecast_resume_margin"])
                    if (row.get("forecast_resume_margin") or "").strip()
                    else None,
                    "playoff_worthiness_resume_margin": float(
                        row["playoff_worthiness_resume_margin"]
                    )
                    if (row.get("playoff_worthiness_resume_margin") or "").strip()
                    else None,
                    "playoff_worthiness_rank": int(row["playoff_worthiness_rank"])
                    if (row.get("playoff_worthiness_rank") or "").strip()
                    else None,
                    "preseason_margin": float(row["preseason_margin"])
                    if (row.get("preseason_margin") or "").strip()
                    else None,
                    "preseason_weight": float(row.get("preseason_weight") or 0),
                    "fbs_games_played": int(row.get("fbs_games_played") or 0),
                    "algorithm_rating": float(row.get("algorithm_rating") or 0),
                }
            entry["overall_margin"] = _resolve_overall_margin(entry)
            by_week[week].append(entry)

    weeks = sorted(by_week.keys())
    current_week = max(weeks) if weeks else 0

    _apply_rank_deltas(by_week, weeks)

    return {
        "current_week": current_week,
        "weeks": weeks,
        "by_week": {str(w): by_week[w] for w in weeks},
    }


def _preseason_ranks(week_one_entries: list[dict]) -> dict[str, int]:
    ordered = sorted(
        week_one_entries,
        key=lambda entry: (
            -(entry.get("preseason_margin") if entry.get("preseason_margin") is not None else -999),
            entry.get("team_name", "").lower(),
        ),
    )
    return {entry["team_id"]: idx + 1 for idx, entry in enumerate(ordered)}


def _apply_rank_deltas(by_week: dict[int, list[dict]], weeks: list[int]) -> None:
    """Rank movement: prior rank minus current rank (positive = moved up)."""
    rank_history: dict[str, dict[int, int]] = defaultdict(dict)
    for week in weeks:
        for entry in by_week[week]:
            rank_history[entry["team_id"]][week] = entry["rank"]

    preseason_ranks = _preseason_ranks(by_week[1]) if 1 in by_week else {}

    for week in weeks:
        for entry in by_week[week]:
            if week == 1:
                prior_rank = preseason_ranks.get(entry["team_id"])
            else:
                prior_rank = rank_history[entry["team_id"]].get(week - 1)
            entry["rank_delta"] = (prior_rank - entry["rank"]) if prior_rank is not None else 0


def merge_rankings_and_records(
    leaderboard: list[dict],
    rankings: dict,
    records: dict[str, dict[str, int]],
    week: int,
) -> None:
    week_key = str(week)
    ranking_rows = {r["team_id"]: r for r in rankings.get("by_week", {}).get(week_key, [])}
    for row in leaderboard:
        tid = row.get("team_id")
        if not tid:
            continue
        rank_row = ranking_rows.get(tid, {})
        row["rank"] = rank_row.get("rank")
        row["blended_margin"] = rank_row.get("blended_margin")
        row["algorithm_margin"] = rank_row.get("algorithm_margin")
        row["some_preseason_margin"] = rank_row.get("some_preseason_margin")
        row["overall_margin"] = _resolve_overall_margin(rank_row) if rank_row else None
        if row["overall_margin"] is None:
            row["overall_margin"] = _resolve_overall_margin(row)
        row["rank_delta"] = rank_row.get("rank_delta", 0)
        row["fbs_games_played"] = rank_row.get("fbs_games_played", 0)
        row["resume_margin"] = rank_row.get("resume_margin")
        row["playoff_worthiness_resume_margin"] = rank_row.get(
            "playoff_worthiness_resume_margin"
        )
        row["playoff_worthiness_rank"] = rank_row.get("playoff_worthiness_rank")
        rec = records.get(tid, {"wins": 0, "losses": 0})
        row["wins"] = rec["wins"]
        row["losses"] = rec["losses"]
        row["record"] = f"{rec['wins']}-{rec['losses']}"
        if row.get("avg_wins") is not None:
            row["forecasted_wins"] = round(float(row["avg_wins"]), 2)


def enrich_schedule_scores(
    schedule: list[dict], game_rows: list[dict[str, str]]
) -> None:
    scores_by_game: dict[str, dict] = {}
    for row in game_rows:
        if not is_completed(row):
            continue
        gid = (row.get("game_id") or "").strip()
        if not gid:
            continue
        team_score = parse_score(row.get("team_score"))
        opp_score = parse_score(row.get("opponent_score"))
        if team_score is None or opp_score is None:
            continue
        if row.get("home_away") == "home":
            scores_by_game[gid] = {
                "home_score": int(team_score),
                "away_score": int(opp_score),
                "completed": True,
            }
        elif row.get("home_away") == "away" and gid not in scores_by_game:
            scores_by_game[gid] = {
                "home_score": int(opp_score),
                "away_score": int(team_score),
                "completed": True,
            }

    for row in schedule:
        gid = row.get("game_id", "")
        info = scores_by_game.get(gid)
        if info:
            row["completed"] = True
            row["home_score"] = info["home_score"]
            row["away_score"] = info["away_score"]
            if row.get("home_away") == "home":
                row["team_score"] = info["home_score"]
                row["opponent_score"] = info["away_score"]
            else:
                row["team_score"] = info["away_score"]
                row["opponent_score"] = info["home_score"]
        else:
            row["completed"] = False


def enrich_games_scores(games: dict[str, dict], schedule: list[dict]) -> None:
    score_lookup = {
        g["game_id"]: g
        for g in schedule
        if g.get("completed")
    }
    for gid, game in games.items():
        src = score_lookup.get(gid)
        if not src:
            continue
        game["completed"] = True
        game["home_score"] = src.get("home_score")
        game["away_score"] = src.get("away_score")


def main() -> int:
    esd.SOURCES = SOURCES  # type: ignore[misc]

    for key, path in SOURCES.items():
        if key in ("games_base", "rankings"):
            continue
        if not path.is_file():
            print(f"Missing source file ({key}): {path}", file=sys.stderr)
            return 1

    from cfb_playoff_resume_elig import is_resume_eligibility_col

    _, records_rows = esd.read_csv(SOURCES["records"])
    _, elig_rows = esd.read_csv(SOURCES["elig"])
    sim_cols = esd.sim_columns(list(elig_rows[0].keys()) if elig_rows else [])
    game_sim_cols = [c for c in sim_cols if not is_resume_eligibility_col(c)]
    n_sims = len(sim_cols)
    trad_sim_count = len(game_sim_cols)
    resume_sim_count = n_sims - trad_sim_count

    teams = esd.build_teams(records_rows, game_sim_cols or sim_cols)
    try:
        branding = esd.fetch_espn_team_branding()
        esd.enrich_teams_branding(teams, branding)
        print(f"Merged ESPN branding for {len(branding)} teams")
    except Exception as exc:
        print(f"Warning: could not fetch ESPN team branding: {exc}", file=sys.stderr)
        esd.enrich_teams_branding(teams, {})

    name_to_id = {t["team_name"]: t["team_id"] for t in teams}
    id_to_name = {t["team_id"]: t["team_name"] for t in teams}

    _, champ_rows = esd.read_csv(SOURCES["champ_odds"])
    elig_pct_rows = compute_elig_pct_rows(elig_rows, sim_cols)
    _, conf_champ_rows = esd.read_csv(SOURCES["conf_champ_odds"])

    leaderboard = esd.build_leaderboard(champ_rows, elig_pct_rows)
    esd.merge_team_ids(leaderboard, teams)
    esd.merge_conf_champ_odds(leaderboard, conf_champ_rows)
    conf_by_id = {t["team_id"]: t["conference"] for t in teams}

    _, games_fpi_rows = esd.read_csv(SOURCES["games_fpi"])
    baseline_by_id = esd.build_baseline_fpi(games_fpi_rows)
    esd.enrich_leaderboard_fpi(leaderboard, baseline_by_id, conf_by_id)

    rankings = load_weekly_rankings(SOURCES["rankings"])
    records: dict[str, dict[str, int]] = {}
    current_week = rankings.get("current_week") or 0
    if SOURCES["games_base"].is_file():
        _, base_game_rows = esd.read_csv(SOURCES["games_base"])
        records = build_team_records(base_game_rows)
        inferred_week = infer_current_week_from_games(base_game_rows)
        if inferred_week:
            current_week = inferred_week
            rankings["current_week"] = current_week
    if current_week:
        merge_rankings_and_records(leaderboard, rankings, records, current_week)

    leaderboard = [r for r in leaderboard if esd.is_fbs_conference(r.get("conference", ""))]
    leaderboard.sort(
        key=lambda r: (
            r.get("rank") is None,
            r.get("rank") if r.get("rank") is not None else 9999,
        )
    )

    eligibility = esd.build_eligibility(elig_rows, sim_cols, name_to_id)
    all_fields = eligibility["fields"]
    field_analysis = esd.build_field_analysis(
        all_fields,
        id_to_name,
        n_sims,
        conf_by_id,
    )
    traditional_field_analysis = esd.build_field_analysis(
        all_fields[:trad_sim_count],
        id_to_name,
        trad_sim_count,
        conf_by_id,
    )
    resume_field_analysis = None
    if resume_sim_count > 0:
        resume_field_analysis = esd.build_field_analysis(
            all_fields[trad_sim_count:],
            id_to_name,
            resume_sim_count,
            conf_by_id,
        )

    _, game_rows = esd.read_csv(SOURCES["games_sim"])
    margin_lists = esd.load_margin_lists(
        esd.resolve_margin_source(SOURCES), game_sim_cols
    )
    margin_map = esd.load_avg_margins(margin_lists)
    full_schedule, schedule = esd.build_schedule(
        game_rows, game_sim_cols, margin_map, conf_by_id
    )
    if SOURCES["games_base"].is_file():
        _, base_rows = esd.read_csv(SOURCES["games_base"])
        enrich_schedule_scores(schedule, base_rows)

    overall_by_id = {
        row["team_id"]: float(row["overall_margin"])
        for row in leaderboard
        if row.get("team_id") and row.get("overall_margin") is not None
    }
    esd.merge_team_sos(
        teams, leaderboard, esd.build_team_sos(full_schedule, overall_by_id)
    )
    conferences = esd.build_conferences(teams, leaderboard, all_fields, n_sims)
    from cfb_conf_championship import load_scheduled_ccg_by_conference, scheduled_ccg_game_ids

    scheduled_ccg = load_scheduled_ccg_by_conference(
        SOURCES["games_fpi"], conf_by_id
    )
    games = esd.build_games(
        schedule,
        conf_by_id,
        margin_lists,
        conference_championship_game_ids=scheduled_ccg_game_ids(scheduled_ccg),
    )
    enrich_games_scores(games, schedule)
    fbs_ids = frozenset(t["team_id"] for t in teams if esd.is_fbs_conference(t.get("conference", "")))
    pw_weeks = enrich_rankings_from_viewer_games(
        rankings, games, fbs_ids, only_if_missing=True
    )
    if pw_weeks:
        print(f"Backfilled playoff worthiness for {pw_weeks} ranking week(s)")
        if current_week:
            merge_rankings_and_records(leaderboard, rankings, records, current_week)
    game_slugs = esd.build_game_slugs(games)
    conf_championship = esd.build_conf_championship(game_sim_cols, id_to_name)
    conf_results = compute_conf_results_by_sim(
        SOURCES["games_sim"], SOURCES["games_fpi"], SOURCES["conferences"]
    )
    if SOURCES["games_base"].is_file():
        projected_wins_by_team, projected_games_by_team = projected_season_stats_from_sims(
            records_rows,
            game_sim_cols,
            game_rows,
            conf_finalists_by_sim=conf_results["finalists"],
            conf_by_id=conf_by_id,
            skip_confs_with_scheduled_ccg=conf_results.get(
                "scheduled_ccg_resolved_confs", frozenset()
            ),
            scheduled_ccg=scheduled_ccg,
        )
        _ = projected_wins_by_team, projected_games_by_team
    h2h_wins_by_col, h2h_games_by_col = build_season_h2h_by_sim(
        game_rows, game_sim_cols
    )
    sos_by_team_id = load_sos_by_team_id(SOURCES["games_fpi"])
    brackets = esd.build_brackets(
        eligibility,
        sim_cols,
        name_to_id,
        id_to_name,
        leaderboard,
        records_rows,
        elig_rows,
        sos_by_team_id,
        conf_results["champions"],
        h2h_wins_by_col,
        h2h_games_by_col,
        game_rows,
        conf_results["finalists"],
        conf_by_id=conf_by_id,
        skip_confs_with_scheduled_ccg=conf_results.get(
            "scheduled_ccg_resolved_confs", frozenset()
        ),
        scheduled_ccg=scheduled_ccg,
    )
    conference_deep = esd.build_conference_deep(
        conferences,
        conf_championship["champions_by_sim"],
        conf_championship["finalists_by_sim"],
        all_fields,
        id_to_name,
        n_sims,
        ccg_sim_count=trad_sim_count,
    )

    season_year = 2026
    if game_rows and game_rows[0].get("season_year"):
        try:
            season_year = int(game_rows[0]["season_year"])
        except ValueError:
            pass

    team_summaries = esd.build_team_summaries(
        teams, leaderboard, conferences, games, trad_sim_count, season_year, mode="in_season"
    )
    conference_summaries = esd.build_conference_summaries(
        conferences, conference_deep, trad_sim_count, season_year, mode="in_season"
    )

    brackets_summary = {
        "sim_count": n_sims,
        "r1_pairings": brackets["r1_pairings"],
        "team_summary": brackets["team_summary"],
    }
    conf_championship_summary = {
        "sim_count": conf_championship["sim_count"],
        "conferences": conf_championship["conferences"],
        "team_summary": conf_championship["team_summary"],
    }
    eligibility_slim = {"sim_count": n_sims}

    meta = {
        "season_year": season_year,
        "mode": "in_season",
        "current_week": current_week,
        "sim_count": n_sims,
        "traditional_sim_count": trad_sim_count,
        "resume_playoff_sim_count": resume_sim_count,
        "exported_at": datetime.now(timezone.utc).isoformat(),
        "sources": {k: str(v) for k, v in SOURCES.items()},
        "team_count": len(teams),
        "game_count": len(schedule),
        "fpi_sigma": IN_SEASON_FPI_SIGMA,
        "fpi_ci_method": "analytical_90",
        "app_title": "CFB Allen Ratings",
    }
    post_meta = load_postseason_week_meta(base_game_rows, season_year)
    if post_meta:
        meta.update(
            {
                k: post_meta[k]
                for k in (
                    "regular_season_final_week",
                    "playoff_week",
                    "bowls_week",
                    "week_labels",
                )
                if k in post_meta
            }
        )

    sizes = {}
    payloads = [
        ("meta.json", meta),
        ("leaderboard.json", leaderboard),
        ("rankings.json", rankings),
        ("records.json", records),
        ("teams.json", teams),
        ("eligibility.json", eligibility_slim),
        ("field_analysis.json", field_analysis),
        ("traditional_field_analysis.json", traditional_field_analysis),
        *(
            [("resume_field_analysis.json", resume_field_analysis)]
            if resume_field_analysis is not None
            else []
        ),
        ("schedule.json", schedule),
        ("conferences.json", conferences),
        ("conference_deep.json", conference_deep),
        ("games.json", games),
        ("game_slugs.json", game_slugs),
        ("brackets_summary.json", brackets_summary),
        ("conf_championship_summary.json", conf_championship_summary),
        ("team_summaries.json", team_summaries),
        ("conference_summaries.json", conference_summaries),
    ]
    for name, payload in payloads:
        sizes[name] = esd.write_json(DATA_DIR / name, payload)

    champs_by_sim = list(conf_championship["champions_by_sim"])
    finalists_by_sim = list(conf_championship["finalists_by_sim"])
    for i in range(trad_sim_count, n_sims):
        champs_by_sim.append(champs_by_sim[i - trad_sim_count])
        finalists_by_sim.append(finalists_by_sim[i - trad_sim_count])

    sim_bytes = esd.write_sim_files(
        DATA_DIR,
        n_sims,
        eligibility["fields"],
        brackets["by_sim"],
        champs_by_sim,
        finalists_by_sim,
        sim_col_names=sim_cols,
    )
    sizes["sim/*.json"] = sim_bytes

    print(f"Exported to {DATA_DIR}")
    print(f"  Teams: {len(teams)}, Sims: {n_sims}, Games: {len(schedule)}")
    print(f"  Rankings week: {current_week}")
    print(f"  Unique playoff fields: {field_analysis['unique_field_count']}")
    for name, nbytes in sizes.items():
        print(f"  {name}: {nbytes / 1024:.1f} KB")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
