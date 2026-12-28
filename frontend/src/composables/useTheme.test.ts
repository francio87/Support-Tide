import { readFileSync } from 'node:fs'
import { beforeEach, expect, it, vi } from 'vitest'
import 'vue' // before the made-up document: when it loads, Vue wants a real one, or none

let saved: Record<string, string>
let computerDark: (dark: boolean) => void

/** The page opened again, with what the browser remembers. */
async function open(dark = false) {
  vi.resetModules()
  const root = { dataset: {} as Record<string, string> }
  vi.stubGlobal('document', { documentElement: root })
  vi.stubGlobal('localStorage', { getItem: (k: string) => saved[k] ?? null, setItem: (k: string, v: string) => { saved[k] = v } })
  vi.stubGlobal('matchMedia', () => ({ matches: dark, addEventListener: (_: string, f: (e: object) => void) => { computerDark = (matches) => f({ matches }) } }))
  return { ...await import('./useTheme'), page: () => root.dataset.theme }
}
beforeEach(() => { saved = {} })

it('Auto follows the computer, with the theme chosen for each mode', async () => {
  const { page, chooseTheme, endPreview } = await open()
  expect(page()).toBe('light-slate')
  chooseTheme('dark', 'deep')
  expect(page()).toBe('dark-deep') // a preview, until the picker closes
  endPreview()
  expect(page()).toBe('light-slate')
  computerDark(true)
  expect(page()).toBe('dark-deep')
})

it('without Auto, the theme chosen and the button change the mode, and the browser remembers both', async () => {
  saved = { 'support-tide.theme': '"light"', 'support-tide.themes': '{"light":"paper","dark":"gone"}' }
  const first = await open(true)
  expect(first.page()).toBe('light-paper')
  first.switchMode()
  expect(first.page()).toBe('dark-slate') // a theme that no longer exists: the default
  first.chooseTheme('dark', 'lighthouse')
  first.switchMode()
  first.chooseTheme('dark', 'lighthouse')
  await Promise.resolve() // the choice is saved after the change
  expect((await open()).page()).toBe('dark-lighthouse')
})

it('every theme has its colors, readable on its own surfaces', async () => {
  const { THEMES } = await open()
  const css = readFileSync(new URL('../style.css', import.meta.url), 'utf8')
  const block = (selector: string) => Object.fromEntries([...(css.split(`[data-theme${selector}] {`)[1] ?? '').split('}')[0]!.matchAll(/--([\w-]+): ([^;]+);/g)].map((m) => [m[1]!, m[2]!]))
  const luminance = (hex: string) => [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16) / 255)
    .map((c) => (c <= 0.04045 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4)).reduce((sum, c, i) => sum + c * [0.2126, 0.7152, 0.0722][i]!, 0)
  const low: string[] = []
  for (const mode of ['light', 'dark'] as const) for (const name of THEMES[mode]) {
    const colors: Record<string, string> = { ...block(`^="${mode}"`), ...block(`="${mode}-${name}"`) }
    const hex = (key: string): string => { const v = colors[key] ?? 'missing'; return v.startsWith('var(--') ? hex(v.slice(6, -1)) : v }
    const check = (text: string, on: string, least: number) => {
      const [a, b] = [luminance(hex(text)), luminance(hex(on))]
      const contrast = (Math.max(a, b) + 0.05) / (Math.min(a, b) + 0.05)
      if (!(contrast >= least)) low.push(`${mode}-${name}: ${text} on ${on} ${contrast.toFixed(2)}`)
    }
    for (const on of ['page', 'surface', 'fill', 'shell']) { check('ink', on, 7); check('ink-2', on, 4.5) }
    check('raised-ink', 'raised', 4.5)
    check('danger-ink', 'danger-bg', 4.5)
    for (const step of [1, 2, 3, 4, 5]) check(`heat-ink-${step}`, `heat-${step}`, 4.5)
    for (const part of ['accent', 'new', 'old', 'wait-1', 'wait-2', 'wait-3']) check(part, 'surface', 3)
    for (const on of ['page', 'surface']) check('edge', on, 3) // around the fields
  }
  expect(low).toEqual([])
})
