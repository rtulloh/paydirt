'''Pending try displays belong to the touchdown's scoring quarter.'''

from unittest.mock import patch

import pytest

from paydirt.game_engine import PaydirtGameEngine
from paydirt.play_resolver import PlayType
from tests.game_fixtures import make_sample_game


def expiring_touchdown(quarter: int) -> PaydirtGameEngine:
    game = make_sample_game()
    state = game.state
    state.quarter = quarter
    state.time_remaining = 10 / 60
    state.two_minute_warning_called = True
    state.is_home_possession = True
    state.ball_position = 96
    state.down = 1
    state.yards_to_go = 4
    state.possession_team.special_teams.extra_point_no_good = []
    game._record_play_start()
    game._score_touchdown(PlayType.MEDIUM_PASS, 4, narrative='Synthetic touchdown')
    game._use_time(30)
    game.setup_for_pat()
    return game


@pytest.mark.parametrize('quarter, next_quarter', [(1, 2), (2, 3), (3, 4)])
def test_expiring_touchdown_keeps_pending_try_in_scoring_quarter(
    quarter: int, next_quarter: int,
) -> None:
    game = expiring_touchdown(quarter)
    assert game.state.quarter == next_quarter
    assert game.pending_post_score_action() == 'try'
    assert game.pending_try_quarter() == quarter


def test_pending_try_quarter_clears_after_the_try() -> None:
    game = expiring_touchdown(3)
    with patch('paydirt.game_engine.roll_chart_dice', return_value=(26, 'Try26')):
        success, _description = game.attempt_extra_point()
    assert success is True
    assert game.state.quarter == 4
    assert game.pending_post_score_action() != 'try'
    assert game.pending_try_quarter() is None


def test_pending_try_quarter_is_none_without_an_owed_try() -> None:
    game = make_sample_game()
    assert game.pending_try_quarter() is None


def test_pending_try_quarter_falls_back_to_recorded_action_quarter() -> None:
    game = make_sample_game()
    game._pending_post_score_action = 'try'
    game._last_play_start_quarter = 3
    assert game.pending_try_quarter() == 3
