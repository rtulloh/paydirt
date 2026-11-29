import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import TeamSelectPhase from './TeamSelectPhase';

vi.mock('../../runtime/gameFetch', async () => {
  const actual = await vi.importActual('../../runtime/gameFetch');
  return { ...actual, gameFetch: actual.rawGameFetch };
});

const teams = [
  { id: 'alpha', name: 'Synthetic Alpha', short_name: 'ALP' },
  { id: 'beta', name: 'Synthetic Beta', short_name: 'BET' },
];
const response = body => ({ ok: true, json: async () => body });

describe('Team catalog loading', () => {
  beforeEach(() => vi.stubGlobal('fetch', vi.fn()));
  afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

  it('shows loading until every season catalog has loaded', async () => {
    let resolveTeams;
    const pending = new Promise(resolve => { resolveTeams = resolve; });
    fetch.mockImplementation(async url => {
      if (url.includes('/api/seasons')) return response({ seasons: ['2026'] });
      return pending;
    });
    render(<TeamSelectPhase />);
    expect(screen.getByText(/Loading teams/i)).toBeVisible();
    resolveTeams(response({ teams }));
    expect(await screen.findByTestId('home-select')).toBeVisible();
    expect(screen.queryByText(/Loading teams/i)).not.toBeInTheDocument();
  });

  it('starts with a default home/away pair so START GAME is immediately usable', async () => {
    fetch.mockImplementation(async url => response(
      url.includes('/api/seasons') ? { seasons: ['2026'] } : { teams }
    ));
    render(<TeamSelectPhase />);
    expect(await screen.findByRole('button', { name: 'START GAME' })).toBeEnabled();
    expect(screen.getByLabelText('Home team')).toHaveValue('2026/alpha');
    expect(screen.getByLabelText('Away team')).toHaveValue('2026/beta');
  });

  it('reports a failed season request and retries startup', async () => {
    fetch.mockRejectedValueOnce(new Error('Network unavailable'))
      .mockImplementation(async url => response(
        url.includes('/api/seasons') ? { seasons: ['2026'] } : { teams }
      ));
    render(<TeamSelectPhase />);
    expect(await screen.findByRole('alert')).toHaveTextContent(/could not load the team catalog/i);
    fireEvent.click(screen.getByRole('button', { name: 'Retry' }));
    expect(await screen.findByTestId('home-select')).toBeVisible();
  });

  it('reports a failed team request and retries the catalog', async () => {
    fetch.mockImplementationOnce(async () => response({ seasons: ['2026'] }))
      .mockRejectedValueOnce(new Error('Teams unavailable'))
      .mockImplementation(async url => response(
        url.includes('/api/seasons') ? { seasons: ['2026'] } : { teams }
      ));
    render(<TeamSelectPhase />);
    expect(await screen.findByRole('alert')).toHaveTextContent(/could not load the team catalog/i);
    fireEvent.click(screen.getByRole('button', { name: 'Retry' }));
    expect(await screen.findByTestId('home-select')).toBeVisible();
  });

  it('explains an empty season catalog without leaving a loading indicator', async () => {
    fetch.mockImplementation(async () => response({ seasons: [] }));
    render(<TeamSelectPhase />);
    expect(await screen.findByText(/no teams available/i)).toBeVisible();
    expect(screen.queryByText(/Loading teams/i)).not.toBeInTheDocument();
  });

  it('does not offer a start button when a season has no teams', async () => {
    fetch.mockImplementation(async url => response(
      url.includes('/api/seasons') ? { seasons: ['2026'] } : { teams: [] }
    ));
    render(<TeamSelectPhase />);
    await waitFor(() => expect(screen.queryByText(/Loading teams/i)).not.toBeInTheDocument());
    expect(screen.getByText('SELECT BOTH TEAMS')).toBeVisible();
    expect(screen.getByRole('button', { name: /SELECT BOTH TEAMS/ })).toBeDisabled();
  });
});
