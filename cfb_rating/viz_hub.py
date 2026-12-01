"""Build JSON payloads for the interactive charts hub."""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from app import DataStore


def _fbs_row_filter(store: "DataStore", row: dict) -> bool:
    tid = row.get("team_id")
    if not tid:
        return False
    from app import is_fbs_conference

    return is_fbs_conference(row.get("conference", ""))


def build_viz_payload(store: "DataStore", week: int) -> dict:
    from app import CONFERENCE_COLORS

    weeks = store.ranking_weeks
    if week not in weeks and weeks:
        week = weeks[-1]

    rows = store.leaderboard_for_week(week, ranking_mode="overall")
    fbs_rows = [r for r in rows if _fbs_row_filter(store, r)]

    fbs_rows_sorted = sorted(
        fbs_rows,
        key=lambda r: float(r.get("overall_margin") or 0),
        reverse=True,
    )
    timeline_ids = [r["team_id"] for r in fbs_rows_sorted[:12]]

    by_week = store.rankings.get("by_week") or {}
    timeline_series: dict[str, dict] = {}
    for tid in timeline_ids:
        name = store.teams_by_id.get(tid, {}).get("team_name", tid)
        series_weeks: list[int] = []
        overall: list[float | None] = []
        resume: list[float | None] = []
        for w in weeks:
            if w > week:
                continue
            wrows = {r["team_id"]: r for r in by_week.get(str(w), [])}
            row = wrows.get(tid)
            if not row:
                series_weeks.append(w)
                overall.append(None)
                resume.append(None)
                continue
            series_weeks.append(w)
            overall.append(row.get("overall_margin"))
            resume.append(row.get("resume_margin"))
        timeline_series[tid] = {
            "team_id": tid,
            "team_name": name,
            "color": store.teams_by_id.get(tid, {}).get("primary_color", "#3d8bfd"),
            "weeks": series_weeks,
            "overall": overall,
            "resume": resume,
        }

    blend_points: list[dict] = []
    for r in fbs_rows:
        g = int(r.get("fbs_games_played") or 0)
        pre_wt = (10 - min(g, 10)) / 10.0
        blend_points.append(
            {
                "team_id": r["team_id"],
                "team_name": r["team_name"],
                "games": g,
                "preseason_weight": round(pre_wt, 3),
                "overall": r.get("overall_margin"),
                "algorithm": r.get("algorithm_margin"),
                "some_preseason": r.get("some_preseason_margin"),
            }
        )

    conf_agg: dict[str, dict] = {}
    for r in fbs_rows:
        conf = r.get("conference") or "Other"
        bucket = conf_agg.setdefault(
            conf,
            {
                "conference": conf,
                "color": CONFERENCE_COLORS.get(conf, "#555555"),
                "title_pct": 0.0,
                "playoff_pct": 0.0,
                "conf_champ_pct": 0.0,
                "teams": 0,
            },
        )
        bucket["teams"] += 1
        bucket["title_pct"] += float(r.get("title_odds_pct") or 0)
        bucket["playoff_pct"] += float(r.get("eligibility_pct") or 0)
        bucket["conf_champ_pct"] += float(r.get("conf_champ_odds_pct") or 0)

    equity = sorted(conf_agg.values(), key=lambda x: -x["title_pct"])

    win_teams: dict[str, dict] = {}
    for t in store.fbs_teams:
        tid = t["team_id"]
        lb = store.lb_by_id.get(tid) or {}
        rec = store.records.get(tid) or {}
        hist = t.get("win_histogram") or {}
        labels = [str(i) for i in range(13)]
        counts = [int(hist.get(str(i), hist.get(i, 0))) for i in range(13)]
        wins_played = int(rec.get("wins", 0))
        win_teams[tid] = {
            "team_id": tid,
            "team_name": t["team_name"],
            "color": t.get("primary_color", "#3d8bfd"),
            "histogram": counts,
            "record_wins": wins_played,
            "avg_wins": float(t.get("avg_wins") or lb.get("avg_wins") or 0),
        }

    scatter_pts = []
    for r in fbs_rows:
        om = r.get("overall_margin")
        rm = r.get("resume_margin")
        if om is None or rm is None:
            continue
        conf = r.get("conference") or ""
        scatter_pts.append(
            {
                "team_id": r["team_id"],
                "team_name": r["team_name"],
                "conference": conf,
                "color": CONFERENCE_COLORS.get(conf, "#555555"),
                "overall": float(om),
                "resume": float(rm),
                "playoff_pct": float(r.get("eligibility_pct") or 0),
            }
        )

    pw_pts = []
    for r in fbs_rows:
        hypo = r.get("playoff_worthiness_resume_margin")
        actual = r.get("resume_margin")
        if hypo is None or actual is None:
            continue
        pw_pts.append(
            {
                "team_id": r["team_id"],
                "team_name": r["team_name"],
                "hypo": float(hypo),
                "actual": float(actual),
                "delta": float(hypo) - float(actual),
                "hypo_rank": r.get("playoff_worthiness_rank"),
                "resume_rank": r.get("rank"),
            }
        )
    pw_pts.sort(key=lambda x: -abs(x["delta"]))

    return {
        "season_year": int(store.meta.get("season_year") or 2026),
        "week": week,
        "weeks": weeks,
        "timeline": {
            "team_ids": timeline_ids,
            "series": timeline_series,
        },
        "blend": {"points": blend_points},
        "equity": {"conferences": equity},
        "wins": {"teams": win_teams, "labels": [str(i) for i in range(13)]},
        "resume_scatter": {"points": scatter_pts},
        "playoff_worthiness": {"points": pw_pts[:40]},
    }