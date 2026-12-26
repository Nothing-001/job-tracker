// Light/dark theme: "system" follows the OS setting; the choice is remembered per browser.
import { remembered } from './util'

export type ThemeChoice = 'light' | 'dark' | 'system'
const choices = remembered('jt_theme')

export function storedTheme(): ThemeChoice {
  const v = choices.get()
  return v === 'light' || v === 'dark' ? v : 'system'
}

const media = typeof window !== 'undefined' ? window.matchMedia('(prefers-color-scheme: dark)') : null

export function applyTheme(choice: ThemeChoice = storedTheme()) {
  const dark = choice === 'dark' || (choice === 'system' && !!media?.matches)
  document.documentElement.dataset.theme = dark ? 'dark' : 'light'
  // The phone's status bar matches the app's top bar (--surface).
  document.querySelector('meta[name="theme-color"]')?.setAttribute('content', dark ? '#14130f' : '#f3f0e8')
}

export function setTheme(choice: ThemeChoice) {
  choices.set(choice === 'system' ? null : choice)
  if (!document.startViewTransition) return applyTheme(choice)
  document.startViewTransition(() => applyTheme(choice)).ready.catch(() => {}) // the colours fade into each other, where the browser can
}

media?.addEventListener('change', () => applyTheme())
