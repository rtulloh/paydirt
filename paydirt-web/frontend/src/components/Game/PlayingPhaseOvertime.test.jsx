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
const otRules = {
  format: 'modified_sudden_death', period_length_minutes: 10,
  max_periods_regular: 1, can_end_in_tie_regular: true, coin_toss_winner_receives: true,
};

function otGameState(overrides = {}) {
  return {
    home_team: { short_name: 'KC' }, away_team: { short_name: 'DEN' },
    home_score: 16, away_score: 16, quarter: 5, time_remaining: 600,
    possession: 'home', player_offense: true, human_is_home: true,
    down: 1, yards_to_go: 10, ball_position: 35,
    home_timeouts: 3, away_timeouts: 3, game_over: false,
    is_overtime: true, overtime_pending: true, is_kickoff: false,
    ot_coin_toss_pending: true, ot_coin_toss_winner: null, ot_rules: otRules,
    ...overrides,
  };
}

describe('Overtime announcement', () => {
  beforeEach(() => {
    vi.useFakeTimers();
    useGameStore.setState({
      ...initialState, gameId: 'overtime', gamePhase: 'playing', humanIsHome: true,
      playerOffense: true, homeTeam: { short_name: 'KC' }, awayTeam: { short_name: 'DEN' },
      homeScore: 16, awayScore: 16, quarter: 4, timeRemaining: 0,
      down: 3, yardsToGo: 2, ballPosition: 47, playLog: [],
    }, true);
    vi.stubGlobal('fetch', vi.fn(async (url) => {
      if (url.endsWith('/cpu-play')) return { ok: true, json: async () => ({ cpu_play: 'A' }) };
      if (url.endsWith('/overtime/coin-toss')) {
        return { ok: true, json: async () => ({
          coin_result: 'heads', player_won_toss: true, choice_required: true,
          game_state: otGameState({ ot_coin_toss_pending: true }),
        }) };
      }
      return { ok: true, json: async () => ({
        result: { description: 'Gain of 8', yards: 8 },
        game_state: otGameState(),
      }) };
    }));
  });

  afterEach(() => {
    cleanup();
    vi.clearAllTimers();
    vi.useRealTimers();
    vi.unstubAllGlobals();
    useGameStore.setState(initialState, true);
  });

  it('announces overtime, shows the rules and takes the coin call before the kickoff', async () => {
    render(<PlayingPhase />);
    fireEvent.click(screen.getByRole('button', { name: 'Run' }));
    await act(async () => { await vi.advanceTimersByTimeAsync(1800); });

    expect(screen.getByTestId('overtime-announcement')).toBeInTheDocument();
    expect(screen.getByRole('heading', { name: 'OVERTIME' })).toBeInTheDocument();
    expect(screen.getByTestId('overtime-rules')).toHaveTextContent('10-minute overtime period');
    expect(screen.queryByRole('button', { name: 'KICK OFF' })).not.toBeInTheDocument();
    // No kickoff until the toss has been called and resolved.
    expect(screen.getByTestId('ot-choose-heads')).toBeInTheDocument();

    fireEvent.click(screen.getByTestId('ot-choose-heads'));
    await act(async () => { await vi.advanceTimersByTimeAsync(100); });
    expect(screen.getByText(/You won the toss/i)).toBeInTheDocument();
    expect(screen.getByTestId('ot-choose-receive')).toBeInTheDocument();
  });

  it('closes the card and opens the kickoff after the toss winner chooses', async () => {
    vi.mocked(fetch).mockImplementation(async (url, options) => {
      if (url.endsWith('/cpu-play')) return { ok: true, json: async () => ({ cpu_play: 'A' }) };
      if (url.endsWith('/overtime/coin-toss')) {
        const body = JSON.parse(options.body);
        if (body.choice) {
          // The receive/kick response intentionally omits the toss fields.
          return { ok: true, json: async () => ({
            coin_result: null, player_won_toss: null, choice_required: false,
            game_state: otGameState({ ot_coin_toss_pending: false, is_kickoff: true, possession: 'away' }),
          }) };
        }
        return { ok: true, json: async () => ({
          coin_result: 'heads', player_won_toss: true, choice_required: true,
          game_state: otGameState({ ot_coin_toss_pending: true }),
        }) };
      }
      return { ok: true, json: async () => ({ result: { description: 'Gain of 8', yards: 8 }, game_state: otGameState() }) };
    });
    render(<PlayingPhase />);
    fireEvent.click(screen.getByRole('button', { name: 'Run' }));
    await act(async () => { await vi.advanceTimersByTimeAsync(1800); });

    fireEvent.click(screen.getByTestId('ot-choose-heads'));
    await act(async () => { await vi.advanceTimersByTimeAsync(100); });
    fireEvent.click(screen.getByTestId('ot-choose-receive'));
    await act(async () => { await vi.advanceTimersByTimeAsync(100); });

    expect(screen.queryByTestId('overtime-announcement')).not.toBeInTheDocument();
    // The synthetic pre-OT result banner clears after two seconds, revealing
    // the armed kickoff.
    await act(async () => { await vi.advanceTimersByTimeAsync(2500); });
    expect(screen.getByRole('button', { name: 'KICK OFF' })).toBeInTheDocument();
  });

  it('keeps the card up after a lost toss so the result is visible before the kickoff', async () => {
    vi.mocked(fetch).mockImplementation(async (url) => { console.log('FETCH', String(url));
      if (url.endsWith('/cpu-play')) return { ok: true, json: async () => ({ cpu_play: 'A' }) };
      if (url.endsWith('/overtime/coin-toss')) {
        return { ok: true, json: async () => ({
          coin_result: 'tails', player_won_toss: false, choice_required: false,
          game_state: otGameState({ ot_coin_toss_pending: false, is_kickoff: true, possession: 'away' }),
        }) };
      }
      return { ok: true, json: async () => ({ result: { description: 'Gain of 8', yards: 8 }, game_state: otGameState() }) };
    });
    render(<PlayingPhase />);
    fireEvent.click(screen.getByRole('button', { name: 'Run' }));
    await act(async () => { await vi.advanceTimersByTimeAsync(1800); });

    // The deterministic Math.random in jsdom is not fixed; call heads and read the result.
    fireEvent.click(screen.getByTestId('ot-choose-heads'));
    await act(async () => { await vi.advanceTimersByTimeAsync(100); });
    expect(screen.getByText(/You lost the toss/i)).toBeInTheDocument();
    expect(screen.getByText(/elects to receive/i)).toBeInTheDocument();
    // The kickoff is armed but hidden behind the card until CONTINUE.
    expect(screen.queryByRole('button', { name: 'KICK OFF' })).not.toBeInTheDocument();

    fireEvent.click(screen.getByTestId('overtime-continue'));
    expect(screen.queryByTestId('overtime-announcement')).not.toBeInTheDocument();
  });
});
