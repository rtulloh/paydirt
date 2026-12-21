import { render, screen, within } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';
import ScoutingDrawer from './ScoutingDrawer';

const ravens = {
  name: 'Ravens',
  season: 2025,
  tendencies: {
    season: 2025,
    offense_summary: 'Run-first offense: 46.4% neutral pass rate, 58.5% runs on 1st & 10',
    offense_coach_note: 'How to coach it: establish the run on early downs and control the clock.',
    defense_summary: 'Base 3-4, balanced defense: 25.9% blitz rate, 20.3% pressure rate',
    defense_coach_note: 'Balanced defense; match the situation.',
    base_front_label: 'Base 3-4',
    base_front_advice: 'Base 3-4: four-linebacker front, hybrid looks, and pressure from the second level.',
  },
};

const bengals = {
  name: 'Bengals',
  season: 2025,
  tendencies: {
    season: 2025,
    offense_summary: 'Pass-first offense: 61.2% neutral pass rate, 41.6% runs on 1st & 10',
    offense_coach_note: 'How to coach it: lean into early-down passing and play-action.',
    defense_summary: 'Base 4-3, coverage-first defense: 16.6% blitz rate, 20.9% pressure rate',
    defense_coach_note: 'Coverage-first defense; protect against big plays.',
    base_front_label: 'Base 4-3',
    base_front_advice: 'Base 4-3: four-man front, with nickel as the common sub-package.',
  },
};

const fullBriefing = {
  briefing_id: 4,
  mode: 'full',
  side: 'offense',
  own_lines: [
    'Pass-first offense: 61.2% neutral pass rate, 41.6% runs on 1st & 10.',
    'How to coach it: lean into early-down passing and play-action.',
  ],
  opponent_lines: [
    'Base 4-3, coverage-first defense: 16.6% blitz rate, 20.9% pressure rate.',
    'Coverage-first defense: they rarely send extra rushers; be patient and take the underneath completions.',
  ],
  observed_lines: [
    'Observed CPU blitz rate: 36% (4/11 calls).',
    'Note: Opponent has been passing consecutively this drive.',
  ],
  clock_tip: 'Two-minute warning: stop the clock with quick passes, sideline (+), no-huddle (N), spike (S), or timeout (T).',
  suggestions: [
    {
      key: '6', play: 'Short', label: 'Short Pass', target_yards: 5, target_rate: 78.0,
      success_rate: 100.0, avg_yards: 9.0, coverage: 0.64, limited_data: false,
      recently_called: false, explanation: '78% of evaluated chart outcomes reach target 5 yd',
    },
    {
      key: '4', play: 'Draw', label: 'Draw', target_yards: 5, target_rate: 44.0,
      success_rate: 72.0, avg_yards: 3.5, coverage: 0.86, limited_data: false,
      recently_called: false, explanation: '44% of evaluated chart outcomes reach target 5 yd',
    },
  ],
};

describe('ScoutingDrawer', () => {
  it('renders no dialog while closed', () => {
    const { container } = render(
      <ScoutingDrawer open={false} onClose={vi.fn()} homeTeam={ravens} awayTeam={bengals} humanIsHome briefing={fullBriefing} />,
    );
    expect(container).toBeEmptyDOMElement();
  });

  it('contains the full coaching briefing, observed reads, and chart-only suggestions', () => {
    render(
      <ScoutingDrawer open onClose={vi.fn()} homeTeam={ravens} awayTeam={bengals} humanIsHome briefing={fullBriefing} />,
    );
    const drawer = screen.getByRole('dialog', { name: 'Scouting details' });

    const currentBriefing = within(drawer).getByRole('region', { name: 'Current briefing' });
    expect(within(currentBriefing).getByText(/Pass-first offense/)).toBeVisible();
    expect(within(currentBriefing).getByText(/lean into early-down passing/)).toBeVisible();
    expect(within(currentBriefing).getByText(/Coverage-first defense: they rarely/)).toBeVisible();
    expect(within(currentBriefing).getByText(/Two-minute warning/)).toBeVisible();
    expect(within(drawer).getByText(/Observed CPU blitz rate/)).toBeVisible();
    expect(within(drawer).getByText(/passing consecutively this drive/)).toBeVisible();

    const suggestions = within(drawer).getByRole('region', { name: 'Chart-only play suggestions' });
    expect(within(suggestions).getByText('Chart-only play suggestions')).toBeVisible();
    expect(within(suggestions).getByText(/not conversion odds against a defense/i)).toBeVisible();
    expect(within(suggestions).getByText(/Short Pass/)).toBeVisible();
    expect(within(suggestions).getByText(/target 5 yd: 78%/)).toBeVisible();
    expect(within(suggestions).getByText(/64% coverage/)).toBeVisible();
    expect(within(suggestions).getByText(/78% of evaluated chart outcomes/)).toBeVisible();
    expect(within(suggestions).getByText('Draw')).toBeVisible();
    expect(within(suggestions).getByText(/44% of evaluated chart outcomes/)).toBeVisible();
    expect(within(drawer).queryByText(/PROE/i)).not.toBeInTheDocument();

    expect(within(drawer).getByText('2025 Ravens')).toBeVisible();
    expect(within(drawer).getByText('2025 Bengals')).toBeVisible();
    expect(within(drawer).getByText('Neutral pass rate')).toBeVisible();
  });

  it('omits the chart suggestion section when the briefing has no suggestions', () => {
    render(
      <ScoutingDrawer
        open
        onClose={vi.fn()}
        homeTeam={ravens}
        awayTeam={bengals}
        humanIsHome
        briefing={{ ...fullBriefing, mode: 'hints', suggestions: [] }}
      />,
    );
    const drawer = screen.getByRole('dialog', { name: 'Scouting details' });
    expect(within(drawer).queryByText('Chart-only play suggestions')).not.toBeInTheDocument();
  });
});
