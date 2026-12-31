import { render, screen, fireEvent, within } from '@testing-library/react'
import { describe, it, expect, vi } from 'vitest'
import { GameOver } from './GameOver'

describe('GameOver', () => {
  it('renders the game over screen', () => {
    render(
      <GameOver 
        homeTeam={{ name: 'Home Team', short_name: 'HM' }}
        awayTeam={{ name: 'Away Team', short_name: 'AW' }}
        homeScore={21}
        awayScore={17}
        onNewGame={vi.fn()}
      />
    )
    expect(screen.getByTestId('game-over')).toBeDefined()
    expect(screen.getByText('GAME OVER')).toBeDefined()
  })

  it('displays final scores', () => {
    render(
      <GameOver 
        homeTeam={{ name: 'Home Team', short_name: 'HM' }}
        awayTeam={{ name: 'Away Team', short_name: 'AW' }}
        homeScore={21}
        awayScore={17}
        onNewGame={vi.fn()}
      />
    )
    expect(screen.getByTestId('home-score').textContent).toBe('21')
    expect(screen.getByTestId('away-score').textContent).toBe('17')
  })

  it('shows winner when home wins', () => {
    render(
      <GameOver 
        homeTeam={{ name: 'Home Team', short_name: 'HM' }}
        awayTeam={{ name: 'Away Team', short_name: 'AW' }}
        homeScore={21}
        awayScore={17}
        onNewGame={vi.fn()}
      />
    )
    expect(screen.getByText('Home Team WINS!')).toBeDefined()
  })

  it('shows winner when away wins', () => {
    render(
      <GameOver 
        homeTeam={{ name: 'Home Team', short_name: 'HM' }}
        awayTeam={{ name: 'Away Team', short_name: 'AW' }}
        homeScore={17}
        awayScore={21}
        onNewGame={vi.fn()}
      />
    )
    expect(screen.getByText('Away Team WINS!')).toBeDefined()
  })

  it('shows tie when scores are equal', () => {
    render(
      <GameOver 
        homeTeam={{ name: 'Home Team', short_name: 'HM' }}
        awayTeam={{ name: 'Away Team', short_name: 'AW' }}
        homeScore={17}
        awayScore={17}
        onNewGame={vi.fn()}
      />
    )
    expect(screen.getByText("IT'S A TIE!")).toBeDefined()
  })

  it('calls onNewGame when button is clicked', () => {
    const mockOnNewGame = vi.fn()
    render(
      <GameOver 
        homeTeam={{ name: 'Home Team', short_name: 'HM' }}
        awayTeam={{ name: 'Away Team', short_name: 'AW' }}
        homeScore={21}
        awayScore={17}
        onNewGame={mockOnNewGame}
      />
    )
    fireEvent.click(screen.getByTestId('new-game-button'))
    expect(mockOnNewGame).toHaveBeenCalled()
  })
})

describe('GameOver box score and play log', () => {
  const teams = {
    homeTeam: { name: 'Home Team', short_name: 'HM' },
    awayTeam: { name: 'Away Team', short_name: 'AW' },
  }
  const homeStats = {
    first_downs: 18, total_yards: 342, rushing_yards: 131, passing_yards: 229,
    net_passing_yards: 212, turnovers: 1, interceptions_thrown: 1, fumbles_lost: 0,
    penalties: 4, penalty_yards: 35, sacks: 3, sack_yards: 17,
  }
  const awayStats = {
    first_downs: 12, total_yards: 280, rushing_yards: 90, passing_yards: 210,
    net_passing_yards: 202, turnovers: 2, interceptions_thrown: 1, fumbles_lost: 1,
    penalties: 2, penalty_yards: 10, sacks: 1, sack_yards: 8,
  }
  const plays = [
    { quarter: 4, timeRemaining: 5, offenseTeam: 'AW', defenseTeam: 'HM', description: 'Earlier play' },
    { quarter: 4, timeRemaining: 0, offenseTeam: 'AW', defenseTeam: 'HM', description: 'Final onside kick FAILED' },
  ]

  it('renders a labeled final box score for both teams', () => {
    render(
      <GameOver
        {...teams}
        homeScore={24}
        awayScore={21}
        homeStats={homeStats}
        awayStats={awayStats}
        onNewGame={vi.fn()}
      />
    )

    const box = screen.getByTestId('game-over-box-score')
    for (const label of [
      'First downs', 'Total yards', 'Rushing yards', 'Net passing yards',
      'Gross passing yards', 'Turnovers', 'Interceptions thrown', 'Fumbles lost',
      'Penalties', 'Penalty yards', 'Sacks allowed', 'Sack yards lost',
    ]) {
      expect(within(box).getByText(label)).toBeInTheDocument()
    }
    expect(within(box).getByTestId('away-total-yards')).toHaveTextContent('280')
    expect(within(box).getByTestId('home-net-passing-yards')).toHaveTextContent('212')
    expect(within(box).getByTestId('home-sacks')).toHaveTextContent('3')
    expect(within(box).getByTestId('away-penalty-yards')).toHaveTextContent('10')
  })

  it('renders legacy null turnover components as unavailable and omits absent rows', () => {
    render(
      <GameOver
        {...teams}
        homeScore={21}
        awayScore={17}
        homeStats={{ turnovers: 2, interceptions_thrown: null, fumbles_lost: null }}
        awayStats={{ turnovers: 1, interceptions_thrown: 1, fumbles_lost: 0 }}
        onNewGame={vi.fn()}
      />
    )

    const box = screen.getByTestId('game-over-box-score')
    expect(within(box).getByTestId('home-interceptions-thrown')).toHaveTextContent('—')
    expect(within(box).getByTestId('away-interceptions-thrown')).toHaveTextContent('1')
    expect(within(box).getByTestId('home-fumbles-lost')).toHaveTextContent('—')
    expect(within(box).queryByText('Total yards')).not.toBeInTheDocument()
  })

  it('degrades gracefully when no team stats are present', () => {
    render(
      <GameOver {...teams} homeScore={21} awayScore={17} onNewGame={vi.fn()} />
    )

    expect(screen.getByTestId('game-over')).toBeInTheDocument()
    expect(screen.getByTestId('box-score-unavailable')).toBeInTheDocument()
    expect(screen.queryByTestId('game-over-box-score')).not.toBeInTheDocument()
  })

  it('toggles the full play log and shows the final play when opened', () => {
    render(
      <GameOver
        {...teams}
        homeScore={24}
        awayScore={21}
        homeStats={homeStats}
        awayStats={awayStats}
        playLog={plays}
        onNewGame={vi.fn()}
      />
    )

    const toggle = screen.getByTestId('toggle-play-log')
    expect(screen.queryByTestId('game-over-play-log')).not.toBeInTheDocument()
    expect(toggle).toHaveAttribute('aria-expanded', 'false')
    expect(toggle).toHaveTextContent('SHOW PLAY LOG')

    fireEvent.click(toggle)
    const log = screen.getByTestId('game-over-play-log')
    expect(log).toBeInTheDocument()
    expect(within(log).getByText('Final onside kick FAILED')).toBeInTheDocument()
    expect(within(log).getByText('Earlier play')).toBeInTheDocument()
    expect(toggle).toHaveAttribute('aria-expanded', 'true')
    expect(toggle).toHaveTextContent('HIDE PLAY LOG')

    fireEvent.click(toggle)
    expect(screen.queryByTestId('game-over-play-log')).not.toBeInTheDocument()
  })

  it('renders empty play history gracefully when the log is opened', () => {
    render(
      <GameOver {...teams} homeScore={21} awayScore={17} playLog={[]} onNewGame={vi.fn()} />
    )

    fireEvent.click(screen.getByTestId('toggle-play-log'))
    expect(screen.getByTestId('game-over-play-log')).toBeInTheDocument()
    expect(screen.getByText('No plays yet')).toBeInTheDocument()
  })

  it('does not synthesize net passing yards from partial stats', () => {
    render(
      <GameOver
        {...teams}
        homeScore={21}
        awayScore={17}
        homeStats={{ passing_yards: 229, sack_yards: 17 }}
        awayStats={{ passing_yards: 210, sack_yards: 8 }}
        onNewGame={vi.fn()}
      />
    )

    const box = screen.getByTestId('game-over-box-score')
    expect(within(box).getByTestId('home-passing-yards')).toHaveTextContent('229')
    expect(within(box).getByTestId('away-passing-yards')).toHaveTextContent('210')
    expect(within(box).queryByText('Net passing yards')).not.toBeInTheDocument()
    expect(within(box).queryByTestId('home-net-passing-yards')).not.toBeInTheDocument()
  })
})
