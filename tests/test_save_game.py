"""
Tests for game save/load functionality.
"""
import json
import os
import tempfile

import pytest

from paydirt.chart_loader import load_team_chart
from paydirt.game_engine import PaydirtGameEngine, ScoringPlay
from paydirt.overtime_rules import OvertimeFormat
from paydirt.save_game import get_save_info, load_game, save_game
from paydirt.season_rules import KickoffConfig


@pytest.fixture
def game():
    """Create a game engine with real 2026 team charts (save/load needs valid paths)."""
    home_chart = load_team_chart("seasons/2026/Ironclads")
    away_chart = load_team_chart("seasons/2026/Thunderhawks")
    return PaydirtGameEngine(home_chart, away_chart)


@pytest.fixture
def temp_save_file():
    """Create a temporary save file path."""
    fd, path = tempfile.mkstemp(suffix='.json')
    os.close(fd)
    yield path
    # Cleanup
    if os.path.exists(path):
        os.remove(path)


class TestSaveGame:
    """Tests for save_game function."""

    def test_save_creates_file(self, game, temp_save_file):
        """save_game should create a JSON file."""
        save_game(game, filepath=temp_save_file)
        assert os.path.exists(temp_save_file)

    def test_save_contains_required_fields(self, game, temp_save_file):
        """Saved file should contain all required fields."""
        save_game(game, filepath=temp_save_file)
        
        with open(temp_save_file, 'r') as f:
            data = json.load(f)
        
        required_fields = [
            'version', 'saved_at', 'away_team_path', 'home_team_path',
            'human_is_away', 'human_is_home', 'home_score', 'away_score',
            'quarter', 'time_remaining', 'is_home_possession', 'ball_position',
            'down', 'yards_to_go', 'game_over', 'home_timeouts', 'away_timeouts',
            'home_stats', 'away_stats', 'scoring_plays'
        ]
        for field in required_fields:
            assert field in data, f"Missing field: {field}"

    def test_save_preserves_game_state(self, game, temp_save_file):
        """Saved state should match game state."""
        # Modify game state
        game.state.home_score = 14
        game.state.away_score = 7
        game.state.quarter = 2
        game.state.time_remaining = 5.5
        game.state.ball_position = 65
        game.state.down = 3
        game.state.yards_to_go = 8
        game.state.home_timeouts = 2
        game.state.away_timeouts = 1
        
        save_game(game, filepath=temp_save_file)
        
        with open(temp_save_file, 'r') as f:
            data = json.load(f)
        
        assert data['home_score'] == 14
        assert data['away_score'] == 7
        assert data['quarter'] == 2
        assert data['time_remaining'] == 5.5
        assert data['ball_position'] == 65
        assert data['down'] == 3
        assert data['yards_to_go'] == 8
        assert data['home_timeouts'] == 2
        assert data['away_timeouts'] == 1


class TestLoadGame:
    """Tests for load_game function."""

    def test_load_restores_game_state(self, game, temp_save_file):
        """load_game should restore game state correctly."""
        # Modify and save
        game.state.home_score = 21
        game.state.away_score = 14
        game.state.quarter = 3
        game.state.time_remaining = 8.25
        game.state.ball_position = 45
        game.state.down = 2
        game.state.yards_to_go = 6
        
        save_game(game, filepath=temp_save_file, human_is_home=True, human_is_away=False)
        
        # Load into new engine
        result = load_game(temp_save_file)
        assert result is not None
        
        loaded_game, human_is_away, human_is_home, _ = result
        
        assert loaded_game.state.home_score == 21
        assert loaded_game.state.away_score == 14
        assert loaded_game.state.quarter == 3
        assert loaded_game.state.time_remaining == 8.25
        assert loaded_game.state.ball_position == 45
        assert loaded_game.state.down == 2
        assert loaded_game.state.yards_to_go == 6
        assert human_is_home is True
        assert human_is_away is False

    def test_load_restores_scoring_plays(self, game, temp_save_file):
        """load_game should restore scoring plays with all fields."""
        # Add a scoring play
        game.state.scoring_plays.append(ScoringPlay(
            quarter=1,
            time_remaining=7.5,
            team="Redskins",
            is_home_team=True,
            play_type="TD",
            description="5 yard run",
            points=6
        ))
        game.state.scoring_plays.append(ScoringPlay(
            quarter=2,
            time_remaining=0.5,
            team="49ers",
            is_home_team=False,
            play_type="FG",
            description="42 yard field goal",
            points=3
        ))
        
        save_game(game, filepath=temp_save_file)
        
        result = load_game(temp_save_file)
        loaded_game, _, _, _ = result
        
        assert len(loaded_game.state.scoring_plays) == 2
        
        # Check first scoring play
        sp1 = loaded_game.state.scoring_plays[0]
        assert sp1.quarter == 1
        assert sp1.time_remaining == 7.5
        assert sp1.team == "Redskins"
        assert sp1.is_home_team is True
        assert sp1.play_type == "TD"
        assert sp1.description == "5 yard run"
        assert sp1.points == 6
        
        # Check second scoring play
        sp2 = loaded_game.state.scoring_plays[1]
        assert sp2.quarter == 2
        assert sp2.time_remaining == 0.5
        assert sp2.team == "49ers"
        assert sp2.is_home_team is False
        assert sp2.play_type == "FG"
        assert sp2.points == 3

    def test_load_nonexistent_file_returns_none(self):
        """load_game should return None for nonexistent file."""
        result = load_game("/nonexistent/path/save.json")
        assert result is None

    def test_load_restores_team_stats(self, game, temp_save_file):
        """load_game should restore team statistics."""
        game.state.home_stats.first_downs = 12
        game.state.home_stats.total_yards = 250
        game.state.home_stats.turnovers = 1
        game.state.home_stats.fumbles_lost = 1  # Keep the aggregate and breakdown consistent.
        game.state.away_stats.first_downs = 8
        game.state.away_stats.interceptions_thrown = 2
        
        save_game(game, filepath=temp_save_file)
        
        result = load_game(temp_save_file)
        loaded_game, _, _, _ = result
        
        assert loaded_game.state.home_stats.first_downs == 12
        assert loaded_game.state.home_stats.total_yards == 250
        assert loaded_game.state.home_stats.turnovers == 1
        assert loaded_game.state.away_stats.first_downs == 8
        assert loaded_game.state.away_stats.interceptions_thrown == 2


class TestGetSaveInfo:
    """Tests for get_save_info function."""

    def test_get_save_info_returns_summary(self, game, temp_save_file):
        """get_save_info should return summary without full load."""
        game.state.home_score = 17
        game.state.away_score = 10
        game.state.quarter = 4
        game.state.time_remaining = 2.0
        
        save_game(game, filepath=temp_save_file)
        
        info = get_save_info(temp_save_file)
        
        assert info is not None
        assert info['home_score'] == 17
        assert info['away_score'] == 10
        assert info['quarter'] == 4
        assert info['time_remaining'] == 2.0
        assert 'saved_at' in info

    def test_get_save_info_nonexistent_returns_none(self):
        """get_save_info should return None for nonexistent file."""
        info = get_save_info("/nonexistent/path/save.json")
        assert info is None



def test_kicking_counts_survive_cli_save_and_legacy_stays_unknown(game, temp_save_file):
    game.state.home_stats._offensive_attempt_stats['passing_attempts'] = 3
    game.state.home_stats._offensive_attempt_stats['passing_completions'] = 2
    game.state.home_stats._field_goal_stats['field_goals_attempted'] = 1
    game.state.home_stats._field_goal_stats['field_goals_40_49_attempted'] = 1
    save_game(game, filepath=temp_save_file)
    restored, *_ = load_game(temp_save_file)
    assert restored.state.home_stats._field_goal_stats == game.state.home_stats._field_goal_stats
    assert restored.state.home_stats._offensive_attempt_stats == game.state.home_stats._offensive_attempt_stats
    with open(temp_save_file) as saved:
        data = json.load(saved)
    data.pop('field_goal_stats', None)
    data.pop('offensive_attempt_stats', None)
    with open(temp_save_file, 'w') as saved:
        json.dump(data, saved)
    legacy, *_ = load_game(temp_save_file)
    assert legacy.state.home_stats._field_goal_stats is None
    assert legacy.state.home_stats._offensive_attempt_stats is None


def test_extended_team_stats_cli_roundtrip_and_old_save_unknown(game, temp_save_file):
    expected = {"longest_rush": 27, "third_down_attempts": 3, "third_down_conversions": 1}
    game.state.home_stats._extended_team_stats = expected
    save_game(game, filepath=temp_save_file)
    loaded, *_ = load_game(temp_save_file)
    assert loaded.state.home_stats._extended_team_stats == expected
    with open(temp_save_file) as source: data = json.load(source)
    data.pop("extended_team_stats")
    with open(temp_save_file, "w") as target: json.dump(data, target)
    loaded, *_ = load_game(temp_save_file)
    assert loaded.state.home_stats._extended_team_stats is None


def test_pending_interception_preserves_extended_capture_context_and_commits_once(tmp_path):
    from unittest.mock import patch

    from tests.game_fixtures import make_sample_game
    from tests.test_resume_pending_end_zone_flow import pending_game
    candidate = make_sample_game()
    candidate.state.down = 3
    with patch("tests.test_resume_pending_end_zone_flow.make_sample_game", return_value=candidate):
        game, _ = pending_game()
    context = dict(game._team_stats_context)
    assert context.get("pending") is True
    before = dict(game.state.away_stats._extended_team_stats)
    path = tmp_path / "pending-team-stat-context.json"
    save_game(game, str(path))
    loaded, *_ = load_game(str(path))
    assert loaded._team_stats_context == context
    assert loaded.state.away_stats._extended_team_stats == before
    loaded.apply_end_zone_interception_return_decision(loaded._last_play_outcome, False)
    assert loaded._team_stats_context == {}
    assert loaded.state.away_stats._extended_team_stats["third_down_attempts"] == before["third_down_attempts"] + 1
    with pytest.raises(ValueError):
        loaded.apply_end_zone_interception_return_decision(loaded._last_play_outcome, False)
    assert loaded.state.away_stats._extended_team_stats["third_down_attempts"] == before["third_down_attempts"] + 1


def test_cli_rejects_capture_context_without_resumable_engine_choice(game, temp_save_file):
    save_game(game, temp_save_file)
    with open(temp_save_file) as source: data = json.load(source)
    data["team_stats_context"] = {"home": True, "ball": 50, "down": 1, "first_downs": 0,
                                  "passing_yards": 0, "rushing_yards": 0, "pending": True}
    with open(temp_save_file, "w") as target: json.dump(data, target)
    with pytest.raises(ValueError, match="no resumable pending"):
        load_game(temp_save_file)


@pytest.mark.parametrize("receiving_present", [True, False])
def test_legacy_overtime_save_restores_first_possession_team(
    game, temp_save_file, receiving_present,
):
    """Legacy saves without both-possession tracking still know who received first."""
    game.state.is_overtime = True
    game.state.quarter = 5
    game.state.ot_period = 1
    game.state.is_playoff = True
    game.state.ot_coin_toss_winner_is_home = not receiving_present
    game.state.ot_coin_toss_resolved = True
    game.state.ot_receiving_home = True if receiving_present else None
    game.state.is_home_possession = True
    save_game(game, filepath=temp_save_file)

    with open(temp_save_file) as source:
        data = json.load(source)
    data.pop("ot_first_possession_team_home", None)
    if not receiving_present:
        data.pop("ot_receiving_home", None)
    with open(temp_save_file, "w") as target:
        json.dump(data, target)

    loaded, *_ = load_game(temp_save_file)

    assert loaded.state.ot_first_possession_team_home is True


def test_overtime_decision_state_round_trips(game, temp_save_file):
    """Later-period choice state survives a CLI save/load cycle."""
    game.state.is_overtime = True
    game.state.is_playoff = True
    game.state.ot_period = 3
    game.state.quarter = 7
    game.state.ot_coin_toss_winner_is_home = True
    game.state.ot_initial_coin_toss_winner_is_home = True
    game.state.ot_initial_toss_winner_deferred = True
    game.state.ot_coin_toss_resolved = False
    game.state.ot_decision_type = "choice"
    game.state.ot_choice_team_home = True
    save_game(game, filepath=temp_save_file)

    loaded, *_ = load_game(temp_save_file)

    assert loaded.state.ot_initial_coin_toss_winner_is_home is True
    assert loaded.state.ot_initial_toss_winner_deferred is True
    assert loaded.state.ot_decision_type == "choice"
    assert loaded.state.ot_choice_team_home is True


def test_save_preserves_the_games_overtime_rule_snapshot(game, temp_save_file):
    """A restored save keeps the rules the game started with."""
    game.season_rules.overtime.timeouts_regular = 1
    game.season_rules.overtime.period_length_minutes_playoff = 12.5

    save_game(game, filepath=temp_save_file)
    loaded, *_ = load_game(temp_save_file)

    assert loaded.season_rules.overtime.timeouts_regular == 1
    assert loaded.season_rules.overtime.period_length_minutes_playoff == 12.5


def test_legacy_save_without_rules_snapshot_keeps_pre_295_overtime(game, temp_save_file):
    """Older CLI saves must not silently resume under a new overtime format."""
    game.state.is_overtime = True
    save_game(game, filepath=temp_save_file)
    with open(temp_save_file) as source:
        data = json.load(source)
    data.pop("overtime_rules", None)
    with open(temp_save_file, "w") as target:
        json.dump(data, target)

    loaded, *_ = load_game(temp_save_file)
    rules = loaded.get_overtime_rules()

    assert rules.format == OvertimeFormat.MODIFIED_SUDDEN_DEATH
    assert rules.get_format(True) == OvertimeFormat.MODIFIED_SUDDEN_DEATH
    assert rules.get_period_length_minutes(True) == 10.0
    assert rules.get_timeouts(False) == 3
    assert rules.get_timeouts(True) == 3


def test_save_round_trips_the_games_kickoff_rule_snapshot(game, temp_save_file):
    game.season_rules.kickoff = KickoffConfig(
        kickoff_spot=40,
        dynamic=True,
        direct_end_zone_touchback_spot=32,
        landing_zone_touchback_spot=18,
        onside_eligibility="trailing",
    )

    save_game(game, filepath=temp_save_file)
    loaded, *_ = load_game(temp_save_file)

    assert loaded.season_rules.kickoff == game.season_rules.kickoff


def test_legacy_save_without_kickoff_snapshot_keeps_legacy_kickoffs(game, temp_save_file):
    save_game(game, filepath=temp_save_file)
    with open(temp_save_file) as source:
        data = json.load(source)
    data.pop("kickoff_rules", None)
    with open(temp_save_file, "w") as target:
        json.dump(data, target)

    loaded, *_ = load_game(temp_save_file)

    assert loaded.season_rules.kickoff == KickoffConfig()
