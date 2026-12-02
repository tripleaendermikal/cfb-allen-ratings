# Weekly logistic win model

Pooled **by regular-season week** across archive seasons (default **2021–2025**), one logistic regression per week:

```
P(home win) = σ(β_margin(w)·(home_overall − away_overall) + β_hfa_diff·𝟙_diff_state + β_hfa_same·𝟙_same_state)
```

**Intercept = 0** always. **β_hfa_diff** and **β_hfa_same** are estimated **once** on all games and held fixed for every week; only **β_margin(w)** varies by week `w`.

- **Pre-game Overall (default):** a game in week `W` uses Overall through week **`W−1`** from `previous_years.json` (`by_week`), not the season’s final week and not the same-week snapshot (which already embeds that week’s scores). Week **1** uses `data/preseason_blended/Preseason_{Y}_blended.csv`.
- **FBS vs FBS** only (`historical_team_conferences.json` membership).
- **Neutral** games: both HFA indicators are 0.
- **Ties**: counted as home losses (`home_points > away_points` only).

Implementation: [`cfb_rating/weekly_logistic_win.py`](../cfb_rating/weekly_logistic_win.py). Fit with:

```bash
python3 scripts/fit_weekly_logistic_win_model.py
```

Outputs:

| File | Role |
|------|------|
| `data/weekly_logistic_win_model.csv` | One row per fitted week |
| `data/weekly_logistic_win_model.json` | Coefficients + Chart.js series (`chart` key) |

The **How it works** page includes a combined chart; **[`/weekly-logistic`](/weekly-logistic)** has separate charts (with 95% bands) and a full coefficient table per week.

Fits use mild ridge (λ=1) on HFA terms when estimating the global HFA pair; per-week margin is unpenalized.

### Smoothing & production

Raw weekly **β_margin** is smoothed with a Gaussian kernel in week space (default **σ = 1.25**), weighting each week by **1/SE²**. The result **`beta_margin_smoothed`** is what in-season code loads from this JSON via [`cfb_rating/weekly_logistic_coeffs.py`](../cfb_rating/weekly_logistic_coeffs.py).

**Sims and resume** call [`cfb_rating/site_hfa.py`](../cfb_rating/site_hfa.py) `win_probability_home(..., game_week=W)`:

- **β_margin** = smoothed value for week `W` (weeks &gt; max week clamp to 14; missing week → average smoothed β).
- **HFA** = global fitted `beta_hfa_diff` / `beta_hfa_same` (log-odds indicators).

Refit with `python3 scripts/fit_weekly_logistic_win_model.py` after archive updates.

## Comparison to legacy constants

Pre-calibration sims used fixed values (still listed as `production_reference` in JSON):

| Term | Production | Typical pooled fit |
|------|------------|-------------------|
| Margin scale | 0.175 | ~0.15 (varies by week) |
| Different-state HFA (log-odds) | 0.475 | ~0.52 |
| Same-state | margin bump +1.56 | separate β₃ (not identical parameterization) |

Implied different-state HFA in margin units: `β_hfa_diff / β_margin` (reference **2.71** from 0.475/0.175).

## Options

- `--ratings-week-offset -1` — use prior week’s Overall (pre-week ratings).
- `--refetch-games` on archive refresh — see [`docs/IN_SEASON_RANKINGS.md`](IN_SEASON_RANKINGS.md) for game/yards inputs.
- `--min-n` — skip weeks with fewer games (default 80).