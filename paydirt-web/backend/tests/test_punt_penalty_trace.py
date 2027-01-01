"""Punt penalty decisions retain the compact punt trace when the result survives."""

import sys
from pathlib import Path
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).parent.parent))

from main import app
from routes import games

from paydirt.play_resolver import PlayType


def _new_game(client: TestClient, kicking_is_home: bool) -> tuple[str, dict]:
    response = client.post("/api/game/new", json={
        "player_team": "Ironclads", "season": "2026", "play_as_home": not kicking_is_home,
    })
    assert response.status_code == 200
    game_id = response.json()["game_id"]
    game = games[game_id]
    game["is_kickoff"] = False
    game["human_plays_offense"] = False
    game["human_is_home"] = not kicking_is_home
    engine = game["engine"]
    engine.state.is_home_possession = kicking_is_home
    engine.state.ball_position = 24
    engine.state.down = 4
    engine.state.yards_to_go = 1
    return game_id, game


def _pending_punt(game: dict, punt_cells: dict[int, str], return_cells: dict[int, str], rolls: list[int]) -> None:
    engine = game["engine"]
    engine.state.possession_team.special_teams.punt.update(punt_cells)
    engine.state.defense_team.special_teams.punt_return.update(return_cells)
    with (patch("paydirt.game_engine.roll_chart_dice",
                side_effect=[(number, "roll") for number in rolls]),
          patch("paydirt.game_engine.random.uniform", return_value=8)):
        pending = engine.run_play(PlayType.PUNT, None)
    assert pending.pending_penalty_decision
    engine._last_play_outcome = pending


@pytest.mark.parametrize("kicking_is_home", [True, False])
def test_keep_result_return_chain_api_retains_punt_trace(kicking_is_home: bool) -> None:
    with TestClient(app) as client:
        game_id, game = _new_game(client, kicking_is_home)
        try:
            _pending_punt(game, {14: "OFF 10", 10: "34"}, {10: "2"}, [14, 10, 10])
            response = client.post("/api/game/penalty-decision", json={
                "game_id": game_id, "accept_penalty": True, "penalty_index": 1,
            })
            assert response.status_code == 200, response.text
            body = response.json()
            expected = '(P:10→34 | Ret:10→"2")'
            assert body["result"]["trace"] == expected
            assert "(P:" not in body["result"]["narrative"]
            assert "keeps result + 10 yards" in body["result"]["narrative"]
            assert body["dice_roll_offense"] == 10
            entry = body["game_state"]["play_history"][0]
            assert entry["trace"] == expected
            assert entry["narrative"] == body["result"]["narrative"]
            assert game["engine"].state.ball_position == 54
        finally:
            client.delete(f"/api/game/{game_id}")


@pytest.mark.parametrize("kicking_is_home", [True, False])
def test_keep_result_no_return_api_retains_roll_trace(kicking_is_home: bool) -> None:
    with TestClient(app) as client:
        game_id, game = _new_game(client, kicking_is_home)
        try:
            _pending_punt(game, {14: "OFF 10", 10: "34†"}, {}, [14, 10])
            response = client.post("/api/game/penalty-decision", json={
                "game_id": game_id, "accept_penalty": True, "penalty_index": 1,
            })
            assert response.status_code == 200, response.text
            body = response.json()
            expected = '(Roll: 10 → "34†")'
            assert body["result"]["trace"] == expected
            assert "(Roll:" not in body["result"]["narrative"]
            assert body["dice_roll_offense"] == 10
            entry = body["game_state"]["play_history"][0]
            assert entry["trace"] == expected
            assert entry["narrative"] == body["result"]["narrative"]
            assert game["engine"].state.ball_position == 52
        finally:
            client.delete(f"/api/game/{game_id}")


@pytest.mark.parametrize("kicking_is_home", [True, False])
def test_declined_return_chain_api_uses_retained_reroll(kicking_is_home: bool) -> None:
    with TestClient(app) as client:
        game_id, game = _new_game(client, kicking_is_home)
        try:
            _pending_punt(game, {14: "OFF 10", 10: "34"}, {10: "2"}, [14, 10, 10])
            response = client.post("/api/game/penalty-decision", json={
                "game_id": game_id, "accept_penalty": False, "penalty_index": 0,
            })
            assert response.status_code == 200, response.text
            body = response.json()
            expected = '(P:10→34 | Ret:10→"2")'
            assert body["result"]["trace"] == expected
            assert body["dice_roll_offense"] == 10
            entry = body["game_state"]["play_history"][0]
            assert entry["trace"] == expected
        finally:
            client.delete(f"/api/game/{game_id}")


@pytest.mark.parametrize("kicking_is_home", [True, False])
def test_replayed_punt_penalty_api_keeps_trace_suppressed(kicking_is_home: bool) -> None:
    with TestClient(app) as client:
        game_id, game = _new_game(client, kicking_is_home)
        try:
            _pending_punt(game, {14: "OFF 10", 10: "34"}, {10: "2"}, [14, 10, 10])
            response = client.post("/api/game/penalty-decision", json={
                "game_id": game_id, "accept_penalty": True, "penalty_index": 0,
            })
            assert response.status_code == 200, response.text
            body = response.json()
            assert body["result"]["trace"] is None
            assert body["dice_roll_offense"] == 0
            assert "punt result cancelled" in body["result"]["description"]
            entry = body["game_state"]["play_history"][0]
            assert entry["trace"] is None
        finally:
            client.delete(f"/api/game/{game_id}")


@pytest.mark.parametrize("kicking_is_home", [True, False])
def test_retained_return_chart_penalty_execute_keeps_trace(kicking_is_home: bool) -> None:
    with TestClient(app) as client:
        response = client.post("/api/game/new", json={
            "player_team": "Ironclads", "season": "2026", "play_as_home": kicking_is_home,
        })
        assert response.status_code == 200
        game_id = response.json()["game_id"]
        try:
            game = games[game_id]
            game["is_kickoff"] = False
            game["human_plays_offense"] = True
            engine = game["engine"]
            engine.state.is_home_possession = kicking_is_home
            engine.state.ball_position, engine.state.down, engine.state.yards_to_go = 19, 4, 25
            engine.state.quarter, engine.state.time_remaining = 2, 10
            engine.state.possession_team.special_teams.punt[10] = "49"
            engine.state.defense_team.special_teams.punt_return.update({12: "OFF 10", 13: "10"})
            with (patch("paydirt.game_engine.roll_chart_dice",
                        side_effect=[(number, "roll") for number in [10, 12, 13]]),
                  patch("paydirt.game_engine.random.uniform", return_value=8)):
                response = client.post("/api/game/execute", json={
                    "game_id": game_id, "player_play": "P", "cpu_play": "A",
                })
            assert response.status_code == 200, response.text
            body = response.json()
            expected = '(P:10→49 | Ret:12→"OFF 10" | Ret reroll:13→"10")'
            assert body["result"]["trace"] == expected
            assert "(P:" not in body["result"]["narrative"]
            entry = body["game_state"]["play_history"][0]
            assert entry["trace"] == expected
            assert entry["narrative"] == body["result"]["narrative"]
        finally:
            client.delete(f"/api/game/{game_id}")
