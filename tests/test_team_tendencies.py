"""Synthetic tests for team tendency loading and normalization."""
from __future__ import annotations

import shutil
from pathlib import Path

import pytest
import yaml

from paydirt import chart_loader, team_tendencies
from paydirt.chart_loader import load_team_chart
from paydirt.team_tendencies import (
    TeamTendencies,
    load_team_tendencies,
)


def _write_season_config(config_dir: Path, season: str, data: object) -> None:
    config_dir.mkdir(parents=True, exist_ok=True)
    (config_dir / f"{season}.yaml").write_text(yaml.safe_dump(data), encoding="utf-8")


def _team_dir(tmp_path: Path, season: str = "2026", team: str = "Thunderhawks") -> Path:
    team_dir = tmp_path / season / team
    team_dir.mkdir(parents=True, exist_ok=True)
    return team_dir


_BASELINES = {
    "neutral_pass_rate": 0.55,
    "first_down_run_rate": 0.50,
    "blitz_rate": 0.25,
    "pressure_rate": 0.22,
}


def _profile(team: str, **data) -> dict:
    return {
        "schema_version": 1,
        "season": 2026,
        "source": {"offense": "synthetic PBP", "defense": "synthetic charting"},
        "baselines": dict(_BASELINES),
        "teams": {team: data},
    }


def test_loader_derives_run_first_and_blitz_heavy_biases(tmp_path: Path) -> None:
    team = _team_dir(tmp_path)
    config_dir = tmp_path / "config"
    _write_season_config(config_dir, "2026", _profile(
        "Thunderhawks",
        offense={
            "neutral_pass_rate": 0.45,
            "first_down_run_rate": 0.62,
            "proe": -8.2,
        },
        defense={"blitz_rate": 0.40, "pressure_rate": 0.30},
    ))

    result = load_team_tendencies(team, config_dir=config_dir)

    assert result.season == 2026
    assert result.team == "Thunderhawks"
    assert result.offense.run_bias == pytest.approx(1.0)
    assert result.defense.blitz_bias == pytest.approx(1.0)
    assert result.offense.neutral_pass_rate == 0.45
    assert result.first_down_run_rate_display == 0.62
    assert result.defense.pressure_rate == 0.30
    assert result.offense_identity == "run_first"
    assert result.defense_identity == "blitz_heavy"


def test_loader_derives_pass_first_and_balanced_deadband(tmp_path: Path) -> None:
    config_dir = tmp_path / "config"
    _write_season_config(config_dir, "2026", {
        "schema_version": 1,
        "season": 2026,
        "baselines": {
            "neutral_pass_rate": 0.55,
            "first_down_run_rate": 0.50,
            "blitz_rate": 0.25,
            "pressure_rate": 0.22,
        },
        "teams": {
            "PassTeam": {
                "offense": {"neutral_pass_rate": 0.63, "first_down_run_rate": 0.42},
                "defense": {"blitz_rate": 0.16, "pressure_rate": 0.21},
            },
            "BalancedTeam": {
                "offense": {"neutral_pass_rate": 0.56, "first_down_run_rate": 0.505},
                "defense": {"blitz_rate": 0.252, "pressure_rate": 0.22},
            },
        },
    })

    pass_team = load_team_tendencies(_team_dir(tmp_path, team="PassTeam"), config_dir=config_dir)
    balanced = load_team_tendencies(_team_dir(tmp_path, team="BalancedTeam"), config_dir=config_dir)

    assert pass_team.offense.run_bias == pytest.approx(-0.8)
    assert pass_team.defense.blitz_bias == pytest.approx(-0.9)
    assert pass_team.offense_identity == "pass_first"
    assert pass_team.defense_identity == "coverage_first"
    assert balanced.offense.run_bias == 0.0
    assert balanced.defense.blitz_bias == 0.0
    assert balanced.offense_identity == "balanced"
    assert balanced.defense_identity == "balanced"


def test_low_blitz_above_pressure_baseline_is_four_man_pressure(tmp_path: Path) -> None:
    config_dir = tmp_path / "config"
    _write_season_config(config_dir, "2026", _profile(
        "Thunderhawks",
        offense={"neutral_pass_rate": 0.55, "first_down_run_rate": 0.50},
        defense={"blitz_rate": 0.17, "pressure_rate": 0.29},
    ))

    result = load_team_tendencies(_team_dir(tmp_path), config_dir=config_dir)

    assert result.defense.blitz_bias == pytest.approx(-0.8)
    assert result.defense_identity == "four_man_pressure"


def test_loader_reads_base_front_and_uses_clear_label(tmp_path: Path) -> None:
    config_dir = tmp_path / "config"
    _write_season_config(config_dir, "2026", _profile(
        "Thunderhawks",
        offense={"neutral_pass_rate": 0.55, "first_down_run_rate": 0.50},
        defense={"base_front": "3-4", "blitz_rate": 0.25, "pressure_rate": 0.22},
    ))

    result = load_team_tendencies(_team_dir(tmp_path), config_dir=config_dir)

    assert result.defense.base_front == "3-4"
    assert result.defense_summary() == (
        "Base 3-4, balanced defense: 25.0% blitz rate, 22.0% pressure rate"
    )


@pytest.mark.parametrize(
    ("stored", "expected"),
    [("3-4", "3-4"), ("3-4-4", "3-4"), ("4-3", "4-3"), ("4-3-4", "4-3")],
)
def test_base_front_accepts_broad_personnel_aliases(
    tmp_path: Path, stored: str, expected: str,
) -> None:
    config_dir = tmp_path / "config"
    _write_season_config(config_dir, "2026", _profile(
        "Thunderhawks", defense={"base_front": stored},
    ))

    result = load_team_tendencies(_team_dir(tmp_path), config_dir=config_dir)

    assert not result.is_neutral
    assert result.defense.base_front == expected
    assert result.defense_identity == "unknown"
    assert result.defense_summary() == f"Base {expected}"


def test_invalid_base_front_is_ignored_without_raising(tmp_path: Path) -> None:
    config_dir = tmp_path / "config"
    _write_season_config(config_dir, "2026", _profile(
        "Thunderhawks",
        defense={"base_front": "5-2", "blitz_rate": 0.30},
    ))

    result = load_team_tendencies(_team_dir(tmp_path), config_dir=config_dir)

    assert result.defense.base_front is None
    assert result.defense.blitz_bias == pytest.approx(0.5)
    assert "Base" not in result.defense_summary()

    _write_season_config(config_dir, "2026", _profile(
        "Thunderhawks", defense={"base_front": "5-2"},
    ))
    invalid_only = load_team_tendencies(_team_dir(tmp_path), config_dir=config_dir)
    assert invalid_only.is_neutral


def test_missing_or_malformed_profile_is_neutral(tmp_path: Path) -> None:
    missing = load_team_tendencies(_team_dir(tmp_path), config_dir=tmp_path / "absent")
    assert missing.is_neutral
    assert missing.offense_identity == "unknown"
    assert missing.defense_identity == "unknown"
    assert missing.offense_summary() == ""
    assert missing.defense_summary() == ""

    config_dir = tmp_path / "config"
    config_dir.mkdir()
    (config_dir / "2026.yaml").write_text("teams: [broken\n", encoding="utf-8")
    malformed = load_team_tendencies(_team_dir(tmp_path), config_dir=config_dir)
    assert malformed.is_neutral


@pytest.mark.parametrize(
    "document",
    [
        ["not", "a", "mapping"],
        {"schema_version": 2, "baselines": _BASELINES, "teams": {}},
        {"schema_version": 1, "baselines": [], "teams": {}},
        {"schema_version": 1, "baselines": {"neutral_pass_rate": 0.55}, "teams": {}},
        {"schema_version": 1, "baselines": _BASELINES, "teams": []},
        {"schema_version": 1, "baselines": _BASELINES, "teams": {"Thunderhawks": "bad"}},
    ],
)
def test_malformed_config_shapes_return_neutral(tmp_path: Path, document: object) -> None:
    config_dir = tmp_path / "config"
    _write_season_config(config_dir, "2026", document)

    result = load_team_tendencies(_team_dir(tmp_path), config_dir=config_dir)

    assert result.is_neutral


def test_non_numeric_season_directory_stays_neutral(tmp_path: Path) -> None:
    team_dir = tmp_path / "dev" / "Thunderhawks"
    team_dir.mkdir(parents=True)

    result = load_team_tendencies(team_dir, config_dir=tmp_path / "absent")

    assert result.season is None
    assert result.is_neutral


def test_empty_partial_and_single_metric_profiles(tmp_path: Path) -> None:
    config_dir = tmp_path / "config"
    _write_season_config(config_dir, "2026", _profile("Thunderhawks"))
    empty = load_team_tendencies(_team_dir(tmp_path), config_dir=config_dir)
    assert empty.is_neutral
    assert empty.offense_identity == "unknown"
    assert empty.defense_identity == "unknown"

    _write_season_config(config_dir, "2026", _profile(
        "Thunderhawks",
        offense={"first_down_run_rate": 0.60},
        defense={"blitz_rate": 0.20},
    ))
    partial = load_team_tendencies(_team_dir(tmp_path), config_dir=config_dir)
    assert partial.offense.run_bias == pytest.approx(1.0)
    assert partial.offense_identity == "run_first"
    assert partial.defense.blitz_bias == pytest.approx(-0.5)
    assert partial.defense_identity == "coverage_first"
    assert "runs on 1st & 10" in partial.offense_summary()
    assert "neutral pass rate" not in partial.offense_summary()
    assert "PROE" not in partial.offense_summary()
    assert "blitz rate" in partial.defense_summary()
    assert "pressure rate" not in partial.defense_summary()

    _write_season_config(config_dir, "2026", _profile(
        "Thunderhawks",
        defense={"pressure_rate": 0.30},
    ))
    pressure_only = load_team_tendencies(_team_dir(tmp_path), config_dir=config_dir)
    assert not pressure_only.is_neutral
    assert pressure_only.defense.blitz_bias == 0.0
    assert pressure_only.defense_identity == "balanced"
    assert "pressure rate" in pressure_only.defense_summary()
    assert "blitz rate" not in pressure_only.defense_summary()

    _write_season_config(config_dir, "2026", _profile(
        "Thunderhawks",
        offense={"neutral_pass_rate": 0.63, "proe": 4.0},
    ))
    no_run_rate = load_team_tendencies(_team_dir(tmp_path), config_dir=config_dir)
    assert "neutral pass rate" in no_run_rate.offense_summary()
    assert "runs on 1st & 10" not in no_run_rate.offense_summary()


def test_offense_only_profile_keeps_defense_unknown(tmp_path: Path) -> None:
    config_dir = tmp_path / "config"
    _write_season_config(config_dir, "2026", _profile(
        "Thunderhawks",
        offense={"neutral_pass_rate": 0.63, "first_down_run_rate": 0.42, "proe": 4.0},
    ))

    offense_only = load_team_tendencies(_team_dir(tmp_path), config_dir=config_dir)

    assert not offense_only.is_neutral
    assert offense_only.offense_identity == "pass_first"
    assert offense_only.defense.blitz_bias == 0.0
    assert offense_only.defense_identity == "unknown"
    assert offense_only.defense_summary() == ""


def test_invalid_rate_drops_that_axis_without_raising(tmp_path: Path) -> None:
    config_dir = tmp_path / "config"
    _write_season_config(config_dir, "2026", _profile(
        "Thunderhawks",
        offense={"neutral_pass_rate": 1.5, "first_down_run_rate": 0.60},
        defense={"blitz_rate": 0.30, "pressure_rate": "bad"},
    ))

    result = load_team_tendencies(_team_dir(tmp_path), config_dir=config_dir)

    assert result.offense.neutral_pass_rate is None
    assert result.offense.first_down_run_rate == 0.60
    assert result.offense.run_bias == pytest.approx(1.0)
    assert result.defense.blitz_rate == 0.30
    assert result.defense.pressure_rate is None
    assert result.defense.blitz_bias == pytest.approx(0.5)


def test_summaries_describe_usage_not_chart_odds(tmp_path: Path) -> None:
    config_dir = tmp_path / "config"
    _write_season_config(config_dir, "2026", _profile(
        "Thunderhawks",
        offense={"neutral_pass_rate": 0.623, "first_down_run_rate": 0.416, "proe": 6.3},
        defense={"blitz_rate": 0.443, "pressure_rate": 0.281},
    ))

    result = load_team_tendencies(_team_dir(tmp_path), config_dir=config_dir)

    assert "pass-first" in result.offense_summary().lower()
    assert "62.3%" in result.offense_summary()
    assert "41.6%" in result.offense_summary()
    assert "PROE" not in result.offense_summary()
    assert "+6.3" not in result.offense_summary()
    assert "blitz-heavy" in result.defense_summary().lower()
    assert "44.3%" in result.defense_summary()
    assert result.base_front_advice() == ""


def test_balanced_summaries_use_their_own_side_labels(tmp_path: Path) -> None:
    config_dir = tmp_path / "config"
    _write_season_config(config_dir, "2026", _profile(
        "Thunderhawks",
        offense={"neutral_pass_rate": 0.55, "first_down_run_rate": 0.50, "proe": 0.0},
        defense={"blitz_rate": 0.25, "pressure_rate": 0.22},
    ))

    result = load_team_tendencies(_team_dir(tmp_path), config_dir=config_dir)

    assert result.offense_summary().startswith("Balanced offense:")
    assert result.defense_summary().startswith("Balanced defense:")


def test_load_team_chart_attaches_profile_and_defaults_neutral(tmp_path: Path, monkeypatch) -> None:
    source = Path("seasons/2026/Thunderhawks")
    original_config_dir = team_tendencies.DEFAULT_CONFIG_DIR
    copied = tmp_path / "2026" / "Thunderhawks"
    shutil.copytree(source, copied)
    config_dir = tmp_path / "config"
    _write_season_config(config_dir, "2026", _profile(
        "Thunderhawks",
        offense={"neutral_pass_rate": 0.45, "first_down_run_rate": 0.62},
        defense={"blitz_rate": 0.40, "pressure_rate": 0.30},
    ))
    monkeypatch.setattr(team_tendencies, "DEFAULT_CONFIG_DIR", config_dir)

    chart = load_team_chart(str(copied))

    assert chart.tendencies.offense.run_bias == pytest.approx(1.0)
    assert chart.tendencies.defense.blitz_bias == pytest.approx(1.0)

    monkeypatch.setattr(team_tendencies, "DEFAULT_CONFIG_DIR", original_config_dir)
    default_chart = load_team_chart(str(source))
    assert isinstance(default_chart.tendencies, TeamTendencies)
    assert default_chart.tendencies.is_neutral
