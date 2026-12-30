"""Synthetic tests for the shared bounded team-tendency policy."""
from __future__ import annotations

from math import exp

import pytest

from paydirt import tendency_policy
from paydirt.computer_ai import ComputerAI
from paydirt.play_resolver import PlayType
from paydirt.team_tendencies import DefenseTendencies, OffenseTendencies, TeamTendencies
from paydirt.tendency_policy import (
    TendencyPolicy,
    is_pressure_situation,
    observed_defense_weights,
    recommend_defense,
    situational_defense_default,
    situational_defense_weights,
)


def make_profile(
    *,
    offense_identity: str = "balanced",
    defense_identity: str = "balanced",
    run_bias: float = 0.0,
    blitz_bias: float = 0.0,
) -> TeamTendencies:
    return TeamTendencies(
        season=2026,
        team="Synthetic",
        offense=OffenseTendencies(run_bias=run_bias),
        defense=DefenseTendencies(blitz_bias=blitz_bias),
        offense_identity=offense_identity,
        defense_identity=defense_identity,
        is_neutral=False,
    )


def test_neutral_policy_keeps_unit_factors_and_no_shift() -> None:
    policy = TendencyPolicy.from_profile(None)

    assert policy.run_bias == 0.0
    assert policy.blitz_bias == 0.0
    assert policy.run_shift() == 0.0
    assert policy.run_weight_factor() == 1.0
    assert policy.blitz_weight_factor() == 1.0


def test_policy_from_profile_uses_one_bounded_scale_for_cpu_and_coach() -> None:
    profile = make_profile(
        offense_identity="run_first",
        defense_identity="coverage_first",
        run_bias=0.8,
        blitz_bias=-0.7,
    )
    policy = TendencyPolicy.from_profile(profile)

    assert policy.run_bias == pytest.approx(0.8)
    assert policy.blitz_bias == pytest.approx(-0.7)
    assert policy.offense_identity == "run_first"
    assert policy.defense_identity == "coverage_first"
    assert policy.run_shift() == pytest.approx(0.8 * tendency_policy.EARLY_DOWN_RUN_TILT)
    assert policy.run_weight_factor() == pytest.approx(exp(0.8 * tendency_policy.RUN_WEIGHT_SCALE))
    assert policy.blitz_weight_factor() == pytest.approx(
        2.0 ** (-0.7 * tendency_policy.BLITZ_WEIGHT_SCALE)
    )


def test_run_pass_weights_skips_lists_without_both_categories() -> None:
    policy = TendencyPolicy(run_bias=0.5)

    assert policy.run_pass_weights(
        [PlayType.LINE_PLUNGE, PlayType.DRAW], shift=0.15
    ) is None
    assert policy.run_pass_weights(
        [PlayType.SHORT_PASS, PlayType.MEDIUM_PASS], shift=-0.15
    ) is None


def test_cpu_class_constants_alias_the_shared_policy_values() -> None:
    assert ComputerAI.TENDENCY_RUN_TILT == tendency_policy.EARLY_DOWN_RUN_TILT
    assert ComputerAI.STRATEGY_TENDENCY_SCALE == tendency_policy.RUN_WEIGHT_SCALE
    assert ComputerAI.HURRY_TENDENCY_SCALE == tendency_policy.HURRY_UP_RUN_TILT
    assert ComputerAI.DEFENSE_BLITZ_SCALE == tendency_policy.BLITZ_WEIGHT_SCALE
    assert ComputerAI.HARD_DEFENSE_BLITZ_PRIOR == tendency_policy.HARD_BLITZ_PRIOR


@pytest.mark.parametrize(
    ("down", "distance", "expected"),
    [
        (1, 10, "A"),
        (1, 2, "B"),
        (2, 8, "D"),
        (2, 18, "D"),
        (3, 7, "D"),
        (3, 8, "E"),
        (3, 10, "E"),
        (4, 8, "E"),
        (3, 1, "B"),
    ],
)
def test_situational_defense_default_is_conservative_and_obvious(
    down: int, distance: int, expected: str
) -> None:
    assert situational_defense_default(down, distance) == expected


@pytest.mark.parametrize(
    ("down", "distance", "expected"),
    [(1, 10, "A"), (3, 1, "B"), (2, 8, "D"), (3, 10, "E")],
)
def test_situational_defense_weights_keep_the_default_on_top(
    down: int, distance: int, expected: str
) -> None:
    weights = situational_defense_weights(down, distance)

    assert max(weights, key=weights.get) == expected
    assert len(weights) > 1


@pytest.mark.parametrize(
    ("down", "distance", "pass_share", "expected"),
    [
        (1, 10, 0.50, "A"),
        (1, 10, 0.70, "D"),
        (1, 10, 0.20, "A"),
        (2, 8, 0.50, "D"),
        (2, 8, 0.20, "A"),
        (3, 10, 0.50, "E"),
        (3, 10, 0.20, "A"),
        (3, 1, 0.90, "B"),
    ],
)
def test_observed_defense_weights_use_conservative_situational_bands(
    down: int, distance: int, pass_share: float, expected: str
) -> None:
    weights = observed_defense_weights(down, distance, pass_share)

    assert max(weights, key=weights.get) == expected


@pytest.mark.parametrize(
    ("down", "distance", "expected"),
    [
        (1, 10, False),
        (2, 8, False),
        (2, 18, True),
        (3, 5, False),
        (3, 6, True),
        (4, 10, True),
    ],
)
def test_pressure_situation_requires_real_passing_distance(
    down: int, distance: int, expected: bool
) -> None:
    assert is_pressure_situation(down, distance) is expected


def test_recommend_defense_keeps_standard_on_neutral_early_down() -> None:
    run_first = make_profile(offense_identity="run_first", run_bias=0.8)

    assert recommend_defense(
        1, 10, opponent_tendencies=run_first, observed_pass_share=0.2, observed_count=10
    ) == "A"
    assert recommend_defense(
        1, 10, opponent_tendencies=run_first, observed_pass_share=None, observed_count=0
    ) == "A"


def test_recommend_defense_uses_pass_identity_or_strong_observed_pass_share() -> None:
    pass_first = make_profile(offense_identity="pass_first", run_bias=-0.8)
    run_first = make_profile(offense_identity="run_first", run_bias=0.8)

    assert recommend_defense(1, 10, opponent_tendencies=pass_first) == "D"
    assert recommend_defense(
        1, 10, opponent_tendencies=pass_first, observed_pass_share=0.5, observed_count=8
    ) == "A"
    assert recommend_defense(
        1, 10, opponent_tendencies=run_first, observed_pass_share=0.7, observed_count=8
    ) == "D"


def test_recommend_defense_keeps_balanced_observed_mix_standard() -> None:
    pass_first = make_profile(offense_identity="pass_first", run_bias=-0.8)
    run_first = make_profile(offense_identity="run_first", run_bias=0.8)

    assert recommend_defense(
        1,
        10,
        opponent_tendencies=pass_first,
        observed_pass_share=0.5,
        observed_count=8,
    ) == "A"
    assert recommend_defense(
        1,
        10,
        opponent_tendencies=run_first,
        observed_pass_share=0.5,
        observed_count=8,
    ) == "A"
    assert recommend_defense(
        1, 10, observed_pass_share=0.5, observed_count=8
    ) == "A"


def test_recommend_defense_only_blitzes_when_identity_and_situation_agree() -> None:
    blitz_heavy = make_profile(defense_identity="blitz_heavy", blitz_bias=0.8)
    coverage_first = make_profile(defense_identity="coverage_first", blitz_bias=-0.8)

    assert recommend_defense(1, 10, own_tendencies=blitz_heavy) == "A"
    assert recommend_defense(3, 10, own_tendencies=blitz_heavy) == "F"
    assert recommend_defense(2, 18, own_tendencies=blitz_heavy) == "F"
    assert recommend_defense(3, 1, own_tendencies=blitz_heavy) == "B"
    assert recommend_defense(3, 10, own_tendencies=coverage_first) == "E"


def test_recommend_defense_uses_observed_share_for_unprofiled_opponent() -> None:
    assert recommend_defense(
        1, 10, observed_pass_share=1.0, observed_count=4
    ) == "D"
    assert recommend_defense(
        1, 10, observed_pass_share=0.5, observed_count=4
    ) == "A"


@pytest.mark.parametrize(
    ("pass_share", "expected"),
    [(0.75, "D"), (0.50, "A"), (0.25, "A")],
)
def test_recommend_defense_uses_observed_share_bands(
    pass_share: float, expected: str
) -> None:
    assert recommend_defense(
        1,
        10,
        observed_pass_share=pass_share,
        observed_count=4,
    ) == expected


def test_recommend_defense_bands_the_whole_percent_shown() -> None:
    assert recommend_defense(
        1, 10, observed_pass_share=29 / 48, observed_count=48
    ) == "A"
    assert recommend_defense(
        1, 10, observed_pass_share=30 / 48, observed_count=48
    ) == "D"
