import { describe, expect, it } from 'vitest'
import type { Handovers, WorkTicket } from '@/api/types'
import { filterTickets, receiversOf, type TicketFilters } from './agent'

const ticket = (ticket_id: number, day: string, extra: Partial<WorkTicket> = {}) =>
  ({ ticket_id, day, subject: '', kind: 'new', tag: null, colleague_name: null, age_days: 0, replies: 1, reopened: false, ...extra }) as WorkTicket
const tickets = [
  ticket(1, '2026-12-01', { subject: 'Printer down' }),
  ticket(2, '2026-12-06', { kind: 'old', reopened: true, replies: 5, age_days: 40 }),
  ticket(3, '2026-12-07', { tag: 'support', colleague_name: 'Anna Verdi' }),
  ticket(4, '2026-12-15', { tag: 'from_colleague', colleague_name: 'Bruno Neri', age_days: 3 }),
]
const weeks = ['2026-11-30', '2026-12-07', '2026-12-14']
const ids = (f: Partial<TicketFilters>) =>
  filterTickets(tickets, { kind: 'all', query: '', order: 'recent', period: null, ...f }, weeks).map((t) => t.ticket_id)

describe('ticket list', () => {
  it('a ticket passed on by a colleague stays a first touch', () => {
    expect(ids({ kind: 'new' })).toEqual([4, 3, 1])
    expect(ids({ kind: 'support' })).toEqual([3])
    expect(ids({ kind: 'reopened' })).toEqual([2])
  })
  it('a period runs from its first day to the next one, the last has no end', () => {
    expect(ids({ period: '2026-11-30' })).toEqual([2, 1])
    expect(ids({ period: '2026-12-07' })).toEqual([3])
    expect(ids({ period: '2026-12-14' })).toEqual([4])
  })
  it('searches by subject, number and colleague, and sorts', () => {
    expect(ids({ query: ' PRINTER ' })).toEqual([1])
    expect(ids({ query: '#2' })).toEqual([2])
    expect(ids({ query: 'verdi', kind: 'new' })).toEqual([3])
    expect(ids({ order: 'replies' })).toEqual([2, 4, 3, 1])
    expect(ids({ order: 'age' })).toEqual([2, 4, 3, 1])
  })
})

it('groups by receiver only the tickets passed on by this agent', () => {
  const move = (ticket_id: number, from_id: number, to_id: number) => ({ ticket_id, from_id, to_id, to_name: `Agent ${to_id}` })
  const h = { tickets: [move(1, 9, 5), move(2, 9, 6), move(3, 9, 6), move(4, 5, 9)] } as Handovers
  expect(receiversOf(h, 9).map((r) => [r.name, r.tickets.length])).toEqual([['Agent 6', 2], ['Agent 5', 1]])
})
