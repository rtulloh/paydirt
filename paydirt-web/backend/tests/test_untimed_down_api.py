"""Pending untimed downs are engine state exposed to the browser game."""

import sys
from pathlib import Path

from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).parent.parent))

from main import app
from routes import games


def test_game_state_reports_pending_untimed_down() -> None:
    with TestClient(app) as client:
        created = client.post("/api/game/new", json={
            "player_team": "Ironclads", "season": "2026", "play_as_home": True,
        })
        assert created.status_code == 200, created.text
        payload = created.json()
        game_id = payload["game_id"]
        try:
            assert payload["game_state"]["untimed_down_pending"] is False
            engine = games[game_id]["engine"]
            engine.state.quarter = 2
            engine.state.time_remaining = 0.0
            engine.state.untimed_down_pending = True

            state = client.get(f"/api/game/state/{game_id}")
            assert state.status_code == 200, state.text
            assert state.json()["untimed_down_pending"] is True

            engine.state.untimed_down_pending = False
            cleared = client.get(f"/api/game/state/{game_id}")
            assert cleared.status_code == 200, cleared.text
            assert cleared.json()["untimed_down_pending"] is False
        finally:
            client.delete(f"/api/game/{game_id}")
