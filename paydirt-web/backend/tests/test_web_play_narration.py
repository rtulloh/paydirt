"""Roster-backed supplemental narration for ordinary web plays."""
import asyncio
import json
import random
from types import SimpleNamespace
from unittest.mock import patch

import pytest
import routes
from fastapi.testclient import TestClient
from main import app

from paydirt.chart_loader import load_team_chart
from paydirt.commentary import _NARRATION_RANDOM
from paydirt.game_state import PlayOutcome
from paydirt.play_resolver import (
    DefenseType,
    PenaltyChoice,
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


def _create_game(client, *, play_as_home: bool):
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


def _ordinary_result(result_type: ResultType = ResultType.YARDS, *, yards: int = 4) -> PlayResult:
    return PlayResult(
        result_type=result_type,
        yards=yards,
        raw_result="7" if result_type != ResultType.INCOMPLETE else "BLACK",
        dice_roll=11 if result_type != ResultType.INCOMPLETE else 20,
        defense_modifier="-3",
        defense_dice="R1+G1=2",
        description=(
            "Incomplete pass [Off: B2+W0+W0=20, Def: R2+G0=2]"
            if result_type == ResultType.INCOMPLETE
            else "Add: 7 + -3 = 4 [Off: B1+W1+W0=11, Def: R1+G1=2]"
        ),
    )


def _player_play(player_offense: bool) -> str:
    return "6" if player_offense else "A"


def _opponent_play(player_offense: bool) -> str:
    return "A" if player_offense else "6"


@pytest.mark.parametrize(
    "play_type,result_type,yards",
    [
        ("1", ResultType.YARDS, 4),
        ("6", ResultType.YARDS, 5),
        ("6", ResultType.INCOMPLETE, 0),
        ("6", ResultType.SACK, -7),
    ],
)
def test_ordinary_plays_return_supplemental_narration_without_rewriting_raw_description(
    client, play_type, result_type, yards,
):
    _NARRATION_RANDOM.seed(8306)
    game_id, game = _create_game(client, play_as_home=True)
    game["engine"].state.is_home_possession = True
    resolved = _ordinary_result(result_type, yards=yards)

    with patch(
        "paydirt.game_engine.resolve_play_with_penalties",
        return_value=PenaltyChoice(play_result=resolved),
    ):
        response = client.post("/api/game/execute", json={
            "game_id": game_id,
            "player_play": play_type,
            "cpu_play": "A",
        })

    assert response.status_code == 200, response.text
    result = response.json()["result"]
    assert result["commentary"]
    assert result["description"] == resolved.description
    assert result["commentary"] != result["description"]


@pytest.mark.parametrize(
    "home_offense,play_as_home,offense_names,defense_names",
    [
        (
            True,
            True,
            {"Jim McMahon", "Walter Payton", "Matt Suhey", "Willie Gault", "Dennis McKinnon", "Otis Wilson", "Keith Van Horne"},
            {"Fred Dean", "Michael Carter", "Lawrence Pillers", "Jim Stuckey", "Keena Turner", "Walt Harris", "Johnny Rade", "Matt Millen"},
        ),
        (
            False,
            True,
            {"Joe Montana", "Roger Craig", "Lenvil Elliott", "Freddie Solomon", "Dwight Clark", "Earl Cooper", "Charle Young"},
            {"Richard Dent", "Dan Hampton", "William Perry", "Steve McMichael", "Mike Singletary", "Wilber Marshall", "Otis Wilson"},
        ),
    ],
)
def test_ordinary_narration_uses_preplay_offense_and_defense_rosters(
    client, home_offense, play_as_home, offense_names, defense_names,
):
    _NARRATION_RANDOM.seed(8306)
    game_id, game = _create_game(client, play_as_home=play_as_home)
    game["engine"].state.is_home_possession = home_offense
    player_offense = play_as_home == home_offense
    resolved = _ordinary_result(ResultType.SACK, yards=-7)

    with patch(
        "paydirt.game_engine.resolve_play_with_penalties",
        return_value=PenaltyChoice(play_result=resolved),
    ):
        response = client.post("/api/game/execute", json={
            "game_id": game_id,
            "player_play": _player_play(player_offense),
            "cpu_play": _opponent_play(player_offense),
        })

    assert response.status_code == 200, response.text
    commentary = response.json()["result"]["commentary"]
    assert commentary
    assert any(name in commentary for name in offense_names)
    assert any(name in commentary for name in defense_names)


def test_missing_rosters_fall_back_to_generic_narration():
    from paydirt.web_narration import generate_web_narration

    offense_chart = SimpleNamespace(full_name="Missing Offense", team_dir="", short_name="OFF")
    defense_chart = SimpleNamespace(full_name="Missing Defense", team_dir="", short_name="DEF")
    outcome = PlayOutcome(
        play_type=PlayType.LINE_PLUNGE,
        defense_type=DefenseType.STANDARD,
        result=_ordinary_result(ResultType.YARDS),
        yards_gained=4,
        description="Add: 7 + -3 = 4",
    )

    narration = generate_web_narration(outcome, offense_chart, defense_chart)

    assert isinstance(narration, str)
    assert narration.strip()


def test_passing_breakaway_uses_pass_narration(monkeypatch):
    from paydirt import web_narration
    from paydirt.commentary import TeamRoster

    offense_roster = TeamRoster(
        qb=["Joe Quarterback"], rb=["Rush Runner"], wr=["Wide Receiver"],
    )
    defense_roster = TeamRoster(dl=["Defender"])
    monkeypatch.setattr(web_narration, "get_roster", lambda name, directory=None: (
        offense_roster if name == "Offense" else defense_roster
    ))
    offense_chart = SimpleNamespace(full_name="Offense", team_dir="", short_name="OFF")
    defense_chart = SimpleNamespace(full_name="Defense", team_dir="", short_name="DEF")
    outcome = PlayOutcome(
        play_type=PlayType.MEDIUM_PASS,
        defense_type=DefenseType.STANDARD,
        result=PlayResult(
            result_type=ResultType.BREAKAWAY,
            yards=25,
            raw_result="B",
            description="BREAKAWAY! Roll 25 = 25 yards!",
        ),
        yards_gained=25,
    )

    _NARRATION_RANDOM.seed(8306)
    narration = web_narration.generate_web_narration(
        outcome, offense_chart, defense_chart,
    )

    assert narration
    assert "Rush Runner" not in narration
    assert "Joe Quarterback" in narration or "Wide Receiver" in narration


def test_passing_breakaway_loss_does_not_use_rushing_language(monkeypatch):
    from paydirt import web_narration
    from paydirt.commentary import TeamRoster

    offense_roster = TeamRoster(
        qb=["Joe Quarterback"], rb=["Rush Runner"], wr=["Wide Receiver"],
    )
    defense_roster = TeamRoster(dl=["Defender"])
    monkeypatch.setattr(web_narration, "get_roster", lambda name, directory=None: (
        offense_roster if name == "Offense" else defense_roster
    ))
    offense_chart = SimpleNamespace(full_name="Offense", team_dir="", short_name="OFF")
    defense_chart = SimpleNamespace(full_name="Defense", team_dir="", short_name="DEF")
    outcome = PlayOutcome(
        play_type=PlayType.MEDIUM_PASS,
        defense_type=DefenseType.STANDARD,
        result=PlayResult(
            result_type=ResultType.BREAKAWAY,
            yards=-4,
            raw_result="B",
            description="BREAKAWAY! Roll 25 = -4 yards!",
        ),
        yards_gained=-4,
    )

    for _ in range(25):
        narration = web_narration.generate_web_narration(
            outcome, offense_chart, defense_chart,
        )
        assert narration
        assert "Rush Runner" not in narration
        lowered = narration.lower()
        for phrase in ("dropped", "backfield", "blows this one up"):
            assert phrase not in lowered, narration


def test_retained_fumble_incompletion_does_not_receive_narration():
    from paydirt.web_narration import generate_web_narration

    offense_chart = SimpleNamespace(full_name="Offense", team_dir="", short_name="OFF")
    defense_chart = SimpleNamespace(full_name="Defense", team_dir="", short_name="DEF")
    outcome = PlayOutcome(
        play_type=PlayType.SHORT_PASS,
        defense_type=DefenseType.STANDARD,
        result=PlayResult(
            result_type=ResultType.INCOMPLETE,
            yards=0,
            raw_result="F INC",
            description="Fumble retained; incomplete pass",
            retained_fumble_incompletion=True,
        ),
        yards_gained=0,
    )

    assert generate_web_narration(outcome, offense_chart, defense_chart) is None


def test_zero_gain_ordinary_pass_uses_pass_narration(monkeypatch):
    from paydirt import web_narration
    from paydirt.commentary import TeamRoster

    offense_roster = TeamRoster(
        qb=["Joe Quarterback"], rb=["Rush Runner"], wr=["Wide Receiver"],
    )
    defense_roster = TeamRoster(dl=["Defender"])
    monkeypatch.setattr(web_narration, "get_roster", lambda name, directory=None: (
        offense_roster if name == "Offense" else defense_roster
    ))
    offense_chart = SimpleNamespace(full_name="Offense", team_dir="", short_name="OFF")
    defense_chart = SimpleNamespace(full_name="Defense", team_dir="", short_name="DEF")
    outcome = PlayOutcome(
        play_type=PlayType.MEDIUM_PASS,
        defense_type=DefenseType.STANDARD,
        result=PlayResult(
            result_type=ResultType.YARDS,
            yards=0,
            raw_result="0",
            description="No gain",
        ),
        yards_gained=0,
    )

    for _ in range(25):
        narration = web_narration.generate_web_narration(
            outcome, offense_chart, defense_chart,
        )
        assert narration
        assert "Rush Runner" not in narration
        lowered = narration.lower()
        assert "goes nowhere" not in lowered
        assert "stuffed at the line" not in lowered


@pytest.mark.parametrize("defense_modifier", ["", "(3)"])
def test_ordinary_narration_handles_empty_and_parenthesized_defense_modifiers(defense_modifier):
    from paydirt.web_narration import generate_web_narration

    offense_chart = SimpleNamespace(full_name="Missing Offense", team_dir="", short_name="OFF")
    defense_chart = SimpleNamespace(full_name="Missing Defense", team_dir="", short_name="DEF")
    outcome = PlayOutcome(
        play_type=PlayType.MEDIUM_PASS,
        defense_type=DefenseType.SHORT_PASS,
        result=PlayResult(
            result_type=ResultType.YARDS,
            yards=4,
            raw_result="7",
            defense_modifier=defense_modifier,
            description="Add: 7 + (3) = 4",
        ),
        yards_gained=4,
    )

    assert generate_web_narration(outcome, offense_chart, defense_chart)


@pytest.mark.parametrize(
    "outcome",
    [
        PlayOutcome(
            play_type=PlayType.LINE_PLUNGE,
            defense_type=DefenseType.STANDARD,
            result=_ordinary_result(ResultType.YARDS),
            yards_gained=4,
            touchdown=True,
        ),
        PlayOutcome(
            play_type=PlayType.LINE_PLUNGE,
            defense_type=DefenseType.STANDARD,
            result=_ordinary_result(ResultType.YARDS),
            yards_gained=4,
            turnover=True,
        ),
        PlayOutcome(
            play_type=PlayType.LINE_PLUNGE,
            defense_type=DefenseType.STANDARD,
            result=_ordinary_result(ResultType.YARDS),
            yards_gained=4,
            pending_penalty_decision=True,
        ),
        PlayOutcome(
            play_type=PlayType.LINE_PLUNGE,
            defense_type=DefenseType.STANDARD,
            result=PlayResult(
                result_type=ResultType.YARDS,
                yards=4,
                raw_result="7",
                description="Engine rule explanation",
                rule_explanation="Rule explanation must stay authoritative.",
            ),
            yards_gained=4,
        ),
        PlayOutcome(
            play_type=PlayType.PUNT,
            defense_type=DefenseType.STANDARD,
            result=_ordinary_result(ResultType.YARDS),
            yards_gained=4,
        ),
    ],
)
def test_non_ordinary_results_do_not_receive_supplemental_narration(outcome):
    from paydirt.web_narration import generate_web_narration

    offense_chart = SimpleNamespace(full_name="Offense", team_dir="", short_name="OFF")
    defense_chart = SimpleNamespace(full_name="Defense", team_dir="", short_name="DEF")
    assert generate_web_narration(outcome, offense_chart, defense_chart) is None


def test_narration_does_not_change_engine_state_or_global_random_stream():
    from paydirt.game_engine import PaydirtGameEngine
    from paydirt.web_narration import generate_web_narration

    home = load_team_chart(routes.SEASONS_DIR / "2026" / "Ironclads")
    away = load_team_chart(routes.SEASONS_DIR / "2026" / "Thunderhawks")
    game = PaydirtGameEngine(home, away)
    game.state.is_home_possession = True
    outcome = PlayOutcome(
        play_type=PlayType.LINE_PLUNGE,
        defense_type=DefenseType.STANDARD,
        result=_ordinary_result(ResultType.YARDS),
        yards_gained=4,
        description="Add: 7 + -3 = 4",
    )
    state_before = (
        game.state.home_score, game.state.away_score, game.state.quarter,
        game.state.time_remaining, game.state.is_home_possession,
        game.state.ball_position, game.state.down, game.state.yards_to_go,
    )
    random_before = random.getstate()

    assert generate_web_narration(outcome, home, away)

    assert random.getstate() == random_before
    assert (
        game.state.home_score, game.state.away_score, game.state.quarter,
        game.state.time_remaining, game.state.is_home_possession,
        game.state.ball_position, game.state.down, game.state.yards_to_go,
    ) == state_before


def test_narration_reaches_history_and_matches_over_http_and_worker(client):
    from browser_bridge import dispatch_json

    _NARRATION_RANDOM.seed(8306)
    http_game_id, http_game = _create_game(client, play_as_home=True)
    http_game["engine"].state.is_home_possession = True
    worker_game_id, worker_game = _create_game(client, play_as_home=True)
    worker_game["engine"].state.is_home_possession = True
    body = {
        "game_id": http_game_id,
        "player_play": "1",
        "cpu_play": "A",
    }

    with patch(
        "paydirt.game_engine.resolve_play_with_penalties",
        return_value=PenaltyChoice(play_result=_ordinary_result()),
    ):
        http_response = client.post("/api/game/execute", json=body)
    _NARRATION_RANDOM.seed(8306)
    worker_body = {**body, "game_id": worker_game_id}
    with patch(
        "paydirt.game_engine.resolve_play_with_penalties",
        return_value=PenaltyChoice(play_result=_ordinary_result()),
    ):
        worker_response = json.loads(asyncio.run(dispatch_json(json.dumps({
            "method": "POST",
            "path": "/api/game/execute",
            "body": worker_body,
        }))))

    assert http_response.status_code == 200, http_response.text
    assert worker_response["status"] == 200, worker_response
    http_body = http_response.json()
    worker_body = worker_response["body"]
    assert http_body["result"]["commentary"] == worker_body["result"]["commentary"]
    assert http_body["result"]["description"] == worker_body["result"]["description"]
    assert http_body["game_state"]["play_history"][0]["commentary"] == http_body["result"]["commentary"]
    assert worker_body["game_state"]["play_history"][0]["commentary"] == worker_body["result"]["commentary"]


def test_malformed_roster_file_does_not_break_narration(tmp_path):
    from paydirt.web_narration import generate_web_narration

    (tmp_path / "roster.json").write_text("null")
    offense_chart = SimpleNamespace(
        full_name="Malformed Offense", team_dir=str(tmp_path), short_name="OFF"
    )
    defense_chart = SimpleNamespace(full_name="Missing Defense", team_dir="", short_name="DEF")
    outcome = PlayOutcome(
        play_type=PlayType.LINE_PLUNGE,
        defense_type=DefenseType.STANDARD,
        result=_ordinary_result(ResultType.YARDS),
        yards_gained=4,
    )

    assert generate_web_narration(outcome, offense_chart, defense_chart)


def test_narration_failure_is_best_effort(monkeypatch):
    from paydirt import web_narration

    offense_chart = SimpleNamespace(full_name="Offense", team_dir="", short_name="OFF")
    defense_chart = SimpleNamespace(full_name="Defense", team_dir="", short_name="DEF")
    outcome = PlayOutcome(
        play_type=PlayType.LINE_PLUNGE,
        defense_type=DefenseType.STANDARD,
        result=_ordinary_result(ResultType.YARDS),
        yards_gained=4,
    )

    def fail(*args, **kwargs):
        raise RuntimeError("malformed roster")

    monkeypatch.setattr(web_narration, "get_roster", fail)
    assert web_narration.generate_web_narration(outcome, offense_chart, defense_chart) is None


def test_narration_error_does_not_fail_or_repeat_executed_play(client, monkeypatch):
    game_id, game = _create_game(client, play_as_home=True)
    game["engine"].state.is_home_possession = True
    plays_before = len(game["engine"].play_log)

    def fail(*args, **kwargs):
        raise RuntimeError("narration failed")

    monkeypatch.setattr(routes, "generate_web_narration", fail)
    with patch(
        "paydirt.game_engine.resolve_play_with_penalties",
        return_value=PenaltyChoice(play_result=_ordinary_result()),
    ):
        response = client.post("/api/game/execute", json={
            "game_id": game_id,
            "player_play": "1",
            "cpu_play": "A",
        })

    assert response.status_code == 200, response.text
    assert response.json()["result"]["commentary"] is None
    assert len(game["engine"].play_log) == plays_before + 1


def test_parenthesized_defense_override_is_not_narrated_as_check_down(monkeypatch):
    from paydirt import web_narration

    captured = {}

    def capture(self, **kwargs):
        captured.update(kwargs)
        return "Neutral pass narration."

    monkeypatch.setattr(web_narration.Commentary, "generate", capture)
    offense_chart = SimpleNamespace(full_name="Offense", team_dir="", short_name="OFF")
    defense_chart = SimpleNamespace(full_name="Defense", team_dir="", short_name="DEF")
    outcome = PlayOutcome(
        play_type=PlayType.MEDIUM_PASS,
        defense_type=DefenseType.SHORT_PASS,
        result=PlayResult(
            result_type=ResultType.YARDS,
            yards=9,
            raw_result="3",
            defense_modifier="(9)",
            description="Defense overrules: 9",
        ),
        yards_gained=9,
    )

    assert web_narration.generate_web_narration(
        outcome, offense_chart, defense_chart
    ) == "Neutral pass narration."
    assert captured["is_check_down"] is False
