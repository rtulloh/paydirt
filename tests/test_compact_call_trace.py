"""TRACE-003 / #209: compact offense-call lines must name requested modifiers.

The echoed call must distinguish an unmodified call from out-of-bounds (+),
in-bounds (-), no-huddle, timeout and spike requests, and show when a request
was skipped because the snap never happened or a different procedure won.
"""
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from paydirt import interactive_game as cli
from paydirt.play_resolver import PlayType
from tests.game_fixtures import make_sample_game


class _ReachedEngine(Exception):
    """Stop the CLI just before the play; the call line has already printed."""


def _run_cpu_call(monkeypatch, capsys, *, down, ytg, quarter, seconds, human_home, plan):
    game = make_sample_game()
    game.state.is_home_possession = not human_home
    game.state.ball_position = 40
    game.state.down, game.state.yards_to_go = down, ytg
    game.state.quarter, game.state.time_remaining = quarter, seconds / 60
    game.state.home_score, game.state.away_score = 20, 17

    ai = Mock(use_analysis=False)
    ai.select_offense_with_clock_management.return_value = plan
    ai.should_call_timeout_on_offense.return_value = False
    monkeypatch.setattr(cli, "COMPACT_MODE", True)
    monkeypatch.setattr(cli, "AI_HELPER_ENABLED", False)
    monkeypatch.setattr(cli, "create_computer_ai", lambda *a, **k: ai)
    monkeypatch.setattr(cli, "PaydirtGameEngine", lambda *a: game)
    monkeypatch.setattr(cli, "clear_screen", lambda: None)
    monkeypatch.setattr(cli, "display_game_status", lambda *a: None)
    monkeypatch.setattr(cli, "get_kickoff_choice", lambda *a: False)
    monkeypatch.setattr(cli, "_complete_touchdown_sequence", lambda g, o, *a: o)
    monkeypatch.setattr(cli, "get_save_info", lambda *a: {
        "saved_at": "t", "away_team": "AWAY", "home_team": "HOME",
        "away_score": 17, "home_score": 20, "quarter": 4, "time_remaining": 1})
    monkeypatch.setattr(cli, "load_game", lambda *a: (game, not human_home, human_home, None))
    monkeypatch.setattr(game, "kickoff", lambda **k: SimpleNamespace(
        pending_penalty_decision=False, description="Synthetic kickoff"))
    monkeypatch.setattr(game, "run_play_with_penalty_procedure", Mock(side_effect=_ReachedEngine))
    charts = [game.state.home_chart, game.state.away_chart] if human_home else [
        game.state.away_chart, game.state.home_chart]
    monkeypatch.setattr(cli, "select_team", Mock(side_effect=charts))
    monkeypatch.setattr("builtins.input", lambda prompt="": "")
    with pytest.raises(_ReachedEngine):
        cli.resume_game("synthetic.save")
    return capsys.readouterr().out


@pytest.mark.parametrize("human_home", [False, True])
def test_cpu_out_of_bounds_call_is_named(monkeypatch, capsys, human_home):
    out = _run_cpu_call(
        monkeypatch, capsys, down=2, ytg=9, quarter=4, seconds=30,
        human_home=human_home,
        plan=(PlayType.SHORT_PASS, True, False, False, 0, False))
    call = next(line for line in out.splitlines() if "Offense runs:" in line)
    assert "Short Pass" in call
    assert "+" in call and "out of bounds" in call.lower()


def test_cpu_unmodified_call_has_no_modifier_tags(monkeypatch, capsys):
    out = _run_cpu_call(
        monkeypatch, capsys, down=1, ytg=10, quarter=2, seconds=300,
        human_home=False,
        plan=(PlayType.SHORT_PASS, False, False, False, 0, False))
    call = next(line for line in out.splitlines() if "Offense runs:" in line)
    assert call.strip() == "Offense runs: Short Pass"


def test_cpu_combined_call_names_each_requested_modifier(monkeypatch, capsys):
    out = _run_cpu_call(
        monkeypatch, capsys, down=3, ytg=6, quarter=4, seconds=75,
        human_home=False,
        plan=(PlayType.MEDIUM_PASS, True, True, False, 0, True))
    call = next(line for line in out.splitlines() if "Offense runs:" in line)
    for token in ("out of bounds", "no-huddle", "spike"):
        assert token in call.lower()


def test_human_call_line_names_designation(monkeypatch, capsys):
    game = make_sample_game()
    game.state.is_home_possession = True
    game.state.down, game.state.yards_to_go = 2, 8
    game.state.quarter, game.state.time_remaining = 4, 40 / 60
    monkeypatch.setattr(cli, "COMPACT_MODE", True)
    monkeypatch.setattr(cli, "AI_HELPER_ENABLED", False)
    monkeypatch.setattr("builtins.input", lambda prompt="": "7+")
    play = cli._get_human_offense_play_compact(game, game.state, False)
    out = capsys.readouterr().out
    assert play[0] == PlayType.MEDIUM_PASS and play[2] is True
    called = next(line for line in out.splitlines() if "You called:" in line)
    assert "out of bounds" in called.lower()


@pytest.mark.parametrize("key,play", [("Q", PlayType.QB_SNEAK), ("H", PlayType.HAIL_MARY)])
def test_special_play_rejects_designation(monkeypatch, capsys, key, play):
    """The engine ignores a designation on these special plays, so neither the
    call line nor the returned flag may claim one was paid."""
    game = make_sample_game()
    game.state.is_home_possession = True
    game.state.down, game.state.yards_to_go = 1, 10
    game.state.quarter, game.state.time_remaining = 2, 20 / 60
    monkeypatch.setattr(cli, "COMPACT_MODE", True)
    monkeypatch.setattr(cli, "AI_HELPER_ENABLED", False)
    monkeypatch.setattr("builtins.input", lambda prompt="": f"{key}+")
    result = cli._get_human_offense_play_compact(game, game.state, False)
    out = capsys.readouterr().out
    assert result[0] == play
    assert result[2] is False and result[3] is False
    called = next(line for line in out.splitlines() if "You called:" in line)
    assert "out of bounds" not in called.lower()
