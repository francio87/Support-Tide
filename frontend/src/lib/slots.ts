/** Beyond 8 agents no new hues are generated: they could not be told apart. */
export const MAX_SELECTED = 8

/** agent id -> color slot 1..8 */
export type Slots = Record<string, number>

/** Frees the slots of deselected agents and gives the first free one to the new ones: whoever stays never changes color. */
export function assignSlots(selected: number[], previous: Slots): Slots {
  const slots: Slots = {}
  const used = new Set<number>()
  for (const id of selected) {
    const slot = previous[id]
    if (slot && slot <= MAX_SELECTED && !used.has(slot)) {
      slots[id] = slot
      used.add(slot)
    }
  }
  for (const id of selected) {
    if (slots[id]) continue
    let slot = 1
    while (used.has(slot)) slot++
    slots[id] = slot
    used.add(slot)
  }
  return slots
}
