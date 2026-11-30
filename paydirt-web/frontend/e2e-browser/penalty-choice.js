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
  const candidates = await options.all()
  // Prefer a fresh index locator so a re-render between inspection and click
  // cannot detach the element. Test doubles expose only the inspected nodes.
  const fresh = index => typeof options.nth === 'function' ? options.nth(index) : candidates[index]
  let alternative = -1
  for (let index = 0; index < candidates.length; index++) {
    const option = candidates[index]
    if (!await isActionable(option)) continue
    const text = (await option.allTextContents()).join('').trim()
    if (!text) continue
    if (text.startsWith('[1]')) return fresh(index)
    if (alternative < 0) alternative = index
  }
  return alternative < 0 ? undefined : fresh(alternative)
}
