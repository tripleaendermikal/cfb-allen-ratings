# In-state “honey field” analysis

**Question:** Among FBS regular-season games where the home and visiting teams are from the **same US state**, how much does the **actual scoring margin** exceed what you would expect from **end-of-season Overall ratings on a neutral field**?

**Sample:** FBS vs FBS, weeks **1–14**, **non-neutral** sites, completed games with scores. Ratings are **week-16 Overall** from [`data/previous_years.json`](../data/previous_years.json) (retrospective; mild look-ahead). States are campus home states in [`cfb_data/team_us_states.csv`](../cfb_data/team_us_states.csv).

## Definition

For each home game:

\[
\text{residual} = (home\_points - away\_points) - (Overall_{home} - Overall_{away})
\]

Neutral expectation is **rating difference only** (no built-in +3 display HFA). The residual therefore captures **total on-field advantage** (typical home-field effect, matchup error, and any in-state effect).

**In-state premium** = mean residual (same-state games) − mean residual (different-state home games).

## Results (2021–2025 pooled)

| Group | Games (n) | Mean residual |
|-------|-----------|---------------|
| All home | 3,627 | **+2.32** |
| Same-state | 441 | **+1.05** |
| Different-state | 3,186 | **+2.50** |

| In-state premium (same − different) | Value |
|-------------------------------------|--------|
| Point estimate | **−1.44** pts |
| Bootstrap 95% CI | **−2.75** to **−0.10** |
| Welch-style p (normal approx.) | **0.032** |

With five seasons pooled, same-state home games show a **small but statistically significant deficit** relative to other home games: hosts in in-state matchups beat neutral expectations by about **1.4 fewer points** than typical home games. That is the opposite of a positive “honey field” boost; if anything, in-state visitors hold closer to (or beat) strength more often than road visitors from other states.

**Per-season premium (same − different):**

| Season | Same-state n | Premium | p (approx.) |
|--------|--------------|---------|-------------|
| 2021 | 89 | +0.33 | 0.84 |
| 2022 | 89 | −3.51 | 0.011 |
| 2023 | 91 | −0.39 | 0.80 |
| 2024 | 83 | −2.89 | 0.049 |
| 2025 | 89 | −0.77 | 0.61 |

Years are noisy individually; the pooled signal is driven mostly by 2022 and 2024.

## Results (2025 only)

| Group | Games (n) | Mean residual | Median | SE (mean) |
|-------|-----------|---------------|--------|-----------|
| All home | 743 | **+3.10** | — | 0.47 |
| Same-state | 89 | **+2.42** | +0.2 | 1.40 |
| Different-state | 654 | **+3.19** | +3.1 | 0.50 |

| In-state premium (same − different) | Value |
|-------------------------------------|--------|
| Point estimate | **−0.77** pts |
| Bootstrap 95% CI | **−3.70** to **+2.18** |
| Welch-style p (normal approx.) | **0.61** |

**Interpretation:** In 2025, same-state home games did **not** show extra margin beyond neutral expectations compared with other home games. The average home bump across all games (**~+3.1** margin units) is close to the site’s usual **+3** HFA and the logistic reference **0.475/0.175 ≈ 2.71**. Same-state matchups were slightly **weaker** on average (negative premium), but the interval comfortably includes zero — **no detectable “honey field” boost** at this sample size (n = 89 in-state games).

### Notable same-state games (residual)

**Highest (home overperformed vs neutral expectation):**

| Week | Game | Residual |
|------|------|----------|
| 3 | Michigan vs Central Michigan | +33.7 |
| 14 | Louisville vs Kentucky | +30.5 |
| 8 | James Madison vs Old Dominion | +29.5 |
| 4 | San Diego State vs California | +29.4 |
| 7 | UTSA vs Rice | +29.1 |

**Lowest:**

| Week | Game | Residual |
|------|------|----------|
| 4 | Washington State vs Washington | −26.3 |
| 3 | Texas vs UTEP | −22.9 |
| 9 | Kansas vs Kansas State | −19.0 |
| 9 | Fresno State vs San Diego State | −17.1 |
| 14 | San José State vs Fresno State | −17.0 |

Many large residuals are **expected mismatches** (power vs in-state G5) where end-of-season Overall already favors the host but the score still moved further; rivalry games (e.g. Apple Cup, Sunflower Showdown) appear among the tails.

## How to reproduce

```bash
export CFB_DATA_ROOT=/workspace/cfb_data   # or parent data directory
python3 scripts/fetch_team_us_states.py
python3 scripts/analyze_same_state_home_field_2025.py              # default 2021–2025
python3 scripts/analyze_same_state_home_field_2025.py --season 2025  # one year
```

Inputs:

- `cfb_2025_espn_games.csv`
- `data/previous_years.json` (2025 final Overall)
- `cfb_rating/fbs_team_us_states.py` (+ generated `team_us_states.csv`)

## Limitations

- **End-of-season Overall** applied to every game (look-ahead vs true pre-game strength).
- **State** = campus location, not distance between fan bases.
- No rivalry fixed effects or spread controls; same-state is a coarse indicator.
- n = 89 same-state games limits power for a small premium (±2–4 pts).