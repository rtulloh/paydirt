"""Reusable qualification for generated field-goal chart columns.

The check is deliberately pure: callers pass a ``SpecialTeamsChart`` and an
optional baseline curve, and receive structured results plus a compact text
rendering. Engine probability math lives in :mod:`paydirt.play_resolver`; this
module only inspects chart shape and compares realized probabilities with a
reviewed target.
"""

from __future__ import annotations

import itertools
import math
from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

from .chart_loader import SpecialTeamsChart
from .fg_source_shape import (
    FIELD_GOAL_MAX_VALUE_SHARE,
    SingleStepExemption,
    field_goal_survival_curve,
    is_single_step_source,
    single_step_chart_threshold,
    validate_single_step_exemption,
)
from .play_resolver import chart_roll_weights, field_goal_make_probability

STATUS_PASS = "pass"
STATUS_FAIL = "fail"
STATUS_UNQUALIFIED = "unqualified"


@dataclass(frozen=True)
class FgQualificationThresholds:
    """Documented defaults for the field-goal qualification gate.

    The gate separates hard correctness defects from reviewed quality
    advisories.  No numeric field-goal cell may carry more than 40% of the
    chart's 216-combination dice mass unless a reviewed, hash-bound exemption
    matches a genuinely single-step source curve and every numeric cell in the
    column equals that source's longest-made chart threshold.  Flat runs are
    still compared with the team's own attempt data, so a faithful plateau
    passes when its source supports it.

    Args:
        min_plateau_length: Consecutive supported LOS distances with identical
            realized probability before a run is compared with its source span.
        min_plateau_attempts: Source attempts that must fall inside the span
            before its observed rate is treated as evidence.  Thinner spans are
            recorded as unverifiable, never defects.
        source_residual_report: Absolute residual at which a span that is still
            inside the source interval is recorded as a review advisory.  This
            never fails a column; it keeps large-but-unproven deviations
            visible, which is what the retired fixed-tolerance defect used to
            surface by accident.
        confidence_level: Two-sided coverage of the exact Clopper-Pearson
            interval used to decide whether a run agrees with its source span.
            A fixed residual cannot be right for both 4 and 80 attempts: 0.15
            is far too tight at n=4 and far too loose at n=80, and because the
            span width is drawn by the chart itself a fixed residual also lets
            a column choose the sample it is judged on.
        baseline_tolerance: Allowed absolute residual against a supplied
            reviewed target curve before the distance fails qualification.
        proto_sentinel_max_value: Values at or below this are reported as
            short-sentinel advisories when they dominate the numeric mass.
        proto_sentinel_share: Share of numeric dice mass that makes a
            short-sentinel advisory worth reporting.
        realized_shelf_expected_drop: Expected source survival drop across a
            flat run's span at which the run is a hard defect.  A non-saturated
            plateau cannot stay flat across a span whose own source shape
            decays by at least this much.
        realized_shelf_max_probability: Realized probability below which a
            plateau is judged as a shelf.  At or above this level the run is
            treated as saturation rather than shelving.
    """

    min_plateau_length: int = 4
    min_plateau_attempts: int = 3
    source_residual_report: float = 0.15
    confidence_level: float = 0.95
    baseline_tolerance: float = 0.10
    proto_sentinel_max_value: int = 6
    proto_sentinel_share: float = 0.20
    realized_shelf_expected_drop: float = 0.12
    realized_shelf_max_probability: float = 0.90

    def __post_init__(self) -> None:
        if self.min_plateau_length < 2:
            raise ValueError("min_plateau_length must be at least 2")
        if self.min_plateau_attempts < 1:
            raise ValueError("min_plateau_attempts must be at least 1")
        for name in (
            "source_residual_report",
            "baseline_tolerance",
            "proto_sentinel_share",
            "realized_shelf_expected_drop",
            "realized_shelf_max_probability",
        ):
            value = getattr(self, name)
            if not 0.0 <= value <= 1.0:
                raise ValueError(f"{name} must be between 0 and 1")
        if not 0.0 < self.confidence_level < 1.0:
            raise ValueError("confidence_level must be strictly between 0 and 1")
        if self.proto_sentinel_max_value < 0:
            raise ValueError("proto_sentinel_max_value cannot be negative")


@dataclass(frozen=True)
class QualificationDefect:
    """One failed qualification condition."""

    code: str
    message: str
    details: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "code": self.code,
            "message": self.message,
            "details": dict(self.details),
        }


@dataclass(frozen=True)
class ProbabilityPlateau:
    """A run of supported LOS distances sharing one realized probability."""

    start_los: int
    end_los: int
    length: int
    probability: float

    def to_dict(self) -> dict[str, Any]:
        return {
            "start_los": self.start_los,
            "end_los": self.end_los,
            "length": self.length,
            "probability": self.probability,
        }


@dataclass(frozen=True)
class BaselineComparison:
    """Per-distance comparison against a supplied target curve."""

    los_distance: int
    target: float
    realized: float
    residual: float
    ratio: float | None
    verdict: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "los_distance": self.los_distance,
            "target": self.target,
            "realized": self.realized,
            "residual": self.residual,
            "ratio": self.ratio,
            "verdict": self.verdict,
        }


@dataclass(frozen=True)
class FieldGoalChartQualification:
    """Structured result of qualifying one generated field-goal column."""

    status: str
    passed: bool
    thresholds: FgQualificationThresholds
    distinct_numeric_values: tuple[int, ...]
    numeric_mass: int
    total_chart_mass: int
    max_single_value: int | None
    max_single_value_mass: int
    max_single_value_share: float
    max_single_value_share_of_numeric_mass: float
    numeric_mass_by_value: tuple[tuple[int, int], ...]
    realized_probabilities: dict[int, float]
    plateaus: tuple[ProbabilityPlateau, ...]
    defects: tuple[QualificationDefect, ...]
    baseline_comparisons: tuple[BaselineComparison, ...]
    uncovered_baseline_distances: tuple[int, ...]
    baseline_status: str
    advisories: tuple[QualificationDefect, ...] = ()
    source_make_rate: float | None = None
    observed_floor: int | None = None
    max_value_share_cap: float = FIELD_GOAL_MAX_VALUE_SHARE
    max_value_exemption: dict[str, Any] = field(default_factory=dict)
    suppressed_plateaus: tuple[ProbabilityPlateau, ...] = ()
    suppressed_proto_sentinel: dict[str, Any] = field(default_factory=dict)
    target_vs_realized: tuple[BaselineComparison, ...] = ()
    source_span_checks: tuple[dict[str, Any], ...] = ()

    def to_dict(self) -> dict[str, Any]:
        return {
            "status": self.status,
            "passed": self.passed,
            "thresholds": {
                "min_plateau_length": self.thresholds.min_plateau_length,
                "min_plateau_attempts": self.thresholds.min_plateau_attempts,
                "source_residual_report": self.thresholds.source_residual_report,
                "confidence_level": self.thresholds.confidence_level,
                "baseline_tolerance": self.thresholds.baseline_tolerance,
                "proto_sentinel_max_value": self.thresholds.proto_sentinel_max_value,
                "proto_sentinel_share": self.thresholds.proto_sentinel_share,
                "realized_shelf_expected_drop": self.thresholds.realized_shelf_expected_drop,
                "realized_shelf_max_probability": self.thresholds.realized_shelf_max_probability,
            },
            "distinct_numeric_values": list(self.distinct_numeric_values),
            "numeric_mass": self.numeric_mass,
            "total_chart_mass": self.total_chart_mass,
            "max_single_value": self.max_single_value,
            "max_single_value_mass": self.max_single_value_mass,
            "max_single_value_share": self.max_single_value_share,
            "max_single_value_share_of_numeric_mass": self.max_single_value_share_of_numeric_mass,
            "numeric_mass_by_value": dict(self.numeric_mass_by_value),
            "realized_probabilities": dict(self.realized_probabilities),
            "plateaus": [plateau.to_dict() for plateau in self.plateaus],
            "defects": [defect.to_dict() for defect in self.defects],
            "baseline_comparisons": [comparison.to_dict() for comparison in self.baseline_comparisons],
            "uncovered_baseline_distances": list(self.uncovered_baseline_distances),
            "baseline_status": self.baseline_status,
            "source_make_rate": self.source_make_rate,
            "observed_floor": self.observed_floor,
            "max_value_share_cap": self.max_value_share_cap,
            "max_value_exemption": dict(self.max_value_exemption),
            "suppressed_plateaus": [plateau.to_dict() for plateau in self.suppressed_plateaus],
            "suppressed_proto_sentinel": dict(self.suppressed_proto_sentinel),
            "target_vs_realized": [comparison.to_dict() for comparison in self.target_vs_realized],
            "advisories": [advisory.to_dict() for advisory in self.advisories],
            "source_span_checks": [dict(check) for check in self.source_span_checks],
        }

    def render_text(self) -> str:
        """Render a compact human-readable report."""
        lines = [f"FIELD GOAL CHART QUALIFICATION: {self.status.upper()}"]
        if not self.distinct_numeric_values:
            lines.append("No numeric field-goal cells; column is unqualified.")
            if self.defects:
                lines.append("Defects:")
                lines.extend(f"  - {defect.code}: {defect.message}" for defect in self.defects)
            if self.baseline_status != "not_provided":
                lines.append(f"Baseline: {self.baseline_status}")
            if self.uncovered_baseline_distances:
                uncovered = ", ".join(str(value) for value in self.uncovered_baseline_distances)
                lines.append(f"  UNQUALIFIED distances without baseline coverage: {uncovered}")
            return "\n".join(lines)

        values = ", ".join(str(value) for value in self.distinct_numeric_values)
        lines.append(
            f"numeric_values={len(self.distinct_numeric_values)} [{values}] "
            f"numeric_mass={self.numeric_mass}/{self.total_chart_mass}"
        )
        if self.max_single_value is not None:
            lines.append(
                f"max_single_value={self.max_single_value} "
                f"mass={self.max_single_value_mass}/{self.total_chart_mass} "
                f"share={self.max_single_value_share:.1%} of total "
                f"({self.max_single_value_share_of_numeric_mass:.1%} of numeric) "
                f"cap={self.max_value_share_cap:.1%}"
            )
        if self.source_make_rate is not None:
            lines.append(f"source_make_rate={self.source_make_rate:.1%}")
        if self.observed_floor is not None:
            lines.append(
                f"observed_floor=LOS {self.observed_floor} "
                "(plateaus below this distance are suppressed: no observed attempts)"
            )
        if self.max_value_exemption:
            lines.append(
                "max_value_exemption="
                f"{self.max_value_exemption.get('code', 'exempt')} "
                f"cell={self.max_value_exemption.get('value')} "
                f"share={self.max_value_exemption.get('share', 0.0):.1%} "
                f"source_shape={self.max_value_exemption.get('source_shape')} "
                f"sha256={self.max_value_exemption.get('source_shape_sha256')} "
                f"review={self.max_value_exemption.get('review_reference')}"
            )
        if self.realized_probabilities:
            probabilities = tuple(self.realized_probabilities.values())
            first = min(self.realized_probabilities)
            last = max(self.realized_probabilities)
            lines.append(
                f"realized_LOS={first}-{last} "
                f"min={min(probabilities):.3f} max={max(probabilities):.3f}"
            )
            by_los = " ".join(
                f"LOS {los}={self.realized_probabilities[los]:.3f}"
                for los in sorted(self.realized_probabilities)
            )
            lines.append(f"realized_p_make_by_los: {by_los}")
        if self.plateaus:
            for plateau in self.plateaus:
                lines.append(
                    f"plateau LOS {plateau.start_los}-{plateau.end_los} "
                    f"length={plateau.length} p={plateau.probability:.3f}"
                )
        if self.suppressed_plateaus:
            for plateau in self.suppressed_plateaus:
                lines.append(
                    f"suppressed plateau LOS {plateau.start_los}-{plateau.end_los} "
                    f"length={plateau.length} p={plateau.probability:.3f} "
                    "(below observed floor)"
                )
        if self.suppressed_proto_sentinel:
            lines.append(
                "suppressed proto-sentinel="
                f"{self.suppressed_proto_sentinel.get('value')} "
                f"share={self.suppressed_proto_sentinel.get('share_of_numeric_mass', 0.0):.1%} "
                "(below observed floor)"
            )
        failing_spans = [
            check for check in self.source_span_checks if check.get("verdict") == "deviates"
        ]
        if failing_spans:
            lines.append("Plateaus checked against the team's own attempts:")
            for check in failing_spans:
                interval = check.get("source_interval")
                bounds = (
                    f"source_interval={interval[0]:.3f}-{interval[1]:.3f} "
                    if interval
                    else ""
                )
                lines.append(
                    f"  LOS {check['start_los']}-{check['end_los']}: "
                    f"chart={check['realized']:.3f} "
                    f"source={check['source_rate']:.3f} "
                    f"attempts={check['source_attempts']} "
                    f"{bounds}"
                    f"residual={check['residual']:+.3f} DEVIATES"
                )
        if self.defects:
            lines.append("Defects:")
            lines.extend(f"  - {defect.code}: {defect.message}" for defect in self.defects)
        else:
            lines.append("No correctness defects found.")
        if self.advisories:
            lines.append("Advisories (reviewed quality notes, never failing):")
            lines.extend(f"  - {advisory.code}: {advisory.message}" for advisory in self.advisories)
        if self.baseline_status != "not_provided":
            lines.append(
                f"Baseline: {self.baseline_status} "
                f"(tolerance {self.thresholds.baseline_tolerance:.3f})"
            )
            for comparison in self.baseline_comparisons:
                ratio = "n/a" if comparison.ratio is None else f"{comparison.ratio:.2f}x"
                lines.append(
                    f"  LOS {comparison.los_distance}: target={comparison.target:.3f} "
                    f"realized={comparison.realized:.3f} "
                    f"residual={comparison.residual:+.3f} ratio={ratio} "
                    f"{comparison.verdict}"
                )
            if self.uncovered_baseline_distances:
                uncovered = ", ".join(str(value) for value in self.uncovered_baseline_distances)
                lines.append(f"  UNQUALIFIED distances without baseline coverage: {uncovered}")
        return "\n".join(lines)

    def render_compact(self) -> str:
        """Render one line per team for cohort summaries."""
        if not self.distinct_numeric_values:
            return f"{self.status}: no numeric field-goal cells"
        defects = ", ".join(defect.code for defect in self.defects) or "none"
        advisories = ", ".join(advisory.code for advisory in self.advisories) or "none"
        return (
            f"{self.status}: distinct={len(self.distinct_numeric_values)} "
            f"max_value={self.max_single_value} "
            f"mass={self.max_single_value_mass}/{self.total_chart_mass} "
            f"max_share={self.max_single_value_share:.1%} "
            f"LOS={min(self.realized_probabilities)}-{max(self.realized_probabilities)} "
            f"defects={defects} advisories={advisories}"
        )


def _numeric_mass_by_value(
    field_goal: Mapping[int, str], weights: Mapping[int, int]
) -> Counter[int]:
    """Count chart-dice mass for cells that parse as numeric make distances."""
    mass: Counter[int] = Counter()
    for roll, cell in field_goal.items():
        try:
            value = int(str(cell).strip())
        except (TypeError, ValueError):
            continue
        mass[value] += int(weights.get(roll, 0))
    return mass


def _dependency_data(
    special_teams_chart: SpecialTeamsChart,
    thresholds: FgQualificationThresholds,
    baseline: Mapping[int | str, float] | None,
    start: int | None = None,
) -> tuple[dict[int, float], Counter[int], int, int, dict[int, float] | None]:
    """Collect pure chart facts used by the public qualification function.

    ``start`` widens the sampled LOS range below the smallest numeric cell.  A
    column whose rows all hold the same value converts every shorter kick, so
    the flat region below that value is part of the curve and must be sampled;
    keying the range off the numeric values alone would miss it entirely.
    """
    field_goal = getattr(special_teams_chart, "field_goal", None)
    if not isinstance(field_goal, Mapping):
        field_goal = {}

    weights = chart_roll_weights()
    total_chart_mass = sum(weights.values())
    mass_by_value = _numeric_mass_by_value(field_goal, weights)
    numeric_values = tuple(sorted(mass_by_value))
    realized: dict[int, float] = {}
    if numeric_values:
        # Always sample from the low end: a column whose rows all clear a short
        # kick converts every kick below its smallest value, and that span is
        # part of the curve whether or not the source reports an attempt there.
        first = min(numeric_values[0], start if start is not None else 1)
        for los_distance in range(max(1, first), numeric_values[-1] + 1):
            probability = field_goal_make_probability(special_teams_chart, los_distance)
            if probability is not None:
                realized[los_distance] = probability

    normalized_baseline: dict[int, float] | None = None
    if baseline is not None:
        normalized_baseline = {}
        for key, value in baseline.items():
            try:
                distance = int(key)
            except (TypeError, ValueError) as error:
                raise ValueError(f"Baseline distance must be an integer, got {key!r}") from error
            try:
                probability = float(value)
            except (TypeError, ValueError) as error:
                raise ValueError(
                    f"Baseline probability for LOS {distance} must be numeric"
                ) from error
            if not 0.0 <= probability <= 1.0:
                raise ValueError(
                    f"Baseline probability for LOS {distance} must be between 0 and 1"
                )
            normalized_baseline[distance] = probability

    return realized, mass_by_value, numeric_values, total_chart_mass, normalized_baseline


def _mishap_families(field_goal: Mapping[int, str], weights: Mapping[int, int]) -> dict[str, Any]:
    """Classify field-goal mishap families by chart-dice mass.

    Penalties are counted separately: a penalty rerolls the kick, so it cannot
    stand in for the block-or-fumble variety the charts are meant to carry.
    """
    families = {"block": 0, "fumble": 0}
    penalty_mass = 0
    penalty_cells = 0
    for roll, cell in field_goal.items():
        text = str(cell or "").strip().upper()
        weight = int(weights.get(roll, 0))
        if text.startswith(("BK", "BLK")):
            families["block"] += weight
        elif text.startswith("F"):
            families["fumble"] += weight
        elif text.startswith(("OFF", "DEF")):
            penalty_mass += weight
            penalty_cells += 1
    return {
        "families": families,
        "missing_families": [name for name, mass in families.items() if not mass],
        "penalty_mass": penalty_mass,
        "penalty_cells": penalty_cells,
    }


def _plateaus(
    realized: Mapping[int, float], minimum_length: int
) -> tuple[ProbabilityPlateau, ...]:
    distances = sorted(realized)
    runs: list[ProbabilityPlateau] = []
    start = previous = distances[0]
    for distance in distances[1:]:
        if realized[distance] == realized[previous]:
            previous = distance
            continue
        length = previous - start + 1
        if length >= minimum_length:
            runs.append(ProbabilityPlateau(start, previous, length, realized[start]))
        start = previous = distance
    length = previous - start + 1
    if length >= minimum_length:
        runs.append(ProbabilityPlateau(start, previous, length, realized[start]))
    return tuple(runs)


def _field_goal_cells(special_teams_chart: SpecialTeamsChart) -> Mapping[int, str]:
    field_goal = getattr(special_teams_chart, "field_goal", None)
    return field_goal if isinstance(field_goal, Mapping) else {}


def _numeric_chart_values(cells: Mapping[int, str]) -> tuple[int, ...]:
    """Return every numeric cell value in a field-goal column."""
    values: list[int] = []
    for cell in cells.values():
        try:
            values.append(int(str(cell).strip()))
        except (TypeError, ValueError):
            continue
    return tuple(values)


def _span_rate(
    source_buckets: Sequence[Any] | None, first: int, last: int
) -> tuple[float | None, int]:
    """Return the observed make rate over a chart-distance span and its attempts."""
    if not source_buckets:
        return None, 0
    attempts = 0
    made = 0
    for bucket in source_buckets:
        distance = int(getattr(bucket, "distance", 0) or 0)
        count = int(getattr(bucket, "attempts", 0) or 0) - int(getattr(bucket, "blocked", 0) or 0)
        if count <= 0:
            continue
        if first <= distance - 17 <= last:
            attempts += count
            made += min(count, int(getattr(bucket, "made", 0) or 0))
    return (made / attempts if attempts else None), attempts


def _binomial_tail(k: int, n: int, p: float) -> float:
    """Return ``P(X <= k)`` for ``X ~ Binomial(n, p)``."""
    return sum(math.comb(n, i) * p**i * (1 - p) ** (n - i) for i in range(k + 1))


def _exact_binomial_interval(
    made: int, attempts: int, confidence_level: float
) -> tuple[float, float]:
    """Return the two-sided Clopper-Pearson interval for an observed rate.

    Inverting the binomial tail distribution is exact at every sample size,
    including the handful of attempts most historical kicking books contain.
    A continuity correction is applied at the observed count so the boundary
    values themselves fall inside the interval.

    Args:
        made: Attempts converted inside the span.
        attempts: Attempts recorded inside the span.
        confidence_level: Two-sided coverage, for example ``0.95``.

    Returns:
        ``(lower, upper)`` bounds on the conversion rate.  A span with no
        attempts returns the uninformative ``(0.0, 1.0)``.
    """
    if attempts <= 0:
        return 0.0, 1.0
    made = max(0, min(made, attempts))
    alpha = 1.0 - confidence_level
    lower_tail = alpha / 2.0
    upper_tail = 1.0 - alpha / 2.0

    if made == 0:
        lower = 0.0
    else:
        # P(X <= made-1 | p) decreases in p; solve for the upper-tail cutoff.
        low, high = 0.0, 1.0
        for _ in range(200):
            middle = (low + high) / 2.0
            if _binomial_tail(made - 1, attempts, middle) > upper_tail:
                low = middle
            else:
                high = middle
        lower = (low + high) / 2.0

    if made == attempts:
        upper = 1.0
    else:
        # P(X <= made | p) decreases in p; solve for the lower-tail cutoff.
        low, high = 0.0, 1.0
        for _ in range(200):
            middle = (low + high) / 2.0
            if _binomial_tail(made, attempts, middle) > lower_tail:
                low = middle
            else:
                high = middle
        upper = (low + high) / 2.0

    return lower, upper


def _inverted_distances(realized: Mapping[int, float], start: int) -> tuple[int, ...]:
    """Return LOS distances where make probability rises as distance grows."""
    distances = [distance for distance in sorted(realized) if distance >= start]
    return tuple(
        later
        for earlier, later in itertools.pairwise(distances)
        if realized[later] > realized[earlier] + 1e-12
    )


def qualify_field_goal_chart(
    special_teams_chart: SpecialTeamsChart,
    baseline: Mapping[int | str, float] | None = None,
    thresholds: FgQualificationThresholds | None = None,
    *,
    source_make_rate: float | None = None,
    observed_floor: int | None = None,
    source_buckets: Sequence[Any] | None = None,
    single_step_exemption: SingleStepExemption | None = None,
    season: str | None = None,
    team: str | None = None,
) -> FieldGoalChartQualification:
    """Qualify one generated field-goal column against correctness properties.

    The gate answers one question: is this column *wrong*?  It rejects a
    numeric cell carrying more than 40% of the chart's dice mass unless the
    supplied reviewed exemption matches a single-step source curve, while
    retaining source-span plateau checks.  It reports the maximum single-value
    share and realized P(make) by LOS for review.

    Args:
        special_teams_chart: Chart whose ``field_goal`` mapping is inspected.
        baseline: Optional reviewed target curve keyed by LOS-to-goal distance.
            Distances in the chart's supported range that are absent from the
            baseline are reported as unqualified, never as passes.
        thresholds: Optional documented threshold overrides.
        source_make_rate: Observed field-goal make rate for this team, reported
            for review.  It never exempts a concentrated column.
        observed_floor: Shortest LOS distance with a recorded attempt.
        source_buckets: Optional ``FieldGoalDistanceStats`` attempts.  When
            supplied, a long flat run is compared with the team's own observed
            rate over the same span, so a faithful plateau passes and a
            contradicting one fails.
        single_step_exemption: Optional reviewed exemption for a genuinely
            single-step source shape.  It is accepted only when its season,
            team, shape, and SHA-256 digest match the supplied source buckets.
        season: Season label for exemption validation.
        team: Team directory name for exemption validation.

    Returns:
        A structured qualification result.  ``status`` is ``pass``, ``fail`` or
        ``unqualified``; only ``pass`` sets ``passed`` to True.  ``defects`` hold
        correctness failures and ``advisories`` hold reviewed quality notes that
        never fail a chart on their own.
    """
    thresholds = thresholds or FgQualificationThresholds()
    if source_make_rate is not None and not 0.0 <= source_make_rate <= 1.0:
        raise ValueError("source_make_rate must be between 0 and 1")
    if observed_floor is not None and observed_floor < 0:
        raise ValueError("observed_floor cannot be negative")
    if single_step_exemption is not None:
        if not isinstance(single_step_exemption, SingleStepExemption):
            raise ValueError("single_step_exemption must be a SingleStepExemption")
        if season is None or team is None:
            raise ValueError(
                "season and team are required when applying a single-step exemption"
            )
    if observed_floor is None and source_buckets:
        recorded = [
            int(getattr(bucket, "distance", 0) or 0) - 17
            for bucket in source_buckets
            if int(getattr(bucket, "attempts", 0) or 0) > 0
        ]
        if recorded:
            observed_floor = min(recorded)
    realized, mass_by_value, numeric_values, total_chart_mass, normalized_baseline = (
        _dependency_data(special_teams_chart, thresholds, baseline, start=1)
    )

    if not numeric_values:
        return FieldGoalChartQualification(
            status=STATUS_UNQUALIFIED,
            passed=False,
            thresholds=thresholds,
            distinct_numeric_values=(),
            numeric_mass=0,
            total_chart_mass=total_chart_mass,
            max_single_value=None,
            max_single_value_mass=0,
            max_single_value_share=0.0,
            max_single_value_share_of_numeric_mass=0.0,
            numeric_mass_by_value=(),
            realized_probabilities={},
            plateaus=(),
            defects=(),
            baseline_comparisons=(),
            uncovered_baseline_distances=(),
            baseline_status="not_provided" if normalized_baseline is None else "unqualified",
            source_make_rate=source_make_rate,
            observed_floor=observed_floor,
            max_value_share_cap=FIELD_GOAL_MAX_VALUE_SHARE,
            target_vs_realized=(),
        )

    numeric_mass = sum(mass_by_value.values())
    max_value, max_mass = max(mass_by_value.items(), key=lambda item: (item[1], -item[0]))
    max_share = max_mass / total_chart_mass if total_chart_mass else 0.0
    max_numeric_share = max_mass / numeric_mass if numeric_mass else 0.0

    defects: list[QualificationDefect] = []
    advisories: list[QualificationDefect] = []
    cells = _field_goal_cells(special_teams_chart)

    valid_exemption: SingleStepExemption | None = None
    if single_step_exemption is not None:
        reason = validate_single_step_exemption(
            single_step_exemption,
            source_buckets,
            season=season,
            team=team,
        )
        if reason is None:
            threshold = single_step_chart_threshold(source_buckets)
            chart_values = _numeric_chart_values(cells)
            if threshold is None or threshold < 1:
                reason = "invalid_single_step_threshold"
            elif any(value != threshold for value in chart_values):
                reason = "chart_not_flat_single_step"
            else:
                valid_exemption = single_step_exemption
        if reason is not None:
            chart_values = _numeric_chart_values(cells)
            threshold = (
                single_step_chart_threshold(source_buckets)
                if source_buckets
                else None
            )
            details: dict[str, Any] = {
                "reason": reason,
                "season": single_step_exemption.season,
                "team": single_step_exemption.team,
                "source_shape": single_step_exemption.source_shape,
                "source_shape_sha256": single_step_exemption.source_shape_sha256,
                "review_reference": single_step_exemption.review_reference,
            }
            if reason == "chart_not_flat_single_step":
                details["expected_numeric_value"] = threshold
                details["chart_numeric_values"] = sorted(set(chart_values))
            defects.append(
                QualificationDefect(
                    code="invalid_single_step_exemption",
                    message=(
                        "reviewed single-step exemption does not match this source "
                        f"or column: {reason}"
                    ),
                    details=details,
                )
            )

    # --- Hard defects: integrity of the column itself -----------------------
    zero_mass = mass_by_value.get(0, 0)
    if 0 in mass_by_value:
        defects.append(
            QualificationDefect(
                code="zero_numeric_value",
                message=(
                    "field-goal column contains zero numeric cell(s) carrying "
                    f"{zero_mass}/{numeric_mass} numeric mass; minimum positive "
                    "chart value is 1"
                ),
                details={"value": 0, "mass": zero_mass},
            )
        )

    blank_rolls = sorted(
        roll for roll, cell in cells.items() if not str(cell or "").strip()
    )
    if blank_rolls:
        defects.append(
            QualificationDefect(
                code="blank_cell",
                message=(
                    f"field-goal column has {len(blank_rolls)} blank cell(s) on rolls "
                    f"{blank_rolls[:6]}; every roll must carry a result"
                ),
                details={"rolls": blank_rolls},
            )
        )

    # --- Mishap coverage ----------------------------------------------------
    # Source-recorded blocks are outcomes, so dropping them is a defect.  The
    # bare presence of both mishap families is design intent, not evidence:
    # released data omits one family widely, so an absence is only advisory.
    mishap = _mishap_families(cells, chart_roll_weights())
    source_blocked = sum(
        int(getattr(bucket, "blocked", 0) or 0) for bucket in (source_buckets or ())
    )
    if source_blocked > 0 and not mishap["families"]["block"]:
        defects.append(
            QualificationDefect(
                code="source_blocks_omitted",
                message=(
                    f"source records {source_blocked} blocked field goal(s) but the "
                    "column has no block result"
                ),
                details={
                    "source_blocked": source_blocked,
                    "chart_block_cells": 0,
                    "chart_block_mass": 0,
                },
            )
        )
    if mishap["missing_families"]:
        advisories.append(
            QualificationDefect(
                code="no_mishap_result",
                message=(
                    "field-goal column carries no block or fumble result: "
                    f"missing {', '.join(mishap['missing_families'])}"
                ),
                details={
                    "missing_families": mishap["missing_families"],
                    "block_mass": mishap["families"]["block"],
                    "fumble_mass": mishap["families"]["fumble"],
                    "penalty_cells": mishap["penalty_cells"],
                    "penalty_mass": mishap["penalty_mass"],
                    "source_blocked": source_blocked,
                },
            )
        )

    # A longer threshold must never convert a shorter kick while a shorter one
    # A longer threshold must never convert a shorter kick while a shorter one
    # fails a longer kick: make probability cannot increase with distance.
    inversion_floor = observed_floor if observed_floor is not None else min(numeric_values)
    inverted = _inverted_distances(realized, inversion_floor)
    if inverted:
        first_bad = inverted[0]
        defects.append(
            QualificationDefect(
                code="inverted_curve",
                message=(
                    f"realized make probability rises with distance at "
                    f"{len(inverted)} LOS value(s), starting at LOS {first_bad}"
                ),
                details={
                    "distances": list(inverted[:12]),
                    "los_distance": first_bad,
                    "realized": realized.get(first_bad),
                },
            )
        )

    # --- Source faithfulness: plateaus judged against the team's own attempts
    # When the source reports a shortest attempt, only distances from that floor
    # up are modelled kicking situations; below it the chart converts every kick
    # by construction and a run there says nothing.  Without a floor the whole
    # sampled range is in play, because a column whose rows all share one value
    # genuinely converts every kick up to that value.
    minimum_numeric = numeric_values[0]
    plateaus = _plateaus(realized, thresholds.min_plateau_length) if realized else ()
    suppressed_plateaus: list[ProbabilityPlateau] = []
    span_checks: list[dict[str, Any]] = []
    if observed_floor is None:
        # Every row clears any kick shorter than the shortest numeric cell, so a
        # run that ends there is structural and says nothing about shape.  A run
        # that continues past that point is reported over the whole span.
        plateaus = tuple(
            plateau for plateau in plateaus if plateau.end_los > minimum_numeric
        )
    else:
        retained: list[ProbabilityPlateau] = []
        for plateau in plateaus:
            # A run wholly below the floor is unreachable and recorded separately.
            if plateau.end_los < observed_floor:
                suppressed_plateaus.append(plateau)
                continue
            start = max(plateau.start_los, observed_floor)
            length = plateau.end_los - start + 1
            if length < thresholds.min_plateau_length:
                continue
            retained.append(
                ProbabilityPlateau(start, plateau.end_los, length, plateau.probability)
            )
        plateaus = tuple(retained)

    source_survival = None
    if source_buckets and not is_single_step_source(source_buckets):
        source_survival = field_goal_survival_curve(source_buckets)

    for plateau in plateaus:
        check: dict[str, Any] = {
            "start_los": plateau.start_los,
            "end_los": plateau.end_los,
            "length": plateau.length,
            "realized": plateau.probability,
        }
        observed_rate, attempts = _span_rate(source_buckets, plateau.start_los, plateau.end_los)
        check["source_attempts"] = attempts
        check["source_rate"] = observed_rate
        if observed_rate is None or attempts < thresholds.min_plateau_attempts:
            # Recorded for review but not surfaced: every team has several short
            # spans too thin to judge, and listing them buries the real findings.
            check["verdict"] = "unverifiable"
        else:
            made = round(observed_rate * attempts)
            lower, upper = _exact_binomial_interval(
                made, attempts, thresholds.confidence_level
            )
            residual = plateau.probability - observed_rate
            check["residual"] = residual
            check["source_interval"] = [lower, upper]
            # The span is a property of the chart -- a different column draws the
            # plateau at a different width and so is judged on a different sample.
            # A fixed residual therefore rewards columns that happen to pick a
            # lucky subset, and condemns ones that pick an unlucky one.  Require
            # the chart to fall inside the interval the source span actually
            # supports at that span's own sample size.
            inside = lower <= plateau.probability <= upper
            if inside:
                check["verdict"] = "faithful"
                if abs(residual) > thresholds.source_residual_report:
                    # Too few attempts to call this wrong, but too large to
                    # ignore.  Reviewed, never failing.
                    advisories.append(
                        QualificationDefect(
                            code="span_residual_unproven",
                            message=(
                                f"flat run at {plateau.probability:.3f} across LOS "
                                f"{plateau.start_los}-{plateau.end_los} vs "
                                f"{made}/{attempts} in the source ({residual:+.3f}); "
                                f"only {attempts} attempts, so this is inside the "
                                "interval the source can support"
                            ),
                            details={**plateau.to_dict(),
                                     "source_rate": observed_rate,
                                     "source_attempts": attempts,
                                     "residual": residual,
                                     "source_interval": [lower, upper]},
                        )
                    )
            else:
                check["verdict"] = "deviates"
                defects.append(
                    QualificationDefect(
                        code="plateau_deviates_from_source",
                        message=(
                            f"realized probability is flat at {plateau.probability:.3f} across "
                            f"LOS {plateau.start_los}-{plateau.end_los} but the team made "
                            f"{made}/{attempts} over that span "
                            f"(95% interval {lower:.3f}-{upper:.3f}, "
                            f"residual {residual:+.3f})"
                        ),
                        details={**plateau.to_dict(), "source_rate": observed_rate,
                                 "source_attempts": attempts, "residual": residual,
                                 "source_interval": [lower, upper]},
                    )
                )
        if (
            source_survival is not None
            and plateau.probability < thresholds.realized_shelf_max_probability
        ):
            expected_start = source_survival.probability(plateau.start_los)
            expected_end = source_survival.probability(plateau.end_los)
            expected_slide = expected_start - expected_end
            check["source_shape_expected_start"] = expected_start
            check["source_shape_expected_end"] = expected_end
            check["source_shape_expected_slide"] = expected_slide
            if expected_slide >= thresholds.realized_shelf_expected_drop:
                defects.append(
                    QualificationDefect(
                        code="realized_shelf_against_source_curve",
                        message=(
                            f"realized probability is flat at {plateau.probability:.3f} "
                            f"across LOS {plateau.start_los}-{plateau.end_los}, but the "
                            f"team's source curve expects a {expected_slide:.3f} drop "
                            f"({expected_start:.3f} -> {expected_end:.3f}) over that span"
                        ),
                        details={
                            **plateau.to_dict(),
                            "expected_start": expected_start,
                            "expected_end": expected_end,
                            "expected_slide": expected_slide,
                            "threshold": thresholds.realized_shelf_expected_drop,
                        },
                    )
                )
        span_checks.append(check)

    # --- Hard defect: one numeric cell may not carry the whole column -------
    max_value_exemption: dict[str, Any] = {}
    if max_share > FIELD_GOAL_MAX_VALUE_SHARE + 1e-12:
        if valid_exemption is not None:
            threshold = single_step_chart_threshold(source_buckets)
            max_value_exemption = {
                "code": "reviewed_single_step_source",
                "value": max_value,
                "mass": max_mass,
                "share": max_share,
                "cap": FIELD_GOAL_MAX_VALUE_SHARE,
                "chart_mass": total_chart_mass,
                "chart_numeric_value": threshold,
                "source_shape": valid_exemption.source_shape,
                "source_shape_sha256": valid_exemption.source_shape_sha256,
                "review_reference": valid_exemption.review_reference,
                "reason": (
                    "The reviewed source curve is single-step and every numeric "
                    "cell matches its longest-made chart threshold, so the flat "
                    "column is the faithful representation and exceeds the normal "
                    "value cap."
                ),
            }
        else:
            defects.append(
                QualificationDefect(
                    code="dominant_numeric_value",
                    message=(
                        f"numeric cell {max_value} holds {max_share:.1%} of chart dice mass "
                        f"({max_mass}/{total_chart_mass}), above the "
                        f"{FIELD_GOAL_MAX_VALUE_SHARE:.0%} single-value cap"
                    ),
                    details={
                        "value": max_value,
                        "mass": max_mass,
                        "share": max_share,
                        "chart_mass": total_chart_mass,
                        "cap": FIELD_GOAL_MAX_VALUE_SHARE,
                    },
                )
            )

    suppressed_proto_sentinel: dict[str, Any] = {}
    small_values = [
        (value, mass)
        for value, mass in mass_by_value.items()
        if value <= thresholds.proto_sentinel_max_value
    ]
    if small_values:
        sentinel_value, sentinel_mass = max(small_values, key=lambda item: (item[1], -item[0]))
        sentinel_share = sentinel_mass / numeric_mass if numeric_mass else 0.0
        if observed_floor is not None and sentinel_value < observed_floor:
            suppressed_proto_sentinel = {
                "value": sentinel_value,
                "mass": sentinel_mass,
                "share_of_numeric_mass": sentinel_share,
                "observed_floor": observed_floor,
                "reason": (
                    "The short value sits below the shortest observed attempt, so it "
                    "is an unreachable chip-shot tail rather than a modeled plateau."
                ),
            }
        elif sentinel_share >= thresholds.proto_sentinel_share:
            advisories.append(
                QualificationDefect(
                    code="proto_sentinel_dominance",
                    message=(
                        f"small value {sentinel_value} carries {sentinel_share:.1%} of "
                        f"numeric dice mass ({sentinel_mass}/{numeric_mass})"
                    ),
                    details={
                        "value": sentinel_value,
                        "mass": sentinel_mass,
                        "share_of_numeric_mass": sentinel_share,
                    },
                )
            )

    # --- Optional reviewed baseline ----------------------------------------
    comparisons: list[BaselineComparison] = []
    uncovered: tuple[int, ...] = ()
    if normalized_baseline is None:
        baseline_status = "not_provided"
    else:
        covered = sorted(set(realized) & set(normalized_baseline))
        uncovered = tuple(sorted(set(realized) - set(normalized_baseline)))
        any_failed = False
        for distance in covered:
            target = normalized_baseline[distance]
            actual = realized[distance]
            residual = actual - target
            ratio = actual / target if target > 0 else None
            verdict = "pass" if abs(residual) <= thresholds.baseline_tolerance else "fail"
            if verdict == "fail":
                any_failed = True
                defects.append(
                    QualificationDefect(
                        code="baseline_overshoot" if residual > 0 else "baseline_undershoot",
                        message=(
                            f"LOS {distance} realizes {actual:.3f} against baseline "
                            f"{target:.3f} ({residual:+.3f}), outside "
                            f"{thresholds.baseline_tolerance:.3f} tolerance"
                        ),
                        details={
                            "los_distance": distance,
                            "target": target,
                            "realized": actual,
                            "residual": residual,
                        },
                    )
                )
            comparisons.append(
                BaselineComparison(
                    los_distance=distance,
                    target=target,
                    realized=actual,
                    residual=residual,
                    ratio=ratio,
                    verdict=verdict,
                )
            )
        baseline_status = "fail" if any_failed else ("unqualified" if uncovered else "pass")

    if defects:
        status = STATUS_FAIL
    elif baseline_status == "unqualified" or not realized:
        status = STATUS_UNQUALIFIED
    else:
        status = STATUS_PASS

    return FieldGoalChartQualification(
        status=status,
        passed=status == STATUS_PASS,
        thresholds=thresholds,
        distinct_numeric_values=numeric_values,
        numeric_mass=numeric_mass,
        total_chart_mass=total_chart_mass,
        max_single_value=max_value,
        max_single_value_mass=max_mass,
        max_single_value_share=max_share,
        max_single_value_share_of_numeric_mass=max_numeric_share,
        numeric_mass_by_value=tuple(sorted(mass_by_value.items())),
        realized_probabilities=realized,
        plateaus=plateaus,
        defects=tuple(defects),
        baseline_comparisons=tuple(comparisons),
        uncovered_baseline_distances=uncovered,
        baseline_status=baseline_status,
        advisories=tuple(advisories),
        source_make_rate=source_make_rate,
        observed_floor=observed_floor,
        max_value_share_cap=FIELD_GOAL_MAX_VALUE_SHARE,
        max_value_exemption=max_value_exemption,
        suppressed_plateaus=tuple(suppressed_plateaus),
        suppressed_proto_sentinel=suppressed_proto_sentinel,
        target_vs_realized=tuple(comparisons),
        source_span_checks=tuple(span_checks),
    )
