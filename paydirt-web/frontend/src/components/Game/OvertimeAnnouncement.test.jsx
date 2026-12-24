import React from 'react';
import { cleanup, fireEvent, render, screen } from '@testing-library/react';
import { afterEach, expect, it, vi } from 'vitest';
import OvertimeAnnouncement from './OvertimeAnnouncement';

afterEach(cleanup);

const rules2025 = {
  format: 'both_possession',
  format_playoff: 'both_possession',
  period_length_minutes: 10,
  period_length_minutes_playoff: 15,
  max_periods_regular: 1,
  can_end_in_tie_regular: true,
  coin_toss_winner_receives: true,
};

const rules2024 = {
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
  expect(screen.getByTestId('overtime-rules')).toHaveTextContent(/both teams get an opportunity/i);
  expect(screen.getByTestId('overtime-rules')).toHaveTextContent(/first-possession touchdown/i);
  expect(screen.getByTestId('overtime-rules')).toHaveTextContent(/field goal/i);
  expect(screen.getByTestId('overtime-rules')).toHaveTextContent(/tie/i);
  expect(screen.getByTestId('overtime-rules')).toHaveTextContent(
    'After both teams have possessed, the team with the lead wins; if tied, the next score wins.',
  );
  // The old unconditional "coin-toss winner receives" claim is gone.
  expect(screen.queryByText(/coin-toss winner receives the opening kickoff/i)).not.toBeInTheDocument();

  fireEvent.click(screen.getByTestId('ot-choose-heads'));
  expect(onCall).toHaveBeenCalledWith('heads');
});

it('describes modified sudden death for 2024 and earlier', () => {
  render(
    <OvertimeAnnouncement
      homeTeam={{ short_name: 'KC', name: 'Chiefs' }}
      awayTeam={{ short_name: 'DEN', name: 'Broncos' }}
      rules={rules2024}
      rulesSeason="2024"
      onCall={vi.fn()}
    />,
  );

  expect(screen.getByTestId('overtime-rules')).toHaveTextContent(
    /first-possession touchdown wins/i,
  );
});

it('uses the 15-minute playoff period and does not promise a tie', () => {
  render(
    <OvertimeAnnouncement
      homeTeam={{ short_name: 'KC', name: 'Chiefs' }}
      awayTeam={{ short_name: 'DEN', name: 'Broncos' }}
      rules={{ ...rules2025, is_playoff: true }}
      rulesSeason="2025"
      onCall={vi.fn()}
    />,
  );

  const rules = screen.getByTestId('overtime-rules');
  expect(rules).toHaveTextContent('15-minute overtime period');
  expect(rules).toHaveTextContent(/both teams get an opportunity/i);
  expect(rules).not.toHaveTextContent(/game is a tie/i);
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

it('asks the human to choose first possession in the third overtime', () => {
  const onChoice = vi.fn();
  render(
    <OvertimeAnnouncement
      homeTeam={{ short_name: 'KC', name: 'Chiefs' }}
      awayTeam={{ short_name: 'DEN', name: 'Broncos' }}
      rules={rules2025}
      rulesSeason="2025"
      period={3}
      decisionType="choice"
      choiceTeam="home"
      humanIsHome
      onChoice={onChoice}
    />,
  );

  expect(screen.getByText(/Third overtime/i)).toBeInTheDocument();
  expect(screen.queryByTestId('ot-choose-heads')).not.toBeInTheDocument();
  expect(screen.queryByText(/It's null/i)).not.toBeInTheDocument();
  fireEvent.click(screen.getByTestId('ot-choose-receive'));
  expect(onChoice).toHaveBeenCalledWith('receive');
});

it('names the opponent when the CPU owns the third-overtime choice', () => {
  const onContinue = vi.fn();
  render(
    <OvertimeAnnouncement
      homeTeam={{ short_name: 'KC', name: 'Chiefs' }}
      awayTeam={{ short_name: 'DEN', name: 'Broncos' }}
      rules={rules2025}
      rulesSeason="2025"
      period={3}
      decisionType="choice"
      choiceTeam="away"
      humanIsHome
      onContinue={onContinue}
    />,
  );

  expect(screen.getByText(/Third overtime/i)).toBeInTheDocument();
  expect(screen.getByText(/DEN elects to receive/i)).toBeInTheDocument();
  fireEvent.click(screen.getByTestId('overtime-continue'));
  expect(onContinue).toHaveBeenCalled();
});

it('calls for a fresh coin toss in the fifth overtime', () => {
  render(
    <OvertimeAnnouncement
      homeTeam={{ short_name: 'KC', name: 'Chiefs' }}
      awayTeam={{ short_name: 'DEN', name: 'Broncos' }}
      rules={rules2025}
      rulesSeason="2025"
      period={5}
      decisionType="toss"
      onCall={vi.fn()}
    />,
  );

  expect(screen.getByText(/Fifth overtime/i)).toBeInTheDocument();
  expect(screen.getByText(/Call the overtime coin toss/i)).toBeInTheDocument();
  expect(screen.getByTestId('ot-choose-heads')).toBeInTheDocument();
});

it.each([
  { period: 1, choiceTeam: 'home', human: true },
  { period: 1, choiceTeam: 'away', human: false },
  { period: 5, choiceTeam: 'home', human: true },
  { period: 5, choiceTeam: 'away', human: false },
])('restores the overtime choice in period $period for $choiceTeam without a coin call', ({
  period, choiceTeam, human,
}) => {
  const onChoice = vi.fn();
  const onContinue = vi.fn();
  render(
    <OvertimeAnnouncement
      homeTeam={{ short_name: 'KC', name: 'Chiefs' }}
      awayTeam={{ short_name: 'DEN', name: 'Broncos' }}
      rules={rules2025}
      rulesSeason="2025"
      period={period}
      decisionType="choice"
      choiceTeam={choiceTeam}
      humanIsHome
      onChoice={onChoice}
      onContinue={onContinue}
    />,
  );

  expect(screen.queryByTestId('ot-choose-heads')).not.toBeInTheDocument();
  expect(screen.queryByTestId('ot-choose-tails')).not.toBeInTheDocument();
  if (human) {
    expect(screen.getByTestId('ot-choose-receive')).toBeInTheDocument();
    expect(screen.queryByTestId('overtime-continue')).not.toBeInTheDocument();
  } else {
    expect(screen.getByText(/DEN elects to receive/i)).toBeInTheDocument();
    expect(screen.getByTestId('overtime-continue')).toBeInTheDocument();
    expect(screen.queryByTestId('ot-choose-receive')).not.toBeInTheDocument();
  }
});
