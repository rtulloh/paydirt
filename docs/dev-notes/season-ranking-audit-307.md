# Issue #307: manifest provenance and volume diagnostics

**Status:** Implemented on `feature/season-ranking-audit`; pending branch-level merge review.
This note records the #307 provenance checks, the 2025 hash resolution and
reproduction evidence, and the expanded ranking baseline. It does not add or
relax release thresholds or claim historical fit.

## Implementation

- `verify_manifest_projection_code` compares every `projection_code/*` entry in
  a generation manifest with the current worktree generator sources. It reports
  matched files, byte mismatches (declared and actual SHA-256), missing files
  and ambiguous path matches.
- `verify_manifest_inputs` runs the projection-code check when a repository root
  is supplied and reports it separately under `projection_code`.
  `all_checked_inputs_match` remains scoped to configured input prefixes, while
  `all_manifest_checks_match` also requires projection-code agreement.
- `scripts/audit_season_rankings.py` always checks manifest projection code when
  a manifest is configured, even if no other prefixes are configured.
- The ranking receipt keeps the eight primary categories unchanged: rushing,
  passing and total YPA/YPP plus scoring points per game. It adds a separate
  `volume_diagnostics` section with rushing, passing and total yards per game
  plus scoring points per game. Every entry is labeled
  `volume_pace_inclusive_diagnostic`, `pace_inclusive: true` and
  `primary_ranking: false`, and identifies its primary category and metric.
  Yardage profile values multiply the opponent-adjusted rate by source
  attempts/plays per game; scoring uses the opponent-adjusted points-per-game
  profile.

## 2025 manifest hash resolution

The original 2025 manifest at commit `d0cdcf4` recorded
`044fe07450cad48938f2c7ab78c00b4defab4581d31c83d46f7a98ab6b7c955d` for
`nflverse_play_by_play.py`. The current file, and the manifest corrected in
#303, record
`952c7376447d25c6e987196c18f27637fbc949e5aa0f63ba2cddb6dd2c567d22`.
All five 2025 `projection_code/*` hashes now match the worktree, and the 2025
ranking receipt reports 41/41 configured manifest inputs matched with no
uncovered keys.

A full 2025 regeneration from the manifest-bound local inputs completed and was
compared with the committed season:

- 128 chart and team-metadata files checked; 0 missing and 0 byte differences;
- the generated `input_hashes` inventory equals the committed 2025 manifest
  inventory exactly;
- all five generated `projection_code/*` hashes equal the current worktree
  sources.

The local reproduction inputs and outputs remain under ignored `.ai-audits/`;
no private source path, workbook or log is committed.

## Baseline provenance

The baseline was generated with the #307 implementation on top of base commit
`ed7db6e` (engine fingerprint prefix `aae825bff3a6`), 32 repetitions, seed 8306
and the chart-focused policy. The full ignored receipt is
`.ai-audits/season-ranking-audit/ranking-audit-baseline-307.json`.

| Season | Inputs checked | Matched | Uncovered keys | Projection code | All manifest checks match |
| --- | ---: | ---: | ---: | ---: | :---: |
| 1977 | 226 | 226 | 1 | 0/0 | yes |
| 1983 | 253 | 253 | 1 | 0/0 | yes |
| 2024 | 36 | 36 | 9 | 1/5 | no |
| 2025 | 41 | 41 | 0 | 5/5 | yes |

The two historical seasons retain one uncovered local profile JSON each. The
2024 receipt exposes older generator-snapshot drift: four of five recorded
projection-code hashes differ from current worktree sources
(`chart_generator.py`, `generate_nflverse_charts.py`,
`nflverse_fumble_ledger.py` and `nflverse_play_by_play.py`), while
`fumble_source.py` matches. The receipt reports these mismatches explicitly;
it does not rewrite the committed 2024 charts or invent agreement.

## Ranking baseline

The eight primary category receipts are exactly equal to the #306 baseline in
all four seasons (raw source and opponent-adjusted comparisons,
top/bottom overlap, team rows, spread ratios and repeated-season distributions).
No primary-ranking regression was detected.

Volume diagnostics are reported separately and are visibly weaker than the
pace-neutral categories in several cases, which supports keeping YPA/YPP
primary. Cells show raw-source-to-simulated Spearman rho with exact top-five /
bottom-five overlap in parentheses.

| Volume diagnostic | 1977 | 1983 | 2024 | 2025 |
| --- | ---: | ---: | ---: | ---: |
| Rushing offense YPG | 0.780 (4/3) | 0.867 (4/4) | 0.785 (4/2) | 0.707 (3/4) |
| Passing offense YPG | 0.701 (3/3) | 0.660 (3/3) | 0.708 (1/4) | 0.555 (3/2) |
| Total offense YPG | 0.816 (2/4) | 0.744 (2/3) | 0.905 (4/4) | 0.683 (3/4) |
| Rushing defense YPG | 0.752 (2/3) | 0.840 (4/4) | 0.846 (2/4) | 0.831 (3/3) |
| Passing defense YPG | 0.571 (2/2) | 0.582 (3/3) | 0.385 (2/2) | 0.653 (2/0) |
| Total defense YPG | 0.823 (4/3) | 0.686 (4/4) | 0.652 (2/3) | 0.794 (2/3) |
| Scoring offense PPG | 0.732 (2/2) | 0.701 (3/2) | 0.863 (4/4) | 0.853 (3/4) |
| Scoring defense PPG | 0.618 (4/3) | 0.506 (0/2) | 0.705 (3/1) | 0.828 (3/3) |

For example, 2024 passing-defense YPG rho is 0.385 versus 0.811 for passing YPA,
and 2025 passing-defense YPG rho is 0.653 with 2/0 extreme overlap versus 0.929
and 4/4 for YPA. Volume yards include pace and play-mix differences; the
profile comparison and spread ratios remain in the JSON receipt for review.
Points per game were already a primary scoring category and are repeated in the
volume section only as a clearly labeled diagnostic.

## Validation and limits

- The complete Python unit suite passed: 12,749 tests. The #303 preflight-order
  changes required two synthetic fixture repairs: the joint-adapter fixtures
  (commit `97ce59c`) and the compound-fumble generation preflight test, whose
  fixture now supplies reconciled normalized statistics before asserting the
  unsupported-source rejection.
- Focused validation passed 78 tests across the season-ranking, joint-adapter
  and documentation suites. `paydirt.season_ranking_audit` measured 73% statement
  and branch coverage with these tests; the remaining uncovered paths are
  standalone CLI, local profile loading and full-season simulation helpers that
  run only in ignored manual audits. Ruff and `py_compile` are clean.
- Focused unit tests cover volume metrics, profile volume projection, receipt
  structure and provenance labels, manifest mismatches/missing files, and
  projection-code checks against synthetic fixtures only.
- The joint-adapter and compound-fumble tests use synthetic 2026 fixtures only;
  their repairs preserve the #303 fail-closed validation order.
- The ranking audit and the four-season receipt remain ignored standalone
  artifacts; no historical or private source data enters unit tests.
- The #303 chart-byte correction's disclosed generated-source gap
  (`unknown_flag_rows=1`) was resolved by ignoring the sole offsetting-penalty
  `no_play` conversion row and regenerating the 2025 manifest from byte-identical
  charts; see the #303 note's conversion-population disposition.
