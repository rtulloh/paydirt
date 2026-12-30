'''Web game state reports the scoring quarter of a pending try.'''

import sys
from pathlib import Path
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).parent.parent))

from main import app
from routes import games


def _start_expiring_try(client: TestClient, quarter: int) -> tuple[str, dict]:
    response = client.post('/api/game/new', json={
        'player_team': 'Ironclads', 'season': '2026', 'play_as_home': True,
    })
    assert response.status_code == 200, response.text
    game_id = response.json()['game_id']
    game = games[game_id]
    engine = game['engine']
    game['is_kickoff'] = False
    game['human_plays_offense'] = True
    game['human_is_home'] = True
    engine.state.opening_kicking_home = True
    engine.state.is_home_possession = True
    engine.state.quarter = quarter
    engine.state.time_remaining = 20 / 60
    engine.state.two_minute_warning_called = True
    engine.state.ball_position = 94
    engine.state.down = 2
    engine.state.yards_to_go = 6
    engine.state.defense_team.defense.modifiers = {}
    engine.state.possession_team.special_teams.extra_point_no_good = []
    engine.state.possession_team.offense.line_plunge[26] = '9'
    return game_id, game


def _execute_expiring_touchdown(client: TestClient, game_id: str) -> dict:
    with (patch('paydirt.play_resolver.roll_chart_dice', return_value=(26, 'Roll26')),
          patch('paydirt.game_engine.random.uniform', return_value=30)):
        executed = client.post('/api/game/execute', json={
            'game_id': game_id, 'player_play': '1', 'cpu_play': 'A',
        })
    assert executed.status_code == 200, executed.text
    return executed.json()


@pytest.mark.parametrize('quarter', [1, 2, 3])
def test_quarter_expiring_touchdown_reports_scoring_quarter_for_the_try(quarter: int) -> None:
    with TestClient(app) as client:
        game_id, _game = _start_expiring_try(client, quarter)
        try:
            data = _execute_expiring_touchdown(client, game_id)
            assert data['result']['touchdown'] is True
            assert data['game_state']['pending_pat'] is True
            assert data['game_state']['quarter'] == quarter + 1
            assert data['game_state']['pending_try_quarter'] == quarter
            state = client.get(f'/api/game/state/{game_id}')
            assert state.status_code == 200, state.text
            assert state.json()['pending_try_quarter'] == quarter
        finally:
            client.delete(f'/api/game/{game_id}')


def test_checkpoint_keeps_pending_try_quarter_and_try_clears_it() -> None:
    with TestClient(app) as client:
        created_ids: list[str] = []
        try:
            game_id, _game = _start_expiring_try(client, 3)
            created_ids.append(game_id)
            data = _execute_expiring_touchdown(client, game_id)
            assert data['game_state']['pending_try_quarter'] == 3

            checkpoint = client.post(f'/api/game/checkpoint/{game_id}')
            assert checkpoint.status_code == 200, checkpoint.text
            games.pop(game_id, None)
            restored = client.post('/api/game/restore', json={
                'checkpoint': checkpoint.json()['checkpoint'],
            })
            assert restored.status_code == 200, restored.text
            restored_data = restored.json()
            restored_id = restored_data['game_id']
            created_ids.append(restored_id)
            assert restored_data['game_state']['pending_pat'] is True
            assert restored_data['game_state']['pending_try_quarter'] == 3

            with patch('paydirt.game_engine.roll_chart_dice', return_value=(26, 'Try26')):
                tried = client.post('/api/game/extra-point', json={'game_id': restored_id})
            assert tried.status_code == 200, tried.text
            state = tried.json()['game_state']
            assert state['pending_pat'] is False
            assert state['pending_try_quarter'] is None
            assert state['quarter'] == 4
            assert state['is_kickoff'] is True
        finally:
            for game_id in created_ids:
                client.delete(f'/api/game/{game_id}')


def _pending_try_replay(
    game_overrides: dict | None = None, touchdown_quarter: int | None = 3,
) -> dict:
    game_state = {
        'home_team': {
            'id': 'Ironclads', 'name': 'Iron Mountain Ironclads', 'short_name': 'Iron',
        },
        'away_team': {
            'id': 'Thunderhawks', 'name': 'Metro City Thunderhawks', 'short_name': 'Thunder',
        },
        'home_score': 27,
        'away_score': 9,
        'quarter': 4,
        'time_remaining': 900,
        'possession': 'away',
        'ball_position': 98,
        'down': 1,
        'yards_to_go': 2,
        'game_over': False,
        'home_timeouts': 3,
        'away_timeouts': 3,
        'player_offense': True,
        'human_team_id': 'Ironclads',
        'cpu_team_id': 'Thunderhawks',
        'human_is_home': True,
        'pending_pat': True,
    }
    game_state.update(game_overrides or {})
    touchdown = {'description': 'TOUCHDOWN!', 'headline': 'TOUCHDOWN!'}
    if touchdown_quarter is not None:
        touchdown['quarter'] = touchdown_quarter
    return {
        'season': '2026',
        'game_state': game_state,
        'play_history': [touchdown],
    }


def test_replay_keeps_saved_pending_try_quarter() -> None:
    with TestClient(app) as client:
        created_ids: list[str] = []
        try:
            loaded = client.post('/api/game/load-replay', json={
                'replay_data': _pending_try_replay({'pending_try_quarter': 3}),
            })
            assert loaded.status_code == 200, loaded.text
            data = loaded.json()
            created_ids.append(data['game_id'])
            assert data['game_state']['pending_pat'] is True
            assert data['game_state']['pending_try_quarter'] == 3
        finally:
            for game_id in created_ids:
                client.delete(f'/api/game/{game_id}')


def test_legacy_replay_infers_pending_try_quarter_from_touchdown_history() -> None:
    with TestClient(app) as client:
        created_ids: list[str] = []
        try:
            loaded = client.post('/api/game/load-replay', json={
                'replay_data': _pending_try_replay(),
            })
            assert loaded.status_code == 200, loaded.text
            data = loaded.json()
            created_ids.append(data['game_id'])
            assert data['game_state']['pending_pat'] is True
            assert data['game_state']['pending_try_quarter'] == 3
        finally:
            for game_id in created_ids:
                client.delete(f'/api/game/{game_id}')


def test_replay_ignores_invalid_pending_try_quarter_without_history() -> None:
    with TestClient(app) as client:
        created_ids: list[str] = []
        try:
            loaded = client.post('/api/game/load-replay', json={
                'replay_data': _pending_try_replay(
                    {'pending_try_quarter': '3'}, touchdown_quarter=None,
                ),
            })
            assert loaded.status_code == 200, loaded.text
            data = loaded.json()
            created_ids.append(data['game_id'])
            assert data['game_state']['pending_try_quarter'] is None
        finally:
            for game_id in created_ids:
                client.delete(f'/api/game/{game_id}')
