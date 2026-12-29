import { render, screen, fireEvent } from '@testing-library/react'
import { describe, it, expect, vi, beforeEach } from 'vitest'
import { DefensePlays } from './DefensePlays'

describe('DefensePlays', () => {
  beforeEach(() => {
    vi.clearAllMocks()
  })

  it('renders all defense play buttons', () => {
    render(<DefensePlays onSelectPlay={vi.fn()} />)
    
    expect(screen.getByTestId('defense-play-a')).toBeDefined()
    expect(screen.getByTestId('defense-play-b')).toBeDefined()
    expect(screen.getByTestId('defense-play-c')).toBeDefined()
    expect(screen.getByTestId('defense-play-d')).toBeDefined()
    expect(screen.getByTestId('defense-play-e')).toBeDefined()
  })

  it('calls onSelectPlay when button clicked', () => {
    const mockSelect = vi.fn()
    render(<DefensePlays onSelectPlay={mockSelect} />)
    
    fireEvent.click(screen.getByTestId('defense-play-a'))
    expect(mockSelect).toHaveBeenCalledWith('A')
  })

  it('highlights selected play', () => {
    render(<DefensePlays selectedPlay="B" onSelectPlay={vi.fn()} />)
    const button = screen.getByTestId('defense-play-b')
    expect(button.className).toContain('play-button-selected')
  })

  it('disables buttons when disabled prop is true', () => {
    render(<DefensePlays onSelectPlay={vi.fn()} disabled={true} />)
    const button = screen.getByTestId('defense-play-a')
    expect(button.className).toContain('cursor-not-allowed')
  })

  it('shows CPU selecting message when not human turn', () => {
    render(<DefensePlays onSelectPlay={vi.fn()} isHumanTurn={false} />)
    expect(screen.getByText(/CPU is selecting/)).toBeDefined()
  })

  it('handles keyboard shortcuts', () => {
    const mockSelect = vi.fn()
    render(<DefensePlays onSelectPlay={mockSelect} />)
    
    fireEvent.keyDown(window, { key: 'C' })
    expect(mockSelect).toHaveBeenCalledWith('C')
    
    fireEvent.keyDown(window, { key: 'E' })
    expect(mockSelect).toHaveBeenCalledWith('E')
  })

  it('ignores formation shortcuts while typing in form controls', () => {
    const mockSelect = vi.fn()
    render(
      <>
        <input aria-label="Yardage" type="number" />
        <textarea aria-label="Notes" />
        <select aria-label="Direction"><option>Left</option></select>
        <div aria-label="Editable notes" contentEditable suppressContentEditableWarning>text</div>
        <DefensePlays onSelectPlay={mockSelect} />
      </>,
    )

    fireEvent.keyDown(screen.getByRole('spinbutton', { name: 'Yardage' }), { key: 'A' })
    fireEvent.keyDown(screen.getByRole('textbox', { name: 'Notes' }), { key: 'B' })
    fireEvent.keyDown(screen.getByRole('combobox', { name: 'Direction' }), { key: 'C' })
    fireEvent.keyDown(screen.getByLabelText('Editable notes'), { key: 'D' })

    expect(mockSelect).not.toHaveBeenCalled()
  })

  it('keeps formation shortcuts active when a checkbox has focus', () => {
    const mockSelect = vi.fn()
    render(
      <>
        <input aria-label="Timeout" type="checkbox" />
        <DefensePlays onSelectPlay={mockSelect} />
      </>,
    )

    fireEvent.keyDown(screen.getByRole('checkbox', { name: 'Timeout' }), { key: 'C' })

    expect(mockSelect).toHaveBeenCalledWith('C')
  })

  it('displays formation names', () => {
    render(<DefensePlays onSelectPlay={vi.fn()} />)
    expect(screen.getByText('Standard')).toBeDefined()
    expect(screen.getByRole('button', { name: 'B Short Yardage' })).toBeVisible()
    expect(screen.getByRole('button', { name: 'C Spread' })).toBeVisible()
    expect(screen.getByRole('button', { name: 'D Short Pass' })).toBeVisible()
    expect(screen.getByRole('button', { name: 'E Long Pass' })).toBeVisible()
    expect(screen.getByRole('button', { name: 'F Blitz' })).toBeVisible()
  })

  it('marks the coach default without changing accessible formation names', () => {
    render(<DefensePlays onSelectPlay={vi.fn()} defaultPlay="D" selectedPlay="A" />)
    expect(screen.getByTestId('defense-play-d').className).toContain('ring-amber-')
    expect(screen.getByTestId('defense-default-d')).toBeInTheDocument()
    expect(screen.getByTestId('defense-play-a').className).toContain('play-button-selected')
    expect(screen.getByRole('button', { name: 'D Short Pass' })).toBeVisible()
  })
})
