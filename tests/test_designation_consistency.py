"""RULE-004 / #167: designation, sack distance and interception rules must match
between the direct ``run_play`` path and the penalty-procedure path."""
from unittest.mock import MagicMock, patch

import pytest

from paydirt.game_engine import PaydirtGameEngine
from paydirt.play_resolver import (
    DefenseType,
    PenaltyChoice,
    PenaltyOption,
    PlayResult,
    PlayType,
    ResultType,
)


def _game(own=50, down=1, ytg=10):
    home, away = MagicMock(), MagicMock()
    for chart, name in ((home, "HOM"), (away, "AWY")):
        chart.peripheral = MagicMock(team_name=name, short_name=name, year=1983)
    game = PaydirtGameEngine(home, away)
    game.state.ball_position = own
    game.state.down = down
    game.state.yards_to_go = ytg
    game.state.is_home_possession = True
    return game


def _yards(yards, **kwargs):
    return PlayResult(result_type=ResultType.YARDS, yards=yards, description="chart", **kwargs)


def _run_pair(play_type, defense_type, result, **kwargs):
    direct_game = _game(**kwargs)
    with patch("paydirt.game_engine.resolve_play", return_value=result):
        direct = direct_game.run_play(play_type, defense_type,
                                      out_of_bounds_designation=True)
    proc_game = _game(**kwargs)
    choice = PenaltyChoice(play_result=result, penalty_options=[], offended_team="",
                           offsetting=False)
    with patch("paydirt.game_engine.resolve_play_with_penalties", return_value=choice):
        procedure = proc_game.run_play_with_penalty_procedure(
            play_type, defense_type, out_of_bounds_designation=True)
    return direct_game, direct, proc_game, procedure


@pytest.mark.parametrize("chart_yards,expected", [(3, -2), (4, -1), (8, 3), (10, 5)])
def test_oob_cost_matches_between_paths(chart_yards, expected):
    direct_game, direct, proc_game, procedure = _run_pair(
        PlayType.LINE_PLUNGE, DefenseType.STANDARD, _yards(chart_yards))
    assert direct.yards_gained == procedure.yards_gained == expected
    assert direct_game.state.ball_position == proc_game.state.ball_position


def test_oob_description_notes_cost_once():
    _, direct, _, procedure = _run_pair(
        PlayType.LINE_PLUNGE, DefenseType.STANDARD, _yards(8))
    for outcome in (direct, procedure):
        assert outcome.description.count("Out of Bounds designation: -5 yards") == 1


def test_oob_cost_survives_pending_foul_when_play_is_kept():
    game = _game()
    result = _yards(3, defense_modifier="(3)", dice_roll=25, raw_result="2")
    option = PenaltyOption(penalty_type="DEF", raw_result="DEF 5", yards=5,
                           description="Defensive penalty, 5 yards")
    choice = PenaltyChoice(play_result=result, penalty_options=[option],
                           offended_team="offense", offsetting=False)
    with patch("paydirt.game_engine.resolve_play_with_penalties", return_value=choice):
        pending = game.run_play_with_penalty_procedure(
            PlayType.SHORT_PASS, DefenseType.STANDARD, out_of_bounds_designation=True)
    assert pending.pending_penalty_decision
    final = game.apply_penalty_decision(pending, accept_play=True)
    assert final.yards_gained == -2
    assert game.state.ball_position == 48
    assert final.description.count("Out of Bounds designation: -5 yards") == 1


@pytest.mark.parametrize("down,ytg,own,sack", [(2, 10, 50, -7), (1, 10, 30, -4)])
def test_sack_distance_matches_between_paths(down, ytg, own, sack):
    result = PlayResult(result_type=ResultType.SACK, yards=sack, description="SACK")
    direct_game = _game(down=down, ytg=ytg, own=own)
    with patch("paydirt.game_engine.resolve_play", return_value=result):
        direct_game.run_play(PlayType.MEDIUM_PASS, DefenseType.STANDARD)
    proc_game = _game(down=down, ytg=ytg, own=own)
    choice = PenaltyChoice(play_result=result, penalty_options=[],
                           offended_team="", offsetting=False)
    with patch("paydirt.game_engine.resolve_play_with_penalties", return_value=choice):
        proc_game.run_play_with_penalty_procedure(
            PlayType.MEDIUM_PASS, DefenseType.STANDARD)
    assert (proc_game.state.down, proc_game.state.yards_to_go,
            proc_game.state.ball_position) == (
        direct_game.state.down, direct_game.state.yards_to_go,
        direct_game.state.ball_position)
    assert proc_game.state.yards_to_go == ytg - sack


def test_sack_for_safety_scores_and_stops_in_both_paths():
    result = PlayResult(result_type=ResultType.SACK, yards=-8, description="SACK")
    direct_game = _game(own=5, down=2, ytg=10)
    with patch("paydirt.game_engine.resolve_play", return_value=result):
        direct = direct_game.run_play(PlayType.MEDIUM_PASS, DefenseType.STANDARD)
    proc_game = _game(own=5, down=2, ytg=10)
    choice = PenaltyChoice(play_result=result, penalty_options=[],
                           offended_team="", offsetting=False)
    with patch("paydirt.game_engine.resolve_play_with_penalties", return_value=choice):
        procedure = proc_game.run_play_with_penalty_procedure(
            PlayType.MEDIUM_PASS, DefenseType.STANDARD)
    for game, outcome in ((direct_game, direct), (proc_game, procedure)):
        assert outcome.safety
        assert game.state.ball_position == 20
    assert direct_game.state.away_score == proc_game.state.away_score == 2


def test_sack_zero_ball_leaves_no_pending_safety():
    result = PlayResult(result_type=ResultType.SACK, yards=-8, description="SACK")
    game = _game(own=5, down=2, ytg=10)
    choice = PenaltyChoice(play_result=result, penalty_options=[],
                           offended_team="", offsetting=False)
    with patch("paydirt.game_engine.resolve_play_with_penalties", return_value=choice):
        game.run_play_with_penalty_procedure(PlayType.MEDIUM_PASS, DefenseType.STANDARD)
    assert game.state.ball_position == 20


def test_preview_is_stable_and_matches_applied_play():
    """Asking for a preview twice must not mutate the shared PlayResult.

    Regression for a preview that cleared ``out_of_bounds`` on the shared result,
    so the first preview said one yard and the kept play credited the full six.
    """
    game = _game()
    result = _yards(6, defense_modifier="DEF", offense_yards=6, out_of_bounds=True)
    option = PenaltyOption(penalty_type="DEF", raw_result="DEF 5", yards=5,
                           description="Defensive penalty, 5 yards")
    choice = PenaltyChoice(play_result=result, penalty_options=[option],
                           offended_team="offense", offsetting=False)
    with patch("paydirt.game_engine.resolve_play_with_penalties", return_value=choice):
        pending = game.run_play_with_penalty_procedure(
            PlayType.SHORT_PASS, DefenseType.STANDARD, in_bounds_designation=True)
    first = game.get_penalty_choice_preview(pending).play_result_preview
    second = game.get_penalty_choice_preview(pending).play_result_preview
    assert first == second
    final = game.apply_penalty_decision(pending, accept_play=True)
    assert final.yards_gained == 1
    assert first.startswith("+1 yards")


def test_projected_touchdown_respects_designation_cost():
    """A gain that only scores before the -5 cost must not preview a touchdown."""
    game = _game(own=95, down=1, ytg=5)
    result = _yards(6, defense_modifier="DEF", offense_yards=6)
    option = PenaltyOption(penalty_type="DEF", raw_result="DEF 5", yards=5,
                           description="Defensive penalty, 5 yards")
    choice = PenaltyChoice(play_result=result, penalty_options=[option],
                           offended_team="offense", offsetting=False)
    with patch("paydirt.game_engine.resolve_play_with_penalties", return_value=choice):
        pending = game.run_play_with_penalty_procedure(
            PlayType.SHORT_PASS, DefenseType.STANDARD, out_of_bounds_designation=True)
    assert pending.projected_touchdown is False
    assert game.get_penalty_choice_preview(pending).play_result_preview != "TOUCHDOWN!"
    final = game.apply_penalty_decision(pending, accept_play=True)
    assert final.touchdown is False


def test_retained_first_down_preview_uses_designated_yards():
    """An 11-yard chart gain less the cost is not a first-down preview."""
    game = _game(own=50, down=2, ytg=10)
    result = _yards(11, defense_modifier="DEF", offense_yards=11)
    option = PenaltyOption(penalty_type="DEF", raw_result="DEF 5", yards=5,
                           description="Defensive penalty, 5 yards")
    choice = PenaltyChoice(play_result=result, penalty_options=[option],
                           offended_team="offense", offsetting=False)
    with patch("paydirt.game_engine.resolve_play_with_penalties", return_value=choice):
        pending = game.run_play_with_penalty_procedure(
            PlayType.SHORT_PASS, DefenseType.STANDARD, out_of_bounds_designation=True)
    assert pending.retained_play_situation is None
    final = game.apply_penalty_decision(pending, accept_play=True)
    assert final.first_down is False
    assert (game.state.down, game.state.yards_to_go) == (3, 4)


@pytest.mark.parametrize("flow", ["direct", "procedure"])
def test_designation_loss_on_positive_scramble_is_not_a_sack(flow):
    """A +3 QB scramble less the -5 cost is a 2-yard loss, but still a scramble.

    Removing the old ``max(0, ...)`` clamp makes the adjusted total negative; the
    stats reducer must classify from the chart direction, not the adjusted total.
    """
    game = _game()
    result = PlayResult(result_type=ResultType.QB_SCRAMBLE, yards=3,
                        description="scramble", offense_yards=3)
    if flow == "direct":
        with patch("paydirt.game_engine.resolve_play", return_value=result):
            outcome = game.run_play(
                PlayType.MEDIUM_PASS, DefenseType.STANDARD, out_of_bounds_designation=True)
    else:
        choice = PenaltyChoice(play_result=result, penalty_options=[],
                               offended_team="", offsetting=False)
        with patch("paydirt.game_engine.resolve_play_with_penalties", return_value=choice):
            outcome = game.run_play_with_penalty_procedure(
                PlayType.MEDIUM_PASS, DefenseType.STANDARD, out_of_bounds_designation=True)
    assert outcome.yards_gained == -2
    assert game.state.home_stats.sacks == 0
    assert game.state.home_stats.rushing_yards == -2


def test_safety_preview_includes_designation_cost():
    """A small gain discounted into the end zone is previewed as a safety.

    The penalty previews must not say the retained play reaches "end zone"
    while the kept play actually concedes two points. Both the safety query
    and the situation text use the designation-adjusted yardage.
    """
    game = _game(own=2)
    result = _yards(3, offense_yards=3)
    option = PenaltyOption(penalty_type="DEF", raw_result="DEF 5", yards=5,
                           description="Defensive penalty, 5 yards")
    choice = PenaltyChoice(play_result=result, penalty_options=[option],
                           offended_team="offense", offsetting=False)
    with patch("paydirt.game_engine.resolve_play_with_penalties", return_value=choice):
        pending = game.run_play_with_penalty_procedure(
            PlayType.SHORT_PASS, DefenseType.STANDARD, out_of_bounds_designation=True)
    assert game.get_penalty_safety_preview(pending) == "SAFETY! HOM concedes 2 points to AWY"
    preview = game.get_penalty_choice_preview(pending).play_result_preview
    assert preview == "SAFETY! HOM concedes 2 points to AWY"
    final = game.apply_penalty_decision(pending, accept_play=True)
    assert final.safety is True
