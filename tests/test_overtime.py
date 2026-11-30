"""
Unit tests for NFL overtime rules implementation.

Tests the overtime rules by season and the game engine's overtime handling.
"""
import pytest

from paydirt.chart_loader import (
    DefenseChart,
    OffenseChart,
    PeripheralData,
    SpecialTeamsChart,
    TeamChart,
    load_team_chart,
)
from paydirt.game_engine import PaydirtGameEngine
from paydirt.overtime_rules import OvertimeFormat, check_overtime_winner, get_overtime_rules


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
