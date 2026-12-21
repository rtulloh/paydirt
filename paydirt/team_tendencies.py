"""Team personality and play-calling tendencies from sidecar season config.

Tendency profiles describe how a real team tended to play: offensive run/pass
usage, defensive base front, and defensive blitz/pressure rates. They are
descriptive coaching identity, never chart odds or conversion probabilities.
Seasons and teams without a profile stay neutral so existing behavior is
untouched.
"""
from __future__ import annotations

import logging
import math
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

logger = logging.getLogger(__name__)

SCHEMA_VERSION = 1
DEFAULT_CONFIG_DIR = Path(__file__).resolve().parents[1] / "config" / "team-tendencies"

RUN_BIAS_WIDTH = 0.10
BLITZ_BIAS_WIDTH = 0.10
OFFENSE_DEADBAND = 0.015
DEFENSE_DEADBAND = 0.005
IDENTITY_THRESHOLD = 0.35
FOUR_MAN_PRESSURE_MARGIN = 0.015

OFFENSE_IDENTITY_LABELS = {
    "pass_first": "Pass-first offense",
    "run_first": "Run-first offense",
    "balanced": "Balanced offense",
}

DEFENSE_IDENTITY_LABELS = {
    "blitz_heavy": "Blitz-heavy defense",
    "coverage_first": "Coverage-first defense",
    "four_man_pressure": "Four-man pressure defense",
    "balanced": "Balanced defense",
}

BASE_FRONT_ALIASES = {
    "3-4": "3-4",
    "3-4-4": "3-4",
    "4-3": "4-3",
    "4-3-4": "4-3",
}

BASE_FRONT_LABELS = {
    "3-4": "Base 3-4",
    "4-3": "Base 4-3",
}

BASE_FRONT_ADVICE = {
    "3-4": "Base 3-4: four-linebacker front, hybrid looks, and pressure from the second level.",
    "4-3": "Base 4-3: four-man front, with nickel as the common sub-package.",
}

OFFENSE_COACH_NOTES = {
    "run_first": "How to coach it: establish the run on early downs and control the clock.",
    "pass_first": "How to coach it: lean into early-down passing and play-action.",
    "balanced": "How to coach it: stay balanced and attack the defensive look.",
}

DEFENSE_COACH_NOTES = {
    "blitz_heavy": "You have a blitz-heavy package; use pressure on passing downs.",
    "four_man_pressure": "Your front four can generate pressure without extra rushers.",
    "coverage_first": "Your defense is coverage-first; protect against big plays.",
    "balanced": "Balanced defense; match the situation.",
}

OPPONENT_OFFENSE_NOTES = {
    "run_first": "Expect early-down runs; load up against the run.",
    "pass_first": "Expect early-down passes; mix coverage and pressure.",
    "balanced": "No strong offensive tendency; stay situational.",
}

OPPONENT_DEFENSE_NOTES = {
    "blitz_heavy": "Blitz-heavy defense: expect pressure; screens, draws, and quick passes can punish a blitz.",
    "four_man_pressure": "Four-man pressure defense: their front generates pressure without extra rushers; get the ball out quickly.",
    "coverage_first": "Coverage-first defense: they rarely send extra rushers; be patient and take the underneath completions.",
    "balanced": "Balanced defense: no strong defensive tendency; stay situational.",
}


@dataclass(frozen=True)
class OffenseTendencies:
    """Descriptive offensive usage and its normalized run/pass tilt.

    PROE is retained for analysis but is intentionally omitted from coach-assist
    summaries so the panel stays in plain coaching language.
    """

    neutral_pass_rate: float | None = None
    first_down_run_rate: float | None = None
    proe: float | None = None
    run_bias: float = 0.0


@dataclass(frozen=True)
class DefenseTendencies:
    """Descriptive defensive front, usage, and normalized blitz tilt."""

    blitz_rate: float | None = None
    pressure_rate: float | None = None
    blitz_bias: float = 0.0
    base_front: str | None = None


@dataclass(frozen=True)
class TeamTendencies:
    """One team's identity profile. Defaults to a neutral, no-data profile."""

    season: int | None = None
    team: str = ""
    offense: OffenseTendencies = field(default_factory=OffenseTendencies)
    defense: DefenseTendencies = field(default_factory=DefenseTendencies)
    offense_identity: str = "unknown"
    defense_identity: str = "unknown"
    is_neutral: bool = True

    @property
    def first_down_run_rate_display(self) -> float | None:
        """First-down run rate as stored (a fraction in [0, 1])."""
        return self.offense.first_down_run_rate

    def offense_summary(self) -> str:
        """Return a concise human-readable offense identity, or empty if neutral."""
        if self.is_neutral or self.offense_identity == "unknown":
            return ""
        label = OFFENSE_IDENTITY_LABELS.get(self.offense_identity, "Balanced offense")
        details = []
        if self.offense.neutral_pass_rate is not None:
            details.append(f"{self.offense.neutral_pass_rate:.1%} neutral pass rate")
        if self.offense.first_down_run_rate is not None:
            details.append(f"{self.offense.first_down_run_rate:.1%} runs on 1st & 10")
        return f"{label}: {', '.join(details)}" if details else label

    def defense_summary(self) -> str:
        """Return a concise human-readable defense identity, or empty if neutral."""
        if self.is_neutral:
            return ""
        title_parts = []
        if self.defense.base_front in BASE_FRONT_LABELS:
            title_parts.append(BASE_FRONT_LABELS[self.defense.base_front])
        if self.defense_identity != "unknown":
            identity_label = DEFENSE_IDENTITY_LABELS.get(
                self.defense_identity, "Balanced defense"
            )
            if title_parts:
                identity_label = identity_label[0].lower() + identity_label[1:]
            title_parts.append(identity_label)
        title = ", ".join(title_parts)
        details = []
        if self.defense.blitz_rate is not None:
            details.append(f"{self.defense.blitz_rate:.1%} blitz rate")
        if self.defense.pressure_rate is not None:
            details.append(f"{self.defense.pressure_rate:.1%} pressure rate")
        if not title and not details:
            return ""
        return f"{title}: {', '.join(details)}" if details else title

    def base_front_advice(self) -> str:
        """Return broad coaching context for the team's base front."""
        if self.defense.base_front is None:
            return ""
        return BASE_FRONT_ADVICE.get(self.defense.base_front, "")

    def offense_coach_note(self) -> str:
        """Return plain-language coaching guidance for the offensive identity."""
        return OFFENSE_COACH_NOTES.get(self.offense_identity, "How to coach it: stay situational.")

    def defense_coach_note(self) -> str:
        """Return plain-language coaching guidance for the defensive identity."""
        return DEFENSE_COACH_NOTES.get(self.defense_identity, "Balanced defense; match the situation.")

    def display_dict(self) -> dict[str, Any] | None:
        """Return a JSON-safe profile for browser identity cards, without PROE."""
        if self.is_neutral:
            return None
        return {
            "season": self.season,
            "team": self.team,
            "offense_identity": self.offense_identity,
            "offense_label": OFFENSE_IDENTITY_LABELS.get(self.offense_identity, "Balanced offense"),
            "defense_identity": self.defense_identity,
            "defense_label": DEFENSE_IDENTITY_LABELS.get(
                self.defense_identity, "Balanced defense"
            ),
            "neutral_pass_rate": self.offense.neutral_pass_rate,
            "first_down_run_rate": self.offense.first_down_run_rate,
            "blitz_rate": self.defense.blitz_rate,
            "pressure_rate": self.defense.pressure_rate,
            "base_front": self.defense.base_front,
            "base_front_label": BASE_FRONT_LABELS.get(self.defense.base_front or "", ""),
            "base_front_advice": self.base_front_advice(),
            "offense_summary": self.offense_summary(),
            "defense_summary": self.defense_summary(),
            "offense_coach_note": self.offense_coach_note(),
            "defense_coach_note": self.defense_coach_note(),
        }


@dataclass(frozen=True)
class _Baselines:
    neutral_pass_rate: float
    first_down_run_rate: float
    blitz_rate: float
    pressure_rate: float


def _rate(value: Any) -> float | None:
    """Accept a finite fraction in [0, 1]; reject everything else."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    number = float(value)
    if not math.isfinite(number) or not 0.0 <= number <= 1.0:
        return None
    return number


def _base_front(value: Any) -> str | None:
    """Accept broad 3-4/4-3 personnel labels and normalize them."""
    if not isinstance(value, str):
        return None
    return BASE_FRONT_ALIASES.get(value.strip().lower())


def _finite_number(value: Any) -> float | None:
    """Accept any finite numeric value (used for PROE percentage points)."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    number = float(value)
    return number if math.isfinite(number) else None


def _clamp_tilt(difference: float, width: float, deadband: float) -> float:
    """Normalize a difference to [-1, 1], treating tiny gaps as balanced."""
    if abs(difference) < deadband:
        return 0.0
    return max(-1.0, min(1.0, difference / width))


def _parse_baselines(raw: Any) -> _Baselines | None:
    if not isinstance(raw, Mapping):
        return None
    values = [
        _rate(raw.get("neutral_pass_rate")),
        _rate(raw.get("first_down_run_rate")),
        _rate(raw.get("blitz_rate")),
        _rate(raw.get("pressure_rate")),
    ]
    if any(value is None for value in values):
        return None
    return _Baselines(*values)  # type: ignore[arg-type]


def _offense_identity(run_bias: float) -> str:
    if run_bias >= IDENTITY_THRESHOLD:
        return "run_first"
    if run_bias <= -IDENTITY_THRESHOLD:
        return "pass_first"
    return "balanced"


def _defense_identity(blitz_bias: float, pressure_rate: float | None,
                      baseline_pressure: float) -> str:
    if blitz_bias >= IDENTITY_THRESHOLD:
        return "blitz_heavy"
    if blitz_bias <= -IDENTITY_THRESHOLD:
        if (pressure_rate is not None
                and pressure_rate > baseline_pressure + FOUR_MAN_PRESSURE_MARGIN):
            return "four_man_pressure"
        return "coverage_first"
    return "balanced"


def _build_profile(
    season: int | None, team: str, raw: Mapping[str, Any], baselines: _Baselines,
) -> TeamTendencies:
    offense_raw = raw.get("offense") if isinstance(raw.get("offense"), Mapping) else {}
    defense_raw = raw.get("defense") if isinstance(raw.get("defense"), Mapping) else {}

    neutral_pass = _rate(offense_raw.get("neutral_pass_rate"))
    first_down_run = _rate(offense_raw.get("first_down_run_rate"))
    proe = _finite_number(offense_raw.get("proe"))
    blitz_rate = _rate(defense_raw.get("blitz_rate"))
    pressure_rate = _rate(defense_raw.get("pressure_rate"))
    base_front = _base_front(defense_raw.get("base_front"))

    if neutral_pass is not None:
        run_bias = _clamp_tilt(
            baselines.neutral_pass_rate - neutral_pass,
            RUN_BIAS_WIDTH, OFFENSE_DEADBAND,
        )
    elif first_down_run is not None:
        run_bias = _clamp_tilt(
            first_down_run - baselines.first_down_run_rate,
            RUN_BIAS_WIDTH, OFFENSE_DEADBAND,
        )
    else:
        run_bias = 0.0

    blitz_bias = (
        _clamp_tilt(
            blitz_rate - baselines.blitz_rate,
            BLITZ_BIAS_WIDTH, DEFENSE_DEADBAND,
        )
        if blitz_rate is not None else 0.0
    )

    has_offense = any(value is not None for value in (neutral_pass, first_down_run, proe))
    has_defense_rates = any(value is not None for value in (blitz_rate, pressure_rate))
    has_defense = has_defense_rates or base_front is not None
    if not has_offense and not has_defense:
        return TeamTendencies(season=season, team=team)

    return TeamTendencies(
        season=season,
        team=team,
        offense=OffenseTendencies(
            neutral_pass_rate=neutral_pass,
            first_down_run_rate=first_down_run,
            proe=proe,
            run_bias=run_bias,
        ),
        defense=DefenseTendencies(
            blitz_rate=blitz_rate,
            pressure_rate=pressure_rate,
            blitz_bias=blitz_bias,
            base_front=base_front,
        ),
        offense_identity=_offense_identity(run_bias) if has_offense else "unknown",
        defense_identity=(
            _defense_identity(blitz_bias, pressure_rate, baselines.pressure_rate)
            if has_defense_rates else "unknown"
        ),
        is_neutral=False,
    )


def _season_from_path(team_path: Path) -> tuple[int | None, str]:
    """Return (numeric season, raw season key) from a season/team directory."""
    season_key = team_path.parent.name
    if season_key.isdigit():
        return int(season_key), season_key
    return None, season_key


def load_team_tendencies(
    team_dir: str | Path, config_dir: str | Path | None = None,
) -> TeamTendencies:
    """Load the sidecar tendency profile for a team directory.

    Missing, unreadable, malformed, or out-of-schema configuration returns a
    neutral profile instead of raising, so gameplay never depends on optional
    data being present.
    """
    team_path = Path(team_dir)
    season, season_key = _season_from_path(team_path)
    team_name = team_path.name
    neutral = TeamTendencies(season=season, team=team_name)

    root = Path(config_dir) if config_dir is not None else DEFAULT_CONFIG_DIR
    config_path = root / f"{season_key}.yaml"
    try:
        raw_text = config_path.read_text(encoding="utf-8")
        data = yaml.safe_load(raw_text)
    except FileNotFoundError:
        return neutral
    except (OSError, yaml.YAMLError) as exc:
        logger.debug("Ignoring unreadable team tendencies %s: %s", config_path, exc)
        return neutral

    if not isinstance(data, Mapping):
        return neutral
    if data.get("schema_version", SCHEMA_VERSION) != SCHEMA_VERSION:
        logger.debug("Ignoring unsupported team tendency schema in %s", config_path)
        return neutral
    baselines = _parse_baselines(data.get("baselines"))
    if baselines is None:
        logger.debug("Ignoring team tendencies without valid baselines in %s", config_path)
        return neutral

    teams = data.get("teams")
    if not isinstance(teams, Mapping):
        return neutral
    raw_team = teams.get(team_name)
    if not isinstance(raw_team, Mapping):
        return neutral
    return _build_profile(season, team_name, raw_team, baselines)
