"""
Tests for QB Sneak play per official Paydirt rules.

Official rules:
- QB Sneak is used to gain a single yard
- Only the box COLOR matters from Play #1 (Line Plunge):
  - Green boxes (positive yardage) = 1 yard gain
  - White/Yellow boxes (zero/small/penalty) = No gain
  - Red boxes (fumble) = Fumble at line of scrimmage
- Defense doesn't participate (no defensive dice roll)
"""
from unittest.mock import patch

import pytest

from paydirt.chart_layout import chart_cell_color
from paydirt.chart_loader import (
    DefenseChart,
    OffenseChart,
    PeripheralData,
    SpecialTeamsChart,
    TeamChart,
)
from paydirt.game_engine import PaydirtGameEngine
from paydirt.play_resolver import DefenseType, PlayType, ResultType, resolve_qb_sneak


@pytest.fixture
def mock_offense_chart():
    """Create mock offense chart with various Line Plunge results."""
    return OffenseChart(
        line_plunge={
            10: "5",      # Green box - positive yardage
            11: "3",      # Green box - positive yardage
            12: "-2",     # Red box - negative yardage
            13: "0",      # White/neutral box - zero
            14: "F + 3",  # Red box - fumble
            15: "F - 1",  # Red box - fumble
            16: "OFF 10", # White/Yellow box - penalty
            17: "B",      # Green box - breakaway
            18: "B*",     # Green box - breakaway with modifier
            19: "INT 5",  # Red box - interception (a fumble on a sneak)
            20: "QT",     # Red box - quick throw (a fumble on a sneak)
        },
    )


@pytest.fixture
def mock_special_teams():
    """Create mock special teams chart."""
    return SpecialTeamsChart(
        interception_return={10: "5"},
        kickoff={},
        kickoff_return={},
        punt={},
        punt_return={},
        field_goal={},
        extra_point_no_good=[],
    )


@pytest.fixture
def mock_team_chart(mock_offense_chart, mock_special_teams):
    """Create a mock team chart."""
    return TeamChart(
        peripheral=PeripheralData(
            year=1983,
            team_name="Test",
            team_nickname="Team",
            short_name="TST '83",
            power_rating=50,
            fumble_recovered_range=(10, 27),
            fumble_lost_range=(28, 39),
        ),
        offense=mock_offense_chart,
        defense=DefenseChart(),
        special_teams=mock_special_teams,
        team_dir="",
    )


@pytest.fixture
def game(mock_team_chart):
    """Create a game with mock team charts."""
    return PaydirtGameEngine(mock_team_chart, mock_team_chart)


class TestResolveQbSneak:
    """Tests for resolve_qb_sneak function."""
    
    def test_positive_yardage_is_1_yard_gain(self, mock_offense_chart):
        """Positive yardage (green box) should result in 1 yard gain."""
        result = resolve_qb_sneak(mock_offense_chart, 10)  # "5" in chart
        
        assert result.result_type == ResultType.YARDS
        assert result.yards == 1
        assert "1 yard" in result.description
    
    def test_negative_yardage_is_a_red_box_fumble(self, mock_offense_chart):
        """Negative Line Plunge yardage is printed in a red box, so it is a fumble."""
        # The official color rule makes every red box a fumble at the line of
        # scrimmage, regardless of the printed loss (issue #274).
        result = resolve_qb_sneak(mock_offense_chart, 12)  # "-2" in chart

        assert result.result_type == ResultType.FUMBLE
        assert result.yards == 0
        assert "FUMBLE" in result.description
    
    def test_zero_yardage_is_no_gain(self, mock_offense_chart):
        """Zero yardage (neutral box) should result in no gain."""
        result = resolve_qb_sneak(mock_offense_chart, 13)  # "0" in chart
        
        assert result.result_type == ResultType.YARDS
        assert result.yards == 0
    
    def test_fumble_result_is_fumble_at_los(self, mock_offense_chart):
        """Fumble result (red box) should be fumble at line of scrimmage."""
        result = resolve_qb_sneak(mock_offense_chart, 14)  # "F + 3" in chart
        
        assert result.result_type == ResultType.FUMBLE
        assert result.yards == 0  # Fumble at LOS
        assert "FUMBLE" in result.description
    
    def test_fumble_minus_is_fumble(self, mock_offense_chart):
        """F - X result should also be fumble."""
        result = resolve_qb_sneak(mock_offense_chart, 15)  # "F - 1" in chart
        
        assert result.result_type == ResultType.FUMBLE
        assert result.yards == 0
    
    def test_penalty_is_no_gain(self, mock_offense_chart):
        """Penalty result (white/yellow box) should be no gain."""
        result = resolve_qb_sneak(mock_offense_chart, 16)  # "OFF 10" in chart
        
        assert result.result_type == ResultType.YARDS
        assert result.yards == 0
    
    def test_breakaway_is_1_yard_gain(self, mock_offense_chart):
        """Breakaway result (green box) should be 1 yard gain."""
        result = resolve_qb_sneak(mock_offense_chart, 17)  # "B" in chart
        
        assert result.result_type == ResultType.YARDS
        assert result.yards == 1
    
    def test_breakaway_with_modifier_is_1_yard(self, mock_offense_chart):
        """Breakaway with modifier (B*) should be 1 yard gain."""
        result = resolve_qb_sneak(mock_offense_chart, 18)  # "B*" in chart
        
        assert result.result_type == ResultType.YARDS
        assert result.yards == 1
    
    def test_interception_cell_is_a_fumble(self, mock_offense_chart):
        """An INT cell is a red box, so the color rule makes it a LOS fumble."""
        # Only the box color matters for a sneak; the printed symbol is ignored.
        result = resolve_qb_sneak(mock_offense_chart, 19)  # "INT 5" in chart

        assert result.result_type == ResultType.FUMBLE
        assert result.yards == 0


class TestQbSneakGameEngine:
    """Tests for QB Sneak in game engine."""
    
    def test_qb_sneak_1_yard_gain(self, game):
        """QB Sneak with green box should gain 1 yard."""
        game.state.ball_position = 50
        game.state.is_home_possession = True
        game.state.down = 3
        game.state.yards_to_go = 1
        
        with patch('paydirt.game_engine.roll_chart_dice') as mock_dice:
            mock_dice.return_value = (10, "B1+W0+W0=10")  # Will get "5" = 1 yard
            
            outcome = game.run_play(PlayType.QB_SNEAK, DefenseType.STANDARD)
        
        assert outcome.yards_gained == 1
        assert game.state.ball_position == 51
    
    def test_qb_sneak_no_gain(self, game):
        """QB Sneak with white/yellow box should gain 0 yards."""
        game.state.ball_position = 50
        game.state.is_home_possession = True
        game.state.down = 3
        game.state.yards_to_go = 1
        
        with patch('paydirt.game_engine.roll_chart_dice') as mock_dice:
            mock_dice.return_value = (12, "B1+W1+W1=12")  # Will get "-2" = 0 yards
            
            outcome = game.run_play(PlayType.QB_SNEAK, DefenseType.STANDARD)
        
        assert outcome.yards_gained == 0
        assert game.state.ball_position == 50
    
    def test_qb_sneak_first_down(self, game):
        """QB Sneak should get first down if it gains needed yard."""
        game.state.ball_position = 50
        game.state.is_home_possession = True
        game.state.down = 4
        game.state.yards_to_go = 1
        
        with patch('paydirt.game_engine.roll_chart_dice') as mock_dice:
            mock_dice.return_value = (10, "B1+W0+W0=10")  # 1 yard gain
            
            outcome = game.run_play(PlayType.QB_SNEAK, DefenseType.STANDARD)
        
        assert outcome.first_down is True
        assert game.state.down == 1
    
    def test_qb_sneak_fumble_recovered(self, game):
        """QB Sneak fumble recovered by offense should result in no gain and advance the down."""
        game.state.ball_position = 50
        game.state.is_home_possession = True
        game.state.down = 3  # Start on 3rd down
        
        with patch('paydirt.game_engine.roll_chart_dice') as mock_dice:
            # First call: offensive dice for play (fumble)
            # Second call: recovery roll (15 = recovered)
            mock_dice.side_effect = [
                (14, "B1+W4+W0=14"),  # "F + 3" = fumble
                (15, "B1+W5+W0=15"),  # Recovery roll in range 10-27
            ]
            
            outcome = game.run_play(PlayType.QB_SNEAK, DefenseType.STANDARD)
        
        assert outcome.turnover is False
        assert "RECOVERED" in outcome.description
        assert game.state.down == 4  # Down should advance to 4th
    
    def test_qb_sneak_fumble_lost(self, game):
        """QB Sneak fumble lost should result in turnover."""
        game.state.ball_position = 50
        game.state.is_home_possession = True
        
        with patch('paydirt.game_engine.roll_chart_dice') as mock_dice:
            # First call: offensive dice for play (fumble)
            # Second call: recovery roll (30 = lost)
            mock_dice.side_effect = [
                (14, "B1+W4+W0=14"),  # "F + 3" = fumble
                (30, "B2+W5+W5=30"),  # Recovery roll in range 28-39 = lost
            ]
            
            outcome = game.run_play(PlayType.QB_SNEAK, DefenseType.STANDARD)
        
        assert outcome.turnover is True
        assert "LOST" in outcome.description
        assert game.state.is_home_possession is False
    
    def test_qb_sneak_fumble_lost_correct_field_position(self, game):
        """QB Sneak fumble lost should place ball at correct field position for defense.
        
        This tests the fix for a bug where ball position was incorrectly flipped twice
        after switch_possession() was called.
        """
        # Ball at offense's 16-yard line (84 yards from opponent's goal)
        game.state.ball_position = 16
        game.state.is_home_possession = True
        
        with patch('paydirt.game_engine.roll_chart_dice') as mock_dice:
            mock_dice.side_effect = [
                (14, "B1+W4+W0=14"),  # Fumble
                (30, "B2+W5+W5=30"),  # Recovery roll = lost
            ]
            
            outcome = game.run_play(PlayType.QB_SNEAK, DefenseType.STANDARD)
        
        assert outcome.turnover is True
        # Defense recovers at the 16-yard line from offense's perspective
        # After switch_possession(), this becomes 100 - 16 = 84 from defense's perspective
        # Defense is now at their own 84-yard line (16 yards from scoring)
        assert game.state.ball_position == 84
        assert game.state.is_home_possession is False
    
    def test_qb_sneak_touchdown(self, game):
        """QB Sneak at goal line should score touchdown."""
        game.state.ball_position = 99  # 1 yard from goal
        game.state.is_home_possession = True
        initial_score = game.state.home_score
        
        with patch('paydirt.game_engine.roll_chart_dice') as mock_dice:
            mock_dice.return_value = (10, "B1+W0+W0=10")  # 1 yard gain
            
            outcome = game.run_play(PlayType.QB_SNEAK, DefenseType.STANDARD)
        
        assert outcome.touchdown is True
        assert game.state.home_score == initial_score + 6
    
    def test_qb_sneak_updates_rushing_stats(self, game):
        """QB Sneak should update rushing stats."""
        game.state.ball_position = 50
        game.state.is_home_possession = True
        initial_yards = game.state.offense_stats.rushing_yards
        initial_total = game.state.offense_stats.total_yards
        
        with patch('paydirt.game_engine.roll_chart_dice') as mock_dice:
            mock_dice.return_value = (10, "B1+W0+W0=10")  # 1 yard gain
            
            game.run_play(PlayType.QB_SNEAK, DefenseType.STANDARD)
        
        assert game.state.offense_stats.rushing_yards == initial_yards + 1
        assert game.state.offense_stats.total_yards == initial_total + 1


class TestQbSneakDefenseNotParticipating:
    """Tests to verify defense doesn't participate in QB Sneak."""
    
    def test_defense_type_ignored(self, game):
        """Defense type should be ignored for QB Sneak."""
        game.state.ball_position = 50
        game.state.is_home_possession = True
        
        with patch('paydirt.game_engine.roll_chart_dice') as mock_dice:
            mock_dice.return_value = (10, "B1+W0+W0=10")
            
            # Try with different defense types - result should be same
            outcome1 = game.run_play(PlayType.QB_SNEAK, DefenseType.STANDARD)
        
        game.state.ball_position = 50  # Reset
        
        with patch('paydirt.game_engine.roll_chart_dice') as mock_dice:
            mock_dice.return_value = (10, "B1+W0+W0=10")
            
            outcome2 = game.run_play(PlayType.QB_SNEAK, DefenseType.BLITZ)
        
        # Both should have same result since defense doesn't participate
        assert outcome1.yards_gained == outcome2.yards_gained


@pytest.mark.parametrize("raw_result", ["OFF 10", "DEF 5X", "PI 15", "off 5"])
def test_sneak_explains_ignored_penalty(mock_offense_chart, raw_result: str) -> None:
    """Keep the chart value, but explain why no penalty or reroll occurs."""
    mock_offense_chart.line_plunge[16] = raw_result
    result = resolve_qb_sneak(mock_offense_chart, 16)
    assert result.result_type == ResultType.YARDS
    assert result.yards == 0
    assert result.raw_result == raw_result
    assert result.rule_explanation == (
        f'QB sneak rule: "{raw_result}" is treated as no gain. '
        "No penalty is enforced; no re-roll is required."
    )


@pytest.mark.parametrize("roll", [19, 20])
def test_sneak_treats_int_and_qt_boxes_as_fumbles(mock_offense_chart, roll: int) -> None:
    """INT and QT cells are red boxes, so the color rule makes them fumbles."""
    result = resolve_qb_sneak(mock_offense_chart, roll)
    assert result.result_type == ResultType.FUMBLE
    assert result.yards == 0
    assert result.rule_explanation is None


@pytest.mark.parametrize("roll", [10, 12, 13, 14, 17])
def test_sneak_without_special_chart_result_has_no_explanation(mock_offense_chart, roll: int) -> None:
    # Ordinary numeric results need no rule explanation; red "-2" is a fumble
    # and neutral "0" is an ordinary no-gain cell (issue #274).
    assert resolve_qb_sneak(mock_offense_chart, roll).rule_explanation is None


@pytest.mark.parametrize("compact", [True, False])
@pytest.mark.parametrize("home_possession", [True, False])
def test_sneak_penalty_explanation_reaches_cli(game, capsys, compact: bool, home_possession: bool) -> None:
    """The actual fourth-down outcome carries its explanation into both CLI modes."""
    from paydirt.interactive_game import display_play_result

    game.state.is_home_possession = home_possession
    game.state.ball_position = 86
    game.state.down = 4
    game.state.yards_to_go = 1
    with patch("paydirt.game_engine.roll_chart_dice", return_value=(16, "B1+W1+W4=16")) as dice:
        outcome = game.run_play_with_penalty_procedure(PlayType.QB_SNEAK, DefenseType.STANDARD)
    dice.assert_called_once()
    assert outcome.yards_gained == 0
    assert not outcome.pending_penalty_decision
    assert game.state.is_home_possession != home_possession
    assert game.state.ball_position == 14
    assert outcome.result.rule_explanation is not None
    with patch("paydirt.interactive_game.COMPACT_MODE", compact):
        display_play_result(game, outcome, PlayType.QB_SNEAK, DefenseType.STANDARD,
                            human_team="home", offense_was_home=home_possession)
    output = capsys.readouterr().out
    assert outcome.result.rule_explanation in output
    assert "OFF 10" in output


def test_ordinary_result_has_no_rule_explanation() -> None:
    from paydirt.play_resolver import parse_result_string

    assert parse_result_string("5").rule_explanation is None


class TestQbSneakColorRule:
    """QB Sneak is color-only: green=1 yard, yellow=no gain, red=fumble (issue #274)."""

    @pytest.mark.parametrize(
        "cell,expected_type,expected_yards",
        [
            ("5", ResultType.YARDS, 1),
            ("B", ResultType.YARDS, 1),
            ("B*", ResultType.YARDS, 1),
            # A green TD cell is still just a 1-yard sneak per the color rule.
            ("TD", ResultType.YARDS, 1),
            ("0", ResultType.YARDS, 0),
            ("-2", ResultType.FUMBLE, 0),
            ("-1*", ResultType.FUMBLE, 0),
            ("OFF 10", ResultType.YARDS, 0),
            ("DEF 5", ResultType.YARDS, 0),
            ("PI 10", ResultType.YARDS, 0),
            ("BLACK", ResultType.YARDS, 0),
            ("INC", ResultType.YARDS, 0),
            ("F + 3", ResultType.FUMBLE, 0),
            ("F - 1", ResultType.FUMBLE, 0),
            ("INT 5", ResultType.FUMBLE, 0),
            ("QT", ResultType.FUMBLE, 0),
        ],
    )
    def test_cell_follows_the_official_box_color(
        self, cell: str, expected_type: ResultType, expected_yards: int,
    ) -> None:
        from paydirt.chart_loader import OffenseChart

        result = resolve_qb_sneak(OffenseChart(line_plunge={10: cell}), 10)
        assert result.result_type == expected_type, f"{cell!r} should resolve by box color"
        assert result.yards == expected_yards


@pytest.mark.parametrize(("cell", "color"), [
    ("5", "green"),
    ("B*", "green"),
    ("0", "neutral"),
    ("-1", "red"),
    ("-2*", "red"),
    ("OFF 10", "yellow"),
    ("DEF 5X", "yellow"),
    ("INT 5", "red"),
    ("QT", "red"),
    ("F + 3", "red"),
    ("BLACK", "black"),
    ("INC", "black"),
])
def test_sneak_and_viewer_share_the_printed_color_mapping(cell: str, color: str) -> None:
    """Keep the sneak rule on the same token-to-color mapping the viewer shows."""
    assert chart_cell_color(cell) == color
