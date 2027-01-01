"""Shared play-call labels and compact result traces for every client."""
from __future__ import annotations

import re
from typing import TYPE_CHECKING

from .play_events import EventType
from .play_resolver import DefenseType, PlayType, ResultType, is_passing_play
from .priority_chart import apply_priority_chart
from .utils import format_dice_roll

if TYPE_CHECKING:
    from .game_state import PlayOutcome


OFFENSE_CALL_NAMES = {
    PlayType.LINE_PLUNGE: "Line Plunge",
    PlayType.OFF_TACKLE: "Off Tackle",
    PlayType.END_RUN: "End Run",
    PlayType.DRAW: "Draw",
    PlayType.SCREEN: "Screen",
    PlayType.SHORT_PASS: "Short Pass",
    PlayType.MEDIUM_PASS: "Medium Pass",
    PlayType.LONG_PASS: "Long Pass",
    PlayType.TE_SHORT_LONG: "TE Short/Long",
    PlayType.PUNT: "Punt",
    PlayType.FIELD_GOAL: "Field Goal",
    PlayType.KICKOFF: "Kickoff",
    PlayType.QB_SNEAK: "QB Sneak",
    PlayType.HAIL_MARY: "Hail Mary",
    PlayType.SPIKE_BALL: "Spike",
    PlayType.QB_KNEEL: "QB Kneel",
}

DEFENSE_CALL_NAMES = {
    DefenseType.STANDARD: "Standard (A)",
    DefenseType.SHORT_YARDAGE: "Short Yardage (B)",
    DefenseType.SPREAD: "Spread (C)",
    DefenseType.SHORT_PASS: "Short Pass (D)",
    DefenseType.LONG_PASS: "Long Pass (E)",
    DefenseType.BLITZ: "Blitz (F)",
}

_TRACE_PREFIXES = ("O:", "P:", "KO:", "Roll:", "Ret:")


def offense_call_name(play_type: PlayType) -> str:
    """Return the canonical offense-call label shown by the CLI and web UI."""
    return OFFENSE_CALL_NAMES.get(
        play_type, play_type.value.replace("_", " ").title()
    )


def defense_call_name(defense_type: DefenseType) -> str:
    """Return the canonical defense-call label shown by the CLI and web UI."""
    return DEFENSE_CALL_NAMES.get(
        defense_type, defense_type.value.replace("_", " ").title()
    )


def called_modifiers(
    out_of_bounds: bool,
    in_bounds: bool,
    no_huddle: bool,
    call_timeout: bool,
    call_spike: bool,
) -> list[str]:
    """Name the pace modifiers a coach requested for this snap."""
    modifiers: list[str] = []
    if out_of_bounds:
        modifiers.append("out of bounds (+)")
    if in_bounds:
        modifiers.append("in bounds (-)")
    if no_huddle:
        modifiers.append("no-huddle")
    if call_timeout:
        modifiers.append("timeout (T)")
    if call_spike:
        modifiers.append("spike (S)")
    return modifiers


def offense_call_line(
    play_type: PlayType,
    *,
    out_of_bounds: bool = False,
    in_bounds: bool = False,
    no_huddle: bool = False,
    call_timeout: bool = False,
    call_spike: bool = False,
) -> str:
    """Render an offense call with any requested modifiers appended."""
    name = offense_call_name(play_type)
    modifiers = called_modifiers(
        out_of_bounds, in_bounds, no_huddle, call_timeout, call_spike,
    )
    if not modifiers:
        return name
    return f"{name}[{', '.join(modifiers)}]"


def _find_trailing_trace(description: str) -> tuple[int, int, int] | None:
    """Locate a trailing engine trace and return its open, close and strip ends."""
    text = description.rstrip()
    for open_index in range(len(text) - 1, -1, -1):
        if text[open_index] != "(":
            continue
        if not any(
            text.startswith(prefix, open_index + 1) for prefix in _TRACE_PREFIXES
        ):
            continue
        depth = 0
        close_index: int | None = None
        for cursor in range(open_index, len(text)):
            if text[cursor] == "(":
                depth += 1
            elif text[cursor] == ")":
                depth -= 1
                if depth == 0:
                    close_index = cursor
                    break
        if close_index is None:
            continue
        tail = text[close_index + 1:].strip()
        if tail not in ("", ".") and not _is_clock_evidence_tail(tail):
            continue
        trace_end = close_index + 1
        strip_end = len(text)
        return open_index, trace_end, strip_end
    return None


def _is_clock_evidence_tail(tail: str) -> bool:
    """Return whether a trailing block is engine clock evidence."""
    lines = [line.strip() for line in tail.splitlines() if line.strip()]
    return bool(lines) and all(line.startswith("Clock:") for line in lines)


def _strip_trailing_clock_evidence(description: str) -> str:
    """Remove a final engine clock-evidence block from a narrative."""
    text = description.rstrip()
    lines = text.splitlines(keepends=True)
    index = len(lines)
    while index > 0 and lines[index - 1].strip().startswith("Clock:"):
        index -= 1
    if index == len(lines):
        return text
    return "".join(lines[:index]).rstrip()


def extract_compact_trace(description: str) -> str:
    """Return a known engine trace embedded at the end of a description."""
    text = (description or "").rstrip()
    span = _find_trailing_trace(text)
    if span is None:
        return ""
    open_index, close_index, _ = span
    return text[open_index:close_index]


def _strip_dice_evidence(description: str) -> str:
    return re.sub(r"\s*\[(?:Off|Def):[^\]]*\]\s*$", "", description).strip()


def clean_play_narrative(description: str) -> str:
    """Remove known verbose dice evidence and a trailing compact trace."""
    if not description:
        return ""
    narrative = _strip_dice_evidence(description.rstrip())
    span = _find_trailing_trace(narrative)
    if span is not None:
        narrative = narrative[:span[0]].rstrip()
    else:
        narrative = _strip_trailing_clock_evidence(narrative)
    return _strip_dice_evidence(narrative)


def _transaction_extra_segments(outcome: PlayOutcome) -> list[str] | None:
    transaction = getattr(outcome, "transaction", None)
    if not transaction or not transaction.is_complete:
        return None
    result = outcome.result
    if transaction.has_event_type(EventType.INTERCEPTION):
        int_event = transaction.get_events_by_type(EventType.INTERCEPTION)[0]
        segments: list[str] = []
        if int_event.spot is not None:
            segments.append(f"INT@{int_event.spot}")
        ret_events = transaction.get_events_by_type(EventType.INT_RETURN)
        if ret_events:
            ret_event = ret_events[0]
            segments.append(f'R:{ret_event.dice_roll}→"{ret_event.yards}"')
        return segments
    if transaction.has_event_type(EventType.FUMBLE):
        fumble_event = transaction.get_events_by_type(EventType.FUMBLE)[0]
        recovery_events = transaction.get_events_by_type(EventType.FUMBLE_RECOVERY)
        if not recovery_events:
            return []
        recovery_event = recovery_events[0]
        recovery_result = "kept" if not transaction.turnover else "lost"
        spot = fumble_event.spot if fumble_event.spot is not None else result.fumble_spot
        segments = []
        if spot is not None:
            segments.append(f"F@{spot}")
        segments.append(f'R:{recovery_event.dice_roll}→"{recovery_result}"')
        if (not result.fumble_end_zone_touchdown
                and result.fumble_return_dice):
            return_dice = result.fumble_return_dice
            return_yards = result.fumble_return_yards
            return_segment = f"Ret:{return_dice}→{return_yards}"
            ret_events = transaction.get_events_by_type(EventType.FUMBLE_RETURN)
            explained_recovery = (
                result.result_type == ResultType.FUMBLE
                and result.fumble_recovered
                and bool(result.rule_explanation)
            )
            if (explained_recovery and ret_events
                    and ret_events[0].chart_result):
                return_segment += f' (chart "{ret_events[0].chart_result}")'
            segments.append(return_segment)
        return segments
    return []


def _result_extra_segments(outcome: PlayOutcome) -> list[str]:
    result = outcome.result
    segments: list[str] = []
    if result.result_type == ResultType.INTERCEPTION:
        if result.int_spot:
            segments.append(f"INT@{result.int_spot}")
        if result.int_return_dice:
            segments.append(f'R:{result.int_return_dice}→"{result.int_return_yards}"')
    elif result.result_type == ResultType.FUMBLE and result.fumble_recovery_roll:
        recovery_result = "kept" if not outcome.turnover else "lost"
        if result.fumble_spot:
            segments.append(f"F@{result.fumble_spot}")
        segments.append(
            f'R:{result.fumble_recovery_roll}→"{recovery_result}"'
        )
        if (result.fumble_return_dice
                and not result.fumble_end_zone_touchdown):
            segments.append(
                f"Ret:{result.fumble_return_dice}→{result.fumble_return_yards}"
            )
    return segments


def _format_punt_trace(outcome: PlayOutcome, description: str) -> str:
    result = outcome.result
    punt_dice = result.dice_roll
    punt_result = result.raw_result or ""
    return_dice = result.punt_return_dice or 0
    return_result = result.punt_return_result or ""
    reroll_match = re.search(r"reroll (\d+) → (-?\d+) yards", description)
    if reroll_match:
        return_dice = int(reroll_match.group(1))
        return_result = reroll_match.group(2)
    elif not return_result:
        return_match = re.search(r"returned (\d+) yards", description)
        if return_match:
            return_result = return_match.group(1)
    if return_dice > 0:
        return (
            f'(P:{punt_dice}→"{punt_result}" | '
            f'R:{return_dice}→"{return_result}" | return)'
        )
    if not punt_dice:
        return ""
    return f"({format_dice_roll(punt_dice, result=punt_result, style='verbose')})"


def _format_kickoff_trace(outcome: PlayOutcome) -> str:
    result = outcome.result
    kickoff_dice = result.dice_roll
    if not kickoff_dice:
        return ""
    kickoff_result = result.raw_result or ""
    return_dice = result.kickoff_return_dice or 0
    if return_dice:
        return_result = result.kickoff_return_result or ""
        return (
            f'(KO:{kickoff_dice}→"{kickoff_result}" | '
            f'RT:{return_dice}→"{return_result}")'
        )
    return f'(KO:{kickoff_dice}→"{kickoff_result}" | RT:none)'


def _format_field_goal_trace(outcome: PlayOutcome) -> str:
    result = outcome.result
    if not result.dice_roll:
        return ""
    return (
        f"({format_dice_roll(result.dice_roll, result=result.raw_result or '', style='verbose')})"
    )


def _format_scrimmage_trace(
    outcome: PlayOutcome, *, include_result_extras: bool = True,
) -> str:
    result = outcome.result
    description = outcome.description or result.description or ""
    offense_roll = result.dice_roll
    offense_result = result.raw_result or ""
    defense_dice = result.defense_dice or ""
    defense_modifier = result.defense_modifier or ""
    if not offense_roll and not offense_result and not defense_dice and not defense_modifier:
        return ""
    defense_row = defense_dice.split("=")[-1] if defense_dice else ""
    if not defense_row:
        defense_match = re.search(r"Def:\s*R\d\+G\d+=(\d+)", description)
        if defense_match:
            defense_row = defense_match.group(1)
    combined = apply_priority_chart(
        offense_result,
        defense_modifier,
        is_passing_play=is_passing_play(outcome.play_type),
    )
    segments = [f'O:{offense_roll}→"{offense_result}"']
    omit_defense = outcome.play_type in (
        PlayType.HAIL_MARY, PlayType.QB_KNEEL, PlayType.QB_SNEAK,
    ) and not defense_dice
    if not omit_defense:
        segments.append(f'D:{defense_row}→"{defense_modifier}"')
    segments.append(combined.priority.value)
    if include_result_extras:
        extra_segments = _transaction_extra_segments(outcome)
        if extra_segments is None:
            extra_segments = _result_extra_segments(outcome)
        segments.extend(extra_segments)
        if (result.result_type == ResultType.BREAKAWAY
                and result.breakaway_dice):
            segments.append(f"B:{result.breakaway_dice}→{result.breakaway_yards}")
        if result.qb_scramble_dice:
            segments.append(f"QT:{result.qb_scramble_dice}→{result.qb_scramble_yards}")
    return f"({' | '.join(segments)})"


def format_compact_trace(outcome: PlayOutcome) -> str:
    """Format the compact CLI-style dice and resolution trace for an outcome."""
    penalty_choice = getattr(outcome, "penalty_choice", None)
    result = getattr(outcome, "result", None)
    penalty_applied = getattr(outcome, "penalty_applied", False)
    if getattr(result, "replay_down", False) or (
        penalty_choice is not None and getattr(penalty_choice, "offsetting", False)
    ):
        return ""
    description = outcome.description or outcome.result.description or ""
    if outcome.play_type in (PlayType.PUNT, PlayType.KICKOFF, PlayType.FIELD_GOAL):
        # An accepted penalty normally cancels the special-teams play, so its
        # discarded roll stays hidden. Retained results opt back in explicitly.
        if penalty_applied and not getattr(outcome, "retained_play_trace", False):
            return ""
        embedded = extract_compact_trace(description)
        if embedded:
            return embedded
        if outcome.play_type == PlayType.PUNT:
            return _format_punt_trace(outcome, description)
        if outcome.play_type == PlayType.KICKOFF:
            return _format_kickoff_trace(outcome)
        return _format_field_goal_trace(outcome)
    # Accepted scrimmage penalties retain the triggering roll on outcome.result
    # and keep its trace so the play log explains what drew the flag. Resolution
    # rolls previewed after that trigger were discarded, so omit them.
    return _format_scrimmage_trace(outcome, include_result_extras=not penalty_applied)
