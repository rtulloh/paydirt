"""Team-tendency profiles and coach assist are exposed as engine-owned web state."""
from __future__ import annotations

import json
import random
import shutil
from pathlib import Path

import pytest
import routes
import yaml
from fastapi.testclient import TestClient
from main import app

from paydirt import team_tendencies
from paydirt.team_tendencies import (
    DefenseTendencies,
    OffenseTendencies,
    TeamTendencies,
)


@pytest.fixture
def client():
    baseline = set(routes.games)
    rng = random.getstate()
    random.seed(8306)
    with TestClient(app) as value:
        yield value
    for identity in set(routes.games) - baseline:
        routes.games.pop(identity, None)
    random.setstate(rng)


def _profile(team: str, *, offense_identity: str, defense_identity: str) -> TeamTendencies:
    offense = OffenseTendencies(
        neutral_pass_rate=0.612 if offense_identity == "pass_first" else 0.464,
        first_down_run_rate=0.416 if offense_identity == "pass_first" else 0.585,
        run_bias=-0.75 if offense_identity == "pass_first" else 0.74,
    )
    defense = DefenseTendencies(
        blitz_rate=0.285 if defense_identity == "blitz_heavy" else 0.166,
        pressure_rate=0.305 if defense_identity == "blitz_heavy" else 0.209,
        blitz_bias=0.42 if defense_identity == "blitz_heavy" else -0.78,
        base_front="3-4" if defense_identity == "blitz_heavy" else "4-3",
    )
    return TeamTendencies(
        season=2026,
        team=team,
        offense=offense,
        defense=defense,
        offense_identity=offense_identity,
        defense_identity=defense_identity,
        is_neutral=False,
    )


@pytest.fixture
def profiled_teams(monkeypatch):
    """Give the public 2026 sample teams synthetic profiles for contract tests."""
    profiles = {
        "Ironclads": _profile(
            "Ironclads", offense_identity="pass_first", defense_identity="blitz_heavy"
        ),
        "Thunderhawks": _profile(
            "Thunderhawks", offense_identity="run_first", defense_identity="coverage_first"
        ),
    }
    neutral = TeamTendencies(season=2026, team="")
    original_chart = routes.load_team_chart

    def load_profile(path):
        return profiles.get(str(path).rsplit("/", 1)[-1], neutral)

    def load_chart(path):
        chart = original_chart(path)
        chart.tendencies = load_profile(path)
        return chart

    monkeypatch.setattr(routes, "load_team_chart", load_chart)
    if hasattr(routes, "load_team_tendencies"):
        monkeypatch.setattr(routes, "load_team_tendencies", load_profile)
    return profiles


def _start_game(client, **extra):
    response = client.post(
        "/api/game/new",
        json={
            "season": "2026",
            "player_team": "Ironclads",
            "opponent_team": "Thunderhawks",
            "play_as_home": True,
            **extra,
        },
    )
    assert response.status_code == 200, response.text
    return response.json()


def _set_scrimmage(game, *, human_offense: bool, down: int = 1, distance: int = 10,
                   ball_position: int = 50, quarter: int = 1, time_remaining: float = 10.0):
    engine = game["engine"]
    game["is_kickoff"] = False
    game["opening_kickoff_resolved"] = True
    game["pending_pat"] = False
    engine.state.is_home_possession = (
        game["human_is_home"] if human_offense else not game["human_is_home"]
    )
    engine.state.down = down
    engine.state.yards_to_go = distance
    engine.state.ball_position = ball_position
    engine.state.quarter = quarter
    engine.state.time_remaining = time_remaining


def _remove_session_keys(payload: dict, *keys: str) -> dict:
    session = payload["session"]
    assert session["kind"] == "dict"
    victims = set(keys)
    session["mapping"] = [pair for pair in session["mapping"] if pair[0] not in victims]
    return payload


def _mixed_season_roots(tmp_path: Path, monkeypatch) -> Path:
    """Copy public sample teams into two distinct seasons with one profile."""
    source = Path(__file__).resolve().parents[3] / "seasons" / "2026"
    for season in ("2030", "2031"):
        destination = tmp_path / season
        shutil.copytree(source, destination)
        rules = destination / "2026.yaml"
        rules.write_text(rules.read_text().replace("2026", season), encoding="utf-8")
        rules.rename(destination / f"{season}.yaml")
    config_dir = tmp_path / "team-tendencies"
    config_dir.mkdir()
    (config_dir / "2030.yaml").write_text(yaml.safe_dump({
        "schema_version": 1,
        "season": 2030,
        "source": {"offense": "synthetic PBP", "defense": "synthetic charting"},
        "baselines": {
            "neutral_pass_rate": 0.55,
            "first_down_run_rate": 0.50,
            "blitz_rate": 0.25,
            "pressure_rate": 0.22,
        },
        "teams": {
            "Ironclads": {
                "offense": {
                    "neutral_pass_rate": 0.612,
                    "first_down_run_rate": 0.416,
                    "proe": 3.0,
                },
                "defense": {
                    "base_front": "3-4",
                    "blitz_rate": 0.40,
                    "pressure_rate": 0.30,
                },
            },
        },
    }), encoding="utf-8")
    monkeypatch.setattr(routes, "get_all_season_paths", lambda: [tmp_path])
    monkeypatch.setattr(team_tendencies, "DEFAULT_CONFIG_DIR", config_dir)
    return tmp_path


def test_new_game_rejects_unknown_coach_assist(client):
    response = client.post(
        "/api/game/new",
        json={
            "season": "2026",
            "player_team": "Ironclads",
            "opponent_team": "Thunderhawks",
            "coach_assist": "sometimes",
        },
    )
    assert response.status_code == 400
    assert "coach assist" in response.json()["detail"].lower()


def test_unprofiled_game_preserves_classic_defaults_and_hides_coach_state(client):
    data = _start_game(client, coach_assist="full")
    assert data["coach_available"] is False
    assert data["coach_assist"] == "off"
    game_id = data["game_id"]
    game = routes.games[game_id]

    _set_scrimmage(game, human_offense=True)
    state = client.get(f"/api/game/state/{game_id}").json()
    assert state["coach_available"] is False
    assert state["coach_assist"] == "off"
    assert state["coach_briefing"] is None
    assert state["default_play"] == "7"
    assert state["default_label"] == "Medium Pass"
    assert state["default_source"] == "classic"
    assert state["clock_tip"] == ""

    _set_scrimmage(game, human_offense=False)
    state = client.get(f"/api/game/state/{game_id}").json()
    assert state["default_play"] == "A"
    assert state["default_label"] == "Standard"

    response = client.post(
        "/api/game/coach-assist", json={"game_id": game_id, "coach_assist": "hints"}
    )
    assert response.status_code == 400


def test_catalog_exposes_engine_owned_tendency_profiles(client, profiled_teams):
    response = client.get("/api/teams", params={"season": "2026"})
    assert response.status_code == 200
    teams = {team["id"]: team for team in response.json()["teams"]}
    profile = teams["Ironclads"]["tendencies"]
    assert profile["offense_identity"] == "pass_first"
    assert "Pass-first offense" in profile["offense_summary"]
    assert profile["defense_identity"] == "blitz_heavy"
    assert profile["base_front"] == "3-4"
    assert "proe" not in profile


def test_mixed_season_game_uses_only_the_profiled_side(client, tmp_path, monkeypatch):
    _mixed_season_roots(tmp_path, monkeypatch)

    home_profile = client.post("/api/game/new", json={
        "season": "2030",
        "player_season": "2030",
        "opponent_season": "2031",
        "player_team": "Ironclads",
        "opponent_team": "Thunderhawks",
        "play_as_home": True,
        "coach_assist": "hints",
    })
    assert home_profile.status_code == 200, home_profile.text
    data = home_profile.json()
    game = routes.games[data["game_id"]]
    assert data["coach_available"] is True
    assert data["coach_assist"] == "hints"
    assert data["game_state"]["home_team"]["tendencies"]["offense_identity"] == "pass_first"
    assert data["game_state"]["away_team"]["tendencies"] is None
    _set_scrimmage(game, human_offense=True, ball_position=50)
    state = client.get(f"/api/game/state/{data['game_id']}").json()
    assert any("Pass-first offense" in line for line in state["coach_briefing"]["own_lines"])
    assert state["coach_briefing"]["opponent_lines"] == []

    away_profile = client.post("/api/game/new", json={
        "season": "2031",
        "player_season": "2031",
        "opponent_season": "2030",
        "player_team": "Thunderhawks",
        "opponent_team": "Ironclads",
        "play_as_home": True,
        "coach_assist": "hints",
    })
    assert away_profile.status_code == 200, away_profile.text
    reverse = away_profile.json()
    reverse_game = routes.games[reverse["game_id"]]
    assert reverse["coach_available"] is True
    assert reverse["game_state"]["home_team"]["tendencies"] is None
    assert reverse["game_state"]["away_team"]["tendencies"]["offense_identity"] == "pass_first"
    _set_scrimmage(reverse_game, human_offense=True, ball_position=50)
    reverse_state = client.get(f"/api/game/state/{reverse['game_id']}").json()
    assert reverse_state["coach_briefing"]["own_lines"] == []
    assert any("Blitz-heavy defense" in line for line in reverse_state["coach_briefing"]["opponent_lines"])


def test_hints_and_full_coach_assist_return_engine_owned_briefings_and_defaults(
    client, profiled_teams
):
    data = _start_game(client, coach_assist="hints")
    game_id = data["game_id"]
    game = routes.games[game_id]
    assert data["coach_available"] is True
    assert data["coach_assist"] == "hints"

    _set_scrimmage(game, human_offense=True, down=3, distance=10)
    state = client.get(f"/api/game/state/{game_id}").json()
    assert state["coach_available"] is True
    assert state["coach_assist"] == "hints"
    hints_default = state["default_play"]
    assert hints_default != "7"
    assert state["default_source"] == "coach"
    briefing = state["coach_briefing"]
    assert briefing["mode"] == "hints"
    assert briefing["side"] == "offense"
    assert briefing["briefing_id"] >= 1
    assert any("Pass-first offense" in line for line in briefing["own_lines"])
    assert any("Coverage-first defense" in line for line in briefing["opponent_lines"])
    assert briefing["suggestions"] == []

    full = client.post(
        "/api/game/coach-assist", json={"game_id": game_id, "coach_assist": "full"}
    )
    assert full.status_code == 200, full.text
    full_state = full.json()["game_state"]
    assert full_state["coach_assist"] == "full"
    suggestions = full_state["coach_briefing"]["suggestions"]
    assert suggestions
    assert {"key", "play", "label", "target_yards", "target_rate", "explanation"} <= set(
        suggestions[0]
    )
    assert full_state["default_play"] == suggestions[0]["key"]
    assert full_state["default_source"] == "coach"
    assert hints_default == suggestions[0]["key"]

    off = client.post(
        "/api/game/coach-assist", json={"game_id": game_id, "coach_assist": "off"}
    )
    assert off.status_code == 200, off.text
    off_state = off.json()["game_state"]
    assert off_state["coach_assist"] == "off"
    assert off_state["coach_briefing"] is None
    assert off_state["default_play"] == "7"
    assert off_state["default_source"] == "classic"


def test_hints_offense_default_rotates_after_recorded_call_and_hides_estimates(
    client, profiled_teams
):
    data = _start_game(client, coach_assist="hints")
    game_id = data["game_id"]
    game = routes.games[game_id]
    _set_scrimmage(game, human_offense=True)

    first_state = client.get(f"/api/game/state/{game_id}").json()
    first_default = first_state["default_play"]
    assert first_state["default_source"] == "coach"
    assert first_state["coach_briefing"]["suggestions"] == []

    response = client.post(
        "/api/game/execute",
        json={"game_id": game_id, "player_play": first_default, "cpu_play": "A"},
    )
    assert response.status_code == 200, response.text

    _set_scrimmage(game, human_offense=True)
    second_state = client.get(f"/api/game/state/{game_id}").json()
    assert second_state["coach_briefing"]["suggestions"] == []
    assert second_state["default_source"] == "coach"
    assert second_state["default_play"] != first_default


def test_full_offense_default_rotates_after_overriding_suggestion(
    client, profiled_teams
):
    data = _start_game(client, coach_assist="full")
    game_id = data["game_id"]
    game = routes.games[game_id]
    _set_scrimmage(game, human_offense=True)

    first = client.get(f"/api/game/state/{game_id}").json()
    first_default = first["default_play"]
    shown = {suggestion["key"] for suggestion in first["coach_briefing"]["suggestions"]}
    override = next(key for key in "123456789" if key not in shown)
    response = client.post(
        "/api/game/execute",
        json={"game_id": game_id, "player_play": override, "cpu_play": "A"},
    )
    assert response.status_code == 200, response.text

    _set_scrimmage(game, human_offense=True)
    second = client.get(f"/api/game/state/{game_id}").json()

    assert second["default_play"] != first_default


def test_kickoff_preview_does_not_record_spurious_offense_recommendation(
    client, profiled_teams
):
    data = _start_game(client, coach_assist="full")
    game_id = data["game_id"]
    game = routes.games[game_id]

    toss = client.post(
        "/api/game/coin-toss",
        json={
            "game_id": game_id,
            "player_won": True,
            "player_kicks": True,
            "human_plays_offense": False,
        },
    )
    assert toss.status_code == 200, toss.text
    assert game["coach_suggestion_history"] == []

    kick = client.post("/api/game/kickoff", json={"game_id": game_id, "kickoff_spot": 35})
    assert kick.status_code == 200, kick.text

    _set_scrimmage(game, human_offense=False, down=1, distance=10, ball_position=50)
    opponent_play = client.post(
        "/api/game/execute",
        json={"game_id": game_id, "player_play": "A", "cpu_play": "7"},
    )
    assert opponent_play.status_code == 200, opponent_play.text

    _set_scrimmage(game, human_offense=True, down=1, distance=10, ball_position=20)
    state = client.get(f"/api/game/state/{game_id}").json()
    assert state["default_source"] == "coach"
    assert state["default_play"] == "7"
    assert len(game["coach_suggestion_history"]) == 1


def test_restore_scrubs_legacy_coach_recommendation_history(client, profiled_teams):
    data = _start_game(client, coach_assist="full")
    game_id = data["game_id"]
    game = routes.games[game_id]
    game["engine"].offensive_call_history.append({
        "is_home": not game["human_is_home"],
        "down": 1,
        "distance": 10,
        "play": "pass",
    })
    _set_scrimmage(game, human_offense=True, down=1, distance=10, ball_position=20)
    game["coach_suggestion_history"] = [{
        "is_home": True,
        "down": 1,
        "distance": 10,
        "play": "medium_pass",
        "state_key": "True:1:10:20:0:None:None:None",
    }]
    game.pop("coach_suggestion_history_version", None)

    exported = client.post(f"/api/game/checkpoint/{game_id}")
    assert exported.status_code == 200, exported.text
    routes.games.pop(game_id)
    restored = client.post(
        "/api/game/restore", json={"checkpoint": exported.json()["checkpoint"]}
    )
    assert restored.status_code == 200, restored.text
    restored_game = routes.games[restored.json()["game_id"]]
    assert all(
        entry.get("state_key") != "True:1:10:20:0:None:None:None"
        for entry in restored_game["coach_suggestion_history"]
    )
    assert restored.json()["game_state"]["default_play"] == "7"


def test_restore_keeps_current_coach_recommendation_history(client, profiled_teams):
    data = _start_game(client, coach_assist="full")
    game_id = data["game_id"]
    game = routes.games[game_id]
    _set_scrimmage(game, human_offense=True, down=1, distance=10, ball_position=20)
    state = client.get(f"/api/game/state/{game_id}").json()
    assert state["default_play"] == "7"
    before = list(game["coach_suggestion_history"])
    assert before

    exported = client.post(f"/api/game/checkpoint/{game_id}")
    assert exported.status_code == 200, exported.text
    routes.games.pop(game_id)
    restored = client.post(
        "/api/game/restore", json={"checkpoint": exported.json()["checkpoint"]}
    )
    assert restored.status_code == 200, restored.text
    restored_game = routes.games[restored.json()["game_id"]]
    assert restored_game["coach_suggestion_history"] == before


def test_restore_scrubs_legacy_coach_consumed_briefing(client, profiled_teams):
    data = _start_game(client, coach_assist="hints")
    game_id = data["game_id"]
    game = routes.games[game_id]
    _set_scrimmage(game, human_offense=True)
    state = client.get(f"/api/game/state/{game_id}").json()
    game["coach_consumed_briefing_id"] = state["coach_briefing"]["briefing_id"]

    exported = client.post(f"/api/game/checkpoint/{game_id}")
    assert exported.status_code == 200, exported.text
    routes.games.pop(game_id)
    restored = client.post(
        "/api/game/restore", json={"checkpoint": exported.json()["checkpoint"]}
    )
    assert restored.status_code == 200, restored.text
    restored_game = routes.games[restored.json()["game_id"]]
    assert "coach_consumed_briefing_id" not in restored_game
    assert restored.json()["game_state"]["coach_briefing"]["auto_open"] is True


def test_observed_cpu_offense_drives_defensive_default_and_new_possession_briefing(
    client, profiled_teams
):
    data = _start_game(client, coach_assist="hints")
    game_id = data["game_id"]
    game = routes.games[game_id]

    for _ in range(4):
        _set_scrimmage(game, human_offense=False, ball_position=50)
        response = client.post(
            "/api/game/execute",
            json={"game_id": game_id, "player_play": "A", "cpu_play": "7"},
        )
        assert response.status_code == 200, response.text

    _set_scrimmage(game, human_offense=False, ball_position=50, quarter=2, time_remaining=1.0)
    state = client.get(f"/api/game/state/{game_id}").json()
    briefing = state["coach_briefing"]
    assert briefing["side"] == "defense"
    assert any("4 plays" in line for line in briefing["observed_lines"])
    assert state["default_play"] == "D"
    assert state["clock_tip"]
    first_id = briefing["briefing_id"]
    assert client.get(f"/api/game/state/{game_id}").json()["coach_briefing"]["briefing_id"] == first_id

    _set_scrimmage(game, human_offense=True, ball_position=50)
    changed = client.post(
        "/api/game/coach-assist", json={"game_id": game_id, "coach_assist": "hints"}
    ).json()["game_state"]
    assert changed["coach_briefing"]["side"] == "offense"
    assert changed["coach_briefing"]["briefing_id"] > first_id


def test_checkpoint_roundtrip_preserves_coach_state_and_old_saves_default_off(
    client, profiled_teams
):
    data = _start_game(client, coach_assist="hints")
    game_id = data["game_id"]
    game = routes.games[game_id]
    _set_scrimmage(game, human_offense=False, ball_position=50)
    assert client.post(
        "/api/game/execute", json={"game_id": game_id, "player_play": "A", "cpu_play": "7"}
    ).status_code == 200
    before = client.get(f"/api/game/state/{game_id}").json()

    exported = client.post(f"/api/game/checkpoint/{game_id}")
    assert exported.status_code == 200, exported.text
    checkpoint = exported.json()["checkpoint"]
    routes.games.pop(game_id)
    restored = client.post("/api/game/restore", json={"checkpoint": checkpoint})
    assert restored.status_code == 200, restored.text
    restored_state = restored.json()["game_state"]
    assert restored_state["coach_available"] is True
    assert restored_state["coach_assist"] == "hints"
    assert restored_state["coach_briefing"]["briefing_id"] == before["coach_briefing"]["briefing_id"]

    legacy = _remove_session_keys(json.loads(checkpoint), "coach_assist", "coach_observations")
    old_restored = client.post("/api/game/restore", json={"checkpoint": json.dumps(legacy)})
    assert old_restored.status_code == 200, old_restored.text
    old_state = old_restored.json()["game_state"]
    assert old_state["coach_assist"] == "off"
    assert old_state["coach_briefing"] is None
    assert old_state["default_play"] in {"7", "A"}


def test_briefing_stays_open_after_a_snap_until_explicitly_hidden(
    client: TestClient, profiled_teams: dict[str, TeamTendencies]
) -> None:
    game_id = _start_game(client, coach_assist="hints")["game_id"]
    game = routes.games[game_id]
    _set_scrimmage(game, human_offense=True)
    state_url = f"/api/game/state/{game_id}"
    before = client.get(state_url).json()["coach_briefing"]
    assert before.get("auto_open", True) is True

    refused = client.post(
        "/api/game/execute", json={"game_id": game_id, "player_play": "invalid", "cpu_play": "A"}
    )
    assert refused.status_code == 400
    assert client.get(state_url).json()["coach_briefing"].get("auto_open", True) is True

    result = client.post(
        "/api/game/execute", json={"game_id": game_id, "player_play": "1", "cpu_play": "A"}
    )
    assert result.status_code == 200, result.text
    after = result.json()["game_state"]
    assert after["coach_briefing"]["briefing_id"] == before["briefing_id"]
    assert after["coach_briefing"].get("auto_open", True) is True
    assert after["coach_panel_hidden"] is False
    assert after["coach_assist"] == "hints"
    assert client.get(state_url).json()["coach_briefing"]["auto_open"] is True

    checkpoint = client.post(f"/api/game/checkpoint/{game_id}").json()["checkpoint"]
    restored = client.post("/api/game/restore", json={"checkpoint": checkpoint})
    assert restored.status_code == 200, restored.text
    restored_state = restored.json()["game_state"]
    assert restored_state["coach_briefing"]["auto_open"] is True
    assert restored_state["coach_panel_hidden"] is False

    hidden = client.post(
        "/api/game/coach-assist",
        json={"game_id": game_id, "coach_panel_hidden": True},
    )
    assert hidden.status_code == 200, hidden.text
    assert hidden.json()["game_state"]["coach_panel_hidden"] is True
    assert hidden.json()["game_state"]["coach_briefing"]["auto_open"] is False

    _set_scrimmage(game, human_offense=True)
    hidden_play = client.post(
        "/api/game/execute", json={"game_id": game_id, "player_play": "1", "cpu_play": "A"}
    )
    assert hidden_play.status_code == 200, hidden_play.text
    hidden_after_play = hidden_play.json()["game_state"]
    assert hidden_after_play["coach_panel_hidden"] is True
    assert hidden_after_play["coach_briefing"]["auto_open"] is False

    _set_scrimmage(game, human_offense=False)
    next_state = client.get(state_url).json()
    assert next_state["coach_briefing"]["briefing_id"] > before["briefing_id"]
    assert next_state["coach_panel_hidden"] is True
    assert next_state["coach_briefing"]["auto_open"] is False

    reopened = client.post(
        "/api/game/coach-assist",
        json={"game_id": game_id, "coach_panel_hidden": False},
    )
    assert reopened.status_code == 200, reopened.text
    assert reopened.json()["game_state"]["coach_panel_hidden"] is False
    assert reopened.json()["game_state"]["coach_briefing"]["auto_open"] is True


def test_hidden_coach_panel_survives_possession_change_and_checkpoint(
    client: TestClient, profiled_teams: dict[str, TeamTendencies]
) -> None:
    data = _start_game(client, coach_assist="hints")
    game_id = data["game_id"]
    game = routes.games[game_id]
    _set_scrimmage(game, human_offense=True)
    before = client.get(f"/api/game/state/{game_id}").json()
    hidden = client.post(
        "/api/game/coach-assist", json={"game_id": game_id, "coach_panel_hidden": True}
    )
    assert hidden.status_code == 200, hidden.text
    assert hidden.json()["game_state"]["coach_panel_hidden"] is True
    assert before["coach_panel_hidden"] is False

    _set_scrimmage(game, human_offense=False)
    after = client.get(f"/api/game/state/{game_id}").json()
    assert after["coach_briefing"]["side"] == "defense"
    assert after["coach_briefing"]["briefing_id"] > before["coach_briefing"]["briefing_id"]
    assert after["coach_briefing"]["auto_open"] is False
    assert after["coach_assist"] == "hints"
    assert after["coach_panel_hidden"] is True

    checkpoint = client.post(f"/api/game/checkpoint/{game_id}").json()["checkpoint"]
    restored = client.post("/api/game/restore", json={"checkpoint": checkpoint})
    assert restored.status_code == 200, restored.text
    assert restored.json()["game_state"]["coach_panel_hidden"] is True
    reopened = client.post(
        "/api/game/coach-assist",
        json={"game_id": restored.json()["game_id"], "coach_panel_hidden": False},
    )
    assert reopened.status_code == 200, reopened.text
    assert reopened.json()["game_state"]["coach_panel_hidden"] is False


def test_coach_assist_setting_does_not_change_cpu_play_selection(client, profiled_teams):
    off_game = _start_game(client, coach_assist="off", difficulty="hard")
    full_game = _start_game(client, coach_assist="full", difficulty="hard")
    choices = []
    for created in (off_game, full_game):
        game = routes.games[created["game_id"]]
        _set_scrimmage(game, human_offense=True, down=3, distance=9, ball_position=60)
        random.seed(8306)
        response = client.post("/api/game/cpu-play", json={"game_id": created["game_id"]})
        assert response.status_code == 200, response.text
        choices.append(response.json()["cpu_play"])
    assert choices[0] == choices[1]


def test_coach_offense_default_and_clock_tip_follow_game_script(
    client, profiled_teams
):
    leading_id = _start_game(
        client, player_team="Thunderhawks", opponent_team="Ironclads",
        coach_assist="full",
    )["game_id"]
    leading_game = routes.games[leading_id]
    _set_scrimmage(
        leading_game, human_offense=True, down=1, distance=10, ball_position=50,
        quarter=4, time_remaining=3.0,
    )
    leading_state = leading_game["engine"].state
    leading_state.home_score, leading_state.away_score = 24, 17

    leading = client.get(f"/api/game/state/{leading_id}").json()
    leading_suggestion = leading["coach_briefing"]["suggestions"][0]
    assert leading["default_play"] in {"1", "2", "3", "4"}
    assert "run" in leading["clock_tip"].lower()
    assert leading_suggestion["key"] == leading["default_play"]
    assert "game script" in leading_suggestion["explanation"].lower()

    trailing_id = _start_game(
        client, player_team="Thunderhawks", opponent_team="Ironclads",
        coach_assist="full",
    )["game_id"]
    trailing_game = routes.games[trailing_id]
    _set_scrimmage(
        trailing_game, human_offense=True, down=1, distance=10, ball_position=50,
        quarter=4, time_remaining=3.0,
    )
    trailing_state = trailing_game["engine"].state
    trailing_state.home_score, trailing_state.away_score = 14, 21

    trailing = client.get(f"/api/game/state/{trailing_id}").json()
    trailing_suggestion = trailing["coach_briefing"]["suggestions"][0]
    assert trailing["default_play"] in {"5", "6", "7", "8", "9"}
    assert "hurry up" in trailing["clock_tip"].lower()
    assert trailing_suggestion["key"] == trailing["default_play"]
    assert "game script" in trailing_suggestion["explanation"].lower()


@pytest.mark.parametrize(
    ("distance_to_goal", "expected_play"),
    [(30, "F"), (35, "P")],
)
def test_coach_fourth_down_default_uses_chart_probability(
    client, profiled_teams, distance_to_goal: int, expected_play: str
):
    data = _start_game(client, coach_assist="hints")
    game_id = data["game_id"]
    game = routes.games[game_id]
    _set_scrimmage(
        game,
        human_offense=True,
        down=4,
        distance=5,
        ball_position=100 - distance_to_goal,
    )

    state = client.get(f"/api/game/state/{game_id}").json()
    advice = state["field_goal_advice"]
    probability = game["engine"].field_goal_make_probability(distance_to_goal)

    assert state["default_play"] == expected_play
    assert state["default_source"] == "coach"
    assert advice["offered"] is True
    assert advice["distance_to_goal"] == distance_to_goal
    assert advice["statistical_distance"] == distance_to_goal + 17
    assert advice["make_probability"] == pytest.approx(probability)
    assert advice["recommended_play"] == expected_play


@pytest.mark.parametrize(
    ("distance_to_goal", "difficulty", "coach_assist", "show_percentage"),
    [
        (25, "easy", "hints", True),
        (25, "medium", "hints", False),
        (30, "medium", "hints", True),
        (30, "hard", "hints", False),
        (30, "hard", "full", True),
    ],
)
def test_field_goal_percentage_visibility_follows_difficulty_and_coach_mode(
    client, profiled_teams, distance_to_goal: int, difficulty: str,
    coach_assist: str, show_percentage: bool,
):
    data = _start_game(
        client, coach_assist=coach_assist, difficulty=difficulty
    )
    game = routes.games[data["game_id"]]
    _set_scrimmage(
        game, human_offense=True, down=4, distance=5,
        ball_position=100 - distance_to_goal,
    )

    state = client.get(f"/api/game/state/{data['game_id']}").json()
    advice = state["field_goal_advice"]

    assert advice["show_percentage"] is show_percentage
    assert advice["make_percent_label"]


@pytest.mark.parametrize(
    ("distance_to_goal", "expected_kind", "expected_text"),
    [
        (35, "long_shot", "Long shot: only 6% chart make."),
        (40, "impossible", "No chance on your chart (0% make)"),
    ],
)
def test_field_goal_warning_is_chart_lookup_even_when_coach_is_off(
    client, profiled_teams, distance_to_goal: int, expected_kind: str,
    expected_text: str,
):
    data = _start_game(client, coach_assist="off", difficulty="hard")
    game = routes.games[data["game_id"]]
    _set_scrimmage(
        game, human_offense=True, down=4, distance=5,
        ball_position=100 - distance_to_goal,
    )

    state = client.get(f"/api/game/state/{data['game_id']}").json()
    advice = state["field_goal_advice"]

    assert state["coach_assist"] == "off"
    assert state["default_play"] == "P"
    assert advice["show_percentage"] is False
    assert advice["warning_kind"] == expected_kind
    assert expected_text in advice["warning_message"]
    assert "Try anyway? (y/N)" in advice["warning"]


def test_field_goal_warning_is_absent_at_or_above_fifteen_percent(
    client, profiled_teams
):
    data = _start_game(client, coach_assist="off", difficulty="hard")
    game = routes.games[data["game_id"]]
    _set_scrimmage(game, human_offense=True, down=4, distance=5, ball_position=70)

    state = client.get(f"/api/game/state/{data['game_id']}").json()
    advice = state["field_goal_advice"]

    assert advice["warning"] is None
    assert advice["warning_kind"] is None
