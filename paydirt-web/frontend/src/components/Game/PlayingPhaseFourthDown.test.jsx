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

const initialState = useGameStore.getState();

describe('CPU fourth-down request lifecycle', () => {
  let replies;
  let fetchMock;

  beforeEach(() => {
    vi.useFakeTimers();
    replies = [];
    useGameStore.setState({
      ...initialState, gameId: 'fourth-down', gamePhase: 'playing',
      playerOffense: false, humanIsHome: true, down: 4,
      ballPosition: 39, yardsToGo: 7, quarter: 1, timeRemaining: 416,
      homeTeam: { id: 'Bengals', name: 'Bengals', short_name: 'CIN', season: '2024' },
      awayTeam: { id: 'Ravens', name: 'Ravens', short_name: 'BAL', season: '2024' },
      playLog: [],
    }, true);
    fetchMock = vi.fn(url => {
      if (url.includes('/cpu-4th-down-decision/')) {
        return new Promise(resolve => replies.push(resolve));
      }
      if (url.endsWith('/cpu-play')) {
        return Promise.resolve({ ok: true, json: async () => ({ cpu_play: '1' }) });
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

  async function reply(index, decision = 'punt', ok = true) {
    await act(async () => {
      replies[index]({ ok, json: async () => ({ decision, play: decision === 'punt' ? 'P' : 'F' }) });
    });
  }

  it('an early defense click waits for the outstanding engine decision', async () => {
    render(<PlayingPhase />);
    fireEvent.click(screen.getByTestId('defense-play-a'));
    expect(replies).toHaveLength(1);
    await reply(0);
    expect(screen.getByRole('button', { name: 'EXECUTE PLAY' })).toBeVisible();
    expect(fetchMock.mock.calls.some(([url]) => url.endsWith('/execute'))).toBe(false);
  });

  it.each([
    { playerOffense: true, down: 1 },
    { isKickoff: true },
    { gameOver: true },
    { gameId: 'another-game' },
    { ballPosition: 44, timeRemaining: 400 },
    { quarter: 2 },
  ])('ignores a reply after its situation changes: %j', async change => {
    render(<PlayingPhase />);
    act(() => useGameStore.setState(change));
    await reply(0);
    expect(useGameStore.getState().pendingCpuFourthDown).toBeNull();
    expect(screen.queryByText(/4th Down Decision/i)).not.toBeInTheDocument();
  });

  it('ignores a reply after the playing screen unmounts', async () => {
    const view = render(<PlayingPhase />);
    view.unmount();
    await reply(0);
    expect(useGameStore.getState().pendingCpuFourthDown).toBeNull();
  });

  it('an old game reply cannot replace the new game decision', async () => {
    render(<PlayingPhase />);
    act(() => useGameStore.setState({ gameId: 'another-game' }));
    await reply(1, 'field_goal');
    await reply(0, 'punt');
    expect(useGameStore.getState().pendingCpuFourthDown).toEqual({ decision: 'field_goal', play: 'F' });
  });

  it('shows a current punt decision', async () => {
    render(<PlayingPhase />);
    await reply(0);
    expect(useGameStore.getState().pendingCpuFourthDown).toEqual({ decision: 'punt', play: 'P' });
    expect(replies).toHaveLength(1);
  });

  it('does not offer another CPU punt while its human penalty choice is pending', async () => {
    fetchMock.mockImplementation(url => {
      if (url.includes('/cpu-4th-down-decision/')) {
        return new Promise(resolve => replies.push(resolve));
      }
      if (url.endsWith('/execute')) {
        return Promise.resolve({ ok: true, json: async () => ({
          result: {
            play_type: 'punt', description: 'Punt penalty awaiting receiving team.',
            pending_penalty_decision: true,
            penalty_choice: { offended_team: 'defense',
              penalty_options: [{ description: 'Replay punt', yards: 10 }] },
          },
          game_state: { down: 4, player_offense: false, ball_position: 39 },
        }) });
      }
      throw new Error('Unexpected request: ' + url);
    });
    render(<PlayingPhase />);
    await reply(0);
    fireEvent.click(screen.getByRole('button', { name: 'EXECUTE PLAY' }));
    await act(async () => { await vi.advanceTimersByTimeAsync(2000); });

    expect(screen.getByRole('button', { name: /^\[1\]/ })).toBeVisible();
    expect(fetchMock.mock.calls.filter(([url]) => url.endsWith('/execute'))).toHaveLength(1);
    expect(replies).toHaveLength(1);
    expect(screen.queryByRole('button', { name: 'EXECUTE PLAY' })).not.toBeInTheDocument();
  });

  it('uses the completed go-for-it decision without asking for it again', async () => {
    render(<PlayingPhase />);
    await reply(0, 'go_for_it');
    expect(screen.getByText('Ravens are going for it on 4th down')).toBeVisible();
    fireEvent.click(screen.getByTestId('defense-play-a'));
    await act(async () => {});
    expect(replies).toHaveLength(1);
    expect(fetchMock.mock.calls.filter(([url]) => url.endsWith('/cpu-play'))).toHaveLength(1);
  });

  it.each([
    {
      scenario: 'human home',
      state: {
        humanIsHome: true,
        homeTeam: { name: 'Bengals', short_name: 'CIN', season: '2024' },
        awayTeam: { name: 'Ravens', short_name: 'BAL', season: '2024' },
      },
      expected: 'Ravens are going for it on 4th down',
    },
    {
      scenario: 'human away',
      state: {
        humanIsHome: false,
        homeTeam: { name: 'Bengals', short_name: 'CIN', season: '2024' },
        awayTeam: { name: 'Ravens', short_name: 'BAL', season: '2024' },
      },
      expected: 'Bengals are going for it on 4th down',
    },
    {
      scenario: 'mixed seasons with matching names',
      state: {
        humanIsHome: true,
        homeTeam: { name: 'Cardinals', short_name: 'ARI', season: '2024' },
        awayTeam: { name: 'Cardinals', short_name: 'STL', season: '1983' },
      },
      expected: '1983 Cardinals are going for it on 4th down',
    },
  ])('banner identifies the opponent for $scenario', async ({ state, expected }) => {
    useGameStore.setState(state);
    render(<PlayingPhase />);
    await reply(0, 'go_for_it');
    expect(screen.getByText(expected)).toBeVisible();
    expect(screen.queryByText(/CPU IS GOING FOR IT/i)).not.toBeInTheDocument();
  });

  it.each([
    {
      scenario: 'human home',
      state: {
        humanIsHome: true,
        homeTeam: { name: 'Bengals', short_name: 'CIN', season: '2024' },
        awayTeam: { name: 'Ravens', short_name: 'BAL', season: '2024' },
      },
      expected: 'Ravens 4th Down Decision',
    },
    {
      scenario: 'human away',
      state: {
        humanIsHome: false,
        homeTeam: { name: 'Bengals', short_name: 'CIN', season: '2024' },
        awayTeam: { name: 'Ravens', short_name: 'BAL', season: '2024' },
      },
      expected: 'Bengals 4th Down Decision',
    },
    {
      scenario: 'mixed seasons with matching names',
      state: {
        humanIsHome: true,
        homeTeam: { name: 'Cardinals', short_name: 'ARI', season: '2024' },
        awayTeam: { name: 'Cardinals', short_name: 'STL', season: '1983' },
      },
      expected: '1983 Cardinals 4th Down Decision',
    },
  ])('decision panel identifies the opponent for $scenario', async ({ state, expected }) => {
    useGameStore.setState(state);
    render(<PlayingPhase />);
    await reply(0, 'punt');
    expect(screen.getByText(expected)).toBeVisible();
    expect(screen.queryByText(/CPU 4TH DOWN DECISION/i)).not.toBeInTheDocument();
  });

  it('falls back to generic CPU wording when opponent metadata is missing', async () => {
    useGameStore.setState({ awayTeam: {} });
    render(<PlayingPhase />);
    await reply(0, 'go_for_it');
    expect(screen.getByText('CPU IS GOING FOR IT!')).toBeVisible();
  });

  it('falls back to the generic decision panel header without opponent metadata', async () => {
    useGameStore.setState({ awayTeam: {} });
    render(<PlayingPhase />);
    await reply(0, 'punt');
    expect(screen.getByText('CPU 4TH DOWN DECISION')).toBeVisible();
  });

  it('uses the opponent short name when its display name is blank', async () => {
    useGameStore.setState({
      awayTeam: { name: '   ', short_name: ' BAL ', season: '2024' },
    });
    render(<PlayingPhase />);
    await reply(0, 'go_for_it');
    expect(screen.getByText('BAL are going for it on 4th down')).toBeVisible();
  });

  it('falls back when the human side is unknown', async () => {
    useGameStore.setState({ humanIsHome: null });
    render(<PlayingPhase />);
    await reply(0, 'go_for_it');
    expect(screen.getByText('CPU IS GOING FOR IT!')).toBeVisible();
  });

  it('allows a defense click to retry a failed decision request', async () => {
    render(<PlayingPhase />);
    await reply(0, 'punt', false);
    fireEvent.click(screen.getByTestId('defense-play-a'));
    await act(async () => {});
    expect(replies).toHaveLength(2);
  });
});
