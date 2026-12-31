"""Synthetic regressions for canonical field-goal source-shape evidence."""

from __future__ import annotations

import json

import pytest

from paydirt.chart_generator import FieldGoalDistanceStats
from paydirt.fg_source_shape import (
    FIELD_GOAL_MAX_VALUE_SHARE,
    SingleStepExemption,
    field_goal_source_shape,
    field_goal_source_shape_hash,
    is_single_step_source,
    load_single_step_exemptions,
    single_step_chart_threshold,
    validate_single_step_exemption,
)


def _buckets(rows):
    return tuple(FieldGoalDistanceStats(*row) for row in rows)


def _single_step_buckets():
    return _buckets([(21, 3, 3), (40, 2, 2), (57, 2, 2), (58, 1, 0)])


def _exemption_payload(
    buckets=None,
    *,
    season: str = "2024",
    team: str = "Steelers",
    reference: str = "https://github.com/rtulloh/paydirt/issues/260",
):
    if buckets is None:
        buckets = _single_step_buckets()
    return {
        "season": season,
        "team": team,
        "source_shape": "single-step",
        "source_shape_sha256": field_goal_source_shape_hash(buckets),
        "review_reference": reference,
    }


def test_single_step_shape_ignores_blocked_only_buckets() -> None:
    assert FIELD_GOAL_MAX_VALUE_SHARE == pytest.approx(0.40)
    assert is_single_step_source(_single_step_buckets())
    assert is_single_step_source(
        _buckets([(21, 3, 3), (40, 2, 2), (57, 2, 2), (58, 1, 0), (60, 1, 0, 1)])
    )
    assert is_single_step_source(
        _buckets([(21, 4, 3, 1), (40, 2, 2), (58, 1, 0)])
    )


def test_decaying_or_empty_shapes_are_not_single_step() -> None:
    assert not is_single_step_source(_buckets([(21, 3, 3), (40, 2, 1), (57, 2, 0)]))
    assert not is_single_step_source(_buckets([(21, 3, 3), (40, 2, 0), (57, 2, 2)]))
    assert not is_single_step_source(_buckets([(21, 3, 0), (40, 2, 0)]))
    assert not is_single_step_source(())
    with pytest.raises(ValueError):
        is_single_step_source(_buckets([(21, 1, 1, 2)]))


def test_single_step_chart_threshold_converts_longest_make_to_chart_los() -> None:
    assert single_step_chart_threshold(_single_step_buckets()) == 40
    assert single_step_chart_threshold(
        _buckets([(21, 3, 3), (40, 2, 2), (57, 2, 2), (58, 1, 0), (60, 1, 0, 1)])
    ) == 40
    assert single_step_chart_threshold(
        _buckets([(21, 3, 3), (40, 2, 1), (57, 2, 0)])
    ) is None
    assert single_step_chart_threshold(()) is None


def test_source_shape_hash_is_canonical_and_binds_blocked_only_buckets() -> None:
    forward = _buckets([(21, 3, 3), (40, 2, 2), (57, 2, 2), (58, 1, 0)])
    reverse = tuple(reversed(forward))

    digest = field_goal_source_shape_hash(forward)
    assert len(digest) == 64
    assert digest == field_goal_source_shape_hash(reverse)
    assert field_goal_source_shape(forward) == [
        {"distance": 21, "attempts": 3, "made": 3, "blocked": 0},
        {"distance": 40, "attempts": 2, "made": 2, "blocked": 0},
        {"distance": 57, "attempts": 2, "made": 2, "blocked": 0},
        {"distance": 58, "attempts": 1, "made": 0, "blocked": 0},
    ]

    with_blocked_only = forward + _buckets([(60, 1, 0, 1)])
    assert field_goal_source_shape_hash(with_blocked_only) != digest
    with_zero_attempt = forward + _buckets([(62, 0, 0)])
    assert field_goal_source_shape_hash(with_zero_attempt) == digest


def test_valid_exemption_config_loads_and_validates(tmp_path) -> None:
    path = tmp_path / "exemptions.json"
    path.write_text(json.dumps({
        "schema_version": 1,
        "exemptions": [_exemption_payload()],
    }))

    loaded = load_single_step_exemptions(path)
    exemption = loaded[("2024", "Steelers")]

    assert exemption.source_shape == "single-step"
    assert exemption.review_reference == "https://github.com/rtulloh/paydirt/issues/260"
    assert exemption.to_dict() == _exemption_payload()
    assert validate_single_step_exemption(
        exemption, _single_step_buckets(), season="2024", team="Steelers"
    ) is None
    assert validate_single_step_exemption(
        exemption, _single_step_buckets(), season="2023", team="Steelers"
    ) == "season_mismatch"
    assert validate_single_step_exemption(
        exemption, _single_step_buckets(), season="2024", team="Bears"
    ) == "team_mismatch"


def test_exemption_config_rejects_duplicate_json_keys(tmp_path) -> None:
    duplicate_key = tmp_path / "duplicate-key.json"
    duplicate_key.write_text(
        '{"schema_version": 1, "schema_version": 1, "exemptions": []}'
    )
    with pytest.raises(ValueError, match="Duplicate JSON key"):
        load_single_step_exemptions(duplicate_key)

    duplicate_entry = tmp_path / "duplicate-entry.json"
    entry = _exemption_payload()
    duplicate_entry.write_text(json.dumps({
        "schema_version": 1,
        "exemptions": [entry, dict(entry)],
    }))
    with pytest.raises(ValueError, match="Duplicate exemption"):
        load_single_step_exemptions(duplicate_entry)


@pytest.mark.parametrize(
    "payload",
    [
        [],
        {},
        {"schema_version": True, "exemptions": []},
        {"schema_version": 2, "exemptions": []},
        {"schema_version": 1, "exemptions": [], "notes": "extra"},
        {"schema_version": 1, "exemptions": [{"season": "2024"}]},
        {"schema_version": 1, "exemptions": [{**_exemption_payload(), "notes": "extra"}]},
    ],
)
def test_exemption_config_rejects_invalid_schema(tmp_path, payload) -> None:
    path = tmp_path / "invalid.json"
    path.write_text(json.dumps(payload))
    with pytest.raises(ValueError):
        load_single_step_exemptions(path)


def test_exemption_config_requires_list_and_mapping(tmp_path) -> None:
    non_list = tmp_path / "non-list.json"
    non_list.write_text(json.dumps({"schema_version": 1, "exemptions": {}}))
    with pytest.raises(TypeError, match="exemptions must be a list"):
        load_single_step_exemptions(non_list)

    non_mapping = tmp_path / "non-mapping.json"
    non_mapping.write_text(json.dumps({"schema_version": 1, "exemptions": [[]]}))
    with pytest.raises(TypeError, match="JSON object"):
        load_single_step_exemptions(non_mapping)


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("season", 2024),
        ("season", "24"),
        ("team", ""),
        ("source_shape", "decaying"),
        ("source_shape_sha256", "abc"),
        ("source_shape_sha256", "A" * 64),
        ("review_reference", ""),
        ("review_reference", "unreviewed"),
        ("review_reference", "pending"),
        ("review_reference", "https://example.com/review"),
    ],
)
def test_exemption_config_rejects_invalid_field_values(tmp_path, field, value) -> None:
    entry = _exemption_payload()
    entry[field] = value
    path = tmp_path / "invalid-field.json"
    path.write_text(json.dumps({"schema_version": 1, "exemptions": [entry]}))
    with pytest.raises(ValueError):
        load_single_step_exemptions(path)


def test_exemption_validation_rejects_stale_hash_and_decaying_shape() -> None:
    original = _single_step_buckets()
    exemption = SingleStepExemption.from_mapping(_exemption_payload(original))

    blocked_only_changed = original + _buckets([(60, 1, 0, 1)])
    assert validate_single_step_exemption(exemption, blocked_only_changed) == (
        "stale_source_shape_hash"
    )

    decaying = _buckets([(21, 3, 3), (40, 2, 1), (57, 2, 0)])
    decaying_exemption = SingleStepExemption.from_mapping(
        _exemption_payload(decaying)
    )
    assert validate_single_step_exemption(decaying_exemption, decaying) == (
        "not_single_step_source"
    )
    assert validate_single_step_exemption(exemption, ()) == "missing_source_buckets"

    unsupported = SingleStepExemption(
        season="2024",
        team="Steelers",
        source_shape="decaying",
        source_shape_sha256=field_goal_source_shape_hash(original),
        review_reference="https://github.com/rtulloh/paydirt/issues/260",
    )
    assert validate_single_step_exemption(unsupported, original) == "unsupported_source_shape"


def test_source_bucket_counts_reject_missing_and_impossible_values() -> None:
    with pytest.raises(ValueError, match="integer counts"):
        field_goal_source_shape([object()])
    with pytest.raises(ValueError, match="distance must be positive"):
        field_goal_source_shape(_buckets([(0, 1, 1)]))
    with pytest.raises(ValueError, match="cannot be negative"):
        field_goal_source_shape(_buckets([(21, -1, 0)]))
    with pytest.raises(ValueError, match="makes cannot exceed attempts"):
        field_goal_source_shape(_buckets([(21, 1, 2)]))
    with pytest.raises(ValueError, match="blocks cannot exceed attempts"):
        field_goal_source_shape(_buckets([(21, 1, 0, 2)]))
    with pytest.raises(ValueError, match="makes plus blocks"):
        field_goal_source_shape(_buckets([(21, 1, 1, 1)]))


def test_single_step_exemption_mapping_requires_exact_keys() -> None:
    payload = _exemption_payload()
    with pytest.raises(ValueError):
        SingleStepExemption.from_mapping({**payload, "notes": "extra"})
    with pytest.raises(ValueError):
        SingleStepExemption.from_mapping(
            {key: value for key, value in payload.items() if key != "review_reference"}
        )


def test_survival_curve_enforces_minimum_steepness() -> None:
    from paydirt.fg_source_shape import (
        FIELD_GOAL_MIN_SURVIVAL_STEEPNESS,
        field_goal_survival_curve,
    )

    buckets = _buckets([(21, 10, 8), (31, 10, 7), (41, 10, 6), (51, 10, 5)])

    curve = field_goal_survival_curve(buckets)

    assert curve is not None
    assert curve.steepness == pytest.approx(FIELD_GOAL_MIN_SURVIVAL_STEEPNESS)


def test_survival_curve_calibrates_to_source_rate_and_clamps_support() -> None:
    from paydirt.fg_source_shape import field_goal_survival_curve

    buckets = _buckets(
        [(22, 8, 7), (32, 8, 5), (42, 8, 3), (50, 4, 1), (65, 120, 0)]
    )

    curve = field_goal_survival_curve(buckets)

    assert curve is not None
    assert curve.maximum_chart_distance == 50 - 17
    assert curve.probability(curve.maximum_chart_distance + 1) == 0.0
    assert curve.probability(curve.maximum_chart_distance) > 0.0
    source_rate = 16 / 148
    calibrated = sum(
        (bucket.attempts - bucket.blocked)
        * curve.probability(bucket.distance - 17)
        for bucket in buckets
    ) / sum(bucket.attempts - bucket.blocked for bucket in buckets)
    assert calibrated == pytest.approx(source_rate, abs=0.02)
