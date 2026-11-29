import { fireEvent, render, screen } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';
import MatchupBuilder from './MatchupBuilder';

const teams = [
  { id: '1983/Cardinals', name: 'St. Louis Cardinals', season: '1983' },
  { id: '1983/Buccaneers', name: 'Tampa Bay Buccaneers', season: '1983' },
  { id: '2024/Texans', name: 'Houston Texans', season: '2024' },
  { id: '2024/Cardinals', name: 'Arizona Cardinals', season: '2024' },
];

function renderBuilder(overrides = {}) {
  const props = {
    seasons: ['1983', '2024'], teams,
    home: { season: '1983', teamId: '1983/Cardinals' },
    away: { season: '2024', teamId: '2024/Texans' },
    onHomeChange: vi.fn(), onAwayChange: vi.fn(), onSwap: vi.fn(), onUseSameSeason: vi.fn(),
    ...overrides,
  };
  render(<MatchupBuilder {...props} />);
  return props;
}

describe('MatchupBuilder', () => {
  it('shows both sides at once with independent season and team controls', () => {
    renderBuilder();
    expect(screen.getByLabelText('Home team')).toHaveValue('1983/Cardinals');
    expect(screen.getByLabelText('Away team')).toHaveValue('2024/Texans');
    expect(screen.getByTestId('home-season')).toHaveValue('1983');
    expect(screen.getByTestId('away-season')).toHaveValue('2024');
  });

  it('changes a season without disturbing the other side', () => {
    const props = renderBuilder();
    fireEvent.change(screen.getByTestId('away-season'), { target: { value: '1983' } });
    expect(props.onAwayChange).toHaveBeenCalledWith({ season: '1983', teamId: '' });
    expect(props.onHomeChange).not.toHaveBeenCalled();
  });

  it('carries the same franchise across seasons when it exists', () => {
    const props = renderBuilder();
    fireEvent.change(screen.getByTestId('home-season'), { target: { value: '2024' } });
    expect(props.onHomeChange).toHaveBeenCalledWith({ season: '2024', teamId: '2024/Cardinals' });
  });

  it('offers swap and same-season actions', () => {
    const props = renderBuilder();
    fireEvent.click(screen.getByTestId('swap-sides'));
    fireEvent.click(screen.getByTestId('same-season'));
    expect(props.onSwap).toHaveBeenCalled();
    expect(props.onUseSameSeason).toHaveBeenCalled();
  });

  it('announces the home season as the rules year', () => {
    renderBuilder();
    expect(screen.getByTestId('rules-banner')).toHaveTextContent('1983 rules');
  });
});
