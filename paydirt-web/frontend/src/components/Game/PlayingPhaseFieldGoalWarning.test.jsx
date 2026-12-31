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

const warningAdvice = {
  offered: true,
  statistical_distance: 54,
  distance_to_goal: 37,
  make_percent: 6,
  make_percent_label: '6%',
  recommended_play: 'P',
  show_percentage: false,
  advice_label: '54 yd',
  warning: 'Long shot: only 6% chart make. Your chart barely supports this kick. Try anyway? (y/N)',
  warning_message: 'Long shot: only 6% chart make. Your chart barely supports this kick.',
  warning_kind: 'long_shot',
};

const safeAdvice = {
  ...warningAdvice,
  statistical_distance: 47,
  distance_to_goal: 30,
  make_percent: 37,
  make_percent_label: '37%',
  recommended_play: 'F',
  show_percentage: true,
  advice_label: '47 yd — 37% chart make',
  warning: null,
  warning_message: null,
  warning_kind: null,
};

const baseState = {
  ...initialState,
  gameId: 'field-goal-warning',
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
  ballPosition: 63,
  fieldPosition: 'Opp 37',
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
  fieldGoalAdvice: warningAdvice,
};

describe('Human field goal warning', () => {
  let fetchMock;

  beforeEach(() => {
    vi.useFakeTimers();
    useGameStore.setState(baseState, true);
    fetchMock = vi.fn(async (url) => {
      if (String(url).endsWith('/cpu-play')) {
        return { ok: true, json: async () => ({ cpu_play: 'A' }) };
      }
      if (String(url).endsWith('/execute')) {
        return {
          ok: true,
          json: async () => ({
            result: { description: 'Field goal is good.', yards: 0, play_type: 'field_goal' },
            game_state: {
              home_team: baseState.homeTeam,
              away_team: baseState.awayTeam,
              home_score: 3,
              away_score: 0,
              quarter: 1,
              time_remaining: 487,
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

  it('waits for confirmation before executing a low-probability field goal', async () => {
    render(<PlayingPhase />);
    expect(screen.queryByTestId('field-goal-hint')).not.toBeInTheDocument();

    fireEvent.click(screen.getByTestId('offense-play-f'));

    expect(screen.getByTestId('field-goal-warning')).toHaveTextContent(
      'Long shot: only 6% chart make.'
    );
    expect(screen.getByTestId('offense-play-8')).toBeDisabled();
    expect(screen.getByTestId('play-modifiers')).toBeDisabled();
    fireEvent.keyDown(window, { key: '8' });
    expect(fetchMock).not.toHaveBeenCalled();

    fireEvent.click(screen.getByRole('button', { name: 'CANCEL' }));
    expect(screen.queryByTestId('field-goal-warning')).not.toBeInTheDocument();
    expect(screen.getByTestId('offense-play-8')).toBeEnabled();
    expect(fetchMock).not.toHaveBeenCalled();

    fireEvent.click(screen.getByTestId('offense-play-f'));
    fireEvent.click(screen.getByRole('button', { name: 'TRY ANYWAY' }));
    await act(async () => { await vi.advanceTimersByTimeAsync(1300); });

    const executeCall = fetchMock.mock.calls.find(([url]) => String(url).endsWith('/execute'));
    expect(executeCall).toBeDefined();
    expect(JSON.parse(executeCall[1].body)).toMatchObject({ player_play: 'F' });
  });

  it('shows the chart percentage and executes immediately when the kick is supported', async () => {
    useGameStore.setState({ ...baseState, fieldGoalAdvice: safeAdvice }, true);
    render(<PlayingPhase />);

    expect(screen.getByTestId('field-goal-hint')).toHaveTextContent('47 yd — 37% chart make');
    fireEvent.click(screen.getByTestId('offense-play-f'));
    expect(screen.queryByTestId('field-goal-warning')).not.toBeInTheDocument();
    await act(async () => { await vi.advanceTimersByTimeAsync(1300); });

    const executeCall = fetchMock.mock.calls.find(([url]) => String(url).endsWith('/execute'));
    expect(executeCall).toBeDefined();
    expect(JSON.parse(executeCall[1].body)).toMatchObject({ player_play: 'F' });
  });

  it('keeps legacy field-goal clicks working without advice metadata', async () => {
    useGameStore.setState({ ...baseState, fieldGoalAdvice: null }, true);
    render(<PlayingPhase />);

    fireEvent.click(screen.getByTestId('offense-play-f'));
    expect(screen.queryByTestId('field-goal-warning')).not.toBeInTheDocument();
    await act(async () => { await vi.advanceTimersByTimeAsync(1300); });

    const executeCall = fetchMock.mock.calls.find(([url]) => String(url).endsWith('/execute'));
    expect(executeCall).toBeDefined();
    expect(JSON.parse(executeCall[1].body)).toMatchObject({ player_play: 'F' });
  });
});
