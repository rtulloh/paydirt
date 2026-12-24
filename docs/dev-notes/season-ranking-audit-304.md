# Issue #304: passing-defense signal chain

**Status:** Investigation complete on `feature/season-ranking-audit`; no chart
encoding change. This note records the stage-by-stage audit required by #304 and
does not claim historical fit or release certification for generated charts.

## Question

Passing-defense rankings compress substantially between source efficiency and
simulated chart outcomes. This investigation separates four possible causes:

1. Opponent adjustment in the generated profile.
2. The `0.8x` defensive passing-efficiency multiplier in
   `paydirt/chart_generator.py`.
3. Discrete placement of the requested shift into integer `defense.csv` cells.
4. Simulation leverage and single-season sampling noise.

The audit used 1977, 1983, 2024 and 2025 because those seasons have generated
charts and reproducible source input. The current-engine receipt was produced at
git head `6c3127fe44d053b4bae95596a900b4292e6c00ae` with engine fingerprint
`aae825bff3a6220bdb12b8cac67c5b5e5abdf5c22bff3292b4d76303e620e667`.
The 2025 data includes the #303 normalized-defense correction.

## Method

- **Source:** normalized season totals and regular-season play-by-play.
- **Profile:** ridge opponent adjustment with shrinkage 24.
- **Scaling:** `(profile passing YPA - 7.2) * 0.8` for the requested defensive shift.
- **Encoding:** weighted placement of the requested shift into the discrete
  passing-defense sub-rows, matching `paydirt/chart_generator.py`.
- **Simulation:** 32 chart-focused season repetitions with seed 8306, using the
  current game engine.
- **Ranking direction:** lower passing yards per attempt or lower defensive
  modifier is better.

The standalone audit script and receipts remain under ignored
`.ai-audits/season-ranking-audit/`; no private source or historical data was
added to unit tests or the repository.

## Source reproduction

All four seasons reproduce their manifests exactly: chart fingerprints, source
counts, field-goal and fumble ledgers, and every manifest input hash match with
zero mismatches.

| Season | Games | Source rows | Empirical outcomes | Field goals | Fumbles | Input hashes checked |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 1977 | 196 | 33,658 | 35,410 | 618 | 558 | 29 |
| 1983 | 224 | 39,354 | 40,871 | 771 | 702 | 29 |
| 2024 | 272 | 47,274 | 44,102 | 1,115 | 542 | 35 |
| 2025 | 272 | 46,452 | 44,238 | 1,088 | 458 | 35 |

The 1977 receipt uses the reviewed 1977 manifest policy
(`historical_fumble_class_proxy_v2`,
`historical_isolated_fumble_exclusions_v1` and the reviewed source scope).
1983 retains `diagnostic_fg_review=True`.

## Stage results

Spread is the across-team standard deviation in passing yards per attempt or, after
scaling, in defensive modifier units. The top/bottom columns are the number of
teams shared with the source five-team extremes.

| Season | Source SD | Profile SD | 0.8x requested shift SD | Encoded shift SD | Simulated chart SD |
| --- | ---: | ---: | ---: | ---: | ---: |
| 1977 | 0.527 | 0.492 | 0.394 | 0.386 | 0.214 |
| 1983 | 0.436 | 0.453 | 0.363 | 0.365 | 0.165 |
| 2024 | 0.418 | 0.405 | 0.324 | 0.333 | 0.213 |
| 2025 | 0.593 | 0.567 | 0.454 | 0.450 | 0.275 |

Ranking transitions show where order is lost:

| Season | Source to profile rho (top/bottom) | Profile to 0.8x rho | Requested to encoded rho | Encoded to chart rho (top/bottom) | Source to chart rho (top/bottom) | Per-repetition mean rho (range) |
| --- | --- | ---: | ---: | --- | --- | --- |
| 1977 | 0.920 (4/5, 5/5) | 1.000 | 0.9996 | 0.608 (2/5, 2/5) | 0.732 (2/5, 2/5) | 0.281 (-0.355 to 0.643) |
| 1983 | 0.920 (5/5, 4/5) | 1.000 | 0.9984 | 0.659 (3/5, 3/5) | 0.766 (3/5, 4/5) | 0.233 (-0.127 to 0.696) |
| 2024 | 0.882 (2/5, 3/5) | 1.000 | 0.9983 | 0.684 (2/5, 2/5) | 0.811 (1/5, 3/5) | 0.344 (0.060 to 0.592) |
| 2025 | 0.964 (4/5, 5/5) | 1.000 | 0.9989 | 0.930 (4/5, 4/5) | 0.929 (4/5, 4/5) | 0.517 (0.182 to 0.757) |

The `0.8x` scaling and encoding stages preserve rank order almost exactly. The
large drops occur in the source-to-profile opponent adjustment and, especially, in
the transition from the encoded shift to the simulated chart. The 32-repetition
aggregate is more stable than any single repetition; individual seasons can have
weak or negative correlation even when the encoded order is correct.

## Attenuation decomposition

| Season | Opponent adjustment SD ratio | 0.8x scaling ratio | Quantization SD ratio | Own-defense leverage (YPA/modifier) | Realized defense signal / source SD | End-to-end chart / source SD |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 1977 | 0.934 | 0.800 | 0.980 | 0.415 | 0.304 | 0.406 |
| 1983 | 1.040 | 0.800 | 1.007 | 0.400 | 0.336 | 0.380 |
| 2024 | 0.968 | 0.800 | 1.028 | 0.489 | 0.389 | 0.509 |
| 2025 | 0.957 | 0.800 | 0.992 | 0.509 | 0.387 | 0.464 |

The realized-defense signal is the own-defense contribution to chart variance;
the end-to-end ratio also includes schedule opponent-offense variation and
simulation noise, so the factors are not expected to multiply directly to the
end-to-end ratio.

The simulation regression of chart passing-defense YPA on own encoded shift and
the average opposing passing offense produced:

- Own-defense shift coefficient: 0.400–0.509 YPA per modifier unit.
- Opposing-offense coefficient: 0.844–1.010 YPA per modifier unit, roughly twice
  the own-defense leverage.
- R-squared: 0.630–0.874; residual SD: 0.101–0.105.
- Realized own-defense signal share of chart SD: 74.8%–88.3%.

The opposing-offense coefficient is not a defect by itself: a team's chart
outcomes depend on both its defense and the offenses it faces. It does mean that
single-season chart rankings contain substantial schedule and sampling variance.

## Quantization findings

The encoded passing-defense cells are intentionally discrete modifier steps:

- Unique encoded signatures: 25/28 (1977), 20/28 (1983), 23/32 (2024), 24/32
  (2025). Final chart signatures are 27/28, 27/28, 31/32 and 30/32.
- Across 150 passing-defense cells, 101 vary by at least one modifier unit in
  every season. Cells varying by at least two units number 50 (1977) and 101
  (1983, 2024, 2025); 1977 has a maximum range of three units, while the other
  seasons have a maximum of two.
- Quantization changes SD by at most 2.8% and preserves profile-to-encoded
  Spearman correlation at 0.9983–0.9996 with 5/5 top and bottom-five overlap.

Discrete signatures are a board-game encoding constraint, not the primary source
of ranking compression. The final chart also includes sack and interception
adjustments, which explains why final signatures are more numerous than the
efficiency-only signatures.

## Decision

**Opponent adjustment is intended design.** It removes schedule and opponent
context before encoding; the source-to-profile reordering (rho 0.882–0.964) is a
deliberate modeling choice, not a bug.

**The 0.8x passing multiplier is intentional calibration, not an accidental
implementation error.** It has been present since the calibrated historical
generator commit `fbef65a` and matches the continuous target-shift design in
`docs/dev-notes/statistical-chart-generator.md`. Its original rationale is not
documented in detail, so this audit records the gap but does not change the
encoding here.

**Quantization is not the primary bottleneck.** It preserves order and spread
within the expected discrete-cell limits.

**Simulation leverage and single-season sampling are the largest compression and
noise source.** Own-defense signal is roughly half as influential as opposing
offense in the regression, and a single 32-repetition audit can still contain
weak individual-season rankings.

No production or chart change is recommended within #304. If a future experiment
is authorized, it should be a separate bounded issue that compares the current
0.8x passing-defense multiplier with a small set of alternatives (for example, a
pass-only 0.9x or 1.0x shift), uses synthetic/public-2026 regressions and the full
chart qualification gates, and re-runs the ranking audit and gameplay regression
before any merge decision. Changing the encoding also changes scoring and game
balance, so it must not be tuned from ranking correlation alone.

Because no chart bytes changed, no post-change ranking rerun is required. The
32-repetition current-engine receipt is the confirmation baseline for this issue.

## Follow-ups

- #305 traces passing-offense ranking outliers team by team.
- #306 turns this audit into a repeatable QA receipt.
- #307 verifies manifest provenance and adds volume metrics alongside YPA.
