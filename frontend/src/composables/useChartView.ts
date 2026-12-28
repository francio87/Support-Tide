import { ref, watch } from 'vue'
import { loadJSON, saveJSON } from '@/lib/storage'

/* How to draw the comparisons between agents in Activity: the browser remembers the choice. */
const saved = loadJSON<{ work?: unknown; periods?: unknown }>('support-tide.charts', {})
export const workView = ref<'bars' | 'columns'>(saved.work === 'columns' ? 'columns' : 'bars')
export const periodsView = ref<'map' | 'lines'>(saved.periods === 'lines' ? 'lines' : 'map')
watch([workView, periodsView], () => saveJSON('support-tide.charts', { work: workView.value, periods: periodsView.value }))
