import type { Granularity } from '@/api/types'
import { t } from '@/i18n'
import { locale } from '@/i18n/language'
import { fmtDate, fmtDateLong, isoDay, parseDay } from './format'

export type Unit = 'day' | 'week' | 'month' | 'year' | 'custom'
/** `from`: any day of the period; null = today's period, which moves on by itself. `to` is only used with "custom". */
export interface PeriodState { unit: Unit; from: string | null; to: string | null }
export interface Range { from: string; to: string }

export const UNITS: Record<Unit, string> = t.units

const min = (a: string, b: string) => (a < b ? a : b)
export const shift = (iso: string, days: number, months = 0) => {
  const d = parseDay(iso)
  return isoDay(new Date(d.getFullYear(), d.getMonth() + months, d.getDate() + days))
}
/** Both ends included. Rounded because a day when the clocks change lasts 23 or 25 hours. */
export const daysBetween = ({ from, to }: Range) => Math.round((+parseDay(to) - +parseDay(from)) / 864e5) + 1

/** First and last day of the period containing `day`, even in the future. */
function bounds(unit: Unit, day: string): Range {
  if (unit === 'week') {
    const from = shift(day, -((parseDay(day).getDay() + 6) % 7))
    return { from, to: shift(from, 6) }
  }
  if (unit === 'month') return { from: `${day.slice(0, 8)}01`, to: shift(`${day.slice(0, 8)}01`, -1, 1) }
  if (unit === 'year') return { from: `${day.slice(0, 5)}01-01`, to: `${day.slice(0, 5)}12-31` }
  return { from: day, to: day }
}

/** Both ends included; the current period ends today. */
export function resolvePeriod(s: PeriodState, today: string): Range {
  if (s.unit === 'custom') return { from: s.from ?? today, to: s.to ?? today }
  const { from, to } = bounds(s.unit, s.from ?? today)
  return { from, to: min(to, today) }
}

/** The arrows: the period before (-1) or after (1). On reaching the current one we follow it again. */
export function movePeriod(s: PeriodState, step: 1 | -1, today: string): PeriodState {
  const { from, to } = bounds(s.unit, s.from ?? today)
  return goTo(s.unit, step === 1 ? shift(to, 1) : shift(from, -1), today)
}
/** The period containing `day`. */
export const goTo = (unit: Unit, day: string, today: string): PeriodState =>
  ({ unit, from: bounds(unit, day).to >= today ? null : day, to: null })

/** Changes the length while staying on the same day; "Custom" starts from the dates already on screen. */
export function changeUnit(s: PeriodState, unit: Unit, today: string): PeriodState {
  if (unit === 'custom') return { unit, ...resolvePeriod(s, today) }
  return goTo(unit, (s.unit === 'custom' ? s.to : s.from) ?? today, today)
}

/** A day is split into hours; other periods into days, weeks or months, depending on their length. */
export function granularityOf(unit: Unit, range: Range): Granularity {
  if (unit === 'year') return 'month'
  const days = daysBetween(range)
  return days <= 62 ? 'day' : days <= 200 ? 'week' : 'month'
}

/** The same days of the previous period: 1 to 24 December is compared with 1 to 24 November. */
export function previousRange(unit: Unit, range: Range): Range {
  if (unit === 'month' || unit === 'year') {
    const months = unit === 'month' ? -1 : -12
    const before = bounds(unit, shift(range.from, 0, months))
    if (range.to === bounds(unit, range.from).to) return before // a whole period with a whole period
    const month = bounds('month', shift(`${range.to.slice(0, 8)}01`, 0, months))
    return { from: before.from, to: min(shift(month.from, Number(range.to.slice(8)) - 1), month.to) }
  }
  const days = unit === 'week' ? 7 : daysBetween(range)
  return { from: shift(range.from, -days), to: shift(range.to, -days) }
}

/** "Thursday 24 December 2026", "21 – 27 December 2026", "December 2026", "2026" */
export function periodTitle(unit: Unit, day: string, to?: string): string {
  if (unit === 'day') return fmtDateLong(day)
  if (unit === 'month') return parseDay(day).toLocaleDateString(locale, { month: 'long', year: 'numeric' })
  if (unit === 'year') return day.slice(0, 4)
  if (unit === 'custom') return !to || to === day ? fmtDate(day) : t.period.fromTo(fmtDate(day), fmtDate(to))
  const week = bounds('week', day)
  const text = (iso: string, o: Intl.DateTimeFormatOptions) => parseDay(iso).toLocaleDateString(locale, { day: 'numeric', ...o })
  const sameMonth = week.from.slice(0, 7) === week.to.slice(0, 7)
  const sameYear = week.from.slice(0, 4) === week.to.slice(0, 4)
  return `${text(week.from, sameMonth ? {} : { month: 'long', ...(sameYear ? {} : { year: 'numeric' }) })} – ${text(week.to, { month: 'long', year: 'numeric' })}`
}

/** ISO week number, given its Monday: the week belongs to the year of its Thursday. */
function weekNumber(monday: string) {
  const thursday = shift(monday, 3)
  return Math.ceil(daysBetween({ from: `${thursday.slice(0, 4)}-01-01`, to: thursday }) / 7)
}
/** Short label of a period on the axes, from its first day: "24/12", "Wk 52 (21/12)", "Dec 2026" */
export function periodLabel(start: string, granularity: Granularity): string {
  if (granularity === 'month') return parseDay(start).toLocaleDateString(locale, { month: 'short', year: 'numeric' })
  const day = parseDay(start).toLocaleDateString(locale, { day: '2-digit', month: '2-digit' })
  return granularity === 'day' ? day : t.period.weekLabel(weekNumber(start), day)
}

/** Date.parse also accepts 30 February and moves it to March: only a day that stays the same is valid. */
const isDay = (v: unknown): v is string => typeof v === 'string' && /^\d{4}-\d{2}-\d{2}$/.test(v) && isoDay(parseDay(v)) === v

/** The URL cannot be trusted: invalid or future values fall back to today. */
export function parsePeriod(raw: Record<string, unknown>, today: string): PeriodState {
  const [from, to] = [isDay(raw.from) ? raw.from : null, isDay(raw.to) ? raw.to : null]
  const unit = Object.hasOwn(UNITS, String(raw.period)) ? (raw.period as Unit) : 'day'
  if (from && to && unit === 'custom') {
    const [a, b] = [min(from, today), min(to, today)]
    return a <= b ? { unit: 'custom', from: a, to: b } : { unit: 'custom', from: b, to: a }
  }
  return goTo(unit === 'custom' ? 'day' : unit, from ?? today, today)
}
