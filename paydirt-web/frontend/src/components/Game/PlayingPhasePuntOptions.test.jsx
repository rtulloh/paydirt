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

const initialState = useGameStore.getState();

describe('Human punt options', () => {
  let fetchMock;

  beforeEach(() => {
    vi.useFakeTimers();
    useGameStore.setState({
      ...initialState,
      gameId: 'punt-options',
      gamePhase: 'playing',
      playerOffense: true,
      humanIsHome: true,
      humanTeamId: 'HOME',
      homeTeam: { id: 'HOME', name: 'Home Team', short_name: 'HOM', season: '2026' },
      awayTeam: { id: 'AWAY', name: 'Away Team', short_name: 'AWY', season: '2026' },
      possession: 'home',
      homeScore: 0,
      awayScore: 0,
      quarter: 1,
      timeRemaining: 500,
      down: 4,
      yardsToGo: 8,
      ballPosition: 30,
      fieldPosition: 'Own 30',
      homeTimeouts: 3,
      awayTimeouts: 3,
      playLog: [],
      humanPlaySelected: null,
      cpuFourthDownDecision: null,
      showCpuDecision: false,
      pendingDefensePlay: null,
      pendingCpuFourthDown: null,
      pendingPat: false,
      pendingExtraPoint: null,
      canGoForTwo: false,
      restoredPendingResult: null,
      isKickoff: false,
      halftimePending: false,
      overtimePending: false,
      otCoinTossPending: false,
      gameOver: false,
    }, true);
    fetchMock = vi.fn(async (url) => {
      if (String(url).endsWith('/cpu-play')) {
        return { ok: true, json: async () => ({ cpu_play: 'A' }) };
      }
      if (String(url).endsWith('/execute')) {
        return {
          ok: true,
          json: async () => ({
            result: { description: 'Punt 42 yards, out of bounds.', yards: 42, play_type: 'punt' },
            game_state: {
              home_team: { id: 'HOME', name: 'Home Team', short_name: 'HOM', season: '2026' },
              away_team: { id: 'AWAY', name: 'Away Team', short_name: 'AWY', season: '2026' },
              home_score: 0,
              away_score: 0,
              quarter: 1,
              time_remaining: 489,
              possession: 'away',
              player_offense: false,
              human_is_home: true,
              down: 1,
              yards_to_go: 10,
              ball_position: 75,
              home_timeouts: 3,
              away_timeouts: 3,
              game_over: false,
            },
            dice_details: {},
          }),
        };
      }
      throw new Error('Unexpected request: ' + url);
    });
    vi.stubGlobal('fetch', fetchMock);
  });

  afterEach(() => {
    cleanup();
    vi.clearAllTimers();
    vi.useRealTimers();
    vi.unstubAllGlobals();
    useGameStore.setState(initialState, true);
  });

  it('does not execute a go-for-it play while entering coffin-corner yardage', async () => {
    render(<PlayingPhase />);
    fireEvent.click(screen.getByTestId('offense-play-p'));
    fireEvent.click(screen.getByRole('button', { name: /COFFIN-CORNER PUNT/ }));

    const input = screen.getByRole('spinbutton');
    fireEvent.keyDown(input, { key: '8' });
    fireEvent.change(input, { target: { value: '8' } });

    expect(fetchMock).not.toHaveBeenCalled();

    fireEvent.click(screen.getByRole('button', { name: 'CONFIRM' }));
    await act(async () => { await vi.advanceTimersByTimeAsync(1300); });

    const executeCall = fetchMock.mock.calls.find(([url]) => String(url).endsWith('/execute'));
    expect(executeCall).toBeDefined();
    expect(JSON.parse(executeCall[1].body)).toMatchObject({
      player_play: 'P',
      cpu_play: 'A',
      short_drop: false,
      coffin_corner_yards: 8,
    });
  });

  it('disables play selection while punt options are open', () => {
    render(<PlayingPhase />);
    fireEvent.click(screen.getByTestId('offense-play-p'));

    expect(screen.getByText('PUNT OPTIONS')).toBeInTheDocument();
    expect(screen.getByTestId('offense-play-8')).toBeDisabled();
    expect(screen.getByTestId('play-modifiers')).toBeDisabled();

    fireEvent.keyDown(window, { key: '8' });
    fireEvent.keyDown(window, { key: 'T' });
    expect(fetchMock).not.toHaveBeenCalled();
    expect(useGameStore.getState().selectedModifier).toBeNull();

    fireEvent.click(screen.getByRole('button', { name: 'CANCEL' }));
    expect(screen.queryByText('PUNT OPTIONS')).not.toBeInTheDocument();
    expect(screen.getByTestId('offense-play-8')).toBeEnabled();
    expect(screen.getByTestId('play-modifiers')).toBeEnabled();

    fireEvent.click(screen.getByTestId('offense-play-p'));
    fireEvent.click(screen.getByRole('button', { name: /COFFIN-CORNER PUNT/ }));
    fireEvent.click(screen.getByRole('button', { name: 'BACK' }));
    expect(screen.getByText('PUNT OPTIONS')).toBeInTheDocument();
    expect(screen.getByTestId('offense-play-8')).toBeDisabled();
    expect(screen.getByTestId('play-modifiers')).toBeDisabled();
  });

  it('restores keyboard play shortcuts after cancelling punt options', async () => {
    render(<PlayingPhase />);
    fireEvent.click(screen.getByTestId('offense-play-p'));
    fireEvent.click(screen.getByRole('button', { name: 'CANCEL' }));

    fireEvent.keyDown(window, { key: '8' });
    await act(async () => { await vi.advanceTimersByTimeAsync(1300); });

    const executeCall = fetchMock.mock.calls.find(([url]) => String(url).endsWith('/execute'));
    expect(executeCall).toBeDefined();
    expect(JSON.parse(executeCall[1].body)).toMatchObject({ player_play: '8' });
  });
});
