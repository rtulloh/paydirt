"""Generated narration rosters must name the quarterback who actually played.

Rosters were built from each team's single most-populated ACT week. Late-season
reserve and injured players are dropped from that snapshot, so the first listed
quarterback could be a third-stringer: the 2025 Chiefs named Chris Oladokun
while Patrick Mahomes threw 539 passes. These checks use synthetic feeds only.
"""

from __future__ import annotations

import csv
import gzip
import json
from pathlib import Path

from paydirt.commentary import TeamRoster
from scripts.build_narration_rosters import build_rosters, surname

TEAM = "Chiefs"
CODE = "KC"


def _write_csv_gz(path: Path, rows: list[dict[str, str]]) -> Path:
    with gzip.open(path, "wt", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    return path


def _season(tmp_path: Path, roster: dict[str, list[str]]) -> Path:
    season_dir = tmp_path / "seasons" / "2025"
    team_dir = season_dir / TEAM
    team_dir.mkdir(parents=True)
    (team_dir / "team.yaml").write_text(f'short_name: "{CODE}"\n', encoding="utf-8")
    (team_dir / "roster.json").write_text(json.dumps(roster), encoding="utf-8")
    return season_dir


def _usage(*, passes: int, carries: int, catches: int) -> list[dict[str, str]]:
    return [
        {
            "posteam": CODE,
            "passer_player_id": "qb-starter",
            "rusher_player_id": "rb-starter",
            "receiver_player_id": "wr-starter",
        }
        for _ in range(max(passes, carries, catches))
    ]


def _roster_source(*rows: dict[str, str]) -> list[dict[str, str]]:
    return [
        {"gsis_id": "", "full_name": "", "position": "", "team": CODE},
        *rows,
    ]


def _player(player_id: str, name: str, position: str) -> dict[str, str]:
    return {"gsis_id": player_id, "full_name": name, "position": position, "team": CODE}


def test_late_season_starter_recovered_from_roster_source(tmp_path: Path) -> None:
    """A reserve-only snapshot must not make the backup ``qb[0]``."""
    season_dir = _season(tmp_path, {"qb": ["Chris Oladokun"], "te": ["Jared Wiley"]})
    pbp = _write_csv_gz(tmp_path / "pbp.csv.gz", _usage(passes=3, carries=0, catches=0))
    source = _write_csv_gz(
        tmp_path / "roster.csv.gz",
        _roster_source(
            _player("qb-starter", "Patrick Mahomes", "QB"),
            _player("qb-backup", "Chris Oladokun", "QB"),
            _player("te-starter", "Travis Kelce", "TE"),
            _player("wr-starter", "Rashee Rice", "WR"),
            _player("rb-starter", "Isiah Pacheco", "RB"),
        ),
    )

    rebuilt = build_rosters(pbp, season_dir, source)[TEAM]

    assert rebuilt["qb"] == ["Patrick Mahomes", "Chris Oladokun"]
    assert rebuilt["te"] == ["Travis Kelce"]
    assert rebuilt["wr"] == ["Rashee Rice"]
    assert rebuilt["rb"] == ["Isiah Pacheco"]


def test_position_groups_follow_usage_and_drop_contaminated_entries(tmp_path: Path) -> None:
    """Usage order wins, and the roster feed's position is authoritative."""
    season_dir = _season(
        tmp_path,
        {"qb": ["Backup"], "rb": ["Wrong Runner"], "wr": ["Wrong Receiver"], "te": ["Wrong Tight End"]},
    )
    usage = [
        {"posteam": CODE, "passer_player_id": "qb-2", "rusher_player_id": "rb-2",
         "receiver_player_id": "wr-2"},
        {"posteam": CODE, "passer_player_id": "qb-1", "rusher_player_id": "rb-1",
         "receiver_player_id": "wr-1"},
        {"posteam": CODE, "passer_player_id": "qb-1", "rusher_player_id": "rb-1",
         "receiver_player_id": "wr-1"},
    ]
    pbp = _write_csv_gz(tmp_path / "pbp.csv.gz", usage)
    source = _write_csv_gz(
        tmp_path / "roster.csv.gz",
        _roster_source(
            _player("qb-1", "Starter Quarterback", "QB"),
            _player("qb-2", "Backup Quarterback", "QB"),
            _player("rb-1", "Starter Runner", "RB"),
            _player("rb-2", "Backup Runner", "RB"),
            _player("wr-1", "Starter Receiver", "WR"),
            _player("wr-2", "Backup Receiver", "WR"),
            _player("te-1", "Starting Tight End", "TE"),
        ),
    )

    rebuilt = build_rosters(pbp, season_dir, source)[TEAM]

    assert rebuilt["qb"] == ["Starter Quarterback", "Backup Quarterback"]
    assert rebuilt["rb"] == ["Starter Runner", "Backup Runner"]
    assert rebuilt["wr"] == ["Starter Receiver", "Backup Receiver"]
    assert rebuilt["te"] == ["Starting Tight End"]
    assert "Wrong Runner" not in rebuilt["rb"]
    assert "Wrong Receiver" not in rebuilt["wr"]


def test_generational_suffix_and_abbreviated_names_match() -> None:
    """PBP abbreviates to an initial; rosters spell the name with a suffix."""
    assert surname("P.Mahomes") == surname("Patrick Mahomes")
    assert surname("Michael Pittman Jr.") == surname("M.Pittman")
    assert surname("Robert Griffin III") == surname("R.Griffin")


def test_teammates_sharing_a_surname_are_not_collapsed(tmp_path: Path) -> None:
    """Usage identifies each player, so a surname collision must keep both."""
    season_dir = _season(tmp_path, {"qb": []})
    usage = [
        {"posteam": CODE, "passer_player_id": "qb-1", "rusher_player_id": "",
         "receiver_player_id": ""},
        {"posteam": CODE, "passer_player_id": "qb-1", "rusher_player_id": "",
         "receiver_player_id": ""},
        {"posteam": CODE, "passer_player_id": "qb-2", "rusher_player_id": "",
         "receiver_player_id": ""},
    ]
    pbp = _write_csv_gz(tmp_path / "pbp.csv.gz", usage)
    source = _write_csv_gz(
        tmp_path / "roster.csv.gz",
        _roster_source(
            _player("qb-1", "Josh Allen", "QB"),
            _player("qb-2", "Kyle Allen", "QB"),
        ),
    )

    rebuilt = build_rosters(pbp, season_dir, source)[TEAM]

    assert rebuilt["qb"] == ["Josh Allen", "Kyle Allen"]


def test_roster_keeps_backup_quarterbacks_behind_the_starter(tmp_path: Path) -> None:
    """A fix must not swap one name for another by dropping the position group."""
    season_dir = _season(tmp_path, {"qb": ["Chris Oladokun"]})
    pbp = _write_csv_gz(tmp_path / "pbp.csv.gz", _usage(passes=2, carries=0, catches=0))
    source = _write_csv_gz(
        tmp_path / "roster.csv.gz",
        _roster_source(
            _player("qb-starter", "Patrick Mahomes", "QB"),
            _player("qb-backup", "Chris Oladokun", "QB"),
            _player("qb-third", "Shane Buechele", "QB"),
        ),
    )

    rebuilt = build_rosters(pbp, season_dir, source)[TEAM]

    assert rebuilt["qb"] == ["Patrick Mahomes", "Chris Oladokun", "Shane Buechele"]


def test_commentary_uses_first_listed_quarterback() -> None:
    """The engine reads qb[0], so ordering is the contract, not selection."""
    roster = TeamRoster(qb=["Patrick Mahomes", "Chris Oladokun"])
    assert roster.qb[0] == "Patrick Mahomes"


def test_build_rosters_emits_normalized_usage_weights(tmp_path: Path) -> None:
    """PBP counters become optional per-position weights keyed by roster names."""
    season_dir = _season(
        tmp_path,
        {
            "qb": ["Backup QB"],
            "rb": ["Reserve Runner"],
            "wr": ["Reserve Receiver"],
        },
    )
    rows = []
    for _ in range(3):
        rows.append({
            "posteam": CODE, "passer_player_id": "",
            "rusher_player_id": "rb-1", "receiver_player_id": "wr-1",
        })
    rows.append({
        "posteam": CODE, "passer_player_id": "",
        "rusher_player_id": "rb-2", "receiver_player_id": "wr-1",
    })
    for passer in ("qb-1", "qb-1", "qb-2"):
        rows.append({
            "posteam": CODE, "passer_player_id": passer,
            "rusher_player_id": "", "receiver_player_id": "",
        })
    pbp = _write_csv_gz(tmp_path / "pbp.csv.gz", rows)
    source = _write_csv_gz(
        tmp_path / "roster.csv.gz",
        _roster_source(
            _player("qb-1", "Starter QB", "QB"),
            _player("qb-2", "Backup QB", "QB"),
            _player("rb-1", "Starter Runner", "RB"),
            _player("rb-2", "Backup Runner", "RB"),
            _player("rb-3", "Unused Runner", "RB"),
            _player("wr-1", "Starter Receiver", "WR"),
            _player("wr-2", "Unused Receiver", "WR"),
        ),
    )

    rebuilt = build_rosters(pbp, season_dir, source)[TEAM]

    assert rebuilt["qb"] == ["Starter QB", "Backup QB"]
    assert rebuilt["rb"] == ["Starter Runner", "Backup Runner", "Unused Runner"]
    assert rebuilt["wr"] == ["Starter Receiver", "Unused Receiver"]
    assert rebuilt["usage"]["rb"] == {"Starter Runner": 0.75, "Backup Runner": 0.25}
    assert rebuilt["usage"]["wr"] == {"Starter Receiver": 1.0}
    assert "Unused Runner" not in rebuilt["usage"]["rb"]
    assert "Unused Receiver" not in rebuilt["usage"]["wr"]
    assert "qb" not in rebuilt["usage"]
    assert "te" not in rebuilt["usage"]
