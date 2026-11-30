import React from 'react';
import { cleanup, fireEvent, render, screen } from '@testing-library/react';
import { afterEach, expect, it, vi } from 'vitest';
import OvertimeAnnouncement from './OvertimeAnnouncement';

afterEach(cleanup);

const rules2025 = {
  format: 'modified_sudden_death',
  period_length_minutes: 10,
  max_periods_regular: 1,
  can_end_in_tie_regular: true,
  coin_toss_winner_receives: true,
};

const rules1983 = {
  format: 'sudden_death',
  period_length_minutes: 15,
  max_periods_regular: 1,
  can_end_in_tie_regular: true,
  coin_toss_winner_receives: true,
};

it('announces overtime, states the governing rules, and asks for the coin call', () => {
  const onCall = vi.fn();
  render(
    <OvertimeAnnouncement
      homeTeam={{ short_name: 'KC', name: 'Chiefs' }}
      awayTeam={{ short_name: 'DEN', name: 'Broncos' }}
      rules={rules2025}
      rulesSeason="2025"
      onCall={onCall}
    />,
  );

  expect(screen.getByTestId('overtime-announcement')).toBeInTheDocument();
  expect(screen.getByRole('heading', { name: 'OVERTIME' })).toBeInTheDocument();
  expect(screen.getByText(/End of regulation/i)).toBeInTheDocument();
  // The rules of the governing (home team's) season are on screen.
  expect(screen.getByTestId('overtime-rules')).toHaveTextContent('2025 rules');
  expect(screen.getByTestId('overtime-rules')).toHaveTextContent('10-minute overtime period');
  expect(screen.getByTestId('overtime-rules')).toHaveTextContent(/first-possession touchdown/i);
  expect(screen.getByTestId('overtime-rules')).toHaveTextContent(/field goal/i);
  expect(screen.getByTestId('overtime-rules')).toHaveTextContent(/tie/i);
  // The old unconditional "coin-toss winner receives" claim is gone.
  expect(screen.queryByText(/coin-toss winner receives the opening kickoff/i)).not.toBeInTheDocument();

  fireEvent.click(screen.getByTestId('ot-choose-heads'));
  expect(onCall).toHaveBeenCalledWith('heads');
});

it('describes sudden death without inventing a first-possession exception', () => {
  render(
    <OvertimeAnnouncement
      homeTeam={{ short_name: 'KC', name: 'Chiefs' }}
      awayTeam={{ short_name: 'DEN', name: 'Broncos' }}
      rules={rules1983}
      rulesSeason="1983"
      onCall={vi.fn()}
    />,
  );

  const rules = screen.getByTestId('overtime-rules');
  expect(rules).toHaveTextContent('15-minute overtime period');
  expect(rules).toHaveTextContent(/first score wins/i);
  expect(rules).not.toHaveTextContent(/first-possession touchdown/i);
});

it('shows the flip result and lets the toss winner choose to receive or kick', () => {
  const onChoice = vi.fn();
  render(
    <OvertimeAnnouncement
      homeTeam={{ short_name: 'KC', name: 'Chiefs' }}
      awayTeam={{ short_name: 'DEN', name: 'Broncos' }}
      rules={rules2025}
      rulesSeason="2025"
      toss={{ coinResult: 'heads', playerWonToss: true, choiceRequired: true }}
      onChoice={onChoice}
    />,
  );

  expect(screen.getByText(/It's heads/i)).toBeInTheDocument();
  expect(screen.getByText(/You won the toss/i)).toBeInTheDocument();
  fireEvent.click(screen.getByTestId('ot-choose-receive'));
  expect(onChoice).toHaveBeenCalledWith('receive');
  fireEvent.click(screen.getByTestId('ot-choose-kick'));
  expect(onChoice).toHaveBeenCalledWith('kick');
});

it('tells the player the opponent receives when the toss is lost', () => {
  render(
    <OvertimeAnnouncement
      homeTeam={{ short_name: 'KC', name: 'Chiefs' }}
      awayTeam={{ short_name: 'DEN', name: 'Broncos' }}
      rules={rules2025}
      rulesSeason="2025"
      toss={{ coinResult: 'tails', playerWonToss: false, choiceRequired: false }}
    />,
  );

  expect(screen.getByText(/You lost the toss/i)).toBeInTheDocument();
  expect(screen.getByText(/DEN elects to receive/i)).toBeInTheDocument();
});
