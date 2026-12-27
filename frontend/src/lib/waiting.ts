import type { WaitingTicket } from '@/api/types'
import { t as text } from '@/i18n'
import { locale } from '@/i18n/language'

/** Beyond these working days without a reply a ticket is stalled: time to ask why, or to lend a hand. */
export const STALE_DAYS = 2

export type DueKey = 'overdue' | 'soon' | 'ok' | 'none'
export interface WaitingFilters {
  unassigned: boolean
  due: DueKey | 'all'
  /** a single agent, "none" = unassigned, null = no filter */
  agent: number | 'none' | null
  query: string
}

const dueKey = (t: WaitingTicket): DueKey => t.due_state ?? 'none'

/** One filtered list feeds the table, the charts and the numbers, so they cannot contradict each other. agents missing = everyone. */
export function filterWaiting(tickets: WaitingTicket[], f: WaitingFilters, agents?: number[]): WaitingTicket[] {
  const query = f.query.trim().toLowerCase().replace(/^#/, '')
  return tickets.filter((t) => {
    if (t.agent_id === null ? !f.unassigned : agents && !agents.includes(t.agent_id)) return false
    if (f.agent !== null && (t.agent_id ?? 'none') !== f.agent) return false
    if (f.due !== 'all' && dueKey(t) !== f.due) return false
    return !query || String(t.id).includes(query) || t.subject.toLowerCase().includes(query)
  })
}

export interface AgentWaiting { agent_id: number | null; name: string; buckets: [number, number, number] }

/** Wait in working days: up to 1, from 1 to STALE_DAYS, beyond. Whoever has the most long-stalled tickets comes first. */
export function waitingByAgent(tickets: WaitingTicket[]): AgentWaiting[] {
  const rows = new Map<number | null, AgentWaiting>()
  for (const t of tickets) {
    let row = rows.get(t.agent_id)
    if (!row) rows.set(t.agent_id, (row = {
      agent_id: t.agent_id, name: t.agent_name ?? text.unassigned, buckets: [0, 0, 0],
    }))
    row.buckets[t.waiting_days <= 1 ? 0 : t.waiting_days <= STALE_DAYS ? 1 : 2]++
  }
  return [...rows.values()].sort((a, b) =>
    b.buckets[2] - a.buckets[2] || b.buckets[1] - a.buckets[1] || b.buckets[0] - a.buckets[0] || a.name.localeCompare(b.name, locale))
}

export function countByDue(tickets: WaitingTicket[]): Record<DueKey, number> {
  const counts = { overdue: 0, soon: 0, ok: 0, none: 0 }
  for (const t of tickets) counts[dueKey(t)]++
  return counts
}
