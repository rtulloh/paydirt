"""
Play resolver that uses actual Paydirt team chart data.
Parses chart result strings and determines play outcomes.
Uses the Priority Chart to combine offensive and defensive results.
"""
from __future__ import annotations

import random
import re
from collections import Counter
from collections.abc import Mapping
from dataclasses import dataclass, field
from enum import Enum
from itertools import product
from typing import TYPE_CHECKING, Optional

from .chart_loader import DefenseChart, OffenseChart, TeamChart
from .play_events import (
    PlayTransaction,
    create_chart_lookup_event,
    create_fumble_event,
    create_recovery_event,
)
from .priority_chart import PriorityResult, apply_priority_chart, categorize_result

if TYPE_CHECKING:
    from .game_engine import ReturnChain

class PlayType(Enum):
    """Offensive play types matching the chart columns."""

    LINE_PLUNGE = "line_plunge"
    OFF_TACKLE = "off_tackle"
    END_RUN = "end_run"
    DRAW = "draw"
    SCREEN = "screen"
    SHORT_PASS = "short_pass"
    MEDIUM_PASS = "medium_pass"
    LONG_PASS = "long_pass"
    TE_SHORT_LONG = "te_short_long"
    PUNT = "punt"
    FIELD_GOAL = "field_goal"
    KICKOFF = "kickoff"
    QB_SNEAK = "qb_sneak"  # Special play - uses Line Plunge column, box color only
    HAIL_MARY = "hail_mary"  # End of half/OT desperation pass - uses special table
    SPIKE_BALL = "spike_ball"  # Stop clock - automatic incomplete, minimal time
    QB_KNEEL = "qb_kneel"  # Running out the clock - automatic -2 yards, 40 seconds


# Primary callable offense columns; B/QT are secondary resolution tables.
CHART_PLAY_TYPES = (
    PlayType.LINE_PLUNGE, PlayType.OFF_TACKLE, PlayType.END_RUN, PlayType.DRAW,
    PlayType.SCREEN, PlayType.SHORT_PASS, PlayType.MEDIUM_PASS, PlayType.LONG_PASS,
    PlayType.TE_SHORT_LONG,
)


class DefenseType(Enum):
    """Defensive formations matching the chart rows."""

    STANDARD = "A"  # Standard defense
    SHORT_YARDAGE = "B"  # Short yardage defense
    SPREAD = "C"  # Spread defense
    SHORT_PASS = "D"  # Short pass defense
    LONG_PASS = "E"  # Long pass defense
    BLITZ = "F"  # Blitz


class ResultType(Enum):
    """Types of play results."""

    YARDS = "yards"  # Simple yardage gain/loss
    BREAKAWAY = "breakaway"  # B - big gain, roll on breakaway chart
    FUMBLE = "fumble"  # F +/- X
    BLOCKED_KICK = "blocked_kick"  # BK +/- X; recovery is resolved by special teams.
    INTERCEPTION = "interception"  # INT X
    TOUCHDOWN = "touchdown"  # TD
    INCOMPLETE = "incomplete"  # INC or empty for pass
    PENALTY_OFFENSE = "off_penalty"  # OFF X
    PENALTY_DEFENSE = "def_penalty"  # DEF X
    PASS_INTERFERENCE = "pass_interference"  # PI X
    QB_SCRAMBLE = "qb_scramble"  # QT - roll on QB time chart
    SACK = "sack"  # Negative yardage on pass
    SAFETY = "safety"  # Ball in end zone


@dataclass
class PlayResult:
    """Result of a play resolution."""

    result_type: ResultType
    yards: int = 0
    description: str = ""
    turnover: bool = False
    first_down: bool = False
    touchdown: bool = False
    raw_result: str = ""
    dice_roll: int = 0
    defense_modifier: str = ""
    # Defensive dice used to select the defense-chart row (e.g., "R2+G1=3").
    defense_dice: str = ""
    # Punt return: the receiving team's own roll and raw chart cell (0/"" when no return)
    punt_return_dice: int = 0
    punt_return_result: str = ""
    # A punt-column snap fumble occurred before any kick or punt return.
    punt_snap_fumble: bool = False
    # No kick occurred; ownership and a zero credited-gain proxy are explicit.
    field_goal_snap_fumble: bool = False
    # Kickoff return: the receiving team's own roll and chart cell (0/"" when no return)
    kickoff_return_dice: int = 0
    kickoff_return_result: str = ""
    # Interception return details (set by game engine)
    int_return_yards: int = 0
    int_return_dice: int = 0
    int_spot: int = 0
    # Explicit own-end-zone return decision made after the catch location is
    # known. None means the engine has not resolved a pending choice yet.
    end_zone_return_choice: bool | None = None
    # Preserve recovery, possession and accepted fouls when retaining a resolved play.
    int_return_chain: ReturnChain | None = field(default=None, repr=False, compare=False)
    # Fumble recovery details (set by game engine)
    fumble_recovery_roll: int = 0
    fumble_spot: int = 0
    fumble_recovered: bool = False
    fumble_resolved: bool = False  # True if fumble recovery was already determined
    # Resolved end-line depth so a preview and replay do not roll white dice twice.
    fumble_end_zone_depth: int = 0
    fumble_end_zone_roll: str = ""
    fumble_return_yards: int = 0
    fumble_return_dice: int = 0
    # A chained return already resolved by a preview. Replaying the retained
    # fumble reuses it instead of consuming the dice stream a second time.
    fumble_return_chain: ReturnChain | None = field(default=None, repr=False, compare=False)
    # Breakaway dice roll and yards (set when offense result is "B")
    breakaway_dice: int = 0
    breakaway_yards: int = 0
    # QB scramble (QT) dice roll and yards (set when offense result is "QT")
    qb_scramble_dice: int = 0
    qb_scramble_yards: int = 0
    # Out of bounds marker (* or †) - affects clock in final minutes
    out_of_bounds: bool = False
    # Original offense yards before penalty (used when defense commits penalty)
    offense_yards: int = 0
    # Team that scored the touchdown (set by game engine when touchdown occurs)
    # Use team peripheral.short_name, or None if not a touchdown
    scoring_team: str | None = None
    # Authoritative explanation when special rules reinterpret a chart result.
    rule_explanation: str | None = None
    # Defense recovered in the original offense's end zone; no return occurred.
    fumble_end_zone_touchdown: bool = False
    # Offsetting fouls on a return nullified the play: replay the down, ten seconds.
    replay_down: bool = False
    # Selected retained fumble followed by an incomplete primary pass. Internal
    # fumble/recovery spots are unknown; ordinary fumble dice fields stay unset.
    retained_fumble_incompletion: bool = False


@dataclass
class PenaltyOption:
    """A single penalty option that the offended team can choose."""

    penalty_type: str  # "OFF" or "DEF" or "PI"
    raw_result: str  # Original penalty string (e.g., "DEF 5", "OFF 10")
    yards: int  # Penalty yardage
    description: str  # Human-readable description
    auto_first_down: bool = False  # Whether penalty gives automatic first down
    is_pass_interference: bool = False  # PI has special handling
    result_preview: str | None = None  # Engine-generated state after choosing this option


@dataclass
class PenaltyChoice:
    """
    Result of a play where a penalty occurred.

    Per Paydirt rules (PENALTY PROCEDURE):
    - When a penalty occurs, offense rerolls (defense keeps original)
    - Results are combined via Priority Chart
    - Offended team chooses: play result (down counts) OR penalty (down replayed)
    - If multiple penalties, offended team picks ONE (not combined)
    - If offsetting penalties, down is replayed
    - If PI, no rerolls - defensive result cancelled, incomplete pass
    """

    # The play result after rerolling (if applicable)
    play_result: PlayResult
    # Available penalty options (may be multiple if offense rerolled into more penalties)
    penalty_options: list[PenaltyOption] = field(default_factory=list)
    # Who is the offended team? "offense" or "defense"
    offended_team: str = ""
    # Are there offsetting penalties?
    offsetting: bool = False
    # Was this a PI situation (special handling)?
    is_pass_interference: bool = False
    # Original defense result (kept during rerolls)
    original_defense_result: str = ""
    # All reroll descriptions for logging
    reroll_log: list[str] = field(default_factory=list)
    # Transaction capturing all play events (chart lookup, fumble recovery, etc.)
    transaction: PlayTransaction | None = None
    # Kick plays: "kick" (penalty on the kick chart, re-kick if accepted) or
    # "return" (penalty on the return chart, enforced from the return).
    kick_phase: str = ""
    # Engine-generated description of the state if the play result is taken.
    play_result_preview: str | None = None


def roll_dice() -> int:
    """Roll two six-sided dice and return sum (2-12)."""
    return random.randint(1, 6) + random.randint(1, 6)


def roll_d10() -> int:
    """Roll a single d10 (0-9, where 0 = 10)."""
    result = random.randint(0, 9)
    return 10 if result == 0 else result


# Standard Paydirt offensive dice faces (shared by rolls and AI probability analysis).
# Reference: https://wizardofvegas.com/forum/off-topic/general/16854-pay-dirt-dice-percentages/
# - Black die: 1,2,2,3,3,3 (1 appears 1/6, 2 appears 2/6, 3 appears 3/6)
# - White die 1: 0,0,1,2,3,4
# - White die 2: 0,1,2,3,4,5
# Result = (Black * 10) + White1 + White2, range 10-39
_CHART_BLACK_DIE_FACES = (1, 2, 2, 3, 3, 3)
_CHART_WHITE_DIE_1_FACES = (0, 0, 1, 2, 3, 4)
_CHART_WHITE_DIE_2_FACES = (0, 1, 2, 3, 4, 5)
_DEFENSE_RED_DIE_FACES = (1, 1, 1, 2, 2, 3)
_DEFENSE_GREEN_DIE_FACES = (0, 0, 0, 0, 1, 2)


def chart_roll_weights() -> dict[int, int]:
    """Return face-combination counts for each chart row, without rolling dice.

    Returns:
        Row weights totaling 216 (6 * 6 * 6 combinations).
    """
    return dict(Counter(
        black * 10 + white1 + white2
        for black, white1, white2 in product(
            _CHART_BLACK_DIE_FACES, _CHART_WHITE_DIE_1_FACES, _CHART_WHITE_DIE_2_FACES
        )
    ))


def defense_subrow_weights() -> dict[int, int]:
    """Return face-combination counts for defense chart sub-rows 1 through 5."""
    return dict(Counter(
        red + green
        for red, green in product(_DEFENSE_RED_DIE_FACES, _DEFENSE_GREEN_DIE_FACES)
    ))


def roll_defense_dice() -> tuple[int, int, int]:
    """Roll defensive dice and return the red face, green face, and sub-row."""
    red = random.choice(_DEFENSE_RED_DIE_FACES)
    green = random.choice(_DEFENSE_GREEN_DIE_FACES)
    return red, green, red + green


def roll_chart_dice() -> tuple[int, str]:
    """
    Roll dice for chart lookup (10-39).

    Standard Paydirt offensive dice:
    - Black die (tens digit): faces 1,2,2,3,3,3 (1 appears 1/6, 2 appears 2/6, 3 appears 3/6)
    - White die 1 (ones digit): faces 0,0,1,2,3,4
    - White die 2 (ones digit): faces 0,1,2,3,4,5

    Result = (Black * 10) + White1 + White2
    Range: 10+0+0=10 to 30+4+5=39

    Probability distribution:
    - 10s (Black=1): 1/6 = 16.7%
    - 20s (Black=2): 2/6 = 33.3%
    - 30s (Black=3): 3/6 = 50.0%

    Returns:
        Tuple of (result, description string showing dice breakdown)
    """
    black = random.choice(_CHART_BLACK_DIE_FACES)
    white1 = random.choice(_CHART_WHITE_DIE_1_FACES)
    white2 = random.choice(_CHART_WHITE_DIE_2_FACES)

    # Combine: tens digit from black, ones digit from sum of whites
    result = (black * 10) + white1 + white2
    desc = f"B{black}+W{white1}+W{white2}={result}"
    return result, desc


def roll_white_dice() -> tuple[int, str]:
    """
    Roll only the white offensive dice (for end zone distance per rule VI-12-D-ii).

    Standard Paydirt white dice:
    - White die 1: faces 0,0,1,2,3,4
    - White die 2: faces 0,1,2,3,4,5

    Sum gives 0-9. Used to determine how far into the end zone a fumble is recovered.

    Returns: (total, description)
    """
    white1 = random.choice(_CHART_WHITE_DIE_1_FACES)
    white2 = random.choice(_CHART_WHITE_DIE_2_FACES)
    total = white1 + white2
    desc = f"W{white1}+W{white2}={total}"
    return total, desc


def roll_offensive_dice_detailed() -> tuple[int, int, int, int, int, str]:
    """
    Roll offensive dice and return all components for variable yardage calculations.

    Standard Paydirt offensive dice:
    - Black die: faces 1,2,2,3,3,3 (1 appears 1/6, 2 appears 2/6, 3 appears 3/6)
    - White die 1: faces 0,0,1,2,3,4
    - White die 2: faces 0,1,2,3,4,5

    Returns:
        Tuple of (total, black, white1, white2, direct_sum, description)
        - total: Normal offensive total (10-39)
        - black: Black die value (1, 2, or 3)
        - white1: First white die value (from die 1)
        - white2: Second white die value (from die 2)
        - direct_sum: Sum of all three dice (black + white1 + white2)
        - description: String showing dice breakdown
    """
    black = random.choice(_CHART_BLACK_DIE_FACES)
    white1 = random.choice(_CHART_WHITE_DIE_1_FACES)
    white2 = random.choice(_CHART_WHITE_DIE_2_FACES)

    total = (black * 10) + white1 + white2
    direct_sum = black + white1 + white2
    desc = f"B{black}+W{white1}+W{white2}={total} (DS={direct_sum})"

    return total, black, white1, white2, direct_sum, desc


def resolve_variable_yardage(result_str: str) -> tuple[int, str]:
    """
    Resolve variable yardage entries per official rules.

    Variable yardage symbols:
    - DS: Direct Sum of the three dice (1-13 range)
    - X: 40 minus the normal offensive total (1-30 range)
    - T1: The normal offensive total (10-39)
    - T2: Total of two consecutive offensive dice rolls (20-78)
    - T3: Total of three consecutive offensive dice rolls (30-117)

    Negative versions (-DS, -X, -T1, etc.) return negative yardage.
    In CSV files, negative entries may be stored as "DS-" instead of "-DS".

    Args:
        result_str: The variable yardage symbol (e.g., "DS", "T1", "-T2", "X-")

    Returns:
        Tuple of (yardage, description)
    """
    result_str = result_str.strip().upper()

    # Check for negative (either prefix "-" or suffix "-")
    is_negative = result_str.startswith("-") or result_str.endswith("-")
    clean_str = result_str.replace("-", "").strip()

    yards = 0
    desc = ""

    if clean_str == "DS":
        # Direct Sum: add the three dice values
        total, _black, _white1, _white2, direct_sum, roll_desc = roll_offensive_dice_detailed()
        yards = direct_sum
        desc = f"DS={direct_sum} ({roll_desc})"

    elif clean_str == "X":
        # X = 40 minus normal offensive total
        total, roll_desc = roll_chart_dice()
        yards = 40 - total
        desc = f"X=40-{total}={yards} ({roll_desc})"

    elif clean_str == "T1":
        # T1 = normal offensive total
        total, roll_desc = roll_chart_dice()
        yards = total
        desc = f"T1={total} ({roll_desc})"

    elif clean_str == "T2":
        # T2 = sum of two consecutive rolls
        total1, _desc1 = roll_chart_dice()
        total2, _desc2 = roll_chart_dice()
        yards = total1 + total2
        desc = f"T2={total1}+{total2}={yards}"

    elif clean_str == "T3":
        # T3 = sum of three consecutive rolls
        total1, _desc1 = roll_chart_dice()
        total2, _desc2 = roll_chart_dice()
        total3, _desc3 = roll_chart_dice()
        yards = total1 + total2 + total3
        desc = f"T3={total1}+{total2}+{total3}={yards}"

    else:
        # Unknown symbol - return 0
        return 0, f"Unknown variable yardage: {result_str}"

    if is_negative:
        yards = -yards
        desc = f"-{desc}"

    return yards, desc


def is_variable_yardage(result_str: str) -> bool:
    """Check if a result string contains a variable yardage symbol."""
    if not result_str:
        return False
    clean = result_str.strip().upper().replace("-", "").replace("+", "").strip()
    return clean in ["DS", "X", "T1", "T2", "T3"]


def parse_result_string(result_str: str) -> PlayResult:
    """
    Parse a chart result string into a PlayResult.

    Examples:
    - "5" -> 5 yards gain
    - "-3" -> 3 yards loss
    - "B" -> Breakaway
    - "B*" -> Breakaway with modifier
    - "OFF 10" -> Offensive penalty, 10 yards
    - "DEF 5" -> Defensive penalty, 5 yards
    - "DEF 5X" -> Defensive penalty, 5 yards + extra roll
    - "F + 2" -> Fumble, +2 yards before fumble
    - "F - 4" -> Fumble, -4 yards before fumble
    - "INT 11" -> Interception, 11 yard return
    - "INT -1" -> Interception, -1 yard return (or at the 1)
    - "PI 37" -> Pass interference, 37 yards
    - "TD" -> Touchdown
    - "QT" -> QB scramble time
    - "(3)" -> Defensive modifier, subtract 3 from offense result
    - "" or empty -> Incomplete pass / no result
    - "INC" -> Incomplete pass (1972 format)
    """
    result_str = result_str.strip() if result_str else ""
    if result_str.upper().startswith("F SNAP"):
        snap = re.fullmatch(r"F SNAP (KEEP|LOST) 0", result_str, re.IGNORECASE)
        if snap is None:
            raise ValueError("Unsupported field-goal snap ownership or zero-gain proxy")
        return PlayResult(
            ResultType.FUMBLE, 0, "Aborted field goal: snap fumbled; no kick attempted",
            raw_result=result_str, field_goal_snap_fumble=True,
            fumble_recovered=snap.group(1).upper() == "KEEP", fumble_resolved=True,
        )
    if result_str == "F INC":
        raise ValueError("F INC is supported only in primary offensive passing columns")
    if not result_str or result_str.upper() == "INC":
        return PlayResult(ResultType.INCOMPLETE, 0, "Incomplete", raw_result=result_str)

    result_str = result_str.strip()

    # A blocked kick is distinct from a B breakaway; spaces do not change its gain.
    blocked = re.fullmatch(r"BK\s*([+-]?\s*\d+)", result_str, flags=re.IGNORECASE)
    if blocked:
        yards = int("".join(blocked.group(1).split()))
        return PlayResult(ResultType.BLOCKED_KICK, yards, "Blocked kick", raw_result=result_str)

    # Check for Breakaway
    if result_str.startswith("B"):
        return PlayResult(ResultType.BREAKAWAY, 0, "Breakaway!", raw_result=result_str)

    # Check for Touchdown
    if result_str == "TD":
        return PlayResult(
            ResultType.TOUCHDOWN, 0, "TOUCHDOWN!", touchdown=True, raw_result=result_str
        )

    # Check for QB scramble time
    if result_str.startswith("QT"):
        return PlayResult(ResultType.QB_SCRAMBLE, 0, "QB scrambles", raw_result=result_str)

    # Check for Fumble (F, F + X, or F - X)
    # Handle plain "F" (fumble at line of scrimmage)
    if result_str.upper() == "F":
        return PlayResult(
            ResultType.FUMBLE,
            0,
            "FUMBLE at line of scrimmage!",
            turnover=True,
            raw_result=result_str,
        )
    fumble_match = re.match(r"F\s*([+-])\s*(\d+)", result_str)
    if fumble_match:
        sign = 1 if fumble_match.group(1) == "+" else -1
        yards = sign * int(fumble_match.group(2))
        return PlayResult(
            ResultType.FUMBLE,
            yards,
            f"FUMBLE! ({yards:+d} yards)",
            turnover=True,
            raw_result=result_str,
        )

    # Check for Interception (INT X)
    int_match = re.match(r"INT\s*(-?\d+)", result_str)
    if int_match:
        return_yards = int(int_match.group(1))
        return PlayResult(
            ResultType.INTERCEPTION,
            return_yards,
            f"INTERCEPTED! {return_yards} yard return",
            turnover=True,
            raw_result=result_str,
        )

    # Check for Pass Interference (PI X)
    pi_match = re.match(r"PI\s*(\d+)", result_str)
    if pi_match:
        yards = int(pi_match.group(1))
        return PlayResult(
            ResultType.PASS_INTERFERENCE,
            yards,
            f"Pass interference! {yards} yards",
            raw_result=result_str,
        )

    # Check for Offensive Penalty (OFF X or OFF S or OFF R)
    # Full Feature Method: S = scrimmage penalty, R = return penalty
    # The actual yardage is determined by rolling dice again
    off_match = re.match(r"OFF\s*(\d+|S|R)", result_str, re.IGNORECASE)
    if off_match:
        pen_val = off_match.group(1).upper()
        # Store the penalty code type for Full Feature Method resolution
        # Yards here are placeholder - actual yardage determined by penalty_handler
        if pen_val == "S":
            desc = "Offensive penalty (scrimmage)"
        elif pen_val == "R":
            desc = "Offensive penalty (return)"
        else:
            desc = f"Offensive penalty, {pen_val} yards"
        return PlayResult(ResultType.PENALTY_OFFENSE, 0, desc, raw_result=result_str)

    # Check for Defensive Penalty (DEF X or DEF S or DEF R)
    # Full Feature Method: S = scrimmage penalty, R = return penalty
    # The actual yardage is determined by rolling dice again
    def_match = re.match(r"DEF\s*(\d+|S|R)(X|Y)?", result_str, re.IGNORECASE)
    if def_match:
        pen_val = def_match.group(1).upper()
        modifier = def_match.group(2).upper() if def_match.group(2) else None
        # Store the penalty code type for Full Feature Method resolution
        if pen_val == "S":
            desc = "Defensive penalty (scrimmage)"
        elif pen_val == "R":
            desc = "Defensive penalty (return)"
        else:
            desc = f"Defensive penalty, {pen_val} yards"
        if modifier:
            desc += f" [{modifier}]"
        return PlayResult(ResultType.PENALTY_DEFENSE, 0, desc, raw_result=result_str)

    # Check for defensive modifier in parentheses (X) or [X]
    mod_match = re.match(r"[\(\[](-?\d+)[\)\]]", result_str)
    if mod_match:
        modifier = int(mod_match.group(1))
        return PlayResult(
            ResultType.YARDS,
            0,
            f"Modifier: {modifier}",
            raw_result=result_str,
            defense_modifier=result_str,
        )

    # Check for out-of-bounds markers (* or †)
    # Per rules: asterisk and dagger indicate play ended out of bounds
    is_out_of_bounds = "*" in result_str or "†" in result_str or "+" in result_str

    # Clean the result string for parsing
    clean_str = result_str.replace("*", "").replace("†", "").replace("+", "").strip()

    # Check for variable yardage symbols (DS, X, T1, T2, T3)
    if is_variable_yardage(clean_str):
        yards, var_desc = resolve_variable_yardage(clean_str)
        if yards > 0:
            desc = f"Gain of {yards} yards ({var_desc})"
        elif yards < 0:
            desc = f"Loss of {abs(yards)} yards ({var_desc})"
        else:
            desc = f"No gain ({var_desc})"
        if is_out_of_bounds:
            desc += " (out of bounds)"
        return PlayResult(
            ResultType.YARDS, yards, desc, raw_result=result_str, out_of_bounds=is_out_of_bounds
        )

    # Check for simple yardage (positive or negative number)
    yard_match = re.match(r"^(-?\d+)$", clean_str)
    if yard_match:
        yards = int(yard_match.group(1))
        if yards > 0:
            desc = f"Gain of {yards} yards"
        elif yards < 0:
            desc = f"Loss of {abs(yards)} yards"
        else:
            desc = "No gain"
        if is_out_of_bounds:
            desc += " (out of bounds)"
        return PlayResult(
            ResultType.YARDS, yards, desc, raw_result=result_str, out_of_bounds=is_out_of_bounds
        )

    # Default: try to parse as number
    try:
        yards = int(clean_str)
        desc = f"{yards} yards"
        if is_out_of_bounds:
            desc += " (out of bounds)"
        return PlayResult(
            ResultType.YARDS, yards, desc, raw_result=result_str, out_of_bounds=is_out_of_bounds
        )
    except ValueError:
        pass

    # Unknown result
    return PlayResult(ResultType.YARDS, 0, f"Unknown: {result_str}", raw_result=result_str)


def get_offense_result(chart: OffenseChart, play_type: PlayType, dice_roll: int) -> str:
    """Get the raw result string from the offense chart."""
    play_charts = {
        PlayType.LINE_PLUNGE: chart.line_plunge,
        PlayType.OFF_TACKLE: chart.off_tackle,
        PlayType.END_RUN: chart.end_run,
        PlayType.DRAW: chart.draw,
        PlayType.SCREEN: chart.screen,
        PlayType.SHORT_PASS: chart.short_pass,
        PlayType.MEDIUM_PASS: chart.medium_pass,
        PlayType.LONG_PASS: chart.long_pass,
        PlayType.TE_SHORT_LONG: chart.te_short_long,
        PlayType.QB_SNEAK: chart.line_plunge,  # QB Sneak uses Line Plunge column
    }

    play_chart = play_charts.get(play_type, {})
    return play_chart.get(dice_roll, "")


def _qb_sneak_box_color(cell: str) -> str:
    """Classify a Line Plunge cell's printed box color for the QB Sneak rule.

    Official rule: green boxes are 1-yard gains, white and yellow boxes are no
    gain, and red boxes are fumbles at the line of scrimmage. Only the printed
    color matters, so share the viewer's token-to-color mapping instead of
    inferring a color from the symbol.

    Args:
        cell: The raw Line Plunge token.

    Returns:
        ``"green"``, ``"yellow"``, ``"red"`` or ``"neutral"``.
    """
    # Deferred to avoid the play_resolver -> chart_layout -> play_resolver cycle.
    from .chart_layout import chart_cell_color

    return chart_cell_color(str(cell))


def resolve_qb_sneak(chart: OffenseChart, dice_roll: int) -> PlayResult:
    """
    Resolve a QB Sneak play per official rules.

    QB Sneak is used to gain a single yard. Only the box COLOR matters:
    - Green boxes (positive yardage) = 1 yard gain
    - White/yellow and neutral boxes = No gain
    - Red boxes (fumbles, turnovers, or negative yardage) = Fumble at the line

    The defensive result is automatically "No Change" - defense doesn't participate.

    Args:
        chart: The offensive team's chart
        dice_roll: The offensive dice roll result

    Returns:
        PlayResult with 1 yard, 0 yards, or fumble
    """
    # Get the Line Plunge result for this roll
    result_str = chart.line_plunge.get(dice_roll, "0")

    if not result_str:
        result_str = "0"

    result_str = str(result_str).strip()
    _validate_primary_passing_result(result_str, PlayType.QB_SNEAK)

    # Official rule: only the box color matters. Green = 1 yard, white/yellow
    # = no gain, red = fumble at the line of scrimmage. Symbols are ignored.
    color = _qb_sneak_box_color(result_str)
    if color == "red":
        return PlayResult(
            result_type=ResultType.FUMBLE,
            yards=0,  # Fumble at LOS
            description="QB Sneak - FUMBLE at line of scrimmage!",
            turnover=True,
            raw_result=result_str,
            dice_roll=dice_roll,
        )

    if color == "green":
        return PlayResult(
            result_type=ResultType.YARDS,
            yards=1,
            description="QB Sneak - 1 yard gain",
            raw_result=result_str,
            dice_roll=dice_roll,
        )

    # White, yellow, black and neutral boxes are all no gain. Only explain
    # symbols that would normally start a procedure or have no obvious reading.
    token = result_str.upper()
    special = token.startswith(("OFF", "DEF", "PI", "BLACK", "INC", "NG"))
    procedure_note = (
        "No penalty is enforced; no re-roll is required."
        if token.startswith(("OFF", "DEF", "PI"))
        else "No re-roll is required."
    )
    return PlayResult(
        result_type=ResultType.YARDS,
        yards=0,
        description="QB Sneak - No gain",
        raw_result=result_str,
        dice_roll=dice_roll,
        rule_explanation=(
            f'QB sneak rule: "{result_str}" is treated as no gain. '
            f"{procedure_note}"
        ) if special else None,
    )


def resolve_hail_mary(dice_roll: int, ball_position: int) -> PlayResult:
    """
    Resolve a Hail Mary pass per official rules.

    Hail Mary is available at end of half or overtime. Defense is "blank" (no response).

    Dice Total | Result
    -----------|--------
    10-18      | Complete (25 + T1 yards downfield)
    19         | Complete (TD)
    20-23, 26-29 | INT (25 + T1 yards downfield)
    24-25      | QT (Quick Throw - roll again)
    30-38      | INC (Incomplete)
    39         | DEF PI (25 + T1 yards downfield)

    T1 = tens digit of dice roll (black die value, 1-3)

    Args:
        dice_roll: The offensive dice roll result (10-39)
        ball_position: Current ball position for yardage calculation

    Returns:
        PlayResult with the Hail Mary outcome
    """
    # T1 = tens digit (the black die, 1-3)
    # Per rules: yardage is "25 + T1" where T1 is the tens digit
    t1 = dice_roll // 10
    base_yards = 25 + t1  # 25 + 1, 2, or 3 = 26, 27, or 28 yards

    if 10 <= dice_roll <= 18:
        # Complete pass (25 + T1 yards downfield)
        yards = base_yards
        new_position = ball_position + yards
        if new_position >= 100:
            return PlayResult(
                result_type=ResultType.TOUCHDOWN,
                yards=100 - ball_position,
                description=f"Hail Mary COMPLETE for TOUCHDOWN! ({yards} yards)",
                touchdown=True,
                raw_result=f"Hail Mary {dice_roll}",
                dice_roll=dice_roll,
            )
        return PlayResult(
            result_type=ResultType.YARDS,
            yards=yards,
            description=f"Hail Mary COMPLETE! {yards} yards downfield",
            raw_result=f"Hail Mary {dice_roll}",
            dice_roll=dice_roll,
        )

    elif dice_roll == 19:
        # Automatic touchdown
        return PlayResult(
            result_type=ResultType.TOUCHDOWN,
            yards=100 - ball_position,
            description="Hail Mary COMPLETE for TOUCHDOWN!",
            touchdown=True,
            raw_result=f"Hail Mary {dice_roll}",
            dice_roll=dice_roll,
        )

    elif dice_roll in range(20, 24) or dice_roll in range(26, 30):
        # Interception (25 + T1 yards downfield)
        yards = base_yards
        return PlayResult(
            result_type=ResultType.INTERCEPTION,
            yards=yards,
            description=f"Hail Mary INTERCEPTED! {yards} yards downfield",
            turnover=True,
            raw_result=f"Hail Mary INT {dice_roll}",
            dice_roll=dice_roll,
        )

    elif dice_roll in [24, 25]:
        # QT - Quick Throw (need to roll again)
        return PlayResult(
            result_type=ResultType.YARDS,
            yards=0,
            description="Hail Mary - Quick Throw! Roll again.",
            raw_result=f"Hail Mary QT {dice_roll}",
            dice_roll=dice_roll,
        )

    elif 30 <= dice_roll <= 38:
        # Incomplete
        return PlayResult(
            result_type=ResultType.INCOMPLETE,
            yards=0,
            description="Hail Mary INCOMPLETE!",
            raw_result=f"Hail Mary INC {dice_roll}",
            dice_roll=dice_roll,
        )

    elif dice_roll == 39:
        # Defensive Pass Interference (25 + T1 yards downfield)
        yards = base_yards
        return PlayResult(
            result_type=ResultType.PASS_INTERFERENCE,
            yards=yards,
            description=f"Hail Mary - PASS INTERFERENCE! {yards} yards downfield",
            raw_result=f"Hail Mary PI {dice_roll}",
            dice_roll=dice_roll,
        )

    # Fallback (shouldn't happen with valid dice)
    return PlayResult(
        result_type=ResultType.INCOMPLETE,
        yards=0,
        description=f"Hail Mary - Invalid roll {dice_roll}",
        raw_result=f"Hail Mary {dice_roll}",
        dice_roll=dice_roll,
    )


def get_defense_modifier(
    chart: DefenseChart, defense_type: DefenseType, play_column: int, sub_roll: int
) -> str:
    """
    Get the defensive modifier from the defense chart.

    Args:
        chart: The defense chart
        defense_type: The defensive formation (A-F)
        play_column: The offensive play column (1-9)
        sub_roll: The sub-row within the formation (1-5)

    Returns:
        The modifier string (e.g., "(3)", "-2", "INT 27")
    """
    key = (defense_type.value, sub_roll)
    modifiers = chart.modifiers.get(key, {})
    return modifiers.get(play_column, "")


@dataclass
class ColumnResult:
    """Result from resolving a B (breakaway) or QT (QB time) column entry."""

    yards: int
    out_of_bounds: bool = False
    is_fumble: bool = False
    is_sack: bool = False


def _parse_column_value(raw: str) -> ColumnResult:
    """
    Parse a B or QT column value, handling:
    - Plain integers: "15", "-8"
    - OOB markers: "11*", "3*", "-6*", "*"
    - Fumble results: "F - 8", "F + 3", "F"

    Returns None if the value cannot be parsed.
    """
    raw = raw.strip()
    if raw == "F INC":
        raise ValueError("F INC is supported only in primary offensive passing columns")
    if not raw:
        return None

    # Check for fumble (F, F - X, F + X)
    fumble_match = re.match(r"^F\s*([+-]\s*\d+)?$", raw)
    if fumble_match:
        fumble_yards = 0
        if fumble_match.group(1):
            fumble_yards = int(fumble_match.group(1).replace(" ", ""))
        return ColumnResult(yards=fumble_yards, is_fumble=True)

    # Check for OOB marker (*)
    oob = raw.endswith("*")
    cleaned = raw.rstrip("*").strip()

    # Bare "*" with no number = 0 yards OOB
    if not cleaned:
        return ColumnResult(yards=0, out_of_bounds=True)

    try:
        return ColumnResult(yards=int(cleaned), out_of_bounds=oob)
    except ValueError:
        return None


def resolve_breakaway(chart: OffenseChart, dice_roll: int) -> ColumnResult:
    """
    Resolve a breakaway result using the B column.
    Returns a ColumnResult with yardage and out_of_bounds flag.
    """
    b_result = chart.breakaway.get(dice_roll, "")
    if b_result:
        parsed = _parse_column_value(b_result)
        if parsed is not None:
            return parsed
    # Default breakaway yardage if not found
    return ColumnResult(yards=random.randint(15, 40))


def _parse_qb_time_value(raw: str) -> ColumnResult | None:
    """Parse QT gains, preserving an explicit nonfumble zero-yard sack."""
    zero_sack = re.fullmatch(r"SACK\s+0(\*)?", raw.strip(), re.IGNORECASE)
    if zero_sack:
        return ColumnResult(yards=0, out_of_bounds=bool(zero_sack.group(1)), is_sack=True)
    return _parse_column_value(raw)


def resolve_qb_scramble(chart: OffenseChart, dice_roll: int) -> ColumnResult:
    """
    Resolve a QB scramble using the QT column.
    Handles yardage (positive = gain, negative = sack), OOB markers (*),
    and fumble results (F, F - X, F + X).
    """
    qt_result = chart.qb_time.get(dice_roll, "")
    if qt_result:
        parsed = _parse_qb_time_value(qt_result)
        if parsed is not None:
            return parsed
    # Default scramble result
    return ColumnResult(yards=random.randint(-5, 10))


def _validate_primary_passing_result(result_str: str, play_type: PlayType) -> None:
    """Reject the retained-incompletion subtype outside its supported columns."""
    if result_str.strip() == "F INC" and (
        play_type not in CHART_PLAY_TYPES or not is_passing_play(play_type)
    ):
        raise ValueError("F INC is supported only in primary offensive passing columns")


def resolve_play(
    offense_chart: TeamChart,
    defense_chart: TeamChart,
    play_type: PlayType,
    defense_type: DefenseType,
) -> PlayResult:
    """
    Resolve a play using the actual team charts and Priority Chart.

    Per Paydirt rules:
    1. Roll OFFENSIVE dice and look up result on offensive team chart
    2. Roll DEFENSIVE dice and look up result on defensive team chart
    3. Use Priority Chart to combine the two results

    Args:
        offense_chart: The offensive team's chart
        defense_chart: The defensive team's chart
        play_type: The offensive play called
        defense_type: The defensive formation

    Returns:
        PlayResult with the outcome
    """
    # Roll OFFENSIVE dice (10-39 range)
    # Black die (tens): 1,1,2,2,3,3 + Two White dice (ones): 0-5 each
    off_dice_roll, off_dice_desc = roll_chart_dice()

    # Roll DEFENSIVE dice - special Paydirt dice that sum to chart sub-row 1-5.
    def_red, def_green, sub_row = roll_defense_dice()

    # Get offensive result from offensive team's chart
    off_result_str = get_offense_result(offense_chart.offense, play_type, off_dice_roll)
    _validate_primary_passing_result(off_result_str, play_type)

    # Get defensive result from defensive team's chart
    play_column = _play_type_to_column(play_type)
    def_result_str = get_defense_modifier(defense_chart.defense, defense_type, play_column, sub_row)

    # Apply Priority Chart to combine results
    # Pass whether this is a passing play to handle BLACK results correctly
    combined = apply_priority_chart(
        off_result_str, def_result_str, is_passing_play=is_passing_play(play_type)
    )

    # Build the PlayResult based on combined outcome
    result = PlayResult(
        result_type=ResultType.YARDS,
        yards=combined.final_yards,
        description=combined.description,
        turnover=combined.is_turnover,
        touchdown=combined.is_touchdown,
        raw_result=off_result_str,
        dice_roll=off_dice_roll,
        defense_modifier=def_result_str,
        defense_dice=f"R{def_red}+G{def_green}={sub_row}",
        out_of_bounds=combined.out_of_bounds,
        retained_fumble_incompletion=combined.retained_fumble_incompletion,
    )

    # Handle special priority outcomes
    if combined.use_qt_column:
        # QT result - roll again on QT column
        qt_roll, qt_desc = roll_chart_dice()
        qt_col = resolve_qb_scramble(offense_chart.offense, qt_roll)
        result.qb_scramble_dice = qt_roll
        result.qb_scramble_yards = qt_col.yards
        if qt_col.is_fumble:
            result.yards = qt_col.yards
            result.result_type = ResultType.FUMBLE
            result.out_of_bounds = False
            result.description = (
                f"QB scramble FUMBLE at {abs(qt_col.yards)} yards (QT roll: {qt_desc})"
            )
        else:
            result.yards = qt_col.yards
            result.out_of_bounds = qt_col.out_of_bounds
            result.result_type = ResultType.SACK if qt_col.is_sack or qt_col.yards < 0 else ResultType.QB_SCRAMBLE
            if not qt_col.is_sack and qt_col.yards >= 0:
                result.description = f"QB scrambles for {qt_col.yards} yards (QT roll: {qt_desc})"
            else:
                result.description = (
                    f"QB SACKED for {abs(qt_col.yards)} yard loss (QT roll: {qt_desc})"
                )

    elif combined.use_breakaway:
        # Breakaway - offense result was "B", roll on B column for yardage
        b_roll, b_desc = roll_chart_dice()
        b_col = resolve_breakaway(offense_chart.offense, b_roll)
        result.yards = b_col.yards
        result.out_of_bounds = b_col.out_of_bounds
        result.result_type = ResultType.BREAKAWAY
        result.breakaway_dice = b_roll
        result.breakaway_yards = b_col.yards
        result.description = f"BREAKAWAY! Roll {b_desc} = {b_col.yards} yards!"

    elif combined.is_turnover:
        if combined.priority in (PriorityResult.INT, PriorityResult.D_INT):
            result.result_type = ResultType.INTERCEPTION
        else:
            result.result_type = ResultType.FUMBLE

    elif combined.is_incomplete:
        result.result_type = ResultType.INCOMPLETE
        result.description = combined.description

    elif combined.is_touchdown:
        result.result_type = ResultType.TOUCHDOWN
        result.description = "TOUCHDOWN!"

    # Check for penalties in original results (penalties always take priority)
    if off_result_str.startswith("OFF"):
        result.result_type = ResultType.PENALTY_OFFENSE
        pen_match = re.match(r"OFF\s*(\d+)", off_result_str)
        if pen_match:
            result.yards = -int(pen_match.group(1))
        result.description = f"Offensive penalty: {off_result_str}"
    elif off_result_str.startswith("DEF") or def_result_str.startswith("DEF"):
        pen_str = off_result_str if off_result_str.startswith("DEF") else def_result_str
        result.result_type = ResultType.PENALTY_DEFENSE
        pen_match = re.match(r"DEF\s*(\d+)", pen_str)
        if pen_match:
            result.yards = int(pen_match.group(1))
        # Check for X (extra yardage)
        if "X" in pen_str:
            extra = random.randint(1, 25)
            result.yards += extra
            result.description = (
                f"Defensive penalty: {pen_str} + {extra} extra = {result.yards} yards"
            )
        else:
            result.description = f"Defensive penalty: {pen_str}"
    elif off_result_str.startswith("PI"):
        result.result_type = ResultType.PASS_INTERFERENCE
        pi_match = re.match(r"PI\s*(\d+)", off_result_str)
        if pi_match:
            result.yards = int(pi_match.group(1))
        result.description = f"Pass interference: {result.yards} yards"

    # Add dice roll info to description
    result.description += f" [Off: {off_dice_desc}, Def: R{def_red}+G{def_green}={sub_row}]"

    return result


def is_passing_play(play_type: PlayType) -> bool:
    """Determine if a play type is a passing play (vs running play)."""
    passing_plays = {
        PlayType.SHORT_PASS,
        PlayType.MEDIUM_PASS,
        PlayType.LONG_PASS,
        PlayType.TE_SHORT_LONG,
        PlayType.SCREEN,  # Screen is a pass play
        PlayType.HAIL_MARY,
    }
    return play_type in passing_plays


def _play_type_to_column(play_type: PlayType) -> int:
    """Convert play type to chart column number (1-9)."""
    column_map = {
        PlayType.LINE_PLUNGE: 1,
        PlayType.OFF_TACKLE: 2,
        PlayType.END_RUN: 3,
        PlayType.DRAW: 4,
        PlayType.SCREEN: 5,
        PlayType.SHORT_PASS: 6,
        PlayType.MEDIUM_PASS: 7,
        PlayType.LONG_PASS: 8,
        PlayType.TE_SHORT_LONG: 9,
    }
    return column_map.get(play_type, 1)


def resolve_special_teams(chart: TeamChart, play_type: PlayType) -> PlayResult:
    """Resolve a special teams play (kickoff, punt, field goal)."""
    dice_roll, _dice_desc = roll_chart_dice()
    special = chart.special_teams

    if play_type == PlayType.KICKOFF:
        result_str = special.kickoff.get(dice_roll, "")
        result = parse_result_string(result_str)
        result.dice_roll = dice_roll
        if result.result_type == ResultType.YARDS or result.result_type == ResultType.INCOMPLETE:
            # Kickoff distance
            try:
                yards = int(result_str) if result_str else 65
            except ValueError:
                yards = 65
            result.yards = yards
            result.description = f"Kickoff {yards} yards"
        return result

    elif play_type == PlayType.PUNT:
        result_str = special.punt.get(dice_roll, "")
        result = parse_result_string(result_str)
        result.dice_roll = dice_roll
        return result

    elif play_type == PlayType.FIELD_GOAL:
        result_str = special.field_goal.get(dice_roll, "")
        result = parse_result_string(result_str)
        result.dice_roll = dice_roll
        return result

    return PlayResult(ResultType.INCOMPLETE, 0, "Unknown special teams play")


def _is_penalty_result(result_str: str) -> tuple[bool, str]:
    """
    Check if a result string is a penalty.

    Returns:
        (is_penalty, penalty_type) where penalty_type is "OFF", "DEF", or "PI"
    """
    if not result_str:
        return False, ""
    result_upper = result_str.upper().strip()
    if result_upper.startswith("OFF"):
        return True, "OFF"
    elif result_upper.startswith("DEF"):
        return True, "DEF"
    elif result_upper.startswith("PI"):
        return True, "PI"
    return False, ""


def _create_penalty_option(result_str: str) -> PenaltyOption:
    """Create a PenaltyOption from a penalty result string."""
    result_upper = result_str.upper().strip()

    if result_upper.startswith("PI"):
        # Pass interference
        pi_match = re.match(r"PI\s*(\d+)", result_str, re.IGNORECASE)
        yards = int(pi_match.group(1)) if pi_match else 15
        return PenaltyOption(
            penalty_type="PI",
            raw_result=result_str,
            yards=yards,
            description=f"Pass interference, {yards} yards",
            auto_first_down=True,
            is_pass_interference=True,
        )
    elif result_upper.startswith("OFF"):
        # Offensive penalty
        off_match = re.match(r"OFF\s*(\d+|S|R)", result_str, re.IGNORECASE)
        if off_match:
            val = off_match.group(1).upper()
            if val in ("S", "R"):
                yards = 5  # Placeholder - actual determined by penalty_handler
            else:
                yards = int(val)
        else:
            yards = 5
        return PenaltyOption(
            penalty_type="OFF",
            raw_result=result_str,
            yards=yards,
            description=f"Offensive penalty, {yards} yards",
        )
    elif result_upper.startswith("DEF"):
        # Defensive penalty
        def_match = re.match(r"DEF\s*(\d+|S|R)(X|Y)?", result_str, re.IGNORECASE)
        auto_first = False
        if def_match:
            val = def_match.group(1).upper()
            modifier = def_match.group(2).upper() if def_match.group(2) else None
            if val in ("S", "R"):
                yards = 5  # Placeholder
            else:
                yards = int(val)
            # Auto first down if:
            # - X modifier present (explicit), OR
            # - 15-yard penalty (per NFL rules: all 15-yard defensive penalties carry automatic first down)
            if modifier == "X" or yards >= 15:
                auto_first = True
        else:
            yards = 5
        return PenaltyOption(
            penalty_type="DEF",
            raw_result=result_str,
            yards=yards,
            description=f"Defensive penalty, {yards} yards",
            auto_first_down=auto_first,
        )

    # Fallback
    return PenaltyOption(
        penalty_type="",
        raw_result=result_str,
        yards=0,
        description=f"Unknown penalty: {result_str}",
    )


def dedupe_penalty_options(options: list[PenaltyOption]) -> list[PenaltyOption]:
    """Drop penalty options the deciding coach cannot tell apart.

    The offense rerolls after every foul, so the same chart row can come up
    more than once (a play-test roll of ``DEF 5`` twice offered two identical
    menu entries). Enforcement reads the option's own yardage and never rerolls
    it, so two options with the same type, spot and first-down status are one
    decision. The reroll log keeps every roll; only the choice list collapses.

    Distinct fouls stay separate: a different yardage, a different automatic
    first-down outcome, pass interference, or a different raw chart row (for
    example ``DEF S`` beside ``DEF 5``) all remain their own option.

    Args:
        options: Penalty options in roll order.

    Returns:
        Options in first-seen order, with indistinguishable repeats removed.
    """
    unique: list[PenaltyOption] = []
    seen: set[tuple[str, str, int, bool]] = set()
    for option in options:
        key = (
            option.penalty_type,
            option.raw_result.strip().upper(),
            option.yards,
            option.auto_first_down,
        )
        if key in seen:
            continue
        seen.add(key)
        unique.append(option)
    return unique


@dataclass
class FieldGoalResult:
    """Result of a field goal attempt with penalty handling."""

    dice_roll: int
    dice_desc: str
    raw_result: str  # The chart result (e.g., "15", "BK -8", "OFF 10")
    chart_yards: int  # Parsed yardage from chart (for success check)
    is_blocked: bool = False
    is_fumble: bool = False
    is_penalty: bool = False
    penalty_options: list[PenaltyOption] = field(default_factory=list)
    offsetting: bool = False
    offended_team: str = ""  # "offense" or "defense"
    reroll_log: list[str] = field(default_factory=list)


def field_goal_make_probability(
    special_teams_chart, distance_to_goal: int
) -> float | None:
    """
    Return the dice-weighted chance a chart converts this kick.

    Mirrors ``resolve_field_goal_with_penalties``: rows are weighted by the
    chart dice distribution (216 face combinations, not one vote per row),
    penalty rows force a reroll and are renormalized away, and blocks, snap
    fumbles, no-good and empty cells count as misses. The chart compares its
    yardage with the distance from the line of scrimmage to the goal line, not
    the statistical kick length.

    Args:
        special_teams_chart: The kicking team's special teams chart.
        distance_to_goal: Yards from the line of scrimmage to the goal line.

    Returns:
        Probability in [0, 1], or None when the chart carries no resolvable
        field-goal rows (mock or incomplete charts). Never rolls dice.
    """
    field_goal = getattr(special_teams_chart, "field_goal", None)
    if not isinstance(field_goal, Mapping):
        return None

    usable_weight = 0
    made_weight = 0
    for roll, weight in chart_roll_weights().items():
        if not weight:
            continue
        cell = (field_goal.get(roll) or "").strip()
        if cell and _is_penalty_result(cell)[0]:
            continue
        usable_weight += weight
        if not cell:
            continue
        try:
            chart_yards = int(cell)
        except ValueError:
            continue
        if chart_yards >= distance_to_goal:
            made_weight += weight

    if not usable_weight:
        return None
    return made_weight / usable_weight


def resolve_field_goal_with_penalties(special_teams_chart) -> FieldGoalResult:
    """
    Resolve a field goal attempt with full penalty procedure.

    Like normal plays, if a penalty occurs:
    - Offense rerolls until a non-penalty result
    - Collects all penalties encountered
    - Checks for offsetting penalties
    - Returns result allowing offended team to choose

    Args:
        special_teams_chart: The kicking team's special teams chart

    Returns:
        FieldGoalResult with the outcome and any penalty options
    """
    penalty_options: list[PenaltyOption] = []
    reroll_log: list[str] = []
    has_off_penalty = False
    has_def_penalty = False

    max_rerolls = 10  # Safety limit
    reroll_count = 0

    while reroll_count < max_rerolls:
        dice_roll, dice_desc = roll_chart_dice()
        fg_result = special_teams_chart.field_goal.get(dice_roll, "")

        # Check if this is a penalty result
        is_pen, pen_type = _is_penalty_result(fg_result)

        if is_pen:
            reroll_log.append(f"FG roll {dice_desc}: {fg_result} (penalty)")

            # Track who committed the penalty
            if pen_type == "OFF":
                has_off_penalty = True
            else:
                has_def_penalty = True

            penalty_options.append(_create_penalty_option(fg_result))
            reroll_count += 1
            continue
        else:
            # Non-penalty result - we're done rolling
            reroll_log.append(f"FG roll {dice_desc}: {fg_result}")
            break

    # Parse the final result
    is_blocked = "BK" in fg_result.upper()
    is_fumble = bool(re.match(r"^(?:F\s*[+-]|F SNAP (?:KEEP|LOST) 0$)",
                              fg_result, re.IGNORECASE))

    # Parse chart yards for success check
    chart_yards = 0
    if not is_blocked and not is_fumble and fg_result:
        try:
            chart_yards = int(fg_result.strip())
        except ValueError:
            chart_yards = 0

    # Determine offended team and offsetting status
    offended_team = ""
    offsetting = False

    if has_off_penalty and has_def_penalty:
        offsetting = True
        offended_team = ""
    elif has_off_penalty:
        offended_team = "defense"
    elif has_def_penalty:
        offended_team = "offense"

    return FieldGoalResult(
        dice_roll=dice_roll,
        dice_desc=dice_desc,
        raw_result=fg_result,
        chart_yards=chart_yards,
        is_blocked=is_blocked,
        is_fumble=is_fumble,
        is_penalty=len(penalty_options) > 0,
        penalty_options=dedupe_penalty_options(penalty_options),
        offsetting=offsetting,
        offended_team=offended_team,
        reroll_log=reroll_log,
    )


def resolve_play_with_penalties(
    offense_chart: TeamChart,
    defense_chart: DefenseChart,
    play_type: PlayType,
    defense_type: DefenseType,
    defer_fumble_recovery: bool = False,
) -> PenaltyChoice:
    """
    Resolve a play with full penalty procedure per Paydirt rules.

    PENALTY PROCEDURE:
    i. When a penalty occurs, the offense rolls its dice again to determine the offensive result of the
       play; the defense still uses the result of its ORIGINAL roll. These results are then combined
       according to the Priority Chart, and the offended team may accept either the result of the play
       (down counts) or the penalty yardage (down replayed).

    ii. If the offense reroll results in another penalty, the offense continues rolling until a non-penalty
        result occurs. The offended team may then accept the result of the play (down counts) or any ONE
        of the penalties (penalty yardages are not combined). If offsetting penalties have occurred,
        10 seconds elapse on the clock, but the play is cancelled and the down is replayed.

    iii. If a PI penalty is rolled, there are no further rerolls; the defensive result is cancelled and
         the final outcome of the play is an incomplete pass.

    Args:
        offense_chart: Offense team chart.
        defense_chart: Defense team chart.
        play_type: Play being resolved.
        defense_type: Selected defensive formation.
        defer_fumble_recovery: Leave a penalized fumble unresolved so the engine
            can roll recovery while presenting the penalty choice. A direct
            resolver call keeps the default immediate recovery roll.

    Returns:
        PenaltyChoice with play result and penalty options for the offended team to choose from
    """
    # Roll DEFENSIVE dice ONCE - this result is kept throughout.
    def_red, def_green, sub_row = roll_defense_dice()

    # Get defensive result from defensive team's chart
    play_column = _play_type_to_column(play_type)
    def_result_str = get_defense_modifier(defense_chart.defense, defense_type, play_column, sub_row)
    original_def_result = def_result_str
    def_dice_desc = f"R{def_red}+G{def_green}={sub_row}"

    # Track penalties encountered
    penalty_options: list[PenaltyOption] = []
    reroll_log: list[str] = []
    has_off_penalty = False
    has_def_penalty = False

    # Check if defense result is a penalty
    is_def_pen, _def_pen_type = _is_penalty_result(def_result_str)
    if is_def_pen:
        has_def_penalty = True
        penalty_options.append(_create_penalty_option(def_result_str))

    # Roll OFFENSIVE dice - may need to reroll if penalty
    max_rerolls = 10  # Safety limit
    reroll_count = 0
    off_result_str = ""
    off_dice_roll = 0
    off_dice_desc = ""

    while reroll_count < max_rerolls:
        off_dice_roll, off_dice_desc = roll_chart_dice()
        off_result_str = get_offense_result(offense_chart.offense, play_type, off_dice_roll)
        _validate_primary_passing_result(off_result_str, play_type)

        is_off_pen, off_pen_type = _is_penalty_result(off_result_str)

        if is_off_pen:
            reroll_log.append(f"Offense roll {off_dice_desc}: {off_result_str} (penalty)")

            # Check for PI - special handling, no more rerolls
            if off_pen_type == "PI":
                penalty_options.append(_create_penalty_option(off_result_str))
                # PI cancels defensive result, result is incomplete pass
                play_result = PlayResult(
                    result_type=ResultType.INCOMPLETE,
                    yards=0,
                    description=f"Pass interference - incomplete pass [Off: {off_dice_desc}, Def: {def_dice_desc}]",
                    raw_result=off_result_str,
                    dice_roll=off_dice_roll,
                    defense_modifier=def_result_str,
                    defense_dice=def_dice_desc,
                )
                # Build transaction for PI case
                off_team = offense_chart.peripheral.short_name
                pi_txn = PlayTransaction()
                pi_txn.add_event(
                    create_chart_lookup_event(
                        offense_roll=off_dice_roll,
                        offense_desc=off_dice_desc,
                        offense_result=off_result_str,
                        defense_row=def_dice_desc,
                        defense_result=def_result_str,
                        priority="PI",
                        acting_team=off_team,
                    )
                )
                return PenaltyChoice(
                    play_result=play_result,
                    penalty_options=dedupe_penalty_options(penalty_options),
                    offended_team="offense",  # Defense committed PI
                    offsetting=False,
                    is_pass_interference=True,
                    original_defense_result=original_def_result,
                    reroll_log=reroll_log,
                    transaction=pi_txn,
                )

            # Non-PI penalty - add to options and reroll
            # Track who committed the penalty:
            # - "OFF 5" on offense chart = OFFENSE committed penalty (defense offended)
            # - "DEF 5" on offense chart = DEFENSE committed penalty (offense offended)
            if off_pen_type == "OFF":
                has_off_penalty = True
            else:
                has_def_penalty = True
            penalty_options.append(_create_penalty_option(off_result_str))
            reroll_count += 1
            continue
        else:
            # Non-penalty result - we're done rolling
            reroll_log.append(f"Offense roll {off_dice_desc}: {off_result_str}")
            break

    # Now combine the final offense result with the original defense result
    # using the Priority Chart
    combined = apply_priority_chart(
        off_result_str, def_result_str, is_passing_play=is_passing_play(play_type)
    )
    if off_result_str.strip() == "F INC" and is_def_pen:
        # The foul remains an option, but declining it retains this selected
        # terminal pass, rather than interpreting penalty yardage as a gain.
        combined = apply_priority_chart(off_result_str, "0", is_passing_play=True)

    # Build transaction to capture all play events
    txn = PlayTransaction()
    off_team = offense_chart.peripheral.short_name
    def_team = (
        defense_chart.peripheral.short_name if hasattr(defense_chart, "peripheral") else "DEF"
    )

    # Add chart lookup event
    txn.add_event(
        create_chart_lookup_event(
            offense_roll=off_dice_roll,
            offense_desc=off_dice_desc,
            offense_result=off_result_str,
            defense_row=def_dice_desc,
            defense_result=def_result_str,
            priority=combined.description,
            acting_team=off_team,
        )
    )

    # Build the PlayResult based on combined outcome
    play_result = PlayResult(
        result_type=ResultType.YARDS,
        yards=combined.final_yards,
        description=combined.description,
        turnover=combined.is_turnover,
        touchdown=combined.is_touchdown,
        raw_result=off_result_str,
        dice_roll=off_dice_roll,
        defense_modifier=def_result_str,
        defense_dice=def_dice_desc,
        out_of_bounds=combined.out_of_bounds,
        retained_fumble_incompletion=combined.retained_fumble_incompletion,
    )

    # Store original offense yards before penalty override
    # When defense commits a penalty, priority chart returns penalty yards as final_yards
    # but we need the original offense result for "accept play" (decline penalty) option
    _off_category, off_yards = categorize_result(off_result_str)
    if off_yards is not None:
        play_result.offense_yards = off_yards

    # Handle special priority outcomes (QT, Breakaway, etc.)
    if combined.use_qt_column:
        qt_roll, qt_desc = roll_chart_dice()
        qt_col = resolve_qb_scramble(offense_chart.offense, qt_roll)
        play_result.qb_scramble_dice = qt_roll
        play_result.qb_scramble_yards = qt_col.yards
        if qt_col.is_fumble:
            play_result.yards = qt_col.yards
            play_result.result_type = ResultType.FUMBLE
            play_result.out_of_bounds = False
            play_result.description = (
                f"QB scramble FUMBLE at {abs(qt_col.yards)} yards (QT roll: {qt_desc})"
            )
        else:
            play_result.yards = qt_col.yards
            play_result.out_of_bounds = qt_col.out_of_bounds
            play_result.result_type = (
                ResultType.SACK if qt_col.is_sack or qt_col.yards < 0 else ResultType.QB_SCRAMBLE
            )
            if not qt_col.is_sack and qt_col.yards >= 0:
                play_result.description = (
                    f"QB scrambles for {qt_col.yards} yards (QT roll: {qt_desc})"
                )
            else:
                play_result.description = (
                    f"QB SACKED for {abs(qt_col.yards)} yard loss (QT roll: {qt_desc})"
                )

    elif combined.use_breakaway:
        b_roll, b_desc = roll_chart_dice()
        b_col = resolve_breakaway(offense_chart.offense, b_roll)
        play_result.yards = b_col.yards
        play_result.out_of_bounds = b_col.out_of_bounds
        play_result.result_type = ResultType.BREAKAWAY
        play_result.breakaway_dice = b_roll
        play_result.breakaway_yards = b_col.yards
        play_result.description = f"BREAKAWAY! Roll {b_desc} = {b_col.yards} yards!"

    elif combined.is_turnover:
        if combined.priority in (PriorityResult.INT, PriorityResult.D_INT):
            play_result.result_type = ResultType.INTERCEPTION
        else:
            # Fumble - roll for recovery NOW so outcome is known before penalty choice,
            # unless the engine will present a one-sided penalty decision and owns
            # that roll so enforcing the foul does not consume it.
            play_result.result_type = ResultType.FUMBLE
            if not (defer_fumble_recovery and (has_off_penalty != has_def_penalty)):
                recovery_roll, recovery_desc = roll_chart_dice()
                fumble_rec_range = offense_chart.peripheral.fumble_recovered_range
                offense_recovers = fumble_rec_range[0] <= recovery_roll <= fumble_rec_range[1]

                # Add fumble and recovery events to transaction
                txn.add_event(
                    create_fumble_event(
                        yards_before_fumble=combined.final_yards,
                        fumble_spot=combined.final_yards,  # Will be adjusted by game engine with ball position
                        acting_team=off_team,
                    )
                )
                txn.add_event(
                    create_recovery_event(
                        recovery_roll=recovery_roll,
                        recovery_desc=recovery_desc,
                        offense_recovers=offense_recovers,
                        recovery_range=fumble_rec_range,
                        acting_team=off_team if offense_recovers else def_team,
                    )
                )

                # Store recovery info on PlayResult
                play_result.fumble_recovery_roll = recovery_roll
                play_result.fumble_recovered = offense_recovers
                play_result.fumble_resolved = True
                play_result.turnover = not offense_recovers  # Only a turnover if defense recovers

    elif combined.is_incomplete:
        play_result.result_type = ResultType.INCOMPLETE
        play_result.description = combined.description

    elif combined.is_touchdown:
        play_result.result_type = ResultType.TOUCHDOWN
        play_result.description = "TOUCHDOWN!"

    # Add dice roll info to description
    play_result.description += f" [Off: {off_dice_desc}, Def: {def_dice_desc}]"

    # Determine offended team and offsetting status
    offended_team = ""
    offsetting = False

    if has_off_penalty and has_def_penalty:
        # Offsetting penalties
        offsetting = True
        offended_team = ""
    elif has_off_penalty:
        # Offense committed penalty - defense is offended
        offended_team = "defense"
    elif has_def_penalty:
        # Defense committed penalty - offense is offended
        offended_team = "offense"

    return PenaltyChoice(
        play_result=play_result,
        penalty_options=dedupe_penalty_options(penalty_options),
        offended_team=offended_team,
        offsetting=offsetting,
        is_pass_interference=False,
        original_defense_result=original_def_result,
        reroll_log=reroll_log,
        transaction=txn,
    )
