import '@testing-library/jest-dom'

// Node 26 defines experimental `Storage`, `localStorage`, and `sessionStorage`
// globals that are unusable without `--localstorage-file`. Vitest's jsdom
// environment skips globals that already exist, so restore jsdom's working
// implementations when they were skipped.
const jsdomWindow = globalThis.jsdom?.window
if (jsdomWindow) {
  for (const key of ['Storage', 'localStorage', 'sessionStorage']) {
    if (jsdomWindow[key] !== undefined) {
      Object.defineProperty(globalThis, key, {
        value: jsdomWindow[key],
        configurable: true,
        writable: true,
      })
    }
  }
}

const originalError = console.error
beforeAll(() => {
  console.error = (...args) => {
    if (
      typeof args[0] === 'string' &&
      args[0].includes('Warning: ReactDOM.render is no longer supported')
    ) {
      return
    }
    originalError.call(console, ...args)
  }
})

afterAll(() => {
  console.error = originalError
})
