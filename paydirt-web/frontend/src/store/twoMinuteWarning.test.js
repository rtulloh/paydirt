import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { useGameStore } from './gameStore';

const initialState = useGameStore.getState();
const teams = { home_team: { id: 'HOME' }, away_team: { id: 'AWAY' } };

describe('Engine-owned two-minute warning', () => {
  beforeEach(() => {
    localStorage.clear();
    useGameStore.setState({ ...initialState, ...teams }, true);
  });

  afterEach(() => {
    localStorage.clear();
    vi.unstubAllGlobals();
    useGameStore.setState(initialState, true);
  });

  it('fires once on the false-to-true edge and resets between halves', () => {
    const store = useGameStore.getState();
    store.updateGameState({ ...teams, quarter: 2, time_remaining: 150, two_minute_warning_called: false });
    expect(useGameStore.getState()).toMatchObject({
      twoMinuteWarningCalled: false, twoMinuteWarningHalf: null,
    });

    useGameStore.getState().updateGameState({
      ...teams, quarter: 2, time_remaining: 120, two_minute_warning_called: true,
    });
    expect(useGameStore.getState()).toMatchObject({
      twoMinuteWarningCalled: true, twoMinuteWarningHalf: 'first',
    });

    useGameStore.getState().updateGameState({
      ...teams, quarter: 2, time_remaining: 110, two_minute_warning_called: true,
    });
    expect(useGameStore.getState()).toMatchObject({
      twoMinuteWarningCalled: true, twoMinuteWarningHalf: null,
    });

    useGameStore.getState().updateGameState({
      ...teams, quarter: 3, time_remaining: 900, two_minute_warning_called: false,
    });
    expect(useGameStore.getState()).toMatchObject({
      twoMinuteWarningCalled: false, twoMinuteWarningHalf: null,
    });

    useGameStore.getState().updateGameState({
      ...teams, quarter: 4, time_remaining: 120, two_minute_warning_called: true,
    });
    expect(useGameStore.getState()).toMatchObject({
      twoMinuteWarningCalled: true, twoMinuteWarningHalf: 'second',
    });

    useGameStore.getState().updateGameState({
      ...teams, quarter: 4, time_remaining: 100, two_minute_warning_called: true,
    });
    expect(useGameStore.getState().twoMinuteWarningHalf).toBeNull();
  });

  it('does not fire when a restored session already has the warning called', () => {
    useGameStore.getState().restoreSession({
      game_id: 'restored',
      game_state: {
        ...teams, quarter: 2, time_remaining: 120, two_minute_warning_called: true,
      },
    });
    expect(useGameStore.getState()).toMatchObject({
      twoMinuteWarningCalled: true, twoMinuteWarningHalf: null,
    });

    useGameStore.getState().updateGameState({
      ...teams, quarter: 2, time_remaining: 110, two_minute_warning_called: true,
    });
    expect(useGameStore.getState().twoMinuteWarningHalf).toBeNull();
  });

  it('does not fire when loading a saved game or replay already past 2:00', async () => {
    const warningState = {
      ...teams, quarter: 4, time_remaining: 120, two_minute_warning_called: true,
    };
    vi.stubGlobal('fetch', vi.fn(async () => ({
      ok: true,
      status: 200,
      json: async () => ({ game_id: 'loaded', game_state: warningState }),
    })));

    localStorage.setItem('paydirt_save', JSON.stringify({
      gameId: 'saved', homeTeam: teams.home_team, awayTeam: teams.away_team,
      humanTeamId: 'HOME', currentSeason: '2026', playLog: [],
      quarter: 4, timeRemaining: 120,
    }));
    useGameStore.getState().loadGame();
    await vi.waitFor(() => expect(useGameStore.getState().gameId).toBe('loaded'));
    expect(useGameStore.getState()).toMatchObject({
      twoMinuteWarningCalled: true, twoMinuteWarningHalf: null,
    });

    useGameStore.getState().reset();
    localStorage.setItem('paydirt_replay', JSON.stringify({
      replay_data: {
        season: '2026',
        game_state: {
          game_id: 'replay', ...teams, quarter: 4, time_remaining: 120,
        },
        play_history: [],
      },
      savedAt: '2026-01-01T00:00:00Z',
    }));
    await useGameStore.getState().loadReplay();
    expect(useGameStore.getState()).toMatchObject({
      twoMinuteWarningCalled: true, twoMinuteWarningHalf: null,
    });
  });
});
