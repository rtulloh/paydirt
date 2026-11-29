"""A fumble rewritten by an end-zone rule must keep its resolving roll.

A priority-chart QT result rolls the quarterback's own column. When that roll
fumbles and the recovery rule rewrites the headline (safety, touchback, end-zone
touchdown), the play log kept only the rewritten text, so the visible dice no
longer explained the result: a 26 on screen with the resolving 23 nowhere.
"""

from __future__ import annotations

from unittest.mock import patch

import pytest

from paydirt import play_resolver
from paydirt.play_resolver import DefenseType, PlayType
from tests.game_fixtures import make_sample_game


def _run_qt_fumble(ball_position: int, qt_cell: str, recovery_roll: int):
    """Drive real resolution: offense 18 -> QT, QT 23 -> fumble, then recover."""
    game = make_sample_game()
    state = game.state
    state.ball_position, state.down, state.yards_to_go = ball_position, 1, 10
    offense, defense = state.possession_team, state.defense_team
    offense.offense.qb_time[23] = qt_cell
    key = (DefenseType.STANDARD.value, 2)
    defense.defense.modifiers[key] = dict(defense.defense.modifiers.get(key, {}))
    defense.defense.modifiers[key][7] = "QT"

    rolls = iter([
        (18, "B1+W3+W2=18"),
        (23, "B2+W3=23"),
        (recovery_roll, f"B3+W5={recovery_roll}"),
    ])
    with (
        patch.object(play_resolver, "roll_chart_dice", lambda: next(rolls)),
        # The engine imported this name directly, so patching only the resolver
        # leaves the recovery roll on the real RNG and makes the scenario flaky.
        patch("paydirt.game_engine.roll_chart_dice", lambda: next(rolls)),
        patch.object(play_resolver, "roll_defense_dice", lambda: (2, 0, 2)),
        patch("paydirt.game_engine.random.uniform", return_value=20),
    ):
        return game.run_play(PlayType.MEDIUM_PASS, DefenseType.STANDARD)


@pytest.mark.parametrize(
    ("ball_position", "qt_cell", "recovery_roll", "expected"),
    [
        (16, "F-18", 18, "SAFETY"),
        (16, "F-18", 2, "TOUCHDOWN"),
        (104, "F+6", 18, "TOUCHDOWN"),
    ],
    ids=["safety", "defense-end-zone-touchdown", "offense-end-zone-touchdown"],
)
def test_end_zone_fumble_keeps_the_qt_roll_in_the_play_log(
    ball_position: int, qt_cell: str, recovery_roll: int, expected: str
) -> None:
    """The rewritten headline and the resolving QT roll must both be visible."""
    outcome = _run_qt_fumble(ball_position, qt_cell, recovery_roll)

    assert expected in outcome.result.description.upper()
    assert outcome.result.qb_scramble_dice == 23
    assert "QT roll: 23" in outcome.result.description, (
        f"the resolving QT roll must stay visible, got {outcome.result.description!r}"
    )
