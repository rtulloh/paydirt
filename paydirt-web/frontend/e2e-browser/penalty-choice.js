// A phase can replace a button between two browser protocol calls. Inspect
// existence, visibility and enabledness together; missing controls never wait.
export async function isActionable(control) {
  return control.evaluateAll(elements => elements.some(element =>
    !element.disabled && element.getClientRects().length > 0
      && getComputedStyle(element).visibility !== 'hidden'))
}

// Select only a visible, enabled choice already offered by the game UI.
// Resolve to a fresh locator rather than a stale element: a penalty card can
// re-render its choices between inspection and the caller's click.
export async function findEnabledPenaltyChoice(page) {
  const options = page.getByRole('button', { name: /^\[\d+\]/ })
  const count = await options.count()
  let alternative = -1
  for (let index = 0; index < count; index++) {
    const option = options.nth(index)
    if (!await isActionable(option)) continue
    const text = (await option.allTextContents()).join('').trim()
    if (!text) continue
    if (text.startsWith('[1]')) return option
    if (alternative < 0) alternative = index
  }
  return alternative < 0 ? null : options.nth(alternative)
}
