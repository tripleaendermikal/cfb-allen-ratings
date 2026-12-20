# Preseason overall-rating regression

## Model B (deployed forward)

Predict season **T** overall margin from the prior four seasons' `overall_margin` (final week when archived; latest in-season week for the season immediately before **T** when still in progress):

\[
\hat{r}_T = \sum_{i=0}^{3} \beta_i \cdot r_{T-4+i} + \alpha_{g(\text{conference})}
\]

Fixed coefficients in `scripts/preseason_regression.py` (fit on 2021–2024 → 2025 holdout):

| Lag (T−4 … T−1) | \(\beta\) |
|-----------------|----------:|
| oldest | 0.027752 |
| | 0.132481 |
| | 0.038620 |
| newest | 0.443463 |

**Group intercepts \(\alpha_g\)**

| Group | Conference rule | \(\alpha\) |
|------:|-----------------|----------:|
| 1 | SEC, Big Ten, Notre Dame (`team_id` 87) | +2.6515 |
| 2 | ACC, Big 12 | +2.1851 |
| 3 | Pac-12, Mountain West, American, Sun Belt | −3.2675 |
| 4 | MAC, CUSA, other FBS Indep. | −8.3003 |

**Data:** `data/previous_years.json`; in-season latest week from `cfb_data/cfb_2026_in_season_weekly_rankings.csv` or `data/rankings.json`.

**Regenerate 2027 projection:**

```bash
python3 scripts/preseason_regression.py --predict-2027-only
```

Output: `data/preseason_2027_predicted_rankings.csv` (includes `base_predicted_margin` and `coaching_adjustment` columns).

Refit holdout models (2021–2024 → 2025):

```bash
python3 scripts/preseason_regression.py
```

---

## Coaching-change adjustment (forward projection only)

When projecting season **T**, if `data/coaching_changes.json` has a row with `carousel_cycle == T`, add a bump from **`data/coaching_surplus_constants.json`**: the mean **surplus vs no-coaching Model B** (actual YoY improvement minus lag-model expected YoY) from `data/coaching_change_vs_preseason_model.csv` (carousel **2022–2026**, 2020 ESPN FPI lag).

| `departure_initiator` | Applied shift (current sample) |
|-----------------------|-------------------------------:|
| `voluntary` | **≈ +0.80** |
| `involuntary` | **≈ −3.36** |

Regenerate analysis (and refresh constants): `python3 scripts/analyze_coaching_vs_preseason_model.py`. Implemented in `cfb_rating/coaching_adjustment.py`.

\[
\hat{r}_T^{\text{adj}} = \hat{r}_T + \text{coaching\_adjustment}
\]

**Notes**

- Adjustment applies only to **future** season **T** matching `carousel_cycle`, not to historical refit.
- Surplus is measured against **Model B without** coaching bumps, so the bump is incremental to the lag forecast, not a raw Y0→Y1 delta.
- Disable with `python3 scripts/preseason_regression.py --predict-2027-only --no-coaching-adjustment`.

**Other target seasons:**

```bash
python3 scripts/preseason_regression.py --predict-season 2028 --output data/preseason_2028_predicted_rankings.csv
```

### Back-calculate a prior preseason (final lag years only)

Uses archived **final** `overall_margin` for all four lag seasons (e.g. 2022–2025 when projecting **2026**). Writes one row per team with ranks and margins **with vs without** coaching bumps:

```bash
python3 scripts/backcalc_preseason_projection.py --season 2026
```

Output: `data/preseason_2026_backcalc_with_without_coaching.csv`

### Mean-reversion experiment (not deployed)

Prior-year **surprise** = final `overall_margin` in **T−1** minus what Model B would have predicted for **T−1** (lags **T−5 … T−2**). Test adding `γ × surprise` to Model B (or Model B + coaching); fit `γ` on pooled **2022–2024**, evaluate **2025**.

```bash
python3 scripts/analyze_preseason_mean_reversion.py
```

Artifacts: `data/preseason_mean_reversion.json`, `data/preseason_mean_reversion_holdout_2025.csv`. As of the initial run, **γ is small and positive** (slight persistence, not reversion) and **2025 MAE does not improve**—left as analysis only.

### Coaching changes vs no-coaching Model B (actual YoY)

Compare each HC change year **T** to what Model B would have expected **without** coaching bumps (preseason lags = final margins **T−4 … T−1**):

- **Expected improvement** = `model_b_predicted_no_coaching` − prior-year final margin  
- **Actual improvement** = actual margin in **T** − prior-year final margin  
- **Surplus vs model** = actual improvement − expected improvement (positive = beat the baseline)

```bash
python3 scripts/analyze_coaching_vs_preseason_model.py
```

Output: `data/coaching_change_vs_preseason_model.csv`. The **2020** lag uses ESPN pre-season **FPI** from `data/espn_fpi_2020_by_team_id.json` (refresh: `python3 scripts/build_espn_fpi_2020_proxy.py`).

To backfill **Previous Years** preseason anchors (2021–2025) from Model B with coaching bumps:

```bash
python3 scripts/write_preseason_model_blended.py
python3 update_previous_years_archive.py --seasons 2021 2022 2023 2024 2025 --model-preseason

Do not use `--skip-yards` when bootstrapping archive seasons. Use `--refetch-games` to replace bad game CSVs.
```

CSV copies live under `data/preseason_blended/`; `export_previous_years.py` prefers those files over gitignored `CFB_DATA_ROOT` preseason files.