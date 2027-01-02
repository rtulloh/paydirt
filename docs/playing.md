# Playing in the Terminal

[Documentation index](README.md) · [Browser controls](web-interface.md) · [Clock management](clock-management.md)

## How to Play

From the repository root with [dependencies installed](installation.md):

```sh
python -m paydirt --play --compact
```

Choose the **Home** and **Away** teams — each side can use a different chart year — then choose **PLAY AS** for the side you coach and follow the opening prompts.
Or choose teams explicitly (the example controls the home Thunderhawks):

```sh
python -m paydirt --play --compact -d easy --home 2026/Thunderhawks --away 2026/Ironclads
```

### Command Line Options

| Option | Purpose |
|--------|---------|
| `-p`, `--play` | Start interactive CLI play |
| `-d LEVEL` | CPU difficulty: easy, medium (default), or hard |
| `--coach-assist LEVEL` | Coach assist: off, hints, full, or auto (default: auto = full on Easy, off otherwise) |
| `-c`, `--compact` | Abbreviated display |
| `--home YEAR/Team`, `--away YEAR/Team` | Select teams |
| `--playoff-game` | Use the selected season's playoff overtime rules |
| `--week N` | Week number when recording standings |
| `--load [file]` | Resume a CLI save; put this command first |
| `-a AWAY HOME`, `--auto AWAY HOME` | CPU-vs-CPU game, away team first |
| `--teams` | List locally available teams |
| `--simulate` | Run season simulation |
| `--scaffold-season YEAR` | Create starter season rules |
| `--help` | Show the CLI's command reference |

Automatic games use balanced AI; passing `-d hard` to `--auto` does not enable interactive Hard analysis.
For a public-team CPU game:

```sh
python -m paydirt --auto 2026/Ironclads 2026/Thunderhawks
```

### Reading the Display

Each play reports quarter/time, score, possession, field position, down/distance, and timeouts.
Compact traces show chart/dice details alongside the engine's result description.
Read the outcome, not just the offensive chart entry: defense, priority rules, penalties, and secondary rolls can change it.
Use `/` to view current statistics.

### Calling Plays on Offense

| Key | Play | General purpose |
|-----|------|-----------------|
| `1` | Line Plunge | Inside run |
| `2` | Off Tackle | Run outside the guard |
| `3` | End Run | Outside run |
| `4` | Draw | Delayed run |
| `5` | Screen | Short pass behind the line |
| `6` | Short Pass | Short route |
| `7` | Medium Pass | Intermediate route |
| `8` | Long Pass | Deep route |
| `9` | T/E S/L | Tight-end short/long route |
| `Q` | QB Sneak | Short-yardage attempt |
| `H` | Hail Mary | Desperation pass, subject to engine restrictions |
| `S` | Spike Ball | Standalone clock-stopping play; consumes a down |
| `K` | QB Kneel | Run clock while conceding two yards; the down advances and distance to gain increases by two except on a fourth-down turnover or safety |
| `P` | Punt | Kick away possession |
| `F` | Field Goal | Attempt a kick |

Play names describe calls, not guaranteed yardage. Team charts determine their results.

QB Sneak reads only the Line Plunge box color: green is a 1-yard gain, white or
yellow is no gain, and red is a fumble at the line of scrimmage. The printed symbol
is ignored. A penalty in a yellow box is just no gain, while a red `INT`, `QT`, or
negative-yardage cell is a fumble rather than an interception, quick throw, or loss.

| Control | Action |
|---------|--------|
| Enter | Accept the displayed default |
| `?` | Show the full menu in compact mode |
| `N` | Toggle no-huddle |
| `/` | View statistics |
| `W` | Save the CLI game |
| `Z` | Show the one-shot coach-assist panel again for the current call |
| `+`, `-`, `T`, `S` suffix | Request a [clock modifier](clock-management.md), for example `7T` |

### Calling Plays on Defense

| Key | Formation | General purpose |
|-----|-----------|-----------------|
| `A` | Standard | Balanced |
| `B` | Short Yardage | Defend short runs |
| `C` | Spread | Spread coverage |
| `D` | Short Pass | Defend quick passes |
| `E` | Long Pass | Defend deep routes |
| `F` | Blitz | Pressure with coverage risk |

Add `T` to request a defensive timeout after the play, for example `AT`.
`/`, `W`, and `Z` are also available at defensive play selection. The
coach-assist panel appears once after each change of possession and at the start
of the second half or overtime, then stays out of the way; press `Z` to display
it again for the current call. While coach assist is active, the defensive
recommendation and the top ordered offensive suggestion continue to be
recalculated for each play's Enter default even after the verbose panel hides;
`hints` shows that default without chart estimates, while `full` also displays
the estimates. The offensive ordering favors your team's run/pass identity and
avoids repeating recent calls or recently displayed defaults while keeping the
displayed chart estimates unchanged. It also follows the game script: protecting
a lead in the two-minute or late-game windows ranks runs first, while trailing
late or stopping the clock favors passes, matching the panel's clock tip, and
each suggestion's explanation says when identity or game script adjusted the
order. Limited-coverage plays can be suggested
when they fit the situation, with their chart-coverage caveat shown. On fourth down, an active helper puts the chart-aware special-teams default
(Field Goal when offered and the kicking team's chart make probability is at
least 35%, otherwise Punt) in the Enter prompt instead of a chart play. Inside the opponent's 20-yard line, Long Pass is excluded from suggestions; inside the 5-yard line, the chart advice ranks runs ahead
of passes, and at 1 yard to go it defaults to QB Sneak (`Q`). With coach assist
`off`, the legacy situational defaults apply.
In two-minute and late-game situations, the panel's tip names relevant clock
controls for your side of the ball, such as no-huddle, sideline, in-bounds,
spike, or timeout calls, and reports how many timeouts you have left. The same
concise `Tip:` continues on each play-selection prompt after the one-shot panel
hides while that clock window still applies.

### Fourth Down and Special Teams

On fourth down, punt, attempt a field goal, or call an offensive play to go for the first down.
Where a separate fourth-down menu offers `G`, select it to proceed to play selection;
in compact play selection, enter the desired play directly.
Early-down punts and field goals are also offered.

The displayed field-goal length includes the 17 yards from the line of
scrimmage to the kick spot, while the chart lookup uses yards to the goal line.
While coach assist is active, the chart make percentage appears as follows:
Easy always shows it, Medium shows it only for borderline kicks (15-70%), Hard
`hints` hides it, and Hard `full` shows it. Explicitly attempting a kick below
15% chart make always asks for confirmation, even with coach assist off or on
Hard: 0% reports that the chart cannot support the kick, and 1-14% calls it a
long shot. Enter `y` to proceed or anything else to cancel. Classic range notes
remain in the full menu when coach assist is off.

A punt-chart `F` result is a snap fumble before the kick. Move to the signed
fumble spot and use the punting team's normal recovery range; no punt-return
roll occurs. An own recovery short of the first-down marker still consumes the
down and can turn the ball over on fourth down, unless an accepted defensive
return penalty awards an automatic first down. Short-drop and coffin-corner
options do not replace the fumble. Recovery rolls 19 and 39 follow ordinary
fumble returns here; they do not grant the automatic touchdown used for blocked
kicks.

A field-goal chart foul followed by a snap-fumble reroll (`F +/- N`) offers the
offended team the same choice: enforce the foul or keep the fumble. Keeping the
fumble applies the signed yardage from the 7-yard spot of hold, charges the
kicking team with a lost fumble and turnover, and gives the defense first and
ten at the adjusted recovery spot. Enforcing the foul discards the fumble with
no fumble statistics or possession change.

If a punt-chart foul is followed by a snap-fumble reroll, the offended team
chooses between enforcing the foul and keeping that fumble. The recovery roll
happens **before** the choice, so the offer names the completed outcome — who
recovered, the resulting down and distance, or a safety, touchdown or turnover
on downs — next to the enforced penalty. Accepting the foul cancels the fumble;
declining it applies the recovery you were shown, without rolling another punt
or a second recovery. That includes the advance a recovery roll of 17-19 or
37-39 triggers: the preview resolves that return, and declining replays it
rather than rolling the return chart again, so the spot, score and any chained
fumble match what the offer described. A blocked-punt reroll keeps its own
kick-recovery roll
when the play is kept, and its offer says so rather than implying a fumble.
Fair-catch/downed markers remain effective after a foul reroll, and a touchback
retains the kick-foul choice. A declined foul stays in the final description
alongside the saved kick result.

On a kicking-team punt foul, the receiving CPU takes an offered option to keep
the return and add the penalty yards rather than decline those yards. An
announced coffin-corner subtraction also applies to the punt-yardage reroll
after a kick-chart foul; it does not reduce the penalty yardage.

A punt result that is kept — by accepting a kicking-team keep-result option,
declining the foul, or enforcing a return-chart foul while the return survives
— retains its compact punt trace and dice evidence in the play log, including
the actual punt reroll and any `Ret:` return chain. A cancelled and replayed
punt, or a return cancelled by the five-versus-fifteen exception, suppresses
the compact trace. If penalty rerolls exhaust without producing a punt result,
the 40-yard fallback is not presented as a chart roll: no `P:` segment is
emitted, while any surviving return chain still shows its own trace.

Punt and return charts name different teams as offense. If both chart fouls
name the same actual team, the offended team can take the kick foul from the
previous spot or keep the resolved return with its return foul. These choices
enforce one foul. A genuine offset cancels the punt, preserves the down and
charges ten seconds. An accepted defensive foul or offset at period expiry
preserves an untimed down. An accepted offensive (kicking-team) foul at expiry
does not: the replay is an ordinary timed down, so the period can end. An
accepted kick foul preserves its own first-down rights and the original down
when no first down is awarded.
When a replay is announced, choose the next play from that preserved situation.
A return foul cannot exceed half the distance to the offender's goal line. A
half-yard spot rounds toward midfield, and the box score records the actual
assessed yards. When that cap reduces a foul, the play log names the chart
value and the enforced yards (for example, `OFF 15 on the return assessed
(14 enforced)`), matching the box score; a foul that fits in full is unchanged.

The game's five-versus-fifteen exception applies when opposite teams have one
five-yard foul and one fifteen-yard foul, and neither awards an automatic first
down. It disregards the five, cancels the return and assesses the fifteen from
the catch against the actual fouling team, using half the distance when needed.
The receiving team starts first and ten; canceled return scores and fumble
recoveries do not count. An accepted foul against the kicking team (a defensive
foul on the kicking team's chart) preserves an untimed down when time expires; a
foul by the kicking team itself does not.

After a touchdown, kick for one point or try for two if the season rules permit it.
Availability is controlled by [season YAML](seasons.md#season-rules), not just the year in the team name.
Conversion points belong to the touchdown's quarter, even if the live clock has
already advanced. The CPU keeps its own touchdown and accepts an eligible replay
penalty that erases an opponent's touchdown when that score is known at decision time.
On kickoff selection, `K` is the normal kick and `O` requests an onside kick. The kicking team
rolls for the kick distance and the receiving team then rolls its own dice for the return; the
compact trace shows both (`KO:` and `RT:`, or `RT:none` when the kick is not returned). Follow the current prompt;
an onside attempt does not guarantee recovery.

On a kickoff play-log entry, the `+N yards` line reports the receiving team's net return
yardage from the landing spot, including any enforced return foul. The resulting field
position stays on the `New:` line. Touchbacks and no-return kicks report zero return
yardage. Onside kicks have no return, so they report zero return yardage whether the kicking
or receiving team recovers. A kickoff that ends with the kicking team taking possession
after a return fumble reports zero return yardage.

In the 2024-2026 dynamic kickoff, a numerical kick is judged by where it lands relative to the
receiving team's 20-yard line through the goal line (the landing zone). A kick that lands in the
landing zone is live and may be returned; a return tackled in the end zone is a safety rather
than an automatic touchback. A kick that lands directly in the end zone is also live and
returnable, but if it is downed it is a touchback at the receiving team's 30 in 2024 and 35 in
2025-2026. In 2026, a kick from the 50-yard line places every touchback at the 20. A kick short
of the landing zone, or out of bounds, is dead at the receiving team's 40. Pre-2024 seasons keep
the legacy 20-yard touchback and 40-yard out-of-bounds spots. The engine models these outcomes
without simulating player alignment.

Onside-kick eligibility also follows the season: in 2024 an onside kick requires the fourth
quarter while trailing, in 2025 it requires trailing, and in 2026 it is available regardless of
score. The CLI and web reject or explain an ineligible choice rather than converting it to a
normal kick. Generic chart `TB` cells use the landing-zone touchback spot (20), while `OB` cells
use the out-of-bounds spot (40); numerical chart cells determine the actual landing zone. A `TB`
cell on the kickoff return chart means the kick was downed in the end zone: it uses the
landing-zone touchback spot (20) after a landing-zone kick and the direct end-zone touchback spot
after a direct end-zone kick.

Return charts (kickoff, punt, interception, and fumble/blocked-kick returns) follow one
procedure. `OFF` is a foul by the returning team and `DEF` a foul by the other team: the
return is rerolled for its result and the penalty is then assessed automatically against the
end of the return — backward for `OFF` (a return touchdown is wiped out and the ball placed
that many yards short of the goal line), forward for `DEF` (never a penalty touchdown) —
with half the distance applied near either goal line. Possession is never changed by a return
penalty, and there is nothing to accept or decline. Two fouls by the same team keep the larger
one; fouls by both teams nullify the whole play: a kick is re-kicked and a turnover or blocked
kick is replayed from the previous spot, with ten seconds run off. A fumble cell on a return is
resolved with the returning team's recovery roll; 17–19 (kept) or 37–39 (lost) give the
recovering team a fumble return on its interception-return chart, which can chain further,
provided the recovery is on the field. End-zone recoveries end that return: in the
opponent's end zone, the returning team's recovery is a touchdown and the other
team's recovery is a touchback; in the returning team's end zone, the other
team's recovery is a touchdown. A returning team recovering in its own end zone
gets a safety unless the original kick/interception end-zone rule allows a
touchback. Fumbles beyond the opponent's end line use the white-dice depth roll,
which remains visible in the trace.
The one decision on a return: when the reroll after a returning-team foul is a fumble that the
other team recovers, that team keeps the recovery or takes the penalty (which gives the ball
back to the returning team, backed up). Kickoffs prompt for it; the CPU keeps the recovery.

An interception caught in the intercepting team's own end zone is a separate in-play
coaching decision. The engine first reports the catch depth, score and clock, and rolls
no return dice. A human chooses `T` for the automatic touchback or `R` to attempt the
return; the CPU uses the same depth/score/clock policy. There is no pre-game return
setting. A catch on or beyond the end line is recorded as nine yards deep, and the
attempt must cross the goal line or the play is a touchback. After resolution the play
log reports the return yardage and ending spot, or the touchback/touchdown result.
When an interception return draws a return-chart foul, the compact `R:` segment
uses the resolving reroll die that produced the reported return yards, while
the `Ret:` trace keeps the penalty die and reroll visible. The return summary
names the pre-enforcement return endpoint and reports the enforced spot
separately when the foul moves the ball.

Kick-chart fouls remain re-kick decisions. On a kickoff, `OFF` identifies the
receiving team and `DEF` the kicking team in both chart phases. If that same
team fouls on the kick and return, the other team can take the kick-chart
re-kick or decline it and let the return-chart procedure stand. Fouls by
opposite teams offset and cause a real re-kick with ten seconds run off; the
existing cross-chart 5-versus-15 exception instead disregards the five-yard
foul and enforces the fifteen-yard foul from the catch, unless the kick-chart
foul specifies an automatic first down. The cross-chart trace retains the
original kick, distance rerolls, actual return rolls, and any re-kick.
An accepted kick-chart penalty re-kicks, so the compact trace shows only the
enforced re-kick rolls (including any return foul on that re-kick) and keeps the
accepted re-kick notice even when a nested choice is declined or ends in a
return-fumble decision.
Kickoff choices show the engine's kick/return preview and the re-kick spot.
The previous touchdown's field position is not a kickoff result. If retaining
the kick requires resolving a return foul or fumble, the preview identifies
that unresolved return; choosing does not roll extra dice for the preview.

### Quick Play with Defaults

Press Enter to accept the choice shown in each prompt, including plays and formations.
Defaults vary with down, distance, and context; they are conveniences, not a promise of optimal strategy.

## Play Resolution

1. The offense calls a play and the defense selects a formation.
2. Offensive and defensive dice select chart entries.
3. The [priority chart](priority-chart.md) combines those entries.
4. Secondary rolls, penalties, and special-play procedures apply as required.
5. The engine updates field position, possession, statistics, scoring, and time.

Common results include gains/losses, incompletions, interceptions, fumbles, breakaways, and penalties.
A BLACK offensive entry is not necessarily the final result; the defensive entry and priority chart still matter.
Asterisks and daggers mark sideline results; actual clock treatment depends on the situation.
See the [player priority reference and worked examples](priority-chart.md) for the combination table.

For an offensive fumble recovery with an advance, the action line separates yards before
the fumble, the recovery location, and yards advanced afterward. Recovery rolls 17–19
(offense) and 37–39 (defense) use the interception-return chart; a 39 is a chart return
like any other, and 19/39 are automatic touchdowns only on blocked kicks. The chart value
is not necessarily the actual advance, which stops at the goal line. Compact transaction
traces label the recovery roll (`R:`), advance roll and actual yards (`Ret:`), rerolls
(`Ret reroll:`), fumble returns (`FR:`), and raw chart result separately.
The action explanation also shows assessed return fouls and their rerolls,
including on interception and defensive fumble returns. Net return yards can
include enforcement; they are not necessarily the raw first chart cell.
If the offense retains the ball short of the line to gain, the play consumes its
original down; a recovery advance does not reset the series. Reaching the line
to gain earns a first down, while falling short on fourth down turns the ball over.
The defensive call is confirmed once as `Defense: Long Pass (E)`, for example; the
following `Offense runs:` line identifies the opponent's actual call. When a pace
modifier was requested, the call line names it in brackets, for example
`Offense runs: Medium Pass[out of bounds (+)]` or
`Offense runs: Short Pass[no-huddle, spike (S)]`. An ordinary call has no bracket,
so a paid designation is never confused with an unmodified snap; effect messages
(such as a skipped timeout or the ten-second charge) remain separate.

An ordinary offensive recovery at the fumble spot has no extra advance; its action
line labels the yards before the fumble and the net result. QB-time scrambles are
rushing actions even when the original call was a pass. Incomplete passes are
labeled separately from completed passes or runs for no gain, including penalty
choices. Non-scoring breakaways do not guarantee a touchdown.

CLI result output announces each touchdown, safety, made field goal, and first down
once, while keeping chart evidence in the technical details. An intentional QB kneel
uses the engine's kneel description rather than ordinary tackled-loss commentary. The
kneel loses two yards and, when possession is retained, increases the distance to
gain by two and advances the down; a fourth-down kneel turns the ball over at 1st
and 10, and a kneel from the offense's own 1- or 2-yard line records a safety without
the ordinary next-down update. Goal-to-go
status shows one location, for example `1st & Goal @ AWAY 6`.

Turnover-on-downs results and pass-interference first downs are announced once
in the final play output; penalty-choice previews and scoring summaries remain separate.

When rerolls produce the same foul more than once, the offended team is offered it
once. Distinct fouls stay separate choices: a different yardage, an automatic first
down, or pass interference. The play result is always option `[1]`, so penalty
options are numbered from `[2]` in both the options preview and the decision prompt,
and each foul keeps the same number in both places. The reroll log still lists every
rolled row.

On an ordinary scrimmage play, a penalty followed by a fumble resolves the recovery
before the choice. The offer names who recovered and the resulting down and distance,
or a touchdown, safety, or turnover on downs. Accepting the penalty discards the
fumble; declining applies the recovery and any return (including a recovery roll of
17–19 or 37–39) without rolling it again. A chained fumble return that ends in
offsetting fouls replays the down.

Colorful narration uses a separate random stream: displaying or reformatting a play
does not advance the game's dice/coaching RNG. Seeded interactive games from older
versions can consequently follow different sequences; rendering no longer affects
future game outcomes.

## Game Rules

- Four 15-minute regulation quarters; overtime follows the home team's season rules.
- In 2025+ overtime both teams get an opportunity to possess the ball; a
  first-possession touchdown is followed by the Try, kickoff, and the opponent's
  possession. The 10-minute regular-season period can still end in a tie.
- Four downs to gain ten yards, or reach the goal line in goal-to-go situations.
- Failing on fourth down turns over possession. Offsetting penalties replay the same down without
  changing possession; a replayed fourth down is not a turnover on downs. A nullified
  fumble, including one voided by offsetting return fouls, credits no scrimmage
  yardage or sack.
- Touchback placement depends on the event and applicable engine rules; do not assume every touchback is at the 20.
- Time depends on the play result and applicable modifiers; see [Time Management](clock-management.md).
- A touchdown on the last play of a half or of regulation still gets its try; the scoring team does not
  kick off afterwards, and a half-ending safety has no free kick. The second-half kickoff follows at halftime.

| Score | Points |
|-------|--------|
| Touchdown | 6 |
| Extra-point kick | 1 |
| Two-point conversion, when enabled | 2 |
| Field goal | 3 |
| Safety | 2 |

Two-point tries start at the opponent’s two-yard line when the season permits them.
A successful try adds exactly two points; a failed try adds none. A defensive
return to the opposite goal awards two points to the defense. Tries are untimed,
belong to the touchdown’s period, and do not add ordinary yardage, first downs,
or turnovers to the box score. The touchdown team still kicks off afterward,
except when halftime or the final result determines the next phase.

The scoring summary keeps the try on its touchdown's row. A good extra point or
two-point conversion is listed there, and so is a failed one ("Extra point is no
good." or "Two-point conversion is no good."). A failed try adds no points and
no separate scoring line, so the summary still totals to the final score.

## Strategy Tips

Mix runs and passes, then use your team's actual chart strengths rather than relying on play names alone.
Short-yardage runs and sneaks can be useful near the line to gain. Long yardage may favor passing,
but screens and draws can also exploit defensive expectations.

Standard is a balanced defensive starting point. Consider Short Yardage against short runs,
Short Pass against quick routes, or Long Pass against deep threats. Blitzes trade coverage for pressure.
No formation is universally best.

When trailing late, preserve time with no-huddle, sideline calls, and timeouts.
When leading late, protect possession and consider runs, kneels, and in-bounds calls.
See [clock management](clock-management.md) before combining modifiers.
