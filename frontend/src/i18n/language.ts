import { loadJSON, saveJSON } from '@/lib/storage'

/** Languages of the interface, with the locale for dates and numbers. A new one also needs its texts: see index.ts. */
export const LANGUAGES = {
  en: { name: 'English', locale: 'en-GB' },
  it: { name: 'Italiano', locale: 'it-IT' },
}
export type Language = keyof typeof LANGUAGES

const known = (v: unknown): v is Language => typeof v === 'string' && Object.hasOwn(LANGUAGES, v)
const stored = loadJSON<unknown>('support-tide.language', 'en')
/** Fixed until the page reloads. The account decides it; the browser remembers the last one for the sign-in page. */
export const language: Language = known(stored) ? stored : 'en'
export const { locale } = LANGUAGES[language]

/** Switches the page to the language of the account (null = never chosen: English). */
export function applyLanguage(wanted: string | null) {
  const next = known(wanted) ? wanted : 'en'
  if (next === language) return
  saveJSON('support-tide.language', next)
  // with storage blocked the page would reload forever
  if (loadJSON<unknown>('support-tide.language', 'en') === next) location.reload()
}
