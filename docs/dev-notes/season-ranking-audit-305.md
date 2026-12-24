# Issue #305: passing-offense ranking outliers

**Status:** Investigation complete on `feature/season-ranking-audit`; no
production, engine, or chart change. This note records the stage-by-stage audit
required by #305 and does not claim historical fit or release certification for
generated charts.

## Question

Passing offense is the least stable ranking category in the season rankings
audit. The issue named these outliers:

- 1983: Patriots, Jets, Buccaneers, Saints and Bills moved substantially, with
  the Patriots and Jets crossing in opposite directions.
- 1977: Steelers, Bills and Broncos moved substantially.
- 2025: Rams and Packers moved substantially.

The issue asked whether pass-column rebalancing, empirical-event calibration,
or chart play calling explains the shifts, and whether the cause is a bug or
expected modeling. This audit traces source totals, opponent adjustment,
empirical calibration, discrete allocation, chart layout, and simulated chart
results for all four seasons.

The current 32-repetition receipt at git head
`6c3127fe44d053b4bae95596a900b4292e6c00ae` and engine fingerprint
`aae825bff3a6220bdb12b8cac67c5b5e5abdf5c22bff3292b4d76303e620e667` is the
confirmation baseline. Its 1983 values (rho 0.6415, top/bottom overlap 2/5 and
2/5) differ slightly from the issue text (0.644, 3/5 and 1/5) because the issue
was written from an earlier audit revision; the current receipt is used
throughout.

## Method

The trace ran on 1977, 1983, 2024 and 2025 with seed 8306 and the manifest's
shrinkage (24), calibration profile, missing-source feature defaults, neutral
pressure model, and any approved gain normalization. Each stage is defined as
follows:

| Stage | Meaning |
| --- | --- |
| `source_normalized` | Normalized source passing yards / attempts (each team's actual play mix). |
| `source_pbp` | Raw classified PBP pass outcomes with known numeric yards (actual play mix). |
| `source_pbp_reference` | Raw PBP outcomes grouped by chart column and weighted by the chart's fixed reference call mix. |
| `additive_profile` | Ridge offense effect plus league baseline, shrinkage 24. |
| `adjusted_pool` | Opponent-adjusted empirical pass sample (actual play mix). |
| `adjusted_pool_reference` | Opponent-adjusted empirical outcomes weighted by the fixed reference call mix. |
| `baseline_chart` | Aggregate `_generate_offense` chart resolved under the neutral defense and reference mix. |
| `calibrated_outcomes` | Output of `_calibrate_empirical_pass_events` before discrete allocation. |
| `quantized_columns` | Empirical columns after `_empirical_column` dice-mass allocation, before layout. |
| `quantized_chart` | Allocated columns (with any approved gain normalization) resolved under neutral defense. |
| `actual_chart` | Published chart resolved under neutral defense and reference mix. |
| `simulated` | 32-repetition chart-focused season aggregate from the current receipt. |

The fixed reference call mix is screen 8, short 22, medium 16, long 6 and
te_short_long 4, matching the generator and audit convention. Formations use
weights 22/12/16/20/14/16. `known_yards_per_attempt` is the common metric;
explicit touchdown cells, breakaway-only secondary branches, and unresolved
fumbles are excluded from known numeric yards and reported through event rates
instead. The 1983 charts contain no explicit `TD` cells, so their numeric
yardage includes reaching the end zone by distance.

The trace is a standalone ignored script at
`.ai-audits/season-ranking-audit/pass_outlier_trace.py`; its receipts remain
under ignored `.ai-audits/season-ranking-audit/`. No private source or
historical data was added to unit tests or the repository.

## Exact reproduction

Before trusting stage attribution, the trace regenerates every team through
the real `generate_team_charts` entry point with the manifest's inputs and
compares all eleven offense columns cell-for-cell with the published season
charts. Every team and column reproduced exactly:

| Season | Teams | Offense columns checked | Mismatched cells |
| --- | ---: | ---: | ---: |
| 1977 | 28 | 308 | 0 |
| 1983 | 28 | 308 | 0 |
| 2024 | 32 | 352 | 0 |
| 2025 | 32 | 352 | 0 |

The earlier investigation draft compared pre-layout `_empirical_column` output
against final charts and therefore missed missing-source out-of-bounds marker
modeling, primary rebalancing, and layout dispersal. That mismatch was in the
diagnostic script, not in the generator. With the real generation path, no
generator drift or source-classification drift remains.

## Four-season stage transitions

Values are Spearman rho and top-5/bottom-5 overlap (higher passing YPA is
better). The chart's own reference mix is used for the chart-side stages.

| Transition | 1977 | 1983 | 2024 | 2025 |
| --- | --- | --- | --- | --- |
| Source normalized → source PBP | 0.987 (4/4) | 0.997 (4/5) | 0.997 (5/5) | 0.992 (5/4) |
| Source PBP → source reference mix | 0.915 (3/5) | 0.924 (3/5) | 0.942 (4/5) | 0.852 (3/3) |
| Source reference → adjusted reference | 0.965 (4/5) | 0.980 (5/4) | 0.986 (4/5) | 0.951 (4/3) |
| Adjusted reference → calibrated outcomes | 0.914 (3/4) | 0.848 (4/2) | 0.918 (4/3) | 0.883 (4/3) |
| Baseline chart → calibrated outcomes | 0.818 (3/3) | 0.661 (3/1) | 0.803 (3/3) | 0.643 (3/3) |
| Calibrated outcomes → quantized columns | 0.989 (5/5) | 0.989 (5/4) | 0.990 (4/5) | 0.959 (5/4) |
| Quantized columns → resolved chart | 0.967 (4/4) | 0.984 (5/5) | 0.920 (3/4) | 0.968 (5/4) |
| Resolved chart → actual chart | 1.000 (5/5) | 1.000 (5/5) | 1.000 (5/5) | 1.000 (5/5) |
| Calibrated outcomes → actual chart | 0.961 (4/4) | 0.974 (5/4) | 0.927 (4/4) | 0.919 (5/4) |
| Source normalized → actual chart | 0.872 (3/4) | 0.668 (1/2) | 0.940 (4/4) | 0.601 (3/3) |
| Actual chart → simulated | 0.899 (4/4) | 0.931 (4/4) | 0.977 (5/5) | 0.955 (5/3) |
| Source normalized → simulated | 0.714 (3/4) | 0.641 (2/2) | 0.954 (4/4) | 0.595 (3/3) |

The 32-repetition receipt reports the same source-to-simulated values:
1977 0.7137 (3/4), 1983 0.6415 (2/2), 2024 0.9542 (4/4) and 2025 0.5949
(3/3). Per-repetition mean rho ranges from 0.4125 (1983) to 0.8081 (2024), so
single-season sampling remains a substantial part of the simulated result.

The largest rank loss is not in chart allocation, defense resolution, or
layout. It is concentrated in two deliberate modeling steps: weighting source
outcomes by the chart's fixed reference mix instead of each team's actual play
mix, and mixing baseline aggregate event rates with empirical resolved-gain
shapes in `_calibrate_empirical_pass_events`.

## 1983 named outliers

Rank is among 28 teams (1 = best). The current receipt's source-to-simulated
numbers are shown alongside the traced chart-side stages.

| Team | Source rank / YPA | Reference-mix rank / YPA | Adjusted reference YPA | Calibrated rank / YPA | Chart rank / YPA | Simulated rank / YPA |
| --- | --- | --- | ---: | --- | --- | --- |
| Patriots | 11 / 7.38 | 19 / 6.34 | 6.18 | 27 / 9.24 | 27 / 6.72 | 26 / 6.73 |
| Jets | 23 / 6.69 | 14 / 6.65 | 6.53 | 11 / 10.52 | 13 / 7.51 | 8 / 7.47 |
| Buccaneers | 24 / 6.61 | 24 / 6.24 | 6.38 | 15 / 10.02 | 14 / 7.33 | 14 / 7.22 |
| Saints | 26 / 6.55 | 25 / 6.12 | 6.13 | 16 / 9.98 | 18 / 7.14 | 17 / 7.05 |
| Bills | 28 / 6.02 | 28 / 5.61 | 5.69 | 21 / 9.53 | 20 / 7.06 | 21 / 6.93 |
| Redskins | 2 / 8.13 | 2 / 7.64 | 7.45 | 9 / 10.68 | 7 / 7.94 | 11 / 7.32 |
| Bears | 4 / 7.74 | 6 / 7.22 | 7.15 | 10 / 10.59 | 12 / 7.55 | 15 / 7.20 |
| Packers | 1 / 8.91 | 1 / 7.68 | 7.63 | 1 / 11.89 | 1 / 8.62 | 1 / 8.00 |

The Patriots' and Jets' trajectories reproduce the direction reported in the
issue. The issue reported Patriots 11 → 28 and Jets 23 → 7 from an earlier
audit revision; the current receipt is Patriots 11 → 26 and Jets 23 → 8.

## Mechanism findings

### 1. Fixed reference mix versus team play mix (expected modeling)

The source ranking uses each team's actual pass depth and play-selection mix.
The chart ranking evaluates every team under the same reference call mix. That
change alone moves 1983 rho from 0.997 to 0.924 and reverses the Patriots/Jets
ordering before calibration:

- Patriots empirical column YPAs: screen 4.10, short 3.22, medium 9.08, long
  12.03 on 62/156/203/76 classified attempts.
- Jets empirical column YPAs: screen 5.16, short 4.27, medium 8.64, long 11.02
  on 99/239/235/69 classified attempts.

The Patriots' source YPA advantage came from a heavier share of medium and
long attempts; the Jets are more efficient in the heavily weighted screen,
short and long columns. Under the fixed reference mix, the Patriots fall from
7.38 to 6.34 and the Jets move from 6.69 to 6.65, crossing the Patriots. This
is not a calibration bug: a depth-column chart cannot encode a team's
play-calling distribution, and the audit intentionally measures chart
potential under a common call mix.

The same effect appears in every season: source-PBP to source-reference-mix rho
is 0.852–0.942. It is especially large in 2025 (0.852), where Rams and Packers
move from source 4/5 to reference-mix 6/7.

### 2. Empirical event calibration (intended, dominant residual reorder)

`_calibrate_empirical_pass_events` preserves the empirical shape of resolved
yards and fumbles, scales resolved yards by the calibrated
`pass_yard_multiplier` (1.55 for 1983), and replaces empirical
incomplete/interception/pressure/penalty rates with baseline column rates
derived from team aggregate stats and the aggregate engine calibration. The
docstring records the design intent: aggregate statistics already encode
team-level event rates, while empirical data supplies the resolved-gain shape,
avoiding double-counting the average defense chart.

That mixing is where most of the remaining rank movement occurs:

- Adjusted reference pool to calibrated outcomes rho is 0.848–0.918.
- Baseline aggregate chart to calibrated outcomes rho is 0.643–0.818.
- 1983 calibrated outcomes are 9.24 for the Patriots and 10.52 for the Jets,
  compared with adjusted reference values of 6.18 and 6.53. The per-team
  baseline completion rate amplifies the reference-mix ordering: the Jets'
  aggregate completion rate is 59.0% versus 53.4% for the Patriots, so the
  baseline columns assign higher completion rates to the Jets in every depth
  column (for example, long pass 0.59 vs 0.52 and short pass 0.81 vs 0.78).
- The 1983 profile's `pass_completion_adjustment` of -0.06 and
  `pass_yard_multiplier` of 1.55 are applied uniformly; they change scale, not
  rank, except through column-specific event rates.

This is expected behavior of the documented calibration design. The audit did
not find an implementation error, unit mismatch, stale seed, or off-by-one in
the calibration path.

### 3. Allocation, defense resolution and layout preserve order

- `_empirical_column` quantization preserves calibrated order (rho 0.959–0.990).
- Resolving allocated columns under the neutral defense preserves order
  (rho 0.967–0.984 for 1977/1983/2025). The 2024 value (0.920) also includes
  the approved per-team gain normalization, which is an intentional calibrated
  transform in that season.
- `rebalance_primary_allocation`, missing-source out-of-bounds marker modeling,
  and `disperse_primary_layout` change no pass-YPA ordering: resolved chart to
  actual chart rho is 1.000 in all four seasons (top and bottom overlap 5/5).

The apparent score attenuation from calibrated outcomes to final chart is the
neutral defense's priority-chart modification, which subtracts or overrides
yards for every team under the same reference conditions; it reduces spread
but preserves ordering.

### 4. Simulation and play calling add secondary variance

Actual chart to simulated chart rho is 0.899 (1977), 0.931 (1983), 0.977
(2024) and 0.955 (2025). The simulation uses chart-focused AI play selection,
which can call stronger columns more often, plus 32-repetition sampling and
opponent-defense variance. This explains the residual second-order moves, such
as Jets 13 → 8 and Redskins 7 → 11 in 1983 and Bills 16 → 3 in 1977. It does
not explain the larger source-to-chart rank loss, which is already present in
the calibration stage.

## Bug versus expected modeling

**No bug was found.** The generated charts reproduce cell-for-cell for all four
seasons from the manifest inputs. The ordering shifts are explained by three
deliberate, documented model choices:

1. A fixed reference call mix for chart evaluation rather than source play
   selection.
2. Opponent adjustment with shrinkage 24.
3. Empirical resolved-gain shape combined with aggregate baseline event rates
   and the calibrated `pass_yard_multiplier`.

The earlier draft's chart mismatch was a diagnostic-script comparison error
(pre-layout allocations versus final layout), now fixed by regenerating through
`generate_team_charts` and comparing every cell. It was not a production
defect.

## Decision and fix proposal

**No production, engine, or chart change is recommended in #305.** Released
1983 (and 1977/2024/2025) chart bytes must not be edited to improve rank
correlation, and `pass_yard_multiplier` or calibration event rates must not be
tuned from this audit alone; those changes alter scoring, game balance and
release qualification.

Two bounded follow-ups are recorded rather than implemented here:

1. **#306 QA receipt:** report the source reference-mix comparator next to the
   actual-mix source and the chart values, and label source-to-reference-mix
   movement as play-mix sensitivity. This prevents future reviews from
   misreading expected fixed-mix shifts as chart defects.
2. **Future design issue (only if the owner wants closer alignment):** evaluate
   calibrating per-column completion/interception rates from empirical column
   observations instead of aggregate baseline rates. That would be a new
   modeling contract with test-first synthetic or `seasons/2026` regressions,
   full chart qualification gates, gameplay/AI regression and a new review of
   the double-counting tradeoff. It is not authorized by #305.

## Validation and rerun status

No production code or chart bytes changed, so the 32-repetition current-engine
receipt remains the confirmation baseline (1977 0.7137, 1983 0.6415, 2024
0.9542, 2025 0.5949; top/bottom overlap as listed above). The four-season trace
was rerun after the diagnostic fixes and reproduced every chart cell exactly.

## Follow-ups

- #306 turns this analysis into a repeatable QA receipt with source identity,
  engine fingerprint and clear raw-source/reference-mix reporting.
- #307 verifies manifest provenance and adds volume metrics alongside YPA.
