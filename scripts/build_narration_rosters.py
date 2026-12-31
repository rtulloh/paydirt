"""Rebuild generated narration rosters from a full season of play-by-play.

Narration rosters are optional metadata used only for player names. They must not
be built from one late-season ACT snapshot: reserve and injured players are
absent from that week, so a third-stringer can become ``qb[0]`` and every pass
is narrated in his name. Ordering here follows actual usage for the season, with
the roster file supplying spelling and the players who never recorded a snap.
"""

from __future__ import annotations

import argparse
import csv
import gzip
import json
import re
from collections import Counter, defaultdict
from collections.abc import Iterable
from pathlib import Path
from typing import Any

POSITIONS = ("qb", "rb", "wr", "te", "ol", "dl", "lb", "db", "k", "p", "kr")

# Play-by-play and roster feeds abbreviate a few clubs differently from the
# season directory's ``short_name``. Keep the mapping explicit and reviewed.
TEAM_CODE_ALIASES = {"Rams": "LA"}


def surname(display: str) -> str:
    """Return a comparable surname from ``P.Mahomes`` or ``Patrick Mahomes``.

    Play-by-play abbreviates to an initial plus surname; rosters spell the name
    out, sometimes with a generational suffix. Both collapse to the surname so
    the two sources can be matched.
    """
    cleaned = display.replace(".", " ").strip()
    if not cleaned:
        return ""
    parts = cleaned.split()
    while len(parts) > 1 and parts[-1].lower() in {"jr", "sr", "ii", "iii", "iv", "v"}:
        parts.pop()
    return re.sub(r"[^a-z]", "", parts[-1].lower())


def _name_index(names: Iterable[str]) -> dict[str, str]:
    """Map surname to the spelled-out name, keeping the first occurrence."""
    index: dict[str, str] = {}
    for name in names:
        index.setdefault(surname(name), name)
    return index


def _full_name(display: str) -> str:
    """Normalize a spelled-out name for exact, suffix-insensitive matching."""
    cleaned = display.replace(".", " ").strip()
    parts = cleaned.split()
    while len(parts) > 1 and parts[-1].lower() in {"jr", "sr", "ii", "iii", "iv", "v"}:
        parts.pop()
    return " ".join(parts).lower()


def _ordered(
    usage: Counter,
    roster_names: Iterable[str],
    names: dict[str, str],
    known_positions: dict[str, str],
    position: str,
) -> tuple[list[str], Counter[str]]:
    """Order one position group by real usage and return its player counts.

    The roster feed's position is authoritative: a quarterback who scrambled or
    a tight end who lined up wide must not appear in another group. Players the
    snapshot dropped (reserve or injured all season) are recovered from that
    feed, so a starter is never silently replaced by a backup.
    """
    eligible = {
        key for key, listed in known_positions.items()
        if listed == position or (position == "rb" and listed in {"rb", "fb"})
    }
    candidates = list(roster_names)
    by_full_name = {_full_name(name): name for name in candidates}
    by_surname = _name_index(candidates)
    ordered: list[str] = []
    counts: Counter[str] = Counter()
    used_names: set[str] = set()
    for key, count in usage.most_common():
        if key not in eligible or count <= 0:
            continue
        display = names.get(key)
        if display is None:
            continue
        spelled = by_full_name.get(_full_name(display)) or by_surname.get(surname(display), display)
        counts[spelled] += count
        if spelled in used_names:
            continue
        ordered.append(spelled)
        used_names.add(spelled)
    for name in candidates:
        if name not in used_names:
            ordered.append(name)
            used_names.add(name)
    return ordered, counts


def _normalized_usage(counts: Counter[str]) -> dict[str, float]:
    """Normalize positive per-player counts into shares that sum to one."""
    total = sum(counts.values())
    if total <= 0:
        return {}
    return {
        name: round(count / total, 6)
        for name, count in counts.items()
        if count > 0
    }


def build_rosters(
    play_by_play: Path,
    season_dir: Path,
    roster_source: Path | None = None,
    *,
    roster_glob: str = "*/roster.json",
) -> dict[str, dict[str, Any]]:
    """Return rebuilt rosters keyed by team directory name.

    Args:
        play_by_play: Compressed nflverse play-by-play for one season.
        season_dir: Directory holding ``<Team>/roster.json`` and ``team.yaml``.
        roster_source: Optional nflverse roster CSV (gzip) that names every player.
        roster_glob: Pattern selecting existing rosters to rebuild.

    Returns:
        Mapping of team directory name to position lists, starters first, plus
        an optional ``usage`` map of normalized shares for sampled positions.
    """
    passing: dict[str, Counter] = defaultdict(Counter)
    rushing: dict[str, Counter] = defaultdict(Counter)
    receiving: dict[str, Counter] = defaultdict(Counter)
    with gzip.open(play_by_play, "rt", encoding="utf-8") as handle:
        for row in csv.DictReader(handle):
            team = row.get("posteam")
            if not team:
                continue
            if row.get("passer_player_id"):
                passing[team][row["passer_player_id"]] += 1
            if row.get("rusher_player_id"):
                rushing[team][row["rusher_player_id"]] += 1
            if row.get("receiver_player_id"):
                receiving[team][row["receiver_player_id"]] += 1

    names: dict[str, str] = {}
    known_positions: dict[str, str] = {}
    known_teams: dict[str, str] = {}
    if roster_source is not None:
        with gzip.open(roster_source, "rt", encoding="utf-8") as handle:
            for row in csv.DictReader(handle):
                player_id = row.get("gsis_id")
                if not player_id:
                    continue
                names[player_id] = row.get("full_name") or names.get(player_id, "")
                position = (row.get("position") or "").upper()
                if position:
                    known_positions[player_id] = position.lower()
                team = row.get("team")
                if team:
                    known_teams[player_id] = team

    rebuilt: dict[str, dict[str, Any]] = {}
    for roster_path in sorted(season_dir.glob(roster_glob)):
        team_dir = roster_path.parent
        metadata = (team_dir / "team.yaml").read_text(encoding="utf-8")
        match = re.search(r'short_name:\s*"([A-Z0-9]+)', metadata)
        if not match:
            continue
        code = TEAM_CODE_ALIASES.get(team_dir.name, match.group(1))
        existing = json.loads(roster_path.read_text(encoding="utf-8"))
        groups: dict[str, Any] = {
            position: list(existing.get(position, [])) for position in POSITIONS
        }
        usage = {
            "qb": passing[code],
            "rb": rushing[code],
            "wr": receiving[code],
            "te": receiving[code],
        }
        group_usage: dict[str, dict[str, float]] = {}
        for position in ("qb", "rb", "wr", "te"):
            source_names = (
                names[key] for key, listed in known_positions.items()
                if known_teams.get(key) == code
                and (listed == position or (position == "rb" and listed == "fb"))
            )
            order, counts = _ordered(
                usage[position], source_names, names, known_positions, position
            )
            groups[position] = order
            # Quarterback narration always names the starter (qb[0]), so only
            # the sampled skill positions need per-player weights.
            if position != "qb":
                weights = _normalized_usage(counts)
                if weights:
                    group_usage[position] = weights
        if group_usage:
            groups["usage"] = group_usage
        rebuilt[team_dir.name] = {key: value for key, value in groups.items() if value}
    return rebuilt


def main(argv: list[str] | None = None) -> int:
    """Rewrite roster files in place, reporting the new leading quarterback."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--play-by-play", type=Path, required=True)
    parser.add_argument("--season-dir", type=Path, required=True)
    parser.add_argument("--roster-source", type=Path, help="nflverse roster CSV (.gz) naming players")
    parser.add_argument("--write", action="store_true", help="Rewrite roster.json files")
    args = parser.parse_args(argv)

    rebuilt = build_rosters(args.play_by_play, args.season_dir, args.roster_source)
    for team, groups in rebuilt.items():
        print(f"{team:<14} qb[0]={groups['qb'][0] if groups.get('qb') else '-'}")
        if args.write:
            target = args.season_dir / team / "roster.json"
            target.write_text(json.dumps(groups, indent=2) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
