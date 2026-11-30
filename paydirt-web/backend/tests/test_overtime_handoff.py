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
            assert state["is_kickoff"] is False
            assert state["ot_coin_toss_pending"] is True
            assert state["game_over"] is False
            assert engine.state.home_score == engine.state.away_score == 16
        finally:
            client.delete(f"/api/game/{game_id}")


@pytest.mark.parametrize("human_is_home", [True, False])
def test_overtime_handoff_defers_the_coin_toss(human_is_home: bool) -> None:
    """Overtime opens on a real coin toss, not an unannounced random flip."""
    with TestClient(app) as client:
        created = client.post("/api/game/new", json={
            "player_team": "Ironclads", "season": "2026", "play_as_home": human_is_home,
        })
        game_id = created.json()["game_id"]
        game = games[game_id]
        engine = game["engine"]
        try:
            engine.state.quarter, engine.state.time_remaining = 4, 0
            engine.state.home_score = engine.state.away_score = 16
            engine.state.game_over = False
            game["is_kickoff"] = False
            engine.start_overtime(defer_coin_toss=True)

            state = client.get(f"/api/game/state/{game_id}").json()
            assert state["is_overtime"] is True
            assert state["ot_coin_toss_pending"] is True
            assert state["ot_coin_toss_winner"] is None
            assert state["ot_rules"]["format"] == "modified_sudden_death"
            assert state["ot_rules"]["period_length_minutes"] == 10
            assert state["ot_rules"]["coin_toss_winner_receives"] is True
        finally:
            client.delete(f"/api/game/{game_id}")


def test_overtime_coin_toss_awards_the_receiving_side() -> None:
    """Calling heads and winning gives the human the choice of receive or kick."""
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
            engine.start_overtime(defer_coin_toss=True)

            tossed = client.post("/api/game/overtime/coin-toss", json={
                "game_id": game_id, "call": "heads", "coin_result": "heads",
            })
            assert tossed.status_code == 200, tossed.text
            body = tossed.json()
            assert body["coin_result"] == "heads"
            assert body["player_won_toss"] is True
            assert body["choice_required"] is True
            assert body["game_state"]["ot_coin_toss_pending"] is True

            chosen = client.post("/api/game/overtime/coin-toss", json={
                "game_id": game_id, "choice": "receive",
            })
            assert chosen.status_code == 200, chosen.text
            chosen_state = chosen.json()["game_state"]
            assert chosen_state["ot_coin_toss_pending"] is False
            assert chosen_state["is_kickoff"] is True
            # The toss is visible in the play log, labelled with the OT period.
            toss_entries = [h for h in chosen_state["play_history"] if h["action"] == "coin-toss"]
            assert len(toss_entries) == 1
            assert toss_entries[0]["quarter"] == 5
            assert "coin toss" in toss_entries[0]["description"].lower()
            # The human (home) received, so the away team has the ball to kick.
            assert chosen_state["possession"] == "away"
            assert engine.state.ot_coin_toss_resolved is True
        finally:
            client.delete(f"/api/game/{game_id}")


def test_overtime_coin_toss_cpu_wins_and_receives() -> None:
    """A lost toss lets the CPU receive without waiting for a human choice."""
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
            engine.start_overtime(defer_coin_toss=True)

            tossed = client.post("/api/game/overtime/coin-toss", json={
                "game_id": game_id, "call": "heads", "coin_result": "tails",
            })
            assert tossed.status_code == 200, tossed.text
            body = tossed.json()
            assert body["player_won_toss"] is False
            assert body["choice_required"] is False
            # The CPU won and receives; home (the human) kicks.
            assert body["game_state"]["ot_coin_toss_pending"] is False
            assert body["game_state"]["possession"] == "home"
            assert body["game_state"]["is_kickoff"] is True
        finally:
            client.delete(f"/api/game/{game_id}")


def test_overtime_coin_toss_rejects_a_second_call() -> None:
    """A resolved toss cannot be called again."""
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
            engine.start_overtime(defer_coin_toss=True)
            client.post("/api/game/overtime/coin-toss", json={
                "game_id": game_id, "call": "heads", "coin_result": "heads",
            })
            client.post("/api/game/overtime/coin-toss", json={
                "game_id": game_id, "choice": "receive",
            })

            again = client.post("/api/game/overtime/coin-toss", json={
                "game_id": game_id, "call": "heads", "coin_result": "heads",
            })
            assert again.status_code == 400
            assert "already" in again.json()["detail"].lower()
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
            assert state["is_kickoff"] is False
            assert state["ot_coin_toss_pending"] is True
            assert state["game_over"] is False
            client.delete(f"/api/game/{restored.json()['game_id']}")
        finally:
            client.delete(f"/api/game/{game_id}")


def test_second_overtime_period_checkpoint_restores_its_log() -> None:
    """A later OT period must survive save/restore with its history intact."""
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
            engine.start_overtime(coin_toss_winner_is_home=True)
            engine.state.is_playoff = True
            engine._use_time(15 * 60)
            assert engine.state.ot_period == 2
            assert engine.state.quarter == 6
            game["play_history"] = [{
                "action": "execute", "quarter": 6, "timeRemaining": 840,
                "description": "Second overtime play",
            }]

            checkpoint = client.post(f"/api/game/checkpoint/{game_id}").json()["checkpoint"]
            restored = client.post("/api/game/restore", json={"checkpoint": checkpoint})
            assert restored.status_code == 200, restored.text
            body = restored.json()
            assert body["game_state"]["quarter"] == 6
            assert body["game_state"]["ot_period"] == 2
            assert [entry["quarter"] for entry in body["play_history"]] == [6]
            client.delete(f"/api/game/{body['game_id']}")
        finally:
            client.delete(f"/api/game/{game_id}")


def test_overtime_start_history_is_labelled_in_overtime() -> None:
    """The opening overtime entry belongs to OT1, not the expired fourth quarter."""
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
            started = client.post("/api/game/overtime/start", json={"game_id": game_id})
            assert started.status_code == 200, started.text
            history = started.json()["game_state"]["play_history"]
            assert len(history) == 1
            assert history[0]["action"] == "overtime/start"
            assert history[0]["quarter"] == 5
            assert history[0]["timeRemaining"] == 600
        finally:
            client.delete(f"/api/game/{game_id}")
