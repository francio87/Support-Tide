import { describe, expect, it, vi } from 'vitest'
import type { Agent, WaitingTicket } from '@/api/types'
import { MESSAGES } from '@/i18n'
import { dayOf, fmtTime, timezone } from './format'
import { findAgents, selectedGroups } from './groups'
import { esc, tooltipHtml } from './html'
import { assignSlots } from './slots'
import { countByDue, filterWaiting, waitingByAgent, type WaitingFilters } from './waiting'
import { zoneName, ZONES, zonesByArea } from './zones'

describe('agent colors', () => {
  it('whoever stays selected keeps their color, the freed slot goes to the new one', () => {
    const first = assignSlots([10, 20, 30], {})
    expect(first).toEqual({ 10: 1, 20: 2, 30: 3 })
    expect(assignSlots([20, 30, 40], first)).toEqual({ 20: 2, 30: 3, 40: 1 })
  })
  it('fixes saved slots that are duplicated or out of range', () => {
    expect(assignSlots([1, 2, 3], { 1: 4, 2: 4, 3: 99 })).toEqual({ 1: 4, 2: 1, 3: 2 })
  })
})

describe('waiting customers', () => {
  const ticket = (id: number, agent_id: number | null, waiting_days: number, due_state: WaitingTicket['due_state'], subject = '') =>
    ({ id, agent_id, agent_name: agent_id === null ? null : `Agent ${agent_id}`, waiting_days, due_state, subject }) as WaitingTicket
  const tickets = [
    ticket(101, 1, 1, 'ok', 'Printer down'), ticket(102, 1, 2, 'soon'), ticket(103, 2, 2.1, 'overdue'),
    ticket(104, null, 0.2, null), ticket(105, 3, 9, 'overdue'),
  ]
  const base: WaitingFilters = { unassigned: true, due: 'all', agent: null, query: '' }
  const ids = (f: Partial<WaitingFilters>, agents?: number[]) => filterWaiting(tickets, { ...base, ...f }, agents).map((t) => t.id)

  it('combines agents, unassigned, due date and search', () => {
    expect(ids({}, [1])).toEqual([101, 102, 104])
    expect(ids({ unassigned: false }, [1])).toEqual([101, 102])
    expect(ids({ agent: 'none' })).toEqual([104])
    expect(ids({ due: 'overdue' })).toEqual([103, 105])
    expect(ids({ query: '#105' })).toEqual([105])
    expect(ids({ query: ' PRINTER ' })).toEqual([101])
  })
  it('splits by wait, limits included, and puts the longest waits first', () => {
    const rows = waitingByAgent(tickets)
    expect(rows.map((r) => [r.agent_id, ...r.buckets])).toEqual([[2, 0, 0, 1], [3, 0, 0, 1], [1, 1, 1, 0], [null, 1, 0, 0]])
    expect(countByDue(tickets)).toEqual({ overdue: 2, soon: 1, ok: 1, none: 1 })
  })
})

it('recognizes the selected groups, also together or with other agents added', () => {
  const [a, b, c, empty] = [{ name: 'A', ids: [1, 2] }, { name: 'B', ids: [1, 2, 3] }, { name: 'C', ids: [4, 5] }, { name: 'empty', ids: [] }]
  const groups = [c, a, b, empty]
  expect(selectedGroups(groups, [1, 2])).toEqual({ groups: [a], others: 0 })
  expect(selectedGroups(groups, [3, 9, 1, 2])).toEqual({ groups: [b], others: 1 }) // A is already inside B
  expect(selectedGroups(groups, [5, 1, 2, 4, 9])).toEqual({ groups: [a, c], others: 1 })
  expect(selectedGroups([a, { ...c, ids: [2, 4] }], [1, 2, 4])).toEqual({ groups: [a, { ...c, ids: [2, 4] }], others: 0 }) // 2 is in both
  expect(selectedGroups([b, { ...a, ids: [3, 4] }, { ...c, ids: [4, 5] }], [1, 2, 3, 4, 5]).groups).toEqual([b, { ...c, ids: [4, 5] }]) // 3 and 4 are already in the other two
  expect(selectedGroups(groups, [1])).toEqual({ groups: [], others: 1 })
  expect(selectedGroups([b], [1, 2], [1, 2, 9])).toEqual({ groups: [b], others: 0 }) // 3 is now a bot
})

it('finds agents by name or email, with those of the group or of the selection first', () => {
  const agents = [{ id: 1, name: 'Anna', email: 'support@example.com' }, { id: 2, name: 'Bruno', email: null }, { id: 3, name: 'Carla', email: null }] as Agent[]
  const ids = (text: string) => findAgents(agents, text, [3]).map((a) => a.id)
  expect(ids('')).toEqual([3, 1, 2])
  expect(ids(' SUPPORT ')).toEqual([1])
  expect(ids('zzz')).toEqual([])
})

it('tooltips let no HTML through from names and subjects', () => {
  expect(esc(`<img src=x onerror="a('&')">`)).toBe('&lt;img src=x onerror=&quot;a(&#39;&amp;&#39;)&quot;&gt;')
  const html = tooltipHtml('<script>', [{ label: '<i>', value: '<b1>', color: '"><u>' }], '<s>')
  expect(html).not.toMatch(/<(script|i|b1|u|s)>/)
})

it('day and time of an instant follow the time zone of the dashboard, not of the browser', () => {
  const at = '2026-12-24T23:30:00Z'
  expect([dayOf(at), fmtTime(at)]).toEqual(['2026-12-25', '00:30'])
  timezone.value = 'America/New_York'
  expect([dayOf(at), fmtTime(at)]).toEqual(['2026-12-24', '18:30'])
  timezone.value = 'Europe/Rome'
})

describe('list of time zones', () => {
  it('names people know, with the offset of today', () => {
    vi.useFakeTimers({ now: new Date('2026-12-24T12:00:00Z') })
    try {
      expect(zoneName('America/New_York')).toBe('New York, Eastern Time (GMT-5)')
      expect(zoneName('America/Argentina/Buenos_Aires')).toBe('Buenos Aires, Argentina Standard Time (GMT-3)')
      expect(zoneName('US/Eastern')).toBe('US/Eastern, Eastern Time (GMT-5)')
      expect(zoneName('Etc/GMT+3')).toBe('Etc/GMT+3 (GMT-3)') // the sign is the opposite: "GMT+3" alone would be wrong
      expect(zoneName('UTC')).toMatch(/^UTC \(GMT(\+0)?\)$/)
      vi.setSystemTime(new Date('2026-07-24T12:00:00Z'))
      expect(zoneName('America/New_York')).toBe('New York, Eastern Time (GMT-4)')
    } finally {
      vi.useRealTimers()
    }
    expect(MESSAGES.it.settings.zone('New York', 'Ora orientale USA')).toBe('New York, ora orientale USA')
  })
  it('holds every zone once, each in its area, and always the one in use', () => {
    const list = zonesByArea('Europe/Rome')
    expect(list.flatMap((a) => a.zones.map((z) => z.id)).sort()).toEqual([...new Set(ZONES)].sort()) // a browser may list UTC too
    expect(list.find((a) => a.zones.some((z) => z.id === 'America/New_York'))!.label).toBe('America')
    expect(list.at(-1)!.label).toBe('Other')
    expect(list.at(-1)!.zones.map((z) => z.id)).toContain('UTC')
    // the browser lists only one of its two ids: the one in use takes its place
    for (const id of ['America/Buenos_Aires', 'America/Argentina/Buenos_Aires']) {
      const same = zonesByArea(id).flatMap((a) => a.zones).filter((z) => z.name.startsWith('Buenos Aires'))
      expect(same.map((z) => z.id)).toEqual([id])
    }
  })
})
