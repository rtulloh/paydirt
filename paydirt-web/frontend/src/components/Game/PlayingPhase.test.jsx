// These UI tests exercise engine responses; persistence/leases have dedicated integration suites.
vi.mock('../../runtime/gameFetch', async () => { const actual = await vi.importActual('../../runtime/gameFetch'); return { ...actual, gameFetch: actual.rawGameFetch }; });
import { act, fireEvent, render, screen, cleanup } from '@testing-library/react';
import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';
import PlayingPhase from './PlayingPhase';
import { useGameStore } from '../../store/gameStore';

vi.mock('../Scoreboard/Scoreboard', () => ({ default: () => null }));
vi.mock('../Field/FootballField', () => ({ default: () => null }));
vi.mock('../Dice/DiceDisplay', () => ({ default: () => null }));
vi.mock('./GameControls.tsx', () => ({ default: () => null }));
vi.mock('./PlayModifiers', () => ({ default: () => null }));
vi.mock('../Plays/OffensePlays', () => ({
  default: ({ onSelectPlay }) => <button onClick={() => onSelectPlay('Q')}>QB Sneak</button>,
}));

const explanation = 'QB sneak rule: "OFF 10" is treated as no gain. No penalty is enforced; no re-roll is required.';
const initialState = useGameStore.getState();

describe('PlayingPhase rule explanations', () => {
  beforeEach(() => {
    vi.useFakeTimers();
    useGameStore.setState({
      ...initialState, gameId: 'test-game', playerOffense: true, humanIsHome: true,
      homeTeam: { short_name: 'BAL' }, awayTeam: { short_name: 'CIN' },
      down: 4, yardsToGo: 1, ballPosition: 86, playLog: [],
    }, true);
  });

  afterEach(() => {
    cleanup();
    vi.clearAllTimers();
    vi.useRealTimers();
    vi.unstubAllGlobals();
    useGameStore.setState(initialState, true);
  });

  it.each([explanation, 'Engine-authored explanation without chart syntax.', null, undefined])(
    'passes API explanation only into the persistent play log (%s)', async (ruleExplanation) => {
      const result = { description: 'No gain. Turnover on downs!', yards: 0, turnover: true };
      if (ruleExplanation !== undefined) result.rule_explanation = ruleExplanation;
      vi.stubGlobal('fetch', vi.fn(async (url) => ({
        ok: true,
        json: async () => url.endsWith('/cpu-play') ? { cpu_play: 'A' } : {
          result,
          game_state: {
            home_team: { short_name: 'BAL' }, away_team: { short_name: 'CIN' },
            home_score: 0, away_score: 0, quarter: 1, time_remaining: 540,
            possession: 'away', player_offense: false, human_is_home: true,
            down: 1, yards_to_go: 10, ball_position: 14,
            home_timeouts: 3, away_timeouts: 3, game_over: false,
          },
        },
      })));
      render(<PlayingPhase />);
      fireEvent.click(screen.getByRole('button', { name: 'QB Sneak' }));
      await act(async () => { await vi.advanceTimersByTimeAsync(1199); });
      expect(screen.queryByText(result.description)).not.toBeInTheDocument();
      await act(async () => { await vi.advanceTimersByTimeAsync(1); });

      expect(screen.getAllByText(result.description)).toHaveLength(1);
      if (ruleExplanation) {
        expect(screen.getAllByText(ruleExplanation)).toHaveLength(1);
        expect(useGameStore.getState().playLog[0].ruleExplanation).toBe(ruleExplanation);
        fireEvent.click(screen.getByRole('button', { name: /continue/i }));
        expect(screen.getAllByText(ruleExplanation)).toHaveLength(1);
      } else {
        expect(screen.queryByText(/QB sneak rule/)).not.toBeInTheDocument();
        expect(useGameStore.getState().playLog[0].ruleExplanation).toBe(ruleExplanation);
      }
    },
  );
  it('places game controls after the play selection and log', () => {
    render(<PlayingPhase />);
    const selection = screen.getByRole('region', { name: 'Play selection' });
    const log = screen.getByRole('region', { name: 'Play log' });
    const controls = screen.getByRole('region', { name: 'Game controls' });
    expect(selection.nextElementSibling).toBe(log);
    expect(log.nextElementSibling).toBe(controls);
    expect(selection).toContainElement(screen.getByRole('button', { name: 'QB Sneak' }));
    fireEvent.click(screen.getByRole('button', { name: 'Show complete history' }));
    expect(controls).toContainElement(screen.getByRole('button', { name: 'Show latest play' }));
  });

  it('renders API narration once in the persistent play log', async () => {
    const description = 'Add: 7 + -3 = 4 [Off: B1+W1+W0=11, Def: R1+G1=2]';
    const commentary = 'Walter Payton powers through for a gain of 4.';
    const result = { description, commentary, yards: 4 };
    const historyEntry = {
      quarter: 1, timeRemaining: 540, down: 1, yardsToGo: 10,
      offenseTeam: 'BAL', defenseTeam: 'CIN', homeTeamAbbrev: 'BAL', awayTeamAbbrev: 'CIN',
      playerTeam: 'BAL', offensePlay: '6', defensePlay: 'A', description, commentary,
    };
    vi.stubGlobal('fetch', vi.fn(async (url) => ({
      ok: true,
      json: async () => url.endsWith('/cpu-play') ? { cpu_play: 'A' } : {
        result,
        game_state: {
          home_team: { short_name: 'BAL' }, away_team: { short_name: 'CIN' },
          home_score: 0, away_score: 0, quarter: 1, time_remaining: 540,
          possession: 'home', player_offense: true, human_is_home: true,
          down: 1, yards_to_go: 10, ball_position: 44,
          home_timeouts: 3, away_timeouts: 3, game_over: false,
          play_history: [historyEntry],
        },
      },
    })));

    render(<PlayingPhase />);
    fireEvent.click(screen.getByRole('button', { name: 'QB Sneak' }));
    await act(async () => { await vi.advanceTimersByTimeAsync(1200); });

    expect(screen.getAllByText(commentary)).toHaveLength(1);
    expect(screen.getAllByText(description)).toHaveLength(1);
    expect(useGameStore.getState().playLog[0].commentary).toBe(commentary);
  });

  it('keeps the play log aligned on narrative and compact trace', async () => {
    const description = 'Incomplete pass [Off: B3+W1+W0=34, Def: R2+G0=2]';
    const narrative = 'Incomplete pass';
    const trace = '(O:34→"BLACK" | D:2→"-3" | black)';
    const commentary = 'The throw is off target. Incomplete.';
    vi.stubGlobal('fetch', vi.fn(async (url) => ({
      ok: true,
      json: async () => url.endsWith('/cpu-play') ? { cpu_play: 'E' } : {
        offense_call: 'TE Short/Long',
        defense_call: 'Long Pass (E)',
        result: { description, narrative, trace, commentary, yards: 0 },
        game_state: {
          home_team: { short_name: 'BAL' }, away_team: { short_name: 'CIN' },
          home_score: 0, away_score: 0, quarter: 1, time_remaining: 540,
          possession: 'home', player_offense: true, human_is_home: true,
          down: 2, yards_to_go: 10, ball_position: 40,
          home_timeouts: 3, away_timeouts: 3, game_over: false,
        },
      },
    })));

    render(<PlayingPhase />);
    fireEvent.click(screen.getByRole('button', { name: 'QB Sneak' }));
    await act(async () => { await vi.advanceTimersByTimeAsync(1200); });

    expect(screen.getAllByText(narrative)).toHaveLength(1);
    expect(screen.getAllByText(trace)).toHaveLength(1);
    expect(screen.queryByText(description)).not.toBeInTheDocument();
    expect(screen.getByText('Defense: Long Pass (E)')).toBeInTheDocument();
    expect(screen.getByText('Offense runs: TE Short/Long')).toBeInTheDocument();
    expect(useGameStore.getState().playLog[0]).toMatchObject({
      offenseCall: 'TE Short/Long', defenseCall: 'Long Pass (E)', narrative, trace,
    });
  });

  it('keeps an ordinary play in the play log without a transient duplicate banner', async () => {
    const narrative = 'Gain of 5';
    vi.stubGlobal('fetch', vi.fn(async (url) => ({
      ok: true,
      json: async () => url.endsWith('/cpu-play') ? { cpu_play: 'A' } : {
        offense_call: 'Line Plunge',
        defense_call: 'Standard (A)',
        result: { description: narrative, narrative, is_first_down: true, yards: 5 },
        game_state: {
          home_team: { short_name: 'BAL' }, away_team: { short_name: 'CIN' },
          home_score: 0, away_score: 0, quarter: 1, time_remaining: 540,
          possession: 'home', player_offense: true, human_is_home: true,
          down: 1, yards_to_go: 5, ball_position: 40,
          home_timeouts: 3, away_timeouts: 3, game_over: false,
        },
      },
    })));

    render(<PlayingPhase />);
    fireEvent.click(screen.getByRole('button', { name: 'QB Sneak' }));
    await act(async () => { await vi.advanceTimersByTimeAsync(1200); });

    expect(screen.getAllByText(narrative)).toHaveLength(1);
    await act(async () => { await vi.advanceTimersByTimeAsync(2000); });
    expect(screen.getByText(narrative)).toBeInTheDocument();
    expect(useGameStore.getState().playLog).toHaveLength(1);
  });

  it('shows an engine untimed-down notice at 0:00 and clears it after the play', async () => {
    useGameStore.setState({
      ...initialState, gameId: 'untimed-game', playerOffense: true, humanIsHome: true,
      homeTeam: { short_name: 'BAL' }, awayTeam: { short_name: 'CIN' },
      quarter: 2, timeRemaining: 0, untimedDownPending: true, playLog: [],
    }, true);
    render(<PlayingPhase />);
    const notice = screen.getByRole('status');
    expect(notice).toHaveTextContent(/UNTIMED DOWN/i);
    expect(notice).toHaveTextContent(/accepted defensive or offsetting foul/i);

    await act(async () => {
      useGameStore.getState().updateGameState({
        quarter: 3, time_remaining: 900, untimed_down_pending: false, game_over: false,
      });
    });
    expect(screen.queryByText(/UNTIMED DOWN/i)).not.toBeInTheDocument();
  });

  it('shows the engine two-minute warning with its half and clears it on the next action', async () => {
    useGameStore.setState({
      ...initialState, gameId: 'two-minute-game', playerOffense: true, humanIsHome: true,
      homeTeam: { short_name: 'BAL' }, awayTeam: { short_name: 'CIN' },
      quarter: 2, timeRemaining: 150, twoMinuteWarningCalled: false,
      twoMinuteWarningHalf: null, playLog: [],
    }, true);
    render(<PlayingPhase />);

    const state = (quarter, timeRemaining, called) => ({
      home_team: { short_name: 'BAL' }, away_team: { short_name: 'CIN' },
      quarter, time_remaining: timeRemaining, two_minute_warning_called: called,
      game_over: false,
    });
    await act(async () => {
      useGameStore.getState().updateGameState(state(2, 120, true));
    });
    const notice = screen.getByRole('status');
    expect(notice).toHaveTextContent(/TWO-MINUTE WARNING/i);
    expect(notice).toHaveTextContent(/first half/i);

    await act(async () => {
      useGameStore.getState().updateGameState(state(2, 110, true));
    });
    expect(screen.queryByText(/TWO-MINUTE WARNING/i)).not.toBeInTheDocument();

    await act(async () => {
      useGameStore.getState().updateGameState(state(3, 900, false));
    });
    expect(screen.queryByText(/TWO-MINUTE WARNING/i)).not.toBeInTheDocument();

    await act(async () => {
      useGameStore.getState().updateGameState(state(4, 120, true));
    });
    expect(screen.getByRole('status')).toHaveTextContent(/second half/i);
  });
});
