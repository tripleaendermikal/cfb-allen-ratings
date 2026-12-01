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


def _series_for_teams(
    store: "DataStore",
    by_week: dict,
    weeks: list[int],
    through_week: int,
    team_ids: list[str],
    value_keys: tuple[str, ...],
) -> dict[str, dict]:
    series: dict[str, dict] = {}
    for tid in team_ids:
        name = store.teams_by_id.get(tid, {}).get("team_name", tid)
        s_weeks: list[int] = []
        values: dict[str, list[float | None]] = {k: [] for k in value_keys}
        for w in weeks:
            if w > through_week:
                continue
            wrows = {r["team_id"]: r for r in by_week.get(str(w), [])}
            row = wrows.get(tid)
            s_weeks.append(w)
            if not row:
                for k in value_keys:
                    values[k].append(None)
                continue
            for k in value_keys:
                raw = row.get(k)
                values[k].append(float(raw) if raw is not None else None)
        entry = {
            "team_id": tid,
            "team_name": name,
            "color": store.teams_by_id.get(tid, {}).get("primary_color", "#3d8bfd"),
            "weeks": s_weeks,
        }
        entry.update(values)
        series[tid] = entry
    return series


def build_viz_payload(store: "DataStore", week: int) -> dict:
    from app import CONFERENCE_COLORS, _leaderboard_playoff_pct, _leaderboard_title_pct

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

    fbs_by_playoff = sorted(
        fbs_rows,
        key=lambda r: float(_leaderboard_playoff_pct(r, "overall") or 0),
        reverse=True,
    )
    odds_timeline_ids = [r["team_id"] for r in fbs_by_playoff[:12]]

    by_week = store.rankings.get("by_week") or {}
    timeline_series = _series_for_teams(
        store, by_week, weeks, week, timeline_ids, ("overall_margin", "resume_margin")
    )
    for tid, s in timeline_series.items():
        s["overall"] = s.pop("overall_margin")
        s["resume"] = s.pop("resume_margin")

    odds_as_of = int(store.meta.get("current_week") or week)
    odds_series: dict[str, dict] = {}
    for tid in odds_timeline_ids:
        lb = store.lb_by_id.get(tid) or {}
        playoff = _leaderboard_playoff_pct(lb, "overall")
        title = _leaderboard_title_pct(lb, "overall")
        week_idxs = [w for w in weeks if w <= week]
        ranks: list[int | None] = []
        for w in week_idxs:
            wrows = {r["team_id"]: r for r in by_week.get(str(w), [])}
            row = wrows.get(tid)
            rnk = row.get("rank") if row else None
            ranks.append(int(rnk) if rnk is not None else None)
        odds_series[tid] = {
            "team_id": tid,
            "team_name": lb.get("team_name")
            or store.teams_by_id.get(tid, {}).get("team_name", tid),
            "color": store.teams_by_id.get(tid, {}).get("primary_color", "#3d8bfd"),
            "weeks": week_idxs,
            "rank": ranks,
            "playoff_pct_now": float(playoff) if playoff is not None else None,
            "title_pct_now": float(title) if title is not None else None,
        }

    week_rows_resume = [
        r
        for r in by_week.get(str(week), [])
        if _fbs_row_filter(store, r) and r.get("resume_margin") is not None
    ]
    week_rows_resume.sort(key=lambda r: float(r["resume_margin"]), reverse=True)
    cutline_resume = (
        float(week_rows_resume[11]["resume_margin"])
        if len(week_rows_resume) >= 12
        else None
    )
    cutline_pts = []
    for r in fbs_rows:
        rm = r.get("resume_margin")
        if rm is None or cutline_resume is None:
            continue
        gap = float(rm) - cutline_resume
        conf = r.get("conference") or ""
        cutline_pts.append(
            {
                "team_id": r["team_id"],
                "team_name": r["team_name"],
                "conference": conf,
                "color": CONFERENCE_COLORS.get(conf, "#555555"),
                "resume": float(rm),
                "gap": gap,
                "playoff_pct": float(r.get("eligibility_pct") or 0),
            }
        )
    cutline_pts.sort(key=lambda x: -x["gap"])
    near_line = cutline_pts[:22]
    below = sorted(cutline_pts, key=lambda x: x["gap"])[:8]
    bubble_pts = sorted(
        {p["team_id"]: p for p in near_line + below}.values(),
        key=lambda x: -x["gap"],
    )

    movers: list[dict] = []
    for r in fbs_rows:
        delta = r.get("rank_delta")
        if delta is None:
            wrow = next(
                (x for x in by_week.get(str(week), []) if x.get("team_id") == r["team_id"]),
                None,
            )
            delta = wrow.get("rank_delta") if wrow else None
        if delta is None:
            continue
        delta = int(delta)
        if delta == 0:
            continue
        conf = r.get("conference") or ""
        movers.append(
            {
                "team_id": r["team_id"],
                "team_name": r["team_name"],
                "conference": conf,
                "color": CONFERENCE_COLORS.get(conf, "#555555"),
                "delta": delta,
                "rank": r.get("rank"),
            }
        )
    gainers = sorted([m for m in movers if m["delta"] > 0], key=lambda x: -x["delta"])[:12]
    losers = sorted([m for m in movers if m["delta"] < 0], key=lambda x: x["delta"])[:12]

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

    return {
        "season_year": int(store.meta.get("season_year") or 2026),
        "week": week,
        "weeks": weeks,
        "timeline": {
            "team_ids": timeline_ids,
            "series": timeline_series,
        },
        "odds_timeline": {
            "team_ids": odds_timeline_ids,
            "series": odds_series,
            "odds_as_of_week": odds_as_of,
        },
        "cutline": {
            "resume_cutline": cutline_resume,
            "points": bubble_pts,
        },
        "movers": {
            "gainers": gainers,
            "losers": losers,
        },
        "resume_scatter": {"points": scatter_pts},
    }