import { fireEvent, render, screen, within } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';
import TeamPicker from './TeamPicker';

const catalog = [
  { id: '1983/Cardinals', name: "St. Louis Cardinals", season: '1983', short_name: 'STL' },
  { id: '2024/Cardinals', name: 'Arizona Cardinals', season: '2024', short_name: 'ARI' },
  { id: '2024/Texans', name: 'Houston Texans', season: '2024', short_name: 'HOU' },
  { id: '1983/Buccaneers', name: 'Tampa Bay Buccaneers', season: '1983', short_name: 'TB' },
];

function renderPicker(props = {}) {
  const onSelect = vi.fn();
  render(<TeamPicker label="Home team" seasons={['1983', '2024']} teams={catalog} season="1983" value="" onSelect={onSelect} smallCatalogLimit={0} {...props} />);
  return { onSelect };
}

describe('TeamPicker', () => {
  it('searches only the selected season by default', () => {
    const { onSelect } = renderPicker();
    const combo = screen.getByRole('combobox', { name: 'Home team' });
    fireEvent.click(combo);
    fireEvent.change(combo, { target: { value: 'cardinals' } });
    const names = within(screen.getByRole('listbox')).getAllByRole('option').map(o => o.textContent);
    expect(names).toEqual(['St. Louis Cardinals 1983']);
    fireEvent.click(screen.getByRole('option', { name: /St. Louis Cardinals 1983/ }));
    expect(onSelect).toHaveBeenCalledWith(catalog[0]);
  });

  it('finds every edition when searching all seasons and keeps them distinct', () => {
    const { onSelect } = renderPicker();
    const combo = screen.getByRole('combobox', { name: 'Home team' });
    fireEvent.click(combo);
    fireEvent.click(screen.getByRole('button', { name: /search all seasons/i }));
    fireEvent.change(combo, { target: { value: 'cardinals' } });
    const names = within(screen.getByRole('listbox')).getAllByRole('option').map(o => o.textContent);
    expect(names).toEqual(['Arizona Cardinals 2024', 'St. Louis Cardinals 1983']);
    fireEvent.click(screen.getByRole('option', { name: /Arizona Cardinals 2024/ }));
    expect(onSelect).toHaveBeenCalledWith(catalog[1]);
  });

  it('supports keyboard selection and escape', () => {
    const { onSelect } = renderPicker();
    const combo = screen.getByRole('combobox', { name: 'Home team' });
    fireEvent.click(combo);
    fireEvent.keyDown(combo, { key: 'ArrowDown' });
    fireEvent.keyDown(combo, { key: 'Enter' });
    expect(onSelect).toHaveBeenCalled();
    fireEvent.click(screen.getByRole('combobox', { name: 'Home team' }));
    fireEvent.keyDown(screen.getByRole('combobox', { name: 'Home team' }), { key: 'Escape' });
    expect(screen.queryByRole('listbox')).toBeNull();
  });

  it('renders a native select for small catalogs', () => {
    const onSelect = vi.fn();
    render(<TeamPicker label="Away team" seasons={['1983']} teams={catalog.slice(0, 1)} season="1983" value="1983/Cardinals" onSelect={onSelect} smallCatalogLimit={1} />);
    const select = screen.getByLabelText('Away team');
    expect(select.tagName).toBe('SELECT');
    fireEvent.change(select, { target: { value: '1983/Cardinals' } });
    expect(onSelect).toHaveBeenCalledWith(catalog[0]);
  });
});
