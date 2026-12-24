#!/usr/bin/env python3
"""Run the repeatable season-ranking audit and write a JSON QA receipt."""

from __future__ import annotations

import argparse
import json
import multiprocessing
import os
import subprocess
import sys
from collections.abc import Mapping
from concurrent.futures import ProcessPoolExecutor, as_completed
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from paydirt.chart_engine_audit import chart_fingerprint, engine_fingerprint
from paydirt.season_ranking_audit import (
    DEFAULT_PROFILE_SHRINKAGE,
    SeasonReceiptInput,
    build_receipt,
    build_season_receipt,
    combined_digest,
    directory_identity,
    file_identity,
    load_audit_config,
    load_normalized_source,
    load_profile_plays,
    load_schedule,
    load_team_map,
    load_weekly_source,
    opponent_adjusted_profiles,
    simulate_repetition,
    verify_manifest_inputs,
)


def _jsonable(value: Any) -> Any:
    if isinstance(value, Path):
        return str(value)
    if isinstance(value, Mapping):
        return {str(key): _jsonable(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_jsonable(item) for item in value]
    return value


def _chart_teams(charts_dir: Path) -> set[str]:
    teams = {
        path.name
        for path in charts_dir.iterdir()
        if path.is_dir() and (path / "team.yaml").is_file()
    }
    if not teams:
        raise ValueError(f"No chart team directories found in {charts_dir}")
    return teams


def _validate_teams(season: str, teams: set[str], label: str, expected: set[str]) -> None:
    if teams == expected:
        return
    missing = sorted(expected - teams)
    extra = sorted(teams - expected)
    raise ValueError(f"{season}: {label} teams differ (missing={missing}, extra={extra})")


def _source_identity(source_config: Mapping[str, Any], team_map: Path) -> dict[str, Any]:
    identity: dict[str, Any] = {"team_map": file_identity(team_map)}
    if source_config["kind"] == "normalized_stats":
        identity["stats_dir"] = directory_identity(source_config["stats_dir"], "*.json")
    else:
        identity["weekly"] = file_identity(source_config["weekly"])
    return identity


def _profile_identity(profile_config: Mapping[str, Any], team_map: Path) -> dict[str, Any]:
    identity: dict[str, Any] = {"team_map": file_identity(team_map)}
    if profile_config["kind"] == "pfr_pbp":
        identity["html_dir"] = directory_identity(profile_config["html_dir"], "*.htm*")
        if profile_config.get("source_scope") is not None:
            identity["source_scope"] = file_identity(profile_config["source_scope"])
        ledger = profile_config.get("ledger_path")
        if ledger is not None and Path(ledger).is_file():
            identity["classification_ledger"] = file_identity(ledger)
    else:
        identity["play_by_play"] = file_identity(profile_config["path"])
        if profile_config.get("fumble_reviews") is not None:
            identity["fumble_reviews"] = file_identity(profile_config["fumble_reviews"])
    return identity


def _manifest_identity_and_check(
    season_config: Mapping[str, Any],
) -> tuple[dict[str, Any] | None, dict[str, Any] | None]:
    manifest_path = season_config.get("manifest")
    if manifest_path is None:
        return None, None
    manifest_identity = file_identity(manifest_path)
    manifest_inputs = season_config.get("manifest_inputs", [])
    manifest = json.loads(Path(manifest_path).read_text(encoding="utf-8"))
    check = verify_manifest_inputs(
        manifest,
        manifest_inputs,
        projection_code_root=ROOT,
    )
    check["manifest_path"] = str(manifest_path)
    check["manifest_sha256"] = manifest_identity["sha256"]
    return manifest_identity, check


def _profile_shrinkage(profile_config: Mapping[str, Any], manifest_path: Path | None) -> float:
    if profile_config.get("shrinkage") is not None:
        return float(profile_config["shrinkage"])
    if manifest_path is not None and Path(manifest_path).is_file():
        manifest = json.loads(Path(manifest_path).read_text(encoding="utf-8"))
        adjustment = manifest.get("opponent_adjustment")
        if isinstance(adjustment, Mapping) and adjustment.get("shrinkage") is not None:
            return float(adjustment["shrinkage"])
    return DEFAULT_PROFILE_SHRINKAGE


def _git_head() -> str | None:
    try:
        return subprocess.check_output(
            ["git", "rev-parse", "HEAD"], cwd=ROOT, text=True, stderr=subprocess.DEVNULL
        ).strip()
    except (OSError, subprocess.CalledProcessError):
        return None


def _prepare_season(
    season: str,
    season_config: Mapping[str, Any],
) -> dict[str, Any]:
    games = load_schedule(season_config["schedule"], season)
    team_map = load_team_map(season_config["team_map"])
    source_config = season_config["source"]
    if source_config["kind"] == "normalized_stats":
        source_totals = load_normalized_source(
            source_config["stats_dir"], games, expected_season=season
        )
    else:
        source_totals = load_weekly_source(source_config["weekly"], team_map, games)
    chart_teams = _chart_teams(season_config["charts_dir"])
    _validate_teams(season, set(source_totals), "source", chart_teams)
    schedule_teams = {str(game["away"]) for game in games} | {
        str(game["home"]) for game in games
    }
    _validate_teams(season, schedule_teams, "schedule", chart_teams)

    profile_config = season_config["profile"]
    plays, source_profile_diagnostics = load_profile_plays(profile_config)
    shrinkage = _profile_shrinkage(profile_config, season_config.get("manifest"))
    profile_values, fit_diagnostics = opponent_adjusted_profiles(
        plays, team_map, games, shrinkage=shrinkage
    )
    _validate_teams(season, set(profile_values), "profile", chart_teams)
    profile_diagnostics = {**source_profile_diagnostics, "fit": fit_diagnostics}

    schedule_identity = file_identity(season_config["schedule"])
    source_identity = _source_identity(source_config, season_config["team_map"])
    profile_identity = _profile_identity(profile_config, season_config["team_map"])
    chart_identity = {
        "path": str(season_config["charts_dir"]),
        "fingerprint": chart_fingerprint(season_config["charts_dir"]),
    }
    manifest_identity, manifest_check = _manifest_identity_and_check(season_config)
    identity = {
        "schedule": schedule_identity,
        "source": source_identity,
        "profile": profile_identity,
        "charts": chart_identity,
        "manifest": manifest_identity,
    }
    return {
        "games": games,
        "teams": tuple(sorted(chart_teams)),
        "charts_dir": season_config["charts_dir"],
        "chart_fingerprint": chart_identity["fingerprint"],
        "schedule_identity": schedule_identity,
        "source_mode": source_config["kind"],
        "source_identity": source_identity,
        "source_totals": source_totals,
        "profile_identity": profile_identity,
        "profile_values": profile_values,
        "profile_diagnostics": profile_diagnostics,
        "manifest_identity": manifest_identity,
        "manifest_check": manifest_check,
        "configuration": _jsonable(season_config),
        "input_digest": combined_digest(identity),
    }


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, required=True, help="Local JSON audit configuration")
    parser.add_argument(
        "--seasons",
        nargs="+",
        help="Season keys to run; defaults to every season in the configuration",
    )
    parser.add_argument("--repetitions", type=int, default=32)
    parser.add_argument("--seed", type=int, default=8306)
    parser.add_argument("--workers", type=int, default=min(8, os.cpu_count() or 1))
    parser.add_argument(
        "--output",
        type=Path,
        default=Path(".ai-audits/season-ranking-audit/season-ranking-receipt.json"),
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.repetitions < 1 or args.workers < 1:
        parser.error("repetitions and workers must be positive")
    config = load_audit_config(args.config)
    if args.seasons:
        unknown = [season for season in args.seasons if season not in config["seasons"]]
        if unknown:
            parser.error(f"Seasons not present in configuration: {', '.join(unknown)}")
        selected = list(args.seasons)
    else:
        selected = list(config["seasons"])
    output = args.output.expanduser()
    if not output.is_absolute():
        output = ROOT / output
    output = output.resolve()
    for season in selected:
        if output.is_relative_to(Path(config["seasons"][season]["charts_dir"])):
            parser.error("Audit output must be outside committed chart inputs")

    started = datetime.now(timezone.utc)
    contexts: dict[str, dict[str, Any]] = {}
    tasks: list[tuple[str, str, tuple[tuple[str, str], ...], int]] = []
    for season in selected:
        season_config = config["seasons"][season]
        context = _prepare_season(season, season_config)
        contexts[season] = context
        schedule = tuple((str(game["away"]), str(game["home"])) for game in context["games"])
        for repetition in range(args.repetitions):
            tasks.append(
                (
                    season,
                    str(context["charts_dir"]),
                    schedule,
                    args.seed + repetition * 1_000_003,
                )
            )
        print(
            f"{season}: {len(context['teams'])} teams, {len(context['games'])} regular-season "
            f"games, source={context['source_mode']}, "
            f"profile_observations={context['profile_diagnostics']['fit']['observations']}",
            flush=True,
        )

    print(
        f"Simulating {len(tasks)} season repetitions ({args.repetitions} x {len(selected)} "
        f"seasons) with {args.workers} workers...",
        flush=True,
    )
    results_by_season: dict[str, dict[int, dict[str, Any]]] = {
        season: {} for season in selected
    }
    with ProcessPoolExecutor(
        max_workers=args.workers,
        mp_context=multiprocessing.get_context("spawn"),
    ) as pool:
        pending = {pool.submit(simulate_repetition, task): task for task in tasks}
        completed = 0
        progress_step = max(1, len(tasks) // 8)
        for future in as_completed(pending):
            season, repetition_seed, raw_totals = future.result()
            repetition = (repetition_seed - args.seed) // 1_000_003
            results_by_season[season][repetition] = raw_totals
            completed += 1
            if completed == len(tasks) or completed % progress_step == 0:
                print(f"  completed {completed}/{len(tasks)} repetitions", flush=True)

    seasons_receipt: dict[str, dict[str, Any]] = {}
    for season in selected:
        context = contexts[season]
        reps = results_by_season[season]
        missing = [index for index in range(args.repetitions) if index not in reps]
        if missing:
            raise RuntimeError(f"{season}: missing simulated repetitions: {missing}")
        rep_totals = [reps[index] for index in range(args.repetitions)]
        seasons_receipt[season] = build_season_receipt(
            SeasonReceiptInput(
                season=season,
                games=tuple(context["games"]),
                charts_dir=context["charts_dir"],
                chart_fingerprint=context["chart_fingerprint"],
                schedule_identity=context["schedule_identity"],
                source_mode=context["source_mode"],
                source_identity=context["source_identity"],
                source_totals=context["source_totals"],
                rep_totals=rep_totals,
                profile_identity=context["profile_identity"],
                profile_values=context["profile_values"],
                profile_diagnostics=context["profile_diagnostics"],
                manifest_identity=context["manifest_identity"],
                manifest_check=context["manifest_check"],
                configuration=context["configuration"],
                input_digest=context["input_digest"],
            )
        )

    receipt = build_receipt(
        seasons=seasons_receipt,
        repetitions=args.repetitions,
        seed=args.seed,
        engine_fingerprint=engine_fingerprint(),
        git_head=_git_head(),
        generated_at=started.isoformat(),
        config_sha256=config["config_sha256"],
    )
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(receipt, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(f"Wrote {output}")
    for season, entry in receipt["seasons"].items():
        print(
            f"{season} ({entry['teams']} teams, {entry['regular_season_games']} games, "
            f"source={entry['source']['mode']}):"
        )
        for category, item in entry["categories"].items():
            raw = item["comparisons"]["raw_source_vs_simulated"]
            profile = item["comparisons"]["opponent_adjusted_profile_vs_simulated"]
            window = item["window"]
            print(
                f"  {category:18s} source rho={raw['spearman']:.3f} "
                f"top={raw['top5_overlap']}/{window} bottom={raw['bottom5_overlap']}/{window} | "
                f"profile rho={profile['spearman']:.3f} "
                f"top={profile['top5_overlap']}/{window} "
                f"bottom={profile['bottom5_overlap']}/{window}"
            )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
