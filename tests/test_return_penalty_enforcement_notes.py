"""Return-foul notes must match the half-distance yards the box score records (#356).

A return-chart OFF/DEF cell is enforced against the end of the return, capped at
half the distance to the offending team's goal. When the cap binds, the play-log
note and choice descriptions must state the enforced yardage (alongside the
nominal chart value) so they agree with the penalty yards charged in the stats.
When the full nominal foul fits, every note is unchanged.
"""

from unittest.mock import patch

from paydirt.play_resolver import DefenseType, PlayType
from tests.game_fixtures import make_sample_game
from tests.test_kickoff_return_penalties import kick, kick_game
from tests.test_return_chart_rules import game_with_return_chart, interception, run


def rolls(*values):
    return [(value, f"Roll{value}") for value in values]


def run_punt(game, *dice):
    with (patch("paydirt.game_engine.roll_chart_dice", side_effect=rolls(*dice)) as mock,
          patch("paydirt.game_engine.random.uniform", return_value=8)):
        outcome = game.run_play(PlayType.PUNT, DefenseType.STANDARD)
    assert mock.call_count == len(dice), "every listed roll is consumed and no other"
    return outcome


class TestKickoffReturnFoulNotes:
    def test_returner_foul_reports_half_distance_enforcement(self) -> None:
        game, kicker, receiver = kick_game()
        kicker.kickoff[24] = "60"  # Lands at the 5.
        receiver.kickoff_return.update({31: "OFF 15", 13: "24"})  # Ends at 29; 14 enforced.
        outcome = kick(game, True, 24, 31, 13)
        assert (game.state.ball_position, game.state.down, game.state.yards_to_go) == (15, 1, 10)
        assert (game.state.away_stats.penalties, game.state.away_stats.penalty_yards) == (1, 14)
        assert "OFF 15 on the return assessed (14 enforced)" in outcome.description
        assert 'RT:31→"OFF 15"' in outcome.description
        assert 'RT reroll:13→"24"' in outcome.description
        assert outcome.yards_gained == 10  # Net return from the landing spot at the 5.

    def test_kicking_foul_reports_half_distance_enforcement(self) -> None:
        game, kicker, receiver = kick_game()
        kicker.kickoff[24] = "60"
        receiver.kickoff_return.update({31: "DEF 10", 13: "85"})  # Ends at 90; 5 enforced.
        outcome = kick(game, True, 24, 31, 13)
        assert game.state.ball_position == 95
        assert (game.state.home_stats.penalties, game.state.home_stats.penalty_yards) == (1, 5)
        assert "DEF 10 on the return assessed (5 enforced)" in outcome.description

    def test_note_is_unchanged_when_the_full_foul_fits(self) -> None:
        game, kicker, receiver = kick_game()
        kicker.kickoff[24] = "60"
        receiver.kickoff_return.update({31: "OFF 15", 13: "30"})  # Ends at 35; 15 enforced.
        outcome = kick(game, True, 24, 31, 13)
        assert game.state.ball_position == 20
        assert (game.state.away_stats.penalties, game.state.away_stats.penalty_yards) == (1, 15)
        assert "OFF 15 on the return assessed." in outcome.description
        assert "enforced" not in outcome.description

    def test_taken_foul_after_a_fumble_reports_half_distance_enforcement(self) -> None:
        game, kicker, receiver = kick_game()
        kicker.kickoff[24] = "60"
        receiver.kickoff_return.update({31: "OFF 15", 13: "F + 17"})  # Fumble at 22; 11 enforced.
        pending = kick(game, True, 24, 31, 13, 30)  # Kicking team recovers.
        assert pending.pending_penalty_decision is True
        assert "OFF 15 (11 enforced)" in pending.description
        assert "(11 enforced)" in pending.penalty_choice.penalty_options[0].description
        with patch("paydirt.game_engine.random.uniform", return_value=8):
            outcome = game.apply_kickoff_penalty_decision(pending, accept_penalty=True)
        assert game.state.is_home_possession is False
        assert game.state.ball_position == 11
        assert (game.state.away_stats.penalties, game.state.away_stats.penalty_yards) == (1, 11)
        assert "takes the OFF 15 penalty (11 enforced) instead of the recovery" in outcome.description

    def test_declined_foul_keeps_the_nominal_chart_yards(self) -> None:
        game, kicker, receiver = kick_game()
        kicker.kickoff[24] = "60"
        receiver.kickoff_return.update({31: "OFF 15", 13: "F + 17"})
        pending = kick(game, True, 24, 31, 13, 30)
        with patch("paydirt.game_engine.random.uniform", return_value=8):
            outcome = game.apply_kickoff_penalty_decision(pending, accept_penalty=False)
        assert game.state.is_home_possession is True
        assert game.state.away_stats.penalties == 0
        assert "OFF 15 on the return declined by HOME; the recovery stands" in outcome.description


class TestInterceptionReturnFoulNotes:
    def test_interception_returner_foul_reports_half_distance_enforcement(self) -> None:
        game = game_with_return_chart({35: "OFF 15", 20: "16"}, returning_home=False)
        game.state.ball_position = 80  # Intercepted at the away 13; return ends at 29.
        outcome = run(game, interception(), 35, 20)
        assert game.state.is_home_possession is False
        assert (game.state.ball_position, game.state.down, game.state.yards_to_go) == (15, 1, 10)
        assert (game.state.away_stats.penalties, game.state.away_stats.penalty_yards) == (1, 14)
        assert "OFF 15 on the return assessed (14 enforced)" in outcome.description
        assert 'Ret:35→"OFF 15"' in outcome.description
        assert 'Ret reroll:20→"16"' in outcome.description


class TestPuntReturnFoulNotes:
    def test_punt_returner_foul_reports_half_distance_enforcement(self) -> None:
        game = make_sample_game()
        game.state.is_home_possession = True
        game.state.ball_position, game.state.down, game.state.yards_to_go = 41, 4, 2
        game.state.possession_team.special_teams.punt[10] = "54"  # Lands at the receiving 5.
        game.state.defense_team.special_teams.punt_return.update({12: "OFF 10", 13: "9"})
        outcome = run_punt(game, 10, 12, 13)  # Ends at 14; 7 enforced.
        assert game.state.is_home_possession is False
        assert (game.state.ball_position, game.state.down, game.state.yards_to_go) == (7, 1, 10)
        assert (game.state.away_stats.penalties, game.state.away_stats.penalty_yards) == (1, 7)
        assert "OFF 10 on the return assessed (7 enforced)" in outcome.description
        assert "AWAY ball at AWAY 7" in outcome.description
        assert 'Ret:12→"OFF 10"' in outcome.description
        assert 'Ret reroll:13→"9"' in outcome.description

    def test_punt_keep_result_reports_half_distance_enforcement(self) -> None:
        game = make_sample_game()
        game.state.is_home_possession = True
        game.state.ball_position, game.state.down, game.state.yards_to_go = 1, 4, 10
        game.state.possession_team.special_teams.punt[14] = "OFF 15"
        game.state.possession_team.special_teams.punt[15] = "10†"  # Downed at the receiving 89.
        pending = run_punt(game, 14, 15)
        assert pending.pending_penalty_decision is True
        assert "Keep return + 5 yards (OFF 15)" in pending.penalty_choice.penalty_options[1].description
        outcome = game.apply_punt_penalty_decision(pending, accept_penalty=True, penalty_index=1)
        assert game.state.is_home_possession is False
        assert game.state.ball_position == 94  # 89 + 5, half the distance to the goal.
        assert (game.state.home_stats.penalties, game.state.home_stats.penalty_yards) == (1, 5)
        assert "Receiving team keeps result + 5 yards (OFF 15)" in outcome.description
        assert f"to {game.state.field_position_str()}" in outcome.description


class TestKickoffFiveVsFifteenNote:
    def test_kickoff_five_vs_fifteen_reports_half_distance_enforcement(self) -> None:
        game, kicker, receiver = kick_game()
        kicker.kickoff.update({10: "DEF 5", 24: "60"})  # Kicking-team 5; lands at the 5.
        receiver.kickoff_return[31] = "OFF 15"  # Receiving-team 15.
        outcome = kick(game, True, 10, 24, 31)
        assert outcome.pending_penalty_decision is False
        assert game.state.is_home_possession is False
        assert game.state.ball_position == 2  # Unchanged legacy half-distance spot.
        assert (game.state.away_stats.penalties, game.state.away_stats.penalty_yards) == (1, 3)
        assert "15 yards enforced from the catch (3 enforced)" in outcome.description
        assert "15 yards enforced from the catch." not in outcome.description


class TestPendingFumbleChoiceWording:
    def test_full_fit_pending_option_keeps_original_wording(self) -> None:
        game, kicker, receiver = kick_game()
        kicker.kickoff[24] = "60"
        receiver.kickoff_return.update({31: "OFF 15", 13: "F + 40"})  # Fumble at 45; 15 fits.
        pending = kick(game, True, 24, 31, 13, 30)
        option = pending.penalty_choice.penalty_options[0]
        assert option.description == "OFF 15 on the return (AWAY keeps the ball)"
        assert "OFF 15 against AWAY" in pending.description
        assert "enforced" not in pending.description
        assert "enforced" not in option.description
