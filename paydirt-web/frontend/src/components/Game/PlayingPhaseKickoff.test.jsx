import React from 'react';
import { act, cleanup, fireEvent, render, screen } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { gameFetch } from '../../runtime/gameFetch';
import PlayingPhase from './PlayingPhase';
import { useGameStore } from '../../store/gameStore';

vi.mock('../../runtime/gameFetch', () => ({
  gameFetch: vi.fn(),
  browserMode: false,
  saveCurrentSession: vi.fn(),
}));
vi.mock('../../runtime/sessionPersistence', () => ({
  sessionPersistence: { getFailure: () => null },
}));
vi.mock('../Scoreboard/Scoreboard', () => ({ default: () => null }));
vi.mock('../Field/FootballField', () => ({ default: () => null }));
vi.mock('../Dice/DiceDisplay', () => ({ default: () => null }));

const initialState = useGameStore.getState();
const home = { id: 'HOME', short_name: 'HOM' };
const away = { id: 'AWY', short_name: 'AWY' };

function setupKickoff(overrides = {}) {
  useGameStore.getState().restoreSession({
    game_id: 'kickoff',
    game_state: {
      home_team: home, away_team: away, human_is_home: true,
      possession: 'home', player_offense: true, is_kickoff: true,
      quarter: 4, time_remaining: 300, down: 1, yards_to_go: 10,
      ...overrides,
    },
  });
  render(<PlayingPhase />);
}

describe('PlayingPhase kickoff choices', () => {
  beforeEach(() => vi.useFakeTimers());
  afterEach(() => {
    cleanup();
    vi.clearAllTimers();
    vi.useRealTimers();
    vi.clearAllMocks();
    useGameStore.setState(initialState, true);
  });

  it('offers and sends an eligible onside kick without a hardcoded kickoff spot', async () => {
    gameFetch.mockResolvedValue({
      ok: true,
      json: async () => ({
        result: { description: 'ONSIDE KICK RECOVERED', yards: 12 },
        game_state: {
          home_team: home, away_team: away, is_kickoff: false,
          possession: 'home', player_offense: true, quarter: 4, time_remaining: 295,
          down: 1, yards_to_go: 10, ball_position: 47,
        },
      }),
    });
    setupKickoff({ kickoff_onside_eligible: true });

    fireEvent.click(screen.getByRole('button', { name: 'ONSIDE KICK' }));
    await act(async () => { await vi.advanceTimersByTimeAsync(1500); });

    const call = gameFetch.mock.calls.find(([url]) => String(url).endsWith('/api/game/kickoff'));
    expect(call).toBeDefined();
    expect(JSON.parse(call[1].body)).toEqual({ game_id: 'kickoff', onside: true });
    expect(useGameStore.getState().playLog.at(-1)).toMatchObject({
      offenseTeam: 'HOM',
      defenseTeam: 'AWY',
    });
  });

  it('does not offer onside to the receiving side even when the rules allow it', () => {
    setupKickoff({ player_offense: false, kickoff_onside_eligible: true });

    expect(screen.getByRole('button', { name: 'KICK OFF' })).toBeDefined();
    expect(screen.queryByRole('button', { name: 'ONSIDE KICK' })).toBeNull();
  });

  it('explains why onside is unavailable and sends a normal kickoff otherwise', async () => {
    gameFetch.mockResolvedValue({
      ok: true,
      json: async () => ({
        result: { description: 'Kickoff', yards: 0 },
        game_state: {
          home_team: home, away_team: away, is_kickoff: false,
          possession: 'away', player_offense: false, quarter: 4, time_remaining: 295,
          down: 1, yards_to_go: 10, ball_position: 20,
        },
      }),
    });
    setupKickoff({
      kickoff_onside_eligible: false,
      kickoff_onside_reason: 'Onside kick is only eligible in the fourth quarter while trailing in this season',
    });

    expect(screen.queryByRole('button', { name: 'ONSIDE KICK' })).toBeNull();
    expect(screen.getByText(/fourth quarter while trailing/)).toBeDefined();
    fireEvent.click(screen.getByRole('button', { name: 'KICK OFF' }));
    await act(async () => { await vi.advanceTimersByTimeAsync(1500); });

    const call = gameFetch.mock.calls.find(([url]) => String(url).endsWith('/api/game/kickoff'));
    expect(JSON.parse(call[1].body)).toEqual({ game_id: 'kickoff', onside: false });
  });
});
