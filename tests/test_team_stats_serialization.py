"""Engine team statistics serialize into stable box-score payloads."""
from paydirt.game_state import TeamStats, team_stats_to_dict


def test_team_stats_to_dict_exposes_box_score_fields_and_net_passing() -> None:
    stats = TeamStats(
        first_downs=18,
        total_yards=342,
        rushing_yards=131,
        passing_yards=229,
        sacks=3,
        sack_yards=17,
        turnovers=1,
        penalties=4,
        penalty_yards=35,
        interceptions_thrown=1,
        fumbles_lost=0,
    )

    box = team_stats_to_dict(stats)

    assert box["first_downs"] == 18
    assert box["total_yards"] == 342
    assert box["rushing_yards"] == 131
    assert box["passing_yards"] == 229
    assert box["net_passing_yards"] == 212
    assert box["turnovers"] == 1
    assert box["interceptions_thrown"] == 1
    assert box["fumbles_lost"] == 0
    assert box["penalties"] == 4
    assert box["penalty_yards"] == 35
    assert box["sacks"] == 3
    assert box["sack_yards"] == 17


def test_team_stats_to_dict_keeps_incomplete_legacy_turnovers_unknown() -> None:
    stats = TeamStats(turnovers=2, interceptions_thrown=2, fumbles_lost=0)
    stats._turnover_breakdown_complete = False

    box = team_stats_to_dict(stats)

    assert box["turnovers"] == 2
    assert box["interceptions_thrown"] is None
    assert box["fumbles_lost"] is None


def test_team_stats_to_dict_returns_none_for_absent_or_unrecorded_stats() -> None:
    assert team_stats_to_dict(None) is None

    stats = TeamStats(total_yards=42)
    stats._box_score_recorded = False

    assert team_stats_to_dict(stats) is None
