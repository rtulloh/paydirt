# 2025 team tendencies and coach-assist POC

**Status:** Implemented in the CLI and browser UI and merged into `main` for
the v1.14.7 release. Multi-seed calibration, source validation, automated
CLI/UI contract tests, CLI manual play-testing, and browser UI play-testing
(Easy difficulty with Full Coach Assist) are complete. Historical-era profiles
remain neutral until a reviewed data path exists. Released season charts and
`team.yaml` metadata are unchanged.

## Question

Some NFL teams consistently favor the run over the pass, some defenses
consistently favor the blitz over a more traditional rush, and teams build around
different base fronts (3-4 vs 4-3). Can Paydirt represent that team personality
as a team property, separate from CPU difficulty and from player coach assist,
so that:

- the computer plays in character at every difficulty without losing the
  difficulty-based coaching skill layer;
- human players, especially in Easy and Medium, get useful identity-based
  coaching hints without turning the game into a chart-odds solver; and
- existing seasons and neutral behavior remain untouched?

## 2025 source data and definitions

Offense comes from the 2025 nflverse regular-season play-by-play (the local
ignored file under `.ai-audits/chart-generation/2025-source/`). Neutral offensive
situations are win probability 20-80% in Q1-Q3, excluding the final two minutes
of Q2; kneels and spikes are excluded. From that sample:

- `neutral_pass_rate`: share of neutral `run`/`pass` plays that are passes.
- `first_down_run_rate`: run share among 1st-and-10 plays (kneels/spikes
  excluded).
- `proe`: mean pass rate over expected in neutral situations, in percentage
  points. It is retained for analysis but omitted from coach-assist summaries.

Defense comes from the Pro-Football-Reference 2025 advanced defense team table
(`opp.htm`, retrieved 2026-12-16). PFR defines `Bltz%` as the share of opponent
dropbacks blitzed with 5+ rushers or a defensive back rushing the quarterback,
and `Prss%` as the share of opponent dropbacks with pressure (hurries +
knockdowns + sack plays; sack plays include sacks and assists). PFR attributes
the underlying charting inputs to Sportradar. The builder script refuses
incomplete or non-finite team sets rather than silently dropping teams.

Base front is a curated 2025 team-level alignment mapping: 16 teams use a base
3-4 (3 DL, 4 LB, 4 DB) and 16 use a base 4-3 (4 DL, 3 LB, 4 DB). It is a broad
identity label, not per-snap package usage; modern nickel and dime sub-packages
are not encoded. The runtime accepts `3-4`/`4-3` and the explicit `3-4-4`/`4-3-4`
aliases and normalizes them to the shorter form.

The 2025 base-front split used by the POC is:

- **Base 3-4:** Cardinals, Falcons, Ravens, Panthers, Broncos, Chiefs, Chargers,
  Rams, Dolphins, Vikings, Giants, Eagles, Steelers, Seahawks, Buccaneers, Titans.
- **Base 4-3:** Bills, Bears, Bengals, Browns, Cowboys, Lions, Packers, Texans,
  Colts, Jaguars, Raiders, Patriots, Saints, Jets, 49ers, Commanders.

The 32-team baselines are the unweighted mean across teams:

| Metric | 2025 baseline |
|--------|---------------|
| Neutral pass rate | 0.5374 |
| First-and-10 run rate | 0.5258 |
| Blitz rate | 0.2435 |
| Pressure rate | 0.2270 |

## Normalized tilts and identities

The runtime stores bounded tilts in `[-1, 1]` instead of raw rates so every
downstream consumer has a consistent scale:

- `run_bias = clamp((baseline.neutral_pass_rate - team.neutral_pass_rate) / 0.10, -1, 1)`
  with a 0.015 deadband so teams essentially at league average stay neutral.
- `blitz_bias = clamp((team.blitz_rate - baseline.blitz_rate) / 0.10, -1, 1)`
  with a 0.005 deadband.

Identities use a `+/-0.35` threshold:

- Offense: `run_first` (`run_bias >= 0.35`), `pass_first` (`run_bias <= -0.35`),
  otherwise `balanced`.
- Defense: `blitz_heavy` (`blitz_bias >= 0.35`); below `-0.35`,
  `four_man_pressure` when pressure rate is above baseline plus 0.015, otherwise
  `coverage_first`; otherwise `balanced`.

### 2025 distribution

- Offense: 7 `pass_first`, 6 `run_first`, 19 `balanced`.
- Defense: 8 `blitz_heavy`, 6 `coverage_first`, 4 `four_man_pressure`, 14
  `balanced`.

Examples that show the range:

- Cardinals offense: 62.3% neutral pass rate (PROE +6.3), `run_bias` -0.86,
  `pass_first`.
- Jets offense: 44.3% neutral pass rate, `run_bias` +0.94, `run_first`.
- Vikings defense: 44.3% blitz and 28.1% pressure, `blitz_bias` +1.0,
  `blitz_heavy`.
- Rams defense: 17.7% blitz but 26.3% pressure, `blitz_bias` -0.66,
  `four_man_pressure`.
- Bengals defense: 16.6% blitz and 20.9% pressure, `blitz_bias` -0.77,
  `coverage_first`.

Team assignments by identity:

- `pass_first`: Bengals, Broncos, Cardinals, Chargers, Colts, Jaguars, Rams.
- `run_first`: Buccaneers, Commanders, Giants, Jets, Panthers, Ravens.
- `blitz_heavy`: Broncos, Browns, Buccaneers, Chiefs, Dolphins, Falcons,
  Steelers, Vikings.
- `coverage_first`: 49ers, Bengals, Chargers, Eagles, Raiders, Texans.
- `four_man_pressure`: Packers, Rams, Seahawks, Titans.

The remaining teams are `balanced` on that side of the ball.

## What the POC implements

### Sidecar configuration and neutral default

- `config/team-tendencies/2025.yaml` stores schema version, source definitions,
  league baselines, per-team offense/defense rates, and 2025 base fronts.
- `paydirt/team_tendencies.py` loads the profile from the season directory name
  (`seasons/2025/<Team>`). Missing files, malformed YAML, unsupported schema,
  invalid rates/front values, and unknown teams return a neutral profile and
  never raise during gameplay.
- `chart_loader.load_team_chart()` attaches the profile to `TeamChart.tendencies`.
  No chart CSV or `team.yaml` was modified, so released chart identity is intact.
- Neutral profiles mean zero personality bias: they take the same
  identity-dependent branches and seeded RNG streams as before. The shared
  opponent tracker's conservative bands (Finding 2) and the
  obvious-passing-down weighted mix are baseline behavior for every team, not a
  personality tilt.

### Shared policy beneath CPU difficulty

`paydirt/tendency_policy.py` is the single bounded interpretation of a team
profile for both `ComputerAI` and `EasyModeHelper`. It owns the run/pass shift,
run-weight and Blitz-weight factors, the Hard opponent-model Blitz blend, and the
conservative human defensive recommendation. Team personality is therefore one
property rather than two independently drifting interpretations.

`ComputerAI.set_team()` uses that policy at every difficulty. Difficulty
continues to govern precision, aggression, team-strength usage, and Hard's chart
and opponent-model analysis; personality only adds a bounded prior:

- Easy/Medium offense: all list-based situational choices (early downs, third
  down, clock-killing, red-zone/goal-line, fourth-down conversions, and
  last-possession attempts) apply a `0.15 * run_bias` run-probability shift while
  preserving the within-category mix. For a profiled offense, the identity owns
  the early-down mix and Medium's legacy chart-strength shift is set to zero so
  it cannot cancel the identity. Unprofiled Medium teams retain the
  chart-strength adjustment. The hurry-up fallback uses a smaller
  `exp(0.25 * run_bias)` early-down run weight factor when no chart-strategy
  model is active.
- Easy/Medium defense: lists containing Blitz weight it by
  `2^(1.0 * blitz_bias)`. Lists without Blitz and the neutral path keep the
  legacy draw.
- Hard offense: run weights are multiplied by `exp(0.50 * run_bias)`, including
  the strategy-based hurry-up weights.
- Hard defense: Blitz share in the model weights moves by at most 20 percentage
  points at full identity, capped at 35%; the opponent model remains the primary
  read. Profiled defenses with a non-zero Blitz tilt sample the full bounded
  weight map on model calls, so the Blitz share is realized instead of capped by
  the legacy second-choice roll; neutral, zero-Blitz, and unprofiled teams keep
  that rank-based path on ordinary downs, while obvious passing downs use the
  bounded weighted mix for every defense. Late-trailing defense uses half the
  tilt.

The tilt values and caps are intentionally small. The intent is recognisable
identity, not a forced ratio or an override of down-and-distance coaching.

### Base front scope

The 2025 `base_front` label is descriptive scouting identity only. Paydirt's
`A`-`F` defensive calls are tactical formations rather than personnel fronts,
so base front does not alter chart odds or CPU formation weights and is not
folded into `blitz_bias`. Coach assist shows it in the defense summary and, when
no stronger blitz/coverage identity is present, uses it for the broad coaching
line. A front-aware engine mechanic would be a separate design step.

### Coach assist independent of difficulty

`resolve_coach_assist_level(difficulty, coach_assist)` supports `off`, `hints`,
`full`, and `auto`:

- `auto` preserves legacy defaults: Easy gets `full`, Medium/Hard get `off`.
- Explicit values override difficulty, so a Hard game can use `hints` or a
  Medium game can use `full`.
- `--coach-assist` is accepted by `--play` and `--load`, and the interactive menu
  asks after difficulty.

`EasyModeHelper` now accepts the opponent chart and assist level. It provides:

- own and opponent identity scouting with coaching advice;
- 2025 base-front scouting (3-4/4-3) as broad team context;
- observed opponent offense by broad situation class (only executed, visible
  calls);
- observed CPU defensive formations and a blitz rate once three calls exist;
- a conservative defensive recommendation from the shared policy: Standard (`A`)
  remains the balanced early-down default, Short Yardage (`B`) is reserved for 2
  yards or fewer, Short Pass (`D`) starts at 2nd/3rd-and-6, and Long Pass (`E`)
  starts at 3rd-and-8 (3rd-and-7 stays Short Pass). Blitz (`F`) is offered only
  on a clear pressure down (3rd-and-6+ or 2nd-and-10+) when the human defense has
  a blitz-heavy profile. On neutral early downs, profiled opponents combine 75%
  game-long observed pass share in the current situation class with 25% identity
  once at least three observations exist, matching the briefing's three-play
  display threshold; a displayed share above 60% leans Short Pass (`D`), while a
  displayed 40-60% mix and a run-leaning sample stay Standard (`A`). Bands use
  the displayed whole percent, so a rounded 60% stays Standard. The full-game
  share prevents a short recent streak from disagreeing with the displayed
  sample, and Spread (`C`) is no longer the default for a balanced mix.
  Unprofiled opponents use the same displayed game-long share without an
  identity prior, so the briefing and default agree; otherwise Standard remains.
  The
  recommendation appears as the defensive prompt default on every defensive call
  while the helper is active rather than as a separate `Recommended:` line;
- control-aware situation/clock advice without chart estimates in `hints` mode,
  naming timeouts, no-huddle, sideline, in-bounds, spike, and defensive-timeout
  controls when the two-minute or late-game window applies, with the concise
  clock `Tip:` continuing on each play prompt after the one-shot panel hides;
- ordered offensive play selection in both `hints` and `full` modes, using the
  shared bounded run/pass identity prior and a recency discount across all
  same-side calls, with an extra discount when the down/distance band matches.
  This keeps the coach leaning toward the team's style without fixating on one
  play or alternating between two calls for an entire game. The top suggestion
  is recalculated for the offense prompt default on every call while coach
  assist is active and is not repeated as a separate `Recommended:` tip. Only
  `full` displays the numeric chart estimates, and the ordering does not change
  them. The browser play grid marks the top three suggestions (`Default`,
  `Coach 2`, `Coach 3`) with target rates while the compact briefing keeps only
  the top suggestion;
- a goal-line preference that ranks run plays ahead of passes inside the
  opponent's 5-yard line, defaults to QB Sneak (`Q`) at 1 yard to go in both
  assist levels, and adds a matching situation tip;
- a fourth-down chart-aware special-teams default (Field Goal when offered and
  the kicking team's chart make probability is at least 35%, otherwise Punt)
  carried by the prompt default in both `hints` and `full` modes instead of a
  chart play, with the classic 45-yard fallback only when chart probability is
  unavailable;
- chart-backed field-goal presentation: the statistical kick length (yards to
  goal + 17) is displayed with the chart make percentage on Easy always, Medium
  for borderline kicks (15-70%), Hard `full`, and hidden on Hard `hints`;
  explicit attempts below 15% warn and confirm (0% reports the chart cannot
  support the kick), regardless of difficulty or assist mode.

The verbose panel displays automatically once when the human's side of the ball changes,
at the start of the second half or overtime, and on the first human snap after a
resume, then disarms so it does not clutter every play. During that prompt the
defensive recommendation is carried by the Enter default, and the top ordered
offensive suggestion is carried by the offense Enter default in both `hints`
and `full` modes.
The advice does not expire with the panel: those defaults are recalculated on
every call while the helper is active, and time-sensitive clock guidance is
repeated as a concise `Tip:` while the two-minute or late-game window applies.
`hints` withholds the numeric chart estimates while `full` displays them, but
the ordered default is shared so hints never falls back to a single repeated
play. Fourth down defaults to a chart-supported field goal (at least 35% chart make)
or punt rather than a chart play in both modes. `Z` shows the panel
again on demand at offense or defense play selection whenever a helper is
present, independent of difficulty, and remains one-shot. With assist `off`, no
panel, `Z` option, or recommendation default is present. Opponent play-streak warnings
are drive-scoped and reset when possession changes or a new drive starts after
a score (including an onside recovery), while game-long observation totals
remain available for the displayed situation share.

## Source validation and multi-season shrinkage

The initial POC values were checked against the live PFR 2025 `opp.htm` table on
2026-12-16. Two defensive values had changed since the embedded snapshot:
Detroit blitz `20.8 -> 21.9` and Philadelphia blitz `17.1 -> 18.2`; both pressure
values stayed unchanged at `24.1` and `23.6`. The unweighted 32-team blitz
baseline moved from `0.2428` to `0.2435`. Neither team changed identity (Detroit
remains `balanced`; Philadelphia remains `coverage_first`).

The builder now carries verified 2024 and 2025 PFR defense tables and selects
the table by requested season. A local 2024 backtest sidecar was generated under
ignored `.ai-audits/team-tendencies-2024-backtest.yaml`; it is not shipped in
`config/team-tendencies/`.

Using local 2024 nflverse play-by-play and the PFR 2024/2025 tables, year-over-year
stability is modest:

| Metric | Pearson r | Spearman rho | OLS slope (2025 ~ 2024) |
|--------|-----------|--------------|--------------------------|
| Offense neutral pass rate | +0.209 | +0.139 | +0.202 |
| Offense first-and-10 run rate | +0.442 | +0.413 | +0.348 |
| Offense PROE | +0.214 | +0.184 | +0.208 |
| Defense blitz rate | +0.524 | +0.401 | +0.517 |
| Defense pressure rate | +0.499 | +0.397 | +0.564 |

Only 12/32 offensive identities and 11/32 defensive identities matched across
the two seasons. The 2024 defense split was 8 `blitz_heavy`, 10
`coverage_first`, 14 `balanced`, and 0 `four_man_pressure`; the 2025 split was 8,
6, 14, and 4. No team retained `four_man_pressure` in both seasons.

Shrinking 2025 toward 2024 collapses differentiation rather than producing a
stable long-term identity:

- 20% prior weight reclassifies 5 offenses and 4 defenses; the offense split
  becomes 22 balanced, 4 pass-first, 6 run-first.
- 25% prior weight reclassifies 8 offenses and 4 defenses; the offense split
  becomes 25 balanced, 3 pass-first, 4 run-first.
- 50% prior weight leaves 26 balanced, 3 pass-first, and 3 run-first offenses.

**Recommendation:** keep 2025-only profiles as the default for the 2025 team
edition and preserve the raw season metrics for coach-assist text. Do not ship
multi-season shrinkage by default. Treat `four_man_pressure` as low-confidence
until more seasons confirm it, and keep any 2024 profile or backtest opt-in.

## Multi-seed calibration

The calibration below is from the initial POC build, before the post-g05 Medium
correction. Medium's profiled runs in the table still include the legacy
chart-strength shift, so they should be re-run after the identity-owned Medium
change before treating those Medium deltas as final.

The initial personality bounds were tested with neutral versus profiled 2025
generated seasons in the AI audit harness. Each difficulty ran 32 teams x 16
weeks x 3 seeds = 768 games for both modes (`--neutral-tendencies` as the
control); all 768 games passed in each of the six runs. The calibration then
raised Hard from `exp(0.35 * run_bias)` and a 12-point blitz prior to
`exp(0.50 * run_bias)` and a 20-point prior. Easy and Medium constants stayed
unchanged.

Correlation between each team's profile bias and its observed change from the
neutral run:

| Difficulty | `run_bias` vs early-down run delta | `blitz_bias` vs all defensive blitz delta |
|------------|------------------------------------|-------------------------------------------|
| Easy | +0.973 | +0.964 |
| Medium | +0.946 | +0.974 |
| Hard | +0.966 | +0.890 (early-down +0.789) |

Identity deltas (profiled season minus neutral, percentage points):

| Difficulty | `run_first` offense | `pass_first` offense | `blitz_heavy` defense | `coverage_first` defense | `four_man_pressure` defense |
|------------|---------------------|----------------------|-----------------------|--------------------------|-----------------------------|
| Easy | +8.5 | -9.0 | +6.5 all / +8.0 early | -4.4 all / -5.3 early | -4.3 all / -4.3 early |
| Medium | +8.9 | -7.8 | +5.8 all / +7.1 early | -5.1 all / -5.8 early | -4.7 all / -4.5 early |
| Hard | +5.5 | -4.8 | +7.6 all / +8.7 early | -1.8 all / -0.1 early | -2.0 all / +0.0 early |

Balanced teams stay within 1 percentage point at every difficulty. Hard's
opponent model remains the dominant defensive read: its model Blitz weight
averages 11.9% with profiles versus 0% in the neutral control, but formation
branch shares still shift with the opponent's observed offense. Against
`run_first` opponents, Hard chooses A/B (Standard/Short Yardage) 19.1% and
C/D/E (Spread/Short Pass/Long Pass) 78.4%; against `pass_first` opponents it
chooses A/B 17.9% and C/D/E 79.9%. Evidence buckets show the D/C response
growing as observed opponent calls accumulate rather than the team blitz prior
overriding the model.

Hard had zero observational concentration warnings. Easy and Medium showed
only small differences between season and neutral runs (Easy 7 vs 5; Medium 3
vs 2), mostly already-existing 3rd-and-11+ defaults rather than tendency
caricatures.

### Finding 1: weight-sensitive Hard selection

A Hard-game audit found that `_model_defense()` selected only the top model
call, or the second choice 9% of the time. Blitz was never the top weight, so
its adjusted weight share was capped near 9% regardless of the bounded prior.
For high-identity teams such as the Vikings and Falcons, the prior could not
show through.

Profiled Hard defenses with a non-zero Blitz tilt now sample the full bounded
model weight map through the dedicated defensive RNG stream. Coverage-first
profiles still clamp Blitz to zero, special-situation branches remain
authoritative, and neutral, zero-Blitz, and unprofiled teams keep the legacy
rank plus second-choice path and seeded decision stream.

Validation used the 2025 generated season at seed 8306 (256 games, Hard vs
Hard) with `--neutral-tendencies` as the control. Both runs completed 256/256
games with zero observational concentration warnings. "Before" reruns the same
branch with only `_model_defense()` reverted to the legacy rank/second-choice
selector; "After" is the weight-sensitive selector.

| Check (seed 8306) | Before | After |
|-------------------|--------|-------|
| All defensive Blitz rate | 6.2% | 7.0% (neutral 4.8%) |
| Early-down Blitz rate | 3.7% | 4.7% (neutral 2.0%) |
| Dropback Blitz rate | 6.7% | 7.5% (neutral 5.4%) |
| Pressure-situation Blitz rate | 9.2% | 9.6% (neutral 8.0%) |
| `blitz_bias` vs all Blitz delta correlation | +0.799 | +0.896 |
| `blitz_bias` vs early-down Blitz delta correlation | +0.787 | +0.905 |
| `blitz_bias` vs dropback Blitz delta correlation | +0.806 | +0.912 |
| `blitz_heavy` delta vs neutral (all / early / dropback) | +7.9 / +7.5 / +8.1 | +10.2 / +9.8 / +10.7 |
| `coverage_first` delta vs neutral (all / dropback) | -1.6 / -2.4 | -1.5 / -2.2 |
| `four_man_pressure` delta vs neutral (all / dropback) | -0.9 / -1.3 | -1.1 / -1.4 |
| `balanced` delta vs neutral (all / early) | -0.4 / +0.0 | +0.4 / +1.2 |

The highest-identity teams now express their weight share: Vikings 22.5%
(13.4% before), Falcons 20.1% (12.7%), Chiefs 16.8% (14.3%), and Buccaneers
15.1% (11.7%). Mid-bias `blitz_heavy` teams such as the Browns (11.0%) remain
bounded because the 20-point prior produces roughly an 8% model Blitz share;
Hard's neutral baseline is lower than Easy/Medium's situational lists. A
separate passing-down prior calibration, or documenting Hard's identity as a
relative bump, remains an open decision.

Difficulty separation remained intact in a same-seed 2025 Hard-vs-Medium season
(256 games): Hard won 60.9%, Medium 38.7%, with one tie; Hard averaged 20.9
points to Medium's 17.1.

### Finding 2: conservative defense bands and displayed-evidence alignment

The Hard-game audit after Finding 1 exposed the deferred Finding 2 mismatch:
the briefing could display a raw game-long pass share such as 62% while the
Enter default used a recency-weighted tracker band, and both coach and CPU
weights mapped a 40-60% pass sample to Spread (`C`) and run-leaning early downs
to Short Yardage (`B`). That over-called Spread (27/67 overall, 18/31 first
downs in the audited MIN-CIN game) and conflicted with the intended conservative
grammar: Standard is the balanced default, B is for two yards or fewer, and C
is a situational call.

The shared policy now keeps A on top for balanced and run-leaning early downs,
leads with D only above 60% pass evidence, and limits B to short yardage. Bands
use the displayed whole percentage, so a rounded 60% stays Standard. The Hard
opponent tracker uses the same bands: mixed 3rd/4th-and-8+ leads with E while C
remains a bounded minority, and 3rd-and-7 stays Short Pass. On 3rd/4th-and-7+
every defense keeps a bounded mix — D- or C-led adds E and F, E-led adds D and
F — instead of collapsing onto one call. Coach assist uses the same displayed
game-long share for profiled and unprofiled opponents with a three-observation
minimum that matches the briefing, eliminating the separate recency-weighted
default for unprofiled teams.

Validation used the 2025 generated season at seed 8306 (256 Hard-vs-Hard games)
with before/after runs from the same commit and `--neutral-tendencies` controls;
all 256 games passed in each run with zero observational concentration warnings.
The after column reflects the current implementation, including the reviewer
follow-up fixes (bounded E/D/F mix on mixed third-and-long, three-observation
coach threshold, and rounded-percent banding).

| Check (seed 8306) | Before | After |
|-------------------|--------|-------|
| Overall defensive mix A/B/C/D/E/F | 22.8 / 7.6 / 35.3 / 23.0 / 4.3 / 7.0% | 36.9 / 9.0 / 5.1 / 32.3 / 9.4 / 7.3% |
| First-down A / C | 14.7% / 44.6% | 56.7% / 5.5% |
| Run-first opponent first-down A / C | 14.2% / 52.5% | 62.6% / 6.1% |
| Pass-first opponent first-down A / C | 15.1% / 37.7% | 50.9% / 5.0% |
| All Blitz, profiled / neutral | 7.0% / 5.0% | 7.3% / 5.2% |
| `blitz_bias` vs all Blitz delta correlation | +0.894 | +0.931 |

Hard-vs-Medium separation remained intact in the same-seed 2025 season (256
games): Hard won 62.9%, Medium 36.7%, with one tie; Hard averaged 21.6 points to
Medium's 17.7.

## Manual play-testing

The CLI manual round established the identity feel, one-shot briefing,
independent Coach Assist levels, and classic fallback. The browser UI
play-test followed at Easy difficulty with Full Coach Assist; its coaching and
game-flow findings were addressed in #337, #338, #340, #347, #348, #349, #350,
and #351. See the [manual play-test plan](team-tendencies-manual-playtest.md)
for the CLI matrix, the browser UI matrix, exact commands, capture procedure,
sample sizes, and notes checklist.

## Open questions and recommendations

1. **Run the manual play-test pilot.** Verify that captured transcripts are
   auditable, the identities feel distinct in context, and `hints`/`full`/`off`
   behave independently of Easy/Medium/Hard before expanding the matrix.
2. **Decide whether pressure needs separate defensive behavior.** Currently
   `four_man_pressure` and `coverage_first` both select from the same low-blitz
   tilt in `ComputerAI.select_defense()`; pressure rate changes the identity
   label and coach-assist text only. Confirm manually before deciding whether to
   add a distinct pressure-without-extra-rushers tactic.
3. **Validate the browser UI pass.** The prototype now exposes identity cards,
   an independent Coach Assist selector, a one-shot briefing/chip, scouting
   details, and engine-owned defaults in team selection, campaign setup, and
   play. The manual UI matrix should confirm mixed-season fallback, classic
   defaults when Coach Assist is off, and checkpoint persistence before the
   design is treated as merge-ready.
4. **Keep coach assist honest and beginner-friendly.** Word hints as coaching
   principles rather than optimal-play guarantees. Keep observed tracking
   limited to visible executed calls and label the sample size. Consider showing
   both sides of the identity ("your tendency" and "what the opponent tends to
   do") on a pre-snap card and measuring whether Easy/Medium players find it
   useful.
5. **Defer pre-PBP-era profiles.** Seasons without play-by-play do not have a
   defensible neutral-situation pass rate or PROE. Options are (a) keep those
   seasons neutral, (b) use coarse published season aggregates with an explicit
   low-confidence label, or (c) add manually reviewed identities later. The POC
   recommends keeping them neutral until a reviewed data path exists; inventing
   tendencies would be less faithful than admitting the gap.
6. **Decide where the long-term configuration lives.** The sidecar avoids
   touching released chart bytes and lets a season opt in independently. If the
   schema stabilizes, document it as a maintained data format and decide whether
   it should remain separate from `seasons/<year>/<team>/team.yaml`.
7. **Decide whether Hard's Blitz prior needs a passing-down scale.**
   Weight-sensitive selection now expresses each team's bounded Blitz weight,
   but Hard's neutral baseline is much lower than Easy/Medium, so mid-bias
   `blitz_heavy` teams such as Cleveland remain near 11% even though the real
   profile blitzes 28.3% of dropbacks. Either add a bounded passing-down scaling
   to the Hard prior or document Hard's identity as a relative bump; do not
   hard-override to Blitz.

## Verification snapshot

This checkpoint was validated on branch `poc/team-tendencies-2025` with the
project's Python 3.12 virtualenv after introducing the shared tendency policy:

- Directly affected shared-policy/coach-assist/AI/CLI/loader/documentation suites
  (23 files): 932 passed.
- Focused coverage run for the shared policy and adjacent AI/CLI/documentation
  suites (7 files): 383 passed. `paydirt/tendency_policy.py` reached 100%
  statement and branch coverage; remaining misses in `paydirt/ai_analysis.py`
  and `paydirt/computer_ai.py` are legacy paths outside the shared policy work.
- `ruff check` on changed policy, AI, and test files, plus `git diff --check`:
  clean.
- Backend suite, including checkpoint round-trip and pre-tendency restore
  compatibility: 709 passed (existing dependency deprecation warnings only).
- Builder reproducibility: re-running `scripts/build_team_tendencies.py` against
  the local ignored 2025 nflverse source reproduced `config/team-tendencies/2025.yaml`
  byte-for-byte.
- Multi-seed calibration: six 768-game seeded 2025 runs (4,608 games total)
  completed and passed validation.

The full core unit suite was attempted and stopped at 33% while the unrelated
visual-capture tests were running; it still needs a full clean run. Browser
regression, the full-season runner, chart release gates, and the manual
play-test matrix are not part of this checkpoint yet.

The 2025 base-front addition was rechecked with 94 focused tendency and
coach-assist tests, 143 AI/interactive accounting tests, `ruff`, the
documentation test, and builder reproduction of `config/team-tendencies/2025.yaml`.
`paydirt/team_tendencies.py` remains at 100% statement and branch coverage.

Tests use synthetic fixtures or public `seasons/2026` teams only. Packaging
specs bundle `config/team-tendencies`.

## Attribution

Derived aggregate tendency values use nflverse play-by-play (CC BY 4.0) and the
Pro-Football-Reference 2025 advanced defense table. No raw source data, private
review evidence, or raw game logs are committed. The 2025 base-front labels are
curated team-level alignments for the POC and are not snap-weighted. See
[chart attribution](../../CHART_ATTRIBUTION.md).
