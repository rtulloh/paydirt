# December 14 CLI game audit — 1983 Patriots at Bills

Status: local play-test observations from one Hard CLI game; no gameplay
changes or release qualification. The raw play narrative remains local.

## Reconciled game results

Human New England beat Hard Buffalo 21–16 in the Week 8 record. The game ended
on a Q4 0:06 completion with no pending PAT or kickoff.

| Metric | Patriots | Bills |
|---|---:|---:|
| Quarter points | 0 / 0 / 7 / 14 | 3 / 10 / 0 / 3 |
| First downs | 22 | 17 |
| Total yards | 341 | 378 |
| Rushing yards | 180 | 42 |
| Gross / net passing yards | 161 / 161 | 346 / 336 |
| Turnovers | 1 | 2 |
| Interceptions / lost fumbles | 0 / 1 | 1 / 1 |
| Printed penalties / yards | 5 / 45 | 9 / 48 |
| Sacks allowed / yards lost | 0 / 0 | 2 / 10 |

The 149 pre-play headers contain no within-quarter clock regressions. New
England's 180 rushing yards reconcile as 172 conventional rushing yards plus an
8-yard QB scramble. New England's 161 passing yards include no sacks; Buffalo's
346 gross passing yards less 10 sack yards equal 336 net.

Penalty reconciliation: New England's five accepted fouls are four 10-yard
offensive penalties and one 5-yard defensive return foul (45 yards). Buffalo's
nine accepted fouls are 5 + 10 + 10 + 2 + 1 half-distance-adjusted offensive
yards plus four 5-yard defensive penalties (48 yards). The Q3 kickoff `OFF 5`
was declined and is not in the totals.

New England missed all three field goals (29, 41, and 33 yards; chart results 6,
18, and 6 against needs of 12, 24, and 16), while Buffalo made all three (22, 25,
and 18 yards). The scoring summary matches the play-by-play. A Q4 pick-six was a
39-yard return with 10 seconds charged, and the final Q4 0:06 completion gained
14 yards as the clock expired. The postgame tendency summary tracks 73 New
England scrimmage calls: 40 runs (55%) and 33 passes (45%).

## Clock and procedure checks

Both two-minute warnings appear (Q2 2:00 and Q4 2:00). The only header gap above
45 seconds is Q4 1:07→0:16 (51 seconds), the winning touchdown, PAT, and kickoff
sequence. All 12 clock trace lines (24 endpoints) display truncated times; 12
endpoints across eight trace lines would differ under round-to-nearest rounding,
reconfirming closed [AUD-032](https://github.com/rtulloh/paydirt/issues/247).

At Q3 0:19, the period-ending touchdown's trace reported `period ended`, then
`END OF QUARTER 3` printed before the untimed extra point and kickoff. The
kickoff then consumed Q4 time from 15:00 to 14:46. Halftime ordering was
unchanged (`END OF QUARTER 2` preceded the halftime banner and stats). This
confirms the fix for [FLOW-043](https://github.com/rtulloh/paydirt/issues/253),
which was closed after this audit.

## Coaching and timeout review

Buffalo entered no-huddle at Q2 1:21 while leading 6–0, scored at 0:58 to lead
13–0, recovered a kickoff-return fumble at its own 40, and used CPU timeouts at
0:20 (after a +5 run) and 0:10 (after a +10 screen). At the time of the game,
the 1983 conservative profile's `skip_when_leading_by=7` disabled the Q2
hurry-up at a 13-point lead while `should_call_timeout_on_offense()` still
hardcoded a 14-point Q2 cutoff. Follow-up
[#279](https://github.com/rtulloh/paydirt/issues/279) made the timeout use the
season setting and set the Q2 lead cutoff to 14 for all era defaults, so the
hurry-up and timeout decisions now agree. This was outside the final-seconds
review.

In Q4, Buffalo trailed 21–16 from 0:16. From its own 31 it entered no-huddle and
called `Te Short Long`, which was sacked for -7. A CPU timeout stopped the clock
at 0:06; from its own 24 it called `Te Short Long` again for +14 and the game
expired. The final timeout request printed a bare
`[Timeout SKIPPED - no time would be saved]` with no CPU attribution while the
human was on defense ([#276](https://github.com/rtulloh/paydirt/issues/276)). No
defensive timeout occurred, and there was no Q4 timeout in the 3:00–4:00 window.

The final-seconds calls are consistent with Hard's documented imperfect
sampling policy, not an implementation defect. From its own 31 with 16 seconds
left Buffalo needed 69 yards, and from its own 24 with six seconds left it
needed 76; the 1983 Bills `T/E S/L` chart maxes at 53 base yards (at most 57
after the largest defensive adjustment on these two charts), so neither call
could score. However, Hard's hurry-up policy deliberately samples a weighted
mixture that increases passing pressure with urgency while retaining chart
strength, down/distance targets, and recent-call variety; it does not filter
ordinary downs by exact scoring reach. The behavior was initially filed as
[#277](https://github.com/rtulloh/paydirt/issues/277) and then closed as working
as designed after review. Avoiding those calls would require a new bounded
endgame coaching rule, not a bug fix. The existing fourth-down scoring-distance
ticket ([#31](https://github.com/rtulloh/paydirt/issues/31)) and end-of-half
fourth-down punt ticket ([#257](https://github.com/rtulloh/paydirt/issues/257))
remain separate.

## Ticket review

- [#253 FLOW-043](https://github.com/rtulloh/paydirt/issues/253): closed with Q3
  0:19 play-test evidence; project status changed to Done and `awaiting-playtest`
  removed.
- [#247 AUD-032](https://github.com/rtulloh/paydirt/issues/247): already closed;
  all 24 clock trace endpoints match truncation in this game.
- [#145 FLOW-025](https://github.com/rtulloh/paydirt/issues/145): Q4 15:00 kickoff
  reproduced the duplicate decline option (`[1]` and `[3]` both gave Buffalo
  1st & 10 at its own 18). Commented with evidence; kept open until the local
  fix is committed and rechecked.
- [#57 AUD-020](https://github.com/rtulloh/paydirt/issues/57): Q1 0:31 punt
  penalty menu had three distinct choices, but the play-result preview still
  printed `Offensive penalty, 5 yards` instead of the punt result. Commented;
  kept open.
- [#259 AUD-038](https://github.com/rtulloh/paydirt/issues/259): all three misses
  confirmed the compact numeric-short text (`NO GOOD - SHORT` plus the
  shortfall). `NG`, `BK`, `F`, and CLI/web parity remain unconfirmed or
  incomplete; commented and kept open.
- [#276](https://github.com/rtulloh/paydirt/issues/276): Q4 0:06 bare timeout-skip
  message reproduced without CPU attribution; commented and kept open.
- [#207 TRACE-001](https://github.com/rtulloh/paydirt/issues/207): QB-time
  scramble and sacks showed `QT:36→8`, `QT:25→-3`, and `QT:36→-7`; no QB-time
  fumble occurred, so it remains awaiting play-test.
- [#256 AUD-037](https://github.com/rtulloh/paydirt/issues/256): a Q4 pick-six
  summary included the return narrative but printed
  `NE '83 returns it for a TOUCHDOWN!.`; the ticket's punt-return path was not
  exercised, so it remains open.
- [#277](https://github.com/rtulloh/paydirt/issues/277): initially filed for the
  final-seconds ordinary-down calls, then closed as not planned after review
  confirmed the calls match Hard's documented fallible hurry-up policy.
- New issue [#278](https://github.com/rtulloh/paydirt/issues/278)
  (`[UX] Half-distance penalty wording prints "1 yards" and mixes yds/yards`,
  requested Low) was filed with evidence and added to the release-planning
  project in Backlog. The project's Priority single-select field currently has
  no configured options, so the priority value could not be stored there.

This audit changes documentation only. No supported gameplay, controls, rules,
or player guidance changed, so no player-guide update is required. Raw play logs
and local audit artifacts remain local and are not committed.
