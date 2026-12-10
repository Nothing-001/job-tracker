// Light/dark theme: "system" follows the OS setting; the choice is remembered per browser.
export type ThemeChoice = 'light' | 'dark' | 'system'
const KEY = 'jt_theme'

export function storedTheme(): ThemeChoice {
  try {
    const v = localStorage.getItem(KEY)
    return v === 'light' || v === 'dark' ? v : 'system'
  } catch {
    return 'system'
  }
}

const media = typeof window !== 'undefined' ? window.matchMedia('(prefers-color-scheme: dark)') : null

export function applyTheme(choice: ThemeChoice = storedTheme()) {
  const dark = choice === 'dark' || (choice === 'system' && !!media?.matches)
  document.documentElement.dataset.theme = dark ? 'dark' : 'light'
  // The phone's status bar matches the app's top bar (--surface).
  document.querySelector('meta[name="theme-color"]')?.setAttribute('content', dark ? '#161920' : '#ffffff')
}

export function setTheme(choice: ThemeChoice) {
  try {
    if (choice === 'system') localStorage.removeItem(KEY)
    else localStorage.setItem(KEY, choice)
  } catch {
    /* storage unavailable: still applies for this session */
  }
  applyTheme(choice)
}

media?.addEventListener('change', () => applyTheme())
