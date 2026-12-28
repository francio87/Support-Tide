import type { Agent } from '@/api/types'
import { locale } from '@/i18n/language'

/** The agents whose name or email contains the text, with those in `first` at the top. */
export function findAgents(agents: Agent[], text: string, first: number[]): Agent[] {
  const q = text.trim().toLowerCase()
  return agents.filter((a) => a.name.toLowerCase().includes(q) || a.email?.toLowerCase().includes(q))
    .sort((a, b) => Number(first.includes(b.id)) - Number(first.includes(a.id)))
}

/** Those still in the list, once it is loaded: an agent who is gone, or is now a bot, cannot be chosen. */
export const inList = (ids: number[], agents: Agent[]) => (agents.length ? ids.filter((id) => agents.some((a) => a.id === id)) : ids)

/** The groups with all of their agents among the selected ones, and how many others there are besides them. A group already covered by
    others is not repeated. known: the agents in the list; anyone gone, or now a bot, cannot be selected and does not count. */
export function selectedGroups<G extends { name: string; ids: number[] }>(groups: G[], selected: number[], known?: number[]): { groups: G[]; others: number } {
  const inside = groups.map((group) => ({ group, ids: known ? group.ids.filter((id) => known.includes(id)) : group.ids }))
    .filter(({ ids }) => ids.length && ids.every((id) => selected.includes(id)))
    .sort((a, b) => a.ids.length - b.ids.length)
  const covered = new Set(inside.flatMap(({ ids }) => ids)).size
  // smallest first, drop the ones whose agents are all in the remaining groups
  for (const g of [...inside]) {
    const rest = inside.filter((x) => x !== g)
    if (g.ids.every((id) => rest.some((x) => x.ids.includes(id)))) inside.splice(inside.indexOf(g), 1)
  }
  return { groups: inside.map(({ group }) => group).sort((a, b) => a.name.localeCompare(b.name, locale, { sensitivity: 'base' })), others: selected.length - covered }
}
