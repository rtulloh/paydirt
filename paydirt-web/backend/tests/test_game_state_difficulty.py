"""Embedded web game-state payloads report the actual game difficulty."""
from __future__ import annotations

import random
import sys
from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import routes
from main import app

from paydirt.play_resolver import DefenseType, PlayType


@pytest.fixture
def client() -> Iterator[TestClient]:
    existing = set(routes.games)
    rng = random.getstate()
    random.seed(8306)
    try:
        with TestClient(app) as value:
            yield value
    finally:
        for game_id in set(routes.games) - existing:
            routes.games.pop(game_id, None)
        random.setstate(rng)


_DIFFICULTY_AI = {
    "easy": (0.3, "easy", False, False),
    "medium": (0.5, "medium", False, True),
    "hard": (0.6, "hard", True, False),
}


def _assert_ai_matches_difficulty(game: dict, difficulty: str) -> None:
    aggression, precision, use_analysis, use_team_strength = _DIFFICULTY_AI[difficulty]
    ai = game["ai"]
    assert game["difficulty"] == difficulty
    assert ai.aggression == aggression
    assert ai.precision.name == precision
    assert ai.use_analysis is use_analysis
    assert ai.use_team_strength is use_team_strength
    assert (ai.opponent_model is not None) is use_analysis
    assert (ai.team_analyzer is not None) is use_analysis
    assert ai.ai_behavior == game["engine"].season_rules.ai_behavior


def _start_game(client: TestClient, difficulty: str) -> dict:
    response = client.post(
        "/api/game/new",
        json={
            "season": "2026",
            "player_team": "Ironclads",
            "opponent_team": "Thunderhawks",
            "difficulty": difficulty,
        },
    )
    assert response.status_code == 200, response.text
    return response.json()


@pytest.mark.parametrize("difficulty", ["easy", "medium", "hard"])
def test_new_game_and_state_report_difficulty(client: TestClient, difficulty: str) -> None:
    created = _start_game(client, difficulty)
    game_id = created["game_id"]

    assert created["game_state"]["difficulty"] == difficulty

    state = client.get(f"/api/game/state/{game_id}")
    assert state.status_code == 200, state.text
    assert state.json()["difficulty"] == difficulty


@pytest.mark.parametrize("difficulty", ["easy", "medium", "hard"])
def test_execute_and_restore_keep_difficulty(
    client: TestClient, difficulty: str,
) -> None:
    created = _start_game(client, difficulty)
    game_id = created["game_id"]
    player_play = "1" if created["game_state"]["player_offense"] else "A"

    executed = client.post(
        "/api/game/execute",
        json={"game_id": game_id, "player_play": player_play},
    )
    assert executed.status_code == 200, executed.text
    assert executed.json()["game_state"]["difficulty"] == difficulty

    checkpoint = client.post(f"/api/game/checkpoint/{game_id}")
    assert checkpoint.status_code == 200, checkpoint.text
    restored = client.post(
        "/api/game/restore",
        json={"checkpoint": checkpoint.json()["checkpoint"]},
    )
    assert restored.status_code == 200, restored.text
    assert restored.json()["game_state"]["difficulty"] == difficulty


@pytest.mark.parametrize("difficulty", ["easy", "medium", "hard"])
def test_selected_difficulty_configures_cpu_ai(
    client: TestClient, difficulty: str,
) -> None:
    created = _start_game(client, difficulty)
    _assert_ai_matches_difficulty(routes.games[created["game_id"]], difficulty)


@pytest.mark.parametrize("difficulty", ["easy", "medium", "hard"])
def test_checkpoint_restore_keeps_ai_difficulty(
    client: TestClient, difficulty: str,
) -> None:
    created = _start_game(client, difficulty)
    game_id = created["game_id"]
    checkpoint = client.post(f"/api/game/checkpoint/{game_id}")
    assert checkpoint.status_code == 200, checkpoint.text
    routes.games.pop(game_id, None)

    restored = client.post(
        "/api/game/restore",
        json={"checkpoint": checkpoint.json()["checkpoint"]},
    )
    assert restored.status_code == 200, restored.text
    data = restored.json()
    assert data["difficulty"] == difficulty
    assert data["game_state"]["difficulty"] == difficulty
    _assert_ai_matches_difficulty(routes.games[data["game_id"]], difficulty)


@pytest.mark.parametrize("difficulty", ["easy", "medium", "hard"])
def test_cpu_play_endpoint_uses_selected_difficulty_ai(
    client: TestClient, monkeypatch: pytest.MonkeyPatch, difficulty: str,
) -> None:
    created = _start_game(client, difficulty)
    game = routes.games[created["game_id"]]
    _assert_ai_matches_difficulty(game, difficulty)
    engine = game["engine"]
    engine.state.ball_position = 40
    engine.state.down, engine.state.yards_to_go = 1, 10
    game["is_kickoff"] = False

    defense_calls: list[str] = []
    monkeypatch.setattr(
        game["ai"], "select_defense",
        lambda _engine: defense_calls.append("defense") or DefenseType.BLITZ,
    )
    engine.state.is_home_possession = game["human_is_home"]
    response = client.post("/api/game/cpu-play", json={"game_id": created["game_id"]})
    assert response.status_code == 200, response.text
    assert response.json()["cpu_play"] == "F"
    assert defense_calls == ["defense"]

    offense_calls: list[str] = []
    game.pop("cpu_offense_plan", None)
    monkeypatch.setattr(
        game["ai"], "select_offense_with_clock_management",
        lambda _engine: offense_calls.append("offense")
        or (PlayType.MEDIUM_PASS, False, False),
    )
    engine.state.is_home_possession = not game["human_is_home"]
    response = client.post("/api/game/cpu-play", json={"game_id": created["game_id"]})
    assert response.status_code == 200, response.text
    assert response.json()["cpu_play"] == "7"
    assert offense_calls == ["offense"]
