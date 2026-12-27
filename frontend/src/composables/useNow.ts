import { ref, watch } from 'vue'
import { dayOf, timezone } from '@/lib/format'

/** Today for the dashboard: it changes by itself if the page stays open past midnight. */
export const today = ref(dayOf(new Date()))
const refresh = () => { today.value = dayOf(new Date()) }
watch(timezone, refresh)
setInterval(refresh, 30_000)
document.addEventListener('visibilitychange', refresh) // timers slow down while the page is hidden
