# Generated Chart Attribution

Paydirt includes an independent statistical reconstruction for the 2025
football season. The chart files were produced by this repository's chart
generator and are distributed under the game's MIT License.

## 2025

The 2025 charts were generated from play-by-play and aggregate season data
supplied by the nflverse project. nflverse play-by-play data is provided under
the Creative Commons Attribution 4.0 International license (CC BY 4.0). No raw
nflverse data, private review evidence, workbooks or original Paydirt team
charts are included.

The generated output uses the ordered fumble projection
(`ordered_ledger_v1`, gain policy `source_reported_gain_proxy_v1`, range policy
`source_primary_v1`) with hash-bound individual-loss and event reviews for
compound fumble plays. The shared interception-return column is allocated from
a measured one-schedule exposure receipt. These are diagnostics: the manifest
records `fit_accepted: false` and physical initial fumble gains are not
independently verified.

Normalized defensive totals are derived from opponent weekly rows and validated
for league-wide offense/defense reconciliation, including sacks, before chart
generation.

These unofficial charts are not endorsed by nflverse, the NFL, Avalon Hill, or
the original game designers. Team names and other trademarks belong to their
respective owners.

## Verification scope

Public CI checks committed chart structure, loadability, exact mechanics and
decoder support only. It does not regenerate private sources or certify
historical accuracy. Only generated output and a sanitized, hash-bound
generation manifest are published; raw sources and review evidence stay in
ignored local audit storage.
