// These UI tests exercise engine responses; persistence/leases have dedicated integration suites.
vi.mock('../../runtime/gameFetch', async () => {
  const actual = await vi.importActual('../../runtime/gameFetch');
  return { ...actual, gameFetch: actual.rawGameFetch };
});
import { act, cleanup, fireEvent, render, screen } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import PlayingPhase from './PlayingPhase';
import { useGameStore } from '../../store/gameStore';

vi.mock('../Scoreboard/Scoreboard', () => ({ default: () => null }));
vi.mock('../Dice/DiceDisplay', () => ({ default: () => null }));
vi.mock('../Field/FootballField', () => ({
  default: ({ ballPosition, possession, quarter }) => (
    <div data-testid="football-field-state">{`${quarter}|${ballPosition}|${possession}`}</div>
  ),
}));

const initialState = useGameStore.getState();
const teams = {
  home_team: { id: 'HOME', short_name: 'HOME', name: 'Home' },
  away_team: { id: 'AWAY', short_name: 'AWAY', name: 'Away' },
};

const pendingTryState = (overrides = {}) => ({
  ...initialState,
  gameId: 'try-game',
  gamePhase: 'playing',
  homeTeam: teams.home_team,
  awayTeam: teams.away_team,
  humanIsHome: true,
  playerOffense: true,
  possession: 'home',
  ballPosition: 98,
  down: 1,
  yardsToGo: 2,
  quarter: 2,
  timeRemaining: 0,
  pendingPat: true,
  pendingTryQuarter: null,
  canGoForTwo: true,
  isKickoff: false,
  gameOver: false,
  homeScore: 6,
  awayScore: 0,
  currentSeason: '2026',
  rulesSeason: '2026',
  ...overrides,
});

const responseState = (overrides = {}) => ({
  ...teams,
  home_score: 7,
  away_score: 0,
  quarter: 2,
  time_remaining: 0,
  possession: 'home',
  ball_position: 35,
  field_position: 'Own 35',
  down: 1,
  yards_to_go: 10,
  game_over: false,
  home_timeouts: 3,
  away_timeouts: 3,
  human_is_home: true,
  player_offense: true,
  is_kickoff: true,
  pending_pat: false,
  can_go_for_two: false,
  halftime_pending: false,
  season: '2026',
  ...overrides,
});

const fieldState = () => screen.getByTestId('football-field-state').textContent;
const advance = async (milliseconds) => {
  await act(async () => {
    await vi.advanceTimersByTimeAsync(milliseconds);
  });
};

describe('PAT field state during the try-result display', () => {
  beforeEach(() => vi.useFakeTimers());
  afterEach(() => {
    cleanup();
    vi.clearAllTimers();
    vi.useRealTimers();
    vi.unstubAllGlobals();
    localStorage.clear();
    useGameStore.setState(initialState, true);
  });

  it.each([
    [true, 'home', 7],
    [false, 'away', 0],
  ])('keeps the try spot and scoring possession for a human extra point (home=%s)', async (home, possession, homeScore) => {
    useGameStore.setState(pendingTryState({
      humanIsHome: home,
      possession,
      homeScore: home ? homeScore : 0,
      awayScore: home ? 0 : 6,
      homeTeam: teams.home_team,
      awayTeam: teams.away_team,
    }), true);
    const updated = responseState({
      human_is_home: home,
      possession,
      home_score: home ? homeScore : 0,
      away_score: home ? 0 : 7,
      player_offense: true,
    });
    vi.stubGlobal('fetch', vi.fn(async () => ({
      ok: true,
      json: async () => ({
        success: true,
        description: 'Extra point GOOD!',
        offense_call: 'Extra Point',
        defense_call: '',
        is_kickoff: true,
        game_state: updated,
      }),
    })));

    render(<PlayingPhase />);
    fireEvent.click(screen.getByRole('button', { name: 'KICK XP (1 PT)', exact: true }));
    await advance(0);

    expect(fieldState()).toBe(`2|98|${possession}`);
    expect(useGameStore.getState().homeScore).toBe(home ? 7 : 0);
    expect(useGameStore.getState().awayScore).toBe(home ? 0 : 7);
    expect(useGameStore.getState().isKickoff).toBe(false);
    expect(screen.queryByRole('button', { name: 'KICK OFF', exact: true })).not.toBeInTheDocument();

    await advance(2000);

    expect(fieldState()).toBe(`2|35|${possession}`);
    expect(useGameStore.getState().isKickoff).toBe(true);
    expect(screen.getByRole('button', { name: 'KICK OFF', exact: true })).toBeVisible();
  });

  it.each([true, false])('keeps the try spot for a human two-point try (home=%s)', async home => {
    const possession = home ? 'home' : 'away';
    useGameStore.setState(pendingTryState({
      humanIsHome: home,
      possession,
      homeScore: home ? 6 : 0,
      awayScore: home ? 0 : 6,
    }), true);
    vi.stubGlobal('fetch', vi.fn(async () => ({
      ok: true,
      json: async () => ({
        result: { conversion_success: true, description: 'Two-point conversion GOOD!' },
        game_state: responseState({
          human_is_home: home,
          possession,
          home_score: home ? 8 : 0,
          away_score: home ? 0 : 8,
          player_offense: true,
        }),
      }),
    })));

    render(<PlayingPhase />);
    fireEvent.click(screen.getByRole('button', { name: 'GO FOR 2!', exact: true }));
    fireEvent.click(screen.getByTestId('two-point-play-6'));
    fireEvent.click(screen.getByRole('button', { name: 'TRY 2 POINTS', exact: true }));
    await advance(0);

    expect(fieldState()).toBe(`2|98|${possession}`);
    expect(useGameStore.getState().homeScore).toBe(home ? 8 : 0);
    expect(useGameStore.getState().awayScore).toBe(home ? 0 : 8);
    expect(useGameStore.getState().isKickoff).toBe(false);

    await advance(2000);

    expect(fieldState()).toBe(`2|35|${possession}`);
    expect(screen.getByRole('button', { name: 'KICK OFF', exact: true })).toBeVisible();
  });

  it('defers the halftime possession swap until the extra-point result clears', async () => {
    useGameStore.setState(pendingTryState({
      humanIsHome: true,
      playerOffense: true,
      possession: 'home',
      quarter: 2,
    }), true);
    vi.stubGlobal('fetch', vi.fn(async () => ({
      ok: true,
      json: async () => ({
        success: true,
        description: 'Extra point GOOD!',
        offense_call: 'Extra Point',
        defense_call: '',
        is_kickoff: true,
        game_state: responseState({
          quarter: 3,
          possession: 'away',
          player_offense: false,
          halftime_pending: true,
          is_kickoff: true,
        }),
      }),
    })));

    render(<PlayingPhase />);
    fireEvent.click(screen.getByRole('button', { name: 'KICK XP (1 PT)', exact: true }));
    await advance(0);

    expect(fieldState()).toBe('2|98|home');
    expect(useGameStore.getState().possession).toBe('home');
    expect(useGameStore.getState().halftimePending).toBe(false);
    expect(screen.queryByTestId('halftime')).not.toBeInTheDocument();

    await advance(2000);

    expect(fieldState()).toBe('3|35|away');
    expect(useGameStore.getState().possession).toBe('away');
    expect(screen.getByTestId('halftime')).toBeVisible();
    fireEvent.click(screen.getByRole('button', { name: 'START 2ND HALF' }));
    expect(screen.getByRole('button', { name: 'KICK OFF', exact: true })).toBeVisible();
  });

  it('keeps a CPU extra-point try on the try spot until the result clears', async () => {
    useGameStore.setState(pendingTryState({
      humanIsHome: true,
      playerOffense: false,
      possession: 'away',
      homeScore: 0,
      awayScore: 6,
    }), true);
    vi.stubGlobal('fetch', vi.fn(async () => ({
      ok: true,
      json: async () => ({
        success: true,
        description: 'Extra point GOOD!',
        offense_call: 'Extra Point',
        defense_call: '',
        is_kickoff: true,
        game_state: responseState({
          human_is_home: true,
          player_offense: false,
          possession: 'away',
          home_score: 0,
          away_score: 7,
        }),
      }),
    })));

    render(<PlayingPhase />);
    await advance(0);

    expect(fieldState()).toBe('2|98|away');
    expect(useGameStore.getState().awayScore).toBe(7);
    expect(screen.getByTestId('defense-play-a')).toBeDisabled();
    expect(screen.queryByRole('button', { name: 'KICK OFF', exact: true })).not.toBeInTheDocument();

    await advance(2000);

    expect(fieldState()).toBe('2|35|away');
    expect(screen.getByRole('button', { name: 'KICK OFF', exact: true })).toBeVisible();
  });

  it('keeps a CPU final try on the try spot and delays the game-over transition', async () => {
    useGameStore.setState(pendingTryState({
      humanIsHome: false,
      playerOffense: false,
      possession: 'home',
      quarter: 4,
      homeScore: 22,
      awayScore: 21,
    }), true);
    vi.stubGlobal('fetch', vi.fn(async () => ({
      ok: true,
      json: async () => ({
        success: false,
        description: 'Extra point NO GOOD!',
        offense_call: 'Extra Point',
        defense_call: '',
        is_kickoff: false,
        game_state: responseState({
          human_is_home: false,
          player_offense: false,
          possession: 'home',
          quarter: 4,
          home_score: 22,
          away_score: 21,
          game_over: true,
          is_kickoff: false,
        }),
      }),
    })));

    render(<PlayingPhase />);
    await advance(0);

    expect(fieldState()).toBe('4|98|home');
    expect(useGameStore.getState().homeScore).toBe(22);
    expect(useGameStore.getState().awayScore).toBe(21);
    expect(useGameStore.getState().gameOver).toBe(false);
    expect(useGameStore.getState().gamePhase).toBe('playing');

    await advance(2000);

    expect(fieldState()).toBe('4|35|home');
    expect(useGameStore.getState().gameOver).toBe(true);
    expect(useGameStore.getState().gamePhase).toBe('gameOver');
  });

  it('does not repopulate a reset session from a delayed try commit', async () => {
    useGameStore.setState(pendingTryState(), true);
    vi.stubGlobal('fetch', vi.fn(async () => ({
      ok: true,
      json: async () => ({
        success: true,
        description: 'Extra point GOOD!',
        offense_call: 'Extra Point',
        defense_call: '',
        is_kickoff: true,
        game_state: responseState(),
      }),
    })));

    render(<PlayingPhase />);
    fireEvent.click(screen.getByRole('button', { name: 'KICK XP (1 PT)', exact: true }));
    await advance(0);
    expect(screen.getByText('GOOD!', { exact: true })).toBeVisible();

    fireEvent.click(screen.getByRole('button', { name: 'EXIT' }));
    expect(useGameStore.getState().gameId).toBeNull();
    expect(useGameStore.getState().gamePhase).toBe('menu');

    await advance(2000);

    expect(useGameStore.getState().gameId).toBeNull();
    expect(useGameStore.getState().gamePhase).toBe('menu');
    expect(useGameStore.getState().homeTeam).toBeNull();
    expect(useGameStore.getState().homeScore).toBe(0);
    expect(useGameStore.getState().pendingPat).toBe(false);
    expect(useGameStore.getState().isKickoff).toBe(false);
  });

  it('does not append a reset session log entry when an in-flight CPU try resolves', async () => {
    useGameStore.setState(pendingTryState({
      playerOffense: false,
      possession: 'away',
      homeScore: 0,
      awayScore: 6,
    }), true);
    let resolveFetch;
    vi.stubGlobal('fetch', vi.fn(() => new Promise(resolve => { resolveFetch = resolve; })));

    render(<PlayingPhase />);
    await advance(0);
    expect(fetch).toHaveBeenCalledTimes(1);

    fireEvent.click(screen.getByRole('button', { name: 'EXIT' }));
    expect(useGameStore.getState().gameId).toBeNull();
    expect(useGameStore.getState().playLog).toEqual([]);

    await act(async () => {
      resolveFetch({
        ok: true,
        json: async () => ({
          success: true,
          description: 'Extra point GOOD!',
          offense_call: 'Extra Point',
          defense_call: '',
          is_kickoff: true,
          game_state: responseState({
            human_is_home: true,
            player_offense: false,
            possession: 'away',
            home_score: 0,
            away_score: 7,
          }),
        }),
      });
      await Promise.resolve();
      await Promise.resolve();
    });

    expect(useGameStore.getState().gameId).toBeNull();
    expect(useGameStore.getState().playLog).toEqual([]);
    expect(useGameStore.getState().awayScore).toBe(0);
  });

  it('defers a tied final-try overtime transition until the result clears', async () => {
    useGameStore.setState(pendingTryState({
      humanIsHome: true,
      playerOffense: true,
      possession: 'home',
      quarter: 4,
      homeScore: 20,
      awayScore: 20,
    }), true);
    vi.stubGlobal('fetch', vi.fn(async () => ({
      ok: true,
      json: async () => ({
        success: false,
        description: 'Extra point NO GOOD!',
        offense_call: 'Extra Point',
        defense_call: '',
        is_kickoff: false,
        game_state: responseState({
          home_score: 20,
          away_score: 20,
          quarter: 4,
          is_kickoff: false,
          overtime_pending: true,
        }),
      }),
    })));

    render(<PlayingPhase />);
    fireEvent.click(screen.getByRole('button', { name: 'KICK XP (1 PT)', exact: true }));
    await advance(0);

    expect(fieldState()).toBe('4|98|home');
    expect(useGameStore.getState().overtimePending).toBe(false);
    expect(screen.queryByTestId('overtime-announcement')).not.toBeInTheDocument();

    await advance(2000);

    expect(useGameStore.getState().overtimePending).toBe(true);
    expect(screen.getByTestId('overtime-announcement')).toBeVisible();
  });

  it('keeps a quarter-expiring human try on the scoring end through the result', async () => {
    useGameStore.setState(pendingTryState({
      humanIsHome: false,
      playerOffense: true,
      possession: 'away',
      quarter: 4,
      timeRemaining: 900,
      pendingTryQuarter: 3,
      homeScore: 27,
      awayScore: 9,
    }), true);
    vi.stubGlobal('fetch', vi.fn(async () => ({
      ok: true,
      json: async () => ({
        success: true,
        description: 'Extra point GOOD!',
        offense_call: 'Extra Point',
        defense_call: '',
        is_kickoff: true,
        game_state: responseState({
          human_is_home: false,
          player_offense: true,
          possession: 'away',
          quarter: 4,
          time_remaining: 900,
          home_score: 27,
          away_score: 10,
          ball_position: 35,
          pending_pat: false,
          pending_try_quarter: null,
          is_kickoff: true,
        }),
      }),
    })));

    render(<PlayingPhase />);
    expect(fieldState()).toBe('3|98|away');
    fireEvent.click(screen.getByRole('button', { name: 'KICK XP (1 PT)', exact: true }));
    await advance(0);

    expect(fieldState()).toBe('3|98|away');
    expect(useGameStore.getState().pendingTryQuarter).toBe(3);

    await advance(2000);

    expect(fieldState()).toBe('4|35|away');
    expect(useGameStore.getState().pendingTryQuarter).toBeNull();
  });

  it('keeps a quarter-expiring CPU try on the scoring end through the result', async () => {
    useGameStore.setState(pendingTryState({
      humanIsHome: true,
      playerOffense: false,
      possession: 'away',
      quarter: 4,
      timeRemaining: 900,
      pendingTryQuarter: 3,
      homeScore: 27,
      awayScore: 9,
    }), true);
    vi.stubGlobal('fetch', vi.fn(async () => ({
      ok: true,
      json: async () => ({
        success: true,
        description: 'Extra point GOOD!',
        offense_call: 'Extra Point',
        defense_call: '',
        is_kickoff: true,
        game_state: responseState({
          human_is_home: true,
          player_offense: false,
          possession: 'away',
          quarter: 4,
          time_remaining: 900,
          home_score: 27,
          away_score: 10,
          ball_position: 35,
          pending_pat: false,
          pending_try_quarter: null,
          is_kickoff: true,
        }),
      }),
    })));

    render(<PlayingPhase />);
    await advance(0);

    expect(fieldState()).toBe('3|98|away');
    expect(useGameStore.getState().pendingTryQuarter).toBe(3);

    await advance(2000);

    expect(fieldState()).toBe('4|35|away');
    expect(useGameStore.getState().pendingTryQuarter).toBeNull();
  });

  it('keeps a quarter-expiring two-point try on the scoring end through the result', async () => {
    useGameStore.setState(pendingTryState({
      humanIsHome: false,
      playerOffense: true,
      possession: 'away',
      quarter: 4,
      timeRemaining: 900,
      pendingTryQuarter: 3,
      homeScore: 27,
      awayScore: 9,
    }), true);
    vi.stubGlobal('fetch', vi.fn(async () => ({
      ok: true,
      json: async () => ({
        result: { conversion_success: false, description: 'Two-point conversion NO GOOD!' },
        game_state: responseState({
          human_is_home: false,
          player_offense: true,
          possession: 'away',
          quarter: 4,
          time_remaining: 900,
          home_score: 27,
          away_score: 9,
          ball_position: 35,
          pending_pat: false,
          pending_try_quarter: null,
          is_kickoff: true,
        }),
      }),
    })));

    render(<PlayingPhase />);
    expect(fieldState()).toBe('3|98|away');
    fireEvent.click(screen.getByRole('button', { name: 'GO FOR 2!', exact: true }));
    fireEvent.click(screen.getByTestId('two-point-play-6'));
    fireEvent.click(screen.getByRole('button', { name: 'TRY 2 POINTS', exact: true }));
    await advance(0);

    expect(fieldState()).toBe('3|98|away');
    expect(useGameStore.getState().pendingTryQuarter).toBe(3);

    await advance(2000);

    expect(fieldState()).toBe('4|35|away');
    expect(useGameStore.getState().pendingTryQuarter).toBeNull();
  });
});
