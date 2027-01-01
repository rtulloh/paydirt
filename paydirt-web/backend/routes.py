from __future__ import annotations

import hashlib
import logging
import posixpath
import random
import re
import sys
import uuid
from copy import deepcopy
from datetime import datetime
from functools import wraps
from pathlib import Path
from typing import Any, Literal, Optional, get_type_hints

import yaml
from operations import FileAsset, OperationRegistry
from operations import OperationError as HTTPException
from pydantic import BaseModel, Field

# Make the repository root importable for source runs.
sys.path.insert(0, str(Path(__file__).parent.parent.parent))

from paydirt.packaging import get_all_season_paths, get_builtin_seasons_path

# For backwards compatibility - SEASONS_DIR points to built-in seasons
SEASONS_DIR = get_builtin_seasons_path()

from chart_viewer import ChartBookResponse, build_chart_book

from paydirt.ai_analysis import EasyModeHelper, PlayCategory, categorize_play
from paydirt.chart_loader import load_team_chart
from paydirt.commentary import clear_roster_cache
from paydirt.computer_ai import (
    cpu_should_accept_penalty,
    cpu_should_attempt_end_zone_return,
    cpu_should_onside_kick,
    create_computer_ai,
)
from paydirt.field_goal_advice import (
    field_goal_in_range,
    get_field_goal_advice,
)
from paydirt.game_engine import PaydirtGameEngine
from paydirt.game_state import TeamStats, team_stats_to_dict
from paydirt.play_presentation import (
    clean_play_narrative,
    defense_call_name,
    extract_compact_trace,
    format_compact_trace,
    offense_call_line,
)
from paydirt.play_resolver import DefenseType, PlayType, is_passing_play
from paydirt.season_rules import load_season_rules, parse_kickoff_snapshot
from paydirt.team_tendencies import load_team_tendencies
from paydirt.utils import fg_distance
from paydirt.web_narration import generate_web_narration

registry = OperationRegistry()

games: dict[str, dict[str, Any]] = {}


@registry.get("/api/health")
async def health_check():
    return {"status": "ok"}


# Canonical player topics, assembled for offline reading without a second manual.
GUIDE_PAGES = (
    "installation.md", "web-interface.md", "playing.md", "priority-chart.md", "clock-management.md",
    "ai-difficulty.md", "seasons.md", "chart-generator.md", "saved-games-and-standings.md",
)


def _guide_lines(content: str) -> list[tuple[str, bool]]:
    """Identify fenced code so examples are not rewritten or indexed as headings."""
    lines = []
    fence = ""
    for line in content.split("\n"):
        marker = re.match(r"^ {0,3}(\x60{3,}|~{3,})", line)
        in_code = bool(fence or marker)
        if marker:
            run = marker.group(1)
            if not fence:
                fence = run
            elif run[0] == fence[0] and len(run) >= len(fence) and not line[marker.end():].strip():
                fence = ""
        lines.append((line, in_code))
    return lines


def _guide_slug(text: str) -> str:
    """Heading slug shared with HelpGuide's Markdown anchor renderer."""
    return re.sub(r"[^\w -]", "", text.lower()).replace(" ", "-")


def _assemble_guide(docs_path: Path) -> str:
    """Join canonical topics and turn their relative links into offline anchors."""
    pages = {page: (docs_path / page).read_text(encoding="utf-8") for page in GUIDE_PAGES}
    anchors = {}
    titles = {}
    used = {"paydirt-user-guide"}
    for page, content in pages.items():
        local_used = set()
        for line, in_code in _guide_lines(content):
            heading = re.match(r"^#{1,6} (.+?)(?: +#+)?$", line) if not in_code else None
            if not heading:
                continue
            title = heading.group(1)
            base = _guide_slug(title)
            local = base
            suffix = 1
            while local in local_used:
                local = f"{base}-{suffix}"
                suffix += 1
            local_used.add(local)
            combined = base
            suffix = 1
            while combined in used:
                combined = f"{base}-{suffix}"
                suffix += 1
            used.add(combined)
            anchors[page, local] = combined
            if page not in titles:
                titles[page] = title
                anchors[page, ""] = combined

    def rewrite_link(match: re.Match, page: str) -> str:
        label, target = match.groups()
        if ":" in target or target.startswith("/"):
            return match.group(0)
        path, _, fragment = target.partition("#")
        target_page = path or page
        if target_page == "README.md":
            anchor = "paydirt-user-guide"
        else:
            anchor = anchors.get((target_page, fragment))
        if anchor is not None:
            return f"[{label}](#{anchor})"
        repo_path = posixpath.normpath(f"docs/{path}") if path else f"docs/{page}"
        url = f"https://github.com/rtulloh/paydirt/blob/main/{repo_path}"
        return f"[{label}]({url}{'#' + fragment if fragment else ''})"

    contents = ["# Paydirt User Guide", ""]
    contents.extend(f"- [{titles[page]}](#{anchors[page, '']})" for page in GUIDE_PAGES)
    for page, content in pages.items():
        contents.extend(["", "---", ""])
        for line, in_code in _guide_lines(content):
            contents.append(line if in_code else re.sub(
                r"(?<!!)\[([^\]]+)\]\(([^)]+)\)",
                lambda match, page=page: rewrite_link(match, page), line,
            ))
    return _filter_readme_for_guide("\n".join(contents))


def _filter_readme_for_guide(content: str) -> str:
    """
    Filter developer sections and rewrite guide image paths.

    Removes:
    - Architecture and Project Structure section
    - Release Packaging section

    Rewrites:
    - Image paths from docs/images/X.png to /api/docs/images/X.png
    """
    filtered_lines = []
    skip_until_next_h2 = False
    sections_to_skip = ["## Architecture and Project Structure", "## Release Packaging"]

    for line, in_code in _guide_lines(content):
        if in_code:
            if not skip_until_next_h2:
                filtered_lines.append(line)
            continue
        # Check if we hit a section to skip
        if any(line.startswith(section) for section in sections_to_skip):
            skip_until_next_h2 = True
            continue

        # Check if we hit a new H2 section (stop skipping)
        if skip_until_next_h2 and line.startswith("## "):
            skip_until_next_h2 = False

        # Add line if we're not skipping
        if not skip_until_next_h2:
            # Rewrite image paths to use API endpoint
            line = re.sub(
                r"!\[([^\]]*)\]\((?:docs/)?images/([^)]+)\)",
                r"![\1](/api/docs/images/\2)",
                line,
            )
            filtered_lines.append(line)

    return "\n".join(filtered_lines)


class GuideResponse(BaseModel):
    content: str
    title: str = "Paydirt User Guide"


@registry.get("/api/guide", response_model=GuideResponse)
async def get_guide():
    """Return the complete player manual from the repository's canonical topic files."""
    docs_path = _get_docs_path()
    if docs_path is None:
        raise HTTPException(status_code=404, detail="Guide not available")
    try:
        return GuideResponse(content=_assemble_guide(docs_path))
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail="Guide topic not available")
    except Exception as error:
        logging.getLogger(__name__).debug("Operation failed", exc_info=True)
        raise HTTPException(status_code=500, detail=f"Error reading guide: {error}")


def _get_docs_path() -> Optional[Path]:
    """Get the repository docs directory, or None when it is unavailable."""
    docs_path = Path(__file__).parent.parent.parent / "docs"
    return docs_path if docs_path.exists() else None


@registry.get("/api/docs/images/{image_name}")
async def get_doc_image(image_name: str):
    """
    Serve documentation images.

    Returns images from the docs/images directory for use in the guide.
    """
    # Validate image name to prevent path traversal
    if "/" in image_name or "\\" in image_name or ".." in image_name:
        raise HTTPException(status_code=400, detail="Invalid image name")

    # Only allow common image extensions
    allowed_extensions = {".png", ".jpg", ".jpeg", ".gif", ".svg", ".webp"}
    ext = Path(image_name).suffix.lower()
    if ext not in allowed_extensions:
        raise HTTPException(status_code=400, detail="Invalid image type")

    docs_path = _get_docs_path()
    if docs_path is None:
        raise HTTPException(status_code=404, detail="Documentation not available")

    image_path = docs_path / "images" / image_name
    if not image_path.exists():
        raise HTTPException(status_code=404, detail="Image not found")

    # Determine media type
    media_types = {
        ".png": "image/png",
        ".jpg": "image/jpeg",
        ".jpeg": "image/jpeg",
        ".gif": "image/gif",
        ".svg": "image/svg+xml",
        ".webp": "image/webp",
    }
    media_type = media_types.get(ext, "application/octet-stream")

    return FileAsset(image_path, media_type=media_type)


class Team(BaseModel):
    season: Optional[str] = None
    edition_id: Optional[str] = None
    id: str
    name: str
    short_name: Optional[str] = None
    team_color: Optional[str] = None
    city: Optional[str] = None
    state: Optional[str] = None
    tendencies: Optional[dict[str, Any]] = None


class PenaltyOptionModel(BaseModel):
    penalty_type: str
    raw_result: str
    yards: int
    description: str
    auto_first_down: bool = False
    is_pass_interference: bool = False
    result_preview: Optional[str] = None


class PenaltyChoiceModel(BaseModel):
    penalty_options: list[PenaltyOptionModel]
    offended_team: str
    offsetting: bool = False
    is_pass_interference: bool = False
    reroll_log: list[str] = []
    kick_phase: str = ""
    play_result_preview: Optional[str] = None


def _penalty_choice_model(choice) -> PenaltyChoiceModel:
    """Serialize the engine's PenaltyChoice, including its state previews."""
    return PenaltyChoiceModel(
        penalty_options=[
            PenaltyOptionModel(
                penalty_type=opt.penalty_type,
                raw_result=opt.raw_result,
                yards=opt.yards,
                description=opt.description,
                auto_first_down=opt.auto_first_down,
                is_pass_interference=getattr(opt, "is_pass_interference", False),
                result_preview=getattr(opt, "result_preview", None),
            )
            for opt in choice.penalty_options
        ],
        offended_team=choice.offended_team,
        offsetting=choice.offsetting,
        is_pass_interference=choice.is_pass_interference,
        reroll_log=choice.reroll_log or [],
        kick_phase=getattr(choice, "kick_phase", ""),
        play_result_preview=getattr(choice, "play_result_preview", None),
    )


def _pending_penalty_chooser(outcome, engine, human_is_home: bool) -> tuple[bool, bool]:
    """Return (human_decides, player_offense) for a pending penalty choice."""
    if outcome.play_type == PlayType.KICKOFF:
        kickoff_context = getattr(engine, "last_kickoff_context", None) or {}
        kicking_home = kickoff_context.get("kicking_home")
        if kicking_home is None:
            kicking_home = engine.state.is_home_possession
        player_offense = human_is_home != kicking_home
    else:
        player_offense = human_is_home == engine.state.is_home_possession
    offended_is_offense = outcome.penalty_choice.offended_team == "offense"
    human_decides = (offended_is_offense and player_offense) or (
        not offended_is_offense and not player_offense
    )
    return human_decides, player_offense


def _apply_pending_penalty_decision(engine, outcome, accept_penalty: bool, penalty_index: int):
    """Apply one pending penalty choice with the engine's play-type method."""
    if penalty_index is None:
        penalty_index = 0
    if outcome.play_type == PlayType.PUNT:
        return engine.apply_punt_penalty_decision(outcome, accept_penalty, penalty_index)
    if outcome.play_type == PlayType.FIELD_GOAL:
        return engine.apply_fg_penalty_decision(
            outcome, accept_play=not accept_penalty, penalty_index=penalty_index,
        )
    if outcome.play_type == PlayType.KICKOFF:
        return engine.apply_kickoff_penalty_decision(
            outcome, accept_penalty, penalty_index=penalty_index,
        )
    return engine.apply_penalty_decision(
        outcome, accept_play=not accept_penalty, penalty_index=penalty_index,
    )


class PlayResult(BaseModel):
    result: str
    yards: int
    description: str
    narrative: Optional[str] = None
    trace: Optional[str] = None
    turnover: bool = False
    scoring: bool = False
    touchdown: bool = False
    new_ball_position: int
    new_down: int
    new_yards_to_go: int
    new_score_home: int
    new_score_away: int
    possession_changed: bool = False
    game_over: bool = False
    quarter_changed: bool = False
    half_changed: bool = False
    pending_penalty_decision: bool = False
    penalty_choice: Optional[PenaltyChoiceModel] = None
    play_type: Optional[str] = None
    rule_explanation: Optional[str] = None
    defensive_timeout_used: bool = False
    conversion_success: Optional[bool] = None
    defense_points: int = 0
    # Engine-owned own-end-zone interception choice: catch location, score and
    # clock are known, but no return dice have been rolled and nothing applied.
    pending_end_zone_interception_return_decision: bool = False
    int_catch_depth: int = 0
    int_catch_field_position: str = ""
    interception_return_situation: str = ""
    int_return_team: str = ""

    headline: Optional[str] = None
    commentary: Optional[str] = None
    big_play_factor: int = 0
    big_play_type: str = "normal"
    is_gain: bool = False
    is_stuffed: bool = False
    is_big_play: bool = False
    is_explosive: bool = False
    is_interception: bool = False
    is_fumble: bool = False
    is_first_down: bool = False
    is_safety: bool = False
    is_sack: bool = False
    is_breakaway: bool = False


class ExtraPointResponse(BaseModel):
    success: bool
    description: str
    offense_call: Optional[str] = None
    defense_call: Optional[str] = None
    narrative: Optional[str] = None
    trace: Optional[str] = None
    new_score_home: int
    new_score_away: int
    game_state: dict[str, Any]
    is_kickoff: bool = True


class PATChoiceResponse(BaseModel):
    can_go_for_two: bool
    cpu_should_go_for_two: bool
    scoring_team_is_player: bool


class SeasonsResponse(BaseModel):
    seasons: list[str]


class TeamsResponse(BaseModel):
    teams: list[Team]


class NewGameRequest(BaseModel):
    player_team: str
    season: str
    player_season: Optional[str] = None
    opponent_season: Optional[str] = None
    play_as_home: bool = True
    opponent_team: Optional[str] = None
    difficulty: str = "medium"
    coach_assist: str = "off"
    # Legacy predeclared choices remain supported. Policies add "ask" (human
    # decision after the catch) and "auto" (CPU situation policy).
    player_attempt_end_zone_interception_returns: bool = False
    opponent_attempt_end_zone_interception_returns: bool = False
    player_end_zone_interception_policy: Optional[str] = None
    opponent_end_zone_interception_policy: Optional[str] = None


class GameStateResponse(BaseModel):
    game_id: str
    play_history: list[dict[str, Any]] = Field(default_factory=list)
    home_team: Team
    away_team: Team
    home_score: int
    away_score: int
    quarter: int
    time_remaining: int
    possession: str
    ball_position: int
    field_position: str = ""  # Pre-calculated from engine
    down: int
    yards_to_go: int
    game_over: bool
    home_timeouts: int = 3
    away_timeouts: int = 3
    player_offense: bool = True
    difficulty: str = "medium"
    human_team_id: Optional[str] = None
    cpu_team_id: Optional[str] = None
    human_is_home: Optional[bool] = None
    is_kickoff: bool = False
    pending_pat: bool = False
    pending_try_quarter: Optional[int] = None
    can_go_for_two: bool = False
    kickoff_onside_eligible: bool = False
    kickoff_onside_reason: Optional[str] = None
    is_overtime: bool = False
    ot_period: int = 0
    # Engine-owned: overtime has just begun and its opening kickoff is still owed.
    overtime_pending: bool = False
    # Engine-owned overtime toss: pending until the receiving side is chosen.
    ot_coin_toss_pending: bool = False
    ot_coin_toss_winner: Optional[str] = None
    ot_decision_type: Optional[str] = None
    ot_choice_team: Optional[str] = None
    # The home team's season rules govern a cross-season game, including OT.
    ot_rules: Optional[dict[str, Any]] = None
    home_stats: Optional[dict[str, Optional[int]]] = None
    away_stats: Optional[dict[str, Optional[int]]] = None
    season: str = "1983"  # Season year for replay saving
    rules_season: Optional[str] = None
    # Engine-owned: the first half has ended and the second-half kickoff is still owed.
    halftime_pending: bool = False
    # Engine-owned: a period is extended by an accepted defensive/offsetting foul.
    untimed_down_pending: bool = False
    # Engine-owned: the official two-minute warning fired in the current half.
    two_minute_warning_called: bool = False
    home_end_zone_interception_return: bool = False
    away_end_zone_interception_return: bool = False
    home_end_zone_interception_policy: str = "touchback"
    away_end_zone_interception_policy: str = "touchback"
    coach_available: bool = False
    coach_assist: str = "off"
    coach_panel_hidden: bool = False
    coach_briefing: Optional[dict[str, Any]] = None
    default_play: Optional[str] = None
    default_label: Optional[str] = None
    default_source: str = "classic"
    clock_tip: str = ""
    field_goal_advice: Optional[dict[str, Any]] = None


class NewGameResponse(BaseModel):
    game_id: str
    game_state: GameStateResponse
    difficulty: str = "medium"
    coach_available: bool = False
    coach_assist: str = "off"


class PlayRequest(BaseModel):
    game_id: str
    player_play: str
    cpu_play: Optional[str] = None
    short_drop: bool = False
    coffin_corner_yards: int = 0
    no_huddle: bool = False  # Mode, not a one-play modifier
    call_defensive_timeout: bool = False


class GameIdRequest(BaseModel):
    """Simple request model for endpoints that only need game_id."""

    game_id: str


class CoachAssistRequest(BaseModel):
    game_id: str
    coach_assist: Optional[str] = None
    coach_panel_hidden: Optional[bool] = None


class CPUPlayResponse(BaseModel):
    cpu_play: str


class ExecutePlayResponse(BaseModel):
    player_play: str
    cpu_play: str
    offense_play: Optional[str] = None
    defense_play: Optional[str] = None
    offense_call: Optional[str] = None
    defense_call: Optional[str] = None
    dice_roll_offense: int
    dice_roll_defense: int
    dice_details: Optional[dict[str, Any]] = None  # Full dice breakdown
    result: PlayResult
    game_state: GameStateResponse


def parse_dice_from_description(description: str) -> dict[str, Any]:
    """Parse dice values from play description like 'B1+W4+W3=17 [Off: B1+W1+W4=15, Def: R2+G1=3]'"""
    import re

    dice_info = {
        "offense": {"black": 0, "white1": 0, "white2": 0, "total": 0},
        "defense": {"red": 0, "green": 0, "total": 0},
    }

    offense_match = re.search(r"\[Off:\s*B(\d)\+W(\d)\+W(\d)=(\d+)", description)
    if offense_match:
        dice_info["offense"] = {
            "black": int(offense_match.group(1)),
            "white1": int(offense_match.group(2)),
            "white2": int(offense_match.group(3)),
            "total": int(offense_match.group(4)),
        }

    defense_match = re.search(r"Def:\s*R(\d)\+G(\d)=(\d+)", description)
    if defense_match:
        dice_info["defense"] = {
            "red": int(defense_match.group(1)),
            "green": int(defense_match.group(2)),
            "total": int(defense_match.group(3)),
        }

    return dice_info


def _dice_details_for_retained_result(result: Any) -> dict[str, Any] | None:
    """Return exact dice components retained by a penalty decision, if known."""
    if result is None or not hasattr(result, "result_type"):
        return None
    dice_details = parse_dice_from_description(getattr(result, "description", "") or "")
    if dice_details["defense"]["total"] == 0:
        defense_match = re.search(
            r"R(\d)\+G(\d)=(\d+)", getattr(result, "defense_dice", "") or "",
        )
        if defense_match:
            dice_details["defense"] = {
                "red": int(defense_match.group(1)),
                "green": int(defense_match.group(2)),
                "total": int(defense_match.group(3)),
            }
    # Never infer die faces from an offense total alone: one total can come from
    # several face combinations, and some synthesized faces do not exist.
    exact = {
        side: dice_details[side]
        for side in ("offense", "defense")
        if dice_details[side]["total"] > 0
    }
    return exact or None


def _confined_directory(parent: Path, identifier: str) -> Optional[Path]:
    """Resolve a single directory entry without escaping its configured parent."""
    if not isinstance(identifier, str) or not identifier or identifier in {".", ".."}:
        return None
    if "/" in identifier or "\\" in identifier or "\x00" in identifier:
        return None
    try:
        directory = parent / identifier
        if directory.is_dir() and directory.resolve().is_relative_to(parent.resolve()):
            return directory
    except (OSError, ValueError, RuntimeError):
        pass
    return None


def _team_directory(season_dir: Path, team_id: str) -> Optional[Path]:
    """Require team assets as well as their directory to stay in the season."""
    directory = _confined_directory(season_dir, team_id)
    if directory is None:
        return None
    try:
        if any(not child.resolve().is_relative_to(season_dir.resolve()) for child in directory.iterdir()):
            return None
    except (OSError, ValueError, RuntimeError):
        return None
    return directory


def load_team_info(season_dir: Path, team_id: str) -> Team:
    team_dir = _team_directory(season_dir, team_id)
    if team_dir is None:
        raise HTTPException(status_code=404, detail="Team not found")
    team_info = {"id": team_id, "name": team_id}

    yaml_file = team_dir / "team.yaml"
    if yaml_file.exists():
        with open(yaml_file) as f:
            data = yaml.safe_load(f)
            if data:
                team_info["name"] = data.get("team_name", team_id)
                team_info["short_name"] = data.get("short_name")
                team_info["team_color"] = data.get("team_color")
                team_info["city"] = data.get("city")
                team_info["state"] = data.get("state")

    team_info["season"] = season_dir.name
    team_info["edition_id"] = f"{season_dir.name}/{team_id}"
    team_info["tendencies"] = load_team_tendencies(team_dir).display_dict()
    return Team(**team_info)


def _calculate_post_play_state(
    ball_position: int,
    down: int,
    yards_to_go: int,
    play_result,
) -> dict:
    """
    Calculate the post-play down/distance/position for a pending penalty decision.

    When a penalty occurs, the engine state is NOT updated. This function calculates
    what the state WOULD BE if the offended team accepts the play result (declines penalty).
    """
    yards_gained = play_result.yards if hasattr(play_result, "yards") else 0
    turnover = play_result.turnover if hasattr(play_result, "turnover") else False

    # Calculate new ball position
    new_ball_position = ball_position + yards_gained
    if new_ball_position > 100:
        new_ball_position = 100
    elif new_ball_position < 0:
        new_ball_position = 0

    # Check for first down (yards >= yards_to_go)
    if yards_gained >= yards_to_go:
        return {
            "new_ball_position": new_ball_position,
            "new_down": 1,
            "new_yards_to_go": min(10, 100 - new_ball_position),
            "turnover": turnover,
        }
    else:
        return {
            "new_ball_position": new_ball_position,
            "new_down": down + 1,
            "new_yards_to_go": yards_to_go - yards_gained,
            "turnover": turnover,
        }


def _arm_follow_up_state(game: dict[str, Any], engine, outcome) -> tuple:
    """Record pending PAT/kickoff bookkeeping for a FINALIZED engine outcome.

    A pending penalty choice has recorded no score, so it leaves the spot,
    `pending_pat`, and `is_kickoff` untouched. The engine owns scoring; this
    only places the ball for the next engine-driven step.

    Returns:
        (scoring, is_pending_pat, pre_kickoff_ball_position)
    """
    # Recovery and campaign-final validation must follow the current outcome,
    # including the resolved replacement returned by a penalty decision.
    engine._last_play_outcome = outcome
    if outcome.pending_penalty_decision or outcome.pending_end_zone_interception_return_decision:
        game["pending_pat"] = False
        return False, False, None
    scoring = outcome.touchdown or outcome.field_goal_made or outcome.safety
    # Regulation tries are owed even after the clock expires; the engine recomputes
    # game-over after the try (RULE-002).
    is_pending_pat = outcome.touchdown and engine.can_attempt_conversion_after_touchdown()
    game["pending_pat"] = is_pending_pat
    pre_kickoff_ball_position = None
    if is_pending_pat:
        engine.setup_for_pat()
    elif outcome.touchdown:
        engine.setup_for_kickoff()  # Game-ending overtime TD: reset for consistency
    elif scoring and not engine.state.game_over:
        pre_kickoff_ball_position = engine.state.ball_position
        _arm_kickoff(game, engine, from_safety=outcome.safety)
    return scoring, is_pending_pat, pre_kickoff_ball_position


def _reject_pending_end_zone_action(engine) -> None:
    """Refuse a new game action until the end-zone return choice is resolved."""
    if engine.has_pending_end_zone_interception:
        raise HTTPException(
            status_code=409,
            detail="An end-zone interception return decision is pending; resolve it before the next action",
        )


def _arm_kickoff(game: dict[str, Any], engine, *, from_safety: bool = False) -> None:
    """Place the ball for the next kick the engine says is owed.

    A half-ending score is followed by the scheduled second-half kickoff by the
    opening receiver, never by the scoring team's kick.
    """
    if engine.needs_overtime():
        _start_owed_overtime(game, engine)
        return
    if engine.state.game_over:
        # A final try ends the game; nothing is kicked afterwards.
        game["is_kickoff"] = False
        game["safety_free_kick"] = False
        engine.setup_for_kickoff()  # Neutral spot for the final-state display.
        return
    if engine.overtime_decision_pending():
        # A tied period-ending try can open a later overtime period whose
        # receive/kick choice must resolve before any kickoff is armed.
        game["is_kickoff"] = False
        game["safety_free_kick"] = False
        return
    if engine.halftime_pending():
        engine.prepare_second_half_kickoff()
        game["safety_free_kick"] = False
    else:
        # Scoring team keeps possession to kick off; safety free kick is from the 20.
        engine.setup_for_kickoff(from_safety=from_safety)
        game["safety_free_kick"] = bool(from_safety)
    game["is_kickoff"] = True


def _overtime_rules_payload(engine) -> dict[str, Any]:
    """Describe the governing overtime rules for the browser screen.

    The home team's season directory owns the rules, so a cross-season "what if"
    game is described by its home edition, not by the chart years alone.
    """
    rules = engine.get_overtime_rules()
    return {
        "format": rules.format.value,
        "format_playoff": rules.get_format(is_playoff=True).value,
        "period_length_minutes": rules.period_length_minutes,
        "period_length_minutes_playoff": rules.get_period_length_minutes(is_playoff=True),
        "max_periods_regular": rules.max_periods_regular,
        "max_periods_playoff": rules.max_periods_playoff,
        "can_end_in_tie_regular": rules.can_end_in_tie_regular,
        "can_end_in_tie_playoff": rules.can_end_in_tie_playoff,
        "coin_toss_winner_receives": rules.coin_toss_winner_receives,
        "is_playoff": bool(engine.state.is_playoff),
    }


def _overtime_toss_pending(engine) -> bool:
    return bool(engine.state.is_overtime and not engine.state.ot_coin_toss_resolved)


def _start_owed_overtime(game: dict[str, Any], engine) -> bool:
    """Advance a tied, expired regulation game to its overtime coin toss.

    The core engine leaves Q4 at 0:00 for its caller to start overtime. Every
    finalized web action and checkpoint restore must do that here, before the
    response is built, so the browser never sits at a dead 0:00 regulation
    state. The opening possession stays unresolved until the toss is taken, so
    no kickoff is armed yet. Returns True only on the transition that started
    overtime.
    """
    if not engine.needs_overtime():
        return False
    engine.start_overtime(defer_coin_toss=True)
    game["pending_pat"] = False
    game["is_kickoff"] = False
    game["safety_free_kick"] = False
    game["overtime_pending"] = True
    return True


COACH_ASSIST_LEVELS = ("off", "hints", "full")
COACH_SUGGESTION_HISTORY_VERSION = 2
_OFFENSE_CHART_KEYS = {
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
_OFFENSE_KEY_LABELS = {
    "1": "Line Plunge",
    "2": "Off Tackle",
    "3": "End Run",
    "4": "Draw",
    "5": "Screen",
    "6": "Short Pass",
    "7": "Medium Pass",
    "8": "Long Pass",
    "9": "TE Short/Long",
    "Q": "QB Sneak",
    "P": "Punt",
    "F": "Field Goal",
}
_DEFENSE_LABELS = {
    "A": "Standard",
    "B": "Short Yardage",
    "C": "Spread",
    "D": "Short Pass",
    "E": "Long Pass",
    "F": "Blitz",
}


def _normalize_coach_assist(value: Any) -> str:
    level = "off" if value is None else str(value).strip().lower()
    if level not in COACH_ASSIST_LEVELS:
        raise HTTPException(
            status_code=400,
            detail=f"Unsupported coach assist level: {value!r}. Use off, hints, or full.",
        )
    return level


def _profile_active(profile: Any) -> bool:
    return profile is not None and not getattr(profile, "is_neutral", True)


def _coach_available_for_charts(home_chart: Any, away_chart: Any, human_is_home: bool) -> bool:
    own_chart, opponent_chart = (
        (home_chart, away_chart) if human_is_home else (away_chart, home_chart)
    )
    return (
        _profile_active(getattr(own_chart, "tendencies", None))
        or _profile_active(getattr(opponent_chart, "tendencies", None))
    )


def _coach_charts(game: dict[str, Any]) -> tuple[Any, Any]:
    engine = game["engine"]
    home_chart = getattr(engine.state, "home_chart", None)
    away_chart = getattr(engine.state, "away_chart", None)
    human_is_home = game.get(
        "human_is_home", game["home_team"].id == game.get("player_team_id")
    )
    return (home_chart, away_chart) if human_is_home else (away_chart, home_chart)


def _coach_available(game: dict[str, Any]) -> bool:
    own_chart, opponent_chart = _coach_charts(game)
    return (
        _profile_active(getattr(own_chart, "tendencies", None))
        or _profile_active(getattr(opponent_chart, "tendencies", None))
    )


def _effective_coach_assist(game: dict[str, Any]) -> str:
    mode = str(game.get("coach_assist") or "off").strip().lower()
    if mode not in COACH_ASSIST_LEVELS:
        mode = "off"
    return mode if _coach_available(game) else "off"


def _empty_coach_observations() -> dict[str, list[Any]]:
    return {"offense": [], "defense": [], "drive": []}


def _coach_observations(game: dict[str, Any]) -> dict[str, list[Any]]:
    observations = game.get("coach_observations")
    if not isinstance(observations, dict):
        observations = _empty_coach_observations()
        game["coach_observations"] = observations
    for key in ("offense", "defense", "drive"):
        if not isinstance(observations.get(key), list):
            observations[key] = []
    return observations


def _coach_suggestion_history(game: dict[str, Any]) -> list[dict[str, Any]]:
    history = game.get("coach_suggestion_history")
    if not isinstance(history, list):
        history = []
        game["coach_suggestion_history"] = history
    return history


def _coach_helper(game: dict[str, Any]) -> EasyModeHelper | None:
    mode = _effective_coach_assist(game)
    if mode == "off":
        return None
    own_chart, opponent_chart = _coach_charts(game)
    helper = EasyModeHelper(
        own_chart,
        opponent_chart,
        mode,
        str(game.get("difficulty") or "medium").lower(),
    )
    observations = _coach_observations(game)
    for item in observations["offense"]:
        if not isinstance(item, dict):
            continue
        try:
            down = int(item["down"])
            distance = int(item["distance"])
            play = str(item["play"])
            yards = int(item.get("yards", 0))
        except (KeyError, TypeError, ValueError):
            continue
        helper.record_opponent_offense(down, distance, play, yards)
    for call in observations["defense"]:
        try:
            helper.record_opponent_defense(DefenseType(str(call)))
        except (TypeError, ValueError):
            continue
    drive: list[PlayCategory] = []
    for item in observations["drive"]:
        if not isinstance(item, dict):
            continue
        if item.get("is_pass") is True:
            category = PlayCategory.PASS
        elif item.get("is_pass") is False:
            category = PlayCategory.RUN
        else:
            category = categorize_play(str(item.get("play", "")))
        if category != PlayCategory.SPECIAL:
            drive.append(category)
    helper.opponent_tracker.recent_plays = drive[-helper.opponent_tracker.max_recent_plays:]
    return helper


def _human_is_on_offense(game: dict[str, Any]) -> bool:
    engine = game["engine"]
    human_is_home = game.get(
        "human_is_home", game["home_team"].id == game.get("player_team_id")
    )
    return human_is_home == engine.state.is_home_possession


def _human_clock_context(game: dict[str, Any]) -> tuple[int, int]:
    state = game["engine"].state
    human_is_home = game.get(
        "human_is_home", game["home_team"].id == game.get("player_team_id")
    )
    human_score = state.home_score if human_is_home else state.away_score
    opponent_score = state.away_score if human_is_home else state.home_score
    timeouts = state.home_timeouts if human_is_home else state.away_timeouts
    return human_score - opponent_score, timeouts


def _classic_default_play(state: Any, player_offense: bool) -> tuple[str, str]:
    if player_offense:
        if state.down == 4:
            return "P", "Punt"
        return "7", "Medium Pass"
    if state.yards_to_go <= 2:
        return "B", "Short Yardage"
    return "A", "Standard"


def _field_goal_in_range(engine: Any) -> bool:
    return field_goal_in_range(engine)


def _coach_fourth_down_default(
    engine: Any, *, difficulty: str, coach_assist: str
) -> tuple[str, str]:
    advice = get_field_goal_advice(
        engine, difficulty=difficulty, coach_assist=coach_assist
    )
    if advice.offered and advice.recommended_play in ("F", "P"):
        if advice.recommended_play == "F":
            return "F", "Field Goal"
        return "P", "Punt"
    distance = fg_distance(engine.state.ball_position)
    if _field_goal_in_range(engine) and distance <= 45:
        return "F", "Field Goal"
    return "P", "Punt"


def _field_goal_advice_fields(
    game: dict[str, Any], player_offense: bool
) -> dict[str, Any] | None:
    if not player_offense:
        return None
    difficulty = str(game.get("difficulty") or "medium").lower()
    return get_field_goal_advice(
        game["engine"],
        difficulty=difficulty,
        coach_assist=_effective_coach_assist(game),
    ).to_dict()


def _sync_coach_side(game: dict[str, Any], player_offense: bool) -> None:
    if _effective_coach_assist(game) == "off":
        return
    side = "offense" if player_offense else "defense"
    if game.get("coach_side") != side:
        game["coach_side"] = side
        game["coach_briefing_id"] = int(game.get("coach_briefing_id", 0) or 0) + 1
        _coach_observations(game)["drive"] = []


def _coach_response_fields(
    game: dict[str, Any],
    player_offense: bool,
    *,
    record_offense_recommendation: bool = True,
) -> dict[str, Any]:
    available = _coach_available(game)
    mode = _effective_coach_assist(game)
    if not available or mode == "off":
        default_key, default_label = _classic_default_play(
            game["engine"].state, player_offense
        )
        return {
            "coach_available": available,
            "coach_assist": mode,
            "coach_briefing": None,
            "default_play": default_key,
            "default_label": default_label,
            "default_source": "classic",
            "clock_tip": "",
        }

    _sync_coach_side(game, player_offense)
    helper = _coach_helper(game)
    state = game["engine"].state
    if helper is None:
        default_key, default_label = _classic_default_play(state, player_offense)
        return {
            "coach_available": available,
            "coach_assist": mode,
            "coach_briefing": None,
            "default_play": default_key,
            "default_label": default_label,
            "default_source": "classic",
            "clock_tip": "",
        }

    score_diff, timeouts_remaining = _human_clock_context(game)
    ordered_suggestions: list[dict[str, Any]] = []
    if player_offense:
        suggestion_history = _coach_suggestion_history(game)
        for suggestion in helper.suggest_offense_plays(
            state.down,
            state.yards_to_go,
            3,
            ball_position=state.ball_position,
            history=getattr(game["engine"], "offensive_call_history", None),
            is_home=state.is_home_possession,
            recommendation_history=suggestion_history,
            record_recommendation=(
                record_offense_recommendation and state.down != 4
            ),
            quarter=state.quarter,
            time_remaining=state.time_remaining,
            score_diff=score_diff,
            timeouts_remaining=timeouts_remaining,
        ):
            key = _OFFENSE_CHART_KEYS.get(str(suggestion.get("play")))
            if key is None:
                continue
            ordered_suggestions.append(
                {
                    "key": key,
                    "play": str(suggestion.get("play", "")),
                    "label": _OFFENSE_KEY_LABELS.get(key, str(suggestion.get("play", ""))),
                    "target_yards": int(suggestion.get("target_yards", 0)),
                    "target_rate": float(suggestion.get("target_rate", 0)),
                    "success_rate": float(suggestion.get("success_rate", 0)),
                    "avg_yards": float(suggestion.get("avg_yards", 0)),
                    "coverage": float(suggestion.get("coverage", 0)),
                    "limited_data": bool(suggestion.get("limited_data", False)),
                    "recently_called": bool(suggestion.get("recently_called", False)),
                    "explanation": str(suggestion.get("explanation", "")),
                }
            )
    suggestions = ordered_suggestions if mode == "full" else []

    clock_tip = helper.get_clock_advice(
        state.quarter,
        state.time_remaining,
        score_diff,
        timeouts_remaining=timeouts_remaining,
        is_offense=player_offense,
    )

    if player_offense:
        if state.down == 4:
            default_key, default_label = _coach_fourth_down_default(
                game["engine"], difficulty=str(game.get("difficulty") or "medium").lower(),
                coach_assist=mode,
            )
            default_source = "coach"
        elif state.ball_position >= 95:
            if state.yards_to_go <= 1:
                default_key, default_label, default_source = "Q", "QB Sneak", "coach"
            elif ordered_suggestions and ordered_suggestions[0]["key"] in {
                "1",
                "2",
                "3",
                "4",
            }:
                default_key = ordered_suggestions[0]["key"]
                default_label = ordered_suggestions[0]["label"]
                default_source = "coach"
            else:
                default_key, default_label, default_source = "1", "Line Plunge", "coach"
        elif ordered_suggestions:
            default_key = ordered_suggestions[0]["key"]
            default_label = ordered_suggestions[0]["label"]
            default_source = "coach"
        else:
            default_key, default_label = _classic_default_play(state, True)
            default_source = "classic"
    else:
        choice = helper.suggest_defense(state.down, state.yards_to_go)
        if choice not in _DEFENSE_LABELS:
            default_key, default_label = _classic_default_play(state, False)
            default_source = "classic"
        else:
            default_key, default_label, default_source = choice, _DEFENSE_LABELS[choice], "coach"

    briefing_id = int(game.get("coach_briefing_id", 0) or 0)
    briefing = {
        "briefing_id": briefing_id,
        "auto_open": game.get("coach_panel_hidden") is not True,
        "mode": mode,
        "side": "offense" if player_offense else "defense",
        "own_lines": helper.own_coaching_lines(player_offense),
        "opponent_lines": helper.opponent_coaching_lines(player_offense),
        "observed_lines": helper.observed_sample_lines(
            player_offense, state.down, state.yards_to_go
        ),
        "clock_tip": clock_tip,
        "suggestions": suggestions,
    }
    return {
        "coach_available": available,
        "coach_assist": mode,
        "coach_briefing": briefing,
        "default_play": default_key,
        "default_label": default_label,
        "default_source": default_source,
        "clock_tip": clock_tip,
    }


def _apply_coach_assist(game: dict[str, Any], mode: str) -> None:
    previous = _effective_coach_assist(game)
    game["coach_assist"] = mode
    game["coach_available"] = _coach_available(game)
    if mode == "off":
        return
    side = "offense" if _human_is_on_offense(game) else "defense"
    previous_side = game.get("coach_side")
    game["coach_side"] = side
    if mode != previous or previous_side != side:
        game["coach_briefing_id"] = int(game.get("coach_briefing_id", 0) or 0) + 1


def _record_coach_observation(
    game: dict[str, Any],
    *,
    player_offense: bool,
    down: int,
    distance: int,
    offense_play: PlayType | None,
    defense_play: DefenseType | None,
    yards_gained: int,
) -> None:
    if _effective_coach_assist(game) == "off":
        return
    observations = _coach_observations(game)
    if player_offense:
        if (
            offense_play not in (
                PlayType.PUNT, PlayType.FIELD_GOAL, PlayType.KICKOFF,
                PlayType.SPIKE_BALL, PlayType.QB_KNEEL,
            )
            and isinstance(defense_play, DefenseType)
        ):
            observations["defense"].append(defense_play.value)
        return
    if offense_play is None:
        return
    category = categorize_play(offense_play.value)
    if category == PlayCategory.SPECIAL:
        return
    entry = {
        "down": int(down),
        "distance": int(distance),
        "play": offense_play.value,
        "yards": int(yards_gained),
        "is_pass": category == PlayCategory.PASS,
    }
    observations["offense"].append(entry)
    observations["drive"].append(entry)


def game_state_to_response(game: dict[str, Any], is_kickoff: Optional[bool] = None) -> GameStateResponse:
    human_is_home = game.get("human_is_home", game["home_team"].id == game.get("player_team_id"))
    is_home_possession = game["engine"].state.is_home_possession
    player_offense = human_is_home == is_home_possession
    pending_pat = game.get("pending_pat", False)
    # Use stored is_kickoff if not explicitly provided
    if is_kickoff is None:
        is_kickoff = game.get("is_kickoff", False)
    overtime_pending = bool(
        game.get("overtime_pending", False)
        and not game["engine"].state.ot_coin_toss_resolved
    )

    # Get can_go_for_two from season rules if PAT is pending
    can_go_for_two = False
    if pending_pat and hasattr(game["engine"], "season_rules"):
        can_go_for_two = game["engine"].season_rules.two_point_conversion

    engine = game["engine"]
    ot_coin_toss_pending = _overtime_toss_pending(engine)
    record_offense_recommendation = (
        player_offense
        and game.get("opening_kickoff_resolved", True)
        and not is_kickoff
        and not pending_pat
        and not engine.state.game_over
        and not engine.halftime_pending()
        and not overtime_pending
        and not ot_coin_toss_pending
        and not engine.has_pending_end_zone_interception
        and engine.state.down in (1, 2, 3)
    )
    pending_try_quarter = None
    if pending_pat:
        pending_try_quarter = engine.pending_try_quarter()
        if pending_try_quarter is None:
            pending_try_quarter = game.get("pending_try_quarter")
    kickoff_onside_reason = None
    kickoff_onside_eligible = False
    if is_kickoff:
        kicking_home = (
            engine.second_half_kicking_home()
            if engine.halftime_pending()
            else engine.state.is_home_possession
        )
        kickoff_onside_reason = engine.onside_kick_eligibility_reason(kicking_home)
        kickoff_onside_eligible = kickoff_onside_reason is None

    # Get team stats if available
    home_stats = None
    away_stats = None
    try:
        home_stats = team_stats_to_dict(getattr(engine.state, "home_stats", None))
        away_stats = team_stats_to_dict(getattr(engine.state, "away_stats", None))
    except Exception:
        logging.getLogger(__name__).debug("Operation failed", exc_info=True)

    response = GameStateResponse(
        game_id=game["game_id"],
        home_team=game["home_team"],
        away_team=game["away_team"],
        home_score=game["engine"].state.home_score,
        away_score=game["engine"].state.away_score,
        quarter=game["engine"].state.quarter,
        time_remaining=int(game["engine"].state.time_remaining * 60),
        possession="home" if is_home_possession else "away",
        ball_position=game["engine"].state.ball_position,
        field_position=game["engine"].state.field_position_str(),
        down=game["engine"].state.down,
        yards_to_go=game["engine"].state.yards_to_go,
        game_over=game["engine"].state.game_over,
        home_timeouts=game["engine"].state.home_timeouts,
        away_timeouts=game["engine"].state.away_timeouts,
        player_offense=player_offense,
        difficulty=str(game.get("difficulty") or "medium").lower(),
        home_end_zone_interception_return=game["engine"].home_end_zone_interception_return,
        away_end_zone_interception_return=game["engine"].away_end_zone_interception_return,
        home_end_zone_interception_policy=game["engine"].get_end_zone_interception_policy(True),
        away_end_zone_interception_policy=game["engine"].get_end_zone_interception_policy(False),
        human_team_id=game.get("player_team_id"),
        cpu_team_id=game.get("cpu_team_id"),
        human_is_home=human_is_home,
        is_kickoff=is_kickoff,
        pending_pat=pending_pat,
        pending_try_quarter=pending_try_quarter,
        can_go_for_two=can_go_for_two,
        kickoff_onside_eligible=kickoff_onside_eligible,
        kickoff_onside_reason=kickoff_onside_reason,
        is_overtime=game["engine"].state.is_overtime,
        overtime_pending=overtime_pending,
        ot_coin_toss_pending=ot_coin_toss_pending,
        ot_coin_toss_winner=(
            None if game["engine"].state.ot_coin_toss_winner_is_home is None
            else "home" if game["engine"].state.ot_coin_toss_winner_is_home else "away"
        ),
        ot_decision_type=(
            None if game["engine"].state.ot_coin_toss_resolved
            else game["engine"].state.ot_decision_type
        ),
        ot_choice_team=(
            None if game["engine"].state.ot_coin_toss_resolved
            or game["engine"].state.ot_choice_team_home is None
            else "home" if game["engine"].state.ot_choice_team_home else "away"
        ),
        ot_rules=_overtime_rules_payload(game["engine"]) if game["engine"].state.is_overtime else None,
        halftime_pending=game["engine"].halftime_pending(),
        untimed_down_pending=engine.has_untimed_down(),
        two_minute_warning_called=engine.state.two_minute_warning_called is True,
        ot_period=game["engine"].state.ot_period,
        home_stats=home_stats,
        away_stats=away_stats,
        season=game.get("season", "1983"),
        rules_season=str(game.get("rules_season") or game["engine"].season_rules.season),
        play_history=game.get("play_history", []),
        coach_panel_hidden=game.get("coach_panel_hidden") is True,
        field_goal_advice=_field_goal_advice_fields(game, player_offense),
        **_coach_response_fields(
            game,
            player_offense,
            record_offense_recommendation=record_offense_recommendation,
        ),
    )
    return response


def get_play_type_from_key(key: str) -> PlayType:
    play_map = {
        "1": PlayType.LINE_PLUNGE,
        "2": PlayType.OFF_TACKLE,
        "3": PlayType.END_RUN,
        "4": PlayType.DRAW,
        "5": PlayType.SCREEN,
        "6": PlayType.SHORT_PASS,
        "7": PlayType.MEDIUM_PASS,
        "8": PlayType.LONG_PASS,
        "9": PlayType.TE_SHORT_LONG,
        "Q": PlayType.QB_SNEAK,
        "K": PlayType.QB_KNEEL,
        "P": PlayType.PUNT,
        "F": PlayType.FIELD_GOAL,
        "S": PlayType.SPIKE_BALL,
        "H": PlayType.HAIL_MARY,
    }
    try:
        return play_map[key.upper()]
    except KeyError:
        raise ValueError(f"Invalid offensive play: {key!r}") from None


def get_defense_type_from_key(key: str) -> DefenseType:
    defense_map = {
        "A": DefenseType.STANDARD,
        "B": DefenseType.SHORT_YARDAGE,
        "C": DefenseType.SPREAD,
        "D": DefenseType.SHORT_PASS,
        "E": DefenseType.LONG_PASS,
        "F": DefenseType.BLITZ,
    }
    try:
        return defense_map[key.upper()]
    except KeyError:
        raise ValueError(f"Invalid defensive play: {key!r}") from None


def parse_play_with_modifiers(play_string: str) -> tuple[PlayType, dict]:
    """
    Parse play string with modifiers (e.g., '7S' -> PlayType.MEDIUM_PASS with spike modifier).

    Modifiers:
        + : out-of-bounds designation
        - : in-bounds designation
        T : timeout after play
        S : spike after play

    Returns:
        Tuple of (PlayType, dict with modifier flags)
    """
    # Extract base play (first character)
    if not play_string:
        raise ValueError("Play string cannot be empty")

    base_play = play_string[0].upper()
    modifiers = play_string[1:].upper()
    if any(modifier not in "+-TS" for modifier in modifiers):
        raise ValueError(f"Invalid offensive play modifiers: {play_string!r}")

    # Parse modifiers (only from suffix, not from base play)
    out_of_bounds = "+" in modifiers
    in_bounds = "-" in modifiers
    call_timeout = "T" in modifiers
    call_spike = "S" in modifiers

    # Base play is the first character (could be 'S' for spike ball play)
    play_char = base_play

    play_type = get_play_type_from_key(play_char)

    return play_type, {
        "call_spike": call_spike,
        "call_timeout": call_timeout,
        "out_of_bounds": out_of_bounds,
        "in_bounds": in_bounds,
    }


def _find_season_dir(season: str) -> Optional[Path]:
    """
    Find the directory for a season across all season paths.

    User seasons take precedence over built-in seasons.

    Args:
        season: Season year (e.g., "2026")

    Returns:
        Path to season directory, or None if not found
    """
    for seasons_path in get_all_season_paths():
        season_dir = _confined_directory(seasons_path, season)
        if season_dir is not None:
            try:
                if any(child.is_symlink() and not child.is_dir()
                       and not child.resolve().is_relative_to(season_dir.resolve())
                       for child in season_dir.iterdir()):
                    continue
            except (OSError, ValueError, RuntimeError):
                continue
            return season_dir
    return None


@registry.get("/api/seasons", response_model=SeasonsResponse)
async def get_seasons():
    # Collect seasons from all paths (user seasons + built-in)
    # Use a set to avoid duplicates, user paths come first so they take precedence
    seasons_set = set()

    for seasons_path in get_all_season_paths():
        if seasons_path.exists():
            for d in seasons_path.iterdir():
                # Only include directories with numeric names (valid season years)
                if d.name.isdigit() and _find_season_dir(d.name) is not None:
                    seasons_set.add(d.name)

    seasons = sorted(seasons_set, reverse=True)
    return {"seasons": seasons}


@registry.get("/api/teams", response_model=TeamsResponse)
@registry.get("/api/teams/{season}", response_model=TeamsResponse)
async def get_teams(season: str):
    season_dir = _find_season_dir(season)
    if season_dir is None:
        raise HTTPException(status_code=404, detail=f"Season '{season}' not found")

    teams = []
    for team_dir in sorted(season_dir.iterdir()):
        if _team_directory(season_dir, team_dir.name) is not None:
            teams.append(load_team_info(season_dir, team_dir.name))

    return {"teams": teams}


@registry.get("/api/season-rules")
async def get_season_rules(season: str):
    """
    Get season rules for a specific season.

    Args:
        season: Season year (e.g., "1972", "2026")
    """
    season_dir = _find_season_dir(season)
    if season_dir is None:
        raise HTTPException(status_code=404, detail=f"Season '{season}' not found")

    try:
        rules = load_season_rules(season_dir)
    except FileNotFoundError as e:
        raise HTTPException(status_code=404, detail=str(e))
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))

    return rules.to_dict()


def _extract_team_name(team_id: str, season: str) -> str:
    """Extract team name from 'season/team' format or return as-is."""
    if "/" in team_id:
        parts = team_id.split("/")
        if len(parts) == 2 and parts[0] == season:
            return parts[1]
    return team_id


@registry.post("/api/game/new", response_model=NewGameResponse)
async def new_game(request: NewGameRequest):
    requested_coach_assist = _normalize_coach_assist(request.coach_assist)
    player_season = request.player_season or request.season
    opponent_season = request.opponent_season or request.season
    player_team = _extract_team_name(request.player_team, player_season)
    opponent_team = (
        _extract_team_name(request.opponent_team, opponent_season) if request.opponent_team else None
    )
    player_dir = _find_season_dir(player_season)
    opponent_dir = _find_season_dir(opponent_season)
    if player_dir is None or opponent_dir is None:
        raise HTTPException(status_code=404, detail="Selected season not found")
    if _team_directory(player_dir, player_team) is None:
        raise HTTPException(status_code=404, detail="Player team not found")
    if opponent_team is None:
        candidates = [d.name for d in opponent_dir.iterdir()
                      if _team_directory(opponent_dir, d.name) is not None
                      and (opponent_season, d.name) != (player_season, player_team)]
        if not candidates:
            raise HTTPException(status_code=400, detail="No eligible opponent available")
        opponent_team = random.choice(candidates)
    if _team_directory(opponent_dir, opponent_team) is None:
        raise HTTPException(status_code=404, detail="Opponent team not found")
    if (player_season, player_team) == (opponent_season, opponent_team):
        raise HTTPException(status_code=400, detail="Player team and opponent team cannot be the same")
    player_team_id, cpu_team_id = player_team, opponent_team
    player_is_home = request.play_as_home
    human_plays_offense = random.choice([True, False])
    home_dir, away_dir = (player_dir, opponent_dir) if player_is_home else (opponent_dir, player_dir)
    home_id, away_id = (player_team, opponent_team) if player_is_home else (opponent_team, player_team)
    home_team = load_team_info(home_dir, home_id)
    away_team = load_team_info(away_dir, away_id)
    home_chart = load_team_chart(str(home_dir / home_id))
    away_chart = load_team_chart(str(away_dir / away_id))
    coach_available = _coach_available_for_charts(home_chart, away_chart, player_is_home)
    coach_assist = requested_coach_assist if coach_available else "off"

    game_id = f"game_{uuid.uuid4().hex[:8]}"

    engine = PaydirtGameEngine(home_chart, away_chart)
    try:
        if request.player_end_zone_interception_policy:
            engine.set_end_zone_interception_policy(
                player_is_home, request.player_end_zone_interception_policy
            )
        else:
            engine.set_end_zone_interception_return(
                player_is_home, request.player_attempt_end_zone_interception_returns)
        if request.opponent_end_zone_interception_policy:
            engine.set_end_zone_interception_policy(
                not player_is_home, request.opponent_end_zone_interception_policy
            )
        else:
            engine.set_end_zone_interception_return(
                not player_is_home, request.opponent_attempt_end_zone_interception_returns)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    difficulty = request.difficulty.lower() if request.difficulty else "medium"

    game = {
        "game_id": game_id,
        "home_team": home_team,
        "away_team": away_team,
        "human_plays_offense": human_plays_offense,
        "player_team_id": player_team_id,
        "cpu_team_id": cpu_team_id,
        "engine": engine,
        "ai": create_computer_ai(difficulty, engine, cpu_is_home=not player_is_home),
        "human_is_home": player_is_home,
        "created_at": datetime.now(),
        "season": home_dir.name,
        "difficulty": difficulty,
        "coach_available": coach_available,
        "coach_assist": coach_assist,
        "coach_observations": _empty_coach_observations(),
        "coach_briefing_id": 0,
        "coach_side": None,
        "opening_kickoff_resolved": False,
        "coach_suggestion_history_version": COACH_SUGGESTION_HISTORY_VERSION,
    }


    games[game_id] = game

    return NewGameResponse(
        game_id=game_id,
        game_state=game_state_to_response(game),
        difficulty=difficulty,
        coach_available=coach_available,
        coach_assist=coach_assist,
    )


@registry.post("/api/game/coach-assist")
async def set_coach_assist(request: CoachAssistRequest) -> dict:
    """Update the coaching mode or briefing visibility for the current game."""
    if request.game_id not in games:
        raise HTTPException(status_code=404, detail="Game not found")
    if request.coach_assist is None and request.coach_panel_hidden is None:
        raise HTTPException(status_code=422, detail="Provide a coaching mode or panel visibility.")

    game = games[request.game_id]
    if request.coach_assist is not None:
        mode = _normalize_coach_assist(request.coach_assist)
        if mode != "off" and not _coach_available(game):
            raise HTTPException(
                status_code=400,
                detail="Coach assist is unavailable for this matchup: no team tendency profile exists.",
            )
        _apply_coach_assist(game, mode)
    if request.coach_panel_hidden is not None:
        game["coach_panel_hidden"] = request.coach_panel_hidden
    return {"game_state": game_state_to_response(game)}


@registry.get("/api/game/state/{game_id}", response_model=GameStateResponse)
async def get_game_state(game_id: str):
    if game_id not in games:
        raise HTTPException(status_code=404, detail="Game not found")

    return game_state_to_response(games[game_id])


@registry.get("/api/game/charts/{game_id}", response_model=ChartBookResponse)
async def get_game_charts(game_id: str, side: Literal["home", "away"] = "home") -> ChartBookResponse:
    """Display a team's already-loaded charts without advancing the game."""
    if game_id not in games:
        raise HTTPException(status_code=404, detail="Game not found")
    game = games[game_id]
    chart = getattr(game["engine"].state, f"{side}_chart")
    team = game[f"{side}_team"]
    # Pydantic v2 uses model_dump; v1 compatibility keeps local/CI runtimes working.
    team_info = team.model_dump() if hasattr(team, "model_dump") else team.dict()
    return build_chart_book(chart, team_info, team.season or game["season"])


class CoinTossRequest(BaseModel):
    game_id: str
    player_won: bool
    player_kicks: bool
    human_plays_offense: Optional[bool] = True


@registry.post("/api/game/coin-toss")
async def process_coin_toss(request: CoinTossRequest):
    if request.game_id not in games:
        raise HTTPException(status_code=404, detail="Game not found")

    game = games[request.game_id]
    engine = game["engine"]

    # Update human's role based on coin toss choice
    if request.human_plays_offense is not None:
        game["human_plays_offense"] = request.human_plays_offense

    # Set possession based on coin toss result
    # player_kicks = True means player kicks (they have possession to kick)
    # player_kicks = False means player receives (opponent has possession to kick)
    # Extract team ID from home_chart.team_dir (e.g., "seasons/2026/TeamName" -> "TeamName")
    home_team_id = engine.state.home_chart.team_dir.split("/")[-1]
    human_is_home = game.get("human_is_home", home_team_id == game["player_team_id"])

    if request.player_kicks:
        # Player kicks - player has possession to kick
        engine.state.is_home_possession = human_is_home
    else:
        # Player receives - opponent has possession to kick
        engine.state.is_home_possession = not human_is_home

    # Calculate player_offense for frontend
    # If human is at home AND home has possession, OR human is away AND away has possession
    player_offense = human_is_home == engine.state.is_home_possession

    return {
        "status": "ok",
        "possession": "home" if engine.state.is_home_possession else "away",
        "player_offense": player_offense,
        "human_is_home": human_is_home,
        "human_team_id": game["player_team_id"],
        "cpu_team_id": game["cpu_team_id"],
        # The opening kickoff is owed before any scrimmage snap. Keep the
        # browser on the kickoff procedure even though the return is not armed
        # until after this response.
        "is_kickoff": True,
        "game_state": game_state_to_response(game, is_kickoff=True).dict(),
    }


def _cpu_offense_context(game: dict[str, Any]) -> tuple:
    """Identify the situation for which a prepared CPU call is valid."""
    engine = game["engine"]
    state = engine.state
    return (
        state.quarter, state.time_remaining, state.is_home_possession,
        state.ball_position, state.down, state.yards_to_go,
        state.home_score, state.away_score, state.home_timeouts, state.away_timeouts,
        state.is_overtime, state.ot_period, state.game_over,
        state.untimed_down_pending, state.two_minute_warning_called, len(engine.play_log),
    )


def _cpu_offense_plan(game: dict[str, Any]) -> tuple:
    """Keep one AI call and its options through preview and execution."""
    context = _cpu_offense_context(game)
    prepared = game.get("cpu_offense_plan")
    if prepared is None or prepared[0] != context:
        prepared = (context, game["ai"].select_offense_with_clock_management(game["engine"]))
        game["cpu_offense_plan"] = prepared
    return prepared[1]


def _offense_play_key(play: PlayType) -> str:
    """Return the API key without silently substituting a different play."""
    return {
        PlayType.LINE_PLUNGE: "1", PlayType.OFF_TACKLE: "2", PlayType.END_RUN: "3",
        PlayType.DRAW: "4", PlayType.SCREEN: "5", PlayType.SHORT_PASS: "6",
        PlayType.MEDIUM_PASS: "7", PlayType.LONG_PASS: "8", PlayType.TE_SHORT_LONG: "9",
        PlayType.QB_SNEAK: "Q", PlayType.QB_KNEEL: "K", PlayType.PUNT: "P",
        PlayType.FIELD_GOAL: "F", PlayType.SPIKE_BALL: "S", PlayType.HAIL_MARY: "H",
        PlayType.KICKOFF: "KO",
    }[play]


_DEFENSE_PLAY_KEYS = {
    DefenseType.STANDARD: "A",
    DefenseType.SHORT_YARDAGE: "B",
    DefenseType.SPREAD: "C",
    DefenseType.SHORT_PASS: "D",
    DefenseType.LONG_PASS: "E",
    DefenseType.BLITZ: "F",
}


def _web_commentary(
    result, offense_chart, defense_chart, *, penalty_occurred: bool,
) -> Optional[str]:
    """Optional narration must never fail a committed play action."""
    if penalty_occurred:
        return None
    try:
        return generate_web_narration(result, offense_chart, defense_chart)
    except Exception:
        logging.getLogger(__name__).debug(
            "Supplemental web narration failed", exc_info=True
        )
        return None


def _web_presentation(result) -> tuple[Optional[str], Optional[str]]:
    """Format engine-owned narrative and trace without risking a committed action."""
    description = getattr(result, "description", "") or ""
    try:
        narrative = clean_play_narrative(description)
    except Exception:
        logging.getLogger(__name__).debug(
            "Web play narrative formatting failed", exc_info=True
        )
        narrative = description
    try:
        trace = format_compact_trace(result)
    except Exception:
        logging.getLogger(__name__).debug(
            "Web play trace formatting failed", exc_info=True
        )
        trace = None
    return narrative or None, trace or None


def _web_description_presentation(description: str) -> tuple[Optional[str], Optional[str]]:
    """Split a description-only engine result into narrative and compact trace."""
    try:
        narrative = clean_play_narrative(description)
    except Exception:
        logging.getLogger(__name__).debug(
            "Web play narrative formatting failed", exc_info=True
        )
        narrative = description
    try:
        trace = extract_compact_trace(description)
    except Exception:
        logging.getLogger(__name__).debug(
            "Web play trace formatting failed", exc_info=True
        )
        trace = None
    return narrative or None, trace or None


def _web_outcome_calls(outcome) -> tuple[Optional[str], Optional[str]]:
    """Derive canonical call labels from an engine outcome."""
    play_type = getattr(outcome, "play_type", None)
    defense_type = getattr(outcome, "defense_type", None)
    if play_type == PlayType.KICKOFF:
        return "Kickoff", "Kick Return"
    offense_call = None
    if isinstance(play_type, PlayType):
        offense_call = offense_call_line(
            play_type,
            out_of_bounds=bool(getattr(outcome, "out_of_bounds_designation", False)),
            in_bounds=bool(getattr(outcome, "in_bounds_designation", False)),
            no_huddle=bool(getattr(outcome, "no_huddle", False)),
        )
    defense_call = (
        defense_call_name(defense_type) if isinstance(defense_type, DefenseType) else None
    )
    return offense_call, defense_call


def _web_outcome_play_codes(outcome) -> tuple[Optional[str], Optional[str]]:
    """Derive the API play keys for the resolved outcome."""
    play_type = getattr(outcome, "play_type", None)
    defense_type = getattr(outcome, "defense_type", None)
    offense_play = None
    if isinstance(play_type, PlayType):
        try:
            offense_play = _offense_play_key(play_type)
        except KeyError:
            offense_play = None
    defense_play = None
    if isinstance(defense_type, DefenseType):
        defense_play = _DEFENSE_PLAY_KEYS.get(defense_type)
    if play_type == PlayType.KICKOFF:
        defense_play = "KR"
    return offense_play, defense_play


@registry.post("/api/game/cpu-play", response_model=CPUPlayResponse)
async def get_cpu_play(request: GameIdRequest):
    if request.game_id not in games:
        raise HTTPException(status_code=404, detail="Game not found")

    game = games[request.game_id]

    if game["engine"].state.game_over:
        raise HTTPException(status_code=400, detail="Game is over")

    # Calculate player_offense based on actual possession, not stale flag
    human_is_home = game.get("human_is_home", game["home_team"].id == game.get("player_team_id"))
    is_home_possession = game["engine"].state.is_home_possession
    player_offense = human_is_home == is_home_possession
    cpu_is_offense = not player_offense

    if cpu_is_offense:
        cpu_play = _offense_play_key(_cpu_offense_plan(game)[0])
    else:
        cpu_defense = game["ai"].select_defense(game["engine"])
        cpu_play = {
            DefenseType.STANDARD: "A",
            DefenseType.SHORT_YARDAGE: "B",
            DefenseType.SPREAD: "C",
            DefenseType.SHORT_PASS: "D",
            DefenseType.LONG_PASS: "E",
            DefenseType.BLITZ: "F",
        }.get(cpu_defense, "A")

    return CPUPlayResponse(cpu_play=cpu_play)


class CPUFourthDownResponse(BaseModel):
    decision: str
    play: Optional[str] = None


@registry.get("/api/game/cpu-4th-down-decision/{game_id}", response_model=CPUFourthDownResponse)
async def get_cpu_4th_down_decision(game_id: str):
    if game_id not in games:
        raise HTTPException(status_code=404, detail="Game not found")

    game = games[game_id]
    state = game["engine"].state

    # Determine CPU offense status based on current possession
    human_is_home = game.get("human_is_home", game["home_team"].id == game.get("player_team_id"))
    is_home_possession = state.is_home_possession
    player_is_on_offense = human_is_home == is_home_possession
    cpu_is_offense = not player_is_on_offense

    if not (cpu_is_offense and state.down == 4):
        return CPUFourthDownResponse(decision="none")

    play = _cpu_offense_plan(game)[0]
    play_key = _offense_play_key(play)

    if play == PlayType.PUNT:
        return CPUFourthDownResponse(decision="punt", play="P")
    elif play == PlayType.FIELD_GOAL:
        return CPUFourthDownResponse(decision="field_goal", play="F")
    else:
        return CPUFourthDownResponse(decision="go_for_it", play=play_key)


@registry.post("/api/game/execute", response_model=ExecutePlayResponse)
async def execute_play(request: PlayRequest):
    if request.game_id not in games:
        raise HTTPException(status_code=404, detail="Game not found")

    game = games[request.game_id]
    engine = game["engine"]

    if engine.state.game_over:
        raise HTTPException(status_code=400, detail="Game is over")
    _reject_pending_end_zone_action(engine)
    if engine.overtime_decision_pending():
        raise HTTPException(
            status_code=409,
            detail="An overtime decision is pending; resolve it before the next action",
        )

    # Check if kickoff is needed - use the is_kickoff flag, not engine state
    # (ball at 35 with 1st-and-10 can happen during normal play after returns/turnovers)
    if game.get("is_kickoff", False):
        raise HTTPException(
            status_code=400, detail="Game is in kickoff position - use /api/game/kickoff endpoint"
        )

    player_play = request.player_play.upper()
    # Determine if player's team is on offense based on CURRENT possession,
    # not the static human_plays_offense flag (which is stale after turnovers/kickoffs)
    human_is_home = game.get("human_is_home", game["home_team"].id == game.get("player_team_id"))
    is_home_possession = engine.state.is_home_possession
    player_offense = human_is_home == is_home_possession
    offense_was_home = is_home_possession
    preplay_offense_chart = (
        engine.state.home_chart if offense_was_home else engine.state.away_chart
    )
    preplay_defense_chart = (
        engine.state.away_chart if offense_was_home else engine.state.home_chart
    )

    cpu_play = request.cpu_play.upper() if request.cpu_play is not None else None

    if request.call_defensive_timeout and player_offense:
        raise HTTPException(status_code=400, detail="Defensive timeout requires the human team on defense")

    # Initialize modifier flags
    call_spike = False
    call_timeout = False
    out_of_bounds = False
    in_bounds = False
    no_huddle = request.no_huddle

    # Validate all supplied calls before asking the AI or changing game state.
    try:
        if player_offense:
            offense_play, modifiers = parse_play_with_modifiers(player_play)
            call_spike = modifiers["call_spike"]
            call_timeout = modifiers["call_timeout"]
            out_of_bounds = modifiers["out_of_bounds"]
            in_bounds = modifiers["in_bounds"]
            defense_play = get_defense_type_from_key(cpu_play) if cpu_play is not None else None
        else:
            defense_play = get_defense_type_from_key(player_play)
            offense_play = get_play_type_from_key(cpu_play) if cpu_play is not None else None
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error

    punt_short_drop = request.short_drop
    punt_coffin_corner_yards = request.coffin_corner_yards
    cpu_defensive_timeout = False
    if player_offense:
        if defense_play is None:
            defense_play = game["ai"].select_defense(engine)
        cpu_defensive_timeout = game["ai"].should_call_timeout_on_defense(engine)
    else:
        # The browser previews the call before execution. Retain the associated
        # clock and punt options, but never reuse a plan from a different state
        # or silently change an explicitly supplied offensive call.
        prepared = game.get("cpu_offense_plan")
        plan = None
        if offense_play is None:
            plan = _cpu_offense_plan(game)
            offense_play = plan[0]
        elif (
            prepared is not None
            and prepared[0] == _cpu_offense_context(game)
            and prepared[1][0] == offense_play
        ):
            plan = prepared[1]
        game.pop("cpu_offense_plan", None)
        no_huddle = False
        if plan is not None:
            _, out_of_bounds, no_huddle, punt_short_drop, punt_coffin_corner_yards, call_spike = plan
        call_timeout = (
            offense_play not in (PlayType.PUNT, PlayType.FIELD_GOAL)
            and game["ai"].should_call_timeout_on_offense(engine)
        )

    offense_call = offense_call_line(
        offense_play,
        out_of_bounds=out_of_bounds,
        in_bounds=in_bounds,
        no_huddle=no_huddle,
        call_timeout=call_timeout,
        call_spike=call_spike,
    )
    defense_call = defense_call_name(defense_play) if defense_play else None

    home_score_before = engine.state.home_score
    away_score_before = engine.state.away_score
    quarter_before = engine.state.quarter
    down_before = engine.state.down
    distance_before = engine.state.yards_to_go

    off_key = _offense_play_key(offense_play)
    def_key = _DEFENSE_PLAY_KEYS.get(defense_play, "?")

    # Get team abbreviations
    home_abbrev = game["home_team"].short_name or game["home_team"].id or "HOME"
    away_abbrev = game["away_team"].short_name or game["away_team"].id or "AWAY"

    result = engine.run_play_with_penalty_procedure(
        offense_play,
        defense_play,
        out_of_bounds_designation=out_of_bounds,
        in_bounds_designation=in_bounds,
        no_huddle=no_huddle,
        call_spike=call_spike,
        call_timeout=call_timeout,
        call_defensive_timeout=cpu_defensive_timeout or request.call_defensive_timeout,
        punt_short_drop=punt_short_drop,
        punt_coffin_corner_yards=punt_coffin_corner_yards,
    )
    penalty_occurred = (
        result.penalty_choice is not None
        or result.pending_penalty_decision
        or result.penalty_applied
    )

    _record_coach_observation(
        game,
        player_offense=player_offense,
        down=down_before,
        distance=distance_before,
        offense_play=offense_play,
        defense_play=defense_play,
        yards_gained=result.yards_gained,
    )

    if player_offense and game["ai"].opponent_model is not None:
        game["ai"].opponent_model.record_opponent_play(
            down=down_before,
            distance=distance_before,
            play_type=offense_play.value,
            yards_gained=result.yards_gained,
            is_pass=is_passing_play(offense_play),
        )

    # Log play in CLI compact format with teams and field position
    field_pos = engine.state.field_position_str()
    off_team = home_abbrev if engine.state.is_home_possession else away_abbrev
    def_team = away_abbrev if engine.state.is_home_possession else home_abbrev
    pending_str = " [PENDING PENALTY]" if result.pending_penalty_decision else ""
    scoring = result.touchdown or result.field_goal_made or result.safety
    score_str = (
        f" | HOME {engine.state.home_score} - AWAY {engine.state.away_score}" if scoring else ""
    )

    # Include chart values (raw_result = offense chart, defense_modifier = defense chart)
    off_chart_val = getattr(result, "raw_result", "")
    def_chart_val = getattr(result, "defense_modifier", "")
    chart_info = (
        f" [Off: {off_chart_val}, Def: {def_chart_val}]" if off_chart_val or def_chart_val else ""
    )

    print(
        f"[{off_team} vs {def_team}] OFF: {off_key} DEF: {def_key} @ {field_pos} | {result.description}{chart_info}{pending_str}{score_str}"
    )

    # Save result for penalty decision if needed
    if result.pending_penalty_decision:
        engine._last_play_outcome = result

    # Scoring setup must wait for a finalized outcome: a pending penalty choice
    # has recorded no score and must not move the ball before the decision.
    scoring, _, pre_kickoff_ball_position = _arm_follow_up_state(game, engine, result)

    # Determine if human needs to make penalty decision
    # offended_team indicates who is "offended" by the penalty (who benefited)
    # OFFENSE committed penalty (OFF 5, OFF 15) → DEFENSE gets choice → prompt only if human is on DEFENSE
    # DEFENSE committed penalty (DEF 5, DEF 15) → OFFENSE gets choice → prompt only if human is on OFFENSE
    # HUMAN gets prompted if their team is NOT the one that committed the penalty
    # Use player_offense (current possession) instead of stale human_plays_offense flag
    human_is_on_offense = player_offense

    should_prompt_human = False
    pending_penalty = False
    if result.penalty_choice and not result.penalty_choice.offsetting:
        offended_team = result.penalty_choice.offended_team  # "offense" or "defense"

        # The offended team gets to choose (the team that was wronged by the penalty)
        # If offended_team is "offense", offense committed the penalty? NO!
        # offended_team is the team that GETS TO CHOOSE (was wronged)
        # So if offended_team == "offense", the offense was wronged (defense committed penalty)

        # Human should be prompted if human is on the offended team (gets to choose)
        if offended_team == "offense":
            # Defense committed penalty → offense gets choice
            should_prompt_human = human_is_on_offense
        else:
            # Offense committed penalty → defense gets choice
            should_prompt_human = not human_is_on_offense

        pending_penalty = True

    penalty_choice_model = None
    if should_prompt_human:
        # Human decides - save outcome and return pending decision
        penalty_choice_model = _penalty_choice_model(engine.get_penalty_choice_preview(result))
    elif pending_penalty:
        # CPU decides - apply penalty decision automatically
        human_is_home = game.get("human_is_home", False)
        accept_play, penalty_index = cpu_should_accept_penalty(
            result, is_human_offense=human_is_on_offense, human_is_home=human_is_home,
            game=engine,
        )
        accept_penalty = not accept_play

        if result.play_type == PlayType.PUNT:
            result = engine.apply_punt_penalty_decision(
                result, accept_penalty, penalty_index=penalty_index if penalty_index is not None else 0,
            )
        elif result.play_type == PlayType.FIELD_GOAL:
            result = engine.apply_fg_penalty_decision(
                result, accept_play=accept_play, penalty_index=penalty_index
            )
        elif result.play_type == PlayType.KICKOFF:
            result = engine.apply_kickoff_penalty_decision(
                result, accept_penalty, penalty_index=penalty_index,
            )
        else:
            result = engine.apply_penalty_decision(
                result, accept_play=accept_play, penalty_index=penalty_index
            )

        # Log the CPU decision
        decision_str = "ACCEPT PLAY" if accept_play else "ACCEPT PENALTY"
        home_abbrev = game["home_team"].short_name or game["home_team"].id or "HOME"
        away_abbrev = game["away_team"].short_name or game["away_team"].id or "AWAY"
        field_pos = engine.state.field_position_str()
        off_team = home_abbrev if engine.state.is_home_possession else away_abbrev
        def_team = away_abbrev if engine.state.is_home_possession else home_abbrev
        print(
            f"[{off_team} vs {def_team}] CPU PENALTY DECISION: {decision_str} @ {field_pos} | {result.description}"
        )

        scoring, _, pre_kickoff_ball_position = _arm_follow_up_state(game, engine, result)

        # CPU decided, so no pending decision for human
        pending_penalty = False

    # An interception caught in the intercepting team's own end zone pauses
    # after the catch location is known. The human chooses; a CPU controller
    # resolves with the shared core situation policy before any return dice roll.
    pending_interception = False
    if result.pending_end_zone_interception_return_decision:
        human_is_home = game.get("human_is_home", game["home_team"].id == game.get("player_team_id"))
        return_team_is_home = not engine.state.is_home_possession
        if return_team_is_home != human_is_home:
            attempt_return = cpu_should_attempt_end_zone_return(
                engine, result, return_team_is_home
            )
            result = engine.apply_end_zone_interception_return_decision(
                result, attempt_return
            )
            scoring, _, pre_kickoff_ball_position = _arm_follow_up_state(
                game, engine, result
            )
        else:
            engine._last_play_outcome = result
            pending_interception = True
            scoring, _, pre_kickoff_ball_position = False, False, None

    overtime_started = _start_owed_overtime(game, engine)
    # Starting overtime now opens a coin toss, not a kickoff; the toss endpoint
    # arms the kick once the receiving side is chosen.
    response_game_state = game_state_to_response(
        game, is_kickoff=False if overtime_started else None,
    )
    commentary = _web_commentary(
        result,
        preplay_offense_chart,
        preplay_defense_chart,
        penalty_occurred=penalty_occurred,
    )
    narrative, trace = _web_presentation(result)

    # Parse dice from description for frontend display
    dice_details = parse_dice_from_description(result.description)

    # If description didn't have dice pattern, decompose from dice_roll
    # This handles cases like punts where description doesn't include [Off: B1+W4+W3=17, Def: R2+G1=3]
    if (
        dice_details["offense"]["total"] == 0
        and hasattr(result.result, "dice_roll")
        and result.result.dice_roll > 0
    ):
        total = result.result.dice_roll
        black = total // 10  # Tens digit (1, 2, or 3)
        ones = total % 10  # Ones digit (0-9)
        white1 = min(5, ones)
        white2 = ones - white1
        dice_details["offense"] = {
            "black": black,
            "white1": white1,
            "white2": white2,
            "total": total,
        }
        # Defense uses same dice roll
        dice_details["defense"] = {"red": black, "green": white1, "total": total}

    return ExecutePlayResponse(
        player_play=player_play,
        cpu_play="CPU",
        offense_play=off_key,
        defense_play=def_key,
        offense_call=offense_call,
        defense_call=defense_call,
        dice_roll_offense=dice_details["offense"]["total"],
        dice_roll_defense=dice_details["defense"]["total"],
        dice_details=dice_details,
        result=PlayResult(
            result=result.result.value if hasattr(result.result, "value") else str(result.result),
            yards=result.yards_gained,
            description=result.description,
            narrative=narrative,
            trace=trace,
            commentary=commentary,
            rule_explanation=result.result.rule_explanation,
            defensive_timeout_used=result.defensive_timeout_used,
            turnover=result.turnover,
            scoring=scoring,
            touchdown=result.touchdown,
            new_ball_position=pre_kickoff_ball_position
            if pre_kickoff_ball_position is not None
            else engine.state.ball_position,
            new_down=engine.state.down,
            new_yards_to_go=engine.state.yards_to_go,
            new_score_home=engine.state.home_score,
            new_score_away=engine.state.away_score,
            possession_changed=result.turnover
            or engine.state.home_score != home_score_before
            or engine.state.away_score != away_score_before,
            game_over=engine.state.game_over,
            quarter_changed=engine.state.quarter != quarter_before,
            half_changed=quarter_before == 2 and engine.state.quarter == 3,
            pending_penalty_decision=pending_penalty and result.pending_penalty_decision,
            penalty_choice=penalty_choice_model,
            pending_end_zone_interception_return_decision=pending_interception,
            int_catch_depth=result.int_catch_depth,
            int_catch_field_position=result.int_catch_field_position,
            interception_return_situation=result.interception_return_situation,
            int_return_team=result.int_return_team,
            play_type=result.play_type.value
            if hasattr(result.play_type, "value")
            else str(result.play_type),
        ),
        game_state=response_game_state,
    )


@registry.delete("/api/game/{game_id}")
async def delete_game(game_id: str):
    if game_id not in games:
        raise HTTPException(status_code=404, detail="Game not found")

    del games[game_id]
    return {"status": "deleted", "game_id": game_id}


@registry.post("/api/game/timeout")
async def call_timeout(request: GameIdRequest):
    """
    Call a timeout for the current team.

    The timeout reduces the play time to ~10 seconds instead of normal play time,
    and is charged to the team calling it.
    """
    if request.game_id not in games:
        raise HTTPException(status_code=404, detail="Game not found")

    game = games[request.game_id]
    engine = game["engine"]
    _reject_pending_end_zone_action(engine)
    human_is_home = game.get("human_is_home", game["home_team"].id == game.get("player_team_id"))

    # Determine which team is calling the timeout
    is_home_timeout = human_is_home

    # Check if timeout is available
    if is_home_timeout:
        if engine.state.home_timeouts <= 0:
            raise HTTPException(status_code=400, detail="No timeouts remaining")
    else:
        if engine.state.away_timeouts <= 0:
            raise HTTPException(status_code=400, detail="No timeouts remaining")

    # Use the timeout
    success = engine.state.use_timeout(is_home_timeout)

    if not success:
        raise HTTPException(status_code=400, detail="Failed to use timeout")

    # Apply clock adjustment (10 seconds for timeout)
    # The timeout stops the clock, so only ~10 seconds run off
    timeout_seconds = 0.167  # 10 seconds in minutes
    engine.state.time_remaining = max(0, engine.state.time_remaining - timeout_seconds)

    # Log the timeout
    home_abbrev = game["home_team"].short_name or game["home_team"].id or "HOME"
    away_abbrev = game["away_team"].short_name or game["away_team"].id or "AWAY"
    team_abbrev = home_abbrev if is_home_timeout else away_abbrev
    print(
        f"[{team_abbrev}] TIMEOUT called | Remaining: {engine.state.home_timeouts if is_home_timeout else engine.state.away_timeouts}"
    )

    return {
        "success": True,
        "home_timeouts": engine.state.home_timeouts,
        "away_timeouts": engine.state.away_timeouts,
        "time_remaining": int(engine.state.time_remaining * 60),
        "game_state": game_state_to_response(game).dict(),
    }


class OvertimeCoinTossRequest(BaseModel):
    game_id: str
    # First request: call the toss. The browser owns the flip, so it reports the
    # face it landed on; the server does not re-flip and disagree with the screen.
    call: Optional[Literal["heads", "tails"]] = None
    coin_result: Optional[Literal["heads", "tails"]] = None
    # Second request (only when the human won): receive or kick.
    choice: Optional[Literal["receive", "kick"]] = None


def _record_overtime_toss(game: dict[str, Any], description: str) -> None:
    """Append the overtime toss to the play log so OT is visible from its start."""
    engine = game["engine"]
    home = game["home_team"]
    away = game["away_team"]
    home_label = home.short_name or home.id
    away_label = away.short_name or away.id
    human_is_home = game.get("human_is_home", home.id == game.get("player_team_id"))
    kicking_home = engine.state.is_home_possession
    receiving_home = not kicking_home
    # The toss is not a snap: record the receiving side as "offense" and omit a
    # new spot so the entry does not read like a play that moved the ball.
    game.setdefault("play_history", []).append({
        "action": "coin-toss", "quarter": engine.state.quarter,
        "timeRemaining": int(engine.state.time_remaining * 60),
        "down": 1, "yardsToGo": 10,
        "ballPosition": engine.state.ball_position,
        "lineOfScrimmage": engine.state.ball_position,
        "fieldPosition": engine.state.field_position_str(),
        "possession": "home" if receiving_home else "away",
        "humanIsHome": human_is_home,
        "offenseTeam": home_label if receiving_home else away_label,
        "defenseTeam": away_label if receiving_home else home_label,
        "homeTeamAbbrev": home_label, "awayTeamAbbrev": away_label,
        "playerTeam": home_label if human_is_home else away_label,
        "offensePlay": "OT", "defensePlay": "",
        "description": description, "yards": 0, "scoreChange": None,
    })


def _overtime_toss_response(game: dict[str, Any], *, coin_result: str | None = None,
                            player_won_toss: bool | None = None,
                            choice_required: bool = False,
                            decision_type: str | None = None,
                            choice_team: str | None = None) -> dict[str, Any]:
    return {
        "success": True,
        "coin_result": coin_result,
        "player_won_toss": player_won_toss,
        "choice_required": choice_required,
        "decision_type": decision_type,
        "choice_team": choice_team,
        "game_state": game_state_to_response(game).dict(),
    }


@registry.post("/api/game/overtime/coin-toss")
async def overtime_coin_toss(request: OvertimeCoinTossRequest):
    """Resolve the overtime coin toss and the opening possession it decides."""
    if request.game_id not in games:
        raise HTTPException(status_code=404, detail="Game not found")

    game = games[request.game_id]
    engine = game["engine"]
    _reject_pending_end_zone_action(engine)

    if not engine.state.is_overtime:
        raise HTTPException(status_code=400, detail="The game is not in overtime")
    if engine.state.ot_coin_toss_resolved:
        raise HTTPException(status_code=400, detail="The overtime coin toss is already resolved")

    human_is_home = game.get("human_is_home", game["home_team"].id == game.get("player_team_id"))
    decision_type = engine.state.ot_decision_type or "toss"

    if decision_type == "choice":
        if request.call is not None or request.coin_result is not None:
            raise HTTPException(
                status_code=400, detail="Send the receiving choice, not a coin toss"
            )
        choice_team_home = engine.state.ot_choice_team_home
        if choice_team_home is None:
            raise HTTPException(status_code=400, detail="The overtime choice is not available")
        human_chooses = choice_team_home == human_is_home
        if human_chooses:
            if request.choice is None:
                raise HTTPException(status_code=400, detail="Choose to receive or kick off")
            winner_receives = request.choice == "receive"
        else:
            # The CPU always elects to receive; no human input is required.
            winner_receives = True
        description = engine.resolve_overtime_coin_toss(winner_receives=winner_receives)
        # The engine's possession is the receiving team; the kickoff API expects
        # the kicking side, which is the other team.
        engine.state.is_home_possession = not engine.state.ot_receiving_home
        game["is_kickoff"] = True
        game["overtime_pending"] = False
        game["safety_free_kick"] = False
        _record_overtime_toss(game, description)
        print(f"OVERTIME DECISION | {description}")
        return _overtime_toss_response(game, choice_required=False)

    if request.choice is not None:
        raise HTTPException(status_code=400, detail="Call the coin toss first")

    if request.call is None:
        raise HTTPException(status_code=400, detail="Call heads or tails")

    coin_result = request.coin_result or random.choice(["heads", "tails"])
    player_won_toss = request.call == coin_result
    winner_is_home = human_is_home if player_won_toss else not human_is_home
    engine.state.ot_coin_toss_winner_is_home = winner_is_home

    if player_won_toss:
        # Wait for the winner's receive/kick choice before arming the kickoff.
        engine.state.ot_decision_type = "choice"
        engine.state.ot_choice_team_home = winner_is_home
        if engine.state.ot_period == 1:
            engine.state.ot_initial_coin_toss_winner_is_home = winner_is_home
        return _overtime_toss_response(
            game, coin_result=coin_result, player_won_toss=True, choice_required=True,
            decision_type="choice",
            choice_team="home" if winner_is_home else "away",
        )

    # The CPU won and receives; resolve the toss now and arm its kickoff.
    description = engine.resolve_overtime_coin_toss(
        coin_toss_winner_is_home=winner_is_home, winner_receives=True
    )
    engine.state.is_home_possession = not engine.state.ot_receiving_home
    game["is_kickoff"] = True
    game["overtime_pending"] = False
    game["safety_free_kick"] = False
    _record_overtime_toss(game, description)
    print(f"OVERTIME COIN TOSS | {description}")
    return _overtime_toss_response(
        game, coin_result=coin_result, player_won_toss=False, choice_required=False
    )


@registry.post("/api/game/overtime/start")
async def start_overtime(request: GameIdRequest):
    """
    Start overtime period.

    This should be called when the game is tied at the end of regulation.
    The engine will handle the coin toss and set up for kickoff.
    """
    if request.game_id not in games:
        raise HTTPException(status_code=404, detail="Game not found")

    game = games[request.game_id]
    engine = game["engine"]
    _reject_pending_end_zone_action(engine)

    # Check if game is actually tied
    if engine.state.home_score != engine.state.away_score:
        raise HTTPException(status_code=400, detail="Game is not tied")

    # Check if game is already in overtime
    if engine.state.is_overtime:
        raise HTTPException(status_code=400, detail="Game is already in overtime")

    # Start overtime with a deferred toss; the toss screen decides possession.
    description = engine.start_overtime(defer_coin_toss=True)
    game["overtime_pending"] = True
    game["is_kickoff"] = False
    game["safety_free_kick"] = False

    # Log the overtime start
    home_abbrev = game["home_team"].short_name or game["home_team"].id or "HOME"
    away_abbrev = game["away_team"].short_name or game["away_team"].id or "AWAY"
    print(f"[{home_abbrev} vs {away_abbrev}] OVERTIME START | {description}")

    return {
        "success": True,
        "description": description,
        "is_overtime": True,
        "ot_period": 1,
        "is_kickoff": False,
        "game_state": game_state_to_response(game).dict(),
    }


@registry.get("/api/game/pat-choice/{game_id}", response_model=PATChoiceResponse)
async def get_pat_choice(game_id: str):
    if game_id not in games:
        raise HTTPException(status_code=404, detail="Game not found")

    game = games[game_id]
    engine = game["engine"]

    human_is_home = game.get("human_is_home", game["home_team"].id == game["player_team_id"])
    is_home_possession = engine.state.is_home_possession
    scoring_team_is_player = (human_is_home and is_home_possession) or (
        not human_is_home and not is_home_possession
    )

    # Use the CPU decision logic to determine if CPU would go for 2
    # This helps the UI show what the CPU would do
    cpu_should_go_for_two = False
    try:
        from paydirt.computer_ai import cpu_should_go_for_two as cpu_2pt_func

        cpu_should_go_for_two = cpu_2pt_func(engine, try_pending=bool(game.get("pending_pat")))
    except Exception:
        logging.getLogger(__name__).debug("Operation failed", exc_info=True)

    return PATChoiceResponse(
        can_go_for_two=engine.season_rules.two_point_conversion,
        cpu_should_go_for_two=cpu_should_go_for_two,
        scoring_team_is_player=scoring_team_is_player,
    )


@registry.post("/api/game/extra-point", response_model=ExtraPointResponse)
async def attempt_extra_point(request: GameIdRequest):
    if request.game_id not in games:
        raise HTTPException(status_code=404, detail="Game not found")

    game = games[request.game_id]
    engine = game["engine"]
    _reject_pending_end_zone_action(engine)
    if not game.get("pending_pat", False):
        raise HTTPException(status_code=400, detail="No touchdown try is pending")

    home_abbrev = game["home_team"].short_name or game["home_team"].id or "HOME"
    away_abbrev = game["away_team"].short_name or game["away_team"].id or "AWAY"

    success, description = engine.attempt_extra_point()
    narrative, trace = _web_description_presentation(description)

    # Log PAT with result
    scoring_abbrev = home_abbrev if engine.state.is_home_possession else away_abbrev
    result_str = "GOOD" if success else "NO GOOD"
    print(
        f"[{scoring_abbrev}] EXTRA POINT: {result_str} | HOME {engine.state.home_score} - AWAY {engine.state.away_score}"
    )

    # After PAT, set up for kickoff using engine method
    # Scoring team keeps possession to kick off — DON'T switch possession here.
    # The engine's kickoff() method handles the receiver getting the ball.
    game["pending_pat"] = False
    _arm_kickoff(game, engine)

    return ExtraPointResponse(
        success=success,
        description=description,
        offense_call="Extra Point",
        defense_call="",
        narrative=narrative,
        trace=trace,
        new_score_home=engine.state.home_score,
        new_score_away=engine.state.away_score,
        game_state=game_state_to_response(game, is_kickoff=game["is_kickoff"]).dict(),
        is_kickoff=game["is_kickoff"],
    )


class KickoffRequest(BaseModel):
    game_id: str
    kickoff_spot: Optional[int] = None
    onside: bool = False


@registry.post("/api/game/kickoff")
async def perform_kickoff(request: KickoffRequest):
    if request.game_id not in games:
        raise HTTPException(status_code=404, detail="Game not found")

    game = games[request.game_id]
    engine = game["engine"]
    _reject_pending_end_zone_action(engine)
    if engine.state.is_overtime and not engine.state.ot_coin_toss_resolved:
        raise HTTPException(
            status_code=400, detail="Resolve the overtime decision before kicking off"
        )

    # The engine decides who kicks: the opening receiver after halftime, otherwise
    # the team holding the ball (the scoring team).
    halftime = engine.halftime_pending()
    kicking_home = (
        engine.second_half_kicking_home() if halftime
        else engine.state.is_home_possession
    )
    safety_free_kick = bool(game.get("safety_free_kick", False))
    human_is_home = game.get("human_is_home", game["home_team"].id == game.get("player_team_id"))
    human_is_kicking = human_is_home == kicking_home
    onside = (
        request.onside
        if human_is_kicking
        else cpu_should_onside_kick(engine, ai=game.get("ai"), kicking_home=kicking_home)
    )
    if onside:
        ineligibility = engine.onside_kick_eligibility_reason(kicking_home)
        if ineligibility:
            raise HTTPException(status_code=400, detail=ineligibility)

    # A safety free kick is flagged when the previous score was a safety. The
    # browser sends its normal kickoff spot, so use the kick's own 20 here.
    game.pop("safety_free_kick", None)

    # Clear the kickoff flag - we're performing the kickoff now
    game["is_kickoff"] = False
    game["overtime_pending"] = False
    game["opening_kickoff_resolved"] = True

    home_abbrev = game["home_team"].short_name or game["home_team"].id or "HOME"
    away_abbrev = game["away_team"].short_name or game["away_team"].id or "AWAY"

    kicking_abbrev = home_abbrev if kicking_home else away_abbrev
    if onside:
        result = engine.onside_kick(
            kicking_home=kicking_home,
            kickoff_spot=20 if safety_free_kick else request.kickoff_spot,
        )
    else:
        result = engine.kickoff(
            kicking_home=kicking_home,
            kickoff_spot=20 if safety_free_kick else request.kickoff_spot,
        )

    # A penalty on the kick or return is the offended team's choice. Kickoff
    # decisions use the receiving team as "offense" (engine convention).
    penalty_choice_model = None
    for _ in range(100):
        if not (result.pending_penalty_decision and result.penalty_choice):
            break
        human_decides, human_receives = _pending_penalty_chooser(result, engine, human_is_home)
        if human_decides:
            engine._last_play_outcome = result
            penalty_choice_model = _penalty_choice_model(engine.get_penalty_choice_preview(result))
            break
        accept_play, cpu_penalty_index = cpu_should_accept_penalty(
            result, is_human_offense=human_receives, human_is_home=human_is_home,
            game=engine,
        )
        result = engine.apply_kickoff_penalty_decision(
            result, accept_penalty=not accept_play, penalty_index=cpu_penalty_index,
        )
        print(
            f"[{kicking_abbrev} KO] CPU PENALTY DECISION: "
            f"{'ACCEPT PLAY' if accept_play else 'ACCEPT PENALTY'} | {result.description}"
        )
    else:
        raise HTTPException(
            status_code=500, detail="Too many consecutive kickoff penalty decisions"
        )

    # Log kickoff with dice and result details
    receiving_abbrev = home_abbrev if engine.state.is_home_possession else away_abbrev
    field_pos = engine.state.field_position_str()
    print(f"[{kicking_abbrev} KO → {receiving_abbrev}] {result.description} @ {field_pos}")

    # A finalized kick can score for either team. Publish its engine-owned try
    # or free-kick obligation just as execute/penalty-decision do.
    scoring, _, _ = _arm_follow_up_state(game, engine, result)
    possession_changed = not result.pending_penalty_decision and not result.turnover

    # Get dice roll from result - decompose into display dice
    # Kickoff roll is 10-39, decompose into: black (tens) + white1 + white2 (ones)
    ko_value = result.result.dice_roll if hasattr(result.result, "dice_roll") else 0
    if ko_value > 0:
        black_value = ko_value // 10  # Tens digit (1, 2, or 3)
        ones_digit = ko_value % 10  # Ones digit (0-9)
        # Split ones digit between two white dice (each 0-5)
        white1_value = min(5, ones_digit)
        white2_value = ones_digit - white1_value
    else:
        # Fallback: parse from description
        ko_match = re.search(r"KO:(\d+)", result.description)
        if ko_match:
            ko_value = int(ko_match.group(1))
            black_value = ko_value // 10
            ones_digit = ko_value % 10
            white1_value = min(5, ones_digit)
            white2_value = ones_digit - white1_value
        else:
            ko_value, black_value, white1_value, white2_value = 0, 0, 0, 0

    kickoff_dice = {
        "black": black_value,
        "white1": white1_value,
        "white2": white2_value,
        "total": ko_value,
    }
    # The return is the receiving team's own roll (0 when the kick was not returned).
    rt_value = getattr(result.result, "kickoff_return_dice", 0) or 0
    return_dice = {"red": rt_value // 10, "green": min(5, rt_value % 10), "total": rt_value}

    dice_details = {"offense": kickoff_dice, "defense": return_dice}
    narrative, trace = _web_presentation(result)

    return ExecutePlayResponse(
        player_play="KICKOFF",
        cpu_play="KICKOFF",
        offense_play="KO",
        defense_play="KR",
        offense_call="Kickoff",
        defense_call="Kick Return",
        dice_roll_offense=kickoff_dice["total"],
        dice_roll_defense=return_dice["total"],
        dice_details=dice_details,
        result=PlayResult(
            result=result.result.result_type.value
            if hasattr(result.result, "result_type")
            else str(result.result),
            yards=result.yards_gained,
            description=result.description,
            narrative=narrative,
            trace=trace,
            turnover=result.turnover,
            scoring=scoring,
            touchdown=result.touchdown,
            new_ball_position=engine.state.ball_position,
            new_down=engine.state.down,
            new_yards_to_go=engine.state.yards_to_go,
            new_score_home=engine.state.home_score,
            new_score_away=engine.state.away_score,
            possession_changed=possession_changed,
            game_over=engine.state.game_over,
            quarter_changed=False,
            half_changed=halftime,
            pending_penalty_decision=result.pending_penalty_decision,
            penalty_choice=penalty_choice_model,
            play_type="kickoff",
        ),
        game_state=game_state_to_response(game),
    )


class TwoPointRequest(BaseModel):
    game_id: str
    offense_play: str = "1"
    defense_play: str = "A"


@registry.post("/api/game/two-point", response_model=ExecutePlayResponse)
async def attempt_two_point(request: TwoPointRequest):
    if request.game_id not in games:
        raise HTTPException(status_code=404, detail="Game not found")

    game = games[request.game_id]
    engine = game["engine"]
    _reject_pending_end_zone_action(engine)

    home_abbrev = game["home_team"].short_name or game["home_team"].id or "HOME"
    away_abbrev = game["away_team"].short_name or game["away_team"].id or "AWAY"

    try:
        offense_play = get_play_type_from_key(request.offense_play)
        defense_play = get_defense_type_from_key(request.defense_play)
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error

    if not game.get("pending_pat", False):
        raise HTTPException(status_code=400, detail="No touchdown try is pending")
    if not engine.season_rules.two_point_conversion:
        raise HTTPException(
            status_code=400,
            detail="Two-point conversions are not available in this season",
        )

    success, defense_points, description = engine.attempt_two_point(offense_play, defense_play)

    # Log two-point conversion
    scoring_abbrev = home_abbrev if engine.state.is_home_possession else away_abbrev
    print(
        f"[{scoring_abbrev}] TWO-POINT: {description} | HOME {engine.state.home_score} - AWAY {engine.state.away_score}"
    )

    # After two-point attempt, set up for kickoff using engine method
    # Scoring team keeps possession to kick off — DON'T switch possession here.
    game["pending_pat"] = False
    _arm_kickoff(game, engine)
    offense_call = offense_call_line(offense_play)
    defense_call = defense_call_name(defense_play)
    narrative, trace = _web_description_presentation(description)

    return ExecutePlayResponse(
        player_play=request.offense_play,
        cpu_play=request.defense_play,
        offense_play=request.offense_play,
        defense_play=request.defense_play,
        offense_call=offense_call,
        defense_call=defense_call,
        dice_roll_offense=0,
        dice_roll_defense=0,
        result=PlayResult(
            result="two_point_conversion",
            yards=0,
            description=description,
            narrative=narrative,
            trace=trace,
            scoring=success or bool(defense_points),
            conversion_success=success,
            defense_points=defense_points,
            touchdown=False,
            new_ball_position=engine.state.ball_position,
            new_down=engine.state.down,
            new_yards_to_go=engine.state.yards_to_go,
            new_score_home=engine.state.home_score,
            new_score_away=engine.state.away_score,
            possession_changed=False,
            game_over=engine.state.game_over,
        ),
        game_state=game_state_to_response(game),
    )


class PenaltyDecisionRequest(BaseModel):
    game_id: str
    penalty_index: int
    accept_penalty: bool


@registry.post("/api/game/penalty-decision", response_model=ExecutePlayResponse)
async def apply_penalty_decision(request: PenaltyDecisionRequest):
    if request.game_id not in games:
        raise HTTPException(status_code=404, detail="Game not found")

    game = games[request.game_id]
    engine = game["engine"]
    _reject_pending_end_zone_action(engine)

    outcome = getattr(engine, "_last_play_outcome", None)
    if not outcome or not outcome.pending_penalty_decision:
        raise HTTPException(status_code=400, detail="No pending penalty decision")

    # Decide from the live possession, never the stale human_plays_offense flag.
    # While a kickoff decision is pending the kicker holds the ball and the
    # receiver is "offense" (engine convention).
    human_is_home = game.get("human_is_home", game["home_team"].id == game.get("player_team_id"))
    human_decides, player_offense = _pending_penalty_chooser(outcome, engine, human_is_home)
    if human_decides:
        accept_penalty = request.accept_penalty
        accept_play = not accept_penalty
        penalty_index = request.penalty_index
    else:
        accept_play, penalty_index = cpu_should_accept_penalty(
            outcome, is_human_offense=player_offense, human_is_home=human_is_home,
            game=engine,
        )
        accept_penalty = not accept_play

    home_abbrev = game["home_team"].short_name or game["home_team"].id or "HOME"
    away_abbrev = game["away_team"].short_name or game["away_team"].id or "AWAY"
    for _ in range(100):
        new_outcome = _apply_pending_penalty_decision(
            engine, outcome, accept_penalty, penalty_index,
        )

        # Debug logging for penalty decision
        decision_str = "ACCEPT PENALTY" if not accept_play else "ACCEPT PLAY"
        field_pos = engine.state.field_position_str()
        off_team = home_abbrev if engine.state.is_home_possession else away_abbrev
        def_team = away_abbrev if engine.state.is_home_possession else home_abbrev
        print(
            f"[{off_team} vs {def_team}] PENALTY DECISION: {decision_str} @ {field_pos} | yards_gained={new_outcome.yards_gained} | {new_outcome.description}"
        )

        if not (new_outcome.pending_penalty_decision and new_outcome.penalty_choice):
            break
        human_decides, player_offense = _pending_penalty_chooser(
            new_outcome, engine, human_is_home,
        )
        if human_decides:
            break
        accept_play, penalty_index = cpu_should_accept_penalty(
            new_outcome, is_human_offense=player_offense, human_is_home=human_is_home,
            game=engine,
        )
        accept_penalty = not accept_play
        outcome = new_outcome
    else:
        raise HTTPException(status_code=500, detail="Too many consecutive penalty decisions")

    # The engine alone decides touchdowns; never infer one from the spot here.
    pending_interception = False
    if new_outcome.pending_end_zone_interception_return_decision:
        return_team_is_home = not engine.state.is_home_possession
        if return_team_is_home != human_is_home:
            attempt_return = cpu_should_attempt_end_zone_return(
                engine, new_outcome, return_team_is_home
            )
            new_outcome = engine.apply_end_zone_interception_return_decision(
                new_outcome, attempt_return
            )
        else:
            engine._last_play_outcome = new_outcome
            pending_interception = True
    scoring, _, pre_kickoff_ball_position = _arm_follow_up_state(game, engine, new_outcome)

    pending_calls = game.get("history_pending_preplay") or {}
    offense_call, defense_call = _web_outcome_calls(new_outcome)
    offense_call = pending_calls.get("history_offense_call") or offense_call
    defense_call = pending_calls.get("history_defense_call") or defense_call
    offense_play, defense_play = _web_outcome_play_codes(new_outcome)
    offense_play = pending_calls.get("history_offense_play") or offense_play
    defense_play = pending_calls.get("history_defense_play") or defense_play
    narrative, trace = _web_presentation(new_outcome)
    retained_result = new_outcome.result
    dice_details = (
        _dice_details_for_retained_result(retained_result) if trace else None
    )
    dice_roll_offense = 0
    dice_roll_defense = 0
    if trace:
        dice_roll_offense = getattr(retained_result, "dice_roll", 0) or 0
        if dice_details and "offense" in dice_details:
            dice_roll_offense = dice_details["offense"]["total"]
        if dice_details and "defense" in dice_details:
            dice_roll_defense = dice_details["defense"]["total"]

    penalty_choice_model = None
    if new_outcome.penalty_choice:
        penalty_choice_model = _penalty_choice_model(engine.get_penalty_choice_preview(new_outcome))

    play_result = PlayResult(
        result=new_outcome.result.result_type.value
        if hasattr(new_outcome.result, "result_type")
        else str(new_outcome.result),
        yards=new_outcome.yards_gained,
        description=new_outcome.description,
        narrative=narrative,
        trace=trace,
        defensive_timeout_used=new_outcome.defensive_timeout_used,
        turnover=new_outcome.turnover,
        scoring=scoring,
        touchdown=new_outcome.touchdown,
        new_ball_position=pre_kickoff_ball_position
        if pre_kickoff_ball_position is not None
        else engine.state.ball_position,
        new_down=engine.state.down,
        new_yards_to_go=engine.state.yards_to_go,
        new_score_home=engine.state.home_score,
        new_score_away=engine.state.away_score,
        possession_changed=new_outcome.turnover or scoring,
        game_over=engine.state.game_over,
        quarter_changed=False,
        half_changed=engine.halftime_pending(),
        pending_penalty_decision=new_outcome.pending_penalty_decision,
        penalty_choice=penalty_choice_model,
        pending_end_zone_interception_return_decision=pending_interception,
        int_catch_depth=new_outcome.int_catch_depth,
        int_catch_field_position=new_outcome.int_catch_field_position,
        interception_return_situation=new_outcome.interception_return_situation,
        int_return_team=new_outcome.int_return_team,
        play_type=new_outcome.play_type.value
        if hasattr(new_outcome.play_type, "value")
        else str(new_outcome.play_type),
    )
    overtime_started = _start_owed_overtime(game, engine)

    return ExecutePlayResponse(
        player_play="PENALTY",
        cpu_play="CPU",
        offense_play=offense_play,
        defense_play=defense_play,
        offense_call=offense_call,
        defense_call=defense_call,
        dice_roll_offense=dice_roll_offense,
        dice_roll_defense=dice_roll_defense,
        dice_details=dice_details,
        result=play_result,
        game_state=game_state_to_response(
            game, is_kickoff=False if overtime_started else None,
        ),
    )


class EndZoneInterceptionDecisionRequest(BaseModel):
    game_id: str
    attempt_return: bool


@registry.post("/api/game/end-zone-interception-decision", response_model=ExecutePlayResponse)
async def apply_end_zone_interception_decision(request: EndZoneInterceptionDecisionRequest):
    """Resolve the engine's pending own-end-zone interception return choice."""
    if request.game_id not in games:
        raise HTTPException(status_code=404, detail="Game not found")

    game = games[request.game_id]
    engine = game["engine"]
    outcome = getattr(engine, "_last_play_outcome", None)
    if (
        not outcome
        or not outcome.pending_end_zone_interception_return_decision
        or not engine.has_pending_end_zone_interception
    ):
        raise HTTPException(
            status_code=400, detail="No pending end-zone interception decision"
        )

    human_is_home = game.get("human_is_home", game["home_team"].id == game.get("player_team_id"))
    return_team_is_home = not engine.state.is_home_possession
    if return_team_is_home == human_is_home:
        attempt_return = request.attempt_return
    else:
        attempt_return = cpu_should_attempt_end_zone_return(
            engine, outcome, return_team_is_home
        )

    new_outcome = engine.apply_end_zone_interception_return_decision(
        outcome, attempt_return
    )
    pending_calls = game.get("history_pending_preplay") or {}
    offense_call, defense_call = _web_outcome_calls(new_outcome)
    offense_call = pending_calls.get("history_offense_call") or offense_call
    defense_call = pending_calls.get("history_defense_call") or defense_call
    offense_play, defense_play = _web_outcome_play_codes(new_outcome)
    offense_play = pending_calls.get("history_offense_play") or offense_play
    defense_play = pending_calls.get("history_defense_play") or defense_play
    narrative, trace = _web_presentation(new_outcome)
    scoring, _, pre_kickoff_ball_position = _arm_follow_up_state(
        game, engine, new_outcome
    )
    overtime_started = _start_owed_overtime(game, engine)

    return ExecutePlayResponse(
        player_play="INT RETURN",
        cpu_play="CPU",
        offense_play=offense_play,
        defense_play=defense_play,
        offense_call=offense_call,
        defense_call=defense_call,
        dice_roll_offense=0,
        dice_roll_defense=0,
        result=PlayResult(
            result=new_outcome.result.result_type.value
            if hasattr(new_outcome.result, "result_type")
            else str(new_outcome.result),
            yards=new_outcome.yards_gained,
            description=new_outcome.description,
            narrative=narrative,
            trace=trace,
            defensive_timeout_used=new_outcome.defensive_timeout_used,
            turnover=new_outcome.turnover,
            scoring=scoring,
            touchdown=new_outcome.touchdown,
            new_ball_position=pre_kickoff_ball_position
            if pre_kickoff_ball_position is not None
            else engine.state.ball_position,
            new_down=engine.state.down,
            new_yards_to_go=engine.state.yards_to_go,
            new_score_home=engine.state.home_score,
            new_score_away=engine.state.away_score,
            possession_changed=new_outcome.turnover or scoring,
            game_over=engine.state.game_over,
            quarter_changed=False,
            half_changed=engine.halftime_pending(),
            pending_end_zone_interception_return_decision=False,
            play_type=new_outcome.play_type.value
            if hasattr(new_outcome.play_type, "value")
            else str(new_outcome.play_type),
        ),
        game_state=game_state_to_response(
            game, is_kickoff=False if overtime_started else None,
        ),
    )


class SaveReplayResponse(BaseModel):
    replay_id: str
    game_state: GameStateResponse
    play_history: list[dict[str, Any]]
    created_at: str
    season: str


class LoadReplayRequest(BaseModel):
    replay_data: dict[str, Any]


class RestoreCheckpointRequest(BaseModel):
    checkpoint: str


@registry.post("/api/game/checkpoint/{game_id}")
async def checkpoint_game(game_id: str) -> dict:
    """Export a portable full engine checkpoint, rather than a display replay."""
    from checkpoints import chart_identity, export_checkpoint
    if game_id not in games:
        raise HTTPException(status_code=404, detail="Game not found")
    game = games[game_id]
    try:
        identities = {
            side: chart_identity(game[f"{side}_team"],
                                 Path(getattr(game["engine"].state, f"{side}_chart").team_dir))
            for side in ("home", "away")
        }
        rules_year = str(game['engine'].season_rules.season)
        rules_dir = _find_season_dir(rules_year)
        if rules_dir is None:
            raise ValueError("Governing rules are unavailable")
        rules_path = rules_dir / f"{rules_year}.yaml"
        rules = {
            "season": rules_year,
            "sha256": hashlib.sha256(rules_path.read_bytes()).hexdigest(),
            "kickoff": game["engine"].season_rules.kickoff.to_dict(),
        }
        return {"checkpoint": export_checkpoint(game, identities, rules)}
    except (ValueError, TypeError, RecursionError, OSError) as exc:
        raise HTTPException(status_code=400, detail=f"Cannot save this session: {exc}") from exc


def _restored_pending_result(engine: PaydirtGameEngine) -> Optional[PlayResult]:
    """Expose retained engine choices without executing or inferring a play."""
    outcome = getattr(engine, "_last_play_outcome", None)
    penalty = bool(getattr(outcome, "pending_penalty_decision", False))
    interception = bool(engine.has_pending_end_zone_interception)
    if not penalty and not interception:
        return None
    if outcome is None:
        raise ValueError("Pending choice has no retained engine outcome")
    state = engine.state
    return PlayResult(
        result=outcome.result.result_type.value, yards=outcome.yards_gained,
        description=outcome.description, turnover=outcome.turnover,
        new_ball_position=state.ball_position, new_down=state.down,
        new_yards_to_go=state.yards_to_go, new_score_home=state.home_score,
        new_score_away=state.away_score, game_over=state.game_over,
        pending_penalty_decision=penalty,
        penalty_choice=_penalty_choice_model(engine.get_penalty_choice_preview(outcome)) if penalty else None,
        pending_end_zone_interception_return_decision=interception,
        int_catch_depth=getattr(outcome, "int_catch_depth", 0),
        int_catch_field_position=getattr(outcome, "int_catch_field_position", ""),
        interception_return_situation=getattr(outcome, "interception_return_situation", ""),
        int_return_team=getattr(outcome, "int_return_team", ""),
    )


@registry.post("/api/game/restore")
async def restore_game_checkpoint(request: RestoreCheckpointRequest) -> dict:
    """Restore only compatible trusted chart editions; register after validation."""
    from checkpoints import (
        Codec,
        chart_identity,
        chart_identity_matches,
        parse_checkpoint,
        restore_checkpoint,
        restored_season_rules,
        rules_hash_matches,
    )
    try:
        data = parse_checkpoint(request.checkpoint)
        teams = {}
        charts = {}
        for side in ("home", "away"):
            identity = data["teams"][side]
            if not isinstance(identity, dict) or set(identity) != {"season", "team_id", "hashes"}:
                raise ValueError("Invalid team identity")
            directory = _find_season_dir(identity["season"])
            if directory is None or _team_directory(directory, identity["team_id"]) is None:
                raise ValueError("Required chart edition is unavailable")
            team = load_team_info(directory, identity["team_id"])
            if not chart_identity_matches(identity, chart_identity(team, directory / team.id)):
                raise ValueError("Team metadata or rules content differs from saved edition")
            clear_roster_cache(str(directory / team.id))
            teams[side] = team
            charts[side] = load_team_chart(str(directory / team.id))
        engine = PaydirtGameEngine(charts["home"], charts["away"])
        rules = data['rules']
        if not isinstance(rules, dict) or set(rules) not in (
            {'season', 'sha256'}, {'season', 'sha256', 'kickoff'},
        ):
            raise ValueError("Invalid governing rules")
        rules_dir = _find_season_dir(rules['season'])
        if rules_dir is None:
            raise ValueError("Governing rules are unavailable")
        rules_path = rules_dir / f"{rules['season']}.yaml"
        if (rules_path.is_symlink()
                or not rules_hash_matches(
                    rules['season'],
                    rules['sha256'],
                    hashlib.sha256(rules_path.read_bytes()).hexdigest(),
                )):
            raise ValueError("Governing rules content differs")
        engine.season_rules = restored_season_rules(
            rules['season'],
            rules['sha256'],
            load_season_rules(rules_dir),
        )
        engine.season_rules.kickoff = parse_kickoff_snapshot(
            rules.get('kickoff'), rules['season'],
        )
        # Decode session metadata with a complete, trusted codec before choosing
        # normal AI construction. Nothing enters the active registry yet.
        template = {"engine": engine, "ai": create_computer_ai('hard', engine, cpu_is_home=False)}
        session = Codec(template).decode(data["session"])
        if not isinstance(session, dict) or type(session.get("human_is_home")) is not bool:
            raise ValueError("Missing control metadata")
        difficulty = session.get("difficulty")
        if difficulty not in {"easy", "medium", "hard"}:
            raise ValueError("Unsupported difficulty")
        game_id = f"game_{uuid.uuid4().hex[:8]}"
        game = {"game_id": game_id, "engine": engine,
                "ai": create_computer_ai(difficulty, engine, cpu_is_home=not session['human_is_home']),
                "human_is_home": session['human_is_home'],
                "home_team": teams['home'], "away_team": teams['away']}
        game = restore_checkpoint(data, game)
        game.pop("coach_consumed_briefing_id", None)
        if game.get("coach_suggestion_history_version") != COACH_SUGGESTION_HISTORY_VERSION:
            game.pop("coach_suggestion_history", None)
        game["coach_suggestion_history_version"] = COACH_SUGGESTION_HISTORY_VERSION
        if game["engine"].state.is_overtime and not game["engine"].state.ot_coin_toss_resolved:
            game["overtime_pending"] = True
        elif "overtime_pending" in game:
            game["overtime_pending"] = False
        # Earlier kickoff checkpoints could retain the engine's owed try while
        # omitting the web flag and PAT setup. Recover that obligation without
        # replaying the score or changing clock, possession or recorded stats.
        if game["engine"].pending_post_score_action() == "try" and not game.get("pending_pat", False):
            game["pending_pat"] = True
            game["is_kickoff"] = False
            game["engine"].setup_for_pat()
        _start_owed_overtime(game, game["engine"])
        state = game_state_to_response(game)
        pending_result = _restored_pending_result(game["engine"])
    except (ValueError, TypeError, KeyError, AttributeError, OverflowError, RecursionError, OSError) as exc:
        raise HTTPException(status_code=400, detail=f"Cannot restore checkpoint: {exc}") from exc
    games[game_id] = game
    return {"game_id": game_id, "game_state": state, "play_history": game.get("play_history", []),
            "difficulty": difficulty, "pending_result": pending_result}


@registry.post("/api/game/checkpoint-detach")
async def detach_game_checkpoint(request: RestoreCheckpointRequest) -> dict:
    """Export a standalone checkpoint with season linkage removed."""
    restored = await restore_game_checkpoint(request)
    game_id = restored["game_id"]
    try:
        game = games[game_id]
        game.pop("campaign_id", None)
        game.pop("fixture_id", None)
        return await checkpoint_game(game_id)
    finally:
        games.pop(game_id, None)


@registry.post("/api/game/save-replay/{game_id}", response_model=SaveReplayResponse)
async def save_replay(game_id: str):
    """Save current game state and play history for replay."""
    if game_id not in games:
        raise HTTPException(status_code=404, detail="Game not found")

    game = games[game_id]

    replay_id = f"replay_{uuid.uuid4().hex[:8]}"

    return SaveReplayResponse(
        replay_id=replay_id,
        game_state=game_state_to_response(game),
        play_history=game.get("play_history", []),
        created_at=datetime.now().isoformat(),
        season=game.get("season", "1983"),
    )


def _replay_touchdown_quarter(play_history: Any) -> Optional[int]:
    """Infer a legacy pending try's scoring quarter from its touchdown entry."""
    if not isinstance(play_history, list):
        return None
    for play in reversed(play_history):
        if not isinstance(play, dict):
            continue
        text = f"{play.get('description') or ''} {play.get('headline') or ''}".lower()
        if "touchdown" not in text:
            continue
        quarter = play.get("quarter")
        if type(quarter) is int and quarter >= 1:
            return quarter
        return None
    return None


_REPLAY_TEAM_STAT_FIELDS = (
    "first_downs",
    "total_yards",
    "rushing_yards",
    "passing_yards",
    "turnovers",
    "penalties",
    "penalty_yards",
    "sacks",
    "sack_yards",
    "interceptions_thrown",
    "fumbles_lost",
)


def _restore_team_stats(stats: TeamStats, value: Any) -> None:
    """Restore complete box-score fields from a replay into engine stats.

    Args:
        stats: Engine-initialized team stats. Updating it in place keeps the
            advanced stat counters so plays after a replay keep recording.
        value: The replay's ``home_stats`` or ``away_stats`` mapping.

    Returns:
        None. Legacy or malformed payloads leave the stats unrecorded so the
        API reports the box score as unavailable instead of showing zeroes.
    """
    stats._box_score_recorded = False
    if not isinstance(value, dict):
        return
    if any(field not in value for field in _REPLAY_TEAM_STAT_FIELDS):
        return

    numbers: dict[str, int] = {}
    breakdown_complete = True
    for field in _REPLAY_TEAM_STAT_FIELDS:
        raw = value[field]
        if field in ("interceptions_thrown", "fumbles_lost") and raw is None:
            breakdown_complete = False
            numbers[field] = 0
            continue
        if type(raw) is not int or raw < 0:
            return
        numbers[field] = raw

    for field, number in numbers.items():
        setattr(stats, field, number)
    stats._turnover_breakdown_complete = breakdown_complete
    stats._box_score_recorded = True


@registry.post("/api/game/load-replay")
async def load_replay(request: LoadReplayRequest):
    """Load a saved replay and create a new game from it."""
    replay_data = request.replay_data

    if "game_state" not in replay_data:
        raise HTTPException(status_code=400, detail="Invalid replay data: missing game_state")

    game_state = replay_data["game_state"]

    def replay_team_id(value: Any) -> Optional[str]:
        team_id = value.get("id") if isinstance(value, dict) else value
        if (not isinstance(team_id, str) or not team_id or team_id in {".", ".."}
                or any(character in team_id for character in ("/", "\\", "\x00"))):
            return None
        return team_id

    home_team_id = replay_team_id(game_state.get("home_team"))
    away_team_id = replay_team_id(game_state.get("away_team"))
    if home_team_id is None or away_team_id is None:
        raise HTTPException(status_code=400, detail="Invalid replay data: invalid team info")

    def find_season_for_teams(home_id, away_id):
        """Find a season that contains BOTH teams (searches all season paths)."""
        for seasons_path in get_all_season_paths():
            if not seasons_path.exists():
                continue
            for season_dir in sorted(seasons_path.iterdir()):
                if (
                    _confined_directory(seasons_path, season_dir.name) is not None
                    and _team_directory(season_dir, home_id) is not None
                    and _team_directory(season_dir, away_id) is not None
                ):
                    return season_dir.name
        return None

    # Check: replay_data.season (new format) -> game_state.season (legacy format) -> search by team
    season = replay_data.get("season") or game_state.get("season")

    # Validate that the season actually contains BOTH teams, if not, detect from teams
    if season:
        season_dir = _find_season_dir(season)
        if (
            season_dir is None
            or _team_directory(season_dir, home_team_id) is None
            or _team_directory(season_dir, away_team_id) is None
        ):
            season = None  # Invalid season, will detect from teams

    if not season:
        season = find_season_for_teams(home_team_id, away_team_id)
    if not season:
        raise HTTPException(
            status_code=400, detail="Could not determine season for team. Please start a new game."
        )

    season_dir = _find_season_dir(season)
    if season_dir is None:
        raise HTTPException(status_code=404, detail=f"Season '{season}' not found")

    if _team_directory(season_dir, home_team_id) is None:
        raise HTTPException(
            status_code=400, detail=f"Team '{home_team_id}' not found in season '{season}'"
        )

    home_team = load_team_info(season_dir, home_team_id)
    away_team = load_team_info(season_dir, away_team_id)

    home_chart = load_team_chart(str(season_dir / home_team.id))
    away_chart = load_team_chart(str(season_dir / away_team.id))

    game_id = f"game_{uuid.uuid4().hex[:8]}"

    engine = PaydirtGameEngine(home_chart, away_chart)
    try:
        engine.set_end_zone_interception_return(True, game_state.get("home_end_zone_interception_return", False))
        engine.set_end_zone_interception_return(False, game_state.get("away_end_zone_interception_return", False))
        for home, key in ((True, "home_end_zone_interception_policy"),
                          (False, "away_end_zone_interception_policy")):
            policy = game_state.get(key)
            if policy:
                engine.set_end_zone_interception_policy(home, policy)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    difficulty = replay_data.get("difficulty", "medium")

    new_game = {
        "game_id": game_id,
        "home_team": home_team,
        "away_team": away_team,
        "human_plays_offense": game_state.get("player_offense", True),
        "player_team_id": game_state.get("human_team_id", home_team_id),
        "cpu_team_id": game_state.get("cpu_team_id", away_team_id),
        "engine": engine,
        "ai": create_computer_ai(
            difficulty, engine, cpu_is_home=home_team.id == game_state.get("cpu_team_id", away_team_id)
        ),
        "created_at": datetime.now(),
        "season": season,
        "difficulty": difficulty,
        "play_history": replay_data.get("play_history", []),
    }


    # Restore game state from replay
    state = engine.state
    state.home_score = game_state.get("home_score", 0)
    state.away_score = game_state.get("away_score", 0)
    state.quarter = game_state.get("quarter", 1)
    state.time_remaining = game_state.get("time_remaining", 900) / 60  # Convert seconds to minutes
    state.down = game_state.get("down", 1)
    state.yards_to_go = game_state.get("yards_to_go", 10)
    state.ball_position = game_state.get("ball_position", 20)
    state.home_timeouts = game_state.get("home_timeouts", 3)
    state.away_timeouts = game_state.get("away_timeouts", 3)

    # Set possession correctly
    possession = game_state.get("possession", "home")
    state.is_home_possession = possession == "home"
    _restore_team_stats(state.home_stats, game_state.get("home_stats"))
    _restore_team_stats(state.away_stats, game_state.get("away_stats"))

    # Check if this game needs kickoff transition after a score or halftime
    # If the last play was a TD/FG/safety but game state wasn't set up for kickoff,
    # we need to fix it (this was a bug in the original code)
    play_history = replay_data.get("play_history", [])

    # Check if game is already in kickoff position (no transition needed)
    kickoff_spot = engine.season_rules.kickoff.kickoff_spot
    saved_ball_position = game_state.get("ball_position", 20)
    saved_down = game_state.get("down", 1)
    saved_yards_to_go = game_state.get("yards_to_go", 10)
    saved_quarter = game_state.get("quarter", 1)
    saved_time = game_state.get("time_remaining", 0)
    is_already_in_kickoff_position = (
        saved_ball_position == kickoff_spot and saved_down == 1 and saved_yards_to_go == 10
    )

    # Check if this is start of 2nd half (Q3, 15:00, kickoff position)
    is_halftime_kickoff = (
        saved_quarter == 3
        and saved_time == 900
        and saved_ball_position == kickoff_spot
        and saved_down == 1
        and saved_yards_to_go == 10
    )

    needs_kickoff_transition = is_halftime_kickoff
    # Check for explicit pending_pat flag from frontend save
    explicit_pending_pat = game_state.get("pending_pat", False)
    has_pending_pat = explicit_pending_pat

    if (
        play_history
        and len(play_history) > 0
        and not is_already_in_kickoff_position
        and not explicit_pending_pat
        and not is_halftime_kickoff
    ):
        last_play = play_history[-1]
        if last_play is None:
            last_play = {}
        description = str(last_play.get("description") or "").lower()
        headline = str(last_play.get("headline") or "").lower()

        if any(term in description or term in headline for term in ["field goal good", "safety"]):
            needs_kickoff_transition = True
        elif "touchdown" in description or "touchdown" in headline:
            # Check if a PAT was already attempted after this TD
            last_score_idx = len(play_history) - 1
            pat_found = False
            for i in range(len(play_history) - 1, -1, -1):
                play = play_history[i] or {}
                desc = str(play.get("description") or "").lower()
                head = str(play.get("headline") or "").lower()
                if "touchdown" in desc or "touchdown" in head:
                    last_score_idx = i
                    break
            # Check plays after the TD for a PAT attempt
            for i in range(last_score_idx + 1, len(play_history)):
                play = play_history[i] or {}
                desc = str(play.get("description") or "").lower()
                if "extra point" in desc or "two-point" in desc or "2-point" in desc:
                    pat_found = True
                    break
            if pat_found:
                needs_kickoff_transition = True
            else:
                has_pending_pat = True

    if needs_kickoff_transition:
        state.switch_possession()
        state.ball_position = kickoff_spot
        state.down = 1
        state.yards_to_go = 10
        possession = "home" if state.is_home_possession else "away"

    games[game_id] = new_game
    new_game["pending_pat"] = has_pending_pat

    # Handle pending penalty decision - we can't reconstruct the PlayOutcome
    # so we check if ball is in end zone (TD) and handle accordingly
    if state.ball_position >= 100:
        # Ball is in end zone - this was a touchdown
        state.ball_position = 100
        has_pending_pat = True
        new_game["pending_pat"] = True

    saved_try_quarter = game_state.get("pending_try_quarter")
    if type(saved_try_quarter) is not int or saved_try_quarter < 1:
        saved_try_quarter = _replay_touchdown_quarter(play_history)
    if new_game["pending_pat"] and type(saved_try_quarter) is int and saved_try_quarter >= 1:
        new_game["pending_try_quarter"] = saved_try_quarter

    return NewGameResponse(
        game_id=game_id,
        game_state=game_state_to_response(new_game, is_kickoff=needs_kickoff_transition),
        difficulty=difficulty,
    )


@registry.get("/api/debug/settings")
async def get_debug_settings():
    """Get current debug settings."""
    return {
        "deterministic_mode": False,
        "seed": None,
    }


class SetDebugModeRequest(BaseModel):
    deterministic_mode: bool = False
    seed: Optional[int] = None


@registry.post("/api/debug/settings")
async def set_debug_settings(request: SetDebugModeRequest):
    """Set debug mode for deterministic dice rolls."""
    return {
        "deterministic_mode": request.deterministic_mode,
        "seed": request.seed,
        "status": "ok",
    }


def __getattr__(name: str) -> Any:
    """Load the native router only when an HTTP host asks for it."""
    if name == "router":
        from http_adapter import build_router
        native_router = build_router(registry)
        globals()["router"] = native_router
        return native_router
    raise AttributeError(name)


from campaign_operations import register_campaign_operations

register_campaign_operations(registry, sys.modules[__name__])

from native_library_operations import register_native_library_operations

register_native_library_operations(registry, sys.modules[__name__])


def _history_response(value: Any) -> dict[str, Any]:
    return value.model_dump() if isinstance(value, BaseModel) else value


def _record_web_history(game: dict, before: dict, action: str, response: Any) -> None:
    """Retain engine-owned outcome data, including the original pre-choice state."""
    if action == "kickoff" and game["engine"].last_kickoff_context:
        origin = game["engine"].last_kickoff_context
        before = {**before, "possession": "home" if origin["kicking_home"] else "away",
            "ball_position": origin["spot"], "field_position": origin["field_position"]}
    body = _history_response(response)
    after = _history_response(body.get("game_state", {}))
    result = _history_response(body.get("result", {}))
    if result.get("pending_penalty_decision") or result.get("pending_end_zone_interception_return_decision"):
        game.setdefault("history_pending_preplay", {**before, "history_action": action,
            "history_player_play": body.get("player_play", ""), "history_cpu_play": body.get("cpu_play", ""),
            "history_offense_play": body.get("offense_play"), "history_defense_play": body.get("defense_play"),
            "history_offense_call": body.get("offense_call"),
            "history_defense_call": body.get("defense_call")})
        return
    before = game.pop("history_pending_preplay", before)
    action = before.get("history_action", action)
    home = before["home_team"]
    away = before["away_team"]
    home_label = home.get("short_name") or home["id"]
    away_label = away.get("short_name") or away["id"]
    offense = home_label if before["possession"] == "home" else away_label
    defense = away_label if before["possession"] == "home" else home_label
    dice = body.get("dice_details") or {}
    player_play = before.get("history_player_play", body.get("player_play", ""))
    cpu_play = before.get("history_cpu_play", body.get("cpu_play", ""))
    offense_play, defense_play = (player_play, cpu_play) if before["player_offense"] else (cpu_play, player_play)
    offense_play = before.get("history_offense_play") or body.get("offense_play") or offense_play
    defense_play = before.get("history_defense_play") or body.get("defense_play") or defense_play
    if action == "kickoff":
        offense_play, defense_play = "KO", "KR"
    elif action == "extra-point":
        offense_play, defense_play = "XP", ""
    elif action == "two-point":
        offense_play, defense_play = "2PT", ""
    offense_call = before.get("history_offense_call") or body.get("offense_call")
    defense_call = before.get("history_defense_call") or body.get("defense_call")
    # A snap is recorded at its pre-snap spot and clock. The overtime-start
    # transition belongs to the period it opens; kickoff history keeps its
    # effective engine origin and the other actions keep their pre-action state.
    period = after if action == "overtime/start" else before
    # A kickoff always starts a fresh series; the engine owns that 1st-and-10 state.
    down_source = after if action == "kickoff" else period
    entry = {
        "action": action, "quarter": period["quarter"],
        "timeRemaining": before["time_remaining"] if action == "execute" else after["time_remaining"],
        "down": down_source["down"], "yardsToGo": down_source["yards_to_go"],
        "ballPosition": period["ball_position"], "lineOfScrimmage": period["ball_position"],
        "fieldPosition": period["field_position"], "newFieldPosition": after["field_position"],
        "newPosition": after["ball_position"], "possession": period["possession"],
        "possessionSemantics": "preplay", "humanIsHome": before["human_is_home"],
        "offenseTeam": offense, "defenseTeam": defense,
        "homeTeamAbbrev": home_label, "awayTeamAbbrev": away_label,
        "playerTeam": home_label if before["human_is_home"] else away_label,
        "offensePlay": offense_play, "defensePlay": defense_play,
        "offenseCall": offense_call, "defenseCall": defense_call,
        "offenseDice": dice.get("offense"), "defenseDice": dice.get("defense"),
        "description": result.get("description") or body.get("description") or action.replace("-", " ").capitalize(),
        "narrative": result.get("narrative") or body.get("narrative"),
        "trace": result.get("trace") or body.get("trace"),
        "commentary": result.get("commentary"),
        "ruleExplanation": result.get("rule_explanation"), "headline": result.get("headline"),
        "yards": result.get("yards", 0),
        "turnover": result.get("turnover", False), "bigPlayFactor": result.get("big_play_factor", 0),
        "scoreChange": f"SCORE! {after['home_score']}-{after['away_score']}" if
            (after["home_score"], after["away_score"]) != (before["home_score"], before["away_score"]) else None,
    }
    game.setdefault("play_history", []).append(entry)


def _install_web_history() -> None:
    """Use the same acknowledgement boundary for HTTP and worker dispatch."""
    actions = {"execute", "kickoff", "extra-point", "two-point", "penalty-decision",
               "end-zone-interception-decision", "timeout", "overtime/start"}
    def wrap(handler: Any, action: str) -> Any:
        @wraps(handler)
        async def recorded(*args: Any, **kwargs: Any) -> Any:
            request = kwargs.get("request") or (args[0] if args else None)
            game = games.get(getattr(request, "game_id", None))
            before = deepcopy(game_state_to_response(game).model_dump(exclude={"play_history"})) if game else None
            response = await handler(*args, **kwargs)
            if game is not None and before is not None:
                _record_web_history(game, before, action, response)
                state = response.game_state if isinstance(response, BaseModel) else response.get("game_state")
                history = deepcopy(game.get("play_history", []))
                if isinstance(state, BaseModel):
                    state.play_history = history
                elif isinstance(state, dict):
                    state["play_history"] = history
            return response
        recorded.__annotations__ = get_type_hints(handler)
        return recorded
    for operation in registry.operations:
        action = operation.path.removeprefix("/api/game/")
        if operation.method == "POST" and action in actions:
            operation.handler = wrap(operation.handler, action)


_install_web_history()
