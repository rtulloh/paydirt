import React from 'react';
import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { afterEach, beforeEach, expect, it, vi } from 'vitest';
import SeasonDesk from './SeasonDesk';
import * as api from '../../runtime/campaigns';
import { gameLibrary } from '../../runtime/gameLibrary';
import { gameFetch } from '../../runtime/gameFetch';

vi.mock('../../runtime/nativeLibrary', () => ({ libraryTransport: { enabled: vi.fn(async () => false) } }));
vi.mock('../../runtime/gameLibrary', () => ({ gameLibrary: { list: vi.fn() } }));
vi.mock('../../runtime/campaigns', () => ({
  listCampaigns: vi.fn(), viewCampaign: vi.fn(), duplicateCampaign: vi.fn(),
  editCampaignSchedule: vi.fn(), createCampaign: vi.fn(), getCampaignTemplates: vi.fn(),
  saveCampaign: vi.fn(), startCampaignGame: vi.fn(), importCampaignFile: vi.fn(),
  exportCampaignFile: vi.fn(), simulateFixture: vi.fn(), advancePostseason: vi.fn(),
  removeCampaign: vi.fn(),
}));
vi.mock('../../runtime/gameFetch', () => ({ gameFetch: vi.fn() }));

const profile = (team, label) => ({
  season: 2026,
  team,
  offense_identity: 'run_first',
  offense_label: label,
  defense_identity: 'balanced',
  defense_label: 'Balanced defense',
  neutral_pass_rate: 0.464,
  first_down_run_rate: 0.585,
  blitz_rate: 0.259,
  pressure_rate: 0.203,
  base_front: '3-4',
  base_front_label: 'Base 3-4',
  base_front_advice: 'Base 3-4: four-linebacker front, hybrid looks, and pressure from the second level.',
  offense_summary: `${label}: 46.4% neutral pass rate, 58.5% runs on 1st & 10`,
  defense_summary: 'Base 3-4, balanced defense: 25.9% blitz rate, 20.3% pressure rate',
  offense_coach_note: 'How to coach it: establish the run on early downs and control the clock.',
  defense_coach_note: 'Balanced defense; match the situation.',
});

const teams = [
  { id: 'Ironclads', name: 'Ironclads', tendencies: profile('Ironclads', 'Run-first offense') },
  { id: 'Thunderhawks', name: 'Thunderhawks', tendencies: profile('Thunderhawks', 'Balanced offense') },
];

const campaign = {
  id: 'one',
  name: 'My first season',
  rules_season: '2026',
  participants: [
    { id: 'a', season: '2026', team_id: 'Ironclads', name: 'Ironclads' },
    { id: 'b', season: '2026', team_id: 'Thunderhawks', name: 'Thunderhawks' },
  ],
  fixtures: [{ id: 'f', week: 1, phase: 'REG', home_id: 'a', away_id: 'b', status: 'scheduled' }],
};

beforeEach(() => {
  vi.clearAllMocks();
  gameFetch.mockImplementation(async () => ({
    ok: true,
    json: async () => ({ seasons: ['2026'], teams }),
  }));
  api.listCampaigns.mockResolvedValue([{ id: 'one', campaign, revision: 1 }]);
  api.viewCampaign.mockImplementation(async (value) => ({
    ...value,
    standings: [{ id: 'a', name: 'Ironclads', season: '2026', wins: 0, losses: 0, ties: 0, points_for: 0, points_against: 0 }],
    statistics: [],
    leaders: {},
    ranking_policy: 'Win percentage, point differential, points for, name',
  }));
  api.getCampaignTemplates.mockResolvedValue([]);
  gameLibrary.list.mockResolvedValue([]);
});

afterEach(cleanup);

async function openGameSetup() {
  api.startCampaignGame.mockResolvedValue({ game_id: 'g', game_state: {}, campaign });
  render(<SeasonDesk onMenu={() => {}} onPlay={() => {}} />);
  await screen.findByRole('heading', { name: campaign.name });
  fireEvent.click(screen.getByRole('tab', { name: 'Schedule' }));
  fireEvent.click(screen.getByRole('button', { name: 'Play fixture' }));
  const dialog = within(screen.getByRole('dialog', { name: 'Game setup' }));
  await dialog.findByLabelText('Coach Assist');
  return dialog;
}

it.each([
  ['easy', 'hints'],
  ['medium', 'off'],
  ['hard', 'off'],
])('submits the default Coach Assist mode for %s', async (difficulty, expected) => {
  const dialog = await openGameSetup();
  fireEvent.change(dialog.getByLabelText('Difficulty'), { target: { value: difficulty } });
  expect(dialog.getByLabelText('Coach Assist')).toHaveValue(expected);
  fireEvent.click(dialog.getByRole('button', { name: 'Start game' }));

  await waitFor(() => expect(api.startCampaignGame).toHaveBeenCalledWith(
    expect.objectContaining({ id: 'one' }),
    'f',
    { human_is_home: true, difficulty, coach_assist: expected },
  ));
});

it('offers Coach Assist for profiled fixtures and forwards the choice to the campaign start', async () => {
  const dialog = await openGameSetup();
  const coachAssist = dialog.getByLabelText('Coach Assist');
  expect(coachAssist).toHaveValue('off');
  expect(dialog.getByTestId('campaign-identity')).toHaveTextContent('Run-first offense');
  fireEvent.change(coachAssist, { target: { value: 'full' } });
  fireEvent.change(dialog.getByLabelText('Difficulty'), { target: { value: 'hard' } });
  fireEvent.click(dialog.getByRole('button', { name: 'Start game' }));

  await waitFor(() => expect(api.startCampaignGame).toHaveBeenCalledWith(
    expect.objectContaining({ id: 'one' }),
    'f',
    { human_is_home: true, difficulty: 'hard', coach_assist: 'full' },
  ));
});
