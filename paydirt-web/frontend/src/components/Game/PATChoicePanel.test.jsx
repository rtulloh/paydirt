import { render, screen, fireEvent } from '@testing-library/react'
import { describe, it, expect, vi, beforeEach } from 'vitest'
import PATChoicePanel from './PATChoicePanel'

const TWO_POINT_KEYS = ['1', '2', '3', '4', '5', '6', '7', '8', '9']

describe('PATChoicePanel', () => {
  const mockOnPatKick = vi.fn()
  const mockOnPatTwoPoint = vi.fn()
  const mockOnCpuPat = vi.fn()
  const mockOnCpuTwoPoint = vi.fn()

  const renderPanel = (overrides = {}) => render(
    <PATChoicePanel
      canGoForTwo={true}
      cpuShouldGoForTwo={false}
      scoringTeamIsPlayer={true}
      onPatKick={mockOnPatKick}
      onPatTwoPoint={mockOnPatTwoPoint}
      onCpuPat={mockOnCpuPat}
      onCpuTwoPoint={mockOnCpuTwoPoint}
      {...overrides}
    />
  )

  beforeEach(() => {
    vi.clearAllMocks()
  })

  describe('Player Scoring', () => {
    it('renders extra point options when player scores', () => {
      renderPanel()

      expect(screen.getByText(/EXTRA POINT!/i)).toBeInTheDocument()
      expect(screen.getByText(/KICK XP \(1 PT\)/i)).toBeInTheDocument()
      expect(screen.getByText(/GO FOR 2!/i)).toBeInTheDocument()
    })

    it('does not show go for 2 option when not allowed', () => {
      renderPanel({ canGoForTwo: false })

      expect(screen.queryByText(/GO FOR 2!/i)).not.toBeInTheDocument()
    })
  })

  describe('CPU Scoring', () => {
    it('renders nothing when CPU scores (auto-handled)', () => {
      const { container } = renderPanel({ cpuShouldGoForTwo: true, scoringTeamIsPlayer: false })

      expect(container.firstChild).toBeNull()
    })
  })

  describe('Interactions - Player Scoring', () => {
    it('calls onPatKick when kick XP button clicked', () => {
      renderPanel()

      fireEvent.click(screen.getByRole('button', { name: /KICK XP/i }))

      expect(mockOnPatKick).toHaveBeenCalled()
    })

    it('opens the legal two-point play selection without submitting', () => {
      renderPanel()

      fireEvent.click(screen.getByRole('button', { name: /GO FOR 2!/i }))

      expect(mockOnPatTwoPoint).not.toHaveBeenCalled()
      expect(screen.getByText('SELECT TWO-POINT PLAY')).toBeInTheDocument()
      for (const key of TWO_POINT_KEYS) {
        expect(screen.getByTestId(`two-point-play-${key}`)).toBeInTheDocument()
      }
      for (const key of ['q', 'k', 'p', 'f']) {
        expect(screen.queryByTestId(`two-point-play-${key}`)).not.toBeInTheDocument()
      }
      expect(screen.getByRole('button', { name: 'TRY 2 POINTS', exact: true })).toBeDisabled()
    })

    it('submits the selected two-point play', () => {
      renderPanel()

      fireEvent.click(screen.getByRole('button', { name: /GO FOR 2!/i }))
      fireEvent.click(screen.getByTestId('two-point-play-6'))
      const submit = screen.getByRole('button', { name: 'TRY 2 POINTS', exact: true })
      expect(submit).toBeEnabled()

      fireEvent.click(submit)

      expect(mockOnPatTwoPoint).toHaveBeenCalledWith('6')
    })

    it('returns to the try choice from play selection without calling back', () => {
      renderPanel()

      fireEvent.click(screen.getByRole('button', { name: /GO FOR 2!/i }))
      fireEvent.click(screen.getByTestId('two-point-play-4'))
      fireEvent.click(screen.getByRole('button', { name: 'BACK', exact: true }))

      expect(screen.getByRole('button', { name: 'KICK XP (1 PT)', exact: true })).toBeVisible()
      expect(screen.getByRole('button', { name: 'GO FOR 2!', exact: true })).toBeVisible()
      expect(screen.queryByText('SELECT TWO-POINT PLAY')).not.toBeInTheDocument()
      expect(mockOnPatTwoPoint).not.toHaveBeenCalled()
    })

    it('returns to the choice when season eligibility turns off during selection', () => {
      const { rerender } = renderPanel()

      fireEvent.click(screen.getByRole('button', { name: /GO FOR 2!/i }))
      expect(screen.getByText('SELECT TWO-POINT PLAY')).toBeInTheDocument()

      rerender(
        <PATChoicePanel
          canGoForTwo={false}
          cpuShouldGoForTwo={false}
          scoringTeamIsPlayer={true}
          onPatKick={mockOnPatKick}
          onPatTwoPoint={mockOnPatTwoPoint}
          onCpuPat={mockOnCpuPat}
          onCpuTwoPoint={mockOnCpuTwoPoint}
        />
      )

      expect(screen.queryByText('SELECT TWO-POINT PLAY')).not.toBeInTheDocument()
      expect(screen.queryByRole('button', { name: 'GO FOR 2!', exact: true })).not.toBeInTheDocument()
      expect(screen.getByRole('button', { name: 'KICK XP (1 PT)', exact: true })).toBeVisible()
    })

    it('disables the selection and submit controls while the try is executing', () => {
      const { rerender } = renderPanel()

      fireEvent.click(screen.getByRole('button', { name: /GO FOR 2!/i }))
      fireEvent.click(screen.getByTestId('two-point-play-5'))
      rerender(
        <PATChoicePanel
          canGoForTwo={true}
          cpuShouldGoForTwo={false}
          scoringTeamIsPlayer={true}
          disabled={true}
          onPatKick={mockOnPatKick}
          onPatTwoPoint={mockOnPatTwoPoint}
          onCpuPat={mockOnCpuPat}
          onCpuTwoPoint={mockOnCpuTwoPoint}
        />
      )

      expect(screen.getByRole('button', { name: 'BACK', exact: true })).toBeDisabled()
      expect(screen.getByRole('button', { name: 'TRY 2 POINTS', exact: true })).toBeDisabled()
      expect(screen.getByTestId('two-point-play-5')).toBeDisabled()
    })
  })
})