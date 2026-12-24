# Generated Chart Attribution

Paydirt includes independent statistical reconstructions for the 1977, 1983, 2024
and 2025 football seasons. The chart files were produced by this repository's chart
generator and are distributed under the game's MIT License.

## 1977

The 1977 charts were generated from reviewed archived Pro Football Reference
play-by-play and normalized season totals, recovered through the Internet
Archive. Missing or conflicting historical details use documented modeled
assumptions and fitting exclusions; these are not newly established source
facts. The season notes disclose retained statistical accuracy exceptions.
No original Paydirt charts, raw archived pages or private ledgers are included.

## 1983

The 1983 charts were generated from historical play-by-play and aggregate season
data. Play-by-play information was obtained from archived Pro Football Reference
records. No original Paydirt team charts or raw Pro Football Reference data are
included.

## 2024

The 2024 charts were generated from play-by-play and aggregate season data supplied
by the nflverse project. nflverse play-by-play data is provided under the Creative
Commons Attribution 4.0 International license (CC BY 4.0). No raw nflverse data or
original Paydirt team charts are included.

## 2025

The 2025 charts were generated from play-by-play and aggregate season data supplied
by the nflverse project. nflverse play-by-play data is provided under the Creative
Commons Attribution 4.0 International license (CC BY 4.0). No raw nflverse data,
private review evidence or original Paydirt team charts are included. The ordered
fumble projection and shared interception-return allocation remain diagnostics:
the generation manifest records `fit_accepted: false` and does not verify physical
initial fumble gains. Normalized defensive totals are derived from opponent weekly
rows and validated for league-wide offense/defense reconciliation, including sacks,
before chart generation.

The 2025 team tendency sidecar under `config/team-tendencies/2025.yaml` is also
derived from nflverse play-by-play and the Pro-Football-Reference 2025 advanced
defense team table (`opp.htm`, retrieved 2026-12-16; PFR `Bltz%` and `Prss%`).
It also stores curated team-level base-front labels (3-4 vs 4-3) that are not
snap-weighted. It stores aggregate rates, baselines, and labels only; no raw
play-by-play, raw PFR pages, or game logs are included. Tendencies describe
coaching identity, not chart odds.

These unofficial charts are not endorsed by Sports Reference, nflverse, the NFL,
Avalon Hill, or the original game designers. Team names and other trademarks belong
to their respective owners.

Historical-calendar validation also includes normalized fixture/result facts under
`config/season-schedules/`, with per-source hashes and attribution. The 1977 and 1983 facts
come from archived Pro Football Reference and the 2024 facts from nflverse nfldata;
see [fixture provenance](docs/historical-seasons.md#fixture-provenance). These facts
are distinct from raw play-by-play and from the generated chart model. No developer
charts or historical narrative logs are included.
