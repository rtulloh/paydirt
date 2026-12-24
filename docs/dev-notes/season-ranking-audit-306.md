# Issue #306: repeatable season-ranking QA receipt

**Status:** Implemented on `feature/season-ranking-audit`; pending branch-level merge review.
This note records the repeatable audit interface, the baseline receipt and its
interpretation. It does not add or relax release thresholds.

## Implementation

`paydirt/season_ranking_audit.py` builds an advisory JSON receipt for eight
season-ranking categories: rushing, passing, total and scoring offense and
defense. For each category it compares the simulated chart aggregate against
both:

1. the raw source totals (actual weekly totals when configured for nflverse,
   normalized source totals for historical JSON inputs); and
2. an opponent-adjusted profile fitted with ridge additive effects to
   classified play-by-play, using the manifest/configured shrinkage when
   present.

Each comparison retains Spearman rank correlation, exact top-five and
bottom-five overlap and exceedance p-values, per-repetition rank and membership
statistics (mean, variance, standard deviation, range, quantiles and observed
distribution), aggregate simulated values and ranks, team-level membership
rates, and source/profile/simulated SD and range spread-compression ratios.
Every output is marked `advisory_only: true` and `thresholds_encoded: false`.

`scripts/audit_season_rankings.py` is the standalone command. It validates team
inventories across the schedule, source, profile and charts; hashes each input;
checks configured manifest prefixes against the generation manifest; records
the runtime engine fingerprint and Git HEAD; runs independent full regular-season
simulations under the chart-focused policy; and writes the receipt only outside
committed chart inputs. Historical and private settings live in a local
configuration under ignored `.ai-audits/`. The documented interface and receipt
semantics are in the [generated chart release gate guide](../chart-validation.md#season-ranking-qa-receipt).

## Baseline command and provenance

The baseline was generated from commit `d56688a` (engine fingerprint prefix
`aae825bff3a6`) with 32 repetitions, seed 8306, and the chart-focused policy:

```sh
python3 scripts/audit_season_rankings.py \
  --config .ai-audits/season-ranking-audit/ranking-audit-config.json \
  --repetitions 32 --seed 8306 --workers 8 \
  --output .ai-audits/season-ranking-audit/ranking-audit-baseline.json
```

The receipt is intentionally ignored and is not committed. Its input digests
covered 1977 (28 teams, 196 games, normalized stats), 1983 (28 teams, 224 games,
normalized stats), 2024 (32 teams, 272 games, actual nflverse weekly totals) and
2025 (32 teams, 272 games, actual nflverse weekly totals). All configured
manifest inputs matched their declared SHA-256 values:

| Season | Checked | Matched | Mismatched | Missing | Uncovered manifest keys |
| --- | ---: | ---: | ---: | ---: | ---: |
| 1977 | 226 | 226 | 0 | 0 | 1 |
| 1983 | 253 | 253 | 0 | 0 | 1 |
| 2024 | 35 | 35 | 0 | 0 | 15 |
| 2025 | 38 | 38 | 0 | 0 | 8 |

`all_checked_inputs_match` is true for every season. The uncovered keys remain
visible in the receipt rather than being silently treated as matched; resolving
the remaining profile/projection provenance gaps is tracked by #307.

## Baseline ranking results

The table shows raw-source-to-simulated Spearman rho and exact top-five /
bottom-five overlap (`T/B`) for the aggregate simulated season. The profile
comparison and spread-compression ratios remain in the JSON receipt.

| Season | Category | Raw source rho | T/B | Profile rho | Profile T/B |
| --- | --- | ---: | :---: | ---: | :---: |
| 1977 | Rushing offense | 0.904 | 3/4 | 0.839 | 3/4 |
| 1977 | Passing offense | 0.714 | 3/4 | 0.721 | 1/4 |
| 1977 | Rushing defense | 0.929 | 4/4 | 0.947 | 4/4 |
| 1977 | Passing defense | 0.732 | 2/2 | 0.600 | 2/2 |
| 1977 | Total offense | 0.863 | 2/5 | 0.825 | 2/4 |
| 1977 | Total defense | 0.877 | 4/4 | 0.709 | 3/3 |
| 1977 | Scoring offense | 0.732 | 2/2 | 0.722 | 2/2 |
| 1977 | Scoring defense | 0.618 | 4/3 | 0.581 | 3/3 |
| 1983 | Rushing offense | 0.870 | 4/4 | 0.702 | 3/3 |
| 1983 | Passing offense | 0.641 | 2/2 | 0.665 | 3/2 |
| 1983 | Rushing defense | 0.939 | 4/4 | 0.960 | 4/4 |
| 1983 | Passing defense | 0.766 | 3/4 | 0.658 | 3/3 |
| 1983 | Total offense | 0.752 | 2/2 | 0.780 | 3/2 |
| 1983 | Total defense | 0.692 | 4/3 | 0.746 | 4/3 |
| 1983 | Scoring offense | 0.701 | 3/2 | 0.723 | 3/2 |
| 1983 | Scoring defense | 0.506 | 0/2 | 0.539 | 1/2 |
| 2024 | Rushing offense | 0.937 | 4/3 | 0.776 | 4/2 |
| 2024 | Passing offense | 0.954 | 4/4 | 0.943 | 4/5 |
| 2024 | Rushing defense | 0.894 | 3/4 | 0.968 | 4/5 |
| 2024 | Passing defense | 0.811 | 1/3 | 0.685 | 2/2 |
| 2024 | Total offense | 0.968 | 4/4 | 0.977 | 4/4 |
| 2024 | Total defense | 0.777 | 3/3 | 0.646 | 2/2 |
| 2024 | Scoring offense | 0.863 | 4/4 | 0.872 | 4/3 |
| 2024 | Scoring defense | 0.705 | 3/1 | 0.651 | 3/1 |
| 2025 | Rushing offense | 0.809 | 4/4 | 0.584 | 2/3 |
| 2025 | Passing offense | 0.595 | 3/3 | 0.611 | 3/3 |
| 2025 | Rushing defense | 0.930 | 3/4 | 0.954 | 4/5 |
| 2025 | Passing defense | 0.929 | 4/4 | 0.926 | 4/4 |
| 2025 | Total offense | 0.882 | 4/4 | 0.837 | 3/4 |
| 2025 | Total defense | 0.918 | 4/4 | 0.884 | 4/4 |
| 2025 | Scoring offense | 0.853 | 3/4 | 0.854 | 3/4 |
| 2025 | Scoring defense | 0.828 | 3/3 | 0.824 | 3/3 |

The passing-offense values reproduce the established current-engine baseline
exactly (1977 0.7137, 1983 0.6415, 2024 0.9542, 2025 0.5949; top/bottom overlap
3/4, 2/2, 4/4 and 3/3). No regression was detected in the repeatable baseline.

## Interpretation and limits

- Overall rankings are strongest for rushing and total offense in the modern
  seasons and weakest for 1983 scoring defense, consistent with the stage
  diagnostics in #304/#305.
- The raw-source and opponent-adjusted-profile views disagree most where source
  schedule/opponent strength and the calibrated fixed reference mix materially
  change ordering. Review both; do not use either alone as a chart defect.
- The spread ratios frequently compress simulated SD and range below source,
  especially for 1983 and 1977 passing/scoring categories. That is a review
  signal about dispersion, not an automatic failure.
- The baseline uses an advisory 32-repetition current-engine run. A change to
  the engine, source policy, chart bytes or configuration requires a fresh
  receipt bound by `engine_fingerprint`, Git HEAD, `input_digest` and
  `config_sha256`.

## Validation

Unit coverage uses synthetic fixtures and public `seasons/2026` only. The
historical four-season baseline is run manually and its receipt remains under
ignored `.ai-audits/`. Documentation links are checked by
`tests/test_documentation.py`.
