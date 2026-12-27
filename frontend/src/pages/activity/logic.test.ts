import { expect, it } from 'vitest'
import type { Work, WorkAgent } from '@/api/types'
import { averageWorked, describePeriods, drawnPeriods, hourWindow, increments, perDay, rowsOf, sumColumns } from './logic'

const agent = (agent_id: number, n: number[], o: number[]) => {
  const [sn, so] = [n, o].map((v) => v.reduce((a, b) => a + b, 0)) as [number, number]
  return { agent_id, name: `Agent ${agent_id}`, new: sn, old: so, worked: sn + so, typical: 5, by_period: { new: n, old: o, replies: n } } as WorkAgent
}
const work = { periods: ['a', 'b'], agents: [agent(1, [1, 0], [0, 1]), agent(2, [4, 1], [3, 0])], typical: { 1: 5, 3: 7 } as Record<string, number>, average: { from: 'a', workdays: 0, worked: {} } } as unknown as Work
const agents = [1, 2, 3].map((id) => ({ id, name: `Agent ${id}`, open_tickets: id * 10 }))

it('without a selection lists who worked, with one also who is at zero', () => {
  expect(rowsOf(work, agents).map((r) => [r.id, r.worked, r.open])).toEqual([[2, 8, 20], [1, 2, 10]])
  const rows = rowsOf(work, agents, [1, 3])
  expect(rows.map((r) => [r.id, r.worked, r.typical])).toEqual([[1, 2, 5], [3, 0, 7]]) // the typical day is needed also at zero
  expect(sumColumns(rows.map((r) => r.by_period.old), 2)).toEqual([0, 1])
})

it('the average only counts who worked, and needs at least two of them', () => {
  expect(averageWorked(rowsOf(work, agents, [1, 2, 3]))).toBe(5)
  expect(averageWorked(rowsOf(work, agents, [1, 3]))).toBeNull()
})

it('the daily average only uses verified tickets and days', () => {
  const verified = { ...work, average: { from: 'b', workdays: 2, worked: { 1: 1, 2: 4 } } }
  expect(rowsOf(verified, agents, [1, 2, 3]).map((r) => r.per_day)).toEqual([2, 0.5, 0])
  expect(perDay(verified, [1, 2])).toBe(2.5)
  expect(perDay({ ...verified, average: { ...verified.average, workdays: 0 } }, [1])).toBeNull()
})

it('marks as incomplete only the periods with requested days before the complete data', () => {
  const weeks = { granularity: 'week' as const, periods: ['2026-11-30', '2026-12-07'], to: '2026-12-10' }
  expect(describePeriods({ ...weeks, from: '2026-12-01' }, '2026-12-01').map((p) => p.incomplete)).toEqual([false, false])
  const early = describePeriods({ ...weeks, from: '2026-11-30' }, '2026-12-01')
  expect(early.map((p) => p.incomplete)).toEqual([true, false])
  expect(early[1]).toMatchObject({ label: 'Wk 50 (07/12)', title: 'Week: 07/12/2026 to 10/12/2026' })
})

it('the lines skip only the closed days on which none of the selected agents worked', () => {
  const days = { ...work, granularity: 'day' as const, periods: ['2026-12-04', '2026-12-05', '2026-12-06', '2026-12-07'],
    agents: [agent(1, [3, 0, 1, 0], [0, 0, 0, 0]), agent(2, [1, 2, 0, 4], [0, 0, 0, 0])] }
  const closed = new Set(['2026-12-05', '2026-12-06'])
  expect(drawnPeriods(days, rowsOf(days, agents, [1]), closed)).toEqual([0, 2, 3]) // on Saturday only someone else worked
  expect(drawnPeriods({ ...days, granularity: 'month' }, rowsOf(days, agents, [1]), closed)).toEqual([0, 1, 2, 3])
})

it('the hourly increments add up to the total of the day', () => {
  expect(increments({ cumulative: [0, 2, 2, 5] })).toEqual([0, 2, 0, 3])
  expect(increments({ cumulative: [] })).toEqual([])
})

it('the hours go from 8 to 18 and widen only with activity outside them', () => {
  expect(hourWindow([[]])).toEqual([8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18])
  const late = Array.from({ length: 24 }, (_, h) => (h === 6 || h === 21 ? 1 : 0))
  expect([hourWindow([late]).at(0), hourWindow([late]).at(-1)]).toEqual([6, 21])
})
