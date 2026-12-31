"""Chart-backed field-goal advice shared by the CLI and web coach surfaces."""
from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from .utils import fg_distance

# A kick may be offered slightly beyond the chart's own reach. The board game
# lets a coach try a hope kick, and a player can read the chart and decide.
FIELD_GOAL_HOPE_YARDS = 5
# These are decision thresholds over the kicking team's chart probability.
FIELD_GOAL_RECOMMEND_PROBABILITY = 0.35
FIELD_GOAL_WARN_PROBABILITY = 0.15
FIELD_GOAL_BORDERLINE_LOW = 0.15
FIELD_GOAL_BORDERLINE_HIGH = 0.70


def _chart_percent(probability: float) -> int:
    percent = max(0.0, min(1.0, probability)) * 100.0
    if probability < FIELD_GOAL_WARN_PROBABILITY:
        return int(percent)
    return round(percent)


def _chart_percent_label(probability: float) -> str:
    percent = max(0.0, min(1.0, probability)) * 100.0
    if percent <= 0:
        return "0%"
    if percent < 1:
        return "<1%"
    return f"{_chart_percent(probability)}%"


def _warning_fields(
    probability: float | None,
) -> tuple[str | None, str | None, str | None]:
    if probability is None:
        return None, None, None
    probability = max(0.0, min(1.0, probability))
    if probability <= 0:
        message = "No chance on your chart (0% make) — this kick cannot succeed."
        return message, f"{message} Try anyway? (y/N)", "impossible"
    if probability < FIELD_GOAL_WARN_PROBABILITY:
        label = _chart_percent_label(probability)
        message = f"Long shot: only {label} chart make. Your chart barely supports this kick."
        return message, f"{message} Try anyway? (y/N)", "long_shot"
    return None, None, None


def _range_note(probability: float | None, statistical_distance: int) -> str:
    if probability is None:
        if statistical_distance <= 35:
            return "Good range"
        if statistical_distance <= 45:
            return "Makeable"
        if statistical_distance <= 55:
            return "Long - risky"
        return "Very long - low %"
    if probability >= FIELD_GOAL_BORDERLINE_HIGH:
        return "Good range"
    if probability >= FIELD_GOAL_RECOMMEND_PROBABILITY:
        return "Makeable"
    if probability >= FIELD_GOAL_WARN_PROBABILITY:
        return "Long - risky"
    return "Low percentage"


def field_goal_chart_reach(special_teams_chart: Any) -> int:
    """Return the largest yardage in a kicking chart's Field Goal column.

    Args:
        special_teams_chart: Chart carrying the ``field_goal`` mapping.

    Returns:
        Largest numeric chart value, or 0 when no rows are readable.
    """
    field_goal = getattr(special_teams_chart, "field_goal", None)
    if not isinstance(field_goal, Mapping):
        return 0
    reach = 0
    for cell in field_goal.values():
        try:
            reach = max(reach, int(str(cell).strip()))
        except (TypeError, ValueError):
            continue
    return reach


def field_goal_in_range(engine: Any) -> bool:
    """Whether the kicking team's chart allows offering a field goal here.

    Args:
        engine: Game engine whose possession team's chart is queried.

    Returns:
        True when the kick is inside the chart reach plus hope yards, or when
        the chart cannot be evaluated.
    """
    state = getattr(engine, "state", None)
    possession = getattr(state, "possession_team", None)
    reach = field_goal_chart_reach(getattr(possession, "special_teams", None))
    if reach <= 0:
        return True
    ball_position = int(getattr(state, "ball_position", 0))
    return 100 - ball_position <= reach + FIELD_GOAL_HOPE_YARDS


def show_field_goal_percentage(
    difficulty: str, coach_assist: str, probability: float | None
) -> bool:
    """Return whether the active coach surface should show the chart percentage.

    Args:
        difficulty: CPU difficulty (easy, medium, or hard).
        coach_assist: Active assist level (off, hints, or full).
        probability: Chart-weighted make probability, or None when unavailable.

    Returns:
        True when the percentage belongs in the prompt for this configuration.
    """
    mode = str(coach_assist or "off").strip().lower()
    if mode not in ("hints", "full") or probability is None:
        return False
    level = str(difficulty or "medium").strip().lower()
    if level == "easy":
        return True
    if level == "medium":
        return FIELD_GOAL_BORDERLINE_LOW <= probability <= FIELD_GOAL_BORDERLINE_HIGH
    if level == "hard":
        return mode == "full"
    return FIELD_GOAL_BORDERLINE_LOW <= probability <= FIELD_GOAL_BORDERLINE_HIGH


@dataclass(frozen=True)
class FieldGoalAdvice:
    """Chart lookup and coaching presentation for one field-goal situation."""

    offered: bool
    statistical_distance: int
    distance_to_goal: int
    make_probability: float | None
    make_percent: int | None
    make_percent_label: str | None
    recommended_play: str | None
    show_percentage: bool
    range_note: str
    warning: str | None
    warning_message: str | None
    warning_kind: str | None

    @property
    def advice_label(self) -> str:
        """Human-readable kick length, with percentage when coach mode shows it."""
        if self.show_percentage and self.make_percent_label:
            return (
                f"{self.statistical_distance} yd — "
                f"{self.make_percent_label} chart make"
            )
        return f"{self.statistical_distance} yd"

    def to_dict(self) -> dict[str, Any]:
        """Serialize the advice for the web game-state response."""
        return {
            "offered": self.offered,
            "statistical_distance": self.statistical_distance,
            "distance_to_goal": self.distance_to_goal,
            "make_probability": self.make_probability,
            "make_percent": self.make_percent,
            "make_percent_label": self.make_percent_label,
            "recommended_play": self.recommended_play,
            "show_percentage": self.show_percentage,
            "advice_label": self.advice_label,
            "range_note": self.range_note,
            "warning": self.warning,
            "warning_message": self.warning_message,
            "warning_kind": self.warning_kind,
        }


def get_field_goal_advice(
    engine: Any, *, difficulty: str = "medium", coach_assist: str = "off"
) -> FieldGoalAdvice:
    """Build chart-backed field-goal advice for the current spot.

    Args:
        engine: Game engine exposing the possession chart and make probability.
        difficulty: CPU difficulty controlling percentage visibility.
        coach_assist: Active coach-assist level (off, hints, or full).

    Returns:
        Advice using yards to the goal line for the chart lookup and the
        statistical kick length for display.
    """
    state = getattr(engine, "state", None)
    ball_position = int(getattr(state, "ball_position", 0))
    distance_to_goal = max(0, 100 - ball_position)
    statistical_distance = fg_distance(ball_position)
    offered = field_goal_in_range(engine)

    query = getattr(engine, "field_goal_make_probability", None)
    probability = query(distance_to_goal) if callable(query) else None
    if probability is not None:
        probability = max(0.0, min(1.0, float(probability)))

    recommended_play = None
    if offered and probability is not None:
        recommended_play = (
            "F" if probability >= FIELD_GOAL_RECOMMEND_PROBABILITY else "P"
        )

    make_percent = (
        _chart_percent(probability) if probability is not None else None
    )
    make_percent_label = (
        _chart_percent_label(probability) if probability is not None else None
    )
    warning_message, warning, warning_kind = _warning_fields(probability)
    return FieldGoalAdvice(
        offered=offered,
        statistical_distance=statistical_distance,
        distance_to_goal=distance_to_goal,
        make_probability=probability,
        make_percent=make_percent,
        make_percent_label=make_percent_label,
        recommended_play=recommended_play,
        show_percentage=show_field_goal_percentage(
            difficulty, coach_assist, probability
        ),
        range_note=_range_note(probability, statistical_distance),
        warning=warning,
        warning_message=warning_message,
        warning_kind=warning_kind,
    )
