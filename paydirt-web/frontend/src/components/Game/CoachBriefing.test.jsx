import { render, screen, fireEvent } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';
import CoachBriefing from './CoachBriefing';

const hintsBriefing = {
  briefing_id: 3,
  mode: 'hints',
  side: 'offense',
  own_lines: [
    'Pass-first offense: 61.2% neutral pass rate, 41.6% runs on 1st & 10.',
    'How to coach it: lean into early-down passing and play-action.',
  ],
  opponent_lines: [
    'Base 4-3, coverage-first defense: 16.6% blitz rate, 20.9% pressure rate.',
    'Coverage-first defense: they rarely send extra rushers; be patient and take the underneath completions.',
  ],
  observed_lines: ['Observed CPU blitz rate: 36% (4/11 calls).'],
  clock_tip: 'Two-minute warning: stop the clock with quick passes, sideline (+), no-huddle (N), spike (S), or timeout (T).',
  suggestions: [],
};

const fullBriefing = {
  ...hintsBriefing,
  mode: 'full',
  suggestions: [
    {
      key: '6',
      play: 'Short',
      label: 'Short Pass',
      target_yards: 5,
      target_rate: 78.0,
      success_rate: 100.0,
      avg_yards: 9.0,
      coverage: 0.64,
      limited_data: false,
      recently_called: false,
      explanation: '78% of evaluated chart outcomes reach target 5 yd',
    },
    {
      key: '4',
      play: 'Draw',
      label: 'Draw',
      target_yards: 5,
      target_rate: 44.0,
      success_rate: 72.0,
      avg_yards: 3.5,
      coverage: 0.86,
      limited_data: false,
      recently_called: false,
      explanation: '44% of evaluated chart outcomes reach target 5 yd',
    },
  ],
};

describe('CoachBriefing', () => {
  it('renders nothing when the engine has no briefing', () => {
    const { container } = render(<CoachBriefing briefing={null} coachAssist="hints" />);
    expect(container).toBeEmptyDOMElement();
  });

  it('renders a compact strip with identity, advice, observed sample, and clock guidance', () => {
    render(<CoachBriefing briefing={hintsBriefing} coachAssist="hints" />);
    expect(screen.getByRole('region', { name: 'Coach Assist briefing' })).toBeVisible();
    expect(screen.getByText(/Pass-first offense/)).toBeVisible();
    expect(screen.getByText(/lean into early-down passing/)).toBeVisible();
    expect(screen.getByText(/Coverage-first defense: they rarely/)).toBeVisible();
    expect(screen.getByText(/4\/11 calls/)).toBeVisible();
    expect(screen.getByText(/Two-minute warning/)).toBeVisible();
    expect(screen.queryByText(/Chart-only play suggestions/)).not.toBeInTheDocument();
    expect(screen.queryByText(/Recommended:/i)).not.toBeInTheDocument();
  });

  it('shows only the top chart-only suggestion in the strip and leaves full details to scouting', () => {
    render(<CoachBriefing briefing={fullBriefing} coachAssist="full" />);
    expect(screen.getByText(/Top chart suggestion/i)).toBeVisible();
    expect(screen.getByText(/Short Pass/)).toBeVisible();
    expect(screen.getByText(/target 5 yd: 78%/)).toBeVisible();
    expect(screen.queryByText('Draw')).not.toBeInTheDocument();
    expect(screen.queryByText('Chart-only play suggestions')).not.toBeInTheDocument();
    expect(screen.queryByText(/not conversion odds against a defense/i)).not.toBeInTheDocument();
    expect(screen.queryByText(/64% coverage/)).not.toBeInTheDocument();
    expect(screen.queryByText(/78% of evaluated chart outcomes/)).not.toBeInTheDocument();
    expect(screen.queryByText(/PROE/i)).not.toBeInTheDocument();
  });

  it('lets the player hide the panel, open scouting details, and change mode', () => {
    const onClose = vi.fn();
    const onModeChange = vi.fn();
    const onOpenScouting = vi.fn();
    render(
      <CoachBriefing
        briefing={hintsBriefing}
        coachAssist="hints"
        onClose={onClose}
        onModeChange={onModeChange}
        onOpenScouting={onOpenScouting}
      />,
    );
    fireEvent.click(screen.getByRole('button', { name: 'Hide panel' }));
    expect(onClose).toHaveBeenCalledTimes(1);
    fireEvent.click(screen.getByRole('button', { name: 'Scouting details' }));
    expect(onOpenScouting).toHaveBeenCalledTimes(1);
    fireEvent.click(screen.getByRole('button', { name: 'Full' }));
    expect(onModeChange).toHaveBeenCalledWith('full');
  });
});
