"""
Interactive Paydirt game for human vs computer play.
Allows player to select team and make play calls on offense and defense.
"""
from __future__ import annotations

import logging
import os
import random
import re
from collections.abc import Callable
from pathlib import Path
from typing import Optional

from .ai_analysis import create_easy_mode_helper, situational_defense_default
from .ai_save import load_ai_data
from .chart_loader import OffenseChart, TeamChart, load_team_chart
from .commentary import Commentary, get_roster
from .computer_ai import (
    ComputerAI,
    cpu_should_accept_penalty,
    cpu_should_go_for_two,
    cpu_should_onside_kick,
    create_computer_ai,
)
from .game_engine import PaydirtGameEngine, PlayOutcome
from .packaging import get_all_season_paths, get_seasons_path
from .penalty_handler import apply_half_distance_rule
from .play_events import EventType
from .play_resolver import (
    DefenseType,
    PlayType,
    ResultType,
    dedupe_penalty_options,
    is_passing_play,
)
from .priority_chart import ResultCategory, apply_priority_chart, categorize_result
from .save_game import DEFAULT_SAVE_FILE, get_save_info, load_game, save_game
from .utils import (
    clamp_ball_position,
    fg_distance,
    format_dice_roll,
    format_field_position,
    format_field_position_with_team,
    format_time,
    ordinal,
    ordinal_suffix,
    yards_to_goal,
)

# Global display mode flag (set by run_interactive_game)
COMPACT_MODE = False

# Global coach-assist panel flag (set by run_interactive_game and armed once per
# possession). Advice defaults remain active whenever a helper is present.
AI_HELPER_ENABLED = False

COACH_ASSIST_LEVELS = ("off", "hints", "full", "auto")


def resolve_coach_assist_level(
    difficulty: str, coach_assist: str | None
) -> str:
    """Resolve the independent coach-assist mode for a CLI game.

    ``None`` and ``auto`` preserve the legacy default (Easy gets full chart
    suggestions; other difficulties get none). Explicit levels override
    difficulty so hints and chart advice can be enabled independently.
    """
    legacy = "auto" if coach_assist is None else str(coach_assist).lower()
    if legacy not in COACH_ASSIST_LEVELS:
        raise ValueError(
            f"Unsupported coach assist level: {coach_assist!r}. "
            "Use off, hints, full, or auto."
        )
    if legacy != "auto":
        return legacy
    return "full" if (difficulty or "medium").lower() == "easy" else "off"


def _record_coach_assist(easy_helper, method_name: str, *args) -> None:
    """Call an optional helper observation hook without requiring a full helper."""
    recorder = getattr(easy_helper, method_name, None)
    if callable(recorder):
        recorder(*args)


def _arm_coach_assist_for_possession(
    easy_helper, is_human_offense: bool, previous_is_human_offense: bool | None
) -> bool:
    """Arm the one-shot verbose panel and reset drive streaks on a possession change."""
    global AI_HELPER_ENABLED
    if easy_helper is not None and is_human_offense != previous_is_human_offense:
        _record_coach_assist(easy_helper, "reset_drive")
        AI_HELPER_ENABLED = True
    return is_human_offense


def _show_coach_assist_panel(
    easy_helper, game, *, is_offense: bool, force: bool = False
) -> tuple[bool, str | None]:
    """Show the verbose panel once and return its offensive chart recommendation, if any."""
    global AI_HELPER_ENABLED
    if not easy_helper or (not force and not AI_HELPER_ENABLED):
        return False, None
    AI_HELPER_ENABLED = False
    recommendation = _show_easy_mode_helper(easy_helper, game, is_offense=is_offense)
    return True, recommendation


def _show_coach_assist(easy_helper, game, *, is_offense: bool, force: bool = False) -> bool:
    """Show the verbose panel once, disarming display until the next possession."""
    shown, _ = _show_coach_assist_panel(easy_helper, game, is_offense=is_offense, force=force)
    return shown


def _coach_offense_chart_default(easy_helper, state, game=None) -> str | None:
    """Return the chart play default for full coach assist on every snap."""
    if easy_helper is None or getattr(easy_helper, "coach_assist", "full") != "full":
        return None
    suggest = getattr(easy_helper, "suggest_offense_plays", None)
    if not callable(suggest):
        return None
    suggestions = suggest(
        state.down, state.yards_to_go, 3,
        ball_position=getattr(state, "ball_position", None),
        history=getattr(game, "offensive_call_history", None) if game is not None else None,
        is_home=getattr(state, "is_home_possession", None),
    )
    if not suggestions:
        return None
    return OFFENSE_CHART_KEYS.get(suggestions[0].get("play"))


def _coach_goal_line_default(easy_helper, state, game=None) -> str | None:
    """Return a goal-line run default while coach assist is active."""
    if easy_helper is None or state.down >= 4:
        return None
    if getattr(state, "ball_position", 0) < 95:
        return None
    if state.yards_to_go <= 1:
        return "Q"
    if getattr(easy_helper, "coach_assist", "full") == "full":
        suggestion = _coach_offense_chart_default(easy_helper, state, game)
        if suggestion in ("1", "2", "3", "4"):
            return suggestion
    return "1"


def _default_defense_for_prompt(
    state, easy_helper, *, use_recommendation: bool = False
) -> str:
    """Use the coach recommendation as the Enter default while assist is active."""
    suggest = getattr(easy_helper, "suggest_defense", None)
    if use_recommendation and callable(suggest):
        suggestion = suggest(state.down, state.yards_to_go)
        if suggestion in DEFENSE_PLAYS:
            return suggestion
    return situational_defense_default(state.down, state.yards_to_go)


def _called_modifiers(
    out_of_bounds: bool, in_bounds: bool, no_huddle: bool,
    call_timeout: bool, call_spike: bool,
) -> list[str]:
    """Name the pace modifiers a coach requested for this snap.

    Compact traces must separate a request from its resolved effect. An ordinary
    call returns an empty list and prints nothing extra; only requested modifiers
    are named, so an unmodified call is never confused with a paid designation.
    """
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


def _offense_call_line(
    play_type: PlayType, *, out_of_bounds: bool, in_bounds: bool,
    no_huddle: bool, call_timeout: bool, call_spike: bool,
) -> str:
    """Render the offense call with any requested modifiers appended.

    Used by both the human menu echo and the CPU ``Offense runs:`` line so the
    two display paths cannot drift (TRACE-003 / #209).
    """
    name = play_type.value.replace("_", " ").title()
    modifiers = _called_modifiers(
        out_of_bounds, in_bounds, no_huddle, call_timeout, call_spike,
    )
    if not modifiers:
        return name
    return f"{name}[{', '.join(modifiers)}]"


def analyze_team_strength(offense: OffenseChart) -> str:
    """
    Analyze a team's offensive chart to determine if they favor running or passing.

    This is a wrapper function that delegates to ComputerAI.analyze_team_strength().

    Returns:
        'run' if team is better at running
        'pass' if team is better at passing
        'balanced' if roughly equal
    """
    return ComputerAI.analyze_team_strength(offense)


# Play type display names and keys
OFFENSE_PLAYS = {
    "1": (PlayType.LINE_PLUNGE, "Line Plunge", "Short yardage power run up the middle"),
    "2": (PlayType.OFF_TACKLE, "Off Tackle", "Run between guard and tackle"),
    "3": (PlayType.END_RUN, "End Run", "Outside run around the end"),
    "4": (PlayType.DRAW, "Draw", "Delayed handoff, looks like pass"),
    "5": (PlayType.SCREEN, "Screen", "Short pass behind the line"),
    "6": (PlayType.SHORT_PASS, "Short Pass", "Quick pass, 5-10 yards"),
    "7": (PlayType.MEDIUM_PASS, "Medium Pass", "10-20 yard pass"),
    "8": (PlayType.LONG_PASS, "Long Pass", "Deep pass, 20+ yards"),
    "9": (PlayType.TE_SHORT_LONG, "TE Short/Long", "Tight end route"),
    "Q": (PlayType.QB_SNEAK, "QB Sneak", "Sneak for 1 yard - defense cannot respond"),
    "H": (PlayType.HAIL_MARY, "Hail Mary", "Desperation pass (end of half only)"),
    "P": (PlayType.PUNT, "Punt", "Kick the ball away"),
    "F": (PlayType.FIELD_GOAL, "Field Goal", "Attempt a field goal"),
}

DEFENSE_PLAYS = {
    "A": (DefenseType.STANDARD, "Standard (A)", "Balanced defense"),
    "B": (DefenseType.SHORT_YARDAGE, "Short Yardage (B)", "Goal line / short yardage"),
    "C": (DefenseType.SPREAD, "Spread (C)", "Defend against spread offense"),
    "D": (DefenseType.SHORT_PASS, "Short Pass (D)", "Defend short passes"),
    "E": (DefenseType.LONG_PASS, "Long Pass (E)", "Defend deep passes"),
    "F": (DefenseType.BLITZ, "Blitz (F)", "All-out pass rush"),
}

# Map chart-analysis play names to compact/full offensive prompt keys.
OFFENSE_CHART_KEYS = {
    "Line Plunge": "1",
    "Off Tackle": "2",
    "End Run": "3",
    "Draw": "4",
    "Screen": "5",
    "Short": "6",
    "Med": "7",
    "Long": "8",
    "T/E S/L": "9",
}

OFFENSE_DEFAULT_KEYS = frozenset((*OFFENSE_CHART_KEYS.values(), "Q"))


def clear_screen():
    """Clear the terminal screen."""
    os.system("cls" if os.name == "nt" else "clear")


# format_time is now imported from utils


def get_available_seasons() -> list[str]:
    """Find all available season directories (user + built-in)."""
    seasons_set = set()
    for seasons_path in get_all_season_paths():
        if seasons_path.exists():
            for season_dir in seasons_path.iterdir():
                if season_dir.is_dir() and season_dir.name.isdigit():
                    seasons_set.add(season_dir.name)
    return sorted(seasons_set, reverse=True)


def select_season(prompt: str = "Select Season:") -> str:
    """Let user select a season."""
    seasons = get_available_seasons()
    if not seasons:
        print("No seasons found!")
        raise SystemExit(1)

    print(f"\n{prompt}")
    print("-" * 50)
    for i, season in enumerate(seasons, 1):
        print(f"  {i}. {season}")

    while True:
        try:
            choice = input("\nEnter season number: ").strip()
            idx = int(choice) - 1
            if 0 <= idx < len(seasons):
                selected = seasons[idx]
                print(f"Selected: {selected}")
                return selected
        except ValueError:
            pass
        print("Invalid choice. Please enter a number from the list.")


def get_available_teams(season: str | None = None) -> list[tuple[str, str]]:
    """Find all available team chart directories (user + built-in)."""
    teams = []
    for seasons_path in get_all_season_paths():
        if not seasons_path.exists():
            continue
        if season:
            # Look for specific season in this path
            season_dir = seasons_path / season
            if season_dir.exists():
                season_dirs = [season_dir]
            else:
                continue
        else:
            # List all seasons
            season_dirs = sorted(seasons_path.iterdir())

        for season_dir in season_dirs:
            if season_dir.is_dir() and season_dir.name.isdigit():
                for team_dir in sorted(season_dir.iterdir()):
                    if team_dir.is_dir():
                        offense_file_new = team_dir / "offense.csv"
                        offense_file_old = team_dir / "OFFENSE-Table 1.csv"
                        if offense_file_new.exists() or offense_file_old.exists():
                            teams.append((str(team_dir), team_dir.name))

        # If we found a specific season, stop searching other paths
        if season and teams:
            break

    return teams


def select_team(prompt: str, exclude: str | None = None) -> TeamChart:
    """Let user select a team from available teams."""
    selected_season = select_season("Select Season:")
    teams = get_available_teams(selected_season)

    if not teams:
        print(f"No team charts found in {selected_season} season!")
        raise SystemExit(1)

    print(f"\n{prompt}")
    print("-" * 50)

    available = [(path, name) for path, name in teams if path != exclude]
    for i, (path, name) in enumerate(available, 1):
        print(f"  {i}. {name}")

    while True:
        try:
            choice = input("\nEnter team number: ").strip()
            idx = int(choice) - 1
            if 0 <= idx < len(available):
                path, name = available[idx]
                print(f"Selected: {name}")
                return load_team_chart(path)
        except ValueError:
            pass
        print("Invalid choice. Please enter a number from the list.")


def untimed_down_notice() -> list[str]:
    """Return the CLI banner for a period extended by an accepted kick foul.

    The engine's ``untimed_down_pending`` flag covers accepted defensive fouls
    and offsetting fouls, not only a defensive penalty, so the wording must not
    claim a defensive foul.
    """
    return [
        "\n  *** UNTIMED DOWN - Accepted foul at 0:00 ***",
        "  The quarter cannot end on an accepted defensive or offsetting foul.",
    ]


def display_game_status(game: PaydirtGameEngine, human_team: TeamChart, is_human_offense: bool):
    """Display current game status."""
    state = game.state

    # Determine team names
    if state.is_home_possession:
        off_team = state.home_chart.peripheral.short_name
        def_team = state.away_chart.peripheral.short_name
    else:
        off_team = state.away_chart.peripheral.short_name
        def_team = state.home_chart.peripheral.short_name

    # The core owns down/distance and team-relative position descriptions.
    status = game.get_status()
    field_pos = status["field_position"]
    down_str = status["down_description"]
    period = status["quarter"]
    period_label = f"Q{period}" if isinstance(period, int) else period
    if COMPACT_MODE:
        # Compact single-line status with timeouts inline with score (Option 1)
        you_marker = "*" if is_human_offense else ""
        # Get individual team scores
        away_name = state.away_chart.peripheral.short_name
        home_name = state.home_chart.peripheral.short_name
        away_score = state.away_score
        home_score = state.home_score
        away_to = state.away_timeouts
        home_to = state.home_timeouts
        print(
            f"\n{period_label} {format_time(state.time_remaining)} | {away_name} {away_score} ({away_to}) - {home_name} {home_score} ({home_to}) | {down_str} @ {field_pos} | {off_team}{you_marker} ball"
        )
    else:
        # Verbose multi-line status
        print("\n" + "=" * 70)
        print(f"  {period_label} | {format_time(state.time_remaining)} | {game.get_score_str()}")
        print("=" * 70)

        print(f"\n  Ball on: {field_pos}-yard line")
        print(f"  Down: {down_str.replace(' & ', ' and ')}")
        print(f"  Possession: {off_team}{' (YOU)' if is_human_offense else ''}")
        print(
            f"  Timeouts: {off_team} {state.offense_timeouts} | {def_team} {state.defense_timeouts}"
        )
        print()


# _ordinal is now imported from utils as ordinal_suffix
_ordinal = ordinal_suffix


_TRY_SUMMARY_TEXT = {
    "PAT": "Extra point is good.",
    "PAT no good": "Extra point is no good.",
    "2PT": "Two-point conversion is good.",
    "2PT no good": "Two-point conversion is no good.",
}


def display_box_score(game: PaydirtGameEngine, title: str = "BOX SCORE"):
    """Display a formatted box score with team statistics and scoring summary."""
    state = game.state
    away_name = state.away_chart.peripheral.short_name
    home_name = state.home_chart.peripheral.short_name
    away_stats = state.away_stats
    home_stats = state.home_stats

    periods = game.get_period_scores()
    period_names = {period["quarter"]: period["name"] for period in periods}
    name_width = max(len(away_name), len(home_name), 10)
    columns = "  ".join(f"{period['label']:>4}" for period in periods)
    header = f"  {'TEAM':<{name_width}}  |  {columns}  |  {'TOTAL':>5}  "
    width = max(58, len(header))

    print()
    print("+" + "-" * width + "+")
    print(f"|{title:^{width}}|")
    print("+" + "-" * width + "+")
    print(f"|{header:<{width}}|")
    print("|" + "-" * width + "|")
    for name, team, total in [(away_name, "away", state.away_score), (home_name, "home", state.home_score)]:
        scores = "  ".join(f"{period[team]:>4}" for period in periods)
        row = f"  {name:<{name_width}}  |  {scores}  |  {total:>5}  "
        print(f"|{row:<{width}}|")
    print("+" + "-" * width + "+")

    # Scoring Summary - NFL style with running scores
    if state.scoring_plays:
        print()
        print("+" + "-" * 70 + "+")
        print(f"|{'SCORING SUMMARY':^70}|")
        print("+" + "-" * 70 + "+")

        # Build combined scoring entries (TD + PAT combined)
        combined_plays = []
        i = 0
        while i < len(state.scoring_plays):
            play = state.scoring_plays[i]

            # Check if next play is PAT/2PT for same team (combine them)
            if play.play_type == "TD" and i + 1 < len(state.scoring_plays):
                next_play = state.scoring_plays[i + 1]
                if (
                    next_play.play_type in ["PAT", "2PT"]
                    and next_play.is_home_team == play.is_home_team
                ):
                    # Combine TD + try.
                    combined_plays.append(
                        {
                            "quarter": play.quarter,
                            "time": play.time_remaining,
                            "team": play.team,
                            "is_home": play.is_home_team,
                            "type": "Touchdown",
                            "description": play.description,
                            "pat_desc": _TRY_SUMMARY_TEXT[next_play.play_type],
                            "points": play.points + next_play.points,
                        }
                    )
                    i += 2
                    continue

            # A touchdown whose try failed has no try entry to combine with; the
            # outcome lives on the touchdown record so the row can still say so.
            if play.play_type == "TD" and play.try_result == "no good":
                combined_plays.append(
                    {
                        "quarter": play.quarter,
                        "time": play.time_remaining,
                        "team": play.team,
                        "is_home": play.is_home_team,
                        "type": "Touchdown",
                        "description": play.description,
                        "pat_desc": _TRY_SUMMARY_TEXT.get(
                            f"{play.try_kind} no good"
                        ),
                        "points": play.points,
                    }
                )
                i += 1
                continue

            # Single play (FG, Safety, missed PAT TD, etc.)
            play_type_display = {
                "TD": "Touchdown",
                "FG": "Field goal",
                "Safety": "Safety",
                "PAT": "Extra point",
                "2PT": "Two-point conversion",
                "Def 2PT": "Defensive 2-pt return",
            }.get(play.play_type, play.play_type)

            combined_plays.append(
                {
                    "quarter": play.quarter,
                    "time": play.time_remaining,
                    "team": play.team,
                    "is_home": play.is_home_team,
                    "type": play_type_display,
                    "description": play.description,
                    "pat_desc": None,
                    "points": play.points,
                }
            )
            i += 1

        # Track running score
        away_running = 0
        home_running = 0
        current_quarter = 0

        # Fixed width = 70 chars between the | characters
        WIDTH = 70

        for entry in combined_plays:
            # Quarter header with team columns
            if entry["quarter"] != current_quarter:
                current_quarter = entry["quarter"]
                q_name = period_names[current_quarter]
                # Score header line
                score_header = f"{away_name:>8}  {home_name:>8}"
                print(f"|{score_header:>{WIDTH}}|")
                # Quarter name line
                print(f"|  {q_name:<{WIDTH - 2}}|")
                print("|" + "-" * WIDTH + "|")

            # Update running score using is_home flag
            if entry["is_home"]:
                home_running += entry["points"]
            else:
                away_running += entry["points"]

            # Format time as M:SS
            minutes = int(entry["time"])
            seconds = int((entry["time"] % 1) * 60)
            time_str = f"{minutes}:{seconds:02d}"

            # Format the scoring play header line
            play_info = f"  {entry['team']} - {entry['type']} · {time_str}"
            scores = f"{away_running:>5}  {home_running:>5}"
            gap = WIDTH - len(play_info) - len(scores)
            print(f"|{play_info}{' ' * gap}{scores}|")

            # Description line
            desc = entry["description"]
            if entry["pat_desc"]:
                desc = f"{desc}. {entry['pat_desc']}"

            # Wrap long descriptions to multiple lines
            max_desc = WIDTH - 4  # 4 chars for "    " indent
            if len(desc) <= max_desc:
                print(f"|    {desc:<{WIDTH - 4}}|")
            else:
                # Word-wrap the description
                words = desc.split()
                lines = []
                current_line = ""
                for word in words:
                    if current_line and len(current_line) + 1 + len(word) > max_desc:
                        lines.append(current_line)
                        current_line = word
                    else:
                        current_line = f"{current_line} {word}" if current_line else word
                if current_line:
                    lines.append(current_line)

                for line in lines:
                    print(f"|    {line:<{WIDTH - 4}}|")
            print(f"|{' ' * WIDTH}|")

        print("+" + "-" * WIDTH + "+")
    print()

    # Team Statistics
    print("+" + "-" * 58 + "+")
    print(f"|{'TEAM STATISTICS':^58}|")
    print("+" + "-" * 58 + "+")
    print(f"|  {'':20}  |  {away_name:^12}  |  {home_name:^12}  |")
    print("|" + "-" * 58 + "|")
    print(
        f"|  {'First Downs':20}  |  {away_stats.first_downs:^12}  |  {home_stats.first_downs:^12}  |"
    )
    print(
        f"|  {'Total Yards':20}  |  {away_stats.total_yards:^12}  |  {home_stats.total_yards:^12}  |"
    )
    print(
        f"|  {'  Rushing':20}  |  {away_stats.rushing_yards:^12}  |  {home_stats.rushing_yards:^12}  |"
    )
    print(
        f"|  {'  Net Passing':20}  |  {away_stats.net_passing_yards:^12}  |  {home_stats.net_passing_yards:^12}  |"
    )
    print(
        f"|  {'  Gross Passing':20}  |  {away_stats.passing_yards:^12}  |  {home_stats.passing_yards:^12}  |"
    )
    print(
        f"|  {'Turnovers':20}  |  {away_stats.turnovers:^12}  |  {home_stats.turnovers:^12}  |"
    )
    print(
        f"|  {'  Interceptions':20}  |  {away_stats.interceptions_thrown:^12}  |  {home_stats.interceptions_thrown:^12}  |"
    )
    print(
        f"|  {'  Fumbles Lost':20}  |  {away_stats.fumbles_lost:^12}  |  {home_stats.fumbles_lost:^12}  |"
    )
    print(f"|  {'Penalties':20}  |  {away_stats.penalties:^12}  |  {home_stats.penalties:^12}  |")
    print(
        f"|  {'Penalty Yards':20}  |  {away_stats.penalty_yards:^12}  |  {home_stats.penalty_yards:^12}  |"
    )
    print(f"|  {'Sacks Allowed':20}  |  {away_stats.sacks:^12}  |  {home_stats.sacks:^12}  |")
    print(
        f"|  {'Sack Yards Lost':20}  |  {away_stats.sack_yards:^12}  |  {home_stats.sack_yards:^12}  |"
    )
    print("+" + "-" * 58 + "+")


def _get_human_offense_play_compact(
    game: PaydirtGameEngine, state, no_huddle: bool, easy_helper=None,
    *, recommended_play: str | None = None, _clock_tip_suppressed: bool = False,
) -> tuple[PlayType, bool, bool, bool, bool, bool]:
    """Compact offense menu - abbreviated display with '?' for full menu."""
    _shown, chart_recommendation = _show_coach_assist_panel(
        easy_helper, game, is_offense=True
    )
    _show_persistent_clock_tip(
        easy_helper, game, is_offense=True,
        panel_shown=_shown or _clock_tip_suppressed,
    )
    recommended_play = (
        _coach_goal_line_default(easy_helper, state, game)
        or chart_recommendation
        or _coach_offense_chart_default(easy_helper, state, game)
        or recommended_play
    )

    # Calculate default play
    if easy_helper is not None and state.down == 4:
        default_play, default_name = _fourth_down_default(game, state)
    elif recommended_play in OFFENSE_DEFAULT_KEYS:
        default_play = recommended_play
        default_name = OFFENSE_PLAYS[recommended_play][1]
    else:
        team_strength = analyze_team_strength(state.possession_team.offense)
        if state.yards_to_go <= 2:
            default_play = "1"
            default_name = "Plunge"
        elif state.yards_to_go >= 8:
            default_play = "7"
            default_name = "Med Pass"
        elif state.down == 1:
            if team_strength == "run":
                default_play = "3"
                default_name = "End Run"
            elif team_strength == "pass":
                default_play = "7"
                default_name = "Med Pass"
            else:
                default_play = "3" if random.random() < 0.5 else "7"
                default_name = "End Run" if default_play == "3" else "Med Pass"
        else:
            default_play = "3"
            default_name = "End Run"

    # Compact prompt - show Z whenever coach assist is available
    z_option = ",Z" if easy_helper else ""
    if state.down == 4:
        fg_dist = fg_distance(state.ball_position)
        if field_goal_in_range(game):
            print(f"  *** 4TH DOWN *** P=Punt, F=FG({fg_dist}yd), or go for it (1-9)")
        else:
            print(f"  *** 4TH DOWN *** P=Punt, or go for it (1-9) - FG out of range ({fg_dist}yd)")
        print(
            f"  OFF: 1-9,Q,H,S,K,P,F | N,T,/{z_option} | ?=help (Default={default_play}/{default_name})"
        )
    else:
        print(
            f"  OFF: 1-9,Q,H,S,K,P,F | N,T,/{z_option} | ?=help (Default={default_play}/{default_name})"
        )

    while True:
        choice = input("  > ").strip().upper()

        # Show full menu on '?'
        if choice == "?":
            _show_full_offense_menu(game, no_huddle, easy_helper)
            continue

        # Handle Enter for default
        if choice == "":
            choice = default_play

        # Check for modifiers
        out_of_bounds = "+" in choice
        in_bounds = "-" in choice
        choice_clean = choice.replace("+", "").replace("-", "").strip()

        if out_of_bounds and in_bounds:
            print("  Cannot use both + and -!")
            continue

        call_timeout = "T" in choice_clean
        choice_clean = choice_clean.replace("T", "").strip()

        if call_timeout:
            if state.offense_timeouts <= 0:
                print("  No timeouts remaining!")
                continue
            # If user entered just 'T' without a play, prompt for play
            if not choice_clean:
                print("  *** TIMEOUT - Now select your play (e.g., 7T for Med Pass + Timeout) ***")
                continue

        # Check for spike modifier (must be with a play, not standalone)
        call_spike = "S" in choice_clean
        choice_clean = choice_clean.replace("S", "").strip()

        # If user entered just 'S' without a play, they want standalone spike ball
        if (call_spike) and (not choice_clean):
            call_spike = False  # Reset - this is standalone spike, not modifier
                # Will be handled below by the standalone 'S' check

        # Handle choices
        if choice_clean in ["1", "2", "3", "4", "5", "6", "7", "8", "9"]:
            play_type, _, _ = OFFENSE_PLAYS[choice_clean]
            print(f"  You called: {_offense_call_line(play_type, out_of_bounds=out_of_bounds, in_bounds=in_bounds, no_huddle=no_huddle, call_timeout=call_timeout, call_spike=call_spike)}")
            if call_spike:
                print("  [SPIKE: Stop clock after play, costs a down]")
            return play_type, no_huddle, out_of_bounds, in_bounds, call_timeout, call_spike

        if choice_clean == "Q":
            play = PlayType.QB_SNEAK
            print(f"  You called: {_offense_call_line(play, out_of_bounds=False, in_bounds=False, no_huddle=no_huddle, call_timeout=call_timeout, call_spike=call_spike)}")
            if call_spike:
                print("  [SPIKE: Stop clock after play, costs a down]")
            return PlayType.QB_SNEAK, no_huddle, False, False, call_timeout, call_spike
        elif choice_clean == "H":
            play = PlayType.HAIL_MARY
            print(f"  You called: {_offense_call_line(play, out_of_bounds=False, in_bounds=False, no_huddle=no_huddle, call_timeout=call_timeout, call_spike=call_spike)}")
            if call_spike:
                print("  [SPIKE: Stop clock after play, costs a down]")
            return PlayType.HAIL_MARY, no_huddle, False, False, call_timeout, call_spike
        elif choice_clean == "S":
            play = PlayType.SPIKE_BALL
            print(f"  You called: {_offense_call_line(play, out_of_bounds=False, in_bounds=False, no_huddle=no_huddle, call_timeout=call_timeout, call_spike=False)}")
            return PlayType.SPIKE_BALL, no_huddle, False, False, call_timeout, False
        elif choice_clean == "K":
            play = PlayType.QB_KNEEL
            print(f"  You called: {_offense_call_line(play, out_of_bounds=False, in_bounds=False, no_huddle=no_huddle, call_timeout=call_timeout, call_spike=False)}")
            return PlayType.QB_KNEEL, no_huddle, False, False, call_timeout, False
        elif choice_clean == "P":
            play = PlayType.PUNT
            print(f"  You called: {_offense_call_line(play, out_of_bounds=False, in_bounds=False, no_huddle=no_huddle, call_timeout=call_timeout, call_spike=False)}")
            return PlayType.PUNT, no_huddle, False, False, call_timeout, False
        elif choice_clean == "F":
            if not field_goal_in_range(game):
                print("  Field goal is out of range from here - choose another play")
                continue
            play = PlayType.FIELD_GOAL
            print(f"  You called: {_offense_call_line(play, out_of_bounds=False, in_bounds=False, no_huddle=no_huddle, call_timeout=call_timeout, call_spike=False)}")
            return PlayType.FIELD_GOAL, no_huddle, False, False, call_timeout, False

        if choice == "N":
            new_no_huddle = not no_huddle
            if new_no_huddle:
                print("  No Huddle ON")
            else:
                print("  No Huddle OFF")
            return _get_human_offense_play_compact(game, state, new_no_huddle)

        if choice_clean == "/":
            display_box_score(game, "CURRENT STATS")
            return _get_human_offense_play_compact(
                game, state, no_huddle, easy_helper, recommended_play=recommended_play
            )

        if choice_clean == "Z":
            if easy_helper:
                _shown, chart_recommendation = _show_coach_assist_panel(
                    easy_helper, game, is_offense=True, force=True
                )
                return _get_human_offense_play_compact(
                    game, state, no_huddle, easy_helper,
                    recommended_play=chart_recommendation,
                    _clock_tip_suppressed=True,
                )
            else:
                print("  Invalid. 1-9,Q,H,S,K,P,F,N,T,W,/ or ? for help")
                return _get_human_offense_play_compact(game, state, no_huddle, easy_helper)

        if choice_clean == "W":
            # Save game - return special marker to trigger save in main loop
            return None, no_huddle, False, False, False, False

        print("  Invalid. 1-9,Q,H,S,K,P,F,N,T,W,/ or ? for help")


# A kick may be offered slightly beyond the chart's own reach. The board game
# lets a coach try a hope kick, and a player can read the chart and decide.
FIELD_GOAL_HOPE_YARDS = 5


def field_goal_chart_reach(game: PaydirtGameEngine) -> int:
    """Largest yardage in the possession team's Field Goal column (0 if none)."""
    reach = 0
    for cell in getattr(game.state.possession_team.special_teams, "field_goal", {}).values():
        try:
            reach = max(reach, int(str(cell).strip()))
        except ValueError:
            continue
    return reach


def field_goal_in_range(game: PaydirtGameEngine) -> bool:
    """Whether a kick may be offered from this spot.

    The limit is the chart's own reach plus ``FIELD_GOAL_HOPE_YARDS``, so a
    coach can attempt a long shot the chart does not strictly support. Charts
    with no Field Goal rows at all are left unrestricted.
    """
    reach = field_goal_chart_reach(game)
    if reach <= 0:
        return True
    return 100 - game.state.ball_position <= reach + FIELD_GOAL_HOPE_YARDS


def _fourth_down_default(game: PaydirtGameEngine, state) -> tuple[str, str]:
    """Return the special-teams Enter default for fourth down."""
    fg_dist = fg_distance(state.ball_position)
    if field_goal_in_range(game) and fg_dist <= 45:
        return "F", "Field Goal"
    return "P", "Punt"


def _show_full_offense_menu(
    game: PaydirtGameEngine, no_huddle: bool, easy_helper=None
):
    """Display the full offense menu (called from compact mode with '?')."""
    state = game.state
    print("\n  OFFENSIVE PLAY CALL")
    print("  " + "-" * 40)

    if state.down == 4:
        fg_dist = fg_distance(state.ball_position)
        print("\n  *** 4TH DOWN DECISION ***")
        print("    [P] PUNT              - Kick the ball away")
        if field_goal_in_range(game):
            print(f"    [F] FIELD GOAL        - {fg_dist}-yard attempt")
        else:
            print(f"    [F] Field Goal        - {fg_dist}-yard attempt (Out of range)")
        print(f"    [G] GO FOR IT         - Run a play (4th and {state.yards_to_go})")
        print()

    print("  RUNNING PLAYS:")
    for key in ["1", "2", "3", "4"]:
        _play_type, name, desc = OFFENSE_PLAYS[key]
        print(f"    [{key}] {name:15} - {desc}")

    print("\n  PASSING PLAYS:")
    for key in ["5", "6", "7", "8", "9"]:
        _play_type, name, desc = OFFENSE_PLAYS[key]
        print(f"    [{key}] {name:15} - {desc}")

    print("\n  SPECIAL PLAYS:")
    print(f"    [Q] {'QB Sneak':15} - Sneak for 1 yard (defense can't respond)")
    print(f"    [H] {'Hail Mary':15} - Desperation pass (end of half only)")
    print(f"    [S] {'Spike Ball':15} - Stop clock, waste down (saves 20 sec)")
    print(f"    [K] {'QB Kneel':15} - Run out clock (-2 yards, 40 sec)")

    if state.down < 4:
        fg_dist = fg_distance(state.ball_position)
        print("\n  SPECIAL TEAMS (early kick options):")
        print(f"    [F] {'Field Goal':15} - {fg_dist}-yard attempt")
        print(f"    [P] {'Punt':15} - Kick the ball away")

    print("\n  OPTIONS:")
    if no_huddle:
        print("    [N] EXIT No Huddle    - Return to normal offense")
    else:
        print("    [N] No Huddle         - Hurry-up offense (saves time, penalty risk)")
    print("    [T] Call Timeout      - Stop clock after this play")
    print("    [/] Stats             - View current game statistics")
    if easy_helper:
        print("    [Z] Coach Assist      - Show team identity and coaching hints")
    print("    Add '+' for Out of Bounds, '-' for In Bounds")
    print()


def get_human_offense_play(
    game: PaydirtGameEngine, no_huddle: bool = False, easy_helper=None,
    *, recommended_play: str | None = None, _clock_tip_suppressed: bool = False,
) -> tuple[PlayType, bool, bool, bool, bool, bool]:
    """
    Prompt human player to select an offensive play.

    Args:
        game: The game engine
        no_huddle: Whether No Huddle mode is currently active
        easy_helper: Optional EasyModeHelper for suggestions

    Returns:
        Tuple of (PlayType, no_huddle_for_next_play, out_of_bounds_designation, in_bounds_designation, call_timeout, call_spike)
    """
    state = game.state

    # Show No Huddle status
    if no_huddle:
        print("\n  *** NO HUDDLE OFFENSE ACTIVE ***")
        print("  (Previous play time reduced, but penalty risks increased)")

    # In compact mode, show abbreviated menu
    if COMPACT_MODE:
        return _get_human_offense_play_compact(
            game, state, no_huddle, easy_helper,
            recommended_play=recommended_play,
            _clock_tip_suppressed=_clock_tip_suppressed,
        )

    _shown, chart_recommendation = _show_coach_assist_panel(
        easy_helper, game, is_offense=True
    )
    _show_persistent_clock_tip(
        easy_helper, game, is_offense=True,
        panel_shown=_shown or _clock_tip_suppressed,
    )
    recommended_play = (
        _coach_goal_line_default(easy_helper, state, game)
        or chart_recommendation
        or _coach_offense_chart_default(easy_helper, state, game)
        or recommended_play
    )

    print("\n  OFFENSIVE PLAY CALL")
    print("  " + "-" * 40)

    # On 4th down, show special teams options FIRST and prominently
    if state.down == 4:
        print("\n  *** 4TH DOWN DECISION ***")
        print("  " + "-" * 40)

        # Calculate field goal distance
        fg_dist = fg_distance(state.ball_position)

        # Punt option
        print("    [P] PUNT              - Kick the ball away")

        # Field goal option with distance and recommendation
        if field_goal_in_range(game):
            if fg_dist <= 35:
                fg_note = "(Good range)"
            elif fg_dist <= 45:
                fg_note = "(Makeable)"
            elif fg_dist <= 55:
                fg_note = "(Long - risky)"
            else:
                fg_note = "(Very long - low %)"
            print(f"    [F] FIELD GOAL        - {fg_dist}-yard attempt {fg_note}")
        else:
            print(f"    [F] Field Goal        - {fg_dist}-yard attempt (Out of range)")

        # Go for it option
        print(f"    [G] GO FOR IT         - Run a play (4th and {state.yards_to_go})")

        # Determine default based on field position
        default_4th, default_4th_name = _fourth_down_default(game, state)

        print("\n  " + "-" * 40)
        print(f"  [Enter] = {default_4th_name} (default)")

        while True:
            choice = input("\n  Your 4th down decision (P/F/G/T): ").strip().upper()

            # Handle Enter for default
            if choice == "":
                choice = default_4th

            if choice == "P":
                return PlayType.PUNT, no_huddle, False, False, False, False
            elif choice == "F":
                if not field_goal_in_range(game):
                    print("  Field goal is out of range from here - choose another play")
                    continue
                return PlayType.FIELD_GOAL, no_huddle, False, False, False, False
            elif choice == "T":
                # Call timeout before the play
                if state.offense_timeouts > 0:
                    print("  *** TIMEOUT CALLED ***")
                    return (
                        PlayType.PUNT,
                        no_huddle,
                        False,
                        False,
                        True,
                        False,
                    )  # Will be handled specially
                else:
                    print("  No timeouts remaining!")
                    continue
            elif choice == "G":
                # Fall through to regular play selection
                break
            else:
                print("  Enter P (Punt), F (Field Goal), G (Go for it), or T (Timeout)")

        print("\n  Select your play to go for it:")

    # Show running plays
    print("  RUNNING PLAYS:")
    for key in ["1", "2", "3", "4"]:
        play_type, name, desc = OFFENSE_PLAYS[key]
        print(f"    [{key}] {name:15} - {desc}")

    # Show passing plays
    print("\n  PASSING PLAYS:")
    for key in ["5", "6", "7", "8", "9"]:
        play_type, name, desc = OFFENSE_PLAYS[key]
        print(f"    [{key}] {name:15} - {desc}")

    # Show special plays
    print("\n  SPECIAL PLAYS:")
    print(f"    [Q] {'QB Sneak':15} - Sneak for 1 yard (defense can't respond)")
    print(f"    [H] {'Hail Mary':15} - Desperation pass (end of half only)")
    print(f"    [S] {'Spike Ball':15} - Stop clock, waste down (saves 20 sec)")
    print(f"    [K] {'QB Kneel':15} - Run out clock (-2 yards, 40 sec)")

    # Show FG/Punt options on non-4th down (for strategic kicks or time pressure)
    if state.down < 4:
        fg_dist = fg_distance(state.ball_position)
        print("\n  SPECIAL TEAMS (early kick options):")
        print(f"    [F] {'Field Goal':15} - {fg_dist}-yard attempt")
        print(f"    [P] {'Punt':15} - Kick the ball away")

    # Show No Huddle toggle option and timeout
    print("\n  OPTIONS:")
    if no_huddle:
        print("    [N] EXIT No Huddle    - Return to normal offense")
    else:
        print("    [N] No Huddle         - Hurry-up offense (saves time, penalty risk)")
    print(
        f"    [T] Call Timeout      - Stop clock after this play ({state.offense_timeouts} remaining)"
    )
    print("    [/] Stats             - View current game statistics")
    if easy_helper:
        print("    [Z] Coach Assist      - Show team identity and coaching hints")
    print("    Add '+' for Out of Bounds (e.g., '5+' = stops clock, costs 5 yards)")
    print("    Add '-' for In Bounds (e.g., '5-' = keeps clock running, costs 5 yards)")
    print("    Add 'S' for Spike (e.g., '7S' = pass + spike to stop clock)")

    # Suggest a default play based on the displayed chart recommendation or legacy situation
    if recommended_play in OFFENSE_DEFAULT_KEYS:
        default_play = recommended_play
        default_name = OFFENSE_PLAYS[recommended_play][1]
    else:
        team_strength = analyze_team_strength(state.possession_team.offense)

        if state.yards_to_go <= 2:
            # Short yardage - always recommend run
            default_play = "1"  # Line Plunge for short yardage
            default_name = "Line Plunge"
        elif state.yards_to_go >= 8:
            # Long yardage - pass is usually best, but consider team strength
            default_play = "7"  # Medium Pass for long yardage
            default_name = "Medium Pass"
        elif state.down == 1:
            # First down with medium distance - recommend based on team strength
            if team_strength == "run":
                default_play = "3"  # End Run for run-heavy teams
                default_name = "End Run"
            elif team_strength == "pass":
                default_play = "7"  # Medium Pass for pass-heavy teams
                default_name = "Medium Pass"
            else:
                # Balanced team - mix it up randomly
                if random.random() < 0.5:
                    default_play = "3"
                    default_name = "End Run"
                else:
                    default_play = "7"
                    default_name = "Medium Pass"
        else:
            # 2nd/3rd down with medium distance
            default_play = "3"  # End Run for medium situations
            default_name = "End Run"

    print(f"\n  [Enter] = {default_name} (default)")

    while True:
        choice = input("\n  Your play call: ").strip().upper()

        # Handle Enter for default
        if choice == "":
            choice = default_play

        # Check for Out of Bounds (+) or In Bounds (-) modifier
        out_of_bounds = "+" in choice
        in_bounds = "-" in choice
        choice_clean = choice.replace("+", "").replace("-", "").strip()

        # Can't have both modifiers
        if out_of_bounds and in_bounds:
            print("  Cannot use both + and - modifiers!")
            continue

        # Check for timeout
        call_timeout = "T" in choice_clean
        choice_clean = choice_clean.replace("T", "").strip()

        if call_timeout:
            if state.offense_timeouts <= 0:
                print("  No timeouts remaining!")
                continue
            # If user entered just 'T' without a play, prompt for play
            if not choice_clean:
                print("  *** TIMEOUT - Now select your play (e.g., 7T for Med Pass + Timeout) ***")
                continue
            print("  *** TIMEOUT WILL BE CALLED AFTER THIS PLAY ***")

        # Check for spike modifier (must be with a play, not standalone)
        call_spike = "S" in choice_clean
        choice_clean = choice_clean.replace("S", "").strip()

        # If user entered just 'S' without a play, they want standalone spike ball
        if (call_spike) and (not choice_clean):
            call_spike = False  # Reset - this is standalone spike, not modifier
                # Will be handled below by the standalone 'S' check

        if choice_clean in ["1", "2", "3", "4", "5", "6", "7", "8", "9"]:
            play_type, name, _ = OFFENSE_PLAYS[choice_clean]
            if out_of_bounds:
                print(f"  [OUT OF BOUNDS: {name} - guarantees 10-sec, costs 5 yards]")
            elif in_bounds:
                print(f"  [IN BOUNDS: {name} - keeps clock running, costs 5 yards]")
            if call_spike:
                print("  [SPIKE: Stop clock after play, costs a down]")
            return play_type, no_huddle, out_of_bounds, in_bounds, call_timeout, call_spike

        # Special plays (with optional +/- modifier)
        if choice_clean == "Q":
            if out_of_bounds or in_bounds:
                print("  QB Sneak has no sideline designation; it ignores + and -")
            if call_spike:
                print("  [SPIKE: Stop clock after play, costs a down]")
            return PlayType.QB_SNEAK, no_huddle, False, False, call_timeout, call_spike
        elif choice_clean == "H":
            if out_of_bounds or in_bounds:
                print("  Hail Mary has no sideline designation; it ignores + and -")
            if call_spike:
                print("  [SPIKE: Stop clock after play, costs a down]")
            return PlayType.HAIL_MARY, no_huddle, False, False, call_timeout, call_spike
        elif choice_clean == "S":
            # Spike ball doesn't need modifiers - it's already a clock-stopper
            return PlayType.SPIKE_BALL, no_huddle, False, False, call_timeout, False
        elif choice_clean == "K":
            # QB Kneel doesn't need modifiers - it's already a clock-killer
            return PlayType.QB_KNEEL, no_huddle, False, False, call_timeout, False

        # No Huddle toggle
        if choice == "N":
            new_no_huddle = not no_huddle
            if new_no_huddle:
                print("\n  *** NO HUDDLE OFFENSE ACTIVATED ***")
                print("  Benefits: Previous play counts as 20 sec instead of 40 sec")
                print("  Risks: Penalties may become bad snaps or false starts")
            else:
                print("\n  *** RETURNING TO NORMAL OFFENSE ***")
            return get_human_offense_play(
                game, new_no_huddle, easy_helper, recommended_play=recommended_play
            )

        # Coach assist toggle
        if choice_clean == "Z":
            if easy_helper:
                _shown, chart_recommendation = _show_coach_assist_panel(
                    easy_helper, game, is_offense=True, force=True
                )
                recommended_play = chart_recommendation
            return get_human_offense_play(
                game, no_huddle, easy_helper, recommended_play=recommended_play,
                _clock_tip_suppressed=True,
            )

        # Stats request
        if choice_clean == "/":
            display_box_score(game, "CURRENT STATS")
            return get_human_offense_play(
                game, no_huddle, easy_helper, recommended_play=recommended_play
            )

        # Allow P and F on any down (strategic kicks, time pressure, etc.)
        if choice_clean == "P":
            # Punt cannot use modifiers
            return PlayType.PUNT, no_huddle, False, False, call_timeout, False
        elif choice_clean == "F":
            if out_of_bounds or in_bounds:
                print("  Field goals have no sideline designation; they ignore + and -")
            return PlayType.FIELD_GOAL, no_huddle, False, False, call_timeout, False

        print("  Invalid choice. Enter 1-9, Q, H, S, K, N, T, P, F (add '+'/'-' for OOB/IB)")


def get_punt_options(game: PaydirtGameEngine) -> tuple[bool, int]:
    """
    Prompt human player for advanced punt options.

    Per advanced rules:
    - Short-Drop: If LOS is inside 5-yard line, defenders get Free All-Out Kick Rush,
      all * and † are deleted, minus yardage returns become 0
    - Coffin-Corner: Can subtract yardage from punt before dice roll.
      If 15+ yards subtracted, punt is automatic out of bounds (no return)

    Returns:
        Tuple of (short_drop: bool, coffin_corner_yards: int)
    """
    state = game.state
    field_pos = state.ball_position  # 0=own goal, 100=opponent goal

    # Short-drop punt is mandatory inside opponent's 5-yard line (position >= 95)
    is_short_drop_mandatory = field_pos >= 95
    is_short_drop_available = field_pos >= 95

    # If short-drop is mandatory, return it directly without prompting
    if is_short_drop_mandatory:
        print("\n  >> Short-Drop Punt (mandatory inside 5)")
        print("     Defenders will get Free All-Out Kick Rush")
        return (True, 0)

    print("\n  PUNT OPTIONS:")
    print("  " + "-" * 40)
    print("    [1] Normal Punt (default)")

    options = ["1", ""]  # Empty string for default

    if is_short_drop_available:
        print("    [2] Short-Drop Punt (from inside 5-yard line)")
        print("        - Defenders get Free All-Out Kick Rush")
        print("        - All * and † markers deleted")
        print("        - Minus returns become 0 yards")
        options.append("2")
    else:
        print("    [2] Coffin-Corner Punt (specify yards to subtract)")
        options.append("2")

    print(f"\n  Current: Ball at {state.field_position_str()}")

    while True:
        choice = input("\n  Select punt option (Enter for 1): ").strip().upper()

        # Handle default (just Enter)
        if choice == "":
            choice = "1"

        if choice not in options:
            print("  Invalid choice.")
            continue

        if choice == "1":
            # Normal punt
            return (False, 0)

        if choice == "2":
            if is_short_drop_available:
                # Short-drop punt
                print("\n  >> Short-Drop Punt selected")
                print("     Defenders will get Free All-Out Kick Rush")
                return (True, 0)
            else:
                # Coffin corner - ask how many yards to subtract
                while True:
                    try:
                        yards_str = input("  Yards to subtract (0-25): ").strip()
                        yards = int(yards_str)
                        if 0 <= yards <= 25:
                            break
                        print("  Enter a number between 0 and 25")
                    except ValueError:
                        print("  Enter a valid number")

                if yards >= 15:
                    print(f"\n  >> Coffin-Corner Punt: {yards} yards subtracted")
                    print("     Punt will be automatic out of bounds (no return)")
                elif yards > 0:
                    print(f"\n  >> Coffin-Corner Punt: {yards} yards subtracted")
                else:
                    print("\n  >> Normal Punt (0 yards subtracted)")

                return (False, yards)

            return (False, yards)


def get_human_offense_play_for_conversion(game: PaydirtGameEngine) -> PlayType:
    """Prompt human player to select a play for 2-point conversion."""
    print("  " + "-" * 40)

    # Show running plays
    print("  RUNNING PLAYS:")
    for key in ["1", "2", "3", "4"]:
        play_type, name, desc = OFFENSE_PLAYS[key]
        print(f"    [{key}] {name:15} - {desc}")

    # Show passing plays
    print("\n  PASSING PLAYS:")
    for key in ["5", "6", "7", "8", "9"]:
        play_type, name, desc = OFFENSE_PLAYS[key]
        print(f"    [{key}] {name:15} - {desc}")

    while True:
        choice = input("\n  Your 2-point play: ").strip().upper()

        if choice in ["1", "2", "3", "4", "5", "6", "7", "8", "9"]:
            play_type, name, _ = OFFENSE_PLAYS[choice]
            return play_type

        print("  Invalid choice. Enter a number 1-9.")


def get_kickoff_choice(
    game: PaydirtGameEngine, is_human_kicking: bool, ai: ComputerAI = None
) -> bool:
    """
    Get kickoff choice - regular or onside.

    Args:
        game: The game engine
        is_human_kicking: True if human is the kicking team
        ai: Computer AI for CPU decisions

    Returns:
        True for onside kick, False for regular kickoff
    """
    if is_human_kicking:
        # Human chooses
        print("\n  *** KICKOFF ***")
        print("  " + "-" * 40)
        print("    [K] Regular kickoff - DEFAULT")
        print("    [O] Onside kick (risky - recover on roll 13-20)")

        choice = input("\n  Your choice (K or O, Enter for regular): ").strip().upper()
        return choice == "O"
    else:
        # CPU decides - only attempt onside kick in desperation
        return cpu_should_onside_kick(game, ai)


def _coach_assist_clock_context(
    game: PaydirtGameEngine, is_offense: bool
) -> tuple[int, int]:
    """Return the human team's score differential and remaining timeouts."""
    state = game.state
    if state.is_home_possession:
        possession_score_diff = state.home_score - state.away_score
    else:
        possession_score_diff = state.away_score - state.home_score
    score_diff = possession_score_diff if is_offense else -possession_score_diff
    timeouts_remaining = (
        state.offense_timeouts if is_offense else state.defense_timeouts
    )
    return score_diff, timeouts_remaining


def _show_persistent_clock_tip(
    easy_helper, game: PaydirtGameEngine, *, is_offense: bool,
    panel_shown: bool = False,
) -> None:
    """Show concise clock guidance after the one-shot verbose panel hides."""
    if panel_shown or easy_helper is None:
        return
    get_clock_advice = getattr(easy_helper, "get_clock_advice", None)
    if not callable(get_clock_advice):
        return
    state = game.state
    score_diff, timeouts_remaining = _coach_assist_clock_context(game, is_offense)
    advice = get_clock_advice(
        state.quarter, state.time_remaining, score_diff,
        timeouts_remaining=timeouts_remaining, is_offense=is_offense,
    )
    if advice:
        print(f"\n  Tip: {advice}")


def _show_easy_mode_helper(
    helper, game: PaydirtGameEngine, is_offense: bool, level=None
) -> str | None:
    """Show coach-assist identity scouting and return any chart play default."""
    state = game.state
    display_level = level or getattr(helper, "coach_assist", "full")
    scouting = helper.scouting_tip(is_offense) if hasattr(helper, "scouting_tip") else ""
    score_diff, timeouts_remaining = _coach_assist_clock_context(game, is_offense)

    if display_level == "hints":
        print("\n  === COACH ASSIST (Team Identity & Scouting) ===")
        print("  " + "-" * 40)
        if scouting:
            for line in scouting.split(" | "):
                print(f"    {line}")
        else:
            print("    No team-specific tendency profile; use the situation and chart.")
        if is_offense:
            advice = helper.get_situation_advice(
                state.down, state.yards_to_go, state.quarter,
                state.time_remaining, score_diff,
                timeouts_remaining=timeouts_remaining,
                is_offense=True,
                ball_position=state.ball_position,
            ) if hasattr(helper, "get_situation_advice") else ""
            if advice:
                print(f"\n  Tip: {advice}")
        else:
            observed = helper.observed_offense_tip(
                state.down, state.yards_to_go
            ) if hasattr(helper, "observed_offense_tip") else ""
            if observed:
                print(f"    {observed}")
            warning = helper.warn_danger(state.down, state.yards_to_go)
            if warning:
                print(f"\n  {warning}")
            advice = helper.get_situation_advice(
                state.down, state.yards_to_go, state.quarter,
                state.time_remaining, score_diff,
                timeouts_remaining=timeouts_remaining,
                is_offense=False,
                ball_position=state.ball_position,
            ) if hasattr(helper, "get_situation_advice") else ""
            if advice:
                print(f"\n  Tip: {advice}")
        return None

    if scouting:
        print("\n  === COACH ASSIST (Team Identity & Scouting) ===")
        print("  " + "-" * 40)
        for line in scouting.split(" | "):
            print(f"    {line}")

    if is_offense:
        suggestions = helper.suggest_offense_plays(
            state.down, state.yards_to_go, 3, ball_position=state.ball_position,
            history=getattr(game, "offensive_call_history", None),
            is_home=getattr(state, "is_home_possession", None),
        )
        recommendation = (
            OFFENSE_CHART_KEYS.get(suggestions[0]["play"]) if suggestions else None
        )
        print("\n  === COACH ASSIST (Play Suggestions) ===")
        print("  Numeric chart estimates, not conversion odds against a defense.")
        print("  Ordering favors your team identity and avoids repeating recent calls.")
        print("  Excluded: penalties, turnovers, breakaways, symbolic results, and missing rows.")
        print("  " + "-" * 40)
        for i, s in enumerate(suggestions, 1):
            print(
                f"    {i}. {s['play']} - target {s['target_yards']} yd: {s['target_rate']:.0f}%, "
                f"{s['success_rate']:.0f}% positive gain, {s['avg_yards']:.1f} avg yd, "
                f"{s['coverage']:.0%} coverage"
            )
            print(f"       {s['explanation']}")
        if not suggestions:
            print("    Not enough numeric chart data for recommendations.")
        tip = helper.get_situation_tip(
            state.down, state.yards_to_go, state.quarter,
            state.time_remaining, score_diff,
            timeouts_remaining=timeouts_remaining,
            is_offense=True,
            ball_position=state.ball_position,
        )
        if tip:
            print(f"\n  Tip: {tip}")
        return recommendation
    else:
        observed = helper.observed_offense_tip(
            state.down, state.yards_to_go
        ) if hasattr(helper, "observed_offense_tip") else ""
        if observed:
            print(f"    {observed}")

        # Show warning if any
        warning = helper.warn_danger(state.down, state.yards_to_go)
        if warning:
            print(f"\n  {warning}")
        advice = helper.get_situation_advice(
            state.down, state.yards_to_go, state.quarter,
            state.time_remaining, score_diff,
            timeouts_remaining=timeouts_remaining,
            is_offense=False,
            ball_position=state.ball_position,
        ) if hasattr(helper, "get_situation_advice") else ""
        if advice:
            print(f"\n  Tip: {advice}")
        return None


def _get_human_defense_play_compact(
    game: PaydirtGameEngine, state, easy_helper=None, *,
    use_recommendation: bool = False, _clock_tip_suppressed: bool = False,
) -> tuple[DefenseType, bool]:
    """Compact defense menu - abbreviated display with '?' for full menu."""
    panel_shown = _show_coach_assist(easy_helper, game, is_offense=False)
    _show_persistent_clock_tip(
        easy_helper, game, is_offense=False,
        panel_shown=panel_shown or _clock_tip_suppressed,
    )
    use_recommendation = use_recommendation or bool(easy_helper)

    default_def = _default_defense_for_prompt(
        state, easy_helper, use_recommendation=use_recommendation
    )
    default_name = DEFENSE_PLAYS[default_def][1].split(" (")[0]

    # Show Z whenever coach assist is available
    z_option = ",Z" if easy_helper else ""
    print(f"  DEF: A-F | T,W{z_option},/ | ?=help (Default={default_def}/{default_name})")

    while True:
        choice = input("  > ").strip().upper()

        # Show full menu on '?'
        if choice == "?":
            _show_full_defense_menu(state, easy_helper)
            continue

        # Handle Enter for default
        if choice == "":
            choice = default_def

        call_timeout = "T" in choice
        choice_clean = choice.replace("T", "").strip()

        if call_timeout and not choice_clean:
            if state.defense_timeouts <= 0:
                print("  No timeouts!")
                continue
            print("  Timeout - now pick defense (A-F):")
            continue

        if call_timeout and state.defense_timeouts <= 0:
            print("  No timeouts!")
            continue

        if choice_clean == "/":
            display_box_score(game, "CURRENT STATS")
            return _get_human_defense_play_compact(
                game, state, easy_helper, use_recommendation=use_recommendation
            )

        if choice_clean == "Z":
            if easy_helper:
                _show_coach_assist(easy_helper, game, is_offense=False, force=True)
                return _get_human_defense_play_compact(
                    game, state, easy_helper, use_recommendation=True,
                    _clock_tip_suppressed=True,
                )
            else:
                print("  Invalid. A-F, T, / or ? for help")
                return _get_human_defense_play_compact(
                    game, state, easy_helper, use_recommendation=use_recommendation
                )

        if choice_clean == "W":
            # Save game - return special marker to trigger save in main loop
            return None, False

        if choice_clean in DEFENSE_PLAYS:
            def_type, _name, _ = DEFENSE_PLAYS[choice_clean]
            return def_type, call_timeout

        print("  Invalid. A-F, T, W, / or ? for help")


def _show_full_defense_menu(state, easy_helper=None):
    """Display the full defense menu (called from compact mode with '?')."""
    print("\n  DEFENSIVE FORMATION")
    print("  " + "-" * 40)

    if state.yards_to_go <= 2:
        print("  Situation: Short yardage - expect a run")
    elif state.down >= 2 and state.yards_to_go >= 8:
        print("  Situation: Long yardage - expect a pass")
    elif state.down == 4 and state.ball_position >= 55:
        print("  Situation: Field goal range - they may kick")
    elif state.down == 1:
        print("  Situation: First down - balanced attack likely")

    print()
    for key in ["A", "B", "C", "D", "E", "F"]:
        _def_type, name, desc = DEFENSE_PLAYS[key]
        print(f"    [{key}] {name:20} - {desc}")

    print("\n    [T] Call Timeout      - Stop clock after this play")
    print("    [/] Stats             - View current game statistics")
    if easy_helper:
        print("    [Z] Coach Assist      - Show team identity and coaching hints")
    print()


def get_human_defense_play(
    game: PaydirtGameEngine, easy_helper=None, *,
    use_recommendation: bool = False, _clock_tip_suppressed: bool = False,
) -> tuple[DefenseType, bool]:
    """
    Prompt human player to select a defensive formation.

    Returns:
        Tuple of (DefenseType, call_timeout)
    """
    state = game.state

    # In compact mode, show abbreviated menu
    if COMPACT_MODE:
        return _get_human_defense_play_compact(
            game, state, easy_helper,
            use_recommendation=use_recommendation,
            _clock_tip_suppressed=_clock_tip_suppressed,
        )

    panel_shown = _show_coach_assist(easy_helper, game, is_offense=False)
    _show_persistent_clock_tip(
        easy_helper, game, is_offense=False,
        panel_shown=panel_shown or _clock_tip_suppressed,
    )
    use_recommendation = use_recommendation or bool(easy_helper)

    print("\n  DEFENSIVE FORMATION")
    print("  " + "-" * 40)

    # Provide situational advice
    if state.yards_to_go <= 2:
        print("  Situation: Short yardage - expect a run")
    elif state.down >= 2 and state.yards_to_go >= 8:
        # Long yardage only applies on 2nd down or later (1st and 10 is standard)
        print("  Situation: Long yardage - expect a pass")
    elif state.down == 4 and state.ball_position >= 55:
        print("  Situation: Field goal range - they may kick")
    elif state.down == 1:
        print("  Situation: First down - balanced attack likely")

    print()
    for key in ["A", "B", "C", "D", "E", "F"]:
        def_type, name, desc = DEFENSE_PLAYS[key]
        print(f"    [{key}] {name:20} - {desc}")

    print(
        f"\n    [T] Call Timeout      - Stop clock after this play ({state.defense_timeouts} remaining)"
    )
    print("    [/] Stats             - View current game statistics")
    if easy_helper:
        print("    [Z] Coach Assist      - Show team identity and coaching hints")

    default_def = _default_defense_for_prompt(
        state, easy_helper, use_recommendation=use_recommendation
    )
    default_name = DEFENSE_PLAYS[default_def][1]

    print(f"\n  [Enter] = {default_name} (default)")

    while True:
        choice = input("\n  Your defensive call: ").strip().upper()

        # Handle Enter for default
        if choice == "":
            choice = default_def

        # Check for timeout modifier
        call_timeout = "T" in choice
        choice_clean = choice.replace("T", "").strip()

        if call_timeout and not choice_clean:
            # Just 'T' alone - need to also pick a defense
            if state.defense_timeouts <= 0:
                print("  No timeouts remaining!")
                continue
            print("  *** TIMEOUT WILL BE CALLED AFTER THIS PLAY ***")
            print("  Now select your defensive formation (A-F):")
            continue

        if call_timeout:
            if state.defense_timeouts <= 0:
                print("  No timeouts remaining!")
                continue
            print("  *** TIMEOUT WILL BE CALLED AFTER THIS PLAY ***")

        # Stats request
        if choice_clean == "/":
            display_box_score(game, "CURRENT STATS")
            return get_human_defense_play(
                game, easy_helper, use_recommendation=use_recommendation
            )

        # Coach assist toggle (available whenever a helper is present)
        if choice_clean == "Z":
            if easy_helper:
                _show_coach_assist(easy_helper, game, is_offense=False, force=True)
            return get_human_defense_play(
                game, easy_helper, use_recommendation=bool(easy_helper),
                _clock_tip_suppressed=True,
            )

        if choice_clean == "W":
            # Save game - return special marker to trigger save in main loop
            return None, False

        if choice_clean in DEFENSE_PLAYS:
            def_type, name, _ = DEFENSE_PLAYS[choice_clean]
            return def_type, call_timeout

        print(
            "  Invalid choice. Enter A, B, C, D, E, F, T, or / for stats (add T for timeout, e.g., 'AT')"
        )


def computer_select_offense(game: PaydirtGameEngine, ai: ComputerAI = None) -> PlayType:
    """Computer AI selects an offensive play using situational intelligence."""
    if ai is None:
        ai = ComputerAI(aggression=0.5, ai_behavior=game.season_rules.ai_behavior)
    return ai.select_offense(game)


def computer_select_defense(game: PaydirtGameEngine, ai: ComputerAI = None) -> DefenseType:
    """Computer AI selects a defensive formation using situational intelligence."""
    if ai is None:
        ai = ComputerAI(aggression=0.5, ai_behavior=game.season_rules.ai_behavior)
    return ai.select_defense(game)


def _tendency_summary_rows(tracker):
    """Return labeled tendency bands without presenting exemplars as exact spots.

    ``get_tendency`` deliberately aggregates by documented band. The postgame
    report must name that aggregation rather than print its exemplar distance
    as if it were an exact first-and-10 or third-and-5 sample.
    """
    bands = (
        (1, 10, "1st down (any distance)"),
        (2, 7, "2nd & 7+"),
        (3, 5, "3rd & 4-6"),
        (4, 3, "4th & 1-3"),
    )
    return [
        (label, tracker.get_tendency(down, distance))
        for down, distance, label in bands
    ]


_MISS_DIRECTION_BY_ROLL_REMAINDER = ("WIDE LEFT", "WIDE RIGHT", "WIDE LEFT", "SHORT")
_MISS_DIRECTION_BY_ROLL_REMAINDER_NO_SHORT = ("WIDE LEFT", "WIDE RIGHT", "WIDE LEFT", "WIDE RIGHT")


def field_goal_miss_reason(
    *, dice_roll: int, chart_result: str, distance_to_goal: int
) -> tuple[str, str]:
    """Describe why a field goal missed.

    Returns ``(reason, detail)``. ``reason`` is one of ``WIDE LEFT``,
    ``WIDE RIGHT`` or ``SHORT``; ``detail`` is an optional extra sentence that is
    only filled in when the chart cell carries a real yardage shortfall.

    The direction is derived from the resolving dice roll, so replaying the same
    roll produces the same text and no extra random draws are made.
    """
    cell = (chart_result or "").strip().upper()
    roll = int(dice_roll or 0)

    if cell == "NG" or not cell:
        return _MISS_DIRECTION_BY_ROLL_REMAINDER[roll % 4], ""

    try:
        chart_yards = int(cell)
    except ValueError:
        return _MISS_DIRECTION_BY_ROLL_REMAINDER[roll % 4], ""

    shortfall = max(0, distance_to_goal - chart_yards)
    if shortfall <= 0:
        return _MISS_DIRECTION_BY_ROLL_REMAINDER_NO_SHORT[roll % 4], ""
    return "SHORT", f"Kick reached {chart_yards}, short of the {distance_to_goal} needed."

def display_play_result(
    game: PaydirtGameEngine,
    outcome,
    play_type: PlayType,
    def_type: DefenseType,
    human_team: TeamChart,
    offense_was_home: bool | None = None,
):
    """Display the detailed play result with colorful commentary.

    Args:
        game: The game engine
        outcome: The play outcome
        play_type: The type of play called
        def_type: The defensive formation
        human_team: The human player's team chart
        offense_was_home: Whether home team was on offense BEFORE the play.
                         This is needed because possession may change during the play
                         (turnover, turnover on downs, punt, etc.)
    """
    state = game.state
    # The engine explanation already tells the offensive recovery/advance story.
    explained_offensive_fumble = (
        outcome.result.result_type == ResultType.FUMBLE
        and outcome.result.fumble_recovered
        and bool(outcome.result.rule_explanation)
    )

    # If a penalty was applied, show simplified penalty result instead of play details
    if getattr(outcome, "penalty_applied", False):
        if COMPACT_MODE:
            first_down_marker = (" FIRST DOWN!" if outcome.first_down
                                 and "FIRST DOWN" not in outcome.description.upper() else "")
            print(
                f"► PENALTY: {outcome.description}{first_down_marker} → {outcome.field_position_after}"
            )
        else:
            print("\n" + "=" * 70)
            print("  PENALTY ENFORCED")
            print("=" * 70)
            print(f"\n  {outcome.description}")
            if outcome.first_down and "FIRST DOWN" not in outcome.description.upper():
                print("  >> FIRST DOWN!")
            print(f"\n  Ball spotted at {outcome.field_position_after}")
        return

    # Determine who was on offense during the play
    # Use the passed-in offense_was_home if available, otherwise try to infer from outcome
    if offense_was_home is not None:
        # Use the explicitly passed value (most reliable)
        if offense_was_home:
            off_team = state.home_chart.peripheral.short_name
            def_team = state.away_chart.peripheral.short_name
            off_chart = state.home_chart
            def_chart = state.away_chart
        else:
            off_team = state.away_chart.peripheral.short_name
            def_team = state.home_chart.peripheral.short_name
            off_chart = state.away_chart
            def_chart = state.home_chart
    elif outcome.turnover:
        # After turnover, current possession is the recovering team (original defense)
        # So original offense is the OPPOSITE of current possession
        if state.is_home_possession:
            # Home now has ball = home was defense, away was offense
            off_team = state.away_chart.peripheral.short_name
            def_team = state.home_chart.peripheral.short_name
            off_chart = state.away_chart
            def_chart = state.home_chart
        else:
            # Away now has ball = away was defense, home was offense
            off_team = state.home_chart.peripheral.short_name
            def_team = state.away_chart.peripheral.short_name
            off_chart = state.home_chart
            def_chart = state.away_chart
    else:
        # No turnover - current possession is still the offense
        if state.is_home_possession:
            off_team = state.home_chart.peripheral.short_name
            def_team = state.away_chart.peripheral.short_name
            off_chart = state.home_chart
            def_chart = state.away_chart
        else:
            off_team = state.away_chart.peripheral.short_name
            def_team = state.home_chart.peripheral.short_name
            off_chart = state.away_chart
            def_chart = state.home_chart

    # Handle special teams plays (punt, field goal, kickoff) differently
    if play_type == PlayType.PUNT:
        # Get punter name from roster
        punter = None
        try:
            roster = get_roster(off_chart.full_name, off_chart.team_dir)
            if roster and roster.p:
                punter = roster.p[0]
        except Exception:
            logging.getLogger(__name__).debug("Operation failed", exc_info=True)

        if COMPACT_MODE:
            # Compact punt display with dice details
            punter_str = f" ({punter})" if punter else ""
            print(f"► PUNT{punter_str}: {outcome.description}")
            # Show dice roll info if available (both punt and return)
            if outcome.result:
                # Format: (O:10→"4" | D:2→"" | offense) style
                punt_dice = outcome.result.dice_roll
                punt_result_str = outcome.result.raw_result or ""
                return_dice = getattr(outcome.result, "punt_return_dice", 0) or 0
                return_result = getattr(outcome.result, "punt_return_result", "")
                # Return penalties roll again for return yardage; show that final roll.
                return_match = re.search(r"returned (\d+) yards", outcome.description)
                reroll_match = re.search(r"reroll (\d+) → (-?\d+) yards", outcome.description)
                if reroll_match:
                    return_dice = int(reroll_match.group(1))
                    return_result = reroll_match.group(2)
                elif not return_result:
                    return_result = return_match.group(1) if return_match else ""

                if return_dice > 0:
                    print(
                        f'  (P:{punt_dice}→"{punt_result_str}" | R:{return_dice}→"{return_result}" | return)'
                    )
                else:
                    print(
                        f"  ({format_dice_roll(punt_dice, result=punt_result_str, style='verbose')})"
                    )
            return

        print("\n" + "=" * 70)
        print("  PUNT")
        print("=" * 70)

        # Parse the description to provide better commentary
        desc = outcome.description
        if "Touchback" in desc:
            print(f"\n  {desc}")
            print("  >> Ball placed at the 20-yard line.")
        elif "fair catch" in desc.lower():
            print(f"\n  {desc}")
            print("  >> Fair catch signaled - no return.")
        elif "downed" in desc.lower():
            print(f"\n  {desc}")
            print("  >> Ball downed by the coverage team.")
        elif "out of bounds" in desc.lower():
            print(f"\n  {desc}")
            print("  >> Punt goes out of bounds.")
        elif "returned" in desc.lower():
            print(f"\n  {desc}")
        elif "BLOCKED" in desc.upper():
            print(f"\n  {desc}")
            print("  >> BLOCKED PUNT!")
        elif "FUMBLE" in desc.upper():
            print(f"\n  {desc}")
            # Show return dice if available
            return_dice = getattr(outcome.result, "punt_return_dice", 0) or 0
            if return_dice > 0:
                punt_dice = outcome.result.dice_roll if outcome.result else 0
                print(
                    f'  (P:{punt_dice}→"{outcome.result.raw_result}" | R:{return_dice}→"F" | return)'
                )
        else:
            print(f"\n  {desc}")
        return

    if play_type == PlayType.FIELD_GOAL:
        # Get kicker name from roster
        kicker = "The kicker"
        try:
            roster = get_roster(off_chart.full_name, off_chart.team_dir)
            if roster and roster.k:
                kicker = roster.k[0]  # Use first kicker in list
        except Exception:
            logging.getLogger(__name__).debug("Operation failed", exc_info=True)

        # Parse the result to show details like other plays
        dice_roll = outcome.result.dice_roll if outcome.result else 0
        chart_result = outcome.result.raw_result if outcome.result else ""

        # Penalty decisions can replace the prose description; retain the engine's
        # original attempt metadata instead of parsing a possibly unrelated result.
        statistical_distance = getattr(outcome, "_fg_statistical_distance", None)
        distance_to_goal = getattr(outcome, "_fg_distance_to_goal", None)
        if statistical_distance is None or distance_to_goal is None:
            fg_distance_match = re.search(r"(\d+) yards", outcome.description)
            statistical_distance = int(fg_distance_match.group(1)) if fg_distance_match else 0
            distance_to_goal = statistical_distance - 17 if statistical_distance > 17 else 0

        # Check if FG was nullified by penalty with untimed down (half extended)
        fg_nullified = (
            "UNTIMED DOWN" in outcome.description.upper()
            or "HALF EXTENDED" in outcome.description.upper()
        )

        if COMPACT_MODE:
            # Compact field goal display
            if outcome.field_goal_made and not fg_nullified:
                print(f"► FG {statistical_distance} yards: GOOD! ({kicker})")
            elif "BLOCKED" in outcome.description.upper():
                # Show full description for blocked kicks (includes recovery/return info)
                print(f"► FG {statistical_distance} yards: {outcome.description}")
            elif fg_nullified:
                # Penalty accepted, half extended - show the penalty description instead
                print(f"  {outcome.description}")
                return
            else:
                reason, detail = field_goal_miss_reason(
                    dice_roll=dice_roll,
                    chart_result=chart_result,
                    distance_to_goal=distance_to_goal,
                )
                print(f"► FG {statistical_distance} yards: NO GOOD - {reason}")
                if detail:
                    print(f"  {detail}")
            print(
                f"  ({format_dice_roll(dice_roll, result=chart_result, style='verbose')})"
            )
            return

        print("\n" + "=" * 70)
        print("  FIELD GOAL ATTEMPT")
        print("=" * 70)

        print(f"\n  {kicker} lines up for the {statistical_distance}-yard attempt...")
        print(f"  {format_dice_roll(dice_roll, result=chart_result, style='verbose')}")
        print(f"  LOS need: {distance_to_goal} yards to the goal line")

        if outcome.field_goal_made and not fg_nullified:
            print(f"\n  >>> FIELD GOAL IS GOOD! ({kicker})")
        elif "BLOCKED" in outcome.description.upper():
            print(f"\n  >> BLOCKED! {outcome.description}")
        elif "FUMBLE" in outcome.description.upper():
            print(f"\n  >> {outcome.description}")
        elif fg_nullified:
            # Penalty accepted, half extended - show the penalty description
            print(f"\n  >> {outcome.description}")
        else:
            reason, detail = field_goal_miss_reason(
                dice_roll=dice_roll,
                chart_result=chart_result,
                distance_to_goal=distance_to_goal,
            )
            print(f"\n  >> {kicker} kicks it... NO GOOD! {reason}!")
            if detail:
                print(f"  {detail}")
        return

    if play_type == PlayType.KICKOFF:
        if COMPACT_MODE:
            print(f"► KICKOFF: {outcome.description}")
            return
        print("\n" + "=" * 70)
        print("  KICKOFF")
        print("=" * 70)
        print(f"\n  {outcome.description}")
        return

    # Get rosters for commentary (try team directory first, fall back to hardcoded)
    off_roster = get_roster(off_chart.full_name, off_chart.team_dir)
    def_roster = get_roster(def_chart.full_name, def_chart.team_dir)
    commentary = Commentary(off_roster, def_roster, off_team, def_team)

    play_name = play_type.value.replace("_", " ").title()
    def_name = def_type.value.replace("_", " ").title()

    # Extract dice info from description (try both outcome.description and outcome.result.description)
    desc_to_search = outcome.description or outcome.result.description or ""
    off_match = re.search(r"Off: (B\d\+W\d\+W\d=\d+)", desc_to_search)
    def_match = re.search(r"Def: R(\d)\+G(\d)=(\d)", desc_to_search)

    # Priority resolution for display
    off_cat, _ = categorize_result(outcome.result.raw_result)
    def_cat, _ = categorize_result(outcome.result.defense_modifier)
    combined = apply_priority_chart(
        outcome.result.raw_result,
        outcome.result.defense_modifier,
        is_passing_play=is_passing_play(play_type),
    )

    if COMPACT_MODE:
        # Build compact result string
        result_str = ""
        special_marker = ""

        # Check for offsetting penalties first (special case)
        if outcome.penalty_choice and outcome.penalty_choice.offsetting:
            print(f"► {play_name.upper()}: OFFSETTING PENALTIES - Down replayed")
            print("  (Penalties offset, no change in field position)")
            return

        # Use transaction-based display if available
        txn = outcome.transaction
        if txn and txn.is_complete:
            # Build result string from transaction
            if txn.has_event_type(EventType.INTERCEPTION):
                if "TOUCHBACK" in (outcome.description or outcome.result.description).upper():
                    result_str = "INTERCEPTED in end zone - TOUCHBACK"
                    special_marker = " ★ TURNOVER!"
                else:
                    int_events = txn.get_events_by_type(EventType.INT_RETURN)
                    if int_events and int_events[0].yards != 0:
                        result_str = f"INTERCEPTED! Returned {int_events[0].yards} yds"
                    else:
                        result_str = "INTERCEPTED!"
                    if txn.touchdown:
                        special_marker = " ★ PICK SIX!"
                    elif game.state.ball_position >= 95:
                        special_marker = " ★ TURNOVER! GOAL LINE!"
                    elif game.state.ball_position >= 80:
                        special_marker = " ★ TURNOVER! IN THE RED ZONE!"
                    else:
                        special_marker = " ★ TURNOVER!"
            elif txn.has_event_type(EventType.FUMBLE):
                recovery_events = txn.get_events_by_type(EventType.FUMBLE_RECOVERY)
                if outcome.result.fumble_end_zone_touchdown:
                    result_str = "FUMBLE - Recovered in end zone!"
                    special_marker = " ★ TOUCHDOWN!"
                elif txn.turnover:
                    if txn.touchdown:
                        result_str = "FUMBLE - Loss!"
                        special_marker = " ★ SCOOP AND SCORE!"
                    else:
                        return_events = txn.get_events_by_type(EventType.FUMBLE_RETURN)
                        if return_events and return_events[0].yards > 0:
                            result_str = f"FUMBLE - Loss! Returned {return_events[0].yards} yds"
                        else:
                            result_str = "FUMBLE - Loss!"
                        if game.state.ball_position >= 95:
                            special_marker = " ★ TURNOVER! GOAL LINE!"
                        elif game.state.ball_position >= 80:
                            special_marker = " ★ TURNOVER! IN THE RED ZONE!"
                        else:
                            special_marker = " ★ TURNOVER!"
                else:
                    # Offense recovered - show yardage gained/lost
                    if txn.yards_gained > 0:
                        result_str = f"FUMBLE - Recovered! +{txn.yards_gained} yds"
                    elif txn.yards_gained < 0:
                        result_str = f"FUMBLE - Recovered! {txn.yards_gained} yds"
                    else:
                        result_str = "FUMBLE - Recovered!"
                    if txn.first_down:
                        special_marker = " FIRST DOWN!"
                    elif txn.touchdown:
                        special_marker = " ★ TOUCHDOWN!"
                    elif txn.safety:
                        special_marker = " ★ SAFETY!"
            elif outcome.result.result_type == ResultType.INCOMPLETE:
                result_str = "Incomplete pass"
            elif txn.touchdown:
                result_str = f"+{txn.yards_gained}" if txn.yards_gained else ""
                special_marker = " ★ TOUCHDOWN!"
            elif txn.safety:
                result_str = f"{txn.yards_gained:+d}"
                special_marker = " ★ SAFETY!"
            elif txn.first_down:
                result_str = f"+{txn.yards_gained}"
                special_marker = " FIRST DOWN!"
            elif txn.yards_gained > 0:
                result_str = f"+{txn.yards_gained}"
            elif txn.yards_gained < 0:
                result_str = f"{txn.yards_gained}"
            else:
                result_str = "No gain"

            # Detect turnover on downs (4th down failure)
            is_turnover_on_downs = outcome.turnover_on_downs
            if is_turnover_on_downs:
                special_marker = ""  # The possession-change banner announces it once.

            # Generate commentary
            is_breakaway = outcome.result.result_type == ResultType.BREAKAWAY
            skip_commentary = txn.has_event_type(EventType.FUMBLE) and not txn.turnover
            is_check_down = False
            if outcome.result.defense_modifier:
                def_cat_check, _ = categorize_result(outcome.result.defense_modifier)
                is_check_down = def_cat_check == ResultCategory.PARENS_NUMBER

            canonical_td = outcome.touchdown and (
                not outcome.turnover or outcome.result.fumble_end_zone_touchdown
            )
            comment = game.get_play_narrative(outcome) if canonical_td and not explained_offensive_fumble else ""
            if canonical_td and outcome.result.result_type != ResultType.FUMBLE:
                special_marker = ""  # The canonical narrative announces the score.
            if explained_offensive_fumble and outcome.safety:
                special_marker = ""  # The engine action line announces this safety.
            if play_type == PlayType.QB_KNEEL:
                comment = game.get_play_narrative(outcome)
            if outcome.result.fumble_end_zone_touchdown:
                comment = outcome.result.description
                special_marker = ""
            if not canonical_td and not skip_commentary and play_type != PlayType.QB_KNEEL:
                comment = commentary.generate(
                    play_type=play_type,
                    result_type=outcome.result.result_type,
                    yards=txn.yards_gained,
                    is_first_down=False,  # The result marker owns this announcement.
                    is_touchdown=txn.touchdown,
                    is_breakaway=is_breakaway,
                    is_check_down=is_check_down,
                )

            # Line 1: Result with play type and commentary
            if comment:
                print(f"► {play_name.upper()}: {result_str} - {comment}{special_marker}")
            else:
                print(f"► {play_name.upper()}: {result_str}{special_marker}")

            # Line 2: Action line for turnovers (interception/fumble returns)
            if outcome.result.rule_explanation:
                if not outcome.result.fumble_end_zone_touchdown:
                    print(f"  → {outcome.result.rule_explanation}")
            elif txn.has_event_type(EventType.INTERCEPTION):
                int_event = txn.get_events_by_type(EventType.INTERCEPTION)[0]
                ret_events = txn.get_events_by_type(EventType.INT_RETURN)
                if ret_events:
                    ret_event = ret_events[0]
                    int_spot = int_event.spot
                    ret_yards = ret_event.yards
                    int_pos_str = format_field_position_with_team(int_spot, def_team, off_team)
                    # Describe the return action
                    if txn.touchdown:
                        print(
                            f"  → Intercepted at the {int_pos_str}, returned {ret_yards} yards to the end zone"
                        )
                    elif ret_yards > 0:
                        final_spot = int_spot + ret_yards
                        final_pos_str = format_field_position_with_team(
                            final_spot, def_team, off_team
                        )
                        print(
                            f"  → Intercepted at the {int_pos_str}, returned {ret_yards} yards to the {final_pos_str}"
                        )
                    elif ret_yards < 0:
                        print(
                            f"  → Intercepted at the {int_pos_str}, tackled {-ret_yards} yards behind the catch"
                        )
                    else:
                        print(f"  → Intercepted at the {int_pos_str}, tackled immediately")
            elif txn.has_event_type(EventType.FUMBLE):
                fumble_event = txn.get_events_by_type(EventType.FUMBLE)[0]
                fumble_spot = fumble_event.spot
                fumble_pos_str = format_field_position(fumble_spot)
                if txn.turnover:
                    ret_events = txn.get_events_by_type(EventType.FUMBLE_RETURN)
                    if ret_events:
                        ret_event = ret_events[0]
                        ret_yards = ret_event.yards
                        if txn.touchdown:
                            print(
                                f"  → Fumble at the {fumble_pos_str}, recovered and returned {ret_yards} yards to the end zone"
                            )
                        elif ret_yards > 0:
                            print(
                                f"  → Fumble at the {fumble_pos_str}, recovered and returned {ret_yards} yards"
                            )
                        else:
                            # Defense recovered at the fumble spot (0 return yards)
                            print(
                                f"  → Fumble at the {fumble_pos_str}, recovered by the defense at the spot"
                            )
                    else:
                        # No return event but still a turnover
                        print(f"  → Fumble at the {fumble_pos_str}, recovered by the defense")
                else:
                    # Offense recovered
                    if txn.yards_gained > 0:
                        print(
                            f"  → Fumble at the {fumble_pos_str}, recovered by offense, advanced {txn.yards_gained} yards"
                        )
                    elif txn.yards_gained < 0:
                        print(
                            f"  → Fumble at the {fumble_pos_str}, recovered by offense, lost {-txn.yards_gained} yards"
                        )
                    else:
                        print(
                            f"  → Fumble at the {fumble_pos_str}, recovered by offense at the spot"
                        )

            # Line 3: Show transaction events as technical details
            # Build extra info from transaction events using consistent O:/D:/R: syntax
            extra_info = ""
            if txn.has_event_type(EventType.INTERCEPTION):
                int_event = txn.get_events_by_type(EventType.INTERCEPTION)[0]
                ret_events = txn.get_events_by_type(EventType.INT_RETURN)
                if ret_events:
                    ret_event = ret_events[0]
                    extra_info = (
                        f' | INT@{int_event.spot} | R:{ret_event.dice_roll}→"{ret_event.yards}"'
                    )
            elif txn.has_event_type(EventType.FUMBLE):
                fumble_event = txn.get_events_by_type(EventType.FUMBLE)[0]
                recovery_events = txn.get_events_by_type(EventType.FUMBLE_RECOVERY)
                if recovery_events:
                    rec_event = recovery_events[0]
                    rec_result = "kept" if not txn.turnover else "lost"
                    if (not outcome.result.fumble_end_zone_touchdown
                            and outcome.result.fumble_return_dice):
                        ret_events = txn.get_events_by_type(EventType.FUMBLE_RETURN)
                        ret_yards = outcome.result.fumble_return_yards
                        ret_dice = outcome.result.fumble_return_dice
                        extra_info = f' | F@{fumble_event.spot} | R:{rec_event.dice_roll}→"{rec_result}" | Ret:{ret_dice}→{ret_yards}'
                        if explained_offensive_fumble and ret_events:
                            extra_info += f' (chart "{ret_events[0].chart_result}")'
                    else:
                        extra_info = (
                            f' | F@{fumble_event.spot} | R:{rec_event.dice_roll}→"{rec_result}"'
                        )

            def_row = getattr(outcome.result, "defense_dice", "").split("=")[-1] or (
                def_match.group(3) if def_match else ""
            )

            # Add breakaway dice if this is a breakaway play
            breakaway_extra = ""
            if outcome.result.result_type == ResultType.BREAKAWAY:
                b_dice = getattr(outcome.result, "breakaway_dice", 0)
                b_yards = getattr(outcome.result, "breakaway_yards", 0)
                if b_dice:
                    breakaway_extra = f" | B:{b_dice}→{b_yards}"

            qt_dice = getattr(outcome.result, "qb_scramble_dice", 0)
            qt_extra = (
                f" | QT:{qt_dice}→{outcome.result.qb_scramble_yards}" if qt_dice else ""
            )
            offense_roll = getattr(outcome.result, "dice_roll", None)
            if play_type == PlayType.QB_SNEAK and not getattr(outcome.result, "defense_dice", ""):
                print(f'  (O:{offense_roll}→"{outcome.result.raw_result}" | {combined.priority.value}{extra_info}{breakaway_extra}{qt_extra})')
            else:
                print(
                    f'  (O:{offense_roll}→"{outcome.result.raw_result}" | D:{def_row}→"{outcome.result.defense_modifier}" | {combined.priority.value}{extra_info}{breakaway_extra}{qt_extra})'
                )

            # Announce turnover on downs with expressive commentary and possession change
            if is_turnover_on_downs:
                print()
                print("  " + "=" * 50)
                print("  *** TURNOVER ON DOWNS! ***")
                print(f"  The defense holds! {def_team} takes over!")
                print("  " + "=" * 50)
            return

        # Fallback to legacy display if no transaction
        if outcome.result.result_type == ResultType.INCOMPLETE:
            result_str = "Incomplete pass"
        elif outcome.result.result_type == ResultType.INTERCEPTION:
            if "TOUCHBACK" in (outcome.description or outcome.result.description).upper():
                result_str = "INTERCEPTED in end zone - TOUCHBACK"
                special_marker = " ★ TURNOVER!"
            else:
                int_return = getattr(outcome.result, "int_return_yards", None)
                int_dice = getattr(outcome.result, "int_return_dice", None)
                int_spot = getattr(outcome.result, "int_spot", None)
                if int_dice is not None:
                    if int_return and int_return != 0:
                        result_str = f"INTERCEPTED! Returned {int_return} yds"
                    else:
                        result_str = "INTERCEPTED!"
                    if game.state.ball_position >= 95:
                        special_marker = " ★ TURNOVER! GOAL LINE!"
                    elif game.state.ball_position >= 80:
                        special_marker = " ★ TURNOVER! IN THE RED ZONE!"
                    else:
                        special_marker = " ★ TURNOVER!"
                else:
                    result_str = "INTERCEPTED!"
                    special_marker = " ★ TURNOVER!"
                if outcome.touchdown:
                    special_marker = " ★ PICK SIX!"
        elif outcome.result.result_type == ResultType.FUMBLE:
            if outcome.turnover:
                # Check for touchback (fumble in end zone recovered by defense)
                if outcome.result.fumble_end_zone_touchdown:
                    result_str = "FUMBLE - Recovered in end zone!"
                    special_marker = " ★ TOUCHDOWN!"
                elif "TOUCHBACK" in outcome.result.description.upper():
                    result_str = "FUMBLE in end zone - TOUCHBACK!"
                    special_marker = " ★ TURNOVER!"
                # Check for fumble return TD
                elif outcome.touchdown:
                    result_str = "FUMBLE - Loss!"
                    special_marker = " ★ SCOOP AND SCORE!"
                # Check for return yardage on fumble recovery
                else:
                    return_yards = getattr(outcome.result, "fumble_return_yards", 0)
                    if return_yards and return_yards > 0:
                        result_str = f"FUMBLE - Loss! Returned {return_yards} yds"
                        # Check if return ended in red zone (ball_position >= 80 from new offense perspective)
                        if game.state.ball_position >= 95:
                            special_marker = " ★ TURNOVER! GOAL LINE!"
                        elif game.state.ball_position >= 80:
                            special_marker = " ★ TURNOVER! IN THE RED ZONE!"
                        else:
                            special_marker = " ★ TURNOVER!"
                    else:
                        result_str = "FUMBLE - Loss!"
                        special_marker = " ★ TURNOVER!"
            else:
                # Offense recovered their own fumble - clean game action
                result_str = "FUMBLE - Recovered!"
        elif outcome.result.result_type == ResultType.TOUCHDOWN or outcome.touchdown:
            # Check for TD before checking yards_gained (TD may have yards_gained=0)
            result_str = f"+{outcome.yards_gained}" if outcome.yards_gained else ""
            special_marker = " ★ TOUCHDOWN!"
        elif outcome.result.result_type == ResultType.BREAKAWAY:
            result_str = f"BREAKAWAY +{outcome.yards_gained}"
        elif outcome.result.result_type == ResultType.SACK:
            result_str = f"SACKED -{abs(outcome.yards_gained)}"
        elif outcome.yards_gained > 0:
            result_str = f"+{outcome.yards_gained}"
        elif outcome.yards_gained < 0:
            result_str = f"{outcome.yards_gained}"
        else:
            result_str = "No gain"

        # Detect turnover on downs (4th down failure) - for legacy path
        is_turnover_on_downs = outcome.turnover_on_downs

        # Don't overwrite special turnover TD markers (PICK SIX, SCOOP AND SCORE)
        turnover_td_markers = [" ★ PICK SIX!", " ★ SCOOP AND SCORE!"]
        if (
            outcome.touchdown
            and special_marker not in turnover_td_markers
            and special_marker != " ★ TOUCHDOWN!"
        ):
            special_marker = " ★ TOUCHDOWN!"
        elif outcome.first_down and not outcome.turnover and not outcome.touchdown:
            special_marker = " FIRST DOWN!"
        elif outcome.safety:
            special_marker = " ★ SAFETY!"
        elif is_turnover_on_downs:
            special_marker = ""  # The possession-change banner announces it once.

        # Generate commentary
        is_breakaway = outcome.result.result_type == ResultType.BREAKAWAY
        skip_commentary = outcome.result.result_type == ResultType.FUMBLE and not outcome.turnover
        is_check_down = False
        if outcome.result.defense_modifier:
            def_cat_check, _ = categorize_result(outcome.result.defense_modifier)
            is_check_down = def_cat_check == ResultCategory.PARENS_NUMBER

        canonical_td = outcome.touchdown and (
            not outcome.turnover or outcome.result.fumble_end_zone_touchdown
        )
        comment = game.get_play_narrative(outcome) if canonical_td and not explained_offensive_fumble else ""
        if canonical_td and outcome.result.result_type != ResultType.FUMBLE:
            special_marker = ""  # The canonical narrative announces the score.
        if explained_offensive_fumble and outcome.safety:
            special_marker = ""  # The engine action line announces this safety.
        if play_type == PlayType.QB_KNEEL:
            comment = game.get_play_narrative(outcome)
        if outcome.result.fumble_end_zone_touchdown:
            comment = outcome.result.description
            special_marker = ""
        if not canonical_td and not skip_commentary and play_type != PlayType.QB_KNEEL:
            comment = commentary.generate(
                play_type=play_type,
                result_type=outcome.result.result_type,
                yards=outcome.yards_gained,
                is_first_down=False,  # The result marker owns this announcement.
                is_touchdown=outcome.touchdown,
                is_breakaway=is_breakaway,
                is_check_down=is_check_down,
            )

        # Line 1: Result with play type and commentary
        if comment:
            print(f"► {play_name.upper()}: {result_str} - {comment}{special_marker}")
        else:
            print(f"► {play_name.upper()}: {result_str}{special_marker}")

        # Line 2: Dice details (condensed) - include turnover return info here
        def_row = getattr(outcome.result, "defense_dice", "").split("=")[-1] or (
            def_match.group(3) if def_match else ""
        )
        extra_info = ""
        breakaway_extra = ""
        qt_extra = ""

        if outcome.result.result_type == ResultType.INTERCEPTION:
            int_dice = getattr(outcome.result, "int_return_dice", None)
            int_spot = getattr(outcome.result, "int_spot", None)
            int_return = getattr(outcome.result, "int_return_yards", 0)
            if int_dice is not None:
                extra_info = f' | INT@{int_spot} | R:{int_dice}→"{int_return}"'
        elif outcome.result.result_type == ResultType.FUMBLE:
            recovery_roll = getattr(outcome.result, "fumble_recovery_roll", None)
            fumble_spot = getattr(outcome.result, "fumble_spot", None)
            fumble_return = getattr(outcome.result, "fumble_return_yards", 0)
            if recovery_roll is not None:
                rec_result = "kept" if not outcome.turnover else "lost"
                if (outcome.result.fumble_return_dice
                        and not outcome.result.fumble_end_zone_touchdown):
                    return_dice = outcome.result.fumble_return_dice
                    extra_info = f' | F@{fumble_spot} | R:{recovery_roll}→"{rec_result}" | Ret:{return_dice}→{fumble_return}'
                else:
                    extra_info = f' | F@{fumble_spot} | R:{recovery_roll}→"{rec_result}"'

        # Add breakaway dice if this is a breakaway play
        if outcome.result.result_type == ResultType.BREAKAWAY:
            b_dice = getattr(outcome.result, "breakaway_dice", 0)
            b_yards = getattr(outcome.result, "breakaway_yards", 0)
            if b_dice:
                breakaway_extra = f" | B:{b_dice}→{b_yards}"

        # Add QB-time evidence whenever the chart sent the play to the QT column.
        # A QT fumble keeps its fumble result type, so key off the captured roll.
        qt_dice = getattr(outcome.result, "qb_scramble_dice", 0)
        qt_yards = getattr(outcome.result, "qb_scramble_yards", 0)
        if qt_dice:
            qt_extra = f" | QT:{qt_dice}→{qt_yards}"

        # Hail Mary, QB sneak, and QB kneel do not consult a defense chart.
        # Keep the offense/priority evidence visible but omit a blank defense cell
        # rather than inventing a ``D:?`` roll.
        if play_type in (PlayType.HAIL_MARY, PlayType.QB_KNEEL) or (
                play_type == PlayType.QB_SNEAK and not getattr(outcome.result, "defense_dice", "")):
            print(
                f'  (O:{outcome.result.dice_roll}→"{outcome.result.raw_result}" | {combined.priority.value}{extra_info}{breakaway_extra}{qt_extra})'
            )
        else:
            print(
                f'  (O:{outcome.result.dice_roll}→"{outcome.result.raw_result}" | D:{def_row}→"{outcome.result.defense_modifier}" | {combined.priority.value}{extra_info}{breakaway_extra}{qt_extra})'
            )

        if outcome.result.rule_explanation and not outcome.result.fumble_end_zone_touchdown:
            print(f"  → {outcome.result.rule_explanation}")
        # Announce turnover on downs with expressive commentary and possession change
        if is_turnover_on_downs:
            print()
            print("  " + "=" * 50)
            print("  *** TURNOVER ON DOWNS! ***")
            print(f"  The defense holds! {def_team} takes over!")
            print("  " + "=" * 50)
        return

    # Verbose mode display
    print("\n" + "=" * 70)
    print(f"  THE PLAY: {off_team} {play_name} vs {def_name}")
    print("=" * 70)

    # Offensive roll
    print(f"\n  Offensive Roll ({off_team}): {outcome.result.dice_roll}")
    if off_match:
        print(f"  Dice: {off_match.group(1)}")
    print(f'  Offense Chart Result: "{outcome.result.raw_result}"')
    if outcome.result.rule_explanation and not outcome.result.fumble_end_zone_touchdown:
        print(f"  → {outcome.result.rule_explanation}")
    # Defensive roll
    if def_match:
        r, g, row = def_match.groups()
        print(f"\n  Defensive Roll ({def_team}): R{r}+G{g} = Row {row}")
    print(f'  Defense Chart Result: "{outcome.result.defense_modifier}"')

    print(f"\n  Priority Chart: [{off_cat.value}] vs [{def_cat.value}]")
    print(f"  Resolution: {combined.priority.value} - {combined.description}")

    # Show offsetting penalties if they occurred (play is nullified)
    if outcome.penalty_choice and outcome.penalty_choice.offsetting:
        print("\n  *** OFFSETTING PENALTIES ***")
        for opt in outcome.penalty_choice.penalty_options:
            print(f"    - {opt.description}")
        print("  Play is nullified - down will be replayed")

    # Final result
    print("\n  " + "-" * 50)
    if outcome.result.result_type == ResultType.INCOMPLETE:
        print("  RESULT: Incomplete pass")
    elif outcome.result.result_type == ResultType.INTERCEPTION:
        # Show detailed interception info per official rules
        int_spot = outcome.result.int_spot if hasattr(outcome.result, "int_spot") else 0
        int_return = (
            outcome.result.int_return_yards if hasattr(outcome.result, "int_return_yards") else 0
        )
        int_dice = (
            outcome.result.int_return_dice if hasattr(outcome.result, "int_return_dice") else 0
        )

        int_pos_str = format_field_position_with_team(int_spot, off_team, def_team)

        print(f"  RESULT: INTERCEPTED at the {int_pos_str} yard line!")
        print(f"  {format_dice_roll(int_dice, result=str(int_return), prefix='R')} yard return")
        if outcome.touchdown:
            print(f"  >>> PICK SIX! TOUCHDOWN {outcome.result.scoring_team}!")
    elif outcome.result.fumble_end_zone_touchdown:
        print(f"  RESULT: {outcome.result.description}")
        print(f"  {format_dice_roll(outcome.result.fumble_recovery_roll, prefix='R')}")
    elif outcome.result.result_type == ResultType.FUMBLE:
        # Show detailed fumble info per official rules
        fumble_spot = outcome.result.fumble_spot if hasattr(outcome.result, "fumble_spot") else 0
        recovery_roll = (
            outcome.result.fumble_recovery_roll
            if hasattr(outcome.result, "fumble_recovery_roll")
            else 0
        )
        recovered = (
            outcome.result.fumble_recovered
            if hasattr(outcome.result, "fumble_recovered")
            else False
        )
        return_yards = (
            outcome.result.fumble_return_yards
            if hasattr(outcome.result, "fumble_return_yards")
            else 0
        )
        return_dice = (
            outcome.result.fumble_return_dice
            if hasattr(outcome.result, "fumble_return_dice")
            else 0
        )

        fumble_pos_str = format_field_position_with_team(fumble_spot, off_team, def_team)

        print(f"  RESULT: FUMBLE at the {fumble_pos_str} yard line!")
        print(f"  {format_dice_roll(recovery_roll, prefix='R')}")
        if recovered:
            print("  >>> OFFENSE RECOVERS!")
            if return_yards > 0:
                print(
                    f"  Return: {format_dice_roll(return_dice, result=str(return_yards), prefix='Ret')}"
                )
        else:
            print("  >>> DEFENSE RECOVERS - TURNOVER!")
            if return_yards > 0:
                print(
                    f"  Return: {format_dice_roll(return_dice, result=str(return_yards), prefix='Ret')}"
                )
        if outcome.touchdown and not explained_offensive_fumble:
            print(f"  >>> FUMBLE RETURN TOUCHDOWN {outcome.result.scoring_team}!")
    elif outcome.result.result_type == ResultType.INCOMPLETE:
        print("  RESULT: Incomplete pass")
    elif outcome.result.result_type == ResultType.BREAKAWAY:
        print(f"  RESULT: BREAKAWAY! {outcome.yards_gained} yards!")
    elif outcome.result.result_type == ResultType.SACK:
        print(f"  RESULT: SACKED for {abs(outcome.yards_gained)} yard loss!")
    elif outcome.result.result_type == ResultType.QB_SCRAMBLE:
        # A designation cost can turn a positive scramble into a loss. That is
        # still a scramble, not a sack; classify by the chart direction so the
        # verbose CLI agrees with the engine statistics and compact display.
        if outcome.result.yards >= 0:
            print(f"  RESULT: QB scrambles for {outcome.yards_gained} yards")
        else:
            print(f"  RESULT: Loss of {abs(outcome.yards_gained)} yards on the scramble")
    elif outcome.result.result_type == ResultType.PENALTY_OFFENSE:
        print(f"  RESULT: OFFENSIVE PENALTY - {abs(outcome.yards_gained)} yards")
    elif outcome.result.result_type == ResultType.PENALTY_DEFENSE:
        # Show the full penalty description which includes the type (holding, personal foul, etc.)
        print(f"  RESULT: {outcome.description}")
    elif outcome.result.result_type == ResultType.PASS_INTERFERENCE:
        print(f"  RESULT: PASS INTERFERENCE - {outcome.yards_gained} yards")
    else:
        # Check for offsetting penalties (play nullified)
        if outcome.penalty_choice and outcome.penalty_choice.offsetting:
            print("  RESULT: OFFSETTING PENALTIES - Down replayed")
        elif outcome.yards_gained > 0:
            print(f"  RESULT: Gain of {outcome.yards_gained} yards")
        elif outcome.yards_gained < 0:
            print(f"  RESULT: Loss of {abs(outcome.yards_gained)} yards")
        else:
            print("  RESULT: No gain")

    # Generate and display colorful commentary
    # Skip fumble commentary if offense recovered (already shown in detailed display)
    is_breakaway = outcome.result.result_type == ResultType.BREAKAWAY
    skip_commentary = outcome.result.result_type == ResultType.FUMBLE and (
        not outcome.turnover or outcome.result.fumble_end_zone_touchdown
    )

    # Check if defense limited the gain with parentheses result
    is_check_down = False
    if outcome.result.defense_modifier:
        def_cat, _ = categorize_result(outcome.result.defense_modifier)
        is_check_down = def_cat == ResultCategory.PARENS_NUMBER

    if play_type == PlayType.QB_KNEEL or outcome.touchdown and not outcome.turnover and not explained_offensive_fumble:
        print(f"\n  >> {game.get_play_narrative(outcome)}")
    elif not skip_commentary:
        comment = commentary.generate(
            play_type=play_type,
            result_type=outcome.result.result_type,
            yards=outcome.yards_gained,
            is_first_down=False,  # The special-outcome line owns this announcement.
            is_touchdown=outcome.touchdown,
            is_breakaway=is_breakaway,
            is_check_down=is_check_down,
        )
        if comment:
            print(f"\n  >> {comment}")

    # Special outcomes
    if outcome.first_down and not outcome.touchdown:
        print("  >>> FIRST DOWN!")
    if outcome.turnover and not outcome.turnover_on_downs:
        print(f"  >>> TURNOVER! {def_team} takes over!")
    if outcome.touchdown and outcome.result.result_type == ResultType.FUMBLE and not outcome.turnover:
        # Use the scoring_team field if set, otherwise fall back to off_team
        scoring_team = getattr(outcome.result, "scoring_team", None)
        if scoring_team:
            print(f"  >>> TOUCHDOWN {scoring_team}!")
        else:
            print(f"  >>> TOUCHDOWN {off_team}!")
    if outcome.safety and not explained_offensive_fumble:
        print(f"  >>> SAFETY! {def_team} scores 2 points!")

    # Detect and announce turnover on downs (4th down failure)
    is_turnover_on_downs = outcome.turnover_on_downs
    if is_turnover_on_downs:
        print()
        print("  " + "=" * 50)
        print("  *** TURNOVER ON DOWNS! ***")
        print(f"  The defense holds! {def_team} takes over!")
        print("  " + "=" * 50)


def handle_penalty_decision(
    game: PaydirtGameEngine, outcome, is_human_offense: bool, human_is_home: bool
):
    """
    Handle the penalty decision when a penalty occurred.

    Per Paydirt rules, the offended team may accept either:
    - The result of the play (down counts)
    - The penalty yardage (down replayed)

    Args:
        game: The game engine
        outcome: PlayOutcome with pending_penalty_decision=True
        is_human_offense: Whether the human is on offense
        human_is_home: Whether the human is the home team

    Returns:
        Updated PlayOutcome after the decision is applied
    """
    penalty_choice = outcome.penalty_choice

    # Check play type to use correct apply method
    is_fg_penalty = outcome.play_type == PlayType.FIELD_GOAL
    is_punt_penalty = outcome.play_type == PlayType.PUNT
    is_kickoff_penalty = outcome.play_type == PlayType.KICKOFF

    # Determine who is the offended team and if human decides
    offended_is_offense = penalty_choice.offended_team == "offense"
    human_decides = (offended_is_offense and is_human_offense) or (
        not offended_is_offense and not is_human_offense
    )

    # Display penalty information
    print("\n" + "=" * 70)
    print("  *** PENALTY ON THE PLAY ***")
    print("=" * 70)

    # Show dice rolls in standard format
    play_result = penalty_choice.play_result

    # For punt/kickoff penalties, get dice info from pending state
    if is_punt_penalty and hasattr(game, "_pending_punt_state"):
        state = game._pending_punt_state
        punt_roll = state.get("punt_roll", 0)
        punt_result = state.get("punt_result", "")
        punt_yards = state.get("punt_yards", 0)
        return_yards = state.get("return_yards", 0)

        # Format: (Punt: 35 yards | P:14→"OFF 15" | R:10→"10")
        roll_parts = []
        if punt_yards > 0:
            roll_parts.append(f"Punt: {punt_yards} yards")
        roll_parts.append(f'P:{punt_roll}→"{punt_result}"')

        # If there was a reroll for actual yardage, show it
        if penalty_choice.reroll_log:
            for log_entry in penalty_choice.reroll_log:
                roll_parts.append(f"reroll: {log_entry}")

        # Show return roll if there was a return
        return_roll = state.get("return_roll", 0)
        if return_roll > 0:
            roll_parts.append(f'R:{return_roll}→"{return_yards}"')

        print(f"\n  ({' | '.join(roll_parts)})")
    elif is_kickoff_penalty and hasattr(game, "_pending_kickoff_penalty_state"):
        # The engine's own kick/return trace, as shown for completed kickoffs.
        state = game._pending_kickoff_penalty_state
        print(
            "\n  "
            + game._kickoff_dice_line(
                state.get("dice_roll", 0), state.get("ko_result", ""), state.get("return_trace", ""),
            )
        )
    else:
        # Standard scrimmage play - show O:/D: format
        off_roll_str = ""
        def_roll_str = ""

        # Try to extract dice descriptions from play_result.description
        # Format is: "... [Off: B2+W5+W3=28, Def: R1+G2=12]"
        desc = play_result.description if play_result else ""
        off_dice_match = re.search(r"\[Off: (B\d\+W\d\+W\d=\d+)", desc)
        def_dice_match = re.search(r"Def: (R\d\+G\d=\d+)\]", desc)

        # Build offense roll string
        if off_dice_match and play_result:
            off_roll_str = f'O:{off_dice_match.group(1)}→"{play_result.raw_result}"'
        elif play_result and play_result.dice_roll:
            off_roll_str = f'O:{play_result.dice_roll}→"{play_result.raw_result}"'

        # Build defense roll string
        def_result = penalty_choice.original_defense_result or (
            play_result.defense_modifier if play_result else ""
        )
        if def_dice_match and def_result:
            def_roll_str = f'D:{def_dice_match.group(1)}→"{def_result}"'
        elif def_result:
            def_roll_str = f'D:"{def_result}"'

        if off_roll_str or def_roll_str:
            roll_parts = [p for p in [off_roll_str, def_roll_str] if p]
            print(f"\n  ({' | '.join(roll_parts)})")

    # Show reroll log if there were rerolls (for detailed penalty tracking)
    if penalty_choice.reroll_log:
        print("\n  Penalty Reroll Log:")
        for log_entry in penalty_choice.reroll_log:
            print(f"    {log_entry}")

    # Filter penalty options to only show those that benefit the offended team
    # This is used for both display and decision making. Repeated chart fouls
    # are collapsed in the resolver, but a resumed game can still carry a
    # pre-fix list, so collapse again before numbering either block.
    if offended_is_offense:
        filtered_penalties = [
            opt for opt in penalty_choice.penalty_options if opt.penalty_type in ["DEF", "PI"]
        ]
    else:
        filtered_penalties = [
            opt for opt in penalty_choice.penalty_options if opt.penalty_type == "OFF"
        ]
    filtered_penalties = dedupe_penalty_options(filtered_penalties)

    # Show penalty options. The play result is always option 1, so the fouls
    # are numbered from 2 in both this preview and the decision prompt.
    print(f"\n  Penalty Options ({penalty_choice.offended_team.upper()} is offended):")
    for i, opt in enumerate(filtered_penalties):
        auto_first = " + automatic first down" if opt.auto_first_down else ""
        print(f"    [{i + 2}] {opt.description}{auto_first}")

    # Show play result with projected down/distance
    play_result = penalty_choice.play_result
    txn = penalty_choice.transaction
    safety_preview = game.get_penalty_safety_preview(outcome)
    if is_kickoff_penalty:
        print("\n  Kickoff Result (if penalty declined):")
    else:
        print("\n  Play Result (if accepted, down counts):")

    # Handle FG plays specially - the chart yardage is kick distance, not yards gained
    if is_kickoff_penalty:
        print(f"    {penalty_choice.play_result_preview or play_result.description}")
    elif is_fg_penalty:
        # For FG, show whether the kick was good or not
        print(f"    {play_result.description}")
        if outcome.field_goal_made:
            print("    -> FIELD GOAL GOOD!")
        else:
            print("    -> FIELD GOAL NO GOOD (turnover on downs)")
    elif safety_preview:
        print(f"    {play_result.description}")
        print(f"    -> {safety_preview}")
    elif play_result.result_type == ResultType.FUMBLE:
        # Fumble - show the play result and recovery from transaction
        print(f"    {play_result.description}")
        # Get recovery info from transaction
        if txn and txn.has_event_type(EventType.FUMBLE_RECOVERY):
            recovery_events = txn.get_events_by_type(EventType.FUMBLE_RECOVERY)
            if recovery_events:
                rec_event = recovery_events[0]
                print(f"    Recovery roll {rec_event.dice_roll}: {rec_event.description}")
                if rec_event.possession_change:
                    print("    ** TURNOVER **")
                else:
                    print("    (Offense keeps possession)")
        elif play_result.turnover:
            print("    ** TURNOVER **")
    elif play_result.turnover:
        print(f"    {play_result.description}")
        print("    ** TURNOVER **")
    elif play_result.touchdown:
        print(f"    {play_result.description}")
        print("    ** TOUCHDOWN **")
    else:
        print(f"    {play_result.description}")
        # Calculate what the next down/distance would be
        yards_gained = play_result.yards
        current_down = game.state.down
        yards_to_go = game.state.yards_to_go

        # Check if play would result in touchdown (ball crosses goal line at 100)
        new_position = game.state.ball_position + yards_gained
        if new_position >= 100:
            print("    -> TOUCHDOWN!")
        elif yards_gained >= yards_to_go:
            print("    -> FIRST DOWN")
        elif current_down < 4:
            next_down = current_down + 1
            next_ytg = yards_to_go - yards_gained
            print(f"    -> {ordinal(next_down)} and {next_ytg}")

    if human_decides:
        # Human makes the decision
        print(f"\n  You ({penalty_choice.offended_team.upper()}) may choose:")

        # Show play result option with outcome details
        # Handle FG plays specially - the chart yardage is kick distance, not yards gained
        if safety_preview:
            play_outcome_str = safety_preview
            play_field_str = ""
        elif penalty_choice.play_result_preview:
            play_outcome_str = penalty_choice.play_result_preview
            play_field_str = ""
        elif is_fg_penalty:
            if outcome.field_goal_made:
                play_outcome_str = "FIELD GOAL GOOD!"
                play_field_str = "kickoff"
            else:
                play_outcome_str = "FIELD GOAL NO GOOD (turnover)"
                play_field_str = "defense ball"
        elif is_punt_penalty:
            # For punt penalties, show the punt result (not turnover on downs)
            play_outcome_str = "Punt stands as called"
            # Get the final position from the pending state if available
            if hasattr(game, "_pending_punt_state"):
                final_pos = game._pending_punt_state.get("final_position", game.state.ball_position)
                # Check for touchdown - ball past goal line (position >= 100)
                if final_pos >= 100:
                    play_field_str = "TOUCHDOWN"
                else:
                    play_field_str = format_field_position(final_pos, style="short")
            else:
                play_field_str = "opponent's ball"
        elif is_kickoff_penalty:
            # For kickoff penalties, show the kickoff result
            play_outcome_str = "Kickoff stands as called"
            play_field_str = format_field_position(game.state.ball_position, style="short")
            if penalty_choice.play_result_preview:
                play_outcome_str = penalty_choice.play_result_preview
                play_field_str = ""
        else:
            zero_gain_label = "Incomplete pass" if play_result.result_type == ResultType.INCOMPLETE else "No gain"
            yards_gained = play_result.yards
            play_new_pos = game.state.ball_position + yards_gained

            # Check for touchdown first (ball crosses goal line at 100)
            if play_result.touchdown or play_new_pos >= 100:
                play_outcome_str = "TOUCHDOWN!"
                play_field_str = "end zone"
            elif play_result.result_type == ResultType.FUMBLE:
                # Fumble - recovery is now pre-determined, show actual result
                fumble_recovered = getattr(play_result, "fumble_recovered", False)
                recovery_roll = getattr(play_result, "fumble_recovery_roll", 0)
                if fumble_recovered:
                    play_outcome_str = f"FUMBLE - Offense recovers (roll {recovery_roll})"
                else:
                    play_outcome_str = f"FUMBLE - TURNOVER (roll {recovery_roll})"
                play_new_pos = clamp_ball_position(play_new_pos)
                play_field_str = format_field_position(play_new_pos, style="short")
            elif play_result.turnover:
                # Non-fumble turnover (interception)
                play_outcome_str = "TURNOVER"
                play_new_pos = clamp_ball_position(play_new_pos)
                play_field_str = format_field_position(play_new_pos, style="short")
            else:
                play_new_pos = clamp_ball_position(play_new_pos)
                play_field_str = format_field_position(play_new_pos, style="short")

                if yards_gained >= game.state.yards_to_go:
                    play_outcome_str = f"{yards_gained} yards, FIRST DOWN"
                elif game.state.down >= 4:
                    # 4th down failure = turnover on downs
                    if yards_gained > 0:
                        play_outcome_str = f"{yards_gained} yards -> TURNOVER ON DOWNS"
                    elif yards_gained == 0:
                        play_outcome_str = f"{zero_gain_label} -> TURNOVER ON DOWNS"
                    else:
                        play_outcome_str = f"Loss of {abs(yards_gained)} -> TURNOVER ON DOWNS"
                elif yards_gained > 0:
                    next_down = game.state.down + 1
                    next_ytg = game.state.yards_to_go - yards_gained
                    play_outcome_str = (
                        f"{yards_gained} yards -> {ordinal(next_down)} and {next_ytg}"
                    )
                elif yards_gained == 0:
                    next_down = game.state.down + 1
                    play_outcome_str = (
                        f"{zero_gain_label} -> {ordinal(next_down)} and {game.state.yards_to_go}"
                    )
                else:
                    next_down = game.state.down + 1
                    next_ytg = game.state.yards_to_go - yards_gained  # yards_gained is negative
                    play_outcome_str = (
                        f"Loss of {abs(yards_gained)} -> {ordinal(next_down)} and {next_ytg}"
                    )

        # Option 1 is always the play result
        if safety_preview:
            print(f"    [1] Accept PLAY result: {safety_preview}")
        elif is_punt_penalty and outcome.pending_fumble_facts is not None:
            # RULE-034: the engine already resolved this snap fumble's recovery,
            # so its preview is the authoritative description of keeping it.
            print(f"    [1] Accept PLAY result: {penalty_choice.play_result_preview}")
        elif is_punt_penalty and play_result.fumble_recovered:
            print(f"    [1] Accept PLAY result: {play_result.description}")
        elif not play_field_str:
            print(f"    [1] Accept PLAY result: {play_outcome_str}")
        else:
            print(f"    [1] Accept PLAY result: {play_outcome_str} at {play_field_str}")

        # Show penalty options with projected field position (use filtered_penalties from above)
        for i, opt in enumerate(filtered_penalties):
            if opt.result_preview:
                print(f"    [{i + 2}] Accept PENALTY: {opt.description} -> {opt.result_preview}")
                continue

            # Calculate where ball would be after penalty
            # Apply half-distance rule (except for PI)
            if opt.penalty_type == "PI":
                # PI is exempt from half-distance rule
                adjusted_yards = opt.yards
            else:
                is_offensive_penalty = opt.penalty_type == "OFF"
                adjusted_yards = apply_half_distance_rule(
                    opt.yards, game.state.ball_position, is_offensive_penalty
                )

            if opt.penalty_type in ["DEF", "PI"]:
                # Defensive penalty - offense gains yards
                pen_new_pos = game.state.ball_position + adjusted_yards
            else:
                # Offensive penalty - offense loses yards
                pen_new_pos = game.state.ball_position - adjusted_yards
            pen_new_pos = clamp_ball_position(pen_new_pos)

            pen_field_str = format_field_position(pen_new_pos, style="short")

            # Determine down/distance after penalty (use adjusted_yards for half-distance)
            if opt.auto_first_down:
                pen_down_str = "1st and 10"
            elif opt.penalty_type in ["DEF", "PI"]:
                # Defensive penalty - offense gains yards, reduces yards to go
                if adjusted_yards >= game.state.yards_to_go:
                    pen_down_str = "1st and 10"
                else:
                    pen_down_str = f"{game.state.down}{['st', 'nd', 'rd', 'th'][min(game.state.down - 1, 3)]} and {max(1, game.state.yards_to_go - adjusted_yards)}"
            else:
                # Offensive penalty - offense loses yards, increases yards to go
                pen_down_str = f"{game.state.down}{['st', 'nd', 'rd', 'th'][min(game.state.down - 1, 3)]} and {game.state.yards_to_go + adjusted_yards}"

            # Build description - use adjusted position if half-distance was applied
            if adjusted_yards != opt.yards:
                # Half-distance was applied - rebuild description with correct position
                if is_punt_penalty and "Replay punt" in opt.description:
                    display_desc = (
                        f"Replay punt from {pen_field_str} (half-distance: {adjusted_yards} yds)"
                    )
                elif is_kickoff_penalty and "Re-kick" in opt.description:
                    display_desc = (
                        f"Re-kick from {pen_field_str} (half-distance: {adjusted_yards} yds)"
                    )
                else:
                    display_desc = f"{opt.description} (half-distance: {adjusted_yards} yds)"
            else:
                display_desc = opt.description
            print(
                f"    [{i + 2}] Accept PENALTY: {display_desc} -> {pen_down_str} at {pen_field_str}"
            )

        while True:
            choice = input("\n  Your choice (1 for play, or penalty number): ").strip()

            if choice == "1" or choice == "":
                # Accept play result - announce like NFL refs
                penalty_desc = (
                    filtered_penalties[0].description if filtered_penalties else "penalty"
                )
                print(f"\n  >> {penalty_desc.upper()} - DECLINED. Result of the play stands.")
                if is_fg_penalty:
                    return game.apply_fg_penalty_decision(outcome, accept_play=True)
                elif is_punt_penalty:
                    return game.apply_punt_penalty_decision(outcome, accept_penalty=False)
                elif is_kickoff_penalty:
                    return game.apply_kickoff_penalty_decision(outcome, accept_penalty=False)
                else:
                    return game.apply_penalty_decision(outcome, accept_play=True)
            elif choice.isdigit():
                idx = int(choice) - 2  # Subtract 2 since penalties start at [2]
                if 0 <= idx < len(filtered_penalties):
                    opt = filtered_penalties[idx]
                    # Find the original index in penalty_options for apply_penalty_decision
                    original_idx = penalty_choice.penalty_options.index(opt)
                    declines = opt.raw_result == "DECLINE"
                    action = "Declining penalty" if declines else "Accepting penalty"
                    print(f"\n  >> {action}: {opt.description}")
                    if is_fg_penalty:
                        return game.apply_fg_penalty_decision(
                            outcome, accept_play=False, penalty_index=original_idx
                        )
                    elif is_punt_penalty:
                        return game.apply_punt_penalty_decision(
                            outcome, accept_penalty=not declines, penalty_index=original_idx
                        )
                    elif is_kickoff_penalty:
                        return game.apply_kickoff_penalty_decision(
                            outcome, accept_penalty=not declines, penalty_index=original_idx
                        )
                    else:
                        return game.apply_penalty_decision(
                            outcome, accept_play=False, penalty_index=original_idx
                        )
                else:
                    print("  Invalid choice. Try again.")
            else:
                print("  Invalid choice. Enter P for play or a penalty number.")
    else:
        # CPU makes the decision - use centralized AI logic
        accept_play, best_penalty_idx = cpu_should_accept_penalty(
            outcome, is_human_offense, human_is_home, game=game,
        )

        # Get CPU team name for display. At a kickoff the ball is still with the
        # kicker while the decision is pending, and the receiver is "offense".
        cpu_is_possessing = is_human_offense if is_kickoff_penalty else not is_human_offense
        cpu_team = (
            game.state.possession_team.peripheral.short_name
            if cpu_is_possessing
            else game.state.defense_team.peripheral.short_name
        )

        if accept_play:
            print(f"\n  >> {cpu_team} accepts play result")
            if is_fg_penalty:
                return game.apply_fg_penalty_decision(outcome, accept_play=True)
            elif is_punt_penalty:
                return game.apply_punt_penalty_decision(outcome, accept_penalty=False)
            elif is_kickoff_penalty:
                return game.apply_kickoff_penalty_decision(outcome, accept_penalty=False)
            else:
                return game.apply_penalty_decision(outcome, accept_play=True)
        else:
            # The shared AI returns an index into the original penalty options.
            original_idx = best_penalty_idx
            opt = penalty_choice.penalty_options[original_idx]
            print(f"\n  >> {cpu_team} accepts penalty: {opt.description}")
            if is_fg_penalty:
                return game.apply_fg_penalty_decision(
                    outcome, accept_play=False, penalty_index=original_idx
                )
            elif is_punt_penalty:
                return game.apply_punt_penalty_decision(
                    outcome, accept_penalty=True, penalty_index=original_idx
                )
            elif is_kickoff_penalty:
                return game.apply_kickoff_penalty_decision(
                    outcome, accept_penalty=True, penalty_index=original_idx,
                )
            else:
                return game.apply_penalty_decision(
                    outcome, accept_play=False, penalty_index=original_idx
                )


def handle_end_zone_interception_decision(
    game: PaydirtGameEngine, outcome, human_is_home: bool
):
    """Resolve an engine-pending own-end-zone interception return choice.

    The engine has already located the catch but has not rolled return dice or
    applied possession, clock or statistics. The human sees engine-provided
    catch depth, score and clock; the CPU uses the same core policy.

    Args:
        game: The game engine.
        outcome: Pending PlayOutcome from the engine.
        human_is_home: Whether the human controls the home team.

    Returns:
        The finalized PlayOutcome.
    """
    if not outcome.pending_end_zone_interception_return_decision:
        return outcome
    return_team_is_home = not game.state.is_home_possession
    return_team = outcome.int_return_team
    print("\n" + "=" * 70)
    print("  *** INTERCEPTION IN THE END ZONE ***")
    print("=" * 70)
    print(f"  {outcome.interception_return_situation}")
    if return_team_is_home != human_is_home:
        attempt_return = game._should_attempt_end_zone_return(
            return_team_is_home, outcome.int_catch_depth
        )
        choice = "attempt a return" if attempt_return else "take the touchback"
        print(f"\n  >> {return_team} (CPU) elects to {choice}")
    else:
        print(f"\n  Catch depth: {outcome.int_catch_depth} yard(s) deep in the end zone.")
        print("  [T] Take the automatic touchback")
        print("  [R] Attempt the return (end-zone depth counts against it)")
        while True:
            choice = input("  Your choice (T/R): ").strip().upper()
            if choice in {"T", "TOUCHBACK"}:
                attempt_return = False
                break
            if choice in {"R", "RETURN"}:
                attempt_return = True
                break
            print("  Enter T for touchback or R for return.")
    return game.apply_end_zone_interception_return_decision(outcome, attempt_return)


def handle_safety_free_kick(
    game: PaydirtGameEngine, kicking_home: bool, human_is_home: bool, cpu_ai,
    on_period_end: Callable[[int], None] | None = None,
):
    """Run the safety free kick and resolve any kickoff penalty first.

    The team that conceded the safety keeps possession only long enough to
    free-kick. A pending kickoff penalty must be decided before the loop asks
    for the next snap, otherwise the kicking team remains on the field.

    Args:
        game: The game engine.
        kicking_home: Whether the team that conceded the safety is home.
        human_is_home: Whether the human controls the home team.
        cpu_ai: Optional CPU coach.
        on_period_end: Forwarded to the touchdown sequence so a caller's own
            quarter handler does not repeat a banner the score already printed.

    Returns:
        The finalized free-kick outcome.
    """
    kicking_team = (
        game.state.home_chart.peripheral.short_name if kicking_home
        else game.state.away_chart.peripheral.short_name
    )
    print(f"\n  {kicking_team} free kick after safety...")
    outcome = game.safety_free_kick(use_punt=False)
    print(f"  {outcome.description}")
    if outcome.pending_penalty_decision and outcome.penalty_choice:
        # Kickoff penalties use the receiving team as "offense" (engine convention).
        is_human_offense = (not kicking_home) == human_is_home
        outcome = handle_penalty_decision(game, outcome, is_human_offense, human_is_home)
        print(f"  {outcome.description}")
    if on_period_end is None:
        return _complete_touchdown_sequence(game, outcome, human_is_home, cpu_ai)
    return _complete_touchdown_sequence(
        game, outcome, human_is_home, cpu_ai, on_period_end
    )


def get_human_defense_for_conversion(game: PaydirtGameEngine) -> DefenseType:
    """Collect a formation for the engine-provided untimed try situation."""
    legal = game.get_two_point_situation()["legal_defenses"]
    print("\n  Select defense for the two-point try:")
    for key, (formation, name, description) in DEFENSE_PLAYS.items():
        if formation in legal:
            print(f"    [{key}] {name}: {description}")
    while True:
        choice = input("\n  Your try defense (A-F): ").strip().upper()
        if choice in DEFENSE_PLAYS and DEFENSE_PLAYS[choice][0] in legal:
            return DEFENSE_PLAYS[choice][0]
        print("  Invalid defense. Choose A-F.")


def _period_ended_by_score(
    game: PaydirtGameEngine, quarter_before_play: int,
) -> int | None:
    """Return the Q1/Q3 period a scoring play just ended, or ``None``.

    A quarter-one/three score still owes an untimed try and a kickoff, and the
    kickoff is taken in the new period. Announcing the period end here lets the
    banner print with the score instead of on the next loop iteration, after
    the next period has already run. Halftime is the deliberate exception: the
    Q2 banner waits for the second-half kickoff, so this returns ``None`` for a
    half-ending score.
    """
    if quarter_before_play in (1, 3) and game.state.quarter == quarter_before_play + 1:
        return quarter_before_play
    return None


def _complete_touchdown_sequence(
    game: PaydirtGameEngine,
    outcome: PlayOutcome,
    human_is_home: bool,
    cpu_ai: ComputerAI | None = None,
    on_period_end: Callable[[int], None] | None = None,
) -> PlayOutcome:
    """Collect conversion/kickoff choices until the engine returns a non-TD result.

    Scoring and play resolution remain in the engine. Recheck every kickoff
    result so a return touchdown cannot fall through to a scrimmage prompt.

    Args:
        game: The game engine.
        outcome: The scoring play whose try and kick may still be owed.
        human_is_home: Whether the human controls the home team.
        cpu_ai: Optional CPU coach.
        on_period_end: Called with the Q1/Q3 period number when this score
            ended it, so a caller's own quarter-change handler does not
            announce the same period a second time.
    """
    # The engine decides whether a try is still owed (regulation tries are played
    # even after the clock expires) and whether any kick may follow it.
    while outcome.touchdown and game.can_attempt_conversion_after_touchdown():
        if outcome.clock_trace is not None:
            print(f"  {outcome.clock_trace.description}")
            # FLOW-043: the trace already reports "period ended"; announce the
            # quarter now so it precedes the untimed try and the kickoff, which
            # is taken in the new period.
            ended_quarter = _period_ended_by_score(game, outcome.clock_trace.start_quarter)
            if ended_quarter is not None:
                print(f"\n  END OF QUARTER {ended_quarter}")
                if on_period_end is not None:
                    on_period_end(ended_quarter)
        next_outcome = _run_try_and_kickoff(game, human_is_home, cpu_ai)
        if next_outcome is None:
            return outcome
        outcome = next_outcome
    return outcome


def _run_try_and_kickoff(
    game: PaydirtGameEngine, human_is_home: bool, cpu_ai: ComputerAI | None = None,
) -> PlayOutcome | None:
    """Run an owed conversion and any kickoff after the engine scored a TD.

    The touchdown's points and scoring-log entry already exist. This owns only
    the try choice and the kick that may follow; a game-ending or half-ending
    try returns ``None`` because no kick is taken.
    """
    scoring_home = game.state.is_home_possession
    human_scored = scoring_home == human_is_home
    two_point_allowed = game.season_rules.two_point_conversion
    go_for_two = False
    if human_scored and two_point_allowed:
        print("\n  *** POINT AFTER TOUCHDOWN ***")
        print("    [K] Kick extra point (1 point) - DEFAULT")
        print("    [2] Go for 2-point conversion")
        choice = input("\n  Your choice (K or 2, Enter for kick): ").strip().upper()
        go_for_two = choice == "2"
    elif not human_scored:
        go_for_two = two_point_allowed and cpu_should_go_for_two(game, cpu_ai, try_pending=True)

    if go_for_two:
        if human_scored:
            play_type = get_human_offense_play_for_conversion(game)
            defense_type = (cpu_ai or ComputerAI()).select_two_point_defense(game)
        else:
            team = game.state.possession_team.peripheral.short_name
            print(f"\n  {team} elects to go for 2-point conversion!")
            play_type = (cpu_ai or ComputerAI()).select_two_point_offense(game)
            defense_type = get_human_defense_for_conversion(game)
        _, _, description = game.attempt_two_point(play_type, defense_type)
    else:
        _, description = game.attempt_extra_point()
    print(f"\n  {description}")
    print(f"  Score: {game.get_score_str()}")
    if not game.can_kickoff_after_play():
        return None
    return _run_kickoff_after_score(game, scoring_home, human_is_home, cpu_ai)


def _run_kickoff_after_score(
    game: PaydirtGameEngine,
    kicking_home: bool,
    human_is_home: bool,
    cpu_ai: ComputerAI | None = None,
) -> PlayOutcome:
    """Take a kick the engine still owes after a score, including its fouls."""
    kicking_team = (
        game.state.home_chart if kicking_home else game.state.away_chart
    ).peripheral.short_name
    onside = get_kickoff_choice(game, kicking_home == human_is_home, cpu_ai)
    if onside:
        print(f"\n  {kicking_team} attempts an ONSIDE KICK!")
        outcome = game.onside_kick(kicking_home=kicking_home)
    else:
        print(f"\n  {kicking_team} kicks off...")
        outcome = game.kickoff(kicking_home=kicking_home)
    if outcome.pending_penalty_decision and outcome.penalty_choice:
        outcome = handle_penalty_decision(
            game, outcome, kicking_home != human_is_home, human_is_home
        )
    print(f"  {outcome.description}")
    if not outcome.touchdown and outcome.clock_trace is not None:
        print(f"  {outcome.clock_trace.description}")
    return outcome


def _offer_record_to_standings(
    year: int, home_team: str, home_score: int, away_team: str, away_score: int, week: int = 0
):
    """Offer to record the game result to season standings.

    Args:
        year: Season year
        home_team: Home team nickname
        home_score: Home team final score
        away_team: Away team nickname
        away_score: Away team final score
        week: Week number (0 = auto-assign based on game count)
    """
    from .standings import add_game_result

    print("\n" + "-" * 50)
    record = input("  Record this game to season standings? (y/n): ").strip().lower()

    if record == "y":
        success = add_game_result(
            year=year,
            home_team=home_team,
            home_score=home_score,
            away_team=away_team,
            away_score=away_score,
            week=week,
        )
        if success:
            week_str = f"Week {week} - " if week > 0 else ""
            print(f"  Game recorded: {week_str}{away_team} {away_score} @ {home_team} {home_score}")
        else:
            print("  Error: Could not record game (unknown team name?)")
            week_arg = f" --week {week}" if week > 0 else ""
            print(
                f'  You can manually add with: python -m paydirt.standings add {year} "{home_team}" {home_score} "{away_team}" {away_score}{week_arg}'
            )
    else:
        print("  Game not recorded.")
        week_arg = f" --week {week}" if week > 0 else ""
        print(
            f'  To record later: python -m paydirt.standings add {year} "{home_team}" {home_score} "{away_team}" {away_score}{week_arg}'
        )


def resume_game(
    save_file: str | None = None,
    difficulty: str = "medium",
    compact: bool = True,
    week: int = 0,
    coach_assist: str | None = None,
):
    """
    Resume a saved game from a save file.

    Args:
        save_file: Path to save file (default: paydirt_save.json)
        difficulty: CPU difficulty level
        compact: Display mode
        week: Week number for recording to standings (0 = auto-assign)
        coach_assist: Independent team-identity/coaching hints level
            (off, hints, full, or auto; None preserves the difficulty default)
    """
    global COMPACT_MODE, AI_HELPER_ENABLED
    resolved_coach_assist = resolve_coach_assist_level(difficulty, coach_assist)
    COMPACT_MODE = compact
    AI_HELPER_ENABLED = resolved_coach_assist != "off"

    filepath = save_file or DEFAULT_SAVE_FILE

    # Check if save file exists
    info = get_save_info(filepath)
    if info is None:
        print(f"No save file found at: {filepath}")
        print("Start a new game with: python -m paydirt --play")
        return

    # Show save info
    print("=" * 70)
    print("  PAYDIRT - Resume Saved Game")
    print("=" * 70)
    print(f"\n  Save file: {filepath}")
    print(f"  Saved at: {info['saved_at']}")
    print(f"  Game: {info['away_team']} @ {info['home_team']}")
    print(f"  Score: {info['away_score']} - {info['home_score']}")
    print(f"  Q{info['quarter']} {format_time(info['time_remaining'])}")

    print("\n  [Enter] Resume game")
    print("  [N] Start new game instead")
    choice = input("\n  Your choice: ").strip().upper()

    if choice == "N":
        run_interactive_game(
            difficulty=difficulty, compact=compact, coach_assist=coach_assist
        )
        return

    # Load the game
    result = load_game(filepath)
    if result is None:
        print("Failed to load save file.")
        return

    game, _human_is_away, human_is_home, pending_score = result

    # Determine human's team
    if human_is_home:
        human_chart = game.state.home_chart
    else:
        human_chart = game.state.away_chart

    away_chart = game.state.away_chart
    home_chart = game.state.home_chart

    cpu_ai = create_computer_ai(difficulty, game, cpu_is_home=not human_is_home)

    # FLOW-043: periods already announced with their score. The loop's own
    # transition handler consults this so it never repeats the banner, even
    # when the quarter changed inside a scoring chain that is still running.
    announced_periods: set[int] = set()

    def _sync_quarter(announced: int) -> None:
        announced_periods.add(announced)

    # Try to load AI opponent model data (for persistent learning)
    save_dir = os.path.dirname(filepath) or "."
    if cpu_ai.use_analysis:
        loaded_opponent_model = load_ai_data(
            game.state.away_chart.team_dir, game.state.home_chart.team_dir, save_dir
        )
        if loaded_opponent_model:
            cpu_ai.opponent_model = loaded_opponent_model

    print("\n  Resuming game...")
    print(f"  You are: {human_chart.peripheral.short_name} ({'Home' if human_is_home else 'Away'})")

    # A save may preserve a score whose follow-up procedure was still owed.
    # The engine already applied and logged the points; only the try or free
    # kick may run here. Never infer or add a score from field position.
    if pending_score in {"try", "touchdown"}:
        scoring_team_name = game.state.possession_team.peripheral.short_name
        print(f"\n  *** Recovery touchdown by {scoring_team_name} is already recorded ***")
        print(f"  Score: {game.get_score_str()}")

        # The engine owns eligibility: a game-ending overtime touchdown owes
        # no conversion even if an older caller passes a stale "try" marker.
        if not game.can_attempt_conversion_after_touchdown():
            pending_score = None
        else:
            # setup_for_pat is idempotent and places the ball at the 2. The try
            # itself is the only remaining scoring action; no points are added.
            game.setup_for_pat()
            outcome = _run_try_and_kickoff(game, human_is_home, cpu_ai)
            if outcome is not None:
                # A kickoff return can score too; keep the same possession-aware
                # follow-up the live loop uses instead of resuming at a stale snap.
                outcome = _complete_touchdown_sequence(game, outcome, human_is_home, cpu_ai, _sync_quarter)
            pending_score = None

    elif pending_score in {"safety_free_kick", "safety"}:
        scoring_team_name = game.state.defense_team.peripheral.short_name
        print(f"\n  *** Recovery safety by {scoring_team_name} is already recorded ***")
        print(f"  Score: {game.get_score_str()}")

        if not game.can_kickoff_after_play():
            pending_score = None
        else:
            input("\n  Press Enter for free kick...")
            # The conceding team keeps possession only for the free kick.
            kicking_home = game.state.is_home_possession
            outcome = handle_safety_free_kick(game, kicking_home, human_is_home, cpu_ai)
            pending_score = None

    elif pending_score == "kickoff":
        print("\n  *** Kickoff is already due after the recorded score ***")
        print(f"  Score: {game.get_score_str()}")
        input("\n  Press Enter for kickoff...")
        outcome = _run_kickoff_after_score(
            game, game.state.is_home_possession, human_is_home, cpu_ai
        )
        outcome = _complete_touchdown_sequence(game, outcome, human_is_home, cpu_ai)
        pending_score = None


    # Coach assist is independent of CPU difficulty.
    if resolved_coach_assist != "off":
        cpu_chart = away_chart if human_is_home else home_chart
        easy_mode_helper = create_easy_mode_helper(
            human_chart, cpu_chart, resolved_coach_assist
        )
    else:
        easy_mode_helper = None

    # Main game loop (same as run_interactive_game but starting from loaded state)
    play_num = 0
    last_human_offense: bool | None = None
    no_huddle_mode = False
    out_of_bounds = False
    in_bounds = False
    call_spike = False
    cpu_no_huddle = False
    last_quarter = game.state.quarter


    # The engine records the opening kicker (persisted in saves); legacy saves
    # fall back to its documented approximation.

    if game.has_pending_end_zone_interception:
        outcome = game._last_play_outcome
        outcome = handle_end_zone_interception_decision(game, outcome, human_is_home)
        print(f"  {outcome.description}")
        # Use the same scoring follow-up as the live loop. A deferred return can
        # finish as a touchdown with a try/kickoff or as a safety with a free
        # kick; printing the description alone would resume at a stale snap.
        if outcome.safety:
            print(f"  Score: {game.get_score_str()}")
            if game.should_kickoff_after_score():
                outcome = handle_safety_free_kick(
                    game, game.state.is_home_possession, human_is_home, cpu_ai
                )
        elif outcome.touchdown:
            outcome = _complete_touchdown_sequence(
                game, outcome, human_is_home, cpu_ai, _sync_quarter
            )

    while not game.state.game_over:
        play_num += 1

        # Check if quarter changed
        if game.state.quarter != last_quarter:
            if last_quarter == 2 and game.state.quarter == 3:
                print("\n  END OF QUARTER 2")
                print("\n" + "=" * 70)
                print("  HALFTIME")
                print("=" * 70)
                display_box_score(game, "HALFTIME STATS")
                input("\n  Press Enter for 2nd half kickoff...")

                second_half_kicking_home = game.second_half_kicking_home()
                kicking_team = (
                    home_chart.peripheral.short_name
                    if second_half_kicking_home
                    else away_chart.peripheral.short_name
                )
                is_human_kicking = second_half_kicking_home == human_is_home
                onside = get_kickoff_choice(game, is_human_kicking, cpu_ai)

                if onside:
                    print(f"\n  {kicking_team} attempts an ONSIDE KICK to start the 2nd half!")
                    outcome = game.onside_kick(kicking_home=second_half_kicking_home)
                else:
                    print(f"\n  {kicking_team} kicks off to start the 2nd half...")
                    outcome = game.kickoff(kicking_home=second_half_kicking_home)

                # Handle kickoff penalty decision if applicable
                if outcome.pending_penalty_decision and outcome.penalty_choice:
                    is_human_offense = second_half_kicking_home != human_is_home
                    outcome = handle_penalty_decision(
                        game, outcome, is_human_offense, human_is_home
                    )

                print(f"  {outcome.description}")
                outcome = _complete_touchdown_sequence(game, outcome, human_is_home, cpu_ai, _sync_quarter)
                print(f"  {game.state.possession_team.peripheral.short_name} will start at {game.state.field_position_str()}")
                last_human_offense = None
            elif last_quarter < 4 and last_quarter not in announced_periods:
                # FLOW-043: a score may already have announced this period.
                print(f"\n  END OF QUARTER {last_quarter}")

            last_quarter = game.state.quarter

        # Check for end of game conditions
        if game.is_period_expired() and game.has_untimed_down():
            print("\n" + "\n".join(untimed_down_notice()))
        elif game.is_period_expired():
            if game.state.is_overtime:
                if game.state.game_over:
                    break
                continue
            elif game.state.quarter == 4:
                if game.needs_overtime():
                    print("\n" + "=" * 70)
                    print("  END OF REGULATION - GAME TIED!")
                    print("=" * 70)
                    display_box_score(game, "END OF REGULATION")

                    ot_msg = game.start_overtime()
                    print(f"\n  {ot_msg}")

                    rules = game.get_overtime_rules()
                    print(f"  Overtime period: {rules.period_length_minutes:.0f} minutes")

                    kicking_home = not game.state.ot_coin_toss_winner_is_home
                    kicking_team = (
                        home_chart.peripheral.short_name
                        if kicking_home
                        else away_chart.peripheral.short_name
                    )
                    print(f"\n  {kicking_team} kicks off to start overtime...")
                    outcome = game.kickoff(kicking_home=kicking_home)

                    if outcome.pending_penalty_decision and outcome.penalty_choice:
                        is_human_offense = kicking_home != human_is_home
                        outcome = handle_penalty_decision(
                            game, outcome, is_human_offense, human_is_home
                        )

                    print(f"  {outcome.description}")
                    outcome = _complete_touchdown_sequence(game, outcome, human_is_home, cpu_ai, _sync_quarter)
                    print(f"  {game.state.possession_team.peripheral.short_name} will start at {game.state.field_position_str()}")
                    last_human_offense = None
                    continue
                else:
                    break
            elif game.state.quarter < 4:
                game.state.quarter += 1
                game.state.time_remaining = 15.0
                if game.state.quarter == 3:
                    game.state.reset_timeouts_for_half()
                continue

        is_human_offense = game.state.is_home_possession == human_is_home
        display_game_status(game, human_chart, is_human_offense)
        last_human_offense = _arm_coach_assist_for_possession(
            easy_mode_helper, is_human_offense, last_human_offense
        )

        # Get play calls
        if is_human_offense:
            play_type, no_huddle_mode, out_of_bounds, in_bounds, call_timeout, call_spike = (
                get_human_offense_play(game, no_huddle_mode, easy_mode_helper)
            )

            if play_type is None:
                filepath = save_game(
                    game,
                    human_is_away=not human_is_home,
                    human_is_home=human_is_home,
                    cpu_ai=cpu_ai,
                )
                print(f"\n  *** GAME SAVED to {filepath} ***")
                print("  Use 'python -m paydirt --load' to resume")
                continue

            def_type = cpu_ai.select_defense(game)
            if play_type not in (PlayType.PUNT, PlayType.FIELD_GOAL):
                _record_coach_assist(easy_mode_helper, "record_opponent_defense", def_type)
            print(f"  Defense shows: {def_type.value.replace('_', ' ').title()}")
        else:
            call_timeout = False
            out_of_bounds = False
            in_bounds = False
            cpu_punt_short_drop = False
            cpu_punt_coffin_yards = 0

            if game.state.down == 4:
                (
                    play_type,
                    cpu_oob,
                    cpu_no_huddle,
                    cpu_punt_short_drop,
                    cpu_punt_coffin_yards,
                    call_spike,
                ) = cpu_ai.select_offense_with_clock_management(game)
                if cpu_oob:
                    out_of_bounds = True
                if cpu_no_huddle:
                    cpu_team = game.state.possession_team.peripheral.short_name
                    print(f"\n  {cpu_team} in NO-HUDDLE offense!")

                if play_type == PlayType.PUNT:
                    cpu_team = game.state.possession_team.peripheral.short_name
                    if cpu_punt_short_drop:
                        print(
                            f"\n  {cpu_team} uses SHORT-DROP PUNT on 4th and {game.state.yards_to_go}"
                        )
                    elif cpu_punt_coffin_yards > 0:
                        print(
                            f"\n  {cpu_team} uses COFFIN-CORNER PUNT ({cpu_punt_coffin_yards} yards subtracted) on 4th and {game.state.yards_to_go}"
                        )
                    else:
                        print(f"\n  {cpu_team} punts on 4th and {game.state.yards_to_go}")
                    def_type = DefenseType.STANDARD
                elif play_type == PlayType.FIELD_GOAL:
                    cpu_team = game.state.possession_team.peripheral.short_name
                    fg_dist = 100 - game.state.ball_position + 17
                    print(f"\n  {cpu_team} attempts a {fg_dist}-yard field goal")
                    def_type = DefenseType.STANDARD
                else:
                    cpu_team = game.state.possession_team.peripheral.short_name
                    print(
                        f"\n  *** {cpu_team} is going for it on 4th and {game.state.yards_to_go}! ***"
                    )
                    def_type, call_timeout = get_human_defense_play(game, easy_mode_helper)
                    if def_type is None:
                        filepath = save_game(
                            game,
                            human_is_away=not human_is_home,
                            human_is_home=human_is_home,
                            cpu_ai=cpu_ai,
                        )
                        print(f"\n  *** GAME SAVED to {filepath} ***")
                        print("  Use 'python -m paydirt --load' to resume")
                        continue
                    print(f"\n  Defense: {DEFENSE_PLAYS[def_type.value][1]}")
                    print(f"  Offense runs: {_offense_call_line(play_type, out_of_bounds=out_of_bounds, in_bounds=in_bounds, no_huddle=cpu_no_huddle, call_timeout=False, call_spike=call_spike)}")
            else:
                def_type, call_timeout = get_human_defense_play(game, easy_mode_helper)
                cpu_punt_short_drop = False
                cpu_punt_coffin_yards = 0
                if def_type is None:
                    filepath = save_game(
                        game,
                        human_is_away=not human_is_home,
                        human_is_home=human_is_home,
                        cpu_ai=cpu_ai,
                    )
                    print(f"\n  *** GAME SAVED to {filepath} ***")
                    print("  Use 'python -m paydirt --load' to resume")
                    continue
                (
                    play_type,
                    cpu_oob,
                    cpu_no_huddle,
                    cpu_punt_short_drop,
                    cpu_punt_coffin_yards,
                    call_spike,
                ) = cpu_ai.select_offense_with_clock_management(game)
                if cpu_oob:
                    out_of_bounds = True
                if cpu_no_huddle:
                    cpu_team = game.state.possession_team.peripheral.short_name
                    print(f"\n  {cpu_team} in NO-HUDDLE offense!")
                print(f"\n  Defense: {DEFENSE_PLAYS[def_type.value][1]}")
                print(f"  Offense runs: {_offense_call_line(play_type, out_of_bounds=out_of_bounds, in_bounds=in_bounds, no_huddle=cpu_no_huddle, call_timeout=False, call_spike=call_spike)}")

        time_before_play = game.state.time_remaining
        quarter_before_play = game.state.quarter
        offense_was_home = game.state.is_home_possession
        down_before_play = game.state.down
        distance_before_play = game.state.yards_to_go
        two_min_warning_before = game.state.two_minute_warning_called
        timeouts_before_play = (game.state.home_timeouts, game.state.away_timeouts)
        cpu_call_timeout = bool(
            not is_human_offense
            and cpu_ai
            and play_type not in (PlayType.PUNT, PlayType.FIELD_GOAL)
            and cpu_ai.should_call_timeout_on_offense(game)
        )
        cpu_defensive_timeout = bool(
            is_human_offense and cpu_ai and cpu_ai.should_call_timeout_on_defense(game)
        )
        punt_short_drop = False
        punt_coffin_corner_yards = 0
        if is_human_offense and play_type == PlayType.PUNT:
            punt_short_drop, punt_coffin_corner_yards = get_punt_options(game)
        elif not is_human_offense and play_type == PlayType.PUNT:
            punt_short_drop = cpu_punt_short_drop
            punt_coffin_corner_yards = cpu_punt_coffin_yards

        outcome = game.run_play_with_penalty_procedure(
            play_type,
            def_type,
            out_of_bounds_designation=out_of_bounds,
            in_bounds_designation=in_bounds,
            punt_short_drop=punt_short_drop,
            punt_coffin_corner_yards=punt_coffin_corner_yards,
            no_huddle=no_huddle_mode if is_human_offense else cpu_no_huddle,
            call_timeout=(call_timeout if is_human_offense else cpu_call_timeout),
            call_spike=call_spike,
            call_defensive_timeout=cpu_defensive_timeout or (call_timeout and not is_human_offense),
        )

        if outcome.pending_penalty_decision and outcome.penalty_choice:
            outcome = handle_penalty_decision(game, outcome, is_human_offense, human_is_home)
        if outcome.pending_end_zone_interception_return_decision:
            outcome = handle_end_zone_interception_decision(game, outcome, human_is_home)

        defensive_timeout_requested = cpu_defensive_timeout or (call_timeout and not is_human_offense)
        defense_timeout_used = outcome.defensive_timeout_used or (defensive_timeout_requested and game.apply_defensive_timeout(
            outcome,
            time_before_play=time_before_play,
            quarter_before_play=quarter_before_play,
            offense_was_home=offense_was_home,
            two_minute_warning_before=two_min_warning_before,
            timeouts_before_play=timeouts_before_play,
        ))
        display_play_result(game, outcome, play_type, def_type, human_chart, offense_was_home)
        if outcome.timeout_used:
            mins = int(game.state.time_remaining)
            secs = int((game.state.time_remaining % 1) * 60)
            team_name = "CPU DEFENSIVE " if cpu_defensive_timeout and defense_timeout_used else (
                "CPU " if cpu_call_timeout else ""
            )
            print(f"\n  *** {team_name}TIMEOUT - Clock stops at {mins}:{secs:02d} ***")
        elif (call_timeout or cpu_call_timeout) and not outcome.touchdown:
            play_seconds = (time_before_play - game.state.time_remaining) * 60
            _, skip_msg = game._should_apply_timeout_after_play(
                outcome, play_seconds, quarter_before_play, time_before_play
            )
            if skip_msg:
                attributed = skip_msg
                if cpu_defensive_timeout and defense_timeout_used:
                    attributed = skip_msg.replace(
                        "[Timeout SKIPPED", "[CPU DEFENSIVE Timeout SKIPPED", 1
                    )
                print(f"  {attributed}")

        if cpu_ai and cpu_ai.use_analysis and cpu_ai.opponent_model and is_human_offense:
            from paydirt.play_resolver import is_passing_play

            cpu_ai.opponent_model.record_opponent_play(
                down=down_before_play,
                distance=distance_before_play,
                play_type=play_type.value if hasattr(play_type, "value") else str(play_type),
                yards_gained=outcome.yards_gained,
                is_pass=is_passing_play(play_type),
            )

        if not is_human_offense and play_type is not None:
            _record_coach_assist(
                easy_mode_helper, "record_opponent_offense",
                down_before_play, distance_before_play, play_type, outcome.yards_gained
            )

        if not two_min_warning_before and game.state.two_minute_warning_called:
            quarter_name = "first half" if game.state.quarter == 2 else "second half"
            print("\n" + "=" * 70)
            print("  *** TWO-MINUTE WARNING ***")
            print(f"  Official timeout - 2:00 remaining in the {quarter_name}")
            print("=" * 70)


        if outcome.field_goal_made:
            print(f"  Score: {game.get_score_str()}")
            if game.state.game_over:
                break

            if not game.should_kickoff_after_score(quarter_before_play):
                continue

            kicking_home = game.state.is_home_possession
            kicking_team = (
                home_chart.peripheral.short_name
                if kicking_home
                else away_chart.peripheral.short_name
            )

            is_human_kicking = kicking_home == human_is_home
            onside = get_kickoff_choice(game, is_human_kicking, cpu_ai)

            if onside:
                print(f"\n  {kicking_team} attempts an ONSIDE KICK!")
                outcome = game.onside_kick(kicking_home=kicking_home)
            else:
                print(f"\n  {kicking_team} kicks off...")
                outcome = game.kickoff(kicking_home=kicking_home)

            if outcome.pending_penalty_decision and outcome.penalty_choice:
                is_human_offense = kicking_home != human_is_home
                outcome = handle_penalty_decision(game, outcome, is_human_offense, human_is_home)

            print(f"  {outcome.description}")
            outcome = _complete_touchdown_sequence(game, outcome, human_is_home, cpu_ai, _sync_quarter)
            last_human_offense = None
            continue

        if outcome.safety:
            print(f"  Score: {game.get_score_str()}")
            if game.state.game_over:
                break
            if not game.should_kickoff_after_score():
                continue  # Half-ending safety: the scheduled second-half kickoff follows.

            kicking_home = game.state.is_home_possession

            outcome = handle_safety_free_kick(
                game, kicking_home, human_is_home, cpu_ai, _sync_quarter
            )
            last_human_offense = None
            continue

        if outcome.touchdown:
            outcome = _complete_touchdown_sequence(
                game, outcome, human_is_home, cpu_ai, _sync_quarter,
            )
            last_human_offense = None
            continue

        # display_play_result owns the final turnover-on-downs announcement.

    # Game over
    print("\n" + "=" * 70)
    print("  FINAL")
    print("=" * 70)
    display_box_score(game, "FINAL STATS")

    if game.state.home_score > game.state.away_score:
        winner = home_chart.peripheral.short_name
    elif game.state.away_score > game.state.home_score:
        winner = away_chart.peripheral.short_name
    else:
        winner = "TIE"

    if winner != "TIE":
        print(f"\n  {winner} WINS!")
    else:
        print("\n  GAME ENDS IN A TIE!")

    if cpu_ai and cpu_ai.use_analysis and cpu_ai.opponent_model:
        tracker = cpu_ai.opponent_model.tracker
        total_plays = sum(len(plays) for plays in tracker.situation_plays.values())
        if total_plays > 0:
            total_runs = 0
            total_passes = 0
            for plays in tracker.situation_plays.values():
                for play in plays:
                    if play.value == "run":
                        total_runs += 1
                    elif play.value == "pass":
                        total_passes += 1

            run_pct = (total_runs / total_plays * 100) if total_plays > 0 else 0
            pass_pct = (total_passes / total_plays * 100) if total_plays > 0 else 0

            print("\n" + "=" * 70)
            print("  AI OPPONENT ANALYSIS SUMMARY")
            print("=" * 70)
            print("\n  Opponent (human) play tendencies:")
            print(f"    Total plays tracked: {total_plays}")
            print(f"    Run: {total_runs} ({run_pct:.0f}%)")
            print(f"    Pass: {total_passes} ({pass_pct:.0f}%)")

            streak = tracker.get_streak()
            if streak:
                print(
                    f"\n  Current streak detected: {streak.value.upper()} ({streak.value} plays in a row)"
                )

            if total_plays >= 5:
                print("\n  Tendencies by situation:")
                for name, tendency in _tendency_summary_rows(tracker):
                    if tendency.total_plays > 0:
                        print(
                            f"    {name}: {tendency.run_plays}R/{tendency.pass_plays}P"
                        )
            else:
                print(
                    f"\n  Need more plays to analyze specific situations (have {total_plays}, need 5)"
                )

            print("\n  AI used this analysis to help defend against you!")

            human_won = (human_is_home and game.state.home_score > game.state.away_score) or (
                not human_is_home and game.state.away_score > game.state.home_score
            )
            if human_won:
                print("\n  Result: You won! The AI learned from its mistakes.")
            else:
                print("\n  Result: AI won! Its analysis helped predict your plays.")

    _offer_record_to_standings(
        year=home_chart.peripheral.year,
        home_team=home_chart.peripheral.team_nickname,
        home_score=game.state.home_score,
        away_team=away_chart.peripheral.team_nickname,
        away_score=game.state.away_score,
        week=week,
    )


if __name__ == "__main__":
    run_interactive_game()  # noqa: F821


def run_interactive_game(
    difficulty: str = "medium",
    compact: bool = False,
    week: int = 0,
    home_team: str | None = None,
    away_team: str | None = None,
    human_is_home: bool = True,
    is_playoff: bool = False,
    coach_assist: str | None = None,
):
    """
    Main interactive game loop.

    Args:
        difficulty: CPU difficulty level ('easy', 'medium', 'hard')
                   - easy: CPU aggression 0.3 (conservative)
                   - medium: CPU aggression 0.5 (balanced, default)
                   - hard: CPU aggression 0.6 (aggressive, optimal)
        compact: If True, use compact display mode with less verbose output
        week: Week number for recording to standings (0 = auto-assign)
        home_team: Home team name/path (optional)
        away_team: Away team name/path (optional)
        human_is_home: If True, human plays at home
        is_playoff: If True, this is a playoff game
        coach_assist: Independent team-identity/coaching hints level
            (off, hints, full, or auto; None preserves the difficulty default)
    """
    # Set global display mode
    global COMPACT_MODE, AI_HELPER_ENABLED
    resolved_coach_assist = resolve_coach_assist_level(difficulty, coach_assist)
    COMPACT_MODE = compact
    AI_HELPER_ENABLED = resolved_coach_assist != "off"


    # Coach assist helper - configured independently after team selection.
    easy_mode_helper = None
    if resolved_coach_assist != "off":
        # Will be set after team selection (need human_chart first)
        pass

    clear_screen()

    print("=" * 70)
    print("  PAYDIRT - Interactive Football Simulation")
    print("=" * 70)
    print()

    # Select teams - either from command line or interactive prompt
    if home_team or away_team:
        # Load teams from command line arguments
        from pathlib import Path

        from .chart_loader import find_team_charts, load_team_chart
        from .packaging import get_seasons_path

        # Find available teams
        seasons_dir = str(get_seasons_path())

        available_charts = find_team_charts(seasons_dir)

        # Create a lookup for team names
        team_lookup = {}
        for year, name, path in available_charts:
            # Normalize name for matching
            normalized = name.lower().replace(" ", "").replace("'", "")
            team_lookup[normalized] = path
            team_lookup[name.lower()] = path
            # Also add just the city or nickname
            parts = name.lower().split()
            if len(parts) >= 2:
                team_lookup[parts[-1]] = path  # last word (e.g., "cowboys")

        # Helper to find team path
        def find_team_path(team_name: str) -> str | None:
            if not team_name:
                return None
            # Try exact path first - check in all season paths
            for seasons_path in get_all_season_paths():
                possible_path = seasons_path / team_name
                if possible_path.exists():
                    return str(possible_path)
            if Path(team_name).exists():
                return team_name
            # Try lookup
            normalized = team_name.lower().replace(" ", "").replace("'", "")
            if normalized in team_lookup:
                return team_lookup[normalized]
            if team_name.lower() in team_lookup:
                return team_lookup[team_name.lower()]
            # Fall back to searching
            for year, name, path in available_charts:
                if team_name.lower() in name.lower():
                    return path

        # Parse team positions from command line
        # --away X means YOU play as X (away position)
        # --home X means YOU play as X (home position)
        # If both are specified, the FIRST one determines your team/position
        human_team_path = None
        cpu_team_path = None

        # Determine which team the human plays based on command line order
        # If -H comes first, human plays home; if -A comes first, human plays away
        # Check command line order by examining sys.argv
        import sys
        argv = sys.argv[1:]  # Skip the script name
        human_is_home_from_args = None
        
        # Find the order of -H and -A flags
        h_index = None
        a_index = None
        for i, arg in enumerate(argv):
            if arg == '-H' or arg == '--home':
                h_index = i
            elif arg == '-A' or arg == '--away':
                a_index = i
        
        if h_index is not None and a_index is not None:
            # Both specified - human plays as the FIRST team listed
            if h_index < a_index:
                human_is_home_from_args = True  # -H came first, human plays home
            else:
                human_is_home_from_args = False  # -A came first, human plays away
        elif h_index is not None:
            # Only -H specified - human plays home
            human_is_home_from_args = True
        elif a_index is not None:
            # Only -A specified - human plays away
            human_is_home_from_args = False
        
        # Use the args-determined value if available, otherwise default
        if human_is_home_from_args is not None:
            human_is_home = human_is_home_from_args

        # Parse team positions from command line
        # --away X means YOU play as X (away position)
        # --home X means YOU play as X (home position)
        # If both are specified, the FIRST one determines your team/position
        human_team_path = None
        cpu_team_path = None

        if away_team and not home_team:
            # Only --away specified - you play that team (away)
            human_team_path = find_team_path(away_team)
            human_is_home = False  # Human is away
            # Need to prompt for opponent
            cpu_team_path = None
        elif home_team and not away_team:
            # Only --home specified - you play that team (home)
            human_team_path = find_team_path(home_team)
            human_is_home = True  # Human is home
            # Need to prompt for opponent
            cpu_team_path = None
        elif home_team and away_team:
            # Both specified - use human_is_home to determine which is your team
            if human_is_home:
                # You play at home - your team is the --home flag
                human_team_path = find_team_path(home_team)
                cpu_team_path = find_team_path(away_team)
            else:
                # You play away - your team is the --away flag
                human_team_path = find_team_path(away_team)
                cpu_team_path = find_team_path(home_team)
        else:
            # No teams specified - will prompt
            pass  # human_is_home keeps its default value

        # Load the teams
        human_chart = load_team_chart(human_team_path) if human_team_path else None
        cpu_chart = load_team_chart(cpu_team_path) if cpu_team_path else None

        # If either team wasn't specified, prompt interactively
        if not human_chart:
            print("Select your team:")
            human_chart = select_team("Select YOUR team:")
        if not cpu_chart:
            print("\nSelect your opponent:")
            cpu_chart = select_team("Select OPPONENT team:", exclude=None)

        human_name = human_chart.peripheral.short_name
        cpu_name = cpu_chart.peripheral.short_name
    else:
        # Original interactive team selection
        print("Select your team:")
        human_chart = select_team("Select YOUR team:")
        human_name = human_chart.peripheral.short_name

        print("\nSelect your opponent:")
        cpu_chart = select_team("Select OPPONENT team:", exclude=None)
        cpu_name = cpu_chart.peripheral.short_name

    # Home/Away selection - skip if specified via parameters
    if home_team or away_team:
        # Teams specified on command line - use human_is_home parameter (default True)
        if human_is_home:
            away_chart, home_chart = cpu_chart, human_chart
        else:
            away_chart, home_chart = human_chart, cpu_chart
    else:
        # Interactive team selection
        print("\nDo you want to be Home or Away?")
        print("  [H] Home (kick off first)")
        print("  [A] Away (receive first)")
        print("  [Enter] = Home (default)")

        while True:
            choice = input("\nYour choice: ").strip().upper()
            if choice == "":
                choice = "H"
            if choice in ["H", "A"]:
                break
            print("Enter H or A")

        if choice == "H":
            away_chart, home_chart = cpu_chart, human_chart
            human_is_home = True
        else:
            away_chart, home_chart = human_chart, cpu_chart
            human_is_home = False

    # Create game
    game = PaydirtGameEngine(home_chart, away_chart)
    game.state.is_playoff = is_playoff

    clear_screen()
    print("=" * 70)
    print(f"  {away_chart.full_name}")
    print("  vs")
    print(f"  {home_chart.full_name}")
    print("=" * 70)
    print(f"\n  You are: {human_name} ({'Home' if human_is_home else 'Away'})")
    print(f"  Power Rating: {human_chart.peripheral.power_rating}")
    print(f"\n  Opponent: {cpu_name}")
    print(f"  Power Rating: {cpu_chart.peripheral.power_rating}")

    # Coin flip
    print("\n  " + "-" * 40)
    print("  COIN FLIP")
    print("  " + "-" * 40)

    coin_result = random.choice(["HEADS", "TAILS"])
    print(f"  The coin lands... {coin_result}!")

    # Human calls the toss
    print("\n  You call the toss:")
    print("    [H] Heads")
    print("    [T] Tails")
    print("  [Enter] = Heads (default)")

    while True:
        call = input("  Your call: ").strip().upper()
        if call == "":
            call = "H"
        if call in ["H", "T"]:
            break
        print("  Enter H or T")

    human_call = "HEADS" if call == "H" else "TAILS"
    human_won_toss = human_call == coin_result

    if human_won_toss:
        print(f"\n  You called {human_call} - YOU WIN THE TOSS!")
        print("\n  What do you want to do?")
        print("    [R] Receive the ball")
        print("    [K] Kick off")
        print("  [Enter] = Receive (default)")

        while True:
            choice = input("  Your choice: ").strip().upper()
            if choice == "":
                choice = "R"
            if choice in ["R", "K"]:
                break
            print("  Enter R or K")

        human_receives_first = choice == "R"
        if human_receives_first:
            print(f"  You elect to RECEIVE. {cpu_name} will kick off.")
        else:
            print(f"  You elect to KICK. {cpu_name} will receive.")
    else:
        print(f"\n  You called {human_call} - {cpu_name} wins the toss!")
        # CPU always elects to receive (simple AI)
        human_receives_first = False
        print(f"  {cpu_name} elects to RECEIVE.")

    # Track who receives at start of 2nd half (opposite of 1st half)

    # Determine who kicks first based on coin flip result
    if human_is_home:
        # Human is home team
        if human_receives_first:
            first_half_kicking_home = False  # Away (CPU) kicks
        else:
            first_half_kicking_home = True  # Home (human) kicks
    else:
        # Human is away team
        if human_receives_first:
            first_half_kicking_home = True  # Home (CPU) kicks
        else:
            first_half_kicking_home = False  # Away (human) kicks

    cpu_ai = create_computer_ai(difficulty, game, cpu_is_home=not human_is_home)

    # FLOW-043: periods already announced with their score. The loop's own
    # transition handler consults this so it never repeats the banner, even
    # when the quarter changed inside a scoring chain that is still running.
    announced_periods: set[int] = set()

    def _sync_quarter(announced: int) -> None:
        announced_periods.add(announced)

    # Human-facing default: choose own-end-zone interception returns after the
    # catch depth, score and clock are known. The CPU uses its situation policy.
    game.set_end_zone_interception_policy(human_is_home, "ask")
    game.set_end_zone_interception_policy(not human_is_home, "auto")

    # Coach assist is independent of CPU difficulty.
    if resolved_coach_assist != "off":
        easy_mode_helper = create_easy_mode_helper(
            human_chart, cpu_chart, resolved_coach_assist
        )
    else:
        easy_mode_helper = None

    # Display difficulty setting
    difficulty_names = {"easy": "Easy", "medium": "Medium", "hard": "Hard"}
    print(f"\n  CPU Difficulty: {difficulty_names.get(difficulty, 'Medium')}")
    if resolved_coach_assist != "off":
        print(f"  Coach Assist: {resolved_coach_assist.title()}")

    input("\n  Press Enter to start the game...")

    # Opening kickoff
    clear_screen()
    print("\n  OPENING KICKOFF")
    print("  " + "-" * 40)

    kicking_team = (
        home_chart.peripheral.short_name
        if first_half_kicking_home
        else away_chart.peripheral.short_name
    )
    # Allow kickoff choice (regular or onside) - even on opening kickoff!
    is_human_kicking = first_half_kicking_home == human_is_home
    onside = get_kickoff_choice(game, is_human_kicking, cpu_ai)

    if onside:
        print(f"\n  {kicking_team} attempts an ONSIDE KICK!")
        outcome = game.onside_kick(kicking_home=first_half_kicking_home)
    else:
        print(f"\n  {kicking_team} kicks off...")
        outcome = game.kickoff(kicking_home=first_half_kicking_home)

    # Handle kickoff penalty decision if applicable
    if outcome.pending_penalty_decision and outcome.penalty_choice:
        is_human_offense = first_half_kicking_home != human_is_home  # Receiving team is offense
        outcome = handle_penalty_decision(game, outcome, is_human_offense, human_is_home)

    print(f"  {outcome.description}")
    outcome = _complete_touchdown_sequence(game, outcome, human_is_home, cpu_ai)
    print(f"  {game.state.possession_team.peripheral.short_name} will start at {game.state.field_position_str()}")

    # Main game loop
    play_num = 0
    last_human_offense: bool | None = None
    no_huddle_mode = False  # Track No Huddle offense state
    out_of_bounds = False
    in_bounds = False
    call_spike = False
    cpu_no_huddle = False
    last_quarter = game.state.quarter  # Track quarter for detecting transitions

    while not game.state.game_over:
        play_num += 1

        # Check if quarter changed (game engine advances quarter automatically in _use_time)
        if game.state.quarter != last_quarter:
            # Quarter changed - handle transitions
            if last_quarter == 2 and game.state.quarter == 3:
                # Halftime - show stats and kickoff to start 3rd quarter
                print("\n  END OF QUARTER 2")
                print("\n" + "=" * 70)
                print("  HALFTIME")
                print("=" * 70)
                display_box_score(game, "HALFTIME STATS")
                input("\n  Press Enter for 2nd half kickoff...")

                # Team that kicked to start the game now receives
                second_half_kicking_home = not first_half_kicking_home
                kicking_team = (
                    home_chart.peripheral.short_name
                    if second_half_kicking_home
                    else away_chart.peripheral.short_name
                )
                # Allow kickoff choice at halftime too
                is_human_kicking = second_half_kicking_home == human_is_home
                onside = get_kickoff_choice(game, is_human_kicking, cpu_ai)

                if onside:
                    print(f"\n  {kicking_team} attempts an ONSIDE KICK to start the 2nd half!")
                    outcome = game.onside_kick(kicking_home=second_half_kicking_home)
                else:
                    print(f"\n  {kicking_team} kicks off to start the 2nd half...")
                    outcome = game.kickoff(kicking_home=second_half_kicking_home)

                # Handle kickoff penalty decision if applicable
                if outcome.pending_penalty_decision and outcome.penalty_choice:
                    is_human_offense = second_half_kicking_home != human_is_home
                    outcome = handle_penalty_decision(
                        game, outcome, is_human_offense, human_is_home
                    )

                print(f"  {outcome.description}")
                outcome = _complete_touchdown_sequence(game, outcome, human_is_home, cpu_ai, _sync_quarter)
                print(f"  {game.state.possession_team.peripheral.short_name} will start at {game.state.field_position_str()}")
                last_human_offense = None
            elif last_quarter < 4 and last_quarter not in announced_periods:
                # End of Q1 or Q3 - just announce, unless the score already did.
                print(f"\n  END OF QUARTER {last_quarter}")

            last_quarter = game.state.quarter

        # Check if quarter ended or overtime needed
        # But first check for untimed down (defensive penalty at 0:00)
        if game.is_period_expired() and game.has_untimed_down():
            print("\n" + "\n".join(untimed_down_notice()))
        elif game.is_period_expired():
            if game.state.is_overtime:
                # End of OT period - game engine handles this
                if game.state.game_over:
                    break
                # If not game over, continue OT
                continue
            elif game.state.quarter == 4:
                # End of Q4 - check for overtime
                if game.needs_overtime():
                    print("\n" + "=" * 70)
                    print("  END OF REGULATION - GAME TIED!")
                    print("=" * 70)
                    display_box_score(game, "END OF REGULATION")

                    # Start overtime
                    ot_msg = game.start_overtime()
                    print(f"\n  {ot_msg}")

                    rules = game.get_overtime_rules()
                    print(f"  Overtime period: {rules.period_length_minutes:.0f} minutes")
                    print(
                        f"  Format: {'Sudden Death' if rules.format.value == 'sudden_death' else 'Modified Sudden Death'}"
                    )

                    # OT kickoff
                    kicking_home = not game.state.ot_coin_toss_winner_is_home
                    kicking_team = (
                        home_chart.peripheral.short_name
                        if kicking_home
                        else away_chart.peripheral.short_name
                    )
                    print(f"\n  {kicking_team} kicks off to start overtime...")
                    outcome = game.kickoff(kicking_home=kicking_home)

                    # Handle kickoff penalty decision if applicable
                    if outcome.pending_penalty_decision and outcome.penalty_choice:
                        is_human_offense = kicking_home != human_is_home
                        outcome = handle_penalty_decision(
                            game, outcome, is_human_offense, human_is_home
                        )

                    print(f"  {outcome.description}")
                    outcome = _complete_touchdown_sequence(game, outcome, human_is_home, cpu_ai, _sync_quarter)
                    print(f"  {game.state.possession_team.peripheral.short_name} will start at {game.state.field_position_str()}")
                    last_human_offense = None
                    continue
                else:
                    # Game over (not tied)
                    break
            elif game.state.quarter < 4:
                # Safety net: time expired in Q1-Q3 but quarter wasn't advanced
                # (can happen if timeout reverted the quarter with tiny residual time)
                # Force the quarter transition that _use_time() would normally handle
                game.state.quarter += 1
                game.state.time_remaining = 15.0
                if game.state.quarter == 3:
                    game.state.reset_timeouts_for_half()
                continue  # Re-enter loop to handle quarter change detection

        # Determine if human is on offense or defense
        is_human_offense = game.state.is_home_possession == human_is_home

        display_game_status(game, human_chart, is_human_offense)
        last_human_offense = _arm_coach_assist_for_possession(
            easy_mode_helper, is_human_offense, last_human_offense
        )

        # Get play calls
        if is_human_offense:
            # Human on offense
            play_type, no_huddle_mode, out_of_bounds, in_bounds, call_timeout, call_spike = (
                get_human_offense_play(game, no_huddle_mode, easy_mode_helper)
            )

            # Check for save command (play_type is None)
            if play_type is None:
                filepath = save_game(
                    game,
                    human_is_away=not human_is_home,
                    human_is_home=human_is_home,
                    cpu_ai=cpu_ai,
                )
                print(f"\n  *** GAME SAVED to {filepath} ***")
                print("  Use 'python -m paydirt --load' to resume")
                continue

            # Computer selects defense (hidden)
            def_type = cpu_ai.select_defense(game)
            if play_type not in (PlayType.PUNT, PlayType.FIELD_GOAL):
                _record_coach_assist(easy_mode_helper, "record_opponent_defense", def_type)

            print(f"  Defense shows: {def_type.value.replace('_', ' ').title()}")
        else:
            # Human on defense
            # On 4th down, CPU decides FIRST so we know if they're punting/kicking
            # This avoids asking for defensive call when CPU is just going to punt
            call_timeout = False
            call_spike = False
            out_of_bounds = False
            in_bounds = False
            cpu_punt_short_drop = False
            cpu_punt_coffin_yards = 0
            cpu_call_spike = False

            if game.state.down == 4:
                # CPU makes 4th down decision first (with clock management)
                (
                    play_type,
                    cpu_oob,
                    cpu_no_huddle,
                    cpu_punt_short_drop,
                    cpu_punt_coffin_yards,
                    cpu_call_spike,
                ) = cpu_ai.select_offense_with_clock_management(game)
                call_spike = cpu_call_spike
                if cpu_oob:
                    out_of_bounds = True
                if cpu_no_huddle:
                    cpu_team = game.state.possession_team.peripheral.short_name
                    print(f"\n  {cpu_team} in NO-HUDDLE offense!")

                if play_type == PlayType.PUNT:
                    # CPU punts - no defensive call needed
                    cpu_team = game.state.possession_team.peripheral.short_name
                    if cpu_punt_short_drop:
                        print(
                            f"\n  {cpu_team} uses SHORT-DROP PUNT on 4th and {game.state.yards_to_go}"
                        )
                    elif cpu_punt_coffin_yards > 0:
                        print(
                            f"\n  {cpu_team} uses COFFIN-CORNER PUNT ({cpu_punt_coffin_yards} yards subtracted) on 4th and {game.state.yards_to_go}"
                        )
                    else:
                        print(f"\n  {cpu_team} punts on 4th and {game.state.yards_to_go}")
                    def_type = DefenseType.STANDARD  # Default, doesn't matter for punt
                elif play_type == PlayType.FIELD_GOAL:
                    # CPU kicks FG - no defensive call needed
                    cpu_team = game.state.possession_team.peripheral.short_name
                    fg_dist = 100 - game.state.ball_position + 17
                    print(f"\n  {cpu_team} attempts a {fg_dist}-yard field goal")
                    def_type = DefenseType.STANDARD  # Default, doesn't matter for FG
                else:
                    # CPU is going for it! Now ask for defensive call
                    cpu_team = game.state.possession_team.peripheral.short_name
                    print(
                        f"\n  *** {cpu_team} is going for it on 4th and {game.state.yards_to_go}! ***"
                    )
                    def_type, call_timeout = get_human_defense_play(game, easy_mode_helper)
                    # Check for save command (def_type is None)
                    if def_type is None:
                        filepath = save_game(
                            game,
                            human_is_away=not human_is_home,
                            human_is_home=human_is_home,
                            cpu_ai=cpu_ai,
                        )
                        print(f"\n  *** GAME SAVED to {filepath} ***")
                        print("  Use 'python -m paydirt --load' to resume")
                        continue
                    print(f"\n  Defense: {DEFENSE_PLAYS[def_type.value][1]}")
                    print(f"  Offense runs: {_offense_call_line(play_type, out_of_bounds=out_of_bounds, in_bounds=in_bounds, no_huddle=cpu_no_huddle, call_timeout=False, call_spike=call_spike)}")
            else:
                # Normal down - get defensive call first, then CPU selects offense
                def_type, call_timeout = get_human_defense_play(game, easy_mode_helper)
                # Initialize CPU punt options for non-4th-down case
                cpu_punt_short_drop = False
                cpu_punt_coffin_yards = 0
                # Check for save command (def_type is None)
                if def_type is None:
                    filepath = save_game(
                        game,
                        human_is_away=not human_is_home,
                        human_is_home=human_is_home,
                        cpu_ai=cpu_ai,
                    )
                    print(f"\n  *** GAME SAVED to {filepath} ***")
                    print("  Use 'python -m paydirt --load' to resume")
                    continue
                # Get play with clock management flags
                (
                    play_type,
                    cpu_oob,
                    cpu_no_huddle,
                    cpu_punt_short_drop,
                    cpu_punt_coffin_yards,
                    cpu_call_spike,
                ) = cpu_ai.select_offense_with_clock_management(game)
                call_spike = cpu_call_spike
                if cpu_oob:
                    out_of_bounds = True
                if cpu_no_huddle:
                    cpu_team = game.state.possession_team.peripheral.short_name
                    print(f"\n  {cpu_team} in NO-HUDDLE offense!")

                print(f"\n  Defense: {DEFENSE_PLAYS[def_type.value][1]}")
                print(f"  Offense runs: {_offense_call_line(play_type, out_of_bounds=out_of_bounds, in_bounds=in_bounds, no_huddle=cpu_no_huddle, call_timeout=False, call_spike=call_spike)}")

        time_before_play = game.state.time_remaining
        quarter_before_play = game.state.quarter
        offense_was_home = game.state.is_home_possession
        down_before_play = game.state.down
        distance_before_play = game.state.yards_to_go
        two_min_warning_before = game.state.two_minute_warning_called
        timeouts_before_play = (game.state.home_timeouts, game.state.away_timeouts)
        cpu_defensive_timeout = bool(
            is_human_offense and cpu_ai and cpu_ai.should_call_timeout_on_defense(game)
        )
        # Initialize punt options
        punt_short_drop = False
        punt_coffin_corner_yards = 0
        if is_human_offense and play_type == PlayType.PUNT:
            punt_short_drop, punt_coffin_corner_yards = get_punt_options(game)
        elif not is_human_offense and play_type == PlayType.PUNT:
            # CPU is punting - use CPU's punt options
            punt_short_drop = cpu_punt_short_drop
            punt_coffin_corner_yards = cpu_punt_coffin_yards

        # Determine if CPU should call timeout (when CPU is on offense)
        cpu_call_timeout = False
        if (
            not is_human_offense
            and cpu_ai
            and play_type not in (PlayType.PUNT, PlayType.FIELD_GOAL)
        ):
            cpu_call_timeout = cpu_ai.should_call_timeout_on_offense(game)

        outcome = game.run_play_with_penalty_procedure(
            play_type,
            def_type,
            out_of_bounds_designation=out_of_bounds,
            in_bounds_designation=in_bounds,
            punt_short_drop=punt_short_drop,
            punt_coffin_corner_yards=punt_coffin_corner_yards,
            no_huddle=no_huddle_mode if is_human_offense else cpu_no_huddle,
            call_spike=call_spike,
            call_timeout=(call_timeout if is_human_offense else False) or cpu_call_timeout,
            call_defensive_timeout=cpu_defensive_timeout or (call_timeout and not is_human_offense),
        )

        if outcome.pending_penalty_decision and outcome.penalty_choice:
            outcome = handle_penalty_decision(game, outcome, is_human_offense, human_is_home)
        if outcome.pending_end_zone_interception_return_decision:
            outcome = handle_end_zone_interception_decision(game, outcome, human_is_home)

        defensive_timeout_requested = cpu_defensive_timeout or (call_timeout and not is_human_offense)
        defense_timeout_used = outcome.defensive_timeout_used or (defensive_timeout_requested and game.apply_defensive_timeout(
            outcome,
            time_before_play=time_before_play,
            quarter_before_play=quarter_before_play,
            offense_was_home=offense_was_home,
            two_minute_warning_before=two_min_warning_before,
            timeouts_before_play=timeouts_before_play,
        ))
        display_play_result(game, outcome, play_type, def_type, human_chart, offense_was_home)

        # Display modifier results
        if outcome.timeout_used:
            mins = int(game.state.time_remaining)
            secs = int((game.state.time_remaining % 1) * 60)
            team_name = "CPU DEFENSIVE" if cpu_defensive_timeout and defense_timeout_used else (
                "CPU" if cpu_call_timeout else None
            )
            if team_name:
                print(f"\n  *** {team_name} TIMEOUT - Clock stops at {mins}:{secs:02d} ***")
            else:
                print(f"\n  *** TIMEOUT - Clock stops at {mins}:{secs:02d} ***")
        elif (call_timeout or cpu_call_timeout) and not outcome.touchdown:
            # Timeout was called but skipped (incomplete, OOB, or short play)
            play_seconds = (time_before_play - game.state.time_remaining) * 60
            _, skip_msg = game._should_apply_timeout_after_play(
                outcome, play_seconds, quarter_before_play, time_before_play
            )
            if skip_msg:
                attributed = skip_msg
                if cpu_defensive_timeout and defense_timeout_used:
                    attributed = skip_msg.replace(
                        "[Timeout SKIPPED", "[CPU DEFENSIVE Timeout SKIPPED", 1
                    )
                print(f"  {attributed}")

        if outcome.spike_used:
            mins = int(game.state.time_remaining)
            secs = int((game.state.time_remaining % 1) * 60)
            print(f"\n  *** SPIKE - Clock stops at {mins}:{secs:02d} ***")
        elif call_spike and not outcome.touchdown:
            # Spike was called but skipped (incomplete or short play)
            play_seconds = (time_before_play - game.state.time_remaining) * 60
            _, skip_msg = game._should_apply_spike_after_play(outcome, play_seconds)
            if skip_msg:
                print(f"  {skip_msg}")

        # Record opponent play for tendency tracking (if AI is using analysis)
        if cpu_ai and cpu_ai.use_analysis and cpu_ai.opponent_model and is_human_offense:
            from paydirt.play_resolver import is_passing_play

            cpu_ai.opponent_model.record_opponent_play(
                down=down_before_play,
                distance=distance_before_play,
                play_type=play_type.value if hasattr(play_type, "value") else str(play_type),
                yards_gained=outcome.yards_gained,
                is_pass=is_passing_play(play_type),
            )

        if not is_human_offense and play_type is not None:
            _record_coach_assist(
                easy_mode_helper, "record_opponent_offense",
                down_before_play, distance_before_play, play_type, outcome.yards_gained
            )

        if not two_min_warning_before and game.state.two_minute_warning_called:
            quarter_name = "first half" if game.state.quarter == 2 else "second half"
            print("\n" + "=" * 70)
            print("  *** TWO-MINUTE WARNING ***")
            print(f"  Official timeout - 2:00 remaining in the {quarter_name}")
            print("=" * 70)

        # Handle field goal made - kickoff after score
        if outcome.field_goal_made:
            print(f"  Score: {game.get_score_str()}")
            if game.state.game_over:
                break

            if not game.should_kickoff_after_score(quarter_before_play):
                continue

            # Kickoff after field goal
            kicking_home = game.state.is_home_possession
            kicking_team = (
                home_chart.peripheral.short_name
                if kicking_home
                else away_chart.peripheral.short_name
            )

            is_human_kicking = kicking_home == human_is_home
            onside = get_kickoff_choice(game, is_human_kicking, cpu_ai)

            if onside:
                print(f"\n  {kicking_team} attempts an ONSIDE KICK!")
                outcome = game.onside_kick(kicking_home=kicking_home)
            else:
                print(f"\n  {kicking_team} kicks off...")
                outcome = game.kickoff(kicking_home=kicking_home)

            # Handle kickoff penalty decision if applicable
            if outcome.pending_penalty_decision and outcome.penalty_choice:
                is_human_offense = kicking_home != human_is_home
                outcome = handle_penalty_decision(game, outcome, is_human_offense, human_is_home)

            print(f"  {outcome.description}")
            outcome = _complete_touchdown_sequence(game, outcome, human_is_home, cpu_ai, _sync_quarter)
            last_human_offense = None
            continue

        # Handle safety - free kick after score
        if outcome.safety:
            print(f"  Score: {game.get_score_str()}")
            if game.state.game_over:
                break
            if not game.should_kickoff_after_score():
                continue  # Half-ending safety: the scheduled second-half kickoff follows.

            # Free kick after safety
            kicking_home = game.state.is_home_possession

            outcome = handle_safety_free_kick(
                game, kicking_home, human_is_home, cpu_ai, _sync_quarter
            )
            last_human_offense = None
            continue

        if outcome.touchdown:
            outcome = _complete_touchdown_sequence(
                game, outcome, human_is_home, cpu_ai, _sync_quarter,
            )
            last_human_offense = None
            continue

        # display_play_result owns the final turnover-on-downs announcement.

    # Game over
    print("\n" + "=" * 70)
    print("  FINAL")
    print("=" * 70)
    display_box_score(game, "FINAL STATS")

    # Determine winner
    if game.state.home_score > game.state.away_score:
        winner = home_chart.peripheral.short_name
    elif game.state.away_score > game.state.home_score:
        winner = away_chart.peripheral.short_name
    else:
        winner = "TIE"

    if winner != "TIE":
        print(f"\n  {winner} WINS!")
    else:
        print("\n  GAME ENDS IN A TIE!")

    # Print AI opponent analysis summary (hard mode only)
    if cpu_ai and cpu_ai.use_analysis and cpu_ai.opponent_model:
        tracker = cpu_ai.opponent_model.tracker
        total_plays = sum(len(plays) for plays in tracker.situation_plays.values())
        if total_plays > 0:
            total_runs = 0
            total_passes = 0
            for plays in tracker.situation_plays.values():
                for play in plays:
                    if play.value == "run":
                        total_runs += 1
                    elif play.value == "pass":
                        total_passes += 1

            run_pct = (total_runs / total_plays * 100) if total_plays > 0 else 0
            pass_pct = (total_passes / total_plays * 100) if total_plays > 0 else 0

            print("\n" + "=" * 70)
            print("  AI OPPONENT ANALYSIS SUMMARY")
            print("=" * 70)
            print("\n  Opponent (human) play tendencies:")
            print(f"    Total plays tracked: {total_plays}")
            print(f"    Run: {total_runs} ({run_pct:.0f}%)")
            print(f"    Pass: {total_passes} ({pass_pct:.0f}%)")

            streak = tracker.get_streak()
            if streak:
                print(
                    f"\n  Current streak detected: {streak.value.upper()} ({streak.value} plays in a row)"
                )

            if total_plays >= 5:
                print("\n  Tendencies by situation:")
                for name, tendency in _tendency_summary_rows(tracker):
                    if tendency.total_plays > 0:
                        print(
                            f"    {name}: {tendency.run_plays}R/{tendency.pass_plays}P"
                        )
            else:
                print(
                    f"\n  Need more plays to analyze specific situations (have {total_plays}, need 5)"
                )

            print("\n  AI used this analysis to help defend against you!")

            human_won = (human_is_home and game.state.home_score > game.state.away_score) or (
                not human_is_home and game.state.away_score > game.state.home_score
            )
            if human_won:
                print("\n  Result: You won! The AI learned from its mistakes.")
            else:
                print("\n  Result: AI won! Its analysis helped predict your plays.")

    # Offer to record game to standings
    _offer_record_to_standings(
        year=home_chart.peripheral.year,
        home_team=home_chart.peripheral.team_nickname,
        home_score=game.state.home_score,
        away_team=away_chart.peripheral.team_nickname,
        away_score=game.state.away_score,
        week=week,
    )


if __name__ == "__main__":
    run_interactive_game()
