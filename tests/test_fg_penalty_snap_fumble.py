"""Accepted field-goal snap fumbles after a penalty keep fumble accounting."""

from unittest.mock import patch

import pytest

from paydirt.game_engine import PaydirtGameEngine, PlayOutcome
from paydirt.play_resolver import DefenseType, PlayType
from tests.game_fixtures import make_sample_game


@pytest.fixture(params=[True, False], ids=["home-kicking", "away-kicking"])
def game(request: pytest.FixtureRequest) -> PaydirtGameEngine:
    engine = make_sample_game("Thunderhawks", "Ironclads")
    for chart in (engine.state.home_chart, engine.state.away_chart):
        chart.special_teams.field_goal.update({22: "DEF 5", 21: "F - 7"})
    engine.state.is_home_possession = request.param
    engine.state.home_score = engine.state.away_score = 7
    engine.state.quarter = 4
    engine.state.time_remaining = 300
    engine.state.ball_position = 88
    engine.state.down = 4
    engine.state.yards_to_go = 4
    return engine


def pending_kick(game: PaydirtGameEngine, fumble_cell: str = "F - 7") -> PlayOutcome:
    game.state.possession_team.special_teams.field_goal[21] = fumble_cell
    with patch("paydirt.play_resolver.roll_chart_dice", side_effect=[
        (22, "B2+W1+W1=22"), (21, "B2+W0+W1=21"),
    ]):
        outcome = game.run_play_with_penalty_procedure(PlayType.FIELD_GOAL, DefenseType.STANDARD)
    assert outcome.pending_penalty_decision
    assert outcome.result.raw_result == fumble_cell
    return outcome


@pytest.mark.parametrize(
    ("cell", "expected_defense_spot"),
    [("F - 7", 26), ("F + 3", 16)],
)
def test_accepted_snap_fumble_records_turnover_and_adjusted_spot(
    game: PaydirtGameEngine, cell: str, expected_defense_spot: int,
) -> None:
    kicking_team = game.state.possession_team
    kicking_stats = game.state.offense_stats
    defense_stats = game.state.defense_stats
    outcome = pending_kick(game, cell)

    result = game.apply_fg_penalty_decision(outcome, accept_play=True)

    assert result is outcome
    assert game.state.possession_team is not kicking_team
    assert game.state.ball_position == expected_defense_spot
    assert (game.state.down, game.state.yards_to_go) == (1, 10)
    assert result.turnover is True
    assert result.result.turnover is True
    assert result.result.fumble_recovered is False
    assert result.result.fumble_resolved is True
    assert result.field_goal_made is False
    assert not result.penalty_applied
    assert kicking_stats.fumbles_lost == 1
    assert kicking_stats.turnovers == 1
    assert defense_stats.fumbles_lost == 0
    assert defense_stats.turnovers == 0
    assert game.state.field_position_str() in result.description
    assert game.play_log[-1] is result

    replay = game.apply_fg_penalty_decision(result, accept_play=True)
    assert replay is result
    assert kicking_stats.fumbles_lost == 1
    assert kicking_stats.turnovers == 1
    assert game.state.ball_position == expected_defense_spot


@pytest.mark.parametrize(
    ("position", "cell", "expected_position", "expected_fumble_spot"),
    [
        (95, "F + 17", 1, 99),
        (12, "F - 60", 99, 1),
    ],
)
def test_accepted_snap_fumble_spot_stays_on_field(
    game: PaydirtGameEngine, position: int, cell: str,
    expected_position: int, expected_fumble_spot: int,
) -> None:
    game.state.ball_position = position
    was_home = game.state.is_home_possession
    outcome = pending_kick(game, cell)

    result = game.apply_fg_penalty_decision(outcome, accept_play=True)

    assert game.state.is_home_possession is not was_home
    assert game.state.ball_position == expected_position
    assert (game.state.down, game.state.yards_to_go) == (1, 10)
    assert result.turnover is True
    assert result.result.turnover is True
    assert result.result.fumble_spot == expected_fumble_spot


def test_accepted_penalty_discards_provisional_snap_fumble(game: PaydirtGameEngine) -> None:
    possession = game.state.possession_team
    kicking_stats = game.state.offense_stats
    defense_stats = game.state.defense_stats
    outcome = pending_kick(game, "F - 7")

    result = game.apply_fg_penalty_decision(outcome, accept_play=False)

    assert game.state.possession_team is possession
    assert game.state.ball_position == 93
    assert (game.state.down, game.state.yards_to_go) == (1, 7)
    assert result.penalty_applied is True
    assert result.turnover is False
    assert result.result.fumble_recovered is False
    assert result.result.fumble_resolved is False
    assert kicking_stats.fumbles_lost == 0
    assert kicking_stats.turnovers == 0
    assert defense_stats.fumbles_lost == 0
    assert defense_stats.turnovers == 0
    assert len(game.play_log) == 1
