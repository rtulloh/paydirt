# Team tendencies manual play-test plan (2025 POC)

**Status:** Developer-only test plan used for the 2025 POC on branch
`poc/team-tendencies-2025`, now merged into `main` for the v1.14.7 release.
It covers the CLI pilot and the browser UI follow-up after the automated
calibration in [the POC note](team-tendencies-2025-poc.md).

## Purpose

The automated audits establish that team profiles move CPU play selection in
the expected direction without overwhelming difficulty or Hard's opponent
model. Manual play-tests answer the questions a simulation cannot:

- Does a team's personality feel recognisable in a real played game rather than
  just in aggregate call shares?
- Does coach assist give Easy and Medium players useful, honest hints without
  becoming a chart-odds solver?
- Is coach assist clearly independent of difficulty, and does the one-shot
  possession display plus `Z` redisplay behave predictably?
- Are there obvious presentation, flow, or scouting-text problems that should
  be fixed before merging or packaging the POC?

These games are **face-validity and usability evidence**, not a win-rate or
statistical-power study. A sensible call can still lose, and a short manual
sample cannot prove small differences in blitz rate.

## What the CLI currently records

The CLI has no automatic play-by-play log and does not auto-save at game end.
The first-round capture therefore uses an external terminal transcript:

- `script` records the full terminal session, including status lines, human
  entries, `Defense shows: ...`, `Offense runs: ...`, results, and coach-assist
  text. This is the primary audit artifact.
- Pressing `W` at a play-selection prompt writes `paydirt_save.json` in the
  current directory and continues the game. It contains score, clock,
  down/state, aggregate statistics, and at most the last 96
  `offensive_call_history` entries. It does **not** contain defensive calls,
  full play order, difficulty, or coach-assist level. It is a secondary backup,
  not the audit record.
- Any `*_ai.json` file is the CPU's saved opponent model of the human, not a log
  of CPU calls. Saving with `W` may create it; keep each game in its own
  directory so it cannot leak into another test game.
- The standings prompt always appears at game end. Answer `n`; the CLI's
  `--record` flag is parsed but does not suppress the prompt in this POC.
- A resume does not remember difficulty or coach-assist level. Put `--load`
  first and re-specify those options explicitly.
- `--auto` is not suitable for this study: automatic games use balanced AI, so
  `-d hard` does not enable interactive Hard analysis.

Use `--compact` for every game. In compact mode the human sees the CPU's
formation (`Defense shows: ...`) and the CPU's called play (`Offense runs:
...`), which are the lines needed to audit tendency fidelity.

## Setup

Run these commands from a terminal in the repository checkout. On macOS,
`script -q FILE COMMAND` writes the transcript to `FILE` while still displaying
the game normally.

```sh
ROOT=/Users/rtulloh/work/paydirt
OUT="$ROOT/.ai-audits/manual-play/2025"

run_paydirt() {
  local id="$1" home="$2" away="$3" difficulty="$4" assist="$5"
  local dir="$OUT/$id"
  mkdir -p "$dir"
  (
    cd "$dir"
    PYTHONPATH="$ROOT" script -q transcript.log \
      "$ROOT/.venv/bin/python" -m paydirt --play --compact \
      --home "$home" --away "$away" -d "$difficulty" --coach-assist "$assist"
  )
}
```

Notes:

- Put `--home` before `--away` so the human controls the named home team.
  Reversing the flag order changes which side the human controls.
- Always pass an explicit `--coach-assist hints`, `full`, or `off`. `auto`
  deliberately preserves the legacy Easy-only default and would blur the
  difficulty/assist comparison.
- Keep `--compact` and explicit `-d` in every command.
- `transcript.log`, an optional `paydirt_save.json`, any `*_ai.json`, and
  `notes.md` all stay under ignored `.ai-audits/manual-play/2025/<game-id>/`.
  Never commit or paste raw transcripts into issue reports.

To resume a game after pressing `W`, use a separate terminal in the same
directory, put `--load` first, and repeat the options:

```sh
cd "$OUT/<game-id>"
PYTHONPATH="$ROOT" script -q -a transcript.log \
  "$ROOT/.venv/bin/python" -m paydirt --load paydirt_save.json --compact \
  -d medium --coach-assist hints
```

The `-a` appends the resumed session to the existing transcript.

## Test matrix

### Phase A: opponent personality and scout hints

Human: `2025/Patriots` (`balanced` offense, `balanced` defense, 4-3 base). The
human plays home. All six games use **Medium + explicit `hints`** so the focus
is on the CPU identity and the scouting panel rather than chart suggestions.

| Game ID | CPU away team | Relevant CPU identity | Primary check |
|---------|---------------|-----------------------|---------------|
| `g01-pats-ravens-med-hints` | `2025/Ravens` | `run_first` offense, `balanced` defense, 3-4 base | CPU offense stays run-leaning without becoming a one-play caricature |
| `g02-pats-cardinals-med-hints` | `2025/Cardinals` | `pass_first` offense, `balanced` defense, 3-4 base | Contrast with g01; CPU offense stays pass-leaning |
| `g03-pats-vikings-med-hints` | `2025/Vikings` | `balanced` offense, `blitz_heavy` defense, 3-4 base | High-blitz identity appears in normal defensive situations |
| `g04-pats-eagles-med-hints` | `2025/Eagles` | `balanced` offense, `coverage_first` defense, 3-4 base | Low-blitz identity contrasts with g03 |
| `g05-pats-rams-med-hints` | `2025/Rams` | `pass_first` offense, `four_man_pressure` defense, 3-4 base | Low blitz and honest `four_man_pressure` scouting text |
| `g06-pats-saints-med-hints` | `2025/Saints` | near-neutral/near-balanced roster profile, 4-3 base | Control game; calls should feel less strongly tilted |

Commands:

```sh
run_paydirt g01-pats-ravens-med-hints 2025/Patriots 2025/Ravens medium hints
run_paydirt g02-pats-cardinals-med-hints 2025/Patriots 2025/Cardinals medium hints
run_paydirt g03-pats-vikings-med-hints 2025/Patriots 2025/Vikings medium hints
run_paydirt g04-pats-eagles-med-hints 2025/Patriots 2025/Eagles medium hints
run_paydirt g05-pats-rams-med-hints 2025/Patriots 2025/Rams medium hints
run_paydirt g06-pats-saints-med-hints 2025/Patriots 2025/Saints medium hints
```

Limits of Phase A:

- Phase A opponents are mostly 3-4 teams, with the Saints the lone 4-3 opponent.
  The scouting panel should show each front consistently; use a later 4-3
  opponent such as the Bengals or Bills if a direct front contrast is needed.
- `four_man_pressure` and `coverage_first` currently both use only the low
  `blitz_bias` in CPU selection. Pressure rate affects the identity label and
  coach-assist text, not a separate pressure-without-blitz tactic. g05 can
  confirm low blitz and wording, not a distinct on-field pressure behavior.
- One game per team is a feel check. For directional blitz evidence, repeat the
  g03 and g04 matchups in fresh directories two to three more times so the
  sample reaches roughly 150-200 CPU defensive calls per extreme identity.
  Automated audits remain the evidence for larger-sample rates.

### Phase B: coach assist independent of difficulty

Human: `2025/Bengals` (`pass_first` offense, `coverage_first` defense), playing
home against CPU `2025/Ravens` (`run_first` offense, `balanced` defense).

| Game ID | Difficulty | Coach assist | Primary check |
|---------|------------|--------------|---------------|
| `g07-bengals-ravens-easy-hints` | Easy | `hints` | Identity/scouting guidance appears on Easy without chart odds |
| `g08-bengals-ravens-easy-full` | Easy | `full` | Hints plus chart-based offensive suggestions ordered with team identity and recent-call variety |
| `g09-bengals-ravens-med-hints` | Medium | `hints` | Same hint style is available on Medium |
| `g10-bengals-ravens-med-full` | Medium | `full` | Full assist is available without changing Medium CPU strength |
| `g11-bengals-ravens-med-off` | Medium | `off` | No coach-assist panel; clean control for the assist experience |
| `g12-bengals-ravens-hard-hints` (optional) | Hard | `hints` | Assist remains available on Hard while Hard's model stays primary |

Commands:

```sh
run_paydirt g07-bengals-ravens-easy-hints 2025/Bengals 2025/Ravens easy hints
run_paydirt g08-bengals-ravens-easy-full 2025/Bengals 2025/Ravens easy full
run_paydirt g09-bengals-ravens-med-hints 2025/Bengals 2025/Ravens medium hints
run_paydirt g10-bengals-ravens-med-full 2025/Bengals 2025/Ravens medium full
run_paydirt g11-bengals-ravens-med-off 2025/Bengals 2025/Ravens medium off
run_paydirt g12-bengals-ravens-hard-hints 2025/Bengals 2025/Ravens hard hints
```

The same matchup is intentional: it isolates the assist and difficulty
presentation from opponent-profile changes.

## Browser UI play-test plan

Run the browser from source using the two development services described in
[paydirt-web/README.md](../../paydirt-web/README.md) and open
`http://localhost:5173`. Use a fresh browser profile or clear saved POC sessions
so checkpoint behavior is not confused with an older session. The browser build
contains the public 2025 profiles and the public 2026 sample teams. Production
UI support remains intentionally conditional: unprofiled seasons and legacy
saves must stay classic.

The browser does not need a separate game log for this pass. Use the on-screen
play log, final statistics, and screenshots/notes under ignored
`.ai-audits/manual-play/2025/ui/` when a visual finding needs evidence.

### UI test matrix

| Case | Teams and human side | Settings | Primary checks |
|------|----------------------|----------|----------------|
| `ui01-2025-hints` | Human `2025/Bengals` home vs CPU `2025/Ravens` | Medium, `Hints` | Team picker shows both identity cards and a `Hints` default; in-game briefing appears once, collapses to `Coach: Hints`, reopens from the chip, and the scouting drawer shows profiles, definitions, and sample-labeled observations; clock advice appears only when relevant; no chart-only suggestions |
| `ui02-2025-full` | Human `2025/Bengals` home vs CPU `2025/Ravens` | Easy or Medium, `Full` | Briefing includes chart-only suggestions and honest framing; top suggestion is the highlighted default; recent calls rotate and are labeled; no `Recommended:` line or PROE; turning Coach off returns defaults to classic `7`/`A` |
| `ui03-coach-off` | Human `2025/Bengals` home vs CPU `2025/Ravens` | Medium, `Off` | No briefing, no `Coach` chip, no default highlight, and classic defaults from the first snap |
| `ui04-unprofiled` | Human and CPU from `2026` | Any difficulty | No identity cards, no Coach Assist selector, no coach chip/panel; the classic game UI is unchanged |
| `ui05-mixed-home-profile` | Human `2025/Ravens` home vs CPU `2026/Ironclads` away | Medium, `Hints` or `Full` | Coach Assist remains available; home side is the only profile shown; briefing omits an empty opponent column; scouting drawer lists only the 2025 Ravens; 2025 rules govern the game |
| `ui06-mixed-away-profile` | Human `2026/Ironclads` home vs CPU `2025/Ravens` away (or human `2025/Ravens` away) | Medium, `Hints` | Coach Assist remains available for the one profiled side; only the Ravens profile appears in briefing and scouting drawer; unpaid/unprofiled side is not given invented identity; home-edition rules still govern |
| `ui07-checkpoint` | Any profiled game | Toggle `Off`/`Hints`/`Full`, play a snap, save, reload/restore | Coach mode survives checkpoint restore; an existing briefing does not replay as a new possession; defaults and observations remain consistent; no duplicate play-log entries or save failures |

### Browser-specific checks

- **One-shot briefing:** the verbose panel opens on the first human snap and on
  a genuine change to the human side, but does not reopen on every play once
  acknowledged. Hiding it keeps the chip and any active clock tip available.
  Opening the chip after dismissal shows the current briefing without changing
  the underlying calls.
- **Coach controls are independent:** changing Difficulty must not change Coach
  Assist, and switching Coach Assist must not change CPU difficulty or the CPU's
  team identity. `Off` must be available even when profiles exist.
- **Identity cards:** cards show broad identity, base front (`3-4`/`4-3`),
  coaching note, and the current season/team. They must not show PROE. Cards
  follow the selected home/away seats, including when the human chooses `AWAY`,
  and only the profiled seat is rendered in a mixed-season game.
- **Scouting details:** the drawer opens from the briefing, closes with Escape,
  close button, or backdrop, and shows only profiled teams. Observed lines keep
  denominators (for example, `4/11 calls`) and reset appropriately on drives.
- **Defaults and highlight:** while Coach Assist is on, the engine-selected
  default is visibly highlighted on the play grid. With it off, no highlight
  remains and the classic defaults return. Fourth-down and goal-line overrides
  still follow the engine.
- **Campaign setup:** when a fixture includes at least one profiled team, the
  Game setup dialog offers `Off`/`Hints`/`Full` and forwards the choice with
  difficulty and side. Unprofiled fixtures hide the selector.
- **Classic fallback:** an unprofiled matchup or restored legacy session must
  never show dead controls, an empty coach bar, or altered default calls.

## Suggested play order and sample size

Start with a four-game pilot before committing to the whole matrix:

1. `g01` (run-first opponent)
2. `g03` (blitz-heavy opponent)
3. `g04` (coverage-first opponent)
4. `g09` (Medium hints)

This validates the transcript and save workflow across the main scouting cases
and the default difficulty. If the captures parse cleanly and the hints are
legible, play the remaining Phase A and Phase B games. If something is broken,
stop and fix the CLI presentation before spending time on more repetitions.

Sample guidance:

- One game validates the capture workflow.
- One game per opponent type gives initial face-validity feedback.
- Two to four games per extreme defense identity gives a rough blitz-rate
  direction; three to four games is better for a stable read.
- One to two games per difficulty/assist combination is enough for a first UX
  check. This plan is not powered to estimate win probability or small effect
  sizes.

## Data to collect during each game

The transcript captures the objective calls automatically. Add a short
`notes.md` after each game (do not edit the transcript):

```markdown
# <game-id>

- Date:
- Difficulty / coach assist:
- Command:
- Final score:
- Pressed W? (when / quarter):
- CPU offense feel: (e.g. run-first, balanced; any runaway repetition)
- CPU defense feel: (e.g. frequent blitz; low blitz; situational exceptions)
- Coach assist shown? (offense / defense / first play after possession change / Z redisplay):
- Default advice continuing after panel hides? (offense / defense)
- Base front scouting: (shown base front; matched? useful? too much?)
- Coach assist accuracy: (matched the opponent profile or observed calls?)
- Coach assist usefulness: (helped choose a call? too long? too vague?)
- Difficulty separation: (did Easy/Medium/Hard still feel like its difficulty?)
- Operational issues: (crashes, confusing prompts, missing lines, clock bugs)
- Other observations:
```

Capture these specific moments when they happen:

- **CPU offensive identity:** first- and second-down run/pass choices, obvious
  third-down choices, and whether play calls vary within the identity.
- **CPU defensive identity:** `Defense shows: Blitz` (`F`) occurrences on normal
  early downs, third-and-long, red zone/goal line, and late-game situations.
  Context matters more than total blitz share; goal-line and prevent calls may
  override the identity by design.
- **Coach assist content:** own-team identity, opponent identity including base
  front, observed opponent offense labeled by broad situation class, observed
  CPU defensive formation/blitz summary after at least three calls, control-aware
  clock advice in the two-minute/late-game window (timeouts, no-huddle, sideline,
  spike, defensive timeout) that continues as a concise Tip after the one-shot
  panel hides, the defensive recommendation appearing in the prompt
  default rather than a separate `Recommended:` line, the fourth-down
  chart-probability field-goal or punt default in compact play selection, the
  chart make percentage where the mode and difficulty show it, the below-15%
  warning and confirmation for explicit long-shot kicks, and sample-size labels.
- **Hints versus full:** in `hints`, the panel should describe principles and
  observations without chart-estimate play suggestions; the defensive
  recommendation stays in the prompt default. In `full`, chart-estimate
  offensive suggestions should appear once, ordered with a bounded team-identity
  prior and recent-call rotation, with the top suggestion recalculated as the
  prompt default on every offensive call (except fourth down, which defaults to
  punt or an in-range field goal; inside the opponent's 5-yard line, runs should
  rank ahead of passes, with QB Sneak (`Q`) the default at 1 yard to go) and no
  duplicate `Recommended:` tip.
- **Default variety and identity:** record the sequence of Enter defaults on
  offense. A pass-first team should lean pass and a run-first team should lean
  run, but neither should repeat one play call indefinitely. Repeated plays
  should rotate beyond the two strongest plays across a game and be marked as
  recently called in the verbose suggestion list while the displayed numeric
  chart estimates remain unchanged.
- **Defensive situational fit:** neutral first and second downs should default
  to Standard (`A`), not Short Yardage by default. Short Yardage (`B`) should
  appear only at 2 yards or fewer; Short Pass (`D`) and Long Pass (`E`) should
  cover clear passing distances (`2nd/3rd-and-6+` and `3rd-and-8+`), and a
  run-heavy observed sample should not turn a 2nd- or 3rd-and-long
  recommendation into Short Yardage. Blitz (`F`) should appear only on a clear
  pressure down (`3rd-and-6+` or `2nd-and-10+`) when the human defense is
  blitz-heavy; opponent pass evidence alone should not trigger it.
- **One-shot behavior:** the verbose panel should appear once when possession
  changes to the human's side, then stay hidden on later plays in that
  possession, while the prompt default keeps carrying the defensive
  recommendation (and in `full`, the top chart offensive suggestion). `Z`
  should show the panel again for the current call whenever a helper exists,
  independent of difficulty. In `off`, no helper panel, `Z` option, or
  recommendation default should appear. Opponent streak warnings should reset on
  the new drive rather than carrying over from the previous possession.
- **Honesty:** flag any hint that claims certainty, misstates the profile, or
  presents a chart recommendation in `hints` mode. A hint suggesting a call
  that loses is not a bug by itself.

## What the audit will produce

After the transcripts are available, the audit will summarize:

- CPU run/pass call shares by team, down, and distance, compared with each
  team's 2025 identity and neutral expectations.
- CPU defensive formation shares and blitz rates by team and situation band,
  especially blitz-heavy versus coverage-first/four-man-pressure profiles.
- Base-front scouting consistency: the 2025 3-4/4-3 label appears clearly and
  gives useful broad context without being mistaken for a chart recommendation.
- Coach-assist accuracy against the loaded profile and observed calls, plus
  presentation and clarity notes for Easy and Medium.
- Any mismatch between intended difficulty behavior and observed CPU calls.
- A prioritized bug/improvement list, separating confirmed behavior defects
  from subjective coaching-text tuning.

No production export format is required for the first round. Once one real
transcript exists, a small read-only local parser can turn `script` logs into
per-game call tables; that parser and the transcripts remain under ignored
`.ai-audits/` until the format is proven.

## Completion criteria for this manual phase

- The pilot produces readable transcripts and, when used, usable `W` saves.
- Phase A demonstrates whether the three main offense/defense identities and
  the near-neutral control feel distinct in context, and whether the 3-4/4-3
  base-front label reads as clear coaching context.
- Phase B demonstrates that `hints`, `full`, and `off` work independently on
  Easy and Medium, with no chart-odds leakage in `hints` and no difficulty
  collapse.
- The browser matrix demonstrates the one-shot briefing, chip reopen, Coach
  off/classic fallback, mixed-season one-sided profiles, identity cards, and
  checkpoint restore without breaking the unprofiled UI.
- Findings are reviewed against the automated calibration. Confirmed defects
  get focused fixes and tests before any merge or packaging decision.
