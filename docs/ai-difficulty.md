# AI Difficulty and Coaching

[Documentation index](README.md) · [CLI controls](playing.md) · [Clock management](clock-management.md)

Choose difficulty in the browser setup or use `-d easy`, `-d medium`, or `-d hard` with CLI `--play`.
Medium is the default. Difficulty changes decisions and coaching, **not dice odds**.
Team personality is separate from difficulty: a team's 2025 tendency profile applies at every
difficulty, and coach assist is an independent player-facing option.

## Difficulty Levels

| Mode | Aggression | Precision | Main distinction |
|------|------------|-----------|------------------|
| Easy | 0.3 | Bounded, fallible | Conservative CPU; legacy full coach assist by default |
| Medium | 0.5 | Slightly fallible | Balanced CPU with a coarse early-down run/pass strength adjustment when no offensive profile exists |
| Hard | 0.6 | Bounded, near-exact | Aggressive CPU, weighted individual-play chart analysis, recent-call variety, and recency-weighted opponent-tendency tracking |

Aggression influences decisions such as going for it on fourth down and attempting longer field goals.
Special situations still have their own policy. Hard is not an always-optimal opponent and does not
always choose the highest chart average.

## Team Personality and Tendencies

Team personality describes how a real team tended to play. It is a property of
the team, not a difficulty setting: the CPU keeps the same team identity in Easy,
Medium, and Hard, while difficulty adds coaching skill on top. The 2025 season
ships a sidecar profile in `config/team-tendencies/2025.yaml`, combining
nflverse regular-season play-by-play, the Pro-Football-Reference 2025 advanced
defense team table, and curated 2025 base-front labels (16 teams each in 3-4 and
4-3).

- **Offense:** neutral-situation pass rate and first-and-10 run rate. Neutral
  situations are win probability 20-80% in Q1-Q3, excluding the final two
  minutes of Q2 and kneels/spikes. The normalized run/pass tilt is
  `clamp((baseline.neutral_pass_rate - team.neutral_pass_rate) / 0.10, -1, 1)`
  with a 0.015 neutral deadband. Teams at or above `+0.35` are `run_first`, at
  or below `-0.35` are `pass_first`, and the rest are `balanced`. The sidecar
  also retains mean pass rate over expected (PROE) for analysis, but coach-assist
  output omits it to keep the panel in plain coaching language.
- **Base front:** broad 2025 personnel identity: `3-4` (3 DL, 4 LB, 4 DB) or
  `4-3` (4 DL, 3 LB, 4 DB). This is a team-level scheme label, not a per-snap
  package frequency; nickel and other sub-packages are not encoded. It appears
  in coach-assist scouting and does not alter CPU formation weights or chart
  odds.
- **Defense:** PFR advanced defense `Bltz%` (share of opponent dropbacks
  blitzed with five or more rushers or a defensive back rushing the
  quarterback) and `Prss%` (share with pressure: hurries, knockdowns, and sack
  plays, with sack plays including sacks and assists). The normalized blitz
  tilt is `clamp((team.blitz_rate - baseline.blitz_rate) / 0.10, -1, 1)` with a
  0.005 neutral deadband. Teams at or above `+0.35` are `blitz_heavy`; teams at
  or below `-0.35` are `four_man_pressure` when pressure is above baseline plus
  0.015, otherwise `coverage_first`; the rest are `balanced`.

2025 baselines are 53.74% neutral pass rate, 52.58% first-and-10 run rate, 24.35%
blitz rate, and 22.70% pressure rate. The resulting split is 7 pass-first, 6
run-first, and 19 balanced offenses, plus 8 blitz-heavy, 6 coverage-first, 4
four-man-pressure, and 14 balanced defenses.

These are single-season descriptive profiles rather than permanent franchise
traits. A 2024 backtest showed modest year-over-year stability and poor identity
retention, so multi-season shrinkage is not the default. `four_man_pressure` is
also treated as low-confidence: CPU selection currently uses its low-blitz tilt,
while pressure rate informs the identity label and coach-assist wording.

Tendencies are descriptive coaching identity, never chart odds, conversion
probabilities, or permanent franchise traits. `paydirt/tendency_policy.py` holds
the single bounded interpretation shared by CPU AI and coach assist, so a team
profile means the same thing in both consumers. On the CPU side, tendencies
layer beneath difficulty:

- Easy and Medium use a bounded run/pass shift across list-based offensive
  situations, including early downs, third down, clock-killing, red-zone and
  goal-line calls, fourth-down conversions, and last-possession attempts. The
  shift is `0.15 * run_bias` and preserves the within-category mix. For a
  profiled offense, that identity owns the early-down mix; Medium's legacy
  chart-strength shift applies only when no offensive profile is present, so it
  cannot cancel the identity. Medium's precision and other difficulty behavior
  still apply. Easy/Medium hurry-up early-down weights use a smaller
  `exp(0.25 * run_bias)` run factor when no chart-strategy model is active.
- Situational defensive lists that include Blitz weight it by
  `2^(1.0 * blitz_bias)`, while neutral profiles keep the legacy draw.
- Hard multiplies run play weights by `exp(0.50 * run_bias)` and blends a
  bounded Blitz prior into the opponent model, moving Blitz share by at most 20
  points at full identity and capping it at 35%. Late-trailing defense uses half
  the blitz tilt.
- Neutral profiles, missing files, malformed data, and seasons without a sidecar
  profile apply zero personality tilt: they take the same identity-dependent
  branches and seeded RNG streams as before. Conservative defensive bands from
  the shared opponent tracker and the obvious-passing-down weighted mix apply to
  every team, neutral or profiled, and are baseline behavior rather than a
  personality tilt.

Only 2025 has a profile in this POC. Earlier eras without play-by-play data stay
neutral until a reviewed generalization is chosen. For the data definitions,
identity distribution, calibration results, and open questions, see the
[team tendencies POC note](dev-notes/team-tendencies-2025-poc.md) and its
[manual play-test plan](dev-notes/team-tendencies-manual-playtest.md).

## Fourth-Down Field Goals

The CPU no longer uses fixed 1983 distance tiers for every season. It asks the
core engine for the possession team's dice-weighted chance to convert the kick
from the current line of scrimmage to the goal line. That probability comes from
the kicking team's own Field Goal column: rows are weighted by the chart dice,
penalty rows are rerolled and renormalized away, and blocked kicks, fumbled
snaps, no-good cells and empty cells count as misses. The decision therefore
differs between a weak historical chart and a stronger modern chart in the same
down, distance, score and clock situation.

Coaching bands turn that make probability into an ordinary fourth-down choice:

| Make probability | Coaching band | Ordinary choice |
|------------------|---------------|-----------------|
| 0.70 or higher | Routine | Kick, except a fourth-and-inches exception deep in the red zone at extreme aggression |
| 0.35 up to 0.70 | Worth taking | Kick unless a short conversion is attractive |
| 0.15 up to 0.35 | Long but plausible | Short yardage and aggressive coaches may try it; otherwise punt |
| Below 0.15 | Outside plausible range | Punt or go for it according to field position and distance |

The season's `ai_behavior.strategic.fourth_down_aggression` sets the era
baseline. Difficulty shifts that value by −0.2 for Easy, 0 for Medium and +0.1
for Hard, clamped to `[0, 1]`. Late-game rules still override the bands: a kick
that can tie or win in the final seconds, an end-of-half kick with little time
left, a multi-score urgency decision, victory formation and last-chance Hail
Mary retain their own policies.

## End-of-Half Fourth Downs

The end-of-half window is one snap plus the engine's kick, which the engine
charges at 5-10 seconds, rather than a flat ten seconds. That keeps a kick
available on plays the period still has time for.

Inside the opponent's 30 the CPU does not punt on fourth down in the final minute
of a half. A punt cannot buy field position the expiring period can use: a
touchback returns the ball to about its own 20, which is also where an unreturned
missed kick leaves it under either the pre-1994 or post-1994 miss-spot rule. The
home season's miss-spot rule therefore does not decide this. A trailing offense
also does not punt from opponent territory in that window, because a leading
receiver can run out the clock without giving the ball back. In either case,
when the chart clears the last-seconds make gate the CPU kicks; when it does
not, it attempts the touchdown instead. Score and time still govern the choice:
a team needing a touchdown declines the kick, and a leading team can still punt
from outside the 30 to protect its lead.

Charts without resolvable Field Goal rows (mock or partial charts in tests and
legacy callers) use a documented distance-based fallback curve. Normal charted
games do not take that path. The estimate never rolls gameplay dice. It models
the non-penalty continuation: if the kick draws a foul, the engine still offers
the offended team its normal choice among the kick result and the penalty, and
that later choice is not folded back into the pre-kick probability.

## Last-Possession Fourth Downs

When the CPU trails in the fourth quarter with at most two minutes left, an
ordinary fourth-down decision that cannot take a tying or winning field goal is
reviewed again against the clock. Inside 30 seconds, the shared policy selects a
clock-stopping conversion plan rather than the ordinary short-yardage mixture.
That window is the engine's longest no-huddle snap (25 seconds) plus a quick
next snap (5 seconds), not a claim that every 31-second situation is safe.

The plan still begins only after victory formation, end-of-half field goals,
Hail Mary attempts, and makeable tie/win kicks have had priority. It uses the
remaining score deficit, season two-point rules, field position, and distance to
convert:

- Outside the goal line, short and medium distances favor Short Pass, Screen,
  T/E Short/Long and Medium Pass. Long yardage favors Medium Pass, Long Pass
  and T/E Short/Long, because a short completion plus the sideline cost is
  unlikely to convert.
- Near the goal line, a short run remains available only when a touchdown ties
  or wins. If another score is still required, the plan prefers a pass that can
  stop the clock.
- No-huddle is always requested in this branch, and every pass receives the
  sideline designation. The plan does not assume a following offensive timeout:
  the auto-game caller does not request one, so the designation's five-yard cost
  is the clock safeguard that all callers actually honor. A caller that also
  requests a timeout (the web backend) still pays the five yards, while the
  engine correctly skips the now-redundant timeout. A designation cannot save a
  sack or a fumble; those results can still end the period.

This is a bounded coaching rule, not a win-probability model. It does not
change dice odds, resolve a hypothetical defense, or guarantee a successful
conversion. The audit mode is `Last-Possession 4th Down`, distinct from an
ordinary `4th Down` call.

## Decision Precision

Difficulty is not only aggression. Every mode may misjudge a marginal
fourth-down kick in two bounded ways:

- **Optimism:** Easy adds 0.05, Medium adds 0.02 and Hard adds 0.0075 to the
  chart probability, modelling a coach who slightly overrates a marginal kicker.
- **Band confusion:** when the adjusted probability is within 0.06 of a decision
  threshold, Easy has a 30% chance, Medium a 12% chance and Hard a 4% chance to
  misread it by up to 0.06.

The adjustment applies only to the ordinary field-goal bands below. It does not
touch last-second tie/win kicks, end-of-half kicks, urgent multi-score drives,
victory formation, Hail Mary attempts, play legality, scores or an endgame rule.
It can move a borderline call at most one band, so an obvious kick or punt stays
obvious. The noise uses its own decision stream: it does not consume or change
the gameplay dice, and a balanced auto game (the legacy `ComputerAI` baseline)
has no precision profile.

The values are coaching heuristics, not calibrated estimates of human error.
They are deterministic under a controlled decision-stream seed and are intended
to make Easy and Medium less precise than Hard on marginal calls without
changing dice odds or the core engine's resolution.

Hard's profile is deliberately tiny: it can move only a borderline ordinary
call, while last-second and endgame rules remain exact. The aggregate error
still orders Easy above Medium above Hard.

## Player Coach Assist

Coach assist is independent of difficulty. The CLI accepts
`--coach-assist off|hints|full|auto` on `--play` and `--load` and asks for it
separately after difficulty in the interactive menu. `auto` preserves the legacy
default: `full` on Easy and `off` on Medium and Hard. The panel appears once
after each change of possession, once on the first human snap of a game or
resume, and at the start of the second half or overtime, then turns off until
the next change of possession. The verbose panel is one-shot, but the
recommendation defaults continue on every call while coach assist is active.
In compact mode, toggling no-huddle also keeps both the helper and the chart
recommendation as the prompt default.
Use `Z` at offense or defense play selection to
show it again for the current call whenever a helper is present, regardless of
difficulty. Use `?` for the full compact-mode menu and `/` for statistics.
The browser game exposes the same independent **Coach Assist** setting in team
selection and campaign **Game setup** whenever at least one selected team has a
tendency profile. Easy defaults to **Hints**. Medium and Hard default to **Off**.
An explicit coaching choice in game setup carries over if you change difficulty
before starting. In game, the briefing opens on the first eligible call of a
possession and collapses to the **Coach** chip after the first submitted play
the engine accepts. **Hide panel** keeps the briefing closed across possessions
and when you resume the saved game. In either case, the selected coaching mode
stays active. Select the **Coach** chip to reopen the briefing. The mode controls
let you switch between **Off**, **Hints**, and **Full**. The **Scouting details**
drawer shows the profiles, observed sample, and definitions. In **Full** mode,
the browser play grid marks the top three chart suggestions with rank and
target-rate badges (`Default`, `Coach 2`, `Coach 3`); the compact briefing
still shows only the top suggestion. The browser uses classic defaults
immediately when Coach Assist is off and highlights the engine-selected
default play while it is on. Unprofiled seasons and legacy saves
without coach-assist settings keep the classic interface.

| Level | What it shows |
|-------|---------------|
| `off` | No coach-assist panel or `Z` prompt |
| `hints` | Team and opponent identity summaries including base front, coaching advice for that identity, control-aware clock/down advice, observed opponent offense by broad situation class, observed CPU blitz rate after three calls, a defensive formation recommendation carried by the prompt default on every defensive call while the helper is active, and the ordered offensive play default without chart estimates |
| `full` | Everything in `hints` plus visible chart-based offensive play estimates ordered with a bounded team-identity prior and recent-call variety, with the top suggestion recalculated for each offensive call's prompt default rather than repeated in a `Recommended:` tip |

Identity scouting describes the team's tendency profile and what it means for
coaching: a run-first offense should establish the run on early downs, while a
blitz-heavy opponent invites screens, draws, and quick passes. For defenses
without a strong blitz or coverage tilt, the base-front line supplies the broad
coaching context: a 3-4 front emphasizes four linebackers and second-level
pressure, while a 4-3 front emphasizes four-man looks and nickel sub-packages.
Observed tracking uses only calls the human actually sees, including opponent
offensive plays grouped by broad situation class and CPU defensive formations.
It does not
reveal unrevealed calls or model outcomes. A neutral or missing profile prints
no identity advice rather than inventing one.

In the two-minute warning and the final five minutes of regulation or overtime,
coach assist gives human-perspective clock guidance for both offense and defense
using the available controls: no-huddle (`N`), sideline (`+`), in-bounds (`-`),
spike (`S`), offensive timeout (`T`), and defensive timeout (`T`, for example
`AT`). The advice reports remaining timeouts and avoids recommending a timeout
when none remain. The verbose panel stays one-shot, but while the clock window
applies the concise `Tip:` continues on every offense or defense prompt after
the panel hides, so a time-sensitive timeout or pace reminder cannot be missed.
The recommendation itself also continues to appear in the prompt default.

The offensive helper ranks up to three callable plays using a down-and-distance target:

| Down | Target yardage |
|------|----------------|
| First | Half the distance to gain |
| Second | 70% of the distance to gain |
| Third/fourth | The full distance to gain |

Targets are rounded up and never lower than one yard. The display reports target-reaching percentage,
positive-gain percentage, average yards, and evaluated chart coverage, plus separate situation/clock tips
that name the relevant controls.
For example, second-and-seven has a five-yard target; third-and-seven has a seven-yard target.

### Reading the Estimates

These are dice-weighted estimates from **plain numeric offensive chart cells only**.
Missing rows, penalties, turnovers, breakaways, BLACK, and other symbolic results are excluded.
They do not resolve a particular defense, the priority chart, or secondary procedures.

- Target rate and average yardage are conditional on the evaluated numeric cells.
- Coverage describes how much chart probability was evaluated, not a confidence interval.
- Coverage below 50% is marked limited and receives a bounded coverage discount
  (down to 25% at zero coverage), so a clearly better limited-data play can enter
  the top suggestions. Coverage below 10% is treated as sparse and still ranks
  behind supported estimates; a perfect rate over sparse coverage is not evidence
  of guaranteed success.
- Ordering starts from the conditional target rate and blends it with a bounded
  run/pass category preference derived from the team's shared run identity and,
  when supplied, the game script (quarter, clock, score, and timeouts). Neutral
  identity and neutral game script preserve the chart-only ordering. The late
  windows use the same protect-lead, comeback, and clock-stopping rules as the
  clock tip, with a milder Q3/Q4 lead of 14+ run preference, so a run-first team
  can surface runs even when passes have higher raw chart rates and the top
  suggestion agrees with the clock advice. Coverage (25-100%) and repetition
  (30-100%) discounts still apply after the category blend. Displayed defaults
  are recorded only for genuine human offensive play prompts, not kickoffs,
  tries, or other transition states. The numeric estimates above are never
  altered by that ordering.
- Each suggestion's explanation discloses when limited or sparse coverage, team
  identity, game script, a recent call, or a recent suggestion affected ordering.

These are **not full-engine conversion odds**. Defensive helper suggestions use
the shared conservative tendency policy and are not a model of unrevealed CPU
calls. Standard (`A`) stays the balanced early-down default, Short Yardage (`B`)
is reserved for 2 yards or fewer, Short Pass (`D`) starts at 2nd/3rd-and-6, and
Long Pass (`E`) starts at 3rd-and-8. Blitz (`F`) is suggested only on a clear
pressure down (3rd-and-6+ or 2nd-and-10+) when the human defense owns a
blitz-heavy profile; opponent pass evidence alone does not trigger it.
Inside the opponent's 20-yard line, Long Pass is excluded from coaching
suggestions. Inside the opponent's 5-yard line, run plays rank ahead of passes
so the offense default does not favor a short pass merely because of its
conditional chart target rate; the verbose tip also names the goal-line run
preference. At 1 yard
to go, `hints` and `full` both default to QB Sneak (`Q`) and name it in the tip.
On neutral early downs, a profiled opponent starts from its identity prior. Once
at least three observations exist in the current situation class, matching the
briefing's three-play display threshold, Easy blends 75% of the full-game
observed pass share with 25% of that identity prior: a displayed pass share
above 60% leans Short Pass (`D`), while a displayed 40-60% mix and a run-leaning
sample stay Standard (`A`). Bands use the whole percentage the briefing shows,
so a rounded 60% stays Standard and only 61% or more leans Short Pass. Short
Yardage remains reserved for short-yardage situations, and Spread (`C`) is a
manual situational call and bounded CPU minority rather than the balanced
default. A short recent streak therefore cannot contradict the displayed
sample, and a merely balanced mix no longer turns a run-first opponent into
Spread. Unprofiled opponents use the same displayed game-long observed share
without an identity prior, so the briefing and Enter default agree; otherwise
Standard remains the default.
While coach assist is active, its defensive recommendation is shown through the
prompt's Enter default on every defensive call instead of a separate
`Recommended:` line. In `hints` and `full` modes, the offense prompt's Enter
default is recalculated for each offensive call from the top ordered suggestion,
and the tip line does not repeat the recommendation. The ordering applies the
same bounded run-bias scale used by Hard's identity prior, then discounts recent
executed calls across the game, with an extra discount in the same down/distance
band, so repeated play calls or two-play alternation do not become the permanent
default. The verbose panel still shows only once per change of possession (and
on `Z`). `hints` keeps the numeric chart estimates hidden and `full` displays
them, but both carry the same ordered default so hints advice never settles on
one repeated play. On fourth down, `hints` and `full` both put the chart-aware special-teams
default in Enter: Field Goal (`F`) when offered and the kicking team's chart
make probability is at least 35%, otherwise Punt (`P`). The displayed length is
the statistical kick distance (yards to goal + 17), while the chart lookup and
threshold use yards to goal. The chart make percentage is shown on Easy always,
on Medium only for borderline kicks (15-70%), on Hard `full` only, and hidden
on Hard `hints`. Explicitly requesting a low-probability `F` always warns and
confirms regardless of difficulty or assist mode: 1-14% is a long shot, and 0%
reports that the chart cannot support the kick. With assist `off` or chart
orderings unavailable, the prompt keeps the classic default and classic range
notes, while the explicit low-probability confirmation still applies.

## Medium Team Strengths

On ordinary first and second downs, Medium can shift its existing run/pass probability by **ten percentage points**
toward the stronger category when the team has no offensive tendency profile. It retains variety among plays
within the category. When a 2025 offensive profile exists, the profile's run/pass identity owns the early-down
mix (bounded to 15 percentage points) and Medium's chart-strength shift is not applied, so chart strength cannot
cancel a pass-first or run-first identity. Medium's difficulty-level precision and other decision behavior still
apply.

The summary averages each callable play's dice-weighted known positive-gain mass equally within run/pass categories.
Both categories must have at least 50% numeric coverage, and their difference must exceed five percentage points.
Without enough evidence, Medium retains its existing mix.

Medium's chart-strength adjustment does not change ordinary third/fourth-down,
red-zone, goal-line, clock-killing, and timeout policies. Team personality tilts
goal-line/red-zone lists separately. On profiled offenses, the chart-strength
adjustment is not applied, so it does not stack with the identity on early
downs; unprofiled offenses keep the legacy chart-strength behavior. Hurry-up
uses the team identity when profiled, otherwise Medium's small supported
run-strength bias, then applies the shared urgency preference below. Medium does
not use Hard's opponent model.

## Hard Chart Analysis

On ordinary first, second, and third downs, Hard samples a weighted mixture of competitive
offensive plays rather than repeatedly overriding its call with one chart winner. All nine
primary offensive plays use the same policy; B and QT are secondary tables, never standalone calls.
Goal-line, red-zone, fourth-down, and clock-killing policies still take precedence
outside hurry-up; hurry-up reuses the chart/history mixture with urgency weighting.
For fourth down the decision itself takes precedence, and a conversion attempt then
uses that same hurry-up mixture rather than a separate go-for-it table.

The chart score favors reaching half the distance on first down, 70% on second down,
and the full distance on third down (rounded up, at least one yard). It also considers
bounded numeric progress/losses and known interception, fumble, and offensive-penalty risk.
Dice-weighted outcomes retain their full probability mass: failures and risks are not
removed to inflate the apparent chance of a gain. Missing or unresolved results, including
breakaways, QB-time, variable yardage, and defensive penalty effects, receive neutral
coaching value rather than invented yardage or extra random rolls. These scores are
conservative heuristics, **not full-engine conversion probabilities or expected points**;
they do not simulate the current defense or complete secondary procedures.

When the CPU intercepts in its own end zone, it applies one shared depth/score/clock
policy instead of a pre-game preference. Shallow catches return unless a late multi-score
lead argues for avoiding return risk; catches five or more yards deep take the touchback.
The policy cannot see return dice, and the same function serves CLI, web and engine `auto`
mode. A human can still choose after seeing the engine-reported catch depth, score and clock.

Recent executed calls in similar down/distance situations modestly reduce a play's weight.
The adjustment fades as the team makes other calls and never bans a play or forces a
predictable rotation. A clearly superior call can still dominate when alternatives are poor.
There are no historical usage quotas and no penalties to the actual result of a repeated play.
Selection does not inspect the human's unrevealed defense. Hard also tracks opponent
run/pass tendencies to inform its own defensive choices. Recognized primary calls,
QB sneaks, and Hail Mary attempts count as run/pass choices. Punts, field goals,
kickoffs, kneels, spikes, unknown names, and secondary tables do not change those
totals or streaks—even if a caller labels them "not a pass." Previously saved
aggregate learning cannot be retroactively corrected without the original calls.

### Hard Defense

Hard's defensive call keeps situational coaching authoritative. Goal-line, red-zone,
prevent and two-minute situations are evaluated before the opponent model, so a
formation such as Short Yardage remains available inside the five even when the
model expects a pass. On third down, and on fourth down with four or more yards to
go, the coach blends the model with the situational call: roughly 70% model and 30%
situational coaching. The blend still respects the season's formation legality and
never reveals the human's unrevealed offense.

When the defense has a 2025 tendency profile, a bounded team prior also nudges
Blitz share in the model weights by at most 20 points at full identity, capped at
35%. A profiled defense with a non-zero Blitz tilt samples the full bounded
weight map on model calls, so the adjusted Blitz share is realized instead of
being capped by a rank-only second choice. The opponent model remains the
primary read, and on ordinary downs neutral, zero-Blitz, or unprofiled defenses
keep the rank plus second-choice path. Obvious passing downs use the bounded
weighted mix below for every defense.

Fourth-and-short (one to three yards) is a **base-rate call** instead of a blend.
A punt or field goal ignores the defensive formation, so the old
"likely to kick, play Standard" rule protected nothing; a genuine fourth-and-short
attempt is a run situation even when the opponent has shown no tendency yet.
Hard therefore uses a fixed run-leaning base rate — roughly 72% Short Yardage,
18% Blitz, 7% Standard and 3% Short Pass — and only mixes in the opponent model
once at least three calls exist in that exact bucket. Sparse evidence is ignored
rather than blended, because the neutral prior's Standard answer is not a tendency
read. The rule is symmetric for both teams and changes no dice odds.

The opponent model uses a recency window of the last 20 calls in the same
down/distance situation, exponential decay of 0.88 per call, and a neutral prior
of four weighted run and pass observations. Sparse evidence therefore stays close
to balanced rather than pretending to be a strong tendency. Standard (`A`) leads
balanced and run-heavy early downs, Short Yardage (`B`) is used only at two yards
or fewer, strong pass evidence (displayed above 60%) leads Short Pass (`D`), and
mixed 3rd/4th-and-8+ leads Long Pass (`E`) while 3rd-and-7 stays Short Pass;
Spread (`C`) remains a bounded minority rather than the default response to a
40-60% sample. On obvious passing downs (third or fourth and seven or more),
the model keeps a bounded minority mix instead of collapsing every call onto
one pass defense: Short Pass or Spread leaders add Long Pass and Blitz, and a
mixed third-and-long led by Long Pass adds Short Pass and Blitz. On ordinary
downs, neutral and unprofiled defenses keep a 9% second-choice mechanism that
often selects the next-best formation, so Hard is less predictable without
becoming random. These are coaching heuristics, not new dice probabilities or
defensive-formation quotas.

Call history is game-local and shared by the CLI and browser engine. Recommendations
and previews do not add calls; penalty rerolls belong to one executed call. CLI saves
preserve recent call history; older saves without it start with empty history. This is
separate from cross-game opponent learning and does not promise identical random
selections after save/resume. Easy and Medium do not use Hard's recent-call policy.

Analysis does not change gameplay dice odds or base timing, and a sensible call can still fail.
For experiment history, see the [AI play-testing notes](dev-notes/ai-playtesting.md).

## Penalty Choices

When an ordinary scrimmage gain already earns a first down, CPU coaching
compares it with the engine-projected first-down penalty options. It keeps
the most advanced resulting spot, retaining the play on a tie. An automatic
first-down flag does not outweigh a longer gain that also earns first down.
Comparisons use actual enforcement, including half-distance and pass
interference spots, without applying state or consuming dice.

This comparison does not override the existing end-of-half policy within
the last 45 seconds of the second, fourth, or overtime periods: a retained gain may
expire the period while a defensive penalty can preserve time or an untimed
down.

When the defense is offended by an offensive foul, CPU coaching compares the
retained play with each engine-projected enforcement rather than testing only
whether the play gained yardage. It ranks the resulting situations by yards the
offense still must cover to reach the defense's goal, then by the down, then by
the distance to convert, so an incomplete first-down pass becomes first-and-25
instead of second-and-10 at the same spot, and a half-distance foul that moves
the ball only a short way is priced at its real spot. The play is kept unless
enforcement is strictly better; a retained loss that exceeds the foul, a
retained score or safety, a fourth-down stop, a turnover, a fumble, or a
requested spike keeps its existing policy. This is a coaching ordering, not an
expected-points estimate, and it does not redesign kick/return penalty
choices, general clock management, or play-plus-spike decisions.

On a field-goal attempt the same principle applies to the score itself. A made
kick with an offensive foul no longer stands automatically: the offended defense
enforces the longest available foul and forces a longer re-kick instead of
conceding three points. A missed kick still keeps its existing policy, and the
kicking team keeps a made kick when it is the offended side.

A terminal made kick is not worth trading for a live down, so one engine-checked
guard stands ready to override enforcement. The engine projects both choices on
a throwaway copy, including the resulting score, clock, period, game-over and
untimed-down state, without touching live state, statistics, the play log or
dice. If keeping the kick ends the game with the defense ahead and enforcing the
foul leaves the game unfinished, the defense keeps the kick. RULE-005 removed
the phantom extension that made this guard necessary: an accepted offensive kick
foul no longer adds an untimed down, so enforcement itself expires the clock and
the guard no longer fires on the reported scenarios. It stays as a safety check
for any future rule that leaves enforcement live.

When the live game state is available, a trailing defense in the fourth quarter
adds one late-game check before enforcing an offensive foul. The engine projects
both resolutions, including the spot, down, distance, resulting clock, period,
game-over and untimed-down state, without applying statistics, the play log or
dice. Deferred timeout or spike requests are evaluated under the same
clock-stopped rule; a resolved flagged foul cannot use them to save more time.
If enforcement would leave the leading offense on first through third down
with enough clock to kneel out the game, while declining would preserve the
down and prevent that kneel-out, the defense keeps the play.
The check evaluates the engine's own `can_kneel_out_game` rule
on those post-decision projections; it does not model later play calls,
two-minute strategy or score attempts. A defense that already leads, overtime and
earlier periods keep the position/down ordering unchanged. CLI auto games, the
web backend and live-engine callers pass the game context; callers without it
retain the AI-002 heuristic.

## Two-Point Tries

CLI two-point play selection uses a separate, untimed conversion situation from
the engine: first-and-two at the opponent's two-yard line, worth two points.
The previous touchdown's field position, down, and clock cannot trigger a kneel,
spike, punt, or field-goal call. Easy samples the nine primary chart plays;
Medium and Hard weight competitive plays by bounded try-specific chart utility.
Reaching the goal is what matters: extra yards beyond it add no coaching value.
Missing/unresolved results keep their full dice mass with neutral value; known
turnover and fumble risks reduce the score. These remain coaching heuristics,
not defense-adjusted conversion odds. No hypothetical gameplay dice are rolled.

When the human goes for two in the CLI, the CPU chooses a goal-line formation
with a short-yardage preference, rather than always using Standard. When the
CPU goes for two, the human chooses A–F for the try. Ordinary clock-management
selection is not used by either conversion selector. A regulation touchdown
with a try still owed at 0:00 can prompt a two-point attempt when the season
rules allow it; a game-ending overtime touchdown cannot. The API PAT-choice
query also distinguishes an owed try from an already finished game.

## Season-Aware Late-Game Pace

In regulation Q4, a trailing CPU offense enters hurry-up below the configured multi-score threshold when the active season rules say the deficit requires at least two scoring possessions. The default threshold is 3:00, so exactly 3:00 remains ordinary. The score count uses eight points per possession when two-point conversions are available and seven when they are not. Thus, down eight at 2:59 is urgent in a no-conversion season but remains a one-possession situation in a conversion season.

This additional gate does not apply while tied or leading, in earlier quarters, or in overtime. When it applies, ordinary, analyzed, red-zone, goal-line, and fourth-down calls request no-huddle consistently; eligible passing calls retain the configured chance to use the sideline designation.

### Fourth-Down Pace

The fourth-down *decision* is evaluated before the two-minute drill, so a punt or field goal keeps its own priority. Once that decision selects a conversion attempt, the attempt uses the same pace and play mixture as first through third down:

- Either pace predicate enables no-huddle. The two-minute drill also covers the end of the second quarter and a Q4 deficit of at least 14 inside the configured `q4_always_minutes` window, so a fourth-down conversion in those states is not left on ordinary pace. A larger Q4 deficit during the rest of the quarter uses the same clock-based hurry-up gates as every other call.
- Hard's conversion attempt samples the hurry-up chart/history mixture instead of the separate go-for-it table, so the call still respects down, distance, chart strength and recent calls.
- The sideline designation is drawn from the coaching stream, never the gameplay dice.
- A punt or field goal keeps its pre-existing pace flagging; reaching the two-minute drill never turns a kick into a conversion.

`AI-037` tracks this. `AI-038` closes the former Q4 `-14` catch-all with the same clock bound described above.

## Shared Clock Policy

All three modes use the same offensive and defensive timeout thresholds and accounting.
Neither aggression nor Hard analysis changes those thresholds. See [clock management](clock-management.md)
for timeout ownership, stopped-clock safeguards, and modifier interactions.
A punt or field goal never requests an offensive timeout; the kick is gated before the shared policy is evaluated.

A trailing offense keeps its final-two-minute timeout and end-of-half rules. In
the second quarter, the same season-configured
`two_minute_drill.skip_when_leading_by` cutoff governs hurry-up and offensive
timeouts: trailing and tied teams remain eligible, and a leading team stops
chasing points once its lead reaches the cutoff (14 by default). In the earlier
fourth-quarter window the offense requests a timeout only when the shared
season-aware hurry-up predicate is already active, so the timeout never leads
the pace plan. `AI-035` tracks this coupling.

A trailing defense keeps its one- and two-score timeout windows unchanged: four
minutes at an eight-point deficit and five minutes at fourteen. A
three-or-more-score deficit must also fit the remaining clock before a timeout
is spent. The estimate allows a bounded scoring drive for every needed score and
for the opponent's next score; it is coaching arithmetic, not a win estimate.
The 32-point fourth-quarter blowout from the 2026-11-25 play-test therefore keeps
its timeouts, while a one-score state still calls one. `AI-039` tracks this.

### Hurry-Up Play Choice

No-huddle pace does not mean pass-only play calling. A two-score fourth-quarter
comeback can retain credible runs while time remains. Passing preference increases
with the number of scores needed (respecting the season's two-point-conversion
availability) and dwindling time, but no clock threshold bans
runs. Hard retains chart strengths, down/distance targets, and recent-call variety;
Easy/Medium use a situational mixture. Goal-line/red-zone hurry-up excludes long
routes. Victory formation, last-chance Hail Mary, fourth-down decisions, and timely
field goals keep their existing priority. The weights are coaching heuristics, not
historical usage targets or new timing rules.

Normal `--auto` CPU-vs-CPU games use balanced AI and do not exercise interactive Hard chart analysis,
even if `-d hard` is also supplied.


### Late multi-score fourth downs

With two to five minutes left in the final period, the shared fourth-down policy
estimates the time for the required scoring possessions plus a defensive stop.
Remaining offensive timeouts shorten that stop estimate, and current field
position affects the drive budget. When multiple scores are needed and punting
would consume that budget, fourth-and-ten or shorter can be attempted in the
team's own territory. Earlier games, one-score deficits and long-distance
controls retain the conservative policy. A makeable field goal remains useful
when its three points remove one required scoring possession. These are bounded
coaching estimates, not full-engine win probabilities; season two-point rules
determine whether a scoring possession can supply seven or eight points.
