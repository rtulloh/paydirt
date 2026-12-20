"""Read-only defensive audit fields are portable checkpoint state."""
import json

import pytest
import routes
from fastapi.testclient import TestClient
from main import app


@pytest.fixture
def session():
    baseline = set(routes.games)
    with TestClient(app) as client:
        response = client.post('/api/game/new', json={
            'season': '2026', 'player_team': 'Ironclads',
            'opponent_team': 'Thunderhawks', 'difficulty': 'hard',
        })
        assert response.status_code == 200, response.text
        identity = response.json()['game_id']
        yield client, identity, routes.games[identity]
    for key in set(routes.games) - baseline:
        routes.games.pop(key, None)


def defensive_down(game, down, distance):
    engine = game['engine']
    engine.state.is_home_possession = not game['human_is_home']
    engine.state.quarter, engine.state.time_remaining = 1, 5.0
    engine.state.down, engine.state.yards_to_go = down, distance
    engine.state.ball_position = 50
    game['ai'].select_defense(engine)


def roundtrip(client, identity):
    exported = client.post('/api/game/checkpoint/' + identity)
    assert exported.status_code == 200, exported.text
    restored = client.post('/api/game/restore', json=exported.json())
    assert restored.status_code == 200, restored.text
    return routes.games[restored.json()['game_id']]


def test_restores_defense_audit_detail(session):
    client, identity, game = session
    defensive_down(game, 1, 10)
    detail = game['ai'].last_defense_detail
    assert isinstance(detail, dict) and detail['branch'] == 'model'
    assert roundtrip(client, identity)['ai'].last_defense_detail == detail


@pytest.mark.parametrize('detail', [['not', 'a', 'mapping'], 'model', 7])
def test_rejects_non_mapping_defense_audit_detail(session, detail):
    client, identity, game = session
    defensive_down(game, 1, 10)
    game['ai'].last_defense_detail = detail
    exported = client.post('/api/game/checkpoint/' + identity)
    assert exported.status_code == 200, exported.text
    restored = client.post('/api/game/restore', json=exported.json())
    assert restored.status_code == 400, restored.text


def test_restores_key_down_blend_flag(session):
    client, identity, game = session
    defensive_down(game, 3, 5)
    situational = game['ai']._last_blend_situational
    assert type(situational) is bool
    assert roundtrip(client, identity)['ai']._last_blend_situational is situational


def test_restores_fresh_coach_without_audit_detail(session):
    client, identity, game = session
    assert game['ai'].last_defense_detail is None
    assert game['ai']._last_blend_situational is None
    resumed = roundtrip(client, identity)
    assert resumed['ai'].last_defense_detail is None
    assert resumed['ai']._last_blend_situational is None


def test_restores_pre_tendency_ai_with_neutral_defaults(session):
    client, identity, _game = session
    exported = client.post('/api/game/checkpoint/' + identity)
    assert exported.status_code == 200, exported.text
    data = json.loads(exported.json()['checkpoint'])
    data['ai']['attrs'].pop('_tendency_run_bias')
    data['ai']['attrs'].pop('_tendency_blitz_bias')

    restored = client.post('/api/game/restore', json={'checkpoint': json.dumps(data)})

    assert restored.status_code == 200, restored.text
    resumed = routes.games[restored.json()['game_id']]
    assert resumed['ai']._tendency_run_bias == 0.0
    assert resumed['ai']._tendency_blitz_bias == 0.0
