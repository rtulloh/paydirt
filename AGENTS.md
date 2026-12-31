# AGENTS.md - Paydirt Development Guide

This file is the authoritative agent workflow and pre-push checklist. Each topic
has one canonical guide in `docs/`; link to it instead of duplicating its
instructions.

Paydirt is a Python 3.10+ simulation of the classic Paydirt football board game.
Core runtime requires PyYAML; tests use pytest/pytest-cov and linting uses ruff.
See [docs/development.md](docs/development.md) for setup, architecture, and
release entry points.

## Build, Lint, and Test

### Focused Checks

For routine changes, including small core-engine fixes and UI adjustments, run
targeted local tests for the affected behavior and let GitHub Actions run the
broader CI suite after pushing. Use focused browser checks when the change
affects the browser experience. Follow the coverage and validation rules in
[Local Checks and Full Regression](#local-checks-and-full-regression).

Use `ruff check paydirt/ tests/ paydirt-web/backend/` for Python linting. Test
configuration lives in `pyproject.toml`.

### Local Checks and Full Regression

Run the full local regression before pushing large-scale changes to the core
engine or UI, such as broad changes to gameplay rules, state transitions, or
game flow. Follow the separate release and chart gates for applicable releases.
The full local regression includes every command below, including the season
runner, browser tests, and AI play-selection audits. Resolve failures before
pushing when this gate applies, and report existing skips and warnings.

```bash
python3 -m pytest tests/ -q -o addopts= --tb=short -rs
(cd paydirt-web/backend && python3 -m pytest tests/ -q -o addopts= --tb=short)
(cd paydirt-web/frontend && npm test -- --run)
(cd paydirt-web/frontend && npm run build)
(cd paydirt-web/frontend && npm run test:e2e)
ruff check paydirt/ tests/ paydirt-web/backend/
python3 tests/run_all_games.py
python3 tests/run_full_season.py
python3 tests/run_ai_audit.py --season 2026 --weeks 16 --seed 8306 --compare-balanced --output .ai-audits/public-season.json
python3 tests/run_ai_audit.py --season 1983 --weeks 16 --seed 8306 --compare-balanced --output .ai-audits/local-season.json --csv .ai-audits/local-season.csv
python3 -m paydirt.released_chart_regression_audit --season 1983 --output .ai-audits/chart-quality-1983.json
python3 -m paydirt.released_chart_regression_audit --season 2024 --output .ai-audits/chart-quality-2024.json
python3 scripts/audit_generated_charts.py --season-dir seasons/1977 --fg-qualify --fg-calibration seasons/1977/field_goal_calibration.json --output .ai-audits/fg-qualification-1977.json
python3 scripts/audit_generated_charts.py --season-dir seasons/1983 --fg-qualify --fg-calibration seasons/1983/field_goal_calibration.json --output .ai-audits/fg-qualification-1983.json
python3 scripts/audit_generated_charts.py --season-dir seasons/2024 --fg-qualify --fg-calibration seasons/2024/field_goal_calibration.json --output .ai-audits/fg-qualification-2024.json
```

The core unit command runs without package-wide coverage. During a bug fix or
behavior change, measure coverage for the modules you edit, not the whole
package on every run. Run the focused tests with `--cov=paydirt.<module>` for
each changed module (repeat the flag), read the missing lines and branches, and
either add tests that exercise the changed paths or record why a gap is
intentional (unreachable, platform-specific, or covered only by an integration
runner). Backend modules use the same form from `paydirt-web/backend`, for
example `python3 -m pytest tests/ --cov=routes --cov-report=term-missing`.
State the measured modules, the percentage, and any deliberate gaps in the
change summary. Do not replace a required test with a coverage measurement, and
never add skips or exclusions to raise the number.

The upstream `test.yml` workflow runs the Python 3.10 tests across independent
shards and combines their branch coverage. Use that report as the coverage
evidence for the pushed commit. Require green CI and address reported coverage
gaps before cutting a tag or release. Strict candidate and charted-release
tooling has its own coverage run. See
[development.md](docs/development.md) for test-first, browser, and
hosted-validation details.

### One-command runner

`python3 scripts/run_full_regression.py` runs every command above in order,
streams per-step logs, and prints a compact pass/fail summary. `--list` shows the
plan without running; `--only`/`--skip` narrow it; `--clean-checkout` adds the
unit run from a tracked-files-only export of the candidate work tree; and
`--pytest-workers 8` parallelizes both core unit runs. Logs and
`summary.json`/`summary.md` are written to ignored
`.ai-audits/full-regression/`. Prefer asking the owner to run this script and
share the summary instead of running every step in an agent session. It does
not replace the separate 1977/release-policy gates, per-issue tracker review,
or release verification. Ensure the regression interpreter has
backend/test dependencies, including test-only `httpx<0.28`, and Chromium; see
[E2E setup](paydirt-web/frontend/e2e/README.md).

### Release and Chart Gates

**Released charts and new charts have distinct gates.** The two
`released_chart_regression_audit` commands above verify the immutable released
1983/2024 charts and are defined in
[released chart regression](docs/released-chart-regression.md). That guide is
authoritative for the pinned baseline, accepted DATA-047 metadata corrections,
engine `gameplay_identity` reporting, and published historical-fit exceptions.
Engine changes still require full regression and code review; frontend changes
require actual review and the full real-engine browser regression.

Any new or regenerated season must pass strict source/reproduction and
applicable minimum-sample fit qualification with
`scripts/audit_generated_charts.py` and its reviewed source-bound contract. It
cannot declare itself previously released. Do not silently add chart or
metadata exclusions, drop the mechanics check, or fall back to a weaker check.
Private source inventories and historical logs stay in ignored local audit
storage.

For 1977, follow the unchanged-chart and exact-acceptance routes in
[released chart regression](docs/released-chart-regression.md). Unchanged
released charts require complete `seasons/1977` inventory and byte verification
against the pinned immutable baseline, rejection of missing, extra, changed or
symlinked files, an ignored identity receipt, and the documented
`audit_public_charts.py` check. New or changed inputs require the reviewed
`audit_1977_release.py` policy with canonical and independent reproduction,
source-contract, and minimum-72-repetition evidence. Never use the unchanged
charts route when identity differs; strict-fit misses stay misses, and raw
private source paths and inventories stay local.

### AI Audit and Browser Regression

`tests/run_ai_audit.py` is part of full regression and must be reviewed beyond
exit status. Require completed, reconciled games; inspect per-team, down,
distance, and mode call shares, distinct calls, and repetition streaks; and treat
concentration warnings as advisory, never universal frequency caps. Record
questionable findings and timestamped evidence in GitHub issues, and close
play-test-dependent tickets only when applicable evidence supports closure. Use
public 1983/2024 charts and the 2026 sample; keep reports in ignored
`.ai-audits/` and never commit or export private logs. See
[AI audit harness](docs/ai-auditing.md).

`npm run test:e2e` is a required part of full regression, not an optional smoke
check. It must complete both real-engine browser games (human home/receiving,
then away/kicking), including halftime, final-score screens, and clean new-game
state. Missing browsers/services or reaching the action limit are failures, not
reasons to skip. See the
[browser regression guide](paydirt-web/frontend/e2e/README.md).

### Historical Season Validation

`tests/run_full_season.py` is part of full regression. Routine runs use the
public `seasons/1983` and `seasons/2024` charts; private escrow reproductions
remain opt-in local checks. Require all 224 regular-season games and all nine
playoff games to pass, with a winner in every playoff game and no tied playoff
finals. Failed games do not advance teams, missing dependent games fail, and
missing fixtures/results, membership, charts or rules fail before games.
Historical outcomes and champions are diagnostics, never forced results;
official tiebreak qualification and complete per-action proof remain
unverified. The old rotating 1983 calendar is available only with
`--generated-regression` as an additional regression. Reports stay in ignored
`.ai-audits/`. See
[historical season validation](docs/historical-seasons.md).

### Unit-Test Data Rule

**When writing unit tests, use only synthetic fixtures or the public sample
teams under `seasons/2026/`. Never load or depend on any other season data,
even if it is available locally.** Do not introduce fixtures, parametrized
cases, or skip guards that rely on private/historical seasons. Do not skip unit
regressions to hide missing private data. Keep private-chart integration checks
in standalone local scripts outside unit-test collection. When the full local
regression gate applies, verify unit tests in a clean, tracked-files-only
checkout with `scripts/run_full_regression.py --clean-checkout`.

## Code Style Guidelines

- Classes and enums: PascalCase; functions/variables: snake_case; constants:
  SCREAMING_SNAKE_CASE.
- Always use type hints for function parameters and return types.
- Use relative imports within the package and group related imports with
  parentheses.
- Use Google-style docstrings with `Args` and `Returns`.
- Use `@dataclass` for simple data models.
- Use `ValueError` for invalid argument values; use descriptive messages and
  specific exception types, never bare `except:`.
- Keep related functionality together in modules; tests mirror the source
  structure under `tests/`.
- Follow existing conventions; Ruff line length is 100 and configuration lives
  in `pyproject.toml`.
- Use pytest fixtures, `Test<ClassName>` test classes,
  `unittest.mock.patch` for dice rolls, and `test_<module>.py` filenames.

## Required Test-First Workflow

For bug fixes and new behavior, write tests before changing production code.
The user should not need to repeat this requirement.

1. Add self-contained regressions using synthetic fixtures or public 2026
   teams. Include relevant edge cases and passing controls.
2. Run the new tests against the unchanged implementation. Demonstrate intended
   failures, not broken fixtures, missing data, or unrelated setup errors.
   Report baseline failures and controls.
3. Fix the cause, then rerun the focused tests and relevant regression suites.
4. Disclose every change to an existing test expectation and explain why the
   previous expectation was wrong. Never weaken assertions or add skips to
   make a failing implementation pass.

If a meaningful failing test cannot be written or run, explain the limitation
and obtain explicit approval before the production change. Documentation-only
and release-metadata changes do not require invented behavior tests; run
applicable existing checks.

## Use EverythingMemory as the Project Knowledge Store

Treat EverythingMemory as the project's durable knowledge store and use it
proactively without waiting to be asked.

- Before planning, changing work, or answering questions that depend on prior
  context, query memory with `e_gather(action="find", ...)` and `e_read` the
  relevant records. Search for prior decisions, issue history, play-test
  outcomes, validation results, and environment findings first.
- After meaningful work, immediately record durable facts: completed fixes,
  merges, exact commit identities and pushes, validation commands and outcomes,
  CI and play-test results, filed or closed issues, decisions, open risks, and
  environment or sandbox findings.
- Keep one fact per SR with useful `label:value` properties such as `repo:`,
  `branch:`, `commit:`, `issue:`, `status:`, and `worktree:`. Search before
  ingesting, link evolving facts with `e_ingest(adjusts=[...])`, and use
  `e_correct` for facts that were wrong.
- Never store private charts, raw historical source data, credentials, or
  ignored local audits in memory.

## Code Review

For nontrivial changes, follow [docs/code-review.md](docs/code-review.md): use a
read-only independent LLM review, verify every finding before acting, and never
include private charts, raw source data, credentials, or ignored local audits in
a prompt or diff. Independent review supplements self-review, test-first
regressions, local validation, CI, and owner review.

## Issue Tracking

- Maintain issues in [GitHub Issues](https://github.com/rtulloh/paydirt/issues)
  when online; preserve acceptance criteria, evidence, related commits and
  verification history there.
- Prefix new issue titles with a bracketed type tag and no sequence number, for
  example `[RULE]`, `[UX]`, `[DATA]`, `[AI]`, `[AUD]`, `[FLOW]`, `[STAT]` or
  `[VAL]`. The issue number is the stable identifier.
- Use [Paydirt Release Planning](https://github.com/users/rtulloh/projects/1) as
  the backlog. GitHub milestones define release scope; project membership alone
  does not target an issue for the next release. Set the native Priority field
  (High, Medium, Low) when creating issues.
- A tested fix awaiting required play-test confirmation stays open labeled
  `awaiting-playtest`; close only when applicable evidence supports closure.
  Review imported tickets labeled `local-status:resolved` too.
- Do not recreate the deleted local tracker. The 240 migrated tickets are mapped
  in [.github/issue-migration.json](.github/issue-migration.json); their
  original records remain in Git history at commit
  `448f88e7cca2ff332d74b044e6273b604168321f`.
- When offline, `scripts/create_issue.py --prefix OFFLINE` writes ignored
  `.ai-audits/offline-issues/`; `scripts/build_issue_index.py` writes
  `.ai-audits/offline-issue-tracker.md`. Reconcile drafts with GitHub when
  access returns and do not commit another tracker.
- Reuse `scripts/migrate_github_issues.py` per the
  [migration guide](docs/github-issue-migration.md) for other repositories;
  preview first and follow the requested scope.

## Documentation Maintenance

Keep documentation current in the same change as the behavior it describes.
When changing gameplay, AI/coaching, controls, commands, API behavior,
dependencies, data formats, installation, or packaging, update the affected
guides; if no update is needed, state why in the change summary. Use
[docs/README.md](docs/README.md) as the documentation index.

- Keep `README.md` a concise landing page; detailed instructions belong in
  `docs/`.
- Create development notes only in `docs/dev-notes/`, clearly distinguished
  from implemented features and player guidance.
- Verify examples against the implementation. Use synthetic data or public 2026
  sample teams; publish only reviewed chart outputs with attribution, never
  private charts, workbooks, raw source data, or historical logs.
- When moving or renaming docs, update references, relative links, heading
  anchors, and image paths, then run
  `python3 -m pytest tests/test_documentation.py`.
- Player guides power the offline in-app User Guide. Keep backend `GUIDE_PAGES`,
  frontend navigation, and the browser staging allowlist consistent; run
  guide/API tests and browser checks when affected.

## Architecture Principles

The core game engine (`paydirt/game_engine.py`) is the authoritative source of
truth for rules, play resolution, state, scoring, timing, and descriptions.
CLI and web layers query the engine and display its results; they must not
implement game rules, determine outcomes, recalculate yardage or field
position, infer possession, parse dice descriptions, or generate play
descriptions. Tests for game rules belong with the core engine. See
[development.md](docs/development.md#architecture-and-project-structure) for the
canonical module map.

## Season Rules

Each `seasons/YYYY/YYYY.yaml` defines era-appropriate rules. Exhibitions use the
home team's season rules, including cross-season games; custom web campaigns use
their explicitly selected fixed rules year, and historical campaigns use their
calendar year. Missing rules YAML is an error. Load through
`load_season_rules` and expose rules through engine queries
(`get_season_rules`, `get_overtime_rules`); never infer conversion or overtime
rules from a hardcoded year in UI. Web API:
`GET /api/season-rules?season=YYYY` and
`GET /api/game/pat-choice/{game_id}`. See
[seasons.md](docs/seasons.md#season-rules) for schema, kickoffs, overtime, and
scaffolding.

## Play Modifiers

Clock modifiers (`+`, `-`, `T`, `S`, and no-huddle) are handled by the core
engine through `run_play_with_penalty_procedure()`. UI layers pass the flags
(`out_of_bounds_designation`, `in_bounds_designation`, `no_huddle`,
`call_spike`, `call_timeout`, `call_defensive_timeout`) and display engine
results and flags; they must not implement timing or down effects. Preserve
these engine invariants: `S` applies only when the clock is running and charges
an additional down; a pending foul preserves `S` and defensive timeout requests
for an eligible retained play; a useful available defensive timeout wins before
a planned spike; a newly reached two-minute warning requires neither procedure;
restoring first-half time restores first-half timeout budgets. Key code:
`_apply_requested_spike()`, `_apply_spike()`, and
`_should_apply_spike_after_play()`. See
[clock-management.md](docs/clock-management.md) and
[development.md](docs/development.md) for behavior and pending-penalty
contracts.

## Imports, CLI, and Releases

- Import Excel teams with `extract_charts.py` (`.xls` only; requires
  `xlrd==1.2.0`) and create `team.yaml`, `roster.json`, and
  `seasons/YYYY/YYYY.yaml`. See
  [chart-generator.md](docs/chart-generator.md).
- Run the game from source with `python -m paydirt` (or `--simulate`, `--teams`);
  see [README.md](README.md) and [development.md](docs/development.md) for setup.
- Prefix every Git commit message with the target release or milestone tag,
  followed by a colon and concise description, for example
  `v1.10.3: Improve third-down matchup selection`.
- Tags are immutable: never delete or recreate a failed tag. The release
  workflow triggers on `v*` tags; always use the next unused tag. See
  [development.md](docs/development.md#releases).
- After publishing, verify the actual release record and deployed browser
  edition, not a source checkout or development server: confirm the exact-commit
  Tests gate and chart-quality check passed, the GitHub Release references the
  intended immutable tag and lists no desktop installer assets, and the browser
  edition loads the expected public teams and starts a new game with both chart
  books. Record any gap; older immutable releases keep their historical desktop
  assets unchanged and must never be rewritten or deleted. If a new release
  check fails, retain the failed tag as immutable history and use the next
  unused tag for the correction. This check supplements, never replaces,
  pre-push regression. See [release-testing.md](docs/release-testing.md).
