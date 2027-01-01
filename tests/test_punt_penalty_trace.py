"""Retained punt results keep their compact dice trace after a penalty choice."""

from unittest.mock import patch

import pytest

from paydirt.play_presentation import clean_play_narrative, format_compact_trace
from paydirt.play_resolver import DefenseType, PlayType
from tests.game_fixtures import make_sample_game


def _setup(kicking_home: bool = True, position: int = 40, ytg: int = 8):
    game = make_sample_game()
    game.state.is_home_possession = kicking_home
    game.state.ball_position, game.state.down, game.state.yards_to_go = position, 4, ytg
    game.state.quarter, game.state.time_remaining = 2, 10
    return game


def _rolls(*numbers: int):
    return patch(
        "paydirt.game_engine.roll_chart_dice",
        side_effect=[(number, "roll") for number in numbers],
    )


def _no_rolls():
    return patch(
        "paydirt.game_engine.roll_chart_dice",
        side_effect=AssertionError("no reroll expected"),
    )


@pytest.mark.parametrize("kicking_home", [True, False])
def test_keep_result_no_return_punt_retains_roll_trace(kicking_home: bool) -> None:
    game = _setup(kicking_home)
    game.state.possession_team.special_teams.punt.update({10: "OFF 5", 11: "56†"})
    with _rolls(10, 11), patch("paydirt.game_engine.random.uniform", return_value=8):
        pending = game.run_play(PlayType.PUNT, DefenseType.STANDARD)
    assert pending.pending_penalty_decision
    with _no_rolls(), patch("paydirt.game_engine.random.uniform", return_value=8):
        outcome = game.apply_punt_penalty_decision(pending, True, penalty_index=1)
    assert outcome.penalty_applied
    assert outcome.retained_play_trace
    assert outcome.result.dice_roll == 11
    assert outcome.result.raw_result == "56†"
    assert format_compact_trace(outcome) == '(Roll: 11 → "56†")'
    assert clean_play_narrative(outcome.description) == outcome.description
    assert game.state.is_home_possession is (not kicking_home)
    assert game.state.ball_position == 9


@pytest.mark.parametrize("kicking_home", [True, False])
def test_keep_result_return_chain_punt_retains_actual_roll_and_return_trace(
    kicking_home: bool,
) -> None:
    game = _setup(kicking_home)
    game.state.possession_team.special_teams.punt.update({10: "OFF 5", 11: "40"})
    game.state.defense_team.special_teams.punt_return[20] = "10"
    with _rolls(10, 11, 20), patch("paydirt.game_engine.random.uniform", return_value=8):
        pending = game.run_play(PlayType.PUNT, DefenseType.STANDARD)
    assert pending.pending_penalty_decision
    with _no_rolls(), patch("paydirt.game_engine.random.uniform", return_value=8):
        outcome = game.apply_punt_penalty_decision(pending, True, penalty_index=1)
    assert outcome.penalty_applied
    assert outcome.retained_play_trace
    assert outcome.result.dice_roll == 11
    assert outcome.result.raw_result == "40"
    assert outcome.result.punt_return_dice == 20
    assert outcome.result.punt_return_result == "10"
    assert format_compact_trace(outcome) == '(P:11→40 | Ret:20→"10")'
    narrative = clean_play_narrative(outcome.description)
    assert "(P:" not in narrative
    assert "Receiving team keeps result + 5 yards" in narrative
    assert game.state.is_home_possession is (not kicking_home)
    assert game.state.ball_position == 35


@pytest.mark.parametrize("kicking_home", [True, False])
def test_declined_return_chain_punt_uses_actual_reroll(kicking_home: bool) -> None:
    game = _setup(kicking_home)
    game.state.possession_team.special_teams.punt.update({10: "OFF 5", 11: "40"})
    game.state.defense_team.special_teams.punt_return[20] = "10"
    with _rolls(10, 11, 20), patch("paydirt.game_engine.random.uniform", return_value=8):
        pending = game.run_play(PlayType.PUNT, DefenseType.STANDARD)
    assert pending.pending_penalty_decision
    with _no_rolls(), patch("paydirt.game_engine.random.uniform", return_value=8):
        outcome = game.apply_punt_penalty_decision(pending, False)
    assert not outcome.penalty_applied
    assert outcome.result.dice_roll == 11
    assert outcome.result.raw_result == "40"
    assert format_compact_trace(outcome) == '(P:11→40 | Ret:20→"10")'


@pytest.mark.parametrize("kicking_home", [True, False])
def test_retained_punt_return_chart_penalty_keeps_compact_trace(
    kicking_home: bool,
) -> None:
    game = _setup(kicking_home, position=19, ytg=25)
    game.state.possession_team.special_teams.punt[10] = "49"
    game.state.defense_team.special_teams.punt_return.update({12: "OFF 10", 13: "10"})
    with _rolls(10, 12, 13), patch("paydirt.game_engine.random.uniform", return_value=8):
        outcome = game.run_play(PlayType.PUNT, DefenseType.STANDARD)
    assert not outcome.pending_penalty_decision
    assert outcome.penalty_applied
    assert outcome.retained_play_trace
    assert outcome.result.dice_roll == 10
    assert format_compact_trace(outcome) == (
        '(P:10→49 | Ret:12→"OFF 10" | Ret reroll:13→"10")'
    )
    assert "(P:" not in clean_play_narrative(outcome.description)


def test_replayed_punt_penalty_keeps_trace_suppressed() -> None:
    game = _setup()
    game.state.possession_team.special_teams.punt.update({10: "OFF 5", 11: "40"})
    game.state.defense_team.special_teams.punt_return[20] = "10"
    with _rolls(10, 11, 20), patch("paydirt.game_engine.random.uniform", return_value=8):
        pending = game.run_play(PlayType.PUNT, DefenseType.STANDARD)
    assert pending.pending_penalty_decision
    with _no_rolls(), patch("paydirt.game_engine.random.uniform", return_value=8):
        outcome = game.apply_punt_penalty_decision(pending, True, penalty_index=0)
    assert outcome.penalty_applied
    assert not outcome.retained_play_trace
    assert format_compact_trace(outcome) == ""
    assert "punt result cancelled" in outcome.description


def test_accepted_defensive_punt_foul_keeps_trace_suppressed() -> None:
    game = _setup()
    game.state.possession_team.special_teams.punt.update({10: "DEF 5", 11: "40"})
    game.state.defense_team.special_teams.punt_return[20] = "10"
    with _rolls(10, 11, 20), patch("paydirt.game_engine.random.uniform", return_value=8):
        pending = game.run_play(PlayType.PUNT, DefenseType.STANDARD)
    assert pending.pending_penalty_decision
    with _no_rolls(), patch("paydirt.game_engine.random.uniform", return_value=8):
        outcome = game.apply_punt_penalty_decision(pending, True, penalty_index=0)
    assert outcome.penalty_applied
    assert not outcome.retained_play_trace
    assert format_compact_trace(outcome) == ""


def _exhaust_penalty_rerolls(game, *, punt_return: dict[int, str] | None = None) -> list[int]:
    game.state.possession_team.special_teams.punt.update({10: "OFF 5", 20: "OFF 5"})
    if punt_return is not None:
        game.state.defense_team.special_teams.punt_return.update(punt_return)
    return [10, *([20] * 10), *(([21]) if punt_return else [])]


def test_reroll_exhaustion_keep_result_return_chain_omits_false_punt_roll() -> None:
    game = _setup(position=40)
    rolls = _exhaust_penalty_rerolls(game, punt_return={21: "10"})
    with _rolls(*rolls), patch("paydirt.game_engine.random.uniform", return_value=8):
        pending = game.run_play(PlayType.PUNT, DefenseType.STANDARD)
    assert pending.pending_penalty_decision
    with _no_rolls(), patch("paydirt.game_engine.random.uniform", return_value=8):
        outcome = game.apply_punt_penalty_decision(pending, True, penalty_index=1)
    assert outcome.result.dice_roll == 0
    assert format_compact_trace(outcome) == '(Ret:21→"10")'


def test_reroll_exhaustion_declined_return_chain_omits_false_punt_roll() -> None:
    game = _setup(position=40)
    rolls = _exhaust_penalty_rerolls(game, punt_return={21: "10"})
    with _rolls(*rolls), patch("paydirt.game_engine.random.uniform", return_value=8):
        pending = game.run_play(PlayType.PUNT, DefenseType.STANDARD)
    assert pending.pending_penalty_decision
    with _no_rolls(), patch("paydirt.game_engine.random.uniform", return_value=8):
        outcome = game.apply_punt_penalty_decision(pending, False)
    assert outcome.result.dice_roll == 0
    assert format_compact_trace(outcome) == '(Ret:21→"10")'


def test_reroll_exhaustion_keep_result_no_return_punt_suppresses_trace() -> None:
    game = _setup(position=60)
    rolls = _exhaust_penalty_rerolls(game)
    with _rolls(*rolls), patch("paydirt.game_engine.random.uniform", return_value=8):
        pending = game.run_play(PlayType.PUNT, DefenseType.STANDARD)
    assert pending.pending_penalty_decision
    with _no_rolls(), patch("paydirt.game_engine.random.uniform", return_value=8):
        outcome = game.apply_punt_penalty_decision(pending, True, penalty_index=1)
    assert outcome.result.dice_roll == 0
    assert format_compact_trace(outcome) == ""


def test_reroll_exhaustion_declined_no_return_punt_suppresses_trace() -> None:
    game = _setup(position=60)
    rolls = _exhaust_penalty_rerolls(game)
    with _rolls(*rolls), patch("paydirt.game_engine.random.uniform", return_value=8):
        pending = game.run_play(PlayType.PUNT, DefenseType.STANDARD)
    assert pending.pending_penalty_decision
    with _no_rolls(), patch("paydirt.game_engine.random.uniform", return_value=8):
        outcome = game.apply_punt_penalty_decision(pending, False)
    assert outcome.result.dice_roll == 0
    assert format_compact_trace(outcome) == ""
