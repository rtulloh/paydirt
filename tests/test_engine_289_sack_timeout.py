"""Engine-289: timeout decisions treat sacks and fumbles like clock timing."""

from types import SimpleNamespace
from unittest.mock import patch

import pytest

from paydirt.game_state import PlayOutcome
from paydirt.play_resolver import DefenseType, PlayResult, PlayType, ResultType
from tests.game_fixtures import make_sample_game


def _game(*, seconds: float = 42, home_offense: bool = True):
    game = make_sample_game()
    state = game.state
    state.is_home_possession = home_offense
    state.quarter = 4
    state.time_remaining = seconds / 60
    state.down = 3
    state.yards_to_go = 8
    state.ball_position = 55
    state.home_timeouts = 3
    state.away_timeouts = 3
    state.two_minute_warning_called = True
    return game


def _run_with_result(game, result: PlayResult, *, uniform: float = 29):
    choice = SimpleNamespace(penalty_options=[], offsetting=False, play_result=result)
    with patch("paydirt.game_engine.resolve_play_with_penalties", return_value=choice), patch(
        "paydirt.game_engine.random.uniform", return_value=uniform,
    ):
        return game.run_play_with_penalty_procedure(
            PlayType.SHORT_PASS, DefenseType.STANDARD, call_timeout=True,
        )


def _sack_result() -> PlayResult:
    return PlayResult(
        ResultType.SACK, yards=0, out_of_bounds=True, raw_result="QT",
        description="QT: SACKED for no gain!",
    )


@pytest.mark.parametrize("home_offense", [False, True])
def test_sack_with_oob_marker_still_applies_requested_timeout(
    home_offense: bool,
) -> None:
    game = _game(home_offense=home_offense)

    outcome = _run_with_result(game, _sack_result())

    assert outcome.timeout_used is True
    if home_offense:
        assert (game.state.home_timeouts, game.state.away_timeouts) == (2, 3)
    else:
        assert (game.state.home_timeouts, game.state.away_timeouts) == (3, 2)
    assert game.state.time_remaining == pytest.approx(42 / 60 - 0.167, abs=1e-6)
    assert outcome.result.out_of_bounds is True
    assert game._should_apply_timeout_after_play(outcome, 29, 4) == (True, "")


def test_short_sack_timeout_skips_for_no_time_saved() -> None:
    game = _game(seconds=12)

    outcome = _run_with_result(game, _sack_result(), uniform=10)

    assert outcome.timeout_used is False
    assert (game.state.home_timeouts, game.state.away_timeouts) == (3, 3)
    assert game.state.time_remaining == pytest.approx(2 / 60, abs=1e-6)
    assert game._should_apply_timeout_after_play(outcome, 10, 4) == (
        False, "[Timeout SKIPPED - no time would be saved]",
    )


@pytest.mark.parametrize("turnover,expected", [
    (True, (False, "[Timeout SKIPPED - change of possession already stopped the clock]")),
    (False, (True, "")),
])
def test_fumble_with_oob_marker_uses_turnover_semantics(
    turnover: bool, expected: tuple[bool, str],
) -> None:
    game = _game()
    outcome = PlayOutcome(
        play_type=PlayType.SHORT_PASS,
        defense_type=DefenseType.STANDARD,
        result=PlayResult(
            ResultType.FUMBLE, yards=0, out_of_bounds=True, raw_result="F*",
        ),
        turnover=turnover,
    )

    assert game._should_apply_timeout_after_play(outcome, 29, 4) == expected


@pytest.mark.parametrize("result_type,oob,expected_timeout,expected_minutes,expected_skip", [
    (ResultType.YARDS, False, True, 42 / 60 - 0.167, ""),
    (ResultType.YARDS, True, False, 32 / 60,
     "[Timeout SKIPPED - play went out of bounds, clock already at 10 sec]"),
    (ResultType.INCOMPLETE, False, False, 37 / 60,
     "[Timeout SKIPPED - play was incomplete, clock already stopped]"),
])
def test_incomplete_and_ordinary_oob_controls_unchanged(
    result_type: ResultType, oob: bool, expected_timeout: bool,
    expected_minutes: float, expected_skip: str,
) -> None:
    game = _game()
    result = PlayResult(
        result_type, yards=5 if result_type == ResultType.YARDS else 0,
        out_of_bounds=oob, raw_result="5*" if oob else "5",
    )

    outcome = _run_with_result(game, result, uniform=29)

    assert outcome.timeout_used is expected_timeout
    expected_timeouts = (2, 3) if expected_timeout else (3, 3)
    assert (game.state.home_timeouts, game.state.away_timeouts) == expected_timeouts
    assert game.state.time_remaining == pytest.approx(expected_minutes, abs=1e-6)
    play_seconds = 5 if result_type == ResultType.INCOMPLETE else 29
    assert game._should_apply_timeout_after_play(outcome, play_seconds, 4) == (
        expected_timeout, expected_skip,
    )
