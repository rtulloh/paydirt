"""Structured call, narrative and compact trace payloads for web plays."""
import random
from unittest.mock import patch

import pytest
import routes
from fastapi.testclient import TestClient
from main import app

from paydirt.game_state import PlayOutcome
from paydirt.play_resolver import (
    DefenseType,
    PenaltyChoice,
    PenaltyOption,
    PlayResult,
    PlayType,
    ResultType,
)


@pytest.fixture
def client():
    identities = set(routes.games)
    rng = random.getstate()
    with TestClient(app) as value:
        yield value
    for identity in set(routes.games) - identities:
        routes.games.pop(identity, None)
    random.setstate(rng)


def _create_game(client, *, play_as_home: bool = True):
    created = client.post("/api/game/new", json={
        "season": "2026",
        "player_team": "Ironclads",
        "opponent_team": "Thunderhawks",
        "play_as_home": play_as_home,
    }).json()
    game = routes.games[created["game_id"]]
    game["is_kickoff"] = False
    game["engine"].state.ball_position = 40
    return created["game_id"], game


def test_execute_payload_and_history_use_compact_presentation(client):
    game_id, game = _create_game(client)
    game["engine"].state.is_home_possession = True
    description = "Incomplete pass [Off: B3+W1+W0=34, Def: R2+G0=2]"
    resolved = PlayResult(
        result_type=ResultType.INCOMPLETE,
        raw_result="BLACK",
        dice_roll=34,
        defense_modifier="-3",
        defense_dice="R2+G0=2",
        description=description,
    )

    with patch(
        "paydirt.game_engine.resolve_play_with_penalties",
        return_value=PenaltyChoice(play_result=resolved),
    ):
        response = client.post("/api/game/execute", json={
            "game_id": game_id,
            "player_play": "9",
            "cpu_play": "E",
        })

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["offense_call"] == "TE Short/Long"
    assert body["defense_call"] == "Long Pass (E)"
    assert body["result"]["description"] == description
    assert body["result"]["narrative"] == "Incomplete pass"
    assert body["result"]["trace"] == '(O:34→"BLACK" | D:2→"-3" | black)'

    entry = body["game_state"]["play_history"][0]
    assert entry["offensePlay"] == "9"
    assert entry["defensePlay"] == "E"
    assert entry["offenseCall"] == "TE Short/Long"
    assert entry["defenseCall"] == "Long Pass (E)"
    assert entry["description"] == description
    assert entry["narrative"] == "Incomplete pass"
    assert entry["trace"] == '(O:34→"BLACK" | D:2→"-3" | black)'


def test_execute_call_includes_requested_modifiers(client):
    game_id, game = _create_game(client)
    game["engine"].state.is_home_possession = True
    resolved = PlayResult(
        result_type=ResultType.YARDS,
        yards=4,
        raw_result="7",
        dice_roll=11,
        defense_modifier="-3",
        defense_dice="R1+G1=2",
        description="Add: 7 + -3 = 4 [Off: B1+W1+W0=11, Def: R1+G1=2]",
    )

    with patch(
        "paydirt.game_engine.resolve_play_with_penalties",
        return_value=PenaltyChoice(play_result=resolved),
    ):
        response = client.post("/api/game/execute", json={
            "game_id": game_id,
            "player_play": "7+",
            "cpu_play": "A",
            "no_huddle": True,
        })

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["offense_call"] == "Medium Pass[out of bounds (+), no-huddle]"
    assert body["game_state"]["play_history"][0]["offenseCall"] == body["offense_call"]


def test_kickoff_payload_and_history_separate_narrative_and_trace(client):
    game_id, game = _create_game(client, play_as_home=False)
    engine = game["engine"]
    for chart in (engine.state.home_chart, engine.state.away_chart):
        chart.special_teams.kickoff = dict.fromkeys(range(10, 40), "65")
        chart.special_teams.kickoff_return = dict.fromkeys(range(10, 40), "0")

    response = client.post("/api/game/kickoff", json={"game_id": game_id})

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["offense_call"] == "Kickoff"
    assert body["defense_call"] == "Kick Return"
    assert body["result"]["narrative"].startswith("Kickoff")
    assert "(KO:" not in body["result"]["narrative"]
    assert body["result"]["trace"].startswith("(KO:")
    entry = body["game_state"]["play_history"][0]
    assert entry["offenseCall"] == "Kickoff"
    assert entry["defenseCall"] == "Kick Return"
    assert entry["narrative"] == body["result"]["narrative"]
    assert entry["trace"] == body["result"]["trace"]


def test_kickoff_payload_and_history_report_net_return_yardage(client):
    game_id, game = _create_game(client, play_as_home=False)
    engine = game["engine"]
    for chart in (engine.state.home_chart, engine.state.away_chart):
        chart.special_teams.kickoff = dict.fromkeys(range(10, 40), "60")
        chart.special_teams.kickoff_return = dict.fromkeys(range(10, 40), "30")

    response = client.post("/api/game/kickoff", json={"game_id": game_id})

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["result"]["yards"] == 30
    assert body["game_state"]["ball_position"] == 35
    entry = body["game_state"]["play_history"][0]
    assert entry["yards"] == 30
    assert entry["newPosition"] == 35


def test_pending_penalty_history_preserves_preplay_calls_and_final_presentation(client):
    game_id, game = _create_game(client)
    game["engine"].state.is_home_possession = False
    description = "Incomplete pass [Off: B2+W0+W0=20, Def: R1+G1=2]"
    choice = PenaltyChoice(
        PlayResult(
            result_type=ResultType.INCOMPLETE,
            raw_result="BLACK",
            dice_roll=20,
            defense_modifier="-3",
            defense_dice="R1+G1=2",
            description=description,
        ),
        [PenaltyOption("OFF", "OFF 5", 5, "Offensive penalty, 5 yards")],
        offended_team="defense",
    )

    with patch(
        "paydirt.game_engine.resolve_play_with_penalties",
        return_value=choice,
    ):
        played = client.post("/api/game/execute", json={
            "game_id": game_id,
            "player_play": "A",
            "cpu_play": "6",
        })

    assert played.status_code == 200, played.text
    assert played.json()["result"]["pending_penalty_decision"] is True
    assert played.json()["offense_call"] == "Short Pass"
    assert played.json()["defense_call"] == "Standard (A)"

    decided = client.post("/api/game/penalty-decision", json={
        "game_id": game_id,
        "accept_penalty": False,
        "penalty_index": 0,
    })
    assert decided.status_code == 200, decided.text
    body = decided.json()
    assert body["offense_call"] == "Short Pass"
    assert body["defense_call"] == "Standard (A)"
    assert body["offense_play"] == "6"
    assert body["defense_play"] == "A"
    entry = body["game_state"]["play_history"][0]
    assert entry["offensePlay"] == "6"
    assert entry["defensePlay"] == "A"
    assert entry["offenseCall"] == "Short Pass"
    assert entry["defenseCall"] == "Standard (A)"
    assert entry["narrative"] == body["result"]["narrative"]
    assert entry["trace"] == body["result"]["trace"]
    assert entry["narrative"] == "Incomplete pass"
    assert entry["trace"].startswith('(O:20→"BLACK" | D:2→"-3" | ')


def test_accepted_scrimmage_penalty_keeps_triggering_trace_and_dice(client):
    game_id, game = _create_game(client)
    game["engine"].state.is_home_possession = False
    description = "Incomplete pass [Off: B2+W0+W0=20, Def: R1+G1=2]"
    choice = PenaltyChoice(
        PlayResult(
            result_type=ResultType.INCOMPLETE,
            raw_result="BLACK",
            dice_roll=20,
            defense_modifier="-3",
            defense_dice="R1+G1=2",
            description=description,
        ),
        [PenaltyOption("OFF", "OFF 5", 5, "Offensive penalty, 5 yards")],
        offended_team="defense",
    )

    with patch(
        "paydirt.game_engine.resolve_play_with_penalties",
        return_value=choice,
    ):
        played = client.post("/api/game/execute", json={
            "game_id": game_id,
            "player_play": "A",
            "cpu_play": "6",
        })

    assert played.status_code == 200, played.text
    assert played.json()["result"]["pending_penalty_decision"] is True

    decided = client.post("/api/game/penalty-decision", json={
        "game_id": game_id,
        "accept_penalty": True,
        "penalty_index": 0,
    })
    assert decided.status_code == 200, decided.text
    body = decided.json()
    assert body["offense_call"] == "Short Pass"
    assert body["defense_call"] == "Standard (A)"
    assert body["result"]["narrative"] == "Offensive penalty, 5 yards"
    assert body["result"]["trace"].startswith('(O:20→"BLACK" | D:2→"-3" | ')
    assert body["dice_roll_offense"] == 20
    assert body["dice_roll_defense"] == 2
    assert body["dice_details"]["offense"] == {
        "black": 2, "white1": 0, "white2": 0, "total": 20,
    }
    assert body["dice_details"]["defense"] == {
        "red": 1, "green": 1, "total": 2,
    }

    entry = body["game_state"]["play_history"][0]
    assert entry["offensePlay"] == "6"
    assert entry["defensePlay"] == "A"
    assert entry["offenseCall"] == "Short Pass"
    assert entry["defenseCall"] == "Standard (A)"
    assert entry["narrative"] == body["result"]["narrative"]
    assert entry["trace"] == body["result"]["trace"]
    assert entry["offenseDice"] == body["dice_details"]["offense"]
    assert entry["defenseDice"] == body["dice_details"]["defense"]


def test_accepted_scrimmage_penalty_does_not_invent_dice_components(client):
    game_id, game = _create_game(client)
    game["engine"].state.is_home_possession = False
    choice = PenaltyChoice(
        PlayResult(
            result_type=ResultType.INCOMPLETE,
            raw_result="BLACK",
            dice_roll=39,
            defense_modifier="-3",
            defense_dice="R1+G1=2",
            description="Incomplete pass",
        ),
        [PenaltyOption("OFF", "OFF 5", 5, "Offensive penalty, 5 yards")],
        offended_team="defense",
    )

    with patch(
        "paydirt.game_engine.resolve_play_with_penalties",
        return_value=choice,
    ):
        played = client.post("/api/game/execute", json={
            "game_id": game_id,
            "player_play": "A",
            "cpu_play": "6",
        })
    assert played.status_code == 200, played.text

    decided = client.post("/api/game/penalty-decision", json={
        "game_id": game_id,
        "accept_penalty": True,
        "penalty_index": 0,
    })
    assert decided.status_code == 200, decided.text
    body = decided.json()
    assert body["result"]["trace"].startswith('(O:39→"BLACK" | D:2→"-3" | ')
    assert body["dice_roll_offense"] == 39
    assert body["dice_roll_defense"] == 2
    assert body["dice_details"] == {
        "defense": {"red": 1, "green": 1, "total": 2},
    }
    entry = body["game_state"]["play_history"][0]
    assert entry["offenseDice"] is None
    assert entry["defenseDice"] == {"red": 1, "green": 1, "total": 2}


def test_penalty_decision_dice_details_helper_handles_missing_data():
    assert routes._dice_details_for_retained_result(None) is None
    assert routes._dice_details_for_retained_result(object()) is None
    assert routes._dice_details_for_retained_result(
        PlayResult(ResultType.YARDS, 5, "5 yards")
    ) is None
    assert routes._dice_details_for_retained_result(
        PlayResult(ResultType.YARDS, 5, "5 yards", dice_roll=39)
    ) is None


def test_extra_point_payload_separates_narrative_and_roll_trace(client):
    game_id, game = _create_game(client)
    game["pending_pat"] = True
    description = (
        "Extra point GOOD! (Roll: 25)\n"
        "  Clock: Q1 15:00 (900.000s) -> Q1 15:00 (900.000s); "
        "requested 0.000s; charged 0.000s; untimed PAT"
    )

    with patch.object(
        game["engine"], "attempt_extra_point", return_value=(True, description),
    ):
        response = client.post("/api/game/extra-point", json={"game_id": game_id})

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["offense_call"] == "Extra Point"
    assert body["narrative"] == "Extra point GOOD!"
    assert body["trace"] == "(Roll: 25)"
    entry = body["game_state"]["play_history"][0]
    assert entry["narrative"] == "Extra point GOOD!"
    assert entry["trace"] == "(Roll: 25)"


def test_two_point_payload_separates_try_clock_evidence(client):
    game_id, game = _create_game(client)
    game["pending_pat"] = True
    game["engine"].state.is_home_possession = True
    description = (
        "Two-point conversion GOOD! (1 for 3 yards)\n"
        "  Clock: Q1 15:00 (900.000s) -> Q1 15:00 (900.000s); "
        "requested 0.000s; charged 0.000s; untimed two-point try"
    )

    with patch.object(
        game["engine"], "attempt_two_point", return_value=(True, 0, description),
    ):
        response = client.post("/api/game/two-point", json={
            "game_id": game_id,
            "offense_play": "1",
            "defense_play": "A",
        })

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["offense_call"] == "Line Plunge"
    assert body["defense_call"] == "Standard (A)"
    assert body["result"]["description"] == description
    assert body["result"]["narrative"] == "Two-point conversion GOOD! (1 for 3 yards)"
    assert body["result"]["trace"] is None
    entry = body["game_state"]["play_history"][0]
    assert entry["narrative"] == body["result"]["narrative"]
    assert entry["trace"] is None


def test_penalty_resolution_presents_final_cpu_end_zone_return(client):
    game_id, game = _create_game(client)
    engine = game["engine"]
    engine.state.is_home_possession = True

    pending_result = PlayResult(
        result_type=ResultType.INTERCEPTION,
        raw_result="INT 13",
        dice_roll=30,
        defense_modifier="0",
        defense_dice="R1+G1=2",
        description="Pending interception [Off: B3+W0+W0=30, Def: R1+G1=2]",
    )
    pending_choice = PenaltyChoice(
        pending_result,
        [PenaltyOption("OFF", "OFF 5", 5, "Offensive penalty, 5 yards")],
        offended_team="offense",
    )
    engine._last_play_outcome = PlayOutcome(
        play_type=PlayType.MEDIUM_PASS,
        defense_type=DefenseType.LONG_PASS,
        result=pending_result,
        description=pending_result.description,
        pending_penalty_decision=True,
        penalty_choice=pending_choice,
    )

    intermediate_result = PlayResult(
        result_type=ResultType.INTERCEPTION,
        raw_result="INT 13",
        dice_roll=30,
        defense_modifier="0",
        defense_dice="R1+G1=2",
        description="Pre-decision interception [Off: B3+W0+W0=30, Def: R1+G1=2]",
    )
    intermediate = PlayOutcome(
        play_type=PlayType.MEDIUM_PASS,
        defense_type=DefenseType.LONG_PASS,
        result=intermediate_result,
        description=intermediate_result.description,
        pending_end_zone_interception_return_decision=True,
    )
    final_description = (
        'CPU returned the interception 12 yards [Off: B1+W1+W0=12, Def: R1+G1=2]'
    )
    final_result = PlayResult(
        result_type=ResultType.INTERCEPTION,
        yards=12,
        turnover=True,
        raw_result='INT 2',
        dice_roll=12,
        defense_modifier='0',
        defense_dice='R1+G1=2',
        description=final_description,
    )
    final_outcome = PlayOutcome(
        play_type=PlayType.MEDIUM_PASS,
        defense_type=DefenseType.LONG_PASS,
        result=final_result,
        yards_gained=12,
        turnover=True,
        description=final_description,
    )

    with patch.object(engine, "apply_penalty_decision", return_value=intermediate), \
            patch("routes.cpu_should_attempt_end_zone_return", return_value=True), \
            patch.object(
                engine,
                "apply_end_zone_interception_return_decision",
                return_value=final_outcome,
            ):
        response = client.post("/api/game/penalty-decision", json={
            "game_id": game_id,
            "accept_penalty": True,
            "penalty_index": 0,
        })

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["offense_play"] == "7"
    assert body["defense_play"] == "E"
    assert body["result"]["description"] == final_description
    assert body["result"]["narrative"] == "CPU returned the interception 12 yards"
    assert body["result"]["trace"].startswith('(O:12→"INT 2" | D:2→"0" | ')
    entry = body["game_state"]["play_history"][0]
    assert entry["narrative"] == body["result"]["narrative"]
    assert entry["trace"] == body["result"]["trace"]


def test_end_zone_decision_response_keeps_preplay_play_codes(client):
    created = client.post("/api/game/new", json={
        "season": "2026",
        "player_team": "Ironclads",
        "opponent_team": "Thunderhawks",
        "player_end_zone_interception_policy": "ask",
    }).json()
    game_id = created["game_id"]
    game = routes.games[game_id]
    game["is_kickoff"] = False
    engine = game["engine"]
    engine.state.is_home_possession = False
    engine.state.ball_position = 90
    result = PlayResult(
        result_type=ResultType.INTERCEPTION,
        yards=14,
        turnover=True,
        raw_result="INT 14",
    )

    with patch(
        "paydirt.game_engine.resolve_play_with_penalties",
        return_value=PenaltyChoice(play_result=result),
    ):
        played = client.post("/api/game/execute", json={
            "game_id": game_id,
            "player_play": "A",
            "cpu_play": "6",
        })
    assert played.status_code == 200, played.text
    assert played.json()["result"]["pending_end_zone_interception_return_decision"] is True

    resolved = client.post("/api/game/end-zone-interception-decision", json={
        "game_id": game_id,
        "attempt_return": False,
    })
    assert resolved.status_code == 200, resolved.text
    body = resolved.json()
    assert body["offense_play"] == "6"
    assert body["defense_play"] == "A"
