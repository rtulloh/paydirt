"""Synthetic tests for the repeatable season-ranking QA receipt."""

from __future__ import annotations

import gzip
import hashlib
import importlib
import json
from pathlib import Path

import pytest

from paydirt import season_ranking_audit as audit
from paydirt.nflverse_fumble_ledger import FumbleLossReview
from paydirt.pfr_play_by_play import EmpiricalPlay


TEAMS = tuple(f"Team{index:02d}" for index in range(1, 13))
ABBREVIATIONS = tuple(f"T{index:02d}" for index in range(1, 13))


def _totals(
    *,
    games: int = 17,
    off_rush_att: int = 400,
    off_rush_yds: int = 1600,
    off_pass_att: int = 500,
    off_pass_yds: int = 3500,
    off_sacks: int = 30,
    off_sack_yds: int = 200,
    points: int = 350,
    def_rush_att: int = 400,
    def_rush_yds: int = 1500,
    def_pass_att: int = 500,
    def_pass_yds: int = 3400,
    def_sacks: int = 30,
    def_sack_yds: int = 200,
    points_allowed: int = 300,
) -> audit.TeamTotals:
    return audit.TeamTotals(
        games=games,
        off_rush_att=off_rush_att,
        off_rush_yds=off_rush_yds,
        off_pass_att=off_pass_att,
        off_pass_yds=off_pass_yds,
        off_sacks=off_sacks,
        off_sack_yds=off_sack_yds,
        points=points,
        def_rush_att=def_rush_att,
        def_rush_yds=def_rush_yds,
        def_pass_att=def_pass_att,
        def_pass_yds=def_pass_yds,
        def_sacks=def_sacks,
        def_sack_yds=def_sack_yds,
        points_allowed=points_allowed,
    )


def _rush_totals(yards_per_attempt: float, *, games: int = 17) -> audit.TeamTotals:
    attempts = 100
    return _totals(
        games=games,
        off_rush_att=attempts,
        off_rush_yds=round(yards_per_attempt * attempts),
        off_pass_att=100,
        off_pass_yds=700,
        off_sacks=10,
        off_sack_yds=70,
        def_rush_att=attempts,
        def_rush_yds=round((10.0 - yards_per_attempt) * attempts),
        def_pass_att=100,
        def_pass_yds=700,
        def_sacks=10,
        def_sack_yds=70,
    )


def _aggregate(repetitions: list[dict[str, audit.TeamTotals]]) -> dict[str, audit.TeamTotals]:
    result = {team: audit.TeamTotals() for team in repetitions[0]}
    for repetition in repetitions:
        for team, totals in repetition.items():
            result[team].add(totals)
    return result


def _empirical_play(
    team: str,
    opponent: str,
    chart: str,
    result: str,
    number: int,
    game_id: str = "synthetic-game",
) -> EmpiricalPlay:
    return EmpiricalPlay(
        team=team,
        unit="offense",
        chart=chart,
        result=result,
        game_id=game_id,
        play_number=number,
        detail=f"synthetic {chart} {result}",
        opponent=opponent,
    )


def _write_schedule(
    path: Path, games: list[dict[str, object]], season: int | str = "2026"
) -> None:
    path.write_text(
        json.dumps(
            {
                "schema_version": 1,
                "season": season,
                "games": games,
            }
        ),
        encoding="utf-8",
    )


def _normalized_side(
    rush_att: int,
    rush_yds: int,
    pass_att: int,
    pass_yds: int,
    *,
    sacks: int = 0,
    sack_yards: int = 0,
) -> dict[str, object]:
    return {
        "rushing": {"attempts": rush_att, "yards": rush_yds},
        "passing": {
            "attempts": pass_att,
            "completions": pass_att,
            "yards": pass_yds,
            "sacks": sacks,
            "sack_yards": sack_yards,
        },
    }


def _normalized_record(
    team: str,
    offense: dict[str, object],
    defense: dict[str, object],
    *,
    season: int = 2026,
) -> dict[str, object]:
    return {
        "season": season,
        "team_name": team,
        "offense": offense,
        "defense": defense,
    }


def _write_normalized_team(
    stats_dir: Path,
    team: str,
    *,
    rush_att: int,
    rush_yds: int,
    pass_att: int,
    pass_yds: int,
    sacks: int = 0,
    sack_yards: int = 0,
    defense: dict[str, object] | None = None,
    season: int = 2026,
) -> None:
    stats_dir.mkdir(parents=True, exist_ok=True)
    offense = _normalized_side(
        rush_att,
        rush_yds,
        pass_att,
        pass_yds,
        sacks=sacks,
        sack_yards=sack_yards,
    )
    if defense is None:
        defense = _normalized_side(
            rush_att,
            rush_yds,
            pass_att,
            pass_yds,
            sacks=sacks,
            sack_yards=sack_yards,
        )
    payload = _normalized_record(team, offense, defense, season=season)
    (stats_dir / f"{team}.json").write_text(json.dumps(payload), encoding="utf-8")


WEEKLY_COLUMNS = (
    "team",
    "opponent_team",
    "week",
    "season_type",
    "attempts",
    "passing_yards",
    "completions",
    "sacks_suffered",
    "sack_yards_lost",
    "carries",
    "rushing_yards",
)


def _write_weekly(path: Path, rows: list[list[object]]) -> None:
    with gzip.open(path, "wt", newline="", encoding="utf-8") as stream:
        stream.write(",".join(WEEKLY_COLUMNS) + "\n")
        for row in rows:
            stream.write(",".join(str(value) for value in row) + "\n")


def _write_ranking_inputs(
    tmp_path: Path,
    records: dict[str, dict[str, object] | str],
    *,
    schedule_season: int | str = "2026",
) -> dict[str, object]:
    schedule = tmp_path / "schedule.json"
    _write_schedule(
        schedule,
        [
            {
                "phase": "REG",
                "away": "Alpha",
                "home": "Beta",
                "away_score": 20,
                "home_score": 27,
            }
        ],
        season=schedule_season,
    )
    team_map = tmp_path / "team-map.json"
    team_map.write_text(json.dumps({"ALP": "Alpha", "BET": "Beta"}), encoding="utf-8")
    stats_dir = tmp_path / "stats"
    stats_dir.mkdir()
    for team, record in records.items():
        text = record if isinstance(record, str) else json.dumps(record)
        (stats_dir / f"{team}.json").write_text(text, encoding="utf-8")
    return {
        "schedule": schedule,
        "team_map": team_map,
        "source": {"kind": "normalized_stats", "stats_dir": stats_dir},
    }


def _all_keys(value: object) -> set[str]:
    if isinstance(value, dict):
        keys = {str(key) for key in value}
        for item in value.values():
            keys |= _all_keys(item)
        return keys
    if isinstance(value, list):
        keys: set[str] = set()
        for item in value:
            keys |= _all_keys(item)
        return keys
    return set()


def test_metrics_from_totals_uses_source_rate_formulas() -> None:
    metrics = audit.metrics_from_totals(_totals())

    assert metrics["rush_off_ypa"] == pytest.approx(4.0)
    assert metrics["pass_off_ypa"] == pytest.approx(7.0)
    assert metrics["rush_def_ypa"] == pytest.approx(3.75)
    assert metrics["pass_def_ypa"] == pytest.approx(6.8)
    assert metrics["total_off_ypp"] == pytest.approx((1600 + 3500 - 200) / (400 + 500 + 30))
    assert metrics["total_def_ypp"] == pytest.approx((1500 + 3400 - 200) / (400 + 500 + 30))
    assert metrics["points_off_pg"] == pytest.approx(350 / 17)
    assert metrics["points_def_pg"] == pytest.approx(300 / 17)


def test_metrics_from_totals_includes_volume_diagnostics() -> None:
    metrics = audit.metrics_from_totals(_totals())

    assert metrics["rush_off_ypg"] == pytest.approx(1600 / 17)
    assert metrics["pass_off_ypg"] == pytest.approx(3500 / 17)
    assert metrics["total_off_ypg"] == pytest.approx((1600 + 3500 - 200) / 17)
    assert metrics["rush_def_ypg"] == pytest.approx(1500 / 17)
    assert metrics["pass_def_ypg"] == pytest.approx(3400 / 17)
    assert metrics["total_def_ypg"] == pytest.approx((1500 + 3400 - 200) / 17)

    empty = audit.metrics_from_totals(_totals(off_rush_att=0, off_pass_att=0, off_sacks=0))
    assert empty["rush_off_ypa"] is None
    assert empty["total_off_ypp"] is None


def test_rank_map_and_average_ranks_respect_direction_and_ties() -> None:
    values = {"A": 5.0, "B": 3.0, "C": 5.0, "D": 1.0}

    assert audit.rank_map(values, higher_is_better=True) == {"A": 1, "C": 2, "B": 3, "D": 4}
    assert audit.rank_map(values, higher_is_better=False) == {"D": 1, "B": 2, "A": 3, "C": 4}

    tied = {"A": 1.0, "B": 2.0, "C": 2.0, "D": 4.0}
    ranks = audit.average_ranks(tied)
    assert ranks["A"] == 1.0
    assert ranks["B"] == ranks["C"] == 2.5
    assert ranks["D"] == 4.0

    assert audit.spearman(tied, {"A": 1.0, "B": 2.0, "C": 3.0, "D": 4.0}) == pytest.approx(
        0.9486832980505138
    )


def test_category_receipt_reports_both_comparisons_overlap_spread_and_variance() -> None:
    source_values = {team: float(index) for index, team in enumerate(TEAMS, start=1)}
    profile_values = {team: float(13 - index) for index, team in enumerate(TEAMS, start=1)}
    chart_values = {team: 6.0 + (value - 6.5) * 0.25 for team, value in source_values.items()}

    chart_repetitions = [
        {team: _rush_totals(chart_values[team]) for team in TEAMS},
        {
            team: _rush_totals(chart_values[team] - (3.0 if team == TEAMS[-1] else 0.0))
            for team in TEAMS
        },
    ]
    receipt = audit.build_category_receipt(
        "rushing_offense",
        source_metrics={team: {"rush_off_ypa": source_values[team]} for team in TEAMS},
        profile_metrics={team: {"rush_off_ypa": profile_values[team]} for team in TEAMS},
        rep_totals=chart_repetitions,
    )

    assert receipt["metric"] == "rush_off_ypa"
    assert receipt["direction"] == "higher_is_better"
    assert receipt["window"] == 5

    source_comparison = receipt["comparisons"]["raw_source_vs_simulated"]
    profile_comparison = receipt["comparisons"]["opponent_adjusted_profile_vs_simulated"]
    assert source_comparison["reference"] == "raw_source"
    assert profile_comparison["reference"] == "opponent_adjusted_profile"
    assert source_comparison["spearman"] > 0.8
    assert profile_comparison["spearman"] < 0.0
    assert source_comparison["top5_overlap"] == 4
    assert source_comparison["bottom5_overlap"] == 5
    assert profile_comparison["top5_overlap"] == 0
    assert profile_comparison["bottom5_overlap"] == 0

    assert source_comparison["per_repetition"]["spearman"]["variance"] > 0.0
    assert source_comparison["per_repetition"]["top5_overlap"]["min"] == 4
    assert source_comparison["per_repetition"]["top5_overlap"]["max"] == 5
    assert "distribution" in source_comparison["per_repetition"]["top5_overlap"]

    raw_stdev = receipt["spread"]["raw_source"]["stdev"]
    simulated_stdev = receipt["spread"]["simulated"]["stdev"]
    assert receipt["spread"]["ratios"]["simulated_to_raw_source_sd"] == pytest.approx(
        simulated_stdev / raw_stdev
    )
    assert receipt["spread"]["ratios"]["simulated_to_raw_source_range"] < 0.5
    assert receipt["spread"]["simulated_per_repetition"]["sd"]["mean"] > 0.0
    assert receipt["spread"]["raw_source"]["stdev"] > receipt["spread"]["simulated"]["stdev"]

    teams = {row["team"]: row for row in receipt["teams"]}
    assert teams[TEAMS[-1]]["membership"]["raw_source_top5"] is True
    assert teams[TEAMS[-1]]["membership"]["opponent_adjusted_profile_bottom5"] is True
    assert teams[TEAMS[0]]["membership"]["raw_source_bottom5"] is True
    assert teams[TEAMS[-1]]["simulated"]["top5_rate"] > 0.0


def test_category_receipt_remains_advisory_without_pass_fail_fields() -> None:
    source = {team: {"rush_off_ypa": float(index)} for index, team in enumerate(TEAMS, start=1)}
    reps = [{team: _rush_totals(float(index)) for index, team in enumerate(TEAMS, start=1)}]

    receipt = audit.build_category_receipt(
        "rushing_offense",
        source_metrics=source,
        profile_metrics=source,
        rep_totals=reps,
    )

    keys = _all_keys(receipt)
    assert not keys & {"passed", "pass", "failed", "fail", "gate", "status"}
    assert receipt["advisory_only"] is True
    assert receipt["thresholds_encoded"] is False


def test_load_schedule_and_normalized_source_use_regular_games_and_scores(tmp_path: Path) -> None:
    schedule = tmp_path / "schedule.json"
    _write_schedule(
        schedule,
        [
            {
                "phase": "REG",
                "away": "Alpha",
                "home": "Beta",
                "away_score": 20,
                "home_score": 27,
            },
            {
                "phase": "REG",
                "away": "Beta",
                "home": "Alpha",
                "away_score": 17,
                "home_score": 24,
            },
            {
                "phase": "POST",
                "away": "Alpha",
                "home": "Beta",
                "away_score": 3,
                "home_score": 0,
            },
        ],
    )
    stats = tmp_path / "stats"
    _write_normalized_team(
        stats,
        "Alpha",
        rush_att=30,
        rush_yds=150,
        pass_att=40,
        pass_yds=300,
        sacks=4,
        sack_yards=30,
        defense=_normalized_side(25, 100, 35, 250, sacks=2, sack_yards=10),
    )
    _write_normalized_team(
        stats,
        "Beta",
        rush_att=25,
        rush_yds=100,
        pass_att=35,
        pass_yds=250,
        sacks=2,
        sack_yards=10,
        defense=_normalized_side(30, 150, 40, 300, sacks=4, sack_yards=30),
    )

    games = audit.load_schedule(schedule, "2026")
    totals = audit.load_normalized_source(stats, games, expected_season="2026")

    assert len(games) == 2
    assert totals["Alpha"].games == 2
    assert totals["Alpha"].points == 44
    assert totals["Alpha"].points_allowed == 44
    assert totals["Alpha"].off_rush_yds == 150
    assert totals["Alpha"].off_sacks == 4
    assert totals["Beta"].off_pass_att == 35


def test_load_schedule_rejects_missing_and_mismatched_season(tmp_path: Path) -> None:
    schedule = tmp_path / "schedule.json"
    games = [
        {
            "phase": "REG",
            "away": "Alpha",
            "home": "Beta",
            "away_score": 20,
            "home_score": 27,
        }
    ]
    _write_schedule(schedule, games, season="2025")

    with pytest.raises(ValueError, match="Schedule season '2025' differs from expected '2026'"):
        audit.load_schedule(schedule, "2026")

    schedule.write_text(json.dumps({"games": games}), encoding="utf-8")
    with pytest.raises(ValueError, match="Schedule is missing season"):
        audit.load_schedule(schedule, "2026")

    _write_schedule(schedule, games, season=2026)
    assert audit.load_schedule(schedule, "2026") == games


def test_prepare_season_rejects_duplicate_normalized_defense(tmp_path: Path) -> None:
    command = importlib.import_module("scripts.audit_season_rankings")
    alpha_offense = _normalized_side(10, 40, 12, 90, sacks=2, sack_yards=10)
    records = {
        "Alpha": _normalized_record("Alpha", alpha_offense, alpha_offense),
        "Beta": _normalized_record(
            "Beta",
            _normalized_side(11, 44, 14, 100, sacks=2, sack_yards=15),
            _normalized_side(10, 40, 12, 90, sacks=2, sack_yards=10),
        ),
    }
    config = _write_ranking_inputs(tmp_path, records)

    with pytest.raises(ValueError, match="Alpha: normalized defense duplicates own offense"):
        command._prepare_season("2026", config)


def test_prepare_season_rejects_unreconciled_normalized_totals(tmp_path: Path) -> None:
    command = importlib.import_module("scripts.audit_season_rankings")
    alpha_offense = _normalized_side(10, 40, 12, 90, sacks=2, sack_yards=10)
    alpha_defense = _normalized_side(11, 44, 13, 95, sacks=2, sack_yards=10)
    beta_offense = _normalized_side(11, 44, 13, 95, sacks=2, sack_yards=15)
    beta_defense = _normalized_side(10, 40, 12, 90, sacks=3, sack_yards=15)
    records = {
        "Alpha": _normalized_record("Alpha", alpha_offense, alpha_defense),
        "Beta": _normalized_record("Beta", beta_offense, beta_defense),
    }
    config = _write_ranking_inputs(tmp_path, records)

    with pytest.raises(
        ValueError,
        match="normalized stats: league sacks offense total 4 differs from defense total 5",
    ):
        command._prepare_season("2026", config)


def test_prepare_season_rejects_wrong_normalized_season(tmp_path: Path) -> None:
    command = importlib.import_module("scripts.audit_season_rankings")
    alpha_offense = _normalized_side(10, 40, 12, 90, sacks=2, sack_yards=10)
    alpha_defense = _normalized_side(11, 44, 13, 95, sacks=2, sack_yards=10)
    beta_offense = _normalized_side(11, 44, 13, 95, sacks=2, sack_yards=15)
    beta_defense = _normalized_side(10, 40, 12, 90, sacks=2, sack_yards=15)
    records = {
        "Alpha": _normalized_record("Alpha", alpha_offense, alpha_defense, season=2025),
        "Beta": _normalized_record("Beta", beta_offense, beta_defense, season=2025),
    }
    config = _write_ranking_inputs(tmp_path, records)

    with pytest.raises(ValueError, match="Alpha: normalized source identity/season mismatch"):
        command._prepare_season("2026", config)


def test_prepare_season_rejects_malformed_normalized_stats(tmp_path: Path) -> None:
    command = importlib.import_module("scripts.audit_season_rankings")
    beta_offense = _normalized_side(11, 44, 13, 95, sacks=2, sack_yards=15)
    records = {
        "Alpha": "{not-json",
        "Beta": _normalized_record("Beta", beta_offense, beta_offense),
    }
    config = _write_ranking_inputs(tmp_path, records)

    with pytest.raises(ValueError, match="Alpha.json: cannot read normalized stats"):
        command._prepare_season("2026", config)


def test_prepare_season_rejects_missing_and_extra_normalized_stats(tmp_path: Path) -> None:
    command = importlib.import_module("scripts.audit_season_rankings")
    alpha_offense = _normalized_side(10, 40, 12, 90, sacks=2, sack_yards=10)
    extra_offense = _normalized_side(11, 44, 13, 95, sacks=2, sack_yards=15)
    records = {
        "Alpha": _normalized_record(
            "Alpha", alpha_offense, _normalized_side(11, 44, 13, 95, sacks=2, sack_yards=10)
        ),
        "Extra": _normalized_record(
            "Extra", extra_offense, _normalized_side(10, 40, 12, 90, sacks=2, sack_yards=15)
        ),
    }
    config = _write_ranking_inputs(tmp_path, records)

    with pytest.raises(ValueError) as error:
        command._prepare_season("2026", config)

    message = str(error.value)
    assert "normalized stats: missing file for Beta" in message
    assert "normalized stats: unexpected file Extra.json" in message


def test_load_weekly_source_aggregates_regular_rows_and_opponent_defense(tmp_path: Path) -> None:
    weekly = tmp_path / "stats_team_week_2026.csv.gz"
    rows = [
        ["ATL", "BUF", 1, "REG", 30, 250, 20, 3, -20, 25, 110],
        ["BUF", "ATL", 1, "REG", 35, 300, 24, 2, -15, 20, 90],
        ["ATL", "BUF", 19, "POST", 99, 999, 99, 9, -99, 99, 999],
    ]
    _write_weekly(weekly, rows)
    team_map = tmp_path / "team-map.json"
    team_map.write_text(json.dumps({"ATL": "Falcons", "BUF": "Bills"}), encoding="utf-8")
    games = [
        {
            "phase": "REG",
            "week": 1,
            "away": "Falcons",
            "home": "Bills",
            "away_score": 21,
            "home_score": 28,
        }
    ]

    totals = audit.load_weekly_source(weekly, audit.load_team_map(team_map), games)

    falcons = totals["Falcons"]
    bills = totals["Bills"]
    assert falcons.games == 1
    assert falcons.off_pass_att == 30
    assert falcons.off_pass_yds == 250
    assert falcons.off_rush_att == 25
    assert falcons.off_rush_yds == 110
    assert falcons.off_sacks == 3
    assert falcons.off_sack_yds == 20
    assert falcons.def_pass_att == 35
    assert falcons.def_pass_yds == 300
    assert falcons.def_rush_yds == 90
    assert falcons.points == 21
    assert falcons.points_allowed == 28
    assert bills.def_pass_att == 30
    assert bills.def_rush_yds == 110


def test_load_weekly_source_requires_both_offense_and_defense_rows(tmp_path: Path) -> None:
    weekly = tmp_path / "stats_team_week_2026.csv.gz"
    _write_weekly(
        weekly,
        [["ATL", "BUF", 1, "REG", 30, 250, 20, 3, -20, 25, 110]],
    )
    team_map = tmp_path / "team-map.json"
    team_map.write_text(json.dumps({"ATL": "Falcons", "BUF": "Bills"}), encoding="utf-8")
    games = [
        {
            "phase": "REG",
            "week": 1,
            "away": "Falcons",
            "home": "Bills",
            "away_score": 21,
            "home_score": 28,
        }
    ]

    with pytest.raises(ValueError) as error:
        audit.load_weekly_source(weekly, audit.load_team_map(team_map), games)

    message = str(error.value)
    assert "Weekly source BUF offense rows 0 differ from scheduled games 1" in message
    assert "Weekly source ATL defense rows 0 differ from scheduled games 1" in message
    assert "Weekly source has 1 REG team rows; expected 2 for 1 games" in message


def test_load_weekly_source_rejects_row_counts_that_differ_from_schedule(tmp_path: Path) -> None:
    weekly = tmp_path / "stats_team_week_2026.csv.gz"
    _write_weekly(
        weekly,
        [
            ["ATL", "BUF", 1, "REG", 30, 250, 20, 3, -20, 25, 110],
            ["BUF", "ATL", 1, "REG", 35, 300, 24, 2, -15, 20, 90],
        ],
    )
    team_map = tmp_path / "team-map.json"
    team_map.write_text(json.dumps({"ATL": "Falcons", "BUF": "Bills"}), encoding="utf-8")
    games = [
        {
            "phase": "REG",
            "week": 1,
            "away": "Falcons",
            "home": "Bills",
            "away_score": 21,
            "home_score": 28,
        },
        {
            "phase": "REG",
            "week": 2,
            "away": "Bills",
            "home": "Falcons",
            "away_score": 17,
            "home_score": 24,
        },
    ]

    with pytest.raises(ValueError) as error:
        audit.load_weekly_source(weekly, audit.load_team_map(team_map), games)

    message = str(error.value)
    assert "Weekly source ATL offense rows 1 differ from scheduled games 2" in message
    assert "Weekly source BUF defense rows 1 differ from scheduled games 2" in message
    assert "Weekly source has 2 REG team rows; expected 4 for 2 games" in message


def test_load_weekly_source_rejects_rows_beyond_scheduled_league_games(tmp_path: Path) -> None:
    weekly = tmp_path / "stats_team_week_2026.csv.gz"
    _write_weekly(
        weekly,
        [
            ["ATL", "BUF", 1, "REG", 30, 250, 20, 3, -20, 25, 110],
            ["BUF", "ATL", 1, "REG", 35, 300, 24, 2, -15, 20, 90],
            ["XXX", "XXX", 1, "REG", 1, 7, 1, 0, 0, 1, 4],
        ],
    )
    team_map = tmp_path / "team-map.json"
    team_map.write_text(json.dumps({"ATL": "Falcons", "BUF": "Bills"}), encoding="utf-8")
    games = [
        {
            "phase": "REG",
            "week": 1,
            "away": "Falcons",
            "home": "Bills",
            "away_score": 21,
            "home_score": 28,
        }
    ]

    with pytest.raises(ValueError, match="Weekly source has 3 REG team rows; expected 2 for 1 games"):
        audit.load_weekly_source(weekly, audit.load_team_map(team_map), games)


def test_load_weekly_source_rejects_rows_with_wrong_scheduled_opponents(
    tmp_path: Path,
) -> None:
    weekly = tmp_path / "stats_team_week_2026.csv.gz"
    _write_weekly(
        weekly,
        [
            ["ATL", "ARI", 1, "REG", 30, 250, 20, 3, -20, 25, 110],
            ["BUF", "MIA", 1, "REG", 35, 300, 24, 2, -15, 20, 90],
            ["ARI", "ATL", 1, "REG", 40, 400, 30, 1, -10, 22, 120],
            ["MIA", "BUF", 1, "REG", 45, 450, 35, 4, -40, 28, 140],
        ],
    )
    team_map = tmp_path / "team-map.json"
    team_map.write_text(
        json.dumps(
            {
                "ATL": "Falcons",
                "BUF": "Bills",
                "ARI": "Cardinals",
                "MIA": "Dolphins",
            }
        ),
        encoding="utf-8",
    )
    games = [
        {
            "phase": "REG",
            "week": 1,
            "away": "Falcons",
            "home": "Bills",
            "away_score": 21,
            "home_score": 28,
        },
        {
            "phase": "REG",
            "week": 1,
            "away": "Cardinals",
            "home": "Dolphins",
            "away_score": 17,
            "home_score": 24,
        },
    ]

    with pytest.raises(ValueError) as error:
        audit.load_weekly_source(weekly, audit.load_team_map(team_map), games)

    message = str(error.value)
    assert (
        "Weekly source ATL opponents {'ARI': 1} differ from scheduled opponents {'BUF': 1}"
        in message
    )
    assert (
        "Weekly source ARI opponents {'ATL': 1} differ from scheduled opponents {'MIA': 1}"
        in message
    )
    assert (
        "Weekly source BUF opponents {'MIA': 1} differ from scheduled opponents {'ATL': 1} "
        "(defense)" in message
    )


def test_load_weekly_source_rejects_rematch_rows_for_wrong_week(tmp_path: Path) -> None:
    weekly = tmp_path / "stats_team_week_2026.csv.gz"
    _write_weekly(
        weekly,
        [
            ["ATL", "BUF", 1, "REG", 30, 250, 20, 3, -20, 25, 110],
            ["BUF", "ATL", 1, "REG", 35, 300, 24, 2, -15, 20, 90],
            ["ATL", "BUF", 1, "REG", 31, 251, 21, 3, -20, 26, 111],
            ["BUF", "ATL", 1, "REG", 36, 301, 25, 2, -15, 21, 91],
        ],
    )
    team_map = tmp_path / "team-map.json"
    team_map.write_text(json.dumps({"ATL": "Falcons", "BUF": "Bills"}), encoding="utf-8")
    games = [
        {
            "phase": "REG",
            "week": 1,
            "away": "Falcons",
            "home": "Bills",
            "away_score": 21,
            "home_score": 28,
        },
        {
            "phase": "REG",
            "week": 2,
            "away": "Bills",
            "home": "Falcons",
            "away_score": 17,
            "home_score": 24,
        },
    ]

    with pytest.raises(ValueError) as error:
        audit.load_weekly_source(weekly, audit.load_team_map(team_map), games)

    assert (
        "Weekly source ATL matchups {('1', 'BUF'): 2} differ from scheduled matchups "
        "{('1', 'BUF'): 1, ('2', 'BUF'): 1} (offense)" in str(error.value)
    )


def test_load_weekly_source_requires_week_for_rows_and_schedule(tmp_path: Path) -> None:
    weekly = tmp_path / "stats_team_week_2026.csv.gz"
    _write_weekly(
        weekly,
        [
            ["ATL", "BUF", "", "REG", 30, 250, 20, 3, -20, 25, 110],
            ["BUF", "ATL", "", "REG", 35, 300, 24, 2, -15, 20, 90],
        ],
    )
    team_map = tmp_path / "team-map.json"
    team_map.write_text(json.dumps({"ATL": "Falcons", "BUF": "Bills"}), encoding="utf-8")
    games = [
        {
            "phase": "REG",
            "week": "",
            "away": "Falcons",
            "home": "Bills",
            "away_score": 21,
            "home_score": 28,
        }
    ]

    with pytest.raises(ValueError) as error:
        audit.load_weekly_source(weekly, audit.load_team_map(team_map), games)

    message = str(error.value)
    assert "Weekly source has 2 REG rows without a week" in message
    assert "Weekly source schedule game Falcons-Bills is missing a week" in message


def test_file_and_directory_identity_bind_bytes(tmp_path: Path) -> None:
    file_path = tmp_path / "input.json"
    file_path.write_text("{\"value\": 1}\n", encoding="utf-8")
    identity = audit.file_identity(file_path)

    assert identity["sha256"] == hashlib.sha256(file_path.read_bytes()).hexdigest()

    directory = tmp_path / "stats"
    directory.mkdir()
    (directory / "A.json").write_text("{}", encoding="utf-8")
    (directory / "B.json").write_text("{}", encoding="utf-8")
    first = audit.directory_identity(directory, "*.json")
    (directory / "B.json").write_text("{\"changed\": true}", encoding="utf-8")
    second = audit.directory_identity(directory, "*.json")
    third = audit.directory_identity(directory, "*.json")

    assert first["file_count"] == 2
    assert first["sha256"] != second["sha256"]
    assert third == second


def test_verify_manifest_inputs_reports_mismatches_and_missing_files(tmp_path: Path) -> None:
    stats = tmp_path / "stats"
    stats.mkdir()
    (stats / "A.json").write_text("{\"team\": \"A\"}", encoding="utf-8")
    (stats / "B.json").write_text("{\"team\": \"B\"}", encoding="utf-8")
    good_hash = hashlib.sha256((stats / "A.json").read_bytes()).hexdigest()
    manifest = {
        "input_hashes": {
            "normalized_stats/A.json": good_hash,
            "normalized_stats/B.json": "0" * 64,
            "normalized_stats/C.json": "1" * 64,
            "projection_code/other.py": "2" * 64,
        }
    }

    check = audit.verify_manifest_inputs(
        manifest,
        [{"prefix": "normalized_stats", "path": stats}],
    )

    assert check["checked"] == 3
    assert check["matched"] == 1
    assert [item["key"] for item in check["mismatches"]] == ["normalized_stats/B.json"]
    assert [item["key"] for item in check["missing"]] == ["normalized_stats/C.json"]
    assert check["uncovered_manifest_keys"] == ["projection_code/other.py"]
    assert check["all_checked_inputs_match"] is False


def test_verify_manifest_inputs_checks_projection_code_against_worktree(tmp_path: Path) -> None:
    source = tmp_path / "paydirt" / "nflverse_play_by_play.py"
    source.parent.mkdir(parents=True)
    source.write_text("VALUE = 1\n", encoding="utf-8")
    digest = hashlib.sha256(source.read_bytes()).hexdigest()
    manifest = {
        "input_hashes": {
            "projection_code/nflverse_play_by_play.py": digest,
            "projection_code/missing.py": "0" * 64,
        }
    }

    control = audit.verify_manifest_inputs(
        manifest,
        [],
        projection_code_root=tmp_path,
    )

    projection = control["projection_code"]
    assert projection["checked"] == 2
    assert projection["matched"] == 1
    assert [item["key"] for item in projection["missing"]] == [
        "projection_code/missing.py"
    ]
    assert projection["all_checked_match"] is False
    assert control["uncovered_manifest_keys"] == []
    assert control["all_manifest_checks_match"] is False

    source.write_text("VALUE = 2\n", encoding="utf-8")
    stale = audit.verify_manifest_inputs(
        {"input_hashes": {"projection_code/nflverse_play_by_play.py": digest}},
        [],
        projection_code_root=tmp_path,
    )
    detail = stale["projection_code"]["mismatches"][0]
    assert detail["key"] == "projection_code/nflverse_play_by_play.py"
    assert detail["declared_sha256"] == digest
    assert detail["actual_sha256"] == hashlib.sha256(source.read_bytes()).hexdigest()
    assert stale["projection_code"]["all_checked_match"] is False


def test_load_audit_config_resolves_defaults_and_rejects_unknown_profile(tmp_path: Path) -> None:
    season_dir = tmp_path / "seasons" / "2026"
    season_dir.mkdir(parents=True)
    stats_dir = tmp_path / "normalized"
    _write_normalized_team(stats_dir, "Alpha", rush_att=1, rush_yds=4, pass_att=1, pass_yds=7)
    team_map = tmp_path / "team-map.json"
    team_map.write_text(json.dumps({"ALP": "Alpha"}), encoding="utf-8")
    schedule = tmp_path / "config" / "season-schedules" / "2026.json"
    schedule.parent.mkdir(parents=True)
    _write_schedule(schedule, [{"phase": "REG", "away": "Alpha", "home": "Alpha", "away_score": 0, "home_score": 0}])
    html_dir = tmp_path / "html"
    html_dir.mkdir()
    manifest = season_dir / "generation-manifest.json"
    manifest.write_text(json.dumps({"input_hashes": {}}), encoding="utf-8")
    config_path = tmp_path / "audit-config.json"
    config_path.write_text(
        json.dumps(
            {
                "schema_version": 1,
                "seasons": {
                    "2026": {
                        "team_map": "team-map.json",
                        "source": {"kind": "normalized_stats", "stats_dir": "normalized"},
                        "profile": {"kind": "pfr_pbp", "html_dir": "html"},
                    }
                },
            }
        ),
        encoding="utf-8",
    )

    config = audit.load_audit_config(config_path, root=tmp_path)
    season = config["seasons"]["2026"]
    assert season["charts_dir"] == season_dir
    assert season["schedule"] == schedule
    assert season["manifest"] == manifest
    assert season["profile"]["classification_seed"] == 8306

    invalid = tmp_path / "invalid-config.json"
    invalid.write_text(
        json.dumps(
            {
                "schema_version": 1,
                "seasons": {
                    "2026": {
                        "team_map": "team-map.json",
                        "source": {"kind": "normalized_stats", "stats_dir": "normalized"},
                        "profile": {"kind": "unknown", "path": "nope"},
                    }
                },
            }
        ),
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="profile kind"):
        audit.load_audit_config(invalid, root=tmp_path)


def test_opponent_adjusted_profiles_fit_all_categories_from_pbp() -> None:
    team_map = dict(zip(ABBREVIATIONS, TEAMS))
    offense = {abbreviation: index - 3 for index, abbreviation in enumerate(ABBREVIATIONS)}
    defense = {abbreviation: 3 - index for index, abbreviation in enumerate(ABBREVIATIONS)}
    games = []
    plays: list[EmpiricalPlay] = []
    number = 0
    for away in ABBREVIATIONS:
        for home in ABBREVIATIONS:
            if away == home:
                continue
            games.append(
                {
                    "phase": "REG",
                    "away": team_map[away],
                    "home": team_map[home],
                    "away_score": 21 + offense[away] + defense[home],
                    "home_score": 21 + offense[home] + defense[away],
                }
            )
            for team, opponent in ((away, home), (home, away)):
                for chart, baseline in (("line_plunge", 4), ("short_pass", 7)):
                    for _ in range(2):
                        number += 1
                        yards = baseline + offense[team] + defense[opponent]
                        plays.append(
                            _empirical_play(
                                team,
                                opponent,
                                chart,
                                str(yards),
                                number,
                                game_id=f"{away}-{home}",
                            )
                        )
                number += 1
                plays.append(
                    _empirical_play(team, opponent, "qb_time", "-5", number, game_id=f"{away}-{home}")
                )

    profiles, diagnostics = audit.opponent_adjusted_profiles(
        plays,
        team_map,
        games,
        shrinkage=0.0,
    )

    assert set(profiles) == set(TEAMS)
    for team in TEAMS:
        assert set(profiles[team]) == {spec.metric for spec in audit.CATEGORIES.values()}

    strongest = TEAMS[-1]
    weakest = TEAMS[0]
    assert profiles[strongest]["rush_off_ypa"] > profiles[weakest]["rush_off_ypa"]
    assert profiles[weakest]["rush_def_ypa"] > profiles[strongest]["rush_def_ypa"]
    assert profiles[strongest]["points_off_pg"] > profiles[weakest]["points_off_pg"]
    assert profiles[weakest]["points_def_pg"] > profiles[strongest]["points_def_pg"]
    assert diagnostics["observations"]["rushing"] == len(ABBREVIATIONS) * (len(ABBREVIATIONS) - 1) * 2 * 2
    assert diagnostics["observations"]["passing"] == len(ABBREVIATIONS) * (len(ABBREVIATIONS) - 1) * 2 * 2
    assert diagnostics["shrinkage"] == 0.0


def test_build_receipt_contains_provenance_and_advisory_method() -> None:
    profile_metrics = {
        team: {spec.metric: float(13 - index) for spec in audit.CATEGORIES.values()}
        for index, team in enumerate(TEAMS, start=1)
    }
    repetitions = [
        {team: _rush_totals(float(index)) for index, team in enumerate(TEAMS, start=1)},
        {team: _rush_totals(float(index)) for index, team in enumerate(TEAMS, start=1)},
    ]
    season_input = audit.SeasonReceiptInput(
        season="2026",
        games=tuple(
            {"phase": "REG", "away": TEAMS[0], "home": TEAMS[index], "away_score": 21, "home_score": 28}
            for index in range(1, 12)
        ),
        charts_dir=Path("seasons/2026"),
        chart_fingerprint="chart-fingerprint",
        schedule_identity={"path": "schedule.json", "sha256": "schedule-hash"},
        source_mode="normalized_stats",
        source_identity={"stats_dir": {"path": "stats", "sha256": "stats-hash"}},
        source_totals={team: _rush_totals(float(index)) for index, team in enumerate(TEAMS, start=1)},
        rep_totals=repetitions,
        profile_identity={"play_by_play": {"path": "pbp", "sha256": "pbp-hash"}},
        profile_values=profile_metrics,
        profile_diagnostics={"shrinkage": 24.0, "observations": {"rushing": 10}},
        manifest_identity={"path": "manifest.json", "sha256": "manifest-hash"},
        manifest_check={"checked": 2, "matched": 2, "mismatches": [], "missing": []},
    )
    season_receipt = audit.build_season_receipt(season_input)
    receipt = audit.build_receipt(
        seasons={"2026": season_receipt},
        repetitions=2,
        seed=8306,
        engine_fingerprint="engine-fingerprint",
        git_head="abc123",
        generated_at="2026-12-23T00:00:00+00:00",
        config_sha256="config-hash",
    )

    assert receipt["audit"] == "season-ranking-qa-receipt"
    assert receipt["engine_fingerprint"] == "engine-fingerprint"
    assert receipt["git_head"] == "abc123"
    assert receipt["config_sha256"] == "config-hash"
    assert receipt["advisory_only"] is True
    assert receipt["thresholds_encoded"] is False
    assert receipt["method"]["thresholds_encoded"] is False
    assert receipt["method"]["repetitions"] == 2
    assert set(receipt["method"]["metrics"]) == set(audit.CATEGORIES)
    assert set(receipt["seasons"]["2026"]["categories"]) == set(audit.CATEGORIES)
    for category in audit.CATEGORIES:
        entry = receipt["seasons"]["2026"]["categories"][category]
        assert "raw_source_vs_simulated" in entry["comparisons"]
        assert "opponent_adjusted_profile_vs_simulated" in entry["comparisons"]
        assert "per_repetition" in entry["comparisons"]["raw_source_vs_simulated"]
        assert "per_repetition" in entry["comparisons"]["opponent_adjusted_profile_vs_simulated"]
        assert "spread" in entry
        assert "simulated_per_repetition" in entry["spread"]
    assert receipt["seasons"]["2026"]["categories"]["rushing_offense"]["metric"] == "rush_off_ypa"
    assert receipt["seasons"]["2026"]["categories"]["total_offense"]["metric"] == "total_off_ypp"
    volume = receipt["seasons"]["2026"]["volume_diagnostics"]
    assert volume["diagnostic_class"] == "volume_pace_inclusive_diagnostic"
    assert volume["pace_inclusive"] is True
    assert volume["primary_ranking"] == "categories"
    assert "source attempts/plays per game" in volume["profile_basis"]
    assert set(volume["metrics"]) == set(audit.VOLUME_DIAGNOSTICS)
    assert set(receipt["method"]["volume_diagnostics"]) == set(audit.VOLUME_DIAGNOSTICS)
    for name, entry in volume["metrics"].items():
        assert entry["diagnostic_class"] == "volume_pace_inclusive_diagnostic"
        assert entry["primary_ranking"] is False
        assert entry["primary_category"] in audit.CATEGORIES
        assert entry["primary_metric"] in {spec.metric for spec in audit.CATEGORIES.values()}
        assert "raw_source_vs_simulated" in entry["comparisons"]
        assert "opponent_adjusted_profile_vs_simulated" in entry["comparisons"]
        assert "spread" in entry
        assert {row["team"] for row in entry["teams"]} == set(TEAMS)
        assert audit.VOLUME_DIAGNOSTICS[name].metric in audit.metrics_from_totals(_totals())
    rushing_volume = {
        row["team"]: row
        for row in volume["metrics"]["rushing_offense_yards_per_game"]["teams"]
    }
    assert rushing_volume[TEAMS[0]]["opponent_adjusted_profile"]["value"] == pytest.approx(
        12 * 100 / 17
    )
    assert volume["metrics"]["rushing_offense_yards_per_game"]["profile_basis"] == (
        "primary opponent-adjusted rate projected onto source attempts/plays per game"
    )
    assert volume["metrics"]["scoring_offense_points_per_game"]["profile_basis"] == (
        "opponent-adjusted points-per-game profile"
    )
    assert not _all_keys(receipt) & {"passed", "pass", "failed", "fail", "gate", "status"}


def test_load_profile_plays_rejects_unknown_kind() -> None:
    with pytest.raises(ValueError, match="profile kind"):
        audit.load_profile_plays({"kind": "unknown"})


def test_typed_fumble_reviews_do_not_require_external_evidence_files(tmp_path: Path) -> None:
    reviews_path = tmp_path / "loss-reviews.json"
    reviews_path.write_text(
        json.dumps(
            [
                {
                    "evidence_file": "../missing/evidence.pdf",
                    "evidence_page": 1,
                    "evidence_sha256": "a" * 64,
                    "fumbling_player_id": "00-0000000",
                    "fumbling_team": "ALP",
                    "lost": True,
                    "ordinal": 1,
                    "raw_play_sha256": "b" * 64,
                }
            ]
        ),
        encoding="utf-8",
    )

    reviews = audit._load_typed_fumble_reviews(reviews_path)

    assert len(reviews) == 1
    assert isinstance(reviews[0], FumbleLossReview)
    assert reviews[0].lost is True


def test_load_audit_config_resolves_fumble_review_verification(tmp_path: Path) -> None:
    season_dir = tmp_path / "seasons" / "2026"
    season_dir.mkdir(parents=True)
    stats_dir = tmp_path / "normalized"
    _write_normalized_team(stats_dir, "Alpha", rush_att=1, rush_yds=4, pass_att=1, pass_yds=7)
    team_map = tmp_path / "team-map.json"
    team_map.write_text(json.dumps({"ALP": "Alpha"}), encoding="utf-8")
    schedule = tmp_path / "config" / "season-schedules" / "2026.json"
    schedule.parent.mkdir(parents=True)
    _write_schedule(
        schedule,
        [{"phase": "REG", "away": "Alpha", "home": "Alpha", "away_score": 0, "home_score": 0}],
    )
    pbp = tmp_path / "pbp.csv"
    pbp.write_text("", encoding="utf-8")
    reviews = tmp_path / "bad-reviews.json"
    reviews.write_text("[]", encoding="utf-8")
    config_path = tmp_path / "audit-config.json"
    config_path.write_text(
        json.dumps(
            {
                "schema_version": 1,
                "seasons": {
                    "2026": {
                        "team_map": "team-map.json",
                        "source": {"kind": "normalized_stats", "stats_dir": "normalized"},
                        "profile": {
                            "kind": "nflverse_pbp",
                            "path": "pbp.csv",
                            "fumble_reviews": "bad-reviews.json",
                            "fumble_reviews_verification": "typed",
                        },
                    }
                },
            }
        ),
        encoding="utf-8",
    )

    config = audit.load_audit_config(config_path, root=tmp_path)

    assert config["seasons"]["2026"]["profile"]["fumble_reviews_verification"] == "typed"
    assert config["seasons"]["2026"]["profile"]["fumble_reviews"] == reviews


def test_aggregate_helper_sums_team_totals() -> None:
    first = {team: _rush_totals(4.0) for team in TEAMS}
    second = {team: _rush_totals(5.0) for team in TEAMS}

    aggregated = _aggregate([first, second])

    assert aggregated[TEAMS[0]].off_rush_att == 200
    assert aggregated[TEAMS[0]].off_rush_yds == 900
    assert audit.metrics_from_totals(aggregated[TEAMS[0]])["rush_off_ypa"] == pytest.approx(4.5)
