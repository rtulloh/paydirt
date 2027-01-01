"""
Game state dataclasses for the Paydirt game engine.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Optional

from .chart_loader import TeamChart
from .play_events import PlayTransaction
from .play_resolver import DefenseType, PenaltyChoice, PlayResult, PlayType
from .utils import format_field_position_with_team


@dataclass
class ScoringPlay:
    """Record of a scoring play."""
    quarter: int
    time_remaining: float
    team: str  # Team short name
    is_home_team: bool  # True if home team scored, False if away team
    play_type: str  # "TD", "FG", "PAT", "2PT", "Safety", "Def TD", "Def 2PT"
    description: str
    points: int
    # The resolved try: kind is "PAT" or "2PT", result is "good" or "no good".
    # A failed try scores nothing, so it never becomes its own scoring play; the
    # summary reads these instead.
    try_result: str = ""
    try_kind: str = ""


@dataclass
class TeamStats:
    """Game statistics for a team."""
    first_downs: int = 0
    total_yards: int = 0
    rushing_yards: int = 0
    passing_yards: int = 0  # Gross passing; sacks are recorded separately.
    turnovers: int = 0
    penalties: int = 0
    penalty_yards: int = 0
    sacks: int = 0
    sack_yards: int = 0
    interceptions_thrown: int = 0
    fumbles_lost: int = 0

    # Not a dataclass field: save_game persists this only for incomplete legacy
    # records, without changing the statistics/API schema.
    _turnover_breakdown_complete = True
    # Not a dataclass field: legacy replays may not carry box-score stats at all.
    _box_score_recorded = True
    # Optional checkpoint/CLI metadata: absent legacy kicking coverage is unknown.
    _field_goal_stats = None
    _offensive_attempt_stats = None
    _extended_team_stats = None
    @property
    def net_passing_yards(self) -> int:
        """Return team passing yardage after sack losses, without altering saves."""
        return self.passing_yards - self.sack_yards


def team_stats_to_dict(stats: TeamStats | None) -> dict[str, int | None] | None:
    """Serialize engine team statistics for box-score display.

    Args:
        stats: Team statistics owned by the engine state, or ``None`` when absent.

    Returns:
        A box-score mapping, or ``None`` when the stats were never recorded
        (such as a legacy replay without complete box-score data). Legacy
        records without a complete turnover breakdown report the unknown
        interception and fumble components as ``None`` instead of inventing
        zeroes.
    """
    if stats is None or not getattr(stats, "_box_score_recorded", True):
        return None
    box: dict[str, int | None] = asdict(stats)
    if not getattr(stats, "_turnover_breakdown_complete", True):
        box["interceptions_thrown"] = None
        box["fumbles_lost"] = None
    box["net_passing_yards"] = stats.net_passing_yards
    return box


@dataclass
class GameState:
    """Current state of the game."""
    home_chart: TeamChart
    away_chart: TeamChart
    home_score: int = 0
    away_score: int = 0
    quarter: int = 1
    time_remaining: float = 15.0  # minutes in quarter
    is_home_possession: bool = False  # Away receives opening kickoff
    ball_position: int = 20  # Yard line (0=own goal, 100=opponent's goal)
    down: int = 1
    yards_to_go: int = 10
    game_over: bool = False
    home_stats: TeamStats = field(default_factory=TeamStats)
    away_stats: TeamStats = field(default_factory=TeamStats)
    # Timeouts: 3 per half for each team
    home_timeouts: int = 3
    away_timeouts: int = 3
    # 2-minute warning tracking
    two_minute_warning_called: bool = False
    # Scoring log
    scoring_plays: list = field(default_factory=list)
    # Overtime tracking
    is_overtime: bool = False
    ot_period: int = 0  # Current OT period (1, 2, etc.)
    ot_first_possession_complete: bool = False
    ot_first_possession_scored: bool = False
    ot_first_possession_was_td: bool = False
    ot_first_possession_team_home: bool | None = None
    ot_second_possession_started: bool = False
    ot_second_possession_complete: bool = False
    ot_coin_toss_winner_is_home: bool | None = False  # Who won the OT coin toss
    ot_initial_coin_toss_winner_is_home: bool | None = None
    ot_initial_toss_winner_deferred: bool = False
    # None when the current period's opening possession is resolved; otherwise
    # "toss" for a new coin toss or "choice" for a later-period choice.
    ot_decision_type: str | None = None
    ot_choice_team_home: bool | None = None
    # False while the toss winner is known but the receiving side is not yet chosen.
    ot_coin_toss_resolved: bool = True
    # The team that receives this overtime period's opening kick, once chosen.
    ot_receiving_home: bool | None = None
    is_playoff: bool = False  # Is this a playoff game?
    # Which team kicked off to open the game (None until the opening kick).
    # The other team kicks off to start the second half.
    opening_kicking_home: bool | None = None
    # Untimed down tracking (defensive penalty at 0:00)
    untimed_down_pending: bool = False  # True if an untimed down must be played
    # Pending penalty to apply to next kickoff (e.g., when TD scored on return with penalty)
    pending_kickoff_penalty_yards: int = 0
    pending_kickoff_penalty_is_offense: bool = False  # True = offense committed penalty, False = defense

    @property
    def possession_team(self) -> TeamChart:
        return self.home_chart if self.is_home_possession else self.away_chart

    @property
    def defense_team(self) -> TeamChart:
        return self.away_chart if self.is_home_possession else self.home_chart

    @property
    def offense_stats(self) -> TeamStats:
        return self.home_stats if self.is_home_possession else self.away_stats

    @property
    def defense_stats(self) -> TeamStats:
        return self.away_stats if self.is_home_possession else self.home_stats

    def field_position_str(self) -> str:
        """Get human-readable field position with correct team context."""
        off_team = self.possession_team.peripheral.short_name
        def_team = self.defense_team.peripheral.short_name
        return format_field_position_with_team(self.ball_position, off_team, def_team)

    def switch_possession(self):
        """Switch possession between teams."""
        self.is_home_possession = not self.is_home_possession
        self.ball_position = 100 - self.ball_position
        self.down = 1
        self.yards_to_go = 10

    @property
    def offense_timeouts(self) -> int:
        """Get timeouts remaining for offense."""
        return self.home_timeouts if self.is_home_possession else self.away_timeouts

    @property
    def defense_timeouts(self) -> int:
        """Get timeouts remaining for defense."""
        return self.away_timeouts if self.is_home_possession else self.home_timeouts

    def use_timeout(self, is_home: bool) -> bool:
        """
        Use a timeout for the specified team.
        Returns True if timeout was available and used, False otherwise.
        """
        if is_home:
            if self.home_timeouts > 0:
                self.home_timeouts -= 1
                return True
        else:
            if self.away_timeouts > 0:
                self.away_timeouts -= 1
                return True
        return False

    def reset_timeouts_for_half(self):
        """Reset timeouts to 3 for each team at start of second half."""
        self.home_timeouts = 3
        self.away_timeouts = 3
        self.two_minute_warning_called = False

    def advance_ball(self, yards: int) -> bool:
        """
        Advance the ball. Returns True if first down achieved.
        """
        self.ball_position += yards

        # Clamp to valid range
        if self.ball_position > 100:
            self.ball_position = 100
        elif self.ball_position < 0:
            self.ball_position = 0

        # Check for touchdown first (ball at or past goal line)
        if self.ball_position >= 100:
            # Touchdown - don't update yards_to_go, it will be reset after score
            return True

        self.yards_to_go -= yards

        if self.yards_to_go <= 0:
            self.down = 1
            self.yards_to_go = min(10, 100 - self.ball_position)
            return True

        return False

    def next_down(self):
        """Advance to next down. Returns True if turnover on downs."""
        self.down += 1
        if self.down > 4:
            self.switch_possession()
            return True
        return False

@dataclass(frozen=True)
class PenaltySituation:
    """Engine-projected situation after resolving either pending choice."""

    ball_position: int
    down: int
    yards_to_go: int
    first_down: bool
    # Clock left when this projected situation would next be snapped. A pending
    # foul is not free: accepting the play or enforcing the foul consumes time.
    # These are coaching metadata, so equality still means the same spot/down.
    quarter: int = field(default=0, compare=False)
    time_remaining: float = field(default=0.0, compare=False)
    touchdown: bool = field(default=False, compare=False)
    turnover: bool = field(default=False, compare=False)
    game_over: bool = field(default=False, compare=False)
    untimed_down: bool = field(default=False, compare=False)


@dataclass(frozen=True)
class FieldGoalPenaltyProjection:
    """Engine-projected state after resolving a pending field-goal foul.

    Coaching metadata produced by a throwaway engine copy: nothing is recorded
    on the live game. It lets coaching compare the score, clock, possession and
    period effects of keeping a made kick against enforcing the foul.
    """

    home_score: int
    away_score: int
    ball_position: int
    down: int
    yards_to_go: int
    quarter: int
    time_remaining: float
    game_over: bool
    untimed_down: bool
    field_goal_made: bool

    def points_for(self, is_home: bool) -> int:
        """Score of the team the projection is evaluated for."""
        return self.home_score if is_home else self.away_score

    def points_against(self, is_home: bool) -> int:
        """Score of the projection's opponent."""
        return self.away_score if is_home else self.home_score


@dataclass(frozen=True)
class ClockTrace:
    """Observed engine clock charge, independent of a later play or period reset."""

    start_quarter: int
    start_seconds: float
    end_quarter: int
    end_seconds: float
    requested_seconds: float
    charged_seconds: float
    period_ended: bool
    note: str = ""

    @property
    def description(self) -> str:
        """Return display-ready evidence; clients must not reconstruct elapsed time."""
        def clock(quarter: int, seconds: float) -> str:
            minutes = int(seconds // 60)
            whole_seconds = int(seconds % 60)
            return f"Q{quarter} {minutes}:{whole_seconds:02d} ({seconds:.3f}s)"

        detail = "; period ended" if self.period_ended else ""
        if self.note:
            detail += f"; {self.note}"
        return (
            f"Clock: {clock(self.start_quarter, self.start_seconds)} -> "
            f"{clock(self.end_quarter, self.end_seconds)}; "
            f"requested {self.requested_seconds:.3f}s; charged {self.charged_seconds:.3f}s{detail}"
        )


@dataclass
class PendingFumbleFacts:
    """Completed recovery facts carried while an accept/penalty choice is pending.

    The recovery roll is consumed before the choice is presented, so the
    offended team compares a known football outcome against enforcement
    instead of guessing what a later die would say. ``random_state`` is the
    stream from just before the recovery roll, restored while the choice is
    pending and kept when the penalty is enforced; ``post_random_state`` is the
    stream after the resolved recovery and any return rolls, restored when the
    play is kept so those rolls are consumed exactly once.

    A recovery that chains into a return (rolls 17-19 and 37-39) resolves that
    advance during the preview too. Its resolved chain is carried on the
    retained ``PlayResult`` and replayed, so decline never rolls the return
    chart a second time.
    """

    recovery_roll: int
    offense_recovers: bool
    possession_home: bool
    ball_position: int
    down: int
    yards_to_go: int
    touchdown: bool
    safety: bool
    turnover_on_downs: bool
    home_score: int
    away_score: int
    preview: str
    # Offsetting fouls on a chained return nullify the play: the down replays.
    replay_down: bool = False
    random_state: tuple | None = field(default=None, repr=False, compare=False)
    post_random_state: tuple | None = field(default=None, repr=False, compare=False)


@dataclass
class PlayOutcome:
    """Complete outcome of a play for the game."""
    play_type: PlayType
    defense_type: DefenseType
    result: PlayResult
    yards_gained: int = 0
    turnover: bool = False
    touchdown: bool = False
    safety: bool = False
    first_down: bool = False
    field_goal_made: bool = False
    field_position_before: str = ""
    field_position_after: str = ""
    down_before: int = 1
    down_after: int = 1
    description: str = ""
    # Penalty choice information - when a penalty occurs, offended team gets a choice
    penalty_choice: PenaltyChoice | None = None
    # Whether this outcome requires a penalty decision from the user
    pending_penalty_decision: bool = False
    # Whether a penalty was accepted (vs play result)
    penalty_applied: bool = False
    # Embedded trace describes the enforced result and remains visible even
    # though a penalty was applied. Cancelled/replayed plays leave this false.
    retained_play_trace: bool = False
    # Transaction-based event chain (new architecture)
    transaction: PlayTransaction | None = None
    # Post-play modifiers applied
    spike_used: bool = False
    timeout_used: bool = False
    # Preserve the requested pace while a penalty choice is awaiting resolution.
    no_huddle: bool = False
    # Preserve called pace designations while a penalty choice is pending so a
    # kept play still charges its five-yard cost exactly once.
    out_of_bounds_designation: bool = False
    in_bounds_designation: bool = False
    # Engine-confirmed loss of possession because the offensive downs were exhausted.
    # Separate from interceptions/fumbles and their statistical turnover accounting.
    turnover_on_downs: bool = False
    # Estimate, for a pending penalty choice only, that accepting the play would
    # score. Nothing is recorded until the decision is applied; `touchdown` stays
    # False on pending outcomes so no consumer treats the projection as a score.
    projected_touchdown: bool = False
    # Engine-owned request context, retained only while a scrimmage foul is pending.
    spike_context: dict | None = field(default=None, repr=False, compare=False)
    defensive_timeout_context: dict | None = field(default=None, repr=False, compare=False)
    defensive_timeout_used: bool = False
    # Optional coaching observations, not a scored/applied play result.
    retained_play_situation: PenaltySituation | None = None
    penalty_situations: dict[int, PenaltySituation] = field(default_factory=dict)
    clock_trace: ClockTrace | None = None
    clock_stopped_for_penalty: bool = False
    # Own-end-zone interception caught before return dice. The intercepting team
    # chooses touchback or a return after the engine reports catch depth, score
    # and clock. Nothing is applied until the decision is resolved.
    pending_end_zone_interception_return_decision: bool = False
    int_catch_depth: int = 0
    int_catch_field_position: str = ""
    interception_return_situation: str = ""
    # Completed recovery facts for a retained fumble awaiting a penalty choice.
    pending_fumble_facts: PendingFumbleFacts | None = None
    int_return_team: str = ""
