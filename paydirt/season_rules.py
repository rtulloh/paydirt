"""
Season-specific rules loaded from YAML configuration files.

Each season directory (seasons/YYYY/) should contain a YYYY.yaml file
defining era-appropriate rules such as two-point conversion availability
and overtime format. An optional ai_behavior.yaml file can customize
CPU AI pace-of-play and strategic decisions for the era.
"""
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any

import yaml

from .overtime_rules import OvertimeFormat, OvertimeRules, get_overtime_rules


@dataclass
class TwoMinuteDrill:
    q2_hurry_when_trailing_by: int = 7
    q4_any_deficit_minutes: float = 2.0
    q4_deficit_9_minutes: float = 3.0
    q4_deficit_4_minutes: float = 2.0
    q4_always_minutes: float = 2.0
    skip_when_leading_by: int = 14


@dataclass
class HurryUp:
    q4_deficit_9_minutes: float = 3.0
    q4_deficit_4_minutes: float = 2.0
    q4_any_minutes: float = 2.0


@dataclass
class ClockKilling:
    q4_any_lead_minutes: float = 3.0
    q4_big_lead_minutes: float = 2.0
    clock_run_on_any_lead: bool = False


@dataclass
class AIStrategic:
    spike_ball_chance: float = 0.10
    oob_designation_aggression: float = 0.2
    fourth_down_aggression: float = 0.5


@dataclass
class AIBehavior:
    two_minute_drill: TwoMinuteDrill = field(default_factory=TwoMinuteDrill)
    hurry_up: HurryUp = field(default_factory=HurryUp)
    clock_killing: ClockKilling = field(default_factory=ClockKilling)
    strategic: AIStrategic = field(default_factory=AIStrategic)


@dataclass
class OvertimeConfig:
    """Overtime configuration for a season."""
    enabled: bool
    format: str  # "sudden_death" | "modified_sudden_death" | "both_possession"
    period_length_minutes: float
    max_periods_regular: int
    max_periods_playoff: int
    can_end_in_tie_regular: bool
    can_end_in_tie_playoff: bool
    coin_toss_winner_receives: bool
    format_playoff: str | None = None
    period_length_minutes_playoff: float | None = None
    timeouts_regular: int = 3
    timeouts_playoff: int = 3


@dataclass
class KickoffConfig:
    """Kickoff and onside-kick rules for a season."""
    kickoff_spot: int = 35
    dynamic: bool = False
    landing_zone_start: int = 20
    direct_end_zone_touchback_spot: int = 20
    landing_zone_touchback_spot: int = 20
    short_of_landing_zone_spot: int = 40
    out_of_bounds_spot: int = 40
    onside_eligibility: str = "legacy"  # legacy | q4_trailing | trailing | any
    touchback_from_50_spot: int | None = None

    def to_dict(self) -> dict[str, Any]:
        """Convert to dictionary for API consumption."""
        return {
            "kickoff_spot": self.kickoff_spot,
            "dynamic": self.dynamic,
            "landing_zone_start": self.landing_zone_start,
            "direct_end_zone_touchback_spot": self.direct_end_zone_touchback_spot,
            "landing_zone_touchback_spot": self.landing_zone_touchback_spot,
            "short_of_landing_zone_spot": self.short_of_landing_zone_spot,
            "out_of_bounds_spot": self.out_of_bounds_spot,
            "onside_eligibility": self.onside_eligibility,
            "touchback_from_50_spot": self.touchback_from_50_spot,
        }


def default_kickoff_config(year: int) -> KickoffConfig:
    """Return the NFL kickoff rules in effect for a season."""
    if year >= 2026:
        return KickoffConfig(
            dynamic=True,
            direct_end_zone_touchback_spot=35,
            landing_zone_touchback_spot=20,
            short_of_landing_zone_spot=40,
            out_of_bounds_spot=40,
            onside_eligibility="any",
            touchback_from_50_spot=20,
        )
    if year >= 2025:
        return KickoffConfig(
            dynamic=True,
            direct_end_zone_touchback_spot=35,
            landing_zone_touchback_spot=20,
            short_of_landing_zone_spot=40,
            out_of_bounds_spot=40,
            onside_eligibility="trailing",
        )
    if year >= 2024:
        return KickoffConfig(
            dynamic=True,
            direct_end_zone_touchback_spot=30,
            landing_zone_touchback_spot=20,
            short_of_landing_zone_spot=40,
            out_of_bounds_spot=40,
            onside_eligibility="q4_trailing",
        )
    return KickoffConfig()


@dataclass
class SeasonRules:
    """Complete season rules configuration."""
    season: int
    two_point_conversion: bool
    overtime: OvertimeConfig
    ai_behavior: AIBehavior = field(default_factory=AIBehavior)
    kickoff: KickoffConfig = field(default_factory=KickoffConfig)
    out_of_bounds_stops_clock: bool | None = None

    def out_of_bounds_clock_stops_all_game(self) -> bool:
        """Return whether an OOB play stops the clock in every period.

        Before the 1990 season, out-of-bounds plays stopped the game clock
        throughout the game. A season may override that derived default.
        """
        if self.out_of_bounds_stops_clock is not None:
            return self.out_of_bounds_stops_clock
        return self.season < 1990

    def scores_needed(self, deficit: int) -> int:
        """Return the minimum scoring possessions needed to erase a deficit."""
        if deficit <= 0:
            return 0
        points_per_score = 8 if self.two_point_conversion else 7
        return (deficit + points_per_score - 1) // points_per_score
    def missed_field_goal_position(self, scrimmage_position: int, kick_position: int) -> int:
        """Return the new offense's spot for an unreturned, unblocked miss.

        Args:
            scrimmage_position: Line of scrimmage from the kicker's goal line.
            kick_position: Spot of the kick from the kicker's goal line.

        Returns:
            Yards from the receiving team's goal line, with a twenty-yard floor.
        """
        if self.season < 1974:
            return 20
        spot = kick_position if self.season >= 1994 else scrimmage_position
        return max(20, 100 - max(1, spot))
    def to_dict(self) -> dict[str, Any]:
        """Convert to dictionary for API consumption."""
        return {
            "season": self.season,
            "two_point_conversion": self.two_point_conversion,
            "out_of_bounds_stops_clock": self.out_of_bounds_clock_stops_all_game(),
            "overtime": {
                "enabled": self.overtime.enabled,
                "format": self.overtime.format,
                "period_length_minutes": self.overtime.period_length_minutes,
                "format_playoff": self.overtime.format_playoff,
                "period_length_minutes_playoff": self.overtime.period_length_minutes_playoff,
                "timeouts_regular": self.overtime.timeouts_regular,
                "timeouts_playoff": self.overtime.timeouts_playoff,
                "max_periods_regular": self.overtime.max_periods_regular,
                "max_periods_playoff": self.overtime.max_periods_playoff,
                "can_end_in_tie_regular": self.overtime.can_end_in_tie_regular,
                "can_end_in_tie_playoff": self.overtime.can_end_in_tie_playoff,
                "coin_toss_winner_receives": self.overtime.coin_toss_winner_receives,
            },
            "kickoff": self.kickoff.to_dict(),
            "ai_behavior": {
                "two_minute_drill": {
                    "q2_hurry_when_trailing_by": self.ai_behavior.two_minute_drill.q2_hurry_when_trailing_by,
                    "q4_any_deficit_minutes": self.ai_behavior.two_minute_drill.q4_any_deficit_minutes,
                    "q4_deficit_9_minutes": self.ai_behavior.two_minute_drill.q4_deficit_9_minutes,
                    "q4_deficit_4_minutes": self.ai_behavior.two_minute_drill.q4_deficit_4_minutes,
                    "q4_always_minutes": self.ai_behavior.two_minute_drill.q4_always_minutes,
                    "skip_when_leading_by": self.ai_behavior.two_minute_drill.skip_when_leading_by,
                },
                "hurry_up": {
                    "q4_deficit_9_minutes": self.ai_behavior.hurry_up.q4_deficit_9_minutes,
                    "q4_deficit_4_minutes": self.ai_behavior.hurry_up.q4_deficit_4_minutes,
                    "q4_any_minutes": self.ai_behavior.hurry_up.q4_any_minutes,
                },
                "clock_killing": {
                    "q4_any_lead_minutes": self.ai_behavior.clock_killing.q4_any_lead_minutes,
                    "q4_big_lead_minutes": self.ai_behavior.clock_killing.q4_big_lead_minutes,
                    "clock_run_on_any_lead": self.ai_behavior.clock_killing.clock_run_on_any_lead,
                },
                "strategic": {
                    "spike_ball_chance": self.ai_behavior.strategic.spike_ball_chance,
                    "oob_designation_aggression": self.ai_behavior.strategic.oob_designation_aggression,
                    "fourth_down_aggression": self.ai_behavior.strategic.fourth_down_aggression,
                },
            },
        }


def legacy_overtime_config(overtime: OvertimeConfig) -> OvertimeConfig:
    """Return pre-#295 overtime semantics for a legacy save or checkpoint.

    Before #295, season files had no separate playoff format, period length,
    or timeout allotment. In particular, 2025-2026 games used modified sudden
    death and a 10-minute playoff period, and every overtime period began with
    three timeouts. Keep accepted legacy sessions on those rules instead of
    silently resuming them under the new both-possession format.
    """
    return replace(
        overtime,
        format=(
            "modified_sudden_death"
            if overtime.format == "both_possession"
            else overtime.format
        ),
        format_playoff=None,
        period_length_minutes_playoff=None,
        timeouts_regular=3,
        timeouts_playoff=3,
    )


def _era_ai_behavior(year: int) -> AIBehavior:
    """
    Return era-appropriate default AI behavior for a given year.

    CPU AI pace-of-play and strategic decisions are calibrated to match
    the norms of each football era. These defaults are used when no
    ai_behavior.yaml file exists in the season directory.
    """
    if year < 1985:
        profile = "conservative"
    elif year < 2000:
        profile = "moderate"
    elif year < 2012:
        profile = "aggressive"
    else:
        profile = "very_aggressive"

    if profile == "conservative":
        return AIBehavior(
            two_minute_drill=TwoMinuteDrill(
                q2_hurry_when_trailing_by=7,
                q4_any_deficit_minutes=2.0,
                q4_deficit_9_minutes=3.0,
                q4_deficit_4_minutes=2.0,
                q4_always_minutes=2.0,
                skip_when_leading_by=14,
            ),
            hurry_up=HurryUp(
                q4_deficit_9_minutes=3.0,
                q4_deficit_4_minutes=2.0,
                q4_any_minutes=2.0,
            ),
            clock_killing=ClockKilling(
                q4_any_lead_minutes=3.0,
                q4_big_lead_minutes=2.0,
                clock_run_on_any_lead=False,
            ),
            strategic=AIStrategic(
                spike_ball_chance=0.10,
                oob_designation_aggression=0.2,
                fourth_down_aggression=0.3,
            ),
        )
    elif profile == "moderate":
        return AIBehavior(
            two_minute_drill=TwoMinuteDrill(
                q2_hurry_when_trailing_by=7,
                q4_any_deficit_minutes=2.0,
                q4_deficit_9_minutes=3.0,
                q4_deficit_4_minutes=2.0,
                q4_always_minutes=2.0,
                skip_when_leading_by=14,
            ),
            hurry_up=HurryUp(
                q4_deficit_9_minutes=4.0,
                q4_deficit_4_minutes=3.0,
                q4_any_minutes=2.0,
            ),
            clock_killing=ClockKilling(
                q4_any_lead_minutes=3.0,
                q4_big_lead_minutes=2.0,
                clock_run_on_any_lead=False,
            ),
            strategic=AIStrategic(
                spike_ball_chance=0.15,
                oob_designation_aggression=0.3,
                fourth_down_aggression=0.4,
            ),
        )
    elif profile == "aggressive":
        return AIBehavior(
            two_minute_drill=TwoMinuteDrill(
                q2_hurry_when_trailing_by=7,
                q4_any_deficit_minutes=2.0,
                q4_deficit_9_minutes=4.0,
                q4_deficit_4_minutes=3.0,
                q4_always_minutes=2.0,
                skip_when_leading_by=14,
            ),
            hurry_up=HurryUp(
                q4_deficit_9_minutes=5.0,
                q4_deficit_4_minutes=4.0,
                q4_any_minutes=3.0,
            ),
            clock_killing=ClockKilling(
                q4_any_lead_minutes=4.0,
                q4_big_lead_minutes=2.0,
                clock_run_on_any_lead=True,
            ),
            strategic=AIStrategic(
                spike_ball_chance=0.20,
                oob_designation_aggression=0.5,
                fourth_down_aggression=0.6,
            ),
        )
    else:
        return AIBehavior(
            two_minute_drill=TwoMinuteDrill(
                q2_hurry_when_trailing_by=7,
                q4_any_deficit_minutes=2.0,
                q4_deficit_9_minutes=4.0,
                q4_deficit_4_minutes=3.0,
                q4_always_minutes=3.0,
                skip_when_leading_by=14,
            ),
            hurry_up=HurryUp(
                q4_deficit_9_minutes=5.0,
                q4_deficit_4_minutes=4.0,
                q4_any_minutes=3.0,
            ),
            clock_killing=ClockKilling(
                q4_any_lead_minutes=4.0,
                q4_big_lead_minutes=3.0,
                clock_run_on_any_lead=True,
            ),
            strategic=AIStrategic(
                spike_ball_chance=0.25,
                oob_designation_aggression=0.6,
                fourth_down_aggression=0.7,
            ),
        )


def load_ai_behavior(season_dir: Path, year: int) -> AIBehavior:
    """
    Load AI behavior settings from an optional ai_behavior.yaml file.

    If the file does not exist, era-appropriate defaults are returned.
    Partial files are merged with defaults.

    Args:
        season_dir: Path to the season directory (e.g., seasons/1983)
        year: The season year

    Returns:
        AIBehavior loaded from YAML or era defaults
    """
    season_dir = Path(season_dir)
    yaml_path = season_dir / "ai_behavior.yaml"

    if not yaml_path.exists():
        return _era_ai_behavior(year)

    with open(yaml_path, "r", encoding="utf-8") as f:
        data = yaml.safe_load(f)

    if not data:
        return _era_ai_behavior(year)

    tmd = TwoMinuteDrill(
        q2_hurry_when_trailing_by=int(data.get("two_minute_drill", {}).get(
            "q2_hurry_when_trailing_by", 7)),
        q4_any_deficit_minutes=float(data.get("two_minute_drill", {}).get(
            "q4_any_deficit_minutes", 2.0)),
        q4_deficit_9_minutes=float(data.get("two_minute_drill", {}).get(
            "q4_deficit_9_minutes", 3.0)),
        q4_deficit_4_minutes=float(data.get("two_minute_drill", {}).get(
            "q4_deficit_4_minutes", 2.0)),
        q4_always_minutes=float(data.get("two_minute_drill", {}).get(
            "q4_always_minutes", 2.0)),
        skip_when_leading_by=int(data.get("two_minute_drill", {}).get(
            "skip_when_leading_by", 14)),
    )

    hur = HurryUp(
        q4_deficit_9_minutes=float(data.get("hurry_up", {}).get(
            "q4_deficit_9_minutes", 3.0)),
        q4_deficit_4_minutes=float(data.get("hurry_up", {}).get(
            "q4_deficit_4_minutes", 2.0)),
        q4_any_minutes=float(data.get("hurry_up", {}).get(
            "q4_any_minutes", 2.0)),
    )

    clk = ClockKilling(
        q4_any_lead_minutes=float(data.get("clock_killing", {}).get(
            "q4_any_lead_minutes", 3.0)),
        q4_big_lead_minutes=float(data.get("clock_killing", {}).get(
            "q4_big_lead_minutes", 2.0)),
        clock_run_on_any_lead=bool(data.get("clock_killing", {}).get(
            "clock_run_on_any_lead", False)),
    )

    stg = AIStrategic(
        spike_ball_chance=float(data.get("strategic", {}).get(
            "spike_ball_chance", 0.10)),
        oob_designation_aggression=float(data.get("strategic", {}).get(
            "oob_designation_aggression", 0.2)),
        fourth_down_aggression=float(data.get("strategic", {}).get(
            "fourth_down_aggression", 0.5)),
    )

    return AIBehavior(
        two_minute_drill=tmd,
        hurry_up=hur,
        clock_killing=clk,
        strategic=stg,
    )


def load_season_rules(season_dir: Path) -> SeasonRules:
    """
    Load season rules from YAML file.

    Expects a file named {season_dir}/{year}.yaml. The directory may be the
    year itself or a named chart-set variant such as ``1983-gen``.

    Args:
        season_dir: Path to the season directory (e.g., seasons/1972)

    Returns:
        SeasonRules loaded from the YAML file

    Raises:
        FileNotFoundError: If the season rules YAML file does not exist.
        ValueError: If the YAML is malformed or missing required fields.
    """
    season_dir = Path(season_dir)
    year_str = season_dir.name
    base_year, separator, variant = year_str.partition("-")

    if not base_year.isdigit() or (separator and not variant):
        raise ValueError(
            f"Season directory name must begin with a year, got: {year_str}"
        )
    year = int(base_year)

    yaml_path = season_dir / f"{year}.yaml"

    if not yaml_path.exists():
        raise FileNotFoundError(
            f"Season rules file not found: {yaml_path}\n"
            f"Create it with: python -m paydirt --scaffold-season {year}"
        )

    with open(yaml_path, "r", encoding="utf-8") as f:
        data = yaml.safe_load(f)

    if not data:
        raise ValueError(f"Season rules file is empty: {yaml_path}")

    return _parse_season_rules(data, year, yaml_path, season_dir)


def _parse_kickoff_config(
    data: Any, year: int, yaml_path: Path
) -> KickoffConfig:
    """Parse optional kickoff settings, defaulting to the season's NFL rules."""
    base = default_kickoff_config(year)
    if data is None:
        return base
    if not isinstance(data, dict):
        raise ValueError(  # noqa: TRY004 - malformed YAML is reported as a rules error
            f"Invalid 'kickoff' section in {yaml_path}: expected a mapping"
        )

    valid_onside = ("legacy", "q4_trailing", "trailing", "any")
    onside_eligibility = data.get("onside_eligibility", base.onside_eligibility)
    if onside_eligibility not in valid_onside:
        raise ValueError(
            f"Invalid kickoff onside_eligibility '{onside_eligibility}' in {yaml_path}. "
            f"Must be one of: {', '.join(valid_onside)}"
        )

    dynamic = data.get("dynamic", base.dynamic)
    if not isinstance(dynamic, bool):
        raise ValueError(  # noqa: TRY004 - malformed YAML is reported as a rules error
            f"Invalid 'kickoff.dynamic' in {yaml_path}: expected true or false"
        )

    def read_int(name: str, default: int | None, *, allow_none: bool = False) -> int | None:
        if name not in data:
            return default
        value = data[name]
        if value is None and allow_none:
            return None
        if isinstance(value, bool) or not isinstance(value, int):
            raise ValueError(  # noqa: TRY004 - malformed YAML is reported as a rules error
                f"Invalid 'kickoff.{name}' in {yaml_path}: expected an integer"
            )
        if not 0 <= value <= 100:
            raise ValueError(
                f"Invalid 'kickoff.{name}' in {yaml_path}: expected 0..100"
            )
        return value

    kickoff_spot = read_int(
        "kickoff_spot",
        read_int("spot", base.kickoff_spot),
    )
    return KickoffConfig(
        kickoff_spot=kickoff_spot or 0,
        dynamic=dynamic,
        landing_zone_start=read_int("landing_zone_start", base.landing_zone_start),
        direct_end_zone_touchback_spot=read_int(
            "direct_end_zone_touchback_spot", base.direct_end_zone_touchback_spot
        ),
        landing_zone_touchback_spot=read_int(
            "landing_zone_touchback_spot", base.landing_zone_touchback_spot
        ),
        short_of_landing_zone_spot=read_int(
            "short_of_landing_zone_spot", base.short_of_landing_zone_spot
        ),
        out_of_bounds_spot=read_int("out_of_bounds_spot", base.out_of_bounds_spot),
        onside_eligibility=onside_eligibility,
        touchback_from_50_spot=read_int(
            "touchback_from_50_spot", base.touchback_from_50_spot, allow_none=True
        ),
    )


def parse_kickoff_snapshot(data: Any, year: int) -> KickoffConfig:
    """Validate a saved kickoff snapshot for checkpoint restore.

    A checkpoint written before the kickoff snapshot existed restores the
    legacy kickoff configuration rather than inheriting the current season's
    rules.
    """
    if data is None:
        return KickoffConfig()
    if not isinstance(data, dict):
        raise ValueError(  # noqa: TRY004 - checkpoint validation reports data errors
            "Invalid kickoff rules in checkpoint"
        )
    if set(data) != set(KickoffConfig.__dataclass_fields__):
        raise ValueError("Invalid kickoff rules in checkpoint")
    return _parse_kickoff_config(data, int(year), Path(f"{year}.yaml"))


def _parse_season_rules(
    data: dict[str, Any], year: int, yaml_path: Path, season_dir: Path
) -> SeasonRules:
    """Parse season rules from loaded YAML data."""
    # Validate season field
    yaml_season = data.get("season")
    if yaml_season is not None and yaml_season != year:
        raise ValueError(
            f"Season mismatch in {yaml_path}: directory is {year}, "
            f"but YAML declares season {yaml_season}"
        )

    # Parse two_point_conversion
    if "two_point_conversion" not in data:
        raise ValueError(
            f"Missing required field 'two_point_conversion' in {yaml_path}"
        )
    two_point = bool(data["two_point_conversion"])

    # Parse overtime section
    ot_data = data.get("overtime")
    if not ot_data:
        raise ValueError(
            f"Missing required section 'overtime' in {yaml_path}"
        )

    required_ot_fields = [
        "enabled", "format", "period_length_minutes",
        "max_periods_regular", "max_periods_playoff",
        "can_end_in_tie_regular", "can_end_in_tie_playoff",
        "coin_toss_winner_receives",
    ]
    for f in required_ot_fields:
        if f not in ot_data:
            raise ValueError(
                f"Missing required field 'overtime.{f}' in {yaml_path}"
            )

    valid_ot_formats = ("sudden_death", "modified_sudden_death", "both_possession")
    ot_format = ot_data["format"]
    if ot_format not in valid_ot_formats:
        raise ValueError(
            f"Invalid overtime format '{ot_format}' in {yaml_path}. "
            f"Must be one of: {', '.join(valid_ot_formats)}"
        )

    ot_format_playoff = ot_data.get("format_playoff")
    if ot_format_playoff is not None and ot_format_playoff not in valid_ot_formats:
        raise ValueError(
            f"Invalid overtime playoff format '{ot_format_playoff}' in {yaml_path}. "
            f"Must be one of: {', '.join(valid_ot_formats)}"
        )

    era_overtime = get_overtime_rules(year)
    if ot_format_playoff is None:
        ot_format_playoff = "both_possession" if year >= 2022 else ot_format
    ot_period_playoff = ot_data.get("period_length_minutes_playoff")
    if ot_period_playoff is None:
        ot_period_playoff = era_overtime.get_period_length_minutes(True)
    ot_timeouts_regular = ot_data.get("timeouts_regular")
    if ot_timeouts_regular is None:
        ot_timeouts_regular = era_overtime.get_timeouts(False)
    ot_timeouts_playoff = ot_data.get("timeouts_playoff")
    if ot_timeouts_playoff is None:
        ot_timeouts_playoff = era_overtime.get_timeouts(True)

    overtime = OvertimeConfig(
        enabled=bool(ot_data["enabled"]),
        format=ot_format,
        period_length_minutes=float(ot_data["period_length_minutes"]),
        max_periods_regular=int(ot_data["max_periods_regular"]),
        max_periods_playoff=int(ot_data["max_periods_playoff"]),
        can_end_in_tie_regular=bool(ot_data["can_end_in_tie_regular"]),
        can_end_in_tie_playoff=bool(ot_data["can_end_in_tie_playoff"]),
        coin_toss_winner_receives=bool(ot_data["coin_toss_winner_receives"]),
        format_playoff=ot_format_playoff,
        period_length_minutes_playoff=(
            float(ot_period_playoff) if ot_period_playoff is not None else None
        ),
        timeouts_regular=int(ot_timeouts_regular),
        timeouts_playoff=int(ot_timeouts_playoff),
    )

    out_of_bounds_stops_clock = data.get("out_of_bounds_stops_clock")
    if (out_of_bounds_stops_clock is not None
            and not isinstance(out_of_bounds_stops_clock, bool)):
        raise ValueError(
            f"Invalid 'out_of_bounds_stops_clock' in {yaml_path}: "
            "expected true, false, or null"
        )

    kickoff = _parse_kickoff_config(data.get("kickoff"), year, yaml_path)

    return SeasonRules(
        season=year,
        two_point_conversion=two_point,
        overtime=overtime,
        ai_behavior=load_ai_behavior(season_dir, year),
        kickoff=kickoff,
        out_of_bounds_stops_clock=out_of_bounds_stops_clock,
    )


def season_rules_to_overtime_rules(rules: SeasonRules) -> OvertimeRules:
    """
    Convert SeasonRules.overtime to an OvertimeRules instance.

    This provides compatibility with existing code that uses OvertimeRules.

    Args:
        rules: SeasonRules to convert

    Returns:
        OvertimeRules instance matching the season configuration
    """
    formats = {
        "sudden_death": OvertimeFormat.SUDDEN_DEATH,
        "modified_sudden_death": OvertimeFormat.MODIFIED_SUDDEN_DEATH,
        "both_possession": OvertimeFormat.BOTH_POSSESSION,
    }
    fmt = formats[rules.overtime.format]
    fmt_playoff = (
        formats[rules.overtime.format_playoff]
        if rules.overtime.format_playoff is not None
        else None
    )

    return OvertimeRules(
        format=fmt,
        period_length_minutes=rules.overtime.period_length_minutes,
        format_playoff=fmt_playoff,
        period_length_minutes_playoff=rules.overtime.period_length_minutes_playoff,
        timeouts_regular=rules.overtime.timeouts_regular,
        timeouts_playoff=rules.overtime.timeouts_playoff,
        max_periods_regular=rules.overtime.max_periods_regular,
        max_periods_playoff=rules.overtime.max_periods_playoff,
        can_end_in_tie_regular=rules.overtime.can_end_in_tie_regular,
        can_end_in_tie_playoff=rules.overtime.can_end_in_tie_playoff,
        coin_toss_winner_receives=rules.overtime.coin_toss_winner_receives,
    )


def scaffold_season_rules(year: int) -> str:
    """
    Generate default YAML content for a given season year.

    Defaults are based on known NFL rule changes:
    - Two-point conversion introduced in 1994
    - Modified sudden death introduced in 2010
    - Overtime period reduced to 10 minutes in 2017
    - Playoffs guarantee both teams a possession from 2022
    - Regular season and postseason both guarantee possession from 2025

    CPU AI behavior defaults are handled by a separate ai_behavior.yaml
    file (optional) in the season directory. Era-appropriate defaults are
    used if the file is absent. See the ai_behavior.yaml schema in the
    paydirt source for documentation.

    Args:
        year: The season year (e.g., 1972, 2026)

    Returns:
        YAML string with default rules for that year
    """
    two_point = year >= 1994
    out_of_bounds_stops_clock = year < 1990
    if year >= 2025:
        ot_format = "both_possession"
    elif year >= 2010:
        ot_format = "modified_sudden_death"
    else:
        ot_format = "sudden_death"
    ot_format_playoff = (
        "both_possession"
        if year >= 2022
        else ("modified_sudden_death" if year >= 2010 else "sudden_death")
    )
    period_length = 10.0 if year >= 2017 else 15.0
    period_length_playoff = 15.0
    timeouts_regular = 2 if year >= 2025 else 3
    timeouts_playoff = 3
    kickoff = default_kickoff_config(year)
    touchback_from_50 = (
        "null" if kickoff.touchback_from_50_spot is None
        else str(kickoff.touchback_from_50_spot)
    )

    return f"""season: {year}
two_point_conversion: {"true" if two_point else "false"}
out_of_bounds_stops_clock: {"true" if out_of_bounds_stops_clock else "false"}
overtime:
  enabled: true
  format: {ot_format}
  format_playoff: {ot_format_playoff}
  period_length_minutes: {period_length}
  period_length_minutes_playoff: {period_length_playoff}
  timeouts_regular: {timeouts_regular}
  timeouts_playoff: {timeouts_playoff}
  max_periods_regular: 1
  max_periods_playoff: 0
  can_end_in_tie_regular: true
  can_end_in_tie_playoff: false
  coin_toss_winner_receives: true
kickoff:
  kickoff_spot: {kickoff.kickoff_spot}
  dynamic: {"true" if kickoff.dynamic else "false"}
  landing_zone_start: {kickoff.landing_zone_start}
  direct_end_zone_touchback_spot: {kickoff.direct_end_zone_touchback_spot}
  landing_zone_touchback_spot: {kickoff.landing_zone_touchback_spot}
  short_of_landing_zone_spot: {kickoff.short_of_landing_zone_spot}
  out_of_bounds_spot: {kickoff.out_of_bounds_spot}
  onside_eligibility: {kickoff.onside_eligibility}
  touchback_from_50_spot: {touchback_from_50}

# NOTE: CPU AI behavior can be configured in seasons/{year}/ai_behavior.yaml
# See paydirt/season_rules.py for the schema.
# Era-appropriate defaults are used if ai_behavior.yaml is absent.
"""
