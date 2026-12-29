"""Clock-saving modifiers may reopen a game only when they preserve time."""

from unittest.mock import patch

import pytest

from paydirt.game_engine import PaydirtGameEngine
from paydirt.play_resolver import DefenseType, PenaltyChoice, PlayResult, PlayType, ResultType
from tests.game_fixtures import make_sample_game
from tests.test_untimed_down_flow import run_seeded_cli_game


@pytest.fixture(params=[True, False], ids=["home-offense", "away-offense"])
def game(request: pytest.FixtureRequest) -> PaydirtGameEngine:
    engine = make_sample_game()
    engine.state.quarter = 4
    engine.state.home_score = 24
    engine.state.away_score = 17
    engine.state.is_home_possession = request.param
    engine.state.ball_position = 40
    return engine


@pytest.mark.parametrize("modifier,cost", [("timeout", 0.167), ("spike", 0.333)])
@pytest.mark.parametrize("seconds", [5, 10, 10.2, 15.8, 20, 20.2, 30])
def test_clock_adjustment_keeps_game_end_consistent(
    game: PaydirtGameEngine, modifier: str, cost: float, seconds: float,
) -> None:
    before = seconds / 60
    game.state.time_remaining = before
    game._use_time(40)
    assert game.state.game_over
    getattr(game, f"_apply_{modifier}")(before, 4)
    expected = max(0, before - cost)
    if expected < 0.0167:
        expected = 0
    assert game.state.time_remaining == pytest.approx(expected)
    assert game.state.game_over is (expected == 0)
    assert not game.has_untimed_down()
    assert game.state.quarter == 4


@pytest.mark.parametrize("modifier,cost", [("timeout", 0.167), ("spike", 0.333)])
@pytest.mark.parametrize("seconds", [5, 10, 10.2, 15.8, 20, 20.2, 30])
def test_play_with_clock_modifier_finishes_or_preserves_game(
    game: PaydirtGameEngine, modifier: str, cost: float, seconds: float,
) -> None:
    game.state.time_remaining = seconds / 60
    choice = PenaltyChoice(PlayResult(ResultType.YARDS, yards=4))
    with patch("paydirt.game_engine.resolve_play_with_penalties", return_value=choice), patch(
        "paydirt.game_engine.random.uniform", return_value=40,
    ):
        outcome = game.run_play_with_penalty_procedure(
            PlayType.SHORT_PASS, DefenseType.STANDARD,
            call_timeout=modifier == "timeout", call_spike=modifier == "spike",
        )
    expected = max(0, seconds / 60 - cost)
    if expected < 0.0167:
        expected = 0
    assert game.state.time_remaining == pytest.approx(expected)
    assert game.state.game_over is (expected == 0)
    assert not game.has_untimed_down()
    assert not outcome.turnover
    assert game.state.ball_position == 44
    assert len(game.play_log) == 1


@pytest.mark.parametrize("away,home,seed", [
    ("Ironclads", "Thunderhawks", 19830601),
    ("Thunderhawks", "Ironclads", 19830914),
])
def test_sample_game_clock_modifier_flow(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str],
    away: str, home: str, seed: int,
) -> None:
    engine = run_seeded_cli_game(monkeypatch, away, home, seed)
    output = capsys.readouterr().out
    assert "FINAL" in output
    if engine.state.is_overtime:
        # AI-007 changes the seeded play/RNG sequence; a sudden-death TD can end early.
        assert engine.state.home_score != engine.state.away_score
        assert engine.state.scoring_plays[-1].quarter == engine.state.quarter
        assert engine.state.scoring_plays[-1].play_type == "TD"
        assert engine.play_log[-1].touchdown
    else:
        assert engine.state.time_remaining == 0
    assert not engine.has_untimed_down()
    assert engine.state.game_over
    assert sum(p["home"] for p in engine.get_period_scores()) == engine.state.home_score
    assert sum(p["away"] for p in engine.get_period_scores()) == engine.state.away_score


@pytest.mark.parametrize("quarter", [1, 2, 4])
@pytest.mark.parametrize("seconds", [18, 30])
def test_spike_that_consumes_remaining_time_runs_period_expiration(
    game: PaydirtGameEngine, quarter: int, seconds: int,
) -> None:
    game.state.quarter = quarter
    game.state.time_remaining = seconds / 60
    game._use_time(16)
    assert game.state.time_remaining > 0
    assert not game.state.game_over
    game._apply_spike(seconds / 60, quarter)
    if seconds == 30:
        assert game.state.time_remaining == pytest.approx(11 / 60)
        assert game.state.quarter == quarter
        assert not game.state.game_over
    elif quarter < 4:
        assert game.state.quarter == quarter + 1
        assert game.state.time_remaining == 15
        assert not game.state.game_over
    else:
        assert game.state.quarter == 4
        assert game.state.time_remaining == 0
        assert game.state.game_over


def test_completion_plus_spike_can_expire_game_when_completion_leaves_time(
    game: PaydirtGameEngine,
) -> None:
    game.state.time_remaining = 18 / 60
    choice = PenaltyChoice(PlayResult(ResultType.YARDS, yards=4))
    with patch("paydirt.game_engine.resolve_play_with_penalties", return_value=choice), patch(
        "paydirt.game_engine.random.uniform", return_value=16,
    ):
        outcome = game.run_play_with_penalty_procedure(
            PlayType.SHORT_PASS, DefenseType.STANDARD, call_spike=True)
    assert outcome.spike_used
    assert game.state.time_remaining == 0
    assert game.state.game_over
    assert not game.has_untimed_down()


@pytest.mark.parametrize(
    "yards,expected_down",
    [(4, 2), (14, 1)],
    ids=["short-of-sticks", "first-down"],
)
@pytest.mark.parametrize("seconds", [14, 20])
def test_late_spike_is_not_charged_when_play_expires_q4(
    game: PaydirtGameEngine, seconds: int, yards: int, expected_down: int,
) -> None:
    game.state.time_remaining = seconds / 60
    choice = PenaltyChoice(PlayResult(ResultType.YARDS, yards=yards))
    with patch("paydirt.game_engine.resolve_play_with_penalties", return_value=choice), patch(
        "paydirt.game_engine.random.uniform", return_value=40,
    ):
        outcome = game.run_play_with_penalty_procedure(
            PlayType.MEDIUM_PASS, DefenseType.STANDARD, call_spike=True)
    assert game.state.quarter == 4
    assert game.state.time_remaining == 0
    assert game.state.game_over
    assert not outcome.spike_used
    assert game.state.down == outcome.down_after == expected_down
    assert outcome.transaction is not None
    assert outcome.transaction.final_down == expected_down
    assert "Spike: additional down." not in outcome.description


def test_late_spike_is_not_charged_when_tied_q4_expires(
    game: PaydirtGameEngine,
) -> None:
    game.state.home_score = game.state.away_score = 24
    game.state.time_remaining = 14 / 60
    choice = PenaltyChoice(PlayResult(ResultType.YARDS, yards=4))
    with patch("paydirt.game_engine.resolve_play_with_penalties", return_value=choice), patch(
        "paydirt.game_engine.random.uniform", return_value=40,
    ):
        outcome = game.run_play_with_penalty_procedure(
            PlayType.MEDIUM_PASS, DefenseType.STANDARD, call_spike=True)
    assert game.state.quarter == 4
    assert game.state.time_remaining == 0
    assert not game.state.game_over
    assert not outcome.spike_used
    assert game.state.down == outcome.down_after == 2
    assert "Spike: additional down." not in outcome.description


def test_spike_reopens_game_when_twenty_second_cap_preserves_time(
    game: PaydirtGameEngine,
) -> None:
    game.state.time_remaining = 30 / 60
    choice = PenaltyChoice(PlayResult(ResultType.YARDS, yards=4))
    with patch("paydirt.game_engine.resolve_play_with_penalties", return_value=choice), patch(
        "paydirt.game_engine.random.uniform", return_value=40,
    ):
        outcome = game.run_play_with_penalty_procedure(
            PlayType.MEDIUM_PASS, DefenseType.STANDARD, call_spike=True)
    assert game.state.time_remaining == pytest.approx(10 / 60, abs=0.001)
    assert not game.state.game_over
    assert outcome.spike_used
    assert game.state.down == outcome.down_after == 3
    assert "Spike: additional down." in outcome.description


@pytest.mark.parametrize("quarter", [1, 2, 3])
@pytest.mark.parametrize("seconds,applies", [(20, False), (20.5, False), (21, True)])
def test_spike_period_end_respects_twenty_second_cap_boundary(
    game: PaydirtGameEngine, quarter: int, seconds: float, applies: bool,
) -> None:
    game.state.quarter = quarter
    game.state.time_remaining = seconds / 60
    choice = PenaltyChoice(PlayResult(ResultType.YARDS, yards=4))
    with patch("paydirt.game_engine.resolve_play_with_penalties", return_value=choice), patch(
        "paydirt.game_engine.random.uniform", return_value=40,
    ):
        outcome = game.run_play_with_penalty_procedure(
            PlayType.MEDIUM_PASS, DefenseType.STANDARD, call_spike=True)
    assert outcome.spike_used is applies
    if applies:
        assert game.state.quarter == quarter
        assert game.state.time_remaining == pytest.approx(seconds / 60 - .333)
        assert game.state.down == outcome.down_after == 3
    else:
        assert game.state.quarter == quarter + 1
        assert game.state.time_remaining == 15
        assert game.state.down == outcome.down_after == 2
    assert not game.state.game_over


@pytest.mark.parametrize("extension", ["tie", "untimed"])
def test_spike_expiration_preserves_tied_game_and_untimed_down_processing(
    game: PaydirtGameEngine, extension: str,
) -> None:
    if extension == "tie":
        game.state.home_score = game.state.away_score
    else:
        game.state.untimed_down_pending = True
    game.state.time_remaining = 18 / 60
    game._use_time(16)
    game._apply_spike(18 / 60, 4)
    assert game.state.time_remaining == 0
    assert not game.state.game_over
    assert game.has_untimed_down() is (extension == "untimed")
