"""Validation tests for the 2025 team tendency pipeline."""
from __future__ import annotations

import csv
import gzip
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "build_team_tendencies.py"

TEAM_ABBREVIATIONS = (
    ("49ers", "SF"), ("Bears", "CHI"), ("Bengals", "CIN"), ("Bills", "BUF"),
    ("Broncos", "DEN"), ("Browns", "CLE"), ("Buccaneers", "TB"), ("Cardinals", "ARI"),
    ("Chargers", "LAC"), ("Chiefs", "KC"), ("Colts", "IND"), ("Commanders", "WAS"),
    ("Cowboys", "DAL"), ("Dolphins", "MIA"), ("Eagles", "PHI"), ("Falcons", "ATL"),
    ("Giants", "NYG"), ("Jaguars", "JAX"), ("Jets", "NYJ"), ("Lions", "DET"),
    ("Packers", "GB"), ("Panthers", "CAR"), ("Patriots", "NE"), ("Raiders", "LV"),
    ("Rams", "LA"), ("Ravens", "BAL"), ("Saints", "NO"), ("Seahawks", "SEA"),
    ("Steelers", "PIT"), ("Texans", "HOU"), ("Titans", "TEN"), ("Vikings", "MIN"),
)

FIELDNAMES = [
    "play_id", "season", "season_type", "play_type", "posteam", "home_team", "wp",
    "qtr", "half_seconds_remaining", "down", "ydstogo", "qb_kneel", "qb_spike", "pass_oe",
]


def _row(team: str, play_id: str, **overrides: str) -> dict[str, str]:
    row = {
        "play_id": play_id, "season": "2025", "season_type": "REG", "play_type": "pass",
        "posteam": team, "home_team": team, "wp": "0.50", "qtr": "1",
        "half_seconds_remaining": "900", "down": "1", "ydstogo": "10",
        "qb_kneel": "0", "qb_spike": "0", "pass_oe": "",
    }
    row.update(overrides)
    return row


def _write_rows(path: Path, rows: list[dict[str, str]], *, gzipped: bool) -> None:
    opener = gzip.open if gzipped else open
    with opener(path, "wt", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=FIELDNAMES)
        writer.writeheader()
        writer.writerows(rows)


def _synthetic_rows(season: str = "2025", **overrides: str) -> list[dict[str, str]]:
    rows = []
    for index, (_folder, abbreviation) in enumerate(TEAM_ABBREVIATIONS):
        prefix = str(index * 10)
        rows.extend([
            _row(abbreviation, f"{prefix}1", season=season, pass_oe="2.5"),
            _row(abbreviation, f"{prefix}2", season=season, play_type="run", qtr="2",
                 half_seconds_remaining="100"),
            _row(abbreviation, f"{prefix}3", season=season, play_type="run", qtr="4",
                 qb_kneel="1"),
            _row(abbreviation, f"{prefix}4", season=season, qb_spike="True",
                 down="2", ydstogo="15"),
        ])
    return rows


def _run_cli(play_by_play: Path, output: Path, *extra: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(SCRIPT), "--play-by-play", str(play_by_play), "--output", str(output), *extra],
        cwd=ROOT, text=True, capture_output=True, check=False,
    )


def test_cli_builds_sorted_tendencies_and_baselines(tmp_path: Path) -> None:
    play_by_play = tmp_path / "pbp.csv.gz"
    output = tmp_path / "2025.yaml"
    _write_rows(play_by_play, _synthetic_rows(), gzipped=True)

    result = _run_cli(play_by_play, output)

    assert result.returncode == 0, result.stderr
    data = yaml.safe_load(output.read_text(encoding="utf-8"))
    assert data["schema_version"] == 1
    assert data["season"] == 2025
    assert list(data["teams"]) == sorted(folder for folder, _abbr in TEAM_ABBREVIATIONS)
    assert len(data["teams"]) == 32
    assert data["baselines"] == {
        "neutral_pass_rate": 1.0,
        "first_down_run_rate": 0.5,
        "blitz_rate": 0.2435,
        "pressure_rate": 0.227,
    }
    for team in data["teams"].values():
        assert team["offense"] == {
            "neutral_pass_rate": 1.0,
            "first_down_run_rate": 0.5,
            "proe": 2.5,
        }
    assert data["teams"]["Rams"]["defense"] == {
        "base_front": "3-4", "blitz_rate": 0.177, "pressure_rate": 0.263,
    }
    assert data["teams"]["49ers"]["defense"] == {
        "base_front": "4-3", "blitz_rate": 0.183, "pressure_rate": 0.167,
    }
    assert data["teams"]["Lions"]["defense"] == {
        "base_front": "4-3", "blitz_rate": 0.219, "pressure_rate": 0.241,
    }
    assert data["teams"]["Eagles"]["defense"] == {
        "base_front": "3-4", "blitz_rate": 0.182, "pressure_rate": 0.236,
    }
    front_counts = {
        front: sum(
            1 for team in data["teams"].values()
            if team["defense"]["base_front"] == front
        )
        for front in ("3-4", "4-3")
    }
    assert front_counts == {"3-4": 16, "4-3": 16}
    assert data["teams"]["Ravens"]["defense"]["base_front"] == "3-4"
    assert data["teams"]["Patriots"]["defense"]["base_front"] == "4-3"
    assert data["source"]["defense_url"] == "https://www.pro-football-reference.com/years/2025/opp.htm"
    assert "base_front" in data["source"]
    assert "base_front" in data["source"]["definitions"]
    assert "defensive back" in data["source"]["definitions"]["blitz_rate"]
    assert "hurries" in data["source"]["definitions"]["pressure_rate"]
    assert "knockdowns" in data["source"]["definitions"]["pressure_rate"]


def test_cli_builds_2024_defense_table_with_season_metadata(tmp_path: Path) -> None:
    play_by_play = tmp_path / "pbp-2024.csv.gz"
    output = tmp_path / "2024.yaml"
    _write_rows(play_by_play, _synthetic_rows(season="2024"), gzipped=True)

    result = _run_cli(play_by_play, output, "--season", "2024")

    assert result.returncode == 0, result.stderr
    data = yaml.safe_load(output.read_text(encoding="utf-8"))
    assert data["season"] == 2024
    assert data["source"]["defense"] == (
        "Pro-Football-Reference 2024 advanced defense team table (opp.htm)"
    )
    assert data["source"]["defense_url"] == "https://www.pro-football-reference.com/years/2024/opp.htm"
    assert data["teams"]["Lions"]["defense"] == {"blitz_rate": 0.346, "pressure_rate": 0.262}
    assert data["teams"]["Vikings"]["defense"] == {"blitz_rate": 0.389, "pressure_rate": 0.253}
    assert "base_front" not in data["source"]
    assert "base_front" not in data["source"]["definitions"]


def test_cli_default_output_follows_requested_season(tmp_path: Path) -> None:
    play_by_play = tmp_path / "pbp-2024.csv.gz"
    _write_rows(play_by_play, _synthetic_rows(season="2024"), gzipped=True)

    result = subprocess.run(
        [sys.executable, str(SCRIPT), "--play-by-play", str(play_by_play), "--season", "2024"],
        cwd=tmp_path, text=True, capture_output=True, check=False,
    )

    assert result.returncode == 0, result.stderr
    assert (tmp_path / "config" / "team-tendencies" / "2024.yaml").is_file()


def test_cli_rejects_season_without_verified_defense_table(tmp_path: Path) -> None:
    play_by_play = tmp_path / "pbp-2023.csv"
    output = tmp_path / "2023.yaml"
    _write_rows(play_by_play, _synthetic_rows(season="2023"), gzipped=False)

    result = _run_cli(play_by_play, output, "--season", "2023")

    assert result.returncode == 1
    assert "No PFR defense table for season 2023" in result.stderr
    assert not output.exists()


@pytest.mark.parametrize(
    ("rows", "message"),
    [
        ([], "Missing team data"),
        ([_row("ZZZ", "1")], "Unknown posteam abbreviation"),
        (_synthetic_rows(), "Non-finite pass_oe"),
    ],
)
def test_cli_rejects_incomplete_or_non_finite_inputs(
    tmp_path: Path, rows: list[dict[str, str]], message: str
) -> None:
    if message == "Non-finite pass_oe":
        rows[0]["pass_oe"] = "NaN"
    play_by_play = tmp_path / "pbp.csv"
    output = tmp_path / "2025.yaml"
    _write_rows(play_by_play, rows, gzipped=False)

    result = _run_cli(play_by_play, output)

    assert result.returncode == 1
    assert message in result.stderr
    assert not output.exists()
