import { shallowRef } from 'vue'
import { t } from '@/i18n'

/** While the open page has changes not saved: how to drop them. */
export const unsaved = shallowRef<(() => void) | null>(null)

/** Before whatever closes the page or loads it again: if there are changes not saved, it asks. */
export function mayLeave() {
  if (!unsaved.value) return true
  if (!confirm(t.settings.leave)) return false
  unsaved.value()
  unsaved.value = null
  return true
}

// reload and close: here the browser asks, with its own words
globalThis.addEventListener?.('beforeunload', (e) => { if (unsaved.value) e.preventDefault() })
