"""Portable sessions preserve engine state rather than reconstructing display text."""
import json
import shutil
from dataclasses import replace
from pathlib import Path

import pytest
import routes
from fastapi.testclient import TestClient
from main import app

from paydirt.overtime_rules import OvertimeFormat
from paydirt.season_rules import KickoffConfig


@pytest.fixture
def client():
    before = set(routes.games)
    with TestClient(app) as value:
        yield value
    for key in set(routes.games) - before:
        routes.games.pop(key, None)


def new_game(client, **extra):
    response = client.post('/api/game/new', json={
        'season': '2026', 'player_team': 'Ironclads',
        'opponent_team': 'Thunderhawks', **extra,
    })
    assert response.status_code == 200, response.text
    return response.json()['game_id']


def _legacy_rule_checkpoint(client, *, old_hash):
    game_id = new_game(client)
    raw = json.loads(client.post(f'/api/game/checkpoint/{game_id}').json()['checkpoint'])
    for side in ('home', 'away'):
        raw['teams'][side]['hashes']['rules'] = old_hash
    raw['rules']['sha256'] = old_hash
    raw['rules'].pop('kickoff', None)
    return raw


def test_checkpoint_export_round_trips_kickoff_rules(client):
    game_id = new_game(client)
    engine = routes.games[game_id]['engine']
    engine.season_rules.kickoff = replace(
        engine.season_rules.kickoff,
        kickoff_spot=37,
        direct_end_zone_touchback_spot=33,
    )

    raw = json.loads(client.post(f'/api/game/checkpoint/{game_id}').json()['checkpoint'])

    assert raw['rules']['kickoff'] == engine.season_rules.kickoff.to_dict()
    restored = client.post('/api/game/restore', json={'checkpoint': json.dumps(raw)})
    assert restored.status_code == 200, restored.text
    restored_engine = routes.games[restored.json()['game_id']]['engine']
    assert restored_engine.season_rules.kickoff == engine.season_rules.kickoff


def test_legacy_checkpoint_without_kickoff_snapshot_uses_legacy_kickoff(client):
    game_id = new_game(client)
    raw = json.loads(client.post(f'/api/game/checkpoint/{game_id}').json()['checkpoint'])
    raw['rules'].pop('kickoff', None)

    restored = client.post('/api/game/restore', json={'checkpoint': json.dumps(raw)})

    assert restored.status_code == 200, restored.text
    engine = routes.games[restored.json()['game_id']]['engine']
    assert engine.season_rules.kickoff == KickoffConfig()


def test_checkpoint_accepts_known_pre_overtime_rules_hash(client):
    """A pre-#295 checkpoint must restore under its original overtime rules."""
    raw = _legacy_rule_checkpoint(
        client, old_hash='01f00149a7e8673d57cfb3162dfa71bdc579e7c4b974a4367eb5513c3be1568a',
    )

    restored = client.post('/api/game/restore', json={'checkpoint': json.dumps(raw)})

    assert restored.status_code == 200, restored.text
    engine = routes.games[restored.json()['game_id']]['engine']
    rules = engine.get_overtime_rules()
    assert rules.format == OvertimeFormat.MODIFIED_SUDDEN_DEATH
    assert rules.get_format(True) == OvertimeFormat.MODIFIED_SUDDEN_DEATH
    assert rules.get_period_length_minutes(False) == 10.0
    assert rules.get_period_length_minutes(True) == 10.0
    assert rules.get_timeouts(False) == 3
    assert rules.get_timeouts(True) == 3

    engine.state.is_playoff = True
    engine.state.home_score = engine.state.away_score = 14
    engine.start_overtime(coin_toss_winner_is_home=True)
    assert engine.state.time_remaining == 10.0
    assert engine.check_overtime_score(True, True, True) is True


def test_checkpoint_rejects_unknown_rules_hash(client):
    """Rules-hash compatibility is limited to the explicit known old hashes."""
    raw = _legacy_rule_checkpoint(client, old_hash='0' * 64)

    before = set(routes.games)
    restored = client.post('/api/game/restore', json={'checkpoint': json.dumps(raw)})

    assert restored.status_code == 400
    assert set(routes.games) == before


def _legacy_active_overtime_checkpoint(client, *, receiving, winner):
    game_id = new_game(client)
    engine = routes.games[game_id]['engine']
    engine.state.is_overtime = True
    engine.state.quarter = 5
    engine.state.ot_period = 1
    engine.state.ot_coin_toss_resolved = True
    engine.state.ot_coin_toss_winner_is_home = winner
    engine.state.ot_receiving_home = receiving
    engine.state.ot_first_possession_complete = True
    engine.state.ot_first_possession_team_home = None
    raw = json.loads(client.post(f'/api/game/checkpoint/{game_id}').json()['checkpoint'])
    attrs = raw['engine']['attrs']['state']['attrs']
    for field in (
        'ot_first_possession_team_home', 'ot_second_possession_started',
        'ot_second_possession_complete', 'ot_initial_coin_toss_winner_is_home',
        'ot_initial_toss_winner_deferred', 'ot_decision_type', 'ot_choice_team_home',
    ):
        attrs.pop(field, None)
    attrs.pop('ot_receiving_home', None)
    if receiving is not None:
        attrs['ot_receiving_home'] = receiving
    attrs['ot_coin_toss_winner_is_home'] = winner
    attrs['ot_coin_toss_resolved'] = True
    return raw


@pytest.mark.parametrize(
    ('receiving', 'winner', 'expected'),
    [(True, True, True), (False, True, False), (None, True, True), (None, False, False)],
)
def test_legacy_active_overtime_checkpoint_infers_first_possession(
    client, receiving, winner, expected,
):
    """Old active overtime saves identify first possession from the saved toss."""
    raw = _legacy_active_overtime_checkpoint(client, receiving=receiving, winner=winner)

    restored = client.post('/api/game/restore', json={'checkpoint': json.dumps(raw)})

    assert restored.status_code == 200, restored.text
    state = routes.games[restored.json()['game_id']]['engine'].state
    assert state.ot_first_possession_team_home is expected


def test_legacy_active_overtime_checkpoint_rejects_ambiguous_first_possession(client):
    """An active overtime checkpoint cannot silently guess a completed first possession."""
    raw = _legacy_active_overtime_checkpoint(client, receiving=None, winner=None)

    before = set(routes.games)
    restored = client.post('/api/game/restore', json={'checkpoint': json.dumps(raw)})

    assert restored.status_code == 400
    assert 'first possession' in restored.json()['detail'].lower()
    assert set(routes.games) == before


def test_checkpoint_preserves_later_overtime_decision(client):
    """A third-overtime choice survives checkpoint export and restore."""
    game_id = new_game(client)
    engine = routes.games[game_id]['engine']
    engine.state.is_overtime = True
    engine.state.quarter = 7
    engine.state.ot_period = 3
    engine.state.time_remaining = 15
    engine.state.ot_coin_toss_resolved = False
    engine.state.ot_decision_type = 'choice'
    engine.state.ot_choice_team_home = True
    engine.state.ot_coin_toss_winner_is_home = True
    engine.state.ot_initial_coin_toss_winner_is_home = True
    engine.state.ot_initial_toss_winner_deferred = True
    engine.state.ot_first_possession_team_home = True
    checkpoint = client.post(f'/api/game/checkpoint/{game_id}').json()['checkpoint']

    restored = client.post('/api/game/restore', json={'checkpoint': checkpoint})

    assert restored.status_code == 200, restored.text
    state = routes.games[restored.json()['game_id']]['engine'].state
    assert state.ot_coin_toss_resolved is False
    assert state.ot_decision_type == 'choice'
    assert state.ot_choice_team_home is True
    assert state.ot_initial_toss_winner_deferred is True


def test_checkpoint_round_trip_post_toss_pre_kickoff_clears_overtime_pending(client):
    """A resolved toss with a pending kickoff must not reopen the overtime card."""
    game_id = new_game(client)
    game = routes.games[game_id]
    engine = game['engine']
    engine.state.is_overtime = True
    engine.state.quarter = 5
    engine.state.ot_period = 1
    engine.state.time_remaining = 10
    engine.state.ot_coin_toss_resolved = True
    engine.state.ot_coin_toss_winner_is_home = True
    engine.state.ot_receiving_home = True
    engine.state.ot_first_possession_team_home = True
    engine.state.ot_decision_type = None
    engine.state.ot_choice_team_home = None
    game['overtime_pending'] = True
    game['is_kickoff'] = True
    checkpoint = client.post(f'/api/game/checkpoint/{game_id}').json()['checkpoint']

    restored = client.post('/api/game/restore', json={'checkpoint': checkpoint})

    assert restored.status_code == 200, restored.text
    state = restored.json()['game_state']
    assert state['is_overtime'] is True
    assert state['is_kickoff'] is True
    assert state['ot_coin_toss_pending'] is False
    assert state['overtime_pending'] is False


@pytest.mark.parametrize('difficulty', ['easy', 'medium', 'hard'])
def test_checkpoint_restores_full_session_after_registry_loss(client, difficulty):
    game_id = new_game(client, difficulty=difficulty)
    game = routes.games[game_id]
    game['engine'].state.home_score = 17
    game['engine'].state.home_stats.sacks = 3
    game['engine'].state.time_remaining = 3.25
    game['pending_pat'] = True
    game['play_history'] = [{'description': 'not authoritative touchdown prose'}]
    response = client.post(f'/api/game/checkpoint/{game_id}')
    assert response.status_code == 200
    checkpoint = response.json()['checkpoint']
    assert isinstance(checkpoint, str)
    assert str(Path.cwd()) not in checkpoint
    routes.games.pop(game_id)
    restored = client.post('/api/game/restore', json={'checkpoint': checkpoint})
    assert restored.status_code == 200, restored.text
    data = restored.json()
    resumed = routes.games[data['game_id']]
    assert resumed['engine'].state.home_score == 17
    assert resumed['engine'].state.home_stats.sacks == 3
    assert resumed['engine'].state.time_remaining == 3.25
    assert resumed['pending_pat'] is True
    assert data['play_history'] == game['play_history']
    assert data['difficulty'] == difficulty
    # Export -> restore -> export retains canonical payload, aside from session ID/time.
    second = client.post(f"/api/game/checkpoint/{data['game_id']}").json()['checkpoint']
    assert json.loads(second) == json.loads(checkpoint)


def test_checkpoint_without_toss_fields_restores_as_resolved(client):
    """Saves from before the toss screen retain their already-resolved OT state."""
    game_id = new_game(client)
    exported = client.post(f'/api/game/checkpoint/{game_id}').json()['checkpoint']
    payload = json.loads(exported)
    attrs = payload['engine']['attrs']['state']['attrs']
    attrs.pop('ot_coin_toss_resolved')
    attrs.pop('ot_receiving_home')

    restored = client.post('/api/game/restore', json={'checkpoint': json.dumps(payload)})
    assert restored.status_code == 200, restored.text
    state = routes.games[restored.json()['game_id']]['engine'].state
    assert state.ot_coin_toss_resolved is True
    assert state.ot_receiving_home is None


@pytest.mark.parametrize('chart_file', ['offense.csv', 'defense.csv', 'special.csv'])
def test_checkpoint_accepts_chart_data_updates(client, chart_file):
    """Corrected public chart CSVs do not invalidate existing saved games."""
    game_id = new_game(client)
    data = json.loads(client.post(f'/api/game/checkpoint/{game_id}').json()['checkpoint'])
    data['teams']['home']['hashes'][chart_file] = 'a' * 64

    restored = client.post('/api/game/restore', json={'checkpoint': json.dumps(data)})

    assert restored.status_code == 200, restored.text
    resumed = routes.games[restored.json()['game_id']]
    assert resumed['home_team'].id == 'Ironclads'
    assert resumed['home_team'].season == '2026'


def test_checkpoint_team_metadata_change_is_atomic(client):
    """Team identity metadata remains bound to the saved edition."""
    game_id = new_game(client)
    before = set(routes.games)
    exported = client.post(f'/api/game/checkpoint/{game_id}')
    assert exported.status_code == 200
    data = json.loads(exported.json()['checkpoint'])
    data['teams']['home']['hashes']['team.yaml'] = '0' * 64
    response = client.post('/api/game/restore', json={'checkpoint': json.dumps(data)})
    assert response.status_code == 400
    assert set(routes.games) == before


def test_checkpoint_rejects_malformed_chart_hash(client):
    """Chart updates still require a well-formed SHA-256 identity entry."""
    game_id = new_game(client)
    before = set(routes.games)
    data = json.loads(client.post(f'/api/game/checkpoint/{game_id}').json()['checkpoint'])
    data['teams']['home']['hashes']['offense.csv'] = 'not-a-sha256'

    response = client.post('/api/game/restore', json={'checkpoint': json.dumps(data)})

    assert response.status_code == 400
    assert set(routes.games) == before


def test_checkpoint_rejects_malformed_roster_hash(client):
    """Narration roster updates still require a well-formed SHA-256 identity entry."""
    game_id = new_game(client)
    before = set(routes.games)
    data = json.loads(client.post(f'/api/game/checkpoint/{game_id}').json()['checkpoint'])
    data['teams']['home']['hashes']['roster.json'] = 'not-a-sha256'

    response = client.post('/api/game/restore', json={'checkpoint': json.dumps(data)})

    assert response.status_code == 400
    assert set(routes.games) == before


def test_checkpoint_accepts_roster_narration_update(client, tmp_path, monkeypatch):
    """Narration-only roster metadata updates do not invalidate existing saves (#352)."""
    from paydirt.commentary import clear_roster_cache, get_roster

    source = Path(routes.SEASONS_DIR) / '2026'
    season_dir = tmp_path / '2031'
    shutil.copytree(source, season_dir)
    rules = season_dir / '2031.yaml'
    rules.write_text((season_dir / '2026.yaml').read_text().replace('2026', '2031'))
    (season_dir / '2026.yaml').unlink()
    monkeypatch.setattr(routes, 'get_all_season_paths', lambda: [tmp_path])
    game_id = new_game(client, season='2031')
    checkpoint = client.post(f'/api/game/checkpoint/{game_id}').json()['checkpoint']
    team_dir = str(season_dir / 'Ironclads')
    assert get_roster('Ironclads', team_dir).usage == {}

    roster_path = season_dir / 'Ironclads' / 'roster.json'
    roster = json.loads(roster_path.read_text())
    roster['usage'] = {'rb': {'Walter Payton': 1.0}}
    roster_path.write_text(json.dumps(roster))

    try:
        restored = client.post('/api/game/restore', json={'checkpoint': checkpoint})
        assert restored.status_code == 200, restored.text
        resumed = routes.games[restored.json()['game_id']]
        assert resumed['home_team'].id == 'Ironclads'
        assert resumed['home_team'].season == '2031'
        assert get_roster('Ironclads', team_dir).usage == {'rb': {'Walter Payton': 1.0}}
    finally:
        clear_roster_cache()


def test_checkpoint_restore_evicts_stale_roster_cache(client, tmp_path, monkeypatch):
    """Restore reloads narration metadata even when the saved hash matches (#352)."""
    from paydirt.commentary import clear_roster_cache, get_roster

    source = Path(routes.SEASONS_DIR) / '2026'
    season_dir = tmp_path / '2031'
    shutil.copytree(source, season_dir)
    rules = season_dir / '2031.yaml'
    rules.write_text((season_dir / '2026.yaml').read_text().replace('2026', '2031'))
    (season_dir / '2026.yaml').unlink()
    monkeypatch.setattr(routes, 'get_all_season_paths', lambda: [tmp_path])
    game_id = new_game(client, season='2031')
    checkpoint = client.post(f'/api/game/checkpoint/{game_id}').json()['checkpoint']
    team_dir = str(season_dir / 'Ironclads')
    roster_path = season_dir / 'Ironclads' / 'roster.json'
    current = roster_path.read_text()

    try:
        roster = json.loads(current)
        roster['rb'] = ['Stale Runner']
        roster_path.write_text(json.dumps(roster))
        assert get_roster('Ironclads', team_dir).rb == ['Stale Runner']
        roster_path.write_text(current)

        restored = client.post('/api/game/restore', json={'checkpoint': checkpoint})
        assert restored.status_code == 200, restored.text
        assert 'Stale Runner' not in get_roster('Ironclads', team_dir).rb
    finally:
        clear_roster_cache()


def test_checkpoint_chart_file_change_restores_but_metadata_change_rejects(
    client, tmp_path, monkeypatch,
):
    """Changed chart bytes resume while changed metadata fails atomically."""
    source = Path(routes.SEASONS_DIR) / '2026'
    season_dir = tmp_path / '2031'
    shutil.copytree(source, season_dir)
    rules = season_dir / '2031.yaml'
    rules.write_text((season_dir / '2026.yaml').read_text().replace('2026', '2031'))
    (season_dir / '2026.yaml').unlink()
    monkeypatch.setattr(routes, 'get_all_season_paths', lambda: [tmp_path])
    game_id = new_game(client, season='2031')
    checkpoint = client.post(f'/api/game/checkpoint/{game_id}').json()['checkpoint']

    chart_path = season_dir / 'Thunderhawks' / 'offense.csv'
    chart_path.write_text(chart_path.read_text() + '\n')
    restored = client.post('/api/game/restore', json={'checkpoint': checkpoint})
    assert restored.status_code == 200, restored.text

    metadata_path = season_dir / 'Ironclads' / 'team.yaml'
    metadata_path.write_text(metadata_path.read_text() + '\n')
    before = set(routes.games)
    rejected = client.post('/api/game/restore', json={'checkpoint': checkpoint})
    assert rejected.status_code == 400
    assert set(routes.games) == before


@pytest.mark.parametrize('play_as_home', [True, False])
def test_checkpoint_chart_update_rebuilds_medium_run_bias(client, play_as_home):
    """Medium AI run bias is recomputed from the current chart after restore."""
    game_id = new_game(client, difficulty='medium', play_as_home=play_as_home)
    game = routes.games[game_id]
    expected = game['ai']._run_bias
    game['ai']._run_bias = expected + 1.0
    data = json.loads(client.post(f'/api/game/checkpoint/{game_id}').json()['checkpoint'])
    data['teams']['home']['hashes']['offense.csv'] = 'b' * 64

    restored = client.post('/api/game/restore', json={'checkpoint': json.dumps(data)})

    assert restored.status_code == 200, restored.text
    resumed = routes.games[restored.json()['game_id']]
    assert resumed['ai']._run_bias == expected


def test_checkpoint_chart_update_rebuilds_hard_ai_analysis(client):
    """Hard AI caches cannot preserve analysis from superseded chart bytes."""
    game_id = new_game(client, difficulty='hard')
    ai = routes.games[game_id]['ai']
    ai.opponent_model.record_opponent_play(1, 10, 'run', 5, is_pass=False)
    opponent_model = ai.opponent_model.to_dict()
    fresh_play = ai.team_analyzer.suggest_play(1, 10)['recommended_play']
    fresh_weights = ai.offense_strategy.weights(1, 10, [], True)
    stats_cache = ai.team_analyzer.offense._stats_cache
    wrong_play = next(
        name for name in stats_cache
        if name != fresh_play and ai.team_analyzer.offense.PLAY_TYPE_MAP.get(name) == 'pass'
    )
    for name, stats in list(stats_cache.items()):
        stats_cache[name] = replace(
            stats, success_rate=100.0 if name == wrong_play else 0.0,
        )
    stale_play = min(fresh_weights, key=fresh_weights.get)
    ai.offense_strategy._score_cache[(1, 10)] = {
        play: 10.0 if play == stale_play else 0.0 for play in fresh_weights
    }
    data = json.loads(client.post(f'/api/game/checkpoint/{game_id}').json()['checkpoint'])
    data['teams']['home']['hashes']['offense.csv'] = 'c' * 64

    restored = client.post('/api/game/restore', json={'checkpoint': json.dumps(data)})

    assert restored.status_code == 200, restored.text
    resumed = routes.games[restored.json()['game_id']]['ai']
    assert resumed.team_analyzer.suggest_play(1, 10)['recommended_play'] == fresh_play
    assert resumed.offense_strategy.weights(1, 10, [], True) == fresh_weights
    assert resumed.opponent_model.to_dict() == opponent_model


@pytest.mark.parametrize('payload', ['{}', 'null', '{', '{"version":999}', 'NaN'])
def test_invalid_checkpoint_rejected_without_mutation(client, payload):
    before = set(routes.games)
    response = client.post('/api/game/restore', json={'checkpoint': payload})
    assert response.status_code == 400
    assert set(routes.games) == before


def test_cross_year_same_franchise_preserves_control_and_rules(client, tmp_path, monkeypatch):
    source = Path(routes.SEASONS_DIR) / '2026'
    for year in ['2030', '2031']:
        dest = tmp_path / year
        shutil.copytree(source, dest)
        rules = dest / '2026.yaml'
        (dest / f'{year}.yaml').write_text(rules.read_text().replace('2026', year))
        rules.unlink()
    monkeypatch.setattr(routes, 'get_all_season_paths', lambda: [tmp_path])
    response = client.post('/api/game/new', json={
        'season': '2030', 'player_season': '2030', 'opponent_season': '2031',
        'player_team': 'Ironclads', 'opponent_team': 'Ironclads', 'play_as_home': False,
    })
    assert response.status_code == 200, response.text
    data = response.json()
    state = data['game_state']
    assert state['human_is_home'] is False
    assert state['home_team']['edition_id'] == '2031/Ironclads'
    assert state['away_team']['edition_id'] == '2030/Ironclads'
    assert state['season'] == '2031'
    assert routes.games[data['game_id']]['engine'].season_rules.season == 2031
    exported = client.post(f"/api/game/checkpoint/{data['game_id']}")
    assert exported.status_code == 200
    restored = client.post('/api/game/restore', json=exported.json())
    assert restored.status_code == 200, restored.text
    assert restored.json()['game_state']['human_is_home'] is False
    assert restored.json()['game_state']['away_team']['edition_id'] == '2030/Ironclads'


def test_ordinary_same_year_control_still_works(client):
    game_id = new_game(client, play_as_home=False)
    assert routes.games[game_id]['home_team'].id == 'Thunderhawks'


def test_missing_required_state_field_is_rejected(client):
    game_id = new_game(client)
    payload = json.loads(client.post(f'/api/game/checkpoint/{game_id}').json()['checkpoint'])
    del payload['engine']['attrs']['state']['attrs']['home_score']
    before = set(routes.games)
    response = client.post('/api/game/restore', json={'checkpoint': json.dumps(payload)})
    assert response.status_code == 400
    assert set(routes.games) == before


def test_pending_interception_checkpoint_continues_decision(client):
    from unittest.mock import patch

    from paydirt.play_resolver import PenaltyChoice, PlayResult, ResultType
    game_id = new_game(client, player_end_zone_interception_policy='ask')
    engine = routes.games[game_id]['engine']
    engine.state.is_home_possession = False
    engine.state.ball_position = 90
    result = PlayResult(result_type=ResultType.INTERCEPTION, yards=14, turnover=True, raw_result='INT 14')
    with patch('paydirt.game_engine.resolve_play_with_penalties', return_value=PenaltyChoice(play_result=result)):
        played = client.post('/api/game/execute', json={'game_id': game_id, 'player_play': 'A', 'cpu_play': '6'})
    assert played.status_code == 200
    assert played.json()['result']['pending_end_zone_interception_return_decision']
    exported = client.post(f'/api/game/checkpoint/{game_id}')
    assert exported.status_code == 200, exported.text
    restored = client.post('/api/game/restore', json=exported.json())
    assert restored.status_code == 200, restored.text
    resumed = routes.games[restored.json()['game_id']]['engine']
    pending = restored.json()['pending_result']
    assert pending['pending_end_zone_interception_return_decision'] is True
    assert pending['int_catch_depth'] == played.json()['result']['int_catch_depth']
    assert pending['int_return_team'] == played.json()['result']['int_return_team']
    assert resumed.has_pending_end_zone_interception
    assert resumed.state.is_home_possession is False
    original = engine.apply_end_zone_interception_return_decision(engine._last_play_outcome, False)
    continued = resumed.apply_end_zone_interception_return_decision(resumed._last_play_outcome, False)
    assert continued.description == original.description
    assert resumed.state.ball_position == engine.state.ball_position
    assert resumed.state.is_home_possession == engine.state.is_home_possession


def test_checkpoint_cannot_replace_bound_chart_with_other_side(client):
    game_id = new_game(client)
    data = json.loads(client.post(f'/api/game/checkpoint/{game_id}').json()['checkpoint'])
    data['engine']['attrs']['state']['attrs']['home_chart'] = {'ref': 'away'}
    response = client.post('/api/game/restore', json={'checkpoint': json.dumps(data)})
    assert response.status_code == 400


def test_worker_checkpoint_transport_matches_http(client):
    import asyncio

    from browser_bridge import dispatch_json
    game_id = new_game(client, difficulty='hard')
    exported = json.loads(asyncio.run(dispatch_json(json.dumps({
        'method': 'POST', 'path': f'/api/game/checkpoint/{game_id}',
    }))))
    assert exported['status'] == 200
    restored = json.loads(asyncio.run(dispatch_json(json.dumps({
        'method': 'POST', 'path': '/api/game/restore',
        'body': json.dumps(exported['body']),
    }))))
    assert restored['status'] == 200
    assert restored['body']['game_state']['home_team']['edition_id'] == '2026/Ironclads'


@pytest.mark.parametrize('field,value', [('untimed_down_pending', 'false'), ('is_playoff', 1),
                                         ('scoring_plays', {'bad': True})])
def test_checkpoint_rejects_wrong_engine_field_types(client, field, value):
    game_id = new_game(client)
    data = json.loads(client.post(f'/api/game/checkpoint/{game_id}').json()['checkpoint'])
    data['engine']['attrs']['state']['attrs'][field] = value
    before = set(routes.games)
    response = client.post('/api/game/restore', json={'checkpoint': json.dumps(data)})
    assert response.status_code == 400
    assert set(routes.games) == before


def test_checkpoint_without_try_outcome_fields_still_restores(client):
    """Checkpoints written before AUD-034 omit the try fields on scoring plays."""
    game_id = new_game(client)
    engine = routes.games[game_id]['engine']
    from paydirt.game_state import ScoringPlay
    engine.state.scoring_plays.append(ScoringPlay(
        quarter=1, time_remaining=100.0, team='AAA', is_home_team=True,
        play_type='TD', description='Synthetic touchdown', points=6,
    ))
    checkpoint = client.post(f'/api/game/checkpoint/{game_id}').json()['checkpoint']
    data = json.loads(checkpoint)
    attrs = data['engine']['attrs']['state']['attrs']['scoring_plays']['sequence'][0]['attrs']
    attrs.pop('try_result')
    attrs.pop('try_kind')
    response = client.post('/api/game/restore', json={'checkpoint': json.dumps(data)})
    assert response.status_code == 200, response.text
    restored = routes.games[response.json()['game_id']]
    play = restored['engine'].state.scoring_plays[0]
    assert (play.try_result, play.try_kind) == ('', '')


def test_checkpoint_without_pending_fumble_facts_still_restores(client):
    """Checkpoints written before RULE-034 omit pending_fumble_facts from plays."""
    game_id = new_game(client)
    engine = routes.games[game_id]['engine']
    from paydirt.game_state import PlayOutcome
    from paydirt.play_resolver import (
        DefenseType,
        PlayResult,
        PlayType,
        ResultType,
    )
    engine.play_log.append(PlayOutcome(
        play_type=PlayType.MEDIUM_PASS, defense_type=DefenseType.STANDARD,
        result=PlayResult(result_type=ResultType.YARDS, yards=4),
        description='Synthetic logged play',
    ))
    checkpoint = client.post(f'/api/game/checkpoint/{game_id}').json()['checkpoint']
    data = json.loads(checkpoint)
    play_log = data['engine']['attrs']['play_log']['sequence']
    assert play_log
    for record in play_log:
        record['attrs'].pop('pending_fumble_facts')
    response = client.post('/api/game/restore', json={'checkpoint': json.dumps(data)})
    assert response.status_code == 200, response.text
    restored = routes.games[response.json()['game_id']]
    assert restored['engine'].play_log[-1].pending_fumble_facts is None


def test_checkpoint_without_fumble_end_zone_fields_still_restores(client):
    """Checkpoints written before end-line fumble depth reuse omit both fields."""
    from paydirt.game_state import PlayOutcome
    from paydirt.play_resolver import (
        DefenseType,
        PlayResult,
        PlayType,
        ResultType,
    )

    game_id = new_game(client)
    engine = routes.games[game_id]['engine']
    result = PlayResult(
        result_type=ResultType.FUMBLE,
        yards=20,
        fumble_recovery_roll=20,
        fumble_recovered=True,
        fumble_resolved=True,
    )
    engine.play_log.append(PlayOutcome(
        play_type=PlayType.MEDIUM_PASS, defense_type=DefenseType.STANDARD,
        result=result, description='Synthetic logged fumble',
    ))
    checkpoint = client.post(f'/api/game/checkpoint/{game_id}').json()['checkpoint']
    data = json.loads(checkpoint)
    result_records = []
    stack = [data['engine']['attrs']['play_log']['sequence'][-1]['attrs']['result']]
    while stack:
        node = stack.pop()
        if isinstance(node, dict):
            if node.get('record') == 'paydirt.play_resolver.PlayResult':
                result_records.append(node['attrs'])
            stack.extend(node.values())
        elif isinstance(node, list):
            stack.extend(node)
    assert result_records
    for attrs in result_records:
        attrs.pop('fumble_end_zone_depth')
        attrs.pop('fumble_end_zone_roll')
    response = client.post('/api/game/restore', json={'checkpoint': json.dumps(data)})
    assert response.status_code == 200, response.text
    restored = routes.games[response.json()['game_id']]
    restored_result = restored['engine'].play_log[-1].result
    assert restored_result.fumble_end_zone_depth == 0
    assert restored_result.fumble_end_zone_roll == ''


def test_checkpoint_without_designation_fields_restores_unmodified(client):
    """Checkpoints written before designation preservation omit both pace flags."""
    from paydirt.game_state import PlayOutcome
    from paydirt.play_resolver import (
        DefenseType,
        PlayResult,
        PlayType,
        ResultType,
    )

    game_id = new_game(client)
    engine = routes.games[game_id]['engine']
    engine.play_log.append(PlayOutcome(
        play_type=PlayType.MEDIUM_PASS, defense_type=DefenseType.STANDARD,
        result=PlayResult(result_type=ResultType.YARDS, yards=3),
        out_of_bounds_designation=True,
        description='Synthetic designated play',
    ))
    checkpoint = client.post(f'/api/game/checkpoint/{game_id}').json()['checkpoint']
    data = json.loads(checkpoint)
    for record in data['engine']['attrs']['play_log']['sequence']:
        record['attrs'].pop('out_of_bounds_designation')
        record['attrs'].pop('in_bounds_designation')
    response = client.post('/api/game/restore', json={'checkpoint': json.dumps(data)})
    assert response.status_code == 200, response.text
    restored = routes.games[response.json()['game_id']]
    play = restored['engine'].play_log[-1]
    assert play.out_of_bounds_designation is False
    assert play.in_bounds_designation is False


def test_checkpoint_without_retained_play_trace_restores_false(client):
    """Checkpoints written before #353 omit retained_play_trace from plays."""
    from paydirt.game_state import PlayOutcome
    from paydirt.play_resolver import (
        DefenseType,
        PlayResult,
        PlayType,
        ResultType,
    )

    game_id = new_game(client)
    engine = routes.games[game_id]['engine']
    engine.play_log.append(PlayOutcome(
        play_type=PlayType.KICKOFF, defense_type=DefenseType.STANDARD,
        result=PlayResult(result_type=ResultType.YARDS, yards=40),
        retained_play_trace=True,
        description='Synthetic logged kickoff',
    ))
    engine._last_play_outcome = PlayOutcome(
        play_type=PlayType.KICKOFF, defense_type=DefenseType.STANDARD,
        result=PlayResult(result_type=ResultType.YARDS, yards=40),
        retained_play_trace=True,
        description='Synthetic pending kickoff',
    )
    checkpoint = client.post(f'/api/game/checkpoint/{game_id}').json()['checkpoint']
    data = json.loads(checkpoint)
    stack = [data]
    while stack:
        node = stack.pop()
        if isinstance(node, dict):
            if node.get('record') == 'paydirt.game_state.PlayOutcome':
                node['attrs'].pop('retained_play_trace')
            stack.extend(node.values())
        elif isinstance(node, list):
            stack.extend(node)
    response = client.post('/api/game/restore', json={'checkpoint': json.dumps(data)})
    assert response.status_code == 200, response.text
    restored = routes.games[response.json()['game_id']]['engine']
    assert restored.play_log[-1].retained_play_trace is False
    assert restored._last_play_outcome.retained_play_trace is False


def test_checkpoint_preserves_pending_designation_fields(client):
    """A pending designated play keeps its pace flags across a checkpoint."""
    from paydirt.game_state import PlayOutcome
    from paydirt.play_resolver import (
        DefenseType,
        PlayResult,
        PlayType,
        ResultType,
    )

    game_id = new_game(client)
    engine = routes.games[game_id]['engine']
    engine._last_play_outcome = PlayOutcome(
        play_type=PlayType.MEDIUM_PASS, defense_type=DefenseType.STANDARD,
        result=PlayResult(result_type=ResultType.YARDS, yards=3),
        out_of_bounds_designation=True,
        description='Synthetic pending designated play',
    )
    checkpoint = client.post(f'/api/game/checkpoint/{game_id}').json()['checkpoint']
    response = client.post('/api/game/restore', json={'checkpoint': checkpoint})
    assert response.status_code == 200, response.text
    restored = routes.games[response.json()['game_id']]['engine']._last_play_outcome
    assert restored.out_of_bounds_designation is True
    assert restored.in_bounds_designation is False


def test_checkpoint_preserves_pending_fumble_facts(client):
    """A pending snap fumble keeps its resolved recovery across a checkpoint."""
    from tests.test_rule034_fumble_recovery_before_choice import pending_punt_foul
    _, pending = pending_punt_foul("F - 10", rolls=[10, 11, 20])
    assert pending.pending_fumble_facts is not None
    game_id = new_game(client)
    engine = routes.games[game_id]['engine']
    engine.play_log.append(pending)
    checkpoint = client.post(f'/api/game/checkpoint/{game_id}').json()['checkpoint']
    restored = client.post('/api/game/restore', json={'checkpoint': checkpoint})
    assert restored.status_code == 200, restored.text
    resumed = routes.games[restored.json()['game_id']]['engine']
    facts = resumed.play_log[-1].pending_fumble_facts
    assert facts is not None
    assert facts.recovery_roll == 20
    assert facts.offense_recovers is True
    assert facts.ball_position == pending.pending_fumble_facts.ball_position


def _pending_fumble_outcome(random_state, post_random_state):
    from paydirt.game_state import PendingFumbleFacts, PlayOutcome
    from paydirt.play_resolver import DefenseType, PlayResult, PlayType, ResultType

    facts = PendingFumbleFacts(
        recovery_roll=20,
        offense_recovers=True,
        possession_home=True,
        ball_position=12,
        down=2,
        yards_to_go=4,
        touchdown=False,
        safety=False,
        turnover_on_downs=False,
        home_score=7,
        away_score=0,
        preview='Snap fumble (F - 10): HOME recovers',
        random_state=random_state,
        post_random_state=post_random_state,
    )
    return facts, PlayOutcome(
        play_type=PlayType.PUNT, defense_type=DefenseType.STANDARD,
        result=PlayResult(result_type=ResultType.FUMBLE, yards=-10),
        pending_fumble_facts=facts,
    )


def test_checkpoint_without_post_random_state_still_restores(client):
    """Checkpoints written before post-recovery RNG capture omit the new field."""
    import random

    game_id = new_game(client)
    engine = routes.games[game_id]['engine']
    facts, outcome = _pending_fumble_outcome(
        random.Random(123).getstate(), random.Random(456).getstate(),
    )
    engine.play_log.append(outcome)
    checkpoint = client.post(f'/api/game/checkpoint/{game_id}').json()['checkpoint']
    data = json.loads(checkpoint)
    fumble_records = []
    stack = [data['engine']['attrs']['play_log']['sequence'][-1]]
    while stack:
        node = stack.pop()
        if isinstance(node, dict):
            if node.get('record') == 'paydirt.game_state.PendingFumbleFacts':
                fumble_records.append(node['attrs'])
            stack.extend(node.values())
        elif isinstance(node, list):
            stack.extend(node)
    assert fumble_records
    for attrs in fumble_records:
        attrs.pop('post_random_state')
    response = client.post('/api/game/restore', json={'checkpoint': json.dumps(data)})
    assert response.status_code == 200, response.text
    restored = routes.games[response.json()['game_id']]['engine'].play_log[-1]
    assert restored.pending_fumble_facts is not None
    assert restored.pending_fumble_facts.post_random_state is None
    assert restored.pending_fumble_facts.random_state == facts.random_state


def test_checkpoint_preserves_pending_fumble_post_random_state(client):
    """Pending fumble facts retain both the pre-choice and post-recovery RNG states."""
    import random

    game_id = new_game(client)
    engine = routes.games[game_id]['engine']
    facts, outcome = _pending_fumble_outcome(
        random.Random(123).getstate(), random.Random(456).getstate(),
    )
    engine.play_log.append(outcome)
    checkpoint = client.post(f'/api/game/checkpoint/{game_id}').json()['checkpoint']
    response = client.post('/api/game/restore', json={'checkpoint': checkpoint})
    assert response.status_code == 200, response.text
    restored = routes.games[response.json()['game_id']]['engine'].play_log[-1]
    assert restored.pending_fumble_facts is not None
    assert restored.pending_fumble_facts.random_state == facts.random_state
    assert restored.pending_fumble_facts.post_random_state == facts.post_random_state


def test_checkpoint_serializes_retained_return_chain(client):
    from paydirt.game_engine import ReturnChain
    from paydirt.play_resolver import PlayResult, ResultType
    game_id = new_game(client)
    result = PlayResult(result_type=ResultType.YARDS, yards=4)
    result.int_return_chain = ReturnChain(first_roll=26, first_cell="4", possession_home=True, spot=24)
    routes.games[game_id]['return_chain_test'] = result
    exported = client.post(f'/api/game/checkpoint/{game_id}')
    assert exported.status_code == 200, exported.text
    restored = client.post('/api/game/restore', json=exported.json())
    assert restored.status_code == 200, restored.text
    retained = routes.games[restored.json()['game_id']]['return_chain_test']
    assert type(retained.int_return_chain) is ReturnChain


def test_checkpoint_without_return_chain_resolution_fields_still_restores(client):
    """Checkpoints written before #354 omit the resolving roll and raw return spot."""
    from paydirt.game_engine import ReturnChain
    from paydirt.play_resolver import PlayResult, ResultType
    game_id = new_game(client)
    result = PlayResult(result_type=ResultType.YARDS, yards=4)
    result.int_return_chain = ReturnChain(
        first_roll=26, first_cell="4", possession_home=True, spot=24,
        resolved_roll=22, raw_spot=29,
    )
    routes.games[game_id]['return_chain_test'] = result
    exported = client.post(f'/api/game/checkpoint/{game_id}')
    assert exported.status_code == 200, exported.text
    data = json.loads(exported.json()['checkpoint'])
    chains = []
    stack = [data]
    while stack:
        node = stack.pop()
        if isinstance(node, dict):
            if node.get('record') == 'paydirt.game_engine.ReturnChain':
                chains.append(node['attrs'])
            stack.extend(node.values())
        elif isinstance(node, list):
            stack.extend(node)
    assert chains
    for attrs in chains:
        attrs.pop('resolved_roll')
        attrs.pop('raw_spot')

    restored = client.post('/api/game/restore', json={'checkpoint': json.dumps(data)})
    assert restored.status_code == 200, restored.text
    retained = routes.games[restored.json()['game_id']]['return_chain_test']
    assert retained.int_return_chain.resolved_roll is None
    assert retained.int_return_chain.raw_spot is None
    assert retained.int_return_chain.resolving_roll == 26


def test_checkpoint_never_embeds_unbound_chart_objects(client):
    import copy
    game_id = new_game(client, difficulty='hard')
    game = routes.games[game_id]
    game['ai'].team_analyzer = copy.deepcopy(game['ai'].team_analyzer)
    response = client.post(f'/api/game/checkpoint/{game_id}')
    assert response.status_code == 400
    assert 'offense.csv' not in response.text
    assert str(Path.cwd()) not in response.text


def test_checkpoint_response_exposes_effective_rules_year(client, tmp_path, monkeypatch):
    game_id = new_game(client)
    rules_dir = tmp_path / '2030'
    rules_dir.mkdir()
    (rules_dir / '2030.yaml').write_text((Path(routes.SEASONS_DIR) / '2026' / '2026.yaml').read_text().replace('2026', '2030'))
    monkeypatch.setattr(routes, 'get_all_season_paths', lambda: [tmp_path, Path(routes.SEASONS_DIR)])
    routes.games[game_id]['engine'].season_rules = routes.load_season_rules(rules_dir)
    response = client.get(f'/api/game/state/{game_id}')
    assert response.json()['rules_season'] == '2030'
    exported = client.post(f'/api/game/checkpoint/{game_id}')
    restored = client.post('/api/game/restore', json=exported.json())
    assert restored.status_code == 200
    assert restored.json()['game_state']['rules_season'] == '2030'


def test_restore_exposes_authoritative_pending_penalty_preview(client):
    from paydirt.play_resolver import PenaltyChoice, PenaltyOption, PlayResult, ResultType
    game_id = new_game(client)
    engine = routes.games[game_id]['engine']
    from paydirt.game_state import PlayOutcome
    from paydirt.play_resolver import DefenseType, PlayType
    outcome = PlayOutcome(play_type=next(iter(PlayType)), defense_type=next(iter(DefenseType)),
        result=PlayResult(result_type=ResultType.YARDS, yards=4), yards_gained=4, description='Synthetic retained play')
    outcome.pending_penalty_decision = True
    outcome.penalty_choice = PenaltyChoice(play_result=PlayResult(result_type=ResultType.YARDS, yards=4), offended_team='offense',
        penalty_options=[PenaltyOption(penalty_type='D', raw_result='D 5', yards=5, description='Synthetic foul')])
    engine._last_play_outcome = outcome
    exported = client.post(f'/api/game/checkpoint/{game_id}')
    assert exported.status_code == 200, exported.text
    restored = client.post('/api/game/restore', json=exported.json())
    assert restored.status_code == 200, restored.text
    pending = restored.json()['pending_result']
    assert pending['pending_penalty_decision'] is True
    assert pending['description'] == 'Synthetic retained play'
    assert pending['penalty_choice']['offended_team'] == 'offense'
    assert pending['penalty_choice']['penalty_options'][0]['yards'] == 5


def test_restore_without_pending_choice_has_no_pending_result(client):
    game_id = new_game(client)
    exported = client.post(f'/api/game/checkpoint/{game_id}')
    restored = client.post('/api/game/restore', json=exported.json())
    assert restored.status_code == 200
    assert restored.json()['pending_result'] is None


def test_punt_checkpoint_restores_numeric_preplay_position_and_next_offense(client):
    import random
    game_id = new_game(client)
    game = routes.games[game_id]
    state = game['engine'].state
    state.is_home_possession = False
    state.ball_position = 11
    state.down = 4
    state.yards_to_go = 7
    random_state = random.getstate()
    try:
        random.seed(8306)
        played = client.post('/api/game/execute', json={
            'game_id': game_id, 'player_play': 'A', 'cpu_play': 'P'})
    finally:
        random.setstate(random_state)
    assert played.status_code == 200, played.text
    assert not played.json()['result'].get('pending_penalty_decision')
    assert played.json()['game_state']['player_offense'] is True
    assert game['engine'].play_log[-1].field_position_before == 11
    exported = client.post(f'/api/game/checkpoint/{game_id}')
    assert exported.status_code == 200, exported.text
    restored = client.post('/api/game/restore', json=exported.json())
    assert restored.status_code == 200, restored.text
    assert restored.json()['game_state']['player_offense'] is True
    assert restored.json()['game_state']['down'] == 1
    resumed = routes.games[restored.json()['game_id']]
    assert resumed['engine'].play_log[-1].field_position_before == 11
    assert resumed['engine'].state.ball_position == state.ball_position


@pytest.mark.parametrize('position', [0, 11, 100, -1, 101, True, 11.5, None, {}])
def test_legacy_numeric_outcome_positions_are_bounded_and_not_coerced(client, position):
    from paydirt.game_state import DefenseType, PlayOutcome, PlayType
    from paydirt.play_resolver import PlayResult, ResultType
    game_id = new_game(client)
    outcome = PlayOutcome(play_type=PlayType.PUNT, defense_type=DefenseType.STANDARD,
                          result=PlayResult(result_type=ResultType.YARDS),
                          field_position_before=position)
    routes.games[game_id]['engine'].play_log.append(outcome)
    exported = client.post(f'/api/game/checkpoint/{game_id}')
    assert exported.status_code == 200, exported.text
    before = set(routes.games)
    restored = client.post('/api/game/restore', json=exported.json())
    valid = type(position) is int and 0 <= position <= 100
    assert restored.status_code == (200 if valid else 400), restored.text
    if not valid:
        assert set(routes.games) == before


@pytest.mark.parametrize('chart_yards', [1, 45])
@pytest.mark.parametrize('accept', [False, True])
def test_pending_field_goal_penalty_checkpoint_preserves_decision_context(client, chart_yards, accept):
    from unittest.mock import patch

    from paydirt.play_resolver import FieldGoalResult, PenaltyOption
    game_id = new_game(client)
    engine = routes.games[game_id]['engine']
    state = engine.state
    state.is_home_possession = False
    state.ball_position, state.down, state.yards_to_go = 83, 2, 10
    state.quarter, state.time_remaining = 2, 9 / 60
    result = FieldGoalResult(dice_roll=15, dice_desc='synthetic roll', raw_result=str(chart_yards),
                            chart_yards=chart_yards, is_penalty=True,
                            penalty_options=[PenaltyOption('OFF', 'OFF 5', 5, 'Synthetic foul')],
                            offsetting=False, offended_team='defense', reroll_log=[])
    with patch('paydirt.game_engine.resolve_field_goal_with_penalties', return_value=result):
        played = client.post('/api/game/execute', json={
            'game_id':game_id, 'player_play':'A', 'cpu_play':'F'})
    assert played.status_code == 200, played.text
    assert played.json()['result']['pending_penalty_decision'] is True
    exported = client.post(f'/api/game/checkpoint/{game_id}')
    assert exported.status_code == 200, exported.text
    restored = client.post('/api/game/restore', json=exported.json())
    assert restored.status_code == 200, restored.text
    assert restored.json()['pending_result']['pending_penalty_decision'] is True
    resumed = routes.games[restored.json()['game_id']]['engine']
    for field in ['_fg_distance_to_goal', '_fg_statistical_distance', '_fg_spot_of_hold',
                  '_fg_ball_pos_before', '_fg_ytg_before']:
        assert getattr(resumed._last_play_outcome, field) == getattr(engine._last_play_outcome, field)
    with patch('paydirt.game_engine.random.uniform', return_value=5):
        responses = [client.post('/api/game/penalty-decision', json={
            'game_id':identity,'accept_penalty':accept,'penalty_index':0})
            for identity in [game_id, restored.json()['game_id']]]
    for response in responses:
        assert response.status_code == 200, response.text
        assert not response.json()['result'].get('pending_penalty_decision')
    for key in ['home_score','away_score','time_remaining','field_position','down','yards_to_go','possession']:
        assert responses[0].json()['game_state'][key] == responses[1].json()['game_state'][key]


@pytest.mark.parametrize('field', ['_fg_distance_to_goal','_fg_statistical_distance',
                                  '_fg_spot_of_hold','_fg_ball_pos_before','_fg_ytg_before'])
@pytest.mark.parametrize('value', [True, 3.5, '17', None, {}])
def test_checkpoint_field_goal_context_rejects_noninteger_values(client, field, value):
    from paydirt.game_state import DefenseType, PlayOutcome, PlayType
    from paydirt.play_resolver import PlayResult, ResultType
    game_id = new_game(client)
    outcome = PlayOutcome(play_type=PlayType.FIELD_GOAL, defense_type=DefenseType.STANDARD,
                          result=PlayResult(result_type=ResultType.YARDS))
    setattr(outcome, field, value)
    routes.games[game_id]['engine'].play_log.append(outcome)
    exported = client.post(f'/api/game/checkpoint/{game_id}')
    before = set(routes.games)
    restored = client.post('/api/game/restore', json=exported.json())
    assert restored.status_code == 400
    assert set(routes.games) == before



def test_kicking_checkpoint_counts_and_absent_legacy_coverage(client):
    game_id = new_game(client)
    stats = routes.games[game_id]['engine'].state.home_stats
    stats._offensive_attempt_stats['passing_attempts'] = 3
    stats._offensive_attempt_stats['passing_completions'] = 2
    stats._field_goal_stats['field_goals_attempted'] = 1
    stats._field_goal_stats['field_goals_30_39_attempted'] = 1
    checkpoint = client.post(f'/api/game/checkpoint/{game_id}').json()['checkpoint']
    response = client.post('/api/game/restore', json={'checkpoint': checkpoint})
    assert response.status_code == 200, response.text
    restored = routes.games[response.json()['game_id']]['engine']
    assert restored.state.home_stats._field_goal_stats == stats._field_goal_stats
    assert restored.state.home_stats._offensive_attempt_stats == stats._offensive_attempt_stats
    data = json.loads(checkpoint)
    def remove_extra(value):
        if isinstance(value, dict):
            if value.get('record') == 'paydirt.game_state.TeamStats':
                value['attrs'].pop('_field_goal_stats', None)
                value['attrs'].pop('_offensive_attempt_stats', None)
            for child in value.values(): remove_extra(child)
        elif isinstance(value, list):
            for child in value: remove_extra(child)
    remove_extra(data)
    legacy = client.post('/api/game/restore', json={'checkpoint': json.dumps(data)})
    assert legacy.status_code == 200, legacy.text
    assert routes.games[legacy.json()['game_id']]['engine'].state.home_stats._field_goal_stats is None
    assert routes.games[legacy.json()['game_id']]['engine'].state.home_stats._offensive_attempt_stats is None



def test_checkpoint_rejects_impossible_kicking_counters_atomically(client):
    game_id = new_game(client)
    routes.games[game_id]['engine'].state.home_stats._field_goal_stats = {
        'field_goals_attempted': 1, 'field_goals_made': 2}
    checkpoint = client.post(f'/api/game/checkpoint/{game_id}').json()['checkpoint']
    before = set(routes.games)
    response = client.post('/api/game/restore', json={'checkpoint': checkpoint})
    assert response.status_code == 400
    assert set(routes.games) == before


def test_extended_stats_checkpoint_roundtrip_partial_unknown_and_invalid_atomic(client):
    game_id = new_game(client)
    expected = {"longest_rush": 31, "third_down_attempts": 4, "third_down_conversions": 2}
    routes.games[game_id]["engine"].state.home_stats._extended_team_stats = expected
    saved = client.post(f"/api/game/checkpoint/{game_id}")
    assert saved.status_code == 200, saved.text
    raw = json.loads(saved.json()["checkpoint"])
    restored = client.post("/api/game/restore", json={"checkpoint": json.dumps(raw)})
    assert restored.status_code == 200, restored.text
    assert routes.games[restored.json()["game_id"]]["engine"].state.home_stats._extended_team_stats == expected
    attrs = raw["engine"]["attrs"]["state"]["attrs"]["home_stats"]["attrs"]
    attrs.pop("_extended_team_stats")
    raw["engine"]["attrs"].pop("_team_stats_context")
    raw["engine"]["attrs"].pop("_team_stats_depth")
    legacy = client.post("/api/game/restore", json={"checkpoint": json.dumps(raw)})
    assert legacy.status_code == 200, legacy.text
    assert routes.games[legacy.json()["game_id"]]["engine"].state.home_stats._extended_team_stats is None
    attrs["_extended_team_stats"] = {"mapping": [["third_down_attempts", 1], ["third_down_conversions", 2]], "kind": "dict", "factory": None}
    before = set(routes.games)
    rejected = client.post("/api/game/restore", json={"checkpoint": json.dumps(raw)})
    assert rejected.status_code == 400
    assert set(routes.games) == before


def test_checkpoint_rejects_in_flight_extended_stats_capture_depth(client):
    identity = new_game(client)
    raw = json.loads(client.post(f"/api/game/checkpoint/{identity}").json()["checkpoint"])
    raw["engine"]["attrs"]["_team_stats_depth"] = 1
    before = set(routes.games)
    rejected = client.post("/api/game/restore", json={"checkpoint": json.dumps(raw)})
    assert rejected.status_code == 400
    assert set(routes.games) == before


@pytest.mark.parametrize("context", [
    {"home": "away"},
    {"home": True, "ball": -1, "down": 1, "first_downs": 0, "passing_yards": 0, "rushing_yards": 0, "pending": True},
    {"home": True, "ball": 50, "down": 0, "first_downs": 0, "passing_yards": 0, "rushing_yards": 0, "pending": True},
    {"home": True, "ball": 50, "down": 1, "first_downs": 0, "passing_yards": 0, "rushing_yards": 0, "pending": True, "unknown": 0},
    {"home": True, "ball": 50, "down": 1, "first_downs": 0, "passing_yards": 0, "rushing_yards": 0, "pending": True, "return": {"home": True, "yards": "ten", "touchdown": False, "cancelled": False}},
])
def test_checkpoint_rejects_malformed_extended_capture_context_atomically(client, context):
    identity = new_game(client)
    routes.games[identity]["engine"]._team_stats_context = context
    checkpoint = client.post(f"/api/game/checkpoint/{identity}").json()["checkpoint"]
    before = set(routes.games)
    response = client.post("/api/game/restore", json={"checkpoint": checkpoint})
    assert response.status_code == 400
    assert set(routes.games) == before


def test_checkpoint_rejects_valid_capture_context_without_pending_engine_choice(client):
    identity = new_game(client)
    routes.games[identity]["engine"]._team_stats_context = {
        "home": True, "ball": 50, "down": 1, "first_downs": 0,
        "passing_yards": 0, "rushing_yards": 0, "pending": True}
    checkpoint = client.post(f"/api/game/checkpoint/{identity}").json()["checkpoint"]
    before = set(routes.games)
    response = client.post("/api/game/restore", json={"checkpoint": checkpoint})
    assert response.status_code == 400
    assert "no pending engine choice" in response.json()["detail"]
    assert set(routes.games) == before
