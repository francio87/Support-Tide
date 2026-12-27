import { expect, it } from 'vitest'
import type { Backfill } from '@/api/types'
import { backfillFraction, backfillText } from './useBackfill'

const job = (patch: Partial<Backfill>): Backfill => ({
  running: true, own: true, stopping: false, from: '2026-12-01', step: 0, done: null, total: null, day: null, seconds_left: null,
  outcome: null, result: null, error: null, ...patch,
})

it('describes the progress and the result of an import', () => {
  expect(backfillText(job({}))).toBe('')
  expect(backfillText(job({ step: 1, done: 1200, day: '2026-12-12' }))).toBe('1,200 tickets · 12/12/2026')
  expect(backfillText(job({ step: 2, done: 0, total: 1200 }))).toBe('1,200 tickets to read')
  expect(backfillText(job({ step: 2, done: 300, total: 1200, day: '2026-12-12', seconds_left: 200.4 }))).toBe('300/1,200 25% · 12/12/2026 · 3m 20s left')
  expect(backfillText(job({ step: 2, done: 300, total: 1200, seconds_left: 3900 }))).toBe('300/1,200 25% · 1h 05m left')
  expect(backfillText(job({ outcome: 'done', result: { checked: 20, tickets: 1, replies: 5, verified: '2026-12-01' } })))
    .toBe('20 tickets checked: 1 new ticket, 5 new replies. Data verified since 01/12/2026')
  expect(backfillText(job({ outcome: 'done', result: { checked: 20, tickets: 0, replies: 0, verified: '2026-12-01' } }))).toContain('all already present')
  expect(backfillText(job({ outcome: 'stopped', result: { checked: null, tickets: 1, replies: 5, verified: null } }))).toBe('1 new ticket, 5 new replies')
  expect(backfillText(job({ outcome: 'error', error: 'FreshdeskError: 500' }))).toBe('FreshdeskError: 500')
})

it('the bar only has a value while reading replies', () => {
  expect(backfillFraction(job({ step: 1, done: 5, total: 5 }))).toBeUndefined()
  expect(backfillFraction(job({ step: 2, done: 0, total: 0 }))).toBeUndefined()
  expect(backfillFraction(job({ step: 2, done: 300, total: 1200 }))).toBe(0.25)
})
