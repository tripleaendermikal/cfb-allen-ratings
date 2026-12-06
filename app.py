"""CFB Allen Ratings — in-season rankings and projections viewer."""

from __future__ import annotations

import json
from pathlib import Path

from flask import Flask, abort, render_template, request, url_for

from cfb_matchup import (
    find_scheduled_games,
    game_matches_requested_site,
    matchup_projection_from_schedule,
    pick_game_for_site,
    project_from_ratings,
)
from cfb_power_classification import filter_rows_by_power, parse_power_filter
from cfb_rating.in_season import compute_overall_margin
from cfb_rating.playoff_worthiness_enrich import (
    enrich_week_playoff_worthiness,
    game_records_from_viewer_games,
    week_rankings_missing_playoff_worthiness,
)
from cfb_rating.team_display import team_name_school_only
from cfb_rating.viz_hub import build_viz_payload

APP_DIR = Path(__file__).resolve().parent
DATA_DIR = APP_DIR / "data"
PRESEASON_VIEWER_URL = "https://cfb-viewer.onrender.com"

FCS_CONFERENCES = {
    "Big Sky",
    "CAA",
    "FCS Indep.",
    "MEAC",
    "MVFC",
    "NEC",
    "OVC-Big South",
    "Patriot",
    "SWAC",
    "Southern",
    "Southland",
    "UAC",
}

CONFERENCE_COLORS = {
    "SEC": "#c41e3a",
    "Big Ten": "#003366",
    "Big 12": "#006747",
    "ACC": "#013ca6",
    "Pac-12": "#8c2332",
    "American": "#c8102e",
    "Mountain West": "#005eb8",
    "Sun Belt": "#f15a22",
    "MAC": "#006633",
    "CUSA": "#00a3e0",
    "WAC": "#4a2d7a",
    "Big East": "#003087",
    "FBS Indep.": "#555555",
    "Unknown": "#666666",
}


def contrasting_text(hex_color: str) -> str:
    h = hex_color.lstrip("#")
    if len(h) != 6:
        return "#ffffff"
    r, g, b = int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
    luminance = (0.299 * r + 0.587 * g + 0.114 * b) / 255
    return "#0f1419" if luminance > 0.6 else "#ffffff"


MARGIN_HIST_MIN = -50
MARGIN_HIST_MAX = 50
MARGIN_HIST_STEP = 5


def _avg_playoff_metric(traditional: object, resume: object) -> float | None:
    values: list[float] = []
    if traditional is not None:
        values.append(float(traditional))
    if resume is not None:
        values.append(float(resume))
    if not values:
        return None
    return round(sum(values) / len(values), 2)


def _leaderboard_playoff_pct(row: dict, ranking_mode: str) -> float | None:
    if ranking_mode in ("resume", "forecast_resume"):
        val = row.get("resume_playoff_eligibility_pct")
        return float(val) if val is not None else None
    if ranking_mode == "overall":
        return _avg_playoff_metric(
            row.get("eligibility_pct"), row.get("resume_playoff_eligibility_pct")
        )
    val = row.get("eligibility_pct")
    return float(val) if val is not None else None


def _leaderboard_title_pct(row: dict, ranking_mode: str) -> float | None:
    if ranking_mode in ("resume", "forecast_resume"):
        val = row.get("resume_title_odds_pct")
        return float(val) if val is not None else None
    if ranking_mode == "overall":
        return _avg_playoff_metric(
            row.get("title_odds_pct"), row.get("resume_title_odds_pct")
        )
    val = row.get("title_odds_pct")
    return float(val) if val is not None else None


def resolve_overall_margin(rank_row: dict, lb_row: dict) -> float | None:
    """Return overall margin, computing from components when export data is stale."""
    for source in (rank_row, lb_row):
        existing = source.get("overall_margin")
        if existing is not None:
            return float(existing)
    preseason = rank_row.get("preseason_margin") or lb_row.get("preseason_margin")
    some_preseason = rank_row.get("some_preseason_margin")
    if some_preseason is None:
        some_preseason = lb_row.get("some_preseason_margin")
    if some_preseason is None:
        some_preseason = rank_row.get("opp_adj_margin")
    if some_preseason is None:
        some_preseason = lb_row.get("opp_adj_margin")
    algorithm = rank_row.get("algorithm_margin")
    if algorithm is None:
        algorithm = lb_row.get("algorithm_margin")
    games = rank_row.get("fbs_games_played")
    if games is None:
        games = lb_row.get("fbs_games_played", 0)
    if preseason is None and some_preseason is None and algorithm is None:
        return None
    return compute_overall_margin(
        preseason,
        some_preseason or 0.0,
        algorithm or 0.0,
        int(games or 0),
    )


def margin_chart_data(game: dict) -> tuple[list[str], list[int]]:
    labels = [str(x) for x in range(MARGIN_HIST_MIN, MARGIN_HIST_MAX, MARGIN_HIST_STEP)]
    hist = game.get("margin_histogram", {})
    return labels, [hist.get(label, 0) for label in labels]


def build_team_theme(team: dict, conference: str) -> dict:
    primary = team.get("primary_color") or CONFERENCE_COLORS.get(conference, "#555555")
    alternate = team.get("alternate_color") or primary
    return {
        "primary": primary,
        "alternate": alternate,
        "logo_url": team.get("logo_url"),
        "on_primary": contrasting_text(primary),
    }


def enrich_conference_teams(conf: dict, store: "DataStore") -> list[dict]:
    ccg = store.conf_championship_summary.get("team_summary", {})
    enriched = []
    for t in conf["teams"]:
        tid = t["team_id"]
        lb = store.lb_by_id.get(tid, {})
        ccg_t = ccg.get(tid, {})
        wins = ccg_t.get("ccg_wins", 0)
        display_playoff = _leaderboard_playoff_pct(lb, "overall") if lb else None
        display_title = _leaderboard_title_pct(lb, "overall") if lb else None
        row = dict(t)
        row["ccg_wins"] = wins
        row["playoff_appearances"] = lb.get("playoff_appearances", t.get("playoff_appearances", 0))
        row["playoff_field_pct"] = (
            display_playoff
            if display_playoff is not None
            else float(t.get("eligibility_pct") or 0)
        )
        row["title_odds_pct"] = (
            display_title
            if display_title is not None
            else float(t.get("title_odds_pct") or 0)
        )
        row["baseline_fpi"] = lb.get("baseline_fpi")
        row["fpi_ci_low"] = lb.get("fpi_ci_low")
        row["fpi_ci_high"] = lb.get("fpi_ci_high")
        row["sos"] = lb.get("sos") or t.get("sos")
        enriched.append(row)
    return enriched


def prepare_conference(conf: dict, store: "DataStore") -> dict:
    """Conference row with per-team odds aligned to overall leaderboard."""
    prepared = dict(conf)
    teams = enrich_conference_teams(prepared, store)
    deep = store.conference_deep.get(prepared["conference"], {})
    champ_pct = {
        row["team_id"]: float(row["pct"])
        for row in (deep.get("champion_chart") or [])
        if row.get("team_id") is not None
    }
    finalist_counts = {
        row["team_id"]: int(row["count"])
        for row in (deep.get("finalist_chart") or [])
        if row.get("team_id") is not None
    }
    for t in teams:
        tid = t.get("team_id")
        if tid in champ_pct:
            t["conf_champ_odds_pct"] = champ_pct[tid]
        if tid in finalist_counts:
            t["conf_champ_appearances"] = finalist_counts[tid]
    prepared["teams"] = teams
    prepared["total_title_odds_pct"] = round(
        sum(float(t.get("title_odds_pct") or 0) for t in teams),
        2,
    )
    if prepared.get("avg_teams_in_field") is None:
        deep = store.conference_deep.get(prepared["conference"], {})
        hist = deep.get("playoff_teams_per_sim") or {}
        n_sims = store.season_sim_count
        if hist and n_sims:
            total = sum(int(k) * int(v) for k, v in hist.items())
            prepared["avg_teams_in_field"] = round(total / n_sims, 2)
    return prepared


def build_conf_sim_snapshot(store: "DataStore", conf: dict, sim_index: int) -> dict:
    conf_name = conf["conference"]
    team_ids = {t["team_id"] for t in conf["teams"]}
    data = store.sim_data_at(sim_index)
    if not data:
        return {}
    champ_id = (data.get("conf_champions") or {}).get(conf_name)
    finalist_ids = (data.get("conf_finalists") or {}).get(conf_name, [])
    seeds = (data.get("bracket") or {}).get("seeds", [])
    seed_by_id = {s["team_id"]: s for s in seeds}
    playoff_teams = []
    for tid in data.get("field", []):
        if tid not in team_ids:
            continue
        seed_row = seed_by_id.get(tid, {})
        playoff_teams.append(
            {
                "team_id": tid,
                "team_name": store.team_name(tid),
                "seed": seed_row.get("seed"),
                "fpi": seed_row.get("fpi"),
            }
        )
    playoff_teams.sort(key=lambda r: (r["seed"] is None, r.get("seed") or 99))
    return {
        "champion": {
            "team_id": champ_id,
            "team_name": store.team_name(champ_id) if champ_id else None,
        }
        if champ_id
        else None,
        "finalists": [
            {"team_id": tid, "team_name": store.team_name(tid)} for tid in finalist_ids
        ],
        "playoff_teams": playoff_teams,
    }


def conf_marquee_note(home_win_pct: float) -> str:
    swing = abs(home_win_pct - 50)
    if swing <= 3:
        return "A true coin flip in league play."
    if swing <= 8:
        return "A tight conference game with title-race implications."
    if home_win_pct >= 65 or home_win_pct <= 35:
        return "A likely mismatch — upset here would reshape the standings."
    return "A key conference matchup in the model."


MARQUEE_MAX_APPEARANCES_PER_TEAM = 4
FBS_INDEPENDENT_CONF = "FBS Indep."


def _marquee_game_row(g: dict) -> dict:
    home_wp = float(g.get("home_win_pct") or 0)
    week = g.get("week")
    return {
        "game_id": g.get("game_id", ""),
        "label": f"Week {week}" if week is not None else "",
        "matchup": f"{g['away_team_name']} at {g['home_team_name']}",
        "home_win_pct": home_wp,
        "note": conf_marquee_note(home_wp),
    }


def conf_marquee_games(store: "DataStore", conf_name: str, limit: int = 10) -> list[dict]:
    """Top intra-conference games by team prestige and win-probability swing."""
    rows: list[tuple[float, float, dict]] = []
    for g in store.games.values():
        if not g.get("is_conference_game"):
            continue
        if g.get("home_conference") != conf_name or g.get("away_conference") != conf_name:
            continue
        hid = g.get("home_team_id", "")
        aid = g.get("away_team_id", "")
        prestige = float(store.lb_by_id.get(hid, {}).get("title_odds_pct") or 0) + float(
            store.lb_by_id.get(aid, {}).get("title_odds_pct") or 0
        )
        home_wp = float(g.get("home_win_pct") or 50)
        rows.append((prestige, abs(home_wp - 50), g))

    rows.sort(key=lambda x: (-x[0], x[1]))

    if conf_name == FBS_INDEPENDENT_CONF:
        return [_marquee_game_row(g) for _prestige, _swing, g in rows[:limit]]

    team_counts: dict[str, int] = {}
    marquee: list[dict] = []
    for _prestige, _swing, g in rows:
        if len(marquee) >= limit:
            break
        hid = g.get("home_team_id", "")
        aid = g.get("away_team_id", "")
        if team_counts.get(hid, 0) >= MARQUEE_MAX_APPEARANCES_PER_TEAM:
            continue
        if team_counts.get(aid, 0) >= MARQUEE_MAX_APPEARANCES_PER_TEAM:
            continue
        team_counts[hid] = team_counts.get(hid, 0) + 1
        team_counts[aid] = team_counts.get(aid, 0) + 1
        marquee.append(_marquee_game_row(g))
    return marquee


def conference_avg_sos_rank(store: "DataStore", conf_name: str) -> tuple[int, int] | None:
    """Return (rank, total) for conference avg SOS; rank 1 = toughest schedules."""
    ranked: list[tuple[str, float]] = []
    for c in store.conferences:
        name = c["conference"]
        avg_sos = store.conference_deep.get(name, {}).get("avg_sos")
        if avg_sos is not None:
            ranked.append((name, float(avg_sos)))
    if not ranked:
        return None
    ranked.sort(key=lambda x: -x[1])
    for i, (name, _) in enumerate(ranked, start=1):
        if name == conf_name:
            return i, len(ranked)
    return None


def conference_avg_overall_rank(store: "DataStore", conf_name: str) -> tuple[int, int] | None:
    """Return (rank, total) for conference avg Overall; rank 1 = highest."""
    ranked: list[tuple[str, float]] = []
    for c in store.conferences:
        name = c["conference"]
        avg_overall = c.get("avg_overall")
        if avg_overall is not None:
            ranked.append((name, float(avg_overall)))
    if not ranked:
        return None
    ranked.sort(key=lambda x: -x[1])
    for i, (name, _) in enumerate(ranked, start=1):
        if name == conf_name:
            return i, len(ranked)
    return None


class DataStore:
    def __init__(self, data_dir: Path) -> None:
        self._data_dir = data_dir
        self._sim_cache: dict[int, dict] = {}

        self.meta = self._load(data_dir / "meta.json")
        self.leaderboard = self._load(data_dir / "leaderboard.json")
        self.rankings = self._load_optional(data_dir / "rankings.json") or {
            "current_week": 0,
            "weeks": [],
            "by_week": {},
        }
        self.records = self._load_optional(data_dir / "records.json") or {}
        self.teams = self._load(data_dir / "teams.json")
        self.eligibility = self._load(data_dir / "eligibility.json")
        self.field_analysis = self._load(data_dir / "field_analysis.json")
        self.conferences = [
            c for c in self._load(data_dir / "conferences.json")
            if is_fbs_conference(c.get("conference", ""))
        ]

        self._schedule: list[dict] | None = None
        self._games: dict | None = None
        self._last_year: dict | None = None
        self._brackets_summary: dict | None = None
        self._conf_championship_summary: dict | None = None
        self._conference_deep: dict | None = None
        self._team_summaries: dict | None = None
        self._conference_summaries: dict | None = None
        self._season_summary: dict | None = None
        self._legacy_brackets: dict | None = None
        self._legacy_conf_championship: dict | None = None
        self._legacy_eligibility_fields: list | None = None
        self._previous_years: dict | None = None
        self._ccg_game_ids: frozenset[str] | None = None
        self._pw_enriched_weeks: set[int] = set()

        self.teams_by_id = {t["team_id"]: t for t in self.teams}
        self._fbs_team_ids = frozenset(
            t["team_id"] for t in self.teams if is_fbs_team(t)
        )
        slug_data = self._load_optional(data_dir / "game_slugs.json") or {}
        self.slug_to_id = slug_data.get("slug_to_id", {})
        self.id_to_slug = slug_data.get("id_to_slug", {})
        self.fbs_leaderboard = [
            r for r in self.leaderboard if is_fbs_conference(r.get("conference", ""))
        ]
        for row in self.leaderboard:
            tid = row.get("team_id")
            if tid and tid in self.teams_by_id:
                row["avg_wins"] = self.teams_by_id[tid]["avg_wins"]
        self.lb_by_id = {r["team_id"]: r for r in self.leaderboard}
        self.fbs_teams = sorted(
            [t for t in self.teams if is_fbs_team(t)],
            key=lambda t: t["team_name"].lower(),
        )
        self.conference_names = sorted(
            {r["conference"] for r in self.leaderboard if is_fbs_conference(r.get("conference", ""))}
        )

    def _ensure_playoff_worthiness_week(self, week: int) -> None:
        if week in self._pw_enriched_weeks:
            return
        entries = self.rankings.get("by_week", {}).get(str(week), [])
        if not entries:
            self._pw_enriched_weeks.add(week)
            return
        if not week_rankings_missing_playoff_worthiness(entries):
            self._pw_enriched_weeks.add(week)
            return
        week_games = game_records_from_viewer_games(
            self.games, self._fbs_team_ids, week
        )
        if enrich_week_playoff_worthiness(entries, week_games):
            self._pw_enriched_weeks.add(week)

    def rankings_for_week(self, week: int) -> dict[str, dict]:
        self._ensure_playoff_worthiness_week(week)
        return {
            row["team_id"]: row
            for row in self.rankings.get("by_week", {}).get(str(week), [])
        }

    def leaderboard_for_week(
        self, week: int, ranking_mode: str = "overall"
    ) -> list[dict]:
        rank_map = self.rankings_for_week(week)
        rows: list[dict] = []
        for lb_row in self.leaderboard:
            tid = lb_row.get("team_id")
            if not tid or not is_fbs_conference(lb_row.get("conference", "")):
                continue
            row = dict(lb_row)
            rank_row = rank_map.get(tid, {})

            def _margin(key: str):
                val = rank_row.get(key)
                if val is not None:
                    return val
                return lb_row.get(key)

            row["rank"] = rank_row.get("rank")
            row["blended_margin"] = _margin("blended_margin")
            row["algorithm_margin"] = _margin("algorithm_margin")
            row["some_preseason_margin"] = _margin("some_preseason_margin")
            if row["some_preseason_margin"] is None:
                row["some_preseason_margin"] = _margin("opp_adj_margin")
            row["overall_margin"] = resolve_overall_margin(rank_row, lb_row)
            row["resume_margin"] = rank_row.get("resume_margin")
            if row["resume_margin"] is None:
                row["resume_margin"] = lb_row.get("resume_margin")
            row["forecast_resume_margin"] = rank_row.get("forecast_resume_margin")
            if row["forecast_resume_margin"] is None:
                row["forecast_resume_margin"] = lb_row.get("forecast_resume_margin")
            row["playoff_worthiness_resume_margin"] = rank_row.get(
                "playoff_worthiness_resume_margin"
            )
            if row["playoff_worthiness_resume_margin"] is None:
                row["playoff_worthiness_resume_margin"] = lb_row.get(
                    "playoff_worthiness_resume_margin"
                )
            row["playoff_worthiness_rank"] = rank_row.get("playoff_worthiness_rank")
            if row["playoff_worthiness_rank"] is None:
                row["playoff_worthiness_rank"] = lb_row.get("playoff_worthiness_rank")
            row["rank_delta"] = rank_row.get("rank_delta", lb_row.get("rank_delta", 0))
            row["fbs_games_played"] = rank_row.get(
                "fbs_games_played", lb_row.get("fbs_games_played", 0)
            )
            rec = self.records.get(tid, {})
            if rec:
                row["wins"] = rec.get("wins", 0)
                row["losses"] = rec.get("losses", 0)
                row["record"] = f"{row['wins']}-{row['losses']}"
            elif row.get("record"):
                pass
            else:
                row["wins"] = 0
                row["losses"] = 0
                row["record"] = "0-0"
            if row.get("avg_wins") is not None:
                row["forecasted_wins"] = round(float(row["avg_wins"]), 2)
            row["resume_playoff_eligibility_pct"] = lb_row.get(
                "resume_playoff_eligibility_pct"
            )
            row["resume_title_odds_pct"] = lb_row.get("resume_title_odds_pct")
            row["display_playoff_pct"] = _leaderboard_playoff_pct(row, ranking_mode)
            row["display_title_pct"] = _leaderboard_title_pct(row, ranking_mode)
            if row.get("sos") is None:
                row["sos"] = self.teams_by_id.get(tid, {}).get("sos")
            rows.append(row)

        if ranking_mode == "algorithm":
            rows.sort(
                key=lambda r: (
                    r.get("algorithm_margin") is None,
                    -(r.get("algorithm_margin") or -999),
                    r.get("team_name", "").lower(),
                )
            )
        elif ranking_mode == "resume":
            rows.sort(
                key=lambda r: (
                    r.get("resume_margin") is None,
                    -(r.get("resume_margin") or -999),
                    r.get("team_name", "").lower(),
                )
            )
        elif ranking_mode == "forecast_resume":
            rows.sort(
                key=lambda r: (
                    r.get("forecast_resume_margin") is None,
                    -(r.get("forecast_resume_margin") or -999),
                    r.get("team_name", "").lower(),
                )
            )
        elif ranking_mode == "playoff_worthiness":
            rows.sort(
                key=lambda r: (
                    r.get("playoff_worthiness_resume_margin") is None,
                    -(r.get("playoff_worthiness_resume_margin") or -999),
                    -(r.get("resume_margin") or -999),
                    -(r.get("overall_margin") or -999),
                    r.get("team_name", "").lower(),
                )
            )
        elif ranking_mode == "blended":
            rows.sort(
                key=lambda r: (
                    r.get("blended_margin") is None,
                    -(r.get("blended_margin") or -999),
                    r.get("team_name", "").lower(),
                )
            )
        else:
            rows.sort(
                key=lambda r: (
                    r.get("overall_margin") is None,
                    -(r.get("overall_margin") or -999),
                    r.get("team_name", "").lower(),
                )
            )
        for idx, row in enumerate(rows, start=1):
            row["display_rank"] = idx
        return rows

    def team_row_for_week(self, team_id: str, week: int | None = None) -> dict:
        """Leaderboard row for one team, merged with weekly rankings for display."""
        if week is None:
            default_week = self.meta.get("current_week") or (
                self.ranking_weeks[-1] if self.ranking_weeks else 0
            )
            week = int(default_week)
        for row in self.leaderboard_for_week(week, ranking_mode="overall"):
            if row.get("team_id") == team_id:
                return row
        return dict(self.lb_by_id.get(team_id, {}))

    def overall_rank_by_team_id(self, week: int | None = None) -> dict[str, int]:
        """Overall leaderboard rank (1-based) keyed by team_id for one week."""
        if week is None:
            default_week = self.meta.get("current_week") or (
                self.ranking_weeks[-1] if self.ranking_weeks else 0
            )
            week = int(default_week)
        return {
            row["team_id"]: row["display_rank"]
            for row in self.leaderboard_for_week(week, ranking_mode="overall")
            if row.get("team_id") and row.get("display_rank")
        }

    @property
    def ccg_game_ids(self) -> frozenset[str]:
        if self._ccg_game_ids is None:
            from cfb_conf_championship import infer_conference_championship_game_ids

            explicit = frozenset(
                (g.get("game_id") or "")
                for g in self.games.values()
                if g.get("is_conference_championship") and (g.get("game_id") or "")
            )
            self._ccg_game_ids = explicit | infer_conference_championship_game_ids(
                self.games
            )
        return self._ccg_game_ids

    @property
    def ranking_weeks(self) -> list[int]:
        weeks = self.rankings.get("weeks") or []
        return sorted(int(w) for w in weeks)

    @property
    def sim_count(self) -> int:
        return self.eligibility.get("sim_count", self.meta.get("sim_count", 1000))

    @property
    def season_sim_count(self) -> int:
        """Monte Carlo count for season wins, game margins, and schedule win % (traditional sims)."""
        meta = self.meta or {}
        trad = meta.get("traditional_sim_count")
        if trad is not None:
            return int(trad)
        return int(meta.get("sim_count", 1000))

    @property
    def has_sim_files(self) -> bool:
        return (self._data_dir / "sim" / "0001.json").is_file()

    @staticmethod
    def _load(path: Path):
        with path.open(encoding="utf-8") as f:
            return json.load(f)

    def _load_optional(self, path: Path) -> dict | list | None:
        if not path.is_file():
            return None
        return self._load(path)

    @property
    def schedule(self) -> list[dict]:
        if self._schedule is None:
            raw = self._load(self._data_dir / "schedule.json")
            self._schedule = self._dedupe_schedule(raw)
        return self._schedule

    @property
    def games(self) -> dict:
        if self._games is None:
            data = self._load_optional(self._data_dir / "games.json")
            self._games = data if isinstance(data, dict) else {}
        return self._games

    @property
    def last_year(self) -> dict:
        if self._last_year is None:
            data = self._load_optional(self._data_dir / "last_year.json")
            self._last_year = data if isinstance(data, dict) else {}
        return self._last_year

    @property
    def previous_years(self) -> dict:
        if self._previous_years is None:
            data = self._load_optional(self._data_dir / "previous_years.json")
            self._previous_years = data if isinstance(data, dict) else {"seasons": {}}
        return self._previous_years

    def available_prior_seasons(self) -> list[int]:
        seasons = self.previous_years.get("seasons") or {}
        out: list[int] = []
        for key in seasons:
            try:
                out.append(int(key))
            except ValueError:
                continue
        return sorted(out)

    def prior_season_payload(self, season_year: int) -> dict:
        return (self.previous_years.get("seasons") or {}).get(str(season_year)) or {}

    def prior_season_weeks(self, season_year: int) -> list[int]:
        payload = self.prior_season_payload(season_year)
        weeks = payload.get("weeks") or []
        return sorted(int(w) for w in weeks)

    def prior_season_week_labels(self, season_year: int) -> dict[str, str]:
        payload = self.prior_season_payload(season_year)
        labels = payload.get("week_labels")
        if isinstance(labels, dict):
            return {str(k): str(v) for k, v in labels.items()}
        post = payload.get("postseason_week")
        if post is not None:
            return {str(int(post)): "Postseason"}
        return {}

    def prior_season_week_display(self, season_year: int, week: int) -> str:
        labels = self.prior_season_week_labels(season_year)
        return labels.get(str(week), f"Week {week}")

    def week_labels(self) -> dict[str, str]:
        labels = self.meta.get("week_labels")
        if isinstance(labels, dict):
            return {str(k): str(v) for k, v in labels.items()}
        return {}

    def week_display(self, week: int | str | None) -> str:
        if week is None:
            return ""
        key = str(week)
        return self.week_labels().get(key, f"Week {key}")

    def prior_conference_names(self, season_year: int, week: int) -> list[str]:
        rows = (self.prior_season_payload(season_year).get("by_week") or {}).get(
            str(week), []
        )
        names = {
            r.get("conference", "")
            for r in rows
            if is_fbs_conference(r.get("conference", ""))
        }
        return sorted(names)

    def previous_season_rows(
        self,
        season_year: int,
        week: int,
        ranking_mode: str = "overall",
    ) -> list[dict]:
        payload = self.prior_season_payload(season_year)
        by_week = payload.get("by_week") or {}
        raw_rows = list(by_week.get(str(week)) or [])
        sos_by_team = payload.get("sos_by_team") or {}
        rows: list[dict] = []
        for row in raw_rows:
            if not is_fbs_conference(row.get("conference", "")):
                continue
            enriched = dict(row)
            tid = enriched.get("team_id")
            if enriched.get("sos") is None and tid and tid in sos_by_team:
                enriched["sos"] = sos_by_team[tid]
            rows.append(enriched)

        if ranking_mode == "resume":
            rows.sort(
                key=lambda r: (
                    r.get("resume_margin") is None,
                    -(r.get("resume_margin") or -999),
                    (r.get("team_name") or "").lower(),
                )
            )
        else:
            rows.sort(
                key=lambda r: (
                    r.get("overall_margin") is None,
                    -(r.get("overall_margin") or -999),
                    (r.get("team_name") or "").lower(),
                )
            )
        for idx, row in enumerate(rows, start=1):
            row["display_rank"] = idx
        return rows

    @property
    def brackets_summary(self) -> dict:
        if self._brackets_summary is None:
            data = self._load_optional(self._data_dir / "brackets_summary.json")
            if data:
                self._brackets_summary = data
            else:
                self._brackets_summary = self._legacy_brackets_data()
        return self._brackets_summary

    @property
    def conf_championship_summary(self) -> dict:
        if self._conf_championship_summary is None:
            data = self._load_optional(self._data_dir / "conf_championship_summary.json")
            if data:
                self._conf_championship_summary = data
            else:
                self._conf_championship_summary = self._legacy_conf_championship_data()
        return self._conf_championship_summary

    @property
    def conference_deep(self) -> dict:
        if self._conference_deep is None:
            data = self._load_optional(self._data_dir / "conference_deep.json")
            self._conference_deep = data if isinstance(data, dict) else {}
        return self._conference_deep

    @property
    def team_summaries(self) -> dict:
        if self._team_summaries is None:
            data = self._load_optional(self._data_dir / "team_summaries.json")
            self._team_summaries = data if isinstance(data, dict) else {}
        return self._team_summaries

    @property
    def conference_summaries(self) -> dict:
        if self._conference_summaries is None:
            data = self._load_optional(self._data_dir / "conference_summaries.json")
            self._conference_summaries = data if isinstance(data, dict) else {}
        return self._conference_summaries

    @property
    def season_summary(self) -> dict:
        if self._season_summary is None:
            data = self._load_optional(self._data_dir / "season_summary.json")
            self._season_summary = data if isinstance(data, dict) else {}
        return self._season_summary

    def _legacy_brackets_data(self) -> dict:
        if self._legacy_brackets is None:
            data = self._load_optional(self._data_dir / "brackets.json")
            self._legacy_brackets = data if isinstance(data, dict) else {}
        full = self._legacy_brackets
        return {
            "sim_count": full.get("sim_count", self.sim_count),
            "r1_pairings": full.get("r1_pairings", [[5, 12], [6, 11], [7, 10], [8, 9]]),
            "team_summary": full.get("team_summary", {}),
            "by_sim": full.get("by_sim", []),
        }

    def _legacy_conf_championship_data(self) -> dict:
        if self._legacy_conf_championship is None:
            data = self._load_optional(self._data_dir / "conf_championship.json")
            self._legacy_conf_championship = data if isinstance(data, dict) else {}
        full = self._legacy_conf_championship
        return {
            "sim_count": full.get("sim_count", self.sim_count),
            "conferences": full.get("conferences", []),
            "team_summary": full.get("team_summary", {}),
            "champions_by_sim": full.get("champions_by_sim", []),
            "finalists_by_sim": full.get("finalists_by_sim", []),
        }

    def _legacy_eligibility_fields(self) -> list:
        if self._legacy_eligibility_fields is None:
            elig_path = self._data_dir / "eligibility.json"
            if elig_path.is_file():
                data = self._load(elig_path)
                self._legacy_eligibility_fields = data.get("fields", [])
            else:
                self._legacy_eligibility_fields = []
        return self._legacy_eligibility_fields

    @staticmethod
    def _dedupe_schedule(schedule: list[dict]) -> list[dict]:
        by_game: dict[str, dict] = {}
        for row in schedule:
            gid = row.get("game_id", "")
            if not gid:
                continue
            existing = by_game.get(gid)
            if existing is None or row.get("home_away") == "home":
                by_game[gid] = row
        return sorted(
            by_game.values(),
            key=lambda g: (g.get("game_date", ""), g.get("week") or 0, g.get("game_id", "")),
        )

    def sim_data_at(self, sim_index: int) -> dict | None:
        """0-based sim index."""
        if sim_index in self._sim_cache:
            return self._sim_cache[sim_index]

        if self.has_sim_files:
            path = self._data_dir / "sim" / f"{sim_index + 1:04d}.json"
            if path.is_file():
                data = self._load(path)
                self._sim_cache[sim_index] = data
                return data
            return None

        legacy_brackets = self.brackets_summary.get("by_sim", [])
        legacy_champs = self.conf_championship_summary.get("champions_by_sim", [])
        legacy_finalists = self.conf_championship_summary.get("finalists_by_sim", [])
        fields = self._legacy_eligibility_fields()
        if sim_index < 0 or sim_index >= self.sim_count:
            return None
        data = {
            "field": fields[sim_index] if sim_index < len(fields) else [],
            "bracket": legacy_brackets[sim_index] if sim_index < len(legacy_brackets) else {},
            "conf_champions": legacy_champs[sim_index] if sim_index < len(legacy_champs) else {},
            "conf_finalists": legacy_finalists[sim_index] if sim_index < len(legacy_finalists) else {},
        }
        self._sim_cache[sim_index] = data
        return data

    def team_name(self, team_id: str) -> str:
        t = self.teams_by_id.get(str(team_id))
        if t:
            return t["team_name"]
        lb = self.lb_by_id.get(str(team_id))
        if lb:
            return lb["team_name"]
        return str(team_id)

    def conference_for(self, team_id: str) -> str:
        t = self.teams_by_id.get(str(team_id))
        return (t or {}).get("conference", "")

    def field_at(self, sim_index: int) -> list[str] | None:
        data = self.sim_data_at(sim_index)
        if data:
            return data.get("field")
        return None

    def game_at(self, game_key: str) -> dict | None:
        key = str(game_key)
        if key in self.games:
            return self.games[key]
        game_id = self.slug_to_id.get(key)
        if game_id:
            return self.games.get(game_id)
        return None

    def game_url_key(self, game_id: str) -> str:
        return self.id_to_slug.get(str(game_id), str(game_id))

    def team_schedule(
        self,
        team_id: str,
        *,
        opponent_ranks: dict[str, int] | None = None,
    ) -> list[dict]:
        """This team's games with win odds and home/away from their perspective."""
        tid = str(team_id)
        ccg_ids = self.ccg_game_ids
        rows: list[dict] = []
        for g in self.games.values():
            gid = g.get("game_id", "")
            is_ccg = bool(g.get("is_conference_championship")) or gid in ccg_ids
            neutral = g.get("neutral_site", False)
            home_wp = g.get("home_win_pct")
            margin = g.get("avg_margin")
            if g.get("home_team_id") == tid:
                opp_id = g.get("away_team_id", "")
                rows.append(
                    {
                        "game_id": gid,
                        "game_date": g.get("game_date", ""),
                        "week": g.get("week"),
                        "opponent_id": opp_id,
                        "opponent_name": g.get("away_team_name", ""),
                        "opponent_rank": (opponent_ranks or {}).get(str(opp_id)),
                        "win_pct": home_wp,
                        "avg_margin": margin,
                        "home_away": "neutral" if neutral else "home",
                        "is_conference_game": g.get("is_conference_game", False),
                        "is_conference_championship": is_ccg,
                        "completed": g.get("completed", False),
                        "team_score": g.get("home_score"),
                        "opponent_score": g.get("away_score"),
                    }
                )
            elif g.get("away_team_id") == tid:
                away_wp = round(100 - float(home_wp), 2) if home_wp is not None else None
                away_margin = round(-float(margin), 3) if margin is not None else None
                opp_id = g.get("home_team_id", "")
                rows.append(
                    {
                        "game_id": gid,
                        "game_date": g.get("game_date", ""),
                        "week": g.get("week"),
                        "opponent_id": opp_id,
                        "opponent_name": g.get("home_team_name", ""),
                        "opponent_rank": (opponent_ranks or {}).get(str(opp_id)),
                        "win_pct": away_wp,
                        "avg_margin": away_margin,
                        "home_away": "neutral" if neutral else "away",
                        "is_conference_game": g.get("is_conference_game", False),
                        "is_conference_championship": is_ccg,
                        "completed": g.get("completed", False),
                        "team_score": g.get("away_score"),
                        "opponent_score": g.get("home_score"),
                    }
                )
        return sorted(
            rows,
            key=lambda r: (r.get("game_date", ""), r.get("week") or 0, r.get("game_id", "")),
        )

    def conf_champs_at(self, sim_index: int) -> dict[str, dict] | None:
        data = self.sim_data_at(sim_index)
        if not data:
            return None
        row = data.get("conf_champions", {})
        return {
            conf: {
                "team_id": tid,
                "team_name": self.team_name(tid),
            }
            for conf, tid in row.items()
        }

    def bracket_at(self, sim_index: int) -> dict | None:
        data = self.sim_data_at(sim_index)
        if not data:
            return None
        bracket = data.get("bracket")
        return bracket if bracket else None


def is_fbs_conference(conf: str) -> bool:
    return bool(conf) and conf not in FCS_CONFERENCES and conf != "Unknown"


def is_fbs_team(team: dict) -> bool:
    return is_fbs_conference(team.get("conference", ""))


def win_distribution_stats(histogram: dict) -> tuple[int, float]:
    counts = [int(histogram.get(str(w), 0) or 0) for w in range(13)]
    total = sum(counts)
    if total <= 0:
        return 0, 0.0
    cumulative = 0
    median = 0
    half = total / 2
    for w, c in enumerate(counts):
        cumulative += c
        if cumulative >= half:
            median = w
            break
    bowl = sum(counts[6:])
    return median, round(bowl / total * 100, 1)


def team_logo_and_name(store: "DataStore", team_id: str) -> tuple[str, str]:
    team = store.teams_by_id.get(str(team_id), {})
    lb = store.lb_by_id.get(str(team_id), {})
    name = team.get("team_name") or lb.get("team_name", team_id)
    logo = team.get("logo_url") or ""
    return name, logo


def enrich_team_ref(store: "DataStore", ref: dict) -> dict:
    tid = str(ref.get("team_id", ""))
    team = store.teams_by_id.get(tid, {})
    name, logo = team_logo_and_name(store, tid)
    out = dict(ref)
    out["team_name"] = name
    out["logo_url"] = logo
    out["primary_color"] = team.get("primary_color") or "#4a9eff"
    return out


def enrich_season_summary(store: "DataStore", raw: dict) -> dict:
    """Attach team names and logo URLs from teams.json at render time."""
    if not raw:
        return {}

    hero = []
    for tid in raw.get("hero_team_ids", []):
        name, logo = team_logo_and_name(store, tid)
        hero.append({"team_id": str(tid), "team_name": name, "logo_url": logo})

    sections = []
    for section in raw.get("sections", []):
        sec = dict(section)
        if sec.get("featured_teams"):
            sec["featured_teams"] = [enrich_team_ref(store, t) for t in sec["featured_teams"]]
        chart = sec.get("chart")
        if chart and chart.get("items"):
            sec["chart"] = {
                **chart,
                "items": [enrich_team_ref(store, item) for item in chart["items"]],
            }
        sections.append(sec)

    spotlights = []
    for spot in raw.get("conference_spotlights", []):
        s = dict(spot)
        fav_id = s.get("favorite_team_id")
        if fav_id:
            name, logo = team_logo_and_name(store, fav_id)
            s["favorite_logo_url"] = logo
            if not s.get("favorite_name"):
                s["favorite_name"] = name
        spotlights.append(s)

    marquee = []
    for mg in raw.get("marquee_games", []):
        m = dict(mg)
        g = store.games.get(str(m.get("game_id", "")))
        if g:
            m["matchup"] = f"{g['away_team_name']} at {g['home_team_name']}"
            m["home_win_pct"] = g.get("home_win_pct")
        marquee.append(m)

    return {
        **raw,
        "hero_teams": hero,
        "sections": sections,
        "conference_spotlights": spotlights,
        "marquee_games": marquee,
    }


def create_app() -> Flask:
    app = Flask(__name__)
    store = DataStore(DATA_DIR)

    @app.context_processor
    def inject_globals():
        def game_url(game_id: str) -> str:
            return url_for("game_detail", game_key=store.game_url_key(game_id))

        return {
            "meta": store.meta,
            "season_sim_count": store.season_sim_count,
            "conference_color": CONFERENCE_COLORS,
            "game_url": game_url,
            "preseason_viewer_url": PRESEASON_VIEWER_URL,
            "team_search": [
                {"id": t["team_id"], "name": t["team_name"]}
                for t in store.fbs_teams
            ],
        }

    @app.errorhandler(404)
    def not_found(e):
        team_suggestion = None
        if request.path.startswith("/team/"):
            bad_id = request.path.split("/team/", 1)[-1].split("/", 1)[0]
            for t in store.fbs_teams:
                if bad_id.lower() in t["team_name"].lower() or bad_id in t["team_id"]:
                    team_suggestion = t
                    break
        return render_template("404.html", team_suggestion=team_suggestion), 404

    @app.template_filter("conf_color")
    def conf_color(conf: str) -> str:
        return CONFERENCE_COLORS.get(conf or "", "#555555")

    @app.template_filter("team_school")
    def team_school_filter(name: str) -> str:
        return team_name_school_only(name)

    @app.template_filter("pct")
    def fmt_pct(val) -> str:
        if val is None:
            return "—"
        return f"{float(val):.1f}%"

    def _weekly_logistic_payload() -> dict | None:
        wl_path = Path(__file__).resolve().parent / "data" / "weekly_logistic_win_model.json"
        if not wl_path.is_file():
            return None
        return json.loads(wl_path.read_text(encoding="utf-8"))

    @app.route("/methodology")
    def methodology():
        weekly_logistic = _weekly_logistic_payload()
        return render_template(
            "methodology.html",
            active="methodology",
            weekly_logistic=weekly_logistic,
        )

    @app.route("/weekly-logistic")
    def weekly_logistic():
        payload = _weekly_logistic_payload()
        if not payload:
            abort(404)
        return render_template(
            "weekly_logistic.html",
            active="methodology",
            payload=payload,
        )

    @app.route("/game/<game_key>")
    def game_detail(game_key: str):
        game = store.game_at(game_key)
        if not game:
            abort(404)
        home_team = store.teams_by_id.get(game["home_team_id"], {})
        away_team = store.teams_by_id.get(game["away_team_id"], {})
        home_theme = build_team_theme(home_team, game.get("home_conference", ""))
        away_theme = build_team_theme(away_team, game.get("away_conference", ""))
        margin_labels, margin_data = margin_chart_data(game)
        compare_url = url_for(
            "compare",
            teams=f"{game['home_team_id']},{game['away_team_id']}",
        )
        return render_template(
            "game.html",
            game=game,
            home_theme=home_theme,
            away_theme=away_theme,
            margin_labels=margin_labels,
            margin_data=margin_data,
            compare_url=compare_url,
            active="schedule",
        )

    @app.route("/bracket")
    def bracket():
        sim_raw = request.args.get("sim", "").strip()
        team_raw = request.args.get("team", "").strip()
        sim_index = None
        sim_bracket = None
        sim_error = None
        sim_selection_mode = None
        team_bracket = None

        if sim_raw:
            try:
                sim_index = int(sim_raw)
                n = store.sim_count
                if sim_index < 1 or sim_index > n:
                    sim_error = f"Sim index must be 1–{n}"
                else:
                    sim_payload = store.sim_data_at(sim_index - 1) or {}
                    sim_selection_mode = sim_payload.get("selection_mode")
                    sim_bracket = store.bracket_at(sim_index - 1)
                    if not sim_bracket:
                        sim_error = "Bracket data not available for this sim"
            except ValueError:
                sim_error = "Invalid sim index"

        if team_raw:
            summary = store.brackets_summary.get("team_summary", {}).get(team_raw)
            lb = store.lb_by_id.get(team_raw, {})
            if summary or lb:
                team_bracket = summary or {}
                team_bracket.setdefault("team_name", store.team_name(team_raw))
                team_bracket.setdefault("title_odds_pct", lb.get("title_odds_pct", 0))

        team_options = store.fbs_teams
        return render_template(
            "bracket.html",
            sim_index=sim_index,
            sim_bracket=sim_bracket,
            sim_error=sim_error,
            sim_selection_mode=sim_selection_mode,
            team_filter=team_raw,
            team_bracket=team_bracket,
            team_options=team_options,
            r1_pairings=store.brackets_summary.get(
                "r1_pairings", [[5, 12], [6, 11], [7, 10], [8, 9]]
            ),
            active="bracket",
        )

    @app.route("/")
    def leaderboard():
        conf_filter = request.args.get("conference", "").strip()
        power_filter = parse_power_filter(request.args.get("power"))
        week_raw = request.args.get("week", "").strip()
        ranking_mode = request.args.get("mode", "overall").strip().lower()
        if ranking_mode not in (
            "overall",
            "algorithm",
            "resume",
            "forecast_resume",
            "playoff_worthiness",
        ):
            ranking_mode = "overall"
        if ranking_mode == "blended":
            ranking_mode = "overall"

        default_week = store.meta.get("current_week") or (
            store.ranking_weeks[-1] if store.ranking_weeks else 0
        )
        try:
            week = int(week_raw) if week_raw else int(default_week)
        except ValueError:
            week = int(default_week)

        rows = store.leaderboard_for_week(week, ranking_mode=ranking_mode)
        if conf_filter:
            rows = [r for r in rows if r.get("conference") == conf_filter]
        season_year = int(store.meta.get("season_year") or 2026)
        rows = filter_rows_by_power(rows, season_year, power_filter)
        return render_template(
            "leaderboard.html",
            rows=rows,
            conferences=store.conference_names,
            conf_filter=conf_filter,
            power_filter=power_filter,
            season_year=season_year,
            week=week,
            weeks=store.ranking_weeks,
            ranking_mode=ranking_mode,
            active="leaderboard",
        )

    @app.route("/previous-years")
    def previous_years():
        seasons = store.available_prior_seasons()
        if not seasons:
            abort(404)
        season_raw = request.args.get("season", "").strip()
        try:
            season = int(season_raw) if season_raw else seasons[-1]
        except ValueError:
            season = seasons[-1]
        if season not in seasons:
            season = seasons[-1]

        payload = store.prior_season_payload(season)
        weeks = store.prior_season_weeks(season)
        default_week = int(payload.get("final_week") or (weeks[-1] if weeks else 1))
        week_raw = request.args.get("week", "").strip()
        try:
            week = int(week_raw) if week_raw else default_week
        except ValueError:
            week = default_week
        if week not in weeks:
            week = default_week

        ranking_mode = request.args.get("mode", "overall").strip().lower()
        if ranking_mode not in ("overall", "resume"):
            ranking_mode = "overall"

        conf_filter = request.args.get("conference", "").strip()
        power_filter = parse_power_filter(request.args.get("power"))
        rows = store.previous_season_rows(season, week, ranking_mode=ranking_mode)
        if conf_filter:
            rows = [r for r in rows if r.get("conference") == conf_filter]
        rows = filter_rows_by_power(rows, season, power_filter)

        conferences = store.prior_conference_names(season, week)
        week_labels = store.prior_season_week_labels(season)
        week_display = store.prior_season_week_display(season, week)
        return render_template(
            "previous_years.html",
            rows=rows,
            season=season,
            seasons=seasons,
            week=week,
            weeks=weeks,
            week_labels=week_labels,
            week_display=week_display,
            ranking_mode=ranking_mode,
            conferences=conferences,
            conf_filter=conf_filter,
            power_filter=power_filter,
            active="previous_years",
        )

    @app.route("/team/<team_id>")
    def team_detail(team_id: str):
        team = store.teams_by_id.get(team_id)
        lb_base = store.lb_by_id.get(team_id)
        if not team and not lb_base:
            abort(404)
        team = team or {}
        lb_base = lb_base or {}
        lb = store.team_row_for_week(team_id) or lb_base
        display_rank = lb.get("display_rank") or lb.get("rank")
        display_title_pct = (
            _leaderboard_title_pct(lb_base, "overall") if lb_base else None
        )
        display_playoff_pct = (
            _leaderboard_playoff_pct(lb_base, "overall") if lb_base else None
        )
        merged = {
            "team_id": team_id,
            "team_name": team.get("team_name") or lb.get("team_name", team_id),
            "conference": team.get("conference") or lb.get("conference", ""),
            "avg_wins": team.get("avg_wins"),
            "forecasted_wins": lb.get("forecasted_wins"),
            "win_histogram": team.get("win_histogram", {}),
            "title_odds_pct": display_title_pct
            if display_title_pct is not None
            else lb_base.get("title_odds_pct", 0),
            "conf_champ_odds_pct": lb_base.get("conf_champ_odds_pct", 0),
            "eligibility_pct": display_playoff_pct
            if display_playoff_pct is not None
            else lb_base.get("eligibility_pct", 0),
            "conf_champ_appearances": lb_base.get("conf_champ_appearances", 0),
            "baseline_fpi": lb_base.get("baseline_fpi"),
            "sos": lb.get("sos") or team.get("sos") or lb_base.get("sos"),
            "rank": display_rank,
            "display_rank": display_rank,
            "blended_margin": lb.get("blended_margin"),
            "some_preseason_margin": lb.get("some_preseason_margin")
            or lb.get("opp_adj_margin"),
            "overall_margin": lb.get("overall_margin"),
            "resume_margin": lb.get("resume_margin"),
            "forecast_resume_margin": lb.get("forecast_resume_margin"),
            "playoff_worthiness_resume_margin": lb.get("playoff_worthiness_resume_margin"),
            "playoff_worthiness_rank": lb.get("playoff_worthiness_rank"),
            "algorithm_margin": lb.get("algorithm_margin"),
            "rank_delta": lb.get("rank_delta", 0),
            "record": lb.get("record", "0-0"),
            "wins": lb.get("wins", 0),
            "losses": lb.get("losses", 0),
            "fbs_games_played": lb.get("fbs_games_played", 0),
        }
        ccg = store.conf_championship_summary.get("team_summary", {}).get(team_id, {})
        merged["ccg_appearances"] = ccg.get("ccg_appearances", merged["conf_champ_appearances"])
        merged["ccg_wins"] = ccg.get("ccg_wins", 0)
        median_wins, bowl_eligibility_pct = win_distribution_stats(merged["win_histogram"])
        merged["median_wins"] = median_wins
        merged["bowl_eligibility_pct"] = bowl_eligibility_pct
        bracket_summary = store.brackets_summary.get("team_summary", {}).get(team_id)
        team_schedule = store.team_schedule(
            team_id, opponent_ranks=store.overall_rank_by_team_id()
        )
        conference = merged.get("conference", "")
        team_theme = build_team_theme(team, conference)
        hist_labels = [str(i) for i in range(13)]
        hist_data = [merged["win_histogram"].get(str(i), 0) for i in range(13)]
        summary_entry = store.team_summaries.get("summaries", {}).get(team_id, {})
        team_summary = summary_entry.get("summary")
        return render_template(
            "team.html",
            team=merged,
            team_theme=team_theme,
            team_summary=team_summary,
            bracket_summary=bracket_summary,
            team_schedule=team_schedule,
            hist_labels=hist_labels,
            hist_data=hist_data,
            week_labels=store.week_labels(),
            active="team",
        )

    @app.route("/compare")
    def compare():
        ids = [x.strip() for x in request.args.getlist("teams") if x.strip()][:4]
        if not ids:
            raw = request.args.get("teams", "")
            ids = [x.strip() for x in raw.split(",") if x.strip()][:4]
        selected = []
        chart_datasets = []
        team_themes = []
        invalid_ids = []
        for i, tid in enumerate(ids):
            team = store.teams_by_id.get(tid)
            lb_base = store.lb_by_id.get(tid, {})
            if not team or not is_fbs_team(team):
                invalid_ids.append(tid)
                continue
            lb = store.team_row_for_week(tid) or lb_base
            theme = build_team_theme(team, team.get("conference", ""))
            hist = team.get("win_histogram", {})
            selected.append(
                {
                    "team_id": tid,
                    "team_name": team["team_name"],
                    "conference": team.get("conference", ""),
                    "avg_wins": team.get("avg_wins"),
                    "forecasted_wins": lb.get("forecasted_wins") or team.get("avg_wins"),
                    "title_odds_pct": lb_base.get("title_odds_pct", 0),
                    "conf_champ_odds_pct": lb_base.get("conf_champ_odds_pct", 0),
                    "eligibility_pct": lb_base.get("eligibility_pct", 0),
                    "rank": lb.get("display_rank") or lb.get("rank"),
                    "blended_margin": lb.get("blended_margin"),
                    "some_preseason_margin": lb.get("some_preseason_margin")
                    or lb.get("opp_adj_margin"),
                    "overall_margin": lb.get("overall_margin"),
                    "algorithm_margin": lb.get("algorithm_margin"),
                    "record": lb.get("record", "0-0"),
                }
            )
            team_themes.append(theme)
            primary = theme["primary"]
            chart_datasets.append(
                {
                    "label": team["team_name"],
                    "data": [hist.get(str(w), 0) for w in range(13)],
                    "backgroundColor": primary + "99",
                    "borderColor": primary,
                    "borderWidth": 1,
                }
            )
        team_options = store.fbs_teams
        return render_template(
            "compare.html",
            selected=selected,
            team_themes=team_themes,
            selected_ids=ids,
            invalid_ids=invalid_ids,
            chart_datasets=chart_datasets,
            team_options=team_options,
            active="compare",
        )

    @app.route("/matchup")
    def matchup():
        team_a = request.args.get("a", "").strip()
        team_b = request.args.get("b", "").strip()
        site = request.args.get("site", "home_a").strip().lower()
        if site not in ("neutral", "home_a", "home_b"):
            site = "home_a"

        team_options = store.fbs_teams
        error = None
        matchup_data = None
        projection_source = None
        scheduled_game = None
        game_page_url = None
        margin_labels: list[str] = []
        margin_data: list[int] = []
        home_theme = away_theme = None
        home_team = away_team = None
        home_row = away_row = None

        if team_a or team_b:
            if not team_a or not team_b:
                error = "Select both teams."
            elif team_a == team_b:
                error = "Choose two different teams."
            else:
                ta = store.teams_by_id.get(team_a)
                tb = store.teams_by_id.get(team_b)
                if not ta or not tb or not is_fbs_team(ta) or not is_fbs_team(tb):
                    error = "Both teams must be valid FBS teams."
                else:
                    neutral = site == "neutral"
                    if site == "home_b":
                        home_id, away_id = team_b, team_a
                    else:
                        home_id, away_id = team_a, team_b

                    home_team = ta if home_id == team_a else tb
                    away_team = tb if away_id == team_b else ta
                    home_row = store.team_row_for_week(home_id)
                    away_row = store.team_row_for_week(away_id)
                    home_overall = resolve_overall_margin(
                        home_row, store.lb_by_id.get(home_id, {})
                    )
                    away_overall = resolve_overall_margin(
                        away_row, store.lb_by_id.get(away_id, {})
                    )

                    if home_overall is None or away_overall is None:
                        error = "Overall ratings are not available for one or both teams."
                    else:
                        candidates = find_scheduled_games(store.games, team_a, team_b)
                        picked = pick_game_for_site(candidates, home_id, neutral)
                        if picked and game_matches_requested_site(
                            picked, home_id, neutral
                        ):
                            scheduled_game = picked
                            projection_source = "schedule"
                            proj = matchup_projection_from_schedule(picked)
                            matchup_data = {
                                "home_team_id": home_id,
                                "away_team_id": away_id,
                                "home_team_name": home_team["team_name"],
                                "away_team_name": away_team["team_name"],
                                "home_conference": home_team.get("conference", ""),
                                "away_conference": away_team.get("conference", ""),
                                **proj,
                            }
                            gid = picked.get("game_id")
                            if gid:
                                game_page_url = url_for(
                                    "game_detail",
                                    game_key=store.game_url_key(str(gid)),
                                )
                            margin_labels, margin_data = margin_chart_data(picked)
                        if matchup_data is None:
                            projection_source = "ratings"
                            proj = project_from_ratings(
                                home_overall,
                                away_overall,
                                neutral=neutral,
                                home_team_id=home_id,
                                away_team_id=away_id,
                            )
                            matchup_data = {
                                "home_team_id": home_id,
                                "away_team_id": away_id,
                                "home_team_name": home_team["team_name"],
                                "away_team_name": away_team["team_name"],
                                "home_conference": home_team.get("conference", ""),
                                "away_conference": away_team.get("conference", ""),
                                "neutral_site": neutral,
                                "completed": False,
                                **proj,
                            }

                        home_theme = build_team_theme(
                            home_team, home_team.get("conference", "")
                        )
                        away_theme = build_team_theme(
                            away_team, away_team.get("conference", "")
                        )

        return render_template(
            "matchup.html",
            team_a=team_a,
            team_b=team_b,
            site=site,
            team_options=team_options,
            error=error,
            matchup=matchup_data,
            projection_source=projection_source,
            scheduled_game=scheduled_game,
            game_page_url=game_page_url,
            home_theme=home_theme,
            away_theme=away_theme,
            home_row=home_row,
            away_row=away_row,
            margin_labels=margin_labels,
            margin_data=margin_data,
            active="matchup",
        )

    @app.route("/charts")
    def charts_hub():
        default_week = int(
            store.meta.get("current_week")
            or (store.ranking_weeks[-1] if store.ranking_weeks else 0)
        )
        week_raw = request.args.get("week", "").strip()
        try:
            week = int(week_raw) if week_raw else default_week
        except ValueError:
            week = default_week
        payload = build_viz_payload(store, week)
        view_raw = request.args.get("view", "timeline").strip().lower()
        views = (
            "timeline",
            "odds_timeline",
            "cutline",
            "movers",
            "scatter",
        )
        if view_raw not in views:
            view_raw = "timeline"
        return render_template(
            "viz.html",
            week=week,
            weeks=store.ranking_weeks,
            season_year=int(store.meta.get("season_year") or 2026),
            viz_payload=payload,
            view=view_raw,
            active="charts",
        )

    @app.route("/fields")
    def fields():
        sim_raw = request.args.get("sim", "").strip()
        sim_index = None
        sim_field_rows = None
        sim_error = None
        if sim_raw:
            try:
                sim_index = int(sim_raw)
                if sim_index < 1 or sim_index > store.sim_count:
                    sim_error = f"Sim index must be 1–{store.sim_count}"
                else:
                    bracket = store.bracket_at(sim_index - 1)
                    conf_champs = store.conf_champs_at(sim_index - 1) or {}
                    champ_by_team = {
                        info["team_id"]: conf for conf, info in conf_champs.items()
                    }
                    if bracket and bracket.get("seeds"):
                        sim_field_rows = []
                        for s in bracket["seeds"]:
                            tid = s["team_id"]
                            conf = store.conference_for(tid)
                            is_champ = tid in champ_by_team
                            sim_field_rows.append(
                                {
                                    "seed": s["seed"],
                                    "team_id": tid,
                                    "team_name": s["team_name"],
                                    "conference": conf,
                                    "fpi": s.get("fpi"),
                                    "record": s.get("record"),
                                    "is_conf_champ": is_champ,
                                    "champ_conference": champ_by_team.get(tid),
                                    "is_independent": conf == "FBS Indep.",
                                }
                            )
                    else:
                        ids = store.field_at(sim_index - 1)
                        if ids:
                            sim_field_rows = [
                                {
                                    "seed": None,
                                    "team_id": tid,
                                    "team_name": store.team_name(tid),
                                    "conference": store.conference_for(tid),
                                    "fpi": None,
                                    "is_conf_champ": tid in champ_by_team,
                                    "champ_conference": champ_by_team.get(tid),
                                    "is_independent": store.conference_for(tid) == "FBS Indep.",
                                }
                                for tid in ids
                            ]
            except ValueError:
                sim_error = "Invalid sim index"
        return render_template(
            "fields.html",
            analysis=store.field_analysis,
            top_teams_ranked=[
                enrich_team_ref(store, t)
                for t in store.field_analysis.get("top_teams", [])[:15]
            ],
            sim_index=sim_index,
            sim_field_rows=sim_field_rows,
            sim_error=sim_error,
            active="fields",
        )

    @app.route("/schedule")
    def schedule():
        team_filter = request.args.get("team", "").strip()
        conf_filter = request.args.get("conference", "").strip()
        week_filter = request.args.get("week", "").strip()

        rows = store.schedule
        if team_filter:
            rows = [g for g in rows if g["team_id"] == team_filter or g["opponent_id"] == team_filter]
        if conf_filter:
            rows = [
                g
                for g in rows
                if g.get("conference") == conf_filter
                or store.conference_for(g.get("opponent_id", "")) == conf_filter
            ]
        if week_filter:
            try:
                wk = int(week_filter)
                rows = [g for g in rows if g.get("week") == wk]
            except ValueError:
                pass

        team_options = store.fbs_teams
        weeks = sorted({g["week"] for g in store.schedule if g.get("week") is not None})
        week_labels = store.week_labels()
        return render_template(
            "schedule.html",
            games=rows,
            team_filter=team_filter,
            conf_filter=conf_filter,
            week_filter=week_filter,
            team_options=team_options,
            conferences=store.conference_names,
            weeks=weeks,
            week_labels=week_labels,
            active="schedule",
        )

    @app.route("/conferences")
    def conferences():
        conf_name = request.args.get("conference", "").strip()
        if conf_name:
            conf = next((c for c in store.conferences if c["conference"] == conf_name), None)
            if not conf:
                abort(404)
            conf = prepare_conference(conf, store)
            conf["teams"] = sorted(
                conf["teams"],
                key=lambda t: -float(t.get("conf_champ_odds_pct") or 0),
            )
            deep = store.conference_deep.get(conf_name, {})
            playoff_hist = deep.get("playoff_teams_per_sim", {})
            playoff_hist_labels = list(playoff_hist.keys())
            hist_total = sum(int(playoff_hist[k]) for k in playoff_hist_labels)
            n_hist_sims = store.season_sim_count or hist_total or 1
            if hist_total and hist_total != n_hist_sims:
                n_hist_sims = hist_total
            playoff_hist_data = [
                round(int(playoff_hist[k]) / n_hist_sims * 100, 2)
                for k in playoff_hist_labels
            ]

            sim_raw = request.args.get("sim", "").strip()
            sim_index = None
            sim_snapshot = None
            sim_error = None
            if sim_raw:
                try:
                    sim_index = int(sim_raw)
                    if sim_index < 1 or sim_index > store.season_sim_count:
                        sim_error = f"Sim index must be 1–{store.season_sim_count}"
                    else:
                        sim_snapshot = build_conf_sim_snapshot(store, conf, sim_index - 1)
                        if not sim_snapshot:
                            sim_error = "Sim data not available"
                except ValueError:
                    sim_error = "Invalid sim index"

            conf_summary_entry = store.conference_summaries.get("summaries", {}).get(conf_name, {})
            conference_summary = conf_summary_entry.get("summary")
            marquee_games = conf_marquee_games(store, conf_name)
            avg_sos_rank = conference_avg_sos_rank(store, conf_name)
            avg_overall_rank = conference_avg_overall_rank(store, conf_name)

            return render_template(
                "conference_detail.html",
                conf=conf,
                deep=deep,
                conference_summary=conference_summary,
                marquee_games=marquee_games,
                avg_sos_rank=avg_sos_rank,
                avg_overall_rank=avg_overall_rank,
                champion_chart=deep.get("champion_chart", []),
                finalist_chart=deep.get("finalist_chart", []),
                playoff_hist_labels=playoff_hist_labels,
                playoff_hist_data=playoff_hist_data,
                sim_index=sim_index,
                sim_snapshot=sim_snapshot,
                sim_error=sim_error,
                active="conferences",
            )
        return render_template(
            "conferences.html",
            conferences=[prepare_conference(c, store) for c in store.conferences],
            active="conferences",
        )

    return app


if __name__ == "__main__":
    create_app().run(debug=True, port=5000)
