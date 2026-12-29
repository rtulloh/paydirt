vi.mock('../../runtime/gameFetch', async () => {
  const actual = await vi.importActual('../../runtime/gameFetch');
  return { ...actual, gameFetch: actual.rawGameFetch };
});
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import TeamSelectPhase from './TeamSelectPhase';
import { useGameStore } from '../../store/gameStore';

const profile = (team, label) => ({
  season: 2025,
  team,
  offense_identity: label.startsWith('Pass') ? 'pass_first' : 'run_first',
  offense_label: label,
  defense_identity: 'coverage_first',
  defense_label: 'Coverage-first defense',
  neutral_pass_rate: 0.612,
  first_down_run_rate: 0.416,
  blitz_rate: 0.166,
  pressure_rate: 0.209,
  base_front: '4-3',
  base_front_label: 'Base 4-3',
  base_front_advice: 'Base 4-3: four-man front, with nickel as the common sub-package.',
  offense_summary: `${label}: 61.2% neutral pass rate, 41.6% runs on 1st & 10`,
  defense_summary: 'Base 4-3, coverage-first defense: 16.6% blitz rate, 20.9% pressure rate',
  offense_coach_note: 'How to coach it: lean into early-down passing and play-action.',
  defense_coach_note: 'Your defense is coverage-first; protect against big plays.',
});

const profiledTeams = [
  { id: 'ravens', name: 'Ravens', short_name: 'BAL', tendencies: profile('Ravens', 'Run-first offense') },
  { id: 'bengals', name: 'Bengals', short_name: 'CIN', tendencies: profile('Bengals', 'Pass-first offense') },
];

const unprofiledTeams = [
  { id: 'alpha', name: 'Synthetic Alpha', short_name: 'ALP', tendencies: null },
  { id: 'beta', name: 'Synthetic Beta', short_name: 'BET', tendencies: null },
];

const initialState = useGameStore.getState();

function stubCatalog(teams) {
  vi.stubGlobal('fetch', vi.fn(async (url) => ({
    ok: true,
    json: async () => url.endsWith('/api/game/new')
      ? { game_id: 'g', game_state: {} }
      : url.includes('/api/teams')
        ? { teams }
        : { seasons: ['2025'] },
  })));
}

function stubSeasonCatalog(teamsBySeason, seasons = Object.keys(teamsBySeason)) {
  vi.stubGlobal('fetch', vi.fn(async (url) => ({
    ok: true,
    json: async () => url.endsWith('/api/game/new')
      ? { game_id: 'g', game_state: {} }
      : url.includes('/api/teams?season=')
        ? { teams: teamsBySeason[url.split('season=')[1]] || [] }
        : { seasons },
  })));
}

async function submittedBody() {
  const call = fetch.mock.calls.find(([url]) => url.endsWith('/api/game/new'));
  return JSON.parse(call[1].body);
}

describe('TeamSelectPhase Coach Assist', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    useGameStore.setState(initialState, true);
  });

  afterEach(() => {
    cleanup();
    vi.unstubAllGlobals();
  });

  it('shows identity cards and sends the chosen Coach Assist mode when profiles exist', async () => {
    stubCatalog(profiledTeams);
    render(<TeamSelectPhase onTeamSelected={vi.fn()} />);
    await screen.findByTestId('home-select');

    expect(screen.getByTestId('identity-card-home')).toHaveTextContent('Run-first offense');
    expect(screen.getByTestId('identity-card-away')).toHaveTextContent('Base 4-3');
    expect(screen.queryByText(/PROE/)).not.toBeInTheDocument();
    const group = screen.getByRole('group', { name: 'Coach Assist' });
    expect(group.querySelector('button[aria-pressed="true"]')).toHaveTextContent('Off');

    fireEvent.click(screen.getByRole('button', { name: 'Full' }));
    fireEvent.click(screen.getByRole('button', { name: 'hard' }));
    fireEvent.click(screen.getByRole('button', { name: 'AWAY' }));
    fireEvent.click(screen.getByRole('button', { name: 'START GAME' }));
    await waitFor(async () => expect(await submittedBody()).toMatchObject({
      difficulty: 'hard', play_as_home: false, coach_assist: 'full',
    }));
  });

  it.each([
    ['easy', 'hints'],
    ['medium', 'off'],
    ['hard', 'off'],
  ])('submits the default Coach Assist mode for %s', async (difficulty, expected) => {
    stubSeasonCatalog({
      2026: [
        { ...unprofiledTeams[0], tendencies: { ...profile('Synthetic Alpha', 'Run-first offense'), season: 2026 } },
        unprofiledTeams[1],
      ],
    });
    render(<TeamSelectPhase onTeamSelected={vi.fn()} />);
    await screen.findByTestId('home-select');
    fireEvent.click(screen.getByRole('button', { name: difficulty }));
    fireEvent.click(screen.getByRole('button', { name: 'START GAME' }));
    await waitFor(async () => expect(await submittedBody()).toMatchObject({
      difficulty,
      coach_assist: expected,
    }));
  });

  it('omits identity cards and Coach Assist controls when no profile exists', async () => {
    stubCatalog(unprofiledTeams);
    render(<TeamSelectPhase onTeamSelected={vi.fn()} />);
    await screen.findByTestId('home-select');

    expect(screen.queryByRole('group', { name: 'Coach Assist' })).not.toBeInTheDocument();
    expect(screen.queryByTestId('identity-card-home')).not.toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: 'START GAME' }));
    await waitFor(async () => expect((await submittedBody()).coach_assist).toBe('off'));
  });

  it('keeps Coach Assist available in a mixed-season game with only the home side profiled', async () => {
    stubSeasonCatalog({
      2025: [
        { id: 'ravens', name: 'Ravens', short_name: 'BAL', tendencies: profile('Ravens', 'Run-first offense') },
      ],
      2026: [
        { id: 'ironclads', name: 'Ironclads', short_name: 'HBI', tendencies: null },
      ],
    });
    render(<TeamSelectPhase onTeamSelected={vi.fn()} />);
    await screen.findByTestId('home-select');
    fireEvent.change(screen.getByTestId('away-season'), { target: { value: '2026' } });
    fireEvent.change(await screen.findByLabelText('Away team'), { target: { value: '2026/ironclads' } });

    expect(screen.getByRole('group', { name: 'Coach Assist' })).toBeVisible();
    expect(screen.getByTestId('identity-card-home')).toHaveTextContent('Run-first offense');
    expect(screen.queryByTestId('identity-card-away')).not.toBeInTheDocument();

    fireEvent.click(screen.getByRole('button', { name: 'Full' }));
    fireEvent.click(screen.getByRole('button', { name: 'START GAME' }));
    await waitFor(async () => expect(await submittedBody()).toMatchObject({
      player_team: '2025/ravens',
      player_season: '2025',
      opponent_team: '2026/ironclads',
      opponent_season: '2026',
      season: '2025',
      coach_assist: 'full',
    }));
  });

  it('supports a mixed-season road game when only the human away side is profiled', async () => {
    stubSeasonCatalog({
      2026: [
        { id: 'ironclads', name: 'Ironclads', short_name: 'HBI', tendencies: null },
        { id: 'thunderhawks', name: 'Thunderhawks', short_name: 'THU', tendencies: null },
      ],
      2025: [
        { id: 'ravens', name: 'Ravens', short_name: 'BAL', tendencies: profile('Ravens', 'Run-first offense') },
      ],
    }, ['2026', '2025']);
    render(<TeamSelectPhase onTeamSelected={vi.fn()} />);
    await screen.findByTestId('home-select');
    fireEvent.change(screen.getByTestId('away-season'), { target: { value: '2025' } });
    fireEvent.change(await screen.findByLabelText('Away team'), { target: { value: '2025/ravens' } });
    fireEvent.click(screen.getByRole('button', { name: 'AWAY' }));

    expect(screen.getByRole('group', { name: 'Coach Assist' })).toBeVisible();
    expect(screen.queryByTestId('identity-card-home')).not.toBeInTheDocument();
    expect(screen.getByTestId('identity-card-away')).toHaveTextContent('Run-first offense');

    fireEvent.click(screen.getByRole('button', { name: 'Full' }));
    fireEvent.click(screen.getByRole('button', { name: 'START GAME' }));
    await waitFor(async () => expect(await submittedBody()).toMatchObject({
      play_as_home: false,
      player_team: '2025/ravens',
      player_season: '2025',
      opponent_team: '2026/ironclads',
      opponent_season: '2026',
      coach_assist: 'full',
    }));
  });
});
