"""
Tests for Running Out the Clock options per official Paydirt rules.

Running Out the Clock options:
A) QB Kneel Down - Automatic -2 yards, 40 seconds consumed
B) Delay of Game - Take intentional 5-yard penalty, adds 10 seconds (not implemented yet)
C) In Bounds - Keeps clock running, costs 5 yards from plays not already in bounds
"""
from unittest.mock import MagicMock, patch

import pytest

from paydirt.game_engine import PaydirtGameEngine
from paydirt.play_resolver import DefenseType, PlayResult, PlayType, ResultType
from tests.game_fixtures import make_sample_game


@pytest.fixture
def game():
    """Create a game engine with mock team charts."""
    home_chart = MagicMock()
    away_chart = MagicMock()
    
    # Set up peripheral data
    home_chart.peripheral = MagicMock()
    home_chart.peripheral.team_name = "Home Team"
    home_chart.peripheral.short_name = "HOM"
    away_chart.peripheral = MagicMock()
    away_chart.peripheral.team_name = "Away Team"
    away_chart.peripheral.short_name = "AWY"
    
    game = PaydirtGameEngine(home_chart, away_chart)
    return game


class TestQbKneelBasics:
    """Tests for QB Kneel basic functionality."""
    
    def test_qb_kneel_loses_2_yards(self, game):
        """QB Kneel should result in automatic 2-yard loss."""
        game.state.ball_position = 50
        game.state.down = 1
        game.state.yards_to_go = 10
        game.state.is_home_possession = True
        
        outcome = game.run_play(PlayType.QB_KNEEL, DefenseType.STANDARD)
        
        assert outcome.yards_gained == -2
        assert game.state.ball_position == 48
        assert "knee" in outcome.description.lower()
    
    def test_qb_kneel_advances_down(self, game):
        """QB Kneel should advance to next down."""
        game.state.ball_position = 50
        game.state.down = 1
        game.state.yards_to_go = 10
        game.state.is_home_possession = True
        
        game.run_play(PlayType.QB_KNEEL, DefenseType.STANDARD)
        
        assert game.state.down == 2
    
    def test_qb_kneel_uses_40_seconds(self, game):
        """QB Kneel should consume 40 seconds."""
        game.state.ball_position = 50
        game.state.down = 1
        game.state.yards_to_go = 10
        game.state.is_home_possession = True
        game.state.time_remaining = 2.0  # 2 minutes
        
        game.run_play(PlayType.QB_KNEEL, DefenseType.STANDARD)
        
        # Should use ~40 seconds (0.667 minutes)
        time_used = 2.0 - game.state.time_remaining
        assert 0.6 <= time_used <= 0.7  # ~40 seconds
    
    def test_qb_kneel_no_dice_rolls(self, game):
        """QB Kneel should not use any dice rolls."""
        game.state.ball_position = 50
        game.state.down = 1
        game.state.yards_to_go = 10
        game.state.is_home_possession = True
        
        with patch('paydirt.game_engine.roll_chart_dice') as mock_roll:
            game.run_play(PlayType.QB_KNEEL, DefenseType.STANDARD)
            mock_roll.assert_not_called()


class TestQbKneelTurnoverOnDowns:
    """Tests for QB Kneel turnover on 4th down."""
    
    def test_kneel_on_4th_down_is_turnover(self, game):
        """Kneeling on 4th down should result in turnover on downs."""
        game.state.ball_position = 50
        game.state.down = 4
        game.state.yards_to_go = 5
        game.state.is_home_possession = True
        
        outcome = game.run_play(PlayType.QB_KNEEL, DefenseType.STANDARD)
        
        assert outcome.turnover is True
        assert "TURNOVER ON DOWNS" in outcome.description


class TestQbKneelSafety:
    """Tests for QB Kneel safety scenarios."""
    
    def test_kneel_at_own_1_is_safety(self, game):
        """Kneeling at own 1-yard line should result in safety."""
        game.state.ball_position = 1
        game.state.down = 1
        game.state.yards_to_go = 10
        game.state.is_home_possession = True
        
        outcome = game.run_play(PlayType.QB_KNEEL, DefenseType.STANDARD)
        
        assert outcome.safety is True
        assert "SAFETY" in outcome.description
    
    def test_kneel_at_own_2_is_safety(self, game):
        """Kneeling at own 2-yard line should result in safety."""
        game.state.ball_position = 2
        game.state.down = 1
        game.state.yards_to_go = 10
        game.state.is_home_possession = True
        
        outcome = game.run_play(PlayType.QB_KNEEL, DefenseType.STANDARD)
        
        assert outcome.safety is True
    
    def test_kneel_at_own_3_is_not_safety(self, game):
        """Kneeling at own 3-yard line should NOT result in safety."""
        game.state.ball_position = 3
        game.state.down = 1
        game.state.yards_to_go = 10
        game.state.is_home_possession = True
        
        outcome = game.run_play(PlayType.QB_KNEEL, DefenseType.STANDARD)
        
        assert outcome.safety is False
        assert game.state.ball_position == 1


class TestQbKneelDownAndDistance:
    """A QB kneel's 2-yard loss updates the distance to gain."""

    @pytest.mark.parametrize(
        ("down", "yards_to_go", "position", "expected_down", "expected_yards_to_go", "expected_position"),
        [
            (1, 10, 50, 2, 12, 48),
            (2, 5, 50, 3, 7, 48),
            (3, 1, 50, 4, 3, 48),
            (1, 5, 95, 2, 7, 93),
            (1, 10, 3, 2, 12, 1),
        ],
    )
    def test_non_safety_kneel_adds_two_to_yards_to_go(
        self, game, down, yards_to_go, position,
        expected_down, expected_yards_to_go, expected_position,
    ):
        game.state.ball_position = position
        game.state.down = down
        game.state.yards_to_go = yards_to_go
        game.state.is_home_possession = True

        outcome = game.run_play(PlayType.QB_KNEEL, DefenseType.STANDARD)

        assert game.state.ball_position == expected_position
        assert game.state.down == expected_down
        assert game.state.yards_to_go == expected_yards_to_go
        assert outcome.down_before == down
        assert outcome.down_after == expected_down
        assert outcome.field_position_after == game.state.field_position_str()

    def test_fourth_down_kneel_switches_possession_at_first_and_ten(self, game):
        game.state.ball_position = 50
        game.state.down = 4
        game.state.yards_to_go = 5
        game.state.is_home_possession = True

        outcome = game.run_play(PlayType.QB_KNEEL, DefenseType.STANDARD)

        assert outcome.turnover is True
        assert outcome.turnover_on_downs is True
        assert outcome.down_after == 1
        assert game.state.is_home_possession is False
        assert game.state.ball_position == 52
        assert game.state.down == 1
        assert game.state.yards_to_go == 10

    @pytest.mark.parametrize("position", [1, 2])
    def test_safety_kneel_preserves_down_and_distance(self, game, position):
        game.state.ball_position = position
        game.state.down = 2
        game.state.yards_to_go = 5
        game.state.is_home_possession = True
        home_score_before = game.state.home_score

        outcome = game.run_play(PlayType.QB_KNEEL, DefenseType.STANDARD)

        assert outcome.safety is True
        assert outcome.turnover is False
        assert game.state.home_score == home_score_before
        assert game.state.away_score == 2
        assert game.state.ball_position == 20
        assert game.state.down == 2
        assert game.state.yards_to_go == 5
        assert game.state.is_home_possession is True
        assert outcome.down_after == 2
        assert game.pending_post_score_action() == "safety_free_kick"


@pytest.fixture
def sample_game():
    return make_sample_game()


class TestQbKneelWithDefensiveTimeout:
    """The corrected distance survives a defensive timeout that preserves time."""

    def test_q4_defensive_timeout_preserves_distance(self, sample_game):
        sample_game.state.ball_position = 50
        sample_game.state.down = 1
        sample_game.state.yards_to_go = 10
        sample_game.state.is_home_possession = True
        sample_game.state.quarter = 4
        sample_game.state.time_remaining = 1.0
        sample_game.state.two_minute_warning_called = True
        sample_game.state.home_score, sample_game.state.away_score = 21, 7

        outcome = sample_game.run_play_with_penalty_procedure(
            PlayType.QB_KNEEL, DefenseType.STANDARD, call_defensive_timeout=True,
        )

        assert outcome.defensive_timeout_used is True
        assert sample_game.state.quarter == 4
        assert sample_game.state.time_remaining == pytest.approx(1.0 - 0.167)
        assert (sample_game.state.down, sample_game.state.yards_to_go) == (2, 12)
        assert sample_game.state.ball_position == 48

    def test_halftime_timeout_rollback_preserves_distance(self, sample_game):
        sample_game.state.ball_position = 50
        sample_game.state.down = 1
        sample_game.state.yards_to_go = 10
        sample_game.state.is_home_possession = True
        sample_game.state.quarter = 2
        sample_game.state.time_remaining = 0.5
        sample_game.state.two_minute_warning_called = True
        sample_game.state.home_score, sample_game.state.away_score = 14, 7

        outcome = sample_game.run_play_with_penalty_procedure(
            PlayType.QB_KNEEL, DefenseType.STANDARD, call_defensive_timeout=True,
        )

        assert outcome.defensive_timeout_used is True
        assert sample_game.state.quarter == 2
        assert not sample_game.state.game_over
        assert sample_game.state.time_remaining == pytest.approx(0.5 - 0.167)
        assert (sample_game.state.down, sample_game.state.yards_to_go) == (2, 12)
        assert sample_game.state.ball_position == 48
        assert sample_game.state.away_timeouts == 2
        assert sample_game.state.home_timeouts == 3


class TestInBoundsDesignation:
    """Tests for In Bounds designation."""
    
    def test_in_bounds_subtracts_5_yards_from_oob_play(self, game):
        """In Bounds should subtract 5 yards from plays that were out of bounds."""
        game.state.ball_position = 50
        game.state.down = 1
        game.state.yards_to_go = 10
        game.state.is_home_possession = True
        
        # Mock a 15-yard gain that was out of bounds
        with patch('paydirt.game_engine.resolve_play') as mock_resolve:
            mock_resolve.return_value = PlayResult(
                result_type=ResultType.YARDS,
                yards=15,
                description="Gain of 15 yards (out of bounds)",
                out_of_bounds=True
            )
            
            outcome = game.run_play(PlayType.END_RUN, DefenseType.STANDARD,
                                   in_bounds_designation=True)
        
        # Should be 15 - 5 = 10 yards
        assert outcome.yards_gained == 10
        assert "In Bounds designation" in outcome.description
    
    def test_in_bounds_not_applied_to_already_in_bounds(self, game):
        """In Bounds penalty should NOT be applied if play was already in bounds."""
        game.state.ball_position = 50
        game.state.down = 1
        game.state.yards_to_go = 10
        game.state.is_home_possession = True
        
        with patch('paydirt.game_engine.resolve_play') as mock_resolve:
            mock_resolve.return_value = PlayResult(
                result_type=ResultType.YARDS,
                yards=12,
                description="Gain of 12 yards",
                out_of_bounds=False  # Already in bounds
            )
            
            outcome = game.run_play(PlayType.LINE_PLUNGE, DefenseType.STANDARD,
                                   in_bounds_designation=True)
        
        # Should NOT subtract 5 yards since play was already in bounds
        assert outcome.yards_gained == 12
        assert "In Bounds designation" not in outcome.description
    
    def test_in_bounds_not_applied_to_incomplete(self, game):
        """In Bounds penalty should NOT be applied to incomplete passes."""
        game.state.ball_position = 50
        game.state.down = 1
        game.state.yards_to_go = 10
        game.state.is_home_possession = True
        
        with patch('paydirt.game_engine.resolve_play') as mock_resolve:
            mock_resolve.return_value = PlayResult(
                result_type=ResultType.INCOMPLETE,
                yards=0,
                description="Incomplete pass"
            )
            
            outcome = game.run_play(PlayType.LONG_PASS, DefenseType.STANDARD,
                                   in_bounds_designation=True)
        
        assert outcome.yards_gained == 0
        assert "In Bounds designation" not in outcome.description
    
    def test_in_bounds_forces_clock_to_run(self, game):
        """In Bounds designation should force clock to keep running."""
        game.state.ball_position = 50
        game.state.down = 1
        game.state.yards_to_go = 10
        game.state.is_home_possession = True
        game.state.time_remaining = 2.0
        
        with patch('paydirt.game_engine.resolve_play') as mock_resolve:
            mock_resolve.return_value = PlayResult(
                result_type=ResultType.YARDS,
                yards=8,
                description="Gain of 8 yards",
                out_of_bounds=True  # Would normally stop clock
            )
            
            game.run_play(PlayType.OFF_TACKLE, DefenseType.STANDARD,
                                   in_bounds_designation=True)
        
        # Clock should have run more than 10-second OOB play
        time_used = 2.0 - game.state.time_remaining
        # In bounds plays use 5-40 seconds, so should be > 0.15 min typically
        assert time_used > 0.08  # More than ~5 seconds


class TestDefenseIgnored:
    """Tests to verify defense doesn't affect special plays."""
    
    def test_qb_kneel_defense_type_ignored(self, game):
        """Defense type should not affect QB Kneel outcome."""
        game.state.ball_position = 50
        game.state.down = 1
        game.state.yards_to_go = 10
        game.state.is_home_possession = True
        
        for def_type in [DefenseType.STANDARD, DefenseType.BLITZ, 
                         DefenseType.SHORT_PASS, DefenseType.LONG_PASS]:
            game.state.ball_position = 50
            game.state.down = 1
            outcome = game.run_play(PlayType.QB_KNEEL, def_type)
            
            assert outcome.yards_gained == -2
