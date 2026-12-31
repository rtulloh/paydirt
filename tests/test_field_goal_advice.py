"""Unit regressions for shared chart-backed field-goal advice."""

from types import SimpleNamespace

import pytest

from paydirt.field_goal_advice import (
    field_goal_chart_reach,
    field_goal_in_range,
    get_field_goal_advice,
    show_field_goal_percentage,
)


class _AdviceEngine:
    def __init__(self, ball_position: int, field_goal, probability) -> None:
        self.state = SimpleNamespace(
            ball_position=ball_position,
            possession_team=SimpleNamespace(
                special_teams=SimpleNamespace(field_goal=field_goal)
            ),
        )
        self._probability = probability

    def field_goal_make_probability(self, distance_to_goal: int):
        if callable(self._probability):
            return self._probability(distance_to_goal)
        return self._probability


def test_unreadable_field_goal_chart_is_treated_as_in_range() -> None:
    special_teams = SimpleNamespace(field_goal=["not", "a", "mapping"])

    assert field_goal_chart_reach(special_teams) == 0
    assert field_goal_in_range(_AdviceEngine(30, ["not", "a", "mapping"], None)) is True


@pytest.mark.parametrize(
    ("ball_position", "expected_note"),
    [
        (85, "Good range"),
        (75, "Makeable"),
        (65, "Long - risky"),
        (60, "Very long - low %"),
    ],
)
def test_missing_probability_uses_legacy_range_notes(
    ball_position: int, expected_note: str
) -> None:
    engine = _AdviceEngine(ball_position, {10: "50"}, None)

    advice = get_field_goal_advice(engine, difficulty="easy", coach_assist="full")

    assert advice.offered is True
    assert advice.make_probability is None
    assert advice.make_percent is None
    assert advice.make_percent_label is None
    assert advice.recommended_play is None
    assert advice.warning is None
    assert advice.warning_message is None
    assert advice.warning_kind is None
    assert advice.show_percentage is False
    assert advice.range_note == expected_note


def test_sub_one_percent_probability_labels_as_under_one_percent() -> None:
    engine = _AdviceEngine(63, {10: "40"}, 0.006)

    advice = get_field_goal_advice(engine, difficulty="easy", coach_assist="full")

    assert advice.make_percent == 0
    assert advice.make_percent_label == "<1%"
    assert advice.warning_kind == "long_shot"
    assert "<1% chart make" in advice.warning_message
    assert advice.advice_label == "54 yd — <1% chart make"


def test_advice_serialization_and_label_respect_percentage_visibility() -> None:
    engine = _AdviceEngine(63, {10: "40"}, 0.37)

    advice = get_field_goal_advice(engine, difficulty="hard", coach_assist="hints")
    payload = advice.to_dict()

    assert advice.show_percentage is False
    assert advice.advice_label == "54 yd"
    assert payload["offered"] is True
    assert payload["statistical_distance"] == 54
    assert payload["distance_to_goal"] == 37
    assert payload["make_percent_label"] == "37%"
    assert payload["recommended_play"] == "F"
    assert payload["show_percentage"] is False
    assert payload["advice_label"] == "54 yd"
    assert payload["warning"] is None


@pytest.mark.parametrize(
    ("probability", "expected"),
    [(0.30, True), (0.80, False)],
)
def test_unknown_difficulty_uses_borderline_percentage_window(
    probability: float, expected: bool
) -> None:
    assert show_field_goal_percentage("legacy", "hints", probability) is expected
