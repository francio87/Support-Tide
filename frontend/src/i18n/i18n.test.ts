import { readdirSync, readFileSync } from 'node:fs'
import { expect, it, vi } from 'vitest'
import { MESSAGES } from '.'

const { en, ...others } = MESSAGES
const read = (path: string) => readFileSync(new URL(path, import.meta.url), 'utf8')

it('every error code of the server is translated in every language', () => {
  const app = '../../../backend/app/'
  const source = readdirSync(new URL(app, import.meta.url)).filter((f) => f.endsWith('.py')).map((f) => read(app + f)).join()
  const codes = [...source.matchAll(/ApiError\(\s*\d+,\s*"(\w+)"/g)].map((m) => m[1]!)
  expect(codes.length).toBeGreaterThan(30)
  // not English: there the server already sends the text
  for (const { errors } of Object.values(others)) expect(Object.keys(errors).sort()).toEqual([...new Set(codes)].sort())
})

it('the page and the server use the same words for the errors of the API key', () => {
  const words = [...read('../App.vue').matchAll(/last_error\.includes\('(.+?)'\)/g)].map((m) => m[1]!)
  expect(words.length).toBe(3)
  const server = read('../../../backend/app/main.py') + read('../../../backend/app/sync.py')
  expect(words.filter((w) => !server.includes(`"${w}"`))).toEqual([])
})

it('the guide covers every page and every setting', () => {
  const guide = read('../../../docs/GUIDE.md')
  const names = [...Object.values(en.pages), ...Object.values(en.settings.fields).map((f) => f.label)]
  expect(names.filter((name) => !guide.includes(name))).toEqual([])
})

it('the checks open every page in Chrome', () => {
  const opened = read('../../browser.mjs')
  const paths = [...read('../router.ts').matchAll(/path: '(\/\w+)/g)].map((m) => m[1]!)
  expect(paths.length).toBeGreaterThan(5)
  expect(paths.filter((path) => !opened.includes(`['${path}'`) && !opened.includes(`[\`${path}`))).toEqual([])
})

it('the page reloads once to change language, and never without storage', async () => {
  const saved = new Map<string, string>()
  const reload = vi.fn()
  const storage = { getItem: (k: string) => saved.get(k) ?? null, setItem: (k: string, v: string) => { saved.set(k, v) } }
  vi.stubGlobal('location', { reload })
  vi.stubGlobal('localStorage', storage)
  /** What happens at every load: the page reads the browser, then the account decides. */
  const load = async (account: string | null) => {
    vi.resetModules()
    const page = await import('./language')
    page.applyLanguage(account)
    return page.language
  }
  try {
    expect(await load(null)).toBe('en')
    expect(await load('xx')).toBe('en') // a language this page does not have
    expect(reload).not.toHaveBeenCalled()
    expect(await load('it')).toBe('en')
    expect(reload).toHaveBeenCalledTimes(1)
    expect(await load('it')).toBe('it')
    expect(reload).toHaveBeenCalledTimes(1)
    vi.stubGlobal('localStorage', { ...storage, getItem: () => null, setItem: () => { throw new Error('blocked') } })
    expect(await load('it')).toBe('en')
    expect(reload).toHaveBeenCalledTimes(1)
  } finally {
    vi.unstubAllGlobals()
  }
})
