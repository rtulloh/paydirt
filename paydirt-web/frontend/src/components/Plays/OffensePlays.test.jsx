import { render, screen, fireEvent } from '@testing-library/react'
import { describe, it, expect, vi, beforeEach } from 'vitest'
import { OffensePlays } from './OffensePlays'

describe('OffensePlays', () => {
  beforeEach(() => {
    vi.clearAllMocks()
  })

  it('renders all play buttons', () => {
    render(<OffensePlays onSelectPlay={vi.fn()} />)
    
    expect(screen.getByTestId('offense-play-1')).toBeDefined()
    expect(screen.getByTestId('offense-play-2')).toBeDefined()
    expect(screen.getByTestId('offense-play-3')).toBeDefined()
    expect(screen.getByTestId('offense-play-4')).toBeDefined()
    expect(screen.getByTestId('offense-play-5')).toBeDefined()
  })

  it('calls onSelectPlay when button clicked', () => {
    const mockSelect = vi.fn()
    render(<OffensePlays onSelectPlay={mockSelect} />)
    
    fireEvent.click(screen.getByTestId('offense-play-1'))
    expect(mockSelect).toHaveBeenCalledWith('1')
  })

  it('shows CPU selecting message when not human turn', () => {
    render(<OffensePlays onSelectPlay={vi.fn()} isHumanTurn={false} />)
    expect(screen.getByText(/CPU/)).toBeDefined()
  })

  it('marks the coach default while preserving the player selection', () => {
    render(<OffensePlays onSelectPlay={vi.fn()} defaultPlay="6" selectedPlay="7" />)
    expect(screen.getByTestId('offense-play-6').className).toContain('ring-amber-400')
    expect(screen.getByTestId('offense-default-6')).toBeInTheDocument()
    expect(screen.getByTestId('offense-play-7').className).toContain('ring-yellow-400')
    expect(screen.queryByTestId('offense-default-7')).not.toBeInTheDocument()
  })

  it('marks the top three coach suggestions with rank, color, and target rate', () => {
    const coachSuggestions = [
      { key: '6', label: 'Short Pass', target_rate: 78, explanation: '78% of evaluated chart outcomes reach target 5 yd' },
      { key: '4', label: 'Draw', target_rate: 44, explanation: '44% of evaluated chart outcomes reach target 5 yd' },
      { key: '9', label: 'TE Short/Long', target_rate: 86, explanation: '86% of evaluated chart outcomes reach target 5 yd' },
    ]
    render(<OffensePlays onSelectPlay={vi.fn()} defaultPlay="6" coachSuggestions={coachSuggestions} />)

    const top = screen.getByTestId('offense-play-6')
    expect(top).toHaveAttribute('data-coach-rank', '1')
    expect(top.className).toContain('ring-amber-400')
    expect(screen.getByTestId('offense-default-6')).toHaveTextContent('Default · 78%')

    const second = screen.getByTestId('offense-play-4')
    expect(second).toHaveAttribute('data-coach-rank', '2')
    expect(second.className).toContain('ring-sky-400')
    expect(screen.getByTestId('offense-coach-4')).toHaveTextContent('Coach 2 · 44%')

    const third = screen.getByTestId('offense-play-9')
    expect(third).toHaveAttribute('data-coach-rank', '3')
    expect(third.className).toContain('ring-violet-400')
    expect(screen.getByTestId('offense-coach-9')).toHaveTextContent('Coach 3 · 86%')

    expect(screen.getByTestId('offense-play-1')).not.toHaveAttribute('data-coach-rank')
    expect(screen.queryByTestId('offense-coach-1')).not.toBeInTheDocument()
    expect(screen.getByTestId('coach-play-legend')).toHaveTextContent('Coach top 3 · target %')
  })

  it('keeps the selected-play ring ahead of coach suggestion styling', () => {
    render(
      <OffensePlays
        onSelectPlay={vi.fn()}
        defaultPlay="6"
        selectedPlay="4"
        coachSuggestions={[ { key: '6', target_rate: 78 }, { key: '4', target_rate: 44 } ]}
      />,
    )

    const selected = screen.getByTestId('offense-play-4')
    expect(selected).toHaveAttribute('data-coach-rank', '2')
    expect(selected.className).toContain('ring-yellow-400')
    expect(selected.className).not.toContain('ring-sky-400')
    expect(screen.getByTestId('offense-coach-4')).toHaveTextContent('Coach 2 · 44%')
  })

  it('shows a standalone coach rank when the top suggestion is not the default', () => {
    render(
      <OffensePlays
        onSelectPlay={vi.fn()}
        defaultPlay="F"
        coachSuggestions={[ { key: '6', label: 'Short Pass', target_rate: 78 } ]}
      />,
    )

    expect(screen.getByTestId('offense-play-6')).toHaveAttribute('data-coach-rank', '1')
    expect(screen.getByTestId('offense-play-f')).toHaveAttribute('data-default', 'true')
    expect(screen.getByTestId('offense-coach-6')).toHaveTextContent('Coach 1 · 78%')
    expect(screen.queryByTestId('offense-default-6')).not.toBeInTheDocument()
  })

  it('handles keyboard shortcuts', () => {
    const mockSelect = vi.fn()
    render(<OffensePlays onSelectPlay={mockSelect} />)

    fireEvent.keyDown(window, { key: '8' })

    expect(mockSelect).toHaveBeenCalledWith('8')
  })

  it('ignores play shortcuts while typing in form controls', () => {
    const mockSelect = vi.fn()
    render(
      <>
        <input aria-label="Yardage" type="number" />
        <textarea aria-label="Notes" />
        <select aria-label="Direction"><option>Left</option></select>
        <div aria-label="Editable notes" contentEditable suppressContentEditableWarning>text</div>
        <OffensePlays onSelectPlay={mockSelect} />
      </>,
    )

    fireEvent.keyDown(screen.getByRole('spinbutton', { name: 'Yardage' }), { key: '8' })
    fireEvent.keyDown(screen.getByRole('textbox', { name: 'Notes' }), { key: 'P' })
    fireEvent.keyDown(screen.getByRole('combobox', { name: 'Direction' }), { key: '7' })
    fireEvent.keyDown(screen.getByLabelText('Editable notes'), { key: '9' })

    expect(mockSelect).not.toHaveBeenCalled()
  })

  it('keeps play shortcuts active when a checkbox has focus', () => {
    const mockSelect = vi.fn()
    render(
      <>
        <input aria-label="No Huddle" type="checkbox" />
        <OffensePlays onSelectPlay={mockSelect} />
      </>,
    )

    fireEvent.keyDown(screen.getByRole('checkbox', { name: 'No Huddle' }), { key: '8' })

    expect(mockSelect).toHaveBeenCalledWith('8')
  })
})
