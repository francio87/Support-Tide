import { describe, expect, it } from 'vitest'
import { changeUnit, granularityOf, movePeriod, parsePeriod, periodLabel, periodTitle, previousRange, resolvePeriod, type Unit } from './period'

const TODAY = '2026-12-24' // Thursday
const now = (unit: Unit) => ({ unit, from: null, to: null })

describe('period', () => {
  it('the current one ends today, past ones are whole', () => {
    expect(resolvePeriod(now('day'), TODAY)).toEqual({ from: TODAY, to: TODAY })
    expect(resolvePeriod(now('week'), TODAY)).toEqual({ from: '2026-12-21', to: TODAY })
    expect(resolvePeriod(now('month'), TODAY)).toEqual({ from: '2026-12-01', to: TODAY })
    expect(resolvePeriod(now('year'), TODAY)).toEqual({ from: '2026-01-01', to: TODAY })
    expect(resolvePeriod({ unit: 'week', from: '2026-11-01', to: null }, TODAY)).toEqual({ from: '2026-10-26', to: '2026-11-01' })
  })

  it('the arrows move by one period and return to the current one', () => {
    const back = (unit: Unit) => movePeriod(now(unit), -1, TODAY)
    expect(resolvePeriod(back('day'), TODAY).from).toBe('2026-12-23')
    expect(resolvePeriod(back('week'), TODAY)).toEqual({ from: '2026-12-14', to: '2026-12-20' })
    expect(resolvePeriod(back('month'), TODAY)).toEqual({ from: '2026-11-01', to: '2026-11-30' })
    expect(resolvePeriod(back('year'), TODAY)).toEqual({ from: '2025-01-01', to: '2025-12-31' })
    for (const unit of ['day', 'week', 'month', 'year'] as const) expect(movePeriod(back(unit), 1, TODAY)).toEqual(now(unit))
  })

  it('changing the length stays on the same day', () => {
    const day = { unit: 'day' as const, from: '2026-11-10', to: null }
    const month = changeUnit(day, 'month', TODAY)
    expect(resolvePeriod(month, TODAY)).toEqual({ from: '2026-11-01', to: '2026-11-30' })
    expect(changeUnit(month, 'day', TODAY)).toEqual(day)
    expect(changeUnit(month, 'custom', TODAY)).toEqual({ unit: 'custom', from: '2026-11-01', to: '2026-11-30' })
    expect(changeUnit({ unit: 'custom', from: '2026-12-01', to: TODAY }, 'week', TODAY)).toEqual(now('week'))
  })

  it('compares the same days of the previous period', () => {
    const prev = (unit: Unit, from: string, to: string) => Object.values(previousRange(unit, { from, to }))
    expect(prev('week', '2026-12-21', TODAY)).toEqual(['2026-12-14', '2026-12-17'])
    expect(prev('month', '2026-12-01', TODAY)).toEqual(['2026-11-01', '2026-11-24'])
    expect(prev('month', '2026-12-01', '2026-12-31')).toEqual(['2026-11-01', '2026-11-30'])
    expect(prev('month', '2027-02-01', '2027-02-28')).toEqual(['2027-01-01', '2027-01-31'])
    expect(prev('month', '2027-03-01', '2027-03-30')).toEqual(['2027-02-01', '2027-02-28'])
    expect(prev('year', '2028-01-01', '2028-02-29')).toEqual(['2027-01-01', '2027-02-28'])
    // across the clock change
    expect(prev('custom', '2026-10-19', '2026-10-31')).toEqual(['2026-10-06', '2026-10-18'])
  })

  it('splits a year into months and long ranges into weeks', () => {
    expect(granularityOf('month', { from: '2026-12-01', to: '2026-12-31' })).toBe('day')
    expect(granularityOf('year', { from: '2026-01-01', to: '2026-01-05' })).toBe('month')
    expect(granularityOf('custom', { from: '2026-10-01', to: TODAY })).toBe('week')
    expect(granularityOf('custom', { from: '2026-01-01', to: TODAY })).toBe('month')
  })

  it('discards invalid or future values', () => {
    expect(parsePeriod({}, TODAY)).toEqual(now('day'))
    expect(parsePeriod({ period: 'custom', from: '2026-12-10', to: '2026-12-01' }, TODAY)).toEqual({ unit: 'custom', from: '2026-12-01', to: '2026-12-10' })
    expect(parsePeriod({ period: 'week', from: '2026-12-10' }, TODAY)).toEqual({ unit: 'week', from: '2026-12-10', to: null })
    expect(parsePeriod({ period: 'constructor', from: '2026-13-40', to: '<b>' }, TODAY)).toEqual(now('day'))
    expect(parsePeriod({ period: 'day', from: '2027-05-01' }, TODAY)).toEqual(now('day'))
    expect(parsePeriod({ period: 'custom', from: '2026-02-30', to: '2026-03-05' }, TODAY)).toEqual(now('day'))
    expect(parsePeriod({ period: 'day', from: '2024-02-29' }, TODAY).from).toBe('2024-02-29')
    expect(parsePeriod({ period: 'custom', from: '2026-12-10' }, TODAY).unit).toBe('day')
  })

  it('gives every period a name', () => {
    expect(periodTitle('week', '2026-12-24')).toBe('21 – 27 December 2026')
    expect(periodTitle('week', '2026-12-31')).toBe('28 December 2026 – 3 January 2027')
    expect(periodTitle('month', '2026-12-24')).toBe('December 2026')
    expect(periodTitle('year', '2026-12-24')).toBe('2026')
    expect(periodLabel('2026-12-01', 'day')).toBe('01/12')
    expect(periodLabel('2026-12-01', 'month')).toBe('Dec 2026')
    // the first days of January can belong to the last week of the year before
    expect(['2025-12-29', '2026-12-28', '2027-01-04'].map((d) => periodLabel(d, 'week'))).toEqual(['Wk 1 (29/12)', 'Wk 53 (28/12)', 'Wk 1 (04/01)'])
  })
})
