// These UI tests exercise engine responses; persistence/leases have dedicated integration suites.
vi.mock('../runtime/gameFetch', async () => { const actual = await vi.importActual('../runtime/gameFetch'); return { ...actual, gameFetch: actual.rawGameFetch }; });
import { act, cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import App from '../App.jsx'
import PenaltyDecisionPanel from '../components/Game/PenaltyDecisionPanel'
import { useGameStore } from '../store/gameStore.js'

const home = { id: 'Ironclads', name: 'Harbor Bay Ironclads', short_name: 'HBI' }
const away = { id: 'Thunderhawks', name: 'Metro City Thunderhawks', short_name: 'MCT' }

// Engine-shaped kickoff return-penalty choice: the receiving team (MCT) fouled,
// so the kicking team (HBI, the human here) chooses. The receiver is "offense".
const kickoffChoice = {
  offended_team: 'defense',
  offsetting: false,
  kick_phase: 'return',
  play_result_preview: 'Return to MCT 35',
  reroll_log: [],
  penalty_options: [{
    penalty_type: 'OFF', raw_result: 'OFF 15', yards: 15,
    description: 'OFF 15 on the return (receiving team foul)',
    auto_first_down: false, is_pass_interference: false,
    result_preview: '1st and 10 at MCT 20',
  }],
}
const pendingKickoffResult = {
  result: 'off_penalty', yards: 0, description: 'PENALTY on kickoff return: OFF 15 (receiving team foul).',
  turnover: false, scoring: false, touchdown: false, new_ball_position: 35, new_down: 1, new_yards_to_go: 10,
  new_score_home: 0, new_score_away: 0, possession_changed: false, game_over: false,
  pending_penalty_decision: true, penalty_choice: kickoffChoice, play_type: 'kickoff',
}
const state = (overrides = {}) => ({
  home_team: home, away_team: away, home_score: 0, away_score: 0, quarter: 1, time_remaining: 900,
  possession: 'home', ball_position: 35, field_position: 'HBI 35', down: 1, yards_to_go: 10,
  home_timeouts: 3, away_timeouts: 3, player_offense: true, human_is_home: true,
  game_over: false, pending_pat: false, is_kickoff: true, halftime_pending: false, ...overrides,
})

beforeEach(() => {
  useGameStore.getState().reset()
  useGameStore.setState({ gamePhase: 'playing', gameId: 'synthetic-game', homeTeam: home, awayTeam: away, humanIsHome: true })
})

afterEach(() => {
  cleanup()
  useGameStore.getState().reset()
  vi.unstubAllGlobals()
})

describe('kickoff return-penalty choice (RULE-013)', () => {
  it('shows one re-kick option and one play-result choice for a kick-chart foul', () => {
    const onDecision = vi.fn()
    render(<PenaltyDecisionPanel penaltyData={{
      ...pendingKickoffResult,
      description: 'PENALTY on kickoff: OFF 5 (receiving team foul).',
      penalty_choice: {
        offended_team: 'defense',
        offsetting: false,
        kick_phase: 'kick',
        play_result_preview: 'MCT ball, 1st and 10 at MCT 18',
        reroll_log: [],
        penalty_options: [{
          penalty_type: 'OFF', raw_result: 'OFF 5', yards: 5,
          description: 'Accept penalty: Re-kick from 40',
          auto_first_down: false, is_pass_interference: false,
          result_preview: 'Re-kick from 40',
        }],
      },
    }} onDecision={onDecision} cpuIsOnDefense={false} />)

    expect(screen.getAllByRole('button')).toHaveLength(2)
    const playResultChoice = screen.getByRole('button', { name: /\[1\]/ })
    const rekickChoice = screen.getByRole('button', { name: /\[2\]/ })
    expect(playResultChoice).toHaveTextContent(
      '[1] REJECT PENALTY - Keep MCT ball, 1st and 10 at MCT 18',
    )
    expect(rekickChoice).toHaveTextContent('[2] Accept penalty: Re-kick from 40')
    expect(screen.queryByText(/\[3\]/)).not.toBeInTheDocument()
    expect(screen.queryByText(/Accept PENALTY: Decline penalty/i)).not.toBeInTheDocument()

    fireEvent.click(playResultChoice)
    expect(onDecision).toHaveBeenCalledWith(false, 0)
    fireEvent.click(rekickChoice)
    expect(onDecision).toHaveBeenCalledWith(true, 0)
  })

  it('panel names the kicking and receiving sides and shows the engine previews', () => {
    render(<PenaltyDecisionPanel penaltyData={pendingKickoffResult} onDecision={vi.fn()} cpuIsOnDefense={false} />)
    expect(screen.getByText(/RECEIVING TEAM committed penalty/i)).toBeInTheDocument()
    expect(screen.getByText(/Your choice \(Kicking team\)/i)).toBeInTheDocument()
    const accept = screen.getByRole('button', { name: /\[2\]/ })
    expect(accept).toHaveTextContent('1st and 10 at MCT 20')
    expect(accept).toBeEnabled()
    const decline = screen.getByRole('button', { name: /\[1\]/ })
    expect(decline).toHaveTextContent('Return to MCT 35')
    expect(decline).toBeEnabled()
  })

  it('hides the KICK OFF button while the human kicker decides, then applies the decision', async () => {
    const fetchMock = vi.fn(async (url) => {
      if (String(url).endsWith('/api/game/kickoff')) {
        return { ok: true, json: async () => ({
          player_play: 'KICKOFF', cpu_play: 'KICKOFF', dice_roll_offense: 24, dice_roll_defense: 31,
          dice_details: { offense: { black: 2, white1: 4, white2: 0, total: 24 }, defense: { red: 3, green: 1, total: 31 } },
          result: pendingKickoffResult, game_state: state({ is_kickoff: false }),
        }) }
      }
      if (String(url).endsWith('/api/game/penalty-decision')) {
        return { ok: true, json: async () => ({
          player_play: 'PENALTY', cpu_play: 'CPU', dice_roll_offense: 0, dice_roll_defense: 0,
          result: { ...pendingKickoffResult, pending_penalty_decision: false, penalty_choice: null,
            description: 'Kickoff 60 yards. OFF 15 on the return accepted, ball at MCT 20.', yards: 20, new_ball_position: 20 },
          game_state: state({ is_kickoff: false, possession: 'away', player_offense: false, ball_position: 20, field_position: 'MCT 20' }),
        }) }
      }
      return { ok: true, json: async () => ({ status: 'ok' }) }
    })
    vi.stubGlobal('fetch', fetchMock)
    render(<App />)
    act(() => useGameStore.getState().updateGameState(state()))
    fireEvent.click(screen.getByRole('button', { name: 'KICK OFF', exact: true }))
    expect(await screen.findByText('PENALTY ON THE PLAY!', { exact: true }, { timeout: 5000 })).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'KICK OFF', exact: true })).not.toBeInTheDocument()
    const accept = screen.getByRole('button', { name: /\[2\]/ })
    expect(accept).toBeEnabled()
    fireEvent.click(accept)
    await waitFor(() => expect(fetchMock.mock.calls.some(([url]) => String(url).endsWith('/api/game/penalty-decision'))).toBe(true))
    const decisionCall = fetchMock.mock.calls.find(([url]) => String(url).endsWith('/api/game/penalty-decision'))
    expect(JSON.parse(decisionCall[1].body)).toMatchObject({ accept_penalty: true, penalty_index: 0 })
    await waitFor(() => expect(useGameStore.getState().ballPosition).toBe(20))
    expect(useGameStore.getState().isKickoff).toBe(false)
    expect(screen.queryByText('PENALTY ON THE PLAY!', { exact: true })).not.toBeInTheDocument()
  })

  it('keeps the penalty panel open when a decision produces another pending choice', async () => {
    const nestedChoice = {
      offended_team: 'defense',
      offsetting: false,
      kick_phase: 'kick',
      play_result_preview: 'MCT ball, 1st and 10 at MCT 15',
      reroll_log: [],
      penalty_options: [{
        penalty_type: 'DEF', raw_result: 'DEF 5', yards: 5,
        description: 'Accept penalty: Re-kick from 25',
        auto_first_down: false, is_pass_interference: false,
        result_preview: 'Re-kick from 25',
      }],
    }
    const nestedPending = {
      ...pendingKickoffResult,
      description: 'Kick-chart penalty accepted; re-kick. PENALTY on kickoff: DEF 5 (kicking team foul).',
      penalty_choice: nestedChoice,
    }
    const finalResult = {
      ...pendingKickoffResult,
      description: 'Kick-chart penalty accepted; re-kick. Kickoff 61 yards, returned to MCT 22.',
      narrative: 'Kick-chart penalty accepted; re-kick. Kickoff 61 yards, returned to MCT 22.',
      trace: '(KO:14→"61" | RT:22→"22")',
      pending_penalty_decision: false,
      penalty_choice: null,
      new_ball_position: 22,
    }
    let decisions = 0
    const fetchMock = vi.fn(async (url) => {
      if (String(url).endsWith('/api/game/kickoff')) {
        return { ok: true, json: async () => ({
          player_play: 'KICKOFF', cpu_play: 'KICKOFF', dice_roll_offense: 10, dice_roll_defense: 20,
          dice_details: { offense: { black: 1, white1: 0, white2: 0, total: 10 }, defense: { red: 2, green: 0, total: 20 } },
          result: pendingKickoffResult, game_state: state({ is_kickoff: false }),
        }) }
      }
      if (String(url).endsWith('/api/game/penalty-decision')) {
        decisions += 1
        return { ok: true, json: async () => ({
          player_play: 'PENALTY', cpu_play: 'CPU', dice_roll_offense: 0, dice_roll_defense: 0,
          result: decisions === 1 ? nestedPending : finalResult,
          game_state: state({
            is_kickoff: false, possession: 'away', player_offense: false,
            ball_position: 22, field_position: 'MCT 22',
          }),
        }) }
      }
      return { ok: true, json: async () => ({ status: 'ok' }) }
    })
    vi.stubGlobal('fetch', fetchMock)
    render(<App />)
    act(() => useGameStore.getState().updateGameState(state()))
    fireEvent.click(screen.getByRole('button', { name: 'KICK OFF', exact: true }))
    expect(await screen.findByText('PENALTY ON THE PLAY!', { exact: true }, { timeout: 5000 })).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: /\[2\]/ }))
    const nestedAccept = await screen.findByRole(
      'button', { name: /Accept penalty: Re-kick from 25/i }, { timeout: 2000 },
    )
    expect(nestedAccept).toBeEnabled()
    expect(screen.getByText('PENALTY ON THE PLAY!', { exact: true })).toBeInTheDocument()
    expect(useGameStore.getState().playLog).toHaveLength(0)
    fireEvent.click(nestedAccept)
    await waitFor(() => expect(useGameStore.getState().playLog).toHaveLength(1))
    await waitFor(() => expect(screen.queryByText('PENALTY ON THE PLAY!', { exact: true })).not.toBeInTheDocument())
    expect(useGameStore.getState().playLog[0].description).toContain('Kickoff 61 yards')
    expect(decisions).toBe(2)
  })
})
