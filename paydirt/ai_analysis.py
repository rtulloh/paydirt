"""
AI Analysis module for studying team charts and opponent tendencies.

This module provides utilities for analyzing offense and defense charts to identify
best plays for different situations. Offense averages/rates are dice-weighted and
conditional on included chart outcomes, excluding penalties, turnovers, and
breakaway results. They are not full engine-resolved play expectations.
"""
from __future__ import annotations

import math
import re
from collections import defaultdict
from dataclasses import dataclass, field
from enum import Enum
from typing import ClassVar, Optional

from paydirt.chart_loader import DefenseChart, OffenseChart, TeamChart

from .offense_strategy import situation_key
from .play_resolver import DefenseType, PlayType, chart_roll_weights, is_passing_play
from .team_tendencies import (
    DEFENSE_COACH_NOTES,
    OFFENSE_COACH_NOTES,
    OPPONENT_DEFENSE_NOTES,
    OPPONENT_OFFENSE_NOTES,
)
from .tendency_policy import (
    RUN_WEIGHT_SCALE,
    TendencyPolicy,
    observed_defense_weights,
    recommend_defense,
    situational_defense_default,
    situational_defense_weights,
)

_CHART_ROLL_WEIGHTS = chart_roll_weights()
_CHART_ROLL_WEIGHT_TOTAL = sum(_CHART_ROLL_WEIGHTS.values())

_OFFENSE_COLUMN_HISTORY_VALUES = {
    "Line Plunge": PlayType.LINE_PLUNGE.value,
    "Off Tackle": PlayType.OFF_TACKLE.value,
    "End Run": PlayType.END_RUN.value,
    "Draw": PlayType.DRAW.value,
    "Screen": PlayType.SCREEN.value,
    "Short": PlayType.SHORT_PASS.value,
    "Med": PlayType.MEDIUM_PASS.value,
    "Long": PlayType.LONG_PASS.value,
    "T/E S/L": PlayType.TE_SHORT_LONG.value,
}

@dataclass
class PlayOutcome:
    """A single play outcome result."""
    result: str
    yards: int
    is_positive: bool  # positive yardage
    is_first_down: bool  # results in first down
    is_negative: bool  # negative yardage
    is_zero: bool  # no gain
    is_black: bool  # incomplete pass
    is_fumble: bool
    is_interception: bool
    is_touchdown: bool
    is_penalty: bool
    is_breakaway: bool = False  # B - breakaway, requires second roll


@dataclass
class RollStats:
    """Statistics for a single die roll result."""
    result: str
    outcome: PlayOutcome


@dataclass
class PlayTypeStats:
    """Chart-row counts and conditional dice-weighted metrics for a play type."""
    play_type: str
    total_rolls: int = 0
    valid_rolls: int = 0  # excluding penalties and turnovers
    
    # Unweighted chart-row yardage sum; avg_yards is probability-weighted.
    total_yards: int = 0
    avg_yards: float = 0.0
    max_yards: int = 0
    min_yards: int = 0
    
    # Success metrics (valid plays only)
    positive_plays: int = 0  # positive yardage
    first_downs: int = 0
    zero_plays: int = 0
    negative_plays: int = 0
    
    # Conditional rates among included rows, not whole-play success odds.
    success_rate: float = 0.0  # Probability of positive yardage, as a percentage.
    first_down_rate: float = 0.0  # Reserved: no distance-specific conversion model.

    # Probability mass under the full dice distribution (0-1, not row counts).
    total_probability: float = 0.0  # Present chart rows, including exclusions.
    valid_probability: float = 0.0  # Present rows included in analysis.
    positive_probability: float = 0.0  # Included positive-gain rows.


@dataclass 
class SituationStats:
    """Statistics aggregated by down and distance."""
    down: int
    distance: int
    
    # Play type to stats mapping
    play_stats: dict[str, PlayTypeStats] = field(default_factory=dict)
    
    # Best play recommendations
    best_play_overall: str | None = None
    best_run_play: str | None = None
    best_pass_play: str | None = None
    
    def get_best_plays(self, count: int = 3) -> list[tuple[str, float]]:
        """Return top plays by success rate."""
        plays = [(pt, stats.success_rate) for pt, stats in self.play_stats.items()]
        plays.sort(key=lambda x: x[1], reverse=True)
        return plays[:count]


@dataclass(frozen=True)
class ChartTargetStats:
    """Conditional plain-yardage estimates, never full-engine conversion odds."""

    target_rate: float = 0.0
    positive_rate: float = 0.0
    avg_yards: float = 0.0
    coverage: float = 0.0


class OffenseAnalyzer:
    """Analyzes an offense chart to find best plays for situations."""
    
    # Map column names to play types
    PLAY_TYPE_MAP: ClassVar[dict[str, str]] = {
        'Line Plunge': 'run',
        'Off Tackle': 'run', 
        'End Run': 'run',
        'Draw': 'run',
        'Screen': 'pass',
        'Short': 'pass',
        'Med': 'pass',
        'Long': 'pass',
        'T/E S/L': 'pass',
        'B': 'breakaway',
        'QT': 'qb_trouble',
    }
    
    def __init__(self, offense_chart: OffenseChart):
        self.chart = offense_chart
        self._stats_cache: dict[str, PlayTypeStats] = {}
        self._target_cache: dict[tuple[str, int], ChartTargetStats] = {}
        
    def _parse_result(self, result: str) -> PlayOutcome:
        """Parse a result string into structured outcome."""
        result = result.strip()
        if not result:
            return PlayOutcome(
                result=result,
                yards=0,
                is_positive=False,
                is_first_down=False,
                is_negative=False,
                is_zero=True,
                is_black=False,
                is_fumble=False,
                is_interception=False,
                is_touchdown=False,
                is_penalty=False
            )
        
        result_upper = result.upper()
        
        # Check for penalty (OFF, DEF)
        if result_upper.startswith(('OFF ', 'DEF ')):
            return PlayOutcome(
                result=result,
                yards=0,
                is_positive=False,
                is_first_down=False,
                is_negative=False,
                is_zero=False,
                is_black=False,
                is_fumble=False,
                is_interception=False,
                is_touchdown=False,
                is_penalty=True
            )
        
        # Check for fumble
        if 'F' in result_upper and 'OF' not in result_upper:  # F, F + N, F - N
            return PlayOutcome(
                result=result,
                yards=0,
                is_positive=False,
                is_first_down=False,
                is_negative=False,
                is_zero=False,
                is_black=False,
                is_fumble=True,
                is_interception=False,
                is_touchdown=False,
                is_penalty=False
            )
        
        # Check for interception
        if 'INT' in result_upper:
            return PlayOutcome(
                result=result,
                yards=0,
                is_positive=False,
                is_first_down=False,
                is_negative=False,
                is_zero=False,
                is_black=False,
                is_fumble=False,
                is_interception=True,
                is_touchdown=False,
                is_penalty=False
            )
        
        # Check for BLACK/incomplete
        if result_upper == 'BLACK':
            return PlayOutcome(
                result=result,
                yards=0,
                is_positive=False,
                is_first_down=False,
                is_negative=False,
                is_zero=False,
                is_black=True,
                is_fumble=False,
                is_interception=False,
                is_touchdown=False,
                is_penalty=False
            )
        
        # Check for TD
        if result_upper == 'TD':
            return PlayOutcome(
                result=result,
                yards=100,  # TD = end of drive
                is_positive=True,
                is_first_down=True,
                is_negative=False,
                is_zero=False,
                is_black=False,
                is_fumble=False,
                is_interception=False,
                is_touchdown=True,
                is_penalty=False
            )
        
        # Check for TD in parentheses (defensive result)
        if result_upper == '(TD)':
            return PlayOutcome(
                result=result,
                yards=100,
                is_positive=True,
                is_first_down=True,
                is_negative=False,
                is_zero=False,
                is_black=False,
                is_fumble=False,
                is_interception=False,
                is_touchdown=True,
                is_penalty=False
            )
        
        # Try to parse as number
        # Handle parentheses (defensive modifier)
        parens_match = result_upper.strip('()')
        if parens_match.lstrip('-').isdigit():
            yards = int(parens_match)
            return PlayOutcome(
                result=result,
                yards=yards,
                is_positive=yards > 0,
                is_first_down=False,  # Can't determine first down from just dice roll
                is_negative=yards < 0,
                is_zero=yards == 0,
                is_black=False,
                is_fumble=False,
                is_interception=False,
                is_touchdown=False,
                is_penalty=False
            )
        
        # Try to parse regular number (possibly with asterisk)
        clean_result = result_upper.rstrip('*')
        if clean_result.lstrip('-').isdigit():
            yards = int(clean_result)
            return PlayOutcome(
                result=result,
                yards=yards,
                is_positive=yards > 0,
                is_first_down=False,
                is_negative=yards < 0,
                is_zero=yards == 0,
                is_black=False,
                is_fumble=False,
                is_interception=False,
                is_touchdown=False,
                is_penalty=False
            )
        
        # QT (quarterback trouble) - no yards specified
        if result_upper == 'QT':
            return PlayOutcome(
                result=result,
                yards=0,
                is_positive=False,
                is_first_down=False,
                is_negative=False,
                is_zero=True,
                is_black=False,
                is_fumble=False,
                is_interception=False,
                is_touchdown=False,
                is_penalty=False
            )
        
        # B (breakaway) - requires second roll, treat as intangible
        if result_upper == 'B':
            return PlayOutcome(
                result=result,
                yards=0,
                is_positive=False,
                is_first_down=False,
                is_negative=False,
                is_zero=False,
                is_black=False,
                is_fumble=False,
                is_interception=False,
                is_touchdown=False,
                is_penalty=False,
                is_breakaway=True
            )
        
        # Default - unknown result
        return PlayOutcome(
            result=result,
            yards=0,
            is_positive=False,
            is_first_down=False,
            is_negative=False,
            is_zero=True,
            is_black=False,
            is_fumble=False,
            is_interception=False,
            is_touchdown=False,
            is_penalty=False
        )
    
    def _is_valid_play(self, outcome: PlayOutcome) -> bool:
        """Check if a play outcome is valid (not penalty, fumble, interception, or breakaway)."""
        return not (outcome.is_penalty or outcome.is_fumble or outcome.is_interception or outcome.is_breakaway)
    
    def analyze_play_type(self, play_column: str) -> PlayTypeStats:
        """Weight included chart outcomes by dice odds; retain raw row counts."""
        if play_column in self._stats_cache:
            return self._stats_cache[play_column]
        
        # Get the dice roll results for this play type
        roll_results = getattr(self.chart, play_column.lower().replace(' ', '_').replace('/', '_'), {})
        if not roll_results:
            roll_results = self._get_chart_attribute(play_column)
        
        stats = PlayTypeStats(play_type=play_column)
        total_weight = valid_weight = positive_weight = weighted_yards = 0
        for dice_roll, result in roll_results.items():
            # Dice rolls in offense chart are 10-39
            if dice_roll < 10 or dice_roll > 39:
                continue
                
            weight = _CHART_ROLL_WEIGHTS[dice_roll]
            total_weight += weight
            stats.total_rolls += 1
            outcome = self._parse_result(result)
            
            if self._is_valid_play(outcome):
                valid_weight += weight
                weighted_yards += weight * outcome.yards
                stats.valid_rolls += 1
                stats.total_yards += outcome.yards
                stats.max_yards = max(stats.max_yards, outcome.yards)
                
                if stats.valid_rolls == 1:
                    stats.min_yards = outcome.yards
                else:
                    stats.min_yards = min(stats.min_yards, outcome.yards)
                
                if outcome.is_positive:
                    positive_weight += weight
                    stats.positive_plays += 1
                elif outcome.is_negative:
                    stats.negative_plays += 1
                else:
                    stats.zero_plays += 1
        
        stats.total_probability = total_weight / _CHART_ROLL_WEIGHT_TOTAL
        stats.valid_probability = valid_weight / _CHART_ROLL_WEIGHT_TOTAL
        stats.positive_probability = positive_weight / _CHART_ROLL_WEIGHT_TOTAL
        if valid_weight > 0:
            stats.avg_yards = weighted_yards / valid_weight
            stats.success_rate = positive_weight / valid_weight * 100
            # Leave first_down_rate unset: a positive gain is not a conversion.
        
        self._stats_cache[play_column] = stats
        return stats
    
    def _get_chart_attribute(self, play_column: str) -> dict:
        """Get chart attribute by play column name."""
        # Map play column names to chart attributes
        column_map = {
            'Line Plunge': 'line_plunge',
            'Off Tackle': 'off_tackle',
            'End Run': 'end_run',
            'Draw': 'draw',
            'Screen': 'screen',
            'Short': 'short_pass',
            'Med': 'medium_pass',
            'Long': 'long_pass',
            'T/E S/L': 'te_short_long',
            'B': 'breakaway',
            'QT': 'qb_time',
        }
        attr_name = column_map.get(play_column, play_column.lower().replace(' ', '_'))
        return getattr(self.chart, attr_name, {})
    
    def get_all_play_stats(self) -> dict[str, PlayTypeStats]:
        """Get statistics for all play types."""
        play_columns = [
            'Line Plunge', 'Off Tackle', 'End Run', 'Draw',
            'Screen', 'Short', 'Med', 'Long', 'T/E S/L', 'B', 'QT'
        ]
        
        result = {}
        for col in play_columns:
            stats = self.analyze_play_type(col)
            if stats.total_rolls > 0:
                result[col] = stats
        
        return result
    
    def get_target_stats(self, play_column: str, target_yards: int) -> ChartTargetStats:
        """Estimate a target using numeric cells only, with full-dice coverage.

        Symbolic results (including BLACK and parenthesized priority results)
        require defense/engine resolution and are deliberately not guessed here.
        Missing rows also reduce coverage. Existing Hard metrics stay unchanged.
        """
        key = (play_column, target_yards)
        if key not in self._target_cache:
            evaluated = reached = positive = weighted_yards = 0
            if self.PLAY_TYPE_MAP.get(play_column) in ("run", "pass"):
                for roll, result in self._get_chart_attribute(play_column).items():
                    if roll not in _CHART_ROLL_WEIGHTS:
                        continue
                    text = str(result).strip()
                    if not re.fullmatch(r"[+-]?[0-9]+", text):
                        continue
                    yards = int(text)
                    weight = _CHART_ROLL_WEIGHTS[roll]
                    evaluated += weight
                    reached += weight * (yards >= target_yards)
                    positive += weight * (yards > 0)
                    weighted_yards += weight * yards
            self._target_cache[key] = ChartTargetStats(
                target_rate=100 * reached / evaluated if evaluated else 0.0,
                positive_rate=100 * positive / evaluated if evaluated else 0.0,
                avg_yards=weighted_yards / evaluated if evaluated else 0.0,
                coverage=evaluated / _CHART_ROLL_WEIGHT_TOTAL,
            )
        return self._target_cache[key]

    def early_down_run_bias(self) -> float:
        """Return a coarse ±10-point mix adjustment, or zero without evidence.

        Average each category's known positive-gain probability mass equally
        across its callable plays, not its column count or conditional extremes.
        Both categories need at least half of their dice mass evaluable; a gap
        of five percentage points or less is treated as balanced.
        """
        scores = {}
        for category in ("run", "pass"):
            profiles = [self.get_target_stats(play, 1)
                        for play, kind in self.PLAY_TYPE_MAP.items() if kind == category]
            if sum(p.coverage for p in profiles) / len(profiles) < 0.5:
                return 0.0
            scores[category] = sum(p.positive_rate * p.coverage for p in profiles) / len(profiles)
        difference = scores["run"] - scores["pass"]
        if abs(difference) <= 5.0:
            return 0.0
        return 0.1 if difference > 0 else -0.1

    def get_best_play_for_downs(self, is_passing_down: bool, is_short_yardage: bool) -> str:
        """Get best play type for current down/distance situation."""
        all_stats = {name: stats for name, stats in self.get_all_play_stats().items()
                     if self.PLAY_TYPE_MAP.get(name) in ("run", "pass")}
        
        if not all_stats:
            return 'Off Tackle'  # Default
        
        # Categorize plays
        run_plays = {k: v for k, v in all_stats.items() 
                     if self.PLAY_TYPE_MAP.get(k) == 'run'}
        pass_plays = {k: v for k, v in all_stats.items() 
                      if self.PLAY_TYPE_MAP.get(k) == 'pass'}
        
        # Determine what we need
        if is_short_yardage:
            # Need positive yardage, prefer runs
            candidates = run_plays if run_plays else pass_plays
        elif is_passing_down:
            # Need big yards, prefer passes
            candidates = pass_plays if pass_plays else run_plays
        else:
            # Balanced - go with higher success rate
            candidates = all_stats
        
        # Find best by success rate
        best = max(candidates.items(), key=lambda x: x[1].success_rate)
        return best[0]
    
    def get_top_plays(self, count: int = 5) -> list[tuple[str, PlayTypeStats]]:
        """Get top plays sorted by success rate."""
        all_stats = self.get_all_play_stats()
        plays = list(all_stats.items())
        plays.sort(key=lambda x: x[1].success_rate, reverse=True)
        return plays[:count]


class DefenseAnalyzer:
    """Analyzes a defense chart to identify strengths and weaknesses."""
    
    def __init__(self, defense_chart: DefenseChart):
        self.chart = defense_chart
    
    def get_formation_stats(self, formation: str) -> dict[int, PlayTypeStats]:
        """Get statistics for a specific formation."""
        stats = {}
        
        for sub_row in range(1, 6):
            key = (formation, sub_row)
            if key in self.chart.modifiers:
                modifiers = self.chart.modifiers[key]
                # Analyze what each dice column tends to produce
                # This is complex - for now return modifier counts
                stats[sub_row] = modifiers
        
        return stats
    
    def identify_weak_spots(self) -> list[tuple[str, int]]:
        """Identify formations/sub-rows that favor offense (low/negative modifiers)."""
        weak_spots = []
        
        for (formation, sub_row), modifiers in self.chart.modifiers.items():
            total_modifier = 0
            valid_count = 0
            
            for mod in modifiers.values():
                if mod and mod.lstrip('(-').rstrip(')').isdigit():
                    total_modifier += int(mod.lstrip('(-').rstrip(')'))
                    valid_count += 1
            
            if valid_count > 0:
                avg = total_modifier / valid_count
                # Lower average = easier for offense
                weak_spots.append((formation, sub_row, avg))
        
        # Sort by average modifier (lowest first = weakest defense)
        weak_spots.sort(key=lambda x: x[2])
        return [(f, s) for f, s, _ in weak_spots]
    
    def identify_tough_spots(self) -> list[tuple[str, int]]:
        """Identify formations/sub-rows that favor defense."""
        weak = self.identify_weak_spots()
        all_spots = [(f, s) for f in 'ABCDEF' for s in range(1, 6)]
        
        tough = [s for s in all_spots if s not in weak]
        return tough


class TeamAnalyzer:
    """Complete team analyzer combining offense and defense."""
    
    def __init__(self, team_chart: TeamChart):
        self.team_chart = team_chart
        self.offense = OffenseAnalyzer(team_chart.offense)
        self.defense = DefenseAnalyzer(team_chart.defense)
    
    def get_offense_summary(self) -> dict:
        """Get summary of offense capabilities."""
        top_plays = self.offense.get_top_plays(5)
        
        return {
            'best_plays': [(p, s.success_rate, s.avg_yards) for p, s in top_plays],
            'total_play_types': len(self.offense.get_all_play_stats()),
        }
    
    def suggest_play(self, down: int, distance: int) -> dict:
        """Suggest best play for given situation."""
        is_passing_down = distance >= 7  # 3rd & 7+ or more
        is_short_yardage = distance <= 2
        
        best_play = self.offense.get_best_play_for_downs(is_passing_down, is_short_yardage)
        stats = self.offense.analyze_play_type(best_play)
        
        return {
            'recommended_play': best_play,
            'success_rate': stats.success_rate,
            'avg_yards': stats.avg_yards,
            'is_passing_down': is_passing_down,
            'is_short_yardage': is_short_yardage,
        }


def analyze_team(team_chart: TeamChart) -> TeamAnalyzer:
    """Create a team analyzer for the given team chart."""
    return TeamAnalyzer(team_chart)


# ============================================================
# PHASE 2: OPPONENT MODELING
# ============================================================


class PlayCategory(Enum):
    """Categories for play type classification."""
    RUN = "run"
    PASS = "pass"
    SPECIAL = "special"


class SituationType(Enum):
    """Situation categories for tendency tracking."""
    FIRST_DOWN = "first_down"  # 1st & any
    SECOND_SHORT = "second_short"  # 2nd & short (< 4)
    SECOND_MEDIUM = "second_medium"  # 2nd & medium (4-6)
    SECOND_LONG = "second_long"  # 2nd & 7+
    THIRD_SHORT = "third_short"  # 3rd & short (< 4)
    THIRD_MEDIUM = "third_medium"  # 3rd & medium (4-6)
    THIRD_LONG = "third_long"  # 3rd & 7+
    FOURTH_SHORT = "fourth_short"  # 4th & short
    FOURTH_LONG = "fourth_long"  # 4th & long


def get_situation_type(down: int, distance: int) -> SituationType:
    """Categorize a down/distance into a situation type."""
    if down == 1:
        return SituationType.FIRST_DOWN
    elif down == 2:
        if distance <= 3:
            return SituationType.SECOND_SHORT
        elif distance <= 6:
            return SituationType.SECOND_MEDIUM
        else:
            return SituationType.SECOND_LONG
    elif down == 3:
        if distance <= 3:
            return SituationType.THIRD_SHORT
        elif distance <= 6:
            return SituationType.THIRD_MEDIUM
        else:
            return SituationType.THIRD_LONG
    else:  # down 4
        if distance <= 3:
            return SituationType.FOURTH_SHORT
        else:
            return SituationType.FOURTH_LONG


_SITUATION_LABELS: dict[SituationType, str] = {
    SituationType.FIRST_DOWN: "first down",
    SituationType.SECOND_SHORT: "2nd & short",
    SituationType.SECOND_MEDIUM: "2nd & medium",
    SituationType.SECOND_LONG: "2nd & long",
    SituationType.THIRD_SHORT: "3rd & short",
    SituationType.THIRD_MEDIUM: "3rd & medium",
    SituationType.THIRD_LONG: "3rd & long",
    SituationType.FOURTH_SHORT: "4th & short",
    SituationType.FOURTH_LONG: "4th & long",
}


def categorize_play(play_type: str) -> PlayCategory:
    """Classify recognized calls exactly; kicks/clock actions are not run/pass evidence."""
    name = play_type.strip().lower().replace("_", " ")
    runs = {"run", "line plunge", "off tackle", "end run", "draw", "qb sneak"}
    passes = {"pass", "screen", "short", "short pass", "med", "medium",
              "medium pass", "long", "long pass", "t/e s/l", "te short long", "hail mary"}
    if name in runs:
        return PlayCategory.RUN
    if name in passes:
        return PlayCategory.PASS
    return PlayCategory.SPECIAL


@dataclass
class SituationTendency:
    """Tendency statistics for a specific situation type."""
    situation: SituationType
    total_plays: int = 0
    run_plays: int = 0
    pass_plays: int = 0
    special_plays: int = 0
    
    @property
    def run_percentage(self) -> float:
        if self.total_plays == 0:
            return 50.0  # Default to balanced
        return (self.run_plays / self.total_plays) * 100
    
    @property
    def pass_percentage(self) -> float:
        if self.total_plays == 0:
            return 50.0
        return (self.pass_plays / self.total_plays) * 100


class OpponentTendencyTracker:
    """
    Tracks opponent tendencies to predict their play choices.
    
    Ignores penalties and turnovers - only tracks actual play outcomes.
    """

    RECENCY_WINDOW = 20
    RECENCY_DECAY = 0.88
    NEUTRAL_PRIOR = 4.0
    SECOND_CHOICE_CHANCE = 0.09
    
    def __init__(self):
        # Track plays by situation type
        self.situation_plays: dict[SituationType, list[PlayCategory]] = defaultdict(list)
        
        # Track recent plays for streak detection
        self.recent_plays: list[PlayCategory] = []
        self.max_recent_plays = 10  # Keep last 10 plays
        
        # Track results (for success rate calculation)
        self.situation_results: dict[SituationType, dict[PlayCategory, list[int]]] = defaultdict(
            lambda: defaultdict(list)
        )
    
    def record_play(self, down: int, distance: int, play_type: str, 
                    yards_gained: int, is_pass: bool | None = None):
        """
        Record an opponent's play choice.
        
        Args:
            down: Down number (1-4)
            distance: Yards to go
            play_type: The play type they chose
            yards_gained: Yards gained (used to filter out big plays, not for tendency tracking)
            is_pass: Optional override for recognized run/pass calls only
        """
        category = categorize_play(play_type)
        if category == PlayCategory.SPECIAL:
            return  # Do not alter run/pass totals or streaks, even with an override.
        if is_pass is not None:
            category = PlayCategory.PASS if is_pass else PlayCategory.RUN
        situation = get_situation_type(down, distance)
        # Record the play
        self.situation_plays[situation].append(category)
        self.recent_plays.append(category)
        
        # Keep only recent plays
        if len(self.recent_plays) > self.max_recent_plays:
            self.recent_plays.pop(0)
    
    def get_tendency(self, down: int, distance: int) -> SituationTendency:
        """Get tendency statistics for a specific down/distance."""
        situation = get_situation_type(down, distance)
        
        tendency = SituationTendency(situation=situation)
        plays = self.situation_plays.get(situation, [])
        
        tendency.total_plays = len(plays)
        tendency.run_plays = sum(1 for p in plays if p == PlayCategory.RUN)
        tendency.pass_plays = sum(1 for p in plays if p == PlayCategory.PASS)
        tendency.special_plays = sum(1 for p in plays if p == PlayCategory.SPECIAL)
        
        return tendency
    
    def predict_play(self, down: int, distance: int) -> PlayCategory:
        """
        Predict what the opponent will do in a given situation.
        
        Returns the most likely play category (RUN, PASS, or SPECIAL).
        """
        tendency = self.get_tendency(down, distance)
        
        # If we have no data, return balanced prediction
        if tendency.total_plays == 0:
            return PlayCategory.RUN  # Default assumption
        
        # Return the category with higher percentage
        if tendency.run_percentage >= tendency.pass_percentage:
            return PlayCategory.RUN
        else:
            return PlayCategory.PASS
    
    def get_streak(self) -> PlayCategory | None:
        """Get the current streak of same play types."""
        if len(self.recent_plays) < 3:
            return None
        
        # Check last 3 plays
        last_three = self.recent_plays[-3:]
        if len(set(last_three)) == 1:
            return last_three[0]
        return None
    
    def get_defense_recommendation(self, down: int, distance: int) -> str:
        """
        Get a defense recommendation based on opponent tendencies.
        
        Returns a defense type recommendation (A-F).
        """
        weights = self.defense_weights(down, distance)
        return max(weights, key=weights.get)

    def observation_count(self, down: int, distance: int) -> int:
        """Return recorded calls in this situation, capped by the recency window.

        Read-only evidence for audit reporting. It never changes selection.
        """
        situation = get_situation_type(down, distance)
        return len(self.situation_plays.get(situation, [])[-self.RECENCY_WINDOW:])

    def defense_weights(self, down: int, distance: int) -> dict[str, float]:
        """Return recency-weighted defense preferences with a neutral prior.

        The last :attr:`RECENCY_WINDOW` observations in this situation carry
        exponential weight. A symmetric prior keeps sparse samples from
        pretending to be strong evidence: without enough evidence the result
        stays close to the conservative situational default rather than a
        confident tendency read.

        Standard (A) leads balanced and run-heavy early downs, Short Yardage (B)
        is used only at two yards or fewer, Short Pass (D) leads strong pass
        evidence, and Long Pass (E) leads mixed 3rd/4th-and-8+. Spread (C)
        remains a bounded minority alternative rather than the balanced default.
        The map is ranked, so a caller may keep the top call or take the
        documented second-choice risk.
        """
        situation = get_situation_type(down, distance)
        plays = self.situation_plays.get(situation, [])[-self.RECENCY_WINDOW:]
        run = self.NEUTRAL_PRIOR
        pas = self.NEUTRAL_PRIOR
        for age, category in enumerate(reversed(plays)):
            weight = self.RECENCY_DECAY ** age
            if category == PlayCategory.RUN:
                run += weight
            elif category == PlayCategory.PASS:
                pas += weight

        evidence = run + pas - 2 * self.NEUTRAL_PRIOR
        if evidence <= 0.5:
            return situational_defense_weights(down, distance)
        pass_share = pas / (run + pas)
        return observed_defense_weights(down, distance, pass_share)
    
    def to_dict(self) -> dict:
        """
        Convert tracker state to JSON-serializable dict.
        
        Returns:
            Dict with situation_plays, recent_plays, and situation_results
        """
        # Convert situation_plays: SituationType -> list[PlayCategory]
        situation_plays_json = {}
        for situation, plays in self.situation_plays.items():
            situation_plays_json[situation.value] = [p.value for p in plays]
        
        # Convert recent_plays: list[PlayCategory]
        recent_plays_json = [p.value for p in self.recent_plays]
        
        # Convert situation_results: SituationType -> PlayCategory -> list[int]
        situation_results_json = {}
        for situation, results in self.situation_results.items():
            situation_results_json[situation.value] = {}
            for category, yards_list in results.items():
                situation_results_json[situation.value][category.value] = yards_list
        
        return {
            "situation_plays": situation_plays_json,
            "recent_plays": recent_plays_json,
            "situation_results": situation_results_json,
        }
    
    @classmethod
    def from_dict(cls, data: dict) -> OpponentTendencyTracker:
        """
        Create tracker from JSON-serializable dict.
        
        Args:
            data: Dict from to_dict()
            
        Returns:
            New OpponentTendencyTracker instance with restored state
        """
        tracker = cls()
        
        # Restore situation_plays
        for situation_str, plays in data.get("situation_plays", {}).items():
            situation = SituationType(situation_str)
            tracker.situation_plays[situation] = [PlayCategory(p) for p in plays]
        
        # Restore recent_plays
        tracker.recent_plays = [PlayCategory(p) for p in data.get("recent_plays", [])]
        
        # Restore situation_results
        for situation_str, results in data.get("situation_results", {}).items():
            situation = SituationType(situation_str)
            tracker.situation_results[situation] = {}
            for category_str, yards_list in results.items():
                category = PlayCategory(category_str)
                tracker.situation_results[situation][category] = yards_list
        
        return tracker


class OpponentModel:
    """
    Complete opponent model combining tendencies with game state awareness.
    """
    
    def __init__(self):
        self.tracker = OpponentTendencyTracker()
        self.score_differential_history: list[int] = []
        self.is_protecting_lead: bool = False
        self.is_comeback_mode: bool = False
    
    def update_game_state(self, score_diff: int, quarter: int, time_remaining: float):
        """Update awareness using the opponent offense's score advantage."""
        self.score_differential_history.append(score_diff)
        
        late_game = quarter >= 4 and time_remaining < 5.0
        self.is_protecting_lead = late_game and score_diff > 0
        self.is_comeback_mode = late_game and score_diff < 0
    
    def predict_defense(self, down: int, distance: int, score_diff: int,
                       quarter: int, time_remaining: float,
                       *, update_state: bool = True) -> str:
        """
        Predict the best defense to use against opponent.
        
        Considers both opponent tendencies and game state.
        score_diff is the opponent offense's score minus our defense's score.
        """
        weights = self.predict_defense_weights(
            down, distance, score_diff, quarter, time_remaining,
            update_state=update_state)
        return max(weights, key=weights.get)

    def predict_defense_weights(self, down: int, distance: int, score_diff: int,
                                quarter: int, time_remaining: float,
                                *, update_state: bool = True) -> dict[str, float]:
        """Return model preferences without sampling a formation.

        ``score_diff`` is the opponent offense's score minus our defense's
        score. Game-state overrides stay deterministic; ordinary calls use the
        tracker's recency-weighted prior. On obvious passing downs a bounded
        minority mix keeps Short Pass, Long Pass, and Blitz alive instead of
        collapsing onto a single formation.
        """
        if update_state:
            self.update_game_state(score_diff, quarter, time_remaining)
        if self.is_protecting_lead:
            return {"A": 0.94, "B": 0.06}
        if self.is_comeback_mode:
            return {"E": 0.94, "D": 0.06}
        weights = self.tracker.defense_weights(down, distance)
        primary = max(weights, key=weights.get)
        if down >= 3 and distance >= 7:
            if primary == "E":
                return {"E": 0.78, "D": 0.14, "F": 0.08}
            if primary in ("C", "D"):
                return {primary: 0.78, "E": 0.14, "F": 0.08}
        return weights
    
    def record_opponent_play(self, down: int, distance: int, play_type: str,
                            yards_gained: int, is_pass: bool | None = None):
        """Record an opponent's play for tendency tracking."""
        self.tracker.record_play(down, distance, play_type, yards_gained, is_pass)
    
    def to_dict(self) -> dict:
        """
        Convert opponent model to JSON-serializable dict.
        
        Returns:
            Dict with tracker data and game state awareness
        """
        return {
            "tracker": self.tracker.to_dict(),
            "score_differential_history": self.score_differential_history,
            "is_protecting_lead": self.is_protecting_lead,
            "is_comeback_mode": self.is_comeback_mode,
        }
    
    @classmethod
    def from_dict(cls, data: dict) -> OpponentModel:
        """
        Create opponent model from JSON-serializable dict.
        
        Args:
            data: Dict from to_dict()
            
        Returns:
            New OpponentModel instance with restored state
        """
        model = cls()
        
        # Restore tracker
        if "tracker" in data:
            model.tracker = OpponentTendencyTracker.from_dict(data["tracker"])
        
        # Restore game state awareness
        model.score_differential_history = data.get("score_differential_history", [])
        model.is_protecting_lead = data.get("is_protecting_lead", False)
        model.is_comeback_mode = data.get("is_comeback_mode", False)
        
        return model


# ============================================================
# PHASE 4: EASY MODE HELPER
# ============================================================

class EasyModeHelper:
    """Coach-assist helper for a human player, independent of CPU difficulty.

    Provides chart-only play estimates, team/opponent identity scouting, and
    observed-opponent tracking. Neutral profiles keep the legacy scouting text
    and no identity prior; conservative defensive bands apply to every opponent.
    """

    # Suggestion ordering only: these parameters do not alter chart estimates
    # or gameplay odds. The run scale matches Hard's identity prior convention.
    RUN_TENDENCY_SCALE = RUN_WEIGHT_SCALE
    SUPPORTED_COVERAGE = 0.50
    SPARSE_COVERAGE = 0.10
    COVERAGE_FACTOR_FLOOR = 0.25
    REPETITION_DECAY = 0.85
    REPETITION_WEIGHT = 0.90
    REPETITION_FLOOR = 0.30
    SAME_SITUATION_RECENCY_BONUS = 0.50
    RECENTLY_CALLED_THRESHOLD = 0.05
    RECOMMENDATION_HISTORY_WEIGHT = 0.25
    IDENTITY_TILT_SCALE = 0.80
    SCRIPT_IDENTITY_WEIGHT = 0.35
    CATEGORY_AFFINITY_SPAN = 0.40
    PROTECT_LEAD_TILT = 0.85
    COMEBACK_TILT = -0.85
    COMEBACK_NO_TIMEOUTS_TILT = -0.95
    CLOCK_STOP_TILT = -0.50
    SECOND_HALF_LEAD_TILT = 0.60
    SECOND_HALF_LEAD_MARGIN = 14

    def __init__(
        self,
        team_chart: TeamChart,
        opponent_chart: TeamChart | None = None,
        coach_assist: str = "full",
        difficulty: str = "medium",
    ):
        self.team_analyzer = TeamAnalyzer(team_chart)
        self.opponent_tracker = OpponentTendencyTracker()
        self._last_suggestion = None
        self.recommendation_history: list[dict] = []
        self.own_tendencies = getattr(team_chart, "tendencies", None)
        self.opponent_tendencies = (
            getattr(opponent_chart, "tendencies", None) if opponent_chart is not None else None
        )
        self.own_policy = TendencyPolicy.from_profile(self.own_tendencies)
        self.opponent_policy = TendencyPolicy.from_profile(self.opponent_tendencies)
        self.coach_assist = coach_assist if coach_assist in ("hints", "full") else "full"
        self.difficulty = str(difficulty or "medium").strip().lower()
        self.observed_defense_calls: list[DefenseType] = []

    def reset_drive(self) -> None:
        """Clear drive-only streak state while keeping game-long observations."""
        self.opponent_tracker.recent_plays.clear()

    @staticmethod
    def _identity_summary(tendencies, kind: str) -> str:
        """Return a tendency summary for an offense/defense axis, or empty."""
        if tendencies is None or getattr(tendencies, "is_neutral", True):
            return ""
        if kind == "offense":
            return tendencies.offense_summary()
        return tendencies.defense_summary()

    def own_offense_summary(self) -> str:
        return self._identity_summary(self.own_tendencies, "offense")

    def own_defense_summary(self) -> str:
        return self._identity_summary(self.own_tendencies, "defense")

    def opponent_offense_summary(self) -> str:
        return self._identity_summary(self.opponent_tendencies, "offense")

    def opponent_defense_summary(self) -> str:
        return self._identity_summary(self.opponent_tendencies, "defense")

    @staticmethod
    def _base_front_advice(tendencies) -> str:
        advice = getattr(tendencies, "base_front_advice", None)
        return advice() if callable(advice) else ""

    def own_coaching_lines(self, is_offense: bool) -> list[str]:
        """Return engine-owned identity and coaching copy for the human team."""
        if is_offense:
            summary = self.own_offense_summary()
            if not summary:
                return []
            identity = getattr(self.own_tendencies, "offense_identity", "unknown")
            return [summary, OFFENSE_COACH_NOTES.get(identity, "How to coach it: stay situational.")]
        summary = self.own_defense_summary()
        if not summary:
            return []
        identity = getattr(self.own_tendencies, "defense_identity", "unknown")
        advice = DEFENSE_COACH_NOTES.get(identity, "Balanced defense; match the situation.")
        if identity in ("balanced", "unknown"):
            front_advice = self._base_front_advice(self.own_tendencies)
            if front_advice:
                advice = front_advice
        return [summary, advice]

    def opponent_coaching_lines(self, is_offense: bool) -> list[str]:
        """Return engine-owned opponent scouting copy and coaching guidance."""
        if is_offense:
            summary = self.opponent_defense_summary()
            if not summary:
                return []
            identity = getattr(self.opponent_tendencies, "defense_identity", "unknown")
            advice = OPPONENT_DEFENSE_NOTES.get(
                identity, "No strong defensive tendency; stay situational."
            )
            if identity in ("balanced", "unknown"):
                front_advice = self._base_front_advice(self.opponent_tendencies)
                if front_advice:
                    advice = front_advice
            return [summary, advice]
        summary = self.opponent_offense_summary()
        if not summary:
            return []
        identity = getattr(self.opponent_tendencies, "offense_identity", "unknown")
        return [
            summary,
            OPPONENT_OFFENSE_NOTES.get(identity, "No strong offensive tendency; stay situational."),
        ]

    def drive_streak_tip(self) -> str:
        """Return the current drive's run/pass streak when it reaches three calls."""
        streak = self.opponent_tracker.get_streak()
        if not streak:
            return ""
        streak_name = "passing" if streak == PlayCategory.PASS else "running"
        return f"Note: Opponent has been {streak_name} consecutively this drive."

    def observed_sample_lines(self, is_offense: bool, down: int, distance: int) -> list[str]:
        """Return observed evidence lines with explicit sample denominators."""
        if is_offense:
            observed = self.observed_blitz_rate()
            if observed is None:
                return []
            blitz_calls = sum(
                call == DefenseType.BLITZ for call in self.observed_defense_calls
            )
            return [
                (
                    f"Observed CPU blitz rate: {observed:.0%} "
                    f"({blitz_calls}/{len(self.observed_defense_calls)} calls)."
                )
            ]
        lines: list[str] = []
        observed = self.observed_offense_tip(down, distance)
        if observed:
            lines.append(observed)
        streak = self.drive_streak_tip()
        if streak:
            lines.append(streak)
        return lines

    def _offense_run_tendency_factor(self) -> float:
        """Return a bounded run-play multiplier from this team's identity."""
        return self.own_policy.run_weight_factor(self.RUN_TENDENCY_SCALE)

    def _recent_play_weights(
        self, down: int, distance: int,
        history: list[dict] | None, is_home: bool | None,
        *, exclude_state_key: str | None = None,
    ) -> tuple[dict[str, float], dict[str, float]]:
        """Return decayed overall and same-situation own-call weights.

        Calls anywhere in the game count toward the exclusion penalty, with an
        extra bonus for the same down/distance band. This prevents two strong
        plays in one band from alternating for an entire game. An optional
        state key excludes a recommendation recorded for the current decision,
        so repeated queries at the same prompt stay deterministic.
        """
        if not history or is_home is None:
            return {}, {}
        key = situation_key(down, max(1, distance))
        recent: dict[str, float] = defaultdict(float)
        same: dict[str, float] = defaultdict(float)
        own_calls = [
            call for call in history[-96:]
            if isinstance(call, dict) and call.get("is_home") is is_home
            and (
                exclude_state_key is None
                or call.get("state_key") != exclude_state_key
            )
        ]
        for age, call in enumerate(reversed(own_calls)):
            play = call.get("play")
            call_down = call.get("down")
            call_distance = call.get("distance")
            if not (isinstance(play, str) and isinstance(call_down, int)
                    and isinstance(call_distance, int)):
                continue
            decay = self.REPETITION_DECAY ** age
            recent[play] += decay
            if situation_key(call_down, max(1, call_distance)) == key:
                same[play] += decay
                recent[play] += self.SAME_SITUATION_RECENCY_BONUS * decay
        return dict(recent), dict(same)

    def _coverage_rank_factor(self, coverage: float) -> float:
        """Return a bounded coverage discount for ranking, not chart odds."""
        if coverage >= self.SUPPORTED_COVERAGE:
            return 1.0
        return max(
            self.COVERAGE_FACTOR_FLOOR,
            min(1.0, coverage / self.SUPPORTED_COVERAGE),
        )

    @staticmethod
    def _recommendation_state_key(
        down: int, distance: int, ball_position: int | None,
        is_home: bool | None, history: list[dict] | None,
    ) -> str | None:
        """Return a stable key for one human offensive decision prompt."""
        if is_home is None:
            return None
        calls = history or []
        last = calls[-1] if calls and isinstance(calls[-1], dict) else {}
        return (
            f"{is_home}:{down}:{max(1, distance)}:{ball_position}:"
            f"{len(calls)}:{last.get('play')}:{last.get('down')}:{last.get('distance')}"
        )

    def _record_offense_recommendation(
        self,
        recommendation_history: list[dict],
        suggestions: list[dict],
        *, down: int, distance: int, is_home: bool | None,
        state_key: str | None,
    ) -> None:
        """Remember only the displayed default once per decision prompt."""
        if not suggestions or state_key is None:
            return
        if recommendation_history and recommendation_history[-1].get("state_key") == state_key:
            return
        history_value = _OFFENSE_COLUMN_HISTORY_VALUES.get(str(suggestions[0].get("play")))
        if history_value is None:
            return
        recommendation_history.append({
            "is_home": is_home,
            "down": down,
            "distance": max(1, distance),
            "play": history_value,
            "state_key": state_key,
        })
        del recommendation_history[:-96]

    def scouting_tip(self, is_offense: bool) -> str:
        """Describe team personality and opponent tendencies without chart odds."""
        parts: list[str] = []
        if is_offense:
            own_summary = self.own_offense_summary()
            if own_summary:
                own_identity = getattr(self.own_tendencies, "offense_identity", "unknown")
                parts.append(f"Your offense: {own_summary}.")
                advice = {
                    "run_first": "How to coach it: establish the run on early downs and control the clock.",
                    "pass_first": "How to coach it: lean into early-down passing and play-action.",
                    "balanced": "How to coach it: stay balanced and attack the defensive look.",
                }.get(own_identity, "How to coach it: stay situational.")
                parts.append(advice)
            opponent_summary = self.opponent_defense_summary()
            if opponent_summary:
                opponent_identity = getattr(
                    self.opponent_tendencies, "defense_identity", "unknown"
                )
                parts.append(f"Opponent defense: {opponent_summary}.")
                advice = {
                    "blitz_heavy": "Expect pressure; screens, draws, and quick passes can punish a blitz.",
                    "four_man_pressure": "Their front generates pressure without extra rushers; get the ball out quickly.",
                    "coverage_first": "They rarely send extra rushers; be patient and take the underneath completions.",
                    "balanced": "No strong defensive tendency; stay situational.",
                }.get(opponent_identity, "No strong defensive tendency; stay situational.")
                if opponent_identity in ("balanced", "unknown"):
                    front_advice = self._base_front_advice(self.opponent_tendencies)
                    if front_advice:
                        advice = front_advice
                parts.append(advice)
            observed = self.observed_blitz_rate()
            if observed is not None:
                blitz_calls = sum(
                    call == DefenseType.BLITZ for call in self.observed_defense_calls
                )
                parts.append(
                    f"Observed CPU blitz rate: {observed:.0%} "
                    f"({blitz_calls}/{len(self.observed_defense_calls)} calls)."
                )
        else:
            own_summary = self.own_defense_summary()
            if own_summary:
                own_identity = getattr(self.own_tendencies, "defense_identity", "unknown")
                parts.append(f"Your defense: {own_summary}.")
                advice = {
                    "blitz_heavy": "You have a blitz-heavy package; use pressure on passing downs.",
                    "four_man_pressure": "Your front four can generate pressure without extra rushers.",
                    "coverage_first": "Your defense is coverage-first; protect against big plays.",
                    "balanced": "Balanced defense; match the situation.",
                }.get(own_identity, "Balanced defense; match the situation.")
                if own_identity in ("balanced", "unknown"):
                    front_advice = self._base_front_advice(self.own_tendencies)
                    if front_advice:
                        advice = front_advice
                parts.append(advice)
            opponent_summary = self.opponent_offense_summary()
            if opponent_summary:
                opponent_identity = getattr(
                    self.opponent_tendencies, "offense_identity", "unknown"
                )
                parts.append(f"Opponent offense: {opponent_summary}.")
                advice = {
                    "run_first": "Expect early-down runs; load up against the run.",
                    "pass_first": "Expect early-down passes; mix coverage and pressure.",
                    "balanced": "No strong offensive tendency; stay situational.",
                }.get(opponent_identity, "No strong offensive tendency; stay situational.")
                parts.append(advice)
        return " | ".join(parts)

    def observed_offense_tip(self, down: int, distance: int) -> str:
        """Summarize observed opponent offense in this specific situation."""
        count = self.opponent_tracker.observation_count(down, distance)
        if count < 3:
            return ""
        tendency = self.opponent_tracker.get_tendency(down, distance)
        situation = get_situation_type(down, distance)
        label = _SITUATION_LABELS.get(situation, "this situation")
        return (
            f"Observed on {label}: {tendency.pass_percentage:.0f}% pass "
            f"({tendency.total_plays} plays)."
        )

    def record_opponent_offense(
        self, down: int, distance: int, play_type: PlayType | str, yards_gained: int = 0
    ) -> None:
        """Feed an actual CPU scrimmage call into the opponent tendency tracker."""
        name = play_type.value if isinstance(play_type, PlayType) else str(play_type)
        is_pass = is_passing_play(play_type) if isinstance(play_type, PlayType) else None
        self.opponent_tracker.record_play(
            down, distance, name, yards_gained, is_pass=is_pass
        )

    def record_opponent_defense(self, defense: DefenseType) -> None:
        """Record a visible CPU defensive call for coach-assist scouting."""
        if isinstance(defense, DefenseType):
            self.observed_defense_calls.append(defense)

    def observed_blitz_rate(self) -> float | None:
        """Return the observed blitz share once three defensive calls exist."""
        if len(self.observed_defense_calls) < 3:
            return None
        return sum(
            call == DefenseType.BLITZ for call in self.observed_defense_calls
        ) / len(self.observed_defense_calls)
    
    @staticmethod
    def _coaching_target(down: int, distance: int) -> int:
        """Choose a coaching objective, not a change to game rules."""
        distance = max(1, distance)
        fraction = 0.5 if down == 1 else (0.7 if down == 2 else 1.0)
        return max(1, math.ceil(distance * fraction))

    def suggest_offense_plays(
        self, down: int, distance: int, count: int = 3,
        *, ball_position: int | None = None,
        history: list[dict] | None = None, is_home: bool | None = None,
        recommendation_history: list[dict] | None = None,
        record_recommendation: bool = False,
        quarter: int | None = None,
        time_remaining: float | None = None,
        score_diff: int | None = None,
        timeouts_remaining: int | None = None,
    ) -> list[dict]:
        """Rank callable plays by a distance target among numeric chart outcomes.

        Rates/averages are conditional on evaluated cells; coverage reports the
        fraction of the full dice distribution evaluated. Coverage below 50% is
        marked limited and receives a bounded ranking discount, while very
        sparse samples (below 10%) still rank behind supported estimates. Keep
        success_rate as the positive-gain field for compatibility, not a
        conversion estimate.

        Inside the opponent's 20-yard line (ball_position >= 80), Long Pass is
        excluded from coach suggestions. Inside the opponent's 5-yard line
        (ball_position >= 95), run plays rank ahead of passes so goal-line
        advice does not default to a short pass merely because it has a higher
        conditional target rate.

        Ordering also favors the team's run/pass identity and discounts recent
        own calls and prior displayed defaults so the default does not fixate
        on one play. Optional game-script context (quarter, time remaining,
        score differential from the human team's perspective, timeouts)
        applies the same protect-lead and comeback rules as the clock advice.
        Identity and game script blend a
        bounded run/pass category affinity with within-category chart quality
        so a run-first team or a clock situation can surface the right
        category as the top call. Displayed chart estimates and the neutral
        chart-only ordering remain unchanged. When record_recommendation is
        true, the top suggestion is stored once per decision prompt in
        recommendation_history (or the helper's internal history for the CLI).
        """
        if count <= 0:
            return []
        analyzer = self.team_analyzer.offense
        target = self._coaching_target(down, distance)
        decision_key = self._recommendation_state_key(
            down, distance, ball_position, is_home, history
        )
        active_recommendation_history = (
            self.recommendation_history
            if recommendation_history is None else recommendation_history
        )
        recent, same_recent = self._recent_play_weights(down, distance, history, is_home)
        recommended_recent, recommended_same = self._recent_play_weights(
            down, distance, active_recommendation_history, is_home,
            exclude_state_key=decision_key,
        )
        identity_tilt = max(
            -1.0, min(1.0, self.own_policy.run_bias * self.IDENTITY_TILT_SCALE)
        )
        script_tilt, script_reason = self._game_script_tilt(
            quarter, time_remaining, score_diff,
            timeouts_remaining=timeouts_remaining,
        )
        if script_tilt:
            tilt = max(
                -1.0,
                min(1.0, script_tilt + self.SCRIPT_IDENTITY_WEIGHT * identity_tilt),
            )
        else:
            tilt = identity_tilt
        situational_strength = min(1.0, abs(tilt))
        run_affinity = 0.5 + self.CATEGORY_AFFINITY_SPAN * tilt
        pass_affinity = 1.0 - run_affinity
        red_zone = ball_position is not None and ball_position >= 80
        stats_by_play: dict[str, tuple[str, ChartTargetStats]] = {}
        category_max_rate: dict[str, float] = {}
        for play, category in analyzer.PLAY_TYPE_MAP.items():
            if category not in ("run", "pass"):
                continue
            if red_zone and play == "Long":
                continue
            stats = analyzer.get_target_stats(play, target)
            if not stats.coverage:
                continue
            stats_by_play[play] = (category, stats)
            if stats.target_rate > category_max_rate.get(category, 0.0):
                category_max_rate[category] = stats.target_rate
        suggestions = []
        rank_scores = {}
        for play, (category, stats) in stats_by_play.items():
            limited = stats.coverage < self.SUPPORTED_COVERAGE
            sparse = stats.coverage < self.SPARSE_COVERAGE
            history_value = _OFFENSE_COLUMN_HISTORY_VALUES.get(play)
            recent_weight = recent.get(history_value, 0.0) if history_value else 0.0
            recommendation_weight = (
                recommended_recent.get(history_value, 0.0) if history_value else 0.0
            )
            same_recent_weight = (
                same_recent.get(history_value, 0.0) if history_value else 0.0
            )
            same_recommendation_weight = (
                recommended_same.get(history_value, 0.0) if history_value else 0.0
            )
            effective_recent_weight = (
                recent_weight
                + self.RECOMMENDATION_HISTORY_WEIGHT * recommendation_weight
            )
            repetition_factor = max(
                self.REPETITION_FLOOR,
                1 / (1 + self.REPETITION_WEIGHT * effective_recent_weight),
            )
            coverage_factor = self._coverage_rank_factor(stats.coverage)
            chart_fraction = stats.target_rate / 100.0
            if situational_strength:
                category_max = category_max_rate.get(category) or 1.0
                within_category = stats.target_rate / category_max
                category_affinity = (
                    pass_affinity if category == "pass" else run_affinity
                )
                category_score = (
                    (1.0 - situational_strength) * chart_fraction
                    + situational_strength * within_category * category_affinity
                )
            else:
                category_score = chart_fraction
            rank_scores[play] = category_score * repetition_factor * coverage_factor
            recently_called = recent_weight >= self.RECENTLY_CALLED_THRESHOLD
            recently_same_situation = (
                same_recent_weight >= self.RECENTLY_CALLED_THRESHOLD
            )
            recently_suggested = (
                recommendation_weight >= self.RECENTLY_CALLED_THRESHOLD
            )
            recently_same_suggestion = (
                same_recommendation_weight >= self.RECENTLY_CALLED_THRESHOLD
            )
            notes: list[str] = []
            if limited:
                notes.append(
                    "limited chart data (sparse sample)" if sparse
                    else "limited chart data (coverage-adjusted)"
                )
            identity_favored = (
                (category == "run" and identity_tilt > 0.0)
                or (category == "pass" and identity_tilt < 0.0)
            )
            identity_discounted = (
                (category == "run" and identity_tilt < 0.0)
                or (category == "pass" and identity_tilt > 0.0)
            )
            if identity_favored:
                notes.append("team identity favors this call")
            elif identity_discounted:
                notes.append("team identity discounts this call")
            if script_tilt:
                script_favored = (
                    (category == "run" and script_tilt > 0.0)
                    or (category == "pass" and script_tilt < 0.0)
                )
                if script_favored:
                    notes.append(
                        f"game script favors a {'pass' if category == 'pass' else 'run'} "
                        f"({script_reason})"
                    )
                else:
                    notes.append(f"game script discounts this call ({script_reason})")
            if recently_same_situation:
                notes.append("recently called in a similar situation")
            elif recently_called:
                notes.append("recently called")
            elif recently_same_suggestion:
                notes.append("recently suggested in a similar situation")
            elif recently_suggested:
                notes.append("recently suggested")
            explanation = (
                f"{stats.target_rate:.0f}% of evaluated chart outcomes reach target {target} yd"
                + "".join(f"; {note}" for note in notes)
            )
            suggestions.append({
                "play": play, "target_yards": target, "target_rate": stats.target_rate,
                "success_rate": stats.positive_rate, "avg_yards": stats.avg_yards,
                "coverage": stats.coverage, "limited_data": limited,
                "is_pass": category == "pass", "explanation": explanation,
                "recently_called": recently_called,
            })
        goal_line = ball_position is not None and ball_position >= 95
        suggestions.sort(key=lambda s: (
            goal_line and not s["is_pass"],
            s["coverage"] >= self.SPARSE_COVERAGE, rank_scores[s["play"]],
            s["target_rate"], s["success_rate"], s["avg_yards"],
        ), reverse=True)
        results = suggestions[:count]
        if record_recommendation:
            self._record_offense_recommendation(
                active_recommendation_history, results,
                down=down, distance=distance, is_home=is_home,
                state_key=decision_key,
            )
        return results
    
    def suggest_defense(self, down: int, distance: int) -> str:
        """
        Get defense formation suggestion.

        Uses the shared conservative tendency policy. Standard (A) remains the
        balanced early-down default, short yardage (B) is reserved for genuine
        short yardage, and Blitz (F) requires a clear pressure situation plus a
        blitz-heavy own identity. Profiled and unprofiled opponents use the same
        displayed game-long observed pass share; identity adds a bounded prior
        only when profiled.
        """
        tendency = self.opponent_tracker.get_tendency(down, distance)
        observed_pass_share = (
            tendency.pass_plays / tendency.total_plays
            if tendency.total_plays else None
        )
        return recommend_defense(
            down,
            distance,
            own_tendencies=self.own_tendencies,
            opponent_tendencies=self.opponent_tendencies,
            observed_pass_share=observed_pass_share,
            observed_count=self.opponent_tracker.observation_count(down, distance),
        )

    @staticmethod
    def _timeout_count_text(timeouts_remaining: int | None) -> str:
        """Format a timeout budget for coach-assist guidance."""
        if timeouts_remaining is None:
            return ""
        suffix = "" if timeouts_remaining == 1 else "s"
        return f"{timeouts_remaining} timeout{suffix} left"

    @staticmethod
    def _clock_window(
        quarter: int | None, time_remaining: float | None
    ) -> str:
        """Return the shared two-minute or late-game clock window."""
        if quarter is None or time_remaining is None:
            return ""
        if quarter == 2 and time_remaining < 2.0:
            return "two_minute"
        if quarter >= 4 and time_remaining < 5.0:
            return "late_game"
        return ""

    def _game_script_tilt(
        self,
        quarter: int | None,
        time_remaining: float | None,
        score_diff: int | None,
        *,
        timeouts_remaining: int | None = None,
    ) -> tuple[float, str]:
        """Return a bounded run/pass category tilt and coaching reason.

        Positive tilts favor runs and negative tilts favor passes. The late
        windows match ``get_clock_advice`` so the rank order and clock tip
        cannot contradict each other.
        """
        if quarter is None or time_remaining is None or score_diff is None:
            return 0.0, ""
        window = self._clock_window(quarter, time_remaining)
        if window == "two_minute":
            if score_diff > 0:
                return (
                    self.PROTECT_LEAD_TILT,
                    "protecting the lead at the two-minute warning",
                )
            if score_diff < 0:
                if timeouts_remaining == 0:
                    return (
                        self.COMEBACK_NO_TIMEOUTS_TILT,
                        "trailing at the two-minute warning with no timeouts",
                    )
                return self.COMEBACK_TILT, "trailing at the two-minute warning"
            return (
                self.CLOCK_STOP_TILT,
                "tied at the two-minute warning; stopping the clock",
            )
        if window == "late_game":
            if score_diff > 0:
                return self.PROTECT_LEAD_TILT, "protecting the lead late"
            if score_diff < 0:
                if timeouts_remaining == 0:
                    return (
                        self.COMEBACK_NO_TIMEOUTS_TILT,
                        "trailing late with no timeouts",
                    )
                return self.COMEBACK_TILT, "trailing late"
            return self.CLOCK_STOP_TILT, "tied late; stopping the clock"
        if quarter >= 3 and score_diff >= self.SECOND_HALF_LEAD_MARGIN:
            return (
                self.SECOND_HALF_LEAD_TILT,
                f"leading by {score_diff} in the second half",
            )
        return 0.0, ""

    def get_clock_advice(
        self,
        quarter: int,
        time_remaining: float,
        score_diff: int,
        *,
        timeouts_remaining: int | None = None,
        is_offense: bool = True,
    ) -> str:
        """Return control-aware clock advice from the human team's perspective."""
        window = self._clock_window(quarter, time_remaining)
        if window == "two_minute":
            return self._two_minute_advice(
                score_diff, timeouts_remaining, is_offense
            )
        if window == "late_game":
            return self._late_game_advice(
                score_diff, timeouts_remaining, is_offense
            )
        return ""

    def _two_minute_advice(
        self, score_diff: int, timeouts_remaining: int | None, is_offense: bool
    ) -> str:
        timeout_text = self._timeout_count_text(timeouts_remaining)
        if is_offense:
            if score_diff > 0:
                return (
                    "Two-minute warning: protect the lead with runs and in-bounds (-); "
                    "avoid stopping the clock."
                )
            if timeouts_remaining == 0:
                return (
                    "Two-minute warning: no timeouts left; stop the clock with quick passes, "
                    "sideline (+), no-huddle (N), or a spike (S)."
                )
            if timeout_text:
                return (
                    "Two-minute warning: stop the clock with quick passes, sideline (+), "
                    f"no-huddle (N), spike (S), or timeout (T; {timeout_text})."
                )
            return (
                "Two-minute warning: stop the clock with quick passes, sideline (+), "
                "no-huddle (N), or a spike (S)."
            )

        if score_diff < 0:
            if timeouts_remaining == 0:
                return (
                    "Two-minute warning: your defense is trailing with no timeouts left; "
                    "force a quick stop or turnover."
                )
            if timeout_text:
                return (
                    "Two-minute warning: your defense is trailing; use a defensive timeout "
                    f"(T, e.g. AT; {timeout_text}) to get the ball back."
                )
            return (
                "Two-minute warning: your defense is trailing; use a defensive timeout "
                "(T, e.g. AT) to get the ball back."
            )
        if score_diff > 0:
            return (
                "Two-minute warning: protect the lead; avoid defensive timeouts and keep "
                "the clock running."
            )
        if timeouts_remaining == 0:
            return (
                "Two-minute warning: tied with no timeouts left; keep the clock running "
                "and play for a quick stop."
            )
        if timeout_text:
            return (
                "Two-minute warning: tied; save defensive timeouts "
                f"(T, e.g. AT; {timeout_text}) until you need to stop the clock."
            )
        return (
            "Two-minute warning: tied; save defensive timeouts (T) until you need to stop "
            "the clock."
        )

    def _late_game_advice(
        self, score_diff: int, timeouts_remaining: int | None, is_offense: bool
    ) -> str:
        timeout_text = self._timeout_count_text(timeouts_remaining)
        if is_offense:
            if score_diff > 0:
                return (
                    "Protecting lead: run and stay in bounds (-); avoid no-huddle, spikes, "
                    "and timeouts."
                )
            if score_diff < 0:
                if timeouts_remaining == 0:
                    return (
                        "Hurry up! No timeouts left: toggle no-huddle (N), use sideline (+), "
                        "or call a spike (S) to stop the clock."
                    )
                if timeout_text:
                    return (
                        "Hurry up! Toggle no-huddle (N), use sideline (+), call a spike (S), "
                        f"or take a timeout (T; {timeout_text}) to stop the clock."
                    )
                return (
                    "Hurry up! Toggle no-huddle (N), use sideline (+), call a spike (S), "
                    "or take a timeout (T) to stop the clock."
                )
            if timeouts_remaining == 0:
                return (
                    "Tied late: no timeouts left; use no-huddle (N), sideline (+), and "
                    "spikes (S) to get into scoring range."
                )
            if timeout_text:
                return (
                    "Tied late: use no-huddle (N), sideline (+), spikes (S), and timeouts "
                    f"(T; {timeout_text}) to get into scoring range."
                )
            return (
                "Tied late: use no-huddle (N), sideline (+), spikes (S), and timeouts (T) "
                "to get into scoring range."
            )

        if score_diff < 0:
            if timeouts_remaining == 0:
                return (
                    "Need the ball back: no defensive timeouts left; force a quick stop "
                    "or turnover."
                )
            if timeout_text:
                return (
                    "Need the ball back: use a defensive timeout "
                    f"(T, e.g. AT; {timeout_text}) to stop the clock."
                )
            return (
                "Need the ball back: use a defensive timeout (T, e.g. AT) to stop the clock."
            )
        if score_diff > 0:
            return "Protecting lead: avoid defensive timeouts and keep the clock running."
        if timeouts_remaining == 0:
            return "Tied late: no defensive timeouts left; force a quick stop or turnover."
        if timeout_text:
            return (
                "Tied late: save defensive timeouts "
                f"(T, e.g. AT; {timeout_text}) until you need to stop the clock."
            )
        return "Tied late: save defensive timeouts (T) until you need to stop the clock."

    def get_situation_advice(
        self, down: int, distance: int, quarter: int,
        time_remaining: float, score_diff: int,
        *, timeouts_remaining: int | None = None, is_offense: bool = True,
        ball_position: int | None = None,
    ) -> str:
        """Return clock/down coaching advice without chart outcome estimates."""
        tips = []

        clock_advice = self.get_clock_advice(
            quarter,
            time_remaining,
            score_diff,
            timeouts_remaining=timeouts_remaining,
            is_offense=is_offense,
        )
        if clock_advice:
            tips.append(clock_advice)

        if is_offense:
            if ball_position is not None and ball_position >= 95 and down < 4:
                if distance <= 1:
                    tips.append("Goal line - QB Sneak (Q) or a power run are good options.")
                else:
                    tips.append("Goal line - runs are a good default.")
            if not tips and down == 1:
                tips.append("First down - mix run and pass to stay ahead of schedule.")
            if down == 3:
                if distance >= 7:
                    tips.append("Third & long - passing is usually better.")
                elif distance <= 2:
                    tips.append("Short yardage - power running is often best.")

            if down == 4:
                tips.append("Fourth down - consider punting or going for it.")

        return " | ".join(tips)

    def get_situation_tip(self, down: int, distance: int, quarter: int,
                          time_remaining: float, score_diff: int,
                          *, timeouts_remaining: int | None = None,
                          is_offense: bool = True,
                          ball_position: int | None = None) -> str:
        """Get situational coaching advice without repeating chart suggestions."""
        return self.get_situation_advice(
            down,
            distance,
            quarter,
            time_remaining,
            score_diff,
            timeouts_remaining=timeouts_remaining,
            is_offense=is_offense,
            ball_position=ball_position,
        )
    
    def explain_play(self, play_type: str, down: int, distance: int) -> str:
        """
        Explain why a play type is good or bad for current situation.
        """
        suggestions = self.suggest_offense_plays(down, distance, len(OffenseAnalyzer.PLAY_TYPE_MAP))
        suggestion = next((s for s in suggestions if s["play"] == play_type), None)
        if suggestion is None:
            return f"{play_type}: Not enough numeric chart data to analyze."
        return (
            f"{play_type}: {suggestion['explanation']}; "
            f"{suggestion['success_rate']:.0f}% positive gain, "
            f"{suggestion['avg_yards']:.1f} avg yd, "
            f"{suggestion['coverage']:.0%} coverage. Chart-only, not conversion odds."
        )
    
    def warn_danger(self, down: int, distance: int) -> str:
        """
        Warn about dangerous opponent tendencies.
        """
        tendency = self.opponent_tracker.get_tendency(down, distance)
        
        if tendency.total_plays < 3:
            return ""  # Not enough data
        
        warnings = []
        
        if tendency.pass_percentage > 70:
            warnings.append(f"Warning: Opponent passes {tendency.pass_percentage:.0f}% on this situation!")
        
        streak_note = self.drive_streak_tip()
        if streak_note:
            warnings.append(streak_note)
        
        return " ".join(warnings)


def create_easy_mode_helper(
    team_chart: TeamChart,
    opponent_chart: TeamChart | None = None,
    coach_assist: str = "full",
    difficulty: str = "medium",
) -> EasyModeHelper:
    """Create a coach-assist helper for the human team and opponent."""
    return EasyModeHelper(team_chart, opponent_chart, coach_assist, difficulty)
