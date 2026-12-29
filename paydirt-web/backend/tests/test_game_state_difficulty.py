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
