# Issue #303: 2025 normalized-defense reconciliation

**Status:** Implemented on `feature/season-ranking-audit`; pending branch-level merge review.
This note records the fix and audit evidence for the first rankings-audit issue. It does
not claim historical fit or release certification for the 2025 charts.

## Root cause

The local 2025 build depended on an untracked exporter that selected each team's own
weekly rows as its opponents. All 32 normalized `defense` blocks therefore repeated the
team's own rushing and passing attempts, yards, and completions; only sacks came from a
separate defensive field. The corrupted attempt denominators still changed 41 of 8,640
2025 defense cells after PBP calibration and would have changed 4,041 cells without that
calibration.

## Implementation

- `scripts/build_nflverse_normalized_stats.py` now builds normalized team files from
  nflverse regular-season, weekly, and play-by-play data. Defensive rushing and passing
  totals come from rows where the team is `opponent_team`, never from its own offense.
  The exporter also reconciles weekly sums against the official regular-season table,
  verifies field-goal totals and distances against play-by-play, and rejects mismatches.
  Interception-return fumble and out-of-bounds flags stay with the return, and nullified
  field-goal attempts are excluded from the official attempt reconciliation.
- `paydirt/normalized_stats.py` is the shared fail-closed validator. It checks file
  inventory, team/season identity, numeric limits and denominators, rejects any team whose
  defense repeats its own core offensive totals, and requires league-wide offense/defense
  reconciliation for rushing attempts and yards, passing attempts, completions and yards,
  and sacks.
- `generate_nflverse_charts.py` validates the complete normalized inventory before it
  creates output. `paydirt/generated_source_audit.py` applies the same per-team and
  league validation when source evidence is checked.

## 2025 regeneration

The corrected 2025 source reconciles exactly: rushing attempts 14,601, rushing yards
63,618, passing attempts 17,439, completions 11,217, passing yards 122,413, and sacks
1,287 on both offense and defense. The generated output was compared with the committed
2025 season inventory:

- All 96 CSV chart files were present in both outputs.
- Offense and special-teams CSV bytes were identical.
- Seven `defense.csv` files changed: Bills, Cowboys, Jaguars, Lions, Rams, Saints and
  Titans.
- Exactly 41 cells changed: Jaguars 16, Saints 15, Titans 4, Cowboys 3, Bills 1,
  Lions 1 and Rams 1.

A subsequent review pass also removed interception-return fumbles and out-of-bounds
flags from offensive passing totals. That changed 39 normalized fields across 29 teams
(29 out-of-bounds fields and 10 fumble/lost fields) and updated the manifest's input
hashes and ordered-projection inputs. After PBP calibration it changed zero chart cells.

The corrected defense files, `generation-manifest.json`, and the generator-format
`chart-audit.json` were promoted to `seasons/2025`. The public-chart audit passes with
`release_certified: false`; this is a structural and mechanics check, not a historical
accuracy claim. At the time of the #303 promotion, the deeper generated-source audit
still reported the pre-existing 2025 conversion-population gap as `main`
(`unknown_flag_rows=1`); normalized statistics, structure, decoder and
required-source-field checks passed. That gap is resolved in the follow-up disposition
below.

## Paired 2025 ranking audit

The before/after audit used 32 repetitions, seed 8306, the same current engine, and the
real weekly source for both sides. Only the corrected 2025 defense source and resulting
defense charts differed.

| Category | Spearman before → after | Top-5 overlap | Bottom-5 overlap | Chart range before → after | Chart SD before → after |
| --- | --- | --- | --- | --- | --- |
| Passing defense | 0.9413 → 0.9289 | 4/5 → 4/5 | 4/5 → 4/5 | 1.061 → 1.059 | 0.272 → 0.271 |
| Rushing defense | 0.9340 → 0.9304 | 3/5 → 3/5 | 4/5 → 4/5 | 2.499 → 2.489 | 0.538 → 0.537 |

The passing-defense top five retained four members (Broncos, Seahawks, Jaguars, Texans,
Bills), while the bottom five changed Cowboys to Bengals. The largest passing-defense
moves were Cowboys 28 → 26, Bengals 27 → 28, Dolphins 26 → 27, Texans 4 → 3 and
Seahawks 3 → 4. Rushing-defense top/bottom-five membership was unchanged; Colts and
Vikings swapped the fourth and fifth spots. Passing-defense spread tightened slightly;
rushing defense was effectively stable. The per-repetition mean Spearman correlation
was also unchanged within noise (passing defense 0.5169 → 0.5165; rushing defense
0.8426 → 0.8426), so the aggregate movement is not a blocking regression.

## Follow-ups

The remaining branch work traces the passing-defense signal chain (#304), investigates
passing-offense outliers (#305), makes the ranking audit repeatable (#306), and tightens
manifest provenance and volume metrics (#307). The corrected 2025 manifest now records
the current `nflverse_play_by_play.py` hash rather than the stale committed hash; that
provenance discrepancy is carried into #307 for explicit resolution.

## Conversion-population disposition

The sole `unknown_flag_rows` entry was `2025_03_DET_BAL`, `play_id=4116`: an explicit
two-point conversion description on a `no_play` row with offsetting penalties but blank
structured conversion and penalty flags. The next source row (`play_id=4145`) is the
replayed attempt. The parser now treats offsetting-penalty `no_play` rows as
not-applicable for conversion coverage and ignores them from the conversion ledger.

A fresh 2025 regeneration from the manifest-bound inputs produced byte-identical chart
CSVs and `chart-audit.json`; only `generation-manifest.json` changed
(`unknown_flag_rows=0`, `excluded_count=135`, `not_applicable_flag_rows=1444`, plus the
updated exclusion-ledger and parser hashes). The generated-source audit passes with
conversion population, raw-input hashes, reproduction, decoder, structural and
required-source-field checks all true.
