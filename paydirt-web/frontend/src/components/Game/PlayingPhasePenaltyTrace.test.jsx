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
  default: ({ onSelectPlay }) => <button onClick={() => onSelectPlay('3')}>Run</button>,
}));

const initialState = useGameStore.getState();
const home = { id: 'CIN', short_name: 'CIN' };
const away = { id: 'MIN', short_name: 'MIN' };

function gameState(overrides = {}) {
  return {
    home_team: home, away_team: away, home_score: 0, away_score: 0,
    quarter: 1, time_remaining: 951, possession: 'away', player_offense: true,
    human_is_home: true, down: 3, yards_to_go: 11, ball_position: 41,
    field_position: 'CIN 41', home_timeouts: 3, away_timeouts: 3,
    game_over: false, is_kickoff: false, ...overrides,
  };
}

describe('Accepted penalty play-log trace', () => {
  beforeEach(() => {
    vi.useFakeTimers();
    useGameStore.setState({
      ...initialState, gameId: 'penalty-trace', gamePhase: 'playing',
      humanIsHome: true, playerOffense: true, homeTeam: home, awayTeam: away,
      quarter: 1, timeRemaining: 960, down: 3, yardsToGo: 11, ballPosition: 41,
      playLog: [],
    }, true);
  });

  afterEach(() => {
    cleanup();
    vi.clearAllTimers();
    vi.useRealTimers();
    vi.unstubAllGlobals();
    useGameStore.setState(initialState, true);
  });

  it('renders the authoritative compact trace returned after accepting a scrimmage penalty', async () => {
    const trace = '(O:34→"DEF 15" | D:1→"DEF 15" | offense)';
    const historyEntry = {
      quarter: 1, timeRemaining: 951, down: 3, yardsToGo: 11,
      ballPosition: 41, fieldPosition: 'CIN 41', newFieldPosition: 'MIN 44',
      offenseTeam: 'CIN', defenseTeam: 'MIN', playerTeam: 'MIN',
      humanIsHome: true, possession: 'away', possessionSemantics: 'preplay',
      offensePlay: '3', defensePlay: 'F',
      offenseCall: 'Off Tackle', defenseCall: 'Blitz (F)',
      narrative: 'Defensive penalty, 15 yards',
      description: 'Defensive penalty, 15 yards',
      trace, yards: 15,
    };
    const fetchMock = vi.fn(async (url) => {
      if (url.endsWith('/cpu-play')) return { ok: true, json: async () => ({ cpu_play: 'F' }) };
      if (url.endsWith('/execute')) {
        return { ok: true, json: async () => ({
          player_play: '3', cpu_play: 'F',
          result: {
            description: 'Defensive penalty pending', yards: 0,
            pending_penalty_decision: true,
            penalty_choice: {
              offended_team: 'offense',
              play_result_preview: 'Off Tackle - 2 yards',
              penalty_options: [{
                penalty_type: 'DEF', raw_result: 'DEF 15', yards: 15,
                description: 'Defensive penalty, 15 yards',
                result_preview: '1st and 10 at MIN 44',
              }],
            },
          },
          game_state: gameState(),
        }) };
      }
      if (url.endsWith('/penalty-decision')) {
        return { ok: true, json: async () => ({
          player_play: 'PENALTY', cpu_play: 'CPU',
          offense_play: '3', defense_play: 'F',
          offense_call: 'Off Tackle', defense_call: 'Blitz (F)',
          dice_roll_offense: 34, dice_roll_defense: 1,
          dice_details: {
            offense: { black: 3, white1: 4, white2: 0, total: 34 },
            defense: { red: 1, green: 0, total: 1 },
          },
          result: {
            description: 'Defensive penalty, 15 yards',
            narrative: 'Defensive penalty, 15 yards',
            trace, yards: 15,
          },
          game_state: gameState({
            down: 1, yards_to_go: 10, ball_position: 56, field_position: 'MIN 44',
            possession: 'home', player_offense: true,
            play_history: [historyEntry],
          }),
        }) };
      }
      return { ok: true, json: async () => ({}) };
    });
    vi.stubGlobal('fetch', fetchMock);

    render(<PlayingPhase />);
    fireEvent.click(screen.getByRole('button', { name: 'Run' }));
    await act(async () => { await vi.advanceTimersByTimeAsync(2100); });

    const accept = screen.getByRole('button', { name: /^\[2\] Defensive penalty, 15 yards/ });
    fireEvent.click(accept);
    await act(async () => { await vi.advanceTimersByTimeAsync(0); });

    expect(screen.getByText(trace)).toBeInTheDocument();
    expect(screen.getByText('Offense runs: Off Tackle')).toBeInTheDocument();
    expect(screen.getByText('Defense: Blitz (F)')).toBeInTheDocument();
  });
});
