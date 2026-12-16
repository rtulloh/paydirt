// Click an actionable control while a worker reply may replace it. A timeout is
// recoverable only when the caller confirms that the page advanced; otherwise
// the original Playwright error must surface.
export async function clickProcedureControl(control, { timeout, canRecover } = {}) {
  try {
    if (timeout === undefined) await control.click()
    else await control.click({ timeout })
    return true
  } catch (error) {
    if (error?.name !== 'TimeoutError' || !canRecover || !await canRecover()) throw error
    return false
  }
}
