// These UI tests exercise engine responses; persistence/leases have dedicated integration suites.
vi.mock('../../runtime/gameFetch', async () => { const actual = await vi.importActual('../../runtime/gameFetch'); return { ...actual, gameFetch: actual.rawGameFetch }; });
import { act, cleanup, fireEvent, render, screen } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import PlayingPhase from './PlayingPhase';
import { useGameStore } from '../../store/gameStore';

vi.mock('../Scoreboard/Scoreboard', () => ({ default: () => null }));
vi.mock('../Field/FootballField', () => ({ default: () => null }));
vi.mock('../Dice/DiceDisplay', () => ({ default: () => null }));
vi.mock('./GameControls.tsx', () => ({ default: () => null }));
vi.mock('./PlayModifiers', () => ({ default: () => null }));
vi.mock('../Plays/OffensePlays', () => ({
  default: ({ onSelectPlay }) => <button onClick={() => onSelectPlay('1')}>Run</button>,
}));

const initialState = useGameStore.getState();

describe('Overtime announcement', () => {
  beforeEach(() => {
    vi.useFakeTimers();
    useGameStore.setState({
      ...initialState, gameId: 'overtime', gamePhase: 'playing', humanIsHome: true,
      playerOffense: true, homeTeam: { short_name: 'KC' }, awayTeam: { short_name: 'DEN' },
      homeScore: 16, awayScore: 16, quarter: 4, timeRemaining: 0,
      down: 3, yardsToGo: 2, ballPosition: 47, playLog: [],
    }, true);
    vi.stubGlobal('fetch', vi.fn(async url => ({
      ok: true,
      json: async () => url.endsWith('/cpu-play')
        ? { cpu_play: 'A' }
        : {
            result: { description: 'Gain of 8', yards: 8 },
            game_state: {
              home_team: { short_name: 'KC' }, away_team: { short_name: 'DEN' },
              home_score: 16, away_score: 16, quarter: 5, time_remaining: 600,
              possession: 'home', player_offense: true, human_is_home: true,
              down: 1, yards_to_go: 10, ball_position: 35,
              home_timeouts: 3, away_timeouts: 3, game_over: false,
              is_overtime: true, overtime_pending: true, is_kickoff: true,
            },
          },
    })));
  });

  afterEach(() => {
    cleanup();
    vi.clearAllTimers();
    vi.useRealTimers();
    vi.unstubAllGlobals();
    useGameStore.setState(initialState, true);
  });

  it('announces overtime before exposing the opening kickoff', async () => {
    render(<PlayingPhase />);
    fireEvent.click(screen.getByRole('button', { name: 'Run' }));
    await act(async () => { await vi.advanceTimersByTimeAsync(1800); });

    expect(screen.getByTestId('overtime-announcement')).toBeInTheDocument();
    expect(screen.getByRole('heading', { name: 'OVERTIME' })).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'KICK OFF' })).not.toBeInTheDocument();

    fireEvent.click(screen.getByTestId('overtime-continue'));
    expect(screen.queryByTestId('overtime-announcement')).not.toBeInTheDocument();
    await act(async () => { await vi.advanceTimersByTimeAsync(2000); });
    expect(screen.getByRole('button', { name: 'KICK OFF' })).toBeInTheDocument();
  });
});
