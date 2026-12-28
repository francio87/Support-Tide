import { ref } from 'vue'
import { assignSlots, MAX_SELECTED, type Slots } from '@/lib/slots'
import { loadJSON, saveJSON } from '@/lib/storage'
import { tokens } from './useTheme'

const saved = loadJSON<unknown>('support-tide.selectedAgents', [])
/** Agents selected in the sidebar (read-only: to change them use setSelected). */
export const selected = ref<number[]>(
  Array.isArray(saved) ? saved.filter((id): id is number => Number.isInteger(id)).slice(0, MAX_SELECTED) : [],
)
/** At the top of the sidebar: those selected on opening or with the last group chosen. Ticking an agent does not change it,
    or the rows would move under the mouse. */
export const pinned = ref(selected.value)
const slots = ref<Slots>(assignSlots(selected.value, loadJSON<Slots>('support-tide.colorSlots', {})))

export function setSelected(ids: number[]) {
  selected.value = ids.slice(0, MAX_SELECTED)
  slots.value = assignSlots(selected.value, slots.value)
  saveJSON('support-tide.selectedAgents', selected.value)
  saveJSON('support-tide.colorSlots', slots.value)
}

/** Stable color of the agent; gray if not selected. */
export const agentColor = (id: number | null) => tokens.value.series[(slots.value[id ?? ''] ?? 0) - 1] ?? tokens.value.others
