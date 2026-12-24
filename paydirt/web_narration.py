"""Supplemental roster-backed narration for ordinary web plays."""
from __future__ import annotations

import logging
from typing import Any

from .commentary import Commentary, get_roster
from .game_state import PlayOutcome
from .play_resolver import PlayType, ResultType

logger = logging.getLogger(__name__)

# Scrimmage play calls whose results can be safely narrated from rosters.
_ORDINARY_PLAY_TYPES = frozenset({
    PlayType.LINE_PLUNGE,
    PlayType.OFF_TACKLE,
    PlayType.END_RUN,
    PlayType.DRAW,
    PlayType.SCREEN,
    PlayType.SHORT_PASS,
    PlayType.MEDIUM_PASS,
    PlayType.LONG_PASS,
    PlayType.TE_SHORT_LONG,
    PlayType.QB_SNEAK,
})

# Only plain scrimmage outcomes receive supplemental narration. Scoring plays,
# turnovers, penalties, kicks and special results keep the engine description
# as their single, authoritative narrative.
_ORDINARY_RESULT_TYPES = frozenset({
    ResultType.YARDS,
    ResultType.BREAKAWAY,
    ResultType.INCOMPLETE,
    ResultType.SACK,
    ResultType.QB_SCRAMBLE,
})


def _chart_name(chart: Any) -> str:
    return getattr(chart, "short_name", "") or getattr(chart, "full_name", "")


def _is_ordinary_play(outcome: PlayOutcome) -> bool:
    if outcome.play_type not in _ORDINARY_PLAY_TYPES:
        return False
    if (
        outcome.touchdown
        or outcome.turnover
        or outcome.safety
        or outcome.turnover_on_downs
        or outcome.penalty_applied
        or outcome.penalty_choice is not None
        or outcome.pending_penalty_decision
        or outcome.pending_end_zone_interception_return_decision
        or outcome.projected_touchdown
    ):
        return False

    result = outcome.result
    return (
        result.result_type in _ORDINARY_RESULT_TYPES
        and not result.touchdown
        and not result.turnover
        and not result.rule_explanation
        and not result.retained_fumble_incompletion
        and not result.replay_down
    )


def generate_web_narration(
    outcome: PlayOutcome,
    offense_chart: Any,
    defense_chart: Any,
) -> str | None:
    """Generate supplemental roster-backed narration for an ordinary play.

    The engine's own description stays authoritative and is returned separately.
    This helper only adds color for plain runs, passes, incompletions and sacks,
    and never mutates engine state or the dice stream.

    Args:
        outcome: Resolved play outcome from the engine.
        offense_chart: Pre-play offensive team chart.
        defense_chart: Pre-play defensive team chart.

    Returns:
        Supplemental commentary, or ``None`` when the result is not ordinary.
    """
    if not _is_ordinary_play(outcome):
        return None

    try:
        offense_roster = get_roster(
            getattr(offense_chart, "full_name", ""),
            getattr(offense_chart, "team_dir", "") or None,
        )
        defense_roster = get_roster(
            getattr(defense_chart, "full_name", ""),
            getattr(defense_chart, "team_dir", "") or None,
        )
        commentary = Commentary(
            offense_roster,
            defense_roster,
            _chart_name(offense_chart),
            _chart_name(defense_chart),
        )
        narration = commentary.generate(
            play_type=outcome.play_type,
            result_type=outcome.result.result_type,
            yards=outcome.yards_gained,
            is_first_down=outcome.first_down,
            is_touchdown=False,
            is_breakaway=outcome.result.result_type == ResultType.BREAKAWAY,
            is_check_down=False,
        )
    except Exception:
        logger.debug("Supplemental web narration unavailable", exc_info=True)
        return None
    return narration or None
