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

---

## Model C (experimental): spend + lags + coaching)

Ridge model trained on a pooled panel (targets **2022–2024**, holdout **2025**):

\[
\hat{r}_T = \beta_0 + \sum_{i=1}^{4} \beta_i r_{T-i} + \beta_{\text{spend}}\,\widetilde{\log_{10}(\text{expenses})} + \alpha_{g} + \gamma_{\text{vol}}\mathbb{1}[\text{HC vol.}] + \gamma_{\text{inv}}\mathbb{1}[\text{HC inv.}]
\]

- **Spend:** total athletic department expenses from **EADA FY 2024–25** (128 FBS schools), keyed by `team_id` in `data/athletics_department_expenses_eada_fy2025.csv`. Log feature is centered on the snapshot mean (`log_expense_center` in the JSON). This is a *slow-moving resource proxy* applied across training seasons until multi-year EADA is archived in-repo.
- **Coaching:** same `carousel_cycle == T` voluntary / involuntary dummies as the coaching analysis (not the fixed surplus bumps used in Model B forward runs).
- **2020 lag:** training rows that need 2020 use the ESPN FPI proxy (`cfb_rating/espn_fpi_proxy.py`), same as Model B backtests.

**Regenerate expenses CSV** (from checked-in leaderboard markdown):

```bash
python3 scripts/build_eada_expenses.py
```

**Train / refresh coefficients:**

```bash
python3 scripts/train_preseason_resource_model.py
```

Output: `data/preseason_resource_model.json` (metrics vs Model B + coaching on the 2025 holdout). Prediction helper: `cfb_rating/preseason_resource_model.py`.

On the current sample, holdout MAE is **on par with** Model B + coaching; spend mainly captures cross-sectional resource differences that overlap conference-group effects.

### Coaching changes vs no-coaching Model B (actual YoY)

Compare each HC change year **T** to what Model B would have expected **without** coaching bumps (preseason lags = final margins **T−4 … T−1**):

- **Expected improvement** = `model_b_predicted_no_coaching` − prior-year final margin  
- **Actual improvement** = actual margin in **T** − prior-year final margin  
- **Surplus vs model** = actual improvement − expected improvement (positive = beat the baseline)

```bash
python3 scripts/analyze_coaching_vs_preseason_model.py
```

Output: `data/coaching_change_vs_preseason_model.csv`. The **2020** lag uses ESPN pre-season **FPI** from `data/espn_fpi_2020_by_team_id.json` (refresh: `python3 scripts/build_espn_fpi_2020_proxy.py`).