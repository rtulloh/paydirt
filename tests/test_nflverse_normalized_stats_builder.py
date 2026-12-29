"""Synthetic regressions for the nflverse normalized-stat exporter."""

from __future__ import annotations

import csv
import gzip
import json
from pathlib import Path

import pytest

_OFFENSE = {
    "AAA": {
        "attempts": 10,
        "completions": 6,
        "passing_yards": 70,
        "passing_tds": 1,
        "passing_interceptions": 0,
        "sacks_suffered": 2,
        "sack_yards_lost": -12,
        "carries": 8,
        "rushing_yards": 32,
        "rushing_tds": 0,
    },
    "BBB": {
        "attempts": 12,
        "completions": 7,
        "passing_yards": 90,
        "passing_tds": 1,
        "passing_interceptions": 1,
        "sacks_suffered": 3,
        "sack_yards_lost": -18,
        "carries": 10,
        "rushing_yards": 50,
        "rushing_tds": 1,
    },
}


def _write_gzip_csv(path: Path, rows: list[dict]) -> None:
    fields = sorted(set().union(*(row.keys() for row in rows)))
    with gzip.open(path, "wt", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)


def _regular_row(team: str, offense: dict[str, int]) -> dict:
    field_goal = {
        "AAA": {"att": 2, "made": 1, "long": 40, "made_list": "40", "missed_list": "50"},
        "BBB": {"att": 1, "made": 1, "long": 35, "made_list": "35", "missed_list": ""},
    }[team]
    return {
        "season": 2026,
        "season_type": "REG",
        "team": team,
        **offense,
        "fg_att": field_goal["att"],
        "fg_made": field_goal["made"],
        "fg_blocked": 0,
        "fg_long": field_goal["long"],
        "fg_made_list": field_goal["made_list"],
        "fg_missed_list": field_goal["missed_list"],
        "fg_blocked_list": "",
        "kickoff_returns": 0,
        "kickoff_return_yards": 0,
        "punt_returns": 1,
        "punt_return_yards": 5,
        "pt_att": 2,
        "pt_yards": 90,
        "pt_blocked": 0,
        "pat_att": 1,
        "pat_made": 1,
    }


def _weekly_row(team: str, opponent: str, offense: dict[str, int]) -> dict:
    return {
        "season": 2026,
        "season_type": "REG",
        "week": 1,
        "team": team,
        "opponent_team": opponent,
        **offense,
    }


def _pbp_row(**values: object) -> dict:
    row = {
        "season": 2026,
        "season_type": "REG",
        "play_type": "",
        "posteam": "",
        "defteam": "",
        "fumble": 0,
        "fumble_lost": 0,
        "out_of_bounds": 0,
        "interception": 0,
        "return_yards": 0,
        "kick_distance": "",
        "field_goal_result": "",
        "desc": "",
    }
    row.update(values)
    return row


def _write_source(
    tmp_path: Path,
    *,
    weekly_overrides: dict[tuple[str, str], int] | None = None,
    identical_profiles: bool = False,
    extra_pbp: tuple[dict, ...] = (),
) -> tuple[Path, Path]:
    source = tmp_path / "source"
    source.mkdir()
    offenses = {
        "AAA": dict(_OFFENSE["AAA"]),
        "BBB": dict(_OFFENSE["AAA"] if identical_profiles else _OFFENSE["BBB"]),
    }
    regular = [_regular_row(team, offense) for team, offense in offenses.items()]
    weekly = []
    for team, opponent in (("AAA", "BBB"), ("BBB", "AAA")):
        values = dict(offenses[team])
        for (override_team, field), value in (weekly_overrides or {}).items():
            if override_team == team:
                values[field] = value
        weekly.append(_weekly_row(team, opponent, values))
    pbp = [
        _pbp_row(play_type="run", posteam="AAA", defteam="BBB", fumble=1, out_of_bounds=1),
        _pbp_row(play_type="pass", posteam="AAA", defteam="BBB", out_of_bounds=1),
        _pbp_row(play_type="run", posteam="BBB", defteam="AAA"),
        _pbp_row(play_type="pass", posteam="BBB", defteam="AAA", fumble=1, fumble_lost=1),
        _pbp_row(play_type="field_goal", posteam="AAA", kick_distance=40,
                 field_goal_result="made"),
        _pbp_row(play_type="field_goal", posteam="AAA", kick_distance=50,
                 field_goal_result="missed"),
        _pbp_row(play_type="field_goal", posteam="BBB", kick_distance=35,
                 field_goal_result="made"),
        _pbp_row(play_type="kickoff", posteam="BBB", defteam="AAA", kick_distance=65),
        _pbp_row(play_type="kickoff", posteam="BBB", defteam="AAA", kick_distance=60),
        _pbp_row(play_type="kickoff", posteam="AAA", defteam="BBB", kick_distance=55),
        _pbp_row(play_type="pass", posteam="BBB", defteam="AAA", interception=1,
                 return_yards=15),
        *extra_pbp,
    ]
    _write_gzip_csv(source / "stats_team_reg_2026.csv.gz", regular)
    _write_gzip_csv(source / "stats_team_week_2026.csv.gz", weekly)
    _write_gzip_csv(source / "play_by_play_2026.csv.gz", pbp)
    team_map = tmp_path / "team-map.json"
    team_map.write_text(json.dumps({"AAA": "Alphas", "BBB": "Betas"}))
    return source, team_map


def test_exporter_derives_defense_from_opponent_rows(tmp_path: Path) -> None:
    from scripts.build_nflverse_normalized_stats import build_normalized_stats

    source, _ = _write_source(tmp_path)
    stats = build_normalized_stats(
        regular_path=source / "stats_team_reg_2026.csv.gz",
        weekly_path=source / "stats_team_week_2026.csv.gz",
        pbp_path=source / "play_by_play_2026.csv.gz",
        season=2026,
        team_map={"AAA": "Alphas", "BBB": "Betas"},
    )

    assert stats["Alphas"]["offense"]["rushing"]["fumbles"] == 1
    assert stats["Alphas"]["offense"]["rushing"]["out_of_bounds"] == 1
    assert stats["Alphas"]["offense"]["passing"]["out_of_bounds"] == 1
    assert stats["Alphas"]["defense"] == {
        "rushing": {"attempts": 10, "yards": 50, "touchdowns": 1},
        "passing": {
            "attempts": 12,
            "completions": 7,
            "yards": 90,
            "touchdowns": 1,
            "interceptions": 1,
            "sacks": 3,
            "sack_yards": 18,
        },
    }
    assert stats["Betas"]["defense"] == {
        "rushing": {"attempts": 8, "yards": 32, "touchdowns": 0},
        "passing": {
            "attempts": 10,
            "completions": 6,
            "yards": 70,
            "touchdowns": 1,
            "interceptions": 0,
            "sacks": 2,
            "sack_yards": 12,
        },
    }
    assert stats["Alphas"]["defense"] != stats["Alphas"]["offense"]
    assert stats["Alphas"]["special_teams"]["kickoff"] == {"attempts": 2, "yards": 125}
    assert stats["Alphas"]["special_teams"]["interception_return"] == {
        "attempts": 1,
        "yards": 15,
    }


def test_exporter_cli_writes_normalized_stats(tmp_path: Path) -> None:
    from scripts.build_nflverse_normalized_stats import main

    source, team_map = _write_source(tmp_path)
    output = tmp_path / "normalized"
    assert main([
        "--source-dir", str(source),
        "--season", "2026",
        "--team-map", str(team_map),
        "--output", str(output),
    ]) == 0
    assert {path.name for path in output.glob("*.json")} == {"Alphas.json", "Betas.json"}
    stats = json.loads((output / "Alphas.json").read_text())
    assert stats["defense"]["passing"]["sacks"] == 3
    assert stats["defense"]["passing"]["sack_yards"] == 18


def test_exporter_excludes_onside_kickoffs_from_normal_kickoff_stats(tmp_path: Path) -> None:
    from scripts.build_nflverse_normalized_stats import build_normalized_stats

    source, _ = _write_source(
        tmp_path,
        extra_pbp=(
            _pbp_row(
                play_type="kickoff",
                posteam="BBB",
                defteam="AAA",
                kick_distance=8,
                desc="Kicker kicks onside 8 yards from AAA 35 to AAA 43.",
            ),
        ),
    )
    stats = build_normalized_stats(
        regular_path=source / "stats_team_reg_2026.csv.gz",
        weekly_path=source / "stats_team_week_2026.csv.gz",
        pbp_path=source / "play_by_play_2026.csv.gz",
        season=2026,
        team_map={"AAA": "Alphas", "BBB": "Betas"},
    )

    assert stats["Alphas"]["special_teams"]["kickoff"] == {"attempts": 2, "yards": 125}


def test_exporter_rejects_weekly_totals_that_do_not_reconcile(tmp_path: Path) -> None:
    from scripts.build_nflverse_normalized_stats import build_normalized_stats

    source, _ = _write_source(tmp_path, weekly_overrides={("BBB", "attempts"): 11})
    with pytest.raises(ValueError, match="BBB.*attempts"):
        build_normalized_stats(
            regular_path=source / "stats_team_reg_2026.csv.gz",
            weekly_path=source / "stats_team_week_2026.csv.gz",
            pbp_path=source / "play_by_play_2026.csv.gz",
            season=2026,
            team_map={"AAA": "Alphas", "BBB": "Betas"},
        )


def test_exporter_rejects_duplicate_own_offense_defense(tmp_path: Path) -> None:
    from scripts.build_nflverse_normalized_stats import build_normalized_stats

    source, _ = _write_source(tmp_path, identical_profiles=True)
    with pytest.raises(ValueError) as error:
        build_normalized_stats(
            regular_path=source / "stats_team_reg_2026.csv.gz",
            weekly_path=source / "stats_team_week_2026.csv.gz",
            pbp_path=source / "play_by_play_2026.csv.gz",
            season=2026,
            team_map={"AAA": "Alphas", "BBB": "Betas"},
        )
    message = str(error.value)
    assert "Alphas" in message and "Betas" in message
    assert "duplicates own offense" in message


def test_exporter_uses_explicit_short_names(tmp_path: Path) -> None:
    from scripts.build_nflverse_normalized_stats import build_normalized_stats

    source, _ = _write_source(tmp_path)
    stats = build_normalized_stats(
        regular_path=source / "stats_team_reg_2026.csv.gz",
        weekly_path=source / "stats_team_week_2026.csv.gz",
        pbp_path=source / "play_by_play_2026.csv.gz",
        season=2026,
        team_map={"AAA": "Alphas", "BBB": "Betas"},
        short_names={"AAA": "ALP"},
    )

    assert stats["Alphas"]["short_name"] == "ALP"
    assert stats["Betas"]["short_name"] == "BBB '26"


def test_exporter_rejects_invalid_team_map(tmp_path: Path) -> None:
    from scripts.build_nflverse_normalized_stats import build_normalized_stats

    source, _ = _write_source(tmp_path)
    with pytest.raises(ValueError, match="Team map must contain unique"):
        build_normalized_stats(
            regular_path=source / "stats_team_reg_2026.csv.gz",
            weekly_path=source / "stats_team_week_2026.csv.gz",
            pbp_path=source / "play_by_play_2026.csv.gz",
            season=2026,
            team_map={"AAA": "Alphas", "BBB": "Alphas"},
        )


def test_exporter_rejects_pbp_field_goal_mismatch(tmp_path: Path) -> None:
    from scripts.build_nflverse_normalized_stats import build_normalized_stats

    source, _ = _write_source(tmp_path)
    pbp_path = source / "play_by_play_2026.csv.gz"
    rows = []
    with gzip.open(pbp_path, "rt", encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream)
        for row in reader:
            if row["play_type"] == "field_goal" and row["posteam"] == "AAA":
                row["field_goal_result"] = "missed"
            rows.append(row)
    _write_gzip_csv(pbp_path, rows)

    with pytest.raises(ValueError, match="AAA: PBP field-goal totals differ"):
        build_normalized_stats(
            regular_path=source / "stats_team_reg_2026.csv.gz",
            weekly_path=source / "stats_team_week_2026.csv.gz",
            pbp_path=pbp_path,
            season=2026,
            team_map={"AAA": "Alphas", "BBB": "Betas"},
        )


def test_exporter_excludes_interception_return_fumbles_and_out_of_bounds(tmp_path: Path) -> None:
    from scripts.build_nflverse_normalized_stats import build_normalized_stats

    source, _ = _write_source(tmp_path)
    pbp_path = source / "play_by_play_2026.csv.gz"
    rows = []
    with gzip.open(pbp_path, "rt", encoding="utf-8-sig", newline="") as stream:
        rows.extend(csv.DictReader(stream))
    rows.append(_pbp_row(
        play_type="pass",
        posteam="AAA",
        defteam="BBB",
        interception=1,
        return_yards=15,
        fumble=1,
        fumble_lost=1,
        out_of_bounds=1,
    ))
    _write_gzip_csv(pbp_path, rows)

    stats = build_normalized_stats(
        regular_path=source / "stats_team_reg_2026.csv.gz",
        weekly_path=source / "stats_team_week_2026.csv.gz",
        pbp_path=pbp_path,
        season=2026,
        team_map={"AAA": "Alphas", "BBB": "Betas"},
    )

    passing = stats["Alphas"]["offense"]["passing"]
    assert passing["fumbles"] == 0
    assert passing["fumbles_lost"] == 0
    assert passing["out_of_bounds"] == 1


def test_exporter_ignores_nullified_field_goals(tmp_path: Path) -> None:
    from scripts.build_nflverse_normalized_stats import build_normalized_stats

    source, _ = _write_source(tmp_path)
    pbp_path = source / "play_by_play_2026.csv.gz"
    rows = []
    with gzip.open(pbp_path, "rt", encoding="utf-8-sig", newline="") as stream:
        rows.extend(csv.DictReader(stream))
    rows.append(_pbp_row(
        play_type="field_goal",
        posteam="AAA",
        kick_distance=60,
        field_goal_result="made",
        desc="No Play",
    ))
    _write_gzip_csv(pbp_path, rows)

    stats = build_normalized_stats(
        regular_path=source / "stats_team_reg_2026.csv.gz",
        weekly_path=source / "stats_team_week_2026.csv.gz",
        pbp_path=pbp_path,
        season=2026,
        team_map={"AAA": "Alphas", "BBB": "Betas"},
    )

    assert stats["Alphas"]["special_teams"]["field_goal"]["attempts"] == 2


def test_exporter_cli_rejects_stale_extra_output_file(tmp_path: Path) -> None:
    from scripts.build_nflverse_normalized_stats import main

    source, team_map = _write_source(tmp_path)
    output = tmp_path / "normalized"
    output.mkdir()
    (output / "Stale.json").write_text("{}\n")

    with pytest.raises(ValueError, match="unexpected normalized stats.*Stale.json"):
        main([
            "--source-dir", str(source),
            "--season", "2026",
            "--team-map", str(team_map),
            "--output", str(output),
        ])
    assert not (output / "Alphas.json").exists()
