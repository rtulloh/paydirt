"""Fail-closed validation for normalized team statistics before chart generation."""

from __future__ import annotations

import json
import math
from collections.abc import Collection, Mapping
from pathlib import Path
from typing import Any


_CORE_DUPLICATE_FIELDS = (
    ("rushing", ("attempts", "yards")),
    ("passing", ("attempts", "completions", "yards")),
)
_CORE_FIELDS = (
    ("rushing", ("attempts", "yards")),
    ("passing", ("attempts", "completions", "yards", "sacks", "sack_yards")),
)
_RECONCILIATION_FIELDS = (
    ("rushing", "attempts", "rushing attempts"),
    ("rushing", "yards", "rushing yards"),
    ("passing", "attempts", "passing attempts"),
    ("passing", "completions", "passing completions"),
    ("passing", "yards", "passing yards"),
    ("passing", "sacks", "sacks"),
    ("passing", "sack_yards", "sack yards"),
)
_SPECIAL_TEAM_UNITS = (
    "kickoff",
    "kickoff_return",
    "punt",
    "punt_return",
    "interception_return",
    "field_goal",
    "extra_point",
)


def _is_count(value: Any) -> bool:
    """Return whether a value is a nonnegative integer count."""
    return isinstance(value, int) and not isinstance(value, bool) and value >= 0


def _normalized_season(value: Any) -> int | None:
    """Return an integer season from a configured integer or numeric string."""
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, str) and value.strip().isdigit():
        return int(value.strip())
    return None


def _numeric_value(value: Any) -> int | float:
    """Return a finite numeric value or zero for malformed structure."""
    if isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value):
        return value
    return 0


def normalized_stat_errors(
    data: Mapping[str, Any], name: str, season: Any | None = None
) -> list[str]:
    """Validate one normalized team file's identities, structure, and denominators."""
    errors: list[str] = []
    if data.get("team_name") != name or (season is not None and data.get("season") != season):
        errors.append(f"{name}: normalized source identity/season mismatch")
    elif not _is_count(data.get("season")):
        errors.append(f"{name}: normalized source season must be a nonnegative integer")
    for side in ("offense", "defense", "special_teams"):
        if side not in data:
            if side != "special_teams":
                errors.append(f"{name}: {side} source must be an object")
            continue
        units = data[side]
        if not isinstance(units, dict):
            errors.append(f"{name}: {side} source must be an object")
            continue
        if side in {"offense", "defense"}:
            for unit, fields in _CORE_FIELDS:
                if unit not in units:
                    errors.append(f"{name} {side}.{unit}: missing core source")
                    continue
                line = units[unit]
                if not isinstance(line, dict):
                    continue
                for field in fields:
                    if field not in line:
                        errors.append(f"{name} {side}.{unit}.{field}: missing core field")
        elif side == "special_teams":
            for unit in _SPECIAL_TEAM_UNITS:
                if unit in units and not isinstance(units[unit], dict):
                    errors.append(f"{name} {side}.{unit}: source must be an object")
            if "field_goal_by_distance" in units and not isinstance(
                units["field_goal_by_distance"], list
            ):
                errors.append(f"{name} special_teams.field_goal_by_distance: must be a list")
        for unit, line in units.items():
            if not isinstance(line, dict):
                if side in {"offense", "defense"}:
                    errors.append(f"{name} {side}.{unit}: source must be an object")
                continue
            label = f"{name} {side}.{unit}"
            for field, value in line.items():
                if field == "yards":
                    if (
                        not isinstance(value, (int, float))
                        or isinstance(value, bool)
                        or not math.isfinite(value)
                    ):
                        errors.append(f"{label}.{field}: invalid yards")
                elif not _is_count(value):
                    errors.append(f"{label}.{field}: invalid nonnegative count")
            attempts = line.get("attempts")
            if _is_count(attempts):
                for field in ("completions", "interceptions", "made", "blocked"):
                    value = line.get(field)
                    if _is_count(value) and value > attempts:
                        errors.append(f"{label}.{field}: exceeds attempts denominator")
                completed = line.get("completions", 0)
                intercepted = line.get("interceptions", 0)
                if (
                    _is_count(completed)
                    and _is_count(intercepted)
                    and completed + intercepted > attempts
                ):
                    errors.append(f"{label}: completions plus interceptions exceed attempts")
            lost, fumbles = line.get("fumbles_lost"), line.get("fumbles")
            if _is_count(lost) and _is_count(fumbles) and lost > fumbles:
                errors.append(f"{label}: lost fumbles exceed fumbles")
    return errors


def duplicate_defense_teams(stats_by_team: Mapping[str, Mapping[str, Any]]) -> list[str]:
    """Return teams whose defense exactly repeats their own core offensive totals."""
    duplicates = []
    for name, data in sorted(stats_by_team.items()):
        offense = data.get("offense")
        defense = data.get("defense")
        if not isinstance(offense, Mapping) or not isinstance(defense, Mapping):
            continue
        compared = 0
        matches = True
        for unit, fields in _CORE_DUPLICATE_FIELDS:
            offense_unit = offense.get(unit)
            defense_unit = defense.get(unit)
            if not isinstance(offense_unit, Mapping) or not isinstance(defense_unit, Mapping):
                matches = False
                break
            for field in fields:
                if field not in offense_unit or field not in defense_unit:
                    matches = False
                    break
                compared += 1
                matches = matches and offense_unit[field] == defense_unit[field]
            if not matches:
                break
        if matches and compared == 5:
            duplicates.append(name)
    return duplicates


def normalized_league_errors(stats_by_team: Mapping[str, Mapping[str, Any]]) -> list[str]:
    """Reject own-offense defense duplicates and unreconciled league totals."""
    errors = [
        f"{name}: normalized defense duplicates own offense for attempts/yards/completions"
        for name in duplicate_defense_teams(stats_by_team)
    ]
    for unit, field, label in _RECONCILIATION_FIELDS:
        offense_total: int | float = 0
        defense_total: int | float = 0
        for data in stats_by_team.values():
            for side, add in (("offense", True), ("defense", False)):
                units = data.get(side, {})
                line = units.get(unit, {}) if isinstance(units, Mapping) else {}
                value = _numeric_value(line.get(field)) if isinstance(line, Mapping) else 0
                if add:
                    offense_total += value
                else:
                    defense_total += value
        if offense_total != defense_total:
            errors.append(
                f"normalized stats: league {label} offense total {offense_total} "
                f"differs from defense total {defense_total}"
            )
    return errors


def load_validated_normalized_stats(
    stats_dir: Path,
    expected_team_names: Collection[str],
    *,
    expected_season: Any | None = None,
) -> tuple[dict[str, dict[str, Any]], list[str]]:
    """Read an exact normalized-stat inventory and return all validation errors."""
    stats_dir = Path(stats_dir)
    expected = set(expected_team_names)
    paths = {path.stem: path for path in sorted(stats_dir.glob("*.json"))}
    errors = [f"normalized stats: missing file for {name}" for name in sorted(expected - set(paths))]
    errors.extend(
        f"normalized stats: unexpected file {paths[name].name}"
        for name in sorted(set(paths) - expected)
    )
    configured_season: int | None = None
    if expected_season is not None:
        candidate = _normalized_season(expected_season)
        if candidate is None or candidate < 0:
            errors.append("normalized stats: expected season must be a nonnegative integer")
        else:
            configured_season = candidate
    loaded: dict[str, dict[str, Any]] = {}
    for name in sorted(expected & set(paths)):
        path = paths[name]
        try:
            value = json.loads(path.read_text())
        except (OSError, ValueError) as error:
            errors.append(f"{path.name}: cannot read normalized stats: {error}")
            continue
        if not isinstance(value, dict):
            errors.append(f"{path.name}: normalized stats must be a JSON object")
            continue
        loaded[name] = value
    if loaded:
        seasons = {data.get("season") for data in loaded.values()}
        detected_season = next(iter(seasons)) if len(seasons) == 1 else None
        if detected_season is None or not _is_count(detected_season):
            errors.append("normalized stats: all teams must declare one common nonnegative season")
        validation_season = configured_season if configured_season is not None else detected_season
        for name, data in loaded.items():
            errors.extend(normalized_stat_errors(data, name, validation_season))
        errors.extend(normalized_league_errors(loaded))
    return loaded, errors
