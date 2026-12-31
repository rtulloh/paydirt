"""The engine-owned two-minute warning is exposed to the browser game."""

import sys
from pathlib import Path

from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).parent.parent))

from main import app
from routes import games


def test_game_state_reports_two_minute_warning_across_both_halves() -> None:
    with TestClient(app) as client:
        created = client.post("/api/game/new", json={
            "player_team": "Ironclads", "season": "2026", "play_as_home": True,
        })
        assert created.status_code == 200, created.text
        payload = created.json()
        game_id = payload["game_id"]
        try:
            assert payload["game_state"]["two_minute_warning_called"] is False
            engine = games[game_id]["engine"]
            engine.state.quarter = 2
            engine.state.time_remaining = 2.5
            engine.state.two_minute_warning_called = False

            assert engine._use_time(40) is True

            first_half = client.get(f"/api/game/state/{game_id}")
            assert first_half.status_code == 200, first_half.text
            assert first_half.json()["two_minute_warning_called"] is True
            assert first_half.json()["time_remaining"] == 120

            engine.state.quarter = 3
            engine.state.time_remaining = 15.0
            engine.state.reset_timeouts_for_half()
            reset = client.get(f"/api/game/state/{game_id}")
            assert reset.status_code == 200, reset.text
            assert reset.json()["two_minute_warning_called"] is False

            engine.state.quarter = 4
            engine.state.time_remaining = 2.5
            assert engine._use_time(40) is True

            second_half = client.get(f"/api/game/state/{game_id}")
            assert second_half.status_code == 200, second_half.text
            assert second_half.json()["two_minute_warning_called"] is True
        finally:
            client.delete(f"/api/game/{game_id}")
