# End-of-season No Preseason blend (by week)

Estimates which **convex combination** of the three margin columns at week **W** best predicts each team’s **end-of-regular-season No Preseason** rating (`algorithm_margin` at archive week **15**), pooled over **2021–2025**.

## Setup

| Symbol | Source |
|--------|--------|
| **Preseason** | `data/preseason_blended/Preseason_{Y}_blended.csv` (constant within season) |
| **Some Preseason** | `some_preseason_margin` in `previous_years.json` at week **W** |
| **No Preseason** | `algorithm_margin` at week **W** |
| **Target** | `algorithm_margin` at `regular_season_final_week` (15) |

Per team-season and week **W**, solve:

\[
\min_{w} \sum_i \bigl(Y_i - w_{\mathrm{pre}} P_i - w_{\mathrm{some}} S_{i,W} - w_{\mathrm{algo}} A_{i,W}\bigr)^2
\]

subject to \(w_{\mathrm{pre}}, w_{\mathrm{some}}, w_{\mathrm{algo}} \ge 0\) and \(w_{\mathrm{pre}} + w_{\mathrm{some}} + w_{\mathrm{algo}} = 1\).

This is **not** the same as production **Overall** weights (`overall_blend_weights` in `in_season.py`); those optimize the headline Overall margin. This exercise asks what mix best forecasts **final** No Preseason strength.

## Regenerate

```bash
python3 scripts/analyze_end_season_algo_blend_by_week.py
```

Outputs:

| File | Role |
|------|------|
| `data/end_season_algo_blend_by_week.{json,csv}` | Full weekly fit + `production_*` comparison |
| `data/overall_blend_by_fbs_games.json` | **Production Overall weights** keyed by FBS games (week 1→1 game … 9; 10+ = 100% algorithm) |