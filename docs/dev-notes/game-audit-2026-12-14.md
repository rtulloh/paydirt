# December 14 CLI game audit — 1983 Washington at Green Bay

Status: local play-test observations from one Hard CLI game; no gameplay
changes or release qualification. The raw play narrative remains local.

## Reconciled game results

Human Washington beat Hard Green Bay 38–35. The game reached Q4 0:00 with
Washington at Green Bay 47 after a two-yard Line Plunge at 0:21; no tied or
pending decision remained.

| Metric | Washington | Green Bay |
|---|---:|---:|
| Quarter points | 7 / 7 / 14 / 10 | 7 / 14 / 0 / 14 |
| First downs | 26 | 20 |
| Total yards | 390 | 424 |
| Rushing yards | 224 | 27 |
| Gross / net passing yards | 166 / 166 | 400 / 397 |
| Turnovers | 1 | 3 |
| Interceptions / lost fumbles | 0 / 1 | 1 / 2 |
| Printed penalties / yards | 4 / 34 | 5 / 41 |
| Sacks allowed / yards lost | 1 / 0 | 1 / 3 |

The 152 pre-play headers contain no within-quarter clock regressions. Human
call tracking records 89 calls: 83 scrimmage plays (49 runs, 34 passes), four
punts, one field goal, and one kneel. The postgame tendency summary tracks the
same 83 scrimmage calls and prints `1st down (any distance)`, `2nd & 7+`,
`3rd & 4-6`, and `4th & 1-3`.

## Clock and procedure checks

All 31 recorded incompletions consume five seconds. Both two-minute warnings
occur, and the final play runs off the last 0:21 without a pending kickoff or
PAT. The only header gaps above 45 seconds are touchdown/PAT/kickoff sequences:
Q1 10:10→9:23 (47 s), Q2 8:54→8:03 (51 s), Q3 9:31→8:43 (48 s), and Q4
15:00→14:11 (49 s). The 23-second Q4 6:05→5:42 gap is the field goal and
kickoff sequence.

All 28 clock trace lines (56 endpoints) match the truncated header times; 25
endpoints across 16 lines would differ if the trace rounded to nearest seconds.

## Coaching and timeout review

Green Bay began Q4 trailing 35–21 and ran ordinary offense through Q4 3:25
while trailing 38–21. Its first Q4 no-huddle snap came at 2:42, after a
touchdown made the score 38–28; it attempted onside kicks after both
fourth-quarter touchdowns at 38–28 and 38–35.

The CPU used a defensive timeout at Q4 2:17 and offensive timeouts at 1:30 and
1:05, both after clock-consuming completions (22 and 9 yards). It called no
timeout in the 3:00–4:00 window before the hurry-up gate fired. This confirms
the pace-gate behavior in AI-035; no timeout-without-hurry-up state appeared.

## Ticket review

Play-test evidence confirmed the closed scope of seven tickets:

- [AUD-033](https://github.com/rtulloh/paydirt/issues/249): Q2 3:11 duplicate
  `DEF 5` rerolls were logged twice while the penalty menu collapsed to one
  `[2]` option.
- [AUD-024](https://github.com/rtulloh/paydirt/issues/61): the postgame printed
  the distance-band labels listed above.
- [AUD-032](https://github.com/rtulloh/paydirt/issues/247): all 56 clock trace
  endpoints match truncation.
- [AI-038](https://github.com/rtulloh/paydirt/issues/248): Green Bay's first Q4
  possession at 14:11 was 14 points down, followed by ordinary offense with no
  quarter-long no-huddle.
- [AI-035](https://github.com/rtulloh/paydirt/issues/37): no timeout occurred in
  the 3:00–4:00 window; no-huddle began at 2:42, and offensive timeouts followed
  clock-consuming completions at 1:30 and 1:05.
- [AUD-025](https://github.com/rtulloh/paydirt/issues/62): Q2 5:26 punt-fumble
  commentary described the return before the fumble, named the recovery team
  and spot, and invented no return yards.
- [AUD-017](https://github.com/rtulloh/paydirt/issues/54): Q1 6:59 retained
  fumble `+23 yds FIRST DOWN!` printed one FIRST DOWN marker.

Open-ticket observations:

- [TRACE-001](https://github.com/rtulloh/paydirt/issues/207): ordinary QB-time
  sacks exposed `QT:37→0` and `QT:25→-3`. No QB-time scramble, retained fumble,
  lost fumble, or safety occurred, so remaining coverage stays pending.
- [AUD-005](https://github.com/rtulloh/paydirt/issues/42): Q1 6:59 retained
  fumble wording is team-relative and clean. No advance rolls, negative
  retained-fumble headline, or fumble-advance touchdown occurred, so the broader
  wording caveat remains unverified.
- [AUD-006](https://github.com/rtulloh/paydirt/issues/43): ordinary touchdown,
  field-goal, first-down, and kneel announcements did not repeat. No defensive
  fumble score, safety, or fourth-down kneel occurred, so the ticket stays open.
- [TRACE-003](https://github.com/rtulloh/paydirt/issues/209): already closed;
  compact CPU traces identified `Short Pass[out of bounds (+), no-huddle]`,
  `Medium Pass[out of bounds (+), no-huddle]`, and `Te Short Long[no-huddle]`,
  while unmodified calls had no bracket suffix. Both out-of-bounds-designated
  plays were incompletions, so designation-cost behavior was not established.
- [AUD-019](https://github.com/rtulloh/paydirt/issues/56): Q3 13:39 defensive
  recovery says `Fumble at the own 48, recovered by the defense at the spot`;
  Q1 7:46 QB Sneak lost fumble says `GB '83 falls on the loose ball` with no spot
  prose and keeps `F@71` in the trace. Neither narrative printed raw internal
  coordinates, so the ticket remains open.
- [CPU offensive timeout-skip attribution](https://github.com/rtulloh/paydirt/issues/276):
  new Low-priority follow-up. At Q4 1:45, 1:30, and 1:20 the CPU's offensive
  timeout requests were correctly skipped after an incompletion or
  out-of-bounds result, but the messages omitted CPU attribution while the
  human was on defense. The earlier #58 fix covered CPU defensive skips only.

This audit changes documentation only. Player guides require no update because
no supported controls, rules, or behavior changed. Documentation and tracker
checks validate this note and its comments; they do not qualify a release.
