vi.mock('../../runtime/gameFetch', async () => { const actual = await vi.importActual('../../runtime/gameFetch'); return { ...actual, gameFetch: actual.rawGameFetch }; });
import { render, screen, fireEvent, waitFor, cleanup } from '@testing-library/react';
import { afterEach, beforeEach, describe, it, expect, vi } from 'vitest';
import TeamSelectPhase from './TeamSelectPhase';

const teams = [
  { id: 'alpha', name: 'Synthetic Alpha', short_name: 'ALP' },
  { id: 'beta', name: 'Synthetic Beta', short_name: 'BET' },
];
let selected;

beforeEach(() => {
  selected = vi.fn();
  vi.stubGlobal('fetch', vi.fn(async url => ({
    ok: true,
    json: async () => url.endsWith('/api/game/new')
      ? { game_id: 'g', game_state: {} }
      : url.includes('/api/teams')
        ? { teams }
        : { seasons: ['2026', '2099'] },
  })));
});
afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

const choose = async (label, value) => {
  const control = await screen.findByLabelText(label);
  fireEvent.change(control, { target: { value } });
};

describe('independent team edition selection', () => {
  it('keeps the player edition while choosing the same franchise in another opponent year', async () => {
    render(<TeamSelectPhase onTeamSelected={selected} />);
    await screen.findByTestId('home-select');
    fireEvent.change(screen.getByTestId('away-season'), { target: { value: '2099' } });
    await choose('Away team', '2099/alpha');
    fireEvent.click(screen.getByRole('button', { name: 'START GAME' }));
    await waitFor(() => expect(selected).toHaveBeenCalled());
    const body = JSON.parse(fetch.mock.calls.find(([url]) => url.endsWith('/api/game/new'))[1].body);
    expect(body).toMatchObject({
      player_team: '2026/alpha',
      opponent_team: '2099/alpha',
      player_season: '2026',
      opponent_season: '2099',
      season: '2026',
    });
  });

  it('swaps complete selections and updates the governing home year', async () => {
    render(<TeamSelectPhase onTeamSelected={selected} />);
    await screen.findByTestId('home-select');
    fireEvent.change(screen.getByTestId('away-season'), { target: { value: '2099' } });
    await choose('Away team', '2099/beta');
    fireEvent.click(screen.getByTestId('swap-sides'));
    expect(await screen.findByTestId('rules-banner')).toHaveTextContent('Playing under 2099 rules');
    fireEvent.click(screen.getByRole('button', { name: 'START GAME' }));
    await waitFor(() => expect(selected).toHaveBeenCalled());
    const body = JSON.parse(fetch.mock.calls.find(([url]) => url.endsWith('/api/game/new'))[1].body);
    expect(body).toMatchObject({ player_season: '2099', opponent_season: '2026', season: '2099' });
  });

  it('sends the controlled AWAY side as the player team when playing away', async () => {
    render(<TeamSelectPhase onTeamSelected={selected} />);
    await screen.findByTestId('home-select');
    // Home card stays 2026/alpha; the human controls the away side.
    fireEvent.click(screen.getByRole('button', { name: 'AWAY' }));
    fireEvent.click(screen.getByRole('button', { name: 'START GAME' }));
    await waitFor(() => expect(selected).toHaveBeenCalled());
    const body = JSON.parse(fetch.mock.calls.find(([url]) => url.endsWith('/api/game/new'))[1].body);
    // The backend treats play_as_home=false as opponent_team=home, so the
    // request must name the controlled away team as player_team.
    expect(body).toMatchObject({
      play_as_home: false,
      player_team: '2026/beta',
      player_season: '2026',
      opponent_team: '2026/alpha',
      opponent_season: '2026',
      season: '2026',
    });
  });

  it('keeps the player team at home when playing at home', async () => {
    render(<TeamSelectPhase onTeamSelected={selected} />);
    await screen.findByTestId('home-select');
    fireEvent.click(screen.getByRole('button', { name: 'START GAME' }));
    await waitFor(() => expect(selected).toHaveBeenCalled());
    const body = JSON.parse(fetch.mock.calls.find(([url]) => url.endsWith('/api/game/new'))[1].body);
    expect(body).toMatchObject({
      play_as_home: true,
      player_team: '2026/alpha',
      opponent_team: '2026/beta',
      season: '2026',
    });
  });

  it('keeps a default away team in the home season when that year has only one team', async () => {
    fetch.mockImplementation(async url => ({
      ok: true,
      json: async () => url.endsWith('/api/game/new')
        ? { game_id: 'g', game_state: {} }
        : url.includes('season=2026')
          ? { teams: [teams[0]] }
          : url.includes('season=2099')
            ? { teams }
            : { seasons: ['2026', '2099'] },
    }));
    render(<TeamSelectPhase onTeamSelected={selected} />);
    await screen.findByTestId('home-select');
    // The fallback must not pair a 2099 away edition with a 2026 season.
    expect(screen.getByRole('button', { name: /SELECT BOTH TEAMS/ })).toBeDisabled();
    fireEvent.change(screen.getByTestId('away-season'), { target: { value: '2099' } });
    await choose('Away team', '2099/beta');
    fireEvent.click(screen.getByRole('button', { name: 'START GAME' }));
    await waitFor(() => expect(selected).toHaveBeenCalled());
    const body = JSON.parse(fetch.mock.calls.find(([url]) => url.endsWith('/api/game/new'))[1].body);
    expect(body).toMatchObject({
      player_team: '2026/alpha',
      player_season: '2026',
      opponent_team: '2099/beta',
      opponent_season: '2099',
      season: '2026',
    });
  });

  it('does not let both sides use the same edition', async () => {
    render(<TeamSelectPhase onTeamSelected={selected} />);
    await screen.findByTestId('home-select');
    await waitFor(() => expect(screen.getByRole('button', { name: 'START GAME' })).toBeEnabled());
    await choose('Away team', '2026/alpha');
    await waitFor(() => expect(screen.getByText('SELECT BOTH TEAMS')).toBeVisible());
  });
});
