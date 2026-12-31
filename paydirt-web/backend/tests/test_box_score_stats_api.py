"""The web state payload exposes engine-owned box-score statistics."""
import sys
from pathlib import Path

from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from main import app
from routes import games


def _new_game(client: TestClient) -> str:
    response = client.post(
        "/api/game/new", json={"player_team": "Ironclads", "season": "2026"}
    )
    assert response.status_code == 200
    return response.json()["game_id"]


def test_state_api_exposes_full_box_score_for_both_teams() -> None:
    client = TestClient(app)
    game_id = _new_game(client)
    try:
        state = games[game_id]["engine"].state
        state.home_stats.first_downs = 18
        state.home_stats.total_yards = 342
        state.home_stats.rushing_yards = 131
        state.home_stats.passing_yards = 229
        state.home_stats.sacks = 3
        state.home_stats.sack_yards = 17
        state.home_stats.penalties = 4
        state.home_stats.penalty_yards = 35
        state.home_stats.turnovers = 1
        state.home_stats.interceptions_thrown = 1
        state.home_stats.fumbles_lost = 0
        state.away_stats.first_downs = 15
        state.away_stats.total_yards = 280
        state.away_stats.rushing_yards = 90
        state.away_stats.passing_yards = 210
        state.away_stats.sacks = 1
        state.away_stats.sack_yards = 8
        state.away_stats.penalties = 2
        state.away_stats.penalty_yards = 10
        state.away_stats.turnovers = 2
        state.away_stats.interceptions_thrown = 1
        state.away_stats.fumbles_lost = 1

        response = client.get(f"/api/game/state/{game_id}")
        assert response.status_code == 200
        payload = response.json()
        expected_home = {
            "first_downs": 18,
            "total_yards": 342,
            "rushing_yards": 131,
            "passing_yards": 229,
            "net_passing_yards": 212,
            "turnovers": 1,
            "interceptions_thrown": 1,
            "fumbles_lost": 0,
            "penalties": 4,
            "penalty_yards": 35,
            "sacks": 3,
            "sack_yards": 17,
        }
        for key, value in expected_home.items():
            assert payload["home_stats"][key] == value
        assert payload["away_stats"]["first_downs"] == 15
        assert payload["away_stats"]["total_yards"] == 280
        assert payload["away_stats"]["net_passing_yards"] == 202
    finally:
        client.delete(f"/api/game/{game_id}")


def test_state_api_marks_incomplete_legacy_turnover_breakdown_unknown() -> None:
    client = TestClient(app)
    game_id = _new_game(client)
    try:
        stats = games[game_id]["engine"].state.home_stats
        stats.turnovers = 2
        stats.interceptions_thrown = 2
        stats.fumbles_lost = 0
        stats._turnover_breakdown_complete = False

        response = client.get(f"/api/game/state/{game_id}")
        assert response.status_code == 200
        payload = response.json()
        assert payload["home_stats"]["turnovers"] == 2
        assert payload["home_stats"]["interceptions_thrown"] is None
        assert payload["home_stats"]["fumbles_lost"] is None
        assert payload["away_stats"]["interceptions_thrown"] == 0
        assert payload["away_stats"]["fumbles_lost"] == 0
    finally:
        client.delete(f"/api/game/{game_id}")


def test_state_api_returns_null_stats_when_engine_has_none() -> None:
    client = TestClient(app)
    game_id = _new_game(client)
    try:
        engine = games[game_id]["engine"]
        engine.state.home_stats = None
        engine.state.away_stats = None

        response = client.get(f"/api/game/state/{game_id}")
        assert response.status_code == 200
        payload = response.json()
        assert payload["home_stats"] is None
        assert payload["away_stats"] is None
    finally:
        client.delete(f"/api/game/{game_id}")


def _replay_payload(home_stats: dict | None = None, away_stats: dict | None = None) -> dict:
    game_state = {
        "season": "2026",
        "home_team": {"id": "Ironclads", "name": "Harbor Bay Ironclads", "short_name": "HBI"},
        "away_team": {"id": "Thunderhawks", "name": "Metro City Thunderhawks", "short_name": "MCT"},
        "home_score": 21,
        "away_score": 17,
        "quarter": 4,
        "time_remaining": 0,
        "possession": "home",
        "ball_position": 50,
        "down": 1,
        "yards_to_go": 10,
        "home_timeouts": 3,
        "away_timeouts": 3,
        "player_offense": True,
        "human_team_id": "Ironclads",
        "cpu_team_id": "Thunderhawks",
    }
    if home_stats is not None:
        game_state["home_stats"] = home_stats
    if away_stats is not None:
        game_state["away_stats"] = away_stats
    return {"replay_data": {"season": "2026", "game_state": game_state, "play_history": []}}


def test_load_replay_restores_team_box_score_stats() -> None:
    client = TestClient(app)
    home_stats = {
        "first_downs": 18,
        "total_yards": 342,
        "rushing_yards": 131,
        "passing_yards": 229,
        "net_passing_yards": 212,
        "turnovers": 1,
        "penalties": 4,
        "penalty_yards": 35,
        "sacks": 3,
        "sack_yards": 17,
        "interceptions_thrown": 1,
        "fumbles_lost": 0,
    }
    away_stats = {
        "first_downs": 12,
        "total_yards": 280,
        "rushing_yards": 90,
        "passing_yards": 210,
        "net_passing_yards": 202,
        "turnovers": 2,
        "penalties": 2,
        "penalty_yards": 10,
        "sacks": 1,
        "sack_yards": 8,
        "interceptions_thrown": 1,
        "fumbles_lost": 1,
    }
    response = client.post("/api/game/load-replay", json=_replay_payload(home_stats, away_stats))
    assert response.status_code == 200
    payload = response.json()
    game_id = payload["game_id"]
    try:
        assert payload["game_state"]["home_stats"]["first_downs"] == 18
        assert payload["game_state"]["home_stats"]["net_passing_yards"] == 212
        assert payload["game_state"]["home_stats"]["sacks"] == 3
        assert payload["game_state"]["home_stats"]["penalty_yards"] == 35
        assert payload["game_state"]["away_stats"]["net_passing_yards"] == 202
    finally:
        client.delete(f"/api/game/{game_id}")


def test_load_replay_without_complete_stats_reports_box_score_unavailable() -> None:
    client = TestClient(app)
    partial_legacy = {"total_yards": 342, "rushing_yards": 131, "turnovers": 1, "penalties": 4}
    response = client.post("/api/game/load-replay", json=_replay_payload(partial_legacy, None))
    assert response.status_code == 200
    payload = response.json()
    game_id = payload["game_id"]
    try:
        assert payload["game_state"]["home_stats"] is None
        assert payload["game_state"]["away_stats"] is None
        state = client.get(f"/api/game/state/{game_id}").json()
        assert state["home_stats"] is None
        assert state["away_stats"] is None
        engine_stats = games[game_id]["engine"].state.home_stats
        assert engine_stats is not None
        assert engine_stats.total_yards == 0
    finally:
        client.delete(f"/api/game/{game_id}")


def test_load_replay_preserves_incomplete_turnover_breakdown() -> None:
    client = TestClient(app)
    stats = {
        "first_downs": 9,
        "total_yards": 140,
        "rushing_yards": 60,
        "passing_yards": 80,
        "net_passing_yards": 70,
        "turnovers": 2,
        "penalties": 1,
        "penalty_yards": 5,
        "sacks": 1,
        "sack_yards": 10,
        "interceptions_thrown": None,
        "fumbles_lost": None,
    }
    response = client.post("/api/game/load-replay", json=_replay_payload(stats, stats))
    assert response.status_code == 200
    payload = response.json()
    game_id = payload["game_id"]
    try:
        home = payload["game_state"]["home_stats"]
        assert home["turnovers"] == 2
        assert home["interceptions_thrown"] is None
        assert home["fumbles_lost"] is None
        assert home["net_passing_yards"] == 70
        restored = games[game_id]["engine"].state.home_stats
        assert restored.sacks == 1
        assert restored._turnover_breakdown_complete is False
    finally:
        client.delete(f"/api/game/{game_id}")


def test_load_replay_rejects_malformed_stats_as_unavailable() -> None:
    client = TestClient(app)
    complete_but_invalid_type = {
        "first_downs": "18",
        "total_yards": 342,
        "rushing_yards": 131,
        "passing_yards": 229,
        "turnovers": 1,
        "penalties": 4,
        "penalty_yards": 35,
        "sacks": 3,
        "sack_yards": 17,
        "interceptions_thrown": 1,
        "fumbles_lost": 0,
    }
    for bad_stats in (
        "not-a-dict",
        {"first_downs": -1},
        complete_but_invalid_type,
    ):
        response = client.post("/api/game/load-replay", json=_replay_payload(bad_stats, None))
        assert response.status_code == 200
        payload = response.json()
        game_id = payload["game_id"]
        try:
            assert payload["game_state"]["home_stats"] is None
            assert payload["game_state"]["away_stats"] is None
        finally:
            client.delete(f"/api/game/{game_id}")



def _complete_stats(**overrides: int | None) -> dict:
    stats = {
        "first_downs": 18,
        "total_yards": 342,
        "rushing_yards": 131,
        "passing_yards": 229,
        "net_passing_yards": 212,
        "turnovers": 1,
        "penalties": 4,
        "penalty_yards": 35,
        "sacks": 3,
        "sack_yards": 17,
        "interceptions_thrown": 1,
        "fumbles_lost": 0,
    }
    stats.update(overrides)
    return stats


def test_load_replay_keeps_engine_advanced_stat_counters_active() -> None:
    client = TestClient(app)
    response = client.post("/api/game/load-replay", json=_replay_payload(None, None))
    assert response.status_code == 200
    game_id = response.json()["game_id"]
    try:
        state = games[game_id]["engine"].state
        for stats in (state.home_stats, state.away_stats):
            assert stats._extended_team_stats is not None
            assert stats._field_goal_stats is not None
            assert stats._offensive_attempt_stats is not None
    finally:
        client.delete(f"/api/game/{game_id}")


def test_checkpoint_round_trips_box_score_stats() -> None:
    client = TestClient(app)
    game_id = _new_game(client)
    restored_id = None
    try:
        state = games[game_id]["engine"].state
        for key, value in _complete_stats().items():
            if key != "net_passing_yards":
                setattr(state.home_stats, key, value)
        state.home_stats._box_score_recorded = True
        state.away_stats.first_downs = 12
        state.away_stats._box_score_recorded = True
        saved = client.post(f"/api/game/checkpoint/{game_id}")
        assert saved.status_code == 200, saved.text
        restored = client.post(
            "/api/game/restore", json={"checkpoint": saved.json()["checkpoint"]}
        )
        assert restored.status_code == 200, restored.text
        restored_id = restored.json()["game_id"]
        payload = restored.json()
        assert payload["game_state"]["home_stats"]["first_downs"] == 18
        assert payload["game_state"]["home_stats"]["net_passing_yards"] == 212
        assert payload["game_state"]["away_stats"]["first_downs"] == 12
    finally:
        for game in (game_id, restored_id):
            if game:
                client.delete(f"/api/game/{game}")


def test_checkpoint_preserves_unavailable_box_score_flag() -> None:
    client = TestClient(app)
    game_id = _new_game(client)
    restored_id = None
    try:
        state = games[game_id]["engine"].state
        state.home_stats._box_score_recorded = False
        state.away_stats._box_score_recorded = False
        saved = client.post(f"/api/game/checkpoint/{game_id}")
        assert saved.status_code == 200, saved.text
        restored = client.post(
            "/api/game/restore", json={"checkpoint": saved.json()["checkpoint"]}
        )
        assert restored.status_code == 200, restored.text
        restored_id = restored.json()["game_id"]
        assert restored.json()["game_state"]["home_stats"] is None
        assert restored.json()["game_state"]["away_stats"] is None
    finally:
        for game in (game_id, restored_id):
            if game:
                client.delete(f"/api/game/{game}")
