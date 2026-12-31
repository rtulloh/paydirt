# Browser Interface

[Documentation index](README.md) · [Installation](installation.md)

[Play Paydirt in your browser](https://rtulloh.github.io/paydirt/) without a
desktop installation or local game server. Running frontend/backend services
from source is covered in the [web development guide](../paydirt-web/README.md).

## Browser Edition

[Play the browser edition](https://rtulloh.github.io/paydirt/) using the
same game screen and Python engine, with no installed Paydirt application or
local game server. Choose from **1977 (28 teams), 1983 (28), 2024 (32), 2025 (32)**
and the fictional **2026 sample (2)**. The generated historical charts and disclosed
accuracy notes remain included.

Wait for **Loading the Python game engine…** to finish, then choose **NEW GAME**.
The first load downloads the Python runtime and packages from a public CDN and
requires an internet connection. Offline engine loading is not supported.

The browser edition supports durable game checkpoints and multiple season campaigns in this
browser. Use **Saved games** to resume and export a backup, and **Seasons** for schedules,
standings and team statistics. A storage failure is visible and retains the previous committed
save; retry saving instead of repeating an executed play. Offline engine loading remains unavailable.
Saves survive ordinary reloads and browser restarts in the same profile and site.
Export important games and seasons: clearing site data or moving to another
browser or device does not transfer local saves, and there is no cloud sync.
See [saved games](saved-games-and-standings.md) for storage boundaries.

The chart viewer can open a read-only copy of both teams' charts in another tab
or window. This uses browser storage for chart data only; it does not preserve
your game. If storage is blocked, continue using the chart viewer in the game tab.

The remaining instructions describe the shared game controls. References to
locally added seasons and backend sessions apply to the source web application;
browser-owned saves use the storage boundaries above. Bundled guide content can
be read after the app loads, but this does not provide offline engine loading.

## Main Menu

Start a new game or open the User Guide. The guide's player content and screenshots are bundled for offline reading.
Links to GitHub, release notes, and contributor documentation still need an internet connection.

![Main Menu](images/menu.png)

## Starting a Browser Game

Choose the **Home** and **Away** cards independently: each card has its own season
selector and searchable team picker, so a game can mix chart years. **PLAY AS** is a
separate choice, and the CPU coaches the other side. **⇄** swaps both complete
selections; if the two cards share a season, the picker offers the matching team
edition automatically. Exhibitions use the **HOME** card's season rules; custom
campaigns use their selected fixed rules year. Larger catalogs search by name, with an
option to search all seasons. The browser edition includes generated 1977, 1983, 2024 and
2025 teams plus the fictional 2026 Thunderhawks and Ironclads. Additional teams require
custom charts in a source checkout.

### Team Identity & Coach Assist

When either selected team has a team-tendency profile (currently the 2025
teams), the team picker shows a **COACH ASSIST** selector with **Off**,
**Hints**, and **Full** choices plus identity cards for the profiled sides.
Campaign fixtures offer the same selector in the **Game setup** dialog. Coach
Assist is human guidance only; **Difficulty** still controls CPU strength, and
changing one does not change the other. A side without a profile is omitted
rather than given an invented identity. In a mixed-season game where only one
side is profiled, the controls remain available and only that side is
described.

In game, the engine-owned briefing stays open after each play and across
possession changes until you dismiss it. Select **Hide panel** to collapse it to
a **Coach: Hints/Full** chip while any late-game clock note stays visible; the
hidden choice persists across possessions and saved-game resume. Select the chip
to reopen the briefing, or **Scouting details** for the profiles, this-game
observed samples, and definitions. **Hints** shows identity, scouting,
clock guidance, and the ordered offensive default play without numeric
estimates; **Full** adds chart-only offensive suggestions. The top three play
buttons show rank and target-rate badges (`Default` for #1, then `Coach 2` and
`Coach 3`), and the top suggestion remains the default play. The compact
briefing shows only the top suggestion; **Scouting details** lists all three
with their full chart metrics. Suggestions blend team identity with the same
game script as the clock note, so a run-first team or a late lead surfaces runs
while a late deficit surfaces passes; the explanation names the adjustment.
**Off** restores the classic defaults
(Medium Pass `7` on ordinary offense and Standard `A` on ordinary defense) and
hides the briefing. The briefing shows no PROE and no separate `Recommended:`
line; the recommendation is expressed through the highlighted default play.
Unprofiled seasons, legacy saves, and matchups without profile data show no
Coach Assist controls and keep the classic game interface.

Field-goal advice follows the same chart probability as the CLI. On fourth
down with coach assist active, the highlighted default is Field Goal when the
team's chart make probability is at least 35%, otherwise Punt. The percentage
hint shows on Easy always, on Medium only for borderline kicks (15-70%), and on
Hard only in Full mode; it is hidden otherwise. Attempting a field goal below
15% chart make, including 0%, opens a **FIELD GOAL WARNING** panel with **TRY
ANYWAY** and **CANCEL** before the play is submitted, regardless of difficulty
or coach assist. With coach assist off, classic defaults remain.

End-zone interception returns are a game-time decision only. There is no pre-game
return setting. When your team intercepts in its own end zone, the engine pauses
after locating the catch and shows the engine-provided catch depth, score and
clock before any return dice are rolled. Choose **Take touchback** or **Attempt
return**; the return counts the catch's end-zone depth, and the returner must
cross the goal line to avoid a touchback. The CPU decides at the same point from
catch depth, score and clock. Saved games retain the engine's in-play state.

![Team Selection](images/team-select.png)

![Start Game Options](images/start-game-menu.png)

## Coin Toss

Call the coin toss and follow the receive/kick prompts. The engine handles opening and second-half possession.

![Coin Toss](images/coin-toss.png)

## Game Screen

The scoreboard and field show the current period, score, possession, field position, down, distance, and clock.
Teams switch ends of the field at the end of every quarter. The ball and
first-down markers remain measured from the offense's own goal after each swap.
Each team's remaining timeouts appear as **TO: n** beneath its score, including
zero. **Call timeout** requests a timeout for your team; the opponent's count
is also visible whether you play home or away.
Read the play log for outcomes, penalties, and scoring details. Clock labels use
minutes and seconds: **Q2 0:41** means 41 seconds remaining in the second quarter.
New scrimmage-play entries show the clock at the start of the play, alongside
the starting down and field position. Older saved entries retain their recorded
clock values; their display also uses minutes and seconds.
Team names come from possession, so the home/away labels are correct whether you
play at home or away; your team always keeps the same play-log color. Entries
written by 1.10.6 and later record the pre-play possession explicitly. Older
saved games keep their recorded teams and colors unchanged, so an interception
or lost fumble from an older save still shows the team that ran the play.
Play-log entries follow the compact CLI hierarchy: the canonical defensive call
(for example **Defense: Standard (A)**), the offensive call (**Offense runs:
TE Short/Long**), the engine result narrative, and the compact resolution trace
(for example `(O:34→"BLACK" | D:2→"-3" | black)`). The trace keeps total rolls,
raw chart results, priority results and breakaway, punt, kickoff, interception,
fumble and return segments without repeating component-level dice breakdowns.
Scoring, turnovers, commentary, rule explanations, and the updated field position
remain visible in the play log.
Older saved entries without the structured labels fall back to a fixed play-key
name map and retain their recorded description.

![Kickoff and Scoreboard](images/kickoff-and-scoreboard.png)

## Browser Play Selection

On wide screens, **Play selection**, **Play log**, and **Game controls** appear side by side. On narrow screens, they stack in that order. The log opens on the latest play. Use **Show complete history** in Game controls to see earlier plays.
On offense, choose a running, passing, or special play. Select any available clock modifiers before executing it.
See [clock management](clock-management.md) for what those modifiers mean.

![Offense Play Selection](images/offense.png)

On defense, choose a formation to counter the CPU's offense. To request a
timeout after that play, select **Timeout (remaining left) [T]** under **Clock** in Game controls
before choosing the formation, or press **T**. Uncheck the selected option or
press **0** to clear it. The count is your team's remaining timeouts, whether you
play home or away. The engine charges one only when the result needs it;
incompletions, out-of-bounds plays and penalties already stop the clock.
The selection clears after the play is submitted, including when a penalty
decision is pending. No-huddle, out-of-bounds and spike controls apply on offense.
Hover over a modifier or the No Huddle button for its effect, cost, and shortcut.
On fourth down, wait for the opponent's decision. An early formation click waits
for that decision. The go-for-it banner and decision panel identify the opponent
team, including the season edition in mixed-season games. If the opponent punts
or attempts a field goal, use **EXECUTE PLAY** in its decision panel; if it goes
for it, choose your defensive formation.

![Defense Formation Selection](images/defense.png)

Resolve penalty choices when prompted. Penalties on kickoff and other returns are assessed by the
engine without a prompt; the only return decision — keeping a recovered fumble or taking the
penalty against the returner — is offered to the kicking team, and the CPU keeps the recovery.
If an accepted defensive or offsetting foul extends a period at 0:00, the play screen shows an
**UNTIMED DOWN** notice for the extra play and clears it from the engine's next game state.
Crossing the 2:00 mark in the second or fourth quarter shows a non-blocking **TWO-MINUTE
WARNING** notice naming the half once per half; it clears from the next game state.
The dialog shows engine-provided previews of the retained play and available
penalties, including which team recovered a fumble and the resulting down,
distance and field position when the engine can project them without another roll.
After your touchdown, choose **KICK XP (1 PT)** or, when enabled by the season,
**GO FOR 2!**. Choosing **GO FOR 2!** opens a try-play selector with the legal
run and pass calls (keys 1–9). Pick a play and select **TRY 2 POINTS**, or
**BACK** to return to the try choice without consuming it. The engine runs the
selected call against Standard defense from the two-yard line. Both choices use
the engine’s untimed try result; a failed two-point attempt scores zero. The field stays on the try spot,
keeping the scoring quarter’s end orientation, while the try choice and result are displayed even if the clock
advanced at the end of that quarter. The kickoff position, quarter-end field swap, halftime possession swap,
game-over state, or overtime handoff is applied once the result clears. When
applicable, the halftime or overtime announcement appears before the next
kickoff prompt. The same choices apply when you play as the home or away team,
including a saved game with a pending try. Follow kickoff and halftime prompts to continue; halftime appears once the engine reports
the first half over (after any outstanding try or penalty decision), and the team that received the opening
kickoff kicks off the second half. If regulation ends tied, an **OVERTIME** announcement appears
once any outstanding try or penalty decision is resolved. It states the governing rules for the game
(the home team's season rules, even in a cross-season matchup): the period length, whether sudden
death, modified sudden death, or both-possession rules apply, and whether a tied overtime period
ends the game as a tie. In 2025+ overtime, a first-possession touchdown does not end the game;
the Try, kickoff, and the opponent's possession follow.
Call the overtime coin toss with **HEADS** or **TAILS**. If you win, choose **RECEIVE** or
**KICK OFF**; if the CPU wins, it elects to receive and **CONTINUE** opens the kickoff. The toss and
every overtime play are written to the play log, labelled `OT1`, `OT2`, and so on. A game saved at
tied Q4 0:00 or during the toss resumes at the same overtime prompt. The final-score screen confirms
game completion, shows a labeled final box score for both teams, and has a **SHOW PLAY LOG**
toggle that opens the full play history at the latest play. Missing legacy statistics appear as
unavailable rather than zero. **NEW GAME** clears the result and returns to team selection.

The core engine determines legal choices, timing, scoring, and results; the browser displays them.
CLI keyboard commands in [Playing](playing.md) do not describe browser shortcuts.

## Team Charts

Select **CHARTS** on the game screen to open the chart reference. Choose either
team, then **Offense**, **Defense**, or **Special Teams**.
The sheets use the original Paydirt layout: numbered rushing and passing columns,
defensive formations A–F, roll rows, bold black grids, and colored result cells.
On wide desktop screens, the layout scales to show all 30 rows on one page.
**Offense** includes a compact **Special Plays** strip on its right, with the
roll rows aligned. On narrower screens the strip sits below Offense and sheets
keep scrolling so the cells remain readable. Expand **How to read the
charts** for the color and symbol legend; it starts collapsed to leave room for
the complete sheet. Printed values remain visible without relying on color.

Select **Open in new tab** or **Open in separate window** to keep the selected
team and sheet beside your game. The modal closes and you can continue playing;
the separate chart page has its own team and section controls. If the browser
blocks a separate window, use the new-tab link or allow windows for the game.
Chart links need the current backend game to remain available; after a server
restart, reopen charts from your active game.

**Special Plays** contains the breakaway (B), quarterback time (QT), and fumble
recovery columns beside Offense, with a narrow roll-number column on the right.
**Special Teams** includes kicks, returns, field goals, and extra
points. These are the charts loaded for the current game. Browsing them does not
roll dice or advance play. Close the viewer or press **Escape** to return to the game.

## Play History and Replays

**SAVE GAME** writes a complete engine checkpoint and confirms **Game saved locally.**
Actions also autosave. Open **Saved games** from the main menu to resume, rename, export, import,
or delete a named game. Both teams retain their independent chart years. A restored game resumes
its recorded phase and procedures rather than guessing from the displayed play history.
The checkpoint retains the authoritative play log, including resolved decisions and dice.

Legacy **SAVE REPLAY** retains the older displayed-history/debugging workflow where available;
it is separate from full engine checkpoints, [CLI saves](saved-games-and-standings.md), and
proposed deterministic engine-log replay tooling. Use the new checkpoint flow for reliable continuation.

Season and team selections, including imported replays, must refer to entries within configured season directories. Links to outside directories or assets are rejected.
