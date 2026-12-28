import { computed, ref, watch } from 'vue'
import { loadJSON, saveJSON } from '@/lib/storage'
import { router } from '@/router'
import { selected, setSelected } from './useSelection'

/* Which agents the numbers of Activity and Waiting customers are about: a single choice for every page. */
const saved = loadJSON<{ scope?: unknown; unassigned?: unknown }>('support-tide.overdueFilters', {})
export const scope = ref<'selected' | 'all'>(saved.scope === 'all' ? 'all' : 'selected')
/** Waiting customers: also counts the tickets without an agent. */
export const unassigned = ref(saved.unassigned !== false)
watch([scope, unassigned], () => saveJSON('support-tide.overdueFilters', { scope: scope.value, unassigned: unassigned.value }))

/** Choosing an agent or a group must always change the page, even if everyone was shown before.
    The Agent page is about one person: from there we go back to Activity, same period. To deselect, setSelected is enough. */
export function choose(ids: number[]) {
  setSelected(ids)
  scope.value = 'selected'
  const { path, query } = router.currentRoute.value
  if (path.startsWith('/agent/')) void router.push({ path: '/activity', query })
}

/** undefined = everyone: also when nobody is selected. */
export const scopedAgents = computed(() => (scope.value === 'selected' && selected.value.length ? selected.value : undefined))
