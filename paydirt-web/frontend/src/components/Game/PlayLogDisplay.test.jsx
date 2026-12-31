import { render, screen } from '@testing-library/react'
import { describe, it, expect } from 'vitest'
import PlayLogDisplay from './PlayLogDisplay'

describe('PlayLogDisplay', () => {
  const mockOnPlayClick = vi.fn()

  it('renders empty state when plays is undefined', () => {
    render(<PlayLogDisplay onPlayClick={mockOnPlayClick} />)
    expect(screen.getByText(/No plays yet/i)).toBeInTheDocument()
  })

  it('renders empty state when plays is empty array', () => {
    render(<PlayLogDisplay plays={[]} onPlayClick={mockOnPlayClick} />)
    expect(screen.getByText(/No plays yet/i)).toBeInTheDocument()
  })

  it('renders plays when provided', () => {
    const plays = [
      { quarter: 1, timeRemaining: 900, down: 1, yardsToGo: 10, description: 'Test play', yards: 5 }
    ]
    render(<PlayLogDisplay plays={plays} onPlayClick={mockOnPlayClick} />)
    expect(screen.getByText(/Test play/i)).toBeInTheDocument()
  })

  it('renders supplemental commentary without replacing the raw description', () => {
    render(<PlayLogDisplay plays={[{
      description: 'Add: 7 + -3 = 4 [Off: B1+W1+W0=11, Def: R1+G1=2]',
      commentary: 'Walter Payton powers through for a gain of 4.',
    }]} />)

    expect(screen.getByText('Add: 7 + -3 = 4 [Off: B1+W1+W0=11, Def: R1+G1=2]')).toBeInTheDocument()
    expect(screen.getByText('Walter Payton powers through for a gain of 4.')).toBeInTheDocument()
  })

  it('maps legacy kickoff return labels on the defensive side', () => {
    render(<PlayLogDisplay plays={[{
      quarter: 1, timeRemaining: 900, down: 1, yardsToGo: 10,
      offenseTeam: 'HOME', defenseTeam: 'AWAY', playerTeam: 'HOME',
      offensePlay: 'KO', defensePlay: 'KR',
      description: 'Kickoff returned.',
    }]} />)

    expect(screen.getByText('Defense: Kick Return')).toBeInTheDocument()
    expect(screen.getByText('Offense runs: Kickoff')).toBeInTheDocument()
  })

  it('prefers a legacy description over a shortened headline', () => {
    render(<PlayLogDisplay plays={[{
      description: 'Field goal GOOD! (22 yards)',
      headline: 'Field Goal',
    }]} />)

    expect(screen.getByText('Field goal GOOD! (22 yards)')).toBeInTheDocument()
    expect(screen.queryByText('Field Goal')).not.toBeInTheDocument()
  })

  it('renders canonical calls, narrative and compact trace without component dice breakdowns', () => {
    render(<PlayLogDisplay plays={[{
      quarter: 1, timeRemaining: 900, down: 1, yardsToGo: 10,
      offenseTeam: 'HOME', defenseTeam: 'AWAY', playerTeam: 'HOME',
      offensePlay: '9', defensePlay: 'E',
      offenseCall: 'TE Short/Long', defenseCall: 'Long Pass (E)',
      offenseDice: { black: 3, white1: 1, white2: 0, total: 34 },
      defenseDice: { red: 2, green: 0, total: 2 },
      description: 'Incomplete pass [Off: B3+W1+W0=34, Def: R2+G0=2]',
      narrative: 'Incomplete pass',
      trace: '(O:34→"BLACK" | D:2→"-3" | black)',
    }]} />)

    expect(screen.getByText('Defense: Long Pass (E)')).toBeInTheDocument()
    expect(screen.getByText('Offense runs: TE Short/Long')).toBeInTheDocument()
    expect(screen.getByText('Incomplete pass')).toBeInTheDocument()
    expect(screen.getByText('(O:34→"BLACK" | D:2→"-3" | black)')).toBeInTheDocument()
    expect(screen.queryByText(/B3\+W1\+W0=34/)).not.toBeInTheDocument()
    expect(screen.queryByText(/\[Off: B3/)).not.toBeInTheDocument()
  })

  it('renders the compact triggering trace for an accepted penalty entry', () => {
    render(<PlayLogDisplay plays={[{
      quarter: 1, timeRemaining: 951, down: 3, yardsToGo: 11,
      offenseTeam: 'CIN', defenseTeam: 'MIN', playerTeam: 'MIN',
      offensePlay: '3', defensePlay: 'F',
      offenseCall: 'Off Tackle', defenseCall: 'Blitz (F)',
      description: 'Defensive penalty, 15 yards',
      narrative: 'Defensive penalty, 15 yards',
      trace: '(O:34→"DEF 15" | D:1→"DEF 15" | offense)',
      yards: 15,
    }]} />)

    expect(screen.getByText('Defense: Blitz (F)')).toBeInTheDocument()
    expect(screen.getByText('Offense runs: Off Tackle')).toBeInTheDocument()
    expect(screen.getByText('Defensive penalty, 15 yards')).toBeInTheDocument()
    expect(screen.getByText('(O:34→"DEF 15" | D:1→"DEF 15" | offense)')).toBeInTheDocument()
  })

  it('preserves extended compact trace segments and result metadata', () => {
    render(<PlayLogDisplay plays={[{
      quarter: 4, timeRemaining: 120, down: 2, yardsToGo: 7,
      offenseTeam: 'HOME', defenseTeam: 'AWAY', playerTeam: 'HOME',
      offenseCall: 'Medium Pass', defenseCall: 'Standard (A)',
      narrative: 'INTERCEPTION! 13 yards downfield',
      trace: '(O:30→"INT 13" | D:2→"0" | INT | INT@35 | R:11→"8")',
      description: 'INTERCEPTION! 13 yards downfield [Off: B3+W0+W0=30, Def: R1+G1=2]',
      commentary: 'The defender jumps the route.',
      ruleExplanation: 'Interception spot is recorded by the engine.',
      newPosition: 35, newFieldPosition: 'AWAY 35', turnover: true,
      scoreChange: 'SCORE! 7-0',
    }]} />)

    expect(screen.getByText('Defense: Standard (A)')).toBeInTheDocument()
    expect(screen.getByText('Offense runs: Medium Pass')).toBeInTheDocument()
    expect(screen.getByText('INTERCEPTION! 13 yards downfield')).toBeInTheDocument()
    expect(screen.getByText('(O:30→"INT 13" | D:2→"0" | INT | INT@35 | R:11→"8")')).toBeInTheDocument()
    expect(screen.getByText('The defender jumps the route.')).toBeInTheDocument()
    expect(screen.getByText('Interception spot is recorded by the engine.')).toBeInTheDocument()
    expect(screen.getByText('New: AWAY 35')).toBeInTheDocument()
    expect(screen.getByText('SCORE! 7-0')).toBeInTheDocument()
  })

  it.each([
    [2, 41, 'Q2 0:41'],
    [3, 900, 'Q3 15:00'],
    [1, 850, 'Q1 14:10'],
    [4, 9, 'Q4 0:09'],
    [4, 0, 'Q4 0:00'],
    [5, 600, 'OT1 10:00'],
    [6, 45, 'OT2 0:45'],
    [1, undefined, 'Q1 --:--'],
  ])('formats quarter %s, seconds %s as a clock', (quarter, timeRemaining, label) => {
    render(<PlayLogDisplay plays={[{ quarter, timeRemaining, description: 'Timed play' }]} />)
    expect(screen.getByText((_, element) => element.textContent === label)).toBeVisible()
  })

  it('renders multiple plays', () => {
    const plays = [
      { quarter: 1, timeRemaining: 900, down: 1, yardsToGo: 10, description: 'Play 1', yards: 5 },
      { quarter: 1, timeRemaining: 850, down: 2, yardsToGo: 5, description: 'Play 2', yards: 3 }
    ]
    render(<PlayLogDisplay plays={plays} onPlayClick={mockOnPlayClick} />)
    expect(screen.getByText(/Play 1/i)).toBeInTheDocument()
    expect(screen.getByText(/Play 2/i)).toBeInTheDocument()
  })

  it('renders away-human team labels and colors from possession', () => {
    render(<PlayLogDisplay plays={[{
      quarter: 4, timeRemaining: 300, down: 2, yardsToGo: 5,
      offenseTeam: 'HOME', defenseTeam: 'AWAY',
      homeTeamAbbrev: 'HOME', awayTeamAbbrev: 'AWAY',
      playerTeam: 'AWAY', humanIsHome: false, possession: 'away',
      possessionSemantics: 'preplay',
      offensePlay: '6', defensePlay: 'A', description: 'Away pass',
    }]} />)

    expect(screen.getByText('AWAY vs HOME')).toBeVisible()
    expect(screen.getByText('Offense runs: Short Pass')).toHaveClass('text-green-400')
    expect(screen.getByText('Defense: Standard (A)')).toHaveClass('text-red-400')
  })
})

describe('PlayLogDisplay legacy and recorded identity', () => {
  it('preserves recorded player color when a legacy entry omits humanIsHome', () => {
    render(<PlayLogDisplay plays={[{
      quarter: 2, timeRemaining: 600, down: 1, yardsToGo: 10,
      offenseTeam: 'HOME', defenseTeam: 'AWAY',
      homeTeamAbbrev: 'HOME', awayTeamAbbrev: 'AWAY',
      playerTeam: 'HOME', possession: 'home',
      offensePlay: 'PENALTY', defensePlay: 'CPU', description: 'Legacy penalty',
    }]} />)

    expect(screen.getByText('HOME vs AWAY')).toBeVisible()
    expect(screen.getByText('Offense runs: PENALTY')).toHaveClass('text-green-400')
    expect(screen.getByText('Defense: CPU')).toHaveClass('text-red-400')
  })

  it('does not reverse turnover labels on legacy entries recording post-play possession', () => {
    render(<PlayLogDisplay plays={[{
      // Legacy scrimmage entry: offense was HOME, but possession was stored after
      // the interception (AWAY). Reinterpreting possession would flip the colors.
      quarter: 3, timeRemaining: 480, down: 2, yardsToGo: 7,
      offenseTeam: 'HOME', defenseTeam: 'AWAY',
      homeTeamAbbrev: 'HOME', awayTeamAbbrev: 'AWAY',
      playerTeam: 'AWAY', humanIsHome: false, possession: 'away',
      offensePlay: '5', defensePlay: 'A', description: 'Intercepted.',
    }]} />)

    expect(screen.getByText('HOME vs AWAY')).toBeVisible()
    expect(screen.getByText('Offense runs: Screen')).toHaveClass('text-red-400')
    expect(screen.getByText('Defense: Standard (A)')).toHaveClass('text-green-400')
  })

  it('reinterprets only entries marked as recording pre-play possession', () => {
    render(<PlayLogDisplay plays={[{
      quarter: 3, timeRemaining: 480, down: 2, yardsToGo: 7,
      offenseTeam: 'WRONG', defenseTeam: 'WRONG',
      homeTeamAbbrev: 'HOME', awayTeamAbbrev: 'AWAY',
      playerTeam: 'WRONG', humanIsHome: true, possession: 'away',
      possessionSemantics: 'preplay',
      offensePlay: '5', defensePlay: 'A', description: 'Away offense.',
    }]} />)

    expect(screen.getByText('AWAY vs HOME')).toBeVisible()
    expect(screen.getByText('Offense runs: Screen')).toHaveClass('text-red-400')
    expect(screen.getByText('Defense: Standard (A)')).toHaveClass('text-green-400')
  })
})

describe('PlayLogDisplay rule explanations', () => {
  const explanation = 'QB sneak rule: "OFF 10" is treated as no gain. No penalty is enforced; no re-roll is required.';

  it('displays the engine explanation alongside the play outcome', () => {
    render(<PlayLogDisplay plays={[{ description: 'No gain. Turnover on downs!', ruleExplanation: explanation }]} />);
    expect(screen.getByText(explanation)).toBeInTheDocument();
    expect(screen.getByText('No gain. Turnover on downs!')).toBeInTheDocument();
  });

  it.each([undefined, null, ''])('omits absent explanations (%s) for older saved plays', (ruleExplanation) => {
    render(<PlayLogDisplay plays={[{ description: 'No gain', ruleExplanation }]} />);
    expect(screen.getByText('No gain')).toBeInTheDocument();
    expect(screen.queryByText(/QB sneak rule/)).not.toBeInTheDocument();
  });
});

describe('PlayLogDisplay punt penalties', () => {
  it('omits the yardage line when a punt is cancelled by an accepted penalty', () => {
    render(<PlayLogDisplay plays={[{
      quarter: 4, timeRemaining: 275, down: 4, yardsToGo: 5,
      offenseCall: 'Punt[no-huddle]', defenseCall: 'Standard (A)',
      description: 'DEF 10 accepted; punt result cancelled. 1st & 10 at BAL 40.',
      yards: 10,
    }]} />);

    expect(screen.getByText('DEF 10 accepted; punt result cancelled. 1st & 10 at BAL 40.')).toBeInTheDocument();
    expect(screen.queryByText('Punt: 10 yards')).not.toBeInTheDocument();
    expect(screen.queryByText('+10 yards')).not.toBeInTheDocument();
  });

  it('shows punt yardage when the receiving team keeps a penalized punt result', () => {
    render(<PlayLogDisplay plays={[{
      quarter: 3, timeRemaining: 97, down: 4, yardsToGo: 5,
      offenseCall: 'Punt', defenseCall: 'Standard (A)',
      description: 'Receiving team keeps result + 10 yards to BAL 42.',
      yards: 56,
    }]} />);

    expect(screen.getByText('Punt: 56 yards')).toBeInTheDocument();
    expect(screen.queryByText('+56 yards')).not.toBeInTheDocument();
  });

  it('shows punt yardage for an ordinary punt', () => {
    render(<PlayLogDisplay plays={[{
      quarter: 1, timeRemaining: 600, down: 4, yardsToGo: 8,
      offenseCall: 'Punt', defenseCall: 'Standard (A)',
      description: 'Punt 55 yards, downed at BAL 20.',
      yards: 55,
    }]} />);

    expect(screen.getByText('Punt: 55 yards')).toBeInTheDocument();
  });
});
