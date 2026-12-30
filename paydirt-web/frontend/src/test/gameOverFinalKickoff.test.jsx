import { act, cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import App from '../App.jsx'
import { useGameStore } from '../store/gameStore.js'
import { gameFetch } from '../runtime/gameFetch'

vi.mock('../runtime/gameFetch', () => ({
  gameFetch: vi.fn(),
  browserMode: false,
  saveCurrentSession: vi.fn(),
}))

const home = { id: 'Ironclads', name: 'Harbor Bay Ironclads', short_name: 'HBI' }
const away = { id: 'Thunderhawks', name: 'Metro City Thunderhawks', short_name: 'MCT' }

const finalKickoffState = (overrides = {}) => ({
  home_team: home, away_team: away,
  home_score: 38, away_score: 31, quarter: 4, time_remaining: 0,
  possession: 'home', ball_position: 53, field_position: 'MCT 47',
  down: 1, yards_to_go: 10, home_timeouts: 2, away_timeouts: 1,
  player_offense: false, human_is_home: false,
  game_over: true, pending_pat: false, is_kickoff: false,
  ...overrides,
})

beforeEach(() => {
  useGameStore.getState().reset()
  useGameStore.getState().restoreSession({
    game_id: 'final-kickoff-game',
    game_state: {
      home_team: home, away_team: away, human_is_home: false,
      home_score: 38, away_score: 31, quarter: 4, time_remaining: 5,
      possession: 'away', ball_position: 35, field_position: 'MCT 35',
      down: 1, yards_to_go: 10, player_offense: true,
      game_over: false, pending_pat: false,
      is_kickoff: true, kickoff_onside_eligible: true,
    },
  })
  useGameStore.setState({ gamePhase: 'playing' })
  vi.stubGlobal('fetch', vi.fn().mockResolvedValue({
    ok: true, status: 200, json: async () => ({ enabled: false }),
  }))
  gameFetch.mockReset()
  gameFetch.mockImplementation(async (url) => {
    if (String(url).endsWith('/api/game/kickoff')) {
      return {
        ok: true,
        json: async () => ({
          result: {
            description: 'Onside kick FAILED! Receiving team recovers. (ON:26→"FAIL") Ball at MCT 47',
            yards: 12, turnover: false,
          },
          dice_details: { offense: { black: 1, white1: 2, white2: 3, total: 26 } },
          game_state: finalKickoffState(),
        }),
      }
    }
    return { ok: true, json: async () => ({ status: 'ok' }) }
  })
})

afterEach(() => {
  cleanup()
  useGameStore.getState().reset()
  vi.clearAllTimers()
  vi.useRealTimers()
  vi.unstubAllGlobals()
})

describe('final play acknowledgment before Game Over', () => {
  it('shows the final kickoff result and waits for acknowledgment before Game Over', async () => {
    vi.useFakeTimers()
    render(<App />)

    fireEvent.click(screen.getByRole('button', { name: 'ONSIDE KICK' }))
    await act(async () => { await vi.advanceTimersByTimeAsync(1500) })

    expect(screen.getByText(/Onside kick FAILED/)).toBeInTheDocument()
    expect(screen.queryByTestId('game-over')).not.toBeInTheDocument()
    expect(useGameStore.getState().gameOver).toBe(true)

    vi.useRealTimers()
    fireEvent.click(screen.getByRole('button', { name: 'VIEW FINAL SCORE' }))

    expect(await screen.findByTestId('game-over')).toBeInTheDocument()
    expect(useGameStore.getState().playLog.at(-1).description).toMatch(/Onside kick FAILED/)
  })
})
