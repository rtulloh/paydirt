"""Pending scrimmage previews must match real enforcement, without moving state."""

from copy import deepcopy
from unittest.mock import patch

import pytest

from paydirt.play_resolver import (
    DefenseType,
    PenaltyChoice,
    PenaltyOption,
    PlayResult,
    PlayType,
    ResultType,
)
from paydirt.utils import format_down_and_distance
from tests.game_fixtures import make_sample_game


@pytest.mark.parametrize("home", [True, False])
@pytest.mark.parametrize("down,kind,yards", [
    (3, ResultType.INCOMPLETE, 0), (2, ResultType.YARDS, 3),
    (3, ResultType.YARDS, -4), (2, ResultType.YARDS, 12),
    (4, ResultType.INCOMPLETE, 0),
])
@pytest.mark.parametrize("accept_play", [True, False])
def test_preview_matches_real_decision(home: bool, down: int, kind: ResultType, yards: int, accept_play: bool) -> None:
    game = make_sample_game()
    state = game.state
    state.is_home_possession = home
    state.ball_position, state.down, state.yards_to_go = 77, down, 9
    choice = PenaltyChoice(
        play_result=PlayResult(kind, yards=yards, description="Incomplete pass" if kind == ResultType.INCOMPLETE else "Synthetic gain"),
        penalty_options=[PenaltyOption("OFF", "OFF 5", 5, "Offensive penalty, 5 yards")],
        offended_team="defense",
    )
    before = deepcopy(state)
    with patch("paydirt.game_engine.resolve_play_with_penalties", return_value=choice), patch("paydirt.penalty_handler.roll_chart_dice", side_effect=AssertionError("preview must not roll")):
        outcome = game.run_play_with_penalty_procedure(PlayType.SHORT_PASS, DefenseType.STANDARD)
    assert game.state == before
    original_choice = deepcopy(choice)
    preview_choice = game.get_penalty_choice_preview(outcome)
    assert choice == original_choice
    assert game.state == before
    preview = preview_choice.play_result_preview if accept_play else preview_choice.penalty_options[0].result_preview
    assert preview is not None
    with patch("paydirt.game_engine.random.uniform", return_value=40):
        game.apply_penalty_decision(outcome, accept_play=accept_play)
    actual = f"{format_down_and_distance(state.down, state.yards_to_go, 100 - state.ball_position)} at {state.field_position_str()}"
    if accept_play:
        summary = "Incomplete pass" if kind == ResultType.INCOMPLETE else ("No gain" if yards == 0 else f"{yards:+d} yards")
        actual = f"{summary} — {actual}"
    assert preview == (f"Turnover on downs: {actual}" if accept_play and down == 4 else actual)


@pytest.mark.parametrize("accept_play", [True, False])
def test_existing_incomplete_enforcement_is_already_correct(accept_play: bool) -> None:
    """Passing control: misleading UI text must not cause a rules change."""
    game = make_sample_game()
    game.state.ball_position, game.state.down, game.state.yards_to_go = 77, 3, 9
    choice = PenaltyChoice(PlayResult(ResultType.INCOMPLETE), [PenaltyOption("OFF", "OFF 5", 5, "Offensive foul")], offended_team="defense")
    with patch("paydirt.game_engine.resolve_play_with_penalties", return_value=choice):
        outcome = game.run_play_with_penalty_procedure(PlayType.SHORT_PASS, DefenseType.STANDARD)
    game.apply_penalty_decision(outcome, accept_play=accept_play)
    assert (game.state.ball_position, game.state.down, game.state.yards_to_go) == ((77, 4, 9) if accept_play else (72, 3, 14))


@pytest.mark.parametrize("side", ["offense", "defense"])
def test_preview_includes_clock_designation_cost(side: str) -> None:
    """A kept play with a designation previews the discounted play, not the chart gain."""
    game = make_sample_game()
    game.state.ball_position, game.state.down, game.state.yards_to_go = 50, 2, 10
    option_type = "DEF" if side == "offense" else "OFF"
    result = PlayResult(ResultType.YARDS, yards=6, offense_yards=6,
                        defense_modifier=option_type, raw_result="6", dice_roll=22,
                        description="chart")
    choice = PenaltyChoice(
        result, [PenaltyOption(option_type, f"{option_type} 5", 5, "5-yard foul")],
        offended_team=side,
    )
    with patch("paydirt.game_engine.resolve_play_with_penalties", return_value=choice):
        outcome = game.run_play_with_penalty_procedure(
            PlayType.SHORT_PASS, DefenseType.STANDARD, out_of_bounds_designation=True)
    preview = game.get_penalty_choice_preview(outcome).play_result_preview
    with patch("paydirt.game_engine.random.uniform", return_value=40):
        final = game.apply_penalty_decision(outcome, accept_play=True)
    # Six chart yards less the five-yard designation cost is a one-yard gain.
    assert final.yards_gained == 1
    assert preview.startswith("+1 yards")
    assert final.field_position_after in preview
