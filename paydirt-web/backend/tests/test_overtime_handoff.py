"""A tied regulation clock must hand the web game to overtime automatically."""

import sys
from pathlib import Path
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).parent.parent))

from main import app
from routes import games


@pytest.mark.parametrize("human_is_home", [True, False])
def test_final_regulation_play_starts_overtime_kickoff(human_is_home: bool) -> None:
    """At 0:00 in a tied fourth quarter the response is already in OT."""
    with TestClient(app) as client:
        created = client.post("/api/game/new", json={
            "player_team": "Ironclads", "season": "2026", "play_as_home": human_is_home,
        })
        game_id = created.json()["game_id"]
        game = games[game_id]
        engine = game["engine"]
        try:
            game["is_kickoff"] = False
            game["human_plays_offense"] = True
            game["human_is_home"] = human_is_home
            engine.state.is_home_possession = human_is_home
            engine.state.quarter, engine.state.time_remaining = 4, 6 / 60
            engine.state.two_minute_warning_called = True
            engine.state.home_score = engine.state.away_score = 16
            engine.state.ball_position = 47
            engine.state.down, engine.state.yards_to_go = 3, 2
            engine.state.possession_team.offense.line_plunge[26] = "8"
            engine.state.defense_team.defense.modifiers = {}

            with (patch("paydirt.play_resolver.roll_chart_dice", return_value=(26, "Roll26")),
                  patch("paydirt.game_engine.random.uniform", return_value=30)):
                executed = client.post("/api/game/execute", json={
                    "game_id": game_id, "player_play": "1", "cpu_play": "A",
                })

            assert executed.status_code == 200, executed.text
            state = executed.json()["game_state"]
            assert state["is_overtime"] is True
            assert state["quarter"] == 5
            assert state["time_remaining"] == 600
            assert state["is_kickoff"] is True
            assert state["game_over"] is False
            assert engine.state.home_score == engine.state.away_score == 16
        finally:
            client.delete(f"/api/game/{game_id}")


def test_restored_expired_tie_opens_overtime() -> None:
    """A game saved at tied Q4 0:00 resumes at the overtime kickoff."""
    with TestClient(app) as client:
        created = client.post("/api/game/new", json={
            "player_team": "Ironclads", "season": "2026", "play_as_home": True,
        })
        game_id = created.json()["game_id"]
        game = games[game_id]
        engine = game["engine"]
        try:
            engine.state.quarter, engine.state.time_remaining = 4, 0
            engine.state.home_score = engine.state.away_score = 16
            engine.state.game_over = False
            game["is_kickoff"] = False
            checkpoint = client.post(f"/api/game/checkpoint/{game_id}").json()["checkpoint"]
            restored = client.post("/api/game/restore", json={"checkpoint": checkpoint})

            assert restored.status_code == 200, restored.text
            state = restored.json()["game_state"]
            assert state["is_overtime"] is True
            assert state["quarter"] == 5
            assert state["is_kickoff"] is True
            assert state["game_over"] is False
            client.delete(f"/api/game/{restored.json()['game_id']}")
        finally:
            client.delete(f"/api/game/{game_id}")
