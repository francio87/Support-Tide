import type { Granularity, HourSeries, Work, WorkCounts, WorkSeries } from '@/api/types'
import { t } from '@/i18n'
import { locale } from '@/i18n/language'
import { fmtDate, fmtDateLong } from '@/lib/format'
import { periodLabel, shift } from '@/lib/period'

export const failed = (e: Error | null) => (e ? t.activity.unavailable(e.message) : null)

/** One row per agent: whoever has no activity in the period has all zeros. */
export interface Row extends WorkCounts { id: number; name: string; by_period: WorkSeries; typical: number | null; open: number | null; per_day: number | null }

const COUNTS = ['new', 'from_colleague', 'support', 'old', 'reopened', 'worked', 'replies'] as const

/** Tickets worked per day by one or more agents together, only from the days with verified data. */
export const perDay = ({ average: a }: Work, ids: number[]) => (a.workdays ? sum(ids.map((id) => a.worked[id] ?? 0)) / a.workdays : null)

/** ids missing = everyone with activity. Sorted by tickets worked, then by name. */
export function rowsOf(work: Work, agents: { id: number; name: string; open_tickets: number }[], ids?: number[]): Row[] {
  const zeros = () => work.periods.map(() => 0)
  return (ids ?? work.agents.map((a) => a.agent_id)).map((id) => {
    const [w, a] = [work.agents.find((x) => x.agent_id === id), agents.find((x) => x.id === id)]
    const counts = Object.fromEntries(COUNTS.map((k) => [k, w?.[k] ?? 0])) as unknown as WorkCounts
    return { ...counts, id, name: w?.name ?? a?.name ?? `Agent ${id}`, typical: work.typical[id] ?? null, open: a?.open_tickets ?? null, per_day: perDay(work, [id]),
      by_period: w?.by_period ?? { new: zeros(), old: zeros(), replies: zeros() } }
  }).sort((a, b) => b.worked - a.worked || a.name.localeCompare(b.name, locale))
}

export const sum = (values: number[]) => values.reduce((a, b) => a + b, 0)
/** Sum by column: one value per period. */
export const sumColumns = (rows: number[][], length: number) => Array.from({ length }, (_, i) => sum(rows.map((r) => r[i] ?? 0)))

/** Average of tickets worked among those who worked: whoever was away does not lower it. With one person only it says nothing. */
export function averageWorked(rows: Row[]): number | null {
  const present = rows.filter((r) => r.worked)
  return present.length > 1 ? sum(present.map((r) => r.worked)) / present.length : null
}

export interface Period { label: string; title: string; incomplete: boolean }

/** The first and the last period only count the days inside the range: the title says which. */
export function describePeriods(g: { from: string; to: string; granularity: Granularity; periods: string[] }, completeSince: string | null): Period[] {
  return g.periods.map((p) => {
    const next = g.granularity === 'week' ? shift(p, 7) : shift(p, 0, 1)
    const from = p < g.from ? g.from : p
    const last = shift(next, -1)
    const to = last > g.to ? g.to : last
    return {
      label: periodLabel(p, g.granularity),
      title: g.granularity === 'day' ? fmtDateLong(p) : t.period[g.granularity](fmtDate(from), fmtDate(to)),
      incomplete: completeSince !== null && from < completeSince,
    }
  })
}

/** Which periods to draw in the lines: the days closed in the Calendar on which none of the rows worked are skipped, or the lines would all
    drop to zero every weekend. On working days a zero is a fact and stays. */
export const drawnPeriods = (work: Work, rows: Row[], closed: Set<string>): number[] => work.periods.flatMap((p, i) =>
  (work.granularity === 'day' && closed.has(p) && !rows.some((r) => r.by_period.new[i]! + r.by_period.old[i]!) ? [] : [i]))

/** Increments of the cumulative: each ticket counts once a day, in the hour of its first reply.
    `hourly` would count it in every hour with a reply and would not match the totals. */
export const increments = ({ cumulative }: Pick<HourSeries, 'cumulative'>) => cumulative.map((n, i) => n - (cumulative[i - 1] ?? 0))

/** Hours to show: always 8 to 18, widened if there is activity before or after. */
export function hourWindow(series: number[][]): number[] {
  const active = series.flatMap((s) => s.flatMap((n, h) => (n ? [h] : [])))
  const first = Math.min(8, ...active)
  return Array.from({ length: Math.max(18, ...active) - first + 1 }, (_, i) => first + i)
}
export const pad = (h: number) => String(h).padStart(2, '0')
export const hourTitle = (h: number) => t.activity.hours(`${pad(h)}:00`, `${pad(h)}:59`)
