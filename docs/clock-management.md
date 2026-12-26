# Clock Management

[Documentation index](README.md) · [CLI controls](playing.md) · [Browser controls](web-interface.md)

## Time Management

The engine applies play timing, warnings, timeouts, and period boundaries. Clock controls request particular
procedures; they do not guarantee another snap if time has expired. Base timing is not changed by difficulty.
The examples below use CLI input; the browser exposes corresponding play controls.

### Incomplete Passes

An incomplete pass uses **five seconds** throughout regulation and overtime,
with no running-clock dead time. This adopts the incomplete-pass entry from
the 2008 rules' optional Alternate Timing Method (printed pages 22–23) for
the whole game; it does not enable that alternate method for other results.
No-huddle and in/out-of-bounds designations do not change these five seconds.

For example, `7T` followed by an incompletion uses five seconds and **no
timeout**. `7S` also needs no spike and charges no extra down. Defensive
timeout requests are likewise unnecessary. At 0:28, the incompletion leaves
0:23; with five seconds or less remaining it can still end the period.
A nullified play with offsetting fouls retains its separate ten-second timing,
and enforced scrimmage fouls use the policy below.

### Plays Involving a Foul

Scrimmage plays involving a foul use action time and any actual retained
return time, with **zero dead time**, from the supplied 2008 rulebook's
Alternate Timing Method (printed pages 22–23). This extends the existing
incompletion policy to flagged plays; ordinary clean-play timing is unchanged.

A run or completed pass uses five seconds plus the tens digit of the distance
covered, including losses: nine yards takes five seconds, 26 yards takes seven,
and a thirteen-yard loss takes six. An incompletion takes five seconds; a
fumble adds two. A retained turnover includes its actual return time. Accepted
fouls use the rerolled live-play action without resolving a hypothetical return;
enforcement yards are not live-play yardage. Standalone chart fouls without an
underlying live result use the five-second base action time. Hail Mary
interference uses its three-second base plus the distance's tens digit.

Choosing a penalty consumes no clock time. Resolution charges the play once,
and no extra spike or timeout is charged after the foul stops the clock.
The nine-yard completion at 1:25 with a declined foul therefore leaves 1:20,
preserving its first down and statistics. This clock stop also supersedes the
ordinary ten-second sideline timing on a flagged play.

Special kicks retain their existing timing; offsetting fouls retain their
separate ten-second timing. At expiry, only an accepted defensive foul or
offsetting fouls extend the period. An accepted offensive foul on a field-goal
attempt therefore replays the down on the clock: the replay interval can expire
the period, and it never creates a free snap. This is a selected use of the
rulebook's alternate method, not an implementation of that entire optional
system.

### Interceptions and Other Change-of-Possession Plays

A clean scrimmage interception uses **ten seconds**. The published timing
chart charges the intercepted pass ten seconds and the interception return
zero seconds; when a play fits more than one timing row, the chart requires
the shortest applicable time. This applies to a return, touchback or
pick-six alike. A deferred own-end-zone interception charges the same
ten-second change-of-possession time as any other scrimmage interception; it
does not keep the saved 25–45 second scrimmage range. A Hail Mary interception
is the exception: it keeps its separate 5–15 second timing, including when the
own-end-zone return choice is deferred.

For example, an interception beginning at Q2 0:41 leaves 0:31. It does not
consume the remaining 41 seconds merely because the return is described as a
long one. The ten-second play can still end a period when ten seconds or less
remain.

An offensive timeout request after an interception is not charged. The
change of possession already stops the clock, and a timeout cannot shorten a
ten-second play. The engine treats the request as unnecessary rather than
applying a second clock procedure.

An offsetting kickoff foul that consumes the remaining ten seconds holds the
original period at 0:00 for the re-kick. The replay resolves before the engine
advances the period or ends the game; it does not consume the next period's time.

### Natural Out-of-Bounds Results

A retained `*` or `†` result follows the season's out-of-bounds clock rule.
Before 1990, an out-of-bounds play stopped the clock throughout the game; the
engine models that stop with its ten-second elapsed-time treatment in every
quarter and overtime. From 1990 onward, normal timing applies except inside the
last two minutes of the first half and the last five minutes of the fourth
quarter, where only ten seconds elapse. A season rules file can override the
era default with `out_of_bounds_stops_clock`.

An ordinary defensive yardage adjustment preserves the sideline marker; a
defensive overrule replaces it. Secondary B/QT results supply their own marker.
Fumbles and sacks do not receive the natural sideline clock reduction. The
two-minute warning still stops a play that starts above 2:00 at 2:00. The `+`
designation requests the same ten-second sideline timing, while the `-`
designation forces normal in-bounds timing. Neither designation overrides the
separate timing of sacks, incompletions, or foul-stopped plays.

Timeout and spike checks use the same season-aware rule. A requested timeout or
spike is skipped when a natural sideline marker already stopped the clock, and
remains available outside the 1990+ final-minute windows.

### Touchdown, Try, and Kickoff Evidence

The CLI prints engine-owned `Clock:` records during touchdown sequences in
both new and resumed games: clock before/after, requested duration, actual
charged duration, and period expiry. PAT kicks are untimed and show a
zero charge. Fractional seconds are retained in the evidence;
a period reset to 15:00 is not time charged in the new period.

For example, from Q2 0:45 a 35-second touchdown play, untimed PAT, and
10-second kickoff exhaust the half. A 25-second play and five-second
kickoff leave 15 seconds for another snap, even if the kicking team
recovers a return fumble. These are illustrative durations, not inferred
rolls from an earlier game. This evidence does not change timing rules.

A quarter-one or quarter-three score announces `END OF QUARTER` with the score
itself, before the untimed try and before the kickoff, which is taken in the new
period. The announcement follows the `Clock:` record that reports the period
ended, so the reading order matches the game order. Halftime is the deliberate
exception: `END OF QUARTER 2` and the halftime summary still wait for the
second-half kickoff. The score, the period totals and the quarter the touchdown
is credited to are unaffected.

The announcement replaces only the banner. A CPU-vs-CPU game with statistics
enabled still prints its quarterly box score for that period, and a resumed game
that restores a scoring end-zone interception announces the period once.

## Saving Time

| Control | CLI example | Effect and tradeoff |
|---------|-------------|---------------------|
| No-huddle | `N`, then a play | Eligible 40-second sequences become 20 seconds; may trigger the no-huddle penalty procedure |
| Out-of-bounds designation | `7+` | Eligible play uses ten seconds (all game before 1990, final windows from 1990 on), with the applicable five-yard offensive cost |
| Timeout after a play | `7T` on offense; `AT` on defense | Eligible preceding play is reduced to ten seconds and the requesting team is charged a timeout |
| Standalone spike | `S` | A separate three-second clock-stopping play that consumes a down |
| Play-plus-spike modifier | `7S` | Requests a spike after an eligible play; total play-plus-spike time is capped at 20 seconds |

No-huddle is not a universal halving of every play's duration. Likewise, a designation does not remove
turnovers, penalties, or scoring: the actual result determines which timing procedures apply.
The five-yard designation adjustment can turn a small gain into a loss.

## Keeping the Clock Running

| Control | CLI example | Tradeoff |
|---------|-------------|----------|
| In-bounds designation | `3-` | Keeps an eligible result in bounds, at the applicable five-yard cost |
| QB kneel | `K` | Concedes two yards and adds two to the distance to gain; the down advances unless a fourth-down turnover or safety applies |
| Run | `1`–`4` | Usually keeps time moving, but the actual outcome still governs |

Do not combine `+` and `-` on one call. A play can still end a period or the game before another snap.

## Timeouts

Each team starts regulation halves with three timeouts; the budget resets at halftime.
Offense and defense can request them. Use a play/formation suffix (`7T` or `AT`);
entering `T` alone asks you to choose a play and is not a completed timeout call.

In the browser, select **Timeout (remaining left) [T]** in the modifier panel before
calling your offensive play or defensive formation. The **T** shortcut
selects it; **None [0]** or **0** cancels it. This requests a timeout after
the next play, using the same engine procedure as CLI `7T` or `AT`.
Modifier controls are disabled while a play or required decision is pending.

The browser CPU uses the shared AI's selected no-huddle, out-of-bounds, spike,
and punt options. Its offensive and defensive timeout policies request the same
engine procedure used by human controls. The engine applies a request only when
the resolved play needs it; a naturally stopped clock does not spend a timeout.
The timeout decision normalizes sacks and fumbles the same way as play timing:
a `SACK 0*` chart marker does not make a sack out of bounds, so a requested
timeout can still stop the clock after more than ten seconds; a lost fumble
uses the change-of-possession reason.

In a fourth-quarter last-possession situation, the shared AI reviews a trailing
fourth-down conversion against the clock after the existing end-of-half,
Hail Mary, and makeable tie/win kick priorities. Inside 30 seconds it requests
no-huddle and a sideline designation on the selected pass. It does not rely on a
following offensive timeout because the auto-game caller never requests one.
The designation stops a completion or an incomplete pass, but not a sack or a
fumble; those results can still exhaust the period.

A timeout is charged only when the core engine applies it. Requests with no timeouts remaining must not
shorten a play for free. Incomplete passes, existing clock stops, possession changes, penalties,
and completed spike procedures can make a requested timeout unnecessary or inapplicable.
The same elapsed time must not be reduced twice by overlapping adjustments.

The CPU uses shared clock-preservation thresholds across difficulty levels. Easy does not deliberately
waste its timeout budget, and Hard does not receive a different timeout allowance.
Two-minute warnings in the second and fourth quarters are handled automatically.

A trailing or tied CPU offense preserves its final-two-minute timeout policy.
In a tied regulation game inside the final two minutes, the CPU uses no-huddle
and eligible sideline calls and requests a timeout after a play that leaves
time, while leaving ordinary play selection intact instead of forcing a
pass-only two-minute drill. Outside that window, a fourth-quarter timeout is
requested only after the same season-aware hurry-up gate used for pace has
started a drive. This keeps a timeout from being spent ahead of an ordinary
in-bounds snap: in a no-two-point season the down-8 gate starts below 3:00,
while a conversion-era down 8 remains a one-possession state until its existing
pace threshold. The end-of-half timeout uses the same season-configured
`two_minute_drill.skip_when_leading_by` cutoff as Q2 hurry-up: trailing and tied
teams still call it, while a leading team stops once its lead reaches the
configured value (14 by default). `AI-035` tracks the fourth-quarter coupling.
A punt or field goal never requests an offensive timeout; that request is gated
before the shared timeout policy is evaluated.

A trailing CPU defense only spends a timeout while a comeback is still plausible.
One- and two-score deficits keep the existing fourth-quarter windows: inside two
minutes for any deficit, inside four minutes when trailing by at least eight, or
inside five minutes when trailing by at least fourteen.
A deficit requiring three or more scores must also fit a bounded scoring drive
for every remaining score and for the opponent's next score, because the timeout
does not end the opponent's possession. Thus down 32 with 4:30 left and down 17
with 2:58 left retain their timeouts, while a genuine two-score state still calls
one. This is coaching arithmetic, not a win-probability model. The end-of-half
timeout rules are unchanged. `AI-039` tracks this; `AI-035` covers the offensive
pace decision in the same late-game state.

## Spike Modifier and Combinations

`7S` means **Medium Pass followed by a spike**, not a free clock stop.
The spike must carry a down cost. For a `7S` call made on **first down**, the agreed rule is:
when the completion and spike both apply, the next play is **third down**, **even if the pass earns a first down**.
An **incompletion needs no spike**; it leaves second down without an extra spike cost.
Penalties must be resolved before deciding the spike's effect on down and clock.

The engine charges the extra down only when the spike actually applies. It
skips the modifier after an incompletion, out-of-bounds play, score, or loss of
possession (including a failed fourth down). A third-down play that falls short
can leave fourth down, then the spike itself turns the ball over on downs. No
additional chart roll or invented yardage is added. The engine reports the
final down, possession and field position for both CLI and browser displays.

A pending foul preserves the S request without applying its down/clock effect
early. The finalized foul stops the clock whether accepted or declined, so
neither resolution needs a subsequent spike. Offsetting fouls also need none.

The same engine ordering is used for new and resumed CLI games, whether the
defensive request comes from a human `AT` call or CPU coaching. The request
and pre-snap timeout budgets survive a pending foul without early charges.

For an applied spike modifier, the existing timing procedure caps the first play at 17 seconds and
adds three seconds for the spike, for at most 20 seconds total. This timing cap does not make the spike free.
Standalone `S` is a separate spike play and also consumes a down. If the modifier
consumes the final seconds after a completion, normal period-end handling still
applies, including game completion, overtime eligibility, or a pending untimed down.

### Spike and Defensive Timeout Priority

The agreed resolution order is **penalty decision, applicable timeout, then the planned spike**.
An applicable defensive `AT` stops the clock before the spike: charge the defense's timeout and
cancel the spike, without charging a spike-related down. A request with no timeout available cannot cancel it.
On an incompletion, neither a spike nor a clock-saving timeout is needed.
The engine log identifies the winning procedure: **Defensive timeout: clock
stopped. Spike cancelled; no spike down charged.** A newly reached two-minute
warning needs neither procedure. If a clock-saving procedure restores time
before halftime, it also restores that half's timeout budgets; fresh
second-half timeouts cannot pay for a first-half request. An unavailable
timeout leaves an otherwise eligible spike intact. If even the spike's
20-second cap cannot preserve an already ended period, no late spike is charged.

The engine also gives an offensive timeout request precedence over a spike
when both are requested on the offensive call, such as `7ST`. Preserving
offensive `T`/`T+S` across a penalty choice remains separate work (RULE-006).

### Worked Spike Examples

All examples start on **first down**, with possession retained, no score ending the sequence,
and enough time for the stated actions. Rows without penalties assume none occurs.
Downs in this table describe the implemented spike/defensive-timeout procedure.

| Calls and outcome | Spike / timeout treatment | Next play |
|-------------------|---------------------------|-----------|
| `7S`: complete for 4 yards on first-and-ten | Apply spike; if the completion is capped at 17 seconds plus a three-second spike, the total is 20 seconds | Third-and-six |
| `7S`: complete for 12 yards on first-and-ten | The first-down gain does **not** waive the agreed spike down cost | Third-and-ten at the new spot |
| `7S`: incomplete | No spike needed; no extra three seconds or spike down | Second-and-ten |
| `7S` against `AT`: complete for 4 yards; defense has an applicable timeout | Charge defense; use timeout timing instead of the spike sequence | Second-and-six; no spike-related down |
| `7S` against `AT`: complete for 4 yards; defense has no timeout left | Reject the unavailable timeout; apply the spike normally | Third-and-six |
| `7S` against `AT`: incomplete | No spike and no timeout charged | Second-and-ten |
| `7S` with a penalty flag | Resolve acceptance/declination and enforcement first | Use the enforced down/distance; the foul clock stop requires no spike |

For the first row, starting at 0:30 and using the full 20-second sequence leaves 0:10.
Starting with exactly 0:20 can leave **zero**, so a field-goal attempt is not guaranteed.
An already stopped out-of-bounds play needs no additional spike. Check the
engine's finalized result: an incompletion, accepted or declined foul, or useful
defensive timeout must not be mistaken for a completed play followed by a spike.

## CPU Multi-Score Hurry-Up

In regulation Q4, the CPU requests hurry-up strictly below 3:00 when it trails by a deficit that requires at least two scoring possessions under the season's conversion rules. A no-two-point season treats an eight-point deficit as two scores; a season with two-point tries treats it as one. Exactly 3:00, earlier quarters, overtime, and CPU leads retain their existing pace. Tied regulation games use the separate final-two-minute clock window described under Timeouts.

The qualifying state carries no-huddle through ordinary and special offensive branches. Passing calls may also use the existing out-of-bounds designation policy. The fourth-quarter offensive timeout decision uses this same gate, so a timeout spent to preserve a late multi-score drive is followed by a compatible pace plan rather than an ordinary in-bounds play.

## Final Seconds Strategy

Before calling a play, check time, downs, field position, score, and remaining timeouts.

- Need to preserve time with a timeout available: consider `7T`.
- No timeout: consider no-huddle or `+`, accepting their tradeoffs; a standalone spike also spends a down.
- Need a field-goal attempt after a gain: `7S` can help only if enough time remains after the combined sequence.
- Need a touchdown on the last snap: consider a legal desperation pass, not a field goal that cannot overcome the deficit.

For example, with 30 seconds remaining, an eligible `7T` may leave about 20 seconds.
The next call must be chosen from the actual outcome and time remaining—not a scripted assumption that
there will be two more snaps. A 20-second play-plus-spike starting with exactly 20 seconds can leave **zero**.
