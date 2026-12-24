"""Synthetic regressions for normalized source validation."""

from __future__ import annotations

import json
from copy import deepcopy
from pathlib import Path

from paydirt.normalized_stats import (
    load_validated_normalized_stats,
    normalized_league_errors,
    normalized_stat_errors,
)


def _team(season: int = 2026) -> dict:
    return {
        "season": season,
        "team_name": "Alphas",
        "offense": {
            "rushing": {"attempts": 10, "yards": 40},
            "passing": {
                "attempts": 12,
                "completions": 7,
                "yards": 90,
                "sacks": 2,
                "sack_yards": 14,
            },
        },
        "defense": {
            "rushing": {"attempts": 9, "yards": 35},
            "passing": {
                "attempts": 13,
                "completions": 8,
                "yards": 95,
                "sacks": 1,
                "sack_yards": 7,
            },
        },
        "special_teams": {"field_goal": {"attempts": 2, "made": 1}},
    }


def _write_inventory(directory: Path, records: dict[str, dict]) -> None:
    directory.mkdir()
    for name, record in records.items():
        (directory / f"{name}.json").write_text(json.dumps(record))


def test_loader_accepts_reconciled_inventory(tmp_path: Path) -> None:
    alphas = _team()
    betas = _team()
    betas["team_name"] = "Betas"
    betas["offense"], betas["defense"] = betas["defense"], betas["offense"]
    stats_dir = tmp_path / "stats"
    _write_inventory(stats_dir, {"Alphas": alphas, "Betas": betas})

    loaded, errors = load_validated_normalized_stats(stats_dir, {"Alphas", "Betas"})

    assert not errors
    assert set(loaded) == {"Alphas", "Betas"}


def test_loader_rejects_missing_extra_and_mixed_season_files(tmp_path: Path) -> None:
    stats_dir = tmp_path / "stats"
    _write_inventory(
        stats_dir,
        {"Alphas": _team(), "Betas": _team(2025), "Extra": _team()},
    )

    _, errors = load_validated_normalized_stats(stats_dir, {"Alphas", "Betas", "Gammas"})

    assert any("missing file for Gammas" in error for error in errors)
    assert any("unexpected file Extra.json" in error for error in errors)
    assert any("one common nonnegative season" in error for error in errors)


def test_loader_rejects_malformed_json_and_non_object_payloads(tmp_path: Path) -> None:
    stats_dir = tmp_path / "stats"
    stats_dir.mkdir()
    (stats_dir / "Alphas.json").write_text("{not-json")
    (stats_dir / "Betas.json").write_text("[]")

    _, errors = load_validated_normalized_stats(stats_dir, {"Alphas", "Betas"})

    assert any("Alphas.json: cannot read" in error for error in errors)
    assert any("Betas.json: normalized stats must be a JSON object" in error for error in errors)


def test_stat_errors_reject_bad_season_structure_yards_and_fumbles() -> None:
    data = _team()
    data["season"] = -1
    data["offense"] = []
    data["defense"]["rushing"]["yards"] = float("nan")
    data["defense"]["passing"]["yards"] = True
    data["special_teams"]["field_goal"]["fumbles"] = 1
    data["special_teams"]["field_goal"]["fumbles_lost"] = 2

    errors = normalized_stat_errors(data, "Alphas")

    assert any("season must be a nonnegative integer" in error for error in errors)
    assert any("offense source must be an object" in error for error in errors)
    assert any("defense.rushing.yards: invalid yards" in error for error in errors)
    assert any("defense.passing.yards: invalid yards" in error for error in errors)
    assert any("lost fumbles exceed fumbles" in error for error in errors)


def test_stat_errors_reject_missing_core_sides_units_and_non_object_lines() -> None:
    missing = {"season": 2026, "team_name": "Alphas"}
    errors = normalized_stat_errors(missing, "Alphas")
    assert any("offense source must be an object" in error for error in errors)
    assert any("defense source must be an object" in error for error in errors)

    malformed = _team()
    malformed["offense"]["rushing"] = []
    malformed["defense"].pop("passing")
    errors = normalized_stat_errors(malformed, "Alphas")
    assert any("offense.rushing: source must be an object" in error for error in errors)
    assert any("defense.passing: missing core source" in error for error in errors)


def test_league_errors_reject_own_offense_duplicate_and_unreconciled_totals() -> None:
    data = _team()
    data["defense"] = deepcopy(data["offense"])
    data["defense"]["passing"]["sacks"] = 3

    errors = normalized_league_errors({"Alphas": data})

    assert any("duplicates own offense" in error for error in errors)
    assert any(
        "league sacks offense total 2 differs from defense total 3" in error
        for error in errors
    )


def test_stat_errors_reject_empty_and_partial_core_field_objects() -> None:
    data = _team()
    data["offense"]["rushing"] = {}
    data["offense"]["passing"] = {}
    data["defense"]["passing"].pop("yards")

    errors = normalized_stat_errors(data, "Alphas")

    assert "Alphas offense.rushing.attempts: missing core field" in errors
    assert "Alphas offense.rushing.yards: missing core field" in errors
    assert "Alphas offense.passing.attempts: missing core field" in errors
    assert "Alphas offense.passing.completions: missing core field" in errors
    assert "Alphas offense.passing.yards: missing core field" in errors
    assert "Alphas defense.passing.yards: missing core field" in errors


def test_stat_errors_reject_missing_sack_fields() -> None:
    data = _team()
    data["offense"]["passing"].pop("sacks")
    data["defense"]["passing"].pop("sack_yards")

    errors = normalized_stat_errors(data, "Alphas")

    assert "Alphas offense.passing.sacks: missing core field" in errors
    assert "Alphas defense.passing.sack_yards: missing core field" in errors


def test_league_errors_reconcile_sack_yards() -> None:
    data = _team()
    data["offense"]["passing"]["sacks"] = 2
    data["defense"]["passing"]["sacks"] = 2
    data["offense"]["passing"]["sack_yards"] = 10
    data["defense"]["passing"]["sack_yards"] = 12

    errors = normalized_league_errors({"Alphas": data})

    assert (
        "normalized stats: league sack yards offense total 10 differs from defense total 12"
        in errors
    )
