import { test, expect } from '../e2e/browser-fixture.js'
import { createEngineObserver } from './engine-observer.mjs'
import { findEnabledPenaltyChoice, isActionable } from './penalty-choice.js'
import { clickProcedureControl } from './procedure-click.js'

// Re-evaluate procedures after every worker/React transition. A response can
// replace a normal-play control while its durable checkpoint is still saving.
async function findEnabledProcedure(page) {
  const penalty = await findEnabledPenaltyChoice(page)
  if (penalty) return penalty
  const controls = [
    page.getByRole('button', { name: 'KICK OFF', exact: true }),
    page.getByRole('button', { name: 'KICK XP (1 PT)', exact: true }),
    page.getByRole('button', { name: /^\[1\]/ }),
    ...['TAKE TOUCHBACK', 'CONTINUE', 'VIEW FINAL SCORE', 'NORMAL PUNT', 'EXECUTE PLAY',
        'TRY ANYWAY', 'START OVERTIME', 'HEADS', 'RECEIVE']
      .map(name => page.getByRole('button', { name, exact: true })),
  ]
  for (const control of controls) {
    if (await isActionable(control)) return control
  }
  return null
}

// Check all normal snap controls in one round trip. Probing each locator
// separately can exceed expect.poll's window while a checkpoint save briefly
// disables the buttons between an engine reply and React's next commit.
async function hasEnabledPlayControl(page) {
  return page.evaluate(() => Array.from(document.querySelectorAll(
    '[data-testid^="offense-play-"], [data-testid^="defense-play-"]',
  )).some(element => !element.disabled && element.getClientRects().length > 0
    && getComputedStyle(element).visibility !== 'hidden'))
}

// A tied Q4 0:00 save must resume into the announced overtime kickoff. This
// exercises the same saved-game restore path as a player's durable save.
async function resumeTiedOvertime(page) {
  await page.goto('./')
  await expect(page.getByRole('button', { name: 'NEW GAME', exact: true })).toBeVisible({ timeout: 120_000 })
  await page.getByRole('button', { name: 'NEW GAME', exact: true }).click()
  await page.getByTestId('home-season').selectOption('2026')
  await page.getByTestId('away-season').selectOption('2026')
  const pickTeam = async (label, name) => {
    const combobox = page.getByRole('combobox', { name: label, exact: true })
    await combobox.click()
    await page.getByRole('option', { name: `${name} 2026`, exact: true }).click()
  }
  await pickTeam('Home team', 'Harbor Bay Ironclads')
  await pickTeam('Away team', 'Metro City Thunderhawks')
  await page.getByRole('button', { name: 'HOME', exact: true }).click()
  await page.getByRole('button', { name: 'hard', exact: true }).click()
  await page.getByRole('button', { name: 'START GAME', exact: true }).click()
  await page.getByTestId('choose-heads').click()
  await page.getByTestId('choose-receive').click()
  await expect(page.getByRole('button', { name: 'KICK OFF', exact: true })).toBeVisible()
  const id = await page.evaluate(() => window.__engineObserver.gameId)
  await page.getByRole('button', { name: 'SAVE GAME', exact: true }).click()
  await expect(page.getByRole('status').filter({ hasText: /^Game saved locally\.$/ })).toBeVisible()
  await page.evaluate(async gameId => {
    // Edit the durable IndexedDB record exactly as the library stores it; the
    // production resume path below still validates and restores it.
    const database = await new Promise((resolve, reject) => {
      const request = indexedDB.open('paydirt-library', 1)
      request.onsuccess = () => resolve(request.result)
      request.onerror = () => reject(request.error)
    })
    const record = await new Promise((resolve, reject) => {
      const request = database.transaction('games', 'readonly').objectStore('games').get(gameId)
      request.onsuccess = () => resolve(request.result)
      request.onerror = () => reject(request.error)
    })
    if (!record?.checkpoint) throw new Error('Saved checkpoint missing')
    const data = JSON.parse(record.checkpoint)
    const state = data.engine.attrs.state.attrs
    state.quarter = 4
    state.time_remaining = 0
    state.home_score = state.away_score = 17
    state.game_over = false
    await new Promise((resolve, reject) => {
      const tx = database.transaction('games', 'readwrite')
      tx.objectStore('games').put({ ...record, checkpoint: JSON.stringify(data), revision: record.revision + 1 })
      tx.oncomplete = () => resolve()
      tx.onerror = () => reject(tx.error)
    })
    database.close()
  }, id)
  await page.reload()
  await page.getByRole('button', { name: 'SAVED GAMES', exact: true }).click()
  await page.getByRole('button', { name: /^Resume / }).click()
  await expect(page.getByTestId('overtime-announcement')).toBeVisible()
  await expect(page.getByRole('heading', { name: 'OVERTIME' })).toBeVisible()
  // The governing (home) rules are stated before play, and no kickoff is offered
  // until the toss is resolved.
  await expect(page.getByTestId('overtime-rules')).toContainText('2026 rules')
  await expect(page.getByTestId('overtime-rules')).toContainText('10-minute overtime period')
  await expect(page.getByRole('button', { name: 'KICK OFF', exact: true })).toHaveCount(0)
  // Deterministic Math.random (0.75) lands heads and wins the human's call.
  await page.getByTestId('ot-choose-heads').click()
  await expect(page.getByText(/You won the toss/i)).toBeVisible()
  await page.getByTestId('ot-choose-receive').click()
  await expect(page.getByTestId('overtime-announcement')).toHaveCount(0)
  await expect(page.getByRole('button', { name: 'KICK OFF', exact: true })).toBeVisible()
  // Complete history must expose the OT toss and its period label, not just
  // the latest regulation entry.
  const log = page.getByRole('region', { name: 'Play log' })
  await page.getByRole('button', { name: 'Show complete history' }).click()
  await expect(log.getByText(/OT1 10:00/)).toBeVisible()
  await expect(log.getByText(/wins the overtime coin toss/i)).toBeVisible()
}

test.afterEach(async ({ page }, testInfo) => {
  if (testInfo.status === testInfo.expectedStatus || page.isClosed()) return
  const evidence = await page.evaluate(() => ({ requests: window.__engineObserver.requests, replies: window.__engineObserver.replies, failures: window.__engineObserver.failures, count: window.__engineObserver.count }))
  await testInfo.attach('worker-failure-evidence', { body: JSON.stringify(evidence), contentType: 'application/json' })
})

// Observe genuine worker replies. All game-changing actions remain rendered UI clicks.
for (const year of ['2026', '1977', '1983', '2024', '2025']) {
test(`static ${year} build completes home and away games without an HTTP backend`, async ({ page, context }, testInfo) => {
  const errors = []
  const apiRequests = []
  await context.route('**/api/**', route => {
    apiRequests.push(route.request().url())
    return route.abort()
  })
  page.on('pageerror', error => errors.push(String(error)))
  await page.addInitScript(createEngineObserver)
  await page.addInitScript(() => {
    const NativeWorker = window.Worker
    window.Worker = class extends NativeWorker {
      constructor(...args) {
        super(...args)
        this.addEventListener('message', ({ data }) => {
          if (data.result) window.__engineObserver.reply(data.result)
        })
      }
      postMessage(...args) {
        window.__engineObserver.request(args[0])
        return super.postMessage(...args)
      }
    }
    Math.random = () => 0.75
    const timeout = window.setTimeout.bind(window)
    window.setTimeout = (fn, delay, ...args) => timeout(fn, delay >= 300 && delay <= 2000 ? 0 : delay, ...args)
  })
  if (year === '2025') await resumeTiedOvertime(page)
  const replyCount = () => page.evaluate(() => window.__engineObserver.count)
  const state = () => page.evaluate(() => window.__engineObserver.state)
  await page.goto('./')
  await expect(page.getByRole('button', { name: 'NEW GAME', exact: true })).toBeVisible({ timeout: 120_000 })
  await expect(page.getByText(/Browser edition · Public seasons: 1977, 1983, 2024, 2025 and 2026 sample teams\./)).toBeVisible()
  const manifestResponse = await page.request.get(new URL('browser/manifest.json', page.url()).href)
  expect(manifestResponse.ok()).toBe(true)
  const manifest = await manifestResponse.json()
  const expectedTeams = manifest.seasons[year]
  expect(expectedTeams.length).toBe(year === '2026' ? 2 : year === '1983' || year === '1977' ? 28 : 32)
  const ids = []
  for (const home of [true, false]) {
    await page.getByRole('button', { name: 'NEW GAME', exact: true }).click()
    // Each card owns its chart year. The first two manifest editions are
    // selected into the HOME and AWAY seats, then the control side is chosen.
    // The manifest lists edition ids. Display names live in each team.yaml,
    // so resolve them through the catalog the picker itself loaded.
    const editionName = edition => edition.includes('Ironclads') ? 'Harbor Bay Ironclads'
      : edition.includes('Thunderhawks') ? 'Metro City Thunderhawks' : edition
    const homeTeam = editionName(expectedTeams[0])
    const awayTeam = editionName(expectedTeams[1])
    await page.getByTestId('home-season').selectOption(year)
    await page.getByTestId('away-season').selectOption(year)
    await expect(page.getByTestId('rules-banner')).toContainText(`Playing under ${year} rules`)
    // Larger catalogs use search; the sample catalog is short enough to
    // select directly from the full list.
    const pickTeam = async (label, name) => {
      const combobox = page.getByRole('combobox', { name: label, exact: true })
      await combobox.click()
      if (year !== '2026') await combobox.fill(name)
      await page.getByRole('option', { name: `${name} ${year}`, exact: true }).click()
    }
    // The new picker preloads every season and renders a virtualized list
    // capped at ten options; verify the selected edition ids instead of count.
    await pickTeam('Home team', homeTeam)
    await pickTeam('Away team', awayTeam)
    await expect(page.getByTestId('home-select')).toHaveAttribute(
      'data-team-id', `${year}/${expectedTeams[0]}`,
    )
    await expect(page.getByTestId('away-select')).toHaveAttribute(
      'data-team-id', `${year}/${expectedTeams[1]}`,
    )
    await page.getByRole('button', { name: home ? 'HOME' : 'AWAY', exact: true }).click()
    await page.getByRole('button', { name: 'hard', exact: true }).click()
    await page.getByRole('button', { name: 'START GAME', exact: true }).click()
    await expect(page.getByTestId('choose-heads')).toBeVisible()
    const created = await state()
    // Playing away swaps the submitted player/cpu identity, but the HOME and
    // AWAY seats remain exactly as selected on the cards.
    expect(created).toMatchObject({
      home_score: 0, away_score: 0, quarter: 1, time_remaining: 900, human_is_home: home,
      // game_state exposes bare team ids, not the season/team edition ids.
      home_team: { id: expectedTeams[0] }, away_team: { id: expectedTeams[1] },
    })
    const id = await page.evaluate(() => window.__engineObserver.gameId)
    expect(ids).not.toContain(id)
    ids.push(id)
    await page.getByTestId('choose-heads').click()
    await page.getByTestId(home ? 'choose-receive' : 'choose-kick').click()
    const quarters = new Set()
    let halftime = 0
    let overtimeAnnouncements = 0
    let patChoices = 0
    let plays = 0
    let completed = false
    for (let step = 0; step < 500; step++) {
      const before = await state()
      quarters.add(before.quarter)
      if (await page.getByTestId('game-over').isVisible()) {
        expect(before.game_over).toBe(true)
        await expect(page.getByTestId('game-over').getByTestId('home-score')).toHaveText(String(before.home_score))
        await expect(page.getByTestId('game-over').getByTestId('away-score')).toHaveText(String(before.away_score))
        completed = true
        break
      }
      if (await page.getByTestId('overtime-announcement').isVisible()) {
        // The card can also surface mid-scan, so the generic control path below
        // records and resolves it. Count it exactly once here for the normal case.
        const heads = page.getByTestId('ot-choose-heads')
        const tails = page.getByTestId('ot-choose-tails')
        const receive = page.getByTestId('ot-choose-receive')
        const kick = page.getByTestId('ot-choose-kick')
        const tossControl = (await isActionable(heads) && heads)
          || (await isActionable(tails) && tails)
          || (await isActionable(receive) && receive)
          || (await isActionable(kick) && kick)
        if (!tossControl) continue
        // Count the announcement on its first toss action only.
        if (before.ot_coin_toss_pending && !overtimeAnnouncements) overtimeAnnouncements++
        expect(before.quarter).toBe(5)
        expect(before.home_score).toBe(before.away_score)
        const count = await replyCount()
        await clickProcedureControl(tossControl, {
          timeout: 3000,
          canRecover: async () => {
            if (!await tossControl.isVisible()) return true
            return await replyCount() > count
              || Boolean(await findEnabledProcedure(page))
              || await page.getByTestId('halftime').isVisible()
              || await page.getByTestId('game-over').isVisible()
          },
        })
        continue
      }
      if (await page.getByTestId('halftime').isVisible()) {
        halftime++
        expect(before.quarter).toBe(3)
        expect(before.time_remaining).toBe(900)
        await page.getByTestId('continue-button').click()
        continue
      }
      let button = await findEnabledPenaltyChoice(page)
      if (!button && await page.getByText('PENALTY ON THE PLAY!', { exact: true }).isVisible()) {
        await expect.poll(async () => {
          button = await findEnabledPenaltyChoice(page)
          return Boolean(button) || !await page.getByText('PENALTY ON THE PLAY!', { exact: true }).isVisible()
        }, { message: 'The pending penalty must offer an enabled choice or finish its CPU decision' }).toBe(true)
        if (!button) continue
      }
      // A worker response can arrive before its checkpoint and React commit.
      // Reacquire the procedure control while waiting rather than holding a
      // defense/offense locator that correctly becomes disabled by a new foul.
      let phaseChanged = false
      let selectedPlay = false
      await expect.poll(async () => {
        if (await page.getByTestId('halftime').isVisible() || await page.getByTestId('game-over').isVisible()) {
          phaseChanged = true
          return true
        }
        button = await findEnabledProcedure(page)
        selectedPlay = !button
        if (!button) {
          const current = await state()
          // The worker can report a try or kickoff before React renders its
          // controls. Wait for that procedure before selecting another snap.
          if (current.pending_pat || current.is_kickoff || current.halftime_pending || current.game_over) return false
          if (await page.getByTestId('offense-play-1').isVisible()) {
            const play = current.down === 4 ? (current.ball_position < 55 ? 'p' : 'f') : ['1', '2', '6', '7'][plays % 4]
            button = page.getByTestId('offense-play-' + play)
          } else {
            button = page.getByTestId('defense-play-' + ['a', 'b', 'c', 'd', 'e', 'f'][plays % 6])
          }
        }
        return isActionable(button)
      }, { message: 'An actionable control must exist at step ' + step }).toBe(true)
      if (phaseChanged) continue
      // The poll proved enabledness; click checks it again atomically. Do not
      // wait on a separate stale locator assertion if an automatic result closes.
      const selectedText = (await button.allTextContents()).join('').trim()
      if (!selectedText) {
        // The control may have been replaced by a normal snap or the overtime
        // card, not only by another procedure button.
        await expect.poll(async () => {
          if (await findEnabledProcedure(page)) return true
          if (await page.getByTestId('halftime').isVisible()) return true
          if (await page.getByTestId('overtime-announcement').isVisible()) return true
          if (await page.getByTestId('game-over').isVisible()) return true
          for (const selector of ['[data-testid^="offense-play-"]', '[data-testid^="defense-play-"]']) {
            for (const control of await page.locator(selector).all()) {
              if (await isActionable(control)) return true
            }
          }
          return false
        }, { message: 'A disappeared control must expose its next phase' }).toBe(true)
        continue
      }
      if (selectedText === 'KICK XP (1 PT)') {
        // The CPU may auto-resolve its own try while this poll is deciding, so
        // accept the card disappearing. While it remains, two-point eligibility
        // must match the season rules exactly.
        const twoPoint = page.getByRole('button', { name: 'GO FOR 2!', exact: true })
        const kickXp = page.getByRole('button', { name: 'KICK XP (1 PT)', exact: true })
        if (Number(year) >= 1994) {
          await expect.poll(async () => await twoPoint.count() > 0 || await kickXp.count() === 0,
            { message: 'A visible try must offer the two-point choice' }).toBe(true)
          if (await twoPoint.count()) patChoices++
        } else {
          await expect(twoPoint).toHaveCount(0)
          patChoices++
        }
      }
      const count = await replyCount()
      const closesResult = selectedText === 'CONTINUE' || selectedText === 'VIEW FINAL SCORE'
      const startsOvertime = selectedText === 'START OVERTIME'
      const overtimeToss = selectedText === 'HEADS' || selectedText === 'RECEIVE'
      if (overtimeToss) overtimeAnnouncements++
      if (startsOvertime) {
        expect((await state()).quarter).toBe(5)
        expect((await state()).ot_coin_toss_pending).toBe(true)
      }
      // The CPU can resolve an own try while this poll is choosing a control,
      // so a procedure button may detach before its click lands. Fail fast and
      // let the next loop evaluate the advanced phase instead of hanging.
      const procedure = !selectedPlay && selectedText !== 'CONTINUE'
      const guarded = closesResult || procedure
      const clicked = await clickProcedureControl(button, {
        timeout: closesResult ? 2000 : procedure ? 3000 : undefined,
        canRecover: guarded ? async () => {
          if (!await button.isVisible()) return true
          // A still-visible control that cannot be clicked must expose an
          // advanced phase (for example a CPU-resolved try) or fail the test.
          return await replyCount() > count || Boolean(await findEnabledProcedure(page))
            || await page.getByTestId('halftime').isVisible()
            || await page.getByTestId('game-over').isVisible()
        } : undefined,
      })
      if (!clicked) continue
      if (selectedPlay && !startsOvertime && !overtimeToss) plays++
      await expect.poll(async () => {
        if (await replyCount() > count) return true
        // Closing a result panel changes only the UI; it sends no engine operation.
        if (closesResult && !await button.isVisible()) return true
        if (await page.getByTestId('game-over').isVisible()) return true
        // Starting overtime is UI-only until the opening KICK OFF is taken.
        if (await page.getByTestId('overtime-announcement').isVisible()) return true
        // A snap can return straight to the next normal play controls with no
        // procedure button in between; those controls are the advanced phase.
        if (await hasEnabledPlayControl(page)) return true
        return Boolean(await findEnabledProcedure(page))
          || await page.getByRole('button', { name: 'EXECUTE PLAY', exact: true }).isVisible()
          || await page.getByRole('button', { name: 'NORMAL PUNT', exact: true }).isVisible()
      }).toBe(true)
      // Let React finish response-driven phase changes without changing the engine clock.
      await page.waitForTimeout(20)
    }
    expect(completed, 'A full game must finish within the action limit').toBe(true)
    expect([...quarters]).toEqual(expect.arrayContaining([1, 2, 3, 4]))
    expect(halftime).toBe(1)
    expect(plays).toBeGreaterThan(80)
    const final = await state()
    // Overtime must be announced, never entered silently; a tie can happen at most once.
    expect(overtimeAnnouncements).toBeLessThanOrEqual(1)
    if (final.quarter === 5) expect(overtimeAnnouncements).toBe(1)
    await testInfo.attach(`browser-game-${year}-${id}`, { body: JSON.stringify({ year, archive: manifest.files[0].sha256, id, home, final, plays, halftime, patChoices, overtimeAnnouncements }), contentType: 'application/json' })
    await page.getByTestId('new-game-button').click()
    // NEW GAME on the final screen goes directly to team selection.
    if (!home) break
    await page.getByRole('button', { name: /BACK/i }).click()
  }
  expect(ids).toHaveLength(2)
  expect(apiRequests).toEqual([])
  expect(errors).toEqual([])
  const failures = await page.evaluate(() => window.__engineObserver.failures)
  expect(failures).toEqual([])
})
}
