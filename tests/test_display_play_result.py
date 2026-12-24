"""
Tests for display_play_result function to ensure correct team is shown on offense.

Bug fix: On 4th down failure (turnover on downs), the display was showing the wrong
team on offense because possession had already switched before display_play_result
was called.
"""
from io import StringIO
from unittest.mock import patch

import pytest

import paydirt.interactive_game as ig
from paydirt.chart_loader import (
    DefenseChart,
    OffenseChart,
    PeripheralData,
    SpecialTeamsChart,
    TeamChart,
)
from paydirt.game_engine import PlayOutcome
from paydirt.play_resolver import DefenseType, PlayResult, PlayType, ResultType


@pytest.fixture(autouse=True)
def reset_compact_mode():
    """Reset interactive display globals before and after each test."""
    ig.COMPACT_MODE = False
    ig.AI_HELPER_ENABLED = False
    yield
    ig.COMPACT_MODE = False
    ig.AI_HELPER_ENABLED = False


def create_mock_chart(short_name: str, full_name: str) -> TeamChart:
    """Create a mock team chart for testing."""
    peripheral = PeripheralData(
        year=1983,
        team_name=full_name.split()[-1],  # e.g., "Giants" from "New York Giants"
        team_nickname=full_name.split()[-1],
        power_rating=50,
        short_name=short_name
    )
    return TeamChart(
        peripheral=peripheral,
        offense=OffenseChart(),
        defense=DefenseChart(),
        special_teams=SpecialTeamsChart(),
        team_dir=""
    )


class TestCompactPuntFumbleTrace:
    """Compact punt traces must show the chart result that caused a fumble."""

    def test_punt_return_fumble_shows_raw_return_cell_without_recovery_roll(self):
        from paydirt.game_engine import PaydirtGameEngine
        from paydirt.interactive_game import display_play_result

        home_chart = create_mock_chart("HOM", "Home Team")
        away_chart = create_mock_chart("AWY", "Away Team")
        game = PaydirtGameEngine(home_chart, away_chart)
        game.state.is_home_possession = True
        result = PlayResult(
            result_type=ResultType.FUMBLE,
            raw_result="31",
            dice_roll=19,
            punt_return_dice=11,
            punt_return_result="F",
            fumble_recovered=True,
            fumble_resolved=True,
        )
        outcome = PlayOutcome(
            play_type=PlayType.PUNT,
            defense_type=DefenseType.STANDARD,
            result=result,
            description="Punt 31 yards, FUMBLE on the return! Recovered by HOM at HOM 46; 1st and 10.",
        )

        ig.COMPACT_MODE = True
        with patch("sys.stdout", new_callable=StringIO) as mock_stdout:
            display_play_result(
                game, outcome, PlayType.PUNT, DefenseType.STANDARD, home_chart,
                offense_was_home=True,
            )

        output = mock_stdout.getvalue()
        assert 'P:19→"31" | R:11→"F" | return' in output
        assert 'R:11→""' not in output
        assert "Ret:" not in output


class TestCompactOrdinaryFumbleTrace:
    """Compact fumble traces show only chart facts the engine actually resolved."""

    def test_defensive_recovery_shows_defensive_row_without_fake_return_roll(self):
        from paydirt.game_engine import PaydirtGameEngine
        from paydirt.interactive_game import display_play_result
        from paydirt.play_events import EventType, PlayEvent, PlayTransaction

        home_chart = create_mock_chart("HOM", "Home Team")
        away_chart = create_mock_chart("AWY", "Away Team")
        game = PaydirtGameEngine(home_chart, away_chart)
        game.state.is_home_possession = False
        result = PlayResult(
            result_type=ResultType.FUMBLE,
            raw_result="F + 19",
            dice_roll=32,
            defense_modifier="",
            defense_dice="R2+G1=3",
            fumble_recovery_roll=33,
            fumble_spot=75,
            fumble_recovered=False,
            fumble_resolved=True,
        )
        transaction = PlayTransaction(is_complete=True, turnover=True, yards_gained=19)
        transaction.add_event(PlayEvent(event_type=EventType.FUMBLE, description="Fumble", spot=75))
        transaction.add_event(
            PlayEvent(event_type=EventType.FUMBLE_RECOVERY, description="Defense recovered", dice_roll=33)
        )
        outcome = PlayOutcome(
            play_type=PlayType.LINE_PLUNGE,
            defense_type=DefenseType.STANDARD,
            result=result,
            yards_gained=19,
            turnover=True,
            description="FUMBLE! Defense recovers at HOM 25.",
            transaction=transaction,
        )

        ig.COMPACT_MODE = True
        with patch("sys.stdout", new_callable=StringIO) as mock_stdout:
            display_play_result(
                game, outcome, PlayType.LINE_PLUNGE, DefenseType.STANDARD, away_chart,
                offense_was_home=False,
            )

        output = mock_stdout.getvalue()
        assert 'D:3→""' in output
        assert 'R:33→"lost"' in output
        assert "Ret:" not in output
    """Tests to ensure display_play_result shows the correct team on offense."""
    
    def test_offense_was_home_parameter_used_when_provided(self):
        """When offense_was_home is explicitly passed, it should be used."""
        # This tests the fix for the turnover on downs bug
        from paydirt.game_engine import PaydirtGameEngine
        from paydirt.interactive_game import display_play_result
        
        # Create mock charts
        home_chart = create_mock_chart("Wash 83", "Washington Redskins")
        away_chart = create_mock_chart("NYG '83", "New York Giants")
        
        # Create game
        game = PaydirtGameEngine(home_chart, away_chart)
        
        # Simulate: Home team (Wash) was on offense, but possession has now switched
        # (e.g., turnover on downs after 4th down failure)
        game.state.is_home_possession = False  # Now away team has ball
        
        # Create an incomplete pass outcome (no turnover flag, but possession changed)
        result = PlayResult(
            result_type=ResultType.INCOMPLETE,
            yards=0,
            description="Incomplete pass",
            dice_roll=25,
            raw_result="INC"
        )
        outcome = PlayOutcome(
            play_type=PlayType.MEDIUM_PASS,
            defense_type=DefenseType.STANDARD,
            result=result,
            yards_gained=0,
            turnover=False,  # Not marked as turnover, but possession switched via next_down()
            description="Incomplete pass - turnover on downs"
        )
        
        # Capture stdout to verify correct team is shown
        with patch('sys.stdout', new_callable=StringIO) as mock_stdout:
            # Pass offense_was_home=True to indicate home team was on offense
            display_play_result(game, outcome, PlayType.MEDIUM_PASS, DefenseType.STANDARD, 
                              home_chart, offense_was_home=True)
            output = mock_stdout.getvalue()
        
        # Should show Wash 83 (home) on offense, not NYG '83 (away)
        assert "Wash 83" in output, f"Expected 'Wash 83' in output but got: {output}"
        # The play header should show the home team on offense
        assert "Wash 83 Medium Pass" in output or "THE PLAY: Wash 83" in output, \
            f"Expected home team on offense in play header but got: {output}"
    
    def test_away_team_on_offense_with_explicit_parameter(self):
        """When away team was on offense, display should show away team."""
        from paydirt.game_engine import PaydirtGameEngine
        from paydirt.interactive_game import display_play_result
        
        home_chart = create_mock_chart("Wash 83", "Washington Redskins")
        away_chart = create_mock_chart("NYG '83", "New York Giants")
        
        game = PaydirtGameEngine(home_chart, away_chart)
        
        # Away team was on offense, now home has ball (turnover on downs)
        game.state.is_home_possession = True
        
        result = PlayResult(
            result_type=ResultType.INCOMPLETE,
            yards=0,
            description="Incomplete pass",
            dice_roll=25,
            raw_result="INC"
        )
        outcome = PlayOutcome(
            play_type=PlayType.MEDIUM_PASS,
            defense_type=DefenseType.STANDARD,
            result=result,
            yards_gained=0,
            turnover=False,
            description="Incomplete pass - turnover on downs"
        )
        
        with patch('sys.stdout', new_callable=StringIO) as mock_stdout:
            # Pass offense_was_home=False to indicate away team was on offense
            display_play_result(game, outcome, PlayType.MEDIUM_PASS, DefenseType.STANDARD,
                              home_chart, offense_was_home=False)
            output = mock_stdout.getvalue()
        
        # Should show NYG '83 (away) on offense
        assert "NYG '83" in output, f"Expected 'NYG '83' in output but got: {output}"


class TestCompactDisplayTouchdown:
    """Tests to ensure compact display correctly shows touchdowns."""

    def test_touchdown_not_shown_as_no_gain(self):
        """TD with yards_gained=0 should show 'TOUCHDOWN!' not 'No gain'."""
        import paydirt.interactive_game as ig
        from paydirt.game_engine import PaydirtGameEngine
        from paydirt.interactive_game import display_play_result

        home_chart = create_mock_chart("PHI '83", "Philadelphia Eagles")
        away_chart = create_mock_chart("SF '83", "San Francisco 49ers")

        game = PaydirtGameEngine(home_chart, away_chart)
        game.state.is_home_possession = True

        # Create a TD outcome with yards_gained=0 (as happens with direct TD results)
        result = PlayResult(
            result_type=ResultType.TOUCHDOWN,
            yards=0,
            description="TOUCHDOWN! [Off: B1+W5+W5=19, Def: R2+G0=2]",
            dice_roll=19,
            raw_result="TD",
            defense_modifier=""
        )
        outcome = PlayOutcome(
            play_type=PlayType.LONG_PASS,
            defense_type=DefenseType.STANDARD,
            result=result,
            yards_gained=0,
            touchdown=True,
            description="TOUCHDOWN! [Off: B1+W5+W5=19, Def: R2+G0=2]"
        )

        # Enable compact mode for this test
        original_compact = ig.COMPACT_MODE
        ig.COMPACT_MODE = True

        try:
            with patch('sys.stdout', new_callable=StringIO) as mock_stdout:
                display_play_result(game, outcome, PlayType.LONG_PASS, DefenseType.STANDARD,
                                    home_chart, offense_was_home=True)
                output = mock_stdout.getvalue()

            # Should show TOUCHDOWN, not "No gain"
            assert "No gain" not in output, f"TD should not show 'No gain': {output}"
            assert "TOUCHDOWN" in output, f"Expected 'TOUCHDOWN' in output: {output}"
        finally:
            ig.COMPACT_MODE = original_compact

    def test_touchdown_via_outcome_flag_not_result_type(self):
        """TD via outcome.touchdown=True (not result_type) should also show correctly."""
        import paydirt.interactive_game as ig
        from paydirt.game_engine import PaydirtGameEngine
        from paydirt.interactive_game import display_play_result

        home_chart = create_mock_chart("PHI '83", "Philadelphia Eagles")
        away_chart = create_mock_chart("SF '83", "San Francisco 49ers")

        game = PaydirtGameEngine(home_chart, away_chart)
        game.state.is_home_possession = True

        # Create outcome where result_type is YARDS but touchdown=True
        # (e.g., a long run that scores)
        result = PlayResult(
            result_type=ResultType.YARDS,
            yards=45,
            description="Offense result: 45 [Off: B3+W5+W5=38, Def: R1+G0=1]",
            dice_roll=38,
            raw_result="45",
            defense_modifier=""
        )
        outcome = PlayOutcome(
            play_type=PlayType.OFF_TACKLE,
            defense_type=DefenseType.STANDARD,
            result=result,
            yards_gained=45,
            touchdown=True,  # TD via flag, not result_type
            description="Offense result: 45 [Off: B3+W5+W5=38, Def: R1+G0=1]"
        )

        original_compact = ig.COMPACT_MODE
        ig.COMPACT_MODE = True

        try:
            with patch('sys.stdout', new_callable=StringIO) as mock_stdout:
                display_play_result(game, outcome, PlayType.OFF_TACKLE, DefenseType.STANDARD,
                                    home_chart, offense_was_home=True)
                output = mock_stdout.getvalue()

            assert "No gain" not in output, f"TD should not show 'No gain': {output}"
            assert "TOUCHDOWN" in output, f"Expected 'TOUCHDOWN' in output: {output}"
        finally:
            ig.COMPACT_MODE = original_compact


class TestCompactDisplayTurnoverReturns:
    """Tests for turnover return yardage and red zone alerts in compact display."""

    def test_fumble_return_shows_yardage(self):
        """Fumble with return yardage should show the return distance."""
        import paydirt.interactive_game as ig
        from paydirt.game_engine import PaydirtGameEngine
        from paydirt.interactive_game import display_play_result

        home_chart = create_mock_chart("CHI '83", "Chicago Bears")
        away_chart = create_mock_chart("ATL '83", "Atlanta Falcons")

        game = PaydirtGameEngine(home_chart, away_chart)
        game.state.is_home_possession = False  # ATL now has ball after fumble recovery
        game.state.ball_position = 99  # ATL at CHI 1 yard line (red zone)

        # Create a fumble outcome with return yardage
        result = PlayResult(
            result_type=ResultType.FUMBLE,
            yards=-2,
            description="FUMBLE! Defense recovers!",
            dice_roll=39,
            raw_result="F"
        )
        result.fumble_return_yards = 29  # Returned 29 yards
        result.fumble_spot = 70
        result.fumble_recovered = False

        outcome = PlayOutcome(
            play_type=PlayType.DRAW,
            defense_type=DefenseType.LONG_PASS,
            result=result,
            yards_gained=-2,
            turnover=True,
            description="FUMBLE! Defense recovers!"
        )

        original_compact = ig.COMPACT_MODE
        ig.COMPACT_MODE = True

        try:
            with patch('sys.stdout', new_callable=StringIO) as mock_stdout:
                display_play_result(game, outcome, PlayType.DRAW, DefenseType.LONG_PASS,
                                    home_chart, offense_was_home=True)
                output = mock_stdout.getvalue()

            # Should show return yardage
            assert "Returned 29 yds" in output, f"Expected return yardage in output: {output}"
            # Should show red zone alert (ball at 99 = goal line)
            assert "GOAL LINE" in output or "RED ZONE" in output, f"Expected red zone alert: {output}"
        finally:
            ig.COMPACT_MODE = original_compact


class TestScrambleDisplayClassification:
    """A designation-cost loss on a scramble is not a sack in the verbose CLI."""

    @pytest.mark.parametrize("compact", [False, True])
    def test_positive_scramble_made_negative_is_not_labelled_sacked(self, compact):
        import paydirt.interactive_game as ig
        from paydirt.game_engine import PaydirtGameEngine
        from paydirt.interactive_game import display_play_result

        home_chart = create_mock_chart("HOM '83", "Home Team")
        away_chart = create_mock_chart("AWY '83", "Away Team")
        game = PaydirtGameEngine(home_chart, away_chart)
        result = PlayResult(
            result_type=ResultType.QB_SCRAMBLE, yards=3, offense_yards=3,
            description="QB scramble")
        outcome = PlayOutcome(
            play_type=PlayType.MEDIUM_PASS, defense_type=DefenseType.STANDARD,
            result=result, yards_gained=-2,
            description="QB scramble (Out of Bounds designation: -5 yards)")

        original_compact = ig.COMPACT_MODE
        ig.COMPACT_MODE = compact
        try:
            with patch('sys.stdout', new_callable=StringIO) as mock_stdout:
                display_play_result(game, outcome, PlayType.MEDIUM_PASS,
                                    DefenseType.STANDARD, home_chart)
                output = mock_stdout.getvalue()
        finally:
            ig.COMPACT_MODE = original_compact

        assert "SACK" not in output.upper(), output
        assert "2" in output, output

    def test_fumble_return_td_shows_scoop_and_score(self):
        """Fumble returned for TD should show SCOOP AND SCORE."""
        import paydirt.interactive_game as ig
        from paydirt.game_engine import PaydirtGameEngine
        from paydirt.interactive_game import display_play_result

        home_chart = create_mock_chart("CHI '83", "Chicago Bears")
        away_chart = create_mock_chart("ATL '83", "Atlanta Falcons")

        game = PaydirtGameEngine(home_chart, away_chart)
        game.state.is_home_possession = False
        game.state.ball_position = 97

        result = PlayResult(
            result_type=ResultType.FUMBLE,
            yards=-2,
            description="FUMBLE! Returned for TD!",
            dice_roll=39,
            raw_result="F"
        )
        result.fumble_return_yards = 50

        outcome = PlayOutcome(
            play_type=PlayType.DRAW,
            defense_type=DefenseType.LONG_PASS,
            result=result,
            yards_gained=-2,
            turnover=True,
            touchdown=True,
            description="FUMBLE! Returned for TD!"
        )

        original_compact = ig.COMPACT_MODE
        ig.COMPACT_MODE = True

        try:
            with patch('sys.stdout', new_callable=StringIO) as mock_stdout:
                display_play_result(game, outcome, PlayType.DRAW, DefenseType.LONG_PASS,
                                    home_chart, offense_was_home=True)
                output = mock_stdout.getvalue()

            assert "SCOOP AND SCORE" in output, f"Expected 'SCOOP AND SCORE' in output: {output}"
        finally:
            ig.COMPACT_MODE = original_compact

    def test_interception_return_shows_yardage(self):
        """Interception with return yardage should show the return distance."""
        import paydirt.interactive_game as ig
        from paydirt.game_engine import PaydirtGameEngine
        from paydirt.interactive_game import display_play_result

        home_chart = create_mock_chart("CHI '83", "Chicago Bears")
        away_chart = create_mock_chart("ATL '83", "Atlanta Falcons")

        game = PaydirtGameEngine(home_chart, away_chart)
        game.state.is_home_possession = False
        game.state.ball_position = 85  # In red zone

        result = PlayResult(
            result_type=ResultType.INTERCEPTION,
            yards=0,
            description="INTERCEPTED!",
            dice_roll=25,
            raw_result="INT"
        )
        result.int_return_yards = 35
        result.int_return_dice = 14
        result.int_spot = 50  # INT at own 50

        outcome = PlayOutcome(
            play_type=PlayType.LONG_PASS,
            defense_type=DefenseType.STANDARD,
            result=result,
            yards_gained=0,
            turnover=True,
            description="INTERCEPTED!"
        )

        original_compact = ig.COMPACT_MODE
        ig.COMPACT_MODE = True

        try:
            with patch('sys.stdout', new_callable=StringIO) as mock_stdout:
                display_play_result(game, outcome, PlayType.LONG_PASS, DefenseType.STANDARD,
                                    home_chart, offense_was_home=True)
                output = mock_stdout.getvalue()

            assert "Returned 35 yds" in output, f"Expected return yardage in output: {output}"
            assert "RED ZONE" in output, f"Expected red zone alert: {output}"
        finally:
            ig.COMPACT_MODE = original_compact

    def test_fumble_touchback_shows_touchback(self):
        """Fumble in end zone recovered by defense should show TOUCHBACK."""
        import paydirt.interactive_game as ig
        from paydirt.game_engine import PaydirtGameEngine
        from paydirt.interactive_game import display_play_result

        home_chart = create_mock_chart("CHI '83", "Chicago Bears")
        away_chart = create_mock_chart("ATL '83", "Atlanta Falcons")

        game = PaydirtGameEngine(home_chart, away_chart)
        # CHI now has ball at own 20 after touchback
        game.state.is_home_possession = True
        game.state.ball_position = 20

        # Create a fumble outcome with touchback description
        result = PlayResult(
            result_type=ResultType.FUMBLE,
            yards=0,
            description="Fumble recovered by defense in end zone - TOUCHBACK",
            dice_roll=13,
            raw_result="F"
        )

        outcome = PlayOutcome(
            play_type=PlayType.SHORT_PASS,
            defense_type=DefenseType.SHORT_PASS,
            result=result,
            yards_gained=0,
            turnover=True,
            description="Fumble recovered by defense in end zone - TOUCHBACK"
        )

        original_compact = ig.COMPACT_MODE
        ig.COMPACT_MODE = True

        try:
            with patch('sys.stdout', new_callable=StringIO) as mock_stdout:
                display_play_result(game, outcome, PlayType.SHORT_PASS, DefenseType.SHORT_PASS,
                                    away_chart, offense_was_home=False)
                output = mock_stdout.getvalue()

            # Should show TOUCHBACK
            assert "TOUCHBACK" in output, f"Expected 'TOUCHBACK' in output: {output}"
            assert "FUMBLE" in output, f"Expected 'FUMBLE' in output: {output}"
        finally:
            ig.COMPACT_MODE = original_compact


class TestFumbleReturnDiceDisplay:
    """Tests for fumble return dice roll display in technical details line.
    
    Bug fix: Fumble return was showing Ret:99 but missing the dice roll.
    Should show Ret:XX→YY format (e.g., Ret:38→99) to match INT return format.
    """
    
    def test_fumble_return_td_shows_dice_roll(self):
        """Fumble returned for TD should show the return dice roll (e.g., Ret:38→99)."""
        import paydirt.interactive_game as ig
        from paydirt.game_engine import PaydirtGameEngine
        from paydirt.interactive_game import display_play_result
        from paydirt.play_events import EventType, PlayEvent, PlayTransaction

        home_chart = create_mock_chart("SF '83", "San Francisco 49ers")
        away_chart = create_mock_chart("ATL '83", "Atlanta Falcons")

        game = PaydirtGameEngine(home_chart, away_chart)
        # ATL recovers fumble and returns it for TD - ATL is away team
        game.state.is_home_possession = False
        game.state.ball_position = 97  # ATL at SF 1

        result = PlayResult(
            result_type=ResultType.FUMBLE,
            yards=-1,
            description="FUMBLE - Loss! Returned for TD!",
            dice_roll=16,
            raw_result="F"
        )
        result.fumble_return_yards = 99
        result.fumble_return_dice = 38
        result.fumble_spot = 1
        result.fumble_recovered = False

        outcome = PlayOutcome(
            play_type=PlayType.LINE_PLUNGE,
            defense_type=DefenseType.STANDARD,
            result=result,
            yards_gained=-1,
            turnover=True,
            touchdown=True,
            description="FUMBLE - Loss! RETURNED FOR TD!"
        )

        # Create transaction with fumble return event (like real game engine does)
        txn = PlayTransaction(
            events=[],
            is_complete=True,
            turnover=True,
            touchdown=True,
            yards_gained=-1,
            possession_team="ATL '83"
        )
        txn.add_event(PlayEvent(
            event_type=EventType.FUMBLE,
            description="Fumble",
            yards=-1,
            spot=1,
            dice_roll=16,
            dice_desc="F",
            chart_result="F",
            acting_team="ATL '83"
        ))
        txn.add_event(PlayEvent(
            event_type=EventType.FUMBLE_RECOVERY,
            description="Defense recovered",
            yards=-1,
            dice_roll=38,
            dice_desc="lost",
            chart_result="lost",
            acting_team="ATL '83"
        ))
        txn.add_event(PlayEvent(
            event_type=EventType.FUMBLE_RETURN,
            description="Returned for TOUCHDOWN!",
            yards=99,
            dice_roll=38,
            dice_desc="38",
            chart_result="99",
            acting_team="ATL '83"
        ))
        outcome.transaction = txn

        original_compact = ig.COMPACT_MODE
        ig.COMPACT_MODE = True

        try:
            with patch('sys.stdout', new_callable=StringIO) as mock_stdout:
                display_play_result(game, outcome, PlayType.LINE_PLUNGE, DefenseType.STANDARD,
                                    away_chart, offense_was_home=False)
                output = mock_stdout.getvalue()

            # Should show "Ret:38→99" format (dice roll followed by yards)
            assert "Ret:38→99" in output, f"Expected 'Ret:38→99' in output: {output}"
            assert "SCOOP AND SCORE" in output, f"Expected 'SCOOP AND SCORE' in output: {output}"
            assert "FUMBLE" in output, f"Expected 'FUMBLE' in output: {output}"
        finally:
            ig.COMPACT_MODE = original_compact


class TestPuntReturnFumbleDisplay:
    """Tests for punt return fumble display showing dice rolls."""
    
    def test_punt_return_fumble_shows_dice_rolls(self):
        """Punt return fumble should show both punt and return dice rolls."""
        import paydirt.interactive_game as ig
        from paydirt.game_engine import PaydirtGameEngine
        from paydirt.interactive_game import display_play_result

        home_chart = create_mock_chart("CHI '83", "Chicago Bears")
        away_chart = create_mock_chart("ATL '83", "Atlanta Falcons")

        game = PaydirtGameEngine(home_chart, away_chart)
        game.state.is_home_possession = False  # Away (ATL) is on offense
        game.state.ball_position = 30

        # Create a punt return fumble outcome
        result = PlayResult(
            result_type=ResultType.YARDS,
            yards=40,
            description="Punt 40 yards, FUMBLE on the return! Recovered at opponent's 30",
            dice_roll=17,
            raw_result="40"
        )
        result.punt_return_dice = 10  # Return dice that caused fumble

        outcome = PlayOutcome(
            play_type=PlayType.PUNT,
            defense_type=DefenseType.STANDARD,
            result=result,
            yards_gained=40,
            turnover=False,  # Kicking team recovers
            description="Punt 40 yards, FUMBLE on the return! Recovered at opponent's 30"
        )

        original_compact = ig.COMPACT_MODE
        ig.COMPACT_MODE = True

        try:
            with patch('sys.stdout', new_callable=StringIO) as mock_stdout:
                display_play_result(game, outcome, PlayType.PUNT, DefenseType.STANDARD,
                                    away_chart, offense_was_home=False)
                output = mock_stdout.getvalue()

            # Should show both punt dice and return dice
            assert "P:17" in output, f"Expected 'P:17' in output: {output}"
            assert "R:10" in output, f"Expected 'R:10' in output: {output}"
            assert "FUMBLE" in output, f"Expected 'FUMBLE' in output: {output}"
            assert outcome.description in output
            assert 'recovers and keeps possession' not in output
        finally:
            ig.COMPACT_MODE = original_compact
    
    def test_punt_return_fumble_no_dice_when_not_set(self):
        """Punt return fumble without return dice set should not show dice breakdown."""
        import paydirt.interactive_game as ig
        from paydirt.game_engine import PaydirtGameEngine
        from paydirt.interactive_game import display_play_result

        home_chart = create_mock_chart("CHI '83", "Chicago Bears")
        away_chart = create_mock_chart("ATL '83", "Atlanta Falcons")

        game = PaydirtGameEngine(home_chart, away_chart)
        game.state.is_home_possession = False
        game.state.ball_position = 30

        # Create a punt return fumble outcome WITHOUT punt_return_dice set
        result = PlayResult(
            result_type=ResultType.YARDS,
            yards=40,
            description="Punt 40 yards, FUMBLE on the return! Recovered at opponent's 30",
            dice_roll=17,
            raw_result="40"
        )
        # Note: punt_return_dice is NOT set

        outcome = PlayOutcome(
            play_type=PlayType.PUNT,
            defense_type=DefenseType.STANDARD,
            result=result,
            yards_gained=40,
            turnover=False,
            description="Punt 40 yards, FUMBLE on the return! Recovered at opponent's 30"
        )

        original_compact = ig.COMPACT_MODE
        ig.COMPACT_MODE = True

        try:
            with patch('sys.stdout', new_callable=StringIO) as mock_stdout:
                display_play_result(game, outcome, PlayType.PUNT, DefenseType.STANDARD,
                                    away_chart, offense_was_home=False)
                output = mock_stdout.getvalue()

            # Should NOT show the dice breakdown format
            assert "P:" not in output, f"Did not expect 'P:' in output: {output}"
            assert "R:" not in output, f"Did not expect 'R:' in output: {output}"
            # But should still show FUMBLE
            assert "FUMBLE" in output, f"Expected 'FUMBLE' in output: {output}"
        finally:
            ig.COMPACT_MODE = original_compact


class TestCompactDisplayInterceptionTouchback:
    """End-zone interceptions must not be presented as a gained pass or return."""

    def test_end_zone_interception_shows_touchback_not_return(self) -> None:
        home_chart = create_mock_chart("CHI '83", "Chicago Bears")
        away_chart = create_mock_chart("GB '83", "Green Bay Packers")
        from paydirt.game_engine import PaydirtGameEngine

        game = PaydirtGameEngine(home_chart, away_chart)
        game.state.is_home_possession = True
        game.state.ball_position = 20
        result = PlayResult(
            result_type=ResultType.INTERCEPTION, yards=13, dice_roll=30,
            raw_result="INT 13", description="Interception in end zone - TOUCHBACK",
        )
        result.int_spot = 20
        result.int_return_yards = 0
        result.int_return_dice = 0
        outcome = PlayOutcome(
            play_type=PlayType.MEDIUM_PASS, defense_type=DefenseType.SHORT_PASS,
            result=result, yards_gained=0, turnover=True,
            description=result.description,
        )
        ig.COMPACT_MODE = True
        with patch("sys.stdout", new_callable=StringIO) as captured:
            ig.display_play_result(game, outcome, PlayType.MEDIUM_PASS,
                                   DefenseType.SHORT_PASS, away_chart,
                                   offense_was_home=False)
        output = captured.getvalue()
        assert "INTERCEPTED in end zone - TOUCHBACK" in output
        assert "Returned" not in output
        assert "+13" not in output
        assert 'O:30→"INT 13"' in output  # Labeled trace, not gained yardage.


class TestCompactFieldGoalDisplay:
    """Field-goal display retains original attempt metadata after a penalty decision."""

    def test_penalty_decision_miss_uses_original_attempt_distance(self) -> None:
        from paydirt.game_engine import PaydirtGameEngine

        home_chart = create_mock_chart("NO '83", "New Orleans Saints")
        away_chart = create_mock_chart("MIA '83", "Miami Dolphins")
        game = PaydirtGameEngine(home_chart, away_chart)
        result = PlayResult(
            result_type=ResultType.YARDS, yards=21, dice_roll=23,
            raw_result="21", description="Field goal NO GOOD",
        )
        outcome = PlayOutcome(
            play_type=PlayType.FIELD_GOAL, defense_type=DefenseType.STANDARD,
            result=result, field_goal_made=False, description="Field goal NO GOOD",
        )
        outcome._fg_distance_to_goal = 30
        outcome._fg_statistical_distance = 47
        ig.COMPACT_MODE = True

        with patch("sys.stdout", new_callable=StringIO) as captured:
            ig.display_play_result(
                game, outcome, PlayType.FIELD_GOAL, DefenseType.STANDARD,
                home_chart, offense_was_home=True,
            )

        output = captured.getvalue()
        assert "FG 47 yards: NO GOOD" in output
        assert "Needed" not in output

        # The original attempt metadata must still reach the verbose display.
        ig.COMPACT_MODE = False
        with patch("sys.stdout", new_callable=StringIO) as verbose:
            ig.display_play_result(
                game, outcome, PlayType.FIELD_GOAL, DefenseType.STANDARD,
                home_chart, offense_was_home=True,
            )
        assert "LOS need: 30 yards to the goal line" in verbose.getvalue()


class TestFieldGoalMissReason:
    """Miss wording explains the miss instead of echoing an internal LOS number."""

    @staticmethod
    def _reason(roll: int, cell: str, need: int):
        return ig.field_goal_miss_reason(
            dice_roll=roll, chart_result=cell, distance_to_goal=need
        )

    def test_ng_reports_a_direction_and_never_a_distance(self) -> None:
        reason, detail = self._reason(30, "NG", 5)
        assert reason in {"WIDE LEFT", "WIDE RIGHT", "SHORT"}
        assert detail == ""

    def test_same_roll_replays_to_the_same_wording(self) -> None:
        for roll in range(10, 40):
            first = self._reason(roll, "NG", 5)
            second = self._reason(roll, "NG", 5)
            assert first == second

    def test_rolls_produce_both_wide_left_and_wide_right(self) -> None:
        reasons = {self._reason(roll, "NG", 5)[0] for roll in range(10, 40)}
        assert {"WIDE LEFT", "WIDE RIGHT"} <= reasons

    def test_numeric_cell_below_the_need_is_short_and_states_the_gap(self) -> None:
        reason, detail = self._reason(23, "3", 5)
        assert reason == "SHORT"
        assert "3" in detail and "5" in detail

    def test_empty_cell_is_treated_as_a_plain_miss(self) -> None:
        reason, detail = self._reason(12, "", 20)
        assert reason in {"WIDE LEFT", "WIDE RIGHT", "SHORT"}
        assert detail == ""

    def test_blocked_and_snap_fumble_cells_are_not_rewritten(self) -> None:
        for cell in ("BK -7", "F SNAP LOST 0", "F - 7"):
            reason, detail = self._reason(18, cell, 20)
            assert reason in {"WIDE LEFT", "WIDE RIGHT", "SHORT"}
            assert detail == ""


class TestFieldGoalMissDisplay:
    """Both display modes report a reason and drop the unlabelled LOS number."""

    def _miss_outcome(self, cell: str = "NG", roll: int = 30):
        result = PlayResult(
            result_type=ResultType.YARDS, yards=0, dice_roll=roll,
            raw_result=cell, description="Field goal NO GOOD",
        )
        outcome = PlayOutcome(
            play_type=PlayType.FIELD_GOAL, defense_type=DefenseType.STANDARD,
            result=result, field_goal_made=False, description="Field goal NO GOOD",
        )
        outcome._fg_distance_to_goal = 5
        outcome._fg_statistical_distance = 22
        return outcome

    def _display(self, outcome, game, chart):
        ig.display_play_result(
            game, outcome, PlayType.FIELD_GOAL, DefenseType.STANDARD,
            chart, offense_was_home=True,
        )

    def test_compact_miss_names_the_reason_and_hides_the_los_number(self) -> None:
        from paydirt.game_engine import PaydirtGameEngine

        chart = create_mock_chart("STL '83", "St. Louis Cardinals")
        game = PaydirtGameEngine(chart, create_mock_chart("TB '83", "Tampa Bay Buccaneers"))
        ig.COMPACT_MODE = True

        with patch("sys.stdout", new_callable=StringIO) as captured:
            self._display(self._miss_outcome(), game, chart)

        output = captured.getvalue()
        assert "FG 22 yards: NO GOOD - " in output
        assert "Needed" not in output
        assert 'Roll: 30 → "NG"' in output

    def test_verbose_miss_names_the_reason_and_labels_the_los_need(self) -> None:
        from paydirt.game_engine import PaydirtGameEngine

        chart = create_mock_chart("STL '83", "St. Louis Cardinals")
        game = PaydirtGameEngine(chart, create_mock_chart("TB '83", "Tampa Bay Buccaneers"))
        ig.COMPACT_MODE = False

        with patch("sys.stdout", new_callable=StringIO) as captured:
            self._display(self._miss_outcome(), game, chart)

        output = captured.getvalue()
        assert "NO GOOD! " in output
        assert "LOS need: 5 yards to the goal line" in output

    def test_good_field_goal_is_unchanged(self) -> None:
        from paydirt.game_engine import PaydirtGameEngine

        chart = create_mock_chart("STL '83", "St. Louis Cardinals")
        game = PaydirtGameEngine(chart, create_mock_chart("TB '83", "Tampa Bay Buccaneers"))
        result = PlayResult(
            result_type=ResultType.YARDS, yards=0, dice_roll=33,
            raw_result="35", description="Field goal GOOD",
        )
        outcome = PlayOutcome(
            play_type=PlayType.FIELD_GOAL, defense_type=DefenseType.STANDARD,
            result=result, field_goal_made=True, description="Field goal GOOD",
        )
        outcome._fg_distance_to_goal = 5
        outcome._fg_statistical_distance = 22
        ig.COMPACT_MODE = True

        with patch("sys.stdout", new_callable=StringIO) as captured:
            self._display(outcome, game, chart)

        output = captured.getvalue()
        assert "FG 22 yards: GOOD!" in output
        assert "NO GOOD" not in output


class TestFieldGoalRangeGate:
    """The 4th-down prompt never offers a kick the chart cannot convert."""

    @staticmethod
    def _game(ball_position: int, cells: dict[int, str]):
        from paydirt.game_engine import PaydirtGameEngine

        chart = create_mock_chart("TB '83", "Tampa Bay Buccaneers")
        chart.special_teams.field_goal = dict(cells)
        game = PaydirtGameEngine(chart, create_mock_chart("STL '83", "St. Louis Cardinals"))
        game.state.is_home_possession = True
        game.state.ball_position = ball_position
        game.state.down = 4
        game.state.yards_to_go = 5
        return game, chart

    def test_in_range_when_chart_reach_covers_the_goal_line(self) -> None:
        game, _ = self._game(75, {10: "40"})  # own 25 -> need 25
        assert ig.field_goal_in_range(game) is True

    def test_out_of_range_when_chart_reach_falls_short(self) -> None:
        game, _ = self._game(72, {10: "40"})  # own 28 -> need 28, reach 40 -> in
        assert ig.field_goal_in_range(game) is True
        game.state.ball_position = 20  # own 20 -> need 80
        assert ig.field_goal_in_range(game) is False

    def test_hope_yards_extends_the_limit_exactly(self) -> None:
        from paydirt.interactive_game import FIELD_GOAL_HOPE_YARDS

        assert FIELD_GOAL_HOPE_YARDS == 5
        # reach 40, own 45 -> need 55 = reach + 5, allowed
        game, _ = self._game(55, {10: "40"})
        assert ig.field_goal_in_range(game) is True
        # one yard farther -> need 56 > reach + 5, refused
        game.state.ball_position = 54
        assert ig.field_goal_in_range(game) is False

    def test_empty_chart_stays_unrestricted(self) -> None:
        game, _ = self._game(10, {})
        assert ig.field_goal_chart_reach(game) == 0
        assert ig.field_goal_in_range(game) is True

    def test_compact_prompt_hides_out_of_range_field_goal(self) -> None:
        game, _ = self._game(20, {10: "40"})  # own 20, chart reach 40
        ig.COMPACT_MODE = True
        with patch("sys.stdout", new_callable=StringIO) as out:
            calls = iter(["P"])
            with patch("builtins.input", lambda *_: next(calls)):
                ig._get_human_offense_play_compact(game, game.state, False)
        text = out.getvalue()
        assert "FG out of range" in text
        assert "F=FG(" not in text

    def test_compact_prompt_still_offers_an_in_range_kick(self) -> None:
        game, _ = self._game(80, {10: "40"})  # own 20 from goal -> need 20
        ig.COMPACT_MODE = True
        with patch("sys.stdout", new_callable=StringIO) as out:
            calls = iter(["P"])
            with patch("builtins.input", lambda *_: next(calls)):
                ig._get_human_offense_play_compact(game, game.state, False)
        text = out.getvalue()
        assert "F=FG(37yd)" in text
        assert "FG out of range" not in text

    def test_help_menu_matches_the_prompt_rule(self) -> None:
        # reach 40, own 45 -> need 55 is inside the +5 hope window.
        game, _ = self._game(55, {10: "40"})
        ig.COMPACT_MODE = True
        with patch("sys.stdout", new_callable=StringIO) as out:
            calls = iter(["?", "P"])
            with patch("builtins.input", lambda *_: next(calls)):
                ig._get_human_offense_play_compact(game, game.state, False)
        text = out.getvalue()
        assert "[F] FIELD GOAL" in text
        assert "(Out of range)" not in text

    def test_help_menu_marks_a_kick_beyond_the_hope_window(self) -> None:
        game, _ = self._game(54, {10: "40"})  # need 56 > reach + 5
        ig.COMPACT_MODE = True
        with patch("sys.stdout", new_callable=StringIO) as out:
            calls = iter(["?", "P"])
            with patch("builtins.input", lambda *_: next(calls)):
                ig._get_human_offense_play_compact(game, game.state, False)
        assert "(Out of range)" in out.getvalue()

    def test_compact_f_is_rejected_when_out_of_range(self) -> None:
        game, _ = self._game(20, {10: "40"})
        ig.COMPACT_MODE = True
        with patch("sys.stdout", new_callable=StringIO) as out:
            calls = iter(["F", "P"])
            with patch("builtins.input", lambda *_: next(calls)):
                play_type, *_ = ig._get_human_offense_play_compact(game, game.state, False)
        assert play_type is PlayType.PUNT
        assert "out of range" in out.getvalue()


class TestCompactCoachAssist:
    """Compact prompts retain their coach-assist helper and chart default."""

    @staticmethod
    def _game():
        from paydirt.game_engine import PaydirtGameEngine

        chart = create_mock_chart("TB '83", "Tampa Bay Buccaneers")
        game = PaydirtGameEngine(chart, create_mock_chart("STL '83", "St. Louis Cardinals"))
        game.state.is_home_possession = True
        game.state.down = 1
        game.state.yards_to_go = 5
        return game

    def test_no_huddle_toggle_preserves_helper_and_chart_recommendation(self) -> None:
        class FakeHelper:
            @staticmethod
            def suggest_offense_plays(down, distance, count=3, **kwargs):
                return [{
                    "play": "Med",
                    "target_yards": 3,
                    "target_rate": 50.0,
                    "success_rate": 60.0,
                    "avg_yards": 4.2,
                    "coverage": 0.8,
                    "explanation": "Synthetic chart recommendation",
                }]

            @staticmethod
            def get_situation_tip(*args, **kwargs):
                return "Synthetic tip"

        game = self._game()
        calls = iter(["N", ""])
        with patch.object(ig, "AI_HELPER_ENABLED", True), patch(
            "sys.stdout", new_callable=StringIO
        ) as out, patch("builtins.input", lambda *_: next(calls)), patch(
            "paydirt.interactive_game.random.random", return_value=0.0
        ):
            result = ig._get_human_offense_play_compact(
                game, game.state, False, easy_helper=FakeHelper()
            )

        text = out.getvalue()
        assert text.count("No Huddle ON") == 1
        assert text.count("COACH ASSIST (Play Suggestions)") == 1
        assert text.count("Default=7/Medium Pass") == 2
        assert text.count(",Z") == 2
        assert result == (PlayType.MEDIUM_PASS, True, False, False, False, False)

    def test_no_huddle_toggle_preserves_explicit_recommended_play(self) -> None:
        game = self._game()
        calls = iter(["N", ""])
        with patch("sys.stdout", new_callable=StringIO) as out, patch(
            "builtins.input", lambda *_: next(calls)
        ):
            result = ig._get_human_offense_play_compact(
                game,
                game.state,
                False,
                easy_helper=object(),
                recommended_play="8",
            )

        text = out.getvalue()
        assert text.count("Default=8/Long Pass") == 2
        assert text.count(",Z") == 2
        assert result == (PlayType.LONG_PASS, True, False, False, False, False)

    def test_empty_helper_recommendation_falls_back_and_stays_stable(self) -> None:
        class EmptyHelper:
            @staticmethod
            def suggest_offense_plays(down, distance, count=3, **kwargs):
                return []

        game = self._game()
        calls = iter(["N", ""])
        with patch("sys.stdout", new_callable=StringIO) as out, patch(
            "builtins.input", lambda *_: next(calls)
        ), patch("paydirt.interactive_game.random.random", return_value=0.0):
            result = ig._get_human_offense_play_compact(
                game,
                game.state,
                False,
                easy_helper=EmptyHelper(),
                recommended_play="invalid",
            )

        text = out.getvalue()
        assert text.count("Default=3/End Run") == 2
        assert text.count(",Z") == 2
        assert result == (PlayType.END_RUN, True, False, False, False, False)

    def test_chart_key_map_matches_analyzer_play_names(self) -> None:
        from paydirt.ai_analysis import OffenseAnalyzer

        analyzed_plays = {
            name
            for name, category in OffenseAnalyzer.PLAY_TYPE_MAP.items()
            if category in ("run", "pass")
        }
        assert set(ig.OFFENSE_CHART_KEYS) == analyzed_plays


class TestCompactPuntPenaltyTrace:
    """Compact punt output shows the complete return-penalty resolution."""

    def test_punt_penalty_includes_return_reroll_and_enforcement(self) -> None:
        from paydirt.game_engine import PaydirtGameEngine

        home_chart = create_mock_chart("NO '83", "New Orleans Saints")
        away_chart = create_mock_chart("MIA '83", "Miami Dolphins")
        game = PaydirtGameEngine(home_chart, away_chart)
        result = PlayResult(
            result_type=ResultType.YARDS, yards=44, dice_roll=16,
            raw_result="44", punt_return_dice=28,
        )
        outcome = PlayOutcome(
            play_type=PlayType.PUNT, defense_type=DefenseType.STANDARD,
            result=result,
            description="Punt 44 yards. Penalty on return: OFF 15; return reroll 28 → 60 yards; enforced 15 yards",
        )
        ig.COMPACT_MODE = True

        with patch("sys.stdout", new_callable=StringIO) as captured:
            ig.display_play_result(
                game, outcome, PlayType.PUNT, DefenseType.STANDARD,
                home_chart, offense_was_home=True,
            )

        assert 'R:28→"60"' in captured.getvalue()
        assert "enforced 15 yards" in captured.getvalue()


class TestCompactInterceptionLocation:
    """Compact interception action lines use unambiguous team field positions."""

    @staticmethod
    def _interception_outcome(
        int_spot: int,
        return_yards: int = 0,
        touchdown: bool = False,
    ) -> PlayOutcome:
        from paydirt.play_events import EventType, PlayEvent, PlayTransaction

        result = PlayResult(
            result_type=ResultType.INTERCEPTION,
            yards=5,
            dice_roll=13,
            raw_result="INT 5",
            defense_dice="R1+G0=1",
            defense_modifier="1",
            int_spot=int_spot,
            int_return_yards=return_yards,
            int_return_dice=15,
            description="INTERCEPTION!",
        )
        txn = PlayTransaction(
            is_complete=True,
            turnover=True,
            touchdown=touchdown,
            yards_gained=0,
        )
        txn.add_event(PlayEvent(
            event_type=EventType.INTERCEPTION,
            description="INTERCEPTED",
            spot=int_spot,
            possession_change=True,
        ))
        txn.add_event(PlayEvent(
            event_type=EventType.INT_RETURN,
            description="Return",
            dice_roll=15,
            dice_desc="15",
            chart_result=str(return_yards),
            yards=return_yards,
        ))
        return PlayOutcome(
            play_type=PlayType.MEDIUM_PASS,
            defense_type=DefenseType.STANDARD,
            result=result,
            yards_gained=0,
            turnover=True,
            touchdown=touchdown,
            description="INTERCEPTION!",
            transaction=txn,
        )

    @pytest.mark.parametrize("human_offense_home", [True, False])
    def test_action_line_names_team_for_interception_in_defense_territory(
        self, human_offense_home: bool,
    ) -> None:
        from tests.game_fixtures import make_sample_game

        game = make_sample_game()
        home_chart = game.state.home_chart
        away_chart = game.state.away_chart
        if human_offense_home:
            defense_team = away_chart.peripheral.short_name
        else:
            defense_team = home_chart.peripheral.short_name
        game.state.is_home_possession = not human_offense_home
        game.state.ball_position = 14
        game.state.quarter = 4
        game.state.time_remaining = 196.0
        game.state.down = 1
        game.state.yards_to_go = 10
        state_before = (
            game.state.is_home_possession,
            game.state.ball_position,
            game.state.quarter,
            game.state.time_remaining,
            game.state.down,
            game.state.yards_to_go,
        )
        human_chart = home_chart if human_offense_home else away_chart
        ig.COMPACT_MODE = True

        with patch("sys.stdout", new_callable=StringIO) as captured:
            ig.display_play_result(
                game,
                self._interception_outcome(int_spot=14),
                PlayType.MEDIUM_PASS,
                DefenseType.STANDARD,
                human_chart,
                offense_was_home=human_offense_home,
            )
        output = captured.getvalue()

        assert f"Intercepted at the {defense_team} 14, tackled immediately" in output
        assert "Intercepted at the own 14" not in output
        assert 'INT@14 | R:15→"0"' in output
        assert "★ TURNOVER!" in output
        assert game.state.field_position_str() == f"{defense_team} 14"
        assert (
            game.state.is_home_possession,
            game.state.ball_position,
            game.state.quarter,
            game.state.time_remaining,
            game.state.down,
            game.state.yards_to_go,
        ) == state_before

    @pytest.mark.parametrize(
        (
            "int_spot",
            "return_yards",
            "touchdown",
            "expected_action",
            "expected_ball_position",
            "expected_trace",
        ),
        [
            pytest.param(
                70,
                0,
                False,
                "Intercepted at the {offense} 30, tackled immediately",
                70,
                'INT@70 | R:15→"0"',
                id="offense-territory",
            ),
            pytest.param(
                14,
                10,
                False,
                "Intercepted at the {defense} 14, returned 10 yards to the {defense} 24",
                24,
                'INT@14 | R:15→"10"',
                id="positive-return",
            ),
            pytest.param(
                14,
                -2,
                False,
                "Intercepted at the {defense} 14, tackled 2 yards behind the catch",
                12,
                'INT@14 | R:15→"-2"',
                id="negative-return",
            ),
            pytest.param(
                14,
                0,
                False,
                "Intercepted at the {defense} 14, tackled immediately",
                14,
                'INT@14 | R:15→"0"',
                id="immediate-tackle",
            ),
            pytest.param(
                14,
                86,
                True,
                "Intercepted at the {defense} 14, returned 86 yards to the end zone",
                97,
                'INT@14 | R:15→"86"',
                id="return-touchdown",
            ),
        ],
    )
    def test_action_line_return_branches_keep_team_context(
        self,
        int_spot: int,
        return_yards: int,
        touchdown: bool,
        expected_action: str,
        expected_ball_position: int,
        expected_trace: str,
    ) -> None:
        from tests.game_fixtures import make_sample_game

        game = make_sample_game()
        home_chart = game.state.home_chart
        away_chart = game.state.away_chart
        offense_team = home_chart.peripheral.short_name
        defense_team = away_chart.peripheral.short_name
        game.state.is_home_possession = False
        game.state.ball_position = expected_ball_position
        game.state.quarter = 4
        game.state.time_remaining = 120.0
        game.state.down = 1
        game.state.yards_to_go = 10
        ig.COMPACT_MODE = True

        with patch("sys.stdout", new_callable=StringIO) as captured:
            ig.display_play_result(
                game,
                self._interception_outcome(int_spot, return_yards, touchdown),
                PlayType.MEDIUM_PASS,
                DefenseType.STANDARD,
                home_chart,
                offense_was_home=True,
            )
        output = captured.getvalue()

        action = expected_action.format(offense=offense_team, defense=defense_team)
        assert action in output
        assert "Intercepted at the own" not in output
        assert expected_trace in output
        assert game.state.ball_position == expected_ball_position
        assert game.state.time_remaining == 120.0
        if touchdown:
            assert "★ PICK SIX!" in output
        else:
            assert "★ TURNOVER!" in output
