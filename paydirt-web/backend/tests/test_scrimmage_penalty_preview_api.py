"""API forwards the engine's penalty previews and applies the selected choice."""

from copy import deepcopy
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient
from main import app
from routes import games

from paydirt.play_resolver import PenaltyChoice, PenaltyOption, PlayResult, ResultType


@pytest.mark.parametrize("human_home", [True, False])
@pytest.mark.parametrize("accept_penalty", [True, False])
def test_incomplete_preview_and_decision_match(human_home: bool, accept_penalty: bool) -> None:
    with TestClient(app) as client:
        response = client.post("/api/game/new", json={
            "player_team": "Ironclads", "opponent_team": "Thunderhawks",
            "season": "2026", "play_as_home": human_home,
        })
        assert response.status_code == 200
        game_id = response.json()["game_id"]
        try:
            record = games[game_id]
            record["is_kickoff"] = False
            state = record["engine"].state
            state.is_home_possession = not human_home
            state.quarter, state.time_remaining = 3, 10
            state.ball_position, state.down, state.yards_to_go = 77, 3, 9
            before = deepcopy(state)
            choice = PenaltyChoice(
                PlayResult(ResultType.INCOMPLETE, description="Incomplete pass"),
                [PenaltyOption("OFF", "OFF 5", 5, "Offensive penalty, 5 yards")],
                offended_team="defense",
            )
            with patch("paydirt.game_engine.resolve_play_with_penalties", return_value=choice):
                response = client.post("/api/game/execute", json={"game_id": game_id, "player_play": "A", "cpu_play": "6"})
            assert response.status_code == 200
            assert state == before
            previews = response.json()["result"]["penalty_choice"]
            assert choice.play_result_preview is None
            assert previews["play_result_preview"].startswith("Incomplete pass — 4th & 9 at ")
            assert previews["penalty_options"][0]["result_preview"].startswith("3rd & 14 at ")
            response = client.post("/api/game/penalty-decision", json={"game_id": game_id, "accept_penalty": accept_penalty, "penalty_index": 0})
            assert response.status_code == 200
            result = response.json()["game_state"]
            expected = (72, 3, 14) if accept_penalty else (77, 4, 9)
            assert (result["ball_position"], result["down"], result["yards_to_go"]) == expected
        finally:
            client.delete(f"/api/game/{game_id}")


@pytest.mark.parametrize("offense_recovers", [True, False], ids=["offense-recovers", "defense-recovers"])
@pytest.mark.parametrize("accept_penalty", [False, True], ids=["keep-fumble", "accept-penalty"])
def test_fumble_preview_and_decision_match(
    offense_recovers: bool, accept_penalty: bool,
) -> None:
    with TestClient(app) as client:
        response = client.post("/api/game/new", json={
            "player_team": "Ironclads", "opponent_team": "Thunderhawks",
            "season": "2026", "play_as_home": False,
        })
        assert response.status_code == 200
        game_id = response.json()["game_id"]
        try:
            record = games[game_id]
            record["is_kickoff"] = False
            state = record["engine"].state
            state.is_home_possession = True
            state.quarter, state.time_remaining = 3, 10
            state.ball_position, state.down, state.yards_to_go = 50, 3, 8
            before = deepcopy(state)
            result = PlayResult(
                ResultType.FUMBLE,
                yards=20,
                description="FUMBLE! 20 yards before fumble",
                turnover=not offense_recovers,
                raw_result="F + 20",
                fumble_recovered=offense_recovers,
                fumble_recovery_roll=20 if offense_recovers else 35,
                fumble_resolved=True,
            )
            choice = PenaltyChoice(
                result,
                [PenaltyOption("OFF", "OFF 5", 5, "Offensive penalty, 5 yards")],
                offended_team="defense",
            )
            with patch("paydirt.game_engine.resolve_play_with_penalties", return_value=choice):
                response = client.post(
                    "/api/game/execute",
                    json={"game_id": game_id, "player_play": "A", "cpu_play": "6"},
                )
            assert response.status_code == 200
            assert state == before
            previews = response.json()["result"]["penalty_choice"]
            home_team = state.home_chart.peripheral.short_name
            away_team = state.away_chart.peripheral.short_name
            expected_team = home_team if offense_recovers else away_team
            assert f"{expected_team} recovers" in previews["play_result_preview"]
            assert f"{away_team} 30" in previews["play_result_preview"]
            assert previews["penalty_options"][0]["result_preview"].startswith("3rd & 13 at ")

            response = client.post("/api/game/penalty-decision", json={
                "game_id": game_id,
                "accept_penalty": accept_penalty,
                "penalty_index": 0,
            })
            assert response.status_code == 200
            after = response.json()["game_state"]
            if accept_penalty:
                assert after["possession"] == "home"
                assert (after["ball_position"], after["down"], after["yards_to_go"]) == (
                    45, 3, 13,
                )
                assert after["home_stats"]["turnovers"] == 0
            else:
                assert after["possession"] == ("home" if offense_recovers else "away")
                assert (after["ball_position"], after["down"], after["yards_to_go"]) == (
                    70 if offense_recovers else 30, 1, 10,
                )
                assert after["home_stats"]["turnovers"] == int(not offense_recovers)
        finally:
            client.delete(f"/api/game/{game_id}")


def test_defensive_penalty_fumble_preview_keeps_the_recovery() -> None:
    with TestClient(app) as client:
        response = client.post("/api/game/new", json={
            "player_team": "Ironclads", "opponent_team": "Thunderhawks",
            "season": "2026", "play_as_home": True,
        })
        assert response.status_code == 200
        game_id = response.json()["game_id"]
        try:
            record = games[game_id]
            record["is_kickoff"] = False
            state = record["engine"].state
            state.is_home_possession = True
            state.quarter, state.time_remaining = 3, 10
            state.ball_position, state.down, state.yards_to_go = 50, 3, 8
            result = PlayResult(
                ResultType.FUMBLE,
                yards=5,
                offense_yards=20,
                defense_modifier="DEF 5",
                description="FUMBLE! 20 yards before fumble",
                raw_result="F + 20",
                fumble_recovered=True,
                fumble_recovery_roll=20,
                fumble_resolved=True,
            )
            choice = PenaltyChoice(
                result,
                [PenaltyOption("DEF", "DEF 5", 5, "Defensive penalty, 5 yards")],
                offended_team="offense",
            )
            with patch("paydirt.game_engine.resolve_play_with_penalties", return_value=choice):
                response = client.post(
                    "/api/game/execute",
                    json={"game_id": game_id, "player_play": "6", "cpu_play": "A"},
                )
            assert response.status_code == 200
            previews = response.json()["result"]["penalty_choice"]
            home_team = state.home_chart.peripheral.short_name
            assert "Fumble (F + 20):" in previews["play_result_preview"]
            assert f"{home_team} recovers" in previews["play_result_preview"]
            assert "+20 yards" not in previews["play_result_preview"]
        finally:
            client.delete(f"/api/game/{game_id}")
