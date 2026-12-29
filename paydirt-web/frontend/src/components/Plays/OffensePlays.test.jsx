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
