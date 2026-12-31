"""Synthetic regressions for the reusable field-goal chart qualification gate."""

from __future__ import annotations

import pytest

from paydirt.chart_generator import FieldGoalDistanceStats, _field_goal_column
from paydirt.chart_loader import SpecialTeamsChart
from paydirt.fg_chart_qualification import (
    FgQualificationThresholds,
    qualify_field_goal_chart,
)
from paydirt.fg_source_shape import (
    FIELD_GOAL_MAX_VALUE_SHARE,
    SingleStepExemption,
    field_goal_source_shape_hash,
    load_single_step_exemptions,
)
from paydirt.play_resolver import field_goal_make_probability


def issue_258_chart() -> SpecialTeamsChart:
    """Reproduce the #258 sentinel shape without touching any season CSV.

    Value 35 carries 102/216 of chart mass, value 1 carries 62/216, value 6
    carries 23/216 and penalties renormalize away 21/216. Every LOS from 18
    through 35 therefore realizes the same 102/195 = 0.523 make probability.
    """
    field_goal = {}
    for roll in range(31, 40):
        field_goal[roll] = "35"
    for roll in (11, 17, 20, 22, 23, 24, 25, 26, 29):
        field_goal[roll] = "1"
    for roll in (14, 15, 19, 27, 28):
        field_goal[roll] = "6"
    for roll in (10, 12, 13, 16, 30):
        field_goal[roll] = "OFF 5"
    for roll in (18, 21):
        field_goal[roll] = "NG"
    return SpecialTeamsChart(field_goal=field_goal)


def healthy_chart() -> SpecialTeamsChart:
    """A 20-distinct-value chart whose realized curve decays at every LOS."""
    field_goal = {}
    for index, roll in enumerate(range(10, 30)):
        field_goal[roll] = str(17 + index)
    for index, roll in enumerate(range(30, 40)):
        field_goal[roll] = str(17 + index)
    return SpecialTeamsChart(field_goal=field_goal)


def test_issue_258_sentinel_chart_fails_dominant_cap_and_source_plateau() -> None:
    """The DATA-053 cap rejects a 47.2% sentinel shelf without source evidence.

    A long plateau remains judged against source attempts as well, so the
    fixture still proves the independent plateau defect is retained.
    """
    chart = issue_258_chart()
    shape_only = qualify_field_goal_chart(chart)

    assert shape_only.distinct_numeric_values == (1, 6, 35)
    assert shape_only.numeric_mass == 187
    assert shape_only.max_single_value_share == pytest.approx(102 / 216)
    assert "dominant_numeric_value" in {defect.code for defect in shape_only.defects}
    assert "proto_sentinel_dominance" in {
        advisory.code for advisory in shape_only.advisories
    }
    assert shape_only.status == "fail"

    contradicting = tuple(
        FieldGoalDistanceStats(distance=distance, attempts=4, made=1)
        for distance in (25, 30, 35, 40, 45, 50)
    )
    failed = qualify_field_goal_chart(chart, source_buckets=contradicting)
    assert failed.status == "fail"
    assert "plateau_deviates_from_source" in {defect.code for defect in failed.defects}


def test_healthy_twenty_value_chart_passes_shape_qualification() -> None:
    result = qualify_field_goal_chart(healthy_chart())

    assert result.status == "pass"
    assert result.passed is True
    assert result.defects == ()
    assert len(result.distinct_numeric_values) == 20
    assert result.max_single_value_share < 0.40
    assert result.plateaus == ()

    probabilities = [result.realized_probabilities[los] for los in sorted(result.realized_probabilities)]
    assert probabilities == sorted(probabilities, reverse=True)


def test_zero_numeric_cell_is_a_named_defect() -> None:
    field_goal = {roll: str(20 + roll - 10) for roll in range(10, 40)}
    field_goal[10] = "0"
    result = qualify_field_goal_chart(SpecialTeamsChart(field_goal=field_goal))

    assert result.status == "fail"
    assert "zero_numeric_value" in {defect.code for defect in result.defects}
    assert "zero numeric" in result.render_text()


def test_baseline_flags_3_9x_overshoot_at_los_30() -> None:
    result = qualify_field_goal_chart(issue_258_chart(), baseline={30: 0.134})

    assert result.status == "fail"
    assert result.baseline_status == "fail"
    assert "baseline_overshoot" in {defect.code for defect in result.defects}

    comparison = next(item for item in result.baseline_comparisons if item.los_distance == 30)
    assert comparison.target == pytest.approx(0.134)
    assert comparison.realized == pytest.approx(0.523, abs=0.001)
    assert comparison.residual == pytest.approx(0.389, abs=0.001)
    assert comparison.ratio == pytest.approx(3.9, abs=0.05)
    assert comparison.verdict == "fail"


def test_missing_baseline_coverage_is_unqualified_not_pass() -> None:
    chart = healthy_chart()
    shape_only = qualify_field_goal_chart(chart)
    partial_baseline = {
        distance: shape_only.realized_probabilities[distance]
        for distance in (20, 25, 30)
    }

    result = qualify_field_goal_chart(chart, baseline=partial_baseline)

    assert result.status == "unqualified"
    assert result.passed is False
    assert result.baseline_status == "unqualified"
    assert result.uncovered_baseline_distances
    assert 17 in result.uncovered_baseline_distances
    assert 36 in result.uncovered_baseline_distances
    assert all(item.verdict == "pass" for item in result.baseline_comparisons)
    assert "unqualified" in result.render_text().lower()


@pytest.mark.parametrize(
    "field_goal",
    [
        {},
        {roll: "OFF 5" for roll in range(10, 40)},
        {roll: "DEF 5X" for roll in range(10, 40)},
        {roll: "BK -7" for roll in range(10, 40)},
    ],
)
def test_empty_and_penalty_only_charts_are_unqualified_without_crashing(
    field_goal: dict[int, str],
) -> None:
    result = qualify_field_goal_chart(SpecialTeamsChart(field_goal=field_goal))

    assert result.status == "unqualified"
    assert result.passed is False
    assert result.distinct_numeric_values == ()
    assert "unqualified" in result.render_text().lower()


def test_realized_probability_delegates_to_the_engine(monkeypatch: pytest.MonkeyPatch) -> None:
    import paydirt.fg_chart_qualification as module

    calls: list[int] = []

    def fake_probability(chart: SpecialTeamsChart, distance: int) -> float:
        calls.append(distance)
        return 0.5

    monkeypatch.setattr(module, "field_goal_make_probability", fake_probability)
    result = qualify_field_goal_chart(healthy_chart())

    # Sampling starts at LOS 1: a column whose rows all clear a short kick
    # converts every kick below its smallest numeric value, and that region is
    # part of the realized curve.
    assert calls[0] == 1
    assert calls[-1] == 36
    assert calls == list(range(1, 37))
    assert set(result.realized_probabilities) == set(range(1, 37))


def test_thresholds_are_explicit_and_configurable() -> None:
    thresholds = FgQualificationThresholds(
        min_plateau_length=20, confidence_level=0.99, source_residual_report=0.08
    )

    assert thresholds.min_plateau_length == 20
    assert thresholds.confidence_level == 0.99
    assert thresholds.source_residual_report == 0.08
    with pytest.raises(ValueError):
        FgQualificationThresholds(min_plateau_length=1)
    with pytest.raises(ValueError):
        FgQualificationThresholds(confidence_level=1.5)
    with pytest.raises(ValueError):
        FgQualificationThresholds(source_residual_report=1.5)


def test_source_rate_does_not_exempt_dominant_maximum_cell() -> None:
    """A source make rate is evidence, not an exemption for a shelving column."""
    field_goal = healthy_chart().field_goal
    for roll in range(32, 40):
        field_goal[roll] = "42"
    chart = SpecialTeamsChart(field_goal=field_goal)

    strict = qualify_field_goal_chart(chart)
    relaxed = qualify_field_goal_chart(chart, source_make_rate=0.80)

    for result in (strict, relaxed):
        defect = next(d for d in result.defects if d.code == "dominant_numeric_value")
        assert defect.details["value"] == 42
        assert defect.details["mass"] > int(216 * 0.40)
        assert result.max_value_exemption == {}
        assert result.status == "fail"


def test_low_rate_does_not_exempt_a_dominant_maximum() -> None:
    field_goal = {roll: "42" for roll in range(10, 40)}
    chart = SpecialTeamsChart(field_goal=field_goal)

    result = qualify_field_goal_chart(chart, source_make_rate=0.40)

    assert "dominant_numeric_value" in {d.code for d in result.defects}
    assert result.max_value_exemption == {}


def test_plateaus_below_the_observed_floor_are_suppressed_and_reported(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import paydirt.fg_chart_qualification as module

    curve = {distance: 0.9 for distance in range(1, 14)}
    curve.update({distance: 0.9 - (distance - 13) * 0.05 for distance in range(14, 56)})
    monkeypatch.setattr(module, "field_goal_make_probability", lambda _chart, d: curve[d])
    chart = SpecialTeamsChart(field_goal={roll: str(6 + roll - 10) for roll in range(10, 40)})

    strict = qualify_field_goal_chart(chart)
    floored = qualify_field_goal_chart(chart, observed_floor=14)

    # No source attempts are supplied, so the flat run is not judged a defect;
    # the floor only decides which part of it is reportable and which is carved
    # out as an unreachable chip-shot stretch.
    # The run is genuinely flat from LOS 1 through 13, so the whole span is
    # reported; only a run that never rises above the smallest numeric cell is
    # structural.  With a floor of 14 the entire run sits below the shortest
    # observed attempt and is carved out as unreachable rather than judged.
    assert strict.defects == ()
    assert [(p.start_los, p.end_los) for p in strict.plateaus] == [(1, 13)]
    assert floored.status == "pass"
    assert [(p.start_los, p.end_los) for p in floored.suppressed_plateaus] == [(1, 13)]
    assert "suppressed plateau" in floored.render_text()


def test_plateau_at_or_above_the_observed_floor_needs_source_evidence(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import paydirt.fg_chart_qualification as module

    curve = {distance: 0.9 for distance in range(1, 20)}
    curve.update({distance: 0.9 - (distance - 19) * 0.05 for distance in range(20, 56)})
    monkeypatch.setattr(module, "field_goal_make_probability", lambda _chart, d: curve[d])
    chart = SpecialTeamsChart(field_goal={roll: str(6 + roll - 10) for roll in range(10, 40)})

    shape_only = qualify_field_goal_chart(chart, observed_floor=8)
    assert shape_only.defects == ()
    assert [p.start_los for p in shape_only.plateaus] == [8]

    contradicting = tuple(
        FieldGoalDistanceStats(distance=distance, attempts=4, made=1)
        for distance in range(25, 40, 3)
    )
    failed = qualify_field_goal_chart(
        chart, observed_floor=8, source_buckets=contradicting
    )
    assert failed.status == "fail"
    assert "plateau_deviates_from_source" in {d.code for d in failed.defects}


def test_source_rate_and_floor_validate_their_inputs() -> None:
    chart = healthy_chart()

    with pytest.raises(ValueError):
        qualify_field_goal_chart(chart, source_make_rate=1.1)
    with pytest.raises(ValueError):
        qualify_field_goal_chart(chart, observed_floor=-1)


def test_proto_sentinel_below_the_observed_floor_is_suppressed() -> None:
    field_goal = {roll: str(8 + (roll - 10) // 2) for roll in range(10, 40)}
    for roll in range(10, 22):
        field_goal[roll] = "2"
    for index, roll in enumerate(range(22, 40)):
        field_goal[roll] = str(30 + index)
    chart = SpecialTeamsChart(field_goal=field_goal)

    strict = qualify_field_goal_chart(chart, source_make_rate=0.42)
    floored = qualify_field_goal_chart(
        chart, source_make_rate=0.42, observed_floor=20
    )

    assert "proto_sentinel_dominance" in {a.code for a in strict.advisories}
    assert "proto_sentinel_dominance" not in {a.code for a in floored.advisories}
    assert floored.suppressed_proto_sentinel["value"] == 2
    assert "suppressed proto-sentinel" in floored.render_text()


def test_audit_cli_fails_a_column_that_contradicts_its_own_source(
    tmp_path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The CLI must still fail a chart the source disproves.

    The old version of this test expected a concentrated column to fail on
    shape alone.  Shape cannot establish that, so the fixture now supplies
    source attempts that contradict the charted rate.
    """
    import json
    from types import SimpleNamespace

    import paydirt.chart_loader as loader
    import scripts.audit_generated_charts as cli

    bad_dir = tmp_path / "1983/Cardinals"
    good_dir = tmp_path / "1983/Eagles"
    for team_dir in (bad_dir, good_dir):
        team_dir.mkdir(parents=True)
        (team_dir / "special.csv").write_text("Synthetic marker; loader is patched\n")

    charts = {
        str(bad_dir): SimpleNamespace(special_teams=issue_258_chart()),
        str(good_dir): SimpleNamespace(special_teams=healthy_chart()),
    }
    monkeypatch.setattr(loader, "load_team_chart", lambda path: charts[str(path)])

    calibration = tmp_path / "fg-calibration.json"
    calibration.write_text(json.dumps({
        "teams": {
            "Cardinals": {
                "field_goal": {"attempts": 24, "made": 6},
                "field_goal_by_distance": [
                    {"distance": distance, "attempts": 4, "made": 1, "blocked": 0}
                    for distance in (25, 30, 35, 40, 45, 50)
                ],
            },
            "Eagles": {
                "field_goal": {"attempts": 24, "made": 20},
                "field_goal_by_distance": [
                    {"distance": distance, "attempts": 4, "made": 4, "blocked": 0}
                    for distance in (20, 25, 30, 35, 40)
                ],
            },
        },
    }))

    output = tmp_path / "fg-qualification.json"
    assert cli.main([
        "--season-dir", str(tmp_path / "1983"),
        "--fg-qualify",
        "--fg-calibration", str(calibration),
        "--output", str(output),
    ]) == 1
    result = json.loads(output.read_text())
    assert result["passed"] is False
    assert set(result["teams"]) == {"Cardinals", "Eagles"}
    assert result["teams"]["Cardinals"]["status"] == "fail"
    assert "plateau_deviates_from_source" in result["teams"]["Cardinals"]["report"]
    assert result["teams"]["Eagles"]["status"] == "pass"


def test_audit_cli_baseline_marks_uncovered_distances_unqualified(
    tmp_path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import json
    from types import SimpleNamespace

    import paydirt.chart_loader as loader
    import scripts.audit_generated_charts as cli

    team_dir = tmp_path / "2026/Foxes"
    team_dir.mkdir(parents=True)
    (team_dir / "special.csv").write_text("Synthetic marker; loader is patched\n")
    monkeypatch.setattr(
        loader,
        "load_team_chart",
        lambda _path: SimpleNamespace(special_teams=healthy_chart()),
    )

    baseline = tmp_path / "baseline.json"
    baseline.write_text(json.dumps({"20": 0.833, "25": 0.389, "30": 0.250}))
    output = tmp_path / "fg-baseline.json"
    assert cli.main([
        "--season-dir", str(tmp_path / "2026"),
        "--fg-baseline", str(baseline),
        "--output", str(output),
    ]) == 1
    result = json.loads(output.read_text())
    assert result["teams"]["Foxes"]["status"] == "unqualified"
    assert result["teams"]["Foxes"]["baseline_status"] == "unqualified"
    assert result["teams"]["Foxes"]["uncovered_baseline_distances"]


def test_audit_cli_reads_source_rate_and_observed_floor(
    tmp_path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import json
    from types import SimpleNamespace

    import paydirt.chart_loader as loader
    import scripts.audit_generated_charts as cli

    team_dir = tmp_path / "2024/Texans"
    team_dir.mkdir(parents=True)
    (team_dir / "special.csv").write_text("Synthetic marker; loader is patched\n")
    monkeypatch.setattr(
        loader,
        "load_team_chart",
        lambda _path: SimpleNamespace(special_teams=healthy_chart()),
    )

    stats_dir = tmp_path / "stats"
    stats_dir.mkdir()
    (stats_dir / "Texans.json").write_text(json.dumps({
        "team_name": "Texans",
        "special_teams": {
            "field_goal": {"attempts": 42, "made": 36},
            "field_goal_by_distance": [{"distance": 23, "attempts": 2, "made": 2}],
        },
    }))
    output = tmp_path / "fg-source.json"
    assert cli.main([
        "--season-dir", str(tmp_path / "2024"),
        "--fg-qualify",
        "--fg-source-stats", str(stats_dir),
        "--output", str(output),
    ]) == 0
    result = json.loads(output.read_text())
    assert result["source_stats"] == str(stats_dir.resolve())
    assert result["teams"]["Texans"]["source_make_rate"] == pytest.approx(36 / 42)
    # Bucket distances are statistical kick yardage; the gate reports chart LOS,
    # which is 17 yards lower (a 23-yard kick is a LOS 6 situation).
    assert result["teams"]["Texans"]["observed_floor"] == 6


def test_floor_clipping_does_not_create_sub_threshold_plateau_defects(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A clipped plateau shorter than the documented minimum is not a defect.

    Regression for 1977/1983 v11: a long flat run starting below the observed
    floor was clipped at the floor and then re-checked without the minimum
    length.  That produced reports like ``LOS 20-21 (2 consecutive distances)``
    against a gate whose documented ``min_plateau_length`` is 8, failing 16
    otherwise-qualifying columns.
    """
    import paydirt.fg_chart_qualification as module

    # Realized probability is sampled from LOS 1, so the stub must cover it.
    curve = {distance: 0.5 for distance in range(1, 22)}
    curve.update({distance: 0.5 - (distance - 21) * 0.05 for distance in range(22, 60)})
    monkeypatch.setattr(module, "field_goal_make_probability", lambda _chart, d: curve[d])
    chart = SpecialTeamsChart(
        field_goal={roll: str(10 + index) for index, roll in enumerate(range(10, 40))},
    )

    # Floor sits just inside the plateau, leaving only a two-distance sliver
    # above it.  The whole run is still a real plateau, but the sliver alone is
    # below the minimum length and must not be reported as its own defect.
    result = qualify_field_goal_chart(chart, observed_floor=21)

    assert [d.details["length"] for d in result.defects if d.code == "flat_plateau"] == []
    assert result.passed


def _buckets(rows):
    from paydirt.chart_generator import FieldGoalDistanceStats

    return tuple(
        FieldGoalDistanceStats(
            distance=row[0], attempts=row[1], made=row[2],
            blocked=row[3] if len(row) > 3 else 0,
        )
        for row in rows
    )


def test_reference_style_flat_chart_fails_single_value_cap_without_exemption() -> None:
    """A flat column above 40% is a defect unless its source is single-step."""
    field_goal = {roll: "35" for roll in range(10, 40)}
    field_goal[10] = "OFF 5"
    field_goal[19] = "F - 7"
    field_goal[33] = "OFF 10"
    chart = SpecialTeamsChart(field_goal=field_goal)

    result = qualify_field_goal_chart(chart)

    assert result.status == "fail"
    defect = next(d for d in result.defects if d.code == "dominant_numeric_value")
    assert defect.details["value"] == 35
    assert "35" in defect.message


def test_plateau_matching_its_source_span_passes() -> None:
    """A flat run is accepted when its source is single-step and reviewed."""
    field_goal = {roll: "30" for roll in range(10, 40)}
    chart = SpecialTeamsChart(field_goal=field_goal)
    # 8 attempts between chart 13 and 30, all made; longest make is chart 30.
    buckets = _buckets([(30, 4, 4), (47, 4, 4)])
    exemption = _single_step_exemption(buckets)

    result = qualify_field_goal_chart(
        chart,
        source_buckets=buckets,
        single_step_exemption=exemption,
        season="2024",
        team="Steelers",
    )

    assert result.status == "pass"
    assert result.defects == ()


@pytest.mark.parametrize(
    ("made", "attempts", "expected"),
    [
        (0, 10, (0.0, 0.3085)),
        (4, 4, (0.3976, 1.0)),
        (2, 4, (0.0676, 0.9324)),
        (6, 8, (0.3491, 0.9681)),
        (40, 47, (0.7169, 0.9380)),
    ],
)
def test_exact_binomial_interval_matches_clopper_pearson(
    made: int, attempts: int, expected: tuple[float, float]
) -> None:
    """The verdict is only as good as this interval, so pin known values."""
    from paydirt.fg_chart_qualification import _exact_binomial_interval

    lower, upper = _exact_binomial_interval(made, attempts, 0.95)

    assert lower == pytest.approx(expected[0], abs=0.002)
    assert upper == pytest.approx(expected[1], abs=0.002)


def test_span_without_attempts_is_uninformative() -> None:
    from paydirt.fg_chart_qualification import _exact_binomial_interval

    assert _exact_binomial_interval(0, 0, 0.95) == (0.0, 1.0)


def _broncos_2024_cells() -> dict[int, str]:
    """2024 Broncos v11 after penalties were carved out."""
    return {
        10: "30", 11: "30", 12: "31", 13: "33", 14: "37", 15: "37", 16: "31",
        17: "OFF 5", 18: "30", 19: "F - 7", 20: "32", 21: "37", 22: "37",
        23: "38", 24: "38", 25: "38", 26: "37", 27: "37", 28: "32", 29: "30",
        30: "BK -7", 31: "37", 32: "38", 33: "38", 34: "38", 35: "OFF 10",
        36: "38", 37: "38", 38: "37", 39: "31",
    }


def _broncos_2024_buckets() -> list[tuple[int, int, int]]:
    return [
        (27, 1, 1), (29, 1, 1), (30, 2, 2), (32, 1, 1), (33, 3, 3),
        (35, 3, 2), (36, 1, 1), (37, 1, 1), (38, 3, 3), (40, 1, 1),
        (41, 1, 1), (43, 2, 2), (44, 2, 2), (45, 3, 3), (46, 1, 1),
        (47, 1, 1), (50, 1, 0), (51, 1, 1), (52, 1, 1), (53, 1, 1),
        (54, 1, 1), (55, 1, 1), (60, 1, 0),
    ]


def _cowboys_v1_cells() -> dict[int, str]:
    """2024 Cowboys first-pass column: realizes ~1.00 across a long middle band."""
    return {
        10: "27", 11: "34", 12: "38", 13: "41", 14: "OFF 5", 15: "42",
        16: "39", 17: "35", 18: "30", 19: "20", 20: "36", 21: "43", 22: "46",
        23: "45", 24: "46", 25: "46", 26: "47", 27: "40", 28: "40", 29: "32",
        30: "44", 31: "44", 32: "47", 33: "OFF 10", 34: "48", 35: "48",
        36: "47", 37: "45", 38: "45", 39: "37",
    }


def _cowboys_2024_buckets() -> list[tuple[int, int, int]]:
    return [
        (22, 1, 1), (23, 2, 2), (29, 1, 1), (33, 2, 2), (34, 3, 3),
        (35, 2, 1, 1), (36, 1, 1), (38, 2, 1, 1), (40, 4, 3), (41, 2, 2),
        (42, 1, 0), (45, 1, 1), (46, 3, 3), (47, 2, 2), (48, 2, 2),
        (49, 1, 1), (50, 2, 2), (51, 2, 1), (52, 2, 2), (53, 2, 2),
        (55, 1, 1), (57, 2, 2), (58, 2, 2), (60, 1, 1), (61, 1, 0),
        (65, 1, 1), (70, 1, 0),
    ]


def test_thin_source_span_does_not_fail_outside_its_own_uncertainty() -> None:
    """A four-attempt span cannot condemn a chart that sits inside its interval.

    2024 Broncos LOS 34-37 realized 0.795 against 4/4 source attempts and the
    fixed 0.15 residual failed it, while the released column passed on the same
    input because its plateau happened to be drawn six attempts wide.  The span
    boundary is a property of the chart, so a fixed residual lets the column
    choose the sample it is judged on.  A 4/4 span has a 95% lower bound near
    0.40: a chart at 0.795 is not evidence of anything.

    The sparse span rule stays silent here, while the independent source-shape
    shelf rule still sees a 0.136 expected drop across LOS 34-37.
    """
    chart = SpecialTeamsChart(field_goal=_broncos_2024_cells())
    buckets = _buckets(_broncos_2024_buckets())

    result = qualify_field_goal_chart(chart, source_buckets=buckets)

    assert result.status == "fail"
    assert {d.code for d in result.defects} == {
        "dominant_numeric_value",
        "realized_shelf_against_source_curve",
    }
    assert "plateau_deviates_from_source" not in {d.code for d in result.defects}
    span = next(
        c
        for c in result.source_span_checks
        if c["start_los"] <= 34 and c["end_los"] >= 37 and c.get("source_attempts")
    )
    # 4/4 against a chart at 0.795 was a 0.205 residual under the old rule.
    assert span["source_attempts"] == 4
    assert abs(span["realized"] - span["source_rate"]) > 0.20
    assert span["verdict"] == "faithful"
    # Unproven, but far too large to hide: it stays on the review list.
    assert "span_residual_unproven" in {a.code for a in result.advisories}


def test_well_sampled_span_still_fails_a_flat_wrong_chart() -> None:
    """The Cowboys case: 8 attempts at 0.750 against a chart realizing ~1.00.

    Loosening thin spans must not make the gate inert.  Eight attempts give a
    tight enough interval that a 0.245 residual is a real defect, and this is
    the one failure that survives in the 2024 first-pass corpus.
    """
    chart = SpecialTeamsChart(field_goal=_cowboys_v1_cells())
    buckets = _buckets(_cowboys_2024_buckets())

    result = qualify_field_goal_chart(chart, source_buckets=buckets)

    assert result.status == "fail"
    assert "plateau_deviates_from_source" in {d.code for d in result.defects}
    span = next(
        c
        for c in result.source_span_checks
        if c.get("verdict") == "deviates"
    )
    assert span["source_attempts"] >= 6
    assert span["realized"] > 0.99


def test_plateau_deviating_from_its_source_span_fails() -> None:
    """A flat run that contradicts the team's own attempts is a real defect."""
    field_goal = {roll: "30" for roll in range(10, 40)}
    chart = SpecialTeamsChart(field_goal=field_goal)
    # Chart realizes ~100% from LOS 13 to 30; the source made only half there.
    buckets = _buckets([(20, 4, 2), (30, 4, 2), (40, 4, 2)])

    result = qualify_field_goal_chart(chart, source_buckets=buckets)

    assert result.status == "fail"
    codes = {defect.code for defect in result.defects}
    assert "plateau_deviates_from_source" in codes


def test_texans_v1_collapse_fails_cap_without_plateau_false_positive() -> None:
    """The motivating DATA-052 shape now fails the DATA-053 cap, not thin spans.

    The 2024 Texans source made 26/29 from LOS 10-35 and 4/7 from 37-41.  The
    first calibration pass collapsed onto three values and realized 93.3% over
    LOS 10-14 while the source made 8/10, and 89.7% over LOS 20-23 against 2/3.

    The retired fixed 0.15 residual failed that column.  Those spans hold 10, 7,
    3 and 6 attempts, and an exact 95% interval at those sizes reaches 0.44-0.98,
    0.59-1.00, 0.09-0.99 and 0.22-0.96 -- every charted rate sits inside.  The
    shape is suspicious but the book is too thin to prove a plateau defect, so
    the span stays an advisory.  The single-value cap rejects v1 while the
    source-shape shelf rule also rejects v11's 26-LOS plateau at 89.7%.
    """
    buckets = _buckets(
        [
            (23, 2, 2), (27, 2, 1), (28, 3, 2), (29, 3, 3), (30, 2, 2),
            (33, 2, 2), (34, 2, 2), (35, 3, 3), (38, 1, 1), (39, 1, 1),
            (40, 1, 0), (44, 1, 1), (46, 1, 1), (47, 2, 2), (50, 2, 2),
            (51, 2, 2), (52, 1, 1), (53, 2, 2), (54, 3, 2), (56, 3, 2),
            (58, 1, 0), (59, 2, 2),
        ]
    )
    v11 = {
        10: "6", 11: "7", 12: "9", 13: "36", 14: "36", 15: "36", 16: "35",
        17: "8", 18: "6", 19: "F - 7", 20: "36", 21: "36", 22: "41",
        23: "42", 24: "OFF 5", 25: "42", 26: "41", 27: "36", 28: "36",
        29: "7", 30: "36", 31: "OFF 10", 32: "42", 33: "42", 34: "42",
        35: "42", 36: "42", 37: "42", 38: "41", 39: "9",
    }
    v1 = {
        10: "5", 11: "5", 12: "19", 13: "33", 14: "36", 15: "40", 16: "23",
        17: "9", 18: "5", 19: "5", 20: "27", 21: "42", 22: "42", 23: "42",
        24: "OFF 5", 25: "42", 26: "42", 27: "42", 28: "30", 29: "5",
        30: "42", 31: "OFF 10", 32: "42", 33: "42", 34: "42", 35: "42",
        36: "42", 37: "42", 38: "42", 39: "14",
    }

    current = qualify_field_goal_chart(SpecialTeamsChart(field_goal=v11), source_buckets=buckets)
    broken = qualify_field_goal_chart(SpecialTeamsChart(field_goal=v1), source_buckets=buckets)

    assert current.status == "fail"
    assert {d.code for d in current.defects} == {
        "dominant_numeric_value",
        "realized_shelf_against_source_curve",
    }
    assert current.observed_floor == 6
    assert "span_residual_unproven" not in {a.code for a in current.advisories}

    # The collapse is still visible, just not provable as a plateau from 3-10 attempts.
    assert broken.status == "fail"
    assert {d.code for d in broken.defects} == {"dominant_numeric_value"}
    assert broken.observed_floor == 6
    assert "span_residual_unproven" in {a.code for a in broken.advisories}


def test_threshold_columns_cannot_realize_a_rising_curve() -> None:
    """A maximum-distance chart is monotone by construction.

    Replaces a hand-built "inverted" fixture.  Because a cell is the longest
    kick a row converts and the engine tests ``cell >= distance``, a longer kick
    is always a strict subset of a shorter one; 3,000 random threshold columns
    produced zero inversions.  The gate only needs to prove the sampled curve is
    monotone, which this asserts directly.
    """
    cells = {roll: str(10 + (roll - 10) * 2) for roll in range(10, 40)}
    cells[10] = "OFF 5"
    chart = SpecialTeamsChart(field_goal=cells)

    result = qualify_field_goal_chart(chart)

    probabilities = [result.realized_probabilities[los] for los in sorted(result.realized_probabilities)]
    assert probabilities == sorted(probabilities, reverse=True)
    assert "inverted_curve" not in {defect.code for defect in result.defects}


def test_blocked_attempts_are_excluded_from_span_rates() -> None:
    """Blocked kicks are mishaps, not attempts at the distance, so they are dropped.

    Including them would depress the observed rate and hold the chart to a
    probability it can never realize through a numeric threshold cell.
    """
    field_goal = {roll: "20" for roll in range(10, 40)}
    chart = SpecialTeamsChart(field_goal=field_goal)
    buckets = _buckets([(30, 5, 5), (40, 5, 1)])
    buckets = (buckets[0], FieldGoalDistanceStats(distance=40, attempts=5, made=1, blocked=4))

    result = qualify_field_goal_chart(chart, source_buckets=buckets)

    span = next(
        check
        for check in result.source_span_checks
        if check["start_los"] <= 13 <= check["end_los"]
    )
    assert span["source_attempts"] == 5
    assert span["source_rate"] == pytest.approx(1.0)

    fully_blocked = _buckets([(30, 5, 5), (40, 3, 0)]) + (
        FieldGoalDistanceStats(distance=40, attempts=3, made=0, blocked=3),
    )
    skipped = qualify_field_goal_chart(chart, source_buckets=fully_blocked)
    skipped_span = next(
        check
        for check in skipped.source_span_checks
        if check["start_los"] <= 13 <= check["end_los"]
    )
    assert skipped_span["source_attempts"] == 5


def test_non_mapping_field_goal_is_unqualified_not_a_crash() -> None:
    chart = SpecialTeamsChart()
    chart.field_goal = None  # type: ignore[assignment]

    result = qualify_field_goal_chart(chart)

    assert result.status == "unqualified"
    assert "no numeric field-goal cells" in result.render_compact()


def test_blank_field_goal_cell_is_a_named_defect() -> None:
    field_goal = {roll: "30" for roll in range(10, 40)}
    field_goal[12] = ""
    chart = SpecialTeamsChart(field_goal=field_goal)

    result = qualify_field_goal_chart(chart)

    assert result.status == "fail"
    assert "blank_cell" in {defect.code for defect in result.defects}


def _mishap_cells(block_rows=(), fumble_rows=()) -> dict[int, str]:
    """The known-good ladder with optional mishap rows carved out."""
    cells = dict(healthy_chart().field_goal)
    for roll in block_rows:
        cells[roll] = "BK -7"
    for roll in fumble_rows:
        cells[roll] = "F - 7"
    return cells


def test_source_evidenced_blocks_missing_from_column_is_a_defect() -> None:
    """Observed blocks are real outcomes; dropping them makes the column wrong.

    This is the 2024 corpus regression: the normalized stats carry blocked
    kicks on the distance buckets, and the generator read only an aggregate
    that was absent.  Fourteen teams lost every observed block, one of them
    3/25 attempts.
    """
    buckets = (
        FieldGoalDistanceStats(distance=30, attempts=40, made=28, blocked=2),
        FieldGoalDistanceStats(distance=40, attempts=20, made=10, blocked=1),
    )

    result = qualify_field_goal_chart(
        SpecialTeamsChart(field_goal=_mishap_cells()), source_buckets=buckets,
    )

    codes = {defect.code for defect in result.defects}
    assert "source_blocks_omitted" in codes
    details = next(d for d in result.defects if d.code == "source_blocks_omitted").details
    assert details["source_blocked"] == 3
    assert details["chart_block_cells"] == 0


def test_source_evidenced_blocks_present_is_not_a_defect() -> None:
    """Carrying at least one observed block clears the evidence check."""
    buckets = (
        FieldGoalDistanceStats(distance=30, attempts=40, made=28, blocked=2),
        FieldGoalDistanceStats(distance=40, attempts=20, made=10, blocked=1),
    )

    result = qualify_field_goal_chart(
        SpecialTeamsChart(field_goal=_mishap_cells(block_rows=(20,))),
        source_buckets=buckets,
    )

    assert "source_blocks_omitted" not in {defect.code for defect in result.defects}


def test_column_without_any_mishap_family_is_an_advisory() -> None:
    """Design intent is reported, not enforced, because released data lacks it.

    25 of 28 released 1983 charts carry no field-goal fumble and 18 of 32
    released 2024 charts carry no block.  A hard rule would fail data already
    shipped, so an unevidenced absence stays visible without condemning it.
    """
    result = qualify_field_goal_chart(
        SpecialTeamsChart(field_goal=_mishap_cells()),
    )

    assert result.status == "pass"
    advisories = {advisory.code for advisory in result.advisories}
    assert "no_mishap_result" in advisories
    details = next(
        a for a in result.advisories if a.code == "no_mishap_result"
    ).details
    assert details["missing_families"] == ["block", "fumble"]


def test_column_with_penalty_only_does_not_count_as_a_mishap() -> None:
    """Penalties reroll the kick, so they are not the mishap variety rule."""
    cells = _mishap_cells()
    cells[10] = "OFF 5"
    cells[11] = "DEF 5X"

    result = qualify_field_goal_chart(SpecialTeamsChart(field_goal=cells))

    details = next(
        a for a in result.advisories if a.code == "no_mishap_result"
    ).details
    assert details["missing_families"] == ["block", "fumble"]
    assert details["penalty_cells"] == 2


def test_mishap_coverage_absent_when_both_families_present() -> None:
    """A column with a block and a fumble has nothing to report."""
    result = qualify_field_goal_chart(
        SpecialTeamsChart(
            field_goal=_mishap_cells(block_rows=(20,), fumble_rows=(19,)),
        )
    )

    assert "no_mishap_result" not in {advisory.code for advisory in result.advisories}


def _single_step_chart() -> SpecialTeamsChart:
    return SpecialTeamsChart(
        field_goal={roll: "40" for roll in range(10, 40)}
    )


def _single_step_buckets():
    return _buckets(
        [
            (21, 3, 3, 0),
            (40, 2, 2, 0),
            (57, 2, 2, 0),
            (58, 1, 0, 0),
        ]
    )


def _single_step_exemption(buckets=None) -> SingleStepExemption:
    if buckets is None:
        buckets = _single_step_buckets()
    return SingleStepExemption.from_mapping(
        {
            "season": "2024",
            "team": "Steelers",
            "source_shape": "single-step",
            "source_shape_sha256": field_goal_source_shape_hash(buckets),
            "review_reference": "https://github.com/rtulloh/paydirt/issues/260",
        }
    )


def _non_flat_high_mass_chart() -> SpecialTeamsChart:
    """A 24-value chart with 88/216 mass on 40, matching the review fixture."""
    heavy_rolls = (35, 34, 33, 32, 31, 26, 22)
    remaining = [roll for roll in range(10, 40) if roll not in heavy_rolls]
    cells = {roll: "40" for roll in heavy_rolls}
    for value, roll in enumerate(remaining, start=11):
        cells[roll] = str(value)
    return SpecialTeamsChart(field_goal=cells)


def test_dominant_numeric_value_above_cap_fails_with_offending_value_and_mass() -> None:
    chart = issue_258_chart()

    result = qualify_field_goal_chart(chart, source_make_rate=0.80)

    assert result.status == "fail"
    defect = next(d for d in result.defects if d.code == "dominant_numeric_value")
    assert defect.details["value"] == 35
    assert defect.details["mass"] == 102
    assert defect.details["share"] == pytest.approx(102 / 216)
    assert defect.details["cap"] == pytest.approx(FIELD_GOAL_MAX_VALUE_SHARE)
    assert "35" in defect.message
    assert "102/216" in defect.message
    assert "47.2%" in defect.message
    assert "dominant_numeric_value" in result.render_text()
    assert "max_single_value=35" in result.render_text()
    assert "mass=102/216" in result.render_text()
    assert "realized_p_make_by_los:" in result.render_text()
    assert "LOS 18=0.523" in result.render_text()
    assert "max_value=35" in result.render_compact()
    assert "mass=102/216" in result.render_compact()


def test_reviewed_single_step_exemption_passes_and_stale_hash_fails_closed() -> None:
    chart = _single_step_chart()
    buckets = _single_step_buckets()
    exemption = _single_step_exemption(buckets)

    accepted = qualify_field_goal_chart(
        chart,
        source_buckets=buckets,
        single_step_exemption=exemption,
        season="2024",
        team="Steelers",
    )

    assert accepted.status == "pass"
    assert accepted.max_value_exemption["code"] == "reviewed_single_step_source"
    assert accepted.max_value_exemption["source_shape"] == "single-step"
    assert accepted.max_value_exemption["source_shape_sha256"] == exemption.source_shape_sha256
    assert accepted.max_value_exemption["review_reference"] == exemption.review_reference
    assert "single-step" in accepted.render_text()

    changed_buckets = buckets + _buckets([(60, 1, 0, 1)])
    stale = qualify_field_goal_chart(
        chart,
        source_buckets=changed_buckets,
        single_step_exemption=exemption,
        season="2024",
        team="Steelers",
    )

    assert stale.status == "fail"
    invalid = next(d for d in stale.defects if d.code == "invalid_single_step_exemption")
    assert invalid.details["reason"] == "stale_source_shape_hash"
    assert "dominant_numeric_value" in {d.code for d in stale.defects}


def test_exemption_cannot_override_a_decaying_source_shape() -> None:
    buckets = _buckets([(21, 3, 3, 0), (40, 2, 1, 0), (57, 2, 0, 0)])
    exemption = _single_step_exemption(buckets)

    result = qualify_field_goal_chart(
        _single_step_chart(),
        source_buckets=buckets,
        single_step_exemption=exemption,
        season="2024",
        team="Steelers",
    )

    invalid = next(d for d in result.defects if d.code == "invalid_single_step_exemption")
    assert invalid.details["reason"] == "not_single_step_source"
    assert "dominant_numeric_value" in {d.code for d in result.defects}


def test_exemption_cannot_override_a_non_flat_chart() -> None:
    buckets = _single_step_buckets()
    exemption = _single_step_exemption(buckets)

    result = qualify_field_goal_chart(
        _non_flat_high_mass_chart(),
        source_buckets=buckets,
        single_step_exemption=exemption,
        season="2024",
        team="Steelers",
    )

    assert result.status == "fail"
    assert result.max_value_exemption == {}
    invalid = next(d for d in result.defects if d.code == "invalid_single_step_exemption")
    assert invalid.details["reason"] == "chart_not_flat_single_step"
    assert invalid.details["expected_numeric_value"] == 40
    assert 40 in invalid.details["chart_numeric_values"]
    assert "dominant_numeric_value" in {d.code for d in result.defects}


def test_exemption_requires_flat_chart_to_match_source_step_threshold() -> None:
    buckets = _single_step_buckets()
    exemption = _single_step_exemption(buckets)
    wrong_threshold = SpecialTeamsChart(
        field_goal={roll: "38" for roll in range(10, 40)}
    )

    result = qualify_field_goal_chart(
        wrong_threshold,
        source_buckets=buckets,
        single_step_exemption=exemption,
        season="2024",
        team="Steelers",
    )

    invalid = next(d for d in result.defects if d.code == "invalid_single_step_exemption")
    assert invalid.details["reason"] == "chart_not_flat_single_step"
    assert invalid.details["expected_numeric_value"] == 40
    assert invalid.details["chart_numeric_values"] == [38]


def test_flat_single_step_chart_with_mishap_rows_still_passes() -> None:
    cells = {roll: "40" for roll in range(10, 40)}
    cells[10] = "BLOCK"
    cells[11] = "F - 7"
    cells[12] = "OFF 5"
    buckets = _single_step_buckets()

    result = qualify_field_goal_chart(
        SpecialTeamsChart(field_goal=cells),
        source_buckets=buckets,
        single_step_exemption=_single_step_exemption(buckets),
        season="2024",
        team="Steelers",
    )

    assert result.status == "pass"
    assert result.max_value_exemption["code"] == "reviewed_single_step_source"


def test_audit_cli_reports_realized_los_and_honors_reviewed_exemption(
    tmp_path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import json
    from types import SimpleNamespace

    import paydirt.chart_loader as loader
    import scripts.audit_generated_charts as cli

    team_dir = tmp_path / "2024/Steelers"
    team_dir.mkdir(parents=True)
    (team_dir / "special.csv").write_text("Synthetic marker; loader is patched\n")
    monkeypatch.setattr(
        loader,
        "load_team_chart",
        lambda _path: SimpleNamespace(special_teams=_single_step_chart()),
    )
    stats_dir = tmp_path / "stats"
    stats_dir.mkdir()
    buckets = [
        {"distance": 21, "attempts": 3, "made": 3, "blocked": 0},
        {"distance": 40, "attempts": 2, "made": 2, "blocked": 0},
        {"distance": 57, "attempts": 2, "made": 2, "blocked": 0},
        {"distance": 58, "attempts": 1, "made": 0, "blocked": 0},
    ]
    (stats_dir / "Steelers.json").write_text(json.dumps({
        "team_name": "Steelers",
        "special_teams": {
            "field_goal": {"attempts": 8, "made": 7},
            "field_goal_by_distance": buckets,
        },
    }))

    empty = tmp_path / "empty.json"
    empty.write_text(json.dumps({"schema_version": 1, "exemptions": []}))
    failed_output = tmp_path / "failed.json"
    assert cli.main([
        "--season-dir", str(tmp_path / "2024"),
        "--fg-qualify",
        "--fg-source-stats", str(stats_dir),
        "--fg-single-step-exemptions", str(empty),
        "--output", str(failed_output),
    ]) == 1
    failed = json.loads(failed_output.read_text())
    failed_team = failed["teams"]["Steelers"]
    assert failed_team["status"] == "fail"
    assert failed_team["max_single_value"] == 40
    assert failed_team["max_single_value_mass"] == 216
    assert failed_team["realized_probabilities"]["1"] == pytest.approx(1.0)
    assert "realized_p_make_by_los:" in failed_team["report"]
    assert "max_value=40" in failed_team["summary"]

    reviewed = tmp_path / "reviewed.json"
    reviewed.write_text(json.dumps({
        "schema_version": 1,
        "exemptions": [
            {
                "season": "2024",
                "team": "Steelers",
                "source_shape": "single-step",
                "source_shape_sha256": field_goal_source_shape_hash(
                    _buckets([
                        (21, 3, 3, 0),
                        (40, 2, 2, 0),
                        (57, 2, 2, 0),
                        (58, 1, 0, 0),
                    ])
                ),
                "review_reference": "https://github.com/rtulloh/paydirt/issues/260",
            }
        ],
    }))
    passed_output = tmp_path / "passed.json"
    assert cli.main([
        "--season-dir", str(tmp_path / "2024"),
        "--fg-qualify",
        "--fg-source-stats", str(stats_dir),
        "--fg-single-step-exemptions", str(reviewed),
        "--output", str(passed_output),
    ]) == 0
    passed = json.loads(passed_output.read_text())
    assert passed["passed"] is True
    assert passed["teams"]["Steelers"]["max_value_exemption"]["source_shape"] == "single-step"


def test_audit_cli_fails_closed_on_stale_exemption_hash(
    tmp_path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import json
    from types import SimpleNamespace

    import paydirt.chart_loader as loader
    import scripts.audit_generated_charts as cli

    team_dir = tmp_path / "2024/Steelers"
    team_dir.mkdir(parents=True)
    (team_dir / "special.csv").write_text("Synthetic marker; loader is patched\n")
    monkeypatch.setattr(
        loader,
        "load_team_chart",
        lambda _path: SimpleNamespace(special_teams=_single_step_chart()),
    )
    stats_dir = tmp_path / "stats"
    stats_dir.mkdir()
    original_buckets = _single_step_buckets()
    (stats_dir / "Steelers.json").write_text(json.dumps({
        "team_name": "Steelers",
        "special_teams": {
            "field_goal": {"attempts": 9, "made": 7},
            "field_goal_by_distance": [
                {"distance": 21, "attempts": 3, "made": 3, "blocked": 0},
                {"distance": 40, "attempts": 2, "made": 2, "blocked": 0},
                {"distance": 57, "attempts": 2, "made": 2, "blocked": 0},
                {"distance": 58, "attempts": 1, "made": 0, "blocked": 0},
                {"distance": 60, "attempts": 1, "made": 0, "blocked": 1},
            ],
        },
    }))
    reviewed = tmp_path / "stale.json"
    reviewed.write_text(json.dumps({
        "schema_version": 1,
        "exemptions": [
            {
                "season": "2024",
                "team": "Steelers",
                "source_shape": "single-step",
                "source_shape_sha256": field_goal_source_shape_hash(original_buckets),
                "review_reference": "https://github.com/rtulloh/paydirt/issues/260",
            }
        ],
    }))
    output = tmp_path / "stale-output.json"
    assert cli.main([
        "--season-dir", str(tmp_path / "2024"),
        "--fg-qualify",
        "--fg-source-stats", str(stats_dir),
        "--fg-single-step-exemptions", str(reviewed),
        "--output", str(output),
    ]) == 1
    result = json.loads(output.read_text())
    defects = result["teams"]["Steelers"]["defects"]
    invalid = next(d for d in defects if d["code"] == "invalid_single_step_exemption")
    assert invalid["details"]["reason"] == "stale_source_shape_hash"


def test_cardinals_and_buccaneers_shaped_columns_pass_qualification() -> None:
    """DATA-054: the two reported 1983 cliff shapes now pass the gate."""
    cardinals = _buckets([
        (19, 1, 0, 0), (22, 1, 1, 0), (23, 1, 1, 0), (24, 1, 0, 0),
        (25, 1, 1, 0), (27, 1, 0, 0), (28, 1, 1, 0), (30, 1, 0, 0),
        (33, 1, 1, 0), (34, 2, 1, 0), (35, 1, 0, 0), (38, 2, 0, 0),
        (39, 1, 1, 0), (40, 1, 0, 0), (42, 2, 1, 0), (43, 2, 2, 0),
        (45, 1, 0, 0), (47, 2, 2, 0), (48, 2, 1, 0), (52, 2, 2, 0),
        (54, 1, 0, 0),
    ])
    buccaneers = _buckets([
        (20, 2, 2, 0), (22, 1, 1, 0), (23, 1, 0, 0), (26, 1, 1, 0),
        (27, 1, 1, 0), (28, 1, 1, 0), (29, 2, 1, 0), (31, 1, 0, 0),
        (33, 1, 0, 0), (35, 1, 0, 0), (39, 1, 0, 0), (40, 1, 1, 0),
        (41, 1, 0, 0), (43, 1, 0, 0), (47, 3, 0, 0), (48, 1, 1, 0),
        (49, 1, 1, 0), (50, 2, 0, 0), (57, 1, 0, 0),
    ])

    for buckets in (cardinals, buccaneers):
        column = _field_goal_column(buckets, seed=8306)
        result = qualify_field_goal_chart(
            SpecialTeamsChart(field_goal=column),
            source_buckets=buckets,
        )
        probabilities = [
            result.realized_probabilities[los]
            for los in sorted(result.realized_probabilities)
        ]

        assert result.status == "pass"
        assert "dominant_numeric_value" not in {d.code for d in result.defects}
        assert "plateau_deviates_from_source" not in {d.code for d in result.defects}
        assert "realized_shelf_against_source_curve" not in {
            d.code for d in result.defects
        }
        assert result.max_single_value_share <= FIELD_GOAL_MAX_VALUE_SHARE
        assert probabilities == sorted(probabilities, reverse=True)
        assert max((plateau.length for plateau in result.plateaus), default=0) <= 5


def _decaying_walk_source() -> tuple[FieldGoalDistanceStats, ...]:
    """A source that drops from 60% to 40% to 20% across the supported range."""
    return _buckets(
        [(20, 10, 6), (25, 10, 6), (30, 10, 4), (35, 10, 4), (40, 10, 2), (45, 10, 2)]
    )


def _shelving_below_cap_chart() -> SpecialTeamsChart:
    """Three wide flat plateaus; no single value exceeds the 40% cap."""
    field_goal = {roll: "NG" for roll in range(10, 40)}
    for roll in (24, 34, 35):
        field_goal[roll] = "10"
    for roll in (21, 25, 30, 33):
        field_goal[roll] = "20"
    for roll in (22, 23, 26, 31, 32):
        field_goal[roll] = "30"
    return SpecialTeamsChart(field_goal=field_goal)


def test_unsupported_shelf_below_cap_fails_against_source_curve() -> None:
    """A flat shelf below the 40% cap still fails when the source decays."""
    result = qualify_field_goal_chart(
        _shelving_below_cap_chart(),
        source_buckets=_decaying_walk_source(),
    )
    codes = {defect.code for defect in result.defects}

    assert "dominant_numeric_value" not in codes
    assert "plateau_deviates_from_source" not in codes
    shelves = [
        defect
        for defect in result.defects
        if defect.code == "realized_shelf_against_source_curve"
    ]
    assert [shelf.details["start_los"] for shelf in shelves] == [3, 11, 21]
    assert shelves[2].details["end_los"] == 30
    flagged = shelves[1]
    assert flagged.details["end_los"] == 20
    assert flagged.details["probability"] == pytest.approx(86 / 216)
    assert flagged.details["expected_slide"] >= 0.12
    assert flagged.details["expected_slide"] == pytest.approx(0.17, abs=0.01)
    assert "LOS 11-20" in flagged.message


def test_decay_generated_from_source_has_no_source_curve_shelf_defect() -> None:
    """The generated column for a decaying source decays with it."""
    buckets = _decaying_walk_source()
    column = _field_goal_column(buckets, seed=8306)

    result = qualify_field_goal_chart(
        SpecialTeamsChart(field_goal=column), source_buckets=buckets
    )

    assert result.status == "pass"
    assert "realized_shelf_against_source_curve" not in {
        defect.code for defect in result.defects
    }


def test_saturated_plateau_is_not_treated_as_a_realized_shelf() -> None:
    """A near-100% plateau is saturation, not a shelving defect."""
    field_goal = {roll: str(20 + (roll - 10) % 20) for roll in range(10, 40)}
    field_goal[19] = "NG"
    field_goal[23] = "NG"

    result = qualify_field_goal_chart(
        SpecialTeamsChart(field_goal=field_goal),
        source_buckets=_decaying_walk_source(),
    )

    assert "realized_shelf_against_source_curve" not in {
        defect.code for defect in result.defects
    }


def test_public_2026_field_goal_columns_pass_without_source_shape_evidence() -> None:
    """Public 2026 sample teams stay valid controls for the gate."""
    from pathlib import Path

    from paydirt.chart_loader import load_team_chart

    root = Path(__file__).resolve().parents[1] / "seasons/2026"
    for team in ("Ironclads", "Thunderhawks"):
        chart = load_team_chart(str(root / team))
        result = qualify_field_goal_chart(chart.special_teams)

        assert result.status == "pass"
        assert result.defects == ()
        assert result.max_single_value_share <= FIELD_GOAL_MAX_VALUE_SHARE


def test_reviewed_single_step_exemption_config_pins_bears_and_steelers() -> None:
    """The reviewed config is limited to the two genuine 2024 single-step teams."""
    from pathlib import Path

    root = Path(__file__).resolve().parents[1]
    exemptions = load_single_step_exemptions(
        root / "config/chart-validation/fg-single-step-exemptions.json"
    )

    assert set(exemptions) == {("2024", "Bears"), ("2024", "Steelers")}
    assert {
        key: exemption.source_shape_sha256 for key, exemption in exemptions.items()
    } == {
        ("2024", "Bears"): "b07166a3c0530201707b3fd638f5a47b8d667c6f671f1313e197f42f4d5c8fb4",
        ("2024", "Steelers"): "28f3484a98fcd66c9b7ba77d808688a2f4448aef2e55cdb6691e6d16b15ec33f",
    }
    for exemption in exemptions.values():
        assert exemption.season == "2024"
        assert exemption.source_shape == "single-step"
        assert exemption.review_reference.endswith("/260")


def test_exemption_without_source_buckets_fails_closed_instead_of_raising() -> None:
    """An exemption must report a defect when no source buckets were supplied."""
    buckets = _single_step_buckets()
    result = qualify_field_goal_chart(
        _single_step_chart(),
        source_buckets=None,
        single_step_exemption=_single_step_exemption(buckets),
        season="2024",
        team="Steelers",
    )

    invalid = next(d for d in result.defects if d.code == "invalid_single_step_exemption")
    assert invalid.details["reason"] == "missing_source_buckets"
    assert result.status == "fail"


@pytest.mark.parametrize(
    ("option", "payload_name", "payload"),
    [
        (
            "--fg-calibration",
            "calibration.json",
            {"teams": {"Cardinals": {"field_goal": {"attempts": 10, "made": 5}}}},
        ),
        (
            "--fg-source-stats",
            "stats/Cardinals.json",
            {
                "team_name": "Cardinals",
                "special_teams": {"field_goal": {"attempts": 10, "made": 5}},
            },
        ),
    ],
)
def test_audit_cli_requires_exact_supplied_source_coverage(
    tmp_path, monkeypatch: pytest.MonkeyPatch, option: str, payload_name: str, payload: dict
) -> None:
    """An explicit calibration or stats source must cover every chart team."""
    import json
    from types import SimpleNamespace

    import paydirt.chart_loader as loader
    import scripts.audit_generated_charts as cli

    for team in ("Cardinals", "Eagles"):
        team_dir = tmp_path / "1983" / team
        team_dir.mkdir(parents=True)
        (team_dir / "special.csv").write_text("Synthetic marker; loader is patched\n")
    monkeypatch.setattr(
        loader,
        "load_team_chart",
        lambda _path: SimpleNamespace(special_teams=healthy_chart()),
    )
    source = tmp_path / payload_name
    source.parent.mkdir(parents=True, exist_ok=True)
    source.write_text(json.dumps(payload))
    output = tmp_path / "out.json"

    assert cli.main([
        "--season-dir", str(tmp_path / "1983"),
        "--fg-qualify",
        option, str(source),
        "--output", str(output),
    ]) == 1
    result = json.loads(output.read_text())
    assert result["passed"] is False
    assert "Eagles" in result["errors"][0]


def test_audit_cli_calibration_without_distance_buckets_fails(
    tmp_path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A calibration entry with no usable distance buckets cannot pass."""
    import json
    from types import SimpleNamespace

    import paydirt.chart_loader as loader
    import scripts.audit_generated_charts as cli

    for team in ("Cardinals", "Eagles"):
        team_dir = tmp_path / "1983" / team
        team_dir.mkdir(parents=True)
        (team_dir / "special.csv").write_text("Synthetic marker; loader is patched\n")
    monkeypatch.setattr(
        loader,
        "load_team_chart",
        lambda _path: SimpleNamespace(special_teams=healthy_chart()),
    )
    source = tmp_path / "calibration.json"
    source.write_text(json.dumps({
        "teams": {
            team: {"field_goal": {"attempts": 10, "made": 5}}
            for team in ("Cardinals", "Eagles")
        },
    }))
    output = tmp_path / "out.json"

    assert cli.main([
        "--season-dir", str(tmp_path / "1983"),
        "--fg-qualify",
        "--fg-calibration", str(source),
        "--output", str(output),
    ]) == 1
    result = json.loads(output.read_text())
    assert result["passed"] is False
    assert "distance buckets" in result["errors"][0]
    assert "Cardinals" in result["errors"][0]


def test_audit_cli_source_stats_without_distance_buckets_fails(
    tmp_path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A stats entry with no usable distance buckets cannot pass."""
    import json
    from types import SimpleNamespace

    import paydirt.chart_loader as loader
    import scripts.audit_generated_charts as cli

    for team in ("Cardinals", "Eagles"):
        team_dir = tmp_path / "1983" / team
        team_dir.mkdir(parents=True)
        (team_dir / "special.csv").write_text("Synthetic marker; loader is patched\n")
    monkeypatch.setattr(
        loader,
        "load_team_chart",
        lambda _path: SimpleNamespace(special_teams=healthy_chart()),
    )
    stats_dir = tmp_path / "stats"
    stats_dir.mkdir()
    for team in ("Cardinals", "Eagles"):
        (stats_dir / f"{team}.json").write_text(json.dumps({
            "team_name": team,
            "special_teams": {"field_goal": {"attempts": 10, "made": 5}},
        }))
    output = tmp_path / "out.json"

    assert cli.main([
        "--season-dir", str(tmp_path / "1983"),
        "--fg-qualify",
        "--fg-source-stats", str(stats_dir),
        "--output", str(output),
    ]) == 1
    result = json.loads(output.read_text())
    assert result["passed"] is False
    assert "distance buckets" in result["errors"][0]
    assert "Cardinals" in result["errors"][0]


def test_audit_cli_source_stats_coverage_checked_independently_of_calibration(
    tmp_path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A partial stats directory cannot be masked by a complete calibration file."""
    import json
    from types import SimpleNamespace

    import paydirt.chart_loader as loader
    import scripts.audit_generated_charts as cli

    for team in ("Cardinals", "Eagles"):
        team_dir = tmp_path / "1983" / team
        team_dir.mkdir(parents=True)
        (team_dir / "special.csv").write_text("Synthetic marker; loader is patched\n")
    monkeypatch.setattr(
        loader,
        "load_team_chart",
        lambda _path: SimpleNamespace(special_teams=healthy_chart()),
    )
    buckets = [{"distance": 23, "attempts": 2, "made": 2, "blocked": 0}]
    calibration = tmp_path / "calibration.json"
    calibration.write_text(json.dumps({
        "teams": {
            team: {"field_goal": {"attempts": 2, "made": 2}, "field_goal_by_distance": buckets}
            for team in ("Cardinals", "Eagles")
        },
    }))
    stats_dir = tmp_path / "stats"
    stats_dir.mkdir()
    (stats_dir / "Cardinals.json").write_text(json.dumps({
        "team_name": "Cardinals",
        "special_teams": {
            "field_goal": {"attempts": 2, "made": 2},
            "field_goal_by_distance": buckets,
        },
    }))
    output = tmp_path / "out.json"

    assert cli.main([
        "--season-dir", str(tmp_path / "1983"),
        "--fg-qualify",
        "--fg-calibration", str(calibration),
        "--fg-source-stats", str(stats_dir),
        "--output", str(output),
    ]) == 1
    result = json.loads(output.read_text())
    assert result["passed"] is False
    assert "Eagles" in result["errors"][0]
