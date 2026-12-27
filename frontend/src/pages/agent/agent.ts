import type { Handovers, WorkTicket } from '@/api/types'
import { t as text } from '@/i18n'
import { locale } from '@/i18n/language'

export const KINDS = {
  all: text.agent.list.kinds.all, new: text.metrics.taken.label, old: text.metrics.old.label, reopened: text.agent.list.kinds.reopened,
  from_colleague: text.agent.list.kinds.from_colleague, support: text.agent.list.kinds.support,
}
export type Kind = keyof typeof KINDS

export const ORDERS = text.agent.list.orders
export type Order = keyof typeof ORDERS

export interface TicketFilters { kind: Kind; query: string; order: Order; /** first day of the chosen period */ period: string | null }

const isKind = (t: WorkTicket, kind: Kind) =>
  kind === 'all' || (kind === 'reopened' ? t.reopened : t.kind === kind || t.tag === kind)

/** `periods` are the first days, in order: a period ends where the next one starts. */
export function filterTickets(tickets: WorkTicket[], f: TicketFilters, periods: string[]): WorkTicket[] {
  const query = f.query.trim().toLowerCase().replace(/^#/, '')
  const end = f.period && periods[periods.indexOf(f.period) + 1]
  const by: Record<Order, (t: WorkTicket) => number> = { recent: () => 0, replies: (t) => t.replies, age: (t) => t.age_days }
  return tickets
    .filter((t) => isKind(t, f.kind) && (!f.period || (t.day >= f.period && (!end || t.day < end))) &&
      (!query || [t.ticket_id, t.subject, t.colleague_name ?? ''].some((v) => String(v).toLowerCase().includes(query))))
    .sort((a, b) => by[f.order](b) - by[f.order](a) || b.day.localeCompare(a.day) || b.ticket_id - a.ticket_id)
}

/** Who received the tickets of `id`, with the list of tickets. */
export function receiversOf(handovers: Handovers | undefined, id: number) {
  const rows = new Map<number, { agent_id: number; name: string; tickets: Handovers['tickets'] }>()
  for (const t of handovers?.tickets ?? []) {
    if (t.from_id !== id) continue
    const row = rows.get(t.to_id) ?? { agent_id: t.to_id, name: t.to_name, tickets: [] }
    row.tickets.push(t)
    rows.set(t.to_id, row)
  }
  return [...rows.values()].sort((a, b) => b.tickets.length - a.tickets.length || a.name.localeCompare(b.name, locale))
}
