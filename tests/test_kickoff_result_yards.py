"""Kickoff result yardage reports net return yards, not the destination spot (#355)."""

from unittest.mock import patch

from tests.game_fixtures import make_sample_game
from tests.test_kickoff_return_penalties import kick, kick_game


def test_ordinary_kickoff_return_reports_return_yardage() -> None:
    """A 60-yard kick from the 35 lands at the 5; a 30-yard return gains 30."""
    game, kicker, receiver = kick_game(kicking_home=True)
    kicker.kickoff[24] = "60"
    receiver.kickoff_return[31] = "30"

    outcome = kick(game, True, 24, 31)

    assert game.state.ball_position == 35
    assert outcome.field_position_after == "AWAY 35"
    assert outcome.yards_gained == 30
    assert outcome.touchdown is False
    assert (game.state.home_stats.penalties, game.state.away_stats.penalties) == (0, 0)


def test_penalty_adjusted_kickoff_return_reports_net_return_yardage() -> None:
    """A DEF 15 foul adds to the net return: landing at 5, return 30 + 15 = 45."""
    game, kicker, receiver = kick_game(kicking_home=True)
    kicker.kickoff[24] = "60"
    receiver.kickoff_return.update({31: "DEF 15", 13: "30"})

    outcome = kick(game, True, 24, 31, 13)

    assert game.state.ball_position == 50
    assert outcome.field_position_after == "midfield"
    assert outcome.yards_gained == 45
    assert (game.state.home_stats.penalties, game.state.home_stats.penalty_yards) == (1, 15)


def test_kickoff_touchback_reports_no_return_yardage() -> None:
    """A kick chart TB has no return, so its return yardage is zero."""
    game, kicker, _receiver = kick_game(kicking_home=True)
    kicker.kickoff[25] = "TB"

    outcome = kick(game, True, 25)

    assert game.state.ball_position == 20
    assert outcome.field_position_after == "AWAY 20"
    assert outcome.yards_gained == 0


def test_downed_return_chart_touchback_reports_no_return_yardage() -> None:
    """A return chart TB is downed in the end zone with zero return yards."""
    game, kicker, receiver = kick_game(kicking_home=True)
    kicker.kickoff[24] = "60"
    receiver.kickoff_return[31] = "TB"

    outcome = kick(game, True, 24, 31)

    assert game.state.ball_position == 20
    assert outcome.field_position_after == "AWAY 20"
    assert outcome.yards_gained == 0


def test_kickoff_return_touchdown_reports_yards_to_the_goal_line() -> None:
    """A return from the landing spot at the 5 to the goal line gains 95."""
    game, kicker, receiver = kick_game(kicking_home=True)
    kicker.kickoff[24] = "60"
    receiver.kickoff_return[31] = "TD"

    outcome = kick(game, True, 24, 31)

    assert outcome.touchdown is True
    assert game.state.away_score == 6
    assert outcome.yards_gained == 95


def test_end_zone_kickoff_return_reports_yardage_from_the_landing_spot() -> None:
    """A return from nine yards deep that reaches the 21 gained 30 return yards."""
    game, kicker, receiver = kick_game(kicking_home=True)
    kicker.kickoff[24] = "74"  # 100 - (35 + 74) = -9, nine yards deep.
    receiver.kickoff_return[31] = "30"

    outcome = kick(game, True, 24, 31)

    assert game.state.ball_position == 21
    assert outcome.field_position_after == "AWAY 21"
    assert outcome.yards_gained == 30


def test_lost_return_fumble_reports_no_return_yardage() -> None:
    """A turnover leaves the kicking team with the ball; the destination stays on New."""
    game, kicker, receiver = kick_game(kicking_home=True)
    kicker.kickoff[24] = "60"
    receiver.kickoff_return[31] = "F + 17"

    outcome = kick(game, True, 24, 31, 30)

    assert outcome.turnover is True
    assert game.state.is_home_possession is True
    assert game.state.ball_position == 78
    assert outcome.yards_gained == 0


def test_accepted_fumble_penalty_reports_net_return_yardage() -> None:
    """Keeping a return-fumble OFF penalty nets 6 yards from the landing spot."""
    game, kicker, receiver = kick_game(kicking_home=True)
    kicker.kickoff[24] = "60"
    receiver.kickoff_return.update({31: "OFF 15", 13: "F + 17"})
    pending = kick(game, True, 24, 31, 13, 30)

    with patch("paydirt.game_engine.random.uniform", return_value=8):
        outcome = game.apply_kickoff_penalty_decision(pending, accept_penalty=True)

    assert outcome.turnover is False
    assert game.state.is_home_possession is False
    assert game.state.ball_position == 11  # 5 + 17, then half-distance assessment back to 11.
    assert outcome.yards_gained == 6


def test_recovered_onside_kick_reports_no_return_yardage() -> None:
    """An onside kick has no return even when the kicking team recovers it."""
    game = make_sample_game()
    game.state.is_home_possession = True

    with patch("paydirt.game_engine.roll_chart_dice", return_value=(15, "Roll 15")), \
            patch("paydirt.game_engine.random.uniform", return_value=5):
        outcome = game.onside_kick(kicking_home=True)

    assert game.state.is_home_possession is True
    assert game.state.ball_position == 47
    assert outcome.yards_gained == 0


def test_failed_onside_kick_reports_no_return_yardage() -> None:
    """An onside kick has no return when the receiving team recovers it."""
    game = make_sample_game()
    game.state.is_home_possession = True

    with patch("paydirt.game_engine.roll_chart_dice", return_value=(10, "Roll 10")), \
            patch("paydirt.game_engine.random.uniform", return_value=5):
        outcome = game.onside_kick(kicking_home=True)

    assert game.state.is_home_possession is False
    assert game.state.ball_position == 53
    assert outcome.yards_gained == 0
