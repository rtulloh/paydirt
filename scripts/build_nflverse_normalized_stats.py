#!/usr/bin/env python3
"""Build fail-closed normalized team statistics from nflverse season data."""

from __future__ import annotations

import argparse
import csv
import gzip
import json
import sys
from collections import defaultdict
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from paydirt.nflverse_play_by_play import is_onside_kickoff
from paydirt.normalized_stats import normalized_league_errors, normalized_stat_errors


_SHORT_NAME_OVERRIDES = {"LA": "LAR"}
_WEEKLY_RECONCILIATION_FIELDS = (
    ("attempts", False),
    ("completions", False),
    ("passing_yards", False),
    ("passing_tds", False),
    ("passing_interceptions", False),
    ("sacks_suffered", False),
    ("sack_yards_lost", True),
    ("carries", False),
    ("rushing_yards", False),
    ("rushing_tds", False),
)


def _read_gzip_csv(path: Path) -> list[dict[str, str]]:
    with gzip.open(path, "rt", encoding="utf-8-sig", newline="") as source:
        return list(csv.DictReader(source))


def _integer(value: str | int | float | None) -> int:
    return int(round(float(value or 0)))


def _split_distances(value: str | None) -> list[int]:
    return [int(part) for part in str(value or "").split(";") if part.strip()]


def _short_name(
    abbreviation: str, season: int, short_names: Mapping[str, str] | None
) -> str:
    if short_names and abbreviation in short_names:
        return short_names[abbreviation]
    label = _SHORT_NAME_OVERRIDES.get(abbreviation, abbreviation)
    return f"{label} '{str(season)[-2:]}"


def _reconcile_weekly_totals(
    regular_by_team: Mapping[str, Mapping[str, str]],
    weekly_by_team: Mapping[str, Sequence[Mapping[str, str]]],
) -> None:
    for team, source in regular_by_team.items():
        rows = weekly_by_team.get(team, ())
        if not rows:
            raise ValueError(f"{team}: no regular-season weekly rows")
        for field, absolute in _WEEKLY_RECONCILIATION_FIELDS:
            official = _integer(source[field])
            weekly = sum(
                abs(_integer(row[field])) if absolute else _integer(row[field])
                for row in rows
            )
            expected = abs(official) if absolute else official
            if weekly != expected:
                raise ValueError(
                    f"{team}: weekly totals do not reconcile regular-season {field}: "
                    f"weekly={weekly}, official={expected}"
                )


def _field_goal_rows(
    pbp: Sequence[Mapping[str, str]], abbreviation: str
) -> list[dict[str, int]]:
    buckets: dict[int, list[int]] = defaultdict(lambda: [0, 0, 0])
    for row in pbp:
        if (
            row.get("play_type") != "field_goal"
            or not row.get("kick_distance")
            or row.get("field_goal_result") not in {"made", "missed", "blocked"}
            or "no play" in str(row.get("desc") or "").casefold()
        ):
            continue
        if row.get("posteam") != abbreviation:
            continue
        distance = _integer(row["kick_distance"])
        if distance <= 0:
            continue
        bucket = buckets[distance]
        bucket[0] += 1
        bucket[1] += int(row.get("field_goal_result") == "made")
        bucket[2] += int(row.get("field_goal_result") == "blocked")
    return [
        {"distance": distance, "attempts": counts[0], "made": counts[1], "blocked": counts[2]}
        for distance, counts in sorted(buckets.items())
    ]


def _validate_field_goals(
    abbreviation: str,
    source: Mapping[str, str],
    distance_rows: Sequence[Mapping[str, int]],
) -> None:
    if (
        sum(row["attempts"] for row in distance_rows) != _integer(source["fg_att"])
        or sum(row["made"] for row in distance_rows) != _integer(source["fg_made"])
        or sum(row["blocked"] for row in distance_rows) != _integer(source["fg_blocked"])
    ):
        raise ValueError(f"{abbreviation}: PBP field-goal totals differ from official table")
    made_distances = _split_distances(source["fg_made_list"])
    missed_distances = _split_distances(source["fg_missed_list"])
    blocked_distances = _split_distances(source["fg_blocked_list"])
    if (
        sorted(made_distances)
        != sorted(row["distance"] for row in distance_rows for _ in range(row["made"]))
        or sorted(missed_distances)
        != sorted(
            row["distance"]
            for row in distance_rows
            for _ in range(row["attempts"] - row["made"] - row["blocked"])
        )
        or sorted(blocked_distances)
        != sorted(row["distance"] for row in distance_rows for _ in range(row["blocked"]))
    ):
        raise ValueError(f"{abbreviation}: PBP field-goal distances differ from official lists")


def build_normalized_stats(
    *,
    regular_path: Path,
    weekly_path: Path,
    pbp_path: Path,
    season: int,
    team_map: Mapping[str, str],
    short_names: Mapping[str, str] | None = None,
) -> dict[str, dict[str, Any]]:
    """Build and validate normalized team stats from nflverse source files."""
    teams = {str(key).upper(): str(value) for key, value in team_map.items()}
    if not teams or len(set(teams.values())) != len(teams):
        raise ValueError("Team map must contain unique nonempty abbreviations and team names")
    regular = _read_gzip_csv(regular_path)
    regular_by_team = {row["team"].upper(): row for row in regular}
    if len(regular_by_team) != len(regular) or set(regular_by_team) != set(teams):
        raise ValueError("Regular-season team inventory differs from the team map")
    weekly = [
        row for row in _read_gzip_csv(weekly_path) if row.get("season_type") == "REG"
    ]
    pbp = [row for row in _read_gzip_csv(pbp_path) if row.get("season_type") == "REG"]
    weekly_by_team: dict[str, list[dict[str, str]]] = defaultdict(list)
    weekly_by_opponent: dict[str, list[dict[str, str]]] = defaultdict(list)
    for row in weekly:
        team = row["team"].upper()
        opponent = row["opponent_team"].upper()
        if team not in teams or opponent not in teams:
            raise ValueError(f"Weekly row names an unmapped team: {team} vs {opponent}")
        weekly_by_team[team].append(row)
        weekly_by_opponent[opponent].append(row)
    _reconcile_weekly_totals(regular_by_team, weekly_by_team)

    stats_by_team: dict[str, dict[str, Any]] = {}
    for abbreviation, name in sorted(teams.items(), key=lambda item: item[1]):
        source = regular_by_team[abbreviation]
        opponents = weekly_by_opponent.get(abbreviation, [])
        defense_pass = {
            "attempts": sum(_integer(row["attempts"]) for row in opponents),
            "completions": sum(_integer(row["completions"]) for row in opponents),
            "yards": sum(_integer(row["passing_yards"]) for row in opponents),
            "touchdowns": sum(_integer(row["passing_tds"]) for row in opponents),
            "interceptions": sum(_integer(row["passing_interceptions"]) for row in opponents),
            "sacks": sum(_integer(row["sacks_suffered"]) for row in opponents),
            "sack_yards": sum(abs(_integer(row["sack_yards_lost"])) for row in opponents),
        }
        defense_rush = {
            "attempts": sum(_integer(row["carries"]) for row in opponents),
            "yards": sum(_integer(row["rushing_yards"]) for row in opponents),
            "touchdowns": sum(_integer(row["rushing_tds"]) for row in opponents),
        }
        distance_rows = _field_goal_rows(pbp, abbreviation)
        _validate_field_goals(abbreviation, source, distance_rows)
        rush_plays = [
            row for row in pbp if row.get("posteam") == abbreviation and row.get("play_type") == "run"
        ]
        pass_plays = [
            row
            for row in pbp
            if row.get("posteam") == abbreviation
            and row.get("play_type") == "pass"
            and _integer(row.get("interception")) == 0
        ]
        kickoffs = [
            row
            for row in pbp
            if row.get("defteam") == abbreviation
            and row.get("play_type") == "kickoff"
            and not is_onside_kickoff(row)
        ]
        interception_returns = [
            row
            for row in pbp
            if row.get("defteam") == abbreviation and _integer(row.get("interception")) == 1
        ]
        stats_by_team[name] = {
            "season": season,
            "team_name": name,
            "short_name": _short_name(abbreviation, season, short_names),
            "offense": {
                "rushing": {
                    "attempts": _integer(source["carries"]),
                    "yards": _integer(source["rushing_yards"]),
                    "touchdowns": _integer(source["rushing_tds"]),
                    "fumbles": sum(_integer(row.get("fumble")) for row in rush_plays),
                    "fumbles_lost": sum(_integer(row.get("fumble_lost")) for row in rush_plays),
                    "out_of_bounds": sum(_integer(row.get("out_of_bounds")) for row in rush_plays),
                },
                "passing": {
                    "attempts": _integer(source["attempts"]),
                    "completions": _integer(source["completions"]),
                    "yards": _integer(source["passing_yards"]),
                    "touchdowns": _integer(source["passing_tds"]),
                    "interceptions": _integer(source["passing_interceptions"]),
                    "sacks": _integer(source["sacks_suffered"]),
                    "sack_yards": abs(_integer(source["sack_yards_lost"])),
                    "fumbles": sum(_integer(row.get("fumble")) for row in pass_plays),
                    "fumbles_lost": sum(_integer(row.get("fumble_lost")) for row in pass_plays),
                    "out_of_bounds": sum(_integer(row.get("out_of_bounds")) for row in pass_plays),
                },
            },
            "defense": {"rushing": defense_rush, "passing": defense_pass},
            "special_teams": {
                "kickoff": {
                    "attempts": len(kickoffs),
                    "yards": sum(_integer(row.get("kick_distance")) for row in kickoffs),
                },
                "kickoff_return": {
                    "attempts": _integer(source["kickoff_returns"]),
                    "yards": _integer(source["kickoff_return_yards"]),
                },
                "punt_return": {
                    "attempts": _integer(source["punt_returns"]),
                    "yards": _integer(source["punt_return_yards"]),
                },
                "punt": {
                    "attempts": _integer(source["pt_att"]),
                    "yards": _integer(source["pt_yards"]),
                    "blocked": _integer(source["pt_blocked"]),
                },
                "interception_return": {
                    "attempts": len(interception_returns),
                    "yards": sum(_integer(row.get("return_yards")) for row in interception_returns),
                },
                "field_goal": {
                    "attempts": _integer(source["fg_att"]),
                    "made": _integer(source["fg_made"]),
                    "long": _integer(source["fg_long"]),
                    "blocked": _integer(source["fg_blocked"]),
                },
                "field_goal_by_distance": distance_rows,
                "extra_point": {
                    "attempts": _integer(source["pat_att"]),
                    "made": _integer(source["pat_made"]),
                },
            },
        }

    errors = [
        error
        for name, data in stats_by_team.items()
        for error in normalized_stat_errors(data, name, season)
    ]
    errors.extend(normalized_league_errors(stats_by_team))
    if errors:
        raise ValueError("Normalized stats validation failed: " + "; ".join(errors))
    return stats_by_team


def write_normalized_stats(
    stats_by_team: Mapping[str, Mapping[str, Any]], output_dir: Path
) -> None:
    """Write normalized team JSON files to the output directory."""
    output_dir = Path(output_dir)
    expected = {f"{name}.json" for name in stats_by_team}
    if output_dir.exists():
        unexpected = sorted({path.name for path in output_dir.glob("*.json")} - expected)
        if unexpected:
            raise ValueError(
                "Output directory contains unexpected normalized stats: "
                + ", ".join(unexpected)
            )
    output_dir.mkdir(parents=True, exist_ok=True)
    for name, stats in stats_by_team.items():
        (output_dir / f"{name}.json").write_text(
            json.dumps(stats, indent=2) + "\n", encoding="utf-8"
        )


def main(argv: Sequence[str] | None = None) -> int:
    """Build normalized stats from a conventional nflverse source directory."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-dir", required=True, type=Path)
    parser.add_argument("--season", required=True, type=int)
    parser.add_argument("--team-map", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--short-names", type=Path)
    args = parser.parse_args(argv)
    team_map = json.loads(args.team_map.read_text(encoding="utf-8"))
    if not isinstance(team_map, dict):
        raise ValueError("Team map must be a JSON object")
    short_names = None
    if args.short_names is not None:
        short_names = json.loads(args.short_names.read_text(encoding="utf-8"))
        if not isinstance(short_names, dict):
            raise ValueError("Short-name map must be a JSON object")
    stats = build_normalized_stats(
        regular_path=args.source_dir / f"stats_team_reg_{args.season}.csv.gz",
        weekly_path=args.source_dir / f"stats_team_week_{args.season}.csv.gz",
        pbp_path=args.source_dir / f"play_by_play_{args.season}.csv.gz",
        season=args.season,
        team_map=team_map,
        short_names=short_names,
    )
    write_normalized_stats(stats, args.output)
    print(f"Wrote {len(stats)} normalized team statistics to {args.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
