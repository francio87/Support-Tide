/** Numbers, dates and durations in the format of the chosen language. */
import { ref } from 'vue'
import { t } from '@/i18n'
import { locale } from '@/i18n/language'

/** Time zone of the dashboard (TIMEZONE), not of the browser: the server splits work into days with this one.
    App.vue updates it from /api/status; until then the server's default applies. */
export const timezone = ref('Europe/Rome')

const int = new Intl.NumberFormat(locale, { maximumFractionDigits: 0, useGrouping: 'always' })
const dec = new Intl.NumberFormat(locale, { maximumFractionDigits: 1, useGrouping: 'always' })

export const fmtInt = (n: number) => int.format(n)
/** One decimal at most; "–" if the value cannot be computed (e.g. an average without working days). */
export const fmtDec = (n: number | null | undefined) => (n == null ? '–' : dec.format(n))
/** "1 ticket", "1,200 tickets" */
export const count = (n: number, one: string, many: string) => `${fmtInt(n)} ${n === 1 ? one : many}`

/** Percentage change from the previous period; undefined if the comparison makes no sense. */
export function fmtDelta(current: number, previous: number): string | undefined {
  if (!previous) return undefined
  const pct = Math.round(((current - previous) / previous) * 100)
  return pct === 0 ? t.format.unchanged : `${pct > 0 ? '▲' : '▼'} ${int.format(Math.abs(pct))}%`
}

/** "2.4 days", "1 day" */
export const fmtDays = (n: number) => (n > 0 && n < 0.1 ? t.format.lessThanDays(dec.format(0.1)) : t.format.days(dec.format(n)))

/** "07:00" */
export const hour = (h: number | string) => `${String(h).padStart(2, '0')}:00`

/** Day of a date built with parseDay. For an instant use dayOf. */
export function isoDay(d: Date): string {
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`
}
/** "YYYY-MM-DD" as a local date: new Date(iso) would read it as UTC, shifting the day. */
export function parseDay(iso: string): Date {
  const [y, m, d] = iso.split('-').map(Number)
  return new Date(y!, m! - 1, d!)
}
/** "24/12/2026" */
export const fmtDate = (iso: string) => parseDay(iso).toLocaleDateString(locale, { day: '2-digit', month: '2-digit', year: 'numeric' })
/** "Thursday 24 December 2026" */
export const fmtDateLong = (iso: string) =>
  parseDay(iso).toLocaleDateString(locale, { weekday: 'long', day: 'numeric', month: 'long', year: 'numeric' })

/** From here on: instants, in the dashboard's time zone. Day "YYYY-MM-DD" (the Swedish format is the ISO one) */
export const dayOf = (instant: string | Date) => new Date(instant).toLocaleDateString('sv-SE', { timeZone: timezone.value })
/** "14:05" */
export const fmtTime = (iso: string) => new Date(iso).toLocaleTimeString(locale, { hour: '2-digit', minute: '2-digit', timeZone: timezone.value })
/** "24/12/2026, 14:05" */
export const fmtDateTime = (iso: string) =>
  new Date(iso).toLocaleString(locale, { day: '2-digit', month: '2-digit', year: 'numeric', hour: '2-digit', minute: '2-digit', timeZone: timezone.value })
