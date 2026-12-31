"""Canonical field-goal source-shape evidence and reviewed exemptions.

The field-goal qualification gate caps a single numeric cell at 40% of the
chart's dice mass.  A genuinely single-step source curve (every usable kick up
to the longest make succeeds, and every longer kick misses) can only be
represented by a flat column, so it needs a reviewed, hash-bound exemption.
This module keeps the source shape and exemption parsing in one pure place so
the generator and the audit gate cannot disagree about what a single-step
source is.
"""

from __future__ import annotations

import hashlib
import json
import math
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

FIELD_GOAL_MAX_VALUE_SHARE = 0.40
FIELD_GOAL_CHART_OFFSET = 17
FIELD_GOAL_MIN_SURVIVAL_STEEPNESS = 0.08

_EXEMPTION_KEYS = frozenset(
    {
        "season",
        "team",
        "source_shape",
        "source_shape_sha256",
        "review_reference",
    }
)
_SEASON_PATTERN = re.compile(r"\d{4}")
_SHA256_PATTERN = re.compile(r"[0-9a-f]{64}")
_REVIEW_REFERENCE_PATTERN = re.compile(
    r"https://github\.com/[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+"
    r"/(?:issues|pull)/[1-9]\d*"
)
_SINGLE_STEP_SHAPE = "single-step"


@dataclass(frozen=True)
class SingleStepExemption:
    """A reviewed exemption for a source whose measured shape is single-step."""

    season: str
    team: str
    source_shape: str
    source_shape_sha256: str
    review_reference: str

    @classmethod
    def from_mapping(cls, data: Mapping[str, Any]) -> SingleStepExemption:
        """Parse and strictly validate one exemption record.

        Args:
            data: Mapping containing exactly the five schema fields.

        Returns:
            A validated exemption.

        Raises:
            ValueError: If keys, types, or field values are invalid.
        """
        if not isinstance(data, Mapping):
            raise TypeError("Single-step exemption must be a JSON object")
        keys = set(data)
        if keys != _EXEMPTION_KEYS:
            missing = sorted(_EXEMPTION_KEYS - keys)
            extra = sorted(keys - _EXEMPTION_KEYS)
            raise ValueError(
                "Single-step exemption requires exact keys; "
                f"missing={missing}, extra={extra}"
            )

        season = data["season"]
        if not isinstance(season, str) or not _SEASON_PATTERN.fullmatch(season):
            raise ValueError("Single-step exemption season must be a four-digit string")

        team = data["team"]
        if not isinstance(team, str) or not team or team != team.strip():
            raise ValueError("Single-step exemption team must be a nonempty string")

        source_shape = data["source_shape"]
        if source_shape != _SINGLE_STEP_SHAPE:
            raise ValueError(
                "Single-step exemption source_shape must be 'single-step'"
            )

        digest = data["source_shape_sha256"]
        if not isinstance(digest, str) or not _SHA256_PATTERN.fullmatch(digest):
            raise ValueError(
                "Single-step exemption source_shape_sha256 must be a lowercase "
                "64-character SHA-256 hex digest"
            )

        reference = data["review_reference"]
        if not isinstance(reference, str) or not _REVIEW_REFERENCE_PATTERN.fullmatch(reference):
            raise ValueError(
                "Single-step exemption review_reference must be a GitHub issue or "
                "pull-request URL"
            )

        return cls(
            season=season,
            team=team,
            source_shape=source_shape,
            source_shape_sha256=digest,
            review_reference=reference,
        )

    def to_dict(self) -> dict[str, str]:
        """Return the canonical JSON mapping for this exemption."""
        return {
            "season": self.season,
            "team": self.team,
            "source_shape": self.source_shape,
            "source_shape_sha256": self.source_shape_sha256,
            "review_reference": self.review_reference,
        }


def _source_bucket_counts(bucket: Any) -> tuple[int, int, int, int]:
    """Return validated ``(distance, attempts, made, blocked)`` counts."""
    try:
        distance = int(bucket.distance)
        attempts = int(bucket.attempts)
        made = int(bucket.made)
        blocked = int(getattr(bucket, "blocked", 0) or 0)
    except (AttributeError, TypeError, ValueError) as error:
        raise ValueError("Field-goal source buckets require integer counts") from error
    if distance <= 0:
        raise ValueError("Field-goal source distance must be positive")
    if attempts < 0 or made < 0 or blocked < 0:
        raise ValueError("Field-goal source counts cannot be negative")
    if made > attempts:
        raise ValueError("Field-goal source makes cannot exceed attempts")
    if blocked > attempts:
        raise ValueError("Field-goal source blocks cannot exceed attempts")
    if made + blocked > attempts:
        raise ValueError(
            "Field-goal source makes plus blocks cannot exceed attempts"
        )
    return distance, attempts, made, blocked


def field_goal_source_shape(buckets: Sequence[Any]) -> list[dict[str, int]]:
    """Return a canonical, distance-sorted source shape.

    Zero-attempt buckets are omitted because they carry no evidence.  Blocked-only
    buckets are retained because they are real source attempts and a hash-bound
    exemption must detect them changing.

    Args:
        buckets: Iterable of field-goal distance buckets.

    Returns:
        Canonically ordered mappings with ``distance``, ``attempts``, ``made``,
        and ``blocked`` fields.

    Raises:
        ValueError: If any bucket contains impossible or negative counts.
    """
    grouped: dict[int, list[int]] = {}
    for bucket in buckets:
        distance, attempts, made, blocked = _source_bucket_counts(bucket)
        if attempts == 0:
            continue
        totals = grouped.setdefault(distance, [0, 0, 0])
        totals[0] += attempts
        totals[1] += made
        totals[2] += blocked
    return [
        {
            "distance": distance,
            "attempts": totals[0],
            "made": totals[1],
            "blocked": totals[2],
        }
        for distance, totals in sorted(grouped.items())
    ]


def field_goal_source_shape_hash(buckets: Sequence[Any]) -> str:
    """Return a SHA-256 digest of the canonical source shape."""
    payload = json.dumps(
        field_goal_source_shape(buckets),
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
    ).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


def is_single_step_source(buckets: Sequence[Any]) -> bool:
    """Return whether usable source attempts describe a single-step curve.

    A single-step source converts every usable kick at or below its longest
    make and misses every usable kick beyond it.  Blocked-only buckets carry no
    usable attempt and are ignored for this shape test.

    Args:
        buckets: Field-goal distance buckets.

    Returns:
        True only when the usable source attempts form one clean step.

    Raises:
        ValueError: If any bucket contains impossible counts.
    """
    shape = field_goal_source_shape(buckets)
    usable = [row for row in shape if row["attempts"] > row["blocked"]]
    if not usable:
        return False
    made_distances = [row["distance"] for row in usable if row["made"] > 0]
    if not made_distances:
        return False
    longest_made = max(made_distances)
    for row in usable:
        usable_attempts = row["attempts"] - row["blocked"]
        if row["distance"] <= longest_made and row["made"] != usable_attempts:
            return False
    return True


def single_step_chart_threshold(buckets: Sequence[Any]) -> int | None:
    """Return the chart-LOS threshold for a single-step source.

    Source distances are statistical kick yardage, which sits 17 yards above
    the chart LOS distance.  A single-step source converts every usable kick at
    or below its longest make, so a faithful flat chart uses that longest make
    converted to chart LOS in every numeric cell.

    Args:
        buckets: Field-goal distance buckets.

    Returns:
        The chart-LOS threshold, or ``None`` when the source is not single-step.

    Raises:
        ValueError: If any bucket contains impossible counts.
    """
    if not is_single_step_source(buckets):
        return None
    longest_made = max(
        row["distance"]
        for row in field_goal_source_shape(buckets)
        if row["made"] > 0 and row["attempts"] > row["blocked"]
    )
    return longest_made - 17


def monotonic_field_goal_rates(
    buckets: Sequence[Any],
) -> list[tuple[int, float]]:
    """Return a nonincreasing field-goal make-rate curve by distance.

    The engine compares each numeric chart cell with the kick's distance from
    the line of scrimmage to the goal line.  A cell is therefore the longest
    kick that row converts, not a draw from a yardage distribution.  The source
    buckets describe that curve directly, so repeated adjacent violations are
    pooled with weighted isotonic regression rather than converted into a
    suffix survival rate, which can rise as distance increases.

    Args:
        buckets: Observed field-goal attempts grouped by statistical distance.

    Returns:
        ``(statistical_distance, make_rate)`` pairs in ascending distance
        order.  ``statistical_distance`` includes the 17-yard goal-line offset;
        callers convert it to the chart's maximum-distance cell.
    """
    grouped: dict[int, list[int]] = {}
    for bucket in buckets:
        distance = int(bucket.distance)
        attempts = int(bucket.attempts) - int(getattr(bucket, "blocked", 0) or 0)
        if attempts < 0:
            raise ValueError("Field-goal attempts cannot be less than blocked kicks")
        totals = grouped.setdefault(distance, [0, 0])
        totals[0] += attempts
        totals[1] += int(bucket.made)
    if not grouped:
        return []

    # Pool only the adjacent rates that violate monotonicity, as in a
    # weighted pool-adjacent-violators pass.  This preserves genuine
    # team-to-team accuracy differences and sparse-distance plateaus; it does
    # not force a single global rate or invent a survival relationship.
    blocks: list[tuple[list[int], int, int]] = []
    for distance in sorted(grouped):
        attempts, made = grouped[distance]
        if attempts <= 0:
            continue
        blocks.append(([distance], attempts, made))
        while len(blocks) >= 2:
            left_distances, left_attempts, left_made = blocks[-2]
            right_distances, right_attempts, right_made = blocks[-1]
            if left_made / left_attempts >= right_made / right_attempts:
                break
            blocks[-2:] = [(
                left_distances + right_distances,
                left_attempts + right_attempts,
                left_made + right_made,
            )]

    curve: list[tuple[int, float]] = []
    for distances, attempts, made in blocks:
        rate = max(0.0, min(1.0, made / attempts))
        curve.extend((distance, rate) for distance in distances)
    return curve


def fit_field_goal_logistic(
    buckets: Sequence[Any],
) -> tuple[float, float] | None:
    """Fit a smooth, monotone make-probability curve to observed distances.

    The source buckets are sparse enough that a direct step curve produces long
    plateaus.  A weighted logistic ``S(D) = 1 / (1 + exp(k * (D - d50)))``
    provides the fallback shape when the observed curve has too few usable
    knots, and the midpoint is used only to localize that shape.  The observed
    curve remains the primary target; this fit is not allowed to replace an
    observed team rate with a generic league curve.

    Args:
        buckets: Observed field-goal attempts grouped by statistical distance.

    Returns:
        ``(steepness, midpoint)`` for the fitted curve, or ``None`` when no
        bucket has a usable attempt.  Raises ``ValueError`` when blocked kicks
        exceed attempts.
    """
    points: list[tuple[int, int, int]] = []
    for bucket in buckets:
        attempts = int(bucket.attempts) - int(getattr(bucket, "blocked", 0) or 0)
        if attempts < 0:
            raise ValueError("Field-goal attempts cannot be less than blocked kicks")
        if attempts > 0:
            points.append((int(bucket.distance), attempts, int(bucket.made)))
    if not points:
        return None

    best: tuple[float, float, float] | None = None
    # Coarse deterministic grid; step sizes are finer than any chart cell so
    # the fit is stable without a numerical optimizer and stays reproducible.
    for steepness_milli in range(20, 251, 4):
        steepness = steepness_milli / 1000
        for midpoint_half in range(40, 162, 2):
            midpoint = midpoint_half / 2
            error = 0.0
            for distance, attempts, made in points:
                predicted = 1.0 / (1.0 + math.exp(steepness * (distance - midpoint)))
                error += attempts * (made / attempts - predicted) ** 2
            if best is None or error < best[0]:
                best = (error, steepness, midpoint)
    if best is None:
        return None
    return best[1], best[2]


def _pava_rate_at(
    curve: Sequence[tuple[int, float]], statistical_distance: int
) -> float:
    """Interpolate the pooled monotone source curve at one statistical distance."""
    for index, (left_distance, left_rate) in enumerate(curve):
        if statistical_distance < left_distance:
            return left_rate
        if index + 1 < len(curve):
            right_distance, right_rate = curve[index + 1]
            if statistical_distance < right_distance:
                span = right_distance - left_distance
                progress = (
                    (statistical_distance - left_distance) / span
                    if span > 0 else 0.0
                )
                return left_rate + (right_rate - left_rate) * progress
    return curve[-1][1]


def _sigmoid(value: float) -> float:
    """Return a numerically stable logistic sigmoid."""
    if value >= 0.0:
        return 1.0 / (1.0 + math.exp(-value))
    exp_value = math.exp(value)
    return exp_value / (1.0 + exp_value)


@dataclass(frozen=True)
class SourceSurvivalCurve:
    """A source-rate-calibrated logistic survival shape for field goals.

    Attributes:
        steepness: Logistic slope per statistical yard, at least
            ``FIELD_GOAL_MIN_SURVIVAL_STEEPNESS``.
        target_distance: Calibrated logistic midpoint in statistical yards.
        maximum_chart_distance: Longest chart cell supported by an observed
            make.  Probabilities beyond it are zero.
        curve: Pooled monotone source curve as ``(distance, rate)`` pairs.
    """

    steepness: float
    target_distance: float
    maximum_chart_distance: int
    curve: tuple[tuple[int, float], ...]

    def probability(self, chart_distance: int) -> float:
        """Return the source survival probability at one chart distance.

        Args:
            chart_distance: Yards from the line of scrimmage to the goal line.

        Returns:
            Probability in ``[0, 1]``, or ``0.0`` beyond observed make support.
        """
        if chart_distance > self.maximum_chart_distance:
            return 0.0
        statistical_distance = chart_distance + FIELD_GOAL_CHART_OFFSET
        probability = _sigmoid(
            self.steepness * (self.target_distance - statistical_distance)
        )
        if _pava_rate_at(self.curve, statistical_distance) >= 1.0:
            probability = 1.0
        return max(0.0, min(1.0, probability))


def field_goal_survival_curve(
    buckets: Sequence[Any],
) -> SourceSurvivalCurve | None:
    """Fit, calibrate, and clamp the source survival shape for field goals.

    The logistic fit is floored at ``FIELD_GOAL_MIN_SURVIVAL_STEEPNESS`` so a
    gently decaying source still has a usable shape, then its midpoint is
    shifted until the attempt-weighted mean matches the source make rate.
    Attempts beyond the longest observed make calibrate against zero because
    the chart cannot convert kicks past its observed support.

    Args:
        buckets: Observed field-goal attempts grouped by statistical distance.

    Returns:
        The calibrated curve, or ``None`` when the source has no usable
        attempts or cannot be fitted.

    Raises:
        ValueError: If blocked kicks exceed attempts.
    """
    curve = monotonic_field_goal_rates(buckets)
    fit = fit_field_goal_logistic(buckets)
    if not curve or fit is None:
        return None
    steepness = max(fit[0], FIELD_GOAL_MIN_SURVIVAL_STEEPNESS)
    midpoint = fit[1]

    usable_rows: list[tuple[int, int, int]] = []
    usable_total = 0
    made_total = 0
    made_distances: list[int] = []
    for bucket in buckets:
        distance = int(bucket.distance)
        attempts = int(bucket.attempts) - int(getattr(bucket, "blocked", 0) or 0)
        if attempts < 0:
            raise ValueError("Field-goal attempts cannot be less than blocked kicks")
        made = max(0, min(attempts, int(bucket.made)))
        if int(bucket.made) > 0:
            made_distances.append(distance)
        if attempts <= 0:
            continue
        usable_rows.append((distance - FIELD_GOAL_CHART_OFFSET, attempts, made))
        usable_total += attempts
        made_total += made
    if usable_total <= 0:
        return None

    maximum_statistical_distance = (
        max(made_distances) if made_distances else curve[-1][0]
    )
    maximum_chart_distance = (
        maximum_statistical_distance - FIELD_GOAL_CHART_OFFSET
    )
    source_rate = made_total / usable_total

    def probability(chart_distance: int, target_distance: float) -> float:
        if chart_distance > maximum_chart_distance:
            return 0.0
        statistical_distance = chart_distance + FIELD_GOAL_CHART_OFFSET
        value = _sigmoid(
            steepness * (target_distance - statistical_distance)
        )
        if _pava_rate_at(curve, statistical_distance) >= 1.0:
            value = 1.0
        return max(0.0, min(1.0, value))

    low, high = midpoint - 30.0, midpoint + 30.0
    for _ in range(70):
        middle = (low + high) / 2.0
        calibrated_mean = sum(
            attempts * probability(chart_distance, middle)
            for chart_distance, attempts, _ in usable_rows
        ) / usable_total
        if calibrated_mean > source_rate:
            high = middle
        else:
            low = middle
    target_distance = (low + high) / 2.0
    return SourceSurvivalCurve(
        steepness=steepness,
        target_distance=target_distance,
        maximum_chart_distance=maximum_chart_distance,
        curve=tuple(curve),
    )


def _reject_duplicate_json_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    """Build one JSON object while rejecting duplicate keys at any depth."""
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"Duplicate JSON key: {key}")
        result[key] = value
    return result


def load_single_step_exemptions(
    path: str | Path,
) -> dict[tuple[str, str], SingleStepExemption]:
    """Load and validate the reviewed single-step exemption configuration.

    Args:
        path: Path to the JSON configuration file.

    Returns:
        Mapping keyed by ``(season, team)``.

    Raises:
        ValueError: If the JSON, schema, records, or uniqueness fail validation.
        OSError: If the file cannot be read.
    """
    text = Path(path).read_text(encoding="utf-8")
    data = json.loads(text, object_pairs_hook=_reject_duplicate_json_keys)
    if not isinstance(data, dict) or set(data) != {"schema_version", "exemptions"}:
        raise ValueError(
            "Single-step exemption config requires exactly schema_version and exemptions"
        )
    schema_version = data["schema_version"]
    if type(schema_version) is not int or schema_version != 1:
        raise ValueError("Single-step exemption config schema_version must be 1")
    records = data["exemptions"]
    if not isinstance(records, list):
        raise TypeError("Single-step exemption config exemptions must be a list")

    loaded: dict[tuple[str, str], SingleStepExemption] = {}
    for record in records:
        exemption = SingleStepExemption.from_mapping(record)
        key = (exemption.season, exemption.team)
        if key in loaded:
            raise ValueError(
                f"Duplicate exemption for season {exemption.season} team {exemption.team}"
            )
        loaded[key] = exemption
    return loaded


def validate_single_step_exemption(
    exemption: SingleStepExemption,
    buckets: Sequence[Any] | None,
    *,
    season: str | None = None,
    team: str | None = None,
) -> str | None:
    """Validate one exemption against the observed source shape.

    Args:
        exemption: Reviewed exemption record.
        buckets: Source buckets for the same team, or None/empty when absent.
        season: Optional season directory name to compare with the record.
        team: Optional team directory name to compare with the record.

    Returns:
        ``None`` when valid, otherwise a stable failure code.
    """
    if season is not None and exemption.season != season:
        return "season_mismatch"
    if team is not None and exemption.team != team:
        return "team_mismatch"
    if not buckets:
        return "missing_source_buckets"
    if not is_single_step_source(buckets):
        return "not_single_step_source"
    if field_goal_source_shape_hash(buckets) != exemption.source_shape_sha256:
        return "stale_source_shape_hash"
    if exemption.source_shape != _SINGLE_STEP_SHAPE:
        return "unsupported_source_shape"
    return None
