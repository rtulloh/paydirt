"""Q2 offensive timeouts share the season-configured lead cutoff."""

from pathlib import Path

import pytest

from paydirt.computer_ai import create_computer_ai
from paydirt.season_rules import _era_ai_behavior, load_ai_behavior
from tests.test_ai_offense_variety import synthetic_ai


def q2_state(
    cutoff: int,
    score_diff: int,
    *,
    home_cpu: bool = True,
    quarter: int = 2,
    minutes: float = 0.75,
):
    game, ai = synthetic_ai(home=home_cpu)
    ai.ai_behavior.two_minute_drill.skip_when_leading_by = cutoff
    game.state.quarter = quarter
    game.state.time_remaining = minutes
    game.state.is_home_possession = home_cpu
    game.state.home_score = 28 + score_diff if home_cpu else 28
    game.state.away_score = 28 if home_cpu else 28 + score_diff
    game.state.home_timeouts = 3
    game.state.away_timeouts = 3
    return game, ai


@pytest.mark.parametrize("home_cpu", [False, True])
@pytest.mark.parametrize(
    ("cutoff", "score_diff", "expected"),
    [
        (7, -21, True),
        (7, 0, True),
        (7, 6, True),
        (7, 7, False),
        (7, 13, False),
        (10, 9, True),
        (10, 10, False),
        (14, 13, True),
        (14, 14, False),
        (21, 17, True),
        (21, 21, False),
    ],
)
def test_q2_timeout_uses_configured_lead_cutoff(
    home_cpu: bool, cutoff: int, score_diff: int, expected: bool,
) -> None:
    game, ai = q2_state(cutoff, score_diff, home_cpu=home_cpu)

    assert ai.should_call_timeout_on_offense(game) is expected


@pytest.mark.parametrize("cutoff", [7, 10, 14])
@pytest.mark.parametrize("score_diff", [-7, 0, 6, 7, 10, 13, 14])
def test_q2_timeout_matches_hurry_up_gate(cutoff: int, score_diff: int) -> None:
    game, ai = q2_state(cutoff, score_diff)
    expected = score_diff < cutoff

    assert ai.should_call_timeout_on_offense(game) is expected
    assert ai._is_two_minute_drill(game, 0.75, 2, score_diff) is expected
    assert ai._needs_hurry_up(game, 0.75, 2, score_diff) is expected


@pytest.mark.parametrize(
    ("score_diff", "expected"),
    [(-7, True), (0, True), (13, False), (14, False)],
)
def test_q4_timeout_is_not_controlled_by_q2_lead_cutoff(
    score_diff: int, expected: bool,
) -> None:
    """Q4 tied/trailing clock urgency is independent of the Q2 lead cutoff."""
    game, ai = q2_state(7, score_diff, quarter=4, minutes=1.5)

    assert ai.should_call_timeout_on_offense(game) is expected


@pytest.mark.parametrize("year", [1960, 1990, 2005, 2050])
def test_era_q2_lead_cutoff_defaults_to_two_scores(year: int) -> None:
    assert _era_ai_behavior(year).two_minute_drill.skip_when_leading_by == 14


def test_season_ai_behavior_override_controls_q2_timeout(tmp_path: Path) -> None:
    (tmp_path / "ai_behavior.yaml").write_text(
        "two_minute_drill:\n  skip_when_leading_by: 10\n",
        encoding="utf-8",
    )
    behavior = load_ai_behavior(tmp_path, 2050)
    game, _ = synthetic_ai(home=True)
    game.season_rules.ai_behavior = behavior
    game.state.quarter = 2
    game.state.time_remaining = 0.75
    game.state.is_home_possession = True
    game.state.home_score, game.state.away_score = 41, 28
    game.state.home_timeouts = 3
    ai = create_computer_ai("hard", game, cpu_is_home=True)

    assert ai.should_call_timeout_on_offense(game) is False
