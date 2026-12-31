"""Regressions for generated field-goal columns collapsing into pooled plateaus."""

from itertools import pairwise
from types import SimpleNamespace

import pytest

from paydirt.chart_generator import (
    _ROLL_WEIGHTS,
    _TOTAL_WEIGHT,
    FieldGoalDistanceStats,
    _aggregate_field_goal_column,
    _calibrate_field_goal_distances,
    _field_goal_column,
    _fit_field_goal_survival,
    _nearest_roll_mass,
    _spread_off_heavy_rows,
    supported_generated_cell,
)
from paydirt.fg_chart_qualification import qualify_field_goal_chart
from paydirt.fg_source_shape import field_goal_survival_curve
from paydirt.play_resolver import field_goal_make_probability


def _pooled_buckets() -> tuple[FieldGoalDistanceStats, ...]:
    """A synthetic kicker whose noisy buckets still support a varying curve."""
    rows = (
        (22, 20, 20),
        (25, 16, 14),
        (30, 20, 16),
        (35, 20, 13),
        (40, 20, 9),
        (45, 20, 6),
        (50, 20, 3),
        (55, 20, 1),
    )
    return tuple(
        FieldGoalDistanceStats(distance=distance, attempts=attempts, made=made)
        for distance, attempts, made in rows
    )


def _sparse_buckets() -> tuple[FieldGoalDistanceStats, ...]:
    """The 1983 Cardinals' noisy buckets: a missed short kick and thin ranges."""
    rows = (
        (19, 1, 0), (22, 1, 1), (23, 1, 1), (24, 1, 0), (25, 1, 1),
        (27, 1, 0), (28, 1, 1), (30, 1, 0), (33, 1, 1), (34, 2, 1),
        (35, 1, 0), (38, 2, 0), (39, 1, 1), (40, 1, 0), (42, 2, 1),
        (43, 2, 2), (45, 1, 0), (47, 2, 2), (48, 2, 1), (52, 2, 2),
        (54, 1, 0),
    )
    return tuple(
        FieldGoalDistanceStats(distance=d, attempts=a, made=m) for d, a, m in rows
    )


def _make_probability(column: dict[int, str], distance_to_goal: int) -> float:
    chart = SimpleNamespace(field_goal=column)
    probability = field_goal_make_probability(chart, distance_to_goal)
    assert probability is not None
    return probability


def _numeric_values(column: dict[int, str]) -> list[int]:
    return [int(cell) for cell in column.values() if cell.lstrip("-").isdigit()]

@pytest.mark.parametrize("weight", [2, 6, 8, 12])
def test_spread_off_heavy_rows_preserves_exact_mass(weight: int) -> None:
    """Row spreading must hit the same integer mass, never approximate it."""
    candidates = list(range(10, 40))
    chosen = _nearest_roll_mass(weight / _TOTAL_WEIGHT, candidates)
    selected = _spread_off_heavy_rows(chosen, candidates)

    assert selected
    assert sum(_ROLL_WEIGHTS[roll] for roll in selected) == weight
    assert max(_ROLL_WEIGHTS[roll] for roll in selected) <= 12


def test_heavy_row_survives_when_only_it_can_supply_the_mass() -> None:
    """A mass only a heavy row can supply must not be dropped or relaxed."""
    chosen = {35}
    selected = _spread_off_heavy_rows(chosen, [34, 35])

    assert selected == {35}
    assert sum(_ROLL_WEIGHTS[roll] for roll in selected) == 18


def test_allocation_untouched_when_no_heavy_row_is_used() -> None:
    """Allocations already on rare rows keep their exact rows."""
    chosen = {20}
    selected = _spread_off_heavy_rows(chosen, list(range(10, 40)))

    assert selected == chosen
    assert sum(_ROLL_WEIGHTS[roll] for roll in selected) == 4


def test_heavy_row_spreading_is_independent_of_candidate_order() -> None:
    """Candidate ordering must not decide which rows carry an event."""
    chosen = {22, 35}
    forward = _spread_off_heavy_rows(chosen, list(range(10, 40)))
    backward = _spread_off_heavy_rows(chosen, list(range(39, 9, -1)))

    assert forward == backward
    assert sum(_ROLL_WEIGHTS[roll] for roll in forward) == 26
    assert max(_ROLL_WEIGHTS[roll] for roll in forward) <= 12


def test_pooled_field_goal_rates_preserve_a_varying_curve() -> None:
    column = _field_goal_column(_pooled_buckets(), seed=8306)
    numeric = _numeric_values(column)
    assert len(set(numeric)) >= 8
    assert len(set(numeric)) < 30


def test_field_goal_make_probability_decays_with_distance() -> None:
    column = _field_goal_column(_pooled_buckets(), seed=8306)
    probabilities = [_make_probability(column, distance) for distance in (18, 25, 30, 35, 40, 45)]
    assert probabilities == sorted(probabilities, reverse=True)
    assert probabilities[0] > probabilities[-1]
    assert probabilities[0] - probabilities[-1] >= 0.40


def test_field_goal_short_misses_use_no_good_not_a_filler_number() -> None:
    """Unsupported short rows read NG; a numeric cell always converts a real kick.

    Superseded expectation: this used to require ``min(cell) >= 1``, which the
    generator satisfied by writing a literal ``1`` on every unsupported row.
    A ``1`` means "converts an 18-yard kick", so the filler asserted support
    the source never observed and stacked 9-15 identical cells into a wall.
    ``NG`` is the honest encoding of the same probability (it is a miss at
    every distance the team actually attempted).
    """
    column = _field_goal_column(_sparse_buckets(), seed=8306)
    numeric = _numeric_values(column)
    assert "NG" in column.values()
    assert 1 not in numeric
    # The shortest source distance is 19, so chart-2 is the shortest real make.
    assert min(numeric) >= 19 - 17
    assert max(numeric) <= 52 - 17


def test_no_numeric_cell_converts_only_unobserved_kicks() -> None:
    """Every numeric cell must clear at least the shortest attempt the source has.

    A cell of value v converts kicks of chart distance ``<= v``. A cell below
    the shortest observed attempt therefore converts nothing the team ever
    tried, so it is indistinguishable from a miss and must be written ``NG``.
    """
    buckets = (
        FieldGoalDistanceStats(24, 20, 19),
        FieldGoalDistanceStats(30, 20, 14),
        FieldGoalDistanceStats(40, 20, 9),
        FieldGoalDistanceStats(50, 20, 3),
    )
    column = _field_goal_column(buckets, seed=8306)
    numeric = _numeric_values(column)

    assert numeric
    assert min(numeric) >= 24 - 17
    assert "NG" in column.values()
    assert len(_numeric_values(column)) < len(column)


def test_no_good_equals_miss_at_every_observed_distance() -> None:
    """NG must realize exactly the probability the filler number produced."""
    column = _field_goal_column(_pooled_buckets(), seed=8306)
    as_one = {"NG" if cell == "NG" else cell for cell in column.values()}
    filler = {roll: ("1" if cell == "NG" else cell) for roll, cell in column.items()}

    shortest_los = 22 - 17
    for distance in range(shortest_los, 55 - 17 + 1):
        assert _make_probability(column, distance) == pytest.approx(
            _make_probability(filler, distance)
        )
    assert as_one


def test_recalibration_is_idempotent_with_no_good_cells() -> None:
    """A second pass must not refill NG rows or shift the fitted ladder."""
    column = _field_goal_column(_sparse_buckets(), seed=8306)
    first = dict(column)
    assert "NG" in first.values()

    _calibrate_field_goal_distances(column, _sparse_buckets(), seed=8306)

    assert column == first


def test_field_goal_flat_source_smooths_only_within_observed_headroom() -> None:
    """Flat stretches slope only as far as the observed rate leaves room.

    This replaces an earlier expectation that a 100%-made source must still be
    decayed across the plateau.  Measuring that policy against the 2024 source
    showed it manufactured ~0.86 ceilings on genuinely perfect kicking spans,
    which pushed short thresholds into heavy dice rows (3.9% mean aggregate
    error versus 0.4% for the released set).  A saturated stretch therefore
    stays at 1.0, while a stretch below 1.0 still gets a small decline so its
    rows do not collapse onto one threshold.
    """
    saturated = (
        FieldGoalDistanceStats(distance=22, attempts=10, made=10),
        FieldGoalDistanceStats(distance=50, attempts=10, made=10),
        FieldGoalDistanceStats(distance=55, attempts=10, made=0),
    )
    column = _field_goal_column(saturated, seed=8306)
    near = [_make_probability(column, distance) for distance in (5, 15, 25, 30)]
    assert near == [1.0, 1.0, 1.0, 1.0]
    assert near == sorted(near, reverse=True)
    assert max(int(cell) for cell in column.values()) == 50 - 17

    unsaturated = (
        FieldGoalDistanceStats(distance=22, attempts=10, made=10),
        FieldGoalDistanceStats(distance=35, attempts=10, made=8),
        FieldGoalDistanceStats(distance=45, attempts=10, made=8),
        FieldGoalDistanceStats(distance=55, attempts=10, made=4),
    )
    graded = _field_goal_column(unsaturated, seed=8306)
    far = [_make_probability(graded, distance) for distance in (8, 12, 16, 18)]
    assert far == sorted(far, reverse=True)
    assert far[0] > far[-1]


def test_field_goal_sentinel_collision_with_real_make_value_is_rejected() -> None:
    buckets = (FieldGoalDistanceStats(distance=17, attempts=1, made=0),)
    with pytest.raises(ValueError, match="sentinel"):
        _field_goal_column(buckets, seed=8306)


def test_field_goal_generation_is_deterministic() -> None:
    first = _field_goal_column(_pooled_buckets(), seed=8306)
    second = _field_goal_column(_pooled_buckets(), seed=8306)
    assert first == second


def test_field_goal_generated_cells_are_supported() -> None:
    column = _field_goal_column(_pooled_buckets(), seed=8306)
    for cell in column.values():
        assert supported_generated_cell("special_teams", "field_goal", cell)


def test_aggregate_field_goal_longest_make_is_a_support_bound() -> None:
    """A supplied longest make caps distances without becoming an accuracy target."""
    column = _aggregate_field_goal_column(30, 21, seed=8306, longest_made=48)
    numeric = _numeric_values(column)

    assert max(numeric) <= 48 - 17
    assert numeric


def test_recalibration_preserves_symbolic_mishaps_and_full_numeric_mass() -> None:
    """A later calibration must not recalibrate a shrunken numeric remainder."""
    column = {roll: "1" for roll in range(10, 40)}
    column[20] = "BK -7"
    column[33] = "F SNAP LOST 0"
    column[35] = "OFF 5"

    _calibrate_field_goal_distances(column, _pooled_buckets(), seed=8306)
    recalibrated_remainder = dict(column)
    _calibrate_field_goal_distances(
        {roll: cell for roll, cell in column.items() if cell.isdigit()},
        _pooled_buckets(),
        seed=8306,
    )

    assert column[20] == "BK -7"
    assert column[33] == "F SNAP LOST 0"
    assert column[35] == "OFF 5"
    assert len(_numeric_values(column)) == 27
    assert len(_numeric_values(recalibrated_remainder)) == 27
    assert len(set(_numeric_values(column))) >= 8


def test_equal_weight_rows_do_not_collapse_onto_one_distance() -> None:
    """Repeated dice weights must not force a single value across a plateau."""
    buckets = (
        FieldGoalDistanceStats(22, 20, 20),
        FieldGoalDistanceStats(50, 20, 17),
        FieldGoalDistanceStats(55, 1, 1),
    )
    column = _field_goal_column(buckets, seed=8306)
    numeric = _numeric_values(column)

    assert len(set(numeric)) >= 12
    longest_run = max(
        sum(1 for value in numeric if value == candidate)
        for candidate in set(numeric)
    )
    assert longest_run <= 8


def test_generated_cells_respect_longest_made_support_bound() -> None:
    """No chart cell may exceed the team's longest made kick."""
    buckets = (
        FieldGoalDistanceStats(22, 20, 18),
        FieldGoalDistanceStats(35, 20, 14),
        FieldGoalDistanceStats(52, 3, 1),
    )
    column = _field_goal_column(buckets, seed=8306)
    numeric = _numeric_values(column)
    assert max(numeric) <= 52 - 17


def test_longest_made_reaches_support_but_not_beyond() -> None:
    """A long recorded make must remain representable, not silently truncated."""
    buckets = (
        FieldGoalDistanceStats(22, 40, 38),
        FieldGoalDistanceStats(40, 20, 12),
        FieldGoalDistanceStats(55, 1, 1),
    )
    column = _field_goal_column(buckets, seed=8306)
    numeric = _numeric_values(column)
    assert max(numeric) == 55 - 17
    assert max(numeric) <= 55 - 17


def test_conflicting_support_bounds_raise_clear_error() -> None:
    """A cell above the declared longest make is a source conflict, not a silent clamp."""
    from paydirt.chart_generator import _validate_field_goal_support

    column = {roll: "1" for roll in range(10, 40)}
    column[35] = "45"
    with pytest.raises(ValueError, match="longest made"):
        _validate_field_goal_support(column, longest_made=55, shortest_made=20)
    _validate_field_goal_support(column, longest_made=62, shortest_made=20)


def test_calibration_rejects_zero_numeric_cells() -> None:
    """A zero means a chart row that cannot convert any kick and is not allowed."""
    column = {roll: "1" for roll in range(10, 40)}
    column[22] = "0"

    with pytest.raises(ValueError, match="zero-yard"):
        _calibrate_field_goal_distances(column, _pooled_buckets(), seed=8306)


def test_sparse_cardinals_shape_has_no_zero_cells() -> None:
    """The 1983 Cardinals bucket shape must retain short misses without zeros."""
    buckets = (
        FieldGoalDistanceStats(19, 1, 0),
        FieldGoalDistanceStats(22, 1, 1),
        FieldGoalDistanceStats(23, 1, 1),
        FieldGoalDistanceStats(24, 1, 0),
        FieldGoalDistanceStats(25, 1, 1),
        FieldGoalDistanceStats(27, 1, 0),
        FieldGoalDistanceStats(28, 1, 1),
        FieldGoalDistanceStats(30, 1, 0),
        FieldGoalDistanceStats(33, 1, 1),
        FieldGoalDistanceStats(34, 2, 1),
        FieldGoalDistanceStats(35, 1, 0),
        FieldGoalDistanceStats(38, 2, 0),
        FieldGoalDistanceStats(39, 1, 1),
        FieldGoalDistanceStats(40, 1, 0),
        FieldGoalDistanceStats(42, 2, 1),
        FieldGoalDistanceStats(43, 2, 2),
        FieldGoalDistanceStats(45, 1, 0),
        FieldGoalDistanceStats(47, 2, 2),
        FieldGoalDistanceStats(48, 2, 1),
        FieldGoalDistanceStats(52, 2, 2),
        FieldGoalDistanceStats(54, 1, 0),
    )
    column = _field_goal_column(buckets, seed=8306)
    numeric = _numeric_values(column)
    assert numeric
    assert "NG" in column.values()
    assert min(numeric) >= 19 - 17


def test_saturated_source_plateau_keeps_top_end_support() -> None:
    """A genuine 100% plateau must not be decayed into short numeric cells.

    Regression for 2024-style charts: when every observed attempt in a distance
    span was made, the fitted curve is exactly 1.0.  Subtracting a fixed
    per-yard decay there lowers the top rows below routine long kicks and
    scatters short thresholds into heavy dice rows, which measured as a 3.9%
    mean aggregate error against a 0.4% released baseline.
    """
    buckets = tuple(
        FieldGoalDistanceStats(distance=distance, attempts=2, made=2)
        for distance in (21, 25, 28, 32, 36, 40, 44, 48, 52, 55)
    )
    column = _field_goal_column(buckets, seed=8306)
    numeric = _numeric_values(column)

    assert max(numeric) == 55 - 17
    for distance in (10, 15, 20, 25):
        assert _make_probability(column, distance) >= 0.97
    # Saturated legitimately allows a heavy top cell; the defect is inventing
    # short cells that fail ordinary kicks.
    assert min(numeric) >= 15


def test_missing_field_goal_stats_still_generate_a_playable_column() -> None:
    """A synthetic team with no kicking data must not crash chart generation.

    Regression: the aggregate builder raised "requires positive cells and at
    least one made kick" whenever attempts were absent.  That broke every
    synthetic fixture (gain normalization, primary allocation, pressure
    contracts) that omits special-teams kicking.  A missing source is not a
    zero-percent kicker; it must fall back to the documented reference curve.
    """
    column = _aggregate_field_goal_column(0, 0, seed=8306, longest_made=0)
    numeric = _numeric_values(column)

    assert numeric, "a team with no kicking data still needs makeable cells"
    assert min(numeric) >= 1
    # With no reported long make the reference curve is uncapped, so it may
    # reach its own 54-yard endpoint; what matters is a real, graded ladder.
    assert max(numeric) <= 54 - 17
    assert len(set(numeric)) >= 6


def test_zero_makes_with_attempts_falls_back_instead_of_raising() -> None:
    """A recorded 0-for-N season is degenerate, not a reason to abort a chart."""
    column = _aggregate_field_goal_column(12, 0, seed=8306, longest_made=45)
    numeric = _numeric_values(column)

    assert numeric
    assert max(numeric) <= 45 - 17


def _decaying_cliff_buckets() -> tuple[FieldGoalDistanceStats, ...]:
    """A synthetic decaying source with a 30s cliff and sparse 40s makes."""
    rows = (
        (21, 3, 3, 0), (23, 1, 1, 0), (24, 1, 0, 0), (27, 1, 1, 0),
        (28, 1, 1, 0), (29, 1, 1, 0), (30, 2, 1, 0), (32, 1, 0, 0),
        (34, 1, 0, 0), (36, 1, 0, 0), (40, 1, 0, 0), (41, 1, 1, 0),
        (42, 1, 0, 0), (44, 1, 0, 0), (48, 3, 0, 0), (49, 1, 1, 0),
        (50, 1, 1, 0), (51, 2, 0, 0), (58, 1, 0, 0),
    )
    return tuple(FieldGoalDistanceStats(*row) for row in rows)


def _numeric_mass_by_value(column: dict[int, str]):
    from collections import Counter

    mass: Counter[int] = Counter()
    for roll, cell in column.items():
        if cell.isdigit():
            mass[int(cell)] += _ROLL_WEIGHTS[roll]
    return mass


def _longest_realized_plateau(column: dict[int, str]) -> int:
    support = max(_numeric_values(column))
    probabilities = [
        _make_probability(column, distance)
        for distance in range(1, support + 1)
    ]
    longest = current = 1
    for previous, value in pairwise(probabilities):
        if value == previous:
            current += 1
            longest = max(longest, current)
        else:
            current = 1
    return longest


def _source_weighted_rate(
    column: dict[int, str], buckets: tuple[FieldGoalDistanceStats, ...]
) -> float:
    usable_total = 0
    made_total = 0.0
    for bucket in buckets:
        usable = bucket.attempts - bucket.blocked
        if usable <= 0:
            continue
        usable_total += usable
        made_total += usable * _make_probability(column, bucket.distance - 17)
    return made_total / usable_total


def test_non_single_step_source_caps_single_value_mass() -> None:
    """A decaying source must never place more than 40% of dice mass on one cell."""
    cap = int(_TOTAL_WEIGHT * 0.40)

    sparse = _field_goal_column(_sparse_buckets(), seed=8306)
    decayed = _field_goal_column(_decaying_cliff_buckets(), seed=8306)

    assert max(_numeric_mass_by_value(sparse).values()) <= cap
    assert max(_numeric_mass_by_value(decayed).values()) <= cap


def _buccaneers_shaped_cliff_buckets() -> tuple[FieldGoalDistanceStats, ...]:
    """Synthetic cliff-plus-late-makes source modeled on the 1983 Buccaneers."""
    rows = (
        (20, 2, 2, 0), (22, 1, 1, 0), (23, 1, 0, 0), (26, 1, 1, 0),
        (27, 1, 1, 0), (28, 1, 1, 0), (29, 2, 1, 0), (31, 1, 0, 0),
        (33, 1, 0, 0), (35, 1, 0, 0), (39, 1, 0, 0), (40, 1, 1, 0),
        (41, 1, 0, 0), (43, 1, 0, 0), (47, 3, 0, 0), (48, 1, 1, 0),
        (49, 1, 1, 0), (50, 2, 0, 0), (57, 1, 0, 0),
    )
    return tuple(FieldGoalDistanceStats(*row) for row in rows)


def test_buccaneers_cliff_shape_does_not_shelve_under_the_cap() -> None:
    """DATA-054: the Buccaneers-shaped cliff must not hold a 20% shelf."""
    buckets = _buccaneers_shaped_cliff_buckets()
    column = _field_goal_column(buckets, seed=8306)
    support = max(_numeric_values(column))
    probabilities = [
        _make_probability(column, distance)
        for distance in range(1, support + 1)
    ]
    qualification = qualify_field_goal_chart(
        SimpleNamespace(field_goal=column), source_buckets=buckets
    )

    assert probabilities == sorted(probabilities, reverse=True)
    assert probabilities[14] > probabilities[28]
    assert _longest_realized_plateau(column) <= 5
    assert max(_numeric_mass_by_value(column).values()) <= int(_TOTAL_WEIGHT * 0.40)
    assert qualification.status == "pass"
    assert "realized_shelf_against_source_curve" not in {
        defect.code for defect in qualification.defects
    }


def test_decaying_source_does_not_shelve_realized_probability() -> None:
    """A two-cliff source decays instead of holding a multi-distance shelf."""
    buckets = _decaying_cliff_buckets()
    column = _field_goal_column(buckets, seed=8306)
    support = max(_numeric_values(column))
    probabilities = [
        _make_probability(column, distance)
        for distance in range(1, support + 1)
    ]
    qualification = qualify_field_goal_chart(
        SimpleNamespace(field_goal=column), source_buckets=buckets
    )

    assert probabilities == sorted(probabilities, reverse=True)
    assert probabilities[15] > probabilities[29]
    assert _longest_realized_plateau(column) <= 5
    assert qualification.status == "pass"
    assert "realized_shelf_against_source_curve" not in {
        defect.code for defect in qualification.defects
    }


def test_cap_calibration_preserves_source_weighted_make_rate() -> None:
    """Enforcing the 40% cell cap must not silently lower aggregate accuracy."""
    buckets = _sparse_buckets()
    column = _field_goal_column(buckets, seed=8306)
    source_rate = sum(bucket.made for bucket in buckets) / sum(
        bucket.attempts - bucket.blocked for bucket in buckets
    )

    realized_rate = _source_weighted_rate(column, buckets)

    assert realized_rate == pytest.approx(source_rate, abs=0.01)


def test_logistic_survival_fit_enforces_minimum_steepness() -> None:
    """A gently decaying source still gets a minimum decay shape."""
    buckets = tuple(
        FieldGoalDistanceStats(distance=distance, attempts=10, made=made)
        for distance, made in ((21, 8), (31, 7), (41, 6), (51, 5))
    )

    fit = _fit_field_goal_survival(buckets)

    assert fit is not None
    assert fit[0] >= 0.08


def test_survival_curve_treats_misses_beyond_support_as_zero() -> None:
    """Misses past the longest made kick calibrate as zero, not a tail."""
    buckets = tuple(
        FieldGoalDistanceStats(distance=distance, attempts=attempts, made=made)
        for distance, attempts, made in (
            (22, 8, 7), (32, 8, 5), (42, 8, 3), (50, 4, 1), (65, 120, 0),
        )
    )

    survival = field_goal_survival_curve(buckets)

    assert survival is not None
    # Without the support clamp the 120 misses beyond the longest make pull
    # the within-support probability down to ~0.862; clamping them to zero
    # holds it near 0.892.
    assert survival.probability(5) > 0.88
    assert survival.probability(34) == 0.0


def test_single_step_source_preserves_its_flat_column() -> None:
    """A genuine single-step source is the documented exemption shape."""
    buckets = (
        FieldGoalDistanceStats(21, 3, 3),
        FieldGoalDistanceStats(40, 2, 2),
        FieldGoalDistanceStats(57, 2, 2),
        FieldGoalDistanceStats(58, 1, 0),
    )

    column = _field_goal_column(buckets, seed=8306)
    numeric = _numeric_values(column)

    assert numeric
    assert set(numeric) == {57 - 17}
    assert max(_numeric_mass_by_value(column).values()) > int(_TOTAL_WEIGHT * 0.40)


def test_mass_cap_preserves_symbols_and_recalibration_idempotence() -> None:
    column = {roll: "1" for roll in range(10, 40)}
    column[20] = "BK -7"
    column[33] = "F - 7"
    column[35] = "OFF 5"

    _calibrate_field_goal_distances(column, _sparse_buckets(), seed=8306)
    first = dict(column)
    _calibrate_field_goal_distances(column, _sparse_buckets(), seed=8306)

    assert column == first
    assert column[20] == "BK -7"
    assert column[33] == "F - 7"
    assert column[35] == "OFF 5"
    assert max(_numeric_mass_by_value(column).values()) <= int(_TOTAL_WEIGHT * 0.40)
