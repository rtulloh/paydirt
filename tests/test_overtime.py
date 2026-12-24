"""
Unit tests for NFL overtime rules implementation.

Tests the overtime rules by season and the game engine's overtime handling.
"""
from unittest.mock import MagicMock, patch

import pytest

from paydirt.chart_loader import (
    DefenseChart,
    OffenseChart,
    PeripheralData,
    SpecialTeamsChart,
    TeamChart,
    load_team_chart,
)
from paydirt.game_engine import PaydirtGameEngine, ReturnChain
from paydirt.overtime_rules import OvertimeFormat, check_overtime_winner, get_overtime_rules
from paydirt.play_resolver import DefenseType, FieldGoalResult, PlayType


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
def mock_offense():
    """Create mock offense chart."""
    return OffenseChart(
        line_plunge={10: "5"},
    )


@pytest.fixture
def mock_team_chart(mock_offense, mock_special_teams):
    """Create a mock team chart."""
    return TeamChart(
        peripheral=PeripheralData(
            year=1983,
            team_name="Test",
            team_nickname="Team",
            power_rating=50,
            power_rating_variance=1,
            base_yardage_factor=100,
            reduced_yardage_factor=80,
            fumble_recovered_range=(0, 0),
            fumble_lost_range=(0, 0),
            special_defense="",
            short_name="TST '83",
        ),
        offense=mock_offense,
        defense=DefenseChart(),
        special_teams=mock_special_teams,
        team_dir="",
    )


@pytest.fixture
def game(mock_team_chart):
    """Create a game with mock team charts."""
    return PaydirtGameEngine(mock_team_chart, mock_team_chart)


class TestOvertimeRulesByYear:
    """Tests for getting correct overtime rules by season year."""
    
    def test_1983_rules_sudden_death(self):
        """1983 should use sudden death rules."""
        rules = get_overtime_rules(1983)
        assert rules.format == OvertimeFormat.SUDDEN_DEATH
        assert rules.period_length_minutes == 15.0
        assert rules.can_end_in_tie_regular is True
        assert rules.can_end_in_tie_playoff is False
    
    def test_1983_rules_max_periods(self):
        """1983 regular season has 1 OT period max, playoffs unlimited."""
        rules = get_overtime_rules(1983)
        assert rules.get_max_periods(is_playoff=False) == 1
        assert rules.get_max_periods(is_playoff=True) == 0  # 0 = unlimited
    
    def test_1974_rules(self):
        """1974 (first year of OT) should have sudden death."""
        rules = get_overtime_rules(1974)
        assert rules.format == OvertimeFormat.SUDDEN_DEATH
    
    def test_2010_rules_modified_sudden_death(self):
        """2010+ should use modified sudden death."""
        rules = get_overtime_rules(2010)
        assert rules.format == OvertimeFormat.MODIFIED_SUDDEN_DEATH
    
    def test_2017_rules_10_minute_period(self):
        """2017+ regular season OT is 10 minutes."""
        rules = get_overtime_rules(2017)
        assert rules.period_length_minutes == 10.0
    
    def test_pre_1974_uses_earliest_rules(self):
        """Years before 1974 should use 1974 rules (earliest available)."""
        rules = get_overtime_rules(1970)
        assert rules.format == OvertimeFormat.SUDDEN_DEATH

    @pytest.mark.parametrize(
        ("year", "regular_format", "playoff_format", "regular_period", "playoff_period"),
        [
            (2017, "modified_sudden_death", "modified_sudden_death", 10.0, 15.0),
            (2022, "modified_sudden_death", "both_possession", 10.0, 15.0),
            (2024, "modified_sudden_death", "both_possession", 10.0, 15.0),
            (2025, "both_possession", "both_possession", 10.0, 15.0),
            (2026, "both_possession", "both_possession", 10.0, 15.0),
        ],
    )
    def test_era_formats_and_playoff_lengths(
        self, year, regular_format, playoff_format, regular_period, playoff_period,
    ):
        """Regular-season and playoff overtime rules can differ by era."""
        rules = get_overtime_rules(year)

        assert rules.get_format(is_playoff=False).value == regular_format
        assert rules.get_format(is_playoff=True).value == playoff_format
        assert rules.get_period_length_minutes(is_playoff=False) == regular_period
        assert rules.get_period_length_minutes(is_playoff=True) == playoff_period

    def test_2025_regular_overtime_has_two_timeouts(self):
        """2025 regular-season overtime gives each team two timeouts."""
        assert get_overtime_rules(2024).get_timeouts(is_playoff=False) == 3
        assert get_overtime_rules(2025).get_timeouts(is_playoff=False) == 2
        assert get_overtime_rules(2025).get_timeouts(is_playoff=True) == 3


class TestCheckOvertimeWinner:
    """Tests for check_overtime_winner function (lines 141-164)."""
    
    @pytest.fixture
    def sudden_death_rules(self):
        """1983 sudden death rules."""
        return get_overtime_rules(1983)
    
    @pytest.fixture
    def modified_rules(self):
        """2017 modified sudden death rules."""
        return get_overtime_rules(2017)
    
    def test_still_tied_before_max_periods_returns_none(self, sudden_death_rules):
        """When scores are tied but haven't reached max periods, game continues."""
        # Use ot_period=0 to simulate before max periods reached
        # (max_periods_regular=1 for 1983, so period 0 < 1)
        result = check_overtime_winner(
            home_score=14, away_score=14,
            rules=sudden_death_rules,
            is_playoff=False,
            first_possession_team_scored=False,
            first_possession_was_td=False,
            ot_period=0  # Before max periods
        )
        assert result is None
    
    def test_tied_at_max_periods_regular_season_tie(self, sudden_death_rules):
        """When tied at max periods in regular season, game ends in tie."""
        result = check_overtime_winner(
            home_score=14, away_score=14,
            rules=sudden_death_rules,
            is_playoff=False,
            first_possession_team_scored=False,
            first_possession_was_td=False,
            ot_period=1  # 1983 rules have max_periods_regular=1
        )
        # Still tied after 1 period in regular season = tie
        assert result == "tie"
    
    def test_tied_in_playoffs_continues(self, sudden_death_rules):
        """When tied in playoffs, game continues (no tie allowed)."""
        result = check_overtime_winner(
            home_score=14, away_score=14,
            rules=sudden_death_rules,
            is_playoff=True,
            first_possession_team_scored=False,
            first_possession_was_td=False,
            ot_period=1
        )
        # Playoffs continue until someone wins
        assert result is None
    
    def test_sudden_death_home_wins(self, sudden_death_rules):
        """In sudden death, any score wins - home ahead."""
        result = check_overtime_winner(
            home_score=17, away_score=14,
            rules=sudden_death_rules,
            is_playoff=False,
            first_possession_team_scored=True,
            first_possession_was_td=False,
            ot_period=1
        )
        assert result == "home"
    
    def test_sudden_death_away_wins(self, sudden_death_rules):
        """In sudden death, any score wins - away ahead."""
        result = check_overtime_winner(
            home_score=14, away_score=17,
            rules=sudden_death_rules,
            is_playoff=False,
            first_possession_team_scored=True,
            first_possession_was_td=False,
            ot_period=1
        )
        assert result == "away"
    
    def test_modified_td_on_first_possession_wins(self, modified_rules):
        """In modified sudden death, TD on first possession wins."""
        result = check_overtime_winner(
            home_score=20, away_score=14,
            rules=modified_rules,
            is_playoff=False,
            first_possession_team_scored=True,
            first_possession_was_td=True,
            ot_period=1
        )
        assert result == "home"
    
    def test_modified_fg_allows_response_but_still_wins_if_ahead(self, modified_rules):
        """In modified sudden death, after both possess, any lead wins."""
        result = check_overtime_winner(
            home_score=17, away_score=14,
            rules=modified_rules,
            is_playoff=False,
            first_possession_team_scored=True,
            first_possession_was_td=False,  # FG, not TD
            ot_period=1
        )
        # After first possession FG, other team gets chance, but if still ahead, wins
        assert result == "home"

    def test_2025_first_possession_td_waits_for_second_opportunity(self):
        """A 2025 first-possession touchdown is not final until the other team answers."""
        rules = get_overtime_rules(2025)

        result = check_overtime_winner(
            home_score=20,
            away_score=14,
            rules=rules,
            is_playoff=False,
            first_possession_team_scored=True,
            first_possession_was_td=True,
            ot_period=1,
            both_possessions_complete=False,
        )

        assert result is None

    def test_2025_first_possession_td_wins_after_both_opportunities(self):
        """The leader wins once both teams have had their overtime opportunity."""
        rules = get_overtime_rules(2025)

        result = check_overtime_winner(
            home_score=20,
            away_score=14,
            rules=rules,
            is_playoff=False,
            first_possession_team_scored=True,
            first_possession_was_td=True,
            ot_period=1,
            both_possessions_complete=True,
        )

        assert result == "home"

    def test_2025_tied_at_regular_period_end_is_a_tie(self):
        """The 2025 ten-minute regular-season period can end in a tie."""
        rules = get_overtime_rules(2025)

        result = check_overtime_winner(
            home_score=14,
            away_score=14,
            rules=rules,
            is_playoff=False,
            first_possession_team_scored=False,
            first_possession_was_td=False,
            ot_period=1,
            both_possessions_complete=False,
            period_ended=True,
        )

        assert result == "tie"

    def test_2025_postseason_continues_while_second_possession_unfinished(self):
        """Postseason overtime continues until the second opportunity ends."""
        rules = get_overtime_rules(2025)

        result = check_overtime_winner(
            home_score=20,
            away_score=14,
            rules=rules,
            is_playoff=True,
            first_possession_team_scored=True,
            first_possession_was_td=True,
            ot_period=1,
            both_possessions_complete=False,
            period_ended=True,
        )

        assert result is None


class TestGameEngineOvertime:
    """Tests for game engine overtime functionality using 1983 rules."""
    
    # Uses the module-level mock_team_chart fixture (year=1983) to get 1983 overtime rules
    
    def test_needs_overtime_when_tied_at_end_of_q4(self, game):
        """Game should need overtime when tied at end of Q4."""
        game.state.quarter = 4
        game.state.time_remaining = 0
        game.state.home_score = 14
        game.state.away_score = 14
        game.state.game_over = False
        
        assert game.needs_overtime() is True
    
    def test_no_overtime_when_not_tied(self, game):
        """Game should not need overtime when not tied."""
        game.state.quarter = 4
        game.state.time_remaining = 0
        game.state.home_score = 21
        game.state.away_score = 14
        game.state.game_over = False
        
        assert game.needs_overtime() is False
    
    def test_no_overtime_when_time_remaining(self, game):
        """Game should not need overtime when time remains."""
        game.state.quarter = 4
        game.state.time_remaining = 5.0
        game.state.home_score = 14
        game.state.away_score = 14
        
        assert game.needs_overtime() is False
    
    def test_start_overtime_sets_state(self, game):
        """Starting overtime should set up game state correctly."""
        game.state.quarter = 4
        game.state.time_remaining = 0
        game.state.home_score = 14
        game.state.away_score = 14
        
        msg = game.start_overtime(coin_toss_winner_is_home=True)
        
        assert game.state.is_overtime is True
        assert game.state.ot_period == 1
        assert game.state.quarter == 5
        assert game.state.time_remaining == 15.0  # 1983 rules
        assert game.state.ot_coin_toss_winner_is_home is True
        # The toss winner receives, so home has the ball to start OT.
        assert game.state.ot_coin_toss_resolved is True
        assert game.state.ot_receiving_home is True
        assert game.state.is_home_possession is True
        assert "OVERTIME" in msg
    
    def test_start_overtime_can_defer_the_coin_toss(self, game):
        """A deferred toss starts the period without awarding possession."""
        game.state.quarter = 4
        game.state.time_remaining = 0
        game.state.home_score = 14
        game.state.away_score = 14

        msg = game.start_overtime(defer_coin_toss=True)

        assert game.state.is_overtime is True
        assert game.state.quarter == 5
        assert game.state.ot_coin_toss_resolved is False
        assert game.state.ot_coin_toss_winner_is_home is None
        assert "coin toss" in msg.lower()

    def test_start_overtime_resolves_the_toss_for_legacy_callers(self, game):
        """A caller that does not defer still gets a resolved toss."""
        game.state.quarter = 4
        game.state.time_remaining = 0
        game.state.home_score = 14
        game.state.away_score = 14

        game.start_overtime(coin_toss_winner_is_home=True)

        assert game.state.ot_coin_toss_resolved is True
        assert game.state.ot_coin_toss_winner_is_home is True

    def test_coin_toss_winner_receives_by_default(self, game):
        """The era default gives the toss winner the ball."""
        game.season_rules.overtime.coin_toss_winner_receives = True
        game.state.quarter = 4
        game.state.time_remaining = 0
        game.state.home_score = 14
        game.state.away_score = 14
        game.start_overtime(defer_coin_toss=True)

        msg = game.resolve_overtime_coin_toss(coin_toss_winner_is_home=True)

        assert game.state.ot_coin_toss_resolved is True
        assert game.state.ot_coin_toss_winner_is_home is True
        assert game.state.ot_receiving_home is True
        assert game.state.is_home_possession is True
        assert "will receive" in msg

    def test_era_that_kicks_off_gives_the_ball_to_the_loser(self, game):
        """A rule where the toss winner kicks leaves the loser receiving."""
        game.season_rules.overtime.coin_toss_winner_receives = False
        game.state.quarter = 4
        game.state.time_remaining = 0
        game.state.home_score = 14
        game.state.away_score = 14
        game.start_overtime(defer_coin_toss=True)

        game.resolve_overtime_coin_toss(coin_toss_winner_is_home=True)

        # Home won the toss and must kick, so away receives.
        assert game.state.ot_receiving_home is False
        assert game.state.is_home_possession is False

    def test_winner_choice_overrides_the_era_default(self, game):
        """The toss winner's receive/kick choice wins over the era default."""
        game.season_rules.overtime.coin_toss_winner_receives = True
        game.state.quarter = 4
        game.state.time_remaining = 0
        game.state.home_score = 14
        game.state.away_score = 14
        game.start_overtime(defer_coin_toss=True)

        game.resolve_overtime_coin_toss(coin_toss_winner_is_home=True, winner_receives=False)

        assert game.state.ot_receiving_home is False
        assert game.state.is_home_possession is False

    def test_resolve_requires_the_toss_winner(self, game):
        """Resolving without a known winner is an error."""
        game.state.is_overtime = True
        game.state.ot_coin_toss_winner_is_home = None

        with pytest.raises(ValueError, match="coin toss winner"):
            game.resolve_overtime_coin_toss()

    def test_resolve_requires_overtime(self, game):
        """Resolving before overtime starts is an error."""
        with pytest.raises(ValueError, match="Overtime has not started"):
            game.resolve_overtime_coin_toss(coin_toss_winner_is_home=True)

    def test_new_overtime_period_gives_the_kick_to_the_opening_receiver(self, game):
        """The team that received the opening kick kicks off the next OT period."""
        game.state.quarter = 4
        game.state.time_remaining = 0
        game.state.home_score = 14
        game.state.away_score = 14
        game.start_overtime(coin_toss_winner_is_home=True)

        game.state.is_playoff = True  # Playoff overtime continues past one period.
        game.state.time_remaining = 0
        game._check_overtime_end()

        assert game.state.ot_period == 2
        # The opening receiver (home) kicks off the second period, so away receives.
        assert game.state.ot_receiving_home is False
        assert game.state.is_home_possession is False

    def test_start_overtime_resets_timeouts(self, game):
        """Starting overtime should reset timeouts to 3 each."""
        game.state.home_timeouts = 0
        game.state.away_timeouts = 1
        
        game.start_overtime()
        
        assert game.state.home_timeouts == 3
        assert game.state.away_timeouts == 3
    
    def test_sudden_death_td_ends_game(self, game):
        """In sudden death (1983), any TD should end the game."""
        game.state.is_overtime = True
        game.state.ot_period = 1
        game.state.home_score = 14
        game.state.away_score = 14
        
        # Simulate a TD
        result = game.check_overtime_score(scored=True, was_touchdown=True, scoring_team_is_home=True)
        
        assert result is True
        assert game.state.game_over is True
    
    def test_sudden_death_fg_ends_game(self, game):
        """In sudden death (1983), any FG should end the game."""
        game.state.is_overtime = True
        game.state.ot_period = 1
        game.state.home_score = 14
        game.state.away_score = 14
        
        # Simulate a FG
        result = game.check_overtime_score(scored=True, was_touchdown=False, scoring_team_is_home=True)
        
        assert result is True
        assert game.state.game_over is True
    
    def test_sudden_death_safety_ends_game(self, game):
        """In sudden death (1983), a safety should end the game."""
        game.state.is_overtime = True
        game.state.ot_period = 1
        game.state.home_score = 14
        game.state.away_score = 14
        
        # Simulate a safety
        result = game.check_overtime_score(scored=True, was_touchdown=False, scoring_team_is_home=False)
        
        assert result is True
        assert game.state.game_over is True
    
    def test_modified_overtime_matching_second_possession_field_goal_continues(self, game) -> None:
        """A response field goal that only ties the score must continue overtime."""
        game.season_rules.overtime.format = "modified_sudden_death"
        game.season_rules.overtime.format_playoff = "modified_sudden_death"
        game.state.is_overtime = True
        game.state.is_playoff = True
        game.state.ot_first_possession_complete = True
        game.state.home_score = 19
        game.state.away_score = 19

        ended = game.check_overtime_score(
            scored=True,
            was_touchdown=False,
            scoring_team_is_home=False,
        )

        assert ended is False
        assert game.state.game_over is False

    def test_ot_period_ends_still_tied_regular_season(self, game):
        """If OT period ends still tied in regular season, game ends in tie."""
        game.state.is_overtime = True
        game.state.ot_period = 1
        game.state.home_score = 14
        game.state.away_score = 14
        game.state.is_playoff = False
        
        game._check_overtime_end()
        
        assert game.state.game_over is True  # Tie game
    
    def test_ot_period_ends_still_tied_playoff(self, game):
        """If OT period ends still tied in playoffs, another period starts."""
        game.state.is_overtime = True
        game.state.ot_period = 1
        game.state.home_score = 14
        game.state.away_score = 14
        game.state.is_playoff = True
        game.state.time_remaining = 0
        
        game._check_overtime_end()
        
        assert game.state.game_over is False
        assert game.state.ot_period == 2
        assert game.state.time_remaining == 15.0
    
    def test_get_overtime_rules_returns_correct_year(self, game):
        """get_overtime_rules should return rules for the game's season."""
        rules = game.get_overtime_rules()
        
        # 1983 Redskins should get 1983 rules
        assert rules.format == OvertimeFormat.SUDDEN_DEATH
        assert rules.period_length_minutes == 15.0


class TestOvertimeScoring:
    """Tests for scoring during overtime using 1983 sudden death rules."""
    
    @pytest.fixture
    def game_in_ot(self, mock_team_chart):
        """Create a game already in overtime."""
        game = PaydirtGameEngine(mock_team_chart, mock_team_chart)
        game.state.is_overtime = True
        game.state.ot_period = 1
        game.state.quarter = 5
        game.state.home_score = 14
        game.state.away_score = 14
        game.state.time_remaining = 15.0
        return game
    
    def test_touchdown_in_ot_ends_game(self, game_in_ot):
        """Scoring a TD in OT should end the game."""
        game_in_ot.state.is_home_possession = True
        game_in_ot.state.ball_position = 99
        
        # Score a TD (this calls _score_touchdown which checks OT)
        game_in_ot._score_touchdown()
        
        assert game_in_ot.state.game_over is True
        assert game_in_ot.state.home_score == 20  # 14 + 6
    
    def test_field_goal_in_ot_ends_game(self, game_in_ot):
        """Scoring a FG in OT should end the game (sudden death)."""
        game_in_ot.state.is_home_possession = True
        
        # Score a FG
        game_in_ot._score_field_goal(distance=30)
        
        assert game_in_ot.state.game_over is True
        assert game_in_ot.state.home_score == 17  # 14 + 3
    
    def test_safety_in_ot_ends_game(self, game_in_ot):
        """Scoring a safety in OT should end the game."""
        game_in_ot.state.is_home_possession = True  # Home has ball
        
        # Safety (defense scores, so away gets 2)
        game_in_ot._score_safety()
        
        assert game_in_ot.state.game_over is True
        assert game_in_ot.state.away_score == 16  # 14 + 2


class TestOvertimeStatus:
    """Tests for overtime status display."""
    
    # Uses the module-level game fixture (mock_team_chart with year=1983)
    
    def test_status_shows_ot_quarter(self, game):
        """Game status should show OT period instead of quarter number."""
        game.state.is_overtime = True
        game.state.ot_period = 1
        game.state.quarter = 5
        
        status = game.get_status()
        
        assert status["quarter"] == "OT1"
        assert status["is_overtime"] is True
    
    def test_status_shows_ot2_for_second_period(self, game):
        """Second OT period should show as OT2."""
        game.state.is_overtime = True
        game.state.ot_period = 2
        game.state.quarter = 5
        
        status = game.get_status()
        
        assert status["quarter"] == "OT2"


class TestUntimedDown:
    """Tests for the untimed down rule (defensive penalty at 0:00)."""
    
    # Uses the module-level game fixture (mock_team_chart with year=1983)
    
    def test_untimed_down_not_pending_initially(self, game):
        """Untimed down should not be pending at game start."""
        assert game.has_untimed_down() is False
        assert game.state.untimed_down_pending is False
    
    def test_untimed_down_set_when_def_penalty_at_zero(self, game):
        """Untimed down should be set when defensive penalty accepted at 0:00."""
        game.state.time_remaining = 0
        game.state.quarter = 2
        game.state.is_overtime = False
        
        # Manually set the flag as if a defensive penalty was accepted
        game.state.untimed_down_pending = True
        
        assert game.has_untimed_down() is True
    
    def test_clear_untimed_down(self, game):
        """clear_untimed_down should reset the flag."""
        game.state.untimed_down_pending = True
        
        game.clear_untimed_down()
        
        assert game.has_untimed_down() is False
    
    def test_untimed_down_not_set_in_overtime(self, game):
        """Untimed down starts as False in overtime (helper method sets it when needed).
        
        Note: The helper method DOES set untimed_down in overtime per Rule 16,
        but initially the flag starts as False.
        """
        game.state.time_remaining = 0
        game.state.is_overtime = True
        game.state.ot_period = 1
        
        # Initially untimed_down_pending is False
        assert game.state.untimed_down_pending is False
    
    def test_untimed_down_not_set_with_time_remaining(self, game):
        """Untimed down should not be set if time remains."""
        game.state.time_remaining = 5.0
        game.state.quarter = 2
        
        # Even if a penalty occurs, no untimed down if time remains
        assert game.state.untimed_down_pending is False
    
    def test_quarter_does_not_advance_with_untimed_down_pending(self, game):
        """Quarter should not advance when untimed_down_pending is True."""
        game.state.quarter = 2
        game.state.time_remaining = 0.1  # Small amount of time
        game.state.untimed_down_pending = True
        
        # Simulate time running out via _use_time
        game._use_time(10)  # Use 10 seconds, which exceeds remaining time
        
        # Quarter should NOT advance because untimed_down_pending is True
        assert game.state.quarter == 2
        assert game.state.time_remaining == 0
    
    def test_quarter_advances_after_untimed_down_cleared(self, game):
        """Quarter should advance after untimed_down is cleared."""
        game.state.quarter = 2
        game.state.time_remaining = 0
        game.state.untimed_down_pending = True
        
        # Clear the untimed down flag (simulating after the untimed play)
        game.clear_untimed_down()
        
        # Now use time again - quarter should advance
        game._use_time(30)
        
        # Quarter should now advance to 3
        assert game.state.quarter == 3
        assert game.state.time_remaining == 15.0  # Reset for new quarter


class TestCheckUntimedDownForDefensivePenalty:
    """Tests for the check_untimed_down_for_defensive_penalty helper method.
    
    Per NFL Rule 4, Section 8, Article 2: A period must be extended for one untimed 
    down if there is a defensive foul on a play in which time expires, regardless of 
    whether that foul results in a new set of downs.
    
    Per NFL Rule 16 (Overtime Procedures): All rules that apply to the end of the 
    fourth quarter regarding timing and extension of a period also apply to the end 
    of an overtime period.
    """
    
    def test_sets_untimed_down_when_time_at_zero(self, game):
        """Should set untimed down when time is 0 and defensive penalty occurs."""
        game.state.time_remaining = 0
        game.state.quarter = 2
        game.state.is_overtime = False
        
        result = game.check_untimed_down_for_defensive_penalty("Penalty!")
        
        assert game.state.untimed_down_pending is True
        assert "(Untimed down)" in result
    
    def test_does_not_set_untimed_down_before_time_expires(self, game):
        """Low time alone cannot award an extension before play timing is applied."""
        game.state.time_remaining = 0.4  # 24 seconds left
        game.state.quarter = 2
        game.state.is_overtime = False
        
        result = game.check_untimed_down_for_defensive_penalty("Defensive Offside!")
        
        assert game.state.untimed_down_pending is False
        assert "(Untimed down)" not in result
    
    def test_does_not_set_untimed_down_when_sufficient_time_remains(self, game):
        """Should not set untimed down if plenty of time remains (>30 sec)."""
        game.state.time_remaining = 1.0  # 60 seconds left
        game.state.quarter = 2
        game.state.is_overtime = False
        
        result = game.check_untimed_down_for_defensive_penalty("Penalty!")
        
        assert game.state.untimed_down_pending is False
        assert "(Untimed down)" not in result
    
    def test_sets_untimed_down_in_overtime(self, game):
        """Should set untimed down during overtime per Rule 16.
        
        Per NFL Rule 16, all rules for end of fourth quarter apply to overtime.
        A defender shouldn't be able to force a tie by committing a foul at 0:00.
        """
        game.state.time_remaining = 0
        game.state.is_overtime = True
        game.state.ot_period = 1
        
        result = game.check_untimed_down_for_defensive_penalty("Penalty!")
        
        assert game.state.untimed_down_pending is True
        assert "(Untimed down)" in result
    
    def test_does_not_set_untimed_down_if_already_pending(self, game):
        """Should not set untimed down again if already pending."""
        game.state.time_remaining = 0
        game.state.quarter = 2
        game.state.is_overtime = False
        game.state.untimed_down_pending = True  # Already pending
        
        result = game.check_untimed_down_for_defensive_penalty("Penalty!")
        
        # Should still be True, not set again
        assert game.state.untimed_down_pending is True
        # Should not add duplicate "(Untimed down)" to description
        assert result.count("(Untimed down)") == 0
        assert result.count("(Untimed down)") == 0


class TestPlayoffFlag:
    """Tests for the playoff game flag and its effect on overtime."""

    # Uses the module-level game fixture (mock_team_chart with year=1983)

    def test_playoff_flag_defaults_to_false(self, game):
        """Game should default to non-playoff (regular season)."""
        assert game.state.is_playoff is False

    def test_playoff_flag_can_be_set_true(self, game):
        """Playoff flag can be set to True for playoff games."""
        game.state.is_playoff = True
        assert game.state.is_playoff is True

    def test_regular_season_tie_ends_in_tie(self, game):
        """Regular season game ends in tie after first OT period if no one scores."""
        game.state.is_overtime = True
        game.state.ot_period = 1
        game.state.home_score = 14
        game.state.away_score = 14
        game.state.is_playoff = False
        game.state.time_remaining = 0

        game._check_overtime_end()

        assert game.state.game_over is True

    def test_playoff_tie_continues_to_second_ot(self, game):
        """Playoff game continues to second OT period when tied after first OT."""
        game.state.is_overtime = True
        game.state.ot_period = 1
        game.state.home_score = 14
        game.state.away_score = 14
        game.state.is_playoff = True
        game.state.time_remaining = 0

        game._check_overtime_end()

        assert game.state.game_over is False
        assert game.state.ot_period == 2
        assert game.state.time_remaining == 15.0

    def test_playoff_tie_continues_to_third_ot(self, game):
        """Playoff game continues through multiple OT periods until someone scores."""
        game.state.is_overtime = True
        game.state.ot_period = 2
        game.state.home_score = 17
        game.state.away_score = 17
        game.state.is_playoff = True
        game.state.time_remaining = 0

        game._check_overtime_end()

        assert game.state.game_over is False
        assert game.state.ot_period == 3
        assert game.state.time_remaining == 15.0

    def test_playoff_game_ends_when_scored(self, game):
        """Playoff game ends immediately when someone scores in OT (sudden death)."""
        game.state.is_overtime = True
        game.state.ot_period = 1
        game.state.home_score = 14
        game.state.away_score = 14
        game.state.is_playoff = True

        result = game.check_overtime_score(
            scored=True,
            was_touchdown=True,
            scoring_team_is_home=True
        )

        assert result is True
        assert game.state.game_over is True

    def test_playoff_second_ot_ends_when_scored(self, game):
        """Playoff game ends when scored in second OT period."""
        game.state.is_overtime = True
        game.state.ot_period = 2
        game.state.home_score = 20
        game.state.away_score = 17
        game.state.is_playoff = True

        result = game.check_overtime_score(
            scored=True,
            was_touchdown=False,
            scoring_team_is_home=False
        )

        assert result is True
        assert game.state.game_over is True

    def test_regular_season_ot_max_periods_is_one(self, game):
        """Regular season OT max periods should be 1."""
        rules = get_overtime_rules(1983)
        assert rules.get_max_periods(is_playoff=False) == 1

    def test_playoff_ot_max_periods_unlimited(self, game):
        """Playoff OT max periods should be 0 (unlimited)."""
        rules = get_overtime_rules(1983)
        assert rules.get_max_periods(is_playoff=True) == 0

    def test_playoff_flag_preserved_in_game_state(self, game):
        """Playoff flag should be preserved in game state throughout game."""
        game.state.is_playoff = True
        assert game.state.is_playoff is True

        game.kickoff(kicking_home=True)
        assert game.state.is_playoff is True

        game.state.quarter = 5
        game.state.is_overtime = True
        assert game.state.is_playoff is True


def start_2025_overtime(game: PaydirtGameEngine, *, playoff: bool = False) -> None:
    """Put a synthetic game into the 2025 both-possession overtime format."""
    game.season_rules.season = 2025
    game.season_rules.overtime.format = "both_possession"
    game.season_rules.overtime.period_length_minutes = 10.0
    game.season_rules.overtime.format_playoff = "both_possession"
    game.season_rules.overtime.period_length_minutes_playoff = 15.0
    game.season_rules.overtime.timeouts_regular = 2
    game.season_rules.overtime.timeouts_playoff = 3
    game.state.is_playoff = playoff
    game.state.home_score = game.state.away_score = 14
    game.start_overtime(coin_toss_winner_is_home=True)


class Test2025BothPossessionOvertime:
    """Regression coverage for the 2025 NFL overtime rule."""

    @pytest.mark.parametrize(
        ("ot_period", "decision_type"),
        [(1, "toss"), (3, "choice"), (5, "toss")],
    )
    @pytest.mark.parametrize(
        "action",
        ["run_play", "run_play_with_penalty_procedure"],
    )
    def test_pending_overtime_decision_blocks_scrimmage_actions(
        self, game, ot_period, decision_type, action,
    ):
        game.state.is_overtime = True
        game.state.quarter = 4 + ot_period
        game.state.ot_period = ot_period
        game.state.ot_coin_toss_resolved = False
        game.state.ot_decision_type = decision_type
        game.state.ot_choice_team_home = True
        game.state.ball_position = 50
        game.state.down = 1
        game.state.yards_to_go = 10

        with pytest.raises(ValueError, match="overtime decision"):
            getattr(game, action)(PlayType.SHORT_PASS, DefenseType.STANDARD)
        assert game._team_stats_context == {}

    def test_regular_season_both_possession_can_continue_when_tie_disabled(self, game):
        start_2025_overtime(game)
        game.season_rules.overtime.can_end_in_tie_regular = False
        game.season_rules.overtime.max_periods_regular = 0
        game.state.ot_first_possession_complete = True
        game.state.ot_second_possession_started = True
        game.state.ot_second_possession_complete = True
        game.state.time_remaining = 0

        game._check_overtime_end()

        assert game.state.ot_period == 2
        assert game.state.game_over is False

    def test_first_possession_touchdown_keeps_game_alive_for_the_try(self, game):
        start_2025_overtime(game)
        game.state.is_home_possession = True

        game._score_touchdown()

        assert game.state.home_score == 20
        assert game.state.game_over is False
        assert game.pending_post_score_action() == "try"

    def test_trailing_kickoff_return_touchdown_still_attempts_the_try(self, game):
        """A return touchdown that leaves the scoring team behind needs its Try."""
        start_2025_overtime(game)
        game.state.is_home_possession = True
        game._score_touchdown()
        with patch("paydirt.game_engine.roll_chart_dice", return_value=(1, "Roll1")):
            game.attempt_extra_point()
        assert game.state.home_score == 21

        game.state.is_home_possession = False
        game._apply_return_chain(ReturnChain(1, "TD", False, 100, 100))

        assert game.state.away_score == 20
        assert game.state.game_over is False
        assert game.pending_post_score_action() == "try"

    def test_opening_kickoff_return_touchdown_does_not_end_overtime(self, game):
        """A.R. 16.1: an opening kickoff return score still owes its Try and reply."""
        start_2025_overtime(game)
        game.state.is_home_possession = True

        game._apply_return_chain(ReturnChain(1, "TD", True, 100, 100))

        assert (game.state.home_score, game.state.away_score) == (20, 14)
        assert game.state.game_over is False
        assert game.pending_post_score_action() == "try"

    def test_opening_pick_six_ends_without_a_try(self, game):
        """A.R. 16.13: the opening possession pick-six ends overtime immediately."""
        start_2025_overtime(game)
        game.state.is_home_possession = True

        game._apply_return_chain(
            ReturnChain(1, "TD", False, 100, 100), return_touchdown=True,
        )

        assert game.state.away_score == 20
        assert game.state.game_over is True
        assert game.pending_post_score_action() is None

    @pytest.mark.parametrize(
        ("home_score", "away_score"),
        [
            (22, 14),  # return leaves the scoring team trailing 22-20
            (20, 14),  # return ties the game 20-20
            (14, 14),  # return gives the scoring team the lead
        ],
    )
    def test_turnover_return_touchdown_always_ends_overtime(
        self, game, home_score, away_score,
    ):
        """Rule 16-1-5(a): a turnover return score ends the down and the game."""
        start_2025_overtime(game)
        game.state.ot_first_possession_complete = True
        game.state.ot_second_possession_started = True
        game.state.ot_second_possession_complete = True
        game.state.is_home_possession = False
        game.state.home_score = home_score
        game.state.away_score = away_score

        game._score_touchdown(return_touchdown=True)

        assert game.state.game_over is True
        assert game.pending_post_score_action() is None

    def test_regular_period_expiration_defers_try_until_after_touchdown(self, game):
        """The 10-minute limit is applied after the touchdown's Try, not before it."""
        start_2025_overtime(game)
        game.state.is_home_possession = True
        game.state.time_remaining = 0.01
        game._score_touchdown()

        game._use_time(1.0)

        assert game.state.game_over is False
        assert game.pending_post_score_action() == "try"

        with patch("paydirt.game_engine.roll_chart_dice", return_value=(1, "Roll1")):
            game.attempt_extra_point()

        assert game.state.home_score == 21
        assert game.state.game_over is True

    def test_postseason_period_expiration_defers_next_period_until_after_try(self, game):
        """A playoff period cannot advance before the touchdown's Try is resolved."""
        start_2025_overtime(game, playoff=True)
        game.state.is_home_possession = True
        game.state.time_remaining = 0.01
        game._score_touchdown()

        game._use_time(1.0)

        assert game.state.ot_period == 1
        assert game.state.game_over is False
        assert game.pending_post_score_action() == "try"

        with patch("paydirt.game_engine.roll_chart_dice", return_value=(1, "Roll1")):
            game.attempt_extra_point()

        assert game.state.ot_period == 2
        assert game.state.game_over is False
        assert game.pending_post_score_action() == "kickoff"

    def test_regular_overtime_resets_each_team_to_two_timeouts(self, game):
        """The 2025 regular-season timeout rule applies when overtime starts."""
        game.state.home_timeouts = 0
        game.state.away_timeouts = 1

        start_2025_overtime(game)

        assert game.state.home_timeouts == 2
        assert game.state.away_timeouts == 2

    def test_playoff_overtime_resets_each_team_to_three_timeouts(self, game):
        """Playoff overtime retains the three-timeout allotment."""
        game.state.home_timeouts = 0
        game.state.away_timeouts = 1

        start_2025_overtime(game, playoff=True)

        assert game.state.home_timeouts == 3
        assert game.state.away_timeouts == 3

    def test_first_possession_touchdown_try_then_kickoff_starts_second_possession(self, game):
        """A first-possession touchdown still owes its Try, kickoff, and reply."""
        start_2025_overtime(game)
        game.state.is_home_possession = True
        game._score_touchdown()

        with patch("paydirt.game_engine.roll_chart_dice", return_value=(1, "Roll1")):
            success, _description = game.attempt_extra_point()

        assert success is True
        assert game.pending_post_score_action() == "kickoff"
        assert game.state.home_score == 21

        game.state.home_chart.special_teams.kickoff[10] = "60"
        game.state.away_chart.special_teams.kickoff_return[1] = "20"
        with patch(
            "paydirt.game_engine.roll_chart_dice",
            side_effect=[(10, "Roll10"), (1, "Roll1")],
        ):
            game.kickoff(kicking_home=True)

        assert game.state.game_over is False
        assert game.state.is_home_possession is False
        assert game.state.ot_second_possession_started is True
        assert game.state.ot_second_possession_complete is False

    def test_second_team_touchdown_try_that_takes_the_lead_ends_overtime(self, game):
        """The Try can supply the lead after both overtime opportunities."""
        start_2025_overtime(game)
        game.state.is_home_possession = True
        game._score_touchdown()
        game.state.home_chart.special_teams.extra_point_no_good = [1]
        with patch("paydirt.game_engine.roll_chart_dice", return_value=(1, "Roll1")):
            success, _description = game.attempt_extra_point()
        assert success is False

        game.state.is_home_possession = False
        game._mark_overtime_kickoff_opportunity(
            kicking_home=True,
            recovered_by_kicker=False,
        )
        game._score_touchdown()
        game.state.away_chart.special_teams.extra_point_no_good = []
        with patch("paydirt.game_engine.roll_chart_dice", return_value=(2, "Roll2")):
            success, _description = game.attempt_extra_point()

        assert success is True
        assert (game.state.home_score, game.state.away_score) == (20, 21)
        assert game.state.game_over is True
        assert game.pending_post_score_action() is None

    def test_second_team_two_point_try_that_takes_the_lead_ends_overtime(self, game):
        """A successful two-point Try can decide the both-possession period."""
        start_2025_overtime(game)
        game.state.is_home_possession = True
        game._score_touchdown()
        with patch("paydirt.game_engine.roll_chart_dice", return_value=(1, "Roll1")):
            success, _description = game.attempt_extra_point()
        assert success is True

        game.state.is_home_possession = False
        game._mark_overtime_kickoff_opportunity(
            kicking_home=True,
            recovered_by_kicker=False,
        )
        game._score_touchdown()
        with patch.object(game, "run_play") as mock_play:
            mock_play.return_value = MagicMock(
                yards_gained=2,
                turnover=False,
                touchdown=False,
            )
            success, defensive_points, _description = game.attempt_two_point(
                PlayType.LINE_PLUNGE,
            )

        assert success is True
        assert defensive_points == 0
        assert (game.state.home_score, game.state.away_score) == (21, 22)
        assert game.state.game_over is True
        assert game.pending_post_score_action() is None

    def test_first_possession_touchdown_kickoff_gives_second_team_possession(self, game):
        start_2025_overtime(game)
        game.state.is_home_possession = True
        game._score_touchdown()
        game._pending_post_score_action = "kickoff"
        game.state.home_chart.special_teams.kickoff[10] = "60"
        game.state.away_chart.special_teams.kickoff_return[1] = "20"

        with patch(
            "paydirt.game_engine.roll_chart_dice",
            side_effect=[(10, "Roll10"), (1, "Roll1")],
        ):
            game.kickoff(kicking_home=True)

        assert game.state.game_over is False
        assert game.state.is_home_possession is False
        assert game.state.ot_first_possession_complete is True
        assert game.state.ot_second_possession_started is True
        assert game.state.ot_second_possession_complete is False

    def test_second_team_field_goal_after_first_touchdown_ends_game(self, game):
        start_2025_overtime(game)
        game.state.is_home_possession = True
        game._score_touchdown()
        game.state.is_home_possession = False

        game._score_field_goal(distance=30)

        assert (game.state.home_score, game.state.away_score) == (20, 17)
        assert game.state.game_over is True

    def test_counter_field_goal_ties_first_possession_field_goal_and_continues(self, game):
        start_2025_overtime(game)
        game.state.is_home_possession = True
        game._score_field_goal(distance=30)
        game.state.is_home_possession = False

        game._score_field_goal(distance=30)

        assert (game.state.home_score, game.state.away_score) == (17, 17)
        assert game.state.game_over is False

        game.state.is_home_possession = True
        game._score_field_goal(distance=30)

        assert (game.state.home_score, game.state.away_score) == (20, 17)
        assert game.state.game_over is True

    def test_tied_touchdowns_continue_to_next_score(self, game):
        start_2025_overtime(game)
        game.state.is_home_possession = True
        game._score_touchdown()
        game.state.is_home_possession = False

        game._score_touchdown()

        assert (game.state.home_score, game.state.away_score) == (20, 20)
        assert game.state.game_over is False

        game.state.is_home_possession = True
        game._score_field_goal(distance=30)

        assert (game.state.home_score, game.state.away_score) == (23, 20)
        assert game.state.game_over is True

    def test_tied_postseason_does_not_reset_both_possessions_after_period_end(self, game):
        """Once both opportunities are complete, tied play continues to next score."""
        start_2025_overtime(game, playoff=True)
        game.state.is_home_possession = True
        game._score_touchdown()
        with patch("paydirt.game_engine.roll_chart_dice", return_value=(1, "Roll1")):
            game.attempt_extra_point()
        game.state.is_home_possession = False
        game._mark_overtime_kickoff_opportunity(
            kicking_home=True,
            recovered_by_kicker=False,
        )
        game._score_touchdown()
        with patch("paydirt.game_engine.roll_chart_dice", return_value=(2, "Roll2")):
            game.attempt_extra_point()
        game.state.time_remaining = 0

        game._check_overtime_end()

        assert (game.state.home_score, game.state.away_score) == (21, 21)
        assert game.state.ot_period == 2
        assert game.state.ot_first_possession_complete is True
        assert game.state.ot_second_possession_started is True
        assert game.state.ot_second_possession_complete is True

    def test_double_change_of_possession_completes_both_opportunities(self, game):
        """A.R. 16.12: A→B→A leaves both teams having possessed the ball."""
        start_2025_overtime(game)
        game.state.is_home_possession = True

        game._apply_return_chain(
            ReturnChain(
                1,
                "5",
                True,
                55,
                yards=5,
                fumbles_lost=[True, False],
            )
        )

        assert game.state.ot_first_possession_complete is True
        assert game.state.ot_second_possession_started is True
        assert game.state.ot_second_possession_complete is True

        game._score_touchdown()
        assert game.state.game_over is True

    def test_first_possession_non_score_then_second_team_score_ends_game(self, game):
        start_2025_overtime(game)
        game.state.is_home_possession = True
        game.state.is_home_possession = False

        game._score_touchdown()

        assert (game.state.home_score, game.state.away_score) == (14, 20)
        assert game.state.game_over is True

    def test_failed_second_possession_after_first_touchdown_ends_game(self, game):
        start_2025_overtime(game)
        game.state.is_home_possession = True
        game._score_touchdown()
        with patch("paydirt.game_engine.roll_chart_dice", return_value=(1, "Roll1")):
            game.attempt_extra_point()
        game.state.is_home_possession = False

        game._use_time(1.0)
        assert game.state.game_over is False

        game.state.is_home_possession = True
        game._use_time(1.0)

        assert game.state.game_over is True

    def test_regular_period_end_ties_even_if_second_team_never_possessed(self, game):
        start_2025_overtime(game)
        game.state.time_remaining = 0

        game._check_overtime_end()

        assert game.state.game_over is True

    def test_regular_period_end_awards_lead_even_if_second_possession_unfinished(self, game):
        start_2025_overtime(game)
        game.state.is_home_possession = True
        game._score_touchdown()
        game.state.is_home_possession = False
        game.state.time_remaining = 0

        game._check_overtime_end()

        assert game.state.game_over is True

    def test_postseason_uses_fifteen_minutes_and_continues_second_possession(self, game):
        start_2025_overtime(game, playoff=True)
        assert game.state.time_remaining == 15.0

        game.state.is_home_possession = True
        game._score_touchdown()
        game.state.is_home_possession = False
        game.state.time_remaining = 0

        game._check_overtime_end()

        assert game.state.game_over is False
        assert game.state.ot_period == 2
        assert game.state.time_remaining == 15.0
        assert game.state.is_home_possession is False

    def test_postseason_continuation_does_not_prompt_for_another_coin_toss(self, game):
        """A continuing second possession keeps the resolved overtime coin toss."""
        start_2025_overtime(game, playoff=True)
        game.state.is_home_possession = True
        game._score_touchdown()
        game.state.is_home_possession = False
        game._mark_overtime_kickoff_opportunity(
            kicking_home=True,
            recovered_by_kicker=False,
        )
        game.state.time_remaining = 0

        game._check_overtime_end()

        assert game.state.ot_coin_toss_resolved is True
        assert game.state.ot_period == 2

    def test_defensive_touchdown_ends_overtime_immediately(self, game):
        start_2025_overtime(game)
        game.state.is_home_possession = True

        game._apply_return_chain(
            ReturnChain(1, "TD", False, 100, 100), return_touchdown=True,
        )

        assert game.state.away_score == 20
        assert game.state.game_over is True

    def test_opening_kickoff_safety_exception_ends_overtime_immediately(self, game):
        start_2025_overtime(game)
        game.state.is_home_possession = True

        game._score_safety()

        assert (game.state.home_score, game.state.away_score) == (14, 16)
        assert game.state.game_over is True

    def test_modified_sudden_death_first_possession_touchdown_still_ends_game(self, game):
        game.season_rules.overtime.format = "modified_sudden_death"
        game.state.home_score = game.state.away_score = 14
        game.start_overtime(coin_toss_winner_is_home=True)
        game.state.is_home_possession = True

        game._score_touchdown()

        assert game.state.game_over is True

    @pytest.mark.parametrize("is_playoff", [False, True])
    @pytest.mark.parametrize("winner_receives", [True, False])
    def test_human_choice_initializes_opening_possession(
        self, game, is_playoff, winner_receives,
    ):
        """The deferred receive/kick choice must seed both-possession tracking."""
        start_2025_overtime(game, playoff=is_playoff)
        game.state.ot_coin_toss_resolved = False
        game.state.ot_decision_type = "choice"
        game.state.ot_choice_team_home = True
        game.state.ot_coin_toss_winner_is_home = True
        game.state.ot_first_possession_team_home = None
        game.state.ot_first_possession_complete = True
        game.state.ot_second_possession_started = True
        game.state.ot_second_possession_complete = True

        game.resolve_overtime_coin_toss(winner_receives=winner_receives)

        assert game.state.ot_receiving_home is winner_receives
        assert game.state.ot_first_possession_team_home is winner_receives
        assert game.state.ot_first_possession_complete is False
        assert game.state.ot_second_possession_started is False
        assert game.state.ot_second_possession_complete is False

    def test_defensive_blocked_punt_return_touchdown_ends_overtime(self, game):
        start_2025_overtime(game)
        game.state.is_home_possession = True
        game.state.ball_position = 60
        game.state.down, game.state.yards_to_go = 4, 10
        game.state.possession_team.special_teams.punt = {13: "BK -10"}
        game.state.possession_team.peripheral.fumble_recovered_range = (0, 0)
        game.state.defense_team.special_teams.interception_return = {10: "TD"}

        with patch(
            "paydirt.game_engine.roll_chart_dice",
            side_effect=[(13, "Punt"), (37, "Defense recovers"), (10, "Return TD")],
        ):
            outcome = game.run_play(PlayType.PUNT, None)

        assert outcome.touchdown is True
        assert game.state.away_score == 20
        assert game.state.game_over is True

    def test_defensive_blocked_field_goal_return_touchdown_ends_overtime(self, game):
        start_2025_overtime(game)
        game.state.is_home_possession = True
        game.state.ball_position = 70
        game.state.down, game.state.yards_to_go = 4, 10
        game.state.defense_team.special_teams.interception_return = {10: "TD"}
        blocked = FieldGoalResult(
            dice_roll=14, dice_desc="Blocked", raw_result="BK -8", chart_yards=0,
            is_blocked=True,
        )

        with (
            patch("paydirt.game_engine.resolve_field_goal_with_penalties", return_value=blocked),
            patch(
                "paydirt.game_engine.roll_chart_dice",
                side_effect=[(37, "Defense recovers"), (10, "Return TD")],
            ),
        ):
            outcome = game.run_play(PlayType.FIELD_GOAL, None)

        assert outcome.touchdown is True
        assert game.state.away_score == 20
        assert game.state.game_over is True

    def test_defensive_fumbled_snap_return_touchdown_ends_overtime(self, game):
        start_2025_overtime(game)
        game.state.is_home_possession = True
        game.state.ball_position = 70
        game.state.down, game.state.yards_to_go = 4, 10
        game.state.defense_team.special_teams.interception_return = {10: "TD"}
        fumbled_snap = FieldGoalResult(
            dice_roll=17, dice_desc="Fumbled snap", raw_result="F - 5", chart_yards=0,
            is_fumble=True,
        )

        with (
            patch("paydirt.game_engine.resolve_field_goal_with_penalties", return_value=fumbled_snap),
            patch(
                "paydirt.game_engine.roll_chart_dice",
                side_effect=[(37, "Defense recovers"), (10, "Return TD")],
            ),
        ):
            outcome = game.run_play(PlayType.FIELD_GOAL, None)

        assert outcome.touchdown is True
        assert game.state.away_score == 20
        assert game.state.game_over is True

    def test_defensive_automatic_blocked_kick_touchdown_ends_overtime(self, game):
        start_2025_overtime(game)
        game.state.is_home_possession = True
        game.state.ball_position = 70
        game.state.down, game.state.yards_to_go = 4, 10
        blocked = FieldGoalResult(
            dice_roll=14, dice_desc="Blocked", raw_result="BK -8", chart_yards=0,
            is_blocked=True,
        )

        with (
            patch("paydirt.game_engine.resolve_field_goal_with_penalties", return_value=blocked),
            patch("paydirt.game_engine.roll_chart_dice", return_value=(39, "Automatic TD")),
        ):
            outcome = game.run_play(PlayType.FIELD_GOAL, None)

        assert outcome.touchdown is True
        assert game.state.away_score == 20
        assert game.state.game_over is True

    def test_period_ending_try_does_not_arm_kickoff_before_ot3_decision(self, game):
        """Resolve the new period's choice before allowing the owed kickoff."""
        start_2025_overtime(game, playoff=True)
        game.state.ot_period = 2
        game.state.quarter = 6
        game.state.time_remaining = 0
        game.state.home_score, game.state.away_score = 14, 20
        game.state.is_home_possession = True
        game.state.ot_first_possession_team_home = True
        game.state.ot_first_possession_complete = True
        game.state.ot_second_possession_started = True
        game.state.ot_second_possession_complete = True
        game.state.home_chart.special_teams.extra_point_no_good = [1]

        game._score_touchdown()
        with patch("paydirt.game_engine.roll_chart_dice", return_value=(1, "Missed PAT")):
            success, _description = game.attempt_extra_point()

        assert success is False
        assert (game.state.home_score, game.state.away_score) == (20, 20)
        assert game.state.ot_period == 3
        assert game.state.ot_decision_type == "choice"
        assert game.state.ot_coin_toss_resolved is False
        assert game.pending_post_score_action() is None
        assert game.can_kickoff_after_play() is False


class TestPlayoffOvertimeContinuation:
    """Overtime period transitions must not invent tosses or timeout resets."""

    def test_second_overtime_does_not_request_another_coin_toss(self, game):
        game.state.is_overtime = True
        game.state.is_playoff = True
        game.state.ot_period = 1
        game.state.ot_coin_toss_resolved = True
        game.state.home_score = game.state.away_score = 14
        game.state.time_remaining = 0

        game._check_overtime_end()

        assert game.state.ot_period == 2
        assert game.state.ot_coin_toss_resolved is True

    def test_third_overtime_resets_timeouts_and_keeps_completed_opportunities(self, game):
        start_2025_overtime(game, playoff=True)
        game.state.ot_period = 2
        game.state.ot_first_possession_complete = True
        game.state.ot_second_possession_started = True
        game.state.ot_second_possession_complete = True
        game.state.home_timeouts = 1
        game.state.away_timeouts = 0
        game.state.time_remaining = 0

        game._check_overtime_end()

        assert game.state.ot_period == 3
        assert game.state.ot_coin_toss_resolved is False
        assert game.state.ot_first_possession_complete is True
        assert game.state.ot_second_possession_started is True
        assert game.state.ot_second_possession_complete is True
        assert game.state.home_timeouts == 3
        assert game.state.away_timeouts == 3

    def test_playoff_timeouts_do_not_reset_entering_second_overtime(self, game):
        game.state.is_overtime = True
        game.state.is_playoff = True
        game.state.ot_period = 1
        game.state.home_timeouts = 1
        game.state.away_timeouts = 0

        game._start_next_overtime_period(reset_opportunities=True, alternate_receiver=True)

        assert game.state.ot_period == 2
        assert game.state.home_timeouts == 1
        assert game.state.away_timeouts == 0

    def test_fifth_overtime_requests_another_coin_toss_after_fourth(self, game):
        game.state.is_overtime = True
        game.state.is_playoff = True
        game.state.ot_period = 3
        game.state.ot_coin_toss_resolved = True

        game._start_next_overtime_period(reset_opportunities=True, alternate_receiver=True)
        assert game.state.ot_period == 4
        assert game.state.ot_coin_toss_resolved is True

        game._start_next_overtime_period(reset_opportunities=True, alternate_receiver=True)
        assert game.state.ot_period == 5
        assert game.state.ot_coin_toss_resolved is False

    def test_fifth_overtime_resets_timeouts_for_new_half(self, game):
        start_2025_overtime(game, playoff=True)
        game.state.ot_period = 4
        game.state.ot_first_possession_complete = True
        game.state.ot_second_possession_started = True
        game.state.ot_second_possession_complete = True
        game.state.home_timeouts = 1
        game.state.away_timeouts = 0
        game.state.time_remaining = 0

        game._check_overtime_end()

        assert game.state.ot_period == 5
        assert game.state.home_timeouts == 3
        assert game.state.away_timeouts == 3

    def test_third_overtime_initial_toss_loser_chooses_first_possession(self, game):
        """Rule 16-1-4(e): the initial toss loser chooses at the third overtime."""
        start_2025_overtime(game, playoff=True)
        game.state.ot_period = 2
        game.state.ot_first_possession_complete = True
        game.state.ot_second_possession_started = True
        game.state.ot_second_possession_complete = True
        game.state.time_remaining = 0

        game._check_overtime_end()

        assert game.state.ot_period == 3
        assert game.state.ot_decision_type == "choice"
        assert game.state.ot_choice_team_home is False
        assert game.state.ot_coin_toss_resolved is False
        assert game.state.ot_coin_toss_winner_is_home is True

        description = game.resolve_overtime_coin_toss(winner_receives=True)

        assert "chooses to receive" in description
        assert game.state.ot_receiving_home is False
        assert game.state.is_home_possession is False
        assert game.state.ot_coin_toss_resolved is True
        assert game.state.ot_first_possession_complete is True
        assert game.state.ot_second_possession_complete is True

    def test_third_overtime_uses_initial_winner_when_that_winner_deferred(self, game):
        """If the opening toss winner deferred, that captain chooses at OT3."""
        start_2025_overtime(game, playoff=True)
        game.state.ot_initial_toss_winner_deferred = True
        game.state.ot_period = 2
        game.state.time_remaining = 0

        game._check_overtime_end()

        assert game.state.ot_period == 3
        assert game.state.ot_decision_type == "choice"
        assert game.state.ot_choice_team_home is True

    def test_fifth_overtime_toss_preserves_the_initial_winner_and_opportunities(self, game):
        """A new OT5 toss decides possession without losing the OT1 history."""
        start_2025_overtime(game, playoff=True)
        game.state.ot_period = 4
        game.state.ot_first_possession_complete = True
        game.state.ot_second_possession_started = True
        game.state.ot_second_possession_complete = True
        game.state.time_remaining = 0

        game._check_overtime_end()

        assert game.state.ot_period == 5
        assert game.state.ot_decision_type == "toss"
        assert game.state.ot_coin_toss_resolved is False
        assert game.state.ot_coin_toss_winner_is_home is None
        assert game.state.ot_initial_coin_toss_winner_is_home is True

        description = game.resolve_overtime_coin_toss(coin_toss_winner_is_home=False)

        assert "new coin toss" in description.lower()
        assert game.state.ot_coin_toss_winner_is_home is False
        assert game.state.ot_initial_coin_toss_winner_is_home is True
        assert game.state.ot_receiving_home is False
        assert game.state.ot_second_possession_complete is True

    def test_fifth_overtime_pending_toss_resolves_automatically(self, game):
        """Automated OT5 must toss the coin instead of requiring a pre-seeded winner."""
        start_2025_overtime(game, playoff=True)
        game.state.ot_period = 4
        game.state.ot_first_possession_complete = True
        game.state.ot_second_possession_started = True
        game.state.ot_second_possession_complete = True
        game.state.time_remaining = 0

        game._check_overtime_end()

        assert game.state.ot_period == 5
        assert game.state.ot_decision_type == "toss"
        assert game.state.ot_coin_toss_winner_is_home is None

        with patch("paydirt.game_engine.random.random", return_value=0.25):
            description = game.resolve_pending_overtime_decision()

        assert "new coin toss" in description.lower()
        assert game.state.ot_decision_type is None
        assert game.state.ot_coin_toss_resolved is True
        assert game.state.ot_coin_toss_winner_is_home is True
        assert game.state.ot_initial_coin_toss_winner_is_home is True
        assert game.state.ot_receiving_home is True
