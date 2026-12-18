"""RULE-281: pre-1990 out-of-bounds plays stop the clock throughout the game."""

import shutil
from pathlib import Path
from unittest.mock import Mock, patch

import pytest

from paydirt.chart_loader import load_team_chart
from paydirt.game_engine import PaydirtGameEngine
from paydirt.game_state import PlayOutcome
from paydirt.play_resolver import (
    DefenseType,
    PenaltyChoice,
    PenaltyOption,
    PlayResult,
    PlayType,
    ResultType,
)
from paydirt.season_rules import load_season_rules, scaffold_season_rules
from tests.game_fixtures import make_sample_game


def _write_season_yaml(root: Path, year: int, extra: str = "") -> Path:
    season_dir = root / str(year)
    season_dir.mkdir(parents=True, exist_ok=True)
    (season_dir / f"{year}.yaml").write_text(
        f"season: {year}\n"
        "two_point_conversion: false\n"
        "overtime:\n"
        "  enabled: true\n"
        "  format: sudden_death\n"
        "  period_length_minutes: 15\n"
        "  max_periods_regular: 1\n"
        "  max_periods_playoff: 0\n"
        "  can_end_in_tie_regular: true\n"
        "  can_end_in_tie_playoff: false\n"
        "  coin_toss_winner_receives: true\n"
        + extra,
        encoding="utf-8",
    )
    return season_dir


def _season_game(season: int, override: bool | None = None):
    game = make_sample_game()
    game.season_rules.season = season
    if override is not None:
        game.season_rules.out_of_bounds_stops_clock = override
    return game


def _run_result(
    season: int,
    result: PlayResult,
    *,
    quarter: int = 1,
    seconds: float = 600,
    home: bool = True,
    flow: str = "procedure",
    options: dict | None = None,
):
    game = _season_game(season)
    state = game.state
    state.is_home_possession = home
    state.quarter = quarter
    state.time_remaining = seconds / 60
    state.two_minute_warning_called = True
    state.ball_position = 35
    state.down = 2
    state.yards_to_go = 10
    state.home_score = 14
    state.away_score = 7
    choice = PenaltyChoice(result)
    with patch("paydirt.game_engine.resolve_play", return_value=result), patch(
        "paydirt.game_engine.resolve_play_with_penalties", return_value=choice,
    ), patch("paydirt.game_engine.random.uniform", return_value=29):
        run = (
            game.run_play if flow == "direct"
            else game.run_play_with_penalty_procedure
        )
        outcome = run(PlayType.SHORT_PASS, DefenseType.STANDARD, **(options or {}))
    return game, outcome


def test_season_rule_derives_oob_clock_from_year(tmp_path: Path) -> None:
    for year, expected in ((1989, True), (1990, False), (2026, False)):
        rules = load_season_rules(_write_season_yaml(tmp_path, year))
        assert rules.out_of_bounds_clock_stops_all_game() is expected
        assert rules.to_dict()["out_of_bounds_stops_clock"] is expected


def test_season_yaml_override_controls_oob_clock(tmp_path: Path) -> None:
    rules = load_season_rules(_write_season_yaml(
        tmp_path, 1989, "out_of_bounds_stops_clock: false\n",
    ))
    assert rules.out_of_bounds_clock_stops_all_game() is False
    assert rules.to_dict()["out_of_bounds_stops_clock"] is False

    rules = load_season_rules(_write_season_yaml(
        tmp_path, 2026, "out_of_bounds_stops_clock: true\n",
    ))
    assert rules.out_of_bounds_clock_stops_all_game() is True
    assert rules.to_dict()["out_of_bounds_stops_clock"] is True


def test_invalid_oob_clock_override_rejected(tmp_path: Path) -> None:
    season_dir = _write_season_yaml(
        tmp_path, 2026, 'out_of_bounds_stops_clock: "false"\n',
    )
    with pytest.raises(ValueError, match="out_of_bounds_stops_clock"):
        load_season_rules(season_dir)


def test_scaffold_emits_derived_oob_clock_rule() -> None:
    assert "out_of_bounds_stops_clock: true" in scaffold_season_rules(1989)
    assert "out_of_bounds_stops_clock: false" in scaffold_season_rules(1990)


@pytest.mark.parametrize("season,quarter,minutes,expected_elapsed", [
    (1989, 1, 10.0, 10), (1989, 2, 8.0, 10), (1989, 3, 10.0, 10),
    (1989, 4, 6.0, 10), (1989, 2, 2 + 1 / 60, 10), (1989, 4, 5 + 1 / 60, 10),
    (1989, 5, 15.0, 10),
    (1990, 1, 10.0, 30), (1990, 2, 8.0, 30), (1990, 3, 10.0, 30),
    (1990, 4, 6.0, 30), (1990, 2, 2 + 1 / 60, 30), (1990, 4, 5 + 1 / 60, 30),
    (1990, 5, 15.0, 30),
    (1989, 2, 2.0, 10), (1989, 2, 119 / 60, 10),
    (1989, 4, 5.0, 10), (1989, 4, 4 + 59 / 60, 10),
    (1990, 2, 2.0, 10), (1990, 2, 119 / 60, 10),
    (1990, 4, 5.0, 10), (1990, 4, 4 + 59 / 60, 10),
])
def test_use_time_oob_season_and_boundary(
    season: int, quarter: int, minutes: float, expected_elapsed: float,
) -> None:
    game = _season_game(season)
    game.state.quarter = quarter
    game.state.is_overtime = quarter == 5
    game.state.time_remaining = minutes
    game.state.two_minute_warning_called = True

    game._use_time(30, out_of_bounds=True)

    elapsed = (minutes - game.state.time_remaining) * 60
    assert elapsed == pytest.approx(expected_elapsed)


@pytest.mark.parametrize("season,override,expected_elapsed", [
    (1989, False, 30), (2026, True, 10),
])
def test_explicit_oob_override_changes_engine_timing(
    season: int, override: bool, expected_elapsed: float,
) -> None:
    game = _season_game(season, override)
    game.state.quarter = 1
    game.state.time_remaining = 10.0
    game.state.two_minute_warning_called = True

    game._use_time(30, out_of_bounds=True)

    assert (10.0 - game.state.time_remaining) * 60 == pytest.approx(expected_elapsed)


@pytest.mark.parametrize("season", [1989, 1990])
def test_in_bounds_control_is_not_shortened(season: int) -> None:
    game = _season_game(season)
    game.state.quarter = 1
    game.state.time_remaining = 10.0

    game._use_time(30, out_of_bounds=False)

    assert (10.0 - game.state.time_remaining) * 60 == pytest.approx(30)


@pytest.mark.parametrize("flow", ["direct", "procedure"])
@pytest.mark.parametrize("home", [False, True])
def test_natural_oob_full_play_uses_season_timing(flow: str, home: bool) -> None:
    cases = [
        (1989, 1, 600, 10), (1989, 4, 390, 10),
        (1990, 1, 600, 29), (1990, 2, 150, 29), (1990, 2, 120, 10),
        (1990, 4, 300, 10),
    ]
    for season, quarter, seconds, expected_elapsed in cases:
        result = PlayResult(
            ResultType.YARDS, yards=12, out_of_bounds=True, raw_result="12*",
        )
        game, outcome = _run_result(
            season, result, quarter=quarter, seconds=seconds,
            home=home, flow=flow,
        )
        elapsed = (seconds - game.state.time_remaining * 60)
        assert elapsed == pytest.approx(expected_elapsed), (season, quarter, flow, home)
        assert outcome.clock_trace is not None
        assert outcome.clock_trace.requested_seconds == pytest.approx(29)
        assert outcome.clock_trace.charged_seconds == pytest.approx(expected_elapsed)


@pytest.mark.parametrize("flow", ["direct", "procedure"])
def test_oob_and_in_bounds_designations_respect_season_rule(flow: str) -> None:
    natural_oob = PlayResult(
        ResultType.YARDS, yards=12, out_of_bounds=True, raw_result="12*",
    )
    game, outcome = _run_result(
        1989, natural_oob, flow=flow, options={"in_bounds_designation": True},
    )
    assert outcome.yards_gained == 7
    assert (600 - game.state.time_remaining * 60) == pytest.approx(29)

    ordinary_gain = PlayResult(ResultType.YARDS, yards=8, raw_result="8")
    game, outcome = _run_result(
        1989, ordinary_gain, flow=flow, options={"out_of_bounds_designation": True},
    )
    assert outcome.yards_gained == 3
    assert (600 - game.state.time_remaining * 60) == pytest.approx(10)

    final_window_oob = PlayResult(
        ResultType.YARDS, yards=12, out_of_bounds=True, raw_result="12*",
    )
    game, outcome = _run_result(
        1990, final_window_oob, quarter=4, seconds=300,
        flow=flow, options={"in_bounds_designation": True},
    )
    assert outcome.yards_gained == 7
    assert (300 - game.state.time_remaining * 60) == pytest.approx(29)


@pytest.mark.parametrize("season", [1989, 1990])
@pytest.mark.parametrize("accept_play", [False, True])
def test_flagged_oob_uses_action_time_not_season_window(
    monkeypatch: pytest.MonkeyPatch, season: int, accept_play: bool,
) -> None:
    game = _season_game(season)
    game.state.quarter, game.state.time_remaining = 1, 600 / 60
    game.state.two_minute_warning_called = True
    game.state.ball_position = 35
    result = PlayResult(ResultType.YARDS, yards=9, out_of_bounds=True)
    choice = PenaltyChoice(
        result, penalty_options=[PenaltyOption("DEF", "DEF 15", 15, "Foul")],
    )
    monkeypatch.setattr(
        "paydirt.game_engine.resolve_play_with_penalties", lambda *args: choice,
    )
    timing = Mock(return_value=44)
    monkeypatch.setattr("paydirt.game_engine.random.uniform", timing)

    outcome = game.run_play_with_penalty_procedure(
        PlayType.SHORT_PASS, DefenseType.STANDARD,
    )
    game.apply_penalty_decision(outcome, accept_play=accept_play)

    assert (600 - game.state.time_remaining * 60) == pytest.approx(5)
    timing.assert_not_called()


@pytest.mark.parametrize("season", [1989, 1990])
@pytest.mark.parametrize("kind,options,expected_elapsed", [
    (ResultType.FUMBLE, {}, 29),
    (ResultType.SACK, {}, 29),
    (ResultType.INCOMPLETE, {"out_of_bounds_designation": True}, 5),
])
def test_fumbles_sacks_and_incompletions_keep_their_own_timing(
    season: int, kind: ResultType, options: dict, expected_elapsed: float,
) -> None:
    kwargs = {"out_of_bounds": True}
    if kind == ResultType.FUMBLE:
        kwargs.update(fumble_resolved=True, fumble_recovered=True)
    result = PlayResult(kind, yards=2 if kind == ResultType.FUMBLE else -1, **kwargs)

    game, _ = _run_result(season, result, options=options)

    assert (600 - game.state.time_remaining * 60) == pytest.approx(expected_elapsed)


def test_natural_oob_timeout_consistency_by_season() -> None:
    result = PlayResult(
        ResultType.YARDS, yards=12, out_of_bounds=True, raw_result="12*",
    )
    game, outcome = _run_result(1989, result, options={"call_timeout": True})
    assert outcome.timeout_used is False
    assert game.state.home_timeouts == 3
    assert (600 - game.state.time_remaining * 60) == pytest.approx(10)

    result = PlayResult(
        ResultType.YARDS, yards=12, out_of_bounds=True, raw_result="12*",
    )
    game, outcome = _run_result(1990, result, options={"call_timeout": True})
    assert outcome.timeout_used is True
    assert game.state.home_timeouts == 2
    assert (600 - game.state.time_remaining * 60) == pytest.approx(10, abs=.05)


def test_natural_oob_spike_consistency_by_season() -> None:
    result = PlayResult(
        ResultType.YARDS, yards=12, out_of_bounds=True, raw_result="12*",
    )
    game, outcome = _run_result(1989, result, options={"call_spike": True})
    assert outcome.spike_used is False
    assert (600 - game.state.time_remaining * 60) == pytest.approx(10)

    result = PlayResult(
        ResultType.YARDS, yards=12, out_of_bounds=True, raw_result="12*",
    )
    game, outcome = _run_result(1990, result, options={"call_spike": True})
    assert outcome.spike_used is True
    assert (600 - game.state.time_remaining * 60) == pytest.approx(20, abs=.05)


@pytest.mark.parametrize("season,expected,message", [
    (1989, False, "[Timeout SKIPPED - play went out of bounds, clock already at 10 sec]"),
    (1990, True, ""),
])
def test_timeout_check_without_clock_trace_uses_current_state(
    season: int, expected: bool, message: str,
) -> None:
    game = _season_game(season)
    game.state.quarter = 1
    game.state.time_remaining = 10.0
    outcome = PlayOutcome(
        play_type=PlayType.SHORT_PASS,
        defense_type=DefenseType.STANDARD,
        result=PlayResult(
            ResultType.YARDS, yards=12, out_of_bounds=True, raw_result="12*",
        ),
    )

    assert game._should_apply_timeout_after_play(outcome, 29, 1) == (
        expected, message,
    )


@pytest.mark.parametrize("home_season,away_season,expected_elapsed", [
    (1989, 1990, 10), (1990, 1989, 30),
])
def test_cross_season_uses_home_team_oob_rule(
    tmp_path: Path, home_season: int, away_season: int, expected_elapsed: float,
) -> None:
    public = Path(__file__).resolve().parents[1] / "seasons" / "2026"
    home_dir = _write_season_yaml(tmp_path, home_season)
    away_dir = _write_season_yaml(tmp_path, away_season)
    shutil.copytree(public / "Thunderhawks", home_dir / "Thunderhawks")
    shutil.copytree(public / "Ironclads", away_dir / "Ironclads")
    home = load_team_chart(str(home_dir / "Thunderhawks"))
    away = load_team_chart(str(away_dir / "Ironclads"))
    game = PaydirtGameEngine(home, away)
    game.state.quarter = 1
    game.state.time_remaining = 10.0
    game.state.two_minute_warning_called = True

    game._use_time(30, out_of_bounds=True)

    assert game.season_rules.season == home_season
    assert (10.0 - game.state.time_remaining) * 60 == pytest.approx(expected_elapsed)
