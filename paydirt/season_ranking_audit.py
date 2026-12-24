"""Repeatable season-ranking QA receipts for generated charts.

The audit measures whether generated charts preserve source season rankings.
Every metric is a review prompt: no value is a pass/fail gate. Historical and
private source paths are supplied by a local configuration file and are never
required by unit tests.
"""

from __future__ import annotations

import contextlib
import csv
import gzip
import hashlib
import io
import json
import math
import random
import statistics
from collections import Counter, defaultdict
from collections.abc import Mapping, Sequence
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from .empirical_adjustment import (
    _PASS_CHARTS,
    _RUN_CHARTS,
    _category,
    _passing_attempt_yards,
    _result_yards,
    fit_additive_effects,
)
from .normalized_stats import load_validated_normalized_stats
from .pfr_play_by_play import EmpiricalPlay

AUDIT_SCHEMA_VERSION = 1
AUDIT_NAME = "season-ranking-qa-receipt"
DEFAULT_CLASSIFICATION_SEED = 8306
DEFAULT_PROFILE_SHRINKAGE = 24.0
TOP_BOTTOM_WINDOW = 5
VOLUME_DIAGNOSTIC_CLASS = "volume_pace_inclusive_diagnostic"
_ATTEMPT_CATEGORIES = frozenset(
    {
        "numeric",
        "fumble",
        "touchdown",
        "incomplete",
        "interception",
        "retained_incompletion",
    }
)
_SOURCE_BASIS = {
    "normalized_stats": "normalized source totals",
    "nflverse_weekly": "actual weekly source totals",
}
_SEASON_KEYS = {
    "charts_dir",
    "schedule",
    "team_map",
    "manifest",
    "manifest_inputs",
    "source",
    "profile",
}
_SOURCE_KEYS = {
    "normalized_stats": {"kind", "stats_dir"},
    "nflverse_weekly": {"kind", "weekly"},
}
_PROFILE_KEYS = {
    "pfr_pbp": {
        "kind",
        "html_dir",
        "through_date",
        "classification_seed",
        "ledger_path",
        "fumble_gain_policy",
        "fumble_exclusion_policy",
        "source_scope",
        "diagnostic_fg_review",
        "shrinkage",
    },
    "nflverse_pbp": {
        "kind",
        "path",
        "classification_seed",
        "fumble_gain_policy",
        "fumble_projection_mode",
        "fumble_reviews",
        "fumble_reviews_verification",
        "shrinkage",
    },
}


@dataclass(frozen=True)
class CategorySpec:
    """One season-ranking category and its comparison recipe."""

    metric: str
    direction: str
    definition: str
    profile_source: str
    primary_category: str | None = None

    @property
    def higher_is_better(self) -> bool:
        return self.direction == "higher_is_better"


CATEGORIES: dict[str, CategorySpec] = {
    "rushing_offense": CategorySpec(
        "rush_off_ypa", "higher_is_better", "rushing yards per attempt", "rushing"
    ),
    "passing_offense": CategorySpec(
        "pass_off_ypa", "higher_is_better", "gross passing yards per attempt", "passing"
    ),
    "rushing_defense": CategorySpec(
        "rush_def_ypa", "lower_is_better", "opponent rushing yards per attempt", "rushing"
    ),
    "passing_defense": CategorySpec(
        "pass_def_ypa",
        "lower_is_better",
        "opponent gross passing yards per attempt",
        "passing",
    ),
    "total_offense": CategorySpec(
        "total_off_ypp", "higher_is_better", "net scrimmage yards per play", "total"
    ),
    "total_defense": CategorySpec(
        "total_def_ypp", "lower_is_better", "net scrimmage yards allowed per play", "total"
    ),
    "scoring_offense": CategorySpec(
        "points_off_pg", "higher_is_better", "points per game", "scoring"
    ),
    "scoring_defense": CategorySpec(
        "points_def_pg", "lower_is_better", "points allowed per game", "scoring"
    ),
}

VOLUME_DIAGNOSTICS: dict[str, CategorySpec] = {
    "rushing_offense_yards_per_game": CategorySpec(
        "rush_off_ypg",
        "higher_is_better",
        "rushing yards per game",
        "rushing",
        "rushing_offense",
    ),
    "passing_offense_yards_per_game": CategorySpec(
        "pass_off_ypg",
        "higher_is_better",
        "gross passing yards per game",
        "passing",
        "passing_offense",
    ),
    "total_offense_yards_per_game": CategorySpec(
        "total_off_ypg",
        "higher_is_better",
        "net scrimmage yards per game",
        "total",
        "total_offense",
    ),
    "rushing_defense_yards_per_game": CategorySpec(
        "rush_def_ypg",
        "lower_is_better",
        "opponent rushing yards per game",
        "rushing",
        "rushing_defense",
    ),
    "passing_defense_yards_per_game": CategorySpec(
        "pass_def_ypg",
        "lower_is_better",
        "opponent gross passing yards per game",
        "passing",
        "passing_defense",
    ),
    "total_defense_yards_per_game": CategorySpec(
        "total_def_ypg",
        "lower_is_better",
        "opponent net scrimmage yards per game",
        "total",
        "total_defense",
    ),
    "scoring_offense_points_per_game": CategorySpec(
        "points_off_pg",
        "higher_is_better",
        "points per game",
        "scoring",
        "scoring_offense",
    ),
    "scoring_defense_points_per_game": CategorySpec(
        "points_def_pg",
        "lower_is_better",
        "points allowed per game",
        "scoring",
        "scoring_defense",
    ),
}


@dataclass
class TeamTotals:
    """Raw or simulated team totals used to compute season ranking metrics."""

    games: int = 0
    off_rush_att: int = 0
    off_rush_yds: int = 0
    off_pass_att: int = 0
    off_pass_yds: int = 0
    off_completions: int = 0
    off_sacks: int = 0
    off_sack_yds: int = 0
    points: int = 0
    def_rush_att: int = 0
    def_rush_yds: int = 0
    def_pass_att: int = 0
    def_pass_yds: int = 0
    def_completions: int = 0
    def_sacks: int = 0
    def_sack_yds: int = 0
    points_allowed: int = 0

    def add(self, other: TeamTotals | Mapping[str, Any]) -> None:
        for field in self.__dataclass_fields__:
            if isinstance(other, TeamTotals):
                value = getattr(other, field)
            else:
                value = other.get(field, 0)
            setattr(self, field, getattr(self, field) + int(value))


def _ratio(numerator: float, denominator: float) -> float | None:
    return numerator / denominator if denominator else None


def metrics_from_totals(totals: TeamTotals | Mapping[str, Any]) -> dict[str, float | None]:
    """Compute primary rate and pace-inclusive volume metrics from team totals."""
    values = asdict(totals) if isinstance(totals, TeamTotals) else totals
    off_plays = int(values["off_rush_att"]) + int(values["off_pass_att"]) + int(values["off_sacks"])
    def_plays = int(values["def_rush_att"]) + int(values["def_pass_att"]) + int(values["def_sacks"])
    games = int(values["games"])
    off_volume_yards = int(values["off_rush_yds"]) + int(values["off_pass_yds"]) - int(
        values["off_sack_yds"]
    )
    def_volume_yards = int(values["def_rush_yds"]) + int(values["def_pass_yds"]) - int(
        values["def_sack_yds"]
    )
    return {
        "rush_off_ypa": _ratio(values["off_rush_yds"], values["off_rush_att"]),
        "pass_off_ypa": _ratio(values["off_pass_yds"], values["off_pass_att"]),
        "rush_def_ypa": _ratio(values["def_rush_yds"], values["def_rush_att"]),
        "pass_def_ypa": _ratio(values["def_pass_yds"], values["def_pass_att"]),
        "total_off_ypp": _ratio(
            values["off_rush_yds"] + values["off_pass_yds"] - values["off_sack_yds"],
            off_plays,
        ),
        "total_def_ypp": _ratio(
            values["def_rush_yds"] + values["def_pass_yds"] - values["def_sack_yds"],
            def_plays,
        ),
        "points_off_pg": _ratio(values["points"], games),
        "points_def_pg": _ratio(values["points_allowed"], games),
        "rush_off_ypg": _ratio(values["off_rush_yds"], games),
        "pass_off_ypg": _ratio(values["off_pass_yds"], games),
        "total_off_ypg": _ratio(off_volume_yards, games),
        "rush_def_ypg": _ratio(values["def_rush_yds"], games),
        "pass_def_ypg": _ratio(values["def_pass_yds"], games),
        "total_def_ypg": _ratio(def_volume_yards, games),
    }


def _product(left: float | None, right: float | None) -> float | None:
    return left * right if left is not None and right is not None else None


def profile_volume_metrics(
    profile_values: Mapping[str, Mapping[str, float | None]],
    source_totals: Mapping[str, TeamTotals | Mapping[str, Any]],
) -> dict[str, dict[str, float | None]]:
    """Project opponent-adjusted rate profiles onto source pace for volume diagnostics."""
    result: dict[str, dict[str, float | None]] = {}
    for team, totals in source_totals.items():
        values = asdict(totals) if isinstance(totals, TeamTotals) else totals
        profile = profile_values[team]
        games = int(values["games"])
        off_rush_att = _ratio(int(values["off_rush_att"]), games)
        pass_off_att = _ratio(int(values["off_pass_att"]), games)
        off_plays = _ratio(
            int(values["off_rush_att"]) + int(values["off_pass_att"]) + int(values["off_sacks"]),
            games,
        )
        def_rush_att = _ratio(int(values["def_rush_att"]), games)
        pass_def_att = _ratio(int(values["def_pass_att"]), games)
        def_plays = _ratio(
            int(values["def_rush_att"]) + int(values["def_pass_att"]) + int(values["def_sacks"]),
            games,
        )
        result[team] = {
            "rush_off_ypg": _product(profile.get("rush_off_ypa"), off_rush_att),
            "pass_off_ypg": _product(profile.get("pass_off_ypa"), pass_off_att),
            "total_off_ypg": _product(profile.get("total_off_ypp"), off_plays),
            "rush_def_ypg": _product(profile.get("rush_def_ypa"), def_rush_att),
            "pass_def_ypg": _product(profile.get("pass_def_ypa"), pass_def_att),
            "total_def_ypg": _product(profile.get("total_def_ypp"), def_plays),
            "points_off_pg": profile.get("points_off_pg"),
            "points_def_pg": profile.get("points_def_pg"),
        }
    return result


def rank_map(values: Mapping[str, float], higher_is_better: bool) -> dict[str, int]:
    """Return unique 1-based ranks, ordering ties by team name."""
    ordered = sorted(
        values,
        key=lambda team: ((-values[team] if higher_is_better else values[team]), team),
    )
    return {team: index + 1 for index, team in enumerate(ordered)}


def average_ranks(values: Mapping[str, float]) -> dict[str, float]:
    """Return average ranks for tied values for rank correlation."""
    ordered = sorted(values, key=lambda team: (values[team], team))
    ranks: dict[str, float] = {}
    index = 0
    while index < len(ordered):
        end = index
        while end + 1 < len(ordered) and values[ordered[end + 1]] == values[ordered[index]]:
            end += 1
        average = (index + 1 + end + 1) / 2
        for position in range(index, end + 1):
            ranks[ordered[position]] = average
        index = end + 1
    return ranks


def _rank_correlation(left_values: Sequence[float], right_values: Sequence[float]) -> float:
    left_mean = statistics.fmean(left_values)
    right_mean = statistics.fmean(right_values)
    numerator = sum(
        (left - left_mean) * (right - right_mean)
        for left, right in zip(left_values, right_values, strict=True)
    )
    left_variance = sum((left - left_mean) ** 2 for left in left_values)
    right_variance = sum((right - right_mean) ** 2 for right in right_values)
    denominator = math.sqrt(left_variance * right_variance)
    return numerator / denominator if denominator else 0.0


def spearman(left: Mapping[str, float], right: Mapping[str, float]) -> float:
    """Return Spearman rank correlation over the shared teams."""
    teams = sorted(set(left) & set(right))
    left_ranks = average_ranks({team: left[team] for team in teams})
    right_ranks = average_ranks({team: right[team] for team in teams})
    return _rank_correlation(
        [left_ranks[team] for team in teams],
        [right_ranks[team] for team in teams],
    )


def permutation_p(left: Mapping[str, float], right: Mapping[str, float], seed: int = 8306) -> float:
    """Return a two-sided permutation p-value for the observed rank correlation."""
    teams = sorted(set(left) & set(right))
    left_ranks = average_ranks({team: left[team] for team in teams})
    right_ranks = average_ranks({team: right[team] for team in teams})
    left_values = [left_ranks[team] for team in teams]
    right_values = [right_ranks[team] for team in teams]
    observed = abs(_rank_correlation(left_values, right_values))
    rng = random.Random(seed)
    extreme = 0
    for _ in range(10000):
        permuted = right_values.copy()
        rng.shuffle(permuted)
        if abs(_rank_correlation(left_values, permuted)) >= observed - 1e-12:
            extreme += 1
    return (extreme + 1) / 10001


def hypergeom_at_least(
    population: int,
    overlap: int,
    group: int = TOP_BOTTOM_WINDOW,
    draws: int = TOP_BOTTOM_WINDOW,
) -> float:
    """Return the chance of at least this top/bottom overlap by random draw."""
    if population < 0 or group < 0 or draws < 0 or group > population or draws > population:
        raise ValueError("Hypergeometric population and sample sizes are inconsistent")
    total = math.comb(population, draws)
    lower = max(0, draws - (population - group))
    upper = min(group, draws)
    if not lower <= overlap <= upper:
        return 0.0
    return sum(
        math.comb(group, count) * math.comb(population - group, draws - count)
        for count in range(overlap, upper + 1)
    ) / total


def percentile(values: Sequence[float], fraction: float) -> float:
    """Return a linearly interpolated percentile for a nonempty sample."""
    ordered = sorted(values)
    if not ordered:
        return 0.0
    position = (len(ordered) - 1) * fraction
    lower = math.floor(position)
    upper = math.ceil(position)
    if lower == upper:
        return ordered[lower]
    return ordered[lower] + (ordered[upper] - ordered[lower]) * (position - lower)


def _rep_stats(values: Sequence[float]) -> dict[str, float]:
    if not values:
        return {
            "mean": 0.0,
            "variance": 0.0,
            "stdev": 0.0,
            "min": 0.0,
            "max": 0.0,
            "p05": 0.0,
            "p95": 0.0,
        }
    return {
        "mean": statistics.fmean(values),
        "variance": statistics.variance(values) if len(values) > 1 else 0.0,
        "stdev": statistics.stdev(values) if len(values) > 1 else 0.0,
        "min": min(values),
        "max": max(values),
        "p05": percentile(values, 0.05),
        "p95": percentile(values, 0.95),
    }


def _spread(values: Sequence[float]) -> dict[str, float]:
    if not values:
        return {
            "mean": 0.0,
            "variance": 0.0,
            "stdev": 0.0,
            "min": 0.0,
            "max": 0.0,
            "range": 0.0,
        }
    variance = statistics.pvariance(values)
    return {
        "mean": statistics.fmean(values),
        "variance": variance,
        "stdev": math.sqrt(variance),
        "min": min(values),
        "max": max(values),
        "range": max(values) - min(values),
    }


def _distribution_counts(values: Sequence[int]) -> dict[str, int]:
    counts = Counter(int(value) for value in values)
    return {str(key): counts[key] for key in sorted(counts)}


def _top_bottom(
    teams: Sequence[str],
    ranks: Mapping[str, int],
    window: int,
) -> tuple[list[str], list[str]]:
    ordered = sorted(teams, key=lambda team: ranks[team])
    return ordered[:window], ordered[-window:]


def _team_rows(
    teams: Sequence[str],
    values: Mapping[str, float],
    ranks: Mapping[str, int],
) -> list[dict[str, Any]]:
    return [
        {"team": team, "value": values[team], "rank": ranks[team]}
        for team in teams
    ]


def _comparison(
    *,
    reference_name: str,
    reference_values: Mapping[str, float],
    target_name: str,
    target_values: Mapping[str, float],
    target_rep_values: Sequence[Mapping[str, float]],
    higher_is_better: bool,
    window: int,
) -> dict[str, Any]:
    teams = sorted(reference_values)
    reference_ranks = rank_map(reference_values, higher_is_better)
    target_ranks = rank_map(target_values, higher_is_better)
    reference_top, reference_bottom = _top_bottom(teams, reference_ranks, window)
    target_top, target_bottom = _top_bottom(teams, target_ranks, window)
    reference_top_set, reference_bottom_set = set(reference_top), set(reference_bottom)
    target_top_set, target_bottom_set = set(target_top), set(target_bottom)
    top_overlap = len(reference_top_set & target_top_set)
    bottom_overlap = len(reference_bottom_set & target_bottom_set)

    per_rep_rho: list[float] = []
    per_rep_top: list[int] = []
    per_rep_bottom: list[int] = []
    for rep_values in target_rep_values:
        rep_ranks = rank_map(rep_values, higher_is_better)
        rep_top, rep_bottom = _top_bottom(teams, rep_ranks, window)
        per_rep_rho.append(spearman(reference_values, rep_values))
        per_rep_top.append(len(reference_top_set & set(rep_top)))
        per_rep_bottom.append(len(reference_bottom_set & set(rep_bottom)))

    return {
        "reference": reference_name,
        "target": target_name,
        "spearman": spearman(reference_values, target_values),
        "spearman_permutation_p": permutation_p(reference_values, target_values),
        "top5_overlap": top_overlap,
        "top5_overlap_p": hypergeom_at_least(len(teams), top_overlap, window, window),
        "bottom5_overlap": bottom_overlap,
        "bottom5_overlap_p": hypergeom_at_least(len(teams), bottom_overlap, window, window),
        "reference_top5": _team_rows(reference_top, reference_values, reference_ranks),
        "reference_bottom5": _team_rows(reference_bottom, reference_values, reference_ranks),
        "target_top5": _team_rows(target_top, target_values, target_ranks),
        "target_bottom5": _team_rows(target_bottom, target_values, target_ranks),
        "top5_membership": {
            "shared": [team for team in reference_top if team in target_top_set],
            "missing_from_target": [team for team in reference_top if team not in target_top_set],
            "target_extra": [team for team in target_top if team not in reference_top_set],
        },
        "bottom5_membership": {
            "shared": [team for team in reference_bottom if team in target_bottom_set],
            "missing_from_target": [
                team for team in reference_bottom if team not in target_bottom_set
            ],
            "target_extra": [team for team in target_bottom if team not in reference_bottom_set],
        },
        "per_repetition": {
            "spearman": _rep_stats(per_rep_rho),
            "top5_overlap": {
                **_rep_stats(per_rep_top),
                "distribution": _distribution_counts(per_rep_top),
            },
            "bottom5_overlap": {
                **_rep_stats(per_rep_bottom),
                "distribution": _distribution_counts(per_rep_bottom),
            },
        },
    }


def _require_metric_values(
    metrics: Mapping[str, Mapping[str, float | None]],
    teams: Sequence[str],
    spec: CategorySpec,
    label: str,
) -> dict[str, float]:
    if set(metrics) != set(teams):
        raise ValueError(f"{label} team set differs from the simulated team set")
    values: dict[str, float] = {}
    for team in teams:
        raw = metrics[team].get(spec.metric) if isinstance(metrics[team], Mapping) else None
        if raw is None:
            raise ValueError(f"Missing {label} value for {team} in {spec.metric}")
        value = float(raw)
        if not math.isfinite(value):
            raise ValueError(f"Non-finite {label} value for {team} in {spec.metric}")
        values[team] = value
    return values


def _build_metric_receipt(
    spec: CategorySpec,
    *,
    source_metrics: Mapping[str, Mapping[str, float | None]],
    profile_metrics: Mapping[str, Mapping[str, float | None]] | None,
    rep_totals: Sequence[Mapping[str, TeamTotals | Mapping[str, Any]]],
) -> dict[str, Any]:
    """Build one advisory metric receipt from source, profile, and simulations."""
    if not rep_totals:
        raise ValueError("Metric receipt requires at least one simulated repetition")
    teams = sorted(source_metrics)
    if not teams:
        raise ValueError("Metric receipt requires at least one team")
    window = min(TOP_BOTTOM_WINDOW, len(teams))
    source_values = _require_metric_values(source_metrics, teams, spec, "raw source")
    profile_values = (
        _require_metric_values(profile_metrics, teams, spec, "opponent-adjusted profile")
        if profile_metrics is not None
        else None
    )

    rep_values_list: list[dict[str, float]] = []
    aggregate_totals = {team: TeamTotals() for team in teams}
    for index, repetition in enumerate(rep_totals):
        if set(repetition) != set(teams):
            raise ValueError(f"Simulated repetition {index} team set differs from the source")
        rep_values: dict[str, float] = {}
        for team in teams:
            totals = repetition[team]
            aggregate_totals[team].add(totals)
            metrics = metrics_from_totals(totals)
            raw = metrics.get(spec.metric)
            if raw is None:
                raise ValueError(f"Missing simulated value for {team} in {spec.metric}")
            rep_values[team] = float(raw)
        rep_values_list.append(rep_values)

    chart_values: dict[str, float] = {}
    for team in teams:
        raw = metrics_from_totals(aggregate_totals[team]).get(spec.metric)
        if raw is None:
            raise ValueError(f"Missing aggregate simulated value for {team} in {spec.metric}")
        chart_values[team] = float(raw)

    comparisons: dict[str, Any] = {
        "raw_source_vs_simulated": _comparison(
            reference_name="raw_source",
            reference_values=source_values,
            target_name="simulated",
            target_values=chart_values,
            target_rep_values=rep_values_list,
            higher_is_better=spec.higher_is_better,
            window=window,
        )
    }
    profile_calibration = None
    if profile_values is not None:
        comparisons["opponent_adjusted_profile_vs_simulated"] = _comparison(
            reference_name="opponent_adjusted_profile",
            reference_values=profile_values,
            target_name="simulated",
            target_values=chart_values,
            target_rep_values=rep_values_list,
            higher_is_better=spec.higher_is_better,
            window=window,
        )
        source_ranks = rank_map(source_values, spec.higher_is_better)
        profile_ranks = rank_map(profile_values, spec.higher_is_better)
        source_top, source_bottom = _top_bottom(teams, source_ranks, window)
        profile_top, profile_bottom = _top_bottom(teams, profile_ranks, window)
        profile_calibration = {
            "spearman": spearman(source_values, profile_values),
            "top5_overlap": len(set(source_top) & set(profile_top)),
            "bottom5_overlap": len(set(source_bottom) & set(profile_bottom)),
        }

    source_spread = _spread(list(source_values.values()))
    profile_spread = _spread(list(profile_values.values())) if profile_values else None
    simulated_spread = _spread(list(chart_values.values()))
    rep_sd_values = [_spread(list(values.values()))["stdev"] for values in rep_values_list]
    rep_range_values = [_spread(list(values.values()))["range"] for values in rep_values_list]
    ratios = {
        "simulated_to_raw_source_sd": _ratio(simulated_spread["stdev"], source_spread["stdev"]),
        "simulated_to_raw_source_range": _ratio(
            simulated_spread["range"], source_spread["range"]
        ),
        "simulated_to_profile_sd": (
            _ratio(simulated_spread["stdev"], profile_spread["stdev"])
            if profile_spread is not None
            else None
        ),
        "simulated_to_profile_range": (
            _ratio(simulated_spread["range"], profile_spread["range"])
            if profile_spread is not None
            else None
        ),
        "profile_to_raw_source_sd": (
            _ratio(profile_spread["stdev"], source_spread["stdev"])
            if profile_spread is not None
            else None
        ),
    }

    source_ranks = rank_map(source_values, spec.higher_is_better)
    chart_ranks = rank_map(chart_values, spec.higher_is_better)
    source_top, source_bottom = _top_bottom(teams, source_ranks, window)
    chart_top, chart_bottom = _top_bottom(teams, chart_ranks, window)
    profile_ranks = rank_map(profile_values, spec.higher_is_better) if profile_values else None
    profile_top, profile_bottom = (
        _top_bottom(teams, profile_ranks, window) if profile_ranks else ([], [])
    )
    source_top_set, source_bottom_set = set(source_top), set(source_bottom)
    chart_top_set, chart_bottom_set = set(chart_top), set(chart_bottom)
    profile_top_set, profile_bottom_set = set(profile_top), set(profile_bottom)

    team_ranks: dict[str, list[int]] = {team: [] for team in teams}
    team_values: dict[str, list[float]] = {team: [] for team in teams}
    top_counts: Counter[str] = Counter()
    bottom_counts: Counter[str] = Counter()
    for rep_values in rep_values_list:
        rep_ranks = rank_map(rep_values, spec.higher_is_better)
        rep_top, rep_bottom = _top_bottom(teams, rep_ranks, window)
        for team in rep_top:
            top_counts[team] += 1
        for team in rep_bottom:
            bottom_counts[team] += 1
        for team in teams:
            team_ranks[team].append(rep_ranks[team])
            team_values[team].append(rep_values[team])

    team_rows: list[dict[str, Any]] = []
    for team in sorted(teams, key=lambda item: source_ranks[item]):
        rep_rank_values = team_ranks[team]
        rep_value_values = team_values[team]
        team_rows.append(
            {
                "team": team,
                "raw_source": {"value": source_values[team], "rank": source_ranks[team]},
                "opponent_adjusted_profile": (
                    {"value": profile_values[team], "rank": profile_ranks[team]}
                    if profile_values is not None and profile_ranks is not None
                    else None
                ),
                "simulated": {
                    "value": chart_values[team],
                    "rank": chart_ranks[team],
                    "rank_mean": statistics.fmean(rep_rank_values),
                    "rank_stdev": (
                        statistics.stdev(rep_rank_values) if len(rep_rank_values) > 1 else 0.0
                    ),
                    "rank_min": min(rep_rank_values),
                    "rank_max": max(rep_rank_values),
                    "value_mean": statistics.fmean(rep_value_values),
                    "value_stdev": (
                        statistics.stdev(rep_value_values) if len(rep_value_values) > 1 else 0.0
                    ),
                    "top5_rate": top_counts[team] / len(rep_values_list),
                    "bottom5_rate": bottom_counts[team] / len(rep_values_list),
                },
                "membership": {
                    "raw_source_top5": team in source_top_set,
                    "raw_source_bottom5": team in source_bottom_set,
                    "opponent_adjusted_profile_top5": (
                        team in profile_top_set if profile_values is not None else None
                    ),
                    "opponent_adjusted_profile_bottom5": (
                        team in profile_bottom_set if profile_values is not None else None
                    ),
                    "simulated_top5": team in chart_top_set,
                    "simulated_bottom5": team in chart_bottom_set,
                },
            }
        )

    return {
        "metric": spec.metric,
        "definition": spec.definition,
        "direction": spec.direction,
        "window": window,
        "advisory_only": True,
        "thresholds_encoded": False,
        "comparisons": comparisons,
        "profile_calibration": profile_calibration,
        "spread": {
            "raw_source": source_spread,
            "opponent_adjusted_profile": profile_spread,
            "simulated": simulated_spread,
            "simulated_per_repetition": {
                "sd": _rep_stats(rep_sd_values),
                "range": _rep_stats(rep_range_values),
            },
            "ratios": ratios,
        },
        "teams": team_rows,
    }


def build_category_receipt(
    category: str,
    *,
    source_metrics: Mapping[str, Mapping[str, float | None]],
    profile_metrics: Mapping[str, Mapping[str, float | None]] | None,
    rep_totals: Sequence[Mapping[str, TeamTotals | Mapping[str, Any]]],
) -> dict[str, Any]:
    """Build one primary ranking category receipt."""
    if category not in CATEGORIES:
        raise ValueError(f"Unknown ranking category: {category!r}")
    return _build_metric_receipt(
        CATEGORIES[category],
        source_metrics=source_metrics,
        profile_metrics=profile_metrics,
        rep_totals=rep_totals,
    )


def build_volume_diagnostic_receipt(
    diagnostic: str,
    *,
    source_metrics: Mapping[str, Mapping[str, float | None]],
    profile_metrics: Mapping[str, Mapping[str, float | None]] | None,
    rep_totals: Sequence[Mapping[str, TeamTotals | Mapping[str, Any]]],
) -> dict[str, Any]:
    """Build one pace-inclusive volume diagnostic receipt."""
    if diagnostic not in VOLUME_DIAGNOSTICS:
        raise ValueError(f"Unknown volume diagnostic: {diagnostic!r}")
    spec = VOLUME_DIAGNOSTICS[diagnostic]
    if spec.primary_category is None:
        raise ValueError(f"Volume diagnostic is missing a primary category: {diagnostic!r}")
    primary = CATEGORIES[spec.primary_category]
    receipt = _build_metric_receipt(
        spec,
        source_metrics=source_metrics,
        profile_metrics=profile_metrics,
        rep_totals=rep_totals,
    )
    receipt.update(
        {
            "diagnostic": diagnostic,
            "diagnostic_class": VOLUME_DIAGNOSTIC_CLASS,
            "pace_inclusive": True,
            "primary_ranking": False,
            "primary_category": spec.primary_category,
            "primary_metric": primary.metric,
            "profile_basis": (
                "opponent-adjusted points-per-game profile"
                if spec.profile_source == "scoring"
                else "primary opponent-adjusted rate projected onto source attempts/plays per game"
            ),
            "basis": (
                "Volume/pace-inclusive diagnostic. The primary ranking remains "
                f"{primary.metric} in {spec.primary_category}."
            ),
        }
    )
    return receipt


@dataclass(frozen=True)
class SeasonReceiptInput:
    """All inputs needed to build one season's ranking receipt entry."""

    season: str
    games: Sequence[Mapping[str, Any]]
    charts_dir: Path
    chart_fingerprint: str
    schedule_identity: Mapping[str, Any]
    source_mode: str
    source_identity: Mapping[str, Any]
    source_totals: Mapping[str, TeamTotals]
    rep_totals: Sequence[Mapping[str, TeamTotals]]
    profile_identity: Mapping[str, Any] | None
    profile_values: Mapping[str, Mapping[str, float | None]] | None
    profile_diagnostics: Mapping[str, Any] | None = None
    manifest_identity: Mapping[str, Any] | None = None
    manifest_check: Mapping[str, Any] | None = None
    configuration: Mapping[str, Any] | None = None
    input_digest: str | None = None


def build_season_receipt(data: SeasonReceiptInput) -> dict[str, Any]:
    """Build the season entry containing every ranking category."""
    if not data.source_totals:
        raise ValueError("Season receipt requires source team totals")
    if not data.rep_totals:
        raise ValueError("Season receipt requires at least one simulated repetition")
    if data.profile_values is None or data.profile_identity is None:
        raise ValueError("Season receipt requires an opponent-adjusted profile")
    teams = sorted(data.source_totals)
    source_metrics = {
        team: metrics_from_totals(totals) for team, totals in data.source_totals.items()
    }
    categories = {
        category: build_category_receipt(
            category,
            source_metrics=source_metrics,
            profile_metrics=data.profile_values,
            rep_totals=data.rep_totals,
        )
        for category in CATEGORIES
    }
    profile_volume = profile_volume_metrics(data.profile_values, data.source_totals)
    volume_diagnostics = {
        "diagnostic_class": VOLUME_DIAGNOSTIC_CLASS,
        "pace_inclusive": True,
        "primary_ranking": "categories",
        "profile_basis": (
            "rushing, passing and total rates are projected onto source attempts/plays per game; "
            "scoring uses the opponent-adjusted points-per-game profile"
        ),
        "advisory_only": True,
        "thresholds_encoded": False,
        "metrics": {
            diagnostic: build_volume_diagnostic_receipt(
                diagnostic,
                source_metrics=source_metrics,
                profile_metrics=profile_volume,
                rep_totals=data.rep_totals,
            )
            for diagnostic in VOLUME_DIAGNOSTICS
        },
    }
    team_games = len(data.games) * 2 / len(teams)
    team_games_value: int | float = int(team_games) if team_games.is_integer() else team_games
    return {
        "season": data.season,
        "teams": len(teams),
        "regular_season_games": len(data.games),
        "team_games_per_team": team_games_value,
        "charts_dir": str(data.charts_dir),
        "chart_fingerprint": data.chart_fingerprint,
        "input_digest": data.input_digest,
        "schedule": dict(data.schedule_identity),
        "source": {
            "mode": data.source_mode,
            "basis": _SOURCE_BASIS.get(data.source_mode, data.source_mode),
            "identity": dict(data.source_identity),
        },
        "profile": {
            "identity": dict(data.profile_identity),
            "diagnostics": (
                dict(data.profile_diagnostics) if data.profile_diagnostics is not None else None
            ),
        },
        "manifest": {
            "identity": (
                dict(data.manifest_identity) if data.manifest_identity is not None else None
            ),
            "input_hash_check": (
                dict(data.manifest_check) if data.manifest_check is not None else None
            ),
        },
        "configuration": dict(data.configuration) if data.configuration is not None else None,
        "categories": categories,
        "volume_diagnostics": volume_diagnostics,
        "advisory_only": True,
        "thresholds_encoded": False,
    }


def build_receipt(
    *,
    seasons: Mapping[str, Mapping[str, Any]],
    repetitions: int,
    seed: int,
    engine_fingerprint: str,
    git_head: str | None,
    generated_at: str,
    config_sha256: str,
    engine_policy: str = "chart-focused",
) -> dict[str, Any]:
    """Build the top-level QA receipt around the requested season entries."""
    if repetitions < 1:
        raise ValueError("Receipt requires at least one repetition")
    if not seasons:
        raise ValueError("Receipt requires at least one season")
    return {
        "schema_version": AUDIT_SCHEMA_VERSION,
        "audit": AUDIT_NAME,
        "generated_at": generated_at,
        "git_head": git_head,
        "engine_fingerprint": engine_fingerprint,
        "config_sha256": config_sha256,
        "advisory_only": True,
        "thresholds_encoded": False,
        "method": {
            "engine_policy": engine_policy,
            "repetitions": repetitions,
            "seed": seed,
            "simulation": "independent full regular-season simulations on the actual schedule",
            "ranking": "offense higher is better; defense lower is better; ties ordered by team name",
            "top_bottom_window": TOP_BOTTOM_WINDOW,
            "raw_source_comparison": (
                "actual weekly source totals when configured; normalized source totals otherwise"
            ),
            "opponent_adjusted_profile": (
                "ridge additive offense/defense effects fitted to classified play-by-play; "
                "scoring profile fitted to schedule game points; profile = baseline + team effect"
            ),
            "uncertainty": (
                "per-repetition Spearman rho and exact top/bottom-five membership; population "
                "spread compression across simulated seasons"
            ),
            "thresholds_encoded": False,
            "advisory_only": True,
            "advisory_note": (
                "All metrics are review prompts. Compare against the baseline receipt; do not "
                "interpret any value as an automatic pass/fail gate."
            ),
            "primary_ranking": (
                "categories: pace-neutral rushing/passing YPA and total YPP; scoring uses points/game"
            ),
            "volume_diagnostics": {
                name: {
                    "metric": spec.metric,
                    "definition": spec.definition,
                    "direction": spec.direction,
                    "diagnostic_class": VOLUME_DIAGNOSTIC_CLASS,
                    "pace_inclusive": True,
                    "primary_ranking_remains": "categories",
                    "primary_category": spec.primary_category,
                    "primary_metric": (
                        CATEGORIES[spec.primary_category].metric
                        if spec.primary_category is not None
                        else None
                    ),
                }
                for name, spec in VOLUME_DIAGNOSTICS.items()
            },
            "metrics": {
                name: {
                    "metric": spec.metric,
                    "definition": spec.definition,
                    "direction": spec.direction,
                }
                for name, spec in CATEGORIES.items()
            },
        },
        "seasons": dict(seasons),
    }


def sha256_file(path: Path) -> str:
    """Return the SHA-256 hex digest of one file."""
    digest = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def file_identity(path: Path) -> dict[str, Any]:
    """Return the resolved path and SHA-256 for one source file."""
    resolved = Path(path).resolve()
    if not resolved.is_file():
        raise FileNotFoundError(f"Source file not found: {resolved}")
    return {"path": str(resolved), "sha256": sha256_file(resolved)}


def directory_identity(directory: Path, pattern: str) -> dict[str, Any]:
    """Return a deterministic content digest over matching files in a directory."""
    resolved = Path(directory).resolve()
    if not resolved.is_dir():
        raise FileNotFoundError(f"Source directory not found: {resolved}")
    files = sorted(path for path in resolved.glob(pattern) if path.is_file())
    if not files:
        raise ValueError(f"No source files matching {pattern!r} in {resolved}")
    digest = hashlib.sha256()
    for path in files:
        digest.update(path.name.encode("utf-8") + b"\0")
        digest.update(bytes.fromhex(sha256_file(path)))
    return {
        "path": str(resolved),
        "pattern": pattern,
        "file_count": len(files),
        "sha256": digest.hexdigest(),
    }


def combined_digest(value: Any) -> str:
    """Combine every sha256/fingerprint leaf in an identity structure."""
    entries: list[tuple[str, str]] = []

    def walk(node: Any, prefix: str) -> None:
        if isinstance(node, Mapping):
            for key in sorted(node, key=str):
                child = node[key]
                label = f"{prefix}.{key}" if prefix else str(key)
                if isinstance(child, Mapping):
                    for leaf_key in ("sha256", "fingerprint"):
                        leaf = child.get(leaf_key)
                        if isinstance(leaf, str):
                            entries.append((f"{label}.{leaf_key}", leaf))
                            break
                    else:
                        walk(child, label)
                else:
                    walk(child, label)
        elif isinstance(node, Sequence) and not isinstance(node, (str, bytes, bytearray)):
            for index, child in enumerate(node):
                walk(child, f"{prefix}[{index}]")

    walk(value, "")
    digest = hashlib.sha256()
    for label, sha in sorted(entries):
        digest.update(label.encode("utf-8") + b"\0" + sha.encode("utf-8") + b"\0")
    return digest.hexdigest()


def verify_manifest_projection_code(
    manifest: Mapping[str, Any],
    root: Path,
) -> dict[str, Any]:
    """Compare generation-time projection-code hashes with current worktree source."""
    declared = manifest.get("input_hashes")
    if declared is None:
        declared = {}
    if not isinstance(declared, Mapping):
        raise ValueError("Generation manifest input_hashes must be a mapping")
    resolved_root = Path(root).resolve()
    keys = sorted(
        str(key) for key in declared if str(key).startswith("projection_code/")
    )
    checked = 0
    matched = 0
    mismatches: list[dict[str, str]] = []
    missing: list[dict[str, Any]] = []
    ambiguous: list[dict[str, Any]] = []
    for key in keys:
        suffix = key.split("/", 1)[1]
        checked += 1
        relative = Path(suffix)
        if relative.is_absolute() or ".." in relative.parts:
            missing.append(
                {
                    "key": key,
                    "declared_sha256": str(declared[key]),
                    "reason": "invalid projection_code path",
                }
            )
            continue
        candidates = [
            resolved_root / relative,
            resolved_root / "paydirt" / relative,
            resolved_root / "scripts" / relative,
        ]
        existing = sorted({path.resolve() for path in candidates if path.is_file()})
        if not existing:
            missing.append(
                {
                    "key": key,
                    "declared_sha256": str(declared[key]),
                    "searched": [str(path.relative_to(resolved_root)) for path in candidates],
                }
            )
            continue
        if len(existing) > 1:
            ambiguous.append(
                {
                    "key": key,
                    "paths": [str(path.relative_to(resolved_root)) for path in existing],
                }
            )
            continue
        path = existing[0]
        actual = sha256_file(path)
        expected = str(declared[key])
        if actual == expected:
            matched += 1
        else:
            mismatches.append(
                {
                    "key": key,
                    "path": str(path.relative_to(resolved_root)),
                    "declared_sha256": expected,
                    "actual_sha256": actual,
                }
            )
    return {
        "basis": "current worktree projection_code source versus generation manifest",
        "declared_keys": len(keys),
        "checked": checked,
        "matched": matched,
        "mismatches": mismatches,
        "missing": missing,
        "ambiguous": ambiguous,
        "all_checked_match": not mismatches and not missing and not ambiguous,
    }


def verify_manifest_inputs(
    manifest: Mapping[str, Any],
    manifest_inputs: Sequence[Mapping[str, Any]],
    *,
    projection_code_root: Path | None = None,
) -> dict[str, Any]:
    """Compare configured source files with generation-manifest input hashes."""
    declared = manifest.get("input_hashes")
    if declared is None:
        declared = {}
    if not isinstance(declared, Mapping):
        raise ValueError("Generation manifest input_hashes must be a mapping")
    checked = 0
    matched = 0
    mismatches: list[dict[str, str]] = []
    missing: list[dict[str, str]] = []
    configured_prefixes: set[str] = set()
    for item in manifest_inputs:
        prefix = str(item["prefix"])
        path = Path(item["path"])
        configured_prefixes.add(prefix)
        keys = sorted(key for key in declared if str(key).startswith(f"{prefix}/"))
        if path.is_dir():
            assignments = {key: path / str(key)[len(prefix) + 1 :] for key in keys}
        else:
            if len(keys) == 1:
                assignments = {keys[0]: path}
            else:
                matching = [key for key in keys if Path(str(key)).name == path.name]
                if len(matching) != 1:
                    raise ValueError(
                        f"Cannot match manifest prefix {prefix!r} to file {path.name!r}"
                    )
                assignments = {matching[0]: path}
        for key, actual_path in assignments.items():
            checked += 1
            if not actual_path.is_file():
                missing.append({"key": str(key), "path": str(actual_path)})
                continue
            actual = sha256_file(actual_path)
            expected = str(declared[key])
            if actual == expected:
                matched += 1
            else:
                mismatches.append(
                    {
                        "key": str(key),
                        "path": str(actual_path),
                        "declared_sha256": expected,
                        "actual_sha256": actual,
                    }
                )
    uncovered = sorted(
        str(key) for key in declared if str(key).split("/", 1)[0] not in configured_prefixes
    )
    projection = (
        verify_manifest_projection_code(manifest, projection_code_root)
        if projection_code_root is not None
        else None
    )
    if projection is not None:
        uncovered = [key for key in uncovered if not key.startswith("projection_code/")]
    result = {
        "declared_keys": len(declared),
        "checked": checked,
        "matched": matched,
        "mismatches": mismatches,
        "missing": missing,
        "uncovered_manifest_keys": uncovered,
        "all_checked_inputs_match": not mismatches and not missing,
        "all_manifest_checks_match": (
            not mismatches
            and not missing
            and (projection is None or projection["all_checked_match"])
        ),
    }
    if projection is not None:
        result["projection_code"] = projection
    return result


def _require_mapping(value: object, label: str) -> Mapping[str, Any]:
    if not isinstance(value, Mapping):
        raise ValueError(f"{label} must be a JSON object")
    return value


def _check_keys(mapping: Mapping[str, Any], allowed: set[str], label: str) -> None:
    unknown = sorted(set(mapping) - allowed)
    if unknown:
        raise ValueError(f"Unknown {label} keys: {', '.join(unknown)}")


def _resolve_path(
    value: object,
    root: Path,
    label: str,
    *,
    kind: str = "any",
) -> Path:
    if not isinstance(value, str) or not value:
        raise ValueError(f"{label} must be a nonempty path string")
    path = Path(value).expanduser()
    if not path.is_absolute():
        path = root / path
    path = path.resolve()
    if kind == "file" and not path.is_file():
        raise FileNotFoundError(f"{label} file not found: {path}")
    if kind == "dir" and not path.is_dir():
        raise FileNotFoundError(f"{label} directory not found: {path}")
    if kind == "exists" and not path.exists():
        raise FileNotFoundError(f"{label} not found: {path}")
    return path


def _resolve_source(raw_source: object, season: str, root: Path) -> dict[str, Any]:
    raw = _require_mapping(raw_source, f"season {season} source")
    kind = raw.get("kind")
    if kind not in _SOURCE_KEYS:
        raise ValueError(f"Unsupported source kind: {kind!r}")
    _check_keys(raw, _SOURCE_KEYS[kind], f"season {season} source")
    if kind == "normalized_stats":
        return {
            "kind": kind,
            "stats_dir": _resolve_path(
                raw.get("stats_dir"), root, f"season {season} source stats_dir", kind="dir"
            ),
        }
    return {
        "kind": kind,
        "weekly": _resolve_path(
            raw.get("weekly"), root, f"season {season} source weekly", kind="file"
        ),
    }


def _resolve_profile(raw_profile: object, season: str, root: Path) -> dict[str, Any]:
    raw = _require_mapping(raw_profile, f"season {season} profile")
    kind = raw.get("kind")
    if kind not in _PROFILE_KEYS:
        raise ValueError(f"Unsupported profile kind: {kind!r}")
    _check_keys(raw, _PROFILE_KEYS[kind], f"season {season} profile")
    seed = int(raw.get("classification_seed", DEFAULT_CLASSIFICATION_SEED))
    if seed < 0:
        raise ValueError("classification_seed must be nonnegative")
    result: dict[str, Any] = {"kind": kind, "classification_seed": seed}
    if kind == "pfr_pbp":
        result["html_dir"] = _resolve_path(
            raw.get("html_dir"), root, f"season {season} profile html_dir", kind="dir"
        )
        through_date = raw.get("through_date")
        result["through_date"] = int(through_date) if through_date is not None else None
        if raw.get("ledger_path") is not None:
            result["ledger_path"] = _resolve_path(
                raw["ledger_path"], root, f"season {season} profile ledger_path"
            )
        if raw.get("source_scope") is not None:
            result["source_scope"] = _resolve_path(
                raw["source_scope"], root, f"season {season} profile source_scope", kind="file"
            )
        result["fumble_gain_policy"] = raw.get("fumble_gain_policy")
        result["fumble_exclusion_policy"] = raw.get("fumble_exclusion_policy")
        result["diagnostic_fg_review"] = bool(raw.get("diagnostic_fg_review", False))
    else:
        result["path"] = _resolve_path(
            raw.get("path"), root, f"season {season} profile path", kind="file"
        )
        if raw.get("fumble_reviews") is not None:
            result["fumble_reviews"] = _resolve_path(
                raw["fumble_reviews"], root, f"season {season} profile fumble_reviews", kind="file"
            )
        result["fumble_gain_policy"] = raw.get("fumble_gain_policy")
        result["fumble_projection_mode"] = raw.get("fumble_projection_mode")
        verification = raw.get("fumble_reviews_verification", "evidence")
        if verification not in {"evidence", "typed"}:
            raise ValueError(
                "fumble_reviews_verification must be either 'evidence' or 'typed'"
            )
        result["fumble_reviews_verification"] = verification
    if raw.get("shrinkage") is not None:
        shrinkage = float(raw["shrinkage"])
        if shrinkage < 0:
            raise ValueError("Profile shrinkage must be nonnegative")
        result["shrinkage"] = shrinkage
    return result


def load_audit_config(config_path: Path, *, root: Path | None = None) -> dict[str, Any]:
    """Read and resolve a local audit configuration into normalized paths."""
    resolved_root = (
        Path(root) if root is not None else Path(__file__).resolve().parents[1]
    ).resolve()
    path = Path(config_path).expanduser()
    if not path.is_absolute():
        path = resolved_root / path
    path = path.resolve()
    if not path.is_file():
        raise FileNotFoundError(f"Audit configuration not found: {path}")
    data = _require_mapping(json.loads(path.read_text(encoding="utf-8")), "audit configuration")
    _check_keys(data, {"schema_version", "seasons", "description"}, "audit configuration")
    if data.get("schema_version") != AUDIT_SCHEMA_VERSION:
        raise ValueError(f"Unsupported audit configuration schema: {data.get('schema_version')!r}")
    seasons_raw = _require_mapping(data.get("seasons"), "audit configuration seasons")
    if not seasons_raw:
        raise ValueError("Audit configuration requires at least one season")
    seasons: dict[str, Any] = {}
    for season_key, season_value in seasons_raw.items():
        season = str(season_key)
        if not (len(season) == 4 and season.isdigit()):
            raise ValueError(f"Season key must be a four-digit year: {season_key!r}")
        entry = _require_mapping(season_value, f"season {season} configuration")
        _check_keys(entry, _SEASON_KEYS, f"season {season} configuration")
        charts_dir = _resolve_path(
            entry.get("charts_dir", f"seasons/{season}"),
            resolved_root,
            f"season {season} charts_dir",
            kind="dir",
        )
        schedule = _resolve_path(
            entry.get("schedule", f"config/season-schedules/{season}.json"),
            resolved_root,
            f"season {season} schedule",
            kind="file",
        )
        team_map = _resolve_path(
            entry.get("team_map"), resolved_root, f"season {season} team_map", kind="file"
        )
        raw_manifest_inputs = entry.get("manifest_inputs", [])
        if not isinstance(raw_manifest_inputs, list):
            raise ValueError(f"Season {season} manifest_inputs must be a list")
        manifest_inputs: list[dict[str, Any]] = []
        seen_prefixes: set[str] = set()
        for index, raw_input in enumerate(raw_manifest_inputs):
            item = _require_mapping(raw_input, f"season {season} manifest_inputs[{index}]")
            _check_keys(item, {"prefix", "path"}, f"season {season} manifest_inputs[{index}]")
            prefix = item.get("prefix")
            if not isinstance(prefix, str) or not prefix:
                raise ValueError(f"Season {season} manifest input prefix must be nonempty")
            if prefix in seen_prefixes:
                raise ValueError(f"Duplicate manifest input prefix: {prefix!r}")
            seen_prefixes.add(prefix)
            manifest_inputs.append(
                {
                    "prefix": prefix,
                    "path": _resolve_path(
                        item.get("path"),
                        resolved_root,
                        f"season {season} manifest input {prefix}",
                        kind="exists",
                    ),
                }
            )
        manifest_value = entry.get("manifest")
        if manifest_value is None:
            candidate = (resolved_root / "seasons" / season / "generation-manifest.json").resolve()
            manifest = candidate if candidate.is_file() else None
        else:
            manifest = _resolve_path(
                manifest_value, resolved_root, f"season {season} manifest", kind="file"
            )
        if manifest_inputs and manifest is None:
            raise FileNotFoundError(f"Season {season} has manifest inputs but no manifest")
        seasons[season] = {
            "season": season,
            "charts_dir": charts_dir,
            "schedule": schedule,
            "team_map": team_map,
            "manifest": manifest,
            "manifest_inputs": manifest_inputs,
            "source": _resolve_source(entry.get("source"), season, resolved_root),
            "profile": _resolve_profile(entry.get("profile"), season, resolved_root),
        }
    return {
        "config_path": str(path),
        "config_sha256": sha256_file(path),
        "seasons": seasons,
    }


def load_schedule(path: Path, expected_season: Any) -> list[dict[str, Any]]:
    """Load regular-season games from a season schedule file."""
    data = _require_mapping(json.loads(Path(path).read_text(encoding="utf-8")), "schedule")
    actual_season = data.get("season")
    if actual_season is None or str(actual_season).strip() == "":
        raise ValueError(f"Schedule is missing season: {path}")
    if str(actual_season).strip() != str(expected_season).strip():
        raise ValueError(
            f"Schedule season {actual_season!r} differs from expected {expected_season!r}"
        )
    raw_games = data.get("games")
    if not isinstance(raw_games, list):
        raise ValueError("Schedule games must be a list")
    games = [
        dict(game)
        for game in raw_games
        if isinstance(game, Mapping) and game.get("phase", "REG") == "REG"
    ]
    if not games:
        raise ValueError(f"Schedule has no regular-season games: {path}")
    for game in games:
        if not isinstance(game.get("away"), str) or not isinstance(game.get("home"), str):
            raise ValueError(f"Schedule game is missing away/home teams: {game}")
        if "away_score" not in game or "home_score" not in game:
            raise ValueError(f"Schedule game is missing scores: {game}")
    return games


def schedule_points(games: Sequence[Mapping[str, Any]]) -> dict[str, tuple[int, int]]:
    """Aggregate points scored and allowed from regular-season schedule games."""
    points: dict[str, list[int]] = defaultdict(lambda: [0, 0])
    for game in games:
        away = str(game["away"])
        home = str(game["home"])
        away_score = int(game["away_score"])
        home_score = int(game["home_score"])
        points[away][0] += away_score
        points[away][1] += home_score
        points[home][0] += home_score
        points[home][1] += away_score
    return {team: (values[0], values[1]) for team, values in points.items()}


def load_team_map(path: Path) -> dict[str, str]:
    """Load an abbreviation-to-team-folder mapping."""
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(data, dict) or not data:
        raise ValueError("Team map must be a nonempty JSON object")
    return {str(key).upper(): str(value) for key, value in data.items()}


def load_normalized_source(
    stats_dir: Path,
    games: Sequence[Mapping[str, Any]],
    *,
    expected_season: Any | None = None,
) -> dict[str, TeamTotals]:
    """Build source totals from normalized per-team JSON files."""
    expected_teams = {str(game["away"]) for game in games} | {
        str(game["home"]) for game in games
    }
    loaded, errors = load_validated_normalized_stats(
        Path(stats_dir), expected_teams, expected_season=expected_season
    )
    if errors:
        raise ValueError("Invalid normalized stats: " + "; ".join(errors))
    points = schedule_points(games)
    result: dict[str, TeamTotals] = {}
    for team, data in sorted(loaded.items()):
        offense = data.get("offense", {})
        defense = data.get("defense", {})
        rushing = offense.get("rushing", {})
        passing = offense.get("passing", {})
        def_rushing = defense.get("rushing", {})
        def_passing = defense.get("passing", {})
        team_points, points_allowed = points.get(team, (0, 0))
        result[team] = TeamTotals(
            games=sum(1 for game in games if team in {game["away"], game["home"]}),
            off_rush_att=int(rushing.get("attempts", 0)),
            off_rush_yds=int(rushing.get("yards", 0)),
            off_pass_att=int(passing.get("attempts", 0)),
            off_pass_yds=int(passing.get("yards", 0)),
            off_completions=int(passing.get("completions", 0)),
            off_sacks=int(passing.get("sacks", 0)),
            off_sack_yds=int(passing.get("sack_yards", 0)),
            points=team_points,
            def_rush_att=int(def_rushing.get("attempts", 0)),
            def_rush_yds=int(def_rushing.get("yards", 0)),
            def_pass_att=int(def_passing.get("attempts", 0)),
            def_pass_yds=int(def_passing.get("yards", 0)),
            def_completions=int(def_passing.get("completions", 0)),
            def_sacks=int(def_passing.get("sacks", 0)),
            def_sack_yds=int(def_passing.get("sack_yards", 0)),
            points_allowed=points_allowed,
        )
    return result


def _float_field(row: Mapping[str, Any], name: str) -> float:
    value = row.get(name)
    if value is None or str(value).strip() == "":
        return 0.0
    return float(value)


def load_weekly_source(
    weekly_path: Path,
    team_map: Mapping[str, str],
    games: Sequence[Mapping[str, Any]],
) -> dict[str, TeamTotals]:
    """Aggregate actual weekly nflverse totals into offense and opponent defense."""
    by_folder = {folder: abbreviation.upper() for abbreviation, folder in team_map.items()}
    weekly: dict[str, dict[str, int]] = defaultdict(lambda: defaultdict(int))
    offensive_rows: Counter[str] = Counter()
    defensive_rows: Counter[str] = Counter()
    offensive_opponents: dict[str, Counter[str]] = defaultdict(Counter)
    defensive_opponents: dict[str, Counter[str]] = defaultdict(Counter)
    offensive_matchups: dict[str, Counter[tuple[str, str]]] = defaultdict(Counter)
    defensive_matchups: dict[str, Counter[tuple[str, str]]] = defaultdict(Counter)
    missing_week_rows = 0
    opener = gzip.open if Path(weekly_path).suffix == ".gz" else open
    with opener(Path(weekly_path), "rt", newline="", encoding="utf-8") as stream:
        for row in csv.DictReader(stream):
            if row.get("season_type") != "REG":
                continue
            team = str(row["team"]).upper()
            opponent = str(row["opponent_team"]).upper()
            week = str(row.get("week", "")).strip()
            if not week:
                missing_week_rows += 1
            offensive_rows[team] += 1
            defensive_rows[opponent] += 1
            offensive_opponents[team][opponent] += 1
            defensive_opponents[opponent][team] += 1
            offensive_matchups[team][(week, opponent)] += 1
            defensive_matchups[opponent][(week, team)] += 1
            values = {
                "pass_att": int(_float_field(row, "attempts")),
                "pass_yds": int(_float_field(row, "passing_yards")),
                "completions": int(_float_field(row, "completions")),
                "sacks": int(_float_field(row, "sacks_suffered")),
                "sack_yds": abs(int(_float_field(row, "sack_yards_lost"))),
                "rush_att": int(_float_field(row, "carries")),
                "rush_yds": int(_float_field(row, "rushing_yards")),
            }
            for prefix, side in (("off_", team), ("def_", opponent)):
                for key, value in values.items():
                    weekly[side][prefix + key] += value
    errors: list[str] = []
    if missing_week_rows:
        errors.append(f"Weekly source has {missing_week_rows} REG rows without a week")
    for game in games:
        if not str(game.get("week", "")).strip():
            errors.append(
                f"Weekly source schedule game {game['away']}-{game['home']} is missing a week"
            )
    for folder, abbreviation in sorted(by_folder.items()):
        scheduled_opponents: Counter[str] = Counter()
        scheduled_matchups: Counter[tuple[str, str]] = Counter()
        for game in games:
            away = str(game["away"])
            home = str(game["home"])
            week = str(game.get("week", "")).strip()
            if folder == away:
                opponent = by_folder.get(home, home).upper()
                scheduled_opponents[opponent] += 1
                scheduled_matchups[(week, opponent)] += 1
            elif folder == home:
                opponent = by_folder.get(away, away).upper()
                scheduled_opponents[opponent] += 1
                scheduled_matchups[(week, opponent)] += 1
        expected_opponents = dict(sorted(scheduled_opponents.items()))
        expected_matchups = dict(sorted(scheduled_matchups.items()))
        scheduled = sum(
            1 for game in games if folder in {str(game["away"]), str(game["home"])}
        )
        if offensive_rows[abbreviation] != scheduled:
            errors.append(
                f"Weekly source {abbreviation} offense rows {offensive_rows[abbreviation]} "
                f"differ from scheduled games {scheduled}"
            )
        if defensive_rows[abbreviation] != scheduled:
            errors.append(
                f"Weekly source {abbreviation} defense rows {defensive_rows[abbreviation]} "
                f"differ from scheduled games {scheduled}"
            )
        for side, row_count, opponents, matchups in (
            (
                "offense",
                offensive_rows[abbreviation],
                offensive_opponents,
                offensive_matchups,
            ),
            (
                "defense",
                defensive_rows[abbreviation],
                defensive_opponents,
                defensive_matchups,
            ),
        ):
            if row_count != scheduled:
                continue
            actual_opponents = dict(sorted(opponents[abbreviation].items()))
            if actual_opponents != expected_opponents:
                errors.append(
                    f"Weekly source {abbreviation} opponents {actual_opponents} "
                    f"differ from scheduled opponents {expected_opponents} ({side})"
                )
                continue
            actual_matchups = dict(sorted(matchups[abbreviation].items()))
            if actual_matchups != expected_matchups:
                errors.append(
                    f"Weekly source {abbreviation} matchups {actual_matchups} "
                    f"differ from scheduled matchups {expected_matchups} ({side})"
                )
    total_rows = sum(offensive_rows.values())
    expected_rows = 2 * len(games)
    if total_rows != expected_rows:
        errors.append(
            f"Weekly source has {total_rows} REG team rows; "
            f"expected {expected_rows} for {len(games)} games"
        )
    if errors:
        raise ValueError("; ".join(errors))
    points = schedule_points(games)
    result: dict[str, TeamTotals] = {}
    for folder, abbreviation in sorted(by_folder.items()):
        stats = weekly[abbreviation]
        team_points, points_allowed = points.get(folder, (0, 0))
        result[folder] = TeamTotals(
            games=sum(1 for game in games if folder in {game["away"], game["home"]}),
            off_rush_att=stats["off_rush_att"],
            off_rush_yds=stats["off_rush_yds"],
            off_pass_att=stats["off_pass_att"],
            off_pass_yds=stats["off_pass_yds"],
            off_completions=stats["off_completions"],
            off_sacks=stats["off_sacks"],
            off_sack_yds=stats["off_sack_yds"],
            points=team_points,
            def_rush_att=stats["def_rush_att"],
            def_rush_yds=stats["def_rush_yds"],
            def_pass_att=stats["def_pass_att"],
            def_pass_yds=stats["def_pass_yds"],
            def_completions=stats["def_completions"],
            def_sacks=stats["def_sacks"],
            def_sack_yds=stats["def_sack_yds"],
            points_allowed=points_allowed,
        )
    return result


def load_profile_plays(
    profile_config: Mapping[str, Any],
    *,
    default_seed: int = DEFAULT_CLASSIFICATION_SEED,
) -> tuple[list[EmpiricalPlay], dict[str, Any]]:
    """Load classified play-by-play used for the opponent-adjusted profile."""
    kind = profile_config.get("kind")
    seed = int(profile_config.get("classification_seed", default_seed))
    if kind == "pfr_pbp":
        from generate_pfr_charts import _classify_directory
        from paydirt.pfr_source_scope import load_source_scope

        source_scope = (
            load_source_scope(Path(profile_config["source_scope"]))
            if profile_config.get("source_scope") is not None
            else None
        )
        ledger = (
            Path(profile_config["ledger_path"])
            if profile_config.get("ledger_path") is not None
            else None
        )
        plays, field_goals, fumbles, diagnostics, games, source_rows = _classify_directory(
            Path(profile_config["html_dir"]),
            profile_config.get("through_date"),
            seed,
            ledger,
            {},
            None,
            fumble_gain_policy=profile_config.get("fumble_gain_policy"),
            fumble_exclusion_policy=profile_config.get("fumble_exclusion_policy"),
            source_scope=source_scope,
            diagnostic_fg_review=bool(profile_config.get("diagnostic_fg_review", False)),
        )
        return list(plays), {
            "loader": "pfr_pbp",
            "classification_seed": seed,
            "plays": len(plays),
            "source_games": games,
            "source_rows": source_rows,
            "source_diagnostics": {str(key): int(value) for key, value in diagnostics.items()},
            "field_goals": len(field_goals),
            "fumbles": len(fumbles),
        }
    if kind == "nflverse_pbp":
        from generate_nflverse_charts import _load_fumble_reviews
        from paydirt.nflverse_fumble_ledger import (
            FumbleActorReview,
            FumbleEventReview,
            FumbleLossReview,
        )
        from paydirt.nflverse_play_by_play import load_nflverse_play_by_play

        loaded_reviews = ()
        verification = str(profile_config.get("fumble_reviews_verification", "evidence"))
        if profile_config.get("fumble_reviews") is not None:
            if verification == "typed":
                loaded_reviews = _load_typed_fumble_reviews(
                    Path(profile_config["fumble_reviews"])
                )
            else:
                loaded_reviews, _evidence = _load_fumble_reviews(
                    Path(profile_config["fumble_reviews"])
                )
        loss_reviews = tuple(
            review for review in loaded_reviews if isinstance(review, FumbleLossReview)
        )
        actor_reviews = tuple(
            review for review in loaded_reviews if isinstance(review, FumbleActorReview)
        )
        event_reviews = tuple(
            review for review in loaded_reviews if isinstance(review, FumbleEventReview)
        )
        season_data = load_nflverse_play_by_play(
            Path(profile_config["path"]),
            seed=seed,
            fumble_gain_policy=profile_config.get("fumble_gain_policy"),
            fumble_projection_mode=profile_config.get("fumble_projection_mode"),
            fumble_loss_reviews=loss_reviews,
            fumble_actor_reviews=actor_reviews,
            fumble_event_reviews=event_reviews,
        )
        return list(season_data.plays), {
            "loader": "nflverse_pbp",
            "classification_seed": seed,
            "plays": len(season_data.plays),
            "source_games": season_data.games,
            "source_rows": season_data.source_rows,
            "source_diagnostics": {
                str(key): int(value) for key, value in season_data.diagnostics.items()
            },
            "field_goals": len(season_data.field_goals),
            "fumbles": len(season_data.fumbles),
            "fumble_review_records": len(loaded_reviews),
            "fumble_review_verification": verification if loaded_reviews else None,
        }
    raise ValueError(f"Unsupported profile kind: {kind!r}")


def _load_typed_fumble_reviews(path: Path) -> tuple[Any, ...]:
    """Load typed review records without re-validating external evidence PDFs."""
    from .nflverse_fumble_ledger import (
        FumbleActorReview,
        FumbleEventReview,
        FumbleLossReview,
    )

    records = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(records, list):
        raise TypeError("Fumble review file requires a JSON list")
    reviews: list[Any] = []
    for record in records:
        if not isinstance(record, dict):
            raise TypeError("Invalid typed fumble review record")
        values = dict(record)
        values.pop("evidence_file", None)
        review_type = (
            FumbleLossReview
            if "lost" in values
            else FumbleEventReview
            if "modeled_gain" in values or "primary" in values
            else FumbleActorReview
        )
        reviews.append(review_type(**values))
    return tuple(reviews)


def opponent_adjusted_profiles(
    plays: Sequence[EmpiricalPlay],
    team_map: Mapping[str, str],
    games: Sequence[Mapping[str, Any]],
    *,
    shrinkage: float = DEFAULT_PROFILE_SHRINKAGE,
) -> tuple[dict[str, dict[str, float]], dict[str, Any]]:
    """Fit opponent-adjusted offense/defense profiles from classified PBP."""
    normalized_map = {str(key).upper(): str(value) for key, value in team_map.items()}
    folders = list(normalized_map.values())
    if len(set(folders)) != len(folders):
        raise ValueError("Team map folder names must be unique")
    folder_to_abbreviation = {folder: abbreviation for abbreviation, folder in normalized_map.items()}
    offense_plays = [play for play in plays if play.unit == "offense"]
    missing_teams = sorted(
        {
            team
            for play in offense_plays
            for team in (play.team, play.opponent)
            if team not in normalized_map
        }
    )
    if missing_teams:
        raise ValueError(f"Play-by-play has unmapped teams: {', '.join(missing_teams)}")
    missing_schedule = sorted(
        {
            str(game[side])
            for game in games
            for side in ("away", "home")
            if str(game[side]) not in folder_to_abbreviation
        }
    )
    if missing_schedule:
        raise ValueError(f"Schedule has unmapped teams: {', '.join(missing_schedule)}")

    observations: dict[str, list[tuple[str, str, float]]] = {
        "rushing": [],
        "passing": [],
        "total": [],
        "scoring": [],
    }
    counts = {name: 0 for name in observations}
    skipped = {name: 0 for name in observations}
    for play in offense_plays:
        category = _category(play.result)
        if play.chart in _RUN_CHARTS:
            if category == "penalty":
                continue
            yards = _result_yards(play)
            if yards is None:
                skipped["rushing"] += 1
                continue
            observations["rushing"].append((play.team, play.opponent, float(yards)))
            observations["total"].append((play.team, play.opponent, float(yards)))
            counts["rushing"] += 1
            counts["total"] += 1
        elif play.chart in _PASS_CHARTS:
            if category not in _ATTEMPT_CATEGORIES:
                continue
            try:
                yards = _passing_attempt_yards(play)
            except ValueError:
                skipped["passing"] += 1
                continue
            if yards is None:
                skipped["passing"] += 1
                continue
            observations["passing"].append((play.team, play.opponent, float(yards)))
            observations["total"].append((play.team, play.opponent, float(yards)))
            counts["passing"] += 1
            counts["total"] += 1
        elif play.chart == "qb_time":
            yards = _result_yards(play)
            if yards is None:
                skipped["total"] += 1
                continue
            observations["total"].append((play.team, play.opponent, float(yards)))
            counts["total"] += 1
    for game in games:
        away = folder_to_abbreviation[str(game["away"])]
        home = folder_to_abbreviation[str(game["home"])]
        observations["scoring"].append((away, home, float(game["away_score"])))
        observations["scoring"].append((home, away, float(game["home_score"])))
        counts["scoring"] += 2
    for name, rows in observations.items():
        if not rows:
            raise ValueError(f"No eligible {name} observations for the opponent-adjusted profile")

    fits = {
        name: fit_additive_effects(rows, shrinkage=float(shrinkage))
        for name, rows in observations.items()
    }
    profiles: dict[str, dict[str, float]] = {folder: {} for folder in folders}
    for folder, abbreviation in folder_to_abbreviation.items():
        for category, spec in CATEGORIES.items():
            fit = fits[spec.profile_source]
            effects = (
                fit.offense_effects if category.endswith("_offense") else fit.defense_effects
            )
            if abbreviation not in effects:
                raise ValueError(
                    f"Missing {abbreviation} in {spec.profile_source} profile for {category}"
                )
            profiles[folder][spec.metric] = float(fit.baseline + effects[abbreviation])
    return profiles, {
        "method": "ridge_additive_pbp_profile",
        "shrinkage": float(shrinkage),
        "team_count": len(folders),
        "observations": counts,
        "skipped_plays": skipped,
        "baselines": {name: float(fit.baseline) for name, fit in fits.items()},
        "scoring_basis": "regular-season schedule final scores",
        "definition": "profile = league baseline + team effect from additive offense/defense fit",
    }


def simulate_repetition(
    task: tuple[str, str, Sequence[tuple[str, str]], int],
) -> tuple[str, int, dict[str, dict[str, int]]]:
    """Simulate one full regular season under the chart-focused audit policy."""
    from .auto_game import run_auto_game
    from .chart_calibration import EngineCalibrationObserver
    from .chart_engine_audit import _factory

    season, season_dir, schedule, seed = task
    totals: dict[str, TeamTotals] = defaultdict(TeamTotals)
    for index, (away, home) in enumerate(schedule):
        random.seed(seed + index * 1009)
        observer = EngineCalibrationObserver()
        with contextlib.redirect_stdout(io.StringIO()):
            game = run_auto_game(
                str(Path(season_dir) / away),
                str(Path(season_dir) / home),
                ai_factory=_factory("chart-focused"),
                on_decision=observer.on_decision,
                on_result=observer.on_result,
                play_limit=750,
                display_stats=False,
            )
        if game is None or not game.state.game_over or game.has_untimed_down():
            raise RuntimeError(f"Incomplete ranking-audit game: {away} at {home}")
        observer.finalize_game(game)
        report = observer.report()
        names = {
            "away": game.state.away_chart.peripheral.short_name,
            "home": game.state.home_chart.peripheral.short_name,
        }
        for side, opponent in (("away", "home"), ("home", "away")):
            own = report["teams"][names[side]]
            other = report["teams"][names[opponent]]
            team = away if side == "away" else home
            current = totals[team]
            current.games += 1
            current.off_rush_att += int(own["rushing_attempts"])
            current.off_rush_yds += int(own["rushing_yards"])
            current.off_pass_att += int(own["pass_attempts"])
            current.off_pass_yds += int(own["passing_yards"])
            current.off_completions += int(own["completions"])
            current.off_sacks += int(own["sacks"])
            current.off_sack_yds += int(own["sack_yards"])
            current.points += int(own["points"])
            current.def_rush_att += int(other["rushing_attempts"])
            current.def_rush_yds += int(other["rushing_yards"])
            current.def_pass_att += int(other["pass_attempts"])
            current.def_pass_yds += int(other["passing_yards"])
            current.def_completions += int(other["completions"])
            current.def_sacks += int(other["sacks"])
            current.def_sack_yds += int(other["sack_yards"])
            current.points_allowed += int(other["points"])
    return season, seed, {team: asdict(value) for team, value in totals.items()}
