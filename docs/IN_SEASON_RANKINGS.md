# In-Season Rankings & Simulation Pipeline

Full guide for weekly CFB Allen Ratings updates. Live site: [cfballenratings.onrender.com](https://cfballenratings.onrender.com).

## Quick command

From the repo root:

```powershell
python update_in_season_weekly.py
```

**Always run the full pipeline** (default, no skip flags). Do not export or commit
`rankings.json` alone — `leaderboard.json`, sim outputs, and team pages go stale
and ranks will disagree across the site.

| Flag | Effect |
|------|--------|
| `--skip-refresh` | Skip ESPN score refresh |
| `--skip-sims` | Skip Monte Carlo sims — **do not use for production updates**; Fcst Wins / Playoff % / Title % and leaderboard ranks stay stale |
| `--simulations N` | Monte Carlo count (default **1000**) |

## Pipeline order

`update_in_season_weekly.py` runs:

1. **Rebuild schedule** — `build_cfb_fpi_games.py` (ESPN scoreboards; picks up newly scheduled games such as Pac-12 Week 13)
2. **Preseason FPI on schedule** — `apply_preseason_fpi.py`
3. **Refresh scores** — `refresh_2026_schedule_scores.py` (scores/yards on the schedule CSV; fetches real yards)
4. **Weekly rankings** — `compute_in_season_rankings.py` (Overall margins seed sim FPI draws)
5. **In-season sims** — `run_in_season_sim_pipeline.py --skip-refresh` (1k seasons; pins completed games)
6. **Validate** — `validate_in_season_sim_overall.py` (sim FPI μ matches Overall)
7. **Export** — `export_in_season_data.py` → `data/*.json` for Render

## Data layout

Large CSV inputs/outputs default to the **parent** of this repo. Override with:

```powershell
$env:CFB_DATA_ROOT = "C:\path\to\data"
```

Required under `CFB_DATA_ROOT`:

| File | Role |
|------|------|
| `cfb_2026_fbs_games_with_fpi.csv` | Master schedule + scores |
| `cfb_2026_in_season_weekly_rankings.csv` | Stacked weekly rankings |
| `cfb_2026_in_season_*.csv` | Sim pipeline outputs |
| `Preseason_2026_blended.csv` | Preseason combined_FPI |
| `espn_cfb_teams_conferences.csv` | Team metadata |

`cfb_game_corrections.json` ships in the repo for manual score/yard overrides.

## Overall rating

Primary sort and sim FPI base. Let `n` = FBS games played:

| Games | Overall blend |
|-------|----------------|
| 0 | 100% preseason |
| 1–9 | Fitted mix of preseason + Opp Adj (Some Preseason) + No Preseason by **FBS games played** — see `data/overall_blend_by_fbs_games.json` (from 2021–2025 end-of-season algo blend study) |
| 10+ | 100% No Preseason (algorithm margin) |

Weights are **not** the old exponential ramp; they come from constrained fits predicting final No Preseason strength. Regenerate with `scripts/analyze_end_season_algo_blend_by_week.py`.

### Opp Adj (middle component)

Stored in CSV/JSON as `some_preseason_margin`. The viewer UI still labels this column **Some Preseason** until a future rename.

Opp Adj is the mean per-game **residual vs expectation**, using stabilized opponent strength (not the noisy in-season algorithm rating):

1. **Pilot overall** (circularity guard): `w_pre * preseason + w_algo * no_preseason` — omits Opp Adj from the blend used to rate opponents.
2. **Stable opponent strength**: `anchor * preseason + (1 - anchor) * pilot_overall`, where `anchor` runs from 100% preseason at 0 FBS games to 40% preseason at 6+ games.
3. **Per-game actual**: `(point_margin + 0.25 * yard_margin / 15.5) / 8`
4. **Per-game expected**: `(team_strength - opp_strength + HFA) / 8` (+3 home / -3 away / 0 neutral)
5. **Residual**: `actual - expected`; team Opp Adj = mean of raw residuals across FBS games.
6. **Z-score**: raw residuals are z-scored across teams with ≥1 FBS game (0-game teams excluded from the pool).
7. **Rescale**: multiply z-scores by 12 to match preseason-like spread.
8. **Shrinkage**: shrink toward 0 by sample size — 10% weight at 1 game, 100% at 10+ games.
9. **Global preseason blend**: `(10 - min(n, 10)) / 10` × preseason + remainder × shrunk signal.
10. **Final enforcement**: affine rescale all ≥1-game teams to exactly stdev 12, mean 0. Teams with 0 FBS games use preseason.

Implementation: [`cfb_rating/opp_adjust.py`](cfb_rating/opp_adjust.py).

## Resume rating

Separate sort mode on the leaderboard (`mode=resume`). Starts from **Overall** and iteratively adjusts each team’s rating (±0.01 per step, max 1,000) until **expected win%** on completed FBS-vs-FBS games matches the **midpoint of the 50% Clopper–Pearson exact interval** for wins and FBS games played within 0.01.

- **Expected win%:** same logistic as in-season sims (`cfb_rating/win_prob.py`), with the team under calibration using the current resume value and every opponent using **Overall** (fixed).
- **0 FBS games:** Resume = Overall.

Implementation: [`cfb_rating/resume.py`](cfb_rating/resume.py). Recomputed in `compute_in_season_rankings.py` each weekly run.

## Playoff worthiness

Leaderboard mode `mode=playoff_worthiness`. For each team, append **four neutral synthetic FBS wins** (on top of the real schedule) against the teams at **Overall ranks 1, 4, 8, and 12** that week—the **same four anchor team IDs for every team**, including a synthetic win vs that team’s own ID when it holds one of those ranks. If the team already played an anchor opponent during the season, the synthetic win is **additional**: both games count toward wins, games played, and resume calibration. Recompute that team’s **resume margin** on the augmented games (bounded below at actual resume). Opponents use current **Overall** margins.

**Playoff worthiness rank** is where that hypothetical resume would place the team among all FBS teams (each team’s rank uses its own hypothetical resume vs everyone else’s **actual** resume). The leaderboard sorts by **hypothetical resume margin** (highest first); `#` is that order. Exported as `playoff_worthiness_resume_margin` and `playoff_worthiness_rank` on weekly rankings / leaderboard JSON.

Implementation: [`cfb_rating/playoff_worthiness.py`](cfb_rating/playoff_worthiness.py); wired in `compute_in_season_rankings.py`.

## Forecast Resume rating

Leaderboard mode `mode=forecast_resume`. For each traditional sim (`sim_0001`–`sim_1000`), compute the **end-of-season Resume margin** on that sim’s full FBS schedule (same resume calibration as above, opponents fixed at **Overall** for that week). **Forecast Resume** is the **mean** of those 1000 sim resume values. This matches sim projected wins and avoids calibrating partial real results to a full-season win-rate target (which could rank a team above another with higher Overall and Resume).

- Added to the weekly rankings CSV by `augment_weekly_rankings_forecast_resume.py` after sims (see `update_in_season_weekly.py`).
- `export_in_season_data.py` also recomputes when building `rankings.json`.

## Conference championship (week 14 schedule)

When ESPN lists a **week 14 same-conference** game with **both teams known**, that row is the conference championship: the sim outcome on the schedule is the title game, standings exclude that game when seeding finalists, and the pipeline does **not** add a second synthetic CCG win or an extra games-played credit. If only one side is known (opponent TBD), the known team is pinned as a finalist, the placeholder schedule row is not simulated or counted toward wins, and a single synthetic CCG is applied. Logic lives in [`cfb_conf_championship.py`](cfb_conf_championship.py) and [`team_simulation_records.py`](team_simulation_records.py).

## Resume playoff simulations (sims 1001–2000)

Each Monte Carlo game sim (`sim_0001`–`sim_1000`) also has a **paired resume-playoff** sim (`sim_1001`–`sim_2000`) with the same game outcomes but:

- End-of-season **resume margins** per team (same Clopper–Pearson 50% midpoint target on that sim’s integer FBS W–L; opponents fixed at that sim’s FPI draw).
- **Selection:** P4 champs autobid; highest-resume G6 autobid; Notre Dame autobid if top 12 by resume; remaining slots by resume rank. Teams with **four or more losses** cannot receive a bid unless they won their conference championship in that sim (P4 autobids already satisfy this). No conference may have more than **five** teams in the 12-team field; otherwise the next team in resume rank from another conference is taken instead.
- **Revealed field (optional):** When `data/playoff_revealed_field.json` has `enabled: true`, **both** traditional sims (1–1000) and resume sims (1001–2000) can lock the playoff field. If `final_bracket_schools` lists all 12 teams in **committee seed order**, every sim uses exactly that field and those seeds (title odds from the fixed bracket). Otherwise, when every `announced_schools` entry matches a team in the records file, those schools are always in the field; the Big Ten champion and highest-resume (or G6-points) qualifier fill the other open slots; any leftover spot is filled by the next resume / at-large candidate. `first_round_games` in the same JSON is patched onto the ESPN schedule by [`patch_cfp_first_round.py`](patch_cfp_first_round.py) during [`update_in_season_weekly.py`](update_in_season_weekly.py) **before** [`refresh_2026_schedule_scores.py`](refresh_2026_schedule_scores.py), so final CFP first-round scores are not wiped. Set `enabled: false` to restore full autobid rules.

After the CFP patch, [`apply_in_season_postseason_weeks.py`](apply_in_season_postseason_weeks.py) assigns **Playoff** and **Bowls** weeks on `season_type=post-season` rows using `playoff_game_ids` in that JSON (including TBD matchups). The schedule viewer week filter uses those labels from `meta.week_labels`.
- **Seeding:** by resume margin (G6 still seed 12).

Pipeline: [`append_resume_playoff_eligibility.py`](append_resume_playoff_eligibility.py) after traditional eligibility in [`run_in_season_sim_pipeline.py`](run_in_season_sim_pipeline.py). Viewer `meta.sim_count` is 2000; leaderboard shows traditional vs resume playoff/title % separately.

## Preseason fade (Blended column)

`preseason_weight = (10 - min(games_played, 10)) / 10`

```
blended_margin = pre_wt * preseason + (1 - pre_wt) * algorithm_margin
```

| FBS games | Preseason wt | Algorithm wt |
|-----------|-------------|--------------|
| 0 | 100% | 0% |
| 5 | 50% | 50% |
| 10+ | 0% | 100% |

## Deploy

```powershell
git add data/*.json data/sim/
git commit -m "Update in-season data for week N"
git push
```

Render auto-redeploys from committed `data/` JSON.

## FBS coaching changes (`data/coaching_changes.json`)

Historical head-coaching changes from the end of the 2021 season through the 2025–26 offseason (incoming coaches for seasons **2022–2026**). Each row classifies the **outgoing** coach’s departure as **voluntary** (school initiated) or **involuntary** (coach initiated).

Source of truth: `data/coaching_changes_seed.csv`. Regenerate JSON after edits:

```powershell
python build_coaching_changes.py
```

Optional: re-bootstrap the seed from `scripts/bootstrap_coaching_changes_seed.py` (overwrites the CSV). Run `python test_coaching_changes.py` before commit.

Forward **Model B** preseason projections (`docs/preseason_regression.md`) add optional margin bumps when `carousel_cycle` matches the projected season (`cfb_rating/coaching_adjustment.py`). Regenerate with `python3 scripts/preseason_regression.py --predict-2027-only`.

## Pipeline scripts (in this repo)

| Script | Role |
|--------|------|
| `update_in_season_weekly.py` | Orchestrator |
| `build_cfb_fpi_games.py` | Rebuild 2026 FBS schedule from ESPN |
| `refresh_2026_schedule_scores.py` | ESPN scores + yards |
| `compute_in_season_rankings.py` | Weekly rankings |
| `run_in_season_sim_pipeline.py` | Monte Carlo sim stack |
| `add_fpi_sim_columns.py` | Per-season FPI draws |
| `add_sim_margins_preseason_simulation.py` | Expected margins |
| `simulate_cfb_games_preseason_simulation.py` | Game outcomes |
| `team_simulation_records.py` | Win totals |
| `cfb_conf_championship_odds.py` | Conf title odds |
| `cfb_2026_FBS_playoff_elig_v2.py` | Playoff eligibility |
| `cfb_playoff_odds_calc.py` | National title odds |
| `export_in_season_data.py` | Viewer JSON export |
| `build_coaching_changes.py` | `coaching_changes_seed.csv` → `coaching_changes.json` |
| `scripts/preseason_regression.py` | Model B forward rankings + coaching adjustment |

Shared libraries: `cfb_playoff_elig.py`, `cfb_playoff_odds.py`, `cfb_conf_championship.py`, `cfb_g6_playoff_points.py`, `cfb_espn_summary.py`, `cfb_game_corrections.py`, `cfb_rating/`.

## Previous years (archive tab)

The **Previous Years** tab serves committed JSON (`data/previous_years.json`) with **Overall** and **Resume** margins by week, using the same in-season formulas as the live model (no sims / forecast resume).

**One-time or refresh export (local machine, with `CFB_DATA_ROOT` data):**

```powershell
# One shot for archive seasons (bootstrap missing years, then export each):
python update_previous_years_archive.py --seasons 2007 2008 2009 2010 2011 2012 2013 2014 2015 2016 2017 2018 2019 2021 2022 2023 2024 2025

# Or per season:
python bootstrap_prior_season_data.py --season 2024
python export_previous_years.py --season 2024

# Model B preseason (2021–2025 archive; 2020 lag = ESPN FPI in data/espn_fpi_2020_by_team_id.json):
python scripts/write_preseason_model_blended.py --seasons 2021 2022 2023 2024 2025
python update_previous_years_archive.py --seasons 2021 2022 2023 2024 2025 --model-preseason

Use `--refetch-games` to replace existing ESPN game CSVs (e.g. after a bad bootstrap). Do **not** pass `--skip-yards` for archive export — yard totals drive the in-season algorithm.

# Or place Allen combined_FPI in CFB_DATA_ROOT/Preseason_YYYY_blended.csv instead of bootstrap ESPN FPI.
```

| File | Role |
|------|------|
| `data/preseason_blended/Preseason_YYYY_blended.csv` | Committed Model B anchor (`combined_FPI` = projected overall margin) |
| `cfb_2025_espn_games.csv` (under `CFB_DATA_ROOT`) | Completed FBS games with yards |
| `Preseason_2025_blended.csv` (data root) | Same anchor when mirroring locally |
| `cfb_2025_fbs_margin_ratings.csv` | Optional: 2025 team names / conferences |

Commit `data/previous_years.json` after export so Render picks up the tab without private CSVs.

Bootstrap groups everything after conference championship weekend (December bowls, CFP, January playoffs) into a single **Postseason** week so rankings and records reflect the full bowl/CFP path without separate weekly slices. Choose **Postseason** in the week dropdown for end-of-year Overall/Resume and W–L.

Display **Record** on Previous Years counts **all games for that FBS team** (including FCS opponents). Overall and Resume rankings still use **FBS vs FBS** games only.

Each season’s team list is **only schools in FBS that year** (`historical_team_conferences.json`), not the current 138-team map.

Conference badges use `data/historical_team_conferences.json` (ESPN standings by season, plus supplemental groups such as WAC for 2007–2012 and team-page fallback), not current `espn_cfb_teams_conferences.csv`. Regenerate with `python build_historical_team_conferences.py` and re-export prior seasons when memberships change.

## Conference championship tiebreakers

`cfb_conf_championship.compute_conf_results_by_sim` picks synthetic CCG
matchups with league rules in `cfb_conf_tiebreakers.py` (see also
`cfb_conf_standings.py` for per-sim context).

| Proxy | Use |
|-------|-----|
| **Resume margin** (per sim, from simulated season games) | CFP committee-style steps (American, Mountain West, CUSA, Sun Belt) |
| **Overall margin** (per-sim FPI) | SportSource / composite computer steps |
| **Capped margin** | SEC tiebreakers (±21 proxy per conf game, capped at 28) |

- **Power leagues** (SEC, Big Ten, ACC, Big 12): common-opponent chains, combined opponent conf win %, plus SEC capped margin and Big 12 total wins where specified.
- **Sun Belt**: East/West division champions from `cfb_data/sun_belt_divisions.json` (season-keyed); division tiebreakers then resume/overall.
- **Pac-12**: no conference championship game in the model (four-team league).
- **Draw/coin flip**: deterministic per sim column and conference via seeded RNG.

ESPN week-14 scheduled championship games still set finalists from the
schedule when both teams are known; partial TBD rows pin the known team
and run tiebreakers for the opponent.
