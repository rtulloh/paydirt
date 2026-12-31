"""AI-040: end-of-half fourth down must not punt from the opponent's 20.

The play-test report showed a 1983 Buccaneers offense punting on 4th and 2
from the Cardinals' 20 with thirteen seconds left in the second half. The
touchback returned the ball to the exact spot it already occupied, so the punt
could only forfeit a scoring chance. Inside the opponent's 20 a punt cannot
improve field position beyond what a made or missed kick already provides.

Fixtures use the public 2026 sample teams and replace only the special-teams
field-goal column, so the decision math is deterministic.
"""

import random

import pytest

from paydirt.chart_loader import SpecialTeamsChart
from paydirt.computer_ai import ComputerAI
from paydirt.play_resolver import CHART_PLAY_TYPES, PlayType, field_goal_make_probability
from tests.game_fixtures import make_sample_game


def _weak_kicker(game) -> None:
    """Install a chart whose only field goals clear 33 chart yards.

    Rows 35-39 make up 22.2% of the dice weight, so a 20-yard attempt reads
    below ``FG_KICK_PROBABILITY`` but above ``FG_LAST_SECONDS_PROBABILITY``.
    """
    chart = SpecialTeamsChart(field_goal={roll: "35" for roll in range(35, 40)})
    game.state.possession_team.special_teams = chart


def _situation(
    *, quarter: int, seconds: float, lead: int, down: int = 4,
    distance: int = 2, ball_position: int = 80,
) -> tuple:
    """Build the reported fourth-down state with the offense holding the ball."""
    game = make_sample_game()
    game.state.is_home_possession = True
    game.state.quarter = quarter
    game.state.time_remaining = seconds / 60
    game.state.down = down
    game.state.yards_to_go = distance
    game.state.ball_position = ball_position
    game.state.home_score, game.state.away_score = 14 + lead, 14
    game.state.home_timeouts = 0
    _weak_kicker(game)
    ai = ComputerAI(aggression=0.5)
    return game, ai


def _call(game, ai) -> PlayType:
    """Select once under a fixed decision seed."""
    random.seed(0)
    return ai.select_offense_with_clock_management(game)[0]


def test_weak_kicker_reads_below_the_ordinary_kick_band():
    """Guard the fixture: this is a marginal, not automatic, kick."""
    game, _ = _situation(quarter=2, seconds=13, lead=3)
    probability = field_goal_make_probability(
        game.state.possession_team.special_teams, 20
    )
    assert probability == pytest.approx(48 / 216)
    assert 0.15 <= probability < 0.35


@pytest.mark.parametrize("quarter", [2, 4])
def test_end_of_half_does_not_punt_inside_the_opponent_twenty(quarter):
    """The reported 0:13 punt must become a field-goal attempt."""
    game, ai = _situation(quarter=quarter, seconds=13, lead=3)
    assert _call(game, ai) == PlayType.FIELD_GOAL


@pytest.mark.parametrize("seconds", [11, 13, 15])
def test_end_of_half_kick_window_covers_one_kick_plus_a_snap(seconds):
    """A kick needs a snap plus 5-10 seconds; the window must allow it."""
    game, ai = _situation(quarter=2, seconds=seconds, lead=3)
    assert _call(game, ai) == PlayType.FIELD_GOAL


@pytest.mark.parametrize("difficulty", ["easy", "medium", "hard"])
def test_every_difficulty_kicks_at_the_end_of_the_half(difficulty):
    """Difficulty precision must not override an end-of-half kick."""
    from paydirt.computer_ai import create_computer_ai

    game = make_sample_game()
    game.state.is_home_possession = True
    game.state.quarter = 2
    game.state.time_remaining = 13 / 60
    game.state.down, game.state.yards_to_go = 4, 2
    game.state.ball_position = 80
    game.state.home_score, game.state.away_score = 17, 14
    _weak_kicker(game)
    ai = create_computer_ai(difficulty, game, cpu_is_home=True)
    random.seed(0)
    assert ai.select_offense_with_clock_management(game)[0] == PlayType.FIELD_GOAL


def test_no_punt_when_the_chart_cannot_make_the_kick():
    """With no credible kick, a touchdown attempt replaces the punt."""
    game, ai = _situation(quarter=2, seconds=13, lead=3)
    game.state.possession_team.special_teams = SpecialTeamsChart(field_goal={})
    play = _call(game, ai)
    assert play not in (PlayType.PUNT, PlayType.FIELD_GOAL)


def test_touchdown_requirement_still_declines_the_kick():
    """A team needing a touchdown must still attempt one."""
    game, ai = _situation(quarter=4, seconds=13, lead=-8)
    assert _call(game, ai) not in (PlayType.PUNT, PlayType.FIELD_GOAL)


def test_ordinary_punting_is_preserved():
    """Away from the end of the half and the red zone, punting stays valid."""
    game, ai = _situation(quarter=1, seconds=480, lead=3, ball_position=35)
    assert _call(game, ai) == PlayType.PUNT


@pytest.mark.parametrize("opponent_yard_line", [25, 28, 30])
def test_end_of_half_does_not_punt_inside_the_opponent_thirty(opponent_yard_line):
    """A punt from the opponent's 20-30 cannot buy usable field position."""
    game, ai = _situation(
        quarter=2, seconds=13, lead=3,
        ball_position=100 - opponent_yard_line,
    )
    assert _call(game, ai) == PlayType.FIELD_GOAL


def test_q2_forty_nine_seconds_does_not_punt_from_the_opponent_twenty_four():
    """AI-040 play-test: Q2 0:49, 4th & 13 at the opponent's 24 must not punt.

    Forty-nine seconds leaves room for a snap and a kick, so the old
    fifteen-second special case did not cover this state and it fell through to
    ordinary fourth-down punting.
    """
    game, ai = _situation(
        quarter=2, seconds=49, lead=-21,
        distance=13, ball_position=76,
    )
    assert _call(game, ai) == PlayType.FIELD_GOAL


def test_q4_forty_nine_seconds_does_not_punt_from_the_opponent_twenty_four():
    """The same dominated punt exists in Q4 with the score tied."""
    game, ai = _situation(
        quarter=4, seconds=49, lead=0,
        distance=13, ball_position=76,
    )
    assert _call(game, ai) == PlayType.FIELD_GOAL


def test_q4_trailing_by_seven_converts_instead_of_punting():
    """Needing a touchdown, the offense goes for it rather than punting."""
    game, ai = _situation(
        quarter=4, seconds=49, lead=-7,
        distance=13, ball_position=76,
    )
    assert _call(game, ai) not in (PlayType.PUNT, PlayType.FIELD_GOAL)


def test_q2_forty_nine_seconds_goes_for_it_when_the_chart_cannot_kick():
    """With no credible kick the same state converts instead of punting."""
    game, ai = _situation(
        quarter=2, seconds=49, lead=-21,
        distance=13, ball_position=76,
    )
    game.state.possession_team.special_teams = SpecialTeamsChart(field_goal={})
    play = _call(game, ai)
    assert play not in (PlayType.PUNT, PlayType.FIELD_GOAL)
    assert play in CHART_PLAY_TYPES


def test_no_punt_zone_needs_fourth_down():
    """Inside a minute but before fourth down the offense keeps its normal call."""
    game, ai = _situation(
        quarter=2, seconds=49, lead=-21,
        down=1, distance=13, ball_position=76,
    )
    assert _call(game, ai) not in (PlayType.PUNT, PlayType.FIELD_GOAL)


def test_q2_trailing_under_a_minute_does_not_punt_from_opponent_thirty_five():
    """#351 supersedes the old outside-30 control: a trailing Q2 punt is gone."""
    game, ai = _situation(
        quarter=2, seconds=49, lead=-21,
        distance=13, ball_position=100 - 35,
    )
    game.state.possession_team.special_teams = SpecialTeamsChart(
        field_goal={roll: "30" for roll in range(35, 40)}
    )
    play = _call(game, ai)
    assert play not in (PlayType.PUNT, PlayType.FIELD_GOAL)
    assert play in CHART_PLAY_TYPES


def test_punt_remains_available_outside_the_opponent_thirty():
    """Past the 30 the ordinary probability policy still governs a weak kicker.

    This chart cannot convert from 35 yards, so it clears neither the
    last-seconds gate nor the red-zone override and ordinary punting stands.
    """
    game, ai = _situation(
        quarter=2, seconds=13, lead=3,
        ball_position=100 - 35,
    )
    game.state.possession_team.special_teams = SpecialTeamsChart(
        field_goal={roll: "30" for roll in range(35, 40)}
    )
    assert _call(game, ai) == PlayType.PUNT


@pytest.mark.parametrize("difficulty", ["easy", "medium", "hard"])
def test_trailing_cpu_does_not_punt_from_opponent_forty_four_in_final_minute(difficulty):
    """#351: trailing by one score, the CPU must not punt the half away."""
    from paydirt.computer_ai import create_computer_ai

    game, _ = _situation(
        quarter=2, seconds=40, lead=-4, distance=5, ball_position=100 - 44,
    )
    ai = create_computer_ai(difficulty, game, cpu_is_home=True)
    play = _call(game, ai)
    assert play not in (PlayType.PUNT, PlayType.FIELD_GOAL)
    assert play in CHART_PLAY_TYPES


def test_trailing_cpu_kicks_chart_makeable_field_goal_from_opponent_forty_four():
    """A chart-supported end-of-half kick remains the alternative to punting."""
    game, ai = _situation(
        quarter=2, seconds=40, lead=-4, distance=5, ball_position=100 - 44,
    )
    game.state.possession_team.special_teams = SpecialTeamsChart(
        field_goal={roll: "44" for roll in range(35, 40)}
    )
    assert _call(game, ai) == PlayType.FIELD_GOAL


def test_leading_cpu_may_still_punt_from_opponent_forty_four_in_final_minute():
    """Protecting a lead keeps the ordinary punt available."""
    game, ai = _situation(
        quarter=2, seconds=40, lead=4, distance=5, ball_position=100 - 44,
    )
    assert _call(game, ai) == PlayType.PUNT


def test_trailing_cpu_still_punts_from_opponent_forty_four_over_a_minute():
    """Outside the final-minute window, ordinary fourth-down punting remains."""
    game, ai = _situation(
        quarter=2, seconds=61, lead=-4, distance=5, ball_position=100 - 44,
    )
    assert _call(game, ai) == PlayType.PUNT
