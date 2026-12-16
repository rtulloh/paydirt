import { describe, expect, it } from 'vitest'
import { clickProcedureControl } from '../../e2e-browser/procedure-click.js'

function timeoutError() {
  const error = new Error('locator detached')
  error.name = 'TimeoutError'
  return error
}

describe('browser regression guarded procedure clicks', () => {
  it('recovers a stale overtime toss click after the next phase renders', async () => {
    let clickOptions
    let recoverCalls = 0
    const clicked = await clickProcedureControl({
      click: async options => {
        clickOptions = options
        throw timeoutError()
      },
    }, {
      timeout: 3000,
      canRecover: async () => {
        recoverCalls++
        return true
      },
    })
    expect(clicked).toBe(false)
    expect(clickOptions).toEqual({ timeout: 3000 })
    expect(recoverCalls).toBe(1)
  })

  it('rethrows when a timed-out control has no advanced phase to recover into', async () => {
    const error = timeoutError()
    await expect(clickProcedureControl({
      click: async () => { throw error },
    }, {
      timeout: 3000,
      canRecover: async () => false,
    })).rejects.toBe(error)
  })

  it('does not recover non-timeout click errors', async () => {
    const error = new Error('page closed')
    let recovered = false
    await expect(clickProcedureControl({
      click: async () => { throw error },
    }, {
      timeout: 3000,
      canRecover: async () => {
        recovered = true
        return true
      },
    })).rejects.toBe(error)
    expect(recovered).toBe(false)
  })

  it('keeps unguarded control clicks on the default Playwright timeout path', async () => {
    let received = 'not-called'
    const clicked = await clickProcedureControl({
      click: async (...args) => { received = args },
    })
    expect(clicked).toBe(true)
    expect(received).toEqual([])
  })
})
