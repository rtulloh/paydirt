// These UI tests exercise engine responses; persistence/leases have dedicated integration suites.
vi.mock('../../runtime/gameFetch', async () => {
  const actual = await vi.importActual('../../runtime/gameFetch');
  return { ...actual, gameFetch: actual.rawGameFetch };
});
import { act, cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import PlayingPhase from './PlayingPhase';
import { useGameStore } from '../../store/gameStore';

vi.mock('../Scoreboard/Scoreboard', () => ({ default: () => null }));
vi.mock('../Field/FootballField', () => ({ default: () => null }));
vi.mock('../Dice/DiceDisplay', () => ({ default: () => null }));
vi.mock('./GameControls.tsx', () => ({ default: () => null }));
vi.mock('./PlayModifiers', () => ({ default: () => null }));
vi.mock('../Plays/OffensePlays', () => ({
  default: ({ defaultPlay }) => (
    <div data-testid="offense-mock" data-default={defaultPlay || ''}>offense plays</div>
  ),
}));
vi.mock('../Plays/DefensePlays', () => ({
  default: ({ defaultPlay }) => (
    <div data-testid="defense-mock" data-default={defaultPlay || ''}>defense plays</div>
  ),
}));

const initialState = useGameStore.getState();

const hintsBriefing = {
  briefing_id: 1,
  mode: 'hints',
  side: 'offense',
  own_lines: ['Pass-first offense: 61.2% neutral pass rate.'],
  opponent_lines: ['Coverage-first defense: they rarely send extra rushers.'],
  observed_lines: ['Observed CPU blitz rate: 36% (4/11 calls).'],
  clock_tip: '',
  suggestions: [],
};

const ravensTendencies = {
  season: 2025,
  team: 'Ravens',
  offense_label: 'Run-first offense',
  defense_label: 'Balanced defense',
  offense_summary: 'Run-first offense: 46.4% neutral pass rate, 58.5% runs on 1st & 10',
  defense_summary: 'Base 3-4, balanced defense: 25.9% blitz rate, 20.3% pressure rate',
  offense_coach_note: 'How to coach it: establish the run on early downs and control the clock.',
  defense_coach_note: 'Balanced defense; match the situation.',
  base_front_label: 'Base 3-4',
  base_front_advice: 'Base 3-4: four-linebacker front, hybrid looks, and pressure from the second level.',
};

const statePayload = (overrides = {}) => ({
  home_team: { id: 'BAL', short_name: 'BAL', name: 'Ravens', season: '2025' },
  away_team: { id: 'CIN', short_name: 'CIN', name: 'Bengals', season: '2025' },
  home_score: 0,
  away_score: 0,
  quarter: 1,
  time_remaining: 700,
  possession: 'home',
  ball_position: 40,
  field_position: 'BAL 40',
  down: 1,
  yards_to_go: 10,
  game_over: false,
  home_timeouts: 3,
  away_timeouts: 3,
  human_is_home: true,
  human_team_id: 'BAL',
  cpu_team_id: 'CIN',
  player_offense: true,
  is_kickoff: false,
  pending_pat: false,
  halftime_pending: false,
  is_overtime: false,
  coach_available: true,
  coach_assist: 'hints',
  coach_briefing: hintsBriefing,
  default_play: '6',
  default_label: 'Short Pass',
  default_source: 'coach',
  clock_tip: '',
  ...overrides,
});

const basePlayingState = {
  ...initialState,
  gameId: 'coach-game',
  gamePhase: 'playing',
  homeTeam: { id: 'BAL', short_name: 'BAL', name: 'Ravens', season: '2025' },
  awayTeam: { id: 'CIN', short_name: 'CIN', name: 'Bengals', season: '2025' },
  humanIsHome: true,
  playerOffense: true,
  possession: 'home',
  quarter: 1,
  timeRemaining: 700,
  down: 1,
  yardsToGo: 10,
  ballPosition: 40,
  playLog: [],
  isKickoff: false,
  pendingPat: false,
  halftimePending: false,
  overtimePending: false,
  gameOver: false,
};

describe('PlayingPhase Coach Assist', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    useGameStore.setState(basePlayingState, true);
  });

  afterEach(() => {
    cleanup();
    vi.unstubAllGlobals();
    useGameStore.setState(initialState, true);
  });

  it('keeps the classic game UI when a legacy session has no coach fields', () => {
    render(<PlayingPhase />);
    expect(screen.queryByTestId('coach-chip')).not.toBeInTheDocument();
    expect(screen.queryByTestId('coach-briefing')).not.toBeInTheDocument();
    expect(screen.getByTestId('offense-mock')).toHaveAttribute('data-default', '');
  });

  it('omits the unprofiled side in a mixed-season briefing and scouting drawer', async () => {
    const mixedBriefing = {
      ...hintsBriefing,
      own_lines: [],
      opponent_lines: [
        'Run-first offense: 46.4% neutral pass rate, 58.5% runs on 1st & 10.',
        'Expect early-down runs; load up against the run.',
      ],
      observed_lines: [],
    };
    useGameStore.setState({
      ...basePlayingState,
      homeTeam: {
        id: 'ironclads', short_name: 'HBI', name: 'Ironclads', season: '2026', tendencies: null,
      },
      awayTeam: {
        id: 'ravens', short_name: 'BAL', name: 'Ravens', season: '2025',
        tendencies: ravensTendencies,
      },
      coachAvailable: true,
      coachAssist: 'hints',
      coachBriefing: mixedBriefing,
      defaultPlay: '7',
      defaultLabel: 'Medium Pass',
      defaultSource: 'classic',
      clockTip: '',
    }, true);

    render(<PlayingPhase />);
    expect(await screen.findByTestId('coach-briefing')).toBeVisible();
    expect(screen.queryByText('Your team')).not.toBeInTheDocument();
    expect(screen.getByText('Opponent')).toBeVisible();

    fireEvent.click(screen.getByRole('button', { name: 'Scouting details' }));
    const drawer = screen.getByRole('dialog', { name: 'Scouting details' });
    expect(within(drawer).getByText('2025 Ravens')).toBeVisible();
    expect(within(drawer).queryByText('2026 Ironclads')).not.toBeInTheDocument();
  });

  it('omits the unprofiled opponent in a mixed-season briefing and scouting drawer', async () => {
    const mixedBriefing = {
      ...hintsBriefing,
      own_lines: [
        'Pass-first offense: 61.2% neutral pass rate, 41.6% runs on 1st & 10.',
        'How to coach it: lean into early-down passing and play-action.',
      ],
      opponent_lines: [],
      observed_lines: [],
    };
    useGameStore.setState({
      ...basePlayingState,
      homeTeam: {
        id: 'ravens', short_name: 'BAL', name: 'Ravens', season: '2025',
        tendencies: ravensTendencies,
      },
      awayTeam: {
        id: 'ironclads', short_name: 'HBI', name: 'Ironclads', season: '2026', tendencies: null,
      },
      coachAvailable: true,
      coachAssist: 'hints',
      coachBriefing: mixedBriefing,
      defaultPlay: '7',
      defaultLabel: 'Medium Pass',
      defaultSource: 'classic',
      clockTip: '',
    }, true);

    render(<PlayingPhase />);
    expect(await screen.findByTestId('coach-briefing')).toBeVisible();
    expect(screen.getByText('Your team')).toBeVisible();
    expect(screen.queryByText('Opponent')).not.toBeInTheDocument();

    fireEvent.click(screen.getByRole('button', { name: 'Scouting details' }));
    const drawer = screen.getByRole('dialog', { name: 'Scouting details' });
    expect(within(drawer).getByText('Your team')).toBeVisible();
    expect(within(drawer).getByText('2025 Ravens')).toBeVisible();
    expect(within(drawer).queryByText('2026 Ironclads')).not.toBeInTheDocument();
    expect(within(drawer).queryByText('Opponent')).not.toBeInTheDocument();
  });

  it('shows the briefing once per briefing id, then keeps only the chip and clock note', async () => {
    useGameStore.setState({
      ...basePlayingState,
      coachAvailable: true,
      coachAssist: 'hints',
      coachBriefing: hintsBriefing,
      defaultPlay: '6',
      defaultLabel: 'Short Pass',
      defaultSource: 'coach',
      clockTip: 'Two-minute warning: stop the clock.',
    }, true);

    render(<PlayingPhase />);
    expect(await screen.findByTestId('coach-briefing')).toBeVisible();
    expect(screen.getByTestId('offense-mock')).toHaveAttribute('data-default', '6');
    expect(screen.queryByTestId('coach-chip')).not.toBeInTheDocument();

    fireEvent.click(screen.getByRole('button', { name: 'Hide panel' }));
    expect(screen.queryByTestId('coach-briefing')).not.toBeInTheDocument();
    expect(screen.getByTestId('coach-chip')).toHaveTextContent('Coach: Hints');
    expect(screen.getByTestId('coach-clock-tip')).toHaveTextContent('Two-minute warning');

    act(() => {
      useGameStore.getState().updateGameState(statePayload({ clock_tip: 'Two-minute warning: stop the clock.' }));
    });
    expect(screen.queryByTestId('coach-briefing')).not.toBeInTheDocument();

    act(() => {
      useGameStore.getState().updateGameState(statePayload({
        coach_briefing: { ...hintsBriefing, briefing_id: 2 },
        clock_tip: 'Two-minute warning: stop the clock.',
      }));
    });
    expect(await screen.findByTestId('coach-briefing')).toBeVisible();
  });

  it('keeps full chart suggestions out of the compact strip and inside scouting details', async () => {
    const fullBriefing = {
      ...hintsBriefing,
      mode: 'full',
      suggestions: [{
        key: '6', play: 'Short', label: 'Short Pass', target_yards: 5, target_rate: 78,
        success_rate: 100, avg_yards: 9, coverage: 0.64, limited_data: false,
        recently_called: false, explanation: '78% of evaluated chart outcomes reach target 5 yd',
      }],
    };
    useGameStore.setState({
      ...basePlayingState,
      coachAvailable: true,
      coachAssist: 'full',
      coachBriefing: fullBriefing,
      defaultPlay: '6',
      defaultLabel: 'Short Pass',
      defaultSource: 'coach',
      clockTip: '',
    }, true);

    render(<PlayingPhase />);
    const strip = await screen.findByTestId('coach-briefing');
    expect(within(strip).queryByText('Chart-only play suggestions')).not.toBeInTheDocument();
    expect(within(strip).getByText(/Top chart suggestion/i)).toBeVisible();

    fireEvent.click(screen.getByRole('button', { name: 'Scouting details' }));
    const drawer = screen.getByRole('dialog', { name: 'Scouting details' });
    expect(within(drawer).getByText('Chart-only play suggestions')).toBeVisible();
    expect(within(drawer).getByText(/78% of evaluated chart outcomes/)).toBeVisible();
  });

  it('reopens from the chip and turns spread mode off back to classic defaults', async () => {
    useGameStore.setState({
      ...basePlayingState,
      coachAvailable: true,
      coachAssist: 'full',
      coachBriefing: { ...hintsBriefing, mode: 'full' },
      defaultPlay: '9',
      defaultLabel: 'TE Short/Long',
      defaultSource: 'coach',
      clockTip: '',
    }, true);
    vi.stubGlobal('fetch', vi.fn(async (url) => ({
      ok: true,
      json: async () => url.endsWith('/api/game/coach-assist')
        ? {
          game_state: statePayload({
            coach_assist: 'off',
            coach_briefing: null,
            default_play: '7',
            default_label: 'Medium Pass',
            default_source: 'classic',
            clock_tip: '',
          }),
        }
        : { ok: false, text: async () => '' },
    })));

    render(<PlayingPhase />);
    expect(await screen.findByTestId('coach-briefing')).toBeVisible();
    expect(screen.getByTestId('offense-mock')).toHaveAttribute('data-default', '9');

    fireEvent.click(screen.getByRole('button', { name: 'Hide panel' }));
    fireEvent.click(screen.getByTestId('coach-chip'));
    expect(await screen.findByTestId('coach-briefing')).toBeVisible();

    fireEvent.click(screen.getByRole('button', { name: 'Off' }));
    await waitFor(() => expect(useGameStore.getState().coachAssist).toBe('off'));
    expect(screen.queryByTestId('coach-briefing')).not.toBeInTheDocument();
    expect(screen.getByTestId('coach-chip')).toHaveTextContent('Coach: Off');
    expect(screen.getByTestId('offense-mock')).toHaveAttribute('data-default', '');
  });
});
