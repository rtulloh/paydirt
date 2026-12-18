"""AI-291: tied late Q4 uses hurry-up and timeouts to chase a regulation win."""

import random
from types import SimpleNamespace
from unittest.mock import patch

import pytest

from paydirt.computer_ai import create_computer_ai
from paydirt.play_resolver import DefenseType, PlayResult, PlayType, ResultType
from tests.game_fixtures import make_sample_game


def _tied_q4_state(
    *,
    home_cpu: bool,
    seconds: float = 90,
    timeouts: int = 3,
    position: int = 52,
):
    game = make_sample_game()
    ai = create_computer_ai("medium", game, cpu_is_home=home_cpu)
    state = game.state
    state.is_home_possession = home_cpu
    state.quarter = 4
    state.is_overtime = False
    state.home_score = state.away_score = 14
    state.time_remaining = seconds / 60
    state.down = 1
    state.yards_to_go = 10
    state.ball_position = position
    state.home_timeouts = timeouts if home_cpu else 3
    state.away_timeouts = timeouts if not home_cpu else 3
    state.two_minute_warning_called = True
    return game, ai


@pytest.mark.parametrize("difficulty", ["easy", "medium", "hard"])
@pytest.mark.parametrize("home_cpu", [False, True])
def test_tied_q4_requests_timeout_and_uses_hurry_up(
    difficulty: str, home_cpu: bool,
) -> None:
    game, _ = _tied_q4_state(home_cpu=home_cpu)
    ai = create_computer_ai(difficulty, game, cpu_is_home=home_cpu)
    ai._offense_rng = random.Random(8306)
    ai.ai_behavior.strategic.oob_designation_aggression = 1.0

    assert ai._needs_hurry_up(game, 1.5, 4, 0)
    assert ai.should_call_timeout_on_offense(game) is True
    assert ai._hurry_up_flags(game, PlayType.SHORT_PASS, 1.5, 4, 0) == (True, True)

    _play, use_oob, no_huddle, *_ = ai.select_offense_with_clock_management(game)
    assert no_huddle is True
    assert use_oob is False or ai._sideline_eligible(_play)


@pytest.mark.parametrize("home_cpu", [False, True])
def test_tied_q4_timeout_follows_a_real_in_bounds_play(home_cpu: bool) -> None:
    game, ai = _tied_q4_state(home_cpu=home_cpu)
    result = PlayResult(ResultType.YARDS, yards=5, raw_result="5")
    choice = SimpleNamespace(penalty_options=[], offsetting=False, play_result=result)

    call_timeout = ai.should_call_timeout_on_offense(game)
    with patch("paydirt.game_engine.resolve_play_with_penalties", return_value=choice), patch(
        "paydirt.game_engine.random.uniform", return_value=35,
    ):
        outcome = game.run_play_with_penalty_procedure(
            PlayType.SHORT_PASS, DefenseType.STANDARD, call_timeout=call_timeout,
        )

    assert outcome.timeout_used is True
    if home_cpu:
        assert game.state.home_timeouts == 2
        assert game.state.away_timeouts == 3
    else:
        assert game.state.home_timeouts == 3
        assert game.state.away_timeouts == 2
    assert game.state.time_remaining == pytest.approx(1.5 - 0.167, abs=1e-6)


@pytest.mark.parametrize("seconds", [121, 180])
def test_tied_q4_outside_final_two_minutes_stays_ordinary(seconds: float) -> None:
    game, ai = _tied_q4_state(home_cpu=True, seconds=seconds)

    assert not ai._needs_hurry_up(game, seconds / 60, 4, 0)
    assert ai.should_call_timeout_on_offense(game) is False


@pytest.mark.parametrize("home_cpu", [False, True])
def test_tied_without_timeouts_does_not_request_one(home_cpu: bool) -> None:
    game, ai = _tied_q4_state(home_cpu=home_cpu, seconds=20, timeouts=0)
    game.state.down = 4

    assert ai.should_call_timeout_on_offense(game) is False

    result = PlayResult(ResultType.YARDS, yards=5, raw_result="5")
    choice = SimpleNamespace(penalty_options=[], offsetting=False, play_result=result)
    with patch("paydirt.game_engine.resolve_play_with_penalties", return_value=choice), patch(
        "paydirt.game_engine.random.uniform", return_value=35,
    ):
        game.run_play_with_penalty_procedure(PlayType.SHORT_PASS, DefenseType.STANDARD)

    assert game.state.time_remaining == 0
    assert game.needs_overtime() is True


@pytest.mark.parametrize("home_cpu", [False, True])
def test_tied_overtime_does_not_request_regulation_timeout(home_cpu: bool) -> None:
    game, ai = _tied_q4_state(home_cpu=home_cpu)
    game.state.quarter = 5
    game.state.is_overtime = True

    assert ai.should_call_timeout_on_offense(game) is False
    assert ai._needs_hurry_up(game, 1.5, 4, 0) is False


@pytest.mark.parametrize("score_diff,expected", [(-7, True), (7, False)])
def test_tied_change_leaves_trailing_and_leading_timeouts_unchanged(
    score_diff: int, expected: bool,
) -> None:
    game, ai = _tied_q4_state(home_cpu=True)
    if score_diff < 0:
        game.state.home_score, game.state.away_score = 14, 21
    else:
        game.state.home_score, game.state.away_score = 21, 14

    assert ai.should_call_timeout_on_offense(game) is expected
