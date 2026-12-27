import type { LocationQueryRaw } from 'vue-router'
import { router } from '@/router'

let pending: LocationQueryRaw | null = null

/** Updates the filters in the URL. Merges the changes made at the same moment: two separate replaces would cancel each other. */
export function patchQuery(patch: LocationQueryRaw) {
  if (pending) return void Object.assign(pending, patch)
  pending = { ...patch }
  queueMicrotask(() => {
    const query = { ...router.currentRoute.value.query, ...pending }
    pending = null
    void router.replace({ query })
  })
}
