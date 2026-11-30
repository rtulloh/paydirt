import React from 'react';
import { cleanup, fireEvent, render, screen } from '@testing-library/react';
import { afterEach, expect, it, vi } from 'vitest';
import OvertimeAnnouncement from './OvertimeAnnouncement';

afterEach(cleanup);

it('announces overtime and waits for acknowledgement before the kickoff', () => {
  const onContinue = vi.fn();
  render(
    <OvertimeAnnouncement
      homeTeam={{ short_name: 'KC', name: 'Chiefs' }}
      awayTeam={{ short_name: 'DEN', name: 'Broncos' }}
      onContinue={onContinue}
    />,
  );

  expect(screen.getByTestId('overtime-announcement')).toBeInTheDocument();
  expect(screen.getByRole('heading', { name: 'OVERTIME' })).toBeInTheDocument();
  expect(screen.getByText(/End of regulation/i)).toBeInTheDocument();
  expect(screen.getByText(/coin-toss winner receives the opening kickoff/i)).toBeInTheDocument();
  fireEvent.click(screen.getByTestId('overtime-continue'));
  expect(onContinue).toHaveBeenCalledOnce();
});
