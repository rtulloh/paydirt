"""Shared bounded team-tendency policy for CPU AI and coach assist.

Team personality is a property of the team, separate from CPU difficulty and
from the human-facing coach-assist layer. This module holds the single set of
bounded tilt/conversion rules and the conservative coach-assist defensive
policy so both consumers interpret the same profile consistently.

These values are coaching preferences, never chart odds or conversion
probabilities. Neutral profiles retain unit personality factors; the shared
conservative defensive bands are baseline behavior for every team.
"""
from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from .play_resolver import DefenseType, PlayType, is_passing_play
from .team_tendencies import IDENTITY_THRESHOLD

EARLY_DOWN_RUN_TILT = 0.15
HURRY_UP_RUN_TILT = 0.25
RUN_WEIGHT_SCALE = 0.50
BLITZ_WEIGHT_SCALE = 1.0
LATE_TRAILING_BLITZ_SCALE = 0.5
HARD_BLITZ_PRIOR = 0.20
HARD_BLITZ_PRIOR_CAP = 0.35

COACH_DEFENSE_MIN_OBSERVATIONS = 3
COACH_BLITZ_PRESSURE_THRESHOLD = IDENTITY_THRESHOLD


def bounded_bias(value: Any) -> float:
    """Read a stored personality tilt as a finite value in [-1, 1]."""
    try:
        number = float(value)
    except (TypeError, ValueError):
        return 0.0
    if not math.isfinite(number):
        return 0.0
    return max(-1.0, min(1.0, number))


@dataclass(frozen=True)
class TendencyPolicy:
    """One team's bounded play-calling identity, independent of difficulty."""

    run_bias: float = 0.0
    blitz_bias: float = 0.0
    offense_identity: str = "unknown"
    defense_identity: str = "unknown"
    is_neutral: bool = True

    @classmethod
    def from_profile(cls, tendencies: Any | None) -> TendencyPolicy:
        """Build a bounded policy from a TeamTendencies-like object."""
        if tendencies is None or getattr(tendencies, "is_neutral", True):
            return cls()
        offense = getattr(tendencies, "offense", None)
        defense = getattr(tendencies, "defense", None)
        run_bias = bounded_bias(getattr(offense, "run_bias", 0.0))
        blitz_bias = bounded_bias(getattr(defense, "blitz_bias", 0.0))
        return cls(
            run_bias=run_bias,
            blitz_bias=blitz_bias,
            offense_identity=getattr(tendencies, "offense_identity", "unknown"),
            defense_identity=getattr(tendencies, "defense_identity", "unknown"),
            is_neutral=not (run_bias or blitz_bias),
        )

    def run_shift(self, scale: float = EARLY_DOWN_RUN_TILT) -> float:
        """Return an additive run-probability shift for a mixed play list."""
        return scale * self.run_bias

    def run_weight_factor(self, scale: float = RUN_WEIGHT_SCALE) -> float:
        """Return the multiplicative run-play weight factor for ranked choices."""
        return math.exp(scale * self.run_bias) if self.run_bias else 1.0

    def blitz_weight_factor(self, scale: float = BLITZ_WEIGHT_SCALE) -> float:
        """Return the multiplicative Blitz weight factor for formation lists."""
        return 2.0 ** (scale * self.blitz_bias) if self.blitz_bias else 1.0

    def run_pass_weights(
        self, plays: Sequence[PlayType], *, shift: float
    ) -> list[float] | None:
        """Shift run/pass category mass while preserving within-category share."""
        run_count = sum(not is_passing_play(play) for play in plays)
        pass_count = len(plays) - run_count
        if not run_count or not pass_count:
            return None
        run_probability = max(0.0, min(1.0, run_count / len(plays) + shift))
        return [
            (1.0 - run_probability) / pass_count if is_passing_play(play)
            else run_probability / run_count
            for play in plays
        ]

    def scale_run_weights(
        self, weights: Mapping[PlayType, float], *, scale: float = RUN_WEIGHT_SCALE
    ) -> dict[PlayType, float]:
        """Scale run-play weights by this identity; neutral maps pass through."""
        factor = self.run_weight_factor(scale)
        if factor == 1.0:
            return dict(weights)
        return {
            play: weight * (1.0 if is_passing_play(play) else factor)
            for play, weight in weights.items()
        }

    def blitz_choice_weights(
        self, formations: Sequence[DefenseType], *, scale: float = BLITZ_WEIGHT_SCALE
    ) -> list[float] | None:
        """Return bounded formation weights, or None for legacy unweighted choice."""
        if not self.blitz_bias or DefenseType.BLITZ not in formations:
            return None
        factor = self.blitz_weight_factor(scale)
        return [factor if formation == DefenseType.BLITZ else 1.0 for formation in formations]

    def blend_blitz_share(
        self,
        weights: Mapping[str, float],
        *,
        prior: float = HARD_BLITZ_PRIOR,
        cap: float = HARD_BLITZ_PRIOR_CAP,
    ) -> dict[str, float]:
        """Blend a bounded Blitz prior into model weights without overriding the read."""
        if not self.blitz_bias or not weights:
            return dict(weights)
        total = sum(weights.values())
        if total <= 0:
            return dict(weights)
        current_share = weights.get("F", 0.0) / total
        target_share = max(
            0.0, min(cap, current_share + prior * self.blitz_bias)
        )
        if abs(target_share - current_share) < 1e-12:
            return dict(weights)
        adjusted = dict(weights)
        non_blitz_total = sum(value for key, value in weights.items() if key != "F")
        if non_blitz_total <= 0:
            return {"F": total * target_share, "A": total * (1.0 - target_share)}
        scale = (total * (1.0 - target_share)) / non_blitz_total
        for key in adjusted:
            if key != "F":
                adjusted[key] *= scale
        adjusted["F"] = total * target_share
        return adjusted


def situational_defense_default(down: int, distance: int) -> str:
    """Return the conservative down/distance defensive formation default."""
    if distance <= 2:
        return "B"
    if down >= 3 and distance >= 8:
        return "E"
    if down >= 2 and distance >= 6:
        return "D"
    return "A"


def is_pressure_situation(down: int, distance: int) -> bool:
    """Return True only on clear passing downs where pressure is identity-appropriate."""
    return (down >= 3 and distance >= 6) or (down == 2 and distance >= 10)


def identity_defense_prior(offense_identity: str) -> dict[str, float] | None:
    """Map a broad opponent identity to a bounded early-down defensive read."""
    if offense_identity == "run_first":
        return {"A": 0.82, "D": 0.18}
    if offense_identity == "pass_first":
        return {"A": 0.18, "D": 0.64, "E": 0.18}
    return None


def _displayed_pass_percent(pass_share: float) -> int:
    """Return the whole pass percentage shown in coach-assist briefings."""
    return round(max(0.0, min(1.0, pass_share)) * 100)


def stable_defense_weights(pass_share: float) -> dict[str, float]:
    """Map game-long observed pass share to conservative early-down weights.

    Bands use the whole percentage shown in the briefing so the displayed
    evidence and the defensive default cannot cross a boundary: a balanced or
    run-leaning sample keeps Standard (A) on top, and Short Pass (D) leads only
    once the displayed pass share exceeds 60%. Spread (C) remains a bounded
    minority alternative rather than the balanced default.
    """
    percent = _displayed_pass_percent(pass_share)
    if percent > 60:
        return {"D": 0.86, "A": 0.07, "E": 0.07}
    if percent >= 40:
        return {"A": 0.86, "C": 0.07, "D": 0.07}
    return {"A": 0.90, "D": 0.05, "C": 0.05}


def situational_defense_weights(down: int, distance: int) -> dict[str, float]:
    """Return bounded model weights around the conservative situational default."""
    base = situational_defense_default(down, distance)
    if base == "B":
        return {"B": 0.88, "A": 0.06, "D": 0.06}
    if base == "E":
        return {"E": 0.82, "D": 0.10, "A": 0.08}
    if base == "D":
        return {"D": 0.82, "A": 0.10, "E": 0.08}
    return {"A": 0.92, "D": 0.04, "C": 0.04}


def observed_defense_weights(
    down: int, distance: int, pass_share: float
) -> dict[str, float]:
    """Map observed pass share and down/distance to conservative AI weights."""
    base = situational_defense_default(down, distance)
    if base == "B":
        return {"B": 0.88, "A": 0.06, "D": 0.06}
    percent = _displayed_pass_percent(pass_share)
    if percent > 60:
        return stable_defense_weights(pass_share)
    if base == "E":
        if percent >= 40:
            return {"E": 0.62, "D": 0.22, "A": 0.10, "C": 0.06}
        return {"A": 0.64, "D": 0.22, "E": 0.08, "C": 0.06}
    if base == "D":
        if percent >= 40:
            return {"D": 0.72, "A": 0.16, "C": 0.12}
        return {"A": 0.64, "D": 0.24, "C": 0.12}
    return stable_defense_weights(pass_share)


def recommend_defense(
    down: int,
    distance: int,
    *,
    own_tendencies: Any | None = None,
    opponent_tendencies: Any | None = None,
    observed_pass_share: float | None = None,
    observed_count: int = 0,
) -> str:
    """Return a conservative human-facing defensive default.

    ``A/Standard`` stays the balanced early-down default. ``B`` is reserved for
    genuine short yardage, ``D/E`` for obvious passing situations, and ``F``
    only when a pressure situation agrees with a blitz-heavy own identity.
    Observed evidence uses the same displayed game-long share for profiled and
    unprofiled opponents so the briefing and the Enter default cannot disagree.
    """
    own = TendencyPolicy.from_profile(own_tendencies)
    opponent = TendencyPolicy.from_profile(opponent_tendencies)
    if (is_pressure_situation(down, distance)
            and own.blitz_bias >= COACH_BLITZ_PRESSURE_THRESHOLD):
        return "F"

    base = situational_defense_default(down, distance)
    if base != "A":
        return base

    prior = identity_defense_prior(opponent.offense_identity)
    has_evidence = (
        observed_count >= COACH_DEFENSE_MIN_OBSERVATIONS
        and observed_pass_share is not None
    )
    if has_evidence:
        observed = stable_defense_weights(observed_pass_share)
        if prior:
            keys = set(observed) | set(prior)
            weights = {
                key: 0.75 * observed.get(key, 0.0) + 0.25 * prior.get(key, 0.0)
                for key in keys
            }
        else:
            weights = observed
    elif prior:
        weights = dict(prior)
    else:
        return base
    return max(weights, key=weights.get) if weights else base
