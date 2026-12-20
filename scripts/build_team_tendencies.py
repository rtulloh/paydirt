#!/usr/bin/env python3
"""Build descriptive team tendencies from nflverse PBP, PFR defense, and base fronts."""
from __future__ import annotations

import argparse
import csv
import gzip
import json
import math
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import TextIO

import yaml

SCHEMA_VERSION = 1
DEFAULT_SEASON = 2025
DEFAULT_OUTPUT_DIR = Path("config/team-tendencies")
RETRIEVED_DATE = "2026-12-16"
PFR_DEFENSE_URLS = {
    2024: "https://www.pro-football-reference.com/years/2024/opp.htm",
    2025: "https://www.pro-football-reference.com/years/2025/opp.htm",
}

TEAM_FOLDERS = (
    "49ers", "Bears", "Bengals", "Bills", "Broncos", "Browns", "Buccaneers",
    "Cardinals", "Chargers", "Chiefs", "Colts", "Commanders", "Cowboys", "Dolphins",
    "Eagles", "Falcons", "Giants", "Jaguars", "Jets", "Lions", "Packers", "Panthers",
    "Patriots", "Raiders", "Rams", "Ravens", "Saints", "Seahawks", "Steelers",
    "Texans", "Titans", "Vikings",
)

NFLVERSE_TEAM_BY_ABBREV = {
    "ARI": "Cardinals", "ATL": "Falcons", "BAL": "Ravens", "BUF": "Bills",
    "CAR": "Panthers", "CHI": "Bears", "CIN": "Bengals", "CLE": "Browns",
    "DAL": "Cowboys", "DEN": "Broncos", "DET": "Lions", "GB": "Packers",
    "HOU": "Texans", "IND": "Colts", "JAX": "Jaguars", "KC": "Chiefs",
    "LA": "Rams", "LAC": "Chargers", "LV": "Raiders", "MIA": "Dolphins",
    "MIN": "Vikings", "NE": "Patriots", "NO": "Saints", "NYG": "Giants",
    "NYJ": "Jets", "PHI": "Eagles", "PIT": "Steelers", "SEA": "Seahawks",
    "SF": "49ers", "TB": "Buccaneers", "TEN": "Titans", "WAS": "Commanders",
}

PFR_TEAM_BY_ABBREV = {
    "ARI": "Cardinals", "ATL": "Falcons", "BAL": "Ravens", "BUF": "Bills",
    "CAR": "Panthers", "CHI": "Bears", "CIN": "Bengals", "CLE": "Browns",
    "DAL": "Cowboys", "DEN": "Broncos", "DET": "Lions", "GB": "Packers",
    "HOU": "Texans", "IND": "Colts", "JAX": "Jaguars", "KC": "Chiefs",
    "LAC": "Chargers", "LAR": "Rams", "LV": "Raiders", "MIA": "Dolphins",
    "MIN": "Vikings", "NE": "Patriots", "NO": "Saints", "NYG": "Giants",
    "NYJ": "Jets", "PHI": "Eagles", "PIT": "Steelers", "SEA": "Seahawks",
    "SF": "49ers", "TB": "Buccaneers", "TEN": "Titans", "WAS": "Commanders",
}

# Source: Pro-Football-Reference advanced defense team tables (opp.htm).
# Retrieved 2026-12-16. Values are PFR Bltz% and Prss%, expressed as percentages.
PFR_2024_DEFENSE: dict[str, tuple[float, float]] = {
    "MIN": (38.9, 25.3), "DET": (34.6, 26.2), "TB": (34.2, 24.1), "KC": (31.6, 26.1),
    "WAS": (31.5, 22.6), "DAL": (29.9, 30.1), "DEN": (29.5, 27.7), "CAR": (29.0, 16.2),
    "NYG": (27.9, 21.8), "CLE": (26.4, 26.5), "LV": (26.3, 21.2), "PIT": (25.9, 22.0),
    "NYJ": (25.6, 23.5), "NE": (25.4, 17.6), "HOU": (24.1, 22.8), "LAC": (23.8, 19.8),
    "MIA": (23.6, 20.6), "SEA": (23.6, 24.8), "CHI": (23.5, 25.1), "LAR": (23.1, 21.4),
    "CIN": (21.7, 23.2), "ARI": (21.6, 19.2), "TEN": (20.9, 16.7), "ATL": (20.6, 20.0),
    "NO": (20.6, 21.5), "BAL": (20.3, 22.5), "PHI": (19.1, 17.9), "BUF": (19.1, 23.6),
    "SF": (17.7, 20.5), "IND": (17.5, 20.8), "GB": (17.3, 22.1), "JAX": (13.9, 16.9),
}

PFR_2025_DEFENSE: dict[str, tuple[float, float]] = {
    "MIN": (44.3, 28.1), "ATL": (33.4, 23.6), "KC": (31.3, 23.6), "TB": (29.6, 19.8),
    "PIT": (28.7, 22.4), "DEN": (28.5, 30.5), "CLE": (28.3, 26.2), "MIA": (28.2, 21.3),
    "IND": (26.6, 23.3), "NE": (25.9, 20.3), "CHI": (25.8, 21.1), "NYJ": (25.8, 15.1),
    "NYG": (25.6, 22.7), "DAL": (25.2, 31.2), "ARI": (24.1, 18.2), "JAX": (23.9, 22.6),
    "BAL": (23.6, 19.0), "WAS": (23.5, 19.6), "NO": (22.5, 24.7), "CAR": (22.1, 16.5),
    "BUF": (21.8, 23.9), "DET": (21.9, 24.1), "TEN": (20.5, 24.5), "GB": (20.4, 25.9),
    "LV": (19.8, 19.4), "SEA": (19.3, 26.1), "LAC": (19.0, 23.6), "HOU": (18.9, 21.5),
    "SF": (18.3, 16.7), "LAR": (17.7, 26.3), "PHI": (18.2, 23.6), "CIN": (16.6, 20.9),
}

PFR_DEFENSE_BY_SEASON = {
    2024: PFR_2024_DEFENSE,
    2025: PFR_2025_DEFENSE,
}

# Curated 2025 team base defensive alignments (16 3-4, 16 4-3). These are
# broad personnel identities, not per-snap package frequencies.
BASE_FRONTS_2025: dict[str, str] = {
    "49ers": "4-3",
    "Bears": "4-3",
    "Bengals": "4-3",
    "Bills": "4-3",
    "Broncos": "3-4",
    "Browns": "4-3",
    "Buccaneers": "3-4",
    "Cardinals": "3-4",
    "Chargers": "3-4",
    "Chiefs": "3-4",
    "Colts": "4-3",
    "Commanders": "4-3",
    "Cowboys": "4-3",
    "Dolphins": "3-4",
    "Eagles": "3-4",
    "Falcons": "3-4",
    "Giants": "3-4",
    "Jaguars": "4-3",
    "Jets": "4-3",
    "Lions": "4-3",
    "Packers": "4-3",
    "Panthers": "3-4",
    "Patriots": "4-3",
    "Raiders": "4-3",
    "Rams": "3-4",
    "Ravens": "3-4",
    "Saints": "4-3",
    "Seahawks": "3-4",
    "Steelers": "3-4",
    "Texans": "4-3",
    "Titans": "3-4",
    "Vikings": "3-4",
}

BASE_FRONTS_BY_SEASON = {2025: BASE_FRONTS_2025}

BASE_FRONT_DEFINITION = (
    "Broad base defensive personnel grouping: 3-4 (3 DL, 4 LB, 4 DB) or "
    "4-3 (4 DL, 3 LB, 4 DB); sub-packages and snap shares are not encoded."
)

DEFINITIONS = {
    "neutral_offense": (
        "Win probability 20-80%, Q1-Q3, excluding final 2:00 of Q2; kneels/spikes "
        "excluded; nflverse play_type run/pass."
    ),
    "first_down_run_rate": "Run share among 1st-and-10 plays; kneels/spikes excluded.",
    "proe": "Mean pass_oe (percentage points) in neutral situations.",
    "blitz_rate": (
        "PFR Bltz%: share of opponent dropbacks blitzed, including 5+ rushers or a "
        "defensive back rushing the quarterback."
    ),
    "pressure_rate": (
        "PFR Prss%: share of opponent dropbacks with pressure (hurries + knockdowns "
        "+ sack plays; sack plays include sacks and assists)."
    ),
}

REQUIRED_PBP_COLUMNS = frozenset({
    "season_type", "play_type", "posteam", "home_team", "wp", "qtr",
    "half_seconds_remaining", "down", "ydstogo", "qb_kneel", "qb_spike", "pass_oe",
})
TRUTHY_FLAGS = frozenset({"1", "1.0", "true"})


class TendencyDataError(ValueError):
    """Raised when source inputs cannot produce a complete, finite profile."""


@dataclass
class OffenseAccumulator:
    neutral_passes: int = 0
    neutral_plays: int = 0
    first_down_runs: int = 0
    first_down_plays: int = 0
    pass_oe_sum: float = 0.0
    pass_oe_count: int = 0


def _open_play_by_play(path: Path) -> TextIO:
    if path.suffix.lower() == ".gz":
        return gzip.open(path, "rt", encoding="utf-8", newline="")
    return path.open("r", encoding="utf-8", newline="")


def _is_truthy_flag(value: str | None) -> bool:
    return (value or "").strip().lower() in TRUTHY_FLAGS


def _row_location(row_number: int, row: dict[str, str]) -> str:
    play_id = (row.get("play_id") or "").strip()
    suffix = f" (play_id={play_id})" if play_id else ""
    return f"row {row_number}{suffix}"


def _finite_float(value: str, field: str, location: str) -> float:
    try:
        parsed = float(value)
    except ValueError as error:
        raise TendencyDataError(f"Invalid {field} {value!r} at {location}") from error
    if not math.isfinite(parsed):
        raise TendencyDataError(f"Non-finite {field} {value!r} at {location}")
    return parsed


def _share_rate(value: float, label: str) -> float:
    if not math.isfinite(value) or not 0.0 <= value <= 1.0:
        raise TendencyDataError(f"Non-finite or out-of-range rate for {label}: {value!r}")
    return value


def compute_offense_tendencies(play_by_play: Path, season: int) -> dict[str, dict[str, float]]:
    if not play_by_play.is_file():
        raise TendencyDataError(f"Play-by-play file not found: {play_by_play}")

    accumulators: dict[str, OffenseAccumulator] = {}
    with _open_play_by_play(play_by_play) as handle:
        reader = csv.DictReader(handle)
        if not reader.fieldnames:
            raise TendencyDataError("Play-by-play CSV has no header row")
        missing_columns = sorted(REQUIRED_PBP_COLUMNS - set(reader.fieldnames))
        if missing_columns:
            raise TendencyDataError(
                "Play-by-play CSV is missing required columns: " + ", ".join(missing_columns)
            )

        for row_number, row in enumerate(reader, start=2):
            if "season" in reader.fieldnames:
                row_season = (row.get("season") or "").strip()
                if row_season and row_season != str(season):
                    continue
            if (row.get("season_type") or "").strip() != "REG":
                continue
            play_type = (row.get("play_type") or "").strip()
            if play_type not in {"run", "pass"}:
                continue
            if _is_truthy_flag(row.get("qb_kneel")) or _is_truthy_flag(row.get("qb_spike")):
                continue

            posteam = (row.get("posteam") or "").strip()
            team = NFLVERSE_TEAM_BY_ABBREV.get(posteam)
            if team is None:
                location = _row_location(row_number, row)
                raise TendencyDataError(
                    f"Unknown posteam abbreviation {posteam!r} at {location}"
                )

            accumulator = accumulators.setdefault(team, OffenseAccumulator())
            if (row.get("down") or "").strip() == "1" and (row.get("ydstogo") or "").strip() == "10":
                accumulator.first_down_plays += 1
                if play_type == "run":
                    accumulator.first_down_runs += 1

            try:
                quarter = int((row.get("qtr") or "").strip())
            except ValueError:
                continue
            if quarter not in {1, 2, 3}:
                continue

            win_probability_text = (row.get("wp") or "").strip()
            if not win_probability_text:
                continue
            location = _row_location(row_number, row)
            home_wp = _finite_float(win_probability_text, "wp", location)
            posteam_wp = home_wp if posteam == (row.get("home_team") or "").strip() else 1.0 - home_wp
            if not 0.20 <= posteam_wp <= 0.80:
                continue

            if quarter == 2:
                half_seconds_text = (row.get("half_seconds_remaining") or "").strip()
                if not half_seconds_text:
                    continue
                half_seconds = _finite_float(
                    half_seconds_text, "half_seconds_remaining", location
                )
                if half_seconds < 120:
                    continue

            accumulator.neutral_plays += 1
            if play_type == "pass":
                accumulator.neutral_passes += 1
            pass_oe_text = (row.get("pass_oe") or "").strip()
            if pass_oe_text:
                pass_oe = _finite_float(pass_oe_text, "pass_oe", location)
                accumulator.pass_oe_sum += pass_oe
                accumulator.pass_oe_count += 1

    missing_teams = [team for team in TEAM_FOLDERS if team not in accumulators]
    if missing_teams:
        raise TendencyDataError(
            f"Missing team data for {len(missing_teams)} team(s): {', '.join(missing_teams)}"
        )

    rates: dict[str, dict[str, float]] = {}
    for team in TEAM_FOLDERS:
        accumulator = accumulators[team]
        if accumulator.neutral_plays == 0:
            raise TendencyDataError(
                f"Non-finite neutral_pass_rate for {team}: no neutral plays"
            )
        if accumulator.first_down_plays == 0:
            raise TendencyDataError(
                f"Non-finite first_down_run_rate for {team}: no 1st-and-10 plays"
            )
        if accumulator.pass_oe_count == 0:
            raise TendencyDataError(
                f"Non-finite proe for {team}: no non-empty pass_oe values in neutral situations"
            )

        neutral_pass_rate = _share_rate(
            accumulator.neutral_passes / accumulator.neutral_plays,
            f"{team} neutral_pass_rate",
        )
        first_down_run_rate = _share_rate(
            accumulator.first_down_runs / accumulator.first_down_plays,
            f"{team} first_down_run_rate",
        )
        proe = accumulator.pass_oe_sum / accumulator.pass_oe_count
        if not math.isfinite(proe):
            raise TendencyDataError(f"Non-finite proe for {team}")

        rates[team] = {
            "neutral_pass_rate": round(neutral_pass_rate, 3),
            "first_down_run_rate": round(first_down_run_rate, 3),
            "proe": round(proe, 1),
        }

    if len(rates) != len(TEAM_FOLDERS):
        raise TendencyDataError(f"Expected 32 teams, produced {len(rates)}")
    return rates


def _base_fronts_for_season(season: int) -> dict[str, str] | None:
    fronts = BASE_FRONTS_BY_SEASON.get(season)
    if fronts is None:
        return None
    missing = [team for team in TEAM_FOLDERS if team not in fronts]
    extra = sorted(set(fronts) - set(TEAM_FOLDERS))
    if missing or extra:
        details = []
        if missing:
            details.append("missing " + ", ".join(missing))
        if extra:
            details.append("unknown " + ", ".join(extra))
        raise TendencyDataError(
            f"Incomplete base-front mapping for season {season}: " + "; ".join(details)
        )
    invalid = sorted({front for front in fronts.values() if front not in {"3-4", "4-3"}})
    if invalid:
        raise TendencyDataError(
            "Invalid base front value(s): " + ", ".join(invalid)
        )
    return fronts


def compute_defense_tendencies(
    season: int = DEFAULT_SEASON,
) -> dict[str, dict[str, float | str]]:
    defense_table = PFR_DEFENSE_BY_SEASON.get(season)
    if defense_table is None:
        raise TendencyDataError(f"No PFR defense table for season {season}")
    if len(defense_table) != len(TEAM_FOLDERS):
        raise TendencyDataError(
            f"Expected 32 PFR defense rows, found {len(defense_table)}"
        )

    unknown_abbreviations = sorted(set(defense_table) - set(PFR_TEAM_BY_ABBREV))
    if unknown_abbreviations:
        raise TendencyDataError(
            "Unknown PFR defense abbreviation(s): " + ", ".join(unknown_abbreviations)
        )

    fronts = _base_fronts_for_season(season)
    rates_by_team: dict[str, dict[str, float | str]] = {}
    for abbreviation, (blitz_percent, pressure_percent) in defense_table.items():
        team = PFR_TEAM_BY_ABBREV[abbreviation]
        for label, percent in (
            ("blitz_rate", blitz_percent),
            ("pressure_rate", pressure_percent),
        ):
            if not math.isfinite(percent) or not 0.0 <= percent <= 100.0:
                raise TendencyDataError(
                    f"Non-finite or out-of-range PFR percentage for {abbreviation} {label}: "
                    f"{percent!r}"
                )
        if team in rates_by_team:
            raise TendencyDataError(f"Duplicate PFR defense mapping for {team}")
        record: dict[str, float | str] = {}
        if fronts is not None:
            record["base_front"] = fronts[team]
        record["blitz_rate"] = round(blitz_percent / 100.0, 3)
        record["pressure_rate"] = round(pressure_percent / 100.0, 3)
        rates_by_team[team] = record

    missing_teams = [team for team in TEAM_FOLDERS if team not in rates_by_team]
    if missing_teams:
        raise TendencyDataError(
            f"Missing PFR defense data for {len(missing_teams)} team(s): "
            + ", ".join(missing_teams)
        )
    return {team: rates_by_team[team] for team in TEAM_FOLDERS}


def _mean_across_teams(values: list[float], label: str, digits: int = 4) -> float:
    if not values:
        raise TendencyDataError(f"Cannot compute {label}: no team values")
    mean = math.fsum(values) / len(values)
    if not math.isfinite(mean):
        raise TendencyDataError(f"Non-finite {label}: {mean!r}")
    return round(mean, digits)


def build_document(play_by_play: Path, season: int) -> dict:
    offense = compute_offense_tendencies(play_by_play, season)
    defense = compute_defense_tendencies(season)
    teams = {
        team: {"offense": offense[team], "defense": defense[team]}
        for team in TEAM_FOLDERS
    }
    if list(teams) != sorted(teams):
        raise TendencyDataError("Team folder keys are not alphabetically sorted")

    baselines = {
        "neutral_pass_rate": _mean_across_teams(
            [teams[team]["offense"]["neutral_pass_rate"] for team in TEAM_FOLDERS],
            "neutral_pass_rate baseline",
        ),
        "first_down_run_rate": _mean_across_teams(
            [teams[team]["offense"]["first_down_run_rate"] for team in TEAM_FOLDERS],
            "first_down_run_rate baseline",
        ),
        "blitz_rate": _mean_across_teams(
            [teams[team]["defense"]["blitz_rate"] for team in TEAM_FOLDERS],
            "blitz_rate baseline",
        ),
        "pressure_rate": _mean_across_teams(
            [teams[team]["defense"]["pressure_rate"] for team in TEAM_FOLDERS],
            "pressure_rate baseline",
        ),
    }
    source = {
        "offense": f"nflverse play-by-play, {season} regular season",
        "defense": f"Pro-Football-Reference {season} advanced defense team table (opp.htm)",
        "defense_url": PFR_DEFENSE_URLS[season],
        "retrieved": RETRIEVED_DATE,
        "definitions": dict(DEFINITIONS),
        "notes": (
            f"{season} team-edition descriptive play-calling tendencies. These are not "
            "chart strength, conversion odds, or permanent franchise traits."
        ),
    }
    if season in BASE_FRONTS_BY_SEASON:
        source["base_front"] = (
            f"curated {season} team base defensive alignment (3-4 vs 4-3 personnel)"
        )
        source["definitions"]["base_front"] = BASE_FRONT_DEFINITION

    return {
        "schema_version": SCHEMA_VERSION,
        "season": season,
        "source": source,
        "baselines": baselines,
        "teams": teams,
    }


def _quoted(value: str) -> str:
    return json.dumps(value, ensure_ascii=False)


def _numbered(value: float, digits: int, label: str) -> str:
    if not math.isfinite(value):
        raise TendencyDataError(f"Non-finite rate for {label}: {value!r}")
    normalized = 0.0 if value == 0 else value
    return f"{normalized:.{digits}f}"


def render_yaml(document: dict) -> str:
    source = document["source"]
    lines = [
        f"schema_version: {document['schema_version']}",
        f"season: {document['season']}",
        "source:",
        f"  offense: {_quoted(source['offense'])}",
        f"  defense: {_quoted(source['defense'])}",
        f"  defense_url: {_quoted(source['defense_url'])}",
    ]
    if "base_front" in source:
        lines.append(f"  base_front: {_quoted(source['base_front'])}")
    lines.extend([
        f"  retrieved: {_quoted(source['retrieved'])}",
        "  definitions:",
    ])
    definition_keys = [
        "neutral_offense", "first_down_run_rate", "proe", "blitz_rate", "pressure_rate",
    ]
    if "base_front" in source["definitions"]:
        definition_keys.insert(3, "base_front")
    for key in definition_keys:
        lines.append(f"    {key}: {_quoted(source['definitions'][key])}")
    lines.append(f"  notes: {_quoted(source['notes'])}")
    lines.append("baselines:")
    for key in (
        "neutral_pass_rate", "first_down_run_rate", "blitz_rate", "pressure_rate"
    ):
        lines.append(f"  {key}: {_numbered(document['baselines'][key], 4, key)}")
    lines.append("teams:")

    for team, payload in document["teams"].items():
        key = team if team.isalnum() else _quoted(team)
        offense = payload["offense"]
        defense = payload["defense"]
        lines.extend([
            f"  {key}:",
            "    offense:",
            f"      neutral_pass_rate: {_numbered(offense['neutral_pass_rate'], 3, team)}",
            f"      first_down_run_rate: {_numbered(offense['first_down_run_rate'], 3, team)}",
            f"      proe: {_numbered(offense['proe'], 1, team)}",
            "    defense:",
        ])
        if "base_front" in defense:
            lines.append(f"      base_front: {_quoted(defense['base_front'])}")
        lines.extend([
            f"      blitz_rate: {_numbered(defense['blitz_rate'], 3, team)}",
            f"      pressure_rate: {_numbered(defense['pressure_rate'], 3, team)}",
        ])
    return "\n".join(lines) + "\n"


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--play-by-play",
        type=Path,
        required=True,
        help="nflverse play-by-play CSV, plain or gzipped",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=None,
        help=f"YAML output path (default: {DEFAULT_OUTPUT_DIR}/<season>.yaml)",
    )
    parser.add_argument(
        "--season",
        type=int,
        default=DEFAULT_SEASON,
        help=f"season to extract (default: {DEFAULT_SEASON})",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)
    output = args.output if args.output is not None else DEFAULT_OUTPUT_DIR / f"{args.season}.yaml"
    try:
        document = build_document(args.play_by_play, args.season)
        rendered = render_yaml(document)
        if yaml.safe_load(rendered) != document:
            raise TendencyDataError("Rendered YAML failed safe_load round-trip validation")
        output.parent.mkdir(parents=True, exist_ok=True)
        with output.open("w", encoding="utf-8", newline="\n") as handle:
            handle.write(rendered)
    except (TendencyDataError, OSError, csv.Error, yaml.YAMLError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 1

    print(f"wrote {output} ({len(document['teams'])} teams, season {document['season']})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
