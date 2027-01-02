"""Web kickoff endpoint behavior for season-specific onside and spot rules."""
from dataclasses import replace
from unittest.mock import patch

import pytest
import routes
from fastapi.testclient import TestClient
from main import app

from paydirt.season_rules import default_kickoff_config


@pytest.fixture
def client():
    identities = set(routes.games)
    with TestClient(app) as value:
        yield value
    for identity in set(routes.games) - identities:
        routes.games.pop(identity, None)


def _create_game(client, *, play_as_home=True):
    created = client.post("/api/game/new", json={
        "season": "2026",
        "player_team": "Ironclads",
        "opponent_team": "Thunderhawks",
        "play_as_home": play_as_home,
    })
    assert created.status_code == 200, created.text
    game_id = created.json()["game_id"]
    return game_id, routes.games[game_id]


def _configure_kickoff(game, year, *, quarter, home_score, away_score, kicking_home=True):
    engine = game["engine"]
    engine.season_rules.kickoff = default_kickoff_config(year)
    engine.state.quarter = quarter
    engine.state.home_score = home_score
    engine.state.away_score = away_score
    engine.state.is_home_possession = kicking_home
    engine.state.ball_position = 35
    game["is_kickoff"] = True
    return engine


def test_onside_request_obeys_season_eligibility(client):
    cases = [
        (2024, 4, 0, 7, 200),
        (2024, 1, 0, 7, 400),
        (2025, 1, 0, 7, 200),
        (2025, 1, 7, 0, 400),
        (2026, 1, 7, 0, 200),
    ]
    for year, quarter, home_score, away_score, expected_status in cases:
        game_id, game = _create_game(client)
        engine = _configure_kickoff(
            game, year, quarter=quarter,
            home_score=home_score, away_score=away_score,
        )
        with patch("paydirt.game_engine.roll_chart_dice", return_value=(15, "Roll 15")), \
                patch("paydirt.game_engine.random.uniform", return_value=5):
            response = client.post("/api/game/kickoff", json={
                "game_id": game_id, "onside": True,
            })

        assert response.status_code == expected_status, (
            year, quarter, home_score, away_score, response.text,
        )
        if expected_status == 200:
            assert "ONSIDE KICK RECOVERED" in response.json()["result"]["description"]
            assert engine.state.ball_position == 47
        else:
            assert "Onside kick" in response.json()["detail"]
            assert game["is_kickoff"] is True
            assert engine.state.ball_position == 35


def test_safety_free_kick_allows_eligible_onside_request(client):
    game_id, game = _create_game(client)
    engine = _configure_kickoff(game, 2026, quarter=1, home_score=7, away_score=0)
    game["safety_free_kick"] = True

    with patch("paydirt.game_engine.roll_chart_dice", return_value=(15, "Roll 15")), \
            patch("paydirt.game_engine.random.uniform", return_value=5):
        response = client.post("/api/game/kickoff", json={
            "game_id": game_id, "onside": True,
        })

    assert response.status_code == 200, response.text
    assert "ONSIDE KICK RECOVERED" in response.json()["result"]["description"]
    assert engine.state.ball_position == 32
    assert response.json()["result"]["turnover"] is True
    assert response.json()["result"]["possession_changed"] is False


def test_safety_free_kick_onside_obeys_season_eligibility(client):
    game_id, game = _create_game(client)
    _configure_kickoff(game, 2024, quarter=1, home_score=7, away_score=0)
    game["safety_free_kick"] = True

    response = client.post("/api/game/kickoff", json={"game_id": game_id, "onside": True})

    assert response.status_code == 400
    assert "Onside kick" in response.json()["detail"]
    assert game["is_kickoff"] is True


def test_cpu_kicking_uses_ai_onside_decision_when_trailing_late(client):
    game_id, game = _create_game(client)
    engine = _configure_kickoff(
        game, 2026, quarter=4, home_score=7, away_score=0, kicking_home=False,
    )
    engine.state.time_remaining = 1.0

    with patch("paydirt.game_engine.roll_chart_dice", return_value=(15, "Roll 15")), \
            patch("paydirt.game_engine.random.uniform", return_value=5):
        response = client.post("/api/game/kickoff", json={"game_id": game_id})

    assert response.status_code == 200, response.text
    assert "ONSIDE KICK RECOVERED" in response.json()["result"]["description"]
    assert engine.state.is_home_possession is False
    assert engine.state.ball_position == 47


def test_cpu_kicking_does_not_attempt_onside_when_not_desperate(client):
    game_id, game = _create_game(client)
    engine = _configure_kickoff(
        game, 2026, quarter=4, home_score=7, away_score=0, kicking_home=False,
    )
    engine.state.time_remaining = 10.0
    for chart in (engine.state.home_chart, engine.state.away_chart):
        chart.special_teams.kickoff[24] = "65"
        chart.special_teams.kickoff_return[24] = "0"

    with patch(
        "paydirt.game_engine.roll_chart_dice",
        side_effect=[(24, "Roll 24"), (24, "Roll 24")],
    ), patch("paydirt.game_engine.random.uniform", return_value=5):
        response = client.post("/api/game/kickoff", json={"game_id": game_id})

    assert response.status_code == 200, response.text
    assert "ONSIDE KICK" not in response.json()["result"]["description"]
    assert engine.state.is_home_possession is True


def test_onside_request_uses_explicit_kickoff_spot(client):
    game_id, game = _create_game(client)
    engine = _configure_kickoff(
        game, 2026, quarter=1, home_score=7, away_score=0, kicking_home=True,
    )

    with patch("paydirt.game_engine.roll_chart_dice", return_value=(15, "Roll 15")), \
            patch("paydirt.game_engine.random.uniform", return_value=5):
        response = client.post("/api/game/kickoff", json={
            "game_id": game_id, "onside": True, "kickoff_spot": 45,
        })

    assert response.status_code == 200, response.text
    assert engine.state.ball_position == 57


def test_normal_kickoff_reports_possession_changed(client):
    game_id, game = _create_game(client)
    engine = _configure_kickoff(game, 2026, quarter=1, home_score=7, away_score=0)
    for chart in (engine.state.home_chart, engine.state.away_chart):
        chart.special_teams.kickoff[24] = "65"
        chart.special_teams.kickoff_return[24] = "0"

    with patch(
        "paydirt.game_engine.roll_chart_dice",
        side_effect=[(24, "Roll 24"), (24, "Roll 24")],
    ), patch("paydirt.game_engine.random.uniform", return_value=5):
        response = client.post("/api/game/kickoff", json={"game_id": game_id})

    assert response.status_code == 200, response.text
    assert response.json()["result"]["possession_changed"] is True


def test_game_state_exposes_onside_eligibility_reason(client):
    game_id, game = _create_game(client)
    engine = _configure_kickoff(game, 2024, quarter=1, home_score=0, away_score=7)
    engine.state.is_home_possession = True

    state = client.get(f"/api/game/state/{game_id}")

    assert state.status_code == 200, state.text
    body = state.json()
    assert body["kickoff_onside_eligible"] is False
    assert "fourth quarter while trailing" in body["kickoff_onside_reason"]


def test_kickoff_omitting_spot_uses_season_default(client):
    game_id, game = _create_game(client)
    engine = _configure_kickoff(game, 2026, quarter=1, home_score=7, away_score=0)
    engine.season_rules.kickoff = replace(
        engine.season_rules.kickoff, kickoff_spot=40,
    )
    for chart in (engine.state.home_chart, engine.state.away_chart):
        chart.special_teams.kickoff[24] = "65"
        chart.special_teams.kickoff_return[24] = "0"

    with patch(
        "paydirt.game_engine.roll_chart_dice",
        side_effect=[(24, "Roll 24"), (24, "Roll 24")],
    ), patch("paydirt.game_engine.random.uniform", return_value=5):
        response = client.post("/api/game/kickoff", json={"game_id": game_id})

    assert response.status_code == 200, response.text
    assert engine.last_kickoff_context["spot"] == 40
    assert response.json()["game_state"]["ball_position"] == 35


def _run_onside_after_regular_kickoff(client, *, kicking_home, roll):
    """Run a regular kickoff by one team, then an onside kick by the other."""
    game_id, game = _create_game(client, play_as_home=kicking_home)
    engine = game["engine"]
    _configure_kickoff(
        game, 2026, quarter=1, home_score=0, away_score=0,
        kicking_home=not kicking_home,
    )
    for chart in (engine.state.home_chart, engine.state.away_chart):
        chart.special_teams.kickoff[24] = "65"
        chart.special_teams.kickoff_return[24] = "0"
    with patch(
        "paydirt.game_engine.roll_chart_dice",
        side_effect=[(24, "Roll 24"), (24, "Roll 24")],
    ), patch("paydirt.game_engine.random.uniform", return_value=5):
        regular = client.post("/api/game/kickoff", json={"game_id": game_id})
    assert regular.status_code == 200, regular.text

    _configure_kickoff(
        game, 2026, quarter=4,
        home_score=0 if kicking_home else 7,
        away_score=7 if kicking_home else 0,
        kicking_home=kicking_home,
    )
    with patch(
        "paydirt.game_engine.roll_chart_dice",
        return_value=(roll, f"Roll {roll}"),
    ), patch("paydirt.game_engine.random.uniform", return_value=5):
        onside = client.post("/api/game/kickoff", json={
            "game_id": game_id, "onside": True,
        })
    assert onside.status_code == 200, onside.text
    return game, onside.json()


@pytest.mark.parametrize("kicking_home, roll", [
    (True, 15), (True, 10), (False, 15), (False, 10),
])
def test_onside_kick_history_uses_actual_kicker_after_regular_kickoff(
    client, kicking_home, roll,
):
    """The history origin belongs to the onside kicker, not the previous kicker."""
    game, payload = _run_onside_after_regular_kickoff(
        client, kicking_home=kicking_home, roll=roll,
    )
    history = payload["game_state"]["play_history"]
    entry = history[-1]
    home_label = game["home_team"].short_name or game["home_team"].id
    away_label = game["away_team"].short_name or game["away_team"].id
    kicker_label, receiver_label = (
        (home_label, away_label) if kicking_home else (away_label, home_label)
    )
    kicker_short = kicker_label.split()[0]

    expected_description = "ONSIDE KICK RECOVERED" if roll == 15 else "Onside kick FAILED"
    assert expected_description in entry["description"]
    assert payload["result"]["yards"] == 0
    assert entry["yards"] == 0
    assert entry["offenseTeam"] == kicker_label
    assert entry["defenseTeam"] == receiver_label
    assert entry["possession"] == ("home" if kicking_home else "away")
    assert entry["fieldPosition"] == f"{kicker_short} 35"
    assert entry["newFieldPosition"] == f"{kicker_short} 47"
    assert entry["newPosition"] == (47 if roll == 15 else 53)
    assert payload["game_state"]["possession"] == (
        "home" if (kicking_home == (roll == 15)) else "away"
    )


def test_game_state_omits_onside_eligibility_when_not_at_kickoff(client):
    game_id, game = _create_game(client)
    _configure_kickoff(game, 2024, quarter=1, home_score=0, away_score=7)
    game["is_kickoff"] = False

    state = client.get(f"/api/game/state/{game_id}")

    assert state.status_code == 200, state.text
    body = state.json()
    assert body["is_kickoff"] is False
    assert body["kickoff_onside_eligible"] is False
    assert body["kickoff_onside_reason"] is None
