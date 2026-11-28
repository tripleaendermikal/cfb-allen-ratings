#!/usr/bin/env python3
"""Conference championship odds from per-simulation in-conference standings."""

from __future__ import annotations

import csv
import random
import re
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from cfb_conf_standings import (
    build_sim_col_standings,
    infer_season_year,
    load_fbs_team_ids,
    load_sun_belt_divisions,
)
from cfb_conf_tiebreakers import select_ccg_participants
from cfb_playoff_odds import matchup_win_prob
from pac12_week13 import apply_flex_conf_stats_for_cols, is_flex_row
from cfb_conference_corrections import apply_conference_lookup_overrides
from cfb_rating.pipeline_cache import file_stamp, load_pickle, save_pickle
from cfb_rating.sim_resume import load_or_compute_resume_margins_by_sim_col

SIM_COL_PATTERN = re.compile(r"^sim_\d+$")
FBS_INDEP = "FBS Indep."
CCG_WEEK = 14
TBD_TEAM_IDS = frozenset({"-1", "-2"})


@dataclass(frozen=True)
class ScheduledCcg:
    """ESPN week-14 same-conference championship on the schedule."""

    conference: str
    game_id: str
    home_team_id: str
    away_team_id: str
    resolved: bool
    partial_known_team_id: str | None = None

    @property
    def pair(self) -> list[str] | None:
        if self.resolved:
            return [self.home_team_id, self.away_team_id]
        return None


def is_tbd_team_id(team_id: str, team_name: str = "") -> bool:
    tid = (team_id or "").strip()
    if tid in TBD_TEAM_IDS:
        return True
    return (team_name or "").strip().upper() == "TBD"


def load_scheduled_ccg_by_conference(
    games_path: Path,
    conf_by_id: dict[str, str],
) -> dict[str, ScheduledCcg]:
    """Map conference -> scheduled week-14 CCG (at most one per conference)."""
    if not games_path.is_file():
        return {}
    out: dict[str, ScheduledCcg] = {}
    with games_path.open(encoding="utf-8-sig", newline="") as handle:
        for row in csv.DictReader(handle):
            if is_flex_row(row):
                continue
            if (row.get("home_away") or "").strip() != "home":
                continue
            week = (row.get("week") or "").strip()
            if week != str(CCG_WEEK):
                continue
            home_id = (row.get("team_id") or "").strip()
            away_id = (row.get("opponent_id") or "").strip()
            if not home_id:
                continue
            home_conf = conf_by_id.get(home_id, "")
            away_conf = conf_by_id.get(away_id, "") if away_id else ""
            if not home_conf or home_conf == FBS_INDEP:
                continue
            home_tbd = is_tbd_team_id(home_id, row.get("team_name", ""))
            away_tbd = is_tbd_team_id(away_id, row.get("opponent_name", ""))
            if home_tbd and away_tbd:
                continue
            if home_tbd or away_tbd:
                known = away_id if home_tbd else home_id
                if home_conf not in out:
                    out[home_conf] = ScheduledCcg(
                        conference=home_conf,
                        game_id=(row.get("game_id") or "").strip(),
                        home_team_id=home_id,
                        away_team_id=away_id,
                        resolved=False,
                        partial_known_team_id=known,
                    )
                continue
            if away_conf != home_conf:
                continue
            if home_conf not in out:
                out[home_conf] = ScheduledCcg(
                    conference=home_conf,
                    game_id=(row.get("game_id") or "").strip(),
                    home_team_id=home_id,
                    away_team_id=away_id,
                    resolved=True,
                )
    return out


def scheduled_ccg_game_ids(scheduled: dict[str, ScheduledCcg]) -> frozenset[str]:
    return frozenset(
        s.game_id for s in scheduled.values() if (s.game_id or "").strip()
    )


def infer_conference_championship_game_ids(
    games: dict[str, dict[str, Any]],
) -> frozenset[str]:
    """Detect week-14 conference title games from exported ``games.json`` records."""
    by_conf: dict[str, str] = {}
    for g in games.values():
        if str(g.get("week") or "") != str(CCG_WEEK):
            continue
        home_id = (g.get("home_team_id") or "").strip()
        away_id = (g.get("away_team_id") or "").strip()
        home_conf = (g.get("home_conference") or "").strip()
        away_conf = (g.get("away_conference") or "").strip()
        if not home_conf or home_conf == FBS_INDEP:
            continue
        home_tbd = is_tbd_team_id(home_id, g.get("home_team_name", ""))
        away_tbd = is_tbd_team_id(away_id, g.get("away_team_name", ""))
        if home_tbd and away_tbd:
            continue
        if not home_tbd and not away_tbd:
            if home_conf != away_conf:
                continue
        elif away_tbd and not home_tbd:
            pass
        elif home_tbd and not away_tbd:
            if away_conf and away_conf != home_conf:
                continue
        gid = (g.get("game_id") or "").strip()
        if not gid:
            continue
        if home_conf not in by_conf:
            by_conf[home_conf] = gid
    return frozenset(by_conf.values())


def partial_scheduled_ccg_game_ids(scheduled: dict[str, ScheduledCcg]) -> frozenset[str]:
    return frozenset(
        s.game_id
        for s in scheduled.values()
        if not s.resolved and (s.game_id or "").strip()
    )


def is_partial_scheduled_ccg_row(
    row: dict[str, str],
    scheduled: dict[str, ScheduledCcg],
) -> bool:
    gid = (row.get("game_id") or "").strip()
    for sched in scheduled.values():
        if not sched.resolved and sched.game_id == gid:
            return True
    return False


def scheduled_ccg_resolved_conferences(scheduled: dict[str, ScheduledCcg]) -> frozenset[str]:
    return frozenset(c for c, s in scheduled.items() if s.resolved)


def champion_from_scheduled_ccg_sim(
    sched: ScheduledCcg,
    game_rows: list[dict[str, str]],
    col: str,
    *,
    rows_by_game_id: dict[str, list[dict[str, str]]] | None = None,
) -> str | None:
    """Read CCG winner for one sim column from simulated schedule rows."""
    home_row = None
    away_row = None
    candidates = (
        rows_by_game_id.get(sched.game_id, [])
        if rows_by_game_id is not None
        else game_rows
    )
    for row in candidates:
        if rows_by_game_id is None and (row.get("game_id") or "").strip() != sched.game_id:
            continue
        tid = (row.get("team_id") or "").strip()
        if tid == sched.home_team_id:
            home_row = row
        elif tid == sched.away_team_id:
            away_row = row
    if home_row is None or away_row is None:
        return None
    hres = (home_row.get(col) or "").strip()
    ares = (away_row.get(col) or "").strip()
    if hres == "1" and ares == "0":
        return sched.home_team_id
    if ares == "1" and hres == "0":
        return sched.away_team_id
    return None


def sim_columns(fieldnames: list[str]) -> list[str]:
    cols = [col for col in fieldnames if SIM_COL_PATTERN.match(col or "")]
    return sorted(cols, key=lambda c: int(c.split("_")[1]))


def sim_col_seed(sim_col: str) -> int:
    return int(sim_col.split("_")[1])


def load_conference_lookup(
    path: Path,
) -> tuple[dict[str, str], dict[str, str], dict[str, str]]:
    """Return (team_id -> conference, team_id -> team_name, team_name -> team_id)."""
    by_id: dict[str, str] = {}
    name_by_id: dict[str, str] = {}
    id_by_name: dict[str, str] = {}
    with path.open(encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f):
            tid = (row.get("team_id") or "").strip()
            name = (row.get("team_name") or "").strip()
            conf = (row.get("conference") or "").strip()
            if tid:
                by_id[tid] = conf
                if name:
                    name_by_id[tid] = name
                    id_by_name[name] = tid
    apply_conference_lookup_overrides(by_id)
    return by_id, name_by_id, id_by_name


def load_sim_fpi_by_team_id(path: Path, sim_cols: list[str]) -> dict[str, dict[str, float]]:
    """Per-sim FPI keyed by team_id."""
    sim_fpi: dict[str, dict[str, float]] = {col: {} for col in sim_cols}
    seen: set[str] = set()
    with path.open(encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        for row in reader:
            tid = (row.get("team_id") or "").strip()
            if not tid or tid == "TBD" or tid in seen:
                continue
            seen.add(tid)
            for col in sim_cols:
                raw = (row.get(col) or "").strip()
                if not raw:
                    continue
                try:
                    sim_fpi[col][tid] = float(raw)
                except ValueError:
                    pass
    return sim_fpi


def h2h_pct_among_peers(
    team_id: str,
    peer_ids: list[str],
    h2h_wins: dict[tuple[str, str], int],
    h2h_games: dict[frozenset[str], int],
) -> float:
    """Win rate vs other teams tied on conference win percentage."""
    wins = 0
    games = 0
    for peer in peer_ids:
        if peer == team_id:
            continue
        pair = frozenset((team_id, peer))
        g = h2h_games.get(pair, 0)
        if g == 0:
            continue
        games += g
        wins += h2h_wins.get((team_id, peer), 0)
    return wins / games if games > 0 else 0.0


def rank_conference_teams(
    team_ids: list[str],
    conf_win_pct: dict[str, float],
    h2h_wins: dict[tuple[str, str], int],
    h2h_games: dict[frozenset[str], int],
    fpi: dict[str, float],
) -> list[str]:
    """Sort teams by conf win %, then H2H among tied peers, then FPI."""

    def sort_key(tid: str) -> tuple[float, float, float]:
        pct = conf_win_pct[tid]
        peers = [p for p in team_ids if conf_win_pct[p] == pct]
        h2h = h2h_pct_among_peers(tid, peers, h2h_wins, h2h_games)
        return (pct, h2h, fpi.get(tid, float("-inf")))

    return sorted(team_ids, key=sort_key, reverse=True)


def build_conf_teams_by_conference(conf_by_id: dict[str, str]) -> dict[str, list[str]]:
    by_conf: dict[str, list[str]] = defaultdict(list)
    for tid, conf in conf_by_id.items():
        if conf and conf != FBS_INDEP:
            by_conf[conf].append(tid)
    return dict(by_conf)


def resolve_ccg_champion(
    finalist_a: str,
    finalist_b: str,
    fpi_a: float,
    fpi_b: float,
    rng: random.Random,
) -> str:
    """Bernoulli CCG winner from per-sim FPI on a neutral field."""
    p_a = matchup_win_prob(fpi_a, fpi_b)
    return finalist_a if rng.random() < p_a else finalist_b


def _build_conf_game_stats(
    game_rows: list[dict],
    conf_by_id: dict[str, str],
    sim_cols: list[str],
    *,
    exclude_game_ids: frozenset[str] = frozenset(),
) -> tuple[
    dict[str, dict[str, int]],
    dict[str, dict[str, int]],
    dict[str, dict[tuple[str, str], int]],
    dict[str, dict[frozenset[str], int]],
]:
    conf_games: dict[str, dict[str, int]] = {col: defaultdict(int) for col in sim_cols}
    conf_wins: dict[str, dict[str, int]] = {col: defaultdict(int) for col in sim_cols}
    h2h_wins: dict[str, dict[tuple[str, str], int]] = {
        col: defaultdict(int) for col in sim_cols
    }
    h2h_games: dict[str, dict[frozenset[str], int]] = {
        col: defaultdict(int) for col in sim_cols
    }

    for row in game_rows:
        gid = (row.get("game_id") or "").strip()
        if gid and gid in exclude_game_ids:
            continue
        tid = (row.get("team_id") or "").strip()
        oid = (row.get("opponent_id") or "").strip()
        if not tid or not oid:
            continue
        if is_tbd_team_id(tid) or is_tbd_team_id(oid):
            continue
        tconf = conf_by_id.get(tid, "")
        oconf = conf_by_id.get(oid, "")
        if not tconf or tconf != oconf or tconf == FBS_INDEP:
            continue
        pair = frozenset((tid, oid))
        directed = (tid, oid)
        for col in sim_cols:
            conf_games[col][tid] += 1
            h2h_games[col][pair] += 1
            if row.get(col) == "1":
                conf_wins[col][tid] += 1
                h2h_wins[col][directed] += 1

    return conf_games, conf_wins, h2h_wins, h2h_games


def compute_conf_results_by_sim(
    games_sim_path: Path,
    games_fpi_path: Path,
    conf_path: Path,
    *,
    main_seed: int | None = None,
) -> dict[str, Any]:
    """
    Per-simulation conference championship results.

    Returns dict with sim_cols, champions, finalists, appearances, champ_wins,
    and game_win_prob_sum (for conf_champ_game_win_pct).
    """
    conf_by_id, _, _ = load_conference_lookup(conf_path)
    conf_teams = build_conf_teams_by_conference(conf_by_id)
    scheduled_ccg = load_scheduled_ccg_by_conference(games_fpi_path, conf_by_id)
    exclude_ccg_ids = scheduled_ccg_game_ids(scheduled_ccg)
    resolved_ccg_confs = scheduled_ccg_resolved_conferences(scheduled_ccg)

    cache_key = {
        "games_sim": file_stamp(games_sim_path),
        "games_fpi": file_stamp(games_fpi_path),
        "conf": file_stamp(conf_path),
        "main_seed": main_seed,
    }
    cache_path = games_sim_path.with_name(
        games_sim_path.name + ".conf_results.pickle"
    )
    cached = load_pickle(cache_path, cache_key)
    if isinstance(cached, dict) and cached.get("champions"):
        return cached

    with games_sim_path.open(encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        sim_cols = sim_columns(reader.fieldnames or [])
        game_rows = list(reader)

    sim_fpi_by_col = load_sim_fpi_by_team_id(games_fpi_path, sim_cols)
    sim_fpi_by_team_id: dict[str, dict[str, float]] = {}
    for col in sim_cols:
        for tid, val in sim_fpi_by_col[col].items():
            sim_fpi_by_team_id.setdefault(tid, {})[col] = val

    fbs_team_ids = load_fbs_team_ids(conf_path)
    season_year = infer_season_year(game_rows)
    sun_belt_div = load_sun_belt_divisions(season_year=season_year)
    partial_ccg_ids = partial_scheduled_ccg_game_ids(scheduled_ccg)

    conf_games, conf_wins, h2h_wins, h2h_games = _build_conf_game_stats(
        game_rows,
        conf_by_id,
        sim_cols,
        exclude_game_ids=exclude_ccg_ids,
    )

    flex_rows_by_team = {
        (row.get("team_id") or "").strip(): row
        for row in game_rows
        if is_flex_row(row) and (row.get("team_id") or "").strip()
    }
    apply_flex_conf_stats_for_cols(
        sim_cols,
        flex_rows_by_team,
        conf_games,
        conf_wins,
        h2h_wins,
        h2h_games,
        main_seed=main_seed,
    )

    champions: dict[str, dict[str, str]] = {col: {} for col in sim_cols}
    finalists: dict[str, dict[str, list[str]]] = {col: {} for col in sim_cols}
    appearances: dict[str, int] = defaultdict(int)
    champ_wins: dict[str, int] = defaultdict(int)
    game_win_prob_sum: dict[str, float] = defaultdict(float)

    sorted_confs = sorted(conf_teams.keys())
    rows_by_game_id: dict[str, list[dict[str, str]]] = {}
    for row in game_rows:
        gid = (row.get("game_id") or "").strip()
        if gid:
            rows_by_game_id.setdefault(gid, []).append(row)

    all_fbs = sorted(fbs_team_ids, key=lambda t: int(t) if t.isdigit() else t)
    resume_by_col = load_or_compute_resume_margins_by_sim_col(
        games_sim_path,
        games_fpi_path,
        game_rows,
        sim_cols,
        sim_fpi_by_team_id,
        all_fbs,
        fbs_team_ids=fbs_team_ids,
    )

    for col in sim_cols:
        fpi = sim_fpi_by_col[col]
        rng = random.Random(sim_col_seed(col))
        sim_standings = build_sim_col_standings(
            col,
            game_rows,
            conf_by_id,
            conf_teams,
            dict(conf_games[col]),
            dict(conf_wins[col]),
            dict(h2h_wins[col]),
            dict(h2h_games[col]),
            partial_ccg_game_ids=partial_ccg_ids,
            sim_fpi_by_team_id=sim_fpi_by_team_id,
            fbs_team_ids=fbs_team_ids,
            sun_belt_div=sun_belt_div,
            resume_margins=resume_by_col.get(col),
        )
        for conf in sorted_confs:
            sched = scheduled_ccg.get(conf)
            if sched and sched.resolved:
                pair = sched.pair
                if not pair:
                    continue
                a, b = pair[0], pair[1]
                fpi_a = fpi.get(a)
                fpi_b = fpi.get(b)
                champion = champion_from_scheduled_ccg_sim(
                    sched,
                    game_rows,
                    col,
                    rows_by_game_id=rows_by_game_id,
                )
                if champion is None or fpi_a is None or fpi_b is None:
                    continue
                p_a = matchup_win_prob(fpi_a, fpi_b)
                finalists[col][conf] = [a, b]
                champions[col][conf] = champion
                appearances[a] += 1
                appearances[b] += 1
                champ_wins[champion] += 1
                game_win_prob_sum[a] += p_a
                game_win_prob_sum[b] += 1.0 - p_a
                continue

            members = conf_teams[conf]
            eligible = [tid for tid in members if conf_games[col].get(tid, 0) > 0]
            if len(eligible) < 2:
                continue

            partial_known = (
                sched.partial_known_team_id
                if sched and not sched.resolved
                else None
            )
            top_two = select_ccg_participants(
                conf,
                eligible,
                sim_standings,
                sun_belt_div,
                rng,
                partial_known_team_id=partial_known,
            )
            if not top_two or len(top_two) < 2:
                continue

            a, b = top_two[0], top_two[1]
            fpi_a = fpi.get(a)
            fpi_b = fpi.get(b)
            if fpi_a is None or fpi_b is None:
                continue

            p_a = matchup_win_prob(fpi_a, fpi_b)
            champion = resolve_ccg_champion(a, b, fpi_a, fpi_b, rng)

            finalists[col][conf] = [a, b]
            champions[col][conf] = champion
            appearances[a] += 1
            appearances[b] += 1
            champ_wins[champion] += 1
            game_win_prob_sum[a] += p_a
            game_win_prob_sum[b] += 1.0 - p_a

    results = {
        "sim_cols": sim_cols,
        "champions": champions,
        "finalists": finalists,
        "appearances": dict(appearances),
        "champ_wins": dict(champ_wins),
        "game_win_prob_sum": dict(game_win_prob_sum),
        "conf_by_id": conf_by_id,
        "scheduled_ccg_resolved_confs": resolved_ccg_confs,
    }
    save_pickle(cache_path, cache_key, results)
    return results


def ccg_participants_by_col(
    finalists: dict[str, dict[str, list[str]]],
    sim_cols: list[str],
) -> dict[str, set[str]]:
    """Teams that played a conference championship game in each simulation column."""
    out: dict[str, set[str]] = {col: set() for col in sim_cols}
    for col in sim_cols:
        for pair in finalists.get(col, {}).values():
            if len(pair) == 2:
                out[col].update(pair)
    return out


def apply_ccg_win_deltas_to_wins(
    wins: dict[str, dict[str, int]],
    champions: dict[str, dict[str, str]],
    finalists: dict[str, dict[str, list[str]]],
    sim_cols: list[str],
    *,
    skip_confs_with_scheduled_ccg: frozenset[str] = frozenset(),
) -> None:
    """Add one win for synthetic CCG victories (not ESPN week-14 schedule games)."""
    for col in sim_cols:
        col_finals = finalists.get(col, {})
        col_champs = champions.get(col, {})
        for conf, pair in col_finals.items():
            if conf in skip_confs_with_scheduled_ccg:
                continue
            if len(pair) != 2:
                continue
            winner = col_champs.get(conf)
            if winner and winner in pair:
                wins[winner][col] = wins[winner].get(col, 0) + 1


def compute_conf_championship_odds(
    games_sim_path: Path,
    games_fpi_path: Path,
    conf_path: Path,
) -> tuple[list[dict], int]:
    """Compute conference championship odds across all simulations."""
    conf_by_id, name_by_id, _ = load_conference_lookup(conf_path)
    results = compute_conf_results_by_sim(games_sim_path, games_fpi_path, conf_path)
    sim_cols = results["sim_cols"]
    appearances = results["appearances"]
    champ_wins = results["champ_wins"]
    game_win_prob_sum = results["game_win_prob_sum"]
    n_sims = len(sim_cols)

    all_team_ids = sorted(conf_by_id.keys(), key=lambda t: int(t) if t.isdigit() else t)
    summary: list[dict] = []
    for tid in all_team_ids:
        conf = conf_by_id.get(tid, "")
        name = name_by_id.get(tid, tid)
        apps = appearances.get(tid, 0)
        game_win_pct = (
            round(game_win_prob_sum.get(tid, 0.0) / apps * 100, 2) if apps else 0.0
        )
        summary.append(
            {
                "team_id": tid,
                "team_name": name,
                "conference": conf,
                "conf_champ_odds_pct": round(
                    champ_wins.get(tid, 0) / n_sims * 100, 2
                ),
                "conf_champ_appearances": apps,
                "conf_champ_game_win_pct": game_win_pct,
            }
        )

    summary.sort(
        key=lambda r: (-float(r["conf_champ_odds_pct"]), r["team_name"].lower())
    )
    return summary, n_sims


def write_conf_championship_odds(
    games_sim_path: Path,
    games_fpi_path: Path,
    conf_path: Path,
    output_path: Path,
) -> tuple[int, int]:
    summary, n_sims = compute_conf_championship_odds(
        games_sim_path, games_fpi_path, conf_path
    )
    fieldnames = [
        "team_id",
        "team_name",
        "conference",
        "conf_champ_odds_pct",
        "conf_champ_appearances",
        "conf_champ_game_win_pct",
    ]
    with output_path.open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(summary)

    return len(summary), n_sims
